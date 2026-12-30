"""CTO decision board: meeting notes, emails and Jira changes in, one board out, serious risks pushed.

Who does what
  AI      reads ONE source at a time, in two small steps: (1) decisions, owners, date words;
          (2) conditions: what cannot happen before what. Step 2 sees the whole board, so a condition from
          Monday also finds a task that was only created on Thursday.
  Python  turns date words into dates, checks every quote / owner / date against the notes, merges the
          meetings, and decides with fixed rules what is late, at risk or pushed.
  Person  decides what to do about it.

Names in notes that the rules can find are replaced before the model sees them (pii_redactor).
The model never calculates a date and never decides what is serious.

The messy sets a and b (data/) showed what real writing needs: initials, "fri 19th", "5/3", "end of next week".
"""
import difflib
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from pii_redactor import redact_pii, restore_pii

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SET = "story"  # folder in data/ with notes/, answer_key.json and runs/
INITIATIVES = {"cloud_move": "Cloud move", "ai_assistant": "AI assistant for customers",
               "ai_engineering": "AI tools for engineers"}

# The push rules. Few on purpose: if everything is pushed, the CTO stops reading.
PUSH_WINDOW_BUSINESS_DAYS = 10  # a date conflict is pushed when the earlier date is this close
DECIDE_BEFORE_BUSINESS_DAYS = 2  # a decision is needed this long before the earlier date


class Condition(BaseModel):
    waiting: str | None = Field(description="Key of the item that has to wait. null if it is not on the board.")
    first: list[str] = Field(description="Keys of ALL items that must be finished before it. Empty if none is on the board.")
    quote: str = Field(description="Exact verbatim sentence that states the condition.")


class LinkExtract(BaseModel):
    conditions: list[Condition]


class Item(BaseModel):
    key: str = Field(description="Short lowercase key with hyphens. Reuse the key of an item already on the board.")
    title: str = Field(description="Plain title, at most 8 words, without a person's name or a date.")
    initiative: Literal["cloud_move", "ai_assistant", "ai_engineering"]
    owner: str | None = Field(description="Owner exactly as written in the notes. null if the notes name none.")
    date_text: str | None = Field(
        description="Only the date words copied from the notes, e.g. '20 January' or 'Friday'. Never calculate "
                    "a date. One date only: when this item is finished. If it moved, the NEW date. null if "
                    "this meeting gives no date.")
    status: Literal["open", "done", "dropped"] = Field(description="dropped = the meeting cancelled it.")
    quote: str = Field(description="One exact verbatim sentence from the notes that proves this item or update.")


class MeetingExtract(BaseModel):
    items: list[Item]


PROMPT = """You read one source (meeting notes, an email or Jira changes) and return what belongs on a decision board.

An item is something that was decided or that somebody has to deliver. Every Jira ticket is an item. Rules:
1. Do not return ideas, wishes, parked topics or anything the notes say is not decided.
2. If the notes are about an item already on the board (moved, finished, new owner), return that item again
   with the SAME key. Do not create a second item for it.
3. Never guess an owner or a date. Not in the notes = null.
4. If something has to be finished before something else, both are items, even without an owner or a date.
5. A stage of the same work (draft, kickoff, final report) is news about that item, not a new item. A separate task
   with its own owner is its own item, even if it supports another one. If a decision is reversed, update the item
   it was about; use "dropped" only if the item itself is cancelled.
6. "Name: task" or "Name - task" usually means that person delivers it. But somebody who only reports on another
   person's work is not the owner.
7. Notes can be messy: short names, typos, other words for the same item. Match by meaning.
8. Quotes come from one single line and are exact copies from the notes, without the leading dash.
Names are replaced by placeholders such as [PERSON_1]. Copy the placeholders as they are.

INITIATIVES
- cloud_move: moving customers to the cloud, and the security of the cloud systems
- ai_assistant: the AI assistant that customers use
- ai_engineering: AI tools that our own engineers use, and training for them

ALREADY ON THE BOARD
{board}

SOURCE ({kind})
{notes}
"""

LINK_PROMPT = """You look for conditions between items on a decision board: something that cannot start or happen
before something else is finished.

1. Use only conditions that are STATED in the source or in the known conditions. Do not add what merely seems sensible.
2. "first" = every item on the board that must be finished before the condition is met. Read the condition
   carefully: "no launch before the test findings are fixed" needs the test AND the fixing of its findings, if both are items.
3. Check each KNOWN CONDITION again against the whole board. Return it again, with the same quote, if an item on
   the board belongs to it and is not listed yet. This happens when a task was split or created later.
4. "waiting" is the item that is held back, never an item in "first". If a stated condition holds back something that
   is not on the board, return it with waiting = null. Never pick an item that only looks similar.
   Skip conditions about ideas that were parked or rejected.
   A known condition with "waiting: (no item yet)": if its item is on the board now, return it with that key.
5. Quotes are exact copies of one line or sentence. Copy placeholders such as [PERSON_1] as they are.

ITEMS ON THE BOARD
{board}

KNOWN CONDITIONS
{known}

SOURCE ({kind})
{notes}
"""

MONTHS = {m[:3]: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
DAYS = {d: i for i, d in enumerate("mon tue wed thu fri sat sun".split())}
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
DAY_RE = r"\b(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b"


def _near(day: int, month: int, year: int | None, meeting: date) -> date | None:
    try:
        d = date(year or meeting.year, month, day)
        if not year and (meeting - d).days > 180:  # "5 January" said in December = next year
            d = d.replace(year=d.year + 1)
        return d
    except ValueError:
        return None


def resolve_date(words: str, meeting: date) -> date | None:
    """Date words -> date. None = not clear, so a person has to look. Numbers are read day first (5/3 = 5 March)."""
    w = words.lower()
    found = [_near(int(m[1]), MONTHS[m[2][:3]], int(m[3]) if m[3] else None, meeting)
             for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\.?\s+(?:of\s+)?{MONTH_RE}(?:\s+(\d{{4}}))?", w)]
    found += [_near(int(m[2]), MONTHS[m[1][:3]], None, meeting)
              for m in re.finditer(rf"\b{MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", w)] if not found else []
    found += [_near(int(m[3]), int(m[2]), int(m[1]), meeting) for m in re.finditer(r"\b(\d{4})-(\d\d)-(\d\d)\b", w)]
    if not found:
        found = [_near(int(m[1]), int(m[2]), None, meeting) for m in re.finditer(r"\b(\d{1,2})[/.](\d{1,2})\b", w)]
    if not found:  # "the 19th" = the next 19th
        for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)\b", w):
            later = int(m[1]) >= meeting.day
            month = meeting.month if later else meeting.month % 12 + 1
            found.append(_near(int(m[1]), month, meeting.year + (not later and month == 1), meeting))
    weekdays = {DAYS[d[:3]] for d in re.findall(DAY_RE, w)}
    if found:
        if len(set(found)) != 1 or found[0] is None:
            return None  # two dates, or a date that does not exist
        if len(weekdays) == 1 and found[0].weekday() not in weekdays:
            return None  # "Friday 25 February", but the 25th is a Thursday: one of the two is wrong
        return found[0]
    friday = meeting + timedelta(days=4 - meeting.weekday())
    if re.search(r"\bend of (the |this )?week\b|\bthis (week|wk)\b", w):
        return friday
    if re.search(r"\bend of next week\b", w):
        return friday + timedelta(days=7)
    if m := re.search(rf"\bend of {MONTH_RE}", w):
        month = MONTHS[m[1][:3]]
        first = _near(1, month, None, meeting)
        return (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if re.search(r"\bend of (the |this )?month\b", w):
        return (meeting.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if re.search(r"\btoday\b|\bthis (morning|afternoon)\b", w):
        return meeting
    if re.search(r"\b(tomorrow|tmrw)\b", w):
        return meeting + timedelta(days=1)
    if len(weekdays) == 1 and "last" not in w:
        ahead = (weekdays.pop() - meeting.weekday() - 1) % 7 + 1
        if "next" in w and ahead != 7:
            return None  # said on Monday, "next Friday" can mean two days. Said on a Friday, it is clear.
        return meeting + timedelta(days=ahead)
    return None


def business_days_after(start: date, end: date) -> int:
    """Whole business days d (Mon-Fri) with start < d <= end. 0 if end <= start."""
    count, day = 0, start + timedelta(days=1)
    while day <= end:
        count += day.weekday() < 5
        day += timedelta(days=1)
    return count


def business_days_before(d: date, n: int) -> date:
    while n:
        d -= timedelta(days=1)
        n -= d.weekday() < 5
    return d


def _flat(text: str) -> str:
    return " ".join(text.split())


def in_notes(quote: str, notes: str) -> bool:
    return bool(quote.strip()) and _flat(quote) in _flat(notes)


def note_line(quote: str, notes: str) -> str:
    """The note line (bullet) the quote comes from. The owner must stand in this same line."""
    return next((ln for ln in notes.splitlines() if _flat(quote) in _flat(ln)), "")


def real_quote(quote: str, notes: str) -> str:
    """The quote if it is exact. If the AI changed a few letters: the real line it clearly comes from.
    Otherwise empty. So the proof on the board is always text that really stands in the source."""
    if in_notes(quote, notes):
        return quote
    lines = {_flat(ln).strip("-*• ").lower(): _flat(ln).strip("-*• ") for ln in notes.splitlines() if ln.strip()}
    hit = difflib.get_close_matches(_flat(quote).lower(), lines, n=1, cutoff=0.8)
    return lines[hit[0]] if hit else ""


def nearby(quote: str, notes: str) -> str:
    """The quote's line plus one line before and after: in a conversation, "ok, do it" follows the date."""
    lines = [ln for ln in notes.splitlines() if ln.strip()]
    hit = [n for n, ln in enumerate(lines) if _flat(quote) in _flat(ln)][:1]
    if not hit and in_notes(quote, notes):  # an email sentence that runs over two lines
        hit = [n for n in range(len(lines) - 1) if _flat(quote) in _flat("\n".join(lines[n: n + 4]))][-1:]
        hit += [hit[0] + 2] if hit else []
    return "\n".join(lines[max(0, hit[0] - 1): hit[-1] + 2]) if hit else ""


def team_list(meetings: list[dict]) -> list[str]:
    """Full names found in the notes. Stands in for the staff list a real company has."""
    found = {v for m in meetings for k, v in redact_pii(m["notes"])[1].items() if k.startswith("[PERSON_")}
    found |= {t["assignee"] for m in meetings for t in m["tickets"].values() if t["assignee"]}
    return sorted(n for n in found if len(n.split()) >= 2)


def aliases(name: str) -> set[str]:
    """How people write a colleague: 'Lena Hoffmann', 'Lena', 'Hoffmann', 'Lena H', 'LH'."""
    first, last = name.split()[0], name.split()[-1]
    return {name, first, last, f"{first} {last[0]}", first[0] + last[0]}


def find_person(owner: str, team: list[str]) -> str | None:
    hits = [n for n in team if owner.strip(" .:").lower() in {a.lower() for a in aliases(n)}]
    return hits[0] if len(hits) == 1 else None


def mask(notes: str, team: list[str]) -> tuple[str, dict[str, str]]:
    """redact_pii, plus short forms of people on the team list (first name alone, initials)."""
    text, names = redact_pii(notes)
    n = sum(k.startswith("[PERSON_") for k in names)
    for alias in sorted({x for t in team for x in aliases(t)}, key=lambda x: (-len(x), x)):
        pattern = rf"(?<![\w\[]){re.escape(alias)}(?![\w\]])"
        if re.search(pattern, text):
            n += 1
            names[f"[PERSON_{n}]"] = alias
            text = re.sub(pattern, f"[PERSON_{n}]", text)
    return text, names


def ticket_line(t: dict) -> str:
    """One Jira ticket as one line of text, so quotes and names can be checked like in notes."""
    line = f"{t['id']} {t['summary']} | assignee: {t['assignee'] or 'nobody'} | due: {t['due'] or 'none'} | status: {t['status']}"
    return line + (f" | comment by {t['comment']['by']}: {t['comment']['text']}" if t.get("comment") else "")


def load_meetings(data_set: str = DEFAULT_SET) -> list[dict]:
    """All sources of a set in date order: .md = meeting notes, .txt = email, .json = Jira changes of that day."""
    out = []
    for p in sorted((ROOT / "data" / data_set / "notes").iterdir()):
        text, tickets = p.read_text(encoding="utf-8"), {}
        if p.suffix == ".json":
            tickets = {t["id"]: t for t in json.loads(text)["tickets"]}
            text, kind, name = "\n".join(map(ticket_line, tickets.values())), "Jira", "Jira"
        elif p.suffix == ".txt":
            sender = re.search(r"^From:\s*([^<\n]+)", text, re.M)
            kind, name = "email", f"Email from {sender[1].strip()}" if sender else "Email"
        else:
            kind, name = "meeting notes", text.split(",")[0]
        out.append({"file": p.name, "date": p.name[:10], "name": name, "kind": kind, "notes": text, "tickets": tickets})
    return out


def _board_text(board: dict) -> str:
    return "\n".join(f"- {k}: {v['title']} ({v['initiative']}, {v['status']})" for k, v in board.items()) or "(empty)"


def extract(call_llm, meeting: dict, board: dict, team: list[str]) -> MeetingExtract:
    """Step 1. Mask names, ask the model for items, put the names back."""
    masked, names = mask(meeting["notes"], team)
    answer = call_llm(PROMPT.format(board=_board_text(board), kind=meeting["kind"], notes=masked))
    data = answer.model_dump()
    for it in data["items"]:
        it["title"], it["quote"] = restore_pii(it["title"], names), restore_pii(it["quote"], names)
        it["owner"] = restore_pii(it["owner"], names) if it["owner"] else None
    return MeetingExtract.model_validate(data)


def extract_links(call_llm, meeting: dict, board: dict, team: list[str], loose: list[dict] = ()) -> LinkExtract:
    """Step 2, after the items are on the board. Asks again about every known condition."""
    known = "\n".join(f'- waiting: {k} | first: {", ".join(c["first"]) or "(no item yet)"} | quote: {c["quote"]}'
                      for k, c in [*((k, c) for k, v in board.items() for c in v["conditions"]),
                                   *(("(no item yet)", c) for c in loose)]) or "(none)"
    split = "\n=====\n"
    masked, names = mask(known + split + meeting["notes"], team)
    known, notes = masked.split(split, 1)
    answer = call_llm(LINK_PROMPT.format(board=_board_text(board), known=known, kind=meeting["kind"], notes=notes))
    data = answer.model_dump()
    for c in data["conditions"]:
        c["quote"] = restore_pii(c["quote"], names)
    return LinkExtract.model_validate(data)


JIRA_STATUS = {"done": "done", "cancelled": "dropped"}


def merge(board: dict, meeting: dict, answer: MeetingExtract, team: list[str]) -> list[str]:
    """Check each item against its source and put it on the board. Returns what a person has to look at."""
    notes, day, problems = meeting["notes"], date.fromisoformat(meeting["date"]), []
    tickets = meeting.get("tickets") or {}
    by_ticket = {v["ticket"]: k for k, v in board.items() if v["ticket"]}
    for it in answer.items:
        it.quote, asked = real_quote(it.quote, notes), it.quote
        if not it.quote:
            problems.append(f"'{it.title}' left out: its quote is not in the source (\"{asked}\").")
            continue
        line, owner, due, status = note_line(it.quote, notes), None, None, it.status
        ticket = tickets.get(line.split(" ")[0]) if tickets else None
        if ticket:  # Jira fields are facts: Python copies them, the AI only says which item the ticket is
            it.key = by_ticket.get(ticket["id"], it.key)
            owner, status = ticket["assignee"], JIRA_STATUS.get(ticket["status"].lower(), "open")
            due = date.fromisoformat(ticket["due"]) if ticket["due"] else None
        else:
            if it.owner and it.owner.lower() not in line.lower():
                problems.append(f"'{it.title}': owner '{it.owner}' is not in the same line of the source.")
            elif it.owner:
                owner = find_person(it.owner, team)
                if not owner and not (it.key in board and board[it.key]["owner"]):
                    owner = it.owner  # not on the team list: show the name as it was written
            if it.date_text and status == "open":
                due = resolve_date(it.date_text, day) if in_notes(it.date_text.lower(), nearby(it.quote, notes).lower()) else None
                if not due:
                    problems.append(f"'{it.title}': date '{it.date_text}' is not clear.")
            elif status == "open" and re.search(r"\d", it.quote) and (seen := resolve_date(it.quote, day)) and seen >= day \
                    and seen.isoformat() != board.get(it.key, {}).get("due"):
                problems.append(f"'{it.title}': this line has a date that is not on the board: \"{it.quote}\"")
        row = board.setdefault(it.key, {"key": it.key, "title": it.title, "initiative": it.initiative, "owner": None,
                                        "due": None, "moved_from": None, "date_unclear": False, "status": "open",
                                        "ticket": None, "conditions": [], "proof": []})
        row["owner"] = owner or row["owner"]
        if due:  # a "done" message says when it was finished, not a new deadline
            if row["due"] and row["due"] != due.isoformat():
                row["moved_from"] = row["due"]
            row["due"] = due.isoformat()
        if due or (it.date_text and status == "open" and not ticket):
            row["date_unclear"] = due is None  # the old date may be wrong now: do not trust it silently
        row["status"] = status
        if ticket:
            row["ticket"] = ticket["id"]
        row["proof"].append({"meeting": meeting["name"], "date": meeting["date"], "quote": ticket_line(ticket) if ticket else it.quote})
    return problems


def add_conditions(board: dict, meeting: dict, answer: LinkExtract, loose: list[dict] | None = None,
                   earlier: list[dict] = ()) -> list[str]:
    """Check each condition and store it on the item that waits. Conditions are only added, never silently lost.

    loose = conditions whose waiting item is not on the board. They are kept, shown to a person after every source,
    and move to their item as soon as it appears.
    earlier = the sources before this one: the AI may understand a rule only later and then quote the old source.
    """
    loose = [] if loose is None else loose
    problems, source = [], {"meeting": meeting["name"], "date": meeting["date"]}
    known = {_flat(c["quote"]): (k, c) for k, v in board.items() for c in v["conditions"]}
    for c in answer.conditions:
        first, origin = [k for k in dict.fromkeys(c.first) if k in board and k != c.waiting], None
        if _flat(c.quote) not in known and _flat(c.quote) not in {_flat(x["quote"]) for x in loose}:
            for m in (meeting, *reversed(earlier)):
                if found := real_quote(c.quote, m["notes"]):
                    c.quote, origin = found, {"meeting": m["name"], "date": m["date"]}
                    break
        old = known.get(_flat(c.quote))
        kept = next((x for x in loose if _flat(x["quote"]) == _flat(c.quote)), None)
        if kept:
            kept["first"] += [k for k in first if k not in kept["first"]]
            if c.waiting in board:
                kept["first"] = [k for k in kept["first"] if k != c.waiting]
                board[c.waiting]["conditions"].append(kept)
                known[_flat(c.quote)] = (c.waiting, kept)
                loose.remove(kept)
        elif old:
            old[1]["first"] += [k for k in first if k not in old[1]["first"] and k != old[0]]
        elif not origin:
            problems.append(f"Condition could not be checked: \"{c.quote}\"")
        elif c.waiting not in board:
            loose.append({"first": first, "quote": c.quote, **origin})
        else:
            new = {"first": first, "quote": c.quote, **origin}
            board[c.waiting]["conditions"].append(new)
            known[_flat(c.quote)] = (c.waiting, new)
    tickets = {v["ticket"]: k for k, v in board.items() if v["ticket"]}
    for t in (meeting.get("tickets") or {}).values():  # links that somebody did record in Jira: no AI needed
        row = board.get(tickets.get(t["id"]))
        first = [tickets[b] for b in t.get("blocked_by") or [] if b in tickets]
        quote = f"{t['id']} is blocked by {', '.join(t.get('blocked_by') or [])}"
        if row and first and quote not in [c["quote"] for c in row["conditions"]]:
            row["conditions"].append({"first": first, "quote": quote, **source})
    problems += [f"Rule without a task: \"{c['quote']}\" Which task has to wait?" for c in loose]
    problems += [f"'{v['title']}' waits for something that is not on the board: \"{c['quote']}\""
                 for v in board.values() for c in v["conditions"] if not c["first"] and v["status"] == "open"]
    return problems


def dependencies(row: dict) -> list[dict]:
    """One entry per item that must come first (the same item can be named by two conditions)."""
    out = {}
    for c in row["conditions"]:
        for k in c["first"]:
            out.setdefault(k, {"key": k, "quote": c["quote"], "meeting": c["meeting"], "date": c["date"]})
    return list(out.values())


def judge(board: dict, as_of: str) -> dict:
    """The fixed rules: what is pushed, what is only watched, and the status of each initiative.

    Pushed, always about two items where one must come first:
      done_early     the waiting item is done, the first one is not
      wrong_order    the waiting item is planned before the first one, within the push window
      first_is_late  the first item is past its date and still open, and the waiting item is within the window
    Known limit: a dependency stays until the first item is done. "It may now go first" is not understood yet.
    """
    today, pushed, watch = date.fromisoformat(as_of), [], []
    for row in board.values():
        if row["status"] == "dropped":
            continue
        done = row["status"] == "done"
        for dep in dependencies(row):
            first = board[dep["key"]]
            if first["status"] == "done":
                continue
            if dep["key"] in row.get("accepted", []):
                watch.append({"key": row["key"], "why": f"The CTO accepted the risk: '{first['title']}' is not finished."})
                continue
            if first["status"] == "dropped":
                if not done:
                    watch.append({"key": row["key"], "why": f"'{first['title']}' had to come first, but was dropped."})
                continue
            dates = bool(row["due"] and first["due"]) and not (row["date_unclear"] or first["date_unclear"])
            due = date.fromisoformat(row["due"]) if row["due"] else None
            if done:
                kind = "done_early"
            elif not dates:
                watch.append({"key": row["key"], "why": f"Has to wait for '{first['title']}', but a date is missing "
                                                        "or unclear, so the order cannot be checked."})
                continue
            elif first["due"] > row["due"]:
                kind = "wrong_order"
            elif first["due"] < as_of:
                kind = "first_is_late"
            else:
                if first["due"] == row["due"]:
                    watch.append({"key": row["key"], "why": f"Same day as '{first['title']}', which must come first."})
                continue
            if not done and business_days_after(today, due) > PUSH_WINDOW_BUSINESS_DAYS:
                watch.append({"key": row["key"], "why": "Date conflict, but there is still time."})
                continue
            decide = today if done else max(today, business_days_before(due, DECIDE_BEFORE_BUSINESS_DAYS))
            pushed.append({"kind": kind, "waits": row["key"], "first": first["key"],
                           "gap_days": (date.fromisoformat(first["due"]) - due).days if dates else None,
                           "decide_by": decide.isoformat(), "rule_quote": dep, "change_quote": first["proof"][-1]})
        if done:
            continue
        if row["due"] and row["due"] < as_of:
            watch.append({"key": row["key"], "why": "Late."})
        if not row["owner"]:
            watch.append({"key": row["key"], "why": "No owner yet."})
        if row["date_unclear"]:
            watch.append({"key": row["key"], "why": "The latest date is unclear."})
    blocked = {board[r["waits"]]["initiative"] for r in pushed}
    at_risk = {board[w["key"]]["initiative"] for w in watch}
    status = {}
    for i in INITIATIVES:
        rows = [r for r in board.values() if r["initiative"] == i]
        status[i] = ("no news yet" if not rows else "blocked" if i in blocked
                     else "at risk" if i in at_risk else "on track")
    return {"pushed": pushed, "watch": watch, "initiatives": status}


DATE_LIKE = re.compile(rf"{DAY_RE}|\b\d{{1,2}}(?:st|nd|rd|th)\b|\b\d{{1,2}}[/.]\d{{1,2}}\b|{MONTH_RE}|\bmid \w+|\bend of\b", re.I)
HEADER = re.compile(r"#|(from|to|cc|date|subject|attendees|there|present)\s*:|(hi|hello|dear|best|thanks|regards)\b[^.]*$", re.I)


def unused_lines(meeting: dict, quotes: list[str], team: list[str]) -> list[dict]:
    """Lines no task, rule or fact was taken from: a person sees what the AI skipped.

    look = the line names a colleague and a date, so it could be a task that was missed.
    """
    used = [_flat(q).strip("-*• ") for q in quotes if q]
    names = {a for t in team for a in aliases(t)}
    out = []
    for line in map(_flat, meeting["notes"].splitlines()):
        bare = line.strip("-*• ")
        if len(bare.split()) < 4 or HEADER.match(line) or any(q in bare or bare in q for q in used):
            continue
        named = any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", bare) for a in names)
        out.append({"line": bare, "look": named and bool(DATE_LIKE.search(bare))})
    return out
