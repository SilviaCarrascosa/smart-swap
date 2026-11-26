"""GET /top - community ranking of the best-rated swaps."""
from smartswap import repository
from smartswap.http_utils import api_handler


@api_handler
def handler(event, _context):
    try:
        limit = max(1, min(int((event.get("queryStringParameters") or {}).get("limit", 10)), 25))
    except ValueError:
        limit = 10
    items = repository.top_swaps(limit)
    return 200, {
        "swaps": [
            {
                "original": {"barcode": i.get("original_barcode"), "name": i.get("original_name")},
                "alternative": {
                    "barcode": i.get("alternative_barcode"),
                    "name": i.get("alternative_name"),
                    "image_url": "" if i.get("alternative_image") == "-" else i.get("alternative_image", ""),
                },
                "average": i.get("average"),
                "count": i.get("count"),
                "score": i.get("bayes"),
            }
            for i in items
        ]
    }
