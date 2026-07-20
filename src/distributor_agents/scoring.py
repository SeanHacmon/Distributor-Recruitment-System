"""
Deterministic (non-LLM) scoring — keyword-matches each candidate's sourced
evidence text against the 6 fixed criteria. Costs zero API tokens.

Honest tradeoff vs. LLM scoring: this is a blunter instrument. It will
under-score a real distributor whose strengths were described in different
words than the keywords below expect. Worth spot-checking the first run's
results against a company or two you know personally before trusting the
ranking blindly — and worth extending _CRITERIA_KEYWORDS over time as you
notice misses.
"""

_CRITERIA_KEYWORDS = {
    "Distributor of medical devices": [
        "medical device", "medical devices", "distributes medical", "medical equipment",
        "healthcare device", "medical supplies",
    ],
    "Connections with PTs, OTs, rehabilitation, neurology practices": [
        "physiotherap", "physical therap", "occupational therap", "rehabilitation",
        "rehab center", "rehab clinic", "neurolog",
    ],
    "High amount of salespeople in the company": [
        "large sales team", "sales force", "salesforce", "extensive sales network",
        "sales representatives", "sales team of", "national sales team",
    ],
    "Experience working with regulatory fields": [
        "regulatory", "fda", "ce mark", "invima", "compliance", "certification",
        "regulatory affairs",
    ],
    "Experience training a sales team": [
        "sales training", "trained sales", "training program", "sales education",
    ],
    "Experience producing/launching a new product to market": [
        "product launch", "launched", "new product", "market launch",
        "introduced a new", "go-to-market",
    ],
}

_THERAPEUTIC_LABEL_KEYWORDS = {
    "Physiotherapy (PT)": ["physiotherap", "physical therap"],
    "Occupational Therapy (OT)": ["occupational therap"],
    "Rehabilitation": ["rehabilitation", "rehab"],
    "Neurology": ["neurolog"],
}


def score_candidate(candidate: dict) -> dict:
    evidence = candidate.get("evidence", "")
    therapeutic_signal = candidate.get("therapeutic_signal", candidate.get("therapeutic_areas", ""))
    text = " ".join([evidence, str(therapeutic_signal), candidate.get("name", "")]).lower()

    criteria_met = [
        criterion for criterion, keywords in _CRITERIA_KEYWORDS.items()
        if any(kw in text for kw in keywords)
    ]
    therapeutic_label = candidate.get("therapeutic_label") or next(
        (label for label, kws in _THERAPEUTIC_LABEL_KEYWORDS.items() if any(k in text for k in kws)),
        None,
    )

    score = len(criteria_met)
    confidence = "high" if score >= 4 else "medium" if score >= 2 else "low"

    # Preserve every original field (founded, employees, contact info, etc.)
    # and layer the computed scoring fields on top — this lets richly
    # pre-researched input (e.g. from a file) flow all the way through to
    # the CRM sync step, not just the handful of fields scoring itself needs.
    return {
        **candidate,
        "score": score,
        "criteria_met": criteria_met,
        "confidence": confidence,
        "therapeutic_label": therapeutic_label,
    }


def score_all(candidates: list[dict]) -> list[dict]:
    scored = [score_candidate(c) for c in candidates]
    scored.sort(key=lambda c: c["score"], reverse=True)
    return scored


def apply_cap(scored: list[dict], cap: int = 100) -> list[dict]:
    """No interactive filtering — sort by score, keep everything if <= cap,
    otherwise keep only the top `cap`."""
    return scored if len(scored) <= cap else scored[:cap]