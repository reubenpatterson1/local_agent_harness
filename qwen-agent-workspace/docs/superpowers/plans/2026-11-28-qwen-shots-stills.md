# Qwen Stills for Non-Seed Shots Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An opt-in `bin/ltx-movie --qwen-stills-model ID [--qwen-stills-lora ID=SCALE ...]` that, in shots mode without a seed image, renders every panel's still with Qwen-Image-2.1 (qwen21-q4, qwen21-q8 or qwen21-bf16), text to image with no reference picture, in one Qwen child at twice the video size; screened, recorded in `qwen_stills.json`, reused on a rerun, judged by `--critic` when asked; a Z-Image run moves recorded Qwen stills aside first. Compose gains a second stills engine for the shots-without-seed cell, with its own picker and critic checkbox. Flag off is byte-identical.

**Architecture:**
- `bin/ltx-movie` gains two flags, `_resolve_qwen_stills` (between `_resolve_cast_refs` and `_resolve_seed_context` in `main`), the relaxed `_resolve_critic`, a Phase 2 branch `_phase2_qwen_stills` (dispatched in `phase2_stills` right after the seeded dispatch), the record helpers `_qwen_stills_paths` / `_qwen_stills_recorded` / `_qwen_stills_move_aside` / `_qwen_stills_plan`, the Z-Image guard in `_shots_missing_stills` and `_phase2_shots`, and the dry-run mirror `_print_qwen_stills_plan`. Every job is `{"source": None, "sources": []}` through the unchanged `qwen_edit.run_jobs` (or `image_critic.edit_with_critic`).
- The movie UI adds two fields (`qwen_stills_model`, `qwen_stills_loras`), one `FIELD_FLAGS` entry (`qwen_stills`), the argv, V1 rule 8's Qwen stills branch, a relaxed rule 12f and a new rule 12h; the server's 400 shape check and 409 availability probe (subprocess only); two batch levels, the group, a post-loop merge rule and `qwen_stills.json` in the render copy list; and a Compose box `c-st-qwen-box` driven by a sixth picker, `STILLS_PICKER = qwenPicker("c-st", false)` with `family = "qwen21"`.
- Untouched: `bin/ltx-story-images`, `qwen_edit.py`, `seed_edit_mflux_child.py`, `image_critic.py`, `movie_ui_seedgen.py`, `movie_ui_seedfolder.py`, `story_engine.py`, `content_safety.py`, `static/movie-ui/app.css`, `scripts/deploy/*`, every other `PIPELINE_FILES` member.

**Tech Stack:**
- `python3` = `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` (3.13.0, pytest 8.3.4, PIL 12.3.0), run as `python3 -m pytest -q -p no:cacheprovider <files>` from `WS`.
- `/usr/bin/python3` (3.9.6) for the 3.9 compile checks.
- `node` at `/opt/homebrew/bin/node` (v26) for `node --check` and the page tests that evaluate `app.js` code.
- Stdlib and PIL. No new dependency.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md`, commit `31c222d` on branch `qwen-stills-impl`. The user approved it as written, with the open-question defaults: Q1 every panel uses `--image-seed`; Q2 no prompt prefix (the bare `Image:` + `Style:` text); Q3 the Compose option appears only when `supported.qwen_stills === true`; Q4 render forks copy `qwen_stills.json`, "New stills" forks do not. The spec was written against `7ecfef9` (`qwen-agent-redteam` with PRs #35 and #36). The plan was first written on the seed-outpaint tip `8dfe157` (base `564fe10`, neither PR) and is now re-based onto `a133226`: the plan commit `853b417` plus the controller's merge `7fd2828` of `7ecfef9` into seed-outpaint (R16). Every base-dependent fact is reconciled against the current tree in the rulings below (R1-R20; R16-R20 record the re-base and supersede the parts of R1 and R5 they name); where the spec and the tree disagree, the ruling is binding and names the spec text it replaces.

Every Edit below is located by its old text, never by a line number. The line numbers given with each Edit are those of the file just before that edit (at `a133226`, or after the earlier Edits of this plan), for orientation only.

**Planning replay (done while writing this plan, then repeated on the merged tree `a133226`, R16).** The Creates and Edits below were first developed by script on a scratch clone of `31c222d` outside the worktree (`$S/qs2-replay`), through simulated commits C1-C4 with the two re-pin scripts run at their steps. This rendered plan was then parsed by a script (`$S/qs2-plan-src/replay_plan.py`, which takes every `Create` and `Edit` block of one task section, in document order, and requires each old text to occur exactly once) and applied, task by task, to a fresh clone, `$S/qs2-replay-v`, with the red and green runs, the pin sets and the re-pin scripts executed there as the steps say; every Edit matched exactly once. After the re-base the same driver applied this text to a fresh clone of `a133226`, `$S/qs2-replay-m`, with every red, green, pin-set and re-pin step; every Edit again matched exactly once. The results are in the table (the merged-tree rows are the current expectations); each step's Expected line repeats its own.

| Stage | Result |
|---|---|
| **Merged tree `a133226` (current; R16-R19)** | |
| Pins at `a133226` | last commit touching `bin/ltx-movie` `c5c48ae...`, `movie_ui_batch.py` unchanged since `dd69f8d...`; `test_mut26` and the whole `tests/test_movie_ui_seed_loras.py` pass (`26 passed` with the builder file) |
| Task 1 red / Step 5 / green | `16 failed, 1 passed` / `4 passed, 13 deselected` / `17 passed`; the Task 1 set at C1 `1 failed, 368 passed, 1 skipped` (`test_mut26`, by design); `OK 347/347`; C1 holds 3 files |
| Task 2 | `test_mut26` `1 failed, 11 deselected` before, `12 passed` after; C2 holds 1 file |
| Task 3 red / green / pin set | `12 failed, 1 passed` / `13 passed`; `13 failed, 156 passed` before the pins, `1 failed, 168 passed` after (`test_cl_t34`, by design); C3 holds 16 files |
| Task 3 Step 12 movie-UI set | run at C4: `26 failed, 556 passed`, none outside the base list |
| Task 4 | `test_cl_t34` `1 failed` before, `14 passed` after; C4 holds 1 file |
| Full suites at C2, C4 | not run on the merged tree (the controller's merged-tree baseline `$S/so-baseline/full-m.log` was running; R19 gives the expected counts as base + 17 and base + 30) |
| **First pass on `8dfe157` (historical)** | |
| Base `8dfe157`, full suite | `28 failed, 3029 passed, 2 skipped`: the caller's run (`$S/so-baseline/full-base-failures.txt`, the same 28 lines as `$S/ic-baseline/full-base-failures.txt`); not re-run for this plan, since `31c222d` adds only the spec |
| Task 1 red / Step 5 / green | `15 failed, 1 passed, 1 skipped` / `4 passed, 13 deselected` / `16 passed, 1 skipped`; the Task 1 set at C1 `1 failed, 351 passed, 2 skipped` (`test_mut26`, by design); `OK 347/347`; C1 holds 3 files |
| Task 2 | `test_mut26` `1 failed, 11 deselected` before, `12 passed` after; C2 holds 1 file |
| Full suite at C2 | not run (C2 differs from C4 only by Tasks 3-4; the C4 run below covers it) |
| Task 3 red / green | `12 failed, 1 passed` / `13 passed`; the pin set `13 failed, 156 passed` before the pins (12 pins and `test_cl_t34`), `1 failed, 168 passed` after (`test_cl_t34`, by design); C3 holds 16 files |
| Task 3 Step 12 movie-UI set | `27 failed, 527 passed`, of which only `test_cl_t34` is outside the base list: run on the development clone (`$S/qs2-replay`, the same tree); on the rendered-text clone its `comm` had no `$S/qs2-baseline` to read (Step 0.2 was not run there) |
| Task 4 | `test_cl_t34` `1 failed` before, `14 passed` (the whole file) after; C4 holds 1 file |
| Full suite at C4 | `28 failed, 3058 passed, 3 skipped` in 20 min 29 s at 11 GiB free, on the rendered-text clone: exactly the 28 base lines (`comm` empty both ways) |
| PR #36 scratch merge (R5) | `git merge 7ecfef9` into the C4 clone (`$S/qs2-merge36`): one conflict, `image_critic.py` (seed-outpaint against PR #36, R5), resolved there by taking PR #36's side; both new test files `30 passed`, the critic-log test included; nothing else was run on that merge |
| Not run | Step 0 (the snapshot and the worktree baseline are the executor's first steps); every live check QSL1-QSL7 (macstudio, the user's) |

The base failures on `8dfe157` were 28, all environmental: 25 `tests/test_movie_ui_http.py` batch-fork tests and `tests/test_vlm_lifecycle.py::test_bt30_fork_jobs_record_their_vlm_policy` (the 20 GiB batch-fork disk reserve; about 11 GiB were free during planning), `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and `tests/test_story_engine.py::test_rst62_import_sets`. On the merged tree the base is the controller's run, `$S/so-baseline/full-m.log` (R19); its failure list, not these 28, is the allowed list.

## Global Constraints

Exact values from the spec (section in brackets), as amended by the rulings. Every task's requirements include this section.

**The CLI** [2.1-2.4]
- Flags: `--qwen-stills-model ID` (dest `qwen_stills_model`, default None) and `--qwen-stills-lora ID=SCALE` (dest `qwen_stills_loras`, `action="append"`, default None), right after `--cast-refs-lora`. Valid only with `--shots` and without `--seed-image`.
- `QWEN_STILLS_MODELS = ("qwen21-q4", "qwen21-q8", "qwen21-bf16")`; `qwen2511-q4` and `qwen2511-bf16` are refused (the diffusers branch of `run_jobs` is never reached). `QWEN_STILLS_SKILL = "ltx_movie_qwen_stills"`, `QWEN_STILLS_SCHEMA = "ltx-movie.qwen-stills.v1"`, `QWEN_STILLS_LORA_NOTE`, `QWEN_STILLS_MOVE_WHY` (Task 1 Step 3b carries the texts).
- `args.qwen_stills` is None or `{"qwen_model": ID, "loras": [{"id", "scale"}]}`; `--critic` is valid with `--shots` and `args.qwen_stills`. `--extra-ref` stays refused on this path (the unchanged `EXTRA_REFS_NO_EDIT_ERROR`), `--cast-refs-model`, `--stills-lora` and `--seed-image` are refused with the Section 3 texts.

**Phase 2** [2.5, 2.6]
- One `run_jobs` (or `edit_with_critic`) batch per movie, jobs in todo order: `{"n", "seed": --image-seed, "prompt": _compose_prompt(Image:, Style:), "source": None, "sources": [], "stage_path": <story>/qwen_stills/panel_NN.pending.png, "output_path": <story>/qwen_stills/panel_NN.png}`; size `_still_size(args)` = `(2W, 2H)`; `qe.wait_for_memory(qe.memory_floor(model_id, 0), label, tag="ltx-movie")` first. `sources: []` is never "fixed" to `[None]`.
- Each ok output is fitted (`fit_letterbox`, a no-op at equal size) to `images/panel_NN.png`, an RGB PNG of exactly `2W x 2H`.
- `<story>/qwen_stills.json`: `{"schema": "ltx-movie.qwen-stills.v1", "updated", "panels"}`; entry keys in this order: `n, status, created, label, prompt, seed, width, height, qwen_model, loras, steps, scheduler, output, still, still_sha256, seconds, error` (plus `critic` when the critic ran). The reuse key is `qe.settings(model_id, loras)` (`qwen_model`, `loras`, `steps`, `scheduler`) plus `prompt`, `seed`, `width`, `height`; a panel is reused iff it is not a `--redo` panel, its entry is ok with every key item equal and `images/panel_NN.png` has the entry's `still_sha256`.
- Never across engines: the Qwen path moves every non-reused panel's existing still into `<story>/redo/<stamp>-<pid>/images/` first; the Z-Image shots path (`_phase2_shots`, so also the cast-reference and the shots Z-Image seed paths) moves every recorded Qwen still there first. Nothing is deleted. Without `qwen_stills.json` neither guard prints or moves anything.

**Messages** [3] (byte-exact; the code blocks carry them)
- `_resolve_qwen_stills`: the ten `Error:` texts of spec Section 3 (QST1 pins nine of them; the `selection_problem` one is `Error: --qwen-stills-model <id>: <problem>`).
- `_resolve_critic`: `Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with --qwen-stills-model ID: the image critic judges Qwen stills only`.
- Phase 2, the guard and the dry run: spec Section 3's stdout and stderr rows, unchanged.
- V1: rule 8 `stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 picture made from its Image: text`; 12f `the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode with a Qwen stills model`; 12h's six texts (Task 3 Step 3d). Server: 400 from `seedgen.qwen_selection` with the keys `qwen_stills_model` / `qwen_stills_loras`; 409 the `edit_availability` text.

**The movie UI** [2.7-2.10]
- `DEFAULT_FIELDS` gains `"qwen_stills_model": None, "qwen_stills_loras": None` right after `stills_loras`; `FIELD_FLAGS` gains `("qwen_stills", ("--qwen-stills-model", "--qwen-stills-lora"))` right after `stills_loras`; `lib.QWEN_STILLS_MODELS` mirrors the CLI tuple.
- `build_argv`: inside the `--shots` branch, the Qwen stills flags (and `--critic` when `critic is True`) only when `qwen_stills_model` is not None and `seed_upload` is falsy.
- V1 rule 12h is called right after rule 12g; rules 12d and 12e are byte-identical.
- Batch: both fields at level `"stills"`; both appended to `GROUPS[1]`; `"qwen_stills.json"` right after `"seed_edits.json"` in `COPY_FILES["render"]`; `"stills"` and `"replan"` unchanged.
- Page ids: `c-st-qwen-box` (hidden, no `data-field`), `c-st-qwen-model`, `c-st-steps`, `c-st-loras`, `c-st-qwen-note`, `c-st-note`, `c-st-critic-box`, `c-st-critic`, `c-st-reason`. State `S.composeStillsEngine` (`"zimage"` default); `S.composeEngine` and `S.composeStillsEngine` never write each other.

**Licence** [0.8] All three qwen21 models are under the non-commercial Qwen Research License; the `--qwen-stills-model` help, the Compose note `c-st-note` and the docstring paragraph say so.

**Commit order** [Plan; binding; R8]
- C1 (Task 1): `bin/ltx-movie`, `tests/test_ltx_movie_qwen_stills.py`, `tests/test_ltx_movie_shots_seed.py` (`CRITIC_NEEDS`). `bin/ltx-movie` is a `PIPELINE_FILES` member, so at C1 `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fails by design.
- C2 (Task 2): test-only; `test_mut26`'s `BASELINE` becomes the full sha of the last commit touching `bin/ltx-movie` (C1), computed by a script at run time. Message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the qwen-stills hooks commit`.
- C3 (Task 3): `movie_ui_lib.py`, `movie_ui_server.py`, `movie_ui_batch.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, the help fixture, `tests/test_movie_ui_qwen_stills.py` and the 17 table pins of R3. `movie_ui_batch.py` is pinned by `tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged`, so at C3 `test_cl_t34` fails by design.
- C4 (Task 4): test-only; `test_cl_t34`'s two literals gain the new entries and its three sha strings become the full sha of the last commit touching `movie_ui_batch.py` (C3), computed by a script at run time. Message: `tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the qwen-stills movie UI commit`.
- **The allowed failures at every step** are the lines of `$S/qs2-baseline/full-base-failures.txt` (Step 0.2; expected to equal the `FAILED` lines of the controller's merged-tree run `$S/so-baseline/full-m.log`, R19), plus `test_mut26` at C1 only (and at any later commit that changes a `PIPELINE_FILES` member, until its re-pin commit) and `test_cl_t34` at C3 only (and at any later commit that changes `movie_ui_batch.py`, until its re-pin commit). Anything else is a stop-and-report.
- **The BASELINE rule.** Never amend, rebase or squash C1 once C2 exists. Any later commit that changes `bin/ltx-movie` (or any `PIPELINE_FILES` member), review fixes included, is followed at once by its own test-only `BASELINE` commit (message `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the qwen-stills <what> commit`), made with Task 2 Step 3's script with `c5c48aee89d2752098a81aa0b28a2d183765f08e` replaced by the current `BASELINE` sha, `(seed outpaint hooks)` by the current last label of the comment chain and `(qwen stills hooks)` by the new label. The pin always names the last commit touching the pinned file.
- **The batch-pin rule.** Never amend, rebase or squash C3 once C4 exists. Any later commit that changes `movie_ui_batch.py` is followed at once by its own test-only `test_cl_t34` re-pin commit (Task 4 Step 4's script with the current pinned sha in place of `dd69f8dcc54b7989dab3c11d27a20136a96b122d`; the literals of Step 3 only when the tables changed again).
- The PR merges with a merge commit (as PRs #32-#36 did), never squash or rebase, so the C1 and C3 shas survive.

**Safety and scope**
- Flag off is byte-identical (QSK1): without `--qwen-stills-model` and with no `qwen_stills.json`, `bin/ltx-movie` prints, writes and runs exactly what it did at `a133226` and never loads `qwen_edit.py` on a no-seed shots run; the movie-ui argv, V1 messages and batch merges are unchanged for fields whose `qwen_stills_model` is None. The intended differences are exactly those of spec QSK1 (the help, the two critic refusal texts, two fields, one flag entry, two levels and their group, one copy-list name).
- `movie_ui_server.py`, `movie_ui_lib.py`, `movie_ui_batch.py`, `movie_ui_seedgen.py` and `movie_ui_seedfolder.py` never import `qwen_edit` or `image_critic`, never contain the text `image_critic`, `SourceFileLoader`, `load_module(` or `ltx-story-images` (QST22; SOT27 and ICT24 keep passing).
- No route is added: every `len(srv.ROUTES) == 68` pin stays (R17).
- `index.html` and `app.js` gain no `https?://`, `\son[a-z]+=`, `style=`, `\bconfirm\(`, `innerHTML`, `\balert\(`, `\bprompt\(`, `\beval\(`, `new Function`. `app.css` is unchanged.
- Python 3.9: every added line compiles on `/usr/bin/python3` 3.9.6 (no `match`, no `X | Y`, `%` formatting). The two new test files are not added to `NEW_PY` (spec F12, R13); they are compiled on 3.9 explicitly in Tasks 1 and 3.
- Nobody accesses macstudio. Live checks QSL1-QSL7 are the user's to run.

**House rules**
- **Checkout.** `S` = `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`, git root = `$S/qs2-wt`, `WS` = `$S/qs2-wt/qwen-agent-workspace`, branch `qwen-stills-impl`. Never touch `/Users/reubenpatterson/local_agent_harness` (the worktree's git directory lives there; only `git` commands run from `$S/qs2-wt` reach it). Shell variables do not persist between commands and the shell is zsh, which does not word-split an unquoted `$VAR`, so every command block below starts with its own `cd` and spells every path out.
- **Git.** Never `git stash`, `reset`, `checkout`, `switch`, `amend`, `rebase` or `push`. Stage only the paths a task names and check `git diff --cached --name-only` (paths carry the `qwen-agent-workspace/` prefix) before committing. Each paragraph of a commit message is its own `-m`; the last `-m` is `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. macOS `wc -l` pads its count with spaces (`       3` reads as `3`). The full suite leaves an untracked `agent/__pycache__/` outside `WS`; never stage it (every status check below is scoped to `WS` with `-- .`).
- **Editing.** Change tracked files only with the Edit tool, or the Write tool for a new file. The two exceptions are Task 2 Step 3 and Task 4 Step 4, whose shas are known only at run time: they run the scripts given there. An Edit's old text is whole lines and occurs exactly once; if it does not match, stop and report. Code blocks are copied byte for byte (four-backtick fences; the closing fence is not part of the text). `bin/ltx-movie` keeps mode 100755.
- **Existing assertions.** No existing assertion is edited except in the pin steps of Tasks 1, 2, 3 and 4, which name every one. If any other existing test newly fails, stop and report.

## Plan rulings (where the spec's base differs from this tree, or the spec was ambiguous or wrong)

- **R1 (the base; (c) and (d) superseded by R16-R18).** The spec's grounding (Section 0.3), every `:NNN` reference and its "Sequencing with seed-outpaint" section assume `7ecfef9`. This branch is `564fe10` + seed-outpaint (`470b80f`..`8dfe157`) + the spec commit `31c222d`; `git merge-base --is-ancestor 7ecfef9 HEAD` is false, so PRs #35 (action register, one more route) and #36 (the critic log) are absent. Consequences: (a) every Edit is located by text in the current tree (for example `bin/ltx-movie` is 4822 lines, `_resolve_critic`'s path rule is at :1396-1399, `JUDGE_WITH_SEED` is `image_critic.py:28`); (b) the spec's merge-commit procedure (its Sequencing rules 1-2, commit Cm) does not apply: this feature is built on top of seed-outpaint, and its literals are written as the union the spec's conflict table gives (R3); (c) the critic log is handled by R5; (d) no route is added and every `len(srv.ROUTES) == 67` pin stays (PR #35's 68 arrives with the merge into `qwen-agent-redteam`; a scratch merge of `7ecfef9` into the replayed C4 tree merged every file this plan touches without a conflict).
- **R2 (the pins).** `tests/test_movie_ui_builder.py::test_mut26` pins `BASELINE = "c5c48aee89d2752098a81aa0b28a2d183765f08e"` (the last commit touching `bin/ltx-movie`; its comment chain ends `c5c48aee89d2752098a81aa0b28a2d183765f08e (seed outpaint hooks).`), not the spec's `ef99fac`. `tests/test_movie_ui_seed_loras.py::test_cl_t34` pins `dd69f8dcc54b7989dab3c11d27a20136a96b122d` (three occurrences), not the spec's `acf6be3`. The re-pin scripts (Task 2 Step 3, Task 4 Step 4) read the sha at run time as `git log -1 --format=%H -- <the pinned file>`, so the pin always names the last commit touching the file, including any later fix commit (Global Constraints).
- **R3 (counts and literals; spec 6.3 and its "any other" clause).** At `31c222d`: `len(lib.FIELD_FLAGS) == 34`, `len(supported) == 34`, `len(lib.DEFAULT_FIELDS) == 35`, `(len(FIELD_LEVELS), len(FIXED_KEYS), len(DEFAULT_FIELDS)) == (30, 5, 35)`. After Task 3: 35, 35, 37 and `(32, 5, 37)`. The 17 pin Edits of Task 3 Step 10 are: `FIELD_FLAGS` 34 -> 35 at `tests/test_location_ui.py` (LU10), `tests/test_movie_ui_extra_refs.py` (XRT19), `tests/test_movie_ui_qwen_edit.py` (QET33) and `tests/test_movie_ui_shots_seed.py` (SET21); `DEFAULT_FIELDS` 35 -> 37 (XRT19); `(30, 5, 35)` -> `(32, 5, 37)` (QET37, BT1); `batch.GROUPS` (XRT22, QET37; the spec's list omitted both); `FLAGS` and `COPY_FILES["render"]` (`tests/test_movie_ui_shots_seed.py`; the render tuple becomes `(..., "seed_edits.json", "qwen_stills.json", "seed-conformed.png", "seed_conform.json")`, the order the spec's conflict table gives); `EXPECTED_LEVELS` (`tests/test_movie_ui_batch.py`); MUT3's `current - old` set and `len(supported) == 35` (`tests/test_movie_ui_builder.py`); MU14's `len(payload["supported"]) == 35` (`tests/test_movie_ui_http.py`; the spec's list omitted it); `RULE_12F` (`tests/test_movie_ui_critic.py`); `LISTEN_LINE` (`tests/test_movie_ui_shots_zimage.py`). C4's `test_cl_t34` literals: the render tuple as above, `"stills"` unchanged, `FIELD_LEVELS` with the two new keys. The help fixture's two entries go right before `  --extra-ref PATH[:CAPTION]` as spec 6.3 gives them; its abridged `--critic` entry is not reworded (`parse_help_flags` reads option lines only). `SOT25`'s `COPY_FILES["render"][-2:] == ("seed-conformed.png", "seed_conform.json")` holds because the new name goes after `seed_edits.json`, not at the end.
- **R4 (V1 rule letters and texts).** Rule 12g exists (the seed outpaint, `_rule_seed_outpaint`), so the new rule is 12h, called on the line right after `# 12g`. The current texts of rule 8's seeded-shots branch and of `_rule_critic` equal the spec's "before" texts (checked in the tree), so spec 2.7.5's amendments apply verbatim; rules 12d and 12e are byte-identical.
- **R5 (the critic log; spec QST9, QSK5, 2.6, QSL4; superseded by R18 on the merged tree).** `image_critic.py` on this base has no critic log (`CRITIC_LOG`, `CriticLog` and `critic-log.jsonl` arrive with PR #36). QST9 is therefore split: `test_qst9_the_critic_on_qwen_stills` pins everything else and runs now; `test_qst9_the_critic_log_once_pr36_is_merged` skips while `image_critic` has no `CRITIC_LOG` and, after the merge with `qwen-agent-redteam`, asserts the log's `run_start` line (`judge_with_seed is False`, every job's `source is None`), written against `7ecfef9`'s `CriticLog` format. It can only skip on this base, so it was checked on a scratch merge of `7ecfef9` into the replayed C4 tree (`$S/qs2-merge36`): the only conflict was `image_critic.py` (seed-outpaint's `prompt`/`judge` parameters against PR #36's `trace` and log), resolved there by taking PR #36's side for that file alone, and both new test files then gave `30 passed` with the log test running. The full suite's skipped count on this branch rises from 2 to 3. QSK5's log clause and QSL4's log check hold only once PR #36 is merged; the Qwen stills code needs no change for it (`by_n[n].get("source")` reads None).
- **R6 (the docstring paragraph; spec 2.3.3).** The spec inserts it after the Cast references paragraph, at the very end, but `tests/test_ltx_movie_cast_refs.py::test_crt17` and `tests/test_ltx_movie_extra_refs.py::test_xrt17` pin that the docstring ends with the Cast references paragraph (and QST14 requires both files to pass unedited). The paragraph goes right after the Seed outpaint paragraph instead (before Extra references, whose adjacency to Seed context XRT17 also pins). Its text is the spec's.
- **R7 (`--seed-outpaint` and the seed modes).** No new rule is needed; the refusals are pinned. CLI: `_resolve_qwen_stills` runs before `_resolve_seed_outpaint`, so without a seed the outpaint's own `Error: --seed-outpaint needs --seed-image` ends the run, and with a seed (and `--seed-edit-model ID`, which `_resolve_shots` requires first) step 4's `--seed-image` text does. V1: without a seed rule 12g gives `the seed outpaint needs a seed image` and rule 12h nothing; with a seed rule 12h gives its seed text. Merge: a `{"seed_outpaint": true}` variant of a seedless Qwen stills original keeps the Qwen stills and clears the outpaint (the existing post-loop rule). Page: `composeOutpaintActive()` needs a seed and the Qwen stills need none, so `composeFields` never sends both. The seed folder: every row has a seed, so V1 rule 12h refuses every row of a folder request naming a Qwen stills model (QST17).
- **R8 (commit order).** The request to put unpinned work first cannot be met by any split that carries its own test cycle: the CLI lives entirely in `bin/ltx-movie` (pinned by `test_mut26`), and the movie-ui fields cannot land without their `FIELD_LEVELS` in `movie_ui_batch.py` (pinned by `test_cl_t34`), because BT1 requires `set(FIELD_LEVELS) | set(FIXED_KEYS) == set(DEFAULT_FIELDS)` at every commit. The spec's binding order is kept: C1 (pinned) then its re-pin C2, C3 (pinned) then its re-pin C4. Between C2 and C3 the workspace's `bin/ltx-movie` has the flags and the page does not offer them yet (a safe state: `supported.qwen_stills` is not consulted before C3).
- **R9 (the merge rule; spec 2.10.3).** The spec's block restores the original's critic only when `"critic" not in variant["settings"]`, so a variant `{"width": 768, "height": 512, "critic": true}` gives `critic` True in one key order and False in the other (the loop's width/height rule clears the critic after an earlier `critic` key). The post-loop block instead sets `fork["critic"]` to the variant's `critic` when it has one, else the original's, for every fork that keeps a Qwen stills model and whose original had no seed. Every case the spec lists for QST18 gives the same fork as the spec's block; QST18 also pins both key orders of that variant.
- **R10 (the page state; spec 2.8.2 step 1).** The spec puts `composeStillsEngine: "zimage", ` right after `composeEngine: "qwen", `, but `tests/test_movie_ui_extra_refs.py::test_xrt23` pins the substring `composeEngine: "qwen", extraRefs: [], extraKey: "", extrasOn: false, `. It goes right after `extrasOn: false, ` instead; SZ14's `seedOrigin: null, composeEngine: "qwen", ` and the outpaint tests' fake state are unaffected.
- **R11 (test details the spec left open or got wrong for this base).** (a) QST1 runs step 7 (`WS` patched to an empty directory) last, after the success cases. (b) QST11's reuse case records the stills with the dry run's own settings (seed 0, `--qwen-stills-model qwen21-q4` without LoRAs, so `loras == []`); QST3's record (seed 3, uncensored) would not be reused by that dry run. (c) `FAKE_COMPOSE` (`tests/test_movie_ui_shots_zimage.py`) defines `composeSeedEditActive()` as always true, which would make the seeded critic line read `#c-critic` on a seedless run; QST21 and Review Focus 2 redefine it in their own script (a later function declaration wins in a sloppy script) to the real seed condition. `FAKE_COMPOSE` itself is not edited: SZ17, SZ18, ICT23, XRT23 and the seed outpaint's Review Focus 5 (its own `FAKE_PAGE`) never reach `STILLS_PICKER`, because their seed or folder radio is checked, their mode is not shots, or (`fillCompose`) their fields name no Qwen stills model. (d) QST24 is folded into QST17 (the stored fields and their `compose_fields` round trip), which also pins the probe count and that a 409 queues no job. (e) The test files import only what they use (the spec's lists name `hashlib`, `types` and `srv` for files that do not need them).
- **R12 (`_shots_seed_prompts`, the guard and the dry run).** Spec 2.5.1, 2.5.6 and 2.5.7 apply verbatim at the current text: `_shots_seed_prompts(story_md, prefix=SHOTS_SEED_EDIT_PREFIX)`; the guard line goes right after `_phase2_shots`' ZE6 call, at function level; `_print_shots_stills_plan(args, cmd, exclude=())`'s first body line is the dry-run guard; the dry run's new `elif` sits between the seeded Phase 2 block and `elif args.no_stills:`, so neither the outpaint's Phase 0 dry run (which needs a seed) nor the chained dry run changes.
- **R13 (`NEW_PY`).** Kept as the spec says (F12): the two new test files are not appended to `NEW_PY` or QET11's list. They avoid `urllib` and `load_module(` anyway, and Tasks 1 and 3 compile them with `/usr/bin/python3`.
- **R14 (task numbers).** The spec's Task 1 (C1, C2) is this plan's Tasks 1 and 2; the spec's Task 2 (C3, C4) is Tasks 3 and 4.
- **R15 (mflux 0.24.0 with zero reference images; spec F4).** Unverified from source here: the child venv (`~/mflux-edit`, mflux 0.24.0) is not on this host and the zero-image path was read only in mflux 0.21.0. Nothing in this plan guesses at it: the jobs are the spec's, and a 0.24.0 that rejects `image_paths=[]` surfaces through the existing failure path as `Error: the Qwen stills failed: Qwen-Image-2.1 q4 child exited <code>: <the child's last line> (kept: none; rendered on the next run: 1,...,N)` with exit 1 and no Z-Image fallback (the child's lines are echoed to the job log first). QSL1 is the check; Task 4 Step 7 hands the user that exact text to look for.
- **R16 (the re-base onto the merged tree).** The worktree is now `a133226`: the plan commit `853b417` plus the controller's merge `7fd2828` of `qwen-agent-redteam` (`7ecfef9`, PRs #35 and #36) into seed-outpaint, whose `image_critic.py` conflicts were resolved keeping both parameter sets (`judge_image(path, seed_path=None, trace=None, prompt=None)`, `edit_with_critic(..., judge=None)` plus the critic log). The merge touched no `PIPELINE_FILES` member and not `movie_ui_batch.py`: `git log -1 --format=%H -- bin/ltx-movie` is still `c5c48aee89d2752098a81aa0b28a2d183765f08e`, `git diff --quiet dd69f8dcc54b7989dab3c11d27a20136a96b122d HEAD -- movie_ui_batch.py` holds, and `test_mut26` and `test_cl_t34` pass at `a133226`, so R2's pins, scripts and literals stand unchanged. Every Create and Edit of this plan was re-applied from the rendered text to a fresh clone of `a133226` and every old text still occurs exactly once; the Edits' orientation line numbers are regenerated against `a133226`. One code text changed in the re-base, the critic-log test's docstring in Task 1 Step 1 (R18); everything else is expectations and prose.
- **R17 (route count).** PR #35 added a route, so the movie-UI pins read `len(srv.ROUTES) == 68` on this tree. This feature adds no route; none of those pins is edited.
- **R18 (the critic log now exists).** `image_critic.CRITIC_LOG` is present, so `test_qst9_the_critic_log_once_pr36_is_merged` runs and passes at every commit from C1 on (its skip guard is now inert; it is kept, unchanged, so the file still reads correctly on a tree without PR #36). Task 1's red run is `16 failed, 1 passed`, its green run `17 passed`; the full suite's skipped count does not grow (R5's "2 to 3" no longer applies). QSK5's log clause and QSL4's log check apply as written.
- **R19 (full-suite expectations).** The base is no longer `28 failed, 3029 passed, 2 skipped`: PR #35/#36 brought tests (for example `tests/test_movie_ui_actions.py`), and the controller is recording the merged-tree run at `$S/so-baseline/full-m.log`. Step 0.2 records the worktree's own list and compares it with that log's `FAILED` lines; the expected C2 and C4 summaries are written as `F failed, P+17 passed, K skipped` and `F failed, P+30 passed, K skipped` (Task 1 adds 17 passing tests, Task 3 adds 13), with F, P, K from Step 0.2. The controller replaces these with the measured lines. Task 1 Step 10's focused set is now `1 failed, 368 passed, 1 skipped` (PR #36 grew `tests/test_image_critic.py`). Task 3's red, green and pin-set counts are unchanged.
- **R20 (risks).** The `image_critic.py` conflict this plan reported (Risks) is resolved by `7fd2828`; the Qwen stills path calls neither `judge` nor `prompt`, so it does not depend on that resolution. PR #35's Register-button code in `app.js`, `index.html` and `movie_ui_server.py` shares no line with this plan's Edits (they all matched once).

## Review Focus

Five inputs the spec implies but its QST list does not exercise, most likely to bite first. Each is pinned by a test in the task that owns the code (the test names start `test_qs_review_focus_`).

1. **Ctrl-C, or a movie-ui Cancel, during the Qwen child.** The interrupt propagates; the panels finished before it are recorded ok with their stills, the rest have no entry and no still, and the rerun renders only the rest. Test: `test_qs_review_focus_1_an_interrupted_batch_records_only_finished_stills` (Task 1).
2. **A Qwen stills job restored in Compose on a workspace whose `bin/ltx-movie` lacks the flag** (another workspace selected, or an older checkout). `fillCompose` restores the engine choice, but `composeFields` must send `qwen_stills_model: null`, `qwen_stills_loras: null` and no critic, so V1 rule 18 never sees an unknown flag; with the flag but `supported.critic === false`, no critic. Test: `test_qs_review_focus_2_a_restored_job_without_the_flag_sends_nothing` (Task 3, in node).
3. **Switching between the seeded and the unseeded shots cell.** Choosing Qwen-Image-2.1 for the unseeded cell, uploading a seed (the seeded cell keeps its own Qwen edit / Z-Image choice) and removing it again must show each cell's own remembered choice; the listener writes only the active cell's state. Test: `test_qs_review_focus_3_the_engine_choice_survives_cell_switches` (Task 3, in node).
4. **`--seed-outpaint` together with the Qwen stills.** Without a seed the outpaint flag is refused with its own text; with a seed the Qwen stills flag is refused; V1 gives rule 12g's or rule 12h's text; a batch variant cannot turn the outpaint on for a seedless Qwen stills fork (R7). Tests: `test_qs_review_focus_4a_seed_outpaint_on_the_cli` (Task 1) and `test_qs_review_focus_4b_seed_outpaint_in_v1` (Task 3).
5. **Batch forks of a Qwen stills story.** A "Render" fork copies `qwen_stills.json` and the stills and its Phase 2 renders nothing; a "New stills" fork copies neither and renders every panel. Test: `test_qs_review_focus_5_batch_forks_of_a_qwen_stills_story` (Task 3; QSL7's offline twin).

---

## Step 0: snapshot and baseline (controller; no code)

- [ ] **Step 0.1: Compressed snapshot (house rule) and disk.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad && tar -czf qs2-snapshot-pre-c1.tgz qs2-wt && ls -l qs2-snapshot-pre-c1.tgz && tar -tzf qs2-snapshot-pre-c1.tgz | grep -c 'qwen-agent-workspace/bin/ltx-movie$' && git -C qs2-wt log -1 --format=%s && git -C qs2-wt status --short | wc -l && df -h /System/Volumes/Data | tail -1
```

Expected: the archive exists (a few MB); `1`; `docs: Qwen stills plan: re-based onto the merged tree (PRs #35, #36 and seed outpaint)`; `0`; the free-space line (about 11 GiB were free during planning).

- [ ] **Step 0.2: Record the baseline failures of the full suite.** About 21 minutes. Let it finish before Task 1 Step 1 writes anything: several tests read other test files while they run.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && mkdir -p ../../qs2-baseline && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../qs2-baseline/full-base.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../qs2-baseline/full-base-failures.txt; tail -1 ../../qs2-baseline/full-base.log; diff ../../qs2-baseline/full-base-failures.txt <(grep -E '^(FAILED|ERROR) ' ../../so-baseline/full-m.log | sed 's/ - .*//' | sort) && echo SAME
```

Expected: the same summary line as the last line of `$S/so-baseline/full-m.log` (the controller's merged-tree run; call its counts F failed, P passed, K skipped), then `SAME`. On `8dfe157` it was `28 failed, 3029 passed, 2 skipped` at about 11 GiB free. If free disk differs from the controller's run the 26 disk-reserve failures can come or go and `diff` prints them; that is fine, the new file is the list. **This file is the allowed-failure list for every task.**

---

### Task 1: the `bin/ltx-movie` hooks (commit C1; spec 2.1-2.6, 6.1, 6.3 C1; QST1-QST14; Review Focus 1 and 4a; R5-R7, R11, R12, R15, R18)

**Files:**
- Create `qwen-agent-workspace/tests/test_ltx_movie_qwen_stills.py`.
- Modify `qwen-agent-workspace/bin/ltx-movie` (mode 100755, a `PIPELINE_FILES` member): the module docstring (after the Seed outpaint paragraph, R6), the constants (after `SHOTS_ZIMAGE_PLAN_WARNING`), the `--critic` help, the two flags (after `--cast-refs-lora`), `_resolve_qwen_stills` (after `_resolve_cast_refs`), `_resolve_critic`'s path rule, the dispatch in `phase2_stills`, `_shots_missing_stills`, `_phase2_shots`' guard line, `_shots_seed_prompts`, the new Phase 2 functions (after `_shots_seed_lora_note`), `_print_shots_stills_plan`'s first body line, `_print_qwen_stills_plan` (after `_print_shots_seed_plan`), the dry run's Phase 2 branch and `main`'s resolver chain.
- Modify `qwen-agent-workspace/tests/test_ltx_movie_shots_seed.py`: `CRITIC_NEEDS` only (spec 6.3 C1).
- Pinned file touched: `bin/ltx-movie` (`test_mut26` fails by design at C1; Task 2 re-pins it).

**Interfaces:**
- Consumes (existing, `bin/ltx-movie`): `_qwen_edit()`, `_image_critic()`, `_image_fit()` (`fit_letterbox(img, w, h)`, `load_oriented_rgb(path)`), `_story_paths(story_id)` (`story_dir`, `story_md`, `images_dir`), `_still_size(args) -> (2W, 2H)`, `_shots_seed_entries(record_path, schema)`, `_write_shots_seed_record(path, entries, total, schema)`, `_sha256_file(path)`, `_shots_seed_lora_note(args)`, `_panel_list(panels)`, `_load_story_panels`; `qwen_edit`'s `MODEL_IDS`, `SelectionError`, `Unavailable`, `cli_selection(model, loras, model_flag, lora_flag) -> (model_id, clean)`, `selection_problem(model_id, loras)`, `settings(model_id, loras)`, `label(model_id)`, `memory_floor(model_id, references)`, `generator_text(model_id, loras)`, `wait_for_memory(floor, label, tag)`, `run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job") -> (results, failure)`; `image_critic.DEFAULT_ROUNDS`, `edit_with_critic(qe, model_id, loras, jobs, width, height, skill, work_dir, rounds=, total=, on_result=, on_verdict=, on_best=, noun=, tag=)`; the tests' `test_ltx_movie_shots_seed` helpers (`movie`, `clean_env`, `_FakeShotsQwenEdit`, `_ColourQwenEdit`, `_critic_fakes`, `_write_story`, `_story_md`, `_parse`, `_dry`, `_names`, `_jobs`, `_sha`, `_still`, `_prompt`, `IMAGES`, `STYLE`, `UNC`) and `test_image_critic.verdict`.
- Produces:
  - Flags `--qwen-stills-model ID` and `--qwen-stills-lora ID=SCALE` in `bin/ltx-movie --help` (Task 3's argv, fixture and V1 rule 18 rely on them).
  - Constants `QWEN_STILLS_MODELS`, `QWEN_STILLS_SKILL`, `QWEN_STILLS_SCHEMA`, `QWEN_STILLS_LORA_NOTE`, `QWEN_STILLS_MOVE_WHY` (Task 3 mirrors `QWEN_STILLS_MODELS` as `lib.QWEN_STILLS_MODELS`).
  - `_resolve_qwen_stills(args) -> 0 | 2` (sets `args.qwen_stills`), `_qwen_stills_paths(story_dir) -> {"record", "work"}`, `_qwen_stills_recorded(args) -> {n: path}`, `_qwen_stills_move_aside(args, dry_run=False)`, `_qwen_stills_plan(args, qe) -> (error, plan)`, `_phase2_qwen_stills(args) -> 0 | 1`, `_print_qwen_stills_plan(args)`, `_shots_seed_prompts(story_md, prefix=SHOTS_SEED_EDIT_PREFIX)`.
  - For Task 3's tests: `test_ltx_movie_qwen_stills._qs_args(tmp, **overrides) -> argparse.Namespace` (Review Focus 5 runs Phase 2 on batch forks with it).

- [ ] **Step 1: Write the failing tests.**

Create `qwen-agent-workspace/tests/test_ltx_movie_qwen_stills.py` with exactly this content:

````python
"""Tests for the Qwen stills of shots mode without a seed image
(docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QST1-QST14): --qwen-stills-model renders every
panel's still with Qwen-Image-2.1, text to image.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py

No test loads a model, renders or contacts a server. Stdlib, PIL and pytest.
"""

import argparse
import glob
import json
import os
import types

import pytest
from PIL import Image

import image_critic
import qwen_edit
import movie_ui_seedgen as seedgen
import test_image_critic as ict
import test_ltx_movie_shots_seed as sse
from test_ltx_movie_shots_seed import clean_env  # noqa: F401

movie = sse.movie
UNC = sse.UNC
ENTRY_KEYS = ["n", "status", "created", "label", "prompt", "seed", "width", "height", "qwen_model", "loras", "steps",
              "scheduler", "output", "still", "still_sha256", "seconds", "error"]
LORA_NOTE = ("note: Z-Image stills LoRAs (character, location and catalog stills LoRAs) do not apply to Qwen stills; "
             "every panel's still is made from its Image: text without them")
MOVE_WHY = "(a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)"
LORA_NEEDS = "Error: --qwen-stills-lora needs --qwen-stills-model\n"
NEEDS_SHOTS = ("Error: --qwen-stills-model needs --shots: it renders the shots stills (chained mode keeps Z-Image for "
               "panel 1)\n")
NO_SEED = ("Error: --qwen-stills-model cannot be combined with --seed-image: with a seed image --seed-edit-model "
           "chooses the stills engine (a Qwen edit of the seed, or as-is for Z-Image)\n")
NO_CAST_REFS = ("Error: --qwen-stills-model cannot be combined with --cast-refs-model: both choose the Qwen picture "
                "of the same shots stills\n")
NO_STILLS_LORA = ("Error: --stills-lora cannot be combined with --qwen-stills-model: Z-Image stills LoRAs do not "
                  "apply to Qwen stills\n")
MUST_BE = "Error: --qwen-stills-model must be one of qwen21-q4, qwen21-q8, qwen21-bf16\n"
REFUSED = ("Error: --qwen-stills-model %s is refused: Qwen-Image-Edit-2511 only edits a picture it is given and cannot "
           "make a still from text alone; choose qwen21-q4, qwen21-q8 or qwen21-bf16\n")
CRITIC_NEEDS = ("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with "
                "--qwen-stills-model ID: the image critic judges Qwen stills only\n")
DRY = ("Would render every panel's still with %s at 1408x896, seed 0, in one Qwen child: text to image with no "
       "reference picture, each panel from its own Image: text (and the Style: text) in story.md, screened with "
       "content safety (skill ltx_movie_qwen_stills), written to %s and recorded in %s. Z-Image and its stills LoRAs "
       "are not used. A blocked or failed panel stops the run after the batch; a rerun reuses every recorded still.")
HELP = {
    "--qwen-stills-model": (
        "with --shots and without --seed-image: render every panel's still with this Qwen-Image-2.1 registry model "
        "(qwen21-q4, qwen21-q8, qwen21-bf16) instead of Z-Image, text to image with no reference picture, each from "
        "its own Image: text and the Style: text, in one Qwen child at twice the video size; screened with content "
        "safety and recorded in qwen_stills.json, and reused on a rerun when nothing changed. Z-Image stills LoRAs "
        "(characters, locations, the catalog) do not apply and --stills-lora is refused. Qwen-Image-2.1 is under the "
        "non-commercial Qwen Research License. See docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md."),
    "--qwen-stills-lora": ("with --qwen-stills-model ID: a registry LoRA of the Qwen-Image-2.1 family, 0 < SCALE <= 2 "
                           "(repeatable); none listed means no LoRA"),
    "--critic": ("with --shots and either --seed-image with a Qwen --seed-edit-model ID or --qwen-stills-model ID: "
                 "the local VLM (bin/story-server mlx-vision) judges every panel's Qwen still for broken bodies "
                 "between Qwen batches and redoes the failures with new seeds; the best attempt is kept and flagged "
                 "when none passes. See docs/superpowers/specs/2026-11-27-image-critic-design.md.")}
DOC_PARAGRAPH = (
    "Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md): in shots mode without --seed-image, "
    "--qwen-stills-model ID (a Qwen-Image-2.1 model) renders every panel's still instead of Z-Image, text to image "
    "with no reference picture, from its own Image: and Style: text, in one Qwen child at twice the video size; "
    "screened, recorded in qwen_stills.json and reused on a rerun when nothing changed. Z-Image stills LoRAs do not "
    "apply, and a Z-Image run moves recorded Qwen stills aside before it renders. --critic works on these stills too. "
    "Qwen-Image-2.1 is under the non-commercial Qwen Research License.")


def _qs_args(tmp, **overrides):
    """Spec 6.1's phase args: a shots run of story s1 without a seed at 704x448, image seed 3, qwen21-q4 +
    uncensored @ 1 as the Qwen stills."""
    values = dict(story_id="s1", seed_image=None, video_width=704, video_height=448, image_seed=3,
                  qwen_stills={"qwen_model": "qwen21-q4", "loras": UNC}, seed_edit=None, seed_edit_model=None,
                  shots=True, redo_panels=[], cast_members=[], location_pins=[], story_engine="robust",
                  no_auto_lora=True, panels=3, force_story=False, global_stills_loras=[], stills_lora_path=None,
                  cast_refs=None)
    values.update(overrides)
    return argparse.Namespace(**values)


def _record(story_dir):
    with open(os.path.join(story_dir, "qwen_stills.json"), encoding="utf-8") as f:
        return json.load(f)


def PROMPT(n, images=sse.IMAGES):
    return images[n - 1] + " " + sse.STYLE


def _work(story_dir, name):
    return os.path.join(story_dir, "qwen_stills", name)


def _main(capsys, *argv):
    rc = movie.main(["a narrative", "--story-id", "s1", "--dry-run", "--no-review", "--no-auto-lora"] + list(argv))
    return rc, capsys.readouterr()


def _raise(*a, **kw):
    raise AssertionError("must not be called")


# --- QST1 (2.4.1): the option rules ----------------------------------------------------------------------------

def test_qst1_option_rules(clean_env, capsys, monkeypatch):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    seed = os.path.join(tmp, "seed.png")
    Image.new("RGB", (64, 64), (10, 20, 30)).save(seed)
    model = ("--qwen-stills-model", "qwen21-q4")
    cases = [(("--shots", "--qwen-stills-lora", "uncensored=1"), LORA_NEEDS),
             (model, NEEDS_SHOTS),
             (("--shots", "--seed-image", seed) + model, NO_SEED),
             (("--shots", "--cast-refs-model", "qwen21-q4") + model, NO_CAST_REFS),
             (("--shots", "--stills-lora", "/x.safetensors") + model, NO_STILLS_LORA),
             (("--shots", "--qwen-stills-model", "nope"), MUST_BE),
             (("--shots", "--qwen-stills-model", "qwen2511-q4"), REFUSED % "qwen2511-q4"),
             (("--shots", "--qwen-stills-model", "qwen2511-bf16"), REFUSED % "qwen2511-bf16"),
             (("--shots", "--qwen-stills-lora", "uncensored=x") + model,
              "Error: --qwen-stills-lora uncensored scale must be a number above 0 and at most 2\n")]
    for extra, text in cases:
        args = sse._parse(*extra)
        assert movie._resolve_qwen_stills(args) == 2, extra
        assert capsys.readouterr().err == text, extra
        assert args.qwen_stills is None, extra
    assert fake.calls["selection_problem"] == []
    args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora", "uncensored=1")
    assert movie._resolve_qwen_stills(args) == 0
    assert args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": [{"id": "uncensored", "scale": 1.0}]}
    assert fake.calls["selection_problem"] == [("qwen21-q4", [{"id": "uncensored", "scale": 1.0}])]
    for flag in ("--dry-run", "--story-only"):
        args = sse._parse("--shots", "--qwen-stills-model", "qwen21-q4", flag)
        assert movie._resolve_qwen_stills(args) == 0 and args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": []}
    assert len(fake.calls["selection_problem"]) == 1
    assert capsys.readouterr().err == ""
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    args = sse._parse("--shots")
    assert movie._resolve_qwen_stills(args) == 0 and args.qwen_stills is None
    empty = os.path.join(tmp, "empty-ws")
    os.makedirs(empty)
    monkeypatch.setattr(movie, "WS", empty)
    assert movie._resolve_qwen_stills(sse._parse("--shots", "--qwen-stills-model", "qwen21-q4")) == 2
    assert capsys.readouterr().err == ("Error: --qwen-stills-model needs %s, which this workspace does not have\n"
                                       % os.path.join(empty, "qwen_edit.py"))


# --- QST2 (2.5.5): the dispatch ----------------------------------------------------------------------------------

def test_qst2_the_dispatch(clean_env, monkeypatch, capsys):
    tmp, calls = clean_env["tmp"], []
    for name in ("_phase2_qwen_stills", "_phase2_shots_seed", "_phase2_seed_context"):
        monkeypatch.setattr(movie, name, lambda args, name=name: calls.append(name) or 0)
    monkeypatch.setattr(movie, "_phase2_shots", lambda args, cmd, exclude=(): calls.append("_phase2_shots") or 0)
    monkeypatch.setattr(movie, "_stream_and_tee", _raise)
    assert movie.phase2_stills(_qs_args(tmp)) == 0
    assert calls == ["_phase2_qwen_stills"]
    assert capsys.readouterr().out == "=== Phase 2: stills ===\n"
    assert movie.phase2_stills(_qs_args(tmp, qwen_stills=None)) == 0
    assert calls == ["_phase2_qwen_stills", "_phase2_shots"]
    seq = dict(no_stills=False, story_only=False, story_server_stop_after_story=True, seed_context=None)
    names = sse._names(_qs_args(tmp, **seq))
    assert names == sse._names(_qs_args(tmp, qwen_stills=None, **seq)) == (
        "phase1_story", "phase_release_story_server", "phase2_stills", "phase3_manifest", "phase4_render")


# --- QST3 (QSK2): N panels, zero sources, the size and the prompts ----------------------------------------------

def test_qst3_every_panel_is_a_text_to_image_qwen_still(clean_env, monkeypatch, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    order = []
    real_wait, real_run = fake.wait_for_memory, fake.run_jobs
    monkeypatch.setattr(fake, "wait_for_memory", lambda *a, **k: order.append("wait") or real_wait(*a, **k))
    monkeypatch.setattr(fake, "run_jobs", lambda *a, **k: order.append("run") or real_run(*a, **k))
    assert (movie.QWEN_STILLS_SKILL, movie.QWEN_STILLS_SCHEMA) == ("ltx_movie_qwen_stills", "ltx-movie.qwen-stills.v1")
    assert movie.QWEN_STILLS_LORA_NOTE == LORA_NOTE and movie.QWEN_STILLS_MOVE_WHY == MOVE_WHY
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    work = os.path.join(story_dir, "qwen_stills")
    (call,) = fake.calls["run_jobs"]
    assert call == {"model_id": "qwen21-q4", "loras": UNC, "size": (1408, 896), "skill": "ltx_movie_qwen_stills",
                    "work_dir": work, "noun": "panel",
                    "jobs": [{"n": n, "seed": 3, "prompt": PROMPT(n), "source": None, "sources": [],
                              "stage_path": os.path.join(work, "panel_%02d.pending.png" % n),
                              "output_path": os.path.join(work, "panel_%02d.png" % n)} for n in (1, 2, 3)]}
    assert order == ["wait", "run"]
    assert fake.calls["wait_for_memory"] == [(20.0, "Qwen-Image-2.1 q4", "ltx-movie")]
    assert fake.calls["selection_problem"] == []
    record = _record(story_dir)
    assert list(record) == ["schema", "updated", "panels"] and record["schema"] == "ltx-movie.qwen-stills.v1"
    settings = qwen_edit.settings("qwen21-q4", UNC)
    assert len(record["panels"]) == 3
    for n, entry in enumerate(record["panels"], start=1):
        with Image.open(sse._still(story_dir, n)) as img:
            assert (img.format, img.size, img.mode) == ("PNG", (1408, 896), "RGB")
        assert list(entry) == ENTRY_KEYS
        assert dict(entry, created=None) == {
            "n": n, "status": "ok", "created": None, "label": "Qwen-Image-2.1 q4", "prompt": PROMPT(n), "seed": 3,
            "width": 1408, "height": 896, "qwen_model": settings["qwen_model"], "loras": settings["loras"],
            "steps": 40, "scheduler": "linear", "output": "qwen_stills/panel_%02d.png" % n,
            "still": "images/panel_%02d.png" % n, "still_sha256": sse._sha(sse._still(story_dir, n)),
            "seconds": 12.5, "error": None}
    assert glob.glob(os.path.join(story_dir, "images", "*.tmp")) == []
    for name in ("seed_edits.json", "seed-original.png", "cast_ref_edits.json", "redo"):
        assert not os.path.exists(os.path.join(story_dir, name)), name
    assert not os.path.exists(os.path.join(story_dir, "images", "images.json"))
    assert capsys.readouterr().out.splitlines() == [
        "qwen stills: Qwen-Image-2.1 q4 (mflux-community/qwen-image-2-1-mflux-q4) + LoRAs uncensored@1, 40 steps; "
        "1408x896, text to image with no reference picture; seed 3; panels 1,2,3 of 3, each from its own Image: "
        "text"] + ["panel %d -> %s (Qwen-Image-2.1 still, 12.5s)" % (n, sse._still(story_dir, n)) for n in (1, 2, 3)] + [
        "qwen stills: 3 panel stills written"]


# --- QST4 (QSK3): reuse ------------------------------------------------------------------------------------------

def test_qst4_a_rerun_renders_exactly_the_changed_panels(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    sse._write_story(tmp)
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    capsys.readouterr()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert len(fake.calls["run_jobs"]) == 1 and len(fake.calls["wait_for_memory"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "qwen stills: reusing the stills of panels 1,2,3 (recorded Qwen stills of the same prompt, seed, size and "
        "settings)",
        "qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; "
        "nothing to render"]

    def renders_after(story_id, text=None, **overrides):
        """The panels a rerun of a fresh all-ok copy of the story renders after overrides (and story text)."""
        sse._write_story(tmp, story_id)
        assert movie._phase2_qwen_stills(_qs_args(tmp, story_id=story_id)) == 0
        if text is not None:
            sse._write_story(tmp, story_id, text=text)
        before = len(fake.calls["run_jobs"])
        assert movie._phase2_qwen_stills(_qs_args(tmp, story_id=story_id, **overrides)) == 0
        return [job["n"] for call in fake.calls["run_jobs"][before:] for job in call["jobs"]]

    assert renders_after("s-seed", image_seed=4) == [1, 2, 3]
    capsys.readouterr()
    changed = sse._story_md([sse.IMAGES[0], sse.IMAGES[1] + " Gulls circle overhead.", sse.IMAGES[2]])
    assert renders_after("s-image", text=changed) == [2]
    assert ("qwen stills: reusing the stills of panels 1,3 (recorded Qwen stills of the same prompt, seed, size and "
            "settings)") in capsys.readouterr().out.splitlines()
    assert renders_after("s-width", video_width=768) == [1, 2, 3]
    assert renders_after("s-loras", qwen_stills={"qwen_model": "qwen21-q4", "loras": []}) == [1, 2, 3]
    assert renders_after("s-q8", qwen_stills={"qwen_model": "qwen21-q8", "loras": UNC}) == [1, 2, 3]
    assert renders_after("s-redo", redo_panels=[3]) == [3]


# --- QST5 (QSK3, 2.5.6): no reuse across engines -----------------------------------------------------------------

def _zimage_cmd(story_dir):
    return ["py", "ltx-story-images", "--story-md", os.path.join(story_dir, "story.md"), "--out-dir",
            os.path.join(story_dir, "images"), "--only", "1", "--width", "1408", "--height", "896", "--seed", "3"]


def test_qst5_no_reuse_across_engines(clean_env, monkeypatch, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    # (a) a Z-Image still with no record is moved aside, never overwritten, and rendered by Qwen
    story_dir = sse._write_story(tmp, "s5a")
    os.makedirs(os.path.join(story_dir, "images"))
    Image.new("RGB", (1408, 896), (9, 9, 9)).save(sse._still(story_dir, 2))
    old = sse._sha(sse._still(story_dir, 2))
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5a")) == 0
    assert sse._jobs(fake) == [[1, 2, 3]]
    (moved,) = glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_02.png"))
    assert sse._sha(moved) == old
    assert ("qwen stills: moved %s -> %s (not a recorded Qwen still of this prompt, seed, size and settings)"
            % (sse._still(story_dir, 2), moved)) in capsys.readouterr().out.splitlines()
    # (b) a Z-Image run moves every recorded Qwen still aside first, then renders every panel
    story_dir = sse._write_story(tmp, "s5b")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5b")) == 0
    shas = [sse._sha(sse._still(story_dir, n)) for n in (1, 2, 3)]
    capsys.readouterr()
    zargs = _qs_args(tmp, story_id="s5b", qwen_stills=None)
    assert movie._shots_missing_stills(zargs, [1, 2, 3]) == [1, 2, 3]
    assert all(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    runs = []
    monkeypatch.setattr(movie, "_stream_and_tee", lambda cmd, log_path: runs.append(cmd) or 0)
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    out = capsys.readouterr().out.splitlines()
    assert [line.endswith(" " + MOVE_WHY) and line.startswith("stills: moved %s -> " % sse._still(story_dir, n))
            for n, line in zip((1, 2, 3), out[:3])] == [True] * 3
    assert out[3].startswith("stills group 1/1 (no character LoRAs; panels 1,2,3); log: ")
    assert len(runs) == 1 and runs[0][runs[0].index("--only") + 1] == "1,2,3" and runs[0][-1] == "--shots"
    assert not any(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    moved = sorted(glob.glob(os.path.join(story_dir, "redo", "*", "images", "panel_*.png")))
    assert [sse._sha(p) for p in moved] == shas
    # (c) a recorded Qwen still whose bytes were rewritten is not moved and counts as existing
    story_dir = sse._write_story(tmp, "s5c")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s5c")) == 0
    Image.new("RGB", (1408, 896), (7, 7, 7)).save(sse._still(story_dir, 2))
    zargs = _qs_args(tmp, story_id="s5c", qwen_stills=None)
    assert sorted(movie._qwen_stills_recorded(zargs)) == [1, 3]
    assert movie._shots_missing_stills(zargs, [1, 2, 3]) == [1, 3]
    capsys.readouterr()
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    assert len([line for line in capsys.readouterr().out.splitlines() if line.startswith("stills: moved ")]) == 2
    assert os.path.exists(sse._still(story_dir, 2))
    # (d) without qwen_stills.json nothing is printed or moved
    story_dir = sse._write_story(tmp, "s5d")
    os.makedirs(os.path.join(story_dir, "images"))
    Image.new("RGB", (1408, 896), (9, 9, 9)).save(sse._still(story_dir, 1))
    zargs = _qs_args(tmp, story_id="s5d", qwen_stills=None)
    assert movie._phase2_shots(zargs, _zimage_cmd(story_dir)) == 0
    movie._print_shots_stills_plan(zargs, _zimage_cmd(story_dir))
    out = capsys.readouterr().out
    assert "moved" not in out and "Would move" not in out
    assert os.path.exists(sse._still(story_dir, 1)) and not os.path.exists(os.path.join(story_dir, "redo"))


# --- QST6 (QSK4): Z-Image LoRAs refused, with the note ----------------------------------------------------------

def test_qst6_zimage_loras_are_refused_or_noted(clean_env, capsys):
    tmp = clean_env["tmp"]
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen21-q4", "--stills-lora", "/x.safetensors")
    assert rc == 2 and captured.err == NO_STILLS_LORA and captured.out == ""
    sse._write_story(tmp)
    member = types.SimpleNamespace(name="ann", stills_lora="/l.safetensors")
    assert movie._phase2_qwen_stills(_qs_args(tmp, cast_members=[member])) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == LORA_NOTE and out.count(LORA_NOTE) == 1
    sse._write_story(tmp, "s2")
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s2")) == 0
    assert LORA_NOTE not in capsys.readouterr().out


# --- QST7: the Qwen LoRA path ------------------------------------------------------------------------------------

def test_qst7_a_turbo_lora(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    turbo = [{"id": "viggle-turbo", "scale": 1.0}]
    assert movie._phase2_qwen_stills(_qs_args(tmp, qwen_stills={"qwen_model": "qwen21-q4", "loras": turbo})) == 0
    assert fake.calls["run_jobs"][0]["loras"] == turbo
    assert [(e["steps"], e["scheduler"]) for e in _record(story_dir)["panels"]] == [(6, "viggle_turbo")] * 3
    assert "+ LoRAs viggle-turbo@1, 6 steps; 1408x896" in capsys.readouterr().out.splitlines()[0]


# --- QST8 (QSK4, F3): qwen2511 refused, never reaching the diffusers branch -----------------------------------

def test_qst8_qwen2511_is_refused(clean_env, capsys):
    fake = clean_env["fake"]
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen2511-bf16")
    assert rc == 2 and captured.err == REFUSED % "qwen2511-bf16"
    assert fake.calls == {"selection_problem": [], "wait_for_memory": [], "run_jobs": []}
    assert movie.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")


# --- QST9 (QSK5): the critic judges the Qwen stills ------------------------------------------------------------

def test_qst9_the_critic_on_qwen_stills(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    args = sse._parse("--shots", "--critic")
    args.seed_edit, args.seed_context, args.qwen_stills = None, None, {"qwen_model": "qwen21-q4", "loras": []}
    assert movie._resolve_critic(args) == 0
    args.qwen_stills = None
    assert movie._resolve_critic(args) == 2 and capsys.readouterr().err == CRITIC_NEEDS
    fake = sse._ColourQwenEdit()
    cd, _popens = sse._critic_fakes(monkeypatch, fake)
    story_dir = sse._write_story(tmp)
    work = os.path.join(story_dir, "qwen_stills")
    redo_seed = image_critic.critic_seed(3, 1, 2)
    cd.replies.update({os.path.join(work, "panel_01.png"): [ict.verdict(8)],
                       os.path.join(work, "panel_02.png"): [ict.verdict(3, ["fused left hand"])],
                       os.path.join(work, "panel_03.png"): [ict.verdict(8)],
                       os.path.join(work, "critic", "panel_02.r1.png"): [ict.verdict(9)]})
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [2]]
    (redo,) = fake.calls["run_jobs"][1]["jobs"]
    assert (redo["sources"], redo["source"], redo["seed"]) == ([], None, redo_seed)
    with Image.open(sse._still(story_dir, 2)) as img:
        assert img.size == (1408, 896) and img.getpixel((704, 448)) == (redo_seed % 256, 0, 80)
    two = _record(story_dir)["panels"][1]
    assert list(two) == ENTRY_KEYS + ["critic"]
    assert (two["seed"], two["critic"]["status"], two["critic"]["seed_used"]) == (3, "passed", redo_seed)
    assert two["still_sha256"] == sse._sha(sse._still(story_dir, 2))
    assert [len([p for p in parts if p["type"] == "image_url"]) for parts in cd.parts] == [1] * len(cd.parts)
    assert len(cd.parts) == 4
    out = capsys.readouterr().out.splitlines()
    assert "panel 2 -> %s (critic: a better attempt of the Qwen still)" % sse._still(story_dir, 2) in out
    assert out[-1] == "qwen stills: 3 panel stills written"
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    assert len(fake.calls["run_jobs"]) == 2


def test_qst9_the_critic_log_once_pr36_is_merged(clean_env, monkeypatch):
    """Spec QST9's critic-log clause (plan rulings R5, R18): the critic log of a Qwen stills run records
    judge_with_seed False and no source. It skips only on a tree without PR #36's CRITIC_LOG."""
    if not hasattr(image_critic, "CRITIC_LOG"):
        pytest.skip("image_critic.py has no critic log on this base (PR #36 adds it)")
    tmp = clean_env["tmp"]
    fake = sse._ColourQwenEdit()
    cd, _popens = sse._critic_fakes(monkeypatch, fake)
    story_dir = sse._write_story(tmp)
    work = os.path.join(story_dir, "qwen_stills")
    for n in (1, 2, 3):
        cd.replies[os.path.join(work, "panel_%02d.png" % n)] = [ict.verdict(8)]
    assert movie._phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0
    with open(os.path.join(work, "critic", image_critic.CRITIC_LOG), encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    (start,) = [line for line in lines if line["event"] == "run_start"]
    assert start["judge_with_seed"] is False and [job["source"] for job in start["jobs"]] == [None] * 3


# --- QST10: blocked and failed panels ----------------------------------------------------------------------------

def test_qst10_blocked_failed_and_unavailable(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    fake.outcomes = {2: "blocked"}
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 1
    captured = capsys.readouterr()
    assert captured.err == (
        "Error: the content screen blocked the Qwen still (Qwen-Image-2.1 q4) for panels 2 of story s1; the movie "
        "stops here rather than use an unscreened still or switch to Z-Image. Change those panels' Image: lines in "
        "%s, then rerun: every other panel's recorded still is reused\n" % os.path.join(story_dir, "story.md"))
    assert "panel 2 BLOCKED: the content screen blocked the Qwen still" in captured.out.splitlines()
    entries = _record(story_dir)["panels"]
    assert [e["status"] for e in entries] == ["ok", "blocked", "ok"]
    assert [entries[1][k] for k in ("output", "still", "still_sha256")] == [None, None, None]
    assert [os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3)] == [True, False, True]
    fake.reset()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [2]]
    story_dir = sse._write_story(tmp, "s2")
    fake.outcomes, fake.failure = {3: "stop"}, "boom"
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s2")) == 1
    assert capsys.readouterr().err == ("Error: the Qwen stills failed: boom (kept: 1,2; rendered on the next run: "
                                       "3)\n")
    assert [(e["status"], e["error"]) for e in _record(story_dir)["panels"]] == [
        ("ok", None), ("ok", None), ("failed", "boom")]
    fake.reset()
    story_dir = sse._write_story(tmp, "s3")
    fake.wait_error = qwen_edit.Unavailable("x")
    before = len(fake.calls["run_jobs"])
    assert movie._phase2_qwen_stills(_qs_args(tmp, story_id="s3")) == 1
    assert len(fake.calls["run_jobs"]) == before
    assert capsys.readouterr().err == "Error: the Qwen stills failed: x (kept: none; rendered on the next run: 1,2,3)\n"
    assert [(e["status"], e["error"], e["output"]) for e in _record(story_dir)["panels"]] == [("failed", "x", None)] * 3


# --- QST11 (2.5.7): the dry run ----------------------------------------------------------------------------------

def test_qst11_the_dry_run(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = os.path.join(tmp, "stories", "s1")
    out = sse._dry(capsys, "--shots", "--qwen-stills-model", "qwen21-q4")
    lines = out.splitlines()
    i = lines.index("--- Phase 2: stills ---")
    assert lines[i:i + 5] == [
        "--- Phase 2: stills ---",
        DRY % (qwen_edit.generator_text("qwen21-q4", []), os.path.join(story_dir, "images", "panel_NN.png"),
               os.path.join(story_dir, "qwen_stills.json")),
        "Panels: decided at Phase 2, from story.md after Phase 1", "", "--- Phase 3: manifest + dry-run ---"]
    assert "ltx-story-images" not in out
    sse._write_story(tmp)
    assert movie._phase2_qwen_stills(_qs_args(tmp, image_seed=0, qwen_stills={"qwen_model": "qwen21-q4",
                                                                              "loras": []})) == 0
    capsys.readouterr()
    assert "Panels to render: none; reused: 1,2,3" in sse._dry(capsys, "--shots", "--qwen-stills-model",
                                                               "qwen21-q4").splitlines()
    assert len(fake.calls["run_jobs"]) == 1 and fake.calls["selection_problem"] == []
    plain = sse._dry(capsys, "--shots").splitlines()
    would = [line for line in plain if line.startswith("Would move ")]
    assert would == ["Would move %s -> %s %s" % (sse._still(story_dir, n), os.path.join(
        story_dir, "redo", "<UTC stamp>-<pid>", "images", "panel_%02d.png" % n), MOVE_WHY) for n in (1, 2, 3)]
    assert all(os.path.exists(sse._still(story_dir, n)) for n in (1, 2, 3))
    assert not os.path.exists(os.path.join(story_dir, "redo"))


# --- QST12: the helps and the docstring --------------------------------------------------------------------------

def test_qst12_the_helps_and_the_docstring():
    actions = movie.build_parser()._option_string_actions
    for flag, text in HELP.items():
        assert " ".join(actions[flag].help.split()) == text, flag
    assert DOC_PARAGRAPH in " ".join(movie.__doc__.split())


# --- QST13 (2.5.1): the prompts helper ---------------------------------------------------------------------------

def test_qst13_the_prompts_helper(clean_env):
    story_dir = sse._write_story(clean_env["tmp"])
    story_md = os.path.join(story_dir, "story.md")
    assert movie._shots_seed_prompts(story_md) == [(n, sse._prompt(n)) for n in (1, 2, 3)]
    assert movie._shots_seed_prompts(story_md, prefix="") == [(n, PROMPT(n)) for n in (1, 2, 3)]
    sse._write_story(clean_env["tmp"], text=sse._story_md([sse.IMAGES[0], None, sse.IMAGES[2]]))
    assert [p for _n, p in movie._shots_seed_prompts(story_md)][1] == ""
    assert [p for _n, p in movie._shots_seed_prompts(story_md, prefix="")][1] == ""


# --- QST14 (QSK1): flag off is unchanged -------------------------------------------------------------------------

def test_qst14_flag_off_is_unchanged(clean_env, monkeypatch, capsys):
    tmp = clean_env["tmp"]
    sse._write_story(tmp)
    monkeypatch.setattr(movie, "_qwen_edit", _raise)
    runs = []
    monkeypatch.setattr(movie, "_stream_and_tee", lambda cmd, log_path: runs.append(cmd) or 0)
    assert movie.phase2_stills(_qs_args(tmp, qwen_stills=None)) == 0
    assert len(runs) == 1
    out = capsys.readouterr().out
    assert "qwen stills" not in out and "Qwen-Image-2.1" not in out
    assert not os.path.exists(os.path.join(tmp, "stories", "s1", "qwen_stills.json"))


# --- Review Focus 1: an interrupted batch (Ctrl-C or a movie-ui Cancel) ---------------------------------------

def test_qs_review_focus_1_an_interrupted_batch_records_only_finished_stills(clean_env, capsys):
    tmp, fake = clean_env["tmp"], clean_env["fake"]
    story_dir = sse._write_story(tmp)
    fake.interrupt_after = 2
    with pytest.raises(KeyboardInterrupt):
        movie._phase2_qwen_stills(_qs_args(tmp))
    assert [(e["n"], e["status"]) for e in _record(story_dir)["panels"]] == [(1, "ok"), (2, "ok")]
    assert not os.path.exists(sse._still(story_dir, 3))
    fake.reset()
    capsys.readouterr()
    assert movie._phase2_qwen_stills(_qs_args(tmp)) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [3]]
    assert [e["status"] for e in _record(story_dir)["panels"]] == ["ok"] * 3


# --- Review Focus 4a: --qwen-stills-model with --seed-outpaint, which needs a seed image -----------------------

def test_qs_review_focus_4a_seed_outpaint_on_the_cli(clean_env, capsys):
    seed = os.path.join(clean_env["tmp"], "seed.png")
    Image.new("RGB", (640, 480), (10, 20, 30)).save(seed)
    rc, captured = _main(capsys, "--shots", "--qwen-stills-model", "qwen21-q4", "--seed-outpaint")
    assert rc == 2 and captured.err == "Error: --seed-outpaint needs --seed-image\n" and captured.out == ""
    rc, captured = _main(capsys, "--shots", "--seed-image", seed, "--seed-edit-model", "qwen21-q4", "--seed-outpaint",
                         "--qwen-stills-model", "qwen21-q4")
    assert rc == 2 and captured.err == NO_SEED and captured.out == ""
    assert clean_env["fake"].calls["run_jobs"] == []
````

- [ ] **Step 2: Run the tests and see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py 2>&1 | tail -1`

Expected: `16 failed, 1 passed, ... in ...` (`test_qst14_flag_off_is_unchanged` passes before any change, as it should; the critic-log test runs, R18).

- [ ] **Step 3: `bin/ltx-movie`: the docstring, the constants, the `--critic` help and the two flags.** 4 Edits, in this order.

a. Edit `qwen-agent-workspace/bin/ltx-movie` (the module docstring, after the Seed outpaint paragraph, R6; at :130 before this edit). Old:

````python
seed_conform.py by path, only with --seed-outpaint.
````

New:

````python
seed_conform.py by path, only with --seed-outpaint.

Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md): in shots mode without --seed-image,
--qwen-stills-model ID (a Qwen-Image-2.1 model) renders every panel's still instead of Z-Image, text to image with no
reference picture, from its own Image: and Style: text, in one Qwen child at twice the video size; screened,
recorded in qwen_stills.json and reused on a rerun when nothing changed. Z-Image stills LoRAs do not apply, and a
Z-Image run moves recorded Qwen stills aside before it renders. --critic works on these stills too.
Qwen-Image-2.1 is under the non-commercial Qwen Research License.
````

b. Edit `qwen-agent-workspace/bin/ltx-movie` (the constants; at :207-209 before this edit). Old:

````python
SHOTS_ZIMAGE_PLAN_WARNING = ("Warning: %s was planned for the Qwen engine (plan.json records the seed image), so its "
                             "Image: lines leave out the cast descriptions that Z-Image draws from; rerun with "
                             "--force-story to plan the story for Z-Image")
````

New:

````python
SHOTS_ZIMAGE_PLAN_WARNING = ("Warning: %s was planned for the Qwen engine (plan.json records the seed image), so its "
                             "Image: lines leave out the cast descriptions that Z-Image draws from; rerun with "
                             "--force-story to plan the story for Z-Image")
# Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QS2): with --shots and no --seed-image,
# --qwen-stills-model renders every panel's still with Qwen-Image-2.1 from its Image: and Style: text alone.
QWEN_STILLS_MODELS = ("qwen21-q4", "qwen21-q8", "qwen21-bf16")
QWEN_STILLS_SKILL = "ltx_movie_qwen_stills"
QWEN_STILLS_SCHEMA = "ltx-movie.qwen-stills.v1"
QWEN_STILLS_LORA_NOTE = ("note: Z-Image stills LoRAs (character, location and catalog stills LoRAs) do not apply "
                         "to Qwen stills; every panel's still is made from its Image: text without them")
QWEN_STILLS_MOVE_WHY = "(a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)"
````

c. Edit `qwen-agent-workspace/bin/ltx-movie` (the --critic help; at :487-491 before this edit). Old:

````python
    parser.add_argument("--critic", dest="critic", action="store_true",
                         help="with --shots, --seed-image and a Qwen --seed-edit-model ID: the local VLM (bin/story-server "
                              "mlx-vision) judges every panel's seed edit for broken bodies between Qwen batches and "
                              "re-edits the failures with new seeds; the best attempt is kept and flagged when none "
                              "passes. See docs/superpowers/specs/2026-11-27-image-critic-design.md.")
````

New:

````python
    parser.add_argument("--critic", dest="critic", action="store_true",
                         help="with --shots and either --seed-image with a Qwen --seed-edit-model ID or "
                              "--qwen-stills-model ID: the local VLM (bin/story-server mlx-vision) judges every "
                              "panel's Qwen still for broken bodies between Qwen batches and redoes the failures with "
                              "new seeds; the best attempt is kept and flagged when none passes. See "
                              "docs/superpowers/specs/2026-11-27-image-critic-design.md.")
````

d. Edit `qwen-agent-workspace/bin/ltx-movie` (the two flags; at :606-609 before this edit). Old:

````python
    parser.add_argument("--cast-refs-lora", dest="cast_refs_loras", action="append", default=None,
                         metavar="ID=SCALE",
                         help="with --cast-refs-model ID: a registry LoRA of that model's family, 0 < SCALE <= 2 "
                              "(repeatable); none listed means no LoRA")
````

New:

````python
    parser.add_argument("--cast-refs-lora", dest="cast_refs_loras", action="append", default=None,
                         metavar="ID=SCALE",
                         help="with --cast-refs-model ID: a registry LoRA of that model's family, 0 < SCALE <= 2 "
                              "(repeatable); none listed means no LoRA")
    parser.add_argument("--qwen-stills-model", dest="qwen_stills_model", default=None, metavar="ID",
                         help="with --shots and without --seed-image: render every panel's still with this "
                              "Qwen-Image-2.1 registry model (qwen21-q4, qwen21-q8, qwen21-bf16) instead of Z-Image, "
                              "text to image with no reference picture, each from its own Image: text and the "
                              "Style: text, in one Qwen child at twice the video size; screened with content safety "
                              "and recorded in qwen_stills.json, and reused on a rerun when nothing changed. Z-Image "
                              "stills LoRAs (characters, locations, the catalog) do not apply and --stills-lora is "
                              "refused. Qwen-Image-2.1 is under the non-commercial Qwen Research License. See "
                              "docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md.")
    parser.add_argument("--qwen-stills-lora", dest="qwen_stills_loras", action="append", default=None,
                         metavar="ID=SCALE",
                         help="with --qwen-stills-model ID: a registry LoRA of the Qwen-Image-2.1 family, "
                              "0 < SCALE <= 2 (repeatable); none listed means no LoRA")
````

- [ ] **Step 4: `bin/ltx-movie`: `_resolve_qwen_stills`, `_resolve_critic` and `main`.** 3 Edits, in this order.

e. Edit `qwen-agent-workspace/bin/ltx-movie` (_resolve_qwen_stills, after _resolve_cast_refs; at :1369-1370 before this edit). Old:

````python
    args.cast_refs = {"qwen_model": model_id, "loras": clean, "stills": stills}
    return 0
````

New:

````python
    args.cast_refs = {"qwen_model": model_id, "loras": clean, "stills": stills}
    return 0


def _resolve_qwen_stills(args):
    """--qwen-stills-model/--qwen-stills-lora (Qwen stills spec 2.4.1): sets args.qwen_stills to None (off) or
    {"qwen_model": ID, "loras": [{"id", "scale"}]}. Returns 0, or 2 after one Error: line. A dry run and --story-only
    read no weights."""
    model, loras = args.qwen_stills_model, args.qwen_stills_loras
    args.qwen_stills = None
    if model is None:
        if loras is not None:
            print("Error: --qwen-stills-lora needs --qwen-stills-model", file=sys.stderr)
            return 2
        return 0
    if not args.shots:
        print("Error: --qwen-stills-model needs --shots: it renders the shots stills (chained mode keeps Z-Image for "
              "panel 1)", file=sys.stderr)
        return 2
    if getattr(args, "seed_image", None):
        print("Error: --qwen-stills-model cannot be combined with --seed-image: with a seed image --seed-edit-model "
              "chooses the stills engine (a Qwen edit of the seed, or as-is for Z-Image)", file=sys.stderr)
        return 2
    if getattr(args, "cast_refs_model", None) is not None:
        print("Error: --qwen-stills-model cannot be combined with --cast-refs-model: both choose the Qwen picture of "
              "the same shots stills", file=sys.stderr)
        return 2
    if getattr(args, "stills_lora_path_specs", None):
        print("Error: --stills-lora cannot be combined with --qwen-stills-model: Z-Image stills LoRAs do not apply to "
              "Qwen stills", file=sys.stderr)
        return 2
    path = os.path.join(WS, "qwen_edit.py")
    if not os.path.isfile(path):
        print("Error: --qwen-stills-model needs %s, which this workspace does not have" % path, file=sys.stderr)
        return 2
    qe = _qwen_edit()
    if model not in qe.MODEL_IDS:
        print("Error: --qwen-stills-model must be one of %s" % ", ".join(QWEN_STILLS_MODELS), file=sys.stderr)
        return 2
    if model not in QWEN_STILLS_MODELS:
        print("Error: --qwen-stills-model %s is refused: Qwen-Image-Edit-2511 only edits a picture it is given and "
              "cannot make a still from text alone; choose qwen21-q4, qwen21-q8 or qwen21-bf16" % model,
              file=sys.stderr)
        return 2
    try:
        model_id, clean = qe.cli_selection(model, loras, "--qwen-stills-model", "--qwen-stills-lora")
    except qe.SelectionError as e:
        print("Error: %s" % e, file=sys.stderr)
        return 2
    if not args.dry_run and not args.story_only:
        problem = qe.selection_problem(model_id, clean)
        if problem is not None:
            print("Error: --qwen-stills-model %s: %s" % (model_id, problem), file=sys.stderr)
            return 2
    args.qwen_stills = {"qwen_model": model_id, "loras": clean}
    return 0
````

f. Edit `qwen-agent-workspace/bin/ltx-movie` (_resolve_critic's path rule; at :1479-1482 before this edit). Old:

````python
    if not (args.shots and getattr(args, "seed_image", None) and getattr(args, "seed_edit", None)):
        print("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID: the image critic "
              "judges the shots seed edits only", file=sys.stderr)
        return 2
````

New:

````python
    if not (args.shots and ((getattr(args, "seed_image", None) and getattr(args, "seed_edit", None))
                            or getattr(args, "qwen_stills", None))):
        print("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with "
              "--qwen-stills-model ID: the image critic judges Qwen stills only", file=sys.stderr)
        return 2
````

p. Edit `qwen-agent-workspace/bin/ltx-movie` (main calls _resolve_qwen_stills; at :4839-4841 before this edit). Old:

````python
    rc = _resolve_cast_refs(args)
    if rc:
        return rc
````

New:

````python
    rc = _resolve_cast_refs(args)
    if rc:
        return rc
    rc = _resolve_qwen_stills(args)
    if rc:
        return rc
````

- [ ] **Step 5: Run the option-rule tests.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py -k "qst1_ or qst8 or qst12 or review_focus_4a" 2>&1 | tail -1`

Expected: `4 passed, 13 deselected, ... in ...`.

- [ ] **Step 6: `bin/ltx-movie`: Phase 2 (the dispatch, the Z-Image guard, the prompts helper and the Qwen stills phase).** 6 Edits, in this order.

g. Edit `qwen-agent-workspace/bin/ltx-movie` (the dispatch in phase2_stills; at :2856-2857 before this edit). Old:

````python
        return _phase2_shots_seed(args)       # shots seed edits SE8: every still is a Qwen edit of the seed
    still_w, still_h = _still_size(args)
````

New:

````python
        return _phase2_shots_seed(args)       # shots seed edits SE8: every still is a Qwen edit of the seed
    if getattr(args, "shots", False) and getattr(args, "qwen_stills", None):
        return _phase2_qwen_stills(args)      # Qwen stills QS5: every still is a Qwen-Image-2.1 text-to-image render
    still_w, still_h = _still_size(args)
````

h. Edit `qwen-agent-workspace/bin/ltx-movie` (_shots_missing_stills; at :2982-2992 before this edit). Old:

````python
def _shots_missing_stills(args, panels):
    """The panels of one group whose still must be generated: those being redone, and those
    with no images/panel_NN.png. On the shots Z-Image seed path (shots Z-Image engine spec ZE6)
    also panel 1, which bin/ltx-story-images writes again from the seed, and every panel whose
    still is a recorded Qwen edit."""
    images_dir = _story_paths(args.story_id)["images_dir"]
    redo = set(getattr(args, "redo_panels", None) or [])
    zimage = _shots_zimage_seed(args)
    qwen = _shots_qwen_stills(args) if zimage else {}
    return [i for i in panels if i in redo or i in qwen or (zimage and i == 1)
            or not os.path.exists(os.path.join(images_dir, "panel_%02d.png" % i))]
````

New:

````python
def _shots_missing_stills(args, panels):
    """The panels of one group whose still must be generated: those being redone, and those
    with no images/panel_NN.png. On the shots Z-Image seed path (shots Z-Image engine spec ZE6)
    also panel 1, which bin/ltx-story-images writes again from the seed, and every panel whose
    still is a recorded Qwen edit. Also every panel whose still is a recorded Qwen-Image-2.1 still (qwen_stills.json,
    Qwen stills spec 2.5.6)."""
    images_dir = _story_paths(args.story_id)["images_dir"]
    redo = set(getattr(args, "redo_panels", None) or [])
    zimage = _shots_zimage_seed(args)
    qwen = _shots_qwen_stills(args) if zimage else {}
    text = _qwen_stills_recorded(args)
    return [i for i in panels if i in redo or i in qwen or i in text or (zimage and i == 1)
            or not os.path.exists(os.path.join(images_dir, "panel_%02d.png" % i))]
````

i. Edit `qwen-agent-workspace/bin/ltx-movie` (the Z-Image guard in _phase2_shots; at :3015 before this edit). Old:

````python
        _shots_zimage_prepare(args)        # shots Z-Image engine ZE6: the plan warning; Qwen stills moved aside
````

New:

````python
        _shots_zimage_prepare(args)        # shots Z-Image engine ZE6: the plan warning; Qwen stills moved aside
    _qwen_stills_move_aside(args)          # Qwen stills QS7: recorded Qwen-Image-2.1 stills moved aside
````

j. Edit `qwen-agent-workspace/bin/ltx-movie` (_shots_seed_prompts gains a prefix; at :3194-3197 before this edit). Old:

````python
def _shots_seed_prompts(story_md):
    """[(n, prompt)] for every panel of story.md (shots seed edits spec SE11): SHOTS_SEED_EDIT_PREFIX, then panel
    n's Image: text joined with the story's Style: text exactly as bin/ltx-story-images joins them. prompt is ""
    for a panel with no Image: text; [] when story.md has no panels."""
````

New:

````python
def _shots_seed_prompts(story_md, prefix=SHOTS_SEED_EDIT_PREFIX):
    """[(n, prompt)] for every panel of story.md (shots seed edits spec SE11): SHOTS_SEED_EDIT_PREFIX (or prefix; ""
    for the Qwen stills, Qwen stills spec 2.5.1), then panel n's Image: text joined with the story's Style: text
    exactly as bin/ltx-story-images joins them. prompt is "" for a panel with no Image: text; [] when story.md has no
    panels."""
````

k. Edit `qwen-agent-workspace/bin/ltx-movie` (_shots_seed_prompts' return line; at :3205-3206 before this edit). Old:

````python
    return [(n, SHOTS_SEED_EDIT_PREFIX + images._compose_prompt(p["image"], style) if p["image"].strip() else "")
            for n, p in enumerate(panels, start=1)]
````

New:

````python
    return [(n, prefix + images._compose_prompt(p["image"], style) if p["image"].strip() else "")
            for n, p in enumerate(panels, start=1)]
````

l. Edit `qwen-agent-workspace/bin/ltx-movie` (the Qwen stills helpers and phase, after _shots_seed_lora_note; at :3278-3279 before this edit). Old:

````python
    plan = _catalog_plan(args)
    return bool(plan and plan["loras"].get("stills"))
````

New:

````python
    plan = _catalog_plan(args)
    return bool(plan and plan["loras"].get("stills"))


def _qwen_stills_paths(story_dir):
    """The Qwen stills' files in the story directory (Qwen stills spec 2.5.2)."""
    return {"record": os.path.join(story_dir, "qwen_stills.json"),
            "work": os.path.join(story_dir, "qwen_stills")}


def _qwen_stills_recorded(args):
    """{n: path} of every images/panel_NN.png that qwen_stills.json records as an ok Qwen still with the same sha256
    (Qwen stills spec 2.5.2). Reads; never writes; {} when the record is missing."""
    paths = _story_paths(args.story_id)
    found = {}
    record = _qwen_stills_paths(paths["story_dir"])["record"]
    for n, entry in _shots_seed_entries(record, QWEN_STILLS_SCHEMA).items():
        still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        if (entry.get("status") == "ok" and os.path.isfile(still)
                and entry.get("still_sha256") == _sha256_file(still)):
            found[n] = still
    return found


def _qwen_stills_move_aside(args, dry_run=False):
    """The Z-Image shots path's guard (Qwen stills spec 2.5.6): every recorded Qwen still is moved into
    <story>/redo/<stamp>-<pid>/images/ so Z-Image renders that panel again. With dry_run it prints the moves and
    moves nothing. Prints nothing when there is no recorded Qwen still."""
    stale = _qwen_stills_recorded(args)
    if not stale:
        return
    paths = _story_paths(args.story_id)
    archive = os.path.join(paths["story_dir"], "redo", "<UTC stamp>-<pid>" if dry_run else "%s-%d" % (
        time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid()), "images")
    for n in sorted(stale):
        moved = os.path.join(archive, os.path.basename(stale[n]))
        if dry_run:
            print("Would move %s -> %s %s" % (stale[n], moved, QWEN_STILLS_MOVE_WHY))
            continue
        os.makedirs(archive, exist_ok=True)
        os.replace(stale[n], moved)
        print("stills: moved %s -> %s %s" % (stale[n], moved, QWEN_STILLS_MOVE_WHY))


def _qwen_stills_plan(args, qe):
    """Phase 2's Qwen stills plan, read-only (Qwen stills spec 2.5.3): (error, plan). error is the text of an Error:
    line or None; plan is {"prompts": [(n, prompt)], "size": (W, H), "keys": {n: key}, "entries": {n: entry},
    "reuse": [n], "todo": [n]}. A panel is reused iff it is not a --redo panel, its entry is ok with every key item
    equal, and images/panel_NN.png exists with the entry's still_sha256."""
    paths = _story_paths(args.story_id)
    files = _qwen_stills_paths(paths["story_dir"])
    model_id, loras = args.qwen_stills["qwen_model"], args.qwen_stills["loras"]
    prompts = _shots_seed_prompts(paths["story_md"], prefix="")
    if not prompts:
        return "%s has no panels to render" % paths["story_md"], None
    for n, prompt in prompts:
        if not prompt:
            return ("panel %d of %s has no Image: description to render a Qwen still from"
                    % (n, paths["story_md"])), None
    size = _still_size(args)
    settings = qe.settings(model_id, loras)
    entries = _shots_seed_entries(files["record"], QWEN_STILLS_SCHEMA)
    redo = set(getattr(args, "redo_panels", None) or [])
    keys, reuse, todo = {}, [], []
    for n, prompt in prompts:
        keys[n] = dict(settings, prompt=prompt, seed=args.image_seed, width=size[0], height=size[1])
        entry = entries.get(n)
        path = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        if (n not in redo and isinstance(entry, dict) and entry.get("status") == "ok"
                and all(k in entry and entry[k] == v for k, v in keys[n].items())
                and os.path.isfile(path) and entry.get("still_sha256") == _sha256_file(path)):
            reuse.append(n)
        else:
            todo.append(n)
    return None, {"prompts": prompts, "size": size, "keys": keys, "entries": entries, "reuse": reuse, "todo": todo}


def _phase2_qwen_stills(args):
    """Phase 2 in shots mode with --qwen-stills-model (Qwen stills spec 2.5.4): every panel's still is a
    Qwen-Image-2.1 picture made from its own Image: (and Style:) text with no reference picture, in one
    qwen_edit.run_jobs batch, screened with content safety, written to images/panel_NN.png at the still size and
    recorded per panel in qwen_stills.json. Recorded stills of the same prompt, seed, size and settings are reused;
    every other panel's existing still is moved aside first. Returns 0 or 1; a blocked or failed panel fails the phase
    after the batch, with no fallback to Z-Image."""
    qe = _qwen_edit()
    paths = _story_paths(args.story_id)
    files = _qwen_stills_paths(paths["story_dir"])
    model_id, loras = args.qwen_stills["qwen_model"], args.qwen_stills["loras"]
    label = qe.label(model_id)
    error, plan = _qwen_stills_plan(args, qe)
    if error is not None:
        print("Error: %s" % error, file=sys.stderr)
        return 1
    if _shots_seed_lora_note(args):
        print(QWEN_STILLS_LORA_NOTE)
    entries, todo, total = plan["entries"], plan["todo"], len(plan["prompts"])
    if plan["reuse"]:
        print("qwen stills: reusing the stills of panels %s (recorded Qwen stills of the same prompt, seed, size and "
              "settings)" % _panel_list(plan["reuse"]))
    if not todo:
        print("qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; "
              "nothing to render")
        return 0
    os.makedirs(paths["images_dir"], exist_ok=True)
    os.makedirs(files["work"], exist_ok=True)
    archive = os.path.join(paths["story_dir"], "redo", "%s-%d" % (
        time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid()), "images")
    for n in todo:
        still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        if os.path.lexists(still):
            os.makedirs(archive, exist_ok=True)
            moved = os.path.join(archive, os.path.basename(still))
            os.replace(still, moved)
            print("qwen stills: moved %s -> %s (not a recorded Qwen still of this prompt, seed, size and settings)"
                  % (still, moved))
        for name in ("panel_%02d.png" % n, "panel_%02d.pending.png" % n):
            if os.path.lexists(os.path.join(files["work"], name)):
                os.remove(os.path.join(files["work"], name))
        entries.pop(n, None)
    _write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)
    fit = _image_fit()
    width, height = plan["size"]
    prompts = dict(plan["prompts"])
    print("qwen stills: %s; %dx%d, text to image with no reference picture; seed %d; panels %s of %d, each from its "
          "own Image: text" % (qe.generator_text(model_id, loras), width, height, args.image_seed, _panel_list(todo),
                               total))

    def record_entry(n, status, seconds, error_text):
        key = plan["keys"][n]
        ok = status == "ok"
        return {"n": n, "status": status, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "label": label, "prompt": key["prompt"], "seed": key["seed"], "width": key["width"],
                "height": key["height"], "qwen_model": key["qwen_model"], "loras": key["loras"],
                "steps": key["steps"], "scheduler": key["scheduler"],
                "output": "qwen_stills/panel_%02d.png" % n if ok else None,
                "still": "images/panel_%02d.png" % n if ok else None,
                "still_sha256": (_sha256_file(os.path.join(paths["images_dir"], "panel_%02d.png" % n))
                                 if ok else None),
                "seconds": seconds, "error": error_text}

    def on_result(result):
        n = result["n"]
        if result["status"] == "ok":
            still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
            fit.fit_letterbox(fit.load_oriented_rgb(result["output_path"]), width, height).save(
                still + ".tmp", format="PNG")
            os.replace(still + ".tmp", still)
            print("panel %d -> %s (Qwen-Image-2.1 still, %.1fs)" % (n, still, result["seconds"]))
        else:
            print("panel %d BLOCKED: the content screen blocked the Qwen still" % n)
        entries[n] = record_entry(n, result["status"], result["seconds"], None)
        _write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)

    def on_verdict(n, block):
        entries[n]["critic"] = block
        _write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)

    def on_best(n, output_path):
        still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        fit.fit_letterbox(fit.load_oriented_rgb(output_path), width, height).save(still + ".tmp", format="PNG")
        os.replace(still + ".tmp", still)
        entries[n]["still_sha256"] = _sha256_file(still)
        _write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)
        print("panel %d -> %s (critic: a better attempt of the Qwen still)" % (n, still))

    jobs = [{"n": n, "seed": args.image_seed, "prompt": prompts[n], "source": None, "sources": [],
             "stage_path": os.path.join(files["work"], "panel_%02d.pending.png" % n),
             "output_path": os.path.join(files["work"], "panel_%02d.png" % n)} for n in todo]
    try:
        qe.wait_for_memory(qe.memory_floor(model_id, 0), label, tag="ltx-movie")
        if getattr(args, "critic", False):
            ic = _image_critic()
            rounds = ic.DEFAULT_ROUNDS if args.critic_rounds is None else args.critic_rounds
            results, failure = ic.edit_with_critic(qe, model_id, loras, jobs, width, height, QWEN_STILLS_SKILL,
                                                   files["work"], rounds=rounds, total=total, on_result=on_result,
                                                   on_verdict=on_verdict, on_best=on_best, noun="panel",
                                                   tag="ltx-movie")
        else:
            results, failure = qe.run_jobs(model_id, loras, jobs, width, height, QWEN_STILLS_SKILL, files["work"],
                                           on_result=on_result, noun="panel")
    except qe.Unavailable as e:
        results, failure = None, str(e)
    status = dict((r["n"], r["status"]) for r in results or [])
    ok = [n for n in todo if status.get(n) == "ok"]
    blocked = [n for n in todo if status.get(n) == "blocked"]
    failed = [n for n in todo if n not in ok and n not in blocked]
    if failed and failure is None:
        failure = "%s reported no result for panels %s" % (label, _panel_list(failed))
    if failed:
        for n in failed:
            entries[n] = record_entry(n, "failed", None, failure)
        _write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)
    if failure is not None:
        print("Error: the Qwen stills failed: %s (kept: %s; rendered on the next run: %s)"
              % (failure, _panel_list(sorted(plan["reuse"] + ok)) or "none", _panel_list(sorted(failed + blocked))),
              file=sys.stderr)
    if blocked:
        print("Error: the content screen blocked the Qwen still (%s) for panels %s of story %s; the movie stops here "
              "rather than use an unscreened still or switch to Z-Image. Change those panels' Image: lines in %s, "
              "then rerun: every other panel's recorded still is reused"
              % (label, _panel_list(blocked), args.story_id, paths["story_md"]), file=sys.stderr)
    if failure is not None or blocked:
        return 1
    print("qwen stills: %d panel stills written" % len(ok))
    return 0
````

- [ ] **Step 7: `bin/ltx-movie`: the dry run.** 3 Edits, in this order.

m. Edit `qwen-agent-workspace/bin/ltx-movie` (_print_shots_stills_plan prints the guard's moves; at :4554-4555 before this edit). Old:

````python
    cast-reference panels, cast refs spec CR12) are left out of every group."""
    story_md = _story_paths(args.story_id)["story_md"]
````

New:

````python
    cast-reference panels, cast refs spec CR12) are left out of every group."""
    _qwen_stills_move_aside(args, dry_run=True)   # Qwen stills QS7
    story_md = _story_paths(args.story_id)["story_md"]
````

n. Edit `qwen-agent-workspace/bin/ltx-movie` (_print_qwen_stills_plan, after _print_shots_seed_plan; at :4603-4607 before this edit). Old:

````python
    print("Panels to edit: %s; reused: %s"
          % (_panel_list(plan["todo"]) or "none", _panel_list(plan["reuse"]) or "none"))


def _print_seed_context_plan(args):
````

New:

````python
    print("Panels to edit: %s; reused: %s"
          % (_panel_list(plan["todo"]) or "none", _panel_list(plan["reuse"]) or "none"))


def _print_qwen_stills_plan(args):
    """Phase 2's dry-run lines with --qwen-stills-model (Qwen stills spec 2.5.7). Reads; never writes."""
    qe = _qwen_edit()
    paths = _story_paths(args.story_id)
    model_id, loras = args.qwen_stills["qwen_model"], args.qwen_stills["loras"]
    print("Would render every panel's still with %s at %s, seed %d, in one Qwen child: text to image with no "
          "reference picture, each panel from its own Image: text (and the Style: text) in story.md, screened with "
          "content safety (skill %s), written to %s and recorded in %s. Z-Image and its stills LoRAs are not used. "
          "A blocked or failed panel stops the run after the batch; a rerun reuses every recorded still."
          % (qe.generator_text(model_id, loras), "%dx%d" % _still_size(args), args.image_seed, QWEN_STILLS_SKILL,
             os.path.join(paths["images_dir"], "panel_NN.png"), _qwen_stills_paths(paths["story_dir"])["record"]))
    if args.force_story or not os.path.exists(paths["story_md"]):
        print("Panels: decided at Phase 2, from story.md after Phase 1")
        return
    error, plan = _qwen_stills_plan(args, qe)
    if error is not None:
        print("Panels: Phase 2 would stop: %s" % error)
        return
    print("Panels to render: %s; reused: %s"
          % (_panel_list(plan["todo"]) or "none", _panel_list(plan["reuse"]) or "none"))


def _print_seed_context_plan(args):
````

o. Edit `qwen-agent-workspace/bin/ltx-movie` (the dry run's Phase 2 branch; at :4872-4875 before this edit). Old:

````python
        else:
            _print_shots_seed_plan(args)
        print()
    elif args.no_stills:
````

New:

````python
        else:
            _print_shots_seed_plan(args)
        print()
    elif getattr(args, "shots", False) and getattr(args, "qwen_stills", None):
        print("--- Phase 2: stills ---")
        _print_qwen_stills_plan(args)
        print()
    elif args.no_stills:
````

- [ ] **Step 8: The `CRITIC_NEEDS` pin (spec 6.3 C1).** 1 Edit.

q. Edit `qwen-agent-workspace/tests/test_ltx_movie_shots_seed.py` (CRITIC_NEEDS, spec 6.3 C1; at :746-747 before this edit). Old:

````python
CRITIC_NEEDS = ("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID: the image critic "
                "judges the shots seed edits only\n")
````

New:

````python
CRITIC_NEEDS = ("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with "
                "--qwen-stills-model ID: the image critic judges Qwen stills only\n")
````

- [ ] **Step 9: Run the tests and see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py 2>&1 | tail -1 && /usr/bin/python3 -m py_compile bin/ltx-movie tests/test_ltx_movie_qwen_stills.py && echo py39 ok && ls -l bin/ltx-movie | cut -c1-10`

Expected: `17 passed, ... in ...`; `py39 ok`; `-rwxr-xr-x`.

- [ ] **Step 10: Verify Task 1.** About 25 seconds.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_shots_zimage.py tests/test_ltx_movie_cast_refs.py tests/test_shots_mode.py tests/test_ltx_movie_seed_outpaint.py tests/test_ltx_movie_seed_context.py tests/test_ltx_movie_seed_context_frame.py tests/test_ltx_movie_extra_refs.py tests/test_ltx_movie_seed_edit.py tests/test_ltx_movie_offline.py tests/test_image_critic.py tests/test_dialogue.py tests/test_movie_ui_builder.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 tests/test_ltx_movie_offline.py 2>/dev/null | tail -1
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git status --short -- .
```

Expected: `FAILED tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` (by design: `bin/ltx-movie` changed; Task 2 re-pins it) and `1 failed, 368 passed, 1 skipped, ... in ...` (CRT17, XRT17 and the rest of those files pass unedited, R6); `OK 347/347`; ` M bin/ltx-movie`, ` M tests/test_ltx_movie_shots_seed.py`, `?? tests/test_ltx_movie_qwen_stills.py`. Any other failure is a stop-and-report.

- [ ] **Step 11: Commit C1.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git add bin/ltx-movie tests/test_ltx_movie_qwen_stills.py tests/test_ltx_movie_shots_seed.py && git diff --cached --name-only | wc -l && git commit -m "bin/ltx-movie: --qwen-stills-model renders shots stills without a seed with Qwen-Image-2.1, text to image (qwen stills QS1-QS8)" -m "tests/test_ltx_movie_shots_seed.py: CRITIC_NEEDS carries the relaxed --critic refusal text." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `3`, one commit, and its full 40-hex sha (Task 2 reads it with `git log -1 --format=%H -- bin/ltx-movie`).

---

### Task 2: re-pin `test_mut26` to C1 (commit C2, test-only; spec 6.3 C2; R2)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py`: `test_mut26`'s comment chain and `BASELINE` (`BASELINE = "c5c48aee89d2752098a81aa0b28a2d183765f08e"`).
- Nothing else. C2 comes immediately after C1, with no commit between them.

**Interfaces:**
- Consumes (Task 1): the C1 commit, the last commit touching `bin/ltx-movie`.
- Produces: `BASELINE = "<C1 full sha>"`. From here on every commit keeps `test_mut26` green; a later commit that changes `bin/ltx-movie` needs its own BASELINE commit right after it (Global Constraints).

- [ ] **Step 1: Check that `HEAD` is C1.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l && git log -1 --format=%H -- bin/ltx-movie`

Expected: the C1 sha followed by `bin/ltx-movie: --qwen-stills-model renders shots stills without a seed with Qwen-Image-2.1, text to image (qwen stills QS1-QS8)`; `0`; the C1 sha again. Anything else: stop.

- [ ] **Step 2: Run `test_mut26` to see it fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1`

Expected: `1 failed, 11 deselected in ...`.

- [ ] **Step 3: Write C1's sha into the pin.** The sha is known only now, so this step runs a script instead of the Edit tool. It replaces exactly two texts, each of which must occur once: the line `    BASELINE = "c5c48aee89d2752098a81aa0b28a2d183765f08e"` becomes `    BASELINE = "<C1 sha>"`, and the chain's end `c5c48aee89d2752098a81aa0b28a2d183765f08e (seed outpaint hooks).` becomes `c5c48aee89d2752098a81aa0b28a2d183765f08e (seed outpaint hooks), then to <C1 sha> (qwen stills hooks).`

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 - "$(git log -1 --format=%H -- bin/ltx-movie)" <<'EOF'
import sys
sha = sys.argv[1]
assert len(sha) == 40
path = "tests/test_movie_ui_builder.py"
with open(path, encoding="utf-8") as f:
    text = f.read()
old_base = '    BASELINE = "c5c48aee89d2752098a81aa0b28a2d183765f08e"\n'
old_chain = "c5c48aee89d2752098a81aa0b28a2d183765f08e (seed outpaint hooks).\n"
assert text.count(old_base) == 1 and text.count(old_chain) == 1
text = text.replace(old_base, '    BASELINE = "%s"\n' % sha)
text = text.replace(old_chain, "c5c48aee89d2752098a81aa0b28a2d183765f08e (seed outpaint hooks), then to %s "
                               "(qwen stills hooks).\n" % sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("BASELINE ->", sha)
EOF
git diff --stat
```

Expected: `BASELINE -> <C1 sha>`; ` qwen-agent-workspace/tests/test_movie_ui_builder.py | 4 ++--` and `1 file changed, 2 insertions(+), 2 deletions(-)`.

- [ ] **Step 4: Run the builder tests.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py 2>&1 | tail -1`

Expected: `12 passed in ...`.

- [ ] **Step 5: Commit C2.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git add tests/test_movie_ui_builder.py && git diff --cached --name-only && git commit -m "tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the qwen-stills hooks commit" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_builder.py` only, then one commit.

- [ ] **Step 6: Verify at C2: the full suite.** About 21 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../qs2-baseline/full-c2.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../qs2-baseline/full-c2-failures.txt; tail -1 ../../qs2-baseline/full-c2.log; comm -13 ../../qs2-baseline/full-base-failures.txt ../../qs2-baseline/full-c2-failures.txt
```

Expected: `F failed, P+17 passed, K skipped, ... in ...` with F, P, K the counts of Step 0.2 (Task 1 adds 17 passing tests; R19: the controller replaces this line with the measured one), then **nothing** from `comm`. A `comm` line in a file no task touches: rerun that file three times; green each time is a flake, to be reported and not fixed; red is a stop-and-report.

---

### Task 3: the movie UI (commit C3; spec 2.7-2.10, 6.2, 6.3 C3; QST15-QST24; Review Focus 2, 3, 4b and 5; R3, R4, R7, R9-R11)

**Files:**
- Create `qwen-agent-workspace/tests/test_movie_ui_qwen_stills.py`.
- Modify `qwen-agent-workspace/movie_ui_lib.py`: `DEFAULT_FIELDS`, `FIELD_FLAGS`, `build_argv`'s `--shots` branch, `QWEN_STILLS_MODELS` and `_rule_qwen_stills` (after `_rule_seed_edit`), `_rule_critic`, rule 8's chain, the 12h call.
- Modify `qwen-agent-workspace/movie_ui_server.py`: `_fields_body`'s tail, `_h_job_create`'s probes.
- Modify `qwen-agent-workspace/movie_ui_batch.py` (pinned by `test_cl_t34`): `GROUPS`, `FIELD_LEVELS`, `COPY_FILES["render"]`, `merge`'s post-loop rules.
- Modify `qwen-agent-workspace/static/movie-ui/index.html` (after the stills engine line) and `qwen-agent-workspace/static/movie-ui/app.js` (`S`, the picker mounts, `ZIMAGE_SEED_NOTE`'s neighbours, `composeEngineUpdate`, `composeFields`, `updateComposeButtons`, `fillCompose`, `setupCompose`, `qwenPicker`).
- Modify the help fixture `qwen-agent-workspace/tests/fixtures/movie_ui/ltx-movie-help-current.txt` (before `--extra-ref`).
- Modify the table pins (R3): `tests/test_location_ui.py`, `tests/test_movie_ui_extra_refs.py`, `tests/test_movie_ui_qwen_edit.py`, `tests/test_movie_ui_shots_seed.py`, `tests/test_movie_ui_batch.py`, `tests/test_movie_ui_builder.py`, `tests/test_movie_ui_http.py`, `tests/test_movie_ui_critic.py`, `tests/test_movie_ui_shots_zimage.py`.
- Pinned file touched: `movie_ui_batch.py` (`test_cl_t34` fails by design at C3; Task 4 re-pins it). No `PIPELINE_FILES` member: `test_mut26` stays green.

**Interfaces:**
- Consumes (Task 1): the flags `--qwen-stills-model` / `--qwen-stills-lora` in the workspace's `bin/ltx-movie --help` (QST23 reads the real help); `QWEN_STILLS_MODELS` (mirrored); `_phase2_qwen_stills(args)` and `test_ltx_movie_qwen_stills._qs_args` (Review Focus 5).
- Consumes (existing): `lib.compose_fields`, `lib.validate_fields(fields, ws_real, state)`, `lib.build_argv(fields, ws_real, state, py=sys.executable)`, `lib.qwen_edit_flags(model_flag, lora_flag, model_id, loras)`, `lib.SEED_EDIT_ID_RE`, `lib._is_number`, `lib.parse_help_flags`, `lib.supported_map`, `lib.help_flags`, `lib.job_phases`; `seedgen.qwen_selection(model_id, loras, model_key, loras_key) -> (model_id, loras, error)`; `srv.edit_availability(real, model_id, loras) -> str | None` (subprocess probe through `lib.seed_edit_check`); `batch.merge(last_fields, variant, story_id, fork_id, ws_real) -> (orig, fork, warnings)`, `batch.classify(orig, fork, story_id, ws_real, state, has_story) -> (level, diff, warnings)`, `batch.copy_plan(sdir, level)`; the page's `$`, `show`, `qwenPicker(prefix, asIs)` (`p.select`, `p.update`, `p.selection`, `p.reason`, `p.listen`); the tests' `mt.fields`, `mt.api`, `mt.FIXTURES`, `test_movie_ui_shots_seed.v1_env`, `_errors`, `UP`; `test_movie_ui_qwen_edit.env`, `_compose`, `_job`, `_probe`, `_upload`, `_function`, `_clean_env`; `test_movie_ui_shots_zimage.FAKE_DOM`, `_compose_page_code`, `_node`, `_page`.
- Produces:
  - `lib.DEFAULT_FIELDS["qwen_stills_model"] = None`, `["qwen_stills_loras"] = None` (right after `stills_loras`); `("qwen_stills", ("--qwen-stills-model", "--qwen-stills-lora"))` right after `stills_loras` in `lib.FIELD_FLAGS`; `lib.QWEN_STILLS_MODELS`; `lib._rule_qwen_stills(fields) -> [str]` (V1 rule 12h).
  - `batch.FIELD_LEVELS` with both keys at `"stills"`; both keys at the end of `batch.GROUPS[1]`; `batch.COPY_FILES["render"]` with `"qwen_stills.json"` right after `"seed_edits.json"` (Task 4's `test_cl_t34` literals).
  - Page ids `c-st-qwen-box` .. `c-st-reason`; JS `STILLS_PICKER`, `QWEN_STILLS_OPTION`, `QWEN_STILLS_NOTE`, `S.composeStillsEngine`; `composeFields(...).qwen_stills_model` / `.qwen_stills_loras`.

- [ ] **Step 1: Write the failing tests.**

Create `qwen-agent-workspace/tests/test_movie_ui_qwen_stills.py` with exactly this content:

````python
"""Tests for the Qwen stills of shots mode without a seed image, movie-ui side
(docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QST15-QST24): the Compose fields, flag and argv,
V1 rules 8, 12f and 12h, the server's 400 and 409, the batch levels, group, merge and copy list, and the page's
Qwen-Image-2.1 stills engine.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_stills.py

No test loads a model, renders, dispatches a job or contacts a server other than the in-test 127.0.0.1 one; the
page tests evaluate app.js code with node when it is installed. Stdlib, PIL and pytest.
"""

import json
import os
import re
import shutil
import subprocess

import pytest

import movie_ui_testutil as mt
import movie_ui_batch as batch
import movie_ui_lib as lib
import movie_ui_seedgen as seedgen
import test_ltx_movie_qwen_stills as lqs
import test_ltx_movie_shots_seed as sse
import test_movie_ui_shots_seed as uss
from test_movie_ui_shots_seed import v1_env  # noqa: F401
from test_movie_ui_qwen_edit import _clean_env, _compose, _function, _job, _probe, _upload, env  # noqa: F401
from test_movie_ui_shots_zimage import FAKE_DOM, _compose_page_code, _node, _page

WS = mt.WS
UNC = [{"id": "uncensored", "scale": 1.0}]
QS = dict(mode="shots", qwen_stills_model="qwen21-q4", qwen_stills_loras=[{"id": "uncensored", "scale": 1.0}])
RULE_8 = ("stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 picture made from its "
          "Image: text")
RULE_12F = ("the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode with a "
            "Qwen stills model")
QWEN21_ONLY = ("qwen stills model must be qwen21-q4, qwen21-q8 or qwen21-bf16: Qwen-Image-Edit-2511 cannot make a "
               "still from text alone")
NO_SEED = ("a qwen stills model cannot be combined with a seed image: with a seed, the seed edit model chooses the "
           "stills engine")
STILLS = [{"id": None, "path": "/a.safetensors", "strength": 1, "kind": None}]
BOX = ('    <div id="c-st-qwen-box" class="wide" hidden>\n'
       '      <label>Every panel\'s still with <select id="c-st-qwen-model"></select></label>\n'
       '      <span id="c-st-steps" class="muted"></span>\n'
       '      <div id="c-st-loras" class="se-loras"></div>\n'
       '      <p id="c-st-qwen-note" class="muted"></p>\n')
LISTED = '      const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });\n'
LISTENER = ('    $("#c-engine").addEventListener("change", function () {\n'
            '      // Qwen stills spec 2.8: the choice of a shots movie without a seed is kept apart from the seeded one.\n'
            '      const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;\n'
            '      if ($("#c-mode").value === "shots" && !seeded) { S.composeStillsEngine = $("#c-engine").value; }\n'
            '      else { S.composeEngine = $("#c-engine").value; }\n'
            '    });\n')
FILL_LINE = ('    S.composeStillsEngine = f.mode === "shots" && !f.seed_upload && f.qwen_stills_model ? "qwen" : "zimage";'
             '   // Qwen stills spec 2.8\n')
QWEN_NOTE = ("Every panel's still is a Qwen-Image-2.1 picture made from its own Image: text, with no reference picture; "
             "Z-Image and its stills LoRAs are not used. Pick the model and LoRAs below.")


# --- QST15 (2.7): fields, flag, argv -----------------------------------------------------------------------------

def test_qst15_fields_flag_and_argv(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]
    keys = list(lib.DEFAULT_FIELDS)
    assert lib.DEFAULT_FIELDS["qwen_stills_model"] is None and lib.DEFAULT_FIELDS["qwen_stills_loras"] is None
    assert keys[keys.index("stills_loras") + 1:keys.index("stills_loras") + 3] == ["qwen_stills_model",
                                                                                  "qwen_stills_loras"]
    flags = [k for k, _f in lib.FIELD_FLAGS]
    assert dict(lib.FIELD_FLAGS)["qwen_stills"] == ("--qwen-stills-model", "--qwen-stills-lora")
    assert flags[flags.index("stills_loras") + 1] == "qwen_stills"
    assert lib.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")
    f = mt.fields(ws, action="movie", **QS)
    argv = lib.build_argv(f, ws, state)
    assert argv[argv.index("--shots"):][:5] == ["--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora",
                                                "uncensored=1.0"]
    critic = lib.build_argv(dict(f, critic=True), ws, state)
    assert critic[critic.index("--shots") + 5] == "--critic" and critic.count("--critic") == 1
    assert [a for a in critic if a != "--critic"] == argv
    seeded = lib.build_argv(dict(f, seed_upload=uss.UP), ws, state)
    assert "--qwen-stills-model" not in seeded and "--qwen-stills-lora" not in seeded
    plain = dict(f, qwen_stills_model=None, qwen_stills_loras=None)
    old = dict((k, v) for k, v in plain.items() if k not in ("qwen_stills_model", "qwen_stills_loras"))
    assert lib.build_argv(plain, ws, state) == lib.build_argv(old, ws, state)
    assert "--qwen-stills-model" not in lib.build_argv(plain, ws, state)
    assert lib.job_phases("movie", f) == ["1", "1b", "2", "3", "4"]


# --- QST16 (2.7.5): V1 rules 8, 12f and 12h (12d and 12e unchanged) --------------------------------------------

def test_qst16_v1(v1_env):
    assert uss._errors(v1_env, **QS) == []
    assert uss._errors(v1_env, critic=True, **QS) == []
    assert uss._errors(v1_env, stills_loras=STILLS, **QS) == [RULE_8]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model="qwen2511-q4", qwen_stills_loras=None)) == [QWEN21_ONLY]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model="Bad ID")) == ["qwen stills model must be a Qwen model ID"]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_loras=[{"id": "uncensored"}])) == [
        "qwen stills LoRAs must be a list of at most 4 {id, scale} items"]
    assert uss._errors(v1_env, **dict(QS, qwen_stills_model=None)) == ["qwen stills LoRAs need a qwen stills model"]
    assert uss._errors(v1_env, **dict(QS, mode="chained")) == ["a qwen stills model needs shots mode"]
    assert uss._errors(v1_env, critic=True, **dict(QS, mode="chained")) == [RULE_12F,
                                                                             "a qwen stills model needs shots mode"]
    assert uss._errors(v1_env, seed_upload=uss.UP, seed_edit_model="qwen21-q4", **QS) == [NO_SEED]
    assert uss._errors(v1_env, extra_refs=[{"upload_id": uss.UP, "caption": None}], no_low_ram=True, **QS) == [
        "extra references need a seed image and a Qwen seed edit model (not as-is)"]
    assert uss._errors(v1_env, mode="shots", critic=True) == [RULE_12F]
    assert uss._errors(v1_env, seed_upload=uss.UP, mode="chained", seed_edit_model="qwen21-q4", critic=True) == [
        RULE_12F]
    assert uss._errors(v1_env, seed_edit_model="qwen21-q4") == ["a seed edit model needs a seed image"]
    assert uss._errors(v1_env, mode="shots", stills_loras=STILLS) == []


# --- QST17, QST24 (2.9): the server's 400 and 409, and the stored fields ---------------------------------------

def test_qst17_the_server(env):
    s, ws, state, probes = env["srv"], env["ws"], env["state"], env["probes"]
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs1", **QS))
    assert status == 201, payload
    job = _job(state, payload)
    i = job["argv"].index("--shots")
    assert job["argv"][i:i + 5] == ["--shots", "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora",
                                    "uncensored=1.0"]
    assert probes["calls"] == [ws]
    assert (job["fields"]["qwen_stills_model"], job["fields"]["qwen_stills_loras"]) == ("qwen21-q4", UNC)
    restored = lib.compose_fields(job["fields"])
    assert (restored["qwen_stills_model"], restored["qwen_stills_loras"]) == ("qwen21-q4", UNC)
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs2",
                                                                       **dict(QS, qwen_stills_model="nope")))
    assert (status, payload) == (400, {"error": "unknown qwen_stills_model nope"})
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(
        ws, None, story_id="qs3", **dict(QS, qwen_stills_loras=[{"id": "nope", "scale": 1}])))
    assert (status, payload) == (400, {"error": "unknown LoRA nope"})
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(
        ws, None, story_id="qs4", **dict(QS, qwen_stills_model="qwen2511-q4", qwen_stills_loras=[])))
    assert status == 409 and [c for c in payload["checks"] if c["status"] == "fail" and QWEN21_ONLY in c["detail"]]
    probes["answer"] = (_probe(models={"qwen21-q4": {"ok": False, "reason": "not installed"}}), None)
    jobs = len(lib.list_job_ids(state))
    status, _h, payload = mt.api(s, "POST", "/api/jobs", body=_compose(ws, None, story_id="qs5", **QS))
    assert (status, payload["error"]) == (409, "Qwen-Image-2.1 q4 is unavailable: not installed")
    assert len(lib.list_job_ids(state)) == jobs and len(probes["calls"]) == 2
    status, _h, payload = mt.api(s, "POST", "/api/preview", body=_compose(ws, None, story_id="qs6", **QS))
    assert status == 200 and "--shots --qwen-stills-model qwen21-q4 --qwen-stills-lora uncensored=1.0" in payload[
        "command"]
    seeds = [{"name": "alpha.png", "upload_id": _upload(s, mt.PNG + b"a")},
             {"name": "beta.png", "upload_id": _upload(s, mt.PNG + b"b")}]
    folder = dict(mt.fields(ws, story_id="", action="movie", mode="shots", seed_edit_model=None,
                            qwen_stills_model="qwen21-q4"), seeds=seeds, preview=False)
    status, _h, payload = mt.api(s, "POST", "/api/jobs/seed-folder", body=folder)
    assert status == 409, payload
    assert [r["status"] for r in payload["seeds"]] == ["refused", "refused"]
    assert all(NO_SEED in r["reason"] for r in payload["seeds"])
    assert len(lib.list_job_ids(state)) == jobs and len(probes["calls"]) == 2


# --- QST18 (2.10): batch levels, group, merge and copy list ----------------------------------------------------

def test_qst18_batch(v1_env):
    state = v1_env["state"]
    assert batch.FIELD_LEVELS["qwen_stills_model"] == batch.FIELD_LEVELS["qwen_stills_loras"] == "stills"
    group = [g for g in batch.GROUPS if "seed_upload" in g][0]
    assert "qwen_stills_model" in group and "qwen_stills_loras" in group
    render = batch.COPY_FILES["render"]
    assert render.index("qwen_stills.json") == render.index("seed_edits.json") + 1
    assert "qwen_stills.json" not in batch.COPY_FILES["stills"]
    orig = mt.fields(WS, action="movie", critic=True, **QS)

    def fork_of(settings):
        return batch.merge(orig, {"settings": settings, "prompt": {}}, "s1", None, WS)[1]

    def picked(fork):
        return fork["qwen_stills_model"], fork["qwen_stills_loras"], fork["critic"]

    fork = fork_of({"width": 768, "height": 512})
    assert picked(fork) == ("qwen21-q4", UNC, True) and (fork["width"], fork["height"]) == (768, 512)
    assert picked(fork_of({"mode": "chained"})) == (None, None, False)
    fork = fork_of({"seed_upload": uss.UP})
    assert (fork["qwen_stills_model"], fork["qwen_stills_loras"], fork["seed_upload"]) == (None, None, uss.UP)
    assert picked(fork_of({"critic": False})) == ("qwen21-q4", UNC, False)
    assert picked(fork_of({"panels": 12})) == ("qwen21-q4", UNC, True)
    assert picked(fork_of({"width": 768, "height": 512, "critic": True})) == ("qwen21-q4", UNC, True)
    for settings in ({"width": 768, "height": 512, "mode": "chained"}, {"width": 768, "height": 512, "critic": False},
                     {"width": 768, "height": 512, "critic": True}):
        assert fork_of(settings) == fork_of(dict(reversed(list(settings.items())))), settings
    level, diff, _w = batch.classify(orig, dict(orig, qwen_stills_loras=[]), "s1", WS, state, True)
    assert level == "stills" and [d["key"] for d in diff] == ["qwen_stills_loras"]
    level, diff, _w = batch.classify(orig, dict(orig, qwen_stills_model="qwen21-q8"), "s1", WS, state, True)
    assert level == "stills" and [d["key"] for d in diff] == ["qwen_stills_model"]


# --- QST19 (2.8): the static page --------------------------------------------------------------------------------

def test_qst19_the_static_page():
    html, js = _page()
    for element in ("c-st-qwen-box", "c-st-qwen-model", "c-st-steps", "c-st-loras", "c-st-qwen-note", "c-st-note",
                    "c-st-critic-box", "c-st-critic", "c-st-reason"):
        assert html.count('id="%s"' % element) == 1, element
    assert html.index('id="c-engine-note"') < html.index('id="c-st-qwen-box"') < html.index(
        '<label data-field="model">')
    assert html.count(BOX) == 1 and html.count('<label id="c-st-critic-box" hidden>') == 1
    tag = re.search(r'<div id="c-st-qwen-box"[^>]*>', html).group(0)
    assert tag == '<div id="c-st-qwen-box" class="wide" hidden>' and "data-field" not in tag
    for text in ('const STILLS_PICKER = qwenPicker("c-st", false);', 'STILLS_PICKER.family = "qwen21";',
                 'const p = {state: null, key: "", wanted: null, family: null};', LISTED, "const QWEN_STILLS_OPTION = ",
                 'composeStillsEngine: "zimage", ', FILL_LINE, LISTENER, "STILLS_PICKER.listen("):
        assert js.count(text) == 1, text
    assert "registry.models.map(" not in js and "registry.models.filter(function (m) { return enabled(" not in js
    assert js.count('$("#c-critic").checked') == 2
    assert "STILLS_PICKER.selection()" in _function(js, "  function composeFields(action) {")
    assert 'show($("#c-st-qwen-box"), qwenStillsOn);' in _function(js, "  function updateComposeButtons() {")
    assert FILL_LINE in _function(js, "  function fillCompose(fields) {")
    assert LISTENER in _function(js, "  function setupCompose() {")
    for name, text in (("index.html", html), ("app.js", js)):
        for pattern in (r"https?://", r"\son[a-z]+=", r"style=", r"\bconfirm\(", r"innerHTML", r"\balert\(",
                        r"\bprompt\(", r"\beval\(", r"new Function"):
            assert not re.search(pattern, text), (name, pattern)
    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", os.path.join(mt.WS, "static", "movie-ui", "app.js")],
                              capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, proc.stderr


# --- QST20 (2.8.2 steps 3-5): the engine cell and the picker's family filter, in node ---------------------------

def _engine_code():
    js = _page()[1]
    update = _function(js, "  function composeEngineUpdate(mode) {")
    start = js.index("  const ZIMAGE_SEED_NOTE = ")
    return js[start:js.index(update) + len(update)]


def test_qst20_the_engine_cell_and_the_family_filter():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = FAKE_DOM + _engine_code() + (
        'S.options = {supported: {qwen_stills: true}};\n'
        'const out = [run("shots", false, null, false, "zimage")];\n'
        'S.composeStillsEngine = "qwen";\n'
        'out.push(run("shots", false, null, false, "zimage").concat([E["#c-engine-note"].textContent === '
        'QWEN_STILLS_NOTE]));\n'
        'out.push(run("shots", true, "u.png", false, "qwen"));\n'
        'S.options = {supported: {qwen_stills: false}};\n'
        'out.push(run("shots", false, null, false, "zimage"));\n'
        'console.log(JSON.stringify([out, QWEN_STILLS_NOTE]));')
    assert _node(script) == [[["zimage", False, ["zimage", "qwen"], False],
                              ["qwen", False, ["zimage", "qwen"], False, True],
                              ["qwen", False, ["qwen", "zimage"], False],
                              ["zimage", True, ["zimage"], False]], QWEN_NOTE]
    js = _page()[1]
    picker = _function(js, "  function qwenPicker(prefix, asIs) {")
    for text in (".concat(listed.map(", "const first = listed.filter(", "const parts = listed.filter("):
        assert text in picker, text
    assert picker.count(LISTED) == 1
    models = json.dumps([{"id": m["id"], "family": m["family"]} for m in seedgen.QWEN_MODELS])
    script = ('function ids(F) {\n  const registry = {models: %s};\n  const p = {family: F};\n%s'
              '  return listed.map(function (m) { return m.id; });\n}\n'
              'console.log(JSON.stringify([ids("qwen21"), ids(null)]));' % (models, LISTED))
    assert _node(script) == [["qwen21-q4", "qwen21-q8", "qwen21-bf16"], list(seedgen.QWEN_MODEL_IDS)]


# --- QST21 (2.8.2 steps 6, 8): composeFields and fillCompose, in node -------------------------------------------

STILLS_FAKE = ('function composeSeedEditActive() {\n'
               '  return ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;\n'
               '}\n'
               'const SELECTED = [];\n'
               'const STILLS_PICKER = {selection: function () { return {model: "qwen21-q8", loras: [{id: "uncensored", '
               'scale: 1}]}; },\n'
               '  select: function (model, loras) { SELECTED.push([model, loras]); }};\n'
               'S.options = {supported: {qwen_stills: true}};\n'
               'function cell(mode, radio, upload, engine, ticked) {\n'
               '  $("#c-mode").value = mode;\n'
               '  $("#c-res-seed").checked = radio === "seed";\n'
               '  $("#c-res-folder").checked = radio === "folder";\n'
               '  $("#c-res-size").checked = radio === "size";\n'
               '  S.seedUpload = upload;\n'
               '  S.composeStillsEngine = engine;\n'
               '  $("#c-critic").checked = false;\n'
               '  $("#c-st-critic").checked = ticked;\n'
               '  const out = composeFields("movie");\n'
               '  return [out.qwen_stills_model, out.qwen_stills_loras, out.critic];\n'
               '}\n')


def test_qst21_compose_fields_and_fill_compose():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'const out = [cell("shots", "size", null, "qwen", true), cell("shots", "size", null, "zimage", true),\n'
        '  cell("chained", "size", null, "qwen", true), cell("shots", "seed", "u.png", "qwen", true),\n'
        '  cell("shots", "folder", null, "qwen", true), cell("shots", "size", null, "qwen", false)];\n'
        'fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", qwen_stills_loras: [],\n'
        '  critic: true});\n'
        'const filled = [S.composeStillsEngine, SELECTED.slice(), $("#c-st-critic").checked];\n'
        'fillCompose({mode: "shots", seed_upload: "u"});\n'
        'console.log(JSON.stringify([out, filled, S.composeStillsEngine, SELECTED.length]));')
    assert _node(script) == [[["qwen21-q8", [{"id": "uncensored", "scale": 1}], True], [None, None, False],
                              [None, None, False], [None, None, False], [None, None, False],
                              ["qwen21-q8", [{"id": "uncensored", "scale": 1}], False]],
                             ["qwen", [["qwen21-q4", []]], True], "zimage", 1]


# --- QST22 (2.9.2): the server never imports pipeline modules ---------------------------------------------------

def test_qst22_the_server_never_imports_pipeline_modules():
    for rel in ("movie_ui_server.py", "movie_ui_lib.py", "movie_ui_batch.py", "movie_ui_seedgen.py",
                "movie_ui_seedfolder.py"):
        with open(os.path.join(WS, rel), encoding="utf-8") as f:
            source = f.read()
        assert not re.search(r"^\s*(?:import|from)\s+(?:qwen_edit|image_critic)\b", source, re.M), rel
        for text in ("image_critic", "SourceFileLoader", "load_module(", "ltx-story-images"):
            assert text not in source, (rel, text)


# --- QST23: the help fixture -------------------------------------------------------------------------------------

def test_qst23_the_help_fixture():
    with open(os.path.join(mt.FIXTURES, "ltx-movie-help-current.txt"), encoding="utf-8") as f:
        flags = lib.parse_help_flags(f.read())
    assert flags >= {"--qwen-stills-model", "--qwen-stills-lora"}
    assert lib.supported_map(flags)["qwen_stills"] is True
    assert lib.supported_map(flags - {"--qwen-stills-lora"})["qwen_stills"] is False
    real, error = lib.help_flags(mt.WS)
    assert error is None and real >= {"--qwen-stills-model", "--qwen-stills-lora"}


# --- Review Focus 2: a Qwen stills job restored on a workspace whose bin/ltx-movie lacks the flag ------------

def test_qs_review_focus_2_a_restored_job_without_the_flag_sends_nothing():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", qwen_stills_loras: [],\n'
        '  critic: true});\n'
        'S.options = {supported: {qwen_stills: false}};\n'
        'const off = composeFields("movie");\n'
        'S.options = {supported: {qwen_stills: true, critic: false}};\n'
        'const noCritic = composeFields("movie");\n'
        'console.log(JSON.stringify([S.composeStillsEngine, off.qwen_stills_model, off.qwen_stills_loras, off.critic,\n'
        '  noCritic.qwen_stills_model, noCritic.critic]));')
    assert _node(script) == ["qwen", None, None, False, "qwen21-q8", False]


# --- Review Focus 3: the engine choice survives switching between the seeded and the unseeded cell -----------

LISTENER_DOM = (
    'function makeSelect() {\n'
    '  const s = {options: [], value: "", disabled: false};\n'
    '  Object.defineProperty(s, "textContent", {set: function () { s.options = []; }, get: function () { return ""; }});\n'
    '  s.appendChild = function (o) { s.options.push(o); };\n'
    '  s.addEventListener = function (type, f) { s.listener = f; };\n'
    '  return s;\n'
    '}\n'
    'const E = {"#c-res-seed": {checked: false}, "#c-res-folder": {checked: false}, "#c-engine": makeSelect(),\n'
    '  "#c-engine-note": {textContent: ""}, "#c-mode": {value: "shots"}};\n'
    'function $(selector) { return E[selector]; }\n'
    'const document = {createElement: function () { return {value: "", textContent: ""}; }};\n'
    'const S = {seedUpload: null, composeEngine: "qwen", composeStillsEngine: "zimage",\n'
    '  options: {supported: {qwen_stills: true}}};\n')


def test_qs_review_focus_3_the_engine_choice_survives_cell_switches():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = _page()[1]
    setup = _function(js, "  function setupCompose() {")
    script = LISTENER_DOM + _engine_code() + setup[setup.index(LISTENER):setup.index(LISTENER) + len(LISTENER)] + (
        'function cell(seeded) {\n'
        '  E["#c-res-seed"].checked = seeded;\n'
        '  S.seedUpload = seeded ? "u.png" : null;\n'
        '  return composeEngineUpdate("shots");\n'
        '}\n'
        'function choose(value) { E["#c-engine"].value = value; E["#c-engine"].listener(); }\n'
        'const out = [cell(false)];\n'
        'choose("qwen");\n'
        'out.push(cell(false), cell(true));\n'
        'choose("zimage");\n'
        'out.push(cell(true), cell(false), [S.composeEngine, S.composeStillsEngine]);\n'
        'console.log(JSON.stringify(out));')
    assert _node(script) == ["zimage", "qwen", "qwen", "zimage", "qwen", ["zimage", "qwen"]]


# --- Review Focus 4b: a Qwen stills model with the seed outpaint, in V1 ---------------------------------------

def test_qs_review_focus_4b_seed_outpaint_in_v1(v1_env):
    assert uss._errors(v1_env, seed_outpaint=True, **QS) == ["the seed outpaint needs a seed image"]
    assert uss._errors(v1_env, seed_upload=uss.UP, seed_edit_model="qwen21-q4", seed_outpaint=True, **QS) == [NO_SEED]
    fork = batch.merge(mt.fields(WS, **QS), {"settings": {"seed_outpaint": True}, "prompt": {}}, "s1", None, WS)[1]
    assert (fork["seed_outpaint"], fork["qwen_stills_model"]) == (False, "qwen21-q4")


# --- Review Focus 5: a render fork of a Qwen stills story reuses every still; a "New stills" fork renders all --

def test_qs_review_focus_5_batch_forks_of_a_qwen_stills_story(monkeypatch, tmp_path, capsys):
    tmp = str(tmp_path)
    monkeypatch.setenv("HOME", os.path.join(tmp, "home"))
    _clean_env(monkeypatch, tmp_path)
    fake = sse._FakeShotsQwenEdit()
    monkeypatch.setattr(sse.movie, "_qwen_edit", lambda: fake)
    monkeypatch.setattr(sse.movie, "_story_dir", lambda story_id: os.path.join(tmp, "stories", story_id))
    sdir = sse._write_story(tmp)
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp)) == 0
    for level, fork_id in (("render", "s1-b1-v1"), ("stills", "s1-b1-v2")):
        fork = os.path.join(tmp, "stories", fork_id)
        for rel, _n in batch.copy_plan(sdir, level):
            os.makedirs(os.path.dirname(os.path.join(fork, rel)), exist_ok=True)
            shutil.copy2(os.path.join(sdir, rel), os.path.join(fork, rel))
    assert "qwen_stills.json" in [rel for rel, _n in batch.copy_plan(sdir, "render")]
    capsys.readouterr()
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp, story_id="s1-b1-v1")) == 0
    assert len(fake.calls["run_jobs"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; "
        "nothing to render")
    assert sse.movie._phase2_qwen_stills(lqs._qs_args(tmp, story_id="s1-b1-v2")) == 0
    assert sse._jobs(fake) == [[1, 2, 3], [1, 2, 3]]
````

- [ ] **Step 2: Run the tests and see them fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_stills.py 2>&1 | tail -1`

Expected: `12 failed, 1 passed, ... in ...` (QST22 already holds before any change, as it should).

- [ ] **Step 3: `movie_ui_lib.py`.** 7 Edits, in this order.

a. Edit `qwen-agent-workspace/movie_ui_lib.py` (DEFAULT_FIELDS; at :963 before this edit). Old:

````python
    "video_loras": [], "stills_loras": [],
````

New:

````python
    "video_loras": [], "stills_loras": [],
    "qwen_stills_model": None, "qwen_stills_loras": None,
````

b. Edit `qwen-agent-workspace/movie_ui_lib.py` (FIELD_FLAGS; at :979 before this edit). Old:

````python
    ("video_loras", ("--lora",)), ("stills_loras", ("--stills-lora",)),
````

New:

````python
    ("video_loras", ("--lora",)), ("stills_loras", ("--stills-lora",)),
    ("qwen_stills", ("--qwen-stills-model", "--qwen-stills-lora")),
````

c. Edit `qwen-agent-workspace/movie_ui_lib.py` (build_argv's --shots; at :1070-1071 before this edit). Old:

````python
    if fields["mode"] == "shots":
        argv.append("--shots")
````

New:

````python
    if fields["mode"] == "shots":
        argv.append("--shots")
        if fields.get("qwen_stills_model") is not None and not fields["seed_upload"]:   # Qwen stills spec 2.7
            argv += qwen_edit_flags("--qwen-stills-model", "--qwen-stills-lora", fields["qwen_stills_model"],
                                    fields.get("qwen_stills_loras"))
            if fields.get("critic") is True:
                argv.append("--critic")
````

d. Edit `qwen-agent-workspace/movie_ui_lib.py` (QWEN_STILLS_MODELS and _rule_qwen_stills, after _rule_seed_edit; at :1174-1176 before this edit). Old:

````python
    if loras is not None and model in (None, "as-is"):
        errors.append("seed edit LoRAs need a seed edit model other than as-is")
    return errors
````

New:

````python
    if loras is not None and model in (None, "as-is"):
        errors.append("seed edit LoRAs need a seed edit model other than as-is")
    return errors


QWEN_STILLS_MODELS = ("qwen21-q4", "qwen21-q8", "qwen21-bf16")   # bin/ltx-movie QWEN_STILLS_MODELS


def _rule_qwen_stills(fields):
    """V1 rule 12h (Qwen stills spec 2.7): the shape of the Qwen stills fields, and what they need."""
    model, loras = fields.get("qwen_stills_model"), fields.get("qwen_stills_loras")
    errors = []
    if not (model is None or (isinstance(model, str) and SEED_EDIT_ID_RE.fullmatch(model))):
        errors.append("qwen stills model must be a Qwen model ID")
    elif model is not None and model not in QWEN_STILLS_MODELS:
        errors.append("qwen stills model must be qwen21-q4, qwen21-q8 or qwen21-bf16: Qwen-Image-Edit-2511 cannot "
                      "make a still from text alone")
    if not (loras is None or (isinstance(loras, list) and len(loras) <= 4 and all(
            isinstance(i, dict) and set(i) == {"id", "scale"} and isinstance(i["id"], str)
            and SEED_EDIT_ID_RE.fullmatch(i["id"]) and _is_number(i["scale"]) for i in loras))):
        errors.append("qwen stills LoRAs must be a list of at most 4 {id, scale} items")
    if loras is not None and model is None:
        errors.append("qwen stills LoRAs need a qwen stills model")
    if model is not None and fields.get("mode") != "shots":
        errors.append("a qwen stills model needs shots mode")
    if model is not None and fields.get("seed_upload") is not None:
        errors.append("a qwen stills model cannot be combined with a seed image: with a seed, the seed edit model "
                      "chooses the stills engine")
    return errors
````

e. Edit `qwen-agent-workspace/movie_ui_lib.py` (_rule_critic (V1 rule 12f); at :1206-1212 before this edit). Old:

````python
    """V1 rule 12f (image critic spec 2.10): critic is a bool, and true only on a shots seed edit run."""
    critic = fields.get("critic", False)
    if not isinstance(critic, bool):
        return ["critic must be true or false"]
    if critic and not (fields.get("mode") == "shots" and fields.get("seed_upload") is not None
                       and fields.get("seed_edit_model") not in (None, "as-is")):
        return ["the image critic needs shots mode with a seed image and a Qwen seed edit model"]
````

New:

````python
    """V1 rule 12f (image critic spec 2.10, Qwen stills spec 2.7): critic is a bool, and true only on a shots run
    whose stills are Qwen pictures."""
    critic = fields.get("critic", False)
    if not isinstance(critic, bool):
        return ["critic must be true or false"]
    if critic and not ((fields.get("mode") == "shots" and fields.get("seed_upload") is not None
                        and fields.get("seed_edit_model") not in (None, "as-is"))
                       or (fields.get("mode") == "shots" and fields.get("seed_upload") is None
                           and fields.get("qwen_stills_model") is not None)):
        return ["the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode "
                "with a Qwen stills model"]
````

f. Edit `qwen-agent-workspace/movie_ui_lib.py` (V1 rule 8's Qwen stills branch; at :1712-1714 before this edit). Old:

````python
            errors.append("stills LoRAs do not apply in shots mode with a seed image: every panel's still is a "
                          "Qwen edit of the seed")
    errors += _rule_models(fields)                                           # 9
````

New:

````python
            errors.append("stills LoRAs do not apply in shots mode with a seed image: every panel's still is a "
                          "Qwen edit of the seed")
    elif seed is None and mode == "shots" and fields.get("qwen_stills_model") is not None:
        # Qwen stills spec 2.7: Z-Image stills LoRAs do not apply to Qwen-Image-2.1 stills.
        if isinstance(fields.get("stills_loras"), list) and fields["stills_loras"]:
            errors.append("stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 "
                          "picture made from its Image: text")
    errors += _rule_models(fields)                                           # 9
````

g. Edit `qwen-agent-workspace/movie_ui_lib.py` (V1 rule 12h's call; at :1730 before this edit). Old:

````python
    errors += _rule_seed_outpaint(fields)                                    # 12g
````

New:

````python
    errors += _rule_seed_outpaint(fields)                                    # 12g
    errors += _rule_qwen_stills(fields)                                      # 12h
````

- [ ] **Step 4: `movie_ui_server.py`.** 2 Edits, in this order.

h. Edit `qwen-agent-workspace/movie_ui_server.py` (_fields_body checks the Qwen stills selection; at :790-791 before this edit). Old:

````python
                           % (entry["label"], entry["max_references"], entry["max_references"] - 1, len(extras)))
    return fields
````

New:

````python
                           % (entry["label"], entry["max_references"], entry["max_references"] - 1, len(extras)))
    if fields["qwen_stills_model"] is not None:
        # Qwen stills spec 2.9: a named registry selection is checked and stored cleaned (400 otherwise).
        model_id, loras, error = seedgen.qwen_selection(fields["qwen_stills_model"], fields["qwen_stills_loras"],
                                                        "qwen_stills_model", "qwen_stills_loras")
        if error is not None:
            raise ApiError(400, error)
        fields["qwen_stills_model"], fields["qwen_stills_loras"] = model_id, loras
    return fields
````

i. Edit `qwen-agent-workspace/movie_ui_server.py` (_h_job_create's availability probe; at :880-883 before this edit). Old:

````python
        text = edit_availability(fields["ws"], fields["seed_edit_model"], fields["seed_edit_loras"])
        if text is not None:
            raise ApiError(409, text)
    job_id = create_compose_job(self.server, fields,
````

New:

````python
        text = edit_availability(fields["ws"], fields["seed_edit_model"], fields["seed_edit_loras"])
        if text is not None:
            raise ApiError(409, text)
    if fields["action"] in ("movie", "redo") and fields["qwen_stills_model"] is not None:
        text = edit_availability(fields["ws"], fields["qwen_stills_model"], fields["qwen_stills_loras"])
        if text is not None:
            raise ApiError(409, text)
    job_id = create_compose_job(self.server, fields,
````

- [ ] **Step 5: `movie_ui_batch.py`.** 4 Edits, in this order.

j. Edit `qwen-agent-workspace/movie_ui_batch.py` (GROUPS; at :35-36 before this edit). Old:

````python
          ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs", "critic",
           "seed_outpaint"))
````

New:

````python
          ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs", "critic",
           "seed_outpaint", "qwen_stills_model", "qwen_stills_loras"))
````

k. Edit `qwen-agent-workspace/movie_ui_batch.py` (FIELD_LEVELS; at :43 before this edit). Old:

````python
    "width": "stills", "height": "stills", "stills_loras": "stills", "location_strength": "stills",
````

New:

````python
    "qwen_stills_model": "stills", "qwen_stills_loras": "stills",
    "width": "stills", "height": "stills", "stills_loras": "stills", "location_strength": "stills",
````

l. Edit `qwen-agent-workspace/movie_ui_batch.py` (COPY_FILES["render"]; at :56 before this edit). Old:

````python
               "manifest.json", "seed_edits.json", "seed-conformed.png", "seed_conform.json"),
````

New:

````python
               "manifest.json", "seed_edits.json", "qwen_stills.json", "seed-conformed.png", "seed_conform.json"),
````

m. Edit `qwen-agent-workspace/movie_ui_batch.py` (merge's post-loop Qwen stills rule; at :234-235 before this edit). Old:

````python
        fork["critic"] = False              # rule 12f: the critic is for shots mode only
    fork["narrative"], warnings = edit_prompt(orig["narrative"], variant["prompt"], story_id)
````

New:

````python
        fork["critic"] = False              # rule 12f: the critic is for shots mode only
    # Qwen stills spec 2.10: Qwen-Image-2.1 stills need shots mode and no seed (rule 12h); a fork of a Qwen stills run
    # keeps the variant's critic, else the original's (which the width/height rule above cleared for the seed edit),
    # whatever the order of the variant's keys.
    if fork["mode"] != "shots" or fork["seed_upload"] is not None:
        fork["qwen_stills_model"] = fork["qwen_stills_loras"] = None
    elif fork["qwen_stills_model"] is not None and orig["seed_upload"] is None:
        fork["critic"] = json.loads(json.dumps(variant["settings"].get("critic", orig["critic"])))
    fork["narrative"], warnings = edit_prompt(orig["narrative"], variant["prompt"], story_id)
````

- [ ] **Step 6: The page: `index.html` and `app.js`.** 15 Edits, in this order.

n. Edit `qwen-agent-workspace/static/movie-ui/index.html` (the Qwen stills box under the stills engine; at :115 before this edit). Old:

````html
    <label>Stills engine <select id="c-engine"></select></label> <span id="c-engine-note" class="muted"></span>
````

New:

````html
    <label>Stills engine <select id="c-engine"></select></label> <span id="c-engine-note" class="muted"></span>
    <div id="c-st-qwen-box" class="wide" hidden>
      <label>Every panel's still with <select id="c-st-qwen-model"></select></label>
      <span id="c-st-steps" class="muted"></span>
      <div id="c-st-loras" class="se-loras"></div>
      <p id="c-st-qwen-note" class="muted"></p>
      <p id="c-st-note" class="muted">Text to image: each panel's still is made by Qwen-Image-2.1 from that panel's own Image: text (and the story's Style: text) alone, at twice the video size, with no reference picture. Z-Image is not used: stills LoRAs, and the stills LoRAs of characters and locations, do not apply; a character's look comes only from the description in every Image: line. Qwen-Image-2.1 is under the non-commercial Qwen Research License.</p>
      <label id="c-st-critic-box" hidden><input id="c-st-critic" type="checkbox"> Image critic: the local VLM checks every panel's still for broken bodies (extra, missing or fused limbs, warped faces or hands) and renders the failures again with new seeds, up to 2 more times; the best attempt is kept, and flagged when none passes. Each round adds a VLM start.</label>
      <span id="c-st-reason" class="muted"></span>
    </div>
````

o. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the state's composeStillsEngine, after extrasOn, R10; at :26 before this edit). Old:

````js
    characters: [], locations: [], location: null, locationPick: [], seedUpload: null, seedOrigin: null, composeEngine: "qwen", extraRefs: [], extraKey: "", extrasOn: false, composeAction: "story", story: null, character: null, action: null, selectedJob: null, logOffset: 0,
````

New:

````js
    characters: [], locations: [], location: null, locationPick: [], seedUpload: null, seedOrigin: null, composeEngine: "qwen", extraRefs: [], extraKey: "", extrasOn: false, composeStillsEngine: "zimage", composeAction: "story", story: null, character: null, action: null, selectedJob: null, logOffset: 0,
````

p. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the Qwen stills picker's mount; at :52 before this edit). Old:

````js
  const COMPOSE_PICKER = qwenPicker("c-sq", true);
````

New:

````js
  const COMPOSE_PICKER = qwenPicker("c-sq", true);
  const STILLS_PICKER = qwenPicker("c-st", false);
  STILLS_PICKER.family = "qwen21";   // Qwen stills spec 2.8: only Qwen-Image-2.1 makes a still from text
````

q. Edit `qwen-agent-workspace/static/movie-ui/app.js` (the Qwen stills constants, after ZIMAGE_SEED_NOTE; at :441-442 before this edit). Old:

````js
  const ZIMAGE_SEED_NOTE = "Panel 1 is the seed. Every other panel is a Z-Image still from its own Image: text, " +
    "with the stills LoRAs of the characters, the locations, the catalog pick and the stills LoRA rows.";
````

New:

````js
  const ZIMAGE_SEED_NOTE = "Panel 1 is the seed. Every other panel is a Z-Image still from its own Image: text, " +
    "with the stills LoRAs of the characters, the locations, the catalog pick and the stills LoRA rows.";
  // Qwen stills spec 2.8: the Qwen-Image-2.1 engine of a shots movie without a seed image.
  const QWEN_STILLS_OPTION = ["qwen", "Qwen-Image-2.1: every panel's still from its Image: text alone"];
  const QWEN_STILLS_NOTE = "Every panel's still is a Qwen-Image-2.1 picture made from its own Image: text, with no " +
    "reference picture; Z-Image and its stills LoRAs are not used. Pick the model and LoRAs below.";
````

r. Edit `qwen-agent-workspace/static/movie-ui/app.js` (composeEngineUpdate's options; at :459-460 before this edit). Old:

````js
    const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;
    const options = composeEngines(mode, seeded);
````

New:

````js
    const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;
    const supported = (S.options && S.options.supported) || {};
    // Qwen stills spec 2.8: a shots movie without a seed may render its stills with Qwen-Image-2.1.
    const options = composeEngines(mode, seeded).concat(mode === "shots" && !seeded && supported.qwen_stills === true
      ? [QWEN_STILLS_OPTION] : []);
````

s. Edit `qwen-agent-workspace/static/movie-ui/app.js` (composeEngineUpdate's value and note; at :475-478 before this edit). Old:

````js
    const zimageSeed = mode === "shots" && seeded && S.composeEngine === "zimage";
    select.value = zimageSeed ? "zimage" : values[0];
    select.disabled = options.length === 1;
    $("#c-engine-note").textContent = zimageSeed ? ZIMAGE_SEED_NOTE : "";
````

New:

````js
    const zimageSeed = mode === "shots" && seeded && S.composeEngine === "zimage";
    const qwenStills = mode === "shots" && !seeded && S.composeStillsEngine === "qwen" && values.indexOf("qwen") >= 0;
    select.value = zimageSeed ? "zimage" : qwenStills ? "qwen" : values[0];
    select.disabled = options.length === 1;
    $("#c-engine-note").textContent = zimageSeed ? ZIMAGE_SEED_NOTE : qwenStills ? QWEN_STILLS_NOTE : "";
````

t. Edit `qwen-agent-workspace/static/movie-ui/app.js` (composeFields sends the Qwen stills selection; at :588-590 before this edit). Old:

````js
      overwrite_movie: $("#c-overwrite").checked, redo: []
    };
    out.critic = Boolean(seedEdit) && out.mode === "shots" && out.seed_edit_model !== "as-is" && S.composeEngine !== "zimage" && supported.critic !== false && $("#c-critic").checked;
````

New:

````js
      overwrite_movie: $("#c-overwrite").checked, redo: []
    };
    // Qwen stills spec 2.8: a shots movie without a seed sends the Qwen-Image-2.1 selection when that engine is chosen.
    const qwenStills = out.mode === "shots" && !out.seed_upload && !byFolder && S.composeStillsEngine === "qwen"
      && supported.qwen_stills === true ? STILLS_PICKER.selection() : null;
    out.qwen_stills_model = qwenStills ? qwenStills.model : null;
    out.qwen_stills_loras = qwenStills ? qwenStills.loras : null;
    out.critic = Boolean(seedEdit) && out.mode === "shots" && out.seed_edit_model !== "as-is" && S.composeEngine !== "zimage" && supported.critic !== false && $("#c-critic").checked;
    if (qwenStills) { out.critic = supported.critic !== false && $("#c-st-critic").checked; }   // Qwen stills spec 2.8
````

u. Edit `qwen-agent-workspace/static/movie-ui/app.js` (updateComposeButtons shows the Qwen stills picker; at :709-714 before this edit). Old:

````js
    if (seedEditReason) {
      $("#c-run-all").disabled = true;
      const runReason = $("#c-run-all-reason");
      runReason.textContent = runReason.textContent ? runReason.textContent + "; " + seedEditReason : seedEditReason;
    }
    composeExtrasUpdate();
````

New:

````js
    if (seedEditReason) {
      $("#c-run-all").disabled = true;
      const runReason = $("#c-run-all-reason");
      runReason.textContent = runReason.textContent ? runReason.textContent + "; " + seedEditReason : seedEditReason;
    }
    // Qwen stills spec 2.8: the Qwen-Image-2.1 picker and critic of a shots movie without a seed image.
    const qwenStillsOn = mode === "shots" && engine === "qwen"
      && !(($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked);
    STILLS_PICKER.update();
    show($("#c-st-qwen-box"), qwenStillsOn);
    show($("#c-st-critic-box"), qwenStillsOn && !(S.options && S.options.supported && S.options.supported.critic === false));
    const stillsReason = qwenStillsOn ? STILLS_PICKER.reason() : "";
    $("#c-st-reason").textContent = stillsReason;
    if (stillsReason) {
      $("#c-run-all").disabled = true;
      const runReason = $("#c-run-all-reason");
      runReason.textContent = runReason.textContent ? runReason.textContent + "; " + stillsReason : stillsReason;
    }
    composeExtrasUpdate();
````

v. Edit `qwen-agent-workspace/static/movie-ui/app.js` (fillCompose restores the Qwen stills engine; at :1004 before this edit). Old:

````js
    COMPOSE_PICKER.select(f.seed_edit_model || "as-is", f.seed_edit_loras || []);
````

New:

````js
    COMPOSE_PICKER.select(f.seed_edit_model || "as-is", f.seed_edit_loras || []);
    S.composeStillsEngine = f.mode === "shots" && !f.seed_upload && f.qwen_stills_model ? "qwen" : "zimage";   // Qwen stills spec 2.8
    if (f.qwen_stills_model) { STILLS_PICKER.select(f.qwen_stills_model, f.qwen_stills_loras || []); }
    $("#c-st-critic").checked = f.critic === true;
````

w. Edit `qwen-agent-workspace/static/movie-ui/app.js` (setupCompose's engine listener; at :1053 before this edit). Old:

````js
    $("#c-engine").addEventListener("change", function () { S.composeEngine = $("#c-engine").value; });
````

New:

````js
    $("#c-engine").addEventListener("change", function () {
      // Qwen stills spec 2.8: the choice of a shots movie without a seed is kept apart from the seeded one.
      const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;
      if ($("#c-mode").value === "shots" && !seeded) { S.composeStillsEngine = $("#c-engine").value; }
      else { S.composeEngine = $("#c-engine").value; }
    });
````

x. Edit `qwen-agent-workspace/static/movie-ui/app.js` (setupCompose listens to the Qwen stills picker; at :1064 before this edit). Old:

````js
    COMPOSE_PICKER.listen(function () { updateComposeButtons(); preview(); });
````

New:

````js
    COMPOSE_PICKER.listen(function () { updateComposeButtons(); preview(); });
    STILLS_PICKER.listen(function () { updateComposeButtons(); preview(); });
````

y. Edit `qwen-agent-workspace/static/movie-ui/app.js` (qwenPicker's family field; at :2105 before this edit). Old:

````js
    const p = {state: null, key: "", wanted: null};
````

New:

````js
    const p = {state: null, key: "", wanted: null, family: null};
````

z. Edit `qwen-agent-workspace/static/movie-ui/app.js` (qwenPicker lists the family's models; at :2176-2178 before this edit). Old:

````js
      const state = p.state;
      function loraProbe(id) { return models && models.qwen.loras[id]; }
      const ids = (asIs ? ["as-is"] : []).concat(registry.models.map(function (m) { return m.id; }));
````

New:

````js
      const state = p.state;
      const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });
      function loraProbe(id) { return models && models.qwen.loras[id]; }
      const ids = (asIs ? ["as-is"] : []).concat(listed.map(function (m) { return m.id; }));
````

aa. Edit `qwen-agent-workspace/static/movie-ui/app.js` (qwenPicker's first available model; at :2192 before this edit). Old:

````js
        const first = registry.models.filter(function (m) { return enabled(m.id); })[0];
````

New:

````js
        const first = listed.filter(function (m) { return enabled(m.id); })[0];
````

ab. Edit `qwen-agent-workspace/static/movie-ui/app.js` (qwenPicker's unavailable note; at :2198 before this edit). Old:

````js
      const parts = registry.models.filter(function (m) { return !enabled(m.id); }).map(function (m) {
````

New:

````js
      const parts = listed.filter(function (m) { return !enabled(m.id); }).map(function (m) {
````

- [ ] **Step 7: The help fixture (the stub workspace's `bin/ltx-movie --help`; V1 rule 18 reads it).** 1 Edit.

ac. Edit `qwen-agent-workspace/tests/fixtures/movie_ui/ltx-movie-help-current.txt` (the help fixture's two entries; at :58 before this edit). Old:

````text
  --extra-ref PATH[:CAPTION]
````

New:

````text
  --qwen-stills-model ID
                        with --shots and without --seed-image: render every
                        panel's still with this Qwen-Image-2.1 model, text to
                        image, instead of Z-Image
  --qwen-stills-lora ID=SCALE
                        with --qwen-stills-model ID: a registry LoRA of the
                        Qwen-Image-2.1 family, 0 < SCALE <= 2 (repeatable)
  --extra-ref PATH[:CAPTION]
````

- [ ] **Step 8: Run the new tests and see them pass.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_qwen_stills.py 2>&1 | tail -1`

Expected: `13 passed, ... in ...` (with `node` on PATH; without it the four node tests skip).

- [ ] **Step 9: Run the pin set and see the table pins fail.** About 25 seconds.

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_ui.py tests/test_movie_ui_batch.py tests/test_movie_ui_builder.py tests/test_movie_ui_critic.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_shots_zimage.py tests/test_movie_ui_outpaint.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_qwen_stills.py tests/test_qwen_edit.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'`

Expected: these 13 `FAILED` lines and `13 failed, 156 passed, ... in ...`:
`tests/test_location_ui.py::test_lu10_compose_fields_flags_and_rule_12c`, `tests/test_movie_ui_batch.py::test_bt1_every_default_field_is_classified`, `tests/test_movie_ui_builder.py::test_mut3_help_flags_fixtures_real_help_and_cache`, `tests/test_movie_ui_critic.py::test_ict21_the_compose_field_flag_argv_and_v1`, `tests/test_movie_ui_extra_refs.py::test_xrt19_fields_flags_and_argv`, `tests/test_movie_ui_extra_refs.py::test_xrt22_batch_levels_groups_and_merge`, `tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options`, `tests/test_movie_ui_qwen_edit.py::test_qet33_fields_flags_argv_rule_12d_and_phases`, `tests/test_movie_ui_qwen_edit.py::test_qet37_the_batch_levels_groups_and_merge`, `tests/test_movie_ui_shots_seed.py::test_set19_a_render_fork_copies_seed_edits_json`, `tests/test_movie_ui_shots_seed.py::test_set21_no_new_field_flag`, `tests/test_movie_ui_shots_zimage.py::test_sz14_the_page` and `tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged`. Any other failure is a stop-and-report.

- [ ] **Step 10: The table pins (R3).** 17 Edits, in this order; each changes only a literal that grew with this feature.

1. Edit `qwen-agent-workspace/tests/test_location_ui.py` (LU10: FIELD_FLAGS count; at :267 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 34
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 35
````

2. Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (XRT19: DEFAULT_FIELDS count; at :60 before this edit). Old:

````python
    assert len(lib.DEFAULT_FIELDS) == 35
````

New:

````python
    assert len(lib.DEFAULT_FIELDS) == 37
````

3. Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (XRT19: FIELD_FLAGS count; at :63 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 34
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 35
````

4. Edit `qwen-agent-workspace/tests/test_movie_ui_extra_refs.py` (XRT22: batch.GROUPS[1]; at :132-133 before this edit). Old:

````python
    assert batch.GROUPS[1] == ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                               "critic", "seed_outpaint")
````

New:

````python
    assert batch.GROUPS[1] == ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                               "critic", "seed_outpaint", "qwen_stills_model", "qwen_stills_loras")
````

5. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET33: FIELD_FLAGS count; at :116 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 34
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 35
````

6. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET37: the three counts; at :352 before this edit). Old:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (30, 5, 35)
````

New:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (32, 5, 37)
````

7. Edit `qwen-agent-workspace/tests/test_movie_ui_qwen_edit.py` (QET37: batch.GROUPS; at :355-356 before this edit). Old:

````python
                            ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                             "critic", "seed_outpaint"))
````

New:

````python
                            ("width", "height", "seed_upload", "seed_edit_model", "seed_edit_loras", "extra_refs",
                             "critic", "seed_outpaint", "qwen_stills_model", "qwen_stills_loras"))
````

8. Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (FLAGS, SET21: the flag set; at :43 before this edit). Old:

````python
         "--seed-edit-lora", "--extra-ref", "--critic", "--seed-outpaint"}
````

New:

````python
         "--seed-edit-lora", "--extra-ref", "--critic", "--seed-outpaint", "--qwen-stills-model", "--qwen-stills-lora"}
````

9. Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (SET19: COPY_FILES["render"]; at :150-152 before this edit). Old:

````python
    assert batch.COPY_FILES["render"] == ("story.md", "plan.json", "story_checks.json", "story_prompt.txt",
                                          "catalog_loras.json", "manifest.json", "seed_edits.json",
                                          "seed-conformed.png", "seed_conform.json")
````

New:

````python
    assert batch.COPY_FILES["render"] == ("story.md", "plan.json", "story_checks.json", "story_prompt.txt",
                                          "catalog_loras.json", "manifest.json", "seed_edits.json",
                                          "qwen_stills.json", "seed-conformed.png", "seed_conform.json")
````

10. Edit `qwen-agent-workspace/tests/test_movie_ui_shots_seed.py` (SET21: FIELD_FLAGS count; at :158 before this edit). Old:

````python
    assert len(lib.FIELD_FLAGS) == 34
````

New:

````python
    assert len(lib.FIELD_FLAGS) == 35
````

11. Edit `qwen-agent-workspace/tests/test_movie_ui_batch.py` (EXPECTED_LEVELS: the two levels; at :34 before this edit). Old:

````python
    "seed_outpaint": "stills",
````

New:

````python
    "seed_outpaint": "stills", "qwen_stills_model": "stills", "qwen_stills_loras": "stills",
````

12. Edit `qwen-agent-workspace/tests/test_movie_ui_batch.py` (BT1: the three counts; at :80 before this edit). Old:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (30, 5, 35)
````

New:

````python
    assert (len(batch.FIELD_LEVELS), len(batch.FIXED_KEYS), len(lib.DEFAULT_FIELDS)) == (32, 5, 37)
````

13. Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (MUT3: the fixture's new flags; at :133 before this edit). Old:

````python
                             "--critic", "--critic-rounds", "--seed-outpaint"}
````

New:

````python
                             "--critic", "--critic-rounds", "--seed-outpaint", "--qwen-stills-model",
                             "--qwen-stills-lora"}
````

14. Edit `qwen-agent-workspace/tests/test_movie_ui_builder.py` (MUT3: the supported map's size; at :139 before this edit). Old:

````python
    assert set(supported) == {k for k, _flags in lib.FIELD_FLAGS} and len(supported) == 34
````

New:

````python
    assert set(supported) == {k for k, _flags in lib.FIELD_FLAGS} and len(supported) == 35
````

15. Edit `qwen-agent-workspace/tests/test_movie_ui_http.py` (MU14: the supported map's size; at :225 before this edit). Old:

````python
    assert all(payload["supported"].values()) and len(payload["supported"]) == 34
````

New:

````python
    assert all(payload["supported"].values()) and len(payload["supported"]) == 35
````

16. Edit `qwen-agent-workspace/tests/test_movie_ui_critic.py` (ICT21: RULE_12F; at :31 before this edit). Old:

````python
RULE_12F = "the image critic needs shots mode with a seed image and a Qwen seed edit model"
````

New:

````python
RULE_12F = ("the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode with a "
            "Qwen stills model")
````

17. Edit `qwen-agent-workspace/tests/test_movie_ui_shots_zimage.py` (SZ14: LISTEN_LINE; at :47 before this edit). Old:

````python
LISTEN_LINE = '    $("#c-engine").addEventListener("change", function () { S.composeEngine = $("#c-engine").value; });\n'
````

New:

````python
LISTEN_LINE = ('    $("#c-engine").addEventListener("change", function () {\n'
               '      // Qwen stills spec 2.8: the choice of a shots movie without a seed is kept apart from the seeded '
               'one.\n'
               '      const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;\n'
               '      if ($("#c-mode").value === "shots" && !seeded) { S.composeStillsEngine = $("#c-engine").value; }\n'
               '      else { S.composeEngine = $("#c-engine").value; }\n'
               '    });\n')
````

- [ ] **Step 11: Run the pin set again.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_location_ui.py tests/test_movie_ui_batch.py tests/test_movie_ui_builder.py tests/test_movie_ui_critic.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_http.py::test_mu14_ws_parameter_errors_and_options tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_shots_zimage.py tests/test_movie_ui_outpaint.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_qwen_stills.py tests/test_qwen_edit.py 2>&1 | grep -E '^(FAILED|ERROR) |^[0-9]+ (passed|failed)' | sed 's/ - .*//'`

Expected: `FAILED tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged` (by design: `movie_ui_batch.py` changed; Task 4 re-pins it) and `1 failed, 168 passed, ... in ...`.

- [ ] **Step 12: Verify Task 3: the movie-UI set, the compile and the page.** About 4 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_*.py tests/test_location_ui.py tests/test_qwen_edit.py tests/test_vlm_lifecycle.py 2>&1 | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort | comm -13 ../../qs2-baseline/full-base-failures.txt -
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && /usr/bin/python3 -m py_compile movie_ui_lib.py movie_ui_server.py movie_ui_batch.py tests/test_movie_ui_qwen_stills.py && echo py39 ok && node --check static/movie-ui/app.js && echo app.js ok
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git status --short -- . && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1
```

Expected:
1. Exactly one line from `comm`: `FAILED tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged` (on `8dfe157` the set gave `27 failed, 527 passed`; on the merged tree, run at C4, it gave `26 failed, 556 passed`, all 26 base disk-reserve failures, so at C3 expect `27 failed, 555 passed`: those 26 plus `test_cl_t34`).
2. `py39 ok` and `app.js ok`.
3. ` M` for `movie_ui_batch.py`, `movie_ui_lib.py`, `movie_ui_server.py`, `static/movie-ui/app.js`, `static/movie-ui/index.html`, `tests/fixtures/movie_ui/ltx-movie-help-current.txt`, `tests/test_location_ui.py`, `tests/test_movie_ui_batch.py`, `tests/test_movie_ui_builder.py`, `tests/test_movie_ui_critic.py`, `tests/test_movie_ui_extra_refs.py`, `tests/test_movie_ui_http.py`, `tests/test_movie_ui_qwen_edit.py`, `tests/test_movie_ui_shots_seed.py`, `tests/test_movie_ui_shots_zimage.py`, and `?? tests/test_movie_ui_qwen_stills.py` (paths relative to `WS`).
4. `1 passed, 11 deselected in ...`: no pipeline file changed since C1, so no re-baseline.

- [ ] **Step 13: Commit C3.** The body names every pre-existing test file whose literal changed (spec 6.3).

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git add movie_ui_lib.py movie_ui_server.py movie_ui_batch.py static/movie-ui/index.html static/movie-ui/app.js tests/fixtures/movie_ui/ltx-movie-help-current.txt tests/test_movie_ui_qwen_stills.py tests/test_location_ui.py tests/test_movie_ui_batch.py tests/test_movie_ui_builder.py tests/test_movie_ui_critic.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_http.py tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_shots_zimage.py && git diff --cached --name-only | wc -l && git commit -m "movie-ui: Qwen-Image-2.1 stills engine for shots without a seed: fields, V1 rule 12h, 400/409, batch levels and merge, the Compose picker (qwen stills QS9-QS12)" -m "The qwen_stills_model and qwen_stills_loras compose fields and the --qwen-stills-model/--qwen-stills-lora flag entry re-count the table pins in tests/test_location_ui.py, tests/test_movie_ui_extra_refs.py, tests/test_movie_ui_qwen_edit.py, tests/test_movie_ui_shots_seed.py, tests/test_movie_ui_batch.py, tests/test_movie_ui_builder.py and tests/test_movie_ui_http.py; tests/test_movie_ui_critic.py takes the relaxed rule 12f text; tests/test_movie_ui_shots_zimage.py takes the new engine listener; the ltx-movie help fixture gains the two flags." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format=%H
```

Expected: `16`, one commit, and its full sha.

---

### Task 4: re-pin `test_cl_t34` to C3 (commit C4, test-only; spec 6.3 C4; R2, R3)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py`: `test_cl_t34_batch_forks_are_unchanged`'s `COPY_FILES` and `FIELD_LEVELS` literals and its three `dd69f8dcc54b7989dab3c11d27a20136a96b122d` references.
- Nothing else. C4 comes immediately after C3, with no commit between them.

**Interfaces:**
- Consumes (Task 3): the C3 commit (the last commit touching `movie_ui_batch.py`); `batch.COPY_FILES` and `batch.FIELD_LEVELS` of Task 3.
- Produces: `test_cl_t34` pinned to C3. From here on every commit keeps it green; a later commit that changes `movie_ui_batch.py` needs its own re-pin commit right after it.

- [ ] **Step 1: Check that `HEAD` is C3.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l && git log -1 --format=%H -- movie_ui_batch.py`

Expected: the C3 sha followed by `movie-ui: Qwen-Image-2.1 stills engine for shots without a seed: fields, V1 rule 12h, 400/409, batch levels and merge, the Compose picker (qwen stills QS9-QS12)`; `0`; the C3 sha again. Anything else: stop.

- [ ] **Step 2: Run `test_cl_t34` to see it fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_seed_loras.py::test_cl_t34_batch_forks_are_unchanged 2>&1 | tail -1`

Expected: `1 failed in ...`.

- [ ] **Step 3: The two literals.** 2 Edits, in this order.

a. Edit `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` (test_cl_t34's COPY_FILES["render"]; at :406 before this edit). Old:

````python
                   "manifest.json", "seed_edits.json", "seed-conformed.png", "seed_conform.json"),
````

New:

````python
                   "manifest.json", "seed_edits.json", "qwen_stills.json", "seed-conformed.png", "seed_conform.json"),
````

b. Edit `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` (test_cl_t34's FIELD_LEVELS; at :415 before this edit). Old:

````python
        "seed_outpaint": "stills",
````

New:

````python
        "seed_outpaint": "stills", "qwen_stills_model": "stills", "qwen_stills_loras": "stills",
````

- [ ] **Step 4: Write C3's sha into the pin.** Like Task 2 Step 3, the sha is known only now, so this step runs a script. It replaces every `dd69f8dcc54b7989dab3c11d27a20136a96b122d` in the file (exactly three: the `cat-file` argument, the skip message and the `diff` argument) with the full sha of the last commit touching `movie_ui_batch.py`.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 - "$(git log -1 --format=%H -- movie_ui_batch.py)" <<'EOF'
import sys
sha = sys.argv[1]
assert len(sha) == 40
path = "tests/test_movie_ui_seed_loras.py"
with open(path, encoding="utf-8") as f:
    text = f.read()
assert text.count("dd69f8dcc54b7989dab3c11d27a20136a96b122d") == 3
text = text.replace("dd69f8dcc54b7989dab3c11d27a20136a96b122d", sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("batch pin ->", sha)
EOF
git diff --stat
```

Expected: `batch pin -> <C3 sha>`; ` qwen-agent-workspace/tests/test_movie_ui_seed_loras.py | 10 +++++-----` and `1 file changed, 5 insertions(+), 5 deletions(-)`.

- [ ] **Step 5: Run the file.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_seed_loras.py 2>&1 | tail -1`

Expected: `14 passed in ...`.

- [ ] **Step 6: Commit C4.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && git add tests/test_movie_ui_seed_loras.py && git diff --cached --name-only && git commit -m "tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the qwen-stills movie UI commit" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_seed_loras.py` only, then one commit.

- [ ] **Step 7 (controller): the full suite, the review, the PR and the live checks.**
  1. Run the full suite into `../../qs2-baseline/full-c4-failures.txt`, about 21 minutes:

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/qs2-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | tee ../../qs2-baseline/full-c4.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../qs2-baseline/full-c4-failures.txt; tail -1 ../../qs2-baseline/full-c4.log; comm -13 ../../qs2-baseline/full-base-failures.txt ../../qs2-baseline/full-c4-failures.txt
```

     Expected: `F failed, P+30 passed, K skipped, ... in ...` (C2's count plus Task 3's 13; R19), then nothing from `comm`. If `comm` prints a test in a file no task touches, rerun that file three times: green each time is a flake, to be reported and not fixed; red is a stop-and-report.
  2. The `design-reviewer` agent reviews C1+C2 and C3+C4 before the work is declared done. A review fix to `bin/ltx-movie` gets its own `test_mut26` BASELINE commit right after it, and one to `movie_ui_batch.py` its own `test_cl_t34` re-pin commit (Global Constraints).
  3. The PR merges with a merge commit. The seed-outpaint commits are this branch's base and travel with it (or merge first as their own PR); PRs #35 and #36 are already merged into this branch (R16), so the critic-log test runs at every commit and the route-count pins (68) are untouched by this plan.
  4. Hand live checks QSL1-QSL7 (spec Section 7) to the user; nobody accesses macstudio. With QSL1 (R15) the user also records whether the first Qwen stills run ends with `Error: the Qwen stills failed: Qwen-Image-2.1 q4 child exited <code>: <the child's last line> (kept: none; rendered on the next run: 1,...,N)`: that exact failure means mflux 0.24.0's `QwenImage21Edit` refuses an empty `image_paths`, and the feature then needs a txt2img route in `seed_edit_mflux_child.py` (a new spec, not a fix in this plan). A run that finishes but whose stills ignore their `Image:` text is the same finding. QSL4's `qwen_stills/critic/critic-log.jsonl` check applies as written (R18).

---

## Self-review

**1. Spec coverage.**

| Spec | Where |
|---|---|
| 0.4.1, 2.1-2.3 flags, constants, helps, docstring | Task 1 Step 3 (R6); QST12 |
| 2.4.1 `_resolve_qwen_stills`, `main` | Task 1 Step 4; QST1, QST6, QST8, Review Focus 4a |
| 2.4.2 `_resolve_critic` | Task 1 Step 4; QST9, ICT17 (via `CRITIC_NEEDS`) |
| 2.5.1 `_shots_seed_prompts` prefix | Task 1 Step 6 j-k; QST13 |
| 2.5.2-2.5.4 paths, recorded stills, plan, phase | Task 1 Step 6 l; QST3-QST7, QST9, QST10, Review Focus 1 |
| 2.5.5 dispatch | Task 1 Step 6 g; QST2 |
| 2.5.6 Z-Image guard | Task 1 Step 6 h-i, Step 7 m; QST5, QST11 |
| 2.5.7 dry run | Task 1 Step 7; QST11 |
| 2.6 records | QST3 (keys, schema), QST9 (critic block), R5 (critic log) |
| 0.4.2, 2.7 `movie_ui_lib.py` (fields, flag, argv, rules 8/12f/12h) | Task 3 Step 3 (R4); QST15, QST16, Review Focus 4b |
| 0.4.3, 2.9 server 400/409 | Task 3 Step 4; QST17 (QST24 folded in, R11) |
| 0.4.4, 2.10 batch | Task 3 Step 5 (R9); QST18, Review Focus 4b and 5 |
| 0.4.5, 2.8 the page | Task 3 Step 6 (R10); QST19-QST21, Review Focus 2 and 3 |
| 0.4.6 the help fixture | Task 3 Step 7; QST23, MUT3, MU14 |
| 3 messages, 4 error handling | QST1, QST3, QST4, QST5, QST9-QST11, QST16, QST17, Review Focus 1 |
| 5 the memory and VLM rule | QST3 (`wait_for_memory` once, before `run_jobs`, floor 20.0, tag `ltx-movie`); `job_vlm`, `job_phases` unchanged (QST15's phases) |
| 6.3 pins | Task 1 Step 8; Task 2; Task 3 Step 10 (R3); Task 4 |
| QSK1 flag off unchanged | QST14, QST5(d), QST15's equal argv, the unedited suites (Task 1 Step 10, Task 3 Steps 11-12) |
| QSK2-QSK5 | QST3; QST4, QST5; QST1, QST6, QST8, QST16; QST9 (log: R18) |
| QSK6, QS-AC5 | Task 2 Step 6, Task 4 Step 7.1; the 3.9 compiles in Tasks 1 and 3 |
| QSK7, QS-AC7, Section 7 | Task 4 Step 7.4 (R15) |
| 8 spec Review Focus | 1: QST5, Review Focus 5; 2: QST3, QST9 (redo job keys); 3: QSL1/QSL3 (R15); 4: QST18 (R9); 5: QST20, QST21, Review Focus 3, SZ17/SZ18 unchanged; 6: QST5 (each guard reads its own record); 7: QST4 (`redo_panels`, `image_seed`) |
| Plan: commit order, BASELINE and batch-pin rules, merge commit, Sequencing | Global Constraints; Tasks 1-4; R1(b), R8 |
| Q1-Q4 | Q1: QST3, QST4 (`seed == 3` for every panel); Q2: QST3's prompts; Q3: QST20 (`=== true`); Q4: QST18, Review Focus 5 |

Non-goals (spec 0.5) stay untouched: no per-panel engine, no Qwen text to image elsewhere, no qwen2511 on this path, no `--extra-ref` or `--cast-refs-model` with it, no LoRA triggers in the prompt, no batch-editor control, no deploy-package change, no change to `job_vlm`, `job_phases`, `ProgressParser` or the VLM preflights.

**2. Step scan.** No step says TBD, TODO, "similar to", "handle errors" or "add tests". Every Edit carries its exact old and new text, every new file its full content, every run its command and expected summary. Every code block was applied and run during the planning replay (the table's last rows say which runs were not repeated on the rendered text).

**3. Type and name consistency.**
- `args.qwen_stills` is `None` or `{"qwen_model": str, "loras": [{"id", "scale"}]}` in `_resolve_qwen_stills`, `_resolve_critic`, `phase2_stills`, `_qwen_stills_plan`, `_phase2_qwen_stills`, `_print_dry_run_plan`, `_print_qwen_stills_plan` and `_qs_args`.
- `_qwen_stills_paths(story_dir)` returns `{"record", "work"}` everywhere; `_qwen_stills_recorded(args)` returns `{n: path}` for both guards.
- The record entry keys of `record_entry` equal QST3's `ENTRY_KEYS`; the key items of `_qwen_stills_plan` (`qe.settings` + `prompt`, `seed`, `width`, `height`) are all entry keys, so reuse compares like with like.
- The movie-ui names `qwen_stills_model` / `qwen_stills_loras` (fields), `qwen_stills` (`FIELD_FLAGS`, `supported.qwen_stills`) and `--qwen-stills-model` / `--qwen-stills-lora` (argv, help, fixture) match in `lib`, the server, the batch, the page and the tests.
- `QWEN_STILLS_MODELS` (CLI) equals `lib.QWEN_STILLS_MODELS` and the qwen21 family of `seedgen.QWEN_MODELS` (QST8, QST15).

**3b. Pins.** Every existing assertion the plan edits is named in a step: `CRITIC_NEEDS` (Task 1 Step 8), `BASELINE` (Task 2), the 17 table pins and the help fixture (Task 3 Steps 7 and 10, R3), and `test_cl_t34` (Task 4). Not edited, and verified passing: `NEW_PY`, QET11, every `len(srv.ROUTES) == 68`, SOT23-SOT28, ICT20-ICT24 except `RULE_12F`, SZ15-SZ18 and Review Focus 5 of the shots Z-Image tests, QET38/QET39, CRT17 and XRT17.

**4. Review Focus.** Five uncovered inputs are pinned (the Review Focus section): one test each in the owning task, Review Focus 4 with one test in each of the two tasks it spans.

## Risks and failure modes (not changed by this plan; for the reviewer)

- **The critic-log test reads PR #36's log format** (R18): `run_start` with `judge_with_seed` and `jobs[].source`. If that format changes later, it fails loudly, in a test whose name says why.
- **`image_critic.py` carries both parameter sets** after the controller's merge `7fd2828` (`judge_image(path, seed_path=None, trace=None, prompt=None)`, `edit_with_critic(..., judge=None)` plus the critic log); the Qwen stills path calls neither `judge` nor `prompt`, so it depends on none of that resolution (R16).
- **A seed variant of a Qwen stills original keeps `critic`.** `{"seed_upload": UP}` clears the Qwen stills (rule 12h) but, as the spec's block does, leaves `critic` as it was; the cell is refused anyway by V1 rule 8 (a seeded shots run needs a stills engine), which names the real problem. Variants that set both a seed and a resolution were order-dependent before this feature and still are.
- **2048x1152 text to image is unmeasured** (spec F6): a slow or memory-starved child surfaces as the 600 s memory wait or the child's failure text, then exit 1; QSL1 and QSL3 measure it.
- **Disk reserve.** At about 11-15 GiB free, 26 batch-fork tests fail at base on the 20 GiB reserve; Step 0.2's list tells them apart from regressions.
