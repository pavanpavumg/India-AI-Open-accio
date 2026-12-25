"""Async background order lifecycle simulator: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED."""

import asyncio
import logging
import random
from typing import Optional

from sqlmodel import Session, select

from app.config import settings
from app.db import engine
from app.models import Order, utcnow


logger = logging.getLogger(__name__)

ORDER_PIPELINE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
TERMINAL_STATES = {"DELIVERED", "CANCELLED"}

DELIVERY_PARTNERS = [
    "Rohan K. (4.9★)",
    "Priya M. (4.8★)",
    "Vikram S. (4.9★)",
    "Ananya R. (4.7★)",
]

STAGE_NOTES = {
    "ACCEPTED": "Restaurant accepted your order and assigned kitchen prep.",
    "PREPARING": "Chef is freshly preparing your dishes.",
    "OUT_FOR_DELIVERY": "Delivery partner picked up your order and is en route.",
    "DELIVERED": "Order delivered safely. Enjoy your meal!",
}


def advance_order_state(order: Order) -> bool:
    """Advance one active order by a single lifecycle stage."""
    if order.status in TERMINAL_STATES:
        return False

    try:
        idx = ORDER_PIPELINE.index(order.status)
    except ValueError:
        return False

    if idx + 1 >= len(ORDER_PIPELINE):
        return False

    next_status = ORDER_PIPELINE[idx + 1]
    now = utcnow()
    order.status = next_status
    order.updated_at = now

    if next_status == "ACCEPTED" and not order.delivery_partner:
        order.delivery_partner = random.choice(DELIVERY_PARTNERS)
    if next_status == "PREPARING":
        order.eta_minutes = max(8, int(order.eta_minutes * 0.65))
    elif next_status == "OUT_FOR_DELIVERY":
        order.eta_minutes = max(3, int(order.eta_minutes * 0.35))
    elif next_status == "DELIVERED":
        order.eta_minutes = 0

    history = list(order.status_history or [])
    history.append(
        {
            "status": next_status,
            "timestamp": now.isoformat(),
            "note": STAGE_NOTES.get(next_status, f"Moved to {next_status}."),
        }
    )
    order.status_history = history
    return True


class OrderSimulator:
    """Background asyncio worker progressing active orders."""

    def __init__(self, tick_seconds: float = settings.SIMULATOR_TICK_SECONDS) -> None:
        self.tick_seconds = tick_seconds
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="order-lifecycle-simulator")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick_once()
            except Exception as exc:
                logger.warning("Order simulator tick error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.tick_seconds)
            except asyncio.TimeoutError:
                continue

    def tick_once(self) -> int:
        advanced = 0
        with Session(engine) as session:
            active_orders = session.exec(
                select(Order).where(Order.status.not_in(list(TERMINAL_STATES)))
            ).all()
            for order in active_orders:
                if advance_order_state(order):
                    session.add(order)
                    advanced += 1
            if advanced:
                session.commit()
        return advanced


order_simulator = OrderSimulator()
