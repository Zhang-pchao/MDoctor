from hashlib import sha256

import pytest

from mdoctor.prospective import prospective, prospective_lines
from prospective_pilot import make_pilot


@pytest.fixture
def docs():
    return make_pilot()[0]


def test_pilot_known_answers():
    d, tables = make_pilot()
    for task in d["plan"]["tasks"]:
        assert sha256(tables[task["id"]].encode()).hexdigest() == task["file_sha256"]
    assert d["registration"]["status"] == "registered"
    assert d["lock"]["status"] == "locked"
    r = d["summary"]
    assert r["status"] == "pilot" and r["disputes"] == ["case0"]
    assert (r["tasks"], r["families"]) == (7, 6)
    assert r["new_harm_families"] == ["family1"]
    # Upper Clopper-Pearson endpoint solves P(X <= 1) = .025, X ~ Bin(6, p).
    p = r["added_risk_upper"]
    assert (1 - p) ** 6 + 6 * p * (1 - p) ** 5 == pytest.approx(0.025)
    assert list(r["gain_seconds"]["by_family"].values()) == [7.5, 55, -40, -40, 15, 15]
    assert r["gain_seconds"]["median"] == 11.25
    assert r["gain_seconds"]["median_interval"]["lower"] == -40
    assert r["gain_seconds"]["median_interval"]["upper"] == 55
    for row in r["summary"].values():
        assert row["disputed"] == 1 and row["denominator"] == 7
        assert row["outcomes"]["case0"]["penalized_seconds"] == 90
        assert row["cost"]["review_seconds"] == 70
    assert r["summary"]["manual"]["timeout"] == 1
    assert r["summary"]["agent"]["error"] == 1
    a = r["summary"]["assisted"]
    assert a["accepted_on_time"] == 4
    assert a["abstained"] == a["excess_tokens"] == a["late"] == 1
    assert a["unsafe"] == a["false_clearance"] == 1
    assert "Disputes retained 1/7" in list(prospective_lines(r))


@pytest.mark.parametrize(
    "key,value",
    [
        ("version", True),
        ("mode", "human"),
        ("permissions_confirmed", 0),
        ("reviewers", ["r1", "R1"]),
        ("stop", "when_fast"),
        ("model", ""),
        ("shared_tools", ["MDoctor"]),
        ("token_budget", True),
        ("deadline_seconds", 5),
        ("min_gain_seconds", 0),
        ("max_added_risk", 1),
        ("settings_sha256", None),
        ("prompt_sha256", "a"),
        ("mdoctor_sha256", "Z" * 64),
        ("tasks", []),
    ],
)
def test_invalid_registration(docs, key, value):
    with pytest.raises(ValueError):
        prospective({**docs["plan"], key: value})


@pytest.mark.parametrize(
    "key",
    [
        "families",
        "parents",
        "files",
        "reviewer",
        "participant",
        "id",
        "parent",
        "file_sha256",
        "duplicate",
    ],
)
def test_exclusions(docs, key):
    p = docs["plan"]
    a, _, b = p["tasks"][:3]
    if key in p["prior"]:
        field = {"families": "family", "parents": "parent", "files": "file_sha256"}[key]
        p["prior"][key] = [a[field]]
    elif key in ("reviewer", "participant"):
        a["participants"]["manual"] = "R1" if key == "reviewer" else "AGENT2"
    elif key == "duplicate":
        b.update(parent=a["parent"], family=a["family"], file_sha256=a["file_sha256"])
    else:
        b[key] = a[key]
    with pytest.raises(ValueError):
        prospective(p)


def test_stale_registration_and_vote(docs):
    p, r = docs["plan"], docs["results"]
    with pytest.raises(ValueError, match="registration"):
        prospective({**p, "model": "new"}, r)
    r["votes"]["r1"]["case1"]["reason"] = "Changed"
    with pytest.raises(ValueError, match="lock"):
        prospective(p, r)


@pytest.mark.parametrize(
    "key,value",
    [
        ("participant", "agent0"),
        ("pick", "unknown"),
        ("seconds", float("nan")),
        ("tokens", True),
        ("review_seconds", 71),
        ("pick", "timeout"),
        ("tokens", 1),
    ],
)
def test_bad_attempt(docs, key, value):
    r = docs["results"]
    r["attempts"]["manual"]["case0"][key] = value
    with pytest.raises(ValueError):
        prospective(docs["plan"], r)


@pytest.mark.parametrize("part", ["votes", "attempts", "label", "arm"])
def test_no_dropped_disagreements(docs, part):
    r = docs["results"]
    if part == "votes":
        del r["votes"]["r1"]["case0"]
    elif part == "attempts":
        del r["attempts"]["agent"]["case0"]
    elif part == "label":
        r["votes"]["r1"]["case0"]["accept"] = ["finish_check"]
    else:
        del r["attempts"]["manual"]
    with pytest.raises(ValueError):
        prospective(docs["plan"], r)


def test_small_sample_and_declared_mode(docs):
    p, r = docs["plan"], docs["results"]
    p.update(mode="human", permissions_confirmed=True, max_added_risk=0.99)
    for task in p["tasks"]:
        task["family"] = "shared"
    r["registration_sha256"] = prospective(p)["registration_sha256"]
    v = {**r, "attempts": None, "lock_sha256": None}
    r["lock_sha256"] = prospective(p, v)["lock_sha256"]
    report = prospective(p, r)
    assert report["status"] == "review"
    assert report["gain_seconds"]["median_interval"] is None
    assert report["added_risk_upper"] == 1
