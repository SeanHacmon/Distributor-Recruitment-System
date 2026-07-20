"""
Central configuration for the distributor recruitment agent system.
Now running on Groq (LLM) + Tavily (web search) instead of the Claude API —
both free-tier. monday.com and Outlook wiring is unchanged.
"""

import os
from dotenv import load_dotenv

# Loads variables from a .env file in the project root (or current working
# directory) into os.environ — without this, os.environ[...] below would
# only see vars you'd manually exported in your shell.
load_dotenv()

# ---------------------------------------------------------------------------
# LLM + search providers (free tier)
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
TAVILY_API_KEY = os.environ["TAVILY_API_KEY"]

# llama-3.3-70b-versatile is Groq's strongest general-purpose free model as of
# writing — best balance of reasoning quality vs. speed for this pipeline's
# scoring/drafting judgment calls. Check console.groq.com/docs/models if you
# want to swap (e.g. a faster/smaller model for simple stages).
GROQ_MODEL = "llama-3.3-70b-versatile"

# ---------------------------------------------------------------------------
# monday.com board wiring (Distributors Leads board)
# ---------------------------------------------------------------------------
MONDAY_API_TOKEN = os.environ["MONDAY_API_TOKEN"]
MONDAY_BOARD_ID = "5100312063"
MONDAY_API_URL = "https://api.monday.com/v2"

COLUMNS = {
    "country_region": "text_mm58cqzx",
    "founded": "numeric_mm58ahrb",
    "headquarters": "text_mm585e90",
    "ownership_structure": "dropdown_mm58abe1",
    "employees": "numeric_mm58wsfz",
    "annual_revenue": "text_mm58gwfg",
    "geographic_coverage": "text_mm5825k3",
    "therapeutic_areas": "dropdown_mm58k4qk",
    "commercial_channels": "dropdown_mm58e93f",
    "scoring_criteria_met": "dropdown_mm58b8b",
    "score": "numeric_mm58jpez",
    "key_contact_name": "text_mm58f5qj",
    "key_contact_title": "dropdown_mm58xg9t",
    "contact_email": "email_mm58r1wq",
    "contact_linkedin": "link_mm58hzt",
    "source_channel": "dropdown_mm58gq74",
    "outreach_template_used": "dropdown_mm58yqrn",
    "last_contact_date": "date_mm58jf0a",
    "response_status": "color_mm5886r2",
    "profile_doc_link": "link_mm58dwas",
    "meeting_date": "date_mm58c4td",
    "deck_link": "link_mm58652a",
}

RESPONSE_STATUS_LABELS = [
    "Not Contacted", "No Response", "Responded",
    "Relevant", "Not Relevant", "Meeting Scheduled",
]

# ---------------------------------------------------------------------------
# Scoring criteria (from Distributor_API.docx)
# ---------------------------------------------------------------------------
SCORING_CRITERIA = [
    "Distributor of medical devices",
    "Connections with PTs, OTs, rehabilitation, neurology practices",
    "High amount of salespeople in the company",
    "Experience working with regulatory fields",
    "Experience training a sales team",
    "Experience producing/launching a new product to market",
]

# ---------------------------------------------------------------------------
# Target contact titles (in priority order)
# ---------------------------------------------------------------------------
CONTACT_TITLES = [
    "Chief Commercial Officer (CCO)", "VP Commercial", "Category Manager",
    "Business Development Manager", "Supply Chain Director",
    "National Sales Manager", "Regulatory & QA Manager", "CEO",
    "Market / Product Analyst", "Logistics / Distribution Manager",
]

# ---------------------------------------------------------------------------
# Outreach templates — {pulse_name} is replaced with the country/region.
# ---------------------------------------------------------------------------
EMAIL_TEMPLATES = {
    "Template 1": """Dear Sir/Madam,

I am reaching out on behalf of Motion Informatics, a company focused on advancing neuromuscular rehabilitation through artificial intelligence, biofeedback, and augmented reality.

Based on your activity in the field, we believe there could be strong potential for collaboration in {pulse_name}.

Our first commercial system, Stimel-03, is an FDA-cleared device that integrates Functional Electrical Stimulation (FES), Neuromuscular Electrical Stimulation (NMES), and real-time EMG biofeedback to support motor recovery. It is already deployed across multiple international markets and serves as the foundation of our technology.

We are now introducing Spatial StimelMD (SSMD), our next-generation platform. SSMD combines AI-driven adaptive stimulation, real-time biofeedback, and augmented reality to deliver a structured, data-driven rehabilitation system that increases patient engagement and clinical efficiency.

You can watch a short overview of SSMD here: https://youtu.be/B0WqlQXLyBo

Our customers include hospitals, rehabilitation centers, outpatient clinics, and neurology, physiotherapy, and occupational therapy practices, where SSMD is integrated into routine rehabilitation workflows.

From a commercial perspective, SSMD shifts the model from device sales to utilization.

Stimel-03 generates value through placement and consumables. SSMD expands this by increasing system usage, improving patient retention, and strengthening clinic differentiation. As a distributor, your revenue is driven not only by placement, but by ongoing utilization.

With the SSMD, you generate revenue through:
- System placement
- Ongoing session activity where applicable
- Recurring consumables
- Expansion within high-usage accounts. As clinics treat more patients and increase session volume, utilization grows, driving continuous and scalable revenue.

Your role is not only to place systems, but to ensure active use. High-utilization sites generate long-term, growing value per account.

We are currently expanding our global distribution network and are looking for a qualified partner in {pulse_name}.

For more information, please visit: www.motioninformatics.ai

For direct contact: Ori Gutmanas | ori@motioninformatics.ai

We look forward to exploring a potential collaboration.

Best regards,
Ori Gutmanas
Commercialization Manager
Motion Informatics LTD
Mobile: +972-52-786-8797
Email: ori@motioninformatics.ai""",

    "Template 2": """Dear Sir/Madam,

I'm reaching out from Motion Informatics, a company advancing neuromuscular rehabilitation through AI, biofeedback, and augmented reality.

Given your presence in {pulse_name}, we see strong potential for a distribution partnership.

Our flagship platform, Spatial StimelMD (SSMD), builds on our FDA-cleared Stimel-03 system (FES/NMES + real-time EMG biofeedback) by adding AI-driven adaptive stimulation and augmented reality — turning rehabilitation into a structured, data-driven process that improves both patient outcomes and clinical efficiency.

Short overview here: https://youtu.be/B0WqlQXLyBo

Commercially, SSMD is built around utilization, not just placement — distributors earn through system placement, recurring consumables, and revenue growth as clinics increase session volume.

We're expanding our distribution network and would welcome a conversation about a potential partnership in {pulse_name}.

Learn more: www.motioninformatics.ai

Best regards,
Ori Gutmanas
Commercialization Manager
Motion Informatics LTD
Mobile: +972-52-786-8797
Email: ori@motioninformatics.ai""",

    "Template 3": """Dear Sir/Madam,

I'm reaching out from Motion Informatics regarding a potential distribution partnership in {pulse_name}.

We've developed Spatial StimelMD (SSMD), an AI-driven rehabilitation platform combining Functional Electrical Stimulation, real-time EMG biofeedback, and augmented reality. It builds on our FDA-cleared Stimel-03 system, already active across multiple international markets, and turns rehabilitation into a structured, data-driven process that improves patient outcomes and clinical efficiency.

Short overview here: https://youtu.be/B0WqlQXLyBo

Commercially, SSMD is built around utilization rather than a one-time sale — distributors earn through system placement, recurring consumables, and growing revenue as clinics increase session activity, creating long-term value per account rather than a single transaction.

I'd like to ask directly: is expanding your portfolio with a rehabilitation technology platform like SSMD something of interest to you right now?

If so, I'd be glad to send over further details or find 15 minutes to talk this week — whichever is easier for you.

More information: www.motioninformatics.ai

Best regards,
Ori Gutmanas
Commercialization Manager
Motion Informatics LTD
Mobile: +972-52-786-8797
Email: ori@motioninformatics.ai""",
}

MEETING_CONTACT_EMAIL = "ori@motioninformatics.ai"

# ---------------------------------------------------------------------------
# File paths
# ---------------------------------------------------------------------------
# These are computed from this file's own location (not from wherever you
# happen to run the script from) so they work correctly whether you run
# from the project root, from src/distributor_agents/, or anywhere else.
# This file lives at <project_root>/src/distributor_agents/config.py, so
# going up two directories reaches <project_root>.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROFILE_TEMPLATE_PATH = os.path.join(_PROJECT_ROOT, "templates", "distributor_profile_template.docx")
DECK_TEMPLATE_PATH = os.path.join(_PROJECT_ROOT, "templates", "SSMD + Stimel-03 Distributor Recruitment India.pptx")
OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "output")