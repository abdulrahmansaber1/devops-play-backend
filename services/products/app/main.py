from contextlib import asynccontextmanager
from decimal import Decimal
from fastapi import FastAPI, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from . import schemas
from . import models
from .database import Base, engine, get_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title="Products Service", lifespan=lifespan)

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
    return {"status": "ok", "service": "products"}

@app.get("/products", response_model=list[schemas.ProductResponse])
def list_products(db: Session = Depends(get_db)):
    return db.query(models.Product).order_by(models.Product.id).all()

@app.get("/products/{product_id}", response_model=schemas.ProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(models.Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

@app.post("/products", response_model=schemas.ProductResponse, status_code=201)
def create_product(
    payload: schemas.ProductCreate,
    db: Session = Depends(get_db),
    _user_id: int = Depends(require_user),
):
    product = models.Product(**payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product

@app.put("/products/{product_id}", response_model=schemas.ProductResponse)
def update_product(
    product_id: int,
    payload: schemas.ProductUpdate,
    db: Session = Depends(get_db),
    _user_id: int = Depends(require_user),
):
    product = db.get(models.Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(product, field, value)
    db.commit()
    db.refresh(product)
    return product

@app.delete("/products/{product_id}", status_code=204)
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    _user_id: int = Depends(require_user),
):
    product = db.get(models.Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    db.delete(product)
    db.commit()

@app.get("/products/{product_id}/stock", response_model=schemas.StockCheckResponse)
def check_stock(product_id: int, qty: int = 1, db: Session = Depends(get_db)):
    """Internal endpoint used by the orders service."""
    if qty < 1:
        raise HTTPException(status_code=400, detail="qty must be >= 1")
    product = db.get(models.Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return schemas.StockCheckResponse(
        product_id=product.id,
        available=product.stock >= qty,
        stock=product.stock,
        unit_price=product.price,
    )