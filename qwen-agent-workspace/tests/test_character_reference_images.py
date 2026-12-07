"""Tests for reference images in character.json and bin/character (spec docs/superpowers/specs/
2026-12-06-reference-images-seeds-characters-design.md, RI-T7 and RI-T14-RI-T21).

Run from the workspace root: python3 -m pytest tests/test_character_reference_images.py
"""

import os
import sys

import pytest

WS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, WS)

from test_character_tool import (_Fakes, _qwen_fakes, _ronin_create, _seed_image, _floors, lib_dir,  # noqa: E402,F401
                                 make_character, RONIN_DESCRIPTOR, KYRA_DESCRIBE, tool, character_dataset,
                                 character_lib)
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
