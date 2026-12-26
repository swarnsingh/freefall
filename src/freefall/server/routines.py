"""Session-only routine lookup and gated replay. The client owns its local files."""

from __future__ import annotations

from ..brain import verify
from ..brain.loop import RunResult
from ..clock import ActionTiming
from ..tasks.routines import Routine, RoutineError, supplied_text
from .dispatch import recoverable


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


MAX_ROUTINES = 32


def catalog(data: dict) -> dict[str, Routine]:
    rows = data.get("routines")
    if not isinstance(rows, list):
        raise RoutineError("routines: expected a list of named routines")
    if len(rows) > MAX_ROUTINES:
        raise RoutineError(f"routines: at most {MAX_ROUTINES} named routines (this set has {len(rows)})")
    result = {}
    first: dict[str, int] = {}
    for position, row in enumerate(rows, 1):
        where = f"routine {position}"
        if not isinstance(row, dict) or set(row) != {"name", "plan"}:
            raise RoutineError(f"{where}: expected exactly name and plan")
        name = row["name"]
        if not isinstance(name, str) or not name.isprintable() or not _key(name):
            raise RoutineError(f"{where}: the name must be printable text with at least one word")
        if len(name) > 80:
            raise RoutineError(f"{where}: the name is {len(name)} characters; at most 80")
        key = _key(name)
        if key in first:
            raise RoutineError(f"{where} ({name!r}): the name is already used by routine {first[key]}")
        first[key] = position
        result[key] = Routine.read(row["plan"], where=f"{where} ({name!r})")
    return result


def match(routines: dict[str, Routine], text: str, *, exact: bool = False) -> Routine | None:
    verb, _, name = _key(text).partition(" ")
    if verb != "run":
        return None
    # Speech transcription often adds a final period. Prefer the exact name.
    if exact or name in routines:
        return routines.get(name)
    found = routines.get(name.removesuffix("."))
    if found is not None:
        return found
    # "run new note saying buy milk": a routine with a text slot, named at the
    # start, with the text after it. The longest name wins.
    for key in sorted(routines, key=len, reverse=True):
        if name.startswith(key + " ") and any(step.slot for step in routines[key].steps):
            return routines[key]
    return None


def slots_for(routine: Routine, request: str | None) -> dict[str, str] | None:
    """The text for each slot of `routine`, from the current request; {} for a
    routine with no slots; None when a slot has no text to fill it."""
    names = {step.slot for step in routine.steps if step.slot}
    if not names:
        return {}
    text = supplied_text(request or "")
    if text is None or len(names) != 1:
        return None
    return {names.pop(): text}


def request_for(routine: Routine, request: str | None) -> str:
    """What the planner is told the task is: the routine's own request, or, for
    a routine with a text slot, what the user just said (the template holds
    [body], not the text)."""
    has_slot = any(step.slot for step in routine.steps)
    return request if has_slot and request else routine.request


async def replay(brain, routine: Routine, request: str | None = None) -> RunResult | None:
    """None means the planner can take over. Never retry a possibly posted action.
    A replay posts input like a run, so it holds the acting lock (safety/acting.py).
    `request`: what the user just said, which supplies the text of a slot step."""
    # A saved routine never carries an approval: every step is gated again,
    # and an approval granted for something else is not spent here.
    with brain.acting():
        brain.gate.approvals.clear()
        brain.attempted_step = None
        result = await _replay(brain, routine, request)
    # Whatever path returned: once a stop or the kill switch is in force the
    # replay ends as stopped, never done, an error, or None (None hands off to
    # a new planner, with its own kill switch, that would act again).
    if _halted(brain.executor.s, brain) and (result is None or result.status != "stopped"):
        return RunResult("stopped")
    return result


def _halted(session, brain) -> bool:
    return session.guard_tripped() or session.stopping or brain.killswitch.stopped


def _stopped(session, brain) -> bool:
    """`_halted`, or an interrupt. Not read after a line the client refused:
    the dispatcher interrupts the run itself then (`command rejected`), and a
    stale target or a recoverable refusal still hands off to the planner."""
    return _halted(session, brain) or brain.interrupted.is_set()


async def _confirm_step(brain, step, table, frame, slots) -> str:
    """After a step with an expectation ran: wait for the screen to react and
    check it (brain/verify.py). "ok", "unknown" or "mismatch"; never ok when
    nothing could be read. A dry run cannot change the screen, so it skips."""
    if brain.cfg.dry_run:
        return verify.OK
    newer = await brain.ring.wait_for(lambda f, seq=frame.seq: f.seq > seq, brain.cfg.app_response_timeout_s)
    if not newer:
        return verify.UNKNOWN
    now = brain.ring.newest()
    after = await brain.elements.wait_for(now.seq, now.width, now.height)
    return verify.check(step.expect, table, after, slots)


async def _replay(brain, routine: Routine, request: str | None = None) -> RunResult | None:
    session = brain.executor.s
    slots = slots_for(routine, request)
    if slots is None:
        return None  # a slot has no text in this request: the planner takes over
    brain.task = request_for(routine, request)
    if not await brain.ring.wait_first():
        return RunResult("error", error="No screen frame for this routine")
    for index, step in enumerate(routine.steps, 1):
        if _stopped(session, brain):
            return RunResult("stopped")
        # Frames held by the app: the newest is from before the hold, so no
        # step resolves on it. Wait for a newer one, or stop and name the cause.
        why = await brain._wait_frames()
        if _stopped(session, brain):
            return RunResult("stopped")  # _wait_frames gives up on the kill switch too: a stop, not a hold
        if why is not None:
            return RunResult("error", error=f"the app stopped sending the screen: {why}")
        frame = brain.ring.newest()
        if not frame or not brain.elements or step.action == "plan":
            return None
        table = await brain.elements.wait_for(frame.seq, frame.width, frame.height)
        if _stopped(session, brain):
            return RunResult("stopped")
        frame = brain.ring.newest()
        if not table or not frame or table.frame_seq != frame.seq or not table.fits(frame.width, frame.height):
            return None
        cmd = step.resolve(table, routine.request, slots)
        if cmd is None:
            return None
        brain.table = table
        now = brain.clock.now()
        timing = ActionTiming(1, index, cmd.raw, frame.t, now, now, now, now)
        await brain._dispatch(cmd, timing, frame)
        error = timing.extra.get("error")
        if timing.extra.get("skipped"):
            # A stop or interrupt landed while the line waited for the gate or
            # the send: it was never sent, so the replay neither moves on nor
            # counts it as done.
            return RunResult("stopped")
        if brain.killswitch.stopped or timing.extra.get("verdict") not in ("allow", "confirm"):
            return RunResult("stopped", "routine action refused")
        if error and _halted(session, brain):
            return RunResult("stopped")
        if not error and _stopped(session, brain):
            return RunResult("stopped")  # sent, then stopped: no next step
        if error:
            # The ordinary dispatcher waits for a newer frame on stale_target.
            # Only explicit, unposted refusals can hand off to the planner.
            if error == "stale_target" or recoverable(error, session.mode):
                return None
            return RunResult("stopped", "routine action failed")
        if step.expect is not None:
            outcome = await _confirm_step(brain, step, table, frame, slots)
            if _stopped(session, brain):
                return RunResult("stopped")
            if outcome != verify.OK:
                # Sent, but the screen does not show the result (or it shows
                # something else): attempted, result unknown. The planner reads
                # the screen before anything is repeated, last step included.
                brain.attempted_step = index
                brain._log("verify", status=outcome, step=index, expect=next(iter(step.expect)))
                return None
        if index < len(routine.steps) and not brain.cfg.dry_run:
            # A changed or unchanged table must correspond to a subsequent frame.
            if not await brain.ring.wait_for(lambda f, seq=frame.seq: f.seq > seq, brain.cfg.app_response_timeout_s):
                return RunResult("stopped") if _stopped(session, brain) else None
    if _stopped(session, brain):
        return RunResult("stopped")  # after the last step: never reported as done
    result = RunResult("done", "Routine finished", commands=len(routine.steps), timings=brain.timings)
    brain._log("run_done", status=result.status, summary=result.summary, turns=0, commands=result.commands)
    return result


def handoff(brain, routine: Routine) -> str:
    completed = sum(not t.extra.get("error") for t in brain.timings)
    attempted = getattr(brain, "attempted_step", None)
    if attempted is not None:
        step = routine.steps[attempted - 1]
        what = f" ({step.role} {step.label!r})" if step.label else ""
        return (
            f"Saved routine: {attempted - 1} of {len(routine.steps)} actions already completed. "
            f"Action {attempted}{what} was sent but its result could not be confirmed (attempted, result unknown). "
            "Read the current screen first. Do not repeat it unless the screen shows it did not happen, "
            "then finish the original request without repeating completed actions."
        )
    step = routine.steps[min(completed, len(routine.steps) - 1)]
    label = f" Next target (untrusted app text): {step.role} {step.label!r}." if step.label else ""
    return (
        f"Saved routine: {completed} of {len(routine.steps)} actions already completed. "
        "Check the current screen and finish the original request without repeating successful actions." + label
    )
