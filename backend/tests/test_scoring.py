from smartswap import scoring
from smartswap.scoring import Preferences, rank


def test_rank_prefers_less_sugar_and_similar(yogurts):
    original, cands = yogurts[0], yogurts
    results = rank(original, cands, Preferences(goals=["less_sugar"]))
    names = [r["product"]["name"] for r in results]
    assert "Chocolate dessert" not in names          # more sugar -> never suggested
    assert "Strawberry yogurt" not in names           # the original itself
    assert names[0] in {"Plain skyr strawberry", "Strawberry greek yogurt light"}
    assert all(r["changes"]["less_sugar"] > 0 for r in results)


def test_vegan_filter(yogurts):
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar"], vegan=True))
    assert [r["product"]["name"] for r in results] == ["Vegan soy strawberry"]


def test_allergen_filter(yogurts):
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar"], exclude_allergens=("en:milk",)))
    assert all("en:milk" not in r["product"]["allergens"] for r in results)


def test_regressions_are_flagged(yogurts):
    results = rank(yogurts[0], yogurts, Preferences(goals=["less_sugar"]), limit=10)
    salty = next(r for r in results if r["product"]["name"] == "Salty strawberry yogurt")
    assert "less_salt" in salty["regressions"]


def test_community_rating_is_bayesian():
    one_five, _, _ = scoring.community_score({"sum": 5, "count": 1})
    many_45, _, _ = scoring.community_score({"sum": 45, "count": 10})
    assert many_45 > one_five
    neutral, avg, count = scoring.community_score(None)
    assert avg == 3.0 and count == 0


def test_ratings_change_the_order(yogurts):
    prefs = Preferences(goals=["less_sugar"])
    base = rank(yogurts[0], yogurts, prefs)
    second = base[1]["product"]["barcode"]
    boosted = rank(yogurts[0], yogurts, prefs, ratings={second: {"sum": 500, "count": 100}})
    assert boosted[0]["score"] >= base[0]["score"] or boosted[0]["product"]["barcode"] == second
    assert next(r for r in boosted if r["product"]["barcode"] == second)["score"] > base[1]["score"]


def test_preferences_defaults():
    p = Preferences.from_dict({"goals": ["bogus"]})
    assert p.goals == scoring.DEFAULT_GOALS


def test_unmet_goal_is_shown_last_with_warning():
    from conftest import off
    from smartswap.normalize import product_from_off
    cat = "en:carrot-cakes"
    cake = product_from_off(off("4000000000001", "Carrot cake", cat, 19.1, 235))
    mix = product_from_off(off("4000000000002", "Carrot cake mix", cat, 0.0, 378))   # less sugar, MORE calories
    light = product_from_off(off("4000000000003", "Light carrot cake", cat, 12.0, 200))
    out = rank(cake, [cake, mix, light], Preferences(goals=["less_sugar", "less_calories"]))
    assert [r["product"]["name"] for r in out] == ["Light carrot cake", "Carrot cake mix"]
    assert out[0]["unmet_goals"] == [] and out[1]["unmet_goals"] == ["less_calories"]
    from smartswap import explain
    explain.explain(cake, out, ["less_sugar", "less_calories"])
    assert "does not meet your goal on calories (+61%)" in out[1]["explanation"]


def test_gluten_detected_from_ingredients_when_tags_missing():
    from conftest import off
    from smartswap.normalize import product_from_off
    cat = "en:biscuits"
    orig = product_from_off(off("5000000000001", "Choco biscuits", cat, 30, 480, ingredients="harina de trigo, azúcar", allergens=()))
    wheat = product_from_off(off("5000000000002", "Light biscuits", cat, 15, 420, ingredients="harina de trigo, avena", allergens=()))
    rice = product_from_off(off("5000000000003", "Rice biscuits sin gluten", cat, 12, 400, ingredients="harina de arroz, sin gluten", allergens=()))
    unknown = product_from_off(off("5000000000004", "Mystery biscuits", cat, 10, 400, ingredients="", allergens=()))
    out = rank(orig, [orig, wheat, rice, unknown], Preferences(goals=["less_sugar"], exclude_allergens=("en:gluten",)))
    assert [r["product"]["name"] for r in out] == ["Rice biscuits sin gluten"]


def test_cocoa_butter_is_not_milk():
    assert "en:milk" not in scoring.allergens_of({"ingredients": "sugar, cocoa butter, hazelnuts"})
    assert "en:milk" in scoring.allergens_of({"ingredients": "sugar, skimmed milk powder"})


def test_personal_rating_moves_a_swap(yogurts):
    prefs = Preferences(goals=["less_sugar"])
    base = rank(yogurts[0], yogurts, prefs)
    last = base[-1]["product"]["barcode"]
    first = base[0]["product"]["barcode"]
    boosted = rank(yogurts[0], yogurts, prefs, personal={last: 5, first: 1})
    assert boosted[0]["product"]["barcode"] == last
    assert boosted[0]["my_rating"] == 5
