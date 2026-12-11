"""
=====================================================================
SECTION: DOCUMENT PROCESSING (PyMuPDF + OCR)
=====================================================================
Turns an uploaded tech pack into plain text the agents can read.

  PDF with real text   -> PyMuPDF page.get_text()          (fast, accurate)
  Scanned PDF page     -> render page to image -> Tesseract OCR
  Image (png/jpg)      -> Tesseract OCR
  TXT / CSV            -> decoded directly

OCR needs the Tesseract program installed on the machine:
  Ubuntu/Docker: apt-get install -y tesseract-ocr   (already in Dockerfile)
  Windows: install from https://github.com/UB-Mannheim/tesseract/wiki
If Tesseract is missing we skip OCR and say so instead of crashing.
"""
import io
import logging

log = logging.getLogger(__name__)

MIN_CHARS_PER_PAGE = 40   # below this a page is treated as "scanned"


def _ocr_image_bytes(png_bytes: bytes) -> str:
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return "[OCR unavailable: install pytesseract and Pillow]"
    try:
        return pytesseract.image_to_string(Image.open(io.BytesIO(png_bytes)))
    except pytesseract.TesseractNotFoundError:
        return "[OCR unavailable: Tesseract program not installed]"


def extract_pdf(data: bytes) -> str:
    import fitz  # PyMuPDF's import name

    pages: list[str] = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for number, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            if len(text) < MIN_CHARS_PER_PAGE:
                # Probably a scanned page – render at 200 DPI and OCR it.
                pix = page.get_pixmap(dpi=200)
                text = _ocr_image_bytes(pix.tobytes("png")).strip()
                log.info("Page %s OCR'd (%s chars)", number, len(text))
            pages.append(f"--- Page {number} ---\n{text}")
    return "\n\n".join(pages)


def extract_text(filename: str, data: bytes) -> str:
    """Pick the right extractor by file extension."""
    name = filename.lower()
    if name.endswith(".pdf"):
        return extract_pdf(data)
    if name.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")):
        return _ocr_image_bytes(data)
    if name.endswith((".txt", ".csv", ".md")):
        return data.decode("utf-8", errors="replace")
    raise ValueError(f"Unsupported file type: {filename}. Use PDF, image, TXT or CSV.")
