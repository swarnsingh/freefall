# Fixed and pending

Updated 23 December 2026. "Tests" are automatic tests; "real app" means seen in the installed app.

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

## Pending

| Item | Why |
|---|---|
| Long office jobs, start to end | No full run has passed in the real app yet: the first two failed on the bugs above, later ones stopped because the Mac was in use |
| Risky buttons with unusual names | On a new list of 100: the rules caught 90 and Sonnet the other 10, each tried once. After later changes Sonnet missed 1 of those 10 on a repeat. Not perfect, and not a guarantee |
| Needless questions | On that list the rules asked for 10 of 100 harmless names; Sonnet for 3 of 60 more |
| Redirects, results in a new tab, three speeds | Test pages are ready, not run |
| Stop while a page loads | One try did not reach the wait |
| Voice with a real microphone | The live test covers it |
| Hindi speech | The speech model on this Mac does not know Hindi |
| Dragging the orb, Dock icon, new cards | Not yet seen on the screen |
| Real mail and shopping accounts, VoiceOver, second display | Need you |
| Speed against Skydive | Needs your own timings |
