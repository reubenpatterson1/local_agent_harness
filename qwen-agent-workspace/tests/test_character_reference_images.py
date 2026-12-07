"""Tests for reference images in character.json and bin/character (spec docs/superpowers/specs/
2026-12-06-reference-images-seeds-characters-design.md, RI-T7 and RI-T14-RI-T21).

Run from the workspace root: python3 -m pytest tests/test_character_reference_images.py
"""

import hashlib
import json
import os
import re
import subprocess
import sys

import pytest
from PIL import Image

WS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, WS)

from test_character_tool import (_Fakes, _qwen_fakes, _ronin_create, _seed_image, _floors, lib_dir,  # noqa: E402,F401
                                 make_character, RONIN_DESCRIPTOR, KYRA_DESCRIBE, tool, character_dataset,
                                 character_lib, TOOL_PATH)
import qwen_edit  # noqa: E402


def _item(k, caption, digit):
    return {"file": "references/ref_%02d.png" % k, "caption": caption, "sha256": digit * 64}


def _with_refs(lib_dir, refs):
    data = make_character(lib_dir, status="dataset")
    data["edit"] = qwen_edit.settings("qwen21-q4", [])
    if refs is not None:
        data["references"] = refs
    return data


def _problem(lib_dir, refs, drop_edit=False):
    data = _with_refs(lib_dir, refs)
    if drop_edit:
        del data["edit"]
    with pytest.raises(character_lib.CharacterError) as e:
        character_lib.validate_character(data)
    return str(e.value)


def test_rit7_the_references_schema(lib_dir):
    data = _with_refs(lib_dir, [_item(1, "the red scarf", "a"), _item(2, None, "b")])
    character_lib.write_character(data)
    assert character_lib.load_character("kyra")["references"] == data["references"]

    good = [_item(1, "the red scarf", "a")]
    for v in ("x", [], [_item(k, None, "%x" % k) for k in range(1, 11)]):
        assert _problem(lib_dir, v) == "references: must be a list of 1 to 9 objects, got %r" % (v,)
    bad = dict(good[0], extra=1)
    assert _problem(lib_dir, [bad]) == ("references: item 1 must be an object with exactly the keys caption, file, "
                                        "sha256, got %r" % (bad,))
    bad = dict(good[0], file="references/ref_02.png")
    assert _problem(lib_dir, [bad]) == "references: item 1: file must be references/ref_01.png, got 'references/ref_02.png'"
    for cap in ("a" * 61, "a:b"):
        assert _problem(lib_dir, [dict(good[0], caption=cap)]) == (
            "references: item 1: caption must be null or 1 to 60 characters with no ':' and no control characters, "
            "got %r" % (cap,))
    assert _problem(lib_dir, [dict(good[0], sha256="xyz")]) == (
        "references: item 1: sha256 must be 64 lowercase hex characters, got 'xyz'")
    assert _problem(lib_dir, [_item(1, None, "a"), _item(2, None, "a")]) == (
        "references: item 2 repeats the image of item 1")
    assert _problem(lib_dir, good, drop_edit=True) == (
        "references: need the edit key (reference images are only for Qwen edits)")

    assert character_lib._OPTIONAL_KEYS == frozenset(["edit"])
    data = _with_refs(lib_dir, None)
    data["bogus"] = 1
    with pytest.raises(character_lib.CharacterError) as e:
        character_lib.validate_character(data)
    assert str(e.value) == "top level: unexpected keys bogus"


# --- RI-T14-RI-T21 and RF2b (bin/character --extra-ref) ----------------------------------------------------------

def _png(tmp_path, name, color):
    path = str(tmp_path / name)
    Image.new("RGB", (64, 64), color).save(path)
    return path


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _seed_create(tmp_path, *extra):
    return ["create", "kyra", "--phrase", "the woman in grey", "--seed-image", _seed_image(tmp_path),
            "--no-review"] + list(extra)


def _kyra_fakes(monkeypatch):
    return _Fakes(monkeypatch, face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)


def _refused(argv, text, lib_dir, name, capsys):
    before = dict(character_lib.registered_triggers())
    assert tool.main(argv) == 2
    assert capsys.readouterr().err == "Error: %s\n" % text
    assert not os.path.exists(os.path.join(lib_dir, name))
    assert character_lib.registered_triggers() == before


def test_rit14_create_refusals(tmp_path, lib_dir, monkeypatch, capsys):
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)
    _kyra_fakes(monkeypatch)
    f = _png(tmp_path, "f.png", (200, 10, 10))

    _with_refs_dir = make_character(lib_dir, status="dataset")
    json_path = os.path.join(lib_dir, "kyra", "character.json")
    with open(json_path, "rb") as fh:
        saved = fh.read()
    before = dict(character_lib.registered_triggers())
    assert tool.main(["create", "kyra", "--regenerate", "--extra-ref", f]) == 2
    assert capsys.readouterr().err == "Error: %s\n" % character_dataset.REFS_REGENERATE_ERROR
    with open(json_path, "rb") as fh:
        assert fh.read() == saved
    assert character_lib.registered_triggers() == before
    assert _with_refs_dir["name"] == "kyra"
    import shutil
    shutil.rmtree(os.path.join(lib_dir, "kyra"))

    _refused(_ronin_create("--extra-ref", f), character_dataset.REFS_ZIMAGE_ERROR, lib_dir, "ronin", capsys)
    _refused(_seed_create(tmp_path, "--qwen-model", "qwen2511-q4", "--extra-ref", f),
             qwen_edit.extra_refs_cap_problem("qwen2511-q4", 1), lib_dir, "kyra", capsys)
    ten = []
    for k in range(10):
        ten += ["--extra-ref", _png(tmp_path, "t%d.png" % k, (k * 20, 5, 5))]
    _refused(_seed_create(tmp_path, *ten), "--extra-ref is given 10 times; at most 9 reference images are allowed",
             lib_dir, "kyra", capsys)
    missing = str(tmp_path / "nope.png")
    nofile = "--extra-ref %s: no such image file (the form is PATH or PATH:CAPTION, and a caption cannot contain ':')"
    _refused(_seed_create(tmp_path, "--extra-ref", missing), nofile % missing, lib_dir, "kyra", capsys)
    twin = str(tmp_path / "twin.png")
    with open(f, "rb") as src, open(twin, "wb") as dst:
        dst.write(src.read())
    _refused(_seed_create(tmp_path, "--extra-ref", f, "--extra-ref", twin),
             "--extra-ref %s and %s are the same image bytes; give each reference image once" % (f, twin),
             lib_dir, "kyra", capsys)
    bad = str(tmp_path / "x.png")
    with open(bad, "wb") as fh:
        fh.write(b"not an image")
    assert tool.main(_seed_create(tmp_path, "--extra-ref", bad)) == 2
    err = capsys.readouterr().err
    assert err.startswith("Error: --extra-ref %s: cannot read it as an image (" % bad)
    assert not os.path.exists(os.path.join(lib_dir, "kyra"))
    nine = []
    for k in range(9):
        nine += ["--extra-ref", _png(tmp_path, "n%d.png" % k, (k * 20, 50, 5))]
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 16.0)
    _refused(_seed_create(tmp_path, *nine),
             "--extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with at least "
             "36 GiB of memory (this host has 16.0 GiB)", lib_dir, "kyra", capsys)


def _two_ref_create(tmp_path, monkeypatch, *extra):
    scarf = _png(tmp_path, "scarf.png", (200, 10, 10))
    face = _png(tmp_path, "face.png", (10, 200, 10))
    argv = _seed_create(tmp_path, "--qwen-model", "qwen21-q4", "--extra-ref", scarf + ":the red scarf",
                        "--extra-ref", face) + list(extra)
    return argv, scarf, face


def test_rit15_a_seed_character_with_references(tmp_path, lib_dir, monkeypatch, capsys):
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)
    fakes = _kyra_fakes(monkeypatch)
    floors = _floors(monkeypatch)
    pairs = []
    real = character_dataset.score_still
    monkeypatch.setattr(character_dataset, "score_still",
                        lambda ref, cand, *a, **k: pairs.append((ref, cand)) or real(ref, cand, *a, **k))
    argv, scarf, face = _two_ref_create(tmp_path, monkeypatch)
    assert tool.main(argv) == 0
    out = capsys.readouterr().out
    char_dir = os.path.join(lib_dir, "kyra")
    refs = [os.path.join(char_dir, "references", "ref_%02d.png" % k) for k in (1, 2)]
    for path in refs:
        with Image.open(path) as img:
            assert img.format == "PNG"
    data = character_lib.load_character("kyra")
    want = [{"file": "references/ref_01.png", "caption": "the red scarf", "sha256": _sha(scarf)},
            {"file": "references/ref_02.png", "caption": None, "sha256": _sha(face)}]
    assert data["references"] == want
    suffix = (" Picture 2, the second input image, shows the red scarf; Picture 3, the third input image, is one "
              "more reference picture" + character_dataset.CHARACTER_REFS_USE_MANY)
    plan = character_dataset.edit_plan()
    for spec, step in fakes.child_specs:
        assert [j["prompt"] for j in spec["jobs"]] == [e["prompt"] + suffix for e in plan]
        for job in spec["jobs"]:
            assert job["images"] == [os.path.join(char_dir, "seed.png")] + refs
    assert len(fakes.child_specs) == 1 and len(fakes.child_specs[0][0]["jobs"]) == len(plan)
    with open(os.path.join(char_dir, "dataset", "manifest.json")) as f:
        assert json.load(f)["references"] == data["references"]
    assert floors == [22.0]
    assert pairs and all(ref.endswith("char_00.png") for ref, cand in pairs)
    assert 'reference images: references/ref_01.png ("the red scarf"); references/ref_02.png (no caption)' in (
        out.splitlines())


def test_rit16_a_descriptor_character_edits_char_01_from_the_references(tmp_path, lib_dir, monkeypatch, capsys):
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    face = _png(tmp_path, "face.png", (10, 200, 10))
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4", "--extra-ref", face + ":his face")) == 0
    out = capsys.readouterr().out
    char_dir = os.path.join(lib_dir, "ronin")
    ref_01 = os.path.join(char_dir, "references", "ref_01.png")
    first, second = run.calls[0], run.calls[1]
    assert len(first["jobs"]) == 1
    job = first["jobs"][0]
    assert job["source"] == ref_01 and job["sources"] == [ref_01]
    assert first["skill"] == character_dataset.TEXT_SKILL
    char_01_prompt = (character_dataset.reference_prompt(RONIN_DESCRIPTOR)
                      + " Picture 1, the first input image, shows his face" + character_dataset.CHARACTER_REFS_USE_ONE)
    assert job["prompt"] == char_01_prompt
    assert ("=== reference: char_01 attempt 1 of 3 (Qwen edit of the reference images, seed 0) ===" in
            out.splitlines())
    char_01 = os.path.join(char_dir, "dataset", "stills", "char_01.png")
    assert len(second["jobs"]) == 23
    for job in second["jobs"]:
        assert job["sources"] == [char_01, ref_01]
        assert job["prompt"].endswith(" Picture 2, the second input image, shows his face"
                                      + character_dataset.CHARACTER_REFS_USE_ONE)
    with open(os.path.join(char_dir, "dataset", "manifest.json")) as f:
        assert json.load(f)["items"][0]["gen_prompt"] == char_01_prompt


def test_rit17_regenerate_reuses_the_references(tmp_path, lib_dir, monkeypatch, capsys):
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)
    _kyra_fakes(monkeypatch)
    argv, scarf, face = _two_ref_create(tmp_path, monkeypatch)
    assert tool.main(argv) == 0
    capsys.readouterr()
    char_dir = os.path.join(lib_dir, "kyra")
    refs = [os.path.join(char_dir, "references", "ref_%02d.png" % k) for k in (1, 2)]
    fakes = _Fakes(monkeypatch, scores=[9] * 25)
    assert tool.main(["create", "kyra", "--regenerate", "--no-review", "--qwen-model", "qwen21-q8"]) == 0
    out = capsys.readouterr().out
    assert sorted(os.listdir(os.path.join(char_dir, "references"))) == ["ref_01.png", "ref_02.png"]
    for spec, step in fakes.child_specs:
        for job in spec["jobs"]:
            assert job["images"] == [os.path.join(char_dir, "seed.png")] + refs
    assert 'reference images: references/ref_01.png ("the red scarf"); references/ref_02.png (no caption)' in (
        out.splitlines())

    data = character_lib.load_character("kyra")
    ref_03 = os.path.join(char_dir, "references", "ref_03.png")
    Image.new("RGB", (64, 64), (10, 10, 200)).save(ref_03)
    data["references"] = data["references"] + [_item(3, None, "c")]
    data["references"][0]["sha256"] = "a" * 64
    data["references"][1]["sha256"] = "b" * 64
    character_lib.write_character(data)
    assert tool.main(["create", "kyra", "--regenerate", "--no-review", "--qwen-model", "qwen2511-bf16"]) == 2
    assert capsys.readouterr().err == (
        "Error: character kyra has 3 reference images, so each edit takes 4 pictures, but Qwen-Image-Edit-2511 bf16 "
        "(Lightning, diffusers) takes at most 3; choose a qwen21 model (up to 9 reference images) or qwen2511-bf16 "
        "(up to 2)\n")
    os.remove(refs[0])
    assert tool.main(["create", "kyra", "--regenerate", "--no-review", "--qwen-model", "qwen21-q8"]) == 2
    assert capsys.readouterr().err == (
        "Error: reference image %s of kyra is missing; Regenerate reuses the reference images a character was "
        "created with, so restore the file or create a new character\n" % refs[0])


def test_rit18_the_legacy_child_timeout(tmp_path, monkeypatch):
    seen = []

    def fake(cmd, log_path, cwd, env, timeout_s):
        spec_path = cmd[-1]
        with open(spec_path) as f:
            spec = json.load(f)
        with open(spec["report_path"], "w") as f:
            json.dump({"jobs": []}, f)
        seen.append(timeout_s)
        return 0

    monkeypatch.setattr(character_dataset, "run_logged", fake)
    char_dir = str(tmp_path / "c")
    os.makedirs(char_dir)
    a, b, c = (str(tmp_path / n) for n in "abc")
    job = {"prompt": "x", "output_path": str(tmp_path / "o"), "seed": 0, "width": 1024, "height": 640}
    character_dataset.run_edit_child({"image": a, "jobs": [job]}, char_dir, "edit")
    jobs = [dict(job, images=[a, b, c]) for _ in range(18)]
    character_dataset.run_edit_child({"image": a, "jobs": jobs}, char_dir, "edit")
    assert seen == [7200, 97200]
    assert seen[1] == max(7200, qwen_edit.jobs_timeout([{"sources": [a, b, c]}] * 18))


def test_rit19_registry_edits_pass_the_sources(tmp_path, monkeypatch):
    calls = []

    def fake(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, **kw):
        calls.append(json.loads(json.dumps(jobs)))
        return [{"n": j["n"], "output_path": j["output_path"], "status": "ok", "seconds": 1.0} for j in jobs], None

    monkeypatch.setattr(qwen_edit, "run_jobs", fake)
    char_dir = str(tmp_path / "c")
    os.makedirs(char_dir)
    a, b = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    job = {"prompt": "x", "output_path": str(tmp_path / "o.png"), "seed": 0, "width": 1024, "height": 640}
    edit = {"qwen_model": "qwen21-q4", "loras": []}
    character_dataset._run_registry_edit({"image": a, "jobs": [dict(job, images=[a, b])]}, edit, char_dir, "edit")
    assert calls[0][0]["sources"] == [a, b]
    character_dataset._run_registry_edit({"image": a, "jobs": [dict(job)]}, edit, char_dir, "edit")
    assert "sources" not in calls[1][0]


def test_rit20_the_help_and_the_docstring():
    proc = subprocess.run([sys.executable, TOOL_PATH, "create", "--help"], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    text = re.sub(r"(?<=\w)- (?=\w)", "-", " ".join(proc.stdout.split()))
    assert "--extra-ref PATH[:CAPTION]" in text
    assert "without --seed-image, char_01 is a Qwen edit of these pictures instead of text alone" in text
    assert tool.__doc__.count("[--extra-ref PATH[:CAPTION] ...]") == 2
    doc = " ".join(tool.__doc__.split())
    assert ("each --extra-ref PATH[:CAPTION] is copied to references/ref_KK.png and recorded in character.json, and "
            "every Qwen edit of the dataset gets it after its own picture, named in the prompt by its caption; "
            "--regenerate reuses them.") in doc
    assert ("descriptor characters: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the reference "
            "still and edits it instead of Z-Image") in text
    assert "[--trigger WORD] [--seed N] [--qwen-model ID] [--lora ID=SCALE ...]" in tool.__doc__
    assert "(CHARACTER_TWO_SOURCE with --qwen-model is refused)" in doc
    assert "--regenerate keeps the engine a character was created with." in doc


def test_rit21_without_references_nothing_changes(tmp_path, lib_dir, monkeypatch, capsys):
    fakes = _kyra_fakes(monkeypatch)
    assert tool.main(_seed_create(tmp_path)) == 0
    kyra = os.path.join(lib_dir, "kyra")
    assert "references" not in character_lib.load_character("kyra")
    assert not os.path.exists(os.path.join(kyra, "references"))
    for spec, step in fakes.child_specs:
        for job in spec["jobs"]:
            assert "images" not in job and "sources" not in job
    with open(os.path.join(kyra, "dataset", "manifest.json")) as f:
        assert "references" not in json.load(f)

    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    capsys.readouterr()
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 0
    assert "(Qwen text-to-image, seed 0)" in capsys.readouterr().out
    assert not os.path.exists(os.path.join(lib_dir, "ronin", "references"))
    for call in run.calls:
        for job in call["jobs"]:
            assert not job.get("sources") or job["sources"] == []
            assert "images" not in job
    assert "references" not in character_lib.load_character("ronin")


def test_rit_rf2b_exif_rotation(tmp_path, lib_dir, monkeypatch):
    monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)
    _kyra_fakes(monkeypatch)
    jpg = str(tmp_path / "phone.jpg")
    img = Image.new("RGB", (40, 20), (200, 100, 50))
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(jpg, format="JPEG", exif=exif)
    assert tool.main(_seed_create(tmp_path, "--extra-ref", jpg)) == 0
    with Image.open(os.path.join(lib_dir, "kyra", "references", "ref_01.png")) as out:
        assert out.format == "PNG" and out.size == (20, 40)
    with open(jpg, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    assert character_lib.load_character("kyra")["references"][0]["sha256"] == digest
