"""Serves the website through API Gateway (GET / and GET /{proxy+}).

Why: AWS Academy Learner Lab does not allow creating CloudFront distributions,
and an S3 static website is HTTP only. Browsers only allow the camera, the
service worker (offline/PWA install) and secure cookies on HTTPS pages.
API Gateway already gives us HTTPS, so a tiny Lambda streams the files from the
private web bucket. Bonus: the site and the API share one origin (no CORS).
In a normal AWS account this is CloudFront + S3 (see infra/frontend.tf)."""
import base64
import os
import time

from smartswap.aws import client

BUCKET = os.environ.get("WEB_BUCKET", "")
TEXT_TYPES = ("text/", "application/javascript", "application/json", "application/manifest+json", "image/svg+xml")
_cache: dict = {}
TTL = 30  # seconds: deployments show up quickly, warm requests skip S3


def _get(key: str):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        obj = client("s3").get_object(Bucket=BUCKET, Key=key)
    except client("s3").exceptions.NoSuchKey:
        obj = None
    except Exception as err:  # noqa: BLE001 - AccessDenied for missing keys
        if "AccessDenied" in repr(err) or "NoSuchKey" in repr(err):
            obj = None
        else:
            raise
    value = None
    if obj:
        value = (obj["Body"].read(), obj.get("ContentType", "application/octet-stream"), obj.get("CacheControl", "no-cache"))
    _cache[key] = (time.time(), value)
    return value


def handler(event, _context):
    path = (event.get("rawPath") or "/").lstrip("/")
    if not path or path.endswith("/"):
        path += "index.html"
    if ".." in path:
        return {"statusCode": 400, "body": "bad path"}
    found = _get(path)
    if not found:
        return {"statusCode": 404, "headers": {"Content-Type": "text/plain"}, "body": "Not found"}
    body, ctype, cache = found
    headers = {
        "Content-Type": ctype,
        "Cache-Control": cache,
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    }
    if ctype.startswith(TEXT_TYPES):
        return {"statusCode": 200, "headers": headers, "body": body.decode("utf-8")}
    return {"statusCode": 200, "headers": headers, "body": base64.b64encode(body).decode(), "isBase64Encoded": True}
