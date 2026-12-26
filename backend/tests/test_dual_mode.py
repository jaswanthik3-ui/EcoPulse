"""Comprehensive unit & API tests for Organization & Household dual-mode features."""

import io
import openpyxl
import pytest
from reportlab.pdfgen import canvas

from app.services.document_extraction_service import (
    extract_document,
    extract_from_text_blob,
)
from app.services.emission_registry_service import (
    calculate_partial_emissions,
    classify_org_threshold,
    compute_normalized_metrics,
)


def _make_pdf_bytes(lines):
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def _make_xlsx_bytes(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_partial_emissions_leaves_unavailable_categories_as_none():
    factors = {"electricity": 0.716, "water": 0.0003, "petrol": 2.31, "diesel": 2.68, "lpg": 1.51}
    res = calculate_partial_emissions(
        electricity_kwh=200.0,
        water_litres=None,
        fuel_litres=None,
        fuel_type=None,
        factors=factors,
    )
    assert res["electricity_emissions_kg"] == 143.2
    assert res["water_emissions_kg"] is None
    assert res["fuel_emissions_kg"] is None
    assert res["total_emissions_kg"] == 143.2
    assert res["unavailable_categories"] == ["water", "fuel"]
    assert res["contribution_pct"] == {"electricity": 100.0}


def test_org_threshold_classification_exact_rules():
    assert classify_org_threshold(4200.0, 5000.0)[0] == "LOW"
    assert classify_org_threshold(5000.0, 5000.0)[0] == "AT_THRESHOLD"
    status_h, var_h = classify_org_threshold(6200.0, 5000.0)
    assert status_h == "HIGH"
    assert var_h == 24.0
    assert classify_org_threshold(1000.0, None) == ("NOT_CONFIGURED", None)


def test_normalized_metrics_for_institutions():
    m = compute_normalized_metrics(6000.0, 300, "students", 1200.0)
    assert m["co2_per_occupant"] == 20.0
    assert m["co2_per_student"] == 20.0
    assert m["co2_per_sqm"] == 5.0


def test_csv_extraction_handles_partial_categories_and_kilolitres():
    csv_bytes = (
        "Month,Electricity (kWh),Water (kL)\n"
        "2026-10,1000,5\n"
        "2026-10,500,2.5\n"
    ).encode("utf-8")
    out = extract_document("campus_oct.csv", csv_bytes, "organization")
    assert out["file_type"] == "csv"
    assert out["validation_status"] == "pending_confirmation"
    ev = out["extracted_values"]
    assert ev["reporting_period"] == "2026-10"
    assert ev["electricity_kwh"] == 1500.0
    assert ev["water_litres"] == 7500.0  # 7.5 kL converted to Litres
    assert ev["fuel_litres"] is None


def test_xlsx_extraction_detects_columns_and_duplicates():
    xlsx_bytes = _make_xlsx_bytes(
        ["Billing Period", "Electricity kWh", "Diesel Litres"],
        [
            ["November 2026", 800, 50],
            ["November 2026", 800, 50],  # duplicate row warning
        ],
    )
    out = extract_document("nov_report.xlsx", xlsx_bytes, "organization")
    assert out["file_type"] == "xlsx"
    assert out["extracted_values"]["reporting_period"] == "2026-11"
    assert out["extracted_values"]["electricity_kwh"] == 1600.0
    assert out["extracted_values"]["fuel_litres"] == 100.0
    assert out["extracted_values"]["fuel_type"] == "diesel"
    assert any("duplicate" in w.lower() for w in out["warnings"])


def test_pdf_extraction_extracts_units_and_ignores_rupee_amount():
    pdf_bytes = _make_pdf_bytes([
        "BESCOM Electricity Bill - October 2026",
        "Total Amount Payable: Rs. 2450",
        "Units Consumed: 215 kWh",
        "Water: 12 kL",
    ])
    out = extract_document("oct_bill.pdf", pdf_bytes, "household")
    assert out["file_type"] == "pdf"
    ev = out["extracted_values"]
    assert ev["reporting_period"] == "2026-10"
    assert ev["electricity_kwh"] == 215.0
    assert ev["water_litres"] == 12000.0
    assert ev["billing_amount_detected"] == 2450.0
    assert any("monetary" in w.lower() or "ignored" in w.lower() for w in out["warnings"])


def test_amount_only_bill_never_calculates_consumption_from_rupees():
    out = extract_from_text_blob(
        "Utility Bill\nBilling Month: December 2026\nTotal Amount Payable: ₹ 1850\nThank you",
        "pypdf_text",
    )
    assert out["validation_status"] == "needs_manual_input"
    assert out["extracted_values"]["electricity_kwh"] is None
    assert out["extracted_values"]["water_litres"] is None
    assert any("monetary" in w.lower() or "amount" in w.lower() for w in out["warnings"])


def test_document_validation_rejects_bad_extensions_and_empty_files():
    with pytest.raises(ValueError, match="empty"):
        extract_document("empty.csv", b"", "organization")

    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_document("script.exe", b"mz", "organization")

    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_document("report.xlsx", b"abc", "household")


def test_image_without_tesseract_honestly_requests_manual_entry():
    # Minimal fake PNG bytes (Tesseract binary isn't installed in this environment)
    out = extract_document("bill.png", b"\x89PNG\r\n\x1a\nfake", "household")
    assert out["file_type"] == "png"
    assert out["confidence"] == "low"
    assert out["validation_status"] == "needs_manual_input"
    assert out["extracted_values"] == {}


def test_reporting_period_labels_and_validation():
    from app.services.dual_mode_service import build_reporting_period_label

    assert build_reporting_period_label("monthly", "2026-10", "2026-10-01", "2026-10-31") == "October 2026"
    assert build_reporting_period_label("quarterly", "2026-07", "2026-07-01", "2026-09-30") == "Q3 2026"
    assert build_reporting_period_label("annual", "2026-01", "2026-01-01", "2026-12-31") == "Annual 2026"
    assert build_reporting_period_label("custom", "2026-02", "2026-02-10", "2026-02-20") == "2026-02-10 to 2026-02-20"
    with pytest.raises(ValueError, match="earlier than start date"):
        build_reporting_period_label("custom", "2026-02", "2026-02-20", "2026-02-10")
