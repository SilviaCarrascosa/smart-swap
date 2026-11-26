"""Tiny in-memory text search over a product index stored in S3.

The weekly ingestion writes `index/products.json` (a few hundred KB). Each Lambda
container downloads it once and keeps it in memory for 15 minutes, so typed
searches cost one in-memory scan instead of a DynamoDB Scan or a call to the
rate-limited Open Food Facts search (10 req/min). At a larger scale this would
be replaced by Amazon OpenSearch Serverless.
"""
import json
import time

from .normalize import tokens

_CACHE = {"loaded_at": 0.0, "entries": []}
TTL_SECONDS = 900


def build(products: list) -> list:
    return [
        {
            "b": p["barcode"],
            "n": p.get("name", ""),
            "br": p.get("brand", ""),
            "c": p.get("main_category", ""),
            "p": int(p.get("popularity") or 0),
            "ns": p.get("nutriscore", ""),
            "img": p.get("image_url", ""),
        }
        for p in products
        if p.get("barcode")
    ]


def _hit(q: str, hay: list) -> float:
    if q in hay:
        return 1.0
    for h in hay:
        if len(q) >= 3 and h.startswith(q):  # "choco" -> "chocolate"
            return 0.8
        if len(h) >= 5 and q.startswith(h) and len(h) / len(q) >= 0.7:  # "yogurts" -> "yogurt"
            return 0.8
    return 0.0


def score(query_tokens: list, entry: dict) -> float:
    """Name matches count fully, brand matches 0.9, category matches 0.6.
    Short words never match longer queries ("no" must not match "nocilla")."""
    if not query_tokens:
        return 0.0
    name = tokens(entry.get("n", ""))
    brand = tokens(entry.get("br", ""))
    cat = tokens(entry.get("c", "").split(":")[-1].replace("-", " "))
    if not name:
        return 0.0
    hits = 0.0
    for q in query_tokens:
        hits += max(_hit(q, name), 0.9 * _hit(q, brand), 0.6 * _hit(q, cat))
    coverage = hits / len(query_tokens)
    name_hits = sum(1 for h in name if any(_hit(q, [h]) for q in query_tokens))
    precision = name_hits / len(name)  # prefer "Nutella" over "Nutella Biscuits T20" for "nutella"
    return round(0.8 * coverage + 0.2 * precision, 4)


def search(entries: list, query: str, limit: int = 5, min_score: float = 0.6) -> list:
    q = tokens(query)
    scored = []
    for e in entries:
        s = score(q, e)
        if s >= min_score:
            scored.append((s, e.get("p", 0), e))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [{**e, "score": s} for s, _, e in scored[:limit]]


def load(fetch) -> list:
    """`fetch` is a zero-arg callable returning the JSON text of the index."""
    now = time.time()
    if _CACHE["entries"] and now - _CACHE["loaded_at"] < TTL_SECONDS:
        return _CACHE["entries"]
    try:
        _CACHE["entries"] = json.loads(fetch())
    except Exception:  # noqa: BLE001 - index not built yet: fall back to OFF search
        _CACHE["entries"] = _CACHE["entries"] or []
    _CACHE["loaded_at"] = now
    return _CACHE["entries"]
