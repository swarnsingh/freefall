# Non-voice Freefall handoff (isolated worktree)

The isolated source is `../freefall-moshi` on `feature/moshi-duplex-seam`, based on
`f67e0dd`. Before edits, its tracked diff SHA-256 matched the running checkout:
`a47cbb92a8956bfda89b9940fda3c43feeef7a8a876536346cd8464ffd8fe75d`.
The untracked `docs/pr2-gap-report.md` also matched SHA-256
`04644aa008088d3bb1392bdb04a7bdce0c20f47f0186018688187f6acb8a291a`.
The original checkout and running brain were not edited by this work.
At the end of the earlier typed-only session, the installed app was asked to
quit gracefully. Both app and brain processes were absent afterward; only then
was `ai.freefall.app liveOn` restored from `0` to its prior `1` and read back
as `1`. The microphone was never activated in this step.

## Observations versus changes

- Observed: an instant Chrome flight search reported completion while the visible
  page/tab strip appeared unchanged. This was not a controlled benchmark and
  the exact execution path for that run is not proven.
- Changed here: an instant `open` of an HTTP(S) URL now requires a visible
  screen change after the acknowledged action and a fresh, unambiguous AX
  address field matching the requested URL/query. No change, no subsequent
  frame, a wrong address, or unavailable address yields an explicit unverified
  error instead of `done`. Fake UI regressions cover changed/unchanged frames,
  wrong-tab address and missing address; pure tests cover stale/incomplete AX,
  duplicate address fields and wrong queries. This is **not** proof of a fresh
  or selected tab, loaded page content, or a search performed after the request:
  the AX protocol lacks stable tab identity. Other planner and app-open paths
  are not strengthened by this patch. When AX is unavailable, even a successful
  open will now be reported unverified; this tradeoff needs exact-build review.
- Already in copied uncommitted work: transient answer drawing expiry and
  replacement; stronger no-action `done` checks; correction/stop fixtures;
  provider model dropdown and preserved custom selections. Their exact-build
  live behavior remains unverified. Do not remove the existing close or
  critical-action safety coverage.
- Observed: an ambiguous “Open the travel result” errored instantly in the
  earlier build. The copied source now routes that phrase out of the instant
  app-name matcher, but a live clarification is still untested.
- Observed: a manual stop during a wait had no late reply in one run. Changed
  intent during a browser task remains inconclusive; successful replacement
  and no stale action require stronger independent tests.
- Authentication handoff: safe, contextual guidance for an OS or site sign-in
  interruption has not been live tested. Freefall must not bypass secure UI or
  infer credentials. The current app also needs permission readiness before
  broader safe live tests.

## Tests and limits

Offline, against this isolated tree with the existing Python virtualenv:

1. `tests/test_instant.py`, `test_open_then_act.py`,
   `test_steer_running_task.py`, `test_close_means_close.py`,
   `test_critical_policy.py`, and `test_brain.py`: exit 0, all collected tests
   passed. A subsequent expanded run adding `test_browser_check.py` also
   exited 0 with all collected tests passing. It includes four URL-open frame
   cases and five pure address-evidence cases.
2. `tests/test_search_handoff.py`, `test_routine_replay_v2.py`,
   `test_steer_running_task.py`, and `test_instant.py`: exit 0, all collected
   tests passed.
3. The first stop/correction focused run had one failure:
   `test_a_run_whose_only_click_was_skipped_finishes_on_a_later_done` expected
   `done` after a takeover skipped its only click and the fake planner merely
   claimed `done "opened"`. That expectation conflicts with the already copied
   no-action truthfulness guard. I changed the test to assert the click was
   never posted and the claimed completion is `unverified`; it still checks
   that the next planner turn receives the no-visible-change feedback. The
   rerun of `test_stop_before_send.py`, `test_routine_replay_asks_again.py`,
   `test_steer_running_task.py`, and `test_cli_stops_on_refusal.py` exited 0,
   all collected tests passing. This is a constrained fake-provider test; it
   does not establish live correction latency or successful replacement.
4. A full Python-suite attempt was capped at 120 seconds. Its shell preserved
   `PYTEST_EXIT=124` (timeout) and the log reached about 18% with no failure
   marker or summary. It is **incomplete**, not a pass. The log is
   `/tmp/freefall-moshi-full-pytest.log`; the tests after 18% are unrun in
   this attempt. No test was weakened to make this full run pass.

No complete Python-suite result, Swift compile/tests, build, app install or
live scenario was performed in this step. The prior Swift final-snapshot run
passed, but predates this isolated change. These tests use fake frames and
devices and do not establish Chrome correctness or Skydive parity.

## Deferred voice work

`src/freefall/live/duplex_contract.py` and `src/freefall/live/moshi_seam.py`
were added to this isolated tree before the user deferred voice work. They are
unwired, untested interfaces; no Moshi engine, weights, microphone or voice
provider was run. Preserve them separately or discard them only after review.

## Next work and rollback

1. Add independent browser state checks: target window/tab identity, URL and
   requested query, plus controlled wrong-tab and pre-existing-results cases.
2. Prove correction invalidates queued actions before and after dispatch;
   measure stop and late-action latency with fakes, then approved safe live
   trials. Retain the existing safety gate and outcome verifier.
3. Validate answer visibility/expiry/History and model dropdown switching in
   an exact approved build; test sign-in interruption handoff without entering
   credentials or bypassing secure fields.
4. Run the full project gates before proposing a build; review a concrete
   artifact before any install or launch. No PR merge is authorized.

Rollback is to leave the installed app and original checkout as they are and
remove this isolated worktree only after preserving wanted changes. Existing
private bundle/data backups remain untouched. Do not point the running brain
at this worktree.

---

# Update, 22 Dec 2026 (evening): browser proof, corrections, handoff

Everything below was done in this worktree only, uncommitted, on `f67e0dd`.
`freefall-pr2` was not edited (its tracked diff still hashes to
`a47cbb92…`). Nothing was installed, launched or merged. No Skydive run.
**All evidence is from tests with fakes. No real browser was opened.**

## Bugs found and fixed

1. **Old lines could run after a correction.** `steer()` and a replacing
   request stopped the plan but never told the client, which could still run
   the line it held. The brain now sends the resting label, on which the
   client drops queued lines and lets go of keys. Without the fix, two of the
   new tests fail.
2. **An unacknowledged action was left out of the corrected plan.** The
   in-flight marker was set only on a rare retry path (since `fb8d3fa`), so
   the planner could repeat a click that had run. Now set on every send.
3. **The URL check would have rejected good opens.** It compared hosts
   exactly (`youtube.com` against `www.youtube.com`), read once with no time to
   load, and refused any table cut at 150 elements, which large pages reach.
4. **`done` over an unchanged browser.** The planner's `done` for a search or a
   new tab is now checked against the browser itself (below).
5. **Repeated false `done` used every turn.** The second refusal now ends the
   run as unverified.
6. **A question plus `done` was reported as a failure.** "Which result do you
   mean?" now ends as a question.
7. **No sign-in guidance.** The prompt now tells the planner to leave sign-in,
   codes, CAPTCHA and permission prompts to the user. The safety gate is
   unchanged; this is guidance to a model, not enforcement.
8. **Answer cards** stay 8 to 40 s by length instead of a fixed 8 s.

## Browser evidence

The Mac client adds an optional `page` to `ax.elements` (PageReader.swift,
protocol `BrowserPage`): a number for the front window, a number for the loaded
document, address, title, tab count, selected tab. It reads browsers only and
never looks inside a page. The brain compares it with the page before the
request: already open, wrong tab, still loading, no new tab, results about the
old route, results that mention nothing searched for. It is never put in a
prompt or log.

Limits:
- Not verified in real Chrome or Safari: whether they expose the page and tab
  strip this way, and how long the read takes. If the page cannot be read, the
  planner check says nothing and an instant open falls back to the address field.
- A redirect to another host is reported as unverified.
- The search check needs one searched word in the address, title or listed
  controls. A site that shows none can cause a false "unverified".
- After a correction the brain waits for a new frame. The Mac app sends one at
  least every second, so replanning can take up to about 1 s on a still screen.

## Tests on the final source

- Python: full suite, 6 parallel parts, all exit 0. The baseline before this
  work had 2 failures: `test_model_blip_retry` (its fake planner claimed done
  for "open the report" without acting; the test now uses a question, its
  assertions are unchanged) and a git check that cannot run in a copy without
  `.git`.
- Swift: 363 + 340 + 124 tests passed. Only Python changed after that run.
- Fake-client trace, 5 runs each: old lines dropped in at most 3 ms; first new
  line about 50 ms after the correction, with a 50 ms heartbeat. These bound the
  brain's part only. They are not Mac latencies.
- `test_every_deny_pattern_stays_linear_on_adversarial_repeats`, left out of the
  parallel parts because it is slow, was run on its own: passed in 128 s.
- Rust `clients/protocol` spec tests: 2 of 5 fail. They reject
  `action_speed`, which this work did not add. Not fixed.
- Not run: ruff (not installed), live scenarios.

## For a decision before any install

- The copied work makes "close this tab" ask for confirmation again. In `f67e0dd`
  saying "close" was itself the confirmation. Kept as instructed.

## Install proposal (needs the user's approval)

- Build: `app/build/Freefall.app` in this worktree, ad-hoc signed, version
  unchanged. Executable SHA-256 `193530b298243040dbc397da4d66e49ddb1eae638a9f30568d37d7e504b519d4`.
- Source: `f67e0dd` plus uncommitted changes, `git diff --binary HEAD` SHA-256
  `d42791071ddc558f128e50668c9a25b5932e56c95abf0ff44733502f89cb29c1`, plus the untracked files.
- Target: `/Applications/Freefall.app`, now SHA-256 `2f687aef…`, modified
  22 Dec 13:50. That matches neither hash in the gap report; its source is unknown.
- **The app alone is not enough.** `~/Library/Application Support/Freefall/brain.json`
  points to `freefall-pr2` for both the Python and the source, so a new app would run the
  old brain. It must point to this source, and this worktree has no `.venv` of its own.
- Data: History, settings and Keychain stay. An ad-hoc signature can drop the
  Screen Recording, Accessibility and Microphone permissions.
- `liveOn` is `1`: turn it off before any launch, or Live can start the microphone.
- Rollback: put back the current app bundle and `brain.json` from a dated copy.
