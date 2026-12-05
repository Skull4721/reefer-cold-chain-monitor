from coldchain.models import Reading
from coldchain.rules import RuleConfig, evaluate

CFG = RuleConfig(temp_grace_seconds=600, door_grace_seconds=900)
T0 = 1_700_000_000


def reading(minute, temp, door=False, profile="chilled"):
    return Reading(trailer_id="TRL-1", ts=T0 + minute * 60, temp_f=temp, profile=profile,
                   door_open=door)


def run(readings):
    state, alerts = None, []
    for r in readings:
        result = evaluate(state, r, CFG)
        state = result.state
        alerts.extend(result.alerts)
    return state, alerts


def test_in_range_produces_no_alerts():
    state, alerts = run([reading(m, 35.0) for m in range(30)])
    assert alerts == []
    assert state.out_of_range_since is None


def test_short_spike_under_grace_period_is_ignored():
    readings = [reading(0, 35)] + [reading(m, 41) for m in range(1, 9)] + [reading(9, 35)]
    _, alerts = run(readings)
    assert alerts == []


def test_sustained_breach_alerts_exactly_once():
    readings = [reading(0, 35)] + [reading(m, 42) for m in range(1, 40)]
    state, alerts = run(readings)
    assert [a.kind for a in alerts] == ["TEMP_BREACH"]
    assert alerts[0].ts == T0 + 11 * 60  # first reading 10 min after breach began
    assert alerts[0].details["minutes_out_of_range"] == 10
    assert state.temp_alert_active


def test_recovery_sends_notice_and_resets():
    readings = [reading(m, 42) for m in range(0, 15)] + [reading(15, 36)]
    state, alerts = run(readings)
    assert [a.kind for a in alerts] == ["TEMP_BREACH", "TEMP_RECOVERED"]
    assert not state.temp_alert_active
    assert state.out_of_range_since is None


def test_second_incident_alerts_again():
    readings = (
        [reading(m, 42) for m in range(0, 12)]
        + [reading(12, 35)]
        + [reading(m, 42) for m in range(13, 30)]
    )
    _, alerts = run(readings)
    assert [a.kind for a in alerts] == ["TEMP_BREACH", "TEMP_RECOVERED", "TEMP_BREACH"]


def test_frozen_profile_too_warm():
    _, alerts = run([reading(m, 5.0, profile="frozen") for m in range(0, 11)])
    assert [a.kind for a in alerts] == ["TEMP_BREACH"]


def test_door_open_too_long_then_closed():
    readings = [reading(m, 35, door=True) for m in range(0, 20)] + [reading(20, 35)]
    _, alerts = run(readings)
    assert [a.kind for a in alerts] == ["DOOR_OPEN_TOO_LONG", "DOOR_CLOSED"]


def test_brief_door_open_does_not_send_closed_notice():
    readings = [reading(m, 35, door=True) for m in range(0, 5)] + [reading(5, 35)]
    _, alerts = run(readings)
    assert alerts == []


def test_out_of_order_reading_is_ignored():
    state, _ = run([reading(0, 35), reading(5, 35)])
    result = evaluate(state, reading(3, 60), CFG)
    assert result.stale
    assert result.alerts == []
    assert result.state.last_temp_f == 35
