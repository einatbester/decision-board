"""Test only step 3: does the AI find the facts for a decision? Each case is one risk with the messages about it.

  python src/run_facts.py              10 cases, 3 runs (needs Claude Code, logged in)
  python src/run_facts.py --recheck    no AI: check the saved answers again
"""
import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor

from board import ROOT, team_list
from decision import FactExtract, check_facts, extract_facts
from llm import claude_caller

DIR = ROOT / "data" / "decision_facts"
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def money(text):
    if not text:
        return None
    low = text.lower()
    if m := re.search(r"\d[\d.,]*", low):
        n = float(re.sub(r"[.,](?=\d{3}\b)", "", m[0].rstrip(".,")).replace(",", "."))
        return n * 1000 if re.search(r"\d\s?k\b|thousand", low) else n
    m = re.search(r"(\w+) (thousand|hundred)", low)
    return WORDS.get(m[1], 0) * {"thousand": 1000, "hundred": 100}[m[2]] if m else None


def setup(case):
    board = {x["key"]: {**x, "status": "open"} for x in [case["waiting"], *case["missing"]]}
    pushed = [{"waits": case["waiting"]["key"], "first": m["key"]} for m in case["missing"]]
    meetings = [{"name": s["kind"], "date": s["date"], "kind": s["kind"], "notes": s["text"], "tickets": {}} for s in case["sources"]]
    team = sorted({*team_list(meetings), *(r["owner"] for r in board.values() if r["owner"])})
    return board, pushed, meetings, team


def check(case, raw):
    board, pushed, meetings, _ = setup(case)
    facts, problems = check_facts(FactExtract.model_validate(raw), meetings, pushed, board)
    want, w = case["expected"], case["waiting"]["key"]
    show = {f"finish {k}": (f["until"] is not None, f["until"], money(f["cost"]), f["answer_by"]) for k, f in facts["finish"].items()}
    show |= {"promise": (f["exists"], f["until"], money(f["cost"])) for f in facts["promise"].values()}
    show["expect"] = w in facts["expect"]
    key = {f"finish {f['step']}": (f["possible"], f["date"], f["cost"], f["answer_by"]) for f in want["faster"]}
    key |= {"promise": (p["exists"], p["date"], p["amount"]) for p in want["promises"]}
    key["expect"] = want["affected"]
    wrong = {k: {"got": show.get(k), "expected": key.get(k)} for k in {*show, *key} if show.get(k) != key.get(k)}
    return {"wrong": wrong, "for_a_person": problems}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--recheck", action="store_true")
    a = ap.parse_args()
    cases, path = json.loads((DIR / "cases.json").read_text(encoding="utf-8")), DIR / "runs.json"
    if a.recheck:
        runs = json.loads(path.read_text(encoding="utf-8"))
    else:
        call = claude_caller("haiku", FactExtract)

        def ask(job):
            board, pushed, meetings, team = setup(job[1])
            return extract_facts(call, meetings, board, pushed, team).model_dump()
        jobs = [(n, c) for n in range(a.runs) for c in cases]
        with ThreadPoolExecutor(6) as pool:
            answers = list(pool.map(ask, jobs))
        runs = [{"run": n + 1, "case": c["id"], "answer": x} for (n, c), x in zip(jobs, answers)]
    by_id = {c["id"]: c for c in cases}
    for r in runs:
        r |= check(by_id[r["case"]], r["answer"])
    path.write_text(json.dumps(runs, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in runs:
        if r["wrong"] or r["for_a_person"]:
            print(r["run"], r["case"], r["wrong"], r["for_a_person"])
    print(f"{sum(not r['wrong'] for r in runs)} of {len(runs)} cases completely right")


if __name__ == "__main__":
    main()
