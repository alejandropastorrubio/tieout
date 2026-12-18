# Roadmap

- [ ] CI: GitHub Actions running `uv run pytest` and checking that `results/results.md` is up to date.
- [ ] A model interface: one small protocol that a real model, a scripted model and a replay of recorded answers all implement, so evaluations can run offline and in CI.
- [ ] Hidden instructions in filings: a fixture set of filing excerpts with injected instructions, and a scripted attacker that adapts to the guard's refusals. Report how often it gets an action through.
- [ ] Close the known gap: internal notes are built only from answers that passed the gate (today an expected failure).
- [ ] Close the known gap: tell revenue lines apart (total revenue versus net sales).
- [ ] Real models, with and without the gate: accuracy, cost and refusals. Needs Alejandro: an API key in an environment variable and a budget.
- [ ] A static web page where anyone asks a question and sees each number traced to its filing.
- [ ] More companies and quarterly figures, if the results still hold.
- [ ] Write-up: the problem, the method, the results and the limits.
- [ ] Needs Alejandro: choose a licence. Until then nobody may reuse the code.
