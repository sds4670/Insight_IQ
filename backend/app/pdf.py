"""P4: build a PDF locally with reportlab (0 provider calls). Exactly two pages per item
-- a summary page (question, answer sentence, a simple chart) and a calculation page (SQL,
saved metric, provable currency only, filters-as-explanation, data-version short hashes,
prompt/workflow versions, generated-at). Every number comes from the caller's fresh
re-execution; nothing is printed that was not computed on that run.

All user-supplied text is HTML-escaped before it reaches a reportlab Paragraph, and the SQL
is escaped and placed in a Preformatted block, so markup like "<b>x</b> & <script>" renders
literally and cannot break layout.
"""
import html
import io
from datetime import datetime, timezone

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Paragraph, PageBreak, Preformatted, SimpleDocTemplate,
                                Spacer)

from .charts import DATA_CHANGED

_MAX_POINTS = 12


def _esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def _chart_drawing(spec: dict):
    t = (spec or {}).get("type")
    data = [(str(d.get("name")), d.get("value")) for d in (spec or {}).get("data", [])
            if isinstance(d.get("value"), (int, float)) and not isinstance(d.get("value"), bool)]
    data = data[:_MAX_POINTS]
    if t == "bar" and data:
        d = Drawing(440, 200)
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 40, 30, 380, 150
        bc.data = [[v for _, v in data]]
        bc.categoryAxis.categoryNames = [n[:18] for n, _ in data]
        bc.categoryAxis.labels.angle = 30
        bc.categoryAxis.labels.boxAnchor = "ne"
        bc.barWidth = 6
        bc.bars[0].fillColor = colors.HexColor("#2563eb")
        d.add(bc)
        return d
    if t == "line" and len(data) >= 2:
        d = Drawing(440, 200)
        lp = LinePlot()
        lp.x, lp.y, lp.width, lp.height = 40, 30, 380, 150
        lp.data = [[(i, v) for i, (_, v) in enumerate(data)]]
        lp.lines[0].strokeColor = colors.HexColor("#2563eb")
        d.add(lp)
        return d
    return None


def build_pdf(items: list[dict], generated_at: datetime | None = None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18 * mm, bottomMargin=18 * mm,
                            leftMargin=18 * mm, rightMargin=18 * mm, title="InsightIQ report")
    s = getSampleStyleSheet()
    warn = ParagraphStyle("warn", parent=s["BodyText"], textColor=colors.HexColor("#b45309"))
    body = s["BodyText"]
    gen = (generated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")

    story = []
    for i, it in enumerate(items):
        if i:
            story.append(PageBreak())
        # ---------- page 1: summary ----------
        story.append(Paragraph(_esc(it["title"]), s["Title"]))
        story.append(Paragraph("Question: " + _esc(it["question"]), body))
        story.append(Spacer(1, 6))
        if it.get("data_changed"):
            story.append(Paragraph(
                f"{DATA_CHANGED} (saved {it['saved_hash']}, now {it['current_hash']}).", warn))
            story.append(Spacer(1, 6))
        if it.get("refused"):
            story.append(Paragraph(_esc(it["refused"]), warn))
        else:
            story.append(Paragraph(_esc(it["sentence"]), body))
            drawing = _chart_drawing(it.get("chart") or {})
            if drawing is not None:
                story.append(Spacer(1, 10))
                story.append(drawing)
        # ---------- page 2: calculation ----------
        story.append(PageBreak())
        story.append(Paragraph("How this was calculated", s["Heading2"]))
        story.append(Paragraph("SQL:", body))
        story.append(Preformatted(_esc(it["sql"]), s["Code"]))
        story.append(Spacer(1, 6))
        if it.get("metric_name"):
            story.append(Paragraph("Saved metric used: " + _esc(it["metric_name"]), body))
            if it.get("metric_description"):
                story.append(Paragraph("Metric description: " + _esc(it["metric_description"]), body))
        if it.get("currency"):
            story.append(Paragraph(
                "Currency: " + _esc(it["currency"])
                + " (provable: direct money aggregate or a saved metric's currency).", body))
        story.append(Paragraph(
            "Filters / assumptions: " + (_esc(it["explanation"]) or "(none stated)"), body))
        if it.get("data_changed"):
            story.append(Paragraph(
                f"Data version: now {it['current_hash']}, saved {it['saved_hash']} "
                f"({DATA_CHANGED.lower()}).", body))
        else:
            story.append(Paragraph(f"Data version: {it['current_hash']}", body))
        story.append(Paragraph(
            f"Prompt / workflow version: {_esc(it['prompt_version'])} / "
            f"{_esc(it['workflow_version'])}", body))
        story.append(Paragraph("Generated at: " + gen, body))

    doc.build(story)
    return buf.getvalue()
