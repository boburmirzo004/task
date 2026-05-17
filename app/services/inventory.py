from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from sqlalchemy.orm import selectinload
from fastapi import HTTPException
from datetime import datetime
from decimal import Decimal

from app.models.models import (
    Batch, BatchItem,BatchRefund, BatchRefundItem,
    Order, OrderItem,OrderRefund, OrderRefundItem,
    Product, Category, Storage,Client, Provider,
)
from app.schemas.schemas import (
    PurchaseIn, BatchRefundIn, OrderIn,
    PurchaseOut,PurchaseItemOut, BatchRefundOut,
    OrderOut, OrderItemOut,AvailableProductOut,
    StorageProductOut, BatchProfitOut,
)

async def purchase_products(db: AsyncSession, data: PurchaseIn) -> PurchaseOut:
    provider = await db.get(Provider, data.provider_id)
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    # Validate all products and storages exist
    for item in data.items:
        product = await db.get(Product, item.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
        storage = await db.get(Storage, item.storage_id)
        if not storage:
            raise HTTPException(status_code=404, detail=f"Storage {item.storage_id} not found")

    batch = Batch(provider_id=data.provider_id, notes=data.notes)
    db.add(batch)
    await db.flush()

    batch_items_out = []
    for item in data.items:
        bi = BatchItem(
            batch_id=batch.id,
            product_id=item.product_id,
            storage_id=item.storage_id,
            qty_purchased=item.qty,
            purchase_price=item.purchase_price,
        )
        db.add(bi)
        batch_items_out.append(PurchaseItemOut(
            product_id=item.product_id,
            storage_id=item.storage_id,
            qty_purchased=item.qty,
            purchase_price=item.purchase_price,
        ))
    await db.commit()
    return PurchaseOut(
        batch_id=batch.id,
        provider_id=batch.provider_id,
        purchased_at=batch.purchased_at,
        items=batch_items_out,
    )

async def refund_batch_products(db: AsyncSession, data: BatchRefundIn) -> BatchRefundOut:
    batch = await db.get(Batch, data.batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found")

    refund = BatchRefund(batch_id=data.batch_id, notes=data.notes)
    db.add(refund)
    await db.flush()
    total_refunded = 0

    for item in data.items:
        bi = await db.get(BatchItem, item.batch_item_id)
        if not bi or bi.batch_id != data.batch_id:
            raise HTTPException(
                status_code=404,
                detail=f"BatchItem {item.batch_item_id} not found in this batch"
            )
        # Check: qty_refunded <= qty_purchased - already_refunded - qty_sold
        already_refunded = await _sum_batch_item_refunded(db, bi.id)
        qty_sold = await _sum_batch_item_sold(db, bi.id)
        available_to_refund = bi.qty_purchased - already_refunded - qty_sold

        if item.qty_refunded > available_to_refund:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"BatchItem {bi.id}: cannot refund {item.qty_refunded}. "
                    f"Only {available_to_refund} units available to refund."
                ),
            )

        bri = BatchRefundItem(
            refund_id=refund.id,
            batch_item_id=bi.id,
            qty_refunded=item.qty_refunded,
        )
        db.add(bri)
        total_refunded += item.qty_refunded

    await db.commit()

    return BatchRefundOut(
        refund_id=refund.id,
        batch_id=data.batch_id,
        refunded_at=refund.refunded_at,
        total_items_refunded=total_refunded,
    )
async def get_available_products(db: AsyncSession) -> list[AvailableProductOut]:
    """
    Returns products that have qty > 0 in storage
    (purchased - refunded_to_provider - sold + client_refunded_back).
    """
    stmt = (
        select(
            Product.id,
            Product.name,
            Product.price,
            Category.name.label("category_name"),
            func.coalesce(func.sum(BatchItem.qty_purchased), 0).label("total_purchased"),
        )
        .join(Category, Product.category_id == Category.id)
        .join(BatchItem, BatchItem.product_id == Product.id, isouter=True)
        .group_by(Product.id, Product.name, Product.price, Category.name)
    )
    result = await db.execute(stmt)
    rows = result.all()
    output = []
    for row in rows:
        qty = await _compute_available_qty(db, row.id)
        if qty > 0:
            output.append(AvailableProductOut(
                id=row.id,
                name=row.name,
                category_name=row.category_name,
                price=row.price,
                qty=qty,
            ))
    return output
async def create_order(db: AsyncSession, data: OrderIn) -> OrderOut:
    client = await db.get(Client, data.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    order = Order(client_id=data.client_id)
    db.add(order)
    await db.flush()

    items_out = []

    for req in data.products:
        product = await db.get(Product, req.id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Product {req.id} not found")

        remaining_needed = req.qty
        # FIFO: oldest batch_items first
        batch_items = await _get_available_batch_items_fifo(db, req.id)

        for bi in batch_items:
            if remaining_needed <= 0:
                break

            available = await _available_in_batch_item(db, bi.id)
            if available <= 0:
                continue

            take = min(available, remaining_needed)

            oi = OrderItem(
                order_id=order.id,
                product_id=req.id,
                batch_item_id=bi.id,
                qty_sold=take,
                selling_price=product.price,
            )
            db.add(oi)
            items_out.append(OrderItemOut(
                product_id=req.id,
                product_name=product.name,
                batch_item_id=bi.id,
                qty_sold=take,
                selling_price=product.price,
            ))
            remaining_needed -= take

        if remaining_needed > 0:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough stock for product {req.id}. Short by {remaining_needed} units.",
            )

    await db.commit()

    return OrderOut(
        order_id=order.id,
        client_id=data.client_id,
        ordered_at=order.ordered_at,
        items=items_out,
    )


async def get_remaining_quantities(db: AsyncSession, date: datetime) -> list[StorageProductOut]:
    """
    Remaining qty per (product, storage) as of a given date.
    Formula: purchased - provider_refunded - sold + client_refunded
    """
    stmt = (
        select(
            BatchItem.id.label("bi_id"),
            BatchItem.product_id,
            BatchItem.storage_id,
            BatchItem.qty_purchased,
            Product.name.label("product_name"),
            Storage.name.label("storage_name"),
        )
        .join(Product, BatchItem.product_id == Product.id)
        .join(Storage, BatchItem.storage_id == Storage.id)
        .join(Batch, BatchItem.batch_id == Batch.id)
        .where(Batch.purchased_at <= date)
    )
    result = await db.execute(stmt)
    rows = result.all()

    output = []
    seen = {}  # (product_id, storage_id) -> index in output

    for row in rows:
        refunded_to_provider = await _sum_batch_item_refunded_before(db, row.bi_id, date)
        sold = await _sum_batch_item_sold_before(db, row.bi_id, date)
        client_refunded = await _sum_batch_item_client_refunded_before(db, row.bi_id, date)
        remaining = row.qty_purchased - refunded_to_provider - sold + client_refunded

        key = (row.product_id, row.storage_id)
        if key in seen:
            output[seen[key]].remaining_qty += remaining
        else:
            seen[key] = len(output)
            output.append(StorageProductOut(
                product_id=row.product_id,
                product_name=row.product_name,
                storage_id=row.storage_id,
                storage_name=row.storage_name,
                remaining_qty=remaining,
            ))

    return [o for o in output if o.remaining_qty > 0]

async def get_profit_per_batch(db: AsyncSession) -> list[BatchProfitOut]:
    stmt = select(Batch).options(selectinload(Batch.provider), selectinload(Batch.items))
    result = await db.execute(stmt)
    batches = result.scalars().all()

    output = []
    for batch in batches:
        total_cost = Decimal(0)
        total_revenue = Decimal(0)
        total_refunded_cost = Decimal(0)
        total_client_refunds = Decimal(0)

        for bi in batch.items:
            total_cost += bi.purchase_price * bi.qty_purchased

            # Provider refunds reduce cost
            refunded_qty = await _sum_batch_item_refunded(db, bi.id)
            total_refunded_cost += bi.purchase_price * refunded_qty

            # Revenue from sales of this batch_item
            revenue, client_refund = await _sum_batch_item_revenue(db, bi.id)
            total_revenue += revenue
            total_client_refunds += client_refund

        net_profit = (total_revenue - total_client_refunds) - (total_cost - total_refunded_cost)

        output.append(BatchProfitOut(
            batch_id=batch.id,
            provider_name=batch.provider.name,
            purchased_at=batch.purchased_at,
            total_cost=total_cost,
            total_revenue=total_revenue,
            total_refunded_cost=total_refunded_cost,
            total_client_refunds=total_client_refunds,
            net_profit=net_profit,
        ))

    return output


# ─── Private helpers ──────────────────────────────────────────────────────────

async def _sum_batch_item_refunded(db: AsyncSession, batch_item_id: int) -> int:
    stmt = (
        select(func.coalesce(func.sum(BatchRefundItem.qty_refunded), 0))
        .where(BatchRefundItem.batch_item_id == batch_item_id)
    )
    return (await db.execute(stmt)).scalar()


async def _sum_batch_item_sold(db: AsyncSession, batch_item_id: int) -> int:
    stmt = (
        select(func.coalesce(func.sum(OrderItem.qty_sold), 0))
        .where(OrderItem.batch_item_id == batch_item_id)
    )
    sold = (await db.execute(stmt)).scalar()

    # Subtract client refunds that came back
    client_refunded = await _sum_client_refunded_for_batch_item(db, batch_item_id)
    return sold - client_refunded


async def _sum_client_refunded_for_batch_item(db: AsyncSession, batch_item_id: int) -> int:
    stmt = (
        select(func.coalesce(func.sum(OrderRefundItem.qty_refunded), 0))
        .join(OrderItem, OrderRefundItem.order_item_id == OrderItem.id)
        .where(OrderItem.batch_item_id == batch_item_id)
    )
    return (await db.execute(stmt)).scalar()


async def _compute_available_qty(db: AsyncSession, product_id: int) -> int:
    # Sum all purchased
    purchased_stmt = (
        select(func.coalesce(func.sum(BatchItem.qty_purchased), 0))
        .where(BatchItem.product_id == product_id)
    )
    purchased = (await db.execute(purchased_stmt)).scalar()

    # Sum all provider refunds
    refunded_stmt = (
        select(func.coalesce(func.sum(BatchRefundItem.qty_refunded), 0))
        .join(BatchItem, BatchRefundItem.batch_item_id == BatchItem.id)
        .where(BatchItem.product_id == product_id)
    )
    refunded = (await db.execute(refunded_stmt)).scalar()

    # Sum all sold
    sold_stmt = (
        select(func.coalesce(func.sum(OrderItem.qty_sold), 0))
        .where(OrderItem.product_id == product_id)
    )
    sold = (await db.execute(sold_stmt)).scalar()

    # Sum client refunds (returned back to storage)
    client_ref_stmt = (
        select(func.coalesce(func.sum(OrderRefundItem.qty_refunded), 0))
        .join(OrderItem, OrderRefundItem.order_item_id == OrderItem.id)
        .where(OrderItem.product_id == product_id)
    )
    client_refunded = (await db.execute(client_ref_stmt)).scalar()

    return purchased - refunded - sold + client_refunded


async def _get_available_batch_items_fifo(db: AsyncSession, product_id: int) -> list[BatchItem]:
    """Return batch items for a product ordered by purchase date (FIFO)."""
    stmt = (
        select(BatchItem)
        .join(Batch, BatchItem.batch_id == Batch.id)
        .where(BatchItem.product_id == product_id)
        .order_by(Batch.purchased_at.asc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


async def _available_in_batch_item(db: AsyncSession, batch_item_id: int) -> int:
    bi = await db.get(BatchItem, batch_item_id)
    refunded = await _sum_batch_item_refunded(db, batch_item_id)
    sold_stmt = (
        select(func.coalesce(func.sum(OrderItem.qty_sold), 0))
        .where(OrderItem.batch_item_id == batch_item_id)
    )
    sold = (await db.execute(sold_stmt)).scalar()
    client_ref = await _sum_client_refunded_for_batch_item(db, batch_item_id)
    return bi.qty_purchased - refunded - sold + client_ref


async def _sum_batch_item_revenue(db: AsyncSession, batch_item_id: int):
    """Returns (total_revenue, total_client_refunds) for a batch item."""
    rev_stmt = (
        select(
            func.coalesce(func.sum(OrderItem.qty_sold * OrderItem.selling_price), 0)
        )
        .where(OrderItem.batch_item_id == batch_item_id)
    )
    revenue = (await db.execute(rev_stmt)).scalar()

    refund_stmt = (
        select(
            func.coalesce(
                func.sum(OrderRefundItem.qty_refunded * OrderItem.selling_price), 0
            )
        )
        .join(OrderItem, OrderRefundItem.order_item_id == OrderItem.id)
        .where(OrderItem.batch_item_id == batch_item_id)
    )
    client_refunds = (await db.execute(refund_stmt)).scalar()

    return Decimal(str(revenue)), Decimal(str(client_refunds))


async def _sum_batch_item_refunded_before(db: AsyncSession, batch_item_id: int, date: datetime) -> int:
    stmt = (
        select(func.coalesce(func.sum(BatchRefundItem.qty_refunded), 0))
        .join(BatchRefund, BatchRefundItem.refund_id == BatchRefund.id)
        .where(
            BatchRefundItem.batch_item_id == batch_item_id,
            BatchRefund.refunded_at <= date,
        )
    )
    return (await db.execute(stmt)).scalar()


async def _sum_batch_item_sold_before(db: AsyncSession, batch_item_id: int, date: datetime) -> int:
    stmt = (
        select(func.coalesce(func.sum(OrderItem.qty_sold), 0))
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            OrderItem.batch_item_id == batch_item_id,
            Order.ordered_at <= date,
        )
    )
    return (await db.execute(stmt)).scalar()


async def _sum_batch_item_client_refunded_before(db: AsyncSession, batch_item_id: int, date: datetime) -> int:
    stmt = (
        select(func.coalesce(func.sum(OrderRefundItem.qty_refunded), 0))
        .join(OrderItem, OrderRefundItem.order_item_id == OrderItem.id)
        .join(OrderRefund, OrderRefundItem.refund_id == OrderRefund.id)
        .where(
            OrderItem.batch_item_id == batch_item_id,
            OrderRefund.refunded_at <= date,
        )
    )
    return (await db.execute(stmt)).scalar()
