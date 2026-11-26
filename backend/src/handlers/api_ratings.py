"""POST /ratings - a user rates a suggested swap (1-5 stars).

One rating per user per (original, alternative) pair: the user id is the sort
key, so re-rating overwrites instead of double counting."""
import re

from smartswap import repository
from smartswap.http_utils import ApiError, api_handler, json_body, user_id
from smartswap.observability import metric

BARCODE = re.compile(r"^\d{8,14}$")


@api_handler
def handler(event, _context):
    uid = user_id(event)
    body = json_body(event)
    original, alternative = str(body.get("original", "")), str(body.get("alternative", ""))
    try:
        stars = int(body.get("stars"))
    except (TypeError, ValueError) as err:
        raise ApiError(400, "stars must be an integer 1-5") from err
    if not BARCODE.match(original) or not BARCODE.match(alternative) or original == alternative:
        raise ApiError(400, "original and alternative must be different barcodes")
    if not 1 <= stars <= 5:
        raise ApiError(400, "stars must be an integer 1-5")
    orig_p = repository.get_product(original)
    alt_p = repository.get_product(alternative)
    if not orig_p or not alt_p:
        raise ApiError(404, "unknown product")
    stats = repository.put_rating(uid, orig_p, alt_p, stars)
    metric("Ratings", stars=stars)
    return 200, {"original": original, "alternative": alternative, "stars": stars, "community": stats}
