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
    (re.compile(r"hetzner", re.I), "Hetzner Online GmbH", "HOSTING", "EUR"),
    (re.compile(r"amazon\s+web\s+services|\baws\b", re.I), "Amazon Web Services", "HOSTING", "USD"),
    (re.compile(r"cloudflare", re.I), "Cloudflare", "HOSTING", "USD"),
    (re.compile(r"digital\s*ocean", re.I), "DigitalOcean", "HOSTING", "USD"),
    (re.compile(r"mailgun", re.I), "Mailgun Technologies, Inc.", "HOSTING", "USD"),
    (re.compile(r"hostpoint", re.I), "Hostpoint AG", "HOSTING", "CHF"),
    (re.compile(r"eunet|mainstream\s+public\s+cloud", re.I), "Eunet", "HOSTING", "EUR"),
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
        re.compile(r"google\s*(?:store|commerce)|pixel", re.I),
        "Google Store",
        "EINRICHTUNG_AKTIVIERUNG",
        "CHF",
    ),
    (re.compile(r"swiss\.com|swiss\s+international\s+air\s+lines", re.I), "SWISS International Air Lines", "REISESPESEN", "CHF"),
    (re.compile(r"\bairbnb\b", re.I), "Airbnb", "REISESPESEN", "EUR"),
    (re.compile(r"hertz|autotechnica", re.I), "Hertz", "REISESPESEN", "EUR"),
    (re.compile(r"naftna\s+industrija\s+srbije|\bnis\b.*(?:bmb|evro|дизел|бензин)", re.I | re.S), "NIS Petrol", "REISESPESEN", "RSD"),
    (re.compile(r"kita|kinderkrippe|hort|stadt\s+z[üu]rich", re.I), "Kita / Kinderbetreuung", "CHILDCARE_KITA", "CHF"),
]

_MONTH_MAP = {
    "jan": 1, "januar": 1, "january": 1,
    "feb": 2, "februar": 2, "february": 2,
    "mar": 3, "mart": 3, "mär": 3, "märz": 3, "maerz": 3, "march": 3,
    "apr": 4, "april": 4,
    "mai": 5, "maj": 5, "may": 5,
    "jun": 6, "juni": 6, "june": 6,
    "jul": 7, "juli": 7, "july": 7,
    "aug": 8, "august": 8, "avg": 8, "avgust": 8,
    "sep": 9, "sept": 9, "september": 9, "septembar": 9,
    "okt": 10, "oktober": 10, "oktobar": 10, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "novembar": 11,
    "dez": 12, "dezember": 12, "dec": 12, "december": 12, "decembar": 12,
}

_MONTH_NAMES_RE = "|".join(sorted(_MONTH_MAP.keys(), key=len, reverse=True))
_AMOUNT_RE = r"((?:\d{1,3}(?:['’.\s]\d{3})+|\d+)(?:[.,]\d{2}|\.-))"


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


def _resolve_ocr_languages(tesseract_bin: str, preferred: tuple[str, ...] = ("deu", "eng", "srp", "srp_latn")) -> str:
    """Returns a '+'-joined Tesseract language string using only installed language packs."""
    try:
        proc = subprocess.run(
            [tesseract_bin, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        installed = {line.strip() for line in proc.stdout.splitlines() if line.strip() and not line.startswith("List ")}
        selected = [lang for lang in preferred if lang in installed]
        if selected:
            return "+".join(selected)
    except Exception:
        pass
    return "eng"


def _run_ephemeral_ocr_subprocess(file_path: Path, languages: Optional[str] = None) -> str:
    """
    Runs Tesseract OCR in a short-lived OS subprocess.
    All memory (~80-180 MB) is immediately released back to Linux/macOS when the subprocess exits.
    Safe for a 2 GB RAM server (such as Race Center).
    """
    tesseract_bin = shutil.which("tesseract")
    if not tesseract_bin:
        return ""

    langs = languages or _resolve_ocr_languages(tesseract_bin)
    suffix = file_path.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}:
        proc = subprocess.run(
            [tesseract_bin, str(file_path), "stdout", "-l", langs, "--oem", "1"],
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
                        [tesseract_bin, img_path, "stdout", "-l", langs, "--oem", "1"],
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


def _parse_single_date(fragment: str) -> Optional[str]:
    """Parses ISO, DD.MM.YYYY, DD/MM/YYYY, German '07. Januar 2025', or English 'Feb 1, 2025' / '1 Jan 2025'."""
    iso_m = re.search(r"\b(20[12]\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b", fragment)
    if iso_m:
        return iso_m.group(0)

    num_m = re.search(r"\b(0?[1-9]|[12]\d|3[01])[./](0?[1-9]|1[0-2])[./](20[12]\d)\b", fragment)
    if num_m:
        day, month, year = num_m.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"

    dmy_m = re.search(
        rf"\b(0?[1-9]|[12]\d|3[01])\.?\s+({_MONTH_NAMES_RE})\.?\s+(20[12]\d)\b",
        fragment,
        re.I,
    )
    if dmy_m:
        day, mon_str, year = dmy_m.groups()
        month = _MONTH_MAP.get(mon_str.lower())
        if month:
            return f"{year}-{month:02d}-{int(day):02d}"

    mdy_m = re.search(
        rf"\b({_MONTH_NAMES_RE})\.?\s+(0?[1-9]|[12]\d|3[01]),?\s+(20[12]\d)\b",
        fragment,
        re.I,
    )
    if mdy_m:
        mon_str, day, year = mdy_m.groups()
        month = _MONTH_MAP.get(mon_str.lower())
        if month:
            return f"{year}-{month:02d}-{int(day):02d}"

    return None


def _extract_date(text: str) -> Optional[str]:
    """Prioritizes labeled invoice/order dates before falling back to any date in the text."""
    # Google Store tabular header: "Bestellnummer Bestellt Ausstellungsdatum Status\nGS.xxx 08.07.2025 ..."
    gs_m = re.search(r"Bestellnummer\s+Bestellt[^\n]*\n\s*\S+\s+(\d{2}\.\d{2}\.\d{4})", text, re.I)
    if gs_m:
        parsed = _parse_single_date(gs_m.group(1))
        if parsed:
            return parsed

    label_patterns = [
        r"\b(?:Rechnungsdatum|Date\s+of\s+issue|Issue\s+Date|Ausgestellt|Order\s*/\s*Invoice\s+date|Invoice\s+date|Datum\s+izdavanja|Tax\s+point\s+date)[:\s]+([^\n]{6,35})",
        r"\b(?:Datum|Date)[:\s]+([^\n]{6,35})",
    ]
    for pat in label_patterns:
        for m in re.finditer(pat, text, re.I):
            parsed = _parse_single_date(m.group(1))
            if parsed:
                return parsed

    return _parse_single_date(text)


def _extract_currency(text: str, default_ccy: str) -> str:
    # Explicit currency declarations take highest precedence
    explicit = re.search(
        r"(?:Currency|Währung)\s*[:\s]+(CHF|EUR|euro|USD|GBP|RSD)\b|\(Amounts\s+in\s+(CHF|EUR|USD|GBP|RSD)\)|Betrag\s+in\s+(CHF|EUR|USD|GBP|RSD)\b",
        text,
        re.I,
    )
    if explicit:
        code = next(g for g in explicit.groups() if g).upper()
        return "EUR" if code == "EURO" else code

    if re.search(r"\bCHF\b|Fr\.", text):
        return "CHF"
    if re.search(r"\bEUR\b|€", text):
        return "EUR"
    if re.search(r"\bUSD\b|\$", text):
        return "USD"
    if re.search(r"\bGBP\b|£", text):
        return "GBP"
    if re.search(r"\bRSD\b|ФИСКАЛНИ\s+РАЧУН|ПФР\s+(?:време|број)|ЗА\s+УПЛАТУ|Повраћај", text, re.I):
        return "RSD"
    return default_ccy


def _extract_beleg_reference(text: str) -> Optional[str]:
    # 1. Galaxus Mobile spaced reference: "Rechnungsnummer GM 10 1609899"
    gm_m = re.search(r"Rechnungsnummer\s+([A-Z]{2}\s+\d{2}\s+\d{5,10})", text)
    if gm_m:
        return gm_m.group(1).strip()

    # 2. Google Store tabular order number: "Bestellnummer Bestellt ...\nGS.7289-4745-5118"
    gs_m = re.search(r"Bestellnummer[^\n]*\n\s*([A-Z]{2}\.[A-Z0-9\-]{6,25})", text)
    if gs_m:
        return gs_m.group(1).strip()

    # 3. Galaxus sales receipt: "Sales receipt / Invoice order 141992042"
    gal_m = re.search(r"Sales\s+receipt\s*/\s*Invoice\s+order\s+([A-Z0-9\-]{5,25})", text, re.I)
    if gal_m:
        return gal_m.group(1).strip()

    # 4. General labeled invoice / receipt numbers (must contain at least one digit)
    # Supports optional short alphabetic prefix separated by space (e.g. "Invoice number IN 56133525")
    for general_m in re.finditer(
        r"(?:Beleg(?:-Nr\.?)?|Rechnungs(?:-Nr\.?|nummer)|Rechnung\s+Nr\.?|Invoice\s*(?:number|No\.?|#)|Ticket(?:nummer|\s+number)|ID\s+priznanice|Reference\s*number|Račun|Bestellnummer)[:\s#]+((?:[A-Z]{2,3}\s+)?[A-Z0-9][A-Z0-9\-\.]{4,24})",
        text,
        re.I,
    ):
        candidate = general_m.group(1).strip()
        if re.search(r"\d", candidate):
            return candidate

    return None


def _extract_total_amount(text: str) -> Optional[float]:
    # Tier 1: Unambiguous gross / payable total labels (ordered by specificity)
    tier1_patterns = [
        # Google Store multiline: "Gesamtsumme der\n529,00 CHF\nBestellung:"
        rf"Gesamtsumme\s+der\s*\n\s*{_AMOUNT_RE}\s*(?:CHF|EUR|USD)?\s*\n\s*Bestellung",
        rf"(?:Rechnungsbetrag|Gesamttotal\s+inkl\.\s*MWST|Total\s+of\s+all\s+deliveries\s+and\s+services|Ukupan\s+iznos\s+sa\s+PDV-om|Укупан\s+износ|ЗА\s+УПЛАТУ|GRAND\s+TOTAL|Total\s+due|Amount\s+Paid|PAID\s*:|Endbetrag|Zu\s+bezahlen|Gesamtbetrag)[^\d\n]{{0,25}}{_AMOUNT_RE}",
    ]
    for pat in tier1_patterns:
        matches = re.findall(pat, text, re.I)
        if matches:
            valid = [v for v in (_parse_swiss_float(m) for m in matches) if v is not None and v > 0]
            if valid:
                return valid[-1]

    # Tier 2: Generic Total lines, excluding net/excl/subtotal lines
    tier2_vals = []
    for line in text.splitlines():
        if re.search(r"\b(?:exkl\.?|excl\.?|subtotal|zwischentotal|usage\s+charges)\b", line, re.I):
            continue
        if re.search(r"\bTotal\b", line, re.I):
            # Take the LAST amount on the line (handles "Total amount 140.67 152.07" -> 152.07)
            nums = re.findall(_AMOUNT_RE, line)
            valid = [v for v in (_parse_swiss_float(n) for n in nums) if v is not None and v > 0]
            if valid:
                tier2_vals.append(valid[-1])
    if tier2_vals:
        return tier2_vals[-1]

    # Tier 3: Fallback currency + amount
    fallback = re.findall(rf"(?:CHF|EUR|USD|€|\$)\s*{_AMOUNT_RE}", text, re.I)
    valid = [v for v in (_parse_swiss_float(m) for m in fallback) if v is not None and v > 0]
    if valid:
        return valid[-1]

    return None


def _extract_vat_amount(text: str, total_amount: Optional[float]) -> Optional[float]:
    # Scrub Swiss/EU VAT registration IDs (e.g. CHE-357.901.451 MWST) so they never match as amounts
    cleaned = re.sub(r"CHE-\d{3}\.\d{3}\.\d{3}(?:[ \t]*(?:MWST|MwSt|VAT))?", " ", text, flags=re.I)
    cleaned = re.sub(r"(?:VAT[ \t]*(?:ID|No\.?)|MWSt\.?-Nr\.?)[ \t]*[:#]?[ \t]*[A-Z0-9.\-]+", " ", cleaned, flags=re.I)

    vat_patterns = [
        # Sunrise / Hetzner VAT table: "8.1 % MwSt. ... 36.96 2.99 39.95" or "02 8.1 % € 2.61 € 0.21 € 2.82"
        rf"\d+(?:[.,]\d+)?\s*%\s*(?:MwSt\.[^\n]*?)?(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}\s+(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}\s+(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}",
        # Explicit labeled VAT amounts
        rf"(?:VAT\s+Amount|Inklusive\s+MwSt\.?|MwSt\.?-Betrag)\s*[:\s]*(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}",
        # DigitalOcean: "VAT Switzerland (8.10%) $1.49"
        rf"VAT\s+[A-Za-z]+\s*\(\d+(?:[.,]\d+)?\s*%\)\s*(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}",
        # Hostpoint: "Umsatzsteuer inkl 8.10% 1.12"
        rf"Umsatzsteuer\s+inkl\.?\s+\d+(?:[.,]\d+)?\s*%\s*{_AMOUNT_RE}",
        # Eunet / Galaxus: "VAT (20%) 2.89€", "MWST 8.1%: CHF 45.10", "VAT 8.10% 11.40"
        rf"(?:MWST|MwSt|VAT)\s*(?:\(?\d+(?:[.,]\d+)?\s*%\)?)?\s*[:\s]*(?:CHF|EUR|USD|€|\$)?\s*{_AMOUNT_RE}",
    ]

    for idx, pat in enumerate(vat_patterns):
        for m in re.finditer(pat, cleaned, re.I):
            raw_val = m.group(2) if idx == 0 else m.group(1)
            val = _parse_swiss_float(raw_val)
            if val is None or val <= 0:
                continue
            if total_amount is not None and (val >= total_amount or val > total_amount * 0.35):
                continue
            return val

    # Fallback: derive VAT from gross - net when a receipt prints grand-total net excl. VAT
    if total_amount is not None:
        net_m = re.search(
            rf"\b(?:Gesamttotal|Total)\s+(?:exkl\.?|excl\.?)\s*(?:MWST|MwSt|VAT)[^\d\n]{{0,20}}{_AMOUNT_RE}",
            cleaned,
            re.I,
        )
        if net_m:
            net_val = _parse_swiss_float(net_m.group(1))
            if net_val is not None and 0 < net_val < total_amount:
                derived = round(total_amount - net_val, 2)
                if 0 < derived <= total_amount * 0.35:
                    return derived

    return None


def _try_parse_paypal_fsr(text: str, extraction_method: str) -> Optional[ParsedReceipt]:
    """Parses PayPal monthly/annual Financial Summary Reports (FSR-*.PDF)."""
    header_m = re.search(
        r"Financial\s+summary\s+report:\s*([^\n]+?)\s+to\s+([^\n]+)",
        text,
        re.I,
    )
    if not header_m or "paypal" not in text.lower():
        return None

    result = ParsedReceipt(
        vendor_name="PayPal",
        suggested_category="PAYPAL_FEES",
        currency=_extract_currency(text, "EUR"),
        extraction_method=extraction_method,
        raw_text=text,
    )

    period_start = _parse_single_date(header_m.group(1))
    period_end = _parse_single_date(header_m.group(2))
    result.invoice_date = period_end or period_start
    if period_start and period_end:
        result.beleg_reference = f"FSR-{period_start.replace('-', '')}-{period_end.replace('-', '')}"

    fees_m = re.search(r"^\s*Fees\s+(-?(?:\d{1,3}(?:['’.,\s]\d{3})*|\d+)[.,]\d{2})\b", text, re.I | re.M)
    if fees_m:
        fees_val = _parse_swiss_float(fees_m.group(1))
        if fees_val is not None:
            result.total_amount = round(abs(fees_val), 2)

    sales_m = re.search(r"^\s*Sales\s+activity\s+--\s+((?:\d{1,3}(?:['’.,\s]\d{3})*|\d+)[.,]\d{2})\b", text, re.I | re.M)
    refunds_m = re.search(r"^\s*Refunds\s+sent\s+(-?(?:\d{1,3}(?:['’.,\s]\d{3})*|\d+)[.,]\d{2})\b", text, re.I | re.M)

    result.metadata = {
        "document_type": "paypal_fsr",
        "period_start": period_start,
        "period_end": period_end,
        "sales_activity": _parse_swiss_float(sales_m.group(1)) if sales_m else None,
        "refunds_sent": _parse_swiss_float(refunds_m.group(1)) if refunds_m else None,
        "fees": result.total_amount,
    }

    score = 0.2
    if result.vendor_name:
        score += 0.25
    if result.invoice_date:
        score += 0.25
    if result.total_amount is not None:
        score += 0.30
    result.confidence = round(min(score, 1.0), 2)
    return result


def _decode_pdf_cids(text: str) -> str:
    """
    Decodes pdfplumber '(cid:NNN)' Latin-1 artifacts (e.g. 'M(cid:228)rz' -> 'März')
    and collapses 4x-overstruck bold PDF labels (e.g. 'AAAAuuuussss...' -> 'Aus...').
    """
    def _repl(m: re.Match[str]) -> str:
        code = int(m.group(1))
        if 32 <= code <= 255:
            return chr(code)
        return m.group(0)

    decoded = re.sub(r"\(cid:(\d{2,3})\)", _repl, text)
    # Stripe/Cloudflare PDFs occasionally emit NUL bytes for non-breaking hyphens (e.g. IN\x0056133525)
    decoded = decoded.replace("\x00", "-")
    # Collapse 4x-duplicated synthetic-bold words (seen in SWISS e-ticket PDFs)
    decoded = re.sub(r"(?:([A-Za-zÄÖÜäöüß])\1{3}){4,}", lambda m: m.group(0)[::4], decoded)
    # Normalize OCR space after decimal separator on thermal receipts (e.g. "6221. 60" -> "6221.60")
    decoded = re.sub(r"(\d)[.,]\s+(\d{2})\b", r"\1.\2", decoded)
    return decoded


def parse_receipt_text(text: str, extraction_method: str = "DETERMINISTIC_TEXT") -> ParsedReceipt:
    """Applies deterministic Swiss/EU/US receipt heuristics to extracted text."""
    text = _decode_pdf_cids(text)
    result = ParsedReceipt(raw_text=text, extraction_method=extraction_method)
    if not text.strip():
        return result

    # 0. Specialized statement parser: PayPal Financial Summary Report (FSR)
    paypal_fsr = _try_parse_paypal_fsr(text, extraction_method=extraction_method)
    if paypal_fsr is not None:
        return paypal_fsr

    # 1. Vendor & Category detection
    default_ccy = "CHF"
    for pattern, vendor, category, rule_ccy in VENDOR_CATEGORY_RULES:
        if pattern.search(text):
            result.vendor_name = vendor
            result.suggested_category = category
            default_ccy = rule_ccy
            break

    if not result.vendor_name:
        first_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if first_lines:
            result.vendor_name = first_lines[0][:80]

    # 2. Currency detection
    result.currency = _extract_currency(text, default_ccy)

    # 3. Date detection
    result.invoice_date = _extract_date(text)

    # 4. Beleg / Invoice Reference detection
    result.beleg_reference = _extract_beleg_reference(text)

    # 5. Total Amount detection (gross incl. VAT)
    result.total_amount = _extract_total_amount(text)

    # 6. VAT / MWST detection (ignoring Swiss/EU tax IDs)
    result.vat_amount = _extract_vat_amount(text, result.total_amount)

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
