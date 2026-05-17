from sqlalchemy import (
    Column, Integer, String, Numeric, ForeignKey,
    DateTime, Boolean, Text
)
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.sql import func

Base = declarative_base()


class Provider(Base):
    __tablename__ = "providers"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    contact_info = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    categories = relationship("Category", back_populates="provider")
    batches = relationship("Batch", back_populates="provider")


class Category(Base):
    """
    Supports parent-child relationships.
    Root categories are tied to a provider.
    Example: Ahmad Tea (root) -> Black Tea, Green Tea (children)
    """
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    parent_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    # Only root categories have a provider
    provider_id = Column(Integer, ForeignKey("providers.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    provider = relationship("Provider", back_populates="categories")
    parent = relationship("Category", remote_side=[id], back_populates="children")
    children = relationship("Category", back_populates="parent")
    products = relationship("Product", back_populates="category")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)  # Selling price
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    category = relationship("Category", back_populates="products")
    batch_items = relationship("BatchItem", back_populates="product")
    order_items = relationship("OrderItem", back_populates="product")


class Storage(Base):
    __tablename__ = "storages"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    location = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    batch_items = relationship("BatchItem", back_populates="storage")


class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    contact_info = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    orders = relationship("Order", back_populates="client")


class Batch(Base):
    """
    A batch = one purchase from a provider.
    Multiple products can be in one batch.
    """
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True)
    provider_id = Column(Integer, ForeignKey("providers.id"), nullable=False)
    purchased_at = Column(DateTime(timezone=True), server_default=func.now())
    notes = Column(Text, nullable=True)

    provider = relationship("Provider", back_populates="batches")
    items = relationship("BatchItem", back_populates="batch")
    refunds = relationship("BatchRefund", back_populates="batch")


class BatchItem(Base):
    """
    A single product line inside a batch.
    Tracks how many units were bought, refunded, and where they are stored.
    """
    __tablename__ = "batch_items"

    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    storage_id = Column(Integer, ForeignKey("storages.id"), nullable=False)
    qty_purchased = Column(Integer, nullable=False)
    purchase_price = Column(Numeric(10, 2), nullable=False)  # Cost per unit
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    batch = relationship("Batch", back_populates="items")
    product = relationship("Product", back_populates="batch_items")
    storage = relationship("Storage", back_populates="batch_items")
    refund_items = relationship("BatchRefundItem", back_populates="batch_item")
    order_items = relationship("OrderItem", back_populates="batch_item")


class BatchRefund(Base):
    """Refund header — returned products back to provider."""
    __tablename__ = "batch_refunds"

    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    refunded_at = Column(DateTime(timezone=True), server_default=func.now())
    notes = Column(Text, nullable=True)

    batch = relationship("Batch", back_populates="refunds")
    items = relationship("BatchRefundItem", back_populates="refund")


class BatchRefundItem(Base):
    """Line-level detail of a batch refund (partial or full)."""
    __tablename__ = "batch_refund_items"

    id = Column(Integer, primary_key=True)
    refund_id = Column(Integer, ForeignKey("batch_refunds.id"), nullable=False)
    batch_item_id = Column(Integer, ForeignKey("batch_items.id"), nullable=False)
    qty_refunded = Column(Integer, nullable=False)

    refund = relationship("BatchRefund", back_populates="items")
    batch_item = relationship("BatchItem", back_populates="refund_items")


class Order(Base):
    """A sale to a client."""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    ordered_at = Column(DateTime(timezone=True), server_default=func.now())
    notes = Column(Text, nullable=True)

    client = relationship("Client", back_populates="orders")
    items = relationship("OrderItem", back_populates="order")
    refunds = relationship("OrderRefund", back_populates="order")


class OrderItem(Base):
    """
    One product line in a client order.
    Links to a specific batch_item for FIFO tracking (oldest stock first).
    """
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    batch_item_id = Column(Integer, ForeignKey("batch_items.id"), nullable=False)
    qty_sold = Column(Integer, nullable=False)
    selling_price = Column(Numeric(10, 2), nullable=False)  # Price at time of sale

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")
    batch_item = relationship("BatchItem", back_populates="order_items")
    refund_items = relationship("OrderRefundItem", back_populates="order_item")


class OrderRefund(Base):
    """Refund header — client returns products back to us."""
    __tablename__ = "order_refunds"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    refunded_at = Column(DateTime(timezone=True), server_default=func.now())
    notes = Column(Text, nullable=True)

    order = relationship("Order", back_populates="refunds")
    items = relationship("OrderRefundItem", back_populates="refund")


class OrderRefundItem(Base):
    """Line-level detail of a client refund (partial or full)."""
    __tablename__ = "order_refund_items"

    id = Column(Integer, primary_key=True)
    refund_id = Column(Integer, ForeignKey("order_refunds.id"), nullable=False)
    order_item_id = Column(Integer, ForeignKey("order_items.id"), nullable=False)
    qty_refunded = Column(Integer, nullable=False)

    refund = relationship("OrderRefund", back_populates="items")
    order_item = relationship("OrderItem", back_populates="refund_items")
