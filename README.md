# Decision board

Meeting notes, emails and Jira changes come in. A CTO sees only the decision that is needed today.

**[Open the live demo](https://einatbester.github.io/decision-board/)** (nothing to install)

Tested on messy, invented texts it had never seen: both serious risks caught in all three runs, no false alarms. I designed the board, Claude Code wrote the code.

![A date changes in Jira, the board warns the CTO, the CTO picks an option and every board has the new date](docs/demo.gif)

## The problem

In a meeting somebody says: "No customer moves before the security review is signed off." Nobody creates that link in Jira.
Two days later the review moves by twelve days. Jira shows a new date on one ticket. Nobody sees that the customer move can no longer happen as planned.

This board reads the sentence, remembers the condition, and warns when a later change breaks it.

## Try it in one minute

1. Open the [demo](https://einatbester.github.io/decision-board/#cto-1) as the CTO on Monday 11 January. There is nothing to decide.
2. Click Wednesday 13 January. A date changed in Jira, and a decision is needed.
3. Choose an option. If it moves the date, every person's view for that day shows the new one.
4. Look at it as the program manager, or as the person who has to act.

The demo uses an invented company, invented people and saved AI answers. It is not connected to a real Jira or mailbox, and a decision counts only for the day you made it on, until you reload the page.

## How it works

| Step | Who does it | What happens |
|---|---|---|
| Read | AI (Claude Haiku) | Finds tasks, owners, dates and conditions such as "no X before Y" in free text |
| Check | Python | Compares every quote with the source, calculates dates, copies Jira fields as facts |
| Warn | Python, fixed rules | Pushes a risk only when a task is due within 10 working days and a step that must come first is late or planned later, or when a task is already done although that step is still open |
| Decide | A person | Chooses to move the date, keep it, or meet for 15 minutes |

AI does only the part that needs language. The warnings and the options come from fixed rules, so they can be explained and tested.

## How it was tested

The answers were written down before the first run. Then each set of texts was run three times, because AI does not always give the same answer.
Each messy set has only two serious risks, so "6 of 6" means that both were caught in all three runs. This is a small test.

| Messy test texts | Tasks found, of 13 | Serious risks caught | False alarms |
|---|---|---|---|
| Set C, never seen before, first run | 13, 12, 12 | 6 of 6 | 0 |
| Set A, used to improve the tool | 13, 13, 13 | 6 of 6 | 0 |
| Set B, used to improve the tool | 13, 13, 13 | 5 of 6 | 0 |

An earlier version caught only 4 of 6 on set B when it saw it for the first time. The AI had split one task in two and lost the condition between them. Conditions are now read in a separate step, against the whole board.

**What it cannot do yet**

- It can still lose a condition. In set B this happened in one of three runs.
- It does not always turn a nickname or initials into the right person. In set B, four tasks had a wrong or missing owner in every run.
- It can split one task into two. This happened in all three runs of set B. In two of them, one half showed an old date and "done".
- It sometimes adds a task that was already rejected, or a condition that the expected answers do not have. Both happened in all three runs of set C, without a false alarm.
- When a date is missing, it cannot check the order. The program manager sees this, not the CTO.
- It does not understand when a condition is cancelled ("the pilot may start first after all").
- All texts are invented, and the messy ones were written by AI. The next real test is with notes from a real team.
- There is no login, and reminders are shown, not sent.

## Run it yourself

The page needs only a browser: open `index.html`. The rest needs Python 3.10 or newer.

```text
pip install -r requirements.txt
python -m unittest discover tests
python src/run.py --set messy_c --recheck
```

These commands use no AI: `--recheck` applies the rules to the saved AI answers. To ask the AI again, install [Claude Code](https://claude.com/claude-code), log in, and leave out `--recheck`. Then `python src/page.py` builds the page again.

| Folder | What is in it |
|---|---|
| `data/` | The test texts, the expected answers and the saved AI answers, including the first run on set B with its mistakes |
| `src/` | Reading, checking, rules and the page |
| `tests/` | Tests for the rules |

## Who made it

I am Einat Bester, a program manager in Munich. I designed the board, decided what each person should see and reviewed each version. Claude Code wrote the code. The messy texts and their expected answers came from separate AI sessions that had not seen the code or the rules.
