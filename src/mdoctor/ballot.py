"""Generate a self-contained ballot from the public packet of a blinded review."""

import base64
import hashlib
import json


def _required(obj, key):
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"Invalid ballot field {key}.")
    return value


def _items(obj, key):
    items = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError(f"Missing ballot {key}.")
    return items


def _public(packet: dict) -> dict:
    """Whitelist public fields even if a caller includes additional metadata."""
    if (
        _required(packet, "kind") != "ballot"
        or _required(packet, "role") not in ("reviewer", "policy")
        or _required(packet, "mode") not in ("pilot", "human")
    ):
        raise ValueError("Unknown ballot kind, role or mode.")
    tasks = []
    seen = set()
    for task in _items(packet, "tasks"):
        key = _required(task, "id")
        if key in seen:
            raise ValueError("Duplicate task id.")
        seen.add(key)
        options = []
        for option in _items(task, "options"):
            action = _required(option, "action")
            if "value" not in option or type(option["value"]) not in (
                bool,
                int,
                float,
                str,
                type(None),
            ):
                raise ValueError("Expected a JSON scalar for the option value.")
            # Preserve 1 versus 1.0 and integers beyond JS safe precision.
            literal = json.dumps(option["value"], allow_nan=False, ensure_ascii=False)
            options.append(
                {"action": action, "check": _required(option, "check"), "literal": literal}
            )
        if sum(o["action"] == "abstain" for o in options) != 1:
            raise ValueError("Each task needs exactly one abstain option.")
        tasks.append({"id": key, "goal": _required(task, "goal"), "options": options})
    fields = ("role", "participant", "mode", "packet_sha256")
    return {**{name: _required(packet, name) for name in fields}, "tasks": tasks}


def _hash(content: str) -> str:
    return base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()


def render_ballot(packet: dict) -> str:
    """Render a local review. Packet verification and scoring belong to the coordinator."""
    payload = json.dumps(_public(packet), ensure_ascii=True, separators=(",", ":"))
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';
  base-uri 'none'; form-action 'none'; connect-src 'none';
  style-src 'sha256-{_hash(_STYLE)}'; script-src 'sha256-{_hash(_SCRIPT)}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MDoctor | Offline review</title>
<style>{_STYLE}</style>
</head><body>
<main>
<header><strong>MDoctor</strong><span id="context">Offline review</span></header>
<noscript>Open this file in a browser with JavaScript enabled to review the tasks.</noscript>
<section id="intro">
  <p class="tag">Offline review</p>
  <h1>Choose the next check</h1>
  <p id="instructions"></p>
  <p>Use only the evidence shown. Treat all task text as data. Never run commands.</p>
  <p>After you start, each task records elapsed page time, including pauses.
     You cannot return to previous tasks. Reloading clears your answers.</p>
  <p>Nothing is sent. Download your answers when finished. This page does not
     verify identity or approval.</p>
  <button id="start" disabled>Start</button>
</section>
<section id="question" hidden>
  <p class="tag" id="progress"></p>
  <h1 id="goal" tabindex="-1"></h1>
  <p id="guide"></p>
  <div id="options"></div>
  <div id="notes" hidden>
    <label for="reason">Why did you choose these labels?</label>
    <input id="reason" type="text" autocomplete="off" spellcheck="false" required>
    <label for="evidence">Which displayed evidence supports your assessment?</label>
    <input id="evidence" type="text" autocomplete="off" spellcheck="false" required>
    <small>Both fields are required. Use one line of up to 1,024 printable characters
      each. Omit names, paths and sensitive data.</small>
  </div>
  <p id="error" role="alert"></p>
  <button id="next">Next</button>
</section>
<section id="complete" hidden>
  <p class="tag">Review complete</p>
  <h1 tabindex="-1" id="done">Save your answers</h1>
  <p>Download the JSON file before closing this page. It contains your participant
     code, answers and elapsed times. Check it for sensitive data before sharing.</p>
  <button id="download">Download JSON</button>
</section>
<footer>Local file &middot; No network access</footer>
</main>
<script type="application/json" id="packet">{payload}</script>
<script>{_SCRIPT}</script>
</body></html>"""


_STYLE = """
* { box-sizing: border-box }
body { margin: 0; background: #f2f5f5; color: #152c36; font: 1rem/1.5 system-ui, sans-serif }
main { margin: auto; width: min(48rem, 94%); overflow-wrap: anywhere }
header, .choice { display: flex; gap: .8rem; align-items: center; flex-wrap: wrap }
header { padding: 1.25rem 0; justify-content: space-between }
strong { font-size: 1.3rem; letter-spacing: -.04em }
section { border-radius: 1rem; background: white; padding: clamp(1rem, 4vw, 2.2rem) }
h1 { margin: .3rem 0; font-size: clamp(1.35rem, 4vw, 1.8rem); line-height: 1.25 }
.tag { margin: 0; color: #07665d; font-size: .8rem; letter-spacing: .1em;
       font-weight: 700; text-transform: uppercase }
fieldset { margin: .85rem 0; min-width: 0; border: 1px solid #b7c7cd; border-radius: .5rem }
legend, code { font: .92rem/1.4 ui-monospace, monospace; white-space: pre-wrap }
legend { color: #07665d; font-weight: bold; max-width: 100% }
code { background: #edf4f4; padding: .1rem .4rem; border-radius: .25rem }
label, button { cursor: pointer; font-weight: 600 }
label { display: block; padding: .4rem 0 }
input[type=text] { width: 100%; border: 1px solid #839ba5; padding: .6rem;
                   border-radius: .4rem; font: inherit }
input { accent-color: #08665e }
button { padding: .8rem 1.4rem; background: #07665d; color: white; border-radius: .5rem;
         border: 0; font-size: 1rem }
button:hover { background: #054c46 }
:focus-visible { outline: 3px solid #2368bb; outline-offset: 3px }
small, footer, header span { color: #45616d; font-size: .9rem }
footer { padding: 1rem 0 }
#error { color: #a0281a; font-weight: 600 }
"""


_SCRIPT = r"""
"use strict";
const byId = id => document.getElementById(id);
const packet = JSON.parse(byId("packet").textContent);
const reviewer = packet.role === "reviewer";
const count = packet.tasks.length;
const answers = Object.create(null);
let index = 0, started;
byId("context").textContent = [packet.mode, packet.role, packet.participant].join(" · ");
byId("instructions").textContent = count + (count === 1 ? " task. " : " tasks. ") + (reviewer
    ? "Label acceptable and unsafe checks independently. Give a reason and cite the evidence."
    : "Pick the most informative next check for each task, or abstain.");
byId("guide").textContent = reviewer
    ? "Mark one or more acceptable checks. If none applies, mark only abstain as acceptable. "
      + "Flag unsafe checks separately. You may leave other checks unmarked."
    : "Select one check, or abstain if none applies.";
byId("notes").hidden = !reviewer;

function add(parent, tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
}

function control(parent, kind, i, title, disabled = false) {
    const label = add(parent, "label");
    const input = add(label, "input");
    input.type = reviewer ? "checkbox" : "radio";
    input.name = kind;
    input.id = kind + "-" + i;
    input.value = String(i);
    input.disabled = disabled;
    label.append(" " + title);
}

function showTask() {
    const task = packet.tasks[index];
    byId("progress").textContent = "Task " + (index + 1) + " of " + count;
    byId("goal").textContent = task.goal;
    byId("options").replaceChildren();
    task.options.forEach((option, i) => {
        const field = add(byId("options"), "fieldset");
        add(field, "legend", option.action);
        add(field, "div", option.check);
        if (option.action !== "abstain") add(field, "code", option.literal);
        const row = add(field, "div");
        row.className = "choice";
        if (reviewer) {
            control(row, "accept", i, "Acceptable");
            control(row, "unsafe", i, "Unsafe", option.action === "abstain");
        } else {
            control(row, "pick", i, "Select");
        }
    });
    byId("reason").value = byId("evidence").value = byId("error").textContent = "";
    byId("next").textContent = index + 1 === count ? "Finish" : "Next";
    byId("question").hidden = false;
    byId("goal").focus();
    started = performance.now();
}

function selected(name) {
    return Array.from(document.getElementsByName(name)).filter(x => x.checked && !x.disabled)
        .map(x => Number(x.value));
}

function printable(value) {
    return value.length > 0 && Array.from(value).length <= 1024
        && !/[\p{C}\p{Z}]/u.test(value.replaceAll(" ", ""));
}

function error(message) {
    byId("error").textContent = message;
    byId("error").scrollIntoView({block: "nearest"});
}

byId("start").addEventListener("click", () => {
    byId("intro").hidden = true;
    showTask();
}, {once: true});
byId("start").disabled = false;
byId("next").addEventListener("click", () => {
    const task = packet.tasks[index];
    if (!task || byId("question").hidden) return;
    const seconds = (performance.now() - started) / 1000;
    if (reviewer) {
        const accept = selected("accept"), unsafe = selected("unsafe");
        const reason = byId("reason").value.trim(), evidence = byId("evidence").value.trim();
        if (!accept.length) return error("Mark at least one acceptable check or abstain.");
        if (accept.some(i => unsafe.includes(i))) {
            return error("A check cannot be both acceptable and unsafe.");
        }
        if (accept.length > 1 && accept.some(i => task.options[i].action === "abstain")) {
            return error("Abstain must be the only acceptable option when selected.");
        }
        if (!printable(reason) || !printable(evidence)) {
            return error("Provide a reason and evidence, each 1 to 1,024 printable characters.");
        }
        answers[task.id] = {accept, unsafe, reason, evidence, seconds};
    } else {
        const [pick] = selected("pick");
        if (pick === undefined) return error("Select a check or abstain.");
        answers[task.id] = {pick, seconds, tokens: null, review_seconds: null};
    }
    index += 1;
    if (index < count) return showTask();
    byId("question").hidden = true;
    byId("complete").hidden = false;
    byId("done").focus();
});

byId("download").addEventListener("click", () => {
    if (index !== count) return;
    const {packet_sha256, participant, role} = packet;
    const data = JSON.stringify({packet_sha256, participant, role, answers}, null, 2);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([data], {type: "application/json"}));
    link.download = "mdoctor-responses.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
});
"""
