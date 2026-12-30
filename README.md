# Decision board

Meeting notes, emails and Jira changes come in. A CTO sees only the decision that is needed, with what each option costs and what it breaks.

**[Open the live demo](https://einatbester.github.io/decision-board/)** (nothing to install)

Tested on messy, invented texts it had never seen: both serious risks caught in all three runs, once two days late, no false alarms. I designed the board, Claude Code wrote the code.

![The CTO sees three options with their consequences and picks one. The program manager then sees what to do next](docs/demo.gif)

## The problem

In a meeting somebody says: "No customer moves before the security review is signed off." Nobody creates that link in Jira.
Two days later the review moves by twelve days. Jira shows a new date on one ticket. Nobody sees that the customer move can no longer happen as planned.

This board reads the sentence, remembers the condition, and warns when a later change breaks it.

## Try it in one minute

1. Open the [demo](https://einatbester.github.io/decision-board/#cto-3) as the CTO on Wednesday 13 January. A date changed in Jira. The CTO only sees that a decision is coming.
2. View it as the program manager. The board says who to ask, and what: the earliest date, the cost, and any promise to a customer.
3. Go back to the CTO and click Thursday 14 January. The answers are in: three options, what each one means for customers, agreements, cost and our own rule, and the catch.
4. Choose one. Then look at it as the program manager, and click the next days to see what follows from your choice.

The demo uses an invented company, invented people and saved AI answers. It is not connected to a real Jira or mailbox. Your decision is kept until you reload the page.

## How it works

| Step | Who does it | What happens |
|---|---|---|
| Read | AI (Claude Haiku) | Finds tasks, owners, dates and conditions such as "no X before Y" in free text |
| Check | Python | Compares every quote with the source, calculates dates, copies Jira fields as facts |
| Warn | Python, fixed rules | Finds a risk when a task is due within 10 working days and a step that must come first is late or planned later, or when a task is already done although that step is still open |
| Ask | Python writes the questions, a person asks | The program manager gets the open questions. The CTO only sees that a decision is coming |
| Collect | AI, then Python | AI finds the answers in new messages, each with a quote. An amount or date without a matching quote is not used |
| Compare | Python, fixed rules | Builds the options and recommends the one that keeps both our own rule and the promise. If the answers do not come, the CTO still gets the decision on the last possible day, with what is not known |
| Decide | A person | Chooses an option, or asks for 15 minutes to talk first |

AI does only the part that needs language. The warnings and the options come from fixed rules, so they can be explained and tested.

**What if the AI misses a line?** After each meeting note or email, the program manager can open the lines the AI did not use, except very short ones. If the AI used only part of a line, the rest of it is not shown there yet. A line with both a person and a date also appears in the next steps, with the question "Did the AI miss this line?" A rule whose task is not on the board is kept and shown too, until somebody says which task has to wait.

## How it was tested

The answers were written down before the first run. Then each set of texts was run three times, because AI does not always give the same answer.
Each messy set has only two serious risks, so "6 of 6" means that both were caught in all three runs. This is a small test.

| Messy test texts | Tasks found | Serious risks caught | False alarms |
|---|---|---|---|
| Set D, never seen before, first run | 14, 14, 14 of 14 | 6 of 6, one of them two days late | 0 |
| Set C, repeated after a fix | 12, 12, 12 of 13 | 6 of 6 | 0 |
| Set A, used to improve the tool | 13, 13, 13 of 13 | 6 of 6 | 0 |
| Set B, used to improve the tool | 13, 13, 13 of 13 | 6 of 6, after the three failures below | 0 |

The facts for a decision (finish date, cost, promise) have their own test: 10 cases it had never seen, three times each. In the first run 24 of 30 answers were completely right. After a fix for quotes that run over two lines it is 26 of 30. No wrong amount or finish date was shown as a fact. In one case, in all three runs, the AI took a date that partners had been told as a firm promise. The expected answer was no promise.

**What went wrong before**

- The first version caught only 4 of 6 risks on set B. The AI had split one task in two and lost the condition between them. Conditions are now read in a separate step, against the whole board.
- The second version caught 5 of 6. I read the raw notes next to the board and found a task the AI had left out in one run. The rule about it was thrown away with it, so there was no warning. Now the rule is kept, and the program manager is asked about it.
- The third version caught 5 of 6 again. The AI understood the rule one text later and quoted the old text. Python compared the quote only with the newest text and threw a correct rule away. Now it compares with all earlier texts too.

**What it cannot do yet**

- It can miss a task, a date or a condition. In set C the same task was missing in every run, and in one run a task had the wrong owner and date. In set D one missing date made a warning two days late.
- It does not always turn a nickname or initials into the right person. In set B, four tasks had a wrong or missing owner in every run.
- It can split one task into two, or add a task that was already rejected.
- When a date is missing, it cannot check the order. It asks the program manager to get the date, and marks the initiative as at risk.
- It does not understand when a condition is cancelled ("the pilot may start first after all").
- All texts are invented, and the messy ones were written by AI. The next real test is with notes from a real team.
- It knows only what somebody wrote. A promise that nobody mentions is not in the decision.
- The text of notes and emails goes to Claude. Names, email addresses and phone numbers that simple rules can find are replaced first, but the rules do not find everything. Check this before using real notes.
- There is no login, and reminders are shown, not sent.

## Run it yourself

The page needs only a browser: open `index.html`. The rest needs Python 3.10 or newer.

```text
pip install -r requirements.txt
python -m unittest discover tests
python src/run.py --set messy_d --recheck
python src/run_facts.py --recheck
```

These commands use no AI: `--recheck` applies the rules to the saved AI answers. To ask the AI again, install [Claude Code](https://claude.com/claude-code), log in, and leave out `--recheck`. Then `python src/page.py` builds the page again.

| Folder | What is in it |
|---|---|
| `data/` | The test texts, the expected answers and the saved AI answers, including earlier runs with their mistakes |
| `src/` | Reading, checking, rules and the page |
| `tests/` | Tests for the rules |

## Who made it

I am Einat Bester, a program manager in Munich. I designed the board, decided what each person should see and reviewed each version. Claude Code wrote the code. The messy texts, the decision cases and their expected answers came from separate AI sessions that had not seen the code or the rules.
