from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional


@dataclass
class ParsedReceipt:
    """Structured output from parsing a receipt or invoice (PDF or Image)."""

    vendor_name: Optional[str] = None
    invoice_date: Optional[str] = None  # ISO format YYYY-MM-DD when recognized
    currency: str = "CHF"
    total_amount: Optional[float] = None
    vat_amount: Optional[float] = None
    beleg_reference: Optional[str] = None
    suggested_category: str = "UEBRIGE_AUSLAGEN"
    extraction_method: str = "DETERMINISTIC_TEXT"  # DETERMINISTIC_TEXT | SUBPROCESS_OCR
    confidence: float = 0.0
    raw_text: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


VENDOR_CATEGORY_RULES = [
    (re.compile(r"digital\s*ocean", re.I), "DigitalOcean", "HOSTING", "USD"),
    (re.compile(r"mailgun", re.I), "Mailgun Technologies, Inc.", "HOSTING", "USD"),
    (re.compile(r"hostpoint", re.I), "Hostpoint AG", "HOSTING", "CHF"),
    (re.compile(r"eunet", re.I), "Eunet", "HOSTING", "EUR"),
    (re.compile(r"jetbrains|pycharm", re.I), "JetBrains", "HOSTING", "EUR"),
    (re.compile(r"sunrise", re.I), "Sunrise GmbH", "TELEFON_INTERNET", "CHF"),
    (
        re.compile(r"galaxus.*(mobile|telefon|abo)", re.I | re.S),
        "Galaxus Mobile",
        "TELEFON_INTERNET",
        "CHF",
    ),
    (
        re.compile(r"digitec|galaxus", re.I),
        "Digitec Galaxus AG",
        "EINRICHTUNG_AKTIVIERUNG",
        "CHF",
    ),
    (
        re.compile(r"google\s*store|pixel", re.I),
        "Google Store",
        "EINRICHTUNG_AKTIVIERUNG",
        "CHF",
    ),
    (re.compile(r"kita|kinderkrippe|hort|stadt\s+z[üu]rich", re.I), "Kita / Kinderbetreuung", "CHILDCARE_KITA", "CHF"),
]


def _extract_pdf_text_deterministic(pdf_path: Path) -> str:
    """Extracts embedded digital text from a PDF without launching OCR."""
    try:
        import pdfplumber

        pages_text = []
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                if t.strip():
                    pages_text.append(t)
        return "\n".join(pages_text).strip()
    except Exception:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(pdf_path))
            return "\n".join((p.extract_text() or "") for p in reader.pages).strip()
        except Exception:
            return ""


def _run_ephemeral_ocr_subprocess(file_path: Path, languages: str = "deu+eng") -> str:
    """
    Runs Tesseract OCR in a short-lived OS subprocess.
    All memory (~80-180 MB) is immediately released back to Linux/macOS when the subprocess exits.
    Safe for a 2 GB RAM server (such as Race Center).
    """
    tesseract_bin = shutil.which("tesseract")
    if not tesseract_bin:
        return ""

    suffix = file_path.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}:
        proc = subprocess.run(
            [tesseract_bin, str(file_path), "stdout", "-l", languages, "--oem", "1"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return proc.stdout.strip()

    if suffix == ".pdf":
        pdftoppm_bin = shutil.which("pdftoppm")
        if not pdftoppm_bin:
            return ""
        with tempfile.TemporaryDirectory(prefix="receipt_ocr_") as tmpdir:
            subprocess.run(
                [pdftoppm_bin, "-png", "-r", "200", str(file_path), os.path.join(tmpdir, "page")],
                capture_output=True,
                timeout=30,
                check=False,
            )
            page_texts = []
            for img_name in sorted(os.listdir(tmpdir)):
                if img_name.endswith(".png"):
                    img_path = os.path.join(tmpdir, img_name)
                    proc = subprocess.run(
                        [tesseract_bin, img_path, "stdout", "-l", languages, "--oem", "1"],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        check=False,
                    )
                    if proc.stdout.strip():
                        page_texts.append(proc.stdout.strip())
            return "\n".join(page_texts).strip()

    return ""


def _parse_swiss_float(raw: str) -> Optional[float]:
    cleaned = raw.strip().replace("'", "").replace("’", "").replace(" ", "")
    cleaned = re.sub(r"\.-$", ".00", cleaned)
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_receipt_text(text: str, extraction_method: str = "DETERMINISTIC_TEXT") -> ParsedReceipt:
    """Applies deterministic Swiss/EU/US receipt heuristics to extracted text."""
    result = ParsedReceipt(raw_text=text, extraction_method=extraction_method)
    if not text.strip():
        return result

    # 1. Vendor & Category detection
    for pattern, vendor, category, default_ccy in VENDOR_CATEGORY_RULES:
        if pattern.search(text):
            result.vendor_name = vendor
            result.suggested_category = category
            result.currency = default_ccy
            break

    if not result.vendor_name:
        first_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if first_lines:
            result.vendor_name = first_lines[0][:80]

    # 2. Currency override if explicit symbol/code present
    if re.search(r"\bCHF\b|Fr\.", text):
        result.currency = "CHF"
    elif re.search(r"\bEUR\b|€", text):
        result.currency = "EUR"
    elif re.search(r"\bUSD\b|\$", text):
        result.currency = "USD"

    # 3. Date detection (ISO YYYY-MM-DD or Swiss DD.MM.YYYY)
    iso_match = re.search(r"\b(20[12]\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b", text)
    if iso_match:
        result.invoice_date = iso_match.group(0)
    else:
        ch_match = re.search(r"\b(0?[1-9]|[12]\d|3[01])\.(0?[1-9]|1[0-2])\.(20[12]\d)\b", text)
        if ch_match:
            day, month, year = ch_match.groups()
            result.invoice_date = f"{year}-{int(month):02d}-{int(day):02d}"

    # 4. Beleg / Invoice Reference detection
    beleg_match = re.search(
        r"(?:Beleg(?:-Nr\.?)?|Rechnungs(?:-Nr\.?|nummer)|Invoice\s*(?:No\.?|#)|Bestellnummer)[:\s#]*([A-Z0-9\-]{5,25})",
        text,
        re.I,
    )
    if beleg_match:
        result.beleg_reference = beleg_match.group(1)

    # 5. Total Amount detection
    total_patterns = [
        r"(?:Total|Gesamtbetrag|Rechnungsbetrag|Amount\s*Due|Amount\s*Paid|Zu\s*bezahlen|Endbetrag)[^\d\n]{0,25}((?:\d{1,3}(?:['’.,\s]\d{3})*|\d+)(?:[.,]\d{2}|\.-))",
        r"(?:CHF|EUR|USD|€|\$)\s*((?:\d{1,3}(?:['’.,\s]\d{3})*|\d+)(?:[.,]\d{2}|\.-))",
    ]
    for pat in total_patterns:
        matches = re.findall(pat, text, re.I)
        if matches:
            parsed_vals = [_parse_swiss_float(m) for m in matches]
            valid_vals = [v for v in parsed_vals if v is not None and v > 0]
            if valid_vals:
                result.total_amount = valid_vals[-1]
                break

    # 6. VAT / MWST detection (supports optional VAT rate like 'MWST 8.1%: CHF 45.10')
    vat_match = re.search(
        r"(?:MWST|MwSt|VAT)(?:\s*\d+(?:[.,]\d+)?\s*%)?[^\d\n]{0,25}((?:\d{1,3}(?:['’]\d{3})*|\d+)[.,]\d{2})",
        text,
        re.I,
    )
    if vat_match:
        result.vat_amount = _parse_swiss_float(vat_match.group(1))

    # Confidence calculation
    score = 0.2
    if result.vendor_name:
        score += 0.25
    if result.invoice_date:
        score += 0.25
    if result.total_amount is not None:
        score += 0.30
    result.confidence = round(min(score, 1.0), 2)
    return result


def parse_receipt_file(file_path: str | Path, languages: str = "deu+eng") -> ParsedReceipt:
    """
    Parses a PDF, image, or text receipt.
    Stage 1: Fast deterministic text extraction for digital PDFs/text files.
    Stage 2: Ephemeral subprocess OCR (Tesseract) if the PDF is scanned or the input is an image.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Receipt file not found: {path}")

    suffix = path.suffix.lower()
    if suffix in {".txt", ".csv"}:
        text = path.read_text(encoding="utf-8", errors="replace")
        return parse_receipt_text(text, extraction_method="DETERMINISTIC_TEXT")

    if suffix == ".pdf":
        text = _extract_pdf_text_deterministic(path)
        if len(text) >= 20:
            return parse_receipt_text(text, extraction_method="DETERMINISTIC_TEXT")
        # Fallback to Stage 2 subprocess OCR for scanned PDFs
        ocr_text = _run_ephemeral_ocr_subprocess(path, languages=languages)
        return parse_receipt_text(ocr_text, extraction_method="SUBPROCESS_OCR")

    # Image receipt (.png, .jpg, etc.) -> Stage 2 subprocess OCR
    ocr_text = _run_ephemeral_ocr_subprocess(path, languages=languages)
    return parse_receipt_text(ocr_text, extraction_method="SUBPROCESS_OCR")
