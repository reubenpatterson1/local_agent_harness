"""qwen_edit -- the shared Qwen edit runner (docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md,
Section 2): the selection checks (is a registry model and its LoRAs installed, does the host reach the
model's memory floor) and one child run over a list of edit jobs, every output screened with content
safety. bin/seed-edit, location_dataset.py and character_dataset.py import it; bin/ltx-movie loads it by
path, and only when --seed-edit-model names a registry model. Reference images
(docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): split_extra_ref, extra_refs_cap_problem
and reference_sentence are bin/seed-edit's and character_dataset's shared --extra-ref rules.

The mflux registry models run seed_edit_mflux_child.py under the mflux venv's Python, offline and with no
Hugging Face token in its environment, and this process screens every output before it gets its final
name; qwen2511-bf16 runs the character_dataset.py qwenedit child, which screens each output itself. The
child timeout is max(CHILD_TIMEOUT_S, JOB_TIMEOUT_S x jobs) seconds, where a job with n >= 2 reference images
(its "sources" list, docs/superpowers/specs/2026-11-09-shots-multi-reference-stills-design.md) counts
MULTI_REFERENCE_TIMEOUT_FACTOR x n / 2 jobs; a job may list at most its model's max_references images, and the
memory floor grows by reference_gib for every image above two
(docs/superpowers/specs/2026-11-13-extra-reference-images-design.md).

Text-to-image (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md): run_text_jobs runs
jobs with no reference image ("source" None, "sources" []) through the same mflux child, for the Qwen-Image-2.1
models only (movie_ui_seedgen.text_to_image_error); character_dataset and location_dataset call it for a
descriptor character's reference still and a text location's stills.

Environment: SEED_EDIT_MFLUX_PYTHON (default ~/mflux-edit/.venv/bin/python), SEED_EDIT_QWENEDIT_SCRIPT
(default <ws>/character_dataset.py), HF_HUB_CACHE and HF_HOME (the default hub), Z_IMAGE_HF_HOME (the
Z-Image hub, through movie_ui_lib.zimage_hub) and HOME. The LoRAs come from movie_ui_seedgen.qwen_loras():
the built-ins plus the custom LoRAs of bin/seed-edit-lora
(docs/superpowers/specs/2026-11-17-custom-edit-loras-design.md). The mflux weights, the built-in LoRAs and
the Hugging Face custom LoRAs are looked up only at their pinned revisions, in the Z-Image hub and then the
default hub; a local custom LoRA is used at its recorded path.

Python 3.9 and 3.13. The top level imports only the standard library, movie_ui_lib and movie_ui_seedgen;
PIL, psutil, content_safety and seed_lora_registry are imported inside the functions that use them.
"""

import glob
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time

import movie_ui_lib as lib
import movie_ui_seedgen as seedgen

WS = os.path.dirname(os.path.realpath(__file__))
EDIT_MODEL = "Qwen/Qwen-Image-Edit-2511"                                  # character_dataset.EDIT_MODEL
EDIT_LORA_REPO = "lightx2v/Qwen-Image-Edit-2511-Lightning"                # character_dataset.EDIT_LORA_REPO
EDIT_LORA_FILE = "Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors"
EDIT_STEPS = 8
EDIT_TRUE_CFG = 1.0
LEGACY_EDIT_MODEL = "qwen2511-bf16"
MODEL_IDS = seedgen.QWEN_MODEL_IDS
MFLUX_MIN_VERSION = (0, 24, 0)
MFLUX_GUIDANCE = 1.0
DEFAULT_MFLUX_PYTHON = "~/mflux-edit/.venv/bin/python"   # expanded at use
AVAIL_WAIT_S = 600               # character_dataset.AVAIL_WAIT_S
CHILD_TIMEOUT_S = 3600           # the timeout floor (bin/seed-edit's former fixed timeout)
JOB_TIMEOUT_S = 600              # the budget per job above the floor
MULTI_REFERENCE_TIMEOUT_FACTOR = 6   # a job with several reference images counts as this many jobs (cast refs CR2)
MULTI_REFERENCE_REFUSED = {          # registry models that cannot edit with several reference images (cast refs CR1)
    "qwen2511-q4": ("mflux's Qwen-Image-Edit-2511 pipeline reads only the first input image (its edit tokenizer is "
                    "built without picture prefixes), so the second character's reference would be silently "
                    "ignored; use qwen2511-bf16 or a qwen21 model"),
}
MULTI_REFERENCE_MODEL_IDS = tuple(m for m in MODEL_IDS if m not in MULTI_REFERENCE_REFUSED)
# Reference images on the Seeds and Characters screens
# (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): bin/ltx-movie's picture names.
EXTRA_REFS_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
                       "tenth")                                    # bin/ltx-movie EXTRA_REFS_ORDINALS
EXTRA_REFS_NO_CAPTION = "is one more reference picture"            # bin/ltx-movie EXTRA_REFS_NO_CAPTION
MFLUX_LINE_RE = re.compile(r"^seed-edit-child done (\d+) ([0-9]+\.[0-9])$")
QWENEDIT_LINE_RE = re.compile(r"^(\S+) (ok|blocked) ([0-9]+\.[0-9])s$")
CHILD = None    # the running Qwen child's Popen, or None


class SelectionError(Exception):
    """A bad edit-model or LoRA option; the message is the refusal text."""


class Unavailable(Exception):
    """The selection cannot run here now; the message is the refusal text."""


# ---------------------------------------------------------------------------
# Host checks and the registry lookups (moved from bin/seed-edit; seed models SQ15-SQ18)
# ---------------------------------------------------------------------------

def avail_gib():
    import psutil
    return psutil.virtual_memory().available / 2 ** 30


def total_gib():
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30
    except (ValueError, OSError):
        return None


def missing_modules(names):
    """The names importlib cannot find (find_spec None, ImportError or ValueError); imports nothing."""
    missing = []
    for name in names:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(name)
    return missing


def modules_problem(names):
    missing = missing_modules(names)
    return "%s not importable by %s" % (", ".join(missing), sys.executable) if missing else None


def default_hub():
    """$HF_HUB_CACHE, else <$HF_HOME or ~/.cache/huggingface>/hub (huggingface_hub's own rule)."""
    if os.environ.get("HF_HUB_CACHE"):
        return os.environ["HF_HUB_CACHE"]
    return os.path.join(os.environ.get("HF_HOME") or os.path.expanduser("~/.cache/huggingface"), "hub")


def mflux_python():
    return os.environ.get("SEED_EDIT_MFLUX_PYTHON") or os.path.expanduser(DEFAULT_MFLUX_PYTHON)


def find_lightning(hubs):
    """The snapshot path of the Lightning LoRA file in the first hub holding it (a non-empty regular
    file through its realpath), or None."""
    for hub in hubs:
        snapshot = lib.choose_snapshot(os.path.join(hub, lib.repo_dir_name(EDIT_LORA_REPO)))[0]
        if snapshot is None:
            continue
        path = os.path.join(snapshot, EDIT_LORA_FILE)
        real = os.path.realpath(path)
        if os.path.isfile(real) and os.path.getsize(real) > 0:
            return path
    return None


def bf16_problem():
    """None when the diffusers bf16 child's weights and modules are present, else the first problem."""
    problem = modules_problem(["PIL", "psutil", "torch", "diffusers", "transformers", "huggingface_hub"])
    if problem:
        return problem
    hub = default_hub()
    ok, detail = lib.model_check(EDIT_MODEL, hub)
    if not ok:
        return detail
    if find_lightning([hub]) is None:
        return "Lightning LoRA %s is not in %s" % (EDIT_LORA_FILE, hub)
    return None


def mflux_version(venv):
    """(number of mflux-*.dist-info/METADATA files in venv, (parsed, text) of the highest version that
    parses or None). Reads the files only; nothing is imported."""
    paths = sorted(glob.glob(os.path.join(venv, "lib", "python*", "site-packages", "mflux-*.dist-info",
                                          "METADATA")))
    best = None
    for path in paths:
        text = None
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("Version: "):
                        text = line[len("Version: "):].strip()
                        break
        except OSError:
            continue
        match = re.match(r"^(\d+)\.(\d+)\.(\d+)", text or "")
        if match:
            parsed = tuple(int(g) for g in match.groups())
            if best is None or parsed > best[0]:
                best = (parsed, text)
    return len(paths), best


def pinned_snapshot(repo, revision, hubs):
    """(snapshot, repo_dir) of the first hub holding <repo dir>/snapshots/<revision> as a directory,
    else (None, None)."""
    for hub in hubs:
        repo_dir = os.path.join(hub, lib.repo_dir_name(repo))
        snapshot = os.path.join(repo_dir, "snapshots", revision)
        if os.path.isdir(snapshot):
            return snapshot, repo_dir
    return None, None


def pinned_file(repo, revision, name, hubs):
    """<hub>/<repo dir>/snapshots/<revision>/<name> in the first hub where its realpath is a non-empty
    regular file (the snapshot path is returned, not the realpath), else None."""
    for hub in hubs:
        path = os.path.join(hub, lib.repo_dir_name(repo), "snapshots", revision, name)
        real = os.path.realpath(path)
        if os.path.isfile(real) and os.path.getsize(real) > 0:
            return path
    return None


def weights_problem(entry, hubs):
    """(problem, model dir, built-in LoRA path) of an mflux registry model in hubs. problem is None
    when the pinned snapshot is intact (for qwen21 also with its component configs and processor/)
    and the built-in LoRA, if any, is present."""
    where = " or ".join(hubs)
    setup = "(run bin/seed-edit-setup --model %s)" % entry["id"]
    snapshot, repo_dir = pinned_snapshot(entry["repo"], entry["revision"], hubs)
    if snapshot is None:
        return "%s@%s is not in %s %s" % (entry["repo"], entry["revision"][:12], where, setup), None, None
    problems = list(lib.intact_scan(snapshot, repo_dir)[0])
    if entry["family"] == "qwen21":
        problems += ["missing %s" % rel for rel in seedgen.QWEN21_REQUIRED
                     if not os.path.isfile(os.path.join(snapshot, rel))]
        if not os.path.isdir(os.path.join(snapshot, "processor")):
            problems.append("missing processor/")
    if problems:
        return "%s: %s %s" % (entry["repo"], "; ".join(problems), setup), None, None
    lora = entry["builtin_lora"]
    lora_path = None
    if lora is not None:
        lora_path = pinned_file(lora["repo"], lora["revision"], lora["file"], hubs)
        if lora_path is None:
            return "Lightning LoRA %s is not in %s %s" % (lora["file"], where, setup), None, None
    return None, snapshot, lora_path


def qwen_hubs():
    """Seed models SQ16: the hubs searched for the mflux weights and LoRAs, in order."""
    return [lib.zimage_hub(), default_hub()]


def mflux_env_problem(entry):
    """Seed models SQ16 (amended by §14a item H): None when the mflux venv holds mflux 0.24.0 or newer,
    else the first problem. The setup hint names entry's own --model, so one setup run installs the
    venv and that model."""
    setup = "(run bin/seed-edit-setup --model %s)" % entry["id"]
    py = mflux_python()
    if not os.access(py, os.X_OK):
        return "no mflux venv at %s %s" % (py, setup)
    venv = os.path.dirname(os.path.dirname(py))
    count, best = mflux_version(venv)
    if count == 0:
        return "mflux is not installed in %s %s" % (venv, setup)
    if best is None:
        return "cannot read the mflux version in %s" % venv
    if best[0] < MFLUX_MIN_VERSION:
        return "mflux %s in %s is older than 0.24.0 %s" % (best[1], venv, setup)
    return None


def lora_problem(lora, hubs):
    """Seed models SQ16 (custom edit LoRAs spec CL25): (None, path) of a registry LoRA's file, else (problem,
    None). A local custom LoRA is its recorded path once seed_lora_registry.local_problem passes; any other LoRA
    is its pinned snapshot file, which for a custom one must also pass seed_lora_registry.downloaded_problem."""
    if lora.get("source") == "local":
        import seed_lora_registry
        problem = seed_lora_registry.local_problem(lora)
        return (problem, None) if problem is not None else (None, lora["path"])
    path = pinned_file(lora["repo"], lora["revision"], lora["file"], hubs)
    if path is None:
        return ("%s is not in %s (run bin/seed-edit-setup --lora %s)" % (lora["file"], " or ".join(hubs), lora["id"]),
                None)
    if lora.get("user"):
        import seed_lora_registry
        problem = seed_lora_registry.downloaded_problem(lora, path)
        if problem is not None:
            return problem, None
    return None, path


def qwen_model_problem(entry):
    """Seed models SQ16: (problem, paths) of a registry model; paths is {"model_path", "builtin_lora"}
    for a ready mflux entry, else {}."""
    if entry["backend"] == "diffusers":
        return bf16_problem(), {}
    problem = mflux_env_problem(entry)
    if problem is not None:
        return problem, {}
    problem, model_path, builtin_lora = weights_problem(entry, qwen_hubs())
    if problem is not None:
        return problem, {}
    problem = modules_problem(["PIL", "psutil", "torch", "transformers"])
    if problem is not None:
        return problem, {}
    return None, {"model_path": model_path, "builtin_lora": builtin_lora}


def entry_floor(entry, references=1):
    """The memory floor in GiB of a registry entry editing with references images (extra references spec XR9):
    memory_gib, plus reference_gib for every reference image above two."""
    return entry["memory_gib"] + entry["reference_gib"] * max(0, references - 2)


def memory_problem(entry, references=1):
    """Seed models SQ16: None when this host's total memory reaches the entry's floor (with references images,
    extra references spec XR9), else why not."""
    t = total_gib()
    if t is None:
        return "cannot read this host's memory size"
    floor = entry_floor(entry, references)
    if t < floor:
        return "needs a host with at least %g GiB of memory (this host has %.1f GiB)" % (floor, t)
    return None


def wait_for_memory(floor, label, tag="seed-edit"):
    """SG13 step 4, qwen edit models QE7: wait up to AVAIL_WAIT_S for floor GiB available, else
    Unavailable. tag starts the waiting line (seed-edit, ltx-movie)."""
    now = avail_gib()
    if now >= floor:
        return
    print("%s: waiting up to %d s for %g GiB available (now %.1f GiB)" % (tag, AVAIL_WAIT_S, floor, now), flush=True)
    deadline = time.monotonic() + AVAIL_WAIT_S
    while True:
        now = avail_gib()
        if now >= floor:
            return
        if time.monotonic() >= deadline:
            raise Unavailable("only %.1f GiB available after waiting %d s; %s needs %g GiB; free memory and retry"
                              % (now, AVAIL_WAIT_S, label, floor))
        time.sleep(5)


# ---------------------------------------------------------------------------
# The child (SG21, qwen edit models QE8, QE9)
# ---------------------------------------------------------------------------

def _kill_group(pid):
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except OSError:
        pass


def run_child(argv, env, on_line, timeout_s, log_path=None):
    """SG21, qwen edit models QE8: run a Qwen child in its own session with a timeout_s timer that
    SIGKILLs its process group; echo each line to stdout (and append it to log_path when given) and
    pass it to on_line without its newline. Text mode reads with universal newlines, so a progress
    bar's carriage return also ends a line and never hides a result line. Returns (exit code, True
    when the timer killed the child); any other SIGKILL (a memory-pressure kill) is an ordinary -9
    exit. The child is killed if this function exits early (an exception in on_line, or an
    interrupt)."""
    global CHILD
    proc = subprocess.Popen(argv, cwd=WS, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            bufsize=1, start_new_session=True)
    CHILD = proc
    timed_out = threading.Event()

    def on_timeout():
        if proc.poll() is None:
            timed_out.set()
            _kill_group(proc.pid)

    timer = threading.Timer(timeout_s, on_timeout)
    timer.daemon = True
    timer.start()
    log = None
    try:
        if log_path is not None:
            log = open(log_path, "a", encoding="utf-8")
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if log is not None:
                log.write(line)
                log.flush()
            on_line(line.rstrip("\n"))
        return proc.wait(), timed_out.is_set()
    finally:
        timer.cancel()
        if proc.poll() is None:
            _kill_group(proc.pid)
            proc.wait()
        proc.stdout.close()
        if log is not None:
            log.close()
        CHILD = None


def kill_running_child():
    """Qwen edit models QE9: SIGKILL the running Qwen child's process group, if there is one."""
    if CHILD is not None:
        _kill_group(CHILD.pid)


# ---------------------------------------------------------------------------
# The selection (qwen edit models Section 2.3, 2.4)
# ---------------------------------------------------------------------------

def check_lora_args(values, entry, flag="--lora"):
    """bin/seed-edit's check_loras (seed models SQ12 rows 12-16) with the flag name as a parameter:
    the cleaned [{"id", "scale"}] in registry order, or SelectionError."""
    loras = []
    for value in values:
        match = re.match(r"^([a-z0-9-]+)=(.*)$", value)
        if not match:
            raise SelectionError("%s must be ID=SCALE (got %s)" % (flag, value))
        lora_id, text = match.group(1), match.group(2)
        known = seedgen.qwen_lora_ids()
        if lora_id not in known:
            raise SelectionError("%s: unknown LoRA %s; known: %s" % (flag, lora_id, ", ".join(known)))
        if any(item["id"] == lora_id for item in loras):
            raise SelectionError("%s %s is given twice" % (flag, lora_id))
        lora = seedgen.qwen_lora(lora_id)
        if lora["family"] != entry["family"]:
            raise SelectionError("%s %s is for %s, not %s" % (flag, lora_id, seedgen.QWEN_FAMILIES[lora["family"]],
                                                              entry["label"]))
        if entry["backend"] == "diffusers":
            raise SelectionError("%s %s: " % (flag, lora_id) + seedgen.NO_LORAS_MSG % entry["id"])
        try:
            scale = float(text)
        except ValueError:
            scale = None
        if scale is None or not 0 < scale <= seedgen.SCALE_MAX:
            raise SelectionError("%s %s scale must be a number above 0 and at most 2" % (flag, lora_id))
        loras.append({"id": lora_id, "scale": scale})
    return seedgen.registry_order(loras)


def cli_selection(model_arg, lora_args, model_flag="--qwen-model", lora_flag="--lora"):
    """(model_id, loras) of a tool's edit-model options, or SelectionError (qwen edit models QE10)."""
    if model_arg is None:
        if lora_args is not None:
            raise SelectionError("%s needs %s" % (lora_flag, model_flag))
        return seedgen.DEFAULT_QWEN_MODEL, seedgen.default_loras(seedgen.DEFAULT_QWEN_MODEL)
    if model_arg not in MODEL_IDS:
        raise SelectionError("%s must be one of %s" % (model_flag, ", ".join(MODEL_IDS)))
    return model_arg, check_lora_args(lora_args or [], seedgen.qwen_model(model_arg), lora_flag)


def settings(model_id, loras):
    return seedgen.qwen_settings(model_id, loras)


def selection_of(edit):
    """(model_id, [{"id", "scale"}]) of a recorded settings block."""
    return edit["qwen_model"]["id"], [{"id": l["id"], "scale": l["scale"]} for l in edit["loras"]]


def label(model_id):
    return seedgen.qwen_model(model_id)["label"]


def multiple(model_id):
    return seedgen.qwen_model(model_id)["multiple"]


def memory_floor(model_id, references=1):
    return entry_floor(seedgen.qwen_model(model_id), references)


def max_references(model_id):
    """The most reference images one edit job of model_id may list (extra references spec XR8)."""
    return seedgen.qwen_model(model_id)["max_references"]


def reference_memory_problem(model_id, references):
    """None when this host's total memory reaches model_id's floor with references images (extra references spec
    XR9), else the refusal text."""
    entry = seedgen.qwen_model(model_id)
    problem = memory_problem(entry, references)
    if problem is None:
        return None
    return "%s with %d reference images is unavailable: %s" % (entry["label"], references, problem)


def split_extra_ref(value):
    """(path, caption) of one --extra-ref value, PATH or PATH:CAPTION (extra references spec Decision 8): the whole
    value when it is an existing file (no caption), else split at its last ":". The caption is stripped, then of
    trailing "." and whitespace; an empty caption is None. Raises SelectionError with the refusal text."""
    path, caption = value, None
    if not os.path.isfile(value) and ":" in value:
        path, caption = value.rsplit(":", 1)
    if not os.path.isfile(path):
        raise SelectionError("--extra-ref %s: no such image file (the form is PATH or PATH:CAPTION, and a caption "
                             "cannot contain ':')" % value)
    if caption is not None:
        caption = caption.strip().rstrip(".").strip() or None
    if caption is not None and (len(caption) > lib.EXTRA_REFS_CAPTION_MAX
                                or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in caption)):
        raise SelectionError("--extra-ref %s: the caption must be at most 60 characters with no control characters"
                             % value)
    return path, caption


def extra_refs_cap_problem(model_id, count):
    """None when one edit of model_id can take its own picture and count reference images, else the refusal text."""
    if count == 0:
        return None
    cap = max_references(model_id)
    if cap == 1:
        return ("--extra-ref: %s reads only the first input image, so it takes no reference images; choose a qwen21 "
                "model (up to 9) or qwen2511-bf16 (up to 2)" % label(model_id))
    if 1 + count > cap:
        return ("--extra-ref: %s takes at most %d pictures per edit (the picture it edits, then the reference "
                "images); give at most %d --extra-ref" % (label(model_id), cap, cap - 1))
    return None


def reference_sentence(captions, first):
    """The pictures part of a reference prompt: "Picture N, the Nth input image, shows CAPTION" (EXTRA_REFS_NO_CAPTION
    for a None caption) per caption, numbered from first + 1 and joined with "; ", with no ending."""
    return "; ".join("Picture %d, the %s input image, %s" % (k, EXTRA_REFS_ORDINALS[k - 1],
                                                             "shows " + c if c else EXTRA_REFS_NO_CAPTION)
                     for k, c in enumerate(captions, start=first + 1))


def child_timeout(n_jobs):
    return max(CHILD_TIMEOUT_S, JOB_TIMEOUT_S * n_jobs)


def multi_reference_problem(model_id):
    """Why model_id cannot edit with several reference images in one job, or None (cast refs spec CR1)."""
    return MULTI_REFERENCE_REFUSED.get(model_id)


def jobs_timeout(jobs):
    """The child timeout for jobs (cast refs spec CR2): child_timeout(len(jobs)) when no job lists more than one
    source; a job whose "sources" lists n >= 2 images counts MULTI_REFERENCE_TIMEOUT_FACTOR x n / 2 jobs (6 for two,
    as before, and 30 for ten; extra references spec XR10)."""
    weight = 0
    for job in jobs:
        n = len(job.get("sources") or ())
        weight += MULTI_REFERENCE_TIMEOUT_FACTOR * n // 2 if n > 1 else 1
    return max(CHILD_TIMEOUT_S, JOB_TIMEOUT_S * weight)


def generator_text(model_id, loras):
    """The manifest "generator" string of a selection; the legacy model keeps today's exact text."""
    if model_id == LEGACY_EDIT_MODEL:
        return "%s + %s, %d steps" % (EDIT_MODEL, EDIT_LORA_FILE, EDIT_STEPS)
    entry, chosen = seedgen.qwen_model(model_id), seedgen.qwen_settings(model_id, loras)
    listed = ", ".join("%s@%g" % (l["id"], l["scale"]) for l in chosen["loras"]) or "none"
    return "%s (%s) + LoRAs %s, %d steps" % (entry["label"], entry["repo"], listed, chosen["steps"])


def install_problem(model_id, loras):
    """(None, paths) when the selection is installed, else (refusal text, {}); paths is
    {"model_path", "builtin_lora", "lora_paths"} ({} entries for the diffusers model). The texts are
    bin/seed-edit's SQ21 steps 1-2."""
    entry = seedgen.qwen_model(model_id)
    problem, paths = qwen_model_problem(entry)
    if problem is not None:
        return "%s is unavailable: %s" % (entry["label"], problem), {}
    if loras and entry["backend"] == "diffusers":
        return seedgen.NO_LORAS_MSG % entry["id"], {}          # custom edit LoRAs spec CL27
    lora_paths = []
    for item in seedgen.registry_order(loras):
        lora = seedgen.qwen_lora(item["id"])
        if lora is None:
            return "LoRA %s is unavailable: %s" % (item["id"], seedgen.REMOVED_MSG), {}
        problem, path = lora_problem(lora, qwen_hubs())
        if problem is not None:
            return "LoRA %s is unavailable: %s" % (lora["label"], problem), {}
        lora_paths.append(path)
    return None, dict(paths, lora_paths=lora_paths)


def selection_problem(model_id, loras):
    """None when the selection can run on this host (its total memory reaches the entry's memory_gib
    and it is installed), else the refusal text. Memory first, as the probe (seed models SQ18)."""
    entry = seedgen.qwen_model(model_id)
    memory = memory_problem(entry)
    if memory is not None:
        return "%s is unavailable: %s" % (entry["label"], memory)
    return install_problem(model_id, loras)[0]


# ---------------------------------------------------------------------------
# run_jobs (qwen edit models QE13-QE16)
# ---------------------------------------------------------------------------

def run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job"):
    """Run one Qwen edit child over jobs and screen every output (qwen edit models spec QE13-QE16). A job may also
    carry "sources", the list of its reference images in order, whose first item is its "source" (cast refs spec
    CR3); the child then edits with every listed image. Every job's prompt first gets the triggers of the
    selected LoRAs in front (movie_ui_seedgen.trigger_prompt, custom edit LoRAs spec CL28), so the child, content
    safety and mflux_spec.json see the triggered text; the callers' job dicts are not changed."""
    entry = seedgen.qwen_model(model_id)
    jobs = [dict(job, prompt=seedgen.trigger_prompt(job["prompt"], loras)) for job in jobs]
    refused = multi_reference_problem(model_id)
    if refused is not None and any(len(job.get("sources") or ()) > 1 for job in jobs):
        raise Unavailable("%s cannot edit with several reference images: %s" % (entry["label"], refused))
    for job in jobs:
        if len(job.get("sources") or ()) > entry["max_references"]:      # extra references XR8
            raise Unavailable("%s takes at most %d reference images per edit; job %d lists %d"
                              % (entry["label"], entry["max_references"], job["n"], len(job["sources"])))
    problem, paths = install_problem(model_id, loras)
    if problem is not None:
        raise Unavailable(problem)
    os.makedirs(work_dir, exist_ok=True)
    chosen = seedgen.qwen_settings(model_id, loras)
    by_n = dict((job["n"], job) for job in jobs)
    done = {}

    def finish(n, status, seconds):
        done[n] = (status, seconds)
        if on_result is not None:
            on_result({"n": n, "output_path": by_n[n]["output_path"], "status": status, "seconds": seconds})

    if entry["backend"] == "diffusers":
        first = jobs[0]["source"]
        spec_jobs = []
        for job in jobs:
            item = {"prompt": job["prompt"], "output_path": job["stage_path"], "seed": job["seed"],
                    "width": width, "height": height}
            if job["source"] != first:
                item["image"] = job["source"]
            if "sources" in job:
                item["images"] = list(job["sources"])     # cast refs CR3
            spec_jobs.append(item)
        spec_path = os.path.join(work_dir, "qwenedit_spec.json")
        lib.write_json_atomic(spec_path, {
            "image": first, "model": EDIT_MODEL, "lora_repo": EDIT_LORA_REPO, "lora_file": EDIT_LORA_FILE,
            "steps": EDIT_STEPS, "true_cfg": EDIT_TRUE_CFG, "skill": skill, "jobs": spec_jobs,
            "report_path": os.path.join(work_dir, "qwenedit_report.json")})
        by_stage = dict((os.path.basename(job["stage_path"]), job["n"]) for job in jobs)
        script = os.environ.get("SEED_EDIT_QWENEDIT_SCRIPT") or os.path.join(WS, "character_dataset.py")
        argv = [sys.executable, script, "qwenedit", "--spec", spec_path]
        env = dict(os.environ, PYTHONUNBUFFERED="1")

        def handle(line):
            match = QWENEDIT_LINE_RE.match(line)
            n = by_stage.get(match.group(1)) if match else None
            if n is None or n in done:
                return
            if match.group(2) == "ok":
                os.replace(by_n[n]["stage_path"], by_n[n]["output_path"])
            finish(n, match.group(2), float(match.group(3)))
    else:
        import content_safety
        from PIL import Image
        builtin = entry["builtin_lora"]
        ordered = seedgen.registry_order(loras)
        spec_path = os.path.join(work_dir, "mflux_spec.json")

        def spec_job(job):
            item = {"n": job["n"], "seed": job["seed"], "prompt": job["prompt"], "source": job["source"],
                    "output_path": job["stage_path"]}
            if "sources" in job:
                item["sources"] = list(job["sources"])    # cast refs CR3
            return item

        lib.write_json_atomic(spec_path, {
            "family": entry["family"], "model_path": paths["model_path"],
            "lora_paths": ([paths["builtin_lora"]] if builtin is not None else []) + paths["lora_paths"],
            "lora_scales": ([builtin["scale"]] if builtin is not None else []) + [item["scale"] for item in ordered],
            "width": width, "height": height, "steps": chosen["steps"], "guidance": MFLUX_GUIDANCE,
            "scheduler": chosen["scheduler"],
            "jobs": [spec_job(job) for job in jobs]})
        argv = [mflux_python(), os.path.join(WS, "seed_edit_mflux_child.py"), "--spec", spec_path]
        env = seedgen.hf_child_env(os.environ, PYTHONUNBUFFERED="1", HF_HUB_OFFLINE="1")

        def handle(line):
            match = MFLUX_LINE_RE.match(line)
            n = int(match.group(1)) if match else None
            if n not in by_n or n in done:
                return
            job = by_n[n]
            with Image.open(job["stage_path"]) as img:
                rgb = img.convert("RGB")
            try:
                content_safety.assert_image_safe(rgb, skill=skill, prompt=job["prompt"])
            except content_safety.ContentSafetyError:
                os.remove(job["stage_path"])
                finish(n, "blocked", float(match.group(2)))
                return
            os.replace(job["stage_path"], job["output_path"])
            finish(n, "ok", float(match.group(2)))

    last = [""]

    def on_line(line):
        if line.strip():
            last[0] = line.strip()
        handle(line)

    timeout = jobs_timeout(jobs)
    code, timed_out = run_child(argv, env, on_line, timeout, log_path)
    failure = None
    if timed_out:
        failure = "%s child timed out after %d s" % (entry["label"], timeout)
    elif code != 0:
        failure = "%s child exited %d: %s" % (entry["label"], code, last[0] or "-")
    else:
        missing = [job["n"] for job in jobs if job["n"] not in done]
        if missing:
            failure = "%s child exited 0 without finishing %s %d" % (entry["label"], noun, missing[0])
    for job in jobs:
        if job["n"] not in done and os.path.exists(job["stage_path"]):
            os.remove(job["stage_path"])      # plan ruling R4: a failed job leaves no staged file (QE13)
    results = [{"n": job["n"], "output_path": job["output_path"],
                "status": done[job["n"]][0] if job["n"] in done else "failed",
                "seconds": done[job["n"]][1] if job["n"] in done else None} for job in jobs]
    return results, failure


# ---------------------------------------------------------------------------
# Text-to-image (character/location engine spec 2.2)
# ---------------------------------------------------------------------------

def text_to_image_problem(model_id):
    """None when registry model model_id can make a picture from text alone, else the refusal text."""
    return seedgen.text_to_image_error(model_id)


def text_jobs(items):
    """run_jobs job dicts for Qwen text-to-image: one per item {"prompt", "seed", "output_path", ...} (other keys
    ignored), numbered from 1, with no reference image ("source" None, "sources" []), staged as
    <output stem>.pending.png. The items are not changed."""
    return [{"n": i, "seed": item["seed"], "prompt": item["prompt"], "source": None, "sources": [],
             "stage_path": os.path.splitext(item["output_path"])[0] + ".pending.png",
             "output_path": item["output_path"]} for i, item in enumerate(items, 1)]


def run_text_jobs(model_id, loras, items, width, height, skill, log_path):
    """Run text_jobs(items) in one Qwen child (run_jobs, work directory log_path without ".log", logged to
    log_path) and return (report, failure): report is {"jobs": [{"output_path", "status", "seconds"}]} in items
    order (run_edit_child's shape), failure None or run_jobs's failure text. Raises Unavailable when model_id
    cannot make a picture from text alone, or as run_jobs does."""
    problem = text_to_image_problem(model_id)
    if problem is not None:
        raise Unavailable(problem)
    results, failure = run_jobs(model_id, loras, text_jobs(items), width, height, skill, log_path[:-len(".log")],
                                log_path=log_path)
    return {"jobs": [{"output_path": r["output_path"], "status": r["status"], "seconds": r["seconds"]}
                     for r in results]}, failure
