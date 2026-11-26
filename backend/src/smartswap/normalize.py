"""Turn raw Open Food Facts / TheMealDB records into our compact data model."""
from __future__ import annotations

import re
import time
from decimal import Decimal

NUTRIENT_KEYS = {
    "energy_kcal": "energy-kcal_100g",
    "sugars": "sugars_100g",
    "fat": "fat_100g",
    "saturated_fat": "saturated-fat_100g",
    "salt": "salt_100g",
    "proteins": "proteins_100g",
    "fiber": "fiber_100g",
    "carbohydrates": "carbohydrates_100g",
}

STOPWORDS = {
    "de", "la", "el", "los", "las", "con", "sin", "y", "en", "del", "al", "a",
    "the", "and", "with", "of", "for", "in", "g", "kg", "ml", "l", "x", "pack",
    "di", "e", "le", "et", "du", "des",
}

_TOKEN_RE = re.compile(r"[a-z0-9áéíóúñüçàèìòùâêîôûäëïöü]+")


def tokens(text: str | None) -> list[str]:
    if not text:
        return []
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


def _num(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v < 0 or v > 1000:
        return None
    return round(v, 2)


def _name(p: dict) -> str:
    for key in ("product_name_en", "product_name", "product_name_es", "generic_name"):
        if p.get(key):
            return str(p[key]).strip()[:120]
    return ""


def product_from_off(p: dict) -> dict | None:
    """Return a normalized product, or None if it is not usable for comparisons."""
    barcode = str(p.get("code") or "").strip()
    name = _name(p)
    if not barcode.isdigit() or not name:
        return None
    raw = p.get("nutriments") or {}
    nutriments = {k: _num(raw.get(src)) for k, src in NUTRIENT_KEYS.items()}
    if nutriments["energy_kcal"] is None and _num(raw.get("energy_100g")) is not None:
        nutriments["energy_kcal"] = round(_num(raw.get("energy_100g")) / 4.184, 1)
    nutriments = {k: v for k, v in nutriments.items() if v is not None}
    if len(nutriments) < 4:
        return None
    categories = [c for c in (p.get("categories_tags") or []) if isinstance(c, str)][:25]
    main_category = p.get("compared_to_category") or (categories[-1] if categories else "")
    if not main_category:
        return None
    analysis = set(p.get("ingredients_analysis_tags") or [])
    ingredients_text = (p.get("ingredients_text_en") or p.get("ingredients_text") or "")[:600]
    grade = (p.get("nutriscore_grade") or "").lower()
    return {
        "barcode": barcode,
        "name": name,
        "brand": (p.get("brands") or "").split(",")[0].strip()[:60],
        "quantity": (p.get("quantity") or "")[:30],
        "main_category": main_category,
        "categories": categories,
        "nutriments": nutriments,
        "nutriscore": grade if grade in {"a", "b", "c", "d", "e"} else "",
        "nova": int(p["nova_group"]) if str(p.get("nova_group") or "").isdigit() else 0,
        "image_url": p.get("image_front_small_url") or p.get("image_front_url") or "",
        "ingredients": ingredients_text,
        "ingredient_tokens": tokens(ingredients_text)[:20],
        "allergens": [a for a in (p.get("allergens_tags") or []) if isinstance(a, str)][:15],
        "traces": [a for a in (p.get("traces_tags") or []) if isinstance(a, str)][:15],
        "gluten_free": "en:no-gluten" in set(p.get("labels_tags") or []),
        "vegan": "en:vegan" in analysis,
        "vegetarian": "en:vegetarian" in analysis or "en:vegan" in analysis,
        "popularity": int(p.get("unique_scans_n") or p.get("popularity_key") or 0) % 10**12,
        "updated_at": int(time.time()),
    }


def recipe_from_mealdb(m: dict) -> dict | None:
    if not m.get("idMeal") or not m.get("strMeal"):
        return None
    ingredients = []
    for i in range(1, 21):
        name = (m.get(f"strIngredient{i}") or "").strip()
        if name:
            ingredients.append({"name": name, "measure": (m.get(f"strMeasure{i}") or "").strip()})
    keywords = sorted(set(tokens(m["strMeal"]) + [t for ing in ingredients for t in tokens(ing["name"])]))
    return {
        "recipe_id": str(m["idMeal"]),
        "name": m["strMeal"].strip(),
        "category": (m.get("strCategory") or "").strip(),
        "area": (m.get("strArea") or "").strip(),
        "instructions": (m.get("strInstructions") or "").strip()[:4000],
        "image_url": m.get("strMealThumb") or "",
        "source_url": m.get("strSource") or "",
        "ingredients": ingredients,
        "keywords": keywords[:80],
        "updated_at": int(time.time()),
    }


# --- DynamoDB number conversion --------------------------------------------
def to_dynamo(obj):
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: to_dynamo(v) for k, v in obj.items() if v is not None and v != ""}
    if isinstance(obj, list):
        return [to_dynamo(v) for v in obj]
    return obj


def from_dynamo(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    if isinstance(obj, dict):
        return {k: from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [from_dynamo(v) for v in obj]
    if isinstance(obj, set):
        return sorted(from_dynamo(v) for v in obj)
    return obj
