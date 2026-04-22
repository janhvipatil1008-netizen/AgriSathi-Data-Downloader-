"""
Grade normalizer for Maharashtra APMC price data.

Grade values come from two sources with different column names:
  - agmarknet:        `grade`     field (live daily feed)
  - data_gov_history: `grade_raw` field (historical bulk)

Both sources use the same three-value vocabulary in current data:
  FAQ, Local, Non-FAQ

Canonical "Local" rationale:
  "Local" = locally-produced/inspected produce in APMC trade. Markets
  price Local differently from FAQ and graded produce. Collapsing it
  to "unspecified" would silently merge Local<->FAQ cross-source
  collisions and corrupt prices — a worse bug than the one grade
  normalization is fixing. At ~72% of agmarknet rows, the impact of
  collapse would be enormous.
  Rule: real category names stay canonical even if semantic content
  is thin. Only collapse to "unspecified" when input is null or
  truly unmappable.

Grade distribution context:
  agmarknet (live, Apr 2026):  Local 72%, Non-FAQ 21%, FAQ 7%
  data_gov_history (pre-2024): FAQ ~100% (grading not recorded)
  This asymmetry means cross-source reconciliation collisions are
  predominantly FAQ-vs-FAQ. Local and Non-FAQ rows from agmarknet
  will typically find no bulk counterpart and pass through unchanged.

Forward-declared canonical values for post-2024 detailed grading
(not yet seen in production data but expected as grading matures):
  "Grade A", "Grade B", "Grade C", "Premium"
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Canonical grade values
# ---------------------------------------------------------------------------

GRADE_CANONICAL: frozenset[str] = frozenset({
    # Core values present in current production data
    "FAQ",       # Fair Average Quality — baseline AGMARK grade, dominates pre-2024 bulk data
    # "Local" = locally-produced/inspected; real distinct grade, priced differently
    # from FAQ and AGMARK grades. 72% of agmarknet rows. Must not collapse to unspecified.
    "Local",
    "Non-FAQ",   # Explicitly not FAQ; used for graded-but-not-FAQ produce

    # Forward-declared for post-2024 detailed grading (not yet in production data)
    "Grade A",
    "Grade B",
    "Grade C",
    "Premium",

    # Sentinel values
    "unspecified",  # input was null/empty — field absent, not a quality statement
    "unknown",      # input was non-null but unmappable — needs investigation
})

# ---------------------------------------------------------------------------
# Aliases: normalised key (strip + lower) → canonical value
# ---------------------------------------------------------------------------

GRADE_ALIASES: dict[str, str] = {
    # FAQ variants
    "faq":                  "FAQ",
    "fair average quality": "FAQ",
    "fair average":         "FAQ",
    "f.a.q":                "FAQ",
    "f.a.q.":               "FAQ",

    # Local variants
    "local":                "Local",
    "local variety":        "Local",

    # Non-FAQ variants
    "non-faq":              "Non-FAQ",
    "nonfaq":               "Non-FAQ",
    "non faq":              "Non-FAQ",
    "non-faq grade":        "Non-FAQ",

    # Grade A/B/C variants (for future data)
    "grade a":              "Grade A",
    "grade-a":              "Grade A",
    "a grade":              "Grade A",
    "grade b":              "Grade B",
    "grade-b":              "Grade B",
    "b grade":              "Grade B",
    "grade c":              "Grade C",
    "grade-c":              "Grade C",
    "c grade":              "Grade C",

    # Premium variants
    "premium":              "Premium",
    "super":                "Premium",
    "super premium":        "Premium",

    # Empty string → unspecified
    "":                     "unspecified",
}


# ---------------------------------------------------------------------------
# Normalizer
# ---------------------------------------------------------------------------

def normalize_grade(raw: str | None) -> str:
    """
    Map a raw grade string to a canonical grade value.

    Returns:
        "unspecified" — input was None or empty string (field absent)
        canonical     — exact or alias match
        "unknown"     — non-null input with no known mapping

    Never returns None.
    """
    if raw is None:
        return "unspecified"

    key = str(raw).strip().lower()

    if not key:
        return "unspecified"

    if key in GRADE_ALIASES:
        return GRADE_ALIASES[key]

    # Check if it's already canonical (case-insensitive)
    for canonical in GRADE_CANONICAL:
        if key == canonical.lower():
            return canonical

    return "unknown"
