"""
Standalone, low-memory Receipt & Document Parser Package.
Designed to be shared between PersonalFinances and Race Center (Python/Django).
Executes OCR in ephemeral OS subprocesses so 100% of RAM is released immediately after parsing.
"""

from .engine import ParsedReceipt, parse_receipt_file, parse_receipt_text

__all__ = ["ParsedReceipt", "parse_receipt_file", "parse_receipt_text"]
