import argparse
import json
from .engine import parse_receipt_file


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Standalone low-memory receipt & invoice parser (Deterministic PDF + Subprocess Tesseract OCR)."
    )
    parser.add_argument("file", help="Path to PDF, image, or text receipt")
    parser.add_argument("--lang", default="deu+eng", help="Tesseract OCR language pack(s)")
    args = parser.parse_args()

    parsed = parse_receipt_file(args.file, languages=args.lang)
    print(json.dumps(parsed.to_dict(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
