"""Production-quality PDF Sustainability Report generator using ReportLab."""

from datetime import datetime, timezone
from io import BytesIO
import re
from typing import Any, List, Optional
from xml.sax.saxutils import escape

from motor.motor_asyncio import AsyncIOMotorDatabase
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Circle, Drawing, Line, Path, Rect, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm, mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.analytics import AnalyticsResponse
from app.schemas.auth import UserResponse
from app.schemas.goals import GoalResponse, GoalsListResponse
from app.schemas.recommendations import RecommendationSetResponse
from app.schemas.reports import ReportGenerateRequest
from app.services.analytics_service import compute_analytics
from app.services.carbon_service import (
    DIESEL_FACTOR,
    ELECTRICITY_FACTOR,
    PETROL_FACTOR,
    WATER_FACTOR,
)
from app.services.goals_service import list_goals
from app.services.recommendation_service import get_latest_recommendations

# EcoPulse color palette
ECO_DARK = colors.HexColor("#14532d")
ECO_PRIMARY = colors.HexColor("#15803d")
ECO_ACCENT = colors.HexColor("#16a34a")
ECO_EMERALD = colors.HexColor("#059669")
ECO_LIGHT = colors.HexColor("#dcfce7")
ECO_PALE = colors.HexColor("#f0fdf4")
SLATE_900 = colors.HexColor("#0f172a")
SLATE_700 = colors.HexColor("#334155")
SLATE_500 = colors.HexColor("#64748b")
SLATE_200 = colors.HexColor("#e2e8f0")
SLATE_50 = colors.HexColor("#f8fafc")
AMBER_600 = colors.HexColor("#d97706")
AMBER_100 = colors.HexColor("#fef3c7")
BLUE_600 = colors.HexColor("#2563eb")
PURPLE_600 = colors.HexColor("#7c3aed")
RED_600 = colors.HexColor("#dc2626")
RED_100 = colors.HexColor("#fee2e2")

PAGE_W, PAGE_H = A4
MARGIN = 1.8 * cm
CONTENT_W = PAGE_W - 2 * MARGIN

_GOAL_CATEGORY_LABELS = {
    "electricity_reduction": "Electricity Reduction",
    "water_conservation": "Water Conservation",
    "fuel_reduction": "Fuel Reduction",
    "waste_reduction": "Waste Reduction",
    "carbon_reduction": "Carbon Reduction",
    "lifestyle_improvement": "Lifestyle Improvement",
}


_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "\u2082": "2",   # subscript 2 (CO₂e -> CO2e)
        "\u2010": "-",   # hyphen
        "\u2011": "-",   # non-breaking hyphen
        "\u2012": "-",   # figure dash
        "\u2013": "-",   # en dash
        "\u2014": "-",   # em dash
        "\u2212": "-",   # minus sign
        "\u2248": "~",   # approximately equal
        "\u2018": "'",   # left single quote
        "\u2019": "'",   # right single quote
        "\u201c": '"',   # left double quote
        "\u201d": '"',   # right double quote
        "\u00a0": " ",   # non-breaking space
        "\u202f": " ",   # narrow no-break space
        "\u2009": " ",   # thin space
        "\u200b": "",    # zero-width space
    }
)


def _safe(value: Any) -> str:
    """Normalize unsupported Helvetica glyphs and XML-escape for ReportLab."""
    raw = str(value if value is not None else "").translate(_UNICODE_REPLACEMENTS)
    return escape(raw)


def _co2e_html() -> str:
    return "kg CO<sub>2</sub>e"


def _fmt_num(value: Optional[float], decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{float(value):,.{decimals}f}"


def _short_date(iso_date: str) -> str:
    parts = str(iso_date).split("-")
    if len(parts) == 3:
        return f"{parts[1]}/{parts[2]}"
    return str(iso_date)


def sanitize_filename(raw_title: str, start_date: str, end_date: str) -> str:
    """Return a safe downloadable PDF filename."""
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_title.strip()).strip("_").lower()
    slug = slug[:40] or "sustainability_report"
    return f"ecopulse_{slug}_{start_date}_to_{end_date}.pdf"


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding EcoPulse header, footer, and Page X of Y on inner pages."""

    def __init__(self, *args, **kwargs):
        self._report_title = kwargs.pop("report_title", "Sustainability Report")
        self._period_label = kwargs.pop("period_label", "")
        self._user_name = kwargs.pop("user_name", "")
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int) -> None:
        page_num = self._pageNumber
        if page_num == 1:
            # Cover page has its own full-bleed design
            self.setFillColor(SLATE_500)
            self.setFont("Helvetica", 8)
            self.drawCentredString(
                PAGE_W / 2,
                1.0 * cm,
                "EcoPulse  |  AI-Powered Sustainability Action Planner",
            )
            return

        # Top header bar
        self.saveState()
        self.setStrokeColor(ECO_PRIMARY)
        self.setLineWidth(1.2)
        self.line(MARGIN, PAGE_H - 1.35 * cm, PAGE_W - MARGIN, PAGE_H - 1.35 * cm)

        self.setFillColor(ECO_DARK)
        self.setFont("Helvetica-Bold", 8.5)
        self.drawString(MARGIN, PAGE_H - 1.15 * cm, "ECOPULSE")

        self.setFillColor(SLATE_500)
        self.setFont("Helvetica", 8)
        header_right = f"{self._report_title[:42]}  |  {self._period_label}"
        self.drawRightString(PAGE_W - MARGIN, PAGE_H - 1.15 * cm, header_right)

        # Bottom footer bar
        self.setStrokeColor(SLATE_200)
        self.setLineWidth(0.6)
        self.line(MARGIN, 1.35 * cm, PAGE_W - MARGIN, 1.35 * cm)

        self.setFillColor(SLATE_500)
        self.setFont("Helvetica", 7.8)
        self.drawString(
            MARGIN,
            0.9 * cm,
            f"Prepared for {self._user_name[:45]}  |  Deterministic Python Carbon Accounting",
        )
        self.drawRightString(
            PAGE_W - MARGIN,
            0.9 * cm,
            f"Page {page_num} of {total_pages}",
        )
        self.restoreState()


def _build_styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "cover_kicker": ParagraphStyle(
            "cover_kicker",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            textColor=ECO_LIGHT,
            leading=14,
            spaceAfter=8,
        ),
        "cover_title": ParagraphStyle(
            "cover_title",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=28,
            textColor=colors.white,
            leading=34,
            spaceAfter=10,
        ),
        "cover_sub": ParagraphStyle(
            "cover_sub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=11.5,
            textColor=colors.HexColor("#ecfdf5"),
            leading=17,
        ),
        "h1": ParagraphStyle(
            "h1",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=18,
            textColor=ECO_DARK,
            leading=22,
            spaceAfter=4,
        ),
        "h1_sub": ParagraphStyle(
            "h1_sub",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            textColor=SLATE_500,
            leading=13,
            spaceAfter=12,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12.5,
            textColor=ECO_PRIMARY,
            leading=16,
            spaceBefore=12,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "body",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            textColor=SLATE_700,
            leading=14,
            spaceAfter=6,
        ),
        "small": ParagraphStyle(
            "small",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8,
            textColor=SLATE_500,
            leading=11,
        ),
        "kpi_label": ParagraphStyle(
            "kpi_label",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=SLATE_500,
            leading=11,
        ),
        "kpi_val": ParagraphStyle(
            "kpi_val",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=17,
            textColor=ECO_DARK,
            leading=21,
            spaceBefore=3,
        ),
        "kpi_note": ParagraphStyle(
            "kpi_note",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            textColor=SLATE_500,
            leading=10,
            spaceBefore=2,
        ),
        "th": ParagraphStyle(
            "th",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            textColor=colors.white,
            leading=11,
        ),
        "td": ParagraphStyle(
            "td",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.3,
            textColor=SLATE_700,
            leading=11,
        ),
        "td_right": ParagraphStyle(
            "td_right",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.3,
            textColor=SLATE_700,
            leading=11,
            alignment=TA_RIGHT,
        ),
        "td_bold": ParagraphStyle(
            "td_bold",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            textColor=SLATE_900,
            leading=11,
        ),
        "badge_high": ParagraphStyle(
            "badge_high",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            textColor=RED_600,
            alignment=TA_CENTER,
        ),
        "badge_med": ParagraphStyle(
            "badge_med",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            textColor=AMBER_600,
            alignment=TA_CENTER,
        ),
        "badge_low": ParagraphStyle(
            "badge_low",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            textColor=ECO_PRIMARY,
            alignment=TA_CENTER,
        ),
        "bullet": ParagraphStyle(
            "bullet",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9,
            textColor=SLATE_700,
            leading=13,
            leftIndent=12,
            firstLineIndent=-8,
            spaceAfter=4,
        ),
    }


def _section_heading(title: str, subtitle: str, styles: dict) -> List[Any]:
    bar = Table([[""]], colWidths=[2.2 * cm], rowHeights=[3], hAlign="LEFT")
    bar.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [
        Paragraph(_safe(title), styles["h1"]),
        bar,
        Spacer(1, 5),
        Paragraph(_safe(subtitle), styles["h1_sub"]),
    ]


def _make_cover_banner(title: str, description: str, styles: dict) -> Table:
    """Build the green EcoPulse hero cover banner with a vector leaf emblem."""
    logo = Drawing(44, 44)
    logo.add(Circle(22, 22, 21, fillColor=colors.HexColor("#22c55e"), strokeColor=None))
    leaf_path = Path(
        fillColor=colors.white,
        strokeColor=None,
    )
    leaf_path.moveTo(14, 15)
    leaf_path.curveTo(14, 29, 25, 34, 33, 33)
    leaf_path.curveTo(32, 22, 26, 14, 14, 15)
    leaf_path.closePath()
    logo.add(leaf_path)
    logo.add(Line(15, 14, 26, 26, strokeColor=ECO_PRIMARY, strokeWidth=1.4))

    brand_cell = Table(
        [
            [
                logo,
                Paragraph(
                    "<font color='#dcfce7' size='10'><b>ECOPULSE</b></font><br/>"
                    "<font color='#bbf7d0' size='8'>AI-Powered Sustainability Action Planner</font>",
                    styles["body"],
                ),
            ]
        ],
        colWidths=[54, CONTENT_W - 110],
    )
    brand_cell.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    inner_rows = [
        [brand_cell],
        [Spacer(1, 30)],
        [Paragraph("PERSONAL SUSTAINABILITY REPORT", styles["cover_kicker"])],
        [Paragraph(_safe(title), styles["cover_title"])],
    ]
    if description:
        inner_rows.append([Spacer(1, 6)])
        inner_rows.append([Paragraph(_safe(description), styles["cover_sub"])])
    inner_rows.append([Spacer(1, 20)])

    hero = Table(inner_rows, colWidths=[CONTENT_W])
    hero.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_DARK),
                ("LEFTPADDING", (0, 0), (-1, -1), 28),
                ("RIGHTPADDING", (0, 0), (-1, -1), 28),
                ("TOPPADDING", (0, 0), (0, 0), 28),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 26),
                ("ROUNDEDCORNERS", [12, 12, 12, 12]),
            ]
        )
    )
    return hero


def _make_emissions_pie_chart(analytics: AnalyticsResponse) -> Optional[Drawing]:
    non_zero = [s for s in analytics.source_breakdown if s.emissions > 0]
    if not non_zero:
        return None

    drawing = Drawing(CONTENT_W, 185)
    drawing.add(
        Rect(
            0,
            0,
            CONTENT_W,
            185,
            rx=6,
            ry=6,
            fillColor=SLATE_50,
            strokeColor=SLATE_200,
            strokeWidth=0.6,
        )
    )
    drawing.add(
        String(
            18,
            165,
            "Carbon Emissions Share by Source (kg CO2e)",
            fontName="Helvetica-Bold",
            fontSize=10,
            fillColor=ECO_DARK,
        )
    )

    pie = Pie()
    pie.x = 65
    pie.y = 22
    pie.width = 128
    pie.height = 128
    pie.data = [item.emissions for item in non_zero]
    pie.labels = None
    pie.slices.strokeWidth = 1.5
    pie.slices.strokeColor = colors.white
    pie.sideLabels = False

    color_map = {
        "electricity": AMBER_600,
        "water": BLUE_600,
        "fuel": PURPLE_600,
    }
    for idx, item in enumerate(non_zero):
        pie.slices[idx].fillColor = color_map.get(item.source, ECO_ACCENT)

    drawing.add(pie)
    # Subtle donut inner circle matching card background
    drawing.add(Circle(pie.x + 64, pie.y + 64, 34, fillColor=SLATE_50, strokeColor=None))
    drawing.add(
        String(
            pie.x + 64,
            pie.y + 67,
            f"{analytics.kpis.total_carbon_footprint:.1f}",
            fontName="Helvetica-Bold",
            fontSize=12,
            fillColor=ECO_DARK,
            textAnchor="middle",
        )
    )
    drawing.add(
        String(
            pie.x + 64,
            pie.y + 54,
            "kg CO2e",
            fontName="Helvetica",
            fontSize=7.5,
            fillColor=SLATE_500,
            textAnchor="middle",
        )
    )

    # Clean legend on the right side
    legend_x = 245
    legend_y = 115
    for idx, item in enumerate(analytics.source_breakdown):
        y = legend_y - idx * 32
        swatch_color = color_map.get(item.source, ECO_ACCENT)
        drawing.add(
            Rect(
                legend_x,
                y,
                12,
                12,
                rx=2,
                ry=2,
                fillColor=swatch_color,
                strokeColor=None,
            )
        )
        drawing.add(
            String(
                legend_x + 20,
                y + 3,
                f"{item.label}:  {item.emissions:.3f} kg CO2e  ({item.percentage}%)",
                fontName="Helvetica-Bold",
                fontSize=9,
                fillColor=SLATE_700,
            )
        )

    return drawing


def _make_daily_emissions_chart(analytics: AnalyticsResponse) -> Optional[Drawing]:
    points = analytics.daily_trend
    if not points:
        return None

    drawing = Drawing(CONTENT_W, 145)
    drawing.add(
        Rect(
            0,
            0,
            CONTENT_W,
            145,
            rx=6,
            ry=6,
            fillColor=SLATE_50,
            strokeColor=SLATE_200,
            strokeWidth=0.6,
        )
    )
    drawing.add(
        String(
            18,
            127,
            "Daily Carbon Footprint Trend (kg CO2e)",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            fillColor=ECO_DARK,
        )
    )

    if len(points) == 1:
        bc = VerticalBarChart()
        bc.x = 58
        bc.y = 24
        bc.width = CONTENT_W - 88
        bc.height = 90
        bc.data = [[points[0].total_emissions]]
        bc.categoryAxis.categoryNames = [_short_date(points[0].date)]
        bc.categoryAxis.labels.fontSize = 7.5
        bc.valueAxis.valueMin = 0
        bc.valueAxis.labels.fontSize = 7.5
        bc.bars[0].fillColor = ECO_PRIMARY
        bc.bars[0].strokeColor = None
        bc.barWidth = 38
        drawing.add(bc)
        return drawing

    # Limit x-axis labels if many days
    step = max(1, len(points) // 8)
    lp = LinePlot()
    lp.x = 52
    lp.y = 24
    lp.width = CONTENT_W - 76
    lp.height = 90
    lp.data = [[(i, pt.total_emissions) for i, pt in enumerate(points)]]
    lp.lines[0].strokeColor = ECO_PRIMARY
    lp.lines[0].strokeWidth = 2.0
    lp.lines[0].symbol = makeMarker("Circle")
    lp.lines[0].symbol.fillColor = ECO_PRIMARY
    lp.lines[0].symbol.size = 4
    lp.xValueAxis.valueMin = 0
    lp.xValueAxis.valueMax = len(points) - 1
    lp.xValueAxis.valueSteps = list(range(0, len(points), step))
    lp.xValueAxis.labelTextFormat = lambda val: (
        _short_date(points[int(round(val))].date)
        if 0 <= int(round(val)) < len(points)
        else ""
    )
    lp.xValueAxis.labels.fontSize = 7.2
    lp.xValueAxis.labels.fillColor = SLATE_500
    lp.yValueAxis.valueMin = 0
    lp.yValueAxis.labels.fontSize = 7.2
    lp.yValueAxis.labels.fillColor = SLATE_500
    lp.yValueAxis.visibleGrid = 1
    lp.yValueAxis.gridStrokeColor = SLATE_200
    lp.yValueAxis.gridStrokeWidth = 0.5
    drawing.add(lp)
    return drawing


def _make_resource_bar_chart(
    analytics: AnalyticsResponse,
    field: str,
    title: str,
    unit: str,
    bar_color,
) -> Optional[Drawing]:
    points = analytics.daily_trend[-20:]
    if not points:
        return None

    drawing = Drawing(CONTENT_W, 108)
    drawing.add(
        Rect(
            0,
            0,
            CONTENT_W,
            108,
            rx=6,
            ry=6,
            fillColor=SLATE_50,
            strokeColor=SLATE_200,
            strokeWidth=0.6,
        )
    )
    drawing.add(
        String(
            14,
            92,
            f"{title} ({unit})",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            fillColor=ECO_DARK,
        )
    )

    bc = VerticalBarChart()
    bc.x = 48
    bc.y = 20
    bc.width = CONTENT_W - 68
    bc.height = 62
    bc.data = [[float(getattr(pt, field, 0.0)) for pt in points]]
    bc.bars[0].fillColor = bar_color
    bc.bars[0].strokeColor = None
    step = max(1, len(points) // 10)
    bc.categoryAxis.categoryNames = [
        _short_date(pt.date) if idx % step == 0 else ""
        for idx, pt in enumerate(points)
    ]
    bc.categoryAxis.labels.fontSize = 6.8
    bc.categoryAxis.labels.fillColor = SLATE_500
    bc.valueAxis.valueMin = 0
    bc.valueAxis.labels.fontSize = 6.8
    bc.valueAxis.labels.fillColor = SLATE_500
    bc.valueAxis.visibleGrid = 1
    bc.valueAxis.gridStrokeColor = SLATE_200
    bc.valueAxis.gridStrokeWidth = 0.4
    drawing.add(bc)
    return drawing


def _build_kpi_card(label: str, value: str, note: str, styles: dict, accent=ECO_PRIMARY) -> Table:
    tbl = Table(
        [
            [Paragraph(_safe(label.upper()), styles["kpi_label"])],
            [Paragraph(value, styles["kpi_val"])],
            [Paragraph(_safe(note), styles["kpi_note"])],
        ],
        colWidths=[(CONTENT_W - 14) / 2],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.7, SLATE_200),
                ("LINEABOVE", (0, 0), (-1, 0), 3, accent),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("TOPPADDING", (0, 1), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 1),
            ]
        )
    )
    return tbl


def _build_priority_badge(priority: str, styles: dict) -> Paragraph:
    p = str(priority or "Medium").capitalize()
    if p == "High":
        return Paragraph("HIGH", styles["badge_high"])
    if p == "Low":
        return Paragraph("LOW", styles["badge_low"])
    return Paragraph("MEDIUM", styles["badge_med"])


def _build_cover_page(
    story: list,
    request: ReportGenerateRequest,
    user: UserResponse,
    analytics: AnalyticsResponse,
    generated_at: datetime,
    styles: dict,
) -> None:
    story.append(Spacer(1, 1.4 * cm))
    story.append(_make_cover_banner(request.title, request.description, styles))
    story.append(Spacer(1, 1.6 * cm))

    meta_rows = [
        [
            Paragraph("PREPARED FOR", styles["kpi_label"]),
            Paragraph(
                f"<b>{_safe(user.name)}</b><br/><font color='#64748b' size='8.5'>{_safe(user.email)}</font>",
                styles["body"],
            ),
        ],
        [
            Paragraph("REPORTING PERIOD", styles["kpi_label"]),
            Paragraph(
                f"<b>{_safe(analytics.start_date)} to {_safe(analytics.end_date)}</b> "
                f"({analytics.period_days} days)",
                styles["body"],
            ),
        ],
        [
            Paragraph("GENERATED ON", styles["kpi_label"]),
            Paragraph(
                f"<b>{generated_at.strftime('%B %d, %Y at %H:%M UTC')}</b>",
                styles["body"],
            ),
        ],
        [
            Paragraph("RECORDS ANALYZED", styles["kpi_label"]),
            Paragraph(
                f"<b>{analytics.kpis.record_count}</b> usage "
                f"{'record' if analytics.kpis.record_count == 1 else 'records'} "
                f"across <b>{analytics.kpis.active_days}</b> active "
                f"{'day' if analytics.kpis.active_days == 1 else 'days'}",
                styles["body"],
            ),
        ],
        [
            Paragraph("SECTIONS INCLUDED", styles["kpi_label"]),
            Paragraph(
                "Executive Summary · Carbon Analysis · Resource Consumption · Insights · "
                + ("AI Recommendations · " if request.include_recommendations else "")
                + ("Sustainability Goals · " if request.include_goals else "")
                + "Action Plan",
                styles["body"],
            ),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[4.8 * cm, CONTENT_W - 4.8 * cm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_PALE),
                ("BOX", (0, 0), (-1, -1), 0.8, ECO_LIGHT),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, ECO_LIGHT),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 2.2 * cm))

    disclaimer = Table(
        [
            [
                Paragraph(
                    "<b>Methodology Note:</b> All carbon footprint figures in this report are "
                    "calculated deterministically in Python from your actual MongoDB usage records "
                    "using provisional emission factors. AI-generated recommendations (when included) "
                    "are advisory estimates and never modify calculated emissions.",
                    styles["small"],
                )
            ]
        ],
        colWidths=[CONTENT_W],
    )
    disclaimer.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.6, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(disclaimer)


def _build_executive_summary(
    story: list,
    analytics: AnalyticsResponse,
    styles: dict,
) -> None:
    kpis = analytics.kpis
    story.extend(
        _section_heading(
            "Executive Summary",
            f"Key sustainability metrics for {analytics.start_date} to {analytics.end_date}.",
            styles,
        )
    )

    reduction_display = (
        f"{kpis.carbon_reduction_percentage:+.1f}%"
        if kpis.carbon_reduction_percentage is not None
        else "N/A"
    )
    reduction_note = (
        f"vs prior period ({_fmt_num(analytics.insights.period_comparison.previous_total_emissions, 2)} kg CO2e)"
        if kpis.carbon_reduction_percentage is not None
        else "No prior-period records to compare"
    )
    reduction_accent = (
        ECO_EMERALD
        if (kpis.carbon_reduction_percentage is not None and kpis.carbon_reduction_percentage >= 0)
        else (RED_600 if kpis.carbon_reduction_percentage is not None else SLATE_500)
    )

    kpi_card_w = (CONTENT_W - 10) / 2
    cards = [
        [
            _build_kpi_card(
                "Total Carbon Footprint",
                f"{_fmt_num(kpis.total_carbon_footprint, 3)} <font size='9' color='#64748b'>{_co2e_html()}</font>",
                f"{kpis.record_count} recorded {'entry' if kpis.record_count == 1 else 'entries'}",
                styles,
                ECO_DARK,
            ),
            "",
            _build_kpi_card(
                "Average Daily Emissions",
                f"{_fmt_num(kpis.average_daily_emissions, 3)} <font size='9' color='#64748b'>{_co2e_html()}/day</font>",
                f"Across {kpis.active_days} active {'day' if kpis.active_days == 1 else 'days'}",
                styles,
                ECO_ACCENT,
            ),
        ],
        [
            _build_kpi_card(
                "Total Electricity Consumption",
                f"{_fmt_num(kpis.total_electricity, 2)} <font size='9' color='#64748b'>kWh</font>",
                "Grid electricity tracked in period",
                styles,
                AMBER_600,
            ),
            "",
            _build_kpi_card(
                "Total Water Consumption",
                f"{_fmt_num(kpis.total_water, 2)} <font size='9' color='#64748b'>Litres</font>",
                "Water consumption tracked in period",
                styles,
                BLUE_600,
            ),
        ],
        [
            _build_kpi_card(
                "Total Fuel Consumption",
                f"{_fmt_num(kpis.total_fuel, 2)} <font size='9' color='#64748b'>Litres</font>",
                "Petrol & diesel fuel tracked in period",
                styles,
                PURPLE_600,
            ),
            "",
            _build_kpi_card(
                "Carbon Reduction Percentage",
                reduction_display,
                reduction_note,
                styles,
                reduction_accent,
            ),
        ],
    ]
    grid = Table(cards, colWidths=[kpi_card_w, 10, kpi_card_w])
    grid.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(grid)
    story.append(Spacer(1, 0.5 * cm))

    story.append(Paragraph("Sustainability Overview", styles["h2"]))
    if kpis.record_count == 0:
        overview_text = (
            f"No usage records were recorded between {_safe(analytics.start_date)} and "
            f"{_safe(analytics.end_date)}. Start logging daily electricity, water, and fuel "
            "consumption in EcoPulse to unlock carbon trend charts, period comparisons, "
            "and personalized recommendations."
        )
    else:
        top_src = analytics.insights.highest_emission_source
        top_share = analytics.insights.highest_emission_share
        overview_text = (
            f"During the reporting period ({_safe(analytics.start_date)} to "
            f"{_safe(analytics.end_date)}), you logged <b>{kpis.record_count}</b> usage "
            f"{'record' if kpis.record_count == 1 else 'records'} across <b>{kpis.active_days}</b> "
            f"active {'day' if kpis.active_days == 1 else 'days'}, resulting in a total estimated "
            f"footprint of <b>{_fmt_num(kpis.total_carbon_footprint, 3)} {_co2e_html()}</b> "
            f"(averaging <b>{_fmt_num(kpis.average_daily_emissions, 3)} {_co2e_html()}/day</b>)."
        )
        if top_src:
            overview_text += (
                f" <b>{_safe(top_src.capitalize())}</b> was your largest emission source, "
                f"contributing <b>{top_share}%</b> of total emissions."
            )
        if kpis.carbon_reduction_percentage is not None:
            direction_word = (
                "reduction" if kpis.carbon_reduction_percentage >= 0 else "increase"
            )
            overview_text += (
                f" Compared to the previous {analytics.period_days}-day period, your total "
                f"emissions reflect a <b>{abs(kpis.carbon_reduction_percentage):.1f}% {direction_word}</b>."
            )

    box = Table([[Paragraph(overview_text, styles["body"])]], colWidths=[CONTENT_W])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_PALE),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, ECO_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    story.append(box)


def _build_carbon_analysis(
    story: list,
    analytics: AnalyticsResponse,
    include_charts: bool,
    styles: dict,
) -> None:
    story.extend(
        _section_heading(
            "Carbon Footprint Analysis",
            "Deterministic emission breakdown by resource source (kg CO2e).",
            styles,
        )
    )

    kpis = analytics.kpis
    rows = [
        [
            Paragraph("Emission Source", styles["th"]),
            Paragraph("Recorded Usage", styles["th"]),
            Paragraph(f"Emissions ({_co2e_html()})", styles["th"]),
            Paragraph("Contribution (%)", styles["th"]),
        ]
    ]
    usage_by_source = {
        "electricity": f"{_fmt_num(kpis.total_electricity, 2)} kWh",
        "water": f"{_fmt_num(kpis.total_water, 2)} Litres",
        "fuel": f"{_fmt_num(kpis.total_fuel, 2)} Litres",
    }
    for item in analytics.source_breakdown:
        rows.append(
            [
                Paragraph(_safe(item.label), styles["td_bold"]),
                Paragraph(usage_by_source.get(item.source, "—"), styles["td_right"]),
                Paragraph(_fmt_num(item.emissions, 3), styles["td_right"]),
                Paragraph(f"{item.percentage:.1f}%", styles["td_right"]),
            ]
        )
    rows.append(
        [
            Paragraph("Total Carbon Footprint", styles["td_bold"]),
            Paragraph("—", styles["td_right"]),
            Paragraph(f"<b>{_fmt_num(kpis.total_carbon_footprint, 3)}</b>", styles["td_right"]),
            Paragraph("<b>100.0%</b>" if kpis.total_carbon_footprint > 0 else "<b>0.0%</b>", styles["td_right"]),
        ]
    )

    table = Table(
        rows,
        colWidths=[5.2 * cm, 4.4 * cm, 4.2 * cm, CONTENT_W - 13.8 * cm],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, SLATE_50]),
                ("BACKGROUND", (0, -1), (-1, -1), ECO_PALE),
                ("LINEABOVE", (0, -1), (-1, -1), 1.0, ECO_PRIMARY),
                ("GRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 0.5 * cm))

    if include_charts:
        pie = _make_emissions_pie_chart(analytics)
        if pie is not None:
            story.append(pie)
            story.append(Spacer(1, 0.5 * cm))

    story.append(Paragraph("Emission Factors Applied", styles["h2"]))
    factor_rows = [
        [
            Paragraph("Resource", styles["th"]),
            Paragraph("Factor", styles["th"]),
            Paragraph("Basis / Note", styles["th"]),
        ],
        [
            Paragraph("Electricity", styles["td_bold"]),
            Paragraph(f"{ELECTRICITY_FACTOR} {_co2e_html()} / kWh", styles["td"]),
            Paragraph("Provisional grid electricity factor", styles["td"]),
        ],
        [
            Paragraph("Petrol", styles["td_bold"]),
            Paragraph(f"{PETROL_FACTOR} {_co2e_html()} / Litre", styles["td"]),
            Paragraph("Provisional combustion factor", styles["td"]),
        ],
        [
            Paragraph("Diesel", styles["td_bold"]),
            Paragraph(f"{DIESEL_FACTOR} {_co2e_html()} / Litre", styles["td"]),
            Paragraph("Provisional combustion factor", styles["td"]),
        ],
        [
            Paragraph("Water", styles["td_bold"]),
            Paragraph(f"{WATER_FACTOR} {_co2e_html()} / Litre", styles["td"]),
            Paragraph("Illustrative water-supply estimate", styles["td"]),
        ],
    ]
    ftbl = Table(factor_rows, colWidths=[3.5 * cm, 5.2 * cm, CONTENT_W - 8.7 * cm])
    ftbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE_700),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(ftbl)


def _build_resource_consumption(
    story: list,
    analytics: AnalyticsResponse,
    include_charts: bool,
    styles: dict,
) -> None:
    story.extend(
        _section_heading(
            "Resource Consumption Analysis",
            "Daily consumption trends and recorded usage log.",
            styles,
        )
    )

    peak = analytics.insights.highest_consumption_day
    if peak is not None:
        peak_box = Table(
            [
                [
                    Paragraph(
                        f"<b>Highest Consumption Day:</b> {_safe(peak.date)}  —  "
                        f"<b>{_fmt_num(peak.total_emissions, 3)} {_co2e_html()}</b> "
                        f"({_fmt_num(peak.electricity, 2)} kWh electricity, "
                        f"{_fmt_num(peak.water, 2)} Litres water, "
                        f"{_fmt_num(peak.fuel, 2)} Litres fuel)",
                        styles["body"],
                    )
                ]
            ],
            colWidths=[CONTENT_W],
        )
        peak_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), AMBER_100),
                    ("LINEBEFORE", (0, 0), (0, -1), 3.5, AMBER_600),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(peak_box)
        story.append(Spacer(1, 0.35 * cm))

    if include_charts:
        daily_chart = _make_daily_emissions_chart(analytics)
        if daily_chart is not None:
            story.append(daily_chart)
            story.append(Spacer(1, 0.2 * cm))

        for field, title, unit, color in (
            ("electricity", "Electricity Consumption", "kWh", AMBER_600),
            ("water", "Water Consumption", "Litres", BLUE_600),
            ("fuel", "Fuel Consumption", "Litres", PURPLE_600),
        ):
            chart = _make_resource_bar_chart(analytics, field, title, unit, color)
            if chart is not None:
                story.append(chart)
                story.append(Spacer(1, 0.16 * cm))

    story.append(Paragraph("Daily Consumption Table", styles["h2"]))
    display_points = analytics.daily_trend[:120]
    rows = [
        [
            Paragraph("Date", styles["th"]),
            Paragraph("Electricity (kWh)", styles["th"]),
            Paragraph("Water (Litres)", styles["th"]),
            Paragraph("Fuel (Litres)", styles["th"]),
            Paragraph(f"Emissions ({_co2e_html()})", styles["th"]),
        ]
    ]
    for pt in display_points:
        rows.append(
            [
                Paragraph(_safe(pt.date), styles["td"]),
                Paragraph(_fmt_num(pt.electricity, 2), styles["td_right"]),
                Paragraph(_fmt_num(pt.water, 2), styles["td_right"]),
                Paragraph(_fmt_num(pt.fuel, 2), styles["td_right"]),
                Paragraph(_fmt_num(pt.total_emissions, 3), styles["td_right"]),
            ]
        )

    dtbl = Table(
        rows,
        colWidths=[3.3 * cm, 3.6 * cm, 3.5 * cm, 3.3 * cm, CONTENT_W - 13.7 * cm],
        repeatRows=1,
    )
    dtbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(dtbl)
    if len(analytics.daily_trend) > len(display_points):
        story.append(Spacer(1, 4))
        story.append(
            Paragraph(
                f"Showing the first {len(display_points)} of {len(analytics.daily_trend)} daily rows.",
                styles["small"],
            )
        )


def _build_insights_page(
    story: list,
    analytics: AnalyticsResponse,
    styles: dict,
) -> None:
    insights = analytics.insights
    pc = insights.period_comparison

    story.extend(
        _section_heading(
            "Sustainability Insights",
            "Deterministic findings and trend analysis from your recorded history.",
            styles,
        )
    )

    change_str = (
        f"{pc.change_percentage:+.1f}%" if pc.change_percentage is not None else "N/A"
    )
    summary_rows = [
        [
            Paragraph("Metric", styles["th"]),
            Paragraph("Observed Value", styles["th"]),
        ],
        [
            Paragraph("Highest Emission Source", styles["td_bold"]),
            Paragraph(
                f"{_safe(insights.highest_emission_source.capitalize())} ({insights.highest_emission_share:.1f}%)"
                if insights.highest_emission_source
                else "No emissions recorded",
                styles["td"],
            ),
        ],
        [
            Paragraph("Average Daily Emissions", styles["td_bold"]),
            Paragraph(
                f"{_fmt_num(insights.average_daily_emissions, 3)} {_co2e_html()}/day",
                styles["td"],
            ),
        ],
        [
            Paragraph("Previous Equal Period", styles["td_bold"]),
            Paragraph(
                f"{_safe(pc.previous_start_date)} to {_safe(pc.previous_end_date)} "
                f"({_fmt_num(pc.previous_total_emissions, 3)} {_co2e_html()})",
                styles["td"],
            ),
        ],
        [
            Paragraph("Period-over-Period Change", styles["td_bold"]),
            Paragraph(change_str, styles["td"]),
        ],
    ]
    stbl = Table(summary_rows, colWidths=[6.2 * cm, CONTENT_W - 6.2 * cm])
    stbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.5, SLATE_200),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(stbl)

    story.append(Paragraph("Resource Consumption Trends", styles["h2"]))
    trend_rows = [
        [
            Paragraph("Resource", styles["th"]),
            Paragraph("Trend", styles["th"]),
            Paragraph("Summary", styles["th"]),
        ]
    ]
    for trend in insights.resource_trends:
        trend_rows.append(
            [
                Paragraph(_safe(trend.label), styles["td_bold"]),
                Paragraph(_safe(trend.direction.replace("_", " ").title()), styles["td"]),
                Paragraph(_safe(trend.summary), styles["td"]),
            ]
        )
    ttbl = Table(trend_rows, colWidths=[3.2 * cm, 3.2 * cm, CONTENT_W - 6.4 * cm])
    ttbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_PRIMARY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(ttbl)

    if insights.reduction_opportunities:
        story.append(Paragraph("Potential Reduction Opportunities", styles["h2"]))
        for opp in insights.reduction_opportunities:
            story.append(Paragraph(f"•  {_safe(opp)}", styles["bullet"]))


def _build_recommendations_page(
    story: list,
    rec_set: RecommendationSetResponse,
    styles: dict,
) -> None:
    story.extend(
        _section_heading(
            "AI Recommendations",
            f"Saved Groq-generated recommendations (Model: {rec_set.model}).",
            styles,
        )
    )

    summary_box = Table(
        [[Paragraph(f"<b>Summary:</b> {_safe(rec_set.summary)}", styles["body"])]],
        colWidths=[CONTENT_W],
    )
    summary_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_PALE),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, ECO_ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(summary_box)
    story.append(Spacer(1, 0.35 * cm))

    rows = [
        [
            Paragraph("Category", styles["th"]),
            Paragraph("Priority", styles["th"]),
            Paragraph("Recommendation &amp; Suggested Actions", styles["th"]),
            Paragraph("Estimated Benefit", styles["th"]),
        ]
    ]
    for rec in rec_set.recommendations:
        steps_html = "".join(
            f"<br/>• {_safe(step)}" for step in (rec.action_steps or [])[:4]
        )
        detail_html = (
            f"<b>{_safe(rec.title)}</b><br/>{_safe(rec.description)}"
            + (f"<font color='#475569'>{steps_html}</font>" if steps_html else "")
        )
        rows.append(
            [
                Paragraph(_safe(rec.category.capitalize()), styles["td_bold"]),
                _build_priority_badge(rec.priority, styles),
                Paragraph(detail_html, styles["td"]),
                Paragraph(_safe(rec.expected_benefit), styles["td"]),
            ]
        )

    rtbl = Table(
        rows,
        colWidths=[2.6 * cm, 2.0 * cm, CONTENT_W - 8.6 * cm, 4.0 * cm],
        repeatRows=1,
    )
    rtbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(rtbl)
    story.append(Spacer(1, 0.25 * cm))
    story.append(Paragraph(_safe(rec_set.disclaimer), styles["small"]))


def _build_goals_page(
    story: list,
    goals_data: GoalsListResponse,
    styles: dict,
) -> None:
    s = goals_data.summary
    story.extend(
        _section_heading(
            "Sustainability Goals",
            "Current progress against your saved MongoDB sustainability targets.",
            styles,
        )
    )

    kpi_center = ParagraphStyle(
        "kpi_center",
        parent=styles["body"],
        alignment=TA_CENTER,
        leading=15,
    )
    kpi_strip = Table(
        [
            [
                Paragraph(f"<font size='12'><b>{s.total_goals}</b></font><br/><font size='7' color='#64748b'>TOTAL GOALS</font>", kpi_center),
                Paragraph(f"<font size='12'><b>{s.active_goals}</b></font><br/><font size='7' color='#64748b'>ACTIVE</font>", kpi_center),
                Paragraph(f"<font size='12'><b>{s.completed_goals}</b></font><br/><font size='7' color='#64748b'>COMPLETED</font>", kpi_center),
                Paragraph(f"<font size='12'><b>{s.overdue_goals}</b></font><br/><font size='7' color='#64748b'>OVERDUE</font>", kpi_center),
                Paragraph(f"<font size='12'><b>{s.overall_completion_percentage:.1f}%</b></font><br/><font size='7' color='#64748b'>OVERALL</font>", kpi_center),
            ]
        ],
        colWidths=[CONTENT_W / 5] * 5,
    )
    kpi_strip.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_PALE),
                ("BOX", (0, 0), (-1, -1), 0.7, ECO_LIGHT),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, ECO_LIGHT),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(kpi_strip)
    story.append(Spacer(1, 0.4 * cm))

    rows = [
        [
            Paragraph("Goal Title", styles["th"]),
            Paragraph("Category", styles["th"]),
            Paragraph("Progress / Target", styles["th"]),
            Paragraph("Done", styles["th"]),
            Paragraph("Status", styles["th"]),
            Paragraph("Deadline", styles["th"]),
        ]
    ]
    for g in goals_data.goals:
        status_style = (
            styles["badge_low"]
            if g.status == "Completed"
            else (styles["badge_high"] if g.status == "Overdue" else styles["badge_med"])
        )
        rows.append(
            [
                Paragraph(f"<b>{_safe(g.title)}</b>", styles["td"]),
                Paragraph(_safe(_GOAL_CATEGORY_LABELS.get(g.category, g.category)), styles["td"]),
                Paragraph(
                    f"{_fmt_num(g.current_progress, 2)} / {_fmt_num(g.target_value, 2)} {_safe(g.unit)}",
                    styles["td_right"],
                ),
                Paragraph(f"{g.completion_percentage:.1f}%", styles["td_right"]),
                Paragraph(_safe(g.status.upper()), status_style),
                Paragraph(_safe(g.deadline), styles["td"]),
            ]
        )

    gtbl = Table(
        rows,
        colWidths=[4.5 * cm, 3.1 * cm, 3.7 * cm, 1.5 * cm, 2.2 * cm, CONTENT_W - 15.0 * cm],
        repeatRows=1,
    )
    gtbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ECO_DARK),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_50]),
                ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(gtbl)


def _build_action_plan_page(
    story: list,
    analytics: AnalyticsResponse,
    rec_set: Optional[RecommendationSetResponse],
    goals_data: Optional[GoalsListResponse],
    request: ReportGenerateRequest,
    styles: dict,
) -> None:
    story.extend(
        _section_heading(
            "Sustainability Action Plan",
            "Short-term priorities and practical next steps based on your data.",
            styles,
        )
    )

    story.append(Paragraph("Key Improvement Areas", styles["h2"]))
    if analytics.insights.reduction_opportunities:
        for item in analytics.insights.reduction_opportunities:
            story.append(Paragraph(f"•  {_safe(item)}", styles["bullet"]))
    else:
        story.append(
            Paragraph(
                "•  Log daily electricity, water, and fuel usage consistently to uncover "
                "your largest emission sources and track measurable reductions.",
                styles["bullet"],
            )
        )

    story.append(Paragraph("Short-Term Action Priorities", styles["h2"]))
    priorities: List[str] = []
    if rec_set is not None and rec_set.top_actions:
        for action in rec_set.top_actions[:3]:
            priorities.append(
                f"<b>{_safe(action.title)}</b> ({_safe(action.priority)} priority — "
                f"{_safe(action.category.capitalize())}): {_safe(action.description)}"
            )
    if goals_data is not None:
        urgent = [g for g in goals_data.goals if g.status in ("Overdue", "Active")][:3]
        for g in urgent:
            priorities.append(
                f"<b>Advance goal '{_safe(g.title)}'</b> ({_safe(g.status)}, due {_safe(g.deadline)}): "
                f"{_fmt_num(g.remaining_value, 2)} {_safe(g.unit)} remaining."
            )
    if not priorities:
        priorities = [
            "Record daily electricity, water, and fuel consumption for at least 7 consecutive days.",
            "Set one measurable reduction goal in My Goals targeting your highest-usage utility.",
            "Generate AI Recommendations once baseline records are saved in MongoDB.",
        ]

    for idx, line in enumerate(priorities, start=1):
        story.append(Paragraph(f"{idx}.  {line}", styles["bullet"]))

    # Optional notices if sections were requested but had no saved data yet
    notices: List[str] = []
    if request.include_recommendations and rec_set is None:
        notices.append(
            "AI Recommendations section omitted: no saved AI recommendations were found for this account."
        )
    if request.include_goals and (goals_data is None or goals_data.summary.total_goals == 0):
        notices.append(
            "Sustainability Goals section omitted: no goals have been created for this account yet."
        )
    if notices:
        story.append(Spacer(1, 0.3 * cm))
        for note in notices:
            story.append(Paragraph(f"<i>Note: {_safe(note)}</i>", styles["small"]))

    story.append(Spacer(1, 0.6 * cm))
    story.append(Paragraph("Environmental Impact Summary", styles["h2"]))
    kpis = analytics.kpis
    impact_box = Table(
        [
            [
                Paragraph(
                    f"<b>Total Period Footprint:</b> {_fmt_num(kpis.total_carbon_footprint, 3)} {_co2e_html()}<br/>"
                    f"<b>Average Daily Emissions:</b> {_fmt_num(kpis.average_daily_emissions, 3)} {_co2e_html()}/day<br/>"
                    f"<b>Tracked Consumption:</b> {_fmt_num(kpis.total_electricity, 2)} kWh electricity · "
                    f"{_fmt_num(kpis.total_water, 2)} Litres water · "
                    f"{_fmt_num(kpis.total_fuel, 2)} Litres fuel<br/>"
                    f"<b>Carbon Reduction vs Prior Period:</b> "
                    + (
                        f"{abs(kpis.carbon_reduction_percentage):.1f}% reduction vs prior period"
                        if kpis.carbon_reduction_percentage is not None and kpis.carbon_reduction_percentage >= 0
                        else (
                            f"{abs(kpis.carbon_reduction_percentage):.1f}% increase vs prior period"
                            if kpis.carbon_reduction_percentage is not None
                            else "Not available (no prior-period baseline)"
                        )
                    ),
                    styles["body"],
                )
            ]
        ],
        colWidths=[CONTENT_W],
    )
    impact_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ECO_PALE),
                ("BOX", (0, 0), (-1, -1), 0.8, ECO_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, -1), 12),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    story.append(impact_box)


def render_pdf_bytes(
    request: ReportGenerateRequest,
    user: UserResponse,
    analytics: AnalyticsResponse,
    rec_set: Optional[RecommendationSetResponse],
    goals_data: Optional[GoalsListResponse],
) -> bytes:
    """Render the complete multi-page Sustainability Report PDF into memory."""
    buffer = BytesIO()
    generated_at = datetime.now(timezone.utc)
    period_label = f"{analytics.start_date} to {analytics.end_date}"

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=1.8 * cm,
        bottomMargin=1.8 * cm,
        title=request.title,
        author="EcoPulse",
        subject="Personal Sustainability Report",
        creator="EcoPulse – AI-Powered Sustainability Action Planner",
    )

    styles = _build_styles()
    story: list = []

    # Page 1: Cover Page
    _build_cover_page(story, request, user, analytics, generated_at, styles)
    story.append(PageBreak())

    # Page 2: Executive Summary
    _build_executive_summary(story, analytics, styles)
    story.append(PageBreak())

    # Page 3: Carbon Footprint Analysis
    _build_carbon_analysis(story, analytics, request.include_charts, styles)

    # Page 4: Resource Consumption Analysis (only when daily data exists)
    if analytics.daily_trend:
        story.append(PageBreak())
        _build_resource_consumption(story, analytics, request.include_charts, styles)

    # Page 5: Sustainability Insights (only when records exist)
    if analytics.kpis.record_count > 0:
        story.append(PageBreak())
        _build_insights_page(story, analytics, styles)

    # Page 6: AI Recommendations (only when enabled and real records exist)
    if request.include_recommendations and rec_set is not None:
        story.append(PageBreak())
        _build_recommendations_page(story, rec_set, styles)

    # Page 7: Sustainability Goals (only when enabled and real goals exist)
    if request.include_goals and goals_data is not None and goals_data.summary.total_goals > 0:
        story.append(PageBreak())
        _build_goals_page(story, goals_data, styles)

    # Final Page: Action Plan
    story.append(PageBreak())
    _build_action_plan_page(story, analytics, rec_set, goals_data, request, styles)

    def _canvas_factory(*args, **kwargs):
        return _NumberedCanvas(
            *args,
            report_title=request.title,
            period_label=period_label,
            user_name=user.name,
            **kwargs,
        )

    doc.build(story, canvasmaker=_canvas_factory)
    return buffer.getvalue()


async def generate_sustainability_report(
    database: AsyncIOMotorDatabase,
    user: UserResponse,
    request: ReportGenerateRequest,
) -> tuple[bytes, str]:
    """Fetch user-scoped MongoDB data and build a downloadable PDF report."""
    analytics = await compute_analytics(
        database=database,
        user_id=user.id,
        range_key=request.range,
        start_date=request.start_date,
        end_date=request.end_date,
    )

    rec_set: Optional[RecommendationSetResponse] = None
    if request.include_recommendations:
        rec_set = await get_latest_recommendations(database=database, user_id=user.id)

    goals_data: Optional[GoalsListResponse] = None
    if request.include_goals:
        goals_data = await list_goals(database=database, user_id=user.id)

    pdf_bytes = render_pdf_bytes(
        request=request,
        user=user,
        analytics=analytics,
        rec_set=rec_set,
        goals_data=goals_data,
    )
    filename = sanitize_filename(request.title, analytics.start_date, analytics.end_date)
    return pdf_bytes, filename
