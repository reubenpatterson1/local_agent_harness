"""seed_conform -- conform a seed image to the fixed 1024x576 movie of bin/ltx-movie --seed-outpaint
(docs/superpowers/specs/2026-11-27-seed-outpaint-design.md).

conform_seed scales a seed within 3% of 16:9 to the 2048x1152 still size, and outpaints any other seed: the seed is
fitted inside a 1024x576 canvas, the empty bands are filled with stretched and blurred edge pixels, one Qwen edit
extends the scene into them, and the original is pasted back over the centre with a feathered edge at the 2048x1152
still size. It records seed_conform.json and reuses a recorded outpaint when the seed image, the model, the seed
and the settings are unchanged.

Python 3.9 and 3.13. The top level imports only the standard library and ltx_image_fit (itself stdlib-only at
import); PIL is imported inside the functions that draw. The caller passes its qwen_edit module and, with --critic,
its image_critic module; this module imports neither. movie_ui_server never imports this module.
"""

import hashlib
import json
import os
import time

import ltx_image_fit as fit

SCHEMA = "ltx-movie.seed-conform.v1"
SKILL = "ltx_movie_seed_outpaint"           # content-safety skill of the outpaint edit
TARGET = (1024, 576)                         # the video size (bin/ltx-movie SEED_OUTPAINT_SIZE)
STILL = (2048, 1152)                         # the still size: _still_size of TARGET
OUTPAINT_PROMPT = "extend the scene to fill the empty areas, keep the subject unchanged"
PROMPT_VERSION = 1                           # bump when OUTPAINT_PROMPT changes
CONFORM_VERSION = 1                          # bump when the canvas, paste-back or metric constants change
EDGE_STRIP_PX = 4                            # rows/columns of the seed's edge stretched into a band (1024 scale)
FILL_BLUR_RADIUS = 24                        # GaussianBlur radius of a filled band (1024 scale)
FEATHER_PX = 32                              # paste-back feather width at the 2048x1152 still scale
CENTRE_INSET_PX = 16                         # the centre metric ignores this margin of the placed seed (1024 scale)
CENTRE_DIFF_MAX = 20.0                       # mean abs difference (0-255) above which the centre "changed a lot"; calibrated live (SOL1)
BAND_CHANGE_MIN = 6.0                        # mean abs change (0-255) of the bands below which the fill was left; calibrated live (SOL1)
PIXEL_FAIL_SCORE = 2                         # the critic score of an attempt that fails a pixel check
FILES = {"canvas": "outpaint-canvas.png", "original": "outpaint-original.png", "stage": "outpaint.pending.png",
         "qwen": "outpaint-qwen.png", "judge": "outpaint-judge.png"}     # names inside the work directory

SELECTION_ERROR = ("the seed outpaint cannot run: %s; the movie stops here rather than letterbox the seed. Choose "
                   "another Qwen model with --seed-edit-model, or rerun without --seed-outpaint")
MEMORY_ERROR = ("the seed outpaint cannot run: %s. While the story server serves, its VLM holds about 28 GiB; free "
                "memory and rerun, or rerun without --seed-outpaint. The movie stops here rather than letterbox the "
                "seed")
FAILED_ERROR = ("the seed outpaint failed: %s; the movie stops here rather than letterbox the seed. Rerun to try "
                "again, or rerun without --seed-outpaint")
BLOCKED_ERROR = ("the content screen blocked the seed outpaint (%s); the movie stops here rather than letterbox the "
                 "seed. Use another seed image or another --image-seed, or rerun without --seed-outpaint")
CENTRE_WARNING = ("seed outpaint: warning: Qwen redrew the centre (mean difference %.1f > %.1f); the original was "
                  "pasted back over it, so check the seam in %s")
BAND_WARNING = ("seed outpaint: warning: the edit barely changed the filled bands (mean change %.1f < %.1f); check "
                "%s for blurred bars")

OUTPAINT_JUDGE_PROMPT = (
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


def _say(text):
    print(text, flush=True)


def sha256_file(path):
    """The sha256 hex digest of path's bytes, read in 1 MiB blocks."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    os.replace(path + ".tmp", path)


def _save_png_atomic(img, path):
    img.save(path + ".tmp", format="PNG")
    os.replace(path + ".tmp", path)


def _mad(a, b):
    """The mean absolute difference (0-255) of two same-size RGB images, averaged over the three channels."""
    from PIL import ImageChops, ImageStat
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0


# ---------------------------------------------------------------------------
# Drawing (seed outpaint spec 2.3.1-2.3.3)
# ---------------------------------------------------------------------------

def build_canvas(img, plan):
    """The padded TARGET canvas of an outpaint plan: the seed scaled into plan["scaled"] at plan["offset"], every
    band filled with the seed's EDGE_STRIP_PX edge rows or columns stretched over it and blurred (never black)."""
    from PIL import Image, ImageFilter
    W, H = TARGET
    fw, fh = plan["scaled"]
    x, y = plan["offset"]
    scaled = img.resize((fw, fh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (W, H))
    canvas.paste(scaled, (x, y))
    k = EDGE_STRIP_PX
    for band in plan["bands"]:
        x0, y0, x1, y1 = band["box"]
        if band["side"] == "top":
            strip = scaled.crop((0, 0, fw, min(k, fh)))
        elif band["side"] == "bottom":
            strip = scaled.crop((0, max(0, fh - k), fw, fh))
        elif band["side"] == "left":
            strip = scaled.crop((0, 0, min(k, fw), fh))
        else:
            strip = scaled.crop((max(0, fw - k), 0, fw, fh))
        fill = strip.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR).filter(
            ImageFilter.GaussianBlur(FILL_BLUR_RADIUS))
        canvas.paste(fill, (x0, y0))
    return canvas


def render_plain(img, action):
    """The STILL-size conformed still of a "none" or "scale" plan: a resize, or a cover resize and a centred crop."""
    from PIL import Image
    if action == "none":
        return img.resize(STILL, Image.Resampling.LANCZOS)
    s = max(STILL[0] / img.width, STILL[1] / img.height)
    sw, sh = max(STILL[0], round(img.width * s)), max(STILL[1], round(img.height * s))
    left, top = (sw - STILL[0]) // 2, (sh - STILL[1]) // 2
    return img.resize((sw, sh), Image.Resampling.LANCZOS).crop((left, top, left + STILL[0], top + STILL[1]))


def feather_mask(size, sides):
    """An L mask of size: 255, except the FEATHER_PX rows or columns at each side in sides, which ramp from the
    outside in (row i, 0 the outermost, is round(255 * (i + 1) / (FEATHER_PX + 1))); a corner takes the smaller."""
    from PIL import Image, ImageChops, ImageDraw
    w, h = size
    mask = Image.new("L", (w, h), 255)
    for side in sides:
        grad = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(grad)
        for i in range(FEATHER_PX):
            value = int(round(255.0 * (i + 1) / (FEATHER_PX + 1)))
            if side == "top":
                draw.line([(0, i), (w - 1, i)], fill=value)
            elif side == "bottom":
                draw.line([(0, h - 1 - i), (w - 1, h - 1 - i)], fill=value)
            elif side == "left":
                draw.line([(i, 0), (i, h - 1)], fill=value)
            else:
                draw.line([(w - 1 - i, 0), (w - 1 - i, h - 1)], fill=value)
        mask = ImageChops.darker(mask, grad)
    return mask


def compose(qwen, img):
    """The STILL-size conformed still of an outpaint: the Qwen output upscaled, and the original fitted and pasted
    over the centre with a feathered edge on every side that does not touch the canvas edge."""
    from PIL import Image
    base = qwen.resize(STILL, Image.Resampling.LANCZOS)
    fw2, fh2, _pad = fit.fit_pad_px(img.width, img.height, STILL[0], STILL[1])
    x2, y2 = (STILL[0] - fw2) // 2, (STILL[1] - fh2) // 2
    sides = []
    if y2 > 0:
        sides.append("top")
    if y2 + fh2 < STILL[1]:
        sides.append("bottom")
    if x2 > 0:
        sides.append("left")
    if x2 + fw2 < STILL[0]:
        sides.append("right")
    base.paste(img.resize((fw2, fh2), Image.Resampling.LANCZOS), (x2, y2), feather_mask((fw2, fh2), sides))
    return base


# ---------------------------------------------------------------------------
# Metrics and the outpaint judge (seed outpaint spec 2.3.4, 2.3.5)
# ---------------------------------------------------------------------------

def centre_diff(qwen, canvas, plan):
    """The mean absolute difference of the placed seed, inset by CENTRE_INSET_PX, between the Qwen output and the
    canvas (TARGET scale)."""
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    i = CENTRE_INSET_PX
    box = (x + i, y + i, x + fw - i, y + fh - i)
    return round(_mad(qwen.crop(box), canvas.crop(box)), 2)


def band_change(qwen, canvas, plan):
    """The area-weighted mean absolute difference of the bands between the Qwen output and the canvas."""
    total, area = 0.0, 0
    for band in plan["bands"]:
        box = tuple(band["box"])
        a = (box[2] - box[0]) * (box[3] - box[1])
        total += a * _mad(qwen.crop(box), canvas.crop(box))
        area += a
    return round(total / area, 2)


def make_judge(critic, img, plan, canvas, original_png, work_dir):
    """judge(path, job) for critic.edit_with_critic(judge=...): the pixel checks first (a failure scores
    PIXEL_FAIL_SCORE without a VLM call), then the composite judged against the original with
    OUTPAINT_JUDGE_PROMPT."""
    def judge(path, job):
        from PIL import Image
        with Image.open(path) as opened:
            qwen = opened.convert("RGB")
        if qwen.size != TARGET:
            raise critic.JudgeError("the outpaint is %dx%d, not 1024x576" % qwen.size)
        c, b = centre_diff(qwen, canvas, plan), band_change(qwen, canvas, plan)
        defects = []
        if c > CENTRE_DIFF_MAX:
            defects.append("centre redrawn (difference %.1f > %.1f)" % (c, CENTRE_DIFF_MAX))
        if b < BAND_CHANGE_MIN:
            defects.append("blurred band left (change %.1f < %.1f)" % (b, BAND_CHANGE_MIN))
        if defects:
            return {"score": PIXEL_FAIL_SCORE, "defects": defects,
                    "reason": "a pixel check failed; the VLM was not asked"}
        judged = os.path.join(work_dir, FILES["judge"])
        _save_png_atomic(compose(qwen, img), judged)
        return critic.judge_image(judged, seed_path=original_png, prompt=OUTPAINT_JUDGE_PROMPT)
    return judge


# ---------------------------------------------------------------------------
# conform_seed (seed outpaint spec 2.3.6)
# ---------------------------------------------------------------------------

def conform_seed(src_path, files, plan, seed, qe=None, model_id=None, loras=(), critic=None, rounds=None, say=None):
    """(error, record) of seed outpaint spec 2.3.6: error is None on success, else the text of the caller's Error:
    line; record is what seed_conform.json now holds. files is bin/ltx-movie's _seed_conform_paths dict. qe,
    model_id and loras are needed only for an outpaint plan; critic is the caller's image_critic module or None."""
    say = _say if say is None else say
    loras = list(loras)
    img = fit.load_oriented_rgb(src_path)
    source_sha256 = sha256_file(src_path)
    os.makedirs(os.path.dirname(files["conformed"]), exist_ok=True)
    base = {"schema": SCHEMA, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "status": None,
            "action": plan["action"], "source": os.path.abspath(src_path), "source_sha256": source_sha256,
            "source_width": img.size[0], "source_height": img.size[1], "target": list(TARGET),
            "still": list(STILL), "extension_share": plan["extension_share"],
            "bands": [b["side"] for b in plan["bands"]], "prompt": None, "prompt_version": PROMPT_VERSION,
            "conform_version": CONFORM_VERSION, "seed": None, "label": None, "qwen_model": None, "loras": [],
            "steps": None, "scheduler": None, "critic": None, "critic_verdict": None, "centre_diff": None,
            "centre_flag": False, "band_change": None, "band_flag": False, "seconds": None, "output": None,
            "output_sha256": None, "error": None}
    if plan["action"] != "outpaint":
        _save_png_atomic(render_plain(img, plan["action"]), files["conformed"])
        record = dict(base, status="ok", output=os.path.basename(files["conformed"]),
                      output_sha256=sha256_file(files["conformed"]))
        _write_json_atomic(files["record"], record)
        return None, record
    critic_key = None if critic is None else {"rounds": rounds, "pass_score": critic.PASS_SCORE}
    key = dict(qe.settings(model_id, loras), source_sha256=source_sha256, target=list(TARGET), still=list(STILL),
               prompt_version=PROMPT_VERSION, conform_version=CONFORM_VERSION, seed=seed, critic=critic_key)
    try:
        with open(files["record"], encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if (isinstance(old, dict) and old.get("status") == "ok" and old.get("action") == "outpaint"
            and all(k in old and old[k] == v for k, v in key.items()) and os.path.isfile(files["conformed"])
            and old.get("output_sha256") == sha256_file(files["conformed"])):
        say("seed outpaint: reusing %s (same seed image, model, seed and settings)" % files["conformed"])
        return None, old
    for path in (files["record"], files["conformed"]):
        if os.path.exists(path):
            os.remove(path)
    os.makedirs(files["work"], exist_ok=True)
    stage_png = os.path.join(files["work"], FILES["stage"])
    if os.path.exists(stage_png):
        os.remove(stage_png)
    record = dict(base, prompt=OUTPAINT_PROMPT, seed=seed, label=qe.label(model_id), critic=critic_key,
                  **qe.settings(model_id, loras))
    problem = qe.selection_problem(model_id, loras)
    if problem is not None:
        record["status"], record["error"] = "failed", problem
        _write_json_atomic(files["record"], record)
        return SELECTION_ERROR % problem, record
    original_png = os.path.join(files["work"], FILES["original"])
    canvas_png = os.path.join(files["work"], FILES["canvas"])
    qwen_png = os.path.join(files["work"], FILES["qwen"])
    img.save(original_png, format="PNG")
    canvas = build_canvas(img, plan)
    canvas.save(canvas_png, format="PNG")
    job = {"n": 1, "seed": seed, "prompt": OUTPAINT_PROMPT, "source": canvas_png, "stage_path": stage_png,
           "output_path": qwen_png}
    say("seed outpaint: %s; 1024x576; seed %d; prompt: %s" % (qe.generator_text(model_id, loras), seed,
                                                               OUTPAINT_PROMPT))
    try:
        qe.wait_for_memory(qe.memory_floor(model_id, 1), record["label"], tag="ltx-movie")
    except qe.Unavailable as e:
        record["status"], record["error"] = "failed", str(e)
        _write_json_atomic(files["record"], record)
        return MEMORY_ERROR % e, record
    try:
        if critic is None:
            results, failure = qe.run_jobs(model_id, loras, [job], TARGET[0], TARGET[1], SKILL, files["work"],
                                           noun="outpaint")
        else:
            cd = critic._cd()
            before = cd.story_server_state()
            verdict = {}

            def on_verdict(n, block):
                verdict["block"] = block

            results, failure = critic.edit_with_critic(
                qe, model_id, loras, [job], TARGET[0], TARGET[1], SKILL, files["work"], rounds=rounds, total=1,
                on_verdict=on_verdict, noun="outpaint", tag="ltx-movie",
                say=lambda text: say("seed outpaint: " + text),
                judge=make_judge(critic, img, plan, canvas, original_png, files["work"]))
            if before.startswith(("SERVING ", "LOADING ")) and not cd.vlm_ready():
                say("seed outpaint: waiting up to %d s for the story server to come back" % cd.VLM_WAIT_S)
                if not cd.wait_for_vlm(cd.VLM_WAIT_S):
                    say("seed outpaint: warning: the story server did not come back within %d s; Phase 1 may not "
                        "reach it" % cd.VLM_WAIT_S)
            record["critic_verdict"] = verdict.get("block")
    except qe.Unavailable as e:
        results, failure = None, str(e)
    result = results[0] if results else None
    status = "failed" if failure is not None or result is None else result["status"]
    record["seconds"] = result["seconds"] if result is not None else None
    if status == "ok":
        from PIL import Image
        with Image.open(qwen_png) as opened:
            qwen = opened.convert("RGB")
        if qwen.size != TARGET:
            status = "failed"
            failure = "%s returned a %dx%d picture, not 1024x576" % (record["label"], qwen.size[0], qwen.size[1])
        else:
            c, b = centre_diff(qwen, canvas, plan), band_change(qwen, canvas, plan)
            _save_png_atomic(compose(qwen, img), files["conformed"])
            record.update(centre_diff=c, centre_flag=c > CENTRE_DIFF_MAX, band_change=b, band_flag=b < BAND_CHANGE_MIN,
                          output=os.path.basename(files["conformed"]), output_sha256=sha256_file(files["conformed"]))
    record["status"] = status
    record["error"] = failure
    _write_json_atomic(files["record"], record)
    if status == "blocked":
        return BLOCKED_ERROR % record["label"], record
    if status != "ok":
        return FAILED_ERROR % failure, record
    if record["centre_flag"]:
        say(CENTRE_WARNING % (record["centre_diff"], CENTRE_DIFF_MAX, files["conformed"]))
    if record["band_flag"]:
        say(BAND_WARNING % (record["band_change"], BAND_CHANGE_MIN, files["conformed"]))
    say("seed outpaint: %s (%.1f s; centre difference %.1f, band change %.1f)"
        % (files["conformed"], record["seconds"] if record["seconds"] is not None else 0.0, record["centre_diff"],
           record["band_change"]))
    return None, record
