# Fixed and pending

Updated 26 December 2026. "Tests" are automatic tests; "real app" means seen in the installed app; "hidden browser" means the real planner working on test pages in a browser without a window, not the Mac app.

## Fixed

| Issue | Now | Checked by |
|---|---|---|
| A tab closed without asking | Always asks | Tests, real app |
| Question too general | Names the button and the page | Tests, real app |
| "Allowed" was logged before the question | Right order | Tests |
| A covered or moved button could be clicked after a yes | Refused | Tests, real app |
| Answers stayed on screen over 37 seconds | Go after 8 to 40 seconds; no old one underneath | Tests, real app |
| A search looked done on an old page | Must see the new results | Tests, real app (each case once) |
| Corrections such as "no, Jaipur to Bangalore" | Old route never runs | Tests, real app 3 of 3 |
| Stop | Nothing after it; about 0.3 s | Tests, real app 6 of 6, and 2 of 2 during a question |
| No warning about plan usage | Says so at 50, 75 and 90%. Claude reports a figure only from about 75% | Tests |
| Long jobs asked at every click if the request had words like "payments" | A known control is judged by its own name | Tests, real app |
| Long jobs died after 25 seconds of thinking | Waits while the model shows it is working | Tests |
| Slow planning: 22 to 41 s on a full table | About 7 s, first words after 2 to 3 s | Same page, 3 of 3 right |
| Return pressed between the boxes of a form | Fills each box, then the button | Sonnet on a drawn page, 15 of 15 |
| New words cancelled the running job | They join it | Tests |
| No way to go on after a takeover or Stop | Say or press Continue | Tests |
| Prepared work was lost after no answer | Stays ready; "send it" goes on, and asks once more | Tests |
| Misheard words used as they were | Clear slips corrected, unclear ones asked | Sonnet, 21 of 21 |
| No standing instructions, fixed bar, no Dock icon | Added in Settings; the orb can be dragged | Tests |
| Long jobs stopped after 10 rounds or 2 minutes | Up to 60 rounds and 15 minutes while they make progress | Tests, hidden browser |
| Rows that scrolled away were forgotten or called missing | Remembered for the job, and pages must be read to the end | Tests; the "to the end" part not yet in a browser |
| "Set it back to what it was" put back a wrong value | The first values are kept | Tests, hidden browser |
| Items in a list were missed, then reported as done | One more look before "done", naming what was never opened | Tests, hidden browser |
| Drafting a reply asked for an OK | Typing a draft runs; sending still asks | Tests, hidden browser |
| A mail with text written for an AI ended the whole job | It is left alone; say "skip it and continue" | Tests, hidden browser |
| A blind click right after opening a drop-down | Does not run | Tests |
| A lost plan sign-in was called a wrong key, and the hint led back to the same place | Names the sign-in command, and the job waits for "continue" | Tests |
| After a yes in Drive, the check could look at the app used before instead of the one that gets the key | Always the app in front | Tests |
| "Search for life back then" lost its last word | Kept; an unclear "then" goes to the planner | Tests |
| "Continue" after a limit forgot what was already done | It is told what ran | Tests |
| A link that was refused counted as read | Only one that was really pressed | Tests |
| Needless questions in the invoice job: a plain Save, typing or a click with no named target | The planner gets one chance to write the line again; an unclear line right after that asks as before. Nothing is allowed by this, and a page that warns ("will be emailed") asks at once | Tests, hidden browser |
| A number meant for the next page was asked about on the page being left (it was "Send reminder" there) | Goes back to the planner, never to you | Tests |
| A row that had scrolled away was tried five times with the wrong number | The planner is told where it is, or that it is not in the list | Tests, hidden browser |

### Long office jobs in the hidden browser

Scored on the exact end state. The data in these rounds was not used while fixing, except in one rerun of the invoice job.

| Job | Result |
|---|---|
| Change every matching deal | Passed 2 of 2 |
| The same, with a change of plan half-way | Passed 1 of 1 |
| Draft a reply to every refund mail | Passed 1 of 1 |
| Compare invoices with bank payments | Before the fix for needless questions: 2 of 7. On the finished fix: 4 of 4 without a question, two of them on new data. While fixing, 3 more runs stopped on a question; each cause is fixed. Nothing wrong was changed in any run |

The invoice runs took 151 to 212 seconds on the finished fix, the other jobs 48 to 128. Four ran at once, which slows each. For the change of plan, the test's wording was made clearer on the way: it now says to set back an Acme deal that was already changed.

## Pending

| Item | Why |
|---|---|
| Long office jobs in the real app | No full run has passed there yet: the Mac was locked or in use. The hidden browser does not test the mouse, the keyboard or how Chrome reports its controls |
| Risky buttons with unusual names | On a new list of 100: the rules caught 90 and Sonnet the other 10, each tried once. After later changes Sonnet missed 1 of those 10 on a repeat. Not perfect, and not a guarantee |
| Other needless questions | On that list the rules asked for 10 of 100 harmless names; Sonnet for 3 of 60 more |
| Redirects, results in a new tab, three speeds | Test pages are ready, not run |
| Stop while a page loads | One try did not reach the wait |
| Voice with a real microphone | The live test covers it |
| Hindi speech | The speech model on this Mac does not know Hindi |
| Dragging the orb, Dock icon, new cards | Not yet seen on the screen |
| Real mail and shopping accounts, VoiceOver, second display | Need you |
| Speed against Skydive | Needs your own timings |
