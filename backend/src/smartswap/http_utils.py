"""Helpers for API Gateway HTTP API (payload format 2.0) Lambda proxies."""
import base64
import json
import traceback
from decimal import Decimal
from functools import wraps

from .observability import log, metric


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _default(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(f"not serializable: {type(o)}")


def response(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, default=_default),
    }


def json_body(event: dict) -> dict:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    if not raw:
        return {}
    if len(raw) > 20_000:
        raise ApiError(413, "Request body too large")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "Body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "Body must be a JSON object")
    return data


def user_id(event: dict) -> str:
    """The Cognito `sub` claim, already validated by the API Gateway JWT authorizer."""
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]
    except (KeyError, TypeError) as exc:
        raise ApiError(401, "Unauthorized") from exc


def claims(event: dict) -> dict:
    try:
        return event["requestContext"]["authorizer"]["jwt"]["claims"]
    except (KeyError, TypeError):
        return {}


def api_handler(fn):
    """Uniform error handling + metrics for API Lambdas."""

    @wraps(fn)
    def wrapper(event, context):
        route = event.get("routeKey", "unknown")
        try:
            status, body = fn(event, context)
            return response(status, body)
        except ApiError as err:
            metric("ClientError", route=route)
            log("client_error", route=route, status=err.status, message=err.message)
            return response(err.status, {"error": err.message})
        except Exception as err:  # noqa: BLE001 - last-resort guard
            metric("ServerError", route=route)
            log("server_error", route=route, error=repr(err), trace=traceback.format_exc())
            return response(500, {"error": "Internal error"})

    return wrapper
