# Reference Images on Seeds and Characters Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Qwen edit of a Seeds run (`bin/seed-edit`, `POST /api/seeds/runs`) and of a character dataset (`bin/character create`, Regenerate, seed-folder mode) can also take up to `max_references - 1` (never more than 9) captioned user pictures through `--extra-ref PATH[:CAPTION]` / `extra_refs: [{upload_id, caption}]`, with byte-identical behaviour when no reference image is given.

**Architecture:**
- Shared rules live in `qwen_edit.py` (`split_extra_ref`, `extra_refs_cap_problem`, `reference_sentence`, two mirrored constants) and `movie_ui_seedgen.py` (`REFS_MSG`, `extra_refs_cap_error`, `clean_extra_refs`, and the `validate_run_request` hook).
- `bin/seed-edit` copies refs into the run directory, records them in run.json `extra_refs`, sends `"sources"` to `qwen_edit.run_jobs` and counts them in the memory preflight. `character_lib.py` validates an optional character.json `references` key; `character_dataset.py` copies refs to `references/ref_KK.png`, feeds them to every Qwen edit (char_01 becomes a Qwen edit of the refs for a descriptor character), reuses them on Regenerate; `bin/character` gains the flag.
- The movie UI checks/copies uploads, refuses an old workspace tool by a cached `--help` probe (409), adds the argv items, and a new `refPicker(prefix)` page control mounted twice. No new route, endpoint or field level.

**Tech Stack:** `python3` = `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` (3.13.0, pytest 8.3.4, PIL 12.3.0, psutil 6.1.0); `/usr/bin/python3` 3.9.6 for the py_compile pins; `node` v26.8.2 at `/opt/homebrew/bin/node`. Stdlib + PIL only. No new dependency.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md` (commit `62d7357` on `ref-images-seeds-chars`; binding). Approved with its defaults: open question 1 (a descriptor character with only prop refs still gets char_01 as an edit of all references, no per-picture person marker) and open question 2 (Regenerate keeps the references fixed from creation, F2). Every code block, string, constant and signature in spec Sections 3.1-3.8 is copied byte for byte; this plan says where, in which commit, and which tests prove it. Where this plan and the spec differ, the plan's **Spec corrections** section is binding.

**Anchors.** Line numbers are verified at `71a6c26` (the worktree is clean at `62d7357` = `71a6c26` + the spec). They shift as earlier edits of the same file land: always locate an edit by the literal or function named next to the number.

## Global Constraints

- Paths: `S=/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`, worktree `$S/ri-wt`, branch `ref-images-seeds-chars`, `WS=$S/ri-wt/qwen-agent-workspace`. Every path below is relative to `WS`.
- Test runner: `cd $WS && python3 -m pytest -q -p no:cacheprovider <files>`. Run every `git add` / `git commit` from `$WS` (the listed paths are relative to it).
- Baseline failures (full suite at `71a6c26`): only `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and `tests/test_story_engine.py::test_rst62_import_sets`. The 25 batch-fork disk-reserve tests in `tests/test_movie_ui_http.py` and `tests/test_vlm_lifecycle.py::test_bt30_fork_jobs_record_their_vlm_policy` may also fail when disk or memory is low; Task 0 records which ones fail here, and that recorded list is the baseline.
- `test_mut26` (`tests/test_movie_ui_builder.py:276-306`) BASELINE is `319224ec33d017e9e4ca9d9f431e9e2a2ba021e3` at `71a6c26`. It fails from C3 until P1 by design. `test_cl_t34` (`movie_ui_batch.py` sha) is not touched.
- PIPELINE_FILES (`tests/test_movie_ui_builder.py:227-232`): `bin/ltx-movie bin/ltx-mlx-render bin/ltx-story-images bin/ltx-story-manifest bin/ltx-story-video bin/ltx-chain bin/ltx-generate bin/ltx-host-prep bin/ltx-host-restore bin/character bin/lora-catalog bin/judge-story bin/judge-clips bin/judge-stills bin/iterate-story bin/qwen-agent story_engine.py character_lib.py character_dataset.py lora_catalog.py pipeline_log.py z_image_skill.py ltx2_mlx_video_skill.py`. This branch touches `character_lib.py` (C3), `character_dataset.py` and `bin/character` (C4).
- Merge commits only. Never amend, rebase or squash any commit, pinned or not. Never push. Never `git add -A` / `git add .` (the untracked `agent/__pycache__/` must stay out); add the exact paths a task lists.
- Commit command: `git commit -m "<subject>" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`, with the subjects of spec Section 8 (C1-C5, P1) verbatim.
- Nobody accesses macstudio. Never touch `/Users/reubenpatterson/local_agent_harness`, except Task 7's read-only copy of catalog `character.json` files from `/Users/reubenpatterson/local_agent_harness/qwen-agent-workspace/generated/characters/` (spec correction SC3). Never stop, start or restart any server (story-server, vllm-metal, movie-ui).
- Python 3.9 compatible in every edited file: no walrus, no `match`, no PEP 604/585 annotations, no `load_module(`, no `urllib` (the `test_mut25` source scan covers `bin/seed-edit`, `qwen_edit.py`, `movie_ui_seedgen.py`, `movie_ui_lib.py`, `movie_ui_server.py`).
- Imports: `qwen_edit.py` and `character_lib.py` gain none (QET11 `tests/test_qwen_edit.py:385-390`, DK3 `tests/test_dialogue.py:2026-2043`); `bin/seed-edit` gains only `import hashlib` between `import glob` and `import json`; `movie_ui_lib.py`, `movie_ui_server.py`, `movie_ui_seedgen.py`, `character_dataset.py` gain none.
- Unchanged: `bin/ltx-movie`, `movie_ui_batch.py`, Compose's `#c-xr-*` markup and `composeExtrasModel`/`composeExtrasUpdate`/`onExtraFile`/`composeFields`/`fillCompose`, `DEFAULT_FIELDS`, `FIELD_FLAGS`, `FIELD_LEVELS`, `ROUTES` (68), `character_lib._TOP_LEVEL_KEYS`/`_OPTIONAL_KEYS`/`_EDIT_KEYS`, `CHECK_PROMPT`, `score_still`, `MIN_SCORE`, `MIN_KEEP`, every `--no-low-ram` rule.
- No new test asserts `len(ROUTES)`, `len(FIELD_FLAGS)`, `len(DEFAULT_FIELDS)` or `len(FIELD_LEVELS)`. New test files are not added to `NEW_PY`. No existing test is edited except `test_mut26` in P1 (and in the merge re-pin, Section "Merge order").
- Values: `lib.EXTRA_REFS_MAX = 9`, `lib.EXTRA_REFS_CAPTION_MAX = 60`; `max_references` 10 (qwen21-q4/q8/bf16), 3 (qwen2511-bf16), 1 (qwen2511-q4); refs per edit at most `max_references - 1`; floor `entry_floor(entry, total) = memory_gib + reference_gib x max(0, total - 2)` (qwen21-q4: 20.0 for 1-2 pictures, 22.0 for 3, 36.0 for 10); legacy child timeout `EDIT_CHILD_TIMEOUT_S = 7200`; `jobs_timeout` weight `6 x n // 2` per job with n >= 2 sources.
- No test loads a model, contacts a server, uses the real HOME or touches ports 8177/8178.

## Review Focus

1. **The server-to-tool hand-off (job retry).** The movie UI copies each upload to `<run>/ref_KK.<ext>` and passes that path back to `bin/seed-edit`, so the tool must see its own destination and skip the copy (the `samefile` rule): no error, bytes unchanged, run.json item identical. Test: RF1 in Task 2.
2. **Phone photos with EXIF rotation.** A JPEG with orientation 6 must reach the model upright: `work/ref_KK.png` (Seeds) and `references/ref_KK.png` (Characters) are transposed, while the run-dir copy keeps the original bytes and the recorded sha256 is of the original file. Tests: RF2a in Task 2, RF2b in Task 4.
3. **A path that itself contains `:` plus a caption.** `b:c.png:the hat` must split at the last colon into the existing file `b:c.png` and caption `the hat`. Test: RF3 in Task 1.
4. **Non-ASCII captions.** `"la épée. "` must clean to `"la épée"` on the server, reach the argv as `...:la épée`, and split back to the same caption in the tool. Tests: RF4a in Task 1, RF4b in Task 5.
5. **Seed-folder preview against an old release workspace.** A preview (`preview: true`) with refs never runs the `--help` probe and answers 200; only the queueing request gets the 409. Test: RF5 in Task 5.

## Spec corrections (binding)

- **SC1 (`_h_character_regenerate`, spec 3.7).** The spec's added `elif` calls `record.get(...)` where `record` is `lib.read_json(...)` and may be `None` (missing or unreadable character.json); today that request reaches the tool, with the spec code it would raise `AttributeError` (HTTP 500) even without refs, breaking RI17. The condition becomes `elif isinstance(record, dict) and isinstance(record.get("references"), list) and seedgen.extra_refs_cap_error(model_id, len(record["references"])) is not None:`; the body is the spec's.
- **SC2 (P1 comment, spec 4.1).** The comment chain ends `... then to 319224ec33d017e9e4ca9d9f431e9e2a2ba021e3 (Qwen stills cast warning).`. "Append" means: replace that final `(Qwen stills cast warning).` with `(Qwen stills cast warning), then to <P1 sha> (reference images on Seeds and Characters).`, so no `)., then` appears.
- **SC3 (catalog path).** The catalog characters are at `/Users/reubenpatterson/local_agent_harness/qwen-agent-workspace/generated/characters/` (`kyra`, `ronin`); `/Users/reubenpatterson/local_agent_harness/generated/characters/` does not exist.
- **Clarifications (no behaviour change):** (a) `bin/seed-edit` usage: insert ` [--extra-ref PATH[:CAPTION] ...]` right after `[--seed N]` on file line 7. (b) `_build_dataset`: the refs line goes immediately before `print("=== generate ===")` (`:1092`), after the whole plan `if/elif/else` (`:1074-1091`); at `:1105` only the `memory_floor(...)` call inside the existing conditional changes. (c) RI-T9/RI-T13 fakes must call `on_result` for every job (otherwise `fail_rest` fails the candidates and the exit is 1). (d) RI-T17's three-item character also needs `references/ref_03.png` on disk (otherwise the missing-file refusal fires first). (e) RI-T15 also imports `KYRA_DESCRIBE` and passes `face=[350, 100, 650, 500]` (seed mode runs the face check). (f) RI-T24/RI-T25 sub-cases that change the stub's `--help` answer clear `lib._TOOL_HELP_CACHE` first (a `stub_config.json` change does not move `bin/character`'s mtime). (g) RI-T27's wrapper asserts no recorded argv contains `"--help"` together with a `bin/seed-edit` or `bin/character` path.

## File structure

| File | Commit | Responsibility |
|---|---|---|
| `qwen_edit.py` | C1 | `EXTRA_REFS_ORDINALS`, `EXTRA_REFS_NO_CAPTION`, `split_extra_ref`, `extra_refs_cap_problem`, `reference_sentence`; docstring RI2 |
| `movie_ui_seedgen.py` | C1 | `REFS_MSG`, `extra_refs_cap_error`, `clean_extra_refs`, `validate_run_request` hook; docstring RI4 |
| `tests/test_reference_images_core.py` | C1 (new) | RI-T1-RI-T6, RF3, RF4a |
| `bin/seed-edit` | C2 | flag, checks, `read_ref`, `prepare_refs`, `ref_prompt`, preflight floor, jobs' `"sources"`, docstring |
| `tests/test_seed_edit_reference_images.py` | C2 (new) | RI-T8-RI-T13, RF1, RF2a |
| `character_lib.py` | C3 | `_CHARACTER_OPTIONAL_KEYS`, `_REFERENCE_KEYS`, `REFERENCES_MAX`, `_references_problem`, `validate_character` hook |
| `tests/test_character_reference_images.py` | C3 (new), C4 (appended) | RI-T7; then RI-T14-RI-T21, RF2b |
| `character_dataset.py`, `bin/character` | C4 | constants, helpers, char_01/edit/dataset/legacy/registry/create changes; flag and docstring |
| `movie_ui_lib.py`, `movie_ui_server.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js` | C5 | help probe, argv items, upload checks/copies/fields, the page control |
| `tests/test_movie_ui_reference_images.py` | C5 (new) | RI-T22-RI-T28, RF4b, RF5 |
| `tests/test_movie_ui_builder.py` | P1 | `test_mut26` BASELINE and comment only |

The 14-file regression set (spec 4.5), `REG`: `tests/test_qwen_edit.py tests/test_movie_ui_seedgen.py tests/test_seed_edit_tool.py tests/test_movie_ui_critic.py tests/test_image_critic.py tests/test_character_tool.py tests/test_character_dataset.py tests/test_location_lib.py tests/test_location_dataset.py tests/test_dialogue.py tests/test_movie_ui_builder.py tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_seedfolder.py tests/test_movie_ui_extra_refs.py`.

---

### Task 0: Pre-flight

**Files:** none in the repo. Writes `$S/ri-wt-pre-impl.tgz`, `$S/ri-baseline/`.

- [ ] **Step 1: Confirm the tree.** Run `cd $S/ri-wt && git status --short && git log --oneline -2`. Expected: only `?? agent/__pycache__/`; HEAD `62d7357 docs: design for reference images on Seeds and Characters` (or this plan's commit on top of it), parent `71a6c26`.
- [ ] **Step 2: Snapshot outside the repo.** Run `tar -czf $S/ri-wt-pre-impl.tgz --exclude='__pycache__' -C $S ri-wt && tar -tzf $S/ri-wt-pre-impl.tgz | wc -l`. Expected: a non-zero file count; the archive lives in `$S`, not inside `$S/ri-wt`.
- [ ] **Step 3: Merge-order check.** Run `cd $S/ri-wt && git fetch origin qwen-agent-redteam && git merge-base --is-ancestor critic-zimage-contact origin/qwen-agent-redteam && echo MERGED || echo NOT-MERGED`. If `MERGED`: run `git merge --no-ff origin/qwen-agent-redteam -m "Merge qwen-agent-redteam into ref-images-seeds-chars" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`, then locate every edit of Tasks 1-5 by its literal (line numbers shift) and follow "Merge order", case A. If `NOT-MERGED`: continue (case B applies at merge time).
- [ ] **Step 4: Record the baseline.** Run `mkdir -p $S/ri-baseline && cd $WS && python3 -m pytest -q -p no:cacheprovider -rf 2>&1 | tee $S/ri-baseline/full.log | tail -5; grep '^FAILED' $S/ri-baseline/full.log | sed 's/ - .*//' | sort > $S/ri-baseline/failed.txt; cat $S/ri-baseline/failed.txt` (timeout 600000 ms; if it times out, rerun with `run_in_background`). Expected: `failed.txt` holds `test_d2_copied_literals_match_the_spike` and `test_rst62_import_sets`, plus at most the 25 `tests/test_movie_ui_http.py` disk-reserve tests and `test_bt30_fork_jobs_record_their_vlm_policy`. Anything else: stop and report.
- [ ] **Step 5: Record the regression set.** Run `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG 2>&1 | tail -3 > $S/ri-baseline/reg.txt; cat $S/ri-baseline/reg.txt`. Expected: `1 failed` (`test_d2`), the rest passed (the spec measured `553 passed` over its 14 files).

---

### Task 1 (C1): shared reference-image rules

**Files:**
- Modify: `qwen_edit.py:5` (docstring first paragraph end, RI2), insert after `:67` (`MULTI_REFERENCE_MODEL_IDS`), insert after `:464` (end of `reference_memory_problem`, `:457-464`)
- Modify: `movie_ui_seedgen.py:101` (after `LORAS_MSG`), after `:187` (end of `qwen_selection`, `:156-187`), `validate_run_request` `:202-249` (docstring `:203-204`; after the `_source` check `:237-239`; after `clean["critic"] = True` `:247-248`)
- Create: `tests/test_reference_images_core.py`

**Interfaces:**
- Produces: `qwen_edit.EXTRA_REFS_ORDINALS: tuple[str]` (10), `qwen_edit.EXTRA_REFS_NO_CAPTION: str`; `qwen_edit.split_extra_ref(value: str) -> (str, str | None)`, raises `qwen_edit.SelectionError`; `qwen_edit.extra_refs_cap_problem(model_id: str, count: int) -> str | None`; `qwen_edit.reference_sentence(captions: list, first: int) -> str`; `movie_ui_seedgen.REFS_MSG`; `movie_ui_seedgen.extra_refs_cap_error(model_id: str, count: int) -> str | None`; `movie_ui_seedgen.clean_extra_refs(value, model_id: str | None) -> (list | None, str | None)` where the list items are `{"upload_id": str, "caption": str | None}`; `validate_run_request` clean gains `"extra_refs"` (the cleaned list) only when it is non-empty.

- [ ] **Step 1: Write the failing tests** in `tests/test_reference_images_core.py` (header docstring naming the spec and RI-T1-RI-T6; `import qwen_edit as qe`, `import movie_ui_seedgen as seedgen`, `import movie_ui_lib as lib`, plus `ast`, `os`, `pytest`; `WS` from `movie_ui_testutil.WS`). `UP1 = "a" * 64 + ".png"`, `UP2 = "b" * 64 + ".jpg"`. Expected texts:

```python
NOFILE = "--extra-ref %s: no such image file (the form is PATH or PATH:CAPTION, and a caption cannot contain ':')"
CAPTION = "--extra-ref %s: the caption must be at most 60 characters with no control characters"

def test_rit1_split_extra_ref(tmp_path):
    a = str(tmp_path / "a.png"); bc = str(tmp_path / "b:c.png")
    for p in (a, bc): open(p, "wb").write(b"x")
    assert qe.split_extra_ref(a) == (a, None)
    assert qe.split_extra_ref(a + ":the sword") == (a, "the sword")
    assert qe.split_extra_ref(a + ":  the sword . ") == (a, "the sword")
    assert qe.split_extra_ref(a + ":") == (a, None)
    assert qe.split_extra_ref(bc) == (bc, None)
    assert qe.split_extra_ref(bc + ":the hat") == (bc, "the hat")                    # RF3
    assert qe.split_extra_ref(a + ":la épée. ") == (a, "la épée")                   # RF4a
    for v in ("/nope.png", "/nope.png:x"):
        with pytest.raises(qe.SelectionError) as e: qe.split_extra_ref(v)
        assert str(e.value) == NOFILE % v
    for v in (a + ":" + "x" * 61, a + ":bell\x07"):
        with pytest.raises(qe.SelectionError) as e: qe.split_extra_ref(v)
        assert str(e.value) == CAPTION % v
```

  - `test_rit2_the_mirrored_constants`: `ast.parse` of `bin/ltx-movie`; for each top-level `ast.Assign` whose single target id is in `EXTRA_REFS_ORDINALS`, `EXTRA_REFS_NO_CAPTION`, `EXTRA_REFS_MAX`, `EXTRA_REFS_CAPTION_MAX`, `ast.literal_eval(node.value)` equals `qe.EXTRA_REFS_ORDINALS`, `qe.EXTRA_REFS_NO_CAPTION`, `lib.EXTRA_REFS_MAX`, `lib.EXTRA_REFS_CAPTION_MAX`; all four names found.
  - `test_rit3_extra_refs_cap_problem`: `None` for `("qwen21-q4", 0)`, `("qwen21-q4", 9)`, `("qwen2511-bf16", 2)`, `("qwen2511-q4", 0)`; `("qwen21-q8", 10)` → `"--extra-ref: Qwen-Image-2.1 q8 takes at most 10 pictures per edit (the picture it edits, then the reference images); give at most 9 --extra-ref"`; `("qwen2511-bf16", 3)` → `"--extra-ref: Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 3 pictures per edit (the picture it edits, then the reference images); give at most 2 --extra-ref"`; `("qwen2511-q4", 1)` → `"--extra-ref: Qwen-Image-Edit-2511 q4 (Lightning) reads only the first input image, so it takes no reference images; choose a qwen21 model (up to 9) or qwen2511-bf16 (up to 2)"`.
  - `test_rit4_reference_sentence`: the three spec RI-T4 cases verbatim (`(["the sword", None], 1)`, `(["his face"], 0)`, nine `None` with `first=1` ending `"Picture 10, the tenth input image, is one more reference picture"`).
  - `test_rit5_clean_extra_refs`: every case of spec RI-T5, with these exact errors: `seedgen.REFS_MSG` for `"x"`, ten items, an item with an extra key; `"reference image 1: upload x not found"`; `"reference image %d: caption must be at most 60 characters with no ':' and no control characters"` for k=1 with a 61-char caption, `"a:b"`, `"a\x01"`; `"reference images must be distinct images"`; `"reference images need a Qwen edit model; Z-Image takes none"`; `"Qwen-Image-Edit-2511 q4 (Lightning) reads only the first picture, so it takes no reference images (1 given); choose a qwen21 model (up to 9) or qwen2511-bf16 (up to 2)"`; `"Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 2 reference images per edit (3 given)"`; `[{UP1, " the sword. "}, {UP2, ""}]` cleans to `[{"upload_id": UP1, "caption": "the sword"}, {"upload_id": UP2, "caption": None}]`; first rule wins (`[{"upload_id": "x", ...}, {UP2, "a:b"}]` → the upload text).
  - `test_rit6_validate_run_request`: base `{"prompt": "make it night", "model": "qwen", "qwen_model": "qwen21-q4", "source": {"upload_id": UP1}}`; with two refs `clean["extra_refs"]` is the cleaned list; with `extra_refs: []` and absent: `"extra_refs" not in clean`; zimage body (`model: "zimage"`, no `qwen_model`) with one ref → `(None, "reference images need a Qwen edit model; Z-Image takes none")`; qwen body without `qwen_model` and nine distinct refs passes (`seedgen.DEFAULT_QWEN_MODEL == "qwen21-q4"`), ten → `(None, seedgen.REFS_MSG)`.

- [ ] **Step 2: Run the tests to verify they fail.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_reference_images_core.py`. Expected: `6 failed` (AttributeError: no `split_extra_ref` / `REFS_MSG` / ...).
- [ ] **Step 3: Implement in `qwen_edit.py`:** the two constants block of spec 3.1 after `:67`; the three functions of spec 3.1 after `reference_memory_problem`; RI2's sentence appended to the docstring's first paragraph (after `...registry model.` on line 5, one space, then the RI2 text, wrapped at 120 columns).
- [ ] **Step 4: Implement in `movie_ui_seedgen.py`:** `REFS_MSG` after `LORAS_MSG`; `extra_refs_cap_error` and `clean_extra_refs` (spec 3.2 code) after `qwen_selection`; the two `validate_run_request` inserts of spec 3.2; RI4's sentence at the end of its docstring.
- [ ] **Step 5: Run the tests to verify they pass.** Same command. Expected: `6 passed`.
- [ ] **Step 6: Regression.** `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG tests/test_reference_images_core.py`. Expected: only `test_d2` fails.
- [ ] **Step 7: Commit.** `git add qwen_edit.py movie_ui_seedgen.py tests/test_reference_images_core.py && git commit -m "feat: shared reference-image rules in qwen_edit and movie_ui_seedgen" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

---

### Task 2 (C2): `bin/seed-edit --extra-ref`

**Files:**
- Modify: `bin/seed-edit` docstring (`:6-7` usage line 7, paragraph before `Exit codes:` at `:27`); imports `:53-54` (`import hashlib`); after `EXTS` `:81` (two constants); `parse` `:102-112`; `check_args` `:115-181` (`given` `:118-119`, block after `:175-177`, return dict `:178-181`); after `prepare_source` `:219-234` (three functions); `preflight` `:310-313`; `run_qwen` `:442-464` (jobs `:447-449`); `run` `:471-476` (`prepare_source(ctx)` `:475`); `main` ctx `:516-517`
- Create: `tests/test_seed_edit_reference_images.py`

**Interfaces:**
- Consumes: `qe.split_extra_ref`, `qe.extra_refs_cap_problem`, `qe.reference_sentence`, `qe.reference_memory_problem`, `qe.entry_floor` (Task 1 / existing).
- Produces: tool constants `SEED_REFS_USE_ONE`, `SEED_REFS_USE_MANY`; `read_ref(path, value) -> (str, PIL.Image)`; `prepare_refs(ctx) -> None` (sets `ctx["ref_paths"]`, `ctx["record"]["extra_refs"]`); `ref_prompt(prompt: str, refs: list) -> str`; `check_args` dict gains last key `"extra_refs": list[str]`; run.json `extra_refs: [{"file", "caption", "sha256"}]` only with refs.

- [ ] **Step 1: Write the failing tests** in `tests/test_seed_edit_reference_images.py` (`import test_seed_edit_tool as st`, `from test_seed_edit_tool import env`; `import hashlib, json, os, sys, types`; PIL). A helper `_qwen(env, monkeypatch)` installs: `qe.install_problem = lambda model_id, loras: (None, {})`, `qe.total_gib = lambda: 128.0`, `qe.avail_gib = lambda: 128.0`, and `qe.run_jobs` = a recorder appending `json.loads(json.dumps(jobs))` that writes a 64x64 PNG to each `job["output_path"]`, calls `on_result({"n": job["n"], "output_path": job["output_path"], "status": "ok", "seconds": 1.0})` per job, returns `(results, None)`. A helper `_argv(run_dir, src, *extra)` = `["--source", src, "--prompt", st.PROMPT, "--model", "qwen", "--qwen-model", "qwen21-q4", "--run-dir", run_dir] + list(extra)`. Images are drawn with `st.png` / PIL in distinct colours. Tests (each asserts the spec 5.2 bullet in full):
  - `test_rit8_argument_refusals`: `tool.main(argv) == 2` and `capsys.readouterr().err` exactly `Error: <text>\n` for: `--model zimage --extra-ref f` → `--extra-ref is only for --model qwen`; ten `--extra-ref` (qwen21-q4) → `--extra-ref is given 10 times; at most 9 reference images are allowed`; `--model qwen` without `--qwen-model` + one ref → `qe.extra_refs_cap_problem("qwen2511-q4", 1)`; `--qwen-model qwen2511-bf16` with three → `qe.extra_refs_cap_problem("qwen2511-bf16", 3)`; `--probe --extra-ref f` → `--probe takes no other options`. `not os.path.exists(run_dir)` each time.
  - `test_rit9_a_qwen_run_with_two_references`: spec RI-T9 assertions verbatim (exit 0; byte-equal `ref_01.png`/`ref_02.jpg`; `work/ref_01.png`, `work/ref_02.png`; run.json `extra_refs` and `prompt == st.PROMPT`; each job's `source`, `sources`, `prompt == "Picture 2, the second input image, shows the sword; Picture 3, the third input image, is one more reference picture" + tool.SEED_REFS_USE_MANY + st.PROMPT`; stdout line `seed-edit: reference images: ref_01.png ("the sword"); ref_02.jpg (no caption)`).
  - `test_rit10_reference_refusals_fail_the_run`: five sub-cases (missing file → `qe.split_extra_ref`'s NOFILE text; GIF → `--extra-ref <v>: must be a PNG, JPEG or WebP image (got GIF)`; truncated PNG (first 20 bytes of a real PNG) → err starts `Error: --extra-ref <v>: cannot read it as an image (`; two files with equal bytes → `--extra-ref <v1> and <v2> are the same image bytes; give each reference image once`; 61-char caption → CAPTION text): exit 2, run.json `state == "failed"`, `error` == the text, every candidate `status == "failed"`, recorder never called.
  - `test_rit11_the_memory_preflight`: `qe.wait_for_memory` replaced by a recorder of `(floor, label)`: no refs → `[(20.0, "Qwen-Image-2.1 q4")]`; nine refs → `[(36.0, "Qwen-Image-2.1 q4")]`; `qe.total_gib = lambda: 30.0` with nine refs → exit 2, err `Error: --extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with at least 36 GiB of memory (this host has 30.0 GiB)\n`.
  - `test_rit12_without_references_nothing_changes`: spec RI-T12 verbatim.
  - `test_rit13_the_critic_gets_the_references`: a fake `image_critic` module (`DEFAULT_ROUNDS = 2`, `PASS_SCORE = 7`, `edit_with_critic(qe, model_id, loras, jobs, w, h, skill, work, rounds, total, on_result, on_verdict, noun, tag, say)` recording jobs, calling `on_result` with an ok result per job, returning `(results, None)`) set by `monkeypatch.setitem(sys.modules, "image_critic", fake)`; `--critic` + one ref `:the sword`: exit 0, every job's `sources` has two items, prompt `== "Picture 2, the second input image, shows the sword" + tool.SEED_REFS_USE_ONE + st.PROMPT`.
  - `test_rit_rf1_refs_already_in_the_run_dir` (RF1): pre-create `run_dir` with `ref_01.png` (a PNG) and pass `--extra-ref <run_dir>/ref_01.png:the sword`: exit 0, `ref_01.png` bytes unchanged, run.json `extra_refs == [{"file": "ref_01.png", "caption": "the sword", "sha256": <sha of those bytes>}]`, each job's `sources[1] == <run_dir>/work/ref_01.png`.
  - `test_rit_rf2a_exif_rotation` (RF2a): a 40x20 JPEG saved with `exif` whose tag `0x0112` is 6: exit 0, `ref_01.jpg` byte-equal to the input, `Image.open(work/ref_01.png).size == (20, 40)`, recorded sha256 is of the input bytes.
- [ ] **Step 2: Run to verify failure.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_seed_edit_reference_images.py`. Expected: `7 failed, 1 passed` (RI-T12 already holds; the rest fail on argparse `unrecognized arguments: --extra-ref` or `AttributeError: SEED_REFS_USE_MANY`).
- [ ] **Step 3: Implement in `bin/seed-edit`** every bullet of spec 3.3, in this order: import; constants; `parse`; `check_args` (`given` gains `args.extra_ref`, the refusal block after the `--critic-rounds` range rule, `"extra_refs": refs` last); `read_ref`, `prepare_refs`, `ref_prompt` after `prepare_source`; `ctx["ref_paths"] = []` key in `main`; `run` calls `prepare_source(ctx)` then `prepare_refs(ctx)` in the same `try`; `preflight` replacement; `run_qwen` jobs; the docstring usage (clarification a) and the paragraph before `Exit codes:` (wrapped at 100 columns like its neighbours).
- [ ] **Step 4: Run to verify pass.** Same command. Expected: `8 passed`.
- [ ] **Step 5: Regression.** `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG tests/test_reference_images_core.py tests/test_seed_edit_reference_images.py`. Expected: only `test_d2` fails (`test_seed_edit_tool.py` exact-argv and run.json literals hold).
- [ ] **Step 6: Commit.** `git add bin/seed-edit tests/test_seed_edit_reference_images.py && git commit -m "feat: seed-edit --extra-ref" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

---

### Task 3 (C3): character.json records reference images

**Files:**
- Modify: `character_lib.py` after `:239` (`_EDIT_LORA_KEYS`), after `:384` (end of `_edit_problem`, `:364-384`), `validate_character` `:395` and after `:483-486`
- Create: `tests/test_character_reference_images.py`

**Interfaces:**
- Produces: `character_lib._CHARACTER_OPTIONAL_KEYS = frozenset(["references"])`, `_REFERENCE_KEYS`, `REFERENCES_MAX = 9`, `_references_problem(refs) -> str | None`; `validate_character` accepts `references: [{"file": "references/ref_KK.png", "caption": str | None, "sha256": str}]` only next to `edit`.

- [ ] **Step 1: Write the failing test** `test_rit7_the_references_schema` in the new file (header docstring naming the spec, RI-T7 and RI-T14-RI-T21; `from test_character_tool import _Fakes, _qwen_fakes, _ronin_create, _seed_image, _floors, lib_dir, make_character, RONIN_DESCRIPTOR, KYRA_DESCRIBE, tool, character_dataset, character_lib`; `import qwen_edit`). Valid: `make_character(lib_dir, status="dataset")` plus `data["edit"] = qwen_edit.settings("qwen21-q4", [])` and two items `{"file": "references/ref_0K.png", "caption": "the red scarf" / None, "sha256": "a"*64 / "b"*64}`: `character_lib.write_character(data)` then `load_character("kyra")["references"] == data["references"]`. Each spec RI-T7 bad case raises `CharacterError` with exactly: `"references: must be a list of 1 to 9 objects, got %r" % (v,)` (not a list, `[]`, ten items); `"references: item 1 must be an object with exactly the keys caption, file, sha256, got %r" % (item,)`; `"references: item 1: file must be references/ref_01.png, got 'references/ref_02.png'"`; `"references: item 1: caption must be null or 1 to 60 characters with no ':' and no control characters, got %r"` (61 chars, `"a:b"`); `"references: item 1: sha256 must be 64 lowercase hex characters, got 'xyz'"`; `"references: item 2 repeats the image of item 1"`; without `edit`: `"references: need the edit key (reference images are only for Qwen edits)"`. Plus `character_lib._OPTIONAL_KEYS == frozenset(["edit"])` and an unknown key `bogus` → `"top level: unexpected keys bogus"`.
- [ ] **Step 2: Run to verify failure.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_character_reference_images.py`. Expected: `1 failed` (`top level: unexpected keys references`).
- [ ] **Step 3: Implement** spec 3.4 verbatim (the constants block, `_references_problem`, the `:395` set difference, the `references` block after the edit block).
- [ ] **Step 4: Run to verify pass.** Same command. Expected: `1 passed`.
- [ ] **Step 5: Regression.** `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG tests/test_character_reference_images.py`. Expected: `test_d2` and `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fail (the latter by design until P1); QET15 and DK3 pass.
- [ ] **Step 6: Commit.** `git add character_lib.py tests/test_character_reference_images.py && git commit -m "feat: character.json records reference images" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

---

### Task 4 (C4): `bin/character --extra-ref`

**Files:**
- Modify: `character_dataset.py`: docstring `:13-17` (append after `...-design.md).` on `:17`); constants after `:919` (`TEXT_SKILL`); helpers after `:935` (end of `reference_prompt`); `_qwen_reference` `:968-1003` (floor `:973`, prompt `:975`, spec/header/work `:980-986`); `_generate_edits` `:1025-1053` (`spec_for` jobs `:1035-1038`); `_build_dataset` (before `:1092`, `:1105`, `:1118`, after `:1158`); `create` (`:1238`, first line of the branch at `:1240`, after `:1350`, after `:1388`, after `:1417`, after `:1439`, after `:1444`); `run_edit_child` `:1963`; `_run_registry_edit` after `:1979`
- Modify: `bin/character` docstring (after lines 6 and 8; paragraph before `Exit codes:` at `:30`), after `--lora` `:84-86`
- Modify (append): `tests/test_character_reference_images.py`

**Interfaces:**
- Consumes: Task 1 `qwen_edit` functions; Task 3 schema; existing `qwen_edit.memory_floor(model_id, references)`, `max_references`, `reference_memory_problem`, `jobs_timeout`, `label`.
- Produces: `character_dataset.REFS_DIR`, `CHARACTER_REFS_USE_ONE`, `CHARACTER_REFS_USE_MANY`, `REFS_REGENERATE_ERROR`, `REFS_ZIMAGE_ERROR`; `refs_prompt(prompt: str, refs: list, first: int) -> str`; `ref_paths(data: dict) -> list[str]`; `resolve_extra_refs(values: list[str]) -> (list | None, str | None)` (items `{"path", "caption", "sha256"}`); `_refs_line(items) -> str`; `bin/character create --extra-ref` (`args.extra_ref: list[str] | None`).

- [ ] **Step 1: Write the failing tests** (appended; every test that passes refs sets `monkeypatch.setattr(qwen_edit, "total_gib", lambda: 128.0)`; ref images drawn with PIL in distinct colours under `tmp_path`):
  - `test_rit14_create_refusals`: each sub-case `tool.main(argv) == 2`, `capsys.readouterr().err == "Error: %s\n" % text`, `not os.path.exists(os.path.join(lib_dir, name))` (for the Regenerate sub-case, whose directory exists: kyra's character.json bytes unchanged), and `character_lib.registered_triggers()` unchanged. Texts: `character_dataset.REFS_REGENERATE_ERROR` (on an existing character written with `make_character(lib_dir, status="dataset")`, `create kyra --regenerate --extra-ref f`); `REFS_ZIMAGE_ERROR` (`_ronin_create("--extra-ref", f)`); seed create `--qwen-model qwen2511-q4` + one ref → `qwen_edit.extra_refs_cap_problem("qwen2511-q4", 1)`; ten refs → `"--extra-ref is given 10 times; at most 9 reference images are allowed"`; a missing file → the Task 1 NOFILE text; two equal files → `"--extra-ref %s and %s are the same image bytes; give each reference image once"`; an unreadable file (`b"not an image"` named `x.png`) → starts `--extra-ref <v>: cannot read it as an image (`; nine refs with `total_gib → 16.0` → `"--extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with at least 36 GiB of memory (this host has 16.0 GiB)"`. Seed creates use `_Fakes(monkeypatch, face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)` and `--no-review`.
  - `test_rit15_a_seed_character_with_references`: spec RI-T15 assertions verbatim, using `_Fakes(..., face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)` (clarification e), `floors = _floors(monkeypatch)` (expect `[22.0]`), and `character_dataset.score_still` wrapped by a recorder of `(ref_path, cand_path)` that delegates to the original: every recorded `ref_path` ends `char_00.png`.
  - `test_rit16_a_descriptor_character_edits_char_01_from_the_references`: spec RI-T16 verbatim (`run.calls[0]` / `run.calls[1]` of `_qwen_fakes`; `run.calls[0]["skill"] == character_dataset.TEXT_SKILL`; the header line in stdout; `_manifest`-style read of `items[0]["gen_prompt"]`).
  - `test_rit17_regenerate_reuses_the_references`: spec RI-T17 verbatim; the three-item character is written by editing kyra's character.json (`references` + a third PNG at `references/ref_03.png`, clarification d) with `character_lib.write_character`; expected texts `"character kyra has 3 reference images, so each edit takes 4 pictures, but Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 3; choose a qwen21 model (up to 9 reference images) or qwen2511-bf16 (up to 2)"` and, after deleting `ref_01.png` (run with `--qwen-model qwen21-q8`), `"reference image %s of kyra is missing; Regenerate reuses the reference images a character was created with, so restore the file or create a new character" % <abs path of ref_01.png>`.
  - `test_rit18_the_legacy_child_timeout`: `character_dataset.run_logged` replaced by a recorder that reads `cmd[-1]` (the spec path), writes `{"jobs": []}` to its `report_path`, records `timeout_s`, returns 0; `run_edit_child({"image": p, "jobs": [{"prompt": "x", "output_path": o, "seed": 0, "width": 1024, "height": 640}]}, char_dir, "edit")` → `7200`; 18 jobs each with `"images": [a, b, c]` → `97200` and `== max(7200, qwen_edit.jobs_timeout([{"sources": [a, b, c]}] * 18))`.
  - `test_rit19_registry_edits_pass_the_sources`: `qwen_edit.run_jobs` replaced by a recorder returning ok results; `character_dataset._run_registry_edit(spec, {"qwen_model": "qwen21-q4", "loras": []}, char_dir, "edit")` with jobs carrying `"images"` → recorded jobs' `"sources"` equal them; without `"images"` → `"sources" not in job`.
  - `test_rit20_the_help_and_the_docstring`: spec RI-T20 verbatim (subprocess `[sys.executable, TOOL_PATH, "create", "--help"]`, whitespace-normalised; `tool.__doc__.count("[--extra-ref PATH[:CAPTION] ...]") == 2`; the paragraph's first sentence in the normalised doc; the four QCLT27 substrings).
  - `test_rit21_without_references_nothing_changes`: spec RI-T21 verbatim (a seed create via `_Fakes` and a `_qwen_fakes` descriptor create with `--qwen-model qwen21-q4`).
  - `test_rit_rf2b_exif_rotation` (RF2b): seed create with one 40x20 JPEG ref carrying EXIF orientation 6: `Image.open(references/ref_01.png)` has format `PNG` and size `(20, 40)`; recorded `sha256 == hashlib.sha256(<input bytes>).hexdigest()`.
- [ ] **Step 2: Run to verify failure.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_character_reference_images.py`. Expected: `8 failed, 2 passed` (RI-T7 and RI-T21 already hold; the rest fail on `unrecognized arguments: --extra-ref`, missing names, or the 7200 timeout / missing `"sources"`).
- [ ] **Step 3: Implement in `character_dataset.py`** every bullet of spec 3.5 except `bin/character`, applying clarification b in `_build_dataset`. In `create`, the new-character refs block goes after the `elif seed_mode or qwen_text:` selection block (`:1348-1350`) and before `with contextlib.ExitStack()` (`:1352`), followed by the Regenerate refs block; both run before the library lock (RI10).
- [ ] **Step 4: Implement in `bin/character`:** the `--extra-ref` argument after `--lora`; the two usage lines (exact text `                        [--extra-ref PATH[:CAPTION] ...]`) after file lines 6 and 8; the paragraph before `Exit codes:` (wrapped at 100 columns, a blank line on each side).
- [ ] **Step 5: Run to verify pass.** Same command. Expected: `10 passed`.
- [ ] **Step 6: Regression.** `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG tests/test_reference_images_core.py tests/test_seed_edit_reference_images.py tests/test_character_reference_images.py`. Expected: only `test_d2` and `test_mut26` fail (QCLT27 holds after its normalisation edit; `test_location_dataset.py`'s `EDIT_CHILD_TIMEOUT_S` pin and every exact-spec character test hold).
- [ ] **Step 7: Commit.** `git add character_dataset.py bin/character tests/test_character_reference_images.py && git commit -m "feat: bin/character --extra-ref" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`. Record the sha: `git rev-parse HEAD > $S/ri-baseline/c4.sha`.

---

### Task 5 (C5): Seeds and Characters screens take reference images

**Files:**
- Modify: `movie_ui_lib.py` after `:1459` (end of `help_flags`, `:1437-1459`); `seed_edit_argv` after `:1375-1376` (`--critic`); `character_argv` create branch after `:1355` (`qwen_edit_flags`), before `:1356` (`if fields.get("force")`)
- Modify: `movie_ui_server.py` after `:1210` (`store_upload`, `_reference_uploads`); `_h_seed_run_create` (after `:1906` `_seed_source`, after `:1928` the copy, inside `STORE_LOCK` before `:1940` and after `:1945-1946`); `character_create_errors` final block `:1542-1549` (before `return errors` `:1550`); `_h_character_create` after its edit block `:1580-1585`, before `:1586`; `_h_character_seed_folder` after `:1662` (`edit = (model_id, loras)`) and in the job loop after `:1679`; `_h_character_regenerate` before `elif descriptor:` `:1706` (with SC1)
- Modify: `static/movie-ui/index.html` after `:214` (`se-critic-box`), after `:318` (close of `ch-cq-qwen-box`), after `:346` (close of `ch-rq-qwen-box`)
- Modify: `static/movie-ui/app.js` after `:53` (mounts), before `:2308` (`function setSeedSource(`), `updateSeedButtons` after `:2360` and after `:2383`, `seedBody` after `:2406`, `setupSeeds` after `:2669`, `openCharacter` before `:2731`, `updateCharacterButtons` after `:2751`, `createCharacter` `:2776` and after `:2793`, `setupCharacters` after `:2811`
- Create: `tests/test_movie_ui_reference_images.py`

**Interfaces:**
- Consumes: `seedgen.clean_extra_refs`, `seedgen.extra_refs_cap_error`, `seedgen.DEFAULT_QWEN_MODEL`, existing `lib.extra_ref_arg(state, item)`, `lib.run_light`, `lib.tool_argv`, `lib.parse_help_flags`, `lib._HELP_LOCK`.
- Produces: `lib._TOOL_HELP_CACHE`, `lib.EXTRA_REFS_TOOL_MSG`, `lib.tool_help_flags(ws_real, tool, *args) -> (frozenset | None, str | None)`, `lib.extra_refs_tool_error(ws_real, tool, *args) -> str | None`; server `_reference_uploads(state, refs) -> None` (raises `ApiError(400)`); job fields `extra_refs` (Seeds `{"file", "caption"}`, Characters `{"upload_id", "caption"}`); page `refPicker(prefix)`, `SEED_REFS`, `CHARACTER_REFS`.

- [ ] **Step 1: Write the failing tests** in `tests/test_movie_ui_reference_images.py` (`from test_movie_ui_qwen_edit import _function, _page, _upload, env`; `from test_movie_ui_shots_zimage import _node`; `import test_movie_ui_seedgen as tsg`; `import movie_ui_testutil as mt`, `movie_ui_lib as lib`; every test starts with `monkeypatch.setattr(lib, "_TOOL_HELP_CACHE", {})`). `HELP_LINE = "  --extra-ref PATH[:CAPTION]  a reference image\n"`. Local helper `stub_seed_edit_refs(ws, models)` writes `<ws>/bin/seed-edit` (shebang `sys.executable`, mode 0755) printing `json.dumps(models)` for `['--probe']` and `HELP_LINE` for `['--help']`, exit 0. Tests (each asserts its spec 5.2 bullet in full):
  - `test_rit22_tool_help_flags` (tmp ws, stub `bin/seed-edit`; `lib.run_light` wrapped by a counter); exact texts `"bin/seed-edit has no --extra-ref option in this workspace (it predates reference images); choose a workspace with a newer release"`, `"cannot read bin/seed-edit --help (exit 3): boom"`, and `lib.extra_refs_tool_error(ws, "character", "create")` naming `bin/character create` (stub `bin/character` without the line).
  - `test_rit23_the_argv`: with `qwen = dict(<SGT18 fields>, model="qwen", strength=None, source_file="source.jpg")` from `tests/test_movie_ui_seedgen.py:405-411`, `lib.seed_edit_argv(dict(qwen, extra_refs=[...]), ws)` equals the plain argv with the four items inserted before `"--candidates"`; the `character_argv` and Regenerate cases of spec RI-T23.
  - `test_rit24_a_seed_run_with_references` (`tsg.env`, `tsg._upload(s, mt.PNG + b"r1")`, `tsg._upload(s, mt.JPEG + b"r2", "image/jpeg")`, `tsg._create`, `tsg._body(ws, {"upload_id": src}, model="qwen", strength=None, qwen_model="qwen21-q4", extra_refs=[...])`, `tsg._runs_root`, `tsg._record`, `lib.read_job(lib.job_dir(state, job_id))`): spec RI-T24 assertions; refusals with `tsg._nothing_created(env)`-style checks that no new run directory appears; before the 409 sub-case, `tsg.stub_seed_edit(ws, tsg.OK_MODELS)` and `lib._TOOL_HELP_CACHE.clear()` (clarification f). 409 text `lib.EXTRA_REFS_TOOL_MSG % "bin/seed-edit"`.
  - `test_rit25_character_create_and_seed_folder` (`env`; `mt.stub_config(ws, {"character create --help": {"stdout": "  --extra-ref PATH[:CAPTION]  x\n"}})`): spec RI-T25 assertions; for "without the help stub", `mt.stub_config(ws, {})` then `lib._TOOL_HELP_CACHE.clear()`; 409 text `lib.EXTRA_REFS_TOOL_MSG % "bin/character create"`; "Create anyway": `POST /api/characters` with `dict(job["fields"], force=True)` → 201 and the new job's `fields["extra_refs"]` equals the first job's.
  - `test_rit26_regenerate_checks_the_cap`: spec RI-T26 verbatim (character.json written directly under `env["characters"]/kyra/` as a dict with `source: {"type": "seed_image", ...}`, an `edit` block and three `references`); plus SC1: a regenerate with `qwen_model: "qwen21-q4"` for a name with no character.json → 201 (not 500).
  - `test_rit27_without_references_the_requests_are_unchanged`: spec RI-T27 with clarification g.
  - `test_rit28_the_page`: spec RI-T28 verbatim, including the node run (skip only the node parts when `shutil.which("node")` is None); the fake DOM node object has `textContent`, `disabled`, `value`, `files`, `children`, `firstChild` (null-safe), `appendChild`, `removeChild`, `addEventListener`, `click`.
  - `test_rit_rf4b_non_ascii_caption` (RF4b; `tsg.env` + `stub_seed_edit_refs`): caption `"la épée. "` → run.json `extra_refs[0]["caption"] == "la épée"`, and `job["argv"]` contains `<run_dir>/ref_01.png:la épée`.
  - `test_rit_rf5_seed_folder_preview_skips_the_probe` (RF5; `env`, no help stub): seed-folder body with two seeds, one ref, `preview: true` → 200; the `run_light` wrapper saw no `--help` argv; the same body with `preview: false` → 409 with `lib.EXTRA_REFS_TOOL_MSG % "bin/character create"`, no job created.
- [ ] **Step 2: Run to verify failure.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_reference_images.py`. Expected: `8 failed, 1 passed` (RI-T27 already holds; the rest fail on no `extra_refs_tool_error`, no `se-xr-box`, 201 instead of 400/409, ...).
- [ ] **Step 3: Implement `movie_ui_lib.py`** per spec 3.6 (the help-probe block after `help_flags`; the two argv loops).
- [ ] **Step 4: Implement `movie_ui_server.py`** per spec 3.7, with SC1 in `_h_character_regenerate`.
- [ ] **Step 5: Implement the page** per spec 3.8: the three `index.html` inserts at the stated indentation; in `app.js` the mounts, the `refPicker` block (every nested line indented at least 4 spaces, so `_function` returns the whole factory), and the edits to `updateSeedButtons`, `seedBody`, `setupSeeds`, `openCharacter`, `updateCharacterButtons`, `createCharacter` (folder literal gains `, extra_refs: CHARACTER_REFS.fields()` after `loras: CHARACTER_PICKER.selection().loras`; the non-force branch gains `      body.extra_refs = CHARACTER_REFS.fields();` after the unchanged `body = {...};` statement), `setupCharacters`.
- [ ] **Step 6: Run to verify pass.** Same command, then `node --check static/movie-ui/app.js`. Expected: `9 passed`; node exits 0 with no output.
- [ ] **Step 7: Movie-UI regression.** `cd $WS && python3 -m pytest -q -p no:cacheprovider $REG tests/test_movie_ui_*.py tests/test_location_ui.py tests/test_reference_images_core.py tests/test_seed_edit_reference_images.py tests/test_character_reference_images.py`. Expected: failures only `test_d2`, `test_mut26`, and Task 0's recorded disk-reserve / `test_bt30` failures (`comm -13 $S/ri-baseline/failed.txt <(this run's sorted FAILED ids)` lists only `test_mut26`).
- [ ] **Step 8: Commit.** `git add movie_ui_lib.py movie_ui_server.py static/movie-ui/index.html static/movie-ui/app.js tests/test_movie_ui_reference_images.py && git commit -m "feat: Seeds and Characters screens take reference images" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

---

### Task 6 (P1): re-pin `test_mut26`

Runs after the LAST commit that touches a PIPELINE_FILES member. If a review fix after this task touches `bin/character`, `character_dataset.py` or `character_lib.py`, repeat this task after that fix (a new test-only commit; never amend P1).

**Files:** Modify `tests/test_movie_ui_builder.py:295` (comment line ending `(Qwen stills cast warning).`) and `:297` (`BASELINE = ...`).

- [ ] **Step 1: Find the sha.** `cd $WS && SHA=$(git log -1 --format=%H -- bin/ltx-movie bin/ltx-mlx-render bin/ltx-story-images bin/ltx-story-manifest bin/ltx-story-video bin/ltx-chain bin/ltx-generate bin/ltx-host-prep bin/ltx-host-restore bin/character bin/lora-catalog bin/judge-story bin/judge-clips bin/judge-stills bin/iterate-story bin/qwen-agent story_engine.py character_lib.py character_dataset.py lora_catalog.py pipeline_log.py z_image_skill.py ltx2_mlx_video_skill.py) && echo $SHA && cat $S/ri-baseline/c4.sha`. Expected: both lines equal (C4), unless a later fix touched a pipeline file.
- [ ] **Step 2: Verify the tree matches.** `git diff --quiet $SHA -- <the same PIPELINE_FILES>; echo $?`. Expected: `0`.
- [ ] **Step 3: Edit** per SC2: the comment becomes `... (Qwen stills cast warning), then to <SHA> (reference images on Seeds and Characters).` and `BASELINE = "<SHA>"`. No other line changes.
- [ ] **Step 4: Run.** `cd $WS && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py`. Expected: all pass.
- [ ] **Step 5: Commit.** `git add tests/test_movie_ui_builder.py && git commit -m "test: re-pin test_mut26 to the reference-images pipeline" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

---

### Task 7: Final verification

**Files:** none in the repo. Scratch files under `$S/ri-verify/`.

- [ ] **Step 1: Full suite vs baseline (RIK1).** `mkdir -p $S/ri-verify && cd $WS && python3 -m pytest -q -p no:cacheprovider -rf 2>&1 | tee $S/ri-verify/full.log | tail -3; grep '^FAILED' $S/ri-verify/full.log | sed 's/ - .*//' | sort > $S/ri-verify/failed.txt; comm -13 $S/ri-baseline/failed.txt $S/ri-verify/failed.txt`. Expected: `comm` prints nothing (no new failure); the pass count is the baseline's plus 33 new test functions (6 core + 8 seed-edit + 10 character + 9 movie-UI; RF3 and RF4a are assertions inside RI-T1).
- [ ] **Step 2: Existing tests unedited (RIK2).** `cd $S/ri-wt && git diff --stat 444fde0 HEAD -- qwen-agent-workspace/tests/ | cat`. Expected: only the four new test files, `tests/test_movie_ui_builder.py` (2 lines changed: comment and BASELINE), `tests/test_character_tool.py` (2 lines) and `tests/test_movie_ui_seedgen.py` (1 line).
- [ ] **Step 3: Pinned-file scope.** `git diff --name-only 71a6c26 HEAD`. Expected exactly: the spec, this plan, `qwen_edit.py`, `movie_ui_seedgen.py`, `bin/seed-edit`, `character_lib.py`, `character_dataset.py`, `bin/character`, `movie_ui_lib.py`, `movie_ui_server.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, the four new test files, `tests/test_movie_ui_builder.py` (all under `qwen-agent-workspace/`). No `bin/ltx-movie`, `movie_ui_batch.py`.
- [ ] **Step 4: Secret scan.** `git diff 71a6c26 HEAD | grep -nEi '(api[_-]?key|secret|passw|bearer|BEGIN [A-Z ]*PRIVATE KEY|hf_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,})' | grep '^[0-9]*:+'`. Expected: no output. Any hit is inspected; none may be a credential.
- [ ] **Step 5: Old/new byte identity without references.** `mkdir -p $S/ri-verify/old $S/ri-verify/home $S/ri-verify/lib && git -C $S/ri-wt archive 71a6c26 qwen-agent-workspace | tar -x -C $S/ri-verify/old`. Copy the catalog records read-only: `for n in kyra ronin; do mkdir -p $S/ri-verify/lib/$n && cp /Users/reubenpatterson/local_agent_harness/qwen-agent-workspace/generated/characters/$n/character.json $S/ri-verify/lib/$n/; done`. Write `$S/ri-verify/identity.py` (scratch, not committed): it takes a workspace path, puts it first on `sys.path`, and prints one sorted-keys JSON document holding: `seedgen.validate_run_request` results for a zimage body, a qwen body with `qwen_model: "qwen21-q4"` and loras `[]`, the same with `critic: true`, and each with `extra_refs: []` added; `lib.seed_edit_argv` for the SGT18 zimage and qwen fields and the qwen fields with `critic: True`; `lib.character_argv` for a seed create (with and without `qwen_model`), a descriptor create, and both Regenerate shapes of `tests/test_movie_ui_qwen_edit.py:150-157` (`state="/state"`, `py="/py"`); `qwen_edit.entry_floor(entry)` and `memory_floor(id)` for every registry model; `character_lib.validate_character` of each copied catalog record (`"ok"` or the error text); `character_dataset.edit_plan()` prompts and `reference_prompt(<ronin's descriptor>)`. Run `HOME=$S/ri-verify/home CHARACTER_LIBRARY_DIR=$S/ri-verify/lib python3 -I $S/ri-verify/identity.py $S/ri-verify/old/qwen-agent-workspace > $S/ri-verify/old.json` and the same with `$WS > $S/ri-verify/new.json`, then `cmp $S/ri-verify/old.json $S/ri-verify/new.json && echo IDENTICAL`. Expected: `IDENTICAL` (each catalog record gives the same result in old and new; expected `"ok"`).
- [ ] **Step 6: Dry-run smoke.** In `$S/ri-verify/smoke` (draw `sword.png` 64x64 and `src.png` 256x256 with PIL):
  - `python3 $WS/bin/seed-edit --help | grep -c -- '--extra-ref'` → at least `1`.
  - `python3 $WS/bin/character create --help | tr -s ' \n' ' ' | grep -c 'without --seed-image, char_01 is a Qwen edit of these pictures instead of text alone'` → `1`.
  - `python3 $WS/bin/seed-edit --source src.png --prompt "x" --model zimage --extra-ref sword.png:the sword --run-dir $S/ri-verify/smoke/run1; echo $?` → stderr `Error: --extra-ref is only for --model qwen`, `2`, and `test ! -e $S/ri-verify/smoke/run1`.
  - `CHARACTER_LIBRARY_DIR=$S/ri-verify/smoke/lib python3 $WS/bin/character create smoke --phrase "the man" --descriptor "<RONIN_DESCRIPTOR text>" --class man --extra-ref sword.png:the sword; echo $?` → stderr is `Error: ` + `REFS_ZIMAGE_ERROR`, `2`, and `test ! -e $S/ri-verify/smoke/lib/smoke`.
  - `CHARACTER_LIBRARY_DIR=$S/ri-verify/lib python3 $WS/bin/character show ronin` → exit 0, printed JSON has no `references` key (file lines may read `MISSING`; nothing is written).
- [ ] **Step 7: Optional live Seeds run (no character run).** A live `bin/character create` stops and restarts the story server and needs a served VLM, so it is never run here. A live Seeds run happens only when both hold: `python3 $WS/bin/seed-edit --probe` shows `qwen.models["qwen21-q4"].ok == true`, and `$WS/bin/story-server status` (read-only) reports nothing serving. Then: `python3 $WS/bin/seed-edit --source src.png --prompt "she holds the sword" --model qwen --qwen-model qwen21-q4 --candidates 1 --seed 1 --extra-ref sword.png:the sword --run-dir $S/ri-verify/live1` → exit 0, `run.json` `extra_refs` lists `ref_01.png` with its sha256, `cand_01.png` exists. Otherwise record `live run skipped: <which condition failed>`. Never stop or start a server to make the condition true.
- [ ] **Step 8: Report.** Hand back: the final HEAD sha, the `comm` output of Step 1, Steps 2-6 results, Step 7's outcome, and the live checks RI-LV1-RI-LV12 (spec Section 6) as the user's to-do list on the Qwen host. Do not push.

---

## Merge order (with `critic-zimage-contact`)

`critic-zimage-contact` (local branch, tip `8fd45b4` at planning time, not merged into `origin/qwen-agent-redteam`) re-pins the same `test_mut26` BASELINE line and comment chain, and edits `character_lib.py`, `movie_ui_lib.py`, `index.html`, `app.js` in other functions. It merges first (spec 4.4, recommended). This branch's count delta is 0 for `ROUTES`, `FIELD_FLAGS`, `DEFAULT_FIELDS`, `FIELD_LEVELS`.

- **Case A (it merged before Task 1 starts; Task 0 Step 3 printed `MERGED`).** Task 0 Step 3 merges `origin/qwen-agent-redteam` in (a merge commit). Tasks 1-5 locate edits by literal. P1 (Task 6) takes the sha from its Step 1 command (C4, which is newer than the merge) and appends after the critic branch's appendix (SC2 applies to whatever the chain's last `(...).` is then).
- **Case B (this branch is implemented first; the second to merge is this branch).** Before opening or merging this branch's PR, after `critic-zimage-contact` has merged:
  1. `git fetch origin qwen-agent-redteam && git merge --no-ff origin/qwen-agent-redteam -m "Merge qwen-agent-redteam into ref-images-seeds-chars" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"` (never rebase).
  2. Resolve `tests/test_movie_ui_builder.py::test_mut26` by keeping both comment-chain appendices in merge order (critic-zimage-contact's first, then `..., then to <P1 sha> (reference images on Seeds and Characters)`), leaving the period only at the very end; for `character_lib.py`, `movie_ui_lib.py`, `index.html`, `app.js` keep both sides' additions (each spec's comment and code), BASELINE temporarily either side's value.
  3. A test-only re-pin commit: `SHA=$(git log -1 --format=%H -- <PIPELINE_FILES>)` from `WS` (the merge commit, since both parents changed pipeline files), `git diff --quiet $SHA -- <PIPELINE_FILES>` exits 0, comment appendix `, then to <SHA> (merge of critic-zimage-contact and reference images).`, `BASELINE = "<SHA>"`; commit `git commit -m "test: re-pin test_mut26 to the merge of critic-zimage-contact and reference images" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.
  4. Run the full suite and compare with Task 0's baseline as in Task 7 Step 1 (critic-zimage-contact's own new tests add to the pass count).
- If this branch instead merges first, `critic-zimage-contact` performs Case B's four steps symmetrically.
