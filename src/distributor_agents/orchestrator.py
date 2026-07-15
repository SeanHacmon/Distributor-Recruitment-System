"""
Orchestrator — walks the distributor recruitment flowchart for one
country/region at a time, delegating each stage to a specialized subagent.

Human-in-the-loop gates (kept manual on purpose, see README):
  - "the contact response" (did they reply?)
  - "relevant to continue the process" (worth pursuing?)
  - LinkedIn message sending (drafted, not auto-sent)

Run: python orchestrator.py --country "India"
"""

import argparse
import asyncio

from claude_agent_sdk import ClaudeSDKClient, ClaudeAgentOptions

import config
from agents_config import AGENTS
from custom_tools import get_server
from outlook_tools import get_server as get_outlook_server


def build_options() -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        agents=AGENTS,
        mcp_servers={
            "monday": {
                "type": "http",
                "url": config.MONDAY_MCP_URL,
                # Auth: set MONDAY_API_TOKEN in env; SDK/monday MCP picks it
                # up via OAuth or header depending on how you connect it.
            },
            "distributor-tools": get_server(),
            "outlook-tools": get_outlook_server(),
        },
        allowed_tools=[
            "Agent",  # required to invoke subagents
            "mcp__monday__*",
            "mcp__distributor-tools__*",
            "mcp__outlook-tools__*",
            "WebSearch",
            "WebFetch",
        ],
        permission_mode="acceptEdits",
    )


async def run_pipeline(country: str):
    options = build_options()

    async with ClaudeSDKClient(options=options) as client:

        # 1) Source candidates for the country
        await client.query(
            f"Use the sourcing agent to find candidate medical device distributors "
            f"in {country}. Return a structured list of candidates."
        )
        candidates = await _collect_text(client)
        print("\n--- SOURCED CANDIDATES ---\n", candidates)

        # 2) Score them
        await client.query(
            f"Use the scoring agent to score these candidates against the fixed "
            f"criteria:\n{candidates}"
        )
        scored = await _collect_text(client)
        print("\n--- SCORED CANDIDATES ---\n", scored)

        # 2.5) Optional human filter checkpoint
        proceed = input(
            "\nReview scored candidates above. Filter by score before syncing to "
            "monday.com? (press Enter to sync all, or type a minimum score): "
        )
        min_score = int(proceed) if proceed.strip().isdigit() else None

        # 3) Sync to monday.com
        filter_note = f" Only include candidates scoring >= {min_score}." if min_score else ""
        await client.query(
            f"Use the crm_sync agent to create board items on monday.com for these "
            f"scored candidates.{filter_note}\n{scored}"
        )
        print("\n--- CRM SYNC ---\n", await _collect_text(client))

        # 4) For each synced distributor: build profile, find contact, draft outreach
        await client.query(
            "For each distributor just added to the board: "
            "(a) use the profile_builder agent to research and build a full profile doc, "
            "(b) use the contact_finder agent to find a named contact, "
            "(c) use the draft_writer agent to prepare a personalized email AND a shortened "
            "LinkedIn draft. Present all drafts for human approval before anything is sent."
        )
        drafts = await _collect_text(client)
        print("\n--- DRAFTS PREPARED ---\n", drafts)

        proceed = input(
            "\nCreate these as real Outlook drafts now? Nothing will be sent — they'll "
            "land in your Drafts folder for you to review and send yourself. (yes/no): "
        )
        if proceed.strip().lower() == "yes":
            await client.query(
                "Use the outreach agent to create real Outlook drafts for each approved "
                "email (via create_outlook_draft) and log them to monday.com. Do NOT send "
                "anything. Print the LinkedIn drafts clearly labeled for manual sending "
                "since no LinkedIn API exists."
            )
            print("\n--- OUTREACH RESULT ---\n", await _collect_text(client))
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


async def handle_response(distributor_item_id: str, responded: bool):
    """Call this when a reply (or timeout) is detected for a given distributor."""
    options = build_options()
    async with ClaudeSDKClient(options=options) as client:
        if not responded:
            await client.query(
                f"Item {distributor_item_id} on monday.com got no response. "
                "Use the outreach agent to update its status accordingly. "
                "This distributor should be retried via a different channel "
                "(LinkedIn) — draft that message with the draft_writer agent "
                "and present it for manual sending."
            )
        else:
            relevant = input(
                f"Item {distributor_item_id} responded. Relevant to continue? (yes/no): "
            )
            if relevant.strip().lower() == "yes":
                await client.query(
                    f"Mark item {distributor_item_id} as 'Relevant' and 'Meeting Scheduled' "
                    "once a meeting time is confirmed."
                )
            else:
                await client.query(f"Mark item {distributor_item_id} as 'Not Relevant' and close it out.")
        print(await _collect_text(client))


async def schedule_meeting(distributor_item_id: str, country: str, meeting_date: str):
    """Runs the meeting_prep + deck_builder stages once a meeting is confirmed."""
    options = build_options()
    async with ClaudeSDKClient(options=options) as client:
        await client.query(
            f"For monday.com item {distributor_item_id} (country: {country}), meeting "
            f"scheduled {meeting_date}: use the meeting_prep agent to build the AE briefing "
            f"doc, then use the deck_builder agent to build the country-specific deck."
        )
        print(await _collect_text(client))


async def log_insights(distributor_item_id: str, raw_notes: str):
    options = build_options()
    async with ClaudeSDKClient(options=options) as client:
        await client.query(
            f"For monday.com item {distributor_item_id}, use the insights agent to write up "
            f"these raw meeting notes and update the CRM record:\n{raw_notes}"
        )
        print(await _collect_text(client))


async def _collect_text(client: ClaudeSDKClient) -> str:
    chunks = []
    async for message in client.receive_response():
        if hasattr(message, "result") and message.result:
            chunks.append(message.result)
    return "\n".join(chunks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--country", required=True, help="Country/region to run the pipeline for")
    args = parser.parse_args()
    asyncio.run(run_pipeline(args.country))