# The SEC's hosts are open to scheduled runs

Status: applied on 2026-12-28
Date: 2026-12-24
Resolves: the "Needs Alejandro" part of T11 in `ROADMAP.md`

`www.sec.gov` and `data.sec.gov` are now allowed in the network settings of the cloud environment. T11 is ready.

To apply it: remove the "Needs Alejandro" note from T11, and split the item if it is too big for one run. Suggested order:

1. Settle the open questions on the current data: which tag holds Johnson & Johnson's total research and development expense, and why Costco's 10-K for the year ended 2019-09-01 is missing.
2. Add companies.
3. Add quarterly figures.

Do this before T8. It changes the exam, and answers recorded from a real model stop being valid when the exam changes.

Checked from Alejandro's computer on 24 December 2026 with the User-Agent in `fetch.py`: `data.sec.gov` answers, and a filing page on `www.sec.gov` returns 403. If the same happens in a run, use the API, say in the journal which filing links could not be opened, and do not try to get around the block. Never put personal details in the User-Agent. Keep the pause between requests that `fetch.py` already has.
