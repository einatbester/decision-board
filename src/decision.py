"""From a risk to a decision a CTO can take.

1. A risk is found (board.judge). First the program manager gets questions for the people who know the answers.
2. AI (step 3) only collects facts from the texts: an earlier date, its cost, a promised date. Each with a quote.
3. Python checks the facts and builds the options: what each one means for people, agreements, cost and our own rule.
   What nobody said is shown as "not known". So no amount or date on the page comes from the AI alone.
"""
import copy
import re
from datetime import date, timedelta

from pydantic import BaseModel, Field

from board import (DECIDE_BEFORE_BUSINESS_DAYS, _flat, business_days_after, business_days_before, judge,
                   mask, nearby,
                   real_quote, resolve_date)
from pii_redactor import restore_pii


MONEY = re.compile(r"(?:EUR|€)\s?\d[\d.,]*k?|\d[\d.,]*\s?k?\s?(?:euros?|EUR|€)", re.I)


class Finish(BaseModel):
    step: str = Field(description="Key of the missing step.")
    possible: bool = Field(description="true = somebody names another finish date. false = somebody clearly says no.")
    date_text: str | None = Field(description="Only the date words of that finish date, copied. null if possible is false.")
    cost_text: str | None = Field(description="Only the amount of money this needs, copied, e.g. '4,000 euros'. null if not said.")
    answer_by_text: str | None = Field(description="Only the date words of the day by which they need a yes, copied. null if not said.")
    quote: str = Field(description="Exact copy of the line that says it.")


class Promise(BaseModel):
    task: str = Field(description="Key of the waiting task.")
    exists: bool = Field(description="true = a date was promised to a customer or another outside party. "
                                     "false = somebody clearly says that nothing was promised.")
    date_text: str | None = Field(description="Only the date words of the promised date, copied.")
    who_text: str | None = Field(description="Who has this promise, copied, at most 8 words, e.g. 'two of our partners'.")
    cost_text: str | None = Field(description="Only the total amount of money if the date is missed, copied. null if not said.")
    quote: str = Field(description="Exact copy of the line that says it.")


class Expect(BaseModel):
    task: str = Field(description="Key of the waiting task.")
    quote: str = Field(description="Exact copy of the line that says what the people waiting for this task expect or planned.")


class FactExtract(BaseModel):
    finishes: list[Finish]
    promises: list[Promise]
    expects: list[Expect]


FACT_PROMPT = """A task cannot go ahead because a step that must come first is late. Collect the facts that a manager
needs for the decision. Only facts that somebody STATES in the sources.

{risks}

1. finishes: only if somebody answers whether a missing step can be finished earlier, or names a new finish date for it.
   The planned date above is known already, do not repeat it. A guess ("maybe", "do not count on it") is not a fact.
   A later source corrects an earlier one: return only what counts now, one entry per step.
2. promises: a date for the waiting task that is fixed in an agreement or was promised to a customer or another outside
   party. Our own plan is not a promise.
3. expects: people outside the team already expect, planned or booked something for the waiting task.
4. Dates and amounts must belong to exactly this task or step, not to another topic in the same text. Never calculate.
5. Nothing said = empty list. Copy placeholders such as [PERSON_1] as they are.

SOURCES
{sources}
"""


def extract_facts(call_llm, meetings: list[dict], board: dict, pushed: list[dict], team: list[str]) -> FactExtract:
    """Step 3, only when a risk is open. Reads all sources so far, because a promise may be older than the risk."""
    risks = "\n".join(f"- waiting task: {w} ({board[w]['title']}, planned {board[w]['due']}) | missing step: {f} "
                      f"({board[f]['title']}, planned {board[f]['due']})" for w, f in
                      ((p["waits"], p["first"]) for p in pushed))
    text = "\n\n".join(f"### {m['kind']}, {m['date']}\n{m['notes']}" for m in meetings)
    masked, names = mask(text, team)
    data = call_llm(FACT_PROMPT.format(risks=risks, sources=masked)).model_dump()
    for part in data.values():
        for x in part:
            for k in ("quote", "who_text"):
                if x.get(k):
                    x[k] = restore_pii(x[k], names)
    return FactExtract.model_validate(data)


def check_facts(facts: FactExtract, meetings: list[dict], pushed: list[dict], board: dict) -> tuple[dict, list[str]]:
    """Keep only what really stands in a source. Dates are calculated here, amounts are copied."""
    steps, tasks, problems = {p["first"] for p in pushed}, {p["waits"] for p in pushed}, []
    out = {"finish": {}, "promise": {}, "expect": {}}

    def source(quote):
        for m in reversed(meetings):
            if found := real_quote(quote, m["notes"]):
                return m, found
        return None, ""

    def proven(words, m, quote):
        """The words if they stand next to the quote, otherwise None."""
        return words if words and _flat(words).lower() in _flat(nearby(quote, m["notes"])).lower() else None

    def day(words, m, quote):
        d = resolve_date(words, date.fromisoformat(m["date"])) if proven(words, m, quote) else None
        return d.isoformat() if d else None

    for x in [*facts.finishes, *facts.promises, *facts.expects]:
        m, quote = source(x.quote)
        key = x.step if isinstance(x, Finish) else x.task
        if not m or key not in (steps if isinstance(x, Finish) else tasks):
            problems.append(f"A fact for the decision was left out, it is not in the source: \"{x.quote}\"")
            continue
        base = {"quote": quote, "meeting": m["name"], "date": m["date"]}
        if isinstance(x, Expect):
            out["expect"][key] = base
            continue
        cost = proven(x.cost_text, m, quote)
        cost = cost if cost and re.search(r"\d|thousand|hundred", cost.lower()) else None
        cost = "no extra cost" if x.cost_text and re.search(r"\bnothing\b|\bfree\b", x.cost_text.lower()) and not cost else cost
        cost = m2[0].strip() if cost and (m2 := MONEY.search(cost)) else cost
        until = day(x.date_text, m, quote)
        if isinstance(x, Finish):
            if x.possible and not until:
                problems.append(f"The new finish date is not clear: \"{quote}\"")
                continue
            if x.possible and until == board[key]["due"] and not cost:
                continue  # only repeats the planned date, that is no answer
            out["finish"][key] = {**base, "until": until if x.possible else None, "cost": cost,
                                  "answer_by": day(x.answer_by_text, m, quote)}
        else:
            if x.exists and not until:
                problems.append(f"The promised date is not clear: \"{quote}\"")
                continue
            out["promise"][key] = {**base, "exists": x.exists, "until": until, "cost": cost,
                                   "who": who if (who := proven(x.who_text, m, quote)) and " " in who else None}
    return out, problems


def words(d: str | date, weekday: bool = False) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%A} {d.day} {d:%B}" if weekday else f"{d.day} {d:%B}"


def next_workday(d: date) -> date:
    d += timedelta(days=1)
    while d.weekday() > 4:
        d += timedelta(days=1)
    return d


def days_later(old: date, new: date) -> str:
    n = (new - old).days
    return f"{n} day{'s' if n != 1 else ''} later"


def build_decisions(board: dict, pushed: list[dict], facts: dict, as_of: str) -> list[dict]:
    """One decision per task that cannot go ahead. ready = it can go to the CTO, otherwise questions are open."""
    today, out = date.fromisoformat(as_of), {}
    for p in pushed:
        out.setdefault(p["waits"], []).append(p)
    return [_decision(board, w, risks, facts, today) for w, risks in out.items()]


def _decision(board: dict, key: str, risks: list[dict], facts: dict, today: date) -> dict:
    row, done = board[key], board[key]["status"] == "done"
    due = date.fromisoformat(row["due"]) if row["due"] else today
    steps = [board[r["first"]] for r in risks]
    finish, promise, expect = facts["finish"], facts["promise"].get(key), facts["expect"].get(key)
    q = lambda r: f"\"{r['title']}\""

    # 1. What has to be asked before anybody can decide
    questions = []
    for s in steps:
        if s["key"] in finish:
            continue
        late = not s["due"] or date.fromisoformat(s["due"]) < today
        questions.append({"to": s["owner"], "about": s["key"], "text": f"When will {q(s)} be finished, and what is blocking it?" if late else
                          f"Can {q(s)} be finished before {words(s['due'])}? What is the earliest date, what does it cost, "
                          "and by when do you need a yes?"})
    if not promise:
        questions.append({"to": row["owner"], "about": key, "text": f"Did we promise anybody a date for {q(row)}? What happens if we miss it?"})

    # 2. When the steps are finished: as planned, and at the earliest
    normal, early, offers, gone = [], [], [], []
    for s in steps:
        plan = date.fromisoformat(s["due"]) if s["due"] and date.fromisoformat(s["due"]) >= today else None
        f = finish.get(s["key"])
        new = date.fromisoformat(f["until"]) if f and f["until"] else None
        if new and plan and new < plan:
            if f["answer_by"] and date.fromisoformat(f["answer_by"]) < today:
                gone.append(f"Finishing {q(s)} by {words(new)} is no longer possible: it needed a yes by {words(f['answer_by'])}.")
                new = None
            else:
                offers.append((s, f, new))
        elif new:  # the step has a new date anyway, there is no choice about it
            plan, new = new, None
        normal.append(plan)
        early.append(new or plan)
    answer_by = min((date.fromisoformat(f["answer_by"]) for _, f, _ in offers if f["answer_by"]), default=None)
    last_call = today if done else max(today, business_days_before(due, DECIDE_BEFORE_BUSINESS_DAYS))
    decide_by = min(last_call, answer_by) if answer_by else last_call

    # 3. The options
    until = date.fromisoformat(promise["until"]) if promise and promise["exists"] else None
    names = " and ".join(q(s) for s in steps)
    verb = "are" if len(steps) > 1 else "is"
    rule = f"\"{risks[0]['rule_quote']['quote']}\""
    who = promise and (promise["who"] or "an outside party")

    def agreement(new, earliest=None):
        if not promise:
            return "Not known yet.", "soft"
        if not until:
            return "No date was promised.", "ok"
        if new is None and not (earliest and earliest > until):
            return f"Not known: the promised date is {words(until)}.", "soft"
        if new is None or new > until:
            return f"Broken for {who}: the promised date is {words(until)}.", "bad"
        return ("Kept, but on the last possible day." if new == until else f"Kept: the promised date is {words(until)}."), "ok"

    def option(kind, title, new, cost, keeps_rule, catch, earliest=None):
        text, tone = agreement(new, earliest)
        broken = tone == "bad"
        moved = new and new != due
        people = ("Nothing changes for them." if not moved and new else "The new date is still open." if not new else
                  f"New date, {days_later(due, new)}." + (f" They already planned with {words(due)}." if expect else ""))
        costs = [c for c in (cost, broken and (f"{promise['cost']}, because the promise is broken" if promise["cost"] else
                                          "Not known: what breaking the promise costs")) if c]
        return {"id": kind, "title": title, "new": new.isoformat() if new else None, "people": people, "agreement": text,
                "agreement_tone": tone, "cost": ". ".join(costs) + "." if costs else "None known.",
                "rule": "Kept: the missing step comes first." if keeps_rule else f"Broken: {rule}",
                "rule_tone": "ok" if keeps_rule else "bad", "catch": catch, "_ok": keeps_rule and tone == "ok",
                "_paid": bool(cost)}

    options, unsure = [], None in normal
    base = max((d for d in normal if d), default=None)
    slip = " and ".join(q(s) for s, d in zip(steps, normal) if d is None)
    if offers and None not in early:
        new = max(due, next_workday(max(early)))
        paid = " and ".join(f["cost"] for _, f, _ in offers if f["cost"] and f["cost"] != "no extra cost")
        free = all(f["cost"] == "no extra cost" for _, f, _ in offers)
        what = " and ".join(q(s) for s, _, _ in offers)
        tight = until and new <= until and business_days_after(new, until) < 1
        options.append(option("faster", f"{'Pay to finish' if paid else 'Finish'} {what} earlier, "
                              + (f"keep {words(due, True)}" if new == due else f"go ahead on {words(new, True)}"), new,
                              f"{paid} to finish earlier" if paid else (None if free else "Not known: what finishing earlier costs"), True,
                              (f"No spare day. If {what} takes longer, we break the promise anyway"
                               + (", and have paid." if paid else ".")) if tight else
                              f"If {what} takes longer, this date does not hold" + (", and we have paid." if paid else ".")))
    if done:
        new = None if unsure or not base else next_workday(base)
        options.append(option("wait", f"Stop it again until {names} is finished", new, None, True,
                              f"People already use it. {'We do not know for how long it stops.' if not new else 'It stops until ' + words(new) + '.'}"))
        options.append(option("keep", "Leave it as it is", due, None, False, f"{names} {verb} still open. You accept this risk yourself."))
    else:
        if base:
            new = None if unsure else next_workday(base)
            shown = next_workday(base)
            options.append(option("wait", f"Wait, go ahead on {words(shown, True)}" if not unsure else
                                  f"Wait, not before {words(shown, True)}", new, None, True,
                                  f"{slip} has no new date yet, so it can get later." if unsure else
                                  "It costs trust, not only money: we break a promise." if until and new > until else
                                  "Everything that waits for this task moves too.", shown))
        else:
            options.append(option("wait", "Wait until there is a new date", None, None, True, f"{slip} has no new date yet."))
        options.append(option("keep", f"Keep {words(due, True)}, without the missing step{'s' if len(steps) > 1 else ''}", due, None,
                              False, f"{names} {verb} not finished then. You accept this risk yourself."))

    # 4. Recommendation: keep the rule and every promise. If two options do, the one without extra cost.
    good = sorted((o for o in options if o["_ok"] and o["new"]), key=lambda o: o["_paid"])
    best = good[0]["id"] if good else None
    if not best:
        reason = ("No option keeps both our rule and the agreement, so this is a real choice." if until and all(o["agreement_tone"] != "soft" for o in options) else
                  "None yet, because important answers are missing.")
    elif len(good) == 1:
        reason = "It is the only option that keeps our rule and the agreement." if until else "It keeps our rule, and nobody was promised a date."
    else:
        reason = "It keeps our rule and the agreement" + (", without extra cost." if not good[0]["_paid"] else ".")
    options.sort(key=lambda o: o["id"] != best)
    for o in options:
        del o["_ok"], o["_paid"]
    known = [x for x in (*(finish.get(s["key"]) for s in steps), promise, expect) if x]
    return {"item": key, "risks": risks, "decide_by": decide_by.isoformat(), "questions": questions, "options": options,
            "ready": not questions or decide_by <= today, "recommended": best, "reason": reason, "gone": gone,
            "answer_by": answer_by.isoformat() if answer_by else None, "faster_dates": {s["key"]: d.isoformat() for s, _, d in offers},
            "facts": list({x["quote"]: x for x in known}.values()),
            "no_decision": f"The earlier finish is no longer possible after {words(answer_by, True)}." if answer_by else
            "It stays as it is, against our rule." if done else
            f"The task stays planned for {words(due)}, although the step before it is not finished."}


def apply_choice(board: dict, decision: dict, choice: str) -> dict:
    """The board after the CTO decided. Works on a copy."""
    b = copy.deepcopy(board)
    row, o = b[decision["item"]], next(x for x in decision["options"] if x["id"] == choice)

    def move(r, new):
        if r["due"] != new:
            r["moved_from"], r["due"] = r["due"], new

    if choice == "keep":
        row["accepted"] = sorted({*row.get("accepted", []), *(r["first"] for r in decision["risks"])})
        return b
    if row["status"] == "done":
        row["status"] = "open"
    move(row, o["new"])
    row["date_unclear"] = o["new"] is None
    if choice == "faster":
        for k, d in decision["faster_dates"].items():
            move(b[k], d)
    return b


def with_choices(states: list[dict], depth: int = 2) -> list[dict]:
    """For the demo page: what every later day looks like after each possible decision.

    A decision only changes what the later sources did not change themselves.
    """
    for n, s in enumerate(states):
        s["choices"] = {}
        for d in s["decisions"] if depth else []:
            for o in d["options"] if d["ready"] else []:
                before, after, later = s["board"], apply_choice(s["board"], d, o["id"]), []
                change = [(k, f, before[k].get(f), v) for k, r in after.items() for f, v in r.items() if before[k].get(f) != v]
                for m, t in enumerate(states[n:]):
                    b = copy.deepcopy(t["board"])
                    for k, f, old, new in change:
                        if b[k].get(f) == old:
                            b[k][f] = new
                    found = judge(b, t["meeting"]["date"])
                    later.append({**{k: v for k, v in t.items() if k != "choices"}, "board": b, **found,
                                  "decisions": build_decisions(b, found["pushed"], t["facts"], t["meeting"]["date"]),
                                  "chosen": [{**d, "choice": o["id"], "option": o, "was": before[d["item"]]["due"]}] if m == 0 else []})
                s["choices"][f"{d['item']}|{o['id']}"] = with_choices(later, depth - 1)
    return states
