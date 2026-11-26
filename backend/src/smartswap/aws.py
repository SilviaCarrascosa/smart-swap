"""Lazily created boto3 clients.

boto3 is provided by the Lambda runtime, so the deployment package has zero
third-party dependencies. Clients are created on first use and reused across
warm invocations; importing this module does not require boto3 (handy for
unit tests that monkeypatch the data-access layer).
"""
from functools import lru_cache


@lru_cache(maxsize=None)
def client(name: str):
    import boto3  # noqa: PLC0415 - provided by the Lambda runtime

    return boto3.client(name)


@lru_cache(maxsize=None)
def resource(name: str):
    import boto3  # noqa: PLC0415

    return boto3.resource(name)


def table(name: str):
    return resource("dynamodb").Table(name)
