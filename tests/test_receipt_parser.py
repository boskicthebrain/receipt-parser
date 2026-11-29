from receipt_parser import parse_receipt_text


def test_parse_galaxus_hardware_receipt():
    sample = """
    Digitec Galaxus AG
    Beleg 146937912
    Datum: 15.05.2025
    Pos. 1: Synology DS1522+ NAS
    MWST 8.1%: CHF 45.10
    Total CHF 601.97
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Digitec Galaxus AG"
    assert parsed.suggested_category == "EINRICHTUNG_AKTIVIERUNG"
    assert parsed.currency == "CHF"
    assert parsed.invoice_date == "2025-05-15"
    assert parsed.beleg_reference == "146937912"
    assert parsed.total_amount == 601.97
    assert parsed.vat_amount == 45.10


def test_parse_digitalocean_usd_receipt():
    sample = """
    DigitalOcean LLC
    Invoice #DO-2025-0199
    Date: 2025-01-31
    Droplet Hosting
    Amount Paid: $19.93
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "DigitalOcean"
    assert parsed.suggested_category == "HOSTING"
    assert parsed.currency == "USD"
    assert parsed.invoice_date == "2025-01-31"
    assert parsed.total_amount == 19.93
