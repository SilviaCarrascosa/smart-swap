"""POST /uploads - presigned S3 URL so the browser uploads the photo directly
to S3 (the image never passes through Lambda/API Gateway, which have payload
limits and would cost compute time)."""
from smartswap import repository
from smartswap.http_utils import ApiError, api_handler, json_body, user_id

ALLOWED = {"image/jpeg", "image/png", "image/webp"}


@api_handler
def handler(event, _context):
    uid = user_id(event)
    content_type = json_body(event).get("contentType", "image/jpeg")
    if content_type not in ALLOWED:
        raise ApiError(400, f"contentType must be one of {sorted(ALLOWED)}")
    return 200, repository.presigned_upload(uid, content_type)
