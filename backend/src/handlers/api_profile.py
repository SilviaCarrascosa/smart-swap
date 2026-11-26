"""GET/PUT /profile - saved goals, diet and allergens of the signed-in user."""
from smartswap import repository
from smartswap.http_utils import ApiError, api_handler, claims, json_body, user_id
from smartswap.scoring import DEFAULT_GOALS, GOALS

ALLERGENS = {
    "en:gluten", "en:milk", "en:eggs", "en:nuts", "en:peanuts", "en:soybeans",
    "en:fish", "en:crustaceans", "en:sesame-seeds", "en:celery", "en:mustard",
}


def validate(body: dict) -> dict:
    goals = body.get("goals", [])
    if not isinstance(goals, list) or any(g not in GOALS for g in goals) or len(goals) > 4:
        raise ApiError(400, f"goals must be up to 4 of {sorted(GOALS)}")
    diet = body.get("diet", {}) or {}
    if not isinstance(diet, dict):
        raise ApiError(400, "diet must be an object")
    allergens = body.get("allergens", []) or []
    if not isinstance(allergens, list) or any(a not in ALLERGENS for a in allergens):
        raise ApiError(400, f"allergens must be a subset of {sorted(ALLERGENS)}")
    name = str(body.get("display_name", ""))[:40]
    return {
        "goals": goals or DEFAULT_GOALS,
        "diet": {"vegan": bool(diet.get("vegan")), "vegetarian": bool(diet.get("vegetarian"))},
        "allergens": allergens,
        "display_name": name,
        "show_recipes": body.get("show_recipes", True) is not False,
    }


@api_handler
def handler(event, _context):
    uid = user_id(event)
    if event.get("routeKey", "").startswith("PUT"):
        saved = repository.put_profile(uid, validate(json_body(event)))
        return 200, saved
    profile = repository.get_profile(uid) or {
        "goals": DEFAULT_GOALS, "diet": {"vegan": False, "vegetarian": False}, "allergens": [], "display_name": "", "show_recipes": True,
    }
    profile["email"] = claims(event).get("email", "")
    return 200, profile
