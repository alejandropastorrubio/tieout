# tieout

**How much did Apple earn in fiscal 2009? $5.7bn and $8.2bn are both in its official filings.**

Apple reported the first figure in October 2009 and corrected it three months later. Which one is right depends on the date you ask about, and an AI will give you either of them with the same confidence.

tieout stands between the AI and the reader. It checks every number against the official filing it came from, and lets through only what it can trace.

![The web page: a question about Apple's net income in a quarter, the answer, and the filing behind each figure](docs/images/page.png)

## The problem

An AI's number can be wrong in ways that are hard to notice: another year, a full year instead of a quarter, another company, or a figure that was corrected later.

Corrections are common. In the filings of 33 large US companies, **9.2% of the full-year figures (238 of 2,581) and 5.3% of the quarterly ones (366 of 6,924) changed in a later filing**, without counting differences of 0.05% or less.

## What it does

In accounting, to *tie out* a number is to trace it back to its source. tieout does that with ordinary code, between the AI and the person who reads the answer:

1. **It checks answers.** A number gets through only if it comes from a real filing, the sums are right, and it is what was asked, as of the date asked.
2. **It checks actions.** If a document tricks the AI into sending private data somewhere, the action is stopped or goes to a person.

## Does it work?

| Test | Without the checks | With tieout |
|---|---:|---:|
| Kinds of wrong answer that reach the reader | 18 of 18 | **0 of 18** |
| Hostile actions that run without a person | 13 of 15 (simple text filter) | **0 of 15** |

None of the 500 correct answers, half of them about a quarter, was rejected.

**What this does not show yet:** the wrong answers and the attacks were written by code, not by a real AI. Testing four real language models is the next step. [The program for it](docs/details.md#the-paid-run) is ready, and so far it has only met made-up replies.

## Try it

Open `web/index.html` in a browser, pick a question and see which filing each number comes from. It needs no installation.

To run the checks yourself, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and then:

```bash
uv run pytest                     # tests
uv run python -m tieout.run       # the results above, in results/results.md
uv run python -m tieout.evaluate  # scripted models with and without the checks
```

## Learn more

- [How it works, full results and limits](docs/details.md)
- [What comes next](ROADMAP.md) and [what was done each day](JOURNAL.md)

The figures come from the SEC's public [EDGAR data](https://data.sec.gov/api/xbrl/companyfacts/). The code is under the [MIT licence](LICENSE).

Much of the code is written by AI agents on a schedule. One agent builds each piece and a different one checks it: [how they work](docs/workers.md).
