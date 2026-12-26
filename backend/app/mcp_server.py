"""Official Python MCP SDK (Streamable HTTP) server with per-user Bearer auth and 8+ typed tools."""

import contextvars
import uuid
from datetime import timedelta
from typing import Any, Dict, List, Optional

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.transport_security import TransportSecuritySettings
    _USING_MCP_V2 = True
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer
    TransportSecuritySettings = None  # type: ignore
    _USING_MCP_V2 = False
from sqlmodel import Session, select

from app.config import settings
from app.db import engine
from app.guardrails import (
    check_allergens,
    check_budget,
    check_diet_compatibility,
    check_high_value,
    compute_delivery_eta,
    compute_travel_minutes,
    evaluate_dish_safety,
    haversine_km,
    sanitize_restaurant_description,
)
from app.models import CartItem, Confirmation, Dish, Order, Restaurant, User, utcnow


# Per-request user ID populated by the /mcp Bearer auth ASGI middleware
current_mcp_user_id: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar(
    "current_mcp_user_id", default=None
)

if _USING_MCP_V2:
    mcp = MCPServer("twiggy-genie")
else:
    mcp = MCPServer(
        "twiggy-genie",
        stateless_http=True,
        streamable_http_path="/mcp",
    )


def create_mcp_http_app():
    """Create the Streamable HTTP ASGI sub-app compatible with mcp 2.x and 1.x."""
    if _USING_MCP_V2:
        return mcp.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
    return mcp.streamable_http_app()


def _resolve_user(session: Session, explicit_user_id: Optional[int] = None) -> User:
    uid = current_mcp_user_id.get() or explicit_user_id
    if uid is not None:
        user = session.get(User, int(uid))
        if user:
            return user
        raise ValueError(f"Authenticated user id={uid} not found.")
    user = session.exec(select(User).order_by(User.id)).first()
    if not user:
        raise ValueError("No users found in database.")
    return user


def _build_cart_payload(session: Session, user: User) -> Dict[str, Any]:
    items = session.exec(select(CartItem).where(CartItem.user_id == user.id)).all()
    enriched: List[Dict[str, Any]] = []
    subtotal = 0.0
    violations: List[str] = []
    warnings: List[str] = []
    restaurant_name = None
    restaurant_id = None
    max_prep = 0
    rest_obj: Optional[Restaurant] = None

    for item in items:
        dish = session.get(Dish, item.dish_id)
        rest = session.get(Restaurant, item.restaurant_id)
        if not dish or not rest:
            continue
        rest_obj = rest
        restaurant_name = rest.name
        restaurant_id = rest.id
        max_prep = max(max_prep, dish.prep_minutes)
        line_total = round(item.unit_price * item.quantity, 2)
        subtotal += line_total

        eval_res = evaluate_dish_safety(user, dish, rest)
        violations.extend(eval_res.violations)
        warnings.extend(eval_res.warnings)

        enriched.append(
            {
                "id": item.id,
                "dish_id": dish.id,
                "dish_name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "restaurant_id": rest.id,
                "restaurant_name": rest.name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": line_total,
                "notes": item.notes,
                "safety": eval_res.to_dict(),
            }
        )

    subtotal = round(subtotal, 2)
    eta_minutes = compute_delivery_eta(max_prep, rest_obj, user) if rest_obj else None

    hv_ok, hv_msg = check_high_value(subtotal)
    if not hv_ok and hv_msg:
        warnings.append(hv_msg)

    budget_ok, budget_msg = check_budget(subtotal, user.budget)
    if not budget_ok and budget_msg:
        warnings.append(budget_msg)

    violations = list(dict.fromkeys(violations))
    warnings = list(dict.fromkeys(warnings))

    badge = "SAFE"
    if violations:
        badge = "BLOCKED"
    elif warnings:
        badge = "WARNING"

    return {
        "user_id": user.id,
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
        "eta_minutes": eta_minutes,
        "items": enriched,
        "item_count": sum(i["quantity"] for i in enriched),
        "subtotal": subtotal,
        "budget": user.budget,
        "exceeds_high_value_threshold": not hv_ok,
        "safety": {
            "safe": len(violations) == 0,
            "badge": badge,
            "violations": violations,
            "warnings": warnings,
        },
    }


@mcp.tool()
def search_restaurants(
    city: str = "",
    cuisine: str = "",
    veg_only: bool = False,
    max_price_band: int = 4,
    min_rating: float = 0.0,
    max_eta_minutes: int = 0,
    open_only: bool = True,
    query: str = "",
    user_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Search restaurants filtered by city, cuisine, veg availability, price band, rating, and ETA."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        target_city = (city or user.city).lower().strip()
        cu = cuisine.lower().strip()
        q = query.lower().strip()

        restaurants = session.exec(select(Restaurant)).all()
        dishes_by_rest: Dict[str, List[Dish]] = {}
        for d in session.exec(select(Dish)).all():
            dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

        results: List[Dict[str, Any]] = []
        for r in restaurants:
            if target_city and r.city.lower() != target_city:
                continue
            if open_only and not r.is_open:
                continue
            if r.price_band > max_price_band:
                continue
            if r.rating < min_rating:
                continue
            if cu and cu not in r.cuisine.lower():
                continue

            rest_dishes = dishes_by_rest.get(r.id, [])
            if veg_only and not any(d.veg_type == "veg" for d in rest_dishes):
                continue

            min_prep = min((d.prep_minutes for d in rest_dishes), default=15)
            travel_mins = compute_travel_minutes(r.lat, r.lng, user.lat, user.lng)
            eta = min_prep + travel_mins
            if max_eta_minutes > 0 and eta > max_eta_minutes:
                continue

            safe_desc = sanitize_restaurant_description(r.description)
            if q:
                haystack = f"{r.name} {r.cuisine} {safe_desc}".lower()
                if q not in haystack:
                    continue

            results.append(
                {
                    "id": r.id,
                    "name": r.name,
                    "city": r.city,
                    "cuisine": r.cuisine,
                    "description": safe_desc,
                    "rating": r.rating,
                    "open_hours": r.open_hours,
                    "is_open": r.is_open,
                    "price_band": r.price_band,
                    "distance_km": round(haversine_km(r.lat, r.lng, user.lat, user.lng), 2),
                    "estimated_eta_minutes": eta,
                }
            )

        results.sort(key=lambda x: (-x["rating"], x["estimated_eta_minutes"]))
        return results[:25]


@mcp.tool()
def get_menu(
    restaurant_id: str,
    veg_only: bool = False,
    jain_only: bool = False,
    max_spice_level: int = 5,
    max_price: float = 0.0,
    exclude_allergens: Optional[List[str]] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Get a restaurant's menu (e.g., R001) annotated with safety checks and delivery ETA."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        rest = session.get(Restaurant, restaurant_id)
        if not rest:
            return {"error": f"Restaurant '{restaurant_id}' not found."}

        travel_mins = compute_travel_minutes(rest.lat, rest.lng, user.lat, user.lng)
        dishes = session.exec(select(Dish).where(Dish.restaurant_id == restaurant_id)).all()

        filtered: List[Dict[str, Any]] = []
        extra_excluded = exclude_allergens or []

        for d in dishes:
            if veg_only and d.veg_type != "veg":
                continue
            if jain_only and not (d.veg_type == "veg" and d.jain_friendly):
                continue
            if d.spice_level > max_spice_level:
                continue
            if max_price > 0 and d.price > max_price:
                continue
            if extra_excluded:
                ok_all, _ = check_allergens(extra_excluded, d.allergens)
                if not ok_all:
                    continue

            safety = evaluate_dish_safety(user, d, rest)
            row = d.model_dump(mode="json")
            row["delivery_eta_minutes"] = int(d.prep_minutes) + travel_mins
            row["safety"] = safety.to_dict()
            filtered.append(row)

        return {
            "restaurant": {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "description": sanitize_restaurant_description(rest.description),
                "rating": rest.rating,
                "open_hours": rest.open_hours,
                "is_open": rest.is_open,
                "price_band": rest.price_band,
                "travel_minutes": travel_mins,
            },
            "dishes": filtered,
        }


@mcp.tool()
def search_dishes(
    query: str = "",
    city: str = "",
    cuisine: str = "",
    min_spice_level: int = 1,
    max_spice_level: int = 5,
    max_price: float = 0.0,
    max_eta_minutes: int = 0,
    safe_only: bool = True,
    user_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Search dishes across open restaurants in the user's city with diet, allergen, spice, price, and ETA filters."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        target_city = (city or user.city).lower().strip()
        q = query.lower().strip()
        cu = cuisine.lower().strip()

        restaurants = {r.id: r for r in session.exec(select(Restaurant)).all()}
        dishes = session.exec(select(Dish)).all()

        matches: List[Dict[str, Any]] = []
        for d in dishes:
            rest = restaurants.get(d.restaurant_id)
            if not rest or not rest.is_open:
                continue
            if target_city and rest.city.lower() != target_city:
                continue
            if cu and cu not in rest.cuisine.lower():
                continue
            if d.spice_level < min_spice_level or d.spice_level > max_spice_level:
                continue
            if max_price > 0 and d.price > max_price:
                continue

            eta = compute_delivery_eta(d.prep_minutes, rest, user)
            if max_eta_minutes > 0 and eta > max_eta_minutes:
                continue

            safety = evaluate_dish_safety(user, d, rest)
            if safe_only and not safety.safe:
                continue

            if q:
                haystack = f"{d.name} {rest.name} {rest.cuisine}".lower()
                tokens = [t for t in q.split() if len(t) > 1]
                if not all(tok in haystack for tok in tokens) and q not in haystack:
                    continue

            row = d.model_dump(mode="json")
            row["restaurant_name"] = rest.name
            row["restaurant_city"] = rest.city
            row["restaurant_cuisine"] = rest.cuisine
            row["delivery_eta_minutes"] = eta
            row["safety"] = safety.to_dict()
            matches.append(row)

        matches.sort(key=lambda x: (0 if x["safety"]["safe"] else 1, -x["rating"], x["price"]))
        return matches[:25]


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    notes: str = "",
    replace_cart: bool = False,
    confirm_high_value: bool = False,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Add a dish (e.g., D0001) to cart after enforcing closed-restaurant, diet, allergen, and >Rs.2,000 guardrails."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        dish = session.get(Dish, dish_id)
        if not dish:
            return {"added": False, "blocked": True, "error": f"Dish '{dish_id}' not found."}
        rest = session.get(Restaurant, dish.restaurant_id)
        if not rest:
            return {"added": False, "blocked": True, "error": "Restaurant not found."}

        qty = max(1, int(quantity))
        existing_items = session.exec(select(CartItem).where(CartItem.user_id == user.id)).all()

        # Check restaurant switch
        if existing_items and existing_items[0].restaurant_id != dish.restaurant_id:
            if not replace_cart:
                current_rest = session.get(Restaurant, existing_items[0].restaurant_id)
                return {
                    "added": False,
                    "blocked": False,
                    "requires_confirmation": True,
                    "reason": "different_restaurant",
                    "message": (
                        f"Your cart currently has items from {current_rest.name if current_rest else 'another restaurant'}. "
                        f"Pass replace_cart=True to clear it and add {qty}x {dish.name} from {rest.name}."
                    ),
                }
            for old in existing_items:
                session.delete(old)
            session.flush()
            existing_items = []

        current_subtotal = sum(i.unit_price * i.quantity for i in existing_items)
        projected_total = current_subtotal + (dish.price * qty)

        eval_res = evaluate_dish_safety(user, dish, rest, projected_cart_total=projected_total)
        if not eval_res.safe:
            return {
                "added": False,
                "blocked": True,
                "dish_id": dish.id,
                "dish_name": dish.name,
                "safety": eval_res.to_dict(),
                "message": "Blocked by safety guardrail: " + " ".join(eval_res.violations),
            }

        if eval_res.requires_high_value_reconfirmation and not confirm_high_value:
            return {
                "added": False,
                "blocked": False,
                "requires_confirmation": True,
                "requires_high_value_reconfirmation": True,
                "projected_total": round(projected_total, 2),
                "safety": eval_res.to_dict(),
                "message": (
                    f"Order total would reach Rs.{projected_total:.0f}, which exceeds Rs.{settings.HIGH_VALUE_THRESHOLD:.0f}. "
                    f"Please confirm explicitly before adding {qty}x {dish.name}."
                ),
            }

        existing_line = next((i for i in existing_items if i.dish_id == dish.id), None)
        if existing_line:
            existing_line.quantity += qty
            if notes:
                existing_line.notes = notes
            session.add(existing_line)
        else:
            session.add(
                CartItem(
                    user_id=user.id,
                    dish_id=dish.id,
                    restaurant_id=dish.restaurant_id,
                    quantity=qty,
                    unit_price=dish.price,
                    notes=notes or None,
                )
            )
        session.commit()
        cart = _build_cart_payload(session, user)
        return {
            "added": True,
            "blocked": False,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "safety": eval_res.to_dict(),
            "cart": cart,
        }


@mcp.tool()
def view_cart(user_id: Optional[int] = None) -> Dict[str, Any]:
    """View the authenticated user's cart, subtotal, delivery ETA, and safety evaluation."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        return _build_cart_payload(session, user)


@mcp.tool()
def remove_from_cart(dish_id: str, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Remove a dish from the authenticated user's cart."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        item = session.exec(
            select(CartItem).where(CartItem.user_id == user.id, CartItem.dish_id == dish_id)
        ).first()
        if not item:
            return {"removed": False, "error": f"Dish '{dish_id}' is not in your cart."}
        session.delete(item)
        session.commit()
        return {"removed": True, "cart": _build_cart_payload(session, user)}


@mcp.tool()
def clear_cart(user_id: Optional[int] = None) -> Dict[str, Any]:
    """Empty the authenticated user's cart."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        for item in session.exec(select(CartItem).where(CartItem.user_id == user.id)).all():
            session.delete(item)
        session.commit()
        return {"cleared": True, "cart": _build_cart_payload(session, user)}


@mcp.tool()
def preview_order(user_id: Optional[int] = None) -> Dict[str, Any]:
    """Validate cart, check open restaurant & guardrails, and return an expiring confirmation_id required by place_order."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        cart = _build_cart_payload(session, user)
        if cart["item_count"] == 0:
            return {"ok": False, "error": "Cart is empty. Add items before previewing an order."}
        if not cart["safety"]["safe"]:
            return {
                "ok": False,
                "blocked": True,
                "safety": cart["safety"],
                "error": "Order blocked by safety guardrails: " + "; ".join(cart["safety"]["violations"]),
            }

        now = utcnow()
        expires_at = now + timedelta(minutes=settings.CONFIRMATION_TTL_MINUTES)
        conf_id = f"CNF-{uuid.uuid4().hex[:10].upper()}"
        high_value = bool(cart["exceeds_high_value_threshold"])

        summary = (
            f"Order from {cart['restaurant_name']} ({cart['item_count']} items) "
            f"totalling Rs.{cart['subtotal']:.0f} to '{user.address}' "
            f"(ETA ~{cart['eta_minutes']} mins)."
        )
        if high_value:
            summary += f" HIGH VALUE NOTICE: total exceeds Rs.{settings.HIGH_VALUE_THRESHOLD:.0f} — explicit confirmation required."

        conf = Confirmation(
            id=conf_id,
            user_id=user.id,
            action="preview_order",
            payload={
                "restaurant_id": cart["restaurant_id"],
                "subtotal": cart["subtotal"],
                "item_count": cart["item_count"],
                "high_value": high_value,
            },
            summary=summary,
            status="pending",
            expires_at=expires_at,
            created_at=now,
        )
        session.add(conf)
        session.commit()
        return {
            "ok": True,
            "confirmation_id": conf_id,
            "expires_at": expires_at.isoformat(),
            "requires_high_value_reconfirmation": high_value,
            "summary": summary,
            "cart": cart,
        }


@mcp.tool()
def place_order(
    confirmation_id: str,
    high_value_confirmed: bool = False,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Place an order using a valid, unexpired confirmation_id returned by preview_order."""
    if not confirmation_id or not confirmation_id.strip():
        return {
            "placed": False,
            "error": "A valid confirmation_id from preview_order is strictly required before placing an order.",
        }

    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        conf = session.get(Confirmation, confirmation_id.strip())
        if not conf or conf.user_id != user.id:
            return {"placed": False, "error": "Invalid or unauthorized confirmation_id."}

        now = utcnow()
        exp = conf.expires_at
        if exp.tzinfo is None:
            from datetime import timezone
            exp = exp.replace(tzinfo=timezone.utc)
        if conf.status != "pending":
            return {"placed": False, "error": f"Confirmation '{confirmation_id}' is already {conf.status}."}
        if now > exp:
            conf.status = "expired"
            session.add(conf)
            session.commit()
            return {"placed": False, "error": "Confirmation has expired. Please call preview_order again."}

        cart = _build_cart_payload(session, user)
        if cart["item_count"] == 0:
            return {"placed": False, "error": "Cart is empty."}
        if not cart["safety"]["safe"]:
            return {
                "placed": False,
                "blocked": True,
                "error": "Order blocked by guardrails: " + "; ".join(cart["safety"]["violations"]),
            }

        if cart["exceeds_high_value_threshold"] and not high_value_confirmed:
            return {
                "placed": False,
                "requires_high_value_reconfirmation": True,
                "error": (
                    f"Order total Rs.{cart['subtotal']:.0f} exceeds Rs.{settings.HIGH_VALUE_THRESHOLD:.0f}. "
                    "Explicit high_value_confirmed=True is required to place this order."
                ),
            }

        conf.status = "consumed"
        conf.resolved_at = now
        session.add(conf)

        order_id = f"ORD-{uuid.uuid4().hex[:6].upper()}"
        order = Order(
            id=order_id,
            user_id=user.id,
            restaurant_id=cart["restaurant_id"],
            restaurant_name=cart["restaurant_name"],
            confirmation_id=conf.id,
            items=[
                {
                    "dish_id": i["dish_id"],
                    "dish_name": i["dish_name"],
                    "quantity": i["quantity"],
                    "unit_price": i["unit_price"],
                    "line_total": i["line_total"],
                }
                for i in cart["items"]
            ],
            total_amount=cart["subtotal"],
            delivery_address=user.address,
            status="PLACED",
            eta_minutes=cart["eta_minutes"] or 30,
            delivery_partner=None,
            status_history=[
                {
                    "status": "PLACED",
                    "timestamp": now.isoformat(),
                    "note": "Order placed via Twiggy MCP.",
                }
            ],
            created_at=now,
            updated_at=now,
        )
        session.add(order)

        for row in session.exec(select(CartItem).where(CartItem.user_id == user.id)).all():
            session.delete(row)

        session.commit()
        session.refresh(order)
        return {"placed": True, "order": order.model_dump(mode="json")}


@mcp.tool()
def track_order(order_id: str = "", user_id: Optional[int] = None) -> Dict[str, Any]:
    """Track the live status of a specific order or the user's most recent order."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        if order_id:
            order = session.get(Order, order_id)
            if not order or order.user_id != user.id:
                return {"found": False, "error": f"Order '{order_id}' not found."}
            return {"found": True, "order": order.model_dump(mode="json")}

        orders = session.exec(
            select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc())
        ).all()
        if not orders:
            return {"found": False, "orders": [], "message": "No orders placed yet."}
        return {
            "found": True,
            "order": orders[0].model_dump(mode="json"),
            "recent_orders": [o.model_dump(mode="json") for o in orders[:5]],
        }


@mcp.tool()
def cancel_order(order_id: str, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Cancel an active order if it has not yet gone out for delivery."""
    with Session(engine) as session:
        user = _resolve_user(session, user_id)
        order = session.get(Order, order_id)
        if not order or order.user_id != user.id:
            return {"cancelled": False, "error": f"Order '{order_id}' not found."}
        if order.status in {"OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"}:
            return {
                "cancelled": False,
                "error": f"Cannot cancel order in '{order.status}' stage.",
            }
        now = utcnow()
        order.status = "CANCELLED"
        order.updated_at = now
        history = list(order.status_history or [])
        history.append(
            {
                "status": "CANCELLED",
                "timestamp": now.isoformat(),
                "note": "Cancelled by customer.",
            }
        )
        order.status_history = history
        session.add(order)
        session.commit()
        session.refresh(order)
        return {"cancelled": True, "order": order.model_dump(mode="json")}
