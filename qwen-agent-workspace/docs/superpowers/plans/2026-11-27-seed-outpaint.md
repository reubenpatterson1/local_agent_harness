# Seed Outpaint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An opt-in `bin/ltx-movie --seed-outpaint` that renders every clip at a fixed 1024x576 for a seed of any shape: Phase 0 scales a seed within 3% of 16:9, and otherwise places it in the middle of a 16:9 canvas, fills the bands with blurred edge pixels, lets one Qwen edit extend the scene into them and pastes the original back over the centre; `seed-conformed.png` then replaces the seed for every later phase. A Compose checkbox sends the flag. Flag off is byte-identical.

**Architecture:**
- `ltx_image_fit.conform_plan` is the pure placement maths (`none`, `scale` or `outpaint`, with the band boxes).
- One new module, `seed_conform.py` (stdlib and `ltx_image_fit` at import, PIL inside functions): the canvas, the feathered paste-back, the centre and band metrics, the outpaint judge for the image critic and `conform_seed`, which runs the one Qwen job through the caller's `qwen_edit` module and caches it in `seed_conform.json`.
- `image_critic.judge_image` gains `prompt=None` and `edit_with_critic` gains `judge=None`; both defaults are byte-identical.
- `bin/ltx-movie` loads `seed_conform.py` by path only with the flag; `phase0_seed` branches to `_phase0_seed_outpaint` right after its header, so the flag-off body is unchanged. The dry run mirrors it and never loads `seed_conform.py`.
- The movie UI adds a field, a flag, argv, V1 rule 12g and rule 7's relaxation, a batch level, group, merge rule and two copied files, and a checkbox. The server never imports or names `seed_conform` or `image_critic`.

**Tech Stack:**
- `python3` = `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` (3.13.0, pytest 8.3.4, PIL 12.3.0), run as `python3 -m pytest -q -p no:cacheprovider <files>` from `WS`.
- `/usr/bin/python3` (3.9.6) for the 3.9 compile checks.
- `node` at `/opt/homebrew/bin/node` for `node --check` and the Review Focus 5 composeFields run.
- Stdlib and PIL. No new dependency.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-11-27-seed-outpaint-design.md`, commit `ba3bea5` on branch `seed-outpaint` (base `564fe10`, Merge PR #34). The user approved it as written, with the open-question defaults: Q1 the outpaint seed is `--image-seed`; Q2 no LoRAs on the outpaint; Q3 `CENTRE_DIFF_MAX = 20.0`, `BAND_CHANGE_MIN = 6.0`; Q4 the critic stays shots-only; Q5 Phase 0 never stops the story server for memory; Q6 the rule-7 relaxation admits exactly 1024x576.

Every Edit below is located by its old text, never by a line number. The line numbers given with each Edit and in the Files lists are those of the file just before that edit (at `ba3bea5` for the first edit of a file), for orientation only.

**Planning replay (done while writing this plan).** Every new file and Edit below was applied by script to a scratch clone of `ba3bea5` outside the worktree (`$S/so-replay`) and run there; then this rendered plan itself was applied in document order (every Create, Edit, script, run and commit) to a fresh clone, `$S/so-v`, with the full suite at C3 and C5; the final text was applied once more to `$S/so-v2` (full suites skipped). In both passes all 60 Edits matched exactly once, the five commits held 6, 4, 1, 15 and 1 files, and the two trees were identical apart from the two pinned shas. The results are in the table; each step's Expected line repeats its own. R11 (one test, and Step 4f moved after the loop) was replayed afterwards on a copy of `8493417` (Task 4 Steps 1 and 3-6, 19 Edits matched once): `8 failed` red, `8 passed` green, the previous Step 4 merge fails only the new test, and `tests/test_movie_ui_batch.py`, `test_movie_ui_extra_refs.py`, `test_movie_ui_qwen_edit.py` and `test_movie_ui_shots_zimage.py` fail only their Step 8 pins. The R11 pin-set and C5 counts are the earlier measured counts plus that one passing test.

| Stage | Result |
|---|---|
| Base `ba3bea5`, full suite | `28 failed, 2991 passed, 2 skipped` (11.3 GiB free): exactly the 28 lines of `$S/ic-baseline/full-base-failures.txt` |
| Task 1 red / after `ltx_image_fit` and `seed_conform` / green | `1 error` (collection) / `2 failed, 18 passed` / `20 passed` (`41 passed` with `tests/test_image_critic.py`); the Task 1 verify set `75 passed` |
| Task 2 red / green | `9 failed` / `9 passed`; the Task 2 set at C2 `1 failed, 235 passed` (`test_mut26`, by design) |
| Task 3 | `test_mut26` `1 failed, 11 deselected` before, `12 passed` after |
| Full suite at C3 | `28 failed, 3020 passed, 2 skipped`: exactly the base list |
| Task 4 red / green | `8 failed` / `8 passed`; the pin set `14 failed, 142 passed` before the pins (13 pins and `test_cl_t34`), `1 failed, 155 passed` after (`test_cl_t34`, by design) |
| Task 5 | `test_cl_t34` `1 failed` before, `14 passed` (the whole file) after |
| Full suite at C5 | `29 failed, 3026 passed, 2 skipped` before R11: the base list plus `tests/test_fleet_vision.py::test_vt23_large_run_is_refused_from_its_headers_alone`, a one-off flake in a file no task touches (`13 passed` on each of three reruns); expected with R11's one added test and without the flake: `28 failed, 3028 passed, 2 skipped` |

The 28 base failures are environmental and fail the same way at `564fe10`: 25 `tests/test_movie_ui_http.py` batch-fork tests and `tests/test_vlm_lifecycle.py::test_bt30_fork_jobs_record_their_vlm_policy` (the 20 GiB batch-fork disk reserve; 11-12 GiB were free), `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and `tests/test_story_engine.py::test_rst62_import_sets`.

## Global Constraints

Exact values from the spec (section in brackets). Every task's requirements include this section.

**Geometry** [0.2, 2.1, 2.5]
- The target is fixed: video 1024x576 (`SEED_OUTPAINT_SIZE = (1024, 576)`, `SEED_OUTPAINT_CELLS = 144`), stills 2048x1152, the story-model copy 1024x576. `derive_video_dims` is bypassed for geometry; its 1:3 to 3:1 check and message are kept (`_seed_geometry`).
- `ltx_image_fit.SCALE_TOLERANCE_PCT = 3`: a seed whose fit gaps are each at most 3% of their edge is `scale` (cover, crop the sliver); exactly 16:9 is `none`; anything else is `outpaint`.
- The default outpaint model is `SEED_OUTPAINT_MODEL = "qwen21-q4"`; `--seed-edit-model ID` replaces it; the outpaint never gets LoRAs (Q2).

**`seed_conform` constants** [2.2] `SCHEMA = "ltx-movie.seed-conform.v1"`, `SKILL = "ltx_movie_seed_outpaint"`, `TARGET = (1024, 576)`, `STILL = (2048, 1152)`, `OUTPAINT_PROMPT = "extend the scene to fill the empty areas, keep the subject unchanged"`, `PROMPT_VERSION = 1`, `CONFORM_VERSION = 1`, `EDGE_STRIP_PX = 4`, `FILL_BLUR_RADIUS = 24`, `FEATHER_PX = 32`, `CENTRE_INSET_PX = 16`, `CENTRE_DIFF_MAX = 20.0`, `BAND_CHANGE_MIN = 6.0`, `PIXEL_FAIL_SCORE = 2`, and `FILES` (`outpaint-canvas.png`, `outpaint-original.png`, `outpaint.pending.png`, `outpaint-qwen.png`, `outpaint-judge.png`). `OUTPAINT_JUDGE_PROMPT` is the spec's exact text (SOT6 pins it).

**Files** [2.5] `<story>/seed-conformed.png` (2048x1152), `<story>/seed_conform.json`, `<story>/seed_conform_work/`, `<story>/seed_downscaled.png` (1024x576). `args.seed_image` points at `seed-conformed.png` after Phase 0 and `args.seed_image_original` holds the user's path.

**Record** [2.3.6] `seed_conform.json` keys, in this order: `schema`, `created`, `status`, `action`, `source`, `source_sha256`, `source_width`, `source_height`, `target`, `still`, `extension_share`, `bands`, `prompt`, `prompt_version`, `conform_version`, `seed`, `label`, `qwen_model`, `loras`, `steps`, `scheduler`, `critic`, `critic_verdict`, `centre_diff`, `centre_flag`, `band_change`, `band_flag`, `seconds`, `output`, `output_sha256`, `error`. The outpaint cache key is `qe.settings(model, loras)` plus `source_sha256`, `target`, `still`, `prompt_version`, `conform_version`, `seed` and `critic` (`None` or `{"rounds", "pass_score"}`); `created` is never a key item.

**Messages** [3] (byte-exact; the code blocks carry them)
- `seed_conform`: `SELECTION_ERROR`, `MEMORY_ERROR`, `FAILED_ERROR`, `BLOCKED_ERROR`, `CENTRE_WARNING`, `BAND_WARNING` (spec Section 3; SOT6-SOT11 check them); stdout `seed outpaint: reusing <path> (same seed image, model, seed and settings)` · `seed outpaint: <generator text>; 1024x576; seed <n>; prompt: <OUTPAINT_PROMPT>` · `seed outpaint: <path> (<s> s; centre difference <c>, band change <b>)` · `seed outpaint: waiting up to 600 s for the story server to come back` · `seed outpaint: warning: the story server did not come back within 600 s; Phase 1 may not reach it` · every critic line prefixed `seed outpaint: `.
- The judge: defects `centre redrawn (difference <c> > 20.0)` · `blurred band left (change <b> < 6.0)`; reason `a pixel check failed; the VLM was not asked`; `JudgeError` `the outpaint is <w>x<h>, not 1024x576`; failure `<label> returned a <w>x<h> picture, not 1024x576`.
- `bin/ltx-movie` stderr: `Error: --seed-outpaint needs --seed-image` · `Error: --seed-outpaint needs <path>, which this workspace does not have` · `Error: --seed-outpaint renders at 1024x576; omit --video-width/--video-height or give 1024 and 576` · `Error: <conform_seed error>` · `Error: cannot write the downscaled seed copy to <path>: <e>` · `SEED_OUTPAINT_MEMORY_WARNING` and `SEED_OUTPAINT_CAP_WARNING`. Stdout: the plan line, the OK line, `Panels: decided at Phase 2, after the Phase 0 seed outpaint`, `seed outpaint: decided at Phase 0 (Pillow not importable in this interpreter)` and the dry-run paragraph.
- movie UI: `seed outpaint must be true or false` · `the seed outpaint needs a seed image` · `the seed outpaint renders at 1024x576: leave the resolution empty or set it to 1024x576`.

**Commit order** [Plan; binding]
- C1 (Task 1): `ltx_image_fit.py`, `seed_conform.py`, `image_critic.py`, `tests/test_seed_conform.py`, the `NEW_PY` and QET11 pins. No pinned file: every test outside the base list passes.
- C2 (Task 2): `bin/ltx-movie`, `tests/test_ltx_movie_seed_outpaint.py`, the `NEW_PY` and QET11 pins. `bin/ltx-movie` is a `PIPELINE_FILES` member, so at C2 `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fails by design; every other test outside the base list passes.
- C3 (Task 3): test-only; `test_mut26`'s `BASELINE` becomes C2's full sha, computed by a script at run time. Message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the seed-outpaint hooks commit`.
- C4 (Task 4): `movie_ui_lib.py`, `movie_ui_batch.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, the help fixture, `tests/test_movie_ui_outpaint.py` and the table pins. `movie_ui_batch.py` is pinned by `tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged` (`git diff --quiet acf6be3d...`), so at C4 `test_cl_t34` fails by design; every other test outside the base list passes.
- C5 (Task 5): test-only; `test_cl_t34`'s `COPY_FILES` and `FIELD_LEVELS` literals gain the new entries and its three sha strings become the full sha of the last commit touching `movie_ui_batch.py` (C4), computed by a script at run time. Message: `tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the seed-outpaint movie UI commit`.
- **The allowed failures at every step** are the 28 lines of `$S/so-baseline/full-base-failures.txt` (Step 0.2; the same 28 as `$S/ic-baseline/full-base-failures.txt`), plus `test_mut26` at C2 only and `test_cl_t34` at C4 only. Anything else is a stop-and-report.
- **The BASELINE rule.** Never amend, rebase or squash C2 once C3 exists. Any later commit that changes `bin/ltx-movie` (or any `PIPELINE_FILES` member), review fixes included, is followed at once by its own test-only `BASELINE` commit (message `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the seed-outpaint <what> commit`), made with Task 3 Step 3's script with `ef99facfc4331d41325decec3f9b16a2c8e0b818` replaced by the current `BASELINE` sha and `(image critic hooks)` by the current last label.
- **The batch-pin rule.** Never amend, rebase or squash C4 once C5 exists. Any later commit that changes `movie_ui_batch.py` is followed at once by its own test-only `test_cl_t34` re-pin commit (Task 5 Step 4's script with the current pinned sha in place of `acf6be3d34c367335d0a494baf627ab859bfb59d`).
- The PR merges with a merge commit (as PRs #32-#34 did), never squash or rebase, so the C2 and C4 shas survive.

**Safety and scope**
- Flag off is byte-identical (K1): without `--seed-outpaint`, `bin/ltx-movie` never loads `seed_conform.py`; the movie-ui argv, V1 and merges are unchanged for fields whose `seed_outpaint` is not `True`.
- `movie_ui_server.py`, `movie_ui_lib.py`, `movie_ui_seedgen.py`, `movie_ui_batch.py` and `movie_ui_seedfolder.py` never import or name the `seed_conform` module or `image_critic` (SOT27; the record file name `seed_conform.json` in `COPY_FILES` is not the module, R4).
- Unchanged: `qwen_edit.py`, `character_dataset.py`, `bin/seed-edit`, `job_vlm`, `vlm_preflight`, `vlm_postflight`, `phase_release_story_server`, `scripts/deploy`. `tests/test_image_critic.py`, `tests/test_ltx_image_fit.py`, `tests/test_vlm_lifecycle.py`, `tests/test_movie_ui_critic.py`, `tests/test_ltx_movie_offline.py`, `tests/test_ltx_movie_shots_seed.py` and `tests/test_ltx_movie_seed_edit.py` pass unedited.
- [F8] `seed_conform.py` and the three new test files join `NEW_PY`, so `test_mut25` forbids `urllib`, `load_module(`, `shell=True`, `match` statements and `X | None` annotations in them. The tests load `bin/ltx-movie` with `exec_module`.
- [2.7] `index.html` and `app.js` gain no `https?://`, `\son[a-z]+=`, `style=`, `\bconfirm\(`, `innerHTML`, `\balert\(`, `\bprompt\(`, `\beval\(`, `new Function`. `app.css` is unchanged.
- Python 3.9: every added line compiles on `/usr/bin/python3` 3.9.6 (no `match`, no `X | Y`, `%` formatting).
- Nobody accesses macstudio. Live checks SOL1-SOL8 are the user's to run.

**House rules**
- **Checkout.** `S` = `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`, git root = `$S/so-wt`, `WS` = `$S/so-wt/qwen-agent-workspace`, branch `seed-outpaint`. Shell variables do not persist between commands and the shell is zsh, so every command block below starts with its own `cd` and spells its paths out.
- **Git.** Never `git stash`, `reset`, `checkout`, `switch`, `amend`, `rebase` or `push`. Stage only the paths a task names and check `git diff --cached --name-only` (paths carry the `qwen-agent-workspace/` prefix) before committing. Each paragraph of a commit message is its own `-m`; the last `-m` is `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. macOS `wc -l` pads its count with spaces (`       6` reads as `6`). The full suite leaves an untracked `agent/__pycache__/` outside `WS`; never stage it (every status check below is scoped to `WS` with `-- .`).
- **Editing.** Change tracked files only with the Edit tool, or the Write tool for a new file. The two exceptions are Task 3 Step 3 and Task 5 Step 4, whose shas are known only at run time: they run the scripts given there. An Edit's old text is whole lines and occurs exactly once; if it does not match, stop and report. Code blocks are copied byte for byte (four-backtick fences; the closing fence is not part of the text). `bin/ltx-movie` keeps mode 100755.
- **Existing assertions.** No existing assertion is edited except in the pin steps of Tasks 1, 2, 3, 4 and 5, which name every one. If any other existing test newly fails, stop and report.

## Plan rulings (where the spec was ambiguous or collided with a pin)

- **R1 (the chained dry-run command, L29d).** Spec 2.5.9 rewrites `phase2_cmd += ["--seed-image", args.seed_image]` into a one-line conditional, but `tests/test_ltx_movie_offline.py` L29d counts that exact text (`text.count('phase2_cmd += ["--seed-image", args.seed_image]') == 1`) and SOT19 requires the file to pass unedited. The line stays, and an `if getattr(args, "seed_outpaint", False): phase2_cmd[-1] = _seed_conform_paths(paths["story_dir"])["conformed"]` follows it, before the unchanged Phase 1c override. The command is the spec's.
- **R2 (`FakeQE`'s bands).** Spec 6.1's `FakeQE` replaces "every band pixel" but `run_jobs` is not given the plan. It reads `outpaint-original.png`, which `conform_seed` writes beside the canvas, and recomputes `conform_plan`. With `failure` set it writes nothing and reports the job `failed` with `seconds` None, as the real `run_jobs` does.
- **R3 (`FAKE_COMPOSE`).** `composeFields` now calls `composeOutpaintActive()`, which the node prelude `FAKE_COMPOSE` of `tests/test_movie_ui_shots_zimage.py` does not define, so SZ17, ICT23 and XRT23 (all three run `_compose_page_code()`) throw `ReferenceError`. `FAKE_COMPOSE` gains one line, `function composeOutpaintActive() { return false; }`, under spec 6.4's last C4 bullet (a test that fails only because the page gained this entry).
- **R4 (SOT27 against 2.8.3).** 2.8.3 puts `"seed_conform.json"` into `movie_ui_batch.COPY_FILES`, while SOT27 forbids the text `seed_conform` in that file. SOT27 forbids the module name: `re.search(r"seed_conform(?!\.json)", source)` must find nothing, and `movie_ui_batch.py` holds exactly the two `COPY_FILES` mentions.
- **R5 (more table pins and the help fixture).** The stub workspace's `bin/ltx-movie --help` prints `tests/fixtures/movie_ui/ltx-movie-help-current.txt`, so V1 rule 18 and MU14's `all(supported.values())` need `--seed-outpaint` there; the fixture gains it (as `8f0e273` added `--critic`). Besides 6.4's list, these pins fail only because the tables gained the entry and get the same treatment: MUT3's `current - old` set and `len(supported) == 33` (`tests/test_movie_ui_builder.py`), MU14's `== 33` (`tests/test_movie_ui_http.py`), `batch.GROUPS[1]` (`tests/test_movie_ui_extra_refs.py`) and `batch.GROUPS` (`tests/test_movie_ui_qwen_edit.py`).
- **R6 (the dry run's Phase 0 section).** Instead of nesting an if/else inside the existing section (which would re-indent its `print`), the outpaint section is a new `if getattr(args, "seed_image", None) and getattr(args, "seed_outpaint", False):` block in front of it and the existing `if` becomes `elif`; the flag-off body is byte-identical.
- **R7 (layout).** The `FIELD_FLAGS` line (138 columns as one line), `batch.GROUPS`, `batch.FIELD_LEVELS` and `COPY_FILES["stills"]` wrap onto a second line; every tuple and dict keeps the spec's order. `_print_seed_outpaint_plan` goes right before `_print_dry_run_plan` (the spec names no place).
- **R8 (the reuse check).** `conform_seed` reads `old.get("status")`, `old.get("action")` and `old.get("output_sha256")`, so a hand-edited record never raises; `make_judge` writes `outpaint-judge.png` with `_save_png_atomic`.
- **R9 (SOT15, SOT19, SOT20 details).** SOT15's "WS patched to a temp copy without it" patches `WS` to an empty directory and calls `_resolve_seed_outpaint` directly (an earlier resolver would fail first in a partial workspace). SOT19's "same three lines": today's `phase0_seed` prints two stdout lines (the header and the OK line), which the test pins. SOT20's shots case repatches `_qwen_edit` to `test_ltx_movie_shots_seed._FakeShotsQwenEdit`, because the dry run's `_resolve_seed_edit` and `_print_shots_seed_plan` need `MODEL_IDS`, `cli_selection` and `multiple`, which `FakeQE` does not have.
- **R10 (task numbers).** The spec's Task 2 (C2, C3) is this plan's Tasks 2 and 3; the spec's Task 3 (C4, C5) is Tasks 4 and 5.
- **R11 (the batch merge's key order; resolved).** The first spec text cleared `seed_outpaint` only inside the loop (the `width`/`height` branch and the `seed_upload`-None branch), so a variant `{"width": 704, "height": 448, "seed_outpaint": True}` kept the flag with no seed (V1 rule 12g then refused the cell) while the reverse key order cleared it. Spec 2.8.4 now clears it once, after the loop, whenever `fork["seed_upload"]` is None (Task 4 Step 4f), and the two in-loop clears are gone: every SOT25 case gives the same fork as before. `test_sot25_batch_merge_ignores_key_order` pins both orders. This was listed under Risks until this revision.

## Review Focus

Five inputs the spec implies but its SOT list does not exercise, most likely to bite first. Each is pinned by a test in the task that owns the code (the test names start `test_so_review_focus_`).

1. **A phone photo with EXIF rotation.** The plan line, the canvas, the record's size and the work copy must use the oriented size (a 200x100 JPEG with orientation 6 is a 100x200 portrait). Test: `test_so_review_focus_1_an_exif_rotated_seed` (Task 2).
2. **The same seed uploaded again under another name.** The cache keys on the bytes, not the path, so a re-upload must reuse the outpaint (no Qwen call) and keep every downstream still reusable. Test: `test_so_review_focus_2_the_same_bytes_under_another_path_reuse_the_outpaint` (Task 1).
3. **Ctrl-C or a cancel during the Qwen edit.** The interrupt propagates, and neither `seed-conformed.png` nor a record is left behind for a rerun to trust; the rerun makes exactly one new call. Test: `test_so_review_focus_3_an_interrupted_outpaint_leaves_nothing_to_reuse` (Task 1).
4. **The smallest seeds at the aspect limits** (64x192 and 192x64). The fitted seed and the centre metric's inset box stay non-empty and the still is 2048x1152. Test: `test_so_review_focus_4_the_smallest_seeds_at_the_aspect_limits` (Task 1).
5. **The Compose box ticked, then hidden** (size radio, no upload, no-stills mode, an old `bin/ltx-movie`), and a seed folder. `composeFields` must send `seed_outpaint: true` only while the box can show, a seed folder included (`seed_upload: null`; the server checks rule 12g per row). Test: `test_so_review_focus_5_compose_fields_sends_the_flag_only_when_the_box_shows` (Task 4, run in node).

---

## Step 0: snapshot and baseline (controller; no code)

- [ ] **Step 0.1: Compressed snapshot (house rule) and disk.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad && tar -czf so-snapshot-pre-c1.tgz so-wt && ls -l so-snapshot-pre-c1.tgz && git -C so-wt log -1 --format=%s && git -C so-wt status --short | wc -l && df -h /System/Volumes/Data | tail -1
```

Expected: the archive exists (a few MB); `docs: seed outpaint implementation plan`; `0`; the free-space line (11-12 GiB were free during planning).

- [ ] **Step 0.2: Record the baseline failures of the full suite.** About 21 minutes. Let it finish before Task 1 Step 1 writes anything: several tests read other test files while they run.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && mkdir -p ../../so-baseline && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../so-baseline/full-base.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../so-baseline/full-base-failures.txt; tail -1 ../../so-baseline/full-base.log; diff ../../so-baseline/full-base-failures.txt ../../ic-baseline/full-base-failures.txt && echo SAME
```

Expected at about 11-15 GiB free: `28 failed, 2991 passed, 2 skipped`, then `SAME`. With 21 GiB or more free the 26 disk-reserve failures disappear and `diff` prints them; that is fine, the new file is the list. **This file is the allowed-failure list for every task.**

---

### Task 1: the plan maths, `seed_conform.py` and the critic parameters (commit C1; spec 2.1-2.4, 6.1; SOT1-SOT14; Review Focus 2-4)

**Files:**
- Modify `qwen-agent-workspace/ltx_image_fit.py`: the docstring's no-crop paragraph (:8), `PAD_TOLERANCE_PX` (:39), after `derive_video_dims` (:107).
- Create `qwen-agent-workspace/seed_conform.py`.
- Modify `qwen-agent-workspace/image_critic.py`: `judge_image` (:112-117), `edit_with_critic`'s signature and docstring (:260, :265), the judge call in `judge_phase` (:370).
- Create `qwen-agent-workspace/tests/test_seed_conform.py`.
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py` (`NEW_PY`, :222-223) and `qwen-agent-workspace/tests/test_qwen_edit.py` (QET11's tail, :405-406).
- Pinned files touched: none.

**Interfaces:**
- Consumes (existing): `ltx_image_fit.fit_pad_px(src_w, src_h, width, height) -> (new_w, new_h, pad)`, `ltx_image_fit.load_oriented_rgb(path) -> RGB image`, `ltx_image_fit.MIN_CELLS`/`MAX_CELLS`; `qwen_edit.settings(model_id, loras)`, `label(model_id)`, `memory_floor(model_id, references=1)`, `generator_text(model_id, loras)`, `selection_problem(model_id, loras)`, `wait_for_memory(floor, label, tag)`, `run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job") -> (results, failure)`, `Unavailable`; `image_critic.PASS_SCORE`, `DEFAULT_ROUNDS`, `JudgeError`, `_cd()`, `critic_seed`; the tests' `test_image_critic.FakeCD`, `Env`, `verdict` and `movie_ui_testutil.WS`.
- Produces:
  - `ltx_image_fit.SCALE_TOLERANCE_PCT = 3`; `ltx_image_fit.conform_plan(src_w, src_h, width, height) -> {"action": "none"|"scale"|"outpaint", "scaled": [w, h], "crop": [x0, y0, x1, y1] | None, "offset": [x, y] | None, "bands": [{"side", "box"}], "extension_share": float}`; ValueError (derive_video_dims's text) outside 1:3 .. 3:1.
  - `seed_conform.conform_seed(src_path, files, plan, seed, qe=None, model_id=None, loras=(), critic=None, rounds=None, say=None) -> (error: str | None, record: dict)`, with `files = {"conformed", "record", "work"}` (Task 2's `_seed_conform_paths`); `seed_conform.sha256_file(path)`, `build_canvas(img, plan)`, `render_plain(img, action)`, `feather_mask(size, sides)`, `compose(qwen, img)`, `centre_diff(qwen, canvas, plan)`, `band_change(qwen, canvas, plan)`, `make_judge(critic, img, plan, canvas, original_png, work_dir)`; the constants of Global Constraints and the six message constants.
  - `image_critic.judge_image(path, seed_path=None, prompt=None)`; `image_critic.edit_with_critic(..., say=None, judge=None)`, `judge(path, job) -> verdict dict`.
  - For Task 2's tests: `test_seed_conform.FakeQE` (attributes `problem`, `wait_error`, `make`, `failure`, `outcome`, `out_size`, recorders `log` and `calls`, each call a dict with `model_id`, `loras`, `jobs`, `size`, `skill`, `work_dir`, `noun`), `test_seed_conform._seed(path, size, shade=0) -> path`, `test_seed_conform._paint_bands(canvas, plan, seed) -> image`.

- [ ] **Step 1: Write the failing tests.** Create `qwen-agent-workspace/tests/test_seed_conform.py` with exactly this content:

````python
"""Tests for the seed outpaint's plan maths and module (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md,
Section 6.1: SOT1-SOT14): ltx_image_fit.conform_plan, seed_conform's canvas, paste-back, metrics, record, cache,
failures, warnings and critic hookup, image_critic's prompt / judge parameters, and seed_conform's import hygiene.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py

Rules (spec 6.1): FakeQE stands in for qwen_edit: the real settings, label, memory_floor, generator_text and
Unavailable, and recorders for selection_problem, wait_for_memory and run_jobs. Seeds are synthetic gradient PNGs
with no pure-black pixel. SOT12(d) runs the real image_critic with test_image_critic's FakeCD. No test loads a
model, contacts a server or starts a process other than the importtime child of SOT14. Stdlib, PIL and pytest.
"""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import types

import pytest
from PIL import Image, ImageChops, ImageStat

import movie_ui_testutil as mt  # noqa: F401  (puts the workspace on sys.path)
import ltx_image_fit as fit
import seed_conform as sc
import image_critic
import qwen_edit
import test_image_critic as ict

WS = mt.WS
W, H = 1024, 576
UNC = [{"id": "uncensored", "scale": 1.0}]
RECORD_KEYS = ["schema", "created", "status", "action", "source", "source_sha256", "source_width", "source_height",
               "target", "still", "extension_share", "bands", "prompt", "prompt_version", "conform_version", "seed",
               "label", "qwen_model", "loras", "steps", "scheduler", "critic", "critic_verdict", "centre_diff",
               "centre_flag", "band_change", "band_flag", "seconds", "output", "output_sha256", "error"]
JUDGE_PROMPT_TEXT = (
    "You get two images. The first is the original photo; the second is a wider 16:9 picture made by an AI image "
    "editor, which placed the original photo in the middle and painted new scenery around it to fill the frame. "
    "Check how well the new scenery continues the original. Defects to look for: the people, animals or main "
    "subject differ from the first image (a changed face, body, clothing or pose); a visible seam, edge, frame "
    "line, colour step or brightness step around the original area; a horizon, floor line, wall or other straight "
    "edge that breaks or jumps where the original meets the new scenery; a blurred, smeared, flat or empty band "
    "along the top, bottom, left or right side; repeated or mirrored copies of the subject or of objects; new "
    "people or body parts with anatomy errors (extra, missing or fused limbs, warped faces or hands). Ignore the "
    "art style, and do not count new scenery as a defect for being different from what you expected, as long as "
    "it continues the original naturally. Reply with only a JSON object with three keys. \"score\": an integer "
    "from 1 to 10 for how seamlessly and correctly the picture extends the original, where 10 means a viewer could "
    "not tell the picture was extended, 7 means only small flaws a viewer would not notice at a glance, and 4 or "
    "less means an obvious seam, band, broken line, changed subject or body defect. \"defects\": a list of at most "
    "8 short phrases, one per defect you see, such as \"seam above the head\" (an empty list when there is none). "
    "\"reason\": one sentence.")


def _seed(path, size, shade=0):
    """A synthetic seed PNG of size: a horizontal gradient (R 30..190, G 100 + shade, B 190..30), no black pixel."""
    row = Image.new("RGB", (256, 1))
    row.putdata([(30 + i * 160 // 255, 100 + shade, 190 - i * 160 // 255) for i in range(256)])
    row.resize(size, Image.Resampling.BILINEAR).save(path, format="PNG")
    return path


def _paint_bands(canvas, plan, seed):
    """canvas with every band pixel of plan set to (seed % 256, 90, 140): an edit that changed only the bands."""
    out = canvas.copy()
    for band in plan["bands"]:
        out.paste((seed % 256, 90, 140), tuple(band["box"]))
    return out


def _same(a, b):
    return a.size == b.size and ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None


def _open(path):
    with Image.open(path) as img:
        return img.convert("RGB")


def _colours(img):
    """The set of distinct pixel values of img."""
    return set(c for _n, c in img.getcolors(img.width * img.height))


class FakeQE(object):
    """Spec 6.1's qwen_edit stand-in. run_jobs writes, per outcome ("ok" by default), a PNG of out_size at the job's
    output_path: the job's source canvas with every band pixel set to (seed % 256, 90, 140), or make(canvas, seed)
    when make is set; "blocked" writes nothing; when failure is set nothing is written, the job is "failed" and
    failure is returned. The bands come from conform_plan of the outpaint-original.png that conform_seed writes
    beside the canvas (plan ruling R2)."""
    Unavailable = qwen_edit.Unavailable

    def __init__(self):
        self.log, self.calls = [], []
        self.problem = self.wait_error = self.make = self.failure = None
        self.outcome, self.out_size = "ok", (W, H)
        for name in ("settings", "label", "memory_floor", "generator_text"):
            setattr(self, name, getattr(qwen_edit, name))

    def selection_problem(self, model_id, loras):
        self.log.append(("selection_problem", model_id, list(loras)))
        return self.problem

    def wait_for_memory(self, floor, label, tag="seed-edit"):
        self.log.append(("wait_for_memory", floor, label, tag))
        if self.wait_error is not None:
            raise self.wait_error

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.log.append(("run_jobs",))
        self.calls.append({"model_id": model_id, "loras": list(loras), "jobs": [dict(j) for j in jobs],
                           "size": (width, height), "skill": skill, "work_dir": work_dir, "noun": noun})
        results = []
        for job in jobs:
            if self.failure is not None:
                results.append({"n": job["n"], "output_path": job["output_path"], "status": "failed",
                                "seconds": None})
                continue
            if self.outcome == "ok":
                canvas = _open(job["source"])
                if self.make is not None:
                    out = self.make(canvas, job["seed"])
                else:
                    original = _open(os.path.join(os.path.dirname(job["source"]), sc.FILES["original"]))
                    out = _paint_bands(canvas, fit.conform_plan(original.width, original.height, W, H), job["seed"])
                if out.size != self.out_size:
                    out = out.resize(self.out_size)
                out.save(job["output_path"], format="PNG")
            result = {"n": job["n"], "output_path": job["output_path"], "status": self.outcome, "seconds": 4.5}
            if on_result is not None:
                on_result(dict(result))
            results.append(result)
        return results, self.failure


@pytest.fixture
def env(monkeypatch, tmp_path):
    """HOME and the user-LoRA registry under tmp_path; returns {"tmp", "qe", "files", "seed"(size) -> path}."""
    tmp = os.path.realpath(str(tmp_path))
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    monkeypatch.setenv("SEED_EDIT_USER_LORAS", os.path.join(tmp, "no-user-loras.json"))
    story = os.path.join(tmp, "story")
    files = {"conformed": os.path.join(story, "seed-conformed.png"),
             "record": os.path.join(story, "seed_conform.json"),
             "work": os.path.join(story, "seed_conform_work")}
    return {"tmp": tmp, "qe": FakeQE(), "files": files,
            "seed": lambda size, shade=0: _seed(os.path.join(tmp, "seed-%dx%d-%d.png" % (size[0], size[1], shade)),
                                                size, shade)}


def _conform(env, size=(1600, 1200), seed=0, model="qwen21-q4", loras=(), critic=None, rounds=None, shade=0):
    path = env["seed"](size, shade)
    plan = fit.conform_plan(size[0], size[1], W, H)
    return sc.conform_seed(path, env["files"], plan, seed, qe=env["qe"], model_id=model, loras=loras,
                           critic=critic, rounds=rounds)


def _record_file(env):
    with open(env["files"]["record"], encoding="utf-8") as f:
        return json.load(f)


# --- SOT1: conform_plan values ----------------------------------------------------------------------------------

def _outpaint(scaled, offset, bands, share):
    return {"action": "outpaint", "scaled": scaled, "crop": None, "offset": offset,
            "bands": [{"side": s, "box": b} for s, b in bands], "extension_share": share}


def _plain(action, scaled, crop):
    return {"action": action, "scaled": scaled, "crop": crop, "offset": None, "bands": [], "extension_share": 0.0}


SOT1_TABLE = (
    ((1600, 1200), _outpaint([768, 576], [128, 0], [("left", [0, 0, 128, 576]), ("right", [896, 0, 1024, 576])],
                             0.25)),
    ((1000, 1000), _outpaint([576, 576], [224, 0], [("left", [0, 0, 224, 576]), ("right", [800, 0, 1024, 576])],
                             0.4375)),
    ((1080, 1920), _outpaint([324, 576], [350, 0], [("left", [0, 0, 350, 576]), ("right", [674, 0, 1024, 576])],
                             0.6836)),
    ((600, 1800), _outpaint([192, 576], [416, 0], [("left", [0, 0, 416, 576]), ("right", [608, 0, 1024, 576])],
                            0.8125)),
    ((1800, 600), _outpaint([1024, 341], [0, 117], [("top", [0, 0, 1024, 117]), ("bottom", [0, 458, 1024, 576])],
                            0.408)),
    ((2520, 1080), _outpaint([1024, 439], [0, 68], [("top", [0, 0, 1024, 68]), ("bottom", [0, 507, 1024, 576])],
                             0.2378)),
    ((1920, 1080), _plain("none", [1024, 576], [0, 0, 1024, 576])),
    ((1024, 576), _plain("none", [1024, 576], [0, 0, 1024, 576])),
    ((1600, 920), _plain("scale", [1024, 589], [0, 6, 1024, 582])),
    ((994, 576), _plain("scale", [1024, 593], [0, 8, 1024, 584])),
    ((993, 576), _outpaint([993, 576], [15, 0], [("left", [0, 0, 15, 576]), ("right", [1008, 0, 1024, 576])],
                           0.0303)),
    ((1024, 559), _plain("scale", [1055, 576], [15, 0, 1039, 576])),
    ((1024, 558), _outpaint([1024, 558], [0, 9], [("top", [0, 0, 1024, 9]), ("bottom", [0, 567, 1024, 576])],
                            0.0312)),
)


def test_sot1_conform_plan_values():
    for size, want in SOT1_TABLE:
        assert fit.conform_plan(size[0], size[1], W, H) == want, size


# --- SOT2: boundaries and range ---------------------------------------------------------------------------------

def test_sot2_boundaries_and_range():
    assert fit.SCALE_TOLERANCE_PCT == 3
    assert [fit.conform_plan(w, h, W, H)["action"] for w, h in ((994, 576), (1024, 559), (993, 576), (1024, 558))] \
        == ["scale", "scale", "outpaint", "outpaint"]
    assert fit.conform_plan(600, 1800, W, H)["action"] == "outpaint"
    assert fit.conform_plan(1800, 600, W, H)["action"] == "outpaint"
    for w, h in ((599, 1800), (1800, 599)):
        with pytest.raises(ValueError) as got:
            fit.conform_plan(w, h, W, H)
        with pytest.raises(ValueError) as want:
            fit.derive_video_dims(w, h)
        assert str(got.value) == str(want.value), (w, h)


# --- SOT3: tiling -----------------------------------------------------------------------------------------------

def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_sot3_tiling():
    rng = random.Random(2027)
    done = {"none": 0, "scale": 0, "outpaint": 0}
    while sum(done.values()) < 2000:
        w, h = rng.randint(64, 6000), rng.randint(64, 6000)
        if w * 5 > h * 15 or w * 15 < h * 5:
            continue
        plan = fit.conform_plan(w, h, W, H)
        done[plan["action"]] += 1
        if plan["action"] == "none":
            assert w * H == h * W, (w, h)
            continue
        fw, fh = plan["scaled"]
        if plan["action"] == "scale":
            x0, y0, x1, y1 = plan["crop"]
            assert (x1 - x0, y1 - y0) == (W, H) and 0 <= x0 and 0 <= y0 and x1 <= fw and y1 <= fh, (w, h)
            gw, gh, _pad = fit.fit_pad_px(w, h, W, H)
            assert 100 * (W - gw) <= 3 * W and 100 * (H - gh) <= 3 * H, (w, h)
            continue
        x, y = plan["offset"]
        boxes = [[x, y, x + fw, y + fh]] + [b["box"] for b in plan["bands"]]
        assert sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) == W * H, (w, h)
        for b in boxes:
            assert 0 <= b[0] < b[2] <= W and 0 <= b[1] < b[3] <= H, (w, h, b)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                assert not _overlap(boxes[i], boxes[j]), (w, h, boxes)
    assert done["scale"] > 0 and done["outpaint"] > 0


# --- SOT4: the canvas -------------------------------------------------------------------------------------------

def test_sot4_the_canvas(env):
    for size in ((1600, 1200), (2520, 1080)):
        img = _open(env["seed"](size))
        plan = fit.conform_plan(size[0], size[1], W, H)
        canvas = sc.build_canvas(img, plan)
        assert canvas.size == (W, H) and canvas.mode == "RGB"
        x, y = plan["offset"]
        fw, fh = plan["scaled"]
        scaled = img.resize((fw, fh), Image.Resampling.LANCZOS)
        assert _same(canvas.crop((x, y, x + fw, y + fh)), scaled), size
        k = sc.EDGE_STRIP_PX
        strips = {"top": (0, 0, fw, k), "bottom": (0, fh - k, fw, fh), "left": (0, 0, k, fh),
                  "right": (fw - k, 0, fw, fh)}
        for band in plan["bands"]:
            region = canvas.crop(tuple(band["box"]))
            assert (0, 0, 0) not in _colours(region), (size, band)
            band_mean = ImageStat.Stat(region).mean
            strip_mean = ImageStat.Stat(scaled.crop(strips[band["side"]])).mean
            assert all(abs(a - b) <= 30 for a, b in zip(band_mean, strip_mean)), (size, band, band_mean, strip_mean)


# --- SOT5: the paste-back ---------------------------------------------------------------------------------------

def test_sot5_the_paste_back(env):
    img = _open(env["seed"]((1600, 1200)))
    qwen = Image.new("RGB", (W, H), (10, 200, 60))
    out = sc.compose(qwen, img)
    assert out.size == (2048, 1152)
    fw2, fh2, _pad = fit.fit_pad_px(1600, 1200, 2048, 1152)
    assert (fw2, fh2) == (1536, 1152)
    x2, y2 = (2048 - fw2) // 2, 0
    f = sc.FEATHER_PX
    inset = (x2 + f, y2 + f, x2 + fw2 - f, y2 + fh2 - f)
    fitted = img.resize((fw2, fh2), Image.Resampling.LANCZOS)
    assert _same(out.crop(inset), fitted.crop((f, f, fw2 - f, fh2 - f)))
    assert _colours(out.crop((0, 0, x2, 1152))) == {(10, 200, 60)}
    assert _colours(out.crop((x2 + fw2, 0, 2048, 1152))) == {(10, 200, 60)}
    mask = sc.feather_mask((fw2, fh2), ["left", "right"])
    ramp = [int(round(255.0 * (i + 1) / (f + 1))) for i in range(f)]
    assert ramp[0] == 8 and ramp[-1] == 247 and ramp == sorted(ramp)
    assert [mask.getpixel((i, 600)) for i in range(f + 1)] == ramp + [255]
    assert [mask.getpixel((fw2 - 1 - i, 600)) for i in range(f + 1)] == ramp + [255]
    assert [mask.getpixel((700, j)) for j in (0, 1, fh2 - 1)] == [255, 255, 255]
    corner = sc.feather_mask((100, 100), ["top", "left"])
    assert corner.getpixel((0, 0)) == 8 and corner.getpixel((0, 50)) == 8 and corner.getpixel((50, 0)) == 8
    assert corner.getpixel((5, 2)) == ramp[2]


# --- SOT6: metrics and constants --------------------------------------------------------------------------------

def test_sot6_metrics_and_constants(env):
    img = _open(env["seed"]((1600, 1200)))
    plan = fit.conform_plan(1600, 1200, W, H)
    canvas = sc.build_canvas(img, plan)
    assert sc.centre_diff(canvas.copy(), canvas, plan) == 0.0 and sc.band_change(canvas.copy(), canvas, plan) == 0.0
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    shifted = canvas.copy()
    shifted.paste(canvas.crop((x, y, x + fw, y + fh)).point(lambda v: v + 60), (x, y))
    assert abs(sc.centre_diff(shifted, canvas, plan) - 60.0) <= 0.5
    assert sc.band_change(shifted, canvas, plan) == 0.0
    assert (sc.SCHEMA, sc.SKILL, sc.TARGET, sc.STILL) == ("ltx-movie.seed-conform.v1", "ltx_movie_seed_outpaint",
                                                          (1024, 576), (2048, 1152))
    assert sc.OUTPAINT_PROMPT == "extend the scene to fill the empty areas, keep the subject unchanged"
    assert (sc.PROMPT_VERSION, sc.CONFORM_VERSION, sc.EDGE_STRIP_PX, sc.FILL_BLUR_RADIUS) == (1, 1, 4, 24)
    assert (sc.FEATHER_PX, sc.CENTRE_INSET_PX, sc.CENTRE_DIFF_MAX, sc.BAND_CHANGE_MIN) == (32, 16, 20.0, 6.0)
    assert sc.PIXEL_FAIL_SCORE == 2
    assert sc.FILES == {"canvas": "outpaint-canvas.png", "original": "outpaint-original.png",
                        "stage": "outpaint.pending.png", "qwen": "outpaint-qwen.png", "judge": "outpaint-judge.png"}
    assert sc.OUTPAINT_JUDGE_PROMPT == JUDGE_PROMPT_TEXT


# --- SOT7: none and scale ---------------------------------------------------------------------------------------

def test_sot7_none_and_scale(env):
    files = env["files"]
    for size, action in (((1920, 1080), "none"), ((1600, 920), "scale")):
        path = env["seed"](size)
        plan = fit.conform_plan(size[0], size[1], W, H)
        error, record = sc.conform_seed(path, files, plan, 0)
        assert error is None and record == _record_file(env)
        assert list(record) == RECORD_KEYS
        assert (record["status"], record["action"], record["seed"], record["qwen_model"]) == ("ok", action, None,
                                                                                            None)
        assert record["output"] == "seed-conformed.png" and record["output_sha256"] == sc.sha256_file(
            files["conformed"])
        img = _open(path)
        if action == "none":
            want = img.resize((2048, 1152), Image.Resampling.LANCZOS)
        else:
            s = max(2048 / 1600, 1152 / 920)
            sw, sh = max(2048, round(1600 * s)), max(1152, round(920 * s))
            left, top = (sw - 2048) // 2, (sh - 1152) // 2
            want = img.resize((sw, sh), Image.Resampling.LANCZOS).crop((left, top, left + 2048, top + 1152))
        assert _same(_open(files["conformed"]), want), size
        assert not os.path.exists(files["work"])
    assert env["qe"].log == []


# --- SOT8: outpaint ---------------------------------------------------------------------------------------------

def test_sot8_outpaint(env, capsys):
    qe, files = env["qe"], env["files"]
    error, record = _conform(env, seed=5, loras=UNC)
    assert error is None
    assert [e[0] for e in qe.log] == ["selection_problem", "wait_for_memory", "run_jobs"]
    assert qe.log[1] == ("wait_for_memory", qwen_edit.memory_floor("qwen21-q4", 1), "Qwen-Image-2.1 q4", "ltx-movie")
    (call,) = qe.calls
    canvas_png = os.path.join(files["work"], "outpaint-canvas.png")
    assert call["jobs"] == [{"n": 1, "seed": 5, "prompt": sc.OUTPAINT_PROMPT, "source": canvas_png,
                             "stage_path": os.path.join(files["work"], "outpaint.pending.png"),
                             "output_path": os.path.join(files["work"], "outpaint-qwen.png")}]
    assert (call["model_id"], call["loras"], call["size"], call["skill"], call["noun"], call["work_dir"]) == (
        "qwen21-q4", UNC, (1024, 576), "ltx_movie_seed_outpaint", "outpaint", files["work"])
    assert _open(files["conformed"]).size == (2048, 1152)
    assert record["output_sha256"] == sc.sha256_file(files["conformed"])
    assert list(record) == RECORD_KEYS and record == _record_file(env)
    plan = fit.conform_plan(1600, 1200, W, H)
    assert record["extension_share"] == plan["extension_share"] == 0.25 and record["bands"] == ["left", "right"]
    settings = qwen_edit.settings("qwen21-q4", UNC)
    assert (record["status"], record["action"], record["prompt"], record["seed"], record["label"]) == (
        "ok", "outpaint", sc.OUTPAINT_PROMPT, 5, "Qwen-Image-2.1 q4")
    assert (record["qwen_model"], record["loras"], record["steps"], record["scheduler"]) == (
        settings["qwen_model"], settings["loras"], settings["steps"], settings["scheduler"])
    assert (record["centre_diff"], record["centre_flag"], record["band_flag"], record["seconds"]) == (
        0.0, False, False, 4.5)
    assert record["band_change"] > sc.BAND_CHANGE_MIN and record["critic"] is None and record["error"] is None
    assert capsys.readouterr().out.splitlines() == [
        "seed outpaint: %s; 1024x576; seed 5; prompt: %s" % (qwen_edit.generator_text("qwen21-q4", UNC),
                                                              sc.OUTPAINT_PROMPT),
        "seed outpaint: %s (4.5 s; centre difference 0.0, band change %.1f)" % (files["conformed"],
                                                                               record["band_change"])]


# --- SOT9: the cache --------------------------------------------------------------------------------------------

class _CacheCritic(object):
    """A minimal image_critic for SOT9: edit_with_critic runs the Qwen batch and nothing else."""
    PASS_SCORE = 7
    JudgeError = image_critic.JudgeError

    def _cd(self):
        return types.SimpleNamespace(VLM_WAIT_S=600, story_server_state=lambda: "STOPPED",
                                     vlm_ready=lambda: False, wait_for_vlm=lambda s: True)

    def edit_with_critic(self, qe, model_id, loras, jobs, width, height, skill, work_dir, **kw):
        return qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, noun=kw["noun"])


def test_sot9_the_cache(env, capsys, monkeypatch):
    qe, files = env["qe"], env["files"]
    error, first = _conform(env)
    assert error is None and len(qe.calls) == 1
    conformed = open(files["conformed"], "rb").read()
    capsys.readouterr()
    error, again = _conform(env)
    assert error is None and len(qe.calls) == 1 and again == first
    assert capsys.readouterr().out == "seed outpaint: reusing %s (same seed image, model, seed and settings)\n" % (
        files["conformed"])
    assert open(files["conformed"], "rb").read() == conformed

    def one_call(change, **kw):
        before = len(qe.calls)
        change()
        error, _record = _conform(env, **kw)
        assert error is None and len(qe.calls) == before + 1, kw
        error, _record = _conform(env, **kw)
        assert error is None and len(qe.calls) == before + 1, kw

    def nothing():
        pass

    one_call(nothing, shade=20)
    one_call(nothing, shade=20, seed=7)
    one_call(nothing, shade=20, seed=7, model="qwen21-q8")
    one_call(nothing, shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(lambda: monkeypatch.setattr(sc, "PROMPT_VERSION", 2), shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(lambda: monkeypatch.setattr(sc, "CONFORM_VERSION", 2), shade=20, seed=7, model="qwen21-q8", loras=UNC)
    one_call(nothing, shade=20, seed=7, model="qwen21-q8", loras=UNC, critic=_CacheCritic(), rounds=2)
    one_call(lambda: os.remove(files["conformed"]), shade=20, seed=7, model="qwen21-q8", loras=UNC,
             critic=_CacheCritic(), rounds=2)

    def touch():
        with open(files["conformed"], "ab") as f:
            f.write(b"x")

    one_call(touch, shade=20, seed=7, model="qwen21-q8", loras=UNC, critic=_CacheCritic(), rounds=2)


# --- SOT10: failures --------------------------------------------------------------------------------------------

def test_sot10_failures(env):
    qe, files = env["qe"], env["files"]
    label = "Qwen-Image-2.1 q4"
    memory = qwen_edit.Unavailable("only 3.0 GiB available after waiting 600 s; Qwen-Image-2.1 q4 needs 20 GiB; free "
                                   "memory and retry")
    cases = (("problem", "X is unavailable: y", sc.SELECTION_ERROR % "X is unavailable: y", "failed",
              "X is unavailable: y", 0),
             ("wait_error", memory, sc.MEMORY_ERROR % memory, "failed", str(memory), 0),
             ("failure", "Qwen-Image-2.1 q4 child exited 1: boom",
              sc.FAILED_ERROR % "Qwen-Image-2.1 q4 child exited 1: boom", "failed",
              "Qwen-Image-2.1 q4 child exited 1: boom", 1),
             ("outcome", "blocked", sc.BLOCKED_ERROR % label, "blocked", None, 1),
             ("out_size", (1000, 576), sc.FAILED_ERROR % "Qwen-Image-2.1 q4 returned a 1000x576 picture, not 1024x576",
              "failed", "Qwen-Image-2.1 q4 returned a 1000x576 picture, not 1024x576", 1))
    for seed, (attr, value, text, status, recorded, runs) in enumerate(cases, start=1):
        fresh = FakeQE()
        env["qe"] = fresh
        error, _record = _conform(env, seed=100 + seed)
        assert error is None and os.path.isfile(files["conformed"])
        setattr(fresh, attr, value)
        before = len(fresh.calls)
        error, record = _conform(env, seed=seed)
        assert error == text, attr
        assert not os.path.exists(files["conformed"]), attr
        assert (record["status"], record["error"]) == (status, recorded), attr
        assert record == _record_file(env) and list(record) == RECORD_KEYS, attr
        assert len(fresh.calls) - before == runs, attr
        assert not os.path.exists(os.path.join(files["work"], "outpaint.pending.png")), attr
    assert qe.calls == []


# --- SOT11: warnings --------------------------------------------------------------------------------------------

def test_sot11_warnings(env, capsys):
    qe, files = env["qe"], env["files"]
    plan = fit.conform_plan(1600, 1200, W, H)
    qe.make = lambda canvas, seed: canvas
    error, record = _conform(env, seed=1)
    assert error is None and record["band_flag"] is True and record["centre_diff"] == 0.0
    assert record["centre_flag"] is False and record["band_change"] == 0.0
    lines = capsys.readouterr().out.splitlines()
    assert sc.BAND_WARNING % (0.0, 6.0, files["conformed"]) in lines
    assert lines[-1] == "seed outpaint: %s (4.5 s; centre difference 0.0, band change 0.0)" % files["conformed"]
    x, y = plan["offset"]
    fw, fh = plan["scaled"]

    def inverted(canvas, seed):
        out = _paint_bands(canvas, plan, seed)
        out.paste(ImageChops.invert(canvas.crop((x, y, x + fw, y + fh))), (x, y))
        return out

    qe.make = inverted
    error, record = _conform(env, seed=2)
    assert error is None and record["centre_flag"] is True and record["band_flag"] is False
    assert record["centre_diff"] > sc.CENTRE_DIFF_MAX
    lines = capsys.readouterr().out.splitlines()
    assert sc.CENTRE_WARNING % (record["centre_diff"], 20.0, files["conformed"]) in lines
    assert not [line for line in lines if "barely changed" in line]


# --- Review Focus 2: the same seed bytes under another path reuse the outpaint ------------------------------------

def test_so_review_focus_2_the_same_bytes_under_another_path_reuse_the_outpaint(env, capsys):
    qe, files = env["qe"], env["files"]
    path = env["seed"]((1600, 1200))
    plan = fit.conform_plan(1600, 1200, W, H)
    error, first = sc.conform_seed(path, files, plan, 0, qe=qe, model_id="qwen21-q4")
    assert error is None and len(qe.calls) == 1
    renamed = os.path.join(env["tmp"], "uploads", "renamed.png")
    os.makedirs(os.path.dirname(renamed))
    shutil.copyfile(path, renamed)
    capsys.readouterr()
    error, again = sc.conform_seed(renamed, files, plan, 0, qe=qe, model_id="qwen21-q4")
    assert error is None and len(qe.calls) == 1 and again == first
    assert capsys.readouterr().out.startswith("seed outpaint: reusing ")


# --- Review Focus 3: an interrupted outpaint leaves nothing a rerun could reuse -----------------------------------

def test_so_review_focus_3_an_interrupted_outpaint_leaves_nothing_to_reuse(env):
    qe, files = env["qe"], env["files"]
    error, _record = _conform(env, seed=1)
    assert error is None and os.path.isfile(files["conformed"])

    def interrupt(canvas, seed):
        raise KeyboardInterrupt()

    qe.make = interrupt
    with pytest.raises(KeyboardInterrupt):
        _conform(env, seed=2)
    assert not os.path.exists(files["conformed"]) and not os.path.exists(files["record"])
    qe.make = None
    error, record = _conform(env, seed=2)
    assert error is None and record["status"] == "ok" and len(qe.calls) == 3


# --- Review Focus 4: the smallest seeds at the aspect limits --------------------------------------------------------

def test_so_review_focus_4_the_smallest_seeds_at_the_aspect_limits(env):
    for size in ((64, 192), (192, 64)):
        error, record = _conform(env, size=size, seed=size[0])
        assert error is None and record["action"] == "outpaint", size
        assert _open(env["files"]["conformed"]).size == (2048, 1152), size
        assert record["centre_diff"] == 0.0 and record["band_flag"] is False, size


# --- SOT12: the critic hookup -----------------------------------------------------------------------------------

class _CriticCD(object):
    VLM_WAIT_S = 600

    def __init__(self, log, state, ready, wait_ok):
        self.log, self.state, self.ready, self.wait_ok = log, state, ready, wait_ok

    def story_server_state(self):
        self.log.append(("story_server_state",))
        return self.state

    def vlm_ready(self):
        self.log.append(("vlm_ready",))
        return self.ready

    def wait_for_vlm(self, timeout_s):
        self.log.append(("wait_for_vlm", timeout_s))
        return self.wait_ok


class FakeCritic(object):
    """SOT12(a)'s image_critic stand-in: edit_with_critic records its keywords, runs run_jobs, calls the judge once
    on the round-0 output, says one critic line and reports a passed verdict."""
    PASS_SCORE = 7
    JudgeError = image_critic.JudgeError

    def __init__(self, state="STOPPED", ready=True, wait_ok=True):
        self.log = []
        self.cd = _CriticCD(self.log, state, ready, wait_ok)
        self.kw, self.verdict = None, None

    def _cd(self):
        return self.cd

    def judge_image(self, path, seed_path=None, prompt=None):
        self.log.append(("judge_image", path, seed_path, prompt))
        return {"score": 8, "defects": [], "reason": "fine"}

    def edit_with_critic(self, qe, model_id, loras, jobs, width, height, skill, work_dir, **kw):
        self.log.append(("edit_with_critic",))
        self.kw = dict(kw)
        results, failure = qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, noun=kw["noun"])
        self.verdict = kw["judge"](jobs[0]["output_path"], jobs[0])
        kw["say"]("critic 1/1: ok (score 8, attempt 1)")
        kw["on_verdict"](1, {"status": "passed"})
        return results, failure


def test_sot12a_the_critic_is_called_with_the_outpaint_job(env, capsys):
    critic = FakeCritic()
    error, record = _conform(env, critic=critic, rounds=2)
    assert error is None
    assert set(critic.kw) == {"rounds", "total", "on_verdict", "noun", "tag", "say", "judge"}
    assert (critic.kw["rounds"], critic.kw["total"], critic.kw["noun"], critic.kw["tag"]) == (2, 1, "outpaint",
                                                                                              "ltx-movie")
    assert "seed outpaint: critic 1/1: ok (score 8, attempt 1)" in capsys.readouterr().out.splitlines()
    assert record["critic"] == {"rounds": 2, "pass_score": 7} and record["critic_verdict"] == {"status": "passed"}
    assert critic.verdict == {"score": 8, "defects": [], "reason": "fine"}
    assert critic.log[0] == ("story_server_state",) and ("wait_for_vlm", 600) not in critic.log


def test_sot12b_the_outpaint_judge(env):
    work = env["files"]["work"]
    os.makedirs(work)
    img = _open(env["seed"]((1600, 1200)))
    plan = fit.conform_plan(1600, 1200, W, H)
    canvas = sc.build_canvas(img, plan)
    original = os.path.join(work, "outpaint-original.png")
    critic = FakeCritic()
    judge = sc.make_judge(critic, img, plan, canvas, original, work)
    left = os.path.join(work, "left.png")
    canvas.save(left)
    assert judge(left, {"n": 1}) == {"score": 2, "defects": ["blurred band left (change 0.0 < 6.0)"],
                                     "reason": "a pixel check failed; the VLM was not asked"}
    assert critic.log == []
    redrawn = os.path.join(work, "redrawn.png")
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    both = canvas.copy()
    both.paste(ImageChops.invert(canvas.crop((x, y, x + fw, y + fh))), (x, y))
    both.save(redrawn)
    got = judge(redrawn, {"n": 1})
    assert got["score"] == 2 and got["defects"][1] == "blurred band left (change 0.0 < 6.0)"
    assert re.fullmatch(r"centre redrawn \(difference \d+\.\d > 20\.0\)", got["defects"][0])
    good = os.path.join(work, "good.png")
    _paint_bands(canvas, plan, 3).save(good)
    assert judge(good, {"n": 1}) == {"score": 8, "defects": [], "reason": "fine"}
    judged = os.path.join(work, "outpaint-judge.png")
    assert critic.log == [("judge_image", judged, original, sc.OUTPAINT_JUDGE_PROMPT)]
    assert _open(judged).size == (2048, 1152)
    small = os.path.join(work, "small.png")
    Image.new("RGB", (1000, 576), (1, 2, 3)).save(small)
    with pytest.raises(image_critic.JudgeError) as e:
        judge(small, {"n": 1})
    assert str(e.value) == "the outpaint is 1000x576, not 1024x576"


def test_sot12c_the_story_server_is_awaited_only_when_it_was_serving(env, capsys):
    critic = FakeCritic(state="SERVING mlx-vision", ready=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=1)
    assert error is None and ("wait_for_vlm", 600) in critic.log
    lines = capsys.readouterr().out.splitlines()
    assert "seed outpaint: waiting up to 600 s for the story server to come back" in lines
    critic = FakeCritic(state="SERVING mlx-vision", ready=False, wait_ok=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=2)
    assert error is None
    assert ("seed outpaint: warning: the story server did not come back within 600 s; Phase 1 may not reach it"
            in capsys.readouterr().out.splitlines())
    critic = FakeCritic(state="STOPPED", ready=False)
    error, _record = _conform(env, critic=critic, rounds=2, seed=3)
    assert error is None and ("wait_for_vlm", 600) not in critic.log and ("vlm_ready",) not in critic.log
    critic = FakeCritic(state="SERVING mlx-vision", ready=True)
    error, _record = _conform(env, critic=critic, rounds=2, seed=4)
    assert error is None and ("wait_for_vlm", 600) not in critic.log


def test_sot12d_end_to_end_with_the_real_critic(env, monkeypatch, capsys):
    log = []
    cd = ict.FakeCD(log)
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    monkeypatch.setattr(image_critic, "subprocess", types.SimpleNamespace(
        Popen=lambda argv, **kw: log.append(("Popen", argv)), DEVNULL=subprocess.DEVNULL))
    qe, files = env["qe"], env["files"]
    plan = fit.conform_plan(1600, 1200, W, H)
    qe.make = lambda canvas, seed: canvas if seed == 9 else _paint_bands(canvas, plan, seed)
    judged = os.path.join(files["work"], "outpaint-judge.png")
    cd.replies[judged] = [ict.verdict(8)]
    error, record = _conform(env, seed=9, critic=image_critic, rounds=2)
    assert error is None
    assert [e for e in log if e[0] == "vlm_call"] == [("vlm_call", judged)]
    assert [len(call["jobs"]) for call in qe.calls] == [1, 1]
    redo_seed = qe.calls[1]["jobs"][0]["seed"]
    assert redo_seed == image_critic.critic_seed(9, 1, 1)
    block = record["critic_verdict"]
    assert block["status"] == "passed" and block["score"] == 8 and len(block["attempts"]) == 2
    assert block["attempts"][0]["score"] == 2 and block["attempts"][0]["defects"] == [
        "blurred band left (change 0.0 < 6.0)"]
    img = _open(env["seed"]((1600, 1200)))
    redo = _paint_bands(sc.build_canvas(img, plan), plan, redo_seed)
    assert _same(_open(files["conformed"]), sc.compose(redo, img))
    assert record["band_flag"] is False and record["critic"] == {"rounds": 2, "pass_score": 7}
    out = capsys.readouterr().out.splitlines()
    assert "seed outpaint: critic 1/1: redo (score 2: blurred band left (change 0.0 < 6.0))" in out
    assert "seed outpaint: critic 1/1: ok (score 8, attempt 2)" in out
    assert not [line for line in out if line.startswith("critic")]


# --- SOT13: image_critic defaults -------------------------------------------------------------------------------

def test_sot13_image_critic_defaults(monkeypatch, tmp_path):
    log = []
    cd = ict.FakeCD(log)
    monkeypatch.setattr(image_critic, "_cd", lambda: cd)
    p, s = str(tmp_path / "edit.png"), str(tmp_path / "seed.png")
    cd.replies[p] = [ict.verdict(9)] * 3
    for args, kw, text, images in (((p,), {}, image_critic.JUDGE_PROMPT, [p]),
                                   ((p, s), {}, image_critic.JUDGE_SEED_PROMPT, [s, p]),
                                   ((p, s), {"prompt": "X"}, "X", [s, p])):
        assert image_critic.judge_image(*args, **kw)["score"] == 9
        assert cd.parts[-1] == [{"type": "text", "text": text}] + [
            {"type": "image_url", "image_url": {"url": "data:" + i}} for i in images]
    env = ict.Env(os.path.realpath(str(tmp_path / "run")))
    monkeypatch.setattr(image_critic, "_cd", lambda: env.cd)

    def no_judge_image(*a, **kw):
        raise AssertionError("judge_image must not be called when judge is given")

    monkeypatch.setattr(image_critic, "judge_image", no_judge_image)
    os.makedirs(env.tmp)
    jobs = env.jobs(1)
    seen = []

    def judge(path, job):
        seen.append((path, job))
        return {"score": 9, "defects": [], "reason": "r"}

    env.run(jobs, judge=judge)
    assert seen == [(jobs[0]["output_path"], jobs[0])]
    assert env.block(1)["status"] == "passed"


# --- SOT14: import hygiene --------------------------------------------------------------------------------------

def test_sot14_import_hygiene(tmp_path):
    with open(os.path.join(WS, "seed_conform.py"), encoding="utf-8") as f:
        source = f.read()
    assert re.findall(r"^(?:import|from)\s+([A-Za-z_][\w.]*)", source, re.M) == [
        "hashlib", "json", "os", "time", "ltx_image_fit"]
    proc = subprocess.run([sys.executable, "-B", "-X", "importtime", "-c", "import seed_conform"], cwd=WS,
                          capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME=str(tmp_path)))
    assert proc.returncode == 0, proc.stderr
    imported = set(line.rsplit("|", 1)[1].strip().split(".")[0] for line in proc.stderr.splitlines()
                   if line.startswith("import time:") and line.count("|") == 2)
    assert "seed_conform" in imported and "ltx_image_fit" in imported
    assert not imported & {"PIL", "image_critic", "qwen_edit", "character_dataset"}, sorted(imported)
````


- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py 2>&1 | grep -E 'ModuleNotFoundError|error'`

Expected: `E   ModuleNotFoundError: No module named 'seed_conform'` and `1 error in ...`.

- [ ] **Step 3: `ltx_image_fit.py`: `SCALE_TOLERANCE_PCT`.** Edit `qwen-agent-workspace/ltx_image_fit.py` (at :39 before this edit). Old:

````python
PAD_TOLERANCE_PX = 8    # total residual pad (width deficit + height deficit) treated as "no bar"
````

New:

````python
PAD_TOLERANCE_PX = 8    # total residual pad (width deficit + height deficit) treated as "no bar"
SCALE_TOLERANCE_PCT = 3       # seed outpaint: a fit gap of at most 3% of an edge is cropped, not outpainted
````


- [ ] **Step 4: `ltx_image_fit.py`: the docstring paragraph.** Edit `qwen-agent-workspace/ltx_image_fit.py` (at :8 before this edit). Old:

````python
64 px grid cannot close; up to PAD_TOLERANCE_PX of it counts as "no bar".
````

New:

````python
64 px grid cannot close; up to PAD_TOLERANCE_PX of it counts as "no bar".

Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): bin/ltx-movie
--seed-outpaint bypasses derive_video_dims and fixes the video at 1024x576. conform_plan
places the seed on that canvas: a seed within SCALE_TOLERANCE_PCT of 16:9 is scaled to
cover it, cropping at most that sliver (the one exception to the no-crop policy), and any
other seed is fitted inside it with bands that a Qwen edit fills.
````


- [ ] **Step 5: `ltx_image_fit.py`: `conform_plan`.** Edit `qwen-agent-workspace/ltx_image_fit.py` (at :114 before this edit). Old:

````python
    return best[2], best[3], best[4]
````

New:

````python
    return best[2], best[3], best[4]


def conform_plan(src_w, src_h, width, height):
    """The seed outpaint placement of a src_w x src_h seed on a width x height canvas (seed outpaint spec 2.1).
    Pure. Raises derive_video_dims's ValueError for a seed outside 1:3 .. 3:1. Returns
    {"action", "scaled", "crop", "offset", "bands", "extension_share"}:
      "none":     exactly the canvas aspect; scaled to [width, height], crop [0, 0, width, height].
      "scale":    each fit gap at most SCALE_TOLERANCE_PCT of its edge; scaled to cover the canvas, crop the
                  centred width x height box of the scaled image.
      "outpaint": scaled to fit ([fit_w, fit_h]) and placed at offset [x, y]; bands lists every non-empty band
                  as {"side": "top" | "bottom" | "left" | "right", "box": [x0, y0, x1, y1]}; the bands and the
                  placed seed tile the canvas exactly."""
    if src_w * MIN_CELLS > src_h * MAX_CELLS or src_w * MAX_CELLS < src_h * MIN_CELLS:
        raise ValueError(
            "seed image is %dx%d (aspect ratio %.3f:1), outside the supported range 1:3 to "
            "3:1; supply a seed image whose width/height ratio is between 0.333 and 3.0"
            % (src_w, src_h, src_w / src_h))
    if src_w * height == src_h * width:
        return {"action": "none", "scaled": [width, height], "crop": [0, 0, width, height], "offset": None,
                "bands": [], "extension_share": 0.0}
    fit_w, fit_h, _pad = fit_pad_px(src_w, src_h, width, height)
    dw, dh = width - fit_w, height - fit_h
    if 100 * dw <= SCALE_TOLERANCE_PCT * width and 100 * dh <= SCALE_TOLERANCE_PCT * height:
        s = max(width / src_w, height / src_h)
        sw, sh = max(width, round(src_w * s)), max(height, round(src_h * s))
        left, top = (sw - width) // 2, (sh - height) // 2
        return {"action": "scale", "scaled": [sw, sh], "crop": [left, top, left + width, top + height],
                "offset": None, "bands": [], "extension_share": 0.0}
    x, y = dw // 2, dh // 2
    bands = []
    if y > 0:
        bands.append({"side": "top", "box": [0, 0, width, y]})
    if y + fit_h < height:
        bands.append({"side": "bottom", "box": [0, y + fit_h, width, height]})
    if x > 0:
        bands.append({"side": "left", "box": [0, y, x, y + fit_h]})
    if x + fit_w < width:
        bands.append({"side": "right", "box": [x + fit_w, y, width, y + fit_h]})
    return {"action": "outpaint", "scaled": [fit_w, fit_h], "crop": None, "offset": [x, y], "bands": bands,
            "extension_share": round(1.0 - (fit_w * fit_h) / float(width * height), 4)}
````


- [ ] **Step 6: Create the module.** Create `qwen-agent-workspace/seed_conform.py` with exactly this content:

````python
"""seed_conform -- conform a seed image to the fixed 1024x576 movie of bin/ltx-movie --seed-outpaint
(docs/superpowers/specs/2026-11-27-seed-outpaint-design.md).

conform_seed scales a seed within 3% of 16:9 to the 2048x1152 still size, and outpaints any other seed: the seed is
fitted inside a 1024x576 canvas, the empty bands are filled with stretched and blurred edge pixels, one Qwen edit
extends the scene into them, and the original is pasted back over the centre with a feathered edge at the 2048x1152
still size. It records seed_conform.json and reuses a recorded outpaint when the seed image, the model, the seed
and the settings are unchanged.

Python 3.9 and 3.13. The top level imports only the standard library and ltx_image_fit (itself stdlib-only at
import); PIL is imported inside the functions that draw. The caller passes its qwen_edit module and, with --critic,
its image_critic module; this module imports neither. movie_ui_server never imports this module.
"""

import hashlib
import json
import os
import time

import ltx_image_fit as fit

SCHEMA = "ltx-movie.seed-conform.v1"
SKILL = "ltx_movie_seed_outpaint"           # content-safety skill of the outpaint edit
TARGET = (1024, 576)                         # the video size (bin/ltx-movie SEED_OUTPAINT_SIZE)
STILL = (2048, 1152)                         # the still size: _still_size of TARGET
OUTPAINT_PROMPT = "extend the scene to fill the empty areas, keep the subject unchanged"
PROMPT_VERSION = 1                           # bump when OUTPAINT_PROMPT changes
CONFORM_VERSION = 1                          # bump when the canvas, paste-back or metric constants change
EDGE_STRIP_PX = 4                            # rows/columns of the seed's edge stretched into a band (1024 scale)
FILL_BLUR_RADIUS = 24                        # GaussianBlur radius of a filled band (1024 scale)
FEATHER_PX = 32                              # paste-back feather width at the 2048x1152 still scale
CENTRE_INSET_PX = 16                         # the centre metric ignores this margin of the placed seed (1024 scale)
CENTRE_DIFF_MAX = 20.0                       # mean abs difference (0-255) above which the centre "changed a lot"; calibrated live (SOL1)
BAND_CHANGE_MIN = 6.0                        # mean abs change (0-255) of the bands below which the fill was left; calibrated live (SOL1)
PIXEL_FAIL_SCORE = 2                         # the critic score of an attempt that fails a pixel check
FILES = {"canvas": "outpaint-canvas.png", "original": "outpaint-original.png", "stage": "outpaint.pending.png",
         "qwen": "outpaint-qwen.png", "judge": "outpaint-judge.png"}     # names inside the work directory

SELECTION_ERROR = ("the seed outpaint cannot run: %s; the movie stops here rather than letterbox the seed. Choose "
                   "another Qwen model with --seed-edit-model, or rerun without --seed-outpaint")
MEMORY_ERROR = ("the seed outpaint cannot run: %s. While the story server serves, its VLM holds about 28 GiB; free "
                "memory and rerun, or rerun without --seed-outpaint. The movie stops here rather than letterbox the "
                "seed")
FAILED_ERROR = ("the seed outpaint failed: %s; the movie stops here rather than letterbox the seed. Rerun to try "
                "again, or rerun without --seed-outpaint")
BLOCKED_ERROR = ("the content screen blocked the seed outpaint (%s); the movie stops here rather than letterbox the "
                 "seed. Use another seed image or another --image-seed, or rerun without --seed-outpaint")
CENTRE_WARNING = ("seed outpaint: warning: Qwen redrew the centre (mean difference %.1f > %.1f); the original was "
                  "pasted back over it, so check the seam in %s")
BAND_WARNING = ("seed outpaint: warning: the edit barely changed the filled bands (mean change %.1f < %.1f); check "
                "%s for blurred bars")

OUTPAINT_JUDGE_PROMPT = (
    "You get two images. The first is the original photo; the second is a wider 16:9 picture made by an AI image "
    "editor, which placed the original photo in the middle and painted new scenery around it to fill the frame. "
    "Check how well the new scenery continues the original. Defects to look for: the people, animals or main "
    "subject differ from the first image (a changed face, body, clothing or pose); a visible seam, edge, frame "
    "line, colour step or brightness step around the original area; a horizon, floor line, wall or other straight "
    "edge that breaks or jumps where the original meets the new scenery; a blurred, smeared, flat or empty band "
    "along the top, bottom, left or right side; repeated or mirrored copies of the subject or of objects; new "
    "people or body parts with anatomy errors (extra, missing or fused limbs, warped faces or hands). Ignore the "
    "art style, and do not count new scenery as a defect for being different from what you expected, as long as "
    "it continues the original naturally. Reply with only a JSON object with three keys. \"score\": an integer "
    "from 1 to 10 for how seamlessly and correctly the picture extends the original, where 10 means a viewer could "
    "not tell the picture was extended, 7 means only small flaws a viewer would not notice at a glance, and 4 or "
    "less means an obvious seam, band, broken line, changed subject or body defect. \"defects\": a list of at most "
    "8 short phrases, one per defect you see, such as \"seam above the head\" (an empty list when there is none). "
    "\"reason\": one sentence.")


def _say(text):
    print(text, flush=True)


def sha256_file(path):
    """The sha256 hex digest of path's bytes, read in 1 MiB blocks."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json_atomic(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    os.replace(path + ".tmp", path)


def _save_png_atomic(img, path):
    img.save(path + ".tmp", format="PNG")
    os.replace(path + ".tmp", path)


def _mad(a, b):
    """The mean absolute difference (0-255) of two same-size RGB images, averaged over the three channels."""
    from PIL import ImageChops, ImageStat
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0


# ---------------------------------------------------------------------------
# Drawing (seed outpaint spec 2.3.1-2.3.3)
# ---------------------------------------------------------------------------

def build_canvas(img, plan):
    """The padded TARGET canvas of an outpaint plan: the seed scaled into plan["scaled"] at plan["offset"], every
    band filled with the seed's EDGE_STRIP_PX edge rows or columns stretched over it and blurred (never black)."""
    from PIL import Image, ImageFilter
    W, H = TARGET
    fw, fh = plan["scaled"]
    x, y = plan["offset"]
    scaled = img.resize((fw, fh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (W, H))
    canvas.paste(scaled, (x, y))
    k = EDGE_STRIP_PX
    for band in plan["bands"]:
        x0, y0, x1, y1 = band["box"]
        if band["side"] == "top":
            strip = scaled.crop((0, 0, fw, min(k, fh)))
        elif band["side"] == "bottom":
            strip = scaled.crop((0, max(0, fh - k), fw, fh))
        elif band["side"] == "left":
            strip = scaled.crop((0, 0, min(k, fw), fh))
        else:
            strip = scaled.crop((max(0, fw - k), 0, fw, fh))
        fill = strip.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR).filter(
            ImageFilter.GaussianBlur(FILL_BLUR_RADIUS))
        canvas.paste(fill, (x0, y0))
    return canvas


def render_plain(img, action):
    """The STILL-size conformed still of a "none" or "scale" plan: a resize, or a cover resize and a centred crop."""
    from PIL import Image
    if action == "none":
        return img.resize(STILL, Image.Resampling.LANCZOS)
    s = max(STILL[0] / img.width, STILL[1] / img.height)
    sw, sh = max(STILL[0], round(img.width * s)), max(STILL[1], round(img.height * s))
    left, top = (sw - STILL[0]) // 2, (sh - STILL[1]) // 2
    return img.resize((sw, sh), Image.Resampling.LANCZOS).crop((left, top, left + STILL[0], top + STILL[1]))


def feather_mask(size, sides):
    """An L mask of size: 255, except the FEATHER_PX rows or columns at each side in sides, which ramp from the
    outside in (row i, 0 the outermost, is round(255 * (i + 1) / (FEATHER_PX + 1))); a corner takes the smaller."""
    from PIL import Image, ImageChops, ImageDraw
    w, h = size
    mask = Image.new("L", (w, h), 255)
    for side in sides:
        grad = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(grad)
        for i in range(FEATHER_PX):
            value = int(round(255.0 * (i + 1) / (FEATHER_PX + 1)))
            if side == "top":
                draw.line([(0, i), (w - 1, i)], fill=value)
            elif side == "bottom":
                draw.line([(0, h - 1 - i), (w - 1, h - 1 - i)], fill=value)
            elif side == "left":
                draw.line([(i, 0), (i, h - 1)], fill=value)
            else:
                draw.line([(w - 1 - i, 0), (w - 1 - i, h - 1)], fill=value)
        mask = ImageChops.darker(mask, grad)
    return mask


def compose(qwen, img):
    """The STILL-size conformed still of an outpaint: the Qwen output upscaled, and the original fitted and pasted
    over the centre with a feathered edge on every side that does not touch the canvas edge."""
    from PIL import Image
    base = qwen.resize(STILL, Image.Resampling.LANCZOS)
    fw2, fh2, _pad = fit.fit_pad_px(img.width, img.height, STILL[0], STILL[1])
    x2, y2 = (STILL[0] - fw2) // 2, (STILL[1] - fh2) // 2
    sides = []
    if y2 > 0:
        sides.append("top")
    if y2 + fh2 < STILL[1]:
        sides.append("bottom")
    if x2 > 0:
        sides.append("left")
    if x2 + fw2 < STILL[0]:
        sides.append("right")
    base.paste(img.resize((fw2, fh2), Image.Resampling.LANCZOS), (x2, y2), feather_mask((fw2, fh2), sides))
    return base


# ---------------------------------------------------------------------------
# Metrics and the outpaint judge (seed outpaint spec 2.3.4, 2.3.5)
# ---------------------------------------------------------------------------

def centre_diff(qwen, canvas, plan):
    """The mean absolute difference of the placed seed, inset by CENTRE_INSET_PX, between the Qwen output and the
    canvas (TARGET scale)."""
    x, y = plan["offset"]
    fw, fh = plan["scaled"]
    i = CENTRE_INSET_PX
    box = (x + i, y + i, x + fw - i, y + fh - i)
    return round(_mad(qwen.crop(box), canvas.crop(box)), 2)


def band_change(qwen, canvas, plan):
    """The area-weighted mean absolute difference of the bands between the Qwen output and the canvas."""
    total, area = 0.0, 0
    for band in plan["bands"]:
        box = tuple(band["box"])
        a = (box[2] - box[0]) * (box[3] - box[1])
        total += a * _mad(qwen.crop(box), canvas.crop(box))
        area += a
    return round(total / area, 2)


def make_judge(critic, img, plan, canvas, original_png, work_dir):
    """judge(path, job) for critic.edit_with_critic(judge=...): the pixel checks first (a failure scores
    PIXEL_FAIL_SCORE without a VLM call), then the composite judged against the original with
    OUTPAINT_JUDGE_PROMPT."""
    def judge(path, job):
        from PIL import Image
        with Image.open(path) as opened:
            qwen = opened.convert("RGB")
        if qwen.size != TARGET:
            raise critic.JudgeError("the outpaint is %dx%d, not 1024x576" % qwen.size)
        c, b = centre_diff(qwen, canvas, plan), band_change(qwen, canvas, plan)
        defects = []
        if c > CENTRE_DIFF_MAX:
            defects.append("centre redrawn (difference %.1f > %.1f)" % (c, CENTRE_DIFF_MAX))
        if b < BAND_CHANGE_MIN:
            defects.append("blurred band left (change %.1f < %.1f)" % (b, BAND_CHANGE_MIN))
        if defects:
            return {"score": PIXEL_FAIL_SCORE, "defects": defects,
                    "reason": "a pixel check failed; the VLM was not asked"}
        judged = os.path.join(work_dir, FILES["judge"])
        _save_png_atomic(compose(qwen, img), judged)
        return critic.judge_image(judged, seed_path=original_png, prompt=OUTPAINT_JUDGE_PROMPT)
    return judge


# ---------------------------------------------------------------------------
# conform_seed (seed outpaint spec 2.3.6)
# ---------------------------------------------------------------------------

def conform_seed(src_path, files, plan, seed, qe=None, model_id=None, loras=(), critic=None, rounds=None, say=None):
    """(error, record) of seed outpaint spec 2.3.6: error is None on success, else the text of the caller's Error:
    line; record is what seed_conform.json now holds. files is bin/ltx-movie's _seed_conform_paths dict. qe,
    model_id and loras are needed only for an outpaint plan; critic is the caller's image_critic module or None."""
    say = _say if say is None else say
    loras = list(loras)
    img = fit.load_oriented_rgb(src_path)
    source_sha256 = sha256_file(src_path)
    os.makedirs(os.path.dirname(files["conformed"]), exist_ok=True)
    base = {"schema": SCHEMA, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "status": None,
            "action": plan["action"], "source": os.path.abspath(src_path), "source_sha256": source_sha256,
            "source_width": img.size[0], "source_height": img.size[1], "target": list(TARGET),
            "still": list(STILL), "extension_share": plan["extension_share"],
            "bands": [b["side"] for b in plan["bands"]], "prompt": None, "prompt_version": PROMPT_VERSION,
            "conform_version": CONFORM_VERSION, "seed": None, "label": None, "qwen_model": None, "loras": [],
            "steps": None, "scheduler": None, "critic": None, "critic_verdict": None, "centre_diff": None,
            "centre_flag": False, "band_change": None, "band_flag": False, "seconds": None, "output": None,
            "output_sha256": None, "error": None}
    if plan["action"] != "outpaint":
        _save_png_atomic(render_plain(img, plan["action"]), files["conformed"])
        record = dict(base, status="ok", output=os.path.basename(files["conformed"]),
                      output_sha256=sha256_file(files["conformed"]))
        _write_json_atomic(files["record"], record)
        return None, record
    critic_key = None if critic is None else {"rounds": rounds, "pass_score": critic.PASS_SCORE}
    key = dict(qe.settings(model_id, loras), source_sha256=source_sha256, target=list(TARGET), still=list(STILL),
               prompt_version=PROMPT_VERSION, conform_version=CONFORM_VERSION, seed=seed, critic=critic_key)
    try:
        with open(files["record"], encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if (isinstance(old, dict) and old.get("status") == "ok" and old.get("action") == "outpaint"
            and all(k in old and old[k] == v for k, v in key.items()) and os.path.isfile(files["conformed"])
            and old.get("output_sha256") == sha256_file(files["conformed"])):
        say("seed outpaint: reusing %s (same seed image, model, seed and settings)" % files["conformed"])
        return None, old
    for path in (files["record"], files["conformed"]):
        if os.path.exists(path):
            os.remove(path)
    os.makedirs(files["work"], exist_ok=True)
    stage_png = os.path.join(files["work"], FILES["stage"])
    if os.path.exists(stage_png):
        os.remove(stage_png)
    record = dict(base, prompt=OUTPAINT_PROMPT, seed=seed, label=qe.label(model_id), critic=critic_key,
                  **qe.settings(model_id, loras))
    problem = qe.selection_problem(model_id, loras)
    if problem is not None:
        record["status"], record["error"] = "failed", problem
        _write_json_atomic(files["record"], record)
        return SELECTION_ERROR % problem, record
    original_png = os.path.join(files["work"], FILES["original"])
    canvas_png = os.path.join(files["work"], FILES["canvas"])
    qwen_png = os.path.join(files["work"], FILES["qwen"])
    img.save(original_png, format="PNG")
    canvas = build_canvas(img, plan)
    canvas.save(canvas_png, format="PNG")
    job = {"n": 1, "seed": seed, "prompt": OUTPAINT_PROMPT, "source": canvas_png, "stage_path": stage_png,
           "output_path": qwen_png}
    say("seed outpaint: %s; 1024x576; seed %d; prompt: %s" % (qe.generator_text(model_id, loras), seed,
                                                               OUTPAINT_PROMPT))
    try:
        qe.wait_for_memory(qe.memory_floor(model_id, 1), record["label"], tag="ltx-movie")
    except qe.Unavailable as e:
        record["status"], record["error"] = "failed", str(e)
        _write_json_atomic(files["record"], record)
        return MEMORY_ERROR % e, record
    try:
        if critic is None:
            results, failure = qe.run_jobs(model_id, loras, [job], TARGET[0], TARGET[1], SKILL, files["work"],
                                           noun="outpaint")
        else:
            cd = critic._cd()
            before = cd.story_server_state()
            verdict = {}

            def on_verdict(n, block):
                verdict["block"] = block

            results, failure = critic.edit_with_critic(
                qe, model_id, loras, [job], TARGET[0], TARGET[1], SKILL, files["work"], rounds=rounds, total=1,
                on_verdict=on_verdict, noun="outpaint", tag="ltx-movie",
                say=lambda text: say("seed outpaint: " + text),
                judge=make_judge(critic, img, plan, canvas, original_png, files["work"]))
            if before.startswith(("SERVING ", "LOADING ")) and not cd.vlm_ready():
                say("seed outpaint: waiting up to %d s for the story server to come back" % cd.VLM_WAIT_S)
                if not cd.wait_for_vlm(cd.VLM_WAIT_S):
                    say("seed outpaint: warning: the story server did not come back within %d s; Phase 1 may not "
                        "reach it" % cd.VLM_WAIT_S)
            record["critic_verdict"] = verdict.get("block")
    except qe.Unavailable as e:
        results, failure = None, str(e)
    result = results[0] if results else None
    status = "failed" if failure is not None or result is None else result["status"]
    record["seconds"] = result["seconds"] if result is not None else None
    if status == "ok":
        from PIL import Image
        with Image.open(qwen_png) as opened:
            qwen = opened.convert("RGB")
        if qwen.size != TARGET:
            status = "failed"
            failure = "%s returned a %dx%d picture, not 1024x576" % (record["label"], qwen.size[0], qwen.size[1])
        else:
            c, b = centre_diff(qwen, canvas, plan), band_change(qwen, canvas, plan)
            _save_png_atomic(compose(qwen, img), files["conformed"])
            record.update(centre_diff=c, centre_flag=c > CENTRE_DIFF_MAX, band_change=b, band_flag=b < BAND_CHANGE_MIN,
                          output=os.path.basename(files["conformed"]), output_sha256=sha256_file(files["conformed"]))
    record["status"] = status
    record["error"] = failure
    _write_json_atomic(files["record"], record)
    if status == "blocked":
        return BLOCKED_ERROR % record["label"], record
    if status != "ok":
        return FAILED_ERROR % failure, record
    if record["centre_flag"]:
        say(CENTRE_WARNING % (record["centre_diff"], CENTRE_DIFF_MAX, files["conformed"]))
    if record["band_flag"]:
        say(BAND_WARNING % (record["band_change"], BAND_CHANGE_MIN, files["conformed"]))
    say("seed outpaint: %s (%.1f s; centre difference %.1f, band change %.1f)"
        % (files["conformed"], record["seconds"] if record["seconds"] is not None else 0.0, record["centre_diff"],
           record["band_change"]))
    return None, record
````


- [ ] **Step 7: Run the tests: only the two that need the critic parameters fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'`

Expected: `FAILED tests/test_seed_conform.py::test_sot12d_end_to_end_with_the_real_critic`, `FAILED tests/test_seed_conform.py::test_sot13_image_critic_defaults`, `2 failed, 18 passed in ...`.

- [ ] **Step 8: `image_critic.py`: `judge_image(..., prompt=None)`.** Edit `qwen-agent-workspace/image_critic.py` (at :112-117 before this edit). Old:

````python
def judge_image(path, seed_path=None):
    """The verdict of the picture at path (with seed_path, the edit's source, sent first): one VLM call, then one
    retry that quotes the rejected reply. JudgeError when this image cannot be judged; VLMUnavailable (a
    JudgeError) when the VLM itself failed."""
    cd = _cd()
    parts = [{"type": "text", "text": JUDGE_SEED_PROMPT if seed_path else JUDGE_PROMPT}]
````

New:

````python
def judge_image(path, seed_path=None, prompt=None):
    """The verdict of the picture at path (with seed_path, the edit's source, sent first): one VLM call, then one
    retry that quotes the rejected reply. JudgeError when this image cannot be judged; VLMUnavailable (a
    JudgeError) when the VLM itself failed. prompt, when given, replaces the prompt text (seed outpaint spec 2.4)."""
    cd = _cd()
    parts = [{"type": "text", "text": prompt if prompt is not None else (JUDGE_SEED_PROMPT if seed_path else JUDGE_PROMPT)}]
````


- [ ] **Step 9: `image_critic.py`: `edit_with_critic(..., judge=None)`: the signature.** Edit `qwen-agent-workspace/image_critic.py` (at :260 before this edit). Old:

````python
                     on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None):
````

New:

````python
                     on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None, judge=None):
````


- [ ] **Step 10: `image_critic.py`: `edit_with_critic`: the docstring.** Edit `qwen-agent-workspace/image_critic.py` (at :265 before this edit). Old:

````python
    better redo attempt replaced output_path. qe is the caller's qwen_edit module; jobs are not changed."""
````

New:

````python
    better redo attempt replaced output_path. qe is the caller's qwen_edit module; jobs are not changed.
    judge(path, job), when given, replaces judge_image and returns the same verdict dict or raises the same errors
    (seed outpaint spec 2.4)."""
````


- [ ] **Step 11: `image_critic.py`: `edit_with_critic`: the judge call.** Edit `qwen-agent-workspace/image_critic.py` (at :372 before this edit). Old:

````python
                v = judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None)
````

New:

````python
                v = (judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None) if judge is None
                     else judge(path, by_n[n]))
````


- [ ] **Step 12: Run the tests and see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py tests/test_image_critic.py 2>&1 | tail -1`

Expected: `41 passed in ...` (the 20 new tests and the 21 of `tests/test_image_critic.py`, unedited).

- [ ] **Step 13: The `NEW_PY` pin.** Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (at :222-223 before this edit). Old:

````python
          "tests/test_movie_ui_shots_seed.py", "image_critic.py", "bin/image-critic", "tests/test_image_critic.py",
          "tests/test_movie_ui_critic.py")
````

New:

````python
          "tests/test_movie_ui_shots_seed.py", "image_critic.py", "bin/image-critic", "tests/test_image_critic.py",
          "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py")
````


- [ ] **Step 14: The QET11 pin.** Edit `qwen-agent-workspace/tests/test_qwen_edit.py` (at :405-406 before this edit). Old:

````python
        "tests/test_movie_ui_shots_seed.py", "image_critic.py", "bin/image-critic", "tests/test_image_critic.py",
        "tests/test_movie_ui_critic.py"]
````

New:

````python
        "tests/test_movie_ui_shots_seed.py", "image_critic.py", "bin/image-critic", "tests/test_image_critic.py",
        "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py"]
````


- [ ] **Step 15: Verify Task 1.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py tests/test_image_critic.py tests/test_ltx_image_fit.py tests/test_qwen_edit.py tests/test_movie_ui_builder.py 2>&1 | tail -1
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 tests/test_ltx_image_fit.py 2>/dev/null | tail -1
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && /usr/bin/python3 -m py_compile ltx_image_fit.py seed_conform.py image_critic.py && echo py39 ok
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git status --short -- .
```

Expected: `75 passed, ... warnings in ...` (no failure: `test_mut26` and `test_mut25` pass, since no pinned file changed); `OK 80/80`; `py39 ok`; ` M image_critic.py`, ` M ltx_image_fit.py`, ` M tests/test_movie_ui_builder.py`, ` M tests/test_qwen_edit.py`, `?? seed_conform.py`, `?? tests/test_seed_conform.py` (git prints the paths relative to `WS`).

- [ ] **Step 16: Commit C1.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git add ltx_image_fit.py seed_conform.py image_critic.py tests/test_seed_conform.py tests/test_movie_ui_builder.py tests/test_qwen_edit.py && git diff --cached --name-only | wc -l && git commit -m "seed outpaint: ltx_image_fit.conform_plan, seed_conform.py (the Qwen outpaint, paste-back, metrics and cache) and image_critic's prompt / judge parameters" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `6`, then one commit.

---

### Task 2: the `bin/ltx-movie` hooks (commit C2; spec 2.5, 6.2; SOT15-SOT22; Review Focus 1; R1, R6-R9)

**Files:**
- Modify `qwen-agent-workspace/bin/ltx-movie` (mode 100755, a `PIPELINE_FILES` member): the module docstring (:123-124), the seed constants (:165-166), `--critic-rounds` (:461-462), `_image_critic` (:1021), `_resolve_critic`'s tail (:1362-1366), `phase0_seed` (:1907, :1914-1916, :1924-1925), `_print_shots_seed_plan` (:4141-4142), `_print_seed_context_plan` (:4180-4181), `_print_dry_run_plan` (:4251-4253, :4267-4269, :4302-4304, :4368-4369), `main` (:4496-4501, :4552-4554).
- Create `qwen-agent-workspace/tests/test_ltx_movie_seed_outpaint.py`.
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py` (`NEW_PY`) and `qwen-agent-workspace/tests/test_qwen_edit.py` (QET11's tail).
- Pinned file touched: `bin/ltx-movie` (`test_mut26` fails by design at C2; Task 3 re-pins it).

**Interfaces:**
- Consumes (Task 1): `ltx_image_fit.conform_plan`, `seed_conform.conform_seed(src_path, files, plan, seed, qe=, model_id=, loras=, critic=, rounds=) -> (error, record)`, `seed_conform.OUTPAINT_PROMPT`, the six message constants, `seed_conform.sha256_file`; `test_seed_conform.FakeQE` and `_seed`.
- Consumes (existing): `_image_fit()`, `_qwen_edit()`, `_image_critic()`, `_ltx2_skill()` (`detect_unified_memory_gib()`, `AUTOTUNE_BIG_GIB`, `validate_geometry`), `_story_paths(story_id)` (`story_dir`, `seed_downscaled`), `_seed_geometry(path) -> (violations, geometry, img)`, `_still_size`, `_seed_edit_size`, `_render_flags`, `_phase2_shots_seed`, `image_critic.DEFAULT_ROUNDS`; the tests' `test_ltx_movie_shots_seed._FakeShotsQwenEdit`, `_write_story`, `_phase_args`, `_still`, `_record`, `_seed_jpeg`.
- Produces:
  - The flag `--seed-outpaint` (dest `seed_outpaint`, store_true) in `bin/ltx-movie --help` (Task 4's argv and fixture use it).
  - `SEED_OUTPAINT_SIZE = (1024, 576)`, `SEED_OUTPAINT_CELLS = 144`, `SEED_OUTPAINT_MODEL = "qwen21-q4"`, `SEED_OUTPAINT_MEMORY_WARNING`, `SEED_OUTPAINT_CAP_WARNING`.
  - `_seed_conform()`, `_seed_conform_paths(story_dir) -> {"conformed", "record", "work"}`, `_resolve_seed_outpaint(args) -> 0 | 2`, `_seed_outpaint_selection(args) -> (model_id, [])`, `_seed_outpaint_warnings() -> [str]`, `_seed_outpaint_plan_line(seed_path, src_size, plan) -> str`, `_seed_outpaint_line(original, src_size, conformed, llm_path) -> str`, `_phase0_seed_outpaint(args, paths) -> 0 | 1 | 2`, `_print_seed_outpaint_plan(args, paths, plan)`.
  - After a successful Phase 0: `args.video_width, args.video_height == 1024, 576`, `args.seed_pad_px == 0`, `args.seed_image == <story>/seed-conformed.png`, `args.seed_image_original`, `args.seed_downscaled_path`.

- [ ] **Step 1: Write the failing tests.** Create `qwen-agent-workspace/tests/test_ltx_movie_seed_outpaint.py` with exactly this content:

````python
"""Tests for bin/ltx-movie --seed-outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md, Section 6.2:
SOT15-SOT22): the option rules, Phase 0 for every aspect, the 1024x576 geometry downstream, Phase 0's failures, the
unchanged run without the flag, the dry run, the memory warnings and the critic wiring.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_seed_outpaint.py

Rules (spec 6.2): bin/ltx-movie is loaded with SourceFileLoader, spec_from_loader, module_from_spec and exec_module
as ltx_movie_sop. The clean_env fixture sets HOME, HF_HOME and Z_IMAGE_HF_HOME under tmp_path, sets
QWEN_LTX_MEM_GIB=128, unsets LTX_MAX_AREA_CELLS and QWEN_LTX_AUTOTUNE, and patches _story_dir to
<tmp>/stories/<id> and _qwen_edit to test_seed_conform.FakeQE. No test loads a model, renders, contacts a server or
touches port 8177 or 8178. Stdlib, PIL and pytest.
"""

import argparse
import importlib.machinery
import importlib.util
import json
import os
import types

import pytest
from PIL import Image

import movie_ui_testutil as mt
import qwen_edit
import seed_conform as sc
import test_ltx_movie_shots_seed as sse
import test_seed_conform as tsc

WS = mt.WS
UNC = [{"id": "uncensored", "scale": 1.0}]
ASPECTS = {"4:3": (1600, 1200), "1:1": (1000, 1000), "9:16": (1080, 1920), "1:3": (600, 1800), "3:1": (1800, 600),
           "21:9": (2520, 1080), "16:9": (1920, 1080), "within 3%": (1600, 920)}
PLAIN = ("16:9", "within 3%")
ASPECT_ERROR = ("Error: seed image is 400x1600 (aspect ratio 0.250:1), outside the supported range 1:3 to 3:1; supply "
                "a seed image whose width/height ratio is between 0.333 and 3.0\n")


def _load_movie():
    path = os.path.join(WS, "bin", "ltx-movie")
    loader = importlib.machinery.SourceFileLoader("ltx_movie_sop", path)
    spec = importlib.util.spec_from_loader("ltx_movie_sop", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


movie = _load_movie()


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """Spec 6.2's environment; returns {"tmp", "qe"}."""
    tmp = os.path.realpath(str(tmp_path))
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    for key in list(os.environ):
        if key.startswith("SEED_EDIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("SEED_EDIT_USER_LORAS", os.path.join(tmp, "no-user-loras.json"))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.setenv("HF_HOME", os.path.join(tmp, "hf"))
    monkeypatch.setenv("Z_IMAGE_HF_HOME", os.path.join(tmp, "zi"))
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "128")
    monkeypatch.delenv("LTX_MAX_AREA_CELLS", raising=False)
    monkeypatch.delenv("QWEN_LTX_AUTOTUNE", raising=False)
    qe = tsc.FakeQE()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: qe)
    monkeypatch.setattr(movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    return {"tmp": tmp, "qe": qe}


def _seed(tmp, size):
    return tsc._seed(os.path.join(tmp, "seed-%dx%d.png" % size), size)


def _args(seed_path, story_id="s1", *extra, **overrides):
    """bin/ltx-movie's parsed args of a --seed-outpaint run, after the resolvers (seed_edit None unless given)."""
    args = movie.build_parser().parse_args(["a narrative", "--story-id", story_id, "--seed-image", seed_path,
                                            "--seed-outpaint"] + list(extra))
    args.seed_edit = None
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def _story(tmp, story_id):
    return os.path.join(tmp, "stories", story_id)


def _size(path):
    with Image.open(path) as img:
        return img.size


def _raise(*a, **kw):
    raise AssertionError("must not be called")


# --- SOT15: option rules ----------------------------------------------------------------------------------------

def _main(capsys, *argv):
    rc = movie.main(["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora"] + list(argv))
    return rc, capsys.readouterr()


def test_sot15_option_rules(clean_env, capsys, monkeypatch, tmp_path):
    seed = _seed(clean_env["tmp"], (1600, 1200))
    rc, out = _main(capsys, "--seed-outpaint")
    assert (rc, out.err) == (2, "Error: --seed-outpaint needs --seed-image\n")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint", "--video-width", "704", "--video-height", "448")
    assert (rc, out.err) == (2, "Error: --seed-outpaint renders at 1024x576; omit --video-width/--video-height or "
                                "give 1024 and 576\n")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint", "--video-width", "1024", "--video-height", "576")
    assert rc == 0, out.err
    rc, out = _main(capsys, "--seed-image", seed, "--video-width", "1024", "--video-height", "576")
    assert (rc, out.err) == (2, "Error: video geometry is derived from --seed-image; omit --video-width/--video-height\n")
    empty = os.path.join(str(tmp_path), "partial-ws")
    os.makedirs(empty)
    monkeypatch.setattr(movie, "WS", empty)
    assert movie._resolve_seed_outpaint(_args(seed)) == 2
    assert capsys.readouterr().err == ("Error: --seed-outpaint needs %s, which this workspace does not have\n"
                                       % os.path.join(empty, "seed_conform.py"))
    args = _args(seed)
    args.seed_outpaint = False
    assert movie._resolve_seed_outpaint(args) == 0
    assert "--seed-outpaint" in movie.build_parser().format_help()


# --- SOT16: Phase 0 for every aspect ----------------------------------------------------------------------------

def test_sot16_phase_0_for_every_aspect(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    for name, size in ASPECTS.items():
        story_id = "s-%dx%d" % size
        seed = _seed(tmp, size)
        args = _args(seed, story_id)
        before = len(qe.calls)
        assert movie.phase0_seed(args) == 0, name
        conformed = os.path.join(_story(tmp, story_id), "seed-conformed.png")
        assert (args.video_width, args.video_height, args.seed_pad_px) == (1024, 576, 0), name
        assert args.seed_image == conformed and args.seed_image_original == seed, name
        assert _size(conformed) == (2048, 1152), name
        assert _size(os.path.join(_story(tmp, story_id), "seed_downscaled.png")) == (1024, 576), name
        assert args.seed_downscaled_path == os.path.join(_story(tmp, story_id), "seed_downscaled.png"), name
        assert len(qe.calls) - before == (0 if name in PLAIN else 1), name
        if name not in PLAIN:
            assert (qe.calls[-1]["model_id"], qe.calls[-1]["loras"]) == ("qwen21-q4", []), name
    capsys.readouterr()
    seed = _seed(tmp, (1600, 1200))
    args = _args(seed, "s-model", seed_edit={"qwen_model": "qwen2511-q4", "loras": UNC})
    assert movie.phase0_seed(args) == 0
    assert (qe.calls[-1]["model_id"], qe.calls[-1]["loras"]) == ("qwen2511-q4", [])
    story = _story(tmp, "s-model")
    conformed = os.path.join(story, "seed-conformed.png")
    with open(os.path.join(story, "seed_conform.json"), encoding="utf-8") as f:
        record = json.load(f)
    assert capsys.readouterr().out.splitlines() == [
        "=== Phase 0: seed image ===",
        "seed outpaint: %s (1600x1200 after EXIF orientation): a Qwen edit extends the scene left and right, 25%% of "
        "the 1024x576 frame" % seed,
        "seed outpaint: %s; 1024x576; seed 0; prompt: %s" % (qwen_edit.generator_text("qwen2511-q4", []),
                                                              sc.OUTPAINT_PROMPT),
        "seed outpaint: %s (4.5 s; centre difference 0.0, band change %.1f)" % (conformed, record["band_change"]),
        "seed image OK: %s (1600x1200 after EXIF orientation) -> %s (2048x1152) -> video geometry 1024x576 (fixed by "
        "--seed-outpaint, residual pad 0 px, 1.87x of the measured 704x448 area); story-model copy %s"
        % (seed, conformed, os.path.join(story, "seed_downscaled.png"))]
    lines = {}
    for name in ("16:9", "within 3%", "9:16", "3:1"):
        size = ASPECTS[name]
        lines[name] = movie._seed_outpaint_plan_line("x.png", size, movie._image_fit().conform_plan(
            size[0], size[1], 1024, 576))
    assert lines == {
        "16:9": "seed outpaint: x.png (1920x1080 after EXIF orientation): exactly 16:9; scaled to 1024x576, nothing "
                "added or cropped",
        "within 3%": "seed outpaint: x.png (1600x920 after EXIF orientation): within 3% of 16:9; scaled to cover "
                     "1024x576, cropping 13 px",
        "9:16": "seed outpaint: x.png (1080x1920 after EXIF orientation): a Qwen edit extends the scene left and "
                "right, 68% of the 1024x576 frame",
        "3:1": "seed outpaint: x.png (1800x600 after EXIF orientation): a Qwen edit extends the scene above and "
               "below, 41% of the 1024x576 frame"}


# --- Review Focus 1: an EXIF-rotated phone photo is planned and outpainted at its oriented size --------------------

def test_so_review_focus_1_an_exif_rotated_seed(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    seed = sse._seed_jpeg(os.path.join(tmp, "phone.jpg"))
    args = _args(seed, "s-exif")
    assert movie.phase0_seed(args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == ("seed outpaint: %s (100x200 after EXIF orientation): a Qwen edit extends the scene left and "
                        "right, 72%% of the 1024x576 frame" % seed)
    story = _story(tmp, "s-exif")
    with open(os.path.join(story, "seed_conform.json"), encoding="utf-8") as f:
        record = json.load(f)
    assert (record["source_width"], record["source_height"], record["bands"]) == (100, 200, ["left", "right"])
    assert _size(os.path.join(story, "seed_conform_work", "outpaint-original.png")) == (100, 200)
    assert _size(args.seed_image) == (2048, 1152) and len(qe.calls) == 1


# --- SOT17: downstream geometry ---------------------------------------------------------------------------------

def test_sot17_downstream_geometry(clean_env, monkeypatch):
    tmp = clean_env["tmp"]
    seed = _seed(tmp, (1080, 1920))
    args = _args(seed, "s1")
    assert movie.phase0_seed(args) == 0
    assert movie._still_size(args) == (2048, 1152)
    assert movie._seed_edit_size(args, 32) == (1024, 576)
    assert movie._ltx2_skill().validate_geometry(1024, 576, 145) is None
    flags = movie._render_flags(args)
    i = flags.index("--width")
    assert flags[i:i + 4] == ["--width", "1024", "--height", "576"]
    shots = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: shots)
    story_dir = sse._write_story(tmp, "s1")
    shot_args = sse._phase_args(tmp, seed_image=args.seed_image, video_width=1024, video_height=576)
    assert movie._phase2_shots_seed(shot_args) == 0
    assert [call["size"] for call in shots.calls["run_jobs"]] == [(1024, 576)]
    for n in (1, 2, 3):
        assert _size(sse._still(story_dir, n)) == (2048, 1152)
    conformed_sha = sc.sha256_file(os.path.join(story_dir, "seed-conformed.png"))
    assert [e["source_sha256"] for e in sse._record(story_dir)["panels"]] == [conformed_sha] * 3


# --- SOT18: Phase 0 failures ------------------------------------------------------------------------------------

def test_sot18_phase_0_failures(clean_env, capsys):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    seed = _seed(tmp, (1600, 1200))
    memory = qwen_edit.Unavailable("only 3.0 GiB available after waiting 600 s; Qwen-Image-2.1 q4 needs 20 GiB; free "
                                   "memory and retry")
    cases = (("problem", "Qwen-Image-2.1 q4 is unavailable: not installed",
              sc.SELECTION_ERROR % "Qwen-Image-2.1 q4 is unavailable: not installed"),
             ("wait_error", memory, sc.MEMORY_ERROR % memory),
             ("outcome", "blocked", sc.BLOCKED_ERROR % "Qwen-Image-2.1 q4"))
    for attr, value, text in cases:
        qe.problem = qe.wait_error = None
        qe.outcome = "ok"
        setattr(qe, attr, value)
        args = _args(seed, "s-" + attr)
        assert movie.phase0_seed(args) == 1, attr
        assert capsys.readouterr().err == "Error: %s\n" % text, attr
        assert (args.seed_image, args.video_width, args.video_height) == (seed, None, None), attr
        assert not hasattr(args, "seed_image_original"), attr
        assert not os.path.exists(os.path.join(_story(tmp, "s-" + attr), "seed-conformed.png")), attr
    qe.outcome = "ok"
    narrow = tsc._seed(os.path.join(tmp, "narrow.png"), (400, 1600))
    args = _args(narrow, "s-narrow")
    assert movie.phase0_seed(args) == 2
    assert capsys.readouterr().err == ASPECT_ERROR
    assert not os.path.exists(os.path.join(_story(tmp, "s-narrow"), "seed_conform.json"))


# --- SOT19: flag off --------------------------------------------------------------------------------------------

def test_sot19_flag_off_is_unchanged(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    monkeypatch.setattr(movie, "_seed_conform", _raise)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    seed = tsc._seed(os.path.join(tmp, "big.png"), (4000, 3000))
    downscaled = os.path.join(_story(tmp, "s1"), "seed_downscaled.png")
    want = ["=== Phase 0: seed image ===",
            "seed image OK: %s (4000x3000 after EXIF orientation) -> video geometry 512x384 (residual pad 0 px, 0.62x "
            "of the measured 704x448 area); story-model copy %s" % (seed, downscaled)]
    for args in (argparse.Namespace(story_id="s1", seed_image=seed), _args(seed, "s1", seed_outpaint=False)):
        assert movie.phase0_seed(args) == 0
        assert capsys.readouterr().out.splitlines() == want
        assert (args.video_width, args.video_height, args.seed_pad_px, args.seed_image) == (512, 384, 0, seed)
        assert not os.path.exists(os.path.join(_story(tmp, "s1"), "seed-conformed.png"))
        assert _size(downscaled) == (1024, 768)


# --- SOT20: the dry run -----------------------------------------------------------------------------------------

DRY_PARAGRAPH = (
    "Would validate %s (readable image, every edge >= 64px, aspect 1:3 to 3:1), conform it to 16:9 for a fixed "
    "1024x576 movie (one Qwen edit with qwen21-q4 at 1024x576, seed 0, screened with content safety (skill "
    "ltx_movie_seed_outpaint), then the original pasted back over the centre; a blocked or failed outpaint stops the "
    "run and a rerun reuses the recorded one), write %s (2048x1152) and %s, and write a story-model copy of the "
    "conformed seed (1024x576) to %s. Every later phase uses %s as the seed. Nothing is cropped beyond a sliver of at "
    "most 3%% and there are no bars.")


def test_sot20_the_dry_run(clean_env, capsys, monkeypatch):
    tmp = clean_env["tmp"]
    monkeypatch.setattr(movie, "_seed_conform", _raise)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    seed = _seed(tmp, (1600, 1200))
    story = _story(tmp, "s1")
    conformed = os.path.join(story, "seed-conformed.png")
    rc, out = _main(capsys, "--seed-image", seed, "--seed-outpaint")
    assert rc == 0, out.err
    lines = out.out.splitlines()
    i = lines.index("--- Phase 0: seed image ---")
    assert lines[i + 1:i + 3] == [
        DRY_PARAGRAPH % (seed, conformed, os.path.join(story, "seed_conform.json"),
                         os.path.join(story, "seed_downscaled.png"), conformed),
        "seed outpaint: %s (1600x1200 after EXIF orientation): a Qwen edit extends the scene left and right, 25%% of "
        "the 1024x576 frame" % seed]
    stills = [line for line in lines if line.startswith("Command: ") and "ltx-story-images" in line]
    assert len(stills) == 1 and stills[0].endswith(" --seed-image " + conformed) and seed not in stills[0]
    assert "--width 2048 --height 1152" in stills[0]
    assert not os.path.exists(story) or os.listdir(story) == []
    critic = movie.build_parser().parse_args(["n", "--story-id", "s1", "--seed-image", seed, "--seed-outpaint",
                                              "--critic", "--critic-rounds", "3"])
    critic.seed_edit = None
    plan = movie._image_fit().conform_plan(1600, 1200, 1024, 576)
    movie._print_seed_outpaint_plan(critic, movie._story_paths("s1"), plan)
    assert "seed 0, screened with content safety (skill ltx_movie_seed_outpaint), then the original pasted back over " \
           "the centre; a blocked or failed outpaint stops the run and a rerun reuses the recorded one; the image " \
           "critic judges it (at most 3 redo rounds)), write " in capsys.readouterr().out
    plain = movie.build_parser().parse_args(["n", "--story-id", "s1", "--seed-image", seed, "--seed-outpaint"])
    movie._print_seed_outpaint_plan(plain, movie._story_paths("s1"), movie._image_fit().conform_plan(
        1920, 1080, 1024, 576))
    movie._print_seed_outpaint_plan(plain, movie._story_paths("s1"), None)
    printed = capsys.readouterr().out
    assert "1024x576 movie (no Qwen edit: the seed only needs scaling), write " in printed
    assert "1024x576 movie (decided at Phase 0), write " in printed
    narrow = tsc._seed(os.path.join(tmp, "narrow.png"), (400, 1600))
    rc, out = _main(capsys, "--seed-image", narrow, "--seed-outpaint")
    assert (rc, out.err) == (2, ASPECT_ERROR)
    shots = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(movie, "_qwen_edit", lambda: shots)
    sse._write_story(tmp, "s1")
    rc, out = _main(capsys, "--shots", "--seed-image", seed, "--seed-edit-model", "qwen21-q4", "--seed-outpaint")
    assert rc == 0, out.err
    lines = out.out.splitlines()
    i = lines.index("--- Phase 2: stills ---")
    assert lines[i + 1].startswith("Would edit the seed into every panel's still with ")
    assert " at 1024x576, seed 0, in one Qwen child" in lines[i + 1] and " at 2048x1152 and recorded in " in lines[i + 1]
    assert lines[i + 2] == "Panels: decided at Phase 2, after the Phase 0 seed outpaint"
    assert shots.calls["run_jobs"] == [] and not os.path.exists(conformed)


# --- SOT21: memory warnings -------------------------------------------------------------------------------------

MEMORY_64 = ("Warning: --seed-outpaint renders every clip at 1024x576 (144 cells of 64 px), a size measured only on "
             "a 128 GB host (about 6 min per panel); this host has 64 GiB of memory and may run out of it. "
             "Proceeding: the flag asked for 1024x576.")
CAP_77 = ("Warning: LTX_MAX_AREA_CELLS=77 asks for at most 77 cells, but --seed-outpaint fixes 1024x576 (144 cells) "
          "and ignores it.")


def test_sot21_memory_warnings(clean_env, capsys, monkeypatch):
    assert movie._seed_outpaint_warnings() == []
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "64")
    assert movie._seed_outpaint_warnings() == [MEMORY_64]
    seed = _seed(clean_env["tmp"], (1920, 1080))
    assert movie.phase0_seed(_args(seed, "s-64")) == 0
    assert capsys.readouterr().err == MEMORY_64 + "\n"
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "not-a-number")
    assert movie._seed_outpaint_warnings() == [MEMORY_64.replace("64 GiB of", "an unknown amount of")]
    monkeypatch.setenv("QWEN_LTX_MEM_GIB", "128")
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "77")
    assert movie._seed_outpaint_warnings() == [CAP_77]
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "144")
    assert movie._seed_outpaint_warnings() == []
    monkeypatch.setenv("LTX_MAX_AREA_CELLS", "abc")
    assert movie._seed_outpaint_warnings() == []


# --- SOT22: the critic in Phase 0 -------------------------------------------------------------------------------

class _Recorder(object):
    """A seed_conform stand-in whose conform_seed records its arguments and writes a 2048x1152 conformed still."""

    def __init__(self):
        self.calls = []

    def conform_seed(self, src_path, files, plan, seed, **kw):
        self.calls.append(dict(kw, src_path=src_path, action=plan["action"], seed=seed))
        os.makedirs(os.path.dirname(files["conformed"]), exist_ok=True)
        Image.new("RGB", (2048, 1152), (9, 9, 9)).save(files["conformed"])
        return None, {}


def test_sot22_the_critic_in_phase_0(clean_env, monkeypatch):
    tmp, qe = clean_env["tmp"], clean_env["qe"]
    recorder, loads = _Recorder(), []
    critic = types.SimpleNamespace(DEFAULT_ROUNDS=2)
    monkeypatch.setattr(movie, "_seed_conform", lambda: recorder)
    monkeypatch.setattr(movie, "_image_critic", lambda: loads.append(1) or critic)
    seed = _seed(tmp, (1600, 1200))
    wide = _seed(tmp, (1920, 1080))
    for story_id, path, extra, want_critic, want_rounds, want_qe in (
            ("c1", seed, ("--critic",), critic, 2, qe),
            ("c2", seed, ("--critic", "--critic-rounds", "3"), critic, 3, qe),
            ("c3", seed, (), None, None, qe),
            ("c4", wide, ("--critic",), None, None, None)):
        before = len(loads)
        assert movie.phase0_seed(_args(path, story_id, *extra)) == 0, story_id
        call = recorder.calls[-1]
        assert call["critic"] is want_critic and call["rounds"] == want_rounds and call["qe"] is want_qe, story_id
        assert (call["model_id"], call["loras"], call["seed"]) == ("qwen21-q4", [], 0), story_id
        assert len(loads) - before == (1 if want_critic is not None else 0), story_id
````


- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_seed_outpaint.py 2>&1 | tail -1`

Expected: `9 failed in ...` (no `--seed-outpaint`, no `_seed_conform`, no `_seed_outpaint_warnings`).

- [ ] **Step 3: `bin/ltx-movie`: the module docstring, the constants and the flag.** 3 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (at :123-124 before this edit). Old:

````python
failures with new seeds (--critic-rounds, default 2); the best attempt is the still, and seed_edits.json records
each panel's verdict. It loads image_critic.py by path, only with --critic.
````

New:

````python
failures with new seeds (--critic-rounds, default 2); the best attempt is the still, and seed_edits.json records
each panel's verdict. It loads image_critic.py by path, only with --critic.

Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): --seed-outpaint with --seed-image fixes
the video at 1024x576. Phase 0 conforms the seed to 16:9: it scales a seed within 3% of 16:9 and otherwise extends
the scene around it with one Qwen edit, pastes the original back over the centre at the 2048x1152 still size,
records seed_conform.json and writes seed-conformed.png, which replaces the seed for every later phase. It loads
seed_conform.py by path, only with --seed-outpaint.
````


b. Edit `qwen-agent-workspace/bin/ltx-movie` (at :171-172 before this edit). Old:

````python
SEED_DOWNSCALE_MAX_EDGE = 1024
SEED_MIN_EDGE = 64
````

New:

````python
SEED_DOWNSCALE_MAX_EDGE = 1024
SEED_MIN_EDGE = 64
# Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): the fixed video size and the default
# Qwen model of --seed-outpaint.
SEED_OUTPAINT_SIZE = (1024, 576)
SEED_OUTPAINT_CELLS = 144
SEED_OUTPAINT_MODEL = "qwen21-q4"
SEED_OUTPAINT_MEMORY_WARNING = ("Warning: --seed-outpaint renders every clip at 1024x576 (144 cells of 64 px), a "
                                "size measured only on a 128 GB host (about 6 min per panel); this host has %s "
                                "memory and may run out of it. Proceeding: the flag asked for 1024x576.")
SEED_OUTPAINT_CAP_WARNING = ("Warning: LTX_MAX_AREA_CELLS=%s asks for at most %d cells, but --seed-outpaint fixes "
                             "1024x576 (144 cells) and ignores it.")
````


c. Edit `qwen-agent-workspace/bin/ltx-movie` (at :477-478 before this edit). Old:

````python
    parser.add_argument("--critic-rounds", dest="critic_rounds", type=int, default=None, metavar="N",
                         help="with --critic: at most N redo rounds (0 to 4, default 2; 0 judges without redoing)")
````

New:

````python
    parser.add_argument("--critic-rounds", dest="critic_rounds", type=int, default=None, metavar="N",
                         help="with --critic: at most N redo rounds (0 to 4, default 2; 0 judges without redoing)")
    parser.add_argument("--seed-outpaint", dest="seed_outpaint", action="store_true",
                         help="with --seed-image: render every clip at a fixed 1024x576 (16:9) whatever the seed's "
                              "shape. Phase 0 scales a seed within 3%% of 16:9 (cropping at most that sliver) and "
                              "otherwise extends the scene around it with one Qwen edit (--seed-edit-model's model "
                              "when it names one, else qwen21-q4), so nothing is cropped and there are no bars; "
                              "the original is pasted back over the centre and seed-conformed.png replaces the "
                              "seed for every later phase. A Qwen edit that cannot run stops the movie. Allows "
                              "--video-width 1024 --video-height 576. See "
                              "docs/superpowers/specs/2026-11-27-seed-outpaint-design.md.")
````


- [ ] **Step 4: `bin/ltx-movie`: the loader, the paths helper and `_resolve_seed_outpaint`.** 2 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (at :1046 before this edit). Old:

````python
    return importlib.machinery.SourceFileLoader("image_critic", os.path.join(WS, "image_critic.py")).load_module()
````

New:

````python
    return importlib.machinery.SourceFileLoader("image_critic", os.path.join(WS, "image_critic.py")).load_module()


def _seed_conform():
    """seed_conform.py (seed outpaint spec 2.5), loaded by path and only with --seed-outpaint, so a run without
    it and the deploy package never read it."""
    return importlib.machinery.SourceFileLoader("seed_conform", os.path.join(WS, "seed_conform.py")).load_module()


def _seed_conform_paths(story_dir):
    """Phase 0's seed outpaint files in the story directory (seed outpaint spec 2.5)."""
    return {"conformed": os.path.join(story_dir, "seed-conformed.png"),
            "record": os.path.join(story_dir, "seed_conform.json"),
            "work": os.path.join(story_dir, "seed_conform_work")}
````


b. Edit `qwen-agent-workspace/bin/ltx-movie` (at :1400-1404 before this edit). Old:

````python
    path = os.path.join(WS, "image_critic.py")
    if not os.path.isfile(path):
        print("Error: --critic needs %s, which this workspace does not have" % path, file=sys.stderr)
        return 2
    return 0
````

New:

````python
    path = os.path.join(WS, "image_critic.py")
    if not os.path.isfile(path):
        print("Error: --critic needs %s, which this workspace does not have" % path, file=sys.stderr)
        return 2
    return 0


def _resolve_seed_outpaint(args):
    """--seed-outpaint (seed outpaint spec 2.5): returns 0, or 2 after one Error: line. Reads no weights: Phase 0
    checks the Qwen model, and only when the seed needs an outpaint."""
    if not getattr(args, "seed_outpaint", False):
        return 0
    if not getattr(args, "seed_image", None):
        print("Error: --seed-outpaint needs --seed-image", file=sys.stderr)
        return 2
    path = os.path.join(WS, "seed_conform.py")
    if not os.path.isfile(path):
        print("Error: --seed-outpaint needs %s, which this workspace does not have" % path, file=sys.stderr)
        return 2
    return 0
````


- [ ] **Step 5: `bin/ltx-movie`: the Phase 0 helpers, `phase0_seed`'s branch and `_phase0_seed_outpaint`.** 3 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (at :1960 before this edit). Old:

````python
def phase0_seed(args):
````

New:

````python
def _seed_outpaint_selection(args):
    """(model ID, LoRAs) of the seed outpaint edit (seed outpaint spec 2.5): --seed-edit-model's Qwen model when it
    names one, else SEED_OUTPAINT_MODEL; never --seed-edit-lora's LoRAs."""
    if getattr(args, "seed_edit", None):
        return args.seed_edit["qwen_model"], []
    return SEED_OUTPAINT_MODEL, []


def _seed_outpaint_warnings():
    """The warning lines of a fixed 1024x576 render on this host (seed outpaint spec 5.5): memory unknown or below
    the autotune big tier, and an LTX_MAX_AREA_CELLS cap below 144. Never stops the run."""
    lines = []
    skill = _ltx2_skill()
    mem = skill.detect_unified_memory_gib()
    if mem is None or mem < skill.AUTOTUNE_BIG_GIB:
        lines.append(SEED_OUTPAINT_MEMORY_WARNING % ("an unknown amount of" if mem is None else "%.0f GiB of" % mem))
    cap = os.environ.get("LTX_MAX_AREA_CELLS")
    if cap is not None:
        try:
            if int(cap) < SEED_OUTPAINT_CELLS:
                lines.append(SEED_OUTPAINT_CAP_WARNING % (cap, int(cap)))
        except ValueError:
            pass
    return lines


def _seed_outpaint_plan_line(seed_path, src_size, plan):
    """The seed outpaint's plan line, printed by Phase 0 and --dry-run (seed outpaint spec 2.5)."""
    if plan["action"] == "none":
        tail = "exactly 16:9; scaled to 1024x576, nothing added or cropped"
    elif plan["action"] == "scale":
        sw, sh = plan["scaled"]
        tail = "within 3%% of 16:9; scaled to cover 1024x576, cropping %d px" % ((sw - 1024) + (sh - 576))
    else:
        sides = set(band["side"] for band in plan["bands"])
        if sides <= {"top", "bottom"}:
            where = "above and below"
        elif sides <= {"left", "right"}:
            where = "left and right"
        else:
            where = "on every side"
        tail = "a Qwen edit extends the scene %s, %.0f%% of the 1024x576 frame" % (where,
                                                                                100 * plan["extension_share"])
    return "seed outpaint: %s (%dx%d after EXIF orientation): %s" % (seed_path, src_size[0], src_size[1], tail)


def _seed_outpaint_line(original, src_size, conformed, llm_path):
    """Phase 0's OK line with --seed-outpaint (seed outpaint spec 2.5)."""
    return ("seed image OK: %s (%dx%d after EXIF orientation) -> %s (2048x1152) -> video geometry 1024x576 (fixed by "
            "--seed-outpaint, residual pad 0 px, 1.87x of the measured 704x448 area); story-model copy %s"
            % (original, src_size[0], src_size[1], conformed, llm_path))


def phase0_seed(args):
````


b. Edit `qwen-agent-workspace/bin/ltx-movie` (at :2020-2022 before this edit). Old:

````python
    paths = _story_paths(args.story_id)
    print("=== Phase 0: seed image ===")
    violations, geometry = _prepare_seed_image(args.seed_image, paths["seed_downscaled"])
````

New:

````python
    paths = _story_paths(args.story_id)
    print("=== Phase 0: seed image ===")
    if getattr(args, "seed_outpaint", False):
        return _phase0_seed_outpaint(args, paths)   # seed outpaint spec 2.5
    violations, geometry = _prepare_seed_image(args.seed_image, paths["seed_downscaled"])
````


c. Edit `qwen-agent-workspace/bin/ltx-movie` (at :2032-2033 before this edit). Old:

````python
    print(_seed_geometry_line(args.seed_image, src_size, geometry, paths["seed_downscaled"]))
    return 0
````

New:

````python
    print(_seed_geometry_line(args.seed_image, src_size, geometry, paths["seed_downscaled"]))
    return 0


def _phase0_seed_outpaint(args, paths):
    """Phase 0 with --seed-outpaint (seed outpaint spec 2.5): validate the seed, conform it to the fixed 1024x576
    movie (scaled, or extended by one Qwen edit with the original pasted back), point args.seed_image at
    seed-conformed.png and write the story model's copy of it. Returns 0; 1 when the conform failed (args
    unchanged); 2 for a bad seed or an unwritable copy."""
    violations, _geometry, img = _seed_geometry(args.seed_image)
    if violations:
        for v in violations:
            print("Error: %s" % v, file=sys.stderr)
        return 2
    for line in _seed_outpaint_warnings():
        print(line, file=sys.stderr)
    fit = _image_fit()
    plan = fit.conform_plan(img.width, img.height, *SEED_OUTPAINT_SIZE)
    files = _seed_conform_paths(paths["story_dir"])
    print(_seed_outpaint_plan_line(args.seed_image, img.size, plan))
    model_id, loras = _seed_outpaint_selection(args)
    qe = critic = rounds = None
    if plan["action"] == "outpaint":
        qe = _qwen_edit()
        if getattr(args, "critic", False):
            critic = _image_critic()
            rounds = critic.DEFAULT_ROUNDS if args.critic_rounds is None else args.critic_rounds
    error, _record = _seed_conform().conform_seed(args.seed_image, files, plan, args.image_seed, qe=qe,
                                                  model_id=model_id, loras=loras, critic=critic, rounds=rounds)
    if error is not None:
        print("Error: %s" % error, file=sys.stderr)
        return 1
    args.video_width, args.video_height = SEED_OUTPAINT_SIZE
    args.seed_pad_px = 0
    args.seed_image_original = args.seed_image
    args.seed_image = files["conformed"]
    k = SEED_DOWNSCALE_MAX_EDGE / float(max(SEED_OUTPAINT_SIZE))
    llm = fit.fit_letterbox(fit.load_oriented_rgb(files["conformed"]), round(1024 * k), round(576 * k))
    try:
        llm.save(paths["seed_downscaled"], format="PNG")
    except OSError as e:
        print("Error: cannot write the downscaled seed copy to %s: %s" % (paths["seed_downscaled"], e),
              file=sys.stderr)
        return 2
    args.seed_downscaled_path = paths["seed_downscaled"]
    print(_seed_outpaint_line(args.seed_image_original, img.size, files["conformed"], paths["seed_downscaled"]))
    return 0
````


- [ ] **Step 6: `bin/ltx-movie`: the dry run (R1, R6, R7).** 6 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4294-4295 before this edit). Old:

````python
             _shots_seed_paths(paths["story_dir"])["record"]))
    if args.force_story or not known or not os.path.exists(paths["story_md"]):
````

New:

````python
             _shots_seed_paths(paths["story_dir"])["record"]))
    if getattr(args, "seed_outpaint", False):
        print("Panels: decided at Phase 2, after the Phase 0 seed outpaint")
        return
    if args.force_story or not known or not os.path.exists(paths["story_md"]):
````


b. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4336-4337 before this edit). Old:

````python
              % (os.path.join(work, "manifest_upto.json"), os.path.join(work, "render-NN.log")))
    if args.force_story or not known or not os.path.exists(paths["story_md"]):
````

New:

````python
              % (os.path.join(work, "manifest_upto.json"), os.path.join(work, "render-NN.log")))
    if getattr(args, "seed_outpaint", False):
        print("Panels: decided at Phase 2, after the Phase 0 seed outpaint")
        return
    if args.force_story or not known or not os.path.exists(paths["story_md"]):
````


c. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4410-4412 before this edit). Old:

````python
def _print_dry_run_plan(args):
    paths = _story_paths(args.story_id)
    geometry_line = None
````

New:

````python
def _print_seed_outpaint_plan(args, paths, plan):
    """Phase 0's dry-run lines with --seed-outpaint (seed outpaint spec 2.5): the warnings, then one paragraph. Loads
    neither seed_conform.py nor qwen_edit.py, and writes nothing."""
    for line in _seed_outpaint_warnings():
        print(line)
    files = _seed_conform_paths(paths["story_dir"])
    if plan is None:
        action_text = "decided at Phase 0"
    elif plan["action"] == "outpaint":
        model_id, _loras = _seed_outpaint_selection(args)
        action_text = ("one Qwen edit with %s at 1024x576, seed %d, screened with content safety (skill %s), then "
                       "the original pasted back over the centre; a blocked or failed outpaint stops the run and a "
                       "rerun reuses the recorded one" % (model_id, args.image_seed, "ltx_movie_seed_outpaint"))
        if getattr(args, "critic", False):
            action_text += "; the image critic judges it (at most %d redo rounds)" % (
                2 if args.critic_rounds is None else args.critic_rounds)
    else:
        action_text = "no Qwen edit: the seed only needs scaling"
    print("Would validate %s (readable image, every edge >= %dpx, aspect 1:3 to 3:1), conform it to 16:9 for a "
          "fixed 1024x576 movie (%s), write %s (2048x1152) and %s, and write a story-model copy of the conformed "
          "seed (1024x576) to %s. Every later phase uses %s as the seed. Nothing is cropped beyond a sliver of at "
          "most 3%% and there are no bars."
          % (args.seed_image, SEED_MIN_EDGE, action_text, files["conformed"], files["record"],
             paths["seed_downscaled"], files["conformed"]))


def _print_dry_run_plan(args):
    paths = _story_paths(args.story_id)
    geometry_line = None
    outpaint_plan = None
````


d. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4453-4455 before this edit). Old:

````python
            args.video_width, args.video_height = geometry[0], geometry[1]
            geometry_line = _seed_geometry_line(args.seed_image, img.size, geometry,
                                                paths["seed_downscaled"])
````

New:

````python
            args.video_width, args.video_height = geometry[0], geometry[1]
            geometry_line = _seed_geometry_line(args.seed_image, img.size, geometry,
                                                paths["seed_downscaled"])
    if getattr(args, "seed_image", None) and getattr(args, "seed_outpaint", False):   # seed outpaint spec 2.5
        args.video_width, args.video_height = SEED_OUTPAINT_SIZE
        if img is not None:
            outpaint_plan = _image_fit().conform_plan(img.width, img.height, *SEED_OUTPAINT_SIZE)
            geometry_line = _seed_outpaint_plan_line(args.seed_image, img.size, outpaint_plan)
        else:
            geometry_line = "seed outpaint: decided at Phase 0 (Pillow not importable in this interpreter)"
````


e. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4495-4497 before this edit). Old:

````python
    if getattr(args, "seed_image", None):
        print("--- Phase 0: seed image ---")
        print("Would validate %s (readable image, every edge >= %dpx, aspect 1:3 to 3:1), "
````

New:

````python
    if getattr(args, "seed_image", None) and getattr(args, "seed_outpaint", False):   # seed outpaint spec 2.5
        print("--- Phase 0: seed image ---")
        _print_seed_outpaint_plan(args, paths, outpaint_plan)
        print(geometry_line)
    elif getattr(args, "seed_image", None):
        print("--- Phase 0: seed image ---")
        print("Would validate %s (readable image, every edge >= %dpx, aspect 1:3 to 3:1), "
````


f. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4565-4566 before this edit). Old:

````python
            phase2_cmd += ["--seed-image", args.seed_image]
            if getattr(args, "seed_edit", None):
````

New:

````python
            phase2_cmd += ["--seed-image", args.seed_image]
            if getattr(args, "seed_outpaint", False):        # seed outpaint spec 2.5: Phase 0's conformed seed
                phase2_cmd[-1] = _seed_conform_paths(paths["story_dir"])["conformed"]
            if getattr(args, "seed_edit", None):
````


- [ ] **Step 7: `bin/ltx-movie`: `main`: the seed-vs-size check and the resolver.** 2 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4695-4700 before this edit). Old:

````python
    if getattr(args, "seed_image", None):
        if args.video_width is not None or args.video_height is not None:
            print("Error: video geometry is derived from --seed-image; omit "
                  "--video-width/--video-height", file=sys.stderr)
            return 2
    else:
````

New:

````python
    if getattr(args, "seed_image", None):
        if getattr(args, "seed_outpaint", False):        # seed outpaint spec 2.5: 1024x576 is its own size
            if (args.video_width, args.video_height) not in ((None, None), SEED_OUTPAINT_SIZE):
                print("Error: --seed-outpaint renders at 1024x576; omit --video-width/--video-height or give "
                      "1024 and 576", file=sys.stderr)
                return 2
        elif args.video_width is not None or args.video_height is not None:
            print("Error: video geometry is derived from --seed-image; omit "
                  "--video-width/--video-height", file=sys.stderr)
            return 2
    else:
````


b. Edit `qwen-agent-workspace/bin/ltx-movie` (at :4756-4758 before this edit). Old:

````python
    rc = _resolve_critic(args)
    if rc:
        return rc
````

New:

````python
    rc = _resolve_critic(args)
    if rc:
        return rc
    rc = _resolve_seed_outpaint(args)
    if rc:
        return rc
````


- [ ] **Step 8: Run the tests and see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_seed_outpaint.py 2>&1 | tail -1 && /usr/bin/python3 -m py_compile bin/ltx-movie && echo py39 ok && ls -l bin/ltx-movie | cut -c1-10`

Expected: `9 passed, ... warnings in ...`; `py39 ok`; `-rwxr-xr-x`.

- [ ] **Step 9: The `NEW_PY` pin.** Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (at :223 before this edit). Old:

````python
          "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py")
````

New:

````python
          "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py",
          "tests/test_ltx_movie_seed_outpaint.py")
````


- [ ] **Step 10: The QET11 pin.** Edit `qwen-agent-workspace/tests/test_qwen_edit.py` (at :406 before this edit). Old:

````python
        "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py"]
````

New:

````python
        "tests/test_movie_ui_critic.py", "seed_conform.py", "tests/test_seed_conform.py",
        "tests/test_ltx_movie_seed_outpaint.py"]
````


- [ ] **Step 11: Verify Task 2.** About 20 seconds.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_seed_outpaint.py tests/test_ltx_movie_offline.py tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_seed_edit.py tests/test_seed_conform.py tests/test_image_critic.py tests/test_qwen_edit.py tests/test_movie_ui_builder.py tests/test_shots_mode.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 tests/test_ltx_movie_offline.py 2>/dev/null | tail -1
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git status --short -- .
```

Expected: `FAILED tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` (by design: `bin/ltx-movie` changed; Task 3 re-pins it) and `1 failed, 235 passed, ... warnings in ...`; `OK 347/347` (L29d included, R1); ` M bin/ltx-movie`, ` M tests/test_movie_ui_builder.py`, ` M tests/test_qwen_edit.py`, `?? tests/test_ltx_movie_seed_outpaint.py`. Any other failure is a stop-and-report.

- [ ] **Step 12: Commit C2.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git add bin/ltx-movie tests/test_ltx_movie_seed_outpaint.py tests/test_movie_ui_builder.py tests/test_qwen_edit.py && git diff --cached --name-only | wc -l && git commit -m "ltx-movie: --seed-outpaint conforms any seed to a fixed 1024x576 movie in Phase 0, extending the scene with one Qwen edit (seed outpaint hooks)" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `4`, one commit, and its full 40-hex sha (Task 3 reads it from `HEAD`).

---

### Task 3: re-baseline `test_mut26` to C2 (commit C3, test-only; spec 6.4 C3)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py`: `test_mut26`'s comment chain and `BASELINE` (`BASELINE = "ef99facfc4331d41325decec3f9b16a2c8e0b818"`).
- Nothing else. C3 comes immediately after C2, with no commit between them.

**Interfaces:**
- Consumes (Task 2): the C2 commit, `HEAD` at the start of this task.
- Produces: `BASELINE = "<C2 full sha>"`. From here on every commit keeps `test_mut26` green; a later commit that changes `bin/ltx-movie` needs its own BASELINE commit right after it (Global Constraints).

- [ ] **Step 1: Check that `HEAD` is C2.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l`

Expected: the C2 sha followed by `ltx-movie: --seed-outpaint conforms any seed to a fixed 1024x576 movie in Phase 0, extending the scene with one Qwen edit (seed outpaint hooks)`; `0`. Anything else: stop.

- [ ] **Step 2: Run `test_mut26` to see it fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1`

Expected: `1 failed, 11 deselected in ...`.

- [ ] **Step 3: Write C2's sha into the pin.** The sha is known only now, so this step runs a script instead of the Edit tool. It replaces exactly two texts, each of which must occur once: the line `    BASELINE = "ef99facfc4331d41325decec3f9b16a2c8e0b818"` becomes `    BASELINE = "<C2 sha>"`, and the chain's end `ef99facfc4331d41325decec3f9b16a2c8e0b818 (image critic hooks).` becomes `ef99facfc4331d41325decec3f9b16a2c8e0b818 (image critic hooks), then to <C2 sha> (seed outpaint hooks).`

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 - "$(git rev-parse HEAD)" <<'EOF'
import sys
sha = sys.argv[1]
assert len(sha) == 40
path = "tests/test_movie_ui_builder.py"
with open(path, encoding="utf-8") as f:
    text = f.read()
old_base = '    BASELINE = "ef99facfc4331d41325decec3f9b16a2c8e0b818"\n'
old_chain = "ef99facfc4331d41325decec3f9b16a2c8e0b818 (image critic hooks).\n"
assert text.count(old_base) == 1 and text.count(old_chain) == 1
text = text.replace(old_base, '    BASELINE = "%s"\n' % sha)
text = text.replace(old_chain, "ef99facfc4331d41325decec3f9b16a2c8e0b818 (image critic hooks), then to %s "
                               "(seed outpaint hooks).\n" % sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("BASELINE ->", sha)
EOF
git diff --stat
```

Expected: `BASELINE -> <C2 sha>`; `1 file changed, 2 insertions(+), 2 deletions(-)`.

- [ ] **Step 4: Run the builder tests.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py 2>&1 | tail -1`

Expected: `12 passed in ...`.

- [ ] **Step 5: Commit C3.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git add tests/test_movie_ui_builder.py && git diff --cached --name-only && git commit -m "tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the seed-outpaint hooks commit" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_builder.py` only, then one commit.

- [ ] **Step 6: Verify at C3: the full suite and the 3.9 compile.** About 21 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../so-baseline/full-c3.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../so-baseline/full-c3-failures.txt; tail -1 ../../so-baseline/full-c3.log; comm -13 ../../so-baseline/full-base-failures.txt ../../so-baseline/full-c3-failures.txt
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && /usr/bin/python3 -m py_compile bin/ltx-movie && echo py39 ok
```

Expected: the summary line (`28 failed, 3020 passed, 2 skipped, ... in ...` during planning), then **nothing** from `comm`; `py39 ok`. A `comm` line is a stop-and-report.

---

### Task 4: the movie UI (commit C4; spec 2.6-2.8, 6.3, 6.4 C4; SOT23-SOT28; Review Focus 5; R3-R5, R7, R11)

**Files:**
- Modify `qwen-agent-workspace/movie_ui_lib.py`: `DEFAULT_FIELDS` (:957), `FIELD_FLAGS` (:984, :985-986), `build_argv` (:1054-1055), rule 7 (:1631-1632), `_rule_critic`'s tail (:1174-1175), the 12f line (:1668).
- Modify `qwen-agent-workspace/movie_ui_batch.py` (pinned by `test_cl_t34`): `GROUPS` (:35), `FIELD_LEVELS` (:43), `COPY_FILES` (:52-54), `merge` (:201-202, :208-209, :219).
- Modify `qwen-agent-workspace/static/movie-ui/index.html` (:89) and `qwen-agent-workspace/static/movie-ui/app.js` (`composeSeedEditActive` :415-420, `composeFields` :573, `updateComposeButtons` :683, `fillCompose` :970).
- Modify the help fixture `qwen-agent-workspace/tests/fixtures/movie_ui/ltx-movie-help-current.txt` (:64; R5).
- Create `qwen-agent-workspace/tests/test_movie_ui_outpaint.py`.
- Modify the table pins (spec 6.4 C4, R3, R5): `tests/test_movie_ui_builder.py` (`NEW_PY`, MUT3), `tests/test_qwen_edit.py` (QET11), `tests/test_location_ui.py` (:267), `tests/test_movie_ui_extra_refs.py` (:60, :63, :132-133), `tests/test_movie_ui_qwen_edit.py` (:116, :352, :355-356), `tests/test_movie_ui_shots_seed.py` (:43, :150-151, :157), `tests/test_movie_ui_batch.py` (:33, :79), `tests/test_movie_ui_http.py` (:225), `tests/test_movie_ui_shots_zimage.py` (`FAKE_COMPOSE`, :254).
- Pinned file touched: `movie_ui_batch.py` (`test_cl_t34` fails by design at C4; Task 5 re-pins it). No `PIPELINE_FILES` member: `test_mut26` stays green.

**Interfaces:**
- Consumes (Task 2): the argv flag `--seed-outpaint`; `SEED_OUTPAINT_SIZE` (mirrored as `lib.OUTPAINT_SIZE`).
- Consumes (existing): `lib.compose_fields`, `lib.validate_fields(fields, ws_real, state)`, `lib.build_argv(fields, ws_real, state, py=sys.executable)`, `batch.merge(last_fields, variant, story_id, fork_id, ws_real) -> (orig, fork, warnings)`, `batch.argv_of`, `batch.original_fields`; the page helpers `$` and `show`; the tests' `mt.fields`, `mt.set_home`, `mt.make_stub_workspace`, `mt.PNG`, `_clean_env` and `_function` (`test_movie_ui_qwen_edit.py`), `_node` (`test_movie_ui_shots_zimage.py`).
- Produces:
  - `lib.DEFAULT_FIELDS["seed_outpaint"] = False` (right after `critic`); `("seed_outpaint", ("--seed-outpaint",))` right before `("critic", ...)` in `lib.FIELD_FLAGS`; `lib.OUTPAINT_SIZE = (1024, 576)`; `lib._rule_seed_outpaint(fields) -> [str]` (V1 rule 12g); rule 7 admits a seed with exactly 1024x576 when `seed_outpaint is True`.
  - `batch.FIELD_LEVELS["seed_outpaint"] = "stills"`; `"seed_outpaint"` ends `batch.GROUPS[1]`; `batch.COPY_FILES["render"]` and `["stills"]` end with `("seed-conformed.png", "seed_conform.json")`; `merge` keeps the seed for a 1024x576 variant of an outpainted original and, after the loop, clears `seed_outpaint` whenever the fork has no seed, so the fork does not depend on the variant's key order (R11).
  - Page ids `c-seed-outpaint-box` (hidden, no `data-field`) and `c-seed-outpaint`; JS `composeOutpaintActive()`; `composeFields(...).seed_outpaint: bool`.

- [ ] **Step 1: Write the failing tests.** Create `qwen-agent-workspace/tests/test_movie_ui_outpaint.py` with exactly this content:

````python
"""Tests for the seed outpaint's movie-ui side (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md, Section
6.3: SOT23-SOT28): the Compose field, flag and argv, V1 rule 7's relaxation and rule 12g, the batch level, group,
merge and copy list, the static page, the rule that the server never names seed_conform or image_critic, and a
seed folder's per-row check.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_outpaint.py

Stdlib and pytest (node when it is on PATH). The V1 tests use a stub workspace whose bin/ltx-movie prints
tests/fixtures/movie_ui/ltx-movie-help-current.txt. No test starts a server, a job or a model.
"""

import os
import re
import shutil
import subprocess

import pytest

import movie_ui_testutil as mt
import movie_ui_batch as batch
import movie_ui_lib as lib
from test_movie_ui_qwen_edit import _clean_env, _function
from test_movie_ui_shots_zimage import _node

WS = mt.WS
UP = "a" * 64 + ".png"
UNC = [{"id": "uncensored", "scale": 1}]
SIZE_ERROR = "the seed outpaint renders at 1024x576: leave the resolution empty or set it to 1024x576"
BOTH_ERROR = "give a seed image or a resolution, not both"
LABEL = ('      <label id="c-seed-outpaint-box" hidden><input id="c-seed-outpaint" type="checkbox"> Fill to 16:9 '
         '(outpaint): every clip renders at 1024 × 576, and a Qwen edit extends the scene around a seed of any shape '
         'instead of cropping it or adding bars; the seed itself is pasted back unchanged. Adds one Qwen edit before '
         'the story (the Qwen model picked below, else Qwen-Image-2.1 q4).</label>\n')


@pytest.fixture
def v1_env(monkeypatch, tmp_path):
    state = mt.set_home(monkeypatch, tmp_path)
    _clean_env(monkeypatch, tmp_path)
    ws = mt.make_stub_workspace(tmp_path)
    with open(os.path.join(state, "uploads", UP), "wb") as f:
        f.write(mt.PNG)
    return {"state": state, "ws": ws}


def _page():
    static = os.path.join(WS, "static", "movie-ui")
    with open(os.path.join(static, "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(static, "app.js"), encoding="utf-8") as f:
        js = f.read()
    return static, html, js


# --- SOT23: field, flag, argv -----------------------------------------------------------------------------------

def test_sot23_field_flag_and_argv(v1_env):
    state = v1_env["state"]
    keys = list(lib.DEFAULT_FIELDS)
    assert lib.DEFAULT_FIELDS["seed_outpaint"] is False and keys[keys.index("critic") + 1] == "seed_outpaint"
    flags = [k for k, _f in lib.FIELD_FLAGS]
    assert dict(lib.FIELD_FLAGS)["seed_outpaint"] == ("--seed-outpaint",)
    assert flags[flags.index("seed_outpaint") + 1] == "critic"
    assert lib.OUTPAINT_SIZE == (1024, 576)
    f = mt.fields(WS, seed_upload=UP, action="movie", mode="shots", seed_edit_model="qwen21-q4",
                  seed_edit_loras=UNC, critic=True, seed_outpaint=True)
    argv = lib.build_argv(f, WS, state)
    assert argv.count("--seed-outpaint") == 1
    assert argv.index("--seed-image") < argv.index("--critic") < argv.index("--seed-outpaint")
    golden = [a for a in argv if a != "--seed-outpaint"]
    assert lib.build_argv(dict(f, seed_outpaint=False), WS, state) == golden
    assert lib.build_argv(dict((k, v) for k, v in f.items() if k != "seed_outpaint"), WS, state) == golden
    chained = lib.build_argv(mt.fields(WS, seed_upload=UP, action="movie", width=1024, height=576,
                                       seed_outpaint=True), WS, state)
    i = chained.index("--seed-image")
    assert chained[i:i + 3] == ["--seed-image", os.path.join(state, "uploads", UP), "--seed-outpaint"]
    assert "--video-width" not in chained and "--video-height" not in chained
    assert "--seed-outpaint" not in lib.build_argv(mt.fields(WS, action="movie", seed_outpaint=True), WS, state)


# --- SOT24: V1 --------------------------------------------------------------------------------------------------

def test_sot24_v1(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]

    def errors(**overrides):
        return lib.validate_fields(mt.fields(ws, **overrides), ws, state)

    assert errors(seed_upload=UP, seed_outpaint="yes") == ["seed outpaint must be true or false"]
    assert errors(seed_upload=UP, seed_outpaint=1) == ["seed outpaint must be true or false"]
    assert errors(seed_outpaint=True) == ["the seed outpaint needs a seed image"]
    assert errors(seed_upload=UP, seed_outpaint=True) == []
    assert errors(seed_upload=UP, width=1024, height=576, seed_outpaint=True) == []
    assert errors(seed_upload=UP, width=704, height=448, seed_outpaint=True) == [SIZE_ERROR]
    assert errors(seed_upload=UP, width=1024, height=576, seed_outpaint=False) == [BOTH_ERROR]
    assert errors(seed_upload=UP, width=1024, height=576) == [BOTH_ERROR]
    assert errors(width=1024, height=576) == [] and errors(seed_upload=UP) == []
    assert lib.validate_fields(dict((k, v) for k, v in mt.fields(ws, seed_upload=UP).items()
                                    if k != "seed_outpaint"), ws, state) == []
    assert errors(seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_outpaint=True, critic=True) == []


# --- SOT25: batch -----------------------------------------------------------------------------------------------

def test_sot25_batch(v1_env):
    state = v1_env["state"]
    assert batch.FIELD_LEVELS["seed_outpaint"] == "stills"
    assert "seed_outpaint" in [group for group in batch.GROUPS if "seed_upload" in group][0]
    assert batch.COPY_FILES["render"][-2:] == batch.COPY_FILES["stills"][-2:] == (
        "seed-conformed.png", "seed_conform.json")
    orig = mt.fields(WS, seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_edit_loras=UNC,
                     seed_outpaint=True)

    def fork_of(settings, base=orig):
        return batch.merge(base, {"settings": settings, "prompt": {}}, "s1", None, WS)

    o, fork, _w = fork_of({"width": 1024, "height": 576})
    assert (fork["seed_upload"], fork["seed_edit_model"], fork["seed_edit_loras"], fork["seed_outpaint"]) == (
        UP, "qwen21-q4", UNC, True)
    assert batch.argv_of(fork, "s1", WS, state) == batch.argv_of(o, "s1", WS, state)
    _o, fork, _w = fork_of({"width": 704, "height": 448})
    assert (fork["seed_upload"], fork["seed_edit_model"], fork["seed_edit_loras"], fork["seed_outpaint"],
            fork["width"], fork["height"]) == (None, None, None, False, 704, 448)
    _o, fork, _w = fork_of({"seed_upload": None})
    assert (fork["seed_upload"], fork["seed_outpaint"]) == (None, False)
    assert fork_of({"width": 1024, "height": 576, "panels": 12})[1] == fork_of(
        {"panels": 12, "height": 576, "width": 1024})[1]
    assert fork_of({"width": 704, "height": 448})[1] == fork_of({"height": 448, "width": 704})[1]
    plain = dict(orig, seed_outpaint=False)
    _o, fork, _w = fork_of({"width": 1024, "height": 576}, plain)
    want = batch.original_fields(plain, "s1", WS)
    want.update(width=1024, height=576, seed_upload=None, seed_edit_model=None, seed_edit_loras=None, extra_refs=[],
                critic=False, seed_outpaint=False)
    assert fork == want


def test_sot25_batch_merge_ignores_key_order():
    """Spec 2.8.4 (plan ruling R11): rule 12g's clear runs after the loop, so a variant that sets seed_outpaint
    gives one fork whatever the order of its keys."""
    orig = mt.fields(WS, seed_upload=UP, mode="shots", seed_edit_model="qwen21-q4", seed_edit_loras=UNC,
                     seed_outpaint=True)

    def fork_of(settings, base=orig):
        return batch.merge(base, {"settings": settings, "prompt": {}}, "s1", None, WS)[1]

    fork = fork_of({"width": 704, "height": 448, "seed_outpaint": True})
    assert fork == fork_of({"seed_outpaint": True, "height": 448, "width": 704})
    assert (fork["seed_upload"], fork["seed_outpaint"], fork["width"], fork["height"]) == (None, False, 704, 448)
    fork = fork_of({"seed_upload": None, "seed_outpaint": True})
    assert fork == fork_of({"seed_outpaint": True, "seed_upload": None})
    assert (fork["seed_upload"], fork["seed_outpaint"]) == (None, False)
    assert fork_of({"seed_outpaint": True}, mt.fields(WS))["seed_outpaint"] is False


# --- SOT26: the page --------------------------------------------------------------------------------------------

def test_sot26_the_page():
    static, html, js = _page()
    for element in ("c-seed-outpaint-box", "c-seed-outpaint"):
        assert html.count('id="%s"' % element) == 1, element
    assert html.count(LABEL) == 1
    assert (html.index('id="c-folder-list"') < html.index('id="c-seed-outpaint-box"')
            < html.index('<div data-field="seed_edit"'))
    tag = re.search(r'<label id="c-seed-outpaint-box"[^>]*>', html).group(0)
    assert tag == '<label id="c-seed-outpaint-box" hidden>' and "data-field" not in tag
    for text in ("function composeOutpaintActive() {",
                 'out.seed_outpaint = composeOutpaintActive() && $("#c-seed-outpaint").checked;',
                 'show($("#c-seed-outpaint-box"), composeOutpaintActive());',
                 '$("#c-seed-outpaint").checked = f.seed_outpaint === true;'):
        assert js.count(text) == 1, text
    assert 'out.seed_outpaint = ' in _function(js, "  function composeFields(action) {")
    assert 'show($("#c-seed-outpaint-box")' in _function(js, "  function updateComposeButtons() {")
    assert '$("#c-seed-outpaint").checked = ' in _function(js, "  function fillCompose(fields) {")
    for name, text in (("index.html", html), ("app.js", js)):
        for pattern in (r"https?://", r"\son[a-z]+=", r"style=", r"\bconfirm\(", r"innerHTML"):
            assert not re.search(pattern, text), (name, pattern)
    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", os.path.join(static, "app.js")], capture_output=True, text=True,
                              timeout=60)
        assert proc.returncode == 0, proc.stderr


# --- Review Focus 5: composeFields sends the flag only while the box can show, a seed folder included ----------

FAKE_PAGE = (
    'const E = {};\n'
    'function $(selector) {\n'
    '  if (!E[selector]) { E[selector] = {value: "", checked: false, options: [], selectedOptions: []}; }\n'
    '  return E[selector];\n'
    '}\n'
    'const S = {ws: "w", seedUpload: null, composeEngine: "qwen", options: {supported: {}}, extrasOn: false,\n'
    '  extraRefs: []};\n'
    'const COMPOSE_PICKER = {selection: function () { return {model: "qwen21-q4", loras: []}; }};\n'
    'function composeSeedEditActive() { return true; }\n'
    'function textOrNull() { return null; }\n'
    'function numberOrNull() { return null; }\n'
    'function collectLoras() { return []; }\n'
    'function run(mode, radio, upload, ticked, supported) {\n'
    '  $("#c-mode").value = mode;\n'
    '  $("#c-res-seed").checked = radio === "seed";\n'
    '  $("#c-res-folder").checked = radio === "folder";\n'
    '  $("#c-res-size").checked = radio === "size";\n'
    '  S.seedUpload = upload;\n'
    '  S.options.supported = supported === false ? {seed_outpaint: false} : {};\n'
    '  $("#c-seed-outpaint").checked = ticked;\n'
    '  const out = composeFields("story");\n'
    '  return [out.seed_outpaint, out.seed_upload];\n'
    '}\n')


def test_so_review_focus_5_compose_fields_sends_the_flag_only_when_the_box_shows():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = _page()[2]
    script = FAKE_PAGE + _function(js, "  function composeOutpaintActive() {") + _function(
        js, "  function composeFields(action) {") + (
        'console.log(JSON.stringify([run("chained", "seed", "u.png", true), run("shots", "folder", null, true),\n'
        '  run("chained", "seed", "u.png", false), run("chained", "size", null, true),\n'
        '  run("chained", "seed", null, true), run("no_stills", "seed", "u.png", true),\n'
        '  run("chained", "seed", "u.png", true, false)]));')
    assert _node(script) == [[True, "u.png"], [True, None], [False, "u.png"], [False, None], [False, None],
                             [False, "u.png"], [False, "u.png"]]


# --- SOT27: the server never names the modules (the record's file name seed_conform.json is not the module) ------

def test_sot27_the_server_never_names_the_modules():
    for rel in ("movie_ui_server.py", "movie_ui_lib.py", "movie_ui_seedgen.py", "movie_ui_batch.py",
                "movie_ui_seedfolder.py"):
        with open(os.path.join(WS, rel), encoding="utf-8") as f:
            source = f.read()
        assert not re.search(r"seed_conform(?!\.json)", source) and "image_critic" not in source, rel
    with open(os.path.join(WS, "movie_ui_batch.py"), encoding="utf-8") as f:
        assert f.read().count("seed_conform") == 2     # the two COPY_FILES names of the record (plan ruling R4)


# --- SOT28: seed folders carry the flag -------------------------------------------------------------------------

def test_sot28_seed_folders_carry_the_flag(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]
    body = {"ws": ws, "story_id": "folder-1", "narrative": "A ronin rescues a child from a burning village.",
            "action": "story", "mode": "chained", "seed_upload": None, "seed_outpaint": True}
    fields = lib.compose_fields(body)
    assert fields["seed_outpaint"] is True and fields["seed_upload"] is None
    assert lib.validate_fields(fields, ws, state) == ["the seed outpaint needs a seed image"]
    row = dict(fields, story_id="folder-1-a", seed_upload=UP)
    assert lib.validate_fields(row, ws, state) == []
    argv = lib.build_argv(row, ws, state)
    assert argv[argv.index("--seed-image") + 2] == "--seed-outpaint"
````


- [ ] **Step 2: Run them to see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_outpaint.py 2>&1 | tail -1`

Expected: `8 failed in ...`.

- [ ] **Step 3: `movie_ui_lib.py`.** 7 Edits, in this order.

a. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :957 before this edit). Old:

````python
    "critic": False,
````

New:

````python
    "critic": False,
    "seed_outpaint": False,
````


b. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :985 before this edit). Old:

````python
    ("no_review", ("--no-review",)), ("critic", ("--critic",)), ("extra_refs", ("--extra-ref",)),
````

New:

````python
    ("no_review", ("--no-review",)), ("seed_outpaint", ("--seed-outpaint",)), ("critic", ("--critic",)),
    ("extra_refs", ("--extra-ref",)),
````


c. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :987-988 before this edit). Old:

````python
    ("seed_edit", ("--seed-edit-model", "--seed-edit-lora")),
)
````

New:

````python
    ("seed_edit", ("--seed-edit-model", "--seed-edit-lora")),
)
OUTPAINT_SIZE = (1024, 576)   # bin/ltx-movie SEED_OUTPAINT_SIZE (seed outpaint spec 2.6)
````


d. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :1057-1058 before this edit). Old:

````python
        if fields.get("critic") is True:
            argv.append("--critic")   # image critic spec 2.10
````

New:

````python
        if fields.get("critic") is True:
            argv.append("--critic")   # image critic spec 2.10
        if fields.get("seed_outpaint") is True:
            argv.append("--seed-outpaint")   # seed outpaint spec 2.6
````


e. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :1636-1637 before this edit). Old:

````python
    if seed is not None and (width is not None or height is not None):
        errors.append("give a seed image or a resolution, not both")
````

New:

````python
    if seed is not None and (width is not None or height is not None):
        if fields.get("seed_outpaint") is not True:
            errors.append("give a seed image or a resolution, not both")
        elif (width, height) != OUTPAINT_SIZE:
            errors.append("the seed outpaint renders at 1024x576: leave the resolution empty or set it to "
                          "1024x576")
````


f. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :1179-1180 before this edit). Old:

````python
        return ["the image critic needs shots mode with a seed image and a Qwen seed edit model"]
    return []
````

New:

````python
        return ["the image critic needs shots mode with a seed image and a Qwen seed edit model"]
    return []


def _rule_seed_outpaint(fields):
    """V1 rule 12g (seed outpaint spec 2.6): seed_outpaint is a bool, and true only with a seed image."""
    value = fields.get("seed_outpaint", False)
    if not isinstance(value, bool):
        return ["seed outpaint must be true or false"]
    if value and fields.get("seed_upload") is None:
        return ["the seed outpaint needs a seed image"]
    return []
````


g. Edit `qwen-agent-workspace/movie_ui_lib.py` (at :1687 before this edit). Old:

````python
    errors += _rule_critic(fields)                                           # 12f
````

New:

````python
    errors += _rule_critic(fields)                                           # 12f
    errors += _rule_seed_outpaint(fields)                                    # 12g
````


- [ ] **Step 4: `movie_ui_batch.py`.** 6 Edits, in this order.

a. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :35 before this edit). Old:

````python
          ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs", "critic"))
````

New:

````python
          ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs", "critic",
           "seed_outpaint"))
````


b. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :44 before this edit). Old:

````python
    "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
````

New:

````python
    "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
    "seed_outpaint": "stills",
````


c. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :54-56 before this edit). Old:

````python
    "render": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "catalog_loras.json",
               "manifest.json", "seed_edits.json"),
    "stills": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt"),
````

New:

````python
    "render": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "catalog_loras.json",
               "manifest.json", "seed_edits.json", "seed-conformed.png", "seed_conform.json"),
    "stills": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "seed-conformed.png",
               "seed_conform.json"),
````


d. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :204-205 before this edit). Old:

````python
    fork["story_id"] = fork_id or story_id
    for key, value in variant["settings"].items():
````

New:

````python
    fork["story_id"] = fork_id or story_id
    keep_seed = (variant["settings"].get("seed_outpaint", orig.get("seed_outpaint")) is True     # seed outpaint 2.8
                 and (variant["settings"].get("width"), variant["settings"].get("height")) == lib.OUTPAINT_SIZE)
    for key, value in variant["settings"].items():
````


e. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :213-217 before this edit). Old:

````python
        elif key in ("width", "height"):
            fork["seed_upload"] = None
            fork["seed_edit_model"] = fork["seed_edit_loras"] = None
            fork["extra_refs"] = []                                       # rule 12e: no extras without an edit
            fork["critic"] = False                                        # rule 12f: no critic without an edit
````

New:

````python
        elif key in ("width", "height"):
            if keep_seed:
                continue          # seed outpaint: 1024x576 is the outpaint's own size, so the seed stays
            fork["seed_upload"] = None
            fork["seed_edit_model"] = fork["seed_edit_loras"] = None
            fork["extra_refs"] = []                                       # rule 12e: no extras without an edit
            fork["critic"] = False                                        # rule 12f: no critic without an edit
````


f. Edit `qwen-agent-workspace/movie_ui_batch.py` (at :226 before this edit; R11: the only `seed_outpaint` clear, after the loop). Old:

````python
    if fork["mode"] == "shots" and orig["mode"] != "shots" and fork["seed_edit_model"] == "as-is":
````

New:

````python
    if fork["seed_upload"] is None:
        fork["seed_outpaint"] = False       # rule 12g: no outpaint without a seed (after the loop: any key order)
    if fork["mode"] == "shots" and orig["mode"] != "shots" and fork["seed_edit_model"] == "as-is":
````


- [ ] **Step 5: The page.** 1 Edit to `index.html`, then 4 to `app.js`, in this order.

a. Edit `qwen-agent-workspace/static/movie-ui/index.html` (at :89 before this edit). Old:

````html
      <ul id="c-folder-list" class="muted" hidden></ul>
````

New:

````html
      <ul id="c-folder-list" class="muted" hidden></ul>
      <label id="c-seed-outpaint-box" hidden><input id="c-seed-outpaint" type="checkbox"> Fill to 16:9 (outpaint): every clip renders at 1024 × 576, and a Qwen edit extends the scene around a seed of any shape instead of cropping it or adding bars; the seed itself is pasted back unchanged. Adds one Qwen edit before the story (the Qwen model picked below, else Qwen-Image-2.1 q4).</label>
````


b. Edit `qwen-agent-workspace/static/movie-ui/app.js` (at :415-420 before this edit). Old:

````js
  function composeSeedEditActive() {
    const supported = (S.options && S.options.supported) || {};
    const mode = $("#c-mode").value;
    return supported.seed_edit !== false && (mode === "chained" || mode === "shots")
      && (($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked);
  }
````

New:

````js
  function composeSeedEditActive() {
    const supported = (S.options && S.options.supported) || {};
    const mode = $("#c-mode").value;
    return supported.seed_edit !== false && (mode === "chained" || mode === "shots")
      && (($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked);
  }

  function composeOutpaintActive() {
    const supported = (S.options && S.options.supported) || {};
    const mode = $("#c-mode").value;
    return supported.seed_outpaint !== false && (mode === "chained" || mode === "shots")
      && (($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked);
  }
````


c. Edit `qwen-agent-workspace/static/movie-ui/app.js` (at :580 before this edit). Old:

````js
    out.critic = Boolean(seedEdit) && out.mode === "shots" && out.seed_edit_model !== "as-is" && S.composeEngine !== "zimage" && supported.critic !== false && $("#c-critic").checked;
````

New:

````js
    out.critic = Boolean(seedEdit) && out.mode === "shots" && out.seed_edit_model !== "as-is" && S.composeEngine !== "zimage" && supported.critic !== false && $("#c-critic").checked;
    out.seed_outpaint = composeOutpaintActive() && $("#c-seed-outpaint").checked;
````


d. Edit `qwen-agent-workspace/static/movie-ui/app.js` (at :691 before this edit). Old:

````js
    show($("#c-critic-box"), shotsSeed && !zimageSeed && !(S.options && S.options.supported && S.options.supported.critic === false));
````

New:

````js
    show($("#c-critic-box"), shotsSeed && !zimageSeed && !(S.options && S.options.supported && S.options.supported.critic === false));
    show($("#c-seed-outpaint-box"), composeOutpaintActive());
````


e. Edit `qwen-agent-workspace/static/movie-ui/app.js` (at :979 before this edit). Old:

````js
    $("#c-critic").checked = f.critic === true;
````

New:

````js
    $("#c-critic").checked = f.critic === true;
    $("#c-seed-outpaint").checked = f.seed_outpaint === true;
````


- [ ] **Step 6: The help fixture (R5).** Edit `qwen-agent-workspace/tests/fixtures/movie_ui/ltx-movie-help-current.txt` (at :64 before this edit). Old:

````text
  --critic-rounds N     with --critic: at most N redo rounds (0 to 4, default 2)
````

New:

````text
  --critic-rounds N     with --critic: at most N redo rounds (0 to 4, default 2)
  --seed-outpaint       with --seed-image: render every clip at a fixed 1024x576
                        (16:9) whatever the seed's shape
````


- [ ] **Step 7: Run the tests and see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_outpaint.py 2>&1 | tail -1`

Expected: `8 passed in ...`.

- [ ] **Step 8: See the table pins fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_ui.py tests/test_movie_ui_batch.py tests/test_movie_ui_builder.py tests/test_movie_ui_critic.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_shots_zimage.py tests/test_qwen_edit.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_outpaint.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'`

Expected: these 14 `FAILED` lines, then `14 failed, 142 passed, ... in ...`: `tests/test_location_ui.py::test_lu10_compose_fields_flags_and_rule_12c`, `tests/test_movie_ui_batch.py::test_bt1_every_default_field_is_classified`, `tests/test_movie_ui_builder.py::test_mut3_help_flags_fixtures_real_help_and_cache`, `tests/test_movie_ui_critic.py::test_ict23_the_page`, `tests/test_movie_ui_extra_refs.py::test_xrt19_fields_flags_and_argv`, `tests/test_movie_ui_extra_refs.py::test_xrt22_batch_levels_groups_and_merge`, `tests/test_movie_ui_extra_refs.py::test_xrt23_the_compose_control`, `tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options`, `tests/test_movie_ui_qwen_edit.py::test_qet33_fields_flags_argv_rule_12d_and_phases`, `tests/test_movie_ui_qwen_edit.py::test_qet37_the_batch_levels_groups_and_merge`, `tests/test_movie_ui_shots_seed.py::test_set19_a_render_fork_copies_seed_edits_json`, `tests/test_movie_ui_shots_seed.py::test_set21_no_new_field_flag`, `tests/test_movie_ui_shots_zimage.py::test_sz17_compose_fields_sends_as_is_for_zimage_shots_only` (ICT23, XRT23 and SZ17 are R3's `ReferenceError`), and `tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged` (by design until Task 5).

- [ ] **Step 9: The table pins.** 18 Edits in nine files, in this order; each changes only a literal that fails because a table gained the new entry (spec 6.4 C4, R3, R5).

1. (`NEW_PY` and MUT3) Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (at :224 before this edit). Old:

````python
          "tests/test_ltx_movie_seed_outpaint.py")
````

New:

````python
          "tests/test_ltx_movie_seed_outpaint.py", "tests/test_movie_ui_outpaint.py")
````


2. (`NEW_PY` and MUT3) Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (at :133 before this edit). Old:

````python
                             "--critic", "--critic-rounds"}
````

New:

````python
                             "--critic", "--critic-rounds", "--seed-outpaint"}
````


3. (`NEW_PY` and MUT3) Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (at :138 before this edit). Old:

````python
    assert set(supported) == {k for k, _flags in lib.FIELD_FLAGS} and len(supported) == 33
````

New:

````python
    assert set(supported) == {k for k, _flags in lib.FIELD_FLAGS} and len(supported) == 34
````


4. (QET11) Edit `qwen-agent-workspace/tests/test_qwen_edit.py` (at :407 before this edit). Old:

````python
        "tests/test_ltx_movie_seed_outpaint.py"]
````

New:

````python
        "tests/test_ltx_movie_seed_outpaint.py", "tests/test_movie_ui_outpaint.py"]
````


5. (LU10) Edit `qwen-agent-workspace/tests/test_location_ui.py` (at :267 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 33
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 34
````


6. (XRT19 and XRT22) Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (at :60 before this edit). Old:

````python
    assert len(lib.DEFAULT_FIELDS) == 34
````

New:

````python
    assert len(lib.DEFAULT_FIELDS) == 35
````


7. (XRT19 and XRT22) Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (at :63 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 33
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 34
````


8. (XRT19 and XRT22) Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (at :132-133 before this edit). Old:

````python
    assert batch.GROUPS[1] == ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                               "critic")
````

New:

````python
    assert batch.GROUPS[1] == ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                               "critic", "seed_outpaint")
````


9. (QET33 and QET37) Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (at :116 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 33
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 34
````


10. (QET33 and QET37) Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (at :352 before this edit). Old:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (29, 5, 34)
````

New:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (30, 5, 35)
````


11. (QET33 and QET37) Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (at :355-356 before this edit). Old:

````python
                            ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                             "critic"))
````

New:

````python
                            ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                             "critic", "seed_outpaint"))
````


12. (`FLAGS`, SET19 and SET21) Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (at :43 before this edit). Old:

````python
         "--seed-edit-lora", "--extra-ref", "--critic"}
````

New:

````python
         "--seed-edit-lora", "--extra-ref", "--critic", "--seed-outpaint"}
````


13. (`FLAGS`, SET19 and SET21) Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (at :150-151 before this edit). Old:

````python
    assert batch.COPY_FILES["render"] == ("story.md", "plan.json", "story_checks.json", "story_prompt.txt",
                                          "catalog_loras.json", "manifest.json", "seed_edits.json")
````

New:

````python
    assert batch.COPY_FILES["render"] == ("story.md", "plan.json", "story_checks.json", "story_prompt.txt",
                                          "catalog_loras.json", "manifest.json", "seed_edits.json",
                                          "seed-conformed.png", "seed_conform.json")
````


14. (`FLAGS`, SET19 and SET21) Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (at :158 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 33
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 34
````


15. (`EXPECTED_LEVELS` and BT1) Edit `qwen-agent-workspace/tests/test_movie_ui_batch.py` (at :33 before this edit). Old:

````python
    "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
````

New:

````python
    "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
    "seed_outpaint": "stills",
````


16. (`EXPECTED_LEVELS` and BT1) Edit `qwen-agent-workspace/tests/test_movie_ui_batch.py` (at :80 before this edit). Old:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (29, 5, 34)
````

New:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (30, 5, 35)
````


17. (MU14) Edit `qwen-agent-workspace/tests/test_movie_ui_http.py` (at :225 before this edit). Old:

````python
    assert all(payload["supported"].values()) and len(payload["supported"]) == 33
````

New:

````python
    assert all(payload["supported"].values()) and len(payload["supported"]) == 34
````


18. (`FAKE_COMPOSE` (R3)) Edit `qwen-agent-workspace/tests/test_movie_ui_shots_zimage.py` (at :254 before this edit). Old:

````python
    'function composeSeedEditActive() { return true; }\n'
````

New:

````python
    'function composeSeedEditActive() { return true; }\n'
    'function composeOutpaintActive() { return false; }\n'
````


- [ ] **Step 10: Run the pin set again.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_ui.py tests/test_movie_ui_batch.py tests/test_movie_ui_builder.py tests/test_movie_ui_critic.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_shots_zimage.py tests/test_qwen_edit.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_outpaint.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'`

Expected: `FAILED tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged` (by design: `movie_ui_batch.py` changed; Task 5 re-pins it) and `1 failed, 155 passed, ... in ...`.

- [ ] **Step 11: Verify Task 4: the movie-UI set, the compile and the page.** About 3 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_*.py tests/test_location_ui.py tests/test_qwen_edit.py tests/test_vlm_lifecycle.py 2>&1 | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort | comm -13 ../../so-baseline/full-base-failures.txt -
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && /usr/bin/python3 -m py_compile movie_ui_lib.py movie_ui_batch.py && echo py39 ok && node --check static/movie-ui/app.js && echo app.js ok
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git status --short -- . && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1
```

Expected:
1. Exactly one line from `comm`: `FAILED tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged`.
2. `py39 ok` and `app.js ok`.
3. ` M` for `movie_ui_batch.py`, `movie_ui_lib.py`, `static/movie-ui/app.js`, `static/movie-ui/index.html`, `tests/fixtures/movie_ui/ltx-movie-help-current.txt`, `tests/test_location_ui.py`, `tests/test_movie_ui_batch.py`, `tests/test_movie_ui_builder.py`, `tests/test_movie_ui_extra_refs.py`, `tests/test_movie_ui_http.py`, `tests/test_movie_ui_qwen_edit.py`, `tests/test_movie_ui_shots_seed.py`, `tests/test_movie_ui_shots_zimage.py`, `tests/test_qwen_edit.py`, and `?? tests/test_movie_ui_outpaint.py` (paths relative to `WS`).
4. `1 passed, 11 deselected in ...`: no pipeline file changed since C2, so no re-baseline.

- [ ] **Step 12: Commit C4.** The body names every pre-existing test file whose literal changed (spec 6.4).

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git add movie_ui_lib.py movie_ui_batch.py static/movie-ui/index.html static/movie-ui/app.js tests/fixtures/movie_ui/ltx-movie-help-current.txt tests/test_movie_ui_outpaint.py tests/test_movie_ui_builder.py tests/test_qwen_edit.py tests/test_location_ui.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_batch.py tests/test_movie_ui_http.py tests/test_movie_ui_shots_zimage.py && git diff --cached --name-only | wc -l && git commit -m "movie UI: seed outpaint checkbox in Compose, V1 rule 7 relaxation and rule 12g, batch merge and copy list (seed outpaint)" -m "The seed_outpaint compose field and --seed-outpaint flag re-count the table pins in tests/test_location_ui.py, tests/test_movie_ui_extra_refs.py, tests/test_movie_ui_qwen_edit.py, tests/test_movie_ui_shots_seed.py, tests/test_movie_ui_batch.py, tests/test_movie_ui_builder.py and tests/test_movie_ui_http.py; tests/test_qwen_edit.py and tests/test_movie_ui_builder.py list the new test file; the ltx-movie help fixture gains --seed-outpaint; tests/test_movie_ui_shots_zimage.py's node prelude gains a composeOutpaintActive stub." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `15`, one commit, and its full sha.

---

### Task 5: re-pin `test_cl_t34` to C4 (commit C5, test-only; spec 6.4 C5)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py`: `test_cl_t34_batch_forks_are_unchanged`'s `COPY_FILES` and `FIELD_LEVELS` literals and its three `acf6be3d34c367335d0a494baf627ab859bfb59d` references.
- Nothing else. C5 comes immediately after C4, with no commit between them.

**Interfaces:**
- Consumes (Task 4): the C4 commit (the last commit touching `movie_ui_batch.py`), `HEAD` at the start of this task; `batch.COPY_FILES` and `batch.FIELD_LEVELS` of Task 4.
- Produces: `test_cl_t34` pinned to C4. From here on every commit keeps it green; a later commit that changes `movie_ui_batch.py` needs its own re-pin commit right after it.

- [ ] **Step 1: Check that `HEAD` is C4.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l && git log -1 --format=%H -- movie_ui_batch.py`

Expected: the C4 sha followed by `movie UI: seed outpaint checkbox in Compose, V1 rule 7 relaxation and rule 12g, batch merge and copy list (seed outpaint)`; `0`; the C4 sha again. Anything else: stop.

- [ ] **Step 2: Run `test_cl_t34` to see it fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged 2>&1 | tail -1`

Expected: `1 failed in ...`.

- [ ] **Step 3: The two literals.** 2 Edits, in this order.

a. Edit `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` (at :405-407 before this edit). Old:

````python
        "render": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "catalog_loras.json",
                   "manifest.json", "seed_edits.json"),
        "stills": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt"),
````

New:

````python
        "render": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "catalog_loras.json",
                   "manifest.json", "seed_edits.json", "seed-conformed.png", "seed_conform.json"),
        "stills": ("story.md", "plan.json", "story_checks.json", "story_prompt.txt", "seed-conformed.png",
                   "seed_conform.json"),
````


b. Edit `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` (at :414 before this edit). Old:

````python
        "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
````

New:

````python
        "seed_edit_model": "stills", "seed_edit_loras": "stills", "extra_refs": "stills", "critic": "stills",
        "seed_outpaint": "stills",
````


- [ ] **Step 4: Write C4's sha into the pin.** Like Task 3 Step 3, the sha is known only now, so this step runs a script. It replaces every `acf6be3d34c367335d0a494baf627ab859bfb59d` in the file (exactly three: the `cat-file` argument, the skip message and the `diff` argument) with the full sha of the last commit touching `movie_ui_batch.py`.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 - "$(git log -1 --format=%H -- movie_ui_batch.py)" <<'EOF'
import sys
sha = sys.argv[1]
assert len(sha) == 40
path = "tests/test_movie_ui_seed_loras.py"
with open(path, encoding="utf-8") as f:
    text = f.read()
assert text.count("acf6be3d34c367335d0a494baf627ab859bfb59d") == 3
text = text.replace("acf6be3d34c367335d0a494baf627ab859bfb59d", sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("batch pin ->", sha)
EOF
git diff --stat
```

Expected: `batch pin -> <C4 sha>`; `1 file changed, 7 insertions(+), 5 deletions(-)`.

- [ ] **Step 5: Run the file.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_seed_loras.py 2>&1 | tail -1`

Expected: `14 passed in ...`.

- [ ] **Step 6: Commit C5.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && git add tests/test_movie_ui_seed_loras.py && git diff --cached --name-only && git commit -m "tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the seed-outpaint movie UI commit" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` only, then one commit.

- [ ] **Step 7 (controller): the full suite, the review, the PR and the live checks.**
  1. Run the full suite into `../../so-baseline/full-c5-failures.txt`, about 21 minutes:

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/so-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../so-baseline/full-c5.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../so-baseline/full-c5-failures.txt; tail -1 ../../so-baseline/full-c5.log; comm -13 ../../so-baseline/full-base-failures.txt ../../so-baseline/full-c5-failures.txt
```

     Expected: the summary line (`28 failed, 3028 passed, 2 skipped, ... in ...`), then nothing from `comm`. If `comm` prints a test in a file no task touches, rerun that file three times: green each time is a flake, to be reported and not fixed; red is a stop-and-report.
  2. The `design-reviewer` agent reviews C1, C2+C3 and C4+C5 before the work is declared done. A review fix to `bin/ltx-movie` gets its own `test_mut26` BASELINE commit right after it, and one to `movie_ui_batch.py` its own `test_cl_t34` re-pin commit (Global Constraints).
  3. The PR merges with a merge commit. Hand live checks SOL1-SOL8 (spec Section 7) to the user; SOL1-SOL2 decide the thresholds and the paste-back mode (K8). Nobody accesses macstudio.

---

## Self-review

**1. Spec coverage.**

| Spec | Where |
|---|---|
| 0.4.1, 2.1 `conform_plan`, `SCALE_TOLERANCE_PCT`, the docstring | Task 1 Steps 3-5; SOT1-SOT3, Review Focus 4 |
| 0.4.2, 2.2-2.3 `seed_conform.py` | Task 1 Step 6; SOT4-SOT12, SOT14, Review Focus 2-4 |
| 0.4.3, 2.4 `image_critic` parameters | Task 1 Steps 8-11; SOT12(d), SOT13, `tests/test_image_critic.py` unedited |
| 0.4.4, 2.5.1-2.5.4 constants, flag, loaders, resolver | Task 2 Steps 3-4, 7; SOT15 |
| 2.5.5 `main`'s seed-vs-size check | Task 2 Step 7; SOT15 |
| 2.5.6-2.5.8 Phase 0 | Task 2 Step 5; SOT16-SOT19, SOT21, SOT22, Review Focus 1 |
| 2.5.9 the dry run | Task 2 Step 6 (R1, R6, R7); SOT20 |
| 2.5.10 the docstring | Task 2 Step 3a |
| 0.4.5, 2.6 `movie_ui_lib.py` | Task 4 Step 3; SOT23, SOT24, SOT28 |
| 0.4.6, 2.8 `movie_ui_batch.py` | Task 4 Step 4; SOT25 |
| 0.4.7, 2.7 the page | Task 4 Step 5; SOT26, Review Focus 5 |
| 3 messages, 4 error handling | SOT10, SOT11, SOT12(b), SOT15, SOT18, SOT20, SOT21, SOT24 |
| 5 the memory and VLM rule | SOT8 (`wait_for_memory` before the edit, no story-server call), SOT12(c), SOT21 |
| 6.4 pins | Task 1 Steps 13-14; Task 2 Steps 9-10; Task 3; Task 4 Steps 6, 9 (R3, R5); Task 5 |
| K1 flag off unchanged | SOT19, SOT23 golden argv, SOT25 last case, the unedited suites (Task 2 Step 11, Task 4 Step 11) |
| K2 every aspect at 1024x576 | SOT16, SOT17 |
| K3 no bars | SOT3, SOT4 |
| K4 failure stops | SOT10, SOT18 |
| K5 the cache | SOT9, Review Focus 2 |
| K6 the critic | SOT12 |
| K7, SO-AC6 | Task 3 Step 6, Task 5 Step 7.1; the 3.9 compile in Tasks 1, 2, 3 and 4 |
| K8, SO-AC7, Section 7 | SOL1-SOL8: the user (Task 5 Step 7.3) |
| 8 Review Focus (spec) | items 1-2: SOT5, SOT11 and the live checks; 3: SOT21; 4: SOT9; 5: SOT12(c); 6: SOT19 and the unedited suites; 7: SOT25; 8: SOT5's inset comparison |
| Plan: commit order, BASELINE and batch-pin rules, merge commit | Global Constraints; Tasks 2-5 |
| Q1-Q6 | Q1: SOT9 (`seed` is a key item); Q2: SOT16 (`[]` with `--seed-edit-lora`'s model); Q3: SOT6; Q4: no change to `_resolve_critic`; Q5: SOT8's call log; Q6: SOT24, SOT25 |

Non-goals (0.5) stay untouched: no masked inpainting, no other target size, no LoRAs on the outpaint, no batch-editor control, no server-side model check, no deploy-package change, no change to `bin/seed-edit`, `job_vlm` or the VLM preflights.

**2. Step scan.** No step says TBD, TODO, "similar to", "handle errors" or "add tests". Every Edit carries its exact old and new text, every new file its full content, every run its command and expected summary. Every code block was applied and run during the planning replay.

**3. Type and name consistency.**
- `conform_seed(src_path, files, plan, seed, qe=, model_id=, loras=, critic=, rounds=, say=)` is the same in Task 1's module, its tests, Task 2's `_phase0_seed_outpaint` and SOT22's recorder; `files` is `_seed_conform_paths(story_dir)`'s `{"conformed", "record", "work"}` everywhere.
- The plan dict keys (`action`, `scaled`, `crop`, `offset`, `bands`, `extension_share`) match between `conform_plan`, `build_canvas`, the metrics, `_seed_outpaint_plan_line` and the tests.
- `edit_with_critic`'s keywords in `conform_seed` (`rounds`, `total`, `on_verdict`, `noun`, `tag`, `say`, `judge`) are the ones SOT12(a) asserts and the real signature accepts (SOT12(d)).
- `seed_outpaint` is a bool in argparse (`args.seed_outpaint`), the compose field, V1 rule 12g, `build_argv` (`is True`), the batch merge and `composeFields`.
- `OUTPAINT_SIZE` (movie UI) equals `SEED_OUTPAINT_SIZE` (`bin/ltx-movie`) and `seed_conform.TARGET`.

**3b. Pins.** Every existing assertion the plan edits is named in a step: `NEW_PY` and QET11 (Tasks 1, 2, 4), `BASELINE` (Task 3), the Task 4 table pins, the help fixture and `FAKE_COMPOSE` (R3, R5), and `test_cl_t34` (Task 5). The verification pass ran the full suite at C3 and C5 against the base list.

**4. Review Focus.** Five uncovered inputs are pinned (the Review Focus section): one test each, in the owning task.

## Risks and failure modes (not changed by this plan; for the reviewer)

- **The OSError path of Phase 0** (`Error: cannot write the downscaled seed copy ...`, exit 2) runs after `args.seed_image` has been redirected (spec 2.5.8 order); the movie stops there, so nothing reads the changed namespace.
- **The thresholds are starting points** (Q3): `CENTRE_DIFF_MAX` and `BAND_CHANGE_MIN` only warn (or redo, with `--critic`); SOL1 calibrates them.
- **Disk reserve.** At about 11-15 GiB free, 26 batch-fork tests fail at base on the 20 GiB reserve; Step 0.2's list tells them apart from regressions.
