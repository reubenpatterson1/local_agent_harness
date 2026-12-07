"""Tests for reference images on the Seeds and Characters screens
(docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md, 3.6-3.8 and 5.2: RI-T22 to RI-T28,
review focus RF4b and RF5)."""

import json
import os
import re
import shutil
import sys

import pytest

import movie_ui_lib as lib
import movie_ui_server as srv
import movie_ui_testutil as mt
import test_movie_ui_seedgen as tsg
from test_movie_ui_qwen_edit import _function, _page, _record as _write_record, _upload, env  # noqa: F401
from test_movie_ui_shots_zimage import _node

HELP_LINE = "  --extra-ref PATH[:CAPTION]  a reference image\n"
ZIMAGE_REFS = "reference images need a Qwen edit model; Z-Image takes none"
NO_OPTION = ("bin/seed-edit has no --extra-ref option in this workspace (it predates reference images); choose a "
             "workspace with a newer release")


@pytest.fixture
def seed_env(monkeypatch, tmp_path):
    """test_movie_ui_seedgen's env (the Seeds screens' workspace and server), as a fixture of this file."""
    monkeypatch.setenv("MOVIE_UI_VLM_LIFECYCLE", "0")
    monkeypatch.delenv("CHARACTER_LIBRARY_DIR", raising=False)
    state = mt.set_home(monkeypatch, tmp_path)
    tsg.clean_env(monkeypatch, tmp_path)
    ws = mt.make_stub_workspace(tmp_path)
    tsg.stub_seed_edit(ws, tsg.OK_MODELS)
    monkeypatch.setattr(srv, "seed_free_gib", lambda path: 100.0)
    running = mt.Running(state)
    yield {"state": state, "ws": ws, "tmp": str(tmp_path), "srv": running}
    running.close()
    mt.kill_everything(state)


def stub_seed_edit_refs(ws, models):
    """<ws>/bin/seed-edit as a stub: --probe prints json.dumps(models), --help prints HELP_LINE, exit 0."""
    path = os.path.join(ws, "bin", "seed-edit")
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!%s\nimport sys\nif sys.argv[1:] == ['--probe']:\n    sys.stdout.write(%r + '\\n')\n"
                "if sys.argv[1:] == ['--help']:\n    sys.stdout.write(%r)\nsys.exit(0)\n"
                % (sys.executable, json.dumps(models), HELP_LINE))
    os.chmod(path, 0o755)
    return path


def _stub_tool(ws, tool, body):
    path = os.path.join(ws, "bin", tool)
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!%s\nimport sys\n%s" % (sys.executable, body))
    os.chmod(path, 0o755)
    return path


def _light_calls(monkeypatch):
    """Wrap lib.run_light; returns the list of argvs it saw."""
    seen = []
    real = lib.run_light

    def wrapper(argv, cwd, env=None, timeout=None):
        seen.append(list(argv))
        return real(argv, cwd, env=env, timeout=timeout)

    monkeypatch.setattr(lib, "run_light", wrapper)
    return seen


def _help_calls(seen):
    return [a for a in seen if "--help" in a and any(p.endswith(("bin/seed-edit", "bin/character")) for p in a)]


# --- RI-T22 -------------------------------------------------------------------------------------------------

def test_rit22_tool_help_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    ws = str(tmp_path)
    os.makedirs(os.path.join(ws, "bin"))
    path = _stub_tool(ws, "seed-edit", "if sys.argv[1:] == ['--help']:\n    sys.stdout.write(%r)\n" % HELP_LINE)
    seen = _light_calls(monkeypatch)
    assert lib.extra_refs_tool_error(ws, "seed-edit") is None
    assert len(seen) == 1
    assert lib.extra_refs_tool_error(ws, "seed-edit") is None
    assert len(seen) == 1
    _stub_tool(ws, "seed-edit", "if sys.argv[1:] == ['--help']:\n    sys.stdout.write('  --seed N  a seed\\n')\n")
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))
    assert lib.extra_refs_tool_error(ws, "seed-edit") == NO_OPTION
    assert len(seen) == 2
    _stub_tool(ws, "seed-edit", "sys.stderr.write('boom\\n')\nsys.exit(3)\n")
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))
    assert lib.extra_refs_tool_error(ws, "seed-edit") == "cannot read bin/seed-edit --help (exit 3): boom"
    _stub_tool(ws, "character", "if sys.argv[1:] == ['create', '--help']:\n    sys.stdout.write('  --seed N  x\\n')\n")
    assert lib.extra_refs_tool_error(ws, "character", "create") == lib.EXTRA_REFS_TOOL_MSG % "bin/character create"
    assert "bin/character create" in lib.extra_refs_tool_error(ws, "character", "create")


# --- RI-T23 -------------------------------------------------------------------------------------------------

def test_rit23_the_argv(monkeypatch, tmp_path):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    ws = mt.make_stub_workspace(tmp_path)
    state = str(tmp_path / "state")
    run_dir = os.path.join(ws, "generated", "seeds", "runs", tsg.RUN)
    fields = {"ws": ws, "run": tsg.RUN, "source_file": "source.png", "prompt": "make it night", "model": "zimage",
              "strength": 0.3, "candidates": 3, "seed": 7, "source": {"kind": "upload", "upload_id": tsg.UP}}
    qwen = dict(fields, model="qwen", strength=None, source_file="source.jpg")
    refs = [{"file": "ref_01.png", "caption": "the sword"}, {"file": "ref_02.jpg", "caption": None}]
    plain = lib.seed_edit_argv(qwen, ws)
    expected = list(plain)
    i = expected.index("--candidates")
    expected[i:i] = ["--extra-ref", os.path.join(run_dir, "ref_01.png") + ":the sword",
                     "--extra-ref", os.path.join(run_dir, "ref_02.jpg")]
    assert lib.seed_edit_argv(dict(qwen, extra_refs=refs), ws) == expected
    up = "b" * 64 + ".png"
    create = {"name": "kyra", "phrase": "the woman", "class_noun": None, "descriptor": "a woman", "trigger": None,
              "seed": None, "seed_upload": None, "force": False, "qwen_model": "qwen21-q4", "loras": [],
              "extra_refs": [{"upload_id": up, "caption": "the red scarf"}]}
    argv = lib.character_argv("character-create", create, ws, state)
    assert argv[-5:] == ["--qwen-model", "qwen21-q4", "--extra-ref",
                         os.path.join(state, "uploads", up) + ":the red scarf", "--no-review"]
    regen = lib.character_argv("character-regenerate", dict(create, seed=None), ws, state)
    assert "--extra-ref" not in regen
    assert regen[2:] == ["create", "kyra", "--regenerate", "--no-review", "--qwen-model", "qwen21-q4"]


# --- RI-T24 -------------------------------------------------------------------------------------------------

def test_rit24_a_seed_run_with_references(seed_env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    s, ws, state = seed_env["srv"], seed_env["ws"], seed_env["state"]
    stub_seed_edit_refs(ws, tsg.OK_MODELS)
    png, jpeg = mt.PNG + b"r1", mt.JPEG + b"r2"
    src = tsg._upload(s, mt.PNG)
    up1 = tsg._upload(s, png)
    up2 = tsg._upload(s, jpeg, "image/jpeg")
    root = tsg._runs_root(ws)

    def body(**overrides):
        return tsg._body(ws, {"upload_id": src}, model="qwen", strength=None, qwen_model="qwen21-q4", **overrides)

    def runs():
        return sorted(os.listdir(root)) if os.path.isdir(root) else []

    missing = "c" * 64 + ".png"
    before = runs()
    status, _h, payload = tsg._create(s, body(extra_refs=[{"upload_id": missing, "caption": None}]))
    assert (status, payload["error"]) == (400, "reference image 1: upload %s not found" % missing)
    status, _h, payload = tsg._create(s, tsg._body(ws, {"upload_id": src}, extra_refs=[
        {"upload_id": up1, "caption": None}]))
    assert (status, payload["error"]) == (400, ZIMAGE_REFS)
    assert runs() == before
    status, _h, payload = tsg._create(s, body(extra_refs=[{"upload_id": up1, "caption": " the sword. "},
                                                          {"upload_id": up2, "caption": None}]))
    assert status == 201, payload
    run = payload["run"]["run"]
    run_dir = os.path.join(root, run)
    assert tsg._read(os.path.join(run_dir, "ref_01.png")) == png
    assert tsg._read(os.path.join(run_dir, "ref_02.jpg")) == jpeg
    record = tsg._record(run_dir)
    assert record["extra_refs"] == [{"file": "ref_01.png", "caption": "the sword", "sha256": up1.split(".")[0]},
                                    {"file": "ref_02.jpg", "caption": None, "sha256": up2.split(".")[0]}]
    job = lib.read_job(lib.job_dir(state, record["job"]))
    assert job["fields"]["extra_refs"] == [{"file": "ref_01.png", "caption": "the sword"},
                                           {"file": "ref_02.jpg", "caption": None}]
    assert job["argv"] == lib.seed_edit_argv(job["fields"], ws)
    tsg.stub_seed_edit(ws, tsg.OK_MODELS)
    lib._TOOL_HELP_CACHE.clear()
    before = runs()
    status, _h, payload = tsg._create(s, body(extra_refs=[{"upload_id": up1, "caption": None}]))
    assert (status, payload["error"]) == (409, lib.EXTRA_REFS_TOOL_MSG % "bin/seed-edit")
    assert runs() == before


# --- RI-T25 -------------------------------------------------------------------------------------------------

def test_rit25_character_create_and_seed_folder(env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    s, ws, state = env["srv"], env["ws"], env["state"]
    mt.stub_config(ws, {"character create --help": {"stdout": "  --extra-ref PATH[:CAPTION]  x\n"}})
    seed = _upload(s)
    ref = _upload(s, mt.PNG + b"ref")
    refs = [{"upload_id": ref, "caption": "the red scarf"}]
    base = {"ws": ws, "name": "kyra", "phrase": "the woman in grey", "seed_upload": seed,
            "qwen_model": "qwen21-q4", "loras": [], "extra_refs": refs}
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=base)
    assert status == 201, payload
    job = lib.read_job(lib.job_dir(state, payload["job"]["id"]))
    assert job["fields"]["extra_refs"] == refs
    assert job["argv"] == lib.character_argv("character-create", job["fields"], ws, state)
    descriptor = {"ws": ws, "name": "ronin", "phrase": "the ronin", "descriptor": "a lean man", "class_noun": "man",
                  "extra_refs": refs}
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=descriptor)
    assert status == 400 and ZIMAGE_REFS in payload["errors"], payload
    missing = "c" * 64 + ".png"
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(
        base, name="kyra-two", extra_refs=[{"upload_id": missing, "caption": None}]))
    assert status == 400 and "reference image 1: upload %s not found" % missing in payload["errors"], payload
    seeds = [{"name": "alpha.png", "upload_id": _upload(s, mt.PNG + b"a")},
             {"name": "beta.png", "upload_id": _upload(s, mt.PNG + b"b")}]
    folder = {"ws": ws, "name": "", "phrase": "the stranger", "seed": 7, "seeds": seeds, "preview": False}
    queued = len(lib.read_queue(state))
    status, _h, payload = mt.api(s, "POST", "/api/characters/seed-folder", body=dict(
        folder, extra_refs=[{"upload_id": missing, "caption": None}]))
    assert status == 400, payload
    assert len(lib.read_queue(state)) == queued
    status, _h, payload = mt.api(s, "POST", "/api/characters/seed-folder", body=dict(folder, extra_refs=refs))
    assert status == 201 and payload["queued"] == 2, payload
    for row in payload["seeds"]:
        assert lib.read_job(lib.job_dir(state, row["job"]["id"]))["fields"]["extra_refs"] == refs
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(job["fields"], force=True))
    assert status == 201, payload
    again = lib.read_job(lib.job_dir(state, payload["job"]["id"]))
    assert again["fields"]["extra_refs"] == job["fields"]["extra_refs"]
    mt.stub_config(ws, {})
    lib._TOOL_HELP_CACHE.clear()
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(base, name="kyra-three"))
    assert (status, payload["error"]) == (409, lib.EXTRA_REFS_TOOL_MSG % "bin/character create")


# --- RI-T26 -------------------------------------------------------------------------------------------------

def test_rit26_regenerate_checks_the_cap(env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    s, ws = env["srv"], env["ws"]
    references = [{"file": "references/ref_%02d.png" % k, "caption": None, "sha256": "%064x" % k} for k in (1, 2, 3)]
    _write_record(env["characters"], "kyra", "character.json",
                  {"name": "kyra", "source": {"type": "seed_image", "path": "/x/seed.png"},
                   "edit": {"qwen_model": {"id": "qwen21-q4"}, "loras": []}, "references": references})
    status, _h, payload = mt.api(s, "POST", "/api/characters/kyra/regenerate",
                                 body={"ws": ws, "qwen_model": "qwen2511-bf16", "loras": []})
    assert (status, payload["errors"]) == (400, [
        "Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 2 reference images per edit (3 given)"])
    status, _h, payload = mt.api(s, "POST", "/api/characters/kyra/regenerate",
                                 body={"ws": ws, "qwen_model": "qwen21-q4", "loras": []})
    assert status == 201, payload
    status, _h, payload = mt.api(s, "POST", "/api/characters/ghost/regenerate",
                                 body={"ws": ws, "qwen_model": "qwen21-q4", "loras": []})
    assert status == 201, payload


# --- RI-T27 -------------------------------------------------------------------------------------------------

def test_rit27_without_references_the_requests_are_unchanged(env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    monkeypatch.setattr(srv, "seed_free_gib", lambda path: 100.0)
    s, ws, state = env["srv"], env["ws"], env["state"]
    seen = _light_calls(monkeypatch)
    src = _upload(s)
    seed = _upload(s, mt.PNG + b"seed")
    seeds = [{"name": "alpha.png", "upload_id": _upload(s, mt.PNG + b"a")},
             {"name": "beta.png", "upload_id": _upload(s, mt.PNG + b"b")}]
    for n, extra in enumerate(({}, {"extra_refs": []})):
        status, _h, payload = tsg._create(s, tsg._body(ws, {"upload_id": src}, candidates=1, **extra))
        assert status == 201, payload
        run_dir = os.path.join(tsg._runs_root(ws), payload["run"]["run"])
        record = tsg._record(run_dir)
        assert "extra_refs" not in record
        assert "extra_refs" not in lib.read_job(lib.job_dir(state, record["job"]))["fields"]
        status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(
            {"ws": ws, "name": "kyra-%d" % n, "phrase": "the woman", "seed_upload": seed}, **extra))
        assert status == 201, payload
        assert "extra_refs" not in lib.read_job(lib.job_dir(state, payload["job"]["id"]))["fields"]
        folder = {"ws": ws, "name": "p%d" % n, "phrase": "the stranger", "seed": 7, "seeds": seeds, "preview": False}
        status, _h, payload = mt.api(s, "POST", "/api/characters/seed-folder", body=dict(folder, **extra))
        assert status == 201, payload
        for row in payload["seeds"]:
            assert "extra_refs" not in lib.read_job(lib.job_dir(state, row["job"]["id"]))["fields"]
    assert _help_calls(seen) == []


# --- RI-T28 -------------------------------------------------------------------------------------------------

FAKE_DOM = r"""
const nodes = {};
function make(tag) {
  return {tag: tag, textContent: "", disabled: false, value: "", files: [], children: [], firstChild: null,
          appendChild: function (c) { this.children.push(c); this.firstChild = this.children[0] || null; return c; },
          removeChild: function (c) { this.children.splice(this.children.indexOf(c), 1);
                                      this.firstChild = this.children[0] || null; },
          addEventListener: function () {}, click: function () {}};
}
function $(selector) { if (!nodes[selector]) { nodes[selector] = make("div"); } return nodes[selector]; }
function el(tag, attrs, children) {
  const n = make(tag);
  Object.keys(attrs || {}).forEach(function (k) { if (k !== "text") { n[k] = attrs[k]; } });
  if (attrs && attrs.text) { n.textContent = attrs.text; }
  (children || []).forEach(function (c) { n.appendChild(c); });
  return n;
}
function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } return node; }
async function uploadFile() { return "x"; }
"""


def test_rit28_the_page():
    static, html, js = _page()
    ids = ["se-xr-%s" % i for i in ("box", "add", "file", "status", "note", "list")]
    ids += ["ch-xr-%s" % i for i in ("box", "add", "file", "status", "note", "list")] + ["ch-rq-xr-note"]
    for i in ids:
        assert html.count('id="%s"' % i) == 1, i
    assert html.index('id="se-critic-box"') < html.index('id="se-xr-box"') < html.index('id="se-strength-box"')
    assert html.index('id="ch-cq-qwen-box"') < html.index('id="ch-xr-box"') < html.index('id="ch-create"')
    assert js.count("  function refPicker(prefix) {") == 1
    assert js.count('const SEED_REFS = refPicker("se-xr");') == 1
    assert js.count('const CHARACTER_REFS = refPicker("ch-xr");') == 1
    assert "body.extra_refs = SEED_REFS.fields();" in _function(js, "  function seedBody() {")
    assert "body.extra_refs = CHARACTER_REFS.fields();" in _function(js, "  async function createCharacter(force) {")
    for text in (html, js):
        assert not re.search(r"https?://", text)
        assert not re.search(r"\son[a-z]+=", text)
        assert "style=" not in text
        assert not re.search(r"alert\(|confirm\(|prompt\(|eval\(|new Function", text.replace(
            "new Function(\"$\"", ""))
    assert shutil.which("node") is None or __import__("subprocess").run(
        [shutil.which("node"), "--check", os.path.join(static, "app.js")]).returncode == 0
    if shutil.which("node") is None:
        return
    factory = _function(js, "  function refPicker(prefix) {")
    script = FAKE_DOM + factory + r"""
const out = {};
const up = function (c) { return {upload_id: "a".repeat(64) + ".png", caption: c}; };
let p = refPicker("x");
p.items = [up(" the sword "), {upload_id: "b".repeat(64) + ".png", caption: ""}];
p.update({max_references: 10, label: "Q"}, "", 2, "H");
out.a = {note: $("#x-note").textContent, on: p.on, fields: p.fields().map(function (f) { return f.caption; }),
         first: $("#x-list").children[0].children[0]};
p = refPicker("y");
p.items = [up("a"), {upload_id: "b".repeat(64) + ".png", caption: ""}, {upload_id: "c".repeat(64) + ".png", caption: ""}];
p.update({max_references: 3, label: "B"}, "", 2, "H");
out.b = {note: $("#y-note").textContent, over: p.over()};
p = refPicker("z");
p.update({max_references: 1, label: "S"}, "", 2, "H");
out.c = {note: $("#z-note").textContent, on: p.on};
p = refPicker("w");
p.items = [up("kept")];
p.update(null, "Z", 2, "H");
out.d = {note: $("#w-note").textContent, on: p.on, fields: p.fields()};
p = refPicker("v");
p.items = [up("k")];
p.update({max_references: 10, label: "Q"}, "", 1, "H");
out.e = $("#v-list").children[0].children[0];
console.log(JSON.stringify(out));
"""
    out = _node(script)
    assert out["a"]["note"] == "H" and out["a"]["on"] is True and out["a"]["fields"] == ["the sword", None]
    assert out["a"]["first"].startswith("Picture 2:")
    assert out["b"] == {"note": "B takes at most 2 reference images; remove 1.", "over": True}
    assert out["c"] == {"note": "S reads only the first picture, so it takes no reference images.", "on": False}
    assert out["d"] == {"note": "Z", "on": False, "fields": []}
    assert out["e"].startswith("Picture 1:")


# --- RF4b ---------------------------------------------------------------------------------------------------

def test_rit_rf4b_non_ascii_caption(seed_env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    s, ws, state = seed_env["srv"], seed_env["ws"], seed_env["state"]
    stub_seed_edit_refs(ws, tsg.OK_MODELS)
    src = tsg._upload(s, mt.PNG)
    up = tsg._upload(s, mt.PNG + b"r1")
    status, _h, payload = tsg._create(s, tsg._body(
        ws, {"upload_id": src}, model="qwen", strength=None, qwen_model="qwen21-q4",
        extra_refs=[{"upload_id": up, "caption": "la épée. "}]))
    assert status == 201, payload
    run_dir = os.path.join(tsg._runs_root(ws), payload["run"]["run"])
    record = tsg._record(run_dir)
    assert record["extra_refs"][0]["caption"] == "la épée"
    job = lib.read_job(lib.job_dir(state, record["job"]))
    assert os.path.join(run_dir, "ref_01.png") + ":la épée" in job["argv"]


# --- RF5 ----------------------------------------------------------------------------------------------------

def test_rit_rf5_seed_folder_preview_skips_the_probe(env, monkeypatch):
    monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})
    s, ws, state = env["srv"], env["ws"], env["state"]
    seen = _light_calls(monkeypatch)
    ref = _upload(s, mt.PNG + b"ref")
    seeds = [{"name": "alpha.png", "upload_id": _upload(s, mt.PNG + b"a")},
             {"name": "beta.png", "upload_id": _upload(s, mt.PNG + b"b")}]
    folder = {"ws": ws, "name": "", "phrase": "the stranger", "seed": 7, "seeds": seeds,
              "extra_refs": [{"upload_id": ref, "caption": "the red scarf"}]}
    status, _h, payload = mt.api(s, "POST", "/api/characters/seed-folder", body=dict(folder, preview=True))
    assert status == 200, payload
    assert _help_calls(seen) == []
    status, _h, payload = mt.api(s, "POST", "/api/characters/seed-folder", body=dict(folder, preview=False))
    assert (status, payload["error"]) == (409, lib.EXTRA_REFS_TOOL_MSG % "bin/character create")
    assert lib.read_queue(state) == []


# --- review fix: the folder Queue shows a 409 that has no per-seed result ------------------------------------

def test_rit_folder_queue_409_without_seeds_shows_the_error():
    _static, _html, js = _page()
    body = _function(js, "  async function queueFolder(box) {")
    guard = "if (res.status === 409 && !(res.data && res.data.seeds)) { res.status = 400; }"
    assert guard in body
    assert "if (res.status === 201 || (res.status === 409 && res.data && res.data.seeds)) {" in body
    assert body.index(guard) < body.index("res.status === 201 ||") < body.index("} else if (res.status === 400) {")
    assert "folderError(res)" in body[body.index("} else if (res.status === 400) {"):]
