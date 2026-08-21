"""
Renders a filed claim as a formatted PDF, using the exact same content as
the plain-text version in claim_generator.py — this module only handles
layout/typography, it doesn't duplicate any of the legal/compensation
content logic.

Generated on the fly from the report's stored fields each time it's
requested (nothing extra is stored in the database for this) — so if you
ever change the layout, every previously-filed claim renders with the new
layout automatically, rather than being stuck with whatever layout
existed at filing time.
"""

from io import BytesIO
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.enums import TA_CENTER, TA_LEFT

from app.models import Report

NAVY = colors.HexColor("#0B1E3D")
GOLD = colors.HexColor("#D4AF37")
INK = colors.HexColor("#1B2436")
SLATE = colors.HexColor("#5A6B85")


def generate_claim_pdf(report: Report) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        topMargin=20 * mm, bottomMargin=20 * mm, leftMargin=20 * mm, rightMargin=20 * mm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("ClaimTitle", parent=styles["Heading1"], fontSize=16, textColor=NAVY, alignment=TA_CENTER, spaceAfter=2)
    subtitle_style = ParagraphStyle("ClaimSubtitle", parent=styles["Normal"], fontSize=10, textColor=SLATE, alignment=TA_CENTER, spaceAfter=14)
    section_style = ParagraphStyle("Section", parent=styles["Heading2"], fontSize=11, textColor=NAVY, spaceBefore=14, spaceAfter=6)
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=10, textColor=INK, leading=15)
    note_style = ParagraphStyle("Note", parent=styles["Normal"], fontSize=9, textColor=SLATE, leading=13)

    story = []
    story.append(Paragraph("CONSUMER GRIEVANCE REDRESSAL FORUM (CGRF)", title_style))
    story.append(Paragraph("Compensation Claim — filed automatically via VoltClaim", subtitle_style))
    story.append(HRFlowable(width="100%", thickness=1, color=GOLD, spaceAfter=10))

    filed_at = (report.filed_at or datetime.utcnow()).strftime("%Y-%m-%d %H:%M UTC")
    header_table = Table(
        [
            ["Claim Reference", report.claim_reference_number or "—"],
            ["Filed On", filed_at],
        ],
        colWidths=[45 * mm, 120 * mm],
    )
    header_table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (0, -1), SLATE),
        ("TEXTCOLOR", (1, 0), (1, -1), INK),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(header_table)

    def section(title, rows):
        story.append(Paragraph(title, section_style))
        table = Table(rows, colWidths=[55 * mm, 110 * mm])
        table.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 9.5),
            ("TEXTCOLOR", (0, 0), (0, -1), SLATE),
            ("TEXTCOLOR", (1, 0), (1, -1), INK),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)

    section("Consumer Details", [
        ["Contact Number", report.phone_number],
        ["Reporting Channel", f"{report.channel.value.upper()} ({'feature phone / SMS' if report.channel.value == 'sms' else 'smartphone app'})"],
    ])

    section("Outage Details", [
        ["Area Type", report.area_type.value.title()],
        ["Area Code", report.area_code or "Not specified"],
        ["Fault Type", report.fault_type.value.replace("_", " ").title()],
        ["Outage Start", report.outage_start.strftime("%Y-%m-%d %H:%M")],
        ["Outage End", report.outage_end.strftime("%Y-%m-%d %H:%M") if report.outage_end else "N/A"],
        ["Total Outage", f"{report.outage_hours:.2f} hours" if report.outage_hours is not None else "N/A"],
        ["Detection Source", report.detection_source.value.title()],
    ])

    section("Compensation Calculation", [
        ["Promised Restoration (Reg. 12)", f"{report.standard_hours} hours"],
        ["Delay Beyond Promise", f"{report.delay_hours:.2f} hours" if report.delay_hours is not None else "N/A"],
        ["Compensation Blocks (Reg. 21)", str(report.blocks)],
        ["Compensation Amount", f"Rs. {report.compensation_amount}"],
    ])

    story.append(Paragraph("Digital Acknowledgment", section_style))
    story.append(Paragraph(
        "Per Regulation 20(ii), a complaint requires an acknowledgment slip with proof "
        "(typically a meter reading) to be entertained. This report's own ID and timestamp "
        "serve as that digital equivalent:",
        body_style,
    ))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"Report ID: {report.id}", note_style))
    story.append(Paragraph(f"Logged At: {report.created_at.strftime('%Y-%m-%d %H:%M UTC')}", note_style))

    story.append(Paragraph("Legal Basis", section_style))
    story.append(Paragraph(
        "Electricity Act, 2003 — Sections 57-59. Electricity (Rights of Consumers) Rules, 2020. "
        "Tamil Nadu Electricity Distribution Standards of Performance (DSOP) Regulations, 2004, "
        "amended upto 31-03-2024. Per Regulation 22(4), compensation will be credited via bill "
        "adjustment within the next 2 billing cycles.",
        body_style,
    ))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
