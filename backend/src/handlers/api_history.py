"""GET /history - the user's recent searches (expire after 30 days via TTL)."""
from smartswap import repository
from smartswap.http_utils import api_handler, user_id


@api_handler
def handler(event, _context):
    return 200, {"items": repository.history(user_id(event))}
