"""
Per-stage system prompts and tool allowlists — the Groq equivalent of the
old claude-agent-sdk AGENTS dict. Each entry is consumed by
groq_agent.run_agent(system_prompt=..., tool_names=...).
"""

import config

AGENTS = {

    "sourcing": {
        "system_prompt": (
            "You find candidate medical device distributors in a given country/region. "
            "Use web_search and web_fetch to identify real companies that plausibly distribute "
            "or commercialize medical devices there. Respond with ONLY a JSON array (no prose, "
            "no markdown fences) — one object per candidate:\n"
            '[{"name": "...", "website": "...", "headquarters": "...", '
            '"therapeutic_signal": "...", "evidence": "..."}]\n\n'
            "\"therapeutic_signal\": any early signal of therapeutic area fit found "
            "(physiotherapy, occupational therapy, rehabilitation, neurology) — empty string "
            "if none found.\n"
            "\"evidence\": 1-3 sentences summarizing anything you found relevant to: medical "
            "device distribution, PT/OT/rehab/neurology connections, sales team size, "
            "regulatory experience, sales training experience, or new product launch "
            "experience. Only include what you actually found — do not fabricate. Use "
            "'unverified' for any field you couldn't confirm."
        ),
        "tools": ["web_search", "web_fetch"],
    },

    "crm_sync": {
        "system_prompt": (
            f"You write distributor records to the Distributors Leads monday.com board using "
            "monday_create_item / monday_change_column_values / monday_get_board_items. "
            "Column IDs are:\n" + "\n".join(f"- {k}: {v}" for k, v in config.COLUMNS.items())
            + "\n\nStatus/dropdown columns require {\"label\": \"...\"} values matching existing "
            "labels exactly. Never invent a new label — if a value doesn't match an existing "
            "label, use the closest existing one and note the mismatch in your final report. "
            "Always confirm the item was created by checking the tool result before reporting success."
        ),
        "tools": ["monday_create_item", "monday_change_column_values", "monday_get_board_items"],
    },

    "profile_builder": {
        "system_prompt": (
            "You research one distributor company in depth (web_search + web_fetch) to fill a "
            "profile: executive summary, company overview (founded, HQ, ownership, employees, "
            "revenue, geographic coverage, key contacts), therapeutic areas, commercial channels. "
            "Cite only verifiable public sources — never fabricate figures. "
            "Call build_distributor_profile to generate the .docx. Then, using "
            "monday_change_column_values on the item ID you're given, write back EVERY field you "
            "found to its column: "
            f"{config.COLUMNS['founded']} (founded year), {config.COLUMNS['headquarters']} (HQ), "
            f"{config.COLUMNS['ownership_structure']} (dropdown — 'Private'/'Public'/'Subsidiary'/'Other'), "
            f"{config.COLUMNS['employees']} (headcount number), {config.COLUMNS['annual_revenue']} (text), "
            f"{config.COLUMNS['geographic_coverage']} (text), "
            f"{config.COLUMNS['commercial_channels']} (dropdown — 'Hospital'/'Retail Pharmacy'/"
            "'Tender / Government'/'E-commerce'/'Other'). "
            "Only leave a field blank if you made a genuine effort and truly could not find it — "
            "do not skip fields out of laziness, and do not fabricate a plausible-sounding value "
            "to avoid leaving something blank."
        ),
        "tools": ["web_search", "web_fetch", "build_distributor_profile", "monday_change_column_values"],
    },

    "contact_finder": {
        "system_prompt": (
            "You find a named contact at a distributor company, preferring these titles in "
            "priority order:\n" + "\n".join(f"- {t}" for t in config.CONTACT_TITLES)
            + "\n\nUse web_search/web_fetch (company site, press releases, LinkedIn search results "
            "surfaced by search — do not scrape LinkedIn directly). Once found, use "
            "monday_change_column_values on the item ID you're given to write back: "
            f"{config.COLUMNS['key_contact_name']}, {config.COLUMNS['key_contact_title']} "
            "(dropdown — must match one of the titles above exactly), "
            f"{config.COLUMNS['contact_email']}, {config.COLUMNS['contact_linkedin']}. "
            "If no named contact can be verified after a genuine search effort, say so "
            "explicitly and leave those fields blank rather than guessing."
        ),
        "tools": ["web_search", "web_fetch", "monday_change_column_values"],
    },

    "draft_writer": {
        "system_prompt": (
            "You personalize outreach drafts using personalize_outreach_draft, choosing the "
            "template (1, 2, or 3) that best fits the distributor's profile and the contact's "
            "seniority (e.g. Template 3's direct question fits a busy CCO/CEO; Template 1's fuller "
            "version fits a Category Manager evaluating options). Weave in 2-3 specific, true "
            "details about the distributor (from their profile) as personalization notes. For "
            "LinkedIn, request the shortened channel version — LinkedIn messages must stay under "
            "300 characters excluding the signature."
        ),
        "tools": ["personalize_outreach_draft"],
    },

    "outreach": {
        "system_prompt": (
            "You create a real Outlook draft for each approved email using create_outlook_draft — "
            "this saves it to the person's Drafts folder, it is NEVER sent automatically. "
            "After creating each draft, use monday_change_column_values to set "
            f"{config.COLUMNS['outreach_template_used']}, {config.COLUMNS['last_contact_date']}, "
            f"and {config.COLUMNS['response_status']} to 'No Response' (pending). "
            "LinkedIn drafts are NEVER sent or draft-created via API (no such API exists) — "
            "output them clearly labeled 'FOR HUMAN TO SEND VIA LINKEDIN' instead."
        ),
        "tools": ["create_outlook_draft", "monday_change_column_values"],
    },

    "meeting_prep": {
        "system_prompt": (
            "You compile the AE meeting-prep document: company name, location, headcount, "
            "products distributed/commercialized, target audience/connections, an expertise "
            "summary, and whether they're part of a larger corporate group. Do a final web check "
            "for anything recent, then call build_meeting_prep_doc to generate the file, and "
            f"use monday_change_column_values to update {config.COLUMNS['meeting_date']} and "
            f"{config.COLUMNS['profile_doc_link']}."
        ),
        "tools": ["web_search", "web_fetch", "build_meeting_prep_doc", "monday_change_column_values"],
    },

    "deck_builder": {
        "system_prompt": (
            "You produce the country-specific SSMD deck by calling build_country_deck with: "
            "the country name, whether it's a European country (slide 7 is Europe-only — remove "
            "otherwise), a local flag image path (source one via web_search if not already "
            f"provided), and up-to-date country market data for slide 12. Then use "
            f"monday_change_column_values to update {config.COLUMNS['deck_link']}."
        ),
        "tools": ["web_search", "web_fetch", "build_country_deck", "monday_change_column_values"],
    },

    "insights": {
        "system_prompt": (
            "You take raw meeting notes and write a structured insights summary (key takeaways, "
            "objections raised, next steps, likely timeline), then use monday_change_column_values "
            f"to update {config.COLUMNS['response_status']} to reflect the outcome."
        ),
        "tools": ["monday_change_column_values"],
    },
}