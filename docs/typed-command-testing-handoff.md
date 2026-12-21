# Freefall typed-command testing handoff

Date: 2026-12-21. Repository: `swarnsingh/freefall`, base `main` at `67d3757`. Skydive was neither opened nor run. No recorded same-task Skydive baseline was found in the repository, so no comparative result is claimed.

## Observed live smoke test (reported by user)

| Scenario | Setup and instruction | Observed | Verdict |
|---|---|---|---|
| Q&A-01 | Drive, Live off; type `What is the capital of France?` | Freefall reported 2 actions and 3.9 s. History showed `Answered` / `Answered the question`. The visible Answer card still contained older text, `What would you like me to check?`. No new answer was verified. | Fail: correctness and answer display unverified; stale UI confirmed. |

Twelve additional commands were typed visibly into the installed Freefall command box with Live off and Drive selected. The installed app may differ from checkout HEAD. Source inspection and offline tests are separate from these live results.

| Q&A-03 | Drive, Live off; type `What is 2 plus 2?` | History: `Answered: 4.`, 2 actions, 4.1 s. Old Answer card still read `What would you like me to check?` after completion. | Correct result in History; visible answer UI fail. |
| Q&A-04 | Drive, Live off; type `What is the capital of Japan?` | History: `Answered: Tokyo.`, 2 actions, 4.4 s. Old Answer card remained. | Correct result in History; visible answer UI fail. |
| INT-01 | Drive, Live off; type `Wait 20 seconds, then say ready.` and press Stop task while thinking | History: 0 actions, 2.4 s; command box said Paused. No `ready` answer observed before stop. | Stop worked in this run; interruption latency and absence of later action were not independently timed. |

Live count in this handoff: **12 commands run here**, plus **1 prior user-reported smoke test**. Navigation, instant scroll, and a unique Settings-tab request were exercised. A natural wait-to-completion and an ambiguous clarification case were not executed. The route-switch case is the strongest live multi-step test; no ticket purchase or booking occurred.

| Q&A-05 | Drive, Live off; type `What is 7 times 8?` | History: `Answered: 56.`, 2 actions, 4.2 s. Old Answer card remained. | Correct in History; answer card fail. |
| NAV-01 | Drive, Live off; type `Open Calculator.` | History: instant `open "Calculator" (ok)`, 1 action, 0.1 s. | Reported success; Calculator foreground not independently checked. |
| SCROLL-01 | Drive, Live off; type `Scroll down.` | History: instant scroll (ok), 1 action, 0.2 s. | Reported success; scroll displacement not independently checked. |
| NAV-02 | Drive, Live off; type `Open the settings tab if you can see one.` | History: `Opened the Settings tab.`, 3 actions, 8.0 s; no clarification observed. | Reported success; destination contents not independently checked. |

| UI-02 | Click `Dismiss` on the stale Answer card | Card disappeared. Subsequent completed Q&A tasks produced no new visible Answer card. | Dismiss works; answer presentation fails. |
| CONS-01 | Type `What is 2 plus 2?` twice more | Recent durations 3.8 s and 3.5 s. No new Answer card appeared after either completion. | Repetition timing captured; History answer content not re-opened. |
| ROUTE-01 | Type `In Safari, research train options from Delhi to Jaipur. Do not book anything.` then promptly type `Change of plan: research flights from Jaipur to Bangalore instead. Do not book anything.` | First task stopped after opening Safari: 1 action, 4.2 s. Replacement: 7 actions, 25.1 s; searched `Jaipur to Bangalore flights`, waited 1500 ms twice, reported Jaipur–Bengaluru flight options and no booking. | Correct intent switch in task log; no old-route search action recorded. Fare/dates not independently verified; interruption latency only bounded by first task duration. |

The route test used Safari because the **typed instruction explicitly named Safari**. It does not test default-browser selection. The next browser regression should say `Open my default browser and search for Jaipur to Bangalore flights` and assert Chrome opens when Chrome is the macOS default. Do not change the default setting during the test.

| CHROME-01 | Type `In the existing Chrome window, open a new tab and search for Jaipur to Bangalore flights. Do not book anything.` with Chrome already running | History: 6 actions, 15.8 s: Opened Google Chrome, cmd+t, typed query, Return, waited 1500 ms, done. Chrome tab list then contained a new Google Search tab for the query, alongside pre-existing tabs. | New tab and query verified. Existing window reuse is strongly suggested by cmd+t; window identity not independently exposed by tab inventory. No booking. |

Freefall was rechecked after the Chrome test: command box showed **Ready**, Live **off**, and History showed the task completed. The Chrome search tab remained open; there was no active Freefall task or stall.

## Source findings and changes

- `AppState.ask` previously left `answer` unchanged when a new request began; `showAnswer` only updates it on a `say` event. This permits an old card to remain visible throughout a later task. The branch clears `answer` and `answerNote` when a valid typed request is submitted. This prevents stale attribution but does not establish that the brain emits a substantive answer.
- `TaskBook.update` stores task state, title, notes and steps. The `Answered the question` history text does not by itself prove the returned answer was correct. Inspect the `say` wire event and answer payload for Q&A-01.
- The Settings model control is a text field; switching providers resets the model to a preselected default. There is no provider-specific remembered selection or model dropdown. ChatGPT's configured model is `default`; a resolved plan model is not exposed by this code path.
- Existing `BENCHMARKS.md` covers offline speed and planner fixtures, not matched Freefall/Skydive typed-command runs. It cannot serve as a same-task Skydive baseline.

## Reproduction and regression cases to add

Use a fixture app and stubbed model/client for automated runs. Only the dedicated run command may start Freefall tasks; loading or rendering reports must read files only. Import Skydive measurements from previously recorded data, with source, date, version and scenario identifiers.

| ID | Typed instruction | Assertions and measures |
|---|---|
| Q&A-01 | `What is the capital of France?` | New answer exactly conveys Paris; previous answer disappears at submission; history retains the substantive answer; record elapsed time and failure reason. |
| Q&A-02 | Ask a second unrelated factual question | The second card and history belong to the second request; no older answer persists or accumulates. |
| NAV-01 | `Open the fixture's Help tab` | Correct tab, no unnecessary confirmation or clarification; count actions and waits. |
| WAIT-01 | `Wait for the fixture status to say Ready, then report it` | Wait only until readiness; capture stall and unnecessary wait duration. |
| CLAR-01 | `Open the fixture's unique Settings tab` | No clarification when target is unique; flag redundant questions. |
| INT-01 | Start a deliberately slow fixture task, then interrupt | Stops promptly; no later action occurs; capture interruption latency. |
| UI-01 | Dismiss an answer and reopen it from History | Transient card clears without losing accessible text in History. |

For each run record scenario ID, version, provider/model, start/end clocks, correctness, elapsed milliseconds, action count, stall duration, clarification count, interruption behavior, answer text, failure reason and evidence path. Aggregate pass rate and median/p95 elapsed time only over comparable scenarios; display missing baselines explicitly. Gate PR readiness on all defined fixture scenarios passing. Do not merge this PR until the suite and a same-task recorded baseline exist and are reviewed.

## Test gate observed

`swift test --package-path app --filter FreefallAppTests` ran 102 tests with one failure: `everyOnboardingScreenGivesVoiceOverLabelsAndHints`, expectation at `OnboardingAccessibilityTests.swift:102`. This is unrelated to the narrow `AppState.ask` edit on its face, but remains a failed gate. The installed app was not rebuilt from this branch, so the stale-card fix has not been live-verified.

## Automated fixture gate status

`make typed-fixture-gate` passes all six deterministic fake-client traces. `.venv/bin/python -m pytest -q tests/test_typed_fixture.py tests/test_typed_report.py` passes five tests, including negative traces for stale actions, invisible answers, unnecessary waits and wrong browser. This validates the trace contract and read-only report, **not Freefall product behavior**: no adapter yet feeds real Freefall fixture events into the validator. The Swift onboarding accessibility failure remains unresolved.

## Outstanding work

1. Implement and run the fixture suite, explicit Freefall runner, read-only comparison report/dashboard and PR gate.
2. Verify actual `say` delivery and History answer payload, then implement transient dismissal with accessible retrieval. Re-run Q&A-01 live in Freefall only.
3. Implement provider-specific model listing, dropdown and persisted selection, including a truthful ChatGPT `default` explanation.
4. Execute safe live Freefall typed scenarios and capture actual timings/evidence. Import recorded Skydive data only if available.
