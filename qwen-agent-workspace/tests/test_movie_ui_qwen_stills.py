"""Tests for the Qwen stills of shots mode without a seed image, movie-ui side
(docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QST15-QST24): the Compose fields, flag and argv,
V1 rules 8, 12f and 12h, the server's 400 and 409, the batch levels, group, merge and copy list, and the page's
Qwen-Image-2.1 stills engine.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_stills.py

No test loads a model, renders, dispatches a job or contacts a server other than the in-test 127.0.0.1 one; the
page tests evaluate app.js code with node when it is installed. Stdlib, PIL and pytest.
"""

import json
import os
import re
import shutil
import subprocess

import pytest

import movie_ui_testutil as mt
import movie_ui_batch as batch
import movie_ui_lib as lib
import movie_ui_seedgen as seedgen
import test_ltx_movie_qwen_stills as lqs
import test_ltx_movie_shots_seed as sse
import test_movie_ui_shots_seed as uss
from test_movie_ui_shots_seed import v1_env  # noqa: F401
from test_movie_ui_qwen_edit import _clean_env, _compose, _function, _job, _probe, _upload, env  # noqa: F401
from test_movie_ui_shots_zimage import FAKE_DOM, _compose_page_code, _node, _page

WS = mt.WS
UNC = [{"id": "uncensored", "scale": 1.0}]
QS = dict(mode="shots", qwen_stills_model="qwen21-q4", qwen_stills_loras=[{"id": "uncensored", "scale": 1.0}])
RULE_8 = ("stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 picture made from its "
          "Image: text")
RULE_12F = ("the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode with a "
            "Qwen stills model")
QWEN21_ONLY = ("qwen stills model must be qwen21-q4, qwen21-q8 or qwen21-bf16: Qwen-Image-Edit-2511 cannot make a "
               "still from text alone")
NO_SEED = ("a qwen stills model cannot be combined with a seed image: with a seed, the seed edit model chooses the "
           "stills engine")
STILLS = [{"id": None, "path": "/a.safetensors", "strength": 1, "kind": None}]
BOX = ('    <div id="c-st-qwen-box" class="wide" hidden>\n'
       '      <label>Every panel\'s still with <select id="c-st-qwen-model"></select></label>\n'
       '      <span id="c-st-steps" class="muted"></span>\n'
       '      <div id="c-st-loras" class="se-loras"></div>\n'
       '      <p id="c-st-qwen-note" class="muted"></p>\n')
LISTED = '      const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });\n'
LISTENER = ('    $("#c-engine").addEventListener("change", function () {\n'
            '      // Qwen stills spec 2.8: the choice of a shots movie without a seed is kept apart from the seeded one.\n'
            '      const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;\n'
            '      if ($("#c-mode").value === "shots" && !seeded) { S.composeStillsEngine = $("#c-engine").value; }\n'
            '      else { S.composeEngine = $("#c-engine").value; }\n'
            '    });\n')
FILL_LINE = ('    S.composeStillsEngine = f.mode === "shots" && !f.seed_upload && f.qwen_stills_model ? "qwen" : "zimage";'
             '   // Qwen stills spec 2.8\n')
QWEN_NOTE = ("Every panel's still is a Qwen-Image-2.1 picture made from its own Image: text, with no reference picture; "
             "Z-Image and its stills LoRAs are not used. Pick the model and LoRAs below.")


# --- QST15 (2.7): fields, flag, argv -----------------------------------------------------------------------------

def test_qst15_fields_flag_and_argv(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]
    keys = list(lib.DEFAULT_FIELDS)
    assert lib.DEFAULT_FIELDS["qwen_stills_model"] is None and lib.DEFAULT_FIELDS["qwen_stills_loras"] is None
    assert keys[keys.index("stills_loras") + 1:keys.index("stills_loras") + 3] == ["qwen_stills_model",
                                                                                  "qwen_stills_loras"]
    flags = [k for k, _f in lib.FIELD_FLAGS]
    assert dict(lib.FIELD_FLAGS)["qwen_stills"] == ("--qwen-stills-model", "--qwen-stills-lora")
    assert flags[flags.index("stills_loras") + 1] == "qwen_stills"
    assert lib.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")
    f = mt.fields(ws, action="movie", **QS)
    argv = lib.build_argv(f, ws, state)
    assert argv[argv.index("--shots"):][:5] == ["--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora",
                                                "uncensored=1.0"]
    critic = lib.build_argv(dict(f, critic=True), ws, state)
    assert critic[critic.index("--shots") + 5] == "--critic" and critic.count("--critic") == 1
    assert [a for a in critic if a != "--critic"] == argv
    seeded = lib.build_argv(dict(f, seed_upload=uss.UP), ws, state)
    assert "--qwen-stills-model" not in seeded and "--qwen-stills-lora" not in seeded
    plain = dict(f, qwen_stills_model=None, qwen_stills_loras=None)
    old = dict((k, v) for k, v in plain.items() if k not in ("qwen_stills_model", "qwen_stills_loras"))
    assert lib.build_argv(plain, ws, state) == lib.build_argv(old, ws, state)
    assert "--qwen-stills-model" not in lib.build_argv(plain, ws, state)
    assert lib.job_phases("movie", f) == ["1", "1b", "2", "3", "4"]


# --- QST16 (2.7.5): V1 rules 8, 12f and 12h (12d and 12e unchanged) --------------------------------------------

def test_qst16_v1(v1_env):
    assert uss._errors(v1_env, **QS) == []
    assert uss._errors(v1_env, critic=True, **QS) == []
    assert uss._errors(v1_env, stills_loras=STILLS, **QS) == [RULE_8]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model="qwen2511-q4", qwen_stills_loras=None)) == [QWEN21_ONLY]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model="Bad ID")) == ["qwen stills model must be a Qwen model ID"]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_loras=[{"id": "uncensored"}])) == [
        "qwen stills LoRAs must be a list of at most 4 {id, scale} items"]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model=None)) == ["qwen stills LoRAs need a qwen stills model"]
    assert uss._errors(v1_env, **dict(QS, mode="chained")) == ["a qwen stills model needs shots mode"]
    assert uss._errors(v1_env, critic=True, **dict(QS, mode="chained")) == [RULE_12F,
                                                                             "a qwen stills model needs shots mode"]
    assert uss._errors(v1_env, seed_upload=uss.UP, seed_edit_model="qwen21-q4", **QS) == [NO_SEED]
    assert uss._errors(v1_env, extra_refs=[{"upload_id": uss.UP, "caption": None}], no_low_ram=True, **QS) == [
        "extra references need a seed image and a Qwen seed edit model (not as-is)"]
    assert uss._errors(v1_env, mode="shots", critic=True) == [RULE_12F]
    assert uss._errors(v1_env, seed_upload=uss.UP, mode="chained", seed_edit_model="qwen21-q4", critic=True) == [
        RULE_12F]
    assert uss._errors(v1_env, seed_edit_model="qwen21-q4") == ["a seed edit model needs a seed image"]
    assert uss._errors(v1_env, mode="shots", stills_loras=STILLS) == []


# --- QST17, QST24 (2.9): the server's 400 and 409, and the stored fields ---------------------------------------

def test_qst17_the_server(env):
    s, ws, state, probes = env["srv"], env["ws"], env["state"], env["probes"]
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs1", **QS))
    assert status == 201, payload
    job = _job(state, payload)
    i = job["argv"].index("--shots")
    assert job["argv"][i:i + 5] == ["--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora",
                                    "uncensored=1.0"]
    assert probes["calls"] == [ws]
    assert (job["fields"]["qwen_stills_model"], job["fields"]["qwen_stills_loras"]) == ("qwen21-q4", UNC)
    restored = lib.compose_fields(job["fields"])
    assert (restored["qwen_stills_model"], restored["qwen_stills_loras"]) == ("qwen21-q4", UNC)
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs2",
                                                                       **dict(QS, qwen_stills_model="nope")))
    assert (status, payload) == (400, {"error": "unknown qwen_stills_model nope"})
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(
        ws, None, story_id="qs3", **dict(QS, qwen_stills_loras=[{"id": "nope", "scale": 1}])))
    assert (status, payload) == (400, {"error": "unknown LoRA nope"})
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(
        ws, None, story_id="qs4", **dict(QS, qwen_stills_model="qwen2511-q4", qwen_stills_loras=[])))
    assert status == 409 and [c for c in payload["checks"] if c["status"] == "fail" and QWEN21_ONLY in c["detail"]]
    probes["answer"] = (_probe(models={"qwen21-q4": {"ok": False, "reason": "not installed"}}), None)
    jobs = len(lib.list_job_ids(state))
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs5", **QS))
    assert (status, payload["error"]) == (409, "Qwen-Image-2.1 q4 is unavailable: not installed")
    assert len(lib.list_job_ids(state)) == jobs and len(probes["calls"]) == 2
    status, _h, payload = mt.api(s, "POST", "/api/preview", body=_compose(ws, None, story_id="qs6", **QS))
    assert status == 200 and "--shots --qwen-stills-model qwen21-q4 --qwen-stills-lora uncensored=1.0" in payload[
        "command"]
    seeds = [{"name": "alpha.png", "upload_id": _upload(s, mt.PNG + b"a")},
             {"name": "beta.png", "upload_id": _upload(s, mt.PNG + b"b")}]
    folder = dict(mt.fields(ws, story_id="", action="movie", mode="shots", seed_edit_model=None,
                            qwen_stills_model="qwen21-q4"), seeds=seeds, preview=False)
    status, _h, payload = mt.api(s, "POST", "/api/jobs/seed-folder", body=folder)
    assert status == 409, payload
    assert [r["status"] for r in payload["seeds"]] == ["refused", "refused"]
    assert all(NO_SEED in r["reason"] for r in payload["seeds"])
    assert len(lib.list_job_ids(state)) == jobs and len(probes["calls"]) == 2


# --- QST18 (2.10): batch levels, group, merge and copy list ----------------------------------------------------

def test_qst18_batch(v1_env):
    state = v1_env["state"]
    assert batch.FIELD_LEVELS["qwen_stills_model"] == batch.FIELD_LEVELS["qwen_stills_loras"] == "stills"
    group = [g for g in batch.GROUPS if "seed_upload" in g][0]
    assert "qwen_stills_model" in group and "qwen_stills_loras" in group
    render = batch.COPY_FILES["render"]
    assert render.index("qwen_stills.json") == render.index("seed_edits.json") + 1
    assert "qwen_stills.json" not in batch.COPY_FILES["stills"]
    orig = mt.fields(WS, action="movie", critic=True, **QS)

    def fork_of(settings):
        return batch.merge(orig, {"settings": settings, "prompt": {}}, "s1", None, WS)[1]

    def picked(fork):
        return fork["qwen_stills_model"], fork["qwen_stills_loras"], fork["critic"]

    fork = fork_of({"width": 768, "height": 512})
    assert picked(fork) == ("qwen21-q4", UNC, True) and (fork["width"], fork["height"]) == (768, 512)
    assert picked(fork_of({"mode": "chained"})) == (None, None, False)
    fork = fork_of({"seed_upload": uss.UP})
    assert (fork["qwen_stills_model"], fork["qwen_stills_loras"], fork["seed_upload"]) == (None, None, uss.UP)
    assert picked(fork_of({"critic": False})) == ("qwen21-q4", UNC, False)
    assert picked(fork_of({"panels": 12})) == ("qwen21-q4", UNC, True)
    assert picked(fork_of({"width": 768, "height": 512, "critic": True})) == ("qwen21-q4", UNC, True)
    for settings in ({"width": 768, "height": 512, "mode": "chained"}, {"width": 768, "height": 512, "critic": False},
                     {"width": 768, "height": 512, "critic": True}):
        assert fork_of(settings) == fork_of(dict(reversed(list(settings.items())))), settings
    level, diff, _w = batch.classify(orig, dict(orig, qwen_stills_loras=[]), "s1", WS, state, True)
    assert level == "stills" and [d["key"] for d in diff] == ["qwen_stills_loras"]
    level, diff, _w = batch.classify(orig, dict(orig, qwen_stills_model="qwen21-q8"), "s1", WS, state, True)
    assert level == "stills" and [d["key"] for d in diff] == ["qwen_stills_model"]


# --- QST19 (2.8): the static page --------------------------------------------------------------------------------

def test_qst19_the_static_page():
    html, js = _page()
    for element in ("c-st-qwen-box", "c-st-qwen-model", "c-st-steps", "c-st-loras", "c-st-qwen-note", "c-st-note",
                    "c-st-critic-box", "c-st-critic", "c-st-reason"):
        assert html.count('id="%s"' % element) == 1, element
    assert html.index('id="c-engine-note"') < html.index('id="c-st-qwen-box"') < html.index(
        '<label data-field="model">')
    assert html.count(BOX) == 1 and html.count('<label id="c-st-critic-box" hidden>') == 1
    tag = re.search(r'<div id="c-st-qwen-box"[^>]*>', html).group(0)
    assert tag == '<div id="c-st-qwen-box" class="wide" hidden>' and "data-field" not in tag
    for text in ('const STILLS_PICKER = qwenPicker("c-st", false);', 'STILLS_PICKER.family = "qwen21";',
                 'const p = {state: null, key: "", wanted: null, family: null};', LISTED, "const QWEN_STILLS_OPTION = ",
                 'composeStillsEngine: "zimage", ', FILL_LINE, LISTENER, "STILLS_PICKER.listen("):
        assert js.count(text) == 1, text
    assert "registry.models.map(" not in js and "registry.models.filter(function (m) { return enabled(" not in js
    assert js.count('$("#c-critic").checked') == 2
    assert "STILLS_PICKER.selection()" in _function(js, "  function composeFields(action) {")
    assert 'show($("#c-st-qwen-box"), qwenStillsOn);' in _function(js, "  function updateComposeButtons() {")
    assert FILL_LINE in _function(js, "  function fillCompose(fields) {")
    assert LISTENER in _function(js, "  function setupCompose() {")
    for name, text in (("index.html", html), ("app.js", js)):
        for pattern in (r"https?://", r"\son[a-z]+=", r"style=", r"\bconfirm\(", r"innerHTML", r"\balert\(",
                        r"\bprompt\(", r"\beval\(", r"new Function"):
            assert not re.search(pattern, text), (name, pattern)
    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", os.path.join(mt.WS, "static", "movie-ui", "app.js")],
                              capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, proc.stderr


# --- QCG5: the cast note under the Qwen stills picker ------------------------------------------------------------

def test_qcg5_ui_cast_note():
    html, js = _page()
    assert html.count('id="c-st-cast-note"') == 1
    assert re.search(r'<p id="c-st-cast-note"[^>]*\bhidden\b[^>]*></p>', html)
    for text in ("c-st-cast-note", "qwenStillsOn && stillsCast.length > 0"):
        assert text in js, text
    # the cast select sits inside #panel-compose, whose change listener runs updateComposeButtons
    assert 'panel.addEventListener("change", function () { updateComposeButtons(); preview(); });' in _function(
        js, "  function setupCompose() {")
    assert html.index('id="panel-compose"') < html.index('id="c-characters"') < html.index('id="panel-seeds"')


# --- QST20 (2.8.2 steps 3-5): the engine cell and the picker's family filter, in node ---------------------------

def _engine_code():
    js = _page()[1]
    update = _function(js, "  function composeEngineUpdate(mode) {")
    start = js.index("  const ZIMAGE_SEED_NOTE = ")
    return js[start:js.index(update) + len(update)]


def test_qst20_the_engine_cell_and_the_family_filter():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = FAKE_DOM + _engine_code() + (
        'S.options = {supported: {qwen_stills: true}};\n'
        'const out = [run("shots", false, null, false, "zimage")];\n'
        'S.composeStillsEngine = "qwen";\n'
        'out.push(run("shots", false, null, false, "zimage").concat([E["#c-engine-note"].textContent === '
        'QWEN_STILLS_NOTE]));\n'
        'out.push(run("shots", true, "u.png", false, "qwen"));\n'
        'S.options = {supported: {qwen_stills: false}};\n'
        'out.push(run("shots", false, null, false, "zimage"));\n'
        'console.log(JSON.stringify([out, QWEN_STILLS_NOTE]));')
    assert _node(script) == [[["zimage", False, ["zimage", "qwen"], False],
                              ["qwen", False, ["zimage", "qwen"], False, True],
                              ["qwen", False, ["qwen", "zimage"], False],
                              ["zimage", True, ["zimage"], False]], QWEN_NOTE]
    js = _page()[1]
    picker = _function(js, "  function qwenPicker(prefix, asIs) {")
    for text in (".concat(listed.map(", "const first = listed.filter(", "const parts = listed.filter("):
        assert text in picker, text
    assert picker.count(LISTED) == 1
    models = json.dumps([{"id": m["id"], "family": m["family"]} for m in seedgen.QWEN_MODELS])
    script = ('function ids(F) {\n  const registry = {models: %s};\n  const p = {family: F};\n%s'
              '  return listed.map(function (m) { return m.id; });\n}\n'
              'console.log(JSON.stringify([ids("qwen21"), ids(null)]));' % (models, LISTED))
    assert _node(script) == [["qwen21-q4", "qwen21-q8", "qwen21-bf16"], list(seedgen.QWEN_MODEL_IDS)]


# --- QST21 (2.8.2 steps 6, 8): composeFields and fillCompose, in node -------------------------------------------

STILLS_FAKE = ('function composeSeedEditActive() {\n'
               '  return ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;\n'
               '}\n'
               'const SELECTED = [];\n'
               'const STILLS_PICKER = {selection: function () { return {model: "qwen21-q8", loras: [{id: "uncensored", '
               'scale: 1}]}; },\n'
               '  select: function (model, loras) { SELECTED.push([model, loras]); }};\n'
               'S.options = {supported: {qwen_stills: true}};\n'
               'function cell(mode, radio, upload, engine, ticked) {\n'
               '  $("#c-mode").value = mode;\n'
               '  $("#c-res-seed").checked = radio === "seed";\n'
               '  $("#c-res-folder").checked = radio === "folder";\n'
               '  $("#c-res-size").checked = radio === "size";\n'
               '  S.seedUpload = upload;\n'
               '  S.composeStillsEngine = engine;\n'
               '  $("#c-critic").checked = false;\n'
               '  $("#c-st-critic").checked = ticked;\n'
               '  const out = composeFields("movie");\n'
               '  return [out.qwen_stills_model, out.qwen_stills_loras, out.critic];\n'
               '}\n')


def test_qst21_compose_fields_and_fill_compose():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'const out = [cell("shots", "size", null, "qwen", true), cell("shots", "size", null, "zimage", true),\n'
        '  cell("chained", "size", null, "qwen", true), cell("shots", "seed", "u.png", "qwen", true),\n'
        '  cell("shots", "folder", null, "qwen", true), cell("shots", "size", null, "qwen", false)];\n'
        'fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", qwen_stills_loras: [],\n'
        '  critic: true});\n'
        'const filled = [S.composeStillsEngine, SELECTED.slice(), $("#c-st-critic").checked];\n'
        'fillCompose({mode: "shots", seed_upload: "u"});\n'
        'console.log(JSON.stringify([out, filled, S.composeStillsEngine, SELECTED.length]));')
    assert _node(script) == [[["qwen21-q8", [{"id": "uncensored", "scale": 1}], True], [None, None, False],
                              [None, None, False], [None, None, False], [None, None, False],
                              ["qwen21-q8", [{"id": "uncensored", "scale": 1}], False]],
                             ["qwen", [["qwen21-q4", []]], True], "zimage", 1]


# --- QST22 (2.9.2): the server never imports pipeline modules ---------------------------------------------------

def test_qst22_the_server_never_imports_pipeline_modules():
    for rel in ("movie_ui_server.py", "movie_ui_lib.py", "movie_ui_batch.py", "movie_ui_seedgen.py",
                "movie_ui_seedfolder.py"):
        with open(os.path.join(WS, rel), encoding="utf-8") as f:
            source = f.read()
        assert not re.search(r"^\s*(?:import|from)\s+(?:qwen_edit|image_critic)\b", source, re.M), rel
        for text in ("image_critic", "SourceFileLoader", "load_module(", "ltx-story-images"):
            assert text not in source, (rel, text)


# --- QST23: the help fixture -------------------------------------------------------------------------------------

def test_qst23_the_help_fixture():
    with open(os.path.join(mt.FIXTURES, "ltx-movie-help-current.txt"), encoding="utf-8") as f:
        flags = lib.parse_help_flags(f.read())
    assert flags >= {"--qwen-stills-model", "--qwen-stills-lora"}
    assert lib.supported_map(flags)["qwen_stills"] is True
    assert lib.supported_map(flags - {"--qwen-stills-lora"})["qwen_stills"] is False
    real, error = lib.help_flags(mt.WS)
    assert error is None and real >= {"--qwen-stills-model", "--qwen-stills-lora"}


# --- Review Focus 2: a Qwen stills job restored on a workspace whose bin/ltx-movie lacks the flag ------------

def test_qs_review_focus_2_a_restored_job_without_the_flag_sends_nothing():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", qwen_stills_loras: [],\n'
        '  critic: true});\n'
        'S.options = {supported: {qwen_stills: false}};\n'
        'const off = composeFields("movie");\n'
        'S.options = {supported: {qwen_stills: true, critic: false}};\n'
        'const noCritic = composeFields("movie");\n'
        'console.log(JSON.stringify([S.composeStillsEngine, off.qwen_stills_model, off.qwen_stills_loras, off.critic,\n'
        '  noCritic.qwen_stills_model, noCritic.critic]));')
    assert _node(script) == ["qwen", None, None, False, "qwen21-q8", False]


# --- Review Focus 3: the engine choice survives switching between the seeded and the unseeded cell -----------

LISTENER_DOM = (
    'function makeSelect() {\n'
    '  const s = {options: [], value: "", disabled: false};\n'
    '  Object.defineProperty(s, "textContent", {set: function () { s.options = []; }, get: function () { return ""; }});\n'
    '  s.appendChild = function (o) { s.options.push(o); };\n'
    '  s.addEventListener = function (type, f) { s.listener = f; };\n'
    '  return s;\n'
    '}\n'
    'const E = {"#c-res-seed": {checked: false}, "#c-res-folder": {checked: false}, "#c-engine": makeSelect(),\n'
    '  "#c-engine-note": {textContent: ""}, "#c-mode": {value: "shots"}};\n'
    'function $(selector) { return E[selector]; }\n'
    'const document = {createElement: function () { return {value: "", textContent: ""}; }};\n'
    'const S = {seedUpload: null, composeEngine: "qwen", composeStillsEngine: "zimage",\n'
    '  options: {supported: {qwen_stills: true}}};\n')


def test_qs_review_focus_3_the_engine_choice_survives_cell_switches():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = _page()[1]
    setup = _function(js, "  function setupCompose() {")
    script = LISTENER_DOM + _engine_code() + setup[setup.index(LISTENER):setup.index(LISTENER) + len(LISTENER)] + (
        'function cell(seeded) {\n'
        '  E["#c-res-seed"].checked = seeded;\n'
        '  S.seedUpload = seeded ? "u.png" : null;\n'
        '  return composeEngineUpdate("shots");\n'
        '}\n'
        'function choose(value) { E["#c-engine"].value = value; E["#c-engine"].listener(); }\n'
        'const out = [cell(false)];\n'
        'choose("qwen");\n'
        'out.push(cell(false), cell(true));\n'
        'choose("zimage");\n'
        'out.push(cell(true), cell(false), [S.composeEngine, S.composeStillsEngine]);\n'
        'console.log(JSON.stringify(out));')
    assert _node(script) == ["zimage", "qwen", "qwen", "zimage", "qwen", ["zimage", "qwen"]]


# --- Review Focus 4b: a Qwen stills model with the seed outpaint, in V1 ---------------------------------------

def test_qs_review_focus_4b_seed_outpaint_in_v1(v1_env):
    assert uss._errors(v1_env, seed_outpaint=True, **QS) == ["the seed outpaint needs a seed image"]
    assert uss._errors(v1_env, seed_upload=uss.UP, seed_edit_model="qwen21-q4", seed_outpaint=True, **QS) == [NO_SEED]
    fork = batch.merge(mt.fields(WS, **QS), {"settings": {"seed_outpaint": True}, "prompt": {}}, "s1", None, WS)[1]
    assert (fork["seed_outpaint"], fork["qwen_stills_model"]) == (False, "qwen21-q4")


# --- Review Focus 5: a render fork of a Qwen stills story reuses every still; a "New stills" fork renders all --

def test_qs_review_focus_5_batch_forks_of_a_qwen_stills_story(monkeypatch, tmp_path, capsys):
    tmp = str(tmp_path)
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    _clean_env(monkeypatch, tmp_path)
    fake = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(sse.movie, "_qwen_edit", lambda: fake)
    monkeypatch.setattr(sse.movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    sdir = sse._write_story(tmp)
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp)) == 0
    for level, fork_id in (("render", "s1-b1-v1"), ("stills", "s1-b1-v2")):
        fork = os.path.join(tmp, "stories", fork_id)
        for rel, _n in batch.copy_plan(sdir, level):
            os.makedirs(os.path.dirname(os.path.join(fork, rel)), exist_ok=True)
            shutil.copy2(os.path.join(sdir, rel), os.path.join(fork, rel))
    assert "qwen_stills.json" in [rel for rel, _n in batch.copy_plan(sdir, "render")]
    capsys.readouterr()
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp, story_id="s1-b1-v1")) == 0
    assert len(fake.calls["run_jobs"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; "
        "nothing to render")
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp, story_id="s1-b1-v2")) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [1, 2, 3]]


# --- Review Focus 6: a Qwen stills fork takes the variant's own critic whatever the key order ------------------

def test_qs_review_focus_6_the_variants_critic_does_not_depend_on_key_order(v1_env):
    orig = mt.fields(WS, mode="shots", seed_upload=uss.UP, seed_edit_model="qwen21-q4", critic=True)
    settings = {"critic": True, "seed_upload": None, "qwen_stills_model": "qwen21-q4"}

    def fork_of(s):
        return batch.merge(orig, {"settings": s, "prompt": {}}, "s1", None, WS)[1]

    fork = fork_of(settings)
    assert fork == fork_of(dict(reversed(list(settings.items()))))
    assert fork["critic"] is True
