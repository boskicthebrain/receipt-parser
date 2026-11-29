# `receipt-parser` — Low-Memory Receipt & Invoice Parser (PDF + Subprocess OCR)

A standalone, zero-cloud-LLM Python library designed to extract structured fields (`vendor_name`, `invoice_date`, `currency`, `total_amount`, `vat_amount`, `beleg_reference`, and Swiss **Hilfsblatt A** `suggested_category`) from digital PDFs, scanned PDFs, and receipt images.

Built specifically to run on memory-constrained servers (such as a **2 GB RAM Linux VPS running Django / Race Center**):
- **Stage 1 (Deterministic PDF Text):** Extracts embedded digital text using `pdfplumber` / `pypdf` with ~0 extra RAM.
- **Stage 2 (Ephemeral Subprocess OCR):** For scanned PDFs or images (`.png`, `.jpg`, `.webp`), spawns `tesseract` / `pdftoppm` as a short-lived OS subprocess (~80–180 MB peak RAM for 1–3 seconds) and **releases 100% of allocated RAM back to the OS kernel the instant the subprocess exits**.

---

## 1. System Dependencies (Linux / Ubuntu / Debian Server)

On your Linux server (e.g. Race Center), install the lightweight C++ binaries once:

```bash
sudo apt-get update && sudo apt-get install -y tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng poppler-utils
```

On macOS:
```bash
brew install tesseract tesseract-lang poppler
```

---

## 2. Installing in Your Django Project (`Race Center`) or `PersonalFinances`

Add directly to `requirements.txt`:

```text
receipt-parser @ git+https://github.com/boskicthebrain/receipt-parser.git@main
```

Or install via `pip`:

```bash
pip install "git+https://github.com/boskicthebrain/receipt-parser.git@main"
```

---

## 3. Usage in Python / Django (`Race Center`)

```python
from receipt_parser import parse_receipt_file, parse_receipt_text

# 1. Parse a file path (PDF or Image)
parsed = parse_receipt_file("/path/to/galaxus_invoice.pdf")

print(parsed.vendor_name)         # e.g. "Digitec Galaxus AG"
print(parsed.invoice_date)        # e.g. "2025-05-15"
print(parsed.currency)            # e.g. "CHF" | "EUR" | "USD"
print(parsed.total_amount)        # e.g. 601.97
print(parsed.vat_amount)          # e.g. 45.10
print(parsed.beleg_reference)     # e.g. "146937912"
print(parsed.suggested_category)  # e.g. "EINRICHTUNG_AKTIVIERUNG" | "HOSTING" | "TELEFON_INTERNET"
print(parsed.to_dict())
```

### CLI Usage

```bash
receipt-parser /path/to/receipt.pdf
```
