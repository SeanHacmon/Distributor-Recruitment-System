"""
Orchestrator — walks the distributor recruitment flowchart for one
country/region at a time, delegating each stage to a Groq-backed agent.

Scoring is now deterministic (scoring.py) — no LLM tokens spent on it, and
candidates are auto-capped at the top 100 by score with no interactive
filter prompt.

Human-in-the-loop gates that remain (kept manual on purpose, see README):
  - "the contact response" (did they reply?)
  - "relevant to continue the process" (worth pursuing?)
  - LinkedIn message sending (drafted, not auto-sent)
  - Approving real Outlook draft creation

Run: python orchestrator.py --country "India"
"""

import argparse
import json
import re

from agents_config import AGENTS
from groq_agent import run_agent
import tools
import scoring


def run_stage(agent_name: str, user_message: str) -> str:
    agent = AGENTS[agent_name]
    return run_agent(agent["system_prompt"], user_message, agent["tools"])


def _parse_json_list(raw: str) -> list[dict]:
    """Sourcing is prompted to return raw JSON, but models sometimes wrap it
    in a code fence anyway — strip that defensively."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        print("\n[Warning: couldn't parse sourcing output as JSON — showing raw text instead]\n")
        print(raw)
        return []


def _print_score_table(candidates: list[dict]) -> None:
    if not candidates:
        return
    name_w = max((len(c.get("name", "")) for c in candidates), default=20) + 2
    name_w = max(name_w, 20)
    print(f"\n{'RANK':<5}{'COMPANY':<{name_w}}{'SCORE':<7}{'CONFIDENCE':<12}CRITERIA MET")
    print("-" * (5 + name_w + 7 + 12 + 40))
    for i, c in enumerate(candidates, 1):
        criteria = ", ".join(c.get("criteria_met", []))
        print(f"{i:<5}{c.get('name', '?'):<{name_w}}{c.get('score', '?'):<7}"
              f"{c.get('confidence', '?'):<12}{criteria}")
    print()


def run_pipeline_from_file(filepath: str):
    """
    Low-token path: reads a JSON file of already-researched distributors
    (sourced via a Claude chat session's web search) and loads them into
    monday.com. Scoring and CRM sync are deterministic Python — 0 tokens.

    Per team decision: profile docs, draft-writing, and outreach are on
    hold for now — this pipeline stops right after data lands in the CRM.
    monday.com automations will handle contacting distributors in a later
    stage. Existing board items are never modified or deleted — candidates
    that already exist (by normalized name match) are skipped, not
    duplicated or overwritten.

    Expected JSON shape:
    {
      "country": "Colombia",
      "distributors": [
        {
          "name": "...", "website": "...", "headquarters": "...",
          "founded": "...", "ownership": "...", "employees": "...",
          "annual_revenue": "...", "geographic_coverage": "...",
          "therapeutic_areas": "...", "commercial_channels": "...",
          "executive_summary": "...", "evidence": "...",
          "contact_name": "...", "contact_title": "...",
          "contact_email": "...", "contact_linkedin": "...",
          "sources": ["..."]
        }
      ]
    }
    """
    with open(filepath, "r") as f:
        data = json.load(f)
    country = data["country"]
    candidates = data["distributors"]
    print(f"\n--- LOADED {len(candidates)} PRE-RESEARCHED CANDIDATES for {country} ---")

    scored = scoring.score_all(candidates)
    _print_score_table(scored)

    filtered = scoring.apply_cap(scored, cap=100)
    if len(scored) > 100:
        print(f"Found {len(scored)} candidates - keeping the top 100 by score.\n")

    print("\nChecking monday.com for existing distributors (read-only, no changes made)...")
    existing_names = tools.get_existing_distributor_names()
    print(f"{len(existing_names)} distributor(s) already on the board.\n")

    print(f"--- Syncing {len(filtered)} distributors to monday.com (0 tokens) ---")
    created, skipped = 0, 0
    for c in filtered:
        norm = tools.normalize_distributor_name(c.get("name", ""))
        if norm in existing_names:
            print(f"[{c.get('name')}] SKIPPED - already on the board (no duplicate created).")
            skipped += 1
            continue
        result = tools.sync_full_distributor_to_monday(c, country)
        print(f"[{c.get('name')}] {result}")
        existing_names.add(norm)  # catches duplicates within this same sourcing batch too
        created += 1

    print(f"\nDone. {created} new distributor(s) added, {skipped} skipped as duplicates.")
    print(
        "\nPipeline stops here for now — profile docs, drafts, and outreach are "
        "on hold. Next stage will be monday.com automations contacting distributors "
        "directly from the board."
    )


def run_pipeline(country: str):
    sourced_raw = run_stage(
        "sourcing",
        f"Find candidate medical device distributors in {country}. "
        "Return the structured JSON list of candidates.",
    )
    candidates = _parse_json_list(sourced_raw)
    if not candidates:
        print("No parseable candidates - stopping here. Check the sourcing output above.")
        return
    print(f"\n--- SOURCED {len(candidates)} CANDIDATES ---")

    scored = scoring.score_all(candidates)
    _print_score_table(scored)

    filtered = scoring.apply_cap(scored, cap=100)
    if len(scored) > 100:
        print(f"Found {len(scored)} candidates - keeping the top 100 by score.\n")
    else:
        print(f"Found {len(scored)} candidates - under the 100 cap, syncing all of them.\n")

    print("\nChecking monday.com for existing distributors (read-only, no changes made)...")
    existing_names = tools.get_existing_distributor_names()
    print(f"{len(existing_names)} distributor(s) already on the board.\n")

    print(f"--- Syncing {len(filtered)} distributors to monday.com ---")
    created, skipped = 0, 0
    for c in filtered:
        norm = tools.normalize_distributor_name(c.get("name", ""))
        if norm in existing_names:
            print(f"[{c.get('name')}] SKIPPED - already on the board (no duplicate created).")
            skipped += 1
            continue
        result = tools.sync_candidate_to_monday(c, country)
        print(f"[{c.get('name')}] {result}")
        existing_names.add(norm)
        created += 1

    print(f"\nDone. {created} new distributor(s) added, {skipped} skipped as duplicates.")
    print(
        "\nPipeline stops here for now — profile docs, drafts, and outreach are "
        "on hold. Next stage will be monday.com automations contacting distributors "
        "directly from the board."
    )


def handle_response(distributor_item_id: str, responded: bool):
    """Call this when a reply (or timeout) is detected for a given distributor."""
    if not responded:
        result = run_stage(
            "outreach",
            f"Item {distributor_item_id} on monday.com got no response. Update its status "
            "accordingly. This distributor should be retried via a different channel "
            "(LinkedIn) - note that a new draft should be prepared via the draft_writer stage.",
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
    parser.add_argument("--country", help="Country/region to run the live (Groq-driven) pipeline for")
    parser.add_argument("--input", help="Path to a pre-researched JSON file (low-token mode)")
    args = parser.parse_args()
    if args.input:
        run_pipeline_from_file(args.input)
    elif args.country:
        run_pipeline(args.country)
    else:
        parser.error("Provide either --country (live search) or --input (pre-researched file)")