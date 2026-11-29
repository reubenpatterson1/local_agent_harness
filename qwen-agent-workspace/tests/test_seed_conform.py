"""Tests for the seed outpaint's plan maths and module (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md,
Section 6.1: SOT1-SOT14): ltx_image_fit.conform_plan, seed_conform's canvas, paste-back, metrics, record, cache,
failures, warnings and critic hookup, image_critic's prompt / judge parameters, and seed_conform's import hygiene.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py

Rules (spec 6.1): FakeQE stands in for qwen_edit: the real settings, label, memory_floor, generator_text and
Unavailable, and recorders for selection_problem, wait_for_memory and run_jobs. Seeds are synthetic gradient PNGs
with no pure-black pixel. SOT12(d) runs the real image_critic with test_image_critic's FakeCD. No test loads a
model, contacts a server or starts a process other than the importtime child of SOT14. Stdlib, PIL and pytest.
"""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import types

import pytest
from PIL import Image, ImageChops, ImageStat

import movie_ui_testutil as mt  # noqa: F401  (puts the workspace on sys.path)
import ltx_image_fit as fit
import seed_conform as sc
import image_critic
import qwen_edit
import test_image_critic as ict

WS = mt.WS
W, H = 1024, 576
UNC = [{"id": "uncensored", "scale": 1.0}]
RECORD_KEYS = ["schema", "created", "status", "action", "source", "source_sha256", "source_width", "source_height",
               "target", "still", "extension_share", "bands", "prompt", "prompt_version", "conform_version", "seed",
               "label", "qwen_model", "loras", "steps", "scheduler", "critic", "critic_verdict", "centre_diff",
               "centre_flag", "band_change", "band_flag", "seconds", "output", "output_sha256", "error"]
JUDGE_PROMPT_TEXT = (
    "You get two images. The first is the original photo; the second is a wider 16:9 picture made by an AI image "
    "editor, which placed the original photo in the middle and painted new scenery around it to fill the frame. "
    "Check how well the new scenery continues the original. Defects to look for: the people, animals or main "
    "subject differ from the first image (a changed face, body, clothing or pose); a visible seam, edge, frame "
    "line, colour step or brightness step around the original area; a horizon, floor line, wall or other straight "
    "edge that breaks or jumps where the original meets the new scenery; a blurred, smeared, flat or empty band "
    "along the top, bottom, left or right side; repeated or mirrored copies of the subject or of objects; new "
    "people or body parts with anatomy errors (extra, missing or fused limbs, warped faces or hands). Ignore the "
    "art style, and do not count new scenery as a defect for being different from what you expected, as long as "
    "it continues the original naturally. Reply with only a JSON object with three keys. \"score\": an integer "
    "from 1 to 10 for how seamlessly and correctly the picture extends the original, where 10 means a viewer could "
    "not tell the picture was extended, 7 means only small flaws a viewer would not notice at a glance, and 4 or "
    "less means an obvious seam, band, broken line, changed subject or body defect. \"defects\": a list of at most "
    "8 short phrases, one per defect you see, such as \"seam above the head\" (an empty list when there is none). "
    "\"reason\": one sentence.")


def _seed(path, size, shade=0):
    """A synthetic seed PNG of size: a horizontal gradient (R 30..190, G 100 + shade, B 190..30), no black pixel."""
    row = Image.new("RGB", (256, 1))
    row.putdata([(30 + i * 160 // 255, 100 + shade, 190 - i * 160 // 255) for i in range(256)])
    row.resize(size, Image.Resampling.BILINEAR).save(path, format="PNG")
    return path


def _paint_bands(canvas, plan, seed):
    """canvas with every band pixel of plan set to (seed % 256, 90, 140): an edit that changed only the bands."""
    out = canvas.copy()
    for band in plan["bands"]:
        out.paste((seed % 256, 90, 140), tuple(band["box"]))
    return out


def _same(a, b):
    return a.size == b.size and ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None


def _open(path):
    with Image.open(path) as img:
        return img.convert("RGB")


def _colours(img):
    """The set of distinct pixel values of img."""
    return set(c for _n, c in img.getcolors(img.width * img.height))


class FakeQE(object):
    """Spec 6.1's qwen_edit stand-in. run_jobs writes, per outcome ("ok" by default), a PNG of out_size at the job's
    output_path: the job's source canvas with every band pixel set to (seed % 256, 90, 140), or make(canvas, seed)
    when make is set; "blocked" writes nothing; when failure is set nothing is written, the job is "failed" and
    failure is returned. The bands come from conform_plan of the outpaint-original.png that conform_seed writes
    beside the canvas (plan ruling R2)."""
    Unavailable = qwen_edit.Unavailable

    def __init__(self):
        self.log, self.calls = [], []
        self.problem = self.wait_error = self.make = self.failure = None
        self.outcome, self.out_size = "ok", (W, H)
        for name in ("settings", "label", "memory_floor", "generator_text"):
            setattr(self, name, getattr(qwen_edit, name))

    def selection_problem(self, model_id, loras):
        self.log.append(("selection_problem", model_id, list(loras)))
        return self.problem

    def wait_for_memory(self, floor, label, tag="seed-edit"):
        self.log.append(("wait_for_memory", floor, label, tag))
        if self.wait_error is not None:
            raise self.wait_error

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.log.append(("run_jobs",))
        self.calls.append({"model_id": model_id, "loras": list(loras), "jobs": [dict(j) for j in jobs],
                           "size": (width, height), "skill": skill, "work_dir": work_dir, "noun": noun})
        results = []
        for job in jobs:
            if self.failure is not None:
                results.append({"n": job["n"], "output_path": job["output_path"], "status": "failed",
                                "seconds": None})
                continue
            if self.outcome == "ok":
                canvas = _open(job["source"])
                if self.make is not None:
                    out = self.make(canvas, job["seed"])
                else:
                    original = _open(os.path.join(os.path.dirname(job["source"]), sc.FILES["original"]))
                    out = _paint_bands(canvas, fit.conform_plan(original.width, original.height, W, H), job["seed"])
                if out.size != self.out_size:
                    out = out.resize(self.out_size)
                out.save(job["output_path"], format="PNG")
            result = {"n": job["n"], "output_path": job["output_path"], "status": self.outcome, "seconds": 4.5}
            if on_result is not None:
                on_result(dict(result))
            results.append(result)
        return results, self.failure


@pytest.fixture
def env(monkeypatch, tmp_path):
    """HOME and the user-LoRA registry under tmp_path; returns {"tmp", "qe", "files", "seed"(size) -> path}."""
    tmp = os.path.realpath(str(tmp_path))
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    monkeypatch.setenv("SEED_EDIT_USER_LORAS", os.path.join(tmp, "no-user-loras.json"))
    story = os.path.join(tmp, "story")
    files = {"conformed": os.path.join(story, "seed-conformed.png"),
             "record": os.path.join(story, "seed_conform.json"),
             "work": os.path.join(story, "seed_conform_work")}
    return {"tmp": tmp, "qe": FakeQE(), "files": files,
            "seed": lambda size, shade=0: _seed(os.path.join(tmp, "seed-%dx%d-%d.png" % (size[0], size[1], shade)),
                                                size, shade)}


def _conform(env, size=(1600, 1200), seed=0, model="qwen21-q4", loras=(), critic=None, rounds=None, shade=0):
    path = env["seed"](size, shade)
    plan = fit.conform_plan(size[0], size[1], W, H)
    return sc.conform_seed(path, env["files"], plan, seed, qe=env["qe"], model_id=model, loras=loras,
                           critic=critic, rounds=rounds)


def _record_file(env):
    with open(env["files"]["record"], encoding="utf-8") as f:
        return json.load(f)


# --- SOT1: conform_plan values ----------------------------------------------------------------------------------

def _outpaint(scaled, offset, bands, share):
    return {"action": "outpaint", "scaled": scaled, "crop": None, "offset": offset,
            "bands": [{"side": s, "box": b} for s, b in bands], "extension_share": share}


def _plain(action, scaled, crop):
    return {"action": action, "scaled": scaled, "crop": crop, "offset": None, "bands": [], "extension_share": 0.0}


SOT1_TABLE = (
    ((1600, 1200), _outpaint([768, 576], [128, 0], [("left", [0, 0, 128, 576]), ("right", [896, 0, 1024, 576])],
                             0.25)),
    ((1000, 1000), _outpaint([576, 576], [224, 0], [("left", [0, 0, 224, 576]), ("right", [800, 0, 1024, 576])],
                             0.4375)),
    ((1080, 1920), _outpaint([324, 576], [350, 0], [("left", [0, 0, 350, 576]), ("right", [674, 0, 1024, 576])],
                             0.6836)),
    ((600, 1800), _outpaint([192, 576], [416, 0], [("left", [0, 0, 416, 576]), ("right", [608, 0, 1024, 576])],
                            0.8125)),
    ((1800, 600), _outpaint([1024, 341], [0, 117], [("top", [0, 0, 1024, 117]), ("bottom", [0, 458, 1024, 576])],
                            0.408)),
    ((2520, 1080), _outpaint([1024, 439], [0, 68], [("top", [0, 0, 1024, 68]), ("bottom", [0, 507, 1024, 576])],
                             0.2378)),
    ((1920, 1080), _plain("none", [1024, 576], [0, 0, 1024, 576])),
    ((1024, 576), _plain("none", [1024, 576], [0, 0, 1024, 576])),
    ((1600, 920), _plain("scale", [1024, 589], [0, 6, 1024, 582])),
    ((994, 576), _plain("scale", [1024, 593], [0, 8, 1024, 584])),
    ((993, 576), _outpaint([993, 576], [15, 0], [("left", [0, 0, 15, 576]), ("right", [1008, 0, 1024, 576])],
                           0.0303)),
    ((1024, 559), _plain("scale", [1055, 576], [15, 0, 1039, 576])),
    ((1024, 558), _outpaint([1024, 558], [0, 9], [("top", [0, 0, 1024, 9]), ("bottom", [0, 567, 1024, 576])],
                            0.0312)),
)


def test_sot1_conform_plan_values():
    for size, want in SOT1_TABLE:
        assert fit.conform_plan(size[0], size[1], W, H) == want, size


# --- SOT2: boundaries and range ---------------------------------------------------------------------------------

def test_sot2_boundaries_and_range():
    assert fit.SCALE_TOLERANCE_PCT == 3
    assert [fit.conform_plan(w, h, W, H)["action"] for w, h in ((994, 576), (1024, 559), (993, 576), (1024, 558))] \
        == ["scale", "scale", "outpaint", "outpaint"]
    assert fit.conform_plan(600, 1800, W, H)["action"] == "outpaint"
    assert fit.conform_plan(1800, 600, W, H)["action"] == "outpaint"
    for w, h in ((599, 1800), (1800, 599)):
        with pytest.raises(ValueError) as got:
            fit.conform_plan(w, h, W, H)
        with pytest.raises(ValueError) as want:
            fit.derive_video_dims(w, h)
        assert str(got.value) == str(want.value), (w, h)


# --- SOT3: tiling -----------------------------------------------------------------------------------------------

def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_sot3_tiling():
    rng = random.Random(2027)
    done = {"none": 0, "scale": 0, "outpaint": 0}
    while sum(done.values()) < 2000:
        w, h = rng.randint(64, 6000), rng.randint(64, 6000)
        if w * 5 > h * 15 or w * 15 < h * 5:
            continue
        plan = fit.conform_plan(w, h, W, H)
        done[plan["action"]] += 1
        if plan["action"] == "none":
            assert w * H == h * W, (w, h)
            continue
        fw, fh = plan["scaled"]
        if plan["action"] == "scale":
            x0, y0, x1, y1 = plan["crop"]
            assert (x1 - x0, y1 - y0) == (W, H) and 0 <= x0 and 0 <= y0 and x1 <= fw and y1 <= fh, (w, h)
            gw, gh, _pad = fit.fit_pad_px(w, h, W, H)
            assert 100 * (W - gw) <= 3 * W and 100 * (H - gh) <= 3 * H, (w, h)
            continue
        x, y = plan["offset"]
        boxes = [[x, y, x + fw, y + fh]] + [b["box"] for b in plan["bands"]]
        assert sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) == W * H, (w, h)
        for b in boxes:
            assert 0 <= b[0] < b[2] <= W and 0 <= b[1] < b[3] <= H, (w, h, b)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                assert not _overlap(boxes[i], boxes[j]), (w, h, boxes)
    assert done["scale"] > 0 and done["outpaint"] > 0


# --- SOT4: the canvas -------------------------------------------------------------------------------------------

def test_sot4_the_canvas(env):
    for size in ((1600, 1200), (2520, 1080)):
        img = _open(env["seed"](size))
        plan = fit.conform_plan(size[0], size[1], W, H)
        canvas = sc.build_canvas(img, plan)
        assert canvas.size == (W, H) and canvas.mode == "RGB"
        x, y = plan["offset"]
        fw, fh = plan["scaled"]
        scaled = img.resize((fw, fh), Image.Resampling.LANCZOS)
        assert _same(canvas.crop((x, y, x + fw, y + fh)), scaled), size
        k = sc.EDGE_STRIP_PX
        strips = {"top": (0, 0, fw, k), "bottom": (0, fh - k, fw, fh), "left": (0, 0, k, fh),
                  "right": (fw - k, 0, fw, fh)}
        for band in plan["bands"]:
            region = canvas.crop(tuple(band["box"]))
            assert (0, 0, 0) not in _colours(region), (size, band)
            band_mean = ImageStat.Stat(region).mean
            strip_mean = ImageStat.Stat(scaled.crop(strips[band["side"]])).mean
            assert all(abs(a - b) <= 30 for a, b in zip(band_mean, strip_mean)), (size, band, band_mean, strip_mean)


# --- SOT5: the paste-back ---------------------------------------------------------------------------------------

def test_sot5_the_paste_back(env):
    img = _open(env["seed"]((1600, 1200)))
    qwen = Image.new("RGB", (W, H), (10, 200, 60))
    out = sc.compose(qwen, img)
    assert out.size == (2048, 1152)
    fw2, fh2, _pad = fit.fit_pad_px(1600, 1200, 2048, 1152)
    assert (fw2, fh2) == (1536, 1152)
    x2, y2 = (2048 - fw2) // 2, 0
    f = sc.FEATHER_PX
    inset = (x2 + f, y2 + f, x2 + fw2 - f, y2 + fh2 - f)
    fitted = img.resize((fw2, fh2), Image.Resampling.LANCZOS)
    assert _same(out.crop(inset), fitted.crop((f, f, fw2 - f, fh2 - f)))
    assert _colours(out.crop((0, 0, x2, 1152))) == {(10, 200, 60)}
    assert _colours(out.crop((x2 + fw2, 0, 2048, 1152))) == {(10, 200, 60)}
    mask = sc.feather_mask((fw2, fh2), ["left", "right"])
    ramp = [int(round(255.0 * (i + 1) / (f + 1))) for i in range(f)]
    assert ramp[0] == 8 and ramp[-1] == 247 and ramp == sorted(ramp)
    assert [mask.getpixel((i, 600)) for i in range(f + 1)] == ramp + [255]
    assert [mask.getpixel((fw2 - 1 - i, 600)) for i in range(f + 1)] == ramp + [255]
    assert [mask.getpixel((700, j)) for j in (0, 1, fh2 - 1)] == [255, 255, 255]
    corner = sc.feather_mask((100, 100), ["top", "left"])
    assert corner.getpixel((0, 0)) == 8 and corner.getpixel((0, 50)) == 8 and corner.getpixel((50, 0)) == 8
    assert corner.getpixel((5, 2)) == ramp[2]


# --- SOT6: metrics and constants --------------------------------------------------------------------------------

def test_sot6_metrics_and_constants(env):
    img = _open(env["seed"]((1600, 1200)))
    plan = fit.conform_plan(1600, 1200, W, H)
    canvas = sc.build_canvas(img, plan)
    assert sc.centre_diff(canvas.copy(), canvas, plan) == 0.0 and sc.band_change(canvas.copy(), canvas, plan) == 0.0
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    shifted = canvas.copy()
    shifted.paste(canvas.crop((x, y, x + fw, y + fh)).point(lambda v: v + 60), (x, y))
    assert abs(sc.centre_diff(shifted, canvas, plan) - 60.0) <= 0.5
    assert sc.band_change(shifted, canvas, plan) == 0.0
    assert (sc.SCHEMA, sc.SKILL, sc.TARGET, sc.STILL) == ("ltx-movie.seed-conform.v1", "ltx_movie_seed_outpaint",
                                                          (1024, 576), (2048, 1152))
    assert sc.OUTPAINT_PROMPT == "extend the scene to fill the empty areas, keep the subject unchanged"
    assert (sc.PROMPT_VERSION, sc.CONFORM_VERSION, sc.EDGE_STRIP_PX, sc.FILL_BLUR_RADIUS) == (1, 1, 4, 24)
    assert (sc.FEATHER_PX, sc.CENTRE_INSET_PX, sc.CENTRE_DIFF_MAX, sc.BAND_CHANGE_MIN) == (32, 16, 20.0, 6.0)
    assert sc.PIXEL_FAIL_SCORE == 2
    assert sc.FILES == {"canvas": "outpaint-canvas.png", "original": "outpaint-original.png",
                        "stage": "outpaint.pending.png", "qwen": "outpaint-qwen.png", "judge": "outpaint-judge.png"}
    assert sc.OUTPAINT_JUDGE_PROMPT == JUDGE_PROMPT_TEXT


# --- SOT7: none and scale ---------------------------------------------------------------------------------------

def test_sot7_none_and_scale(env):
    files = env["files"]
    for size, action in (((1920, 1080), "none"), ((1600, 920), "scale")):
        path = env["seed"](size)
        plan = fit.conform_plan(size[0], size[1], W, H)
        error, record = sc.conform_seed(path, files, plan, 0)
        assert error is None and record == _record_file(env)
        assert list(record) == RECORD_KEYS
        assert (record["status"], record["action"], record["seed"], record["qwen_model"]) == ("ok", action, None,
                                                                                            None)
        assert record["output"] == "seed-conformed.png" and record["output_sha256"] == sc.sha256_file(
            files["conformed"])
        img = _open(path)
        if action == "none":
            want = img.resize((2048, 1152), Image.Resampling.LANCZOS)
        else:
            s = max(2048 / 1600, 1152 / 920)
            sw, sh = max(2048, round(1600 * s)), max(1152, round(920 * s))
            left, top = (sw - 2048) // 2, (sh - 1152) // 2
            want = img.resize((sw, sh), Image.Resampling.LANCZOS).crop((left, top, left + 2048, top + 1152))
        assert _same(_open(files["conformed"]), want), size
        assert not os.path.exists(files["work"])
    assert env["qe"].log == []


# --- SOT8: outpaint ---------------------------------------------------------------------------------------------

def test_sot8_outpaint(env, capsys):
    qe, files = env["qe"], env["files"]
    error, record = _conform(env, seed=5, loras=UNC)
    assert error is None
    assert [e[0] for e in qe.log] == ["selection_problem", "wait_for_memory", "run_jobs"]
    assert qe.log[1] == ("wait_for_memory", qwen_edit.memory_floor("qwen21-q4", 1), "Qwen-Image-2.1 q4", "ltx-movie")
    (call,) = qe.calls
    canvas_png = os.path.join(files["work"], "outpaint-canvas.png")
    assert call["jobs"] == [{"n": 1, "seed": 5, "prompt": sc.OUTPAINT_PROMPT, "source": canvas_png,
                             "stage_path": os.path.join(files["work"], "outpaint.pending.png"),
                             "output_path": os.path.join(files["work"], "outpaint-qwen.png")}]
    assert (call["model_id"], call["loras"], call["size"], call["skill"], call["noun"], call["work_dir"]) == (
        "qwen21-q4", UNC, (1024, 576), "ltx_movie_seed_outpaint", "outpaint", files["work"])
    assert _open(files["conformed"]).size == (2048, 1152)
    assert record["output_sha256"] == sc.sha256_file(files["conformed"])
    assert list(record) == RECORD_KEYS and record == _record_file(env)
    plan = fit.conform_plan(1600, 1200, W, H)
    assert record["extension_share"] == plan["extension_share"] == 0.25 and record["bands"] == ["left", "right"]
    settings = qwen_edit.settings("qwen21-q4", UNC)
    assert (record["status"], record["action"], record["prompt"], record["seed"], record["label"]) == (
        "ok", "outpaint", sc.OUTPAINT_PROMPT, 5, "Qwen-Image-2.1 q4")
    assert (record["qwen_model"], record["loras"], record["steps"], record["scheduler"]) == (
        settings["qwen_model"], settings["loras"], settings["steps"], settings["scheduler"])
    assert (record["centre_diff"], record["centre_flag"], record["band_flag"], record["seconds"]) == (
        0.0, False, False, 4.5)
    assert record["band_change"] > sc.BAND_CHANGE_MIN and record["critic"] is None and record["error"] is None
    assert capsys.readouterr().out.splitlines() == [
        "seed outpaint: %s; 1024x576; seed 5; prompt: %s" % (qwen_edit.generator_text("qwen21-q4", UNC),
                                                              sc.OUTPAINT_PROMPT),
        "seed outpaint: %s (4.5 s; centre difference 0.0, band change %.1f)" % (files["conformed"],
                                                                               record["band_change"])]


# --- SOT9: the cache --------------------------------------------------------------------------------------------

class _CacheCritic(object):
    """A minimal image_critic for SOT9: edit_with_critic runs the Qwen batch and nothing else."""
    PASS_SCORE = 7
    JudgeError = image_critic.JudgeError

    def _cd(self):
        return types.SimpleNamespace(VLM_WAIT_S=600, story_server_state=lambda: "STOPPED",
                                     vlm_ready=lambda: False, wait_for_vlm=lambda s: True)

    def edit_with_critic(self, qe, model_id, loras, jobs, width, height, skill, work_dir, **kw):
        return qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, noun=kw["noun"])


def test_sot9_the_cache(env, capsys, monkeypatch):
    qe, files = env["qe"], env["files"]
    error, first = _conform(env)
    assert error is None and len(qe.calls) == 1
    conformed = open(files["conformed"], "rb").read()
    capsys.readouterr()
    error, again = _conform(env)
    assert error is None and len(qe.calls) == 1 and again == first
    assert capsys.readouterr().out == "seed outpaint: reusing %s (same seed image, model, seed and settings)\n" % (
        files["conformed"])
    assert open(files["conformed"], "rb").read() == conformed

    def one_call(change, **kw):
        before = len(qe.calls)
        change()
        error, _record = _conform(env, **kw)
        assert error is None and len(qe.calls) == before + 1, kw
        error, _record = _conform(env, **kw)
        assert error is None and len(qe.calls) == before + 1, kw

    def nothing():
        pass

    one_call(nothing, shade=20)
    one_call(nothing, shade=20, seed=7)
    one_call(nothing, shade=20, seed=7, model="qwen21-q8")
    one_call(nothing, shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(lambda: monkeypatch.setattr(sc, "PROMPT_VERSION", 2), shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(lambda: monkeypatch.setattr(sc, "CONFORM_VERSION", 2), shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(nothing, shade=20, seed=7, model="qwen21-q8", loras=UNC, critic=_CacheCritic(), rounds=2)
    one_call(lambda: os.remove(files["conformed"]), shade=20, seed=7, model="qwen21-q8", loras=UNC,
             critic=_CacheCritic(), rounds=2)

    def touch():
        with open(files["conformed"], "ab") as f:
            f.write(b"x")

    one_call(touch, shade=20, seed=7, model="qwen21-q8", loras=UNC, critic=_CacheCritic(), rounds=2)


# --- SOT10: failures --------------------------------------------------------------------------------------------

def test_sot10_failures(env):
    qe, files = env["qe"], env["files"]
    label = "Qwen-Image-2.1 q4"
    memory = qwen_edit.Unavailable("only 3.0 GiB available after waiting 600 s; Qwen-Image-2.1 q4 needs 20 GiB; free "
                                   "memory and retry")
    cases = (("problem", "X is unavailable: y", sc.SELECTION_ERROR % "X is unavailable: y", "failed",
              "X is unavailable: y", 0),
             ("wait_error", memory, sc.MEMORY_ERROR % memory, "failed", str(memory), 0),
             ("failure", "Qwen-Image-2.1 q4 child exited 1: boom",
              sc.FAILED_ERROR % "Qwen-Image-2.1 q4 child exited 1: boom", "failed",
              "Qwen-Image-2.1 q4 child exited 1: boom", 1),
             ("outcome", "blocked", sc.BLOCKED_ERROR % label, "blocked", None, 1),
             ("out_size", (1000, 576), sc.FAILED_ERROR % "Qwen-Image-2.1 q4 returned a 1000x576 picture, not 1024x576",
              "failed", "Qwen-Image-2.1 q4 returned a 1000x576 picture, not 1024x576", 1))
    for seed, (attr, value, text, status, recorded, runs) in enumerate(cases, start=1):
        fresh = FakeQE()
        env["qe"] = fresh
        error, _record = _conform(env, seed=100 + seed)
        assert error is None and os.path.isfile(files["conformed"])
        setattr(fresh, attr, value)
        before = len(fresh.calls)
        error, record = _conform(env, seed=seed)
        assert error == text, attr
        assert not os.path.exists(files["conformed"]), attr
        assert (record["status"], record["error"]) == (status, recorded), attr
        assert record == _record_file(env) and list(record) == RECORD_KEYS, attr
        assert len(fresh.calls) - before == runs, attr
        assert not os.path.exists(os.path.join(files["work"], "outpaint.pending.png")), attr
    assert qe.calls == []


# --- SOT11: warnings --------------------------------------------------------------------------------------------

def test_sot11_warnings(env, capsys):
    qe, files = env["qe"], env["files"]
    plan = fit.conform_plan(1600, 1200, W, H)
    qe.make = lambda canvas, seed: canvas
    error, record = _conform(env, seed=1)
    assert error is None and record["band_flag"] is True and record["centre_diff"] == 0.0
    assert record["centre_flag"] is False and record["band_change"] == 0.0
    lines = capsys.readouterr().out.splitlines()
    assert sc.BAND_WARNING % (0.0, 6.0, files["conformed"]) in lines
    assert lines[-1] == "seed outpaint: %s (4.5 s; centre difference 0.0, band change 0.0)" % files["conformed"]
    x, y = plan["offset"]
    fw, fh = plan["scaled"]

    def inverted(canvas, seed):
        out = _paint_bands(canvas, plan, seed)
        out.paste(ImageChops.invert(canvas.crop((x, y, x + fw, y + fh))), (x, y))
        return out

    qe.make = inverted
    error, record = _conform(env, seed=2)
    assert error is None and record["centre_flag"] is True and record["band_flag"] is False
    assert record["centre_diff"] > sc.CENTRE_DIFF_MAX
    lines = capsys.readouterr().out.splitlines()
    assert sc.CENTRE_WARNING % (record["centre_diff"], 20.0, files["conformed"]) in lines
    assert not [line for line in lines if "barely changed" in line]


# --- Review Focus 2: the same seed bytes under another path reuse the outpaint ------------------------------------

def test_so_review_focus_2_the_same_bytes_under_another_path_reuse_the_outpaint(env, capsys):
    qe, files = env["qe"], env["files"]
    path = env["seed"]((1600, 1200))
    plan = fit.conform_plan(1600, 1200, W, H)
    error, first = sc.conform_seed(path, files, plan, 0, qe=qe, model_id="qwen21-q4")
    assert error is None and len(qe.calls) == 1
    renamed = os.path.join(env["tmp"], "uploads", "renamed.png")
    os.makedirs(os.path.dirname(renamed))
    shutil.copyfile(path, renamed)
    capsys.readouterr()
    error, again = sc.conform_seed(renamed, files, plan, 0, qe=qe, model_id="qwen21-q4")
    assert error is None and len(qe.calls) == 1 and again == first
    assert capsys.readouterr().out.startswith("seed outpaint: reusing ")


# --- Review Focus 3: an interrupted outpaint leaves nothing a rerun could reuse -----------------------------------

def test_so_review_focus_3_an_interrupted_outpaint_leaves_nothing_to_reuse(env):
    qe, files = env["qe"], env["files"]
    error, _record = _conform(env, seed=1)
    assert error is None and os.path.isfile(files["conformed"])

    def interrupt(canvas, seed):
        raise KeyboardInterrupt()

    qe.make = interrupt
    with pytest.raises(KeyboardInterrupt):
        _conform(env, seed=2)
    assert not os.path.exists(files["conformed"]) and not os.path.exists(files["record"])
    qe.make = None
    error, record = _conform(env, seed=2)
    assert error is None and record["status"] == "ok" and len(qe.calls) == 3


# --- Review Focus 4: the smallest seeds at the aspect limits --------------------------------------------------------

def test_so_review_focus_4_the_smallest_seeds_at_the_aspect_limits(env):
    for size in ((64, 192), (192, 64)):
        error, record = _conform(env, size=size, seed=size[0])
        assert error is None and record["action"] == "outpaint", size
        assert _open(env["files"]["conformed"]).size == (2048, 1152), size
        assert record["centre_diff"] == 0.0 and record["band_flag"] is False, size


# --- SOT12: the critic hookup -----------------------------------------------------------------------------------

class _CriticCD(object):
    VLM_WAIT_S = 600

    def __init__(self, log, state, ready, wait_ok):
        self.log, self.state, self.ready, self.wait_ok = log, state, ready, wait_ok

    def story_server_state(self):
        self.log.append(("story_server_state",))
        return self.state

    def vlm_ready(self):
        self.log.append(("vlm_ready",))
        return self.ready

    def wait_for_vlm(self, timeout_s):
        self.log.append(("wait_for_vlm", timeout_s))
        return self.wait_ok


class FakeCritic(object):
    """SOT12(a)'s image_critic stand-in: edit_with_critic records its keywords, runs run_jobs, calls the judge once
    on the round-0 output, says one critic line and reports a passed verdict."""
    PASS_SCORE = 7
    JudgeError = image_critic.JudgeError

    def __init__(self, state="STOPPED", ready=True, wait_ok=True):
        self.log = []
        self.cd = _CriticCD(self.log, state, ready, wait_ok)
        self.kw, self.verdict = None, None

    def _cd(self):
        return self.cd

    def judge_image(self, path, seed_path=None, prompt=None):
        self.log.append(("judge_image", path, seed_path, prompt))
        return {"score": 8, "defects": [], "reason": "fine"}

    def edit_with_critic(self, qe, model_id, loras, jobs, width, height, skill, work_dir, **kw):
        self.log.append(("edit_with_critic",))
        self.kw = dict(kw)
        results, failure = qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, noun=kw["noun"])
        self.verdict = kw["judge"](jobs[0]["output_path"], jobs[0])
        kw["say"]("critic 1/1: ok (score 8, attempt 1)")
        kw["on_verdict"](1, {"status": "passed"})
        return results, failure


def test_sot12a_the_critic_is_called_with_the_outpaint_job(env, capsys):
    critic = FakeCritic()
    error, record = _conform(env, critic=critic, rounds=2)
    assert error is None
    assert set(critic.kw) == {"rounds", "total", "on_verdict", "noun", "tag", "say", "judge"}
    assert (critic.kw["rounds"], critic.kw["total"], critic.kw["noun"], critic.kw["tag"]) == (2, 1, "outpaint",
                                                                                              "ltx-movie")
    assert "seed outpaint: critic 1/1: ok (score 8, attempt 1)" in capsys.readouterr().out.splitlines()
    assert record["critic"] == {"rounds": 2, "pass_score": 7} and record["critic_verdict"] == {"status": "passed"}
    assert critic.verdict == {"score": 8, "defects": [], "reason": "fine"}
    assert critic.log[0] == ("story_server_state",) and ("wait_for_vlm", 600) not in critic.log


def test_sot12b_the_outpaint_judge(env):
    work = env["files"]["work"]
    os.makedirs(work)
    img = _open(env["seed"]((1600, 1200)))
    plan = fit.conform_plan(1600, 1200, W, H)
    canvas = sc.build_canvas(img, plan)
    original = os.path.join(work, "outpaint-original.png")
    critic = FakeCritic()
    judge = sc.make_judge(critic, img, plan, canvas, original, work)
    left = os.path.join(work, "left.png")
    canvas.save(left)
    assert judge(left, {"n": 1}) == {"score": 2, "defects": ["blurred band left (change 0.0 < 6.0)"],
                                     "reason": "a pixel check failed; the VLM was not asked"}
    assert critic.log == []
    redrawn = os.path.join(work, "redrawn.png")
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    both = canvas.copy()
    both.paste(ImageChops.invert(canvas.crop((x, y, x + fw, y + fh))), (x, y))
    both.save(redrawn)
    got = judge(redrawn, {"n": 1})
    assert got["score"] == 2 and got["defects"][1] == "blurred band left (change 0.0 < 6.0)"
    assert re.fullmatch(r"centre redrawn \(difference \d+\.\d > 20\.0\)", got["defects"][0])
    good = os.path.join(work, "good.png")
    _paint_bands(canvas, plan, 3).save(good)
    assert judge(good, {"n": 1}) == {"score": 8, "defects": [], "reason": "fine"}
    judged = os.path.join(work, "outpaint-judge.png")
    assert critic.log == [("judge_image", judged, original, sc.OUTPAINT_JUDGE_PROMPT)]
    assert _open(judged).size == (2048, 1152)
    small = os.path.join(work, "small.png")
    Image.new("RGB", (1000, 576), (1, 2, 3)).save(small)
    with pytest.raises(image_critic.JudgeError) as e:
        judge(small, {"n": 1})
    assert str(e.value) == "the outpaint is 1000x576, not 1024x576"


def test_sot12c_the_story_server_is_awaited_only_when_it_was_serving(env, capsys):
    critic = FakeCritic(state="SERVING mlx-vision", ready=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=1)
    assert error is None and ("wait_for_vlm", 600) in critic.log
    lines = capsys.readouterr().out.splitlines()
    assert "seed outpaint: waiting up to 600 s for the story server to come back" in lines
    critic = FakeCritic(state="SERVING mlx-vision", ready=False, wait_ok=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=2)
    assert error is None
    assert ("seed outpaint: warning: the story server did not come back within 600 s; Phase 1 may not reach it"
            in capsys.readouterr().out.splitlines())
    critic = FakeCritic(state="STOPPED", ready=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=3)
    assert error is None and ("wait_for_vlm", 600) not in critic.log and ("vlm_ready",) not in critic.log
    critic = FakeCritic(state="SERVING mlx-vision", ready=True)
    error, _record = _conform(env, critic=critic, rounds=2, seed=4)
    assert error is None and ("wait_for_vlm", 600) not in critic.log


def test_sot12d_end_to_end_with_the_real_critic(env, monkeypatch, capsys):
    log = []
    cd = ict.FakeCD(log)
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    monkeypatch.setattr(image_critic, "subprocess", types.SimpleNamespace(
        Popen=lambda argv, **kw: log.append(("Popen", argv)), DEVNULL=subprocess.DEVNULL))
    qe, files = env["qe"], env["files"]
    plan = fit.conform_plan(1600, 1200, W, H)
    qe.make = lambda canvas, seed: canvas if seed == 9 else _paint_bands(canvas, plan, seed)
    judged = os.path.join(files["work"], "outpaint-judge.png")
    cd.replies[judged] = [ict.verdict(8)]
    error, record = _conform(env, seed=9, critic=image_critic, rounds=2)
    assert error is None
    assert [e for e in log if e[0] == "vlm_call"] == [("vlm_call", judged)]
    assert [len(call["jobs"]) for call in qe.calls] == [1, 1]
    redo_seed = qe.calls[1]["jobs"][0]["seed"]
    assert redo_seed == image_critic.critic_seed(9, 1, 1)
    block = record["critic_verdict"]
    assert block["status"] == "passed" and block["score"] == 8 and len(block["attempts"]) == 2
    assert block["attempts"][0]["score"] == 2 and block["attempts"][0]["defects"] == [
        "blurred band left (change 0.0 < 6.0)"]
    img = _open(env["seed"]((1600, 1200)))
    redo = _paint_bands(sc.build_canvas(img, plan), plan, redo_seed)
    assert _same(_open(files["conformed"]), sc.compose(redo, img))
    assert record["band_flag"] is False and record["critic"] == {"rounds": 2, "pass_score": 7}
    out = capsys.readouterr().out.splitlines()
    assert "seed outpaint: critic 1/1: redo (score 2: blurred band left (change 0.0 < 6.0))" in out
    assert "seed outpaint: critic 1/1: ok (score 8, attempt 2)" in out
    assert not [line for line in out if line.startswith("critic")]


# --- SOT13: image_critic defaults -------------------------------------------------------------------------------

def test_sot13_image_critic_defaults(monkeypatch, tmp_path):
    log = []
    cd = ict.FakeCD(log)
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    p, s = str(tmp_path / "edit.png"), str(tmp_path / "seed.png")
    cd.replies[p] = [ict.verdict(9)] * 3
    for args, kw, text, images in (((p,), {}, image_critic.JUDGE_PROMPT, [p]),
                                   ((p, s), {}, image_critic.JUDGE_SEED_PROMPT, [s, p]),
                                   ((p, s), {"prompt": "X"}, "X", [s, p])):
        assert image_critic.judge_image(*args, **kw)["score"] == 9
        assert cd.parts[-1] == [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": "data:" + i}} for i in images]
    env = ict.Env(os.path.realpath(str(tmp_path / "run")))
    monkeypatch.setattr(image_critic, "_cd", lambda: env.cd)

    def no_judge_image(*a, **kw):
        raise AssertionError("judge_image must not be called when judge is given")

    monkeypatch.setattr(image_critic, "judge_image", no_judge_image)
    os.makedirs(env.tmp)
    jobs = env.jobs(1)
    seen = []

    def judge(path, job):
        seen.append((path, job))
        return {"score": 9, "defects": [], "reason": "r"}

    env.run(jobs, judge=judge)
    assert seen == [(jobs[0]["output_path"], jobs[0])]
    assert env.block(1)["status"] == "passed"


# --- SOT14: import hygiene --------------------------------------------------------------------------------------

def test_sot14_import_hygiene(tmp_path):
    with open(os.path.join(WS, "seed_conform.py"), encoding="utf-8") as f:
        source = f.read()
    assert re.findall(r"^(?:import|from)\s+([A-Za-z_][\w.]*)", source, re.M) == [
        "hashlib", "json", "os", "time", "ltx_image_fit"]
    proc = subprocess.run([sys.executable, "-B", "-X", "importtime", "-c", "import seed_conform"], cwd=WS,
                          capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME=str(tmp_path)))
    assert proc.returncode == 0, proc.stderr
    imported = set(line.rsplit("|", 1)[1].strip().split(".")[0] for line in proc.stderr.splitlines()
                   if line.startswith("import time:") and line.count("|") == 2)
    assert "seed_conform" in imported and "ltx_image_fit" in imported
    assert not imported & {"PIL", "image_critic", "qwen_edit", "character_dataset"}, sorted(imported)
