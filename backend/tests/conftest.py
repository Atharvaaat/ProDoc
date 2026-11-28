import asyncio
import io

import pytest
from fastapi.testclient import TestClient

from prodoc.engines.pii.recognizers import _V_D, _V_P


def make_aadhaar(prefix: str = "23456789012") -> str:
    """Append a valid Verhoeff check digit."""
    inv = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]
    c = 0
    for i, ch in enumerate(reversed(prefix)):
        c = _V_D[c][_V_P[(i + 1) % 8][int(ch)]]
    n = prefix + str(inv[c])
    return f"{n[:4]} {n[4:8]} {n[8:]}"


AADHAAR = make_aadhaar()


def make_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Tax Invoice")
    c.setAuthor("Jane Example")
    c.setFont("Helvetica-Bold", 22)
    c.drawString(72, 780, "TAX INVOICE")
    c.setFont("Helvetica", 11)
    lines = [
        "Invoice Number: INV-2026-0042    Due Date: 2026-12-15",
        "Bill To: Jane Example, jane.example@example.com",
        "Phone: +91 98765 43210",
        "Card: 4111 1111 1111 1111",
        f"Aadhaar: {AADHAAR}",
        "PAN: ABCPE1234F",
        "Subtotal 1000.00   GST 180.00   Amount Due 1180.00",
    ]
    y = 740
    for ln in lines:
        c.drawString(72, y, ln)
        y -= 22
    # simple ruled table
    x0, y0, cw, rh = 72, 520, 150, 20
    rows = [["Item", "Qty", "Price"], ["Widget", "2", "400.00"], ["Gadget", "1", "600.00"]]
    for r, row in enumerate(rows):
        for col, val in enumerate(row):
            c.rect(x0 + col * cw, y0 - r * rh, cw, rh)
            c.drawString(x0 + col * cw + 4, y0 - r * rh + 6, val)
    c.showPage()
    c.setFont("Helvetica", 11)
    c.drawString(72, 780, "Page two: contact billing@example.org for questions.")
    c.save()
    return buf.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PRODOC_DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("PRODOC_LOCAL_STORAGE_ROOT", str(tmp_path / "objects"))
    monkeypatch.setenv("PRODOC_RUN_WORKER_IN_API", "false")
    monkeypatch.setenv("PRODOC_SECRET_KEY_FILE", str(tmp_path / "secret.key"))
    from prodoc.core import config, db
    from prodoc import storage

    from prodoc.core import secrets

    config.get_settings.cache_clear()
    storage.get_storage.cache_clear()
    secrets._fernet.cache_clear()
    db.reset_engine()
    from prodoc.main import create_app

    with TestClient(create_app()) as c:
        yield c
    db.reset_engine()
    config.get_settings.cache_clear()
    storage.get_storage.cache_clear()


@pytest.fixture
def drain():
    from prodoc.orchestration.jobs import JobRunner

    return lambda: asyncio.run(JobRunner(concurrency=4).drain())


@pytest.fixture
def pdf_bytes():
    return make_pdf()
