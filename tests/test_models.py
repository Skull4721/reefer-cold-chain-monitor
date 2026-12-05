import pytest

from coldchain.models import ValidationError, parse_reading


def valid(**overrides):
    payload = {"trailer_id": "TRL-1", "ts": 1_700_000_000, "temp_f": 35.0, "profile": "chilled"}
    payload.update(overrides)
    return payload


def test_parses_valid_reading():
    r = parse_reading(valid(door_open=True, lat=44.08, lon=-103.23))
    assert r.trailer_id == "TRL-1"
    assert r.in_range
    assert r.door_open is True
    assert r.band == (33.0, 38.0)


def test_out_of_band_reading_is_valid_but_not_in_range():
    assert not parse_reading(valid(temp_f=41.2)).in_range


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"trailer_id": ""}, "trailer_id"),
        ({"trailer_id": None}, "missing"),
        ({"ts": -5}, "ts"),
        ({"ts": True}, "ts"),
        ({"temp_f": "cold"}, "temp_f"),
        ({"temp_f": 500}, "physical range"),
        ({"profile": "lukewarm"}, "unknown profile"),
        ({"door_open": "yes"}, "door_open"),
        ({"lat": 123}, "lat"),
    ],
)
def test_rejects_bad_input(overrides, message):
    with pytest.raises(ValidationError, match=message):
        parse_reading(valid(**overrides))


def test_rejects_non_object():
    with pytest.raises(ValidationError):
        parse_reading(["not", "an", "object"])
