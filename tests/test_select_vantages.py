import select_vantages


def _probe(pid, asn, tagged, since="2026-01-01"):
    tags = [{"slug": "system-ipv4-works"}] if tagged else []
    return {"id": pid, "asn_v4": asn, "tags": tags, "status": {"since": since},
            "geometry": {"coordinates": [0, 0]}}


def test_select_probes_prefers_distinct_asns():
    cands = [_probe(i, asn, True) for i, asn in enumerate([1, 1, 1, 2, 3, 4, 5])]
    assert sorted(p["asn_v4"] for p in select_vantages.select_probes(cands)) == [1, 2, 3, 4, 5]


def test_select_probes_tag_filters_only_when_enough():
    tagged = [_probe(i, i, True) for i in range(5)]
    untagged = [_probe(100, 100, False, since="2000-01-01")]
    assert 100 not in [p["id"] for p in select_vantages.select_probes(tagged + untagged)]
    # With too few tagged probes, untagged ones fill in after the tagged ones.
    chosen = select_vantages.select_probes(tagged[:2] + untagged)
    assert [p["id"] for p in chosen] == [0, 1, 100]
