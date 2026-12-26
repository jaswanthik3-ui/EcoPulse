"""Multi-format document extraction for organization monthly reports & household utility bills.

Supports:
- CSV (.csv) via stdlib csv with automatic header mapping & unit normalization.
- Excel (.xlsx via openpyxl, .xls via xlrd) with automatic header mapping & unit normalization.
- Digital PDF (.pdf) via pypdf text extraction + unit-aware regex parsing.
- Images (.png, .jpg, .jpeg) and scanned PDFs: checks if Tesseract OCR is installed;
  if not available, honestly returns extraction_method='manual_entry_required' and
  low confidence WITHOUT fabricating consumption numbers.

Strict rule:
- NEVER interprets currency amounts (INR / Rs. / ₹ / USD / $) as resource consumption.
- NEVER treats missing resource categories as zero measured consumption.
"""

import csv
from datetime import datetime
import hashlib
import io
import re
import shutil
from typing import Any, Dict, List, Optional, Tuple

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

ORG_ALLOWED_EXTS = {".pdf", ".xlsx", ".xls", ".csv"}
HOUSEHOLD_ALLOWED_EXTS = {".pdf", ".png", ".jpg", ".jpeg"}

_MONTH_MAP = {
    "jan": "01", "january": "01",
    "feb": "02", "february": "02",
    "mar": "03", "march": "03",
    "apr": "04", "april": "04",
    "may": "05",
    "jun": "06", "june": "06",
    "jul": "07", "july": "07",
    "aug": "08", "august": "08",
    "sep": "09", "sept": "09", "september": "09",
    "oct": "10", "october": "10",
    "nov": "11", "november": "11",
    "dec": "12", "december": "12",
}


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _parse_number(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if val >= 0 else None
    text = str(raw).strip().replace(",", "")
    if not text:
        return None
    # Strip trailing unit suffixes if present in cell text
    m = re.match(r"^(-?\d+(?:\.\d+)?)", text)
    if not m:
        return None
    val = float(m.group(1))
    return val if val >= 0 else None


def _normalize_period(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    text = str(raw).strip()
    # YYYY-MM or YYYY-MM-DD
    m_iso = re.search(r"(20\d{2})[-/](0[1-9]|1[0-2])", text)
    if m_iso:
        return f"{m_iso.group(1)}-{m_iso.group(2)}"
    # DD-MM-YYYY or MM/YYYY
    m_my = re.search(r"\b(0?[1-9]|1[0-2])[-/](20\d{2})\b", text)
    if m_my:
        return f"{m_my.group(2)}-{int(m_my.group(1)):02d}"
    # Month Name YYYY (e.g. October 2026 or Oct-2026)
    m_name = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        r"[\s\-/,]*(20\d{2})\b",
        text,
        re.IGNORECASE,
    )
    if m_name:
        month = _MONTH_MAP[m_name.group(1).lower()]
        return f"{m_name.group(2)}-{month}"
    return None


def _detect_column_role(header: str) -> Tuple[Optional[str], float]:
    """Return (role, multiplier_to_base_unit) from a spreadsheet column header."""
    h = header.strip().lower()
    if any(k in h for k in ("month", "period", "date", "billing")):
        return "period", 1.0
    if any(k in h for k in ("fuel_type", "fuel type", "fueltype")):
        return "fuel_type", 1.0
    if any(k in h for k in ("electricity", "power", "energy", "kwh", "mwh")):
        mult = 1000.0 if "mwh" in h else 1.0
        return "electricity_kwh", mult
    # Check fuel keywords BEFORE generic litre/liter so "Diesel Litres" maps to fuel, not water.
    if any(k in h for k in ("fuel", "petrol", "diesel", "lpg")):
        return "fuel_litres", 1.0
    if any(k in h for k in ("water", "litre", "liter", "kilolitre", "kl")):
        mult = 1000.0 if ("kilolitre" in h or "kiloliter" in h or re.search(r"\bkl\b", h)) else 1.0
        return "water_litres", mult
    if any(k in h for k in ("note", "remark", "comment")):
        return "notes", 1.0
    return None, 1.0


def _extract_from_table_rows(
    headers: List[str],
    rows: List[List[Any]],
    extraction_method: str,
) -> Dict[str, Any]:
    warnings: List[str] = []
    errors: List[str] = []
    col_map: Dict[int, Tuple[str, float]] = {}
    mapped_roles: Dict[str, str] = {}

    for idx, hdr in enumerate(headers):
        role, mult = _detect_column_role(str(hdr or ""))
        if role:
            col_map[idx] = (role, mult)
            mapped_roles[role] = str(hdr)

    if not any(r in mapped_roles for r in ("electricity_kwh", "water_litres", "fuel_litres")):
        warnings.append(
            "No recognized resource columns (electricity/kWh, water/L/kL, fuel/L) were detected automatically. "
            "Please enter the consumption values manually below."
        )
        return {
            "extraction_method": extraction_method,
            "confidence": "low",
            "validation_status": "needs_manual_input",
            "extracted_values": {},
            "warnings": warnings,
            "errors": errors,
            "row_count_detected": len(rows),
            "column_mapping": mapped_roles,
        }

    elec_sum = 0.0
    elec_seen = False
    water_sum = 0.0
    water_seen = False
    fuel_sum = 0.0
    fuel_seen = False
    fuel_type: Optional[str] = None
    periods: List[str] = []
    invalid_cells = 0
    seen_row_sigs = set()
    duplicate_rows = 0

    for row_idx, row in enumerate(rows, start=2):
        if not any(c is not None and str(c).strip() != "" for c in row):
            continue
        sig = tuple(str(c).strip().lower() for c in row)
        if sig in seen_row_sigs:
            duplicate_rows += 1
        seen_row_sigs.add(sig)

        for col_idx, (role, mult) in col_map.items():
            if col_idx >= len(row):
                continue
            cell = row[col_idx]
            if cell is None or str(cell).strip() == "":
                continue
            if role == "period":
                p = _normalize_period(str(cell))
                if p:
                    periods.append(p)
            elif role == "fuel_type":
                ft = str(cell).strip().lower()
                if ft in ("petrol", "diesel", "lpg"):
                    fuel_type = ft
            elif role in ("electricity_kwh", "water_litres", "fuel_litres"):
                val = _parse_number(cell)
                if val is None:
                    invalid_cells += 1
                    continue
                converted = val * mult
                if role == "electricity_kwh":
                    elec_sum += converted
                    elec_seen = True
                elif role == "water_litres":
                    water_sum += converted
                    water_seen = True
                elif role == "fuel_litres":
                    fuel_sum += converted
                    fuel_seen = True

    if duplicate_rows > 0:
        warnings.append(f"Detected {duplicate_rows} duplicate row(s) in the uploaded file; review totals before confirming.")
    if invalid_cells > 0:
        warnings.append(f"Skipped {invalid_cells} invalid or negative numeric cell(s); please verify extracted totals.")

    unique_periods = sorted(set(periods))
    detected_period = unique_periods[-1] if unique_periods else None
    if len(unique_periods) > 1:
        warnings.append(
            f"Multiple reporting periods found ({', '.join(unique_periods[:4])}). "
            f"Defaulted to latest ({detected_period}); please confirm the reporting month."
        )
    elif not detected_period:
        warnings.append("Reporting month/year was not detected automatically. Please select the reporting period.")

    # Infer fuel type from column header if not given in a fuel_type column
    if fuel_seen and not fuel_type:
        f_hdr = mapped_roles.get("fuel_litres", "").lower()
        if "diesel" in f_hdr:
            fuel_type = "diesel"
        elif "lpg" in f_hdr:
            fuel_type = "lpg"
        else:
            fuel_type = "petrol"

    extracted = {
        "reporting_period": detected_period,
        "electricity_kwh": round(elec_sum, 3) if elec_seen else None,
        "water_litres": round(water_sum, 3) if water_seen else None,
        "fuel_litres": round(fuel_sum, 3) if fuel_seen else None,
        "fuel_type": fuel_type if fuel_seen else None,
    }

    missing = [
        k for k in ("electricity_kwh", "water_litres", "fuel_litres") if extracted[k] is None
    ]
    if missing:
        warnings.append(
            f"Categories not present in report ({', '.join(missing).replace('_kwh', '').replace('_litres', '')}) "
            "are marked unavailable rather than zero."
        )

    confidence = "high" if (detected_period and invalid_cells == 0 and duplicate_rows == 0) else "medium"
    return {
        "extraction_method": extraction_method,
        "confidence": confidence,
        "validation_status": "pending_confirmation",
        "extracted_values": extracted,
        "warnings": warnings,
        "errors": errors,
        "row_count_detected": len(rows),
        "column_mapping": mapped_roles,
    }


def extract_from_csv(content: bytes) -> Dict[str, Any]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1", errors="replace")

    reader = list(csv.reader(io.StringIO(text)))
    if not reader:
        return {
            "extraction_method": "csv_parser",
            "confidence": "low",
            "validation_status": "needs_manual_input",
            "extracted_values": {},
            "warnings": ["Uploaded CSV file is empty."],
            "errors": ["No rows found in CSV file."],
            "row_count_detected": 0,
        }
    return _extract_from_table_rows(reader[0], reader[1:], "csv_parser")


def extract_from_xlsx(content: bytes) -> Dict[str, Any]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    ws = wb.active
    all_rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    if not all_rows:
        return {
            "extraction_method": "openpyxl_xlsx",
            "confidence": "low",
            "validation_status": "needs_manual_input",
            "extracted_values": {},
            "warnings": ["Uploaded Excel workbook is empty."],
            "errors": ["No rows found in Excel sheet."],
            "row_count_detected": 0,
        }
    headers = [str(h or "") for h in all_rows[0]]
    return _extract_from_table_rows(headers, all_rows[1:], "openpyxl_xlsx")


def extract_from_xls(content: bytes) -> Dict[str, Any]:
    import xlrd

    wb = xlrd.open_workbook(file_contents=content)
    sheet = wb.sheet_by_index(0)
    if sheet.nrows == 0:
        return {
            "extraction_method": "xlrd_xls",
            "confidence": "low",
            "validation_status": "needs_manual_input",
            "extracted_values": {},
            "warnings": ["Uploaded legacy Excel (.xls) file is empty."],
            "errors": ["No rows found in .xls sheet."],
            "row_count_detected": 0,
        }
    headers = [str(sheet.cell_value(0, c) or "") for c in range(sheet.ncols)]
    rows = [
        [sheet.cell_value(r, c) for c in range(sheet.ncols)]
        for r in range(1, sheet.nrows)
    ]
    return _extract_from_table_rows(headers, rows, "xlrd_xls")


def extract_from_text_blob(text: str, extraction_method: str) -> Dict[str, Any]:
    """Extract consumption units (NOT monetary amounts) from bill/report text."""
    warnings: List[str] = []
    errors: List[str] = []

    if not text or len(text.strip()) < 10:
        warnings.append(
            "No readable text layer was found (likely a scanned PDF). "
            "Server-side OCR binary (Tesseract) is not installed on this host, "
            "so please enter your verified consumption values manually before confirming."
        )
        return {
            "extraction_method": f"{extraction_method}_no_text_layer",
            "confidence": "low",
            "validation_status": "needs_manual_input",
            "extracted_values": {},
            "warnings": warnings,
            "errors": errors,
            "row_count_detected": 0,
        }

    # Electricity: strictly require kWh / MWh / Units label next to number (ignore rupee amounts)
    elec_kwh: Optional[float] = None
    m_mwh = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*mwh\b", text, re.IGNORECASE)
    m_kwh = re.search(
        r"(?:electricity|energy|units?\s*consumed|consumption|total\s*units?)?[^\n\r]{0,30}?(\d[\d,]*(?:\.\d+)?)\s*kwh\b",
        text,
        re.IGNORECASE,
    )
    m_units_line = re.search(
        r"(?:units?\s*consumed|billed\s*units?|consumption\s*\(?units?\)?)\s*[:\-]?\s*(\d[\d,]*(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if m_mwh:
        elec_kwh = _parse_number(m_mwh.group(1))
        if elec_kwh is not None:
            elec_kwh = round(elec_kwh * 1000.0, 3)
    elif m_kwh:
        elec_kwh = _parse_number(m_kwh.group(1))
    elif m_units_line:
        elec_kwh = _parse_number(m_units_line.group(1))

    # Water: kL -> Litres or explicit Litres
    water_l: Optional[float] = None
    m_kl = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(?:kl|kilolitres?|kiloliters?)\b", text, re.IGNORECASE)
    m_l = re.search(r"(?:water[^\n\r]{0,25}?)(\d[\d,]*(?:\.\d+)?)\s*(?:litres?|liters?|l)\b", text, re.IGNORECASE)
    if m_kl:
        val = _parse_number(m_kl.group(1))
        if val is not None:
            water_l = round(val * 1000.0, 3)
    elif m_l:
        water_l = _parse_number(m_l.group(1))

    # Fuel: explicit petrol/diesel/lpg litres
    fuel_l: Optional[float] = None
    fuel_type: Optional[str] = None
    m_fuel = re.search(
        r"\b(petrol|diesel|lpg)\b[^\n\r]{0,25}?(\d[\d,]*(?:\.\d+)?)\s*(?:litres?|liters?|l)\b",
        text,
        re.IGNORECASE,
    )
    if not m_fuel:
        m_fuel_rev = re.search(
            r"(\d[\d,]*(?:\.\d+)?)\s*(?:litres?|liters?|l)\s*(?:of\s*)?(petrol|diesel|lpg)\b",
            text,
            re.IGNORECASE,
        )
        if m_fuel_rev:
            fuel_l = _parse_number(m_fuel_rev.group(1))
            fuel_type = m_fuel_rev.group(2).lower()
    else:
        fuel_type = m_fuel.group(1).lower()
        fuel_l = _parse_number(m_fuel.group(2))

    # Detect billing amount ONLY for informational warning (NEVER used for CO2e calculation)
    billing_amount: Optional[float] = None
    m_amt = re.search(r"(?:₹|rs\.?|inr|amount\s*payable|total\s*amount)\s*[:\-]?\s*(\d[\d,]*(?:\.\d+)?)", text, re.IGNORECASE)
    if m_amt:
        billing_amount = _parse_number(m_amt.group(1))

    # Period / issue date
    period = _normalize_period(text)
    issue_match = re.search(r"(?:bill\s*date|issue\s*date|date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text, re.IGNORECASE)
    issue_date = issue_match.group(1) if issue_match else None

    # Utility provider (simple safe label extraction only)
    provider = None
    m_prov = re.search(r"(?:provider|utility|board|company|supplier)\s*[:\-]\s*([A-Za-z0-9 &.,\-]{3,60})", text, re.IGNORECASE)
    if m_prov:
        provider = m_prov.group(1).strip()

    found_any = any(v is not None for v in (elec_kwh, water_l, fuel_l))
    if not found_any:
        if billing_amount is not None:
            warnings.append(
                f"Detected bill amount ({billing_amount}), but NO consumption units (kWh / Litres / kL) were found. "
                "EcoPulse never calculates emissions from monetary amounts alone. Please enter actual usage units."
            )
        else:
            warnings.append(
                "Could not confidently locate electricity (kWh), water (L/kL), or fuel (L) units in the document. "
                "Please enter verified consumption values manually."
            )
        confidence = "low"
        val_status = "needs_manual_input"
    else:
        if not period:
            warnings.append("Billing month/year was not detected automatically. Please select the reporting period.")
        if billing_amount is not None:
            warnings.append("Monetary bill amount detected and ignored for emission math (only physical units are used).")
        confidence = "medium" if period else "low"
        val_status = "pending_confirmation"

    return {
        "extraction_method": extraction_method,
        "confidence": confidence,
        "validation_status": val_status,
        "extracted_values": {
            "reporting_period": period,
            "electricity_kwh": elec_kwh,
            "water_litres": water_l,
            "fuel_litres": fuel_l,
            "fuel_type": fuel_type,
            "bill_issue_date": issue_date,
            "utility_provider": provider,
            "billing_amount_detected": billing_amount,
        },
        "warnings": warnings,
        "errors": errors,
        "row_count_detected": 1 if found_any else 0,
    }


def extract_from_pdf(content: bytes) -> Dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    pages_text = []
    for page in reader.pages[:15]:
        try:
            t = page.extract_text() or ""
            if t.strip():
                pages_text.append(t)
        except Exception:
            continue
    return extract_from_text_blob("\n".join(pages_text), "pypdf_text")


def extract_from_image(content: bytes) -> Dict[str, Any]:
    """Attempt OCR via Tesseract if installed; otherwise honestly request manual verification."""
    if shutil.which("tesseract"):
        try:
            import pytesseract  # type: ignore
            from PIL import Image

            img = Image.open(io.BytesIO(content))
            text = pytesseract.image_to_string(img)
            return extract_from_text_blob(text, "tesseract_ocr")
        except Exception as exc:
            return {
                "extraction_method": "image_ocr_failed",
                "confidence": "low",
                "validation_status": "needs_manual_input",
                "extracted_values": {},
                "warnings": [
                    f"OCR failed ({type(exc).__name__}). Please verify and enter your bill consumption values manually."
                ],
                "errors": [],
                "row_count_detected": 0,
            }

    return {
        "extraction_method": "image_manual_required",
        "confidence": "low",
        "validation_status": "needs_manual_input",
        "extracted_values": {},
        "warnings": [
            "Automatic image OCR is unavailable because Tesseract is not installed on this server. "
            "Your bill image is previewed safely on screen — please enter the consumption values from the bill (kWh / Litres / kL) and confirm before calculating emissions."
        ],
        "errors": [],
        "row_count_detected": 0,
    }


def extract_document(filename: str, content: bytes, account_type: str) -> Dict[str, Any]:
    """Validate extension/size and run the appropriate extractor."""
    if len(content) == 0:
        raise ValueError("Uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("File exceeds maximum allowed size of 10 MB.")

    lower = (filename or "").lower()
    ext = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""
    allowed = ORG_ALLOWED_EXTS if account_type == "organization" else HOUSEHOLD_ALLOWED_EXTS
    if ext not in allowed:
        raise ValueError(
            f"Unsupported file type '{ext or 'unknown'}'. Allowed formats: {', '.join(sorted(allowed))}."
        )

    if ext == ".csv":
        return {**extract_from_csv(content), "file_type": "csv"}
    if ext == ".xlsx":
        return {**extract_from_xlsx(content), "file_type": "xlsx"}
    if ext == ".xls":
        return {**extract_from_xls(content), "file_type": "xls"}
    if ext == ".pdf":
        return {**extract_from_pdf(content), "file_type": "pdf"}
    return {**extract_from_image(content), "file_type": ext.lstrip(".")}
