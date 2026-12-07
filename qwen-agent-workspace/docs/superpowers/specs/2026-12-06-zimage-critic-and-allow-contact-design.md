# Z-Image critic and `--allow-contact`: the anatomy critic on Z-Image shots stills, and contact shots on request

Date: 2026-12-06

Status: design spec with the binding commit order (Section 8). No code is written by this document.

**Where.** Worktree `$S/cz-wt`, branch `critic-zimage-contact`, off `qwen-agent-redteam` at `71a6c26`.
`S` is `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
`WS` is `qwen-agent-workspace/`. Every path is relative to `WS`. Every line number was checked at `71a6c26`.
Nobody accesses macstudio. The live checks (Section 6) are for the user to run.

Choices this spec makes beyond the approved design are marked **[spec choice]**. The implementer makes no design
decisions. Names, messages, constants, signatures and code shapes in Sections 2-4 are exact. Where this spec quotes
a string, copy it byte for byte.

---

## 0. Intent, why, non-goals, anti-goals

### 0.1 The user's intent (theirs, restated)
The user renders shots-mode movies with catalog characters. Single-character panels are Z-Image stills with the
character's stills LoRA. Two-character panels are Qwen edits made with `--cast-refs-model`.

1. **Contact.** A fight between two catalog characters (a swordfight, then kicks and punches) is split today into
   alternating one-person shots. As a result, a two-character pair video LoRA (whose first frame is a composite of
   both characters) never sees a panel where the two touch. The user wants **a setting that allows contact**.
2. **A critic for Z-Image stills.** The image critic covers Qwen stills only. Default Z-Image stills have no critic,
   so garbled bodies and merged people go straight through to Phase 3. The user wants **the same anatomy check**
   that Qwen has, applied to Z-Image stills, "to start".

The user approved approach **A** for both parts ("proceed as it"). See 2.1 and 3.1.

### 0.2 Why
- Part A. Phase 3 animates whatever still it is given. A fused limb on the first frame becomes a fused limb for
  the whole clip. The existing critic loop (`image_critic.edit_with_critic`) already judges, redoes, keeps the best
  attempt, records verdicts and keeps the VLM and the generator apart. Only the generator adapter is missing.
- Part B. The no-contact rule is enforced in six prompt texts and two checks (S7 and S8). Turning it off needs one
  switch that reaches all eight. When the switch is off, every default text must stay byte-identical.

### 0.3 Non-goals (future work)
- Judging the `--cast-refs-model` two-character panels. They are Qwen edits made by `_phase2_cast_refs_batch`.
  A later spec can wrap that batch in `edit_with_critic` the same way.
- Any identity or face comparison, a reference picture, a new rubric, or a composition check. The judge is the
  existing `JUDGE_PROMPT` anatomy check, unchanged.
- Calibrating `PASS_SCORE` for Z-Image. That is a live check (ZCL1). A threshold change would be a follow-up.
- Re-judging stills that a run reuses (the stills of a previous run without `--critic`).
- A rounds input in the UI. The Z-Image critic offered from Compose for a seed as-is run (the CLI accepts it, the
  UI does not; see 2.9).
- Copying `zimage_stills.json` in batch forks (`movie_ui_batch.COPY_FILES` is unchanged; see 2.10).
- An enum for contact (who may touch whom). Contact for chained mode, which already has no contact rule.

### 0.4 Anti-goals (must NOT happen)
- No change to `JUDGE_PROMPT`, `PASS_SCORE` (7), `DEFAULT_ROUNDS` (2), `MAX_ROUNDS` (4), `critic_seed`, or the
  VLM lifecycle in `image_critic.py`.
- No change in behaviour for any run without `--critic`. That includes the Qwen seed-edit and Qwen-stills critic
  paths, which keep their own code and messages.
- No change to any default prompt text when `--allow-contact` is off. These stay byte-identical:
  `MODE_RULES`, `SHOTS_PANEL_RULES`, `KEY_LINE_TEMPLATES["shots_motion"]`, `SHOTS_CAST_BLOCK_RULES`,
  `SHOTS_REWRITE_TEMPLATE` and `STORY_PROMPT_TEMPLATE_SHOTS`. `plan.json` stays byte-identical too.
- The vision model is never resident at the same time as a Z-Image child.
- No edit to `c-critic-box` or `c-st-critic-box`, or to their show rules and counts.
- No edit to `movie_ui_batch.py` in Part A.

---

## 1. Background (verified at `71a6c26`)

### 1.1 The image critic loop (`image_critic.py`, 643 lines)
- Constants: `PASS_SCORE = 7` (:33), `JUDGE_WITH_SEED = False` (:36), `CRITIC_DIR = "critic"`,
  `CRITIC_LOG = "critic-log.jsonl"`. `JUDGE_PROMPT` (:50-60) begins "The picture to check was made by an AI image
  editor".
- `edit_with_critic(qe, model_id, loras, jobs, width, height, skill, work_dir, rounds=DEFAULT_ROUNDS, total=None,
  on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None, judge=None)` (:355-356).
- **Round 0** (:372-380):
  - It calls `qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, on_result=on_result, noun=noun)`.
  - If that returns a failure, it says `critic: not run; the %s batch failed`.
  - If no result is `ok`, it says `critic: not run; no %s produced an image`.
- **Attempt files** go in `work_dir/critic/<stem>.r<k>.png`, where `<stem>` is the basename of the job's
  `output_path` without its extension. At the start, every old `<stem>.r*.png` of an `ok` job is deleted.
- **Redo** (`redo_phase`, :542-592), in order:
  1. `session.down()` prints `critic: stopping the VLM for the Qwen redo`. The text is pinned as `STOP_REDO` in
     `tests/test_image_critic.py:53`.
  2. `refs = max(len(job.get("sources") or [job["source"]]))`.
  3. `qe.wait_for_memory(qe.memory_floor(model_id, refs), qe.label(model_id), tag=tag)`. `qe.Unavailable` is caught
     and reported as `critic: redo round %d of %d not run: %s`.
  4. On a job's first redo, `output_path` is copied to `r0`.
  5. The redo jobs are `dict(job, seed=critic_seed(seed, rr, n), stage_path=..., output_path=<critic>/<stem>.r<rr>.png)`.
  6. `qe.run_jobs(...)` runs without `on_result`. A status of `ok` is judged. `blocked` gets the note "blocked by
     the content screen". Anything else gets "the edit failed". If the run returned a failure:
     `critic: redo round %d failed: %s; keeping the best attempts`. The judge phase still runs for the redo outputs
     that are `ok`, and then the loop stops.
- **`install`** (:450-453) only copies a better attempt onto `output_path`, through `<output_path>.critic-tmp` and
  `os.replace`. `on_best(n, output_path)` is not called by `install`. `judge_phase` calls it right after
  `install(n, r)` returns (when `on_best` is given), and then calls `verdicts([n])`.
- **`finally`** removes `critic/*.pending.png` and every `<output_path>.critic-tmp`, then restores the VLM and the
  signal handlers.
- The judge call is `judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None, ...)`. A job with
  `"source": None` is valid.
- **The duck-typed `qe`.** `edit_with_critic` uses only these:
  - `run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job")`
    returning `(results, failure)`, where each result is `{"n", "output_path", "status", "seconds"}`;
  - `wait_for_memory(floor, label, tag=...)`;
  - `memory_floor(model_id, references)`;
  - `label(model_id)`;
  - the exception class `Unavailable`.

  `tests/test_image_critic.py` `FakeQE` (:130-178) has exactly this shape.

### 1.2 Shots stills in `bin/ltx-movie` (5152 lines)
- **`phase2_stills`** (:2856-2903). A shots run with a seed and a Qwen edit model, or with `--qwen-stills-model`,
  takes the Qwen branches (`_phase2_shots_seed`, `_phase2_seed_context`, `_phase2_qwen_stills`). Every other shots
  run builds `cmd`:

  ```
  [sys.executable, bin/ltx-story-images, "--story-md", <story.md>, "--out-dir", <images>, "--only", "1",
   "--width", W, "--height", H, "--seed", <image_seed>]
  ```

  followed by `--seed-image` (the as-is path), the LoRA, catalog, cast and location flags. With
  `args.cast_refs` it then calls `_phase2_shots_cast_refs(args, cmd)`, otherwise `_phase2_shots(args, cmd)`.
- **`_shots_stills_groups`** (:2910-2938) returns `[(names, [panels])]`, sorted. Each group is one stills-LoRA set,
  because `z_image_skill` holds one LoRA set per process (shots spec 5.5).
- **`_shots_missing_stills`** (:2989-3001) lists the panels of a group that are being redone, the panels with no
  file, and the panels recorded as Qwen stills (which were moved aside). On the as-is path it also lists panel 1.
- **`_phase2_shots`** (:3013-3053):
  - It runs one `ltx-story-images` child per group whose missing list is not empty. The child gets
    `--only <group panels>` and `--shots`, and its output is teed to `images/stills-group-KK.log`.
  - A failing group does not stop the others. After the loop it prints one `Error:` block and returns 1.
- **`_phase2_shots_cast_refs`** (:4231-4253) calls `_phase2_shots(args, cmd, exclude=multi)` first, then the Qwen
  cast-reference batch.
- **The Qwen critic hook pattern** is in `_phase2_qwen_stills` (:3362-3489) and `_phase2_shots_seed`
  (:3492-3624):
  - `on_verdict` stores the block and rewrites the record.
  - `on_best` refits the still, recomputes `still_sha256`, rewrites the record and prints
    `panel %d -> %s (critic: a better attempt of the Qwen still)`.
- **Record helpers:**
  - `_shots_seed_entries(record_path, schema)` (:3216);
  - `_write_shots_seed_record(path, entries, total, schema)` (:3231), which writes `{"schema","updated","panels"}`
    atomically through `_write_seed_edit_record` (:3101);
  - `_sha256_file` (:3191).
- `_wait_for_avail(min_avail_gib, avail_timeout)` (:4395) returns a bool and prints its own `Error:` line.
  `_stream_and_tee(cmd, log_path)` is at :4419. `--avail-timeout` defaults to 1800 (:700).
- **`_resolve_critic`** (:1471-1495) refuses `--critic` unless the run has `--shots` plus either a seed with a Qwen
  `--seed-edit-model` ID or `--qwen-stills-model`. Its message is
  `Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with
  --qwen-stills-model ID: the image critic judges Qwen stills only`.
- The `--critic` help (:491-496) is pinned verbatim by `tests/test_ltx_movie_qwen_stills.py` `HELP["--critic"]`
  (:61-64, `test_qst12` :524-528).
- **Docstring pins:**
  - the last paragraph (Cast references, :153-157) is pinned by `tests/test_ltx_movie_cast_refs.py:595` with
    `endswith`;
  - `tests/test_ltx_movie_extra_refs.py:623` pins `M1_PARAGRAPH + " Seed context (docs/"`;
  - `tests/test_dialogue.py:1666-1667` requires that "up to three local critic rounds" is **absent**.

  The Image critic paragraph is :121-124 and the Seed outpaint paragraph starts at :126.
- `import re` is forbidden in `bin/ltx-movie` (`tests/test_ltx_movie_extra_refs.py:625`). The module imports no
  `shutil`.
- `_phase0_seed_outpaint` (:2131-2173) judges the outpaint when `args.critic` is set. This is the accepted side
  effect of relaxing `--critic` (2.6).
- **Dry run.** `_print_shots_stills_plan` (:4559-4581) has two exits: the `force_story` / no-story.md branch, and
  the end of the group loop.
- **`main`'s resolver order** (:5060-5099): `_resolve_story_panels`, `_resolve_shots`, `_resolve_casting`, ...,
  `_resolve_critic`, ...

### 1.3 `bin/ltx-story-images` (562 lines)
- The parser ends with `--lora-trigger` (:154-157).
- `grounded = bool(style) or args.shots`.
- `_panel_seed(base, i, grounded)` (:224) returns `base` when grounded. In shots mode, every panel therefore uses
  `--seed`.
- `_panel_seed(args.seed, i, grounded)` appears exactly twice: in the dry-run line (:440) and in
  `seed_used = ...` (:466).
- **Pins in `tests/test_ltx_story_images.py`:**
  - I20 (:584-591) requires that `_panel_seed(args.seed, i, grounded)` appears exactly 2 times,
    `manual_seed(seed_used)` is present, and `_compose_prompt(` appears exactly 3 times.
  - I13 (:399-402) requires `"source": "generated"` exactly 4 times and `"source": "seed"` exactly 3 times.
  - That file uses `check()`, so a failure there does not fail under pytest. Section 5 restates these pins as
    pytest asserts.
- An existing panel without `--force` is "skipped, exists".
- `images.json` is written to `--out-dir` with entries `{index, path, prompt, status ok|blocked|error, source,
  seconds}`. The exit code is 1 when any entry is not `ok`.

### 1.4 Contact today
- **The robust engine (`story_engine.py`):**
  - `MODE_RULES["shots"]` (:505-508) is the planner rule ("two people never touch on screen. Split every strike
    ..."). It is selected only at :1328.
  - `SHOTS_PANEL_RULES` (:3197-3199) is the panel writer rule. It is selected only at :4362.
  - `KEY_LINE_TEMPLATES["shots_motion"]` (:3272-3277) says "ONE sentence naming ONE character". It is selected
    by the generic `else` at :4409.
  - `MAX_CAST["shots"] = 2` (:83).
  - `shots_violations` is called at :4317, :5717, :5781 and :5830.
  - `split_shots` (:4336) makes only S1 and S3 hard, so S7 and S8 are **advisory** in the robust engine.
- **`character_lib.py`:**
  - `SHOTS_CAST_BLOCK_RULES` (:191-213), rules Three and Four;
  - `SHOTS_REWRITE_TEMPLATE` (:216-226), whose sentence "Where a shot showed two people touching ..." asks for
    the split;
  - `build_cast_block(members, shots=False)` (:961-969);
  - `shots_violations(...)` (:1231-1334), with the S7 block at :1282-1290 and the S8 loop at :1291-1300;
  - `shots_rewrite_block(violations, panels)` (:1373-1410);
  - `motion_problems` (S5) allows exactly one non-camera sentence, with no chain word, no ", and" and no
    semicolon.
- **The legacy engine (`bin/ltx-movie`):**
  - `STORY_PROMPT_TEMPLATE_SHOTS` (:346-381) has the Motion field line :368, "The Motion: action sentence gives one
    character one action:" at :371, and the "Fights and touch." paragraph at :375;
  - `build_story_prompt` is at :394-413 and is called at :2264, :2426 and :4793;
  - `_shots_check` (:2727) calls `shots_violations` at :2738. In this path S8 is fatal and triggers a rewrite at
    :2801.
- **Evidence the user should weigh** (cited in 7.2):
  - `docs/superpowers/specs/2026-10-09-shots-rules-v2-design.md:61`: "Contact beats render badly; split beats
    render well. A beat shown as a wind-up shot, a hard cut and a reaction shot scores far higher than the same
    beat shown as two people in contact."
  - The same file, :79: "Wind-up/reaction works."
  - `docs/superpowers/specs/2026-10-06-shots-mode-design.md:44`: "both characters at 0.8 in close physical contact
    blended".
- Chained mode has no contact rule (`MODE_RULES["chained"]` is about locations and the opening cast).

### 1.5 The movie-ui
- **`movie_ui_lib.py`:**
  - `DEFAULT_FIELDS` (:951-968) has 37 keys.
  - `FIELD_FLAGS` (:973-990) has 35 entries. The last two are `extra_refs` and `seed_edit`. Three tests pin that
    tail (see 3.9).
  - `build_argv` (:1041-1112): the seed block emits `--critic` (:1059), and the shots branch (:1070-1076) emits
    `--critic` only for Qwen stills.
  - `_rule_critic` (:1205-1217) is V1 rule 12f.
  - The V1 list is at :1726-1731.
  - Rule 18 refuses argv flags that are missing from `--help`.
- **`movie_ui_batch.py`:**
  - `FIELD_LEVELS` (:40-51) has 32 keys.
  - `merge` (:206-273) clears `critic` on width/height (unless `keep_seed`), on `seed_upload: None`, when the seed
    is dropped, on a shots-from-non-shots as-is fork, and on `mode != "shots"` (:249-250). The Qwen-stills block
    (:254-260) then restores the critic of an unseeded Qwen-stills fork.
  - The last commit touching this file is `8e29c8317ebc04bf95a3c2440cbea7d9504b2623`, pinned by
    `tests/test_movie_ui_seed_loras.py::test_cl_t34`.
- **`static/movie-ui/index.html`:** Mode select :110-114; `Stills engine` label and `c-engine-note` :115;
  `c-st-qwen-box` :116-125; `<label data-field="model">` :126.
- **`static/movie-ui/app.js`:**
  - `composeFields` :554-604 (critic lines :595-596);
  - `updateComposeButtons` :681-730;
  - `fillCompose` :987-1047;
  - `BATCH_SETTINGS` :1356-1366; `BATCH_CONTROLS` :1368-1373; the `settingControl` checkbox list :1536.

---

## 2. Part A: the Z-Image critic

### 2.1 Approaches considered (the user chose A)

| | Approach | For | Against |
|---|---|---|---|
| **A (chosen)** | Reuse `edit_with_critic` through a duck-typed Z-Image runner. Round 0 is the stills the groups already rendered (`results0`). A redo is one `ltx-story-images` child per stills-LoRA group per round, with `--only <failing panels>` and a per-panel seed. | The same judge, rounds, best-attempt install, verdict blocks, log and VLM lifecycle as Qwen. Only the failing panels are redone. `image_critic.py` gains one optional kwarg. | Each redo round adds a Z-Image model load per group, plus one VLM stop and start. It needs a new `--panel-seed` flag on `ltx-story-images`. |
| B | Judge only (`--critic-rounds 0` semantics, no redo). | Cheapest. No `ltx-story-images` change. | Flags bad stills but never fixes them. The user asked for "the same anatomy check Qwen has", which redoes. |
| C | On a failure, rerun the whole group with a new `--seed`. | No per-panel seed flag. | Re-renders good panels too, changes them, and multiplies the cost. A shared shots seed can't target one panel. |

### 2.2 `image_critic.py`: the `results0` kwarg
- Signature: append `results0=None` as the **last** parameter:

  ```python
  def edit_with_critic(qe, model_id, loras, jobs, width, height, skill, work_dir, rounds=DEFAULT_ROUNDS, total=None,
                       on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None, judge=None,
                       results0=None):
  ```

- Replace the round-0 call (:372-373) with:

  ```python
      if results0 is None:
          results, failure = qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, on_result=on_result,
                                         noun=noun)
      else:
          results, failure = [dict(r) for r in results0], None
  ```

  Nothing else in the function changes.
- **What `results0` contains.** It is one result per job: `{"n": int, "output_path": the job's output_path,
  "status": ..., "seconds": None}`.
  - `edit_with_critic` uses the existing mapping: only `"ok"` is judged, and every other status is left out of
    `state` (no block, no verdict). Any non-`ok` status is therefore valid, and `tests/test_image_critic.py` ZCT2
    uses `"blocked"` and `"failed"` to check this.
  - The only caller, `_zimage_critic` (2.6), produces just two statuses. A still that exists in `images/` after
    the group child is `"ok"`. Anything else is `"failed"`, and that includes a panel the content screen blocked,
    because a blocked panel writes no file. `_zimage_critic` never passes `"blocked"`.
  - A `results0` with no `ok` prints `critic: not run; no <noun> produced an image` and returns `(copy, None)`.
  - `on_result` is never called when `results0` is given.
- Append this sentence to the docstring: `results0, when given, is round 0's results list already made by the
  caller (zimage critic spec 2.2): run_jobs is not called for round 0, on_result is never called, and the returned
  results are a copy of results0 with failure None.`
- The file stays Python 3.9-compatible and free of `load_module(` (it is in `NEW_PY`, `test_mut25`).

### 2.3 `bin/ltx-story-images`: `--panel-seed N=SEED`
- Add this parser entry after `--lora-trigger`:

  ```python
      parser.add_argument("--panel-seed", dest="panel_seed", action="append", default=None, metavar="N=SEED",
                          help="render panel N with SEED instead of its --seed seed (repeatable; N must be selected "
                               "by --only); bin/ltx-movie's image critic renders a failing still again with it")
  ```

- Add this module-level function after `_panel_seed`:

  ```python
  def _parse_panel_seeds(specs, selected):
      """({panel: seed}, None) of the --panel-seed N=SEED values, or (None, the Error: text) for the first bad one
      (zimage critic spec 2.3). N is a panel number >= 1 selected by --only, SEED an integer >= 0; a panel at most
      once."""
      seeds = {}
      for spec in specs or []:
          n_text, sep, seed_text = spec.partition("=")
          if not (sep and n_text.isascii() and n_text.isdigit() and seed_text.isascii() and seed_text.isdigit()
                  and int(n_text) >= 1):
              return None, ("Error: --panel-seed must be N=SEED with a panel number N >= 1 and an integer SEED >= 0, "
                            "got %r" % spec)
          n = int(n_text)
          if n not in selected:
              return None, "Error: --panel-seed panel %d is not selected by --only" % n
          if n in seeds:
              return None, "Error: --panel-seed gives panel %d twice" % n
          seeds[n] = int(seed_text)
      return seeds, None
  ```

- In `main`, right after the loop that refuses a selected panel with no `Image:` field, insert:

  ```python
      panel_seeds, error = _parse_panel_seeds(args.panel_seed, selected_indices)
      if error is not None:
          print(error, file=sys.stderr)
          return 2
  ```

- **Wrap both seed sites in place.** The count of `_panel_seed(args.seed, i, grounded)` must stay 2:
  - dry run: `panel_seeds.get(i, _panel_seed(args.seed, i, grounded))` replaces `_panel_seed(args.seed, i,
    grounded)` in the `rng %d` print;
  - loop: `seed_used = panel_seeds.get(i, _panel_seed(args.seed, i, grounded))`.
- Panel 1 on the `--seed-image` path ignores its panel seed (it is the seed picture). Nothing else changes:
  `images.json` keeps `"seed": args.seed`, the `"source"` strings and the print formats.
- Without `--panel-seed`, the output is byte-identical (`panel_seeds == {}`). No `import re`.
- **How a redo of only the failing panels works.** One child per stills-LoRA group per round
  (`_ZImageCriticRunner.run_jobs`, 2.5) gets `--only <that group's failing panels>` and one
  `--panel-seed N=critic_seed(image_seed, round, N)` per panel. Within a group, every panel that matches the same
  cast and location names loads the same LoRA set. So a subset of a group's panels in one child is valid, and the
  child loads Z-Image and that LoRA set once.

### 2.4 `bin/ltx-movie`: constants and paths
Add these after the existing Qwen-stills constants. Placement: next to `QWEN_STILLS_SCHEMA`.

```python
ZIMAGE_STILLS_SCHEMA = "ltx-movie.zimage-stills.v1"        # zimage critic spec 2.7
ZIMAGE_CRITIC_MODEL = "z-image-turbo"                      # the model_id edit_with_critic logs
ZIMAGE_CRITIC_LABEL = "Z-Image"
ZIMAGE_CRITIC_MIN_AVAIL_GIB = 20.0                         # character_dataset.GENERATE_MIN_AVAIL_GIB (:201)
ZIMAGE_CRITIC_DRY = ("Image critic: after the stills groups, the local VLM (bin/story-server mlx-vision) judges every "
                     "Z-Image still they render for broken bodies and renders the failures again in their stills "
                     "group with new seeds, at most %d redo rounds; the best attempt is kept and every verdict is "
                     "recorded in %s.")
ZIMAGE_CRITIC_DRY_SEED = " Panel 1 is the seed and is not judged."
ZIMAGE_CRITIC_DRY_CAST_REFS = " The cast-reference panels (Qwen edits) are not judged."
```

```python
def _zimage_stills_paths(story_dir):
    """The Z-Image critic's files in the story directory (zimage critic spec 2.7)."""
    return {"record": os.path.join(story_dir, "zimage_stills.json"),
            "work": os.path.join(story_dir, "zimage_stills")}
```

### 2.5 `bin/ltx-movie`: the runner (placed right after `_phase2_shots`)

```python
class ZImageCriticUnavailable(Exception):
    """The Z-Image redo cannot start (zimage critic spec 2.5): image_critic catches it as qe.Unavailable."""


class _ZImageCriticRunner(object):
    """The qwen_edit-shaped generator image_critic.edit_with_critic drives for Z-Image shots stills (zimage critic
    spec 2.5). cmd is phase2_stills's ltx-story-images command; names is {group number: the group's names}. Each
    run_jobs call is one redo round: one ltx-story-images child per stills group, in group order."""

    Unavailable = ZImageCriticUnavailable

    def __init__(self, args, cmd, names):
        self.args, self.cmd, self.names = args, list(cmd), dict(names)
        self.batches = 0

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        self.batches += 1
        by_group = {}
        for job in jobs:
            by_group.setdefault(job["group"], []).append(job)
        results, failures = [], []
        for k in sorted(by_group):
            group_jobs = sorted(by_group[k], key=lambda job: job["n"])
            panels = [job["n"] for job in group_jobs]
            out_dir = os.path.join(work_dir, "critic", "redo%d-group%02d" % (self.batches, k))
            os.makedirs(out_dir, exist_ok=True)
            for name in ["images.json"] + ["panel_%02d.png" % n for n in panels]:
                if os.path.lexists(os.path.join(out_dir, name)):
                    os.remove(os.path.join(out_dir, name))
            cmd = list(self.cmd)
            cmd[cmd.index("--out-dir") + 1] = out_dir
            cmd[cmd.index("--only") + 1] = _panel_list(panels)
            cmd.append("--shots")
            for job in group_jobs:
                cmd += ["--panel-seed", "%d=%d" % (job["n"], job["seed"])]
            log = os.path.join(out_dir, "stills.log")
            print("critic: Z-Image redo of panels %s (stills group %d: %s); log: %s"
                  % (_panel_list(panels), k, ", ".join(self.names.get(k, ())) or "no character LoRAs", log))
            print("Running: %s" % shlex.join(cmd))
            rc = _stream_and_tee(cmd, log)
            images_json = os.path.join(out_dir, "images.json")
            try:
                with open(images_json, encoding="utf-8") as f:
                    status = dict((e["index"], e["status"]) for e in json.load(f)["panels"])
            except (OSError, ValueError, KeyError, TypeError):
                status = {}
                failures.append("ltx-story-images exited %d without writing %s" % (rc, images_json))
            for job in group_jobs:
                produced = os.path.join(out_dir, "panel_%02d.png" % job["n"])
                if status.get(job["n"]) == "ok" and os.path.isfile(produced):
                    os.replace(produced, job["output_path"])
                    word = "ok"
                elif status.get(job["n"]) == "blocked":
                    word = "blocked"
                else:
                    word = "failed"
                results.append({"n": job["n"], "output_path": job["output_path"], "status": word, "seconds": None})
        return results, ("; ".join(failures) if failures else None)

    def wait_for_memory(self, floor, label, tag="ltx-movie"):
        if not _wait_for_avail(floor, self.args.avail_timeout):
            raise ZImageCriticUnavailable("less than %g GiB available for %s after waiting %d s"
                                          % (floor, label, self.args.avail_timeout))

    def memory_floor(self, model_id, references=1):
        return ZIMAGE_CRITIC_MIN_AVAIL_GIB

    def label(self, model_id):
        return ZIMAGE_CRITIC_LABEL
```

Notes:
- The redo child's `--out-dir` is a fresh directory under `<story>/zimage_stills/critic/`, so no existing file is
  "skipped, exists". The child never writes into `images/`.
- `cmd` may carry `--seed-image` (the as-is path). It is harmless, because `--only` never selects panel 1 there.
- **A Z-Image child failing during a redo:**
  - A child that exits with an `images.json` gives per-panel statuses. A `blocked` or `error` panel keeps its
    earlier best attempt, and its attempt gets the note "blocked by the content screen" or "the edit failed".
  - A child that leaves no readable `images.json` adds a failure string. `edit_with_critic` then prints
    `critic: redo round N failed: <text>; keeping the best attempts`, judges the `ok` outputs of the other groups
    in that round, and stops. Every panel ends `passed`, `flagged` or `unjudged` exactly as on the Qwen path.
  - `_phase2_shots`'s return code is never changed by the critic.

### 2.6 `bin/ltx-movie`: the hook in `_phase2_shots`
Edit `_phase2_shots` as follows. The output without `--critic` is unchanged.

```python
    failed = []
    rendered = []
    for k, (names, panels) in enumerate(groups, start=1):
        label = "%s; panels %s" % (", ".join(names) or "no character LoRAs", _panel_list(panels))
        missing = _shots_missing_stills(args, panels)
        if not missing:
            print("stills group %d/%d (%s): every still exists; skipped" % (k, len(groups), label))
            continue
        ...                                   # group_cmd, log_path, the two prints: unchanged
        rc = _stream_and_tee(group_cmd, log_path)
        rendered += [(k, n) for n in missing]
        if rc != 0:
            failed.append(...)                # unchanged
    if getattr(args, "critic", False):
        _zimage_critic(args, cmd, groups, rendered)   # zimage critic spec 2.6
    if failed:
        ...                                   # unchanged
```

Add `_zimage_critic` right after `_ZImageCriticRunner`:

```python
def _zimage_critic(args, cmd, groups, rendered):
    """The image critic on the Z-Image shots stills this run rendered (zimage critic spec 2.6): rendered is
    [(group number, panel)] from _phase2_shots. Panel 1 on the shots Z-Image seed path (the seed) is left out; the
    cast-reference panels are never in groups. Judges with image_critic.edit_with_critic through _ZImageCriticRunner,
    round 0 being the stills already in images/; records every verdict in zimage_stills.json. Returns nothing:
    Phase 2's return code does not depend on the critic."""
    paths = _story_paths(args.story_id)
    files = _zimage_stills_paths(paths["story_dir"])
    names = dict((k, names) for k, (names, _panels) in enumerate(groups, start=1))
    todo = [(k, n) for k, n in rendered if not (_shots_zimage_seed(args) and n == 1)]
    if not todo:
        print("critic: every Z-Image still of this run was reused; nothing to judge")
        return
    total = len(_load_story_panels(paths["story_md"]))
    redone = set(n for _k, n in todo)
    entries = {}
    for n, entry in _shots_seed_entries(files["record"], ZIMAGE_STILLS_SCHEMA).items():
        still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        if n not in redone and os.path.isfile(still) and entry.get("still_sha256") == _sha256_file(still):
            entries[n] = entry
    jobs, results0 = [], []
    for k, n in todo:
        still = os.path.join(paths["images_dir"], "panel_%02d.png" % n)
        ok = os.path.isfile(still)
        jobs.append({"n": n, "seed": args.image_seed, "source": None, "sources": [], "group": k,
                     "output_path": still})
        results0.append({"n": n, "output_path": still, "status": "ok" if ok else "failed", "seconds": None})
        if ok:
            entries[n] = {"n": n, "status": "ok", "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                          "seed": args.image_seed, "group": k, "group_names": list(names[k]),
                          "still": "images/panel_%02d.png" % n, "still_sha256": _sha256_file(still)}
    _write_shots_seed_record(files["record"], entries, total, ZIMAGE_STILLS_SCHEMA)

    def on_verdict(n, block):
        entries[n]["critic"] = block
        _write_shots_seed_record(files["record"], entries, total, ZIMAGE_STILLS_SCHEMA)

    def on_best(n, output_path):
        entries[n]["still_sha256"] = _sha256_file(output_path)
        _write_shots_seed_record(files["record"], entries, total, ZIMAGE_STILLS_SCHEMA)
        print("panel %d -> %s (critic: a better attempt of the Z-Image still)" % (n, output_path))

    os.makedirs(files["work"], exist_ok=True)
    ic = _image_critic()
    rounds = ic.DEFAULT_ROUNDS if args.critic_rounds is None else args.critic_rounds
    still_w, still_h = _still_size(args)
    ic.edit_with_critic(_ZImageCriticRunner(args, cmd, names), ZIMAGE_CRITIC_MODEL, [], jobs, still_w, still_h, None,
                        files["work"], rounds=rounds, total=total, on_verdict=on_verdict, on_best=on_best,
                        noun="panel", tag="ltx-movie", results0=results0)
```

Facts the implementer relies on:
- `jobs[i]["output_path"]` is `images/panel_NN.png`, so `install` writes the best attempt straight into `images/`.
  `on_best` does not refit, because the redo renders at the same `still_w x still_h`.
- The attempts are `<story>/zimage_stills/critic/panel_NN.r<k>.png`. The critic log is
  `<story>/zimage_stills/critic/critic-log.jsonl`.
- The critic runs **after** every group child has exited and **before** Phase 2's error block. It runs even when
  some groups failed; it judges the stills that exist.
- On the cast-refs path, `_phase2_shots(args, cmd, exclude=multi)` runs the critic before the Qwen cast-reference
  batch starts, so the VLM and Qwen are never resident together.
- **Model order.** The VLM is started only by `session.up()` inside `edit_with_critic`, after the round-0 group
  children have exited. Every redo child starts only after `session.down()` succeeds and `wait_for_memory(20.0)`
  returns. The `finally` restores the story server to the state it found.
- **[spec choice]** The message `critic: stopping the VLM for the Qwen redo` also prints before a Z-Image redo.
  The string is pinned (`STOP_REDO`), and changing it is out of scope (7.1).

### 2.7 `zimage_stills.json` (new record)
Path: `<story>/zimage_stills.json`. It is written atomically by `_write_shots_seed_record(path, entries, total,
ZIMAGE_STILLS_SCHEMA)`.

```json
{"schema": "ltx-movie.zimage-stills.v1", "updated": "2026-12-06T12:00:00Z",
 "panels": [{"n": 2, "status": "ok", "created": "2026-12-06T11:58:00Z", "seed": 0, "group": 1,
             "group_names": ["ronin"], "still": "images/panel_02.png", "still_sha256": "<64 hex>",
             "critic": {"status": "passed", "score": 8, "defects": [], "reason": "...", "seed_used": 123,
                        "pass_score": 7, "attempts": [...]}}]}
```

- `seed` is the requested seed (`--image-seed`). `critic.seed_used` is the seed of the winning attempt.
- Entries are listed in panel order, `1 <= n <= total`. Only judged panels (status `ok` in round 0) have an entry.
- An entry is kept across runs only while its `still_sha256` equals the current file's sha and the panel was not
  rendered again in this run. Otherwise it is dropped or replaced.
- Nothing reads this record except the critic itself. Phase 3 and the movie-ui do not.

### 2.8 `bin/ltx-movie`: options, help, docstring, dry run
- **`_resolve_critic`.** Replace step 5 (the `if not (args.shots and (...)):` block, :1486-1490) with:

  ```python
      if not args.shots:
          print("Error: --critic needs --shots: the image critic judges the shots stills", file=sys.stderr)
          return 2
  ```

  The `--critic-rounds` checks, the `--seed-context` refusal and the `image_critic.py`-missing check stay as they
  are. Update the docstring's first line to "(image critic spec 2.9; zimage critic spec 2.8)".
- **Accepted side effect.** A `--shots --seed-image S --seed-edit-model as-is --seed-outpaint --critic` run is now
  accepted. Its Phase 0 outpaint is judged by the critic (`_phase0_seed_outpaint`, :2131-2173), as it already is
  for a Qwen seed edit. This is accepted and is tested in ZCT14.
- **`--critic` help** (replace the whole string):

  ```
  with --shots: the local VLM (bin/story-server mlx-vision) judges every panel's still for broken bodies and redoes the failures with new seeds, between the stills batches: the Qwen edits of the seed (--seed-image with a Qwen --seed-edit-model ID), the Qwen-Image-2.1 stills (--qwen-stills-model ID) or the Z-Image stills (otherwise; panel 1 of --seed-edit-model as-is is the seed and is not judged, nor are the --cast-refs-model panels); the best attempt is kept and flagged when none passes. See docs/superpowers/specs/2026-11-27-image-critic-design.md and 2026-12-06-zimage-critic-and-allow-contact-design.md.
  ```

- **Docstring.** Insert one new paragraph right after the Image critic paragraph (after :124, before "Seed outpaint
  (docs/"), separated by blank lines:

  ```
  Z-Image critic (docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md): --critic with --shots
  and Z-Image stills judges every still the stills groups rendered, with the local VLM, after the groups, and renders
  the failures again in their stills group with new seeds (bin/ltx-story-images --panel-seed); the best attempt is the
  still, and zimage_stills.json records each panel's verdict. Panel 1 of --seed-edit-model as-is (the seed) and the
  --cast-refs-model panels are not judged.
  ```

- **Dry run.** Add this function before `_print_shots_stills_plan`:

  ```python
  def _print_zimage_critic_plan(args):
      """The dry-run line of the Z-Image critic (zimage critic spec 2.8); nothing without --critic."""
      if not getattr(args, "critic", False):
          return
      text = ZIMAGE_CRITIC_DRY % (2 if args.critic_rounds is None else args.critic_rounds,
                                  _zimage_stills_paths(_story_paths(args.story_id)["story_dir"])["record"])
      if _shots_zimage_seed(args):
          text += ZIMAGE_CRITIC_DRY_SEED
      if getattr(args, "cast_refs", None):
          text += ZIMAGE_CRITIC_DRY_CAST_REFS
      print(text)
  ```

  In `_print_shots_stills_plan`, call `_print_zimage_critic_plan(args)` immediately before the `return` of the
  `force_story` branch, and as the last statement of the function (after the group loop). The `2` mirrors the
  seed-outpaint dry run (:4750-4752), which also does not load `image_critic.py` in a dry run.
- `tests/fixtures/movie_ui/ltx-movie-help-current.txt` needs **no** change for Part A. `ltx-movie` gains no flag,
  and `--panel-seed` belongs to `ltx-story-images`, which the fixture does not cover. Verified: the fixture lists
  `ltx-movie --help` option lines only.

### 2.9 The movie-ui (Compose)
- **`movie_ui_lib._rule_critic`.** Replace the condition and the message:

  ```python
      if critic and not (fields.get("mode") == "shots"
                         and (fields.get("seed_upload") is None
                              or fields.get("seed_edit_model") not in (None, "as-is"))):
          return ["the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode "
                  "without a seed image"]
  ```

  Docstring: `V1 rule 12f (image critic spec 2.10, Qwen stills spec 2.7, zimage critic spec 2.9): critic is a
  bool, and true only on a shots run whose stills are Qwen edits of a seed, or on a shots run without a seed (Qwen
  or Z-Image stills).`
- **[spec choice]** A seed as-is run with the critic stays refused in the UI (rule 12f). It remains CLI-only, as
  0.3 states.
- **`build_argv`, shots branch.** Add an `elif` to the Qwen-stills `if`:

  ```python
          if fields.get("qwen_stills_model") is not None and not fields["seed_upload"]:   # Qwen stills spec 2.7
              ...                                                                         # unchanged
          elif not fields["seed_upload"] and fields.get("critic") is True:
              argv.append("--critic")   # zimage critic spec 2.9: the Z-Image stills
  ```

- **`static/movie-ui/index.html`.** Insert this as its own line right after the `</div>` that closes
  `c-st-qwen-box` and before `<label data-field="model">`. It has no `data-field` attribute:

  ```html
      <label id="c-zi-critic-box" hidden><input id="c-zi-critic" type="checkbox"> Image critic: the local VLM checks every panel's Z-Image still for broken bodies (extra, missing or fused limbs, warped faces or hands) and renders the failures again with new seeds, up to 2 more times; the best attempt is kept, and flagged when none passes. Each round adds a VLM start and a Z-Image load per stills group.</label>
  ```

- **`static/movie-ui/app.js`:**
  - In `updateComposeButtons`, right after the `show($("#c-st-critic-box"), ...)` line, add:

    ```js
        show($("#c-zi-critic-box"), mode === "shots" && engine === "zimage"
          && !(($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked)
          && !(S.options && S.options.supported && S.options.supported.critic === false));   // zimage critic spec 2.9
    ```

  - In `composeFields`, right after the `if (qwenStills) { out.critic = ...; }` line, add:

    ```js
        if (out.mode === "shots" && !out.seed_upload && !byFolder && !qwenStills) { out.critic = supported.critic !== false && $("#c-zi-critic").checked; }   // zimage critic spec 2.9
    ```

  - In `fillCompose`, right after `$("#c-st-critic").checked = f.critic === true;`, add:

    ```js
        $("#c-zi-critic").checked = f.critic === true && f.mode === "shots" && !f.seed_upload && !f.qwen_stills_model;   // zimage critic spec 2.9
    ```

  - Why the `fillCompose` rule has the extra conditions: `tests/test_movie_ui_qwen_stills.py`'s Review Focus 2
    test (:343-354) restores a Qwen-stills job with `critic: true` on a workspace without `--qwen-stills-model`,
    and expects `off.critic` to be `False`. Restoring `c-zi-critic` from that job would send `--critic` for
    Z-Image stills the user never asked to have judged.

### 2.10 `movie_ui_batch.py`: unchanged in Part A (verified by reading `merge`, :206-273)
Take an original that is an unseeded shots Z-Image run with `critic: true` (and `qwen_stills_model: null`).
- **A variant with no stills or seed or mode key** (for example `narrative`, `goal`, `model`). `critic` stays
  `True`, the fork passes the new rule 12f, and the fork runs the Z-Image critic. That is correct.
- **A variant with `width` or `height`** (no seed outpaint). The loop sets `critic = False` (:225). The Qwen-stills
  restore block (:256-260) does not apply, because `qwen_stills_model` is `None`. So the fork drops the critic.
  This is valid (V1 passes) and visible in the cell's diff (`critic` is in `GROUPS[1]`). It differs from a Qwen-stills
  fork, which keeps its critic. That difference is accepted for Part A and listed in Section 9.
- **A variant with `seed_upload: "<id>"`.** `critic` stays `True`, `seed_edit_model` stays `None`, and V1 rule 12f
  refuses the cell. The cell shows the error. This is the same pre-existing behaviour as a Qwen-stills original
  (the stale `True` is refused, never run silently).
- **A variant with `mode: "chained"` or `"no_stills"`.** The `mode != "shots"` line clears `critic`.

No silent misbehaviour exists, so `movie_ui_batch.py` keeps `'seed_conform'` exactly twice and `'image_critic'`
absent, and is not edited in Part A.

---

## 3. Part B: `--allow-contact`

### 3.1 Approaches considered (the user chose A)

| | Approach | For | Against |
|---|---|---|---|
| **A (chosen)** | A boolean `--allow-contact` (shots only, default off) swaps every no-contact text for a `_CONTACT` variant, and skips S7 and S8. | One switch, one field, one batch level. Default texts stay byte-identical. | All-or-nothing: a contact story can still choose to split a beat, and contact is allowed for every pair. |
| B | An enum (`--contact none|cast|all`) or a per-pair list. | Finer control. | More parser, UI and batch surface for an unproven benefit. The planner model may not follow pair-specific rules. |
| C | No code: tell the user to use chained mode. | Zero cost. | Chained mode has no stills per shot, no per-panel cast LoRAs and no cast-refs. It is not the user's pipeline. |

### 3.2 `character_lib.py`
**Who may touch [spec choice, Decision 1].** With `--allow-contact`, **any two characters in the same beat or
shot** may touch, whether or not they are catalog characters. This matches how the default robust engine already
works:
- `build_cast_block` is called only at `bin/ltx-movie:1180`, for the legacy template. The robust engine never
  sends the cast-block rules.
- `SHOTS_HARD_RULES = ("S1", "S3")` (`story_engine.py:4334`), so S10 is advisory in the robust engine.
- A beat's `cast` lists every plan character in it, catalog or not.

So S8 is skipped entirely when the flag is on. The contact key line needs only `len(beat["cast"]) == 2` and has
no `cast_name` requirement (3.3). Both cast-block rules Three and Four get contact variants for the legacy
template. S10 is unchanged.

**Known limit [spec choice].** With `--story-legacy`, every shots rule is fatal, and S10 still requires a non-cast
person in a cast shot to be "far in the background". A legacy contact shot between a catalog character and a
non-catalog roster character can therefore still trip S10 and be rewritten. The robust engine is not affected,
because S10 is advisory there. See 7.2.

- **`shots_violations`** gains a last kwarg `allow_contact=False`:
  - The S7 block (from `found = find_phrases(...)` through its `out.append(...)`, :1282-1290) runs only
    `if not allow_contact`.
  - The S8 loop (`for label, key in (("Motion", "motion"), ("Image", "image")):`, :1291-1300) runs only
    `if not allow_contact`.
  - Everything else (S1-S6, S9-S12, the order) is unchanged.
  - Add this sentence to the docstring: `allow_contact (--allow-contact, zimage critic and allow contact spec 3.2)
    skips S7 and S8.`
- New constants after `SHOTS_REWRITE_TEMPLATE`. The existing constants' source is not edited:

  ```python
  # Allow contact spec 3.2: rules Three and Four of the shots cast block when --allow-contact lets any two characters
  # in a shot touch.
  SHOTS_CAST_RULE_THREE = (
      "Three: any other person may appear in such a shot only far in the background, small in the frame, never "
      "touching them and never within arm's reach of them; the sentence that mentions that person says \"far in the "
      "background\", the Image: names no other person anywhere else -- not as someone a character looks at, and not "
      "even in a possessive -- and the shot's Motion: names none of the other characters; when one of these "
      "characters and another person act on each other at close range -- a grab, a blow, a shove -- show it by "
      "cutting: first a shot of the other person performing the action, then a separate shot of this character's "
      "reaction.")
  SHOTS_CAST_RULE_THREE_CONTACT = (
      "Three: any other person in such a shot is far in the background, small in the frame -- the sentence that "
      "mentions that person says \"far in the background\" -- unless the shot is one exchange of contact between one "
      "of these characters and that person (a grab, a blow, a shove, a taken hand), in which case both are in frame "
      "for the whole shot and the shot's Motion: names both of them; in every other shot the Image: names no other "
      "person anywhere else -- not as someone a character looks at, and not even in a possessive -- and the shot's "
      "Motion: names none of the other characters.")
  SHOTS_CAST_RULE_FOUR = ("Four: when two of these characters share a shot they never touch -- no taken hand, no "
                          "hand-off, no grappling, embrace or overlap; show a hand-off or a taken hand as two shots, "
                          "one of each character.")
  SHOTS_CAST_RULE_FOUR_CONTACT = (
      "Four: two of these characters may share a shot and touch -- a blow that lands, a block, a grapple, a shove, a "
      "hand-off, a taken hand, an embrace -- when the story calls for it; such a shot shows ONE exchange between "
      "exactly those two characters, both in frame for the whole shot, its Image: contains both identity sentences, "
      "and its Motion: names both of them.")
  SHOTS_CAST_BLOCK_RULES_CONTACT = SHOTS_CAST_BLOCK_RULES.replace(
      SHOTS_CAST_RULE_THREE, SHOTS_CAST_RULE_THREE_CONTACT).replace(SHOTS_CAST_RULE_FOUR, SHOTS_CAST_RULE_FOUR_CONTACT)
  SHOTS_REWRITE_SPLIT_SENTENCE = ("Where a shot showed two people touching, replace it with a wind-up shot of the one "
                                  "acting and a reaction shot of the one acted on. ")
  SHOTS_REWRITE_TEMPLATE_CONTACT = SHOTS_REWRITE_TEMPLATE.replace(SHOTS_REWRITE_SPLIT_SENTENCE, "")
  ```

  `SHOTS_CAST_RULE_THREE`, `SHOTS_CAST_RULE_FOUR` and `SHOTS_REWRITE_SPLIT_SENTENCE` each occur exactly once in
  their source constant. This was verified at `71a6c26` by evaluating the three `.count(...)` calls (`1 1 1`), and
  ACT2 asserts it.

  **[spec choice, Decision 1]** Both rules Three and Four are varied, so the legacy prompt never forbids contact
  between any two characters in a shot. The "far in the background" part of rule Three stays for every other
  person, which matches S10. S10 itself is unchanged; see the known limit above.
- **`build_cast_block(members, shots=False, allow_contact=False)`.** Replace its rules line with:

  ```python
      lines.append((SHOTS_CAST_BLOCK_RULES_CONTACT if allow_contact else SHOTS_CAST_BLOCK_RULES) if shots
                   else CAST_BLOCK_RULES)
  ```

- **`shots_rewrite_block(violations, panels, allow_contact=False)`.** Replace the return with:

  ```python
      return (SHOTS_REWRITE_TEMPLATE_CONTACT if allow_contact else SHOTS_REWRITE_TEMPLATE) % ("\n".join(lines), panels)
  ```

### 3.3 `story_engine.py`
- **`StoryContext`** gains the field `"allow_contact"` **last**, and the defaults become
  `defaults=(True, None, None, None, (), False)`.
- New constants:
  - Place this after `MODE_RULES`:

    ```python
    # Allow contact spec 3.3: the planner rule of a shots movie with --allow-contact (replaces MODE_RULES["shots"]).
    SHOTS_CONTACT_MODE_RULES = (
        "Rules for this movie: contact is allowed. When two characters fight or touch -- a strike that lands, a "
        "block, a grapple, a shove, a hand-off, a taken hand -- make it one beat whose cast is exactly those two "
        "characters, both on screen, and give that beat ONE exchange: one character acts and the other receives or "
        "answers that one action. One beat is still one action: a fight takes several beats, one exchange each.\n\n")
    ```

  - Place this after `SHOTS_PANEL_RULES`:

    ```python
    SHOTS_PANEL_RULES_CONTACT = (
        "Rules for this shot: two characters may touch on screen when this beat is a fight or a touch between "
        "them, and then both stay in frame for the whole shot; nothing outside the frame is ever mentioned, and who "
        "faces whom is shown with fixed left and right screen direction.\n\n")
    ```

  - Add this new `KEY_LINE_TEMPLATES` entry right after `"shots_motion"`:

    ```python
        "shots_motion_contact": (
            "motion: W1 to W2 words: ONE sentence naming BOTH characters of this shot by their referring phrases and "
            "the ONE exchange between them during these @@SECONDS@@ seconds: the first character performs one "
            "physical action on the second, and the second receives or answers it in the same sentence, after a "
            "comma and \"who\" (for example \"<first phrase> drives a fist at <second phrase>, who blocks it with a "
            "raised forearm\"), told in concrete detail (where in the frame each one is and where they end), then "
            "the camera sentence. Both stay in frame. Never chain actions with then, while, meanwhile, "
            "simultaneously, afterwards, followed by or a comma before and, and never use a semicolon."),
    ```

    This text contains none of "slowly", "Do not mention the camera" or "camera or lens"
    (`tests/test_story_engine.py:3024`, `tests/test_dialogue.py:732`). The single-sentence "who" form passes S5
    (one action sentence, no chain word, no ", and") and T2/T3 (`action_units` counts one sentence).
- **Selection:**
  - At :1328: `("@@MODE_RULES@@", SHOTS_CONTACT_MODE_RULES if ctx.mode == "shots" and ctx.allow_contact else
    MODE_RULES[ctx.mode]),`
  - At :4362: `rules = SHOTS_PANEL_RULES_CONTACT if ctx.allow_contact else SHOTS_PANEL_RULES`
  - In the key-line loop, insert this branch right after the `shots_image_seeded` branch and before the generic
    `else`:

    ```python
            elif ctx.mode == "shots" and key == "motion" and ctx.allow_contact and len(beat["cast"]) == 2 and not speaks:
                line = KEY_LINE_TEMPLATES["shots_motion_contact"]
    ```

    **[spec choice]** A speaking beat keeps `shots_motion`, because the speaking sentences appended to it assume
    one speaker. A one-person beat keeps `shots_motion`. **[spec choice, Decision 1]** The condition does not look
    at `cast_name`: any two plan characters in the beat get the contact line, catalog or not.
- **Checks.** Add `allow_contact=ctx.allow_contact` to the `lib.shots_violations(...)` calls at :4317, :5781 and
  :5830. The call at :5717 inside `plan_free_report` is **not** changed: its only caller, `_undeclared_gate`
  (:5722), keeps only N15 lines, and it builds its own `StoryContext` (default `False`).
- **plan.json is the source of truth on a re-check [spec choice, Decision 2].** In `recheck(ctx, legacy_validate)`,
  insert this block right after the `if plan is not None: ... ctx = ctx._replace(panels=..., panels_target=...)`
  block (:5752-5758) and before the next `if plan is not None:` (:5759):

  ```python
      if (plan is not None and ctx.mode == "shots" and plan.get("allow_contact") is True
              and not ctx.allow_contact):
          print(PLAN_ALLOW_CONTACT_NOTE)
          ctx = ctx._replace(allow_contact=True)
  ```

  Add this constant after `SHOTS_PANEL_RULES_CONTACT`:

  ```python
  PLAN_ALLOW_CONTACT_NOTE = ("note: plan.json was planned with --allow-contact; keeping it on (to turn it off, "
                             "replan with --force-story and without --allow-contact)")
  ```

  - Both later re-check calls of `shots_violations` (:5781, with the plan, and :5830, the fallback after a
    malformed plan) then see `ctx.allow_contact` as **flag given OR plan.json has `"allow_contact": true`**.
  - When `load_plan` returns `None` (no plan, another mode, a stale panel count), the flag alone decides.
  - **Why only `recheck`.** The re-check is the only path that keeps an existing plan.json:
    - `_phase1_robust` (`bin/ltx-movie:2631-2640`) re-checks when story.md exists and `--force-story` is not
      given.
    - Every other robust path writes a fresh plan from the context. The generation-check call at :4317 runs on
      the plan `normalize_plan` just built from `ctx.allow_contact`, which is the flag. So that plan and its
      checks always agree with the flag.
  - Applying the OR in `_story_context` instead would make `--force-story` without the flag re-read the old
    plan.json and keep contact on, which is the reverse of "replan without the flag turns it off". So
    `_story_context` keeps `allow_contact=bool(getattr(args, "allow_contact", False))` (3.4).
  - A rerun without the flag therefore cannot turn contact off on a planned story. The user replans with
    `--force-story` and without `--allow-contact`.
- **`normalize_plan`.** Right after the `plan = {...}` literal (:1488-1493), add:

  ```python
      if ctx.allow_contact:
          plan["allow_contact"] = True       # allow contact spec 3.3: recorded only when on
  ```

  A default plan's keys and their order are unchanged (`test_ct4`).

### 3.4 `bin/ltx-movie`
- **Parser.** Add this right after the `--redo` argument:

  ```python
      parser.add_argument("--allow-contact", dest="allow_contact", action="store_true", default=False,
                           help="with --shots: any two characters in a shot may touch on screen -- a strike that "
                                "lands, a block, a grapple, a hand-off -- in one shot with both in frame, instead of "
                                "the default split into a shot of the one acting and a shot of the one acted on; the "
                                "S7 and S8 shot rules are not checked. A story planned with it keeps it on a re-check "
                                "(plan.json). Contact shots render less reliably. See "
                                "docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md.")
  ```

- **Resolver.** Add this after `_resolve_shots`:

  ```python
  def _resolve_allow_contact(args):
      """--allow-contact (allow contact spec 3.4): returns 0, or 2 after one Error: line. Touches nothing."""
      if getattr(args, "allow_contact", False) and not args.shots:
          print("Error: --allow-contact needs --shots: it lifts the shots-mode rule that two people never touch on "
                "screen", file=sys.stderr)
          return 2
      return 0
  ```

  In `main`, call it right after `_resolve_shots`, with the same `rc = ...; if rc: return rc` shape.
  **[spec choice, Decision 1]** It requires only `--shots`. It does not require two `--character` members, because
  contact is open to any two characters in a shot.
- **Legacy template.** Add this after `STORY_PROMPT_TEMPLATE_SHOTS`:

  ```python
  # Allow contact spec 3.4: (old, new) passages of STORY_PROMPT_TEMPLATE_SHOTS with --allow-contact, applied before
  # .format, each exactly once.
  SHOTS_CONTACT_REPLACEMENTS = (
      ('Motion: <10-25 words: one sentence naming ONE character by their referring phrase and the ONE physical action '
       'they perform during these {seconds} seconds, then a separate short sentence about the camera, for example '
       '"The camera stays static.">',
       'Motion: <10-25 words: one sentence naming ONE character by their referring phrase and the ONE physical action '
       'they perform during these {seconds} seconds -- or, in a contact shot, naming BOTH characters by their '
       'referring phrases and the ONE exchange between them -- then a separate short sentence about the camera, for '
       'example "The camera stays static.">'),
      ("The Motion: action sentence gives one character one action: never chain",
       "The Motion: action sentence gives one character one action, or a contact shot's two characters one "
       "exchange: never chain"),
      ("Fights and touch. Two people never touch on screen. Split every strike, grab, push, thrust or block into two "
       "consecutive panels: first a wind-up shot that shows only the attacker (raising the blade, drawing back the "
       "arm, lunging forward), then a hard cut to a reaction shot that shows only the person who is hit (recoiling, "
       "staggering, clutching the wound, falling). The contact itself is never on screen; the cut implies it. Show a "
       "hand-off, a taken hand or a helping hand the same way: one shot of the person who gives or reaches, then one "
       "shot of the person who receives. Each of these shots shows one person, and its Motion: names no one else.",
       "Fights and touch. Any two characters may touch on screen, whether or not they are in the Cast list. Show each "
       "strike, grab, push, thrust, block, hand-off or taken hand between two characters as one contact shot with "
       "both of them in frame for the whole shot: its "
       "Image: describes both (each with their sentence from the Characters section) where they stand at the start "
       "of the exchange, and its Motion: is one sentence naming both by their referring phrases in which the first "
       "acts and the second receives or answers it after a comma and \"who\" (for example: <first phrase> swings a "
       "sword at <second phrase>, who blocks it with a raised blade). One shot is one exchange, so a fight takes "
       "several shots. A shot shows at most two characters."),
  )
  ```

  None of the new texts contains `{` or `}` other than `{seconds}`.
- **`build_story_prompt`.** Add the last keyword parameter `allow_contact=False`. Before `rendered = template.format(...)`,
  add:

  ```python
      if shots and allow_contact and not no_stills:
          for old, new in SHOTS_CONTACT_REPLACEMENTS:
              if template.count(old) != 1:
                  raise ValueError("the shots story template no longer has exactly one %r passage" % old[:40])
              template = template.replace(old, new, 1)
  ```

  The three callers (:2264, :2426, :4793) add `allow_contact=getattr(args, "allow_contact", False)`.
- **Cast block.** At :1180, call `lib.build_cast_block(members, shots=getattr(args, "shots", False),
  allow_contact=getattr(args, "allow_contact", False))`. `_resolve_allow_contact` runs before `_resolve_casting`.
- **Legacy checks.** `_shots_check(lib, story_md, expected_panels, members, repair=False, allow_contact=False)`
  passes `allow_contact=allow_contact` to `lib.shots_violations`. Both callers (:2761, :2823) pass
  `allow_contact=getattr(args, "allow_contact", False)`. At :2801 the call becomes
  `lib.shots_rewrite_block(violations, args.panels, allow_contact=getattr(args, "allow_contact", False))`.
- **Legacy rerun hint [spec choice, Decision 2].** The legacy engine writes no plan.json, so it cannot remember the
  flag. In `_phase1_shots_finish`, the `if violations and authored is None:` branch (:2763-2769) exits 2 on an
  existing story.md. Right after its `print("Hand-edit %s ..." % story_md, file=sys.stderr)` and before
  `return 2`, add:

  ```python
          if not getattr(args, "allow_contact", False) and any(
                  ": S7 cast and extra:" in v or ": S8 contact:" in v for v in violations):
              print(ALLOW_CONTACT_RERUN_HINT, file=sys.stderr)
  ```

  Add this constant after `SHOTS_CONTACT_REPLACEMENTS`:

  ```python
  ALLOW_CONTACT_RERUN_HINT = "Hint: if this story was written with --allow-contact, pass --allow-contact again."
  ```

  The substrings match `shots_violations`' formats `"panel %d: S7 cast and extra: ..."` and
  `"panel %d: S8 contact: ..."` (`character_lib.py:1286`, :1298). There is no `re`. The other exits of
  `_phase1_shots_finish` (rewrites exhausted, exit 1) are unchanged.
- **Robust engine context.** `_story_context` adds `allow_contact=bool(getattr(args, "allow_contact", False))` as
  the last keyword of `engine.StoryContext(...)`.
- **Docstring.** Insert one paragraph right after the Z-Image critic paragraph (2.8):

  ```
  Allow contact (the same spec): --allow-contact with --shots lets any two characters in a shot touch on screen, both
  in frame: the planner, the panel writer, the legacy template, the cast block and the rewrite request say so, and
  the S7 and S8 shot rules are not checked. plan.json records "allow_contact": true, and a re-check of that story
  keeps contact on even without the flag.
  ```

- `--story-prompt-override` with `--allow-contact` is not refused. The override is used verbatim, and only the
  checks change. **[spec choice]**

### 3.5 `bin/iterate-story`
In `build_engine_cmd`, change the shots branch to:

```python
    if plan["mode"] == "shots":
        cmd.append("--shots")
        if plan.get("allow_contact") is True:
            cmd.append("--allow-contact")      # allow contact spec 3.5
```

### 3.6 Not touched, and why
- **S5, T2, T3** (one action per clip). A contact shot is still one exchange in one sentence.
- **P14** (speaker-only coercion for speaking beats). Dialogue framing is a separate rule, and a speaking beat
  keeps the default key line.
- **S10** (extras in the background) and **S6** (at most two cast per shot, `MAX_CAST["shots"] = 2`). S10 is
  advisory in the robust engine and hard only in `--story-legacy`, where it is a known limit for contact between a
  catalog character and another person (3.2, 7.2).
- **`bin/judge-story`.** It judges what was written and has no contact rule.
- **Chained mode.** It already has no contact rule. `--allow-contact` without `--shots` is refused.
- **`SHOTS_RULE_GUIDANCE`** (the S7 and S8 lines). With `allow_contact` there are no S7 or S8 violations, so the
  lines are never used.

### 3.7 The movie-ui
- **`movie_ui_lib.DEFAULT_FIELDS`.** The line becomes
  `"story_legacy": False, "judge": False, "allow_contact": False, "no_low_ram": False, "panel_timeout": None,`.
  That makes 38 keys.
- **`movie_ui_lib.FIELD_FLAGS`.** Insert `("allow_contact", ("--allow-contact",)),` right after
  `("shots", ("--shots",)),`. That makes 36 entries. **Correction to the task brief:** "appended at the end" would
  break three pins of the tail: `test_set21` (`tests/test_movie_ui_shots_seed.py:159`), `test_xrt19`
  (`tests/test_movie_ui_extra_refs.py:61`) and `test_qet33` (`tests/test_movie_ui_qwen_edit.py:117`). No test pins
  the entry after `shots`.
- **V1 rule 12i.** Add this after `_rule_qwen_stills`:

  ```python
  def _rule_allow_contact(fields):
      """V1 rule 12i (allow contact spec 3.7): allow_contact is a bool, and true only in shots mode."""
      value = fields.get("allow_contact", False)
      if not isinstance(value, bool):
          return ["allow contact must be true or false"]
      if value and fields.get("mode") != "shots":
          return ["allow contact needs shots mode"]
      return []
  ```

  In `validate_fields`, add `errors += _rule_allow_contact(fields)` followed by the comment `# 12i`, right after
  the `# 12h` line.
- **`build_argv`, shots branch.** As the last statement of the `if fields["mode"] == "shots":` block, after the
  Qwen-stills `if` / Z-Image `elif` of 2.9, add:

  ```python
          if fields.get("allow_contact") is True:
              argv.append("--allow-contact")   # allow contact spec 3.7
  ```

- **`index.html`.** Insert this as its own line right after the Mode `</select></label>` and before
  `<label>Stills engine`. It has no `data-field`:

  ```html
    <label id="c-allow-contact-box" hidden><input id="c-allow-contact" type="checkbox"> Allow contact: any two characters in a shot may touch (a strike that lands, a grapple, a taken hand) instead of being cut into a shot of each. Contact shots render less reliably.</label>
  ```

- **`app.js`:**
  - In `updateComposeButtons`, right after `show($("#c-check-seams-box"), mode === "chained");`:

    ```js
        show($("#c-allow-contact-box"), mode === "shots" && !(S.options && S.options.supported && S.options.supported.allow_contact === false));   // allow contact spec 3.7
    ```

  - In `composeFields`, right after the `out` literal's closing `};`:

    ```js
        out.allow_contact = out.mode === "shots" && supported.allow_contact !== false && $("#c-allow-contact").checked;   // allow contact spec 3.7
    ```

  - In `fillCompose`, right after `$("#c-judge").checked = Boolean(f.judge);`:

    ```js
        $("#c-allow-contact").checked = f.allow_contact === true;   // allow contact spec 3.7
    ```

  - In `BATCH_SETTINGS`' Re-plan group, the tail becomes
    `["judge", "Judge with Claude"], ["allow_contact", "Allow contact"]]]`.
  - In `BATCH_CONTROLS`, add `allow_contact: "#c-allow-contact"` after `judge: "#c-judge"`.
  - In `settingControl`, the checkbox list becomes `["no_low_ram", "auto_lora", "story_legacy", "judge",
    "allow_contact"]`.

### 3.8 `movie_ui_batch.py` (Part B changes it)
- **`FIELD_LEVELS`.** Add `"allow_contact": "replan"` after `"judge": "replan",` on the same line, which makes
  33 keys. `FIXED_KEYS` is unchanged (5).
- **`merge`.** The `mode != "shots"` block becomes:

  ```python
      if fork["mode"] != "shots":
          fork["critic"] = False              # rule 12f: the critic is for shots mode only
          fork["allow_contact"] = False       # rule 12i: contact is for shots mode only
  ```

  **Decision:** a fork of a contact run into chained or no-stills clears the flag. A replan-level fork into shots
  keeps it. `'seed_conform'` stays exactly twice and `'image_critic'` stays absent.
- `GROUPS` and `COPY_FILES` are unchanged.

### 3.9 The help fixture
In `tests/fixtures/movie_ui/ltx-movie-help-current.txt`, insert these 4 lines right after the 4-line `--redo`
block (after the line `                        panels; every other panel is reused`):

```
  --allow-contact       with --shots: any two characters in a shot may touch on screen
                        -- a strike that lands, a block, a grapple, a hand-off
                        -- in one shot with both in frame; the S7 and S8 shot
                        rules are not checked
```

`parse_help_flags` reads only lines that start with `"  -"`, so only the first line matters.

---

## 4. Shared plumbing and pins

### 4.1 Pinned-commit tests
- **`test_mut26`** (`tests/test_movie_ui_builder.py:276-306`) pins `BASELINE =
  "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"`. That is the last commit touching any `PIPELINE_FILES` member,
  including fix commits. Members touched here: `bin/ltx-movie`, `bin/ltx-story-images`, `story_engine.py`,
  `character_lib.py`, `bin/iterate-story`.
  - After the last code commit touching them, make one test-only commit (P1). It sets `BASELINE` to
    `git log -1 --format=%H -- bin/ltx-movie bin/ltx-mlx-render bin/ltx-story-images bin/ltx-story-manifest
    bin/ltx-story-video bin/ltx-chain bin/ltx-generate bin/ltx-host-prep bin/ltx-host-restore bin/character
    bin/lora-catalog bin/judge-story bin/judge-clips bin/judge-stills bin/iterate-story bin/qwen-agent
    story_engine.py character_lib.py character_dataset.py lora_catalog.py pipeline_log.py z_image_skill.py
    ltx2_mlx_video_skill.py`.
  - It appends `, then to <that sha> (Z-Image critic and allow contact).` to the comment chain, before
    `# This invariant holds`.
  - A later fix commit touching a pipeline file needs another such re-pin right after it.
- **`test_cl_t34`** (`tests/test_movie_ui_seed_loras.py:403-427`) pins the `FIELD_LEVELS` literal and
  `8e29c8317ebc04bf95a3c2440cbea7d9504b2623` (three occurrences, :423-425).
  - The literal gains `"allow_contact": "replan"` in the Part B UI commit (B4), because it must match the code.
  - The sha changes in a separate test-only commit (P2) to `git log -1 --format=%H -- movie_ui_batch.py`, in all
    three occurrences.
- **Between B4 and P2, and between A2 and P1**, `test_cl_t34` and `test_mut26` respectively fail by design. Run
  the suite at P2.
- **Merge commits only.** Never amend, rebase or squash a pinned commit. A squash merge would orphan both shas.
- `tests/test_qwen_edit.py` QET11 (:400-404) pins the `NEW_PY` tail. **Do not** add the new test files to `NEW_PY`
  (the Qwen-stills tests are not in it either). Existing files in `NEW_PY` that this spec edits must stay Python
  3.9-compatible and free of `load_module(` and `urllib`: `image_critic.py`, `tests/test_image_critic.py`,
  `movie_ui_lib.py`, `movie_ui_batch.py`, `tests/test_movie_ui_critic.py`, `tests/test_ltx_movie_shots_seed.py`,
  `tests/test_movie_ui_shots_seed.py`, `tests/test_movie_ui_qwen_edit.py`.

### 4.2 Count pins (verified numbers; exact edits in 5.3)

| Pin | Now | After |
|---|---|---|
| `len(lib.FIELD_FLAGS)`: test_location_ui.py:267, test_movie_ui_extra_refs.py:63, test_movie_ui_shots_seed.py:158, test_movie_ui_qwen_edit.py:118 | 35 | 36 |
| `len(supported)`: test_movie_ui_builder.py:139, test_movie_ui_http.py:225 | 35 | 36 |
| `len(lib.DEFAULT_FIELDS)`: test_movie_ui_extra_refs.py:60 | 37 | 38 |
| `(len(FIELD_LEVELS), len(FIXED_KEYS), len(DEFAULT_FIELDS))`: test_movie_ui_batch.py:80, test_movie_ui_qwen_edit.py:356 | (32, 5, 37) | (33, 5, 38) |

### 4.3 Baseline failures
The full suite at `71a6c26` has 28 known environmental failures. They are not regressions:
- 25 batch-fork disk-reserve tests in `tests/test_movie_ui_http.py`;
- `tests/test_vlm_lifecycle.py::test_bt30...`;
- `tests/test_character_dataset.py::test_d2...`;
- `tests/test_story_engine.py::test_rst62...`.

Any other failure is a regression. `test_mu14` (`test_movie_ui_http.py:225`) is not one of the 25 and must pass
after its edit.

---

## 5. Acceptance criteria and named tests

### 5.1 Acceptance criteria
**Part A**
- **ZC1 Off is unchanged.** Without `--critic`, `_phase2_shots` prints the same lines and writes the same files as
  at `71a6c26`. No `zimage_stills.json` or `zimage_stills/` is written, and `_image_critic` is never called.
  `ltx-story-images` without `--panel-seed` is byte-identical.
- **ZC2 `results0` is backward compatible.** Every existing `tests/test_image_critic.py` test passes unchanged.
  With `results0`, round-0 `run_jobs` is never called and `on_result` never fires.
- **ZC3 Only the rendered Z-Image stills are judged.** Not judged: panel 1 on the as-is path, the cast-ref panels,
  and reused panels.
- **ZC4 Only failures are redone, per group, with the critic seeds.** Each round runs one child per group that has
  a failing panel. Each child gets `--only <failing panels of that group>` and
  `--panel-seed N=critic_seed(image_seed, round, N)`.
- **ZC5 Never resident together.** The redo child starts only after `story-server stop` and `wait_for_memory(20.0)`
  (call order asserted).
- **ZC6 Best attempt in `images/`, verdicts recorded.** `images/panel_NN.png` holds the best-scored attempt.
  `zimage_stills.json` holds a critic block per judged panel, and its `still_sha256` matches the file.
- **ZC7 Failures keep the earlier best.** A redo child failure or a memory timeout never leaves `images/` worse or
  half-written, and never changes Phase 2's return code.
- **ZC8 CLI and UI accept the Z-Image critic.** `--critic` needs only `--shots` (the `--seed-context` refusal is
  kept). Compose sends `--critic` for unseeded Z-Image shots when `c-zi-critic` is ticked.

**Part B**
- **AC1 Off is byte-identical.** All six default prompt texts, `plan.json`, argv and checks are unchanged without
  `--allow-contact` (every existing shots, story-engine and UI test passes, apart from the listed count pins).
- **AC2 The checks open, for any two characters.** With `allow_contact`, `shots_violations` reports no S7 or S8,
  whether the two characters are both catalog characters or one is a non-catalog roster character. Every other
  rule (S10 included) is reported exactly as without it.
- **AC3 The prompts swap.** With the flag:
  - the planner gets `SHOTS_CONTACT_MODE_RULES`;
  - the panel writer gets `SHOTS_PANEL_RULES_CONTACT`;
  - any two-character non-speaking beat gets `shots_motion_contact`, with no `cast_name` condition;
  - the legacy template gets the three replacements;
  - the cast block gets the contact rules Three and Four;
  - the rewrite request lacks the split sentence.
- **AC4 Recorded and replayed.** `plan.json` has `"allow_contact": true` only when the flag is on.
  `bin/iterate-story` re-adds `--allow-contact`.
- **AC7 plan.json wins on a re-check.** A robust-engine re-check of a story whose plan.json has
  `"allow_contact": true` keeps contact on without the flag, and prints `PLAN_ALLOW_CONTACT_NOTE` once. A
  `--force-story` replan without the flag writes a plan without the key.
- **AC8 Legacy hint.** A legacy shots story.md that fails on S7 or S8 without the flag exits 2 and ends its
  stderr with `ALLOW_CONTACT_RERUN_HINT`. Without S7 or S8, or with the flag, the hint is absent.
- **AC5 Shots only, everywhere.** The CLI refuses the flag without `--shots`. V1 12i refuses it without shots
  mode. The batch merge clears it on `mode != "shots"`.
- **AC6 Full suite.** `python3 -m pytest -q -p no:cacheprovider tests/` has no failures beyond 4.3, at P2.

### 5.2 New tests

**`tests/test_image_critic.py`** (append; uses `Env`, `FakeQE`, `verdict`, `_att`)
- **ZCT1 `test_zct1_results0_skips_round_zero`.**
  - Setup: 3 jobs from `env.jobs(3)`. Write `b"img:%d" % n` to each `output_path`, and give every output the reply
    `verdict(9)`.
  - Call `env.run(jobs, results0=[{"n": n, "output_path": j["output_path"], "status": "ok", "seconds": None} ...])`.
  - Assert:
    - `env.qe.calls == []` and `env.results == []`;
    - the return equals `(results0, None)` but `is not` the same list;
    - every block is `passed`.
- **ZCT2 `test_zct2_results0_failed_and_blocked_are_not_judged_and_redo_runs`.**
  - Setup: `results0` has job 1 `ok` (reply `verdict(3, ["fused hand"])` then `verdict(8)` for `env.attempt(job1,
    1)`), job 2 `blocked` and job 3 `failed`.
  - Assert:
    - exactly one `run_jobs` call, with jobs `[1]`, `seed == ic.critic_seed(11, 1, 1)` and `on_result is False`;
    - no `vlm_call` for jobs 2 and 3;
    - `env.block(1)["status"] == "passed"`;
    - no block for jobs 2 and 3;
    - `env.bests == [(1, job1["output_path"])]`.
- **ZCT3 `test_zct3_results0_without_ok_does_not_start_the_vlm`.**
  - Setup: every `results0` status is `failed`.
  - Assert: the printed line `critic: not run; no job produced an image`, no `restore_story_server` in the log,
    and a return of `(copy, None)`.
- **ZCT4 `test_zct4_signature`.** `list(inspect.signature(ic.edit_with_critic).parameters)[-1] == "results0"`,
  and its default is `None`.

**`tests/test_ltx_story_images_panel_seed.py`** (new; loads `bin/ltx-story-images` with
`importlib.machinery.SourceFileLoader(...).load_module()`; uses `test_casting_pipeline._fake_zimage` and
`test_ltx_movie_shots_seed.SHOTS_STORY` written to `tmp_path/story.md`)
- **ZCT5 `test_zct5_parse_panel_seeds`.**
  - `_parse_panel_seeds(None, [1, 2]) == ({}, None)`.
  - `_parse_panel_seeds(["2=99"], [1, 2]) == ({2: 99}, None)`.
  - Each of `"2"`, `"x=1"`, `"2=-1"`, `"0=5"`, `"2=1.5"` and `"２=1"` (full-width digit) returns the
    `must be N=SEED` text with `%r` of the spec.
  - `["3=1"]` with selected `[1, 2]` gives `Error: --panel-seed panel 3 is not selected by --only`.
  - `["2=1", "2=5"]` gives `Error: --panel-seed gives panel 2 twice`.
- **ZCT6 `test_zct6_panel_seed_overrides_one_panel`.**
  - Run `main(["--story-md", md, "--out-dir", out, "--only", "1,2", "--seed", "7", "--shots", "--panel-seed",
    "2=99"])`.
  - Assert `== 0`, and that the fake calls' `kwargs["generator"].seed` are `[7, 99]`.
- **ZCT7 `test_zct7_no_panel_seed_is_unchanged`.**
  - Run the same command without `--panel-seed`.
  - Assert the seeds are `[7, 7]`, and that `images.json` has no key other than those at `71a6c26` (`schema_version,
    story_md, width, height, seed, panels`).
- **ZCT8 `test_zct8_dry_run_shows_the_panel_seed`.**
  - Run `--dry-run --shots --seed 7 --only 1,2 --panel-seed 2=99`.
  - Assert that the panel-2 line starts with `2 | ` and contains `| rng 99 |`, and that the panel-1 line contains
    `| rng 7 |`.
- **ZCT9 `test_zct9_source_pins`.** On the file text:
  - `_panel_seed(args.seed, i, grounded)` appears 2 times;
  - `panel_seeds.get(i, _panel_seed(args.seed, i, grounded))` appears 2 times;
  - `_compose_prompt(` appears 3 times;
  - `"source": "generated"` appears 4 times;
  - `"source": "seed"` appears 3 times;
  - `manual_seed(seed_used)` is present;
  - `"\nimport re\n"` is absent.
- **Bad values exit 2.** `main([... "--panel-seed", "x"])` returns `2`.

**`tests/test_ltx_movie_zimage_critic.py`** (new; imports `test_ltx_movie_shots_seed as sse`, its `clean_env`,
`test_image_critic as ict`, and `test_ltx_movie_shots_zimage as sz` for `_z`, `_stills`, `_sha`)

Helper `_fake_child(calls, outcomes)`:
- It is a `_stream_and_tee(cmd, log_path)` stand-in.
- It records `list(cmd)` and reads `--out-dir`, `--only` and every `--panel-seed`.
- For each panel in `--only`, it uses `outcomes.get((n, seed), "ok")`, where the seed comes from `--panel-seed`,
  else `--seed`:
  - `"ok"` writes an 8x8 PNG of colour `(n * 20, seed % 256, 0)` to `<out-dir>/panel_NN.png`;
  - `"blocked"` writes nothing;
  - `"crash"` makes the call write no `images.json` and return 1.
- Otherwise it writes `<out-dir>/images.json` with `{"panels": [{"index", "status"}]}` and returns 0 (1 when any
  panel is not `ok`).

Every test monkeypatches:
- `movie._stream_and_tee` to the fake;
- `movie._wait_for_avail` to `lambda gib, timeout: True` (or `False` in ZCT18);
- `movie._image_critic` to the real `image_critic` with `ict.FakeCD` (the `sse._critic_fakes` pattern, with no
  Qwen fake needed).

The base command is the `phase2_stills` shape: `[py, ltx-story-images, "--story-md", md, "--out-dir", images,
"--only", "1", "--width", "64", "--height", "64", "--seed", "3"]`.

**Args helper (required).** `sse._phase_args` (`tests/test_ltx_movie_shots_seed.py:182-193`) sets exactly these:
`story_id, seed_image, video_width, video_height, image_seed, seed_edit, shots, redo_panels, cast_members,
location_pins, story_engine, no_auto_lora, panels, force_story, global_stills_loras, stills_lora_path`. Verified
by reading it. It sets **no** `critic`, `critic_rounds`, `avail_timeout`, `cast_refs`, `qwen_stills` or
`seed_edit_model`. `_zimage_critic` reads `args.critic_rounds` and the runner reads `args.avail_timeout`, so a
test that reaches the critic would raise `AttributeError` without them. Every test in this file builds its args
with this local helper:

```python
def _zargs(tmp, **overrides):
    """sse._phase_args for an unseeded Z-Image shots run with the critic: no seed image, no Qwen edit, critic on,
    default rounds, avail_timeout 1800, no cast refs, no Qwen stills."""
    values = dict(seed_image=None, seed_edit=None, seed_edit_model=None, critic=True, critic_rounds=None,
                  avail_timeout=1800, cast_refs=None, qwen_stills=None)
    values.update(overrides)
    return sse._phase_args(tmp, **values)
```

- ZCT12 uses `_zargs(tmp, critic=False)`.
- ZCT13, ZCT16, ZCT17, ZCT18, ZCT19, ZCT20 and ZCT21 use `_zargs(tmp)`. Their `avail_timeout` is therefore 1800,
  which is why ZCT18's message ends `after waiting 1800 s`.
- ZCT15 uses `_zargs(tmp, seed_image=os.path.join(tmp, "seed.jpg"), seed_edit_model="as-is")`. That is the as-is
  path, and `_phase_args` writes that seed.
- `sz._z` is not used in this file, because it sets no `avail_timeout`.
- **ZCT10 `test_zct10_resolve_critic`.**
  - `_resolve_critic` returns 0 for:
    - `--shots --critic`;
    - `--shots --seed-image S --critic` with `seed_edit=None`;
    - `--shots --critic` with `qwen_stills` set.
  - It returns 2 with `CRITIC_NEEDS_SHOTS = "Error: --critic needs --shots: the image critic judges the shots
    stills\n"` for `--critic` without `--shots`.
  - `--seed-context` is still refused with its existing text.
- **ZCT11 `test_zct11_help_and_docstring`.** The `--critic` help, normalised with `" ".join(split())`, equals the
  2.8 text. The 2.8 docstring paragraph (normalised) is in `movie.__doc__`, and it comes **before** `"Seed outpaint
  (docs/"`. The docstring still ends with the cast-refs paragraph.
- **ZCT12 `test_zct12_no_critic_is_unchanged`.**
  - Setup: 3 missing stills, `critic=False`, and `movie._image_critic` monkeypatched to raise `AssertionError`.
  - Assert:
    - the return is `0`;
    - one child per group;
    - no `zimage_stills.json` or `zimage_stills/`;
    - stdout lines equal the `71a6c26` lines (`stills group 1/1 (...); log: ...` and `Running: ...`).
- **ZCT13 `test_zct13_end_to_end_redo_one_panel`.**
  - Setup: 3 panels, uncast. Replies: panels 1 and 3 get `verdict(8)`. Panel 2 gets `verdict(3, ["fused left
    hand"])`, then `verdict(9)` on `zimage_stills/critic/panel_02.r1.png`.
  - Assert:
    - the return is `0`;
    - the second child's argv has `--out-dir <story>/zimage_stills/critic/redo1-group01`, `--only 2`, `--shots`,
      and `--panel-seed 2=<image_critic.critic_seed(3, 1, 2)>`;
    - `images/panel_02.png` has the redo bytes;
    - `zimage_stills/critic/panel_02.r0.png` has the round-0 bytes;
    - `zimage_stills.json` has schema `ltx-movie.zimage-stills.v1`, entries 1-3, panel 2's `critic.status ==
      "passed"` and `seed_used == critic_seed(3, 1, 2)`, and every `still_sha256` equals the file's sha;
    - stdout contains `panel 2 -> <images>/panel_02.png (critic: a better attempt of the Z-Image still)` and
      `critic: Z-Image redo of panels 2 (stills group 1: no character LoRAs); log: ...`;
    - the call order in the FakeCD log has `story_server stop` before the redo child.
- **ZCT14 `test_zct14_outpaint_side_effect_and_dry_run`.**
  - `main([... "--shots", "--seed-image", S, "--seed-edit-model", "as-is", "--seed-outpaint", "--critic",
    "--dry-run", ...])` returns 0.
  - Its stdout contains the seed-outpaint `the image critic judges it (at most 2 redo rounds)` text, and
    `ZIMAGE_CRITIC_DRY % (2, <record>) + ZIMAGE_CRITIC_DRY_SEED`.
  - Without `--critic`, no `Image critic: after the stills groups` line is printed.
  - With story.md present (the group loop exit), the line follows the last `Command:` line.
- **ZCT15 `test_zct15_as_is_panel_1_is_not_judged`.**
  - Setup: `_zargs(tmp, seed_image=os.path.join(tmp, "seed.jpg"), seed_edit_model="as-is")` with panels 1-3
    missing and every reply `verdict(8)`.
  - Assert: no `vlm_call` for `panel_01.png`, entries 2 and 3 only, and `critic 2/3` and `critic 3/3` lines.
- **ZCT16 `test_zct16_cast_ref_panels_are_excluded`.**
  - Call `_phase2_shots(args, cmd, exclude=[2])` with critic on.
  - Assert: no child `--only` contains 2, no job or entry for panel 2.
- **ZCT17 `test_zct17_redo_child_crash_keeps_round_zero`.**
  - Setup: panel 2 scores 3, and the redo child outcome is `"crash"`.
  - Assert:
    - stdout has `critic: redo round 1 failed: ltx-story-images exited 1 without writing
      <story>/zimage_stills/critic/redo1-group01/images.json; keeping the best attempts`;
    - `images/panel_02.png` is unchanged;
    - entry 2's `critic.status == "flagged"`, and its last attempt's note is `"the edit failed"`;
    - the return is `0`.
- **ZCT18 `test_zct18_memory_timeout`.**
  - Setup: `_wait_for_avail` returns `False`.
  - Assert: stdout has `critic: redo round 1 of 2 not run: less than 20 GiB available for Z-Image after waiting
    1800 s`, no redo child runs, and panel 2 is `flagged`.
- **ZCT19 `test_zct19_failed_group_still_judged`.**
  - Setup: monkeypatch `movie._shots_stills_groups` to return `[(("ronin",), [1, 3]), (("ronin", "kyra"), [2])]`,
    and have group 2's child block panel 2.
  - Assert:
    - the critic judges only the stills that exist;
    - the blocked panel has no entry;
    - the return is `1`.
  - **Order check (one merged capture) [spec choice].** The error block goes to stderr (`bin/ltx-movie:3040-3051`)
    and `critic: done:` to stdout (`image_critic._say`, which is `print(..., flush=True)`). So separate capsys
    streams cannot show their relative order. Inside the test, after the `capsys` fixture is active, call
    `monkeypatch.setattr(sys, "stderr", sys.stdout)`, so both streams go to capsys' captured stdout. Then
    `out = capsys.readouterr().out` and assert
    `out.index("critic: done:") < out.index("Error: ltx-story-images exited nonzero for 1 of 2 stills groups:")`.
    Both writers look up `sys.stdout` / `sys.stderr` at call time (`print`), so the patch takes effect.
- **ZCT20 `test_zct20_two_groups_one_round`.**
  - Setup: the same `_shots_stills_groups` monkeypatch as ZCT19, all children `ok`, and panels 1 and 2 scoring 3
    in round 0.
  - Assert: the round runs two children (`redo1-group01`, then `redo1-group02`), each with its own `--only` and
    `--panel-seed`.
- **ZCT21 `test_zct21_reuse_and_record_pruning`.**
  - Setup: rerun with every still present and a record holding a matching entry for 1 and a stale sha for 3.
  - Assert:
    - no child runs;
    - stdout has `critic: every Z-Image still of this run was reused; nothing to judge`;
    - the record file is unchanged (mtime and bytes).
  - Then call it again with `args.redo_panels = [3]` (the `--redo 3` state): entry 1 is kept, and entry 3 is
    replaced with a new block.

**`tests/test_movie_ui_zimage_critic.py`** (new; uses `movie_ui_testutil as mt`, the `v1_env` fixture pattern of
`test_movie_ui_critic.py`, and `test_movie_ui_shots_zimage._compose_page_code`, `_node`, `_page`)
- **ZCT30 `test_zct30_rule_12f`.**
  - `errors(critic=True, mode="shots") == []`.
  - `errors(critic=True, **QS) == []`, where `QS` is `tests/test_movie_ui_qwen_stills.py`'s Qwen-stills field set.
  - `errors(critic=True, mode="chained") == [RULE_12F_NEW]`.
  - `errors(critic=True, seed_upload=UP, mode="shots", seed_edit_model="as-is") == [RULE_12F_NEW]`.
  - `RULE_12F_NEW = "the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode
    without a seed image"`.
- **ZCT31 `test_zct31_build_argv`.** For unseeded shots with `critic=True`, `argv[argv.index("--shots") + 1] ==
  "--critic"` and `"--critic"` appears once. With `critic=False`, it is absent. With chained mode, it is absent.
- **ZCT32 `test_zct32_page`.**
  - `html.count('id="c-zi-critic-box"') == 1`.
  - `'<label id="c-zi-critic-box" hidden>'` is in the html and has no `data-field`.
  - The order is `html.index('id="c-st-qwen-box"') < html.index('id="c-zi-critic-box"') < html.index('<label
    data-field="model">')`.
  - Each of the three app.js lines of 2.9 appears exactly once, in its named function (`_function`).
  - `js.count('$("#c-critic").checked') == 2` still holds.
- **ZCT33 `test_zct33_compose_and_fill_in_node`.**
  - Setup: the `STILLS_FAKE`-style harness, `S.options = {supported: {qwen_stills: true}}`, `S.composeStillsEngine
    = "zimage"`, size radio, `$("#c-zi-critic").checked = true`.
  - Assert:
    - `composeFields("movie").critic === true`;
    - the same with `$("#c-zi-critic").checked = false` gives `false`;
    - folder radio gives `false`;
    - chained gives `false`;
    - `supported.critic === false` gives `false`;
    - `fillCompose({mode: "shots", seed_upload: null, critic: true})` sets `c-zi-critic` to `true`;
    - `fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", critic: true})` sets it to
      `false`.
- **ZCT34 `test_zct34_batch_merge_facts`.**
  - Original: unseeded shots, `critic: true`, `qwen_stills_model: None`.
  - Assert:
    - a `narrative` variant gives `fork["critic"] is True` and V1 `[]`;
    - a `width: 960` variant gives `False`;
    - a `mode: "chained"` variant gives `False`;
    - a `seed_upload: UP` variant gives `True` and V1 contains `RULE_12F_NEW`.
  - `movie_ui_batch.py` source: `count("seed_conform") == 2` and `"image_critic" not in`.

**`tests/test_allow_contact.py`** (new; `character_lib`, `story_engine` and `bin/ltx-movie` via the
`story_engine_testutil` / `test_ltx_movie_shots_seed` loaders; `bin/iterate-story` via `SourceFileLoader`)
- **ACT1 `test_act1_violations_skip_s7_s8_only`.**
  - Setup: a 3-panel shots story with catalog members `ronin` and `kyra` (the `seu.ronin` / `seu.kyra` members)
    and one non-catalog roster character, "the masked bandit", listed in the Characters section.
    - Panel 1's Motion: is a cast-with-cast contact sentence (the ronin acts on the woman in grey), which gives S8.
    - Panel 2's Motion: is a catalog-vs-non-catalog contact sentence (the ronin acts on the masked bandit), which
      gives S7 and S8.
    - Panel 3's Motion: has a semicolon, which gives S5.
  - Assert:
    - the default call reports S5, S7 (panel 2) and S8 (panels 1 and 2);
    - `allow_contact=True` reports S5 and no line containing `: S7 ` or `: S8 `;
    - every non-S7/S8 line is equal and in the same order (S10, if the fixture trips it, is reported identically
      both ways).
- **ACT1b `test_act1b_robust_engine_catalog_vs_roster_contact`.**
  - Setup: a robust-engine shots ctx (`seu.make_ctx(se, ws, mode="shots", members=[ronin], allow_contact=True)`).
    Its plan has beat 1's `cast` equal to the ronin's cast id and a non-catalog plan character
    ("the masked bandit", no `cast_name`). Panel 1's written Motion: is one "who" contact sentence naming both.
  - Assert:
    - `build_panel_prompt(ctx, plan, parts, 1)` contains the `shots_motion_contact` text;
    - `split_shots(lib.shots_violations(..., allow_contact=ctx.allow_contact), ctx)` returns no S7 or S8 in either
      list;
    - the same with `allow_contact=False` has S8 in the advisory list (not the hard list), which shows S8 is
      advisory in the robust engine.
- **ACT2 `test_act2_cast_block_and_rewrite_constants`.**
  - `character_lib.SHOTS_CAST_BLOCK_RULES.count(SHOTS_CAST_RULE_THREE) == 1`,
    `SHOTS_CAST_BLOCK_RULES.count(SHOTS_CAST_RULE_FOUR) == 1` and
    `SHOTS_REWRITE_TEMPLATE.count(SHOTS_REWRITE_SPLIT_SENTENCE) == 1`.
  - `SHOTS_CAST_BLOCK_RULES_CONTACT == SHOTS_CAST_BLOCK_RULES.replace(SHOTS_CAST_RULE_THREE,
    SHOTS_CAST_RULE_THREE_CONTACT).replace(SHOTS_CAST_RULE_FOUR, SHOTS_CAST_RULE_FOUR_CONTACT)`.
  - It contains both contact rules and neither default rule Three nor default rule Four.
  - `build_cast_block(members, shots=True, allow_contact=True).endswith(SHOTS_CAST_BLOCK_RULES_CONTACT)`.
  - `build_cast_block(members, shots=True)` is unchanged.
  - `build_cast_block(members, allow_contact=True) == build_cast_block(members)` (not shots).
  - `shots_rewrite_block(v, 3, allow_contact=True)` lacks "wind-up". The default still has it.
- **ACT3 `test_act3_story_context_field`.** `se.StoryContext._fields[-1] == "allow_contact"` and
  `seu.make_ctx(se, ws).allow_contact is False`.
- **ACT4 `test_act4_plan_prompt_rules`.**
  - Setup: `build_plan_prompt` for `make_ctx(se, ws, mode="shots", allow_contact=True)`.
  - Assert: it contains `SHOTS_CONTACT_MODE_RULES` and not `MODE_RULES["shots"]`. With `allow_contact=False`, the
    reverse. Chained with `allow_contact=True` still uses `MODE_RULES["chained"]`.
- **ACT5 `test_act5_panel_prompt_rules_and_key_line`.**
  - Setup: an **uncast** shots ctx (`members=[]`) with `allow_contact=True` and a `seu.plan_json("shots", 4)` plan.
    No plan character has a `cast_name`. Edit the beats so that:
    - beat 1 has 2 characters (non-speaking);
    - beat 2 has 1;
    - beat 3 has 2 and speaks;
    - beat 4 has 2 characters, one of them with a `cast_name` and one without.
  - Assert:
    - beats 1 and 4 contain `SHOTS_PANEL_RULES_CONTACT` and the `shots_motion_contact` text (after W1/W2
      substitution), which shows there is no `cast_name` condition;
    - beats 2 and 3 contain the `shots_motion` text;
    - with `allow_contact=False`, all four use `SHOTS_PANEL_RULES` and `shots_motion`.
- **ACT6 `test_act6_engine_call_sites`.**
  - `story_engine.py` contains `allow_contact=ctx.allow_contact` exactly 3 times.
  - The `plan_free_report` source (`inspect.getsource`) does not contain `allow_contact`.
- **ACT7 `test_act7_plan_records_only_when_on`.**
  - `normalize_plan(ctx_on, raw)[0]["allow_contact"] is True` and `"allow_contact" not in
    normalize_plan(ctx_off, raw)[0]`.
  - The key order with the flag off equals that of the same raw at the default ctx.
- **ACT7b `test_act7b_recheck_keeps_the_plan_contact`.**
  - Setup: a robust-engine shots story directory with a valid plan.json (`seu.plan_json("shots", 3)` normalized
    with `allow_contact=True`, so it has `"allow_contact": true`) and a story.md whose panel 1 has a contact
    Motion:. Call `se.recheck(ctx_off, legacy_validate)` with `ctx_off.allow_contact is False`, and monkeypatch
    `character_lib.shots_violations` with a wrapper that records its `allow_contact` kwarg and calls the real one.
  - Assert:
    - stdout contains `PLAN_ALLOW_CONTACT_NOTE` exactly once;
    - every recorded call has `allow_contact=True`;
    - no S8 appears in the advisories.
  - Then remove the key from plan.json and re-check: no note, recorded `allow_contact=False`, and S8 is advisory.
  - With `ctx_on.allow_contact is True` and the key present, no note is printed (the flag already says so).
- **ACT7c `test_act7c_replan_without_the_flag_drops_contact`.**
  - `se.normalize_plan(ctx_off, raw)` gives a plan without `"allow_contact"`, even when the story directory holds
    an old plan.json with `"allow_contact": true`. Generation never reads the old plan for this.
  - `bin/ltx-movie`'s `_story_context(args)` with `args.allow_contact = False` gives `.allow_contact is False`
    whatever plan.json says.
- **ACT8 `test_act8_resolve_and_help`.**
  - `main(["n", "--story-id", "s1", "--dry-run", "--allow-contact"])` returns 2 with the error line exactly.
  - `_resolve_allow_contact(_parse("--shots", "--allow-contact")) == 0`.
  - `_resolve_allow_contact(_parse("--shots", "--allow-contact"))` with no `--character` returns `0`. No members
    are required.
  - The help string (normalised) equals the 3.4 text.
  - The 3.4 docstring paragraph is in `movie.__doc__` before `"Seed outpaint (docs/"`.
- **ACT9 `test_act9_legacy_template`.**
  - Setup: `build_story_prompt("n", "s1", 4, shots=True, seconds="6", allow_contact=True)`.
  - Assert:
    - it contains each new passage once and no old passage;
    - with `allow_contact=False` it is equal to the call without the kwarg;
    - `shots=False, allow_contact=True` is equal to `shots=False`;
    - monkeypatching `STORY_PROMPT_TEMPLATE_SHOTS` to a text without the Fights paragraph raises `ValueError`
      whose message starts with `the shots story template no longer has exactly one`.
- **ACT10 `test_act10_ltx_movie_passes_the_flag`.**
  - `bin/ltx-movie` contains `allow_contact=getattr(args, "allow_contact", False)` exactly 7 times. That is 3
    `build_story_prompt` calls, 1 `build_cast_block`, 2 `_shots_check` calls and 1 `shots_rewrite_block`.
  - `_story_context(args)` (with `args.allow_contact = True`, the `_phase_args` pattern) gives
    `.allow_contact is True`.
- **ACT10b `test_act10b_legacy_rerun_hint`.**
  - Setup: write a legacy shots story.md (no plan.json) whose panel 1 has an S8 contact Motion:. Call
    `movie._phase1_shots_finish(args, story_md, None)` with `args` from `_parse("--shots", "--story-legacy", "--no-review")`
    (`panels` matching the story, `cast_members=[]`).
  - Assert: it returns `2`, and the captured stderr's last line is `ALLOW_CONTACT_RERUN_HINT`. Its value is
    `"Hint: if this story was written with --allow-contact, pass --allow-contact again."`, asserted as a literal.
  - The same story with `args.allow_contact = True` passes the check. `--no-review` skips the review gate, and
    the return is not 2. Its stderr does not contain `Hint: if this story`.
  - A story whose only violation is S5 (a semicolon) returns 2 without the hint.
  - `bin/ltx-movie` contains `ALLOW_CONTACT_RERUN_HINT` exactly 2 times (the constant and the print).
- **ACT11 `test_act11_iterate_story`.** `build_engine_cmd("s", plan)` for a shots plan with `"allow_contact": True`
  has `cmd[cmd.index("--shots") + 1] == "--allow-contact"`. Without the key, or with `False`, it is absent. A
  chained plan with the key has no `--allow-contact`.
- **ACT20 `test_act20_fields_flags_argv_v1`.**
  - `lib.DEFAULT_FIELDS["allow_contact"] is False`, and `keys[keys.index("judge") + 1] == "allow_contact"`.
  - `flags[flags.index("shots") + 1] == "allow_contact"` and `dict(FIELD_FLAGS)["allow_contact"] ==
    ("--allow-contact",)`.
  - For shots with `allow_contact=True`, argv ends `[..., "--allow-contact", ..., "--no-review"]`, with
    `--allow-contact` after `--shots` and after any `--critic`.
  - V1 gives `["allow contact must be true or false"]` for `"yes"` and `["allow contact needs shots mode"]` for
    chained.
  - `supported_map(old_fixture_flags)["allow_contact"] is False`.
- **ACT21 `test_act21_page`.** The ids `c-allow-contact-box` and `c-allow-contact` appear once each, and the box
  is `hidden` with no `data-field`. The box sits between `id="c-mode"` and `id="c-engine"`. The four app.js
  additions of 3.7 each appear once.
- **ACT22 `test_act22_compose_and_fill_in_node`.**
  - `composeFields` with shots and the box ticked gives `true`. Chained and ticked gives `false`.
    `supported.allow_contact === false` gives `false`.
  - `fillCompose({allow_contact: true})` ticks the box. `fillCompose({})` unticks it.
- **ACT23 `test_act23_batch_level_and_merge`.**
  - `batch.FIELD_LEVELS["allow_contact"] == "replan"`.
  - A contact shots original forked with `mode: "chained"` gives `fork["allow_contact"] is False`. Forked with
    `narrative`, it gives `True`.
  - `batch.classify` of an `allow_contact` variant gives level `replan`.
  - `movie_ui_batch.py` source: `count("seed_conform") == 2` and `"image_critic" not in`.

### 5.3 Existing tests edited (only these)

**Part A (commits A1-A4)**
- `tests/test_ltx_movie_shots_seed.py`:
  - `CRITIC_NEEDS` (:746-747) becomes `"Error: --critic needs --shots: the image critic judges the shots
    stills\n"`.
  - In `test_ict17_resolve_critic`, delete the two cases `(args_of("--critic", seed_image=False), CRITIC_NEEDS)`
    and `(args_of("--critic", seed_edit=None), CRITIC_NEEDS)`. Then, right before `assert capsys.readouterr().err ==
    ""`, add `assert movie._resolve_critic(args_of("--critic", seed_image=False)) == 0` and `assert
    movie._resolve_critic(args_of("--critic", seed_edit=None)) == 0`.
  - `test_ic_final_main_calls_resolve_critic` is unchanged in text and uses the new constant.
- `tests/test_ltx_movie_qwen_stills.py`:
  - `CRITIC_NEEDS` (:45-46) gets the same new text.
  - `HELP["--critic"]` (:61-64) becomes the 2.8 help text.
  - In `test_qst9` (:402-408), replace
    `args.qwen_stills = None` / `assert movie._resolve_critic(args) == 2 and capsys.readouterr().err ==
    CRITIC_NEEDS` with `args.qwen_stills = None` / `assert movie._resolve_critic(args) == 0` / `args.shots = False`
    / `assert movie._resolve_critic(args) == 2 and capsys.readouterr().err == CRITIC_NEEDS` /
    `args.shots = True`.
- `tests/test_movie_ui_critic.py`:
  - `RULE_12F` (:31-32) becomes `"the image critic needs shots mode with a seed image and a Qwen seed edit model,
    or shots mode without a seed image"`.
  - In `test_ict21` (:122), `assert errors(critic=True, mode="shots") == [RULE_12F]` becomes `== []`. Lines :121
    and :123 keep `[RULE_12F]`.
- `tests/test_movie_ui_qwen_stills.py`:
  - `RULE_12F` (:36-37) gets the same new text.
  - In `test_qst16` (:106), `uss._errors(v1_env, mode="shots", critic=True) == [RULE_12F]` becomes `== []`. Lines
    :101 and :108 keep `[RULE_12F]`.

**Part B (commits B1-B4)**
- `tests/test_location_story.py::test_ls13` (:135-137):

  ```python
  assert se.StoryContext._fields[-2:] == ("locations", "allow_contact")
  assert se.StoryContext._field_defaults == {"clip_seconds": None, "panels_target": None, "length": None,
                                             "locations": (), "narration": True, "allow_contact": False}
  ```

- `tests/test_soft_panel_count.py` (:179-182):

  ```python
  assert se.StoryContext._fields[-4:] == ("panels_target", "length", "locations", "allow_contact")
  ```

  The defaults dict gains `"allow_contact": False`.
- `tests/test_movie_ui_builder.py::test_mut3`: the `current - old` set (:128-132) gains `"--allow-contact"`, and
  `len(supported) == 35` (:139) becomes `36`.
- `tests/test_movie_ui_http.py::test_mu14` (:225): `35` becomes `36`.
- `tests/test_location_ui.py::test_lu10` (:267), `tests/test_movie_ui_shots_seed.py::test_set21` (:158) and
  `tests/test_movie_ui_qwen_edit.py::test_qet33` (:118): `35` becomes `36`.
- `tests/test_movie_ui_shots_seed.py`: the `FLAGS` set (:38-43) gains `"--allow-contact"`.
- `tests/test_movie_ui_extra_refs.py::test_xrt19`: :60 `37` becomes `38`, and :63 `35` becomes `36`.
- `tests/test_movie_ui_batch.py`: `EXPECTED_LEVELS` gains `"allow_contact": "replan"` after `"judge": "replan",`,
  and :80 becomes `(33, 5, 38)`.
- `tests/test_movie_ui_qwen_edit.py::test_qet37` (:356): this becomes `(33, 5, 38)`.
- `tests/test_movie_ui_seed_loras.py::test_cl_t34`: the `FIELD_LEVELS` literal gains `"allow_contact": "replan"`
  after `"judge": "replan",` (in B4). The sha changes in P2.
- `tests/fixtures/movie_ui/ltx-movie-help-current.txt`: the 3.9 lines (in B4).

**Re-pins:** `tests/test_movie_ui_builder.py::test_mut26` in P1, and `tests/test_movie_ui_seed_loras.py::test_cl_t34`
in P2 (4.1).

Unchanged and verified still valid:
- `test_shots_mode.py` `test_s31` / `test_s97` (template constant, `len(split) == 922`);
- the `SHOTS_CAST_BLOCK_RULES` and `SHOTS_REWRITE_TEMPLATE` pins (:191, :196, :983, :459-464, :2414-2422);
- `test_chained_end_frames.py::test_ct4`;
- `test_story_engine.py` `test_pacing_panel1_prompt_and_no_slowly`;
- `test_dialogue.py:732`;
- `test_movie_ui_critic.py` ICT23 (`[[True, False, False, False, False, False], True, False]`);
- `test_movie_ui_qwen_stills.py` QST19, QST21 and Review Focus 2.

---

## 6. Live checks (the user runs these on macstudio; the assistant never accesses it)

- **ZCL1. Calibration on Z-Image** (this mirrors image critic spec ICL1 and its KPI K6).
  - Gather at least 10 Z-Image shots stills with visible body defects (fused or extra limbs, merged people) and at
    least 10 clean ones. Use the user's catalog characters with their stills LoRAs.
  - With `bin/story-server mlx-vision` serving, run `bin/image-critic score --json <bad...> > zi-bad.jsonl`, and
    the same for the good ones.
  - For each `t` in 1..10, compute the bad caught (`score < t`) and the good failed.
  - **K6 rule:** a threshold `t` must catch at least 80% of the bad ones, and at the same `t` fail at most 20% of
    the good ones. If no `t` does both, report "the critic is not reliable on Z-Image stills on this VLM".
    `PASS_SCORE` stays 7 and the feature stays opt-in.
  - Do not trust `--critic` on Z-Image stills before this check.
- **ZCL2. A shots movie with Z-Image stills and `--critic`** (uncast, then with ronin and edobandit, 8 panels).
  - The log shows `critic i/8` lines, any `critic: Z-Image redo of panels ...` lines, and `critic: done:`.
  - `zimage_stills.json` has a block per rendered panel, and every `still_sha256` matches `images/panel_NN.png`.
  - Each redone still is its best attempt (compare it with `zimage_stills/critic/*.png`). Phase 3 renders.
- **ZCL3. Never together.**
  - During a judge phase, `ps` shows no `ltx-story-images` child.
  - During a redo child, `ps` shows no `mlx_vlm.server`.
  - Note the minimum available GiB in each phase.
- **ZCL4. Cost.** Record the Phase 2 wall time with and without `--critic` on ZCL2's cast run: zero failures, then
  at least one redo.
- **ZCL5. Cast refs.** On a `--cast-refs-model` run with `--critic`, the two-character panels have no
  `critic i/N` line and no `zimage_stills.json` entry, and the Qwen batch starts only after `critic: done:`.
- **ZCL6. Compose.** On an unseeded shots movie with Z-Image stills, the Critic box shows, is sent as `--critic`
  (see the job's argv), and is restored when the job is reopened.
- **ACL1. A fight with and without the flag.** Use a 10-clip fight between ronin and edobandit (swordfight, then
  kicks and punches), shots mode, the robust engine, the same narrative and seeds.
  - Without `--allow-contact`, `plan.json` beat casts alternate between one person and the other on the contact
    beats.
  - With it:
    - `plan.json` has `"allow_contact": true`;
    - **pass:** at least 3 of the contact beats have `cast` equal to both characters;
    - those panels' `Image:` contains both identity sentences, and their `Motion:` names both in one "who"
      sentence;
    - `story_checks.json` has no S7 or S8 advisories.
- **ACL2. Legacy engine.** The same fight with `--story-legacy --allow-contact`: `story_prompt.txt` contains the
  three new passages, and no S8 rewrite happens.
- **ACL3. Render quality.** Render ACL1's contact panels with the pair video LoRA. Judge identity blending and
  anatomy against the split version (see 7.2). **Pass:** the user prefers the contact version on at least half of
  the contact panels. Otherwise keep the flag off by default (it already is).
- **ACL4. With `--critic`.** Run ACL1 with `--critic` too, and record how many contact stills are redone or
  flagged compared with single-person stills. On a `--cast-refs-model` run, the contact panels are Qwen cast-ref
  edits and are **not** judged (see 7.2).
- **ACL5. Replay.** `bin/iterate-story` on the ACL1 contact story re-runs with `--allow-contact` (see its printed
  command).

---

## 7. Risks and review focus

### 7.1 Part A risks
- **Cost.** Each redo round adds one Z-Image model load (plus that group's LoRAs) per group with a failing panel,
  plus one VLM stop and start. With a 2-round cap, the worst case is 2 x groups child loads.
- **Shared seed.** In shots mode every panel uses `--image-seed` (grounded). A redone panel uses
  `critic_seed(image_seed, round, n)`, so its noise differs from its siblings, and its composition and palette can
  drift from the shared look. Accepted.
- **No calibration.** `PASS_SCORE = 7` was set for Qwen edits. `JUDGE_PROMPT` says "made by an AI image editor",
  but Z-Image is text to image. Whether scores separate on Z-Image stills is unknown until ZCL1.
- **Cosmetic.** The text `critic: stopping the VLM for the Qwen redo` also prints before Z-Image redos (pinned
  string, left as is).
- **Not covered.** The `--cast-refs-model` two-character panels are not judged. These are exactly the user's
  two-character panels.
- **Batch forks.** A width/height fork of a Z-Image critic run drops the critic, while a Qwen-stills fork keeps it
  (2.10).

### 7.2 Part B risks
- **Contact renders worse.** The repo's own shots-rules-v2 spec records split beats scoring "far higher" than
  contact beats (`2026-10-09-shots-rules-v2-design.md:61`, :79). The shots-mode design records identity blending
  with both characters at 0.8 in close contact (`2026-10-06-shots-mode-design.md:44`).
- **The pair video LoRA fuses alongside both member character LoRAs.** Three identity LoRAs on one contact clip may
  blend faces further.
- **The robust engine already treats S7, S8 and S10 as advisory** (`split_shots`, `SHOTS_HARD_RULES = ("S1",
  "S3")`). So in the default engine, the real effect of the flag is the prompt swap. Whether the planner model
  follows `SHOTS_CONTACT_MODE_RULES` (two-character contact beats) is unverified (ACL1).
- **Contact is open to any two characters [spec choice, Decision 1].** That includes a catalog character and a
  non-catalog roster character (an extra, a bandit). Such a shot carries one character LoRA and an undescribed
  stranger, so identity drift onto the stranger is possible. It is not limited to catalog pairs.
- **`--allow-contact` with `--critic`.** The anatomy critic may fail contact stills more often (merged people is a
  listed defect). With `--cast-refs-model`, the contact panels are Qwen edits that the Z-Image critic does not
  judge, so the two features do not cover each other on the user's exact setup.
- **Legacy known limit: S10 [spec choice, Decision 1].**
  - With `--story-legacy`, S10 (a non-cast person in a cast shot must be "far in the background") stays hard.
  - A legacy contact shot between a catalog character and a non-catalog character can therefore still be rejected
    and rewritten, even though the contact rule Three and the Fights replacement allow it.
  - The robust engine is not affected, because S10 is advisory there.
  - Lifting S10 for contact shots would need a contact-aware S10, which is out of scope.
- **A rerun cannot turn contact off by omitting the flag [spec choice, Decision 2].**
  - A robust-engine re-check keeps plan.json's `"allow_contact": true` and prints `PLAN_ALLOW_CONTACT_NOTE`. A user
    who expects the default rules back must replan with `--force-story`.
  - The legacy engine has no plan.json. Its re-check uses the flag alone and prints `ALLOW_CONTACT_RERUN_HINT`
    when S7 or S8 fail.

### 7.3 Review focus (the edge cases most likely to bite)
1. **Byte identity off.**
   - Part A: confirm that `_phase2_shots`' only output change without `--critic` is none. `missing` is computed
     once, before the child, exactly as `_shots_missing_stills` was.
   - Part B: confirm each default constant's source is untouched, and that `plan["allow_contact"]` is added only
     when on.
2. **`results0` and `on_result`.** No `on_result` is passed by `_zimage_critic`. `results0` is copied, so the
   critic never mutates the caller's list.
3. **Runner directory hygiene.** Stale `images.json` and `panel_NN.png` are removed before each child, so a
   crashed child can never be read as `ok`. `os.replace` stays within the story directory.
4. **Model order on the cast-refs path.** The critic runs inside `_phase2_shots`, before
   `_phase2_cast_refs_batch`, and its `finally` restores the VLM state before Qwen loads.
5. **The three `FIELD_FLAGS` tail pins.** `allow_contact` goes after `shots`, not at the end.
6. **`test_cl_t34`.** Its literal goes in B4 and its sha in P2. It fails in between by design.

---

## 8. Commit order (binding; merge commits only; never amend, rebase or squash)

| # | Commit | Files | Tests in the commit |
|---|---|---|---|
| A1 | feat: image critic accepts a caller-made round 0 (results0) | `image_critic.py` | ZCT1-ZCT4 in `tests/test_image_critic.py` |
| A2 | feat: ltx-story-images --panel-seed N=SEED | `bin/ltx-story-images` | `tests/test_ltx_story_images_panel_seed.py` (ZCT5-ZCT9) |
| A3 | feat: the image critic on Z-Image shots stills | `bin/ltx-movie` | `tests/test_ltx_movie_zimage_critic.py` (ZCT10-ZCT21); the 5.3 Part A edits to `test_ltx_movie_shots_seed.py` and `test_ltx_movie_qwen_stills.py` |
| A4 | feat: Compose offers the critic for Z-Image shots stills | `movie_ui_lib.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js` | `tests/test_movie_ui_zimage_critic.py` (ZCT30-ZCT34); the 5.3 Part A edits to `test_movie_ui_critic.py` and `test_movie_ui_qwen_stills.py` |
| B1 | feat: contact variants of the shots rules and checks | `character_lib.py`, `story_engine.py` | `tests/test_allow_contact.py` ACT1, ACT1b, ACT2-ACT7, ACT7b; the `test_ls13` and `test_soft_panel_count` edits |
| B2 | feat: ltx-movie --allow-contact | `bin/ltx-movie` | ACT7c, ACT8-ACT10, ACT10b (appended to `tests/test_allow_contact.py`) |
| B3 | feat: iterate-story replays --allow-contact | `bin/iterate-story` | ACT11 |
| B4 | feat: Compose and batches carry allow_contact | `movie_ui_lib.py`, `movie_ui_batch.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, `tests/fixtures/movie_ui/ltx-movie-help-current.txt` | ACT20-ACT23; every 5.3 Part B count edit; the `test_cl_t34` literal |
| P1 | test: re-pin test_mut26 to the allow-contact pipeline | `tests/test_movie_ui_builder.py` | BASELINE equals `git log -1 --format=%H -- <PIPELINE_FILES>`; this is B3's sha unless a fix followed |
| P2 | test: re-pin test_cl_t34 to the allow-contact batch | `tests/test_movie_ui_seed_loras.py` | sha equals `git log -1 --format=%H -- movie_ui_batch.py` (B4's sha) |

- Every commit message ends with the attribution lines the session requires.
- After P2, run the full suite (AC6). Only the 4.3 failures may remain.
- A review fix that touches a pipeline file, or `movie_ui_batch.py`, is followed by another re-pin commit.

---

## 9. What is left to the implementer (no design choices)
- Copying the strings and code shapes above verbatim. Placing each new helper where stated.
- Writing the test bodies for the stated assertions, using the named helpers. Fixture story texts for ACT1,
  ACT1b, ACT5, ACT7b and ACT10b are the implementer's to write, but each must trigger exactly the named rules. If a
  given contact sentence does not trip `find_contact`, use another contact verb from its verb set.
- Finding the two re-pin shas with the `git log -1 --format=%H -- ...` commands of 4.1.

**Open questions (each has a default this spec uses; ask the user only if the default is unwanted)**
1. **The S7 skip.** This is now resolved by Decision 1. Rule Three also has a contact variant in the legacy cast
   block, and the robust engine never sends the cast-block rules. So no prompt forbids contact between a catalog
   character and another person, and skipping S7 together with S8 matches the prompts. S10 is the one remaining
   legacy-only limit (7.2).
2. **Batch forks.** Should a width/height fork of a Z-Image critic run keep `critic: true`, as Qwen-stills forks
   do? Default: no, and `movie_ui_batch.py` stays unchanged in Part A. Keeping it would be a one-line change of the
   :256 `elif` and a `test_cl_t34` re-pin, which could fold into B4.
3. **Compose with seed as-is plus the critic.** It is CLI-only by default. Allowing it in Compose would relax rule
   12f for `seed_edit_model == "as-is"` and need a fourth checkbox placement.
4. **The `STOP_REDO` wording.** It keeps "Qwen" for Z-Image redos by default. Changing it needs an optional
   `VLMSession` label and an edit of the `tests/test_image_critic.py` pin.

---

## Review history
- **2026-12-06, builder check (fresh reviewer read against the code).** Seven items were applied in this
  revision:
  1. **Decision 1, who may touch.** Any two characters in a shot, catalog or not. This added the rule Three contact
     variant and the legacy wording, documented the S10 legacy limit, kept `_resolve_allow_contact` to `--shots`
     only, and rewrote ACT1 and ACT5 and added ACT1b (3.2, 3.3, 3.4, 3.6, 5.1, 5.2, 7.2, open question 1).
  2. **Decision 2, rerun without the flag.** plan.json wins on a robust re-check (`PLAN_ALLOW_CONTACT_NOTE`), and
     a legacy S7/S8 exit-2 hint was added (`ALLOW_CONTACT_RERUN_HINT`). New AC7 and AC8, and new tests ACT7b,
     ACT7c and ACT10b (3.3, 3.4, 5.1, 5.2, 7.2, 8).
  3. **Correction 1.** The 3.2 and 7.2 wording that said only cast-with-cast contact is opened (folded into
     Decision 1).
  4. **Correction 2.** `sse._phase_args` lacks `avail_timeout`, `critic`, `critic_rounds`, `cast_refs`,
     `qwen_stills` and `seed_edit_model`. Added the local `_zargs` helper and its use per test (5.2).
  5. **Correction 3.** ZCT19's stderr/stdout order assertion now uses one merged capture (5.2).
  6. **Correction 4.** `install` only copies the file; `judge_phase` calls `on_best` after it (1.1).
  7. **Correction 5.** `_zimage_critic` passes only `"ok"` or `"failed"` in `results0`, and a blocked still is
     `"failed"` (2.2).
