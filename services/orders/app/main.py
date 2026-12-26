from contextlib import asynccontextmanager
from decimal import Decimal
from fastapi import FastAPI, Depends, Header, HTTPException, Response
from sqlalchemy.orm import Session
import httpx

from . import schemas
from . import models
from .config import settings
from .database import Base, engine, get_db

_http_client: httpx.Client | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    global _http_client
    _http_client = httpx.Client(
        base_url=settings.products_service_url,
        timeout=5.0,
    )
    try:
        yield
    finally:
        _http_client.close()

app = FastAPI(title="Orders Service", lifespan=lifespan)

def get_http_client() -> httpx.Client:
    assert _http_client is not None, "http client not initialized"
    return _http_client

def require_user(x_user_id: str | None = Header(default=None)) -> int:
    """Gateway injects X-User-Id after validating the JWT. Missing -> 401."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Missing X-User-Id (must go through gateway)")
    try:
        return int(x_user_id)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid X-User-Id")

@app.get("/health")
def health():
    return {"status": "ok", "service": "orders"}

@app.post("/orders", response_model=schemas.OrderResponse, status_code=201)
def create_order(
    payload: schemas.OrderCreate,
    db: Session = Depends(get_db),
    user_id: int = Depends(require_user),
    http: httpx.Client = Depends(get_http_client),
):
    # 1. Ask products service: is there stock, and what's the price?
    try:
        resp = http.get(
            f"/products/{payload.product_id}/stock",
            params={"qty": payload.quantity},
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"Products service unreachable: {exc}")

    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail="Product not found")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Products service error ({resp.status_code})")

    data = resp.json()
    if not data.get("available"):
        raise HTTPException(
            status_code=409,
            detail=f"Insufficient stock (available: {data.get('stock', 0)})",
        )

    # 2. Snapshot price and create the order
    unit_price = Decimal(str(data["unit_price"]))
    total_price = unit_price * payload.quantity

    order = models.Order(
        user_id=user_id,
        product_id=payload.product_id,
        quantity=payload.quantity,
        unit_price=unit_price,
        total_price=total_price,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order

@app.get("/orders", response_model=list[schemas.OrderResponse])
def list_my_orders(
    db: Session = Depends(get_db),
    user_id: int = Depends(require_user),
):
    return (
        db.query(models.Order)
        .filter(models.Order.user_id == user_id)
        .order_by(models.Order.id.desc())
        .all()
    )

@app.get("/orders/{order_id}", response_model=schemas.OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(require_user),
):
    order = db.get(models.Order, order_id)
    # Return 404 (not 403) if it belongs to someone else — don't leak existence.
    if not order or order.user_id != user_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order