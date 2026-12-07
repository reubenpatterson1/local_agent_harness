#!/usr/bin/env python3
"""character_dataset -- dataset building, LoRA training, safety gates and the Z-Image
child process behind bin/character.

Spec: docs/superpowers/specs/2026-10-05-character-library-design.md, Section 4.

Top-level imports are stdlib, PIL and psutil, plus character_lib and
ltx2_mlx_video_skill (as SKILL). torch, z_image_skill, diffusers and content_safety are
imported ONLY inside child_zimage() and child_qwenedit(), which run in a child process
(python3 character_dataset.py zimage|qwenedit --spec SPEC): z_image_skill allows one LoRA
set per process, and `create` must release the image model's memory before it restarts
the vision server. Seed-image datasets are edits of the seed with the Qwen registry model of
character.json's edit key (qwen_edit.run_jobs; the qwenedit child for qwen2511-bf16;
docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md); descriptor datasets are
Z-Image text2img (zimage), or, when character.json has an edit key (a descriptor character created
with --qwen-model, a Qwen-Image-2.1 model), one Qwen text-to-image reference still char_01 and 23
Qwen edits of it (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md). Reference images
(docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): character.json's references join
every Qwen edit after its own picture, and a descriptor character with references gets char_01 as a Qwen edit of
them.

The prompts, VARIANTS and the VLM helpers below are copied verbatim from the spike tool
generated/charlora/tools/make_dataset_seed.py (spec 4.1). CHARACTER_MFLUX_TRAIN is test
infrastructure only, like LTX2_MLX_BIN.
"""

import argparse
import base64
import contextlib
import glob
import hashlib
import io
import json
import os
import re
import shlex
import signal
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

import psutil
from PIL import Image, ImageDraw, ImageOps

WS = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, WS)

import character_lib  # noqa: E402
import ltx2_mlx_video_skill as SKILL  # noqa: E402
import qwen_edit  # noqa: E402

STORY_SERVER = os.path.join(WS, "bin", "story-server")
# story-server mode used to (re)start the vision model after the generate phase frees
# memory. This host serves the VLM via mlx_vlm ("mlx-vision"); the legacy "vision" mode
# is vLLM-Metal, which isn't installed here. Override with CHARACTER_VLM_SERVE_MODE.
VLM_SERVE_MODE = os.environ.get("CHARACTER_VLM_SERVE_MODE", "mlx-vision")

VLM_URL      = os.environ.get("QWEN_AGENT_VLM_URL", "http://127.0.0.1:8177/v1/chat/completions")
MODELS_URL   = os.environ.get("QWEN_AGENT_VLM_MODELS_URL", "http://127.0.0.1:8177/v1/models")
# Model id sent to the VLM. "auto" (the default) resolves to the single loaded model the
# server reports -- so mlx_vlm.server, which has no served-name alias and reports the
# model by its path, works without a matching hardcoded name.
VLM_MODEL    = os.environ.get("QWEN_AGENT_VLM_MODEL", "auto")
WIDTH, HEIGHT = 1024, 640
STYLE = "photorealistic live-action film still, natural light"
SHOTS = [
    "extreme wide shot",
    "wide shot",
    "medium shot",
    "medium close-up",
    "close-up",
    "extreme close-up",
]

VARIANTS = [
    # (shot, pose, setting)
    ("close-up",        "facing the camera with a neutral expression",        "a studio with a plain grey backdrop"),
    ("close-up",        "in three-quarter view looking to the left",          "a studio with a plain grey backdrop"),
    ("close-up",        "in profile facing right",                            "a softly lit interior room"),
    ("close-up",        "looking slightly upward",                            "an overcast outdoor setting"),
    ("medium close-up", "looking back over one shoulder",                     "a city street"),
    ("medium close-up", "smiling slightly",                                   "a sunlit park"),
    ("medium close-up", "with a serious expression",                          "a dim interior room"),
    ("medium close-up", "in three-quarter view looking to the right",         "a forest"),
    ("medium shot",     "standing with arms relaxed",                         "a studio with a plain grey backdrop"),
    ("medium shot",     "walking toward the camera",                          "a city street"),
    ("medium shot",     "seen from behind, glancing back",                    "a forest trail"),
    ("medium shot",     "sitting on a wooden bench",                          "a park"),
    ("medium shot",     "kneeling on one knee",                               "a forest clearing"),
    ("medium shot",     "gesturing with one hand while speaking",             "an interior room"),
    ("medium shot",     "leaning against a wall",                             "a narrow alley"),
    ("medium shot",     "crouching low",                                      "a rocky hillside"),
    ("medium shot",     "reaching toward something out of frame",             "a wooden interior"),
    ("medium shot",     "turning to look to the side",                        "a stone courtyard"),
    ("wide shot",       "standing still",                                     "an open field"),
    ("wide shot",       "walking away from the camera",                       "a forest trail"),
    ("wide shot",       "running",                                            "a beach"),
    ("wide shot",       "standing on stone steps",                            "a stone courtyard"),
    ("wide shot",       "sitting on the ground",                              "a grassy hillside"),
    ("wide shot",       "walking from left to right",                         "a city street"),
]

DESCRIBE_PROMPT = (
    'Describe the main character in this image for an image generator that must redraw the same '
    'person recognisably across many different poses and places. Reply with only a JSON object with '
    'two keys. '
    '"class_noun": one lowercase word for what they are (for example woman, man, girl, boy, person). '
    '"descriptor": one noun phrase of 25 to 55 words that starts with "a" or "an" and captures only '
    "the character's persistent identity -- the traits that stay the same wherever they appear: "
    'apparent age in approximate years (for example late thirties or mid-forties), staying true to how '
    'old the person looks even if makeup makes them look younger; apparent ethnicity when it is '
    'visible, build, skin tone; hair colour, length '
    'and style with any ornaments; distinctive facial features and markings such as scars, moles or '
    'freckles; any makeup or face paint and its colours, for example foundation, lip colour, eye and '
    'brow styling; the clothing, fabrics, patterns and accessories they would wear anywhere; and a '
    'few words on their habitual bearing or expression, for example serene and composed, stern, or '
    'warm. Leave out anything that belongs to this one situation rather than to the person: the '
    'specific pose or action, footwear, gear or props that are visible only because of what they are '
    'doing here (for example riding boots while riding, or a tool they are using), anything they are '
    'holding, and any animal or vehicle. Do not mention the background, the camera, the lighting or '
    'the image style.'
)

DESCRIBE_ATTEMPTS = 3
# A too-long descriptor is shortened by a text-only request: re-describing from the image with
# a word limit kept overshooting (88 and 124 words on the fubohockey seed), shortening did not.
DESCRIBE_SHORTEN = (
    'Shorten this character description to one noun phrase of 30 to 50 words that starts with '
    '"a" or "an". Keep apparent age, build, skin tone, hair, distinctive facial features and the '
    'clothing with its colours; drop repetition and the least distinctive details; use commas, '
    'not semicolons, and no full sentences. Reply with only a JSON object with two keys: '
    '"class_noun": "%s", and "descriptor": the shortened phrase.\n\nDescription: %s'
)
DESCRIBE_RETRY = (
    'Your previous reply was rejected: %s. Previous reply: %s\n'
    'Reply again with only the JSON object. Keep "descriptor" one noun phrase of 25 to 55 words '
    'starting with "a" or "an": keep the most distinctive identity traits, merge or drop the '
    'rest, and use commas, not semicolons.'
)

FACE_PROMPT = (
    'Reply with only a JSON object with one key. "face_box": the bounding box of the main '
    "character's face, from the top of the forehead to the chin and from ear to ear, as "
    '[x1, y1, x2, y2] in coordinates from 0 to 1000, where 0,0 is the top-left corner of the image '
    'and 1000,1000 is the bottom-right corner; or null if no face is visible.'
)

CHECK_PROMPT = (
    'The first image shows the reference character. The second image is a candidate picture. '
    'Reply with only a JSON object with four keys. '
    '"identity_score": an integer from 1 to 10 for how clearly the candidate shows the same character '
    'as the reference (face, hair, clothing and apparent age), where 10 is unmistakably the same and 1 '
    'is a different '
    'person. Compare the clothing closely: different garment colours, numbers or logos, or a missing '
    'item, instrument or piece of equipment the reference carries, mean at most 5. '
    '"shot": exactly one of extreme wide shot, wide shot, medium shot, medium close-up, close-up, '
    'extreme close-up, describing the candidate. '
    '"pose": at most 12 words describing the candidate\'s pose or action, without pronouns. '
    '"setting": at most 8 words naming the candidate\'s surroundings.'
)

# Seed-image datasets (docs/superpowers/specs/2026-10-21-character-seed-edit-design.md): every
# VARIANT is an instruction edit of the seed itself, so identity and carried equipment come
# from its pixels rather than from a text description.
EDIT_MODEL = "Qwen/Qwen-Image-Edit-2511"
EDIT_LORA_REPO = "lightx2v/Qwen-Image-Edit-2511-Lightning"
EDIT_LORA_FILE = "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors"
EDIT_STEPS = 8
EDIT_TRUE_CFG = 1.0
EDIT_PROMPT = (
    "Show this exact same person: keep their face, hair, clothing, colours, logos, accessories "
    "and anything they carry identical. Re-shoot them as a %s, %s, in %s. Change the camera "
    "angle, pose and background to match; the body position must clearly differ from the "
    "original photo. Photorealistic live-action film still, natural light."
)
# VARIANTS numbers edited first and shown for review: every shot size, a profile, walking,
# sitting and a wide action shot.
EDIT_PREVIEW = (1, 3, 8, 10, 12, 21)
EDIT_REVIEW_PROMPT = ("Review the preview stills in %s. Enter to edit the remaining %d, Ctrl-C to "
                      "abort: ")
EDIT_MIN_AVAIL_GIB = 64.0
EDIT_CHILD_TIMEOUT_S = 7200

CHECK_ATTEMPTS = 3
CHECK_RETRY = (
    'Your previous reply was rejected: %s. Previous reply: %s\n'
    'Reply again with only the JSON object: "shot" exactly one of the listed shot names, "pose" '
    'at most 12 words and "setting" at most 8 words.'
)
# Shot names the scorer uses that mean one of SHOTS.
SHOT_ALIASES = {"full shot": "wide shot", "long shot": "wide shot", "full-length shot": "wide shot",
                "closeup": "close-up", "close up": "close-up"}

FACE_MIN_HEIGHT = 0.15
CREATE_MIN_FREE_GIB = 2.0
TRAIN_MIN_FREE_GIB_PER_KIND = 8.0
TRAIN_MIN_AVAIL_GIB = 30.0
GENERATE_MIN_AVAIL_GIB = 20.0
VLM_WAIT_S = 600
AVAIL_WAIT_S = 600

TRAIN_MODEL_DIR = os.path.join(SKILL.LTX2_MLX_DIR, "models", "ltx-2.3-mlx-q8-dev")
TEST_MODEL_DIR = os.path.join(SKILL.LTX2_MLX_DIR, "models", "ltx-2.3-mlx-q8")
VIDEO_RANK = 32
VIDEO_STEPS = 1000
VIDEO_FINAL_CKPT = "lora_weights_step_01000.safetensors"
STILLS_RANK = 16
STILLS_TARGET_STEPS = 672
STILLS_MAX_RESOLUTION = 512
MFLUX_TRAIN = os.environ.get("CHARACTER_MFLUX_TRAIN",
                             os.path.expanduser("~/mflux/.venv/bin/mflux-train"))
MFLUX_HF_HOME = os.environ.get("Z_IMAGE_HF_HOME", os.path.expanduser("~/hf_home"))

PREPROCESS_TIMEOUT_S = 1800
VIDEO_TRAIN_TIMEOUT_S = 14400
STILLS_TRAIN_TIMEOUT_S = 10800
TEST_RENDER_TIMEOUT_S = 1800
ZIMAGE_CHILD_TIMEOUT_S = 3600

TEST_SEED = 42


class DatasetError(Exception):
    """A dataset, training or safety-gate failure; printed after "Error: "."""


# ---------------------------------------------------------------------------
# Pure helpers (copied verbatim from make_dataset_seed.py)
# ---------------------------------------------------------------------------

def extract_json(text):
    """Parse a JSON dict from model output; raise ValueError on failure."""
    text = text.strip()
    fence_match = re.search(r'```(?:json)?\s*(.*?)```', text, re.DOTALL)
    if fence_match:
        raw = fence_match.group(1).strip()
    else:
        idx = text.find("{")
        if idx == -1:
            raise ValueError("no JSON object found in text")
        raw = text[idx:]
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw)
    except json.JSONDecodeError as e:
        raise ValueError("JSON decode error: %s" % e)
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object, got %s" % type(obj).__name__)
    return obj


def validate_description(d):
    """Validate describe-phase response dict; return (class_noun, descriptor)."""
    if "class_noun" not in d:
        raise ValueError("missing key: class_noun")
    if "descriptor" not in d:
        raise ValueError("missing key: descriptor")
    class_noun = d["class_noun"]
    if not isinstance(class_noun, str):
        raise ValueError("class_noun must be a string")
    class_noun = class_noun.lower().strip()
    if not re.match(r'^[a-z]+$', class_noun):
        raise ValueError("class_noun must match ^[a-z]+$, got %r" % class_noun)
    if not (3 <= len(class_noun) <= 12):
        raise ValueError("class_noun length must be 3-12, got %d" % len(class_noun))
    descriptor = d["descriptor"]
    if not isinstance(descriptor, str):
        raise ValueError("descriptor must be a string")
    descriptor = descriptor.strip()
    if descriptor.endswith("."):
        descriptor = descriptor[:-1].strip()
    words = descriptor.split()
    if not (8 <= len(words) <= 70):
        raise ValueError("descriptor word count must be 8-70, got %d" % len(words))
    # Normalise first letter to lowercase
    if descriptor and descriptor[0].isupper():
        descriptor = descriptor[0].lower() + descriptor[1:]
    if not re.match(r'^(a |an )', descriptor, re.IGNORECASE):
        raise ValueError("descriptor must start with 'a ' or 'an ', got %r" % descriptor[:30])
    return class_noun, descriptor


def validate_check(d):
    """Validate check-phase response dict; return normalised dict."""
    if "identity_score" not in d:
        raise ValueError("missing key: identity_score")
    score = d["identity_score"]
    if isinstance(score, bool):
        raise ValueError("identity_score must be int, not bool")
    if not isinstance(score, int):
        raise ValueError("identity_score must be int, got %s" % type(score).__name__)
    if not (1 <= score <= 10):
        raise ValueError("identity_score must be 1-10, got %d" % score)
    if "shot" not in d:
        raise ValueError("missing key: shot")
    shot = d["shot"]
    if not isinstance(shot, str):
        raise ValueError("shot must be a string")
    shot = shot.lower().strip()
    shot = SHOT_ALIASES.get(shot, shot)
    if shot not in SHOTS:
        raise ValueError("shot %r not in SHOTS" % shot)
    if "pose" not in d:
        raise ValueError("missing key: pose")
    pose = d["pose"]
    if not isinstance(pose, str):
        raise ValueError("pose must be a string")
    pose = pose.strip()
    if pose.endswith("."):
        pose = pose[:-1].strip()
    pose_words = pose.split()
    if not (1 <= len(pose_words) <= 12):
        raise ValueError("pose word count must be 1-12, got %d" % len(pose_words))
    if "setting" not in d:
        raise ValueError("missing key: setting")
    setting = d["setting"]
    if not isinstance(setting, str):
        raise ValueError("setting must be a string")
    setting = setting.strip()
    if setting.endswith("."):
        setting = setting[:-1].strip()
    if setting.lower().startswith("in "):
        setting = setting[3:].strip()
    setting_words = setting.split()
    if not (1 <= len(setting_words) <= 8):
        raise ValueError("setting word count must be 1-8, got %d" % len(setting_words))
    return {
        "identity_score": score,
        "shot": shot,
        "pose": pose,
        "setting": setting,
    }


def gen_prompt(shot, pose, setting, descriptor):
    """Build an image-generation prompt."""
    shot_cap = shot[0].upper() + shot[1:]
    return "%s of %s, %s, in %s. %s." % (shot_cap, descriptor, pose, setting, STYLE)


def edit_prompt(shot, pose, setting):
    """Build the instruction that re-poses the seed image for one VARIANT."""
    return EDIT_PROMPT % (shot, pose, setting)


def caption(trigger, class_noun, check):
    """Build a training caption string. Empty check fields (an unparseable check of the
    always-kept reference still) are left out rather than written as blanks."""
    parts = ["%s %s" % (trigger, class_noun)]
    parts += [check[k] for k in ("shot", "pose") if check[k]]
    if check["setting"]:
        parts.append("in %s" % check["setting"])
    return "%s, %s." % (", ".join(parts), STYLE)


def image_data_url(path, max_side=768):
    """Return a data URL for the image at path, scaled so max side <= max_side."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return "data:image/jpeg;base64," + b64


def vlm_call(content_parts, max_tokens=600):
    """POST to the VLM and return the reply text; raise RuntimeError on failure."""
    payload = json.dumps({
        "model": resolve_vlm_model(),
        "messages": [{"role": "user", "content": content_parts}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": False},
    }).encode()
    req = urllib.request.Request(
        VLM_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %d from VLM: %s" % (e.code, e.read().decode(errors="replace")))
    except Exception as e:
        raise RuntimeError("VLM request failed: %s" % e)
    try:
        return body["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise RuntimeError("unexpected VLM response shape: %s" % e)


def verify_ffprobe(mp4):
    """Check that mp4 has exactly 1 frame via ffprobe; raise DatasetError on failure."""
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-count_frames", "-show_entries", "stream=nb_read_frames",
         "-of", "default=nokey=1:noprint_wrappers=1", mp4],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise DatasetError("ffprobe failed for %s: %s" % (mp4, result.stderr.strip()))
    nb = result.stdout.strip()
    if nb != "1":
        raise DatasetError("ffprobe: expected 1 frame in %s, got %r" % (mp4, nb))


def validate_face(d):
    """Face height as a fraction of the image height, or None when no face is visible.
    Raises ValueError on any malformed reply (spec 4.5)."""
    if "face_box" not in d:
        raise ValueError("missing key: face_box")
    box = d["face_box"]
    if box is None:
        return None
    if (not isinstance(box, list) or len(box) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in box)):
        raise ValueError("face_box must be null or a list of 4 numbers, got %r" % (box,))
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= 1000 and 0 <= y1 < y2 <= 1000):
        raise ValueError("face_box must satisfy 0 <= x1 < x2 <= 1000 and 0 <= y1 < y2 <= 1000, "
                         "got %r" % (box,))
    return (y2 - y1) / 1000.0


def trigger_test_prompt(trigger, class_noun):
    return "%s %s, medium shot, standing and facing the camera, %s." % (trigger, class_noun, STYLE)


# ---------------------------------------------------------------------------
# Safety gates and process helpers (spec 4.8, 4.12)
# ---------------------------------------------------------------------------

_STATE_RE = re.compile(r"^\s*state:\s*(.+?)\s*$")


_resolved_vlm_model = None


def _served_models():
    """The raw model dicts the VLM server reports at MODELS_URL."""
    req = urllib.request.Request(MODELS_URL, method="GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())["data"]


def _served_model_ids():
    return [m["id"] for m in _served_models()]


def resolve_vlm_model():
    """The model id to send to the VLM: VLM_MODEL, or when it is 'auto' the single
    *loaded* model the server reports (mlx_vlm.server lists every cached model and
    flags the active one with "loaded": true). Cached. Raises RuntimeError if auto
    and the server reports other than exactly one loaded model."""
    global _resolved_vlm_model
    if VLM_MODEL != "auto":
        return VLM_MODEL
    if _resolved_vlm_model is None:
        models = _served_models()
        loaded = [m["id"] for m in models if m.get("loaded")]
        ids = loaded if loaded else [m["id"] for m in models]
        if len(ids) != 1:
            raise RuntimeError("QWEN_AGENT_VLM_MODEL=auto needs exactly one loaded model at "
                               "%s, got %r" % (MODELS_URL, ids))
        _resolved_vlm_model = ids[0]
    return _resolved_vlm_model


def vlm_ready():
    try:
        return resolve_vlm_model() in _served_model_ids()
    except Exception:
        return False


def story_server(cmd):
    """Run bin/story-server CMD, print the last 5 lines of its output, return its exit code."""
    result = subprocess.run([STORY_SERVER, cmd], capture_output=True, text=True)
    tail_lines = (result.stdout + result.stderr).strip().splitlines()
    for line in tail_lines[-5:]:
        print(line)
    return result.returncode


def restore_story_server(wait=False):
    """Start the vision server through bin/story-server-restore (clean-stop spec S1; VLM lifecycle
    spec VRS3: the server's parent is launchd, so no kill sweep reaches it). Without wait it returns
    at once; with wait it waits for the start. Returns the restore's exit code (1 on an error)."""
    argv = [os.path.join(WS, "bin", "story-server-restore"), VLM_SERVE_MODE] + (["--wait"] if wait else [])
    try:
        return subprocess.run(argv, timeout=None if wait else 60).returncode
    except (OSError, subprocess.SubprocessError) as e:
        print("warning: story-server-restore failed: %s; run bin/story-server %s"
              % (e, VLM_SERVE_MODE), file=sys.stderr)
        return 1


def story_server_state():
    """The value of bin/story-server status's "state:" line (SERVING <mode>, FOREIGN pid N,
    LOADING <mode> or STOPPED), or "UNKNOWN" on any failure, which callers treat as not
    stopped (fail closed)."""
    try:
        proc = subprocess.run([STORY_SERVER, "status"], capture_output=True, text=True,
                              timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "UNKNOWN"
    if proc.returncode != 0:
        return "UNKNOWN"
    for line in proc.stdout.splitlines():
        match = _STATE_RE.match(line)
        if match:
            return match.group(1)
    return "UNKNOWN"


def wait_for_vlm(timeout_s):
    deadline = time.monotonic() + timeout_s
    while True:
        if vlm_ready():
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(10)


def wait_for_avail(min_gib, timeout_s):
    deadline = time.monotonic() + timeout_s
    while psutil.virtual_memory().available < min_gib * 2 ** 30:
        if time.monotonic() > deadline:
            return False
        time.sleep(5)
    return True


def busy_process():
    """(pid, first 120 characters of its command line) for the first render, training,
    Z-Image or Qwen-Image-Edit, Seeds or Qwen edit (seed_edit_mflux_child.py) process found, else
    None. Fail-closed by design (spec 4.12, G17)."""
    skip = {os.getpid(), os.getppid()}
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            pid = proc.info["pid"]
            cmdline = proc.info["cmdline"] or []
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if pid in skip:
            continue
        joined = " ".join(cmdline)
        seed_tool = (any(a == "bin/seed-edit" or a.endswith("/bin/seed-edit") for a in cmdline)
                     and "--probe" not in cmdline)
        if (("ltx-2-mlx" in joined
             and any(t in cmdline for t in ("generate", "train", "preprocess")))
                or seed_tool
                or any(marker in joined for marker in (
                    "mflux-train", "bin/ltx-movie", "bin/ltx-mlx-render",
                    "bin/ltx-story-images", "character_dataset.py zimage",
                    "character_dataset.py qwenedit", "seed_edit_mflux_child.py"))):
            return pid, joined[:120]
    return None


def free_gib(path):
    path = os.path.abspath(path)
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return shutil.disk_usage(path).free / 2 ** 30


def _lock_holder(path):
    try:
        with open(path, encoding="utf-8") as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        return pid
    return pid


@contextlib.contextmanager
def library_lock():
    """Hold <library>/.lock (holding our pid) for the duration of the block. A lock held by
    a live pid raises DatasetError; a dead or unreadable one is removed and retried once."""
    lib = character_lib.library_dir()
    os.makedirs(lib, exist_ok=True)
    path = os.path.join(lib, character_lib.LOCK_NAME)
    for attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            holder = _lock_holder(path)
            if holder is not None:
                raise DatasetError("another bin/character create/train is running (pid %d); "
                                   "run one at a time" % holder)
            if attempt == 1:
                raise DatasetError("could not acquire the library lock %s" % path)
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)
            continue
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
        break
    try:
        yield path
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


def run_logged(cmd, log_path, cwd, env, timeout_s):
    """Run cmd with stdout+stderr merged, streaming every line to sys.stdout and to log_path
    (appended). A watchdog SIGKILLs the whole process group after timeout_s. Returns the
    exit code, or -9 after a timeout kill."""
    print("Running: %s" % shlex.join(cmd))
    print("log: %s" % log_path)
    sys.stdout.flush()
    timed_out = [False]
    with open(log_path, "a") as logf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1,
                                start_new_session=True)

        def _kill_group():
            timed_out[0] = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                pass

        timer = threading.Timer(timeout_s, _kill_group)
        timer.daemon = True
        timer.start()
        try:
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                logf.write(line)
                logf.flush()
            proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
    return -9 if timed_out[0] else proc.returncode


def step_log_path(char_dir, step):
    logs = os.path.join(char_dir, "logs")
    os.makedirs(logs, exist_ok=True)
    return os.path.join(logs, "%s-%s.log" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), step))


def _error(message):
    print("Error: %s" % message, file=sys.stderr)
    return 2


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# VLM analysis (spec 4.4 helpers, 4.5)
# ---------------------------------------------------------------------------

def face_box(seed_path):
    """The main character's face box [x1, y1, x2, y2] (0-1000 coordinates), or None when no
    face is visible."""
    content_parts = [{"type": "text", "text": FACE_PROMPT},
                     {"type": "image_url", "image_url": {"url": image_data_url(seed_path)}}]
    reply, error = None, None
    for _attempt in range(2):
        reply = vlm_call(content_parts)
        try:
            d = extract_json(reply)
            validate_face(d)
            return d["face_box"]
        except ValueError as e:
            error = e
    raise DatasetError("face check failed: %s; last reply: %r" % (error, reply))


def seed_still(img, box):
    """The seed cropped to WIDTHxHEIGHT for char_00 (the reference still): centred on the face
    box with the face centre 40% down the frame, so a portrait seed keeps the head; without a
    box, horizontally centred and a quarter of the way down."""
    w, h = img.size
    cx, cy = (0.5, 0.25) if box is None else ((box[0] + box[2]) / 2000.0,
                                               (box[1] + box[3]) / 2000.0)
    if w * HEIGHT > h * WIDTH:  # wider than the target: crop the width
        crop_w = h * WIDTH / float(HEIGHT)
        centering = (min(max((cx * w - crop_w / 2) / (w - crop_w), 0.0), 1.0), 0.5)
    elif w * HEIGHT < h * WIDTH:  # taller: crop the height
        crop_h = w * HEIGHT / float(WIDTH)
        centering = (0.5, min(max((cy * h - 0.4 * crop_h) / (h - crop_h), 0.0), 1.0))
    else:
        centering = (0.5, 0.5)
    return ImageOps.fit(img.convert("RGB"), (WIDTH, HEIGHT), Image.LANCZOS, centering=centering)


def describe(seed_path):
    """(class_noun, descriptor, raw reply) for the seed image's main character."""
    content_parts = [{"type": "text", "text": DESCRIBE_PROMPT},
                     {"type": "image_url", "image_url": {"url": image_data_url(seed_path)}}]
    reply, error, too_long = None, None, None
    for _attempt in range(DESCRIBE_ATTEMPTS):
        # The call is at temperature 0, so a bare retry repeats the same reply: a too-long
        # descriptor is sent back to be shortened, any other rejection is quoted in the retry.
        if too_long is not None:
            parts = [{"type": "text", "text": DESCRIBE_SHORTEN % too_long}]
        elif error is not None:
            parts = content_parts + [{"type": "text", "text": DESCRIBE_RETRY % (error, reply)}]
        else:
            parts = content_parts
        reply = vlm_call(parts)
        too_long = None
        try:
            d = extract_json(reply)
            text, noun = d.get("descriptor"), d.get("class_noun")
            if isinstance(text, str) and len(text.split()) > 70:
                too_long = (noun.lower().strip() if isinstance(noun, str) and noun.strip()
                            else "person", text.strip())
            class_noun, descriptor = validate_description(d)
            character_lib.validate_descriptor(descriptor)
            return class_noun, descriptor, reply
        except (ValueError, character_lib.CharacterError) as e:
            error = e
    raise DatasetError("describe failed: %s; last reply: %r" % (error, reply))


def score_still(ref_path, cand_path):
    """(normalized check dict, None), or the zero-score dict and an "unparseable: ..." reason
    after CHECK_ATTEMPTS unparseable replies. A RuntimeError from the VLM call propagates."""
    content_parts = [{"type": "text", "text": CHECK_PROMPT},
                     {"type": "image_url", "image_url": {"url": image_data_url(ref_path)}},
                     {"type": "image_url", "image_url": {"url": image_data_url(cand_path)}}]
    reply, error = None, None
    for _attempt in range(CHECK_ATTEMPTS):
        # At temperature 0 a bare retry repeats the rejected reply, so each retry carries it.
        parts = content_parts if error is None else content_parts + [
            {"type": "text", "text": CHECK_RETRY % (error, reply)}]
        reply = vlm_call(parts)
        try:
            return validate_check(extract_json(reply)), None
        except ValueError as e:
            error = e
    return ({"identity_score": 0, "shot": "", "pose": "", "setting": ""},
            "unparseable: %s" % error)


# ---------------------------------------------------------------------------
# Dataset building: create (spec 4.4, 4.6, 4.7)
# ---------------------------------------------------------------------------

def wrap_still(png, mp4):
    """Wrap one still into a 1-frame h264 mp4 (the make_dataset_seed.py ffmpeg argv)."""
    try:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-y",
             "-loop", "1", "-i", png,
             "-frames:v", "1", "-r", "24",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", mp4],
            check=True,
        )
    except subprocess.CalledProcessError as e:
        raise DatasetError("ffmpeg failed to wrap %s into %s (exit %d)" % (png, mp4, e.returncode))
    except OSError as e:
        raise DatasetError("ffmpeg could not be run to wrap %s: %s" % (png, e))


def _write_sheet(cells, stills_dir, out_path):
    """cells: (n, label, flagged) per thumbnail; a flagged cell gets a red outline."""
    cols, tw, th, lh = 5, 256, 160, 20
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + lh)), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    for k, (n, label, flagged) in enumerate(cells):
        x, y = (k % cols) * tw, (k // cols) * (th + lh)
        path = os.path.join(stills_dir, "char_%02d.png" % n)
        if os.path.isfile(path):
            with Image.open(path) as img:
                sheet.paste(img.convert("RGB").resize((tw, th), Image.LANCZOS), (x, y))
        if flagged:
            draw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(255, 0, 0), width=4)
        draw.text((x + 4, y + th + 3), label, fill=(255, 255, 255))
    sheet.save(out_path, format="JPEG", quality=90)


def write_contact_sheet(items, stills_dir, out_path):
    _write_sheet([(item["n"], "%02d  score %d  %s"
                   % (item["n"], item["identity_score"], "kept" if item["kept"] else "DROPPED"),
                   not item["kept"]) for item in items], stills_dir, out_path)


def write_preview_sheet(entries, stills_dir, out_path):
    """The unscored sheet of the edited preview stills (seed-edit spec E4); a still the
    content screen blocked is outlined and labelled BLOCKED."""
    cells = []
    for entry in entries:
        missing = not os.path.isfile(os.path.join(stills_dir, "char_%02d.png" % entry["n"]))
        cells.append((entry["n"], "%02d  %s%s" % (entry["n"], entry["shot"],
                                                  "  BLOCKED" if missing else ""), missing))
    _write_sheet(cells, stills_dir, out_path)


def edit_plan():
    """The seed-edit plan (excluding the seed copy char_00): one entry per VARIANT,
    {n, shot, pose, setting, prompt}, the EDIT_PREVIEW stills first, then the rest in
    VARIANTS order."""
    entries = [{"n": i, "shot": shot, "pose": pose, "setting": setting,
                "prompt": edit_prompt(shot, pose, setting)}
               for i, (shot, pose, setting) in enumerate(VARIANTS, 1)]
    return ([e for e in entries if e["n"] in EDIT_PREVIEW]
            + [e for e in entries if e["n"] not in EDIT_PREVIEW])


def edit_models_missing():
    """The Hugging Face repo ids among EDIT_MODEL and EDIT_LORA_REPO/EDIT_LORA_FILE that are
    not in the local cache (seed-edit spec E7); [] when both are there."""
    from huggingface_hub import hf_hub_download, snapshot_download
    missing = []
    try:
        snapshot_download(EDIT_MODEL, local_files_only=True)
    except Exception:
        missing.append(EDIT_MODEL)
    try:
        hf_hub_download(EDIT_LORA_REPO, EDIT_LORA_FILE, local_files_only=True)
    except Exception:
        missing.append("%s %s" % (EDIT_LORA_REPO, EDIT_LORA_FILE))
    return missing


def edit_selection_problem(model_id, loras):
    """None when a registry edit selection other than qwen2511-bf16 is installed and fits this host's
    memory, else the reason (qwen edit models spec QE34). qwen2511-bf16 stays checked by
    edit_models_missing. Called through this module so a test fake applies to bin/location too."""
    return qwen_edit.selection_problem(model_id, loras)


# Two-source dataset mode (opt-in via the CHARACTER_TWO_SOURCE env var; survives
# --regenerate, which rebuilds from character.json). Instead of 24 independent
# text2img VARIANTS -- where identity drifts shot to shot -- it generates a few
# text2img POSE ANCHORS (text2img is what actually realizes a pose) and then
# img2img each anchor across settings (img2img pixel-anchors identity and fine
# detail while varying the background). Validated to give pose-diverse,
# identity-consistent stills that single-seed img2img cannot. The default path
# (VARIANTS) is unchanged when the env var is unset.
TWO_SOURCE_ENV = "CHARACTER_TWO_SOURCE"
TWO_SOURCE_ANCHORS = [
    ("close-up",        "facing the camera with a neutral expression"),
    ("close-up",        "in three-quarter view looking to the left"),
    ("close-up",        "in profile facing right"),
    ("medium close-up", "looking slightly upward"),
    ("medium shot",     "standing with arms relaxed"),
]
TWO_SOURCE_ANCHOR_SETTING = "a studio with a plain grey backdrop"
TWO_SOURCE_SETTINGS = ["a dim interior room", "an overcast outdoor setting", "a stone courtyard"]
TWO_SOURCE_STRENGTH = 0.6


def two_source_enabled():
    return os.environ.get(TWO_SOURCE_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def _dataset_plan(descriptor):
    """The per-still plan (excluding the seed copy char_00). Each entry is
    {n, shot, pose, setting, prompt, anchor_n, strength}; anchor_n is None for a
    text2img still, else the n of the anchor this img2img still is built from, at
    `strength`. Default: the 24 text2img VARIANTS. Two-source (CHARACTER_TWO_SOURCE):
    each anchor is one text2img still followed by an img2img still per setting."""
    plan = []
    if two_source_enabled():
        n = 0
        for shot, pose in TWO_SOURCE_ANCHORS:
            n += 1
            anchor_n = n
            plan.append({"n": n, "shot": shot, "pose": pose, "setting": TWO_SOURCE_ANCHOR_SETTING,
                         "prompt": gen_prompt(shot, pose, TWO_SOURCE_ANCHOR_SETTING, descriptor),
                         "anchor_n": None, "strength": None})
            for setting in TWO_SOURCE_SETTINGS:
                n += 1
                plan.append({"n": n, "shot": shot, "pose": pose, "setting": setting,
                             "prompt": gen_prompt(shot, pose, setting, descriptor),
                             "anchor_n": anchor_n, "strength": TWO_SOURCE_STRENGTH})
    else:
        for i, (shot, pose, setting) in enumerate(VARIANTS, 1):
            plan.append({"n": i, "shot": shot, "pose": pose, "setting": setting,
                         "prompt": gen_prompt(shot, pose, setting, descriptor),
                         "anchor_n": None, "strength": None})
    return plan


# Qwen descriptor datasets (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, 2.7): a
# descriptor character whose character.json has an edit key gets its reference still char_01 from Qwen-Image-2.1
# text-to-image (VARIANTS[0], the character seed, then up to 2 derived seeds) and char_02..char_24 as Qwen edits of
# char_01 (edit_plan without n 1), scored against char_01.
REFERENCE_ATTEMPTS = 3
TEXT_SKILL = "character_qwen_text"      # content_safety's skill label of the reference still

# Reference images (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md, 3.5).
REFS_DIR = "references"
CHARACTER_REFS_USE_ONE = (". Show it on or with this person exactly as it is named: worn, carried, or as part of how "
                          "they look.")
CHARACTER_REFS_USE_MANY = (". Show each of them on or with this person exactly as it is named: worn, carried, or as "
                           "part of how they look.")
REFS_REGENERATE_ERROR = ("--regenerate takes no --extra-ref: a character keeps the reference images it was created "
                         "with (the references key of character.json); create a new character for other reference "
                         "images")
REFS_ZIMAGE_ERROR = ("--extra-ref needs a Qwen edit model: give --seed-image (any --qwen-model but qwen2511-q4), or "
                     "--descriptor with --qwen-model qwen21-q4, qwen21-q8 or qwen21-bf16; the Z-Image engine takes no "
                     "reference images")


def reference_seed(seed, attempt):
    """The seed of char_01 attempt `attempt` (1-based) on the Qwen descriptor path: the character seed first, then
    derived from it (the location_dataset.topup_seed pattern), in 0..SEED_MAX."""
    if attempt == 1:
        return seed
    digest = hashlib.sha256(("character-reference:%d:%d" % (seed, attempt)).encode("ascii"))
    return int(digest.hexdigest()[:8], 16) & SEED_MAX


def reference_prompt(descriptor):
    """The text-to-image prompt of char_01: gen_prompt of VARIANTS[0] (a close-up facing the camera in a grey
    studio), the descriptor dataset's still 1 prompt."""
    shot, pose, setting = VARIANTS[0]
    return gen_prompt(shot, pose, setting, descriptor)


def refs_prompt(prompt, refs, first):
    """prompt, one space, the reference sentence (numbered from first + 1) and its ending when refs (character.json
    references items) is non-empty; prompt itself otherwise (reference images spec 3.0 Decision 3)."""
    if not refs:
        return prompt
    return "%s %s%s" % (prompt, qwen_edit.reference_sentence([r["caption"] for r in refs], first),
                        CHARACTER_REFS_USE_ONE if len(refs) == 1 else CHARACTER_REFS_USE_MANY)


def ref_paths(data):
    """The absolute paths of a character's reference images, in order ([] without the references key)."""
    char_dir = character_lib.character_dir(data["name"])
    return [os.path.join(char_dir, r["file"]) for r in data.get("references") or []]


def resolve_extra_refs(values):
    """(refs, None) or (None, error) for bin/character create's --extra-ref values: one {"path", "caption",
    "sha256"} per value, in order (sha256 of the file bytes)."""
    import ltx_image_fit
    if len(values) > qwen_edit.lib.EXTRA_REFS_MAX:
        return None, "--extra-ref is given %d times; at most 9 reference images are allowed" % len(values)
    refs, seen = [], {}
    for value in values:
        try:
            path, caption = qwen_edit.split_extra_ref(value)
        except qwen_edit.SelectionError as e:
            return None, str(e)
        try:
            ltx_image_fit.load_oriented_rgb(path)
        except Exception as e:
            return None, "--extra-ref %s: cannot read it as an image (%s: %s)" % (value, type(e).__name__, e)
        digest = _sha256(path)
        if digest in seen:
            return None, ("--extra-ref %s and %s are the same image bytes; give each reference image once"
                          % (seen[digest], value))
        seen[digest] = value
        refs.append({"path": os.path.abspath(path), "caption": caption, "sha256": digest})
    return refs, None


def _refs_line(items):
    """The printed list of reference images: references/ref_01.png ("caption"); references/ref_02.png (no caption)."""
    return "; ".join('%s ("%s")' % (r["file"], r["caption"]) if r["caption"] else "%s (no caption)" % r["file"]
                     for r in items)


def _with_story_server_stopped(min_gib, work):
    """Stop the story server, wait for min_gib available, run work(), and restore the server in a finally: detached
    after an interrupt, else with --wait and a wait for the VLM. This was _build_dataset's inline block (engine spec
    2.7.4); location_dataset._with_story_server_stopped is its copy."""
    interrupted = False
    rc = story_server("stop")
    if rc != 0:
        print("warning: story-server stop returned %d" % rc, file=sys.stderr)
    try:
        if not wait_for_avail(min_gib, AVAIL_WAIT_S):
            raise DatasetError("timed out waiting for %d GiB available memory after stopping the "
                               "story server" % min_gib)
        work()
    except (KeyboardInterrupt, EOFError):
        interrupted = True
        raise
    finally:
        if interrupted:
            # Stopping (Ctrl-C, kill, movie-ui Cancel): restore detached and return at once, so
            # the job exits inside the cancel grace and its kill sweep cannot reach the server.
            restore_story_server()
        else:
            rc = restore_story_server(wait=True)
            if rc != 0:
                print("warning: story-server-restore %s --wait returned %d" % (VLM_SERVE_MODE, rc),
                      file=sys.stderr)
            if not wait_for_vlm(VLM_WAIT_S):
                raise DatasetError("timed out waiting for the vision server to come back")


def _qwen_reference(data, char_dir, stills_dir, json_path):
    """Make char_01 of a Qwen descriptor dataset (engine spec 2.7.5): up to REFERENCE_ATTEMPTS Qwen text-to-image
    jobs, each with the story server stopped, each kept only when its file exists (not blocked) and its VLM self-check
    scores at least MIN_SCORE. Returns the attempt records; raises DatasetError after the last failure."""
    edit_model, edit_loras = qwen_edit.selection_of(data["edit"])
    paths = ref_paths(data)
    floor = qwen_edit.memory_floor(edit_model, max(1, len(paths)))
    png = os.path.join(stills_dir, "char_01.png")
    prompt = refs_prompt(reference_prompt(data["descriptor"]), data.get("references") or [], 0)
    attempts = []
    for attempt in range(1, REFERENCE_ATTEMPTS + 1):
        seed = reference_seed(data["seed"], attempt)
        step = "reference" if attempt == 1 else "reference-%d" % attempt
        if paths:
            spec = {"image": paths[0], "jobs": [{"prompt": prompt, "output_path": png, "seed": seed, "width": WIDTH,
                                                 "height": HEIGHT, "images": list(paths)}],
                    "edit": {"qwen_model": edit_model, "loras": edit_loras}, "skill": TEXT_SKILL}
        else:
            spec = {"jobs": [{"prompt": prompt, "output_path": png, "seed": seed, "width": WIDTH, "height": HEIGHT}],
                    "edit": {"qwen_model": edit_model, "loras": edit_loras}, "skill": TEXT_SKILL}
        with contextlib.suppress(FileNotFoundError):
            os.remove(png)                       # a blocked job writes no file; the old one must not be scored
        if paths:
            print("=== reference: char_01 attempt %d of %d (Qwen edit of the reference images, seed %d) ==="
                  % (attempt, REFERENCE_ATTEMPTS, seed), flush=True)
            _with_story_server_stopped(floor, lambda: run_edit_child(spec, char_dir, step))
        else:
            print("=== reference: char_01 attempt %d of %d (Qwen text-to-image, seed %d) ==="
                  % (attempt, REFERENCE_ATTEMPTS, seed), flush=True)
            _with_story_server_stopped(floor, lambda: run_text_child(spec, char_dir, step))
        if os.path.isfile(png):
            check, unparseable = score_still(png, png)
            score = check["identity_score"]
            reason = None if score >= character_lib.MIN_SCORE else (unparseable or "score %d" % score)
        else:
            score, reason = None, "blocked by the content screen"
        attempts.append({"attempt": attempt, "seed": seed, "identity_score": score, "kept": reason is None,
                         "reason": reason})
        if reason is None:
            print("reference char_01 attempt %d of %d: kept (score %d)" % (attempt, REFERENCE_ATTEMPTS, score))
            return attempts
        print("reference char_01 attempt %d of %d: dropped (%s)" % (attempt, REFERENCE_ATTEMPTS, reason))
    raise DatasetError("the reference still char_01 failed all %d Qwen attempts (%s); edit the descriptor in %s and "
                       "run bin/character create %s --regenerate (add --new-seed for new seeds)"
                       % (REFERENCE_ATTEMPTS,
                          "; ".join("attempt %d: %s" % (a["attempt"], a["reason"]) for a in attempts),
                          json_path, data["name"]))


def build_dataset(data, face_height, review=False):
    """Generate, score, caption and wrap the dataset for character.json data; write
    dataset/manifest.json, dataset/contact_sheet.jpg and the updated character.json. With
    review, a seed-image dataset stops after its preview stills (seed-edit spec E4).
    Returns 0, 1 (a DatasetError or RuntimeError, printed, or an abort at the review stop;
    status stays "dataset") or 3 (fewer than MIN_KEEP stills kept)."""
    try:
        return _build_dataset(data, face_height, review)
    except (DatasetError, RuntimeError) as e:
        print("Error: %s" % e, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nError: aborted; the stills made so far are kept in %s; run bin/character create "
              "%s --regenerate to start again"
              % (os.path.join(character_lib.character_dir(data["name"]), "dataset"), data["name"]),
              file=sys.stderr)
        return 1


def _generate_edits(data, plan, char_dir, stills_dir, review, source):
    """Edit source (seed.png, or char_01 on the Qwen descriptor path) into every plan entry in a qwenedit
    child; with review, edit the EDIT_PREVIEW entries first, write dataset/preview_sheet.jpg and wait for
    Enter."""
    edit_model, edit_loras = qwen_edit.selection_of(data["edit"])
    paths = ref_paths(data)

    def spec_for(entries):
        jobs = [{"prompt": e["prompt"],
                 "output_path": os.path.join(stills_dir, "char_%02d.png" % e["n"]),
                 "seed": data["seed"], "width": WIDTH, "height": HEIGHT}
                for e in entries]
        if paths:
            for job in jobs:
                job["images"] = [source] + paths
        return {"image": source, "model": EDIT_MODEL,
                "lora_repo": EDIT_LORA_REPO, "lora_file": EDIT_LORA_FILE, "steps": EDIT_STEPS,
                "true_cfg": EDIT_TRUE_CFG, "edit": {"qwen_model": edit_model, "loras": edit_loras},
                "jobs": jobs}

    if not review:
        print("=== edit: %d stills ===" % len(plan), flush=True)
        run_edit_child(spec_for(plan), char_dir, "edit")
        return
    preview = plan[:len(EDIT_PREVIEW)]
    rest = plan[len(EDIT_PREVIEW):]
    print("=== edit preview: %d stills ===" % len(preview), flush=True)
    run_edit_child(spec_for(preview), char_dir, "edit-preview")
    sheet = os.path.join(os.path.dirname(stills_dir), "preview_sheet.jpg")
    write_preview_sheet(preview, stills_dir, sheet)
    print("preview sheet: %s" % sheet)
    input(EDIT_REVIEW_PROMPT % (sheet, len(rest)))
    print("=== edit: %d stills ===" % len(rest), flush=True)
    run_edit_child(spec_for(rest), char_dir, "edit")


def _build_dataset(data, face_height, review=False):
    name = data["name"]
    char_dir = character_lib.character_dir(name)
    json_path = character_lib.character_json_path(name)
    dataset_dir = os.path.join(char_dir, "dataset")
    stills_dir = os.path.join(dataset_dir, "stills")
    captions_dir = os.path.join(dataset_dir, "captions")
    videos_dir = os.path.join(dataset_dir, "videos")
    seed_mode = data["source"]["type"] == "seed_image"
    qwen_text = not seed_mode and "edit" in data       # engine spec 2.7.8
    if seed_mode:
        box = None
        face_json = os.path.join(char_dir, "seed_face.json")
        if os.path.isfile(face_json):
            with open(face_json, encoding="utf-8") as f:
                box = json.load(f)["face_box"]
        with Image.open(os.path.join(char_dir, "seed.png")) as img:
            seed_still(img, box).save(os.path.join(stills_dir, "char_00.png"))
        plan = edit_plan()
    elif qwen_text:
        plan = [entry for entry in edit_plan() if entry["n"] != 1]
    else:
        plan = _dataset_plan(data["descriptor"])
        jobs = []
        for entry in plan:
            job = {"prompt": entry["prompt"],
                   "output_path": os.path.join(stills_dir, "char_%02d.png" % entry["n"]),
                   "seed": data["seed"], "width": WIDTH, "height": HEIGHT}
            if entry["anchor_n"] is not None:
                # img2img from the anchor still (emitted earlier in the list, so it
                # exists on disk by the time this job runs); geometry comes from it.
                job["image"] = os.path.join(stills_dir, "char_%02d.png" % entry["anchor_n"])
                job["strength"] = entry["strength"]
            jobs.append(job)
        spec = {"jobs": jobs, "loras": None}

    refs = data.get("references") or []
    if refs and (seed_mode or qwen_text):
        plan = [dict(e, prompt=refs_prompt(e["prompt"], refs, 1)) for e in plan]

    print("=== generate ===")
    reference_attempts = None
    if qwen_text:
        reference_attempts = _qwen_reference(data, char_dir, stills_dir, json_path)

    def work():
        if qwen_text:
            _generate_edits(data, plan, char_dir, stills_dir, False, os.path.join(stills_dir, "char_01.png"))
        elif seed_mode:
            _generate_edits(data, plan, char_dir, stills_dir, review, os.path.join(char_dir, "seed.png"))
        else:
            run_zimage_child(spec, char_dir, "generate")

    _with_story_server_stopped(qwen_edit.memory_floor(data["edit"]["qwen_model"]["id"], 1 + len(refs))
                               if seed_mode or qwen_text else GENERATE_MIN_AVAIL_GIB, work)

    ref_n = 0 if seed_mode else 1
    ref_png = os.path.join(stills_dir, "char_%02d.png" % ref_n)
    if not os.path.isfile(ref_png):
        raise DatasetError("the reference still char_%02d was blocked by the content screen; edit "
                           "the descriptor in %s and run bin/character create %s --regenerate"
                           % (ref_n, json_path, name))

    print("=== score ===")
    gen_prompts = {entry["n"]: entry["prompt"] for entry in plan}
    if qwen_text:
        gen_prompts[1] = refs_prompt(reference_prompt(data["descriptor"]), refs, 0)
    score_ns = ([0] if seed_mode else [1] if qwen_text else []) + sorted(entry["n"] for entry in plan)
    items = []
    for n in score_ns:
        png = os.path.join(stills_dir, "char_%02d.png" % n)
        gen_prompt_str = gen_prompts.get(n)
        if not os.path.isfile(png):
            items.append({"n": n, "gen_prompt": gen_prompt_str, "identity_score": 0, "shot": "",
                          "pose": "", "setting": "", "kept": False,
                          "reason": "blocked by the content screen", "caption": None})
            continue
        check_result, reason = score_still(ref_png, png)
        kept = (n == ref_n) or check_result["identity_score"] >= character_lib.MIN_SCORE
        cap = None
        if kept:
            cap = caption(data["trigger"], data["class_noun"], check_result)
            with open(os.path.join(captions_dir, "char_%02d.txt" % n), "w") as f:
                f.write(cap)
            mp4 = os.path.join(videos_dir, "char_%02d.mp4" % n)
            wrap_still(png, mp4)
            verify_ffprobe(mp4)
        items.append({
            "n":              n,
            "gen_prompt":     gen_prompt_str,
            "identity_score": check_result["identity_score"],
            "shot":           check_result["shot"],
            "pose":           check_result["pose"],
            "setting":        check_result["setting"],
            "kept":           kept,
            "reason":         reason,
            "caption":        cap,
        })

    manifest = {"seed_image": data["source"].get("path"), "trigger": data["trigger"],
                "class_noun": data["class_noun"], "descriptor": data["descriptor"],
                "seed": data["seed"], "min_score": character_lib.MIN_SCORE,
                "reference": "char_%02d" % ref_n, "face_height": face_height,
                "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                              if seed_mode or qwen_text else "Z-Image")}
    if seed_mode or qwen_text:
        manifest["edit"] = data["edit"]
    if refs:
        manifest["references"] = refs
    if qwen_text:
        manifest["reference_attempts"] = reference_attempts
    manifest["items"] = items
    with open(os.path.join(dataset_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    sheet = os.path.join(dataset_dir, "contact_sheet.jpg")
    write_contact_sheet(items, stills_dir, sheet)

    kept_count = sum(1 for item in items if item["kept"])
    total = len(items)
    data["dataset"] = {"reference": "char_%02d" % ref_n, "kept": kept_count, "total": total,
                       "min_score": character_lib.MIN_SCORE, "face_height": face_height,
                       "contact_sheet": sheet}
    data["status"] = "untrained" if kept_count >= character_lib.MIN_KEEP else "dataset"
    character_lib.write_character(data)

    print("%-4s %-6s %-5s %s" % ("n", "score", "kept", "caption"))
    for item in items:
        cap_str = item["caption"] or "(dropped)"
        print("%-4d %-6d %-5s %s" % (
            item["n"], item["identity_score"], str(item["kept"]), cap_str
        ))
    print("dataset: %d/%d stills kept (minimum %d) in %s"
          % (kept_count, total, character_lib.MIN_KEEP, dataset_dir))
    print("contact sheet: %s" % sheet)
    # A seed dataset is edited from seed.png: "descriptor" only feeds stories (seed-edit E9).
    if kept_count < character_lib.MIN_KEEP:
        if seed_mode:
            fix = "run bin/character create %s --regenerate --new-seed" % name
        else:
            fix = ('edit "descriptor" in %s and run bin/character create %s --regenerate '
                   '(add --new-seed for different stills)' % (json_path, name))
        print('Error: only %d/%d stills kept (need %d); the dataset is kept in %s; %s'
              % (kept_count, total, character_lib.MIN_KEEP, dataset_dir, fix),
              file=sys.stderr)
        return 3
    if seed_mode:
        print('next: review the contact sheet. For different stills, run '
              'bin/character create %s --regenerate --new-seed; otherwise run bin/character train %s'
              % (name, name))
    else:
        print('next: review the contact sheet. To change the look, edit "descriptor" in %s and '
              'run bin/character create %s --regenerate (add --new-seed for different stills); '
              'otherwise run bin/character train %s'
              % (json_path, name, name))
    return 0


def _face_problem(fh):
    """(error text, warning text) for a seed face that is missing or below FACE_MIN_HEIGHT
    (spec 4.5, CE18)."""
    if fh is None:
        return ("the vision model found no face in the seed image; pass --force to proceed anyway.",
                "the vision model found no face in the seed image; proceeding (--force)")
    head = ("the main character's face fills only %d%% of the seed image's height (minimum 15%%); "
            "a small face makes a weak identity reference" % round(100 * fh))
    return (head + ". Use a closer crop of the character, or pass --force to proceed anyway.",
            head + "; proceeding (--force)")


SEED_MAX = 2147483647
ENGINE_KEPT = ("--qwen-model and --lora apply only to seed-image characters and to descriptor characters created "
               "with --qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a character was "
               "created with")
TWO_SOURCE_QWEN = ("CHARACTER_TWO_SOURCE is set, but the two-source dataset is Z-Image only and cannot use the Qwen "
                   "engine; unset CHARACTER_TWO_SOURCE, or create the character without --qwen-model")


def create(args):
    """bin/character create (spec 4.4). Returns 0, 1, 2 or 3."""
    import ltx_image_fit
    name = args.name
    try:
        character_lib.validate_name(name)
    except character_lib.CharacterError as e:
        return _error(e)
    char_dir = character_lib.character_dir(name)
    json_path = character_lib.character_json_path(name)
    data = None
    qwen_args = (getattr(args, "qwen_model", None), getattr(args, "lora", None))
    extra_values = list(getattr(args, "extra_ref", None) or [])
    if args.regenerate:
        if extra_values:
            return _error(REFS_REGENERATE_ERROR)
        if (any(v is not None for v in (args.phrase, args.seed_image, args.descriptor,
                                        args.class_noun, args.trigger))
                or args.force):
            return _error("--regenerate takes no --phrase, --seed-image, --descriptor, --class, "
                          "--trigger or --force (only --seed N or --new-seed); edit %s instead"
                          % json_path)
        if args.seed is not None and args.new_seed:
            return _error("give --seed or --new-seed, not both")
        if args.seed is not None and not 0 <= args.seed <= SEED_MAX:
            return _error("--seed must be between 0 and 2147483647")
        try:
            data = character_lib.load_character(name)
        except character_lib.CharacterError as e:
            return _error(e)
        if data["status"] == "trained":
            return _error("character %s is trained; regenerating its dataset would orphan its "
                          "LoRAs. Create a new character instead" % name)
        seed_mode = data["source"]["type"] == "seed_image"
        qwen_text = not seed_mode and "edit" in data
        if not seed_mode and not qwen_text and qwen_args != (None, None):
            return _error(ENGINE_KEPT % name)
        old_seed = data["seed"]
        if args.new_seed:
            new_seed = 0 if old_seed >= SEED_MAX else old_seed + 1
        elif args.seed is not None:
            new_seed = args.seed
        else:
            new_seed = old_seed
    else:
        if getattr(args, "new_seed", False):
            return _error("--new-seed needs --regenerate")
        if os.path.exists(char_dir):
            return _error("character %s already exists (%s); use --regenerate to rebuild its "
                          "dataset" % (name, char_dir))
        if args.phrase is None:
            return _error("create needs --phrase")
        try:
            phrase = character_lib.normalize_phrase(args.phrase)
        except character_lib.CharacterError as e:
            return _error("--phrase: %s" % e)
        if args.seed_image is None and args.descriptor is None:
            return _error("create needs --seed-image or --descriptor")
        if args.class_noun is not None:
            try:
                character_lib.validate_class_noun(args.class_noun)
            except character_lib.CharacterError as e:
                return _error(e)
        elif args.descriptor is not None:
            return _error("--descriptor needs --class NOUN (%s)"
                          % ("the seed image is not described when --descriptor is given"
                             if args.seed_image is not None else "there is no image to take it from"))
        seed_path = descriptor = None
        if args.descriptor is not None:
            try:
                _, descriptor = validate_description({"class_noun": args.class_noun,
                                                      "descriptor": args.descriptor})
                character_lib.validate_descriptor(descriptor)
            except (ValueError, character_lib.CharacterError) as e:
                return _error("--descriptor: %s" % e)
        if args.seed_image is not None:
            seed_path = os.path.abspath(args.seed_image)
            if not os.path.isfile(seed_path):
                return _error("--seed-image not found: %s" % seed_path)
            try:
                ltx_image_fit.load_oriented_rgb(seed_path)
            except Exception as e:
                return _error("--seed-image is not a readable image: %s: %s" % (seed_path, e))
        seed = args.seed if args.seed is not None else 0
        if not 0 <= seed <= SEED_MAX:
            return _error("--seed must be between 0 and 2147483647")
        if args.trigger is not None:
            try:
                character_lib.validate_trigger(args.trigger)
            except character_lib.CharacterError as e:
                return _error(e)
            owner = character_lib.registered_triggers().get(args.trigger)
            if owner is not None:
                return _error("trigger %s is already used by character %s; triggers are never "
                              "reused" % (args.trigger, owner))
            if (args.trigger in [w.lower() for w in phrase.split()]
                    or args.trigger == args.class_noun):
                return _error("trigger %s must not be a word of the phrase or the class noun"
                              % args.trigger)
        seed_mode = seed_path is not None
        qwen_text = not seed_mode and qwen_args != (None, None)

    if seed_mode or qwen_text:
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(*qwen_args)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
    if qwen_text:
        problem = qwen_edit.text_to_image_problem(edit_model)
        if problem:
            return _error(problem)
        if two_source_enabled():
            return _error(TWO_SOURCE_QWEN)
    review = seed_mode and not getattr(args, "no_review", False)
    if review and not sys.stdin.isatty():
        return _error("the seed-image preview review needs an interactive terminal; run this "
                      "interactively, or pass --no-review for unattended operation")
    if seed_mode and edit_model == qwen_edit.LEGACY_EDIT_MODEL:
        missing = edit_models_missing()
        if missing:
            return _error("the seed-image editor is not downloaded: %s; download it with: %s"
                          % (", ".join(missing),
                             "; ".join("hf download %s" % m for m in missing)))
    elif seed_mode or qwen_text:
        problem = edit_selection_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)

    refs = []
    if extra_values and not args.regenerate:
        if not (seed_mode or qwen_text):
            return _error(REFS_ZIMAGE_ERROR)
        refs, problem = resolve_extra_refs(extra_values)
        if problem is None:
            problem = qwen_edit.extra_refs_cap_problem(edit_model, len(refs))
        if problem is None:
            memory = qwen_edit.reference_memory_problem(edit_model, 1 + len(refs))
            problem = None if memory is None else "--extra-ref: " + memory
        if problem is not None:
            return _error(problem)
    if args.regenerate and data.get("references"):
        paths = ref_paths(data)
        missing = [p for p in paths if not os.path.isfile(p)]
        if missing:
            return _error("reference image %s of %s is missing; Regenerate reuses the reference images a character "
                          "was created with, so restore the file or create a new character" % (missing[0], name))
        cap = qwen_edit.max_references(edit_model)
        if 1 + len(paths) > cap:
            return _error("character %s has %d reference images, so each edit takes %d pictures, but %s takes at most "
                          "%d; choose a qwen21 model (up to 9 reference images) or qwen2511-bf16 (up to 2)"
                          % (name, len(paths), 1 + len(paths), qwen_edit.label(edit_model), cap))
        memory = qwen_edit.reference_memory_problem(edit_model, 1 + len(paths))
        if memory is not None:
            return _error("--extra-ref: " + memory)

    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(library_lock())
        except DatasetError as e:
            return _error(e)
        busy = busy_process()
        if busy is not None:
            return _error("a render or training process is running (pid %d: %s); bin/character "
                          "never trains or generates concurrently with a render" % busy)
        lib = character_lib.library_dir()
        free = free_gib(lib)
        if free < CREATE_MIN_FREE_GIB:
            return _error("only %.1f GiB free at %s; create needs 2 GiB" % (free, lib))
        if not vlm_ready():
            return _error("the vision model %s is not being served at %s; start it with: "
                          "bin/story-server %s" % (VLM_MODEL, MODELS_URL, VLM_SERVE_MODE))

        if data is not None:
            # Persisted only now: the lock is held and every preflight passed, so a refused
            # run never burns a seed and a concurrent job's character.json is never rewritten.
            changed = new_seed != old_seed
            if seed_mode or qwen_text:
                new_edit = qwen_edit.settings(edit_model, edit_loras)
                changed = changed or data.get("edit") != new_edit
                data["edit"] = new_edit
            data["seed"] = new_seed
            if changed:
                try:
                    character_lib.write_character(data)
                except character_lib.CharacterError as e:
                    return _error(e)
            print("seed: %d -> %d" % (old_seed, new_seed) if new_seed != old_seed
                  else "seed: %d (unchanged)" % old_seed)
            if seed_mode:
                print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
            elif qwen_text:
                print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
            if data.get("references"):
                print("reference images: %s" % _refs_line(data["references"]))
            return _regenerate(data, review)

        fh = raw = cls_vlm = box = None
        try:
            if seed_path is not None:
                box = face_box(seed_path)
                fh = None if box is None else (box[3] - box[1]) / 1000.0
                if fh is None or fh < FACE_MIN_HEIGHT:
                    error_text, warning_text = _face_problem(fh)
                    if not args.force:
                        return _error(error_text)
                    print("Warning: %s" % warning_text, file=sys.stderr)
                if descriptor is None:
                    # The descriptor only feeds stories: the dataset edits the seed (E2).
                    cls_vlm, descriptor, raw = describe(seed_path)
                cls = args.class_noun or cls_vlm
            else:
                cls = args.class_noun
        except (DatasetError, RuntimeError) as e:
            print("Error: %s" % e, file=sys.stderr)
            return 1
        trigger = args.trigger or character_lib.auto_trigger(
            name, cls, character_lib.registered_triggers(), avoid=phrase.split())
        if args.trigger is not None and trigger == cls:
            return _error("trigger %s must not be a word of the phrase or the class noun" % trigger)
        data = {"schema_version": character_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                "class_noun": cls, "referring_phrase": phrase, "descriptor": descriptor,
                "seed": seed,
                "source": ({"type": "seed_image", "path": seed_path} if seed_path is not None
                           else {"type": "descriptor"}),
                "strength": None, "status": "dataset", "created_at": character_lib.utc_now(),
                "dataset": None, "loras": {"video": None, "stills": None},
                "stills_skip_reason": None}
        if seed_path is not None or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        if refs:
            data["references"] = [{"file": "references/ref_%02d.png" % k, "caption": r["caption"],
                                   "sha256": r["sha256"]} for k, r in enumerate(refs, start=1)]
        try:
            # Validated before anything is written: a refused record leaves no directory and no registered
            # trigger (custom LoRA validator spec V6).
            character_lib.validate_character(data)
        except character_lib.CharacterError as e:
            return _error(e)

        for sub in ("stills", "captions", "videos"):
            os.makedirs(os.path.join(char_dir, "dataset", sub), exist_ok=True)
        os.makedirs(os.path.join(char_dir, "logs"), exist_ok=True)
        for k, ref in enumerate(refs, start=1):
            os.makedirs(os.path.join(char_dir, REFS_DIR), exist_ok=True)
            ltx_image_fit.load_oriented_rgb(ref["path"]).save(
                os.path.join(char_dir, REFS_DIR, "ref_%02d.png" % k), format="PNG")
        if seed_path is not None:
            ltx_image_fit.load_oriented_rgb(seed_path).save(os.path.join(char_dir, "seed.png"),
                                                            format="PNG")
            # Kept for char_00's face-centred crop, which --regenerate redoes without a face check.
            with open(os.path.join(char_dir, "seed_face.json"), "w", encoding="utf-8") as f:
                json.dump({"face_box": box}, f)
            if raw is not None:
                with open(os.path.join(char_dir, "dataset", "description.json"), "w",
                          encoding="utf-8") as f:
                    json.dump({"class_noun": cls_vlm, "descriptor": descriptor, "raw": raw}, f,
                              indent=2)
        character_lib.register_trigger(trigger, name)
        character_lib.write_character(data)
        if seed_path is not None:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        elif qwen_text:
            print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        if refs:
            print("reference images: %s" % _refs_line(data["references"]))
        return build_dataset(data, fh, review)


def _regenerate(data, review=False):
    """create --regenerate after its preflights: wipe and rebuild dataset/ from character.json,
    keeping face_height and dataset/description.json; no face check, no describe."""
    prev_fh = data["dataset"]["face_height"] if data["dataset"] else None
    dataset_dir = os.path.join(character_lib.character_dir(data["name"]), "dataset")
    description = os.path.join(dataset_dir, "description.json")
    saved_description = None
    if os.path.isfile(description):
        with open(description, "rb") as f:
            saved_description = f.read()
    if os.path.isdir(dataset_dir):
        shutil.rmtree(dataset_dir)
    for sub in ("stills", "captions", "videos"):
        os.makedirs(os.path.join(dataset_dir, sub))
    if saved_description is not None:
        with open(description, "wb") as f:
            f.write(saved_description)
    data["status"] = "dataset"
    data["dataset"] = None
    character_lib.write_character(data)
    return build_dataset(data, prev_fh, review)


# ---------------------------------------------------------------------------
# Video LoRA training (spec 4.8, 4.11)
# ---------------------------------------------------------------------------

VIDEO_TRAIN_CONFIG_TEMPLATE = """model:
  model_path: {model_path}
  text_encoder_path: {gemma}
  training_mode: lora

lora:
  rank: 32
  alpha: 32
  dropout: 0.0
  target_modules:
    - to_k
    - to_q
    - to_v
    - to_out.0

optimization:
  learning_rate: 2.0e-4
  steps: 1000
  batch_size: 1
  gradient_accumulation_steps: 1
  max_grad_norm: 1.0
  weight_decay: 0.0
  scheduler_type: linear
  scheduler_params:
    start_factor: 1.0
    end_factor: 0.1

data:
  preprocessed_data_root: {data_root}

training_strategy:
  name: text_to_video
  generate_audio: false

flow_matching:
  timestep_sampling_mode: shifted_logit_normal

validation:
  prompts:
    - {validation_prompt}
  video_dims: [512, 320, 25]
  frame_rate: 24.0
  inference_steps: 8
  interval: 1000
  guidance_scale: 4.0
  stg_scale: 0.0
  seed: 42
  generate_audio: false
  skip_initial_validation: true

checkpoints:
  interval: 250
  keep_last_n: 10

seed: 42
output_dir: {output_dir}
"""


def video_train_config(data_root, validation_prompt, output_dir):
    return VIDEO_TRAIN_CONFIG_TEMPLATE.format(
        model_path=json.dumps(TRAIN_MODEL_DIR), gemma=json.dumps(SKILL.GEMMA_MODEL_ID),
        data_root=json.dumps(data_root), validation_prompt=json.dumps(validation_prompt),
        output_dir=json.dumps(output_dir))


def preprocess_argv(videos, captions, out_dir):
    return [SKILL.LTX2_MLX_BIN, "preprocess", "--videos", videos, "--captions", captions,
            "-o", out_dir, "-m", TRAIN_MODEL_DIR, "-H", "320", "-W", "512", "--max-frames", "1"]


def train_argv(config_path):
    return [SKILL.LTX2_MLX_BIN, "train", "--config", config_path, "--low-ram"]


def _video_failed(failed_note, step, rc, log):
    print("Error: video LoRA training failed at %s (exit %s); log: %s; %s"
          % (step, rc, log, failed_note), file=sys.stderr)
    return "failed"


def train_video_lora(owner_dir, videos_dir, captions_dir, prompt, failed_note, recorded, tested):
    """Preprocess, train, copy and A/B-test a video LoRA (character library spec 4.8; location
    library spec L2.10). Returns "ok", "failed" or "test_failed". recorded(entry) is called once,
    after the final checkpoint is copied to <owner_dir>/lora/video.safetensors, with
    {"path", "sha256", "rank", "alpha", "steps"}; tested(key, path) after each successful test
    clip ("sample_path" then "control_path"). failed_note ends the failure line."""
    vdir = os.path.join(owner_dir, "train", "video")
    if os.path.exists(vdir):
        shutil.rmtree(vdir)
    os.makedirs(vdir)
    for sub in ("lora", "tests", "logs"):
        os.makedirs(os.path.join(owner_dir, sub), exist_ok=True)
    config_path = os.path.join(vdir, "train.yaml")
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(video_train_config(os.path.join(vdir, "preprocessed"), prompt,
                                   os.path.join(vdir, "out")))
    env = dict(os.environ, HF_HOME=SKILL.LTX2_MLX_HF_HOME)

    log = step_log_path(owner_dir, "preprocess")
    rc = run_logged(preprocess_argv(videos_dir, captions_dir, os.path.join(vdir, "preprocessed")),
                    log, SKILL.LTX2_MLX_DIR, env, PREPROCESS_TIMEOUT_S)
    if rc != 0:
        return _video_failed(failed_note, "preprocess", rc, log)
    latents = os.path.join(vdir, "preprocessed", ".precomputed", "latents")
    n_lat = len(os.listdir(latents)) if os.path.isdir(latents) else 0
    n_vid = len(glob.glob(os.path.join(videos_dir, "*.mp4")))
    if n_lat != n_vid:
        print("Error: preprocess wrote %d latents for %d videos; log: %s" % (n_lat, n_vid, log),
              file=sys.stderr)
        return "failed"

    log = step_log_path(owner_dir, "train")
    rc = run_logged(train_argv(config_path), log, SKILL.LTX2_MLX_DIR, env, VIDEO_TRAIN_TIMEOUT_S)
    final = os.path.join(vdir, "out", "checkpoints", VIDEO_FINAL_CKPT)
    if rc != 0 or not os.path.isfile(final) or os.path.getsize(final) == 0:
        return _video_failed(failed_note, "train", rc, log)

    lora_path = os.path.join(owner_dir, "lora", "video.safetensors")
    shutil.copy2(final, lora_path + ".tmp")
    os.replace(lora_path + ".tmp", lora_path)
    recorded({"path": lora_path, "sha256": _sha256(lora_path), "rank": VIDEO_RANK,
              "alpha": VIDEO_RANK, "steps": VIDEO_STEPS})

    test_failed = False
    for key, filename, step, extra in (
            ("sample_path", "video_lora.mp4", "test-video-lora", {"loras": [(lora_path, 1.0)]}),
            ("control_path", "video_control.mp4", "test-video-control", {})):
        out = os.path.join(owner_dir, "tests", filename)
        try:
            SKILL.generate_video(prompt, out, image_path=None, width=512, height=320,
                                 num_frames=25, frame_rate=24, seed=TEST_SEED,
                                 model=TEST_MODEL_DIR, gemma=SKILL.GEMMA_MODEL_ID, low_ram=True,
                                 log_path=step_log_path(owner_dir, step),
                                 timeout_s=TEST_RENDER_TIMEOUT_S, force=True, **extra)
        except (ValueError, SKILL.Ltx2MlxError) as e:
            print("Error: video test render failed: %s" % e, file=sys.stderr)
            test_failed = True
            continue
        tested(key, out)
    return "test_failed" if test_failed else "ok"


def train_video(data):
    """Preprocess, train, record and A/B-test the video LoRA (spec 4.8). Returns "ok",
    "failed" (nothing recorded) or "test_failed" (the LoRA is recorded; a test render
    failed). The work is train_video_lora's (location library spec L2.10)."""
    name = data["name"]
    char_dir = character_lib.character_dir(name)

    def recorded(entry):
        data["loras"]["video"] = {"path": entry["path"], "sha256": entry["sha256"],
                                  "base_model": TRAIN_MODEL_DIR, "rank": entry["rank"],
                                  "alpha": entry["alpha"], "steps": entry["steps"],
                                  "trained_at": character_lib.utc_now(),
                                  "sample_path": None, "control_path": None}
        data["status"] = "trained"
        character_lib.write_character(data)

    def tested(key, path):
        data["loras"]["video"][key] = path
        character_lib.write_character(data)

    outcome = train_video_lora(char_dir, os.path.join(char_dir, "dataset", "videos"),
                               os.path.join(char_dir, "dataset", "captions"),
                               trigger_test_prompt(data["trigger"], data["class_noun"]),
                               "character %s stays %s" % (name, data["status"]), recorded, tested)
    if outcome == "failed":
        return outcome
    lora_path = data["loras"]["video"]["path"]
    entry = data["loras"]["video"]
    print("video LoRA: %s (sha256 %s)" % (lora_path, entry["sha256"]))
    print("trigger-only A/B (compare by eye; the LoRA clip should show the character, the "
          "control a stranger):")
    print("  with LoRA: %s" % entry["sample_path"])
    print("  control:   %s" % entry["control_path"])
    return outcome


def train(args):
    """bin/character train (spec 4.11). Returns 0, 1 or 2."""
    name = args.name
    try:
        data = character_lib.load_character(name)
    except character_lib.CharacterError as e:
        return _error(e)
    if data["status"] == "dataset":
        return _error("character %s has no accepted dataset (status dataset); fix it with "
                      "bin/character create %s --regenerate" % (name, name))
    requested = [k for k in ("video", "stills") if getattr(args, k)] or ["video", "stills"]
    explicit_stills = args.stills
    for kind in requested:
        if data["loras"][kind] is not None and not args.force:
            return _error("character %s already has a %s LoRA (%s); pass --force to retrain it"
                          % (name, kind, data["loras"][kind]["path"]))
    char_dir = character_lib.character_dir(name)

    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(library_lock())
        except DatasetError as e:
            return _error(e)
        busy = busy_process()
        if busy is not None:
            return _error("a render or training process is running (pid %d: %s); bin/character "
                          "never trains or generates concurrently with a render" % busy)
        state = story_server_state()
        if state != "STOPPED":
            return _error("the story server is %s; stop it first with bin/story-server stop "
                          "(training needs its memory)" % state)
        avail = psutil.virtual_memory().available / 2 ** 30
        if avail < TRAIN_MIN_AVAIL_GIB:
            return _error("only %.1f GiB of memory is available; training needs 30 GiB (quit "
                          "memory-heavy apps and retry)" % avail)
        need = TRAIN_MIN_FREE_GIB_PER_KIND * len(requested)
        free = free_gib(char_dir)
        if free < need:
            return _error("only %.1f GiB free at %s; training %s needs %d GiB"
                          % (free, char_dir, " and ".join(requested), need))
        if "video" in requested:
            if (not os.path.isfile(os.path.join(TRAIN_MODEL_DIR, "transformer-dev.safetensors"))
                    or os.path.exists(os.path.join(TRAIN_MODEL_DIR, "transformer.safetensors"))
                    or os.path.exists(os.path.join(TRAIN_MODEL_DIR,
                                                   "transformer-distilled.safetensors"))):
                return _error("%s must contain transformer-dev.safetensors and neither "
                              "transformer.safetensors nor transformer-distilled.safetensors "
                              "(the trainer would pick those first)" % TRAIN_MODEL_DIR)
            if not os.path.isdir(TEST_MODEL_DIR):
                return _error("test-render model not found: %s" % TEST_MODEL_DIR)
            if not (os.path.isfile(SKILL.LTX2_MLX_BIN) and os.access(SKILL.LTX2_MLX_BIN, os.X_OK)):
                return _error("ltx-2-mlx binary not found or not executable: %s"
                              % SKILL.LTX2_MLX_BIN)

        stills_outcome = "ok"
        if "stills" in requested and not (os.path.isfile(MFLUX_TRAIN)
                                          and os.access(MFLUX_TRAIN, os.X_OK)):
            data["stills_skip_reason"] = "mflux-train not found at %s" % MFLUX_TRAIN
            character_lib.write_character(data)
            print("stills LoRA skipped: %s; install mflux as described in "
                  "docs/superpowers/specs/2026-10-05-character-library-design.md section 4.10"
                  % data["stills_skip_reason"])
            requested.remove("stills")
            stills_outcome = "skipped"

        video_outcome = "ok"
        if "video" in requested:
            video_outcome = train_video(data)
            if video_outcome == "failed":
                return 1
        if "stills" in requested:
            stills_outcome = train_stills(data)
        if (video_outcome == "test_failed" or stills_outcome == "failed"
                or (stills_outcome == "skipped" and explicit_stills)):
            return 1
        return 0


# ---------------------------------------------------------------------------
# Stills LoRA training through mflux, and the compat gate (spec 4.9)
# ---------------------------------------------------------------------------

def stills_epochs(kept):
    """(num_epochs, total_steps, save_frequency) for about STILLS_TARGET_STEPS steps; one
    checkpoint, at the final step (spec 4.9, amendment 4)."""
    num_epochs = max(1, round(STILLS_TARGET_STEPS / kept))
    total_steps = num_epochs * kept
    return num_epochs, total_steps, total_steps


def stills_train_config(data_dir, output_dir, seed, kept):
    num_epochs, total_steps, save_frequency = stills_epochs(kept)
    modules = ["attention.to_q", "attention.to_k", "attention.to_v", "attention.to_out.0",
               "feed_forward.w1", "feed_forward.w2", "feed_forward.w3"]
    return {
        "model": "z-image-turbo",
        "data": data_dir,
        "seed": seed,
        "steps": 9,
        "guidance": 0.0,
        "quantize": None,
        "max_resolution": STILLS_MAX_RESOLUTION,
        "low_ram": False,
        "gradient_checkpointing": True,
        "training_loop": {"num_epochs": num_epochs, "batch_size": 1,
                          "timestep_low": 4, "timestep_high": 9},
        "optimizer": {"name": "AdamW", "learning_rate": 1e-4},
        "checkpoint": {"save_frequency": save_frequency, "output_path": output_dir},
        "monitoring": {"preview_width": 512, "preview_height": 320,
                       "plot_frequency": 100, "generate_image_frequency": total_steps + 1},
        "lora_layers": {"targets": [
            {"module_path": "layers.{block}." + m, "blocks": {"start": 0, "end": 30},
             "rank": STILLS_RANK} for m in modules]},
    }


def safetensors_keys(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        header = json.loads(f.read(n).decode("utf-8"))
    return sorted(k for k in header if k != "__metadata__")


def lora_module_count(keys):
    return len({k.split(".lora")[0] for k in keys if ".lora" in k})


def extract_mflux_adapter(out_dir, dest, total_steps):
    """Write the single *_adapter.safetensors member of the highest-step
    <out_dir>/checkpoints/NNNNNNN_checkpoint.zip to dest and return that zip's path. Only
    <out_dir>/checkpoints/ is searched (no recursion, no timestamped siblings), and its last
    step must be total_steps (spec 4.9 step 4, amendment 4)."""
    checkpoints = os.path.join(out_dir, "checkpoints")
    zips = glob.glob(os.path.join(checkpoints, "[0-9]" * 7 + "_checkpoint.zip"))
    if zips:
        newest = max(zips, key=lambda p: int(os.path.basename(p)[:7]))
        step = int(os.path.basename(newest)[:7])
        if step != total_steps:
            raise DatasetError("mflux-train's last checkpoint is step %d, expected %d (the run "
                               "stopped early)" % (step, total_steps))
        with zipfile.ZipFile(newest) as archive:
            members = [m for m in archive.namelist() if m.endswith("_adapter.safetensors")]
            if len(members) == 1:
                with open(dest, "wb") as f:
                    f.write(archive.read(members[0]))
                return newest
    raise DatasetError("mflux-train wrote no checkpoint zip with exactly one "
                       "*_adapter.safetensors under %s" % checkpoints)


def train_stills_lora(owner_dir, pairs, prompt, seed, kept_ok, skipped):
    """Train a stills LoRA with mflux on pairs [(png, txt)] and keep it only if it passes the
    compat gate (character library spec 4.9; location library spec L2.10). Returns "ok",
    "skipped" or "failed". kept_ok(entry, sample_path, control_path) with {"path", "sha256",
    "rank", "alpha", "steps"}; skipped(reason) with the full stills_skip_reason."""
    sdir = os.path.join(owner_dir, "train", "stills")
    if os.path.exists(sdir):
        shutil.rmtree(sdir)
    os.makedirs(os.path.join(sdir, "data"))
    out = os.path.join(sdir, "out")
    for sub in ("lora", "tests", "logs"):
        os.makedirs(os.path.join(owner_dir, sub), exist_ok=True)
    for png, txt in pairs:
        for src in (png, txt):
            shutil.copy2(src, os.path.join(sdir, "data", os.path.basename(src)))
    with open(os.path.join(sdir, "data", "preview_1.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    if os.path.lexists(out):
        print("Error: stills LoRA training refused: mflux output directory already exists: %s "
              "(mflux would write to a timestamped sibling); move it aside and retry" % out,
              file=sys.stderr)
        return "failed"
    config_path = os.path.join(sdir, "train.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(stills_train_config(os.path.join(sdir, "data"), out, seed, len(pairs)), f,
                  indent=2)
    _num_epochs, total_steps, _save = stills_epochs(len(pairs))

    log = step_log_path(owner_dir, "train-stills")
    rc = run_logged([MFLUX_TRAIN, "--config", config_path], log, sdir,
                    dict(os.environ, HF_HOME=MFLUX_HF_HOME), STILLS_TRAIN_TIMEOUT_S)
    if rc != 0:
        print("Error: stills LoRA training failed: mflux-train exited %d; log: %s" % (rc, log),
              file=sys.stderr)
        return "failed"
    candidate = os.path.join(owner_dir, "lora", "stills.candidate.safetensors")
    try:
        extract_mflux_adapter(out, candidate, total_steps)
    except DatasetError as e:
        print("Error: %s" % e, file=sys.stderr)
        return "failed"
    try:
        expected = lora_module_count(safetensors_keys(candidate))
    except (ValueError, struct.error):
        expected = 0

    sample = os.path.join(owner_dir, "tests", "stills_lora.png")
    job = {"prompt": prompt, "output_path": sample, "seed": TEST_SEED, "width": 1024,
           "height": 640}
    report = child_error = None
    try:
        report = run_zimage_child({"jobs": [job], "loras": [[candidate, 1.0]]}, owner_dir,
                                  "test-stills-lora")
    except DatasetError as e:
        child_error = e
    if child_error is not None:
        reason = ("Z-Image could not load or render with it (see %s)"
                  % getattr(child_error, "log_path", child_error))
    elif expected == 0:
        reason = "the adapter file has no LoRA modules"
    elif report["injected_lora_modules"] != expected:
        reason = ("only %s of %d LoRA modules in the adapter matched the Z-Image transformer"
                  % (report["injected_lora_modules"], expected))
    else:
        reason = None

    if reason is not None:
        os.replace(candidate, os.path.join(owner_dir, "lora", "stills.rejected.safetensors"))
        full_reason = "mflux adapter incompatible with z_image_skill: " + reason
        skipped(full_reason)
        print("stills LoRA skipped: %s; the video LoRA is unaffected" % full_reason)
        return "skipped"

    stills_path = os.path.join(owner_dir, "lora", "stills.safetensors")
    os.replace(candidate, stills_path)
    control = os.path.join(owner_dir, "tests", "stills_control.png")
    control_path = None
    try:
        control_report = run_zimage_child({"jobs": [dict(job, output_path=control)],
                                           "loras": None}, owner_dir, "test-stills-control")
        if control_report["jobs"][0]["status"] == "ok":
            control_path = control
    except DatasetError as e:
        print("Error: stills control render failed: %s" % e, file=sys.stderr)
    sample_path = sample if report["jobs"][0]["status"] == "ok" else None
    kept_ok({"path": stills_path, "sha256": _sha256(stills_path), "rank": STILLS_RANK,
             "alpha": STILLS_RANK, "steps": total_steps}, sample_path, control_path)
    print("stills LoRA: %s" % stills_path)
    print("  with LoRA: %s" % sample_path)
    print("  control:   %s" % control_path)
    return "ok"


def train_stills(data):
    """Train the stills LoRA with mflux and keep it only if it passes the compat gate (spec
    4.9). Returns "ok", "skipped" (incompatible; the reason is recorded) or "failed". The work
    is train_stills_lora's (location library spec L2.10)."""
    name = data["name"]
    char_dir = character_lib.character_dir(name)
    with open(os.path.join(char_dir, "dataset", "manifest.json"), encoding="utf-8") as f:
        kept_ns = [item["n"] for item in json.load(f)["items"] if item["kept"]]
    pairs = [(os.path.join(char_dir, "dataset", "stills", "char_%02d.png" % n),
              os.path.join(char_dir, "dataset", "captions", "char_%02d.txt" % n))
             for n in kept_ns]

    def kept_ok(entry, sample_path, control_path):
        data["loras"]["stills"] = {"path": entry["path"], "sha256": entry["sha256"],
                                   "base_model": "Tongyi-MAI/Z-Image-Turbo",
                                   "rank": entry["rank"], "alpha": entry["alpha"],
                                   "steps": entry["steps"],
                                   "trained_at": character_lib.utc_now(),
                                   "sample_path": sample_path, "control_path": control_path}
        data["stills_skip_reason"] = None
        character_lib.write_character(data)

    def skipped(reason):
        data["stills_skip_reason"] = reason
        character_lib.write_character(data)

    return train_stills_lora(char_dir, pairs,
                             trigger_test_prompt(data["trigger"], data["class_noun"]),
                             data["seed"], kept_ok, skipped)


# --- Z-Image child process (spec 4.9) ---

def run_zimage_child(spec, char_dir, step):
    """Run the jobs in spec through z_image_skill in a child process and return its report:
    {"jobs": [{"output_path", "status", "seconds"}], "injected_lora_modules": N or None}."""
    log = step_log_path(char_dir, step)
    stem = log[:-len(".log")]
    spec_path = stem + ".spec.json"
    report_path = stem + ".report.json"
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(dict(spec, report_path=report_path), f, indent=2)
    rc = run_logged([sys.executable, os.path.join(WS, "character_dataset.py"), "zimage",
                     "--spec", spec_path], log, WS, dict(os.environ), ZIMAGE_CHILD_TIMEOUT_S)
    if rc != 0:
        error = DatasetError("Z-Image child process exited %d; log: %s" % (rc, log))
        error.log_path = log
        raise error
    with open(report_path, encoding="utf-8") as f:
        return json.load(f)


def run_edit_child(spec, char_dir, step):
    """Run the seed edits in spec (the qwenedit child for qwen2511-bf16, else qwen_edit.run_jobs) and
    return its report: {"jobs": [{"output_path", "status", "seconds"}]}."""
    edit = spec.get("edit")
    if edit is not None and edit["qwen_model"] != qwen_edit.LEGACY_EDIT_MODEL:
        return _run_registry_edit(spec, edit, char_dir, step)
    spec = dict((k, v) for k, v in spec.items() if k != "edit")
    log = step_log_path(char_dir, step)
    stem = log[:-len(".log")]
    spec_path = stem + ".spec.json"
    report_path = stem + ".report.json"
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(dict(spec, report_path=report_path), f, indent=2)
    images = [job.get("images") or [] for job in spec["jobs"]]
    timeout = (EDIT_CHILD_TIMEOUT_S if not any(images)
               else max(EDIT_CHILD_TIMEOUT_S, qwen_edit.jobs_timeout([{"sources": i} for i in images])))
    rc = run_logged([sys.executable, os.path.join(WS, "character_dataset.py"), "qwenedit",
                     "--spec", spec_path], log, WS, dict(os.environ), timeout)
    if rc != 0:
        error = DatasetError("Qwen-Image-Edit child process exited %d; log: %s" % (rc, log))
        error.log_path = log
        raise error
    with open(report_path, encoding="utf-8") as f:
        return json.load(f)


def _run_registry_edit(spec, edit, char_dir, step):
    """run_edit_child for a registry model other than qwen2511-bf16 (qwen edit models spec QE33): the jobs
    through qwen_edit.run_jobs, logged to logs/<stamp>-<step>.log, staged as <stem>.pending.png beside each
    output, screened with spec["skill"] (default character_edit). Returns run_edit_child's report shape."""
    log = step_log_path(char_dir, step)
    jobs = [{"n": i, "seed": job["seed"], "prompt": job["prompt"], "source": job.get("image", spec["image"]),
             "stage_path": os.path.splitext(job["output_path"])[0] + ".pending.png",
             "output_path": job["output_path"]} for i, job in enumerate(spec["jobs"], 1)]
    for job, item in zip(jobs, spec["jobs"]):
        if item.get("images"):
            job["sources"] = list(item["images"])
    print("Running: %s edit of %d stills; log: %s" % (qwen_edit.label(edit["qwen_model"]), len(jobs), log))
    sys.stdout.flush()
    try:
        results, failure = qwen_edit.run_jobs(edit["qwen_model"], edit["loras"], jobs, spec["jobs"][0]["width"],
                                              spec["jobs"][0]["height"], spec.get("skill", "character_edit"),
                                              log[:-len(".log")], log_path=log)
    except qwen_edit.Unavailable as e:
        raise DatasetError(str(e))
    if failure is not None:
        error = DatasetError("%s; log: %s" % (failure, log))
        error.log_path = log
        raise error
    return {"jobs": [{"output_path": r["output_path"], "status": r["status"], "seconds": r["seconds"]}
                     for r in results]}


def run_text_child(spec, char_dir, step):
    """The Qwen text-to-image jobs of spec (engine spec 2.7.3; no reference image) through qwen_edit.run_text_jobs,
    logged to logs/<stamp>-<step>.log and screened as spec["skill"]; returns run_edit_child's report shape. A failure
    or an unavailable selection raises DatasetError."""
    log = step_log_path(char_dir, step)
    edit = spec["edit"]
    print("Running: %s text-to-image of %d stills; log: %s"
          % (qwen_edit.label(edit["qwen_model"]), len(spec["jobs"]), log))
    sys.stdout.flush()
    try:
        report, failure = qwen_edit.run_text_jobs(edit["qwen_model"], edit["loras"], spec["jobs"],
                                                  spec["jobs"][0]["width"], spec["jobs"][0]["height"], spec["skill"],
                                                  log)
    except qwen_edit.Unavailable as e:
        raise DatasetError(str(e))
    if failure is not None:
        error = DatasetError("%s; log: %s" % (failure, log))
        error.log_path = log
        raise error
    return report


def exit_with_parent(poll_s=2.0):
    """Exit (status 3) soon after the parent dies: run_logged gives the image child its own
    session, so a SIGKILLed parent would otherwise leave it holding the GPU (clean-stop S5)."""
    parent = os.getppid()

    def _watch():
        while True:
            time.sleep(poll_s)
            if os.getppid() != parent:
                os._exit(3)

    threading.Thread(target=_watch, daemon=True).start()


def child_qwenedit(spec_path):
    """The child side of run_edit_child: load the editor and its Lightning LoRA from the local
    cache, edit each job's images (job["images"], the cast refs spec's reference list, else
    job["image"], else spec["image"]; location library spec L1.8) into every job, screen each
    result with spec["skill"] (default "character_edit"), write the report."""
    exit_with_parent()
    import torch
    from diffusers import QwenImageEditPlusPipeline
    from huggingface_hub import hf_hub_download
    import content_safety

    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    pipe = QwenImageEditPlusPipeline.from_pretrained(spec["model"], torch_dtype=torch.bfloat16,
                                                     local_files_only=True).to(device)
    pipe.load_lora_weights(hf_hub_download(spec["lora_repo"], spec["lora_file"],
                                           local_files_only=True))
    pipe.set_progress_bar_config(disable=True)
    sources = {}
    jobs = []
    for job in spec["jobs"]:
        paths = job.get("images") or [job.get("image", spec["image"])]
        for path in paths:
            if path not in sources:
                with Image.open(path) as img:
                    sources[path] = img.convert("RGB")
        started = time.monotonic()
        image = pipe(image=[sources[path] for path in paths], prompt=job["prompt"], negative_prompt=" ",
                     true_cfg_scale=spec["true_cfg"], guidance_scale=1.0,
                     num_inference_steps=spec["steps"], width=job["width"], height=job["height"],
                     generator=torch.Generator("cpu").manual_seed(job["seed"])).images[0]
        try:
            content_safety.assert_image_safe(image, skill=spec.get("skill", "character_edit"),
                                             prompt=job["prompt"])
            image.save(job["output_path"])
            status = "ok"
        except content_safety.ContentSafetyError:
            status = "blocked"
        seconds = round(time.monotonic() - started, 1)
        jobs.append({"output_path": job["output_path"], "status": status, "seconds": seconds})
        print("%s %s %.1fs" % (os.path.basename(job["output_path"]), status, seconds), flush=True)
    with open(spec["report_path"], "w", encoding="utf-8") as f:
        json.dump({"jobs": jobs}, f, indent=2)
    return 0


def child_zimage(spec_path):
    """The child side: render every job, count the injected LoRA modules, write the report.
    Imports the heavy stack here and only here."""
    exit_with_parent()
    import torch
    import z_image_skill
    from content_safety import ContentSafetyError

    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    kwargs = {"loras": [tuple(x) for x in spec["loras"]]} if spec["loras"] else {}
    jobs = []
    for job in spec["jobs"]:
        started = time.monotonic()
        try:
            if job.get("image"):
                # img2img job: pixel-anchor on job["image"] so identity and fine
                # details (scars, jewelry) carry through; the seed image fixes the
                # geometry, so width/height are taken from it, not the job. If the
                # anchor was itself screened out (no file), this variant is blocked
                # too -- treat it as such rather than crashing on a missing file.
                if not os.path.exists(job["image"]):
                    status = "blocked"
                else:
                    z_image_skill.generate_variation(
                        job["image"], job["prompt"], output_path=job["output_path"],
                        strength=job.get("strength", 0.6),
                        generator=torch.Generator("cpu").manual_seed(job["seed"]), **kwargs)
                    status = "ok"
            else:
                z_image_skill.generate_image(job["prompt"], output_path=job["output_path"],
                                             width=job["width"], height=job["height"],
                                             generator=torch.Generator("cpu").manual_seed(job["seed"]), **kwargs)
                status = "ok"
        except ContentSafetyError:
            status = "blocked"
        jobs.append({"output_path": job["output_path"], "status": status,
                     "seconds": round(time.monotonic() - started, 1)})
    injected = None
    if spec["loras"] and z_image_skill._pipeline is not None:
        injected = sum(1 for module in z_image_skill._pipeline.transformer.modules()
                       if isinstance(getattr(module, "lora_A", None), torch.nn.ModuleDict)
                       and "lora0" in module.lora_A)
    with open(spec["report_path"], "w", encoding="utf-8") as f:
        json.dump({"jobs": jobs, "injected_lora_modules": injected}, f, indent=2)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="character_dataset.py",
        description="bin/character's internal helper: the Z-Image and Qwen-Image-Edit child "
                    "processes.")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    z = sub.add_parser("zimage", help="render a spec file's jobs with z_image_skill")
    z.add_argument("--spec", required=True, metavar="PATH")
    q = sub.add_parser("qwenedit", help="edit a spec file's seed image into its jobs")
    q.add_argument("--spec", required=True, metavar="PATH")
    args = parser.parse_args(argv)
    if args.command == "qwenedit":
        return child_qwenedit(args.spec)
    return child_zimage(args.spec)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
