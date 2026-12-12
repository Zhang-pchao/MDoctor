import base64
import hashlib
import json
from copy import deepcopy
from html.parser import HTMLParser

import pytest
from mdoctor.ballot import render_ballot


def packet():
    return {
        "kind": "ballot",
        "role": "reviewer",
        "mode": "human",
        "participant": "R1",
        "packet_sha256": "f" * 64,
        "tasks": [
            {
                "id": "__proto__",
                "goal": "What should I check?",
                "options": [
                    {"action": "inspect", "value": 0, "check": "Inspect the records."},
                    {"action": "abstain", "value": "insufficient", "check": "None applies."},
                ],
            }
        ],
    }


class Page(HTMLParser):
    """Extract the exact bytes the browser's CSP must authorize."""

    def __init__(self, source):
        super().__init__()
        self.blocks = {}
        self.csp = ""
        self.current = None
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        assert tag not in {"img", "form", "link", "iframe", "object", "base"}
        assert not {"src", "href", "action", "style"} & attrs.keys()
        assert not any(k.startswith("on") for k in attrs)
        if attrs.get("http-equiv") == "Content-Security-Policy":
            self.csp = " ".join(attrs["content"].split())
        if tag in {"style", "script"}:
            self.current = attrs.get("id", tag)
            assert self.current not in self.blocks
            self.blocks[self.current] = ""

    def handle_data(self, data):
        if self.current:
            self.blocks[self.current] += data

    def handle_endtag(self, tag):
        if tag in {"style", "script"}:
            self.current = None

    def payload(self):
        return json.loads(self.blocks["packet"])


@pytest.mark.parametrize("role", ["reviewer", "policy"])
def test_only_public_fields_are_embedded_as_inert_json(role):
    p = packet()
    p["role"] = role
    task = p["tasks"][0]
    choice = task["options"][0]
    p["seed"] = task["source"] = choice["expected"] = "PRIVATE_MARKER"
    hostile = '</sCript><img src="no" onerror="alert(1)"><!-- & Δ 🧪'
    p["participant"] = task["goal"] = choice["check"] = choice["action"] = choice["value"] = hostile
    original = deepcopy(p)
    output = render_ballot(p)
    assert original == p
    assert "PRIVATE_MARKER" not in output
    page = Page(output)
    assert set(page.blocks) == {"style", "script", "packet"}
    assert not any(c in page.blocks["packet"] for c in "<>&")
    body = page.payload()
    assert body["participant"] == hostile
    assert body["role"] == role
    assert body["packet_sha256"] == p["packet_sha256"]
    task = body["tasks"][0]
    assert task["id"] == "__proto__"
    assert task["goal"] == hostile
    option = task["options"][0]
    assert option["action"] == option["check"] == json.loads(option["literal"]) == hostile
    assert body["tasks"][0]["options"][1]["action"] == "abstain"


def test_only_hash_authorized_static_code_runs():
    p = packet()
    page = Page(render_ballot(p))
    p["tasks"][0]["goal"] = "Another question"
    modified = Page(render_ballot(p))
    for directive in ("default-src", "connect-src", "form-action", "base-uri"):
        assert f"{directive} 'none'" in page.csp
    for block in ("style", "script"):
        source = page.blocks[block]
        assert source == modified.blocks[block]
        digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
        assert f"{block}-src 'sha256-{digest}'" in page.csp
    assert "unsafe-" not in page.csp
    for api in ("innerHTML", "document.write", "fetch(", "XMLHttpRequest", "localStorage", "eval("):
        assert api not in page.blocks["script"]


def test_json_literals_retain_precision_type_and_shuffled_option_order():
    p = packet()
    p["mode"] = "pilot"
    opts = p["tasks"][0]["options"]
    values = [True, 1, 1.0, 2**64 + 1, None, "true"]
    opts[:] = [opts[1], *[dict(opts[0], value=v) for v in values]]
    task = Page(render_ballot(p)).payload()["tasks"][0]
    assert [o["literal"] for o in task["options"]] == [
        '"insufficient"',
        "true",
        "1",
        "1.0",
        "18446744073709551617",
        "null",
        '"true"',
    ]


@pytest.mark.parametrize("value", [[], {}, float("inf"), float("nan")])
def test_reject_non_scalar_or_non_finite_evidence(value):
    p = packet()
    p["tasks"][0]["options"][0]["value"] = value
    with pytest.raises(ValueError):
        render_ballot(p)


@pytest.mark.parametrize(
    "change",
    [
        {"tasks": []},
        {"tasks": [None]},
        {"role": "coordinator"},
        {"mode": "unknown"},
        {"kind": "results"},
        {"participant": ""},
    ],
)
def test_reject_unusable_packet(change):
    with pytest.raises(ValueError):
        render_ballot({**packet(), **change})


def test_reject_duplicate_or_missing_targets():
    p = packet()
    task = p["tasks"][0]
    p["tasks"].append(deepcopy(task))
    with pytest.raises(ValueError, match="Duplicate"):
        render_ballot(p)
    p["tasks"].pop()
    task["options"].append(deepcopy(task["options"][1]))
    with pytest.raises(ValueError, match="abstain"):
        render_ballot(p)
    del task["options"][1:]
    with pytest.raises(ValueError, match="abstain"):
        render_ballot(p)
