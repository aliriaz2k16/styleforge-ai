"""SECTION: TESTS – DOCUMENT EXTRACTION (Day 26)."""
from pathlib import Path

import pytest

from app.documents.extractor import extract_text

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample_tech_pack_TS1001.txt"


@pytest.mark.skipif(not SAMPLE.exists(), reason="sample tech pack not copied (e.g. inside Docker)")
def test_extract_sample_txt():
    text = extract_text(SAMPLE.name, SAMPLE.read_bytes())
    assert "TS-1001" in text and "BILL OF MATERIAL" in text


def test_extract_pdf_roundtrip():
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Style No: PL-3001 Pique Polo with placket and buttons")
    text = extract_text("tp.pdf", doc.tobytes())
    assert "PL-3001" in text


def test_unsupported_type():
    with pytest.raises(ValueError):
        extract_text("tp.docx", b"...")
