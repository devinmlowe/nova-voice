"""Backchannel timing policy for issue #7.

A cascade cannot speak while it listens, so the substitute for "uh-huh" is a
short pre-rendered filler played into a mid-turn pause. This module decides
only *when*; where the audio is injected is the caller's business.

A filler fires in a pause that is long enough to be a pause (`gap_secs`) and
still shorter than the VAD's end-of-turn silence (`end_of_turn_secs`), once
the talker has spoken for `min_speech_secs` this turn, at most once per pause,
`max_per_turn` times per turn, `cooldown_secs` apart, and never while the
assistant itself is speaking. Silence reaching `end_of_turn_secs` ends the
turn and resets the per-turn budget.
"""
from __future__ import annotations

_EPS = 1e-9
_MAX_FRAME_SECS = 0.1  # a gap in the frame clock is not speech or silence


class BackchannelPolicy:
    def __init__(self, *, min_speech_secs: float = 2.0, gap_secs: float = 0.24,
                 end_of_turn_secs: float = 0.42, cooldown_secs: float = 4.0,
                 max_per_turn: int = 2):
        self.min_speech_secs = min_speech_secs
        self.gap_secs = gap_secs
        self.end_of_turn_secs = end_of_turn_secs
        self.cooldown_secs = cooldown_secs
        self.max_per_turn = max_per_turn
        self._assistant_speaking = False
        self._last_t: float | None = None
        self._last_fire: float | None = None
        self._reset_turn()

    def _reset_turn(self) -> None:
        self._speech_secs = 0.0
        self._count = 0
        self._silence_start: float | None = None
        self._fired_this_pause = False

    def set_assistant_speaking(self, speaking: bool) -> None:
        self._assistant_speaking = speaking

    def on_frame(self, is_speech: bool, t: float) -> bool:
        """Feed one VAD frame ending at time `t` (seconds). True = play a filler now."""
        dt = 0.0 if self._last_t is None else min(max(t - self._last_t, 0.0), _MAX_FRAME_SECS)
        frame_start = t - dt
        self._last_t = t
        if is_speech:
            self._silence_start = None
            self._fired_this_pause = False
            self._speech_secs += dt
            return False
        if self._silence_start is None:
            self._silence_start = frame_start
        silence = t - self._silence_start
        if silence + _EPS >= self.end_of_turn_secs:
            self._reset_turn()
            self._silence_start = t - silence  # still the same pause
            self._fired_this_pause = True  # turn is over: nothing more to answer
            return False
        if (self._assistant_speaking or self._fired_this_pause
                or self._count >= self.max_per_turn
                or self._speech_secs + _EPS < self.min_speech_secs
                or silence + _EPS < self.gap_secs):
            return False
        if self._last_fire is not None and t - self._last_fire + _EPS < self.cooldown_secs:
            return False
        self._fired_this_pause = True
        self._count += 1
        self._last_fire = t
        return True
