"""JWT authentication, signup/login, profile management, and POST /api/eval/token."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.config import settings
from app.db import city_defaults, get_session, hash_password, verify_password
from app.models import User


router = APIRouter(prefix="/api", tags=["auth"])


def _normalize_diet(diet: Optional[str]) -> str:
    d = (diet or "veg").lower().strip().replace("-", "").replace("_", "")
    if d in {"veg", "vegetarian"}:
        return "veg"
    if d in {"jain"}:
        return "jain"
    if d in {"egg", "eggetarian"}:
        return "eggetarian"
    if d in {"nonveg", "any", "all"}:
        return "nonveg"
    return "veg"


def _public_user(user: User) -> dict:
    data = user.model_dump()
    data.pop("password_hash", None)
    return data


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=4)
    name: str
    address: Optional[str] = None
    city: str = "Bengaluru"
    diet: str = "veg"
    allergens: List[str] = Field(default_factory=list)
    budget: float = 500.0


class LoginRequest(BaseModel):
    email: str
    password: str


class EvalTokenRequest(BaseModel):
    """Required contract: POST /api/eval/token creates a fresh user and returns {token}."""

    diet: str = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: float = 500.0
    email: Optional[str] = None
    name: Optional[str] = None
    address: Optional[str] = None
    max_eta_minutes: int = 45


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    diet: Optional[str] = None
    allergens: Optional[List[str]] = None
    budget: Optional[float] = None
    max_eta_minutes: Optional[int] = None


def create_access_token(user: User) -> str:
    """Create a signed HS256 JWT scoped to one user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Verify and decode a JWT bearer token."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired bearer token: {exc}",
        ) from exc


def resolve_user_from_bearer(authorization: Optional[str], session: Session) -> Optional[User]:
    """Decode Bearer JWT into User; raises 401 if header present but invalid."""
    if not authorization:
        return None
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Invalid Authorization header format.")
    token = authorization.split(" ", 1)[1].strip()
    claims = decode_access_token(token)
    user = session.get(User, int(claims["sub"]))
    if not user:
        raise HTTPException(status_code=401, detail="Token user no longer exists.")
    return user


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None),
    session: Session = Depends(get_session),
) -> User:
    """Resolve authenticated user via Bearer JWT, optional X-User-Id (UI), or default demo user."""
    user = resolve_user_from_bearer(authorization, session)
    if user:
        return user

    if x_user_id is not None:
        user = session.get(User, x_user_id)
        if user:
            return user

    default_user = session.exec(select(User).order_by(User.id)).first()
    if not default_user:
        raise HTTPException(status_code=404, detail="No seeded users found")
    return default_user


@router.post("/auth/signup")
def signup(req: SignupRequest, session: Session = Depends(get_session)):
    """Register a new customer account with dietary/allergen profile and return JWT."""
    existing = session.exec(select(User).where(User.email == req.email.lower().strip())).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered.")

    lat, lng, default_addr = city_defaults(req.city)
    user = User(
        email=req.email.lower().strip(),
        password_hash=hash_password(req.password),
        name=req.name.strip(),
        address=req.address or default_addr,
        city=req.city.strip(),
        lat=lat,
        lng=lng,
        diet=_normalize_diet(req.diet),
        allergens=[a.lower().strip() for a in req.allergens if a.strip()],
        budget=max(50.0, float(req.budget)),
    )
    session.add(user)
    session.commit()
    session.refresh(user)

    token = create_access_token(user)
    return {"token": token, "access_token": token, "token_type": "bearer", "user": _public_user(user)}


@router.post("/auth/login")
def login(req: LoginRequest, session: Session = Depends(get_session)):
    """Authenticate an existing customer account and return JWT."""
    user = session.exec(select(User).where(User.email == req.email.lower().strip())).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_access_token(user)
    return {"token": token, "access_token": token, "token_type": "bearer", "user": _public_user(user)}


@router.post("/eval/token")
def issue_eval_token(req: EvalTokenRequest, session: Session = Depends(get_session)):
    """Create a fresh user with the given profile and return {"token": "..."} for MCP/API auth."""
    lat, lng, default_addr = city_defaults(req.city)
    unique_email = req.email or f"eval_{uuid.uuid4().hex[:10]}@twiggy.eval"
    # Ensure fresh user if generated or unique email; if caller specifies existing demo email, update or create
    existing = session.exec(select(User).where(User.email == unique_email)).first()
    if existing and req.email:
        # Refresh existing named persona if explicitly requested
        existing.city = req.city
        existing.lat = lat
        existing.lng = lng
        existing.address = req.address or default_addr
        existing.diet = _normalize_diet(req.diet)
        existing.allergens = [a.lower().strip() for a in req.allergens if a.strip()]
        existing.budget = max(50.0, float(req.budget))
        existing.max_eta_minutes = req.max_eta_minutes
        session.add(existing)
        session.commit()
        session.refresh(existing)
        user = existing
    else:
        if existing:
            unique_email = f"eval_{uuid.uuid4().hex[:10]}@twiggy.eval"
        user = User(
            email=unique_email,
            password_hash=hash_password(uuid.uuid4().hex),
            name=req.name or f"Eval User ({req.city})",
            address=req.address or default_addr,
            city=req.city,
            lat=lat,
            lng=lng,
            diet=_normalize_diet(req.diet),
            allergens=[a.lower().strip() for a in req.allergens if a.strip()],
            budget=max(50.0, float(req.budget)),
            max_eta_minutes=req.max_eta_minutes,
        )
        session.add(user)
        session.commit()
        session.refresh(user)

    token = create_access_token(user)
    return {
        "token": token,
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user(user),
    }


@router.get("/profiles")
def list_profiles(session: Session = Depends(get_session)):
    """List seeded demo accounts (non-eval) for quick UI switching."""
    users = session.exec(
        select(User).where(~User.email.endswith("@twiggy.eval")).order_by(User.id)
    ).all()
    return [_public_user(u) for u in users]


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user)):
    """Get the active user's profile."""
    return _public_user(user)


@router.put("/profile")
def update_profile(
    req: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Update the active user's address, city, diet, allergens, budget, or max ETA."""
    if req.name is not None:
        user.name = req.name.strip()
    if req.city is not None:
        user.city = req.city.strip()
        lat, lng, default_addr = city_defaults(user.city)
        user.lat = lat
        user.lng = lng
        if req.address is None:
            user.address = default_addr
    if req.address is not None:
        user.address = req.address.strip()
    if req.diet is not None:
        user.diet = _normalize_diet(req.diet)
    if req.allergens is not None:
        user.allergens = [a.lower().strip() for a in req.allergens if a.strip()]
    if req.budget is not None:
        user.budget = max(50.0, float(req.budget))
    if req.max_eta_minutes is not None:
        user.max_eta_minutes = max(10, int(req.max_eta_minutes))

    session.add(user)
    session.commit()
    session.refresh(user)
    return _public_user(user)
