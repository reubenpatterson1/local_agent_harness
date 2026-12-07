# Reference images on Seeds and Characters: every Qwen edit of a seed run or a character dataset may also take captioned user pictures (props, clothing, identity)

Date: 2026-12-06

Status: design spec with the binding commit order (Section 8). No code is written by this document.

**Where.** Worktree `$S/ri-wt`, branch `ref-images-seeds-chars`, off `origin/qwen-agent-redteam` at `71a6c26`
(Merge PR #40, batch-cast-guard). `S` is `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
`WS` is `qwen-agent-workspace/`. Every path is relative to `WS`. Every line number was checked at `71a6c26`.
`/Users/reubenpatterson/local_agent_harness` is never touched except through the worktree. Nobody accesses
macstudio; the live checks (Section 6) are for the user to run.

**Markers.** **[user]** is a binding decision of the user. **[controller call]** is a choice the controller proposed
that the user has not yet confirmed (Section 0.5 lists them). **[spec choice]** is a choice this spec makes. The
implementer makes no design decisions. Names, messages, constants, signatures and code shapes in Sections 2-4 are
exact; where this spec quotes a string, copy it byte for byte.

**Builds on** **[XR]** `docs/superpowers/specs/2026-11-13-extra-reference-images-design.md` (Compose's Extra
references, which ruled these two tabs out of scope, XR 0.5), **[SG]** `2026-11-02-seed-generator-design.md`,
**[SQ]** `2026-11-02-seed-models-design.md`, **[QE]** `2026-11-03-qwen-edit-models-design.md`, **[CR]**
`2026-11-09-shots-multi-reference-stills-design.md` (the `"sources"` job key), **[QCL]**
`2026-11-28-qwen-character-location-engine-design.md` (Qwen descriptor characters), **[SD]**
`2026-11-01-seed-folder-compose-design.md` and **[IC]** `2026-11-27-image-critic-design.md`. Every requirement of
those specs stays in force.

**IDs.** Requirements **RI1-RI24**, tests **RI-T1-RI-T28**, KPIs **RIK1-RIK7**, live checks **RI-LV1-RI-LV12**.
At `71a6c26`, `git grep -nE "\bRI[0-9]+\b|RI-T[0-9]|RIK[0-9]|RI-LV[0-9]|test_rit[0-9]"` finds nothing.

**Terms.**
- A **reference image** (a **ref**) is one user picture with an optional caption, given as `--extra-ref
  PATH[:CAPTION]` on the CLI or as one `{upload_id, caption}` item of the `extra_refs` request field.
- An edit's **own picture** is the one picture it has without this feature: the Seeds source, the character seed
  (`seed.png`), or `char_01.png` for the 23 follow-up edits of a Qwen descriptor character.
- An edit's **total** is its own picture plus its refs (the char_01 edit of a descriptor character has no own
  picture; its total is the number of refs).

---

## 0. Intent, non-goals, decisions

### 0.1 The user's intent (theirs, restated)
Compose already lets every Qwen edit of a movie take up to 9 captioned extra pictures ([XR]). The user wants the
same on the two screens that make the inputs of a movie:
1. **Seeds** (`#panel-seeds`, `POST /api/seeds/runs`, `bin/seed-edit`): a candidate edit of a source picture can
   also see, for example, the sword she should hold, the jacket she should wear, or a second photo of her face.
2. **Characters** (`#panel-characters`: create, Regenerate, seed-folder mode; `bin/character` through
   `character_dataset.py`): every still of a character's training dataset can carry the same prop or clothing,
   and a second photo of the person can help keep the face.

### 0.2 The user's decisions (binding)
1. **[user]** Both screens: Seeds, and Characters create, Regenerate and seed-folder mode.
2. **[user]** The same upload control as Compose's Extra references: up to N images, each with a caption, through
   the existing upload endpoint, with the `{upload_id, caption}` item shape.
3. **[user]** References are for **props (clothing included) and identity**, decided by the caption: the Qwen edit
   prompt names each picture ("Picture k ... shows CAPTION"). There is no style mode and no per-picture role field.
4. **[user]** Characters use approaches **1 and 3 together**:
   - (1) The refs join every Qwen edit as additional `"sources"`, with captioned prompt sentences. The identity
     check (`score_still`, the VLM comparing each still with the seed or char_01) is unchanged. The UI note says an
     identity reference must show the same person as the seed.
   - (3) With references and **no seed image**, char_01 is made by **editing the references** (not from text
     alone), and the 23 follow-up edits get char_01 and then the references.
   - Approach 2 (the identity check also scoring against identity refs) is **out of scope** (non-goal, follow-up F1).
5. **[user]** Qwen models only. The control is disabled for Z-Image (as Compose does for its Z-Image engine).
   `qwen2511-q4` is refused for refs (its mflux pipeline reads only the first picture). The per-model cap is the
   registry's `max_references` (`movie_ui_seedgen.py:54-84`: 10 for the three qwen21 models, 3 for
   `qwen2511-bf16`, 1 for `qwen2511-q4`), and it **counts the own picture**: at most `max_references - 1` refs.

### 0.3 Non-goals (future work)
- **F1.** Approach 2: scoring stills against identity refs, or any change to `CHECK_PROMPT`, `score_still`,
  `MIN_SCORE` or `MIN_KEEP`.
- **F2.** Changing or removing a character's refs on Regenerate. A character keeps the refs it was created with
  (Decision 6).
- **F3.** Showing a seed run's refs in the run view (`run_view`); run.json records them.
- **F4.** The Locations tab, Compose, batches and `bin/ltx-movie` (Compose's own feature is unchanged).
- **F5.** Content-screening the uploaded refs themselves (every output is screened as today, [XR] R7).
- **F6.** Qwen2511-bf16 for descriptor characters (they stay Qwen-Image-2.1 only, Decision 8).

### 0.4 Anti-goals (must NOT happen)
- No change in behaviour, argv, printed lines, written files or record keys for any run, create or Regenerate
  without refs. In particular run.json (`seed-edit.run.v1`), job `fields`, `character.json`, `manifest.json`, every
  edit prompt and every `run_jobs` job dict stay byte-identical, and no `extra_refs` / `references` key appears.
- No edit to `bin/ltx-movie`, `movie_ui_batch.py`, Compose's `#c-xr-*` control or its functions, `DEFAULT_FIELDS`,
  `FIELD_FLAGS`, `FIELD_LEVELS` or `ROUTES`.
- No new HTTP route and no new upload endpoint.
- No change to `character_lib._TOP_LEVEL_KEYS`, `_OPTIONAL_KEYS` or `_EDIT_KEYS`, and no new import in
  `character_lib.py` or `qwen_edit.py`.
- No new `--no-low-ram` rule (Decision 4).

### 0.5 Controller calls (for the user to check)
- **CC1 [controller call] Refs are copied into the run or character directory and recorded.**
  - Seeds: byte copies `ref_KK.<ext>` next to `source.<ext>` in the run directory, recorded in run.json under
    `extra_refs`.
  - Characters: oriented PNG copies `references/ref_KK.png` in the character directory, recorded in
    **character.json** under `references` (not in `dataset/manifest.json`: Regenerate deletes the whole
    `dataset/` directory, `character_dataset.py:1458-1459`, and must reuse the refs). manifest.json gets a copy of
    the same list for the record.
- **CC2 [controller call] Seed-folder mode:** the same refs apply to every character of the batch.
- **CC3 [controller call] Memory:** rely on `qwen_edit.entry_floor` (`qwen_edit.py:287-290`: `memory_gib +
  reference_gib x max(0, total - 2)`); no low-RAM rule. The Seeds preflight (`bin/seed-edit:282-317`) ignores the
  per-reference allowance today (`qe.wait_for_memory(entry["memory_gib"], ...)` at `:311`): this spec **fixes** it
  (RI8), and gives the two character memory waits the allowance too (RI15).
- **CC4 [controller call → spec choice] Capability detection:** the server checks, per request that carries refs,
  that the workspace's tool lists `--extra-ref` in its `--help` (cached by mtime) and answers 409 otherwise
  (Decision 9). The page has no capability flag.

---

## 1. Background (verified at `71a6c26`)

### 1.1 The shared Qwen runner (`qwen_edit.py`, 686 lines, not pinned)
- Top-level imports are pinned exactly by QET11 (`tests/test_qwen_edit.py:385-390`): `glob, importlib.util, json,
  os, re, signal, subprocess, sys, threading, time, movie_ui_lib, movie_ui_seedgen`. **No `hashlib`.**
- `run_jobs` (`:532-654`) already takes multi-picture jobs: a job's `"sources"` (first item = its `"source"`) goes
  to the diffusers spec as `"images"` (`:568-569`) and to the mflux spec as `"sources"` (`:599-600`). It refuses
  `qwen2511-q4` with several sources (`:540-542`) and any job above `max_references` (`:543-546`). The child
  timeout weighs a job with n >= 2 sources `6 x n / 2` (`jobs_timeout`, `:476-484`).
- Memory: `entry_floor(entry, references=1)` `:287-290`; `memory_problem(entry, references=1)` `:293-302`;
  `memory_floor(model_id, references=1)` `:448-449`; `max_references` `:452-454`; `reference_memory_problem(model_id,
  references)` `:457-464` returns `"<label> with <n> reference images is unavailable: needs a host with at least
  <floor> GiB of memory (this host has <t> GiB)"`.
- `movie_ui_lib.EXTRA_REFS_MAX = 9` and `EXTRA_REFS_CAPTION_MAX = 60` exist (`movie_ui_lib.py:1230-1231`); the
  ordinal and no-caption texts exist only in `bin/ltx-movie` (`:278-279`, pinned file).

### 1.2 Seeds
- **Server** `_h_seed_run_create` (`movie_ui_server.py:1898-1948`): `seedgen.validate_run_request` → `_seed_source`
  → `lib.seed_edit_check` + `seedgen.availability_error` (409) → disk (409) → new run directory → byte copy of the
  source to `source.<ext>` (`:1928`) → under `STORE_LOCK`, run.json (state queued) and the job (`fields`, argv
  from `lib.seed_edit_argv`). A `critic` key is added to `clean`/`fields` **only when true** (`:1943-1944`,
  `movie_ui_seedgen.py:247-248`); this spec copies that pattern for `extra_refs`.
- **`seedgen.validate_run_request`** (`movie_ui_seedgen.py:202-249`) is pure (no file access); the first failing
  rule wins. `_qwen_fields` returns `qwen_model None` for Z-Image (`:190-199`).
- **`lib.seed_edit_argv`** (`movie_ui_lib.py:1361-1377`) ends `... [--critic] --candidates N --seed N --run-dir DIR`.
- **`bin/seed-edit`** (542 lines, not pinned): `parse` `:102-112`; `check_args` `:115-181` (returns a dict; no test
  pins the whole dict); `read_source` `:203-216`; `prepare_source` `:219-234` (copies the source into the run
  directory unless it is the same file, saves `work/source.png`); `preflight` `:282-317`; `new_record` `:324-337`
  (the tool owns every run.json key except `created`, `source_origin`, `job`); `run_qwen` `:442-464` (jobs with one
  `"source"`; with `--critic`, `image_critic.edit_with_critic`); `run` `:471-499`; `main` builds `ctx` at `:516-517`.
- **The critic keeps multi-picture jobs**: a redo job is `dict(by_n[n], seed=..., ...)` (`image_critic.py:566`), and
  the redo memory wait already uses `memory_floor(model_id, len(sources))` (`:551-554`).
- **Pins** (all hold, because new keys and argv items appear only with refs):
  - run.json literal after a run: `tests/test_seed_edit_tool.py:380-386`; queued run.json and job `fields`
    literals: `tests/test_movie_ui_seedgen.py:699-709`; `set(view) == VIEW_KEYS`: `:711`.
  - `validate_run_request` clean literals: `tests/test_movie_ui_seedgen.py:104-112`, `:257-282`.
  - exact `seed_edit_argv`: `tests/test_movie_ui_seedgen.py:408-495`, `tests/test_movie_ui_critic.py:152-157`,
    `tests/test_seed_edit_tool.py:1184`, `:1248`, `:1278`.
  - HTML: `tests/test_movie_ui_critic.py:178-180` (`se-qwen-box` < `se-critic-box` < `se-strength-box`, and
    `se-critic-box` directly after the `se-qwen-box` close); `QWEN_BOX` literal `tests/test_movie_ui_seedgen.py:1176`
    and `tests/test_movie_ui_qwen_edit.py:435`; the contiguous text `'    show($("#se-qwen-box"), model ===
    "qwen");\n    show($("#se-critic-box"), model === "qwen");\n'` (`tests/test_movie_ui_critic.py:184`).

### 1.3 Characters
- **`bin/character`** (167 lines, **pinned**): `build_parser` `:49-99`, `--lora` `:84-86`. QCLT27
  (`tests/test_character_tool.py:1271-1281`) pins three docstring substrings and one help substring (Section 4.2).
- **`character_dataset.py`** (2145 lines, **pinned**):
  - `EDIT_PROMPT` `:173-178`; `edit_prompt` `:343-345`; `edit_plan` `:827-835`; `reference_prompt` `:931-935`;
    `TEXT_SKILL` `:919`.
  - `_qwen_reference` `:968-1003`: up to 3 Qwen **text-to-image** attempts for char_01 (`run_text_child`), each
    self-checked with `score_still(png, png)`; the wait floor is `memory_floor(edit_model)` `:973`.
  - `_generate_edits` `:1025-1053`: one spec per batch, `"image": source` (seed.png or char_01.png), jobs without
    `"images"`.
  - `_build_dataset` `:1056-1204`: plan `:1074-1078`; story-server wait floor `memory_floor(model)` `:1105-1106`;
    scoring against char_00 (seed mode) or char_01 `:1108-1149`; manifest `:1151-1163`.
  - `create` `:1227-1445`: the Regenerate branch `:1239-1267` (its flag refusal text is pinned), the selection
    checks `:1326-1350`, the library lock `:1352`, the Regenerate persist block `:1369-1389`, the new character
    `:1415-1445` (`seed.png` written with `ltx_image_fit.load_oriented_rgb(...).save(...)` `:1419-1420`; `data["edit"]`
    `:1438-1439`).
  - `_regenerate` `:1448-1468` deletes `dataset/` (`:1458-1459`) and keeps `dataset/description.json`.
  - `run_edit_child` `:1949-1969` (the legacy `qwen2511-bf16` path: the qwenedit child, fixed
    `EDIT_CHILD_TIMEOUT_S = 7200` `:185`, `:1963`); `_run_registry_edit` `:1972-1993` (jobs built at `:1977-1979`
    without `"sources"`); `child_qwenedit` already reads `job["images"]` (`:2054`).
- **`character_lib.py`** (1515 lines, **pinned**): `_TOP_LEVEL_KEYS` `:228-231`, `_OPTIONAL_KEYS = frozenset(["edit"])`
  `:236`, `_EDIT_KEYS` `:237`; `validate_character` `:387-486` (the unexpected-key check `:395-397`, the edit block
  `:483-486`). QET15 (`tests/test_location_lib.py:488-489`) asserts `location_lib._OPTIONAL_KEYS ==
  character_lib._OPTIONAL_KEYS` (and the three edit key sets). DK3 (`tests/test_dialogue.py:2026-2043`) pins
  character_lib's import set `{collections, datetime, json, os, re, uuid}`.
- **Server** (`movie_ui_server.py`): `character_create_errors` `:1510-1557`; `_h_character_create` `:1568-1584`;
  `_character_rows` `:1607-1625`; `_h_character_seed_folder` `:1642-1685`; `_h_character_regenerate` `:1688-1719`;
  `_h_character` returns the whole character.json as `"character"` (`:1452-1481`); `last_create_fields` replays a
  create for "Create anyway (--force)".
- **`lib.character_argv`** (`movie_ui_lib.py:1325-1358`); exact-argv pins: `tests/test_movie_ui_builder.py:77-100`
  (MUT1), `tests/test_movie_ui_qwen_edit.py:150-156`, `:420`, `tests/test_movie_ui_seedfolder.py:1041`.
- **Page** (`static/movie-ui/app.js`): `CHARACTER_PICKER`/`CHARACTER_REGEN_PICKER` `:50-51`; `openCharacter`
  `:2712-2732`; `updateCharacterButtons` `:2734-2773`; `createCharacter` `:2775-2804` (its body-literal substring
  ending `CHARACTER_PICKER.selection().loras : null}` is pinned by `tests/test_movie_ui_qwen_edit.py:626`);
  `setupCharacters` `:2806-`. Markup `static/movie-ui/index.html:295-352`.

### 1.4 The upload endpoint and Compose's control
- `POST /api/uploads` (`movie_ui_server.py:107`, `_h_upload` `:1213-1219`, `store_upload` `:1203-1210`) stores
  `<state>/uploads/<sha256>.<ext>` once (PNG, JPEG, WebP; 20 MiB). An upload ID's stem **is** the sha256 of its bytes.
- Compose's control (`index.html:99-105`, `app.js:483-552`, `composeFields` `:572`) is pinned by XRT23
  (`tests/test_movie_ui_extra_refs.py:171-210`): each of `composeExtrasModel`, `composeExtrasUpdate`,
  `onExtraFile` occurs once, and the `S` initial line holds `extraRefs: [], extraKey: "", extrasOn: false`.
  So this spec writes a **new** factory (`refPicker`) instead of generalising Compose's functions.
- Page-wide regex bans (XRT23, QET38 `tests/test_movie_ui_qwen_edit.py:479-482`): no `https?://`, no `\son[a-z]+=`,
  no `style=`, no `alert(`/`confirm(`/`prompt(`/`eval(`/`new Function` in index.html or app.js.

### 1.5 Workspaces can be older releases
`list_workspaces` (`movie_ui_server.py:562-627`) offers every installed agent release; `resolve_ws` (`:186-200`)
accepts any directory with `bin/ltx-movie`. A request runs that workspace's own `bin/seed-edit` / `bin/character`,
which may predate `--extra-ref` (argparse would exit 2 only after the job is queued).

---

## 2. Approaches considered

| # | Question | Options | Chosen |
|---|---|---|---|
| A | Request shape | (a) reuse `POST /api/uploads` + `extra_refs: [{upload_id, caption}]`; (b) a new endpoint with roles | (a) **[user]** |
| B | Identity vs prop | (a) the caption decides, inside the prompt; (b) a per-picture role field | (a) **[user]** |
| C | Characters identity | (1) refs as sources; (2) the check also scores identity refs; (3) char_01 edited from refs when no seed | 1 + 3 **[user]**; 2 is F1 |
| D | Where a character records refs | (a) character.json; (b) dataset/manifest.json | (a) **[controller call CC1]**: Regenerate deletes `dataset/` |
| E | Capability | (a) none; (b) a page capability from the probe or `/api/options` (pinned payloads, a subprocess per page load); (c) a server `--help` check per request with refs, cached | (c) **[spec choice]** Decision 9 |
| F | The page control | (a) generalise Compose's functions (trips XRT23); (b) a new `refPicker(prefix)` factory | (b) **[spec choice]** |
| G | The CLI flag | (a) `--extra-ref PATH[:CAPTION]`, Compose's flag and parse rule; (b) a new `--ref` | (a) **[spec choice]**: one parse rule in three tools |

---

## 3. Design

### 3.0 Decisions
1. **Field, flag and parse rule [spec choice].** The request field is `extra_refs` (Compose's name and item
   shape). The flag of both tools is `--extra-ref PATH[:CAPTION]`, parsed by [XR] Decision 8: the whole value when
   it is an existing file (no caption), else split at the last `":"`; the caption is stripped, then of trailing
   `"."` and whitespace; an empty caption is no caption; at most 60 characters, no control character. The server
   normalises captions the same way, so a caption round-trips unchanged (cleaning twice can trim further, e.g. `a. .`
   becomes `a.` on the server and `a` in the tool; the tool's value is the one recorded).
2. **Cap [user].** At most `max_references - 1` refs for every edit model (9 for qwen21, 2 for qwen2511-bf16, 0 for
   qwen2511-q4), and never more than 9. This holds for the char_01 edit too: its total is k <= 9 <= cap.
3. **Picture order and prompt [spec choice].** The own picture is Picture 1 and the refs follow in the given order.
   The prompt names each ref with `qwen_edit.reference_sentence` ("Picture N, the Nth input image, shows CAPTION",
   or "... is one more reference picture"), Compose's exact wording (`bin/ltx-movie:1641-1647`).
   - Seeds: the sentence and `SEED_REFS_USE_ONE`/`_MANY` go **in front of** the user's prompt (Compose's Phase 1c
     rule, where the prompt has no anchor).
   - Characters: `EDIT_PROMPT` (or `reference_prompt` for char_01), one space, the sentence, then
     `CHARACTER_REFS_USE_ONE`/`_MANY` **at the end** (the dataset shots never mention the props, so the ending tells
     the model to put them on the person in every still).
4. **Memory [controller call CC3].** Each tool waits for `qwen_edit.entry_floor(entry, total)` /
   `memory_floor(model, total)` and refuses a host whose total memory is below that floor
   (`reference_memory_problem`). For one picture both are today's values, so nothing changes without refs.
5. **Seeds copies [controller call CC1].** The server byte-copies each upload to `<run>/ref_KK.<upload ext>` before
   queueing and passes those copies to `bin/seed-edit`; the tool copies any `--extra-ref` file to
   `<run>/ref_KK.<ext>` (skipped when it is already that file, as `prepare_source` does) and saves its oriented RGB
   as `work/ref_KK.png`, the picture the child reads. run.json's `extra_refs` item is `{"file", "caption",
   "sha256"}` (sha256 of the copied bytes; the server takes it from the upload ID's stem, which is the same value).
6. **Character copies, Regenerate [controller call CC1] [spec choice].** `bin/character create` writes
   `references/ref_KK.png` (oriented PNG, like `seed.png`) and records `references: [{"file":
   "references/ref_KK.png", "caption", "sha256"}]` in character.json (sha256 of the user's file bytes, as Compose's
   key). Regenerate always reuses them and takes no `--extra-ref` (F2). It refuses when a copy is missing, or when
   the newly chosen model cannot take `1 + len(references)` pictures.
7. **Descriptor + refs [user] [spec choice].** A descriptor character (no seed) with refs gets char_01 as one Qwen
   **edit** whose sources are all its refs (Picture 1 onward), prompted by `reference_prompt(descriptor)` plus the
   sentence; the 3-attempt loop and its self-check are unchanged. Because there is no per-picture role (Decision B),
   this happens whenever a descriptor character has refs, identity or props alike (open question 1).
8. **Descriptor characters stay Qwen-Image-2.1 only [spec choice].** The existing `text_to_image_error` rules in
   `create` (`:1331-1334`), `character_create_errors` and the `qwen21` picker family are unchanged, so no new branch
   is needed (F6).
9. **Capability [spec choice, CC4].** `lib.tool_help_flags(ws_real, tool, *args)` runs `<ws>/bin/<tool> [args]
   --help` once per (workspace, tool, args, mtime_ns), like `lib.help_flags` (`movie_ui_lib.py:1437-1459`). A
   request **with refs** to a workspace whose tool lacks `--extra-ref` gets 409 before any file is written or any job
   is queued. Requests without refs never run it. Justification: the only failure mode is an old release workspace;
   a 409 with the reason is correct and costs nothing for requests without refs; a page-level capability would
   change pinned payloads (`/api/options`, the probe) for a rare case.
10. **Seed-folder [controller call CC2].** The request's `extra_refs` is cleaned once and copied into every queued
    character job's `fields`; each character copies the uploads into its own `references/`.

### 3.1 `qwen_edit.py` (commit C1)
Insert after `MULTI_REFERENCE_MODEL_IDS` (`:67`):

```python
# Reference images on the Seeds and Characters screens
# (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): bin/ltx-movie's picture names.
EXTRA_REFS_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
                       "tenth")                                    # bin/ltx-movie EXTRA_REFS_ORDINALS
EXTRA_REFS_NO_CAPTION = "is one more reference picture"            # bin/ltx-movie EXTRA_REFS_NO_CAPTION
```

Insert after `reference_memory_problem` (`:457-464`):

```python
def split_extra_ref(value):
    """(path, caption) of one --extra-ref value, PATH or PATH:CAPTION (extra references spec Decision 8): the whole
    value when it is an existing file (no caption), else split at its last ":". The caption is stripped, then of
    trailing "." and whitespace; an empty caption is None. Raises SelectionError with the refusal text."""
    path, caption = value, None
    if not os.path.isfile(value) and ":" in value:
        path, caption = value.rsplit(":", 1)
    if not os.path.isfile(path):
        raise SelectionError("--extra-ref %s: no such image file (the form is PATH or PATH:CAPTION, and a caption "
                             "cannot contain ':')" % value)
    if caption is not None:
        caption = caption.strip().rstrip(".").strip() or None
    if caption is not None and (len(caption) > lib.EXTRA_REFS_CAPTION_MAX
                                or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in caption)):
        raise SelectionError("--extra-ref %s: the caption must be at most 60 characters with no control characters"
                             % value)
    return path, caption


def extra_refs_cap_problem(model_id, count):
    """None when one edit of model_id can take its own picture and count reference images, else the refusal text."""
    if count == 0:
        return None
    cap = max_references(model_id)
    if cap == 1:
        return ("--extra-ref: %s reads only the first input image, so it takes no reference images; choose a qwen21 "
                "model (up to 9) or qwen2511-bf16 (up to 2)" % label(model_id))
    if 1 + count > cap:
        return ("--extra-ref: %s takes at most %d pictures per edit (the picture it edits, then the reference "
                "images); give at most %d --extra-ref" % (label(model_id), cap, cap - 1))
    return None


def reference_sentence(captions, first):
    """The pictures part of a reference prompt: "Picture N, the Nth input image, shows CAPTION" (EXTRA_REFS_NO_CAPTION
    for a None caption) per caption, numbered from first + 1 and joined with "; ", with no ending."""
    return "; ".join("Picture %d, the %s input image, %s" % (k, EXTRA_REFS_ORDINALS[k - 1],
                                                             "shows " + c if c else EXTRA_REFS_NO_CAPTION)
                     for k, c in enumerate(captions, start=first + 1))
```

- **RI1.** These five names exist with exactly this behaviour; `qwen_edit.py`'s import list is unchanged (QET11).
- **RI2.** The module docstring's first paragraph gains, at its end: ` Reference images
  (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): split_extra_ref,
  extra_refs_cap_problem and reference_sentence are bin/seed-edit's and character_dataset's shared --extra-ref
  rules.`

### 3.2 `movie_ui_seedgen.py` (commit C1)
Insert after `LORAS_MSG` (`:101`):

```python
REFS_MSG = "extra_refs must be a list of at most 9 {upload_id, caption} items"
```

Insert after `qwen_selection` (`:156-187`):

```python
def extra_refs_cap_error(model_id, count):
    """None when one edit of registry model model_id can take its own picture and count reference images, else the
    request's error text (reference images spec 3.2)."""
    if count == 0:
        return None
    entry = qwen_model(model_id)
    cap = entry["max_references"]
    if cap == 1:
        return ("%s reads only the first picture, so it takes no reference images (%d given); choose a qwen21 model "
                "(up to 9) or qwen2511-bf16 (up to 2)" % (entry["label"], count))
    if 1 + count > cap:
        return "%s takes at most %d reference images per edit (%d given)" % (entry["label"], cap - 1, count)
    return None


def clean_extra_refs(value, model_id):
    """(clean, None) or (None, error) for a request's extra_refs (reference images spec 3.2): None and [] are []; the
    first failing rule wins. clean is [{"upload_id", "caption"}] in order, each caption normalised as bin/seed-edit
    and bin/character do (stripped, then of trailing "." and whitespace; "" is None). model_id is the edit's registry
    model, or None (Z-Image). File existence is the server's check."""
    if value is None:
        return [], None
    if not (isinstance(value, list) and len(value) <= lib.EXTRA_REFS_MAX
            and all(isinstance(i, dict) and set(i) == {"upload_id", "caption"} for i in value)):
        return None, REFS_MSG
    clean = []
    for k, item in enumerate(value, start=1):
        upload_id, caption = item["upload_id"], item["caption"]
        if not (isinstance(upload_id, str) and lib.UPLOAD_ID_RE.fullmatch(upload_id)):
            return None, "reference image %d: upload %s not found" % (k, upload_id)
        if caption is not None:
            if not (isinstance(caption, str) and lib._argv_safe(caption)):
                caption = ":"                      # fails the rule below
            caption = caption.strip().rstrip(".").strip() or None
        if caption is not None and (len(caption) > lib.EXTRA_REFS_CAPTION_MAX or ":" in caption
                                    or any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in caption)):
            return None, ("reference image %d: caption must be at most 60 characters with no ':' and no control "
                          "characters" % k)
        clean.append({"upload_id": upload_id, "caption": caption})
    if len(set(i["upload_id"] for i in clean)) != len(clean):
        return None, "reference images must be distinct images"
    if clean and model_id is None:
        return None, "reference images need a Qwen edit model; Z-Image takes none"
    error = extra_refs_cap_error(model_id, len(clean)) if clean else None
    if error is not None:
        return None, error
    return clean, None
```

In `validate_run_request` (`:202-249`), right after `source, error = _source(body.get("source"))` and its `if`:

```python
    extra_refs, error = clean_extra_refs(body.get("extra_refs"), qwen_model_id if model == "qwen" else None)
    if error is not None:
        return None, error
```

and right after `if critic is True: clean["critic"] = True`:

```python
    if extra_refs:
        clean["extra_refs"] = extra_refs
```

- **RI3.** `clean` has no `extra_refs` key unless the request has at least one ref (SG pins hold).
- **RI4.** The docstring of `validate_run_request` gains ` extra_refs is cleaned by clean_extra_refs (reference
  images spec 3.2).` at its end.

### 3.3 `bin/seed-edit` (commit C2)
- **Imports:** add `import hashlib` between `import glob` and `import json` (stdlib; the docstring's import sentence
  stays true).
- **Constants**, after `EXTS` (`:81`):

```python
SEED_REFS_USE_ONE = (". Use it only where the edit below calls for it, and take from it whatever it is named for, even "
                     "if that is not a person. ")
SEED_REFS_USE_MANY = (". Use each of them only where the edit below calls for it, and take from each whatever it is "
                      "named for, even if that is not a person. ")
```

- **`parse`:** after `--critic-rounds` add `parser.add_argument("--extra-ref", dest="extra_ref", type=str,
  action="append", metavar="PATH[:CAPTION]")`.
- **`check_args`:** `given` gains `args.extra_ref` (so `--probe --extra-ref X` is refused by the existing `--probe
  takes no other options`). After the `--critic-rounds` range rule (`:175-177`), before `return`:

```python
    refs = list(args.extra_ref or [])
    if refs and args.model != "qwen":
        raise Refusal("--extra-ref is only for --model qwen")
    if len(refs) > lib.EXTRA_REFS_MAX:
        raise Refusal("--extra-ref is given %d times; at most 9 reference images are allowed" % len(refs))
    problem = qe.extra_refs_cap_problem(qwen_model, len(refs)) if refs else None
    if problem is not None:
        raise Refusal(problem)
```

  and the returned dict gains `"extra_refs": refs` (last key).
- **New functions**, after `prepare_source`:

```python
def read_ref(path, value):
    """Reference images spec 3.3: (PIL format, the EXIF-transposed RGB image) of one --extra-ref file, or Refusal."""
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as img:
            fmt = img.format
            if fmt not in EXTS:
                raise Refusal("--extra-ref %s: must be a PNG, JPEG or WebP image (got %s)" % (value, fmt))
            image = ImageOps.exif_transpose(img).convert("RGB")
    except Refusal:
        raise
    except Exception as e:
        raise Refusal("--extra-ref %s: cannot read it as an image (%s: %s)" % (value, type(e).__name__, e))
    return fmt, image


def prepare_refs(ctx):
    """Reference images spec 3.3: copy every --extra-ref to <run>/ref_KK.<ext> (unless it is that file), save its
    transposed RGB image as work/ref_KK.png and record run.json's extra_refs; nothing without --extra-ref."""
    refs, seen = [], {}
    for k, value in enumerate(ctx["opts"]["extra_refs"], start=1):
        try:
            path, caption = qe.split_extra_ref(value)
        except qe.SelectionError as e:
            raise Refusal(str(e))
        fmt, image = read_ref(path, value)
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        if digest in seen:
            raise Refusal("--extra-ref %s and %s are the same image bytes; give each reference image once"
                          % (seen[digest], value))
        seen[digest] = value
        name = "ref_%02d.%s" % (k, EXTS[fmt])
        dest = os.path.join(ctx["dir"], name)
        if not (os.path.exists(dest) and os.path.samefile(path, dest)):
            shutil.copyfile(path, dest)
        work = os.path.join(ctx["work"], "ref_%02d.png" % k)
        image.save(work)
        ctx["ref_paths"].append(work)
        refs.append({"file": name, "caption": caption, "sha256": digest})
    if refs:
        ctx["record"]["extra_refs"] = refs
        say("seed-edit: reference images: %s" % "; ".join(
            '%s ("%s")' % (r["file"], r["caption"]) if r["caption"] else "%s (no caption)" % r["file"] for r in refs))


def ref_prompt(prompt, refs):
    """Reference images spec 3.0 Decision 3: the reference sentence (Picture 2 onward) and its ending in front of
    prompt; prompt itself without refs."""
    if not refs:
        return prompt
    return (qe.reference_sentence([r["caption"] for r in refs], 1)
            + (SEED_REFS_USE_ONE if len(refs) == 1 else SEED_REFS_USE_MANY) + prompt)
```

- **`main`:** the `ctx` dict (`:516-517`) gains `"ref_paths": []`.
- **`run`:** the first `try` becomes `prepare_source(ctx)` then `prepare_refs(ctx)` inside the same `try` (a refusal
  writes state failed with every candidate failed, as the source's does).
- **`preflight`** (RI8, CC3): in the Qwen branch, replace `qe.wait_for_memory(entry["memory_gib"], entry["label"])`
  and its `try` with:

```python
    total = 1 + len(ctx["ref_paths"])
    if total > 1:
        problem = qe.reference_memory_problem(entry["id"], total)
        if problem is not None:
            raise Refusal("--extra-ref: " + problem)
    try:
        qe.wait_for_memory(qe.entry_floor(entry, total), entry["label"])
    except qe.Unavailable as e:
        raise Refusal(str(e))
```

- **`run_qwen`:** jobs become:

```python
    refs = rec.get("extra_refs") or []
    prompt = ref_prompt(opts["prompt"], refs)
    source = os.path.join(ctx["work"], "source.png")
    jobs = [{"n": c["n"], "seed": c["seed"], "prompt": prompt, "source": source, "stage_path": stage(ctx, c["n"]),
             "output_path": final_path(ctx, c["n"])} for c in rec["candidates"]]
    if ctx["ref_paths"]:
        for job in jobs:
            job["sources"] = [source] + ctx["ref_paths"]
```

  The rest of `run_qwen` (the plain and the critic path) is unchanged; run.json's `prompt` stays the user's prompt.
- **Docstring:** the usage's first line gains ` [--extra-ref PATH[:CAPTION] ...]` after `[--seed N]` on its second
  line, and a paragraph is added before `Exit codes:`: `--extra-ref PATH[:CAPTION] (Qwen models only, at most the
  model's max_references - 1, and 9) adds a reference image every candidate edit also gets after the source: it is
  copied to <run dir>/ref_KK.<ext>, recorded in run.json's extra_refs, and named in the prompt by its caption
  (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md).`
- **RI5.** Without `--extra-ref`, argv parsing, run.json, printed lines, jobs and the memory wait are as at `71a6c26`
  (`entry_floor(entry, 1) == entry["memory_gib"]`).
- **RI6.** With refs, every candidate job (and every critic redo job) lists `work/source.png` then
  `work/ref_01.png ...` as `"sources"`, and its prompt starts with the reference sentence.
- **RI7.** Every ref refusal happens before the backend runs: exit 2, one `Error:` line, run.json state `failed`
  with every candidate `failed`, `run_jobs` never called.
- **RI8.** The memory preflight counts the refs (CC3 fix).

### 3.4 `character_lib.py` (commit C3)
Insert after `_EDIT_LORA_KEYS` (`:239`):

```python
# Reference images (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md, 3.4): a
# character.json-only optional key. _OPTIONAL_KEYS stays equal to location_lib's (test_qet15).
_CHARACTER_OPTIONAL_KEYS = frozenset(["references"])
_REFERENCE_KEYS = frozenset(["file", "caption", "sha256"])
REFERENCES_MAX = 9
```

Insert after `_edit_problem` (`:364-384`):

```python
def _references_problem(refs):
    """The problem of a recorded references list (reference images spec 3.4), or None. Shape only."""
    if not (isinstance(refs, list) and 1 <= len(refs) <= REFERENCES_MAX):
        return "must be a list of 1 to 9 objects, got %r" % (refs,)
    seen = {}
    for k, item in enumerate(refs, start=1):
        if not (isinstance(item, dict) and set(item) == _REFERENCE_KEYS):
            return "item %d must be an object with exactly the keys caption, file, sha256, got %r" % (k, item)
        if item["file"] != "references/ref_%02d.png" % k:
            return "item %d: file must be references/ref_%02d.png, got %r" % (k, k, item["file"])
        caption = item["caption"]
        if caption is not None and not (isinstance(caption, str) and 1 <= len(caption) <= 60 and ":" not in caption
                                        and not any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in caption)):
            return ("item %d: caption must be null or 1 to 60 characters with no ':' and no control characters, got %r"
                    % (k, caption))
        if not (isinstance(item["sha256"], str) and SHA256_RE.fullmatch(item["sha256"])):
            return "item %d: sha256 must be 64 lowercase hex characters, got %r" % (k, item["sha256"])
        if item["sha256"] in seen:
            return "item %d repeats the image of item %d" % (k, seen[item["sha256"]])
        seen[item["sha256"]] = k
    return None
```

In `validate_character`: line `:395` becomes `extra = sorted(set(data) - _TOP_LEVEL_KEYS - _OPTIONAL_KEYS -
_CHARACTER_OPTIONAL_KEYS)`, and after the edit block (`:483-486`) add:

```python
    if "references" in data:
        if "edit" not in data:
            raise CharacterError("references: need the edit key (reference images are only for Qwen edits)")
        problem = _references_problem(data["references"])
        if problem is not None:
            raise CharacterError("references: " + problem)
```

- **RI9.** `_TOP_LEVEL_KEYS`, `_OPTIONAL_KEYS`, `_EDIT_KEYS` and the import set are unchanged; a character.json
  without `references` validates exactly as before.

### 3.5 `character_dataset.py` and `bin/character` (commit C4)
**Constants**, after `TEXT_SKILL` (`:919`):

```python
# Reference images (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md, 3.5).
REFS_DIR = "references"
CHARACTER_REFS_USE_ONE = (". Show it on or with this person exactly as it is named: worn, carried, or as part of how "
                          "they look.")
CHARACTER_REFS_USE_MANY = (". Show each of them on or with this person exactly as it is named: worn, carried, or as "
                           "part of how they look.")
REFS_REGENERATE_ERROR = ("--regenerate takes no --extra-ref: a character keeps the reference images it was created "
                         "with (the references key of character.json); create a new character for other reference "
                         "images")
REFS_ZIMAGE_ERROR = ("--extra-ref needs a Qwen edit model: give --seed-image (any --qwen-model but qwen2511-q4), or "
                     "--descriptor with --qwen-model qwen21-q4, qwen21-q8 or qwen21-bf16; the Z-Image engine takes no "
                     "reference images")
```

**Helpers**, after `reference_prompt` (`:931-935`):

```python
def refs_prompt(prompt, refs, first):
    """prompt, one space, the reference sentence (numbered from first + 1) and its ending when refs (character.json
    references items) is non-empty; prompt itself otherwise (reference images spec 3.0 Decision 3)."""
    if not refs:
        return prompt
    return "%s %s%s" % (prompt, qwen_edit.reference_sentence([r["caption"] for r in refs], first),
                        CHARACTER_REFS_USE_ONE if len(refs) == 1 else CHARACTER_REFS_USE_MANY)


def ref_paths(data):
    """The absolute paths of a character's reference images, in order ([] without the references key)."""
    char_dir = character_lib.character_dir(data["name"])
    return [os.path.join(char_dir, r["file"]) for r in data.get("references") or []]


def resolve_extra_refs(values):
    """(refs, None) or (None, error) for bin/character create's --extra-ref values: one {"path", "caption",
    "sha256"} per value, in order (sha256 of the file bytes)."""
    import ltx_image_fit
    if len(values) > qwen_edit.lib.EXTRA_REFS_MAX:
        return None, "--extra-ref is given %d times; at most 9 reference images are allowed" % len(values)
    refs, seen = [], {}
    for value in values:
        try:
            path, caption = qwen_edit.split_extra_ref(value)
        except qwen_edit.SelectionError as e:
            return None, str(e)
        try:
            ltx_image_fit.load_oriented_rgb(path)
        except Exception as e:
            return None, "--extra-ref %s: cannot read it as an image (%s: %s)" % (value, type(e).__name__, e)
        digest = _sha256(path)
        if digest in seen:
            return None, ("--extra-ref %s and %s are the same image bytes; give each reference image once"
                          % (seen[digest], value))
        seen[digest] = value
        refs.append({"path": os.path.abspath(path), "caption": caption, "sha256": digest})
    return refs, None


def _refs_line(items):
    """The printed list of reference images: references/ref_01.png ("caption"); references/ref_02.png (no caption)."""
    return "; ".join('%s ("%s")' % (r["file"], r["caption"]) if r["caption"] else "%s (no caption)" % r["file"]
                     for r in items)
```

**`_qwen_reference`** (`:968-1003`), char_01 with refs (approach 3):
- `floor = qwen_edit.memory_floor(edit_model, max(1, len(paths)))` where `paths = ref_paths(data)`;
- `prompt = refs_prompt(reference_prompt(data["descriptor"]), data.get("references") or [], 0)`;
- inside the attempt loop, when `paths` is non-empty: `spec = {"image": paths[0], "jobs": [{"prompt": prompt,
  "output_path": png, "seed": seed, "width": WIDTH, "height": HEIGHT, "images": list(paths)}], "edit":
  {"qwen_model": edit_model, "loras": edit_loras}, "skill": TEXT_SKILL}`, the header line is `"=== reference:
  char_01 attempt %d of %d (Qwen edit of the reference images, seed %d) ===" % (attempt, REFERENCE_ATTEMPTS, seed)`,
  and the work is `run_edit_child(spec, char_dir, step)`. Without `paths`, every line of the function is as today.

**`_generate_edits`** (`:1025-1053`): `paths = ref_paths(data)` at the top; in `spec_for`, each job dict gets
`"images": [source] + paths` (after `"height"`) when `paths` is non-empty.

**`_build_dataset`** (`:1056-1204`):
- After the plan is built (`:1074-1078`): `refs = data.get("references") or []`, and when `refs and (seed_mode or
  qwen_text)`: `plan = [dict(e, prompt=refs_prompt(e["prompt"], refs, 1)) for e in plan]`.
- The story-server wait (`:1105`) becomes `qwen_edit.memory_floor(data["edit"]["qwen_model"]["id"], 1 + len(refs))`.
- `gen_prompts[1]` for `qwen_text` (`:1118`) becomes `refs_prompt(reference_prompt(data["descriptor"]), refs, 0)`.
- After `manifest["edit"] = data["edit"]` (`:1158`): `if refs: manifest["references"] = refs`.
- Scoring is unchanged: every still is scored against char_00 (seed) or char_01 only (F1).

**`run_edit_child`** (`:1949-1969`, legacy qwen2511-bf16): the timeout argument `EDIT_CHILD_TIMEOUT_S` becomes
`timeout`, computed before `run_logged` as:

```python
    images = [job.get("images") or [] for job in spec["jobs"]]
    timeout = (EDIT_CHILD_TIMEOUT_S if not any(images)
               else max(EDIT_CHILD_TIMEOUT_S, qwen_edit.jobs_timeout([{"sources": i} for i in images])))
```

**`_run_registry_edit`** (`:1972-1993`): after the `jobs` comprehension add

```python
    for job, item in zip(jobs, spec["jobs"]):
        if item.get("images"):
            job["sources"] = list(item["images"])
```

**`create`** (`:1227-1445`):
- `extra_values = list(getattr(args, "extra_ref", None) or [])` next to `qwen_args` (`:1238`).
- First statement of the `if args.regenerate:` branch: `if extra_values: return _error(REFS_REGENERATE_ERROR)`.
- After the selection checks (after `:1350`), for a new character:

```python
    refs = []
    if extra_values and not args.regenerate:
        if not (seed_mode or qwen_text):
            return _error(REFS_ZIMAGE_ERROR)
        refs, problem = resolve_extra_refs(extra_values)
        if problem is None:
            problem = qwen_edit.extra_refs_cap_problem(edit_model, len(refs))
        if problem is None:
            memory = qwen_edit.reference_memory_problem(edit_model, 1 + len(refs))
            problem = None if memory is None else "--extra-ref: " + memory
        if problem is not None:
            return _error(problem)
```

- And for Regenerate, right after it:

```python
    if args.regenerate and data.get("references"):
        paths = ref_paths(data)
        missing = [p for p in paths if not os.path.isfile(p)]
        if missing:
            return _error("reference image %s of %s is missing; Regenerate reuses the reference images a character "
                          "was created with, so restore the file or create a new character" % (missing[0], name))
        cap = qwen_edit.max_references(edit_model)
        if 1 + len(paths) > cap:
            return _error("character %s has %d reference images, so each edit takes %d pictures, but %s takes at most "
                          "%d; choose a qwen21 model (up to 9 reference images) or qwen2511-bf16 (up to 2)"
                          % (name, len(paths), 1 + len(paths), qwen_edit.label(edit_model), cap))
        memory = qwen_edit.reference_memory_problem(edit_model, 1 + len(paths))
        if memory is not None:
            return _error("--extra-ref: " + memory)
```

- In the Regenerate persist block, after the `edit model:` / `image engine:` print (`:1385-1388`): `if
  data.get("references"): print("reference images: %s" % _refs_line(data["references"]))`.
- New character: after `os.makedirs(os.path.join(char_dir, "logs"), exist_ok=True)` (`:1417`):

```python
        for k, ref in enumerate(refs, start=1):
            os.makedirs(os.path.join(char_dir, REFS_DIR), exist_ok=True)
            ltx_image_fit.load_oriented_rgb(ref["path"]).save(
                os.path.join(char_dir, REFS_DIR, "ref_%02d.png" % k), format="PNG")
```

  and after `data["edit"] = ...` (`:1438-1439`): `if refs: data["references"] = [{"file": "references/ref_%02d.png" %
  k, "caption": r["caption"], "sha256": r["sha256"]} for k, r in enumerate(refs, start=1)]`. After the `edit model:`
  / `image engine:` print (`:1441-1444`): `if refs: print("reference images: %s" % _refs_line(data["references"]))`.
- **Module docstring** (`:13-17`): append to the paragraph ending `...-design.md).` at `:17`: ` Reference images
  (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): character.json's references join
  every Qwen edit after its own picture, and a descriptor character with references gets char_01 as a Qwen edit of
  them.`

**`bin/character`** (pinned):
- After `--lora` (`:84-86`):

```python
    p.add_argument("--extra-ref", dest="extra_ref", action="append", default=None, metavar="PATH[:CAPTION]",
                   help="a reference image (a prop, clothing, or the person) that every Qwen edit of the dataset also "
                        "gets after its own picture, named in the prompt by its optional caption (repeatable, at most "
                        "9; needs a Qwen model that takes several pictures: a qwen21 model or qwen2511-bf16); without "
                        "--seed-image, char_01 is a Qwen edit of these pictures instead of text alone")
```

- Docstring usage (`:5-8`): a line `                        [--extra-ref PATH[:CAPTION] ...]` is inserted after
  line 6 and after line 8 (both create forms). Lines 5-9 are otherwise unchanged.
- A paragraph is inserted before `Exit codes:` (`:31`): `Reference images
  (docs/superpowers/specs/2026-12-06-reference-images-seeds-characters-design.md): each --extra-ref PATH[:CAPTION]
  is copied to references/ref_KK.png and recorded in character.json, and every Qwen edit of the dataset gets it after
  its own picture, named in the prompt by its caption; --regenerate reuses them. Without --seed-image, char_01 is a
  Qwen edit of the reference images. The identity check still scores each still against char_00 or char_01 only.`

- **RI10.** Every ref refusal of `create` happens before the library lock: exit 2, one `Error:` line, no character
  directory, no trigger registered.
- **RI11.** A seed character with k refs edits every still with sources `[seed.png, ref_01.png, ...]`; a descriptor
  character with k refs edits char_01 from `[ref_01.png, ...]` and the 23 others from `[char_01.png, ref_01.png,
  ...]`. Prompts carry the sentence with the right picture numbers.
- **RI12.** character.json records `references`; `references/` survives Regenerate; Regenerate reuses the refs and
  takes no `--extra-ref`.
- **RI13.** Without refs, `create`, Regenerate, specs, prompts, manifest and character.json are as at `71a6c26`.
- **RI14.** The legacy child's timeout scales only when a job has `"images"`.
- **RI15.** Both story-server waits and the host check count the refs (CC3).

### 3.6 `movie_ui_lib.py` (commit C5)
After `help_flags` (`:1437-1459`):

```python
_TOOL_HELP_CACHE = {}
EXTRA_REFS_TOOL_MSG = ("%s has no --extra-ref option in this workspace (it predates reference images); choose a "
                       "workspace with a newer release")


def tool_help_flags(ws_real, tool, *args):
    """(flags, error) of <ws>/bin/<tool> [args...] --help, cached by (ws, tool, args, mtime_ns of bin/<tool>)
    (reference images spec 3.6). flags is a frozenset, or None with error "cannot read bin/<tool> [args] --help
    (exit N): <last stderr line>"."""
    name = " ".join(("bin/" + tool,) + args)
    path = os.path.join(ws_real, "bin", tool)
    try:
        key = (ws_real, tool, args, os.stat(path).st_mtime_ns)
    except OSError as e:
        return None, "cannot read %s --help (exit none): %s" % (name, e.strerror or e)
    with _HELP_LOCK:
        if key in _TOOL_HELP_CACHE:
            return _TOOL_HELP_CACHE[key]
    run = run_light(tool_argv(ws_real, tool, *(args + ("--help",))), ws_real)
    if run["timed_out"]:
        return None, "cannot read %s --help (timed out after %d s)" % (name, LIGHT_TIMEOUT)
    if run["exit_code"] == 0:
        value = (frozenset(parse_help_flags(run["stdout"])), None)
    else:
        code = "none" if run["exit_code"] is None else str(run["exit_code"])
        value = (None, "cannot read %s --help (exit %s): %s" % (name, code, last_line(run["stderr"])))
    with _HELP_LOCK:
        _TOOL_HELP_CACHE[key] = value
    return value


def extra_refs_tool_error(ws_real, tool, *args):
    """None when <ws>/bin/<tool> [args] --help lists --extra-ref, else the 409 text (reference images spec 3.0
    Decision 9)."""
    flags, error = tool_help_flags(ws_real, tool, *args)
    if flags is None:
        return error
    return None if "--extra-ref" in flags else EXTRA_REFS_TOOL_MSG % " ".join(("bin/" + tool,) + args)
```

In `seed_edit_argv` (`:1361-1377`), right after `if fields.get("critic") is True: argv.append("--critic")`:

```python
    for item in fields.get("extra_refs") or []:      # reference images spec 3.6
        path = os.path.join(run_dir, item["file"])
        argv += ["--extra-ref", path + ":" + item["caption"] if item.get("caption") else path]
```

In `character_argv` (`:1325-1358`), create branch, right after the `qwen_edit_flags` line and before `if
fields.get("force")`:

```python
    for item in fields.get("extra_refs") or []:      # reference images spec 3.6
        argv += ["--extra-ref", extra_ref_arg(state, item)]
```

- **RI16.** `extra_ref_arg` (`:1234-1239`) is reused unchanged. The Regenerate argv is unchanged (the tool reads the
  refs from character.json).

### 3.7 `movie_ui_server.py` (commit C5)
New helper after `store_upload` (`:1203-1210`):

```python
def _reference_uploads(state, refs):
    """Reference images spec 3.7: ApiError(400) unless every cleaned extra_refs item names an existing upload."""
    for k, item in enumerate(refs, start=1):
        if not os.path.isfile(os.path.join(state, "uploads", item["upload_id"])):
            raise ApiError(400, "reference image %d: upload %s not found" % (k, item["upload_id"]))
```

**`_h_seed_run_create`** (`:1898-1948`):
- After `source, ext = _seed_source(...)`:

```python
    refs = clean.get("extra_refs") or []
    if refs:
        _reference_uploads(server.state, refs)
        error = lib.extra_refs_tool_error(real, "seed-edit")
        if error is not None:
            raise ApiError(409, error)
```

- After `shutil.copyfile(source, os.path.join(run_dir, source_file))`:

```python
    ref_items = []
    for k, item in enumerate(refs, start=1):
        name = "ref_%02d.%s" % (k, item["upload_id"].rsplit(".", 1)[1])
        shutil.copyfile(os.path.join(server.state, "uploads", item["upload_id"]), os.path.join(run_dir, name))
        ref_items.append({"file": name, "caption": item["caption"], "sha256": item["upload_id"].split(".", 1)[0]})
```

- Inside `STORE_LOCK`, before `lib.write_json_atomic(...run.json...)`: `if ref_items: record["extra_refs"] =
  ref_items`; after the `critic` line: `if ref_items: fields["extra_refs"] = [{"file": r["file"], "caption":
  r["caption"]} for r in ref_items]`.

**`character_create_errors`** (`:1510-1557`): replace the final `if _edit_given(body):` block with:

```python
    refs_model, refs_checked = None, True
    if _edit_given(body):
        model_id, _loras, error = seedgen.qwen_selection(body.get("qwen_model"), body.get("loras"))
        if error is not None:
            errors.append(error)
            refs_checked = False
        else:
            refs_model = model_id
            if seed is None:
                text = seedgen.text_to_image_error(model_id)
                if text is not None:
                    errors.append(text)
    elif seed is not None:
        refs_model = seedgen.DEFAULT_QWEN_MODEL
    if refs_checked:
        refs, error = seedgen.clean_extra_refs(body.get("extra_refs"), refs_model)
        if error is not None:
            errors.append(error)
        else:
            for k, item in enumerate(refs, start=1):
                if not os.path.isfile(os.path.join(state, "uploads", item["upload_id"])):
                    errors.append("reference image %d: upload %s not found" % (k, item["upload_id"]))
```

(The existing selection and text-to-image texts and their order are unchanged.)

**`_h_character_create`** (`:1568-1584`), after the `if _edit_given(body):` block and before `return`:

```python
    refs_model = fields.get("qwen_model") or (seedgen.DEFAULT_QWEN_MODEL if fields["seed_upload"] else None)
    refs = seedgen.clean_extra_refs(body.get("extra_refs"), refs_model)[0]
    if refs:
        error = lib.extra_refs_tool_error(real, "character", "create")
        if error is not None:
            raise ApiError(409, error)
        fields["extra_refs"] = refs
```

**`_h_character_seed_folder`** (`:1642-1685`), after the `edit` block (`:1653-1661`):

```python
    refs, error = seedgen.clean_extra_refs(body.get("extra_refs"),
                                           edit[0] if edit is not None else seedgen.DEFAULT_QWEN_MODEL)
    if error is not None:
        raise ApiError(400, error)
    _reference_uploads(server.state, refs)
    if refs and not clean["preview"]:
        error = lib.extra_refs_tool_error(real, "character", "create")
        if error is not None:
            raise ApiError(409, error)
```

and in the job loop, after `if edit is not None: fields["qwen_model"], fields["loras"] = edit`: `if refs:
fields["extra_refs"] = refs`. `_character_rows` is unchanged (per-seed V1 rows never see refs).

**`_h_character_regenerate`** (`:1688-1719`): inside `if given:`, in the `else:` branch, after the selection has no
error and before the `elif descriptor:` text-to-image check, add (so the branch reads `if error ... elif refs_text
... elif descriptor ...`):

```python
            elif isinstance(record.get("references"), list) and seedgen.extra_refs_cap_error(
                    model_id, len(record["references"])) is not None:
                errors.append(seedgen.extra_refs_cap_error(model_id, len(record["references"])))
```

- **RI17.** Requests without refs run no new subprocess and produce the same records, fields, argv and responses.
- **RI18.** With refs: 400 for shape, caption, duplicate, Z-Image, cap and missing-upload errors; 409 for an old
  workspace tool; then copies (Seeds), records and job fields as specified.

### 3.8 The page (commit C5)
**`static/movie-ui/index.html`**
- Seeds: right after the `se-critic-box` line (`:214`), at its indentation:

```html
      <div id="se-xr-box" class="wide">
        <h3>Reference images <button id="se-xr-add" type="button">Add image…</button></h3>
        <input id="se-xr-file" type="file" accept="image/png,image/jpeg,image/webp" hidden>
        <span id="se-xr-status" class="muted"></span>
        <p id="se-xr-note" class="muted"></p>
        <ol id="se-xr-list"></ol>
      </div>
```

- Characters create: right after the closing `    </div>` of `ch-cq-qwen-box` (`:318`):

```html
    <div id="ch-xr-box" class="wide">
      <h3>Reference images <button id="ch-xr-add" type="button">Add image…</button></h3>
      <input id="ch-xr-file" type="file" accept="image/png,image/jpeg,image/webp" hidden>
      <span id="ch-xr-status" class="muted"></span>
      <p id="ch-xr-note" class="muted"></p>
      <ol id="ch-xr-list"></ol>
    </div>
```

- Characters detail: right after the closing `    </div>` of `ch-rq-qwen-box` (`:346`):
  `    <p id="ch-rq-xr-note" class="muted" hidden></p>`

**`static/movie-ui/app.js`**
- Mounts, right after `const STILLS_PICKER = qwenPicker("c-st", false);` (`:53`):

```js
  const SEED_REFS = refPicker("se-xr");
  const CHARACTER_REFS = refPicker("ch-xr");
```

- Right after `qwenPicker`'s closing `  }` (before `  function setSeedSource(`, `:2308`):

```js
  // Reference images spec 3.8: the Seeds and Characters copy of Compose's Extra references control. prefix names
  // its elements <prefix>-add, -file, -status, -note, -list. p.items holds {upload_id, caption}; p.update sets p.on.
  const SEED_REFS_HINT = "Each Qwen edit gets the source as Picture 1, then these pictures in order. A caption " +
    "names what a picture shows, e.g. the sword or her face from the side. More than 4 pictures in all can blend " +
    "faces, clothing and props.";
  const SEED_REFS_ZIMAGE_NOTE = "Reference images need the Qwen-Image model; Z-Image img2img takes none.";
  const CHAR_REFS_SEED_HINT = "Every Qwen edit of the dataset gets the seed as Picture 1, then these pictures in " +
    "order. A caption names what a picture shows, e.g. the red scarf or her face from the side. A picture of the " +
    "person must show the same person as the seed: the identity check still compares every still with the seed only.";
  const CHAR_REFS_TEXT_HINT = "Without a seed image, char_01 is a Qwen edit of these pictures (Picture 1 onward) " +
    "instead of text alone, and every other still gets char_01 as Picture 1, then these pictures. A caption names " +
    "what a picture shows, e.g. the red scarf or her face from the side. A picture of the person must show the " +
    "person the descriptor describes.";
  const CHAR_REFS_ZIMAGE_NOTE = "Reference images need a seed image or the Qwen-Image-2.1 engine; Z-Image takes none.";
  function refPicker(prefix) {
    const p = {items: [], on: false, max: 0, key: "", changed: function () {}};
    function node(suffix) { return $("#" + prefix + suffix); }
    // entry: the chosen registry model or null; off: why the control is disabled ("" when it is not); first: the
    // picture number of the first reference image; hint: the note when nothing is wrong.
    p.update = function (entry, off, first, hint) {
      p.max = entry ? entry.max_references - 1 : 0;
      p.on = !off && p.max > 0;
      let note;
      if (off) { note = off; }
      else if (!entry) { note = "checking models…"; }
      else if (p.max < 1) { note = entry.label + " reads only the first picture, so it takes no reference images."; }
      else if (p.items.length > p.max) {
        note = entry.label + " takes at most " + p.max + " reference images; remove " + (p.items.length - p.max) + ".";
      } else { note = hint; }
      node("-note").textContent = note;
      node("-add").disabled = !p.on || p.items.length >= p.max;
      const key = JSON.stringify([p.on, first, p.items.map(function (x) { return x.upload_id; })]);
      if (key === p.key) { return; }
      p.key = key;
      const list = clear(node("-list"));
      p.items.forEach(function (x, i) {
        const caption = el("input", {type: "text", maxlength: "60", size: "24", placeholder: "caption, e.g. the sword"});
        caption.value = x.caption;
        caption.disabled = !p.on;
        caption.addEventListener("input", function () { x.caption = caption.value; });
        const remove = el("button", {type: "button", text: "Remove"});
        remove.addEventListener("click", function () {
          p.items.splice(i, 1);
          p.changed();
        });
        list.appendChild(el("li", {}, ["Picture " + (i + first) + ": upload " + x.upload_id.slice(0, 12) + " ",
          caption, " ", remove]));
      });
    };
    p.over = function () { return p.on && p.items.length > p.max; };
    p.fields = function () {
      return p.on ? p.items.map(function (x) { return {upload_id: x.upload_id, caption: x.caption.trim() || null}; }) : [];
    };
    p.listen = function (callback) {
      p.changed = callback;
      node("-add").addEventListener("click", function () { node("-file").click(); });
      node("-file").addEventListener("change", async function () {
        const file = node("-file").files[0];
        node("-file").value = "";
        if (!file) { return; }
        node("-status").textContent = "uploading...";
        try {
          const id = await uploadFile(file);
          if (p.items.some(function (x) { return x.upload_id === id; })) {
            node("-status").textContent = "that image is already a reference image";
          } else {
            p.items.push({upload_id: id, caption: ""});
            node("-status").textContent = "uploaded " + id.slice(0, 12);
          }
        } catch (err) {
          node("-status").textContent = String(err.message);
        }
        callback();
      });
    };
    return p;
  }
```

- **`updateSeedButtons`** (`:2331-2392`): right after the line `    show($("#se-critic-box"), model === "qwen");`:

```js
    const seedPick = model === "qwen" ? SEED_PICKER.selection() : null;
    SEED_REFS.update(seedPick ? seedQwenEntry(seedPick.model) : null, model === "qwen" ? "" : SEED_REFS_ZIMAGE_NOTE, 2,
                     SEED_REFS_HINT);
```

  and in the reason chain, right after `else if (qwenReason) { reason = qwenReason; }`:
  `    else if (SEED_REFS.over()) { reason = $("#se-xr-note").textContent; }`
- **`seedBody`** (`:2394-2408`): right after `if (model === "qwen" && $("#se-critic").checked) { body.critic = true; }`:
  `    body.extra_refs = SEED_REFS.fields();`
- **`setupSeeds`** (`:2667-`): after `$("#se-generate").addEventListener("click", generateSeeds);`:
  `    SEED_REFS.listen(updateSeedButtons);`
- **`openCharacter`** (`:2712-2732`): right before `updateCharacterButtons();` at its end:

```js
    const refs = res.data.character.references || [];
    $("#ch-rq-xr-note").textContent = refs.length ? "Regenerate reuses the " + refs.length + " reference image" +
      (refs.length === 1 ? "" : "s") + " this character was created with: " + refs.map(function (r) {
        return r.caption ? "“" + r.caption + "”" : "(no caption)"; }).join(", ") + "." : "";
    show($("#ch-rq-xr-note"), refs.length > 0);
```

- **`updateCharacterButtons`** (`:2734-2773`): right after `if (createReason) { $("#ch-create").disabled = true; }`:

```js
    const refsPick = seedOn || textQwen ? CHARACTER_PICKER.selection() : null;
    CHARACTER_REFS.update(refsPick ? seedQwenEntry(refsPick.model) : null, seedOn || textQwen ? "" : CHAR_REFS_ZIMAGE_NOTE,
                          seedOn ? 2 : 1, seedOn ? CHAR_REFS_SEED_HINT : CHAR_REFS_TEXT_HINT);
    if (CHARACTER_REFS.over()) { $("#ch-create").disabled = true; }
```

- **`createCharacter`** (`:2775-2804`):
  - the folder-mode object literal gains `, extra_refs: CHARACTER_REFS.fields()` after `loras:
    CHARACTER_PICKER.selection().loras`;
  - in the non-force `else` branch, right after the statement `body = {ws: S.ws, ... : null};` (unchanged, pinned):
    `      body.extra_refs = CHARACTER_REFS.fields();`
  - the force branch is unchanged (`last_create_fields` already holds `extra_refs`).
- **`setupCharacters`** (`:2806-`): after `CHARACTER_REGEN_PICKER.listen(updateCharacterButtons);`:
  `    CHARACTER_REFS.listen(updateCharacterButtons);`

- **RI19.** The control is visible on both forms; disabled with `SEED_REFS_ZIMAGE_NOTE` / `CHAR_REFS_ZIMAGE_NOTE` for
  Z-Image, with the one-picture note for qwen2511-q4, and blocks Generate/Create when over the cap. A disabled
  control keeps its list and sends `extra_refs: []`.
- **RI20.** Compose's `#c-xr-*`, `S`'s initial line, `composeFields`, `fillCompose` and every pinned substring of
  Section 1 are untouched.
- **RI21.** No new text matches the page-wide regex bans (1.4). `node --check app.js` passes.

### 3.9 Data shapes (summary)
- Request item (Seeds, Characters create, seed-folder): `{"upload_id": "<64 hex>.<png|jpg|webp>", "caption": str |
  null}`.
- Seeds run.json (only with refs): `"extra_refs": [{"file": "ref_01.png", "caption": "the sword", "sha256":
  "<64 hex>"}, ...]`; job fields: `"extra_refs": [{"file": "ref_01.png", "caption": "the sword"}, ...]`.
- Character job fields (only with refs): `"extra_refs": [{"upload_id", "caption"}, ...]`.
- character.json (only with refs): `"references": [{"file": "references/ref_01.png", "caption": "the red scarf",
  "sha256": "<64 hex of the user's file>"}, ...]`; manifest.json gets the same list under `"references"`.
- In character.json `references` the `sha256` is the hash of the user's original input bytes, not of the re-encoded
  stored `references/ref_KK.png` (in run.json `extra_refs` it is the hash of the stored `ref_KK.<ext>`), so nothing
  should check a stored file against it.

### 3.10 What changes for existing runs and records

| Reader / writer | Verdict |
|---|---|
| Seeds without refs | Unchanged: no `extra_refs` in clean, fields, record, argv; no `ref_*` file; same jobs and floor |
| Characters without refs | Unchanged: no `references`, no `references/`; same specs, prompts, floors, timeouts |
| Old character.json | Validates as before (`references` is optional) |
| A character.json with `references` read by an older tool | Rejected as `top level: unexpected keys references` (Risk R6) |
| Compose, batches, `bin/ltx-movie` | Untouched |

---

## 4. Pins, counts and the concurrent branch

### 4.1 Pinned-commit tests
- **`test_mut26`** (`tests/test_movie_ui_builder.py:276-306`, `BASELINE = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"`):
  this branch touches three `PIPELINE_FILES` members, `character_lib.py` (C3), `character_dataset.py` and
  `bin/character` (C4). It fails from C3 until P1 by design. P1 is a test-only commit that sets `BASELINE` to
  `git log -1 --format=%H -- bin/ltx-movie bin/ltx-mlx-render bin/ltx-story-images bin/ltx-story-manifest
  bin/ltx-story-video bin/ltx-chain bin/ltx-generate bin/ltx-host-prep bin/ltx-host-restore bin/character
  bin/lora-catalog bin/judge-story bin/judge-clips bin/judge-stills bin/iterate-story bin/qwen-agent story_engine.py
  character_lib.py character_dataset.py lora_catalog.py pipeline_log.py z_image_skill.py ltx2_mlx_video_skill.py`
  and appends `, then to <that sha> (reference images on Seeds and Characters).` to the comment chain, before
  `# This invariant holds`. A later fix commit touching a pipeline file needs another re-pin right after it.
  Note: BASELINE `319224e...` predates the merge with `critic-zimage-contact`; P1 actually moved it from `2ae3fa6`
  to `bd6f442` (Case A).
- **`test_cl_t34`** (`movie_ui_batch.py` sha): not touched (this branch does not edit `movie_ui_batch.py`).
- **QET11** (`NEW_PY` tail, qwen_edit imports): the new test files are **not** added to `NEW_PY`; `qwen_edit.py`
  gets no import. Every edited Python file stays Python 3.9-compatible (no walrus, no `match`, no PEP 604/585
  annotations) and free of `load_module(` and `urllib`.

### 4.2 Pins that hold, and why

| Pin | Where | Why it holds |
|---|---|---|
| DK3 character_lib import set | `tests/test_dialogue.py:2026-2043` | no import added |
| QET15 `_OPTIONAL_KEYS`/`_EDIT_KEYS` equality | `tests/test_location_lib.py:488-489` | new `_CHARACTER_OPTIONAL_KEYS`; `_OPTIONAL_KEYS` unchanged |
| `_TOP_LEVEL_KEYS` | `character_lib.py:228-231` | unchanged; `references` is optional |
| QCLT27 help/docstring | `tests/test_character_tool.py:1271-1281` | `--qwen-model` help unchanged; usage line 8 keeps `[--trigger WORD] [--seed N] [--qwen-model ID] [--lora ID=SCALE ...]`; the new usage text is on its own line; `(CHARACTER_TWO_SOURCE with --qwen-model is refused)` and `--regenerate keeps the engine a character was created with.` are untouched; the help text wraps differently because the `--extra-ref` metavar widens argparse's column, so the test's normalisation also rejoins words split at a hyphen when wrapped (`re.sub(r"(?<=\w)- (?=\w)", "-", ...)`, one edited line, 5.3) |
| SGT34 `bin/seed-edit` import list | `tests/test_movie_ui_seedgen.py:1332-1336` | edited: `hashlib` added (3.3), 5.3 |
| XRT23 Compose control | `tests/test_movie_ui_extra_refs.py:171-210` | Compose untouched; the new factory has different names |
| Exact `seed_edit_argv` / `character_argv` | 1.2, 1.3 | new items only when `fields["extra_refs"]` is non-empty |
| run.json / job fields / clean literals | 1.2 | new keys only with refs |
| Seeds HTML order and `QWEN_BOX` | 1.2 | `se-xr-box` goes after `se-critic-box`, outside `se-qwen-box` |
| `createCharacter` body substring | `tests/test_movie_ui_qwen_edit.py:626` | `extra_refs` is set in a separate statement |
| `ROUTES == 68` | `test_movie_ui_http.py:44`, `test_location_ui.py:66`, `test_movie_ui_seedgen.py:629`, `test_movie_ui_seed_loras.py:129`, `test_movie_ui_seedfolder.py:923`, `:960`, `test_movie_ui_actions.py:499` | no route added |

### 4.3 Count pins, relative to `critic-zimage-contact`
`critic-zimage-contact` (local branch, specced in its `docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md`
4.2) adds `allow_contact`: +1 `FIELD_FLAGS`, +1 `DEFAULT_FIELDS`, +1 `FIELD_LEVELS`, and moves `test_mut26`'s
BASELINE and `test_cl_t34`'s sha. **This branch changes none of these counts (delta 0).**

| Pin | At `71a6c26` | After critic-zimage-contact | This branch's delta |
|---|---|---|---|
| `len(ROUTES)` | 68 | 68 | 0 |
| `len(FIELD_FLAGS)` / `len(supported)` | 35 | 36 | 0 |
| `len(DEFAULT_FIELDS)` | 37 | 38 | 0 |
| `(FIELD_LEVELS, FIXED_KEYS, DEFAULT_FIELDS)` | (32, 5, 37) | (33, 5, 38) | 0 |
| `test_mut26` BASELINE | 319224e | its P1 sha | moved by P1 |

Note: `319224e` predates the merge with `critic-zimage-contact`; P1 actually moved BASELINE from `2ae3fa6` to
`bd6f442` (Case A).

New tests of this branch **must not** assert any of these counts, so they pass in either merge order.

### 4.4 Merge-order dependency
- Both branches re-pin `test_mut26` (the same `BASELINE` line and the same comment chain), and both edit
  `character_lib.py`, `movie_ui_lib.py`, `index.html` and `app.js` (in different functions). The branch that merges
  **second** must:
  1. merge the updated `qwen-agent-redteam` into itself (a merge commit; never rebase);
  2. resolve `test_mut26` by keeping both comment-chain appendices in merge order;
  3. add a test-only re-pin commit setting `BASELINE` to the 4.1 `git log -1 --format=%H -- <PIPELINE_FILES>` of
     that tree (the merge commit, because both parents changed pipeline files), checked with `git diff --quiet
     <sha> -- <PIPELINE_FILES>`;
  4. run the full suite.
- **Recommended:** merge `critic-zimage-contact` first (it is implemented through its A4). If it has merged before
  this branch's implementation starts, first merge `origin/qwen-agent-redteam` into `ref-images-seeds-chars`; line
  numbers in this spec then shift, so locate every edit by the named function or literal.
- Merge commits only. Never amend, rebase or squash a pinned commit.

### 4.5 Baseline failures
At `71a6c26` the full suite has 28 known environmental failures (critic spec 4.3): 25 batch-fork disk-reserve
tests in `tests/test_movie_ui_http.py`, `tests/test_vlm_lifecycle.py::test_bt30...`,
`tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and
`tests/test_story_engine.py::test_rst62...`. A run of the 14 files this spec touches at `71a6c26` gave `1 failed
(test_d2), 553 passed`. The implementer records F0 with `python3 -m pytest -q -p no:cacheprovider tests/` before C1.

---

## 5. Acceptance criteria and named tests

### 5.1 KPIs

| ID | Criterion | Verified by |
|---|---|---|
| RIK1 | The full suite has no failure beyond F0 (4.5) at P1 | gate |
| RIK2 | Without refs nothing changes: every existing test passes; the only edits to existing tests are `test_mut26` (P1), `test_sgt34`'s import list (+`hashlib`, C2, because 3.3 adds `import hashlib`) and QCLT27's whitespace normalisation (C4, see 4.2); no pinned substring changes | the suite, RI-T12, RI-T21, RI-T27 |
| RIK3 | Every refusal happens before any model loads and before any job is queued or character directory made | RI-T8, RI-T10, RI-T14, RI-T24, RI-T25 |
| RIK4 | Every Qwen edit lists its own picture then the refs, in order, and its prompt names each ref with the right picture number | RI-T9, RI-T13, RI-T15, RI-T16, RI-T19 |
| RIK5 | Regenerate reuses the recorded refs and refuses a model that cannot take them | RI-T17, RI-T26 |
| RIK6 | Memory waits and host checks count the refs; values are unchanged without refs | RI-T11, RI-T15, RI-LV10 |
| RIK7 | Live: props appear and identity holds (RI-LV1, RI-LV4-RI-LV6 pass bars) | live checks |

Every RI requirement and RI-T test is a must-have. Every live check is a must-have for the user's decision, except
RI-LV3 (`qwen2511-bf16`), which may read "not run: <reason>". There are no nice-to-haves.

### 5.2 New tests
Four new files. Tools are loaded with `importlib.machinery.SourceFileLoader` + `exec_module` (as the files they
import from do). No test loads a model, contacts a server, or uses the real HOME.

**`tests/test_reference_images_core.py`** (imports `qwen_edit as qe`, `movie_ui_seedgen as seedgen`, `movie_ui_lib
as lib`)
- **RI-T1 `test_rit1_split_extra_ref`** (tmp files `a.png`, `b:c.png`): `qe.split_extra_ref(a)` is `(a, None)`;
  `a + ":the sword"` is `(a, "the sword")`; `a + ":  the sword . "` is `(a, "the sword")`; `a + ":"` is `(a, None)`;
  the existing file `b:c.png` alone is `("…/b:c.png", None)`; `"/nope.png"` and `"/nope.png:x"` raise
  `SelectionError` with the exact no-file text; a 61-character caption and a caption with `"\x07"` raise the exact
  caption text.
- **RI-T2 `test_rit2_the_mirrored_constants`**: parse `bin/ltx-movie` with `ast`; the top-level assignments
  `EXTRA_REFS_ORDINALS`, `EXTRA_REFS_NO_CAPTION`, `EXTRA_REFS_MAX`, `EXTRA_REFS_CAPTION_MAX` `literal_eval` to
  `qe.EXTRA_REFS_ORDINALS`, `qe.EXTRA_REFS_NO_CAPTION`, `lib.EXTRA_REFS_MAX`, `lib.EXTRA_REFS_CAPTION_MAX`.
- **RI-T3 `test_rit3_extra_refs_cap_problem`**: `None` for `("qwen21-q4", 0)`, `("qwen21-q4", 9)`,
  `("qwen2511-bf16", 2)`, `("qwen2511-q4", 0)`; the exact over-cap text for `("qwen21-q8", 10)` (cap 10, `give at
  most 9`) and `("qwen2511-bf16", 3)` (cap 3, `give at most 2`); the exact one-picture text for `("qwen2511-q4", 1)`.
- **RI-T4 `test_rit4_reference_sentence`**: `(["the sword", None], 1)` →
  `"Picture 2, the second input image, shows the sword; Picture 3, the third input image, is one more reference
  picture"`; `(["his face"], 0)` → `"Picture 1, the first input image, shows his face"`; nine `None` captions with
  `first=1` end with `"Picture 10, the tenth input image, is one more reference picture"`.
- **RI-T5 `test_rit5_clean_extra_refs`** (model `qwen21-q4` unless stated; `UP1`, `UP2` valid IDs):
  `None` and `[]` → `([], None)`; `"x"`, ten items, an item with an extra key → `REFS_MSG`; `{"upload_id": "x",
  "caption": None}` → `reference image 1: upload x not found`; a 61-character caption, a caption with `":"`, a
  caption with `"\x01"` → the caption text for that k; `[UP1, UP1]` → `reference images must be distinct images`;
  model `None` → `reference images need a Qwen edit model; Z-Image takes none`; `qwen2511-q4` with one →
  `Qwen-Image-Edit-2511 q4 (Lightning) reads only the first picture, so it takes no reference images (1 given);
  choose a qwen21 model (up to 9) or qwen2511-bf16 (up to 2)`; `qwen2511-bf16` with three →
  `Qwen-Image-Edit-2511 bf16 (Lightning, diffusers) takes at most 2 reference images per edit (3 given)`; captions
  `" the sword. "` and `""` clean to `"the sword"` and `None`; the first failing rule wins (item 1 bad upload and
  item 2 bad caption → the upload text).
- **RI-T6 `test_rit6_validate_run_request`**: a qwen body (`qwen_model: "qwen21-q4"`) with two refs → `clean
  ["extra_refs"]` is the cleaned list; with `extra_refs: []` or absent → no `extra_refs` key; a zimage body with
  one ref → `(None, "reference images need a Qwen edit model; Z-Image takes none")`; a qwen body without
  `qwen_model` (`qwen21-q4` default, `seedgen.DEFAULT_QWEN_MODEL`) with nine refs passes and with ten gives
  `REFS_MSG`.

**`tests/test_seed_edit_reference_images.py`** (`import test_seed_edit_tool as st`; `from test_seed_edit_tool import
env`; `qe.run_jobs` replaced by a recorder that writes a 64x64 PNG to each job's `output_path` and returns ok
results; `qe.install_problem` → `(None, {})`; `qe.total_gib` → 128.0; `qe.avail_gib` → 128.0)
- **RI-T7** is in the character file (below).
- **RI-T8 `test_rit8_argument_refusals`**: exit 2 and the exact stderr `Error: <text>\n` for: `--model zimage
  --extra-ref f` (`--extra-ref is only for --model qwen`); ten `--extra-ref` with `--qwen-model qwen21-q4` (count
  text); `--model qwen --extra-ref f` with no `--qwen-model` (qwen2511-q4, `qe.extra_refs_cap_problem` text);
  `--qwen-model qwen2511-bf16` with three; `--probe --extra-ref f` (`--probe takes no other options`). No run
  directory is created.
- **RI-T9 `test_rit9_a_qwen_run_with_two_references`**: `--qwen-model qwen21-q4 --candidates 2 --extra-ref
  <sword.png>:the sword --extra-ref <coat.jpg>` (the JPEG drawn with PIL). Asserts: exit 0; `ref_01.png` and
  `ref_02.jpg` in the run directory are byte-equal to the inputs; `work/ref_01.png`, `work/ref_02.png` exist;
  run.json `extra_refs == [{"file": "ref_01.png", "caption": "the sword", "sha256": <sha of sword.png>}, {"file":
  "ref_02.jpg", "caption": None, "sha256": <sha of coat.jpg>}]` and run.json `prompt == st.PROMPT`; each recorded
  job has `"source" == work/source.png`, `"sources" == [work/source.png, work/ref_01.png, work/ref_02.png]` and
  `"prompt" == "Picture 2, the second input image, shows the sword; Picture 3, the third input image, is one more
  reference picture" + bin.SEED_REFS_USE_MANY + st.PROMPT`; stdout contains `seed-edit: reference images:
  ref_01.png ("the sword"); ref_02.jpg (no caption)`.
- **RI-T10 `test_rit10_reference_refusals_fail_the_run`**: a missing file, a GIF (`must be a PNG, JPEG or WebP image
  (got GIF)`), a truncated PNG (`cannot read it as an image (`…), two files with the same bytes (`are the same image
  bytes`), and a 61-character caption: exit 2, `Error:` line exact, run.json `state == "failed"`, `error` equal to
  the text, every candidate `failed`, the recorder never called.
- **RI-T11 `test_rit11_the_memory_preflight`**: with `qe.wait_for_memory` replaced by a recorder: no refs → called
  with `(20.0, "Qwen-Image-2.1 q4")`; nine refs → `(36.0, "Qwen-Image-2.1 q4")`; with `qe.total_gib` → 30.0 and nine
  refs → exit 2, `Error: --extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with
  at least 36 GiB of memory (this host has 30.0 GiB)`.
- **RI-T12 `test_rit12_without_references_nothing_changes`**: a qwen run without `--extra-ref`: no `extra_refs` in
  run.json, no `ref_*` file, jobs have no `"sources"` key, job prompt `== st.PROMPT`.
- **RI-T13 `test_rit13_the_critic_gets_the_references`**: `--critic` with one ref; `sys.modules["image_critic"]`
  replaced by a fake module whose `edit_with_critic` records `jobs` and returns `([ok results], None)` (with
  `DEFAULT_ROUNDS = 2`, `PASS_SCORE = 7`); every recorded job has the two-item `"sources"` and the one-ref prompt
  (`SEED_REFS_USE_ONE`).

**`tests/test_character_reference_images.py`** (`from test_character_tool import _Fakes, _qwen_fakes, _ronin_create,
_seed_image, lib_dir, RONIN_DESCRIPTOR, tool, character_dataset, character_lib`; `qwen_edit.total_gib` → 128.0 in
every test that passes refs)
- **RI-T7 `test_rit7_the_references_schema`**: a valid character (`make_character` + an `edit` block + `references`
  with two items) validates and round-trips through `write_character`/`load_character`; each of: not a list, `[]`,
  ten items, an extra key, `file` `references/ref_02.png` at item 1, a 61-character caption, a caption with `":"`,
  a bad sha256, a repeated sha256, and `references` without `edit` raises `CharacterError` with exactly `references:
  <text>`; `character_lib._OPTIONAL_KEYS == frozenset(["edit"])`; an unknown key still gives `top level: unexpected
  keys <key>`.
- **RI-T14 `test_rit14_create_refusals`**: exit 2, exact stderr, no `<lib>/<name>` directory and no trigger
  registered, for: `--regenerate --extra-ref f` on an existing character (`REFS_REGENERATE_ERROR`); a descriptor
  create without `--qwen-model` (`REFS_ZIMAGE_ERROR`); a seed create with `--qwen-model qwen2511-q4` and one ref;
  ten refs; a missing file; two equal files; an unreadable file; nine refs with `qwen_edit.total_gib` → 16.0
  (`Error: --extra-ref: Qwen-Image-2.1 q4 with 10 reference images is unavailable: needs a host with at least 36 GiB
  of memory (this host has 16.0 GiB)`).
- **RI-T15 `test_rit15_a_seed_character_with_references`**: `_Fakes(scores=[9] * 25)`; `wait_for_avail` replaced by a
  recorder; `create kyra --phrase "the woman" --seed-image <seed> --qwen-model qwen21-q4 --no-review --extra-ref
  <scarf.png>:the red scarf --extra-ref <face.png>`. Asserts: exit 0; `references/ref_01.png`, `ref_02.png` are PNGs;
  character.json `references == [{"file": "references/ref_01.png", "caption": "the red scarf", "sha256": <sha>},
  {"file": "references/ref_02.png", "caption": None, "sha256": <sha>}]`; every job of the `run_edit_child` spec(s)
  has `"images" == [<char_dir>/seed.png, <char_dir>/references/ref_01.png, <char_dir>/references/ref_02.png]` and
  `"prompt" == edit_prompt(shot, pose, setting) + " Picture 2, the second input image, shows the red scarf; Picture
  3, the third input image, is one more reference picture" + CHARACTER_REFS_USE_MANY`; manifest `references`
  equals character.json's; the recorder saw `22.0` (`memory_floor("qwen21-q4", 3)`); every VLM check compared
  char_00 with a still (unchanged identity check); stdout has `reference images: references/ref_01.png ("the red
  scarf"); references/ref_02.png (no caption)`.
- **RI-T16 `test_rit16_a_descriptor_character_edits_char_01_from_the_references`**: `_qwen_fakes(monkeypatch, [9] *
  25)`; `_ronin_create("--qwen-model", "qwen21-q4", "--extra-ref", face + ":his face")`. Asserts: exit 0; the first
  fake `run_jobs` call has one job with `"source" == ref_01`, `"sources" == [ref_01]`, `skill == TEXT_SKILL`, and
  prompt `reference_prompt(RONIN_DESCRIPTOR) + " Picture 1, the first input image, shows his face" +
  CHARACTER_REFS_USE_ONE`; stdout has `=== reference: char_01 attempt 1 of 3 (Qwen edit of the reference images,
  seed 0) ===`; the second call has 23 jobs, each with `"sources" == [char_01.png, ref_01]` and a prompt ending
  `" Picture 2, the second input image, shows his face" + CHARACTER_REFS_USE_ONE`; manifest `items[0]["gen_prompt"]`
  is the char_01 prompt.
- **RI-T17 `test_rit17_regenerate_reuses_the_references`**: create as in RI-T15 (two refs), then `create kyra
  --regenerate --no-review --qwen-model qwen21-q8`: exit 0, `references/` still holds both files, every job has the
  same three `"images"`, stdout has the `reference images:` line. Then `--qwen-model qwen2511-bf16` with three refs
  recorded (write a three-item character) → exit 2 with the exact `character kyra has 3 reference images, ...`
  text; then delete `references/ref_01.png` → exit 2 with the exact missing text.
- **RI-T18 `test_rit18_the_legacy_child_timeout`**: `run_logged` replaced by a recorder that writes the report; a
  legacy spec without `"images"` → timeout 7200; a spec of 18 jobs with three `"images"` each → `max(7200,
  qwen_edit.jobs_timeout(...)) == 97200`.
- **RI-T19 `test_rit19_registry_edits_pass_the_sources`**: `_run_registry_edit` with a spec whose jobs have
  `"images"` → the fake `run_jobs` jobs carry `"sources"` equal to them; without `"images"` → no `"sources"` key.
- **RI-T20 `test_rit20_the_help_and_the_docstring`**: `bin/character create --help`, whitespace-normalised with hyphen wraps rejoined (as QCLT27), contains
  `--extra-ref PATH[:CAPTION]` and `without --seed-image, char_01 is a Qwen edit of these pictures instead of text
  alone`; `tool.__doc__` contains `[--extra-ref PATH[:CAPTION] ...]` twice and the paragraph's first sentence; the
  four QCLT27 substrings are still present.
- **RI-T21 `test_rit21_without_references_nothing_changes`**: a seed create and a Qwen descriptor create without
  refs: no `references` key, no `references/` directory, no job has `"images"` or `"sources"`, the char_01 header is
  the text-to-image one.

**`tests/test_movie_ui_reference_images.py`** (`from test_movie_ui_qwen_edit import _function, _page, _upload, env`;
`from test_movie_ui_shots_zimage import _node`; `import test_movie_ui_seedgen as tsg`)
- **RI-T22 `test_rit22_tool_help_flags`**: a tmp workspace whose `bin/seed-edit` is a Python stub printing
  `"  --extra-ref PATH[:CAPTION]  a reference image\n"` for `--help`: `lib.extra_refs_tool_error(ws, "seed-edit")
  is None`; a second call does not call `lib.run_light` (count with a wrapper); after rewriting the stub without the
  line (and bumping its mtime with `os.utime`) the result is `bin/seed-edit has no --extra-ref option in this
  workspace (it predates reference images); choose a workspace with a newer release`; a stub exiting 3 with stderr
  `boom` gives `cannot read bin/seed-edit --help (exit 3): boom`; `("character", "create")` names `bin/character
  create`.
- **RI-T23 `test_rit23_the_argv`**: `lib.seed_edit_argv` of the SGT18 fields plus `extra_refs: [{"file":
  "ref_01.png", "caption": "the sword"}, {"file": "ref_02.jpg", "caption": None}]` equals the plain argv with
  `["--extra-ref", <run_dir>/ref_01.png:the sword, "--extra-ref", <run_dir>/ref_02.jpg]` inserted right before
  `--candidates`; `lib.character_argv("character-create", {..., "qwen_model": "qwen21-q4", "loras": [], "extra_refs":
  [{"upload_id": UP, "caption": "the red scarf"}]}, ws, state)` ends `[..., "--qwen-model", "qwen21-q4",
  "--extra-ref", <state>/uploads/UP:the red scarf, "--no-review"]`; the Regenerate argv has no `--extra-ref`.
- **RI-T24 `test_rit24_a_seed_run_with_references`** (`tsg.env`; `<ws>/bin/seed-edit` rewritten by a local helper
  `stub_seed_edit_refs(ws, tsg.OK_MODELS)` that prints the probe JSON for `--probe` and the RI-T22 help line for
  `--help`): two uploads (PNG, JPEG), `POST /api/seeds/runs` with `model: "qwen", qwen_model: "qwen21-q4",
  extra_refs: [{upload_id: up1, caption: " the sword. "}, {upload_id: up2, caption: null}]` → 201; the run
  directory has `ref_01.png`, `ref_02.jpg` byte-equal to the uploads; run.json `extra_refs == [{"file":
  "ref_01.png", "caption": "the sword", "sha256": up1 stem}, {"file": "ref_02.jpg", "caption": None, "sha256": up2
  stem}]`; job `fields["extra_refs"] == [{"file": "ref_01.png", "caption": "the sword"}, {"file": "ref_02.jpg",
  "caption": None}]`; `job["argv"] == lib.seed_edit_argv(job["fields"], ws)`. Refusals (no run directory created):
  an unknown upload → 400 `reference image 1: upload <id> not found`; zimage → 400 Z-Image text; the original
  `tsg.stub_seed_edit` (no help line) → 409 with the tool text.
- **RI-T25 `test_rit25_character_create_and_seed_folder`** (`env` of test_movie_ui_qwen_edit; `mt.stub_config(ws,
  {"character create --help": {"stdout": "  --extra-ref PATH[:CAPTION]  x\n"}})`): a seed create with
  `qwen_model: "qwen21-q4"` and one ref → 201, job `fields["extra_refs"] == [{"upload_id": up, "caption": "the red
  scarf"}]`, argv `== lib.character_argv("character-create", fields, ws, state)`; a descriptor create without
  `qwen_model` and one ref → 400 with `reference images need a Qwen edit model; Z-Image takes none` among `errors`;
  a missing upload → 400 `reference image 1: upload <id> not found`; without the help stub → 409 tool text.
  Seed-folder (two seeds, one ref, `preview: false`) → 201, both jobs' fields carry the same `extra_refs`; a bad ref
  → 400 before any job. "Create anyway": replaying `last_create_fields` with `force: true` keeps `extra_refs`.
- **RI-T26 `test_rit26_regenerate_checks_the_cap`**: a recorded character with three `references` and an edit
  block; `POST /api/characters/kyra/regenerate` with `qwen_model: "qwen2511-bf16"` → 400, `errors == ["Qwen-Image-Edit-2511
  bf16 (Lightning, diffusers) takes at most 2 reference images per edit (3 given)"]`; with `qwen21-q4` → 201.
- **RI-T27 `test_rit27_without_references_the_requests_are_unchanged`**: a seed run, a character create and a
  seed-folder queue without `extra_refs` (and with `extra_refs: []`): no `extra_refs` key in records or fields, and
  `lib.run_light` is never called with a `--help` argv (wrapper).
- **RI-T28 `test_rit28_the_page`**: `html.count('id="%s"' % i) == 1` for every `se-xr-*`, `ch-xr-*` id and
  `ch-rq-xr-note`; `html.index('id="se-critic-box"') < html.index('id="se-xr-box"') < html.index('id="se-strength-box"')`;
  `html.index('id="ch-cq-qwen-box"') < html.index('id="ch-xr-box"') < html.index('id="ch-create"')`; `js.count("
  function refPicker(prefix) {") == 1`; the two mount lines occur once; `body.extra_refs = SEED_REFS.fields();` in
  `_function(js, "  function seedBody() {")`; `body.extra_refs = CHARACTER_REFS.fields();` in `_function(js, "
  async function createCharacter(force) {")`; the regex bans (1.4) hold; `node --check` passes; and, when node is
  installed, `_function(js, "  function refPicker(prefix) {")` runs in node with a fake `$`/`el`/`clear` (a minimal
  node object with `textContent`, `disabled`, `children`, `appendChild`, `addEventListener`) and checks:
  `update({max_references: 10, label: "Q"}, "", 2, "H")` gives note `H`, `on` true and `fields()` mapping `"
  the sword "` to `"the sword"` and `""` to `null`; `update({max_references: 3, label: "B"}, "", 2, "H")` with three
  items gives note `B takes at most 2 reference images; remove 1.` and `over()` true; `update({max_references: 1,
  label: "S"}, "", 2, "H")` gives `S reads only the first picture, so it takes no reference images.`; `update(null,
  "Z", 2, "H")` gives note `Z`, `on` false and `fields()` `[]`; the list's first item text starts `Picture 2:` (first
  2) and `Picture 1:` (first 1).

### 5.3 Existing tests edited
- `tests/test_movie_ui_builder.py::test_mut26`: BASELINE and comment chain, P1 (4.1).
- `tests/test_movie_ui_seedgen.py::test_sgt34`: `"hashlib"` inserted after `"glob"` in the expected `bin/seed-edit`
  import list, C2.
- `tests/test_character_tool.py::test_qclt27_the_descriptor_qwen_help`: `import re`, and the help normalisation
  becomes `re.sub(r"(?<=\w)- (?=\w)", "-", " ".join(proc.stdout.split()))`, C4. Reason: the `PATH[:CAPTION]` metavar
  widens argparse's help column, so `Qwen-Image-2.1` wraps at a hyphen. The four pinned substrings are unchanged.

---

## 6. Live checks (the user runs these on the Qwen host; the assistant never accesses macstudio)

All on `qwen21-q4` unless stated; record wall time per candidate/still and `mlx peak memory` from the child log.
- **RI-LV1 Seeds props.** A person photo as source; refs `sword.png:the sword`, `coat.jpg:the long red coat`;
  prompt "she holds the sword and wears the long red coat, standing in a courtyard"; 4 candidates. **Pass:** both
  props recognisable in at least 3 of 4; run.json `extra_refs` lists both with their sha256.
- **RI-LV2 Seeds identity.** Source: a medium shot of a person; ref: a close-up of the same person's face, caption
  "her face". Same seed with and without the ref. **Pass:** the user judges the face closer to the person with the
  ref in at least 3 of 4 candidate pairs.
- **RI-LV3 Seeds on `qwen2511-bf16`** (may be "not run: <reason>"): RI-LV1 with the two refs; no child timeout.
- **RI-LV4 Character, seed + props.** Seed create with refs "the red scarf" and "the curved sword". **Pass:** the
  contact sheet keeps at least `MIN_KEEP` (12) stills, and the scarf is visible in at least 18 of 24 stills.
- **RI-LV5 Character, seed + identity ref.** The same seed and seed number, with and without a profile photo of the
  same person ("her face in profile"). **Pass:** kept count with the ref is at least the count without it, and the
  user judges the profile-shot stills (VARIANTS 3, 8) closer to the person.
- **RI-LV6 Character, descriptor + identity ref (no seed).** `--qwen-model qwen21-q4` with a face photo ("his
  face"). **Pass:** char_01 resembles the photo (user judgement) and at least 12 stills are kept.
- **RI-LV7 Character, descriptor + prop-only ref (no seed).** One ref "the curved sword". Record whether char_01
  shows a person (not just the sword). Decision input for open question 1; no pass bar.
- **RI-LV8 Seed-folder.** Three seeds, one ref: each character has `references/ref_01.png` and the same
  `references` item in character.json.
- **RI-LV9 Regenerate.** Regenerate RI-LV4's character with `qwen21-q8`: same refs used (log shows `reference
  images:`); with `qwen2511-bf16` and a three-ref character the page shows the 400 text.
- **RI-LV10 Memory.** A seed run with 9 refs: peak memory at most `memory_floor("qwen21-q4", 10)` = 36 GiB; no child
  timeout. Record seconds per candidate.
- **RI-LV11 Old workspace.** Pick an agent release workspace older than this feature in the page, add a ref on
  Seeds and on Characters: 409 with the tool text, no run directory, no job.
- **RI-LV12 The controls.** Seeds with Z-Image: control disabled, note `SEED_REFS_ZIMAGE_NOTE`; Qwen 2511 q4:
  one-picture note; Characters descriptor with Z-Image: `CHAR_REFS_ZIMAGE_NOTE`; three refs on qwen2511-bf16:
  over-cap note and Create disabled.

---

## 7. Risks and review focus

### 7.1 Risks
- **R1 Prop-only refs without a seed.** char_01 is an edit of the refs (Decision 7). If the model draws the prop
  alone, the self-check (`score_still(png, png)`, a self-comparison) still passes; only the contact sheet shows it.
  RI-LV7 measures it; open question 1 offers the alternative.
- **R2 Identity refs of another person.** The identity check compares with the seed only (F1). A different face in
  a ref can blend into every still; stills may still pass if the blend is mild. The UI note warns.
- **R3 Props become identity.** Every training still carries the props, so the trained LoRA ties them to the
  character (intended for clothing; a sword then appears in every shot).
- **R4 Memory and time.** `reference_gib` (2.0 qwen21, 3.0 qwen2511) is [XR]'s inferred value. A character dataset
  is 24 edits, so 9 refs on qwen21-q4 multiply the edit time roughly as in [XR] Decision 7 (up to about 18x per
  edit); the run_jobs timeout scales (`jobs_timeout`). RI-LV10 measures.
- **R5 Quality above 4 pictures.** The edit models are tuned for 1-3 input pictures; the Seeds hint says so. No
  warning line is printed (Compose's `EXTRA_REFS_WARN_ABOVE` is not copied) **[spec choice]**.
- **R6 Old tools.** An older release cannot load a character.json with `references` (unexpected key). Regenerating
  such a character from an older workspace fails with that message.
- **R7 Server availability is per model, not per total.** The Seeds and Characters 409 availability check uses the
  probe's single-picture floor; a host between the two floors gets the tool's exit-2 refusal (run.json failed /
  job failed) instead of a 409.
- **R8 Merge conflicts** with `critic-zimage-contact` in `test_mut26` (certain) and possibly in `character_lib.py`,
  `movie_ui_lib.py`, `app.js` (different functions). Section 4.4.

### 7.2 Review focus
1. Byte identity without refs: no new key, argv item, printed line, file, prompt change or `"sources"`/`"images"`
   key on any path; `entry_floor(entry, 1)` equals `memory_gib`.
2. The descriptor path: char_01 uses `run_edit_child` only when refs exist; the 23 edits list char_01 first.
3. `_run_registry_edit` maps `"images"` to `"sources"`; the legacy child receives `"images"` directly.
4. Regenerate: `references/` lives outside `dataset/` and survives `_regenerate`; `--extra-ref` is refused.
5. The Seeds HTML order pins and the `createCharacter` substring pin (Section 4.2).
6. `refPicker` nested functions are indented at least 4 spaces, so `_function` (which ends at `"\n  }\n"`) returns
   the whole factory.

---

## 8. Commit order (binding; merge commits only; never amend, rebase or squash)

| # | Commit | Files | Tests in the commit |
|---|---|---|---|
| C1 | feat: shared reference-image rules in qwen_edit and movie_ui_seedgen | `qwen_edit.py`, `movie_ui_seedgen.py` | `tests/test_reference_images_core.py` (RI-T1-RI-T6) |
| C2 | feat: seed-edit --extra-ref | `bin/seed-edit` | `tests/test_seed_edit_reference_images.py` (RI-T8-RI-T13) |
| C3 | feat: character.json records reference images | `character_lib.py` | `tests/test_character_reference_images.py` with RI-T7 |
| C4 | feat: bin/character --extra-ref | `bin/character`, `character_dataset.py` | RI-T14-RI-T21 appended to `tests/test_character_reference_images.py` |
| C5 | feat: Seeds and Characters screens take reference images | `movie_ui_lib.py`, `movie_ui_server.py`, `static/movie-ui/index.html`, `static/movie-ui/app.js` | `tests/test_movie_ui_reference_images.py` (RI-T22-RI-T28) |
| P1 | test: re-pin test_mut26 to the reference-images pipeline | `tests/test_movie_ui_builder.py` | BASELINE equals 4.1's `git log -1 --format=%H -- <PIPELINE_FILES>` (C4's sha unless a fix followed) |

- `test_mut26` fails from C3 until P1 by design; run each commit's own tests plus the files of 4.5, and the full
  suite at P1 (RIK1).
- Every commit message ends with the attribution lines the session requires.
- A review fix that touches a pipeline file is followed by another re-pin commit.

---

## 9. What is left to the implementer (no design choices)
- Copying the strings and code shapes above verbatim, at the stated places.
- Writing the test bodies for the stated assertions with the named helpers and fixtures; drawing the test images
  with PIL.
- Finding P1's sha with 4.1's command, and, if `critic-zimage-contact` merged first, following 4.4.

**Open questions (each has the default this spec builds; ask the user only if the default is unwanted)**
1. **Descriptor + prop-only refs, no seed.** Default: char_01 is an edit of every ref (no role field; R1).
   Alternative: a per-picture "this is the person" checkbox; char_01 is an edit only when one is ticked, else
   text-to-image with the refs only in the 23 follow-up edits. This changes the request item shape (`{upload_id,
   caption, person}`) and adds a branch.
2. **Regenerate and refs.** Default: fixed at create (F2). Alternative: Regenerate may replace the refs (a
   `--extra-ref` on `--regenerate` and an upload control in the detail panel).
