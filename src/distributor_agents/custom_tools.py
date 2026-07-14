"""
Custom tools exposed to subagents via an in-process SDK MCP server.
These wrap python-docx / python-pptx so agents can produce real files
without shelling out, and so file logic is testable independent of the
agent loop.

Install: pip install claude-agent-sdk python-docx python-pptx --break-system-packages
"""

import os
import shutil
from claude_agent_sdk import tool, create_sdk_mcp_server
from docx import Document
from pptx import Presentation

import config


# ---------------------------------------------------------------------------
# Profile builder — fills distributor_profile_template.docx
# ---------------------------------------------------------------------------
@tool(
    "build_distributor_profile",
    "Create a distributor profile .docx from the standard template, filling in "
    "company data. Returns the output file path.",
    {
        "distributor_name": str,
        "country": str,
        "founded": str,
        "headquarters": str,
        "ownership": str,
        "employees": str,
        "annual_revenue": str,
        "geographic_coverage": str,
        "key_contacts": str,
        "executive_summary": str,
        "therapeutic_areas": str,
        "commercial_channels": str,
        "product_portfolio_rows": list,  # list of [product, category, area, status]
        "sources": list,  # list of strings, "Name — URL, accessed Month YYYY"
    },
)
async def build_distributor_profile(args):
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(
        config.OUTPUT_DIR, f"{args['distributor_name'].replace(' ', '_')}_Profile.docx"
    )
    shutil.copy(config.PROFILE_TEMPLATE_PATH, out_path)
    doc = Document(out_path)

    # Simple placeholder replace across all paragraphs/tables.
    replacements = {
        "[DISTRIBUTOR NAME]": args["distributor_name"],
        "[Country / Region]": args["country"],
        "[Year]": args["founded"],
        "[City, Country]": args["headquarters"],
        "[Private / Public / Subsidiary of…]": args["ownership"],
        "[Approx. headcount]": args["employees"],
        "[Reported or estimated figure, year]": args["annual_revenue"],
        "[Countries / regions served]": args["geographic_coverage"],
        "[Name, title — Name, title]": args["key_contacts"],
        "2–4 sentence overview: who the distributor is, their market position, "
        "why they are relevant as a partner, and the headline recommendation or "
        "opportunity.": args["executive_summary"],
    }

    def replace_in_paragraphs(paragraphs):
        for p in paragraphs:
            for old, new in replacements.items():
                if old in p.text:
                    for run in p.runs:
                        if old in run.text:
                            run.text = run.text.replace(old, new)

    replace_in_paragraphs(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                replace_in_paragraphs(cell.paragraphs)

    doc.save(out_path)
    return {"content": [{"type": "text", "text": f"Profile saved to {out_path}"}]}


# ---------------------------------------------------------------------------
# Meeting prep doc builder
# ---------------------------------------------------------------------------
@tool(
    "build_meeting_prep_doc",
    "Create an Account Executive meeting-prep .docx covering company basics, "
    "target audience overlap, and corporate structure. Returns the file path.",
    {
        "distributor_name": str,
        "country": str,
        "headquarters": str,
        "employees": str,
        "products_distributed": str,
        "target_audience": str,
        "expertise_summary": str,
        "parent_corporate": str,
    },
)
async def build_meeting_prep_doc(args):
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(
        config.OUTPUT_DIR, f"{args['distributor_name'].replace(' ', '_')}_MeetingPrep.docx"
    )
    doc = Document()
    doc.add_heading(f"Meeting Prep — {args['distributor_name']}", level=1)
    doc.add_paragraph(f"Country: {args['country']}")
    doc.add_paragraph(f"Headquarters: {args['headquarters']}")
    doc.add_paragraph(f"Employees: {args['employees']}")
    doc.add_heading("Products Distributed / Commercialized", level=2)
    doc.add_paragraph(args["products_distributed"])
    doc.add_heading("Target Audience & Connections", level=2)
    doc.add_paragraph(args["target_audience"])
    doc.add_heading("Experience / Expertise Summary", level=2)
    doc.add_paragraph(args["expertise_summary"])
    doc.add_heading("Corporate Structure", level=2)
    doc.add_paragraph(args["parent_corporate"] or "Independent — not part of a larger corporate group.")
    doc.save(out_path)
    return {"content": [{"type": "text", "text": f"Meeting prep doc saved to {out_path}"}]}


# ---------------------------------------------------------------------------
# Deck builder — clones + edits the SSMD pptx per country
# ---------------------------------------------------------------------------
@tool(
    "build_country_deck",
    "Clone the SSMD distributor recruitment deck and apply country-specific "
    "edits: slide 1 country name, slide 3 flag image, slide 7 removed unless "
    "Europe, slide 12 country data. Returns the file path.",
    {
        "country": str,
        "is_europe": bool,
        "flag_image_path": str,  # local path to the country flag image
        "country_data_text": str,  # replacement text for slide 12
    },
)
async def build_country_deck(args):
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(config.OUTPUT_DIR, f"SSMD_Distributor_Deck_{args['country']}.pptx")
    shutil.copy(config.DECK_TEMPLATE_PATH, out_path)
    prs = Presentation(out_path)

    # Slide 1 — country name
    slide1 = prs.slides[0]
    for shape in slide1.shapes:
        if shape.has_text_frame and "[country]" in shape.text_frame.text:
            shape.text_frame.text = shape.text_frame.text.replace("[country]", args["country"])

    # Slide 3 — flag image (replace first picture placeholder found)
    slide3 = prs.slides[2]
    for shape in list(slide3.shapes):
        if shape.shape_type == 13:  # PICTURE
            left, top, width, height = shape.left, shape.top, shape.width, shape.height
            sp = shape._element
            sp.getparent().remove(sp)
            slide3.shapes.add_picture(args["flag_image_path"], left, top, width, height)
            break

    # Slide 7 — Europe-only, remove otherwise
    if not args["is_europe"] and len(prs.slides) >= 7:
        xml_slides = prs.slides._sldIdLst
        slide_id_list = list(xml_slides)
        xml_slides.remove(slide_id_list[6])

    # Slide 12 — country-specific data text
    if len(prs.slides) >= 12:
        slide12 = prs.slides[11]
        for shape in slide12.shapes:
            if shape.has_text_frame:
                shape.text_frame.text = args["country_data_text"]
                break

    prs.save(out_path)
    return {"content": [{"type": "text", "text": f"Deck saved to {out_path}"}]}


# ---------------------------------------------------------------------------
# Template personalizer — fills {pulse_name} + returns email/LinkedIn drafts
# ---------------------------------------------------------------------------
@tool(
    "personalize_outreach_draft",
    "Personalize one of the 3 email templates (or a shortened LinkedIn "
    "version) with the country name and distributor-specific keywords.",
    {
        "template_name": str,  # "Template 1" | "Template 2" | "Template 3"
        "country": str,
        "channel": str,  # "email" | "linkedin"
        "personalization_notes": str,  # keywords the agent wants woven in
    },
)
async def personalize_outreach_draft(args):
    base = config.EMAIL_TEMPLATES[args["template_name"]].format(pulse_name=args["country"])
    return {
        "content": [
            {
                "type": "text",
                "text": (
                    f"BASE DRAFT ({args['channel']}):\n\n{base}\n\n"
                    f"PERSONALIZATION NOTES TO WEAVE IN: {args['personalization_notes']}\n"
                    "(The draft-writer agent should rewrite naturally using these notes, "
                    "and shorten substantially if channel == 'linkedin'.)"
                ),
            }
        ]
    }


def get_server():
    return create_sdk_mcp_server(
        name="distributor-tools",
        version="1.0.0",
        tools=[
            build_distributor_profile,
            build_meeting_prep_doc,
            build_country_deck,
            personalize_outreach_draft,
        ],
    )