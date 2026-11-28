import json

import pytest

from handlers import api_profile, api_ratings, ingest_report, worker_cache_writer


def event(body=None, route="POST /x", sub="user-1"):
    return {
        "routeKey": route,
        "body": json.dumps(body) if body is not None else None,
        "requestContext": {"authorizer": {"jwt": {"claims": {"sub": sub, "email": "a@b.c"}}}},
    }


def test_unauthenticated_is_401():
    resp = api_profile.handler({"routeKey": "GET /profile", "requestContext": {}}, None)
    assert resp["statusCode"] == 401


def test_profile_validation(monkeypatch):
    saved = {}
    monkeypatch.setattr(api_profile.repository, "put_profile", lambda uid, p: saved.update(p) or p)
    monkeypatch.setattr(api_profile.repository, "get_profile", lambda uid: {"username": "silvia", "followers_count": 3})
    bad = api_profile.handler(event({"goals": ["eat_more_cake"]}, "PUT /profile"), None)
    assert bad["statusCode"] == 400
    ok = api_profile.handler(event({"goals": ["less_salt"], "allergens": ["en:gluten"], "diet": {"vegan": 1}}, "PUT /profile"), None)
    assert ok["statusCode"] == 200 and saved["diet"]["vegan"] is True
    assert saved["username"] == "silvia" and saved["followers_count"] == 3  # social fields survive a goals update


@pytest.mark.parametrize("body", [
    {"original": "1234", "alternative": "12345678", "stars": 5},
    {"original": "12345678", "alternative": "12345678", "stars": 5},
    {"original": "12345678", "alternative": "87654321", "stars": 9},
    {"original": "12345678", "alternative": "87654321", "stars": "x"},
])
def test_ratings_validation(body):
    assert api_ratings.handler(event(body), None)["statusCode"] == 400


def test_ratings_ok(monkeypatch):
    monkeypatch.setattr(api_ratings.repository, "get_product", lambda b: {"barcode": b, "name": b})
    monkeypatch.setattr(api_ratings.repository, "put_rating", lambda *a: {"average": 5, "count": 1})
    resp = api_ratings.handler(event({"original": "12345678", "alternative": "87654321", "stars": 5}), None)
    assert resp["statusCode"] == 200


def test_malformed_json_is_400():
    e = event()
    e["body"] = "{not json"
    assert api_ratings.handler(e, None)["statusCode"] == 400


def test_cache_writer_partial_failures(monkeypatch):
    calls = []
    monkeypatch.setattr(worker_cache_writer.repository, "put_product_if_newer", lambda p: calls.append(p) or True)
    out = worker_cache_writer.handler({"Records": [
        {"messageId": "ok", "body": json.dumps({"barcode": "1", "updated_at": 1})},
        {"messageId": "bad", "body": "not json"},
    ]}, None)
    assert out == {"batchItemFailures": [{"itemIdentifier": "bad"}]}
    assert len(calls) == 1


def test_report_status():
    assert ingest_report.summarize({"categories": [{"status": "FAILED", "category": "a"}]})["status"] == "FAILED"
    partial = ingest_report.summarize({"categories": [{"status": "OK", "stored": 10}, {"status": "FAILED"}]})
    assert partial["status"] == "PARTIAL" and partial["products_stored"] == 10
    assert ingest_report.summarize({"categories": [{"status": "OK", "stored": 1}]})["status"] == "OK"


def test_recipe_validation_and_save(monkeypatch):
    from handlers import api_recipes
    saved = []
    monkeypatch.setattr(api_recipes.repository, "put_recipe", lambda r: saved.append(r))
    monkeypatch.setattr(api_recipes.repository, "get_profile", lambda uid: {"username": "silvia"})
    bad = api_recipes.handler(event({"name": "X", "ingredients": [], "instructions": "short"}, "POST /recipes"), None)
    assert bad["statusCode"] == 400
    ok = api_recipes.handler(event({"name": "Oat cookies", "category": "Snack",
                                    "ingredients": [{"measure": "200 g", "name": "oats"}, {"name": "banana"}],
                                    "instructions": "Mash and bake for 15 minutes."}, "POST /recipes"), None)
    assert ok["statusCode"] == 201 and saved[0]["source"] == "community" and "oats" in saved[0]["keywords"]
    assert saved[0]["author_name"] == "silvia"


def test_web_static_blocks_traversal_and_serves(monkeypatch):
    from handlers import web_static
    monkeypatch.setattr(web_static, "_get", lambda key: (b"<html></html>", "text/html", "no-cache") if key == "index.html" else None)
    assert web_static.handler({"rawPath": "/"}, None)["statusCode"] == 200
    assert web_static.handler({"rawPath": "/../secret"}, None)["statusCode"] == 400
    assert web_static.handler({"rawPath": "/nope.js"}, None)["statusCode"] == 404


def test_ingest_fetch_keeps_partial_pages_and_falls_back(monkeypatch):
    from handlers import ingest_fetch
    from smartswap import external
    monkeypatch.setattr(ingest_fetch.time, "sleep", lambda s: None)
    calls = []

    monkeypatch.setattr(ingest_fetch, "load_state", lambda c: {})

    def classic(category, country="", page_size=50, page=1, sort_by=""):
        calls.append(("classic", page))
        if page == 2:
            raise external.UpstreamError("504")
        return [{"code": str(i)} for i in range(50)]

    def fast(category, country="", page_size=50, page=1, sort_by=""):
        calls.append(("fast", page))
        raise external.UpstreamError("down too")

    monkeypatch.setattr(external, "off_search_category", classic)
    monkeypatch.setattr(external, "off_search_category_fast", fast)
    saved = {}
    monkeypatch.setattr(ingest_fetch.repository, "put_json", lambda k, d: saved.update(d))
    out = ingest_fetch.handler({"category": "en:yogurts", "pages": 2}, None)
    assert out["fetched"] == 50 and out["failed_pages"] == 1
    assert ("fast", 2) in calls


def test_ingest_fetch_fails_only_when_nothing(monkeypatch):
    from handlers import ingest_fetch
    from smartswap import external
    monkeypatch.setattr(ingest_fetch.time, "sleep", lambda s: None)

    monkeypatch.setattr(ingest_fetch, "load_state", lambda c: {})

    def down(*a, **k):
        raise external.UpstreamError("down")

    monkeypatch.setattr(external, "off_search_category", down)
    monkeypatch.setattr(external, "off_search_category_fast", down)
    with pytest.raises(external.UpstreamError):
        ingest_fetch.handler({"category": "en:yogurts", "pages": 1}, None)


def test_incremental_fetch_stops_at_old_products(monkeypatch):
    from handlers import ingest_fetch
    from smartswap import external
    monkeypatch.setattr(ingest_fetch.time, "sleep", lambda s: None)
    last = 1_700_000_000
    monkeypatch.setattr(ingest_fetch, "load_state", lambda c: {"backfilled": True, "last_success": last})
    pages = []

    def classic(category, country="", page_size=50, page=1, sort_by=""):
        pages.append((page, sort_by))
        newest = last + 10 * 86400 - (page - 1) * 6 * 86400  # each page goes 6 days back
        return [{"code": str(page * 100 + i), "last_modified_t": newest - i * 10000} for i in range(50)]

    monkeypatch.setattr(external, "off_search_category", classic)
    monkeypatch.setattr(ingest_fetch.repository, "put_json", lambda k, d: None)
    out = ingest_fetch.handler({"category": "en:yogurts"}, None)
    assert out["mode"] == "incremental" and pages[0][1] == "last_modified_t"
    assert len(pages) == 2 and 50 < out["fetched"] < 100  # stopped inside page 2


def test_process_records_state_only_after_storing(monkeypatch):
    from handlers import ingest_process
    writes = {}
    monkeypatch.setattr(ingest_process.repository, "get_text", lambda k: '{"products": []}')
    monkeypatch.setattr(ingest_process.repository, "put_json", lambda k, d: writes.update({k: d}))
    out = ingest_process.handler({"category": "en:yogurts", "key": "raw/x", "mode": "incremental", "started_at": 5, "complete": True}, None)
    assert out["mode"] == "incremental" and writes["state/ingestion/en_yogurts.json"]["last_success"] == 5
    writes.clear()
    ingest_process.handler({"category": "en:yogurts", "key": "raw/x", "mode": "incremental", "started_at": 6, "complete": False}, None)
    assert writes == {}  # pages were missed: next run re-checks the same period
