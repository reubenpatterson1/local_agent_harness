"""Tests for bin/ltx-story-images --panel-seed N=SEED (docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-
contact-design.md, 2.3: ZCT5-ZCT9).

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_story_images_panel_seed.py
"""

import importlib.machinery
import json
import os

import pytest

import movie_ui_testutil as mt
import test_casting_pipeline as tcp
import test_ltx_movie_shots_seed as sse

images = importlib.machinery.SourceFileLoader(
    "ltx_story_images_panel_seed", os.path.join(mt.WS, "bin", "ltx-story-images")).load_module()

BAD = ("Error: --panel-seed must be N=SEED with a panel number N >= 1 and an integer SEED >= 0, got %r")


@pytest.fixture
def story(tmp_path):
    md = str(tmp_path / "story.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(sse.SHOTS_STORY)
    return md, str(tmp_path / "out")


def test_zct5_parse_panel_seeds():
    p = images._parse_panel_seeds
    assert p(None, [1, 2]) == ({}, None)
    assert p(["2=99"], [1, 2]) == ({2: 99}, None)
    for bad in ("2", "x=1", "2=-1", "0=5", "2=1.5", "２=1"):
        assert p([bad], [1, 2]) == (None, BAD % bad), bad
    assert p(["3=1"], [1, 2]) == (None, "Error: --panel-seed panel 3 is not selected by --only")
    assert p(["2=1", "2=5"], [1, 2]) == (None, "Error: --panel-seed gives panel 2 twice")


def test_zct6_panel_seed_overrides_one_panel(story, monkeypatch):
    calls = tcp._fake_zimage(monkeypatch)
    md, out = story
    assert images.main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--seed", "7", "--shots",
                        "--panel-seed", "2=99"]) == 0
    assert [kw["generator"].seed for _p, kw in calls] == [7, 99]


def test_zct7_no_panel_seed_is_unchanged(story, monkeypatch):
    calls = tcp._fake_zimage(monkeypatch)
    md, out = story
    assert images.main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--seed", "7", "--shots"]) == 0
    assert [kw["generator"].seed for _p, kw in calls] == [7, 7]
    assert set(json.load(open(os.path.join(out, "images.json")))) == {
        "schema_version", "story_md", "width", "height", "seed", "panels"}


def test_zct8_dry_run_shows_the_panel_seed(story, capsys):
    md, out = story
    assert images.main(["--story-md", md, "--out-dir", out, "--dry-run", "--shots", "--seed", "7",
                        "--only", "1,2", "--panel-seed", "2=99"]) == 0
    lines = capsys.readouterr().out.splitlines()
    two = [l for l in lines if l.startswith("2 | ")]
    one = [l for l in lines if l.startswith("1 | ")]
    assert len(two) == 1 and "| rng 99 |" in two[0] and len(one) == 1 and "| rng 7 |" in one[0]


def test_zct9_source_pins():
    src = open(os.path.join(mt.WS, "bin", "ltx-story-images"), encoding="utf-8").read()
    assert src.count("_panel_seed(args.seed, i, grounded)") == 2
    assert src.count("panel_seeds.get(i, _panel_seed(args.seed, i, grounded))") == 2
    assert src.count("_compose_prompt(") == 3
    assert src.count('"source": "generated"') == 4 and src.count('"source": "seed"') == 3
    assert "manual_seed(seed_used)" in src and "\nimport re\n" not in src


def test_zct9b_bad_value_exits_2(story, capsys):
    md, out = story
    assert images.main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--shots", "--panel-seed", "x"]) == 2
    assert capsys.readouterr().err == BAD % "x" + "\n"
