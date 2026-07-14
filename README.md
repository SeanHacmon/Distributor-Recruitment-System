# Distributor Recruitment Agent System

Implements the recruitment flowchart as a Claude Agent SDK pipeline: one
orchestrator + specialized subagents, syncing to your monday.com
**Distributors Leads** board (ID `5100312063`).

## Files

- `config.py` — board/column IDs, scoring criteria, contact titles, email templates
- `custom_tools.py` — in-process tools: docx profile builder, meeting-prep doc,
  pptx deck builder, template personalizer
- `agents_config.py` — subagent definitions (system prompt + tool allowlist per stage)
- `orchestrator.py` — the state machine that walks the flowchart, with human
  approval checkpoints

## Setup

```bash
pip install claude-agent-sdk python-docx python-pptx --break-system-packages
export ANTHROPIC_API_KEY=sk-...
export MONDAY_API_TOKEN=...   # from your monday.com account -> Admin -> API
```

Download the profile template and deck template locally and update the paths
in `config.py` (`PROFILE_TEMPLATE_PATH`, `DECK_TEMPLATE_PATH`) to wherever
you keep them in your environment — the paths there currently point at this
chat's upload location as a placeholder.

**Email sending isn't wired in yet.** The `outreach` agent references
`mcp__email__send` — plug in whatever transactional email service you use
(e.g. an MCP server for SendGrid/Postmark/Gmail API) in
`orchestrator.py:build_options()`.

**LinkedIn sending is intentionally NOT automated.** There's no official
LinkedIn messaging API, and automating it risks violating their ToS / your
account. The `outreach` agent always prints LinkedIn drafts for a human to
send manually.

## Run order (build incrementally — don't wire it all at once)

1. **Sourcing → Scoring → CRM sync.** Run `python orchestrator.py --country
   "India"` and stop after the CRM sync step to confirm items land correctly
   on the board with sane column values.
2. **Profile builder.** Confirm the generated .docx looks right against the
   template before trusting it in bulk.
3. **Contact finder + draft writer.** Review a handful of drafts manually
   before turning on `outreach`.
4. **Outreach (email only).** Keep the approval prompt in place until you
   trust the draft quality.
5. **Meeting prep + deck builder** — call `schedule_meeting()` once a meeting
   is confirmed (wire this to whatever calendar/webhook signals a booked call).
6. **Insights** — call `log_insights()` after each meeting.

## Human-in-the-loop gates (by design, not a limitation)

The flowchart's two decision diamonds — "the contact response" and "relevant
to continue the process" — are handled by `handle_response()`, which prompts
a human rather than deciding autonomously. Recommend keeping it this way
initially: false positives here (auto-marking a real prospect "not relevant",
or spamming a non-responder) are costly and hard to reverse. You can relax
this later once you've validated the agents' judgment against your own calls
on a sample of real distributors.

## Extending

- Add a cron/webhook that calls `handle_response()` when an email reply (or a
  no-response timeout, e.g. 7 days) is detected.
- Swap the manual `min_score` filter prompt in `run_pipeline()` for an
  automatic threshold once you're confident in the scoring agent.
- If you want fully autonomous multi-country runs, wrap `run_pipeline()` in a
  loop over a country list — but keep the approval gates until you trust the
  pipeline's output quality.