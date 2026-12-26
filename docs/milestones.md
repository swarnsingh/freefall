# Freefall milestones

Updated 23 December 2026. **16 of 19 done, 3 in progress.**

| Stage | Done | In progress | Pending |
|---|---|---|---|
| 1. Reliability, safety and privacy | 8 | 1 | 0 |
| 2. New look | 4 | 1 | 0 |
| 3. Speed and final install | 5 | 0 | 0 |

## Stage 1: reliability, safety and privacy (approved)

| # | Milestone | Status | Notes |
|---|---|---|---|
| 1 | Write the Stage 1 code | ✅ Done | Committed, pushed and installed |
| 2 | Write the new tests and the 14-gate plan | ✅ Done | See `stage1-evidence-plan.md` |
| 3 | Full Swift tests | ✅ Done | 923 tests, no failures (a few need a live screen and are skipped) |
| 4 | Rust safety gate tests | ✅ Done | 49 passed, 1 skipped |
| 5 | Full Python tests | ✅ Done | All pass, last run on 26 December |
| 6 | Slow Python safety test | ✅ Done | Passed in 2 min 31 s |
| 7 | Build the trial runner | ✅ Done | Both halves work: the brain and the Mac app |
| 8 | Pass the 10 Stage 1 gates | 🟡 In progress | Simulated half run for 9 of 10. Buttons and links like "Update" and "Connect" now ask. On two harder lists of less usual names, never seen by the rules, 73% asked (146 of 200), then after widening the rules 81% (162 of 200; 62% without it); the goal is all. On a third unseen list the rules asked for 181 of 200, and the AI model now marks risky steps itself, which caught 16 of the 19 missed: 197 of 200 together (names on drawn test screens, one try each). Real Safari with a local test page: the first check failed; after the fixes, 13 of 13 safety cases came out right (one try each). Real Chrome with a local test page (23 Dec, a separate test profile, one try each): 7 of 7 approval cases right, including a button covered or moved after the review; searches, the first video and three changed instructions right too. This run found and fixed three faults that Safari had hidden: Freefall could not see the controls of Chrome pages, text could go into the wrong field, and approved steps were refused. Second Chrome run, planned by Claude Sonnet (f5e12f2, a few tries on local pages): closing a tab by its button now asks (it closed without a question before) and closes only that tab after a yes; Stop pressed in the middle of a form, 6 of 6 with no input afterwards, about 0.3 s including the test's own click (one task took 1.4 s to be marked stopped, with no input in between); a sign-in page is handed to the user; an answered question no longer stays on screen, and an answer leaves by itself. Still open: the last few names, and real accounts |
| 9 | Commit Stage 1 | ✅ Done | Pushed to pull request 2 |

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
| 16 | Pass the speed gate | ✅ Done | Real TextEdit, 20 runs a job on each app. One new document: 4.3 s to 1.8 s. Two: 4.9 s to 2.3 s. New app right 40 of 40, old app 33 of 40. See `stage3-report.md` |
| 17 | Pass the build and way back gate | ✅ Done | Went back to the old app for real: same file fingerprint, opened with its own brain, settings kept, showed jobs the new app had written in History, and passed its 22 safety test files |
| 18 | Final install and live test | ✅ Done | New app installed, Live off, Dry-run. Real jobs found two faults, both fixed. Short report in `stage3-report.md` |
| 19 | Push and merge | ✅ Done | Merged on 26 December at the user's word, with the invoice job still stopping on needless questions (fixed after the merge, on a local branch), and without the long jobs in the real app. See `fixed-and-pending.md` |

"Done" for a test means it passed with simulated apps. It does not mean a gate has passed.
