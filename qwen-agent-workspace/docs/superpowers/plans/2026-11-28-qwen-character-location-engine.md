# Qwen Engine for Character and Location Creation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-creation image engine for the two text-made flows: `bin/character create --descriptor ... --qwen-model qwen21-*` draws the reference still `char_01` by Qwen-Image-2.1 text to image (up to 3 seeds, each kept only when not blocked and its VLM self-check scores at least 7) and makes `char_02..char_24` as Qwen edits of it; `bin/location create --description ... --qwen-model qwen21-*` draws all 24 stills by Qwen-Image-2.1 text to image with today's prompts, checks and top-up rounds. The engine is recorded by the existing `edit` key on descriptor/text records, regenerate keeps it, `qwen2511-*` and `CHARACTER_TWO_SOURCE` are refused for it, and the movie UI gains an "Image engine" control on both forms. Without the option everything is byte-identical.

**Architecture:**
- `movie_ui_seedgen.text_to_image_error` is the single `qwen2511` refusal; `qwen_edit.text_jobs` / `run_text_jobs` wrap the unchanged `run_jobs` with zero-reference jobs (`"source": None, "sources": []`, the job shape the Qwen stills work already uses inline in `bin/ltx-movie`).
- `location_dataset` gains a third child kind, `"qwen-text"`, routed by `_child_spec` when a text record has `edit`, run by `_run_qwen_text` inside the existing `_with_story_server_stopped`. `character_dataset` factors its inline stop/restore block into `_with_story_server_stopped`, adds `_qwen_reference` (the 1-3 reference attempts, each in its own stop/restore cycle, each scored after the VLM is back) and runs the 23 edits through the unchanged `_generate_edits` → `run_edit_child` → `_run_registry_edit` with `char_01` as the source.
- Both libraries drop the "only a seed-image / photo record has `edit`" rule. The server relaxes four handlers and two validators (subprocess-free; it imports `seedgen` only). The page reuses the Qwen pickers and their existing `family` filter.
- Untouched: `movie_ui_lib.py` (spec F3), `movie_ui_batch.py`, `bin/ltx-movie`, `seed_edit_mflux_child.py`, `content_safety.py`, `image_critic.py`, `seed_conform.py`, `job_vlm`, training, `static/movie-ui/app.css`, every other `PIPELINE_FILES` member.

**Tech Stack:**
- `python3` = `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` (3.13.0, pytest 8.3.4, PIL 12.3.0), run as `python3 -m pytest -q -p no:cacheprovider <files>` from `WS`.
- `/usr/bin/python3` (3.9.6) for the 3.9 compile checks.
- `node` at `/opt/homebrew/bin/node` (v26.8.2) for `node --check` and the page test that evaluates `qwenPicker` in node.
- Stdlib and PIL. No new dependency, no new file.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md`, commit `d580e4a` on branch `qwen-char-loc-impl`, approved by the user as written, with its open-question defaults (Q1 the self-comparison gate, Q2 regenerate without options records the registry default, Q3 no review stop, Q4 the edits use the character seed, Q5 a failed last `char_01` stays on disk, Q6 older checkouts refuse the new records). The spec was written against `7ecfef9` (`qwen-agent-redteam` with PRs #35 and #36); this branch sits on the stacked tips: seed outpaint, PRs #35/#36 and Qwen stills (`8edfdd1`), plus the spec commit. Every base-dependent fact is reconciled against the current tree in the rulings below (R1-R13); where the spec and the tree disagree, the ruling is binding and names the spec text it replaces. The spec file is not edited.

Every Edit below is located by its old text, never by a line number. The line numbers given with each Edit are those of the file just before that edit (at `d580e4a`, or after the earlier Edits of this plan), for orientation only.

**Planning replay (done while writing this plan; R11).** The Edits were developed on a scratch clone of `d580e4a` outside the worktree (`$S/cq2-replay`), applied there task by task from this plan's own text by `$S/cq2-plan-src/replay_plan.py` (which takes every `Edit` block of one task step, in document order, and requires each old text to occur exactly once), with every red run, green run, focused verification set and the Task 3 re-pin script executed as the steps say, through simulated commits C1-C4. The finished document was then applied the same way, from scratch, to a second clone, `$S/cq2-replay-v`, with the red and green runs, the focused sets and the re-pin repeated there; every Edit matched exactly once. Each step's Expected line repeats its own result.

| Stage | Result |
|---|---|
| Base `d580e4a` (stills tip `8edfdd1` + the spec) | full suite not re-run for this plan: the controller's run at `8edfdd1` gave `28 failed, 3104 passed, 2 skipped` in 21 min 8 s (`$S/so-baseline/full-qs.log`), the same 28 lines as `$S/so-baseline/full-base-failures.txt` (`diff` empty); the spec commit adds only a document. Task 1's focused set at base: `201 passed` (its first six files) |
| Pins at base | last commit touching any of the 23 `PIPELINE_FILES` `d285082e7e0c24d012e22ec279d5bcaf97aa7df9` = `BASELINE`; `movie_ui_batch.py` last touched by `f13aa6bbcee5c9c67954db5fd01dba865f073898` = `test_cl_t34`'s pin |
| Task 1 red / green | QCLT1-QCLT5 `4 failed, 1 passed, 12 deselected` / `17 passed`; the Locations tests `12 failed, 1 passed, 85 deselected` / `13 passed, 85 deselected`; the Task 1 set at C1 `243 passed` (`test_mut26` and `test_cl_t34` green); C1 holds 9 files |
| Task 2 red / green | `18 failed, 91 deselected` / `18 passed, 91 deselected`; the Task 2 set at C2 `3 failed, 300 passed`: `test_d2` and `test_bt30` (base list) and `test_mut26` (by design); C2 holds 5 files |
| Task 3 | `test_mut26` `1 failed, 11 deselected` before, `12 passed` after; C3 holds 1 file |
| Task 4 red / green | `6 failed, 8 passed` / `14 passed`; the movie-UI set at C4 `25 failed, 376 passed`, every failure a base-list `tests/test_movie_ui_http.py` disk-reserve line (`comm` empty); C4 holds 4 files |
| Full suites at C3, C4 | not run (CPU shared with the controller); expected `base + 32 passed` and `base + 37 passed` (R11) |
| Not run | Step 0 (the snapshot and the worktree baseline are the executor's first steps); live checks QCLL1-QCLL11 (macstudio, the user's) |

## Global Constraints

Exact values from the spec (section in brackets), as amended by the rulings. Every task's requirements include this section.

**The option** [0.2, 2.4.6, 2.7.6]
- A descriptor character or text location is a Qwen creation iff `--qwen-model` or `--lora` is given at create (`--lora` alone exits 2 `Error: --lora needs --qwen-model`); afterwards iff its record has `edit`. `qwen21-q4`, `qwen21-q8`, `qwen21-bf16` only; `qwen2511-*` exits 2 with `Error: <id> edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, qwen21-q8 or qwen21-bf16`.
- Regenerate keeps the engine: options on a Z-Image descriptor/text record exit 2 with `ENGINE_KEPT % name`; a Qwen record regenerated without options records the registry default (`qwen21-q4` + `uncensored` 1.0) (Q2, F7). `CHARACTER_TWO_SOURCE` with the Qwen engine exits 2 `TWO_SOURCE_QWEN` (create and regenerate).
- `edit` holds exactly `qwen_edit.settings(model_id, loras)`; no strength.

**Characters** [2.7]
- `char_01`: up to `REFERENCE_ATTEMPTS = 3` jobs, prompt `reference_prompt(descriptor)` (= `gen_prompt` of `VARIANTS[0]`), seed `reference_seed(seed, k)` (k 1 = the seed; k 2-3 = `int(sha256("character-reference:%d:%d" % (seed, k))[:8 hex], 16) & SEED_MAX`), skill `character_qwen_text`, 1024x640, steps `reference`, `reference-2`, `reference-3`. Kept iff its file exists and `score_still(char_01, char_01)["identity_score"] >= 7` (R6). Three failures: `DatasetError` → exit 1, no edit job.
- Then 23 edits: `edit_plan()` without n 1, source `<dataset>/stills/char_01.png`, seed `data["seed"]`, skill `character_edit`. Scored against `char_01` (always kept). Manifest: `generator` = the Qwen label, `edit`, `reference_attempts` (`{"attempt", "seed", "identity_score" (int or null), "kept", "reason"}`), key order `... generator, edit, reference_attempts, items`.

**Locations** [2.4]
- `_child_spec` returns `("qwen-text", {"jobs", "skill": "location_qwen_text", "edit": {"qwen_model", "loras"}})` for a text record with `edit`; banner `=== qwen-text: N stills ===`; steps `qwen-text`, `qwen-text-round2`, `qwen-text-round3`. Manifest `generator` = the Qwen label and `edit`.

**Memory and the VLM** [5]
- Every Qwen job runs inside `_with_story_server_stopped(qwen_edit.memory_floor(id), ...)` (q4 20, q8 32, bf16 56 GiB): `story_server("stop")`, `wait_for_avail`, the child, then `restore_story_server(wait=True)` and `wait_for_vlm` in a `finally` (detached `restore_story_server()` after an interrupt). Never `qwen_edit.wait_for_memory`. Every VLM check runs after the restore. `job_vlm` unchanged.

**Messages** [3] (byte-exact; the code blocks carry them): `ENGINE_KEPT` (both CLIs), `TWO_SOURCE_QWEN`, the reference lines and abort, `Running: <label> text-to-image of <n> stills; log: <path>`, `image engine: <generator text>`, `CHARACTER_ENGINE_KEPT`, `LOCATION_ENGINE_KEPT`, the picker reason `<label> edits a source image and cannot make a picture from text alone; choose a Qwen-Image-2.1 model`. Exit codes are today's: 2 before the lock, 1 for a `DatasetError`/`RuntimeError`/interrupt in the build, 3 for fewer than 12 kept.

**The movie UI** [2.9, 2.10]
- The server imports `seedgen` only; it never imports `qwen_edit`, `character_dataset`, `location_dataset`, `character_lib` or `location_lib` (QCLT31), never contains `image_critic`, `SourceFileLoader`, `load_module(` or `ltx-story-images` (QST22, SOT27, ICT24).
- No route is added (every `len(srv.ROUTES) == 68` pin stays), no field, no flag, no batch level (R3).
- `index.html` and `app.js` gain no `https?://`, `\son[a-z]+=`, `style=`, `\bconfirm\(`, `innerHTML`, `\balert\(`, `\bprompt\(`, `\beval\(`, `new Function`. `app.css` unchanged. QET38's `enabled` line is byte-identical.

**Licence** [0.2] `qwen21-*` (and the `uncensored` LoRA) are under the non-commercial Qwen Research License; QCLL9 is the user's confirmation.

**Commit order** [Plan; binding; R2]
- C1 (Task 1): `movie_ui_seedgen.py`, `qwen_edit.py`, `location_lib.py`, `location_dataset.py`, `bin/location` and four test files. No pinned file: every test stays green.
- C2 (Task 2): `character_lib.py`, `character_dataset.py`, `bin/character` and two test files. All three are `PIPELINE_FILES` members: at C2 `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fails by design.
- C3 (Task 3): test-only; `test_mut26`'s `BASELINE` becomes the full sha of the last commit touching any `PIPELINE_FILES` member (C2), computed by a script at run time. Message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the Qwen character engine commit`.
- C4 (Task 4): `movie_ui_server.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, `tests/test_movie_ui_qwen_edit.py`. No pinned file.
- **The allowed failures at every step** are the lines of `$S/cq2-baseline/full-base-failures.txt` (Step 0.2; expected to equal the 28 `FAILED` lines of `$S/so-baseline/full-qs-failures.txt`), plus `test_mut26` at C2 only (and at any later commit that changes a `PIPELINE_FILES` member, until its re-pin commit). Anything else is a stop-and-report.
- **The BASELINE rule.** Never amend, rebase or squash C2 once C3 exists. Any later commit that changes `character_lib.py`, `character_dataset.py`, `bin/character` or any other `PIPELINE_FILES` member (review fixes included) is followed at once by its own test-only `BASELINE` commit (message `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the Qwen character engine <what> commit`), made with Task 3 Step 3's script with `d285082e7e0c24d012e22ec279d5bcaf97aa7df9` replaced by the current `BASELINE` sha, `(qwen stills hooks)` by the current last label of the comment chain and `(Qwen engine for character and location creation)` by the new label. The pin always names the last commit touching a member.
- `movie_ui_batch.py` and `movie_ui_lib.py` are not edited; `test_cl_t34` is not touched. If a change there seems needed, stop and report.
- The PR merges with a merge commit (as PRs #32-#36 did), never squash or rebase, so the C2 sha survives.

**Safety and scope**
- Option off is byte-identical (QCLK1): without `--qwen-model`/`--lora` on a descriptor or text create, and for every record without `edit`, `bin/character` and `bin/location` make the same child calls, files, records, manifests and stdout as before; seed-image characters and photo locations are unchanged (QCLT11, QCLT25 and the unedited suites).
- Python 3.9: every added line compiles on `/usr/bin/python3` 3.9.6 (no `match`, no `X | Y`, `%` formatting). No new file, so `NEW_PY` and QET11's list are unchanged (spec F2).
- Nobody accesses macstudio. Live checks QCLL1-QCLL11 are the user's to run.

**House rules**
- **Checkout.** `S` = `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`, git root = `$S/cq2-wt`, `WS` = `$S/cq2-wt/qwen-agent-workspace`, branch `qwen-char-loc-impl`. Never touch `/Users/reubenpatterson/local_agent_harness` (the worktree's git directory lives there; only `git` commands run from `$S/cq2-wt` reach it). Shell variables do not persist between commands and the shell is zsh, which does not word-split an unquoted `$VAR`, so every command block below starts with its own `cd` and spells every path out.
- **Git.** Never `git stash`, `reset`, `checkout`, `switch`, `amend`, `rebase` or `push`. Stage only the paths a task names and check `git diff --cached --name-only` (paths carry the `qwen-agent-workspace/` prefix) before committing. Each paragraph of a commit message is its own `-m`; the last `-m` is `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. macOS `wc -l` pads its count with spaces (`       9` reads as `9`). The full suite leaves an untracked `agent/__pycache__/` outside `WS`; never stage it (every status check below is scoped to `WS` with `-- .`).
- **Editing.** Change tracked files only with the Edit tool. The one exception is Task 3 Step 3, whose sha is known only at run time: it runs the script given there. An Edit's old text is whole lines and occurs exactly once; if it does not match, stop and report. Code blocks are copied byte for byte (four-backtick fences; the closing fence is not part of the text). `bin/character` and `bin/location` keep mode 100755.
- **Existing assertions.** No existing assertion is edited except QET14, QET15 (Task 1), QET21, QET23 (Task 2), `BASELINE` (Task 3), and the two constants, QET35 and QET36 of `tests/test_movie_ui_qwen_edit.py` (Task 4), exactly as the steps give them. If any other existing test newly fails, stop and report.

## Plan rulings (where the spec's base differs from this tree, or the spec was ambiguous or wrong)

- **R1 (the base).** The spec names `$S/cq-wt`, branch `qwen-char-loc-engine`, base `7ecfef9`. This tree is `$S/cq2-wt`, branch `qwen-char-loc-impl`, `HEAD` `d580e4a` = the Qwen stills tip `8edfdd1` (seed outpaint, PRs #35 and #36, Qwen stills) plus the spec commit. `git diff --stat 7ecfef9 HEAD` is empty for `character_dataset.py`, `character_lib.py`, `bin/character`, `location_dataset.py`, `location_lib.py`, `bin/location`, `qwen_edit.py`, `movie_ui_seedgen.py`, `seed_edit_mflux_child.py`, `movie_ui_lib.py`'s `location_argv`/`character_argv` and the five character/location test files, so spec Sections 2.1-2.8 and their line references hold exactly. Since `7ecfef9`, among the files this plan edits: `movie_ui_server.py` (+11, the stills' 400/409), `index.html` (+10), `app.js` (+67, including the picker's family filter, R5), `tests/test_movie_ui_qwen_edit.py` (two count pins), `tests/test_qwen_edit.py` (QET11's tail) and `tests/test_movie_ui_builder.py` (`NEW_PY`, `BASELINE`). Every Edit is located by text; the orientation line numbers are this tree's.
- **R2 (the pins and the commit order).** `test_mut26`'s `BASELINE` is `d285082e7e0c24d012e22ec279d5bcaf97aa7df9` (its chain ends `d285082e7e0c24d012e22ec279d5bcaf97aa7df9 (qwen stills hooks).`), equal to `git log -1 --format=%H -- <the 23 PIPELINE_FILES>`, not the spec's `ef99fac`. Of the files this feature touches, only C2's `character_lib.py`, `character_dataset.py` and `bin/character` are members; C1's (`movie_ui_seedgen.py`, `qwen_edit.py`, `location_lib.py`, `location_dataset.py`, `bin/location`) and C4's (`movie_ui_server.py`, `index.html`, `app.js`) are not, and `story_engine.py` is not touched. So the spec's order is right as written: C1 unpinned, C2 pinned, C3 its immediate re-pin, C4 unpinned; the replay ran `test_mut26` green at C1, red at C2 and green at C3 and C4. The C3 script reads `PIPELINE_FILES` from the test file and asserts the sha it computes equals `HEAD`. `test_cl_t34` pins `movie_ui_batch.py` at `f13aa6bbcee5c9c67954db5fd01dba865f073898` (not the spec's `acf6be3`); this feature never edits that file, so the pin and its test stay untouched and green. The spec's Sequencing section (merge the earlier sibling, re-pin to the merge commit) does not apply: both siblings are already this branch's base, so the chain gains exactly one entry.
- **R3 (counts and literals).** No `movie_ui_lib.py`, `movie_ui_batch.py`, `bin/ltx-movie`, help fixture, route, field, flag or new file changes, so `len(lib.DEFAULT_FIELDS) == 37`, `len(lib.FIELD_FLAGS) == 35`, `(len(FIELD_LEVELS), len(FIXED_KEYS)) == (32, 5)`, `len(srv.ROUTES) == 68`, `batch.GROUPS`, `len(supported) == 35`, the help fixture, `NEW_PY`, QET11's tail and the V1 rules (12g outpaint and 12h stills taken; nothing new) all stay as they are, and no pin for them is edited. V1 is not involved at all: the Characters and Locations field rules live in the server handlers (spec F3). The new server texts name no module, so QST22, SOT27 and ICT24 keep passing.
- **R4 (no shared text-to-image helper exists yet).** The Qwen stills work added no text-to-image support to `qwen_edit.py` or `movie_ui_seedgen.py` (both byte-identical to `7ecfef9`; `grep` finds no `text_to_image` or `TEXT_TO_IMAGE` anywhere): it builds its zero-reference jobs inline in `bin/ltx-movie` (`_qwen_stills_plan`, jobs `{"source": None, "sources": []}` through `qe.run_jobs`), with its own `QWEN_STILLS_MODELS` tuples (`bin/ltx-movie`, `movie_ui_lib.py`) and its own refusal text (`--qwen-stills-model <id> is refused: Qwen-Image-Edit-2511 only edits a picture it is given and cannot make a still from text alone; ...`). Spec 2.1 and 2.2 therefore add `TEXT_TO_IMAGE_FAMILY`, `text_to_image_error`, `text_to_image_problem`, `text_jobs` and `run_text_jobs` as written, with no name collision; `text_jobs` produces the stills' job shape. The two features keep their different qwen2511 wordings; consolidating them (spec D8) would touch the pinned `bin/ltx-movie` and is not done here. `seed_conform.py`, `image_critic.py` and the critic log are not involved (spec D11). QCLT4 is still the first test that runs the real `run_jobs` with zero sources through the mflux stub (the stills' QST3 uses a fake `qwen_edit`).
- **R5 (the picker; spec 2.10.2, QCLK6, QCLT30).** The stills work added `family: null` to `qwenPicker`'s state and a filter, `const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });`, that leaves other families out of the options (QST19 and QST20 pin it and `const first = listed.filter(`), and sets `STILLS_PICKER.family = "qwen21"`. Spec 2.10.2's `family` key is already there, and its `allowed()` + `p.limit` + "disabled with a suffix" mechanism would be a second mechanism over the same state (the filter hides the very options `allowed()` would disable). Adapted: the four Characters/Locations pickers set `.family` directly (`CHARACTER_PICKER.family = textQwen ? "qwen21" : null;`), as `STILLS_PICKER` does; there is no `allowed`, no `p.limit` and no ` — edits only (needs a source image)` suffix; QET38's `enabled` line is untouched. Two Edits instead: (a) the render fallback also replaces a chosen model the filter does not list (`if (!enabled(chosen) || ids.indexOf(chosen) < 0) {`, and the registry default only when listed): without it, a `qwen2511-q4` picked while a seed was present stays chosen after the switch to the Qwen engine (Review Focus 4's red run shows exactly that); for the family-null pickers `ids` holds every registry ID, so they behave as before; (b) the spec's `p.reason` block, verbatim, which blocks Create when nothing the filter lists is available. QCLK6's "the picker (disabled options plus a reason)" becomes "the picker does not list qwen2511 models, and gives the reason when no listed model is available"; QCLT30's strings follow. `STILLS_PICKER` gets the same fallback and reason, which it can only benefit from (it is family `qwen21` from the start).
- **R6 (the `char_01` gate; spec F5, Q1, D5).** Kept as the spec has it: `score_still(char_01, char_01)` must give at least 7. It catches a block, an unparseable reply and a VLM that sees no single clear character; it does not catch a picture that misses the descriptor. A descriptor-match check is not added: it needs a new prompt, validator and threshold that have never been run against this VLM, and a too-strict one would make Qwen creates abort after three attempts with nothing to tune it on, which is more than "small and safe". It is a known limitation (Risks). Live check QCLL10 (Task 4 Step 11) asks the user to count, on QCLL2's three characters, the `char_01` stills that miss a stated descriptor detail although kept; more than one in three makes D5 a follow-up spec. This is the user's decision.
- **R7 (the shared fake; spec Section 6).** `_FakeRunJobs` is defined once, in `tests/test_location_dataset.py` (C1), and `tests/test_character_tool.py` imports it with `QWEN_FAILURE` (`from test_location_dataset import QWEN_FAILURE, _FakeRunJobs`), the cross-test import pattern of `tests/test_movie_ui_qwen_stills.py`. It gains one parameter, `raise_at` (1-based call → exception), for QCLT14's `Unavailable`, QCLT26's interrupt and Review Focus 1, which the spec wrote as one-off fakes. Because `run_jobs` numbers jobs from 1 (`text_jobs`), QCLT9 identifies top-up jobs by `output_path`. No test file is added (spec F2).
- **R8 (test details the spec left open).** QCLT1-QCLT5 go after QET11 at the end of `tests/test_qwen_edit.py`; QCLT5 patches `exit_with_parent` and the mflux version as QET10 does; QCLT2/QCLT3 share `_text_items`. QCLT10 also checks that the refused creates made no `run_jobs` call. QCLT12 checks the record written under the lock with QET16's `write_location` spy. QCLT13 and QCLT25 assert the exact constant texts and that `PHOTO_ONLY` / `SEED_ONLY` are gone. QCLT17 also pins the reference `Running:` line. QCLT27 runs `bin/character create --help` in a subprocess, as QET19 does for `bin/location`.
- **R9 (QCLT24 split; the second character).** The spec's QCLT24 regenerates a Qwen `ronin` and then a Z-Image `_ronin_dataset` `ronin` in one test; one library cannot hold both, so the Z-Image half is `test_qclt24b_a_z_image_descriptor_character_keeps_z_image`. Tests that need a second character use `monk` (`_monk_create`), including QCLT19's unparseable half and QCLT23's two-source create.
- **R10 (wording kept, lines reflowed).** The docstring sentences of spec 2.3.2, 2.4.8, 2.5.1, 2.7.1 and 2.8.2-2.8.3 are reflowed to each file's width without changing their words; `run_text_child`'s `print` is wrapped onto two lines (spec 2.7.3 had one 124-character line). Every string literal, message and help text is the spec's.
- **R11 (the baseline and the expected counts; spec QCLK7, Plan).** The spec captures the baseline at `7ecfef9` into `$S/cq-baseline`; this plan captures it at `HEAD` into `$S/cq2-baseline` (Step 0.2). The controller's run at the stills tip `8edfdd1` gave `28 failed, 3104 passed, 2 skipped`, the same 28 environmental lines as `$S/so-baseline/full-base-failures.txt` (25 `tests/test_movie_ui_http.py` disk-reserve batch-fork tests, `tests/test_vlm_lifecycle.py::test_bt30_fork_jobs_record_their_vlm_policy`, `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike`, `tests/test_story_engine.py::test_rst62_import_sets`). Tasks 1, 2 and 4 add 16, 16 and 5 passing tests, so the expected full-suite lines are `base + 32 passed` at C3 and `base + 37 passed` at C4 (`28 failed, 3136 passed, 2 skipped` and `28 failed, 3141 passed, 2 skipped` on that base); the controller replaces them with the measured lines.
- **R12 (`#lo-desc-save`; spec 2.10.4.5).** The spec reads the Regenerate picker whenever `loc.edit` is set, which includes photo locations, whose button sends a PATCH and never uses the pick; `LOCATION_REGEN_PICKER.selection()` is `null` before the registry has loaded, so `pick.model` would throw and break "Save description" for a photo location. The condition is `loc.source === "text" && loc.edit`. For a Qwen text location the button is disabled while the picker gives a reason (including "checking models…"), so its picker has state whenever the button can be pressed.
- **R13 (task numbers).** The spec's Task 1 (C1) is this plan's Task 1; its Task 2 (C2, C3) is Tasks 2 and 3; its Task 3 (C4) is Task 4.

## Review Focus

Five inputs the spec implies but its QCLT list does not exercise, most likely to bite first. Each is pinned by a test in the task that owns the code (the test names start `test_qcl_review_focus_`).

1. **Ctrl-C, or a movie-ui Cancel, while the reference still renders.** The interrupt reaches `_qwen_reference`'s stop/restore block: the VLM is restored detached at once, no check and no edit runs, the create exits 1 with the abort line and the record stays `dataset`. Test: `test_qcl_review_focus_1_an_interrupt_during_the_reference_attempt` (Task 2).
2. **The vision model fails while it checks `char_01`** (an HTTP error, not an unparseable reply). The `RuntimeError` is not a retry reason: the create exits 1 with the VLM's error after exactly one Qwen job and one check, with the VLM restored before that check. Test: `test_qcl_review_focus_2_the_vision_model_fails_on_the_reference` (Task 2).
3. **The Qwen child fails in a location top-up round.** Exit 1 with the round's log path, the VLM restored after that round, `location.json` and `manifest.json` left at round 1's result (`dataset`, 11 kept, the Qwen `edit` kept). Test: `test_qcl_review_focus_3_a_qwen_top_up_round_that_fails` (Task 1).
4. **Switching the Characters form from a seed image with a Qwen-Image-Edit-2511 pick to a descriptor with the Qwen engine** (R5). The picker lists only the three qwen21 models and moves to `qwen21-q4` (or the first available qwen21 model); with none available it keeps the old pick and its reason blocks Create. Test: `test_qcl_review_focus_4_the_family_switch_never_keeps_an_edit_only_model` (Task 4, in node).
5. **A Qwen descriptor dataset that keeps too few stills.** Exit 3 with the descriptor's fix text (`edit "descriptor" ... (add --new-seed for different stills)`, not the seed-image one), `char_01` recorded as the reference, status `dataset`. Test: `test_qcl_review_focus_5_too_few_kept_on_the_qwen_path` (Task 2).

---

## Step 0: snapshot and baseline (controller; no code)

- [ ] **Step 0.1: Compressed snapshot (house rule) and disk.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad && tar -czf cq2-snapshot-pre-c1.tgz cq2-wt && ls -l cq2-snapshot-pre-c1.tgz && tar -tzf cq2-snapshot-pre-c1.tgz | grep -c 'qwen-agent-workspace/character_dataset.py$' && git -C cq2-wt log -1 --format=%s && git -C cq2-wt status --short | wc -l && df -h /System/Volumes/Data | tail -1
```

Expected: the archive exists (a few MB); `1`; `docs: Qwen engine for character and location creation implementation plan`; `0`; the free-space line.

- [ ] **Step 0.2: Record the baseline failures of the full suite.** About 21 minutes. Let it finish before Task 1 Step 1 writes anything: several tests read other test files while they run.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && mkdir -p ../../cq2-baseline && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../cq2-baseline/full-base.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../cq2-baseline/full-base-failures.txt; tail -1 ../../cq2-baseline/full-base.log; diff ../../cq2-baseline/full-base-failures.txt <(sed 's/ - .*//' ../../so-baseline/full-qs-failures.txt | sort) && echo SAME
```

Expected: `28 failed, 3104 passed, 2 skipped, ... in ...` (the controller's run at `8edfdd1`; call the counts F failed, P passed, K skipped), then `SAME`. If free disk differs from that run the 25 disk-reserve failures can come or go and `diff` prints them; that is fine, the new file is the list. **This file is the allowed-failure list for every task.**

---

### Task 1: the shared text-to-image helpers and Locations (commit C1; spec 2.1-2.5, 6.1, 6.2, 6.5 C1; QCLT1-QCLT15; Review Focus 3; R4, R7, R8, R10)

**Files:**
- Modify `qwen-agent-workspace/movie_ui_seedgen.py`: `TEXT_TO_IMAGE_FAMILY` (after `DEFAULT_QWEN_MODEL`), `text_to_image_error` (after `qwen_model`).
- Modify `qwen-agent-workspace/qwen_edit.py`: one docstring paragraph; `text_to_image_problem`, `text_jobs`, `run_text_jobs` appended after `run_jobs`.
- Modify `qwen-agent-workspace/location_lib.py`: the docstring sentence and the relaxed `edit` rule.
- Modify `qwen-agent-workspace/location_dataset.py`: the docstring (two places), `ENGINE_KEPT` and `TEXT_SKILL` (replacing `PHOTO_ONLY`), `_child_spec`, `_render`, the new `_run_qwen_text`, `_record`, `create`, `_regenerate`.
- Modify `qwen-agent-workspace/bin/location` (mode 100755): the docstring and the `--qwen-model` help.
- Test: append to `qwen-agent-workspace/tests/test_qwen_edit.py` (QCLT1-QCLT5), `qwen-agent-workspace/tests/test_location_lib.py` (QCLT6), `qwen-agent-workspace/tests/test_location_dataset.py` (`_FakeRunJobs`, QCLT7-QCLT14, Review Focus 3), `qwen-agent-workspace/tests/test_location_tool.py` (QCLT15); edit QET14 (`tests/test_location_dataset.py`) and QET15 (`tests/test_location_lib.py`) as spec 6.5 says.
- Pinned file touched: none. None of these files is in `PIPELINE_FILES` or is `movie_ui_batch.py` (R2), so every test stays green at C1.

**Interfaces:**
- Consumes (existing): `seedgen.QWEN_MODELS`, `seedgen.qwen_model(id) -> entry`; `qwen_edit.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job") -> (results, failure)`, `qwen_edit.Unavailable`, `cli_selection`, `selection_of(edit) -> (model_id, [{"id", "scale"}])`, `settings`, `label`, `memory_floor(model_id, references=1)`, `generator_text`; `character_dataset.step_log_path(dir, step)`, `character_dataset.edit_selection_problem(model_id, loras)`, `location_dataset._with_story_server_stopped(min_gib, work)`.
- Produces (Tasks 2 and 4 rely on these exact names):
  - `movie_ui_seedgen.TEXT_TO_IMAGE_FAMILY == "qwen21"`; `movie_ui_seedgen.text_to_image_error(model_id) -> None | str` (the Section 3 text).
  - `qwen_edit.text_to_image_problem(model_id) -> None | str`; `qwen_edit.text_jobs(items) -> [job]` (items carry `prompt`, `seed`, `output_path`; jobs are `{"n", "seed", "prompt", "source": None, "sources": [], "stage_path", "output_path"}`); `qwen_edit.run_text_jobs(model_id, loras, items, width, height, skill, log_path) -> ({"jobs": [{"output_path", "status", "seconds"}]}, failure)`, raising `qwen_edit.Unavailable` for a model that cannot draw from text.
  - `location_dataset.ENGINE_KEPT` (with one `%s`), `location_dataset.TEXT_SKILL == "location_qwen_text"`, the child kind `"qwen-text"`.
  - For Task 2's tests: `test_location_dataset._FakeRunJobs(monkeypatch, events=None, blocked=(), failure_at=None, fakes=None, raise_at=None)` (attributes `calls`; each call dict has `model_id, loras, jobs, width, height, skill, work_dir, log_path, noun, existed`) and `test_location_dataset.QWEN_FAILURE`.

- [ ] **Step 1: Write the failing tests (QCLT1-QCLT5).** 1 Edit.

a. Edit `qwen-agent-workspace/tests/test_qwen_edit.py` (append after QET11, the end of the file; at :405-407 before this edit). Old:

````python
        "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py",
        "tests/test_ltx_movie_seed_outpaint.py", "tests/test_movie_ui_outpaint.py"]
````

New:

````python
        "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py",
        "tests/test_ltx_movie_seed_outpaint.py", "tests/test_movie_ui_outpaint.py"]


# --- QCLT1-QCLT5 (Qwen engine for character and location creation, spec 2.1-2.2): text to image ---------------

NO_TEXT = ("%s edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, "
           "qwen21-q8 or qwen21-bf16")


def test_qclt1_text_to_image_error():
    assert seedgen.TEXT_TO_IMAGE_FAMILY == "qwen21"
    for model_id in ("qwen21-q4", "qwen21-q8", "qwen21-bf16"):
        assert seedgen.text_to_image_error(model_id) is None and qe.text_to_image_problem(model_id) is None
    for model_id in ("qwen2511-q4", "qwen2511-bf16"):
        assert seedgen.text_to_image_error(model_id) == qe.text_to_image_problem(model_id) == NO_TEXT % model_id


def _text_items(tmp):
    stills = os.path.join(tmp, "stills")
    return [{"prompt": "a grey studio portrait", "seed": 5, "output_path": os.path.join(stills, "char_01.png"),
             "width": 1024, "height": 640},
            {"prompt": "a harbour at dawn", "seed": 9, "output_path": os.path.join(stills, "loc_02.png"),
             "width": 1024, "height": 640}]


def test_qclt2_text_jobs(tmp_path):
    items = _text_items(str(tmp_path))
    before = json.loads(json.dumps(items))
    stills = os.path.join(str(tmp_path), "stills")
    assert qe.text_jobs(items) == [
        {"n": 1, "seed": 5, "prompt": "a grey studio portrait", "source": None, "sources": [],
         "stage_path": os.path.join(stills, "char_01.pending.png"), "output_path": os.path.join(stills, "char_01.png")},
        {"n": 2, "seed": 9, "prompt": "a harbour at dawn", "source": None, "sources": [],
         "stage_path": os.path.join(stills, "loc_02.pending.png"), "output_path": os.path.join(stills, "loc_02.png")}]
    assert items == before


def test_qclt3_run_text_jobs(tmp_path, monkeypatch):
    items = _text_items(str(tmp_path))
    log = os.path.join(str(tmp_path), "logs", "x.log")
    calls = []

    def recorder(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job"):
        calls.append(((model_id, loras, jobs, width, height, skill, work_dir), log_path))
        return [{"n": j["n"], "output_path": j["output_path"], "status": "ok", "seconds": 2.0} for j in jobs], None

    monkeypatch.setattr(qe, "run_jobs", recorder)
    report, failure = qe.run_text_jobs("qwen21-q4", UNC, items, 1024, 640, "location_qwen_text", log)
    assert calls == [(("qwen21-q4", UNC, qe.text_jobs(items), 1024, 640, "location_qwen_text",
                       os.path.join(str(tmp_path), "logs", "x")), log)]
    assert failure is None
    assert report == {"jobs": [{"output_path": item["output_path"], "status": "ok", "seconds": 2.0} for item in items]}
    monkeypatch.setattr(qe, "run_jobs", lambda *a, **k: (
        [{"n": 1, "output_path": "o.png", "status": "failed", "seconds": None}], "boom"))
    assert qe.run_text_jobs("qwen21-q4", UNC, items[:1], 1024, 640, "location_qwen_text", log) == (
        {"jobs": [{"output_path": "o.png", "status": "failed", "seconds": None}]}, "boom")
    monkeypatch.setattr(qe, "run_jobs", lambda *a, **k: pytest.fail("run_jobs ran for qwen2511-q4"))
    with pytest.raises(qe.Unavailable) as info:
        qe.run_text_jobs("qwen2511-q4", [], items, 1024, 640, "location_qwen_text", log)
    assert str(info.value) == NO_TEXT % "qwen2511-q4"


def test_qclt4_zero_reference_jobs_through_the_mflux_child(env):
    py, _snapshot, _lora = _mflux_ready(env)
    out = os.path.join(env["tmp"], "out")
    os.makedirs(out)
    items = [{"prompt": "view %d" % n, "seed": 20 + n, "output_path": os.path.join(out, "loc_%02d.png" % n)}
             for n in (1, 2, 3)]
    jobs = qe.text_jobs(items)
    assert qe.jobs_timeout(jobs) == 3600
    results, failure = qe.run_jobs("qwen21-q4", UNC, jobs, 1024, 640, "location_qwen_text",
                                   os.path.join(env["tmp"], "work"))
    assert failure is None and [r["status"] for r in results] == ["ok"] * 3
    (call,) = st.stub_calls(py)
    assert call["spec"]["jobs"] == [{"n": j["n"], "seed": j["seed"], "prompt": j["prompt"], "source": None,
                                     "sources": [], "output_path": j["stage_path"]} for j in jobs]
    assert env["calls"]["safety"] == [{"skill": "location_qwen_text", "prompt": j["prompt"], "size": (1024, 640)}
                                      for j in jobs]
    assert [os.path.isfile(item["output_path"]) for item in items] == [True] * 3


def test_qclt5_the_child_takes_zero_images(monkeypatch, tmp_path, capsys):
    import seed_edit_mflux_child as child
    monkeypatch.setattr(child, "exit_with_parent", lambda poll_s=2.0: None)
    monkeypatch.setattr(child.importlib.metadata, "version", lambda name: "0.24.0")
    record = st.child_fakes(monkeypatch)
    tmp = str(tmp_path)
    spec = {"family": "qwen21", "model_path": os.path.join(tmp, "model"), "lora_paths": [], "lora_scales": [],
            "width": 64, "height": 40, "steps": 40, "guidance": 1.0, "scheduler": "linear",
            "jobs": [{"n": 1, "seed": 5, "prompt": "a grey studio portrait", "source": None, "sources": [],
                      "output_path": os.path.join(tmp, "1.png")}]}
    path = os.path.join(tmp, "zero.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spec, f)
    assert child.main(["--spec", path]) == 0
    assert [kwargs["image_paths"] for _name, kwargs in record["generate"]] == [[]]
    assert os.path.isfile(os.path.join(tmp, "1.png"))
    capsys.readouterr()
````

- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_qwen_edit.py -k qclt 2>&1 | tail -1`

Expected: `4 failed, 1 passed, 12 deselected in ...` (QCLT1-QCLT4 fail on the missing `TEXT_TO_IMAGE_FAMILY` / `text_jobs`; QCLT5 already passes, because the child takes an empty `sources` list today: spec F1).

- [ ] **Step 3: The shared helpers (spec 2.1, 2.2).** 4 Edits.

b. Edit `qwen-agent-workspace/movie_ui_seedgen.py` (spec 2.1.1; at :97-98 before this edit). Old:

````python
DEFAULT_QWEN_MODEL = "qwen21-q4"
LEGACY_QWEN_MODEL = "qwen2511-q4"
````

New:

````python
DEFAULT_QWEN_MODEL = "qwen21-q4"
TEXT_TO_IMAGE_FAMILY = "qwen21"     # the only family that draws from text alone (character/location engine spec 2.1)
LEGACY_QWEN_MODEL = "qwen2511-q4"
````

c. Edit `qwen-agent-workspace/movie_ui_seedgen.py` (spec 2.1.2; at :268-273 before this edit). Old:

````python
def qwen_model(model_id):
    """Seed models SQ5: the QWEN_MODELS entry whose id is model_id, else None."""
    for entry in QWEN_MODELS:
        if entry["id"] == model_id:
            return entry
    return None
````

New:

````python
def qwen_model(model_id):
    """Seed models SQ5: the QWEN_MODELS entry whose id is model_id, else None."""
    for entry in QWEN_MODELS:
        if entry["id"] == model_id:
            return entry
    return None


def text_to_image_error(model_id):
    """None when registry model model_id can make a picture from text alone, with no reference image (a
    TEXT_TO_IMAGE_FAMILY model), else the refusal text
    (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, Section 2.1). model_id must be a
    registry ID."""
    if qwen_model(model_id)["family"] == TEXT_TO_IMAGE_FAMILY:
        return None
    ids = [m["id"] for m in QWEN_MODELS if m["family"] == TEXT_TO_IMAGE_FAMILY]
    return ("%s edits a source image and cannot make a picture from text alone; text-made stills need %s or %s"
            % (model_id, ", ".join(ids[:-1]), ids[-1]))
````

d. Edit `qwen-agent-workspace/qwen_edit.py` (the docstring, spec 2.2.1; at :13-16 before this edit). Old:

````python
memory floor grows by reference_gib for every image above two
(docs/superpowers/specs/2026-11-13-extra-reference-images-design.md).

Environment: SEED_EDIT_MFLUX_PYTHON (default ~/mflux-edit/.venv/bin/python), SEED_EDIT_QWENEDIT_SCRIPT
````

New:

````python
memory floor grows by reference_gib for every image above two
(docs/superpowers/specs/2026-11-13-extra-reference-images-design.md).

Text-to-image (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md): run_text_jobs runs
jobs with no reference image ("source" None, "sources" []) through the same mflux child, for the Qwen-Image-2.1
models only (movie_ui_seedgen.text_to_image_error); character_dataset and location_dataset call it for a
descriptor character's reference still and a text location's stills.

Environment: SEED_EDIT_MFLUX_PYTHON (default ~/mflux-edit/.venv/bin/python), SEED_EDIT_QWENEDIT_SCRIPT
````

e. Edit `qwen-agent-workspace/qwen_edit.py` (append after `run_jobs`, spec 2.2.2; at :646-649 before this edit). Old:

````python
    results = [{"n": job["n"], "output_path": job["output_path"],
                "status": done[job["n"]][0] if job["n"] in done else "failed",
                "seconds": done[job["n"]][1] if job["n"] in done else None} for job in jobs]
    return results, failure
````

New:

````python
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
````

- [ ] **Step 4: Run QCLT1-QCLT5 to see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_qwen_edit.py 2>&1 | tail -1`

Expected: `17 passed in ...` (QET11's import list is unchanged: `qwen_edit.py` gained no import).

- [ ] **Step 5: Write the failing Locations tests (QCLT6-QCLT15, Review Focus 3) and edit QET14 and QET15.** 5 Edits.

f. Edit `qwen-agent-workspace/tests/test_location_lib.py` (QET15, spec 6.5 C1; at :481-482 before this edit). Old:

````python
    assert _raises(ll.validate_location, dict(text_location, edit=EDIT)) == (
        "edit: only a photo location records an edit model")
````

New:

````python
    ll.validate_location(dict(text_location, edit=EDIT), name="harbour-street")
````

g. Edit `qwen-agent-workspace/tests/test_location_lib.py` (append QCLT6 at the end of the file; at :487-488 before this edit). Old:

````python
    for name in ("_OPTIONAL_KEYS", "_EDIT_KEYS", "_EDIT_MODEL_KEYS", "_EDIT_LORA_KEYS"):
        assert getattr(ll, name) == getattr(cl, name), name
````

New:

````python
    for name in ("_OPTIONAL_KEYS", "_EDIT_KEYS", "_EDIT_MODEL_KEYS", "_EDIT_LORA_KEYS"):
        assert getattr(ll, name) == getattr(cl, name), name


# --- QCLT6 (Qwen engine for character and location creation, spec 2.3): a text location's edit key -----------

def test_qclt6_a_text_location_records_its_qwen_engine(env):
    data = lt.harbour(env["locations"])
    ll.validate_location(dict(data, edit=EDIT), name="harbour-street")
    data["edit"] = json.loads(json.dumps(EDIT))
    ll.write_location(data)
    assert ll.load_location("harbour-street")["edit"] == EDIT
    for bad, text in _bad_edits():
        assert _raises(ll.validate_location, dict(data, edit=bad)) == "edit: " + text, bad
    del data["edit"]
    ll.validate_location(data, name="harbour-street")
````

h. Edit `qwen-agent-workspace/tests/test_location_dataset.py` (QET14's refusals, spec 6.5 C1; at :1875-1881 before this edit). Old:

````python
def test_qet14_the_options_need_a_photo_location(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch)
    photo_only = "Error: --qwen-model and --lora apply only to photo locations"
    for extra in ({"qwen_model": "qwen21-q4"}, {"lora": ["uncensored=1"]}):
        assert ld.create(_create_args(description=lt.HARBOUR_DESC, **extra)) == 2, extra
        assert _err_line(capsys) == photo_only
````

New:

````python
def test_qet14_the_options_need_a_photo_location(env, monkeypatch, tmp_path, capsys):
    fakes = _Fakes(monkeypatch)
    engine_kept = "Error: " + ld.ENGINE_KEPT % "harbour-street"
    for extra, text in (({"lora": ["uncensored=1"]}, "Error: --lora needs --qwen-model"),
                        ({"qwen_model": "qwen2511-q4"}, "Error: " + NO_TEXT % "qwen2511-q4")):
        assert ld.create(_create_args(description=lt.HARBOUR_DESC, **extra)) == 2, extra
        assert _err_line(capsys) == text
````

i. Edit `qwen-agent-workspace/tests/test_location_dataset.py` (QET14's regenerate refusal; at :1889-1890 before this edit). Old:

````python
    assert ld.create(_create_args(regenerate=True, qwen_model="qwen21-q4")) == 2
    assert _err_line(capsys) == photo_only
````

New:

````python
    assert ld.create(_create_args(regenerate=True, qwen_model="qwen21-q4")) == 2
    assert _err_line(capsys) == engine_kept
````

j. Edit `qwen-agent-workspace/tests/test_location_dataset.py` (append the fake and the new tests at the end of the file; at :1955-1956 before this edit). Old:

````python
    assert _record(env, "old-mill")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [line for line in capsys.readouterr().out.splitlines() if line.startswith("edit model:")] == []
````

New:

````python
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
````

k. Edit `qwen-agent-workspace/tests/test_location_tool.py` (append QCLT15 at the end of the file; at :511-512 before this edit). Old:

````python
    args = tool.build_parser().parse_args(["create", "old-mill"])
    assert (args.qwen_model, args.lora) == (None, None)
````

New:

````python
    args = tool.build_parser().parse_args(["create", "old-mill"])
    assert (args.qwen_model, args.lora) == (None, None)


# --- QCLT15 (Qwen engine for character and location creation, spec 2.5): the help and the docstring ----------

def test_qclt15_the_qwen_text_help(env):
    create = _subprocess(["create", "--help"])
    assert create.returncode == 0
    text = " ".join(create.stdout.split())
    assert ("text locations: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the 24 stills instead "
            "of Z-Image") in text
    doc = " ".join(tool.__doc__.split())
    assert "text stills stay Z-Image" not in doc
    assert ("Without --photo the 24 stills are drawn from --description by Z-Image, or, with --qwen-model (a "
            "Qwen-Image-2.1 model: qwen21-q4, qwen21-q8 or qwen21-bf16), by Qwen-Image-2.1 text-to-image; "
            "--regenerate keeps the engine a location was created with.") in doc
````

- [ ] **Step 6: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_lib.py tests/test_location_dataset.py tests/test_location_tool.py -k "qclt or qcl_review or qet14 or qet15" 2>&1 | tail -1`

Expected: `12 failed, 1 passed, 85 deselected in ...` (QCLT11 already passes: it pins today's Z-Image behaviour).

- [ ] **Step 7: `location_lib.py` (spec 2.3).** 2 Edits.

l. Edit `qwen-agent-workspace/location_lib.py` (the docstring, spec 2.3.2; at :3-5 before this edit). Old:

````python
Stdlib only. This module is the single owner of the location.json schema (schema_version 1, with
the optional edit key of docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md), of the
location name, description and trigger rules, of resolving pinned locations (--location NAME)
````

New:

````python
Stdlib only. This module is the single owner of the location.json schema (schema_version 1, with
the optional edit key of docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md: on a photo
location its photo-edit model, on a text location the Qwen-Image-2.1 model that draws its stills,
docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md), of the
location name, description and trigger rules, of resolving pinned locations (--location NAME)
````

m. Edit `qwen-agent-workspace/location_lib.py` (the `edit` rule, spec 2.3.1; at :312-317 before this edit). Old:

````python
    if "edit" in data:
        if data["source"] != "photos":
            raise LocationError("edit: only a photo location records an edit model")
        problem = _edit_problem(data["edit"])
````

New:

````python
    if "edit" in data:
        problem = _edit_problem(data["edit"])
````

- [ ] **Step 8: `location_dataset.py` (spec 2.4).** 12 Edits.

n. Edit `qwen-agent-workspace/location_dataset.py` (the docstring's text mode, spec 2.4.8; at :5-6 before this edit). Old:

````python
A location's dataset is 24 people-free 1024x640 stills: 24 Z-Image text2img stills of the
description (text mode), or the user's photos plus Qwen edits (the registry model of
````

New:

````python
A location's dataset is 24 people-free 1024x640 stills: 24 text-to-image stills of the
description (text mode: Z-Image, or Qwen-Image-2.1 when the location was created with --qwen-model,
its location.json edit key; docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md),
or the user's photos plus Qwen edits (the registry model of
````

o. Edit `qwen-agent-workspace/location_dataset.py` (the docstring's child processes, spec 2.4.8; at :14-17 before this edit). Old:

````python
Top-level imports are stdlib, PIL, psutil, character_dataset, location_lib and qwen_edit. All
image work runs in character_dataset's own child processes (run_zimage_child, run_edit_child),
so character_dataset.busy_process's markers cover location work. Every gate, VLM call and child
is called through the character_dataset module, so a test fake there applies here too.
````

New:

````python
Top-level imports are stdlib, PIL, psutil, character_dataset, location_lib and qwen_edit. All
image work runs in character_dataset's own child processes (run_zimage_child, run_edit_child),
so character_dataset.busy_process's markers cover location work; a text location's Qwen stills
run through qwen_edit.run_text_jobs (seed_edit_mflux_child.py, which busy_process also sees). Every
gate, VLM call and child is called through the character_dataset module, so a test fake there
applies here too.
````

p. Edit `qwen-agent-workspace/location_dataset.py` (the constants, spec 2.4.1; at :249-251 before this edit). Old:

````python
BLOCKED = "blocked by the content screen"
PHOTO_ONLY = "--qwen-model and --lora apply only to photo locations"
FORCE_HINT = " (pass --force to keep it)"
````

New:

````python
BLOCKED = "blocked by the content screen"
ENGINE_KEPT = ("--qwen-model and --lora apply only to photo locations and to text locations created with "
               "--qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a location was "
               "created with")
TEXT_SKILL = "location_qwen_text"      # content_safety's skill label of the Qwen text-to-image stills (engine spec 2.4)
FORCE_HINT = " (pass --force to keep it)"
````

q. Edit `qwen-agent-workspace/location_dataset.py` (`_child_spec`, spec 2.4.2; at :480-487 before this edit). Old:

````python
def _child_spec(data, loc_dir, entries):
    """("generate", spec), ("edit", spec) or (None, None) for the image jobs of entries."""
    if not entries:
        return None, None
    if data["source"] == "text":
        jobs = [{"prompt": e["prompt"], "output_path": still_path(loc_dir, e["n"]),
                 "seed": e["seed"], "width": WIDTH, "height": HEIGHT} for e in entries]
        return "generate", {"jobs": jobs, "loras": None}
````

New:

````python
def _child_spec(data, loc_dir, entries):
    """("generate", spec), ("qwen-text", spec), ("edit", spec) or (None, None) for the image jobs of entries."""
    if not entries:
        return None, None
    if data["source"] == "text":
        jobs = [{"prompt": e["prompt"], "output_path": still_path(loc_dir, e["n"]),
                 "seed": e["seed"], "width": WIDTH, "height": HEIGHT} for e in entries]
        if "edit" not in data:
            return "generate", {"jobs": jobs, "loras": None}
        edit_model, edit_loras = qwen_edit.selection_of(data["edit"])
        return "qwen-text", {"jobs": jobs, "skill": TEXT_SKILL,
                             "edit": {"qwen_model": edit_model, "loras": edit_loras}}
````

r. Edit `qwen-agent-workspace/location_dataset.py` (`_render` and the new `_run_qwen_text`, spec 2.4.3-2.4.4; at :504-512 before this edit). Old:

````python
    if child == "generate":
        _with_story_server_stopped(character_dataset.GENERATE_MIN_AVAIL_GIB, lambda: (
            character_dataset.run_zimage_child(spec, loc_dir, step)))
    else:
        _with_story_server_stopped(qwen_edit.memory_floor(spec["edit"]["qwen_model"]), lambda: (
            character_dataset.run_edit_child(spec, loc_dir, step)))


def _check_entry(data, loc_dir, entry, force):
````

New:

````python
    if child == "generate":
        _with_story_server_stopped(character_dataset.GENERATE_MIN_AVAIL_GIB, lambda: (
            character_dataset.run_zimage_child(spec, loc_dir, step)))
    elif child == "qwen-text":
        _with_story_server_stopped(qwen_edit.memory_floor(spec["edit"]["qwen_model"]), lambda: (
            _run_qwen_text(spec, loc_dir, step)))
    else:
        _with_story_server_stopped(qwen_edit.memory_floor(spec["edit"]["qwen_model"]), lambda: (
            character_dataset.run_edit_child(spec, loc_dir, step)))


def _run_qwen_text(spec, loc_dir, step):
    """One round's Qwen-Image-2.1 text-to-image stills (engine spec 2.4): spec's jobs through
    qwen_edit.run_text_jobs, logged to logs/<stamp>-<step>.log and screened as TEXT_SKILL; returns the
    run_edit_child report shape. A failure or an unavailable selection raises DatasetError."""
    log = character_dataset.step_log_path(loc_dir, step)
    edit = spec["edit"]
    print("Running: %s text-to-image of %d stills; log: %s"
          % (qwen_edit.label(edit["qwen_model"]), len(spec["jobs"]), log), flush=True)
    try:
        report, failure = qwen_edit.run_text_jobs(edit["qwen_model"], edit["loras"], spec["jobs"],
                                                  spec["jobs"][0]["width"], spec["jobs"][0]["height"],
                                                  spec["skill"], log)
    except qwen_edit.Unavailable as e:
        raise DatasetError(str(e))
    if failure is not None:
        error = DatasetError("%s; log: %s" % (failure, log))
        error.log_path = log
        raise error
    return report


def _check_entry(data, loc_dir, entry, force):
````

s. Edit `qwen-agent-workspace/location_dataset.py` (`_record`, spec 2.4.5; at :589-594 before this edit). Old:

````python
                "reference": "source photo" if photo_mode else None,
                "generator": ("Z-Image" if not photo_mode
                              else qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                              if child == "edit" else "photos only")}
    if child == "edit":
        manifest["edit"] = data["edit"]
````

New:

````python
                "reference": "source photo" if photo_mode else None,
                "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                              if child in ("edit", "qwen-text")
                              else "Z-Image" if not photo_mode else "photos only")}
    if child in ("edit", "qwen-text"):
        manifest["edit"] = data["edit"]
````

t. Edit `qwen-agent-workspace/location_dataset.py` (`create`'s selection, spec 2.4.6; at :845-853 before this edit). Old:

````python
    qwen_model, lora = getattr(args, "qwen_model", None), getattr(args, "lora", None)
    if not photos and (qwen_model is not None or lora is not None):
        return _error(PHOTO_ONLY)
    edit_model = edit_loras = None
    if photos:
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(qwen_model, lora)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
    seed = args.seed if args.seed is not None else 0
````

New:

````python
    qwen_model, lora = getattr(args, "qwen_model", None), getattr(args, "lora", None)
    qwen_text = not photos and (qwen_model is not None or lora is not None)
    edit_model = edit_loras = None
    if photos or qwen_text:
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(qwen_model, lora)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
    if qwen_text:
        problem = qwen_edit.text_to_image_problem(edit_model)
        if problem:
            return _error(problem)
    seed = args.seed if args.seed is not None else 0
````

u. Edit `qwen-agent-workspace/location_dataset.py` (`create`'s editor check, spec 2.4.6; at :870-873 before this edit). Old:

````python
    if photos and len(photos) < location_lib.TOTAL_STILLS:
        problem = _edit_models_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

New:

````python
    if photos and len(photos) < location_lib.TOTAL_STILLS:
        problem = _edit_models_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
    elif qwen_text:
        problem = character_dataset.edit_selection_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

v. Edit `qwen-agent-workspace/location_dataset.py` (`create`'s record and print, spec 2.4.6; at :912-917 before this edit). Old:

````python
        if photos:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        location_lib.write_location(data)
        if photos and len(photos) < location_lib.TOTAL_STILLS:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        return build_dataset(data, args.force)
````

New:

````python
        if photos or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        location_lib.write_location(data)
        if photos and len(photos) < location_lib.TOTAL_STILLS:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        elif qwen_text:
            print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        return build_dataset(data, args.force)
````

w. Edit `qwen-agent-workspace/location_dataset.py` (`_regenerate`'s selection, spec 2.4.7; at :932-940 before this edit). Old:

````python
    qwen_model, lora = getattr(args, "qwen_model", None), getattr(args, "lora", None)
    if data["source"] != "photos" and (qwen_model is not None or lora is not None):
        return _error(PHOTO_ONLY)
    edit_model = edit_loras = None
    if data["source"] == "photos":
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(qwen_model, lora)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
````

New:

````python
    qwen_model, lora = getattr(args, "qwen_model", None), getattr(args, "lora", None)
    qwen_text = data["source"] == "text" and "edit" in data
    if data["source"] == "text" and not qwen_text and (qwen_model is not None or lora is not None):
        return _error(ENGINE_KEPT % name)
    edit_model = edit_loras = None
    if data["source"] == "photos" or qwen_text:
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(qwen_model, lora)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
    if qwen_text:
        problem = qwen_edit.text_to_image_problem(edit_model)
        if problem:
            return _error(problem)
````

x. Edit `qwen-agent-workspace/location_dataset.py` (`_regenerate`'s editor check, spec 2.4.7; at :960-963 before this edit). Old:

````python
    if data["source"] == "photos" and len(data["photos"]) < location_lib.TOTAL_STILLS:
        problem = _edit_models_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

New:

````python
    if data["source"] == "photos" and len(data["photos"]) < location_lib.TOTAL_STILLS:
        problem = _edit_models_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
    elif qwen_text:
        problem = character_dataset.edit_selection_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

y. Edit `qwen-agent-workspace/location_dataset.py` (`_regenerate`'s record and print under the lock, spec 2.4.7; at :993-1001 before this edit). Old:

````python
        if data["source"] == "photos":
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        data["status"], data["dataset"] = "dataset", None
        location_lib.write_location(data)
        print("seed: %d -> %d" % (old_seed, new_seed) if new_seed != old_seed
              else "seed: %d (unchanged)" % old_seed)
        if data["source"] == "photos" and len(data["photos"]) < location_lib.TOTAL_STILLS:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
````

New:

````python
        if data["source"] == "photos" or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        data["status"], data["dataset"] = "dataset", None
        location_lib.write_location(data)
        print("seed: %d -> %d" % (old_seed, new_seed) if new_seed != old_seed
              else "seed: %d (unchanged)" % old_seed)
        if data["source"] == "photos" and len(data["photos"]) < location_lib.TOTAL_STILLS:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        elif qwen_text:
            print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
````

- [ ] **Step 9: `bin/location` (spec 2.5).** 2 Edits.

z. Edit `qwen-agent-workspace/bin/location` (the docstring, spec 2.5.1; at :14-19 before this edit). Old:

````python
Without --photo the 24 stills are drawn from --description by Z-Image. With --photo (1-24 photos)
the stills are the photos plus Qwen-Image-Edit-2511 edits of them that re-shoot the place from a
new viewpoint at a new time of day, weather or season; edits can only guess at what the photos
do not show, so 3-5 photos taken from different spots are recommended; without --description the vision model drafts one from the first
5 photos. Photo edits (and their top-up rounds) use the Qwen edit model of --qwen-model (default
qwen21-q4 with the uncensored LoRA); text stills stay Z-Image. train trains the video LoRA
````

New:

````python
Without --photo the 24 stills are drawn from --description by Z-Image, or, with --qwen-model (a
Qwen-Image-2.1 model: qwen21-q4, qwen21-q8 or qwen21-bf16), by Qwen-Image-2.1 text-to-image;
--regenerate keeps the engine a location was created with. With --photo (1-24 photos)
the stills are the photos plus Qwen-Image-Edit-2511 edits of them that re-shoot the place from a
new viewpoint at a new time of day, weather or season; edits can only guess at what the photos
do not show, so 3-5 photos taken from different spots are recommended; without --description the vision model drafts one from the first
5 photos. Photo edits (and their top-up rounds) use the Qwen edit model of --qwen-model (default
qwen21-q4 with the uncensored LoRA). train trains the video LoRA
````

aa. Edit `qwen-agent-workspace/bin/location` (the `--qwen-model` help, spec 2.5.2; at :75-77 before this edit). Old:

````python
    p.add_argument("--qwen-model", dest="qwen_model", default=None, metavar="ID",
                   help="photo locations: the Qwen edit model of the edits (qwen21-q4, qwen21-q8, qwen21-bf16, "
                        "qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs)")
````

New:

````python
    p.add_argument("--qwen-model", dest="qwen_model", default=None, metavar="ID",
                   help="photo locations: the Qwen edit model of the edits (qwen21-q4, qwen21-q8, qwen21-bf16, "
                        "qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs); text locations: a "
                        "Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the 24 stills instead of "
                        "Z-Image")
````

- [ ] **Step 10: Run the new tests to see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_lib.py tests/test_location_dataset.py tests/test_location_tool.py -k "qclt or qcl_review or qet14 or qet15" 2>&1 | tail -1 && /usr/bin/python3 -m py_compile movie_ui_seedgen.py qwen_edit.py location_lib.py location_dataset.py bin/location && echo py39 ok && ls -l bin/location | cut -c1-10`

Expected: `13 passed, 85 deselected, ... in ...`; `py39 ok`; `-rwxr-xr-x`.

- [ ] **Step 11: Verify Task 1.** About 3 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_qwen_edit.py tests/test_location_lib.py tests/test_location_dataset.py tests/test_location_tool.py tests/test_location_golden.py tests/test_movie_ui_seedgen.py tests/test_movie_ui_builder.py tests/test_movie_ui_seed_loras.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git status --short -- .
```

Expected: `243 passed, ... in ...` and no `FAILED` line (`test_mut26` and `test_cl_t34` stay green: R2); ` M bin/location`, ` M location_dataset.py`, ` M location_lib.py`, ` M movie_ui_seedgen.py`, ` M qwen_edit.py`, ` M tests/test_location_dataset.py`, ` M tests/test_location_lib.py`, ` M tests/test_location_tool.py`, ` M tests/test_qwen_edit.py`. Any failure is a stop-and-report.

- [ ] **Step 12: Commit C1.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git add movie_ui_seedgen.py qwen_edit.py location_lib.py location_dataset.py bin/location tests/test_qwen_edit.py tests/test_location_lib.py tests/test_location_dataset.py tests/test_location_tool.py && git diff --cached --name-only | wc -l && git commit -m "locations: a text location can be drawn by Qwen-Image-2.1 text to image (--qwen-model), with the shared text-to-image helpers (qwen engine for characters and locations C1)" -m "movie_ui_seedgen.text_to_image_error, qwen_edit.text_jobs / run_text_jobs, the relaxed location.json edit rule, the qwen-text child kind of location_dataset, and bin/location's help; spec docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, Sections 2.1-2.5." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `9`, one commit, and its sha.

---

### Task 2: Characters (commit C2; spec 2.6-2.8, 6.3, 6.5 C2; QCLT16-QCLT27; Review Focus 1, 2 and 5; R2, R6, R7, R9)

**Files:**
- Modify `qwen-agent-workspace/character_lib.py` (a `PIPELINE_FILES` member): the relaxed `edit` rule.
- Modify `qwen-agent-workspace/character_dataset.py` (a `PIPELINE_FILES` member): the docstring; `REFERENCE_ATTEMPTS`, `TEXT_SKILL`, `reference_seed`, `reference_prompt`, `_with_story_server_stopped`, `_qwen_reference` (after `_dataset_plan`); `_generate_edits`' `source` parameter; `_build_dataset`'s Qwen path; `ENGINE_KEPT` and `TWO_SOURCE_QWEN` (replacing `SEED_ONLY`); `create`'s rules; `run_text_child` (after `_run_registry_edit`).
- Modify `qwen-agent-workspace/bin/character` (mode 100755, a `PIPELINE_FILES` member): the docstring (three places) and the `--qwen-model` help.
- Test: `qwen-agent-workspace/tests/test_character_lib.py` (QET23 edit and QCLT16), `qwen-agent-workspace/tests/test_character_tool.py` (one import line, the QET21 edit, QCLT17-QCLT27 and Review Focus 1, 2, 5).
- Pinned files touched: `character_lib.py`, `character_dataset.py`, `bin/character`. At C2 `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fails by design; Task 3 re-pins it immediately (R2).

**Interfaces:**
- Consumes (Task 1): `qwen_edit.run_text_jobs(model_id, loras, items, width, height, skill, log_path) -> (report, failure)`, `qwen_edit.text_to_image_problem(model_id)`; for the tests `test_location_dataset._FakeRunJobs(monkeypatch, events=None, blocked=(), failure_at=None, fakes=None, raise_at=None)` and `test_location_dataset.QWEN_FAILURE`.
- Consumes (existing `character_dataset`): `VARIANTS`, `gen_prompt(shot, pose, setting, descriptor)`, `edit_plan()`, `score_still(ref, cand) -> (check, unparseable)`, `story_server`, `restore_story_server`, `wait_for_avail`, `wait_for_vlm`, `AVAIL_WAIT_S`, `VLM_WAIT_S`, `VLM_SERVE_MODE`, `GENERATE_MIN_AVAIL_GIB`, `step_log_path`, `run_edit_child` / `_run_registry_edit`, `run_zimage_child`, `two_source_enabled()`, `SEED_MAX`, `character_lib.MIN_SCORE`.
- Produces: `character_dataset.REFERENCE_ATTEMPTS == 3`, `TEXT_SKILL == "character_qwen_text"`, `reference_seed(seed, attempt) -> int`, `reference_prompt(descriptor) -> str`, `_with_story_server_stopped(min_gib, work)`, `_qwen_reference(data, char_dir, stills_dir, json_path) -> [attempt records]`, `run_text_child(spec, char_dir, step) -> report`, `_generate_edits(data, plan, char_dir, stills_dir, review, source)`, `ENGINE_KEPT` (one `%s`), `TWO_SOURCE_QWEN`; manifest key `reference_attempts`. `SEED_ONLY` no longer exists.

- [ ] **Step 1: Write the failing tests and edit QET21 and QET23.** 4 Edits.

a. Edit `qwen-agent-workspace/tests/test_character_lib.py` (QET23, spec 6.5 C2, and QCLT16 appended at the end of the file; at :605-609 before this edit). Old:

````python
    descriptor = dict(data, source={"type": "descriptor"})
    assert _raises(character_lib.validate_character, descriptor) == (
        "edit: only a seed-image character records an edit model")
    del descriptor["edit"]
    character_lib.validate_character(descriptor, name="kyra")
````

New:

````python
    descriptor = dict(data, source={"type": "descriptor"})
    character_lib.validate_character(descriptor, name="kyra")
    del descriptor["edit"]
    character_lib.validate_character(descriptor, name="kyra")


# --- QCLT16 (Qwen engine for character and location creation, spec 2.6): a descriptor character's edit key ---

def test_qclt16_a_descriptor_character_records_its_qwen_engine(lib_dir):
    data = make_character(lib_dir, status="untrained")
    descriptor = dict(data, source={"type": "descriptor"}, edit=copy.deepcopy(EDIT))
    character_lib.validate_character(descriptor, name="kyra")
    character_lib.write_character(descriptor)
    assert character_lib.load_character("kyra")["edit"] == EDIT
    for bad, text in _bad_edits():
        assert _raises(character_lib.validate_character, dict(descriptor, edit=bad)) == "edit: " + text, bad
    del descriptor["edit"]
    character_lib.validate_character(descriptor, name="kyra")
````

b. Edit `qwen-agent-workspace/tests/test_character_tool.py` (the shared fake from Task 1, R7; at :24-25 before this edit). Old:

````python
import character_lib  # noqa: E402
import qwen_edit  # noqa: E402
````

New:

````python
import character_lib  # noqa: E402
import qwen_edit  # noqa: E402
from test_location_dataset import QWEN_FAILURE, _FakeRunJobs  # noqa: E402
````

c. Edit `qwen-agent-workspace/tests/test_character_tool.py` (QET21, spec 6.5 C2; at :898-913 before this edit). Old:

````python
    _Fakes(monkeypatch, scores=[9] * 24)
    seed_only = "Error: --qwen-model and --lora apply only to seed-image characters\n"
    for extra in (("--qwen-model", "qwen21-q4"), ("--lora", "uncensored=1")):
        assert tool.main(_ronin_create(*extra)) == 2, extra
        assert capsys.readouterr().err == seed_only
    assert not os.path.exists(os.path.join(lib_dir, "ronin"))
    path = _ronin_dataset(lib_dir, monkeypatch, seed=9)
    capsys.readouterr()
    before = open(path).read()
    _Fakes(monkeypatch)
    assert tool.main(["create", "ronin", "--regenerate", "--qwen-model", "qwen21-q4"]) == 2
    assert capsys.readouterr().err == seed_only and open(path).read() == before
````

New:

````python
    _Fakes(monkeypatch, scores=[9] * 24)
    for extra, text in ((("--lora", "uncensored=1"), "Error: --lora needs --qwen-model\n"),
                        (("--qwen-model", "qwen2511-q4"), "Error: %s\n" % (NO_TEXT % "qwen2511-q4"))):
        assert tool.main(_ronin_create(*extra)) == 2, extra
        assert capsys.readouterr().err == text
    assert not os.path.exists(os.path.join(lib_dir, "ronin"))
    path = _ronin_dataset(lib_dir, monkeypatch, seed=9)
    capsys.readouterr()
    before = open(path).read()
    _Fakes(monkeypatch)
    assert tool.main(["create", "ronin", "--regenerate", "--qwen-model", "qwen21-q4"]) == 2
    assert capsys.readouterr().err == "Error: %s\n" % (CHARACTER_KEPT % "ronin") and open(path).read() == before
````

d. Edit `qwen-agent-workspace/tests/test_character_tool.py` (append the new tests at the end of the file; at :943-946 before this edit). Old:

````python
    _Fakes(monkeypatch, scores=[9] * 25)
    assert tool.main(["create", "kyra", "--regenerate", "--no-review"]) == 0
    assert "seed: 1 (unchanged)" in capsys.readouterr().out.splitlines()
    assert character_lib.load_character("kyra")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
````

New:

````python
    _Fakes(monkeypatch, scores=[9] * 25)
    assert tool.main(["create", "kyra", "--regenerate", "--no-review"]) == 0
    assert "seed: 1 (unchanged)" in capsys.readouterr().out.splitlines()
    assert character_lib.load_character("kyra")["edit"] == qwen_edit.settings("qwen21-q4", UNC)


# --- Qwen engine for character and location creation (docs/superpowers/specs/2026-11-28-qwen-character-location-
# engine-design.md, Section 6.3: QCLT17-QCLT27, and the plan's Review Focus 1, 2 and 5) --------------------------

_REAL_RUN_EDIT_CHILD = character_dataset.run_edit_child
NO_TEXT = ("%s edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, "
           "qwen21-q8 or qwen21-bf16")
CHARACTER_KEPT = ("--qwen-model and --lora apply only to seed-image characters and to descriptor characters created "
                  "with --qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a character was "
                  "created with")
TWO_SOURCE_QWEN = ("CHARACTER_TWO_SOURCE is set, but the two-source dataset is Z-Image only and cannot use the Qwen "
                   "engine; unset CHARACTER_TWO_SOURCE, or create the character without --qwen-model")


def _no_zimage(*args):
    pytest.fail("the Z-Image child ran")


def _qwen_fakes(monkeypatch, scores, answers=None, **run_kw):
    """Spec 6's character Qwen setup: _Fakes(scores=scores); the real run_edit_child, so the 23 edits reach the fake
    run_jobs through _run_registry_edit; a Z-Image child that fails the test; image_data_url naming each image
    ("file:<path>"); and a vlm_call wrapper that appends "check" to fakes.server_calls and the call's image urls to
    fakes.images, then answers answers[k] for the k-th VLM call (1-based; a string is returned, an exception raised)
    or delegates to the _Fakes VLM. Returns (fakes, _FakeRunJobs(events=fakes.server_calls, **run_kw))."""
    fakes = _Fakes(monkeypatch, scores=scores)
    fakes.images = []
    answers = dict(answers or {})
    inner = character_dataset.vlm_call

    def _vlm(content_parts, max_tokens=600):
        fakes.server_calls.append("check")
        fakes.images.append([p["image_url"]["url"] for p in content_parts if p["type"] == "image_url"])
        answer = answers.get(len(fakes.images))
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        return inner(content_parts, max_tokens)

    monkeypatch.setattr(character_dataset, "vlm_call", _vlm)
    monkeypatch.setattr(character_dataset, "run_edit_child", _REAL_RUN_EDIT_CHILD)
    monkeypatch.setattr(character_dataset, "run_zimage_child", _no_zimage)
    monkeypatch.setattr(character_dataset, "image_data_url", lambda path, max_side=768: "file:" + path)
    return fakes, _FakeRunJobs(monkeypatch, events=fakes.server_calls, **run_kw)


def _monk_create(*extra):
    return ["create", "monk", "--phrase", "the old monk", "--descriptor", RONIN_DESCRIPTOR, "--class", "man"] + list(
        extra)


def _manifest(lib_dir, name="ronin"):
    with open(os.path.join(lib_dir, name, "dataset", "manifest.json")) as f:
        return json.load(f)


def _unparseable():
    """Spec QCLT19's reason for three "no json" replies: "unparseable: " + the validator's error."""
    try:
        character_dataset.validate_check(character_dataset.extract_json("no json"))
    except ValueError as e:
        return "unparseable: %s" % e
    raise AssertionError("no json parsed")


# --- QCLT17 (QCLK2, QCLK5): a Qwen descriptor create ------------------------------------------------------------

def test_qclt17_a_qwen_descriptor_create(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    floors = _floors(monkeypatch)
    assert tool.main(_ronin_create("--seed", "5", "--qwen-model", "qwen21-q4", "--lora", "uncensored=1")) == 0
    dataset = os.path.join(lib_dir, "ronin", "dataset")
    stills = os.path.join(dataset, "stills")
    char_01 = os.path.join(stills, "char_01.png")
    reference, edits = run.calls
    assert (reference["model_id"], reference["loras"], reference["width"], reference["height"],
            reference["skill"]) == ("qwen21-q4", UNC, 1024, 640, "character_qwen_text")
    assert reference["jobs"] == [{"n": 1, "seed": 5, "prompt": character_dataset.reference_prompt(RONIN_DESCRIPTOR),
                                  "source": None, "sources": [],
                                  "stage_path": os.path.join(stills, "char_01.pending.png"), "output_path": char_01}]
    plan = [e for e in character_dataset.edit_plan() if e["n"] != 1]
    assert (edits["model_id"], edits["loras"], edits["skill"]) == ("qwen21-q4", UNC, "character_edit")
    assert edits["jobs"] == [{"n": i, "seed": 5, "prompt": e["prompt"], "source": char_01,
                              "stage_path": os.path.join(stills, "char_%02d.pending.png" % e["n"]),
                              "output_path": os.path.join(stills, "char_%02d.png" % e["n"])}
                             for i, e in enumerate(plan, start=1)]
    assert fakes.server_calls == (["stop", "qwen:1", "restore-wait", "check", "stop", "qwen:23", "restore-wait"]
                                  + ["check"] * 24)
    assert floors == [20.0, 20.0]
    assert fakes.images[0] == ["file:" + char_01] * 2
    assert fakes.images[1:] == [["file:" + char_01, "file:" + os.path.join(stills, "char_%02d.png" % n)]
                                for n in range(1, 25)]
    data = character_lib.load_character("ronin")
    assert data["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert (data["dataset"]["reference"], data["dataset"]["total"], data["dataset"]["kept"], data["status"]) == (
        "char_01", 24, 24, "untrained")
    assert sorted(os.listdir(stills)) == ["char_%02d.png" % n for n in range(1, 25)]
    for n in range(1, 25):
        with Image.open(os.path.join(stills, "char_%02d.png" % n)) as img:
            assert img.size == (1024, 640)
    assert (len(os.listdir(os.path.join(dataset, "captions"))), len(os.listdir(os.path.join(dataset, "videos")))) == (
        24, 24)
    manifest = _manifest(lib_dir)
    text = qwen_edit.generator_text("qwen21-q4", UNC)
    assert (manifest["generator"], manifest["reference"], manifest["seed_image"]) == (text, "char_01", None)
    keys = list(manifest)
    assert keys[keys.index("generator") + 1:] == ["edit", "reference_attempts", "items"]
    assert manifest["edit"] == data["edit"]
    assert manifest["reference_attempts"] == [{"attempt": 1, "seed": 5, "identity_score": 9, "kept": True,
                                               "reason": None}]
    assert [item["gen_prompt"] for item in manifest["items"]] == (
        [character_dataset.reference_prompt(RONIN_DESCRIPTOR)]
        + [character_dataset.edit_prompt(*character_dataset.VARIANTS[n - 1]) for n in range(2, 25)])
    out = capsys.readouterr().out.splitlines()
    for line in ("image engine: %s" % text, "=== reference: char_01 attempt 1 of 3 (Qwen text-to-image, seed 5) ===",
                 "reference char_01 attempt 1 of 3: kept (score 9)", "=== edit: 23 stills ===",
                 "Running: Qwen-Image-2.1 q4 text-to-image of 1 stills; log: %s" % reference["log_path"]):
        assert line in out, line
    assert not os.path.exists(os.path.join(lib_dir, "ronin", "seed.png"))


# --- QCLT18 (QCLK4): a blocked reference is retried with a derived seed ----------------------------------------

def test_qclt18_a_blocked_reference_is_retried(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25, blocked={(1, 1)})
    assert tool.main(_ronin_create("--seed", "5", "--qwen-model", "qwen21-q4")) == 0
    seed2 = int(hashlib.sha256(b"character-reference:5:2").hexdigest()[:8], 16) & 2147483647
    assert [[j["seed"] for j in c["jobs"]] for c in run.calls[:2]] == [[5], [seed2]]
    assert run.calls[0]["work_dir"].endswith("-reference") and run.calls[1]["work_dir"].endswith("-reference-2")
    assert len(run.calls) == 3 and len(run.calls[2]["jobs"]) == 23
    assert set(j["seed"] for j in run.calls[2]["jobs"]) == {5}         # the edits keep the character seed (Q4)
    assert fakes.server_calls[:9] == ["stop", "qwen:1", "restore-wait", "stop", "qwen:1", "restore-wait", "check",
                                      "stop", "qwen:23"]
    assert _manifest(lib_dir)["reference_attempts"] == [
        {"attempt": 1, "seed": 5, "identity_score": None, "kept": False, "reason": "blocked by the content screen"},
        {"attempt": 2, "seed": seed2, "identity_score": 9, "kept": True, "reason": None}]
    out = capsys.readouterr().out.splitlines()
    assert "reference char_01 attempt 1 of 3: dropped (blocked by the content screen)" in out
    assert "=== reference: char_01 attempt 2 of 3 (Qwen text-to-image, seed %d) ===" % seed2 in out


# --- QCLT19: a low or unparseable reference score is retried -------------------------------------------------

def test_qclt19_a_low_or_unparseable_reference_is_retried(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [5, 8] + [9] * 24)
    assert tool.main(_ronin_create("--seed", "5", "--qwen-model", "qwen21-q4")) == 0
    assert [[j["seed"] for j in c["jobs"]] for c in run.calls[:2]] == [[5], [character_dataset.reference_seed(5, 2)]]
    assert run.calls[1]["existed"] == [False]
    assert [(a["identity_score"], a["reason"]) for a in _manifest(lib_dir)["reference_attempts"]] == [
        (5, "score 5"), (8, None)]
    assert "reference char_01 attempt 1 of 3: dropped (score 5)" in capsys.readouterr().out.splitlines()
    fakes, run = _qwen_fakes(monkeypatch, [8] + [9] * 24, answers={1: "no json", 2: "no json", 3: "no json"})
    assert tool.main(_monk_create("--qwen-model", "qwen21-q4")) == 0
    assert [(a["identity_score"], a["reason"]) for a in _manifest(lib_dir, "monk")["reference_attempts"]] == [
        (0, _unparseable()), (8, None)]


# --- QCLT20 (QCLK4): three failed references abort --------------------------------------------------------------

def test_qclt20_three_failed_references_abort(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [4], answers={2: "no json", 3: "no json", 4: "no json"}, blocked={(1, 1)})
    assert tool.main(_ronin_create("--seed", "5", "--qwen-model", "qwen21-q4")) == 1
    path = os.path.join(lib_dir, "ronin", "character.json")
    assert capsys.readouterr().err == (
        "Error: the reference still char_01 failed all 3 Qwen attempts (attempt 1: blocked by the content screen; "
        "attempt 2: score 4; attempt 3: %s); edit the descriptor in %s and run bin/character create ronin "
        "--regenerate (add --new-seed for new seeds)\n" % (_unparseable(), path))
    assert [len(c["jobs"]) for c in run.calls] == [1, 1, 1]
    assert fakes.server_calls == ["stop", "qwen:1", "restore-wait", "stop", "qwen:1", "restore-wait", "check",
                                  "stop", "qwen:1", "restore-wait", "check", "check", "check"]
    data = character_lib.load_character("ronin")
    assert (data["status"], data["dataset"], data["seed"]) == ("dataset", None, 5)
    assert data["edit"] == qwen_edit.settings("qwen21-q4", [])
    assert os.path.isfile(os.path.join(lib_dir, "ronin", "dataset", "stills", "char_01.png"))


# --- QCLT21: the reference seeds ---------------------------------------------------------------------------------

def test_qclt21_reference_seed():
    import random
    assert (character_dataset.REFERENCE_ATTEMPTS, character_dataset.TEXT_SKILL) == (3, "character_qwen_text")
    rng = random.Random(7)
    for seed in [0, 5, 2147483647] + [rng.randrange(0, 2147483648) for _ in range(50)]:
        assert character_dataset.reference_seed(seed, 1) == seed
        derived = []
        for attempt in (2, 3):
            want = int(hashlib.sha256(("character-reference:%d:%d" % (seed, attempt)).encode("ascii"))
                       .hexdigest()[:8], 16) & 2147483647
            assert character_dataset.reference_seed(seed, attempt) == want
            assert 0 <= want <= character_dataset.SEED_MAX
            derived.append(want)
        assert len(set(derived + [seed])) == 3, seed
    assert character_dataset.reference_seed(0, 2) == 345009524
    assert character_dataset.reference_prompt(RONIN_DESCRIPTOR) == character_dataset.gen_prompt(
        "close-up", "facing the camera with a neutral expression", "a studio with a plain grey backdrop",
        RONIN_DESCRIPTOR)


# --- QCLT22 (QCLK6): qwen2511 cannot draw a descriptor character ------------------------------------------------

def test_qclt22_qwen2511_is_refused_for_a_descriptor(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    for model in ("qwen2511-q4", "qwen2511-bf16"):
        assert tool.main(_ronin_create("--qwen-model", model)) == 2, model
        assert capsys.readouterr().err == "Error: %s\n" % (NO_TEXT % model)
    assert not os.path.exists(os.path.join(lib_dir, "ronin")) and character_lib.registered_triggers() == {}
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 0
    path = os.path.join(lib_dir, "ronin", "character.json")
    with open(path, "rb") as f:
        before = f.read()
    capsys.readouterr()
    assert tool.main(["create", "ronin", "--regenerate", "--qwen-model", "qwen2511-q4"]) == 2
    assert capsys.readouterr().err == "Error: %s\n" % (NO_TEXT % "qwen2511-q4")
    with open(path, "rb") as f:
        assert f.read() == before
    assert len(run.calls) == 2


# --- QCLT23 (D10): CHARACTER_TWO_SOURCE and the Qwen engine exclude each other ----------------------------------

def test_qclt23_two_source_and_the_qwen_engine_exclude_each_other(lib_dir, monkeypatch, capsys):
    _qwen_fakes(monkeypatch, [9] * 25)
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 0
    path = os.path.join(lib_dir, "ronin", "character.json")
    with open(path, "rb") as f:
        before = f.read()
    capsys.readouterr()
    monkeypatch.setenv("CHARACTER_TWO_SOURCE", "1")
    assert tool.main(_monk_create("--qwen-model", "qwen21-q4")) == 2
    assert capsys.readouterr().err == "Error: %s\n" % TWO_SOURCE_QWEN
    assert not os.path.exists(os.path.join(lib_dir, "monk"))
    assert tool.main(["create", "ronin", "--regenerate"]) == 2
    assert capsys.readouterr().err == "Error: %s\n" % TWO_SOURCE_QWEN
    with open(path, "rb") as f:
        assert f.read() == before
    fakes = _Fakes(monkeypatch, scores=[9] * 20)
    assert tool.main(_monk_create()) == 0
    ((spec, step),) = fakes.child_specs
    assert step == "generate" and len(spec["jobs"]) == 20
    assert [job["prompt"] for job in spec["jobs"]] == [e["prompt"]
                                                      for e in character_dataset._dataset_plan(RONIN_DESCRIPTOR)]
    assert sum(1 for job in spec["jobs"] if "image" in job) == 15
    assert "edit" not in character_lib.load_character("monk")


# --- QCLT24 (F7): regenerate keeps the image engine --------------------------------------------------------------

def test_qclt24_regenerate_keeps_the_qwen_engine(lib_dir, monkeypatch, capsys):
    _qwen_fakes(monkeypatch, [9] * 25)
    assert tool.main(_ronin_create("--seed", "5", "--qwen-model", "qwen21-q4", "--lora", "uncensored=1")) == 0
    dataset = os.path.join(lib_dir, "ronin", "dataset")
    stale = os.path.join(dataset, "stale.txt")
    with open(stale, "w") as f:
        f.write("old")
    capsys.readouterr()
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    assert tool.main(["create", "ronin", "--regenerate", "--new-seed"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "seed: 5 -> 6" in out and "image engine: %s" % qwen_edit.generator_text("qwen21-q4", UNC) in out
    assert character_lib.load_character("ronin")["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [[j["seed"] for j in c["jobs"]] for c in run.calls] == [[6], [6] * 23]
    assert not os.path.exists(stale)
    assert sorted(os.listdir(os.path.join(dataset, "stills"))) == ["char_%02d.png" % n for n in range(1, 25)]
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    assert tool.main(["create", "ronin", "--regenerate", "--qwen-model", "qwen21-q8"]) == 0
    assert character_lib.load_character("ronin")["edit"] == qwen_edit.settings("qwen21-q8", [])
    assert [c["model_id"] for c in run.calls] == ["qwen21-q8", "qwen21-q8"]


def test_qclt24b_a_z_image_descriptor_character_keeps_z_image(lib_dir, monkeypatch, capsys):
    path = _ronin_dataset(lib_dir, monkeypatch, seed=9)
    capsys.readouterr()
    with open(path, "rb") as f:
        before = f.read()
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25)
    for extra in (("--qwen-model", "qwen21-q4"), ("--lora", "uncensored=1")):
        assert tool.main(["create", "ronin", "--regenerate"] + list(extra)) == 2, extra
        assert capsys.readouterr().err == "Error: %s\n" % (CHARACTER_KEPT % "ronin")
        with open(path, "rb") as f:
            assert f.read() == before
    fakes = _Fakes(monkeypatch, scores=[9] * 24)
    assert tool.main(["create", "ronin", "--regenerate"]) == 0
    assert [step for _spec, step in fakes.child_specs] == ["generate"] and run.calls == []


# --- QCLT25 (QCLK1): a descriptor create without the options stays Z-Image --------------------------------------

def test_qclt25_a_descriptor_create_without_options_stays_z_image(lib_dir, monkeypatch, capsys):
    assert character_dataset.ENGINE_KEPT == CHARACTER_KEPT and character_dataset.TWO_SOURCE_QWEN == TWO_SOURCE_QWEN
    assert not hasattr(character_dataset, "SEED_ONLY")
    fakes = _Fakes(monkeypatch, scores=[9] * 24)
    run = _FakeRunJobs(monkeypatch, events=fakes.server_calls)
    assert tool.main(_ronin_create("--seed", "5")) == 0
    stills = os.path.join(lib_dir, "ronin", "dataset", "stills")
    ((spec, step),) = fakes.child_specs
    assert step == "generate" and spec["loras"] is None
    assert spec["jobs"] == [{"prompt": e["prompt"], "output_path": os.path.join(stills, "char_%02d.png" % e["n"]),
                             "seed": 5, "width": 1024, "height": 640}
                            for e in character_dataset._dataset_plan(RONIN_DESCRIPTOR)]
    assert fakes.server_calls == ["stop", "restore-wait"] and run.calls == []
    assert "edit" not in character_lib.load_character("ronin")
    manifest = _manifest(lib_dir)
    assert (manifest["generator"], manifest["reference"]) == ("Z-Image", "char_01")
    assert "edit" not in manifest and "reference_attempts" not in manifest
    assert [line for line in capsys.readouterr().out.splitlines() if line.startswith("image engine:")] == []


# --- QCLT26 (QCLK5): a failure or an interrupt leaves the vision server restored ---------------------------------

def test_qclt26_failures_and_interrupts_restore_the_vision_server(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25, failure_at=1)
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 1
    assert capsys.readouterr().err == "Error: %s; log: %s\n" % (QWEN_FAILURE, run.calls[0]["log_path"])
    assert fakes.server_calls == ["stop", "qwen:1", "restore-wait"] and len(run.calls) == 1
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25, raise_at={2: KeyboardInterrupt()})
    assert tool.main(_monk_create("--qwen-model", "qwen21-q4")) == 1
    assert fakes.server_calls == ["stop", "qwen:1", "restore-wait", "check", "stop", "qwen:23", "restore"]
    assert len(run.calls) == 2 and "Error: aborted;" in capsys.readouterr().err


# --- QCLT27: the help and the docstring ----------------------------------------------------------------------------

def test_qclt27_the_descriptor_qwen_help(lib_dir):
    proc = subprocess.run([sys.executable, TOOL_PATH, "create", "--help"], capture_output=True, text=True,
                          timeout=60)
    assert proc.returncode == 0, proc.stderr
    text = " ".join(proc.stdout.split())
    assert ("descriptor characters: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the reference "
            "still and edits it instead of Z-Image") in text
    assert "[--trigger WORD] [--seed N] [--qwen-model ID] [--lora ID=SCALE ...]" in tool.__doc__
    doc = " ".join(tool.__doc__.split())
    assert "(CHARACTER_TWO_SOURCE with --qwen-model is refused)" in doc
    assert "--regenerate keeps the engine a character was created with." in doc


# --- Review Focus 1: Ctrl-C, or a movie-ui Cancel, while the reference still renders ----------------------------

def test_qcl_review_focus_1_an_interrupt_during_the_reference_attempt(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [9] * 25, raise_at={1: KeyboardInterrupt()})
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 1
    assert fakes.server_calls == ["stop", "qwen:1", "restore"] and len(run.calls) == 1 and fakes.vlm_calls == []
    assert capsys.readouterr().err.startswith("\nError: aborted; the stills made so far are kept in %s"
                                              % os.path.join(lib_dir, "ronin", "dataset"))
    assert character_lib.load_character("ronin")["status"] == "dataset"


# --- Review Focus 2: the vision model fails while it checks the reference still --------------------------------

def test_qcl_review_focus_2_the_vision_model_fails_on_the_reference(lib_dir, monkeypatch, capsys):
    fakes, run = _qwen_fakes(monkeypatch, [], answers={1: RuntimeError("the vision model returned HTTP 500")})
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 1
    assert capsys.readouterr().err == "Error: the vision model returned HTTP 500\n"
    assert fakes.server_calls == ["stop", "qwen:1", "restore-wait", "check"] and len(run.calls) == 1
    assert character_lib.load_character("ronin")["status"] == "dataset"


# --- Review Focus 5: a Qwen descriptor dataset that keeps too few stills ----------------------------------------

def test_qcl_review_focus_5_too_few_kept_on_the_qwen_path(lib_dir, monkeypatch, capsys):
    _qwen_fakes(monkeypatch, [9, 9] + [3] * 23)
    assert tool.main(_ronin_create("--qwen-model", "qwen21-q4")) == 3
    cdir = os.path.join(lib_dir, "ronin")
    assert capsys.readouterr().err == (
        'Error: only 1/24 stills kept (need 12); the dataset is kept in %s; edit "descriptor" in %s and run '
        'bin/character create ronin --regenerate (add --new-seed for different stills)\n'
        % (os.path.join(cdir, "dataset"), os.path.join(cdir, "character.json")))
    data = character_lib.load_character("ronin")
    assert (data["status"], data["dataset"]["kept"], data["dataset"]["reference"]) == ("dataset", 1, "char_01")
````

- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_lib.py tests/test_character_tool.py -k "qclt or qcl_review or qet21 or qet23" 2>&1 | tail -1`

Expected: `18 failed, 91 deselected in ...` (every new test, and the edited QET21 and QET23).

- [ ] **Step 3: `character_lib.py` (spec 2.6).** 1 Edit.

e. Edit `qwen-agent-workspace/character_lib.py` (the `edit` rule; at :483-486 before this edit). Old:

````python
    if "edit" in data:
        if data["source"].get("type") != "seed_image":
            raise CharacterError("edit: only a seed-image character records an edit model")
        problem = _edit_problem(data["edit"])
````

New:

````python
    if "edit" in data:
        problem = _edit_problem(data["edit"])
````

- [ ] **Step 4: `character_dataset.py` (spec 2.7).** 15 Edits.

f. Edit `qwen-agent-workspace/character_dataset.py` (the docstring, spec 2.7.1; at :13-15 before this edit). Old:

````python
character.json's edit key (qwen_edit.run_jobs; the qwenedit child for qwen2511-bf16;
docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md); descriptor datasets are
Z-Image text2img (zimage).
````

New:

````python
character.json's edit key (qwen_edit.run_jobs; the qwenedit child for qwen2511-bf16;
docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md); descriptor datasets are
Z-Image text2img (zimage), or, when character.json has an edit key (a descriptor character created
with --qwen-model, a Qwen-Image-2.1 model), one Qwen text-to-image reference still char_01 and 23
Qwen edits of it (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md).
````

g. Edit `qwen-agent-workspace/character_dataset.py` (the Qwen descriptor helpers after `_dataset_plan`, spec 2.7.2, 2.7.4, 2.7.5; at :907-912 before this edit). Old:

````python
                         "anchor_n": None, "strength": None})
    return plan


def build_dataset(data, face_height, review=False):
````

New:

````python
                         "anchor_n": None, "strength": None})
    return plan


# Qwen descriptor datasets (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, 2.7): a
# descriptor character whose character.json has an edit key gets its reference still char_01 from Qwen-Image-2.1
# text-to-image (VARIANTS[0], the character seed, then up to 2 derived seeds) and char_02..char_24 as Qwen edits of
# char_01 (edit_plan without n 1), scored against char_01.
REFERENCE_ATTEMPTS = 3
TEXT_SKILL = "character_qwen_text"      # content_safety's skill label of the reference still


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
    floor = qwen_edit.memory_floor(edit_model)
    png = os.path.join(stills_dir, "char_01.png")
    prompt = reference_prompt(data["descriptor"])
    attempts = []
    for attempt in range(1, REFERENCE_ATTEMPTS + 1):
        seed = reference_seed(data["seed"], attempt)
        step = "reference" if attempt == 1 else "reference-%d" % attempt
        spec = {"jobs": [{"prompt": prompt, "output_path": png, "seed": seed, "width": WIDTH, "height": HEIGHT}],
                "edit": {"qwen_model": edit_model, "loras": edit_loras}, "skill": TEXT_SKILL}
        with contextlib.suppress(FileNotFoundError):
            os.remove(png)                       # a blocked job writes no file; the old one must not be scored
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
````

h. Edit `qwen-agent-workspace/character_dataset.py` (`_generate_edits`' source, spec 2.7.7; at :931-937 before this edit). Old:

````python
def _generate_edits(data, plan, char_dir, stills_dir, review):
    """Edit the seed into every plan entry in a qwenedit child; with review, edit the
    EDIT_PREVIEW entries first, write dataset/preview_sheet.jpg and wait for Enter."""
    edit_model, edit_loras = qwen_edit.selection_of(data["edit"])

    def spec_for(entries):
        return {"image": os.path.join(char_dir, "seed.png"), "model": EDIT_MODEL,
````

New:

````python
def _generate_edits(data, plan, char_dir, stills_dir, review, source):
    """Edit source (seed.png, or char_01 on the Qwen descriptor path) into every plan entry in a qwenedit
    child; with review, edit the EDIT_PREVIEW entries first, write dataset/preview_sheet.jpg and wait for
    Enter."""
    edit_model, edit_loras = qwen_edit.selection_of(data["edit"])

    def spec_for(entries):
        return {"image": source, "model": EDIT_MODEL,
````

i. Edit `qwen-agent-workspace/character_dataset.py` (`_build_dataset`'s flag, spec 2.7.8.1; at :969-970 before this edit). Old:

````python
    seed_mode = data["source"]["type"] == "seed_image"
    if seed_mode:
        box = None
````

New:

````python
    seed_mode = data["source"]["type"] == "seed_image"
    qwen_text = not seed_mode and "edit" in data       # engine spec 2.7.8
    if seed_mode:
        box = None
````

j. Edit `qwen-agent-workspace/character_dataset.py` (`_build_dataset`'s plan, spec 2.7.8.1; at :977-980 before this edit). Old:

````python
            seed_still(img, box).save(os.path.join(stills_dir, "char_00.png"))
        plan = edit_plan()
    else:
        plan = _dataset_plan(data["descriptor"])
````

New:

````python
            seed_still(img, box).save(os.path.join(stills_dir, "char_00.png"))
        plan = edit_plan()
    elif qwen_text:
        plan = [entry for entry in edit_plan() if entry["n"] != 1]
    else:
        plan = _dataset_plan(data["descriptor"])
````

k. Edit `qwen-agent-workspace/character_dataset.py` (`_build_dataset`'s generate phase, spec 2.7.8.2; at :996-1026 before this edit). Old:

````python
    print("=== generate ===")
    interrupted = False
    rc = story_server("stop")
    if rc != 0:
        print("warning: story-server stop returned %d" % rc, file=sys.stderr)
    try:
        min_gib = qwen_edit.memory_floor(data["edit"]["qwen_model"]["id"]) if seed_mode else GENERATE_MIN_AVAIL_GIB
        if not wait_for_avail(min_gib, AVAIL_WAIT_S):
            raise DatasetError("timed out waiting for %d GiB available memory after stopping the "
                               "story server" % min_gib)
        if seed_mode:
            _generate_edits(data, plan, char_dir, stills_dir, review)
        else:
            run_zimage_child(spec, char_dir, "generate")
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

    ref_n = 0 if seed_mode else 1
````

New:

````python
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

    _with_story_server_stopped(qwen_edit.memory_floor(data["edit"]["qwen_model"]["id"]) if seed_mode or qwen_text
                               else GENERATE_MIN_AVAIL_GIB, work)

    ref_n = 0 if seed_mode else 1
````

l. Edit `qwen-agent-workspace/character_dataset.py` (the score set, spec 2.7.8.4; at :1035-1036 before this edit). Old:

````python
    gen_prompts = {entry["n"]: entry["prompt"] for entry in plan}
    score_ns = ([0] if seed_mode else []) + sorted(entry["n"] for entry in plan)
````

New:

````python
    gen_prompts = {entry["n"]: entry["prompt"] for entry in plan}
    if qwen_text:
        gen_prompts[1] = reference_prompt(data["descriptor"])
    score_ns = ([0] if seed_mode else [1] if qwen_text else []) + sorted(entry["n"] for entry in plan)
````

m. Edit `qwen-agent-workspace/character_dataset.py` (the manifest, spec 2.7.8.5; at :1074-1078 before this edit). Old:

````python
                "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                              if seed_mode else "Z-Image")}
    if seed_mode:
        manifest["edit"] = data["edit"]
    manifest["items"] = items
````

New:

````python
                "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                              if seed_mode or qwen_text else "Z-Image")}
    if seed_mode or qwen_text:
        manifest["edit"] = data["edit"]
    if qwen_text:
        manifest["reference_attempts"] = reference_attempts
    manifest["items"] = items
````

n. Edit `qwen-agent-workspace/character_dataset.py` (`SEED_ONLY` replaced, spec 2.7.6.1; at :1138-1139 before this edit). Old:

````python
SEED_MAX = 2147483647
SEED_ONLY = "--qwen-model and --lora apply only to seed-image characters"
````

New:

````python
SEED_MAX = 2147483647
ENGINE_KEPT = ("--qwen-model and --lora apply only to seed-image characters and to descriptor characters created "
               "with --qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a character was "
               "created with")
TWO_SOURCE_QWEN = ("CHARACTER_TWO_SOURCE is set, but the two-source dataset is Z-Image only and cannot use the Qwen "
                   "engine; unset CHARACTER_TWO_SOURCE, or create the character without --qwen-model")
````

o. Edit `qwen-agent-workspace/character_dataset.py` (`create`'s regenerate branch, spec 2.7.6.2; at :1176-1178 before this edit). Old:

````python
        seed_mode = data["source"]["type"] == "seed_image"
        if not seed_mode and qwen_args != (None, None):
            return _error(SEED_ONLY)
````

New:

````python
        seed_mode = data["source"]["type"] == "seed_image"
        qwen_text = not seed_mode and "edit" in data
        if not seed_mode and not qwen_text and qwen_args != (None, None):
            return _error(ENGINE_KEPT % name)
````

p. Edit `qwen-agent-workspace/character_dataset.py` (`create`'s create branch and the selection, spec 2.7.6.3-2.7.6.4; at :1245-1253 before this edit). Old:

````python
        seed_mode = seed_path is not None
        if not seed_mode and qwen_args != (None, None):
            return _error(SEED_ONLY)

    if seed_mode:
        try:
            edit_model, edit_loras = qwen_edit.cli_selection(*qwen_args)
        except qwen_edit.SelectionError as e:
            return _error(str(e))
````

New:

````python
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
````

q. Edit `qwen-agent-workspace/character_dataset.py` (the editor check, spec 2.7.6.4; at :1270-1273 before this edit). Old:

````python
    elif seed_mode:
        problem = edit_selection_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

New:

````python
    elif seed_mode or qwen_text:
        problem = edit_selection_problem(edit_model, edit_loras)
        if problem:
            return _error(problem)
````

r. Edit `qwen-agent-workspace/character_dataset.py` (persistence under the lock, spec 2.7.6.5; at :1295-1310 before this edit). Old:

````python
            if seed_mode:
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
            return _regenerate(data, review)
````

New:

````python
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
            return _regenerate(data, review)
````

s. Edit `qwen-agent-workspace/character_dataset.py` (the new record, spec 2.7.6.6; at :1361-1366 before this edit). Old:

````python
        if seed_path is not None:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        character_lib.write_character(data)
        if seed_path is not None:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        return build_dataset(data, fh, review)
````

New:

````python
        if seed_path is not None or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        character_lib.write_character(data)
        if seed_path is not None:
            print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        elif qwen_text:
            print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
        return build_dataset(data, fh, review)
````

t. Edit `qwen-agent-workspace/character_dataset.py` (`run_text_child` after `_run_registry_edit`, spec 2.7.3; at :1922-1926 before this edit). Old:

````python
    return {"jobs": [{"output_path": r["output_path"], "status": r["status"], "seconds": r["seconds"]}
                     for r in results]}


def exit_with_parent(poll_s=2.0):
````

New:

````python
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
````

- [ ] **Step 5: `bin/character` (spec 2.8).** 4 Edits.

u. Edit `qwen-agent-workspace/bin/character` (the descriptor usage line, spec 2.8.1; at :7-8 before this edit). Old:

````python
  bin/character create NAME --phrase PHRASE --descriptor TEXT --class NOUN
                        [--trigger WORD] [--seed N]
````

New:

````python
  bin/character create NAME --phrase PHRASE --descriptor TEXT --class NOUN
                        [--trigger WORD] [--seed N] [--qwen-model ID] [--lora ID=SCALE ...]
````

v. Edit `qwen-agent-workspace/bin/character` (the descriptor engine sentence, spec 2.8.2; at :20-22 before this edit). Old:

````python
descriptor from the seed unless --descriptor is given. See
docs/superpowers/specs/2026-10-21-character-seed-edit-design.md. train
trains the video LoRA (ltx-2-mlx) and, when mflux is installed and its adapter passes the
````

New:

````python
descriptor from the seed unless --descriptor is given. See
docs/superpowers/specs/2026-10-21-character-seed-edit-design.md. A --descriptor create draws its
24 stills with Z-Image, or, with --qwen-model (a Qwen-Image-2.1 model: qwen21-q4, qwen21-q8 or
qwen21-bf16), draws the reference still char_01 by Qwen text-to-image (up to 3 seeds) and edits it
into the other 23 (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md);
--regenerate keeps the engine a character was created with. train
trains the video LoRA (ltx-2-mlx) and, when mflux is installed and its adapter passes the
````

w. Edit `qwen-agent-workspace/bin/character` (the environment paragraph, spec 2.8.3; at :36-38 before this edit). Old:

````python
img2img pixel anchor). Unset, the default 24-VARIANT text2img dataset is built. Both apply to
--descriptor creates only; a --seed-image create always edits the seed.
"""
````

New:

````python
img2img pixel anchor). Unset, the default 24-VARIANT text2img dataset is built. Both apply to
Z-Image --descriptor creates only (CHARACTER_TWO_SOURCE with --qwen-model is refused); a --seed-image
create always edits the seed.
"""
````

x. Edit `qwen-agent-workspace/bin/character` (the `--qwen-model` help, spec 2.8.4; at :74-76 before this edit). Old:

````python
    p.add_argument("--qwen-model", dest="qwen_model", default=None, metavar="ID",
                   help="seed-image characters: the Qwen edit model of the dataset edits (qwen21-q4, qwen21-q8, "
                        "qwen21-bf16, qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs)")
````

New:

````python
    p.add_argument("--qwen-model", dest="qwen_model", default=None, metavar="ID",
                   help="seed-image characters: the Qwen edit model of the dataset edits (qwen21-q4, qwen21-q8, "
                        "qwen21-bf16, qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs); "
                        "descriptor characters: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws "
                        "the reference still and edits it instead of Z-Image")
````

- [ ] **Step 6: Run the new tests to see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_lib.py tests/test_character_tool.py -k "qclt or qcl_review or qet21 or qet23" 2>&1 | tail -1 && /usr/bin/python3 -m py_compile character_lib.py character_dataset.py bin/character && echo py39 ok && ls -l bin/character | cut -c1-10`

Expected: `18 passed, 91 deselected in ...`; `py39 ok`; `-rwxr-xr-x`.

- [ ] **Step 7: Verify Task 2.** About 4 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_lib.py tests/test_character_tool.py tests/test_character_dataset.py tests/test_vlm_lifecycle.py tests/test_location_dataset.py tests/test_location_golden.py tests/test_clean_stop.py tests/test_movie_ui_builder.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git status --short -- .
```

Expected: exactly three `FAILED` lines, `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and `tests/test_vlm_lifecycle.py::test_bt30_fork_jobs_record_their_vlm_policy` (both in the Step 0.2 base list, environmental) and `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` (by design: three `PIPELINE_FILES` members changed; Task 3 re-pins it), then `3 failed, 300 passed, ... in ...` (`test_k10`-`test_k14`, `test_vlc1_*`, `test_k19`, `test_qet20`, `test_qet22`, `test_seed_regenerate_*`, LG1-LG3 and LD16/LD17 pass unedited: the factored stop/restore makes today's calls); ` M bin/character`, ` M character_dataset.py`, ` M character_lib.py`, ` M tests/test_character_lib.py`, ` M tests/test_character_tool.py`. Any other failure is a stop-and-report.

- [ ] **Step 8: Commit C2.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git add character_lib.py character_dataset.py bin/character tests/test_character_lib.py tests/test_character_tool.py && git diff --cached --name-only | wc -l && git commit -m "characters: a descriptor character can be drawn by Qwen-Image-2.1: one text-to-image reference still char_01 (up to 3 seeds), then 23 Qwen edits of it (qwen engine for characters and locations C2)" -m "character_lib accepts the edit key on a descriptor record; character_dataset gains the reference attempts, the factored story-server stop/restore, the edits from char_01, the create rules and run_text_child; bin/character's help. Spec docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, Sections 2.6-2.8." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `5`, one commit, and its full 40-hex sha (Task 3 reads it with `git log -1 --format=%H -- <PIPELINE_FILES>`).

---

### Task 3: re-pin `test_mut26` to C2 (commit C3, test-only; spec 6.5 C3; R2)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py`: `test_mut26`'s comment chain and `BASELINE` (`BASELINE = "d285082e7e0c24d012e22ec279d5bcaf97aa7df9"`).
- Nothing else. C3 comes immediately after C2, with no commit between them.

**Interfaces:**
- Consumes (Task 2): the C2 commit, the last commit touching any `PIPELINE_FILES` member.
- Produces: `BASELINE = "<C2 full sha>"`. From here on every commit keeps `test_mut26` green; a later commit that changes any `PIPELINE_FILES` member needs its own BASELINE commit right after it (Global Constraints).

- [ ] **Step 1: Check that `HEAD` is C2 and that C2 is the last commit touching a `PIPELINE_FILES` member.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l && python3 -c "
import re, subprocess
text = open('tests/test_movie_ui_builder.py', encoding='utf-8').read()
start = text.index('PIPELINE_FILES = (')
files = re.findall(r'\"([^\"]+)\"', text[start:text.index(')', start)])
print(len(files), subprocess.run(['git', 'log', '-1', '--format=%H', '--'] + files, capture_output=True, text=True).stdout.strip())"
```

Expected: the C2 sha followed by `characters: a descriptor character can be drawn by Qwen-Image-2.1: ...`; `0`; `23 <the C2 sha again>`. Anything else: stop.

- [ ] **Step 2: Run `test_mut26` to see it fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1`

Expected: `1 failed, 11 deselected in ...`.

- [ ] **Step 3: Write C2's sha into the pin.** The sha is known only now, so this step runs a script instead of the Edit tool. The script reads `PIPELINE_FILES` from the test file, takes `git log -1 --format=%H -- <those 23 paths>` (the pin always names the last commit touching any member, R2), and replaces exactly two texts, each of which must occur once: the line `    BASELINE = "d285082e7e0c24d012e22ec279d5bcaf97aa7df9"` becomes `    BASELINE = "<C2 sha>"`, and the chain's end `d285082e7e0c24d012e22ec279d5bcaf97aa7df9 (qwen stills hooks).` becomes `d285082e7e0c24d012e22ec279d5bcaf97aa7df9 (qwen stills hooks), then to <C2 sha> (Qwen engine for character and location creation).`

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 - <<'EOF'
import re
import subprocess
path = "tests/test_movie_ui_builder.py"
with open(path, encoding="utf-8") as f:
    text = f.read()
start = text.index("PIPELINE_FILES = (")
files = re.findall(r'"([^"]+)"', text[start:text.index(")", start)])
assert len(files) == 23, files
sha = subprocess.run(["git", "log", "-1", "--format=%H", "--"] + files, capture_output=True, text=True,
                     check=True).stdout.strip()
head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
assert len(sha) == 40 and sha == head, (sha, head)
old_base = '    BASELINE = "d285082e7e0c24d012e22ec279d5bcaf97aa7df9"\n'
old_chain = "d285082e7e0c24d012e22ec279d5bcaf97aa7df9 (qwen stills hooks).\n"
assert text.count(old_base) == 1 and text.count(old_chain) == 1
text = text.replace(old_base, '    BASELINE = "%s"\n' % sha)
text = text.replace(old_chain, "d285082e7e0c24d012e22ec279d5bcaf97aa7df9 (qwen stills hooks), then to %s "
                               "(Qwen engine for character and location creation).\n" % sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("BASELINE ->", sha)
EOF
git diff --stat
```

Expected: `BASELINE -> <C2 sha>`; ` qwen-agent-workspace/tests/test_movie_ui_builder.py | 4 ++--` and `1 file changed, 2 insertions(+), 2 deletions(-)`.

- [ ] **Step 4: Run the builder tests.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py 2>&1 | tail -1`

Expected: `12 passed in ...`.

- [ ] **Step 5: Commit C3.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git add tests/test_movie_ui_builder.py && git diff --cached --name-only && git commit -m "tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the Qwen character engine commit" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_builder.py` only, then one commit.

- [ ] **Step 6: Verify at C3: the full suite.** About 21 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../cq2-baseline/full-c3.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../cq2-baseline/full-c3-failures.txt; tail -1 ../../cq2-baseline/full-c3.log; comm -13 ../../cq2-baseline/full-base-failures.txt ../../cq2-baseline/full-c3-failures.txt
```

Expected: `F failed, P+32 passed, K skipped, ... in ...` with F, P, K the counts of Step 0.2 (expected `28 failed, 3136 passed, 2 skipped`: Task 1 adds 16 passing tests and Task 2 adds 16; R11: the controller replaces this line with the measured one), then **nothing** from `comm`. A `comm` line in a file no task touches: rerun that file three times; green each time is a flake, to be reported and not fixed; red is a stop-and-report.

---

### Task 4: the movie UI (commit C4; spec 2.9, 2.10, 6.4, 6.5 C4; QCLT28-QCLT31; Review Focus 4; R3, R5, R12)

**Files:**
- Modify `qwen-agent-workspace/movie_ui_server.py`: `CHARACTER_ENGINE_KEPT`, `LOCATION_ENGINE_KEPT` (before `_edit_given`); `character_create_errors`, `_h_character_create`, `_h_character_regenerate`, `location_create_errors`, `_h_location_create`, `_h_location_regenerate`.
- Modify `qwen-agent-workspace/static/movie-ui/index.html`: the two engine controls and four label texts.
- Modify `qwen-agent-workspace/static/movie-ui/app.js`: `qwenPicker`'s fallback and `p.reason` (R5); `openCharacter`, `updateCharacterButtons`, `createCharacter`, `setupCharacters` (listener and `#ch-regenerate`); `openLocation`, `updateLocationButtons`, `createLocation`, `setupLocations` (listener, `#lo-desc-save`, `#lo-regen`).
- Test: `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py`: the two constants, QET35 and QET36 (spec 6.5 C4), QCLT28-QCLT31 and Review Focus 4 appended.
- Pinned file touched: none (`movie_ui_batch.py`, `movie_ui_lib.py` and every `PIPELINE_FILES` member are untouched: R2, R3).

**Interfaces:**
- Consumes (Task 1): `seedgen.text_to_image_error(model_id) -> None | str`; existing `seedgen.qwen_selection(model, loras) -> (model_id, loras, error)`, `edit_availability`, `lib.character_argv` / `lib.location_argv` (unchanged; they add `--qwen-model ID --lora ID=SCALE` whenever the job fields carry `qwen_model`, spec F3).
- Consumes (the page): `qwenPicker(prefix, asIs)` with its existing `p.family` filter (`const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });`, from the Qwen stills work, R5), `seedQwenEntry(id)`, `show(node, visible)`.
- Produces: `movie_ui_server.CHARACTER_ENGINE_KEPT`, `movie_ui_server.LOCATION_ENGINE_KEPT`; page ids `ch-engine-box`, `ch-engine`, `lo-engine-box`, `lo-engine` (values `zimage`, `qwen`).

- [ ] **Step 1: Write the failing tests and edit the constants, QET35 and QET36.** 6 Edits.

a. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (the constants, spec 6.5 C4; at :38-39 before this edit). Old:

````python
PHOTO_ONLY = "qwen_model and loras apply only to photo locations"
SEED_ONLY = "qwen_model and loras apply only to seed-image characters"
````

New:

````python
LOCATION_KEPT = ("qwen_model and loras apply only to photo locations and to text locations created with a Qwen "
                 "engine; this location was drawn by Z-Image, and Regenerate keeps its image engine")
CHARACTER_KEPT = ("qwen_model and loras apply only to seed-image characters and to descriptor characters created with "
                  "a Qwen engine; this character was drawn by Z-Image, and Regenerate keeps its image engine")
````

b. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET35's text create, spec 6.5 C4; at :271-273 before this edit). Old:

````python
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict({"ws": ws, "name": "harbour-street",
                                                                         "description": DESC}, **SEL))
    assert (status, payload["errors"]) == (400, [PHOTO_ONLY])
````

New:

````python
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict({"ws": ws, "name": "harbour-qwen",
                                                                         "description": DESC}, **SEL))
    assert status == 201
    assert _job(state, payload)["argv"][-4:] == ["--qwen-model", "qwen21-q4", "--lora", "uncensored=0.5"]
````

c. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET35's text regenerate; at :283-285 before this edit). Old:

````python
    status, _h, payload = mt.api(s, "POST", "/api/locations/harbour-street/regenerate",
                                 body=dict({"ws": ws, "new_seed": True}, **SEL))
    assert (status, payload["errors"]) == (400, [PHOTO_ONLY])
````

New:

````python
    status, _h, payload = mt.api(s, "POST", "/api/locations/harbour-street/regenerate",
                                 body=dict({"ws": ws, "new_seed": True}, **SEL))
    assert (status, payload["errors"]) == (400, [LOCATION_KEPT])
````

d. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET36's descriptor create, spec 6.5 C4; at :309-312 before this edit). Old:

````python
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(
        {"ws": ws, "name": "ronin", "phrase": "the ronin", "descriptor": "a lean man with a topknot",
         "class_noun": "man"}, **sel))
    assert (status, payload["errors"]) == (400, [SEED_ONLY])
````

New:

````python
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(
        {"ws": ws, "name": "ronin", "phrase": "the ronin", "descriptor": "a lean man with a topknot",
         "class_noun": "man"}, **sel))
    assert status == 201
    assert _job(state, payload)["argv"][-5:] == ["--qwen-model", "qwen21-q4", "--lora", "uncensored=1.0", "--no-review"]
````

e. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET36's descriptor regenerate; at :338-339 before this edit). Old:

````python
    status, _h, payload = mt.api(s, "POST", "/api/characters/ronin/regenerate", body=dict({"ws": ws}, **sel))
    assert (status, payload["errors"]) == (400, [SEED_ONLY])
````

New:

````python
    status, _h, payload = mt.api(s, "POST", "/api/characters/ronin/regenerate", body=dict({"ws": ws}, **sel))
    assert (status, payload["errors"]) == (400, [CHARACTER_KEPT])
````

f. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (append the new tests at the end of the file; at :499-500 before this edit). Old:

````python
    assert js.count("function composeSeedDefault(origin) {") == 1
    assert js.count("function composeSeedEditActive() {") == 1
````

New:

````python
    assert js.count("function composeSeedDefault(origin) {") == 1
    assert js.count("function composeSeedEditActive() {") == 1


# --- Qwen engine for character and location creation (docs/superpowers/specs/2026-11-28-qwen-character-location-
# engine-design.md, Section 6.4: QCLT28-QCLT31, and the plan's Review Focus 4) -----------------------------------

NO_TEXT = ("%s edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, "
           "qwen21-q8 or qwen21-bf16")
FAMILY_REASON = ("Qwen-Image-Edit-2511 q4 (Lightning) edits a source image and cannot make a picture from text alone; "
                 "choose a Qwen-Image-2.1 model")
FALLBACK = ('      if (!enabled(chosen) || ids.indexOf(chosen) < 0) {\n'
            '        const first = listed.filter(function (m) { return enabled(m.id); })[0];\n'
            '        if (enabled(registry.default_model) && ids.indexOf(registry.default_model) >= 0) '
            '{ chosen = registry.default_model; }\n')
REASON = ('      const limited = seedQwenEntry(p.state.model);\n'
          '      if (p.family && limited && limited.family !== p.family) {\n'
          '        return limited.label + " edits a source image and cannot make a picture from text alone; choose a '
          'Qwen-Image-2.1 model";\n'
          '      }\n')


# --- QCLT28 (spec 2.9.1-2.9.4): Characters over HTTP ------------------------------------------------------------

def test_qclt28_characters_over_http(env):
    s, ws, state, probes = env["srv"], env["ws"], env["state"], env["probes"]
    sel = {"qwen_model": "qwen21-q4", "loras": [{"id": "uncensored", "scale": 1}]}
    base = {"ws": ws, "name": "ronin", "phrase": "the ronin", "descriptor": "a lean man with a topknot",
            "class_noun": "man"}
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(base, **sel))
    assert status == 201 and probes["calls"] == [ws]
    job = _job(state, payload)
    assert (job["fields"]["qwen_model"], job["fields"]["loras"]) == ("qwen21-q4", [{"id": "uncensored", "scale": 1.0}])
    assert job["argv"][-5:] == ["--qwen-model", "qwen21-q4", "--lora", "uncensored=1.0", "--no-review"]
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(base, name="monk", qwen_model="qwen2511-q4",
                                                                         loras=[]))
    assert (status, payload["errors"]) == (400, [NO_TEXT % "qwen2511-q4"])
    probes["answer"] = (_probe(models={"qwen21-q4": {"ok": False, "reason": "not here"}}), None)
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(base, name="monk", **sel))
    assert (status, payload["error"]) == (409, "Qwen-Image-2.1 q4 is unavailable: not here")
    probes["answer"] = (_probe(), None)
    calls = len(probes["calls"])
    status, _h, payload = mt.api(s, "POST", "/api/characters", body=dict(base, name="monk"))
    assert status == 201 and len(probes["calls"]) == calls
    job = _job(state, payload)
    assert job["argv"][2:] == ["create", "monk", "--phrase", "the ronin", "--descriptor", "a lean man with a topknot",
                               "--class", "man", "--no-review"]
    assert "qwen_model" not in job["fields"] and "loras" not in job["fields"]
    _record(env["characters"], "ronin", "character.json",
            {"name": "ronin", "source": {"type": "descriptor"}, "edit": {"qwen_model": {"id": "qwen21-q4"}}})
    _record(env["characters"], "monk", "character.json", {"name": "monk", "source": {"type": "descriptor"}})
    status, _h, payload = mt.api(s, "POST", "/api/characters/ronin/regenerate", body=dict({"ws": ws}, **sel))
    assert status == 201
    assert _job(state, payload)["argv"][2:] == ["create", "ronin", "--regenerate", "--no-review", "--qwen-model",
                                                "qwen21-q4", "--lora", "uncensored=1.0"]
    status, _h, payload = mt.api(s, "POST", "/api/characters/ronin/regenerate",
                                 body={"ws": ws, "qwen_model": "qwen2511-q4", "loras": []})
    assert (status, payload["errors"]) == (400, [NO_TEXT % "qwen2511-q4"])
    status, _h, payload = mt.api(s, "POST", "/api/characters/monk/regenerate", body=dict({"ws": ws}, **sel))
    assert (status, payload["errors"]) == (400, [CHARACTER_KEPT])


# --- QCLT29 (spec 2.9.5-2.9.7): Locations over HTTP -------------------------------------------------------------

def test_qclt29_locations_over_http(env):
    s, ws, state, probes = env["srv"], env["ws"], env["state"], env["probes"]
    base = {"ws": ws, "name": "harbour-qwen", "description": DESC}
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict(base, **SEL))
    assert status == 201 and probes["calls"] == [ws]
    job = _job(state, payload)
    assert job["argv"][2:] == ["create", "harbour-qwen", "--description", DESC, "--qwen-model", "qwen21-q4", "--lora",
                               "uncensored=0.5"]
    assert (job["fields"]["qwen_model"], job["fields"]["loras"]) == ("qwen21-q4", [{"id": "uncensored", "scale": 0.5}])
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict(base, name="dock-one", qwen_model="qwen2511-q4",
                                                                        loras=[]))
    assert (status, payload["errors"]) == (400, [NO_TEXT % "qwen2511-q4"])
    probes["answer"] = (_probe(models={"qwen21-q4": {"ok": False, "reason": "not here"}}), None)
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict(base, name="dock-one", **SEL))
    assert (status, payload["error"]) == (409, "Qwen-Image-2.1 q4 is unavailable: not here")
    probes["answer"] = (_probe(), None)
    calls = len(probes["calls"])
    status, _h, payload = mt.api(s, "POST", "/api/locations", body=dict(base, name="dock-one"))
    assert status == 201 and len(probes["calls"]) == calls
    assert _job(state, payload)["argv"][2:] == ["create", "dock-one", "--description", DESC]
    _record(env["locations"], "harbour-qwen", "location.json", {"source": "text", "photos": [], "edit": {}})
    _record(env["locations"], "harbour-street", "location.json", {"source": "text", "photos": []})
    status, _h, payload = mt.api(s, "POST", "/api/locations/harbour-qwen/regenerate",
                                 body=dict({"ws": ws, "new_seed": True}, **SEL))
    assert status == 201
    assert _job(state, payload)["argv"][2:] == ["create", "harbour-qwen", "--regenerate", "--new-seed", "--qwen-model",
                                                "qwen21-q4", "--lora", "uncensored=0.5"]
    status, _h, payload = mt.api(s, "POST", "/api/locations/harbour-qwen/regenerate",
                                 body={"ws": ws, "description": DESC, "qwen_model": "qwen2511-q4", "loras": []})
    assert (status, payload["errors"]) == (400, [NO_TEXT % "qwen2511-q4"])
    status, _h, payload = mt.api(s, "POST", "/api/locations/harbour-street/regenerate",
                                 body=dict({"ws": ws, "new_seed": True}, **SEL))
    assert (status, payload["errors"]) == (400, [LOCATION_KEPT])


# --- QCLT30 (spec 2.10, plan R5): the page --------------------------------------------------------------------

def test_qclt30_the_engine_controls_on_the_page():
    static, html, js = _page()
    for prefix in ("ch", "lo"):
        for name in ("%s-engine-box", "%s-engine"):
            assert html.count('id="%s"' % (name % prefix)) == 1, (prefix, name)
        assert html.index('id="%s-engine-box"' % prefix) < html.index('id="%s-cq-qwen-box"' % prefix)
        assert ('<label id="%s-engine-box">Image engine <select id="%s-engine"><option value="zimage" selected>Z-Image'
                '</option><option value="qwen">Qwen-Image-2.1</option></select></label>' % (prefix, prefix)) in html
    for label in ("Qwen model (seed-image edits; with a descriptor, the Qwen-Image-2.1 stills)",
                  "Qwen model (photo edits; without photos, the Qwen-Image-2.1 stills)"):
        assert html.count("<label>%s <select" % label) == 1, label
    assert html.count("<label>Qwen model for Regenerate <select") == 2 and "Qwen edit model" not in html
    for text in ('CHARACTER_PICKER.family = textQwen ? "qwen21" : null;',
                 'CHARACTER_REGEN_PICKER.family = qwenCharacter ? "qwen21" : null;',
                 'LOCATION_PICKER.family = textQwen ? "qwen21" : null;',
                 'LOCATION_REGEN_PICKER.family = qwenLocation ? "qwen21" : null;',
                 '$("#ch-engine").addEventListener("change", updateCharacterButtons);',
                 '$("#lo-engine").addEventListener("change", updateLocationButtons);'):
        assert js.count(text) == 1, text
    picker = _function(js, "  function qwenPicker(prefix, asIs) {")
    assert picker.count(FALLBACK) == 1 and picker.count(REASON) == 1
    assert ("qwen_model: file || textQwen ? CHARACTER_PICKER.selection().model : null, loras: file || textQwen ? "
            "CHARACTER_PICKER.selection().loras : null}") in _function(js, "  async function createCharacter(force) {")
    assert ("qwen_model: uploads.length || textQwen ? LOCATION_PICKER.selection().model : null, loras: uploads.length "
            "|| textQwen ? LOCATION_PICKER.selection().loras : null}") in _function(js, "  async function createLocation() {")
    assert 'if (res.data.character.source.type === "seed_image" || res.data.character.edit) {' in _function(
        js, "  async function openCharacter(name) {")
    assert 'if (loc.source === "photos" || loc.edit) {' in _function(js, "  async function openLocation(name) {")
    characters = _function(js, "  function setupCharacters() {")
    assert 'if (S.character.character.source.type === "seed_image" || S.character.character.edit) {' in characters
    locations = _function(js, "  function setupLocations() {")
    assert 'if (S.location.location.source === "photos" || S.location.location.edit) {' in locations
    assert ('      if (loc.source === "text" && loc.edit) { const pick = LOCATION_REGEN_PICKER.selection(); '
            'regen.qwen_model = pick.model; regen.loras = pick.loras; }\n') in locations
    assert '$("#lo-desc-save").disabled = qwenLocation && Boolean(regenReason);' in _function(
        js, "  function updateLocationButtons() {")
    for name, text in (("index.html", html), ("app.js", js)):
        for pattern in (r"https?://", r"\son[a-z]+=", r"style=", r"\balert\(", r"\bconfirm\(", r"\bprompt\(",
                        r"\beval\(", r"new Function", r"innerHTML"):
            assert not re.search(pattern, text), (name, pattern)
    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", os.path.join(static, "app.js")], capture_output=True, text=True,
                              timeout=60)
        assert proc.returncode == 0, proc.stderr


# --- QCLT31 (spec 2.9.8): the server never imports the dataset modules -------------------------------------------

def test_qclt31_the_server_never_imports_the_dataset_modules():
    for rel in ("movie_ui_server.py", "movie_ui_lib.py", "movie_ui_seedgen.py"):
        with open(os.path.join(WS, rel), encoding="utf-8") as f:
            source = f.read()
        for name in ("qwen_edit", "character_dataset", "location_dataset", "character_lib", "location_lib"):
            assert not re.search(r"^\s*(?:import|from)\s+%s\b" % name, source, re.M), (rel, name)


# --- Review Focus 4: the picker's family switch keeps no Qwen-Image-Edit-2511 model (plan R5), in node ---------

PICKER_FAKES = r'''
const NODES = {};
function makeNode(attrs) {
  const n = {children: [], dataset: {}, value: "", checked: false, disabled: false, hidden: false, textContent: ""};
  Object.keys(attrs || {}).forEach(function (k) {
    if (k === "text") { n.textContent = attrs[k]; } else if (k === "data") { n.dataset = attrs[k]; } else { n[k] = attrs[k]; }
  });
  n.appendChild = function (c) { n.children.push(c); return c; };
  n.addEventListener = function () {};
  if (n.id) { NODES["#" + n.id] = n; }
  return n;
}
function el(tag, attrs, kids) {
  const n = makeNode(attrs);
  (kids || []).forEach(function (k) { if (typeof k === "object") { n.appendChild(k); } });
  return n;
}
function makeSelect(id) {
  const s = makeNode({id: id});
  let v = "";
  s.options = [];
  s.appendChild = function (o) { s.options.push(o); return o; };
  Object.defineProperty(s, "value", {get: function () { return v; }, set: function (x) {
    v = s.options.some(function (o) { return o.value === x; }) ? x : ""; }});
  return s;
}
function clear(n) { n.children = []; if (n.options) { n.options = []; } return n; }
function $(selector) { return NODES[selector] || null; }
const document = {querySelectorAll: function (selector) {
  const box = NODES[selector.split(" ")[0]];
  return box ? box.children.filter(function (c) { return c.cls === "se-lora"; }) : [];
}};
let CAP = null;
function capability(name) { return CAP; }
function seedRegistry() { return CAP.registry; }
function seedQwenEntry(id) { return CAP.registry.models.filter(function (m) { return m.id === id; })[0] || null; }
function seedLoraEntry(id) { return CAP.registry.loras.filter(function (l) { return l.id === id; })[0] || null; }
function customLoraForm(prefix) { return makeNode({id: prefix + "-custom"}); }
["ch-cq-qwen-box", "ch-cq-steps", "ch-cq-loras", "ch-cq-qwen-note"].forEach(function (id) { makeNode({id: id}); });
makeSelect("ch-cq-qwen-model");
'''


def test_qcl_review_focus_4_the_family_switch_never_keeps_an_edit_only_model():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    _static, _html, js = _page()
    registry = {"default_model": seedgen.DEFAULT_QWEN_MODEL,
                "models": [{"id": m["id"], "label": m["label"], "family": m["family"], "backend": m["backend"],
                            "steps": m["steps"], "scheduler": m["scheduler"], "multiple": m["multiple"]}
                           for m in seedgen.QWEN_MODELS],
                "loras": [{"id": l["id"], "label": l["label"], "family": l["family"], "default_on": l["default_on"],
                           "default_scale": l["default_scale"], "steps": l["steps"], "scheduler": l["scheduler"],
                           "license": l["license"], "user": False, "trigger": None} for l in seedgen.BUILTIN_QWEN_LORAS]}
    down = {"ok": False, "reason": "not here"}
    script = PICKER_FAKES + _function(js, "  function qwenPicker(prefix, asIs) {") + (
        "const REGISTRY = %s;\nconst PROBES = %s;\n"
        "CAP = {ok: true, registry: REGISTRY, models: PROBES[0]};\n"
        'const p = qwenPicker("ch-cq", false);\n'
        "function look() {\n"
        '  return [p.selection().model, NODES["#ch-cq-qwen-model"].options.map(function (o) { return o.value; }), '
        "p.reason()];\n"
        "}\n"
        "const out = [];\n"
        "PROBES.forEach(function (probe) {\n"
        "  CAP.models = PROBES[0];\n"
        '  p.family = null;\n  p.select("qwen2511-q4", []);\n  p.update();\n  out.push(look());\n'
        '  CAP.models = probe;\n  p.family = "qwen21";\n  p.update();\n  out.push(look());\n'
        "});\n"
        "console.log(JSON.stringify(out));\n"
        % (json.dumps(registry), json.dumps([_probe(), _probe(models={"qwen21-q4": down}),
                                             _probe(models={"qwen21-q4": down, "qwen21-q8": down,
                                                            "qwen21-bf16": down})])))
    proc = subprocess.run([shutil.which("node"), "-e", script], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    every = list(seedgen.QWEN_MODEL_IDS)
    text_models = ["qwen21-q4", "qwen21-q8", "qwen21-bf16"]
    assert json.loads(proc.stdout) == [
        ["qwen2511-q4", every, ""], ["qwen21-q4", text_models, ""],
        ["qwen2511-q4", every, ""], ["qwen21-q8", text_models, ""],
        ["qwen2511-q4", every, ""], ["qwen2511-q4", text_models, FAMILY_REASON]]
````

- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_edit.py 2>&1 | tail -1`

Expected: `6 failed, 8 passed in ...` (QET35, QET36, QCLT28-QCLT30 and Review Focus 4 fail; QCLT31 already passes: it pins an existing invariant; Review Focus 4 fails on its second row, because the family filter of the Qwen stills work keeps an unlisted `qwen2511-q4`: R5).

- [ ] **Step 3: `movie_ui_server.py` (spec 2.9).** 7 Edits.

g. Edit `qwen-agent-workspace/movie_ui_server.py` (the two refusal texts, spec 2.9.1; at :801-802 before this edit). Old:

````python
def _edit_given(body):
    """Qwen edit models QE56: True when a Locations or Characters request names a Qwen edit selection."""
````

New:

````python
CHARACTER_ENGINE_KEPT = ("qwen_model and loras apply only to seed-image characters and to descriptor characters "
                         "created with a Qwen engine; this character was drawn by Z-Image, and Regenerate keeps its "
                         "image engine")
LOCATION_ENGINE_KEPT = ("qwen_model and loras apply only to photo locations and to text locations created with a "
                        "Qwen engine; this location was drawn by Z-Image, and Regenerate keeps its image engine")


def _edit_given(body):
    """Qwen edit models QE56: True when a Locations or Characters request names a Qwen edit selection."""
````

h. Edit `qwen-agent-workspace/movie_ui_server.py` (`character_create_errors`, spec 2.9.2; at :1535-1542 before this edit). Old:

````python
    if _edit_given(body):
        if seed is None:
            errors.append("qwen_model and loras apply only to seed-image characters")
        else:
            error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))[2]
            if error is not None:
                errors.append(error)
    return errors
````

New:

````python
    if _edit_given(body):
        model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
        if error is not None:
            errors.append(error)
        elif seed is None:
            text = seedgen.text_to_image_error(model_id)
            if text is not None:
                errors.append(text)
    return errors
````

i. Edit `qwen-agent-workspace/movie_ui_server.py` (`_h_character_create`, spec 2.9.3; at :1572 before this edit). Old:

````python
    if _edit_given(body) and fields["seed_upload"]:
````

New:

````python
    if _edit_given(body):
````

j. Edit `qwen-agent-workspace/movie_ui_server.py` (`_h_character_regenerate`, spec 2.9.4; at :1691-1696 before this edit). Old:

````python
        if isinstance(source, dict) and source.get("type") == "descriptor":
            errors.append("qwen_model and loras apply only to seed-image characters")
        else:
            error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))[2]
            if error is not None:
                errors.append(error)
````

New:

````python
        descriptor = isinstance(source, dict) and source.get("type") == "descriptor"
        if descriptor and "edit" not in record:
            errors.append(CHARACTER_ENGINE_KEPT)
        else:
            model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
            if error is not None:
                errors.append(error)
            elif descriptor:
                text = seedgen.text_to_image_error(model_id)
                if text is not None:
                    errors.append(text)
````

k. Edit `qwen-agent-workspace/movie_ui_server.py` (`location_create_errors`, spec 2.9.5; at :2189-2196 before this edit). Old:

````python
    if _edit_given(body):
        if not photos:
            errors.append("qwen_model and loras apply only to photo locations")
        else:
            error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))[2]
            if error is not None:
                errors.append(error)
    return errors
````

New:

````python
    if _edit_given(body):
        model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
        if error is not None:
            errors.append(error)
        elif not photos:
            text = seedgen.text_to_image_error(model_id)
            if text is not None:
                errors.append(text)
    return errors
````

l. Edit `qwen-agent-workspace/movie_ui_server.py` (`_h_location_create`, spec 2.9.6; at :2259 before this edit). Old:

````python
    if _edit_given(body) and fields["photo_uploads"]:
````

New:

````python
    if _edit_given(body):
````

m. Edit `qwen-agent-workspace/movie_ui_server.py` (`_h_location_regenerate`, spec 2.9.7; at :2305-2310 before this edit). Old:

````python
        if isinstance(record, dict) and record.get("source") == "text":
            errors.append("qwen_model and loras apply only to photo locations")
        else:
            error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))[2]
            if error is not None:
                errors.append(error)
````

New:

````python
        text_record = isinstance(record, dict) and record.get("source") == "text"
        if text_record and "edit" not in record:
            errors.append(LOCATION_ENGINE_KEPT)
        else:
            model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
            if error is not None:
                errors.append(error)
            elif text_record:
                text = seedgen.text_to_image_error(model_id)
                if text is not None:
                    errors.append(text)
````

- [ ] **Step 4: `index.html` (spec 2.10.1).** 4 Edits.

n. Edit `qwen-agent-workspace/static/movie-ui/index.html` (the Characters engine control and the create picker label, spec 2.10.1 items 1-2; at :309-311 before this edit). Old:

````html
    <ul id="ch-folder-list" class="muted" hidden></ul>
    <div id="ch-cq-qwen-box" class="wide" hidden>
      <label>Qwen edit model (seed-image edits) <select id="ch-cq-qwen-model"></select></label>
````

New:

````html
    <ul id="ch-folder-list" class="muted" hidden></ul>
    <label id="ch-engine-box">Image engine <select id="ch-engine"><option value="zimage" selected>Z-Image</option><option value="qwen">Qwen-Image-2.1</option></select></label>
    <div id="ch-cq-qwen-box" class="wide" hidden>
      <label>Qwen model (seed-image edits; with a descriptor, the Qwen-Image-2.1 stills) <select id="ch-cq-qwen-model"></select></label>
````

o. Edit `qwen-agent-workspace/static/movie-ui/index.html` (the Characters Regenerate label, spec 2.10.1 item 3; at :339 before this edit). Old:

````html
      <label>Qwen edit model for Regenerate <select id="ch-rq-qwen-model"></select></label>
````

New:

````html
      <label>Qwen model for Regenerate <select id="ch-rq-qwen-model"></select></label>
````

p. Edit `qwen-agent-workspace/static/movie-ui/index.html` (the Locations engine control and the create picker label, spec 2.10.1 items 4-5; at :362-364 before this edit). Old:

````html
    <label class="wide">Photos <input id="lo-photos" type="file" multiple accept="image/png,image/jpeg,image/webp"></label>
    <div id="lo-cq-qwen-box" class="wide" hidden>
      <label>Qwen edit model (photo edits) <select id="lo-cq-qwen-model"></select></label>
````

New:

````html
    <label class="wide">Photos <input id="lo-photos" type="file" multiple accept="image/png,image/jpeg,image/webp"></label>
    <label id="lo-engine-box">Image engine <select id="lo-engine"><option value="zimage" selected>Z-Image</option><option value="qwen">Qwen-Image-2.1</option></select></label>
    <div id="lo-cq-qwen-box" class="wide" hidden>
      <label>Qwen model (photo edits; without photos, the Qwen-Image-2.1 stills) <select id="lo-cq-qwen-model"></select></label>
````

q. Edit `qwen-agent-workspace/static/movie-ui/index.html` (the Locations Regenerate label, spec 2.10.1 item 6; at :389 before this edit). Old:

````html
      <label>Qwen edit model for Regenerate <select id="lo-rq-qwen-model"></select></label>
````

New:

````html
      <label>Qwen model for Regenerate <select id="lo-rq-qwen-model"></select></label>
````

- [ ] **Step 5: `app.js`: the picker (spec 2.10.2 as amended by R5).** 2 Edits.

r. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`p.render`'s fallback; at :2190-2195 before this edit). Old:

````js
      let chosen = state.model;
      if (!enabled(chosen)) {
        const first = listed.filter(function (m) { return enabled(m.id); })[0];
        if (enabled(registry.default_model)) { chosen = registry.default_model; }
        else if (first) { chosen = first.id; }
      }
````

New:

````js
      let chosen = state.model;
      // Character/location engine spec 2.10.2 (plan R5): a model the family filter does not list is not kept either.
      if (!enabled(chosen) || ids.indexOf(chosen) < 0) {
        const first = listed.filter(function (m) { return enabled(m.id); })[0];
        if (enabled(registry.default_model) && ids.indexOf(registry.default_model) >= 0) { chosen = registry.default_model; }
        else if (first) { chosen = first.id; }
      }
````

s. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`p.reason`, spec 2.10.2 item 5; at :2271-2272 before this edit). Old:

````js
      if (p.state.model === "as-is") { return ""; }
      if (!models) { return cap.ok === false ? "cannot check the Qwen edit models: " + cap.reason : "checking models…"; }
````

New:

````js
      if (p.state.model === "as-is") { return ""; }
      const limited = seedQwenEntry(p.state.model);
      if (p.family && limited && limited.family !== p.family) {
        return limited.label + " edits a source image and cannot make a picture from text alone; choose a Qwen-Image-2.1 model";
      }
      if (!models) { return cap.ok === false ? "cannot check the Qwen edit models: " + cap.reason : "checking models…"; }
````

- [ ] **Step 6: `app.js`: Characters (spec 2.10.3 as amended by R5).** 5 Edits.

t. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`openCharacter`, spec 2.10.3 item 1; at :2721 before this edit). Old:

````js
    if (res.data.character.source.type === "seed_image") {
````

New:

````js
    if (res.data.character.source.type === "seed_image" || res.data.character.edit) {
````

u. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`updateCharacterButtons`, spec 2.10.3 item 2; at :2734-2745 before this edit). Old:

````js
    const seedOn = FOLDER_BOXES.characters.mode() || $("#ch-seed-file").files.length > 0;
    CHARACTER_PICKER.update();
    show($("#ch-cq-qwen-box"), seedOn);
    const createReason = seedOn ? CHARACTER_PICKER.reason() : "";
    $("#ch-cq-reason").textContent = createReason;
    if (createReason) { $("#ch-create").disabled = true; }
    const seedCharacter = Boolean(S.character && S.character.character.source.type === "seed_image");
    CHARACTER_REGEN_PICKER.update();
    show($("#ch-rq-qwen-box"), seedCharacter);
    const regenReason = seedCharacter ? CHARACTER_REGEN_PICKER.reason() : "";
    $("#ch-rq-reason").textContent = regenReason;
    $("#ch-regenerate").disabled = Boolean(regenReason);
````

New:

````js
    const seedOn = FOLDER_BOXES.characters.mode() || $("#ch-seed-file").files.length > 0;
    // Character/location engine spec 2.10.3 (plan R5): a descriptor create may draw its stills with Qwen-Image-2.1.
    show($("#ch-engine-box"), !seedOn);
    const textQwen = !seedOn && $("#ch-engine").value === "qwen";
    CHARACTER_PICKER.family = textQwen ? "qwen21" : null;
    CHARACTER_PICKER.update();
    show($("#ch-cq-qwen-box"), seedOn || textQwen);
    const createReason = seedOn || textQwen ? CHARACTER_PICKER.reason() : "";
    $("#ch-cq-reason").textContent = createReason;
    if (createReason) { $("#ch-create").disabled = true; }
    const record = S.character ? S.character.character : null;
    const seedCharacter = Boolean(record && record.source.type === "seed_image");
    const qwenCharacter = Boolean(record && record.source.type === "descriptor" && record.edit);
    CHARACTER_REGEN_PICKER.family = qwenCharacter ? "qwen21" : null;
    CHARACTER_REGEN_PICKER.update();
    show($("#ch-rq-qwen-box"), seedCharacter || qwenCharacter);
    const regenReason = seedCharacter || qwenCharacter ? CHARACTER_REGEN_PICKER.reason() : "";
    $("#ch-rq-reason").textContent = regenReason;
    $("#ch-regenerate").disabled = Boolean(regenReason);
````

v. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`createCharacter`'s body, spec 2.10.3 item 3; at :2770-2777 before this edit). Old:

````js
      } catch (err) {
        $("#ch-create-status").textContent = String(err.message);
        return;
      }
      body = {ws: S.ws, name: $("#ch-name").value.trim(), phrase: $("#ch-phrase").value.trim(),
              class_noun: textOrNull("#ch-class"), descriptor: file ? null : textOrNull("#ch-descriptor"),
              trigger: textOrNull("#ch-trigger"), seed: numberOrNull("#ch-seed"), seed_upload: seed, force: false,
              qwen_model: file ? CHARACTER_PICKER.selection().model : null, loras: file ? CHARACTER_PICKER.selection().loras : null};
````

New:

````js
      } catch (err) {
        $("#ch-create-status").textContent = String(err.message);
        return;
      }
      const textQwen = !file && $("#ch-engine").value === "qwen";
      body = {ws: S.ws, name: $("#ch-name").value.trim(), phrase: $("#ch-phrase").value.trim(),
              class_noun: textOrNull("#ch-class"), descriptor: file ? null : textOrNull("#ch-descriptor"),
              trigger: textOrNull("#ch-trigger"), seed: numberOrNull("#ch-seed"), seed_upload: seed, force: false,
              qwen_model: file || textQwen ? CHARACTER_PICKER.selection().model : null, loras: file || textQwen ? CHARACTER_PICKER.selection().loras : null};
````

w. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`setupCharacters`' listener, spec 2.10.3 item 4; at :2803 before this edit). Old:

````js
    $("#ch-seed-file").addEventListener("change", updateCharacterButtons);
````

New:

````js
    $("#ch-seed-file").addEventListener("change", updateCharacterButtons);
    $("#ch-engine").addEventListener("change", updateCharacterButtons);
````

x. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the `#ch-regenerate` handler, spec 2.10.3 item 5; at :2818 before this edit). Old:

````js
      if (S.character.character.source.type === "seed_image") {
````

New:

````js
      if (S.character.character.source.type === "seed_image" || S.character.character.edit) {
````

- [ ] **Step 7: `app.js`: Locations (spec 2.10.4 as amended by R5 and R12).** 6 Edits.

y. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`openLocation`, spec 2.10.4 item 1; at :2933-2934 before this edit). Old:

````js
    if (loc.source === "photos") {
      const e = loc.edit;
````

New:

````js
    if (loc.source === "photos" || loc.edit) {
      const e = loc.edit;
````

z. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`updateLocationButtons`, spec 2.10.4 item 2; at :2950-2961 before this edit). Old:

````js
    const photosOn = photos > 0;
    LOCATION_PICKER.update();
    show($("#lo-cq-qwen-box"), photosOn);
    const createReason = photosOn ? LOCATION_PICKER.reason() : "";
    $("#lo-cq-reason").textContent = createReason;
    if (createReason) { $("#lo-create").disabled = true; }
    const photoLocation = Boolean(S.location && S.location.location.source === "photos");
    LOCATION_REGEN_PICKER.update();
    show($("#lo-rq-qwen-box"), photoLocation);
    const regenReason = photoLocation ? LOCATION_REGEN_PICKER.reason() : "";
    $("#lo-rq-reason").textContent = regenReason;
    $("#lo-regen").disabled = Boolean(regenReason);
````

New:

````js
    const photosOn = photos > 0;
    // Character/location engine spec 2.10.4 (plan R5): a text create may draw its stills with Qwen-Image-2.1.
    show($("#lo-engine-box"), !photosOn);
    const textQwen = !photosOn && $("#lo-engine").value === "qwen";
    LOCATION_PICKER.family = textQwen ? "qwen21" : null;
    LOCATION_PICKER.update();
    show($("#lo-cq-qwen-box"), photosOn || textQwen);
    const createReason = photosOn || textQwen ? LOCATION_PICKER.reason() : "";
    $("#lo-cq-reason").textContent = createReason;
    if (createReason) { $("#lo-create").disabled = true; }
    const loc = S.location ? S.location.location : null;
    const photoLocation = Boolean(loc && loc.source === "photos");
    const qwenLocation = Boolean(loc && loc.source === "text" && loc.edit);
    LOCATION_REGEN_PICKER.family = qwenLocation ? "qwen21" : null;
    LOCATION_REGEN_PICKER.update();
    show($("#lo-rq-qwen-box"), photoLocation || qwenLocation);
    const regenReason = photoLocation || qwenLocation ? LOCATION_REGEN_PICKER.reason() : "";
    $("#lo-rq-reason").textContent = regenReason;
    $("#lo-regen").disabled = Boolean(regenReason);
    $("#lo-desc-save").disabled = qwenLocation && Boolean(regenReason);
````

aa. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`createLocation`'s body, spec 2.10.4 item 3; at :2974-2981 before this edit). Old:

````js
    } catch (err) {
      status.textContent = String(err.message);
      return;
    }
    const res = await api("POST", "/api/locations", {ws: S.ws, name: $("#lo-name").value.trim(),
      description: oneLine("#lo-description") || null, photo_uploads: uploads, trigger: textOrNull("#lo-trigger"),
      seed: numberOrNull("#lo-seed"), force: false,
      qwen_model: uploads.length ? LOCATION_PICKER.selection().model : null, loras: uploads.length ? LOCATION_PICKER.selection().loras : null});
````

New:

````js
    } catch (err) {
      status.textContent = String(err.message);
      return;
    }
    const textQwen = !uploads.length && $("#lo-engine").value === "qwen";
    const res = await api("POST", "/api/locations", {ws: S.ws, name: $("#lo-name").value.trim(),
      description: oneLine("#lo-description") || null, photo_uploads: uploads, trigger: textOrNull("#lo-trigger"),
      seed: numberOrNull("#lo-seed"), force: false,
      qwen_model: uploads.length || textQwen ? LOCATION_PICKER.selection().model : null, loras: uploads.length || textQwen ? LOCATION_PICKER.selection().loras : null});
````

bb. Edit `qwen-agent-workspace/static/movie-ui/app.js` (`setupLocations`' listener, spec 2.10.4 item 4; at :2989 before this edit). Old:

````js
    $("#lo-photos").addEventListener("change", updateLocationButtons);
````

New:

````js
    $("#lo-photos").addEventListener("change", updateLocationButtons);
    $("#lo-engine").addEventListener("change", updateLocationButtons);
````

cc. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the `#lo-desc-save` regenerate body, spec 2.10.4 item 5 as amended by R12; at :2996-3001 before this edit). Old:

````js
          !(await askConfirm("Regenerate the dataset of " + loc.name + " with this description?" + loraLossNote(loc)))) { return; }
      const res = loc.source === "photos"
        ? await api("PATCH", "/api/locations/" + enc(loc.name), {ws: S.ws, description: oneLine("#lo-desc-edit")})
        : await api("POST", "/api/locations/" + enc(loc.name) + "/regenerate",
                    {ws: S.ws, description: oneLine("#lo-desc-edit"), force: $("#lo-force").checked});
````

New:

````js
          !(await askConfirm("Regenerate the dataset of " + loc.name + " with this description?" + loraLossNote(loc)))) { return; }
      const regen = {ws: S.ws, description: oneLine("#lo-desc-edit"), force: $("#lo-force").checked};
      if (loc.source === "text" && loc.edit) { const pick = LOCATION_REGEN_PICKER.selection(); regen.qwen_model = pick.model; regen.loras = pick.loras; }
      const res = loc.source === "photos"
        ? await api("PATCH", "/api/locations/" + enc(loc.name), {ws: S.ws, description: oneLine("#lo-desc-edit")})
        : await api("POST", "/api/locations/" + enc(loc.name) + "/regenerate", regen);
````

dd. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the `#lo-regen` handler, spec 2.10.4 item 6; at :3012 before this edit). Old:

````js
      if (S.location.location.source === "photos") {
````

New:

````js
      if (S.location.location.source === "photos" || S.location.location.edit) {
````

- [ ] **Step 8: Run the movie-UI Qwen tests to see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_edit.py 2>&1 | tail -1 && /usr/bin/python3 -m py_compile movie_ui_server.py && echo py39 ok && node --check static/movie-ui/app.js && echo node ok`

Expected: `14 passed in ...`; `py39 ok`; `node ok` (skip the node check when `node` is absent).

- [ ] **Step 9: Verify Task 4.** About 9 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_qwen_stills.py tests/test_movie_ui_shots_zimage.py tests/test_movie_ui_seedgen.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_seedfolder.py tests/test_movie_ui_critic.py tests/test_movie_ui_outpaint.py tests/test_location_ui.py tests/test_movie_ui_builder.py tests/test_movie_ui_actions.py tests/test_movie_ui_http.py 2>&1 | tee ../../cq2-baseline/ui-c4.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../cq2-baseline/ui-c4-failures.txt; tail -1 ../../cq2-baseline/ui-c4.log; comm -13 ../../cq2-baseline/full-base-failures.txt ../../cq2-baseline/ui-c4-failures.txt
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git status --short -- .
```

Expected: `25 failed, 376 passed, ... in ...` at about the planning replay's free disk, then nothing from `comm` (every failure is one of the 25 `tests/test_movie_ui_http.py` batch-fork lines of the base list, which depend on the 20 GiB disk reserve; with more free disk fewer of them fail and `passed` grows by the same number); QET33-QET39, QST15-QST24, SZ11-SZ18, SOT27, ICT24, the custom-LoRA page tests and every `len(srv.ROUTES) == 68` pin pass unedited; ` M movie_ui_server.py`, ` M static/movie-ui/app.js`, ` M static/movie-ui/index.html`, ` M tests/test_movie_ui_qwen_edit.py`.

- [ ] **Step 10: Commit C4.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && git add movie_ui_server.py static/movie-ui/index.html static/movie-ui/app.js tests/test_movie_ui_qwen_edit.py && git diff --cached --name-only | wc -l && git commit -m "movie-ui: an Image engine choice (Z-Image / Qwen-Image-2.1) for descriptor characters and text locations, with the server's relaxed rules (qwen engine for characters and locations C4)" -m "The server accepts a Qwen-Image-2.1 selection on descriptor/text creates and on regenerates of Qwen-made records (400 for qwen2511, 409 when unavailable); the page adds the two engine controls and limits the pickers to the qwen21 family through the existing family filter. Spec docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md, Sections 2.9-2.10." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `4`, one commit, and its sha.

- [ ] **Step 11: Verify at C4: the full suite, the review and the hand-off.**
  1. Run the full suite, about 21 minutes:

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/cq2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../cq2-baseline/full-c4.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../cq2-baseline/full-c4-failures.txt; tail -1 ../../cq2-baseline/full-c4.log; comm -13 ../../cq2-baseline/full-base-failures.txt ../../cq2-baseline/full-c4-failures.txt
```

     Expected: `F failed, P+37 passed, K skipped, ... in ...` (C3's count plus Task 4's 5; expected `28 failed, 3141 passed, 2 skipped`; R11), then nothing from `comm`. A `comm` line in a file no task touches: rerun that file three times; green each time is a flake, to be reported and not fixed; red is a stop-and-report.
  2. The `design-reviewer` agent reviews C1, C2+C3 and C4 before the work is declared done. A review fix to any `PIPELINE_FILES` member gets its own `test_mut26` BASELINE commit right after it (Global Constraints); `movie_ui_batch.py` and `movie_ui_lib.py` are not edited (if a fix seems to need them, stop and report).
  3. The PR merges with a merge commit, never squash or rebase, so the C2 sha that `BASELINE` names survives.
  4. Hand live checks QCLL1-QCLL9 (spec Section 7) and these two plan checks to the user; nobody accesses macstudio.
     - **QCLL10 (R6, the self-check blind spot).** On QCLL2's three Qwen descriptor characters, count the `char_01` stills whose `reference_attempts` entry says kept but which visibly miss a detail the descriptor states (age, hair, clothing, markings). More than one in three means the self-comparison gate is too weak and a descriptor-match check (spec D5) should get its own spec.
     - **QCLL11 (R5, the picker switch).** Characters: choose a seed image, pick `Qwen-Image-Edit-2511 q4 (Lightning)`, remove the seed and set Image engine to Qwen-Image-2.1: the picker lists only the three Qwen-Image-2.1 models and shows `Qwen-Image-2.1 q4` (or the first available one); Create queues a job whose argv carries `--qwen-model qwen21-...`. The same on Locations with photos.

---

## Self-review

**1. Spec coverage.**

| Spec | Where |
|---|---|
| 0.4.1, 2.1 `TEXT_TO_IMAGE_FAMILY`, `text_to_image_error` | Task 1 Step 3 b-c; QCLT1 |
| 0.4.2, 2.2 `text_to_image_problem`, `text_jobs`, `run_text_jobs`, docstring | Task 1 Step 3 d-e; QCLT1-QCLT5 (R4) |
| 0.4.3, 2.3 `location_lib` rule and docstring | Task 1 Step 7; QCLT6, QET15 |
| 0.4.4, 2.4 `location_dataset` (constants, `_child_spec`, `_render`, `_run_qwen_text`, `_record`, `create`, `_regenerate`, docstring) | Task 1 Step 8; QCLT7-QCLT14, QET14, Review Focus 3 |
| 0.4.5, 2.5 `bin/location` | Task 1 Step 9; QCLT15 |
| 0.4.6, 2.6 `character_lib` rule | Task 2 Step 3; QCLT16, QET23 |
| 0.4.7, 2.7 `character_dataset` (all of 2.7.1-2.7.9) | Task 2 Step 4; QCLT17-QCLT26, QET21, Review Focus 1, 2, 5 |
| 0.4.8, 2.8 `bin/character` | Task 2 Step 5; QCLT27 |
| 0.4.9, 2.9 the server | Task 4 Step 3; QCLT28, QCLT29, QCLT31, QET35, QET36 |
| 0.4.10, 2.10 the page | Task 4 Steps 4-7 (R5, R12); QCLT30, Review Focus 4 |
| 3 messages, 4 error handling | QCLT7, QCLT10, QCLT13, QCLT14, QCLT17-QCLT20, QCLT22, QCLT23, QCLT26, QCLT28, QCLT29, Review Focus 1-5 |
| 5 memory and VLM sequencing | QCLT7, QCLT9 (`server_calls`, floors), QCLT17, QCLT18, QCLT20 (event order), QCLT26 and Review Focus 1 (detached restore), Review Focus 2 (check after restore) |
| 6.5 existing tests edited | Task 1 Step 5 f, h, i; Task 2 Step 1 a, c; Task 3; Task 4 Step 1 a-e |
| QCLK1 option off unchanged | QCLT11, QCLT25, QCLT24b, QCLT13; the unedited suites in Task 1 Step 11, Task 2 Step 7, Task 4 Step 9 |
| QCLK2-QCLK6 | QCLT17; QCLT7-QCLT9; QCLT18-QCLT21; QCLT17/QCLT26/Review Focus 1-2; QCLT10, QCLT22, QCLT28, QCLT29, Review Focus 4 (R5) |
| QCLK7, QCL-AC6 | Task 3 Step 6, Task 4 Step 11.1 (R11); the 3.9 compiles in Tasks 1, 2 and 4 |
| QCLK8, QCL-AC7, Section 7 | Task 4 Step 11.4 (with QCLL10, QCLL11) |
| 8 spec Review Focus | 1: QCLT17-QCLT20, QCLT26; 2: R6, QCLL10; 3: QCLT4, QCLL1; 4: QCLT24b, QCLT25, QCLT13 (a record without `edit` never reaches `memory_floor(data["edit"]...)`); 5: QCLT12, QCLT24 (R6 Q2 default); 6: `test_k13`, `test_vlc1_*`, LD16, LD17 unedited (Task 2 Step 7); 7: Review Focus 4 |
| Plan rules: commit order, BASELINE, untouched `movie_ui_batch.py` / `movie_ui_lib.py`, merge commit, design review | Global Constraints; Tasks 1-4; R2, R3 |
| Q1-Q6 | Q1: R6, QCLT17 (`identity_score` of the self-check); Q2: QCLT12, QCLT24; Q3: `review` stays seed-only (QCLT17 needs no terminal); Q4: QCLT17 (every edit seeded 5), QCLT18 (the edits keep the character seed after a retry); Q5: QCLT20 (`char_01.png` stays); Q6: documented only |

Non-goals (spec 0.5) stay untouched: no global default engine, no location reference still, no Qwen stills LoRA, no review stop on the Qwen path, no two-source with Qwen, no custom `user-*` LoRAs on records, no image critic on these datasets, no change to `movie_ui_lib.py`, `movie_ui_batch.py`, `bin/ltx-movie`, `job_vlm`, `content_safety.py`, `seed_edit_mflux_child.py` or training.

**2. Step scan.** No step says TBD, TODO, "similar to", "handle errors" or "add tests". Every Edit carries its exact old and new text, every run its command and expected summary. Every code block was applied and run during the planning replay; the table says which runs were not.

**3. Type and name consistency.**
- `qwen_edit.run_text_jobs(model_id, loras, items, width, height, skill, log_path)` is called with the same argument order by `location_dataset._run_qwen_text` and `character_dataset.run_text_child`; both pass `spec["jobs"]` (items with `prompt`, `seed`, `output_path`, `width`, `height`) and map `Unavailable` and a failure text to `DatasetError` the way `_run_registry_edit` does.
- The spec dict of a Qwen text round is `{"jobs", "skill", "edit": {"qwen_model": <id>, "loras": [{"id", "scale"}]}}` in both modules; `qwen_edit.memory_floor` gets the model ID string (`spec["edit"]["qwen_model"]`, `edit_model`), and `_build_dataset` reads `data["edit"]["qwen_model"]["id"]` from the record, as today.
- `qwen_text` means "Qwen engine on a text-made dataset" everywhere: computed from the options at create and from `"edit" in data` at regenerate and in `_build_dataset`.
- `ENGINE_KEPT` (both CLIs, one `%s`), `TWO_SOURCE_QWEN`, `TEXT_SKILL` (`character_qwen_text`, `location_qwen_text`), `CHARACTER_ENGINE_KEPT` / `LOCATION_ENGINE_KEPT` (server) equal the tests' literals `CHARACTER_KEPT` / `LOCATION_KEPT` / `TWO_SOURCE_QWEN` / `NO_TEXT` and spec Section 3.
- The page's `.family` values (`"qwen21"` or `null`) are the registry's family names, the same as `seedgen.TEXT_TO_IMAGE_FAMILY` and `STILLS_PICKER.family`.

**3b. Pins.** Every existing assertion the plan edits is named in a step (Editing house rule). Not edited, and verified passing in the replay: `NEW_PY`, QET11, `test_cl_t34`, QET33, QET37, QET38, QET39, QST19-QST24, SOT27, ICT24, `test_qet24`, `tests/test_location_golden.py`, `tests/test_vlm_lifecycle.py` (bar its base-list `test_bt30`), every `len(srv.ROUTES) == 68`.

**4. Review Focus.** Five uncovered inputs are pinned (the Review Focus section), one test each in the owning task.

## Risks and failure modes (not changed by this plan; for the reviewer)

- **The `char_01` gate is a self-comparison** (R6). A Qwen still that misses the descriptor passes, and the 23 edits then copy the wrong person faithfully. QCLL2 and QCLL10 measure how often.
- **The zero-reference mflux call is unproven on this host's mflux 0.24.0** (spec F1, the stills plan's R15). No unit test runs mflux. If `QwenImage21Edit.generate_image(image_paths=[])` is refused, the first Qwen location ends with `Error: Qwen-Image-2.1 q4 child exited <code>: <the child's last line>; log: <path>` (exit 1, VLM restored, record `dataset`) and the first Qwen character with the same text at its first reference attempt (no retry: a child failure is not a retry reason). QCLL1 is the gate; the Qwen stills feature's QSL1 tests the same call.
- **2 to 4 VLM stop/start cycles per Qwen character** instead of 1 (spec 5). Each start is a model load; QCLL6 measures it. The pre-existing behaviour that a `wait_for_vlm` timeout in `finally` replaces an in-flight exception is kept (spec F4).
- **A hand-run `--regenerate` without options moves a q8 or bf16 character or location to q4** (Q2, F7): consistent with seed-image and photo records; the UI always sends its picker.
- **Older checkouts refuse the new records** (Q6): a host running a checkout from before this feature over a library written by a newer one gets `edit: only a ... records an edit model` for Qwen-made descriptor/text records.
- **Disk reserve.** At about 11-15 GiB free, the 25 batch-fork tests of `tests/test_movie_ui_http.py` fail at base on the 20 GiB reserve; Step 0.2's list tells them apart from regressions.
