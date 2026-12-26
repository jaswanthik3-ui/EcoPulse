"""Excel (.xlsx) and dual-mode ReportLab PDF report generation for Organizations & Households."""

from datetime import datetime, timezone
import io
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from motor.motor_asyncio import AsyncIOMotorDatabase
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.database import RECOMMENDATIONS_COLLECTION_NAME
from app.schemas.auth import UserResponse
from app.services.dual_mode_service import (
    get_emissions_overview,
    get_household_profile,
    get_organization_for_user,
    list_documents,
)

EMERALD_DARK = colors.HexColor("#0c512f")
EMERALD_MID = colors.HexColor("#168d48")
EMERALD_LIGHT = colors.HexColor("#effbf3")
SLATE_TEXT = colors.HexColor("#1e293b")
MUTED_TEXT = colors.HexColor("#64748b")
BORDER_COLOR = colors.HexColor("#d1e7d8")

_UNICODE_MAP = str.maketrans({
    "\u2082": "2",
    "\u2013": "-",
    "\u2014": "-",
    "\u2011": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2022": "-",
    "\u20b9": "INR ",
    "\u00a0": " ",
})


def _safe(value: Any) -> str:
    text = str(value if value is not None else "-").translate(_UNICODE_MAP)
    return escape(text)


def _fmt_num(val: Optional[float], unit: str = "") -> str:
    if val is None:
        return "Unavailable"
    s = f"{float(val):,.3f}".rstrip("0").rstrip(".")
    return f"{s} {unit}".strip() if unit else s


async def build_dual_mode_excel(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
) -> bytes:
    """Export confirmed emission calculations & history as a formatted .xlsx workbook."""
    org = await get_organization_for_user(database, user) if account_type == "organization" else None
    hh = await get_household_profile(database, user.id) if account_type == "household" else None
    overview = await get_emissions_overview(
        database=database,
        user=user,
        account_type=account_type,
        organization_id=org["id"] if org else None,
        group_by="monthly",
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Emission History"

    header_fill = PatternFill(start_color="0C512F", end_color="0C512F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    title = (
        f"EcoPulse Organization Report - {org['name']}" if org
        else "EcoPulse Household Sustainability Report"
    )
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14, color="0C512F")
    ws.append([f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"])
    if org:
        ws.append([f"Type: {org.get('organization_type')} | Location: {org.get('location')} | Occupants: {org.get('occupants_count')} {org.get('occupant_label')}"])
    elif hh:
        ws.append([f"Location: {hh.get('location')} | Members: {hh.get('members_count')} | House Type: {hh.get('house_type') or 'N/A'}"])
    ws.append([])

    headers = [
        "Reporting Period",
        "Electricity (kWh)",
        "Water (Litres)",
        "Fuel (Litres)",
        "Fuel Type",
        "Electricity CO2e (kg)",
        "Water CO2e (kg)",
        "Fuel CO2e (kg)",
        "Total CO2e (kg)",
        "Factor Version",
        "Status / Benchmark",
        "Threshold (kg CO2e)",
    ]
    ws.append(headers)
    h_row = ws.max_row
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=h_row, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for c in overview.get("history", []):
        status_val = c.get("threshold_status") if account_type == "organization" else c.get("benchmark_status")
        ws.append([
            c.get("reporting_period"),
            c.get("electricity_kwh") if c.get("electricity_kwh") is not None else "Unavailable",
            c.get("water_litres") if c.get("water_litres") is not None else "Unavailable",
            c.get("fuel_litres") if c.get("fuel_litres") is not None else "Unavailable",
            c.get("fuel_type") or "Unavailable",
            c.get("electricity_emissions_kg") if c.get("electricity_emissions_kg") is not None else "Unavailable",
            c.get("water_emissions_kg") if c.get("water_emissions_kg") is not None else "Unavailable",
            c.get("fuel_emissions_kg") if c.get("fuel_emissions_kg") is not None else "Unavailable",
            c.get("total_emissions_kg"),
            c.get("factor_version"),
            status_val or "Not Configured",
            c.get("threshold_kg_co2e") if c.get("threshold_kg_co2e") is not None else "Not Configured",
        ])

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(36, max(14, max_len + 2))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def build_dual_mode_pdf(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    account_type: str,
    title: Optional[str] = None,
) -> bytes:
    """Build a tailored ReportLab PDF report for Organization or Household mode."""
    org = await get_organization_for_user(database, user) if account_type == "organization" else None
    hh = await get_household_profile(database, user.id) if account_type == "household" else None
    overview = await get_emissions_overview(
        database=database,
        user=user,
        account_type=account_type,
        organization_id=org["id"] if org else None,
        group_by="monthly",
    )
    docs = await list_documents(
        database=database,
        user=user,
        account_type=account_type,
        organization_id=org["id"] if org else None,
        limit=12,
    )
    latest_rec = await database[RECOMMENDATIONS_COLLECTION_NAME].find_one(
        {"user_id": user.id},
        sort=[("created_at", -1)],
    )

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=title or f"EcoPulse {account_type.title()} Carbon Report",
    )

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("EcoH1", parent=styles["Heading1"], textColor=EMERALD_DARK, fontSize=18, spaceAfter=6)
    h2 = ParagraphStyle("EcoH2", parent=styles["Heading2"], textColor=EMERALD_MID, fontSize=12.5, spaceBefore=10, spaceAfter=5)
    body = ParagraphStyle("EcoBody", parent=styles["Normal"], textColor=SLATE_TEXT, fontSize=9.5, leading=13)
    muted = ParagraphStyle("EcoMuted", parent=styles["Normal"], textColor=MUTED_TEXT, fontSize=8.5, leading=11)

    story: List[Any] = []
    report_title = title or (
        f"EcoPulse Organization Carbon Report - {org['name']}" if org
        else "EcoPulse Household Carbon Footprint Report"
    )
    story.append(Paragraph(_safe(report_title), h1))
    story.append(Paragraph(
        _safe(f"Account Type: {account_type.title()} | Prepared for: {user.name} | Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"),
        muted,
    ))
    story.append(Spacer(1, 8))

    # Profile summary table
    story.append(Paragraph("Profile Summary", h2))
    profile_rows: List[List[str]] = []
    if org:
        profile_rows = [
            ["Organization Name", _safe(org.get("name"))],
            ["Organization Type", _safe(org.get("organization_type"))],
            ["Location", _safe(org.get("location"))],
            ["Occupants", _safe(f"{org.get('occupants_count')} {org.get('occupant_label')}")],
            ["Building Area", _safe(_fmt_num(org.get("building_area_sqm"), "sq.m") if org.get("building_area_sqm") else "Not specified")],
            ["Configured Threshold", _safe(_fmt_num(org.get("monthly_threshold_kg_co2e"), "kg CO2e/month") if org.get("monthly_threshold_kg_co2e") else "Threshold Not Configured")],
        ]
    elif hh:
        profile_rows = [
            ["Household Location", _safe(hh.get("location"))],
            ["Household Members", _safe(hh.get("members_count"))],
            ["House Type", _safe(hh.get("house_type") or "Not specified")],
            ["Reporting Period", _safe(hh.get("reporting_period") or "Per uploaded bill")],
        ]
    else:
        profile_rows = [["Profile Status", "Profile not yet completed."]]

    p_table = Table(profile_rows, colWidths=[55 * mm, 120 * mm])
    p_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), EMERALD_LIGHT),
        ("TEXTCOLOR", (0, 0), (0, -1), EMERALD_DARK),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(p_table)

    # Latest confirmed calculation
    latest = overview.get("latest")
    story.append(Paragraph("Latest Confirmed Carbon Calculation", h2))
    if not latest:
        story.append(Paragraph("No confirmed emission calculations recorded yet. Upload a report/bill and confirm extracted values to populate this section.", body))
    else:
        status_label = (
            latest.get("threshold_status") or "NOT_CONFIGURED"
            if account_type == "organization"
            else latest.get("benchmark_status") or "Insufficient Benchmark Data"
        )
        summary_rows = [
            ["Reporting Period", _safe(latest.get("reporting_period"))],
            ["Total Emissions", _safe(_fmt_num(latest.get("total_emissions_kg"), "kg CO2e"))],
            ["Electricity", _safe(f"{_fmt_num(latest.get('electricity_kwh'), 'kWh')}  ->  {_fmt_num(latest.get('electricity_emissions_kg'), 'kg CO2e')}")],
            ["Water", _safe(f"{_fmt_num(latest.get('water_litres'), 'Litres')}  ->  {_fmt_num(latest.get('water_emissions_kg'), 'kg CO2e')}")],
            ["Fuel", _safe(f"{_fmt_num(latest.get('fuel_litres'), 'Litres')} ({latest.get('fuel_type') or 'N/A'})  ->  {_fmt_num(latest.get('fuel_emissions_kg'), 'kg CO2e')}")],
            ["Emission Factor Version", _safe(latest.get("factor_version"))],
            ["Classification Status", _safe(status_label)],
        ]
        if latest.get("unavailable_categories"):
            summary_rows.append(["Unavailable Categories", _safe(", ".join(latest["unavailable_categories"]))])
        s_table = Table(summary_rows, colWidths=[55 * mm, 120 * mm])
        s_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), EMERALD_LIGHT),
            ("TEXTCOLOR", (0, 0), (0, -1), EMERALD_DARK),
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(s_table)

    # Historical comparison
    comp = overview.get("comparison") or {}
    story.append(Paragraph("Historical Comparison", h2))
    story.append(Paragraph(_safe(comp.get("message", "Not enough historical data for comparison.")), body))

    # Monthly trend table
    series = overview.get("series") or []
    if series:
        story.append(Paragraph("Monthly Emissions History", h2))
        h_rows = [["Period", "Total CO2e (kg)", "Elec (kWh)", "Water (L)", "Fuel (L)", "Status"]]
        for row in series[-12:]:
            st = row.get("threshold_status") if account_type == "organization" else row.get("benchmark_status")
            h_rows.append([
                _safe(row.get("period")),
                _safe(_fmt_num(row.get("total_emissions_kg"))),
                _safe(_fmt_num(row.get("electricity_kwh"))),
                _safe(_fmt_num(row.get("water_litres"))),
                _safe(_fmt_num(row.get("fuel_litres"))),
                _safe(st or "-"),
            ])
        ht = Table(h_rows, colWidths=[26 * mm, 30 * mm, 26 * mm, 26 * mm, 24 * mm, 43 * mm])
        ht.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), EMERALD_DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.2),
            ("GRID", (0, 0), (-1, -1), 0.4, BORDER_COLOR),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(ht)

    # Uploaded documents audit log
    if docs:
        story.append(Paragraph("Uploaded Document Details", h2))
        d_rows = [["Filename", "Period", "Method", "Status"]]
        for d in docs[:8]:
            d_rows.append([
                _safe(d.get("filename")),
                _safe(d.get("reporting_period") or "-"),
                _safe(d.get("extraction_method")),
                _safe(d.get("validation_status")),
            ])
        dt = Table(d_rows, colWidths=[70 * mm, 25 * mm, 45 * mm, 35 * mm])
        dt.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), EMERALD_MID),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.4, BORDER_COLOR),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(dt)

    # AI Recommendations if saved
    if latest_rec and latest_rec.get("recommendations"):
        story.append(Paragraph("AI Sustainability Recommendations", h2))
        for rec in latest_rec["recommendations"][:6]:
            story.append(Paragraph(
                f"<b>[{_safe(rec.get('priority', 'Medium'))}] {_safe(rec.get('title', 'Action'))}</b> - {_safe(rec.get('description', ''))}",
                body,
            ))
            story.append(Spacer(1, 3))
        story.append(Paragraph(
            "Note: AI recommendations are advisory estimates and never modify deterministic backend-calculated emissions.",
            muted,
        ))

    pdf.build(story)
    return buf.getvalue()


async def build_single_document_excel(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    document_id: str,
) -> tuple[str, bytes]:
    """Export an individual uploaded report's full deterministic analysis as .xlsx."""
    from app.services.dual_mode_service import get_document_detail

    detail = await get_document_detail(database, user, document_id)
    doc = detail["document"]
    calc = detail.get("calculation")
    rec_doc = detail.get("recommendations")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report Analysis"

    header_fill = PatternFill(start_color="0C512F", end_color="0C512F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append([f"EcoPulse Individual Report Analysis - {doc.get('filename')}"])
    ws["A1"].font = Font(bold=True, size=14, color="0C512F")
    ws.append(["Document ID", doc.get("id")])
    ws.append(["Account Type", str(doc.get("account_type", "")).title()])
    ws.append(["Document Role", doc.get("document_role", "primary_report")])
    ws.append(["Reporting Period", doc.get("reporting_label") or doc.get("reporting_period") or "Unspecified"])
    ws.append(["Date Range", f"{doc.get('start_date') or '-'} to {doc.get('end_date') or '-'}"])
    ws.append(["Extraction Method", doc.get("extraction_method")])
    ws.append(["Validation Status", doc.get("validation_status")])
    ws.append([])

    if calc:
        ws.append(["Category", "Consumption", "Unit", "CO2e Emissions (kg)", "Contribution (%)"])
        hdr_row = ws.max_row
        for c_i in range(1, 6):
            ws.cell(row=hdr_row, column=c_i).fill = header_fill
            ws.cell(row=hdr_row, column=c_i).font = header_font

        pct = calc.get("contribution_pct") or {}
        rows = [
            ("Electricity", calc.get("electricity_kwh"), "kWh", calc.get("electricity_emissions_kg"), pct.get("electricity")),
            ("Water", calc.get("water_litres"), "Litres", calc.get("water_emissions_kg"), pct.get("water")),
            (f"Fuel ({calc.get('fuel_type') or 'N/A'})", calc.get("fuel_litres"), "Litres", calc.get("fuel_emissions_kg"), pct.get("fuel")),
        ]
        for label, qty, unit, em, share in rows:
            ws.append([
                label,
                qty if qty is not None else "Data Not Provided",
                unit,
                em if em is not None else "Data Not Provided",
                f"{share}%" if share is not None else "Data Not Provided",
            ])
        ws.append(["Total CO2e", "", "", calc.get("total_emissions_kg"), "100%"])
        ws.append(["Factor Version", calc.get("factor_version"), "", "", ""])
        status_text = (
            calc.get("threshold_status")
            if doc.get("account_type") == "organization"
            else calc.get("benchmark_status")
        )
        ws.append(["Classification Status", status_text or "Not Configured", "", "", ""])

    if rec_doc and rec_doc.get("recommendations"):
        ws.append([])
        ws.append(["AI Sustainability Recommendations"])
        ws.append(["Priority", "Category", "Title", "Expected Benefit"])
        for r in rec_doc["recommendations"]:
            ws.append([r.get("priority"), r.get("category"), r.get("title"), r.get("expected_benefit")])

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(44, max(16, max_len + 2))

    buf = io.BytesIO()
    wb.save(buf)
    safe_base = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (doc.get("reporting_period") or "report"))
    return f"ecopulse_report_{safe_base}_{doc.get('id', '')[-6:]}.xlsx", buf.getvalue()


async def build_single_document_pdf(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    document_id: str,
) -> tuple[str, bytes]:
    """Export an individual uploaded report's full deterministic analysis as PDF."""
    from app.services.dual_mode_service import get_document_detail

    detail = await get_document_detail(database, user, document_id)
    doc = detail["document"]
    calc = detail.get("calculation")
    rec_doc = detail.get("recommendations")

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"EcoPulse Report - {doc.get('filename')}",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("IndH1", parent=styles["Heading1"], textColor=EMERALD_DARK, fontSize=17, spaceAfter=6)
    h2 = ParagraphStyle("IndH2", parent=styles["Heading2"], textColor=EMERALD_MID, fontSize=12, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("IndBody", parent=styles["Normal"], textColor=SLATE_TEXT, fontSize=9.2, leading=13)
    muted = ParagraphStyle("IndMuted", parent=styles["Normal"], textColor=MUTED_TEXT, fontSize=8.2, leading=11)

    story: List[Any] = [
        Paragraph(_safe(f"Individual Report Analysis: {doc.get('filename')}"), h1),
        Paragraph(
            _safe(
                f"Document ID: {doc.get('id')} | Role: {doc.get('document_role', 'primary_report')} | "
                f"Period: {doc.get('reporting_label') or doc.get('reporting_period') or 'Unspecified'} "
                f"({doc.get('start_date') or '-'} to {doc.get('end_date') or '-'})"
            ),
            muted,
        ),
        Spacer(1, 8),
    ]

    if not calc:
        story.append(Paragraph("This report has not been confirmed for final CO2e calculation yet.", body))
    else:
        pct = calc.get("contribution_pct") or {}
        rows = [
            ["Category", "Consumption", "Emissions (kg CO2e)", "Share (%)"],
            [
                "Electricity",
                _safe("Data Not Provided" if calc.get("electricity_kwh") is None else _fmt_num(calc["electricity_kwh"], "kWh")),
                _safe("Data Not Provided" if calc.get("electricity_emissions_kg") is None else _fmt_num(calc["electricity_emissions_kg"])),
                _safe("Data Not Provided" if pct.get("electricity") is None else f"{pct['electricity']}%"),
            ],
            [
                "Water",
                _safe("Data Not Provided" if calc.get("water_litres") is None else _fmt_num(calc["water_litres"], "Litres")),
                _safe("Data Not Provided" if calc.get("water_emissions_kg") is None else _fmt_num(calc["water_emissions_kg"])),
                _safe("Data Not Provided" if pct.get("water") is None else f"{pct['water']}%"),
            ],
            [
                _safe(f"Fuel ({calc.get('fuel_type') or 'N/A'})"),
                _safe("Data Not Provided" if calc.get("fuel_litres") is None else _fmt_num(calc["fuel_litres"], "Litres")),
                _safe("Data Not Provided" if calc.get("fuel_emissions_kg") is None else _fmt_num(calc["fuel_emissions_kg"])),
                _safe("Data Not Provided" if pct.get("fuel") is None else f"{pct['fuel']}%"),
            ],
            ["Total CO2e", "-", _safe(_fmt_num(calc.get("total_emissions_kg"))), "100%"],
        ]
        t = Table(rows, colWidths=[45 * mm, 45 * mm, 50 * mm, 35 * mm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), EMERALD_DARK),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, -1), (-1, -1), EMERALD_LIGHT),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.8),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(Paragraph("CO2e Emissions Breakdown", h2))
        story.append(t)
        story.append(Spacer(1, 6))

        status_text = (
            calc.get("threshold_status") or "NOT_CONFIGURED"
            if doc.get("account_type") == "organization"
            else calc.get("benchmark_status") or "Insufficient Benchmark Data"
        )
        story.append(Paragraph(
            _safe(f"Classification Status: {status_text} | Emission Factor Version: {calc.get('factor_version')}"),
            body,
        ))
        if calc.get("factors_used"):
            story.append(Paragraph(
                _safe("Factors Applied: " + ", ".join(f"{k}={v}" for k, v in calc["factors_used"].items())),
                muted,
            ))

    if rec_doc and rec_doc.get("recommendations"):
        story.append(Paragraph("AI Sustainability Recommendations for This Report", h2))
        for rec in rec_doc["recommendations"][:6]:
            story.append(Paragraph(
                f"<b>[{_safe(rec.get('priority', 'Medium'))}] {_safe(rec.get('title'))}</b>: {_safe(rec.get('description'))}",
                body,
            ))
            story.append(Spacer(1, 3))

    pdf.build(story)
    safe_base = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (doc.get("reporting_period") or "report"))
    return f"ecopulse_report_{safe_base}_{doc.get('id', '')[-6:]}.pdf", buf.getvalue()
