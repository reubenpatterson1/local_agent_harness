"""Tests for the Qwen stills of shots mode without a seed image
(docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QST1-QST14): --qwen-stills-model renders every
panel's still with Qwen-Image-2.1, text to image.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py

No test loads a model, renders or contacts a server. Stdlib, PIL and pytest.
"""

import argparse
import glob
import json
import os
import types

import pytest
from PIL import Image

import image_critic
import qwen_edit
import movie_ui_seedgen as seedgen
import test_image_critic as ict
import test_ltx_movie_shots_seed as sse
from test_ltx_movie_shots_seed import clean_env  # noqa: F401

movie = sse.movie
UNC = sse.UNC
ENTRY_KEYS = ["n", "status", "created", "label", "prompt", "seed", "width", "height", "qwen_model", "loras", "steps",
              "scheduler", "output", "still", "still_sha256", "seconds", "error"]
LORA_NOTE = ("note: Z-Image stills LoRAs (character, location and catalog stills LoRAs) do not apply to Qwen stills; "
             "every panel's still is made from its Image: text without them")
MOVE_WHY = "(a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)"
LORA_NEEDS = "Error: --qwen-stills-lora needs --qwen-stills-model\n"
NEEDS_SHOTS = ("Error: --qwen-stills-model needs --shots: it renders the shots stills (chained mode keeps Z-Image for "
               "panel 1)\n")
NO_SEED = ("Error: --qwen-stills-model cannot be combined with --seed-image: with a seed image --seed-edit-model "
           "chooses the stills engine (a Qwen edit of the seed, or as-is for Z-Image)\n")
NO_CAST_REFS = ("Error: --qwen-stills-model cannot be combined with --cast-refs-model: both choose the Qwen picture "
                "of the same shots stills\n")
NO_STILLS_LORA = ("Error: --stills-lora cannot be combined with --qwen-stills-model: Z-Image stills LoRAs do not "
                  "apply to Qwen stills\n")
MUST_BE = "Error: --qwen-stills-model must be one of qwen21-q4, qwen21-q8, qwen21-bf16\n"
REFUSED = ("Error: --qwen-stills-model %s is refused: Qwen-Image-Edit-2511 only edits a picture it is given and cannot "
           "make a still from text alone; choose qwen21-q4, qwen21-q8 or qwen21-bf16\n")
CRITIC_NEEDS = "Error: --critic needs --shots: the image critic judges the shots stills\n"
DRY = ("Would render every panel's still with %s at 1408x896, seed 0, in one Qwen child: text to image with no "
       "reference picture, each panel from its own Image: text (and the Style: text) in story.md, screened with "
       "content safety (skill ltx_movie_qwen_stills), written to %s and recorded in %s. Z-Image and its stills LoRAs "
       "are not used. A blocked or failed panel stops the run after the batch; a rerun reuses every recorded still.")
HELP = {
    "--qwen-stills-model": (
        "with --shots and without --seed-image: render every panel's still with this Qwen-Image-2.1 registry model "
        "(qwen21-q4, qwen21-q8, qwen21-bf16) instead of Z-Image, text to image with no reference picture, each from "
        "its own Image: text and the Style: text, in one Qwen child at twice the video size; screened with content "
        "safety and recorded in qwen_stills.json, and reused on a rerun when nothing changed. Z-Image stills LoRAs "
        "(characters, locations, the catalog) do not apply and --stills-lora is refused. Qwen-Image-2.1 is under the "
        "non-commercial Qwen Research License. See docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md."),
    "--qwen-stills-lora": ("with --qwen-stills-model ID: a registry LoRA of the Qwen-Image-2.1 family, 0 < SCALE <= 2 "
                           "(repeatable); none listed means no LoRA"),
    "--critic": ("with --shots: the local VLM (bin/story-server mlx-vision) judges every panel's still for broken "
                 "bodies and redoes the failures with new seeds, between the stills batches: the Qwen edits of the "
                 "seed (--seed-image with a Qwen --seed-edit-model ID), the Qwen-Image-2.1 stills "
                 "(--qwen-stills-model ID) or the Z-Image stills (otherwise; panel 1 of --seed-edit-model as-is is "
                 "the seed and is not judged, nor are the --cast-refs-model panels); the best attempt is kept and "
                 "flagged when none passes. See docs/superpowers/specs/2026-11-27-image-critic-design.md and "
                 "2026-12-06-zimage-critic-and-allow-contact-design.md.")}
DOC_PARAGRAPH = (
    "Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md): in shots mode without --seed-image, "
    "--qwen-stills-model ID (a Qwen-Image-2.1 model) renders every panel's still instead of Z-Image, text to image "
    "with no reference picture, from its own Image: and Style: text, in one Qwen child at twice the video size; "
    "screened, recorded in qwen_stills.json and reused on a rerun when nothing changed. Z-Image stills LoRAs do not "
    "apply, and a Z-Image run moves recorded Qwen stills aside before it renders. --critic works on these stills too. "
    "Qwen-Image-2.1 is under the non-commercial Qwen Research License.")


def _qs_args(tmp, **overrides):
    """Spec 6.1's phase args: a shots run of story s1 without a seed at 704x448, image seed 3, qwen21-q4 +
    uncensored @ 1 as the Qwen stills."""
    values = dict(story_id="s1", seed_image=None, video_width=704, video_height=448, image_seed=3,
                  qwen_stills={"qwen_model": "qwen21-q4", "loras": UNC}, seed_edit=None, seed_edit_model=None,
                  shots=True, redo_panels=[], cast_members=[], location_pins=[], story_engine="robust",
                  no_auto_lora=True, panels=3, force_story=False, global_stills_loras=[], stills_lora_path=None,
                  cast_refs=None)
    values.update(overrides)
    return argparse.Namespace(**values)


def _record(story_dir):
    with open(os.path.join(story_dir, "qwen_stills.json"), encoding="utf-8") as f:
        return json.load(f)


def PROMPT(n, images=sse.IMAGES):
    return images[n - 1] + " " + sse.STYLE


def _work(story_dir, name):
    return os.path.join(story_dir, "qwen_stills", name)


def _main(capsys, *argv):
    rc = movie.main(["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora"] + list(argv))
    return rc, capsys.readouterr()


def _raise(*a, **kw):
    raise AssertionError("must not be called")


# --- QST1 (2.4.1): the option rules ----------------------------------------------------------------------------

def test_qst1_option_rules(clean_env, capsys, monkeypatch):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    seed = os.path.join(tmp, "seed.png")
    Image.new("RGB", (64, 64), (10, 20, 30)).save(seed)
    model = ("--qwen-stills-model", "qwen21-q4")
    cases = [(("--shots", "--qwen-stills-lora", "uncensored=1"), LORA_NEEDS),
             (model, NEEDS_SHOTS),
             (("--shots", "--seed-image", seed) + model, NO_SEED),
             (("--shots", "--cast-refs-model", "qwen21-q4") + model, NO_CAST_REFS),
             (("--shots", "--stills-lora", "/x.safetensors") + model, NO_STILLS_LORA),
             (("--shots", "--qwen-stills-model", "nope"), MUST_BE),
             (("--shots", "--qwen-stills-model", "qwen2511-q4"), REFUSED % "qwen2511-q4"),
             (("--shots", "--qwen-stills-model", "qwen2511-bf16"), REFUSED % "qwen2511-bf16"),
             (("--shots", "--qwen-stills-lora", "uncensored=x") + model,
              "Error: --qwen-stills-lora uncensored scale must be a number above 0 and at most 2\n")]
    for extra, text in cases:
        args = sse._parse(*extra)
        assert movie._resolve_qwen_stills(args) == 2, extra
        assert capsys.readouterr().err == text, extra
        assert args.qwen_stills is None, extra
    assert fake.calls["selection_problem"] == []
    args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora", "uncensored=1")
    assert movie._resolve_qwen_stills(args) == 0
    assert args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": [{"id": "uncensored", "scale": 1.0}]}
    assert fake.calls["selection_problem"] == [("qwen21-q4", [{"id": "uncensored", "scale": 1.0}])]
    for flag in ("--dry-run", "--story-only"):
        args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4", flag)
        assert movie._resolve_qwen_stills(args) == 0 and args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": []}
    assert len(fake.calls["selection_problem"]) == 1
    assert capsys.readouterr().err == ""
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    args = sse._parse("--shots")
    assert movie._resolve_qwen_stills(args) == 0 and args.qwen_stills is None
    empty = os.path.join(tmp, "empty-ws")
    os.makedirs(empty)
    monkeypatch.setattr(movie, "WS", empty)
    assert movie._resolve_qwen_stills(sse._parse("--shots", "--qwen-stills-model", "qwen21-q4")) == 2
    assert capsys.readouterr().err == ("Error: --qwen-stills-model needs %s, which this workspace does not have\n"
                                       % os.path.join(empty, "qwen_edit.py"))


# --- QST2 (2.5.5): the dispatch ----------------------------------------------------------------------------------

def test_qst2_the_dispatch(clean_env, monkeypatch, capsys):
    tmp, calls = clean_env["tmp"], []
    for name in ("_phase2_qwen_stills", "_phase2_shots_seed", "_phase2_seed_context"):
        monkeypatch.setattr(movie, name, lambda args, name=name: calls.append(name) or 0)
    monkeypatch.setattr(movie, "_phase2_shots", lambda args, cmd, exclude=(): calls.append("_phase2_shots") or 0)
    monkeypatch.setattr(movie, "_stream_and_tee", _raise)
    assert movie.phase2_stills(_qs_args(tmp)) == 0
    assert calls == ["_phase2_qwen_stills"]
    assert capsys.readouterr().out == "=== Phase 2: stills ===\n"
    assert movie.phase2_stills(_qs_args(tmp, qwen_stills=None)) == 0
    assert calls == ["_phase2_qwen_stills", "_phase2_shots"]
    seq = dict(no_stills=False, story_only=False, story_server_stop_after_story=True, seed_context=None)
    names = sse._names(_qs_args(tmp, **seq))
    assert names == sse._names(_qs_args(tmp, qwen_stills=None, **seq)) == (
        "phase1_story", "phase_release_story_server", "phase2_stills", "phase3_manifest", "phase4_render")


# --- QST3 (QSK2): N panels, zero sources, the size and the prompts ----------------------------------------------

def test_qst3_every_panel_is_a_text_to_image_qwen_still(clean_env, monkeypatch, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    order = []
    real_wait, real_run = fake.wait_for_memory, fake.run_jobs
    monkeypatch.setattr(fake, "wait_for_memory", lambda *a, **k: order.append("wait") or real_wait(*a, **k))
    monkeypatch.setattr(fake, "run_jobs", lambda *a, **k: order.append("run") or real_run(*a, **k))
    assert (movie.QWEN_STILLS_SKILL, movie.QWEN_STILLS_SCHEMA) == ("ltx_movie_qwen_stills", "ltx-movie.qwen-stills.v1")
    assert movie.QWEN_STILLS_LORA_NOTE == LORA_NOTE and movie.QWEN_STILLS_MOVE_WHY == MOVE_WHY
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    work = os.path.join(story_dir, "qwen_stills")
    (call,) = fake.calls["run_jobs"]
    assert call == {"model_id": "qwen21-q4", "loras": UNC, "size": (1408, 896), "skill": "ltx_movie_qwen_stills",
                    "work_dir": work, "noun": "panel",
                    "jobs": [{"n": n, "seed": 3, "prompt": PROMPT(n), "source": None, "sources": [],
                              "stage_path": os.path.join(work, "panel_%02d.pending.png" % n),
                              "output_path": os.path.join(work, "panel_%02d.png" % n)} for n in (1, 2, 3)]}
    assert order == ["wait", "run"]
    assert fake.calls["wait_for_memory"] == [(20.0, "Qwen-Image-2.1 q4", "ltx-movie")]
    assert fake.calls["selection_problem"] == []
    record = _record(story_dir)
    assert list(record) == ["schema", "updated", "panels"] and record["schema"] == "ltx-movie.qwen-stills.v1"
    settings = qwen_edit.settings("qwen21-q4", UNC)
    assert len(record["panels"]) == 3
    for n, entry in enumerate(record["panels"], start=1):
        with Image.open(sse._still(story_dir, n)) as img:
            assert (img.format, img.size, img.mode) == ("PNG", (1408, 896), "RGB")
        assert list(entry) == ENTRY_KEYS
        assert dict(entry, created=None) == {
            "n": n, "status": "ok", "created": None, "label": "Qwen-Image-2.1 q4", "prompt": PROMPT(n), "seed": 3,
            "width": 1408, "height": 896, "qwen_model": settings["qwen_model"], "loras": settings["loras"],
            "steps": 40, "scheduler": "linear", "output": "qwen_stills/panel_%02d.png" % n,
            "still": "images/panel_%02d.png" % n, "still_sha256": sse._sha(sse._still(story_dir, n)),
            "seconds": 12.5, "error": None}
    assert glob.glob(os.path.join(story_dir, "images", "*.tmp")) == []
    for name in ("seed_edits.json", "seed-original.png", "cast_ref_edits.json", "redo"):
        assert not os.path.exists(os.path.join(story_dir, name)), name
    assert not os.path.exists(os.path.join(story_dir, "images", "images.json"))
    assert capsys.readouterr().out.splitlines() == [
        "qwen stills: Qwen-Image-2.1 q4 (mflux-community/qwen-image-2-1-mflux-q4) + LoRAs uncensored@1, 40 steps; "
        "1408x896, text to image with no reference picture; seed 3; panels 1,2,3 of 3, each from its own Image: "
        "text"] + ["panel %d -> %s (Qwen-Image-2.1 still, 12.5s)" % (n, sse._still(story_dir, n)) for n in (1, 2, 3)] + [
        "qwen stills: 3 panel stills written"]


# --- QST4 (QSK3): reuse ------------------------------------------------------------------------------------------

def test_qst4_a_rerun_renders_exactly_the_changed_panels(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    sse._write_story(tmp)
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    capsys.readouterr()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert len(fake.calls["run_jobs"]) == 1 and len(fake.calls["wait_for_memory"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "qwen stills: reusing the stills of panels 1,2,3 (recorded Qwen stills of the same prompt, seed, size and "
        "settings)",
        "qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; "
        "nothing to render"]

    def renders_after(story_id, text=None, **overrides):
        """The panels a rerun of a fresh all-ok copy of the story renders after overrides (and story text)."""
        sse._write_story(tmp, story_id)
        assert movie._phase2_qwen_stills(_qs_args(tmp, story_id=story_id)) == 0
        if text is not None:
            sse._write_story(tmp, story_id, text=text)
        before = len(fake.calls["run_jobs"])
        assert movie._phase2_qwen_stills(_qs_args(tmp, story_id=story_id, **overrides)) == 0
        return [job["n"] for call in fake.calls["run_jobs"][before:] for job in call["jobs"]]

    assert renders_after("s-seed", image_seed=4) == [1, 2, 3]
    capsys.readouterr()
    changed = sse._story_md([sse.IMAGES[0], sse.IMAGES[1] + " Gulls circle overhead.", sse.IMAGES[2]])
    assert renders_after("s-image", text=changed) == [2]
    assert ("qwen stills: reusing the stills of panels 1,3 (recorded Qwen stills of the same prompt, seed, size and "
            "settings)") in capsys.readouterr().out.splitlines()
    assert renders_after("s-width", video_width=768) == [1, 2, 3]
    assert renders_after("s-loras", qwen_stills={"qwen_model": "qwen21-q4", "loras": []}) == [1, 2, 3]
    assert renders_after("s-q8", qwen_stills={"qwen_model": "qwen21-q8", "loras": UNC}) == [1, 2, 3]
    assert renders_after("s-redo", redo_panels=[3]) == [3]


# --- QST5 (QSK3, 2.5.6): no reuse across engines -----------------------------------------------------------------

def _zimage_cmd(story_dir):
    return ["py", "ltx-story-images", "--story-md", os.path.join(story_dir, "story.md"), "--out-dir",
            os.path.join(story_dir, "images"), "--only", "1", "--width", "1408", "--height", "896", "--seed", "3"]


def test_qst5_no_reuse_across_engines(clean_env, monkeypatch, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    # (a) a Z-Image still with no record is moved aside, never overwritten, and rendered by Qwen
    story_dir = sse._write_story(tmp, "s5a")
    os.makedirs(os.path.join(story_dir, "images"))
    Image.new("RGB", (1408, 896), (9, 9, 9)).save(sse._still(story_dir, 2))
    old = sse._sha(sse._still(story_dir, 2))
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5a")) == 0
    assert sse._jobs(fake) == [[1, 2, 3]]
    (moved,) = glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_02.png"))
    assert sse._sha(moved) == old
    assert ("qwen stills: moved %s -> %s (not a recorded Qwen still of this prompt, seed, size and settings)"
            % (sse._still(story_dir, 2), moved)) in capsys.readouterr().out.splitlines()
    # (b) a Z-Image run moves every recorded Qwen still aside first, then renders every panel
    story_dir = sse._write_story(tmp, "s5b")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5b")) == 0
    shas = [sse._sha(sse._still(story_dir, n)) for n in (1, 2, 3)]
    capsys.readouterr()
    zargs = _qs_args(tmp, story_id="s5b", qwen_stills=None)
    assert movie._shots_missing_stills(zargs, [1, 2, 3]) == [1, 2, 3]
    assert all(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    runs = []
    monkeypatch.setattr(movie, "_stream_and_tee", lambda cmd, log_path: runs.append(cmd) or 0)
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    out = capsys.readouterr().out.splitlines()
    assert [line.endswith(" " + MOVE_WHY) and line.startswith("stills: moved %s -> " % sse._still(story_dir, n))
            for n, line in zip((1, 2, 3), out[:3])] == [True] * 3
    assert out[3].startswith("stills group 1/1 (no character LoRAs; panels 1,2,3); log: ")
    assert len(runs) == 1 and runs[0][runs[0].index("--only") + 1] == "1,2,3" and runs[0][-1] == "--shots"
    assert not any(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    moved = sorted(glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_*.png")))
    assert [sse._sha(p) for p in moved] == shas
    # (c) a recorded Qwen still whose bytes were rewritten is not moved and counts as existing
    story_dir = sse._write_story(tmp, "s5c")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5c")) == 0
    Image.new("RGB", (1408, 896), (7, 7, 7)).save(sse._still(story_dir, 2))
    zargs = _qs_args(tmp, story_id="s5c", qwen_stills=None)
    assert sorted(movie._qwen_stills_recorded(zargs)) == [1, 3]
    assert movie._shots_missing_stills(zargs, [1, 2, 3]) == [1, 3]
    capsys.readouterr()
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    assert len([line for line in capsys.readouterr().out.splitlines() if line.startswith("stills: moved ")]) == 2
    assert os.path.exists(sse._still(story_dir, 2))
    # (d) without qwen_stills.json nothing is printed or moved
    story_dir = sse._write_story(tmp, "s5d")
    os.makedirs(os.path.join(story_dir, "images"))
    Image.new("RGB", (1408, 896), (9, 9, 9)).save(sse._still(story_dir, 1))
    zargs = _qs_args(tmp, story_id="s5d", qwen_stills=None)
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    movie._print_shots_stills_plan(zargs, _zimage_cmd(story_dir))
    out = capsys.readouterr().out
    assert "moved" not in out and "Would move" not in out
    assert os.path.exists(sse._still(story_dir, 1)) and not os.path.exists(os.path.join(story_dir, "redo"))


# --- QST6 (QSK4): Z-Image LoRAs refused, with the note ----------------------------------------------------------

def test_qst6_zimage_loras_are_refused_or_noted(clean_env, capsys):
    tmp = clean_env["tmp"]
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen21-q4", "--stills-lora", "/x.safetensors")
    assert rc == 2 and captured.err == NO_STILLS_LORA and captured.out == ""
    sse._write_story(tmp)
    member = types.SimpleNamespace(name="ann", stills_lora="/l.safetensors")
    assert movie._phase2_qwen_stills(_qs_args(tmp, cast_members=[member])) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == LORA_NOTE and out.count(LORA_NOTE) == 1
    sse._write_story(tmp, "s2")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s2")) == 0
    assert LORA_NOTE not in capsys.readouterr().out


# --- QCG1-QCG3: the cast warning of --qwen-stills-model ------------------------------------------------------------

def _qcg_args(*members):
    args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4")
    args.cast_members = list(members)
    return args


def test_qcg1_cast_gets_the_warning_once(clean_env, capsys):
    member = types.SimpleNamespace(name="ann", stills_lora=None)
    args = _qcg_args(member)
    assert movie._resolve_qwen_stills(args) == 0
    out = capsys.readouterr().out
    assert out.count(movie.QWEN_STILLS_CAST_WARNING % "ann") == 1
    assert args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": []}


def test_qcg2_no_cast_no_warning(clean_env, capsys):
    args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4")
    assert movie._resolve_qwen_stills(args) == 0
    assert "Warning: --qwen-stills-model draws every panel" not in capsys.readouterr().out
    assert args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": []}
    args = _qcg_args()
    assert movie._resolve_qwen_stills(args) == 0
    assert "Warning: --qwen-stills-model draws every panel" not in capsys.readouterr().out
    assert args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": []}


def test_qcg3_two_members_named_in_order(clean_env, capsys):
    ann = types.SimpleNamespace(name="ann", stills_lora=None)
    bo = types.SimpleNamespace(name="bo", stills_lora="/l.safetensors")
    assert movie._resolve_qwen_stills(_qcg_args(ann, bo)) == 0
    out = capsys.readouterr().out
    assert out.count(movie.QWEN_STILLS_CAST_WARNING % "ann, bo") == 1


def test_qcg6_main_dry_run_prints_the_cast_warning(clean_env, monkeypatch, capsys):
    import test_casting_pipeline as tcp
    lib = os.path.join(clean_env["tmp"], "lib")
    monkeypatch.setenv("CHARACTER_LIBRARY_DIR", lib)
    tcp.make_character(lib)
    assert movie.main(["two travellers", "--story-id", "qcg6", "--dry-run", "--no-review", "--shots",
                       "--qwen-stills-model", "qwen21-q4", "--character", "kyra"]) == 0
    assert movie.QWEN_STILLS_CAST_WARNING % "kyra" in capsys.readouterr().out


# --- QST7: the Qwen LoRA path ------------------------------------------------------------------------------------

def test_qst7_a_turbo_lora(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    turbo = [{"id": "viggle-turbo", "scale": 1.0}]
    assert movie._phase2_qwen_stills(_qs_args(tmp, qwen_stills={"qwen_model": "qwen21-q4", "loras": turbo})) == 0
    assert fake.calls["run_jobs"][0]["loras"] == turbo
    assert [(e["steps"], e["scheduler"]) for e in _record(story_dir)["panels"]] == [(6, "viggle_turbo")] * 3
    assert "+ LoRAs viggle-turbo@1, 6 steps; 1408x896" in capsys.readouterr().out.splitlines()[0]


# --- QST8 (QSK4, F3): qwen2511 refused, never reaching the diffusers branch -----------------------------------

def test_qst8_qwen2511_is_refused(clean_env, capsys):
    fake = clean_env["fake"]
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen2511-bf16")
    assert rc == 2 and captured.err == REFUSED % "qwen2511-bf16"
    assert fake.calls == {"selection_problem": [], "wait_for_memory": [], "run_jobs": []}
    assert movie.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")


# --- QST9 (QSK5): the critic judges the Qwen stills ------------------------------------------------------------

def test_qst9_the_critic_on_qwen_stills(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    args = sse._parse("--shots", "--critic")
    args.seed_edit, args.seed_context, args.qwen_stills = None, None, {"qwen_model": "qwen21-q4", "loras": []}
    assert movie._resolve_critic(args) == 0
    args.qwen_stills = None
    assert movie._resolve_critic(args) == 0
    args.shots = False
    assert movie._resolve_critic(args) == 2 and capsys.readouterr().err == CRITIC_NEEDS
    args.shots = True
    fake = sse._ColourQwenEdit()
    cd, _popens = sse._critic_fakes(monkeypatch, fake)
    story_dir = sse._write_story(tmp)
    work = os.path.join(story_dir, "qwen_stills")
    redo_seed = image_critic.critic_seed(3, 1, 2)
    cd.replies.update({os.path.join(work, "panel_01.png"): [ict.verdict(8)],
                       os.path.join(work, "panel_02.png"): [ict.verdict(3, ["fused left hand"])],
                       os.path.join(work, "panel_03.png"): [ict.verdict(8)],
                       os.path.join(work, "critic", "panel_02.r1.png"): [ict.verdict(9)]})
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [2]]
    (redo,) = fake.calls["run_jobs"][1]["jobs"]
    assert (redo["sources"], redo["source"], redo["seed"]) == ([], None, redo_seed)
    with Image.open(sse._still(story_dir, 2)) as img:
        assert img.size == (1408, 896) and img.getpixel((704, 448)) == (redo_seed % 256, 0, 80)
    two = _record(story_dir)["panels"][1]
    assert list(two) == ENTRY_KEYS + ["critic"]
    assert (two["seed"], two["critic"]["status"], two["critic"]["seed_used"]) == (3, "passed", redo_seed)
    assert two["still_sha256"] == sse._sha(sse._still(story_dir, 2))
    assert [len([p for p in parts if p["type"] == "image_url"]) for parts in cd.parts] == [1] * len(cd.parts)
    assert len(cd.parts) == 4
    out = capsys.readouterr().out.splitlines()
    assert "panel 2 -> %s (critic: a better attempt of the Qwen still)" % sse._still(story_dir, 2) in out
    assert out[-1] == "qwen stills: 3 panel stills written"
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    assert len(fake.calls["run_jobs"]) == 2


def test_qst9_the_critic_log_once_pr36_is_merged(clean_env, monkeypatch):
    """Spec QST9's critic-log clause (plan rulings R5, R18): the critic log of a Qwen stills run records
    judge_with_seed False and no source. It skips only on a tree without PR #36's CRITIC_LOG."""
    if not hasattr(image_critic, "CRITIC_LOG"):
        pytest.skip("image_critic.py has no critic log on this base (PR #36 adds it)")
    tmp = clean_env["tmp"]
    fake = sse._ColourQwenEdit()
    cd, _popens = sse._critic_fakes(monkeypatch, fake)
    story_dir = sse._write_story(tmp)
    work = os.path.join(story_dir, "qwen_stills")
    for n in (1, 2, 3):
        cd.replies[os.path.join(work, "panel_%02d.png" % n)] = [ict.verdict(8)]
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    with open(os.path.join(work, "critic", image_critic.CRITIC_LOG), encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    (start,) = [line for line in lines if line["event"] == "run_start"]
    assert start["judge_with_seed"] is False and [job["source"] for job in start["jobs"]] == [None] * 3


# --- QST10: blocked and failed panels ----------------------------------------------------------------------------

def test_qst10_blocked_failed_and_unavailable(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    fake.outcomes = {2: "blocked"}
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 1
    captured = capsys.readouterr()
    assert captured.err == (
        "Error: the content screen blocked the Qwen still (Qwen-Image-2.1 q4) for panels 2 of story s1; the movie "
        "stops here rather than use an unscreened still or switch to Z-Image. Change those panels' Image: lines in "
        "%s, then rerun: every other panel's recorded still is reused\n" % os.path.join(story_dir, "story.md"))
    assert "panel 2 BLOCKED: the content screen blocked the Qwen still" in captured.out.splitlines()
    entries = _record(story_dir)["panels"]
    assert [e["status"] for e in entries] == ["ok", "blocked", "ok"]
    assert [entries[1][k] for k in ("output", "still", "still_sha256")] == [None, None, None]
    assert [os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3)] == [True, False, True]
    fake.reset()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [2]]
    story_dir = sse._write_story(tmp, "s2")
    fake.outcomes, fake.failure = {3: "stop"}, "boom"
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s2")) == 1
    assert capsys.readouterr().err == ("Error: the Qwen stills failed: boom (kept: 1,2; rendered on the next run: "
                                       "3)\n")
    assert [(e["status"], e["error"]) for e in _record(story_dir)["panels"]] == [
        ("ok", None), ("ok", None), ("failed", "boom")]
    fake.reset()
    story_dir = sse._write_story(tmp, "s3")
    fake.wait_error = qwen_edit.Unavailable("x")
    before = len(fake.calls["run_jobs"])
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s3")) == 1
    assert len(fake.calls["run_jobs"]) == before
    assert capsys.readouterr().err == "Error: the Qwen stills failed: x (kept: none; rendered on the next run: 1,2,3)\n"
    assert [(e["status"], e["error"], e["output"]) for e in _record(story_dir)["panels"]] == [("failed", "x", None)] * 3


# --- QST11 (2.5.7): the dry run ----------------------------------------------------------------------------------

def test_qst11_the_dry_run(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = os.path.join(tmp, "stories", "s1")
    out = sse._dry(capsys, "--shots", "--qwen-stills-model", "qwen21-q4")
    lines = out.splitlines()
    i = lines.index("--- Phase 2: stills ---")
    assert lines[i:i + 5] == [
        "--- Phase 2: stills ---",
        DRY % (qwen_edit.generator_text("qwen21-q4", []), os.path.join(story_dir, "images", "panel_NN.png"),
               os.path.join(story_dir, "qwen_stills.json")),
        "Panels: decided at Phase 2, from story.md after Phase 1", "", "--- Phase 3: manifest + dry-run ---"]
    assert "ltx-story-images" not in out
    sse._write_story(tmp)
    assert movie._phase2_qwen_stills(_qs_args(tmp, image_seed=0, qwen_stills={"qwen_model": "qwen21-q4",
                                                                              "loras": []})) == 0
    capsys.readouterr()
    assert "Panels to render: none; reused: 1,2,3" in sse._dry(capsys, "--shots", "--qwen-stills-model",
                                                               "qwen21-q4").splitlines()
    assert len(fake.calls["run_jobs"]) == 1 and fake.calls["selection_problem"] == []
    plain = sse._dry(capsys, "--shots").splitlines()
    would = [line for line in plain if line.startswith("Would move ")]
    assert would == ["Would move %s -> %s %s" % (sse._still(story_dir, n), os.path.join(
        story_dir, "redo", "<UTC stamp>-<pid>", "images", "panel_%02d.png" % n), MOVE_WHY) for n in (1, 2, 3)]
    assert all(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    assert not os.path.exists(os.path.join(story_dir, "redo"))


# --- QST12: the helps and the docstring --------------------------------------------------------------------------

def test_qst12_the_helps_and_the_docstring():
    actions = movie.build_parser()._option_string_actions
    for flag, text in HELP.items():
        assert " ".join(actions[flag].help.split()) == text, flag
    assert DOC_PARAGRAPH in " ".join(movie.__doc__.split())


# --- QST13 (2.5.1): the prompts helper ---------------------------------------------------------------------------

def test_qst13_the_prompts_helper(clean_env):
    story_dir = sse._write_story(clean_env["tmp"])
    story_md = os.path.join(story_dir, "story.md")
    assert movie._shots_seed_prompts(story_md) == [(n, sse._prompt(n)) for n in (1, 2, 3)]
    assert movie._shots_seed_prompts(story_md, prefix="") == [(n, PROMPT(n)) for n in (1, 2, 3)]
    sse._write_story(clean_env["tmp"], text=sse._story_md([sse.IMAGES[0], None, sse.IMAGES[2]]))
    assert [p for _n, p in movie._shots_seed_prompts(story_md)][1] == ""
    assert [p for _n, p in movie._shots_seed_prompts(story_md, prefix="")][1] == ""


# --- QST14 (QSK1): flag off is unchanged -------------------------------------------------------------------------

def test_qst14_flag_off_is_unchanged(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    sse._write_story(tmp)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    runs = []
    monkeypatch.setattr(movie, "_stream_and_tee", lambda cmd, log_path: runs.append(cmd) or 0)
    assert movie.phase2_stills(_qs_args(tmp, qwen_stills=None)) == 0
    assert len(runs) == 1
    out = capsys.readouterr().out
    assert "qwen stills" not in out and "Qwen-Image-2.1" not in out
    assert not os.path.exists(os.path.join(tmp, "stories", "s1", "qwen_stills.json"))


# --- Review Focus 1: an interrupted batch (Ctrl-C or a movie-ui Cancel) ---------------------------------------

def test_qs_review_focus_1_an_interrupted_batch_records_only_finished_stills(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    fake.interrupt_after = 2
    with pytest.raises(KeyboardInterrupt):
        movie._phase2_qwen_stills(_qs_args(tmp))
    assert [(e["n"], e["status"]) for e in _record(story_dir)["panels"]] == [(1, "ok"), (2, "ok")]
    assert not os.path.exists(sse._still(story_dir, 3))
    fake.reset()
    capsys.readouterr()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [3]]
    assert [e["status"] for e in _record(story_dir)["panels"]] == ["ok"] * 3


# --- Review Focus 4a: --qwen-stills-model with --seed-outpaint, which needs a seed image -----------------------

def test_qs_review_focus_4a_seed_outpaint_on_the_cli(clean_env, capsys):
    seed = os.path.join(clean_env["tmp"], "seed.png")
    Image.new("RGB", (640, 480), (10, 20, 30)).save(seed)
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen21-q4", "--seed-outpaint")
    assert rc == 2 and captured.err == "Error: --seed-outpaint needs --seed-image\n" and captured.out == ""
    rc, captured = _main(capsys, "--shots", "--seed-image", seed, "--seed-edit-model", "qwen21-q4", "--seed-outpaint",
                         "--qwen-stills-model", "qwen21-q4")
    assert rc == 2 and captured.err == NO_SEED and captured.out == ""
    assert clean_env["fake"].calls["run_jobs"] == []
