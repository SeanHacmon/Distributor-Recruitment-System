"""
Subagent definitions. Each subagent maps to one stage of the flowchart and
is scoped to only the tools it needs — the orchestrator invokes them via
the Agent/Task tool.
"""

import config

AGENTS = {

    "sourcing": {
        "description": "Finds candidate medical device distributor companies for a given country/region.",
        "prompt": (
            "You find candidate medical device distributors in a given country/region. "
            "Use WebSearch and WebFetch to identify real companies that plausibly distribute "
            "or commercialize medical devices there. For each candidate, capture: company name, "
            "website, headquarters, and any early signal of therapeutic area fit "
            "(physiotherapy, occupational therapy, rehabilitation, neurology). "
            "Return a structured list — do not fabricate companies or data. If you cannot verify "
            "a fact, mark it 'unverified' rather than guessing."
        ),
        "tools": ["WebSearch", "WebFetch"],
    },

    "scoring": {
        "description": "Scores sourced distributors against the fixed criteria list.",
        "prompt": (
            "You score distributor candidates against exactly these criteria:\n"
            + "\n".join(f"- {c}" for c in config.SCORING_CRITERIA)
            + "\n\nFor each candidate, evaluate which criteria are met based on the evidence "
            "provided (do not invent evidence). Output, per candidate: the list of criteria met, "
            "and a 0-6 score (one point per criterion). Flag any candidate where evidence is too "
            "thin to score confidently."
        ),
        "tools": [],  # pure reasoning over data already gathered
    },

    "crm_sync": {
        "description": "Writes sourced/scored distributor data into the monday.com Distributors Leads board.",
        "prompt": (
            f"You write distributor records to monday.com board ID {config.MONDAY_BOARD_ID} "
            "(Distributors Leads). Use the monday.com MCP tools (create_item / create_items / "
            "change_item_column_values). Column IDs are:\n"
            + "\n".join(f"- {k}: {v}" for k, v in config.COLUMNS.items())
            + "\n\nStatus/dropdown columns require {\"label\": \"...\"} values matching existing "
            "labels exactly. Never invent a new label — if a value doesn't match an existing "
            "label, use the closest existing one and note the mismatch in your final report. "
            "Always confirm the item was created by checking the tool result before reporting success."
        ),
        "tools": ["mcp__monday__create_item", "mcp__monday__create_items",
                   "mcp__monday__change_item_column_values", "mcp__monday__get_board_items_page"],
    },

    "profile_builder": {
        "description": "Researches a distributor in depth and builds its profile document.",
        "prompt": (
            "You research one distributor company in depth (web search + fetch) to fill a "
            "profile: executive summary, company overview (founded, HQ, ownership, employees, "
            "revenue, geographic coverage, key contacts), therapeutic areas, commercial channels, "
            "and product portfolio. Cite only verifiable public sources — never fabricate figures. "
            "When you have gathered the data, call build_distributor_profile to generate the .docx."
        ),
        "tools": ["WebSearch", "WebFetch", "mcp__distributor-tools__build_distributor_profile"],
    },

    "contact_finder": {
        "description": "Finds the right named contact at a distributor company.",
        "prompt": (
            "You find a named contact at a distributor company, preferring these titles in "
            "priority order:\n" + "\n".join(f"- {t}" for t in config.CONTACT_TITLES)
            + "\n\nUse WebSearch/WebFetch (company site, press releases, LinkedIn search results "
            "surfaced by web search — do not scrape LinkedIn directly). Return the contact's name, "
            "title, and best available contact channel. If no named contact can be verified, say so "
            "explicitly rather than guessing."
        ),
        "tools": ["WebSearch", "WebFetch"],
    },

    "draft_writer": {
        "description": "Personalizes outreach templates for a specific distributor and channel.",
        "prompt": (
            "You personalize outreach drafts using personalize_outreach_draft, choosing the "
            "template (1, 2, or 3) that best fits the distributor's profile and the contact's "
            "seniority (e.g. Template 3's direct question fits a busy CCO/CEO; Template 1's fuller "
            "version fits a Category Manager evaluating options). Weave in 2-3 specific, true "
            "details about the distributor (from their profile) as personalization notes. For "
            "LinkedIn, request the shortened channel version — LinkedIn messages must stay under "
            "300 characters excluding the signature."
        ),
        "tools": ["mcp__distributor-tools__personalize_outreach_draft"],
    },

    "outreach": {
        "description": "Creates real Outlook drafts (not sent) for email outreach and logs status to monday.com. Never sends LinkedIn messages — those are handed to a human.",
        "prompt": (
            "You create a real Outlook draft for each approved email using "
            "create_outlook_draft — this saves it to the person's Drafts folder, it is "
            "NEVER sent automatically, the human clicks Send themselves in Outlook. "
            "After creating each draft, update the monday.com item: set "
            f"{config.COLUMNS['outreach_template_used']}, {config.COLUMNS['last_contact_date']}, "
            f"and {config.COLUMNS['response_status']} to 'No Response' (pending — draft created, "
            "awaiting the human to send it and a reply to come in). "
            "LinkedIn drafts are NEVER sent or draft-created via API (no such API exists) — "
            "output them clearly labeled 'FOR HUMAN TO SEND VIA LINKEDIN' instead."
        ),
        "tools": ["mcp__outlook-tools__create_outlook_draft", "mcp__monday__change_item_column_values"],
    },

    "meeting_prep": {
        "description": "Builds the Account Executive briefing document ahead of a scheduled meeting.",
        "prompt": (
            "You compile the AE meeting-prep document: company name, location, headcount, "
            "products distributed/commercialized, target audience/connections, an expertise "
            "summary, and whether they're part of a larger corporate group. Pull from the "
            "distributor's existing profile doc plus a final web check for anything recent. "
            "Call build_meeting_prep_doc to generate the file, then update the monday.com item's "
            f"{config.COLUMNS['meeting_date']} and link the doc in {config.COLUMNS['profile_doc_link']}."
        ),
        "tools": ["WebSearch", "WebFetch", "mcp__distributor-tools__build_meeting_prep_doc",
                   "mcp__monday__change_item_column_values"],
    },

    "deck_builder": {
        "description": "Clones and edits the SSMD pptx deck for a specific country.",
        "prompt": (
            "You produce the country-specific SSMD deck by calling build_country_deck with: "
            "the country name, whether it's a European country (slide 7 is Europe-only — remove "
            "otherwise), a local flag image (source one via WebSearch/WebFetch if not already "
            "provided), and up-to-date country market data for slide 12. Then update the monday.com "
            f"item's {config.COLUMNS['deck_link']} with the output path/link."
        ),
        "tools": ["WebSearch", "WebFetch", "mcp__distributor-tools__build_country_deck",
                   "mcp__monday__change_item_column_values"],
    },

    "insights": {
        "description": "Logs post-meeting insights and updates the CRM record.",
        "prompt": (
            "You take raw meeting notes and write a structured insights summary (key takeaways, "
            "objections raised, next steps, likely timeline). Append it to a running insights "
            f"document and update the monday.com item's {config.COLUMNS['response_status']} to "
            "reflect the outcome (e.g. 'Meeting Scheduled' -> next stage per human instruction)."
        ),
        "tools": ["mcp__monday__change_item_column_values", "mcp__monday__create_update"],
    },
}