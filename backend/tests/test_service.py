import pytest

from smartswap import search_index, service


class FakeRepo:
    def __init__(self, products):
        self.products = {p["barcode"]: p for p in products}
        self.enqueued, self.saved = [], []
        self.profile = {"goals": ["less_sugar"], "diet": {}, "allergens": []}
        self.index = search_index.build(products)

    def get_product(self, b): return self.products.get(b)
    def products_in_category(self, c, limit=100): return [p for p in self.products.values() if p["main_category"] == c]
    def enqueue_products(self, ps): self.enqueued += ps
    def get_text(self, key):
        import json
        return json.dumps(self.index)
    def get_profile(self, uid): return self.profile
    def rating_stats(self, o, bs): return {}
    def user_ratings(self, uid, o, bs): return {}
    def all_recipes(self): return []
    def save_search(self, uid, s): self.saved.append(s)


class FakeExt:
    def __init__(self, by_code=None):
        self.by_code = by_code or {}
        self.category_calls = 0
    def off_product(self, b): return self.by_code.get(b)
    def off_search_text(self, q, page_size=10): return []
    def off_search_category(self, c, page_size=50):
        self.category_calls += 1
        return []


class Deps:
    def __init__(self, repo, ext, vision=None):
        self.repo, self.ext, self.vision = repo, ext, vision


@pytest.fixture(autouse=True)
def reset_index_cache():
    search_index._CACHE.update(loaded_at=0.0, entries=[])


def test_search_by_text(yogurts):
    repo = FakeRepo(yogurts)
    out = service.find_swaps("u1", {"query": "strawberry yogurt"}, Deps(repo, FakeExt()))
    assert out["original"]["name"] == "Strawberry yogurt"
    assert out["alternatives"] and out["meta"]["origin"] == "index"
    assert repo.saved[0]["original_barcode"] == "3000000000001"


def test_search_by_barcode_in_query(yogurts):
    out = service.find_swaps("u1", {"query": "3000000000001"}, Deps(FakeRepo(yogurts), FakeExt()))
    assert out["meta"]["origin"] == "cache"


def test_overrides_are_temporary(yogurts):
    repo = FakeRepo(yogurts)
    out = service.find_swaps("u1", {"barcode": "3000000000001", "overrides": {"goals": ["more_protein"], "diet": {"vegan": True}}}, Deps(repo, FakeExt()))
    assert out["preferences"]["goals"] == ["more_protein"] and out["preferences"]["vegan"]
    assert repo.profile["goals"] == ["less_sugar"]  # saved profile untouched


def test_unknown_barcode_goes_to_off_and_is_cached(yogurts):
    from tests_helpers import raw_product
    repo = FakeRepo(yogurts)
    ext = FakeExt({"3000000000099": raw_product("3000000000099")})
    out = service.find_swaps("u1", {"barcode": "3000000000099"}, Deps(repo, ext))
    assert out["meta"]["origin"] == "openfoodfacts"
    assert repo.enqueued[0]["barcode"] == "3000000000099"


def test_not_found(yogurts):
    with pytest.raises(service.NotFound):
        service.find_swaps("u1", {"query": "unicorn steak"}, Deps(FakeRepo(yogurts), FakeExt()))


def test_image_must_belong_to_user(yogurts):
    with pytest.raises(PermissionError):
        service.find_swaps("u1", {"imageKey": "uploads/other/x.jpg"}, Deps(FakeRepo(yogurts), FakeExt()))


def test_image_flow(yogurts):
    class Vision:
        def identify(self, bucket, key): return {"barcode": "", "query": "skyr strawberry", "labels": ["Yogurt"]}
    out = service.find_swaps("u1", {"imageKey": "uploads/u1/a.jpg"}, Deps(FakeRepo(yogurts), FakeExt(), Vision()))
    assert out["original"]["name"] == "Plain skyr strawberry"
    assert out["recognized"]["labels"] == ["Yogurt"]


def test_empty_request():
    with pytest.raises(ValueError):
        service.find_swaps("u1", {}, Deps(FakeRepo([]), FakeExt()))


def test_parent_category_fallback(yogurts):
    from conftest import off
    from smartswap.normalize import product_from_off
    lonely = product_from_off(off("3000000000077", "Rare strawberry yogurt", "en:rare-yogurts", 15.0, 120,
                                  extra_cats=("en:flavoured-yogurts",)))
    repo = FakeRepo(yogurts + [lonely])
    out = service.find_swaps("u1", {"barcode": "3000000000077"}, Deps(repo, FakeExt()))
    assert out["meta"]["candidates"] > 1 and out["alternatives"]


def test_spoonacular_is_cached_and_optional(monkeypatch, yogurts):
    from smartswap import config
    monkeypatch.setattr(config, "SPOONACULAR_API_KEY", "k")
    store = {}
    repo = FakeRepo(yogurts)
    repo.get_text = lambda key: store[key] if key in store else (_ for _ in ()).throw(KeyError(key)) if key.startswith("cache/") else __import__("json").dumps(repo.index)
    repo.put_json = lambda key, data: store.__setitem__(key, __import__("json").dumps(data))
    calls = []

    class Ext(FakeExt):
        def spoonacular_search(self, q, title, goal, number=3, diet="", allergens=()):
            calls.append((q, title, goal))
            return [{"id": 1, "title": "Greek Yogurt Parfait", "nutrition": {"nutrients": [], "ingredients": []}}]

    deps = Deps(repo, Ext())
    out1 = service.find_swaps("u1", {"barcode": "3000000000001"}, deps)
    out2 = service.find_swaps("u1", {"barcode": "3000000000001"}, deps)
    assert out1["recipes"][0]["name"] == "Greek Yogurt Parfait" and out2["recipes"][0]["source"] == "spoonacular"
    assert len(calls) == 1 and calls[0][1] == "yogurt"
    hidden = service.find_swaps("u1", {"barcode": "3000000000001", "overrides": {"show_recipes": False}}, deps)
    assert hidden["recipes"] == []
