from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime
from decimal import Decimal

class PurchaseItemIn(BaseModel):
    product_id: int
    storage_id:int
    qty: int =Field(gt=0)
    purchase_price: Decimal = Field(gt=0)

class PurchaseIn(BaseModel):
    provider_id: int
    notes: Optional[str] = None
    items: List[PurchaseItemIn]


class PurchaseItemOut(BaseModel):
    product_id: int
    storage_id: int
    qty_purchased: int
    purchase_price: Decimal

    class Config:
        from_attributes = True


class PurchaseOut(BaseModel):
    batch_id: int
    provider_id: int
    purchased_at: datetime
    items: List[PurchaseItemOut]

class BatchRefundItemIn(BaseModel):
    batch_item_id: int
    qty_refunded: int = Field(gt=0)

class BatchRefundIn(BaseModel):
    batch_id: int
    notes: Optional[str] = None
    items: List[BatchRefundItemIn]


class BatchRefundOut(BaseModel):
    refund_id: int
    batch_id: int
    refunded_at: datetime
    total_items_refunded: int

class AvailableProductOut(BaseModel):
    id: int
    name:str
    category_name: str
    price:Decimal
    qty: int


class OrderProductIn(BaseModel):
    id:int
    qty: int = Field(gt=0)


class OrderIn(BaseModel):
    client_id: int
    products: List[OrderProductIn]


class OrderItemOut(BaseModel):
    product_id: int
    product_name: str
    batch_item_id: int
    qty_sold: int
    selling_price: Decimal


class OrderOut(BaseModel):
    order_id: int
    client_id: int
    ordered_at: datetime
    items: List[OrderItemOut]

class StorageProductOut(BaseModel):
    product_id: int
    product_name: str
    storage_id: int
    storage_name: str
    remaining_qty: int

class BatchProfitOut(BaseModel):
    batch_id: int
    provider_name: str
    purchased_at: datetime
    total_cost: Decimal
    total_revenue: Decimal
    total_refunded_cost: Decimal
    total_client_refunds: Decimal
    net_profit: Decimal
