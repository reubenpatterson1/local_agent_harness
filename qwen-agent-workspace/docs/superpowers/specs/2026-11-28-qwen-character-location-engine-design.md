# Qwen engine for character and location creation: a descriptor character and a text location can be drawn by Qwen-Image-2.1 instead of Z-Image

Date: 2026-11-28

Status: design spec with a task-level implementation plan outline (end of document).

**Where.** Worktree `$S/cq-wt`, branch `qwen-char-loc-engine`, off `qwen-agent-redteam` at `7ecfef9`
(`7ecfef90aab89e441f95346d1646564630bfdacd`, Merge PR #36).
`S` is `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
`WS` is `qwen-agent-workspace/`. Every path is relative to `WS` and every line number was checked at `7ecfef9`.
Nobody accesses macstudio. The live checks (Section 7) are the user's to run.

Choices this spec makes beyond the approved design are marked **[spec choice]**. The implementer makes no design
decisions: names, messages, constants and code shapes in Sections 2 and 3 are exact.

**Supersedes, for two flows only.** `docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md` says at line 21
"No Qwen text-to-image anywhere", at lines 22-23 that text-made location stills and descriptor character datasets
"stay Z-Image", and lists "Qwen text-to-image anywhere" as out of scope at line 111. This spec replaces those rules
for exactly two creation flows, and only when the user picks the Qwen engine: **Characters from a descriptor** and
**Locations from a text description**. Every other text-made image stays Z-Image: the stills-LoRA test renders
(`test_qet24`, `tests/test_character_dataset.py:1328-1337`, passes unedited), Compose panels without a seed, the
two-source character mode, and every dataset made with the Z-Image engine. That spec file is not edited.

---

## 0. Purpose and scope

### 0.1 Purpose
Two creation flows draw their reference and dataset images from text with Z-Image-Turbo: a character created from
a descriptor (24 independent text-to-image stills) and a location created from a description (24 text-to-image
stills). The flows that start from pictures already use Qwen: a seed-image character is 24 Qwen edits of the seed,
and a photo location is the photos plus Qwen edits of them. This feature gives the two text flows a per-creation
**image engine** choice, Z-Image (the default, unchanged) or Qwen-Image-2.1. With Qwen, a descriptor character
gets one Qwen text-to-image reference still, `char_01`, and then the 23 other stills are Qwen edits of it, exactly
as a seed-image character is built from its seed. A text location gets all 24 stills from Qwen text-to-image.
Training afterwards is unchanged: the Z-Image stills LoRA and the LTX video LoRA, with the same triggers.

### 0.2 The approved design (binding; user decisions)

| Decision | Ruling |
|---|---|
| Engine option | Per creation, not a global default. `qwen21-*` models only (q4, q8, bf16). `qwen2511-*` is refused with a clear message. The existing `--qwen-model` / `--lora` flags and the UI Qwen picker are reused. |
| Characters from a descriptor | Qwen text-to-image renders `char_01` (close-up facing the camera, grey studio, the existing scoring reference) from the existing `gen_prompt`, with zero references and the character's seed. It is scored as today (VLM, keep >= 7). Then the existing edit pipeline (`_generate_edits`, `edit_plan`, `EDIT_PROMPT`, scoring against the reference) makes `char_02..char_24` from `char_01`, as seed-image characters are made from `seed.png`. |
| Retry | A `char_01` blocked by the content screen or scored below 7 is retried up to **two** times with derived seeds (sha256-based, the `location_dataset.topup_seed` / `image_critic.critic_seed` pattern), then the create aborts with today's failure exit code. |
| Two-source mode | `CHARACTER_TWO_SOURCE` and the Qwen engine are mutually exclusive; the combination is refused. |
| Prompts and seeds | Today's prompts; the character's single seed; retry seeds derived from it. Regenerate keeps the engine and still wipes and rebuilds the whole dataset including `char_01`; `--new-seed` behaves as today. |
| Locations from a description | Qwen text-to-image for **all 24** stills with today's outdoor/indoor variant plan, today's text check (`CHECK_TEXT_PROMPT`) and today's top-up rounds. Only the engine changes (`qwen21-*` through `qwen_edit.run_jobs`, zero sources, 1024x640). No reference-still step. |
| Engine record | The existing `edit` block is allowed in `character.json` and `location.json` on descriptor and text records; its presence means the Qwen engine. The schema rules, the CLI refusals and the server rules are relaxed precisely. The manifest `generator` records the Qwen label. |
| UI | An explicit "Image engine: Z-Image / Qwen-Image-2.1" control (default Z-Image) on descriptor and text creation; the Qwen picker appears for it. The server never imports pipeline modules. |
| Memory | These flows keep their own `wait_for_avail` and story-server stop/restore, not `qwen_edit.wait_for_memory`. The floor is `qwen_edit.memory_floor(id)`: q4 20, q8 32, bf16 56 GiB. The VLM must be up to score and stopped while Qwen runs. |
| Pins | `character_dataset.py`, `character_lib.py` and `bin/character` are `test_mut26` pipeline files; the character commit is followed by a test-only re-pin. Locations land first (unpinned). `test_cl_t34` is not touched. |
| Sequencing | Three features each re-pin `test_mut26` (seed outpaint, Qwen shots stills, this one). They are not built in parallel; whichever lands later merges the other's merged tip and re-pins on top. The order is not chosen: this spec is order-agnostic. |
| Licence | `qwen21-*` is under the non-commercial Qwen Research licence. |

### 0.3 Grounding (shipped code, read this session at `7ecfef9`)

**`character_dataset.py`** (2021 lines; pinned)
- `WIDTH, HEIGHT = 1024, 640` (:65), `STYLE` (:66), `VARIANTS` (:76-101; entry 1 is
  `("close-up", "facing the camera with a neutral expression", "a studio with a plain grey backdrop")`).
- `gen_prompt` (:335-338), `edit_prompt` (:341-343), `caption` (:346-353), `score_still` (:750-768; returns the
  zero-score dict and an `unparseable: ...` reason after `CHECK_ATTEMPTS`).
- `edit_plan()` (:825-833): 24 entries `{n, shot, pose, setting, prompt}`, the `EDIT_PREVIEW` ones first.
- `edit_selection_problem` (:852-856). Two-source: `TWO_SOURCE_ENV` (:867), `two_source_enabled` (:880-881),
  `_dataset_plan` (:884-909).
- `build_dataset` (:912-928) maps `DatasetError`/`RuntimeError` to exit 1. `_generate_edits` (:931-958) builds a
  spec with `"image": os.path.join(char_dir, "seed.png")` (:937) and every job seeded `data["seed"]`.
- `_build_dataset` (:961-1116): `seed_mode` (:969); seed branch `char_00` + `plan = edit_plan()` (:970-978);
  descriptor branch `_dataset_plan` + Z-Image jobs (:979-992); the inline stop-around-work block (:994-1022);
  `ref_n` and the blocked-reference abort (:1024-1029); the score loop (:1031-1063, reference always kept :1044);
  the manifest (:1065-1073; `generator` :1069-1070; `edit` :1071-1072).
- `SEED_MAX` (:1131), `SEED_ONLY` (:1132). `create` (:1135-1343): regenerate `seed_mode` + `SEED_ONLY` (:1165-1167);
  create `seed_mode` + `SEED_ONLY` (:1230-1232); `cli_selection` (:1234-1238); `review` (:1239); editor checks
  (:1243-1252); persistence under the lock (:1271-1289); the new record (:1330-1337) and its `edit` and print (:1338-1342).
  `_regenerate` (:1346-1366) wipes `dataset/` and keeps `character.json`.
- `step_log_path` (:660-663). `run_zimage_child` (:1828-1844), `run_edit_child` (:1847-1867),
  `_run_registry_edit` (:1870-1891; jobs get `"source": job.get("image", spec["image"])`, skill default
  `"character_edit"`). `busy_process` sees `seed_edit_mflux_child.py` (:537-561).

**`character_lib.py`** (pinned): `_OPTIONAL_KEYS`, `_EDIT_*` (:236-239), `_edit_problem` (:364-384, shape only),
the `edit` rule (:483-488: a non-seed-image record with `edit` is refused at :484-485). `MIN_SCORE = 7` (:38).

**`bin/character`** (pinned): usage (:5-12), the descriptor usage line (:7-8), `--qwen-model`/`--lora` (:74-79),
the two-source paragraph (:33-37). `main` returns `create`'s code; SIGINT/SIGTERM/SIGHUP become `KeyboardInterrupt`
(:143-160).

**`location_dataset.py`** (1137 lines; not pinned)
- `VARIANTS` (:53-79), `gen_prompt` (:82-84), `INDOOR_VARIANTS` (:114-139), `CHECK_TEXT_PROMPT` (:212-217),
  `BLOCKED` (:249), `PHOTO_ONLY` (:250).
- `_with_story_server_stopped` (:418-443), `topup_seed` (:446-450), `_plan` (:453-477; text entries :456-469),
  `_child_spec` (:480-498; text branch :484-487), `_render` (:501-509), `_check_entry` (:512-558),
  `_record` (:582-607; `generator` :590-592), `_build_dataset` (:627-709; round loop :651-686).
- `_edit_models_problem` (:750-759), `_gates` (:762-781), `create` (:796-885; `PHOTO_ONLY` :821-823, selection
  :824-829, editor check :842-845, record :874-881 (`edit` :880-881), print :883-884), `_regenerate` (:888-968; `PHOTO_ONLY`
  :899-901, selection :902-907, editor check :923-926, persistence under the lock :942-955 (`edit` :953-954), print :957-960).

**`location_lib.py`** (not pinned): docstring (:1-16), `_OPTIONAL_KEYS`, `_EDIT_*` (:62-65), `_edit_problem`
(:193-213), the `edit` rule (:312-317: a non-photo record with `edit` is refused at :313-314).

**`bin/location`** (not pinned): docstring (:1-32; "text stills stay Z-Image" :19), `--qwen-model` help (:75-78).

**`qwen_edit.py`** (649 lines; not pinned; QET11 pins its top-level imports, `tests/test_qwen_edit.py:385-390`)
- `memory_floor(model_id, references=1)` (:443-444) = `memory_gib + reference_gib * max(0, references - 2)`
  (`entry_floor`, :282-285): q4 20, q8 32, bf16 56 GiB for zero or one reference.
- `jobs_timeout` (:471-479): a job with zero or one source weighs 1; floor 3600 s.
- `generator_text` (:482-488), `selection_problem` (:513-524).
- `run_jobs` (:527-649): prepends LoRA triggers (:534); refuses multi-reference only for `> 1` source (:535-537)
  and more than `max_references` (:538-541); the diffusers branch needs `jobs[0]["source"]` (:556); the mflux spec
  job carries `"source": job["source"]` and, when present, `"sources"` (:591-596); each output is screened with
  `content_safety` under the given `skill` label; a blocked job leaves no output file.

**`seed_edit_mflux_child.py`**: `FAMILIES` (:35-38); `images = job["sources"] if "sources" in job else [source]`
(:95); `model.generate_image(..., image_paths=images, ...)` (:96-103).

**`movie_ui_seedgen.py`**: `QWEN_MODELS` (:54-84; `qwen21-*` family `qwen21`, `max_references` 10;
`qwen2511-q4` family `qwen2511`, `max_references` 1; `qwen2511-bf16` backend `diffusers`), `QWEN_MODEL_IDS` (:95),
`DEFAULT_QWEN_MODEL = "qwen21-q4"` (:97), `qwen_selection` (:155-186), `qwen_model` (:267-272),
`default_loras` (:432-437), `qwen_settings` (:451-472).

**`movie_ui_lib.py`**: `job_vlm` (:421-436; character and location create/regenerate are `"required"`);
`location_argv` (:1219-1250; Qwen flags whenever `fields["qwen_model"]` is set, :1237-1238 and :1248-1249);
`character_argv` (:1273-1306; the same at :1281-1282 and :1302-1303).

**`movie_ui_server.py`**: `_edit_given` (:794-796), `edit_availability` (:799-802), `character_create_errors`
(:1492-1531; the Qwen rule :1524-1530), `_h_character_create` (:1549-1567; Qwen only with a seed :1561),
`_h_character_regenerate` (:1669-1695; the descriptor refusal :1676-1685), `location_create_errors`
(:2141-2177; the Qwen rule :2170-2176), `_h_location_create` (:2232-2247; Qwen only with photos :2240),
`_h_location_regenerate` (:2268-2304; the text refusal :2283-2291).

**The page**
- `static/movie-ui/index.html`: Characters form (:288-306; `#ch-cq-qwen-box` :300-306, its label :301),
  Characters Regenerate picker label (:329); Locations form (:348-359; `#lo-cq-qwen-box` :353-359, label :354),
  Locations Regenerate picker label (:378).
- `static/movie-ui/app.js`: picker mounts (:47-52); `seedQwenEntry` (:1955-1958); `qwenPicker` (:2056-), its
  state (:2057), `enabled` (:2064), `p.select` (:2092-2096), the option loop (:2135-2140), the fallback choice
  (:2141-2146), `p.reason` (:2216-2240; the as-is return :2223); `openCharacter` (:2655-2675; regen select
  :2670-2673), `updateCharacterButtons` (:2677-2709; pickers :2685-2696), `createCharacter` (:2711-2739; body
  :2725-2728), `setupCharacters` (:2741-; regenerate :2754-2770); `openLocation` (:2839-2883; regen select
  :2878-2881), `updateLocationButtons` (:2885-2909; pickers :2897-2908), `createLocation` (:2911-2930; body
  :2925-2927), `setupLocations` (:2932-; `#lo-desc-save` :2941-2953, `#lo-regen` :2954-2966).

**Pins**: `test_mut26` (`tests/test_movie_ui_builder.py:274-`; `PIPELINE_FILES` :225-230 lists `bin/character`,
`character_lib.py`, `character_dataset.py`; `BASELINE` :295 = `ef99fac...`). `NEW_PY` (:214-223) and QET11's
`NEW_PY` tail (`tests/test_qwen_edit.py:400-404`). `test_cl_t34` (`tests/test_movie_ui_seed_loras.py:403-425`)
pins `movie_ui_batch.py`. QET38 pins the picker's `enabled` line verbatim (`tests/test_movie_ui_qwen_edit.py:471`).

### 0.4 Deliverables
1. `movie_ui_seedgen.py`: `TEXT_TO_IMAGE_FAMILY`, `text_to_image_error`.
2. `qwen_edit.py`: `text_to_image_problem`, `text_jobs`, `run_text_jobs`, one docstring paragraph.
3. `location_lib.py`: the relaxed `edit` rule and its docstring sentence.
4. `location_dataset.py`: `ENGINE_KEPT`, `TEXT_SKILL`, the `qwen-text` child kind, `_run_qwen_text`, the manifest
   generator, the `create`/`_regenerate` rules, the docstring.
5. `bin/location`: docstring and `--qwen-model` help.
6. `character_lib.py`: the relaxed `edit` rule.
7. `character_dataset.py`: `REFERENCE_ATTEMPTS`, `TEXT_SKILL`, `ENGINE_KEPT`, `TWO_SOURCE_QWEN`, `reference_seed`,
   `reference_prompt`, `_with_story_server_stopped`, `_qwen_reference`, `run_text_child`, the `_generate_edits`
   source parameter, the `_build_dataset` Qwen path, the `create` rules, the docstring.
8. `bin/character`: docstring and help.
9. `movie_ui_server.py`: two constants and the relaxed rules of four handlers and two validators.
10. `static/movie-ui/index.html`, `static/movie-ui/app.js`: the two engine controls, the picker family limit, the
    create and regenerate bodies, four label texts.
11. Tests: Section 6.

### 0.5 Non-goals and future work
- A global default engine setting; the engine is chosen per creation (D3).
- A reference-still step for locations (D2); every location still stays independent text-to-image.
- A Qwen-trained stills LoRA (D1). Training is unchanged: the Z-Image stills LoRA learns from whatever stills the
  dataset holds.
- The preview review stop on the Qwen descriptor path (D6): `review` stays seed-image only, so a descriptor create
  still needs no terminal.
- Combining `CHARACTER_TWO_SOURCE` with Qwen (refused, D10).
- Custom `user-*` edit LoRAs on character and location records (D7; a pre-existing schema gap, finding F6).
- The image critic on these datasets (D11); they keep their own VLM checks.
- Any change to `movie_ui_lib.py` (finding F3), `movie_ui_batch.py`, `bin/ltx-movie`, `job_vlm`, `content_safety.py`,
  `seed_edit_mflux_child.py` or training.

### 0.6 Success criteria (KPIs)
- **QCLK1 The option off is unchanged.** Without `--qwen-model`/`--lora` on a descriptor or text create (and for
  every record without `edit`), `bin/character` and `bin/location` make the same child calls, files, records,
  manifests and stdout as at `7ecfef9`. Seed-image characters and photo locations are unchanged. Proven by QCLT11,
  QCLT25 and the existing suites passing with only the Section 6.5 pins edited.
- **QCLK2 A Qwen descriptor character** has exactly 24 stills `char_01.png..char_24.png`, each 1024x640 (no
  `char_00`); `char_01` came from one zero-reference Qwen job; the 23 others came from Qwen edit jobs whose source
  is `char_01.png`; every kept still has a caption and a 1-frame mp4; `manifest.json` has `reference: "char_01"`,
  `generator` = `qwen_edit.generator_text(...)` of the record's selection, `edit` and `reference_attempts`;
  `character.json` `dataset.total == 24`.
- **QCLK3 A Qwen text location** has 24 stills, each from a zero-reference Qwen job at 1024x640, with today's prompts
  (outdoor or indoor set), today's checks and top-up rounds; `manifest.json` `generator` is the Qwen label and
  `edit` is present.
- **QCLK4 The retry is bounded.** At most 3 `char_01` jobs, seeded `reference_seed(seed, 1..3)`; after 3 failures
  the create exits 1 with the Section 3 message and no edit job runs.
- **QCLK5 Never resident together; the VLM is left serving.** Every Qwen job runs after `story-server stop` and
  `wait_for_avail(floor)`; every VLM check runs after `restore --wait` and `wait_for_vlm`; on every exit path the VLM
  is restored (synchronously, or detached after an interrupt), as today.
- **QCLK6 `qwen2511-*` is refused** for text-made stills by both CLIs (exit 2), by the server (400) and by the
  picker (disabled options plus a reason).
- **QCLK7 The suite matches the baseline.** `python3 -m pytest -q -p no:cacheprovider tests/` gives exactly the
  sorted `FAILED` lines of `$S/cq-baseline/full-base-failures.txt` (captured at `7ecfef9` before C1; expected to
  equal the 28 lines of `$S/ic-baseline/full-base-failures.txt`). Every changed Python file compiles on
  `/usr/bin/python3` (3.9.6).
- **QCLK8** The user reports QCLL1-QCLL9.

### 0.7 Must-have vs nice-to-have
- **Must:** everything in 0.4 and the tests of Section 6.
- **Nice (not in this spec):** a descriptor-match check for `char_01` (D5), an engine column in the lists (D9), the
  review stop (D6), a global default (D3).

---

## 1. Findings (verified this session)

- **F1. The zero-reference path exists in the code, and nothing has exercised it.**
  - `run_jobs` passes each job's `"source"` and, when the key is present, `"sources"` into `mflux_spec.json`
    (`qwen_edit.py:591-596`), and the child uses `job["sources"]` as `image_paths` when the key is present
    (`seed_edit_mflux_child.py:95`). A job with `"source": None, "sources": []` therefore reaches
    `QwenImage21Edit.generate_image(image_paths=[])`.
  - The guards allow it: the multi-reference refusal needs `> 1` source (:535-537), `0 <= max_references`
    (:538-541), and `jobs_timeout` weighs a zero-source job as 1 (:471-479).
  - The diffusers branch cannot (`first = jobs[0]["source"]`, :556), and `qwen2511-*` are edit models. Both are
    refused before `run_jobs` (2.1).
  - That mflux's Qwen-Image-2.1 pipeline returns a picture for an empty `image_paths` is the investigation's finding;
    no test runs mflux (the stubs ignore the source). Live check QCLL1 is the first gate.
  - No shipped caller sends zero sources today (`grep` at `7ecfef9`).
- **F2. Pins.**
  - `git diff --stat ef99facfc4331d41325decec3f9b16a2c8e0b818 7ecfef9 -- bin/character character_lib.py
    character_dataset.py bin/ltx-movie` is empty, so `test_mut26` is green at the base. The character commit needs a
    re-pin commit.
  - `location_dataset.py`, `location_lib.py`, `bin/location`, `qwen_edit.py`, `movie_ui_seedgen.py`,
    `movie_ui_server.py` and the page are not in `PIPELINE_FILES`.
  - `movie_ui_batch.py` is not edited, so `test_cl_t34` is untouched.
  - No new file is added to `NEW_PY` **[spec choice]**: new tests go into existing test files, so QET11's tail pin and
    `NEW_PY` do not change (fewer merge conflicts with the sibling branches, Sequencing).
- **F3. `movie_ui_lib.py` needs no change.** `location_argv` and `character_argv` already add
  `--qwen-model ID --lora ID=SCALE...` whenever the job fields carry `qwen_model`, for create and regenerate
  (:1237-1238, :1248-1249, :1281-1282, :1302-1303). The Characters/Locations field rules ("V1" for these tabs) live in
  `movie_ui_server.py` (`character_create_errors`, `location_create_errors` and the regenerate handlers). The approved
  "argv builders amended" is satisfied by tests that pin the text-create and regenerate argv tails (QET35, QET36
  edits) with no code change **[spec choice]**.
- **F4. The stop-around-work block must run several times on the character Qwen path.** Today it is inline in
  `_build_dataset` (:994-1022) and runs once. `location_dataset._with_story_server_stopped` (:418-443) is a copy of
  it. This spec factors the inline block into `character_dataset._with_story_server_stopped` with the same calls,
  order and messages (2.7.4). The image critic spec's F4 notes two defects of that block (a `raise` inside `finally`
  can mask an in-flight exception; the restore is unconditional). They are kept as they are: `create` refuses unless
  the VLM is serving (`vlm_ready`, :1267-1269), so an unconditional restore is correct here, and fixing the masking
  is out of scope.
- **F5. "Scored as today" for `char_01` is a self-comparison.** Today the reference still is scored with
  `score_still(ref_png, ref_png)` and always kept (:1031-1063, :1044). The approved gate "keep >= 7" applied to `char_01`
  therefore scores `char_01` against itself. It catches an unparseable reply (score 0), a VLM that sees no single
  clear character, and a block; it does not measure the match to the descriptor. Stated as Q1 and Review Focus 2;
  a descriptor-match check is D5.
- **F6. Custom LoRAs cannot be recorded (pre-existing).** `_EDIT_LORA_KEYS = {"id", "repo", "file", "scale"}`
  (`character_lib.py:239`, `location_lib.py:65`), but `movie_ui_seedgen.settings_item` gives a `user-*` LoRA the keys
  `id, repo, revision, file, scale, trigger` (checked this session). A seed character or photo location created with
  a custom LoRA fails `write_character`/`write_location` today; the same now holds for the text flows. Not fixed (D7).
- **F7. Regenerate without options resets the selection today.** For a seed-image character and a photo location, a
  regenerate with no `--qwen-model` records the registry default (`cli_selection(None, None)`; pinned by QET22,
  `tests/test_character_tool.py:943-946`, and QET16, `tests/test_location_dataset.py:1919-1922`). The UI always sends
  its Regenerate picker's selection. The Qwen text flows follow the same rule (2.6.5, 2.7.6; Q2).
- **F8. Test pins on today's refusals.** QET14 (`tests/test_location_dataset.py:1875-1899`), QET15
  (`tests/test_location_lib.py:470-490`), QET21 (`tests/test_character_tool.py:897-920`), QET23
  (`tests/test_character_lib.py:596-609`), QET35 and QET36 (`tests/test_movie_ui_qwen_edit.py:256-345`, with the
  constants at :38-39) assert the refusals this feature relaxes. They are edited exactly as Section 6.5 says.
- **F9. Training reads nothing this feature changes.** `train_stills` reads the kept `n` of `manifest.json` items and
  the stills and captions (:1795-1822); `train_video` reads `dataset/videos` and `dataset/captions`. The golden
  training record (`tests/test_location_golden.py`, LG1) passes unedited.

---

## 2. Design (normative)

### 2.1 `movie_ui_seedgen.py` (C1)
1. Right after `DEFAULT_QWEN_MODEL = "qwen21-q4"` (:97), add:

   ```python
   TEXT_TO_IMAGE_FAMILY = "qwen21"     # the only family that draws from text alone (character/location engine spec 2.1)
   ```
2. Right after `qwen_model` (:267-272), add:

   ```python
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
   ```
   For `qwen2511-q4` this returns
   `qwen2511-q4 edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, qwen21-q8 or qwen21-bf16`.
   This text is the single refusal of `qwen2511-*` for text-made stills, in both CLIs and the server.

### 2.2 `qwen_edit.py` (C1)
1. **Docstring**: append one paragraph after the paragraph ending
   "...2026-11-13-extra-reference-images-design.md)." (:14):
   "Text-to-image (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md): run_text_jobs runs
   jobs with no reference image ("source" None, "sources" []) through the same mflux child, for the Qwen-Image-2.1
   models only (movie_ui_seedgen.text_to_image_error); character_dataset and location_dataset call it for a
   descriptor character's reference still and a text location's stills."
2. Append at the end of the file (after `run_jobs`, :649):

   ```python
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
   ```
   The top-level imports do not change (QET11). `run_jobs` is reached through the module global, so a test that
   replaces `qwen_edit.run_jobs` also replaces it here.

### 2.3 `location_lib.py` (C1)
1. The `edit` rule (:312-317) becomes:

   ```python
       if "edit" in data:
           problem = _edit_problem(data["edit"])
           if problem is not None:
               raise LocationError("edit: " + problem)
   ```
   Lines :313-314 (`if data["source"] != "photos": raise LocationError("edit: only a photo location records an edit
   model")`) are removed. `_edit_problem` is not changed (QET15 compares it with `character_lib`'s).
2. Docstring (:3-4): "(schema_version 1, with the optional edit key of
   docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md)" becomes "(schema_version 1, with the optional
   edit key of docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md: on a photo location its photo-edit
   model, on a text location the Qwen-Image-2.1 model that draws its stills,
   docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md)".

**What `edit` holds** (both libraries, every source type): exactly `qwen_edit.settings(model_id, loras)`, the
seed-image/photo shape, for example

```json
"edit": {"qwen_model": {"id": "qwen21-q4", "repo": "mflux-community/qwen-image-2-1-mflux-q4"},
         "loras": [{"id": "uncensored", "repo": "abenzerps/Qwen-Image-2.1-Uncensored-Quantized",
                    "file": "qwen-image-2.1-uncensored-lora.safetensors", "scale": 1.0}],
         "steps": 40, "scheduler": "linear"}
```

There is no strength: Qwen text-to-image and edits have none. The record's top-level `strength` (the render-time
LoRA strength) is unrelated and stays `null`.

**Readers of records.**
- A descriptor `character.json` or a text `location.json` **without** `edit` (every record made before this feature,
  and every Z-Image creation after it) means the Z-Image engine. It loads, regenerates and trains exactly as before;
  nothing migrates or rewrites it.
- **With** `edit` it means the Qwen engine; the selection is `qwen_edit.selection_of(data["edit"])`.
- A seed-image or photo record keeps today's meaning (with or without `edit`).
- A checkout older than this feature refuses to load a descriptor/text record that has `edit` ("edit: only a ...
  records an edit model"). The library is per host, so this matters only when a host runs an older checkout over a
  library written by a newer one (Q6).

### 2.4 `location_dataset.py` (C1)
1. **Constants.** `PHOTO_ONLY` (:250) is removed (no reader is left). In its place:

   ```python
   ENGINE_KEPT = ("--qwen-model and --lora apply only to photo locations and to text locations created with "
                  "--qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a location was "
                  "created with")
   TEXT_SKILL = "location_qwen_text"      # content_safety's skill label of the Qwen text-to-image stills (engine spec 2.4)
   ```
2. **`_child_spec`** (:480-498). Its docstring becomes
   `("generate", spec), ("qwen-text", spec), ("edit", spec) or (None, None) for the image jobs of entries.` The text
   branch (:484-487) becomes:

   ```python
       if data["source"] == "text":
           jobs = [{"prompt": e["prompt"], "output_path": still_path(loc_dir, e["n"]),
                    "seed": e["seed"], "width": WIDTH, "height": HEIGHT} for e in entries]
           if "edit" not in data:
               return "generate", {"jobs": jobs, "loras": None}
           edit_model, edit_loras = qwen_edit.selection_of(data["edit"])
           return "qwen-text", {"jobs": jobs, "skill": TEXT_SKILL,
                                "edit": {"qwen_model": edit_model, "loras": edit_loras}}
   ```
3. **`_render`** (:501-509) gains a middle branch:

   ```python
       if child == "generate":
           ...                                                   # unchanged
       elif child == "qwen-text":
           _with_story_server_stopped(qwen_edit.memory_floor(spec["edit"]["qwen_model"]), lambda: (
               _run_qwen_text(spec, loc_dir, step)))
       else:
           ...                                                   # unchanged
   ```
   The banner stays `=== %s: %d stills ===`, so it reads `=== qwen-text: 24 stills ===`. The steps are
   `qwen-text`, `qwen-text-round2`, `qwen-text-round3` (the existing `"%s-round%d" % (child, r)`).
4. **New `_run_qwen_text(spec, loc_dir, step)`**, right after `_render`:

   ```python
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
   ```
5. **`_record`** (:582-607): the `generator` value and the `edit` key become:

   ```python
                   "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                                 if child in ("edit", "qwen-text")
                                 else "Z-Image" if not photo_mode else "photos only")}
       if child in ("edit", "qwen-text"):
           manifest["edit"] = data["edit"]
   ```
   For every child kind of today this gives today's values ("generate" → "Z-Image"; "edit" → the label; None with
   24 photos → "photos only").
6. **`create`** (:796-885):
   - Lines :821-829 become:

     ```python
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
     ```
     A text create with `--lora` alone therefore exits 2 with `--lora needs --qwen-model` (cli_selection's text), and
     `--qwen-model ID` with no `--lora` means no LoRA (the flags' existing meaning).
   - Right after the editor check `if photos and len(photos) < location_lib.TOTAL_STILLS: ...` (:842-845), add:

     ```python
         elif qwen_text:
             problem = character_dataset.edit_selection_problem(edit_model, edit_loras)
             if problem:
                 return _error(problem)
     ```
   - The record: `if photos:` before `data["edit"] = qwen_edit.settings(edit_model, edit_loras)` (:880) becomes
     `if photos or qwen_text:`.
   - The print (:883-884) gains a branch:

     ```python
             if photos and len(photos) < location_lib.TOTAL_STILLS:
                 print("edit model: %s" % qwen_edit.generator_text(edit_model, edit_loras))
             elif qwen_text:
                 print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))
     ```
7. **`_regenerate`** (:888-968):
   - Lines :899-907 become:

     ```python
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
     ```
   - After the photo editor check (:923-926), add `elif qwen_text:` with the same three lines as 2.4.6's
     `edit_selection_problem` block.
   - Under the lock (:953-954): `if data["source"] == "photos":` before `data["edit"] = ...` becomes
     `if data["source"] == "photos" or qwen_text:`.
   - The print (:959-960) gains `elif qwen_text: print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))`.
   - So a regenerate of a Qwen text location with no options records the registry default (`qwen21-q4` with
     `uncensored` 1.0) and stays Qwen; with options it records them (F7).
8. **Docstring.**
   - Lines :5-6 "24 Z-Image text2img stills of the description (text mode)," become "24 text-to-image stills of the
     description (text mode: Z-Image, or Qwen-Image-2.1 when the location was created with --qwen-model, its
     location.json edit key; docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md),".
   - In the paragraph starting "Top-level imports are stdlib" (:14-17), the sentence "All image work runs in
     character_dataset's own child processes (run_zimage_child, run_edit_child), so
     character_dataset.busy_process's markers cover location work." gains, before its full stop, "; a text
     location's Qwen stills run through qwen_edit.run_text_jobs (seed_edit_mflux_child.py, which busy_process also
     sees)".

### 2.5 `bin/location` (C1)
1. Docstring (:13-19): "Without --photo the 24 stills are drawn from --description by Z-Image." becomes "Without
   --photo the 24 stills are drawn from --description by Z-Image, or, with --qwen-model (a Qwen-Image-2.1 model:
   qwen21-q4, qwen21-q8 or qwen21-bf16), by Qwen-Image-2.1 text-to-image; --regenerate keeps the engine a location
   was created with." The sentence "Photo edits (and their top-up rounds) use the Qwen edit model of --qwen-model
   (default qwen21-q4 with the uncensored LoRA); text stills stay Z-Image." becomes "Photo edits (and their top-up
   rounds) use the Qwen edit model of --qwen-model (default qwen21-q4 with the uncensored LoRA)."
2. The `--qwen-model` help (:76-78) becomes:
   `"photo locations: the Qwen edit model of the edits (qwen21-q4, qwen21-q8, qwen21-bf16, qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs); text locations: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the 24 stills instead of Z-Image"`.

### 2.6 `character_lib.py` (C2)
The `edit` rule (:483-488) becomes:

```python
    if "edit" in data:
        problem = _edit_problem(data["edit"])
        if problem is not None:
            raise CharacterError("edit: " + problem)
```

Lines :484-485 (`if data["source"].get("type") != "seed_image": raise CharacterError("edit: only a seed-image
character records an edit model")`) are removed. Nothing else changes. The schema stays shape-only (QE31): it does
not check the family of a descriptor record's model; the CLI does (2.7.6), and `run_text_jobs` refuses a non-qwen21
model at run time.

### 2.7 `character_dataset.py` (C2)

#### 2.7.1 Docstring
Lines :13-15 "...; descriptor datasets are Z-Image text2img (zimage)." become "...; descriptor datasets are Z-Image
text2img (zimage), or, when character.json has an edit key (a descriptor character created with --qwen-model, a
Qwen-Image-2.1 model), one Qwen text-to-image reference still char_01 and 23 Qwen edits of it
(docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md)."

#### 2.7.2 Constants and helpers (after `_dataset_plan`, :909, before `build_dataset`)

```python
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
```

`ENGINE_KEPT` and `TWO_SOURCE_QWEN` replace `SEED_ONLY` at :1132 (2.7.6). `SEED_MAX` (:1131) is read at call time.
`hashlib` and `contextlib` are already imported (:26, :24); the top-level imports do not change.

#### 2.7.3 `run_text_child(spec, char_dir, step)` (right after `_run_registry_edit`, :1891)

```python
def run_text_child(spec, char_dir, step):
    """The Qwen text-to-image jobs of spec (engine spec 2.7.3; no reference image) through qwen_edit.run_text_jobs,
    logged to logs/<stamp>-<step>.log and screened as spec["skill"]; returns run_edit_child's report shape. A failure
    or an unavailable selection raises DatasetError."""
    log = step_log_path(char_dir, step)
    edit = spec["edit"]
    print("Running: %s text-to-image of %d stills; log: %s" % (qwen_edit.label(edit["qwen_model"]), len(spec["jobs"]), log))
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
```

#### 2.7.4 `_with_story_server_stopped(min_gib, work)` (right after `reference_prompt`)
The inline block of `_build_dataset` (:995-1022) moves here unchanged in behaviour: the same calls, in the same
order, with the same messages.

```python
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
```

#### 2.7.5 `_qwen_reference(data, char_dir, stills_dir, json_path)` (right after `_with_story_server_stopped`)

```python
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
```

- The retry seed string is exactly `"character-reference:%d:%d" % (seed, attempt)` with `attempt` 2 or 3, hashed with
  sha256, the first 8 hex digits as an int, `& SEED_MAX`. Example: seed 0, attempt 2 gives 345009524.
- The last failed attempt's `char_01.png`, when it exists (a low score), stays on disk for inspection
  **[spec choice]**; the next regenerate wipes `dataset/`.
- A `RuntimeError` from `score_still` (the VLM failed) propagates: `build_dataset` prints it and returns 1, as today.

#### 2.7.6 `create` (:1135-1343)
1. `SEED_ONLY` (:1132) is replaced by:

   ```python
   ENGINE_KEPT = ("--qwen-model and --lora apply only to seed-image characters and to descriptor characters created "
                  "with --qwen-model; %s was drawn by Z-Image, and --regenerate keeps the image engine a character was "
                  "created with")
   TWO_SOURCE_QWEN = ("CHARACTER_TWO_SOURCE is set, but the two-source dataset is Z-Image only and cannot use the Qwen "
                      "engine; unset CHARACTER_TWO_SOURCE, or create the character without --qwen-model")
   ```
2. Regenerate branch, :1165-1167 become:

   ```python
           seed_mode = data["source"]["type"] == "seed_image"
           qwen_text = not seed_mode and "edit" in data
           if not seed_mode and not qwen_text and qwen_args != (None, None):
               return _error(ENGINE_KEPT % name)
   ```
3. Create branch, :1230-1232 become:

   ```python
           seed_mode = seed_path is not None
           qwen_text = not seed_mode and qwen_args != (None, None)
   ```
4. :1234-1238 become (the first line changes, then a new block follows):

   ```python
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
   ```
   `review` (:1239) is unchanged (`seed_mode and not no_review`). The editor checks (:1243-1252): `elif seed_mode:`
   (:1249) becomes `elif seed_mode or qwen_text:`. The legacy branch (:1243) is unreachable for `qwen_text`, because
   `qwen2511-bf16` was refused.
5. Persistence under the lock (:1274-1288): `if seed_mode:` before `new_edit = ...` (:1275) becomes
   `if seed_mode or qwen_text:`. The print `if seed_mode: print("edit model: ...")` (:1287-1288) gains
   `elif qwen_text: print("image engine: %s" % qwen_edit.generator_text(edit_model, edit_loras))`.
6. The new record (:1338-1342): `if seed_path is not None:` before `data["edit"] = ...` (:1338) becomes
   `if seed_path is not None or qwen_text:`; the print `if seed_path is not None: print("edit model: ...")`
   (:1341-1342) gains the same `elif qwen_text:` `image engine` line.
7. Outcomes: a descriptor create with `--qwen-model qwen21-*` records `edit` and builds the Qwen dataset; with
   `--lora` alone it exits 2 `--lora needs --qwen-model`; with `qwen2511-*` it exits 2 with 2.1's text; a regenerate
   keeps the engine of the record (F7, Q2).

#### 2.7.7 `_generate_edits` (:931-958)
The signature becomes `_generate_edits(data, plan, char_dir, stills_dir, review, source)`. The docstring's first
sentence becomes "Edit source (seed.png, or char_01 on the Qwen descriptor path) into every plan entry in a qwenedit
child; ...". In `spec_for`, `"image": os.path.join(char_dir, "seed.png")` (:937) becomes `"image": source`.

#### 2.7.8 `_build_dataset` (:961-1116)
1. After `seed_mode = ...` (:969), add `qwen_text = not seed_mode and "edit" in data       # engine spec 2.7.8`.
   Between the seed branch (:970-978) and the descriptor branch (:979-992) insert:

   ```python
       elif qwen_text:
           plan = [entry for entry in edit_plan() if entry["n"] != 1]
   ```
   The 24-entry Z-Image `VARIANTS` plan (`_dataset_plan`) is not built on this path: `char_01` uses its first prompt
   (`reference_prompt`), and the 23 edits use `edit_plan()`'s `EDIT_PROMPT` instructions for `VARIANTS` 2-24, in
   `edit_plan`'s order.
2. Lines :994-1022 become:

   ```python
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
   ```
   For the seed and Z-Image paths the external sequence is today's: `story_server("stop")`,
   `wait_for_avail(min_gib, AVAIL_WAIT_S)`, the child, `restore_story_server(...)`, `wait_for_vlm`.
3. `ref_n` and the blocked-reference abort (:1024-1029) are unchanged. On the Qwen path `char_01` exists when
   `_qwen_reference` returns and the edits never write it, so the abort cannot fire there.
4. The score set (:1032-1033) becomes:

   ```python
       gen_prompts = {entry["n"]: entry["prompt"] for entry in plan}
       if qwen_text:
           gen_prompts[1] = reference_prompt(data["descriptor"])
       score_ns = ([0] if seed_mode else [1] if qwen_text else []) + sorted(entry["n"] for entry in plan)
   ```
   The loop is unchanged: `char_01` is scored again against itself (one extra VLM call, the same reply at
   temperature 0) and always kept as the reference; its caption comes from that check **[spec choice]**.
5. The manifest (:1065-1073) becomes:

   ```python
       manifest = {..., "generator": (qwen_edit.generator_text(*qwen_edit.selection_of(data["edit"]))
                                      if seed_mode or qwen_text else "Z-Image")}
       if seed_mode or qwen_text:
           manifest["edit"] = data["edit"]
       if qwen_text:
           manifest["reference_attempts"] = reference_attempts
       manifest["items"] = items
   ```
   The other keys and their order are unchanged, so a Qwen descriptor manifest's key order is `seed_image, trigger,
   class_noun, descriptor, seed, min_score, reference, face_height, generator, edit, reference_attempts, items`.
   `reference_attempts` items are exactly `{"attempt", "seed", "identity_score" (int, or null when blocked), "kept",
   "reason" (null when kept)}`.
6. Everything after the manifest is unchanged. The descriptor texts apply (the too-few fix 'edit "descriptor" ... add
   --new-seed for different stills' and the descriptor `next:` line), because `seed_mode` is False.

#### 2.7.9 What the 23 edits use
- Source: `<dataset>/stills/char_01.png` (1024x640), the accepted attempt.
- Seed: `data["seed"]` for every edit, as on the seed-image path, not the accepted retry seed **[spec choice]**.
- Model and LoRAs: the record's `edit` selection, through `run_edit_child` → `_run_registry_edit` → `run_jobs`
  (skill `character_edit`, stage `<stem>.pending.png`), exactly as a seed-image character.
- Score reference: `char_01` (`ref_n = 1`). There is no `char_00` and no `seed.png`, `seed_face.json` or
  `description.json`.

### 2.8 `bin/character` (C2)
1. Usage line :8 `                        [--trigger WORD] [--seed N]` becomes
   `                        [--trigger WORD] [--seed N] [--qwen-model ID] [--lora ID=SCALE ...]`.
2. After the sentence ending "...docs/superpowers/specs/2026-10-21-character-seed-edit-design.md." (:21), insert:
   "A --descriptor create draws its 24 stills with Z-Image, or, with --qwen-model (a Qwen-Image-2.1 model: qwen21-q4,
   qwen21-q8 or qwen21-bf16), draws the reference still char_01 by Qwen text-to-image (up to 3 seeds) and edits it
   into the other 23 (docs/superpowers/specs/2026-11-28-qwen-character-location-engine-design.md); --regenerate keeps
   the engine a character was created with."
3. The last sentence of the environment paragraph (:36-37) "Both apply to --descriptor creates only; a --seed-image
   create always edits the seed." becomes "Both apply to Z-Image --descriptor creates only (CHARACTER_TWO_SOURCE
   with --qwen-model is refused); a --seed-image create always edits the seed."
4. The `--qwen-model` help (:75-76) becomes:
   `"seed-image characters: the Qwen edit model of the dataset edits (qwen21-q4, qwen21-q8, qwen21-bf16, qwen2511-q4, qwen2511-bf16; default qwen21-q4 with its default LoRAs); descriptor characters: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8, qwen21-bf16) draws the reference still and edits it instead of Z-Image"`.

### 2.9 `movie_ui_server.py` (C4)
1. Right before `def _edit_given(body):` (:794), add:

   ```python
   CHARACTER_ENGINE_KEPT = ("qwen_model and loras apply only to seed-image characters and to descriptor characters "
                            "created with a Qwen engine; this character was drawn by Z-Image, and Regenerate keeps its "
                            "image engine")
   LOCATION_ENGINE_KEPT = ("qwen_model and loras apply only to photo locations and to text locations created with a "
                           "Qwen engine; this location was drawn by Z-Image, and Regenerate keeps its image engine")
   ```
2. `character_create_errors`, :1524-1530 become:

   ```python
       if _edit_given(body):
           model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
           if error is not None:
               errors.append(error)
           elif seed is None:
               text = seedgen.text_to_image_error(model_id)
               if text is not None:
                   errors.append(text)
   ```
3. `_h_character_create`, :1561 `if _edit_given(body) and fields["seed_upload"]:` becomes `if _edit_given(body):`.
   The 409 availability check and the two field keys then apply to descriptor creates too.
4. `_h_character_regenerate`, :1680-1685 (from `if isinstance(source, dict) and source.get("type") == "descriptor":`
   to the end of its `else`) become:

   ```python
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
   ```
5. `location_create_errors`, :2170-2176 become the 2.9.2 block with `elif not photos:` in place of
   `elif seed is None:`.
6. `_h_location_create`, :2240 `if _edit_given(body) and fields["photo_uploads"]:` becomes `if _edit_given(body):`.
   The 409 check runs when fewer than 24 photos are given, which includes a text create.
7. `_h_location_regenerate`, :2286-2291 (from `if isinstance(record, dict) and record.get("source") == "text":` to
   the end of its `else`) become:

   ```python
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
   ```
8. No import changes: the server uses `seedgen` only (`test_mut25`'s allowed list). It never imports `qwen_edit`,
   `character_dataset`, `location_dataset`, `character_lib` or `location_lib`.

### 2.10 The page (C4)

#### 2.10.1 `index.html`
1. Characters: right before `<div id="ch-cq-qwen-box" class="wide" hidden>` (:300), insert:
   `    <label id="ch-engine-box">Image engine <select id="ch-engine"><option value="zimage" selected>Z-Image</option><option value="qwen">Qwen-Image-2.1</option></select></label>`
2. :301's label text `Qwen edit model (seed-image edits)` becomes
   `Qwen model (seed-image edits; with a descriptor, the Qwen-Image-2.1 stills)`.
3. :329's label text `Qwen edit model for Regenerate` becomes `Qwen model for Regenerate`.
4. Locations: right before `<div id="lo-cq-qwen-box" class="wide" hidden>` (:353), insert:
   `    <label id="lo-engine-box">Image engine <select id="lo-engine"><option value="zimage" selected>Z-Image</option><option value="qwen">Qwen-Image-2.1</option></select></label>`
5. :354's label text `Qwen edit model (photo edits)` becomes
   `Qwen model (photo edits; without photos, the Qwen-Image-2.1 stills)`.
6. :378's label text `Qwen edit model for Regenerate` becomes `Qwen model for Regenerate`.

The engine boxes carry no `hidden` attribute: the form opens in descriptor/text mode, and the JS hides them when a
seed, a seed folder or photos are chosen. No `style=`, inline handler or URL is added.

#### 2.10.2 `app.js`: the picker's family limit
1. :2057 `const p = {state: null, key: "", wanted: null};` becomes
   `const p = {state: null, key: "", wanted: null, family: null};`.
2. Right after the `function enabled(id) { ... }` line (:2064), which stays byte-identical (QET38), add:

   ```js
       // Character/location engine spec 2.10.2: with p.family set (text-made stills), only that family's models are offered.
       function allowed(id) { return enabled(id) && (id === "as-is" || !p.family || seedQwenEntry(id).family === p.family); }
   ```
3. Right after `p.select = function (model, loras) { ... };` (:2092-2096), add:
   `    p.limit = function (family) { p.family = family; };`
4. In `p.render`:
   - :2138 `: seedQwenEntry(id).label + (enabled(id) ? "" : " — unavailable");` becomes
     `: seedQwenEntry(id).label + (!enabled(id) ? " — unavailable" : allowed(id) ? "" : " — edits only (needs a source image)");`;
   - :2139 `option.disabled = !enabled(id);` becomes `option.disabled = !allowed(id);`;
   - :2142 `if (!enabled(chosen)) {` becomes `if (!allowed(chosen)) {`;
   - :2143 `return enabled(m.id);` becomes `return allowed(m.id);`;
   - :2144 `if (enabled(registry.default_model))` becomes `if (allowed(registry.default_model))`.
   The "Unavailable here" note keeps using `enabled` (it lists probe failures only).
5. In `p.reason`, right after `if (p.state.model === "as-is") { return ""; }` (:2223), add:

   ```js
       const limited = seedQwenEntry(p.state.model);
       if (p.family && limited && limited.family !== p.family) {
         return limited.label + " edits a source image and cannot make a picture from text alone; choose a Qwen-Image-2.1 model";
       }
   ```

#### 2.10.3 `app.js`: Characters
1. `openCharacter` :2670 `if (res.data.character.source.type === "seed_image") {` becomes
   `if (res.data.character.source.type === "seed_image" || res.data.character.edit) {`.
2. `updateCharacterButtons` :2686-2696 (from `CHARACTER_PICKER.update();` to `$("#ch-regenerate").disabled = ...;`)
   become:

   ```js
       show($("#ch-engine-box"), !seedOn);
       const textQwen = !seedOn && $("#ch-engine").value === "qwen";
       CHARACTER_PICKER.limit(textQwen ? "qwen21" : null);
       CHARACTER_PICKER.update();
       show($("#ch-cq-qwen-box"), seedOn || textQwen);
       const createReason = seedOn || textQwen ? CHARACTER_PICKER.reason() : "";
       $("#ch-cq-reason").textContent = createReason;
       if (createReason) { $("#ch-create").disabled = true; }
       const record = S.character ? S.character.character : null;
       const seedCharacter = Boolean(record && record.source.type === "seed_image");
       const qwenCharacter = Boolean(record && record.source.type === "descriptor" && record.edit);
       CHARACTER_REGEN_PICKER.limit(qwenCharacter ? "qwen21" : null);
       CHARACTER_REGEN_PICKER.update();
       show($("#ch-rq-qwen-box"), seedCharacter || qwenCharacter);
       const regenReason = seedCharacter || qwenCharacter ? CHARACTER_REGEN_PICKER.reason() : "";
       $("#ch-rq-reason").textContent = regenReason;
       $("#ch-regenerate").disabled = Boolean(regenReason);
   ```
3. `createCharacter`: right after the upload `try { ... } catch (err) { ... }` block (:2719-2724), add
   `const textQwen = !file && $("#ch-engine").value === "qwen";`. In the body (:2728), `qwen_model: file ? ... : null,
   loras: file ? ... : null` becomes `qwen_model: file || textQwen ? CHARACTER_PICKER.selection().model : null,
   loras: file || textQwen ? CHARACTER_PICKER.selection().loras : null`.
4. `setupCharacters`: right after `$("#ch-seed-file").addEventListener("change", updateCharacterButtons);`, add
   `$("#ch-engine").addEventListener("change", updateCharacterButtons);`.
5. The `#ch-regenerate` handler: `if (S.character.character.source.type === "seed_image") {` becomes
   `if (S.character.character.source.type === "seed_image" || S.character.character.edit) {`.

#### 2.10.4 `app.js`: Locations
1. `openLocation` :2878 `if (loc.source === "photos") {` becomes `if (loc.source === "photos" || loc.edit) {`.
2. `updateLocationButtons` :2898-2908 (from `LOCATION_PICKER.update();` to `$("#lo-regen").disabled = ...;`) become:

   ```js
       show($("#lo-engine-box"), !photosOn);
       const textQwen = !photosOn && $("#lo-engine").value === "qwen";
       LOCATION_PICKER.limit(textQwen ? "qwen21" : null);
       LOCATION_PICKER.update();
       show($("#lo-cq-qwen-box"), photosOn || textQwen);
       const createReason = photosOn || textQwen ? LOCATION_PICKER.reason() : "";
       $("#lo-cq-reason").textContent = createReason;
       if (createReason) { $("#lo-create").disabled = true; }
       const loc = S.location ? S.location.location : null;
       const photoLocation = Boolean(loc && loc.source === "photos");
       const qwenLocation = Boolean(loc && loc.source === "text" && loc.edit);
       LOCATION_REGEN_PICKER.limit(qwenLocation ? "qwen21" : null);
       LOCATION_REGEN_PICKER.update();
       show($("#lo-rq-qwen-box"), photoLocation || qwenLocation);
       const regenReason = photoLocation || qwenLocation ? LOCATION_REGEN_PICKER.reason() : "";
       $("#lo-rq-reason").textContent = regenReason;
       $("#lo-regen").disabled = Boolean(regenReason);
       $("#lo-desc-save").disabled = qwenLocation && Boolean(regenReason);
   ```
3. `createLocation`: right after the upload loop's `try { ... } catch (err) { ... }` (:2915-2923), add
   `const textQwen = !uploads.length && $("#lo-engine").value === "qwen";`. In the body (:2927), `uploads.length ?`
   becomes `uploads.length || textQwen ?` in both places.
4. `setupLocations`: right after `$("#lo-photos").addEventListener("change", updateLocationButtons);`, add
   `$("#lo-engine").addEventListener("change", updateLocationButtons);`.
5. `#lo-desc-save`: the regenerate body (`{ws: S.ws, description: oneLine("#lo-desc-edit"), force: $("#lo-force").checked}`)
   is built first as `const regen = {...};`, then `if (loc.edit) { const pick = LOCATION_REGEN_PICKER.selection();
   regen.qwen_model = pick.model; regen.loras = pick.loras; }`, and the POST sends `regen`. Both statements go right
   after the `askConfirm` guard. The PATCH branch is unchanged.
6. `#lo-regen`: `if (S.location.location.source === "photos") {` becomes
   `if (S.location.location.source === "photos" || S.location.location.edit) {`.

All new text goes in through `textContent` or static markup. There is no `innerHTML`, `style=`, inline handler,
`confirm(` or URL. `app.css` is unchanged.

---

## 3. Exact messages

| Where | Text |
|---|---|
| `seedgen.text_to_image_error` (CLI `Error: ` + it; server 400 item) | `<id> edits a source image and cannot make a picture from text alone; text-made stills need qwen21-q4, qwen21-q8 or qwen21-bf16` |
| `location_dataset.ENGINE_KEPT` | `--qwen-model and --lora apply only to photo locations and to text locations created with --qwen-model; <name> was drawn by Z-Image, and --regenerate keeps the image engine a location was created with` |
| `character_dataset.ENGINE_KEPT` | `--qwen-model and --lora apply only to seed-image characters and to descriptor characters created with --qwen-model; <name> was drawn by Z-Image, and --regenerate keeps the image engine a character was created with` |
| `character_dataset.TWO_SOURCE_QWEN` | `CHARACTER_TWO_SOURCE is set, but the two-source dataset is Z-Image only and cannot use the Qwen engine; unset CHARACTER_TWO_SOURCE, or create the character without --qwen-model` |
| Character reference | stdout `=== reference: char_01 attempt <k> of 3 (Qwen text-to-image, seed <s>) ===` · `reference char_01 attempt <k> of 3: kept (score <n>)` · `reference char_01 attempt <k> of 3: dropped (<reason>)`, reason `blocked by the content screen`, `score <n>` or `unparseable: <error>` · abort `Error: the reference still char_01 failed all 3 Qwen attempts (attempt 1: <reason>; attempt 2: <reason>; attempt 3: <reason>); edit the descriptor in <json path> and run bin/character create <name> --regenerate (add --new-seed for new seeds)` |
| Both runners | `Running: <label> text-to-image of <n> stills; log: <path>` · a failure `Error: <run_jobs failure>; log: <path>` · an unavailable selection `Error: <text>` |
| Both CLIs, Qwen text | `image engine: <qwen_edit.generator_text(model, loras)>` |
| Location banner | `=== qwen-text: <n> stills ===` |
| `movie_ui_server.CHARACTER_ENGINE_KEPT` | `qwen_model and loras apply only to seed-image characters and to descriptor characters created with a Qwen engine; this character was drawn by Z-Image, and Regenerate keeps its image engine` |
| `movie_ui_server.LOCATION_ENGINE_KEPT` | `qwen_model and loras apply only to photo locations and to text locations created with a Qwen engine; this location was drawn by Z-Image, and Regenerate keeps its image engine` |
| Picker | option suffix ` — edits only (needs a source image)` · reason `<label> edits a source image and cannot make a picture from text alone; choose a Qwen-Image-2.1 model` |

Unchanged and still reached: `--lora needs --qwen-model`, `--qwen-model must be one of ...`, the LoRA family text,
`timed out waiting for %d GiB available memory after stopping the story server`, `timed out waiting for the vision
server to come back`, the editor availability texts, the 409 probe texts.

Exit codes are today's: 2 for every refusal before the lock; 1 for a `DatasetError`/`RuntimeError` during the build
(including the 3-attempt abort) and an interrupt; 3 for fewer than 12 kept.

---

## 4. Error handling

| Failure | Outcome |
|---|---|
| `qwen2511-*` for a text-made dataset | CLI exit 2 with the 2.1 text before the lock, nothing created or rewritten; server 400; the picker disables the option. |
| `--lora` without `--qwen-model` on a descriptor/text create | Exit 2 `--lora needs --qwen-model`. |
| Options on a regenerate of a Z-Image descriptor/text record | Exit 2 `ENGINE_KEPT`; server 400 `*_ENGINE_KEPT`; the record is untouched. |
| `CHARACTER_TWO_SOURCE` with the Qwen engine | Exit 2 `TWO_SOURCE_QWEN` (create and regenerate); nothing written. Without Qwen, two-source is unchanged. |
| The selection is not installed or the host is too small | `edit_selection_problem` text, exit 2, before the lock (as photo/seed today). Installed but missing at run time: `run_jobs` raises `Unavailable` → `DatasetError` → exit 1, VLM restored. |
| Memory stays below the floor | `wait_for_avail` times out → `DatasetError` → exit 1; the `finally` restores the VLM with `--wait`. |
| The Qwen child fails or times out | `DatasetError("<failure>; log: <path>")` → exit 1; the VLM is restored. |
| `char_01` blocked | Next attempt with the next seed; no file is scored. |
| `char_01` scores below 7 or is unparseable | Next attempt; the file is removed before the next job. |
| Three `char_01` failures | `DatasetError` (Section 3) → exit 1. No edit job runs. `character.json` keeps `status: "dataset"`, `dataset: null`, its `edit` and its seed. The last low-scored `char_01.png` stays. The VLM is serving. |
| An edit blocked | Scored as today: the item is dropped with `blocked by the content screen`. |
| The VLM fails during a check | `RuntimeError` → exit 1, as today. |
| Interrupt (Ctrl-C, SIGTERM, SIGHUP, Cancel) while Qwen runs | `KeyboardInterrupt` in `work` → detached restore → `build_dataset` prints the abort line and returns 1 → exit 1, as today. |
| Interrupt while the VLM checks | Nothing to restore (the VLM is serving); exit as today. |
| A location text-Qwen top-up round | Today's rules unchanged (busy check, skip rules, failure in a round). |

---

## 5. Memory and VLM sequencing

**The rule.** These flows keep their own coordination: `story_server("stop")`, `wait_for_avail(floor,
AVAIL_WAIT_S)`, the Qwen child, then `restore_story_server(wait=True)` and `wait_for_vlm(VLM_WAIT_S)` in a `finally`
(detached restore after an interrupt). They never call `qwen_edit.wait_for_memory`. The floor is
`qwen_edit.memory_floor(model_id)` (q4 20, q8 32, bf16 56 GiB; a zero-reference job adds nothing). `job_vlm` is
unchanged (`"required"` for character/location create and regenerate), so the VLM is serving when the tool starts,
and `create` refuses otherwise (`vlm_ready`).

**Character, Qwen descriptor path** (k = 1..3 reference attempts):

```
step  Qwen child                                        VLM :8177
0     -                                                 SERVING (preflight vlm_ready)
1a    story-server stop; wait_for_avail(floor)          STOPPED
1b    char_01 text-to-image, 1 job, seed reference_seed(seed, k)
1c    exited                                            restore --wait; wait_for_vlm
1d    -                                                 SERVING: score_still(char_01, char_01)
      kept -> step 2; dropped and k < 3 -> 1a with k + 1; dropped and k == 3 -> DatasetError, exit 1 (VLM SERVING)
2a    story-server stop; wait_for_avail(floor)          STOPPED
2b    23 edits from char_01 (one child)
2c    exited                                            restore --wait; wait_for_vlm
3     -                                                 SERVING: score 24 stills (char_01 first), captions, mp4s
```

- The VLM stops and starts once per attempt plus once for the edits: 2 cycles when the first attempt passes, at most
  4. Today's descriptor path has 1. Each start is one model load (QCLL6 measures it).
- **Never resident together:** every Qwen job (1b, 2b) runs between a stop and its restore, after
  `wait_for_avail(floor)`; every VLM call (1d, 3) runs after `wait_for_vlm` returned True.
- **Left serving:** every stop is inside `_with_story_server_stopped`, whose `finally` restores the VLM on every exit
  path: synchronously with `--wait` after success or an exception, detached after an interrupt (the restore gives the
  server a launchd parent, so the cancel sweep cannot reach it). Between steps the VLM is serving.
- Pre-existing behaviour kept (F4): if the synchronous restore's `wait_for_vlm` times out, the `DatasetError` raised in
  `finally` replaces an in-flight exception.

**Location, Qwen text path**: today's sequence with another child: round 1 is one stop → 24 text-to-image jobs →
restore → 24 checks; each top-up round (at most 2) is one stop → the dropped stills → restore → their checks. At most
3 cycles, as today (LYK4).

**Content screen labels [spec choice]:** the text-to-image outputs are screened under their own labels,
`character_qwen_text` and `location_qwen_text`, so `content_safety.log` tells them apart from the edits
(`character_edit`, `location_edit`, unchanged).

---

## 6. Tests

Every test fakes the VLM, the story server, the gates and the Qwen run; none runs mflux, a model or a server. One
fake is shared by the new tests of a file:

- **`_FakeRunJobs(monkeypatch, events=None, blocked=(), failure_at=None, fakes=None)`** replaces `qwen_edit.run_jobs` (signature
  `model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None, noun="job"`). It records each
  call as a dict with those names (`jobs` deep-copied) plus `existed`, the list of `os.path.exists(job["output_path"])`
  at the start of the call. For each job it writes a `width`x`height` RGB PNG at
  `output_path`, except when `(call_index, n)` (1-based call index) is in `blocked` (status `blocked`, no file). With
  `failure_at == call_index` it writes nothing and returns every job `failed` with failure
  `"Qwen-Image-2.1 q4 child exited 1: boom"`. When `events` is a list it appends `"qwen:%d" % len(jobs)`. Returns
  `(results, failure)` in `run_jobs`'s shape.
- In `tests/test_location_dataset.py` a Qwen test passes `events=fakes.server_calls` and `fakes=fakes`; with `fakes`
  the fake also appends `({"jobs": jobs}, "run_jobs")` to `fakes.child_specs`, so `_Fakes(rounds=...)` advances per
  Qwen round.
- In `tests/test_character_tool.py`, `_REAL_RUN_EDIT_CHILD = character_dataset.run_edit_child` is captured at module
  level; a Qwen test builds `_Fakes(...)`, then sets `character_dataset.run_edit_child` back to it (so the edits go
  through `_run_registry_edit` into the fake `run_jobs`) and sets `character_dataset.run_zimage_child` to a function
  that calls `pytest.fail`. To log VLM order it wraps `character_dataset.vlm_call` so each call appends `"check"` to
  `fakes.server_calls` before delegating, passes `events=fakes.server_calls` to `_FakeRunJobs`, and replaces
  `character_dataset.image_data_url` with `lambda path, max_side=768: "file:" + path` so each check names its
  images.

`UNC` is `[{"id": "uncensored", "scale": 1.0}]` (each file's existing constant).

### 6.1 C1: `tests/test_qwen_edit.py` (append)
- **QCLT1 `text_to_image_error`.** None for `qwen21-q4`, `qwen21-q8`, `qwen21-bf16`; the exact 2.1 text for
  `qwen2511-q4` and `qwen2511-bf16`; `seedgen.TEXT_TO_IMAGE_FAMILY == "qwen21"`; `qe.text_to_image_problem` returns
  the same values.
- **QCLT2 `text_jobs`.** Two items with extra keys `width`/`height`: `n` 1 and 2, `source` None, `sources` [],
  `stage_path` `<dir>/char_01.pending.png`, prompt, seed and output path carried; the input dicts are unchanged.
- **QCLT3 `run_text_jobs`.** With `qe.run_jobs` replaced by a recorder: called once with
  `("qwen21-q4", UNC, text_jobs(items), 1024, 640, "location_qwen_text", "<tmp>/logs/x")` and `log_path="<tmp>/logs/x.log"`;
  the report keys are exactly `output_path, status, seconds`; a recorder failure is returned as is.
  `"qwen2511-q4"` raises `qe.Unavailable` with the 2.1 text and makes no call.
- **QCLT4 The zero-source mflux spec.** With the `env` fixture and `_mflux_ready(env)`, the real `run_jobs` over
  `text_jobs` of three items through the mflux stub: no failure, three `ok`; the stub's recorded spec jobs are
  `{"n", "seed", "prompt", "source": None, "sources": [], "output_path": <stage>}`; `qe.jobs_timeout(text_jobs(items))
  == 3600`; every output screened with the given skill.
- **QCLT5 The child takes zero images.** With `st.child_fakes`, `seed_edit_mflux_child.main` on a qwen21 spec whose
  job has `"source": None, "sources": []` calls `generate_image` with `image_paths=[]` and exits 0.

### 6.2 C1: Locations
**`tests/test_location_lib.py`**
- **QCLT6 The text `edit` key.** `lt.harbour(lib)` with `edit=EDIT` validates and round-trips through
  `write_location`/`load_location`; every `_bad_edits()` case on it is refused with `"edit: " + text`; without `edit`
  it validates; the photo cases of QET15 are unchanged.

**`tests/test_location_dataset.py`** (with `_Fakes`, `_create_args`, `_floors`, `_record`, `_manifest`)
- **QCLT7 A Qwen text create.** `create(description=HARBOUR, seed=7, qwen_model="qwen21-q4", lora=["uncensored=1"])`
  returns 0.
  - One `run_jobs` call: model `qwen21-q4`, loras `UNC`, width 1024, height 640, skill `location_qwen_text`; 24 jobs
    with `n` 1..24, `source` None, `sources` [], prompt `gen_prompt(view, time, weather, description)` per
    `VARIANTS`, seed 7, `output_path` `stills/loc_NN.png`, `stage_path` `stills/loc_NN.pending.png`; `work_dir` is
    `<loc>/logs/<stamp>-qwen-text` and `log_path` that plus `.log`.
  - `fakes.server_calls == ["stop", "qwen:24", "restore-wait"]`; `floors == [20.0]`.
  - The checks are `CHECK_TEXT_PROMPT` for stills 1..24.
  - `location.json` `edit == qwen_edit.settings("qwen21-q4", UNC)`, `source == "text"`, `photos == []`.
  - The manifest `generator == qwen_edit.generator_text("qwen21-q4", UNC)`, `edit` equals the record's, and its keys
    after `generator` are exactly `["edit", "variant_set", "rounds", "items"]`; `variant_set == "outdoor"`.
  - stdout has `=== qwen-text: 24 stills ===` and `image engine: <generator text>`; `run_zimage_child` is never
    called.
- **QCLT8 Indoor.** A description with an indoor word: the 24 prompts are `indoor_prompt` of `INDOOR_VARIANTS` and
  `variant_set == "indoor"`.
- **QCLT9 Top-up rounds.** `rounds=[first, first, {}]` with stills 4..16 scoring 5 in `first`: three `run_jobs` calls
  of 24, 13 and 13 jobs; rounds 2 and 3 hold only the dropped stills, each seeded `topup_seed(seed, r, n)`, still
  zero sources; their `work_dir`s end `-qwen-text-round2` and `-qwen-text-round3`; `manifest["rounds"]` kept counts
  `[11, 11, 24]`; the server calls are three stop/restore-wait pairs around the three `qwen:` events.
- **QCLT10 `qwen2511` is refused.** Text create with `qwen_model` `qwen2511-q4`, then `qwen2511-bf16`: exit 2, the
  2.1 text as the last stderr line, no location directory, no `run_jobs` call. A regenerate of a Qwen text location
  with `qwen2511-q4`: exit 2, `location.json` byte-equal.
- **QCLT11 Z-Image is unchanged.** A text create with no options: one `run_zimage_child` call whose spec equals
  LD5's expected spec, step `generate`; the record has no `edit`; the manifest `generator == "Z-Image"` with no `edit`
  key; no `run_jobs` call; no `image engine:` line.
- **QCLT12 Regenerate keeps the Qwen engine.** After QCLT7's create: `--regenerate --new-seed` (no options) records
  `qwen_edit.settings("qwen21-q4", UNC)` under the lock with seed 8 (the `write_location` spy of QET16), runs one
  24-job `run_jobs` call seeded 8 and no Z-Image child, and prints `image engine: ...`. `--regenerate
  qwen_model="qwen21-q8"` records `settings("qwen21-q8", [])`. `--regenerate description=<new>` rebuilds the 24 jobs
  with the new description. `stills/` holds only the new 24 files after each run.
- **QCLT13 A Z-Image record keeps Z-Image.** After QCLT11's create: `--regenerate qwen_model="qwen21-q4"` and
  `--regenerate lora=["uncensored=1"]` each exit 2 with `ENGINE_KEPT % "harbour-street"`, and `location.json` is
  byte-equal; a plain `--regenerate` runs Z-Image.
- **QCLT14 Failures.** `failure_at=1`: exit 1, the last stderr line `Error: Qwen-Image-2.1 q4 child exited 1: boom;
  log: <path>`, server calls `["stop", "qwen:24", "restore-wait"]`, status `dataset`. `edit_selection_problem` returning
  `"X is unavailable: Y"`: exit 2 with that text before the lock, no directory. `qe.run_jobs` raising
  `qe.Unavailable("gone")`: exit 1, `Error: gone`.

**`tests/test_location_tool.py`**
- **QCLT15 Help.** `create --help` (whitespace-joined) contains `text locations: a Qwen-Image-2.1 model (qwen21-q4,
  qwen21-q8, qwen21-bf16) draws the 24 stills instead of Z-Image`; the module docstring no longer contains `text
  stills stay Z-Image`.

### 6.3 C2: Characters
**`tests/test_character_lib.py`**
- **QCLT16 The descriptor `edit` key.** `dict(data, source={"type": "descriptor"}, edit=EDIT)` validates and
  round-trips; every `_bad_edits()` case on a descriptor record is refused with `"edit: " + text`; a descriptor record
  without `edit` validates.

**`tests/test_character_tool.py`** (with `_Fakes`, `_ronin_create`, `_floors`, `_REAL_RUN_EDIT_CHILD`)
- **QCLT17 A Qwen descriptor create.** `_Fakes(scores=[9] * 25)`; `tool.main(_ronin_create("--seed", "5",
  "--qwen-model", "qwen21-q4", "--lora", "uncensored=1"))` returns 0.
  - `run_jobs` call 1: one job, `source` None, `sources` [], prompt
    `character_dataset.reference_prompt(RONIN_DESCRIPTOR)`, seed 5, `output_path` `<lib>/ronin/dataset/stills/char_01.png`,
    skill `character_qwen_text`, 1024x640, model `qwen21-q4`, loras `UNC`.
  - Call 2: 23 jobs, each `source == <stills>/char_01.png` and no `sources` key; prompts equal
    `[e["prompt"] for e in edit_plan() if e["n"] != 1]` in that order; every seed 5; skill `character_edit`; each
    `stage_path` `<stem>.pending.png`.
  - `fakes.server_calls == ["stop", "qwen:1", "restore-wait", "check", "stop", "qwen:23", "restore-wait"] +
    ["check"] * 24`; `floors == [20.0, 20.0]`.
  - The first check's two image parts are both `char_01`; the next 24 have `char_01` first and stills 1..24 second.
  - `character.json`: `edit == qwen_edit.settings("qwen21-q4", UNC)`, `dataset.reference == "char_01"`,
    `dataset.total == 24`, `dataset.kept == 24`, status `untrained`.
  - `stills/` lists exactly `char_01.png..char_24.png`, each 1024x640; `captions/` and `videos/` have 24 entries.
  - The manifest: `generator == qwen_edit.generator_text("qwen21-q4", UNC)`, `reference == "char_01"`, `seed_image`
    None, keys after `generator` exactly `["edit", "reference_attempts", "items"]`, `reference_attempts == [{"attempt":
    1, "seed": 5, "identity_score": 9, "kept": True, "reason": None}]`, item 1's `gen_prompt` is the reference prompt,
    items 2..24's are the edit prompts.
  - stdout contains `image engine: <text>`, `=== reference: char_01 attempt 1 of 3 (Qwen text-to-image, seed 5) ===`,
    `reference char_01 attempt 1 of 3: kept (score 9)` and `=== edit: 23 stills ===`.
- **QCLT18 Retry after a block.** `blocked={(1, 1)}`, `scores=[9] * 25`: `run_jobs` call 2 is one job seeded
  `reference_seed(5, 2)` (the test computes it from `hashlib.sha256(b"character-reference:5:2")`); call 3 holds the 23
  edits; server calls start `["stop", "qwen:1", "restore-wait", "stop", "qwen:1", "restore-wait", "check", "stop",
  "qwen:23", ...]`; `reference_attempts[0] == {"attempt": 1, "seed": 5, "identity_score": None, "kept": False,
  "reason": "blocked by the content screen"}`; stdout has `reference char_01 attempt 1 of 3: dropped (blocked by the
  content screen)`; exit 0.
- **QCLT19 Retry after a low score.** `scores=[5, 8] + [9] * 24`: two reference jobs (seeds 5 and `reference_seed(5,
  2)`); the fake records that `char_01.png` did not exist when call 2 started; `reference_attempts` reasons `["score 5",
  None]`; exit 0. An unparseable first reply (three bad replies) gives reason `unparseable: ...` and a retry.
- **Unparseable replies** (QCLT19, QCLT20): the test's `vlm_call` wrapper returns `"no json"` for the three calls of
  that attempt; the expected reason is `"unparseable: %s" % e`, where `e` is the `ValueError` the test gets from
  `character_dataset.validate_check(character_dataset.extract_json("no json"))`.
- **QCLT20 Three failures abort.** Attempt 1 blocked, attempt 2 scores 4, attempt 3 unparseable: exit 1; stderr is
  exactly the Section 3 abort line with `attempt 1: blocked by the content screen; attempt 2: score 4; attempt 3:
  unparseable: <error>` and `<lib>/ronin/character.json`; three `run_jobs` calls, all one-job; three stop/restore-wait
  pairs; `character.json` has status `dataset`, `dataset` null, `edit` kept, seed 5.
- **QCLT21 `reference_seed`.** `reference_seed(s, 1) == s`; attempts 2 and 3 equal the hashlib formula; they differ
  from each other and from `s` for 50 random seeds, and are in `0..SEED_MAX`; `reference_seed(0, 2) == 345009524`.
- **QCLT22 `qwen2511` is refused.** Descriptor create with `qwen2511-q4` and with `qwen2511-bf16`: exit 2, stderr
  `Error: ` + the 2.1 text, no character directory, no trigger registered. A regenerate of a Qwen descriptor character
  with `--qwen-model qwen2511-q4`: exit 2, `character.json` byte-equal.
- **QCLT23 Two-source exclusivity.** With `CHARACTER_TWO_SOURCE=1`: a descriptor create with `--qwen-model qwen21-q4`
  exits 2 with `Error: ` + `TWO_SOURCE_QWEN` and creates nothing; a regenerate of a Qwen descriptor character exits 2
  and leaves `character.json` byte-equal; a descriptor create without `--qwen-model` builds the two-source anchor plan
  through `run_zimage_child` as today.
- **QCLT24 Regenerate keeps the engine.** After QCLT17: `--regenerate --new-seed` (no options) prints `seed: 5 -> 6`
  and `image engine: <default text>`, records `settings("qwen21-q4", UNC)`, runs a reference job seeded 6 then 23
  edits seeded 6, and no Z-Image child; `dataset/` was wiped (no file from the first run remains besides the rebuilt
  24). `--regenerate --qwen-model qwen21-q8` records `settings("qwen21-q8", [])`. A Z-Image descriptor character
  (`_ronin_dataset`) regenerated with `--qwen-model qwen21-q4` or `--lora uncensored=1` exits 2 with
  `ENGINE_KEPT % "ronin"` and is byte-equal; a plain regenerate stays Z-Image.
- **QCLT25 Z-Image is unchanged.** A descriptor create without options: one `run_zimage_child` call, step `generate`,
  24 jobs equal to `_dataset_plan(descriptor)` jobs, `loras` None; server calls `["stop", "restore-wait"]`; the record
  has no `edit`; the manifest has `generator "Z-Image"`, `reference "char_01"` and no `edit` or `reference_attempts`;
  no `run_jobs` call; no `image engine:` line.
- **QCLT26 Restores on failure and interrupt.** `failure_at=1`: exit 1, stderr `Error: Qwen-Image-2.1 q4 child exited
  1: boom; log: <path>`, `fakes.server_calls == ["stop", "qwen:1", "restore-wait"]`, no further `run_jobs` call. A
  fake `run_jobs` that raises `KeyboardInterrupt` on call 2 (the edits): exit 1, `fakes.server_calls` ends with
  `"restore"` (the detached restore), and stderr contains `Error: aborted;`.
- **QCLT27 Help.** `create --help` contains `descriptor characters: a Qwen-Image-2.1 model (qwen21-q4, qwen21-q8,
  qwen21-bf16) draws the reference still and edits it instead of Z-Image`; the docstring's descriptor usage line
  contains `[--qwen-model ID] [--lora ID=SCALE ...]`.

The existing seed-image tests (`test_k19`, `test_qet20`, `test_qet22`, `test_seed_regenerate_*`) and Z-Image tests
(`test_k10`-`test_k14`, `test_vlc1_*`) pass unedited: they pin that `_generate_edits` still edits `seed.png` and that
the factored stop/restore makes today's calls.

### 6.4 C4: the movie-ui (`tests/test_movie_ui_qwen_edit.py`, append)
- **QCLT28 Characters over HTTP.** A descriptor create with `qwen_model: "qwen21-q4", loras: [uncensored 1]` gives
  201; the job's fields carry both keys; the argv ends `["--qwen-model", "qwen21-q4", "--lora", "uncensored=1.0",
  "--no-review"]`; the probe ran. With `qwen2511-q4`: 400, `errors == [<2.1 text>]`. With the probe answering
  `qwen21-q4` unavailable: 409. Without Qwen fields: today's argv and no field keys. A regenerate of a descriptor
  record **with** `edit` and the selection: 201 and argv `[..., "--regenerate", "--no-review", "--qwen-model",
  "qwen21-q4", "--lora", "uncensored=1.0"]`; with `qwen2511-q4`: 400 [2.1 text]; of a descriptor record **without**
  `edit`: 400 `[CHARACTER_KEPT]`.
- **QCLT29 Locations over HTTP.** The same for a text create (201, argv tail `["--qwen-model", "qwen21-q4", "--lora",
  "uncensored=0.5"]`, probe ran; 400 for `qwen2511-q4`; 409 when unavailable) and for regenerates of a text record
  with `edit` (201), with `qwen2511-q4` (400) and without `edit` (400 `[LOCATION_KEPT]`).
- **QCLT30 The page.** `index.html` has `id="ch-engine-box"`, `id="ch-engine"`, `id="lo-engine-box"`, `id="lo-engine"`
  exactly once each; `index('id="ch-engine-box"') < index('id="ch-cq-qwen-box"')` and the same for `lo-`; each select
  has exactly the options `zimage` (selected, text `Z-Image`) and `qwen` (text `Qwen-Image-2.1`); the four label texts
  of 2.10.1. `app.js` contains `function allowed(id) {`, `p.limit = function (family) { p.family = family; };`,
  `CHARACTER_PICKER.limit(textQwen ? "qwen21" : null);`, `CHARACTER_REGEN_PICKER.limit(qwenCharacter ? "qwen21" :
  null);`, `LOCATION_PICKER.limit(textQwen ? "qwen21" : null);`, `LOCATION_REGEN_PICKER.limit(qwenLocation ? "qwen21"
  : null);`, `option.disabled = !allowed(id);`, `" — edits only (needs a source image)"` and the 2.10.2 reason text;
  `_function(js, "  function createCharacter(force) {")` contains `file || textQwen ?` and the location body
  `uploads.length || textQwen ?`. The QET38 hygiene regexes pass; `node --check` when `node` is present.
- **QCLT31 The server imports.** The sources of `movie_ui_server.py`, `movie_ui_lib.py`, `movie_ui_seedgen.py` contain
  no `import qwen_edit`, `import character_dataset`, `import location_dataset`, `import character_lib` or
  `import location_lib` (plus `test_mut25`'s allowed-import check, unchanged).

### 6.5 Existing tests edited (only these)
- **C1:**
  - QET14 (`tests/test_location_dataset.py:1875-1899`): the first loop becomes two cases: `{"lora":
    ["uncensored=1"]}` → exit 2 `Error: --lora needs --qwen-model`; `{"qwen_model": "qwen2511-q4"}` → exit 2
    `Error: ` + the 2.1 text. The Z-Image create stays. `ld.create(_create_args(regenerate=True,
    qwen_model="qwen21-q4"))` now expects `Error: ` + `ENGINE_KEPT % "harbour-street"` (`photo_only` is removed).
    Everything after it is unchanged.
  - QET15 (`tests/test_location_lib.py:470-490`): the assertion that a text location with `EDIT` is refused becomes
    `ll.validate_location(dict(text_location, edit=EDIT), name="harbour-street")`.
- **C2:**
  - QET21 (`tests/test_character_tool.py:897-920`): the first loop becomes `("--lora", "uncensored=1")` → exit 2
    `Error: --lora needs --qwen-model\n` and `("--qwen-model", "qwen2511-q4")` → exit 2 `Error: ` + the 2.1 text +
    `\n`; the regenerate of `ronin` with `--qwen-model qwen21-q4` expects `Error: ` + `ENGINE_KEPT % "ronin"` + `\n`;
    `seed_only` is removed. The seed-image assertions are unchanged.
  - QET23 (`tests/test_character_lib.py:596-609`): the descriptor-with-`edit` refusal becomes
    `character_lib.validate_character(descriptor, name="kyra")` (with `edit`), then the existing `del` and validate.
- **C3:** `tests/test_movie_ui_builder.py` `test_mut26` `BASELINE` becomes C2's full sha; the comment chain gains
  `then to <C2 sha> (Qwen engine for character and location creation)`.
- **C4:**
  - `tests/test_movie_ui_qwen_edit.py` constants (:38-39): `PHOTO_ONLY` and `SEED_ONLY` are replaced by
    `LOCATION_KEPT` and `CHARACTER_KEPT`, string literals equal to the Section 3 texts of
    `movie_ui_server.LOCATION_ENGINE_KEPT` and `CHARACTER_ENGINE_KEPT` (the file does not import the server module).
    QCLT28/QCLT29 use the same two constants.
  - QET35 (:256-292): the text create with `SEL` now expects 201 and argv tail `["--qwen-model", "qwen21-q4",
    "--lora", "uncensored=0.5"]` (it uses a fresh name, `harbour-qwen`, so the later `harbour-street` record write is
    unaffected); the regenerate of the `harbour-street` text record (written without `edit`) expects 400
    `[LOCATION_KEPT]`.
  - QET36 (:300-345): the descriptor create with `sel` now expects 201 and argv tail `["--qwen-model", "qwen21-q4",
    "--lora", "uncensored=1.0", "--no-review"]`; the `ronin` regenerate (record without `edit`) expects 400
    `[CHARACTER_KEPT]`.
- No other existing test is edited. In particular `test_qet24`, `test_location_golden.py`, `test_vlm_lifecycle.py`,
  `tests/test_movie_ui_critic.py`, QET11, QET38 and `test_cl_t34` pass unchanged.

---

## 7. Live checks (the user runs these on macstudio; the assistant never accesses it)
- **QCLL1. Zero-reference Qwen works (gate).** `bin/location create probe-yard --description "<15-40 words>"
  --qwen-model qwen21-q4 --lora uncensored=1`: the log shows `Running: Qwen-Image-2.1 q4 text-to-image of 24 stills`
  and 24 stills appear. If the child fails on the empty `image_paths`, stop: the feature does not work on this mflux
  and the rest of the checks are moot.
- **QCLL2. `char_01` identity quality.** Three descriptor characters with `--qwen-model qwen21-q4 --lora
  uncensored=1` (one of them with distinctive clothing and markings): does `char_01` match the descriptor (age,
  hair, clothing, markings)? Report each `reference_attempts` and whether a retry happened.
- **QCLL3. Consistency of the 23 edits.** On the same characters: identity drift across `char_02..char_24`, kept
  count, near-duplicate poses (edits that keep `char_01`'s pose), compared with a Z-Image descriptor character of the
  same descriptor and seed.
- **QCLL4. Location realism.** The same description with Z-Image and with Qwen: realism, people leaking in, kept
  count, top-up rounds used.
- **QCLL5. Speed.** Wall time of a Qwen character (1-3 reference jobs + 23 edits at 40 steps) and a Qwen location (24
  jobs at 40 steps) against Z-Image Turbo's 9 steps; q4 vs q8 when installed.
- **QCLL6. Memory with the story server.** During each Qwen phase `ps` shows no `mlx_vlm.server`; during each check
  phase no `seed_edit_mflux_child`; note the minimum available GiB and each VLM reload time. After a Cancel in a Qwen
  phase, within 1 minute `bin/story-server status` is `SERVING mlx-vision` (or loading) and no Qwen child remains.
- **QCLL7. Stills LoRA from Qwen images.** Train a Qwen-made character and location (`--stills`): does the Z-Image
  stills LoRA pass its compat gate and reproduce the identity/place in its test render?
- **QCLL8. The UI.** Characters: the engine control shows only without a seed or folder; Qwen shows the picker with
  the `qwen2511` entries disabled; Create queues a job whose argv carries `--qwen-model`. A Qwen character's detail
  shows the Regenerate picker; a Z-Image one does not. The same on Locations, including "Regenerate with this
  description".
- **QCLL9. Licence.** The user confirms the non-commercial Qwen Research licence of `qwen21-*` (and the uncensored
  LoRA) fits the intended use of these library images and the LoRAs trained from them.

---

## 8. Review Focus (the risks most likely to bite)
1. **The VLM dance on the character path.** 2 to 4 stop/start cycles instead of 1. A bug that scores before
   `wait_for_vlm`, runs a Qwen job outside `_with_story_server_stopped`, or calls `_qwen_reference` inside the edit
   phase's `work` (nesting a stop inside a stop) breaks QCLK5. QCLT17-QCLT20 pin the event order.
2. **The `char_01` gate is a self-comparison (F5, Q1).** It mostly catches blocks and unparseable replies. A
   descriptor mismatch passes, and 23 edits then faithfully copy the wrong person. QCLL2 decides whether D5 is needed.
3. **The zero-reference call is unproven (F1).** No unit test runs mflux. QCLL1 is the gate.
4. **Engine semantics hang on one key.** `"edit" in data` must be computed from the record (regenerate) or the options
   (create) and never from the source type alone: a seed-image record without `edit` (legacy) must still take the
   seed path, and a descriptor record without `edit` must never reach `memory_floor(data["edit"]...)`.
5. **Regenerate without options resets the model to the registry default (F7, Q2).** Consistent with seed and photo
   records, but a hand-run `--regenerate` of a `qwen21-q8` character silently moves to q4. The UI always sends its
   picker.
6. **Byte-identity of the refactor.** `_with_story_server_stopped` must keep the exact order and texts (QCLT11,
   QCLT25, `test_k13`, `test_vlc1_*`, `test_ld16`, `test_ld17`).
7. **qwen2511 leakage.** The picker defaults to `default_model` (`qwen21-q4`), but a probe-failed q4 could make the
   fallback pick the first allowed model; with every qwen21 model unavailable, the reason text must block Create.

---

## 9. Acceptance criteria
- **QCL-AC1** `text_to_image_error`, `text_jobs` and `run_text_jobs` follow 2.1-2.2 (QCLT1-QCLT5).
- **QCL-AC2** Locations: the schema, the `qwen-text` path, the refusals, regenerate and the manifest follow 2.3-2.5
  (QCLT6-QCLT15).
- **QCL-AC3** Characters: the schema, the reference attempts, the edits from `char_01`, the refusals, two-source
  exclusivity, regenerate and the manifest follow 2.6-2.8 (QCLT16-QCLT27).
- **QCL-AC4** The server rules and the page follow 2.9-2.10, and the server imports no pipeline module
  (QCLT28-QCLT31).
- **QCL-AC5** The option off is unchanged (QCLK1).
- **QCL-AC6** The full suite gives exactly the baseline failure list (QCLK7) with only the 6.5 edits; `test_mut26` is
  green at C3 and every later commit; every changed Python file compiles on 3.9.
- **QCL-AC7** The user reports QCLL1-QCLL9.

---

## Plan (task-level outline; commit order is binding)

The controller first captures the baseline: at `7ecfef9`,
`python3 -m pytest -q -p no:cacheprovider tests/ 2>&1 | grep '^FAILED' | sort > $S/cq-baseline/full-base-failures.txt`.

| Commit | Files | Pinned file touched | State of the pins |
|---|---|---|---|
| C1 | `movie_ui_seedgen.py`, `qwen_edit.py`, `location_lib.py`, `location_dataset.py`, `bin/location`, `tests/test_qwen_edit.py`, `tests/test_location_lib.py`, `tests/test_location_dataset.py`, `tests/test_location_tool.py` | none | all green |
| C2 | `character_lib.py`, `character_dataset.py`, `bin/character`, `tests/test_character_lib.py`, `tests/test_character_tool.py` | `character_lib.py`, `character_dataset.py`, `bin/character` (`test_mut26`) | `test_mut26` fails by design |
| C3 | `tests/test_movie_ui_builder.py` only (`BASELINE` = C2's full sha) | none | all green |
| C4 | `movie_ui_server.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js`, `tests/test_movie_ui_qwen_edit.py` | none | all green |

### Task 1: the shared helpers and Locations (C1)
- Verify: `python3 -m pytest -q -p no:cacheprovider tests/test_qwen_edit.py tests/test_location_lib.py
  tests/test_location_dataset.py tests/test_location_tool.py tests/test_location_golden.py tests/test_movie_ui_seedgen.py`;
  the full suite against the baseline file; `/usr/bin/python3 -m py_compile movie_ui_seedgen.py qwen_edit.py
  location_lib.py location_dataset.py bin/location`.

### Task 2: Characters (C2, then the test-only C3)
- At C2 `test_mut26` fails by design; every other test passes.
- C3's message: `tests/test_movie_ui_builder.py: test_mut26 BASELINE moves to the Qwen character engine commit`.
- Verify at C3: the full suite against the baseline file; `/usr/bin/python3 -m py_compile character_lib.py
  character_dataset.py bin/character`.

### Task 3: the movie-ui (C4)
- Verify: the full suite against the baseline file; `/usr/bin/python3 -m py_compile movie_ui_server.py`;
  `node --check static/movie-ui/app.js` when `node` is present.

### Rules
- Never amend, rebase or squash C2 after C3 exists.
- Every later commit that changes `character_lib.py`, `character_dataset.py` or `bin/character` (review fixes
  included) is followed at once by its own `BASELINE` commit (`... moves to the Qwen character engine <what>
  commit`).
- `movie_ui_batch.py` and `movie_ui_lib.py` are not edited; if a change there seems needed, stop and report.
- The PR merges with a merge commit, as PRs #32-#36 did, so the shas survive.
- The `design-reviewer` agent reviews C1, C2+C3 and C4 before the work is declared done. Then QCLL1-QCLL9 go to the
  user.

---

## Sequencing (three features re-pin `test_mut26`)

Three branches each change `test_mut26` pipeline files and re-pin its `BASELINE`:
- **seed outpaint** (branch `seed-outpaint`, spec `2026-11-27-seed-outpaint-design.md`, based on `564fe10`): edits
  `bin/ltx-movie`, `ltx_image_fit.py`, `image_critic.py`, `movie_ui_lib.py`, `movie_ui_batch.py` (`test_cl_t34`
  re-pin), the page.
- **Qwen shots stills** (branch `qwen-nosseed-stills`): its spec was not committed when this spec was written (the
  branch tip is `7ecfef9`). From its subject it edits `bin/ltx-movie` and very likely needs zero-reference Qwen jobs.
- **this feature** (branch `qwen-char-loc-engine`): edits `character_lib.py`, `character_dataset.py`, `bin/character`.

They are not built in parallel. The user has not chosen the order, so this spec is order-agnostic:
1. The first to land merges normally (C1..C4 as planned).
2. Whichever lands later, before its PR merges: merge the current `qwen-agent-redteam` tip (holding the earlier
   feature) into its branch with a merge commit (no rebase), resolve the conflicts below, then add one test-only
   commit setting `BASELINE` to the **merge commit's** full sha, with the comment-chain entry `then to <merge sha>
   (merge of <earlier feature> into <this branch>)` and the message `tests/test_movie_ui_builder.py: test_mut26
   BASELINE moves to the merge of <earlier feature> into <this branch>`. Repeat for each feature that landed first.
3. Then the full suite must equal the baseline failure list re-captured at the new `qwen-agent-redteam` tip.

**Conflict points of this branch:**
- `tests/test_movie_ui_builder.py`: the `BASELINE` line (:295) and the one-line comment chain above it. Keep every
  feature's chain entry in landing order; the `BASELINE` value is replaced by the re-pin commit.
- `qwen_edit.py`: this spec appends a text-to-image section at the end of the file. If the shots-stills branch has
  already added its own zero-reference helper, both stay with their own names; no consolidation in the merge (D8).
- `movie_ui_seedgen.py`: `TEXT_TO_IMAGE_FAMILY`/`text_to_image_error` (after :97 and :272). The same rule: an
  equivalent from the other branch stays alongside; D8.
- `static/movie-ui/app.js` `qwenPicker`: this spec adds `family`, `allowed` and `limit` and edits five render lines and
  `p.reason`. If the other branch restricts `COMPOSE_PICKER` to text-capable models by another mechanism, the merge
  keeps both mechanisms, and QCLT30's strings stay as specified here.
- `static/movie-ui/index.html`: the Characters and Locations forms only; the siblings edit the Compose area.
- `tests/test_qwen_edit.py`, `tests/test_movie_ui_qwen_edit.py`: tests appended at the end of each file; keep both
  sides.
- `bin/ltx-movie` and `character_dataset.py`: this branch does not edit `bin/ltx-movie`, and neither sibling is
  expected to edit `character_dataset.py`; a textual conflict there is not expected, but the re-pin is still required,
  because the merge commit holds both features' pinned files.

---

## Deferred / open
- **D1. A Qwen-trained stills LoRA.** Training stays Z-Image (stills) and LTX (video) whatever engine made the images.
- **D2. A reference-still mode for locations** (one Qwen still, then edits of it, like characters).
- **D3. A global default engine setting** in the movie-ui or the CLIs.
- **D4. Cast-reference use of these library images** by the Qwen shots engine (`char_01` as a cast reference).
- **D5. A descriptor-match check for `char_01`** (a prompt that compares the still with the descriptor text) in place
  of the self-comparison (F5).
- **D6. The preview review stop** on the Qwen descriptor path.
- **D7. Custom `user-*` LoRAs on character and location records** (F6; needs `_EDIT_LORA_KEYS` to accept the
  custom item shape in both libraries).
- **D8. Consolidating zero-reference helpers** with the Qwen shots stills branch after both land.
- **D9. An engine column** (Z-Image / Qwen) in the Characters and Locations lists.
- **D10. Two-source with Qwen** (Qwen anchors, then Qwen edits per setting).
- **D11. The image critic** on these datasets.

## Open questions (each has a default the implementation uses)
- **Q1. The `char_01` gate is a self-comparison** with `score_still(char_01, char_01)` (F5). Default: as approved
  ("scored as today"); QCLL2 decides whether D5 follows.
- **Q2. Regenerate without options** records the registry default (`qwen21-q4` + `uncensored` 1.0) and keeps the Qwen
  engine, as seed-image and photo records do (F7). Default: that rule; the UI always sends its picker.
- **Q3. No review stop** on the Qwen descriptor path. Default: none, so descriptor creates stay terminal-free.
- **Q4. The 23 edits use the character seed**, not the accepted retry seed. Default: the character seed, as the
  seed-image edits.
- **Q5. A failed last `char_01` stays on disk.** Default: kept for inspection until the next regenerate wipes it.
- **Q6. Older checkouts refuse descriptor/text records with `edit`.** Default: accepted; the library is per host.
