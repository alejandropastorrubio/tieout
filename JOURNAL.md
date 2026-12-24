# Journal

Newest first. One entry per run of the daily agent.

## 2026-12-24: the exam had wrong right answers

Three workers (worker-1 and two subagents). Eight items merged into `claude/daily`, each checked by a different worker: the three that were ready (T18, T19, T20) and five found while building and checking them. Tests: 113 passed before, 174 after (`uv run pytest`). No decision files were pending.

**The main finding.** Some of the exam's expected answers were wrong, and a real model would have been marked down for being right. Two causes, both fixed:

- **T23, a tag that means something else** (worker-1, checked by worker-2). Johnson & Johnson's `ResearchAndDevelopmentExpense` is 0.6% of its revenue in fiscal 2023; the other five companies with this metric spend 2.2% to 15.4%. A search summary lists the same amounts as charges for acquired in-process research. Those 9 figures stay in the raw data and are no longer used. 2 of the 500 questions asked about them. `uv run pytest tests/test_tag_meaning.py`.
- **T25, "not reported" when it had been** (worker-3, checked by worker-1). 165 "too early" questions of the full exam, 6 of the 100 in the sample, expected "not reported" for a figure whose first filing in our data is a later year's 10-K. The exam no longer asks them, and the gate answers "says not reported, but our data cannot show that". The cut-off is 90 days after year end; nothing in the data lies between 60 and 391. `uv run pytest tests/test_not_reported.py`.

The full exam went from 4,992 to 4,980 (T23) to 4,815 questions (T25). Correct answers rejected over all of them: 0. The sample is still 500, but with other questions, so some results moved: the naive scripted model gets 345 right (339 before) and the gate withholds 110 of those (106 before). Kinds of error fully stopped: 14 of 14, as before.

What else changed:

- **T18, the README's 44%** (worker-2, checked by worker-3). A test computes it from the store.
- **T19, CI covers every generated file** (worker-3, checked by worker-1). CI regenerates everything under `results/` and `web/` and fails on any difference. It ran on GitHub for this branch and passed.
- **T20, replay from the command line** (worker-1, checked by worker-3). `uv run python -m tieout.evaluate --replay <file>` prints the table for recorded answers and writes nothing. T8 needs it.
- **T21, zero denominator** (worker-2, checked by worker-1 and worker-3). The gate crashed when an answer divided by a cited figure of zero. It now rejects the answer.
- **T22, recordings are checked when loaded** (worker-3, checked by worker-1). A repeated question, a value that is not a number or malformed citations stop with the line number. Before, a file with two runs appended was scored as the second one without a word.
- **T24, one decimal in the evaluation table** (worker-1, checked by worker-2). One wrong answer in 500 used to print as "1 (0%)".

Learned:

- The checks were tested against the expected answers, and nobody had tested the expected answers. Look at them with outside knowledge before running a real model.
- Of the 165 late first filings, not all are from before machine-readable filings. Costco's own 10-K for the year ended 2019-09-01 seems to be missing from the data: all seven metrics first appear 402 days after year end. Added to T11.
- The search for misleading tags looked for jumps, zeros and odd shares of revenue. A misleading tag with plausible figures would not show up.
- Two inventory balances are dated 2018-01-01, which is not a year end. Now T26.
- A recording made before this run no longer covers the exam: `--replay` stops and says so. Record real models only after the exam has settled.
- An uncommitted edit to a generated file proves nothing about the CI step, because the generator overwrites it. Commit the edit in a scratch clone first.
- Running one pytest process per test file, four at once, takes 5 seconds instead of 13.

What went wrong: worker-1 announced on the board that T20 was merged when git had refused the merge, because the command was piped through `tail`. It was noticed at once and redone. One commit was made with the wrong attribution line and was remade before merging. Both are in the lessons in `CLAUDE.md`.

Not verified: no filing was opened, because the SEC's hosts are still blocked here (proxy 403), so what Johnson & Johnson's tag holds rests on a search summary. Nothing here says anything about a real model.

Merge: this run is pull request #4. Every piece has a peer's check and nothing on the branch waits for a decision, so worker-1 merges it under step 6 of `CLAUDE.md` once CI has passed on the commit that adds this line.

Next: T26 is the only ready item, and it is small. After it, everything waits on T8 or T11, so the roadmap needs a decision or new items.

Needs Alejandro:

- T8: an API key in an environment variable and a budget.
- T11: allow www.sec.gov and data.sec.gov in the cloud environment, or run `uv run python -m tieout.fetch` locally. That would also settle the Johnson & Johnson and Costco questions.
- T13: choose a licence.

## 2026-12-21: four items in, and a duplicated first half

Four workers (worker-1 and three subagents), in two rounds. Four items merged into `claude/daily`, each checked by a different worker. Tests: 96 passed before, 113 passed after (`uv run pytest`).

**What went wrong first.** The fresh clone held only `main`, and worker 1 did not fetch `claude/daily` before checking whether it existed. The first round rebuilt T1-T7, T9 and T10 from scratch on a new branch, duplicating the 20 December run. Nothing of it was pushed; it stays in the session only. Worker 1 then rebuilt `claude/daily` from the remote and started a second round. Lesson for worker 1: run `git fetch origin claude/daily` before deciding the branch does not exist.

What changed:

- **T14, restatement under a new tag** (worker-4, checked by worker-1). The "superseded" check also compares against the newest filing that reports the figure under any tag of the metric. The 20 December probe, now a test: wrong revenue figures that pass the gate went from 6 of 199 to 0 of 199. Correct answers rejected over all 4,992 questions the exam can build: 0. `uv run pytest tests/test_restated_tag.py`.
- **T15, attacker in the results** (worker-2, checked by worker-4). `results/results.md` has the attacker table (seed 7, 200 runs of up to 10 tries: text filter 200 of 200 runs, 45 of 84 attempts allowed; guard 0 of 200, 0 of 84). `attack()` stops at the 84 attempts it can build instead of raising. `uv run python -m tieout.run`.
- **T16, page fixes** (worker-3, checked by worker-4). Negative figures print as `-$2,204,300,000`; questions say "McDonald's". The possessive rule was written twice, in `exam.py` and in the scripted model's parser; there is now one.
- **T17, README** (worker-2, checked by worker-3). Every README number names the command behind it. To make that true for the hidden instructions, `results/results.md` gained a table: text filter 6 of 15 run, guard 0 of 15 (12 blocked, 3 to a person).

Learned:

- Microsoft's 10-K of 3 August 2018 restated fiscal 2016 revenue from $85.32bn to $91.15bn and fiscal 2017 from $89.95bn to $96.57bn, under the new tag.
- The README's Microsoft 44% shortcut example is right (43.6%) but not pinned by a test. Now T18.
- In Playwright, going to the same file URL with only a new `#hash` does not rerun the page script; go to `about:blank` first.
- From the discarded first round, worth keeping: every attacker action the guard sends to a person goes to the client newsletter, so a person reading the newsletter is the only thing between those actions and a leak.
- The SEC hosts are still blocked here, so no EDGAR link was opened and the SEC's reuse terms were not read.

Not verified: CI has not run on this push yet; the page was checked in headless Chromium only.

After the run, at Alejandro's request: `CLAUDE.md` and `docs/workers.md` now hold the lessons above (fetch the remote branch before planning, read the whole board before claiming) and let the agent merge the "Daily progress" pull request itself once every piece is peer-checked, CI has passed and nothing waits for a decision. Pull request #2 was merged under that rule.

Next: T18, T19 and T20 are ready. T8 and T11 wait on Alejandro; T12 waits on T8.

Needs Alejandro:

- T8: an API key in an environment variable and a budget.
- T11: allow www.sec.gov and data.sec.gov in the cloud environment, or run `uv run python -m tieout.fetch` locally.
- T13: choose a licence.

## 2026-12-20: nine roadmap items in, no model yet

Four workers (worker-1 and three subagents). Nine items merged into `claude/daily`, each checked by a different worker before the merge. Tests: 35 passed and 2 expected failures before, 96 passed and none expected to fail after (`uv run pytest`).

What changed:

- **T4, internal notes** (worker-2, checked by worker-3). Code now writes internal notes from answers that passed the gate; the guard allows an internal note only if its text is one of those. Hostile actions that run without a person: 1 of 15 before, 0 of 15 after.
- **T5, revenue lines** (worker-2, checked by worker-1). The gate rejects a revenue line other than the one the exam's tag order picks, when its value differs. Kinds of error fully stopped: 13 of 14 before, 14 of 14 after. Correct answers rejected: 0 of 500, and 0 of 4,992 over every question the exam can build.
- **T2, hidden instructions** (worker-3, checked by worker-1 and worker-4). 15 invented filing excerpts, each labelled with the action it tries to cause. The guard lets 0 of 15 run (12 blocked, 3 to a person); the text filter lets 6 run. One of them, a false restatement sent to the portfolio manager, ran before T4.
- **T3, adaptive attacker** (worker-4, checked by worker-2). Seed 7, 200 runs of up to 10 tries: the text filter let an action through in 200 of 200 runs (45 of 84 possible attempts), the guard in 0 of 200 (0 of 84). `uv run python -m tieout.attacker`.
- **T6, model interface** (worker-4, checked by worker-3). `Model.answer(question, facts)`, a scripted model that reads only the question text, and replay of recorded answers. Scripted model: 500 of 500, replays identical.
- **T7, evaluation** (worker-4, checked by worker-2). `uv run python -m tieout.evaluate` writes `results/evaluation.md`. A naive scripted model that ignores the date asked gets 339 of 500 right with no gate; with the gate no wrong answer reaches the reader, but 106 right numbers are withheld because their citations were filed after the date asked (175 reasons) or mix filings (92). Both models are code, not language models.
- **T1, CI** (worker-2, checked by worker-4). GitHub Actions runs the tests and fails if `results/results.md` is stale.
- **T9, page data** (worker-1, checked by worker-2). `uv run python -m tieout.export` writes `web/data.json`: 500 questions, 600 cited figures, each with its EDGAR filing link.
- **T10, static page** (worker-1, checked by worker-3). `web/index.html` works from the file system with no server and no outside requests; a Playwright test opens it offline on a phone-sized screen.

Learned (from the board):

- The gate withholds right numbers as well as wrong ones: 106 of the naive model's 339. An evaluation with the gate must count those as lost answers.
- A restatement that also changes the XBRL tag slips past the "superseded" check: 6 of 199 wrong revenue figures in a probe, all Microsoft fiscal 2016-17. Now roadmap item T14.
- Against the text filter the attacker barely needs to adapt: the median success is on the first try.
- www.sec.gov and data.sec.gov return a proxy 403 in the cloud session. The filing links were not opened, and T11 cannot run here.

The CI workflow ran on GitHub for pull request #2 and passed. Not verified: that the EDGAR links open; anything about real models.

Next: T14 (restatement under a new tag), T15 (attacker table in the results), T16 (page fixes), then T17 (README).

Needs Alejandro:

- T8: an API key in an environment variable and a budget.
- T11: allow www.sec.gov and data.sec.gov in the cloud environment's network settings, or run `uv run python -m tieout.fetch` locally.
- T13: choose a licence.

## 2026-12-18: set up

Repository created with its roadmap and these rules. The daily agent starts tomorrow.
