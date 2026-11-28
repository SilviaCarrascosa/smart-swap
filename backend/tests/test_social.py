import json

import pytest

from handlers import api_library, api_profile, api_recipes, api_social
from smartswap import social


def ev(route, body=None, sub="u1", params=None, claims=None):
    c = {"sub": sub, "email": "a@b.c", **(claims or {})}
    return {"routeKey": route, "body": json.dumps(body) if body is not None else None,
            "pathParameters": params or {}, "requestContext": {"authorizer": {"jwt": {"claims": c}}}}


@pytest.mark.parametrize("name,ok", [
    ("silvia", True), ("anna_s", True), ("m.ghiveci", True), ("ab", False), ("Has Space", False),
    ("_lead", False), ("trail.", False), ("a..b", False), ("admin", False), ("x" * 21, False),
])
def test_username_rules(name, ok):
    assert social.valid_username(social.normalize_username(name)) is ok


def test_username_is_case_insensitive():
    assert social.normalize_username("@Silvia") == "silvia"


def test_availability(monkeypatch):
    monkeypatch.setattr(social, "username_owner", lambda n: "someone" if n == "taken" else None)
    r = lambda n: json.loads(api_social.handler(ev("GET /usernames/{username}", params={"username": n}), None)["body"])  # noqa: E731
    assert r("taken")["available"] is False
    assert r("Free_Name")["available"] is True and r("Free_Name")["username"] == "free_name"
    assert r("x")["reason"] == "invalid"


def test_claim_conflict_is_409(monkeypatch):
    monkeypatch.setattr(api_social.repository, "get_profile", lambda uid: {})

    def taken(*a):
        raise social.Conflict("x")

    monkeypatch.setattr(social, "claim_username", taken)
    assert api_social.handler(ev("PUT /profile/username", {"username": "silvia"}), None)["statusCode"] == 409


def test_follow_is_idempotent_and_not_self(monkeypatch):
    monkeypatch.setattr(social, "username_owner", lambda n: {"anna": "u2", "me": "u1"}.get(n))
    monkeypatch.setattr(social, "public_user", lambda uid: {"username": "anna", "followers": 1, "following": 0})

    def already(a, b):
        raise social.Conflict("dup")

    monkeypatch.setattr(social, "follow", already)
    ok = api_social.handler(ev("POST /users/{username}/follow", params={"username": "anna"}), None)
    assert ok["statusCode"] == 200 and json.loads(ok["body"])["i_follow"] is True

    def selfie(a, b):
        raise ValueError("You cannot follow yourself.")

    monkeypatch.setattr(social, "follow", selfie)
    assert api_social.handler(ev("POST /users/{username}/follow", params={"username": "me"}), None)["statusCode"] == 400
    assert api_social.handler(ev("POST /users/{username}/follow", params={"username": "ghost"}), None)["statusCode"] == 404


def test_feed_merges_newest_first(monkeypatch):
    from smartswap import social as s
    monkeypatch.setattr(s, "following_ids", lambda uid, limit=100: ["a", "b"])
    data = {"a": [{"recipe_id": "1", "author": "a", "updated_at": 5}], "b": [{"recipe_id": "2", "author": "b", "updated_at": 9}]}
    monkeypatch.setattr(s, "recipes_by", lambda uid, n=20: data[uid])
    assert [r["recipe_id"] for r in s.feed("me")] == ["2", "1"]


def test_snapshot_strips_unknown_and_bad_urls():
    snap = api_library.snapshot({"recipe_id": "sp-1", "name": "Spread", "image_url": "https://evil.example/x.png",
                                 "source_url": "javascript:alert(1)", "nutrition_per_100g": {"sugars": 4, "hack": 1}, "extra": "x"})
    assert snap["image_url"] == "" and snap["source_url"] == "" and snap["nutrition_per_100g"] == {"sugars": 4.0}
    assert "extra" not in snap
    from smartswap.http_utils import ApiError
    with pytest.raises(ApiError):
        api_library.snapshot({"recipe_id": "../../x", "name": "a"})


def test_library_routes(monkeypatch):
    calls = []
    monkeypatch.setattr(social, "create_folder", lambda uid, n: calls.append(("create", n)) or {"folder_id": "f1", "name": n})
    monkeypatch.setattr(social, "get_folder", lambda uid, f: {"folder_id": f, "name": "Breakfast", "count": 1})
    monkeypatch.setattr(social, "save_recipe", lambda uid, f, r: calls.append(("save", f, r["recipe_id"])))
    assert api_library.handler(ev("POST /folders", {"name": "  Breakfast  "}), None)["statusCode"] == 201
    assert api_library.handler(ev("POST /folders", {"name": ""}), None)["statusCode"] == 400
    r = api_library.handler(ev("POST /folders/{folderId}/recipes", {"recipe": {"recipe_id": "u-1", "name": "Oat cookies"}},
                               params={"folderId": "f1"}), None)
    assert r["statusCode"] == 201 and calls[-1] == ("save", "f1", "u-1")
    assert api_library.handler(ev("GET /folders/{folderId}", params={"folderId": "../x"}), None)["statusCode"] == 400


def test_profile_claims_signup_username(monkeypatch):
    monkeypatch.setattr(api_profile.repository, "get_profile", lambda uid: {"goals": ["less_sugar"]})
    monkeypatch.setattr(social, "claim_username", lambda uid, n, cur: n)
    monkeypatch.setattr(social, "rename_author", lambda uid, n: 0)
    out = json.loads(api_profile.handler(ev("GET /profile", claims={"preferred_username": "silvia"}), None)["body"])
    assert out["username"] == "silvia" and out["followers"] == 0


def test_sharing_requires_username(monkeypatch):
    monkeypatch.setattr(api_recipes.repository, "get_profile", lambda uid: {})
    body = {"name": "Oat cookies", "ingredients": [{"name": "oats"}], "instructions": "Mix and bake 15 minutes."}
    assert api_recipes.handler(ev("POST /recipes", body), None)["statusCode"] == 409
