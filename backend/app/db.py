"""Database engine, session management, password hashing, and official dataset seeding."""

import hashlib
import hmac
import json
import os
from typing import Generator, Tuple

from sqlmodel import Session, SQLModel, create_engine, select

from app.config import settings
from app.models import Dish, Restaurant, User


connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, echo=False, connect_args=connect_args)

CITY_COORDS: dict[str, Tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

CITY_DEFAULT_ADDRESSES: dict[str, str] = {
    "bengaluru": "100 Feet Road, Indiranagar, Bengaluru",
    "mumbai": "Linking Road, Bandra West, Mumbai",
    "delhi": "Connaught Place, New Delhi",
    "hyderabad": "Jubilee Hills Road No. 36, Hyderabad",
    "chennai": "Nungambakkam High Road, Chennai",
    "pune": "Lane 7, Koregaon Park, Pune",
}


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored salt$digest hash."""
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(digest, expected)


def city_defaults(city: str) -> Tuple[float, float, str]:
    """Return canonical coordinates and default address for a supported city."""
    key = (city or "Bengaluru").strip().lower()
    lat, lng = CITY_COORDS.get(key, CITY_COORDS["bengaluru"])
    addr = CITY_DEFAULT_ADDRESSES.get(key, f"MG Road, {city or 'Bengaluru'}")
    return lat, lng, addr


DEMO_USERS = [
    {
        "email": "aarav@twiggy.local",
        "name": "Aarav Sharma",
        "city": "Bengaluru",
        "address": "100 Feet Road, Indiranagar, Bengaluru",
        "lat": 12.9716,
        "lng": 77.5946,
        "diet": "veg",
        "allergens": ["peanut"],
        "budget": 500.0,
        "max_eta_minutes": 40,
    },
    {
        "email": "meera@twiggy.local",
        "name": "Meera Nair",
        "city": "Mumbai",
        "address": "Linking Road, Bandra West, Mumbai",
        "lat": 19.0760,
        "lng": 72.8777,
        "diet": "jain",
        "allergens": ["gluten"],
        "budget": 600.0,
        "max_eta_minutes": 45,
    },
    {
        "email": "kabir@twiggy.local",
        "name": "Kabir Verma",
        "city": "Delhi",
        "address": "Connaught Place, New Delhi",
        "lat": 28.6139,
        "lng": 77.2090,
        "diet": "nonveg",
        "allergens": ["shellfish"],
        "budget": 800.0,
        "max_eta_minutes": 45,
    },
]


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLModel session."""
    with Session(engine) as session:
        yield session


def seed_database(session: Session) -> None:
    """Idempotently load 120 restaurants, 3,000 dishes, and demo users."""
    existing_rest_count = session.exec(select(Restaurant.id)).first()
    if not existing_rest_count:
        restaurants_path = settings.SEED_DATA_DIR / "restaurants.json"
        if restaurants_path.exists():
            restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
            session.add_all([Restaurant(**row) for row in restaurants_data])
            session.flush()

    existing_dish_count = session.exec(select(Dish.id)).first()
    if not existing_dish_count:
        dishes_path = settings.SEED_DATA_DIR / "dishes.json"
        if dishes_path.exists():
            dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))
            session.add_all([Dish(**row) for row in dishes_data])
            session.flush()

    for user_data in DEMO_USERS:
        existing_user = session.exec(select(User).where(User.email == user_data["email"])).first()
        if not existing_user:
            session.add(User(**user_data, password_hash=hash_password("twiggy123")))

    session.commit()


def init_db() -> None:
    """Create database tables and seed official Twiggy dataset."""
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_database(session)


if __name__ == "__main__":
    init_db()
    print("Database initialized and seeded with official Twiggy dataset.")
