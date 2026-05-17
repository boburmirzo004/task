from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.database import get_db
from app.schemas.schemas import (
    PurchaseIn, PurchaseOut,
    BatchRefundIn, BatchRefundOut,
    AvailableProductOut,
    OrderIn, OrderOut,
    StorageProductOut,
    BatchProfitOut,
)
from app.services import inventory as svc

router = APIRouter()


@router.post("/purchases", response_model=PurchaseOut, summary="Purchase products and add to storage")
async def purchase_products(data: PurchaseIn, db: AsyncSession = Depends(get_db)):
    return await svc.purchase_products(db, data)


@router.post("/purchases/refunds", response_model=BatchRefundOut, summary="Refund purchased products from a batch")
async def refund_batch(data: BatchRefundIn, db: AsyncSession = Depends(get_db)):
    return await svc.refund_batch_products(db, data)


@router.get("/products/available", response_model=list[AvailableProductOut], summary="Fetch available products for ordering")
async def available_products(db: AsyncSession = Depends(get_db)):
    return await svc.get_available_products(db)


@router.post("/orders", response_model=OrderOut, summary="Create a client order (FIFO batch assignment)")
async def create_order(data: OrderIn, db: AsyncSession = Depends(get_db)):
    return await svc.create_order(db, data)


@router.get("/storage/remaining", response_model=list[StorageProductOut], summary="Remaining quantities in storage up to a date")
async def remaining_quantities(
    date: datetime = Query(..., description="ISO datetime, e.g. 2024-12-31T23:59:59"),
    db: AsyncSession = Depends(get_db),
):
    return await svc.get_remaining_quantities(db, date)


@router.get("/batches/profit", response_model=list[BatchProfitOut], summary="Profit per batch (net of all refunds)")
async def profit_per_batch(db: AsyncSession = Depends(get_db)):
    return await svc.get_profit_per_batch(db)
