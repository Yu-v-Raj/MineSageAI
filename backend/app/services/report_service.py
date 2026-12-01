"""PDF evaluation report (ReportLab)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.config import get_settings

NAVY = colors.HexColor("#0f2a4a")
STATUS_COLORS = {"PASS": "#047857", "FAIL": "#b91c1c", "INSUFFICIENT_INFORMATION": "#b45309", "NOT_APPLICABLE": "#64748b"}


def _money(v: float | None, currency: str) -> str:
    if v is None:
        return "—"
    return f"₹{v / 1e7:,.2f} cr" if currency == "INR" else f"{currency} {v:,.0f}"


def _p(text: str, style) -> Paragraph:
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def build_pdf(results: dict, user_email: str) -> Path:
    settings = get_settings()
    out_dir = settings.storage_dir / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    run = results["run"]
    path = out_dir / f"minesage-report-{run['id'][:8]}-{uuid.uuid4().hex[:6]}.pdf"

    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=NAVY, fontSize=18)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, fontSize=13, spaceBefore=10)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, leading=9.5)
    warn = ParagraphStyle("w", parent=body, textColor=colors.HexColor("#92400e"), backColor=colors.HexColor("#fffbeb"),
                          borderPadding=6, spaceBefore=6, spaceAfter=6)

    story = [
        _p("MineSage AI — Mining Plan Evaluation Report", h1),
        _p(f"Evaluation: {run['name']}   ·   Project: {run.get('project_name') or ''}   ·   Knowledge base: {run.get('knowledge_base_name') or ''}", body),
        _p(f"Status: {run['status']}   ·   Completed: {run.get('completed_at') or '—'}   ·   Generated: "
           f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by {user_email}", small),
        _p(results["disclaimer"], warn),
    ]

    rec = results.get("recommendation")
    story.append(_p("1. Recommendation", h2))
    if rec:
        headline = ("NO ELIGIBLE PLAN" if rec["outcome"] == "NO_ELIGIBLE_PLAN"
                    else f"Recommended: {rec['recommended_plan_name']}" if rec["outcome"] == "RECOMMENDED"
                    else rec["outcome"].replace("_", " "))
        story += [_p(headline, ParagraphStyle("hl", parent=h2, fontSize=14, textColor=colors.black)), _p(rec["narrative"], body)]
    else:
        story.append(_p("No recommendation was produced (run incomplete or failed).", body))

    story.append(_p("2. Plan comparison", h2))
    cost_by = {p["plan_id"]: p for p in (results.get("cost") or {}).get("plans", [])}
    currency = (results.get("cost") or {}).get("currency", "INR")
    data = [["Plan", "Compliance", "Mand. FAIL", "Mand. INSUFF.", "Eligible", "Total cost", "Rank"]]
    for p in run["plans"]:
        c = results["compliance"].get(p["id"], {})
        m = c.get("mandatory_counts", {})
        cp = cost_by.get(p["id"], {})
        data.append([p["name"], c.get("overall_status", "—"), m.get("FAIL", "—"), m.get("INSUFFICIENT_INFORMATION", "—"),
                     "Yes" if p.get("eligible") else "No", _money(cp.get("total_cost"), currency), cp.get("rank") or "—"])
    t = Table(data, repeatRows=1, colWidths=[45 * mm, 28 * mm, 18 * mm, 20 * mm, 16 * mm, 28 * mm, 12 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)
    if results.get("cost"):
        story.append(_p(results["cost"].get("ranking_basis") or "", small))
        if results["cost"].get("commentary"):
            story.append(_p(results["cost"]["commentary"], body))

    story.append(_p("3. Uncertainties and review items", h2))
    items = (rec or {}).get("uncertainties", []) + results.get("warnings", [])
    story += [_p(f"• {u}", body) for u in items] or [_p("None recorded.", body)]

    story.append(PageBreak())
    story.append(_p("4. Compliance detail by plan", h2))
    for p in run["plans"]:
        c = results["compliance"].get(p["id"])
        if not c:
            continue
        story.append(_p(f"{p['name']} — {c['overall_status']} (informational compliance %: {c['compliance_percentage']})", ParagraphStyle("pl", parent=body, fontSize=10, textColor=NAVY, spaceBefore=8)))
        rows = [["Req.", "Government rule", "Plan evidence", "Status"]]
        for r in c["results"]:
            prov = results["provisions"].get(r["provision_id"], {})
            ev = "; ".join(f"p.{e.get('page')}: “{e.get('quote', '')[:160]}”{'' if e.get('verified') else ' (unverified)'}" for e in r["evidence"][:2])
            rows.append([
                _p(f"{r['requirement_code']}{' *' if r['mandatory'] else ''}", small),
                _p(f"{prov.get('title', '')}: {prov.get('exact_text', '')[:300]} [{prov.get('document_title', '')}, p.{prov.get('page_number')}]", small),
                _p(f"{ev or '—'}\n{r['reasoning'][:300]}", small),
                Paragraph(f"<font color='{STATUS_COLORS.get(r['status'], '#000')}'><b>{r['status'].replace('_', ' ')}</b></font>"
                          + ("<br/>review" if r["needs_review"] else ""), small),
            ])
        tt = Table(rows, repeatRows=1, colWidths=[16 * mm, 62 * mm, 72 * mm, 25 * mm])
        tt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")), ("FONTSIZE", (0, 0), (-1, 0), 8),
                                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [tt, _p("* mandatory requirement", small), Spacer(1, 6)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(15 * mm, 10 * mm, "MineSage AI · preliminary assessment · not regulatory approval")
        canvas.drawRightString(195 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=18 * mm,
                      title=f"MineSage AI report {run['name']}").build(story, onFirstPage=footer, onLaterPages=footer)
    return path
