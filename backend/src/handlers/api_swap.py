"""POST /swap - find healthier alternatives for a product."""
from smartswap.http_utils import ApiError, api_handler, json_body, user_id
from smartswap.service import NotFound, find_swaps


@api_handler
def handler(event, _context):
    uid = user_id(event)
    body = json_body(event)
    try:
        return 200, find_swaps(uid, body)
    except NotFound as err:
        raise ApiError(404, str(err)) from err
    except PermissionError as err:
        raise ApiError(403, "Forbidden") from err
    except ValueError as err:
        raise ApiError(400, str(err)) from err
