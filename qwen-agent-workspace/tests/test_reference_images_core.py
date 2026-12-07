"""Tests for the shared reference-image rules in qwen_edit.py and movie_ui_seedgen.py
(docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md, Section 5: RI-T1-RI-T6, with the
plan's pins RF3 and RF4a).

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_reference_images_core.py
"""

import ast
import os

import pytest

from movie_ui_testutil import WS
import movie_ui_lib as lib
import movie_ui_seedgen as seedgen
import qwen_edit as qe

UP1 = "a" * 64 + ".png"
UP2 = "b" * 64 + ".jpg"
NOFILE = "--extra-ref %s: no such image file (the form is PATH or PATH:CAPTION, and a caption cannot contain ':')"
CAPTION = "--extra-ref %s: the caption must be at most 60 characters with no control characters"
NO_MODEL = "reference images need a Qwen edit model; Z-Image takes none"


def test_rit1_split_extra_ref(tmp_path):
    a = str(tmp_path / "a.png")
    bc = str(tmp_path / "b:c.png")
    for p in (a, bc):
        open(p, "wb").write(b"x")
    assert qe.split_extra_ref(a) == (a, None)
    assert qe.split_extra_ref(a + ":the sword") == (a, "the sword")
    assert qe.split_extra_ref(a + ":  the sword . ") == (a, "the sword")
    assert qe.split_extra_ref(a + ":") == (a, None)
    assert qe.split_extra_ref(bc) == (bc, None)
    assert qe.split_extra_ref(bc + ":the hat") == (bc, "the hat")                    # RF3
    assert qe.split_extra_ref(a + ":la épée. ") == (a, "la épée")   # RF4a
    for v in ("/nope.png", "/nope.png:x"):
        with pytest.raises(qe.SelectionError) as e:
            qe.split_extra_ref(v)
        assert str(e.value) == NOFILE % v
    for v in (a + ":" + "x" * 61, a + ":bell\x07"):
        with pytest.raises(qe.SelectionError) as e:
            qe.split_extra_ref(v)
        assert str(e.value) == CAPTION % v


def test_rit2_the_mirrored_constants():
    with open(os.path.join(WS, "bin", "ltx-movie")) as f:
        tree = ast.parse(f.read())
    want = {"EXTRA_REFS_ORDINALS": qe.EXTRA_REFS_ORDINALS, "EXTRA_REFS_NO_CAPTION": qe.EXTRA_REFS_NO_CAPTION,
            "EXTRA_REFS_MAX": lib.EXTRA_REFS_MAX, "EXTRA_REFS_CAPTION_MAX": lib.EXTRA_REFS_CAPTION_MAX}
    found = set()
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in want):
            assert ast.literal_eval(node.value) == want[node.targets[0].id]
            found.add(node.targets[0].id)
    assert found == set(want)


def test_rit3_extra_refs_cap_problem():
    for model, count in (("qwen21-q4", 0), ("qwen21-q4", 9), ("qwen2511-bf16", 2), ("qwen2511-q4", 0)):
        assert qe.extra_refs_cap_problem(model, count) is None
    assert qe.extra_refs_cap_problem("qwen21-q8", 10) == (
        "--extra-ref: Qwen-Image-2.1 q8 takes at most 10 pictures per edit (the picture it edits, then the "
        "reference images); give at most 9 --extra-ref")
    assert qe.extra_refs_cap_problem("qwen2511-bf16", 3) == (
        "--extra-ref: Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 3 pictures per edit (the "
        "picture it edits, then the reference images); give at most 2 --extra-ref")
    assert qe.extra_refs_cap_problem("qwen2511-q4", 1) == (
        "--extra-ref: Qwen-Image-Edit-2511 q4 (Lightning) reads only the first input image, so it takes no "
        "reference images; choose a qwen21 model (up to 9) or qwen2511-bf16 (up to 2)")


def test_rit4_reference_sentence():
    assert qe.reference_sentence(["the sword", None], 1) == (
        "Picture 2, the second input image, shows the sword; Picture 3, the third input image, is one more "
        "reference picture")
    assert qe.reference_sentence(["his face"], 0) == "Picture 1, the first input image, shows his face"
    assert qe.reference_sentence([None] * 9, 1).endswith(
        "Picture 10, the tenth input image, is one more reference picture")


def test_rit5_clean_extra_refs():
    def item(upload_id, caption=None):
        return {"upload_id": upload_id, "caption": caption}

    def caption_msg(k):
        return ("reference image %d: caption must be at most 60 characters with no ':' and no control characters"
                % k)

    assert seedgen.clean_extra_refs(None, "qwen21-q4") == ([], None)
    assert seedgen.clean_extra_refs([], "qwen21-q4") == ([], None)
    ten = [item(("%x" % k) * 64 + ".png") for k in range(10)]
    extra_key = [{"upload_id": UP1, "caption": None, "x": 1}]
    for bad in ("x", ten, extra_key):
        assert seedgen.clean_extra_refs(bad, "qwen21-q4") == (None, seedgen.REFS_MSG)
    assert seedgen.clean_extra_refs([item("x")], "qwen21-q4") == (None, "reference image 1: upload x not found")
    for caption in ("x" * 61, "a:b", "a\x01"):
        assert seedgen.clean_extra_refs([item(UP1, caption)], "qwen21-q4") == (None, caption_msg(1))
    assert seedgen.clean_extra_refs([item(UP1), item(UP1)], "qwen21-q4") == (
        None, "reference images must be distinct images")
    assert seedgen.clean_extra_refs([item(UP1)], None) == (None, NO_MODEL)
    assert seedgen.clean_extra_refs([item(UP1)], "qwen2511-q4") == (None, (
        "Qwen-Image-Edit-2511 q4 (Lightning) reads only the first picture, so it takes no reference images (1 "
        "given); choose a qwen21 model (up to 9) or qwen2511-bf16 (up to 2)"))
    three = [item(c * 64 + ".png") for c in "abc"]
    assert seedgen.clean_extra_refs(three, "qwen2511-bf16") == (None, (
        "Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 2 reference images per edit (3 given)"))
    assert seedgen.clean_extra_refs([item(UP1, " the sword. "), item(UP2, "")], "qwen21-q4") == (
        [item(UP1, "the sword"), item(UP2, None)], None)
    assert seedgen.clean_extra_refs([item("x"), item(UP2, "a:b")], "qwen21-q4") == (
        None, "reference image 1: upload x not found")


def test_rit6_validate_run_request():
    base = {"prompt": "make it night", "model": "qwen", "qwen_model": "qwen21-q4", "source": {"upload_id": UP1}}
    refs = [{"upload_id": UP1, "caption": " the sword. "}, {"upload_id": UP2, "caption": None}]
    clean, error = seedgen.validate_run_request(dict(base, extra_refs=refs))
    assert error is None
    assert clean["extra_refs"] == [{"upload_id": UP1, "caption": "the sword"}, {"upload_id": UP2, "caption": None}]
    clean, error = seedgen.validate_run_request(dict(base, extra_refs=[]))
    assert error is None and "extra_refs" not in clean
    clean, error = seedgen.validate_run_request(dict(base))
    assert error is None and "extra_refs" not in clean
    zimage = {"prompt": "make it night", "model": "zimage", "source": {"upload_id": UP1},
              "extra_refs": [{"upload_id": UP1, "caption": None}]}
    assert seedgen.validate_run_request(zimage) == (None, NO_MODEL)
    assert seedgen.DEFAULT_QWEN_MODEL == "qwen21-q4"
    nobody = {"prompt": "make it night", "model": "qwen", "source": {"upload_id": UP1}}
    nine = [{"upload_id": ("%x" % k) * 64 + ".png", "caption": None} for k in range(9)]
    clean, error = seedgen.validate_run_request(dict(nobody, extra_refs=nine))
    assert error is None and len(clean["extra_refs"]) == 9
    ten = nine + [{"upload_id": "9" * 64 + ".png", "caption": None}]
    assert seedgen.validate_run_request(dict(nobody, extra_refs=ten)) == (None, seedgen.REFS_MSG)
