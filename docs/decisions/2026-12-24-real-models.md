# Test real models with Mistral, from Alejandro's computer

Status: applied on 2026-12-28
Date: 2026-12-24
Resolves: the key and the budget of T8 in `ROADMAP.md`

T8 uses Mistral's API. Scheduled runs build everything it needs and never call the API. The paid run happens once, on Alejandro's computer, when the exam has stopped changing. Its answers are recorded, and every later run works from the recording.

## What the scheduled runs build, after the data work of T11

1. **A Mistral model** behind the interface in `model.py`. It asks for JSON, handles a cut or unreadable reply as its own kind of failure and not as a wrong number, and retries when the API is busy. Use the standard library unless there is a good reason for a new dependency.
2. **A runner** that records each answer as it arrives and can continue after a stop. Before it starts it prints the expected cost. It takes a spending limit and stops when it reaches it. A small run of 10 questions comes first.
3. **Tests with made-up replies.** No test touches the network.

## The key

It comes only from the environment variable `MISTRAL_API_KEY`, which is not set in scheduled runs. It never appears in a file, a log, an error message or a recording. Add a test that runs the model with a fake key and checks that the key is in none of its output.

## The study, fixed before any result

- **Models:** `ministral-3b-2512`, `mistral-5-nano`, `mistral-5-flash` and `mistral-large-4`. Record the exact name the API returns.
- **Two ways of asking**, on the same 500 questions: one that explains the rules on dates and filings, and one that asks as an analyst would, without them. Write both texts, have a peer check them, and do not change them after the paid run.
- **Report, for each model and each way of asking:** right answers, wrong numbers shown with and without the gate, right numbers withheld, refusals, unreadable replies and cost.
- **Publish it whatever it shows.** A short trial by hand suggests that good models make few mistakes when the rules are explained. If the gate has little to catch, say so.

To apply it: replace the "Needs Alejandro" note in T8, split it into the pieces above, and leave the paid run as the only one that waits for Alejandro.
