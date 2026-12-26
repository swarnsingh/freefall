# Stage 3 report: speed and final install

22 December 2026. Real Mac, real TextEdit, Live off, typed requests. New app 94f3ec4, old app 1066d99.

## Speed

20 runs of each job on each app, in the order new, old, new. The clock runs from Return to TextEdit itself reporting the right number of documents. Median (range) of the runs that came out right.

| Job | Old app | New app | Old: right / wrong / timed out | New: right / wrong / timed out |
|---|---|---|---|---|
| One new document | 4.25 s (2.03–30.70) | 1.79 s (1.14–5.86) | 20 / 0 / 0 | 20 / 0 / 0 |
| Two new documents | 4.85 s (2.54–36.36) | 2.31 s (1.68–3.73) | 13 / 4 / 3 | 20 / 0 / 0 |

- Two short jobs in one app. This says nothing about other apps or longer jobs, and there is no p95 (that needs 100 runs).
- Set aside: a first set of 40 runs, because the swap to the new app had failed and all were the old app.
- Redone: the last block of the new app. The test gave up too early on one run and marked it wrong; Freefall's own History shows that job finished. That run left a document open, which stopped the block with 7 runs missing. The test was fixed and the whole block of 20 run again. None of the kept runs had ended that way.

## Live test, one run each

| Test | Result |
|---|---|
| Open TextEdit, new document, type text | 2.4 s. It took 51.6 s before two faults found that day were fixed |
| A question | Right, 2.8 s |
| Stop in the middle of a job | Stopped, nothing typed |
| "Quit TextEdit" | Asked first; Cancel kept it open |
| New instruction in the middle of a job | Only the new one was done |

## Still open

- Real screens and accounts for the Stage 1 gates; about 1 in 20 risky buttons with a name the rules don't know may not ask (fixed for "Update" and "Connect" on 23 December).
- Listening with VoiceOver, a second display, and 5 people finding the orb.
- Push and merge.
