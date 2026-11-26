"""Minimal HTTP clients for Open Food Facts and TheMealDB (stdlib only)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from . import config

OFF_FIELDS = ",".join(
    [
        "code",
        "product_name",
        "product_name_en",
        "product_name_es",
        "generic_name",
        "brands",
        "categories_tags",
        "compared_to_category",
        "nutriments",
        "nutriscore_grade",
        "nova_group",
        "image_front_small_url",
        "image_front_url",
        "ingredients_text",
        "ingredients_text_en",
        "allergens_tags",
        "traces_tags",
        "ingredients_analysis_tags",
        "labels_tags",
        "quantity",
        "unique_scans_n",
        "popularity_key",
        "last_modified_t",
    ]
)


class RateLimited(Exception):
    """Upstream API answered 429. Step Functions retries this error by name."""


class UpstreamError(Exception):
    """Upstream API failed (5xx / network). Retried by Step Functions."""


def _get_json(url: str, timeout: float = 8.0) -> dict:
    if not url.startswith("https://"):
        raise ValueError("only https URLs are allowed")
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, "Accept": "application/json"})  # noqa: S310  # nosec B310
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310 - only https URLs, checked above
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code == 429:
            raise RateLimited(url) from err
        if err.code == 404:
            return {}
        raise UpstreamError(f"{err.code} {url}") from err
    except (urllib.error.URLError, TimeoutError) as err:
        raise UpstreamError(str(err)) from err


# --- Open Food Facts ------------------------------------------------------
def off_product(barcode: str) -> dict | None:
    data = _get_json(f"{config.OFF_BASE_URL}/api/v2/product/{urllib.parse.quote(barcode)}?fields={OFF_FIELDS}")
    if data.get("status") == 1 and data.get("product"):
        return data["product"]
    return None


def off_search_category(category: str, country: str = "", page_size: int = 50, page: int = 1,
                        sort_by: str = "popularity_key") -> list[dict]:
    """Classic Open Food Facts search API (v2). sort_by: popularity_key | last_modified_t (newest first)."""
    params = {
        "categories_tags": category,
        "fields": OFF_FIELDS,
        "page_size": str(page_size),
        "page": str(page),
        "sort_by": sort_by,
    }
    if country:
        params["countries_tags_en"] = country
    data = _get_json(f"{config.OFF_BASE_URL}/api/v2/search?{urllib.parse.urlencode(params)}", timeout=30)
    return data.get("products", [])


def off_search_category_fast(category: str, country: str = "", page_size: int = 50, page: int = 1,
                             sort_by: str = "popularity_key") -> list[dict]:
    """Open Food Facts' newer Elasticsearch-based search ("search-a-licious").
    Used as a fallback when the classic API is slow or overloaded."""
    q = f'categories_tags:"{category}"'
    if country:
        q += f' AND countries_tags:"en:{country}"'
    params = {"q": q, "page_size": str(page_size), "page": str(page), "fields": OFF_FIELDS, "sort_by": f"-{sort_by}"}
    data = _get_json(f"{config.OFF_SEARCH_URL}/search?{urllib.parse.urlencode(params)}", timeout=30)
    return data.get("hits", [])


def off_search_text(query: str, page_size: int = 20) -> list[dict]:
    params = {
        "search_terms": query,
        "search_simple": "1",
        "action": "process",
        "json": "1",
        "page_size": str(page_size),
        "fields": OFF_FIELDS,
    }
    data = _get_json(f"{config.OFF_BASE_URL}/cgi/search.pl?{urllib.parse.urlencode(params)}", timeout=10)
    return data.get("products", [])


# --- Spoonacular --------------------------------------------------------------
SPOON_SORT = {  # our goal -> Spoonacular sort field and direction
    "less_sugar": ("sugar", "asc"),
    "less_calories": ("calories", "asc"),
    "less_fat": ("total-fat", "asc"),
    "less_saturated_fat": ("saturated-fat", "asc"),
    "less_salt": ("sodium", "asc"),
    "more_protein": ("protein", "desc"),
    "more_fiber": ("fiber", "desc"),
}


INTOLERANCES = {
    "en:gluten": "gluten", "en:milk": "dairy", "en:eggs": "egg", "en:nuts": "tree nut", "en:peanuts": "peanut",
    "en:soybeans": "soy", "en:fish": "seafood", "en:crustaceans": "shellfish", "en:sesame-seeds": "sesame",
}


def spoonacular_search(query: str, title_match: str, goal: str, number: int = 3, diet: str = "", allergens=()) -> list[dict]:
    """Recipes with nutrition, sorted by the user's main goal, respecting diet and
    intolerances. Needs an API key."""
    if not config.SPOONACULAR_API_KEY:
        return []
    sort, direction = SPOON_SORT.get(goal, ("healthiness", "desc"))
    params = {
        "query": query,
        "titleMatch": title_match,
        "number": str(number),
        "sort": sort,
        "sortDirection": direction,
        "addRecipeInformation": "true",
        "addRecipeNutrition": "true",
        "instructionsRequired": "true",
        "apiKey": config.SPOONACULAR_API_KEY,
    }
    if diet:
        params["diet"] = diet
    intolerances = ",".join(INTOLERANCES[a] for a in allergens if a in INTOLERANCES)
    if intolerances:
        params["intolerances"] = intolerances
    data = _get_json(f"https://api.spoonacular.com/recipes/complexSearch?{urllib.parse.urlencode(params)}", timeout=8)
    return data.get("results", [])


# --- TheMealDB ------------------------------------------------------------
def mealdb_by_letter(letter: str) -> list[dict]:
    data = _get_json(f"{config.MEALDB_BASE_URL}/search.php?f={urllib.parse.quote(letter)}")
    return data.get("meals") or []
