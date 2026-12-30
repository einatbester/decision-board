"""Run the board on a set of sources several times and score it against the answer key.

  python src/run.py                      the demo story, 3 runs (needs Claude Code, logged in)
  python src/run.py --set messy_c        another set
  python src/run.py --set messy_c --recheck    no AI: apply the current rules to the saved AI answers
Every run is saved in data/<set>/runs/, with failed checks and wrong answers. Then: python src/page.py
"""
import argparse
import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from board import (DEFAULT_SET, ROOT, LinkExtract, MeetingExtract, add_conditions, dependencies, extract, extract_links,
                   judge, load_meetings, merge, team_list, unused_lines)
from decision import FactExtract, build_decisions, check_facts, extract_facts
from llm import claude_caller



def one_run(call_items, call_links, call_facts, data_set: str = DEFAULT_SET, saved: list[dict] | None = None) -> list[dict]:
    """saved = the states of an earlier run: use its AI answers again and only redo the Python part."""
    board, loose, states, meetings = {}, [], [], load_meetings(data_set)
    team = team_list(meetings)
    for i, m in enumerate(meetings):
        items = (MeetingExtract.model_validate(saved[i]["raw_answer"]) if saved
                 else extract(call_items, m, board, team))
        raw = items.model_dump()
        problems = merge(board, m, items, team)
        links = LinkExtract.model_validate(saved[i]["raw_links"]) if saved else extract_links(call_links, m, board, team, loose)
        problems += add_conditions(board, m, links, loose, meetings[:i])
        found = judge(board, m["date"])
        if saved:
            raw_facts = FactExtract.model_validate(saved[i].get("raw_facts") or NO_FACTS)
        else:
            raw_facts = (extract_facts(call_facts, meetings[:i + 1], board, found["pushed"], team) if found["pushed"]
                         else FactExtract.model_validate(NO_FACTS))
        raw_facts_saved = raw_facts.model_dump()
        facts, unclear = check_facts(raw_facts, meetings[:i + 1], found["pushed"], board)
        quotes = [it.quote for it in items.items] + [c.quote for c in links.conditions] + [
            f["quote"] for part in facts.values() for f in part.values()]
        states.append({"meeting": m, "raw_answer": raw, "raw_links": links.model_dump(), "raw_facts": raw_facts_saved,
                       "problems": problems + unclear, "board": copy.deepcopy(board), "loose": copy.deepcopy(loose),
                       "facts": facts, "unused": [] if m["kind"] == "Jira" else unused_lines(m, quotes, team),
                       "decisions": build_decisions(board, found["pushed"], facts, m["date"]), **found})
    return states


NO_FACTS = {"finishes": [], "promises": [], "expects": []}


def score(states: list[dict], data_set: str = DEFAULT_SET) -> dict:
    key = json.loads((ROOT / "data" / data_set / "answer_key.json").read_text(encoding="utf-8"))
    board, names, main, wrong = states[-1]["board"], {}, {}, []
    anchors = {w["id"]: re.compile(w.get("anchor") or "|".join(re.escape(" ".join(p.split())) for p in w["phrases"]))
               for w in key["items"]}
    for k, r in board.items():  # each board item belongs to the expected item it shares most quotes with
        text = [" ".join(p["quote"].split()) for p in r["proof"]]
        hits = {i: sum(bool(rx.search(q)) for q in text) for i, rx in anchors.items()}
        best = max(hits, key=hits.get)
        if hits[best]:
            names[k] = best
            if best not in main or len(r["proof"]) > len(board[main[best]]["proof"]):
                main[best] = k
    for want in key["items"]:
        if want["id"] in main:
            r = board[main[want["id"]]]
            wrong += [f"{want['id']}: {f} is {r[f]}, should be {want[f]}"
                      for f in ("owner", "due", "status", "initiative") if r[f] != want[f]]

    def pairs(ps):  # an item that the AI split in two counts once, a link between its own parts not at all
        return sorted({(names.get(a, a), names.get(b, b)) for a, b in ps if names.get(a, a) != names.get(b, b)})

    links = [list(x) for x in pairs((k, d["key"]) for k, r in board.items() for d in dependencies(r))]
    pushed = [pairs((p["waits"], p["first"]) for p in s["pushed"]) for s in states]
    want_push = [[tuple(x) for x in after] for after in key["pushed_after_each_meeting"]]
    got_push = [[tuple(x) for x in after] for after in pushed]
    decision = {}
    if want_d := key.get("decision"):  # the one decision of the demo story, after the answers came in
        got = next((d for d in states[want_d["after"] - 1]["decisions"] if names.get(d["item"]) == want_d["item"]), None)
        got = got and {"ready": got["ready"], "recommended": got["recommended"], "decide_by": got["decide_by"],
                       "options": {o["id"]: o["new"] for o in got["options"]}, "cost": {o["id"]: "".join(re.findall(r"\d+", o["cost"])) for o in got["options"]}}
        decision = {"decision": "ok" if got == want_d["expected"] else got}
    return {**decision, "push_missed": [f"meeting {i}: {x}" for i, (w, g) in enumerate(zip(want_push, got_push), 1)
                            for x in w if x not in g],
            "push_false": [f"meeting {i}: {x}" for i, (w, g) in enumerate(zip(want_push, got_push), 1)
                           for x in g if x not in w],
            "fields_checked": 4 * len(main), "expected": len(key["items"]), "found": len(main),
            "missed": [w["id"] for w in key["items"] if w["id"] not in main],
            "extra": [board[k]["title"] for k in board if k not in names],
            "split": [board[k]["title"] for k in names if main[names[k]] != k], "wrong_fields": wrong,
            "links_ok": links == sorted(key["links"]), "links": links,
            "push_ok": [sorted(x) for x in got_push] == [sorted(x) for x in want_push], "pushed": pushed}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--set", default=DEFAULT_SET, help="folder in data/")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--recheck", action="store_true", help="no AI call: apply the current rules to the saved answers")
    a = ap.parse_args()
    runs_dir = ROOT / "data" / a.set / "runs"
    if a.recheck:
        for p in sorted(runs_dir.glob("*.json")):
            run = json.loads(p.read_text(encoding="utf-8"))
            run["states"] = one_run(None, None, None, a.set, run["states"])
            run["score"] = score(run["states"], a.set)
            p.write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
            print(p.name, {k: v for k, v in run["score"].items() if k not in ("links", "pushed")},
                  [x for s in run["states"] for x in s["problems"]])
        return
    label, calls = a.model, [claude_caller(a.model, m) for m in (MeetingExtract, LinkExtract, FactExtract)]
    runs_dir.mkdir(parents=True, exist_ok=True)
    # runs do not depend on each other, so they go side by side
    with ThreadPoolExecutor(a.runs) as pool:
        results = list(pool.map(lambda _: one_run(*calls, a.set), range(a.runs)))
    for n, states in enumerate(results, 1):
        s = score(states, a.set)
        (runs_dir / f"{label}_{n}.json").write_text(json.dumps(
            {"model": label, "run": n, "when": datetime.now().isoformat(timespec="minutes"), "score": s,
             "states": states}, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"run {n}: found {s['found']}/{s['expected']} missed {s['missed']} | extra {s['extra']} | split {s['split']}\n"
              f"  fields wrong {len(s['wrong_fields'])}/{s['fields_checked']}: {s['wrong_fields']}\n"
              f"  links ok {s['links_ok']} {'' if s['links_ok'] else s['links']}\n"
              f"  push missed {s['push_missed']} | push false {s['push_false']}\n"
              f"  decision {s.get('decision', 'not in the answer key')}\n"
              f"  to check by a person: {[p for st in states for p in st['problems']]}")


if __name__ == "__main__":
    main()
