"""
Orchestrator — walks the distributor recruitment flowchart for one
country/region at a time, delegating each stage to a Groq-backed agent.

Human-in-the-loop gates (kept manual on purpose, see README):
  - "the contact response" (did they reply?)
  - "relevant to continue the process" (worth pursuing?)
  - LinkedIn message sending (drafted, not auto-sent)

Run: python orchestrator.py --country "India"
"""

import argparse

from agents_config import AGENTS
from groq_agent import run_agent


def run_stage(agent_name: str, user_message: str) -> str:
    agent = AGENTS[agent_name]
    return run_agent(agent["system_prompt"], user_message, agent["tools"])


def run_pipeline(country: str):
    # 1) Source candidates
    candidates = run_stage(
        "sourcing",
        f"Find candidate medical device distributors in {country}. "
        "Return a structured list of candidates.",
    )
    print("\n--- SOURCED CANDIDATES ---\n", candidates)

    # 2) Score them
    scored = run_stage(
        "scoring",
        f"Score these candidates against the fixed criteria:\n{candidates}",
    )
    print("\n--- SCORED CANDIDATES ---\n", scored)

    # 2.5) Optional human filter checkpoint
    proceed = input(
        "\nReview scored candidates above. Filter by score before syncing to "
        "monday.com? (press Enter to sync all, or type a minimum score): "
    )
    min_score = int(proceed) if proceed.strip().isdigit() else None
    filter_note = f" Only include candidates scoring >= {min_score}." if min_score else ""

    # 3) Sync to monday.com
    sync_result = run_stage(
        "crm_sync",
        f"Create board items for these scored candidates.{filter_note}\n{scored}",
    )
    print("\n--- CRM SYNC ---\n", sync_result)

    # 4) For each synced distributor: profile, contact, drafts
    board_items = run_stage("crm_sync", "List the items currently on the board.")
    print("\n--- BOARD ITEMS ---\n", board_items)

    profiles_and_drafts = run_stage(
        "profile_builder",
        f"Research and build a full profile doc for each of these distributors:\n{board_items}",
    )
    print("\n--- PROFILES ---\n", profiles_and_drafts)

    contacts = run_stage(
        "contact_finder",
        f"Find a named contact for each of these distributors:\n{board_items}",
    )
    print("\n--- CONTACTS ---\n", contacts)

    drafts = run_stage(
        "draft_writer",
        f"Prepare a personalized email AND a shortened LinkedIn draft for each distributor, "
        f"using this profile and contact data:\n{profiles_and_drafts}\n{contacts}",
    )
    print("\n--- DRAFTS PREPARED ---\n", drafts)

    # 5) Human approval gate before creating real Outlook drafts
    proceed = input(
        "\nCreate these as real Outlook drafts now? Nothing will be sent — they'll "
        "land in your Drafts folder for you to review and send yourself. (yes/no): "
    )
    if proceed.strip().lower() == "yes":
        outreach_result = run_stage(
            "outreach",
            f"Create real Outlook drafts for each approved email below and log them to "
            f"monday.com. Do NOT send anything. Print the LinkedIn drafts clearly labeled "
            f"for manual sending since no LinkedIn API exists.\n{drafts}",
        )
        print("\n--- OUTREACH RESULT ---\n", outreach_result)
        print(
            "\nEmail drafts are now sitting in your Outlook Drafts folder — review "
            "and send them yourself when ready. LinkedIn drafts above need to be "
            "pasted in manually."
        )
    else:
        print("Draft creation skipped — revise drafts and re-run this stage manually.")

    print(
        "\nNext stages (contact response tracking, meeting prep, deck build, "
        "insights logging) run per-distributor as responses come in — see "
        "handle_response() and schedule_meeting() below, or trigger via your "
        "own webhook/cron once email replies start arriving."
    )


def handle_response(distributor_item_id: str, responded: bool):
    """Call this when a reply (or timeout) is detected for a given distributor."""
    if not responded:
        result = run_stage(
            "outreach",
            f"Item {distributor_item_id} on monday.com got no response. Update its status "
            "accordingly. This distributor should be retried via a different channel "
            "(LinkedIn) — note that a new draft should be prepared via the draft_writer stage.",
        )
    else:
        relevant = input(f"Item {distributor_item_id} responded. Relevant to continue? (yes/no): ")
        if relevant.strip().lower() == "yes":
            result = run_stage(
                "insights",
                f"Mark item {distributor_item_id} as 'Relevant' and 'Meeting Scheduled' "
                "once a meeting time is confirmed.",
            )
        else:
            result = run_stage(
                "insights", f"Mark item {distributor_item_id} as 'Not Relevant' and close it out."
            )
    print(result)


def schedule_meeting(distributor_item_id: str, country: str, meeting_date: str):
    """Runs the meeting_prep + deck_builder stages once a meeting is confirmed."""
    prep_result = run_stage(
        "meeting_prep",
        f"For monday.com item {distributor_item_id} (country: {country}), meeting scheduled "
        f"{meeting_date}: build the AE briefing doc.",
    )
    print(prep_result)

    deck_result = run_stage(
        "deck_builder",
        f"Build the country-specific deck for {country} (item {distributor_item_id}).",
    )
    print(deck_result)


def log_insights(distributor_item_id: str, raw_notes: str):
    result = run_stage(
        "insights",
        f"For monday.com item {distributor_item_id}, write up these raw meeting notes and "
        f"update the CRM record:\n{raw_notes}",
    )
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--country", required=True, help="Country/region to run the pipeline for")
    args = parser.parse_args()
    run_pipeline(args.country)