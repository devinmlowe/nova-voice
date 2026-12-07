"""Backchannel timing policy (#7): when to drop an "mm-hmm" into a pause."""
from cascade.backchannel import BackchannelPolicy

FRAME = 0.02  # 20 ms frames


def feed(policy, pattern, t0=0.0):
    """pattern: list of (is_speech, seconds). Returns times a filler fired."""
    fired, t = [], t0
    for speech, secs in pattern:
        for _ in range(round(secs / FRAME)):
            t += FRAME
            if policy.on_frame(speech, t):
                fired.append(round(t, 2))
    return fired


def policy(**kw):
    base = {"min_speech_secs": 2.0, "gap_secs": 0.24, "end_of_turn_secs": 0.42,
            "cooldown_secs": 4.0, "max_per_turn": 2}
    base.update(kw)
    return BackchannelPolicy(**base)


def test_fires_in_a_mid_turn_pause_after_enough_speech():
    fired = feed(policy(), [(True, 2.5), (False, 0.3), (True, 1.0)])
    assert fired == [2.74]


def test_no_filler_before_the_talker_has_said_enough():
    assert feed(policy(), [(True, 1.0), (False, 0.3), (True, 1.0)]) == []


def test_fires_once_per_pause():
    assert len(feed(policy(), [(True, 2.5), (False, 0.4), (True, 0.5)])) == 1


def test_short_breath_does_not_fire():
    assert feed(policy(), [(True, 2.5), (False, 0.1), (True, 1.0)]) == []


def test_cooldown_between_fillers():
    p = [(True, 2.5), (False, 0.3), (True, 1.0), (False, 0.3), (True, 1.0)]
    assert len(feed(policy(), p)) == 1


def test_capped_per_turn_and_reset_by_end_of_turn():
    talk = [(True, 2.5), (False, 0.3)] * 4
    p = policy(cooldown_secs=0.0, max_per_turn=2)
    assert len(feed(p, talk)) == 2
    feed(p, [(False, 1.0)], t0=20.0)  # silence past end_of_turn ends the turn
    assert len(feed(p, talk, t0=100.0)) == 2


def test_never_fires_at_or_past_end_of_turn():
    p = policy(gap_secs=0.5, end_of_turn_secs=0.42)
    assert feed(p, [(True, 3.0), (False, 1.0)]) == []


def test_disabled_while_assistant_is_speaking():
    p = policy()
    p.set_assistant_speaking(True)
    assert feed(p, [(True, 2.5), (False, 0.3)]) == []
