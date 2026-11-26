"""Identify a food product from an uploaded photo.

Order of preference:
1. The browser already tries to read the barcode (BarcodeDetector API) before
   uploading, so most photos never reach this module.
2. Amazon Rekognition DetectText: finds printed barcode digits and the product
   / brand name on the packaging.
3. Amazon Rekognition DetectLabels: generic food label ("Yogurt", "Cookie").
4. Bedrock (multimodal) in "live" mode, if enabled.
"""
import re

from . import config
from .aws import client
from .observability import log

GENERIC_LABELS = {
    "Food", "Food and Beverage", "Beverage", "Drink", "Plant", "Produce", "Snack", "Meal", "Dish",
    "Bottle", "Box", "Package", "Label", "Text", "Paper", "Person", "Hand", "Shelf", "Table",
}
_BARCODE = re.compile(r"^\d{8}$|^\d{12,14}$")


def _pick_label(labels: list) -> str:
    best = ""
    for lab in sorted(labels, key=lambda x: -x.get("Confidence", 0)):
        name = lab.get("Name", "")
        cats = {c.get("Name") for c in lab.get("Categories", [])}
        if name in GENERIC_LABELS:
            continue
        if not cats or "Food and Beverage" in cats:
            best = name
            break
    return best


def identify(bucket: str, key: str) -> dict:
    image = {"S3Object": {"Bucket": bucket, "Name": key}}
    rek = client("rekognition")
    result = {"barcode": "", "query": "", "labels": [], "engine": "rekognition"}

    try:
        text = rek.detect_text(Image=image)
        lines = [d["DetectedText"] for d in text.get("TextDetections", []) if d.get("Type") == "LINE" and d.get("Confidence", 0) > 80]
        words = [d["DetectedText"].replace(" ", "") for d in text.get("TextDetections", []) if d.get("Type") == "WORD"]
        result["barcode"] = next((w for w in words + [ln.replace(" ", "") for ln in lines] if _BARCODE.match(w)), "")
        result["query"] = " ".join(sorted(lines, key=len, reverse=True)[:2])[:80]
    except Exception as err:  # noqa: BLE001
        log("detect_text_failed", error=repr(err))

    try:
        labels = rek.detect_labels(Image=image, MaxLabels=15, MinConfidence=70).get("Labels", [])
        result["labels"] = [lab["Name"] for lab in labels][:8]
        label = _pick_label(labels)
        if label:
            result["query"] = f"{result['query']} {label}".strip() if len(result["query"]) < 40 else result["query"]
    except Exception as err:  # noqa: BLE001
        log("detect_labels_failed", error=repr(err))

    if not result["barcode"] and not result["query"] and config.BEDROCK_MODE == "live":
        result.update(_bedrock_identify(bucket, key))
    return result


def _bedrock_identify(bucket: str, key: str) -> dict:
    try:
        obj = client("s3").get_object(Bucket=bucket, Key=key)
        img = obj["Body"].read()
        fmt = "png" if key.lower().endswith(".png") else "jpeg"
        resp = client("bedrock-runtime").converse(
            modelId=config.BEDROCK_MODEL_ID,
            messages=[{"role": "user", "content": [
                {"image": {"format": fmt, "source": {"bytes": img}}},
                {"text": "Name the packaged food product in this photo in at most 5 words (brand + product). Reply with the name only."},
            ]}],
            inferenceConfig={"maxTokens": 30, "temperature": 0},
        )
        return {"query": resp["output"]["message"]["content"][0]["text"].strip()[:80], "engine": "bedrock"}
    except Exception as err:  # noqa: BLE001
        log("bedrock_vision_failed", error=repr(err))
        return {}
