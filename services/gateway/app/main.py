from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Response
import httpx
import jwt

from .config import settings

# Headers we must NOT forward between hops (RFC 7230 hop-by-hop)
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade",
}

# Headers we drop from the *response* because httpx already handled them:
#  - content-encoding: httpx decompresses resp.content, so re-advertising gzip breaks the client
#  - content-length:   Response() recomputes it for the new body
STRIP_RESPONSE_HEADERS = {"content-encoding", "content-length", "transfer-encoding"}

_http: httpx.AsyncClient | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _http
    _http = httpx.AsyncClient(timeout=10.0)
    try:
        yield
    finally:
        await _http.aclose()

app = FastAPI(title="API Gateway", lifespan=lifespan)

# ---------------- routing helpers ----------------

def get_upstream(path: str) -> tuple[str, str] | None:
    """Map an incoming path to (base_url, rewritten_path). None -> 404."""
    if path == "/auth" or path.startswith("/auth/"):
        return settings.auth_service_url, path[len("/auth"):] or "/"
    if path == "/products" or path.startswith("/products/"):
        return settings.products_service_url, path
    if path == "/orders" or path.startswith("/orders/"):
        return settings.orders_service_url, path
    return None

def require_auth(method: str, path: str) -> bool:
    """True if the route requires a valid JWT."""
    # Public routes
    if method == "POST" and path in ("/auth/register", "/auth/login", "/auth/verify"):
        return False
    if method == "GET" and (path == "/products" or path.startswith("/products/")):
        return False
    return True

# ---------------- health & root ----------------

@app.get("/health")
async def gateway_health():
    return {"status": "ok", "service": "gateway"}

@app.get("/")
async def root():
    return {
        "service": "gateway",
        "routes": {
            "/auth/*": "auth service",
            "/products/*": "products service",
            "/orders/*": "orders service",
            "/health": "gateway health",
        },
    }

# ---------------- catch-all proxy ----------------

@app.api_route(
    "/{full_path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
)
async def proxy(full_path: str, request: Request):
    assert _http is not None
    path = "/" + full_path
    method = request.method

    upstream = get_upstream(path)
    if upstream is None:
        raise HTTPException(status_code=404, detail="Route not found")
    base_url, upstream_path = upstream

    # --- JWT verification ---
    user_id: int | None = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        try:
            payload = jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
            )
            user_id = int(payload["user_id"])
        except jwt.ExpiredSignatureError:
            if require_auth(method, path):
                raise HTTPException(status_code=401, detail="Token expired")
        except (jwt.InvalidTokenError, KeyError, ValueError):
            if require_auth(method, path):
                raise HTTPException(status_code=401, detail="Invalid token")
    elif require_auth(method, path):
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    # --- build forwarded headers ---
    # Drop hop-by-hop, host (httpx sets it), content-length (httpx recomputes),
    # and any client-supplied X-User-Id (SECURITY: never trust the client).
    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in HOP_BY_HOP
        and k.lower() not in ("host", "content-length", "x-user-id")
    }
    if user_id is not None:
        headers["X-User-Id"] = str(user_id)

    body = await request.body()
    url = base_url.rstrip("/") + upstream_path
    params = list(request.query_params.multi_items())  # preserve repeated params

    try:
        resp = await _http.request(
            method=method,
            url=url,
            headers=headers,
            content=body,
            params=params,
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"Upstream unreachable: {exc}")

    # --- forward response ---
    resp_headers = {
        k: v
        for k, v in resp.headers.items()
        if k.lower() not in HOP_BY_HOP
        and k.lower() not in STRIP_RESPONSE_HEADERS
    }

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        headers=resp_headers,
    )