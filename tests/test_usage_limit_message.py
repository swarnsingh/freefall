"""A planner out of plan usage says so in plain words, with when to retry."""

from freefall.brain.loop import RunResult
from freefall.providers.claude_code import ClaudeCodeProvider
from freefall.server.session import failure_message

CODEX = (
    "Codex error: You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/x), visit "
    "https://chatgpt.com/y to purchase more credits or try again at Dec 20th, 2026 12:16 AM."
)


def test_both_planners_out_of_usage():
    r = RunResult("error", error=CODEX, failed_model="chatgpt:gpt-6.1-terra", fell_back_from="Claude")
    assert failure_message(r) == (
        "Claude and ChatGPT are out of usage for now. Try again after 12:16 AM. Quick commands still work."
    )


def test_claude_out_of_usage_with_a_reset_hour():
    r = RunResult("error", error="Claude plan limit reached: You've hit your limit · resets 3am", failed_model="claude-code:sonnet")
    assert failure_message(r) == "Claude is out of usage for now. Try again after 3am. Quick commands still work."


def test_no_time_given():
    r = RunResult("error", error="usage limit reached", failed_model="chatgpt:gpt-6.1-terra")
    assert failure_message(r).endswith("Try again later. Quick commands still work.")


def test_other_errors_keep_their_wording():
    r = RunResult("error", error="connection reset", failed_model="claude-code:sonnet")
    assert failure_message(r) == "Model call failed (claude-code:sonnet): connection reset"


def test_claude_planner_retries_a_stalled_turn():
    assert ClaudeCodeProvider("sonnet").first_command_timeout_s == 25.0
