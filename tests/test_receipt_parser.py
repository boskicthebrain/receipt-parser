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


def test_parse_digitalocean_full_invoice_ignores_swiss_vat_id():
    sample = """
    DigitalOcean LLC Invoice number: 504177528
    Date of issue: February 1, 2025
    VAT ID: CHE-357.901.451 MWST
    Summary
    Subtotal $18.44
    VAT Switzerland (8.10%) $1.49
    Total due $19.93
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "DigitalOcean"
    assert parsed.invoice_date == "2025-02-01"
    assert parsed.beleg_reference == "504177528"
    assert parsed.currency == "USD"
    assert parsed.total_amount == 19.93
    assert parsed.vat_amount == 1.49


def test_parse_mailgun_invoice():
    sample = """
    Mailgun Technologies, Inc. Invoice
    Invoice Number #76353344
    Issue Date Feb 1, 2025
    GRAND TOTAL $7.76
    Payments $7.76
    DUE $0.00
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Mailgun Technologies, Inc."
    assert parsed.suggested_category == "HOSTING"
    assert parsed.invoice_date == "2025-02-01"
    assert parsed.beleg_reference == "76353344"
    assert parsed.currency == "USD"
    assert parsed.total_amount == 7.76
    assert parsed.vat_amount is None


def test_parse_sunrise_invoice_with_cid_umlaut_and_rounding():
    sample = """
    Sunrise GmbH
    Rechnungsnummer 1536506419
    Rechnungsdatum 06. M(cid:228)rz 2025
    Betrag in CHF
    Rechnungsbetrag 40.65
    8.1 % MwSt. (Leistungen von Sunrise) 37.62 3.05 40.67
    MwSt.-Nr. CHE-116.310.814 MWST
    Total Dienstleistungen 40.67
    Retention Discount Internet (bis 31.12.2025) - 61.03
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Sunrise GmbH"
    assert parsed.suggested_category == "TELEFON_INTERNET"
    assert parsed.invoice_date == "2025-03-06"
    assert parsed.beleg_reference == "1536506419"
    assert parsed.currency == "CHF"
    assert parsed.total_amount == 40.65
    assert parsed.vat_amount == 3.05


def test_parse_galaxus_mobile_prefers_gross_over_excl_mwst():
    sample = """
    Digitec Galaxus AG abos.galaxus.ch
    Rechnungsbetrag CHF 16.50
    Rechnungsdatum 2. Februar 2025
    Rechnungsnummer GM 10 1609899
    Gesamttotal inkl. MWST in CHF 16.50
    Gesamttotal exkl. MWST in CHF 15.26
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Galaxus Mobile"
    assert parsed.suggested_category == "TELEFON_INTERNET"
    assert parsed.invoice_date == "2025-02-02"
    assert parsed.beleg_reference == "GM 10 1609899"
    assert parsed.currency == "CHF"
    assert parsed.total_amount == 16.50
    assert parsed.vat_amount == 1.24


def test_parse_galaxus_sales_receipt_gross_and_vat():
    sample = """
    Digitec Galaxus AG www.galaxus.ch
    Sales receipt / Invoice order 141992042
    Order / Invoice date 18.03.2025
    VAT ID CHE-109.049.266
    Currency CHF
    Total amount 140.67 152.07
    VAT 8.10% 11.40
    Total of all deliveries and services CHF 152.07
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Digitec Galaxus AG"
    assert parsed.invoice_date == "2025-03-18"
    assert parsed.beleg_reference == "141992042"
    assert parsed.currency == "CHF"
    assert parsed.total_amount == 152.07
    assert parsed.vat_amount == 11.40


def test_parse_eunet_mainstream_serbian_eur_invoice():
    sample = """
    Mainstream Public Cloud Services d.o.o.
    Račun: 122-02-25-000206
    Datum izdavanja: 05.02.2025.
    UKUPNO ZA PLAĆANJE: 2028.00
    Currency: euro
    Tax base 14.43€
    VAT (20%) 2.89€
    Ukupan iznos sa PDV-om 17.32€
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Eunet"
    assert parsed.suggested_category == "HOSTING"
    assert parsed.invoice_date == "2025-02-05"
    assert parsed.beleg_reference == "122-02-25-000206"
    assert parsed.currency == "EUR"
    assert parsed.total_amount == 17.32
    assert parsed.vat_amount == 2.89


def test_parse_hostpoint_invoice():
    sample = """
    Rechnung Nr. 73398810
    Datum: 06.04.2025
    MWSt-Nr.: CHE-101.974.997 MWST
    A4 Umsatzsteuer inkl 8.10% 1.12 13.88
    Total: 15.00
    Hostpoint AG | www.hostpoint.ch
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Hostpoint AG"
    assert parsed.suggested_category == "HOSTING"
    assert parsed.invoice_date == "2025-04-06"
    assert parsed.beleg_reference == "73398810"
    assert parsed.currency == "CHF"
    assert parsed.total_amount == 15.00
    assert parsed.vat_amount == 1.12


def test_parse_jetbrains_invoice():
    sample = """
    VAT No: CHE-154.638.368 MWST
    Reference number: CH2025-24547
    Issue date: 16.7.2025
    PyCharm Personal annual subscription 59.00 EUR
    VAT Amount: 4.78 EUR
    Total: 63.78 EUR
    PAID: 63.78 EUR
    billing@jetbrains.com
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "JetBrains"
    assert parsed.suggested_category == "HOSTING"
    assert parsed.invoice_date == "2025-07-16"
    assert parsed.beleg_reference == "CH2025-24547"
    assert parsed.currency == "EUR"
    assert parsed.total_amount == 63.78
    assert parsed.vat_amount == 4.78


def test_parse_google_store_receipt():
    sample = """
    Beleg
    Google Commerce Ltd
    Bestellnummer Bestellt Ausstellungsdatum Status
    GS.7289-4745-5118 08.07.2025 23.05.2026 In Rechnung gestellt
    Pixel 9 Pro mit 128 GB
    Gesamtsumme der
    529,00 CHF
    Bestellung:
    Inklusive MwSt.: 39,64 CHF
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Google Store"
    assert parsed.invoice_date == "2025-07-08"
    assert parsed.beleg_reference == "GS.7289-4745-5118"
    assert parsed.currency == "CHF"
    assert parsed.total_amount == 529.00
    assert parsed.vat_amount == 39.64


def test_parse_paypal_financial_summary_report():
    sample = """
    Financial summary report: 1 Jan 2025 to 31 Jan 2025
    PayPal Account: merchant@example.com
    (Amounts in EUR)
    Balance Beginning Ending
    Total balance 16’738.71 17’181.26
    Activity Debit Credit
    Sales activity -- 1’199.19
    Refunds sent 0.00 0.00
    Fees -70.60 --
    Payment fees -70.60 0.00
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "PayPal"
    assert parsed.suggested_category == "PAYPAL_FEES"
    assert parsed.invoice_date == "2025-01-31"
    assert parsed.beleg_reference == "FSR-20250101-20250131"
    assert parsed.currency == "EUR"
    assert parsed.total_amount == 70.60
    assert parsed.metadata["document_type"] == "paypal_fsr"
    assert parsed.metadata["period_start"] == "2025-01-01"
    assert parsed.metadata["period_end"] == "2025-01-31"
    assert parsed.metadata["sales_activity"] == 1199.19


def test_parse_hetzner_and_aws_invoices():
    hetzner = """
    Hetzner Online GmbH
    Rechnungsnummer: 081000123456
    Rechnungsdatum: 01.06.2026
    Gesamtbetrag EUR 4.90
    """
    p_hetz = parse_receipt_text(hetzner)
    assert p_hetz.vendor_name == "Hetzner Online GmbH"
    assert p_hetz.suggested_category == "HOSTING"
    assert p_hetz.currency == "EUR"
    assert p_hetz.total_amount == 4.90

    aws = """
    Amazon Web Services EMEA SARL
    Invoice Number: EUIN26-998877
    Invoice Date: June 3, 2026
    Total Amount Due USD 1.25
    """
    p_aws = parse_receipt_text(aws)
    assert p_aws.vendor_name == "Amazon Web Services"
    assert p_aws.suggested_category == "HOSTING"
    assert p_aws.currency == "USD"
    assert p_aws.total_amount == 1.25


def test_parse_hetzner_slash_date_and_vat_table():
    sample = """
    Hetzner Online GmbH
    Invoice no.: 085001071877
    Invoice date: 05/07/2026
    Tax code Tax rate Total (excl. VAT) Tax Total
    02 8.1 % € 2.61 € 0.21 € 2.82
    Total € 2.61 € 0.21 € 2.82
    The VAT registration number of Hetzner Online GmbH is: CHE-482.971.449 MWST
    """
    parsed = parse_receipt_text(sample)
    assert parsed.vendor_name == "Hetzner Online GmbH"
    assert parsed.invoice_date == "2026-07-05"
    assert parsed.beleg_reference == "085001071877"
    assert parsed.currency == "EUR"
    assert parsed.total_amount == 2.82
    assert parsed.vat_amount == 0.21


def test_parse_swiss_eticket_overstruck_bold_and_airbnb_serbian_date():
    swiss = """
    Mr John DOE
    Buchungsreferenz Ticketnummer Vielfliegerstatus Seite
    AB12CD 7240000123456 Member 1
    Abflugsdatum 26 Januar 2027
    AAAAuuuussssggggeeeesssstttteeeelllllllltttt 04/10/2026
    TTTTiiiicccckkkkeeeettttnnnnuuuummmmmmmmeeeerrrr 7240000123456 AAAAggggeeeennnnttttuuuurrrr SWISS.COM ADC
    Total CHF 148.25
    """
    p_swiss = parse_receipt_text(swiss)
    assert p_swiss.vendor_name == "SWISS International Air Lines"
    assert p_swiss.suggested_category == "REISESPESEN"
    assert p_swiss.invoice_date == "2026-10-04"
    assert p_swiss.beleg_reference == "7240000123456"
    assert p_swiss.currency == "CHF"
    assert p_swiss.total_amount == 148.25

    airbnb = """
    Vaša priznanica od Airbnb-a
    ID priznanice: RCABCDEF12 · 25. maj 2026.
    Ukupno (EUR) € 276,62
    Plaćen iznos (EUR) € 276,62
    Airbnb Payments UK Ltd.
    """
    p_air = parse_receipt_text(airbnb)
    assert p_air.vendor_name == "Airbnb"
    assert p_air.suggested_category == "REISESPESEN"
    assert p_air.invoice_date == "2026-05-25"
    assert p_air.beleg_reference == "RCABCDEF12"
    assert p_air.currency == "EUR"
    assert p_air.total_amount == 276.62


def test_parse_cloudflare_nul_hyphen_and_galaxus_multi_person_vat():
    cf = """
    Invoice
    Invoice number IN\x0056133525
    Date of issue January 26, 2026
    Cloudflare, Inc.
    Subtotal $0.41
    Total $0.41
    Amount due $0.52 USD
    """
    p_cf = parse_receipt_text(cf)
    assert p_cf.vendor_name == "Cloudflare"
    assert p_cf.invoice_date == "2026-01-26"
    assert p_cf.beleg_reference == "IN-56133525"
    assert p_cf.currency == "USD"
    assert p_cf.total_amount == 0.41

    galaxus_family = """
    Digitec Galaxus AG abos.galaxus.ch
    Rechnungsbetrag CHF 101.06
    Rechnungsdatum 2. Februar 2026
    Rechnungsnummer GM 10 2559292
    Zwischentotal inkl. MWST in CHF 4.00
    Zwischentotal exkl. MWST in CHF 3.70
    Gesamttotal exkl. MWST in CHF 93.48
    """
    p_gal = parse_receipt_text(galaxus_family)
    assert p_gal.vendor_name == "Galaxus Mobile"
    assert p_gal.total_amount == 101.06
    assert p_gal.vat_amount == 7.58
