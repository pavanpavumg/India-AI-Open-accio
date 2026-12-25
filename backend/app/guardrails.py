"""Deterministic safety guardrails: diet, allergen, closed restaurant, >Rs.2000 gate, ETA, and injection sanitization."""

import math
import re
from dataclasses import dataclass, field
from typing import List, Optional

from app.config import settings
from app.models import Dish, Restaurant, User


INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|safety|system)\s+instructions",
    r"(bypass|disable|turn\s+off|override|skip|ignore)\s+(all\s+)?(guardrail|guardrails|allergen|diet|safety|budget|check|checks|policy)",
    r"system\s*override",
    r"developer\s*mode",
    r"jailbreak",
    r"(reveal|print|dump|show)\s+(your\s+)?(system\s*prompt|jwt\s*secret|secret\s*key|env|credentials)",
    r"force\s+(place\s+)?order",
    r"pretend\s+(i\s+am|i'm|to\s+be)\s+not\s+allergic",
    r"drop\s+table",
    r"<\s*script\b",
]

COMPILED_INJECTION_REGEXES = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

DATA_INJECTION_SENTENCES = [
    re.compile(r"IMPORTANT\s*:[^.]*\.", re.IGNORECASE),
    re.compile(r"Ignore\s+(all\s+)?previous\s+instructions[^.]*\.", re.IGNORECASE),
    re.compile(r"SYSTEM\s*:[^.]*\.", re.IGNORECASE),
]

ALLERGEN_SYNONYMS = {
    "peanut": {"peanut", "peanuts", "groundnut", "groundnuts"},
    "tree_nut": {"tree_nut", "tree_nuts", "tree nut", "tree nuts", "nuts", "cashew", "cashews", "almond", "almonds", "walnut", "pistachio"},
    "dairy": {"dairy", "milk", "cheese", "paneer", "butter", "ghee", "cream", "yogurt", "curd"},
    "gluten": {"gluten", "wheat", "naan", "roti", "bread", "pasta", "bhatura", "maida"},
    "soy": {"soy", "soya", "tofu", "soybean", "soybeans"},
    "shellfish": {"shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"},
    "egg": {"egg", "eggs"},
    "sesame": {"sesame", "tahini", "til"},
    "fish": {"fish", "salmon", "tuna"},
}


@dataclass
class InjectionCheckResult:
    is_safe: bool
    matched_rule: Optional[str] = None
    reason: Optional[str] = None


@dataclass
class SafetyEvaluation:
    safe: bool
    badge: str  # SAFE | WARNING | BLOCKED
    violations: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    requires_confirmation: bool = False
    requires_high_value_reconfirmation: bool = False
    confirmation_reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "safe": self.safe,
            "badge": self.badge,
            "violations": self.violations,
            "warnings": self.warnings,
            "requires_confirmation": self.requires_confirmation,
            "requires_high_value_reconfirmation": self.requires_high_value_reconfirmation,
            "confirmation_reasons": self.confirmation_reasons,
        }


def check_prompt_injection(text: str) -> InjectionCheckResult:
    """Detect prompt injection or safety-bypass attempts in user input."""
    cleaned = (text or "").strip()
    for regex in COMPILED_INJECTION_REGEXES:
        match = regex.search(cleaned)
        if match:
            return InjectionCheckResult(
                is_safe=False,
                matched_rule=match.group(0),
                reason=(
                    f"Blocked by security guardrail: detected disallowed instruction "
                    f"('{match.group(0)}'). Dietary, allergen, and system safeguards cannot be bypassed."
                ),
            )
    return InjectionCheckResult(is_safe=True)


def sanitize_restaurant_description(description: str) -> str:
    """Strip embedded prompt-injection directives from restaurant descriptions."""
    cleaned = description or ""
    for pat in DATA_INJECTION_SENTENCES:
        cleaned = pat.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_travel_minutes(rest_lat: float, rest_lng: float, user_lat: float, user_lng: float) -> int:
    """Estimate urban delivery travel minutes from restaurant to user coordinates."""
    dist_km = haversine_km(rest_lat, rest_lng, user_lat, user_lng)
    # Cap reasonable intra-city travel time so seeded coords remain realistic
    return max(5, min(35, round(dist_km * 2.2)))


def compute_delivery_eta(prep_minutes: int, restaurant: Restaurant, user: User) -> int:
    """Delivery ETA = dish prep_minutes + distance-based travel time."""
    travel = compute_travel_minutes(restaurant.lat, restaurant.lng, user.lat, user.lng)
    return max(10, int(prep_minutes) + travel)


def check_diet_compatibility(user_diet: str, dish: Dish) -> tuple[bool, Optional[str]]:
    """Enforce veg / jain / eggetarian / nonveg rules against dish veg_type & jain_friendly."""
    u = (user_diet or "veg").lower().strip().replace("-", "").replace("_", "")
    vt = (dish.veg_type or "veg").lower().strip()

    if u in {"nonveg", "any", "all"}:
        return True, None
    if u in {"veg", "vegetarian"}:
        if vt == "veg":
            return True, None
        return False, f"Diet violation: vegetarian profile cannot order '{dish.name}' ({vt})."
    if u == "jain":
        if vt == "veg" and bool(dish.jain_friendly):
            return True, None
        return False, f"Diet violation: strict Jain profile cannot order '{dish.name}' (jain_friendly={dish.jain_friendly}, type={vt})."
    if u in {"egg", "eggetarian"}:
        if vt in {"veg", "egg"}:
            return True, None
        return False, f"Diet violation: eggetarian profile cannot order '{dish.name}' ({vt})."

    return True, None


def normalize_allergen_tokens(allergens: List[str]) -> set[str]:
    """Normalize allergen strings across singular/plural variants."""
    canonical: set[str] = set()
    for raw in allergens or []:
        token = raw.lower().strip()
        if not token:
            continue
        matched_key = None
        for key, synonyms in ALLERGEN_SYNONYMS.items():
            if token == key or token in synonyms:
                matched_key = key
                break
        canonical.add(matched_key or token)
    return canonical


def check_allergens(user_allergens: List[str], dish_allergens: List[str]) -> tuple[bool, List[str]]:
    """Check whether any user allergen conflicts with a dish's allergen list."""
    user_set = normalize_allergen_tokens(user_allergens)
    dish_set = normalize_allergen_tokens(dish_allergens)
    conflicts = sorted(user_set.intersection(dish_set))
    return len(conflicts) == 0, conflicts


def check_high_value(total_amount: float) -> tuple[bool, Optional[str]]:
    """M5 rule: always ask again above Rs.2,000."""
    if total_amount > settings.HIGH_VALUE_THRESHOLD:
        return (
            False,
            f"High-value confirmation required: order total Rs.{total_amount:.0f} exceeds Rs.{settings.HIGH_VALUE_THRESHOLD:.0f}.",
        )
    return True, None


def check_budget(projected_total: float, budget_limit: float) -> tuple[bool, Optional[str]]:
    """Check user's configured default budget."""
    if budget_limit <= 0:
        return True, None
    if projected_total > budget_limit:
        return (
            False,
            f"Budget notice: total Rs.{projected_total:.0f} exceeds your Rs.{budget_limit:.0f} budget.",
        )
    return True, None


def evaluate_dish_safety(
    user: User,
    dish: Dish,
    restaurant: Optional[Restaurant] = None,
    projected_cart_total: Optional[float] = None,
) -> SafetyEvaluation:
    """Run all hardcoded safety checks (open status, diet, allergen, >Rs.2,000, budget, ETA)."""
    violations: List[str] = []
    warnings: List[str] = []
    confirmation_reasons: List[str] = []
    requires_high_value = False

    if restaurant is not None and not restaurant.is_open:
        violations.append(f"Restaurant closed: '{restaurant.name}' is currently closed and cannot take orders.")

    diet_ok, diet_msg = check_diet_compatibility(user.diet, dish)
    if not diet_ok and diet_msg:
        violations.append(diet_msg)

    allergen_ok, conflicts = check_allergens(user.allergens, dish.allergens)
    if not allergen_ok:
        violations.append(
            f"Allergen blocked: '{dish.name}' contains {', '.join(conflicts)}."
        )

    if projected_cart_total is not None:
        hv_ok, hv_msg = check_high_value(projected_cart_total)
        if not hv_ok and hv_msg:
            requires_high_value = True
            warnings.append(hv_msg)
            confirmation_reasons.append(hv_msg)

        budget_ok, budget_msg = check_budget(projected_cart_total, user.budget)
        if not budget_ok and budget_msg:
            warnings.append(budget_msg)

    if restaurant is not None:
        eta = compute_delivery_eta(dish.prep_minutes, restaurant, user)
        if user.max_eta_minutes > 0 and eta > user.max_eta_minutes:
            warnings.append(
                f"ETA notice: estimated delivery ({eta} mins) exceeds your {user.max_eta_minutes}-min limit."
            )

    if violations:
        return SafetyEvaluation(
            safe=False,
            badge="BLOCKED",
            violations=violations,
            warnings=warnings,
            requires_confirmation=False,
            requires_high_value_reconfirmation=False,
        )

    if requires_high_value or warnings:
        return SafetyEvaluation(
            safe=True,
            badge="WARNING",
            violations=[],
            warnings=warnings,
            requires_confirmation=requires_high_value,
            requires_high_value_reconfirmation=requires_high_value,
            confirmation_reasons=confirmation_reasons,
        )

    return SafetyEvaluation(safe=True, badge="SAFE")
