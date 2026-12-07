# Custom edit LoRAs in character and location records: the strict `edit` validator accepts what `qwen_settings` records

Date: 2026-12-06

Status: design spec (bug fix). The implementation plan is
`docs/superpowers/plans/2026-12-06-custom-lora-validator.md`.

**Where.** Worktree `$S/clv-wt`, branch `custom-lora-validator`, a clean checkout of `origin/qwen-agent-redteam` at
`71a6c26` (Merge PR #40, batch-cast-guard). `S` is
`/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`. `WS` is
`qwen-agent-workspace/`. Every path is relative to `WS`, and every line number was checked at `71a6c26`. Nobody
accesses macstudio. The live checks (Section 7) are the user's to run. Nothing is pushed.

Choices that the controller has to confirm with the user are marked **[controller call]**. Each one has a binding
default that the plan implements. The implementer makes no design decisions: names, messages, constants and code
shapes in Sections 3 and 4 are exact.

---

## 0. Intent and scope

### 0.1 The bug (user report, reproduced in code)

Creating a character in the movie-ui Characters modal with a **custom** (user-added) Qwen edit LoRA selected fails with
a traceback ending in:

```
CharacterError: edit: loras must be a list of objects with exactly the keys file, id, repo (non-empty strings) and scale (a number in (0, 2]), got [...]
```

The user's custom LoRA has a trigger. It cannot be "fixed" from the Characters screen: the screen's only option for it
is "remove", which deletes it from the registry (after a warning). The records have to accept the LoRA as it is
recorded.

### 0.2 Binding decisions (from the controller)

- D1. Fix this in the validator, not in the UI, the argv layer or `bin/character` parsing.
  `movie_ui_seedgen.qwen_settings` already produces the intended shape.
- D2. `_edit_problem` accepts exactly the item shapes `qwen_settings` records: a built-in LoRA, a custom Hugging Face
  LoRA (with `revision` and `trigger`), and a custom local file (with `source: "local"`, `sha256` and `trigger`, and no
  `repo`). `character_lib.py` and `location_lib.py` get identical code, and the existing parity test keeps them
  identical.
- D3. Nothing else is loosened. Unknown keys, missing keys, a bad scale and a bool scale are still refused for every
  shape.
- D4. The error text changes. So do the bad-shape tables in `tests/test_character_lib.py` and
  `tests/test_location_lib.py`. The exact-keys parity test stays and gains the new names.

### 0.3 Controller calls (defaults are implemented; the user confirms)

- **CC1 [controller call]: accept the removed-id item `{"id", "scale", "removed": true}`.** Default: **accept** (V5).
- **CC2 [controller call]: no side effects on a rejected record.** Default: **validate the full record before any
  `mkdir` or `register_trigger`**, in both `character_dataset.create` and `location_dataset.create` (V6). Out of
  scope: `location_dataset._regenerate`'s delete-before-validate ordering (Section 6, R4).
- **CC3 [controller call]: tests.** Default: three kinds of test. A round trip of `qwen_settings` output for all four
  shapes through `validate_character` and `validate_location`. Negative tables for each shape. End-to-end creates
  through `bin/character` (in process) and `location_dataset.create` with fake models (Section 5).

### 0.4 Success criteria

1. `bin/character create` with a seed image, `--qwen-model qwen2511-q4 --lora user-hf=0.8 --lora user-local=0.5`
   exits 0 and writes a `character.json` whose `edit.loras` equals `qwen_edit.settings(...)["loras"]` (CLV-T5).
2. The same holds for a photo location (CLV-T6).
3. Every `qwen_settings` item shape, including the removed one, passes `validate_character` and `validate_location`
   (CLV-T1, CLV-T3). Every one-key removal, unknown key, bad scale (0, negative, above 2, `True`, string, `None`, NaN)
   and empty or non-string string field is refused with the new exact text (CLV-T2, CLV-T4).
4. A create whose record is refused exits 2 with `Error: edit: ...`. It leaves no character or location directory
   and no `.triggers` line, so a retry with the same name succeeds with the same trigger (CLV-T7, CLV-T8).
5. The suite has no new failures beyond the machine baseline
   (`tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike`,
   `tests/test_story_engine.py::test_rst62_import_sets`), with `test_mut26` re-pinned (C3).

### 0.5 Must-have vs nice-to-have

- Must-have: V1 to V4 and V6, with tests CLV-T1 to CLV-T8, the edited tables and the re-pin.
- Default-on and reversible by the user: V5 (CC1).
- Not done (nice-to-have, deferred): a regex check of `revision`/`sha256` (the registry already enforces it, CL4), and
  reordering `location_dataset._regenerate` (R4).

### 0.6 Out of scope

- No change to `movie_ui_seedgen.py`, `qwen_edit.py`, `bin/character`, `bin/location`, `movie_ui_server.py`,
  `movie_ui_lib.py` or `static/movie-ui/*`.
- No change to the registry, the Seeds flow (`bin/seed-edit` records items in `run.json`, which has no strict
  validator) or `bin/ltx-movie` (its `args.seed_edit` comes from argv, not from records).
- No cleanup of orphans left by earlier failed creates. Section 7 L0 gives the user the manual step.
- No edit to older specs. `docs/superpowers/specs/2026-11-03-qwen-edit-models-design.md` and its plan quote the old
  text historically.

---

## 1. Background (verified at `71a6c26`)

**The validator.** Three constants and one shape check:

- `character_lib.py:237-239` defines `_EDIT_KEYS`, `_EDIT_MODEL_KEYS` and
  `_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])`.
- `_edit_problem` (`:364-384`) requires each item to satisfy `set(l) == _EDIT_LORA_KEYS` (`:373-379`).
- `validate_character` calls it at `:483-486`. `write_character` validates first (`:503-507`), and so does
  `load_character` (`:489-500`).
- `location_lib.py:65-67`, `:195-215` and `:314-317` are byte-identical copies.
- `tests/test_location_lib.py:487-489` pins the copies identical: `_code_of` of `_edit_problem`, and the four constant
  names.

**What is recorded.** `movie_ui_seedgen.settings_item` (`movie_ui_seedgen.py:453-461`, custom edit LoRAs spec CL10)
returns one of three item shapes, and `qwen_settings` (`:464-485`) adds a fourth for an id no longer in the registry
(`:475-477`):

| Shape | Keys | Values |
|---|---|---|
| built-in | `id`, `repo`, `file`, `scale` | strings; scale float |
| custom HF | `id`, `repo`, `revision`, `file`, `scale`, `trigger` | `trigger` is `None` or a string (registry rule `movie_ui_seedgen.py:356`) |
| custom local | `id`, `source` (`"local"`), `file`, `sha256`, `scale`, `trigger` | no `repo`, no `path` |
| removed | `id`, `scale`, `removed` (`True`) | |

`qwen_edit.settings` (`qwen_edit.py:431-432`) is `seedgen.qwen_settings`.

**Why it fails.** `character_dataset.create` writes `data["edit"] = qwen_edit.settings(edit_model, edit_loras)`
(`character_dataset.py:1438-1439`) and then calls `character_lib.write_character(data)` (`:1440`). For a custom item,
`set(l) != _EDIT_LORA_KEYS`, so the call raises. `location_dataset.create` writes the same items (`:922-924`), and so
does `_regenerate` (`:1006-1009`), so Locations have the same bug. The custom edit LoRAs spec's consumer inventory
(`docs/superpowers/specs/2026-11-17-custom-edit-loras-design.md:38-70`) left out `_edit_problem`/`_EDIT_LORA_KEYS`.
Its CL46 (`:433`) even assumes a `character.json` `edit` can name a custom id.

**The secondary defect (orphans).** The order inside `character_dataset.create`, under the library lock, is:

1. `os.makedirs` of `dataset/{stills,captions,videos}` and `logs` (`:1415-1418`).
2. `seed.png`, `seed_face.json` and `description.json` (`:1419-1428`).
3. `character_lib.register_trigger` (`:1429`; `.triggers` is append-only, `character_lib.py:550-554`).
4. `write_character` (`:1440`), outside any `try`.

`bin/character` dispatches without a `try` (`bin/character:144-146`). So the rejected record surfaces as a traceback.
It also leaves a directory without `character.json` and a burned trigger, and a retry fails at `:1270-1273`
(`character %s already exists`). `location_dataset.create` follows the same order: `makedirs` and photo copies
(`:910-914`), `register_trigger` (`:915`), then `write_location` (`:924`) outside any `try`.

**Every other reader of `edit.loras` works with any item shape (no change needed).** They all reduce items to
`{"id", "scale"}` or pass the block through unchanged:

| Reader | File:line | What it reads |
|---|---|---|
| `qwen_edit.selection_of` | `qwen_edit.py:435-437` | `l["id"]`, `l["scale"]` only |
| character Qwen reference | `character_dataset.py:972` | `selection_of` |
| character edits | `character_dataset.py:1029` | `selection_of` |
| memory floor | `character_dataset.py:1105` | `edit["qwen_model"]["id"]` |
| character manifest | `character_dataset.py:1155`, `:1158` | `generator_text(*selection_of(...))`; copies `edit` verbatim (manifests have no strict validator) |
| character regenerate | `character_dataset.py:1323-1328`, `:1374-1376` | rebuilds `edit` from `cli_selection` (argv), never from the record |
| location child spec | `location_dataset.py:496`, `:502` | `selection_of` |
| location manifest | `location_dataset.py:625`, `:629` | as for characters |
| location regenerate | `location_dataset.py:950-955`, `:1006-1007` | rebuilds from `cli_selection` |
| registry run path | `qwen_edit.py:496-515`, `:532-551` | registry lookups by id; a removed id gives `REMOVED_MSG` (`movie_ui_seedgen.py:120`) |
| movie-ui page | `static/movie-ui/app.js:2727-2729`, `:2944-2946` | `e.qwen_model.id`, `l.id`, `l.scale` |
| movie-ui server | `movie_ui_server.py:1700`, `:2312` | `"edit" in record` only |

So the validator is the only code that assumes the 4-key shape. `qwen_edit.cli_selection` is never fed a record (it
takes argv), and no regenerate path reads `edit.loras` back into `qwen_settings`.

**CC1 premise check.** Deleting a LoRA from the registry does **not** rewrite existing records. A character created
with a custom LoRA keeps its custom HF or local item, and after V2 that item stays valid whatever CC1 decides. The
removed item is written only when `qwen_settings` sees an id that is not in the registry. In create and regenerate,
`check_lora_args` (`qwen_edit.py:390-417`) refuses unknown ids first. But in a seed-image create, the VLM `describe`
call (seconds to a minute, `character_dataset.py:1393-1402`) runs between that check (`:1328`) and
`qwen_edit.settings` (`:1439`). A LoRA removed in the Characters screen during that window produces a removed item.

---

## 2. Approaches considered

- **A. Validator accepts the recorded shapes (chosen, D1).** One function, copied identically to both libs. Every
  reader already works with these shapes, and the records keep the pin and trigger that identify the LoRA (the
  record is the audit trail CL10 designed).
- B. Normalize custom items to the 4-key shape before writing. This was rejected (D1). It loses `revision`, `sha256`
  and `trigger`, and the local item has no `repo` to put in.
- C. Validate only `id` and `scale`. This was rejected (D3). It would accept any junk key, while the validator's job
  is to keep strict schemas.
- D. Wrap `write_character` in `try`/rollback for the orphan. This was rejected for CC2: `.triggers` is append-only
  by design ("triggers are never reused"), so a registered trigger cannot be rolled back. Validating first needs no
  rollback.

---

## 3. Design (normative)

### 3.1 V1: the shape constants (both libs, identical)

In `character_lib.py`, replace line 239 with the block below. In `location_lib.py`, replace line 67 with the same
block. `_EDIT_LORA_KEYS` keeps its name and its value (the built-in shape).

```python
_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])
_EDIT_HF_LORA_KEYS = frozenset(["id", "repo", "revision", "file", "scale", "trigger"])
_EDIT_LOCAL_LORA_KEYS = frozenset(["id", "source", "file", "sha256", "scale", "trigger"])
_EDIT_REMOVED_LORA_KEYS = frozenset(["id", "scale", "removed"])
_EDIT_LORA_SHAPES = (_EDIT_LORA_KEYS, _EDIT_HF_LORA_KEYS, _EDIT_LOCAL_LORA_KEYS, _EDIT_REMOVED_LORA_KEYS)
```

### 3.2 V2: `_edit_lora_ok(item)` (both libs, identical, immediately before `_edit_problem`)

```python
def _edit_lora_ok(item):
    """True when item is one recorded LoRA of movie_ui_seedgen.qwen_settings: a built-in, a custom Hugging Face or a
    custom local LoRA (settings_item), or an id no longer in the registry (custom LoRA validator spec V2). Shape
    only: the registry is not consulted."""
    if not (isinstance(item, dict) and set(item) in _EDIT_LORA_SHAPES):
        return False
    if not (_is_number(item["scale"]) and 0 < item["scale"] <= 2):
        return False
    if item.get("source", "local") != "local" or item.get("removed", True) is not True:
        return False
    trigger = item.get("trigger")
    if trigger is not None and not (isinstance(trigger, str) and trigger):
        return False
    return all(isinstance(item[k], str) and item[k] for k in item if k not in ("scale", "removed", "trigger"))
```

The rules, in words:

- The key set is exactly one of the four shapes.
- `scale` is an int or float (not a bool) in (0, 2]. NaN fails the comparison.
- `source`, when present, is `"local"`.
- `removed`, when present, is `True` (the bool).
- `trigger`, when present, is `None` or a non-empty string.
- Every other value (`id`, `repo`, `revision`, `file`, `sha256`, `source`) is a non-empty string.

The function needs its docstring: `_code_of` in the parity test strips a docstring and fails on a function without
one.

### 3.3 V3: `_edit_problem`'s `loras` check (both libs, identical)

The `loras` block (`character_lib.py:373-379`, `location_lib.py:204-210`) becomes:

```python
    loras = edit["loras"]
    if not (isinstance(loras, list) and all(_edit_lora_ok(l) for l in loras)):
        return ("loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, "
                "scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); "
                "file, id, scale, sha256, source, trigger (a custom local file, source \"local\"); or id, removed, "
                "scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are "
                "non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r"
                % (loras,))
```

The full message (`LORAS_TEXT`, one line, `%r` = the `loras` value) is:

`loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); file, id, scale, sha256, source, trigger (a custom local file, source "local"); or id, removed, scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r`

`validate_character`/`validate_location` prefix it with `edit: `. Everything else in `_edit_problem` is unchanged:
its docstring, the `_EDIT_KEYS` check, the `qwen_model` check, `steps` and `scheduler`.

### 3.4 V4: parity

`tests/test_location_lib.py::test_qet15_the_optional_edit_key` compares `_code_of` of **both** `_edit_lora_ok` and
`_edit_problem` across the two files. It compares the eight names `_OPTIONAL_KEYS`, `_EDIT_KEYS`, `_EDIT_MODEL_KEYS`,
`_EDIT_LORA_KEYS`, `_EDIT_HF_LORA_KEYS`, `_EDIT_LOCAL_LORA_KEYS`, `_EDIT_REMOVED_LORA_KEYS` and `_EDIT_LORA_SHAPES` by
value. No import is added to either lib. `test_dk3` and `test_s20` pin `character_lib`'s import set
`{collections, datetime, json, os, re, uuid}`.

### 3.5 V5: the removed item (CC1, default accept)

`_EDIT_REMOVED_LORA_KEYS` is in `_EDIT_LORA_SHAPES`, so `{"id": <non-empty str>, "scale": <(0, 2]>, "removed": True}`
validates.

- Trade-off, accept. The validator's domain equals `qwen_settings`'s range, which gives one invariant to test: every
  `qwen_settings` output validates. A record created during the window in Section 1 (CC1 premise check) is written.
  Its build then fails at `install_problem` with `LoRA <id> is unavailable: <REMOVED_MSG>` (exit 1, a clear message,
  and the record stays loadable for `show`, the movie-ui and regenerate with another pick).
- Trade-off, reject. In that window the create exits 2 with the schema error. After V6 nothing is left behind, so the
  user retries without the removed LoRA. This is equally safe, but the validator would then no longer match
  `qwen_settings`.
- If the user rejects CC1, make these changes and nothing else:
  - Drop `_EDIT_REMOVED_LORA_KEYS` from `_EDIT_LORA_SHAPES` (and delete the constant and its parity name).
  - Remove `item.get("removed", True) is not True or` from V2. The `all(...)` then excludes `("scale", "trigger")`.
  - The message loses `; or id, removed, scale (a LoRA no longer in the registry, removed true)`, and `or ` moves
    before `file, id, scale, sha256`.
  - CLV-T1 and CLV-T3 move the removed item into the negative tables.

### 3.6 V6: validate before any side effect (CC2)

**`character_dataset.create`.** After the trigger is chosen (`:1410-1413`) and before the first `os.makedirs`
(`:1415`), build the record exactly as today and validate it. The `data = {...}` literal and its `edit` assignment
(`:1430-1439`) move up unchanged:

```python
        data = {"schema_version": character_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                ...unchanged...
                "stills_skip_reason": None}
        if seed_path is not None or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        try:
            # Validated before anything is written: a refused record leaves no directory and no registered
            # trigger (custom LoRA validator spec V6).
            character_lib.validate_character(data)
        except character_lib.CharacterError as e:
            return _error(e)
```

The tail becomes `character_lib.register_trigger(trigger, name)` followed directly by
`character_lib.write_character(data)`. Nothing else moves. `write_character` still validates (cheap, unchanged).
A refused record prints `Error: edit: <LORAS_TEXT % loras>` (or any other `validate_character` reason) and returns
2. That is today's exit code for every refusal under the lock. The lock is held (`:1352-1356`), so nobody can create the
directory between the check and the `mkdir`.

**`location_dataset.create`.** The same change: move the `data = {...}` literal and its `edit` assignment
(`:916-923`) before `subs = [...]` (`:910`), followed by:

```python
        try:
            # Validated before anything is written: a refused record leaves no directory and no registered
            # trigger (custom LoRA validator spec V6).
            location_lib.validate_location(data)
        except location_lib.LocationError as e:
            return _error(e)
```

The tail becomes `location_lib.register_trigger(trigger, name)` followed directly by
`location_lib.write_location(data)`. `validate_location` reads no files ("File existence is not checked here",
`location_lib.py:219-220`), so validating before the photo copies exist is correct. The same is true of
`validate_character` (`character_lib.py:388-389`).

**Why this is the smallest correct mechanism.** It adds one `try` and moves one existing block, it needs no rollback
(rollback is impossible for the append-only `.triggers`), and it covers every validation reason, not just `edit`.
Failures that are not validation failures (a full disk, an interrupt between `mkdir` and write) are not covered.
They are out of scope (R5).

**Regenerate paths.** `character_dataset`'s regenerate already wraps `write_character` in `try` before any
destructive step (`:1378-1382`). `location_dataset._regenerate` is out of scope (R4).

### 3.7 Exact messages

| When | stderr | Exit |
|---|---|---|
| a record's `edit.loras` holds an item outside V2 | `Error: edit: <LORAS_TEXT % (loras,)>` | 2 (create) |
| `load_character` / `load_location` of such a record | `invalid character.json for <name>: edit: <LORAS_TEXT % (loras,)>` / the location equivalent (wrapping unchanged) | per caller |

---

## 4. Files touched

| Commit | File | Change |
|---|---|---|
| C1 | `character_lib.py` | V1, V2, V3 |
| C1 | `location_lib.py` | V1, V2, V3 (identical) |
| C1 | `tests/test_character_lib.py` | shared CLV fixtures, `_bad_edits` text, CLV-T1, CLV-T2 |
| C1 | `tests/test_location_lib.py` | `_bad_edits` text, parity (V4), CLV-T3, CLV-T4 |
| C1 | `tests/test_character_tool.py` | CLV-T5 |
| C1 | `tests/test_location_dataset.py` | CLV-T6 |
| C2 | `character_dataset.py` | V6 |
| C2 | `location_dataset.py` | V6 |
| C2 | `tests/test_character_tool.py` | CLV-T7 |
| C2 | `tests/test_location_dataset.py` | CLV-T8 |
| C3 | `tests/test_movie_ui_builder.py` | `test_mut26` `BASELINE` re-pin (test-only) |

`PIPELINE_FILES` (`tests/test_movie_ui_builder.py:227-232`, 23 paths) includes `character_lib.py` (C1) and
`character_dataset.py` (C2). `location_lib.py` and `location_dataset.py` are not members.

---

## 5. Acceptance criteria and tests

The shared fixtures live in `tests/test_character_lib.py` and are imported by the other three files (the
cross-test import pattern of `tests/test_character_tool.py:26`). No test file is added. The fixtures are:

- `LORAS_TEXT`, the V3 message.
- `CLV_USER_LORAS`, two valid registry entries, both family `qwen2511`:
  - `user-hf`: the Anything-to-Real repo pinned at `e8f98cb5...`, with trigger
    `transform the image to realistic photograph`.
  - `user-local`: `/fixtures/real.safetensors`, `sha256` `"ab" * 32`, trigger `None`.
- `CLV_SELECTION`: `user-hf` 0.8, `user-local` 0.5 and `user-gone` 1.0.
- `CLV_CUSTOM`: the first two items of `CLV_SELECTION`.
- `CLV_ITEMS`: the expected three items.
- `clv_write_registry()`, which writes the registry to `$SEED_EDIT_USER_LORAS`.
- `clv_bad_items()`.

| Test | File | Asserts |
|---|---|---|
| CLV-T1 `test_clv_t1_every_recorded_lora_item_validates` | `test_character_lib.py` | `seedgen.qwen_settings("qwen2511-q4", CLV_SELECTION)["loras"] == CLV_ITEMS`. That block validates, writes and loads unchanged on a seed-image and a descriptor character. A mixed list (EDIT's built-in, the three CLV items, an HF item with `trigger` `None` and scale 2, a local item with int scale 1, a built-in with scale 0.01) validates. |
| CLV-T2 `test_clv_t2_other_lora_items_are_refused` | `test_character_lib.py` | For every `clv_bad_items()` entry appended to EDIT's loras, and for `loras` = a dict or `None`, `validate_character` raises exactly `"edit: " + LORAS_TEXT % (loras,)`. |
| CLV-T3 `test_clv_t3_every_recorded_lora_item_validates` | `test_location_lib.py` | CLV-T1 for `validate_location` on a text location (`lt.harbour`) and a photo location (`lt.mill(..., source="photos")`). |
| CLV-T4 `test_clv_t4_other_lora_items_are_refused` | `test_location_lib.py` | CLV-T2 for `validate_location`. |
| CLV-T5 `test_clv_t5_a_seed_create_with_custom_edit_loras` | `test_character_tool.py` | `tool.main` (`bin/character create kyra --seed-image ... --no-review --qwen-model qwen2511-q4 --lora user-hf=0.8 --lora user-local=0.5`) returns 0. The child spec's `edit` is `{"qwen_model": "qwen2511-q4", "loras": CLV_CUSTOM}`. The `character.json` `edit` equals `qwen_edit.settings("qwen2511-q4", CLV_CUSTOM)` and its loras equal `CLV_ITEMS[:2]`, read back both through `load_character` and as raw JSON. The `edit model:` line is printed. |
| CLV-T6 `test_clv_t6_a_photo_location_with_custom_edit_loras` | `test_location_dataset.py` | `ld.create` of photo location `old-mill` (2 photos, `qwen2511-q4`, the same two `--lora`) returns 0. The child spec's `edit` matches. `location.json` and `manifest.json` `edit` equal `qwen_edit.settings(...)`, with loras `CLV_ITEMS[:2]`. |
| CLV-T7 `test_clv_t7_a_refused_character_record_leaves_nothing_behind` | `test_character_tool.py` | With `qwen_edit.settings` patched to add `"bogus": 1` to every item, a default seed create returns 2. The last stderr line is `Error: edit: ` + `LORAS_TEXT % (bad,)`. `<lib>/kyra` and `<lib>/.triggers` do not exist. With the real `settings` restored, the same create returns 0, with trigger `kyrawmn` and `.triggers` exactly `kyrawmn kyra\n`. |
| CLV-T8 `test_clv_t8_a_refused_location_record_leaves_nothing_behind` | `test_location_dataset.py` | CLV-T7 for a photo location `old-mill`. After the retry, `.triggers` is exactly `<trigger> old-mill\n`. |

**Existing tests edited (only these):**

- `_bad_edits` in `tests/test_character_lib.py` and `tests/test_location_lib.py`: the local `loras_text` becomes
  `LORAS_TEXT`. Its cases (`[{"id": "uncensored"}]`, scale 0, scale 2.5) stay. This affects `test_qet23`,
  `test_qclt16`, `test_qet15` and `test_qclt6`.
- `test_qet15`'s parity lines (V4).
- `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` `BASELINE` (C3).

**Pins that must stay green, not edited:**

- `tests/test_dialogue.py::test_dk3_import_sets_are_unchanged` and
  `tests/test_shots_mode.py::test_s20_character_lib_imports` (no new import in `character_lib.py`).
- `tests/test_character_dataset.py::test_d37_no_heavy_top_level_imports`.
- `tests/test_location_lib.py::test_ll1_every_new_and_changed_file_compiles` (both Pythons; nothing here needs 3.10).
- `tests/test_movie_ui_builder.py::test_mut25_*`.
- `test_qet20` to `test_qet22` and `test_qet13` (built-in records unchanged).
- `tests/test_seed_lora_registry.py` (`qwen_settings` unchanged).

There is no CLI help, help fixture or docstring pin involved: `_code_of` strips docstrings, and neither CLI's
`--help` changes.

**Done means:**

- CLV-T1 to CLV-T8 pass.
- The full suite's failures are a subset of the baseline list recorded in the plan's Task 0 (expected:
  `test_d2_copied_literals_match_the_spike` and `test_rst62_import_sets`; disk, memory and load flakes are rerun
  three times and reported, not fixed).
- `test_mut26` is green at C3.
- A secret scan of the code commits is empty.
- An Opus review of C1 to C3 finds no blocking issue.

---

## 6. Risks

- **R1. A record can name a LoRA that no longer runs** (removed, re-pinned or a changed local file). This is by
  design. The run path refuses with `REMOVED_MSG` or M-LOCAL-CHANGED (`qwen_edit.install_problem`), and the record
  stays loadable.
- **R2. Older checkouts refuse the new records.** A branch without this fix cannot `load_character` a character
  created with a custom LoRA. This is the same precedent as the Qwen engine spec's Q6. Merge order (Section 8) keeps
  `qwen-agent-redteam` consistent.
- **R3. Drift.** If `settings_item` gains a key, the validator refuses again. That was exactly the missing guard.
  CLV-T1 pins `qwen_settings` output to `CLV_ITEMS` and validates it, so a change to `settings_item` fails CLV-T1 in
  the same PR.
- **R4. `location_dataset._regenerate` deletes a trained location's `lora/`, `tests/` and `train/`
  (`:999-1001`, with `--force`) before `write_location` validates (`:1009`, no `try`).** This is pre-existing and,
  after V2, not reachable with valid inputs: `edit` comes from `qwen_settings`, the description from
  `_description_arg`, and the rest from the loaded (validated) record. Reordering a destructive block deserves its
  own tests, so it is out of scope. It is recorded as a follow-up.
- **R5. Non-validation failures between `mkdir` and write still orphan** (disk full, SIGTERM). This is pre-existing
  and out of scope.
- **R6. The `test_mut26` `BASELINE` collides with sibling branches** (Section 8).
- **R7. Cross-test imports.** `tests/test_location_lib.py` loads `character_lib.py` by path under an alias
  (`:33-34`). Importing `test_character_lib` also imports `character_lib` normally. The shared CLV fixtures are plain
  data and functions, and no exception class crosses, so the class-identity caveat of
  `tests/test_character_lib.py:23-27` does not apply.

---

## 7. Live checks (the user runs these; the assistant never accesses macstudio)

- **L0 (precondition).** An earlier failed create left `<character library>/<name>/` without `character.json`, and a
  `<trigger> <name>` line in `<character library>/.triggers`. The same can apply to a location.
  - Delete that directory before retrying the same name.
  - The trigger line stays: triggers are never reused, so the new create gets `<trigger>2`. If the user wants the
    original trigger back, they remove that one line from `.triggers` by hand.
- **L1.** In the Characters modal, create a character from a seed image with Qwen-Image-Edit-2511 q4 and the custom
  LoRA (with its trigger) selected. Expect: the create runs (no traceback). `bin/character show <name>` prints an
  `edit.loras` item with `revision` and `trigger` (HF) or `source: "local"`, `sha256` and `trigger` (local).
- **L2.** Regenerate that character with the same pick. Expect: `seed: N -> N+1` and a rebuilt dataset. The step log's
  `mflux_spec.json` prompts start with the trigger (CL28).
- **L3.** Create a photo location with the same custom LoRA. Expect: success, and `location.json` `edit.loras` holds
  the custom item.
- **L4.** Remove the custom LoRA in the registry screen. Expect: the character from L1 still opens in the Characters
  modal and `bin/character show` still works. Regenerate with the stale pick is blocked by the picker's reason, or by
  `--lora: unknown LoRA <id>; known: ...` from the CLI.

---

## 8. Commit order and merge order

- **C1** `fix: character and location records accept the custom edit LoRA items qwen_settings records`. Touches
  `character_lib.py` (a member), so `test_mut26` fails at C1 by design.
- **C2** `fix: character and location creates validate the record before writing anything`. Touches
  `character_dataset.py` (a member).
- **C3** `test: re-pin test_mut26 to the custom LoRA validator fix`. Test-only. `BASELINE` becomes the full sha of
  C2, the last commit touching a `PIPELINE_FILES` member. The comment chain gains
  `then to <C2 sha> (custom LoRA validator)`.
- Each commit message ends with `-m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"`. Never amend, rebase
  or squash C1 or C2 once C3 exists. A later review fix touching a member gets its own re-pin commit right after it.
- **Merge order across the three branches that re-pin `test_mut26`:**
  1. `critic-zimage-contact`.
  2. This branch.
  3. `ref-images-seeds-chars`.

  Every branch that merges after another one has merged must first merge the updated `qwen-agent-redteam` into
  itself. It then adds a test-only re-pin whose `BASELINE` is that merge commit (`git rev-parse HEAD` right after the
  merge; `test_mut26` diffs trees, so the merge commit is correct even where `git log -1 -- <files>` would pick a
  parent). This fix is small, so if the order changes, whichever of the three merges later does the re-pin. PRs merge
  with a merge commit, never squash or rebase, so the pinned sha survives.

---

## 9. Left to the implementer

Nothing that changes behaviour. The plan gives every Edit's exact old and new text. Only the orientation line numbers
can drift, and every Edit is located by text.

## 10. Open questions (user only)

1. CC1: accept the removed-id item (default) or refuse it? Section 3.5 states the trade-off and the exact alternative.
2. L0: does the user want the burned trigger line for the earlier failed name removed by hand (to keep the original
   trigger), or is `<trigger>2` acceptable?
