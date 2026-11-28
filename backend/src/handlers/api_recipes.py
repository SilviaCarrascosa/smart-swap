"""POST /recipes - users share their own healthy homemade recipe.
GET /recipes - the recipes the signed-in user has shared.

Shared recipes go into the same table as TheMealDB recipes (source = "community")
so they are suggested in "Make it at home" for matching products."""
import re
import time
import uuid

from smartswap import repository
from smartswap.http_utils import ApiError, api_handler, json_body, user_id
from smartswap.normalize import tokens
from smartswap.observability import metric

CATEGORIES = {"Breakfast", "Dessert", "Snack", "Main", "Side", "Drink", "Other"}


def _text(value, field, min_len, max_len) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not min_len <= len(text) <= max_len:
        raise ApiError(400, f"{field} must be {min_len}-{max_len} characters")
    return text


def validate(body: dict) -> dict:
    name = _text(body.get("name"), "name", 3, 80)
    category = body.get("category") or "Other"
    if category not in CATEGORIES:
        raise ApiError(400, f"category must be one of {sorted(CATEGORIES)}")
    raw = body.get("ingredients")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 30:
        raise ApiError(400, "add between 1 and 30 ingredients")
    ingredients = []
    for item in raw:
        if not isinstance(item, dict):
            raise ApiError(400, "each ingredient needs a name")
        ingredients.append({
            "name": _text(item.get("name"), "ingredient name", 2, 60),
            "measure": re.sub(r"\s+", " ", str(item.get("measure") or "")).strip()[:30],
        })
    instructions = _text(body.get("instructions"), "instructions", 10, 4000)
    return {"name": name, "category": category, "ingredients": ingredients, "instructions": instructions}


@api_handler
def handler(event, _context):
    uid = user_id(event)
    if event.get("routeKey", "").startswith("GET"):
        mine = repository.recipes_by_author(uid)
        return 200, {"recipes": sorted(mine, key=lambda r: -r.get("updated_at", 0))}
    data = validate(json_body(event))
    username = repository.get_profile(uid).get("username")
    if not username:
        raise ApiError(409, "Choose a username before sharing recipes.")
    recipe = {
        "recipe_id": f"u-{uuid.uuid4().hex[:12]}",
        **data,
        "area": "Smart Swap community",
        "source": "community",
        "author": uid,
        "author_name": username,
        "keywords": sorted(set(tokens(data["name"]) + [t for i in data["ingredients"] for t in tokens(i["name"])]))[:80],
        "updated_at": int(time.time()),
    }
    repository.put_recipe(recipe)
    metric("RecipesShared")
    return 201, recipe
