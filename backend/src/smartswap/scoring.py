"""Ranking of healthier alternatives.

final = 0.40 * nutrition + 0.35 * similarity + 0.10 * nutriscore + 0.15 * community
        (+ a personal adjustment from the user's own past ratings of this swap)

* nutrition   - how much the candidate improves the user's goals (weighted,
                the first goal counts double), minus a penalty for big
                regressions in nutrients the user did not ask about.
* similarity  - same kind of food: category hierarchy overlap, shared
                ingredients and shared name words.
* nutriscore  - change in Nutri-Score grade (A best ... E worst).
* community   - Bayesian average of user ratings for this exact swap, so a
                swap with one 5-star rating does not beat one with fifty 4.5s.

Everything is deterministic and explainable: each result carries its score
breakdown, which is what the explanation layer (Bedrock or rules) turns into text.
"""
from __future__ import annotations

from dataclasses import dataclass

# goal -> (nutrient, direction, epsilon used to avoid dividing by ~0)
GOALS = {
    "less_sugar": ("sugars", -1, 1.0),
    "less_calories": ("energy_kcal", -1, 20.0),
    "less_fat": ("fat", -1, 1.0),
    "less_saturated_fat": ("saturated_fat", -1, 0.5),
    "less_salt": ("salt", -1, 0.1),
    "more_protein": ("proteins", +1, 1.0),
    "more_fiber": ("fiber", +1, 0.5),
}
DEFAULT_GOALS = ["less_sugar", "less_calories"]
GENERIC_CATEGORIES = {"en:plant-based-foods-and-beverages", "en:plant-based-foods", "en:beverages", "en:snacks", "en:foods"}
NUTRISCORE_VALUE = {"a": 1.0, "b": 0.75, "c": 0.5, "d": 0.25, "e": 0.0}
WEIGHTS = {"nutrition": 0.40, "similarity": 0.35, "nutriscore": 0.10, "community": 0.15}
MIN_PRIMARY_IMPROVEMENT = 0.05
MAX_GOAL_WORSENING = 0.05  # no selected goal may get more than 5% worse
REGRESSION_THRESHOLD = 0.5
RATING_PRIOR_MEAN, RATING_PRIOR_WEIGHT = 3.0, 2.0
UNMET_GOAL_PENALTY = 0.1
PERSONAL_WEIGHT = 0.1  # per star away from 3: a 5-star swap gets +0.2 for that user, 1 star -0.2

# Open Food Facts allergen tags are often missing, so we also look for the
# allergen in the ingredient list (Spanish + English) and in "may contain" traces.
ALLERGEN_KEYWORDS = {
    "en:gluten": ["gluten", "wheat", "trigo", "harina", "flour", "barley", "cebada", "rye", "centeno", "spelt", "espelta", "malt", "malta", "semolina", "sémola", "kamut"],
    "en:milk": ["milk", "leche", "lactosa", "lactose", "cream", "nata", "butter", "mantequilla", "cheese", "queso", "whey", "suero", "yogur", "yogurt", "caseín", "casein"],
    "en:eggs": ["egg", "huevo", "albumin", "albúmina"],
    "en:nuts": ["hazelnut", "avellana", "almond", "almendra", "walnut", "nuez", "nueces", "cashew", "anacardo", "pistach", "pecan", "macadamia"],
    "en:peanuts": ["peanut", "cacahuete", "maní", "mani "],
    "en:soybeans": ["soy", "soja"],
    "en:fish": ["fish", "pescado", "salmon", "salmón", "tuna", "atún", "anchov", "anchoa", "cod ", "bacalao"],
    "en:crustaceans": ["shrimp", "gamba", "prawn", "langostino", "crab", "cangrejo", "lobster", "crustace"],
    "en:sesame-seeds": ["sesame", "sésamo", "sesamo", "tahin"],
}


@dataclass
class Preferences:
    goals: list
    vegan: bool = False
    vegetarian: bool = False
    exclude_allergens: tuple = ()
    show_recipes: bool = True

    @classmethod
    def from_dict(cls, d: dict | None) -> "Preferences":
        d = d or {}
        goals = [g for g in (d.get("goals") or []) if g in GOALS] or list(DEFAULT_GOALS)
        diet = d.get("diet") or {}
        return cls(
            goals=goals[:4],
            vegan=bool(diet.get("vegan")),
            vegetarian=bool(diet.get("vegetarian")),
            exclude_allergens=tuple(a for a in (d.get("allergens") or []) if isinstance(a, str)),
            show_recipes=d.get("show_recipes") is not False,
        )


def relative_change(goal: str, original: dict, candidate: dict) -> float | None:
    nutrient, direction, eps = GOALS[goal]
    o = (original.get("nutriments") or {}).get(nutrient)
    c = (candidate.get("nutriments") or {}).get(nutrient)
    if o is None or c is None:
        return None
    change = direction * (c - o) / max(o, eps)
    return max(-1.0, min(1.0, change))


def nutrition_score(original: dict, candidate: dict, goals: list) -> tuple[float, dict, list]:
    changes, total, weight_sum = {}, 0.0, 0.0
    for i, goal in enumerate(goals):
        ch = relative_change(goal, original, candidate)
        changes[goal] = ch
        w = 2.0 if i == 0 else 1.0
        total += w * (ch if ch is not None else -0.25)  # unknown data is a mild penalty
        weight_sum += w
    score = total / weight_sum if weight_sum else 0.0

    regressions = []
    for goal in GOALS:
        if goal in goals:
            continue
        ch = relative_change(goal, original, candidate)
        if ch is not None and ch <= -REGRESSION_THRESHOLD:
            regressions.append(goal)
            score -= 0.1
    return max(-1.0, min(1.0, score)), changes, regressions


def _jaccard(a, b) -> float:
    a, b = set(a), set(b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def similarity(original: dict, candidate: dict) -> float:
    cats_o = set(original.get("categories") or []) - GENERIC_CATEGORIES
    cats_c = set(candidate.get("categories") or []) - GENERIC_CATEGORIES
    cat = _jaccard(cats_o, cats_c)
    if original.get("main_category") and original.get("main_category") == candidate.get("main_category"):
        cat = max(cat, 0.6)
    ingr = _jaccard(original.get("ingredient_tokens") or [], candidate.get("ingredient_tokens") or [])
    from .normalize import tokens  # local import keeps module import light

    name = _jaccard(tokens(original.get("name")), tokens(candidate.get("name")))
    return round(0.6 * cat + 0.25 * ingr + 0.15 * name, 4)


def nutriscore_delta(original: dict, candidate: dict) -> float:
    o = NUTRISCORE_VALUE.get(original.get("nutriscore") or "")
    c = NUTRISCORE_VALUE.get(candidate.get("nutriscore") or "")
    if o is None or c is None:
        return 0.5
    return round(0.5 + (c - o) / 2, 4)  # 0..1, 0.5 = unchanged


def community_score(stats: dict | None) -> tuple[float, float, int]:
    total = float((stats or {}).get("sum", 0))
    count = int((stats or {}).get("count", 0))
    bayes = (RATING_PRIOR_MEAN * RATING_PRIOR_WEIGHT + total) / (RATING_PRIOR_WEIGHT + count)
    return round((bayes - 1) / 4, 4), round(bayes, 2), count


NOT_ALLERGENS = {  # phrases that contain an allergen word but are not that allergen
    "cocoa butter": "cocoa fat", "manteca de cacao": "grasa de cacao", "peanut butter": "peanut paste",
    "coconut milk": "coconut drink", "leche de coco": "bebida de coco", "leche de soja": "bebida de soja",
    "leche de almendra": "bebida de almendra", "buckwheat": "alforfon", "trigo sarraceno": "alforfon",
}


def allergens_of(product: dict) -> set | None:
    """Declared allergens + traces + allergens detected in the ingredient text.
    Returns None when we know nothing (no tags and no ingredient list)."""
    found = set(product.get("allergens") or []) | set(product.get("traces") or [])
    text = (product.get("ingredients") or "").lower()
    if not text and not found:
        return None
    for harmless, repl in NOT_ALLERGENS.items():
        text = text.replace(harmless, repl)
    for allergen, words in ALLERGEN_KEYWORDS.items():
        if any(w in text for w in words):
            found.add(allergen)
    if product.get("gluten_free") or "gluten free" in text or "sin gluten" in text:
        found.discard("en:gluten")
    return found


def passes_diet(candidate: dict, prefs: Preferences) -> bool:
    if prefs.vegan and not candidate.get("vegan"):
        return False
    if prefs.vegetarian and not candidate.get("vegetarian"):
        return False
    if prefs.exclude_allergens:
        found = allergens_of(candidate)
        if found is None:  # unknown composition: not safe to recommend
            return False
        if found & set(prefs.exclude_allergens):
            return False
    return True


def rank(original: dict, candidates: list, prefs: Preferences, ratings: dict | None = None, limit: int = 5,
         personal: dict | None = None) -> list:
    """`ratings`: community stats per alternative barcode; `personal`: this user's stars per barcode."""
    ratings, personal = ratings or {}, personal or {}
    seen, results = {original.get("barcode")}, []
    for cand in candidates:
        bc = cand.get("barcode")
        if not bc or bc in seen:
            continue
        seen.add(bc)
        if not passes_diet(cand, prefs):
            continue
        nut, changes, regressions = nutrition_score(original, cand, prefs.goals)
        primary = changes.get(prefs.goals[0])
        if nut <= 0 or primary is None or primary < MIN_PRIMARY_IMPROVEMENT:
            continue
        # a selected goal that gets worse (e.g. "fewer calories" but +61% kcal) does not
        # hide the product: it is shown after the ones that meet every goal, with a warning
        unmet = [g for g, ch in changes.items() if ch is not None and ch < -MAX_GOAL_WORSENING]
        sim = similarity(original, cand)
        ns = nutriscore_delta(original, cand)
        comm, avg, count = community_score(ratings.get(bc))
        final = (
            WEIGHTS["nutrition"] * nut
            + WEIGHTS["similarity"] * sim
            + WEIGHTS["nutriscore"] * ns
            + WEIGHTS["community"] * comm
        )
        mine = int(personal.get(bc) or 0)
        if mine:
            final += PERSONAL_WEIGHT * (mine - 3)
        final -= UNMET_GOAL_PENALTY * len(unmet)
        results.append(
            {
                "product": cand,
                "score": round(final, 4),
                "breakdown": {
                    "nutrition": round(nut, 4),
                    "similarity": sim,
                    "nutriscore": ns,
                    "community": comm,
                    "personal": round(PERSONAL_WEIGHT * (mine - 3), 4) if mine else 0,
                },
                "changes": {k: (round(v, 4) if v is not None else None) for k, v in changes.items()},
                "regressions": regressions,
                "unmet_goals": unmet,
                "match_percent": int(round(sim * 100)),
                "rating": {"average": avg, "count": count},
                "my_rating": mine,
            }
        )
    results.sort(key=lambda r: (bool(r["unmet_goals"]), -r["score"]))  # all goals met first
    return results[:limit]
