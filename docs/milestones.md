# Freefall milestones

Updated 22 December 2026. **13 of 19 done, 4 in progress, 2 pending.**

| Stage | Done | In progress | Pending |
|---|---|---|---|
| 1. Reliability, safety and privacy | 8 | 1 | 0 |
| 2. New look | 4 | 1 | 0 |
| 3. Speed and final install | 1 | 2 | 2 |

## Stage 1: reliability, safety and privacy (approved)

| # | Milestone | Status | Notes |
|---|---|---|---|
| 1 | Write the Stage 1 code | ✅ Done | Committed on this Mac, not installed |
| 2 | Write the new tests and the 14-gate plan | ✅ Done | See `stage1-evidence-plan.md` |
| 3 | Full Swift tests | ✅ Done | 860 tests, no failures (a few need a live screen and are skipped) |
| 4 | Rust safety gate tests | ✅ Done | 49 passed, 1 skipped |
| 5 | Full Python tests | ✅ Done | 6,090 passed, 47 skipped, no failures |
| 6 | Slow Python safety test | ✅ Done | Passed in 2 min 31 s |
| 7 | Build the trial runner | ✅ Done | Both halves work: the brain and the Mac app |
| 8 | Pass the 10 Stage 1 gates | 🟡 In progress | Simulated half run for 9 of 10. Still open: real screens and accounts, and some buttons (like "Update") don't always ask |
| 9 | Commit Stage 1 | ✅ Done | On this Mac only, not pushed |

## Stage 2: the new look (approved, waits for the stage before it)

This is where the ideas from the Skydive and Hover report go in.

| # | Milestone | Status | How you can check it |
|---|---|---|---|
| 10 | One common design system | ✅ Done | One file sets every font, colour, size and corner. A test fails if any page sets its own |
| 11 | The orb, its label and the bar | ✅ Done | The orb replaces the main window. The label names the job, with Stop beside it. Tested with a pretend brain, not yet live |
| 12 | Answers, questions and arrows on the screen | ✅ Done | Change the recipient during a review, and nothing is sent |
| 13 | Settings, History and setup pages | ✅ Done | Every page stretches, in light and dark |
| 14 | Pass the 2 Stage 2 gates | 🟡 In progress | The part a computer can check passes: every control has a name. Still open: you listening with VoiceOver, and 5 people finding the orb |

## Stage 3: speed and final install (approved, waits for the stage before it)

| # | Milestone | Status | How you can check it |
|---|---|---|---|
| 15 | Faster jobs with many steps | ✅ Done | Plain steps now run one after another without waiting for the model, each once the one before shows on screen. Simulated Mac, 100 runs a job on each build: 29–66% less time, 0 wrong results. Real apps come in 16 and 18 |
| 16 | Pass the speed gate | ⬜ Pending | 20 runs a task for the median; p95 needs 100 or more |
| 17 | Pass the build and way back gate | 🟡 In progress | Going back to the old app was tried for real: same file fingerprint, opened, settings, History and memory unchanged. Still open: the old app reading History written by the new one, and its safety checks |
| 18 | Final install and live test | 🟡 Paused | Installed once, then put back to the old app. The new app needs your yes on its "What Freefall sends" page before it can be tested. Paused while you are working |
| 19 | Push and merge | ⬜ Pending | Only when you say so |

"Done" for a test means it passed with simulated apps. It does not mean a gate has passed.
