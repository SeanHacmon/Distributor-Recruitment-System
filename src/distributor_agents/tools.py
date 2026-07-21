"""
Every tool an agent can call, plus its JSON-schema spec for Groq's
function-calling API. TOOL_REGISTRY is what groq_agent.run_agent() reads
from — each agent is handed a subset of these names.

Install: pip install tavily-python python-docx python-pptx requests
"""

import os
import json
import re
import shutil
import requests
from tavily import TavilyClient

import config

_tavily = TavilyClient(api_key=config.TAVILY_API_KEY)


# ===========================================================================
# Web search / fetch (Tavily) — replaces WebSearch/WebFetch
# ===========================================================================
def web_search(query: str, max_results: int = 5) -> str:
    result = _tavily.search(query=query, max_results=max_results)
    lines = []
    for r in result.get("results", []):
        lines.append(f"- {r['title']} ({r['url']})\n  {r.get('content', '')[:400]}")
    return "\n".join(lines) or "No results found."


def web_fetch(url: str) -> str:
    result = _tavily.extract(urls=[url])
    for item in result.get("results", []):
        return item.get("raw_content", "")[:6000]
    return f"Could not extract content from {url}"


# ===========================================================================
# monday.com — direct GraphQL calls (replaces the monday.com MCP server)
# ===========================================================================
def _monday_gql(query: str, variables: dict | None = None) -> dict:
    resp = requests.post(
        config.MONDAY_API_URL,
        headers={"Authorization": config.MONDAY_API_TOKEN, "Content-Type": "application/json"},
        json={"query": query, "variables": variables or {}},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"monday.com API error: {data['errors']}")
    return data["data"]


def _monday_get_or_create_group(group_name: str) -> str:
    query = """
    query ($boardId: ID!) { boards(ids: [$boardId]) { groups { id title } } }"""
    data = _monday_gql(query, {"boardId": config.MONDAY_BOARD_ID})
    for g in data["boards"][0]["groups"]:
        if g["title"].strip().lower() == group_name.strip().lower():
            return g["id"]

    mutation = """
    mutation ($boardId: ID!, $groupName: String!) {
      create_group(board_id: $boardId, group_name: $groupName) { id }
    }"""
    data = _monday_gql(mutation, {"boardId": config.MONDAY_BOARD_ID, "groupName": group_name})
    return data["create_group"]["id"]


def monday_create_item(item_name: str, column_values_json: str, group_id: str | None = None) -> str:
    """column_values_json: a JSON string mapping column IDs to values,
    e.g. '{\"text_mm58cqzx\": \"India\", \"numeric_mm58jpez\": 4}'"""
    query = """
    mutation ($boardId: ID!, $groupId: String, $itemName: String!, $columnValues: JSON!) {
      create_item(board_id: $boardId, group_id: $groupId, item_name: $itemName, column_values: $columnValues) { id }
    }"""
    data = _monday_gql(query, {
        "boardId": config.MONDAY_BOARD_ID,
        "groupId": group_id,
        "itemName": item_name,
        "columnValues": column_values_json,
    })
    return f"Created item id={data['create_item']['id']} name='{item_name}'"


def monday_change_column_values(item_id: str, column_values_json: str) -> str:
    query = """
    mutation ($boardId: ID!, $itemId: ID!, $columnValues: JSON!) {
      change_multiple_column_values(board_id: $boardId, item_id: $itemId, column_values: $columnValues) { id }
    }"""
    data = _monday_gql(query, {
        "boardId": config.MONDAY_BOARD_ID,
        "itemId": item_id,
        "columnValues": column_values_json,
    })
    return f"Updated item id={data['change_multiple_column_values']['id']}"


def monday_get_board_items(limit: int = 25) -> str:
    query = """
    query ($boardId: ID!, $limit: Int!) {
      boards(ids: [$boardId]) {
        items_page(limit: $limit) {
          items { id name column_values { id text } }
        }
      }
    }"""
    data = _monday_gql(query, {"boardId": config.MONDAY_BOARD_ID, "limit": limit})
    items = data["boards"][0]["items_page"]["items"]
    lines = []
    for it in items:
        cols = ", ".join(f"{cv['id']}={cv['text']}" for cv in it["column_values"] if cv["text"])
        lines.append(f"id={it['id']} name='{it['name']}' [{cols}]")
    return "\n".join(lines) or "No items on board."


# Maps the exact scoring-criteria wording (config.SCORING_CRITERIA, used in the
# scoring agent's prompt) to the exact dropdown labels created on the board —
# these differ slightly and dropdown columns require an exact match.
_CRITERIA_TO_LABEL = {
    "Distributor of medical devices": "Medical Device Distributor",
    "Connections with PTs, OTs, rehabilitation, neurology practices": "PT/OT/Rehab/Neuro Connections",
    "High amount of salespeople in the company": "High Salesforce Headcount",
    "Experience working with regulatory fields": "Regulatory Field Experience",
    "Experience training a sales team": "Sales Team Training Experience",
    "Experience producing/launching a new product to market": "New Product Launch Experience",
}


def _closest_label(value: str, valid_labels: list[str]) -> str | None:
    """Exact case-insensitive match only — never guess a plausible-sounding
    label, since a wrong dropdown write is worse than leaving it blank."""
    if not value:
        return None
    value_lower = value.strip().lower()
    for label in valid_labels:
        if label.lower() == value_lower:
            return label
    return None


_OWNERSHIP_LABELS = ["Private", "Public", "Subsidiary", "Other"]
_CHANNEL_LABELS = ["Hospital", "Retail Pharmacy", "Tender / Government", "E-commerce", "Other"]


def _normalize_name(name: str) -> str:
    """Loose normalization so 'G. Barco S.A.' and 'G Barco SAS' are
    recognized as the same company for dedup purposes — lowercase, strip
    punctuation and common legal-entity suffixes."""
    import re
    n = re.sub(r"[.,]", "", name.lower())
    n = re.sub(r"\s+", " ", n).strip()
    for suffix in [" s a s", " sas", " s a", " sa", " ltda", " inc", " llc", " corp"]:
        if n.endswith(suffix):
            n = n[: -len(suffix)].strip()
    return n


def get_existing_distributor_names() -> set:
    """Read-only — fetches every item name currently on the board so the
    orchestrator can skip candidates that already exist. Never modifies or
    deletes anything."""
    all_names = set()
    cursor = None
    while True:
        query = """
        query ($boardId: ID!, $cursor: String) {
          boards(ids: [$boardId]) {
            items_page(limit: 100, cursor: $cursor) {
              cursor
              items { name }
            }
          }
        }"""
        data = _monday_gql(query, {"boardId": config.MONDAY_BOARD_ID, "cursor": cursor})
        page = data["boards"][0]["items_page"]
        all_names.update(_normalize_name(it["name"]) for it in page["items"])
        cursor = page.get("cursor")
        if not cursor:
            break
    return all_names


# Public alias — orchestrator.py uses this too, to catch duplicates within
# the same sourcing batch, not just against what's already on the board.
normalize_distributor_name = _normalize_name


def sync_full_distributor_to_monday(candidate: dict, country: str) -> str:
    """
    Deterministic, non-LLM CRM write covering every column we have data for —
    used for pre-researched (file-mode) input where profile + contact info
    is already known upfront, not discovered turn-by-turn by an agent.
    """
    labels = [_CRITERIA_TO_LABEL[c] for c in candidate.get("criteria_met", []) if c in _CRITERIA_TO_LABEL]

    column_values = {
        config.COLUMNS["country_region"]: country,
        config.COLUMNS["score"]: candidate.get("score", 0),
        config.COLUMNS["response_status"]: {"label": "Not Contacted"},
    }
    if labels:
        column_values[config.COLUMNS["scoring_criteria_met"]] = {"labels": labels}

    def _set_text(field_key: str, value):
        if value and str(value).strip().lower() not in ("unverified", ""):
            column_values[config.COLUMNS[field_key]] = str(value)

    _set_text("headquarters", candidate.get("headquarters"))
    _set_text("geographic_coverage", candidate.get("geographic_coverage"))
    _set_text("annual_revenue", candidate.get("annual_revenue"))

    contact_email = candidate.get("contact_email")
    if contact_email and str(contact_email).strip().lower() not in ("unverified", ""):
        column_values[config.COLUMNS["contact_email"]] = {
            "email": str(contact_email), "text": str(contact_email)
        }

    founded = candidate.get("founded")
    if founded and str(founded).strip().lower() != "unverified":
        try:
            column_values[config.COLUMNS["founded"]] = int(founded)
        except (ValueError, TypeError):
            pass

    employees = candidate.get("employees")
    if employees and str(employees).strip().lower() != "unverified":
        # Employees column is now type "text" (changed from numbers), so
        # a range like "11-50" can be written verbatim — no more lossy
        # midpoint math or digit-concatenation bugs.
        column_values[config.COLUMNS["employees"]] = str(employees).strip()

    ownership_label = _closest_label(candidate.get("ownership", ""), _OWNERSHIP_LABELS)
    if ownership_label:
        column_values[config.COLUMNS["ownership_structure"]] = {"labels": [ownership_label]}

    therapeutic_label = candidate.get("therapeutic_label")
    if therapeutic_label:
        column_values[config.COLUMNS["therapeutic_areas"]] = {"labels": [therapeutic_label]}

    channels_raw = candidate.get("commercial_channels", "")
    channel_labels = [
        lbl for lbl in _CHANNEL_LABELS
        if lbl.lower() in str(channels_raw).lower()
    ]
    if channel_labels:
        column_values[config.COLUMNS["commercial_channels"]] = {"labels": channel_labels}

    contact_name = candidate.get("contact_name")
    if contact_name and str(contact_name).strip().lower() != "unverified":
        column_values[config.COLUMNS["key_contact_name"]] = contact_name

    title_label = _closest_label(candidate.get("contact_title", ""), config.CONTACT_TITLES)
    if title_label:
        column_values[config.COLUMNS["key_contact_title"]] = {"labels": [title_label]}

    contact_linkedin = candidate.get("contact_linkedin")
    if contact_linkedin and str(contact_linkedin).strip().lower() != "unverified":
        column_values[config.COLUMNS["contact_linkedin"]] = {"url": contact_linkedin, "text": "LinkedIn"}

    group_id = _monday_get_or_create_group(country)
    return monday_create_item(candidate.get("name", "Unknown"), json.dumps(column_values), group_id)


def sync_candidate_to_monday(candidate: dict, country: str) -> str:
    """
    Deterministic, non-LLM CRM write. Takes the already-structured JSON the
    sourcing+scoring step produced and builds correct column_values directly
    in Python — no risk of the model mistyping a dropdown label or burning
    tool-call turns retrying a malformed write. Fields that will only be
    known after deeper research (founded, employees, revenue, contact info,
    etc.) are filled in later by profile_builder / contact_finder.
    """
    labels = [_CRITERIA_TO_LABEL[c] for c in candidate.get("criteria_met", []) if c in _CRITERIA_TO_LABEL]

    column_values = {
        config.COLUMNS["country_region"]: country,
        config.COLUMNS["score"]: candidate.get("score", 0),
        config.COLUMNS["response_status"]: {"label": "Not Contacted"},
    }
    if labels:
        column_values[config.COLUMNS["scoring_criteria_met"]] = {"labels": labels}

    headquarters = candidate.get("headquarters", "")
    if headquarters and headquarters.lower() != "unverified":
        column_values[config.COLUMNS["headquarters"]] = headquarters

    therapeutic_label = candidate.get("therapeutic_label")
    if therapeutic_label:
        column_values[config.COLUMNS["therapeutic_areas"]] = {"labels": [therapeutic_label]}

    group_id = _monday_get_or_create_group(country)
    return monday_create_item(candidate.get("name", "Unknown"), json.dumps(column_values), group_id)


# ===========================================================================
# Document generation (docx/pptx) — same logic as before, plain functions
# ===========================================================================
def build_distributor_profile(
    distributor_name: str, country: str, founded: str, headquarters: str,
    ownership: str, employees: str, annual_revenue: str, geographic_coverage: str,
    key_contacts: str, executive_summary: str, therapeutic_areas: str,
    commercial_channels: str, sources: list | None = None,
) -> str:
    from docx import Document
    from datetime import datetime

    sources = sources or []
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(config.OUTPUT_DIR, f"{distributor_name.replace(' ', '_')}_Profile.docx")
    shutil.copy(config.PROFILE_TEMPLATE_PATH, out_path)
    doc = Document(out_path)

    replacements = {
        "[DISTRIBUTOR NAME]": distributor_name,
        "[Country / Region]": country,
        "[Month YYYY]": datetime.now().strftime("%B %Y"),
        "[Year]": str(founded),
        "[City, Country]": headquarters,
        "[Private / Public / Subsidiary of…]": ownership,
        "[Approx. headcount]": str(employees),
        "[Reported or estimated figure, year]": annual_revenue,
        "[Countries / regions served]": geographic_coverage,
        "[Name, title — Name, title]": key_contacts,
        "2–4 sentence overview: who the distributor is, their market position, "
        "why they are relevant as a partner, and the headline recommendation or "
        "opportunity.": executive_summary,
        "[Therapeutic area 1 — brief note on depth of presence]": therapeutic_areas or "Unverified",
        "[Channel — e.g. hospital, retail pharmacy, tender/government, e-commerce]":
            commercial_channels or "Unverified",
    }

    # These bullets/rows only make sense if we have a second data point — we
    # don't collect a second therapeutic area or channel per distributor, so
    # remove the placeholder line rather than leave "[Therapeutic area 2]"
    # sitting in a delivered document.
    paragraphs_to_delete = [
        "[Therapeutic area 2]",
        "[Sales force size / structure, key accounts, or specialty focus]",
    ]

    def replace_in_paragraphs(paragraphs):
        for p in list(paragraphs):
            if p.text.strip() in paragraphs_to_delete:
                p._element.getparent().remove(p._element)
                continue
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

    # Product Portfolio table: we don't collect product-level data in this
    # pipeline yet — mark it clearly as not researched rather than leaving
    # "[Product name]" placeholder text, and drop the redundant extra rows.
    for table in doc.tables:
        header_texts = [c.text.strip() for c in table.rows[0].cells] if table.rows else []
        if "Product / Brand" in header_texts:
            data_rows = table.rows[1:]
            if data_rows:
                cells = data_rows[0].cells
                cells[0].text = "Not researched"
                cells[1].text = "—"
                cells[2].text = "—"
                cells[3].text = "Product-level detail not yet collected for this distributor"
                for extra_row in data_rows[1:]:
                    extra_row._element.getparent().remove(extra_row._element)
            break

    # Supporting Sources — fill with what we actually have, drop unused bullets
    for p in list(doc.paragraphs):
        if p.text.strip() == "[Source name — URL or document reference, accessed Month YYYY]":
            parent = p._element.getparent()
            idx = list(parent).index(p._element)
            if sources:
                src = sources.pop(0)
                for run in p.runs:
                    run.text = ""
                if p.runs:
                    p.runs[0].text = src
                else:
                    p.add_run(src)
            else:
                parent.remove(p._element)

    doc.save(out_path)
    return f"Profile saved to {out_path}"


def build_meeting_prep_doc(
    distributor_name: str, country: str, headquarters: str, employees: str,
    products_distributed: str, target_audience: str, expertise_summary: str,
    parent_corporate: str,
) -> str:
    from docx import Document

    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(config.OUTPUT_DIR, f"{distributor_name.replace(' ', '_')}_MeetingPrep.docx")
    doc = Document()
    doc.add_heading(f"Meeting Prep — {distributor_name}", level=1)
    doc.add_paragraph(f"Country: {country}")
    doc.add_paragraph(f"Headquarters: {headquarters}")
    doc.add_paragraph(f"Employees: {employees}")
    doc.add_heading("Products Distributed / Commercialized", level=2)
    doc.add_paragraph(products_distributed)
    doc.add_heading("Target Audience & Connections", level=2)
    doc.add_paragraph(target_audience)
    doc.add_heading("Experience / Expertise Summary", level=2)
    doc.add_paragraph(expertise_summary)
    doc.add_heading("Corporate Structure", level=2)
    doc.add_paragraph(parent_corporate or "Independent — not part of a larger corporate group.")
    doc.save(out_path)
    return f"Meeting prep doc saved to {out_path}"


def build_country_deck(country: str, is_europe: bool, flag_image_path: str, country_data_text: str) -> str:
    from pptx import Presentation

    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(config.OUTPUT_DIR, f"SSMD_Distributor_Deck_{country}.pptx")
    shutil.copy(config.DECK_TEMPLATE_PATH, out_path)
    prs = Presentation(out_path)

    slide1 = prs.slides[0]
    for shape in slide1.shapes:
        if shape.has_text_frame and "[country]" in shape.text_frame.text:
            shape.text_frame.text = shape.text_frame.text.replace("[country]", country)

    slide3 = prs.slides[2]
    for shape in list(slide3.shapes):
        if shape.shape_type == 13:  # PICTURE
            left, top, width, height = shape.left, shape.top, shape.width, shape.height
            sp = shape._element
            sp.getparent().remove(sp)
            slide3.shapes.add_picture(flag_image_path, left, top, width, height)
            break

    if not is_europe and len(prs.slides) >= 7:
        xml_slides = prs.slides._sldIdLst
        slide_id_list = list(xml_slides)
        xml_slides.remove(slide_id_list[6])

    if len(prs.slides) >= 12:
        slide12 = prs.slides[11]
        for shape in slide12.shapes:
            if shape.has_text_frame:
                shape.text_frame.text = country_data_text
                break

    prs.save(out_path)
    return f"Deck saved to {out_path}"


def personalize_outreach_draft(template_name: str, country: str, channel: str, personalization_notes: str) -> str:
    base = config.EMAIL_TEMPLATES[template_name].format(pulse_name=country)
    return (
        f"BASE DRAFT ({channel}):\n\n{base}\n\n"
        f"PERSONALIZATION NOTES TO WEAVE IN: {personalization_notes}\n"
        "(Rewrite naturally using these notes; shorten substantially if channel == 'linkedin'.)"
    )


# ===========================================================================
# Outlook — creates real drafts via Microsoft Graph (unchanged from before)
# ===========================================================================
def create_outlook_draft(to_email: str, to_name: str, subject: str, body_text: str) -> str:
    from outlook_auth import get_access_token

    token = get_access_token()
    payload = {
        "subject": subject,
        "body": {"contentType": "Text", "content": body_text},
        "toRecipients": [{"emailAddress": {"address": to_email, "name": to_name}}],
        "isDraft": True,
    }
    resp = requests.post(
        "https://graph.microsoft.com/v1.0/me/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=payload, timeout=30,
    )
    if resp.status_code >= 300:
        return f"FAILED to create draft: {resp.status_code} {resp.text}"
    message_id = resp.json().get("id", "")
    return (f"Draft created in Outlook for {to_name} <{to_email}>, subject '{subject}'. "
            f"Message ID: {message_id}. Not sent — sitting in Drafts for manual review/send.")


# ===========================================================================
# Registry: name -> {spec (JSON schema for Groq), fn (python callable)}
# ===========================================================================
TOOL_REGISTRY = {
    "web_search": {
        "fn": web_search,
        "spec": {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": "Search the web for current information.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "max_results": {"type": "integer", "default": 5},
                    },
                    "required": ["query"],
                },
            },
        },
    },
    "web_fetch": {
        "fn": web_fetch,
        "spec": {
            "type": "function",
            "function": {
                "name": "web_fetch",
                "description": "Fetch and extract the readable content of a specific URL.",
                "parameters": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                },
            },
        },
    },
    "monday_create_item": {
        "fn": monday_create_item,
        "spec": {
            "type": "function",
            "function": {
                "name": "monday_create_item",
                "description": "Create a new item (row) on the Distributors Leads monday.com board.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "item_name": {"type": "string", "description": "The distributor company name."},
                        "column_values_json": {
                            "type": "string",
                            "description": "JSON string mapping column IDs to values. Column IDs: "
                                           + ", ".join(f"{k}={v}" for k, v in config.COLUMNS.items()),
                        },
                    },
                    "required": ["item_name", "column_values_json"],
                },
            },
        },
    },
    "monday_change_column_values": {
        "fn": monday_change_column_values,
        "spec": {
            "type": "function",
            "function": {
                "name": "monday_change_column_values",
                "description": "Update column values on an existing monday.com item.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "item_id": {"type": "string"},
                        "column_values_json": {"type": "string"},
                    },
                    "required": ["item_id", "column_values_json"],
                },
            },
        },
    },
    "monday_get_board_items": {
        "fn": monday_get_board_items,
        "spec": {
            "type": "function",
            "function": {
                "name": "monday_get_board_items",
                "description": "List items currently on the Distributors Leads board.",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "default": 25}},
                },
            },
        },
    },
    "build_distributor_profile": {
        "fn": build_distributor_profile,
        "spec": {
            "type": "function",
            "function": {
                "name": "build_distributor_profile",
                "description": "Generate the distributor profile .docx from the standard template.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "distributor_name": {"type": "string"}, "country": {"type": "string"},
                        "founded": {"type": "string"}, "headquarters": {"type": "string"},
                        "ownership": {"type": "string"}, "employees": {"type": "string"},
                        "annual_revenue": {"type": "string"}, "geographic_coverage": {"type": "string"},
                        "key_contacts": {"type": "string"}, "executive_summary": {"type": "string"},
                        "therapeutic_areas": {"type": "string"}, "commercial_channels": {"type": "string"},
                    },
                    "required": ["distributor_name", "country", "founded", "headquarters", "ownership",
                                 "employees", "annual_revenue", "geographic_coverage", "key_contacts",
                                 "executive_summary", "therapeutic_areas", "commercial_channels"],
                },
            },
        },
    },
    "build_meeting_prep_doc": {
        "fn": build_meeting_prep_doc,
        "spec": {
            "type": "function",
            "function": {
                "name": "build_meeting_prep_doc",
                "description": "Generate the AE meeting-prep .docx.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "distributor_name": {"type": "string"}, "country": {"type": "string"},
                        "headquarters": {"type": "string"}, "employees": {"type": "string"},
                        "products_distributed": {"type": "string"}, "target_audience": {"type": "string"},
                        "expertise_summary": {"type": "string"}, "parent_corporate": {"type": "string"},
                    },
                    "required": ["distributor_name", "country", "headquarters", "employees",
                                 "products_distributed", "target_audience", "expertise_summary",
                                 "parent_corporate"],
                },
            },
        },
    },
    "build_country_deck": {
        "fn": build_country_deck,
        "spec": {
            "type": "function",
            "function": {
                "name": "build_country_deck",
                "description": "Clone and edit the SSMD pptx deck for a specific country.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "country": {"type": "string"}, "is_europe": {"type": "boolean"},
                        "flag_image_path": {"type": "string"}, "country_data_text": {"type": "string"},
                    },
                    "required": ["country", "is_europe", "flag_image_path", "country_data_text"],
                },
            },
        },
    },
    "personalize_outreach_draft": {
        "fn": personalize_outreach_draft,
        "spec": {
            "type": "function",
            "function": {
                "name": "personalize_outreach_draft",
                "description": "Fill in an outreach template (email or LinkedIn) with country + personalization notes.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "template_name": {"type": "string", "enum": ["Template 1", "Template 2", "Template 3"]},
                        "country": {"type": "string"},
                        "channel": {"type": "string", "enum": ["email", "linkedin"]},
                        "personalization_notes": {"type": "string"},
                    },
                    "required": ["template_name", "country", "channel", "personalization_notes"],
                },
            },
        },
    },
    "create_outlook_draft": {
        "fn": create_outlook_draft,
        "spec": {
            "type": "function",
            "function": {
                "name": "create_outlook_draft",
                "description": "Create a real draft email in the user's Outlook Drafts folder. Never sent automatically.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "to_email": {"type": "string"}, "to_name": {"type": "string"},
                        "subject": {"type": "string"}, "body_text": {"type": "string"},
                    },
                    "required": ["to_email", "to_name", "subject", "body_text"],
                },
            },
        },
    },
}