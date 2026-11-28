# Qwen stills for shots without a seed: Qwen-Image-2.1 renders every panel's still from its Image: text, as an alternative to Z-Image

Date: 2026-11-28

Status: design spec with a task-level implementation plan outline (end of document).

**Where.** Worktree `$S/qs-wt`, branch `qwen-nosseed-stills`, off `qwen-agent-redteam` at `7ecfef9` (Merge PR #36,
which includes PR #35). `S` is `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
`WS` is `qwen-agent-workspace/`. Every path is relative to `WS` and every line number was checked at `7ecfef9`.
Nobody accesses macstudio. The live checks (Section 7) are the user's to run.

Choices this spec makes beyond the approved design are marked **[spec choice]**. The implementer makes no design
decisions: names, messages, constants and code shapes in Sections 2 and 3 are exact.

Requirement IDs are **QS1-QS12**, tests **QST1-QST24**, KPIs **QSK1-QSK7**, live checks **QSL1-QSL7**, acceptance
criteria **QS-AC1-QS-AC7**. At `7ecfef9`, `git grep -nE '\bQS[0-9]+\b|\bQST[0-9]+\b|\bQSK[0-9]+\b|\bQSL[0-9]+\b'`
finds nothing.

**Name collision to keep in mind.** `bin/ltx-movie` already has `_shots_qwen_stills(args)` (:2698-2710). It means
"stills that are Qwen **edits of the seed**" (shots Z-Image engine spec ZE6). This spec's new names all start with
`_qwen_stills_` or `qwen_stills` and mean "Qwen-Image-2.1 **text-to-image** stills". `_shots_qwen_stills` is not
renamed or changed.

---

## 0. Purpose and scope

### 0.1 Purpose
In Compose, a shots movie **without** a seed image renders every panel's still with Z-Image today, and the stills
engine select is locked to Z-Image (`composeEngines` in `static/movie-ui/app.js:434-443` returns only Z-Image for
that cell, :442). This feature adds a second engine for that cell: **Qwen-Image-2.1**, pure text to image. Every
panel's still is made by one Qwen child from the panel's own `Image:` text plus the story's `Style:` text, with no
reference picture, at twice the video size. It is opt-in. Z-Image stays the default and runs without the new choice
are byte-identical.

### 0.2 The approved design (binding; user decisions)

| Decision | Ruling |
|---|---|
| Cell | Compose, shots mode, **no** seed image. One engine per run for every panel; batch cells inherit it. Z-Image stays the default. |
| UI | `composeEngines('shots', false)` gains Qwen-Image-2.1; choosing it shows the Qwen model picker (qwen21 q4/q8/bf16 only; **qwen2511 is not offered**, it cannot do text to image) plus Qwen LoRAs from the seed-LoRA registry. |
| CLI | One new flag on `bin/ltx-movie`, valid only with `--shots` and without `--seed-image`, naming a qwen21 model, plus Qwen LoRAs. The spec decides the name (2.1). |
| Rendering | One `qwen_edit.run_jobs` batch per movie; every job has `sources: []` (zero references) and `source: None`; prompt = the panel's `Image:` text plus `Style:` text (`_compose_prompt`, `bin/ltx-story-images:206-221`); size = `_still_size` (`bin/ltx-movie:2599-2605`); the content screen with a new skill constant; `qe.memory_floor` / `qe.wait_for_memory`; dispatched from `phase2_stills` (:2608-2653). The diffusers branch of `run_jobs` (:555-583) is out of scope (refused). |
| LoRAs | Z-Image character, location and catalog stills LoRAs do not apply (a note, as `SHOTS_SEED_LORA_NOTE`, :179-180); explicit `--stills-lora` rows are refused (as V1 rule 8 does for a seeded Qwen run, `movie_ui_lib.py:1654-1657`). Identity comes from the prompt text. Qwen LoRAs from the seed-LoRA registry work. |
| Reuse | A new record `qwen_stills.json` (like `seed_edits.json` minus the source fields), keyed on prompt, seed, size, model, LoRAs, steps and scheduler. Z-Image and Qwen stills never reuse or overwrite each other. Batch fork `COPY_FILES` includes the record; batch merge handles the new fields as it handles the seed fields. |
| Critic | `--critic` becomes valid on this path; the critic judges the Qwen stills without a seed (`JUDGE_WITH_SEED` stays False, `image_critic.py:36`) through the existing `edit_with_critic` (the critic log of PR #36 comes for free); redo rounds re-run only failures with derived seeds. |
| Validation | The UI sends only the new fields; V1 rules 8, 12d, 12e and 12f are amended precisely (2.7.5); the server never imports pipeline modules. |
| Pins | `bin/ltx-movie` (in `PIPELINE_FILES`) needs a test-only `test_mut26` `BASELINE` re-pin; `movie_ui_batch.py` needs a test-only `test_cl_t34` re-pin. Never amend, rebase or squash. The seed-outpaint feature edits the same pinned files: an explicit sequencing rule (Plan, "Sequencing"). |
| Licence | qwen21 is under the non-commercial Qwen Research License (`movie_ui_seedgen.py:47`). This feature reverses the earlier "no Qwen text-to-image" rule for this one cell (0.8). |

### 0.3 Grounding (shipped code, read this session)

**`bin/ltx-movie`** (4610 lines; pinned by `test_mut26`)
- Constants: `SHOTS_SEED_EDIT_SKILL`, `SHOTS_SEED_EDITS_SCHEMA` (:172-173), `SHOTS_SEED_LORA_NOTE` (:179-180),
  `SHOTS_ZIMAGE_MOVE_WHY`, `SHOTS_ZIMAGE_PLAN_WARNING` (:183-186), `EXTRA_REFS_NO_EDIT_ERROR` (:250-252).
- Flags: `--seed-edit-model` (:441-451), `--seed-edit-lora` (:452-455), `--critic` (:456-460), `--critic-rounds`
  (:461-462), `--stills-lora` (:491-), `--shots` (:540-551), `--cast-refs-model` (:557-564), `--cast-refs-lora`
  (:565-568), `--seed-context` (:569-). The parser is `argparse.ArgumentParser` with the default `allow_abbrev`
  (:416).
- `_qwen_edit()` (:1012-1015) loads `qwen_edit.py` by path; `_image_critic()` (:1018-1021).
- `_resolve_seed_edit` (:1173-1212). Its no-seed refusal is :1185-1187: `Error: --seed-edit-model needs --seed-image`.
- `_resolve_cast_refs` (:1243-1303); `_resolve_seed_context` (:1306-1340); `_resolve_critic` (:1343-1366), whose
  path condition and message are :1358-1361.
- `_extra_refs_edit` (:1369-1379) returns None when the run has no Qwen edit, so `_resolve_extra_refs` (:1382-)
  refuses `--extra-ref` with `EXTRA_REFS_NO_EDIT_ERROR`. `_edit_references(jobs)` (:1517-1519) counts
  `job.get("sources") or [job["source"]]`.
- `_resolve_global_loras` (:1561-) reads `--stills-lora` as `stills_lora_path_specs` (:1570); `_resolve_shots` (:1741-1799),
  whose seeded `--stills-lora` refusal is :1767-1770.
- `_still_size` (:2599-2605) is `(2 * video_width, 2 * video_height)`. Video sizes are multiples of 64 (`main`,
  :4501-4511, and the seed geometry), so every still edge is a multiple of 128.
- `phase2_stills` (:2608-2653): the seeded shots dispatch (:2611-2615), then the Z-Image command, then
  `_phase2_shots_cast_refs` / `_phase2_shots` (:2637-2640).
- `_shots_zimage_seed` (:2691-2695), `_shots_qwen_stills` (:2698-2710), `_shots_zimage_prepare` (:2713-2736),
  `_shots_missing_stills` (:2739-2749), `_phase2_shots` (:2761-2800; the ZE6 prepare call :2769-2770).
- `_shots_seed_paths` (:2931-2935), `_sha256_file` (:2938-2945), `_shots_seed_prompts` (:2948-2959),
  `_shots_seed_entries(record_path, schema)` (:2962-2974), `_write_shots_seed_record(path, entries, total, schema)`
  (:2977-2982), `_shots_seed_plan` (:2985-3021, reuse rule :3012-3018), `_shots_seed_lora_note` (:3024-3032),
  `_phase2_shots_seed` (:3035-3167: moves non-reused stills aside :3061-3077, `record_entry` :3086-3099,
  `on_result` :3101-3112, `on_verdict`/`on_best` :3114-3124, the batch and the critic branch :3131-3144, the
  failure tail :3145-3167).
- Dry run: `_print_shots_stills_plan` (:4102-4123), `_print_shots_seed_plan` (:4126-4150), the Phase 2 block of
  `_print_dry_run_plan` (:4350-4391; the seeded block :4350-4356, the shots branch :4385-4388).
- `_phase_sequence` (:4443-4467); `main`'s resolver chain (:4524-4557: `_resolve_cast_refs` :4546-4548,
  `_resolve_seed_context` :4549-4551, `_resolve_critic` :4552-4554).
- The module docstring ends with the Cast references paragraph (:140-144) and `"""` (:145).

**`bin/ltx-story-images`** (pinned; **not edited**): `_style_text` (:194-203), `_compose_prompt` (:206-221).
`bin/ltx-movie` loads it by path, as `_shots_seed_prompts` already does (:2955-2957).

**`qwen_edit.py`** (not pinned; **not edited**)
- `run_jobs(model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job")`
  (:527-649). The `sources` length is checked against `max_references` (:539). The diffusers branch reads
  `jobs[0]["source"]` (:556) and needs a real file. The mflux branch's `spec_job` copies `"source": job["source"]`
  (:592) and, when present, `"sources"` (:594-595), so `source: None` is written as JSON `null`.
- `jobs_timeout` (:471-479): a job with 0 or 1 sources weighs 1. `entry_floor` (:282-285) and `memory_floor`
  (:443-444): with 0 references the floor is `memory_gib` (20, 32, 56 GiB for qwen21 q4, q8, bf16; computed this
  session). `wait_for_memory` (:300-319), `cli_selection` (:415-423), `settings` (:426-427), `label` (:435-436),
  `generator_text` (:482-488), `selection_problem` (:513-520).

**`seed_edit_mflux_child.py`** (not edited): `source = job["source"] if "source" in job else spec["source"]` and
`images = job["sources"] if "sources" in job else [source]` (:94-95), then `image_paths=images`. With
`"sources": []` the child passes `image_paths=[]`.

**`image_critic.py`** (not edited): `JUDGE_WITH_SEED = False` (:36); `edit_with_critic` (:354-); its run log reads
`by_n[n].get("source")` (:461-462); `judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None, ...)`
(:500) never reads `source` while the constant is False; redo jobs are `dict(by_n[n], seed=..., stage_path=...,
output_path=...)` (:559-562), so `sources: []` carries over; the redo memory floor uses `_edit_references`' rule
(:547).

**`movie_ui_seedgen.py`**: `QWEN_RESEARCH` (:47), `QWEN_MODELS` (:54-82; the qwen21 family is `qwen21-q4`,
`qwen21-q8`, `qwen21-bf16`), `DEFAULT_QWEN_MODEL = "qwen21-q4"` (:97), `qwen_selection` (:155-186).

**`movie_ui_lib.py`**: `DEFAULT_FIELDS` (:951-964), `FIELD_FLAGS` (:971-986), `qwen_edit_flags` (:1028-1033),
`build_argv` (:1036-; the seed block :1047-1055, `--shots` :1063-1064), `_rule_seed_edit` 12d (:1150-1164),
`_rule_critic` 12f (:1167-1175), `_rule_extra_refs` 12e (:1190-1215, its seed rule :1211-1212), `parse_help_flags`
(:1374-1382), `supported_map` (:1410-1412), rule 8 (:1640-1657), the 12d-12f calls (:1666-1668), rule 18 (an argv
flag the workspace help lacks is refused, :1696-1701), `job_phases` (:2400-2410), `CRITIC_RE` (:2383).

**`movie_ui_server.py`**: `_fields_body` (:774-791), `edit_availability` (:799-802), `_h_job_create` (:866-878; the
seed-edit 409 probe :871-875). It imports `movie_ui_seedgen` (:34) and no pipeline module.

**`movie_ui_batch.py`** (pinned by `test_cl_t34` at `acf6be3`): `GROUPS` (:34-35), `FIELD_LEVELS` (:39-47),
`COPY_FILES` (:51-56), `merge` (:197-226), `classify` (:240-), `copy_plan` (:447-470).

**The page**
- `static/movie-ui/index.html`: the `c-sq-qwen-box` (:91-106) with `c-critic-box` (:97); the Mode select (:109-113);
  the stills engine select (:114); the Video model label (:115).
- `static/movie-ui/app.js`: `S` (:26), `COMPOSE_PICKER` (:52), `ZIMAGE_SEED_NOTE` (:432-433), `composeEngines`
  (:434-443), `composeEngineUpdate` (:445-464), `composeFields` (:537-580; `out` :544-572, critic :573, ZE13
  :574-578), `updateComposeButtons` (:657-; critic box :683, the seed-edit reason block :684-688,
  `composeExtrasUpdate()` :689), `fillCompose` (:946-; :965-966, critic :970), `setupCompose` (:1005-; the engine
  listener :1011, `COMPOSE_PICKER.listen` :1017), `qwenPicker` (:2056-2249; `p` :2057, `ids` :2130, `first` :2143,
  `parts` :2149).

**Tests**
- `test_mut26`: `tests/test_movie_ui_builder.py` `PIPELINE_FILES` (:225-230), the comment chain (:275-293),
  `BASELINE = "ef99fac..."` (:295). `git diff --stat ef99fac 7ecfef9 -- bin/ltx-movie` is empty.
- `test_cl_t34`: `tests/test_movie_ui_seed_loras.py:403-425`. `git diff --stat acf6be3 7ecfef9 -- movie_ui_batch.py`
  is empty.
- `test_mut3` (`tests/test_movie_ui_builder.py:122-`): `current - old` (:130-133), `len(supported) == 33` (:138).
- The help fixture `tests/fixtures/movie_ui/ltx-movie-help-current.txt` is abridged and hand-kept (the critic
  commit `8f0e273` added its two entries, :61-64); `parse_help_flags` reads only option lines.
- Shots tests: `tests/test_ltx_movie_shots_seed.py` (`movie`, `_FakeShotsQwenEdit` :96-144, `clean_env` :148-162,
  `_write_story` :173-179, `IMAGES`/`STYLE` :51-54, `_ColourQwenEdit` :788-803, `_critic_fakes` :806-815,
  `CRITIC_NEEDS` :746-747); `tests/test_movie_ui_shots_zimage.py` (`LISTEN_LINE` :47, `FAKE_DOM` :51-, review focus 5 :221-240,
  SZ17/SZ18 :272-304).

### 0.4 Deliverables
1. `bin/ltx-movie`: two flags, constants, `_resolve_qwen_stills`, the `_resolve_critic` relaxation, the Phase 2
   Qwen stills path, the Z-Image guard against Qwen stills, the dry-run mirror, the `--critic` help, a docstring
   paragraph.
2. `movie_ui_lib.py`: two fields, one flag entry, `QWEN_STILLS_MODELS`, the argv, V1 rule 8 and 12f amendments and
   the new rule 12h.
3. `movie_ui_server.py`: the 400 selection check and the 409 availability probe.
4. `movie_ui_batch.py`: levels, group, merge, copy list.
5. `static/movie-ui/index.html`, `static/movie-ui/app.js`: the engine option, the Qwen stills picker, its critic
   checkbox.
6. `tests/fixtures/movie_ui/ltx-movie-help-current.txt`: the two option entries.
7. Tests: Section 6.

Untouched: `bin/ltx-story-images`, `qwen_edit.py`, `seed_edit_mflux_child.py`, `image_critic.py`,
`movie_ui_seedgen.py`, `movie_ui_seedfolder.py`, `story_engine.py`, `content_safety.py`, `static/movie-ui/app.css`,
`scripts/deploy/*`, every other `PIPELINE_FILES` member.

### 0.5 Non-goals and future work
- A per-panel engine choice (Deferred D1).
- Qwen text-to-image anywhere else: chained mode's panel 1, characters, locations, top-ups, stills-LoRA test renders
  stay Z-Image (0.8; the characters/locations creation option is a separate future spec, D5).
- `qwen2511-q4` and `qwen2511-bf16` on this path (refused; D4). The diffusers branch of `run_jobs` is therefore never
  reached here.
- Reference pictures on this path: `--extra-ref` stays refused (existing `EXTRA_REFS_NO_EDIT_ERROR`; V1 12e), and
  `--cast-refs-model` is refused with `--qwen-stills-model` (D2 extends cast references instead).
- Z-Image LoRA triggers in the Qwen prompt. `bin/ltx-story-images` inserts character triggers (`cast_text`) only for
  Z-Image; the Qwen prompt is the `Image:` and `Style:` text as story.md has it.
- A batch-editor control for the new fields (forks inherit them from the original's fields, like the seed fields).
- The deploy package: `qwen_edit.py` is loaded by path only with the flag.
- Any change to `job_vlm`, `job_phases`, `ProgressParser`, `vlm_preflight`, `vlm_postflight`.

### 0.6 Success criteria (KPIs)
- **QSK1 Flag off is unchanged.**
  - Without `--qwen-stills-model`, and with no `qwen_stills.json` in the story directory, `bin/ltx-movie` prints the
    same lines, writes the same files and builds the same commands as at `7ecfef9`, and never loads `qwen_edit.py`
    on a no-seed shots run.
  - The movie-ui argv, V1 messages and batch merges are unchanged for fields whose `qwen_stills_model` is None.
  - The intended differences are exactly: `bin/ltx-movie --help` (two flags, the `--critic` help), the `--critic`
    refusal text of `_resolve_critic` and of V1 12f (they now name both Qwen paths), two `DEFAULT_FIELDS` keys, one
    `FIELD_FLAGS` entry, two `FIELD_LEVELS` entries and their group, one `COPY_FILES` name.
- **QSK2 N correct panels at twice the video size.** For a 3-panel story at 704x448: one `run_jobs` call with jobs
  1, 2, 3; each job has `sources == []`, `source is None`, `seed == --image-seed`, prompt
  `== _compose_prompt(Image:, Style:)`; size `(1408, 896)`; skill `QWEN_STILLS_SKILL`; every
  `images/panel_NN.png` is 1408x896 (QST3).
- **QSK3 Reuse, and never across engines.** A rerun with the same inputs makes no Qwen call; a change of any key item
  re-renders exactly the affected panels (QST4). A Z-Image run never keeps a recorded Qwen still, and a Qwen run
  never keeps a still it did not record; both move the other's stills aside, never delete them (QST5).
- **QSK4 Refusals.** qwen2511 models, `--seed-image`, `--cast-refs-model`, `--stills-lora` and a non-shots run are
  refused with the Section 3 texts on the CLI and in V1; character, location and catalog stills LoRAs print
  `QWEN_STILLS_LORA_NOTE` (QST1, QST6, QST8, QST16).
- **QSK5 The critic judges Qwen stills.** With `--critic`, failures are redone with `critic_seed` seeds and zero
  sources, the best attempt is the still, `qwen_stills.json` carries each panel's critic block, and the critic log
  is written under `qwen_stills/critic/` (QST9).
- **QSK6 The suite matches the baseline.** `python3 -m pytest -q -p no:cacheprovider tests/` gives exactly the sorted
  `FAILED` lines of `$S/qs-baseline/full-base-failures.txt` (captured at `7ecfef9` before C1; expected to equal the
  28 lines of `$S/ic-baseline/full-base-failures.txt`) at C2 and at C4. Every changed Python file compiles on
  `/usr/bin/python3` (3.9.6).
- **QSK7** The user reports QSL1-QSL7.

### 0.7 Must-have vs nice-to-have
- **Must:** everything in 0.4 and the tests of Section 6.
- **Nice (not in this spec):** per-panel engines, cast-reference mode on this engine, a step-count control in the UI,
  a UI badge showing which engine made each still in the Stories tab.

### 0.8 Superseded rules and the licence
This spec **supersedes**, for the shots-without-seed cell only, the rule that no image created from text is made by
Qwen:
- `docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md:21` ("No Qwen text-to-image anywhere.") and its
  out-of-scope line `:111` ("Qwen text-to-image anywhere (Z-Image keeps every text-made still, ... and Compose panel
  without a seed).");
- the same rule restated in `2026-11-05-compose-shots-seed-edit-design.md:5` and `:26` (rule 6) and in
  `2026-11-11-shots-zimage-engine-design.md:352` ("[SE] §0.1 rule 6 still holds").

After this spec, the rule reads: "Z-Image makes every image created from text, **except** the panel stills of a
shots movie without a seed image when `--qwen-stills-model` (Compose: Stills engine Qwen-Image-2.1) is chosen."
Every other clause of those specs stays in force.

**Licence.** All three qwen21 models are under the non-commercial Qwen Research License
(`movie_ui_seedgen.py:47`, `QWEN_MODELS` `license`). Stills made on this path inherit it. The CLI help, the Compose
note (2.8.1) and the docstring say so.

---

## 1. Findings (verified this session)

- **F1. Zero references reach mflux as `image_paths=[]` with no code change.** `run_jobs` copies `"sources": []`
  (:594-595) and `"source": null` (:592); the child takes `images = job["sources"]` (:95). `jobs_timeout` weighs
  the job 1 (:471-479); the `max_references` check passes (:539); the multi-reference refusal does not fire (only for
  more than one source). So `qwen_edit.py` and the child are not edited.
- **F2. `source: None` is required, not optional.** `spec_job` reads `job["source"]` unconditionally (:592) and
  `_edit_references` falls back to `[job["source"]]` (:1517-1519). A job without the key raises `KeyError`. Every job
  carries `"source": None`.
- **F3. The diffusers branch cannot run a zero-reference job** (`first = jobs[0]["source"]`, :556, becomes the spec's
  `image`). It serves only `qwen2511-bf16`, which this path refuses (qwen21 only), so it is unreachable.
- **F4. mflux zero-image behaviour, verified only against mflux 0.21.0** at
  `~/mflux/.venv/lib/python3.13/site-packages/mflux/models/qwen21/variants/edit/qwen_image_21_edit.py` (this host):
  - :68 `image_paths = image_paths or []`; :76-78 a reference is required only for mask, `strength < 1`,
    `enhance_prompt` or `verify` (none is passed by the child);
  - :82-84 no source, ratio 1.0, but the child passes explicit `width`/`height`; :87 `validate(width, height, steps,
    0)` needs multiples of 32 (every still edge is a multiple of 128);
  - :126 the layout has only the output shape; :135 `condition_latents = None`; :165 `model_input = latents` (the
    investigator cited :164, which is the `try:` line); :371-377 a text-only prompt is cached.
  - The text template equals the txt2img class's (`prompt_encoder.py:10-14` vs `qwen21_prompt_encoder.py:10-12`, the
    same system prompt and user wrapper), but the tokenizer path (processor vs tokenizer), latent creation and the
    transformer layout differ from `QwenImage21` (`variants/txt2img/qwen_image_21.py:49-`). Equivalence of the two
    classes is **not** verified (QSL1).
  - The child requires mflux **0.24.0** (`MIN_VERSION`, `seed_edit_mflux_child.py:34`) and passes `scheduler`, which
    0.21.0's `generate_image` (:47-67) does not accept, so the installed child venv (`~/mflux-edit`, not on this
    host) runs different code. Zero-image behaviour on 0.24.0 is unverified (QSL1 is the check).
- **F5. A still size is always valid for qwen21.** Both edges of `_still_size` are multiples of 128; every qwen21
  `multiple` is 32 (`movie_ui_seedgen.py:59`, :65, :71). No floor or check is needed **[spec choice]**. The output is still
  passed through `fit_letterbox` to the still size (a no-op resize at equal size), as the seed path does, so the
  file is always exactly `2W x 2H` RGB PNG.
- **F6. Size and cost are unmeasured.** At 1024x576 video the still is 2048x1152 (9216 latent tokens) at 40 steps;
  the memory floors (20/32/56 GiB) were measured for edits near 1 MP. QSL1 and QSL3 measure time and peak memory.
- **F7. Z-Image's existence-only reuse would keep Qwen stills.** `_shots_missing_stills` (:2739-2749) treats an
  existing `images/panel_NN.png` as done. So the Z-Image path must move recorded Qwen stills aside first, exactly as
  ZE6 does for Qwen seed edits (:2713-2736). With no `qwen_stills.json`, nothing changes (QSK1).
- **F8. The seed path already never overwrites foreign stills.** `_phase2_shots_seed` moves every non-reused panel's
  existing still into `<story>/redo/<stamp>-<pid>/images/` (:3061-3077). The Qwen stills path does the same, so a
  Z-Image still is never overwritten.
- **F9. Identity on this path comes from the story text.** Without a seed, `story_engine.seed_omits_identities` is
  False (`story_engine.py:2511-2516`), so every shots `Image:` carries the cast identity sentences. No story change.
- **F10. The CLI flag decision (2.1) keeps V1 12d, 12e and the seed-edit resolver untouched.** Reusing
  `--seed-edit-model` without a seed would flip the meaning of `seed_edit_model` on the presence of `seed_upload`;
  every reader of `args.seed_edit` (`_extra_refs_edit` :1377, `_resolve_seed_context` :1329, `_resolve_critic`
  :1358, `_phase_sequence` :4459) and the batch merge's width/height rule (`movie_ui_batch.py:208-212`, which would
  silently switch a resolution variant to Z-Image) would need amending.
- **F11. Pins and positions that must survive** (at `7ecfef9`):
  - `len(lib.FIELD_FLAGS) == 33`: `tests/test_location_ui.py:267`, `tests/test_movie_ui_extra_refs.py:63`,
    `tests/test_movie_ui_qwen_edit.py:116`, `tests/test_movie_ui_shots_seed.py:157`; `len(supported) == 33`:
    `tests/test_movie_ui_builder.py:138`.
  - `len(lib.DEFAULT_FIELDS) == 34`: `tests/test_movie_ui_extra_refs.py:60`. `(29, 5, 34)`:
    `tests/test_movie_ui_batch.py:79`, `tests/test_movie_ui_qwen_edit.py:352`.
  - `FLAGS`: `tests/test_movie_ui_shots_seed.py:38-43`. `EXPECTED_LEVELS`: `tests/test_movie_ui_batch.py:29-38`.
    `COPY_FILES["render"]`: `tests/test_movie_ui_shots_seed.py:150-151`.
  - Positions: `FIELD_FLAGS[-1]` is `seed_edit` and `[-2:]` is `extra_refs, seed_edit`
    (`tests/test_movie_ui_extra_refs.py:61-62`); `critic` sits right after `extra_refs` in `DEFAULT_FIELDS` and right
    before it in `FIELD_FLAGS` (`tests/test_movie_ui_critic.py:96-99`); `characters` is followed by `locations,
    location_strength` in `FIELD_FLAGS` (`tests/test_location_ui.py:268-269`); `seed_edit_loras` is followed by
    `extra_refs` and `seed_upload` by `seed_edit_model, seed_edit_loras` in `DEFAULT_FIELDS`.
  - Page pins: `function composeEngines(mode, seeded) {` and the SZ15/SZ16 evaluations, `function qwenPicker(prefix,
    asIs) {` (`tests/test_movie_ui_qwen_edit.py:467`), `js.count('$("#c-critic").checked') == 2`
    (`tests/test_movie_ui_critic.py:188`), `LISTEN_LINE` (`tests/test_movie_ui_shots_zimage.py:47`), review focus 5's
    expected table (:234-240), and SZ17/SZ18, which evaluate `composeFields` and `fillCompose` in node with a fake
    page that defines no new globals.
  - Every placement in Section 2 is chosen so that these stay green except the pins listed in 6.3.
- **F12. `NEW_PY` is not extended [spec choice].** The shots Z-Image spec did not extend it (CR15 precedent); the
  seed-outpaint spec appends to `NEW_PY` and QET11's tail, so not appending here removes one conflict point. The new
  test files still avoid `urllib` and `load_module(`, and compile on 3.9 (verified in the Plan).

---

## 2. Design (normative)

### 2.1 The CLI decision (QS1) **[spec choice]**
Two new flags, modelled on `--cast-refs-model` / `--cast-refs-lora`, the sibling no-seed Qwen option:
`--qwen-stills-model ID` and `--qwen-stills-lora ID=SCALE`.

- **Why not `--stills-model`** (the investigator's name): it would sit beside the existing `--stills-lora`, which
  takes Z-Image LoRA **files** (`PATH:STRENGTH`). A `--stills-model-lora ID=SCALE` next to `--stills-lora
  PATH:STRENGTH` invites the wrong flag; the `qwen-stills` prefix says which engine the flags belong to.
- **Why not reuse `--seed-edit-model` / `--seed-edit-lora` with 12d relaxed:** F10. It would change the meaning of
  existing fields and every reader of `args.seed_edit`, and the batch merge's width/height rule would silently drop
  the engine. The new flags need only one new V1 rule (12h), an `elif` in rule 8 and a relaxed 12f; 12d and 12e
  stay byte-identical, and the merge gains one post-loop block (2.10.3).
- **The old refusal** at `bin/ltx-movie:1185-1187` (`Error: --seed-edit-model needs --seed-image`) is unchanged, byte
  for byte: `--seed-edit-model` without a seed is still refused, also with `--shots`. The new flag with a seed is
  refused by `_resolve_qwen_stills` (2.4.1 step 3), pointing at `--seed-edit-model`.
- The movie-ui fields are `qwen_stills_model` (str or None) and `qwen_stills_loras` (list of `{id, scale}` or
  None); the `FIELD_FLAGS` key is `qwen_stills`; the UI's `supported.qwen_stills` follows from it.

### 2.2 `bin/ltx-movie`: constants (QS2)
Insert right after `SHOTS_ZIMAGE_PLAN_WARNING`'s last line (:186):

```python
# Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QS2): with --shots and no --seed-image,
# --qwen-stills-model renders every panel's still with Qwen-Image-2.1 from its Image: and Style: text alone.
QWEN_STILLS_MODELS = ("qwen21-q4", "qwen21-q8", "qwen21-bf16")
QWEN_STILLS_SKILL = "ltx_movie_qwen_stills"
QWEN_STILLS_SCHEMA = "ltx-movie.qwen-stills.v1"
QWEN_STILLS_LORA_NOTE = ("note: Z-Image stills LoRAs (character, location and catalog stills LoRAs) do not apply "
                         "to Qwen stills; every panel's still is made from its Image: text without them")
QWEN_STILLS_MOVE_WHY = "(a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)"
```

### 2.3 `bin/ltx-movie`: the flags and helps (QS3)
1. Insert right after the `--cast-refs-lora` argument (:565-568):

   ```python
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
   ```
2. The `--critic` help (:457-460) becomes exactly:
   `"with --shots and either --seed-image with a Qwen --seed-edit-model ID or --qwen-stills-model ID: the local VLM "`
   `"(bin/story-server mlx-vision) judges every panel's Qwen still for broken bodies between Qwen batches and redoes "`
   `"the failures with new seeds; the best attempt is kept and flagged when none passes. See "`
   `"docs/superpowers/specs/2026-11-27-image-critic-design.md."`
3. **Module docstring**: insert one paragraph after the Cast references paragraph (:140-144), before `"""` (:145),
   with one blank line before it:

   ```
   Qwen stills (docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md): in shots mode without --seed-image,
   --qwen-stills-model ID (a Qwen-Image-2.1 model) renders every panel's still instead of Z-Image, text to image with no
   reference picture, from its own Image: and Style: text, in one Qwen child at twice the video size; screened,
   recorded in qwen_stills.json and reused on a rerun when nothing changed. Z-Image stills LoRAs do not apply, and a
   Z-Image run moves recorded Qwen stills aside before it renders. --critic works on these stills too.
   Qwen-Image-2.1 is under the non-commercial Qwen Research License.
   ```

### 2.4 `bin/ltx-movie`: the resolvers (QS4)

#### 2.4.1 `_resolve_qwen_stills(args)`
Placed right after `_resolve_cast_refs` (before `def _resolve_seed_context`, :1306). Docstring:
`"""--qwen-stills-model/--qwen-stills-lora (Qwen stills spec 2.4.1): sets args.qwen_stills to None (off) or`
`{"qwen_model": ID, "loras": [{"id", "scale"}]}. Returns 0, or 2 after one Error: line. A dry run and --story-only`
`read no weights."""`

In order (each `Error:` goes to stderr, then `return 2`):
1. `model, loras = args.qwen_stills_model, args.qwen_stills_loras`; `args.qwen_stills = None`.
2. `model is None`: if `loras is not None`: `Error: --qwen-stills-lora needs --qwen-stills-model`. Else `return 0`.
3. `not args.shots`: `Error: --qwen-stills-model needs --shots: it renders the shots stills (chained mode keeps
   Z-Image for panel 1)`.
4. `getattr(args, "seed_image", None)`: `Error: --qwen-stills-model cannot be combined with --seed-image: with a seed
   image --seed-edit-model chooses the stills engine (a Qwen edit of the seed, or as-is for Z-Image)`.
5. `getattr(args, "cast_refs_model", None) is not None`: `Error: --qwen-stills-model cannot be combined with
   --cast-refs-model: both choose the Qwen picture of the same shots stills`.
6. `getattr(args, "stills_lora_path_specs", None)`: `Error: --stills-lora cannot be combined with
   --qwen-stills-model: Z-Image stills LoRAs do not apply to Qwen stills`.
7. `os.path.join(WS, "qwen_edit.py")` missing: `Error: --qwen-stills-model needs <path>, which this workspace does not
   have`.
8. `qe = _qwen_edit()`. `model not in qe.MODEL_IDS`: `Error: --qwen-stills-model must be one of qwen21-q4,
   qwen21-q8, qwen21-bf16` (the text is `", ".join(QWEN_STILLS_MODELS)`).
9. `model not in QWEN_STILLS_MODELS`: `Error: --qwen-stills-model <model> is refused: Qwen-Image-Edit-2511 only edits
   a picture it is given and cannot make a still from text alone; choose qwen21-q4, qwen21-q8 or qwen21-bf16`.
10. `model_id, clean = qe.cli_selection(model, loras, "--qwen-stills-model", "--qwen-stills-lora")`; on
    `qe.SelectionError as e`: `Error: <e>`.
11. `not args.dry_run and not args.story_only`: `problem = qe.selection_problem(model_id, clean)`; when set:
    `Error: --qwen-stills-model <model_id>: <problem>`.
12. `args.qwen_stills = {"qwen_model": model_id, "loras": clean}`; `return 0`.

In `main`, right after the `_resolve_cast_refs` block (:4546-4548), add `rc = _resolve_qwen_stills(args)`, then
`if rc:` / `return rc`. It therefore runs after `_resolve_shots` (a seeded `--shots` without `--seed-edit-model` is
refused there first) and before `_resolve_critic` and `_resolve_extra_refs`. `_resolve_extra_refs` is unchanged: with
`args.qwen_stills` set and no edit, `_extra_refs_edit` returns None and `--extra-ref` is refused with the existing
`EXTRA_REFS_NO_EDIT_ERROR`.

#### 2.4.2 `_resolve_critic` (12f's CLI twin)
The condition and message at :1358-1361 become:

```python
    if not (args.shots and ((getattr(args, "seed_image", None) and getattr(args, "seed_edit", None))
                            or getattr(args, "qwen_stills", None))):
        print("Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with "
              "--qwen-stills-model ID: the image critic judges Qwen stills only", file=sys.stderr)
        return 2
```

Nothing else in `_resolve_critic` changes (the `--seed-context` refusal before it still applies; it can only be set
with a seed).

### 2.5 `bin/ltx-movie`: Phase 2 (QS5-QS8)

#### 2.5.1 `_shots_seed_prompts` gains a prefix parameter
`def _shots_seed_prompts(story_md):` (:2948) becomes `def _shots_seed_prompts(story_md, prefix=SHOTS_SEED_EDIT_PREFIX):`,
and `SHOTS_SEED_EDIT_PREFIX + images._compose_prompt(...)` (:2958) becomes `prefix + images._compose_prompt(...)`.
The docstring's first sentence gains `(or prefix; "" for the Qwen stills, Qwen stills spec 2.5.1)` after
`SHOTS_SEED_EDIT_PREFIX`. Every existing caller passes one argument, so its prompts are unchanged.

#### 2.5.2 Paths and the recorded stills (new; placed right after `_shots_seed_lora_note`, :3024-3032)

```python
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
```

#### 2.5.3 The plan (new; right after `_qwen_stills_move_aside`)

```python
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
```

- The key items are exactly `qwen_model`, `loras`, `steps`, `scheduler` (from `qe.settings`), `prompt`, `seed`,
  `width`, `height` (the approved key). The prompt is the untriggered text; `run_jobs` adds LoRA triggers itself.
- **Seed per panel [spec choice]:** every panel uses `--image-seed`, as the seed path does (:3128), not Z-Image's
  `base + index` (`_panel_seed`, `bin/ltx-story-images:224-`). Different prompts give different pictures; the same
  noise keeps palette and composition related across shots. A redo with new pictures needs a new `--image-seed`.

#### 2.5.4 `_phase2_qwen_stills(args)` (new; right after `_qwen_stills_plan`)
Docstring: `"""Phase 2 in shots mode with --qwen-stills-model (Qwen stills spec 2.5.4): every panel's still is a`
`Qwen-Image-2.1 picture made from its own Image: (and Style:) text with no reference picture, in one`
`qwen_edit.run_jobs batch, screened with content safety, written to images/panel_NN.png at the still size and`
`recorded per panel in qwen_stills.json. Recorded stills of the same prompt, seed, size and settings are reused;`
`every other panel's existing still is moved aside first. Returns 0 or 1; a blocked or failed panel fails the phase`
`after the batch, with no fallback to Z-Image."""`

The body mirrors `_phase2_shots_seed` (:3035-3167) with these exact differences:
1. Setup: `qe = _qwen_edit()`, `paths`, `files = _qwen_stills_paths(paths["story_dir"])`,
   `model_id, loras = args.qwen_stills["qwen_model"], args.qwen_stills["loras"]`, `label = qe.label(model_id)`,
   `error, plan = _qwen_stills_plan(args, qe)`; on error `Error: <error>` to stderr, `return 1`.
2. `if _shots_seed_lora_note(args): print(QWEN_STILLS_LORA_NOTE)`.
3. `entries, todo, total = plan["entries"], plan["todo"], len(plan["prompts"])`. With reuse:
   `qwen stills: reusing the stills of panels <list> (recorded Qwen stills of the same prompt, seed, size and
   settings)`. Without todo: `qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed,
   size and settings; nothing to render`, `return 0`.
4. Make `images_dir` and `files["work"]`; the archive as :3063-3064. For each `n` in todo: an existing still is moved
   aside with `qwen stills: moved <still> -> <moved> (not a recorded Qwen still of this prompt, seed, size and
   settings)`; `panel_NN.png` and `panel_NN.pending.png` in `files["work"]` are removed; `entries.pop(n, None)`.
   Then `_write_shots_seed_record(files["record"], entries, total, QWEN_STILLS_SCHEMA)`.
5. `fit = _image_fit()`; `width, height = plan["size"]`; `prompts = dict(plan["prompts"])`. No original copy is
   written (there is no source).
6. Print `qwen stills: <qe.generator_text(model_id, loras)>; <W>x<H>, text to image with no reference picture; seed
   <image_seed>; panels <todo list> of <total>, each from its own Image: text`.
7. `record_entry(n, status, seconds, error_text)` returns, keys in this order:
   `{"n", "status", "created", "label", "prompt", "seed", "width", "height", "qwen_model", "loras", "steps",
   "scheduler", "output": "qwen_stills/panel_%02d.png" % n if ok else None, "still": "images/panel_%02d.png" % n if
   ok else None, "still_sha256": <sha of the still> if ok else None, "seconds", "error"}`, the key values from
   `plan["keys"][n]`.
8. `on_result(result)`: ok → `fit.fit_letterbox(fit.load_oriented_rgb(result["output_path"]), width, height)` saved to
   `still + ".tmp"` as PNG, `os.replace` onto the still, print `panel <n> -> <still> (Qwen-Image-2.1 still, <s>s)`
   with `%.1f`; otherwise print `panel <n> BLOCKED: the content screen blocked the Qwen still`. Then the entry and
   the record write.
9. `on_verdict(n, block)` as :3114-3116 with the new record and schema. `on_best(n, output_path)` as :3118-3124
   (fit to `width, height`) with the line `panel <n> -> <still> (critic: a better attempt of the Qwen still)`.
10. The jobs, in todo order:
    `{"n": n, "seed": args.image_seed, "prompt": prompts[n], "source": None, "sources": [], "stage_path":
    <work>/panel_NN.pending.png, "output_path": <work>/panel_NN.png}`. No `_extra_refs_job`, no `_extra_refs_note`.
11. In `try:` `qe.wait_for_memory(qe.memory_floor(model_id, 0), label, tag="ltx-movie")`; then, when
    `getattr(args, "critic", False)`: `ic = _image_critic()`, `rounds` as :3135, and
    `ic.edit_with_critic(qe, model_id, loras, jobs, width, height, QWEN_STILLS_SKILL, files["work"], rounds=rounds,
    total=total, on_result=on_result, on_verdict=on_verdict, on_best=on_best, noun="panel", tag="ltx-movie")`; else
    `qe.run_jobs(model_id, loras, jobs, width, height, QWEN_STILLS_SKILL, files["work"], on_result=on_result,
    noun="panel")`. `except qe.Unavailable as e: results, failure = None, str(e)`.
12. The tail as :3145-3167 with `QWEN_STILLS_SCHEMA` and these texts:
    - `Error: the Qwen stills failed: <failure> (kept: <list or none>; rendered on the next run: <list>)`;
    - `Error: the content screen blocked the Qwen still (<label>) for panels <list> of story <id>; the movie stops
      here rather than use an unscreened still or switch to Z-Image. Change those panels' Image: lines in
      <story.md>, then rerun: every other panel's recorded still is reused`;
    - success: `qwen stills: <k> panel stills written`.

#### 2.5.5 The dispatch in `phase2_stills`
Right after the seeded dispatch (after `return _phase2_shots_seed(args)`, :2615) and before `still_w, still_h =
_still_size(args)` (:2616), insert:

```python
    if getattr(args, "shots", False) and getattr(args, "qwen_stills", None):
        return _phase2_qwen_stills(args)      # Qwen stills QS5: every still is a Qwen-Image-2.1 text-to-image render
```

`_phase_sequence` is unchanged: no new phase. `_catalog_stills_flags` is not called on this path (the catalog stills
LoRA does not apply); `_shots_seed_lora_note` reads the catalog plan only for the note.

#### 2.5.6 The Z-Image guard (QS7)
1. `_shots_missing_stills` (:2739-2749): after `qwen = _shots_qwen_stills(args) if zimage else {}` add
   `text = _qwen_stills_recorded(args)`, and the comprehension's condition becomes
   `i in redo or i in qwen or i in text or (zimage and i == 1) or not os.path.exists(...)`. The docstring gains:
   ` Also every panel whose still is a recorded Qwen-Image-2.1 still (qwen_stills.json, Qwen stills spec 2.5.6).`
2. `_phase2_shots`: right after the ZE6 lines (:2769-2770) add
   `    _qwen_stills_move_aside(args)          # Qwen stills QS7: recorded Qwen-Image-2.1 stills moved aside`.
   It runs for plain shots, the shots Z-Image seed path and the cast-reference path (which calls `_phase2_shots`).
3. Without `qwen_stills.json`, `_qwen_stills_recorded` returns `{}` and nothing is printed or moved (QSK1).
4. A recorded Qwen still whose bytes changed (sha mismatch) is not a Qwen still any more and is left to Z-Image's
   existence rule, the ZE6 semantics.

#### 2.5.7 The dry run (QS8)
1. `_print_dry_run_plan`: between the seeded Phase 2 block (ends :4356) and `elif args.no_stills:` (:4357), insert:

   ```python
       elif getattr(args, "shots", False) and getattr(args, "qwen_stills", None):
           print("--- Phase 2: stills ---")
           _print_qwen_stills_plan(args)
           print()
   ```
2. `_print_shots_stills_plan` (:4102): its first body line becomes
   `    _qwen_stills_move_aside(args, dry_run=True)   # Qwen stills QS7`, before `story_md = ...`, so both the plain
   shots and the cast-reference dry runs print the moves.
3. New `_print_qwen_stills_plan(args)`, right after `_print_shots_seed_plan` (:4126-4150):

   ```python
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
   ```

### 2.6 Records (QS6)
- `<story>/qwen_stills.json`: `{"schema": "ltx-movie.qwen-stills.v1", "updated": <UTC>, "panels": [entry, ...]}`,
  written atomically by `_write_shots_seed_record` in panel order. The entry is 2.5.4 step 7, plus `"critic":
  <block>` (image critic spec 2.4.4) when the critic ran. Compared with `seed_edits.json` it has no `source`,
  `source_sha256`, `original`, `still_width`, `still_height` or `extras` (the still size is `width`/`height`).
- `<story>/qwen_stills/`: the full-size outputs `panel_NN.png`, the transient `panel_NN.pending.png`, `mflux_spec.json`,
  and with `--critic` the `critic/` attempts and `critic/critic-log.jsonl` (PR #36).
- `seed_edits.json`, `seed_context_edits.json` and `cast_ref_edits.json` are never read or written on this path.

### 2.7 `movie_ui_lib.py` (QS9)
1. `DEFAULT_FIELDS`: insert the line `    "qwen_stills_model": None, "qwen_stills_loras": None,` right after
   `    "video_loras": [], "stills_loras": [],` (:962).
2. `FIELD_FLAGS`: insert the line `    ("qwen_stills", ("--qwen-stills-model", "--qwen-stills-lora")),` right after
   `    ("video_loras", ("--lora",)), ("stills_loras", ("--stills-lora",)),` (:977).
3. `build_argv`: the `--shots` lines (:1063-1064) become:

   ```python
       if fields["mode"] == "shots":
           argv.append("--shots")
           if fields.get("qwen_stills_model") is not None and not fields["seed_upload"]:   # Qwen stills spec 2.7
               argv += qwen_edit_flags("--qwen-stills-model", "--qwen-stills-lora", fields["qwen_stills_model"],
                                       fields.get("qwen_stills_loras"))
               if fields.get("critic") is True:
                   argv.append("--critic")
   ```
   The `not fields["seed_upload"]` guard keeps `batch.classify`'s mixed probe dicts sane. The seed block's `--critic`
   (:1054-1055) is unchanged, so a run never gets `--critic` twice.
4. New, right after `_rule_seed_edit` (ends :1164) and before `_rule_critic`:

   ```python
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
   ```
5. **The V1 amendments, precisely:**
   - **Rule 8** (:1640-1657): after the `elif seed is not None and mode == "shots":` block (its last line :1657) add
     one branch to the same chain:

     ```python
         elif seed is None and mode == "shots" and fields.get("qwen_stills_model") is not None:
             # Qwen stills spec 2.7: Z-Image stills LoRAs do not apply to Qwen-Image-2.1 stills.
             if isinstance(fields.get("stills_loras"), list) and fields["stills_loras"]:
                 errors.append("stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 "
                               "picture made from its Image: text")
     ```
   - **Rule 12d** (`_rule_seed_edit`): **unchanged.** A seed edit model still needs a seed image; the Qwen stills have
     their own fields, so the no-seed refusal (`"a seed edit model needs a seed image"`, :1160-1161) stays.
   - **Rule 12e** (`_rule_extra_refs`): **unchanged.** Its rule at :1211-1212 (`"extra references need a seed image and
     a Qwen seed edit model (not as-is)"`) already refuses extra references on this path.
   - **Rule 12f** (`_rule_critic`, :1172-1174) becomes:

     ```python
         if critic and not ((fields.get("mode") == "shots" and fields.get("seed_upload") is not None
                             and fields.get("seed_edit_model") not in (None, "as-is"))
                            or (fields.get("mode") == "shots" and fields.get("seed_upload") is None
                                and fields.get("qwen_stills_model") is not None)):
             return ["the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode "
                     "with a Qwen stills model"]
     ```
     The docstring becomes `"""V1 rule 12f (image critic spec 2.10, Qwen stills spec 2.7): critic is a bool, and`
     `true only on a shots run whose stills are Qwen pictures."""`.
   - **Rule 12h** (new): add `    errors += _rule_qwen_stills(fields)                                     # 12h`
     right after the 12f line (:1668). (12g is taken by the seed-outpaint spec, whichever lands first.)
6. `job_vlm`, `job_phases`, `CRITIC_RE`, the parser and `seed_edit_argv` are unchanged.

### 2.8 The page (QS10)

#### 2.8.1 `index.html`
Right after the stills engine line (:114), insert:

```html
    <div id="c-st-qwen-box" class="wide" hidden>
      <label>Every panel's still with <select id="c-st-qwen-model"></select></label>
      <span id="c-st-steps" class="muted"></span>
      <div id="c-st-loras" class="se-loras"></div>
      <p id="c-st-qwen-note" class="muted"></p>
      <p id="c-st-note" class="muted">Text to image: each panel's still is made by Qwen-Image-2.1 from that panel's own Image: text (and the story's Style: text) alone, at twice the video size, with no reference picture. Z-Image is not used: stills LoRAs, and the stills LoRAs of characters and locations, do not apply; a character's look comes only from the description in every Image: line. Qwen-Image-2.1 is under the non-commercial Qwen Research License.</p>
      <label id="c-st-critic-box" hidden><input id="c-st-critic" type="checkbox"> Image critic: the local VLM checks every panel's still for broken bodies (extra, missing or fused limbs, warped faces or hands) and renders the failures again with new seeds, up to 2 more times; the best attempt is kept, and flagged when none passes. Each round adds a VLM start.</label>
      <span id="c-st-reason" class="muted"></span>
    </div>
```

It carries no `data-field` (`loadOptions` would show it, `app.js:317-320`). `qwenPicker`'s `render` appends its custom
LoRA form to `#c-st-qwen-box` (`app.js:2125`), as it does for the other pickers.

#### 2.8.2 `app.js`
1. **State** (:26): `seedOrigin: null, composeEngine: "qwen", ` becomes
   `seedOrigin: null, composeEngine: "qwen", composeStillsEngine: "zimage", ` (the SZ14 substring survives).
2. **The picker** (after :52): add
   `  const STILLS_PICKER = qwenPicker("c-st", false);` and on the next line
   `  STILLS_PICKER.family = "qwen21";   // Qwen stills spec 2.8: only Qwen-Image-2.1 makes a still from text`.
3. **`qwenPicker`'s family filter** (the signature line stays, F11):
   - :2057 `const p = {state: null, key: "", wanted: null};` becomes
     `const p = {state: null, key: "", wanted: null, family: null};`
   - In `p.render`, right after `const state = p.state;` add
     `      const listed = registry.models.filter(function (m) { return !p.family || m.family === p.family; });`
   - :2130, :2143 and :2149: `registry.models` becomes `listed` (three occurrences, in `ids`, `first` and `parts`).
   - `fresh` keeps `registry.default_model` (`qwen21-q4`, family qwen21; QST20 pins it).
   - With `family` null (the six existing pickers) `listed` equals `registry.models`, so they are unchanged.
4. **Constants**, right after `ZIMAGE_SEED_NOTE` (:432-433):

   ```js
     // Qwen stills spec 2.8: the Qwen-Image-2.1 engine of a shots movie without a seed image.
     const QWEN_STILLS_OPTION = ["qwen", "Qwen-Image-2.1: every panel's still from its Image: text alone"];
     const QWEN_STILLS_NOTE = "Every panel's still is a Qwen-Image-2.1 picture made from its own Image: text, with no " +
       "reference picture; Z-Image and its stills LoRAs are not used. Pick the model and LoRAs below.";
   ```
5. **`composeEngines` is unchanged** (SZ15/SZ16 evaluate it). **`composeEngineUpdate`** (:445-464):
   - `const options = composeEngines(mode, seeded);` (:447) becomes:

     ```js
         const supported = (S.options && S.options.supported) || {};
         // Qwen stills spec 2.8: a shots movie without a seed may render its stills with Qwen-Image-2.1.
         const options = composeEngines(mode, seeded).concat(mode === "shots" && !seeded && supported.qwen_stills === true
           ? [QWEN_STILLS_OPTION] : []);
     ```
     **[spec choice]** `=== true`, not `!== false`: the option appears only once the workspace's `bin/ltx-movie` is
     known to have the flag (otherwise V1 rule 18 refuses the argv). It also keeps review focus 5's table unchanged.
   - :459-462 become:

     ```js
         const zimageSeed = mode === "shots" && seeded && S.composeEngine === "zimage";
         const qwenStills = mode === "shots" && !seeded && S.composeStillsEngine === "qwen" && values.indexOf("qwen") >= 0;
         select.value = zimageSeed ? "zimage" : qwenStills ? "qwen" : values[0];
         select.disabled = options.length === 1;
         $("#c-engine-note").textContent = zimageSeed ? ZIMAGE_SEED_NOTE : qwenStills ? QWEN_STILLS_NOTE : "";
     ```
6. **`composeFields`**: between the closing `    };` of `out` (:572) and the critic line (:573), insert:

   ```js
       // Qwen stills spec 2.8: a shots movie without a seed sends the Qwen-Image-2.1 selection when that engine is chosen.
       const qwenStills = out.mode === "shots" && !out.seed_upload && !byFolder && S.composeStillsEngine === "qwen"
         && supported.qwen_stills === true ? STILLS_PICKER.selection() : null;
       out.qwen_stills_model = qwenStills ? qwenStills.model : null;
       out.qwen_stills_loras = qwenStills ? qwenStills.loras : null;
   ```
   and right after the critic line (:573) insert
   `    if (qwenStills) { out.critic = supported.critic !== false && $("#c-st-critic").checked; }   // Qwen stills spec 2.8`.
   The `&&` chain short-circuits before `STILLS_PICKER` in SZ17's fake page (its seed radio is checked).
7. **`updateComposeButtons`**: between the seed-edit reason block's closing `    }` (:688) and
   `    composeExtrasUpdate();` (:689), insert:

   ```js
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
   ```
8. **`fillCompose`**: right after `COMPOSE_PICKER.select(f.seed_edit_model || "as-is", f.seed_edit_loras || []);`
   (:966) insert:

   ```js
       S.composeStillsEngine = f.mode === "shots" && !f.seed_upload && f.qwen_stills_model ? "qwen" : "zimage";   // Qwen stills spec 2.8
       if (f.qwen_stills_model) { STILLS_PICKER.select(f.qwen_stills_model, f.qwen_stills_loras || []); }
       $("#c-st-critic").checked = f.critic === true;
   ```
9. **`setupCompose`**: the engine listener (:1011) becomes:

   ```js
       $("#c-engine").addEventListener("change", function () {
         // Qwen stills spec 2.8: the choice of a shots movie without a seed is kept apart from the seeded one.
         const seeded = ($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked;
         if ($("#c-mode").value === "shots" && !seeded) { S.composeStillsEngine = $("#c-engine").value; }
         else { S.composeEngine = $("#c-engine").value; }
       });
   ```
   and right after `COMPOSE_PICKER.listen(...)` (:1017) add
   `    STILLS_PICKER.listen(function () { updateComposeButtons(); preview(); });`.
10. No new `innerHTML`, `style=`, inline handler, `confirm(`, `alert(`, `eval(` or URL. `app.css` is unchanged.

### 2.9 `movie_ui_server.py` (QS11)
1. `_fields_body`: right before its final `return fields` (:791) add:

   ```python
       if fields["qwen_stills_model"] is not None:
           # Qwen stills spec 2.9: a named registry selection is checked and stored cleaned (400 otherwise).
           model_id, loras, error = seedgen.qwen_selection(fields["qwen_stills_model"], fields["qwen_stills_loras"],
                                                           "qwen_stills_model", "qwen_stills_loras")
           if error is not None:
               raise ApiError(400, error)
           fields["qwen_stills_model"], fields["qwen_stills_loras"] = model_id, loras
   ```
   A known qwen2511 ID passes this shape check and is refused by V1 12h (a 409 with the checks).
2. `_h_job_create`: right after the seed-edit probe block (:871-875) add:

   ```python
       if fields["action"] in ("movie", "redo") and fields["qwen_stills_model"] is not None:
           text = edit_availability(fields["ws"], fields["qwen_stills_model"], fields["qwen_stills_loras"])
           if text is not None:
               raise ApiError(409, text)
   ```
   `edit_availability` runs `bin/seed-edit --probe` as a subprocess (through `lib.seed_edit_check`); the server
   imports no pipeline module and never names `qwen_edit` or `image_critic`.
3. `_h_seed_folder` is unchanged: a seed folder always has seeds, so V1 12h refuses every row of a folder request that
   names a Qwen stills model (the page never sends it in folder mode).

### 2.10 `movie_ui_batch.py` (QS12)
1. `GROUPS` (:35): the second tuple gains `"qwen_stills_model", "qwen_stills_loras"` at its end. Their argv depends
   on `seed_upload`, and `critic`'s argv depends on them.
2. `FIELD_LEVELS`: insert the line `    "qwen_stills_model": "stills", "qwen_stills_loras": "stills",` right before
   `    "width": "stills", "height": "stills", ...` (:42). A new engine or LoRA re-renders the stills on the same story.
3. `merge` (:197-226): right after `        fork["critic"] = False              # rule 12f: the critic is for shots mode
   only` (:224) and before `fork["narrative"], warnings = ...` (:225), insert:

   ```python
       # Qwen stills spec 2.10: Qwen-Image-2.1 stills need shots mode and no seed (rule 12h); a resolution variant of a
       # Qwen stills run keeps its critic, which the width/height rule above cleared for the seed edit.
       if fork["mode"] != "shots" or fork["seed_upload"] is not None:
           fork["qwen_stills_model"] = fork["qwen_stills_loras"] = None
       elif (fork["qwen_stills_model"] is not None and orig["seed_upload"] is None
             and "critic" not in variant["settings"]):
           fork["critic"] = orig["critic"]
   ```
   It runs after the loop, so the result does not depend on the order of the variant's keys. With
   `qwen_stills_model` None in the original and the variant, every merge equals today's.
4. `COPY_FILES["render"]` (:52-53): insert `"qwen_stills.json"` **right after** `"seed_edits.json"` (not at the end, so
   the seed-outpaint `[-2:]` pin holds in either landing order) **[spec choice]**. `"stills"` and `"replan"` are
   unchanged: those levels re-render the stills, so a copied record could never be reused.

### 2.11 What each surface does, end to end
- **CLI:** `bin/ltx-movie "<narrative>" --story-id s --shots --qwen-stills-model qwen21-q4 --qwen-stills-lora
  uncensored=1.0 [--critic] --no-review`. Phase 1 writes a shots story (identities in every `Image:`), Phase 1b
  releases the story server, Phase 2 is one Qwen child, Phases 3-4 are unchanged.
- **Compose:** Mode shots, Resolution Size (no seed), Stills engine "Qwen-Image-2.1" → the picker (q4, q8, bf16 and
  their LoRAs), the note, the Critic checkbox; the preview command carries `--shots --qwen-stills-model ...`.
- **Batch:** a fork inherits the fields; a resolution variant re-renders with Qwen at the new size and keeps the
  critic; a mode variant or a seed variant drops the Qwen stills; a render variant copies the stills and
  `qwen_stills.json`, so its Phase 2 reuses every still.

---

## 3. Exact messages

| Where | Text |
|---|---|
| `_resolve_qwen_stills` | `Error: --qwen-stills-lora needs --qwen-stills-model` · `Error: --qwen-stills-model needs --shots: it renders the shots stills (chained mode keeps Z-Image for panel 1)` · `Error: --qwen-stills-model cannot be combined with --seed-image: with a seed image --seed-edit-model chooses the stills engine (a Qwen edit of the seed, or as-is for Z-Image)` · `Error: --qwen-stills-model cannot be combined with --cast-refs-model: both choose the Qwen picture of the same shots stills` · `Error: --stills-lora cannot be combined with --qwen-stills-model: Z-Image stills LoRAs do not apply to Qwen stills` · `Error: --qwen-stills-model needs <path>, which this workspace does not have` · `Error: --qwen-stills-model must be one of qwen21-q4, qwen21-q8, qwen21-bf16` · `Error: --qwen-stills-model <id> is refused: Qwen-Image-Edit-2511 only edits a picture it is given and cannot make a still from text alone; choose qwen21-q4, qwen21-q8 or qwen21-bf16` · `Error: <SelectionError>` (e.g. `--qwen-stills-lora uncensored scale must be a number above 0 and at most 2`) · `Error: --qwen-stills-model <id>: <selection problem>` |
| `_resolve_critic` | `Error: --critic needs --shots with --seed-image and a Qwen --seed-edit-model ID, or --shots with --qwen-stills-model ID: the image critic judges Qwen stills only` |
| Phase 2 stdout | `QWEN_STILLS_LORA_NOTE` · `qwen stills: reusing the stills of panels <list> (recorded Qwen stills of the same prompt, seed, size and settings)` · `qwen stills: every panel's still is a recorded Qwen still of the same prompt, seed, size and settings; nothing to render` · `qwen stills: moved <a> -> <b> (not a recorded Qwen still of this prompt, seed, size and settings)` · `qwen stills: <generator>; <W>x<H>, text to image with no reference picture; seed <n>; panels <list> of <N>, each from its own Image: text` · `panel <n> -> <still> (Qwen-Image-2.1 still, <s>s)` · `panel <n> BLOCKED: the content screen blocked the Qwen still` · `panel <n> -> <still> (critic: a better attempt of the Qwen still)` · `qwen stills: <k> panel stills written` · the image critic's lines (unchanged) |
| Phase 2 stderr | `Error: <story.md> has no panels to render` · `Error: panel <n> of <story.md> has no Image: description to render a Qwen still from` · `Error: the Qwen stills failed: <failure> (kept: <list or none>; rendered on the next run: <list>)` · `Error: the content screen blocked the Qwen still (<label>) for panels <list> of story <id>; the movie stops here rather than use an unscreened still or switch to Z-Image. Change those panels' Image: lines in <story.md>, then rerun: every other panel's recorded still is reused` |
| Z-Image guard | `stills: moved <a> -> <b> (a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)` · dry run `Would move <a> -> <b> (a Qwen-Image-2.1 still; the Z-Image engine renders this panel again)` |
| Dry run | the 2.5.7 paragraph · `Panels: decided at Phase 2, from story.md after Phase 1` · `Panels: Phase 2 would stop: <error>` · `Panels to render: <list or none>; reused: <list or none>` |
| V1 | 8: `stills LoRAs do not apply to Qwen stills: every panel's still is a Qwen-Image-2.1 picture made from its Image: text` · 12f: `the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode with a Qwen stills model` · 12h: `qwen stills model must be a Qwen model ID` · `qwen stills model must be qwen21-q4, qwen21-q8 or qwen21-bf16: Qwen-Image-Edit-2511 cannot make a still from text alone` · `qwen stills LoRAs must be a list of at most 4 {id, scale} items` · `qwen stills LoRAs need a qwen stills model` · `a qwen stills model needs shots mode` · `a qwen stills model cannot be combined with a seed image: with a seed, the seed edit model chooses the stills engine` |
| Server | 400 `unknown qwen_stills_model <x>` · `qwen_stills_loras must be a list of {id, scale}` · `unknown LoRA <id>` · `LoRA <id> is listed twice` · `LoRA <id> is for <family>, not <label>` (all from `seedgen.qwen_selection`) · 409 the `edit_availability` text |

---

## 4. Error handling

| Failure | Outcome |
|---|---|
| A refused option combination (Section 3) | Exit 2 before the lockfile and any phase. |
| The model or a LoRA is not installed, or the host is below the floor | Exit 2 at the resolver (not in a dry run or `--story-only`); in the movie-ui, a 409 before the job is queued. |
| Available memory below the floor after 600 s | `run_jobs` is not called; every todo panel is recorded `failed` with the `Unavailable` text; Phase 2 exits 1; a rerun reuses every recorded still. |
| The child fails, times out or exits 0 without finishing | The finished panels are kept and recorded `ok`; the rest are `failed`; the failure line; exit 1. |
| A panel is blocked by the content screen | Recorded `blocked`; no still; the blocked line; exit 1 after the batch. Never a Z-Image fallback. |
| A panel has no `Image:` text | Exit 1 before any Qwen work, with the plan error. |
| `--critic`: VLM down, unparseable, exhausted | The image critic's own rules (image critic spec Section 4): kept, `unjudged` or `flagged`; the run continues. |
| Interrupt or SIGTERM during the batch | `run_jobs` kills its child; finished panels are recorded; a rerun reuses them. With `--critic`, `edit_with_critic`'s cleanup applies. |
| A Z-Image run on a story with recorded Qwen stills | Those stills are moved aside (never deleted) and rendered again by Z-Image. |
| A Qwen run on a story with Z-Image or seed-edit stills | Every non-reused panel's still is moved aside, then rendered by Qwen. |

---

## 5. The memory and VLM rule
1. `job_vlm` is unchanged. A movie job without `story.md` is `"required"` (the VLM writes the story) and Phase 1b
   (`phase_release_story_server`, on by default) stops the story server before Phase 2; a movie job with `story.md`
   is `"forbidden"`. So the Qwen child normally starts with the 27B VLM stopped.
2. `qe.wait_for_memory(qe.memory_floor(model_id, 0), ...)` waits up to 600 s for 20, 32 or 56 GiB available (q4, q8,
   bf16). The floors were measured for edits near 1 MP; a 2048x1152 text-to-image still is unmeasured (F6; QSL3).
3. With `--critic`, `edit_with_critic` starts and stops the VLM only between Qwen batches, as on the seed path; Qwen
   and the VLM are never resident together.
4. With `--no-story-server-stop-after-story`, the VLM may still serve during Phase 2; the memory wait is then the only
   guard, as on the seed path.

---

## 6. Tests

### 6.1 New: `tests/test_ltx_movie_qwen_stills.py` (C1)
Docstring: `"""Tests for the Qwen stills of shots mode without a seed image`
`(docs/superpowers/specs/2026-11-28-qwen-shots-stills-design.md, QST1-QST14): --qwen-stills-model renders every`
`panel's still with Qwen-Image-2.1, text to image.` + blank + `Run from the workspace root: python3 -m pytest -q -p`
`no:cacheprovider tests/test_ltx_movie_qwen_stills.py` + blank + `No test loads a model, renders or contacts a server.`
`Stdlib, PIL and pytest."""`

Imports: `argparse`, `glob`, `hashlib`, `json`, `os`, `types`, `pytest`, `from PIL import Image`, `import image_critic`,
`import qwen_edit`,
`import movie_ui_seedgen as seedgen`, `import test_image_critic as ict`, `import test_ltx_movie_shots_seed as sse`,
`from test_ltx_movie_shots_seed import clean_env  # noqa: F401`. `movie = sse.movie`. No `urllib`, no
`load_module(`.

Helpers:
- `_qs_args(tmp, **overrides)`: `argparse.Namespace(story_id="s1", seed_image=None, video_width=704,
  video_height=448, image_seed=3, qwen_stills={"qwen_model": "qwen21-q4", "loras": sse.UNC}, seed_edit=None,
  seed_edit_model=None, shots=True, redo_panels=[], cast_members=[], location_pins=[], story_engine="robust",
  no_auto_lora=True, panels=3, force_story=False, global_stills_loras=[], stills_lora_path=None, cast_refs=None)`
  updated with overrides.
- `_record(story_dir)` reads `qwen_stills.json`. `PROMPT(n) = sse.IMAGES[n - 1] + " " + sse.STYLE`.

The tests:
- **QST1. Option rules** (`_resolve_qwen_stills` called directly on `sse._parse(...)` namespaces):
  - each Error of 2.4.1 steps 2-9 in order, with the exact Section 3 text (step 7 by monkeypatching `movie.WS` to an
    empty temp directory);
  - `qwen2511-q4` and `qwen2511-bf16` give the step 9 text (no `selection_problem` call);
  - `--qwen-stills-lora uncensored=x` gives the `SelectionError` text;
  - `--shots --qwen-stills-model qwen21-q4 --qwen-stills-lora uncensored=1` returns 0 with
    `args.qwen_stills == {"qwen_model": "qwen21-q4", "loras": [{"id": "uncensored", "scale": 1.0}]}` and one
    `selection_problem` call; with `--dry-run` or `--story-only`, zero calls;
  - without the flag: returns 0, `args.qwen_stills is None`, and `movie._qwen_edit` (patched to raise) is never called.
- **QST2. The dispatch.** `phase2_stills(_qs_args(tmp))` with `_phase2_qwen_stills`, `_phase2_shots`,
  `_phase2_shots_seed`, `_phase2_seed_context` patched to recorders returning 0: only `_phase2_qwen_stills` is
  called; with `qwen_stills=None` only `_phase2_shots` is called; the phase tuple names of `_phase_sequence` are the
  same with and without `qwen_stills`.
- **QST3. N panels, zero sources, the size and the prompts** (QSK2). `sse._write_story(tmp)`;
  `_phase2_qwen_stills(_qs_args(tmp)) == 0`:
  - one `run_jobs` call: `model_id == "qwen21-q4"`, `loras == sse.UNC`, `size == (1408, 896)`,
    `skill == "ltx_movie_qwen_stills"`, `noun == "panel"`, `work_dir == <story>/qwen_stills`;
  - its jobs are panels 1, 2, 3, each with `source is None`, `sources == []`, `seed == 3`, `prompt == PROMPT(n)`,
    `stage_path == <work>/panel_0n.pending.png`, `output_path == <work>/panel_0n.png`;
  - `wait_for_memory` was called once, before `run_jobs`, with `(20.0, "Qwen-Image-2.1 q4", "ltx-movie")`;
  - every `images/panel_0n.png` is 1408x896;
  - the record's schema is `ltx-movie.qwen-stills.v1` and each entry's keys equal the 2.5.4 step 7 list in order,
    with `steps == 40`, `scheduler == "linear"`, `still_sha256 == sha(images/panel_0n.png)`;
  - stdout has, in order, the generator line (`qwen stills: Qwen-Image-2.1 q4 (mflux-community/qwen-image-2-1-mflux-q4)
    + LoRAs uncensored@1, 40 steps; 1408x896, text to image with no reference picture; seed 3; panels 1,2,3 of 3,
    each from its own Image: text`), three `panel n -> ...` lines and `qwen stills: 3 panel stills written`.
- **QST4. Reuse** (QSK3). After QST3's run: a rerun makes no `run_jobs` call and prints the "nothing to render" line;
  `image_seed=4` re-renders `[1, 2, 3]`; panel 2's `Image:` changed re-renders `[2]` and prints the reuse line for
  1,3; `video_width=768` re-renders all; `loras=[]` re-renders all; `redo_panels=[3]` re-renders `[3]`.
- **QST5. No cross-engine reuse** (QSK3).
  - (a) A Z-Image still at `images/panel_02.png` with no record: the Qwen run renders `[1, 2, 3]`, the old bytes are at
    `<story>/redo/*/images/panel_02.png`, and stdout has the `qwen stills: moved ...` line.
  - (b) After QST3's run, with `_qs_args(tmp, qwen_stills=None)`: `movie._shots_missing_stills(args, [1, 2, 3]) == [1,
    2, 3]` while the files exist; `_phase2_shots(args, cmd)` with `_stream_and_tee` patched to record `cmd` and
    return 0 moves the three stills aside first (three `stills: moved ... (a Qwen-Image-2.1 still; ...)` lines, before
    the group line) and runs one group with `--only 1,2,3`.
  - (c) A recorded Qwen still whose bytes were rewritten is not moved and counts as existing.
  - (d) Without `qwen_stills.json`, `_phase2_shots` prints no `moved` line, and `_print_shots_stills_plan` prints no
    `Would move` line.
- **QST6. Z-Image LoRAs refused, with the note.** `main([... "--dry-run" ..., "--shots", "--qwen-stills-model",
  "qwen21-q4", "--stills-lora", "/x.safetensors"])` returns 2 with the step 6 text. A phase run with
  `cast_members=[types.SimpleNamespace(name="ann", stills_lora="/l.safetensors")]` prints `QWEN_STILLS_LORA_NOTE`
  once; with no cast, pins or catalog plan it does not.
- **QST7. The Qwen LoRA path.** `qwen_stills={"qwen_model": "qwen21-q4", "loras": [{"id": "viggle-turbo",
  "scale": 1.0}]}`: `run_jobs` gets those loras; the record has `steps == 6`, `scheduler == "viggle_turbo"`; the
  generator line names `viggle-turbo@1, 6 steps`.
- **QST8. qwen2511 refused, never reaching the diffusers branch.** `main([... "--dry-run", "--shots",
  "--qwen-stills-model", "qwen2511-bf16"])` returns 2 with the step 9 text, and the fake's `run_jobs` is never
  called. `movie.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")`.
- **QST9. The critic on Qwen stills** (QSK5).
  - `_resolve_critic` with `critic=True, shots=True, seed_image=None, seed_edit=None, qwen_stills={...}` returns 0;
    with `qwen_stills=None` returns 2 with the 2.4.2 text.
  - End to end with `sse._ColourQwenEdit()` and `cd, _p = sse._critic_fakes(monkeypatch, fake)`: replies 8 for panels
    1 and 3, 3 then 9 for panel 2 (paths under `<story>/qwen_stills/` and `qwen_stills/critic/panel_02.r1.png`);
    `_phase2_qwen_stills(_qs_args(tmp, critic=True, critic_rounds=None)) == 0`.
  - `run_jobs` calls are `[[1, 2, 3], [2]]`; the redo job has `sources == []`, `source is None` and
    `seed == image_critic.critic_seed(3, 1, 2)`.
  - Record panel 2: `seed == 3`, `critic.status == "passed"`, `critic.seed_used == critic_seed(3, 1, 2)`,
    `still_sha256 == sha(images/panel_02.png)`; `images/panel_02.png` is the fit of the r1 colour.
  - Every `vlm_call` content holds exactly one image part (no seed is sent).
  - `qwen_stills/critic/critic-log.jsonl` exists; its `run_start` line has `judge_with_seed is False` and every job's
    `source is None`.
  - A second call makes no `run_jobs` call (reuse holds with the critic block present).
- **QST10. Blocked and failed panels.** Outcome `blocked` for panel 2: exit 1, the blocked text with `panels 2`, panels
  1 and 3 recorded ok; a rerun renders `[2]` only. `fake.failure = "boom"` with panel 3 `stop`: exit 1, the failure
  line `(kept: 1,2; rendered on the next run: 3)`. `wait_error = qwen_edit.Unavailable("x")`: no `run_jobs` call,
  every panel `failed` with error `x`.
- **QST11. The dry run.**
  - `sse._dry(capsys, "--shots", "--qwen-stills-model", "qwen21-q4")` with no story: the `--- Phase 2: stills ---`
    block holds exactly the 2.5.7 paragraph (with `1408x896`, seed 0, skill and paths) and `Panels: decided at Phase
    2, from story.md after Phase 1`; no `ltx-story-images` command is printed for Phase 2.
  - With story.md and QST3's record: `Panels to render: none; reused: 1,2,3`.
  - A Z-Image shots dry run on a story with QST3's record prints three `Would move ... (a Qwen-Image-2.1 still; ...)`
    lines and moves nothing.
- **QST12. Help and docstring.** `--qwen-stills-model` and `--qwen-stills-lora` helps equal 2.3.1's texts
  (whitespace-joined); the `--critic` help equals 2.3.2's; `" ".join(movie.__doc__.split())` contains 2.3.3's
  paragraph (whitespace-joined).
- **QST13. The prompts helper.** `_shots_seed_prompts(story_md)` equals today's (prefix `SHOTS_SEED_EDIT_PREFIX`) and
  `_shots_seed_prompts(story_md, prefix="")` gives `PROMPT(n)`; a panel without `Image:` gives `""` either way.
- **QST14. Flag off is unchanged** (QSK1). A plain shots run (`_qs_args(tmp, qwen_stills=None)`) through
  `phase2_stills` with `_stream_and_tee` patched: `movie._qwen_edit` (patched to raise) is never called and no
  stdout line contains `qwen stills` or `Qwen-Image-2.1`. `tests/test_shots_mode.py`,
  `tests/test_ltx_movie_shots_zimage.py`, `tests/test_ltx_movie_cast_refs.py` and every `tests/test_ltx_movie_shots_seed.py`
  test except ICT17's `CRITIC_NEEDS` constant pass unedited.

### 6.2 New: `tests/test_movie_ui_qwen_stills.py` (C3)
Docstring as 6.1 for QST15-QST24 (movie-ui side). Imports: `json`, `os`, `re`, `shutil`, `subprocess`, `pytest`,
`movie_ui_testutil as mt`, `movie_ui_batch as batch`, `movie_ui_lib as lib`, `movie_ui_seedgen as seedgen`,
`movie_ui_server as srv`, `test_movie_ui_shots_seed as uss`,
`from test_movie_ui_shots_seed import v1_env  # noqa: F401`,
`from test_movie_ui_qwen_edit import _compose, _function, _job, _probe, _upload, env  # noqa: F401`,
`from test_movie_ui_shots_zimage import FAKE_DOM, _compose_page_code, _node, _page`. `QS = dict(mode="shots", qwen_stills_model="qwen21-q4",
qwen_stills_loras=[{"id": "uncensored", "scale": 1.0}])`.

- **QST15. Fields, flag, argv.**
  - `DEFAULT_FIELDS["qwen_stills_model"] is None` and `["qwen_stills_loras"] is None`; in `list(DEFAULT_FIELDS)` they
    follow `stills_loras` in that order.
  - `dict(FIELD_FLAGS)["qwen_stills"] == ("--qwen-stills-model", "--qwen-stills-lora")`, right after `stills_loras`.
  - `lib.QWEN_STILLS_MODELS == tuple(m["id"] for m in seedgen.QWEN_MODELS if m["family"] == "qwen21")`.
  - `build_argv(mt.fields(ws, action="movie", **QS), ...)`: `argv[argv.index("--shots"):][:5] == ["--shots",
    "--qwen-stills-model", "qwen21-q4", "--qwen-stills-lora", "uncensored=1.0"]`; with `critic=True` the next item is
    `"--critic"` and `argv.count("--critic") == 1`; with `seed_upload=uss.UP` no `--qwen-stills-*` flag; with the two
    fields None the argv equals the argv of fields built without them.
  - `lib.job_phases("movie", fields) == ["1", "1b", "2", "3", "4"]`.
- **QST16. V1** (`uss._errors(v1_env, ...)`):
  - `**QS` → `[]`; with `critic=True` → `[]`; with `stills_loras=[...one row...]` → the rule 8 text;
  - `qwen_stills_model="qwen2511-q4"` → the 12h qwen21 text; `"Bad ID"` → `qwen stills model must be a Qwen model ID`;
  - `qwen_stills_loras=[...]` with the model None → `qwen stills LoRAs need a qwen stills model`;
  - `mode="chained"` → `a qwen stills model needs shots mode` (and with `critic=True` also the 12f text);
  - `seed_upload=uss.UP, seed_edit_model="qwen21-q4"` → the 12h seed text;
  - `extra_refs=[...]` with `no_low_ram=True` → the existing 12e seed text;
  - `critic=True` in shots with neither engine → the new 12f text;
  - the 12d no-seed refusal (`seed_edit_model="qwen21-q4"` without a seed) is unchanged.
- **QST17. The server** (`env`):
  - POST `/api/jobs` with `_compose(ws, None, story_id="qs1", **QS)` → 201; the job's argv has the flags; the probe
    was called once.
  - `qwen_stills_model="nope"` → 400 `unknown qwen_stills_model nope`; `qwen2511-q4` → 409 with a failing V1 check
    whose detail holds the 12h text; the probe answering qwen21-q4 unavailable → 409 with that text and no job.
  - `/api/preview` with `**QS` returns the command with the flags.
  - The seed-folder request of `test_sz13` (`tests/test_movie_ui_shots_zimage.py`) with `qwen_stills_model="qwen21-q4"`
    and `seed_edit_model=None` answers 409; every row is `refused` and its reason contains the 12h seed text.
- **QST18. Batch.**
  - `FIELD_LEVELS["qwen_stills_model"] == FIELD_LEVELS["qwen_stills_loras"] == "stills"`; both are in the `GROUPS`
    tuple holding `"seed_upload"`; `COPY_FILES["render"].index("qwen_stills.json") ==
    COPY_FILES["render"].index("seed_edits.json") + 1`; `"qwen_stills.json" not in COPY_FILES["stills"]`.
  - `merge` of an original with `**QS, critic=True`: a 768x512 variant keeps both fields and `critic`; a
    `{"mode": "chained"}` variant clears both and `critic`; a `{"seed_upload": UP}` variant clears both; a
    `{"critic": False}` variant keeps the fields and sets `critic` False; the keys of a variant in both orders give the
    same fork.
  - An original without the fields: every merge in `tests/test_movie_ui_batch.py` is unchanged (that file passes with
    only its 6.3 pins).
  - `classify` of a fork whose `qwen_stills_loras` differ gives level `"stills"`.
- **QST19. The static page.**
  - `index.html` holds each of `c-st-qwen-box`, `c-st-qwen-model`, `c-st-steps`, `c-st-loras`, `c-st-qwen-note`,
    `c-st-note`, `c-st-critic-box`, `c-st-critic`, `c-st-reason` exactly once;
    `index('id="c-engine-note"') < index('id="c-st-qwen-box"') < index('<label data-field="model">')`; the box tag
    is `<div id="c-st-qwen-box" class="wide" hidden>` (no `data-field`).
  - `app.js` contains once each: `const STILLS_PICKER = qwenPicker("c-st", false);`, `STILLS_PICKER.family =
    "qwen21";`, `const p = {state: null, key: "", wanted: null, family: null};`, the `listed` line, `const
    QWEN_STILLS_OPTION = `, `composeStillsEngine: "zimage", `, the 2.8.2 step 8 first line, the step 9 listener
    block, `STILLS_PICKER.listen(`; `registry.models.map(` and `registry.models.filter(function (m) { return
    enabled(` no longer occur.
  - `js.count('$("#c-critic").checked') == 2` (unchanged); the hygiene regexes of
    `tests/test_movie_ui_seed_loras.py:342-344`; `node --check app.js` when `node` is on PATH.
- **QST20. The engine cell in node** (skip without `node`): `test_movie_ui_shots_zimage.FAKE_DOM` plus the code from
  `const ZIMAGE_SEED_NOTE` through `composeEngineUpdate`, with `S.options = {supported: {qwen_stills: true}}` set
  first:
  - `["shots", false, null, false, "zimage"]` (no seed) → `["zimage", false, ["zimage", "qwen"], false]`;
  - the same with `S.composeStillsEngine = "qwen"` → value `"qwen"` and the note equal to `QWEN_STILLS_NOTE`;
  - `["shots", true, "u.png", false, "qwen"]` → unchanged from review focus 5 (`["qwen", "zimage"]`);
  - with `supported.qwen_stills` false → the no-seed cell is `["zimage"]` and disabled.
  Also the family filter: the test cuts the `listed` line out of `qwenPicker` (the text from `      const listed = `
  through its `;`) and runs it in node after `const registry = {models: <the five {id, family} of seedgen.QWEN_MODELS>};`
  and `const p = {family: F};`: `F = "qwen21"` gives `qwen21-q4, qwen21-q8, qwen21-bf16`; `F = null` gives all five
  in registry order. `_function(js, "  function qwenPicker(prefix, asIs) {")` contains `.concat(listed.map(`,
  `const first = listed.filter(` and `const parts = listed.filter(`.
- **QST21. `composeFields` and `fillCompose` in node.** `test_movie_ui_shots_zimage._compose_page_code()` plus a fake
  `STILLS_PICKER` (`selection` returns `{model: "qwen21-q8", loras: [{id: "uncensored", scale: 1}]}`, `select`
  records) and `S.options = {supported: {qwen_stills: true}}`:
  - shots, size radio, `S.composeStillsEngine = "qwen"`, `$("#c-st-critic").checked = true` → `qwen_stills_model
    "qwen21-q8"`, the loras, `critic true`;
  - the same with `S.composeStillsEngine = "zimage"` → both null, `critic false`; chained → both null; seed radio with
    an upload → both null;
  - `fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", qwen_stills_loras: [], critic:
    true})` → `S.composeStillsEngine === "qwen"`, `select` recorded `("qwen21-q4", [])`, `$("#c-st-critic").checked`
    true; `fillCompose({mode: "shots", seed_upload: "u"})` → `"zimage"` and no `select`.
- **QST22. The server never imports pipeline modules.** The sources of `movie_ui_server.py`, `movie_ui_lib.py`,
  `movie_ui_batch.py`, `movie_ui_seedgen.py` and `movie_ui_seedfolder.py` contain no `import qwen_edit`, no
  `import image_critic` and no `ltx-story-images` import.
- **QST23. The help fixture.** `lib.parse_help_flags(<fixture>) >= {"--qwen-stills-model", "--qwen-stills-lora"}` and
  `lib.supported_map(<those flags>)["qwen_stills"] is True`.
- **QST24. Records over HTTP.** A movie job queued with `**QS` stores `fields["qwen_stills_model"] == "qwen21-q4"` and
  `fields["qwen_stills_loras"] == [{"id": "uncensored", "scale": 1.0}]`, and `fillCompose`'s source (the job's fields)
  round-trips through `lib.compose_fields`.

### 6.3 Existing tests edited (only these pins)
- **C1:**
  - `tests/test_ltx_movie_shots_seed.py` `CRITIC_NEEDS` (:746-747) becomes the 2.4.2 text plus `\n`.
- **C2:** `tests/test_movie_ui_builder.py` `test_mut26`: `BASELINE` (:295) becomes C1's full sha; the comment chain
  (:293) gains `, then to <C1 sha> (qwen stills hooks)` before its final period.
- **C3:**
  - `len(lib.FIELD_FLAGS) == 33` becomes `34` at the four F11 sites; `len(supported) == 33` becomes `34`
    (`tests/test_movie_ui_builder.py:138`).
  - `test_mut3`'s `current - old` set (:130-133) gains `"--qwen-stills-model", "--qwen-stills-lora"`.
  - `len(lib.DEFAULT_FIELDS) == 34` becomes `36` (`tests/test_movie_ui_extra_refs.py:60`); `(29, 5, 34)` becomes
    `(31, 5, 36)` (`tests/test_movie_ui_batch.py:79`, `tests/test_movie_ui_qwen_edit.py:352`).
  - `EXPECTED_LEVELS` gains `"qwen_stills_model": "stills", "qwen_stills_loras": "stills"`.
  - `FLAGS` (`tests/test_movie_ui_shots_seed.py:38-43`) gains `"--qwen-stills-model", "--qwen-stills-lora"`.
  - `COPY_FILES["render"]` (`tests/test_movie_ui_shots_seed.py:150-151`) gains `"qwen_stills.json"` after
    `"seed_edits.json"`.
  - `RULE_12F` (`tests/test_movie_ui_critic.py:31`) becomes the new 12f text.
  - `LISTEN_LINE` (`tests/test_movie_ui_shots_zimage.py:47`) becomes the exact 2.8.2 step 9 listener block.
  - The help fixture gains, right before its `  --extra-ref PATH[:CAPTION]` entry (:58), exactly:

    ```
      --qwen-stills-model ID
                            with --shots and without --seed-image: render every
                            panel's still with this Qwen-Image-2.1 model, text to
                            image, instead of Z-Image
      --qwen-stills-lora ID=SCALE
                            with --qwen-stills-model ID: a registry LoRA of the
                            Qwen-Image-2.1 family, 0 < SCALE <= 2 (repeatable)
    ```
  - Any other pre-existing test that fails **only** because one of these tables gained these entries (a count, or a
    literal list or dict of a table) gets that literal updated and nothing else; each such file is named in the
    commit message.
- **C4:** `test_cl_t34` (`tests/test_movie_ui_seed_loras.py:403-425`): the `COPY_FILES["render"]` literal gains
  `"qwen_stills.json"` after `"seed_edits.json"`, the `FIELD_LEVELS` literal gains the two entries, and both sha
  strings (`acf6be3d...`) become C3's full sha.
- No other existing test is edited. `tests/test_image_critic.py`, `tests/test_qwen_edit.py` (QET11 included),
  `tests/test_vlm_lifecycle.py`, SZ14-SZ18 except `LISTEN_LINE`, and review focus 5 pass unchanged.

---

## 7. Live checks (the user runs these on macstudio; the assistant never accesses it)
Until a row is run it is recorded "not run (awaiting the user)". Check out the branch on macstudio first.

- **QSL1. Zero-reference quality and speed, qwen21-q4 vs Z-Image Turbo.** One shots story (6-8 panels, 1024x576
  video, no characters), rendered twice from the same story.md: `--qwen-stills-model qwen21-q4 --qwen-stills-lora
  uncensored=1` (40 steps), then without the flag (Z-Image; the Qwen stills are moved aside). Record per panel the
  `seconds` of `qwen_stills.json` and the child's `mlx peak memory` lines, and the Z-Image group log times. Mark each
  Qwen still good or bad (follows its `Image:`, no tiling or duplicated subjects at 2048x1152, no text artefacts).
  Repeat two panels with `viggle-turbo` (6 steps). This also settles F4: a crash or a picture that ignores the
  prompt means mflux 0.24.0's zero-image path differs from 0.21.0's.
- **QSL2. Cast and location fidelity without LoRAs.** One library character (with a stills LoRA) and one pinned
  location, 6 shots, both engines. Record: the `QWEN_STILLS_LORA_NOTE` line; per panel, is the character
  recognisably the same person across the Qwen panels (yes/no) and versus the Z-Image (LoRA) panels.
- **QSL3. Memory with the story server.** From Compose, Run all (story then movie in one job): available GiB before
  Phase 2 (log), the peak during the Qwen child, on q4 and q8. Then the same with `--no-story-server-stop-after-story`
  on the CLI: does Phase 2 wait (the `waiting up to 600 s` line) or run?
- **QSL4. The critic on text-to-image stills.** Compose with Critic ticked: the `critic i/N` lines and the `done:`
  line; `qwen_stills.json` blocks match; `qwen_stills/critic/critic-log.jsonl` has the run; each still is its best
  attempt; `bin/story-server status` is `STOPPED` during Phase 3.
- **QSL5. Rerun and engine flips.** Rerun QSL1's Qwen story: no Qwen child, every panel reused. Flip to Z-Image in
  Compose: the `stills: moved ... (a Qwen-Image-2.1 still; ...)` lines, then Z-Image renders. Flip back to Qwen: the
  `qwen stills: moved ...` lines, then Qwen renders.
- **QSL6. The page.** Shots + Size: the Stills engine select offers Z-Image and Qwen-Image-2.1 (enabled); choosing
  Qwen shows the picker with exactly the three qwen21 models and their LoRAs, the note and the Critic checkbox; the
  preview command carries the flags. Shots + a seed: the select is unchanged (Qwen edit / Z-Image), the c-st box is
  hidden. Chained and no-stills: unchanged. An unavailable model disables Run all with its reason. No console error.
- **QSL7. A batch render fork** of a Qwen stills story: the fork's Phase 2 reuses every still (no Qwen child).

**Unverified from source (stated honestly).** The installed child venv (`~/mflux-edit`, mflux 0.24.0) is not on this
host; zero-image behaviour was read only in mflux 0.21.0 (F4), and the equivalence of `QwenImage21Edit` with zero
images to the txt2img class `QwenImage21` is not established. Time and memory at twice the video size are unmeasured
(F6). QSL1 and QSL3 decide both.

---

## 8. Review Focus (the risks most likely to bite)
1. **Cross-engine reuse.** Z-Image reuses any existing still. The guard must move every recorded Qwen still aside
   before the first group in `_phase2_shots`, including the cast-reference and shots Z-Image seed paths, and must be
   silent with no record (QSK1). The Qwen path must move every non-reused still aside before the batch (QST5).
2. **The `source: None` contract.** Every job dict, including the critic's redo jobs (`dict(by_n[n], ...)`), must
   carry `"source": None` and `"sources": []`; a missing key is a `KeyError` in `spec_job` or `_edit_references`.
   `sources: []` must never be "fixed" to `[None]`.
3. **2048x1152 text to image.** Unmeasured time and memory (F6); a 600 s memory wait then exit 1 is the guard.
   Qwen-Image may tile or duplicate subjects above its training resolution (QSL1).
4. **Merge order-independence and the critic restore.** The post-loop block must not re-enable the critic for a
   non-shots fork, a seeded fork or a variant that sets `critic` (QST18).
5. **The page's two critic checkboxes and two engine states.** `c-critic` serves the seeded Qwen edit and `c-st-critic`
   the Qwen stills; `S.composeEngine` and `S.composeStillsEngine` must never write each other (the listener routes by
   cell). SZ17/SZ18's fake page defines no `STILLS_PICKER`: every new reference in `composeFields` and `fillCompose`
   must sit behind a condition those tests do not meet.
6. **The name clash.** `_shots_qwen_stills` (seed edits, existing) vs `_qwen_stills_recorded` (text-to-image, new);
   `SHOTS_ZIMAGE_MOVE_WHY` vs `QWEN_STILLS_MOVE_WHY`. Each guard reads its own record only.
7. **`--image-seed` for every panel.** Reuse keys and redo semantics depend on it; `--redo N` reproduces the same
   picture, as on the seed path (image critic spec Q6).

---

## 9. Acceptance criteria
- **QS-AC1** `bin/ltx-movie` follows 2.2-2.6: options and refusals, the batch of N zero-source jobs at twice the video
  size, the record and reuse, the Z-Image guard, the dry run, the helps and docstring (QST1-QST8, QST10-QST14).
- **QS-AC2** The critic judges Qwen stills with zero sources and no seed (QST9).
- **QS-AC3** The movie-ui fields, flag, argv, V1 rules 8/12f/12h (12d and 12e unchanged), server 400/409, batch
  levels/group/merge/copy list and the page follow 2.7-2.10 (QST15-QST24).
- **QS-AC4** Flag off is unchanged (QSK1; QST14 and the unedited suites of 6.3).
- **QS-AC5** The full suite gives exactly the baseline failure list at C2 and C4 (QSK6), with only the 6.3 pins edited.
  `test_mut26` is green at C2 and every later commit; `test_cl_t34` at C4 and every later commit. Every changed
  Python file compiles on 3.9.
- **QS-AC6** The Sequencing rules below are followed when the second of this feature and seed-outpaint lands.
- **QS-AC7** The user reports QSL1-QSL7.

---

## Plan (task-level outline; commit order is binding)

**Before C1 (controller).** A compressed snapshot exists at `$S/qs-snapshot-7ecfef9.tgz` (verify it lists
`qwen-agent-workspace/bin/ltx-movie`). Capture the baseline at `7ecfef9`:
`python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | grep '^FAILED' | sort > $S/qs-baseline/full-base-failures.txt`,
and confirm it equals `$S/ic-baseline/full-base-failures.txt` (28 lines); if it differs, stop and report.

| Commit | Files | Pinned file touched | State of the pins |
|---|---|---|---|
| C1 | `bin/ltx-movie`, `tests/test_ltx_movie_qwen_stills.py`, `tests/test_ltx_movie_shots_seed.py` (`CRITIC_NEEDS`) | `bin/ltx-movie` (`test_mut26`) | `test_mut26` fails by design |
| C2 | `tests/test_movie_ui_builder.py` only (`BASELINE` = C1's full sha, the chain) | none | all green |
| C3 | `movie_ui_lib.py`, `movie_ui_server.py`, `movie_ui_batch.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, `tests/fixtures/movie_ui/ltx-movie-help-current.txt`, `tests/test_movie_ui_qwen_stills.py`, the C3 pins | `movie_ui_batch.py` (`test_cl_t34`) | `test_cl_t34` fails by design |
| C4 | `tests/test_movie_ui_seed_loras.py` only (`test_cl_t34` literals and both shas = C3's full sha) | none | all green |

### Task 1: the `bin/ltx-movie` hooks (C1, then the test-only C2)
- Verify at C1: `python3 -m pytest -q -p no:cacheprovider tests/test_ltx_movie_qwen_stills.py
  tests/test_ltx_movie_shots_seed.py tests/test_ltx_movie_shots_zimage.py tests/test_ltx_movie_cast_refs.py
  tests/test_shots_mode.py tests/test_story_engine.py -k "qst or set or ict or sz or crt or s33 or rst50"`: 0 failed;
  `python3 tests/test_ltx_movie_offline.py` prints the same `OK n/n` as at `7ecfef9`; `/usr/bin/python3 -m py_compile
  bin/ltx-movie tests/test_ltx_movie_qwen_stills.py`.
- C1's message: `bin/ltx-movie: --qwen-stills-model renders shots stills without a seed with Qwen-Image-2.1, text to
  image (qwen stills QS1-QS8)`.
- C2's message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the qwen-stills hooks commit`.
- Verify at C2: the full suite against the baseline file.

### Task 2: the movie-ui (C3, then the test-only C4)
- At C3 `test_cl_t34` fails by design; every other test passes.
- C3's message: `movie-ui: Qwen-Image-2.1 stills engine for shots without a seed: fields, V1 rule 12h, 400/409,
  batch levels and merge, the Compose picker (qwen stills QS9-QS12)`; it names every file touched under the 6.3
  "any other" clause.
- C4's message: `tests/test_movie_ui_seed_loras.py: test_cl_t34 batch pin moves to the qwen-stills movie UI commit`.
- Verify at C4: the full suite against the baseline file; `/usr/bin/python3 -m py_compile movie_ui_lib.py
  movie_ui_server.py movie_ui_batch.py tests/test_movie_ui_qwen_stills.py`; `node --check static/movie-ui/app.js`
  when `node` is present.

### Rules
- Every commit message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Never amend, rebase or squash C1 after C2 exists, or C3 after C4 exists.
- Every later commit that changes `bin/ltx-movie` (review fixes included) is followed at once by its own `BASELINE`
  commit (`... moves to the qwen-stills <what> commit`); every later commit that changes `movie_ui_batch.py` by its
  own `test_cl_t34` commit.
- The PR merges with a merge commit, as PRs #32-#36 did, so the shas survive.
- The `design-reviewer` agent reviews C1+C2 and C3+C4 before the work is declared done. Then QSL1-QSL7 go to the user.

### Sequencing with seed-outpaint (binding; order-agnostic)
The seed-outpaint feature (spec `docs/superpowers/specs/2026-11-27-seed-outpaint-design.md` on branch
`seed-outpaint`, based at `564fe10`) also edits `bin/ltx-movie`, `movie_ui_lib.py`, `movie_ui_batch.py`, the page,
and re-pins `test_mut26` and `test_cl_t34`. The two **cannot be built in parallel against the same pins**. The user
has not chosen the order, so:

1. **Whichever feature lands second**, before its first implementation commit (or, if already built, before its PR
   merges), merges the other feature's **merged** tip (`origin/qwen-agent-redteam` after the other PR's merge commit)
   into its own branch with `git merge` (never rebase, never squash), resolving the conflicts below.
2. The merge commit Cm leaves `BASELINE` and the `test_cl_t34` shas at either side's value (they fail at Cm by
   design). The next commit Cm+1 is test-only: `BASELINE` and both `test_cl_t34` sha strings become **Cm's** full sha
   (Cm contains the combined `bin/ltx-movie` and `movie_ui_batch.py`), and the comment chain records both features in
   landing order. Then the full suite must equal the baseline list.
3. Any implementation commit of the second feature after Cm that touches a pinned file gets its own re-pin commit, as
   in Rules.

**The exact conflict points** (line numbers at `7ecfef9`, which equals `564fe10` for `bin/ltx-movie`,
`movie_ui_lib.py` and `movie_ui_batch.py`; `git diff --stat 564fe10 7ecfef9` lists none of them):

| File | This spec | seed-outpaint | Resolution |
|---|---|---|---|
| `tests/test_movie_ui_builder.py:295` (`BASELINE`) and :293 (chain) | C2 | C3 | Rule 2: Cm's sha; the chain names both. |
| `tests/test_movie_ui_seed_loras.py:403-425` (`test_cl_t34`) | C4: render list +1, levels +2, shas | C5: render and stills lists +2 each, levels +1, shas | The union of the literals: render `(..., "seed_edits.json", "qwen_stills.json", "seed-conformed.png", "seed_conform.json")`, stills `(..., "story_prompt.txt", "seed-conformed.png", "seed_conform.json")`, levels with all three new keys; shas = Cm (rule 2). |
| `tests/fixtures/movie_ui/ltx-movie-help-current.txt` | two entries before `--extra-ref` (:58) | `--seed-outpaint` (wherever its implementer adds it) | Keep both. |
| `test_mut3` (`tests/test_movie_ui_builder.py:130-133`, :138) | +2 flags, 34 | +1 flag, 34 (rule 18 forces its fixture and this pin too) | The union; `len(supported) == 35`. |
| `len(lib.FIELD_FLAGS)` at the four F11 sites | 34 | 34 | 35. |
| `len(lib.DEFAULT_FIELDS)` (`test_movie_ui_extra_refs.py:60`), `(29, 5, 34)` (two sites) | 36; `(31, 5, 36)` | 35; `(30, 5, 35)` | 37; `(32, 5, 37)`. |
| `EXPECTED_LEVELS`, `FLAGS`, `COPY_FILES["render"]` pin (`test_movie_ui_shots_seed.py:150-151`) | +2, +2, +1 | +1, +1, +2 | The union, in the render order above. |
| `movie_ui_batch.py:35` (`GROUPS`), :52-53 (`COPY_FILES`) | append; insert after `seed_edits.json` | append `seed_outpaint`; append two names to render and stills | Keep all names; order within `GROUPS` does not matter. |
| `movie_ui_lib.py:1668` (12f line) | 12h line after it | 12g line after it | Order 12f, 12g, 12h. |
| `static/movie-ui/app.js:573` (`composeFields` critic line) | one line after it | one line after it | Keep both lines (independent fields). |
| `bin/ltx-movie` | constants after :186, flags after :568, `_resolve_qwen_stills` before :1306, `_resolve_critic` :1358-1361, `main` after :4548, Phase 2, dry run, docstring at :145 | constants after :166, flag after :462, loaders after :1021, `_resolve_seed_outpaint` after `_resolve_critic`, `main` after :4554 and :4496-4500, Phase 0, dry run, docstring after :124 | No textual overlap expected; if git reports one (the `--critic` help :457-460 sits two lines above their insertion after :462), keep both changes. |
| `NEW_PY` / QET11 tail | not touched (F12) | appended | Theirs only. |
| `movie_ui_lib.py` rule 7 / `DEFAULT_FIELDS` / `FIELD_FLAGS` positions | after `stills_loras` | after/before `critic` | Separate lines; both position pins (ICT21, SOT23, QST15) hold. |

---

## Deferred / open
- **D1. A per-panel engine choice** (Qwen for some shots, Z-Image for others). One engine per run in v1.
- **D2. Cast-reference mode on this engine:** extend `--cast-refs-model` to panels naming one or two cast characters
  (one or two reference stills) on the Qwen stills path, instead of refusing the combination.
- **D3. Reference pictures (`--extra-ref`) on this path** (a location or prop picture with text to image).
- **D4. qwen2511** on this path. It cannot make a picture from text alone; it stays refused unless mflux gains a
  qwen2511 txt2img route.
- **D5. A separate future spec (out of scope here):** character and location creation also get a Qwen-Image-2.1
  option for making their reference and dataset images; training stays Z-Image.
- **D6.** A step-count or turbo control in Compose (today: the registry steps, or a turbo LoRA's).
- **D7.** Rendering at the video size and upscaling, if QSL1/QSL3 show 2x text to image is too slow or unstable.

## Open questions (each has a default the implementation uses)
- **Q1. One seed for every panel.** Default: `--image-seed` for all panels (2.5.3). If QSL1 shows panels look too
  alike, the follow-up is `image_seed + n` (a key change that re-renders every panel once).
- **Q2. No prompt prefix.** Default: the bare `Image:` + `Style:` text (the approved design). A "film still" prefix is
  a follow-up if QSL1 shows illustration-style drift.
- **Q3. The option appears only when `supported.qwen_stills === true`.** Default as 2.8.2 step 5; a workspace whose
  help is still loading shows only Z-Image for a moment.
- **Q4. Render forks copy `qwen_stills.json`; "New stills" forks do not.** Default as 2.10.4.
