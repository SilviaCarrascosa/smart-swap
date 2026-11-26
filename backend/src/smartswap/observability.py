"""Structured logging and CloudWatch Embedded Metric Format (EMF).

EMF lets us publish custom metrics just by printing a JSON line: CloudWatch
Logs extracts the metric asynchronously, so there is no extra API call (and no
extra latency or cost) on the request path.
"""
import json
import logging
import time

from . import config

logger = logging.getLogger("smartswap")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)
logger.setLevel(logging.INFO)


def log(event: str, **fields) -> None:
    logger.info(json.dumps({"event": event, **fields}, default=str))


def metric(name: str, value: float = 1, unit: str = "Count", **dimensions) -> None:
    dims = {k: str(v) for k, v in dimensions.items()}
    payload = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": config.METRICS_NAMESPACE,
                    "Dimensions": [list(dims.keys())] if dims else [[]],
                    "Metrics": [{"Name": name, "Unit": unit}],
                }
            ],
        },
        name: value,
        **dims,
    }
    print(json.dumps(payload))
