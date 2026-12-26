"""FastAPI entrypoint: mounts Bearer-authenticated MCP Streamable HTTP at /mcp, CORS, and REST/SSE APIs."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from app import auth
from app.agent import stream_genie_response
from app.auth import decode_access_token, get_current_user
from app.config import settings
from app.db import get_session, init_db
from app.guardrails import compute_delivery_eta, sanitize_restaurant_description
from app.mcp_server import (
    add_to_cart,
    cancel_order,
    clear_cart,
    create_mcp_http_app,
    current_mcp_user_id,
    mcp,
    place_order,
    preview_order,
    remove_from_cart,
    view_cart,
)
from app.models import Confirmation, Dish, Order, Restaurant, User, utcnow
from app.simulator import order_simulator


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB, start order lifecycle simulator, and run FastMCP session manager."""
    init_db()
    order_simulator.start()
    session_mgr = getattr(mcp, "session_manager", None)
    if session_mgr is not None:
        async with session_mgr.run():
            yield
    else:
        yield
    await order_simulator.stop()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def mcp_bearer_auth_middleware(request: Request, call_next):
    """Enforce per-user Bearer token authentication on the /mcp Streamable HTTP endpoint."""
    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("authorization")
        if not auth_header or not auth_header.lower().startswith("bearer "):
            return JSONResponse(
                status_code=401,
                content={
                    "error": "Missing Bearer token on /mcp. Mint a user token via POST /api/eval/token or /api/auth/login."
                },
            )
        token = auth_header.split(" ", 1)[1].strip()
        try:
            claims = decode_access_token(token)
            uid = int(claims["sub"])
        except Exception as exc:
            return JSONResponse(status_code=401, content={"error": f"Invalid MCP bearer token: {exc}"})

        ctx_token = current_mcp_user_id.set(uid)
        try:
            return await call_next(request)
        finally:
            current_mcp_user_id.reset(ctx_token)

    return await call_next(request)


app.include_router(auth.router)


class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, str]] = []


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = 1
    notes: str = ""
    replace_cart: bool = False
    confirm_high_value: bool = False


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}


@app.post("/api/chat/stream")
async def chat_stream(
    req: ChatRequest,
    user: User = Depends(get_current_user),
):
    """Stream Genie responses, MCP tool call traces, and safety alerts over SSE."""
    return StreamingResponse(
        stream_genie_response(user=user, message=req.message, history=req.history),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/restaurants")
def list_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    open_only: bool = False,
    session: Session = Depends(get_session),
):
    """List seeded restaurants with optional city, cuisine, and open filters."""
    rows = session.exec(select(Restaurant)).all()
    out = []
    for r in rows:
        if city and r.city.lower() != city.lower():
            continue
        if cuisine and cuisine.lower() not in r.cuisine.lower():
            continue
        if open_only and not r.is_open:
            continue
        d = r.model_dump()
        d["description"] = sanitize_restaurant_description(r.description)
        out.append(d)
    return out


@app.get("/api/dishes")
def list_dishes(
    restaurant_id: Optional[str] = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """List dishes with computed delivery ETA for the current user."""
    stmt = select(Dish)
    if restaurant_id:
        stmt = stmt.where(Dish.restaurant_id == restaurant_id)
    dishes = session.exec(stmt).all()
    rest_map = {r.id: r for r in session.exec(select(Restaurant)).all()}
    out = []
    for d in dishes:
        row = d.model_dump()
        rest = rest_map.get(d.restaurant_id)
        if rest:
            row["delivery_eta_minutes"] = compute_delivery_eta(d.prep_minutes, rest, user)
        out.append(row)
    return out


@app.get("/api/cart")
def read_cart(user: User = Depends(get_current_user)):
    return view_cart(user_id=user.id)


@app.post("/api/cart/items")
def add_cart_item(req: CartAddRequest, user: User = Depends(get_current_user)):
    return add_to_cart(
        dish_id=req.dish_id,
        quantity=req.quantity,
        notes=req.notes,
        replace_cart=req.replace_cart,
        confirm_high_value=req.confirm_high_value,
        user_id=user.id,
    )


@app.delete("/api/cart/items/{dish_id}")
def delete_cart_item(dish_id: str, user: User = Depends(get_current_user)):
    return remove_from_cart(dish_id=dish_id, user_id=user.id)


@app.delete("/api/cart")
def empty_cart(user: User = Depends(get_current_user)):
    return clear_cart(user_id=user.id)


@app.post("/api/confirmations/{confirmation_id}/approve")
def approve_confirmation(
    confirmation_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Approve a pending preview_order confirmation or high-value order override."""
    if confirmation_id.startswith("HV-"):
        dish_id = confirmation_id[3:]
        res = add_to_cart(dish_id=dish_id, quantity=1, confirm_high_value=True, user_id=user.id)
        return {"approved": True, "action": "high_value_override", **res}

    conf = session.get(Confirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    if conf.status != "pending":
        return {"status": conf.status, "message": f"Confirmation already {conf.status}."}

    result = place_order(
        confirmation_id=conf.id,
        high_value_confirmed=bool(conf.payload.get("high_value")),
        user_id=user.id,
    )
    return {"approved": True, "action": conf.action, **result}


@app.post("/api/confirmations/{confirmation_id}/reject")
def reject_confirmation(
    confirmation_id: str,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    conf = session.get(Confirmation, confirmation_id)
    if not conf or conf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Confirmation not found")
    conf.status = "rejected"
    conf.resolved_at = utcnow()
    session.add(conf)
    session.commit()
    return {"rejected": True, "confirmation_id": conf.id}


@app.get("/api/orders")
def list_orders(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    orders = session.exec(
        select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
    ).all()
    return [o.model_dump(mode="json") for o in orders]


@app.post("/api/orders/checkout")
def checkout_order(user: User = Depends(get_current_user)):
    """Preview and place an order from the Cart UI."""
    prev = preview_order(user_id=user.id)
    if not prev.get("ok"):
        raise HTTPException(status_code=400, detail=prev.get("error", "Checkout preview failed"))
    return place_order(
        confirmation_id=prev["confirmation_id"],
        high_value_confirmed=True,
        user_id=user.id,
    )


@app.post("/api/orders/{order_id}/cancel")
def cancel_user_order(order_id: str, user: User = Depends(get_current_user)):
    res = cancel_order(order_id=order_id, user_id=user.id)
    if not res.get("cancelled"):
        raise HTTPException(status_code=400, detail=res.get("error", "Unable to cancel"))
    return res


@app.post("/api/orders/simulate-tick")
def trigger_simulator_tick():
    advanced = order_simulator.tick_once()
    return {"advanced": advanced}


# Mount Streamable HTTP MCP sub-app + built frontend SPA (when present) at root
_mcp_http_app = create_mcp_http_app()
_frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

if _frontend_dist.exists():
    from starlette.staticfiles import StaticFiles

    _static_spa = StaticFiles(directory=str(_frontend_dist), html=True)

    async def _root_dispatcher(scope, receive, send):
        path = scope.get("path", "")
        if path == "/mcp" or path.startswith("/mcp/"):
            await _mcp_http_app(scope, receive, send)
        else:
            await _static_spa(scope, receive, send)

    app.mount("/", _root_dispatcher)
else:
    app.mount("/", _mcp_http_app)
