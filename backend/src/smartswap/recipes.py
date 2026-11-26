"""Homemade alternatives: match recipes to the product and apply healthy swaps.

Recipes come from TheMealDB (ingested weekly). We do not have reliable
nutrition data per recipe, so instead of inventing numbers we apply a curated
set of evidence-based ingredient substitutions that serve the user's goals.
In Bedrock "live" mode the model could rewrite the whole recipe; the rules are
the deterministic fallback and also what we can test.
"""
from .normalize import tokens

# keyword -> (suggested swap, reason, goals it serves)
SWAPS = [
    ("sugar", "use half the sugar and add mashed banana, dates or cinnamon", "cuts added sugar", {"less_sugar", "less_calories"}),
    ("caster sugar", "use half the amount plus vanilla", "cuts added sugar", {"less_sugar", "less_calories"}),
    ("double cream", "Greek yogurt or light cooking cream", "much less saturated fat", {"less_fat", "less_saturated_fat", "less_calories"}),
    ("heavy cream", "Greek yogurt or light cooking cream", "much less saturated fat", {"less_fat", "less_saturated_fat", "less_calories"}),
    ("cream", "light cooking cream or Greek yogurt", "less fat", {"less_fat", "less_saturated_fat", "less_calories"}),
    ("sour cream", "plain Greek yogurt", "less fat, more protein", {"less_fat", "more_protein", "less_calories"}),
    ("butter", "olive oil (¾ of the amount) or apple purée when baking", "less saturated fat", {"less_saturated_fat", "less_fat"}),
    ("mayonnaise", "Greek yogurt with lemon and mustard", "far fewer calories, more protein", {"less_fat", "less_calories", "more_protein"}),
    ("plain flour", "half wholemeal flour", "more fibre", {"more_fiber"}),
    ("flour", "half wholemeal or oat flour", "more fibre", {"more_fiber"}),
    ("white rice", "brown rice or half cauliflower rice", "more fibre, fewer calories", {"more_fiber", "less_calories"}),
    ("rice", "brown rice", "more fibre", {"more_fiber"}),
    ("spaghetti", "wholewheat or lentil pasta", "more fibre and protein", {"more_fiber", "more_protein"}),
    ("pasta", "wholewheat or chickpea pasta", "more fibre and protein", {"more_fiber", "more_protein"}),
    ("minced beef", "5% lean mince, or half mince half lentils", "less fat, more fibre", {"less_fat", "less_saturated_fat", "more_fiber"}),
    ("beef mince", "5% lean mince, or half mince half lentils", "less fat, more fibre", {"less_fat", "less_saturated_fat", "more_fiber"}),
    ("bacon", "lean ham or turkey rashers", "less fat and salt", {"less_fat", "less_salt", "less_saturated_fat"}),
    ("sausages", "chicken or lean sausages", "less fat", {"less_fat", "less_saturated_fat"}),
    ("cheddar cheese", "a smaller amount of mature cheddar (more flavour per gram)", "less fat and salt", {"less_fat", "less_salt", "less_saturated_fat"}),
    ("cream cheese", "light cream cheese or quark", "less fat, more protein", {"less_fat", "more_protein", "less_calories"}),
    ("milk", "semi-skimmed milk", "less fat", {"less_fat", "less_calories"}),
    ("coconut milk", "light coconut milk", "less saturated fat", {"less_saturated_fat", "less_calories"}),
    ("chocolate", "85% dark chocolate", "less sugar", {"less_sugar"}),
    ("salt", "half the salt plus herbs, lemon zest or spices", "less salt", {"less_salt"}),
    ("soy sauce", "reduced-salt soy sauce", "less salt", {"less_salt"}),
    ("vegetable oil", "bake or air-fry with 1 tbsp of olive oil instead of frying", "fewer calories", {"less_fat", "less_calories"}),
    ("breadcrumbs", "oat or wholemeal breadcrumbs", "more fibre", {"more_fiber"}),
    ("eggs", "keep them: eggs are a cheap source of protein", "protein", {"more_protein"}),
]
SWAPS.sort(key=lambda s: -len(s[0]))  # "sour cream" must win over "cream"

# Product type -> phrases that must appear in a recipe *title* for it to be a
# homemade version of that product. Matching on ingredients alone is not enough:
# "pancakes with Nutella" is not a homemade Nutella.
# Order matters: the most specific category wins.
PRODUCT_TYPES = [
    ("hazelnut", ["hazelnut spread", "chocolate spread", "cocoa spread", "hazelnut butter", "homemade nutella", "healthy nutella"], "chocolate hazelnut spread"),
    ("chocolate-spread", ["chocolate spread", "cocoa spread", "hazelnut spread", "homemade nutella", "healthy nutella"], "chocolate hazelnut spread"),
    ("peanut-butter", ["peanut butter"], "peanut butter"),
    ("spreads", ["spread", "butter"], "spread"),
    ("carrot-cake", ["carrot cake"], "carrot cake"),
    ("muffin", ["muffin"], "muffin"),
    ("cakes", ["cake", "brownie", "muffin"], "cake"),
    ("cereal-bars", ["bar", "bars", "flapjack", "energy balls", "energy bites"], "granola bar"),
    ("biscuits", ["biscuit", "cookie", "cookies", "biscotti", "flapjack"], "cookies"),
    ("cookies", ["cookie", "cookies", "biscuit"], "cookies"),
    ("breakfast-cereals", ["granola", "muesli", "cereal", "porridge", "oatmeal", "overnight oats"], "granola"),
    ("yogurt", ["yogurt", "yoghurt", "skyr", "parfait"], "yogurt"),
    ("ice-cream", ["ice cream", "nice cream", "frozen yogurt", "sorbet", "popsicle"], "ice cream"),
    ("crisps", ["chips", "crisps", "wedges", "fries"], "chips"),
    ("chips", ["chips", "crisps", "wedges", "fries"], "chips"),
    ("pizza", ["pizza", "flatbread"], "pizza"),
    ("bread", ["bread", "loaf", "flatbread", "rolls"], "bread"),
    ("pasta", ["pasta", "spaghetti", "lasagne", "lasagna", "macaroni"], "pasta"),
    ("burger", ["burger"], "burger"),
    ("sodas", ["lemonade", "soda", "spritzer", "iced tea"], "lemonade"),
    ("juice", ["juice", "smoothie"], "juice"),
    ("cheese", ["cheese"], "cheese"),
    ("sauce", ["sauce", "pesto", "ketchup", "dressing"], "sauce"),
    ("hummus", ["hummus"], "hummus"),
]


def product_type(product: dict) -> tuple[list, str] | None:
    """(title phrases, Spoonacular query) for the product, or None if unknown."""
    cats = [product.get("main_category", "")] + list(reversed(product.get("categories") or []))
    for cat in cats:
        slug = cat.split(":", 1)[-1]
        for key, phrases, query in PRODUCT_TYPES:
            if key in slug:
                return phrases, query
    # fallback: the most specific category itself ("en:carrot-cakes" -> "carrot cake")
    slug = (product.get("main_category") or "").split(":", 1)[-1]
    if slug:
        words = slug.replace("-", " ").strip()
        singular = words[:-1] if words.endswith("s") and not words.endswith("ss") else words
        return [singular], singular
    return None


def _title_has(title: str, phrase: str) -> bool:
    t = " " + " ".join(tokens(title)) + " "
    p = " ".join(tokens(phrase))
    return bool(p) and (f" {p} " in t or f" {p}s " in t)


def match(product: dict, recipes: list, limit: int = 2) -> list:
    """Recipes whose TITLE says they are this kind of product."""
    kind = product_type(product)
    if not kind:
        return []
    phrases, _ = kind
    scored = []
    for r in recipes:
        title = r.get("name", "")
        hits = [ph for ph in phrases if _title_has(title, ph)]
        if not hits:
            continue
        score = 2 * len(hits) + (1 if r.get("source") == "community" else 0)
        scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], x[1].get("name", "")))
    return [r for _, r in scored[:limit]]


def from_spoonacular(r: dict) -> dict:
    """Normalize a Spoonacular complexSearch result."""
    nutrients = {n.get("name"): n for n in (r.get("nutrition") or {}).get("nutrients", [])}
    pick = lambda name: round(float(nutrients[name]["amount"]), 1) if name in nutrients else None  # noqa: E731
    steps = [s.get("step", "") for block in (r.get("analyzedInstructions") or []) for s in block.get("steps", [])]
    ingredients = [
        {"name": i.get("name", ""), "measure": f"{round(float(i.get('amount') or 0), 2):g} {i.get('unit', '')}".strip()}
        for i in (r.get("nutrition") or {}).get("ingredients", [])
    ]
    weight = ((r.get("nutrition") or {}).get("weightPerServing") or {})
    grams = float(weight.get("amount") or 0) if weight.get("unit") in ("g", "ml") else 0.0
    per_serving = {
        "energy_kcal": pick("Calories"), "sugars": pick("Sugar"), "fat": pick("Fat"),
        "saturated_fat": pick("Saturated Fat"), "salt": round(pick("Sodium") * 2.5 / 1000, 2) if pick("Sodium") is not None else None,
        "proteins": pick("Protein"), "fiber": pick("Fiber"),
    }
    per_100g = {k: round(v / grams * 100, 2) for k, v in per_serving.items() if v is not None} if grams > 0 else None
    return {
        "recipe_id": f"sp-{r.get('id')}",
        "name": r.get("title", ""),
        "image_url": r.get("image", ""),
        "category": ", ".join((r.get("dishTypes") or [])[:2]),
        "area": f"Ready in {r.get('readyInMinutes')} min, {r.get('servings')} servings" if r.get("readyInMinutes") else "",
        "ingredients": ingredients,
        "instructions": " ".join(steps)[:1500],
        "source_url": r.get("sourceUrl") or r.get("spoonacularSourceUrl") or "",
        "source": "spoonacular",
        "nutrition_per_serving": per_serving,
        "nutrition_per_100g": per_100g,
        "serving_grams": round(grams) if grams else None,
    }


def healthy_swaps(recipe: dict, goals: list, max_swaps: int = 4) -> list:
    goal_set = set(goals)
    swaps, used = [], set()
    for ing in recipe.get("ingredients") or []:
        name = ing.get("name", "").lower()
        if name in used:
            continue
        rule = next((s for s in SWAPS if s[0] in name), None)  # most specific keyword wins
        if rule and (rule[3] & goal_set or not goal_set):
            keyword, swap, reason, _ = rule
            if keyword != "eggs" or "more_protein" in goal_set:
                swaps.append({"ingredient": ing["name"], "measure": ing.get("measure", ""), "swap": swap, "why": reason})
                used.add(name)
        if len(swaps) >= max_swaps:
            break
    return swaps


def spoonacular_query(product: dict) -> tuple[str, str] | None:
    """(query, word that must be in the title) for Spoonacular, or None."""
    kind = product_type(product)
    if not kind:
        return None
    phrases, query = kind
    title_word = tokens(phrases[0])[-1] if phrases else ""
    return query, title_word


def suggest(product: dict, recipes: list, goals: list, extra: list | None = None, limit: int = 3) -> list:
    """`extra`: already-relevant recipes from Spoonacular (searched by title), shown first."""
    out = []
    picked = list(extra or [])[:limit]
    picked += match(product, recipes, limit=max(0, limit - len(picked)))
    for r in picked:
        out.append(
            {
                "recipe_id": r["recipe_id"],
                "name": r["name"],
                "image_url": r.get("image_url", ""),
                "category": r.get("category", ""),
                "area": r.get("area", ""),
                "ingredients": r.get("ingredients", []),
                "instructions": (r.get("instructions") or "")[:1500],
                "source_url": r.get("source_url", ""),
                "community": r.get("source") == "community",
                "author_name": r.get("author_name", ""),
                "source": r.get("source", "themealdb"),
                "nutrition_per_serving": r.get("nutrition_per_serving"),
                "nutrition_per_100g": r.get("nutrition_per_100g"),
                "serving_grams": r.get("serving_grams"),
                "why": r.get("why", ""),
                "swaps": healthy_swaps(r, goals),
            }
        )
    return out
