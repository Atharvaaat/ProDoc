"""Cloud OCR APIs. HTTP via httpx (AWS via boto3 for SigV4). Credentials come from the integration."""

import asyncio
import re
from typing import Any

import httpx

from prodoc.ocr.base import (
    OCRBlock, OCRProvider, OCRProviderError, OCRResult, OCRWord, PageImage, SettingField,
    poly_to_box, union,
)

TIMEOUT = httpx.Timeout(120.0, connect=10.0)


def _raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code in (401, 403):
        raise OCRProviderError(f"{provider}: authentication failed ({resp.status_code}) — check the API key.")
    if resp.status_code in (400, 404, 413, 415, 422):
        raise OCRProviderError(f"{provider}: request rejected ({resp.status_code}): {resp.text[:300]}")
    resp.raise_for_status()  # 429/5xx → retried by the job runner


def markdown_to_blocks(md: str) -> list[OCRBlock]:
    """Page-precision blocks from a markdown transcription (no geometry available)."""
    blocks = []
    for chunk in re.split(r"\n\s*\n", md.strip()):
        chunk = chunk.strip()
        if not chunk:
            continue
        if chunk.startswith("|") and "\n" in chunk:
            rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in chunk.splitlines()
                    if not re.fullmatch(r"\|?\s*:?-{2,}.*", ln.strip())]
            blocks.append(OCRBlock(chunk, None, None, "table", rows=rows))
        elif chunk.startswith("#"):
            blocks.append(OCRBlock(chunk.lstrip("#").strip(), None, None, "heading"))
        else:
            blocks.append(OCRBlock(chunk, None))
    return blocks


class GoogleVisionProvider(OCRProvider):
    type = "google_vision"
    name = "Google Cloud Vision"
    category = "cloud"
    description = "DOCUMENT_TEXT_DETECTION — dense text and handwriting, word-level boxes."
    granularity = "word"
    install_hint = None
    settings_schema = {
        "api_key": SettingField(label="API key", secret=True, required=True),
        "feature": SettingField(label="Feature", default="DOCUMENT_TEXT_DETECTION",
                                enum=["DOCUMENT_TEXT_DETECTION", "TEXT_DETECTION"]),
        "language_hints": SettingField(label="Language hints", default="", description="Comma-separated, e.g. en,hi"),
        "endpoint": SettingField(label="Endpoint", default="https://vision.googleapis.com/v1/images:annotate"),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        req: dict[str, Any] = {"image": {"content": page.b64}, "features": [{"type": s["feature"]}]}
        hints = [h.strip() for h in (s["language_hints"] or "").split(",") if h.strip()]
        if hints:
            req["imageContext"] = {"languageHints": hints}
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(s["endpoint"], params={"key": s["api_key"]}, json={"requests": [req]})
        _raise_for(r, self.name)
        res = r.json()["responses"][0]
        if "error" in res:
            raise OCRProviderError(f"{self.name}: {res['error'].get('message')}")
        blocks = []
        for pg in res.get("fullTextAnnotation", {}).get("pages", []):
            for blk in pg.get("blocks", []):
                for para in blk.get("paragraphs", []):
                    words = []
                    for w in para.get("words", []):
                        text = "".join(sym.get("text", "") for sym in w.get("symbols", []))
                        pts = [(v.get("x", 0), v.get("y", 0)) for v in w["boundingBox"]["vertices"]]
                        words.append(OCRWord(text, poly_to_box(pts), w.get("confidence")))
                    if words:
                        blocks.append(OCRBlock(" ".join(w.text for w in words), union(w.bbox for w in words),
                                               para.get("confidence"), "paragraph", words))
        return OCRResult(blocks, "word", model=s["feature"].lower())


class AzureDocumentIntelligenceProvider(OCRProvider):
    type = "azure_document_intelligence"
    name = "Azure AI Document Intelligence"
    category = "cloud"
    description = "prebuilt-read / prebuilt-layout models — printed + handwritten text with word polygons."
    granularity = "word"
    settings_schema = {
        "endpoint": SettingField(label="Endpoint", required=True, description="https://<resource>.cognitiveservices.azure.com"),
        "api_key": SettingField(label="API key", secret=True, required=True),
        "model_id": SettingField(label="Model", default="prebuilt-read", enum=["prebuilt-read", "prebuilt-layout"]),
        "api_version": SettingField(label="API version", default="2024-11-30"),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        url = f"{s['endpoint'].rstrip('/')}/documentintelligence/documentModels/{s['model_id']}:analyze"
        headers = {"Ocp-Apim-Subscription-Key": s["api_key"]}
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(url, params={"api-version": s["api_version"]}, headers=headers,
                             json={"base64Source": page.b64})
            _raise_for(r, self.name)
            op = r.headers.get("operation-location")
            if not op:
                raise OCRProviderError(f"{self.name}: no operation-location in response")
            for _ in range(120):
                await asyncio.sleep(1.0)
                pr = await c.get(op, headers=headers)
                _raise_for(pr, self.name)
                body = pr.json()
                if body.get("status") == "succeeded":
                    break
                if body.get("status") == "failed":
                    raise OCRProviderError(f"{self.name}: analysis failed: {body.get('error')}")
            else:
                raise TimeoutError(f"{self.name}: analysis did not finish in time")
        pg = (body.get("analyzeResult", {}).get("pages") or [{}])[0]

        def box(poly):
            return poly_to_box(list(zip(poly[0::2], poly[1::2])))

        words = [OCRWord(w["content"], box(w["polygon"]), w.get("confidence")) for w in pg.get("words", [])]
        blocks = []
        for ln in pg.get("lines", []):
            lb = box(ln["polygon"])
            mine = [w for w in words if lb[0] - 2 <= (w.bbox[0] + w.bbox[2]) / 2 <= lb[2] + 2
                    and lb[1] - 2 <= (w.bbox[1] + w.bbox[3]) / 2 <= lb[3] + 2]
            blocks.append(OCRBlock(ln["content"], lb, None, "line", mine))
        return OCRResult(blocks, "word", model=s["model_id"])


class AWSTextractProvider(OCRProvider):
    type = "aws_textract"
    name = "Amazon Textract"
    category = "cloud"
    description = "DetectDocumentText — lines and words with normalized geometry."
    granularity = "word"
    python_packages = ("boto3",)
    install_hint = "pip install boto3"
    settings_schema = {
        "region": SettingField(label="Region", default="us-east-1"),
        "access_key_id": SettingField(label="Access key ID", secret=True,
                                      description="Leave empty to use the default AWS credential chain."),
        "secret_access_key": SettingField(label="Secret access key", secret=True),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        import boto3

        client = boto3.client("textract", region_name=s["region"],
                              aws_access_key_id=s.get("access_key_id") or None,
                              aws_secret_access_key=s.get("secret_access_key") or None)
        try:
            res = await asyncio.to_thread(client.detect_document_text, Document={"Bytes": page.png})
        except client.exceptions.InvalidParameterException as e:
            raise OCRProviderError(f"{self.name}: {e}") from e
        W, H = page.width, page.height

        def box(g):
            b = g["BoundingBox"]
            return (b["Left"] * W, b["Top"] * H, (b["Left"] + b["Width"]) * W, (b["Top"] + b["Height"]) * H)

        by_id = {b["Id"]: b for b in res["Blocks"]}
        blocks = []
        for b in res["Blocks"]:
            if b["BlockType"] != "LINE":
                continue
            ids = [i for rel in b.get("Relationships", []) if rel["Type"] == "CHILD" for i in rel["Ids"]]
            words = [OCRWord(by_id[i]["Text"], box(by_id[i]["Geometry"]), by_id[i]["Confidence"] / 100)
                     for i in ids if by_id.get(i, {}).get("BlockType") == "WORD"]
            blocks.append(OCRBlock(b["Text"], box(b["Geometry"]), b["Confidence"] / 100, "line", words))
        return OCRResult(blocks, "word", model="textract:detect_document_text")


class MistralOCRProvider(OCRProvider):
    type = "mistral_ocr"
    name = "Mistral OCR"
    category = "cloud"
    description = "Document-understanding OCR returning structured markdown (tables, equations). Page-level geometry."
    granularity = "page"
    settings_schema = {
        "api_key": SettingField(label="API key", secret=True, required=True),
        "model": SettingField(label="Model", default="mistral-ocr-latest"),
        "base_url": SettingField(label="Base URL", default="https://api.mistral.ai"),
    }

    async def recognize(self, page: PageImage, s: dict[str, Any]) -> OCRResult:
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            r = await c.post(f"{s['base_url'].rstrip('/')}/v1/ocr",
                             headers={"Authorization": f"Bearer {s['api_key']}"},
                             json={"model": s["model"], "document": {
                                 "type": "image_url", "image_url": f"data:image/png;base64,{page.b64}"}})
        _raise_for(r, self.name)
        body = r.json()
        md = "\n\n".join(p.get("markdown", "") for p in body.get("pages", []))
        return OCRResult(markdown_to_blocks(md), "page", model=body.get("model", s["model"]),
                         usage=body.get("usage_info") or {})


