"""Tests for the location library's dataset builder and trainer (docs/superpowers/specs/
2026-10-29-location-lora-design.md, Sections 2.5-2.12 and 3.2-3.4, test table 6.5: LD1-LD24, with
the plan's Review Focus pins): location_dataset.py, and the qwenedit child extension in
character_dataset.py (LD18), and the yield spec LYD1-LYD15.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_location_dataset.py
Stdlib plus pytest and PIL. No test reads the real HOME, renders, trains, runs Z-Image or the
editor, contacts a model server or touches port 8178: vlm_call, vlm_ready, story_server,
restore_story_server, wait_for_avail, wait_for_vlm, story_server_state, busy_process, free_gib,
edit_models_missing, run_logged, run_zimage_child, run_edit_child, SKILL.generate_video and
psutil.virtual_memory are fakes (the patterns of tests/test_character_dataset.py:579-641 and
:968-998), and every library lives under tmp_path (HOME, CHARACTER_LIBRARY_DIR,
LOCATION_LIBRARY_DIR and LORA_CATALOG_DIR). Real ffmpeg/ffprobe wrap the kept stills, as the
character tests do.
"""

import argparse
import importlib.machinery
import json
import os
import re
import subprocess
import sys
import types

import pytest
from PIL import Image

WS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tests"))

import character_dataset  # noqa: E402
import location_testutil as lt  # noqa: E402
import qwen_edit  # noqa: E402
import story_engine_testutil as seu  # noqa: E402
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, LORAS_TEXT, clv_write_registry  # noqa: E402

ld = importlib.machinery.SourceFileLoader(
    "location_dataset_for_tests", os.path.join(WS, "location_dataset.py")).load_module()
ll = ld.location_lib


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    return seu.set_story_env(monkeypatch, tmp_path)


# --- LD18: the qwenedit child takes a per-job image and a spec skill (L1.8) -----------------

def _fake_edit_stack(monkeypatch, calls):
    """Fake torch, diffusers, huggingface_hub and content_safety for child_qwenedit (as
    tests/test_character_dataset.py's test_d44_child_qwenedit); records pipe calls, the screen's
    skill and every Image.open path."""

    class _Blocked(Exception):
        pass

    class _Generator(object):
        def __init__(self, device):
            pass

        def manual_seed(self, seed):
            self.seed = seed
            return self

    class _Pipe(object):
        def to(self, device):
            return self

        def load_lora_weights(self, path):
            calls["lora"] = path

        def set_progress_bar_config(self, **kwargs):
            pass

        def __call__(self, **kwargs):
            calls["pipe"].append(kwargs)
            return types.SimpleNamespace(images=[Image.new("RGB", (kwargs["width"],
                                                                  kwargs["height"]), (0, 255, 0))])

    def _assert_safe(image, skill, prompt):
        calls["skills"].append(skill)

    fake_torch = types.ModuleType("torch")
    fake_torch.Generator = _Generator
    fake_torch.bfloat16 = "bf16"
    fake_torch.backends = types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: True))
    fake_diffusers = types.ModuleType("diffusers")
    fake_diffusers.QwenImageEditPlusPipeline = types.SimpleNamespace(
        from_pretrained=lambda model, **kwargs: _Pipe())
    fake_hub = types.ModuleType("huggingface_hub")
    fake_hub.hf_hub_download = lambda repo, name, local_files_only: "/cache/%s/%s" % (repo, name)
    fake_safety = types.ModuleType("content_safety")
    fake_safety.ContentSafetyError = _Blocked
    fake_safety.assert_image_safe = _assert_safe
    for name, module in (("torch", fake_torch), ("diffusers", fake_diffusers),
                         ("huggingface_hub", fake_hub), ("content_safety", fake_safety)):
        monkeypatch.setitem(sys.modules, name, module)
    real_open = Image.open

    def _open(path, *args, **kwargs):
        calls["opened"].append(path)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(character_dataset.Image, "open", _open)


def test_ld18_the_qwenedit_child_takes_a_per_job_image_and_skill(tmp_path, monkeypatch):
    a, b = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    Image.new("RGB", (300, 200), (10, 20, 30)).save(a)
    Image.new("RGB", (200, 300), (40, 50, 60)).save(b)

    def _spec(name, jobs, **extra):
        spec = dict({"image": a, "model": "M", "lora_repo": "R", "lora_file": "F.safetensors",
                     "steps": 8, "true_cfg": 1.0,
                     "report_path": str(tmp_path / ("%s.report.json" % name)), "jobs": jobs},
                    **extra)
        path = str(tmp_path / ("%s.spec.json" % name))
        with open(path, "w") as f:
            json.dump(spec, f)
        return path

    def _job(k, image=None):
        job = {"prompt": "edit %d" % k, "output_path": str(tmp_path / ("out_%d.png" % k)),
               "seed": 5, "width": 64, "height": 40}
        if image is not None:
            job["image"] = image
        return job

    calls = {"pipe": [], "skills": [], "opened": [], "lora": None}
    _fake_edit_stack(monkeypatch, calls)
    path = _spec("loc", [_job(1, a), _job(2, b), _job(3, a), _job(4, b)], skill="location_edit")
    assert character_dataset.main(["qwenedit", "--spec", path]) == 0
    assert calls["opened"] == [a, b]
    assert [c["image"][0].size for c in calls["pipe"]] == [(300, 200), (200, 300), (300, 200),
                                                         (200, 300)]
    assert calls["skills"] == ["location_edit"] * 4
    with open(str(tmp_path / "loc.report.json")) as f:
        assert [j["status"] for j in json.load(f)["jobs"]] == ["ok"] * 4
    # A character-shaped spec (no per-job image, no skill) behaves exactly as before.
    calls.update(pipe=[], skills=[], opened=[])
    path = _spec("char", [_job(5), _job(6)])
    assert character_dataset.main(["qwenedit", "--spec", path]) == 0
    assert calls["opened"] == [a]
    assert [c["image"][0].size for c in calls["pipe"]] == [(300, 200), (300, 200)]
    assert calls["skills"] == ["character_edit"] * 2
    assert [(c["prompt"], c["num_inference_steps"], c["true_cfg_scale"], c["generator"].seed)
            for c in calls["pipe"]] == [("edit 5", 8, 1.0, 5), ("edit 6", 8, 1.0, 5)]


# --- Task 4 helpers: the create/regenerate fakes (spec 6.2) ---------------------------------

PASS = {"match_score": 9, "people_visible": False, "shot": "wide shot", "time_of_day": "dusk",
        "weather": "fog"}


class _Fakes(object):
    """The spec 6.2 fakes for create, regenerate and edit: a VLM that answers describe replies in
    order and check replies by still number (replies[n] is a dict, a string sent as is, an
    exception raised, or a list of those, one per attempt; default PASS), the story server, every
    gate, and image children that write 1024x640 solid PNGs for their jobs (except the 1-based
    job numbers in skip, which are blocked) or raise child_error. image_data_url is replaced by
    "file:<path>", so a check call names its still.

    Yield spec 7.2: skip_n blocks still numbers (from a job's output_path) in every child call;
    rounds, a list of replies dicts, answers a check from rounds[min(max(child calls so far, 1),
    len(rounds)) - 1], so the last dict repeats; child_error_at raises child_error only on that
    1-based child call; existed gets, per child call, whether each job's output existed before
    the call."""

    def __init__(self, monkeypatch, replies=None, describe=(), skip=(), child_error=None,
                 missing=(), vlm_up=True, skip_n=(), rounds=None, child_error_at=None):
        self.replies, self.describe = dict(replies or {}), list(describe)
        self.vlm_calls, self.server_calls, self.child_specs = [], [], []
        self.skip, self.child_error, self.missing = set(skip), child_error, list(missing)
        self.skip_n, self.rounds, self.child_error_at = set(skip_n), rounds, child_error_at
        self.existed = []
        self.attempt = 0
        fakes = self

        def _vlm(parts, max_tokens=600):
            fakes.vlm_calls.append(parts)
            if _kind(parts) == "describe":
                return fakes.describe.pop(0)
            fakes.attempt = fakes.attempt + 1 if _kind(parts) == "retry" else 0
            url = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"][-1]
            replies = fakes.replies if fakes.rounds is None else fakes.rounds[
                min(max(len(fakes.child_specs), 1), len(fakes.rounds)) - 1]
            reply = replies.get(int(re.search(r"loc_(\d+)\.png$", url).group(1)), PASS)
            if isinstance(reply, list):
                reply = reply[min(fakes.attempt, len(reply) - 1)]
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply)

        def _child(spec, loc_dir, step):
            fakes.child_specs.append((json.loads(json.dumps(spec)), step))
            fakes.existed.append([os.path.exists(job["output_path"]) for job in spec["jobs"]])
            if fakes.child_error is not None and (
                    fakes.child_error_at is None or fakes.child_error_at == len(fakes.child_specs)):
                raise fakes.child_error
            jobs = []
            for i, job in enumerate(spec["jobs"], 1):
                n = int(re.search(r"loc_(\d+)\.png$", job["output_path"]).group(1))
                if i in fakes.skip or n in fakes.skip_n:
                    jobs.append({"output_path": job["output_path"], "status": "blocked",
                                 "seconds": 0.0})
                    continue
                if "image" in job:
                    assert os.path.isfile(job["image"]), job["image"]
                Image.new("RGB", (job["width"], job["height"]), (60, 90, 120)).save(
                    job["output_path"])
                jobs.append({"output_path": job["output_path"], "status": "ok", "seconds": 1.0})
            return {"jobs": jobs, "injected_lora_modules": None}

        monkeypatch.setattr(character_dataset, "image_data_url",
                            lambda path, max_side=768: "file:" + path)
        monkeypatch.setattr(character_dataset, "vlm_call", _vlm)
        monkeypatch.setattr(character_dataset, "run_zimage_child", _child)
        monkeypatch.setattr(character_dataset, "run_edit_child", _child)
        monkeypatch.setattr(character_dataset, "edit_models_missing", lambda: list(fakes.missing))
        monkeypatch.setattr(character_dataset, "edit_selection_problem", lambda model_id, loras: None)
        monkeypatch.setattr(character_dataset, "restore_story_server",
                            lambda wait=False: fakes.server_calls.append(
                                "restore-wait" if wait else "restore") or 0)
        monkeypatch.setattr(character_dataset, "story_server",
                            lambda cmd: fakes.server_calls.append(cmd) or 0)
        monkeypatch.setattr(character_dataset, "wait_for_vlm", lambda timeout_s: True)
        monkeypatch.setattr(character_dataset, "wait_for_avail", lambda gib, timeout_s: True)
        monkeypatch.setattr(character_dataset, "vlm_ready", lambda: vlm_up)
        monkeypatch.setattr(character_dataset, "busy_process", lambda: None)
        monkeypatch.setattr(character_dataset, "story_server_state", lambda: "STOPPED")
        monkeypatch.setattr(character_dataset, "free_gib", lambda path: 100.0)

    def checks(self):
        """The first attempt of every check call, in order: (prompt text, image urls)."""
        out = []
        for parts in self.vlm_calls:
            if _kind(parts) == "check":
                out.append((parts[0]["text"],
                            [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]))
        return out


def _kind(parts):
    """"describe" (a describe or shorten call), "retry" (a check retry) or "check"."""
    text = parts[0]["text"]
    if text == ld.DESCRIBE_PROMPT or text.startswith("Shorten this place description"):
        return "describe"
    if parts[-1]["type"] == "text" and parts[-1]["text"].startswith(
            "Your previous reply was rejected"):
        return "retry"
    return "check"


def _create_args(name="harbour-street", **kw):
    args = dict(command="create", name=name, description=None, photos=None, trigger=None,
                seed=None, force=False, regenerate=False, new_seed=False)
    args.update(kw)
    return argparse.Namespace(**args)


def _photos(tmp_path, count, size=(800, 500), start=0):
    """count distinct solid photos (each a different colour), as absolute paths."""
    out = []
    for k in range(start, start + count):
        path = str(tmp_path / ("photo_in_%02d.png" % k))
        Image.new("RGB", size, (k * 9 % 256, 255 - k * 7 % 256, 40)).save(path)
        out.append(path)
    return out


def _record(env, name="harbour-street"):
    return ll.load_location(name)


def _manifest(env, name="harbour-street"):
    with open(os.path.join(env["locations"], name, "manifest.json")) as f:
        return json.load(f)


def _err_line(capsys):
    return capsys.readouterr().err.strip().splitlines()[-1]


# --- LD1, LD2, LD3: the literals and the check validator (L1.5-L1.9) ------------------------

def test_ld1_the_24_variants_and_gen_prompt():
    views = ["Extreme wide establishing shot", "Wide shot from a high vantage point",
             "Ground-level view looking along the length", "Low-angle upward view",
             "Medium shot of a single detail", "Close-up of a surface texture or sign"]
    times = [("dawn", "clear"), ("midday", "overcast"), ("golden hour", "fog"), ("night", "fog"),
             ("midday", "clear"), ("dusk", "overcast"), ("dawn", "fog"), ("night", "rain"),
             ("golden hour", "clear"), ("midday", "rain"), ("dusk", "fog"), ("night", "clear"),
             ("midday", "overcast"), ("dawn", "overcast"), ("dusk", "rain"), ("golden hour", "fog"),
             ("midday", "overcast"), ("golden hour", "rain"), ("night", "clear"), ("dawn", "rain"),
             ("dawn", "clear"), ("dusk", "fog"), ("golden hour", "overcast"), ("night", "rain")]
    assert ld.VARIANTS == [(views[k // 4],) + times[k] for k in range(24)]
    counts = dict((t, sum(1 for v in ld.VARIANTS if v[1] == t)) for t in ld.TIMES)
    assert counts == {"dawn": 5, "midday": 5, "golden hour": 5, "dusk": 4, "night": 5}
    assert dict((w, sum(1 for v in ld.VARIANTS if v[2] == w)) for w in ld.WEATHERS) == {
        "clear": 6, "overcast": 6, "rain": 6, "fog": 6, "snow": 0}
    for view in views:
        assert len(set(v[1] for v in ld.VARIANTS if v[0] == view)) == 4
    assert ld.TIMES == ("dawn", "midday", "golden hour", "dusk", "night")
    assert ld.WEATHERS == ("clear", "overcast", "rain", "fog", "snow")
    assert ld.STYLE == "photorealistic live-action film still, natural light"
    d = lt.HARBOUR_DESC
    assert ld.gen_prompt(*(ld.VARIANTS[0] + (d,))) == (
        "Extreme wide establishing shot of %s, at dawn, under a clear sky, empty of people. "
        "photorealistic live-action film still, natural light." % d)
    assert ld.gen_prompt(*(ld.VARIANTS[10] + (d,))) == (
        "Ground-level view looking along the length of %s, at dusk, in fog, empty of people. "
        "photorealistic live-action film still, natural light." % d)
    assert ld.gen_prompt(*(ld.VARIANTS[23] + (d,))) == (
        "Close-up of a surface texture or sign of %s, at night, in the rain, empty of people. "
        "photorealistic live-action film still, natural light." % d)


def test_ld2_the_section_2_literals():
    assert ld.EDIT_PROMPT == (
        "Re-shoot this exact place as a %s, %s, %s: move the camera so the viewpoint clearly "
        "differs from this photo. Keep its buildings, rooms, structures, furniture, fixtures, "
        "decor, ground or floor, signs, materials and colours the same. If the place is "
        "indoors, show the time of day and the weather through any windows and in its light. No "
        "people anywhere in the image. Photorealistic live-action film still, natural light.")
    assert ld.EDIT_CONDITIONS == [
        ("at dusk", "under a clear sky"), ("at night", "in light rain"),
        ("at dawn", "in thick fog"), ("at midday", "under an overcast sky"),
        ("at golden hour", "under a clear sky"), ("at night", "under a clear sky"),
        ("at midday", "in winter with fresh snow on the ground"), ("at dusk", "in heavy rain"),
        ("at dawn", "under an overcast sky"),
        ("at golden hour", "in autumn with fallen leaves on the ground"),
        ("at midday", "in light fog"), ("at night", "in fog"), ("at dawn", "under a clear sky"),
        ("at dusk", "under an overcast sky"), ("at midday", "in the rain"),
        ("at golden hour", "in light haze"), ("at night", "in winter with snow falling"),
        ("at dawn", "in light rain"), ("at midday", "in summer under a clear sky"),
        ("at dusk", "in fog"), ("at golden hour", "under an overcast sky"),
        ("at night", "in heavy rain"), ("at midday", "in spring under a clear sky")]
    assert len(ld.EDIT_CONDITIONS) == 23
    assert ld.EDIT_VIEWS[0] == "wide shot from further back"
    assert ld.EDIT_VIEWS[22] == "close-up of a material or texture"
    assert len(ld.EDIT_VIEWS) == 23 and len(set(ld.EDIT_VIEWS)) == 23
    assert not any(v[0] in "aeiou" for v in ld.EDIT_VIEWS)      # "as a %s" reads correctly
    assert ld.DESCRIBE_PROMPT == (
        'These photos show one place. Describe it for an image generator that must redraw the '
        'same place recognisably from many viewpoints, at any time of day and in any weather. '
        'Reply with only a JSON object with one key. "description": one noun phrase of 15 to 40 '
        'words that starts with "a", "an" or "the" and captures only the place\'s persistent '
        'features: its architecture and structures, furniture, fixtures and decor, materials '
        'and surfaces, signage, colour palette, era and the ground or floor. Leave out people, '
        'vehicles, animals, the time of day, the weather, the lighting, the season, the camera '
        'and the image style. Use commas, not full stops.')
    assert ld.DESCRIBE_SHORTEN == (
        'Shorten this place description to one noun phrase of 20 to 35 words that starts with '
        '"a", "an" or "the". Keep the architecture, furniture and decor, materials, signage, '
        'palette, era and ground or floor; '
        'drop repetition and the least distinctive details; use commas and no full stops. Reply '
        'with only a JSON object with one key, "description": the shortened phrase.\n\n'
        'Description: %s')
    assert ld.DESCRIBE_RETRY == (
        'Your previous reply was rejected: %s. Previous reply: %s\n'
        'Reply again with only the JSON object. Keep "description" one noun phrase of 15 to 40 '
        'words starting with "a", "an" or "the", with commas and no full stops.')
    keys = ('"people_visible": true when any person or part of a person is visible anywhere in '
            'the image, else false. "shot": exactly one of extreme wide shot, wide shot, medium '
            'shot, medium close-up, close-up, extreme close-up. "time_of_day": exactly one of '
            'dawn, midday, golden hour, dusk, night. "weather": exactly one of clear, overcast, '
            'rain, fog, snow.')
    assert ld.CHECK_TEXT_PROMPT == (
        'The image is a candidate picture of this place: @@DESCRIPTION@@. Reply with only a JSON '
        'object with five keys. "match_score": an integer from 1 to 10 for how clearly the image '
        'shows this place, with its architecture, furniture, fixtures and decor, materials, '
        'signage, palette, era and ground or floor, '
        'where 10 is unmistakably this place and 1 is a different place. ' + keys)
    photo_keys = ('"people_visible": true when any person or part of a person is visible '
                  'anywhere in the candidate (the second image), else false; people in the '
                  'reference (the first image) do not count. "shot", "time_of_day" and "weather" '
                  'describe the candidate. "shot": exactly one of extreme wide shot, wide shot, '
                  'medium shot, medium close-up, close-up, extreme close-up. "time_of_day": '
                  'exactly one of dawn, midday, golden hour, dusk, night. "weather": exactly one '
                  'of clear, overcast, rain, fog, snow.')
    assert ld.CHECK_PHOTO_PROMPT == (
        'The first image shows the reference place. The second image is a candidate picture, '
        'which may show the same place from another viewpoint, at another time of day, in other '
        'weather or in another season. Reply with only a JSON object with five keys. '
        '"match_score": an integer from 1 to 10 for how clearly the candidate shows the same '
        'place as the reference, comparing its architecture, furniture, fixtures and decor, '
        'materials, signage, palette and ground or floor and ignoring the viewpoint, the time '
        'of day, weather and season, where 10 is unmistakably the '
        'same place and 1 is a different place. ' + photo_keys)
    assert ld.TAG_PROMPT == 'Reply with only a JSON object with four keys describing this image. ' + keys
    assert ld.CHECK_RETRY == (
        'Your previous reply was rejected: %s. Previous reply: %s\n'
        'Reply again with only the JSON object, using exactly the listed values for "shot", '
        '"time_of_day" and "weather" and true or false for "people_visible"%s.')
    assert ld.SCORE_RETRY_EXTRA == ', and an integer from 1 to 10 for "match_score"'
    assert ld.TIME_ALIASES == {"noon": "midday", "day": "midday", "daytime": "midday",
                               "sunrise": "dawn", "sunset": "golden hour", "evening": "dusk",
                               "twilight": "dusk"}
    assert ld.WEATHER_ALIASES == {"sunny": "clear", "cloudy": "overcast", "rainy": "rain",
                                  "foggy": "fog", "mist": "fog", "misty": "fog", "haze": "fog",
                                  "hazy": "fog", "snowy": "snow"}


def test_ld3_validate_location_check():
    v = ld.validate_location_check
    assert v(PASS, True) == PASS
    assert v({"people_visible": True, "shot": " Full Shot ", "time_of_day": "Sunset",
              "weather": "misty"}, False) == {"match_score": None, "people_visible": True,
                                              "shot": "wide shot", "time_of_day": "golden hour",
                                              "weather": "fog"}
    for alias, value in ld.TIME_ALIASES.items():
        assert v(dict(PASS, time_of_day=alias), True)["time_of_day"] == value
    for alias, value in ld.WEATHER_ALIASES.items():
        assert v(dict(PASS, weather=alias), True)["weather"] == value
    assert v(dict(PASS, weather="snow"), True)["weather"] == "snow"
    for bad, scored in ((dict(PASS, match_score=True), True), (dict(PASS, match_score=11), True),
                        (dict(PASS, match_score="9"), True), (dict(PASS, match_score=0), True),
                        ({k: PASS[k] for k in PASS if k != "match_score"}, True),
                        (dict(PASS, people_visible="no"), False), (dict(PASS, shot="aerial"), False),
                        (dict(PASS, time_of_day="afternoon"), False),
                        (dict(PASS, weather="storm"), False), (dict(PASS, shot=3), False)):
        with pytest.raises(ValueError):
            v(bad, scored)


def test_ld4_check_retries_quote_the_rejection(env, monkeypatch, tmp_path):
    png = str(tmp_path / "loc_01.png")
    Image.new("RGB", (64, 40)).save(png)
    fakes = _Fakes(monkeypatch, replies={1: ["not json", json.dumps(PASS)]})
    check, reason = ld.check_still(ld.TAG_PROMPT, [png], False)
    assert reason is None and check["shot"] == "wide shot"
    first, second = fakes.vlm_calls
    assert len(first) == 2 and len(second) == 3
    assert second[-1]["text"] == ld.CHECK_RETRY % ("no JSON object found in text", "not json", "")
    fakes = _Fakes(monkeypatch, replies={1: ["nope", "nope", json.dumps(dict(PASS, shot="x"))]})
    check, reason = ld.check_still(ld.CHECK_TEXT_PROMPT, [png], True)
    assert check is None and reason.startswith("unparseable: shot 'x' is not one of ")
    assert fakes.vlm_calls[1][-1]["text"].endswith(ld.SCORE_RETRY_EXTRA + ".")
    assert len(fakes.vlm_calls) == 3
    _Fakes(monkeypatch, replies={1: RuntimeError("VLM request failed: boom")})
    with pytest.raises(RuntimeError):
        ld.check_still(ld.TAG_PROMPT, [png], False)


# --- LD5: a text create (LK6) ---------------------------------------------------------------

def test_ld5_a_text_create(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch, replies=dict((n, dict(PASS, match_score=3)) for n in range(21, 25)))
    assert ld.create(_create_args(description="The " + lt.HARBOUR_DESC[2:] + ".", seed=7)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    ((spec, step),) = fakes.child_specs
    description = "the " + lt.HARBOUR_DESC[2:]
    assert step == "generate" and spec["loras"] is None
    assert spec["jobs"] == [{"prompt": ld.gen_prompt(view, time, weather, description),
                             "output_path": os.path.join(ldir, "stills", "loc_%02d.png" % n),
                             "seed": 7, "width": 1024, "height": 640}
                            for n, (view, time, weather) in enumerate(ld.VARIANTS, start=1)]
    assert fakes.server_calls == ["stop", "restore-wait"]
    stills = os.path.join(ldir, "stills")
    assert fakes.checks() == [(ld.CHECK_TEXT_PROMPT.replace("@@DESCRIPTION@@", description),
                               ["file:" + os.path.join(stills, "loc_%02d.png" % n)])
                              for n in range(1, 25)]
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"], data["dataset"]["total"]) == ("untrained", 20, 24)
    assert (data["source"], data["photos"], data["trigger"], data["seed"]) == ("text", [], "harboplc", 7)
    assert data["dataset"]["contact_sheet"] == os.path.join(ldir, "contact_sheet.jpg")
    out = capsys.readouterr().out
    assert "dataset: 20/24 stills kept (minimum 12) in %s\n" % ldir in out
    assert out.endswith("next: review the contact sheet, then run bin/location train "
                        "harbour-street\n")
    assert sorted(os.listdir(os.path.join(ldir, "captions"))) == ["loc_%02d.txt" % n
                                                                  for n in range(1, 21)]
    assert sorted(os.listdir(os.path.join(ldir, "videos"))) == ["loc_%02d.mp4" % n
                                                                for n in range(1, 21)]
    with open(os.path.join(env["locations"], ".triggers")) as f:
        assert f.read() == "harboplc harbour-street\n"


# --- LD6-LD10: photo mode (L1.6, L1.7, L1.8) ------------------------------------------------

def test_ld6_a_photo_is_fitted_and_copied_oriented(env, monkeypatch, tmp_path):
    from PIL import ImageOps
    path = str(tmp_path / "rotated.jpg")
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (4000, 3000), (200, 120, 40)).save(path, exif=exif)
    import ltx_image_fit
    oriented = ltx_image_fit.load_oriented_rgb(path)
    assert oriented.size == (3000, 4000)
    _Fakes(monkeypatch)
    assert ld.create(_create_args(photos=[path], description=lt.HARBOUR_DESC)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    with Image.open(os.path.join(ldir, "photos", "photo_01.png")) as copy:
        assert copy.size == (3000, 4000) and copy.tobytes() == oriented.tobytes()
    with Image.open(os.path.join(ldir, "stills", "loc_01.png")) as still:
        expected = ImageOps.fit(oriented, (1024, 640), Image.LANCZOS, centering=(0.5, 0.5))
        assert still.size == (1024, 640) and still.tobytes() == expected.tobytes()
    data = _record(env)
    assert data["photos"] == [{"path": path, "sha256": ld._sha256(path)}]
    assert data["source"] == "photos"


def test_ld7_the_photo_size_rule(env, monkeypatch, tmp_path, capsys):
    _Fakes(monkeypatch, vlm_up=False)
    ok = _photos(tmp_path, 1, size=(512, 320))
    assert ld.create(_create_args(photos=ok, description=lt.HARBOUR_DESC)) == 2
    assert _err_line(capsys).startswith("Error: the vision model ")
    for size, crop in (((511, 320), "511x319"), ((2000, 319), "510x319")):
        path = _photos(tmp_path, 1, size=size, start=size[0])[0]
        assert ld.create(_create_args(photos=[path], description=lt.HARBOUR_DESC)) == 2
        assert _err_line(capsys) == (
            "Error: --photo %s is %dx%d; its centred 16:10 crop is %s, smaller than the 512x320 "
            "minimum" % (path, size[0], size[1], crop))
    assert os.listdir(env["locations"]) == []


def test_ld8_the_drafted_description(env, monkeypatch, tmp_path, capsys):
    paths = _photos(tmp_path, 6)
    long_text = "the " + " ".join("stone%d" % k for k in range(44))
    short_text = "a quay with boats"
    fakes = _Fakes(monkeypatch, describe=[json.dumps({"description": long_text}),
                                          json.dumps({"description": short_text}),
                                          json.dumps({"description": "The " + lt.HARBOUR_DESC[2:]
                                                      + "."})])
    assert ld.create(_create_args(photos=paths)) == 0
    first, second, third = fakes.vlm_calls[:3]
    assert first[0]["text"] == ld.DESCRIBE_PROMPT
    assert [p["image_url"]["url"] for p in first[1:]] == ["file:" + p for p in paths[:5]]
    assert second == [{"type": "text", "text": ld.DESCRIBE_SHORTEN % long_text}]
    assert third[:6] == first and third[6]["text"] == ld.DESCRIBE_RETRY % (
        "description: must be 15-40 words, got 4", json.dumps({"description": short_text}))
    assert _record(env)["description"] == "the " + lt.HARBOUR_DESC[2:]
    assert ("description (drafted by the vision model; change it with bin/location edit "
            "harbour-street --description TEXT): the " + lt.HARBOUR_DESC[2:]) in capsys.readouterr().out
    _Fakes(monkeypatch, describe=["no json"] * 3)
    assert ld.create(_create_args(name="old-mill", photos=paths)) == 1
    assert _err_line(capsys).startswith(
        "Error: describe failed: no JSON object found in text; last reply: 'no json'")
    assert not os.path.exists(os.path.join(env["locations"], "old-mill"))


@pytest.mark.parametrize("count", [1, 3, 5, 24])
def test_ld9_the_round_robin_top_up(env, monkeypatch, tmp_path, count):
    paths = _photos(tmp_path, count, size=(768, 480))
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(photos=paths, description=lt.HARBOUR_DESC, seed=3)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    stills = os.path.join(ldir, "stills")
    assert sorted(os.listdir(stills)) == ["loc_%02d.png" % n for n in range(1, 25)]
    if count == 24:
        assert fakes.child_specs == [] and fakes.server_calls == []
        assert _manifest(env)["generator"] == "photos only"
        return
    ((spec, step),) = fakes.child_specs
    assert step == "edit" and spec["skill"] == "location_edit"
    assert spec["image"] == os.path.join(stills, "loc_01.png")
    assert (spec["model"], spec["lora_repo"], spec["lora_file"], spec["steps"], spec["true_cfg"]) == (
        character_dataset.EDIT_MODEL, character_dataset.EDIT_LORA_REPO,
        character_dataset.EDIT_LORA_FILE, 8, 1.0)
    assert spec["jobs"] == [{"image": os.path.join(stills, "loc_%02d.png" % (((j - 1) % count) + 1)),
                             "prompt": ld.EDIT_PROMPT % ((ld.EDIT_VIEWS[j - 1],)
                                                         + ld.EDIT_CONDITIONS[j - 1]),
                             "output_path": os.path.join(stills, "loc_%02d.png" % (count + j)),
                             "seed": 3, "width": 1024, "height": 640}
                            for j in range(1, 25 - count)]
    assert fakes.server_calls == ["stop", "restore-wait"]
    assert fakes.checks() == (
        [(ld.TAG_PROMPT, ["file:" + os.path.join(stills, "loc_%02d.png" % n)])
         for n in range(1, count + 1)]
        + [(ld.CHECK_PHOTO_PROMPT,
            ["file:" + os.path.join(stills, "loc_%02d.png" % (((n - count - 1) % count) + 1)),
             "file:" + os.path.join(stills, "loc_%02d.png" % n)])
           for n in range(count + 1, 25)])


def test_ld10_the_edit_model_gate(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch, missing=["Qwen/Qwen-Image-Edit-2511"])
    assert ld.create(_create_args(photos=_photos(tmp_path, 2), description=lt.HARBOUR_DESC,
                                  qwen_model="qwen2511-bf16")) == 2
    assert _err_line(capsys) == (
        "Error: the photo editor is not downloaded: Qwen/Qwen-Image-Edit-2511; download it with: "
        "hf download Qwen/Qwen-Image-Edit-2511")
    assert fakes.vlm_calls == [] and os.listdir(env["locations"]) == []


# --- LD11-LD15: keep rules, captions, manifest, contact sheet, too few (L1.9-L1.11) ---------

def test_ld11_the_keep_rules(env, monkeypatch, tmp_path):
    _Fakes(monkeypatch, replies={2: dict(PASS, match_score=6),
                                 3: dict(PASS, people_visible=True), 5: ["x", "x", "x"]}, skip=[4])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    items = _manifest(env)["items"]
    assert [(i["n"], i["kept"], i["reason"]) for i in items[:5]] == [
        (1, True, None), (2, False, "score 6"), (3, False, "people visible"),
        (4, False, "blocked by the content screen"),
        (5, False, "unparseable: no JSON object found in text")]
    paths = _photos(tmp_path, 3)
    replies = {1: dict(PASS, people_visible=True), 2: ["x", "x", "x"],
               4: dict(PASS, people_visible=True), 5: dict(PASS, match_score=6)}
    _Fakes(monkeypatch, replies=replies)
    assert ld.create(_create_args(name="dock-one", photos=paths, description=lt.MILL_DESC)) == 0
    items = _manifest(env, "dock-one")["items"]
    assert [(i["n"], i["kept"], i["reason"]) for i in items[:5]] == [
        (1, False, "people visible (pass --force to keep it)"),
        (2, False, "unparseable: no JSON object found in text (pass --force to keep it)"),
        (3, True, None), (4, False, "people visible"), (5, False, "score 6")]
    _Fakes(monkeypatch, replies=replies)
    assert ld.create(_create_args(name="dock-two", photos=paths, description=lt.MILL_DESC,
                                  force=True)) == 0
    items = _manifest(env, "dock-two")["items"]
    trigger = _record(env, "dock-two")["trigger"]
    assert [(i["n"], i["kept"], i["reason"]) for i in items[:5]] == [
        (1, True, "kept by --force: people visible"),
        (2, True, "kept by --force: unparseable: no JSON object found in text"),
        (3, True, None), (4, False, "people visible"), (5, False, "score 6")]
    assert items[1]["caption"] == trigger + ", " + ld.STYLE + "."


def test_ld12_captions():
    assert ld.caption("harboplc", PASS) == (
        "harboplc, wide shot, dusk, fog, empty of people, photorealistic live-action film still, "
        "natural light.")
    assert ld.caption("harboplc", dict(PASS, people_visible=True)) == (
        "harboplc, wide shot, dusk, fog, photorealistic live-action film still, natural light.")
    assert ld.caption("harboplc", None) == (
        "harboplc, photorealistic live-action film still, natural light.")


def test_ld13_the_manifest(env, monkeypatch, tmp_path):
    _Fakes(monkeypatch, skip=[3])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=4)) == 0
    manifest = _manifest(env)
    assert {k: manifest[k] for k in manifest if k not in ("items", "rounds")} == {
        "source": "text", "trigger": "harboplc", "description": lt.HARBOUR_DESC, "seed": 4,
        "min_score": 7, "reference": None, "generator": "Z-Image", "variant_set": "outdoor"}
    assert [r["round"] for r in manifest["rounds"]] == [1]
    assert manifest["rounds"][0]["kept"] == 23
    first, blocked = manifest["items"][0], manifest["items"][2]
    assert first == {"n": 1, "source": "generated", "photo": None,
                     "prompt": ld.gen_prompt(*(ld.VARIANTS[0] + (lt.HARBOUR_DESC,))),
                     "match_score": 9, "people_visible": False, "shot": "wide shot",
                     "time_of_day": "dusk", "weather": "fog", "kept": True, "reason": None,
                     "caption": ld.caption("harboplc", PASS), "seed": 4, "round": 1}
    assert blocked == {"n": 3, "source": "generated", "photo": None,
                       "prompt": ld.gen_prompt(*(ld.VARIANTS[2] + (lt.HARBOUR_DESC,))),
                       "match_score": None, "people_visible": None, "shot": "", "time_of_day": "",
                       "weather": "", "kept": False, "reason": "blocked by the content screen",
                       "caption": None, "seed": 4, "round": 1}
    _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 2),
                                  description=lt.MILL_DESC)) == 0
    manifest = _manifest(env, "old-mill")
    assert (manifest["source"], manifest["reference"], manifest["generator"]) == (
        "photos", "source photo", qwen_edit.generator_text("qwen21-q4", [{"id": "uncensored", "scale": 1.0}]))
    assert manifest["variant_set"] is None
    photo, edit = manifest["items"][1], manifest["items"][2]
    assert (photo["source"], photo["photo"], photo["prompt"], photo["match_score"]) == (
        "photo", 2, None, None)
    assert (edit["source"], edit["photo"], edit["prompt"], edit["match_score"]) == (
        "edit", 1, ld.EDIT_PROMPT % ((ld.EDIT_VIEWS[0],) + ld.EDIT_CONDITIONS[0]), 9)
    assert (photo["seed"], photo["round"]) == (None, None)
    assert (edit["seed"], edit["round"]) == (0, 1)
    assert list(edit) == ["n", "source", "photo", "prompt", "match_score", "people_visible",
                          "shot", "time_of_day", "weather", "kept", "reason", "caption", "seed",
                          "round"]


def test_ld14_the_contact_sheet(tmp_path, monkeypatch):
    stills = tmp_path / "stills"
    stills.mkdir()
    items = []
    for n in range(1, 25):
        if n != 7:
            Image.new("RGB", (1024, 640), (0, 200, 0)).save(str(stills / ("loc_%02d.png" % n)))
        kept = n not in (2, 7)
        items.append({"n": n, "source": "photo" if n == 1 else "generated",
                      "match_score": None if n in (1, 7) else 9 - (n == 2) * 3, "kept": kept,
                      "reason": None if kept else ("score 6" if n == 2 else
                                                   "blocked by the content screen")})
    texts = []
    real_text = ld.ImageDraw.ImageDraw.text
    monkeypatch.setattr(ld.ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, **kw: texts.append((xy, text)) or real_text(
                            self, xy, text, **kw))
    out = str(tmp_path / "sheet.jpg")
    ld.write_contact_sheet(items, str(stills), out)
    assert texts[0] == ((4, 6), "kept 22 of 24 (need 12)")
    assert [t for _xy, t in texts[1:4]] == ["01 P s- kept", "02 G s6 score 6",
                                            "03 G s9 kept"]
    assert texts[7] == ((256 + 4, 24 + 180 + 160 + 3), "07 G s- blocked by the content scree")
    with Image.open(out) as sheet:
        assert sheet.size == (5 * 256, 24 + 5 * 180)
        assert sheet.getpixel((256 + 1, 24 + 1))[0] > 200 and sheet.getpixel((256 + 1, 24 + 1))[1] < 80
        assert sheet.getpixel((128, 24 + 80))[1] > 150
        assert sheet.getpixel((128, 24 + 1))[0] < 80
        assert max(sheet.getpixel((256 + 128, 180 + 24 + 80))) < 40


def test_ld15_too_few_stills_exit_3(env, monkeypatch, tmp_path, capsys):
    replies = dict((n, dict(PASS, people_visible=True)) for n in range(12, 17))
    replies.update((n, dict(PASS, match_score=3)) for n in range(17, 21))
    replies.update((n, ["x", "x", "x"]) for n in (23, 24))
    _Fakes(monkeypatch, replies=replies, skip_n=[21, 22])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 3
    ldir = os.path.join(env["locations"], "harbour-street")
    assert _err_line(capsys) == (
        "Error: only 11/24 stills kept (need 12): 5 people visible, 4 score below 7, 2 blocked by "
        "the content screen, 2 unparseable; the dataset is kept in %s; run bin/location create "
        "harbour-street --regenerate --new-seed, or --regenerate --description TEXT with a "
        "clearer description" % ldir)
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("dataset", 11)
    assert os.path.isfile(os.path.join(ldir, "contact_sheet.jpg"))
    _Fakes(monkeypatch, replies=dict((n, dict(PASS, match_score=2)) for n in range(2, 25)))
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 1),
                                  description=lt.MILL_DESC)) == 3
    assert _err_line(capsys).endswith(
        "; create a new location with more photos that show no people, or run bin/location "
        "create old-mill --regenerate --new-seed (--force keeps photos that show people)")


# --- LD16, LD17: a failing or interrupted image child (L5.1) --------------------------------

def test_ld16_a_failed_child_restores_the_server(env, monkeypatch, capsys):
    error = character_dataset.DatasetError("Z-Image child process exited -9; log: /x/logs/g.log")
    fakes = _Fakes(monkeypatch, child_error=error)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 1
    assert fakes.server_calls == ["stop", "restore-wait"]
    assert _err_line(capsys) == "Error: Z-Image child process exited -9; log: /x/logs/g.log"
    assert _record(env)["status"] == "dataset" and fakes.vlm_calls == []
    monkeypatch.setattr(character_dataset, "wait_for_avail", lambda gib, timeout_s: False)
    assert ld.create(_create_args(name="old-mill", description=lt.MILL_DESC)) == 1
    assert _err_line(capsys) == ("Error: timed out waiting for 20 GiB available memory after "
                                 "stopping the story server")
    monkeypatch.setattr(character_dataset, "wait_for_avail", lambda gib, timeout_s: True)
    monkeypatch.setattr(character_dataset, "wait_for_vlm", lambda timeout_s: False)
    fakes.child_error = None
    assert ld.create(_create_args(name="dock-one", description=lt.TEMPLE_DESC)) == 1
    assert _err_line(capsys) == "Error: timed out waiting for the vision server to come back"


def test_ld17_an_interrupt_restores_detached(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch, child_error=KeyboardInterrupt())
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 1
    assert fakes.server_calls == ["stop", "restore"]
    ldir = os.path.join(env["locations"], "harbour-street")
    assert _err_line(capsys) == (
        "Error: aborted; the dataset in %s is incomplete (a still of the unfinished round may be "
        "missing or unchecked); run bin/location create harbour-street --regenerate to start "
        "again" % ldir)
    assert _record(env)["status"] == "dataset"


# --- LD24: regenerate (L1.12) ----------------------------------------------------------------

def _text_location(env, monkeypatch, **kw):
    _Fakes(monkeypatch)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, **kw)) == 0
    return os.path.join(env["locations"], "harbour-street")


def _train_record(ldir):
    """Mark the location trained, with a video LoRA, test clips and a train/ dir."""
    data = ll.load_location("harbour-street")
    for sub in ("lora", "tests", "train"):
        os.makedirs(os.path.join(ldir, sub), exist_ok=True)
    with open(os.path.join(ldir, "lora", "video.safetensors"), "wb") as f:
        f.write(lt.VIDEO_BYTES)
    data["loras"]["video"] = {"path": os.path.join(ldir, "lora", "video.safetensors"),
                              "sha256": ld._sha256(os.path.join(ldir, "lora", "video.safetensors")),
                              "base_model": "dgrauet/ltx-2.3-mlx-q8", "rank": 32, "alpha": 32,
                              "steps": 1000}
    data["status"], data["trained_at"] = "trained", "2026-10-29T12:00:00Z"
    data["stills_skip_reason"] = "mflux-train not found at /x"
    ll.write_location(data)


def test_ld24_regenerate(env, monkeypatch, tmp_path, capsys):
    ldir = _text_location(env, monkeypatch, seed=5)
    _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True, new_seed=True)) == 0
    assert _record(env)["seed"] == 6 and "seed: 5 -> 6" in capsys.readouterr().out
    assert ld.create(_create_args(regenerate=True, seed=40)) == 0
    assert _record(env)["seed"] == 40
    data = _record(env)
    data["seed"] = 2147483647
    ll.write_location(data)
    assert ld.create(_create_args(regenerate=True, new_seed=True)) == 0
    assert _record(env)["seed"] == 0
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True, description=lt.MILL_DESC.replace(
        "an old", "An old") + ".")) == 0
    assert _record(env)["description"] == lt.MILL_DESC
    assert fakes.child_specs[0][0]["jobs"][0]["prompt"] == ld.gen_prompt(
        *(ld.VARIANTS[0] + (lt.MILL_DESC,)))
    # A refused run leaves location.json byte for byte as it was (the seed is persisted only
    # after every preflight passed).
    with open(os.path.join(ldir, "location.json"), "rb") as f:
        before = f.read()
    _Fakes(monkeypatch, vlm_up=False)
    assert ld.create(_create_args(regenerate=True, new_seed=True)) == 2
    with open(os.path.join(ldir, "location.json"), "rb") as f:
        assert f.read() == before
    _train_record(ldir)
    _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True)) == 2
    assert _err_line(capsys) == (
        "Error: location harbour-street is trained; regenerating its dataset deletes its LoRAs. "
        "Pass --force to regenerate it anyway")
    os.makedirs(os.path.join(ldir, "logs"), exist_ok=True)
    with open(os.path.join(ldir, "logs", "keep.log"), "w") as f:
        f.write("x")
    assert ld.create(_create_args(regenerate=True, force=True)) == 0
    data = _record(env)
    assert data["loras"] == {"video": None, "stills": None}
    assert (data["status"], data["trained_at"], data["stills_skip_reason"]) == (
        "untrained", None, None)
    for sub in ("lora", "tests", "train"):
        assert not os.path.exists(os.path.join(ldir, sub)), sub
    assert os.path.isfile(os.path.join(ldir, "logs", "keep.log"))
    _Fakes(monkeypatch)
    paths = _photos(tmp_path, 2)
    assert ld.create(_create_args(name="old-mill", photos=paths, description=lt.MILL_DESC)) == 0
    mdir = os.path.join(env["locations"], "old-mill")
    assert ld.create(_create_args(name="old-mill", regenerate=True,
                                  description=lt.HARBOUR_DESC)) == 2
    assert _err_line(capsys) == (
        "Error: a photo location's stills come from its photos; change its description with "
        "bin/location edit old-mill --description TEXT")
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", regenerate=True, new_seed=True)) == 0
    assert sorted(os.listdir(os.path.join(mdir, "photos"))) == ["photo_01.png", "photo_02.png"]
    assert fakes.child_specs[0][0]["jobs"][0]["image"] == os.path.join(mdir, "stills", "loc_01.png")


# --- Task 5 helpers: a location ready to train, and the training fakes ------------------------

def _untrained_location(env, kept=21):
    """An untrained harbour-street with a real dataset layout: 24 tiny stills, and captions,
    1-frame "videos" and manifest items for the kept ones (n 1..kept)."""
    ldir = os.path.join(env["locations"], "harbour-street")
    for sub in ("stills", "captions", "videos"):
        os.makedirs(os.path.join(ldir, sub), exist_ok=True)
    items = []
    for n in range(1, 25):
        Image.new("RGB", (8, 8), (n, n, n)).save(os.path.join(ldir, "stills", "loc_%02d.png" % n))
        if n <= kept:
            with open(os.path.join(ldir, "captions", "loc_%02d.txt" % n), "w") as f:
                f.write("harboplc, wide shot, n %d" % n)
            with open(os.path.join(ldir, "videos", "loc_%02d.mp4" % n), "wb") as f:
                f.write(b"mp4")
        items.append({"n": n, "kept": n <= kept})
    with open(os.path.join(ldir, "manifest.json"), "w") as f:
        json.dump({"items": items}, f)
    data = lt.harbour(env["locations"], status="untrained")
    data["dataset"]["kept"] = kept
    ll.write_location(data)
    return data


def _fake_video_tools(monkeypatch, preprocess_rc=0):
    """run_logged and SKILL.generate_video fakes (tests/test_character_dataset.py:579-614);
    returns the recorded calls."""
    record = {"run": [], "generate": []}

    def _run(cmd, log_path, cwd, env, timeout_s):
        record["run"].append({"cmd": cmd, "cwd": cwd, "env": env})
        if cmd[1] == "preprocess":
            out_dir = cmd[cmd.index("-o") + 1]
            latent_dir = os.path.join(out_dir, ".precomputed", "latents")
            os.makedirs(latent_dir)
            for i in range(len(os.listdir(cmd[cmd.index("--videos") + 1]))):
                open(os.path.join(latent_dir, "l%02d.safetensors" % i), "wb").close()
            return preprocess_rc
        ckpt_dir = os.path.join(os.path.dirname(cmd[cmd.index("--config") + 1]), "out",
                                "checkpoints")
        os.makedirs(ckpt_dir)
        with open(os.path.join(ckpt_dir, character_dataset.VIDEO_FINAL_CKPT), "wb") as f:
            f.write(b"lora")
        return 0

    def _generate(prompt, output_path, **kwargs):
        record["generate"].append(dict(kwargs, prompt=prompt, output_path=output_path))
        with open(output_path, "wb") as f:
            f.write(b"mp4")
        return output_path

    monkeypatch.setattr(character_dataset, "run_logged", _run)
    monkeypatch.setattr(character_dataset.SKILL, "generate_video", _generate)
    return record


def _fake_stills_tools(monkeypatch, injected=2):
    """run_logged (mflux-train) and run_zimage_child fakes (tests/test_character_dataset.py:
    968-998); returns the recorded calls."""
    import struct
    import zipfile
    record = {"run": [], "children": []}
    keys = ["layers.0.attention.to_q.lora_A.weight", "layers.0.attention.to_q.lora_B.weight",
            "layers.0.attention.to_k.lora_A.weight", "layers.0.attention.to_k.lora_B.weight"]
    header = {"__metadata__": {"format": "pt"}}
    for i, key in enumerate(keys):
        header[key] = {"dtype": "F32", "shape": [1], "data_offsets": [4 * i, 4 * i + 4]}
    raw = json.dumps(header).encode("utf-8")
    adapter = struct.pack("<Q", len(raw)) + raw + b"\0" * 16

    def _run(cmd, log_path, cwd, env, timeout_s):
        record["run"].append({"cmd": cmd, "cwd": cwd, "env": env})
        with open(cmd[cmd.index("--config") + 1]) as f:
            config = json.load(f)
        out = config["checkpoint"]["output_path"]
        zip_path = os.path.join(out, "checkpoints",
                                "%07d_checkpoint.zip" % config["checkpoint"]["save_frequency"])
        os.makedirs(os.path.dirname(zip_path))
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.writestr("0000672_adapter.safetensors", adapter)
        return 0

    def _child(spec, loc_dir, step):
        record["children"].append((spec, step))
        for job in spec["jobs"]:
            Image.new("RGB", (16, 10), (1, 2, 3)).save(job["output_path"])
        return {"jobs": [{"output_path": j["output_path"], "status": "ok", "seconds": 1.0}
                         for j in spec["jobs"]],
                "injected_lora_modules": injected if spec["loras"] else None}

    monkeypatch.setattr(character_dataset, "run_logged", _run)
    monkeypatch.setattr(character_dataset, "run_zimage_child", _child)
    return record


class _Memory(object):
    def __init__(self, available):
        self.available = available


def _train_ready(monkeypatch, tmp_path):
    """Every train preflight passes: no busy process, server STOPPED, 64 GiB available, 100 GiB
    free, a valid dev-model dir, a test-model dir and executable stub binaries."""
    dev = tmp_path / "dev-model"
    dev.mkdir(parents=True)
    (dev / "transformer-dev.safetensors").write_bytes(b"dev")
    test_model = tmp_path / "test-model"
    test_model.mkdir(parents=True)
    stub = tmp_path / "stub-bin"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    monkeypatch.setattr(character_dataset, "busy_process", lambda: None)
    monkeypatch.setattr(character_dataset, "story_server_state", lambda: "STOPPED")
    monkeypatch.setattr(character_dataset.psutil, "virtual_memory", lambda: _Memory(64.0 * 2 ** 30))
    monkeypatch.setattr(character_dataset, "free_gib", lambda path: 100.0)
    monkeypatch.setattr(character_dataset, "TRAIN_MODEL_DIR", str(dev))
    monkeypatch.setattr(character_dataset, "TEST_MODEL_DIR", str(test_model))
    monkeypatch.setattr(character_dataset.SKILL, "LTX2_MLX_BIN", str(stub))
    monkeypatch.setattr(character_dataset, "MFLUX_TRAIN", str(stub))
    monkeypatch.setattr(ll, "utc_now", lambda: "2026-10-29T12:34:56Z")
    return dev


def _train_args(video=False, stills=False, force=False):
    return argparse.Namespace(command="train", name="harbour-street", video=video, stills=stills,
                              force=force)


# --- LD19-LD23: training (L2.2-L2.4) ----------------------------------------------------------

def test_ld19_the_train_preflight_order(env, monkeypatch, tmp_path, capsys):
    _untrained_location(env)
    ldir = os.path.join(env["locations"], "harbour-street")

    def _never(*args):
        raise AssertionError("a training core ran")

    def _case(name, override, message):
        with monkeypatch.context() as m:
            dev = _train_ready(m, tmp_path / name)
            m.setattr(character_dataset, "train_video_lora", _never)
            m.setattr(character_dataset, "train_stills_lora", _never)
            override(m, dev)
            assert ld.train(_train_args()) == 2, name
        assert capsys.readouterr().err == "Error: " + message + "\n", name

    lock = os.path.join(env["lib"], ".lock")

    def _hold_lock(m, dev):
        os.makedirs(env["lib"], exist_ok=True)
        with open(lock, "w") as f:
            f.write(str(os.getppid()))

    _case("lock", _hold_lock, "another bin/character create/train is running (pid %d); run one "
          "at a time" % os.getppid())
    os.remove(lock)
    _case("busy", lambda m, dev: m.setattr(character_dataset, "busy_process",
                                           lambda: (4242, "python3 bin/ltx-mlx-render m.json")),
          "a render or training process is running (pid 4242: python3 bin/ltx-mlx-render "
          "m.json); bin/location never trains or generates concurrently with a render")
    _case("server", lambda m, dev: m.setattr(character_dataset, "story_server_state",
                                             lambda: "SERVING mlx-vision"),
          "the story server is SERVING mlx-vision; stop it first with bin/story-server stop "
          "(training needs its memory)")

    def _server_and_memory(m, dev):
        m.setattr(character_dataset, "story_server_state", lambda: "UNKNOWN")
        m.setattr(character_dataset.psutil, "virtual_memory", lambda: _Memory(29.9 * 2 ** 30))

    _case("order", _server_and_memory, "the story server is UNKNOWN; stop it first with "
          "bin/story-server stop (training needs its memory)")
    _case("memory", lambda m, dev: m.setattr(character_dataset.psutil, "virtual_memory",
                                             lambda: _Memory(29.9 * 2 ** 30)),
          "only 29.9 GiB of memory is available; training needs 30 GiB (quit memory-heavy apps "
          "and retry)")
    _case("disk", lambda m, dev: m.setattr(character_dataset, "free_gib", lambda path: 15.9),
          "only 15.9 GiB free at %s; training video and stills needs 16 GiB" % ldir)
    _case("dev", lambda m, dev: (dev / "transformer-distilled.safetensors").write_bytes(b"x"),
          "%s must contain transformer-dev.safetensors and neither transformer.safetensors nor "
          "transformer-distilled.safetensors (the trainer would pick those first)"
          % (tmp_path / "dev" / "dev-model"))
    _case("test-model", lambda m, dev: m.setattr(character_dataset, "TEST_MODEL_DIR",
                                                 str(tmp_path / "nowhere")),
          "test-render model not found: %s" % (tmp_path / "nowhere"))
    _case("binary", lambda m, dev: m.setattr(character_dataset.SKILL, "LTX2_MLX_BIN",
                                             str(tmp_path / "no-bin")),
          "ltx-2-mlx binary not found or not executable: %s" % (tmp_path / "no-bin"))
    assert not os.path.exists(lock)
    data = ll.load_location("harbour-street")
    data["status"], data["dataset"] = "dataset", None
    ll.write_location(data)
    assert ld.train(_train_args()) == 2
    assert capsys.readouterr().err == (
        "Error: location harbour-street has no accepted dataset (status dataset, 0 of 24 stills "
        "kept, need 12); fix it with bin/location create harbour-street --regenerate\n")
    data["dataset"] = {"kept": 9, "total": 24, "min_score": 7,
                       "contact_sheet": os.path.join(ldir, "contact_sheet.jpg")}
    ll.write_location(data)
    assert ld.train(_train_args()) == 2
    assert "(status dataset, 9 of 24 stills kept, need 12)" in capsys.readouterr().err


def test_ld20_the_video_lora(env, monkeypatch, tmp_path, capsys):
    _untrained_location(env)
    ldir = os.path.join(env["locations"], "harbour-street")
    _train_ready(monkeypatch, tmp_path)
    record = _fake_video_tools(monkeypatch)
    assert ld.train(_train_args(video=True)) == 0
    data = ll.load_location("harbour-street")
    lora = os.path.join(ldir, "lora", "video.safetensors")
    assert data["loras"]["video"] == {"path": lora, "sha256": ld._sha256(lora),
                                      "base_model": "dgrauet/ltx-2.3-mlx-q8", "rank": 32,
                                      "alpha": 32, "steps": 1000}
    assert (data["status"], data["trained_at"], data["loras"]["stills"]) == (
        "trained", "2026-10-29T12:34:56Z", None)
    preprocess, train = record["run"]
    assert preprocess["cmd"][preprocess["cmd"].index("--videos") + 1] == os.path.join(ldir, "videos")
    assert preprocess["cmd"][preprocess["cmd"].index("--captions") + 1] == os.path.join(ldir,
                                                                                    "captions")
    with open(os.path.join(ldir, "train", "video", "train.yaml")) as f:
        assert '"harboplc, wide establishing shot at dusk, empty of people."' in f.read()
    first, second = record["generate"]
    prompt = "harboplc, wide establishing shot at dusk, empty of people."
    assert (first["prompt"], first["loras"], first["width"], first["height"], first["num_frames"],
            first["seed"], first["model"]) == (prompt, [(lora, 1.0)], 512, 320, 25, 42,
                                               character_dataset.TEST_MODEL_DIR)
    assert first["output_path"] == os.path.join(ldir, "tests", "video_lora.mp4")
    assert "loras" not in second and second["output_path"] == os.path.join(ldir, "tests",
                                                                            "video_control.mp4")
    out = capsys.readouterr().out
    assert ("video LoRA: %s (sha256 %s)\ntrigger-only A/B (compare by eye; the LoRA clip should "
            "show the place, the control a different place):\n  with LoRA: %s\n  control:   %s\n"
            % (lora, ld._sha256(lora), first["output_path"], second["output_path"])) in out
    _fake_video_tools(monkeypatch, preprocess_rc=1)
    assert ld.train(_train_args(video=True, force=True)) == 1
    err = capsys.readouterr().err
    assert "Error: video LoRA training failed at preprocess (exit 1); log: " in err
    assert err.endswith("; location harbour-street stays trained\n")


def test_ld21_the_stills_lora(env, monkeypatch, tmp_path):
    data = _untrained_location(env, kept=21)
    data["stills_skip_reason"] = "mflux-train not found at /x"
    ll.write_location(data)
    ldir = os.path.join(env["locations"], "harbour-street")
    _train_ready(monkeypatch, tmp_path)
    record = _fake_stills_tools(monkeypatch)
    assert ld.train(_train_args(stills=True)) == 0
    data = ll.load_location("harbour-street")
    stills = os.path.join(ldir, "lora", "stills.safetensors")
    steps = character_dataset.stills_epochs(21)[1]
    assert data["loras"]["stills"] == {"path": stills, "sha256": ld._sha256(stills),
                                       "base_model": "Tongyi-MAI/Z-Image-Turbo", "rank": 16,
                                       "alpha": 16, "steps": steps}
    assert (data["stills_skip_reason"], data["status"]) == (None, "untrained")
    data_dir = os.path.join(ldir, "train", "stills", "data")
    assert sorted(os.listdir(data_dir)) == sorted(
        ["loc_%02d.png" % n for n in range(1, 22)] + ["loc_%02d.txt" % n for n in range(1, 22)]
        + ["preview_1.txt"])
    with open(os.path.join(ldir, "train", "stills", "train.json")) as f:
        assert json.load(f) == character_dataset.stills_train_config(
            data_dir, os.path.join(ldir, "train", "stills", "out"), 0, 21)
    (gate, gate_step), (control, control_step) = record["children"]
    assert (gate_step, control_step) == ("test-stills-lora", "test-stills-control")
    assert gate["jobs"][0]["prompt"] == "harboplc, wide establishing shot at dusk, empty of people."
    assert os.path.isfile(os.path.join(ldir, "tests", "stills_lora.png"))


def test_ld22_a_compat_reject_keeps_the_location_usable(env, monkeypatch, tmp_path, capsys):
    _untrained_location(env)
    ldir = os.path.join(env["locations"], "harbour-street")
    _train_ready(monkeypatch, tmp_path)
    _fake_video_tools(monkeypatch)
    video_run = character_dataset.run_logged
    _fake_stills_tools(monkeypatch, injected=1)
    stills_run = character_dataset.run_logged
    monkeypatch.setattr(character_dataset, "run_logged", lambda cmd, *rest: (
        stills_run if cmd[1] == "--config" else video_run)(cmd, *rest))
    assert ld.train(_train_args()) == 0
    data = ll.load_location("harbour-street")
    assert os.path.isfile(os.path.join(ldir, "lora", "stills.rejected.safetensors"))
    assert not os.path.exists(os.path.join(ldir, "lora", "stills.safetensors"))
    assert data["stills_skip_reason"] == (
        "mflux adapter incompatible with z_image_skill: only 1 of 2 LoRA modules in the adapter "
        "matched the Z-Image transformer")
    assert (data["status"], data["loras"]["stills"]) == ("trained", None)
    assert data["loras"]["video"] is not None
    assert ("stills LoRA skipped: %s; the video LoRA is unaffected" % data["stills_skip_reason"]
            in capsys.readouterr().out)
    pin = ll.resolve_locations(["harbour-street"])[0]
    assert (pin.stills_lora, pin.stills_skip_reason) == (None, data["stills_skip_reason"])
    assert ld.train(_train_args(stills=True)) == 1


def test_ld23_a_retrain_needs_force(env, monkeypatch, tmp_path, capsys):
    data = lt.harbour(env["locations"], stills=True)
    _train_ready(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(character_dataset, "train_video_lora",
                        lambda *args: calls.append("video") or "ok")
    monkeypatch.setattr(character_dataset, "train_stills_lora",
                        lambda *args: calls.append("stills") or "ok")
    assert ld.train(_train_args(video=True)) == 2
    assert capsys.readouterr().err == (
        "Error: location harbour-street already has a video LoRA (%s); pass --force to retrain "
        "it\n" % data["loras"]["video"]["path"])
    assert ld.train(_train_args()) == 2 and calls == []
    capsys.readouterr()
    assert ld.train(_train_args(video=True, force=True)) == 0
    assert calls == ["video"]
    assert ll.load_location("harbour-street")["loras"]["stills"] == data["loras"]["stills"]


def test_ld25_regenerate_refuses_a_missing_photo_copy(env, monkeypatch, tmp_path, capsys):
    _Fakes(monkeypatch)
    paths = _photos(tmp_path, 2)
    assert ld.create(_create_args(name="old-mill", photos=paths, description=lt.MILL_DESC)) == 0
    mdir = os.path.join(env["locations"], "old-mill")
    os.remove(os.path.join(mdir, "photos", "photo_01.png"))
    with open(os.path.join(mdir, "location.json"), "rb") as f:
        before = f.read()
    stills_before = sorted(os.listdir(os.path.join(mdir, "stills")))
    capsys.readouterr()
    _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", regenerate=True, new_seed=True)) == 2
    assert "is missing its photo copy" in capsys.readouterr().err
    with open(os.path.join(mdir, "location.json"), "rb") as f:
        assert f.read() == before
    assert sorted(os.listdir(os.path.join(mdir, "stills"))) == stills_before


def test_ld26_an_upscaled_photo_is_accepted_with_a_warning(env, monkeypatch, tmp_path, capsys):
    _Fakes(monkeypatch, vlm_up=False)
    small = _photos(tmp_path, 1, size=(750, 422))[0]
    big = _photos(tmp_path, 1, size=(768, 480), start=1)[0]
    assert ld.create(_create_args(photos=[small, big], description=lt.HARBOUR_DESC)) == 2
    captured = capsys.readouterr()
    assert captured.out.count("warning: --photo ") == 1
    assert ("warning: --photo %s: its 675x422 crop is upscaled 1.52x to 1024x640; stills built "
            "from it will be softer\n" % small) in captured.out
    assert "Error: the vision model " in captured.err
    tiny = _photos(tmp_path, 1, size=(500, 400), start=2)[0]
    assert ld.create(_create_args(photos=[small, tiny], description=lt.HARBOUR_DESC)) == 2
    captured = capsys.readouterr()
    assert "warning: --photo " not in captured.out
    assert "smaller than the 512x320 minimum" in captured.err
    assert os.listdir(env["locations"]) == []


def test_ld27_edits_reshoot_from_new_viewpoints():
    prompt = ld.EDIT_PROMPT % ((ld.EDIT_VIEWS[0],) + ld.EDIT_CONDITIONS[0])
    assert prompt.startswith("Re-shoot this exact place as a wide shot from further back, at dusk, "
                             "under a clear sky: move the camera")
    assert "furniture, fixtures, decor" in prompt
    assert "same camera position" not in prompt and "identical" not in prompt


# --- LY: dataset yield (docs/superpowers/specs/2026-11-02-location-yield-design.md) ---

SUBWAY_DESC = ("a dimly lit underground new york subway platform with white tiled walls, green steel "
               "columns, mosaic station name signs, a yellow edge strip and dark track beds")

def test_lyd4_each_edit_is_scored_against_its_own_source_photo(env, monkeypatch, tmp_path):
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 3),
                                  description=lt.MILL_DESC)) == 0
    stills = os.path.join(env["locations"], "old-mill", "stills")
    checks = fakes.checks()
    assert len(checks) == 24
    assert checks[3:] == [
        (ld.CHECK_PHOTO_PROMPT,
         ["file:" + os.path.join(stills, "loc_%02d.png" % (((n - 4) % 3) + 1)),
          "file:" + os.path.join(stills, "loc_%02d.png" % n)])
        for n in range(4, 25)]
    # edit 5 is checked against photo 2 and edit 6 against photo 3, not against photo 1
    assert checks[4][1][0] == "file:" + os.path.join(stills, "loc_02.png")
    assert checks[5][1][0] == "file:" + os.path.join(stills, "loc_03.png")
    assert _manifest(env, "old-mill")["reference"] == "source photo"


def test_lyd1_the_indoor_rule(tmp_path):
    assert ld.INDOOR_WORDS == frozenset([
        "atrium", "attic", "auditorium", "basement", "bathroom", "bedroom", "carpet", "carpeted",
        "cellar", "ceiling", "ceilings", "chandelier", "chandeliers", "classroom", "concourse",
        "corridor", "corridors", "crypt", "escalator", "escalators", "foyer", "hallway",
        "hallways", "indoor", "indoors", "interior", "interiors", "lobby", "room", "rooms",
        "subway", "tunnel", "tunnels", "underground", "wallpaper", "wallpapered"])
    assert len(ld.INDOOR_WORDS) == 36
    assert ld.indoor_word(SUBWAY_DESC) == "underground"
    cafe = ("a small café terrace in Montréal with wrought iron chairs, striped awnings, cracked "
            "terracotta tiles and a faded blue sign above the door")    # test_location_tool.py:35
    ui = ("a narrow cobbled harbour street lined with weathered stone warehouses, green wooden "
          "shutters, rusted mooring rings and faded red fishmonger signs above granite quays")
    for description in (lt.HARBOUR_DESC, lt.TEMPLE_DESC, lt.MILL_DESC, cafe, ui):
        assert ld.indoor_word(description) is None, description
    for word in sorted(ld.INDOOR_WORDS):
        assert ld.indoor_word("a quiet " + word + " with old fittings") == word
    for description in ("a grand ballroom with gilded mirrors", "a roomy yard with old sheds",
                        "an undergrounds market square"):
        assert ld.indoor_word(description) is None, description
    assert ld.indoor_word("a Subway entrance on a corner") == "subway"
    script = ("import py_compile, sys\n"
              "py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)\n")
    for python in ("/usr/bin/python3", sys.executable):
        if not os.path.isfile(python):
            continue                                     # an absent interpreter is skipped
        for k, rel in enumerate(("location_dataset.py", os.path.join("bin", "location"))):
            proc = subprocess.run([python, "-B", "-c", script, os.path.join(WS, rel),
                                   str(tmp_path / ("%d.pyc" % k))],
                                  capture_output=True, text=True, timeout=120)
            assert proc.returncode == 0, (python, rel, proc.stderr)


def test_lyd2_the_indoor_literals():
    views = ["Wide establishing shot from one end", "Wide shot from a high corner",
             "Eye-level view looking along the length", "Low-angle view from near the floor",
             "Medium shot of a single detail", "Close-up of a surface texture or sign"]
    assert ld.INDOOR_VIEWS == tuple(views)
    assert ld.INDOOR_LIGHTS == ("overhead", "dim", "bright", "warm", "cool", "shadow")
    assert ld.INDOOR_LIGHT_PHRASES == {
        "overhead": "under its own overhead lights", "dim": "in dim low light",
        "bright": "under bright even light", "warm": "in warm artificial light",
        "cool": "in cool white light", "shadow": "with deep shadows and pools of light"}
    assert ld.INDOOR_VARIANTS == [
        ("Wide establishing shot from one end", "overhead"),
        ("Wide establishing shot from one end", "dim"),
        ("Wide establishing shot from one end", "bright"),
        ("Wide establishing shot from one end", "warm"),
        ("Wide shot from a high corner", "dim"),
        ("Wide shot from a high corner", "bright"),
        ("Wide shot from a high corner", "warm"),
        ("Wide shot from a high corner", "cool"),
        ("Eye-level view looking along the length", "bright"),
        ("Eye-level view looking along the length", "warm"),
        ("Eye-level view looking along the length", "cool"),
        ("Eye-level view looking along the length", "shadow"),
        ("Low-angle view from near the floor", "warm"),
        ("Low-angle view from near the floor", "cool"),
        ("Low-angle view from near the floor", "shadow"),
        ("Low-angle view from near the floor", "overhead"),
        ("Medium shot of a single detail", "cool"),
        ("Medium shot of a single detail", "shadow"),
        ("Medium shot of a single detail", "overhead"),
        ("Medium shot of a single detail", "dim"),
        ("Close-up of a surface texture or sign", "shadow"),
        ("Close-up of a surface texture or sign", "overhead"),
        ("Close-up of a surface texture or sign", "dim"),
        ("Close-up of a surface texture or sign", "bright")]
    for view in views:
        lights = [light for v, light in ld.INDOOR_VARIANTS if v == view]
        assert len(lights) == 4 and len(set(lights)) == 4, view
    assert dict((light, sum(1 for _v, x in ld.INDOOR_VARIANTS if x == light))
                for light in ld.INDOOR_LIGHTS) == dict((light, 4) for light in ld.INDOOR_LIGHTS)
    assert ld.INDOOR_PROMPT == "%s of %s, %s, empty of people. %s."
    d = SUBWAY_DESC
    assert ld.indoor_prompt(*(ld.INDOOR_VARIANTS[0] + (d,))) == (
        "Wide establishing shot from one end of %s, under its own overhead lights, empty of "
        "people. photorealistic live-action film still, natural light." % d)
    assert ld.indoor_prompt(*(ld.INDOOR_VARIANTS[10] + (d,))) == (
        "Eye-level view looking along the length of %s, in cool white light, empty of people. "
        "photorealistic live-action film still, natural light." % d)
    assert ld.indoor_prompt(*(ld.INDOOR_VARIANTS[23] + (d,))) == (
        "Close-up of a surface texture or sign of %s, under bright even light, empty of people. "
        "photorealistic live-action film still, natural light." % d)


def test_lyd3_an_indoor_text_create(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="nyc-subway", description=SUBWAY_DESC, seed=7)) == 0
    stills = os.path.join(env["locations"], "nyc-subway", "stills")
    ((spec, step),) = fakes.child_specs
    assert step == "generate"
    assert spec["jobs"] == [{"prompt": ld.indoor_prompt(view, light, SUBWAY_DESC),
                             "output_path": os.path.join(stills, "loc_%02d.png" % n),
                             "seed": 7, "width": 1024, "height": 640}
                            for n, (view, light) in enumerate(ld.INDOOR_VARIANTS, start=1)]
    out = capsys.readouterr().out
    line = 'variants: indoor (the description has the word "underground")\n'
    assert line in out
    assert out.index(line) < out.index("=== generate: 24 stills ===")
    assert _manifest(env, "nyc-subway")["variant_set"] == "indoor"
    assert fakes.checks() == [(ld.CHECK_TEXT_PROMPT.replace("@@DESCRIPTION@@", SUBWAY_DESC),
                               ["file:" + os.path.join(stills, "loc_%02d.png" % n)])
                              for n in range(1, 25)]
    _Fakes(monkeypatch)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    assert _manifest(env)["variant_set"] == "outdoor"
    assert not [x for x in capsys.readouterr().out.splitlines() if x.startswith("variants:")]


def test_ly_review_focus_1_a_photo_location_with_an_indoor_description(env, monkeypatch,
                                                                         tmp_path, capsys):
    def _never(description):
        raise AssertionError("photo mode called indoor_word")

    monkeypatch.setattr(ld, "indoor_word", _never)
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="nyc-subway", photos=_photos(tmp_path, 2),
                                  description=SUBWAY_DESC)) == 0
    stills = os.path.join(env["locations"], "nyc-subway", "stills")
    ((spec, step),) = fakes.child_specs
    assert step == "edit"
    assert [job["prompt"] for job in spec["jobs"]] == [
        ld.EDIT_PROMPT % ((ld.EDIT_VIEWS[j - 1],) + ld.EDIT_CONDITIONS[j - 1]) for j in range(1, 23)]
    assert "variants:" not in capsys.readouterr().out
    assert _manifest(env, "nyc-subway")["variant_set"] is None
    assert [urls[0] for _prompt, urls in fakes.checks()[2:]] == [
        "file:" + os.path.join(stills, "loc_%02d.png" % (((n - 3) % 2) + 1)) for n in range(3, 25)]


def test_ly_review_focus_2_regenerate_with_a_new_description_switches_the_variants(
        env, monkeypatch, capsys):
    _Fakes(monkeypatch)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    capsys.readouterr()
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True, description=SUBWAY_DESC)) == 0
    assert ('variants: indoor (the description has the word "underground")\n'
            in capsys.readouterr().out)
    assert [job["prompt"] for job in fakes.child_specs[0][0]["jobs"]] == [
        ld.indoor_prompt(view, light, SUBWAY_DESC) for view, light in ld.INDOOR_VARIANTS]
    assert _manifest(env)["variant_set"] == "indoor"
    assert _record(env)["description"] == SUBWAY_DESC
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True, description=lt.HARBOUR_DESC)) == 0
    assert "variants:" not in capsys.readouterr().out
    assert [job["prompt"] for job in fakes.child_specs[0][0]["jobs"]] == [
        ld.gen_prompt(view, time, weather, lt.HARBOUR_DESC)
        for view, time, weather in ld.VARIANTS]
    assert _manifest(env)["variant_set"] == "outdoor"


def test_lyd13_round_labels_and_the_banner(tmp_path, monkeypatch):
    item = {"n": 12, "source": "generated", "match_score": 8, "kept": True, "reason": None,
            "round": 2}
    assert ld.cell_label(item) == "12 G r2 s8 kept"
    for value in (1, None, True):
        assert ld.cell_label(dict(item, round=value)) == "12 G s8 kept", value
    assert ld.cell_label(dict((k, item[k]) for k in item if k != "round")) == "12 G s8 kept"
    stills = tmp_path / "stills"
    stills.mkdir()
    items = [{"n": n, "source": "generated", "match_score": 9 if n <= 13 else 3, "kept": n <= 13,
              "reason": None if n <= 13 else "score 3", "round": 1} for n in range(1, 25)]
    texts = []
    real_text = ld.ImageDraw.ImageDraw.text
    monkeypatch.setattr(ld.ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, **kw: texts.append((xy, text)) or real_text(
                            self, xy, text, **kw))
    ld.write_contact_sheet(items, str(stills), str(tmp_path / "three.jpg"), rounds=3)
    ld.write_contact_sheet(items, str(stills), str(tmp_path / "one.jpg"), rounds=1)
    assert [text for xy, text in texts if xy == (4, 6)] == [
        "kept 13 of 24 (need 12) after 3 rounds", "kept 13 of 24 (need 12)"]


def _low(ns):
    """Check replies that score every still n in ns 3, so each is dropped as "score 3"."""
    return dict((n, dict(PASS, match_score=3)) for n in ns)


def _made(n, seed, score):
    """One entry of a manifest round's "made" list, for a still the fakes scored score."""
    return {"n": n, "seed": seed, "match_score": score, "kept": score >= 7,
            "reason": None if score >= 7 else "score %d" % score}


def _in_order(out, lines):
    """True when every line occurs in out, each after the end of the one before it."""
    at = 0
    for line in lines:
        found = out.find(line, at)
        if found < 0:
            return False
        at = found + len(line)
    return True


def _loc(stills, n):
    return os.path.join(stills, "loc_%02d.png" % n)


def test_lyd5_the_top_up_seed():
    assert ld.TOPUP_ROUNDS == 2
    for args, value in (((0, 2, 12), 526042623), ((0, 3, 12), 543898680),
                        ((0, 2, 13), 972079275), ((1, 2, 12), 1141495259),
                        ((7, 2, 21), 1210575679), ((2147483647, 3, 24), 520239272)):
        assert ld.topup_seed(*args) == value, args
    values = [ld.topup_seed(0, r, n) for r in (2, 3) for n in range(1, 25)]
    assert len(set(values)) == 48
    assert all(0 <= v <= 2147483647 for v in values)


def test_lyd6_a_top_up_round_reaches_12(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25)), _low(range(13, 25))])
    inner, seen = character_dataset.run_zimage_child, []

    def _child(spec, loc_dir, step):
        if step == "generate-round2":
            seen.append((len(fakes.checks()), list(fakes.server_calls)))
        return inner(spec, loc_dir, step)

    monkeypatch.setattr(character_dataset, "run_zimage_child", _child)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=5)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    stills = os.path.join(ldir, "stills")
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("untrained", 12)
    assert [step for _spec, step in fakes.child_specs] == ["generate", "generate-round2"]
    prompts = [ld.gen_prompt(*(v + (lt.HARBOUR_DESC,))) for v in ld.VARIANTS]
    assert fakes.child_specs[1][0]["jobs"] == [
        {"prompt": prompts[n - 1], "output_path": _loc(stills, n),
         "seed": ld.topup_seed(5, 2, n), "width": 1024, "height": 640} for n in range(12, 25)]
    assert fakes.existed[1] == [False] * 13
    assert fakes.server_calls == ["stop", "restore-wait", "stop", "restore-wait"]
    assert seen == [(24, ["stop", "restore-wait", "stop"])]
    assert [urls for _prompt, urls in fakes.checks()] == (
        [["file:" + _loc(stills, n)] for n in range(1, 25)]
        + [["file:" + _loc(stills, n)] for n in range(12, 25)])
    assert _in_order(capsys.readouterr().out, [
        "=== top-up round 2 of 3: regenerating 13 dropped stills with new seeds (kept 11, need "
        "12) ===\n", "=== generate: 13 stills ===\n", "=== check ===\n",
        "top-up round 2 of 3: kept 12 of 24 (need 12)\n",
        "dataset: 12/24 stills kept (minimum 12) in %s\n" % ldir,
        "next: review the contact sheet, then run bin/location train harbour-street\n"])
    manifest = _manifest(env)
    assert manifest["rounds"] == [
        {"round": 1, "made": [_made(n, 5, 9 if n < 12 else 3) for n in range(1, 25)], "kept": 11},
        {"round": 2, "made": [_made(n, ld.topup_seed(5, 2, n), 9 if n == 12 else 3)
                              for n in range(12, 25)], "kept": 12}]
    items = manifest["items"]
    assert (items[11]["seed"], items[11]["round"], items[11]["kept"]) == (
        ld.topup_seed(5, 2, 12), 2, True)
    assert (items[12]["seed"], items[12]["round"], items[12]["kept"]) == (
        ld.topup_seed(5, 2, 13), 2, False)
    assert (items[0]["seed"], items[0]["round"]) == (5, 1)
    assert sorted(os.listdir(os.path.join(ldir, "captions"))) == [
        "loc_%02d.txt" % n for n in range(1, 13)]


def test_lyd7_the_top_up_is_exhausted(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    texts = []
    real_text = ld.ImageDraw.ImageDraw.text
    monkeypatch.setattr(ld.ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, **kw: texts.append((xy, text)) or real_text(
                            self, xy, text, **kw))
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=5)) == 3
    ldir = os.path.join(env["locations"], "harbour-street")
    stills = os.path.join(ldir, "stills")
    assert [step for _spec, step in fakes.child_specs] == [
        "generate", "generate-round2", "generate-round3"]
    assert [(job["output_path"], job["seed"]) for job in fakes.child_specs[2][0]["jobs"]] == [
        (_loc(stills, n), ld.topup_seed(5, 3, n)) for n in range(12, 25)]
    assert fakes.server_calls == ["stop", "restore-wait"] * 3
    assert [r["kept"] for r in _manifest(env)["rounds"]] == [11, 11, 11]
    assert _err_line(capsys) == (
        "Error: only 11/24 stills kept (need 12): 13 score below 7; the dataset is kept in %s; "
        "run bin/location create harbour-street --regenerate --new-seed, or --regenerate "
        "--description TEXT with a clearer description" % ldir)
    assert [text for xy, text in texts if xy == (4, 6)][-1] == (
        "kept 11 of 24 (need 12) after 3 rounds")


def test_lyd8_a_photo_top_up_regenerates_edits_only(env, monkeypatch, tmp_path, capsys):
    paths = _photos(tmp_path, 3)
    people = dict(PASS, people_visible=True)
    first = dict((n, dict(PASS, match_score=5)) for n in range(4, 16))
    first[1] = people
    fakes = _Fakes(monkeypatch, rounds=[first, {1: people}])
    assert ld.create(_create_args(name="old-mill", photos=paths, description=lt.MILL_DESC,
                                  seed=2)) == 0
    stills = os.path.join(env["locations"], "old-mill", "stills")
    manifest = _manifest(env, "old-mill")
    assert [r["kept"] for r in manifest["rounds"]] == [11, 23]
    assert _record(env, "old-mill")["dataset"]["kept"] == 23
    assert len(fakes.child_specs) == 2
    spec, step = fakes.child_specs[1]
    assert (step, spec["skill"], spec["image"]) == ("edit-round2", "location_edit",
                                                    _loc(stills, 1))
    assert spec["jobs"] == [
        {"image": _loc(stills, ((n - 4) % 3) + 1),
         "prompt": ld.EDIT_PROMPT % ((ld.EDIT_VIEWS[n - 4],) + ld.EDIT_CONDITIONS[n - 4]),
         "output_path": _loc(stills, n), "seed": ld.topup_seed(2, 2, n), "width": 1024,
         "height": 640} for n in range(4, 16)]
    assert fakes.checks()[24:] == [
        (ld.CHECK_PHOTO_PROMPT, ["file:" + _loc(stills, ((n - 4) % 3) + 1),
                                 "file:" + _loc(stills, n)]) for n in range(4, 16)]
    photo = manifest["items"][0]
    assert (photo["kept"], photo["round"], photo["seed"]) == (False, None, None)
    capsys.readouterr()
    fakes = _Fakes(monkeypatch, rounds=[first, {1: people}])
    assert ld.create(_create_args(name="dock-one", photos=paths, description=lt.MILL_DESC,
                                  seed=2, force=True)) == 0
    assert len(fakes.child_specs) == 1
    assert "top-up" not in capsys.readouterr().out
    assert _record(env, "dock-one")["dataset"]["kept"] == 12


def test_lyd9_when_no_top_up_round_runs(env, monkeypatch, tmp_path, capsys):
    people = dict(PASS, people_visible=True)
    fakes = _Fakes(monkeypatch, replies=dict((n, people) for n in range(1, 14)))
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 24),
                                  description=lt.MILL_DESC)) == 3
    assert (fakes.child_specs, fakes.server_calls) == ([], [])
    assert _record(env, "old-mill")["dataset"]["kept"] == 11
    assert ("top-up: not run; no generated or edited stills were dropped\n"
            in capsys.readouterr().out)
    replies = dict((n, people) for n in range(1, 15))
    replies.update(_low([21, 22]))
    fakes = _Fakes(monkeypatch, replies=replies)
    assert ld.create(_create_args(name="dock-one", photos=_photos(tmp_path, 20, start=24),
                                  description=lt.MILL_DESC)) == 3
    assert len(fakes.child_specs) == 1
    assert _record(env, "dock-one")["dataset"]["kept"] == 8
    assert ("top-up: not run; 8 kept + 2 dropped generated or edited stills cannot reach 12\n"
            in capsys.readouterr().out)
    _Fakes(monkeypatch, replies=_low(range(21, 25)))
    assert ld.create(_create_args(description="The " + lt.HARBOUR_DESC[2:] + ".", seed=7)) == 0
    out = capsys.readouterr().out
    assert "top-up" not in out and "variants:" not in out
    assert len(_manifest(env)["rounds"]) == 1


def test_lyd10_a_still_blocked_again_in_a_top_up_round(env, monkeypatch):
    fakes = _Fakes(monkeypatch, skip_n=[12], rounds=[_low(range(13, 25)), {}])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    manifest = _manifest(env)
    assert [r["kept"] for r in manifest["rounds"]] == [11, 23]
    item = manifest["items"][11]
    assert (item["kept"], item["reason"], item["round"], item["seed"]) == (
        False, "blocked by the content screen", 2, ld.topup_seed(0, 2, 12))
    assert not os.path.exists(os.path.join(ldir, "stills", "loc_12.png"))
    assert fakes.existed[1] == [False] * 13


def test_lyd11_a_failure_or_interrupt_in_a_top_up_round(env, monkeypatch, capsys):
    error = character_dataset.DatasetError("Z-Image child process exited -9; log: /x/logs/g.log")
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))], child_error=error,
                   child_error_at=2)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 1
    assert fakes.server_calls == ["stop", "restore-wait", "stop", "restore-wait"]
    assert _err_line(capsys) == "Error: Z-Image child process exited -9; log: /x/logs/g.log"
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("dataset", 11)
    assert len(_manifest(env)["rounds"]) == 1
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))], child_error=KeyboardInterrupt(),
                   child_error_at=2)
    assert ld.create(_create_args(name="old-mill", description=lt.MILL_DESC)) == 1
    assert fakes.server_calls == ["stop", "restore-wait", "stop", "restore"]
    assert _err_line(capsys) == (
        "Error: aborted; the dataset in %s is incomplete (a still of the unfinished round may be "
        "missing or unchecked); run bin/location create old-mill --regenerate to start again"
        % os.path.join(env["locations"], "old-mill"))


def test_lyd12_top_up_seeds_follow_the_location_seed(env, monkeypatch):
    def _seeds(fakes, k):
        return [job["seed"] for job in fakes.child_specs[k][0]["jobs"]]

    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=5)) == 3
    first = _seeds(fakes, 1)
    assert first == [ld.topup_seed(5, 2, n) for n in range(12, 25)]
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    assert ld.create(_create_args(regenerate=True, new_seed=True)) == 3
    assert _record(env)["seed"] == 6
    assert _seeds(fakes, 0) == [6] * 24
    assert _seeds(fakes, 1) == [ld.topup_seed(6, 2, n) for n in range(12, 25)]
    assert _seeds(fakes, 2) == [ld.topup_seed(6, 3, n) for n in range(12, 25)]
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    assert ld.create(_create_args(name="dock-one", description=lt.HARBOUR_DESC, seed=5)) == 3
    assert _seeds(fakes, 1) == first


def test_ly_review_focus_3_the_vision_model_fails_in_a_top_up_round(env, monkeypatch, capsys):
    down = RuntimeError("VLM request failed: connection refused")
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25)), dict((n, down) for n in range(12, 25))])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 1
    assert _err_line(capsys) == "Error: VLM request failed: connection refused"
    assert fakes.server_calls == ["stop", "restore-wait"] * 2
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("dataset", 11)
    manifest = _manifest(env)
    assert len(manifest["rounds"]) == 1
    assert [item["round"] for item in manifest["items"]] == [1] * 24
    ldir = os.path.join(env["locations"], "harbour-street")
    assert sorted(os.listdir(os.path.join(ldir, "captions"))) == [
        "loc_%02d.txt" % n for n in range(1, 12)]
    assert sorted(os.listdir(os.path.join(ldir, "videos"))) == [
        "loc_%02d.mp4" % n for n in range(1, 12)]


def test_ly_review_focus_4_regenerate_after_a_failed_top_up_round(env, monkeypatch):
    error = character_dataset.DatasetError("Z-Image child process exited -9; log: /x/logs/g.log")
    _Fakes(monkeypatch, rounds=[_low(range(12, 25))], child_error=error, child_error_at=2)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 1
    stills = os.path.join(env["locations"], "harbour-street", "stills")
    assert sorted(os.listdir(stills)) == ["loc_%02d.png" % n for n in range(1, 12)]
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True)) == 0
    assert [step for _spec, step in fakes.child_specs] == ["generate"]
    assert len(fakes.child_specs[0][0]["jobs"]) == 24
    manifest = _manifest(env)
    assert [r["round"] for r in manifest["rounds"]] == [1]
    assert [(i["round"], i["seed"], i["kept"]) for i in manifest["items"]] == [(1, 0, True)] * 24
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("untrained", 24)
    assert sorted(os.listdir(stills)) == ["loc_%02d.png" % n for n in range(1, 25)]


def test_ly_review_focus_5_a_still_kept_in_a_top_up_round_is_trained(env, monkeypatch):
    _Fakes(monkeypatch, rounds=[_low(range(12, 25)), _low(range(13, 25))])
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=5)) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    assert sorted(os.listdir(os.path.join(ldir, "videos"))) == [
        "loc_%02d.mp4" % n for n in range(1, 13)]
    with open(os.path.join(ldir, "captions", "loc_12.txt"), encoding="utf-8") as f:
        assert f.read() == _manifest(env)["items"][11]["caption"]
    pairs = []
    monkeypatch.setattr(character_dataset, "train_stills_lora",
                        lambda loc_dir, p, prompt, seed, kept_ok, skipped: pairs.extend(p) or "ok")
    assert ld._train_stills(_record(env)) == "ok"
    assert pairs == [(os.path.join(ldir, "stills", "loc_%02d.png" % n),
                      os.path.join(ldir, "captions", "loc_%02d.txt" % n)) for n in range(1, 13)]


# --- LYD14, LYD15: the final-review amendments (yield spec Section 9a, LYA1-LYA2) ----------

def test_lyd14_the_photo_check_judges_the_candidate_alone(env, monkeypatch, tmp_path):
    assert ld._PHOTO_KEYS == (
        '"people_visible": true when any person or part of a person is visible anywhere in the '
        'candidate (the second image), else false; people in the reference (the first image) do '
        'not count. "shot", "time_of_day" and "weather" describe the candidate. "shot": exactly '
        'one of extreme wide shot, wide shot, medium shot, medium close-up, close-up, extreme '
        'close-up. "time_of_day": exactly one of dawn, midday, golden hour, dusk, night. '
        '"weather": exactly one of clear, overcast, rain, fog, snow.')
    assert ld.CHECK_PHOTO_PROMPT.endswith(" " + ld._PHOTO_KEYS)
    assert ld.CHECK_PHOTO_PROMPT.count("people_visible") == 1
    assert "anywhere in the image" not in ld.CHECK_PHOTO_PROMPT
    # The one-image prompts keep the shared keys byte for byte (LYK2).
    assert "anywhere in the image" in ld._KEYS
    assert ld.CHECK_TEXT_PROMPT.endswith(" " + ld._KEYS)
    assert ld.TAG_PROMPT.endswith(" " + ld._KEYS)
    # The reply format is unchanged, and people in a candidate still drop it.
    fakes = _Fakes(monkeypatch, replies={5: dict(PASS, people_visible=True)})
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 3),
                                  description=lt.MILL_DESC)) == 0
    stills = os.path.join(env["locations"], "old-mill", "stills")
    checks = fakes.checks()
    assert [prompt for prompt, _urls in checks] == (
        [ld.TAG_PROMPT] * 3 + [ld.CHECK_PHOTO_PROMPT] * 21)
    assert checks[4][1] == ["file:" + _loc(stills, 2), "file:" + _loc(stills, 5)]
    item = _manifest(env, "old-mill")["items"][4]
    assert (item["kept"], item["reason"], item["people_visible"]) == (
        False, "people visible", True)
    assert _record(env, "old-mill")["dataset"]["kept"] == 23


def _busy_after(monkeypatch, free_calls):
    """Replace busy_process with a fake that finds nothing for its first free_calls calls (the
    preflight is the first) and then a render; return the list that records the calls."""
    calls = []

    def _busy():
        calls.append(len(calls) + 1)
        return None if len(calls) <= free_calls else (4242, "python3 bin/ltx-movie render")

    monkeypatch.setattr(character_dataset, "busy_process", _busy)
    return calls


def test_lyd15_a_busy_process_stops_the_top_up(env, monkeypatch, capsys):
    line = ("top-up: not run; a render or training process is running (pid 4242: python3 "
            "bin/ltx-movie render)\n")
    # Busy before round 2: no top-up round runs, and round 1's record stands.
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    calls = _busy_after(monkeypatch, 1)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=5)) == 3
    ldir = os.path.join(env["locations"], "harbour-street")
    assert calls == [1, 2]
    assert [step for _spec, step in fakes.child_specs] == ["generate"]
    assert fakes.server_calls == ["stop", "restore-wait"]
    out, err = capsys.readouterr()
    assert "=== top-up round" not in out
    assert _in_order(out, [line, "dataset: 11/24 stills kept (minimum 12) in %s\n" % ldir])
    assert err.strip().splitlines()[-1] == (
        "Error: only 11/24 stills kept (need 12): 13 score below 7; the dataset is kept in %s; "
        "run bin/location create harbour-street --regenerate --new-seed, or --regenerate "
        "--description TEXT with a clearer description" % ldir)
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("dataset", 11)
    assert [r["round"] for r in _manifest(env)["rounds"]] == [1]
    assert len(os.listdir(os.path.join(ldir, "stills"))) == 24
    # Busy before round 3: round 2 runs, round 3 does not.
    fakes = _Fakes(monkeypatch, rounds=[_low(range(12, 25))])
    calls = _busy_after(monkeypatch, 2)
    assert ld.create(_create_args(name="old-mill", description=lt.MILL_DESC, seed=5)) == 3
    assert calls == [1, 2, 3]
    assert [step for _spec, step in fakes.child_specs] == ["generate", "generate-round2"]
    assert fakes.server_calls == ["stop", "restore-wait"] * 2
    out = capsys.readouterr().out
    assert _in_order(out, ["top-up round 2 of 3: kept 11 of 24 (need 12)\n", line,
                           "dataset: 11/24 stills kept"])
    assert "=== top-up round 3" not in out
    assert [r["round"] for r in _manifest(env, "old-mill")["rounds"]] == [1, 2]
    # Round 1 keeps 24: busy_process runs only at the preflight, as before.
    _Fakes(monkeypatch)
    calls = _busy_after(monkeypatch, 1)
    assert ld.create(_create_args(name="dock-one", description=lt.TEMPLE_DESC)) == 0
    assert calls == [1]
    assert "top-up" not in capsys.readouterr().out


# --- QET18 (qwen edit models QE33): run_edit_child routes by the spec's edit key -----------------------------

def test_qet18_run_edit_child_routes_by_the_edit_key(tmp_path, monkeypatch):
    char_dir = str(tmp_path / "loc")
    a, b = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    out = [str(tmp_path / ("loc_%02d.png" % n)) for n in (3, 4)]
    base = {"image": a, "skill": "location_edit", "model": character_dataset.EDIT_MODEL,
            "lora_repo": character_dataset.EDIT_LORA_REPO, "lora_file": character_dataset.EDIT_LORA_FILE,
            "steps": character_dataset.EDIT_STEPS, "true_cfg": character_dataset.EDIT_TRUE_CFG,
            "jobs": [{"image": a, "prompt": "north view", "output_path": out[0], "seed": 4, "width": 1024,
                      "height": 640},
                     {"image": b, "prompt": "south view", "output_path": out[1], "seed": 4, "width": 1024,
                      "height": 640}]}
    runs, calls = [], []

    def _run_logged(cmd, log_path, cwd, env, timeout_s):
        spec_path = cmd[cmd.index("--spec") + 1]
        with open(spec_path, encoding="utf-8") as f:
            text = f.read()
        runs.append({"cmd": cmd, "text": text, "log": log_path, "timeout": timeout_s, "spec_path": spec_path})
        with open(json.loads(text)["report_path"], "w", encoding="utf-8") as f:
            json.dump({"jobs": [{"output_path": p, "status": "ok", "seconds": 1.0} for p in out]}, f)
        return 0

    def _run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                  noun="job"):
        calls.append({"model_id": model_id, "loras": loras, "jobs": jobs, "size": (width, height), "skill": skill,
                      "work_dir": work_dir, "log_path": log_path})
        return [{"n": j["n"], "output_path": j["output_path"], "status": "ok", "seconds": 2.5} for j in jobs], None

    monkeypatch.setattr(character_dataset, "run_logged", _run_logged)
    monkeypatch.setattr(qwen_edit, "run_jobs", _run_jobs)
    for edit in (None, {"qwen_model": "qwen2511-bf16", "loras": []}):
        spec = dict(base) if edit is None else dict(base, edit=edit)
        report = character_dataset.run_edit_child(spec, char_dir, "edit")
        run = runs[-1]
        stem = run["log"][:-len(".log")]
        assert run["cmd"] == [sys.executable, os.path.join(WS, "character_dataset.py"), "qwenedit", "--spec",
                              stem + ".spec.json"]
        assert run["text"] == json.dumps(dict(base, report_path=stem + ".report.json"), indent=2)
        assert run["timeout"] == character_dataset.EDIT_CHILD_TIMEOUT_S
        assert report == {"jobs": [{"output_path": p, "status": "ok", "seconds": 1.0} for p in out]}
    assert calls == []
    unc = [{"id": "uncensored", "scale": 1.0}]
    report = character_dataset.run_edit_child(dict(base, edit={"qwen_model": "qwen21-q4", "loras": unc}), char_dir,
                                              "edit-round2")
    (call,) = calls
    log = call["log_path"]
    assert log.startswith(os.path.join(char_dir, "logs") + os.sep) and log.endswith("-edit-round2.log")
    assert (call["model_id"], call["loras"], call["size"], call["skill"], call["work_dir"]) == (
        "qwen21-q4", unc, (1024, 640), "location_edit", log[:-len(".log")])
    assert call["jobs"] == [
        {"n": 1, "seed": 4, "prompt": "north view", "source": a, "stage_path": str(tmp_path / "loc_03.pending.png"),
         "output_path": out[0]},
        {"n": 2, "seed": 4, "prompt": "south view", "source": b, "stage_path": str(tmp_path / "loc_04.pending.png"),
         "output_path": out[1]}]
    assert report == {"jobs": [{"output_path": p, "status": "ok", "seconds": 2.5} for p in out]}
    character = {"image": a, "model": character_dataset.EDIT_MODEL, "lora_repo": character_dataset.EDIT_LORA_REPO,
                 "lora_file": character_dataset.EDIT_LORA_FILE, "steps": 8, "true_cfg": 1.0,
                 "edit": {"qwen_model": "qwen21-q4", "loras": unc},
                 "jobs": [{"prompt": "a pose", "output_path": out[0], "seed": 0, "width": 1024, "height": 640}]}
    character_dataset.run_edit_child(character, char_dir, "edit")
    assert (calls[-1]["skill"], calls[-1]["jobs"][0]["source"]) == ("character_edit", a)

    def _failing(*args, **kwargs):
        return [], "Qwen-Image-2.1 q4 child exited 1: boom"

    monkeypatch.setattr(qwen_edit, "run_jobs", _failing)
    with pytest.raises(character_dataset.DatasetError) as info:
        character_dataset.run_edit_child(character, char_dir, "edit")
    assert str(info.value) == "Qwen-Image-2.1 q4 child exited 1: boom; log: %s" % info.value.log_path
    assert info.value.log_path.endswith("-edit.log")

    def _unavailable(*args, **kwargs):
        raise qwen_edit.Unavailable("LoRA Uncensored (abenzerps) is unavailable: gone")

    monkeypatch.setattr(qwen_edit, "run_jobs", _unavailable)
    with pytest.raises(character_dataset.DatasetError) as info:
        character_dataset.run_edit_child(character, char_dir, "edit")
    assert str(info.value) == "LoRA Uncensored (abenzerps) is unavailable: gone"


# --- QET13-QET17 (qwen edit models QE25-QE30): the Qwen selection of photo edits ---------------------------

UNC = [{"id": "uncensored", "scale": 1.0}]


def _floors(monkeypatch):
    """Replace wait_for_avail with a recorder of the floors it is asked for; returns the list."""
    floors = []
    monkeypatch.setattr(character_dataset, "wait_for_avail", lambda gib, timeout_s: floors.append(gib) or True)
    return floors


def test_qet13_a_photo_create_records_the_selection(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch)
    floors = _floors(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 2), description=lt.MILL_DESC)) == 0
    ((spec, step),) = fakes.child_specs
    stills = os.path.join(env["locations"], "old-mill", "stills")
    assert (step, spec["skill"], spec["edit"]) == ("edit", "location_edit", {"qwen_model": "qwen21-q4", "loras": UNC})
    assert [job["image"] for job in spec["jobs"][:2]] == [_loc(stills, 1), _loc(stills, 2)]
    assert _record(env, "old-mill")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    manifest = _manifest(env, "old-mill")
    text = qwen_edit.generator_text("qwen21-q4", UNC)
    assert (manifest["generator"], manifest["edit"]) == (text, qwen_edit.settings("qwen21-q4", UNC))
    assert list(manifest) == ["source", "trigger", "description", "seed", "min_score", "reference", "generator",
                              "edit", "variant_set", "rounds", "items"]
    assert floors == [20.0]
    assert "edit model: %s" % text in capsys.readouterr().out.splitlines()
    fakes = _Fakes(monkeypatch)
    floors = _floors(monkeypatch)
    assert ld.create(_create_args(name="dock-one", photos=_photos(tmp_path, 2), description=lt.MILL_DESC,
                                  qwen_model="qwen2511-bf16")) == 0
    spec = fakes.child_specs[0][0]
    assert spec["edit"] == {"qwen_model": "qwen2511-bf16", "loras": []}
    assert (spec["model"], spec["lora_file"], spec["steps"]) == (
        character_dataset.EDIT_MODEL, character_dataset.EDIT_LORA_FILE, 8)
    assert _manifest(env, "dock-one")["generator"] == (
        "Qwen/Qwen-Image-Edit-2511 + Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors, 8 steps")
    assert floors == [64.0]


def test_qet14_the_options_need_a_photo_location(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch)
    engine_kept = "Error: " + ld.ENGINE_KEPT % "harbour-street"
    for extra, text in (({"lora": ["uncensored=1"]}, "Error: --lora needs --qwen-model"),
                        ({"qwen_model": "qwen2511-q4"}, "Error: " + NO_TEXT % "qwen2511-q4")):
        assert ld.create(_create_args(description=lt.HARBOUR_DESC, **extra)) == 2, extra
        assert _err_line(capsys) == text
    assert not os.path.exists(os.path.join(env["locations"], "harbour-street"))
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    path = os.path.join(env["locations"], "harbour-street", "location.json")
    with open(path, encoding="utf-8") as f:
        before = f.read()
    assert "edit" not in json.loads(before)
    assert ld.create(_create_args(regenerate=True, qwen_model="qwen21-q4")) == 2
    assert _err_line(capsys) == engine_kept
    with open(path, encoding="utf-8") as f:
        assert f.read() == before
    paths = _photos(tmp_path, 2)
    assert ld.create(_create_args(name="old-mill", photos=paths, description=lt.MILL_DESC,
                                  lora=["uncensored=1"])) == 2
    assert _err_line(capsys) == "Error: --lora needs --qwen-model"
    assert ld.create(_create_args(name="old-mill", photos=paths, description=lt.MILL_DESC, qwen_model="flux")) == 2
    assert _err_line(capsys) == ("Error: --qwen-model must be one of qwen21-q4, qwen21-q8, qwen21-bf16, "
                                 "qwen2511-q4, qwen2511-bf16")
    assert not os.path.exists(os.path.join(env["locations"], "old-mill"))
    assert len(fakes.child_specs) == 1


def test_qet16_regenerate_records_the_selection_under_the_lock(env, monkeypatch, tmp_path, capsys):
    _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 2), description=lt.MILL_DESC)) == 0
    path = os.path.join(env["locations"], "old-mill", "location.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    del data["edit"]                                    # a photo location made before this feature
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    _Fakes(monkeypatch)
    writes = []
    real_write = ll.write_location
    monkeypatch.setattr(ll, "write_location", lambda d: writes.append((d["seed"], d.get("edit"))) or real_write(d))
    assert ld.create(_create_args(name="old-mill", regenerate=True, new_seed=True, qwen_model="qwen21-q8")) == 0
    assert writes[0] == (1, qwen_edit.settings("qwen21-q8", []))
    assert _record(env, "old-mill")["edit"] == qwen_edit.settings("qwen21-q8", [])
    assert "edit model: %s" % qwen_edit.generator_text("qwen21-q8", []) in capsys.readouterr().out.splitlines()
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", regenerate=True)) == 0
    assert _record(env, "old-mill")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert fakes.child_specs[0][0]["edit"] == {"qwen_model": "qwen21-q4", "loras": UNC}
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", regenerate=True, qwen_model="qwen2511-bf16")) == 0
    spec = fakes.child_specs[0][0]
    assert spec["edit"] == {"qwen_model": "qwen2511-bf16", "loras": []}
    assert {k: spec[k] for k in ("skill", "model", "lora_repo", "lora_file", "steps", "true_cfg")} == {
        "skill": "location_edit", "model": character_dataset.EDIT_MODEL,
        "lora_repo": character_dataset.EDIT_LORA_REPO, "lora_file": character_dataset.EDIT_LORA_FILE,
        "steps": 8, "true_cfg": 1.0}


def test_qet17_top_up_rounds_reuse_the_selection(env, monkeypatch, tmp_path):
    first = dict((n, dict(PASS, match_score=5)) for n in range(4, 17))
    fakes = _Fakes(monkeypatch, rounds=[first, first, {}])
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 3), description=lt.MILL_DESC,
                                  qwen_model="qwen21-q8", lora=["uncensored=0.5"])) == 0
    assert [step for _spec, step in fakes.child_specs] == ["edit", "edit-round2", "edit-round3"]
    assert [spec["edit"] for spec, _step in fakes.child_specs] == [
        {"qwen_model": "qwen21-q8", "loras": [{"id": "uncensored", "scale": 0.5}]}] * 3
    assert [r["kept"] for r in _manifest(env, "old-mill")["rounds"]] == [11, 11, 24]


# --- Review Focus 3: a 24-photo location runs no edit and needs no editor -----------------------------------

def test_qe_review_focus_3_a_24_photo_location_needs_no_editor(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch, missing=["Qwen/Qwen-Image-Edit-2511"])
    monkeypatch.setattr(character_dataset, "edit_selection_problem",
                        lambda model_id, loras: "Qwen-Image-2.1 q4 is unavailable: not installed here")
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 24, size=(768, 480)),
                                  description=lt.MILL_DESC)) == 0
    assert fakes.child_specs == []
    manifest = _manifest(env, "old-mill")
    assert manifest["generator"] == "photos only" and "edit" not in manifest
    assert _record(env, "old-mill")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [line for line in capsys.readouterr().out.splitlines() if line.startswith("edit model:")] == []


# --- Qwen engine for character and location creation (docs/superpowers/specs/2026-11-28-qwen-character-location-
# engine-design.md, Section 6.2: QCLT7-QCLT14, and the plan's Review Focus 3) -------------------------------------

QWEN_FAILURE = "Qwen-Image-2.1 q4 child exited 1: boom"
NO_TEXT = ("%s edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, "
           "qwen21-q8 or qwen21-bf16")
LOCATION_KEPT = ("--qwen-model and --lora apply only to photo locations and to text locations created with "
                 "--qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a location was "
                 "created with")


class _FakeRunJobs(object):
    """Spec 6's fake of qwen_edit.run_jobs (installed by the constructor). It records each call as a dict of its
    arguments (jobs and loras deep-copied) plus "existed", whether each job's output existed when the call started;
    appends "qwen:<number of jobs>" to events and, with fakes, ({"jobs": jobs}, "run_jobs") to fakes.child_specs, so
    _Fakes(rounds=...) advances per Qwen round. Then: raise_at[call] is raised (1-based call index); on call
    failure_at every job fails with QWEN_FAILURE and no file is written; otherwise each job gets a width x height RGB
    PNG at its output_path, except the (call, n) pairs in blocked (status "blocked", no file)."""

    def __init__(self, monkeypatch, events=None, blocked=(), failure_at=None, fakes=None, raise_at=None):
        self.calls, self.events, self.blocked = [], events, set(blocked)
        self.failure_at, self.fakes, self.raise_at = failure_at, fakes, dict(raise_at or {})
        monkeypatch.setattr(qwen_edit, "run_jobs", self)

    def __call__(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.calls.append({"model_id": model_id, "loras": json.loads(json.dumps(loras)),
                           "jobs": json.loads(json.dumps(jobs)), "width": width, "height": height, "skill": skill,
                           "work_dir": work_dir, "log_path": log_path, "noun": noun,
                           "existed": [os.path.exists(job["output_path"]) for job in jobs]})
        index = len(self.calls)
        if self.events is not None:
            self.events.append("qwen:%d" % len(jobs))
        if self.fakes is not None:
            self.fakes.child_specs.append(({"jobs": json.loads(json.dumps(jobs))}, "run_jobs"))
        if index in self.raise_at:
            raise self.raise_at[index]
        if index == self.failure_at:
            return ([{"n": job["n"], "output_path": job["output_path"], "status": "failed", "seconds": None}
                     for job in jobs], QWEN_FAILURE)
        results = []
        for job in jobs:
            if (index, job["n"]) in self.blocked:
                results.append({"n": job["n"], "output_path": job["output_path"], "status": "blocked",
                                "seconds": 1.0})
                continue
            Image.new("RGB", (width, height), (60, 90, 120)).save(job["output_path"])
            results.append({"n": job["n"], "output_path": job["output_path"], "status": "ok", "seconds": 1.0})
        return results, None


def _qwen_create(**kw):
    """A text create of harbour-street with seed 7 and qwen21-q4 + uncensored @ 1 (spec QCLT7)."""
    args = dict(description=lt.HARBOUR_DESC, seed=7, qwen_model="qwen21-q4", lora=["uncensored=1"])
    args.update(kw)
    return _create_args(**args)


def _no_zimage(*args):
    pytest.fail("the Z-Image child ran")


# --- QCLT7 (QCLK3): a Qwen text create ---------------------------------------------------------------------------

def test_qclt7_a_qwen_text_create(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    floors = _floors(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    monkeypatch.setattr(character_dataset, "run_zimage_child", _no_zimage)
    assert ld.create(_qwen_create()) == 0
    ldir = os.path.join(env["locations"], "harbour-street")
    stills = os.path.join(ldir, "stills")
    (call,) = run.calls
    assert (call["model_id"], call["loras"], call["width"], call["height"], call["skill"]) == (
        "qwen21-q4", UNC, 1024, 640, "location_qwen_text")
    assert call["jobs"] == [{"n": n, "seed": 7, "prompt": ld.gen_prompt(view, time, weather, lt.HARBOUR_DESC),
                             "source": None, "sources": [],
                             "stage_path": os.path.join(stills, "loc_%02d.pending.png" % n),
                             "output_path": _loc(stills, n)}
                            for n, (view, time, weather) in enumerate(ld.VARIANTS, start=1)]
    assert re.fullmatch(re.escape(os.path.join(ldir, "logs")) + r"/\d{8}T\d{6}Z-qwen-text", call["work_dir"])
    assert call["log_path"] == call["work_dir"] + ".log"
    assert fakes.server_calls == ["stop", "qwen:24", "restore-wait"]
    assert floors == [20.0]
    assert fakes.checks() == [(ld.CHECK_TEXT_PROMPT.replace("@@DESCRIPTION@@", lt.HARBOUR_DESC),
                               ["file:" + _loc(stills, n)]) for n in range(1, 25)]
    data = _record(env)
    assert (data["edit"], data["source"], data["photos"]) == (qwen_edit.settings("qwen21-q4", UNC), "text", [])
    assert (data["status"], data["dataset"]["kept"]) == ("untrained", 24)
    manifest = _manifest(env)
    text = qwen_edit.generator_text("qwen21-q4", UNC)
    assert (manifest["generator"], manifest["edit"], manifest["variant_set"]) == (text, data["edit"], "outdoor")
    keys = list(manifest)
    assert keys[keys.index("generator") + 1:] == ["edit", "variant_set", "rounds", "items"]
    out = capsys.readouterr().out.splitlines()
    for line in ("=== qwen-text: 24 stills ===", "image engine: %s" % text,
                 "Running: Qwen-Image-2.1 q4 text-to-image of 24 stills; log: %s" % call["log_path"]):
        assert line in out, line


# --- QCLT8: an indoor description keeps the indoor variant set -----------------------------------------------------

def test_qclt8_an_indoor_qwen_text_create(env, monkeypatch):
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_create_args(name="nyc-subway", description=SUBWAY_DESC, seed=7, qwen_model="qwen21-q4")) == 0
    stills = os.path.join(env["locations"], "nyc-subway", "stills")
    (call,) = run.calls
    assert [(j["prompt"], j["seed"], j["output_path"]) for j in call["jobs"]] == [
        (ld.indoor_prompt(view, light, SUBWAY_DESC), 7, _loc(stills, n))
        for n, (view, light) in enumerate(ld.INDOOR_VARIANTS, start=1)]
    assert call["loras"] == [] and _manifest(env, "nyc-subway")["variant_set"] == "indoor"


# --- QCLT9: the top-up rounds stay Qwen and zero-reference --------------------------------------------------------

def test_qclt9_qwen_top_up_rounds(env, monkeypatch):
    first = dict((n, dict(PASS, match_score=5)) for n in range(4, 17))
    fakes = _Fakes(monkeypatch, rounds=[first, first, {}])
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_qwen_create()) == 0
    stills = os.path.join(env["locations"], "harbour-street", "stills")
    assert [len(c["jobs"]) for c in run.calls] == [24, 13, 13]
    for r, call in ((2, run.calls[1]), (3, run.calls[2])):
        assert [(j["n"], j["output_path"], j["seed"], j["source"], j["sources"]) for j in call["jobs"]] == [
            (i, _loc(stills, n), ld.topup_seed(7, r, n), None, []) for i, n in enumerate(range(4, 17), start=1)]
        assert call["work_dir"].endswith("-qwen-text-round%d" % r)
        assert call["existed"] == [False] * 13
    assert [r["kept"] for r in _manifest(env)["rounds"]] == [11, 11, 24]
    assert fakes.server_calls == ["stop", "qwen:24", "restore-wait", "stop", "qwen:13", "restore-wait",
                                  "stop", "qwen:13", "restore-wait"]


# --- QCLT10 (QCLK6): qwen2511 cannot draw a text location ---------------------------------------------------------

def test_qclt10_qwen2511_is_refused_for_text_stills(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    for model in ("qwen2511-q4", "qwen2511-bf16"):
        assert ld.create(_create_args(description=lt.HARBOUR_DESC, qwen_model=model)) == 2, model
        assert _err_line(capsys) == "Error: " + NO_TEXT % model
    assert not os.path.exists(os.path.join(env["locations"], "harbour-street")) and run.calls == []
    assert ld.create(_qwen_create()) == 0
    path = os.path.join(env["locations"], "harbour-street", "location.json")
    with open(path, "rb") as f:
        before = f.read()
    assert ld.create(_create_args(regenerate=True, qwen_model="qwen2511-q4")) == 2
    assert _err_line(capsys) == "Error: " + NO_TEXT % "qwen2511-q4"
    with open(path, "rb") as f:
        assert f.read() == before
    assert len(run.calls) == 1


# --- QCLT11 (QCLK1): a text create without the options stays Z-Image ----------------------------------------------

def test_qclt11_a_text_create_without_options_stays_z_image(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC, seed=7)) == 0
    stills = os.path.join(env["locations"], "harbour-street", "stills")
    ((spec, step),) = fakes.child_specs
    assert step == "generate"
    assert spec == {"jobs": [{"prompt": ld.gen_prompt(view, time, weather, lt.HARBOUR_DESC),
                              "output_path": _loc(stills, n), "seed": 7, "width": 1024, "height": 640}
                             for n, (view, time, weather) in enumerate(ld.VARIANTS, start=1)], "loras": None}
    assert "edit" not in _record(env)
    manifest = _manifest(env)
    assert manifest["generator"] == "Z-Image" and "edit" not in manifest
    assert run.calls == [] and fakes.server_calls == ["stop", "restore-wait"]
    assert [line for line in capsys.readouterr().out.splitlines() if line.startswith("image engine:")] == []


# --- QCLT12 (F7): regenerate keeps the Qwen engine -----------------------------------------------------------------

def test_qclt12_regenerate_keeps_the_qwen_engine(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_qwen_create()) == 0
    capsys.readouterr()
    stills = os.path.join(env["locations"], "harbour-street", "stills")
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    monkeypatch.setattr(character_dataset, "run_zimage_child", _no_zimage)
    writes = []
    real_write = ll.write_location
    monkeypatch.setattr(ll, "write_location", lambda d: writes.append((d["seed"], d.get("edit"))) or real_write(d))
    assert ld.create(_create_args(regenerate=True, new_seed=True)) == 0
    assert writes[0] == (8, qwen_edit.settings("qwen21-q4", UNC))
    (call,) = run.calls
    assert len(call["jobs"]) == 24 and set(j["seed"] for j in call["jobs"]) == {8}
    out = capsys.readouterr().out.splitlines()
    assert "seed: 7 -> 8" in out and "image engine: %s" % qwen_edit.generator_text("qwen21-q4", UNC) in out
    assert sorted(os.listdir(stills)) == ["loc_%02d.png" % n for n in range(1, 25)]
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_create_args(regenerate=True, qwen_model="qwen21-q8")) == 0
    assert _record(env)["edit"] == qwen_edit.settings("qwen21-q8", [])
    assert (run.calls[0]["model_id"], run.calls[0]["loras"]) == ("qwen21-q8", [])
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_create_args(regenerate=True, description=lt.MILL_DESC)) == 0
    assert run.calls[0]["jobs"][0]["prompt"] == ld.gen_prompt(*(ld.VARIANTS[0] + (lt.MILL_DESC,)))
    assert _record(env)["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert sorted(os.listdir(stills)) == ["loc_%02d.png" % n for n in range(1, 25)]


# --- QCLT13: a Z-Image record keeps Z-Image -------------------------------------------------------------------------

def test_qclt13_a_z_image_record_keeps_z_image(env, monkeypatch, capsys):
    assert ld.ENGINE_KEPT == LOCATION_KEPT and ld.TEXT_SKILL == "location_qwen_text"
    assert not hasattr(ld, "PHOTO_ONLY")
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes)
    assert ld.create(_create_args(description=lt.HARBOUR_DESC)) == 0
    path = os.path.join(env["locations"], "harbour-street", "location.json")
    with open(path, "rb") as f:
        before = f.read()
    for extra in ({"qwen_model": "qwen21-q4"}, {"lora": ["uncensored=1"]}):
        assert ld.create(_create_args(regenerate=True, **extra)) == 2, extra
        assert _err_line(capsys) == "Error: " + LOCATION_KEPT % "harbour-street"
        with open(path, "rb") as f:
            assert f.read() == before
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(regenerate=True)) == 0
    assert [step for _spec, step in fakes.child_specs] == ["generate"] and run.calls == []


# --- QCLT14: a failed or unavailable Qwen child, and the editor preflight ----------------------------------------

def test_qclt14_qwen_failures(env, monkeypatch, capsys):
    fakes = _Fakes(monkeypatch)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, failure_at=1, fakes=fakes)
    assert ld.create(_qwen_create()) == 1
    (call,) = run.calls
    assert _err_line(capsys) == "Error: %s; log: %s" % (QWEN_FAILURE, call["log_path"])
    assert fakes.server_calls == ["stop", "qwen:24", "restore-wait"]
    assert _record(env)["status"] == "dataset" and fakes.vlm_calls == []
    monkeypatch.setattr(character_dataset, "edit_selection_problem", lambda model_id, loras: "X is unavailable: Y")
    assert ld.create(_create_args(name="old-mill", description=lt.MILL_DESC, qwen_model="qwen21-q4")) == 2
    assert _err_line(capsys) == "Error: X is unavailable: Y"
    assert not os.path.exists(os.path.join(env["locations"], "old-mill"))
    fakes = _Fakes(monkeypatch)
    _FakeRunJobs(monkeypatch, events=fakes.server_calls, fakes=fakes, raise_at={1: qwen_edit.Unavailable("gone")})
    assert ld.create(_create_args(name="dock-one", description=lt.TEMPLE_DESC, qwen_model="qwen21-q4")) == 1
    assert _err_line(capsys) == "Error: gone"
    assert fakes.server_calls == ["stop", "qwen:24", "restore-wait"]


# --- Review Focus 3: a Qwen top-up round whose child fails ----------------------------------------------------------

def test_qcl_review_focus_3_a_qwen_top_up_round_that_fails(env, monkeypatch, capsys):
    first = dict((n, dict(PASS, match_score=5)) for n in range(4, 17))
    fakes = _Fakes(monkeypatch, rounds=[first, first, {}])
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls, failure_at=2, fakes=fakes)
    assert ld.create(_qwen_create()) == 1
    assert _err_line(capsys) == "Error: %s; log: %s" % (QWEN_FAILURE, run.calls[1]["log_path"])
    assert fakes.server_calls == ["stop", "qwen:24", "restore-wait", "stop", "qwen:13", "restore-wait"]
    data = _record(env)
    assert (data["status"], data["dataset"]["kept"]) == ("dataset", 11)
    assert data["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [r["round"] for r in _manifest(env)["rounds"]] == [1]


# --- CLV-T6, CLV-T8 (custom LoRA validator spec V1, V6): custom edit LoRAs in a location record ------------

def test_clv_t6_a_photo_location_with_custom_edit_loras(env, monkeypatch, tmp_path, capsys):
    clv_write_registry()
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 2), description=lt.MILL_DESC,
                                  qwen_model="qwen2511-q4", lora=["user-hf=0.8", "user-local=0.5"])) == 0
    ((spec, step),) = fakes.child_specs
    assert (step, spec["edit"]) == ("edit", {"qwen_model": "qwen2511-q4", "loras": CLV_CUSTOM})
    data = _record(env, "old-mill")
    assert data["edit"] == qwen_edit.settings("qwen2511-q4", CLV_CUSTOM)
    assert data["edit"]["loras"] == CLV_ITEMS[:2]
    assert _manifest(env, "old-mill")["edit"] == data["edit"]


def test_clv_t8_a_refused_location_record_leaves_nothing_behind(env, monkeypatch, tmp_path, capsys):
    real = qwen_edit.settings

    def bad_settings(model_id, loras):
        out = real(model_id, loras)
        out["loras"] = [dict(item, bogus=1) for item in out["loras"]]
        return out

    bad = bad_settings("qwen21-q4", UNC)["loras"]
    photos = _photos(tmp_path, 2)
    _Fakes(monkeypatch)
    monkeypatch.setattr(qwen_edit, "settings", bad_settings)
    assert ld.create(_create_args(name="old-mill", photos=photos, description=lt.MILL_DESC)) == 2
    assert capsys.readouterr().err.splitlines()[-1] == "Error: edit: " + LORAS_TEXT % (bad,)
    assert not os.path.exists(os.path.join(env["locations"], "old-mill"))
    assert not os.path.exists(os.path.join(env["locations"], ".triggers"))
    monkeypatch.setattr(qwen_edit, "settings", real)
    _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=photos, description=lt.MILL_DESC)) == 0
    trigger = _record(env, "old-mill")["trigger"]
    with open(os.path.join(env["locations"], ".triggers")) as f:
        assert f.read() == "%s old-mill\n" % trigger
