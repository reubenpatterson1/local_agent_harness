"""Tests for bin/ltx-movie --seed-outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md, Section 6.2:
SOT15-SOT22): the option rules, Phase 0 for every aspect, the 1024x576 geometry downstream, Phase 0's failures, the
unchanged run without the flag, the dry run, the memory warnings and the critic wiring.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_seed_outpaint.py

Rules (spec 6.2): bin/ltx-movie is loaded with SourceFileLoader, spec_from_loader, module_from_spec and exec_module
as ltx_movie_sop. The clean_env fixture sets HOME, HF_HOME and Z_IMAGE_HF_HOME under tmp_path, sets
QWEN_LTX_MEM_GIB=128, unsets LTX_MAX_AREA_CELLS and QWEN_LTX_AUTOTUNE, and patches _story_dir to
<tmp>/stories/<id> and _qwen_edit to test_seed_conform.FakeQE. No test loads a model, renders, contacts a server or
touches port 8177 or 8178. Stdlib, PIL and pytest.
"""

import argparse
import importlib.machinery
import importlib.util
import json
import os
import types

import pytest
from PIL import Image

import movie_ui_testutil as mt
import qwen_edit
import seed_conform as sc
import test_ltx_movie_shots_seed as sse
import test_seed_conform as tsc

WS = mt.WS
UNC = [{"id": "uncensored", "scale": 1.0}]
ASPECTS = {"4:3": (1600, 1200), "1:1": (1000, 1000), "9:16": (1080, 1920), "1:3": (600, 1800), "3:1": (1800, 600),
           "21:9": (2520, 1080), "16:9": (1920, 1080), "within 3%": (1600, 920)}
PLAIN = ("16:9", "within 3%")
ASPECT_ERROR = ("Error: seed image is 400x1600 (aspect ratio 0.250:1), outside the supported range 1:3 to 3:1; supply "
                "a seed image whose width/height ratio is between 0.333 and 3.0\n")


def _load_movie():
    path = os.path.join(WS, "bin", "ltx-movie")
    loader = importlib.machinery.SourceFileLoader("ltx_movie_sop", path)
    spec = importlib.util.spec_from_loader("ltx_movie_sop", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


movie = _load_movie()


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """Spec 6.2's environment; returns {"tmp", "qe"}."""
    tmp = os.path.realpath(str(tmp_path))
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    for key in list(os.environ):
        if key.startswith("SEED_EDIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("SEED_EDIT_USER_LORAS", os.path.join(tmp, "no-user-loras.json"))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.setenv("HF_HOME", os.path.join(tmp, "hf"))
    monkeypatch.setenv("Z_IMAGE_HF_HOME", os.path.join(tmp, "zi"))
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "128")
    monkeypatch.delenv("LTX_MAX_AREA_CELLS", raising=False)
    monkeypatch.delenv("QWEN_LTX_AUTOTUNE", raising=False)
    qe = tsc.FakeQE()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: qe)
    monkeypatch.setattr(movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    return {"tmp": tmp, "qe": qe}


def _seed(tmp, size):
    return tsc._seed(os.path.join(tmp, "seed-%dx%d.png" % size), size)


def _args(seed_path, story_id="s1", *extra, **overrides):
    """bin/ltx-movie's parsed args of a --seed-outpaint run, after the resolvers (seed_edit None unless given)."""
    args = movie.build_parser().parse_args(["a narrative", "--story-id", story_id, "--seed-image", seed_path,
                                            "--seed-outpaint"] + list(extra))
    args.seed_edit = None
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def _story(tmp, story_id):
    return os.path.join(tmp, "stories", story_id)


def _size(path):
    with Image.open(path) as img:
        return img.size


def _raise(*a, **kw):
    raise AssertionError("must not be called")


# --- SOT15: option rules ----------------------------------------------------------------------------------------

def _main(capsys, *argv):
    rc = movie.main(["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora"] + list(argv))
    return rc, capsys.readouterr()


def test_sot15_option_rules(clean_env, capsys, monkeypatch, tmp_path):
    seed = _seed(clean_env["tmp"], (1600, 1200))
    rc, out = _main(capsys, "--seed-outpaint")
    assert (rc, out.err) == (2, "Error: --seed-outpaint needs --seed-image\n")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint", "--video-width", "704", "--video-height", "448")
    assert (rc, out.err) == (2, "Error: --seed-outpaint renders at 1024x576; omit --video-width/--video-height or "
                                "give 1024 and 576\n")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint", "--video-width", "1024", "--video-height", "576")
    assert rc == 0, out.err
    rc, out = _main(capsys, "--seed-image", seed, "--video-width", "1024", "--video-height", "576")
    assert (rc, out.err) == (2, "Error: video geometry is derived from --seed-image; omit --video-width/--video-height\n")
    empty = os.path.join(str(tmp_path), "partial-ws")
    os.makedirs(empty)
    monkeypatch.setattr(movie, "WS", empty)
    assert movie._resolve_seed_outpaint(_args(seed)) == 2
    assert capsys.readouterr().err == ("Error: --seed-outpaint needs %s, which this workspace does not have\n"
                                       % os.path.join(empty, "seed_conform.py"))
    args = _args(seed)
    args.seed_outpaint = False
    assert movie._resolve_seed_outpaint(args) == 0
    assert "--seed-outpaint" in movie.build_parser().format_help()


# --- SOT16: Phase 0 for every aspect ----------------------------------------------------------------------------

def test_sot16_phase_0_for_every_aspect(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    for name, size in ASPECTS.items():
        story_id = "s-%dx%d" % size
        seed = _seed(tmp, size)
        args = _args(seed, story_id)
        before = len(qe.calls)
        assert movie.phase0_seed(args) == 0, name
        conformed = os.path.join(_story(tmp, story_id), "seed-conformed.png")
        assert (args.video_width, args.video_height, args.seed_pad_px) == (1024, 576, 0), name
        assert args.seed_image == conformed and args.seed_image_original == seed, name
        assert _size(conformed) == (2048, 1152), name
        assert _size(os.path.join(_story(tmp, story_id), "seed_downscaled.png")) == (1024, 576), name
        assert args.seed_downscaled_path == os.path.join(_story(tmp, story_id), "seed_downscaled.png"), name
        assert len(qe.calls) - before == (0 if name in PLAIN else 1), name
        if name not in PLAIN:
            assert (qe.calls[-1]["model_id"], qe.calls[-1]["loras"]) == ("qwen21-q4", []), name
    capsys.readouterr()
    seed = _seed(tmp, (1600, 1200))
    args = _args(seed, "s-model", seed_edit={"qwen_model": "qwen2511-q4", "loras": UNC})
    assert movie.phase0_seed(args) == 0
    assert (qe.calls[-1]["model_id"], qe.calls[-1]["loras"]) == ("qwen2511-q4", [])
    story = _story(tmp, "s-model")
    conformed = os.path.join(story, "seed-conformed.png")
    with open(os.path.join(story, "seed_conform.json"), encoding="utf-8") as f:
        record = json.load(f)
    assert capsys.readouterr().out.splitlines() == [
        "=== Phase 0: seed image ===",
        "seed outpaint: %s (1600x1200 after EXIF orientation): a Qwen edit extends the scene left and right, 25%% of "
        "the 1024x576 frame" % seed,
        "seed outpaint: %s; 1024x576; seed 0; prompt: %s" % (qwen_edit.generator_text("qwen2511-q4", []),
                                                              sc.OUTPAINT_PROMPT),
        "seed outpaint: %s (4.5 s; centre difference 0.0, band change %.1f)" % (conformed, record["band_change"]),
        "seed image OK: %s (1600x1200 after EXIF orientation) -> %s (2048x1152) -> video geometry 1024x576 (fixed by "
        "--seed-outpaint, residual pad 0 px, 1.87x of the measured 704x448 area); story-model copy %s"
        % (seed, conformed, os.path.join(story, "seed_downscaled.png"))]
    lines = {}
    for name in ("16:9", "within 3%", "9:16", "3:1"):
        size = ASPECTS[name]
        lines[name] = movie._seed_outpaint_plan_line("x.png", size, movie._image_fit().conform_plan(
            size[0], size[1], 1024, 576))
    assert lines == {
        "16:9": "seed outpaint: x.png (1920x1080 after EXIF orientation): exactly 16:9; scaled to 1024x576, nothing "
                "added or cropped",
        "within 3%": "seed outpaint: x.png (1600x920 after EXIF orientation): within 3% of 16:9; scaled to cover "
                     "1024x576, cropping 13 px",
        "9:16": "seed outpaint: x.png (1080x1920 after EXIF orientation): a Qwen edit extends the scene left and "
                "right, 68% of the 1024x576 frame",
        "3:1": "seed outpaint: x.png (1800x600 after EXIF orientation): a Qwen edit extends the scene above and "
               "below, 41% of the 1024x576 frame"}


# --- Review Focus 1: an EXIF-rotated phone photo is planned and outpainted at its oriented size --------------------

def test_so_review_focus_1_an_exif_rotated_seed(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    seed = sse._seed_jpeg(os.path.join(tmp, "phone.jpg"))
    args = _args(seed, "s-exif")
    assert movie.phase0_seed(args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == ("seed outpaint: %s (100x200 after EXIF orientation): a Qwen edit extends the scene left and "
                        "right, 72%% of the 1024x576 frame" % seed)
    story = _story(tmp, "s-exif")
    with open(os.path.join(story, "seed_conform.json"), encoding="utf-8") as f:
        record = json.load(f)
    assert (record["source_width"], record["source_height"], record["bands"]) == (100, 200, ["left", "right"])
    assert _size(os.path.join(story, "seed_conform_work", "outpaint-original.png")) == (100, 200)
    assert _size(args.seed_image) == (2048, 1152) and len(qe.calls) == 1


# --- SOT17: downstream geometry ---------------------------------------------------------------------------------

def test_sot17_downstream_geometry(clean_env, monkeypatch):
    tmp = clean_env["tmp"]
    seed = _seed(tmp, (1080, 1920))
    args = _args(seed, "s1")
    assert movie.phase0_seed(args) == 0
    assert movie._still_size(args) == (2048, 1152)
    assert movie._seed_edit_size(args, 32) == (1024, 576)
    assert movie._ltx2_skill().validate_geometry(1024, 576, 145) is None
    flags = movie._render_flags(args)
    i = flags.index("--width")
    assert flags[i:i + 4] == ["--width", "1024", "--height", "576"]
    shots = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: shots)
    story_dir = sse._write_story(tmp, "s1")
    shot_args = sse._phase_args(tmp, seed_image=args.seed_image, video_width=1024, video_height=576)
    assert movie._phase2_shots_seed(shot_args) == 0
    assert [call["size"] for call in shots.calls["run_jobs"]] == [(1024, 576)]
    for n in (1, 2, 3):
        assert _size(sse._still(story_dir, n)) == (2048, 1152)
    conformed_sha = sc.sha256_file(os.path.join(story_dir, "seed-conformed.png"))
    assert [e["source_sha256"] for e in sse._record(story_dir)["panels"]] == [conformed_sha] * 3


# --- SOT18: Phase 0 failures ------------------------------------------------------------------------------------

def test_sot18_phase_0_failures(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    seed = _seed(tmp, (1600, 1200))
    memory = qwen_edit.Unavailable("only 3.0 GiB available after waiting 600 s; Qwen-Image-2.1 q4 needs 20 GiB; free "
                                   "memory and retry")
    cases = (("problem", "Qwen-Image-2.1 q4 is unavailable: not installed",
              sc.SELECTION_ERROR % "Qwen-Image-2.1 q4 is unavailable: not installed"),
             ("wait_error", memory, sc.MEMORY_ERROR % memory),
             ("outcome", "blocked", sc.BLOCKED_ERROR % "Qwen-Image-2.1 q4"))
    for attr, value, text in cases:
        qe.problem = qe.wait_error = None
        qe.outcome = "ok"
        setattr(qe, attr, value)
        args = _args(seed, "s-" + attr)
        assert movie.phase0_seed(args) == 1, attr
        assert capsys.readouterr().err == "Error: %s\n" % text, attr
        assert (args.seed_image, args.video_width, args.video_height) == (seed, None, None), attr
        assert not hasattr(args, "seed_image_original"), attr
        assert not os.path.exists(os.path.join(_story(tmp, "s-" + attr), "seed-conformed.png")), attr
    qe.outcome = "ok"
    narrow = tsc._seed(os.path.join(tmp, "narrow.png"), (400, 1600))
    args = _args(narrow, "s-narrow")
    assert movie.phase0_seed(args) == 2
    assert capsys.readouterr().err == ASPECT_ERROR
    assert not os.path.exists(os.path.join(_story(tmp, "s-narrow"), "seed_conform.json"))


# --- SOT19: flag off --------------------------------------------------------------------------------------------

def test_sot19_flag_off_is_unchanged(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    monkeypatch.setattr(movie, "_seed_conform", _raise)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    seed = tsc._seed(os.path.join(tmp, "big.png"), (4000, 3000))
    downscaled = os.path.join(_story(tmp, "s1"), "seed_downscaled.png")
    want = ["=== Phase 0: seed image ===",
            "seed image OK: %s (4000x3000 after EXIF orientation) -> video geometry 512x384 (residual pad 0 px, 0.62x "
            "of the measured 704x448 area); story-model copy %s" % (seed, downscaled)]
    for args in (argparse.Namespace(story_id="s1", seed_image=seed), _args(seed, "s1", seed_outpaint=False)):
        assert movie.phase0_seed(args) == 0
        assert capsys.readouterr().out.splitlines() == want
        assert (args.video_width, args.video_height, args.seed_pad_px, args.seed_image) == (512, 384, 0, seed)
        assert not os.path.exists(os.path.join(_story(tmp, "s1"), "seed-conformed.png"))
        assert _size(downscaled) == (1024, 768)


# --- SOT20: the dry run -----------------------------------------------------------------------------------------

DRY_PARAGRAPH = (
    "Would validate %s (readable image, every edge >= 64px, aspect 1:3 to 3:1), conform it to 16:9 for a fixed "
    "1024x576 movie (one Qwen edit with qwen21-q4 at 1024x576, seed 0, screened with content safety (skill "
    "ltx_movie_seed_outpaint), then the original pasted back over the centre; a blocked or failed outpaint stops the "
    "run and a rerun reuses the recorded one), write %s (2048x1152) and %s, and write a story-model copy of the "
    "conformed seed (1024x576) to %s. Every later phase uses %s as the seed. Nothing is cropped beyond a sliver of at "
    "most 3%% and there are no bars.")


def test_sot20_the_dry_run(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    monkeypatch.setattr(movie, "_seed_conform", _raise)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    seed = _seed(tmp, (1600, 1200))
    story = _story(tmp, "s1")
    conformed = os.path.join(story, "seed-conformed.png")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint")
    assert rc == 0, out.err
    lines = out.out.splitlines()
    i = lines.index("--- Phase 0: seed image ---")
    assert lines[i + 1:i + 3] == [
        DRY_PARAGRAPH % (seed, conformed, os.path.join(story, "seed_conform.json"),
                         os.path.join(story, "seed_downscaled.png"), conformed),
        "seed outpaint: %s (1600x1200 after EXIF orientation): a Qwen edit extends the scene left and right, 25%% of "
        "the 1024x576 frame" % seed]
    stills = [line for line in lines if line.startswith("Command: ") and "ltx-story-images" in line]
    assert len(stills) == 1 and stills[0].endswith(" --seed-image " + conformed) and seed not in stills[0]
    assert "--width 2048 --height 1152" in stills[0]
    assert not os.path.exists(story) or os.listdir(story) == []
    critic = movie.build_parser().parse_args(["n", "--story-id", "s1", "--seed-image", seed, "--seed-outpaint",
                                              "--critic", "--critic-rounds", "3"])
    critic.seed_edit = None
    plan = movie._image_fit().conform_plan(1600, 1200, 1024, 576)
    movie._print_seed_outpaint_plan(critic, movie._story_paths("s1"), plan)
    assert "seed 0, screened with content safety (skill ltx_movie_seed_outpaint), then the original pasted back over " \
           "the centre; a blocked or failed outpaint stops the run and a rerun reuses the recorded one; the image " \
           "critic judges it (at most 3 redo rounds)), write " in capsys.readouterr().out
    plain = movie.build_parser().parse_args(["n", "--story-id", "s1", "--seed-image", seed, "--seed-outpaint"])
    movie._print_seed_outpaint_plan(plain, movie._story_paths("s1"), movie._image_fit().conform_plan(
        1920, 1080, 1024, 576))
    movie._print_seed_outpaint_plan(plain, movie._story_paths("s1"), None)
    printed = capsys.readouterr().out
    assert "1024x576 movie (no Qwen edit: the seed only needs scaling), write " in printed
    assert "1024x576 movie (decided at Phase 0), write " in printed
    narrow = tsc._seed(os.path.join(tmp, "narrow.png"), (400, 1600))
    rc, out = _main(capsys, "--seed-image", narrow, "--seed-outpaint")
    assert (rc, out.err) == (2, ASPECT_ERROR)
    shots = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: shots)
    sse._write_story(tmp, "s1")
    rc, out = _main(capsys, "--shots", "--seed-image", seed, "--seed-edit-model", "qwen21-q4", "--seed-outpaint")
    assert rc == 0, out.err
    lines = out.out.splitlines()
    i = lines.index("--- Phase 2: stills ---")
    assert lines[i + 1].startswith("Would edit the seed into every panel's still with ")
    assert " at 1024x576, seed 0, in one Qwen child" in lines[i + 1] and " at 2048x1152 and recorded in " in lines[i + 1]
    assert lines[i + 2] == "Panels: decided at Phase 2, after the Phase 0 seed outpaint"
    assert shots.calls["run_jobs"] == [] and not os.path.exists(conformed)


# --- SOT21: memory warnings -------------------------------------------------------------------------------------

MEMORY_64 = ("Warning: --seed-outpaint renders every clip at 1024x576 (144 cells of 64 px), a size measured only on "
             "a 128 GB host (about 6 min per panel); this host has 64 GiB of memory and may run out of it. "
             "Proceeding: the flag asked for 1024x576.")
CAP_77 = ("Warning: LTX_MAX_AREA_CELLS=77 asks for at most 77 cells, but --seed-outpaint fixes 1024x576 (144 cells) "
          "and ignores it.")


def test_sot21_memory_warnings(clean_env, capsys, monkeypatch):
    assert movie._seed_outpaint_warnings() == []
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "64")
    assert movie._seed_outpaint_warnings() == [MEMORY_64]
    seed = _seed(clean_env["tmp"], (1920, 1080))
    assert movie.phase0_seed(_args(seed, "s-64")) == 0
    assert capsys.readouterr().err == MEMORY_64 + "\n"
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "not-a-number")
    assert movie._seed_outpaint_warnings() == [MEMORY_64.replace("64 GiB of", "an unknown amount of")]
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "128")
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "77")
    assert movie._seed_outpaint_warnings() == [CAP_77]
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "144")
    assert movie._seed_outpaint_warnings() == []
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "abc")
    assert movie._seed_outpaint_warnings() == []


# --- SOT22: the critic in Phase 0 -------------------------------------------------------------------------------

class _Recorder(object):
    """A seed_conform stand-in whose conform_seed records its arguments and writes a 2048x1152 conformed still."""

    def __init__(self):
        self.calls = []

    def conform_seed(self, src_path, files, plan, seed, **kw):
        self.calls.append(dict(kw, src_path=src_path, action=plan["action"], seed=seed))
        os.makedirs(os.path.dirname(files["conformed"]), exist_ok=True)
        Image.new("RGB", (2048, 1152), (9, 9, 9)).save(files["conformed"])
        return None, {}


def test_sot22_the_critic_in_phase_0(clean_env, monkeypatch):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    recorder, loads = _Recorder(), []
    critic = types.SimpleNamespace(DEFAULT_ROUNDS=2)
    monkeypatch.setattr(movie, "_seed_conform", lambda: recorder)
    monkeypatch.setattr(movie, "_image_critic", lambda: loads.append(1) or critic)
    seed = _seed(tmp, (1600, 1200))
    wide = _seed(tmp, (1920, 1080))
    for story_id, path, extra, want_critic, want_rounds, want_qe in (
            ("c1", seed, ("--critic",), critic, 2, qe),
            ("c2", seed, ("--critic", "--critic-rounds", "3"), critic, 3, qe),
            ("c3", seed, (), None, None, qe),
            ("c4", wide, ("--critic",), None, None, None)):
        before = len(loads)
        assert movie.phase0_seed(_args(path, story_id, *extra)) == 0, story_id
        call = recorder.calls[-1]
        assert call["critic"] is want_critic and call["rounds"] == want_rounds and call["qe"] is want_qe, story_id
        assert (call["model_id"], call["loras"], call["seed"]) == ("qwen21-q4", [], 0), story_id
        assert len(loads) - before == (1 if want_critic is not None else 0), story_id


def test_sot29_outpaint_ignores_the_area_cap_env(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    monkeypatch.setattr(movie, "_seed_conform", _raise)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    seed = _seed(tmp, (1600, 1200))
    for value in ("abc", "20"):
        monkeypatch.setenv("LTX_MAX_AREA_CELLS", value)
        rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint")
        assert rc == 0, (value, out.err)
        if value == "20":
            assert "Warning: LTX_MAX_AREA_CELLS=20 asks for at most 20 cells" in out.out
        rc, out = _main(capsys, "--seed-image", seed)
        assert rc == 2, value
