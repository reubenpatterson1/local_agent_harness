"""Tests for the seed outpaint's movie-ui side (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md, Section
6.3: SOT23-SOT28): the Compose field, flag and argv, V1 rule 7's relaxation and rule 12g, the batch level, group,
merge and copy list, the static page, the rule that the server never names seed_conform or image_critic, and a
seed folder's per-row check.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_outpaint.py

Stdlib and pytest (node when it is on PATH). The V1 tests use a stub workspace whose bin/ltx-movie prints
tests/fixtures/movie_ui/ltx-movie-help-current.txt. No test starts a server, a job or a model.
"""

import os
import re
import shutil
import subprocess

import pytest

import movie_ui_testutil as mt
import movie_ui_batch as batch
import movie_ui_lib as lib
from test_movie_ui_qwen_edit import _clean_env, _function
from test_movie_ui_shots_zimage import _node

WS = mt.WS
UP = "a" * 64 + ".png"
UNC = [{"id": "uncensored", "scale": 1}]
SIZE_ERROR = "the seed outpaint renders at 1024x576: leave the resolution empty or set it to 1024x576"
BOTH_ERROR = "give a seed image or a resolution, not both"
LABEL = ('      <label id="c-seed-outpaint-box" hidden><input id="c-seed-outpaint" type="checkbox"> Fill to 16:9 '
         '(outpaint): every clip renders at 1024 × 576, and a Qwen edit extends the scene around a seed of any shape '
         'instead of cropping it or adding bars; the seed itself is pasted back unchanged. Adds one Qwen edit before '
         'the story (the Qwen model picked below, else Qwen-Image-2.1 q4).</label>\n')


@pytest.fixture
def v1_env(monkeypatch, tmp_path):
    state = mt.set_home(monkeypatch, tmp_path)
    _clean_env(monkeypatch, tmp_path)
    ws = mt.make_stub_workspace(tmp_path)
    with open(os.path.join(state, "uploads", UP), "wb") as f:
        f.write(mt.PNG)
    return {"state": state, "ws": ws}


def _page():
    static = os.path.join(WS, "static", "movie-ui")
    with open(os.path.join(static, "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(static, "app.js"), encoding="utf-8") as f:
        js = f.read()
    return static, html, js


# --- SOT23: field, flag, argv -----------------------------------------------------------------------------------

def test_sot23_field_flag_and_argv(v1_env):
    state = v1_env["state"]
    keys = list(lib.DEFAULT_FIELDS)
    assert lib.DEFAULT_FIELDS["seed_outpaint"] is False and keys[keys.index("critic") + 1] == "seed_outpaint"
    flags = [k for k, _f in lib.FIELD_FLAGS]
    assert dict(lib.FIELD_FLAGS)["seed_outpaint"] == ("--seed-outpaint",)
    assert flags[flags.index("seed_outpaint") + 1] == "critic"
    assert lib.OUTPAINT_SIZE == (1024, 576)
    f = mt.fields(WS, seed_upload=UP, action="movie", mode="shots", seed_edit_model="qwen21-q4",
                  seed_edit_loras=UNC, critic=True, seed_outpaint=True)
    argv = lib.build_argv(f, WS, state)
    assert argv.count("--seed-outpaint") == 1
    assert argv.index("--seed-image") < argv.index("--critic") < argv.index("--seed-outpaint")
    golden = [a for a in argv if a != "--seed-outpaint"]
    assert lib.build_argv(dict(f, seed_outpaint=False), WS, state) == golden
    assert lib.build_argv(dict((k, v) for k, v in f.items() if k != "seed_outpaint"), WS, state) == golden
    chained = lib.build_argv(mt.fields(WS, seed_upload=UP, action="movie", width=1024, height=576,
                                       seed_outpaint=True), WS, state)
    i = chained.index("--seed-image")
    assert chained[i:i + 3] == ["--seed-image", os.path.join(state, "uploads", UP), "--seed-outpaint"]
    assert "--video-width" not in chained and "--video-height" not in chained
    assert "--seed-outpaint" not in lib.build_argv(mt.fields(WS, action="movie", seed_outpaint=True), WS, state)


# --- SOT24: V1 --------------------------------------------------------------------------------------------------

def test_sot24_v1(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]

    def errors(**overrides):
        return lib.validate_fields(mt.fields(ws, **overrides), ws, state)

    assert errors(seed_upload=UP, seed_outpaint="yes") == ["seed outpaint must be true or false"]
    assert errors(seed_upload=UP, seed_outpaint=1) == ["seed outpaint must be true or false"]
    assert errors(seed_outpaint=True) == ["the seed outpaint needs a seed image"]
    assert errors(seed_upload=UP, seed_outpaint=True) == []
    assert errors(seed_upload=UP, width=1024, height=576, seed_outpaint=True) == []
    assert errors(seed_upload=UP, width=704, height=448, seed_outpaint=True) == [SIZE_ERROR]
    assert errors(seed_upload=UP, width=1024, height=576, seed_outpaint=False) == [BOTH_ERROR]
    assert errors(seed_upload=UP, width=1024, height=576) == [BOTH_ERROR]
    assert errors(width=1024, height=576) == [] and errors(seed_upload=UP) == []
    assert lib.validate_fields(dict((k, v) for k, v in mt.fields(ws, seed_upload=UP).items()
                                    if k != "seed_outpaint"), ws, state) == []
    assert errors(seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_outpaint=True, critic=True) == []


# --- SOT25: batch -----------------------------------------------------------------------------------------------

def test_sot25_batch(v1_env):
    state = v1_env["state"]
    assert batch.FIELD_LEVELS["seed_outpaint"] == "stills"
    assert "seed_outpaint" in [group for group in batch.GROUPS if "seed_upload" in group][0]
    assert batch.COPY_FILES["render"][-2:] == batch.COPY_FILES["stills"][-2:] == (
        "seed-conformed.png", "seed_conform.json")
    orig = mt.fields(WS, seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_edit_loras=UNC,
                     seed_outpaint=True)

    def fork_of(settings, base=orig):
        return batch.merge(base, {"settings": settings, "prompt": {}}, "s1", None, WS)

    o, fork, _w = fork_of({"width": 1024, "height": 576})
    assert (fork["seed_upload"], fork["seed_edit_model"], fork["seed_edit_loras"], fork["seed_outpaint"]) == (
        UP, "qwen21-q4", UNC, True)
    assert batch.argv_of(fork, "s1", WS, state) == batch.argv_of(o, "s1", WS, state)
    _o, fork, _w = fork_of({"width": 704, "height": 448})
    assert (fork["seed_upload"], fork["seed_edit_model"], fork["seed_edit_loras"], fork["seed_outpaint"],
            fork["width"], fork["height"]) == (None, None, None, False, 704, 448)
    _o, fork, _w = fork_of({"seed_upload": None})
    assert (fork["seed_upload"], fork["seed_outpaint"]) == (None, False)
    assert fork_of({"width": 1024, "height": 576, "panels": 12})[1] == fork_of(
        {"panels": 12, "height": 576, "width": 1024})[1]
    assert fork_of({"width": 704, "height": 448})[1] == fork_of({"height": 448, "width": 704})[1]
    plain = dict(orig, seed_outpaint=False)
    _o, fork, _w = fork_of({"width": 1024, "height": 576}, plain)
    want = batch.original_fields(plain, "s1", WS)
    want.update(width=1024, height=576, seed_upload=None, seed_edit_model=None, seed_edit_loras=None, extra_refs=[],
                critic=False, seed_outpaint=False)
    assert fork == want


def test_sot25_batch_merge_ignores_key_order():
    """Spec 2.8.4 (plan ruling R11): rule 12g's clear runs after the loop, so a variant that sets seed_outpaint
    gives one fork whatever the order of its keys."""
    orig = mt.fields(WS, seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_edit_loras=UNC,
                     seed_outpaint=True)

    def fork_of(settings, base=orig):
        return batch.merge(base, {"settings": settings, "prompt": {}}, "s1", None, WS)[1]

    fork = fork_of({"width": 704, "height": 448, "seed_outpaint": True})
    assert fork == fork_of({"seed_outpaint": True, "height": 448, "width": 704})
    assert (fork["seed_upload"], fork["seed_outpaint"], fork["width"], fork["height"]) == (None, False, 704, 448)
    fork = fork_of({"seed_upload": None, "seed_outpaint": True})
    assert fork == fork_of({"seed_outpaint": True, "seed_upload": None})
    assert (fork["seed_upload"], fork["seed_outpaint"]) == (None, False)
    assert fork_of({"seed_outpaint": True}, mt.fields(WS))["seed_outpaint"] is False


# --- SOT26: the page --------------------------------------------------------------------------------------------

def test_sot26_the_page():
    static, html, js = _page()
    for element in ("c-seed-outpaint-box", "c-seed-outpaint"):
        assert html.count('id="%s"' % element) == 1, element
    assert html.count(LABEL) == 1
    assert (html.index('id="c-folder-list"') < html.index('id="c-seed-outpaint-box"')
            < html.index('<div data-field="seed_edit"'))
    tag = re.search(r'<label id="c-seed-outpaint-box"[^>]*>', html).group(0)
    assert tag == '<label id="c-seed-outpaint-box" hidden>' and "data-field" not in tag
    for text in ("function composeOutpaintActive() {",
                 'out.seed_outpaint = composeOutpaintActive() && $("#c-seed-outpaint").checked;',
                 'show($("#c-seed-outpaint-box"), composeOutpaintActive());',
                 '$("#c-seed-outpaint").checked = f.seed_outpaint === true;'):
        assert js.count(text) == 1, text
    assert 'out.seed_outpaint = ' in _function(js, "  function composeFields(action) {")
    assert 'show($("#c-seed-outpaint-box")' in _function(js, "  function updateComposeButtons() {")
    assert '$("#c-seed-outpaint").checked = ' in _function(js, "  function fillCompose(fields) {")
    for name, text in (("index.html", html), ("app.js", js)):
        for pattern in (r"https?://", r"\son[a-z]+=", r"style=", r"\bconfirm\(", r"innerHTML"):
            assert not re.search(pattern, text), (name, pattern)
    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", os.path.join(static, "app.js")], capture_output=True, text=True,
                              timeout=60)
        assert proc.returncode == 0, proc.stderr


# --- Review Focus 5: composeFields sends the flag only while the box can show, a seed folder included ----------

FAKE_PAGE = (
    'const E = {};\n'
    'function $(selector) {\n'
    '  if (!E[selector]) { E[selector] = {value: "", checked: false, options: [], selectedOptions: []}; }\n'
    '  return E[selector];\n'
    '}\n'
    'const S = {ws: "w", seedUpload: null, composeEngine: "qwen", options: {supported: {}}, extrasOn: false,\n'
    '  extraRefs: []};\n'
    'const COMPOSE_PICKER = {selection: function () { return {model: "qwen21-q4", loras: []}; }};\n'
    'function composeSeedEditActive() { return true; }\n'
    'function textOrNull() { return null; }\n'
    'function numberOrNull() { return null; }\n'
    'function collectLoras() { return []; }\n'
    'function run(mode, radio, upload, ticked, supported) {\n'
    '  $("#c-mode").value = mode;\n'
    '  $("#c-res-seed").checked = radio === "seed";\n'
    '  $("#c-res-folder").checked = radio === "folder";\n'
    '  $("#c-res-size").checked = radio === "size";\n'
    '  S.seedUpload = upload;\n'
    '  S.options.supported = supported === false ? {seed_outpaint: false} : {};\n'
    '  $("#c-seed-outpaint").checked = ticked;\n'
    '  const out = composeFields("story");\n'
    '  return [out.seed_outpaint, out.seed_upload];\n'
    '}\n')


def test_so_review_focus_5_compose_fields_sends_the_flag_only_when_the_box_shows():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = _page()[2]
    script = FAKE_PAGE + _function(js, "  function composeOutpaintActive() {") + _function(
        js, "  function composeFields(action) {") + (
        'console.log(JSON.stringify([run("chained", "seed", "u.png", true), run("shots", "folder", null, true),\n'
        '  run("chained", "seed", "u.png", false), run("chained", "size", null, true),\n'
        '  run("chained", "seed", null, true), run("no_stills", "seed", "u.png", true),\n'
        '  run("chained", "seed", "u.png", true, false)]));')
    assert _node(script) == [[True, "u.png"], [True, None], [False, "u.png"], [False, None], [False, None],
                             [False, "u.png"], [False, "u.png"]]


# --- SOT27: the server never names the modules (the record's file name seed_conform.json is not the module) ------

def test_sot27_the_server_never_names_the_modules():
    for rel in ("movie_ui_server.py", "movie_ui_lib.py", "movie_ui_seedgen.py", "movie_ui_batch.py",
                "movie_ui_seedfolder.py"):
        with open(os.path.join(WS, rel), encoding="utf-8") as f:
            source = f.read()
        assert not re.search(r"seed_conform(?!\.json)", source) and "image_critic" not in source, rel
    with open(os.path.join(WS, "movie_ui_batch.py"), encoding="utf-8") as f:
        assert f.read().count("seed_conform") == 2     # the two COPY_FILES names of the record (plan ruling R4)


# --- SOT28: seed folders carry the flag -------------------------------------------------------------------------

def test_sot28_seed_folders_carry_the_flag(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]
    body = {"ws": ws, "story_id": "folder-1", "narrative": "A ronin rescues a child from a burning village.",
            "action": "story", "mode": "chained", "seed_upload": None, "seed_outpaint": True}
    fields = lib.compose_fields(body)
    assert fields["seed_outpaint"] is True and fields["seed_upload"] is None
    assert lib.validate_fields(fields, ws, state) == ["the seed outpaint needs a seed image"]
    row = dict(fields, story_id="folder-1-a", seed_upload=UP)
    assert lib.validate_fields(row, ws, state) == []
    argv = lib.build_argv(row, ws, state)
    assert argv[argv.index("--seed-image") + 2] == "--seed-outpaint"
