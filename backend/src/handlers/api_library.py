"""Saved recipes, organised in folders.

GET    /folders                                  your folders (+ how many recipes each)
POST   /folders                                  {name} create
GET    /folders/{folderId}                       folder + its recipes
PUT    /folders/{folderId}                       {name} rename
DELETE /folders/{folderId}                       delete with its recipes
POST   /folders/{folderId}/recipes               {recipe} save a recipe snapshot
DELETE /folders/{folderId}/recipes/{recipeId}    remove it
"""
import re

from smartswap import social
from smartswap.http_utils import ApiError, api_handler, json_body, user_id
from smartswap.observability import metric

ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
IMG_RE = re.compile(r"^https://(images\.openfoodfacts\.org|static\.openfoodfacts\.org|www\.themealdb\.com|img\.spoonacular\.com|spoonacular\.com)/")


def _name(body: dict) -> str:
    name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()
    if not 1 <= len(name) <= 40:
        raise ApiError(400, "Folder names are 1-40 characters.")
    return name


def _num_map(d) -> dict:
    return {k: float(v) for k, v in (d or {}).items() if isinstance(v, (int, float)) and k in {
        "energy_kcal", "sugars", "fat", "saturated_fat", "salt", "proteins", "fiber"}}


def snapshot(raw) -> dict:
    """Keep only known fields, bounded in size, so a saved recipe cannot carry junk."""
    if not isinstance(raw, dict):
        raise ApiError(400, "recipe must be an object")
    rid = str(raw.get("recipe_id") or "")
    if not ID_RE.match(rid):
        raise ApiError(400, "recipe_id is invalid")
    name = str(raw.get("name") or "").strip()[:80]
    if not name:
        raise ApiError(400, "recipe name is required")
    img = str(raw.get("image_url") or "")
    src_url = str(raw.get("source_url") or "")
    return {
        "recipe_id": rid,
        "name": name,
        "category": str(raw.get("category") or "")[:60],
        "area": str(raw.get("area") or "")[:80],
        "image_url": img if IMG_RE.match(img) else "",
        "source": str(raw.get("source") or "")[:20],
        "source_url": src_url[:300] if src_url.startswith("https://") else "",
        "author_name": str(raw.get("author_name") or "")[:30],
        "community": bool(raw.get("community")),
        "ingredients": [{"name": str(i.get("name", ""))[:60], "measure": str(i.get("measure", ""))[:30]}
                        for i in (raw.get("ingredients") or [])[:30] if isinstance(i, dict)],
        "instructions": str(raw.get("instructions") or "")[:1500],
        "nutrition_per_100g": _num_map(raw.get("nutrition_per_100g")),
        "swaps": [{k: str(s.get(k, ""))[:120] for k in ("ingredient", "measure", "swap", "why")}
                  for s in (raw.get("swaps") or [])[:4] if isinstance(s, dict)],
    }


@api_handler
def handler(event, _context):
    uid = user_id(event)
    route = event.get("routeKey", "")
    params = event.get("pathParameters") or {}
    folder_id = params.get("folderId", "")
    if folder_id and not ID_RE.match(folder_id):
        raise ApiError(400, "folder id is invalid")
    try:
        if route == "GET /folders":
            return 200, {"folders": social.folders(uid)}
        if route == "POST /folders":
            metric("FoldersCreated")
            return 201, social.create_folder(uid, _name(json_body(event)))
        if route == "GET /folders/{folderId}":
            return 200, {**social.get_folder(uid, folder_id), "recipes": social.folder_recipes(uid, folder_id)}
        if route == "PUT /folders/{folderId}":
            return 200, social.rename_folder(uid, folder_id, _name(json_body(event)))
        if route == "DELETE /folders/{folderId}":
            return 200, {"deleted_recipes": social.delete_folder(uid, folder_id)}
        if route == "POST /folders/{folderId}/recipes":
            recipe = snapshot(json_body(event).get("recipe"))
            social.save_recipe(uid, folder_id, recipe)
            metric("RecipesSaved")
            return 201, {"saved": recipe["recipe_id"], "folder": social.get_folder(uid, folder_id)}
        if route == "DELETE /folders/{folderId}/recipes/{recipeId}":
            rid = params.get("recipeId", "")
            if not ID_RE.match(rid):
                raise ApiError(400, "recipe id is invalid")
            social.remove_recipe(uid, folder_id, rid)
            return 200, {"removed": rid}
    except social.Missing as err:
        raise ApiError(404, str(err)) from err
    except social.Conflict as err:
        msg = str(err) if "up to" in str(err) else "That recipe is already in this folder."
        raise ApiError(409, msg) from err
    raise ApiError(404, "Unknown route")
