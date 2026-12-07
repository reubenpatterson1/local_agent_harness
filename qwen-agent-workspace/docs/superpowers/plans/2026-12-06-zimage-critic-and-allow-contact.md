# Z-Image critic and --allow-contact Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the existing anatomy critic (`image_critic.edit_with_critic`) on the Z-Image shots stills, and add a shots-only `--allow-contact` switch that lifts the no-contact rule in every prompt text and in checks S7/S8, with every default text byte-identical when the switch is off.

**Architecture:** Part A feeds the stills that `_phase2_shots` has already rendered into `edit_with_critic` as a caller-made round 0 (`results0`). Redo rounds go through a duck-typed `_ZImageCriticRunner` that starts one `bin/ltx-story-images --panel-seed` child per stills group, and every verdict is recorded in `zimage_stills.json`. Part B adds one boolean that travels CLI -> `StoryContext.allow_contact` -> plan.json -> `bin/iterate-story`, plus the movie-ui field, V1 rule 12i and the batch level. It swaps each no-contact text for a `_CONTACT` variant and skips S7/S8.

**Tech Stack:** Python 3 (stdlib; files in `NEW_PY` stay 3.9-compatible), pytest 8, PIL in tests, Node for the app.js tests, vanilla JS/HTML.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md` (binding; section numbers below refer to it).

## Global Constraints

- Paths: `S=/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`, `WS=$S/cz-wt/qwen-agent-workspace`. Every relative path in this plan is relative to `WS`. Run every command from `WS`.
- Branch: `critic-zimage-contact` in the worktree `$S/cz-wt`. Start at spec commit `9771d1b`, on top of `71a6c26`. Never touch the main checkout `/Users/reubenpatterson/local_agent_harness` (reading only, in Task 11).
- Test runner (local): `cd $WS && python3 -m pytest -q -p no:cacheprovider <paths>`. Verified on this machine: Python 3.13.0, pytest 8.3.4, PIL 12.3.0, node v26.8.2, and `/usr/bin/python3` 3.9.6 (used by `test_mut25`). `/Users/ailab1/img-gen/bin/python` is the harness interpreter on macstudio. Nobody uses it here.
- Full-suite command (writes the failing node IDs to a file outside the worktree): `cd $WS && python3 -m pytest -q -p no:cacheprovider -rfE tests/ 2>&1 | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > $S/zc-<label>.txt`. Diff it against the baseline with `comm -13 $S/zc-baseline.txt $S/zc-<label>.txt`.
- Baseline: 28 known environmental failures (spec 4.3): 25 batch-fork disk-reserve tests in `tests/test_movie_ui_http.py`, plus `tests/test_vlm_lifecycle.py::test_bt30...`, `tests/test_character_dataset.py::test_d2...` and `tests/test_story_engine.py::test_rst62...`. Any other failure is a regression. `test_mu14` is not one of the 25 and must pass after Task 8.
- Pinned shas: `tests/test_movie_ui_builder.py::test_mut26` pins `BASELINE = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"`, and `tests/test_movie_ui_seed_loras.py::test_cl_t34` pins `8e29c8317ebc04bf95a3c2440cbea7d9504b2623` (3 occurrences). Re-pin both only in the test-only commits P1 (Task 9) and P2 (Task 10). Get the new shas with `git log -1 --format=%H -- <files>`: P1 uses the 23 `PIPELINE_FILES` (spec 4.1, the exact list), and P2 uses `git log -1 --format=%H -- movie_ui_batch.py`.
- Allowed intermediate red: from Task 2 (A2) through Task 8 (B4), `test_mut26` fails by design. From Task 8 (B4) until Task 10 (P2), `test_cl_t34` also fails by design. No other test may be red after any commit.
- Merge commits only. Never amend, rebase or squash a commit, and never `git commit --amend`. A review fix that touches a `PIPELINE_FILES` member or `movie_ui_batch.py` is a new commit followed by another re-pin commit.
- `movie_ui_batch.py` keeps `'seed_conform'` exactly twice and contains no `'image_critic'`. Check: `python3 -c "s=open('movie_ui_batch.py').read(); print(s.count('seed_conform'), 'image_critic' in s)"` prints `2 False`. `movie_ui_batch.py` is not edited in Part A.
- With `--allow-contact` off, these stay byte-identical: `MODE_RULES`, `SHOTS_PANEL_RULES`, `KEY_LINE_TEMPLATES["shots_motion"]`, `SHOTS_CAST_BLOCK_RULES`, `SHOTS_REWRITE_TEMPLATE`, `STORY_PROMPT_TEMPLATE_SHOTS`, plan.json, argv and the checks. Do not edit the source of any existing constant.
- No change to `JUDGE_PROMPT`, `PASS_SCORE` (7), `DEFAULT_ROUNDS` (2), `MAX_ROUNDS` (4), `critic_seed` or the VLM lifecycle in `image_critic.py`. Do not change the pinned string `critic: stopping the VLM for the Qwen redo`.
- `NEW_PY` files edited here (`image_critic.py`, `tests/test_image_critic.py`, `movie_ui_lib.py`, `movie_ui_batch.py`, `tests/test_movie_ui_critic.py`, `tests/test_ltx_movie_shots_seed.py`, `tests/test_movie_ui_shots_seed.py`, `tests/test_movie_ui_qwen_edit.py`) stay Python 3.9-compatible and contain no `load_module(` and no `urllib`. Do not add the new test files to `NEW_PY`.
- `bin/ltx-movie` and `bin/ltx-story-images` never contain `"\nimport re\n"`.
- Copy every quoted string, constant and code shape in spec Sections 2-4 byte for byte. Where this plan says "copy verbatim from spec X", the literal is there and nowhere else.
- Every commit message is the subject line from spec 8, a blank line, then exactly `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Form: `git commit -m "<subject>" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.
- No pushing. No access to the host macstudio. No `bin/story-server stop` or restart on this machine.
- Line numbers below are at `9771d1b` (identical to `71a6c26` for code). After a task edits a file, find later anchors by their quoted text.

## Review Focus

These are the failure modes the spec implies but its named tests do not exercise, most likely first. Each one has a test assigned to its owning task.

1. **`--critic-rounds 0` turned into 2.** `_zimage_critic` must use `ic.DEFAULT_ROUNDS if args.critic_rounds is None else args.critic_rounds`. The mistake to catch is `args.critic_rounds or ...`, where 0 is falsy. The test is `test_zct22_zero_rounds_judges_without_redo` (Task 3).
2. **A reused still inside a rendered group is judged.** The group child gets `--only <all group panels>`, but only `missing` panels are "rendered" (`rendered += [(k, n) for n in missing]`). A panel that already exists in that group must get no verdict and no entry. The test is `test_zct23_existing_panel_in_a_rendered_group_is_not_judged` (Task 3).
3. **A stale redo directory from an earlier run is read as `ok`.** `self.batches` restarts at 1 on every run, so `zimage_stills/critic/redo1-group01/` from a previous run is reused. The runner must delete `images.json` and the `panel_NN.png` files before the child starts. The test is `test_zct24_stale_redo_dir_is_cleared` (Task 3).
4. **A truthy non-bool `allow_contact` in a hand-edited plan.json.** `recheck` and `build_engine_cmd` must test `is True`, not truthiness. The tests are `test_act7d_non_bool_plan_flag_stays_off` (Task 5) and the extra assertions in `test_act11_iterate_story` (Task 7).
5. **A hidden but ticked `c-zi-critic` leaks into a seeded or Qwen-stills run.** The `composeFields` line must keep its `!out.seed_upload && !byFolder && !qwenStills` guard. The test is `test_zct35_hidden_zimage_box_never_leaks` (Task 4).

---

### Task 0: Pre-flight snapshot and baseline (no commit)

**Files:** none in the worktree. Output goes to `$S/` only.

**Interfaces:** Produces `$S/zc-baseline.txt` (the baseline failing node IDs), which Tasks 1-11 compare against.

- [ ] Confirm the starting point: `git -C $S/cz-wt log --oneline -2` shows `9771d1b` then `71a6c26`, and `git -C $S/cz-wt status --short` is empty.
- [ ] Take a compressed snapshot (the user's standing rule): `tar -czf $S/cz-wt-pre-zc-9771d1b.tar.gz -C $S --exclude='cz-wt/.git' cz-wt`. Expected: the file exists and `tar -tzf` lists `cz-wt/qwen-agent-workspace/bin/ltx-movie`.
- [ ] Run the full-suite command with label `baseline`. Expected: `$S/zc-baseline.txt` has exactly 28 lines matching the Global Constraints list. If the count or the names differ, stop and report them. Do not continue.

**Controller checks:** `wc -l $S/zc-baseline.txt` prints 28, and every line is one of the 4.3 failures.

---

### Task 1: A1 image_critic accepts a caller-made round 0 (`results0`)

**Files:**
- Modify: `image_critic.py:355-356` (signature), `:357-364` (docstring), `:372-373` (round-0 call)
- Test: `tests/test_image_critic.py` (append ZCT1-ZCT4, and add `import inspect` to the import block)

**Interfaces:**
- Consumes: `FakeQE`, `FakeCD`, `Env`, `env` fixture, `verdict`, `_lines` (all in `tests/test_image_critic.py`).
- Produces: `edit_with_critic(qe, model_id, loras, jobs, width, height, skill, work_dir, rounds=DEFAULT_ROUNDS, total=None, on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None, judge=None, results0=None)`. When `results0` is given, round 0 returns `([dict(r) for r in results0], None)` and `run_jobs` and `on_result` are not called. Task 3 relies on this.

- [ ] **Write the failing tests** (append to `tests/test_image_critic.py`):

```python
# --- ZCT1-ZCT4 (zimage critic spec 2.2): results0, a caller-made round 0 ---
def _r0(jobs, statuses):
    return [{"n": j["n"], "output_path": j["output_path"], "status": s, "seconds": None}
            for j, s in zip(jobs, statuses)]

def test_zct1_results0_skips_round_zero(env):
    jobs = env.jobs(3)
    for j in jobs:                       # write b"img:%d" % n, reply verdict(9)
        ...
    results0 = _r0(jobs, ["ok"] * 3)
    got = env.run(jobs, results0=results0)
    assert env.qe.calls == [] and env.results == []
    assert got == (results0, None) and got[0] is not results0
    assert [env.block(n)["status"] for n in (1, 2, 3)] == ["passed"] * 3

def test_zct2_results0_failed_and_blocked_are_not_judged_and_redo_runs(env):
    jobs = env.jobs(3); job1 = jobs[0]   # write job1's output; replies: job1 [verdict(3, ["fused hand"])],
    ...                                  # env.attempt(job1, 1) [verdict(8)]
    env.run(jobs, results0=_r0(jobs, ["ok", "blocked", "failed"]))
    assert [[j["n"] for j in c["jobs"]] for c in env.qe.calls] == [[1]]
    assert env.qe.calls[0]["jobs"][0]["seed"] == ic.critic_seed(11, 1, 1)
    assert env.qe.calls[0]["on_result"] is False
    judged = [e[1] for e in env.log if e[0] == "vlm_call"]
    assert jobs[1]["output_path"] not in judged and jobs[2]["output_path"] not in judged
    assert env.block(1)["status"] == "passed" and [n for n, _b in env.verdicts if n != 1] == []
    assert env.bests == [(1, job1["output_path"])]

def test_zct3_results0_without_ok_does_not_start_the_vlm(env, capsys):
    jobs = env.jobs(2); results0 = _r0(jobs, ["failed", "failed"])
    got = env.run(jobs, results0=results0)
    assert "critic: not run; no job produced an image" in _lines(capsys)
    assert not [e for e in env.log if e[0] == "restore_story_server"]
    assert got == (results0, None) and got[0] is not results0

def test_zct4_signature():
    params = inspect.signature(ic.edit_with_critic).parameters
    assert list(params)[-1] == "results0" and params["results0"].default is None
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_image_critic.py -k zct`. Expected: 4 failures. ZCT1-ZCT3 fail with `TypeError: edit_with_critic() got an unexpected keyword argument 'results0'`, and ZCT4 fails on the assertion.
- [ ] **Implement:** append `results0=None` as the last parameter. Replace the round-0 `qe.run_jobs(...)` statement with the `if results0 is None: ... else: results, failure = [dict(r) for r in results0], None` block of spec 2.2. Append the docstring sentence verbatim from spec 2.2. Change nothing else in the function.
- [ ] **Run and confirm they pass:** `python3 -m pytest -q -p no:cacheprovider tests/test_image_critic.py tests/test_movie_ui_builder.py -k "zct or ict or icl or mut25"`. Expected: all pass, and every existing ICT/ICL test is unchanged (ZC2).
- [ ] **Run the full suite** with label `a1` and `comm -13`. Expected: empty output.
- [ ] **Commit:** `git add image_critic.py tests/test_image_critic.py` then `git commit -m "feat: image critic accepts a caller-made round 0 (results0)" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:** `git show --stat HEAD` lists exactly those 2 files. `git diff HEAD~1 -- image_critic.py` touches only the signature, the docstring and the round-0 block (`JUDGE_PROMPT`, `PASS_SCORE` and `DEFAULT_ROUNDS` untouched). The suite diff against the baseline is empty. Covers ZC2 and ZCT1-ZCT4.

---

### Task 2: A2 `bin/ltx-story-images --panel-seed N=SEED`

**Files:**
- Modify: `bin/ltx-story-images`. The parser entry goes after `--lora-trigger` (`:154-157`), `_parse_panel_seeds` goes after `_panel_seed` (`:224-232`), the parse call goes right after the "has no Image: field" loop (`:270-273`), and the two seed sites are at `:440` and `:466`.
- Create: `tests/test_ltx_story_images_panel_seed.py`

**Interfaces:**
- Produces: the flag `--panel-seed` (`dest="panel_seed"`, `action="append"`, `metavar="N=SEED"`). Also `_parse_panel_seeds(specs, selected) -> ({panel: seed}, None) | (None, error_text)`, and `seed_used = panel_seeds.get(i, _panel_seed(args.seed, i, grounded))`. The runner in Task 3 passes `--panel-seed "%d=%d" % (n, seed)`.
- Consumes: `test_casting_pipeline._fake_zimage(monkeypatch)` (returns the list of `(prompt, kwargs)` calls) and `test_ltx_movie_shots_seed.SHOTS_STORY`.

- [ ] **Write the failing tests** in the new file. Load the module with `importlib.machinery.SourceFileLoader("ltx_story_images_panel_seed", os.path.join(mt.WS, "bin", "ltx-story-images")).load_module()`. A `story` fixture writes `sse.SHOTS_STORY` to `tmp_path/"story.md"` and returns `(md, out_dir)`.

```python
BAD = ("Error: --panel-seed must be N=SEED with a panel number N >= 1 and an integer SEED >= 0, got %r")

def test_zct5_parse_panel_seeds():
    p = images._parse_panel_seeds
    assert p(None, [1, 2]) == ({}, None)
    assert p(["2=99"], [1, 2]) == ({2: 99}, None)
    for bad in ("2", "x=1", "2=-1", "0=5", "2=1.5", "２=1"):
        assert p([bad], [1, 2]) == (None, BAD % bad), bad
    assert p(["3=1"], [1, 2]) == (None, "Error: --panel-seed panel 3 is not selected by --only")
    assert p(["2=1", "2=5"], [1, 2]) == (None, "Error: --panel-seed gives panel 2 twice")

def test_zct6_panel_seed_overrides_one_panel(story, monkeypatch):
    calls = tcp._fake_zimage(monkeypatch); md, out = story
    assert images.main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--seed", "7", "--shots",
                        "--panel-seed", "2=99"]) == 0
    assert [kw["generator"].seed for _p, kw in calls] == [7, 99]

def test_zct7_no_panel_seed_is_unchanged(story, monkeypatch):
    # same main(...) without --panel-seed
    assert [kw["generator"].seed for _p, kw in calls] == [7, 7]
    assert set(json.load(open(os.path.join(out, "images.json")))) == {
        "schema_version", "story_md", "width", "height", "seed", "panels"}

def test_zct8_dry_run_shows_the_panel_seed(story, capsys):
    assert images.main(["--story-md", md, "--out-dir", out, "--dry-run", "--shots", "--seed", "7",
                        "--only", "1,2", "--panel-seed", "2=99"]) == 0
    lines = capsys.readouterr().out.splitlines()
    two = [l for l in lines if l.startswith("2 | ")]; one = [l for l in lines if l.startswith("1 | ")]
    assert len(two) == 1 and "| rng 99 |" in two[0] and len(one) == 1 and "| rng 7 |" in one[0]

def test_zct9_source_pins():
    src = open(os.path.join(mt.WS, "bin", "ltx-story-images"), encoding="utf-8").read()
    assert src.count("_panel_seed(args.seed, i, grounded)") == 2
    assert src.count("panel_seeds.get(i, _panel_seed(args.seed, i, grounded))") == 2
    assert src.count("_compose_prompt(") == 3
    assert src.count('"source": "generated"') == 4 and src.count('"source": "seed"') == 3
    assert "manual_seed(seed_used)" in src and "\nimport re\n" not in src

def test_zct9b_bad_value_exits_2(story, capsys):
    assert images.main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--shots", "--panel-seed", "x"]) == 2
    assert capsys.readouterr().err == BAD % "x" + "\n"
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_ltx_story_images_panel_seed.py`. Expected: ZCT5 fails with `AttributeError: ... '_parse_panel_seeds'`. ZCT6, ZCT8 and ZCT9b fail with argparse `SystemExit: 2` (unrecognized `--panel-seed`). ZCT9 fails on the `panel_seeds.get` count. ZCT7 passes.
- [ ] **Implement:** copy verbatim from spec 2.3 the parser entry, `_parse_panel_seeds`, the 4-line parse call in `main`, and the two in-place wraps. Leave the `"seed": args.seed` in images.json, the `"source"` strings and the print formats unchanged. Do not add `import re`.
- [ ] **Run and confirm they pass:** `python3 -m pytest -q -p no:cacheprovider tests/test_ltx_story_images_panel_seed.py tests/test_ltx_story_images.py tests/test_casting_pipeline.py`. Expected: all pass.
- [ ] **Run the full suite** with label `a2`. Expected `comm -13` output: exactly `FAILED tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` (red by design until Task 9).
- [ ] **Commit:** `git add bin/ltx-story-images tests/test_ltx_story_images_panel_seed.py` then `git commit -m "feat: ltx-story-images --panel-seed N=SEED" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:** Only those 2 files are in the commit. A run without `--panel-seed` is byte-identical (ZCT7). The suite diff is only `test_mut26`. Covers ZC1 (the ltx-story-images part), ZC4 (the seed mechanism) and ZCT5-ZCT9.

---

### Task 3: A3 the image critic on Z-Image shots stills (`bin/ltx-movie`)

**Files:**
- Modify `bin/ltx-movie`:
  - the docstring: a new paragraph after the Image critic paragraph (`:121-124`), before `Seed outpaint (docs/` (`:126`);
  - the constants: after `QWEN_STILLS_MOVE_WHY` (`:221`), before the `# Cast references` comment;
  - the `--critic` help (`:491-496`);
  - `_resolve_critic` (`:1471-1495`, step 5 at `:1486-1490`);
  - `_phase2_shots` (`:3013-3053`), followed by the new runner and critic functions;
  - a new `_print_zimage_critic_plan` before `_print_shots_stills_plan` (`:4559-4581`).
- Create: `tests/test_ltx_movie_zimage_critic.py`
- Modify (spec 5.3 Part A edits):
  - `tests/test_ltx_movie_shots_seed.py`: `CRITIC_NEEDS` at `:746-747` and `test_ict17_resolve_critic` at `:750`.
  - `tests/test_ltx_movie_qwen_stills.py`: `CRITIC_NEEDS` at `:45-46`, `HELP["--critic"]` at `:61-64` and `test_qst9` at `:402-408`.

**Interfaces:**
- Consumes: `edit_with_critic(..., results0=...)` (Task 1) and `--panel-seed` (Task 2). It also uses `_story_paths`, `_load_story_panels`, `_shots_seed_entries`, `_write_shots_seed_record`, `_sha256_file`, `_still_size`, `_image_critic`, `_panel_list`, `_shots_zimage_seed`, `_wait_for_avail(min_avail_gib, avail_timeout)`, `_stream_and_tee(cmd, log_path)`, `shlex`, `json` and `time` (all already in `bin/ltx-movie`).
- Produces (exact names; Task 6 inserts its docstring paragraph after this task's paragraph):
  - the constants `ZIMAGE_STILLS_SCHEMA = "ltx-movie.zimage-stills.v1"`, `ZIMAGE_CRITIC_MODEL`, `ZIMAGE_CRITIC_LABEL`, `ZIMAGE_CRITIC_MIN_AVAIL_GIB = 20.0`, `ZIMAGE_CRITIC_DRY`, `ZIMAGE_CRITIC_DRY_SEED` and `ZIMAGE_CRITIC_DRY_CAST_REFS`;
  - `_zimage_stills_paths(story_dir) -> {"record", "work"}`;
  - `class ZImageCriticUnavailable(Exception)`;
  - `class _ZImageCriticRunner(object)` with `__init__(self, args, cmd, names)`, `run_jobs(...)`, `wait_for_memory(floor, label, tag="ltx-movie")`, `memory_floor(model_id, references=1)` and `label(model_id)`;
  - `_zimage_critic(args, cmd, groups, rendered)`;
  - `_print_zimage_critic_plan(args)`;
  - the record `<story>/zimage_stills.json` with keys `schema, updated, panels[{n, status, created, seed, group, group_names, still, still_sha256, critic}]`;
  - the error text `Error: --critic needs --shots: the image critic judges the shots stills`.

- [ ] **Edit the existing tests (spec 5.3 Part A):**
  - In `tests/test_ltx_movie_shots_seed.py`, set `CRITIC_NEEDS = "Error: --critic needs --shots: the image critic judges the shots stills\n"`. In `test_ict17_resolve_critic`, delete the two cases `(args_of("--critic", seed_image=False), CRITIC_NEEDS)` and `(args_of("--critic", seed_edit=None), CRITIC_NEEDS)`. Right before `assert capsys.readouterr().err == ""`, add `assert movie._resolve_critic(args_of("--critic", seed_image=False)) == 0` and `assert movie._resolve_critic(args_of("--critic", seed_edit=None)) == 0`.
  - In `tests/test_ltx_movie_qwen_stills.py`, set the same `CRITIC_NEEDS`. Set `HELP["--critic"]` to the spec 2.8 help text, copied verbatim. In `test_qst9`, replace the `args.qwen_stills = None` / `== 2 ... CRITIC_NEEDS` pair with the 5-line sequence of spec 5.3.
- [ ] **Write the new test file.** Header: `import test_ltx_movie_shots_seed as sse`, `from test_ltx_movie_shots_seed import clean_env  # noqa: F401`, `import test_image_critic as ict`, `import test_ltx_movie_shots_zimage as sz`, `import image_critic`, `movie = sse.movie`. Helpers:
  - `_zargs(tmp, **overrides)`: copy verbatim from spec 5.2.
  - `_fake_child(calls, outcomes, log=None)`: a `_stream_and_tee(cmd, log_path)` stand-in, with the behaviour of spec 5.2 (8x8 PNG of colour `(n * 20, seed % 256, 0)`; `"ok"`, `"blocked"` and `"crash"` outcomes; `images.json` as `{"panels": [{"index", "status"}]}`; returns 0, or 1 when any panel is not ok or on a crash). Plus two rules:
    1. When `log` is given, append `("child", <out-dir>)` to `log` before rendering. Tests pass `cd.log`, so ZC5's order is visible in one log.
    2. An `"ok"` panel whose `<out-dir>/panel_NN.png` already exists is left untouched and still reported `ok` (the real child's "skipped, exists").
  - `_setup(monkeypatch, tmp, outcomes=None, avail=True)` returns a `types.SimpleNamespace(story_dir, images, work, cd, calls, cmd)`. It does the following:
    - writes the story with `sse._write_story(tmp)`;
    - creates `cd = ict.FakeCD([])`;
    - applies the three `image_critic` monkeypatches of `sse._critic_fakes` (`_cd`, `subprocess`, and `movie._image_critic`), without the Qwen fake;
    - monkeypatches `movie._stream_and_tee` to `_fake_child(calls, outcomes or {}, cd.log)` and `movie._wait_for_avail` to `lambda gib, timeout: avail`;
    - builds `cmd`, the spec 5.2 base command: `[sys.executable, "ltx-story-images", "--story-md", <story.md>, "--out-dir", <images>, "--only", "1", "--width", "64", "--height", "64", "--seed", "3"]`.
- [ ] **Write the failing tests** (`R(path)` is shorthand for `cd.replies[path] = [...]`. "Entries" means `{e["n"]: e for e in json.load(record)["panels"]}`):

```python
CRITIC_NEEDS_SHOTS = "Error: --critic needs --shots: the image critic judges the shots stills\n"
HELP_CRITIC = "..."        # copy verbatim from spec 2.8 (--critic help)
DOC_ZIMAGE = "..."         # spec 2.8 docstring paragraph, normalised with " ".join(split())

def test_zct10_resolve_critic(clean_env, capsys):
    # args = sse._parse(*flags); set seed_edit=None, seed_context=None, qwen_stills per case
    assert movie._resolve_critic(a("--shots", "--critic")) == 0
    assert movie._resolve_critic(a("--shots", "--seed-image", "/s.jpg", "--critic")) == 0     # seed_edit None
    assert movie._resolve_critic(a("--shots", "--critic", qwen_stills={"qwen_model": "qwen21-q4", "loras": []})) == 0
    assert movie._resolve_critic(a("--critic")) == 2 and capsys.readouterr().err == CRITIC_NEEDS_SHOTS
    # seed_context={"mode": "still", "order": "seed-first"} -> 2 and the existing --seed-context text (test_ict17)

def test_zct11_help_and_docstring():
    actions = movie.build_parser()._option_string_actions
    assert " ".join(actions["--critic"].help.split()) == HELP_CRITIC
    doc = " ".join(movie.__doc__.split())
    assert DOC_ZIMAGE in doc and doc.index(DOC_ZIMAGE) < doc.index("Seed outpaint (docs/")
    # the docstring still ends with the cast-refs paragraph: reuse test_ltx_movie_cast_refs's DOC endswith check

def test_zct12_no_critic_is_unchanged(clean_env, monkeypatch, capsys):   # _zargs(tmp, critic=False)
    # movie._image_critic raises AssertionError; 3 missing stills
    assert movie._phase2_shots(args, env.cmd) == 0 and len(env.calls) == 1
    assert not os.path.exists(record) and not os.path.exists(work)
    group_cmd = env.cmd[:7] + ["1,2,3"] + env.cmd[8:] + ["--shots"]
    assert capsys.readouterr().out.splitlines() == [
        "stills group 1/1 (no character LoRAs; panels 1,2,3); log: %s" % os.path.join(env.images, "stills-group-01.log"),
        "Running: %s" % shlex.join(group_cmd)]

def test_zct13_end_to_end_redo_one_panel(clean_env, monkeypatch, capsys):   # _zargs(tmp)
    # replies: images/panel_01 [verdict(8)], panel_02 [verdict(3, ["fused left hand"])], panel_03 [verdict(8)],
    #          zimage_stills/critic/panel_02.r1.png [verdict(9)]
    assert movie._phase2_shots(args, env.cmd) == 0
    redo = env.calls[1]; seed = image_critic.critic_seed(3, 1, 2)
    assert redo[redo.index("--out-dir") + 1] == os.path.join(env.work, "critic", "redo1-group01")
    assert redo[redo.index("--only") + 1] == "2" and "--shots" in redo
    assert redo[redo.index("--panel-seed") + 1] == "2=%d" % seed
    # images/panel_02.png pixel (0,0) == (40, seed % 256, 0); critic/panel_02.r0.png pixel == (40, 3, 0)
    # record: schema "ltx-movie.zimage-stills.v1", entries 1-3, entries[2]["critic"]["status"] == "passed",
    #         entries[2]["critic"]["seed_used"] == seed, every still_sha256 == sz._sha(file)
    assert "panel 2 -> %s (critic: a better attempt of the Z-Image still)" % still_2 in out
    assert "critic: Z-Image redo of panels 2 (stills group 1: no character LoRAs); log: " in out
    assert env.cd.log.index(("story_server", "stop")) < env.cd.log.index(("child", redo_dir))

def test_zct14_outpaint_side_effect_and_dry_run(clean_env, capsys):
    # seed = 1600x1200 PNG; main(["n", "--story-id", "s1", "--panels", "3", "--dry-run", "--no-review", "--no-auto-lora",
    #   "--shots", "--seed-image", seed, "--seed-edit-model", "as-is", "--seed-outpaint", "--critic"]) == 0
    record = movie._zimage_stills_paths(movie._story_paths("s1")["story_dir"])["record"]
    assert "the image critic judges it (at most 2 redo rounds)" in out
    assert movie.ZIMAGE_CRITIC_DRY % (2, record) + movie.ZIMAGE_CRITIC_DRY_SEED in out.splitlines()
    # same argv without "--critic": "Image critic: after the stills groups" not in out
    # after sse._write_story(tmp) (the group-loop exit): the critic line's previous line starts with
    #   "Command: " and contains "ltx-story-images"

def test_zct15_as_is_panel_1_is_not_judged(...):   # _zargs(tmp, seed_image=<tmp>/seed.jpg, seed_edit_model="as-is")
    # cmd = env.cmd + ["--seed-image", seed]; panels 1-3 missing; replies verdict(8) for panels 2 and 3 only
    assert ("vlm_call", still_1) not in env.cd.log and set(entries) == {2, 3}
    assert any(l.startswith("critic 2/3: ") for l in lines) and any(l.startswith("critic 3/3: ") for l in lines)

def test_zct16_cast_ref_panels_are_excluded(...):  # movie._phase2_shots(args, env.cmd, exclude=[2])
    assert all("2" not in c[c.index("--only") + 1].split(",") for c in env.calls) and set(entries) == {1, 3}

def test_zct17_redo_child_crash_keeps_round_zero(...):  # outcomes {(2, critic_seed(3,1,2)): "crash"}; panel 2 scores 3
    assert ("critic: redo round 1 failed: ltx-story-images exited 1 without writing %s; keeping the best attempts"
            % os.path.join(env.work, "critic", "redo1-group01", "images.json")) in out
    # images/panel_02.png bytes unchanged; entries[2]["critic"]["status"] == "flagged"
    # entries[2]["critic"]["attempts"][-1]["note"] == "the edit failed"; return 0

def test_zct18_memory_timeout(...):                 # _setup(..., avail=False); panel 2 scores 3
    assert ("critic: redo round 1 of 2 not run: less than 20 GiB available for Z-Image after waiting 1800 s") in out
    assert len(env.calls) == 1 and entries[2]["critic"]["status"] == "flagged"

def test_zct19_failed_group_still_judged(...):
    # movie._shots_stills_groups -> [(("ronin",), [1, 3]), (("ronin", "kyra"), [2])]; outcomes {(2, 3): "blocked"}
    monkeypatch.setattr(sys, "stderr", sys.stdout)       # after capsys is active (spec 5.2 ZCT19)
    assert movie._phase2_shots(args, env.cmd) == 1 and set(entries) == {1, 3}
    out = capsys.readouterr().out
    assert out.index("critic: done:") < out.index("Error: ltx-story-images exited nonzero for 1 of 2 stills groups:")

def test_zct20_two_groups_one_round(...):  # same groups; panels 1 and 2 score 3 in round 0, then 9 on their r1 files
    redo = env.calls[2:]
    assert [c[c.index("--out-dir") + 1].rsplit(os.sep, 1)[1] for c in redo] == ["redo1-group01", "redo1-group02"]
    assert [c[c.index("--only") + 1] for c in redo] == ["1", "2"]
    assert [c[c.index("--panel-seed") + 1] for c in redo] == [
        "1=%d" % image_critic.critic_seed(3, 1, 1), "2=%d" % image_critic.critic_seed(3, 1, 2)]

def test_zct21_reuse_and_record_pruning(...):
    # sz._stills(tmp, 3); record {1: matching sha, 3: stale sha} written with _write_shots_seed_record
    assert movie._phase2_shots(args, env.cmd) == 0 and env.calls == []
    assert "critic: every Z-Image still of this run was reused; nothing to judge" in out
    # record mtime_ns and bytes unchanged
    # then: os.remove(images/panel_03.png) (what phase_redo_shots does); args.redo_panels = [3]; reply verdict(8)
    # -> entries[1] equals the old entry 1; entries[3] has a "critic" block and the new still_sha256

def test_zct22_zero_rounds_judges_without_redo(...):     # Review Focus 1; _zargs(tmp, critic_rounds=0)
    assert len(env.calls) == 1 and entries[2]["critic"]["status"] == "flagged"
    assert "critic: stopping the VLM for the Qwen redo" not in out and "critic: redo round" not in out
    # movie._print_zimage_critic_plan(args) prints ZIMAGE_CRITIC_DRY % (0, record)

def test_zct23_existing_panel_in_a_rendered_group_is_not_judged(...):  # Review Focus 2
    # sz._stills(tmp, 1) (panel 1 exists, no record); replies for panels 2 and 3 only
    assert env.calls[0][env.calls[0].index("--only") + 1] == "1,2,3"
    assert ("vlm_call", still_1) not in env.cd.log and set(entries) == {2, 3}

def test_zct24_stale_redo_dir_is_cleared(...):   # Review Focus 3
    # before the run: <work>/critic/redo1-group01/images.json = {"panels": [{"index": 2, "status": "ok"}]}
    #                 and an 8x8 <work>/critic/redo1-group01/panel_02.png
    # panel 2 scores 3; outcomes {(2, critic_seed(3, 1, 2)): "crash"}
    # -> images/panel_02.png bytes unchanged; entries[2]["critic"]["status"] == "flagged";
    #    last attempt note == "the edit failed"; neither stale file exists after the run
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_zimage_critic.py tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_qwen_stills.py`. Expected:
  - ZCT10 fails with return 2 and the old message;
  - ZCT11 fails on the help text;
  - ZCT13-ZCT24 fail with `AttributeError: ... '_zimage_stills_paths'` or `'ZIMAGE_CRITIC_DRY'`, or on missing records;
  - ZCT12 passes;
  - the edited ICT17, QST9 and QST12 fail on the new texts.
- [ ] **Implement in `bin/ltx-movie`** (all exact code shapes are in the spec):
  1. Copy verbatim from spec 2.4 the 7 constants and `_zimage_stills_paths`, at the placement given in **Files**.
  2. In `_phase2_shots`, apply spec 2.6:
     - compute `missing = _shots_missing_stills(args, panels)` once per group and use it in the `if not missing:` skip test;
     - add `rendered = []` and `rendered += [(k, n) for n in missing]` right after `rc = _stream_and_tee(group_cmd, log_path)`, whatever `rc` is;
     - add `if getattr(args, "critic", False): _zimage_critic(args, cmd, groups, rendered)   # zimage critic spec 2.6` after the loop and before `if failed:`.
     Leave every print unchanged.
  3. Right after `_phase2_shots`, copy verbatim from spec 2.5 `ZImageCriticUnavailable` and `_ZImageCriticRunner`. Right after them, copy verbatim from spec 2.6 `_zimage_critic`.
  4. In `_resolve_critic`, replace step 5 with the 3-line `if not args.shots:` block of spec 2.8. Change the docstring's spec reference to `(image critic spec 2.9; zimage critic spec 2.8)`.
  5. Replace the `--critic` help string with the spec 2.8 text, wrapped as adjacent string literals.
  6. Insert the spec 2.8 docstring paragraph between the Image critic paragraph and `Seed outpaint (docs/`, with a blank line on each side.
  7. Copy verbatim from spec 2.8 `_print_zimage_critic_plan`, placed before `_print_shots_stills_plan`. Call it right before the `return` of the `force_story` branch and as the last statement of `_print_shots_stills_plan`.
- [ ] **Run and confirm they pass:** run the same pytest command, then a second one with no `-k`: `python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_cast_refs.py tests/test_ltx_movie_extra_refs.py tests/test_ltx_movie_shots_zimage.py tests/test_ltx_movie_seed_outpaint.py tests/test_dialogue.py tests/test_image_critic.py`. Expected: all pass.
- [ ] **Run the full suite** with label `a3`. Expected `comm -13`: only `test_mut26`.
- [ ] **Commit:** `git add bin/ltx-movie tests/test_ltx_movie_zimage_critic.py tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_qwen_stills.py` then `git commit -m "feat: the image critic on Z-Image shots stills" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:**
- Only those 4 files are in the commit; the suite diff is only `test_mut26`.
- `python3 -c "print(chr(10) + 'import re' + chr(10) in open('bin/ltx-movie').read())"` prints `False`.
- The `_phase2_shots` diff adds only `missing`, `rendered` and the critic call.
- Covers ZC1 (the `_phase2_shots` part), ZC3-ZC8 (the CLI part), ZCT10-ZCT21, and Review Focus 1-3 (ZCT22-ZCT24).

---

### Task 4: A4 Compose offers the critic for Z-Image shots stills

**Files:**
- Modify: `movie_ui_lib.py`: `_rule_critic` (`:1205-1217`) and the `build_argv` shots branch (`:1070-1076`).
- Modify: `static/movie-ui/index.html`: one line after the `</div>` that closes `c-st-qwen-box` (`:125`), before `<label data-field="model">` (`:126`).
- Modify: `static/movie-ui/app.js`: `updateComposeButtons` (after the `show($("#c-st-critic-box"), ...)` line, `:719`), `composeFields` (after `if (qwenStills) { out.critic = ...; }`, `:596`) and `fillCompose` (after `$("#c-st-critic").checked = f.critic === true;`, `:1010`).
- Create: `tests/test_movie_ui_zimage_critic.py`
- Modify (spec 5.3): `tests/test_movie_ui_critic.py` (`RULE_12F` `:31-32`, `test_ict21` `:122`) and `tests/test_movie_ui_qwen_stills.py` (`RULE_12F` `:36-37`, `test_qst16` `:106`).

**Interfaces:**
- Consumes: the CLI accepts `--critic` with `--shots` alone (Task 3).
- Produces:
  - V1 rule 12f text `RULE_12F_NEW = "the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode without a seed image"`;
  - `build_argv` emits `--critic` right after `--shots` for an unseeded, non-Qwen-stills run with `critic is True`;
  - the DOM ids `c-zi-critic-box` and `c-zi-critic`.
  Task 8's `build_argv` edit appends after this `elif`.

- [ ] **Edit the existing tests (spec 5.3):** set both `RULE_12F` constants to the `RULE_12F_NEW` text. In `test_ict21`, change `:122` to `assert errors(critic=True, mode="shots") == []`. In `test_qst16`, change `:106` to `== []`. Leave `:121`, `:123`, `:101` and `:108` as they are.
- [ ] **Write the failing tests** in the new file. Header: `import movie_ui_testutil as mt`, `movie_ui_lib as lib`, `movie_ui_batch as batch`, `from test_movie_ui_critic import v1_env, UP  # noqa: F401`, `from test_movie_ui_qwen_stills import QS, STILLS_FAKE`, `from test_movie_ui_shots_zimage import _compose_page_code, _node, _page`, `from test_movie_ui_qwen_edit import _function`.

```python
RULE_12F_NEW = ("the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode "
                "without a seed image")
ZI_BOX = '<label id="c-zi-critic-box" hidden>'
JS_SHOW = '...'   # copy verbatim from spec 2.9 (updateComposeButtons line; three physical lines)
JS_FIELDS = '...' # spec 2.9 composeFields line
JS_FILL = '...'   # spec 2.9 fillCompose line

def test_zct30_rule_12f(v1_env):     # errors(**kw) = lib.validate_fields(mt.fields(ws, **kw), ws, state)
    assert errors(critic=True, mode="shots") == [] and errors(critic=True, **QS) == []
    assert errors(critic=True, mode="chained") == [RULE_12F_NEW]
    assert errors(critic=True, seed_upload=UP, mode="shots", seed_edit_model="as-is") == [RULE_12F_NEW]

def test_zct31_build_argv(v1_env):
    argv = lib.build_argv(mt.fields(mt.WS, action="movie", mode="shots", critic=True), mt.WS, state)
    assert argv[argv.index("--shots") + 1] == "--critic" and argv.count("--critic") == 1
    # critic=False -> "--critic" absent; mode="chained", critic=True -> absent

def test_zct32_page():
    html, js = _page()
    assert html.count('id="c-zi-critic-box"') == 1 and ZI_BOX in html
    tag = html[html.index(ZI_BOX):html.index(">", html.index(ZI_BOX)) + 1]; assert "data-field" not in tag
    assert html.index('id="c-st-qwen-box"') < html.index('id="c-zi-critic-box"') < html.index('<label data-field="model">')
    for head, line in (("  function updateComposeButtons() {", JS_SHOW), ("  function composeFields(action) {", JS_FIELDS),
                       ("  function fillCompose(fields) {", JS_FILL)):
        assert js.count(line) == 1 and line in _function(js, head)
    assert js.count('$("#c-critic").checked') == 2

def test_zct33_compose_and_fill_in_node():   # _compose_page_code() + STILLS_FAKE + script
    # S.options = {supported: {qwen_stills: true}}; S.composeStillsEngine = "zimage"; size radio; c-zi-critic ticked
    # -> composeFields("movie").critic: ticked true; unticked false; folder radio false; chained false;
    #    S.options.supported.critic = false -> false
    # fillCompose({mode: "shots", seed_upload: null, critic: true}) -> $("#c-zi-critic").checked true
    # fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", critic: true}) -> false
    assert _node(script) == [True, False, False, False, False, True, False]

def test_zct34_batch_merge_facts(v1_env):
    orig = mt.fields(mt.WS, action="movie", mode="shots", critic=True, qwen_stills_model=None)
    fork = lambda s: batch.merge(orig, {"settings": s, "prompt": {}}, "s1", None, mt.WS)[1]
    assert fork({"narrative": "A new night."})["critic"] is True     # and V1 of that fork (ws/state of v1_env) == []
    assert fork({"width": 960})["critic"] is False and fork({"mode": "chained"})["critic"] is False
    up = fork({"seed_upload": UP}); assert up["critic"] is True and RULE_12F_NEW in v1(up)
    src = open(os.path.join(mt.WS, "movie_ui_batch.py"), encoding="utf-8").read()
    assert src.count("seed_conform") == 2 and "image_critic" not in src

def test_zct35_hidden_zimage_box_never_leaks():   # Review Focus 5; c-zi-critic ticked, c-critic and c-st-critic unticked
    # seed radio + S.seedUpload = "u.png" (S.composeEngine "qwen") -> critic false
    # shots, size radio, S.composeStillsEngine = "qwen", supported.qwen_stills true -> critic false (Qwen branch wins)
    assert _node(script) == [False, False]
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_zimage_critic.py tests/test_movie_ui_critic.py tests/test_movie_ui_qwen_stills.py`. Expected:
  - ZCT30 and the edited ICT21/QST16 fail on the old 12f text and condition;
  - ZCT31 fails because `--critic` is absent;
  - ZCT32 fails because the box is missing;
  - ZCT33 fails on `[False, ...]`;
  - ZCT34 fails on the V1 assertions;
  - ZCT35 passes (it pins the guard).
- [ ] **Implement:**
  - Replace `_rule_critic`'s condition, message and docstring, copying verbatim from spec 2.9.
  - Add the `elif not fields["seed_upload"] and fields.get("critic") is True: argv.append("--critic")` branch to the Qwen-stills `if` in the shots branch (spec 2.9).
  - Insert the spec 2.9 html line with 4-space indentation, matching its sibling labels.
  - Insert the three spec 2.9 app.js additions at the anchors given in **Files**.
- [ ] **Run and confirm they pass:** the same command, plus `tests/test_movie_ui_shots_zimage.py tests/test_movie_ui_seedgen.py tests/test_movie_ui_batch.py tests/test_movie_ui_batch_zimage.py`. Expected: all pass, including ICT23, QST19, QST21 and QST Review Focus 2.
- [ ] **Run the full suite** with label `a4`. Expected `comm -13`: only `test_mut26`.
- [ ] **Commit:** `git add movie_ui_lib.py static/movie-ui/index.html static/movie-ui/app.js tests/test_movie_ui_zimage_critic.py tests/test_movie_ui_critic.py tests/test_movie_ui_qwen_stills.py` then `git commit -m "feat: Compose offers the critic for Z-Image shots stills" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:**
- `movie_ui_batch.py` is not in the commit, and `c-critic-box` / `c-st-critic-box` are unchanged (`git diff HEAD~1 -- static/movie-ui/index.html` adds exactly one line).
- `git diff --stat` shows no other files. `node --check static/movie-ui/app.js` passes.
- Covers ZC8 (the UI part), the 2.10 batch facts, ZCT30-ZCT34 and Review Focus 5 (ZCT35).

---

### Task 5: B1 contact variants of the shots rules and checks

**Files:**
- Modify `character_lib.py`:
  - new constants after `SHOTS_REWRITE_TEMPLATE` (`:216-226`);
  - `build_cast_block` (`:961-969`);
  - `shots_violations` (`:1231-1300`; S7 block `:1282-1290`, S8 loop `:1291-1300`);
  - `shots_rewrite_block` (`:1373-1410`).
- Modify `story_engine.py`:
  - `StoryContext` (`:101-105`);
  - `SHOTS_CONTACT_MODE_RULES` after `MODE_RULES` (`:501-508`);
  - the selection at `:1328`;
  - `normalize_plan` after the `plan = {...}` literal (`:1489-1494`);
  - `SHOTS_PANEL_RULES_CONTACT` and `PLAN_ALLOW_CONTACT_NOTE` after `SHOTS_PANEL_RULES` (`:3197-3199`);
  - `KEY_LINE_TEMPLATES["shots_motion_contact"]` after `"shots_motion"` (`:3272-3277`);
  - the `shots_violations` calls at `:4317`, `:5781` and `:5830`;
  - the panel rules at `:4362`;
  - the key-line branch after `shots_image_seeded` (`:4406-4407`);
  - `recheck` after the `ctx = ctx._replace(panels=...)` block (`:5752-5758`).
- Create: `tests/test_allow_contact.py` (ACT1, ACT1b, ACT2-ACT7, ACT7b, ACT7d)
- Modify (spec 5.3): `tests/test_location_story.py::test_ls13_story_context_defaults` (`:135-137`) and `tests/test_soft_panel_count.py::test_spt1a_engine_constants` (`:179-182`).

**Interfaces:**
- Produces in `character_lib`:
  - `shots_violations(text, panels, expected_panels, members, narration=True, ignore_facing=False, speaking_actions=1, allow_contact=False)`;
  - `build_cast_block(members, shots=False, allow_contact=False)`;
  - `shots_rewrite_block(violations, panels, allow_contact=False)`;
  - the constants `SHOTS_CAST_RULE_THREE`, `SHOTS_CAST_RULE_THREE_CONTACT`, `SHOTS_CAST_RULE_FOUR`, `SHOTS_CAST_RULE_FOUR_CONTACT`, `SHOTS_CAST_BLOCK_RULES_CONTACT`, `SHOTS_REWRITE_SPLIT_SENTENCE` and `SHOTS_REWRITE_TEMPLATE_CONTACT`.
- Produces in `story_engine`:
  - `StoryContext` with last field `allow_contact` (default `False`);
  - `SHOTS_CONTACT_MODE_RULES`, `SHOTS_PANEL_RULES_CONTACT`, `PLAN_ALLOW_CONTACT_NOTE` and `KEY_LINE_TEMPLATES["shots_motion_contact"]`;
  - `plan["allow_contact"] = True`, written only when it is on.
- Task 6 passes `allow_contact` into these functions, and Task 7 reads `plan["allow_contact"]`.

- [ ] **Edit the existing tests (spec 5.3):** in `test_ls13`, use the two asserts given verbatim in spec 5.3. In `test_spt1a`, set `_fields[-4:] == ("panels_target", "length", "locations", "allow_contact")` and add `"allow_contact": False` to the defaults dict.
- [ ] **Write the failing tests** in `tests/test_allow_contact.py`:
  - Load `story_engine` as `se = _load("story_engine_for_allow_contact", "story_engine.py")`, the `tests/test_shots_image_beat.py` pattern. Define `WS` and `_load(name, rel)` exactly as that file does (`sys.path` gets `WS` and `WS/tests`). Then `import character_lib`, `import inspect`, `import story_engine_testutil as seu`, `import test_shots_mode as sm` and `from test_shots_mode import lib_dir  # noqa: F401`.
  - Fixtures: `story_env` (`seu.set_story_env`) and `ws` (`seu.make_ws`).
  - Contact substrings, which contain no W1/W2/@@ token: `CONTACT_LINE = "ONE sentence naming BOTH characters of this shot by their referring phrases and the ONE exchange between them during these"` and `SOLO_LINE = "ONE sentence naming ONE character by their referring phrase and the ONE physical action they perform during these"`.
  - The ACT1 fixture is `sm.SHOTS_OK` with three `sm._variant` edits: panel 1 Motion `The ronin pushes the woman in grey behind him with his left arm.`, panel 2 Motion `The ronin pushes the bearded robber back into the ferns with both hands.`, panel 3 Motion `The ronin raises his sword; he steps forward.`. Each keeps its `The camera stays static.`. "The bearded robber" is the non-catalog roster character, standing in for the spec's "the masked bandit" (fixture text is the implementer's per spec 9). Verified at `9771d1b`: the default call gives exactly `[p1 S8, p2 S7, p2 S8, p2 S10, p3 S5]`.

```python
def test_act1_violations_skip_s7_s8_only(tmp_path, lib_dir):
    members = sm._cast_kyra_ronin(lib_dir); panels = sm._panels(tmp_path, TEXT)
    off = character_lib.shots_violations(TEXT, panels, 3, members)
    on = character_lib.shots_violations(TEXT, panels, 3, members, allow_contact=True)
    assert [v.split(":")[1].split()[0] for v in off] == ["S8", "S7", "S8", "S10", "S5"]
    assert on == [v for v in off if ": S7 " not in v and ": S8 " not in v]

def test_act1b_robust_engine_catalog_vs_roster_contact(ws, story_env):
    seu.ronin(story_env["lib"]); members = character_lib.resolve_cast([(None, "ronin")])
    ctx = seu.make_ctx(se, ws, mode="shots", members=members, allow_contact=True)
    # raw = seu.plan_json("shots", 3); raw["beats"][0]["cast"] = ["c1", "c2"]   (c1 -> ronin, c2 "the old monk", no cast_name)
    # parts as tests/test_dialogue.py _story; panel 1 reply "motion": "The ronin shoves the old monk back against the
    #   harbour wall with both hands. The camera stays static."; write se.assemble(...) to story.md; text, parsed = se._read_story
    assert CONTACT_LINE in se.build_panel_prompt(ctx, plan, parts, 1)
    lib = se._character_lib(ws)
    hard, adv = se.split_shots(lib.shots_violations(text, parsed, 3, members, True, ignore_facing=True,
                                                    allow_contact=True), ctx)
    assert not [v for v in hard + adv if ": S7 " in v or ": S8 " in v]
    hard, adv = se.split_shots(lib.shots_violations(text, parsed, 3, members, True, ignore_facing=True), ctx)
    assert any(": S8 " in v for v in adv) and not any(": S8 " in v for v in hard)

def test_act2_cast_block_and_rewrite_constants(lib_dir):
    c = character_lib; members = sm._cast_kyra_ronin(lib_dir)
    assert (c.SHOTS_CAST_BLOCK_RULES.count(c.SHOTS_CAST_RULE_THREE), c.SHOTS_CAST_BLOCK_RULES.count(c.SHOTS_CAST_RULE_FOUR),
            c.SHOTS_REWRITE_TEMPLATE.count(c.SHOTS_REWRITE_SPLIT_SENTENCE)) == (1, 1, 1)
    assert c.SHOTS_CAST_BLOCK_RULES_CONTACT == c.SHOTS_CAST_BLOCK_RULES.replace(
        c.SHOTS_CAST_RULE_THREE, c.SHOTS_CAST_RULE_THREE_CONTACT).replace(c.SHOTS_CAST_RULE_FOUR, c.SHOTS_CAST_RULE_FOUR_CONTACT)
    # contains both *_CONTACT rules and neither default rule
    assert c.build_cast_block(members, shots=True, allow_contact=True).endswith(c.SHOTS_CAST_BLOCK_RULES_CONTACT)
    assert c.build_cast_block(members, shots=True).endswith(c.SHOTS_CAST_BLOCK_RULES)
    assert c.build_cast_block(members, allow_contact=True) == c.build_cast_block(members)
    v = ["panel 1: S8 contact: Motion: 'pushes' acts on 'the bearded robber'; two people touching on screen"]
    assert "wind-up" not in c.shots_rewrite_block(v, 3, allow_contact=True) and "wind-up" in c.shots_rewrite_block(v, 3)

def test_act3_story_context_field(ws):
    assert se.StoryContext._fields[-1] == "allow_contact" and seu.make_ctx(se, ws).allow_contact is False

def test_act4_plan_prompt_rules(ws):
    on = se.build_plan_prompt(seu.make_ctx(se, ws, mode="shots", allow_contact=True), [], [])
    off = se.build_plan_prompt(seu.make_ctx(se, ws, mode="shots"), [], [])
    assert se.SHOTS_CONTACT_MODE_RULES in on and se.MODE_RULES["shots"] not in on
    assert se.MODE_RULES["shots"] in off and se.SHOTS_CONTACT_MODE_RULES not in off
    assert se.MODE_RULES["chained"] in se.build_plan_prompt(seu.make_ctx(se, ws, allow_contact=True), [], [])

def test_act5_panel_prompt_rules_and_key_line(ws):
    # uncast ctx (members=[], panels=4); raw = seu.plan_json("shots", 4), raw["beats"][2]["speaker"] = "c1";
    # plan = se.normalize_plan(ctx, raw)[0]; then append {"id": "c3", "phrase": "the masked bandit",
    #   "descriptor": "a wiry man in a black mask and a torn grey cloak", "cast_name": "kyra"} to plan["cast"];
    # beats casts: 1 ["c1","c2"], 2 ["c1"], 3 ["c1","c2"] (speaks), 4 ["c3","c2"]
    #   (beats 1-3 have no cast_name; beat 4 has one)
    # parts: the tests/test_shots_image_beat.py _parts pattern (a speaking panel gets "dialogue")
    for k in (1, 4): assert se.SHOTS_PANEL_RULES_CONTACT in p_on[k] and CONTACT_LINE in p_on[k]
    for k in (2, 3): assert SOLO_LINE in p_on[k] and CONTACT_LINE not in p_on[k]
    for k in (1, 2, 3, 4): assert se.SHOTS_PANEL_RULES in p_off[k] and SOLO_LINE in p_off[k]

def test_act6_engine_call_sites():
    src = open(os.path.join(WS, "story_engine.py"), encoding="utf-8").read()
    assert src.count("allow_contact=ctx.allow_contact") == 3
    assert "allow_contact" not in inspect.getsource(se.plan_free_report)

def test_act7_plan_records_only_when_on(ws):
    raw = seu.plan_json("shots", 3)
    on = se.normalize_plan(seu.make_ctx(se, ws, mode="shots", allow_contact=True), raw)[0]
    off = se.normalize_plan(seu.make_ctx(se, ws, mode="shots", allow_contact=False), raw)[0]
    assert on["allow_contact"] is True and "allow_contact" not in off
    assert list(off) == list(se.normalize_plan(seu.make_ctx(se, ws, mode="shots"), raw)[0])

def test_act7b_recheck_keeps_the_plan_contact(ws, story_env, monkeypatch, capsys):
    # ctx_on = make_ctx(se, ws, mode="shots", allow_contact=True); raw beats[0]["cast"] = ["c1", "c2"];
    # plan = normalize_plan(ctx_on, raw)[0]; panel 1 motion "The courier shoves the old monk back against the harbour
    #   wall with both hands. The camera stays static."; write story.md (se.assemble) and plan.json
    real = se._character_lib(ws); orig = real.shots_violations; seen = []
    monkeypatch.setattr(se, "_character_lib", lambda _ws: real)   # _character_lib re-executes the module (load_module)
    monkeypatch.setattr(real, "shots_violations", lambda *a, **kw: seen.append(kw.get("allow_contact")) or orig(*a, **kw))
    ctx_off = ctx_on._replace(allow_contact=False)
    _rc, adv = se.recheck(ctx_off, lambda *a: [])
    assert capsys.readouterr().out.count(se.PLAN_ALLOW_CONTACT_NOTE) == 1
    assert seen and set(seen) == {True} and not [a for a in adv if ": S8 " in a]
    # rewrite plan.json without the key -> no note, set(seen) == {False}, an S8 advisory present
    # ctx_on with the key present -> no note

def test_act7d_non_bool_plan_flag_stays_off(...):   # Review Focus 4; same setup, plan.json "allow_contact": 1
    # recheck(ctx_off): no PLAN_ALLOW_CONTACT_NOTE; set(seen) == {False}; an S8 advisory present
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py tests/test_location_story.py tests/test_soft_panel_count.py`. Expected: `AttributeError` for the new constants, `TypeError: ... unexpected keyword argument 'allow_contact'` for `make_ctx`/`StoryContext` and `shots_violations`, and assertion failures in `test_ls13`/`test_spt1a`. ACT7d may pass by accident before the change (nothing reads the key yet); it must still pass after.
- [ ] **Implement `character_lib.py`:**
  - copy verbatim from spec 3.2 the seven new constants, after `SHOTS_REWRITE_TEMPLATE`;
  - add `allow_contact=False` as the last parameter of `shots_violations`;
  - wrap the S7 block (`found = find_phrases(...)` through its `out.append(...)`, which stays inside `if members:`) in `if not allow_contact:`;
  - wrap the S8 `for label, key in ...` loop in `if not allow_contact:`;
  - append the spec 3.2 docstring sentence;
  - apply the spec 3.2 `build_cast_block` and `shots_rewrite_block` changes.
  Do not touch the source of any existing constant.
- [ ] **Implement `story_engine.py`:**
  - add the `StoryContext` field and defaults `(True, None, None, None, (), False)`;
  - copy verbatim from spec 3.3 `SHOTS_CONTACT_MODE_RULES`, `SHOTS_PANEL_RULES_CONTACT`, `PLAN_ALLOW_CONTACT_NOTE` and the `"shots_motion_contact"` entry;
  - apply the three selections of spec 3.3: at `:1328`, at `:4362`, and the new `elif` before the generic `else`;
  - add `allow_contact=ctx.allow_contact` to the calls at `:4317`, `:5781` and `:5830` only (not `:5717`);
  - add the `recheck` block and the `normalize_plan` block of spec 3.3.
- [ ] **Run and confirm they pass:** the same command, plus `tests/test_shots_mode.py tests/test_story_engine.py tests/test_dialogue.py tests/test_shot_format.py tests/test_chained_end_frames.py tests/test_character_lib.py tests/test_shots_image_beat.py tests/test_writer_pacing.py`. Expected: all pass, except `test_story_engine.py::test_rst62...` (a baseline failure).
- [ ] **Run the full suite** with label `b1`. Expected `comm -13`: only `test_mut26`.
- [ ] **Commit:** `git add character_lib.py story_engine.py tests/test_allow_contact.py tests/test_location_story.py tests/test_soft_panel_count.py` then `git commit -m "feat: contact variants of the shots rules and checks" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:**
- In `git diff HEAD~1 -- character_lib.py story_engine.py`, no `-` line falls inside the `MODE_RULES`, `SHOTS_PANEL_RULES`, `KEY_LINE_TEMPLATES["shots_motion"]`, `SHOTS_CAST_BLOCK_RULES` or `SHOTS_REWRITE_TEMPLATE` literals.
- `test_ct4`, `test_s31`/`test_s97` and `test_sft1b` pass.
- Covers AC1 (the engine part), AC2, AC3 (planner, panel writer, key line, cast block, rewrite), AC4 (the plan part), AC7, ACT1, ACT1b, ACT2-ACT7, ACT7b, and Review Focus 4 (the engine part).

---

### Task 6: B2 `ltx-movie --allow-contact`

**Files:**
- Modify `bin/ltx-movie`:
  - the docstring: a paragraph after the Z-Image critic paragraph from Task 3;
  - `SHOTS_CONTACT_REPLACEMENTS` and `ALLOW_CONTACT_RERUN_HINT` after `STORY_PROMPT_TEMPLATE_SHOTS` (ends near `:381`);
  - `build_story_prompt` (`:394-413`) and its 3 callers (`:2264`, `:2426`, `:4793`);
  - the parser, after `--redo` (`:597-601`);
  - `_resolve_allow_contact` after `_resolve_shots` (`:1885`);
  - the `main` call right after the `rc = _resolve_shots(args)` / `if rc: return rc` lines (`:5061-5063`);
  - `build_cast_block` at `:1180`;
  - `_shots_check` (`:2727`) and its callers (`:2761`, `:2823`);
  - `shots_rewrite_block` at `:2801`;
  - the hint in `_phase1_shots_finish` (`:2763-2769`);
  - `_story_context` (`:2454-2467`).
- Test: `tests/test_allow_contact.py` (append ACT7c, ACT8, ACT9, ACT10 and ACT10b; add `import test_ltx_movie_shots_seed as sse`, `from test_ltx_movie_shots_seed import clean_env  # noqa: F401`, `from test_ltx_movie_zimage_critic import DOC_ZIMAGE`, `movie = sse.movie`)

**Interfaces:**
- Consumes: Task 5's `allow_contact` parameters and `StoryContext.allow_contact`, and Task 3's docstring paragraph (the anchor).
- Produces:
  - the flag `--allow-contact` (`args.allow_contact`, default `False`; the help is in spec 3.4);
  - `_resolve_allow_contact(args) -> 0 | 2`;
  - `SHOTS_CONTACT_REPLACEMENTS`;
  - `ALLOW_CONTACT_RERUN_HINT = "Hint: if this story was written with --allow-contact, pass --allow-contact again."`;
  - `build_story_prompt(narrative, story_id, panels, no_stills=False, seed_image=False, *, seconds, cast_block=None, shots=False, allow_contact=False)`;
  - `_shots_check(lib, story_md, expected_panels, members, repair=False, allow_contact=False)`.
  Task 8's help fixture lists `--allow-contact`.

- [ ] **Write the failing tests** (append):

```python
NEEDS_SHOTS = ("Error: --allow-contact needs --shots: it lifts the shots-mode rule that two people never touch on "
               "screen\n")
HELP_CONTACT = "..."   # copy verbatim from spec 3.4 parser help (joined literals)
DOC_CONTACT = "..."    # spec 3.4 docstring paragraph, normalised
HINT = "Hint: if this story was written with --allow-contact, pass --allow-contact again."

def test_act7c_replan_without_the_flag_drops_contact(ws, clean_env):
    # story_dir holds an old plan.json with "allow_contact": true
    assert "allow_contact" not in se.normalize_plan(seu.make_ctx(se, ws, mode="shots"), seu.plan_json("shots", 3))[0]
    args = sse._parse("--shots", "--panels", "3"); args.allow_contact = False
    assert movie._story_context(args).allow_contact is False

def test_act8_resolve_and_help(clean_env, capsys):
    assert movie.main(["n", "--story-id", "s1", "--dry-run", "--allow-contact"]) == 2
    assert capsys.readouterr().err == NEEDS_SHOTS
    assert movie._resolve_allow_contact(sse._parse("--shots", "--allow-contact")) == 0   # no --character needed
    assert " ".join(movie.build_parser()._option_string_actions["--allow-contact"].help.split()) == HELP_CONTACT
    doc = " ".join(movie.__doc__.split())
    assert doc.index(DOC_ZIMAGE) < doc.index(DOC_CONTACT) < doc.index("Seed outpaint (docs/")

def test_act9_legacy_template(monkeypatch):
    on = movie.build_story_prompt("n", "s1", 4, shots=True, seconds="6", allow_contact=True)
    for old, new in movie.SHOTS_CONTACT_REPLACEMENTS:
        assert on.count(new.replace("{seconds}", "6")) == 1 and old.replace("{seconds}", "6") not in on
    assert movie.build_story_prompt("n", "s1", 4, shots=True, seconds="6", allow_contact=False) == \
        movie.build_story_prompt("n", "s1", 4, shots=True, seconds="6")
    assert movie.build_story_prompt("n", "s1", 4, seconds="6", allow_contact=True) == \
        movie.build_story_prompt("n", "s1", 4, seconds="6")
    monkeypatch.setattr(movie, "STORY_PROMPT_TEMPLATE_SHOTS",
                        movie.STORY_PROMPT_TEMPLATE_SHOTS.replace(movie.SHOTS_CONTACT_REPLACEMENTS[2][0], ""))
    with pytest.raises(ValueError) as e:
        movie.build_story_prompt("n", "s1", 4, shots=True, seconds="6", allow_contact=True)
    assert str(e.value).startswith("the shots story template no longer has exactly one")

def test_act10_ltx_movie_passes_the_flag(clean_env):
    src = open(os.path.join(WS, "bin", "ltx-movie"), encoding="utf-8").read()
    assert src.count('allow_contact=getattr(args, "allow_contact", False)') == 7
    args = sse._parse("--shots", "--panels", "3"); args.allow_contact = True
    assert movie._story_context(args).allow_contact is True

def test_act10b_legacy_rerun_hint(tmp_path, capsys):
    # story = sm._variant("Motion: The ronin offers his open hand to the woman in grey.",
    #                     "Motion: The ronin pushes the woman in grey behind him with his left arm.")
    # args = sse._parse("--shots", "--story-legacy", "--no-review"); args.panels = 3; args.cast_members = []
    assert movie._phase1_shots_finish(args, md, None) == 2
    assert capsys.readouterr().err.splitlines()[-1] == HINT
    args.allow_contact = True
    assert movie._phase1_shots_finish(args, md, None) != 2 and "Hint: if this story" not in capsys.readouterr().err
    # S5-only story ("The ronin raises his sword; he steps forward."), allow_contact False -> 2, no "Hint: if this story"
    assert open(os.path.join(WS, "bin", "ltx-movie"), encoding="utf-8").read().count("ALLOW_CONTACT_RERUN_HINT") == 2
```

- [ ] **Run them and confirm they fail:** `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py -k "act7c or act8 or act9 or act10"`. Expected: argparse `SystemExit: 2` on `--allow-contact`, `AttributeError` for `_resolve_allow_contact` and `SHOTS_CONTACT_REPLACEMENTS`, `TypeError` for the `allow_contact` kwarg, and the count is 0, not 7.
- [ ] **Implement** (copy every literal and code shape verbatim from spec 3.4):
  - the parser entry, `_resolve_allow_contact` and its `main` call with the `rc = ...; if rc: return rc` shape right after `_resolve_shots`;
  - `SHOTS_CONTACT_REPLACEMENTS` and `ALLOW_CONTACT_RERUN_HINT`;
  - `build_story_prompt`'s new last kwarg and its replacement loop placed before `rendered = template.format(...)`;
  - `allow_contact=getattr(args, "allow_contact", False)` at exactly 7 sites: 3 `build_story_prompt` calls, `build_cast_block`, 2 `_shots_check` calls and `shots_rewrite_block`;
  - `_shots_check`'s new kwarg, passed to `lib.shots_violations`;
  - the 3-line hint block after the `Hand-edit ...` print and before `return 2`;
  - `allow_contact=bool(getattr(args, "allow_contact", False))` as the last keyword of `engine.StoryContext(...)`;
  - the docstring paragraph after the Z-Image critic paragraph.
- [ ] **Run and confirm they pass:** run `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py`, then a second command with no `-k`: `python3 -m pytest -q -p no:cacheprovider tests/test_shots_mode.py tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_qwen_stills.py tests/test_ltx_movie_cast_refs.py tests/test_ltx_movie_extra_refs.py tests/test_ltx_movie_zimage_critic.py tests/test_dialogue.py tests/test_movie_ui_builder.py`. Expected: all pass except `test_mut26` (red by design).
- [ ] **Run the full suite** with label `b2`. Expected `comm -13`: only `test_mut26`.
- [ ] **Commit:** `git add bin/ltx-movie tests/test_allow_contact.py` then `git commit -m "feat: ltx-movie --allow-contact" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:**
- `test_s31`/`test_s97` (template length 922) still pass.
- `bin/ltx-movie --help` lists `--allow-contact`.
- `python3 bin/ltx-movie n --story-id zc-dry --dry-run --allow-contact` exits 2 with `NEEDS_SHOTS`, and writes nothing.
- Covers AC3 (the legacy template and cast block), AC5 (the CLI part), AC7 (`--force-story` drops it), AC8, ACT7c, ACT8, ACT9, ACT10 and ACT10b.

---

### Task 7: B3 iterate-story replays `--allow-contact`

**Files:**
- Modify: `bin/iterate-story:266-267` (`build_engine_cmd` shots branch)
- Test: `tests/test_allow_contact.py` (append ACT11; load `bin/iterate-story` with `importlib.machinery.SourceFileLoader("iterate_story_for_allow_contact", ...)`, the `tests/test_iterate_story.py:26` pattern)

**Interfaces:**
- Consumes: plan.json `"allow_contact": true` (Task 5).
- Produces: `build_engine_cmd(story_id, plan, ...)` appends `--allow-contact` right after `--shots` iff `plan.get("allow_contact") is True`.

- [ ] **Write the failing test:**

```python
def test_act11_iterate_story():
    plan = dict(seu.plan_json("shots", 3), mode="shots", narrative="n", panels=3, seed_image=None, goal=None)
    cmd = iterate.build_engine_cmd("s", dict(plan, allow_contact=True))
    assert cmd[cmd.index("--shots") + 1] == "--allow-contact"
    for value in (None, False, 1, "true"):                     # None = key absent; 1 and "true": Review Focus 4
        p = dict(plan) if value is None else dict(plan, allow_contact=value)
        assert "--allow-contact" not in iterate.build_engine_cmd("s", p), value
    assert "--allow-contact" not in iterate.build_engine_cmd("s", dict(plan, mode="chained", allow_contact=True))
```

- [ ] **Run it and confirm it fails:** `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py -k act11`. Expected: `ValueError: '--allow-contact' is not in list` / assertion failure.
- [ ] **Implement:** change the shots branch to the 4-line form of spec 3.5. Copy verbatim, including the `# allow contact spec 3.5` comment.
- [ ] **Run and confirm it passes:** `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py tests/test_iterate_story.py`. Expected: all pass.
- [ ] **Run the full suite** with label `b3`. Expected `comm -13`: only `test_mut26`.
- [ ] **Commit:** `git add bin/iterate-story tests/test_allow_contact.py` then `git commit -m "feat: iterate-story replays --allow-contact" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:** The diff of `bin/iterate-story` is exactly 2 added lines. Covers AC4 (the replay part), ACT11 and Review Focus 4 (the replay part).

---

### Task 8: B4 Compose and batches carry `allow_contact`

**Files:**
- Modify `movie_ui_lib.py`:
  - `DEFAULT_FIELDS` (`:966`, the `"story_legacy"` line);
  - `FIELD_FLAGS` (after `("shots", ("--shots",)),`, in the middle of line `:978`);
  - `_rule_allow_contact` after `_rule_qwen_stills`;
  - `validate_fields` (after the `# 12h` line, `:1731`);
  - the end of the `build_argv` shots branch.
- Modify `movie_ui_batch.py`: `FIELD_LEVELS` (`:49`, the `"judge": "replan",` line) and `merge` (`:249-250`).
- Modify `static/movie-ui/index.html`: a line after `    </select></label>` (Mode, `:114`), before `<label>Stills engine` (`:115`).
- Modify `static/movie-ui/app.js`:
  - `updateComposeButtons` (after `show($("#c-check-seams-box"), mode === "chained");`);
  - `composeFields` (after the `out` literal's `};`);
  - `fillCompose` (after `$("#c-judge").checked = Boolean(f.judge);`);
  - `BATCH_SETTINGS` (`:1356-1366`), `BATCH_CONTROLS` (`:1368-1373`) and the `settingControl` checkbox list (`:1536`).
- Modify: `tests/fixtures/movie_ui/ltx-movie-help-current.txt` (4 lines after the `--redo` block, after the line `                        panels; every other panel is reused`).
- Test: `tests/test_allow_contact.py` (append ACT20-ACT23; add `import movie_ui_testutil as mt`, `movie_ui_lib as lib`, `movie_ui_batch as batch`, `from test_movie_ui_critic import v1_env  # noqa: F401`, and the node helpers as in Task 4).
- Modify (spec 5.3 Part B count edits): `tests/test_movie_ui_builder.py::test_mut3`, `tests/test_movie_ui_http.py::test_mu14`, `tests/test_location_ui.py::test_lu10`, `tests/test_movie_ui_shots_seed.py` (`FLAGS` and `test_set21`), `tests/test_movie_ui_qwen_edit.py` (`test_qet33` and `test_qet37`), `tests/test_movie_ui_extra_refs.py::test_xrt19`, `tests/test_movie_ui_batch.py` (`EXPECTED_LEVELS` and `:80`) and `tests/test_movie_ui_seed_loras.py::test_cl_t34` (the literal only).
- Modify (**not in spec 5.3; forced by the 3.7 placements**): `tests/test_movie_ui_shots_zimage.py`, the constants `ENGINE_HTML` (`:30-32`) and `BUTTONS_ENGINE` (`:33-35`) used by `test_sz14_the_page`.

**Interfaces:**
- Consumes: the CLI flag `--allow-contact` (Task 6) and the Task 4 `elif` in `build_argv`.
- Produces:
  - `DEFAULT_FIELDS["allow_contact"] = False` (38 keys, placed right after `"judge"`);
  - `FIELD_FLAGS` entry `("allow_contact", ("--allow-contact",))` right after `shots` (36 entries);
  - `_rule_allow_contact(fields)` (V1 rule 12i, texts `allow contact must be true or false` and `allow contact needs shots mode`);
  - `batch.FIELD_LEVELS["allow_contact"] = "replan"` (33 keys);
  - `merge` clears `allow_contact` on `mode != "shots"`;
  - the DOM ids `c-allow-contact-box` and `c-allow-contact`.

- [ ] **Edit the existing tests (spec 5.3 Part B):**
  - `test_mut3`: add `"--allow-contact"` to the `current - old` set and change `len(supported) == 35` to `36`.
  - `test_mu14` `:225`, `test_lu10` `:267`, `test_set21` `:158` and `test_qet33` `:118`: change `35` to `36`.
  - `tests/test_movie_ui_shots_seed.py`: add `"--allow-contact"` to `FLAGS`.
  - `test_xrt19`: change `:60` `37` to `38` and `:63` `35` to `36`.
  - `tests/test_movie_ui_batch.py`: add `"allow_contact": "replan"` after `"judge": "replan",` in `EXPECTED_LEVELS`, and change `:80` to `(33, 5, 38)`.
  - `test_qet37` `:356`: change to `(33, 5, 38)`.
  - `test_cl_t34`: add `"allow_contact": "replan"` after `"judge": "replan",` in the `FIELD_LEVELS` literal. Leave the sha alone.
  - `test_sz14`: `ENGINE_HTML` becomes the old text with the 3.7 html line (4-space indent, ending `\n`) inserted between `    </select></label>\n` and `    <label>Stills engine`. `BUTTONS_ENGINE` becomes the old text with the 3.7 `show($("#c-allow-contact-box"), ...)` line (4-space indent, ending `\n`) inserted after its first line.
- [ ] **Write the failing tests** (append):

```python
CONTACT_HTML = '...'   # copy verbatim from spec 3.7 index.html line
JS_CONTACT = ('...',)  # the 4 spec 3.7 additions: updateComposeButtons, composeFields, fillCompose lines
                       # (BATCH_* edits are checked separately)

def test_act20_fields_flags_argv_v1(v1_env):
    # state, ws = v1_env["state"], v1_env["ws"]; errors(**kw) = lib.validate_fields(mt.fields(ws, **kw), ws, state)
    keys = list(lib.DEFAULT_FIELDS); flags = [k for k, _f in lib.FIELD_FLAGS]
    assert lib.DEFAULT_FIELDS["allow_contact"] is False and keys[keys.index("judge") + 1] == "allow_contact"
    assert flags[flags.index("shots") + 1] == "allow_contact"
    assert dict(lib.FIELD_FLAGS)["allow_contact"] == ("--allow-contact",)
    argv = lib.build_argv(mt.fields(mt.WS, action="movie", mode="shots", critic=True, allow_contact=True), mt.WS, state)
    assert argv[argv.index("--shots"):argv.index("--shots") + 3] == ["--shots", "--critic", "--allow-contact"]
    assert argv[-1] == "--no-review"
    assert "--allow-contact" not in lib.build_argv(mt.fields(mt.WS, action="movie", mode="shots"), mt.WS, state)
    assert errors(mode="shots", allow_contact="yes") == ["allow contact must be true or false"]
    assert errors(mode="chained", allow_contact=True) == ["allow contact needs shots mode"]
    assert errors(mode="shots", allow_contact=True) == []
    # old = lib.parse_help_flags(<fixtures>/ltx-movie-help-old.txt)
    assert lib.supported_map(old)["allow_contact"] is False

def test_act21_page():
    html, js = _page()
    assert html.count('id="c-allow-contact-box"') == 1 and html.count('id="c-allow-contact"') == 1
    assert html.count(CONTACT_HTML) == 1 and 'data-field' not in CONTACT_HTML and " hidden>" in CONTACT_HTML
    assert html.index('id="c-mode"') < html.index('id="c-allow-contact-box"') < html.index('id="c-engine"')
    for line in JS_CONTACT: assert js.count(line) == 1, line
    assert '["judge", "Judge with Claude"], ["allow_contact", "Allow contact"]]]' in js
    assert 'judge: "#c-judge", allow_contact: "#c-allow-contact"' in js
    assert '["no_low_ram", "auto_lora", "story_legacy", "judge", "allow_contact"]' in js

def test_act22_compose_and_fill_in_node():   # _compose_page_code() + STILLS_FAKE + script
    # shots + ticked -> true; chained + ticked -> false; supported.allow_contact === false -> false;
    # fillCompose({allow_contact: true}) -> checked true; fillCompose({}) -> false
    assert _node(script) == [True, False, False, True, False]

def test_act23_batch_level_and_merge(v1_env):
    assert batch.FIELD_LEVELS["allow_contact"] == "replan"
    orig = mt.fields(mt.WS, action="movie", mode="shots", allow_contact=True)
    fork = lambda s: batch.merge(orig, {"settings": s, "prompt": {}}, "s1", None, mt.WS)[1]
    assert fork({"mode": "chained"})["allow_contact"] is False and fork({"narrative": "Later."})["allow_contact"] is True
    level, _diff, _w = batch.classify(orig, dict(orig, allow_contact=False), "s1", mt.WS, state, True)
    assert level == "replan"
    src = open(os.path.join(mt.WS, "movie_ui_batch.py"), encoding="utf-8").read()
    assert src.count("seed_conform") == 2 and "image_critic" not in src
```

- [ ] **Run them and confirm they fail:** first `python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py -k "act20 or act21 or act22 or act23"`, then, with no `-k`, `python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py tests/test_movie_ui_http.py tests/test_location_ui.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_batch.py tests/test_movie_ui_shots_zimage.py tests/test_movie_ui_seed_loras.py`. Expected: `KeyError: 'allow_contact'`, the 35/37/32 count mismatches, the missing html/js lines, and `test_sz14` failing on the new constants.
- [ ] **Implement** (copy verbatim from spec 3.7 and 3.8):
  - `movie_ui_lib.py`: the `DEFAULT_FIELDS` line, the `FIELD_FLAGS` insertion, `_rule_allow_contact` plus `errors += _rule_allow_contact(fields)` with the `# 12i` comment, and the `build_argv` statement as the last statement of the shots block.
  - `index.html`: the line with 4-space indentation.
  - `app.js`: the 3 Compose lines and the 3 batch edits.
  - `movie_ui_batch.py`: the `FIELD_LEVELS` addition (same line as `"judge"`) and the 3-line `mode != "shots"` block.
  - The 4 fixture lines of spec 3.9.
- [ ] **Run and confirm they pass:** the same two commands. Expected: all pass, except `test_cl_t34` (red by design, a sha diff only) and `test_mut26`, and except the 25 baseline disk-reserve tests in `test_movie_ui_http.py`. `test_mu14` passes.
- [ ] **Run the full suite** with label `b4`. Expected `comm -13`: exactly `test_mut26_pipeline_files_are_unchanged` and `test_cl_t34_batch_forks_are_unchanged`.
- [ ] **Commit:** `git add movie_ui_lib.py movie_ui_batch.py static/movie-ui/index.html static/movie-ui/app.js tests/fixtures/movie_ui/ltx-movie-help-current.txt tests/test_allow_contact.py tests/test_movie_ui_builder.py tests/test_movie_ui_http.py tests/test_location_ui.py tests/test_movie_ui_shots_seed.py tests/test_movie_ui_qwen_edit.py tests/test_movie_ui_extra_refs.py tests/test_movie_ui_batch.py tests/test_movie_ui_seed_loras.py tests/test_movie_ui_shots_zimage.py` then `git commit -m "feat: Compose and batches carry allow_contact" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:**
- The `seed_conform`/`image_critic` check prints `2 False`, and `GROUPS` and `COPY_FILES` are unchanged.
- `git diff HEAD~1 -- tests/test_movie_ui_seed_loras.py` changes the literal only (the 3 shas are untouched).
- `node --check static/movie-ui/app.js` passes.
- Covers AC5 (V1 and batch), ACT20-ACT23, every spec 4.2 count pin, and spec 7.3 Review Focus 5 (the FIELD_FLAGS tail).

---

### Task 9: P1 re-pin `test_mut26` (test-only commit)

**Files:** Modify `tests/test_movie_ui_builder.py:276-306` (the comment chain and `BASELINE`).

**Interfaces:** Consumes the last commit that touched `PIPELINE_FILES` (Task 7's sha unless a later fix touched a pipeline file).

- [ ] **Find the sha:** `NEW=$(git log -1 --format=%H -- bin/ltx-movie bin/ltx-mlx-render bin/ltx-story-images bin/ltx-story-manifest bin/ltx-story-video bin/ltx-chain bin/ltx-generate bin/ltx-host-prep bin/ltx-host-restore bin/character bin/lora-catalog bin/judge-story bin/judge-clips bin/judge-stills bin/iterate-story bin/qwen-agent story_engine.py character_lib.py character_dataset.py lora_catalog.py pipeline_log.py z_image_skill.py ltx2_mlx_video_skill.py); echo $NEW`. Expected: the full sha of Task 7 (B3).
- [ ] **Confirm the test fails now:** `python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26`. Expected: 1 failed (a non-empty `git diff --quiet` against `319224ec...`).
- [ ] **Edit:**
  - Set `BASELINE = "<NEW>"`.
  - In the comment chain, replace the final `(Qwen stills cast warning).` with `(Qwen stills cast warning), then to <NEW> (Z-Image critic and allow contact).`. This is the form used by the previous re-pin `443341e`.
  - Leave `# This invariant holds from the new baseline.` as it is.
- [ ] **Run and confirm it passes:** the same command. Expected: 1 passed.
- [ ] **Commit:** `git add tests/test_movie_ui_builder.py` then `git commit -m "test: re-pin test_mut26 to the allow-contact pipeline" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:** The commit touches only that file (2 lines). `git log -1 --format=%H -- <PIPELINE_FILES>` equals the pinned value. Covers spec 4.1 (`test_mut26`).

---

### Task 10: P2 re-pin `test_cl_t34` (test-only commit)

**Files:** Modify `tests/test_movie_ui_seed_loras.py:423-425` (3 sha occurrences).

**Interfaces:** Consumes Task 8's sha (the last commit touching `movie_ui_batch.py`).

- [ ] **Find the sha:** `NEW=$(git log -1 --format=%H -- movie_ui_batch.py); echo $NEW`. Expected: Task 8's (B4's) full sha.
- [ ] **Confirm it fails now:** `python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_seed_loras.py -k cl_t34`. Expected: 1 failed.
- [ ] **Edit:** replace all 3 occurrences of `8e29c8317ebc04bf95a3c2440cbea7d9504b2623` with `<NEW>`. Expected: `grep -c <NEW> tests/test_movie_ui_seed_loras.py` prints 3, and the old sha no longer occurs.
- [ ] **Run and confirm it passes:** the same command. Expected: 1 passed.
- [ ] **Commit:** `git add tests/test_movie_ui_seed_loras.py` then `git commit -m "test: re-pin test_cl_t34 to the allow-contact batch" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`.

**Controller checks:** Exactly 3 changed lines in 1 file. Covers spec 4.1 (`test_cl_t34`) and spec 7.3 Review Focus 6.

---

### Task 11: Final verification (no commit unless a fix is needed)

**Files:** none (read-only checks; output goes to `$S/`).

- [ ] **Full suite (AC6):** run the full-suite command with label `final`. Expected: `comm -13 $S/zc-baseline.txt $S/zc-final.txt` is empty, and `comm -23` is empty too (the same 28 failures). Any extra line is a regression: fix it in a new commit, and re-pin per Global Constraints if it touches a pinned file.
- [ ] **Commit history:** `git log --oneline 9771d1b..HEAD` shows 10 commits in the spec 8 order (A1, A2, A3, A4, B1, B2, B3, B4, P1, P2), and every message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` (`git log --format=%B 9771d1b..HEAD | grep -c "^Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>$"` prints 10). `git status --short` is empty.
- [ ] **Byte identity of the default texts:** check out the old copies with `mkdir -p $S/zc-old/bin && git show 71a6c26:qwen-agent-workspace/story_engine.py > $S/zc-old/story_engine.py && git show 71a6c26:qwen-agent-workspace/character_lib.py > $S/zc-old/character_lib.py && git show 71a6c26:qwen-agent-workspace/bin/ltx-movie > $S/zc-old/bin/ltx-movie`. Then, from `WS`, load each old and new module with `importlib.machinery.SourceFileLoader` under distinct names in one `python3 -B -` script. Expected: `MODE_RULES`, `SHOTS_PANEL_RULES`, `KEY_LINE_TEMPLATES["shots_motion"]`, `SHOTS_CAST_BLOCK_RULES`, `SHOTS_REWRITE_TEMPLATE` and `STORY_PROMPT_TEMPLATE_SHOTS` are equal old vs new (6 `True`).
- [ ] **Anti-goal checks:**
  - `git diff 71a6c26 -- image_critic.py | grep -E '^[-+].*(JUDGE_PROMPT|PASS_SCORE|DEFAULT_ROUNDS|MAX_ROUNDS|def critic_seed|STOP_REDO|for the Qwen redo)'` prints nothing.
  - The `movie_ui_batch.py` check prints `2 False`.
  - `git diff 71a6c26 -- static/movie-ui/index.html | grep -c 'c-critic-box\|c-st-critic-box'` prints 0.
- [ ] **Secret scan of the diff:** `git diff 71a6c26..HEAD | grep -nEi '(AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|xox[abp]-|api[_-]?key\s*[:=]|password\s*[:=]|secret\s*[:=]|token\s*[:=]\s*["'"'"'][A-Za-z0-9])'`. Expected: no output. `git diff --stat 71a6c26..HEAD` lists no `.env`, credentials or `.claude/settings.local.json` file.
- [ ] **Local smoke L0, no models (always run):** `python3 bin/ltx-movie "A ronin duels the woman in grey on a bridge." --story-id zc-smoke --panels 3 --shots --critic --allow-contact --dry-run --no-review --no-auto-lora`. Expected:
  - exit 0;
  - stdout contains `se.SHOTS_CONTACT_MODE_RULES` (the planner prompt) and `ZIMAGE_CRITIC_DRY % (2, <record>)`;
  - nothing is created under `generated/stories/zc-smoke` (`ls` shows it absent or empty).
- [ ] **Local smoke with the catalog characters (read-only availability check first):**
  1. Check that both characters exist, read-only: `ls /Users/reubenpatterson/local_agent_harness/qwen-agent-workspace/generated/characters/{ronin,kyra}/lora/stills.safetensors`. Then read each `character.json` `referring_phrase`. The user's "lady in grey" is the character whose phrase is `the woman in grey`, which was `kyra` at planning time. Confirm this; do not assume it. If either is missing, report it and skip steps 2-4.
  2. Copy them into a scratch library, never into or out of the main checkout's working state: `mkdir -p $S/zc-lib && cp -R <main>/generated/characters/ronin <main>/generated/characters/kyra $S/zc-lib/`. Prefix every later command with `CHARACTER_LIBRARY_DIR=$S/zc-lib`.
  3. L1, dry run with the cast: L0's command plus `--character ronin --character kyra`. Expected: exit 0, and the plan prompt contains `SHOTS_CONTACT_MODE_RULES`.
  4. L2, the live Z-Image redo path. Run it only if (a) the Z-Image weights are in the local HF cache (`ls ~/.cache/huggingface/hub | grep -i z-image`, or the `Z_IMAGE_HF_HOME` the harness uses) and (b) `bin/story-server status` (read-only) reports nothing SERVING. If either fails, report it and skip.
     - `python3 bin/ltx-story-images --story-md <a hand-written 3-panel shots story.md in $S/zc-l2/> --out-dir $S/zc-l2/out --only 2 --shots --seed 7 --panel-seed 2=99`.
     - Expected: the log line `panel 2 -> ... (seed 99, ...)` and `images.json` status `ok`.
     - Do not run the full `bin/ltx-movie` render: Phases 3-4 are the user's live checks ZCL1-ZCL6 and ACL1-ACL5 (spec 6). Never run `bin/story-server stop` or restart a server on this machine.
- [ ] **Report** to the controller:
  - the `final` suite diff, the 10 commit shas, and the P1/P2 pinned shas;
  - the smoke results, or the exact reason each was skipped;
  - the spec 6 live checks still owed by the user.

**Controller checks:** All the expected outputs above. Spec acceptance criteria AC6 and ZC1-ZC8 / AC1-AC8 are covered by the suite. Any skipped live smoke is reported with its reason, never guessed.

---

## Self-review

- **Spec coverage:**
  - Every requirement in Sections 2.2-2.9 and 3.2-3.9 maps to a task (see the map below). Section 2.10 has no code change and is pinned by ZCT34. Sections 4.1-4.3 are Global Constraints, Tasks 9-11 and every task's suite step.
  - Every named test (ZCT1-ZCT21, ZCT30-ZCT34, ACT1, ACT1b, ACT2-ACT11, ACT7b, ACT7c, ACT10b, ACT20-ACT23) is in exactly one task, and so is the unnamed "Bad values exit 2" case (as `test_zct9b_bad_value_exits_2`).
  - Every acceptance criterion maps to a task: ZC1 (Tasks 2-3), ZC2 (1), ZC3 (3), ZC4 (2-3), ZC5 (3), ZC6 (3), ZC7 (3), ZC8 (3-4), AC1 (5, 6, 8, 11), AC2 (5), AC3 (5-6), AC4 (5, 7), AC5 (6, 8), AC6 (11), AC7 (5-6), AC8 (6).
  - Gap found and fixed: `test_sz14` constants (Task 8). Gap found and fixed: the ACT7b monkeypatch target (Task 5).
- **Placeholders:** the `"..."` test constants each name the spec section that holds their literal text (a copy instruction, not an open decision). The `# ...` comment lines inside the test sketches state the exact setup and assertion values. No TBDs.
- **Name consistency:** `results0` (Tasks 1 and 3); `_parse_panel_seeds` and `--panel-seed` (Tasks 2 and 3); `ZIMAGE_*`, `_zimage_stills_paths`, `_ZImageCriticRunner`, `_zimage_critic` and `_print_zimage_critic_plan` (Task 3, used in Tasks 6 and 11); `allow_contact` kwargs and `StoryContext.allow_contact` (Task 5, used in Tasks 6-8); `SHOTS_CONTACT_REPLACEMENTS` and `ALLOW_CONTACT_RERUN_HINT` (Task 6); `RULE_12F_NEW` (Task 4); `DOC_ZIMAGE` (defined in Task 3, reused in Task 6's ACT8). These match the Interfaces blocks.
- **Review Focus coverage:** items 1-3 are ZCT22-ZCT24 in Task 3; item 4 is ACT7d in Task 5 plus ACT11's extra values in Task 7; item 5 is ZCT35 in Task 4.
- **Proportion:** the code blocks are test names and assertions, signatures, and two short helpers. Every prompt literal is referenced to its spec section, never duplicated.

## Spec coverage map

| Spec section | Task |
|---|---|
| 0.4 anti-goals | Global Constraints, Task 11 |
| 2.2 `results0` | Task 1 |
| 2.3 `--panel-seed` | Task 2 |
| 2.4 constants and paths | Task 3 |
| 2.5 `_ZImageCriticRunner` | Task 3 |
| 2.6 `_phase2_shots` hook and `_zimage_critic` | Task 3 |
| 2.7 `zimage_stills.json` | Task 3 (ZCT13, ZCT21) |
| 2.8 resolver, help, docstring, dry run | Task 3 |
| 2.9 movie-ui Compose (rule 12f, argv, html, js) | Task 4 |
| 2.10 batch merge facts (no code) | Task 4 (ZCT34) |
| 3.2 `character_lib` | Task 5 |
| 3.3 `story_engine` | Task 5 |
| 3.4 `bin/ltx-movie` | Task 6 |
| 3.5 `bin/iterate-story` | Task 7 |
| 3.6 not touched | Tasks 5-6 (S5/S10 asserted unchanged in ACT1) |
| 3.7 movie-ui | Task 8 |
| 3.8 `movie_ui_batch.py` | Task 8 |
| 3.9 help fixture | Task 8 |
| 4.1 pinned commits | Tasks 9, 10 |
| 4.2 count pins | Task 8 |
| 4.3 baseline failures | Tasks 0, 11 |
| 5.3 Part A edits | Tasks 3, 4 |
| 5.3 Part B edits | Tasks 5, 8 |
| 6 live checks | Task 11 (L0-L2 local only; the rest is the user's) |
| 7.3 review focus 1-6 | Tasks 3, 4, 5, 8, 10 |
| 8 commit order | Tasks 1-10 |
