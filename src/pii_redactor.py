"""Reversible PII pseudonymization.

Idea: before any text leaves this computer for an external LLM, every email,
phone number, person name and company name is swapped for a numbered
placeholder such as [PERSON_1] or [EMAIL_2]. The mapping placeholder -> original
value stays in a normal Python dict on this machine and is never sent anywhere.
When the LLM answers (it only ever saw placeholders), restore_pii() swaps the
placeholders back, so the final report shows readable names, but the external
server never learned them.

Limits: this is rule-based. It catches the patterns below, not every possible
name. A real system would add a named-entity model and a human check.
"""

import re

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Phone number: optional +, then digits separated by spaces, dots, dashes or brackets.
# We later require 8-15 digits in total, so "10 days" or "48 hours" are never touched,
# and ISO dates such as 2026-12-03 are skipped.
PHONE_RE = re.compile(r"(?<![\w\[])\+?\(?\d[\d\s().-]{6,}\d(?!\w)")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Company = 1-3 Capitalized words followed by a legal form, e.g. "Brightcart GmbH".
COMPANY_RE = re.compile(
    r"\b(?:[A-Z][\w&'-]*\s+){1,3}(?:GmbH|AG|SE|UG|Ltd|LLC|Inc|Corp)\b"
)

# A run of Capitalized words, e.g. "Hi Anna Weber" or "Sales Handover Note".
CAP_RUN_RE = re.compile(r"\b[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)*\b")

# A single first name after a greeting or sign-off, e.g. "Hi Priya," or "Thanks, Marco".
GREETING_RE = re.compile(
    r"\b(?:Hi|Hello|Hey|Dear|Thanks|Thank you|Cheers|Regards|Best|Greetings)\b[,\s]+([A-Z][a-z]{2,})\b"
)

# Capitalized words that are NOT names (greetings, roles, tiers, months, tool words).
# If you see a normal word wrongly masked as a person, add it here.
NOT_NAMES = {
    "hi", "hello", "hey", "dear", "thanks", "thank", "you", "cheers", "regards", "best", "greetings",
    "day", "days", "sales", "handover", "note", "client", "clients", "tier", "internal", "jira",
    "comment", "ticket", "tse", "small", "medium", "enterprise", "engineering", "ops", "team",
    "tech", "technical", "delivery", "manager", "account", "integration", "server", "tag", "tags",
    "google", "re", "subject", "from", "to", "cc", "sprint", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may",
    "june", "july", "august", "september", "october", "november", "december", "mon", "tue", "wed",
    "thu", "fri", "sat", "sun", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "oct",
    "nov", "dec", "the", "our", "your", "this", "that", "we", "i", "sla", "api", "gdpr", "dev",
    "developer", "developers", "product", "support", "success", "customer", "onboarding", "update",
    "status", "email", "meeting", "call", "summary", "guidelines", "policy", "new", "year",
    "christmas", "easter", "holiday", "vacation", "approval", "approved", "scope", "schema",
    "launch", "go", "live", "sign", "signed", "off", "quick", "follow", "up", "just", "also",
    "please", "sure", "good", "great", "morning", "afternoon", "evening", "week", "weekly",
    "weekend", "business", "hours", "hour", "working", "external", "head", "lead", "director",
    "senior", "junior", "partner", "solutions", "engineer", "analyst", "kind", "many", "happy",
    "looking", "forward", "see", "will", "let", "know", "any", "all", "one", "two", "three",
    "yes", "no", "ok", "okay", "agreed", "confirmed", "reminder", "question", "answer", "info",
}


def _is_name_word(word: str) -> bool:
    return word.lower() not in NOT_NAMES


class _Masker:
    """Holds the placeholder numbering and the mapping while one text is processed."""

    def __init__(self):
        self.seen: dict[tuple[str, str], str] = {}
        self.counts: dict[str, int] = {}
        self.pii_map: dict[str, str] = {}

    def label(self, kind: str, value: str) -> str:
        """Same value always gets the same placeholder (so the LLM can follow one person)."""
        key = (kind, value.lower())
        if key not in self.seen:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            label = f"[{kind}_{self.counts[kind]}]"
            self.seen[key] = label
            self.pii_map[label] = value
        return self.seen[key]

    def replace_all(self, text: str, kind: str, value: str) -> str:
        """Replace every whole-word, case-insensitive occurrence of `value`."""
        label = self.label(kind, value)
        return re.sub(rf"(?<![\w\[]){re.escape(value)}(?![\w\]])", label, text, flags=re.IGNORECASE)


def redact_pii(text: str, known_names: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Mask PII in `text`.

    Returns (masked_text, pii_map). pii_map maps placeholder -> original value, e.g.
    {"[PERSON_1]": "Anna Weber", "[EMAIL_1]": "anna.weber@brightcart-demo.example"}.
    Keep pii_map local; only masked_text goes to the LLM.

    `known_names` (optional): company names you already know are in the text. They are masked even without a legal-form suffix.
    """
    m = _Masker()

    # 1) Emails. The local part ("anna.weber@") also reveals a person's name,
    #    so we remember it and mask that name everywhere it appears.
    people_from_emails = []
    for email in EMAIL_RE.findall(text):
        parts = [p for p in re.split(r"[._-]+", email.split("@")[0]) if p.isalpha() and len(p) > 1]
        if len(parts) >= 2:
            people_from_emails.append(" ".join(p.capitalize() for p in parts))
    text = EMAIL_RE.sub(lambda x: m.label("EMAIL", x.group(0)), text)

    # 2) Phone numbers (8-15 digits, not a date).
    def phone_sub(x):
        digits = re.sub(r"\D", "", x.group(0))
        if not 8 <= len(digits) <= 15 or ISO_DATE_RE.match(x.group(0).strip()):
            return x.group(0)
        return m.label("PHONE", x.group(0).strip())

    text = PHONE_RE.sub(phone_sub, text)

    # 3) Companies: legal-form pattern, plus names the caller already knows.
    text = COMPANY_RE.sub(lambda x: m.label("COMPANY", x.group(0)), text)
    for name in sorted(known_names or [], key=len, reverse=True):
        if name.strip():
            text = m.replace_all(text, "COMPANY", name.strip())

    # 4) People. (a) names found in email addresses.
    for person in people_from_emails:
        text = m.replace_all(text, "PERSON", person)

    # (b) runs of Capitalized words: trim non-name words from both ends
    #     ("Hi Anna Weber" -> "Anna Weber"); keep it only if 2+ name words remain.
    def person_sub(x):
        words = x.group(0).split()
        while words and not _is_name_word(words[0]):
            words.pop(0)
        while words and not _is_name_word(words[-1]):
            words.pop()
        if len(words) < 2 or not all(_is_name_word(w) for w in words):
            return x.group(0)
        name = " ".join(words)
        return x.group(0).replace(name, m.label("PERSON", name))

    text = CAP_RUN_RE.sub(person_sub, text)

    # (c) a lone first name after a greeting ("Hi Priya,").
    def greeting_sub(x):
        name = x.group(1)
        return x.group(0).replace(name, m.label("PERSON", name)) if _is_name_word(name) else x.group(0)

    text = GREETING_RE.sub(greeting_sub, text)

    # (d) first and last names of people already found also appear alone ("Hi Anna").
    #     Each part gets its own placeholder, so restoring brings back exactly what was there.
    for original in [v for k, v in m.pii_map.items() if k.startswith("[PERSON_")]:
        words = original.split()
        if len(words) >= 2:
            for part in (words[0], words[-1]):
                if _is_name_word(part) and len(part) > 2:
                    text = m.replace_all(text, "PERSON", part)

    return text, m.pii_map


def restore_pii(text: str, pii_map: dict[str, str]) -> str:
    """Put the original values back (runs locally, after the LLM answered).

    Longest placeholders first, so "[PERSON_12]" is never half-replaced by "[PERSON_1]".
    """
    for label in sorted(pii_map, key=len, reverse=True):
        text = text.replace(label, pii_map[label])
    return text


if __name__ == "__main__":
    demo = (
        "Hi Lukas Meier (lukas.meier@shopdemo.example, +49 170 5550199), Brightcart GmbH is ready.\n"
        "Thanks, Priya. Lukas will call on 2026-12-03, Day 3 - Client, 52 hours."
    )
    masked, mapping = redact_pii(demo)
    print(masked)
    print(mapping)
    print(restore_pii(masked, mapping) == demo)
