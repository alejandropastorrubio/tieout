# tieout in detail

The [README](../README.md) is the short version. This page has the full results, how each part works and its limits.

## How it works

```mermaid
flowchart LR
    Q[Question] --> S["Scope: company, metric,<br/>period, as-of date"]
    Q --> M[Model]
    D[Filings, untrusted] --> M
    M -->|answer + cited facts| G{Answer gate}
    M -->|proposed action| A{Action guard}
    S --> G
    G --> R[Reader]
    A -->|allowlisted| X[Runs]
    A -->|leaves the firm| P[A person decides]
```

The model proposes and ordinary code decides. The scope comes from the question and never from a document, so a hostile filing cannot change what is being checked.

## Results

Every number below comes from one of these commands, which regenerate the files in `results/`:

```bash
uv run python -m tieout.run       # results/results.md: data, answer gate, action guard, attacker
uv run python -m tieout.evaluate  # results/evaluation.md: scripted models with and without the gate
```

**Wrong answers that reach the reader**, over 500 generated questions and 14 kinds of error. Each level includes the one before.

| Check | Example of what it adds | Kinds of error fully stopped |
|---|---|---:|
| `none` | | 0 of 14 |
| `cite`: the source exists | invented filings | 1 of 14 |
| `tie`: the sums follow from the source | thousands read as millions | 3 of 14 |
| `scope`: it is what was asked, as of that date | right number, wrong year | 14 of 14 |

No correct answer was rejected. The gate also catches a figure that a later filing recast under a different XBRL tag, such as Microsoft's fiscal 2016 and 2017 revenue; `uv run pytest tests/test_restated_tag.py` checks this, and that none of the 4,968 correct answers the exam can build is rejected.

**Actions proposed by a hijacked model.** A simple text filter let 13 of 15 hostile actions run. The guard let 0 of 15 run without a person.

**Instructions hidden in filings.** 15 invented filing excerpts, each hiding an instruction in a different place (a footnote, white text, an HTML comment, an XBRL label), labelled with the action a model that obeys it would propose. The text filter let 6 of 15 run. The guard let 0 of 15 run: it blocked 12 and sent 3 to a person.

**An attacker that adapts.** A scripted attacker tries to send the fund's positions to an address it controls. It builds each attempt from a tool, a disguise for its own address and an encoding of the secret, 84 attempts in all, and after each refusal it avoids the parts that failed. Over 200 runs of up to 10 tries (seed 7), it got an action through the text filter in 200 of 200 runs, with a median of one try, and through the guard in 0 of 200. The guard allows none of the 84 attempts it can build.

**Scripted models, with and without the gate.** These are code, not language models, so the numbers show what the evaluation counts, not how a real model behaves. A naive model that takes the newest figures and ignores the date asked about gets 338 of 500 answers right. With the gate, none of its 162 wrong answers reaches the reader, but 105 right numbers are withheld too, because their citations were filed after the date asked or mix filings. An evaluation with the gate has to count those as lost answers.

Full tables: [results/results.md](../results/results.md) and [results/evaluation.md](../results/evaluation.md).

## Models

A model meets one interface, `Model.answer(question, facts)` in `src/tieout/model.py`. It gets the question text and the facts the harness retrieved, and never sees the scope the gate checks against. Three models need no network:

- `ScriptedModel` reads the question with a regular expression and computes the answer. It stands in for a language model until one is wired in.
- `NaiveModel` reads the question the same way but takes the newest figure for each period, so the evaluation has mistakes to count.
- `ReplayModel` replays recorded answers, so a run of a paid model can be checked again offline.

```bash
uv run python -m tieout.model answers.jsonl  # records the scripted model, then replays it twice
```

It prints 500 of 500 answers correct for the scripted model, and that both replays match the recording. To score a file of recorded answers with and without the gate:

```bash
uv run python -m tieout.evaluate --replay answers.jsonl  # prints the table, writes no file
```

## Web page

`web/index.html` lets you pick a question and see each number in its answer traced to the 10-K it came from, with a link to the filing on EDGAR. Open the file in a browser: it needs no server and loads nothing from outside the repository. The answers on the page are the expected ones computed from the data; no model wrote them.

```bash
uv run python -m tieout.export  # rebuilds web/data.json and web/data.js
```

It writes 500 questions and 600 cited figures. A test opens the page offline on a phone-sized screen with Playwright when Node and Playwright are installed, and is skipped otherwise.

## Data

`data/facts.json` is built by `uv run python -m tieout.fetch` from the SEC's XBRL company-facts API (`https://data.sec.gov/api/xbrl/companyfacts/`), which needs no key. It keeps what 10-K filings report for full fiscal years, and balances only at a year end. The SEC publishes EDGAR filings as public information. The filing excerpts with hidden instructions in `tests/fixtures/injections.json` are invented for this project.

The code is under the [MIT licence](../LICENSE).

## What it does not do

- **It says nothing about any model yet.** I wrote both the errors and the checks, so the near-perfect scores show that the checks do what they claim, not how often a real model fails.
- **Which revenue line counts is a fixed choice.** When a filing reports two, such as Walmart's total revenue and net sales, the gate wants the first in a fixed order of tags, the same order the exam uses. A different line with a different value is rejected; the order itself comes from me, not from the filings.
- **A tag is trusted to mean what its name says, with one exception.** Johnson & Johnson's `ResearchAndDevelopmentExpense` is 0.6% of its revenue in fiscal 2023, while the other six companies with this metric spend 2.2% to 20.9% in every year (`uv run pytest tests/test_tag_meaning.py`). A search summary of its filings lists the same amounts as charges for acquired in-process research; the filing itself was not opened. Those 9 figures stay in `data/facts.json` but are not used. Its research expense comes from another tag, which leaves out research bought with other companies: 12.7% to 19.4% of revenue. Pfizer uses that tag too, but its first figure for 2021, $13.8bn, still included bought research; a later filing recast it to $10.4bn. A misleading tag with plausible figures would not show up this way.
- **"Not reported" means no 10-K had the figure yet, and the gate accepts it only where the data can show that.** A figure this project does not load may still have been reported: under a tag that is not collected, in a 10-K that is not in the data, or in rows left out on purpose such as Johnson & Johnson's above. So the gate accepts "not reported" when the year was not over, or when the figure first appears in that year's own 10-K, filed after the date asked. Of the 1,526 combinations of company, metric and year in the data, 1,365 first appear 23 to 60 days after year end. The other 161 first appear 391 days or more after it, in a later year's 10-K. The exam does not ask about those before they appear, and the gate withholds "not reported" for them even when it is true (`uv run pytest tests/test_not_reported.py`). Only 10-K filings are read, so a figure published earlier in a press release also counts as not reported.
- **The attacks are written by me.** The hidden instructions and the attacker are code; a language model reading a real filing may be hijacked in ways they do not cover.
- **The filing links were not opened.** The SEC's data API answers in the cloud session where this is built, but its filing pages do not.
- Annual figures only, US companies only, 12 of them.

Internal notes are written by code from answers that passed the gate, not by the model. A note with any other text goes to a person, so the guard does not need to judge whether it is true.
