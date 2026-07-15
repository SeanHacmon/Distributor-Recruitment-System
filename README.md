# Distributor Recruitment Agent System

Implements the recruitment flowchart as a Python agent pipeline: one
orchestrator + specialized agents, syncing to your monday.com
**Distributors Leads** board (ID `5100312063`). Runs on **free-tier
services only** — no Claude API billing required.

## Stack

- **LLM:** [Groq](https://console.groq.com) (Llama 3.3 70B) — free tier
- **Web search:** [Tavily](https://tavily.com) — 1,000 free searches/month
- **CRM:** monday.com API (direct GraphQL calls) — included in your existing plan
- **Email:** Microsoft Graph API (Outlook drafts) — included in your M365 license
- **Documents:** python-docx / python-pptx (local generation, no API)

## Files

- `config.py` — API keys, board/column IDs, scoring criteria, contact titles, email templates
- `groq_agent.py` — the agent loop (Groq tool-calling replaces claude-agent-sdk's orchestration)
- `tools.py` — every tool an agent can call: web search/fetch, monday.com CRUD,
  docx/pptx generation, Outlook draft creation
- `agents_config.py` — per-stage system prompts + tool allowlists
- `orchestrator.py` — the state machine that walks the flowchart, with human
  approval checkpoints
- `outlook_auth.py` — Microsoft Graph device-code auth (cached after first login)

## Setup

```bash
pip install -r requirements.txt
```

Create a `.env` (or export directly) with:

```
GROQ_API_KEY=gsk_...          # console.groq.com -> API Keys
TAVILY_API_KEY=tvly-...       # tavily.com dashboard
MONDAY_API_TOKEN=...          # monday.com avatar -> Developers -> My Access Tokens
MS_TENANT_ID=...              # Azure AD app registration -> Overview
MS_CLIENT_ID=...              # Azure AD app registration -> Overview
```

**Azure AD app registration** (one-time, for Outlook drafts):
1. [portal.azure.com](https://portal.azure.com) → Azure AD → App registrations → New registration
   - Single tenant only (your org)
2. Authentication → "Allow public client flows" → Yes
3. API permissions → Add → Microsoft Graph → Delegated → `Mail.ReadWrite`, `User.Read`, `offline_access`
4. Grant admin consent if your tenant requires it (check the "Admin consent required" column — often "No" for these, meaning you can self-consent on first login)

Templates live in `templates/` — `distributor_profile_template.docx` and the
SSMD pptx deck — with paths configured in `config.py`.

**LinkedIn sending is intentionally NOT automated.** There's no official
LinkedIn messaging API. The `outreach` agent always prints LinkedIn drafts
for a human to send manually.

## Running it

```bash
python orchestrator.py --country "India"
```

**What happens, in order:**
1. **Sourcing** — searches the web for candidate distributors in the given country
2. **Scoring** — scores each candidate against the 6 fixed criteria
3. **Human checkpoint** — filter by minimum score before syncing, or sync all
4. **CRM sync** — creates a board item per (filtered) candidate on monday.com
5. **Profile building** — researches and generates a `.docx` profile per distributor
6. **Contact finding** — finds a named contact per distributor, by title priority
7. **Draft writing** — personalizes an email + shortened LinkedIn draft per distributor
8. **Human checkpoint** — approve creating real Outlook drafts (yes/no)
9. **Outreach** — creates real Outlook drafts (nothing sent) and logs status to
   monday.com; LinkedIn drafts print to console for manual sending

First run through the Outlook step triggers a one-time Microsoft device-code
login (visit a URL, enter a code) — cached afterward in `.msal_token_cache.json`.

**Later stages run separately, as real-world events happen** — not part of
the automatic run above:
- `handle_response(item_id, responded: bool)` — call when a reply (or
  no-response timeout) is detected; this is where "did they respond" and
  "relevant to continue" are decided, with a human confirming
- `schedule_meeting(item_id, country, meeting_date)` — once a meeting's booked,
  builds the AE prep doc + country deck
- `log_insights(item_id, raw_notes)` — after a meeting, logs takeaways and
  updates the CRM record

## Human-in-the-loop gates (by design, not a limitation)

The flowchart's two decision diamonds — "the contact response" and "relevant
to continue the process" — are handled by `handle_response()`, which prompts
a human rather than deciding autonomously. Recommend keeping it this way
initially: false positives here (auto-marking a real prospect "not relevant",
or spamming a non-responder) are costly and hard to reverse.

## Cost & rate limits to know

- **Groq free tier** has generous but real rate limits (requests/tokens per
  minute) — if a run errors out mid-pipeline with a rate-limit message, wait
  a minute and re-run that stage.
- **Tavily free tier** is 1,000 searches/month — a full country run uses a
  handful per distributor (sourcing + profile research + contact finding),
  so this comfortably covers regular use; watch it if you scale to many
  countries in parallel.
- monday.com and Microsoft Graph calls are unmetered under your existing
  plans — no per-call cost.

## Extending

- Add a cron/webhook that calls `handle_response()` when an email reply (or a
  no-response timeout, e.g. 7 days) is detected.
- Swap the manual `min_score` filter prompt in `run_pipeline()` for an
  automatic threshold once you're confident in the scoring agent.
- If a stage's output quality feels weak on Groq's free model, try a larger
  model available on your Groq account (edit `GROQ_MODEL` in `config.py`) —
  worth testing on a real distributor before trusting it at scale.
- If you want fully autonomous multi-country runs, wrap `run_pipeline()` in a
  loop over a country list — but keep the approval gates until you trust the
  pipeline's output quality.