"""Orchestration of a swap search. Dependencies are injected so the whole flow
can be unit-tested without AWS (see tests/test_service.py)."""
from __future__ import annotations

import hashlib
import json
import re
import time

from . import config, explain, recipes, scoring, search_index
from .normalize import product_from_off
from .observability import log, metric

BARCODE_RE = re.compile(r"^\d{8,14}$")
MIN_CANDIDATES = 8


class NotFound(Exception):
    pass


class Deps:
    """Default dependencies (real AWS + HTTP). Tests pass a fake object."""

    def __init__(self):
        from . import external, repository, vision  # noqa: PLC0415

        self.repo, self.ext, self.vision = repository, external, vision


def effective_preferences(profile: dict, overrides: dict | None) -> scoring.Preferences:
    """Saved profile + per-search overrides (overrides are NOT persisted)."""
    merged = {
        "goals": profile.get("goals"),
        "diet": dict(profile.get("diet") or {}),
        "allergens": profile.get("allergens") or [],
        "show_recipes": profile.get("show_recipes", True),
    }
    overrides = overrides or {}
    if overrides.get("goals"):
        merged["goals"] = overrides["goals"]
    if isinstance(overrides.get("diet"), dict):
        merged["diet"].update(overrides["diet"])
    if isinstance(overrides.get("allergens"), list):
        merged["allergens"] = overrides["allergens"]
    if isinstance(overrides.get("show_recipes"), bool):
        merged["show_recipes"] = overrides["show_recipes"]
    return scoring.Preferences.from_dict(merged)


def resolve_by_barcode(barcode: str, deps) -> tuple[dict | None, str]:
    product = deps.repo.get_product(barcode)
    if product:
        return product, "cache"
    raw = deps.ext.off_product(barcode)
    product = product_from_off(raw) if raw else None
    if product:
        deps.repo.enqueue_products([product])  # write-behind via SQS
        return product, "openfoodfacts"
    return None, "none"


def resolve_by_text(query: str, deps) -> tuple[dict | None, str, list]:
    entries = search_index.load(lambda: deps.repo.get_text(config.INDEX_KEY))
    hits = search_index.search(entries, query)
    if hits and hits[0]["score"] >= 0.8:  # confident match in our own catalogue
        product = deps.repo.get_product(hits[0]["b"])
        if product:
            return product, "index", hits[1:4]
    try:
        raw = deps.ext.off_search_text(query, page_size=10)
    except Exception as err:  # noqa: BLE001 - rate limited or down
        log("off_text_search_failed", error=repr(err))
        raw = []
    products = [p for p in (product_from_off(r) for r in raw) if p]
    if products:
        deps.repo.enqueue_products(products)
        best = products[0]
        return best, "openfoodfacts", [{"b": p["barcode"], "n": p["name"], "br": p["brand"]} for p in products[1:4]]
    if hits:  # weaker match in our catalogue is still better than nothing
        product = deps.repo.get_product(hits[0]["b"])
        if product:
            return product, "index", hits[1:4]
    return None, "none", []


def candidates_for(original: dict, deps) -> tuple[list, str]:
    cands = deps.repo.products_in_category(original["main_category"], limit=150)
    source = "cache"
    # Few products in this exact category? Walk up the category hierarchy
    # (Open Food Facts lists categories from generic to specific).
    parents = [c for c in reversed(original.get("categories") or []) if c != original["main_category"]]
    for parent in [c for c in parents if c not in scoring.GENERIC_CATEGORIES][:3]:
        if len(cands) >= MIN_CANDIDATES:
            break
        known = {c["barcode"] for c in cands}
        cands += [p for p in deps.repo.products_in_category(parent, limit=100) if p["barcode"] not in known]
    if len(cands) < MIN_CANDIDATES:
        try:
            raw = deps.ext.off_search_category(original["main_category"], page_size=50)
            fresh = [p for p in (product_from_off(r) for r in raw) if p]
            deps.repo.enqueue_products(fresh)
            known = {c["barcode"] for c in cands}
            cands += [p for p in fresh if p["barcode"] not in known]
            source = "cache+openfoodfacts"
        except Exception as err:  # noqa: BLE001
            log("off_category_search_failed", error=repr(err), category=original["main_category"])
    return cands, source


SPOON_CACHE_DAYS = 7


def spoonacular_recipes(original: dict, prefs, deps) -> list:
    """Spoonacular recipes for this kind of product, sorted by the main goal.
    Results are cached in S3 for 7 days per (query, goal) to stay inside the
    free API quota (150 points/day) and to keep searches fast."""
    if not config.SPOONACULAR_API_KEY:
        return []
    q = recipes.spoonacular_query(original)
    if not q:
        return []
    query, title_word = q
    goal = prefs.goals[0] if prefs.goals else "less_sugar"
    diet = "vegan" if prefs.vegan else "vegetarian" if prefs.vegetarian else ""
    allergens = tuple(sorted(prefs.exclude_allergens))
    cache_id = f"{query}|{goal}|{diet}|{','.join(allergens)}"
    key = f"cache/spoonacular/{hashlib.sha256(cache_id.encode()).hexdigest()[:32]}.json"
    try:
        cached = json.loads(deps.repo.get_text(key))
        if time.time() - cached.get("at", 0) < SPOON_CACHE_DAYS * 86400:
            metric("SpoonacularCacheHit")
            return cached["recipes"]
    except Exception:  # noqa: BLE001, S110 - not cached yet
        metric("SpoonacularCacheMiss")
    try:
        found = [recipes.from_spoonacular(r) for r in deps.ext.spoonacular_search(query, title_word, goal, diet=diet, allergens=allergens)]
        deps.repo.put_json(key, {"at": int(time.time()), "query": query, "goal": goal, "recipes": found})
        metric("SpoonacularCalls")
        return found
    except Exception as err:  # noqa: BLE001 - quota exceeded, network...
        log("spoonacular_failed", error=repr(err))
        return []


def ai_recipe_cached(original: dict, prefs, deps) -> dict | None:
    """AI recipe per (product, goals, diet, allergens), cached 30 days in S3:
    the same request never pays for Bedrock twice."""
    diet = "vegan" if prefs.vegan else "vegetarian" if prefs.vegetarian else ""
    cache_id = f"{original['barcode']}|{','.join(prefs.goals)}|{diet}|{','.join(sorted(prefs.exclude_allergens))}"
    key = f"cache/ai-recipe/{hashlib.sha256(cache_id.encode()).hexdigest()[:32]}.json"
    try:
        cached = json.loads(deps.repo.get_text(key))
        if time.time() - cached.get("at", 0) < 30 * 86400:
            return cached["recipe"]
    except Exception:  # noqa: BLE001, S110 - not cached yet
        metric("AiRecipeCacheMiss")
    recipe = explain.ai_recipe(original, prefs)
    if recipe:
        deps.repo.put_json(key, {"at": int(time.time()), "recipe": recipe})
    return recipe


def find_swaps(user_id: str, body: dict, deps=None) -> dict:
    deps = deps or Deps()
    started = time.time()
    query = str(body.get("query") or "").strip()[:100]
    barcode = str(body.get("barcode") or "").strip()
    image_key = str(body.get("imageKey") or "").strip()
    limit = max(1, min(int(body.get("limit") or 5), 10))

    if image_key:
        if not image_key.startswith(f"{config.UPLOAD_PREFIX}{user_id}/"):
            raise PermissionError("image does not belong to user")
        seen = deps.vision.identify(config.DATA_BUCKET, image_key)
        barcode = barcode or seen.get("barcode", "")
        query = query or seen.get("query", "")
        recognized = seen
    else:
        recognized = None

    if not barcode and BARCODE_RE.match(query):
        barcode, query = query, ""
    if not barcode and not query:
        raise ValueError("Provide a product name, a barcode or a photo")

    original, origin, did_you_mean = None, "none", []
    if barcode:
        original, origin = resolve_by_barcode(barcode, deps)
    if not original and query:
        original, origin, did_you_mean = resolve_by_text(query, deps)
    if not original:
        metric("SearchNotFound")
        raise NotFound("We could not find that product. Try the barcode or a more specific name.")

    profile = deps.repo.get_profile(user_id)
    prefs = effective_preferences(profile, body.get("overrides"))
    cands, cand_source = candidates_for(original, deps)
    barcodes = [c["barcode"] for c in cands]
    ratings = deps.repo.rating_stats(original["barcode"], barcodes)
    # 1st pass without personal ratings, then re-rank the best 40 with what
    # this user rated before (their 5-star swaps go up, 1-star swaps go down)
    shortlist = scoring.rank(original, cands, prefs, ratings, limit=40)
    mine = deps.repo.user_ratings(user_id, original["barcode"], [r["product"]["barcode"] for r in shortlist])
    results = scoring.rank(original, [r["product"] for r in shortlist], prefs, ratings, limit=limit, personal=mine)
    engine = explain.explain(original, results, prefs.goals)

    homemade = []
    if prefs.show_recipes:
        try:
            pool = deps.repo.all_recipes()
            if prefs.exclude_allergens:  # TheMealDB/community recipes: check their ingredient list
                bad = set(prefs.exclude_allergens)
                pool = [r for r in pool if not (scoring.allergens_of(
                    {"ingredients": ", ".join(i.get("name", "") for i in r.get("ingredients", []))}) or set()) & bad]
            homemade = recipes.suggest(original, pool, prefs.goals,
                                       extra=spoonacular_recipes(original, prefs, deps))
            if not homemade:  # nothing real fits: ask Bedrock to write one
                ai = ai_recipe_cached(original, prefs, deps)
                if ai:
                    homemade = recipes.suggest(original, [], prefs.goals, extra=[ai])
        except Exception as err:  # noqa: BLE001 - recipes are a nice-to-have
            log("recipes_failed", error=repr(err))

    deps.repo.save_search(
        user_id,
        {
            "query": query or barcode,
            "original_barcode": original["barcode"],
            "original_name": original["name"],
            "original_image": original.get("image_url", ""),
            "goals": prefs.goals,
            "results": len(results),
            "top_alternative": results[0]["product"]["name"] if results else "",
        },
    )
    elapsed = int((time.time() - started) * 1000)
    metric("Searches", origin=origin)
    metric("SearchLatency", elapsed, unit="Milliseconds")
    metric("Alternatives", len(results))
    return {
        "original": original,
        "alternatives": results,
        "recipes": homemade,
        "preferences": {"goals": prefs.goals, "vegan": prefs.vegan, "vegetarian": prefs.vegetarian,
                        "allergens": list(prefs.exclude_allergens), "show_recipes": prefs.show_recipes},
        "did_you_mean": did_you_mean,
        "recognized": recognized,
        "meta": {"origin": origin, "candidates": len(cands), "candidate_source": cand_source, "explanation_source": engine, "ms": elapsed},
    }
