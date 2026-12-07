import atlas


def test_concurrency_error_detection():
    err = {"error": {"status": 400, "code": 102,
                     "detail": "You are not permitted to run more than 100 concurrent measurements"}}
    assert atlas._is_concurrency_error(err)
    assert not atlas._is_concurrency_error({"error": {"status": 400, "code": 104, "detail": "bad target"}})


def test_wait_for_capacity_blocks_until_room(monkeypatch):
    counts = iter([180, 120, 60])
    monkeypatch.setattr(atlas, "running_count", lambda key: next(counts))
    monkeypatch.setattr(atlas.time, "sleep", lambda s: None)
    atlas.wait_for_capacity("k", 35)          # 180, 120 too many; 60 + 35 <= 100
    assert next(counts, None) is None


def test_create_measurement_retries_after_concurrency_error(monkeypatch):
    calls = []

    def fake_request(url, data=None, api_key=None, errors=None, **kw):
        calls.append(url)
        if len(calls) == 1:
            errors.append({"error": {"code": 102, "detail": "concurrent"}})
            return None
        return {"measurements": [42]}

    monkeypatch.setattr(atlas, "_request", fake_request)
    monkeypatch.setattr(atlas, "wait_for_capacity", lambda key, needed: None)
    assert atlas.create_sslcert("a.com", [1, 2], "k", "b", "d") == 42
    assert len(calls) == 2


def test_wait_for_stops_measurements_whose_results_are_in(monkeypatch):
    stopped = []
    monkeypatch.setattr(atlas, "get_measurement",
                        lambda mid: {"status": {"id": 2}, "probes_scheduled": 5})
    monkeypatch.setattr(atlas, "get_results", lambda mid: [{}] * 5)
    monkeypatch.setattr(atlas, "stop", lambda mid, key: stopped.append(mid))
    atlas.wait_for([7, 8], api_key="k")
    assert sorted(stopped) == [7, 8]


def test_create_measurement_backs_off_on_per_target_limit(monkeypatch):
    calls, slept = [], []

    def fake_request(url, data=None, api_key=None, errors=None, **kw):
        calls.append(url)
        if len(calls) <= 2:
            errors.append({"error": {"code": 102, "detail":
                "We do not allow more than 25 concurrent measurements to the same target: 185.93.159.17."}})
            return None
        return {"measurements": [7]}

    monkeypatch.setattr(atlas, "_request", fake_request)
    monkeypatch.setattr(atlas.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(atlas, "wait_for_capacity", lambda key, needed: (_ for _ in ()).throw(AssertionError))
    assert atlas.create_sslcert("185.93.159.17", [1], "k", "b", "d") == 7
    assert slept == [atlas.TARGET_BACKOFF_S] * 2      # backed off, didn't treat it as the account limit


def test_create_measurement_gives_up_after_target_retries(monkeypatch):
    def fake_request(url, data=None, api_key=None, errors=None, **kw):
        errors.append({"error": {"code": 102, "detail": "to the same target"}})
        return None

    monkeypatch.setattr(atlas, "_request", fake_request)
    monkeypatch.setattr(atlas.time, "sleep", lambda s: None)
    monkeypatch.setattr(atlas, "wait_for_capacity", lambda key, needed: None)
    assert atlas.create_sslcert("x", [1], "k", "b", "d") is None


def test_unresolvable_target_is_not_a_concurrency_error():
    err = {"error": {"status": 400, "code": 102, "detail": "This target cannot be resolved"}}
    assert not atlas._is_concurrency_error(err) and not atlas._is_target_limit_error(err)
