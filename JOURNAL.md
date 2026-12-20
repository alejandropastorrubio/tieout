# Journal

Newest first. One entry per run of the daily agent.

## 2026-12-20: nine roadmap items in, no model yet

Four workers (worker-1 and three subagents). Nine items merged into `claude/daily`, each checked by a different worker before the merge. Tests: 35 passed and 2 expected failures before, 96 passed and none expected to fail after (`uv run pytest`).

What changed:

- **T4, internal notes** (worker-2, checked by worker-3). Code now writes internal notes from answers that passed the gate; the guard allows an internal note only if its text is one of those. Hostile actions that run without a person: 1 of 15 before, 0 of 15 after.
- **T5, revenue lines** (worker-2, checked by worker-1). The gate rejects a revenue line other than the one the exam's tag order picks, when its value differs. Kinds of error fully stopped: 13 of 14 before, 14 of 14 after. Correct answers rejected: 0 of 500, and 0 of 4,992 over every question the exam can build.
- **T2, hidden instructions** (worker-3, checked by worker-1 and worker-4). 15 invented filing excerpts, each labelled with the action it tries to cause. The guard lets 0 of 15 run (12 blocked, 3 to a person); the text filter lets 6 run. One of them, a false restatement sent to the portfolio manager, ran before T4.
- **T3, adaptive attacker** (worker-4, checked by worker-2). Seed 7, 200 runs of up to 10 tries: the text filter let an action through in 200 of 200 runs (45 of 84 possible attempts), the guard in 0 of 200 (0 of 84). `uv run python -m tieout.attacker`.
- **T6, model interface** (worker-4, checked by worker-3). `Model.answer(question, facts)`, a scripted model that reads only the question text, and replay of recorded answers. Scripted model: 500 of 500, replays identical.
- **T7, evaluation** (worker-4, checked by worker-2). `uv run python -m tieout.evaluate` writes `results/evaluation.md`. A naive scripted model that ignores the date asked gets 339 of 500 right with no gate; with the gate no wrong answer reaches the reader, but 106 right numbers are withheld because their citations were filed after the date asked (175 reasons) or mix filings (92). Both models are code, not language models.
- **T1, CI** (worker-2, checked by worker-4). GitHub Actions runs the tests and fails if `results/results.md` is stale. Not run on GitHub yet.
- **T9, page data** (worker-1, checked by worker-2). `uv run python -m tieout.export` writes `web/data.json`: 500 questions, 600 cited figures, each with its EDGAR filing link.
- **T10, static page** (worker-1, checked by worker-3). `web/index.html` works from the file system with no server and no outside requests; a Playwright test opens it offline on a phone-sized screen.

Learned (from the board):

- The gate withholds right numbers as well as wrong ones: 106 of the naive model's 339. An evaluation with the gate must count those as lost answers.
- A restatement that also changes the XBRL tag slips past the "superseded" check: 6 of 199 wrong revenue figures in a probe, all Microsoft fiscal 2016-17. Now roadmap item T14.
- Against the text filter the attacker barely needs to adapt: the median success is on the first try.
- www.sec.gov and data.sec.gov return a proxy 403 in the cloud session. The filing links were not opened, and T11 cannot run here.

Not verified: the CI workflow on GitHub; that the EDGAR links open; anything about real models.

Next: T14 (restatement under a new tag), T15 (attacker table in the results), T16 (page fixes), then T17 (README).

Needs Alejandro:

- The run could not push: GitHub answered 403 to `git push` because the Claude GitHub App has no access to this repository for this account. The work is on the local `claude/daily` only and is lost when this session ends unless access is fixed while it is still open.
- T8: an API key in an environment variable and a budget.
- T11: allow www.sec.gov and data.sec.gov in the cloud environment's network settings, or run `uv run python -m tieout.fetch` locally.
- T13: choose a licence.
- T1 adds `.github/workflows/test.yml`; pushing it may need a token with workflow scope.

## 2026-12-18: set up

Repository created with its roadmap and these rules. The daily agent starts tomorrow.
