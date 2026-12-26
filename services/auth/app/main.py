from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from .....services.auth.app import models, schemas, security
from .database import Base, engine, get_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title="Auth Service", lifespan=lifespan)

@app.get("/health")
def health():
    return {"status": "ok", "service": "auth", "version": "v3"}

@app.get("/health23")
def health():
    return {"status": "ok", "service": "auth3"}

@app.post("/register", response_model=schemas.UserResponse, status_code=201)
def register(payload: schemas.RegisterRequest, db: Session = Depends(get_db)):
    user = models.User(
        username=payload.username,
        email=payload.email,
        password_hash=security.hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username or email already exists")
    db.refresh(user)
    return user

@app.post("/login", response_model=schemas.TokenResponse)
def login(payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == payload.username).first()
    if not user or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token, expires_in = security.create_access_token(user.id, user.username)
    return schemas.TokenResponse(access_token=token, expires_in=expires_in)

@app.post("/verify")
def verify(token: str):
    try:
        data = security.decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    return {"valid": True, "user_id": data.get("user_id"), "username": data.get("sub")}