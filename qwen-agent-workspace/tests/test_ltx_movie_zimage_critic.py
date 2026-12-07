"""Tests for the image critic on Z-Image shots stills (docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-
contact-design.md, 2.4-2.8: ZCT10-ZCT24): bin/ltx-movie's --critic with --shots judges every Z-Image still the stills
groups rendered, redoes the failures in their stills group with new seeds (bin/ltx-story-images --panel-seed) and
records every verdict in zimage_stills.json.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_zimage_critic.py

The stills children are a fake _stream_and_tee that writes 8x8 PNGs; the VLM is test_image_critic.FakeCD. No test loads
a model, renders or contacts a server. Stdlib, PIL and pytest.
"""

import json
import os
import shlex
import sys
import types

from PIL import Image

import image_critic
import test_image_critic as ict
import test_ltx_movie_cast_refs as crf
import test_ltx_movie_shots_seed as sse
import test_ltx_movie_shots_zimage as sz
from test_ltx_movie_shots_seed import clean_env  # noqa: F401

movie = sse.movie
CRITIC_NEEDS_SHOTS = "Error: --critic needs --shots: the image critic judges the shots stills\n"
HELP_CRITIC = (
    "with --shots: the local VLM (bin/story-server mlx-vision) judges every panel's still for broken bodies and "
    "redoes the failures with new seeds, between the stills batches: the Qwen edits of the seed (--seed-image with a "
    "Qwen --seed-edit-model ID), the Qwen-Image-2.1 stills (--qwen-stills-model ID) or the Z-Image stills (otherwise; "
    "panel 1 of --seed-edit-model as-is is the seed and is not judged, nor are the --cast-refs-model panels); the "
    "best attempt is kept and flagged when none passes. See docs/superpowers/specs/2026-11-27-image-critic-design.md "
    "and 2026-12-06-zimage-critic-and-allow-contact-design.md.")
DOC_ZIMAGE = " ".join(
    "Z-Image critic (docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md): --critic with "
    "--shots and Z-Image stills judges every still the stills groups rendered, with the local VLM, after the groups, "
    "and renders the failures again in their stills group with new seeds (bin/ltx-story-images --panel-seed); the "
    "best attempt is the still, and zimage_stills.json records each panel's verdict. Panel 1 of --seed-edit-model "
    "as-is (the seed) and the --cast-refs-model panels are not judged.".split())
TWO_GROUPS = [(("ronin",), [1, 3]), (("ronin", "kyra"), [2])]


def _zargs(tmp, **overrides):
    """sse._phase_args for an unseeded Z-Image shots run with the critic: no seed image, no Qwen edit, critic on,
    default rounds, avail_timeout 1800, no cast refs, no Qwen stills."""
    values = dict(seed_image=None, seed_edit=None, seed_edit_model=None, critic=True, critic_rounds=None,
                  avail_timeout=1800, cast_refs=None, qwen_stills=None)
    values.update(overrides)
    return sse._phase_args(tmp, **values)


def _fake_child(calls, outcomes, log=None):
    """A _stream_and_tee(cmd, log_path) stand-in: records list(cmd); for each --only panel the outcome is
    outcomes.get((n, seed), "ok") with the seed from --panel-seed, else --seed. "ok" writes an 8x8 PNG of colour
    (n * 20, seed % 256, 0) to <out-dir>/panel_NN.png (an existing file is left untouched, like the real child's
    "skipped, exists"), "blocked" writes nothing and "crash" writes no images.json and returns 1."""
    def child(cmd, log_path):
        cmd = list(cmd)
        calls.append(cmd)
        out_dir = cmd[cmd.index("--out-dir") + 1]
        only = [int(n) for n in cmd[cmd.index("--only") + 1].split(",")]
        seed = int(cmd[cmd.index("--seed") + 1])
        seeds = {}
        for i, word in enumerate(cmd):
            if word == "--panel-seed":
                n, value = cmd[i + 1].split("=")
                seeds[int(n)] = int(value)
        if log is not None:
            log.append(("child", out_dir))
        os.makedirs(out_dir, exist_ok=True)
        panels = []
        for n in only:
            used = seeds.get(n, seed)
            outcome = outcomes.get((n, used), "ok")
            if outcome == "crash":
                return 1
            path = os.path.join(out_dir, "panel_%02d.png" % n)
            if outcome == "ok":
                if not os.path.exists(path):
                    Image.new("RGB", (8, 8), (n * 20, used % 256, 0)).save(path)
                panels.append({"index": n, "status": "ok"})
            else:
                panels.append({"index": n, "status": outcome})
        with open(os.path.join(out_dir, "images.json"), "w", encoding="utf-8") as f:
            json.dump({"panels": panels}, f)
        return 0 if all(p["status"] == "ok" for p in panels) else 1
    return child


def _setup(monkeypatch, tmp, outcomes=None, avail=True):
    """story s1 written, FakeCD as the VLM, the fake child and memory wait; returns SimpleNamespace(story_dir,
    images, work, cd, calls, cmd)."""
    story_dir = sse._write_story(tmp)
    images = os.path.join(story_dir, "images")
    cd, calls = ict.FakeCD([]), []
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    monkeypatch.setattr(image_critic, "subprocess", types.SimpleNamespace(
        Popen=lambda argv, **kw: None, DEVNULL=-3))
    monkeypatch.setattr(movie, "_image_critic", lambda: image_critic)
    monkeypatch.setattr(movie, "_stream_and_tee", _fake_child(calls, outcomes or {}, cd.log))
    monkeypatch.setattr(movie, "_wait_for_avail", lambda gib, timeout: avail)
    cmd = [sys.executable, "ltx-story-images", "--story-md", os.path.join(story_dir, "story.md"),
           "--out-dir", images, "--only", "1", "--width", "64", "--height", "64", "--seed", "3"]
    return types.SimpleNamespace(story_dir=story_dir, images=images, work=os.path.join(story_dir, "zimage_stills"),
                                 cd=cd, calls=calls, cmd=cmd)


def _record(env):
    return os.path.join(env.story_dir, "zimage_stills.json")


def _entries(env):
    with open(_record(env), encoding="utf-8") as f:
        return dict((e["n"], e) for e in json.load(f)["panels"])


def _still(env, n):
    return os.path.join(env.images, "panel_%02d.png" % n)


def _attempt(env, n, k):
    return os.path.join(env.work, "critic", "panel_%02d.r%d.png" % (n, k))


def _reply(env, path, *replies):
    env.cd.replies[path] = list(replies)


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _pixel(path):
    with Image.open(path) as img:
        return img.getpixel((0, 0))


def test_zct10_resolve_critic(clean_env, capsys):
    def a(*flags, qwen_stills=None, seed_context=None):
        args = sse._parse(*flags)
        args.seed_edit, args.seed_context, args.qwen_stills = None, seed_context, qwen_stills
        return args

    assert movie._resolve_critic(a("--shots", "--critic")) == 0
    assert movie._resolve_critic(a("--shots", "--seed-image", "/s.jpg", "--critic")) == 0
    assert movie._resolve_critic(a("--shots", "--critic",
                                   qwen_stills={"qwen_model": "qwen21-q4", "loras": []})) == 0
    assert capsys.readouterr().err == ""
    assert movie._resolve_critic(a("--critic")) == 2 and capsys.readouterr().err == CRITIC_NEEDS_SHOTS
    assert movie._resolve_critic(a("--shots", "--critic", seed_context={"mode": "still", "order": "seed-first"})) == 2
    assert capsys.readouterr().err == ("Error: --critic cannot be combined with --seed-context: a redone still would "
                                       "change every later panel's context picture\n")


def test_zct11_help_and_docstring():
    actions = movie.build_parser()._option_string_actions
    assert " ".join(actions["--critic"].help.split()) == HELP_CRITIC
    doc = " ".join(movie.__doc__.split())
    assert DOC_ZIMAGE in doc and doc.index(DOC_ZIMAGE) < doc.index("Seed outpaint (docs/")
    assert doc.endswith(crf.DOC)


def test_zct12_no_critic_is_unchanged(clean_env, monkeypatch, capsys):
    env = _setup(monkeypatch, clean_env["tmp"])
    args = _zargs(clean_env["tmp"], critic=False)

    def boom():
        raise AssertionError("the critic must not load")

    monkeypatch.setattr(movie, "_image_critic", boom)
    assert movie._phase2_shots(args, env.cmd) == 0 and len(env.calls) == 1
    assert not os.path.exists(_record(env)) and not os.path.exists(env.work)
    group_cmd = env.cmd[:7] + ["1,2,3"] + env.cmd[8:] + ["--shots"]
    assert capsys.readouterr().out.splitlines() == [
        "stills group 1/1 (no character LoRAs; panels 1,2,3); log: %s" % os.path.join(env.images, "stills-group-01.log"),
        "Running: %s" % shlex.join(group_cmd)]


def test_zct13_end_to_end_redo_one_panel(clean_env, monkeypatch, capsys):
    env = _setup(monkeypatch, clean_env["tmp"])
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    _reply(env, _attempt(env, 2, 1), ict.verdict(9))
    assert movie._phase2_shots(args, env.cmd) == 0
    redo = env.calls[1]
    seed = image_critic.critic_seed(3, 1, 2)
    redo_dir = os.path.join(env.work, "critic", "redo1-group01")
    assert redo[redo.index("--out-dir") + 1] == redo_dir
    assert redo[redo.index("--only") + 1] == "2" and "--shots" in redo
    assert redo[redo.index("--panel-seed") + 1] == "2=%d" % seed
    assert _pixel(_still(env, 2)) == (40, seed % 256, 0)
    assert _pixel(_attempt(env, 2, 0)) == (40, 3, 0)
    with open(_record(env), encoding="utf-8") as f:
        assert json.load(f)["schema"] == "ltx-movie.zimage-stills.v1"
    entries = _entries(env)
    assert sorted(entries) == [1, 2, 3]
    assert entries[2]["critic"]["status"] == "passed" and entries[2]["critic"]["seed_used"] == seed
    for n, entry in entries.items():
        assert entry["still_sha256"] == sz._sha(_still(env, n))
    out = capsys.readouterr().out
    assert "panel 2 -> %s (critic: a better attempt of the Z-Image still)" % _still(env, 2) in out
    assert "critic: Z-Image redo of panels 2 (stills group 1: no character LoRAs); log: " in out
    assert env.cd.log.index(("story_server", "stop")) < env.cd.log.index(("child", redo_dir))


def test_zct14_outpaint_side_effect_and_dry_run(clean_env, capsys):
    tmp = clean_env["tmp"]
    seed = os.path.join(tmp, "seed-wide.png")
    Image.new("RGB", (1600, 1200), (0, 128, 0)).save(seed)
    argv = ["n", "--story-id", "s1", "--panels", "3", "--dry-run", "--no-review", "--no-auto-lora", "--shots",
            "--seed-image", seed, "--seed-edit-model", "as-is", "--seed-outpaint"]
    assert movie.main(argv + ["--critic"]) == 0
    out = capsys.readouterr().out
    record = movie._zimage_stills_paths(movie._story_paths("s1")["story_dir"])["record"]
    assert "the image critic judges it (at most 2 redo rounds)" in out
    assert movie.ZIMAGE_CRITIC_DRY % (2, record) + movie.ZIMAGE_CRITIC_DRY_SEED in out.splitlines()
    assert movie.main(argv) == 0
    assert "Image critic: after the stills groups" not in capsys.readouterr().out
    sse._write_story(tmp)
    assert movie.main(argv + ["--critic"]) == 0
    lines = capsys.readouterr().out.splitlines()
    at = [i for i, line in enumerate(lines) if line.startswith("Image critic: after the stills groups")]
    assert len(at) == 1
    assert lines[at[0] - 1].startswith("Command: ") and "ltx-story-images" in lines[at[0] - 1]


def test_zct15_as_is_panel_1_is_not_judged(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    env = _setup(monkeypatch, tmp)
    args = _zargs(tmp, seed_image=os.path.join(tmp, "seed.jpg"), seed_edit_model="as-is")
    cmd = env.cmd + ["--seed-image", args.seed_image]
    _reply(env, _still(env, 2), ict.verdict(8))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, cmd) == 0
    lines = capsys.readouterr().out.splitlines()
    assert ("vlm_call", _still(env, 1)) not in env.cd.log and set(_entries(env)) == {2, 3}
    assert any(line.startswith("critic 2/3: ") for line in lines)
    assert any(line.startswith("critic 3/3: ") for line in lines)


def test_zct16_cast_ref_panels_are_excluded(clean_env, monkeypatch, capsys):
    env = _setup(monkeypatch, clean_env["tmp"])
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd, exclude=[2]) == 0
    assert all("2" not in c[c.index("--only") + 1].split(",") for c in env.calls)
    assert set(_entries(env)) == {1, 3}


def test_zct17_redo_child_crash_keeps_round_zero(clean_env, monkeypatch, capsys):
    seed = image_critic.critic_seed(3, 1, 2)
    env = _setup(monkeypatch, clean_env["tmp"], outcomes={(2, seed): "crash"})
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    out = capsys.readouterr().out
    assert ("critic: redo round 1 failed: ltx-story-images exited 1 without writing %s; keeping the best attempts"
            % os.path.join(env.work, "critic", "redo1-group01", "images.json")) in out
    assert _pixel(_still(env, 2)) == (40, 3, 0)
    entry = _entries(env)[2]
    assert entry["critic"]["status"] == "flagged"
    assert entry["critic"]["attempts"][-1]["note"] == "the edit failed"


def test_zct18_memory_timeout(clean_env, monkeypatch, capsys):
    env = _setup(monkeypatch, clean_env["tmp"], avail=False)
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    out = capsys.readouterr().out
    assert ("critic: redo round 1 of 2 not run: less than 20 GiB available for Z-Image after waiting 1800 s") in out
    assert len(env.calls) == 1 and _entries(env)[2]["critic"]["status"] == "flagged"


def test_zct19_failed_group_still_judged(clean_env, monkeypatch, capsys):
    monkeypatch.setattr(movie, "_shots_stills_groups", lambda *a, **k: TWO_GROUPS)
    env = _setup(monkeypatch, clean_env["tmp"], outcomes={(2, 3): "blocked"})
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 3), ict.verdict(8))
    monkeypatch.setattr(sys, "stderr", sys.stdout)
    assert movie._phase2_shots(args, env.cmd) == 1 and set(_entries(env)) == {1, 3}
    out = capsys.readouterr().out
    assert out.index("critic: done:") < out.index("Error: ltx-story-images exited nonzero for 1 of 2 stills groups:")


def test_zct20_two_groups_one_round(clean_env, monkeypatch, capsys):
    monkeypatch.setattr(movie, "_shots_stills_groups", lambda *a, **k: TWO_GROUPS)
    env = _setup(monkeypatch, clean_env["tmp"])
    args = _zargs(clean_env["tmp"])
    _reply(env, _still(env, 1), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    _reply(env, _attempt(env, 1, 1), ict.verdict(9))
    _reply(env, _attempt(env, 2, 1), ict.verdict(9))
    assert movie._phase2_shots(args, env.cmd) == 0
    redo = env.calls[2:]
    assert [c[c.index("--out-dir") + 1].rsplit(os.sep, 1)[1] for c in redo] == ["redo1-group01", "redo1-group02"]
    assert [c[c.index("--only") + 1] for c in redo] == ["1", "2"]
    assert [c[c.index("--panel-seed") + 1] for c in redo] == [
        "1=%d" % image_critic.critic_seed(3, 1, 1), "2=%d" % image_critic.critic_seed(3, 1, 2)]


def test_zct21_reuse_and_record_pruning(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    env = _setup(monkeypatch, tmp)
    args = _zargs(tmp)
    sz._stills(tmp, 3)
    old = {"n": 1, "status": "ok", "created": "2026-12-06T11:58:00Z", "seed": 3, "group": 1, "group_names": [],
           "still": "images/panel_01.png", "still_sha256": sz._sha(_still(env, 1))}
    stale = dict(old, n=3, still="images/panel_03.png", still_sha256="0" * 64)
    movie._write_shots_seed_record(_record(env), {1: old, 3: stale}, 3, movie.ZIMAGE_STILLS_SCHEMA)
    before = (os.stat(_record(env)).st_mtime_ns, _bytes(_record(env)))
    assert movie._phase2_shots(args, env.cmd) == 0 and env.calls == []
    assert "critic: every Z-Image still of this run was reused; nothing to judge" in capsys.readouterr().out
    assert (os.stat(_record(env)).st_mtime_ns, _bytes(_record(env))) == before
    os.remove(_still(env, 3))
    args.redo_panels = [3]
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    entries = _entries(env)
    assert sorted(entries) == [1, 3] and entries[1] == old
    assert "critic" in entries[3] and entries[3]["still_sha256"] == sz._sha(_still(env, 3))


def test_zct22_zero_rounds_judges_without_redo(clean_env, monkeypatch, capsys):
    env = _setup(monkeypatch, clean_env["tmp"])
    args = _zargs(clean_env["tmp"], critic_rounds=0)
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    out = capsys.readouterr().out
    assert len(env.calls) == 1 and _entries(env)[2]["critic"]["status"] == "flagged"
    assert "critic: stopping the VLM for the Qwen redo" not in out and "critic: redo round" not in out
    movie._print_zimage_critic_plan(args)
    assert capsys.readouterr().out == movie.ZIMAGE_CRITIC_DRY % (0, _record(env)) + "\n"


def test_zct23_existing_panel_in_a_rendered_group_is_not_judged(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    env = _setup(monkeypatch, tmp)
    args = _zargs(tmp)
    sz._stills(tmp, 1)
    _reply(env, _still(env, 2), ict.verdict(8))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    assert env.calls[0][env.calls[0].index("--only") + 1] == "1,2,3"
    assert ("vlm_call", _still(env, 1)) not in env.cd.log and set(_entries(env)) == {2, 3}


def test_zct24_stale_redo_dir_is_cleared(clean_env, monkeypatch, capsys):
    seed = image_critic.critic_seed(3, 1, 2)
    env = _setup(monkeypatch, clean_env["tmp"], outcomes={(2, seed): "crash"})
    args = _zargs(clean_env["tmp"])
    redo_dir = os.path.join(env.work, "critic", "redo1-group01")
    os.makedirs(redo_dir)
    with open(os.path.join(redo_dir, "images.json"), "w", encoding="utf-8") as f:
        json.dump({"panels": [{"index": 2, "status": "ok"}]}, f)
    Image.new("RGB", (8, 8), (1, 2, 3)).save(os.path.join(redo_dir, "panel_02.png"))
    _reply(env, _still(env, 1), ict.verdict(8))
    _reply(env, _still(env, 2), ict.verdict(3, ["fused left hand"]))
    _reply(env, _still(env, 3), ict.verdict(8))
    assert movie._phase2_shots(args, env.cmd) == 0
    assert _pixel(_still(env, 2)) == (40, 3, 0)
    entry = _entries(env)[2]
    assert entry["critic"]["status"] == "flagged" and entry["critic"]["attempts"][-1]["note"] == "the edit failed"
    assert not os.path.exists(os.path.join(redo_dir, "images.json"))
    assert not os.path.exists(os.path.join(redo_dir, "panel_02.png"))
