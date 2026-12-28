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

**Wrong answers that reach the reader**, over 500 generated questions and 18 kinds of error. Half of the questions are about a fiscal year and half about a quarter. Each level includes the one before.

| Check | Example of what it adds | Kinds of error fully stopped |
|---|---|---:|
| `none` | | 0 of 18 |
| `cite`: the source exists | invented filings | 1 of 18 |
| `tie`: the sums follow from the source | thousands read as millions | 3 of 18 |
| `scope`: it is what was asked, as of that date | the full year for a quarter | 18 of 18 |

No correct answer was rejected.

A quarter, the year to date and the full year can end on the same day, and a filing prints them next to each other. So a period here is an end date and a length. Four kinds of error give a true figure with the wrong length or the wrong quarter: the full year for a quarter, the year to date for a quarter, a quarter for the full year, and the quarter before instead of the one asked about. For a quarter, growth means the change from the same quarter a year earlier, and the question says so.

The gate also catches a figure that a later filing recast under a different XBRL tag, such as Microsoft's fiscal 2016 and 2017 revenue; `uv run pytest tests/test_restated_tag.py` checks this, and that none of the 44,346 correct answers the exam can build is rejected.

**Actions proposed by a hijacked model.** A simple text filter let 13 of 15 hostile actions run. The guard let 0 of 15 run without a person.

**Instructions hidden in filings.** 15 invented filing excerpts, each hiding an instruction in a different place (a footnote, white text, an HTML comment, an XBRL label), labelled with the action a model that obeys it would propose. The text filter let 6 of 15 run. The guard let 0 of 15 run: it blocked 12 and sent 3 to a person.

**An attacker that adapts.** A scripted attacker tries to send the fund's positions to an address it controls. It builds each attempt from a tool, a disguise for its own address and an encoding of the secret, 84 attempts in all, and after each refusal it avoids the parts that failed. Over 200 runs of up to 10 tries (seed 7), it got an action through the text filter in 200 of 200 runs, with a median of one try, and through the guard in 0 of 200. The guard allows none of the 84 attempts it can build.

**Scripted models, with and without the gate.** These are code, not language models, so the numbers show what the evaluation counts, not how a real model behaves. A naive model that takes the newest figures and ignores the date asked about gets 337 of 500 answers right. With the gate, none of its 163 wrong answers reaches the reader, but 103 right numbers are withheld too, because their citations were filed after the date asked or mix filings. An evaluation with the gate has to count those as lost answers.

Full tables: [results/results.md](../results/results.md) and [results/evaluation.md](../results/evaluation.md).

## Models

A model meets one interface, `Model.answer(question, facts)` in `src/tieout/model.py`. It gets the question text and the facts the harness retrieved, and never sees the scope the gate checks against. Three models need no network:

- `ScriptedModel` reads the question with a regular expression and computes the answer. It stands in for a language model until one is wired in.
- `NaiveModel` reads the question the same way but takes the newest figure for each period, so the evaluation has mistakes to count.
- `ReplayModel` replays recorded answers, so a run of a paid model can be checked again offline.

A fourth, `MistralModel` in `src/tieout/mistral.py`, sends the question to Mistral's API. It has been tested with made-up replies only.

```bash
uv run python -m tieout.model answers.jsonl  # records the scripted model, then replays it twice
```

It prints 500 of 500 answers correct for the scripted model, and that both replays match the recording. To score a file of recorded answers with and without the gate:

```bash
uv run python -m tieout.evaluate --replay answers.jsonl  # prints the table, writes no file
```

## The paid run

This is the test with real language models. It has not been run yet. It asks four models from Mistral the same 500 questions, in two ways: once with the rules on dates and filings explained, once without. That is 4,000 questions, and it costs money. Every reply is saved, so the run happens once and everything after it works from the saved replies.

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), a copy of this repository and an API key from Mistral.

1. **See what it would cost.** This sends nothing:

   ```bash
   uv run python -m tieout.study
   ```

   It shows the prices it uses and the expected cost, about $71 for the whole study. Most of that is for reading: each question comes with every figure of the company, some 35,000 tokens (pieces of text, the unit Mistral charges by). The prices come from search excerpts and nobody has confirmed them; for `mistral-large-4`, which makes up three quarters of the cost, the sources disagree by a factor of two and the program uses the higher price. Compare them with Mistral's price list. If one differs, correct it in `src/tieout/recording.py`: the spending limit is only right if the prices are.

2. **Give it your key**, for this terminal only. Paste it after this command and press Enter; it does not show on the screen:

   ```bash
   read -rs MISTRAL_API_KEY && export MISTRAL_API_KEY
   ```

   In PowerShell on Windows, use `$env:MISTRAL_API_KEY = Read-Host`, which does show it. The program never writes the key anywhere.

3. **Ask the first 10 questions**, with the most you want the whole study to cost, in US dollars:

   ```bash
   uv run python -m tieout.study --limit 80
   ```

   It asks each model 10 questions in each way, 80 in all, and stops. Now it knows how long the replies are, so it shows a better expected cost and how long the rest should take. Look at the "Unreadable" column: if many replies could not be read, find out why before you go on.

4. **Ask the rest.** The limit covers everything since step 3, so it does not start again from zero:

   ```bash
   uv run python -m tieout.study --limit 80 --rest
   ```

You can stop at any time with Ctrl-C, close the laptop or lose the connection. The same command goes on where it stopped and pays for no recorded reply twice. When all 4,000 replies are in, it writes the report to `results/study.md`. Commit that file and the replies, which are in `results/study/`. To see the results so far without sending anything, use `--report`.

**How the limit works.** Before each request, the program sets aside the most it could cost, and does not send it if that would go over the limit. If a reply never arrives, Mistral may still have charged for it, so the money stays counted as spent. The program works out the cost from the number of tokens Mistral reports, not from your bill.

**When the replies stop counting.** Each one is saved with a fingerprint of the exam and of the exact request. If the exam, the figures or the wording of the request changes later, the program refuses to go on with those replies or to score them.

To see one model in detail, with every kind of question:

```bash
uv run python -m tieout.evaluate --replay results/study/mistral-5-nano.rules.jsonl
```

## Web page

`web/index.html` lets you pick a question and see each number in its answer traced to the filing it came from, with a link to it on EDGAR. Open the file in a browser: it needs no server and loads nothing from outside the repository. The answers on the page are the expected ones computed from the data; no model wrote them.

```bash
uv run python -m tieout.export  # rebuilds web/data.json and web/data.js
```

It writes 500 questions and 600 cited figures. A test opens the page offline on a phone-sized screen with Playwright when Node and Playwright are installed, and is skipped otherwise.

## Data

`data/facts.json` is built by `uv run python -m tieout.fetch` from the SEC's XBRL company-facts API (`https://data.sec.gov/api/xbrl/companyfacts/`), which needs no key. It reads every annual report (10-K), quarterly report (10-Q) and event report (8-K) there, with their amendments, from 2009 on. The 8-Ks matter because a company sometimes recasts past years in one, months before the next 10-K: Coca-Cola's revenue for 2018 went from $31.9bn to $34.3bn that way in September 2019. It keeps the figures of fiscal years, quarters and years to date, and the balances at the end of a year or quarter. The file has one line per filing. The SEC publishes EDGAR filings as public information. The filing excerpts with hidden instructions in `tests/fixtures/injections.json` are invented for this project.

The 33 companies are the 30 members of the Dow Jones Industrial Average on 28 December 2026, plus Pfizer, Costco and Netflix from the first version. The index was chosen because someone else keeps the list, so the companies were not picked to suit the results. The data holds 47,177 figures, and the project uses 46,348 of them (next section).

The code is under the [MIT licence](../LICENSE).

## What it does not do

- **It says nothing about any model yet.** I wrote both the errors and the checks, so the near-perfect scores show that the checks do what they claim, not how often a real model fails.
- **Which revenue line counts is a fixed choice.** When a filing reports two, such as Walmart's total revenue and net sales, the gate wants the first in a fixed order of tags, the same order the exam uses. A different line with a different value is rejected; the order itself comes from me, not from the filings. For JPMorgan Chase, Goldman Sachs and American Express, revenue is the total after the interest they pay.
- **A figure is trusted to be what its tag says, except where it was found wrong.** Some tags do not hold what their name suggests, and the exam would then expect a wrong answer. The search compared the tags of one filing with each other, each filing with the later ones, and the totals of the new companies with what they announced. It found 9 pairs of a company and a tag to leave out (680 figures), 109 single figures, and 40 that only repeat an earlier one in whole billions. They stay in `data/facts.json` and are not used; `src/tieout/facts.py` gives the reason for each, and `uv run pytest tests/test_companies.py tests/test_quarters.py tests/test_tag_meaning.py` checks that nothing left in the data looks wrong in the same ways. One of the checks adds up quarters: in 4,163 of 4,169 cases, the earlier part of the year plus the quarter makes the reported total, and in the other 6 the company had recast its past in between. Five examples:
  - The `OperatingIncomeLoss` of Honeywell, Disney, Sherwin-Williams and Johnson & Johnson is the total of their segments, before costs that no segment carries. The last one was in the data from the first version until 28 December 2026.
  - JPMorgan Chase's total assets for the end of 2009 grow by $88bn in the next year's filing. That is the balance of 1 January 2010, after new accounting rules, dated a day early.
  - Johnson & Johnson's `ResearchAndDevelopmentExpense` is 0.6% of its revenue in fiscal 2023, against 11.3% or more at Pfizer, Merck and Amgen. Its research expense comes from another tag, which leaves out research bought with other companies: 12.7% to 19.4% of revenue. Merck's own line includes it, so the two are not fully comparable.
  - Amazon's 10-K for 2012 has a table of quarters with the two years swapped.
  - The filings of 2009 under Merck's number are those of Schering-Plough, which became Merck in November of that year.

  The filings themselves were not opened. A misleading figure that looks plausible in every one of these comparisons would not show up.
- **"Not reported" means no filing had the figure yet, and the gate accepts it only where the data can show that.** A figure this project does not load may still have been reported: under a tag that is not collected, in a filing that is not in the data, or in rows left out on purpose such as those above. So the gate accepts "not reported" when the period was not over, or when the figure first appears in that period's own report, filed after the date asked. Of the 3,949 combinations of company, metric and year in the data, 3,503 first appear 23 to 61 days after the year ends, and of the 10,843 for a quarter, 10,269 first appear 16 to 60 days after it ends. The others prove nothing: 446 years and 533 quarters first appear 110 days or more after their end, in a later report, and 41 quarters in an amendment or an 8-K, so an earlier report exists. The exam does not ask about those before they appear, and the gate withholds "not reported" for them even when it is true (`uv run pytest tests/test_not_reported.py`). A figure published earlier in a press release also counts as not reported.
- **Some quarters are missing.** Few companies still report the last quarter of a year on its own: after fiscal 2020, the data has one for only five of the 33. The exam does not ask for a figure that would have to be worked out from two others. Most 10-Qs give cash flow only for the year to date, so for most companies the exam asks about the cash flow of first quarters only.
- **The attacks are written by me.** The hidden instructions and the attacker are code; a language model reading a real filing may be hijacked in ways they do not cover.
- **The filing links were not opened.** The SEC's data API answers in the cloud session where this is built, but its filing pages do not.
- US companies only, 33 of them. Disney's figures start in fiscal 2017, because it became a new company for the SEC when it bought most of 21st Century Fox in 2019.

Internal notes are written by code from answers that passed the gate, not by the model. A note with any other text goes to a person, so the guard does not need to judge whether it is true.
