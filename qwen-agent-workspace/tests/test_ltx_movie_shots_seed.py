"""Tests for bin/ltx-movie's shots mode with a seed image (docs/superpowers/specs/2026-11-05-compose-shots-seed-
edit-design.md, Sections 3 and 6.2: SET1-SET15, with the plan's Review Focus pins 1-4): every panel's still is a
Qwen edit of the original seed, made in one batch, screened, fitted, recorded in seed_edits.json and reused on a
rerun; the option rules, the story prompt, the phase tuples and the dry run.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_shots_seed.py

Rules (spec 6.1): bin/ltx-movie is loaded with SourceFileLoader, spec_from_loader, module_from_spec and
exec_module as ltx_movie_sse. The clean_env fixture sets HOME, HF_HOME and Z_IMAGE_HF_HOME under tmp_path,
removes HF_HUB_CACHE and every SEED_EDIT_* variable, and patches _story_dir to <tmp>/stories/<id> and _qwen_edit
to the multi-job fake _FakeShotsQwenEdit (the real qwen_edit's pure parts, and recorders for selection_problem,
wait_for_memory and run_jobs). SET15 and Review Focus 3 use the real qwen_edit instead, with test_qwen_edit's
env fixture and the stub children of tests/test_seed_edit_tool.py. No test loads a model, renders, contacts a
server or touches port 8177 or 8178. Stdlib, PIL and pytest.

ICT17-ICT19 (docs/superpowers/specs/2026-11-27-image-critic-design.md, 6.2) pin --critic: _resolve_critic's rules,
a shots seed run whose panel 2 the critic re-edits (the real image_critic with test_image_critic's FakeCD, so no
VLM is reached) and the unchanged run without the flag.
"""

import argparse
import glob
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import types

import pytest
from PIL import Image

import movie_ui_testutil as mt
import image_critic
import qwen_edit
import test_image_critic as ict
import test_seed_edit_tool as st
from test_qwen_edit import _bf16_cache, _mflux_ready, env  # noqa: F401

WS = mt.WS
UNC = [{"id": "uncensored", "scale": 1.0}]
PREFIX = ("Edit this photo into a new shot of the same film. Every person from the photo who appears in the new "
          "shot keeps exactly the same face, hair, skin tone, build and clothing. Change their pose and action, "
          "the place, the background, the lighting, the framing and the camera angle to match the new shot, and "
          "leave out anyone the new shot does not describe. The new shot: ")
LORA_NOTE = ("note: Z-Image stills LoRAs (character, location and catalog stills LoRAs) do not apply to Qwen "
             "edits; every panel's still is edited without them")
SETTING = "The setting is a rain-soaked stone harbour at night, wet cobbles underfoot, under amber lamplight."
WOMAN = "The woman in a red coat is a tall woman in her thirties with short black hair and a red wool coat."
IMAGES = [SETTING + " " + WOMAN + " She stands at the end of the quay facing right; medium shot, eye level.",
          SETTING + " " + WOMAN + " She runs along the quay toward the camera; wide shot, low angle.",
          SETTING + " " + WOMAN + " She looks out to sea; close-up, eye level."]
STYLE = "Muted teal and amber colour with soft film grain."
ENTRY_KEYS = ["n", "status", "created", "label", "source", "source_sha256", "original", "prompt", "seed", "width",
              "height", "still_width", "still_height", "qwen_model", "loras", "steps", "scheduler", "output",
              "still", "still_sha256", "seconds", "error"]


def _story_md(images=IMAGES, style=STYLE, dialogue=False):
    """A shots story.md: a title, a summary, a Characters section and one panel per images item (no Image: line
    for None); panel 1 has a Style: line unless style is None; dialogue adds a Dialogue: line to every panel."""
    lines = ["# The harbour", "", "A woman waits on a harbour quay for a boat that never comes.", "",
             "## Characters",
             '- "the woman in a red coat": a tall woman in her thirties with short black hair and a red wool coat.',
             ""]
    for n, image in enumerate(images, start=1):
        lines.append("## Panel %d — Shot %d" % (n, n))
        if image is not None:
            lines.append("Image: %s" % image)
        if n == 1 and style is not None:
            lines.append("Style: %s" % style)
        lines.append("Motion: The woman in a red coat turns her head. The camera stays static.")
        if dialogue:
            lines.append("Dialogue: the woman in a red coat: Where are you?")
        lines.append("Narration: She waits.")
        lines.append("")
    return "\n".join(lines)


SHOTS_STORY = _story_md()


def _load_movie():
    path = os.path.join(WS, "bin", "ltx-movie")
    loader = importlib.machinery.SourceFileLoader("ltx_movie_sse", path)
    spec = importlib.util.spec_from_loader("ltx_movie_sse", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


movie = _load_movie()


class _FakeShotsQwenEdit(object):
    """Spec 6.1's multi-job fake qwen_edit: the real pure parts, and recorders for selection_problem,
    wait_for_memory (raises wait_error when set) and run_jobs. run_jobs handles the jobs in order by
    outcomes.get(n, "ok"): "ok" writes a (width, height) PNG of colour (0, 0, 40 * n) at output_path and reports
    12.5 s, "blocked" reports a block and writes nothing, "stop" stops (this job and every later one are failed);
    after the on_result of job interrupt_after it raises KeyboardInterrupt. It returns (results in job order,
    failure)."""
    MODEL_IDS = qwen_edit.MODEL_IDS
    SelectionError = qwen_edit.SelectionError
    Unavailable = qwen_edit.Unavailable

    def __init__(self):
        self.calls = {"selection_problem": [], "wait_for_memory": [], "run_jobs": []}
        self.reset()
        for name in ("cli_selection", "settings", "label", "multiple", "memory_floor", "generator_text"):
            setattr(self, name, getattr(qwen_edit, name))

    def reset(self):
        self.outcomes, self.failure, self.interrupt_after, self.wait_error = {}, None, None, None

    def selection_problem(self, model_id, loras):
        self.calls["selection_problem"].append((model_id, loras))
        return None

    def wait_for_memory(self, floor, label, tag="seed-edit"):
        self.calls["wait_for_memory"].append((floor, label, tag))
        if self.wait_error is not None:
            raise self.wait_error

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.calls["run_jobs"].append({"model_id": model_id, "loras": loras, "jobs": [dict(j) for j in jobs],
                                       "size": (width, height), "skill": skill, "work_dir": work_dir, "noun": noun})
        results, stopped = [], False
        for job in jobs:
            n = job["n"]
            outcome = "stop" if stopped else self.outcomes.get(n, "ok")
            if outcome == "stop":
                stopped = True
                results.append({"n": n, "output_path": job["output_path"], "status": "failed", "seconds": None})
                continue
            if outcome == "ok":
                Image.new("RGB", (width, height), (0, 0, 40 * n)).save(job["output_path"])
            result = {"n": n, "output_path": job["output_path"], "status": outcome, "seconds": 12.5}
            on_result(dict(result))
            results.append(result)
            if self.interrupt_after == n:
                raise KeyboardInterrupt()
        return results, self.failure


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """Spec 6.1: HOME, HF_HOME and Z_IMAGE_HF_HOME under tmp_path, no HF_HUB_CACHE and no SEED_EDIT_* variable;
    _story_dir is <tmp>/stories/<id> and _qwen_edit the multi-job fake. Returns {"tmp", "fake"}."""
    tmp = str(tmp_path)
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    for key in list(os.environ):
        if key.startswith("SEED_EDIT_") and key != "SEED_EDIT_USER_LORAS":
            monkeypatch.delenv(key)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.setenv("HF_HOME", os.path.join(tmp, "hf"))
    monkeypatch.setenv("Z_IMAGE_HF_HOME", os.path.join(tmp, "zi"))
    fake = _FakeShotsQwenEdit()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: fake)
    monkeypatch.setattr(movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    return {"tmp": tmp, "fake": fake}


def _seed_jpeg(path, color=(0, 200, 0)):
    """QET28's seed: a 200x100 JPEG whose EXIF orientation 6 makes it 100x200 when oriented."""
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (200, 100), color).save(path, "JPEG", exif=exif.tobytes())
    return path


def _write_story(tmp, story_id="s1", text=None):
    """<tmp>/stories/<story_id>/story.md with text (SHOTS_STORY by default); returns the story directory."""
    story_dir = os.path.join(tmp, "stories", story_id)
    os.makedirs(story_dir, exist_ok=True)
    with open(os.path.join(story_dir, "story.md"), "w", encoding="utf-8") as f:
        f.write(SHOTS_STORY if text is None else text)
    return story_dir


def _phase_args(tmp, **overrides):
    """Spec 6.1's phase args: a shots seed run of story s1 at 704x448, image seed 3, qwen21-q4 + uncensored @ 1,
    the seed <tmp>/seed.jpg (written on first use)."""
    seed = os.path.join(tmp, "seed.jpg")
    if not os.path.isfile(seed):
        _seed_jpeg(seed)
    values = dict(story_id="s1", seed_image=seed, video_width=704, video_height=448, image_seed=3,
                  seed_edit={"qwen_model": "qwen21-q4", "loras": UNC}, shots=True, redo_panels=[],
                  cast_members=[], location_pins=[], story_engine="robust", no_auto_lora=True, panels=3,
                  force_story=False, global_stills_loras=[], stills_lora_path=None)
    values.update(overrides)
    return argparse.Namespace(**values)


def _record(story_dir):
    with open(os.path.join(story_dir, "seed_edits.json"), encoding="utf-8") as f:
        return json.load(f)


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _jobs(fake):
    """The panel numbers of every run_jobs call, one list per call."""
    return [[job["n"] for job in call["jobs"]] for call in fake.calls["run_jobs"]]


def _prompt(n, images=IMAGES):
    return PREFIX + images[n - 1] + " " + STYLE


def _still(story_dir, n):
    return os.path.join(story_dir, "images", "panel_%02d.png" % n)


def _blocked_text(story_dir, panels):
    return ("Error: the content screen blocked the Qwen edit of the seed (Qwen-Image-2.1 q4) for panels %s of story "
            "s1; the movie stops here rather than use an unscreened, unedited or text-rendered still. Change those "
            "panels' Image: lines in %s, then rerun: every other panel's recorded still is reused\n"
            % (panels, os.path.join(story_dir, "story.md")))


# --- SET1 (SE2): the option rules of --shots with --seed-image -----------------------------------------------

def _parse(*extra):
    return movie.build_parser().parse_args(["a narrative", "--story-id", "s1"] + list(extra))


MODEL_RULE = ("Error: --shots with --seed-image needs --seed-edit-model: a Qwen model ID makes every panel's still "
              "an edit of the seed; as-is keeps the seed as panel 1 and renders every other panel's still with "
              "Z-Image\n")
ENGINE_RULE = ("Error: --shots with --seed-image needs the default story engine; it cannot be combined with %s\n")
STILLS_RULE = ("Error: --stills-lora cannot be combined with --shots and --seed-image: every panel's still is a Qwen "
               "edit of the seed, and Z-Image stills LoRAs do not apply to it\n")


def test_set1_the_shots_seed_option_rules(clean_env, capsys):
    tmp = clean_env["tmp"]
    seed = st.png(os.path.join(tmp, "seed.png"), (64, 64))
    override = os.path.join(tmp, "prompt.txt")
    with open(override, "w", encoding="utf-8") as f:
        f.write("x")
    shots = ["--shots", "--seed-image", seed]
    cases = [((), MODEL_RULE),
             (("--seed-edit-model", "qwen21-q4", "--story-legacy"), ENGINE_RULE % "--story-legacy"),
             (("--seed-edit-model", "qwen21-q4", "--story-prompt-override", override),
              ENGINE_RULE % "--story-prompt-override"),
             (("--seed-edit-model", "qwen21-q4", "--stills-lora", os.path.join(tmp, "x.safetensors")), STILLS_RULE)]
    for extra, text in cases:
        args = _parse(*(shots + list(extra)))
        assert movie._resolve_shots(args) == 2, extra
        assert capsys.readouterr().err == text, extra
    args = _parse(*(shots + ["--seed-edit-model", "qwen21-q4"]))
    assert movie._resolve_shots(args) == 0 and args.redo_panels == []
    assert movie._resolve_shots(_parse(*(shots + ["--seed-edit-model", "as-is"]))) == 0
    _write_story(tmp)
    args = _parse(*(shots + ["--seed-edit-model", "qwen21-q4", "--redo", "2"]))
    assert movie._resolve_shots(args) == 0 and args.redo_panels == [2]
    assert capsys.readouterr().err == ""


# --- SET2 (SE6): the shots story prompt has no seed preface ------------------------------------------------

def test_set2_the_shots_story_prompt_has_no_seed_preface():
    seeded = movie.build_story_prompt("N", "sid", 3, False, True, seconds="6", shots=True)
    assert seeded == movie.build_story_prompt("N", "sid", 3, seconds="6", shots=True)
    assert movie.SEED_IMAGE_PREFACE not in seeded and movie.SEED_IMAGE_POSTFACE not in seeded
    chained = movie.build_story_prompt("N", "sid", 3, False, True, seconds="6")
    assert chained.startswith(movie.SEED_IMAGE_PREFACE) and chained.endswith(movie.SEED_IMAGE_POSTFACE)


# --- SET3 (SE7, SEK3): a shots seed run has the ordinary shots phase tuple, with no Phase 1c ------------------

class _SeqArgs(object):
    """_phase_sequence's inputs for a shots seed run with a seed edit; keyword arguments override."""

    def __init__(self, **kwargs):
        self.no_stills, self.story_server_stop_after_story, self.seed_image = False, False, "x.png"
        self.story_only, self.shots, self.redo_panels = False, True, []
        self.seed_edit = {"qwen_model": "qwen21-q4", "loras": UNC}
        self.min_avail_gib, self.avail_timeout = 25.0, 1800
        for key, value in kwargs.items():
            setattr(self, key, value)


def _names(args):
    return tuple(p.__name__ for p in movie._phase_sequence(args))


def test_set3_shots_seed_runs_have_no_phase_1c():
    assert _names(_SeqArgs(story_server_stop_after_story=True)) == (
        "phase0_seed", "phase1_story", "phase_release_story_server", "phase2_stills", "phase3_manifest",
        "phase4_render")
    assert _names(_SeqArgs(story_server_stop_after_story=True, redo_panels=[2])) == (
        "phase0_seed", "phase1_story", "phase_release_story_server", "phase_redo_shots", "phase2_stills",
        "phase3_manifest", "phase4_render")
    assert _names(_SeqArgs(story_only=True)) == ("phase0_seed", "phase1_story")
    assert _names(_SeqArgs(story_server_stop_after_story=True, shots=False)) == (
        "phase0_seed", "phase1_story", "phase_release_story_server", "phase_seed_edit", "phase2_stills",
        "phase3_manifest", "phase4_render")


# --- SE4, SE5 (plan ruling R8): the three help texts and the docstring sentence ------------------------------

HELP = {
    "--seed-image": (
        "image that becomes the movie's literal first frame: Phase 0 derives the video width/height from its aspect "
        "ratio (1:3 to 3:1) and attaches a scaled copy to the Phase 1 story prompt; Phase 2 fits the ORIGINAL "
        "(scaled, never cropped) into panel_01.png at twice the video size, same as z_image, so ltx-2-mlx's own "
        "downscale keeps more real detail. With --shots, Phase 2 instead edits the ORIGINAL into every panel's "
        "still (see --seed-edit-model). Incompatible with --no-stills and with --video-width/--video-height."),
    "--seed-edit-model": (
        "with --seed-image: edit the seed into panel 1 with a Qwen registry edit model (qwen21-q4, qwen21-q8, "
        "qwen21-bf16, qwen2511-q4, qwen2511-bf16), prompted by panel 1's Image: text after Phase 1 and screened "
        "with content safety; as-is, like leaving the flag out, uses the seed unchanged. With --shots it is "
        "required and chooses the stills engine: an ID makes every panel's still an edit of the seed, each prompted "
        "by its own Image: text; as-is keeps the seed as panel 1 and renders every other panel's still with Z-Image "
        "and its stills LoRAs, as --shots does without a seed. See "
        "docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md, 2026-11-05-compose-shots-seed-edit-design.md "
        "and 2026-11-11-shots-zimage-engine-design.md."),
    "--shots": (
        "shots mode: every panel is its own shot with its own Image: still and is rendered from that still (no "
        "chaining; cuts between panels). Phase 1 uses the shots story template and enforces the shot rules (one "
        "action per Motion:, at most two cast characters per shot), Phase 2 renders a still for every panel, and "
        "every cast character LoRA defaults to 0.8. With --seed-image, --seed-edit-model (required) chooses the "
        "stills engine: an ID makes every panel's still a Qwen edit of the seed; as-is keeps the seed as panel 1 and "
        "renders every other panel's still with Z-Image. See docs/superpowers/specs/2026-10-06-shots-mode-design.md.")}
DOC_SENTENCE = (
    "so that only they re-render. With --seed-image (docs/superpowers/specs/2026-11-05-compose-shots-seed-edit-"
    "design.md), Phase 2 instead edits the seed into every panel's still with the Qwen model of --seed-edit-model "
    "(required), in one child, each panel prompted by its own Image: text, screened, recorded in seed_edits.json "
    "and reused on a rerun when nothing changed. Story engine")


def test_se4_se5_the_help_texts_and_the_docstring():
    actions = dict((a.option_strings[0], a) for a in movie.build_parser()._actions if a.option_strings)
    for flag, text in HELP.items():
        assert actions[flag].help == text, flag
    assert DOC_SENTENCE in " ".join(movie.__doc__.split())


# --- SET4 (SE8, SEK3): Phase 2 dispatches a shots seed run, and only it -------------------------------------

def test_set4_phase_2_dispatches_shots_seed_runs(clean_env, monkeypatch, capsys):
    calls = {"seed": [], "shots": [], "run": []}
    monkeypatch.setattr(movie, "_phase2_shots_seed", lambda args: calls["seed"].append(args) or 0)
    monkeypatch.setattr(movie, "_phase2_shots", lambda args, cmd: calls["shots"].append(list(cmd)) or 0)
    monkeypatch.setattr(movie.subprocess, "run",
                        lambda *a, **k: calls["run"].append(a) or types.SimpleNamespace(returncode=0))
    monkeypatch.setattr(movie, "_stream_and_tee", lambda cmd, log_path: calls["run"].append(cmd) or 0)
    args = _phase_args(clean_env["tmp"])
    assert movie.phase2_stills(args) == 0
    assert calls == {"seed": [args], "shots": [], "run": []}
    assert capsys.readouterr().out == "=== Phase 2: stills ===\n"
    plain = _phase_args(clean_env["tmp"], seed_image=None, seed_edit=None)
    assert movie.phase2_stills(plain) == 0
    assert len(calls["seed"]) == 1 and calls["run"] == [] and len(calls["shots"]) == 1
    assert "--seed-image" not in calls["shots"][0]


# --- SET5 (SE9-SE13, SE15, SE18, SEK4): every panel is a Qwen edit of the seed, in one batch ---------------

def test_set5_every_panel_is_a_qwen_edit_of_the_seed(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    args = _phase_args(tmp)
    assert movie.SHOTS_SEED_EDIT_PREFIX == PREFIX and movie.SHOTS_SEED_LORA_NOTE == LORA_NOTE
    assert (movie.SHOTS_SEED_EDIT_SKILL, movie.SHOTS_SEED_EDITS_SCHEMA) == (
        "ltx_movie_shots_seed_edit", "ltx-movie.seed-edits.v1")
    assert movie._phase2_shots_seed(args) == 0
    work = os.path.join(story_dir, "seed_edits")
    original = os.path.join(story_dir, "seed-original.png")
    (call,) = fake.calls["run_jobs"]
    assert call == {"model_id": "qwen21-q4", "loras": UNC, "size": (704, 448), "skill": "ltx_movie_shots_seed_edit",
                    "work_dir": work, "noun": "panel",
                    "jobs": [{"n": n, "seed": 3, "prompt": _prompt(n), "source": original,
                              "stage_path": os.path.join(work, "panel_%02d.pending.png" % n),
                              "output_path": os.path.join(work, "panel_%02d.png" % n)} for n in (1, 2, 3)]}
    assert fake.calls["wait_for_memory"] == [(20.0, "Qwen-Image-2.1 q4", "ltx-movie")]
    assert fake.calls["selection_problem"] == []
    with Image.open(original) as img:
        assert (img.format, img.size) == ("PNG", (100, 200))
    record = _record(story_dir)
    assert list(record) == ["schema", "updated", "panels"] and record["schema"] == "ltx-movie.seed-edits.v1"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", record["updated"])
    settings = qwen_edit.settings("qwen21-q4", UNC)
    assert len(record["panels"]) == 3
    for n, entry in enumerate(record["panels"], start=1):
        with Image.open(_still(story_dir, n)) as img:
            assert (img.format, img.size) == ("PNG", (1408, 896))
        assert list(entry) == ENTRY_KEYS
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", entry["created"])
        assert dict(entry, created=None) == {
            "n": n, "status": "ok", "created": None, "label": "Qwen-Image-2.1 q4",
            "source": os.path.abspath(args.seed_image), "source_sha256": _sha(args.seed_image),
            "original": "seed-original.png", "prompt": _prompt(n), "seed": 3, "width": 704, "height": 448,
            "still_width": 1408, "still_height": 896, "qwen_model": settings["qwen_model"],
            "loras": settings["loras"], "steps": 40, "scheduler": "linear",
            "output": "seed_edits/panel_%02d.png" % n, "still": "images/panel_%02d.png" % n,
            "still_sha256": _sha(_still(story_dir, n)), "seconds": 12.5, "error": None}
        assert os.path.isfile(os.path.join(work, "panel_%02d.png" % n))
    assert glob.glob(os.path.join(story_dir, "images", "*.tmp")) == []
    assert not os.path.exists(os.path.join(story_dir, "seed_edit.json"))
    assert not os.path.exists(os.path.join(story_dir, "images", "images.json"))
    assert not os.path.exists(os.path.join(story_dir, "redo"))
    assert capsys.readouterr().out.splitlines() == [
        "seed edits: %s; 704x448, fitted into 1408x896 stills; seed 3; panels 1,2,3 of 3, each prompted by its own "
        "Image: text" % qwen_edit.generator_text("qwen21-q4", UNC)] + [
        "panel %d -> %s (Qwen edit of the seed, 12.5s)" % (n, _still(story_dir, n)) for n in (1, 2, 3)] + [
        "seed edits: 3 panel stills written"]


# --- SET6 (SE17, SEK5): a blocked panel fails the phase, with no still and no fallback ----------------------

def test_set6_a_blocked_panel_fails_the_phase(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    fake.outcomes = {2: "blocked"}
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    captured = capsys.readouterr()
    assert captured.err == _blocked_text(story_dir, "2")
    assert "panel 2 BLOCKED: the content screen blocked the Qwen edit of the seed" in captured.out.splitlines()
    entries = _record(story_dir)["panels"]
    assert [e["status"] for e in entries] == ["ok", "blocked", "ok"]
    assert [entries[1][k] for k in ("output", "still", "still_sha256", "seconds", "error")] == [
        None, None, None, 12.5, None]
    assert [os.path.exists(_still(story_dir, n)) for n in (1, 2, 3)] == [True, False, True]


# --- SET7 (SE16, SE17, SEK6): a failed batch keeps its finished panels, and the rerun edits the rest -------

def test_set7_a_failed_batch_keeps_the_finished_panels(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    fake.outcomes, fake.failure = {2: "stop"}, "Qwen-Image-2.1 q4 child exited 1: boom"
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    assert capsys.readouterr().err == ("Error: the seed edits failed: Qwen-Image-2.1 q4 child exited 1: boom (kept: "
                                       "1; edited on the next run: 2,3)\n")
    assert [(e["n"], e["status"], e["error"], e["seconds"]) for e in _record(story_dir)["panels"]] == [
        (1, "ok", None, 12.5), (2, "failed", "Qwen-Image-2.1 q4 child exited 1: boom", None),
        (3, "failed", "Qwen-Image-2.1 q4 child exited 1: boom", None)]
    fake.reset()
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert _jobs(fake) == [[1, 2, 3], [2, 3]]
    assert ("seed edits: reusing the stills of panels 1 (recorded edits of the same seed image, prompt, seed and "
            "settings)") in capsys.readouterr().out.splitlines()
    assert [e["status"] for e in _record(story_dir)["panels"]] == ["ok"] * 3


# --- SET8 (SE16, SEK6): an interrupted batch leaves ok entries only for the stills it finished -------------

def test_set8_an_interrupted_batch_records_only_finished_stills(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    first = _record(story_dir)["panels"]
    old_03 = _sha(_still(story_dir, 3))
    changed = [IMAGES[0], IMAGES[1] + " Rain falls harder.", IMAGES[2] + " Rain falls harder."]
    _write_story(tmp, text=_story_md(changed))
    fake.interrupt_after = 2
    with pytest.raises(KeyboardInterrupt):
        movie._phase2_shots_seed(_phase_args(tmp))
    entries = _record(story_dir)["panels"]
    assert [(e["n"], e["status"]) for e in entries] == [(1, "ok"), (2, "ok")]
    assert entries[0] == first[0] and entries[1]["prompt"] == _prompt(2, changed)
    moved = glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_03.png"))
    assert len(moved) == 1 and _sha(moved[0]) == old_03
    assert not os.path.exists(_still(story_dir, 3))
    fake.reset()
    capsys.readouterr()
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert _jobs(fake) == [[1, 2, 3], [2, 3], [3]]


# --- SET9 (SE13, SEK4): a rerun edits exactly the panels whose key changed ----------------------------------

def test_set9_a_rerun_edits_exactly_the_changed_panels(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    capsys.readouterr()
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert len(fake.calls["run_jobs"]) == 1 and len(fake.calls["wait_for_memory"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "seed edits: reusing the stills of panels 1,2,3 (recorded edits of the same seed image, prompt, seed and "
        "settings)",
        "seed edits: every panel's still is a recorded edit of the same seed image, prompt, seed and settings; "
        "nothing to edit"]

    def edits_after(story_id, **overrides):
        """The panels a rerun of a fresh all-ok copy of the story edits after overrides."""
        _write_story(tmp, story_id)
        assert movie._phase2_shots_seed(_phase_args(tmp, story_id=story_id)) == 0
        before = len(fake.calls["run_jobs"])
        assert movie._phase2_shots_seed(_phase_args(tmp, story_id=story_id, **overrides)) == 0
        return [job["n"] for call in fake.calls["run_jobs"][before:] for job in call["jobs"]]

    other = _seed_jpeg(os.path.join(tmp, "seed-red.jpg"), color=(200, 0, 0))
    assert edits_after("s-seed", seed_image=other) == [1, 2, 3]
    assert edits_after("s-image-seed", image_seed=4) == [1, 2, 3]
    assert edits_after("s-q8", seed_edit={"qwen_model": "qwen21-q8", "loras": UNC}) == [1, 2, 3]
    assert edits_after("s-scale", seed_edit={"qwen_model": "qwen21-q4",
                                             "loras": [{"id": "uncensored", "scale": 0.5}]}) == [1, 2, 3]
    capsys.readouterr()
    old_02 = _sha(_still(story_dir, 2))
    _write_story(tmp, text=_story_md([IMAGES[0], IMAGES[1] + " Gulls circle overhead.", IMAGES[2]]))
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert _jobs(fake)[-1] == [2]
    (moved,) = glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_02.png"))
    assert re.fullmatch(r"\d{8}T\d{6}Z-%d" % os.getpid(), os.path.basename(os.path.dirname(os.path.dirname(moved))))
    assert _sha(moved) == old_02
    assert ("seed edits: moved %s -> %s (not a recorded edit of this seed image, prompt, seed and settings)"
            % (_still(story_dir, 2), moved)) in capsys.readouterr().out.splitlines()
    Image.new("RGB", (1408, 896), (9, 9, 9)).save(_still(story_dir, 3))
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert _jobs(fake)[-1] == [3]
    assert movie._phase2_shots_seed(_phase_args(tmp, redo_panels=[1])) == 0
    assert _jobs(fake)[-1] == [1]


# --- SET10 (SE17): the memory wait or the install check fails every panel, before any child --------------

def test_set10_an_unavailable_selection_fails_every_panel(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    text = "only 10.0 GiB available after waiting 0 s; Qwen-Image-2.1 q4 needs 20 GiB; free memory and retry"
    fake.wait_error = qwen_edit.Unavailable(text)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    assert capsys.readouterr().err == ("Error: the seed edits failed: %s (kept: none; edited on the next run: "
                                       "1,2,3)\n" % text)
    assert [(e["status"], e["error"], e["seconds"], e["output"]) for e in _record(story_dir)["panels"]] == [
        ("failed", text, None, None)] * 3
    assert fake.calls["run_jobs"] == []


# --- SET11 (SE14): one note when a Z-Image stills LoRA would have applied -----------------------------------

def test_set11_the_stills_lora_note(clean_env, capsys):
    tmp = clean_env["tmp"]
    _write_story(tmp)
    member = types.SimpleNamespace(stills_lora="/x.safetensors")
    assert movie._phase2_shots_seed(_phase_args(tmp, cast_members=[member])) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == LORA_NOTE and out.count(LORA_NOTE) == 1
    _write_story(tmp, "s2")
    assert movie._phase2_shots_seed(_phase_args(tmp, story_id="s2")) == 0
    assert LORA_NOTE not in capsys.readouterr().out


# --- SET12 (SE13): a panel without Image: text, or a story without panels, stops before any write ---------

def test_set12_a_panel_without_an_image_line(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp, text=_story_md([IMAGES[0], None, IMAGES[2]]))
    story_md = os.path.join(story_dir, "story.md")
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    assert capsys.readouterr().err == ("Error: panel 2 of %s has no Image: description to edit the seed with\n"
                                       % story_md)
    assert not os.path.exists(os.path.join(story_dir, "seed-original.png"))
    assert not os.path.exists(os.path.join(story_dir, "seed_edits.json"))
    assert fake.calls["run_jobs"] == [] and fake.calls["wait_for_memory"] == []
    _write_story(tmp, text="# Empty\n\nNo panels.\n")
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    assert capsys.readouterr().err == "Error: %s has no panels to edit the seed into\n" % story_md
    assert not os.path.exists(os.path.join(story_dir, "seed_edits.json"))


# --- SET13 (SE19, SE20): the shots seed dry run ------------------------------------------------------------

def _dry(capsys, *extra):
    argv = ["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora"] + list(extra)
    rc = movie.main(argv)
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    return captured.out


def _seed1920(tmp):
    """A 1920x1080 PNG seed (QET31's): the dry run derives the video geometry 576x320 from it."""
    path = os.path.join(tmp, "seed1920.png")
    if not os.path.isfile(path):
        Image.new("RGB", (1920, 1080), (40, 50, 60)).save(path)
    return path


SHOTS_DRY = ("Would edit the seed into every panel's still with %s at 576x320, seed 0, in one Qwen child: each panel "
             "is prompted by the shots seed-edit instruction and its own Image: text (and the Style: text) from "
             "story.md, screened with content safety (skill ltx_movie_shots_seed_edit), fitted (never cropped) into "
             "%s at 1152x640 and recorded in %s. Z-Image and stills LoRAs are not used. A blocked or failed panel "
             "stops the run after the batch; a rerun reuses every recorded edit.")


def test_set13_the_shots_seed_dry_run(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    seed = _seed1920(tmp)
    story_dir = os.path.join(tmp, "stories", "s1")
    shots = ("--shots", "--seed-image", seed, "--seed-edit-model", "qwen21-q4")
    out = _dry(capsys, *shots)
    lines = out.splitlines()
    zero = [line for line in lines if line.startswith("Would validate ")]
    assert len(zero) == 1 and zero[0].endswith(
        "(long edge 1024px) to %s. Phase 2 edits the ORIGINAL into every panel's still with the Qwen edit model; "
        "nothing is cropped." % os.path.join(story_dir, "seed_downscaled.png"))
    assert "--- Phase 1c: seed edit ---" not in lines and "ltx-story-images" not in out
    i = lines.index("--- Phase 2: stills ---")
    assert lines[i:i + 5] == [
        "--- Phase 2: stills ---",
        SHOTS_DRY % (qwen_edit.generator_text("qwen21-q4", []), os.path.join(story_dir, "images", "panel_NN.png"),
                     os.path.join(story_dir, "seed_edits.json")),
        "Panels: decided at Phase 2, from story.md after Phase 1", "", "--- Phase 3: manifest + dry-run ---"]
    assert fake.calls == {"selection_problem": [], "wait_for_memory": [], "run_jobs": []}
    _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp, seed_image=seed, video_width=576, video_height=320,
                                                image_seed=0, seed_edit={"qwen_model": "qwen21-q4", "loras": []})) == 0
    _write_story(tmp, text=_story_md([IMAGES[0], IMAGES[1] + " Gulls circle overhead.", IMAGES[2]]))
    capsys.readouterr()
    assert "Panels to edit: 2; reused: 1,3" in _dry(capsys, *shots).splitlines()
    assert len(fake.calls["run_jobs"]) == 1 and fake.calls["selection_problem"] == []
    assert not os.path.exists(os.path.join(story_dir, "redo"))


# --- SET14 (SEK3): the chained and the plain shots dry runs are unchanged ------------------------------------

def test_set14_chained_and_plain_shots_dry_runs_are_unchanged(clean_env, capsys):
    seed = _seed1920(clean_env["tmp"])
    fits = "Phase 2 fits the ORIGINAL into panel_01.png at twice the video size; nothing is cropped."
    plain = _dry(capsys, "--seed-image", seed)
    assert fits in plain and "--- Phase 1c: seed edit ---" not in plain.splitlines()
    edited = _dry(capsys, "--seed-image", seed, "--seed-edit-model", "qwen21-q4")
    assert fits in edited and "--- Phase 1c: seed edit ---" in edited.splitlines()
    shots = _dry(capsys, "--shots")
    assert ("Stills groups: computed from story.md after Phase 1 -- one run per distinct set of cast stills LoRAs, "
            "each with --only <PANELS> (that group's panels):") in shots.splitlines()
    assert "Would edit the seed into every panel's still" not in shots


# --- SET15 (SE15, SEK4, SEK5): the real runner, one mflux child, every output screened ---------------------

def test_set15_the_real_runner_screens_every_panel(env):
    py, _snapshot, _lora = _mflux_ready(env)
    st.stub_config(py, {"red": [2]})
    tmp, mp = env["tmp"], env["mp"]
    mp.setattr(movie, "_qwen_edit", lambda: qwen_edit)
    mp.setattr(movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    (call,) = st.stub_calls(py)
    original = os.path.join(story_dir, "seed-original.png")
    assert [(j["n"], j["prompt"], j["source"]) for j in call["spec"]["jobs"]] == [
        (n, _prompt(n), original) for n in (1, 2, 3)]
    assert env["calls"]["safety"] == [{"skill": "ltx_movie_shots_seed_edit", "prompt": _prompt(n), "size": (704, 448)}
                                      for n in (1, 2, 3)]
    for n in (1, 3):
        with Image.open(_still(story_dir, n)) as img:
            assert img.size == (1408, 896)
    assert not os.path.exists(_still(story_dir, 2))
    assert [e["status"] for e in _record(story_dir)["panels"]] == ["ok", "blocked", "ok"]


# --- Review Focus 1: the story the default engine writes in shots mode (no Style:, Dialogue: lines) -------

def test_sse_review_focus_1_the_robust_engine_shots_story(clean_env):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp, text=_story_md(style=None, dialogue=True))
    assert movie._shots_seed_prompts(os.path.join(story_dir, "story.md")) == [
        (n, PREFIX + IMAGES[n - 1]) for n in (1, 2, 3)]
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert [job["prompt"] for job in fake.calls["run_jobs"][0]["jobs"]] == [PREFIX + image for image in IMAGES]


# --- Review Focus 2: --redo of a shots seed story re-edits only its panels ----------------------------------

def test_sse_review_focus_2_a_redo_re_edits_only_its_panels(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    first = _record(story_dir)["panels"]
    old_02 = _sha(_still(story_dir, 2))
    args = _phase_args(tmp, redo_panels=[2])
    assert movie.phase_redo_shots(args) == 0
    capsys.readouterr()
    assert movie.phase2_stills(args) == 0
    out = capsys.readouterr().out.splitlines()
    assert _jobs(fake) == [[1, 2, 3], [2]]
    assert out[:2] == ["=== Phase 2: stills ===",
                       "seed edits: reusing the stills of panels 1,3 (recorded edits of the same seed image, prompt, "
                       "seed and settings)"]
    assert [line for line in out if line.startswith("seed edits: moved ")] == []
    (moved,) = glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_02.png"))
    assert _sha(moved) == old_02
    entries = _record(story_dir)["panels"]
    assert (entries[0], entries[2]) == (first[0], first[2])
    assert entries[1]["status"] == "ok" and entries[1]["still_sha256"] == _sha(_still(story_dir, 2))


# --- Review Focus 3: the legacy diffusers model (qwen2511-bf16) edits every panel in its own child ---------

PANEL_QWENEDIT_STUB = st.QWENEDIT_STUB.replace("int(name[5:7])", "int(name[6:8])")   # panel_NN.pending.png


def test_sse_review_focus_3_the_legacy_diffusers_model(env):
    assert PANEL_QWENEDIT_STUB != st.QWENEDIT_STUB
    tmp, mp = env["tmp"], env["mp"]
    _bf16_cache(env)
    stub = st.qwenedit_stub(env, {"blocked": [2]})
    with open(stub, "w", encoding="utf-8") as f:
        f.write(PANEL_QWENEDIT_STUB)
    mp.setattr(qwen_edit, "avail_gib", lambda: 80.0)
    mp.setattr(movie, "_qwen_edit", lambda: qwen_edit)
    mp.setattr(movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp, seed_edit={"qwen_model": "qwen2511-bf16", "loras": []})) == 1
    (call,) = st.stub_calls(stub)
    work = os.path.join(story_dir, "seed_edits")
    spec = call["spec"]
    assert (spec["image"], spec["skill"]) == (os.path.join(story_dir, "seed-original.png"), "ltx_movie_shots_seed_edit")
    assert spec["jobs"] == [{"prompt": _prompt(n), "output_path": os.path.join(work, "panel_%02d.pending.png" % n),
                             "seed": 3, "width": 704, "height": 448} for n in (1, 2, 3)]
    assert [e["status"] for e in _record(story_dir)["panels"]] == ["ok", "blocked", "ok"]
    assert [os.path.isfile(_still(story_dir, n)) for n in (1, 2, 3)] == [True, False, True]
    assert env["calls"]["safety"] == []


# --- Review Focus 4: a block and a failure in the same batch ------------------------------------------------

def test_sse_review_focus_4_a_block_and_a_failure_in_one_batch(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = _write_story(tmp)
    fake.outcomes, fake.failure = {2: "blocked", 3: "stop"}, "Qwen-Image-2.1 q4 child timed out after 3600 s"
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 1
    assert capsys.readouterr().err == (
        "Error: the seed edits failed: Qwen-Image-2.1 q4 child timed out after 3600 s (kept: 1; edited on the next "
        "run: 2,3)\n" + _blocked_text(story_dir, "2"))
    assert [(e["status"], e["error"]) for e in _record(story_dir)["panels"]] == [
        ("ok", None), ("blocked", None), ("failed", "Qwen-Image-2.1 q4 child timed out after 3600 s")]
    fake.reset()
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert _jobs(fake) == [[1, 2, 3], [2, 3]] and len(fake.calls["wait_for_memory"]) == 2


# --- ICT17-ICT19 (image critic spec 2.9, 6.2): --critic in shots mode with a seed image ------------------------

CRITIC_NEEDS = ("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with "
                "--qwen-stills-model ID: the image critic judges Qwen stills only\n")


def test_ict17_resolve_critic(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    seed = st.png(os.path.join(tmp, "seed.png"), (64, 64))
    edit = {"qwen_model": "qwen21-q4", "loras": []}

    def args_of(*extra, shots=True, seed_image=True, seed_edit=edit, seed_context=None):
        argv = (["--shots"] if shots else []) + (["--seed-image", seed] if seed_image else []) + list(extra)
        args = _parse(*argv)
        args.seed_edit, args.seed_context = seed_edit, seed_context
        return args

    cases = [(args_of("--critic-rounds", "1"), "Error: --critic-rounds needs --critic\n"),
             (args_of("--critic", "--critic-rounds", "5"), "Error: --critic-rounds must be an integer from 0 to 4\n"),
             (args_of("--critic", "--critic-rounds", "-1"), "Error: --critic-rounds must be an integer from 0 to 4\n"),
             (args_of("--critic", seed_context={"mode": "still", "order": "seed-first"}),
              "Error: --critic cannot be combined with --seed-context: a redone still would change every later "
              "panel's context picture\n"),
             (args_of("--critic", shots=False), CRITIC_NEEDS),
             (args_of("--critic", seed_image=False), CRITIC_NEEDS),
             (args_of("--critic", seed_edit=None), CRITIC_NEEDS)]
    for args, text in cases:
        assert movie._resolve_critic(args) == 2, text
        assert capsys.readouterr().err == text
    assert movie._resolve_critic(args_of()) == 0
    args = args_of("--critic")
    assert movie._resolve_critic(args) == 0 and args.critic_rounds is None
    args = args_of("--critic", "--critic-rounds", "3")
    assert movie._resolve_critic(args) == 0 and args.critic_rounds == 3
    assert movie._resolve_critic(args_of("--critic", "--critic-rounds", "0")) == 0
    assert capsys.readouterr().err == ""
    monkeypatch.setattr(movie, "WS", tmp)
    assert movie._resolve_critic(args_of("--critic")) == 2
    assert capsys.readouterr().err == (
        "Error: --critic needs %s, which this workspace does not have\n" % os.path.join(tmp, "image_critic.py"))
    text = movie.build_parser().format_help()
    assert "--critic" in text and "--critic-rounds" in text


class _ColourQwenEdit(_FakeShotsQwenEdit):
    """ICT18: run_jobs writes a 64x64 PNG of colour (seed % 256, 0, 40 * n) for every job, reports it ok and calls
    on_result only when it is given (the critic's redo batches pass none)."""

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.calls["run_jobs"].append({"model_id": model_id, "loras": loras, "jobs": [dict(j) for j in jobs],
                                       "size": (width, height), "skill": skill, "work_dir": work_dir, "noun": noun})
        results = []
        for job in jobs:
            Image.new("RGB", (64, 64), (job["seed"] % 256, 0, 40 * job["n"])).save(job["output_path"])
            result = {"n": job["n"], "output_path": job["output_path"], "status": "ok", "seconds": 12.5}
            if on_result is not None:
                on_result(dict(result))
            results.append(result)
        return results, None


def _critic_fakes(monkeypatch, fake):
    """movie._qwen_edit is fake and movie._image_critic the real image_critic, whose _cd is a fresh
    test_image_critic.FakeCD; returns (cd, the argv of every detached Popen)."""
    cd, popens = ict.FakeCD([]), []
    monkeypatch.setattr(movie, "_qwen_edit", lambda: fake)
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    monkeypatch.setattr(image_critic, "subprocess", types.SimpleNamespace(
        Popen=lambda argv, **kw: popens.append(argv), DEVNULL=-3))
    monkeypatch.setattr(movie, "_image_critic", lambda: image_critic)
    return cd, popens


def test_ict18_shots_with_the_critic_end_to_end(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    fake = _ColourQwenEdit()
    cd, _popens = _critic_fakes(monkeypatch, fake)
    story_dir = _write_story(tmp)
    work = os.path.join(story_dir, "seed_edits")
    redo_seed = image_critic.critic_seed(3, 1, 2)
    cd.replies.update({os.path.join(work, "panel_01.png"): [ict.verdict(8)],
                       os.path.join(work, "panel_02.png"): [ict.verdict(3, ["fused left hand"])],
                       os.path.join(work, "panel_03.png"): [ict.verdict(8)],
                       os.path.join(work, "critic", "panel_02.r1.png"): [ict.verdict(9)]})
    assert movie._phase2_shots_seed(_phase_args(tmp, critic=True, critic_rounds=None)) == 0
    assert _jobs(fake) == [[1, 2, 3], [2]]
    assert fake.calls["run_jobs"][1]["jobs"][0]["seed"] == redo_seed
    assert [call[2] for call in fake.calls["wait_for_memory"]] == ["ltx-movie", "ltx-movie"]
    with Image.open(_still(story_dir, 2)) as img:
        assert img.size == (1408, 896) and img.getpixel((704, 448)) == (redo_seed % 256, 0, 80)
    with Image.open(_still(story_dir, 1)) as img:
        assert img.getpixel((704, 448)) == (3, 0, 40)
    entries = _record(story_dir)["panels"]
    two = entries[1]
    assert list(two) == ENTRY_KEYS + ["critic"]
    assert (two["seed"], two["critic"]["seed_used"], two["critic"]["status"]) == (3, redo_seed, "passed")
    assert two["still_sha256"] == _sha(_still(story_dir, 2))
    assert [e["critic"]["status"] for e in entries] == ["passed"] * 3
    assert [e["critic"]["seed_used"] for e in (entries[0], entries[2])] == [3, 3]
    out = capsys.readouterr().out.splitlines()
    assert "panel 2 -> %s (critic: a better attempt of the Qwen edit of the seed)" % _still(story_dir, 2) in out
    assert "critic 2/3: redo (score 3: fused left hand)" in out and "critic 2/3: ok (score 9, attempt 2)" in out
    assert out[-1] == "seed edits: 3 panel stills written"
    assert movie._phase2_shots_seed(_phase_args(tmp, critic=True, critic_rounds=None)) == 0
    assert len(fake.calls["run_jobs"]) == 2
    assert capsys.readouterr().out.splitlines() == [
        "seed edits: reusing the stills of panels 1,2,3 (recorded edits of the same seed image, prompt, seed and "
        "settings)",
        "seed edits: every panel's still is a recorded edit of the same seed image, prompt, seed and settings; "
        "nothing to edit"]


class _InterruptedRedoQwenEdit(_ColourQwenEdit):
    """Review Focus 4: the critic's redo batch (the call without on_result) writes its stage file, then raises
    KeyboardInterrupt, as a movie-ui Cancel during a redo does."""

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        if on_result is None:
            with open(jobs[0]["stage_path"], "wb") as f:
                f.write(b"partial")
            raise KeyboardInterrupt()
        return _ColourQwenEdit.run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path,
                                        on_result, noun)


def test_ic_review_focus_4_an_interrupted_shots_redo_keeps_a_consistent_record(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    cd, popens = _critic_fakes(monkeypatch, _InterruptedRedoQwenEdit())
    story_dir = _write_story(tmp)
    work = os.path.join(story_dir, "seed_edits")
    cd.replies.update({os.path.join(work, "panel_01.png"): [ict.verdict(8)],
                       os.path.join(work, "panel_02.png"): [ict.verdict(3, ["fused left hand"])],
                       os.path.join(work, "panel_03.png"): [ict.verdict(8)]})
    with pytest.raises(KeyboardInterrupt):
        movie._phase2_shots_seed(_phase_args(tmp, critic=True, critic_rounds=None))
    two = _record(story_dir)["panels"][1]
    assert (two["status"], two["critic"]["status"], two["critic"]["score"]) == ("ok", "flagged", 3)
    assert two["still_sha256"] == _sha(_still(story_dir, 2))
    with Image.open(_still(story_dir, 2)) as img:
        assert img.getpixel((704, 448)) == (3, 0, 80)
    assert glob.glob(os.path.join(work, "critic", "*.pending.png")) == []
    assert popens == []
    capsys.readouterr()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: clean_env["fake"])
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert clean_env["fake"].calls["run_jobs"] == []


def test_ic_review_focus_5_a_single_panel_redo_batch(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    fake = _ColourQwenEdit()
    cd, _popens = _critic_fakes(monkeypatch, fake)
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    work = os.path.join(story_dir, "seed_edits")
    cd.replies.update({os.path.join(work, "panel_03.png"): [ict.verdict(2, ["extra arm"])],
                       os.path.join(work, "critic", "panel_03.r1.png"): [ict.verdict(9)]})
    capsys.readouterr()
    assert movie._phase2_shots_seed(_phase_args(tmp, redo_panels=[3], critic=True, critic_rounds=None)) == 0
    assert _jobs(fake) == [[1, 2, 3], [3], [3]]
    (first,), (redo,) = fake.calls["run_jobs"][1]["jobs"], fake.calls["run_jobs"][2]["jobs"]
    assert redo["seed"] == image_critic.critic_seed(3, 1, 3)
    assert (os.path.basename(first["stage_path"]), os.path.basename(redo["stage_path"])) == (
        "panel_03.pending.png", "panel_03.r1.pending.png")
    assert sorted(cd.calls) == [os.path.join(work, "critic", "panel_03.r1.png"), os.path.join(work, "panel_03.png")]
    entries = _record(story_dir)["panels"]
    assert ["critic" in entry for entry in entries] == [False, False, True]
    assert (entries[2]["critic"]["status"], entries[2]["critic"]["seed_used"]) == (
        "passed", image_critic.critic_seed(3, 1, 3))
    out = capsys.readouterr().out.splitlines()
    assert "critic 3/3: redo (score 2: extra arm)" in out and "critic 3/3: ok (score 9, attempt 2)" in out
    assert "critic: redo round 1 of 2: panel 3 with new seeds" in out


def test_ict19_without_critic_the_phase_is_unchanged(clean_env, monkeypatch, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]

    def refuse():
        raise AssertionError("_image_critic must not be called without --critic")

    monkeypatch.setattr(movie, "_image_critic", refuse)
    story_dir = _write_story(tmp)
    assert movie._phase2_shots_seed(_phase_args(tmp)) == 0
    assert len(fake.calls["run_jobs"]) == 1
    assert all("critic" not in entry for entry in _record(story_dir)["panels"])
    assert not [line for line in capsys.readouterr().out.splitlines() if line.startswith("critic")]
    assert not os.path.exists(os.path.join(story_dir, "seed_edits", "critic"))
    _write_story(tmp, "s2")
    assert movie._phase2_shots_seed(_phase_args(tmp, story_id="s2", critic=False, critic_rounds=None)) == 0
    assert len(fake.calls["run_jobs"]) == 2


def test_ic_final_main_calls_resolve_critic(clean_env, capsys):
    rc = movie.main(["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora", "--critic"])
    captured = capsys.readouterr()
    assert rc == 2 and captured.out == ""
    assert captured.err == CRITIC_NEEDS
