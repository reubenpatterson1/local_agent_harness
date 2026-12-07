"""Tests for bin/seed-edit --extra-ref (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md,
Section 5.2: RI-T8 to RI-T13, with review pins RF1 and RF2a).

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_seed_edit_reference_images.py
The Qwen backend is a recorder (qwen_edit.run_jobs); no model loads and no process starts.
"""

import hashlib
import json
import os
import sys
import types

from PIL import Image

import test_seed_edit_tool as st
from test_seed_edit_tool import env  # noqa: F401  (the fixture)


def _qwen(env, monkeypatch):
    qe = env["qe"]
    monkeypatch.setattr(qe, "install_problem", lambda model_id, loras: (None, {}))
    monkeypatch.setattr(qe, "total_gib", lambda: 128.0)
    monkeypatch.setattr(qe, "avail_gib", lambda: 128.0)
    recorded = []

    def run_jobs(model_id, loras, jobs, w, h, skill, work, on_result=None, noun="image", **kwargs):
        recorded.append(json.loads(json.dumps(jobs)))
        results = []
        for job in jobs:
            Image.new("RGB", (64, 64), (1, 2, 3)).save(job["output_path"])
            result = {"n": job["n"], "output_path": job["output_path"], "status": "ok", "seconds": 1.0}
            on_result(result)
            results.append(result)
        return results, None

    monkeypatch.setattr(qe, "run_jobs", run_jobs)
    return recorded


def _argv(run_dir, src, *extra):
    return ["--source", src, "--prompt", st.PROMPT, "--model", "qwen", "--qwen-model", "qwen21-q4",
            "--run-dir", run_dir] + list(extra)


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def test_rit8_argument_refusals(env, monkeypatch, capsys, tmp_path):
    tool, qe = env["tool"], env["qe"]
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    run_dir = str(tmp_path / "run")
    base = ["--source", src, "--prompt", st.PROMPT, "--run-dir", run_dir]
    cases = [
        (base + ["--model", "zimage", "--extra-ref", "f"], "--extra-ref is only for --model qwen"),
        (base + ["--model", "qwen", "--qwen-model", "qwen21-q4"] + ["--extra-ref", "f"] * 10,
         "--extra-ref is given 10 times; at most 9 reference images are allowed"),
        (base + ["--model", "qwen", "--extra-ref", "f"], qe.extra_refs_cap_problem("qwen2511-q4", 1)),
        (base + ["--model", "qwen", "--qwen-model", "qwen2511-bf16"] + ["--extra-ref", "f"] * 3,
         qe.extra_refs_cap_problem("qwen2511-bf16", 3)),
        (["--probe", "--extra-ref", "f"], "--probe takes no other options"),
    ]
    for argv, text in cases:
        assert tool.main(argv) == 2
        assert capsys.readouterr().err == "Error: %s\n" % text
        assert not os.path.exists(run_dir)


def test_rit9_a_qwen_run_with_two_references(env, monkeypatch, capsys, tmp_path):
    tool = env["tool"]
    recorded = _qwen(env, monkeypatch)
    src = st.png(str(tmp_path / "src.png"), (128, 96))
    sword = st.png(str(tmp_path / "sword.png"), (40, 40), (200, 0, 0))
    coat = str(tmp_path / "coat.jpg")
    Image.new("RGB", (30, 50), (0, 0, 200)).save(coat, "JPEG")
    run_dir = str(tmp_path / "run")
    assert tool.main(_argv(run_dir, src, "--candidates", "2", "--extra-ref", sword + ":the sword",
                           "--extra-ref", coat)) == 0
    out = capsys.readouterr().out
    assert _read(os.path.join(run_dir, "ref_01.png")) == _read(sword)
    assert _read(os.path.join(run_dir, "ref_02.jpg")) == _read(coat)
    work = os.path.join(run_dir, "work")
    assert os.path.exists(os.path.join(work, "ref_01.png")) and os.path.exists(os.path.join(work, "ref_02.png"))
    rec = st.read_json(os.path.join(run_dir, "run.json"))
    assert rec["extra_refs"] == [{"file": "ref_01.png", "caption": "the sword", "sha256": _sha(sword)},
                                 {"file": "ref_02.jpg", "caption": None, "sha256": _sha(coat)}]
    assert rec["prompt"] == st.PROMPT
    expect = ("Picture 2, the second input image, shows the sword; Picture 3, the third input image, is one more "
              "reference picture" + tool.SEED_REFS_USE_MANY + st.PROMPT)
    assert len(recorded) == 1 and len(recorded[0]) == 2
    for job in recorded[0]:
        assert job["source"] == os.path.join(work, "source.png")
        assert job["sources"] == [os.path.join(work, "source.png"), os.path.join(work, "ref_01.png"),
                                  os.path.join(work, "ref_02.png")]
        assert job["prompt"] == expect
    assert 'seed-edit: reference images: ref_01.png ("the sword"); ref_02.jpg (no caption)' in out.splitlines()


def test_rit10_reference_refusals_fail_the_run(env, monkeypatch, capsys, tmp_path):
    tool, qe = env["tool"], env["qe"]
    recorded = _qwen(env, monkeypatch)
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    good = st.png(str(tmp_path / "good.png"), (40, 40), (9, 9, 9))
    same = str(tmp_path / "same.png")
    with open(good, "rb") as f, open(same, "wb") as g:
        g.write(f.read())
    gif = str(tmp_path / "x.gif")
    Image.new("RGB", (20, 20), (5, 5, 5)).save(gif, "GIF")
    trunc = str(tmp_path / "trunc.png")
    with open(good, "rb") as f, open(trunc, "wb") as g:
        g.write(f.read()[:20])
    missing = str(tmp_path / "nope.png")
    long_value = good + ":" + "x" * 61
    cases = [
        ([missing], None),
        ([gif], "--extra-ref %s: must be a PNG, JPEG or WebP image (got GIF)" % gif),
        ([trunc], "--extra-ref %s: cannot read it as an image (" % trunc),
        ([good, same], "--extra-ref %s and %s are the same image bytes; give each reference image once"
         % (good, same)),
        ([long_value], None),
    ]
    for n, (values, text) in enumerate(cases):
        if text is None:
            try:
                qe.split_extra_ref(values[0])
            except qe.SelectionError as e:
                text = str(e)
        run_dir = str(tmp_path / ("run%d" % n))
        argv = _argv(run_dir, src)
        for v in values:
            argv += ["--extra-ref", v]
        assert tool.main(argv) == 2
        err = capsys.readouterr().err
        rec = st.read_json(os.path.join(run_dir, "run.json"))
        assert rec["state"] == "failed"
        if text.endswith("("):
            assert err.startswith("Error: " + text)
            assert rec["error"].startswith(text)
        else:
            assert err == "Error: %s\n" % text
            assert rec["error"] == text
        assert all(c["status"] == "failed" for c in rec["candidates"])
    assert recorded == []


def test_rit11_the_memory_preflight(env, monkeypatch, capsys, tmp_path):
    tool, qe = env["tool"], env["qe"]
    _qwen(env, monkeypatch)
    waits = []
    monkeypatch.setattr(qe, "wait_for_memory", lambda floor, label: waits.append((floor, label)))
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    assert tool.main(_argv(str(tmp_path / "r0"), src)) == 0
    assert waits == [(20.0, "Qwen-Image-2.1 q4")]
    refs = []
    for k in range(9):
        refs += ["--extra-ref", st.png(str(tmp_path / ("ref%d.png" % k)), (32, 32), (k * 20, 10, 10))]
    del waits[:]
    assert tool.main(_argv(str(tmp_path / "r1"), src, *refs)) == 0
    assert waits == [(36.0, "Qwen-Image-2.1 q4")]
    monkeypatch.setattr(qe, "total_gib", lambda: 30.0)
    del waits[:]
    capsys.readouterr()
    assert tool.main(_argv(str(tmp_path / "r2"), src, *refs)) == 2
    assert capsys.readouterr().err == (
        "Error: --extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with at "
        "least 36 GiB of memory (this host has 30.0 GiB)\n")
    assert waits == []


def test_rit12_without_references_nothing_changes(env, monkeypatch, tmp_path):
    tool = env["tool"]
    recorded = _qwen(env, monkeypatch)
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    run_dir = str(tmp_path / "run")
    assert tool.main(_argv(run_dir, src)) == 0
    rec = st.read_json(os.path.join(run_dir, "run.json"))
    assert "extra_refs" not in rec
    assert not [n for n in os.listdir(run_dir) if n.startswith("ref_")]
    for job in recorded[0]:
        assert "sources" not in job
        assert job["prompt"] == st.PROMPT


def test_rit13_the_critic_gets_the_references(env, monkeypatch, tmp_path):
    tool = env["tool"]
    _qwen(env, monkeypatch)
    seen = []
    fake = types.ModuleType("image_critic")
    fake.DEFAULT_ROUNDS = 2
    fake.PASS_SCORE = 7

    def edit_with_critic(qe, model_id, loras, jobs, w, h, skill, work, rounds, total, on_result, on_verdict, noun,
                         tag, say):
        seen.append(json.loads(json.dumps(jobs)))
        results = []
        for job in jobs:
            Image.new("RGB", (64, 64), (1, 2, 3)).save(job["output_path"])
            result = {"n": job["n"], "output_path": job["output_path"], "status": "ok", "seconds": 1.0}
            on_result(result)
            results.append(result)
        return results, None

    fake.edit_with_critic = edit_with_critic
    monkeypatch.setitem(sys.modules, "image_critic", fake)
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    ref = st.png(str(tmp_path / "sword.png"), (40, 40), (200, 0, 0))
    run_dir = str(tmp_path / "run")
    assert tool.main(_argv(run_dir, src, "--critic", "--extra-ref", ref + ":the sword")) == 0
    work = os.path.join(run_dir, "work")
    assert len(seen) == 1 and seen[0]
    for job in seen[0]:
        assert job["sources"] == [os.path.join(work, "source.png"), os.path.join(work, "ref_01.png")]
        assert job["prompt"] == ("Picture 2, the second input image, shows the sword" + tool.SEED_REFS_USE_ONE
                                 + st.PROMPT)


def test_rit_rf1_refs_already_in_the_run_dir(env, monkeypatch, tmp_path):
    tool = env["tool"]
    recorded = _qwen(env, monkeypatch)
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    run_dir = str(tmp_path / "run")
    ref = st.png(os.path.join(run_dir, "ref_01.png"), (40, 40), (200, 0, 0))
    before = _read(ref)
    assert tool.main(_argv(run_dir, src, "--extra-ref", ref + ":the sword")) == 0
    assert _read(ref) == before
    rec = st.read_json(os.path.join(run_dir, "run.json"))
    assert rec["extra_refs"] == [{"file": "ref_01.png", "caption": "the sword",
                                  "sha256": hashlib.sha256(before).hexdigest()}]
    for job in recorded[0]:
        assert job["sources"][1] == os.path.join(run_dir, "work", "ref_01.png")


def test_rit_rf2a_exif_rotation(env, monkeypatch, tmp_path):
    tool = env["tool"]
    _qwen(env, monkeypatch)
    src = st.png(str(tmp_path / "src.png"), (128, 128))
    ref = str(tmp_path / "tilt.jpg")
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (40, 20), (10, 200, 10)).save(ref, "JPEG", exif=exif)
    run_dir = str(tmp_path / "run")
    assert tool.main(_argv(run_dir, src, "--extra-ref", ref)) == 0
    assert _read(os.path.join(run_dir, "ref_01.jpg")) == _read(ref)
    with Image.open(os.path.join(run_dir, "work", "ref_01.png")) as img:
        assert img.size == (20, 40)
    rec = st.read_json(os.path.join(run_dir, "run.json"))
    assert rec["extra_refs"][0]["sha256"] == _sha(ref)
