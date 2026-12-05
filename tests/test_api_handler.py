import json

from coldchain.api_handler import route
from coldchain.models import Reading
from coldchain.rules import RuleConfig, evaluate
from coldchain.storage import InMemoryRepository

T0 = 1_700_000_000


def seeded_repo():
    repo = InMemoryRepository()
    cfg = RuleConfig()
    for tid, temp in (("TRL-1", 35.0), ("TRL-2", 50.0)):
        state = None
        readings = [Reading(tid, T0 + m * 60, temp, "chilled") for m in range(30)]
        repo.save_readings(readings)
        for r in readings:
            state = evaluate(state, r, cfg).state
        repo.save_state(state, 0)
    return repo


def call(repo, route_key, now=T0 + 30 * 60, **event):
    resp = route({"routeKey": route_key, **event}, repo, now_fn=lambda: now)
    return resp["statusCode"], json.loads(resp["body"])


def test_list_trailers_with_status_counts():
    status, body = call(seeded_repo(), "GET /trailers")
    assert status == 200
    by_id = {t["trailer_id"]: t for t in body["trailers"]}
    assert by_id["TRL-1"]["status"] == "OK"
    assert by_id["TRL-2"]["status"] == "ALERT"
    assert body["counts"] == {"OK": 1, "ALERT": 1}


def test_trailer_goes_offline_when_silent():
    _, body = call(seeded_repo(), "GET /trailers", now=T0 + 3 * 3600)
    assert {t["status"] for t in body["trailers"]} == {"OFFLINE", "ALERT"}


def test_readings_window():
    status, body = call(
        seeded_repo(),
        "GET /trailers/{trailer_id}/readings",
        pathParameters={"trailer_id": "TRL-1"},
        queryStringParameters={"minutes": "10"},
    )
    assert status == 200
    assert len(body["readings"]) == 10
    assert body["readings"][0]["ts"] < body["readings"][-1]["ts"]


def test_readings_validation_and_404():
    repo = seeded_repo()
    assert call(repo, "GET /trailers/{trailer_id}/readings", pathParameters={"trailer_id": "TRL-1"},
                queryStringParameters={"minutes": "abc"})[0] == 400
    assert call(repo, "GET /trailers/{trailer_id}/readings", pathParameters={"trailer_id": "TRL-1"},
                queryStringParameters={"minutes": "99999"})[0] == 400
    assert call(repo, "GET /trailers/{trailer_id}/readings",
                pathParameters={"trailer_id": "NOPE"})[0] == 404
    assert call(repo, "DELETE /trailers")[0] == 404
