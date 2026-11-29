# Seed outpaint: any seed becomes a 1024x576 movie, the scene extended by a Qwen edit instead of cropped or barred

Date: 2026-11-27

Status: design spec with a task-level implementation plan outline (end of document).

**Where.** Worktree `$S/so-wt`, branch `seed-outpaint`, at `564fe10` (Merge PR #34).
`S` is `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
`WS` is `qwen-agent-workspace/`. Every path is relative to `WS` and every line number was checked at `564fe10`.
Nobody accesses macstudio. The live checks (Section 7) are the user's to run.

Choices this spec makes beyond the approved design are marked **[spec choice]**. The implementer makes no design
decisions: names, messages, constants and code shapes in Sections 2 and 3 are exact.

---

## 0. Purpose and scope

### 0.1 Purpose
A seed image decides the movie's shape today. `derive_video_dims` picks the 64 px grid size closest to the seed's
aspect within a 77-cell area, so a portrait seed makes a portrait movie, and even a 1920x1080 seed renders at
576x320 unless host autotune is on. This feature adds an opt-in flag, `--seed-outpaint`, that fixes the movie at
**1024x576** for a seed of any shape. A seed close to 16:9 is scaled. Any other seed is placed in the middle of a
16:9 canvas and a Qwen image edit extends the scene into the empty bands, so nothing is cropped and there are no
bars. The original is then pasted back over the centre, so the subject is the user's own pixels.

### 0.2 The approved design (binding; user decisions)

| Decision | Ruling |
|---|---|
| Enablement | Opt-in `--seed-outpaint` on `bin/ltx-movie`; the Compose checkbox sends only that flag. Flag off is byte-identical to today. |
| Reach | Every path that reaches `ltx-movie --seed-image`: story mode, shots with a seed, seed folders and batch forks. |
| Relaxed rules | V1 rule 7 ("seed or resolution, not both") and the batch-fork width/height clearing are relaxed **only** when the flag is on. |
| Target | Fixed 1024x576 (16x9 cells of 64 px; passes `validate_geometry`; the two-stage half size is 512x288). `derive_video_dims` is bypassed for geometry (`(1024, 576, 0)`); its 1:3 to 3:1 aspect-range check is kept. |
| Aspect gap | A seed within 3% of 16:9 on either edge is scaled (a sliver cropped), with no Qwen edit. Any other seed is outpainted. |
| Outpaint | Scale the seed to fit inside 1024x576 and centre it; fill the bands with stretched and blurred edge pixels (never black); a wider seed gets top/bottom bands, a narrower one left/right. One Qwen edit job through `qwen_edit.run_jobs` (source the padded canvas, 1024x576, a fixed prompt and a `PROMPT_VERSION`). Paste the **original** back over the centre with a feathered edge, at the 2048x1152 still scale. Flag the run when the centre changed a lot (a named metric and threshold, calibrated live). |
| Failure | Qwen cannot run, or memory stays below the floor: **stop** with a clear message and a nonzero exit. Never fall back to bars. |
| Model | `--seed-edit-model` when it names a Qwen model (not as-is), else `qwen21-q4`. |
| Placement | Pure plan maths `ltx_image_fit.conform_plan(src_w, src_h, 1024, 576)`; new module `seed_conform.py` runs the Qwen job and caches in `seed_conform.json` keyed on the source sha256, the target size, the model and LoRAs, `PROMPT_VERSION` and the seed (the `phase_seed_edit` pattern). Phase 0 of `bin/ltx-movie` sets the geometry, writes `<story>/seed-conformed.png`, sets `args.seed_image_original`, points `args.seed_image` at the conformed file and writes `seed_downscaled.png` from it; the dry run mirrors it. |
| Image critic | With `--seed-outpaint` and `--critic`, the critic judges the outpaint with its existing redo rounds, using a seed-aware outpaint judge prompt and cheap pixel checks before the VLM. `image_critic.judge_image` and `edit_with_critic` gain a prompt / judge parameter whose default is byte-identical. |
| UI | A checkbox, the argv flag, a V1 rule (like 12f), and a batch merge that clears the flag when the seed is dropped. The server never imports or names `seed_conform` or `image_critic`. |
| `bin/seed-edit` | Unchanged; its outputs are conformed downstream like any seed. |
| Pins | A `bin/ltx-movie` commit is followed by a test-only `test_mut26` `BASELINE` re-pin; a `movie_ui_batch.py` commit by a `test_cl_t34` re-pin. Never amend, rebase or squash those. |

### 0.3 Grounding (shipped code, read this session)

**`ltx_image_fit.py`** (119 lines, stdlib-only at import; not sha-pinned)
- `GRID_PX = 64`, `MIN_CELLS = 5`, `MAX_CELLS = 15`, `MAX_AREA_CELLS = 77` (:34-37). 1024 px is 16 cells, above
  `MAX_CELLS`, so `derive_video_dims` can never return 1024x576 without the autotune budget.
- `fit_pad_px` (:63-70), `derive_video_dims` (:73-107, aspect check :86-90), `fit_letterbox` (:110-119, black
  canvas), `load_oriented_rgb` (:51-60).
- `tests/test_ltx_image_fit.py:249-266` (F8c) requires the module docstring to keep "No-crop policy",
  "snap_output_dimensions" and "704x448".

**`bin/ltx-movie`** (4610 lines; pinned by `test_mut26`)
- `WS` on `sys.path` (:158-159). `SEED_DOWNSCALE_MAX_EDGE = 1024`, `SEED_MIN_EDGE = 64` (:165-166).
- Flags: `--seed-image` (:431-440), `--critic`/`--critic-rounds` (:455-462), `--image-seed` default 0 (:476),
  `--video-width`/`--video-height` (:477-478).
- `_render_flags` passes `--width args.video_width --height args.video_height` (:744-771).
- `_story_paths` (:803-814, `seed_downscaled` :813). Loaders: `_image_fit` (:988), `_qwen_edit` (:1012-1015),
  `_image_critic` (:1018-1021), `_ltx2_skill` (:1024-1027).
- `_resolve_seed_edit` sets `args.seed_edit` to None (absent or as-is) or `{"qwen_model", "loras"}` (:1173-1212).
  `_resolve_critic` requires `--shots`, `--seed-image` and a Qwen `--seed-edit-model` (:1343-1366).
- `_seed_cell_budget` (:1837-1848), `_seed_geometry` (:1851-1874), `_prepare_seed_image` (:1877-1895),
  `_seed_geometry_line` (:1898-1904), `phase0_seed` (:1907-1925).
- `_story_context` passes `seed_image=os.path.abspath(args.seed_image)` (:2187-2218, :2210).
- `_still_size` is `(2 * video_width, 2 * video_height)` (:2599-2605). `phase2_stills` passes `args.seed_image`
  to `bin/ltx-story-images` (:2621-2622).
- `_seed_edit_size` floors the video size to the model's multiple (:2843-2845). `phase_seed_edit` (:2856-2928) is the
  cache pattern: the key (:2876-2881), the reuse check (:2885-2890), the atomic record (`_write_seed_edit_record`,
  :2848-2853).
- `_sha256_file` (:2938-2945). `_shots_seed_plan` keys every panel on `_sha256_file(args.seed_image)` (:3002).
- Dry run: `_print_shots_seed_plan` (:4126-4150, "Panels" branch :4142-4144), `_print_seed_context_plan`
  (:4153-4200, :4181-4183), `_print_dry_run_plan` (:4251-), its seed geometry block (:4253-4269), its Phase 0
  section (:4302-4313), the chained Phase 2 command (:4367-4370).
- `_phase_sequence` puts `phase0_seed` first whenever `--seed-image` is given, `--story-only` included
  (:4443-4467).
- `main`: autotune skips width/height when a seed is given (:4477-4485); the seed-vs-resolution refusal
  (:4496-4500); the resolver chain, `_resolve_critic` at :4552-4554, `_resolve_extra_refs` at :4555-4557; the dry
  run at :4559-4560.

**`qwen_edit.py`** (not pinned)
- `run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job")`
  (:527-649) returns `(results, failure)`; it raises `Unavailable` for an uninstalled selection (:542-544).
- `wait_for_memory(floor, label, tag)` (:300-319) waits `AVAIL_WAIT_S = 600` s, then raises `Unavailable`.
- `settings` (:426-427), `label` (:435-436), `memory_floor` (:443-444), `selection_problem` (:513-520),
  `generator_text` (:482-488), `total_gib` (:85-89).
- `movie_ui_seedgen.py:55-83`: `qwen21-q4` floors at 20 GiB with `multiple` 32 and no built-in LoRA; every model's
  multiple (16 or 32) divides 1024 and 576. `DEFAULT_QWEN_MODEL = "qwen21-q4"` (:97).

**`image_critic.py`** (not pinned)
- `judge_image(path, seed_path=None)` (:112-135) picks `JUDGE_SEED_PROMPT if seed_path else JUDGE_PROMPT` (:117).
- `edit_with_critic(...)` (:259-486); the judge call in `judge_phase` (:370); `VLMSession.restore` restarts a VLM it
  stopped for a redo **detached** (spec 2.3 of the image-critic design).
- `character_dataset.py`: `VLM_WAIT_S = 600` (:200), `vlm_ready` (:471), `story_server_state` (:500),
  `wait_for_vlm` (:518).

**`ltx2_mlx_video_skill.py`** (pinned): `AUTOTUNE_BIG_GIB = 96` (:88), the 1024x576 big tier and its measurement
note (128 GB host, peak 28-47 GB, ~6 min per panel) (:80-89), `detect_unified_memory_gib` honouring
`QWEN_LTX_MEM_GIB` (:92-106), `validate_geometry` (:172-195).

**`movie_ui_lib.py`**: `job_vlm` (:421-436), `DEFAULT_FIELDS` (:951-964, `critic` :957), `FIELD_FLAGS`
(:971-986, `critic` :984), `build_argv` (:1036-, the seed block :1047-1055), `_rule_critic` (:1167-1175),
`validate_fields` (:1581-), rule 7 (:1630-1636), rule 12f (:1668).

**`movie_ui_batch.py`** (pinned by `test_cl_t34` at `acf6be3`): `GROUPS` (:34-35), `FIELD_LEVELS` (:39-47),
`COPY_FILES` (:51-56), `original_fields` (:168-172, `compose_fields` fills every default), `merge` (:197-226).

**`movie_ui_server.py`**: `_fields_body` (:772-) takes every `DEFAULT_FIELDS` key, so a seed-folder row
(`seed_rows`, :920-951) carries the new field to its V1 check and argv with no server change.

**The page**: `static/movie-ui/index.html` Resolution fieldset (:66-89; `c-folder-list` :89, the seed-edit `div`
:90); `static/movie-ui/app.js` `composeSeedEditActive` (:415-420), `composeFields` (:537-579, critic :573),
`updateComposeButtons` (:657-, critic :683), `fillCompose` (:946-, critic :970). `[data-field]` nodes are shown by
`loadOptions` (:317-320), so a box that must stay hidden without a seed carries no `data-field`.

**Tests**: `test_mut26` (`tests/test_movie_ui_builder.py:223-229` `PIPELINE_FILES`, `BASELINE` `ef99fac...`);
`test_cl_t34` (`tests/test_movie_ui_seed_loras.py:403-425`); `NEW_PY` (`tests/test_movie_ui_builder.py:214-223`);
QET11's `NEW_PY` tail (`tests/test_qwen_edit.py:400-404`); the hygiene regexes
(`tests/test_movie_ui_seed_loras.py:342-344`); ICT21/ICT23 positions (`tests/test_movie_ui_critic.py:96-99`,
:172-187).

### 0.4 Deliverables
1. `ltx_image_fit.py`: `SCALE_TOLERANCE_PCT`, `conform_plan`, one docstring paragraph.
2. `seed_conform.py` (new): constants, the canvas, the paste-back, the metrics, the outpaint judge, `conform_seed`.
3. `image_critic.py`: `judge_image(..., prompt=None)` and `edit_with_critic(..., judge=None)`.
4. `bin/ltx-movie`: `--seed-outpaint`, constants, `_seed_conform`, `_seed_conform_paths`, `_resolve_seed_outpaint`,
   `_phase0_seed_outpaint` and its helpers, the `main` relaxation, the dry-run mirror, a docstring paragraph.
5. `movie_ui_lib.py`: the `seed_outpaint` field, flag and argv, `OUTPAINT_SIZE`, rule 7's relaxation, V1 rule 12g.
6. `movie_ui_batch.py`: the level, the group, the merge rules, the two copied files.
7. `static/movie-ui/index.html`, `static/movie-ui/app.js`: the checkbox.
8. Tests: Section 6.

### 0.5 Non-goals and future work
- Any target other than 1024x576, and any user choice of the outpaint size.
- Masked inpainting. mflux mask support is unverified (SOL4); this design sends a filled canvas, never a mask.
- The image critic outside its shipped scope. `--critic` still needs `--shots`, `--seed-image` and a Qwen
  `--seed-edit-model` (`_resolve_critic`, unchanged); with `--seed-outpaint` it then also judges the outpaint.
  Chained mode and `--seed-context` get no outpaint critic (Deferred D3).
- LoRAs on the outpaint edit (D9), extra references on it (`--extra-ref` applies to the panel edits only), and the
  outpaint in `bin/seed-edit` or the Seeds tab.
- A batch-editor control for the flag (forks inherit it from the original's fields).
- A server-side check that `qwen21-q4` is installed before an outpaint job is queued (D5).
- The deploy package (`scripts/deploy`): `seed_conform.py` is loaded by path only with the flag.
- Any change to `job_vlm`, `vlm_preflight`, `vlm_postflight`, `phase_release_story_server` or `bin/seed-edit`.

### 0.6 Success criteria (KPIs)
- **K1 Flag off is unchanged.**
  - Without `--seed-outpaint`, `bin/ltx-movie` prints the same lines, writes the same files and builds the same
    commands as at `564fe10`, and never loads `seed_conform.py`.
  - The movie-ui argv, V1 messages and batch merges are unchanged for fields whose `seed_outpaint` is not `True`.
  - The intended table changes are: one `DEFAULT_FIELDS` key (`seed_outpaint: False`), one `FIELD_FLAGS` entry, one
    `FIELD_LEVELS` entry and its group, two `COPY_FILES` names, and `bin/ltx-movie --help`.
  - `image_critic`'s defaults are byte-identical: `tests/test_image_critic.py` passes unedited.
- **K2 Every aspect renders at exactly 1024x576.** For seeds of 4:3, 1:1, 9:16, 1:3, 3:1, 21:9, exactly 16:9 and
  within 3% of 16:9, Phase 0 leaves `video_width, video_height == 1024, 576`, `seed-conformed.png` is 2048x1152,
  `seed_downscaled.png` is 1024x576, and the render flags carry `--width 1024 --height 576` (SOT16, SOT17).
- **K3 No bars.** The canvas sent to Qwen has no black pixel in any band, and the bands plus the placed seed tile the
  canvas exactly (SOT3, SOT4). The conformed still is never letterboxed.
- **K4 Failure stops.** An uninstalled model, a memory wait timeout, a failed or blocked edit, or a wrong output size
  ends Phase 0 with exit 1, one `Error:` line, no `seed-conformed.png`, and `args.seed_image` unchanged (SOT10,
  SOT18).
- **K5 The cache holds.** A rerun with the same inputs makes no Qwen call and leaves `seed-conformed.png` byte-equal;
  a change to any key item makes exactly one call (SOT9). So shots, Phase 1c and seed-context records keyed on the
  conformed file's sha256 reuse their stills on a rerun.
- **K6 The critic judges the outpaint.** With `--critic`, the pixel checks run before the VLM and a pixel failure
  makes no VLM call; a passing attempt is judged as the composite against the original with
  `OUTPAINT_JUDGE_PROMPT` (SOT12).
- **K7 The suite matches the baseline.** `python3 -m pytest -q -p no:cacheprovider tests/` gives exactly the sorted
  `FAILED` lines of `$S/so-baseline/full-base-failures.txt` (captured at `564fe10` before C1, expected to equal the
  28 lines of `$S/ic-baseline/full-base-failures.txt`). Every changed Python file compiles on `/usr/bin/python3`
  (3.9.6).
- **K8** The user reports SOL1-SOL8; the thresholds and the paste-back mode are decided from SOL1-SOL2.

### 0.7 Must-have vs nice-to-have
- **Must:** everything in 0.4 and the tests of Section 6.
- **Nice (not in this spec):** the D1 whole-frame mode, a batch-editor control, the outpaint critic in chained mode,
  a server-side model check, a calibrated threshold change.

---

## 1. Findings (verified this session)

- **F1. A 16:9 seed does not render at 1024x576 today.** `derive_video_dims(1920, 1080)` returns `(576, 320, 7)`
  (computed this session): the 77-cell cap admits only 9x5 cells at 16:9. Only `QWEN_LTX_AUTOTUNE` on a host with at
  least 96 GiB raises the budget (`_seed_cell_budget`, :1837-1848). The flag must therefore set the geometry itself.
- **F2. 1024x576 is valid everywhere downstream.** Both edges are multiples of 64 (`validate_geometry`), of every
  Qwen model's multiple (16, 32), and `_still_size` makes the stills 2048x1152. `MAX_CELLS = 15` is the only rule
  it breaks, and it applies only inside `derive_video_dims`, which the flag bypasses.
- **F3. Redirecting `args.seed_image` after Phase 0 is safe.**
  - The resolvers that read it run before Phase 0 and test only its presence (:1185, :1258, :1321, :1358, :1754).
  - Every reader after Phase 0 opens the file: Phase 1's context (:2210), Phase 1c (:2876, :2891), Phase 2
    (:2622), the shots edits (:3002, :3079), seed context (:3220, :3413, :3482-3486).
  - Those records store `os.path.abspath(args.seed_image)` and its sha256, so they key on the conformed file. A
    re-outpaint that changes its bytes re-edits every still; K5's cache is what keeps reruns cheap.
- **F4. The Qwen job runs in Phase 0, before the story server is released.** `job_vlm` (:421-436) makes a story job
  and a movie job without `story.md` `"required"`, so the 27B VLM (~27.5 GiB) is serving when Phase 0 runs; a movie
  with `story.md` and a redo are `"forbidden"`. Section 5 states the rule.
- **F5. Pins.**
  - `bin/ltx-movie` is in `PIPELINE_FILES`; `git diff --stat ef99fac 564fe10 --` the pipeline files is empty, so
    `test_mut26` is green at the base. Task 2 needs a re-baseline commit.
  - `movie_ui_batch.py` is pinned by `test_cl_t34`; `git diff --stat acf6be3 564fe10 -- movie_ui_batch.py` is empty.
    Task 3 needs a re-pin commit, which also updates its `FIELD_LEVELS` and `COPY_FILES` literals.
  - `ltx_image_fit.py`, `image_critic.py` and `qwen_edit.py` are not pinned. `qwen_edit.py` is not edited.
- **F6. Table-count pins** (all at `564fe10`):
  - `len(lib.FIELD_FLAGS) == 33`: `tests/test_location_ui.py:267`, `tests/test_movie_ui_extra_refs.py:63`,
    `tests/test_movie_ui_shots_seed.py:157`, `tests/test_movie_ui_qwen_edit.py:116`.
  - `len(lib.DEFAULT_FIELDS) == 34`: `tests/test_movie_ui_extra_refs.py:60`.
  - `(29, 5, 34)`: `tests/test_movie_ui_batch.py:79` and `tests/test_movie_ui_qwen_edit.py:352`.
  - `FLAGS`: `tests/test_movie_ui_shots_seed.py:38-43`. `EXPECTED_LEVELS`: `tests/test_movie_ui_batch.py:29-38`.
  - `COPY_FILES["render"]`: `tests/test_movie_ui_shots_seed.py:150`.
  - Positions that must survive: `critic` right after `extra_refs` in `DEFAULT_FIELDS`, `critic` right before
    `extra_refs` in `FIELD_FLAGS` (`tests/test_movie_ui_critic.py:96-99`), `FIELD_FLAGS[-2:]` and `[-1]`.
- **F7. A render-level batch fork would re-outpaint without the cache.** It copies the stills and `seed_edits.json`
  but not the outpaint, so Phase 0 would run Qwen again, and a byte-different result would re-edit every still the
  fork was meant to reuse. `COPY_FILES` gains the two outpaint files (2.8.3) **[spec choice]**.
- **F8. Source scans.** `test_mut25` forbids `urllib` and `load_module(` in every `NEW_PY` file
  (`tests/test_movie_ui_builder.py:243-`). `seed_conform.py` and the new test files contain neither.
- **F9. The critic's VLM restart is detached.** After a redo, `VLMSession.restore` restarts a VLM that was serving
  without waiting. Phase 1 runs right after Phase 0, so `conform_seed` waits for the VLM before it returns (2.3.8).

---

## 2. Design (normative)

### 2.1 `ltx_image_fit.py`
1. After `PAD_TOLERANCE_PX` (:39) add:
   `SCALE_TOLERANCE_PCT = 3       # seed outpaint: a fit gap of at most 3% of an edge is cropped, not outpainted`
2. Insert in the module docstring, right after the "No-crop policy" paragraph (after :8), one paragraph:
   "Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): bin/ltx-movie --seed-outpaint
   bypasses derive_video_dims and fixes the video at 1024x576. conform_plan places the seed on that canvas: a seed
   within SCALE_TOLERANCE_PCT of 16:9 is scaled to cover it, cropping at most that sliver (the one exception to the
   no-crop policy), and any other seed is fitted inside it with bands that a Qwen edit fills."
3. Add after `derive_video_dims`:

```python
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
```

- The aspect check and its message are copied verbatim from `derive_video_dims` (:86-90) **[spec choice]**; that
  function is not edited.
- "Within 3% on either edge" means: after a fit, each gap is at most 3% of its own edge (30 px of 1024, 17 px of
  576). An exactly 16:9 seed is `none` at any size.
- Values at 1024x576 (computed this session; SOT1 pins them):

| Seed | Action | scaled | offset / crop | bands | share |
|---|---|---|---|---|---|
| 1600x1200 (4:3) | outpaint | 768x576 | offset [128, 0] | left [0,0,128,576], right [896,0,1024,576] | 0.25 |
| 1000x1000 (1:1) | outpaint | 576x576 | offset [224, 0] | left [0,0,224,576], right [800,0,1024,576] | 0.4375 |
| 1080x1920 (9:16) | outpaint | 324x576 | offset [350, 0] | left [0,0,350,576], right [674,0,1024,576] | 0.6836 |
| 600x1800 (1:3) | outpaint | 192x576 | offset [416, 0] | left [0,0,416,576], right [608,0,1024,576] | 0.8125 |
| 1800x600 (3:1) | outpaint | 1024x341 | offset [0, 117] | top [0,0,1024,117], bottom [0,458,1024,576] | 0.408 |
| 2520x1080 (21:9) | outpaint | 1024x439 | offset [0, 68] | top [0,0,1024,68], bottom [0,507,1024,576] | 0.2378 |
| 1920x1080, 1024x576 (16:9) | none | 1024x576 | crop [0,0,1024,576] | - | 0.0 |
| 1600x920 (within 3%) | scale | 1024x589 | crop [0,6,1024,582] | - | 0.0 |
| 994x576 / 993x576 | scale / outpaint | 1024x593 / 993x576 | crop [0,8,1024,584] / offset [15, 0] | - / left 15, right 16 | 0.0 / 0.0303 |
| 1024x559 / 1024x558 | scale / outpaint | 1055x576 / 1024x558 | crop [15,0,1039,576] / offset [0, 9] | - / top 9, bottom 9 | 0.0 / 0.0312 |
| 599x1800, 1800x599 | ValueError (the derive_video_dims text) | | | | |

### 2.2 `seed_conform.py` (new): header and constants
Docstring: name the spec; say that it conforms a seed image to the fixed 1024x576 movie for `bin/ltx-movie
--seed-outpaint` (scale, or one Qwen outpaint edit with the original pasted back), records `seed_conform.json` and
reuses a recorded outpaint; end with:
"Python 3.9 and 3.13. The top level imports only the standard library and ltx_image_fit (itself stdlib-only at
import); PIL is imported inside the functions that draw. The caller passes its qwen_edit module and, with --critic,
its image_critic module; this module imports neither. movie_ui_server never imports this module."

The top-level imports are exactly, in this order: `hashlib`, `json`, `os`, `time`, then `import ltx_image_fit as fit`.

```python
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
```

`OUTPAINT_JUDGE_PROMPT` is one string, written as concatenated literals:

> You get two images. The first is the original photo; the second is a wider 16:9 picture made by an AI image editor,
> which placed the original photo in the middle and painted new scenery around it to fill the frame. Check how well
> the new scenery continues the original. Defects to look for: the people, animals or main subject differ from the
> first image (a changed face, body, clothing or pose); a visible seam, edge, frame line, colour step or brightness
> step around the original area; a horizon, floor line, wall or other straight edge that breaks or jumps where the
> original meets the new scenery; a blurred, smeared, flat or empty band along the top, bottom, left or right side;
> repeated or mirrored copies of the subject or of objects; new people or body parts with anatomy errors (extra,
> missing or fused limbs, warped faces or hands). Ignore the art style, and do not count new scenery as a defect for
> being different from what you expected, as long as it continues the original naturally. Reply with only a JSON
> object with three keys. "score": an integer from 1 to 10 for how seamlessly and correctly the picture extends the
> original, where 10 means a viewer could not tell the picture was extended, 7 means only small flaws a viewer would
> not notice at a glance, and 4 or less means an obvious seam, band, broken line, changed subject or body defect.
> "defects": a list of at most 8 short phrases, one per defect you see, such as "seam above the head" (an empty list
> when there is none). "reason": one sentence.

Helpers:
- `_say(text)`: `print(text, flush=True)`.
- `sha256_file(path)`: the hex digest of the file's bytes, read in 1 MiB blocks (the `_sha256_file` shape, :2938-2945).
- `_write_json_atomic(path, obj)`: `json.dump(obj, f, indent=2)` to `path + ".tmp"`, then `os.replace`.
- `_save_png_atomic(img, path)`: `img.save(path + ".tmp", format="PNG")`, then `os.replace(path + ".tmp", path)`.
- `_mad(a, b)`: `sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3.0` (PIL imported inside).

### 2.3 `seed_conform.py`: drawing, metrics, the judge and `conform_seed`

#### 2.3.1 `build_canvas(img, plan)` (the padded 1024x576 canvas; outpaint plans only)
1. `W, H = TARGET`; `fw, fh = plan["scaled"]`; `x, y = plan["offset"]`.
2. `scaled = img.resize((fw, fh), Image.Resampling.LANCZOS)`; `canvas = Image.new("RGB", (W, H))`;
   `canvas.paste(scaled, (x, y))`.
3. For each band, in plan order, with `k = EDGE_STRIP_PX` and `x0, y0, x1, y1 = band["box"]`:
   - the strip: top `scaled.crop((0, 0, fw, min(k, fh)))`; bottom `scaled.crop((0, max(0, fh - k), fw, fh))`;
     left `scaled.crop((0, 0, min(k, fw), fh))`; right `scaled.crop((max(0, fw - k), 0, fw, fh))`;
   - `fill = strip.resize((x1 - x0, y1 - y0), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(FILL_BLUR_RADIUS))`;
   - `canvas.paste(fill, (x0, y0))`.
4. Return `canvas`. Every pixel is covered, because the bands and the seed tile the canvas (2.1), so no band pixel
   is the black default.

#### 2.3.2 `render_plain(img, action)` (the 2048x1152 still for `none` and `scale`)
- `none`: `img.resize(STILL, Image.Resampling.LANCZOS)`.
- `scale`: `s = max(STILL[0] / img.width, STILL[1] / img.height)`; `sw, sh = max(STILL[0], round(img.width * s)),
  max(STILL[1], round(img.height * s))`; resize to `(sw, sh)` with LANCZOS; crop the centred box
  `((sw - STILL[0]) // 2, (sh - STILL[1]) // 2, ... + STILL[0], ... + STILL[1])`.
- The action comes from the 1024x576 plan; the 2048 geometry is recomputed here, so a ±1 px rounding difference
  from 2x is expected and harmless.

#### 2.3.3 `feather_mask(size, sides)` and `compose(qwen, img)` (the paste-back)
`feather_mask((w, h), sides)` returns an `L` image: 255 everywhere, and for each side in `sides`, the `FEATHER_PX`
rows or columns at that side ramp from the outside in, row `i` (0 = outermost) taking
`int(round(255.0 * (i + 1) / (FEATHER_PX + 1)))` (8 at the edge, 247 at the innermost ramp row). Build one gradient
image per side (drawn with `ImageDraw.line`) and combine them with `ImageChops.darker`, so a corner takes the
smaller value.

`compose(qwen, img)` returns the 2048x1152 conformed still:
1. `base = qwen.resize(STILL, Image.Resampling.LANCZOS)`.
2. `fw2, fh2, _ = fit.fit_pad_px(img.width, img.height, *STILL)`; `x2, y2 = (STILL[0] - fw2) // 2, (STILL[1] - fh2) // 2`.
3. `sides` lists, in this order, `"top"` when `y2 > 0`, `"bottom"` when `y2 + fh2 < STILL[1]`, `"left"` when
   `x2 > 0`, `"right"` when `x2 + fw2 < STILL[0]`. A side touching the canvas edge is not feathered.
4. `base.paste(img.resize((fw2, fh2), Image.Resampling.LANCZOS), (x2, y2), feather_mask((fw2, fh2), sides))`.
5. Return `base`. The original's pixels are kept exactly inside the feather; the paste is at the still scale, so the
   seed's own resolution (up to 2048x1152) reaches the stills.

#### 2.3.4 The metrics (1024x576 scale, outpaint plans only)
- `centre_diff(qwen, canvas, plan)`: with `x, y = plan["offset"]`, `fw, fh = plan["scaled"]`, `i = CENTRE_INSET_PX`,
  the box is `(x + i, y + i, x + fw - i, y + fh - i)` (non-empty: the 1:3 range keeps every fitted edge at least 192
  px); return `round(_mad(qwen.crop(box), canvas.crop(box)), 2)`.
- `band_change(qwen, canvas, plan)`: the area-weighted mean of `_mad` over the band boxes, rounded to 2 places.
- "The centre changed a lot" is `centre_diff > CENTRE_DIFF_MAX`; "the fill was left" is `band_change < BAND_CHANGE_MIN`.

#### 2.3.5 `make_judge(critic, img, plan, canvas, original_png, work_dir)`
Returns `judge(path, job)` for `critic.edit_with_critic(judge=...)`:
1. Open `path` and convert to RGB. When its size is not `TARGET`, raise
   `critic.JudgeError("the outpaint is %dx%d, not 1024x576" % size)`.
2. `c = centre_diff(...)`, `b = band_change(...)`. `defects` gains
   `"centre redrawn (difference %.1f > %.1f)" % (c, CENTRE_DIFF_MAX)` when `c > CENTRE_DIFF_MAX`, and
   `"blurred band left (change %.1f < %.1f)" % (b, BAND_CHANGE_MIN)` when `b < BAND_CHANGE_MIN`.
3. When `defects` is non-empty, return
   `{"score": PIXEL_FAIL_SCORE, "defects": defects, "reason": "a pixel check failed; the VLM was not asked"}`.
   No VLM call is made.
4. Otherwise save `compose(qwen, img)` to `<work_dir>/outpaint-judge.png` and return
   `critic.judge_image(<that path>, seed_path=original_png, prompt=OUTPAINT_JUDGE_PROMPT)`. Its `JudgeError` and
   `VLMUnavailable` propagate (edit_with_critic handles them).

#### 2.3.6 `conform_seed`

```python
def conform_seed(src_path, files, plan, seed, qe=None, model_id=None, loras=(), critic=None, rounds=None, say=None):
    """(error, record) of seed outpaint spec 2.3.6: error is None on success, else the text of the caller's Error:
    line; record is what seed_conform.json now holds. files is bin/ltx-movie's _seed_conform_paths dict. qe,
    model_id and loras are needed only for an outpaint plan; critic is the caller's image_critic module or None."""
```

1. `say = _say if say is None else say`; `loras = list(loras)`; `img = fit.load_oriented_rgb(src_path)`;
   `source_sha256 = sha256_file(src_path)`. `os.makedirs(os.path.dirname(files["conformed"]), exist_ok=True)`.
2. `base` is the record with keys in exactly this order:
   `schema` (SCHEMA), `created` (`time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())`), `status` (None), `action`
   (`plan["action"]`), `source` (`os.path.abspath(src_path)`), `source_sha256`, `source_width`, `source_height`
   (`img.size`), `target` (`list(TARGET)`), `still` (`list(STILL)`), `extension_share` (the plan's), `bands`
   (`[b["side"] for b in plan["bands"]]`), `prompt` (None), `prompt_version` (PROMPT_VERSION), `conform_version`
   (CONFORM_VERSION), `seed` (None), `label` (None), `qwen_model` (None), `loras` ([]), `steps` (None), `scheduler`
   (None), `critic` (None), `critic_verdict` (None), `centre_diff` (None), `centre_flag` (False), `band_change`
   (None), `band_flag` (False), `seconds` (None), `output` (None), `output_sha256` (None), `error` (None).
3. **`none` or `scale`:** `_save_png_atomic(render_plain(img, plan["action"]), files["conformed"])`; the record is
   `dict(base, status="ok", output=os.path.basename(files["conformed"]), output_sha256=sha256_file(files["conformed"]))`;
   write it with `_write_json_atomic(files["record"], record)`; return `(None, record)`. No cache read, no Qwen, no
   work directory: the step is deterministic and cheap **[spec choice]**.
4. **`outpaint`, the key:** `critic_key = None if critic is None else {"rounds": rounds, "pass_score": critic.PASS_SCORE}`;
   `key = dict(qe.settings(model_id, loras), source_sha256=source_sha256, target=list(TARGET), still=list(STILL),
   prompt_version=PROMPT_VERSION, conform_version=CONFORM_VERSION, seed=seed, critic=critic_key)`.
   `CONFORM_VERSION` and `critic` are key items beyond the approved list **[spec choice]**.
5. **Reuse:** read `files["record"]` (`(OSError, ValueError)` gives None). When it is a dict with `status == "ok"`,
   `action == "outpaint"`, `all(k in old and old[k] == v for k, v in key.items())`, `files["conformed"]` is a file
   and `old["output_sha256"] == sha256_file(files["conformed"])`: say
   `"seed outpaint: reusing %s (same seed image, model, seed and settings)" % files["conformed"]` and return
   `(None, old)`.
6. **Fresh run:** remove `files["record"]` and `files["conformed"]` when they exist; `os.makedirs(files["work"],
   exist_ok=True)`; remove `<work>/outpaint.pending.png` when it exists. `record = dict(base, prompt=OUTPAINT_PROMPT,
   seed=seed, label=qe.label(model_id), critic=critic_key, **qe.settings(model_id, loras))`.
7. `problem = qe.selection_problem(model_id, loras)`. When it is set: `record["status"], record["error"] = "failed",
   problem`; write the record; return `(SELECTION_ERROR % problem, record)`.
8. Save `img` to `<work>/outpaint-original.png`; `canvas = build_canvas(img, plan)`, saved to
   `<work>/outpaint-canvas.png`. The job is
   `{"n": 1, "seed": seed, "prompt": OUTPAINT_PROMPT, "source": <canvas path>, "stage_path": <work>/outpaint.pending.png, "output_path": <work>/outpaint-qwen.png}`.
9. Say `"seed outpaint: %s; 1024x576; seed %d; prompt: %s" % (qe.generator_text(model_id, loras), seed, OUTPAINT_PROMPT)`.
10. `qe.wait_for_memory(qe.memory_floor(model_id, 1), record["label"], tag="ltx-movie")`. On `qe.Unavailable as e`:
    status `failed`, error `str(e)`, write, return `(MEMORY_ERROR % e, record)`.
11. Run the edit inside `try/except qe.Unavailable as e: results, failure = None, str(e)`:
    - without `critic`: `results, failure = qe.run_jobs(model_id, loras, [job], TARGET[0], TARGET[1], SKILL, files["work"], noun="outpaint")`;
    - with `critic`:
      1. `cd = critic._cd()`; `before = cd.story_server_state()`;
      2. `verdict = {}`, and `on_verdict(n, block)` sets `verdict["block"] = block`;
      3. `results, failure = critic.edit_with_critic(qe, model_id, loras, [job], TARGET[0], TARGET[1], SKILL,
         files["work"], rounds=rounds, total=1, on_verdict=on_verdict, noun="outpaint", tag="ltx-movie",
         say=lambda text: say("seed outpaint: " + text), judge=make_judge(critic, img, plan, canvas, <original path>, files["work"]))`.
         The prefix keeps the critic's lines from matching `movie_ui_lib.CRITIC_RE` (anchored `^critic`), so the
         Jobs tab's per-panel critic summary is not polluted by the outpaint **[spec choice]**;
      4. when `before.startswith(("SERVING ", "LOADING "))` and `not cd.vlm_ready()`: say
         `"seed outpaint: waiting up to %d s for the story server to come back" % cd.VLM_WAIT_S`; when
         `not cd.wait_for_vlm(cd.VLM_WAIT_S)`, say
         `"seed outpaint: warning: the story server did not come back within %d s; Phase 1 may not reach it" % cd.VLM_WAIT_S`;
      5. `record["critic_verdict"] = verdict.get("block")`.
12. `result = results[0] if results else None`; `status = "failed" if failure is not None or result is None else
    result["status"]`; `record["seconds"] = result["seconds"] if result is not None else None`.
13. When `status == "ok"`: open `<work>/outpaint-qwen.png` as RGB. When its size is not `TARGET`: `status = "failed"`,
    `failure = "%s returned a %dx%d picture, not 1024x576" % (record["label"], w, h)`. Otherwise:
    `c, b = centre_diff(...), band_change(...)`; `_save_png_atomic(compose(qwen, img), files["conformed"])`; set
    `centre_diff = c`, `centre_flag = c > CENTRE_DIFF_MAX`, `band_change = b`, `band_flag = b < BAND_CHANGE_MIN`,
    `output`, `output_sha256`.
14. `record["status"] = status`; `record["error"] = failure` (None on ok); write the record.
15. Return, by status:
    - `blocked`: `(BLOCKED_ERROR % record["label"], record)`;
    - `failed`: `(FAILED_ERROR % failure, record)`;
    - `ok`: say `CENTRE_WARNING % (c, CENTRE_DIFF_MAX, files["conformed"])` when `centre_flag`, then
      `BAND_WARNING % (b, BAND_CHANGE_MIN, files["conformed"])` when `band_flag` (a warning beyond the approved
      centre flag **[spec choice]**); then say
      `"seed outpaint: %s (%.1f s; centre difference %.1f, band change %.1f)" % (files["conformed"], seconds, c, b)`
      (`seconds` printed as `0.0` when None); return `(None, record)`.
    - A critic `flagged` or `unjudged` verdict is recorded and the run continues (the critic's own rule).

The four error texts are module constants (Section 3). `KeyboardInterrupt` propagates unchanged; `run_jobs` removes
its stage file, and `edit_with_critic` cleans up and restores the VLM.

### 2.4 `image_critic.py`
1. `def judge_image(path, seed_path=None, prompt=None):`. Line :117 becomes
   `parts = [{"type": "text", "text": prompt if prompt is not None else (JUDGE_SEED_PROMPT if seed_path else JUDGE_PROMPT)}]`.
   The docstring gains: "prompt, when given, replaces the prompt text (seed outpaint spec 2.4)."
2. `edit_with_critic(..., tag="seed-edit", say=None, judge=None)`: `judge` is appended as the last keyword. Line
   :370 becomes
   `v = (judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None) if judge is None else judge(path, by_n[n]))`.
   The docstring gains: "judge(path, job), when given, replaces judge_image and returns the same verdict dict or
   raises the same errors (seed outpaint spec 2.4)."
3. Nothing else changes. With both parameters absent the behaviour, calls and output are byte-identical.

### 2.5 `bin/ltx-movie`
1. **Constants**, right after `SEED_MIN_EDGE` (:166):

   ```python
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
   ```
2. **The flag**, right after `--critic-rounds` (:461-462):

   ```python
       parser.add_argument("--seed-outpaint", dest="seed_outpaint", action="store_true",
                            help="with --seed-image: render every clip at a fixed 1024x576 (16:9) whatever the seed's "
                                 "shape. Phase 0 scales a seed within 3%% of 16:9 (cropping at most that sliver) and "
                                 "otherwise extends the scene around it with one Qwen edit (--seed-edit-model's model "
                                 "when it names one, else qwen21-q4), so nothing is cropped and there are no bars; "
                                 "the original is pasted back over the centre and seed-conformed.png replaces the "
                                 "seed for every later phase. A Qwen edit that cannot run stops the movie. Allows "
                                 "--video-width 1024 --video-height 576. See "
                                 "docs/superpowers/specs/2026-11-27-seed-outpaint-design.md.")
   ```
3. **Loaders and paths**, right after `_image_critic()` (:1018-1021):

   ```python
   def _seed_conform():
       """seed_conform.py (seed outpaint spec 2.5), loaded by path and only with --seed-outpaint, so a run without
       it and the deploy package never read it."""
       return importlib.machinery.SourceFileLoader("seed_conform", os.path.join(WS, "seed_conform.py")).load_module()


   def _seed_conform_paths(story_dir):
       """Phase 0's seed outpaint files in the story directory (seed outpaint spec 2.5)."""
       return {"conformed": os.path.join(story_dir, "seed-conformed.png"),
               "record": os.path.join(story_dir, "seed_conform.json"),
               "work": os.path.join(story_dir, "seed_conform_work")}
   ```
   A separate paths helper, not a new `_story_paths` key, keeps `_story_paths` byte-identical **[spec choice]**.
4. **`_resolve_seed_outpaint(args)`**, right after `_resolve_critic`. Returns 0, or 2 after one `Error:` line:
   1. `not getattr(args, "seed_outpaint", False)`: return 0.
   2. `not getattr(args, "seed_image", None)`: `Error: --seed-outpaint needs --seed-image`.
   3. `os.path.join(WS, "seed_conform.py")` missing: `Error: --seed-outpaint needs <path>, which this workspace does not have`.
   4. Return 0. It reads no weights: the model is checked in Phase 0, and only when the seed needs an outpaint.

   In `main`, right after the `_resolve_critic` block (:4552-4554), add `rc = _resolve_seed_outpaint(args)`, then
   `if rc: return rc`.
5. **`main`'s seed-vs-resolution check** (:4496-4500) becomes:

   ```python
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
   ```
   The `else:` branch (no seed) is unchanged.
6. **Helpers**, right before `phase0_seed`:
   - `_seed_outpaint_selection(args)` returns `(args.seed_edit["qwen_model"], [])` when `getattr(args, "seed_edit",
     None)` is set, else `(SEED_OUTPAINT_MODEL, [])`. The outpaint never uses `--seed-edit-lora` LoRAs **[spec
     choice]** (a character or action LoRA's trigger would steer the new scenery; Q2).
   - `_seed_outpaint_warnings()` returns the warning lines, in order:
     1. `mem = _ltx2_skill().detect_unified_memory_gib()`; when `mem is None or mem < _ltx2_skill().AUTOTUNE_BIG_GIB`:
        `SEED_OUTPAINT_MEMORY_WARNING % ("an unknown amount of" if mem is None else "%.0f GiB of" % mem)`;
     2. `cap = os.environ.get("LTX_MAX_AREA_CELLS")`; when `int(cap) < SEED_OUTPAINT_CELLS` (a `ValueError` from a
        malformed value is ignored): `SEED_OUTPAINT_CAP_WARNING % (cap, int(cap))`.
   - `_seed_outpaint_plan_line(seed_path, src_size, plan)` returns
     `"seed outpaint: %s (%dx%d after EXIF orientation): %s" % (seed_path, src_size[0], src_size[1], tail)` where
     `tail` is:
     - none: `"exactly 16:9; scaled to 1024x576, nothing added or cropped"`;
     - scale: `"within 3%% of 16:9; scaled to cover 1024x576, cropping %d px" % ((sw - 1024) + (sh - 576))` with
       `sw, sh = plan["scaled"]`;
     - outpaint: `"a Qwen edit extends the scene %s, %.0f%% of the 1024x576 frame" % (where, 100 * share)` with
       `where` `"above and below"` when the sides are top/bottom only, `"left and right"` when left/right only, else
       `"on every side"`.
   - `_seed_outpaint_line(original, src_size, conformed, llm_path)` returns
     `"seed image OK: %s (%dx%d after EXIF orientation) -> %s (2048x1152) -> video geometry 1024x576 (fixed by --seed-outpaint, residual pad 0 px, 1.87x of the measured 704x448 area); story-model copy %s"`.
7. **`phase0_seed`**: right after `print("=== Phase 0: seed image ===")` (:1915), insert
   `if getattr(args, "seed_outpaint", False):` then `return _phase0_seed_outpaint(args, paths)   # seed outpaint spec 2.5`.
   The rest of the function is unchanged. The approved "end of phase0_seed" insertion becomes a branch at its top,
   after the header, so the flag-off body stays byte-identical and the flag never prints a derived geometry it then
   discards **[spec choice]**; the order of the steps is the approved one.
8. **`_phase0_seed_outpaint(args, paths)`**, right after `phase0_seed`. Returns 0, 1 or 2:
   1. `violations, _geometry, img = _seed_geometry(args.seed_image)`. Each violation prints `Error: <v>` to stderr,
      then return 2. This keeps every existing seed check, the 1:3 to 3:1 range included.
   2. Print every `_seed_outpaint_warnings()` line to stderr.
   3. `fit = _image_fit()`; `plan = fit.conform_plan(img.width, img.height, *SEED_OUTPAINT_SIZE)`;
      `files = _seed_conform_paths(paths["story_dir"])`; print `_seed_outpaint_plan_line(args.seed_image, img.size, plan)`.
   4. `model_id, loras = _seed_outpaint_selection(args)`; `qe = critic = rounds = None`. When `plan["action"] ==
      "outpaint"`: `qe = _qwen_edit()`; and when `getattr(args, "critic", False)`: `critic = _image_critic()`,
      `rounds = critic.DEFAULT_ROUNDS if args.critic_rounds is None else args.critic_rounds`.
   5. `error, _record = _seed_conform().conform_seed(args.seed_image, files, plan, args.image_seed, qe=qe,
      model_id=model_id, loras=loras, critic=critic, rounds=rounds)`. When `error` is set: print `Error: <error>` to
      stderr and return 1. Nothing in `args` has changed.
   6. `args.video_width, args.video_height = SEED_OUTPAINT_SIZE`; `args.seed_pad_px = 0`;
      `args.seed_image_original = args.seed_image`; `args.seed_image = files["conformed"]`.
   7. The story-model copy: `k = SEED_DOWNSCALE_MAX_EDGE / float(max(SEED_OUTPAINT_SIZE))`;
      `llm = fit.fit_letterbox(fit.load_oriented_rgb(files["conformed"]), round(1024 * k), round(576 * k))` (exactly
      1024x576, no pad); save it to `paths["seed_downscaled"]` as PNG. On `OSError as e`: print
      `Error: cannot write the downscaled seed copy to <path>: <e>` and return 2.
   8. `args.seed_downscaled_path = paths["seed_downscaled"]`; print
      `_seed_outpaint_line(args.seed_image_original, img.size, files["conformed"], paths["seed_downscaled"])`; return 0.
   - `args.seed_image_original` is read by nothing else in v1 **[spec choice]**; it keeps the user's path on the
     namespace for later work and for tests.
9. **The dry run** (`_print_dry_run_plan`):
   - Before the seed block (:4253), add `outpaint_plan = None`. At the end of the seed block (after :4269), add:

     ```python
         if getattr(args, "seed_image", None) and getattr(args, "seed_outpaint", False):   # seed outpaint spec 2.5
             args.video_width, args.video_height = SEED_OUTPAINT_SIZE
             if img is not None:
                 outpaint_plan = _image_fit().conform_plan(img.width, img.height, *SEED_OUTPAINT_SIZE)
                 geometry_line = _seed_outpaint_plan_line(args.seed_image, img.size, outpaint_plan)
             else:
                 geometry_line = "seed outpaint: decided at Phase 0 (Pillow not importable in this interpreter)"
     ```
     (`img` is the `_seed_geometry` result; it is None only on the Pillow path, since any other violation returned 2.)
   - The Phase 0 section (:4302-4313): when `seed_outpaint` is on, call `_print_seed_outpaint_plan(args, paths,
     outpaint_plan)` **instead of** the existing `print("Would validate ...")`; `print(geometry_line)` stays.
   - `_print_seed_outpaint_plan(args, paths, plan)` prints, in order: every `_seed_outpaint_warnings()` line (to
     stdout); then one paragraph:
     `"Would validate %s (readable image, every edge >= %dpx, aspect 1:3 to 3:1), conform it to 16:9 for a fixed 1024x576 movie (%s), write %s (2048x1152) and %s, and write a story-model copy of the conformed seed (1024x576) to %s. Every later phase uses %s as the seed. Nothing is cropped beyond a sliver of at most 3%% and there are no bars."`
     with the arguments: the seed path, `SEED_MIN_EDGE`, `action_text`, the conformed path, the record path, the
     downscaled path, the conformed path. `action_text` is:
     - outpaint: `"one Qwen edit with %s at 1024x576, seed %d, screened with content safety (skill %s), then the original pasted back over the centre; a blocked or failed outpaint stops the run and a rerun reuses the recorded one" % (model_id, args.image_seed, "ltx_movie_seed_outpaint")`,
       plus `"; the image critic judges it (at most %d redo rounds)" % rounds` when `--critic` is on (rounds: 2 when
       `critic_rounds` is None);
     - none or scale: `"no Qwen edit: the seed only needs scaling"`;
     - plan None: `"decided at Phase 0"`.
     The dry run never loads `seed_conform.py` or `qwen_edit.py` for this section.
   - `_print_shots_seed_plan` and `_print_seed_context_plan`: right before their "Panels" condition (:4142, :4181),
     add `if getattr(args, "seed_outpaint", False):`, then
     `print("Panels: decided at Phase 2, after the Phase 0 seed outpaint")` and `return`.
   - The chained Phase 2 command (:4367-4368): `phase2_cmd += ["--seed-image", args.seed_image]` becomes
     `phase2_cmd += ["--seed-image", _seed_conform_paths(paths["story_dir"])["conformed"] if getattr(args, "seed_outpaint", False) else args.seed_image]`.
     The Phase 1c override that follows is unchanged.
   - The dry run writes nothing and never redirects `args.seed_image`.
10. **Module docstring**: append after the Image critic paragraph (:121-124):
    "Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): --seed-outpaint with --seed-image
    fixes the video at 1024x576. Phase 0 conforms the seed to 16:9: it scales a seed within 3% of 16:9 and otherwise
    extends the scene around it with one Qwen edit, pastes the original back over the centre at the 2048x1152 still
    size, records seed_conform.json and writes seed-conformed.png, which replaces the seed for every later phase. It
    loads seed_conform.py by path, only with --seed-outpaint."

### 2.6 The movie-ui: `movie_ui_lib.py`
1. `DEFAULT_FIELDS`: insert `"seed_outpaint": False,` right after `"critic": False,` (:957).
2. `FIELD_FLAGS` (:984) becomes
   `("no_review", ("--no-review",)), ("seed_outpaint", ("--seed-outpaint",)), ("critic", ("--critic",)), ("extra_refs", ("--extra-ref",)),`.
3. After `FIELD_FLAGS`, add `OUTPAINT_SIZE = (1024, 576)   # bin/ltx-movie SEED_OUTPAINT_SIZE (seed outpaint spec 2.6)`.
4. `build_argv`: inside `if fields["seed_upload"]:`, right after the `--critic` lines (:1054-1055), add
   `if fields.get("seed_outpaint") is True:` then `argv.append("--seed-outpaint")   # seed outpaint spec 2.6`.
   Width and height are never sent with a seed (the existing `elif`), so `--seed-outpaint` alone sets 1024x576.
5. Rule 7 (:1631-1632) becomes:

   ```python
       if seed is not None and (width is not None or height is not None):
           if fields.get("seed_outpaint") is not True:
               errors.append("give a seed image or a resolution, not both")
           elif (width, height) != OUTPAINT_SIZE:
               errors.append("the seed outpaint renders at 1024x576: leave the resolution empty or set it to "
                             "1024x576")
   ```
6. New `_rule_seed_outpaint(fields)`, right after `_rule_critic`:

   ```python
   def _rule_seed_outpaint(fields):
       """V1 rule 12g (seed outpaint spec 2.6): seed_outpaint is a bool, and true only with a seed image."""
       value = fields.get("seed_outpaint", False)
       if not isinstance(value, bool):
           return ["seed outpaint must be true or false"]
       if value and fields.get("seed_upload") is None:
           return ["the seed outpaint needs a seed image"]
       return []
   ```
   Add `errors += _rule_seed_outpaint(fields)                               # 12g` right after the 12f line (:1668).
   (A seed with `no_stills` is already refused by rule 8.)
7. `job_vlm`, `CRITIC_RE`, the parser and `seed_edit_argv` are unchanged.

### 2.7 The page
1. **`index.html`**: right after `<ul id="c-folder-list" class="muted" hidden></ul>` (:89), insert:
   `      <label id="c-seed-outpaint-box" hidden><input id="c-seed-outpaint" type="checkbox"> Fill to 16:9 (outpaint): every clip renders at 1024 × 576, and a Qwen edit extends the scene around a seed of any shape instead of cropping it or adding bars; the seed itself is pasted back unchanged. Adds one Qwen edit before the story (the Qwen model picked below, else Qwen-Image-2.1 q4).</label>`
   It has no `data-field` (0.3: `loadOptions` would show it).
2. **`app.js`**:
   - Right after `composeSeedEditActive` (:415-420), add:

     ```js
       function composeOutpaintActive() {
         const supported = (S.options && S.options.supported) || {};
         const mode = $("#c-mode").value;
         return supported.seed_outpaint !== false && (mode === "chained" || mode === "shots")
           && (($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked);
       }
     ```
   - `composeFields`: right after the `out.critic = ...;` line (:573), add
     `out.seed_outpaint = composeOutpaintActive() && $("#c-seed-outpaint").checked;`.
     For a seed folder the body has `seed_upload: null` and each row gets its seed from the server (`seed_rows`), so
     rule 12g is checked per row.
   - `updateComposeButtons`: right after the `show($("#c-critic-box"), ...)` line (:683), add
     `show($("#c-seed-outpaint-box"), composeOutpaintActive());`.
   - `fillCompose`: right after `$("#c-critic").checked = f.critic === true;` (:970), add
     `$("#c-seed-outpaint").checked = f.seed_outpaint === true;`.
   - No new `innerHTML`, `style=`, inline handler, `confirm(` or URL. `app.css` is unchanged.

### 2.8 `movie_ui_batch.py`
1. `GROUPS`: the second tuple gains `"seed_outpaint"` after `"critic"`.
2. `FIELD_LEVELS`: `"seed_outpaint": "stills",` right after `"critic": "stills",`. It changes the panel-1 base and
   the geometry, like `width`/`height` (stills), while the story's subject is unchanged **[spec choice]**.
3. `COPY_FILES["render"]` and `COPY_FILES["stills"]` each gain `"seed-conformed.png", "seed_conform.json"` at their
   end (F7) **[spec choice]**. A copied record whose key does not match the fork's run is simply not reused.
4. `merge` (:197-226): after `fork["story_id"] = ...` (:201), add

   ```python
       keep_seed = (variant["settings"].get("seed_outpaint", orig.get("seed_outpaint")) is True     # seed outpaint 2.8
                    and (variant["settings"].get("width"), variant["settings"].get("height")) == lib.OUTPAINT_SIZE)
   ```
   - In `elif key in ("width", "height"):` (:208), first `if keep_seed: continue` with the comment
     `# seed outpaint: 1024x576 is the outpaint's own size, so the seed stays`.
   - After the loop, right before the `if fork["mode"] == "shots" and orig["mode"] != "shots" ...` check (:219), add
     rule 12g's clear, the only place `merge` clears `seed_outpaint`:

     ```python
         if fork["seed_upload"] is None:
             fork["seed_outpaint"] = False       # rule 12g: no outpaint without a seed (after the loop: any key order)
     ```
   - Nothing else changes. `keep_seed` is computed before the loop and the 12g clear runs after it, so the result
     does not depend on the order of the variant's keys. A clear inside the loop would: in
     `{"width": 704, "height": 448, "seed_outpaint": True}` the `seed_outpaint` key, read after `width`/`height` had
     dropped the seed, would set the flag back to `True` with no seed, and V1 rule 12g would refuse the cell, while
     the reverse order runs it without the outpaint. With `seed_outpaint` not `True` every merge is the same as
     today (the clear sets a `False` field to `False`).
   - The relaxation's effect: a 1024x576 resolution variant on an outpainted story keeps its seed, and its argv
     then equals the original's (the seed block sends no size), so the cell is refused as identical (`IDENTICAL`).
     Any other resolution drops the seed and the outpaint, as a resolution variant does today. A variant that sets
     `seed_outpaint: true` on an original without a seed is cleared by the same rule, so it changes nothing.
   - `validate_request`'s "give a seed image or a resolution, not both" row for a variant that sets both is not
     relaxed **[spec choice]**: such a variant has no effect the seed alone does not have.

---

## 3. Exact messages

| Where | Text |
|---|---|
| `seed_conform` constants | `SELECTION_ERROR = "the seed outpaint cannot run: %s; the movie stops here rather than letterbox the seed. Choose another Qwen model with --seed-edit-model, or rerun without --seed-outpaint"` · `MEMORY_ERROR = "the seed outpaint cannot run: %s. While the story server serves, its VLM holds about 28 GiB; free memory and rerun, or rerun without --seed-outpaint. The movie stops here rather than letterbox the seed"` · `FAILED_ERROR = "the seed outpaint failed: %s; the movie stops here rather than letterbox the seed. Rerun to try again, or rerun without --seed-outpaint"` · `BLOCKED_ERROR = "the content screen blocked the seed outpaint (%s); the movie stops here rather than letterbox the seed. Use another seed image or another --image-seed, or rerun without --seed-outpaint"` · `CENTRE_WARNING = "seed outpaint: warning: Qwen redrew the centre (mean difference %.1f > %.1f); the original was pasted back over it, so check the seam in %s"` · `BAND_WARNING = "seed outpaint: warning: the edit barely changed the filled bands (mean change %.1f < %.1f); check %s for blurred bars"` |
| `seed_conform` stdout | `seed outpaint: reusing <path> (same seed image, model, seed and settings)` · `seed outpaint: <generator text>; 1024x576; seed <n>; prompt: <OUTPAINT_PROMPT>` · `seed outpaint: <path> (<s> s; centre difference <c>, band change <b>)` · `seed outpaint: waiting up to 600 s for the story server to come back` · `seed outpaint: warning: the story server did not come back within 600 s; Phase 1 may not reach it` · every critic line prefixed `seed outpaint: ` |
| judge (pixel) | defects `centre redrawn (difference <c> > 20.0)` · `blurred band left (change <b> < 6.0)` · reason `a pixel check failed; the VLM was not asked` · `JudgeError` `the outpaint is <w>x<h>, not 1024x576` · failure `<label> returned a <w>x<h> picture, not 1024x576` |
| `bin/ltx-movie` stderr | `Error: --seed-outpaint needs --seed-image` · `Error: --seed-outpaint needs <path>, which this workspace does not have` · `Error: --seed-outpaint renders at 1024x576; omit --video-width/--video-height or give 1024 and 576` · `Error: <conform_seed error>` · `Error: cannot write the downscaled seed copy to <path>: <e>` · the two warnings of 2.5.1 |
| `bin/ltx-movie` stdout | the plan line and the OK line of 2.5.6 · `Panels: decided at Phase 2, after the Phase 0 seed outpaint` · `seed outpaint: decided at Phase 0 (Pillow not importable in this interpreter)` · the dry-run paragraph of 2.5.9 |
| movie-ui | `seed outpaint must be true or false` · `the seed outpaint needs a seed image` · `the seed outpaint renders at 1024x576: leave the resolution empty or set it to 1024x576` |

---

## 4. Error handling

| Failure | Outcome |
|---|---|
| Seed missing, unreadable, under 64 px, or outside 1:3 to 3:1 | Phase 0 exit 2 with the existing `_seed_geometry` message; nothing written (dry run: exit 2). |
| `--seed-outpaint` without `--seed-image`, or with a size other than 1024x576 | Exit 2 before any phase. |
| Model not installed or the host below its floor (`selection_problem`) | Exit 1, `SELECTION_ERROR`; record `failed`; no Qwen child. Only checked for an outpaint plan: a 16:9 seed never needs Qwen. |
| Available memory below the floor after 600 s | Exit 1, `MEMORY_ERROR`; record `failed`. The story server is not stopped (Section 5). |
| The child fails, times out, or `run_jobs` raises `Unavailable` | Exit 1, `FAILED_ERROR` with the `run_jobs` failure text; no conformed file. |
| The output is blocked by the content screen | Exit 1, `BLOCKED_ERROR`. No fallback to the unextended seed or to bars. |
| The output is not 1024x576 | Exit 1, `FAILED_ERROR`. |
| Centre changed a lot / bands barely changed | Warning line, recorded flags; the run continues with the pasted-back result. |
| Critic: VLM down, unparseable, flagged | Recorded in `critic_verdict`; the best attempt is used; the run continues. |
| Critic stopped a serving VLM for a redo | `conform_seed` waits up to 600 s for it before Phase 1; a timeout is a warning. |
| `KeyboardInterrupt` / SIGTERM | Propagates; `run_jobs` leaves no stage file; the critic restores the VLM; `args` unchanged; a half-written conformed file cannot exist (atomic replace). |
| A stale `seed-conformed.png` from another seed | Never reused: the record key and the file's sha256 must both match; a fresh run deletes it first. |

---

## 5. The memory and VLM rule (Phase 0 runs before the story server is released)
1. **No stop around the outpaint** **[spec choice]**. Without `--critic`, `conform_seed` never starts or stops the
   story server. It calls `qe.wait_for_memory(memory_floor(model, 1))`, and a timeout stops the movie with
   `MEMORY_ERROR`, which names the VLM as the likely holder. Reasons:
   - the preflight made the VLM `"required"` for exactly this job (a story job, or a movie without `story.md`), and
     Phase 1 needs it seconds later;
   - a stop and restart is a multi-minute reload of a 27B model (from an HDD on the user's host);
   - the arithmetic fits the target tier: on 128 GB, ~27.5 GiB of VLM plus the 20 GiB `qwen21-q4` floor leaves room.
     On a 64 GB host `qwen21-q4` usually fits; `qwen21-q8` (32 GiB) and `qwen21-bf16` (56 GiB) may time out and stop.
2. **With `--critic`**, `edit_with_critic` owns the VLM between Qwen batches exactly as in its own spec: a serving
   VLM is used as found; before a redo it is stopped and memory is awaited; at the end it is returned to its
   original state. A restart after a redo is detached, so `conform_seed` waits for `vlm_ready` (2.3.6 step 11.4)
   before Phase 1 starts.
3. A movie job with `story.md`, and a redo, are `"forbidden"`: the VLM is stopped, the outpaint (or its cache hit)
   has the memory, and Phase 1 is skipped.
4. `job_vlm`, `vlm_preflight`, `vlm_postflight`, `recovery_restore` and `phase_release_story_server` are unchanged.
5. **The render at 1024x576 on a host below the 96 GiB tier** is unmeasured (the only measurement is the 128 GB tier;
   a 16 GB host hit a Metal OOM at 77 cells, `ltx_image_fit.py:21-25`). Decision: **warn and proceed**, because the
   user opted in. Phase 0 prints `SEED_OUTPAINT_MEMORY_WARNING` when `detect_unified_memory_gib()` is unknown or
   below `AUTOTUNE_BIG_GIB`, and `SEED_OUTPAINT_CAP_WARNING` when `LTX_MAX_AREA_CELLS` is below 144. Neither stops
   the run. A hard gate is Deferred D2.

---

## 6. Tests

### 6.1 New: `tests/test_seed_conform.py` (Task 1)
Rules:
- `import ltx_image_fit as fit`, `import seed_conform as sc`, `import image_critic`, PIL, pytest.
- `FakeQE` provides `settings`, `label`, `memory_floor`, `generator_text` (the real `qwen_edit` functions), `Unavailable`
  (the real class), and recorders: `selection_problem` (returns `self.problem`, default None), `wait_for_memory`
  (raises `self.wait_error` when set) and `run_jobs` with the real signature. `run_jobs` writes, per
  `self.outcome` (default `"ok"`), a PNG of `self.out_size` (default 1024x576) at `output_path`: by default a copy of
  the job's source canvas with every band pixel replaced by the colour `(seed % 256, 90, 140)` (so the centre is
  unchanged and the bands are changed); when `self.make` (default None) is set, `self.make(canvas_image, seed)`
  returns the image to write instead (SOT11 and SOT12 use it for an unchanged canvas on one seed and an inverted
  centre); `"blocked"` writes nothing; `self.failure` is returned as the failure.
- Seeds are synthetic PNGs with a horizontal colour gradient and no pure-black pixel.
- No test loads a model, contacts a server or uses the word `urllib` or `load_module(` (F8).

The tests:
- **SOT1. `conform_plan` values.** Every row of the 2.1 table gives exactly the dict shown (all six keys).
- **SOT2. Boundaries and range.** 994x576 and 1024x559 are `scale`; 993x576 and 1024x558 are `outpaint`;
  600x1800 and 1800x600 are accepted; 599x1800 and 1800x599 raise `ValueError` whose text equals
  `derive_video_dims`'s for the same size. `SCALE_TOLERANCE_PCT == 3`.
- **SOT3. Tiling.** For 2000 seeded-random sizes in 64..6000 within the range: every `outpaint` plan has
  `fw * fh + sum(band areas) == 1024 * 576`, its offset and bands inside the canvas, no two boxes overlapping; every
  `scale` crop box is 1024x576 inside `scaled`, and its fit gaps are within 3%.
- **SOT4. The canvas.** For the 4:3 and 21:9 seeds: `build_canvas` is 1024x576; the placed region equals the seed
  resized with LANCZOS pixel for pixel; no band pixel is `(0, 0, 0)`; each band's mean colour is within 30 (per
  channel) of the adjacent `EDGE_STRIP_PX` strip's mean.
- **SOT5. The paste-back.**
  - `compose(solid 1024x576 qwen, 4:3 seed)` is 2048x1152.
  - Inside the seed's 2048 rectangle inset by `FEATHER_PX`, pixels equal the seed resized to fit 2048x1152.
  - Outside the rectangle, pixels equal the upscaled Qwen colour.
  - Along a feathered side the mask rises from 8 at the edge to 247 at the innermost ramp row, monotonically;
    a side touching the canvas edge (top and bottom for 4:3) is 255.
- **SOT6. Metrics and constants.**
  - `centre_diff` and `band_change` are 0.0 when the Qwen output equals the canvas; `centre_diff` is about 60.0
    (within 0.5) when the centre is shifted by +60 per channel.
  - The constants of 2.2 equal the spec values, `OUTPAINT_PROMPT` and `OUTPAINT_JUDGE_PROMPT` exactly.
  - `sc.TARGET == (1024, 576)` and `sc.STILL == (2048, 1152)`.
- **SOT7. `none` and `scale`.** With `qe=None`: the 1920x1080 seed gives a 2048x1152 conformed file equal to a
  LANCZOS resize; 1600x920 gives a 2048x1152 cover crop; the record has `status "ok"`, the right `action`,
  `seed None`, `qwen_model None`; no work directory is created.
- **SOT8. Outpaint.**
  - One `run_jobs` call: one job with `source` the canvas path, `prompt == OUTPAINT_PROMPT`, size 1024x576,
    `skill == "ltx_movie_seed_outpaint"`, `noun == "outpaint"`, the given model and loras.
  - `wait_for_memory` comes before it, with `memory_floor(model, 1)`, the label and `tag == "ltx-movie"`.
  - The conformed file is 2048x1152, and `output_sha256` equals its sha256.
  - The record's keys are exactly the 2.3.6 list, in order; `extension_share` and `bands` match the plan.
- **SOT9. The cache.**
  - A second identical call makes no `run_jobs` call, says the reuse line and returns the same record.
  - Each of these makes exactly one call: other source bytes, another seed, another model, another LoRA list,
    `PROMPT_VERSION` or `CONFORM_VERSION` monkeypatched to 2, a critic module given, the conformed file deleted,
    the conformed file's bytes changed.
- **SOT10. Failures.** Each returns the exact error constant text, leaves no conformed file (a stale one from an
  earlier call is deleted) and records `status` `failed` or `blocked`:
  - `selection_problem` returns `"X is unavailable: y"` (no `run_jobs` call);
  - `wait_for_memory` raises `Unavailable("only 3.0 GiB ...")` (no `run_jobs` call);
  - `failure = "Qwen-Image-2.1 q4 child exited 1: boom"`;
  - outcome `"blocked"`;
  - `out_size = (1000, 576)`.
- **SOT11. Warnings.** A Qwen output equal to the canvas gives `band_flag` True, the band warning, and
  `centre_diff == 0.0`. An output whose centre is inverted gives `centre_flag` True and the centre warning. The run
  returns `(None, record)` in both cases.
- **SOT12. The critic hookup.**
  - (a) A fake critic module (`PASS_SCORE = 7`, `JudgeError`, `judge_image` recorder, `_cd()` returning a fake with
    `story_server_state`, `vlm_ready`, `wait_for_vlm`, `VLM_WAIT_S = 600`, and an `edit_with_critic` that records its
    keywords, runs `run_jobs`, calls `judge(output_path, job)` once, then `on_verdict(1, {"status": "passed"})`):
    the keywords include `total=1`, `noun="outpaint"`, `tag="ltx-movie"`, `rounds` as given; a `say` call made by the
    fake through the passed `say` prints with the `seed outpaint: ` prefix; the record's `critic` is
    `{"rounds": 2, "pass_score": 7}` and `critic_verdict` is `{"status": "passed"}`.
  - (b) The judge with an output whose bands equal the canvas returns score 2 with the band defect, and
    `judge_image` is not called. With a good output it calls `judge_image(<work>/outpaint-judge.png,
    seed_path=<work>/outpaint-original.png, prompt=OUTPAINT_JUDGE_PROMPT)`, and the judged file is 2048x1152.
  - (c) `story_server_state` returns `"SERVING mlx-vision"` and `vlm_ready` False: `wait_for_vlm(600)` is called
    and the waiting line is said. With `"STOPPED"`, no `wait_for_vlm` call.
  - (d) End to end with the real `image_critic` and `test_image_critic`'s `FakeCD`: round 0 leaves the bands
    unchanged (pixel fail, no `vlm_call` for it), the redo attempt changes them and the VLM scores 8; the conformed
    file is composed from the redo attempt, and `critic_verdict["status"] == "passed"` with two attempts.
- **SOT13. `image_critic` defaults.**
  - `judge_image(p)` and `judge_image(p, s)` send exactly the parts they sent before (text `JUDGE_PROMPT` /
    `JUDGE_SEED_PROMPT`).
  - `judge_image(p, s, prompt="X")` sends text `"X"`, then the seed, then the image.
  - `edit_with_critic` with `judge` given never calls `judge_image` and calls `judge(path, job)` with the job dict.
  - `tests/test_image_critic.py` passes unedited.
- **SOT14. Import hygiene.** `seed_conform.py`'s top-level imports are exactly the 2.2 list.
  `python -X importtime -c "import seed_conform"` (with `HOME=tmp`) imports none of `PIL`, `image_critic`,
  `qwen_edit`, `character_dataset`.

### 6.2 New: `tests/test_ltx_movie_seed_outpaint.py` (Task 2)
Rules: `bin/ltx-movie` is loaded with `SourceFileLoader`, `spec_from_loader`, `module_from_spec` and `exec_module`
as `ltx_movie_sop` (the `tests/test_ltx_movie_shots_seed.py` pattern; no `load_module(` call). A `clean_env`-style
fixture sets `HOME`, `HF_HOME`, `Z_IMAGE_HF_HOME` under `tmp_path`, sets `QWEN_LTX_MEM_GIB=128`, unsets
`LTX_MAX_AREA_CELLS` and `QWEN_LTX_AUTOTUNE`, patches `_story_dir` to `<tmp>/stories/<id>` and `_qwen_edit` to
`test_seed_conform.FakeQE`. Seeds are written per test at the SOT1 sizes.

- **SOT15. Option rules.**
  - `--seed-outpaint` without `--seed-image` gives exit 2 and the 2.5.4 message.
  - With `--seed-image` and `--video-width 704 --video-height 448`: the outpaint message; with 1024 and 576: accepted.
  - Without the flag, `--seed-image` with `--video-width` still gives today's message.
  - `seed_conform.py` missing (WS patched to a temp copy without it): the "workspace does not have" message.
  - `"--seed-outpaint"` is in `build_parser().format_help()`.
- **SOT16. Phase 0 for every aspect** (4:3, 1:1, 9:16, 1:3, 3:1, 21:9, 16:9, within 3%):
  - `phase0_seed` returns 0;
  - `(video_width, video_height, seed_pad_px) == (1024, 576, 0)`;
  - `args.seed_image == <story>/seed-conformed.png` and `args.seed_image_original` is the original path;
  - the conformed file is 2048x1152 and `seed_downscaled.png` is 1024x576;
  - `run_jobs` is called once for the outpaint aspects and never for the 16:9 and within-3% seeds;
  - the model is `qwen21-q4` with `[]` when `seed_edit` is None, and `args.seed_edit["qwen_model"]` with `[]` when set.
- **SOT17. Downstream geometry.** After SOT16's 9:16 run:
  - `_still_size(args) == (2048, 1152)`; `_seed_edit_size(args, 32) == (1024, 576)`;
  - `_ltx2_skill().validate_geometry(1024, 576, 145)` is None;
  - `_render_flags(args)` contains `"--width", "1024", "--height", "576"`;
  - `_phase2_shots_seed` with `_FakeShotsQwenEdit` writes 2048x1152 stills, and `seed_edits.json`'s
    `source_sha256` equals the conformed file's sha256.
- **SOT18. Phase 0 failures.** With `selection_problem` text, a `wait_error`, a blocked outcome: `phase0_seed`
  returns 1, stderr ends with `Error: <the constant's text>\n`, `args.seed_image` and `video_width` are unchanged, and
  `seed-conformed.png` does not exist. A 1:4 seed returns 2 with the aspect message.
- **SOT19. Flag off.** `phase0_seed` without the attribute, with `_seed_conform` patched to raise, prints the same
  three lines as today and never calls it. `tests/test_ltx_movie_offline.py` (`test_phase0_seed_image`,
  `test_seed_dry_run_plan`), `tests/test_ltx_movie_shots_seed.py` and `tests/test_ltx_movie_seed_edit.py` pass
  unedited.
- **SOT20. The dry run.**
  - `--dry-run --seed-outpaint` with a 4:3 seed (chained, no seed edit): exit 0; the output contains the 2.5.9
    paragraph and the plan line; the chained Phase 2 command carries `--seed-image <story>/seed-conformed.png`;
    `_qwen_edit` and `_seed_conform` (patched to raise) are never called; the story directory gains no file.
  - A 1:4 seed gives exit 2 with the aspect message.
  - Shots with a seed edit and an existing `story.md`: `Panels: decided at Phase 2, after the Phase 0 seed outpaint`.
- **SOT21. Memory warnings.** `QWEN_LTX_MEM_GIB=64`: stderr has the memory warning with `64 GiB of`; `=128`: no
  warning; `LTX_MAX_AREA_CELLS=77`: the cap warning; `LTX_MAX_AREA_CELLS=abc`: no cap warning, no exception.
- **SOT22. The critic in Phase 0.** With `critic=True, critic_rounds=None` and an outpaint seed, the `conform_seed`
  call (patched `_seed_conform` returning a recorder module) gets `critic` = the patched `_image_critic()` module and
  `rounds == 2`; with `critic_rounds=3`, `rounds == 3`; without `critic`, `critic is None` and `_image_critic` is not
  called; with a 16:9 seed, `qe is None` and `critic is None`.

### 6.3 New: `tests/test_movie_ui_outpaint.py` (Task 3)
- **SOT23. Field, flag, argv.**
  - `DEFAULT_FIELDS["seed_outpaint"] is False`, right after `critic`; `dict(FIELD_FLAGS)["seed_outpaint"] ==
    ("--seed-outpaint",)`, right before `critic`; `lib.OUTPAINT_SIZE == (1024, 576)`.
  - `build_argv` with a seed upload and `seed_outpaint=True` has `--seed-outpaint` once, after `--seed-image` and
    after `--critic` when that is set; with `seed_outpaint=False` the argv equals the argv without the key; without a
    seed upload the flag is never emitted.
- **SOT24. V1.**
  - `seed_outpaint="yes"`: `seed outpaint must be true or false`.
  - `True` without a seed: `the seed outpaint needs a seed image`.
  - Seed with 1024x576 and `seed_outpaint=True`: no rule-7 error.
  - Seed with 704x448 and `True`: the outpaint message.
  - Seed with 1024x576 and `False`: `give a seed image or a resolution, not both`.
- **SOT25. Batch.**
  - `FIELD_LEVELS["seed_outpaint"] == "stills"`; it is in the `GROUPS` tuple holding `"seed_upload"`;
    `COPY_FILES["render"][-2:] == COPY_FILES["stills"][-2:] == ("seed-conformed.png", "seed_conform.json")`.
  - With an original that has a seed and `seed_outpaint` True:
    - a 1024x576 variant keeps `seed_upload`, `seed_edit_model` and `seed_outpaint`, and
      `argv_of(fork) == argv_of(orig)`;
    - a 704x448 variant clears the seed and sets `seed_outpaint` False;
    - a variant with `seed_upload: None` sets `seed_outpaint` False;
    - a variant with keys in both orders gives the same fork;
    - `{"width": 704, "height": 448, "seed_outpaint": True}` and `{"seed_outpaint": True, "height": 448, "width": 704}`
      give identical forks with `seed_upload` None and `seed_outpaint` False, and so do
      `{"seed_upload": None, "seed_outpaint": True}` and its reverse (the 12g clear runs after the loop).
  - With an original without a seed, a `{"seed_outpaint": True}` variant leaves `seed_outpaint` False.
  - With `seed_outpaint` False, a 1024x576 variant clears the seed exactly as today.
- **SOT26. The page.**
  - `c-seed-outpaint-box` and `c-seed-outpaint` appear exactly once in `index.html`, and
    `index('id="c-folder-list"') < index('id="c-seed-outpaint-box"') < index('<div data-field="seed_edit"')`.
  - The box tag has `hidden` and no `data-field`.
  - `app.js` contains `"function composeOutpaintActive() {"`,
    `'out.seed_outpaint = composeOutpaintActive() && $("#c-seed-outpaint").checked;'`,
    `'show($("#c-seed-outpaint-box"), composeOutpaintActive());'` and
    `'$("#c-seed-outpaint").checked = f.seed_outpaint === true;'`.
  - The hygiene regexes of `tests/test_movie_ui_seed_loras.py:342-344`; `node --check app.js` when `node` is on
    PATH.
- **SOT27. The server never names the modules.** The sources of `movie_ui_server.py`, `movie_ui_lib.py`,
  `movie_ui_seedgen.py`, `movie_ui_batch.py` and `movie_ui_seedfolder.py` contain neither `seed_conform` nor
  `image_critic`.
- **SOT28. Seed folders carry the flag.** `lib.compose_fields({"seed_outpaint": True, ...})` keeps it; with a real
  upload, `lib.validate_fields(dict(fields, seed_upload=<id>), ws, state)` passes rule 12g and `build_argv` emits
  `--seed-outpaint` (the per-row path of `seed_rows`, :930-934).

### 6.4 Existing tests edited (only these pins)
- **C1:** `tests/test_movie_ui_builder.py` `NEW_PY` appends `"seed_conform.py", "tests/test_seed_conform.py"`;
  `tests/test_qwen_edit.py` QET11's expected tail (:401-404) appends the same two.
- **C2:** `NEW_PY` and QET11 append `"tests/test_ltx_movie_seed_outpaint.py"`.
- **C3:** `test_mut26` `BASELINE` becomes C2's full sha; the comment chain gains `then to <C2 sha> (seed outpaint hooks)`.
- **C4:**
  - `NEW_PY` and QET11 append `"tests/test_movie_ui_outpaint.py"`.
  - `len(lib.FIELD_FLAGS) == 33` becomes `34` at the four F6 sites.
  - `FLAGS` (`tests/test_movie_ui_shots_seed.py:38-43`) gains `"--seed-outpaint"`.
  - `len(lib.DEFAULT_FIELDS) == 34` becomes `35` (`tests/test_movie_ui_extra_refs.py:60`).
  - `(29, 5, 34)` becomes `(30, 5, 35)` at `tests/test_movie_ui_batch.py:79` and `tests/test_movie_ui_qwen_edit.py:352`.
  - `EXPECTED_LEVELS` gains `"seed_outpaint": "stills"`.
  - `COPY_FILES["render"]` at `tests/test_movie_ui_shots_seed.py:150` gains the two names.
  - Any other pre-existing test that fails **only** because one of these tables gained this entry (a count, or a
    literal list or dict of a table) gets that literal updated and nothing else; each such file is named in the
    commit message.
- **C5:** `test_cl_t34` (`tests/test_movie_ui_seed_loras.py:403-425`): the `COPY_FILES` and `FIELD_LEVELS`
  literals gain the new entries, and both sha strings become C4's full sha.
- No other existing test is edited. `tests/test_image_critic.py`, `tests/test_ltx_image_fit.py`,
  `tests/test_vlm_lifecycle.py` and `tests/test_movie_ui_critic.py` pass unchanged.

---

## 7. Live checks (the user runs these on macstudio; the assistant never accesses it)
- **SOL1. Outpaint quality on portrait and square seeds.** Run `--seed-outpaint --story-only` on at least two 9:16
  and two 1:1 seeds (and one 4:3, one 21:9). For each, open `seed-conformed.png`: subject unchanged, scenery that
  continues the seed, no blurred band left. Report each `seed_conform.json` `centre_diff` and `band_change`, and
  mark each result good or bad, to calibrate `CENTRE_DIFF_MAX` and `BAND_CHANGE_MIN`.
- **SOL2. Seam and paste-back.** At 100% zoom around the seed's rectangle in `seed-conformed.png`: a visible seam,
  colour step or broken line on 2 or more of 5 seeds triggers Deferred D1 (the whole-frame mode).
- **SOL3. Time and memory at 1024x576.** On the 128 GB tier: the Phase 0 Qwen seconds (the record), then one full
  movie's per-panel render time (expected ~6 min) and peak memory. On any host below 96 GiB: confirm the warning is
  printed, and report whether the render finished or ran out of memory (a 16 GB host failed at 77 cells; 144 is
  unmeasured there).
- **SOL4. mflux mask support** (informational): does mflux's Qwen edit path accept an inpainting mask? This spec does
  not depend on it; a yes opens a masked variant later.
- **SOL5. Qwen-Image-2.1 outpaint quality.** The SOL1 seeds with the default `qwen21-q4`, then with
  `--seed-edit-model qwen2511-q4` (in chained mode, which uses that model for the outpaint too); compare.
- **SOL6. The critic with the outpaint.** One shots movie with a Qwen seed edit, `--critic` and `--seed-outpaint` on a
  9:16 seed, from Compose: the log shows `seed outpaint: critic 1/1: ...` lines and the `done:` line; after a redo,
  Phase 1 reaches the story server (no connection error).
- **SOL7. Rerun reuses.** Rerun SOL6 without `--redo`: `seed outpaint: reusing ...`, no Qwen child in Phase 0, and
  every shots panel reused.
- **SOL8. The 16:9 fact.** A 1920x1080 seed with the flag renders at 1024x576 with action `none` and no Qwen child;
  without the flag (and without autotune) it still renders at 576x320.

---

## 8. Review Focus (the risks most likely to bite)
1. **The paste-back seam on real seeds.** Qwen may shift colours or redraw the centre; the 32 px feather (at 2048)
   then shows a halo or a step. The metric flags it but does not fix it. SOL2 decides; D1 is the escape.
2. **The prompt says "empty areas", but the bands are blurred fill, not empty.** Qwen may keep the blur as scenery
   (leftover bars) or ignore it. `band_change` catches a kept fill, but a flat sky also scores low (false positive,
   which only warns, or redoes with `--critic`).
3. **Memory in Phase 0.** Qwen runs beside a serving 27B VLM; a big Qwen model on a mid-size host waits 600 s, then
   stops the movie. And the 1024x576 render below 96 GiB is unmeasured: the warning is the only guard, and an OOM
   would come hours later in Phase 4.
4. **The cache is load-bearing.** `args.seed_image` now points at a generated file, and every downstream record keys
   on its sha256. A cache miss (any key item, the file touched, or a non-deterministic rerun) re-edits every still.
   The key must hold nothing volatile; `created` is not a key item.
5. **The critic's detached VLM restart.** After a Phase 0 redo, Phase 1 must not start before the VLM serves; the
   `wait_for_vlm` step (2.3.6 step 11.4) must run only when the server was serving before.
6. **Flag-off identity in the two reshaped `bin/ltx-movie` blocks** (`main`'s seed/size check and `phase0_seed`'s
   branch). A slip prints or refuses differently with the flag off; SOT19 and the existing suite pin it.
7. **Batch `keep_seed` and the 12g clear.** `keep_seed` must be computed from the variant and the original before the
   loop, and `seed_outpaint` cleared after it whenever the fork has no seed, so the result does not depend on key
   order (SOT25).
8. **Rounding.** The 1024 canvas placement and the 2048 paste rectangle can differ by 1 px from 2x; the feather must
   cover it, and SOT5 must compare inside the inset only.

---

## 9. Acceptance criteria
- **SO-AC1** `conform_plan` follows 2.1: the table, the boundaries, the range error, and exact tiling (SOT1-SOT3).
- **SO-AC2** `seed_conform` follows 2.2-2.3: a canvas with no black bands, the paste-back, the metrics, the record,
  the cache, the failures and the warnings (SOT4-SOT11, SOT14).
- **SO-AC3** The critic judges the outpaint with the pixel checks first and the seed-aware prompt, and its defaults
  are byte-identical (SOT12, SOT13).
- **SO-AC4** `bin/ltx-movie` follows 2.5: options, Phase 0 for every aspect, 1024x576 downstream, failures, flag off,
  the dry run, the warnings and the critic wiring (SOT15-SOT22).
- **SO-AC5** The movie-ui field, flag, argv, rule 7 relaxation, V1 rule 12g, batch merge and copy list, and the page
  follow 2.6-2.8; the server never names the modules (SOT23-SOT28).
- **SO-AC6** The full suite gives exactly the baseline failure list (K7), with only the 6.4 pins edited. `test_mut26`
  is green at C3 and every later commit; `test_cl_t34` is green at C5 and every later commit. Every changed Python
  file compiles on 3.9.
- **SO-AC7** The user reports SOL1-SOL8.

---

## Plan (task-level outline; commit order is binding)

The controller first captures the baseline: at `564fe10`,
`python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | grep '^FAILED' | sort > $S/so-baseline/full-base-failures.txt`.

| Commit | Files | Pinned file touched | State of the pins |
|---|---|---|---|
| C1 | `ltx_image_fit.py`, `seed_conform.py`, `image_critic.py`, `tests/test_seed_conform.py`, the C1 pins | none | all green |
| C2 | `bin/ltx-movie`, `tests/test_ltx_movie_seed_outpaint.py`, the C2 pins | `bin/ltx-movie` (`test_mut26`) | `test_mut26` fails by design |
| C3 | `tests/test_movie_ui_builder.py` only (`BASELINE` = C2's full sha) | none | all green |
| C4 | `movie_ui_lib.py`, `movie_ui_batch.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, `tests/test_movie_ui_outpaint.py`, the C4 pins | `movie_ui_batch.py` (`test_cl_t34`) | `test_cl_t34` fails by design |
| C5 | `tests/test_movie_ui_seed_loras.py` only (`test_cl_t34` literals and sha = C4's full sha) | none | all green |

### Task 1: the plan maths, the module, the critic parameters (C1)
- Verify: `python3 -m pytest -q -p no:cacheprovider tests/test_seed_conform.py tests/test_image_critic.py
  tests/test_ltx_image_fit.py tests/test_qwen_edit.py tests/test_movie_ui_builder.py`; `python3 tests/test_ltx_image_fit.py`;
  `/usr/bin/python3 -m py_compile ltx_image_fit.py seed_conform.py image_critic.py`.

### Task 2: the `bin/ltx-movie` hooks (C2, then the test-only C3)
- At C2 `test_mut26` fails by design; every other test passes.
- C3's message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the seed-outpaint hooks commit`.
- Verify at C3: the full suite against the baseline file, and `/usr/bin/python3 -m py_compile bin/ltx-movie`.

### Task 3: the movie-ui (C4, then the test-only C5)
- At C4 `test_cl_t34` fails by design; every other test passes.
- C5's message: `tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the seed-outpaint movie UI commit`.
- Verify at C5: the full suite against the baseline file;
  `/usr/bin/python3 -m py_compile movie_ui_lib.py movie_ui_batch.py`; `node --check static/movie-ui/app.js` when
  `node` is present.

### Rules
- Never amend, rebase or squash C2 after C3 exists, or C4 after C5 exists.
- Every later commit that changes `bin/ltx-movie` is followed at once by its own `BASELINE` commit
  (`... moves to the seed-outpaint <what> commit`); every later commit that changes `movie_ui_batch.py` by its own
  `test_cl_t34` commit.
- The PR merges with a merge commit, as PRs #32-#34 did, so the shas survive.
- The `design-reviewer` agent reviews C1, C2+C3 and C4+C5 before the work is declared done. Then SOL1-SOL8 go to the
  user.

---

## Deferred / open
- **D1. A second mode, "use Qwen's whole frame"** (no paste-back), if SOL2 shows seams on real seeds. It would be a
  `CONFORM_VERSION` bump plus a mode switch; not built now.
- **D2. Memory gating below 96 GiB.** Decided for v1: warn and proceed (Section 5.5). A hard gate (refuse, or a
  smaller fixed size) waits for a measurement on a smaller host (SOL3).
- **D3. The outpaint critic in chained mode and with `--seed-context`.** `_resolve_critic` and V1 rule 12f keep the
  critic to shots seed edits; widening them is a UI, V1 and batch change of its own.
- **D4. Masked inpainting**, if SOL4 finds mflux mask support.
- **D5. A server-side availability check** of the outpaint model before queueing (today Phase 0 fails fast, before
  any 27B or GPU work).
- **D6. The deploy package.**
- **D7. `bin/seed-edit` and the Seeds tab** stay unchanged; their outputs are conformed when used as seeds.
- **D8. Other target sizes** (1344x768 and up for hero shots).
- **D9. LoRAs on the outpaint edit.**

## Open questions (each has a default the implementation uses)
- **Q1. The outpaint seed is `--image-seed`** (default 0), the Phase 1c convention. Changing `--image-seed`
  therefore re-outpaints, which only matters when every panel is being re-edited anyway (they key on it too).
- **Q2. No LoRAs on the outpaint.** Default: `[]` even when `--seed-edit-lora` is given; the panel edits keep them.
- **Q3. The thresholds** `CENTRE_DIFF_MAX = 20.0` and `BAND_CHANGE_MIN = 6.0` are starting points for SOL1.
- **Q4. The critic stays shots-only** (D3). With `--seed-outpaint` and `--critic`, it judges the outpaint and the
  panel edits.
- **Q5. Phase 0 never stops the story server for memory** (Section 5.1). If SOL3 shows frequent `MEMORY_ERROR` stops
  on the user's hosts, a stop-and-restore around the edit is the follow-up.
- **Q6. The rule-7 relaxation admits exactly 1024x576.** A seed with any other resolution is still refused, and a
  batch variant with any other resolution still drops the seed.
