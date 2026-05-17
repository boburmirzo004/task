from fastapi import FastAPI
from contextlib import asynccontextmanager

from app.database import engine
from app.models.models import Base
from app.routers.inventory import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(
    title="Inventory Management API",
    description="Purchase, store, sell, and track products with full refund support.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(router, prefix="/api/v1", tags=["Inventory"])


@app.get("/health")
async def health():
    return {"status": "ok"}
