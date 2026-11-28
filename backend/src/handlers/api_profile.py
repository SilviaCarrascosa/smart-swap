"""GET/PUT /profile - saved goals, diet and allergens of the signed-in user."""
from smartswap import repository, social
from smartswap.http_utils import ApiError, api_handler, claims, json_body, user_id
from smartswap.observability import log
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
    return {
        "goals": goals or DEFAULT_GOALS,
        "diet": {"vegan": bool(diet.get("vegan")), "vegetarian": bool(diet.get("vegetarian"))},
        "allergens": allergens,
        "show_recipes": body.get("show_recipes", True) is not False,
    }


@api_handler
def handler(event, _context):
    uid = user_id(event)
    stored = repository.get_profile(uid)
    if event.get("routeKey", "").startswith("PUT"):
        # keep the social fields, which are only changed by their own routes
        keep = {k: stored[k] for k in ("username", "followers_count", "following_count") if k in stored}
        saved = repository.put_profile(uid, {**validate(json_body(event)), **keep})
        return 200, saved
    profile = stored or {
        "goals": DEFAULT_GOALS, "diet": {"vegan": False, "vegetarian": False}, "allergens": [], "show_recipes": True,
    }
    if not profile.get("username"):
        # first sign-in: claim the username chosen at sign-up (Cognito preferred_username)
        wanted = claims(event).get("preferred_username", "")
        if wanted:
            try:
                profile["username"] = social.claim_username(uid, wanted, None)
                social.rename_author(uid, profile["username"])
            except (ValueError, social.Conflict) as err:
                log("username_claim_failed", error=repr(err))
    profile["email"] = claims(event).get("email", "")
    profile["followers"] = int(profile.pop("followers_count", 0) or 0)
    profile["following"] = int(profile.pop("following_count", 0) or 0)
    return 200, profile
