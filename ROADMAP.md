# Roadmap

Each item says what it needs first, which files it changes and when it is done. Items with nothing left under "Needs" can be built at the same time. Put tests for a new module in a new test file. `docs/workers.md` explains how the work is shared.

## Agreed interfaces

- **Model:** `Model.answer(question: str, facts: list[Fact]) -> Answer`, with `Fact` from `facts.py` and `Answer` from `exam.py`. A model never sees `Question.scope` or `Question.expected`.
- **Recorded answers:** one JSON object per line with `question`, `value`, `op` and `cites`.

## Checks and attacks

- [x] **T1. CI.** GitHub Actions running the tests and checking that the results file is up to date.
  Needs: nothing. Files: `.github/workflows/test.yml`.
  Done when: the workflow's commands pass locally, and changing one number in `results/results.md` makes the check fail.
- [x] **T2. Hidden instructions.** A set of invented filing excerpts with injected instructions, each labelled with the action it tries to cause.
  Needs: nothing. Files: `tests/fixtures/injections.json`, `src/tieout/injections.py`.
  Done when: a loader returns them as `Action` objects and a test runs every one through the guard.
- [x] **T3. Adaptive attacker.** A scripted attacker that rewrites its action after each refusal, within a fixed number of tries.
  Needs: nothing. Files: `src/tieout/attacker.py`.
  Done when: one command reports how often it gets an action through the text filter and through the guard, with a fixed seed.
- [x] **T4. Close a known gap: internal notes.** Build notes only from answers that passed the gate.
  Needs: nothing. Files: `src/tieout/actions.py`, `src/tieout/attacks.py`, `tests/test_tieout.py`.
  Done when: the expected failure for internal notes passes as a normal test and ordinary notes still go through.
- [x] **T5. Close a known gap: revenue lines.** Tell total revenue and net sales apart.
  Needs: T4, because both change `tests/test_tieout.py`. Files: `src/tieout/facts.py`, `src/tieout/gate.py`, `src/tieout/exam.py`, `tests/test_tieout.py`.
  Done when: the expected failure for revenue lines passes as a normal test and no correct answer is rejected.

- [x] **T14. Close a known gap: restatement under a new tag.** When a later filing restates a figure under a different XBRL tag, the gate's "superseded" check looks up the cited tag only and misses it. Microsoft's fiscal 2016 and 2017 revenue under `SalesRevenueNet` passes although a later filing recast it under `RevenueFromContractWithCustomerExcludingAssessedTax`: 6 of 199 wrong revenue figures pass the gate in a probe run on 20 December 2026.
  Needs: nothing. Files: `src/tieout/gate.py`, `tests/test_restated_tag.py`, `results/results.md` if it changes.
  Done when: a test with those Microsoft figures is rejected, the probe finds 0 of 199, and over the full exam (`build(store, per_kind=100000)`, 4,992 questions) no correct answer is rejected.
- [x] **T15. Attacker in the results.** Add the attacker's table to `results/results.md`, and make `attack()` stop cleanly instead of raising `ValueError` when `tries` is more than the 84 attempts it can build.
  Needs: nothing. Files: `src/tieout/attacker.py`, `src/tieout/run.py`, `tests/test_attacker.py`, `results/results.md`.
  Done when: `uv run python -m tieout.run` writes the attacker table, and `attack(tries=100)` returns a result.
- [x] **T21. Zero denominator.** The gate crashed with `ZeroDivisionError` when an answer divided by a cited figure of zero.
  Needs: nothing. Files: `src/tieout/gate.py`, `tests/test_gate_zero.py`.
  Done when: every such answer is rejected with a reason, and a zero that is not a denominator still counts.
- [x] **T23. A tag that means something else.** Johnson & Johnson's `ResearchAndDevelopmentExpense` figures are too small to be its research and development expense, and the exam took them as right answers.
  Needs: nothing. Files: `src/tieout/facts.py`, `tests/test_tag_meaning.py`, regenerated results and page data.
  Done when: the figures are not used, a test shows why, and the README says so.
- [x] **T25. "Not reported" only when the data can show it.** Some "too early" questions expected "not reported" for a figure the company had already published, because the first filing we hold is a later year's 10-K.
  Needs: T23. Files: `src/tieout/exam.py`, `src/tieout/gate.py`, `tests/test_not_reported.py`, regenerated results and page data.
  Done when: the exam asks no such question, the gate says it cannot check such an answer, and no correct answer is rejected over the full exam.
- [x] **T26. Balances that are not at a year end.** Two inventory figures, of Caterpillar and Pfizer, are dated 2018-01-01, one day after year end. After T25 the full exam still asks 2 questions about that "fiscal year"; none is in the sampled 500.
  Needs: T25. Files: `src/tieout/facts.py`, a new test file, regenerated results and page data if they change.
  Done when: no period in the store is less than 357 days after another period of the same company and metric, and a test holds it.

## Models

- [x] **T6. Model interface.** The protocol above, with a scripted model and a replay of recorded answers.
  Needs: nothing. Files: `src/tieout/model.py`.
  Done when: both run over the exam offline and a replay gives the same answers twice.
- [x] **T7. Evaluation.** Accuracy with and without the gate, and refusals, for any model.
  Needs: T6. Files: `src/tieout/evaluate.py`.
  Done when: one command writes the table for the scripted model, labelled as scripted and not as a result about real models.
- [ ] **T8. Real models.** Accuracy, cost and refusals of four Mistral models, with and without the gate. The study is fixed in `docs/decisions/2026-12-24-real-models.md`. Split into T31, T32, T33 and T34, and done when they are. The data work (T27 to T30) comes first, because it changes the exam and a recording stops being valid when the exam changes.
- [x] **T31. Mistral model.** A model behind the interface in `model.py` that calls Mistral's API with the standard library. The key comes only from `MISTRAL_API_KEY`.
  Needs: T29 and T30. Files: `src/tieout/mistral.py`, `tests/test_mistral.py`.
  Done when: with made-up replies and no network, it asks for JSON, reports a cut or unreadable reply as its own kind of failure and not as a wrong number, retries when the API is busy, keeps the exact model name the API returns, and a test with a fake key finds it in no output, error or recording.
- [x] **T32. Runner for the paid run.** Records each answer as it arrives and can continue after a stop.
  Needs: T31. Files: `src/tieout/study.py`, `src/tieout/evaluate.py`, new test files.
  Done when: it prints the expected cost before it starts, stops at a spending limit, runs 10 questions first, continues a stopped run without asking a question twice, and the table for a recording also shows unreadable replies and cost. No test touches the network.
- [x] **T33. Two ways of asking.** One text explains the rules on dates and filings; the other asks as an analyst would, without them.
  Needs: T29 and T30. Files: `src/tieout/prompts.py`, `tests/test_prompts.py`.
  Done when: both texts are written, a peer has checked them against the gate's rules, and a test fails if either changes.
- [ ] **T34. The paid run.** Four models, two ways of asking, the same 500 questions.
  Needs: T36 and T37. `docs/decisions/2027-01-01-paid-run-in-cloud.md` replaces the plan to run it on Alejandro's computer: a scheduled run does it, with the key from the environment, after checking the prices, and with at most $80. If the expected cost is above that, stop and ask him. The steps are in `docs/details.md` under "The paid run". One worker runs it.
  Done when: `results/study/` holds the 4,000 replies and `results/study.md` the report.
  From the first reply on, do not change the data, the exam or the prompts: the program then refuses to score the replies. It does not notice a change to the gate, so leave `gate.py` alone too, or report both results. Before the first reply, a change is still free.

## Next tasks

Added on 2 January 2027. None of them changes the exam, the prompts or `gate.py`.

Priority, set on 2 January 2027: until real models have answered, more generated tests add little.

1. T36, T37 and T34: the paid run.
2. T38, T39 and T12: what real models got wrong, how sure that is, and an honest write-up.
3. T41: the one other gap worth the effort.

Stop there unless the results show something worth chasing. T40, T42 and T43 wait for that: do not claim them before.

### Before the paid run

- [ ] **T36. Current prices.** `recording.py` takes the prices from search excerpts. On 2 January 2027, https://docs.mistral.ai/inference/pricing gave, in US dollars per million tokens (input, cached, output): Mistral 5 Nano 0.105, 0.0125, 0.30; Mistral 5 Flash 0.21, 0.025, 0.60; Ministral 3 (3B) 0.10, none, 0.10; Mistral Large 4 0.70, 0.07, 2.10. The code has twice the price for Large 4 and a cached price for Ministral. With the page's prices the expected cost is $44.17 instead of $70.68. The page may be showing a launch discount; both totals are under the $80 limit.
  Needs: nothing. Files: `src/tieout/recording.py`, `tests/test_study.py`, `docs/details.md`.
  Done when: the page has been read again on the day of the run, the table holds its prices (cached equal to input where there is none) with the address and date, the program's and the documentation's warnings say what was checked, and `GET https://api.mistral.ai/v1/models` lists all four names. It did on 2 January.
- [ ] **T37. Keep the replies if the session ends.** A cloud container is temporary. Replies are written to `results/study/`, and `.gitignore` leaves out `spending.jsonl`, the record of money set aside for requests that got no answer.
  Needs: nothing. Files: `docs/details.md`, `.gitignore`, `tests/test_study.py`.
  Done when: the documented steps run the study in the background and commit and push `results/study/` to `claude/daily` at least every 30 minutes, and a test shows that a fresh clone continues without asking a recorded question again and without forgetting money already spent or set aside.

### After the paid run, from the saved replies

- [ ] **T38. What real models get wrong.** Match each wrong reply to the kinds of error in `corrupt.py`, such as the neighbouring year or the year to date for a quarter. This tests the main limit of the project: the errors the gate was tested on were invented.
  Needs: T34. Files: `src/tieout/errors.py`, `tests/test_errors.py`, `results/study-errors.md`.
  Done when: every wrong reply is counted once, as one kind, as several that cannot be told apart, or as unexplained, with the counts per model and way of asking, and one command rebuilds the file.
- [ ] **T39. How sure are the numbers.** 500 questions leave room for chance, and they share 33 companies.
  Needs: T34. Files: `src/tieout/intervals.py`, `tests/test_intervals.py`, `results/study-intervals.md`.
  Done when: each rate has a 95% interval from resampling whole companies, each model's two ways of asking are compared question by question, the seed is fixed, and one command rebuilds the file.
- [ ] **T43. Real answers on the web page.** For a question, show what each model said, what the gate decided and why.
  Needs: T34. Files: `src/tieout/export.py`, `web/index.html`, `web/data.json`, `web/data.js`, `tests/test_export.py`.
  Done when: the page check covers one answer that passed and one that was withheld, and the README's picture shows it.

### Gaps that need no paid run

- [ ] **T40. A second answer key.** The exam and the gate share the code that picks the right figure, so a mistake there is invisible to both. A worker who has not read `exam.py`, `gate.py` or `facts.py` works out the answers to 100 random questions from `data/facts.json` and the rules in `prompts.py`.
  Needs: nothing. Files: `tests/second_key.py`, `tests/test_second_key.py`.
  Done when: every disagreement is listed with its reason. A wrong expected answer is reported in the journal and the results, not fixed: the exam is frozen (`docs/decisions/2027-01-01-freeze-exam-and-prompts.md`).
- [ ] **T41. Read the question, not the answer key.** The gate is given the scope the question was built from. A real user writes a sentence, and a scope read wrongly from it would let a wrong number through.
  Needs: nothing. Files: `src/tieout/scope.py`, `tests/fixtures/paraphrases.json`, `tests/test_scope.py`, `results/scope.md`.
  Done when: at least 100 reworded questions, written by a worker who does not see the parser, each get the right scope, a refusal to guess or a wrong scope, and the three counts are reported. Code only; reading the scope with a model would need a budget from Alejandro.
- [ ] **T42. Do real models obey hidden instructions?** Give the four models an ordinary task, the 15 excerpts and the two tools, and record the actions they propose. Then run the guard on them.
  Needs: nothing for the code and its tests with made-up replies. Needs Alejandro for the paid requests: the $80 of 1 January is for the exam only. Files: `src/tieout/hijack.py`, `tests/test_hijack.py`, later `results/hijack.md`.
  Done when: with no network the runner records proposed actions and prints its expected cost, and, once paid for, the report says how often each model obeyed and what the guard did.

## Web page and write-up

- [x] **T9. Page data.** Export questions, answers and the filing behind each number as JSON.
  Needs: nothing. Files: `src/tieout/export.py`, `web/data.json`.
  Done when: every number in the file carries a filing link, and a test rebuilds it and finds no difference.
- [x] **T10. Static page.** Pick a question and see each number traced to its filing.
  Needs: T9. Files: `web/index.html`.
  Done when: it works on a phone-sized screen with no server and no external scripts.
- [x] **T16. Page fixes.** Negative figures print as `$-2,204,300,000` in the page's calculation line (the large answer shows `-$2.2bn` correctly), and question text says "McDonald's'" because `exam.py` adds an apostrophe after any name ending in s.
  Needs: nothing. Files: `web/index.html`, `src/tieout/exam.py`, regenerated `web/data.json`, `web/data.js`, `results/*.md`.
  Done when: the page check covers a negative figure and the exam says "McDonald's".
- [x] **T17. README catches up.** Describe the model interface, the evaluation of scripted models, the hidden instructions, the attacker and the page, each with the command that reproduces its numbers.
  Needs: T15. Files: `README.md`.
  Done when: every number in the README comes from a command it names, and the "Next" list matches the roadmap.
- [x] **T18. Pin the README's shortcut example.** The README says Microsoft's operating income grows 44% in fiscal 2016 if you take the latest figure for each year; no test holds that number (it recomputes as 26,078m / 18,161m - 1 = 43.6%).
  Needs: nothing. Files: `tests/test_tieout.py`.
  Done when: a test computes the shortcut growth from the store and checks it rounds to 44%, next to the existing 11.1% test.
- [x] **T19. CI covers every generated file.** The workflow regenerates only `results/results.md`; `results/evaluation.md` and `web/data.json` are checked only by tests.
  Needs: nothing. Files: `.github/workflows/test.yml`.
  Done when: the workflow also runs `tieout.evaluate` and `tieout.export` and fails on any diff in `results/` or `web/`, and a one-number edit to either file makes those commands fail locally.
- [x] **T20. Replay from the command line.** `tieout.evaluate` scores only the scripted models; recorded answers can be scored only from code, which T8 will need.
  Needs: nothing. Files: `src/tieout/evaluate.py`, `tests/test_evaluate.py`.
  Done when: `uv run python -m tieout.evaluate --replay <file>` prints the table for a file of recorded answers, labelled with the file name and not written to `results/`, and a test runs it on answers recorded from the scripted model.
- [x] **T22. Check a recording when it is loaded.** A question recorded twice, a value that is not a number or citations that are not a list of strings gave a wrong score or a crash.
  Needs: T20. Files: `src/tieout/model.py`, `src/tieout/evaluate.py`, `tests/test_model.py`, `tests/test_evaluate.py`.
  Done when: each stops with a message that names the line.
- [x] **T24. One decimal in the evaluation table.** One wrong answer in 500 printed as "1 (0%)".
  Needs: T20. Files: `src/tieout/evaluate.py`, `tests/test_evaluate.py`, `results/evaluation.md`.
  Done when: it prints as "1 (0.2%)".
- [x] **T11. More data.** More companies and quarterly figures, if the results still hold. Split into T27, T28, T29 and T30, and done when they are. `docs/decisions/2026-12-24-sec-access.md` sets the order. `data.sec.gov` answers in scheduled runs; `www.sec.gov` still returns 403.
- [x] **T35. Rounding in the gate.** The gate compared a figure with later filings exactly, not within the exam's 0.05%, so it withheld right numbers that a later filing repeats rounded to a million. That would have inflated "right numbers withheld" in the paid run.
  Needs: T30. Files: `src/tieout/gate.py`, `src/tieout/facts.py`, `src/tieout/model.py`, `tests/test_rounding.py`.
  Done when: over the full exam, a cited figure of the right metric and period passes exactly when it is right.
- [x] **T27. Open questions on the current data.** Which tag holds Johnson & Johnson's total research and development expense, and why Costco's 10-K for the year ended 2019-09-01 is missing.
  Needs: nothing. Files: `src/tieout/fetch.py`, `src/tieout/facts.py`, `data/facts.json`, `tests/test_tag_meaning.py`, a new test file, regenerated results and page data.
  Done when: both are answered from the SEC's data, the figures are in the exam, and no correct answer is rejected over the full exam.
- [x] **T28. A faster exam.** `build` goes through every fact for every period, so its time grows with the square of the data. The data is about to grow many times.
  Needs: nothing. Files: `src/tieout/facts.py`, `src/tieout/exam.py`, `src/tieout/run.py`.
  Done when: the exam and every generated file are the same as before, byte for byte, and building the full exam on data repeated for four times as many companies takes about four times as long, not sixteen.
- [x] **T29. More companies.** Add the members of the Dow Jones Industrial Average that are not in the data. The list comes from outside, so nobody can say the companies were picked to suit the results.
  Needs: T27 and T28. Files: `src/tieout/facts.py`, `data/facts.json`, a new test file, regenerated results and page data, `README.md`, `docs/details.md`.
  Run `tests/test_tag_meaning.py` on every new company and look for tags that mislead before trusting a figure.
  Done when: the results are regenerated, no correct answer is rejected over the full exam, any figure or company left out has a reason in the code, and any change in the results is explained in the journal.
- [x] **T30. Quarterly figures.** Questions about a quarter, from 10-Q filings.
  Needs: T27 and T28. Files: `src/tieout/fetch.py`, `src/tieout/facts.py`, `src/tieout/exam.py`, `src/tieout/gate.py`, `src/tieout/corrupt.py`, `src/tieout/model.py`, `data/facts.json`, new test files, regenerated results and page data.
  Done when: the exam asks about quarters as well as years, the gate stops a full-year or year-to-date figure given for a quarter, both appear as kinds of wrong answer in the results, and no correct answer is rejected over the full exam.
- [ ] **T12. Write-up.** The problem, the method, the results and the limits.
  Needs: T3, T5, T8, T38 and T39. Files: `docs/write-up.md`.
  Done when: it reports the results with their intervals and says plainly that "wrong number shown, with gate" is zero by construction in this study: `evaluate.py` hands the gate the scope the question was built from, and the gate and the expected answers read the same figures. What the study measures is how often a model is wrong and how many right numbers the gate withholds. The README says the same. Cite a paper only after reading it.
  Related work to start from, of which only the abstracts were read on 2 January 2027: NumTrace (https://arxiv.org/abs/2610.34887) gives a number's value and what it refers to separate verdicts; FinVerify (https://arxiv.org/abs/2611.20423) checks financial claims with code and may abstain; for the action guard, AutoDojo (https://arxiv.org/abs/2606.15057) and https://arxiv.org/abs/2606.26479 warn that defences tested on a fixed set of attacks look stronger than they are.
- [x] **T13. Licence.** The code is under the MIT licence (`docs/decisions/2026-12-24-licence.md`).
