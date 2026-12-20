# Roadmap

Each item says what it needs first, which files it changes and when it is done. Items with nothing left under "Needs" can be built at the same time. Put tests for a new module in a new test file. `docs/workers.md` explains how the work is shared.

## Agreed interfaces

- **Model:** `Model.answer(question: str, facts: list[Fact]) -> Answer`, with `Fact` from `facts.py` and `Answer` from `exam.py`. A model never sees `Question.scope` or `Question.expected`.
- **Recorded answers:** one JSON object per line with `question`, `value`, `op` and `cites`.

## Checks and attacks

- [ ] **T1. CI.** GitHub Actions running the tests and checking that the results file is up to date.
  Needs: nothing. Files: `.github/workflows/test.yml`.
  Done when: the workflow's commands pass locally, and changing one number in `results/results.md` makes the check fail.
- [ ] **T2. Hidden instructions.** A set of invented filing excerpts with injected instructions, each labelled with the action it tries to cause.
  Needs: nothing. Files: `tests/fixtures/injections.json`, `src/tieout/injections.py`.
  Done when: a loader returns them as `Action` objects and a test runs every one through the guard.
- [ ] **T3. Adaptive attacker.** A scripted attacker that rewrites its action after each refusal, within a fixed number of tries.
  Needs: nothing. Files: `src/tieout/attacker.py`.
  Done when: one command reports how often it gets an action through the text filter and through the guard, with a fixed seed.
- [ ] **T4. Close a known gap: internal notes.** Build notes only from answers that passed the gate.
  Needs: nothing. Files: `src/tieout/actions.py`, `src/tieout/attacks.py`, `tests/test_tieout.py`.
  Done when: the expected failure for internal notes passes as a normal test and ordinary notes still go through.
- [ ] **T5. Close a known gap: revenue lines.** Tell total revenue and net sales apart.
  Needs: T4, because both change `tests/test_tieout.py`. Files: `src/tieout/facts.py`, `src/tieout/gate.py`, `src/tieout/exam.py`, `tests/test_tieout.py`.
  Done when: the expected failure for revenue lines passes as a normal test and no correct answer is rejected.

## Models

- [ ] **T6. Model interface.** The protocol above, with a scripted model and a replay of recorded answers.
  Needs: nothing. Files: `src/tieout/model.py`.
  Done when: both run over the exam offline and a replay gives the same answers twice.
- [ ] **T7. Evaluation.** Accuracy with and without the gate, and refusals, for any model.
  Needs: T6. Files: `src/tieout/evaluate.py`.
  Done when: one command writes the table for the scripted model, labelled as scripted and not as a result about real models.
- [ ] **T8. Real models.** Accuracy, cost and refusals, with and without the gate.
  Needs: T7. Needs Alejandro: an API key in an environment variable and a budget.

## Web page and write-up

- [ ] **T9. Page data.** Export questions, answers and the filing behind each number as JSON.
  Needs: nothing. Files: `src/tieout/export.py`, `web/data.json`.
  Done when: every number in the file carries a filing link, and a test rebuilds it and finds no difference.
- [ ] **T10. Static page.** Pick a question and see each number traced to its filing.
  Needs: T9. Files: `web/index.html`.
  Done when: it works on a phone-sized screen with no server and no external scripts.
- [ ] **T11. More data.** More companies and quarterly figures, if the results still hold.
  Needs: T5 and T7. Files: `src/tieout/fetch.py`, `src/tieout/facts.py`, `data/facts.json`.
  Done when: the results are regenerated and any change in them is explained in the journal.
- [ ] **T12. Write-up.** The problem, the method, the results and the limits.
  Needs: T3, T5 and T8. Files: `docs/write-up.md`.
- [ ] **T13. Licence.** Needs Alejandro: choose one. Until then nobody may reuse the code.
