from coldchain.models import parse_reading
from simulate import generate


def test_simulator_output_passes_validation():
    batches = list(generate(10, 60, seed=3, start_ts=1_700_000_000))
    assert len(batches) == 60
    for batch in batches:
        assert len(batch) == 10
        for raw in batch:
            parse_reading(raw)  # raises if invalid


def test_simulator_is_deterministic_with_seed():
    a = list(generate(5, 30, seed=42, start_ts=1))
    b = list(generate(5, 30, seed=42, start_ts=1))
    assert a == b


def test_forced_failure_warms_trailer():
    batches = list(generate(3, 60, seed=1, start_ts=1, failure_rate=0, door_rate=0,
                            force_failure="TRL-1001"))
    temps = [b[0]["temp_f"] for b in batches]
    assert max(temps[10:]) > temps[9] + 5
