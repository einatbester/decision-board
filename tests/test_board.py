"""Rules of the CTO board, without any AI call. Run: python tests/test_board.py"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from board import LinkExtract, MeetingExtract, add_conditions, business_days_before, decisions, find_person, judge, mask, merge, resolve_date, ticket_line  # noqa: E402

MON = date(2027, 1, 11)
NOTES = ("Attendees: Mira Vogt, Daniel Kruse\n- We move on 20 January. Daniel Kruse owns this.\n"
         "- No move before the review. The review is on 15 January and Mira owns it.\n- The review moves to 27 January.")


def item(key, quote, date_text=None, owner=None, status="open", deps=()):
    return {"key": key, "title": key, "initiative": "cloud_move", "owner": owner, "date_text": date_text,
            "status": status, "quote": quote, "deps": deps}


def add(board, *items, day="2027-01-11", notes=NOTES, tickets=None, links=()):
    source = {"name": "Test", "date": day, "notes": notes, "tickets": tickets or {}}
    clean = [{k: v for k, v in i.items() if k != "deps"} for i in items]
    problems = merge(board, source, MeetingExtract(items=clean), ["Daniel Kruse", "Mira Vogt"])
    links = [*links, *({"waiting": i["key"], "first": [k], "quote": q} for i in items for k, q in i["deps"])]
    return problems + add_conditions(board, source, LinkExtract(conditions=links))


def two_items(review="15 January"):
    b = {}
    add(b, item("move", "We move on 20 January.", "20 January", "Daniel Kruse",
                deps=[("review", "No move before the review.")]),
        item("review", "The review is on 15 January and Mira owns it.", "15 January", "Mira"))
    if review != "15 January":
        add(b, item("review", "The review moves to 27 January.", review), day="2027-01-13")
    return b


class Dates(unittest.TestCase):
    def test_words(self):
        for words, want in {"20 January": date(2027, 1, 20), "by Thursday": date(2027, 1, 14),
                            "Monday": date(2027, 1, 18), "today": MON, "tomorrow": date(2027, 1, 12)}.items():
            self.assertEqual(resolve_date(words, MON), want, words)

    def test_how_people_really_write(self):
        fri = date(2027, 2, 19)
        for words, want in {"Fri 26 Feb": date(2027, 2, 26), "26th": date(2027, 2, 26), "5/3": date(2027, 3, 5),
                            "next fri": date(2027, 2, 26), "end of next week": date(2027, 2, 26),
                            "end of this week (19th)": fri, "Monday the 22nd": date(2027, 2, 22), "the 3rd": date(2027, 3, 3),
                            "March 5th": date(2027, 3, 5), "end of March": date(2027, 3, 31),
                            "2027-03-01": date(2027, 3, 1), "tues": date(2027, 2, 23)}.items():
            self.assertEqual(resolve_date(words, fri), want, words)
        self.assertEqual(resolve_date("3rd", date(2026, 12, 30)), date(2027, 1, 3))

    def test_weekday_that_does_not_fit_is_not_guessed(self):
        self.assertIsNone(resolve_date("Friday 25 February", MON))

    def test_unclear_is_not_guessed(self):
        for words in ("soon", "next Friday", "31 February", "in spring", "22 January to 5 February"):
            self.assertIsNone(resolve_date(words, MON), words)

    def test_year_change(self):
        self.assertEqual(resolve_date("5 January", date(2026, 12, 30)), date(2027, 1, 5))

    def test_business_days_before_skips_weekend(self):
        self.assertEqual(business_days_before(date(2027, 1, 19), 2), date(2027, 1, 15))


class People(unittest.TestCase):
    TEAM = ["Lena Hoffmann", "Tom Okafor", "Tom Berg"]

    def test_short_names(self):
        for short in ("Lena", "LH", "Lena H", "Hoffmann"):
            self.assertEqual(find_person(short, self.TEAM), "Lena Hoffmann")
        self.assertIsNone(find_person("Tom", self.TEAM))  # two Toms: do not guess

    def test_short_names_are_masked(self):
        text, names = mask("- LH asks Lena, TO is out", self.TEAM)
        self.assertNotRegex(text, "LH|Lena|TO")
        self.assertEqual(set(names.values()), {"LH", "Lena", "TO"})


class Board(unittest.TestCase):
    def test_right_order_is_not_pushed(self):
        self.assertEqual(judge(two_items(), "2027-01-11")["pushed"], [])

    def test_moved_review_is_pushed(self):
        b = two_items("27 January")
        r = judge(b, "2027-01-13")
        self.assertEqual([(p["waits"], p["first"], p["gap_days"], p["decide_by"]) for p in r["pushed"]],
                         [("move", "review", 7, "2027-01-18")])
        self.assertEqual(b["review"]["moved_from"], "2027-01-15")
        self.assertEqual(b["review"]["owner"], "Mira Vogt")
        self.assertEqual(r["initiatives"]["cloud_move"], "blocked")

    def test_finished_review_is_not_pushed(self):
        b = two_items("27 January")
        b["review"]["status"] = "done"
        self.assertEqual(judge(b, "2027-01-13")["pushed"], [])

    def test_far_away_conflict_is_only_watched(self):
        r = judge(two_items("27 January"), "2026-12-01")
        self.assertEqual((r["pushed"], len(r["watch"])), ([], 1))

    def test_slip_nobody_waits_for_is_not_pushed(self):
        b = {}
        add(b, item("review", "The review is on 15 January and Mira owns it.", "15 January", "Mira"))
        add(b, item("review", "The review moves to 27 January.", "27 January"), day="2027-01-13")
        self.assertEqual(judge(b, "2027-01-13")["pushed"], [])

    def test_invented_quote_owner_and_date_are_stopped(self):
        b = {}
        self.assertEqual(len(add(b, item("x", "We buy a boat."))), 1)
        self.assertEqual(b, {})
        self.assertEqual(len(add(b, item("move", "We move on 20 January.", "21 January", "Bob"))), 2)
        self.assertEqual((b["move"]["owner"], b["move"]["due"]), (None, None))

    def test_done_before_its_prerequisite_is_pushed(self):
        b = two_items()
        b["move"]["status"] = "done"
        self.assertEqual([p["kind"] for p in judge(b, "2027-01-13")["pushed"]], ["done_early"])

    def test_late_prerequisite_is_pushed(self):
        self.assertEqual([p["kind"] for p in judge(two_items(), "2027-01-18")["pushed"]], ["first_is_late"])

    def test_same_day_is_watched(self):
        b = two_items()
        b["review"]["due"] = b["move"]["due"]
        r = judge(b, "2027-01-13")
        self.assertEqual((r["pushed"], len(r["watch"])), ([], 1))

    def test_unclear_new_date_does_not_keep_the_old_one_silently(self):
        b = two_items()
        add(b, item("review", "The review moves to 27 January.", "two weeks later"), day="2027-01-13")
        r = judge(b, "2027-01-13")
        self.assertEqual((r["pushed"], {w["key"] for w in r["watch"]}), ([], {"move", "review"}))

    def test_date_one_line_above_counts_but_not_further_away(self):
        chat = "DK: beta goes out Monday the 18th\nL: ok, we do it\nG: fine\nG: lunch on the 20th"
        for words, want in (("Monday the 18th", "2027-01-18"), ("the 20th", None)):
            b = {}
            add(b, item("beta", "L: ok, we do it", words), notes=chat)
            self.assertEqual(b["beta"]["due"], want)

    def test_owner_from_another_line_is_stopped(self):
        b = {}
        self.assertEqual(len(add(b, item("move", "We move on 20 January.", "20 January", "Mira Vogt"))), 1)
        self.assertIsNone(b["move"]["owner"])

    def test_task_created_later_joins_the_old_condition(self):
        """The mistake from messy set B: the test is done, fixing its findings is a new task and is late."""
        b = two_items()
        b["review"]["status"] = "done"
        add(b, item("fixes", "The review moves to 27 January.", "27 January"), day="2027-01-13",
            links=[{"waiting": "move", "first": ["review", "fixes"], "quote": "No move before the review."}])
        self.assertEqual([p["first"] for p in judge(b, "2027-01-13")["pushed"]], ["fixes"])

    def test_rule_without_a_task_is_kept_shown_and_joins_later(self):
        b, loose, quote = {}, [], "No move before the review."
        src = {"name": "Test", "date": "2027-01-11", "notes": NOTES, "tickets": {}}
        merge(b, src, MeetingExtract(items=[{k: v for k, v in item("review", "The review moves to 27 January.", "27 January").items() if k != "deps"}]), [])
        rule = lambda w: LinkExtract(conditions=[{"waiting": w, "first": ["review"], "quote": quote}])
        self.assertIn("Rule without a task", " ".join(add_conditions(b, src, rule(None), loose)))
        later = {"name": "Later", "date": "2027-01-13", "notes": "- We move on 20 January.", "tickets": {}}
        self.assertIn("Rule without a task", " ".join(add_conditions(b, later, LinkExtract(conditions=[]), loose)))
        merge(b, later, MeetingExtract(items=[{k: v for k, v in item("move", "We move on 20 January.", "20 January").items() if k != "deps"}]), [])
        self.assertEqual(add_conditions(b, later, rule("move"), loose), [])
        self.assertEqual((loose, len(judge(b, "2027-01-13")["pushed"])), ([], 1))

    def test_jira_fields_win_over_the_ai(self):
        t = {"id": "SEC-1", "summary": "Review", "assignee": "Mira Vogt", "due": "2027-01-27", "status": "Done",
             "blocked_by": [], "comment": None}
        b = two_items()
        add(b, item("review", "SEC-1 Review", "1 May", "Bob"), day="2027-01-13", notes=ticket_line(t), tickets={"SEC-1": t})
        self.assertEqual((b["review"]["owner"], b["review"]["due"], b["review"]["status"]), ("Mira Vogt", "2027-01-27", "done"))
        t["status"] = "In progress"  # next export: the same ticket finds its item, even if the AI picks another key
        add(b, item("something-new", "SEC-1 Review"), day="2027-01-14", notes=ticket_line(t), tickets={"SEC-1": t})
        self.assertEqual((set(b), b["review"]["status"]), ({"move", "review"}, "open"))

    def test_almost_right_quote_becomes_the_real_line(self):
        b = {}
        self.assertEqual(add(b, item("move", "We move on the 20 January. Daniel Kruse owns this")), [])
        self.assertEqual(b["move"]["proof"][0]["quote"], "We move on 20 January. Daniel Kruse owns this.")

    def test_invented_condition_is_stopped(self):
        b = two_items()
        n = len(b["review"]["conditions"])
        self.assertEqual(len(add(b, links=[{"waiting": "review", "first": ["move"], "quote": "Review after the move."}])), 1)
        self.assertEqual(len(b["review"]["conditions"]), n)

    def test_options_for_a_long_and_a_short_gap(self):
        b = two_items("27 January")
        d = decisions(b, judge(b, "2027-01-13")["pushed"], "2027-01-13")[0]
        self.assertEqual((d["suggested"], d["move_to"], d["ready_by"]), ("move", "2027-01-28", "2027-01-19"))
        b["review"]["due"] = "2027-01-22"  # Friday: the next working day is Monday
        d = decisions(b, judge(b, "2027-01-13")["pushed"], "2027-01-13")[0]
        self.assertEqual((d["suggested"], d["move_to"]), ("meet", "2027-01-25"))

    def test_late_step_without_a_new_date_gives_no_invented_date(self):
        b = two_items()
        d = decisions(b, judge(b, "2027-01-18")["pushed"], "2027-01-18")[0]
        self.assertEqual((d["suggested"], d["move_to"], d["no_new_date"]), ("meet", None, ["review"]))

    def test_done_keeps_the_deadline(self):
        b = two_items()
        add(b, item("move", "We move on 20 January.", "today", status="done"))
        self.assertEqual((b["move"]["status"], b["move"]["due"]), ("done", "2027-01-20"))


if __name__ == "__main__":
    unittest.main()
