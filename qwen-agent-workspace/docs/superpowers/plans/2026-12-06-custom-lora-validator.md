# Custom Edit LoRAs in Character and Location Records Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Creating a character or a location with a custom (user-added) Qwen edit LoRA currently fails with
`CharacterError: edit: loras must be a list of objects with exactly the keys file, id, repo ...` (or the
`LocationError` equivalent). After this plan it succeeds, and the record keeps the item exactly as
`movie_ui_seedgen.qwen_settings` produced it. A record that is refused for any reason leaves no directory and no
registered trigger behind. Nothing else is loosened.

**Architecture:**
- Validator. `character_lib.py` and `location_lib.py` each gain four shape constants and one predicate,
  `_edit_lora_ok(item)`, in byte-identical copies. `_edit_problem`'s `loras` check calls the predicate and returns a
  new exact message. The predicate accepts the four item shapes `qwen_settings` records: built-in, custom Hugging
  Face, custom local and removed id. The existing parity test (`test_qet15`) compares both functions and all eight
  names across the two files.
- Creates. `character_dataset.create` and `location_dataset.create` build the record, then validate it before any
  `mkdir`, file copy or `register_trigger`. A refused record exits 2 with `Error: <reason>`. `.triggers` is
  append-only, so validating first is the only way to avoid burning a trigger.
- Readers. No reader of `edit.loras` changes (spec Section 1 inventory): they all reduce items to `{"id", "scale"}`.

**Tech Stack:** Python (every added line compiles on `/usr/bin/python3` 3.9.6), stdlib, pytest. No new module, no new
import in either lib, no new file.

**Spec:** `qwen-agent-workspace/docs/superpowers/specs/2026-12-06-custom-lora-validator-design.md`, commit `c7a52c0` on
branch `custom-lora-validator` (base `origin/qwen-agent-redteam` `71a6c26`). The spec's three controller calls use
their defaults until the user says otherwise:
- CC1: accept the removed-id item.
- CC2: validate before side effects in both creates. `location_dataset._regenerate` is out of scope.
- CC3: the CLV-T1 to CLV-T8 tests.

If the user rejects CC1, the controller amends this plan as spec Section 3.5 says before Task 1 starts. The executor
never decides that.

**Planning replay (done while writing this plan).** Every Edit block below was applied from this plan's own source,
task by task, to a copy of the workspace at `71a6c26`: `$S/clv-replay/qwen-agent-workspace`, which is not a git
checkout, so `test_mut26` skips there. Each old text was required to occur exactly once. The red and green runs of
Tasks 1 and 2 were executed there, and their Expected lines are the measured results. The full suite and Task 3 were
not run in the replay (they need the git checkout). Their Expected lines are derived.

---

## Global Constraints

Exact values from the spec (section in brackets). Every task's requirements include this section.

**The four recorded item shapes** [3.1, 3.2]
- Built-in: `{id, repo, file, scale}`.
- Custom Hugging Face: `{id, repo, revision, file, scale, trigger}`.
- Custom local: `{id, source, file, sha256, scale, trigger}`, with `source == "local"` and no `repo`.
- Removed: `{id, scale, removed}`, with `removed is True`.
- Value rules for every shape:
  - `scale` is an int or float (not a bool) in (0, 2].
  - `trigger` is `None` or a non-empty string.
  - Every other value is a non-empty string.
- Anything else is refused, including:
  - a one-key removal, an extra key, or a mix such as HF keys plus `source`;
  - scale `0`, `-1`, `2.5`, `True`, `"1"`, `None` or NaN;
  - an empty or non-string `id`, `repo`, `revision`, `file` or `sha256`;
  - `source` `"hf"` or `""`;
  - `removed` `False`, `1` or `"true"`;
  - `trigger` `""` or `7`;
  - a `loras` value that is not a list.

**The message** [3.3] (byte-exact; `validate_*` prefixes `edit: `):
`loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); file, id, scale, sha256, source, trigger (a custom local file, source "local"); or id, removed, scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r`

**Parity** [3.4] `_edit_lora_ok` and `_edit_problem` are byte-identical in both libs, excluding docstrings, which are
also kept identical. The eight names `_OPTIONAL_KEYS`, `_EDIT_KEYS`, `_EDIT_MODEL_KEYS`, `_EDIT_LORA_KEYS`,
`_EDIT_HF_LORA_KEYS`, `_EDIT_LOCAL_LORA_KEYS`, `_EDIT_REMOVED_LORA_KEYS` and `_EDIT_LORA_SHAPES` are equal by value.
`character_lib.py`'s imports stay `{collections, datetime, json, os, re, uuid}` (`test_dk3`, `test_s20`).

**Creates** [3.6] A refused record prints `Error: <validate reason>` to stderr and returns 2. That happens before any
`os.makedirs`, `seed.png`/`seed_face.json`/`description.json` write, photo copy or `register_trigger`. The record
literal and its `edit` assignment move up unchanged. `register_trigger` stays immediately before `write_character` /
`write_location`. Regenerate paths are not touched.

**Commit order** [8; binding]
- **C1** (Task 1): `character_lib.py`, `location_lib.py` and four test files. `character_lib.py` is a
  `PIPELINE_FILES` member, so `tests/test_movie_ui_builder.py::test_mut26_pipeline_files_are_unchanged` fails at C1
  by design.
- **C2** (Task 2): `character_dataset.py`, `location_dataset.py` and two test files. `character_dataset.py` is a
  member, so `test_mut26` still fails.
- **C3** (Task 3): test-only. `test_mut26`'s `BASELINE` becomes C2's full sha, computed by a script that asserts it
  equals `git log -1 --format=%H -- <the 23 PIPELINE_FILES>` and `HEAD`.
- **The allowed failures at every step** are the lines of
  `$S/clv-baseline/full-base-failures.txt` (Task 0.2; expected
  `tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` and
  `tests/test_story_engine.py::test_rst62_import_sets`), plus `test_mut26` at C1 and C2 only. A failure in a file no
  task touches: rerun that file three times. Green every time means a disk, memory or load flake: report it, do not
  fix it. Red means stop and report.
- **The BASELINE rule.** Never amend, rebase or squash C1 or C2 once C3 exists. Any later commit that changes a
  `PIPELINE_FILES` member (review fixes included) is followed at once by its own test-only re-pin commit, made with
  Task 3 Step 3's script with `319224ec33d017e9e4ca9d9f431e9e2a2ba021e3` and `(Qwen stills cast warning)` replaced by
  the current `BASELINE` and its label.
- **Merge order** (spec 8; the controller does this, not the executor):
  1. `critic-zimage-contact`.
  2. This branch.
  3. `ref-images-seeds-chars`.

  A branch that merges after another one must first merge the updated `qwen-agent-redteam` into itself, then add a
  test-only re-pin whose `BASELINE` is that merge commit (`git rev-parse HEAD` right after the merge). Whichever of
  the three merges later re-pins. PRs merge with a merge commit, never squash or rebase.

**House rules**
- **Checkout.** `S` = `/private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad`.
  The git root is `$S/clv-wt`, `WS` = `$S/clv-wt/qwen-agent-workspace`, and the branch is `custom-lora-validator`.
  The worktree's git directory lives under `/Users/reubenpatterson/local_agent_harness`. Never touch that path
  directly: only `git` commands run from `$S/clv-wt` reach it. Nobody accesses macstudio. Shell variables do not
  persist between commands, and the shell is zsh, so every command block below starts with its own `cd` and spells
  every path out.
- **Git.**
  - Never `git stash`, `reset`, `checkout`, `switch`, `amend`, `rebase` or `push`.
  - Stage only the paths a task names, and check `git diff --cached --name-only` before committing. The listed paths
    carry the `qwen-agent-workspace/` prefix.
  - Each paragraph of a commit message is its own `-m`. The last `-m` is
    `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
  - The full suite leaves an untracked `agent/__pycache__/` outside `WS`. Never stage it.
- **Editing.**
  - Change tracked files only with the Edit tool. The one exception is Task 3 Step 3, whose sha is known only at run
    time.
  - Each Edit's old text is whole lines and occurs exactly once. If it does not match, stop and report.
  - Code blocks are copied byte for byte. They use four-backtick fences, and the closing fence is not part of the
    text.
- **Existing assertions.** No existing assertion is edited except these three:
  - `_bad_edits`'s `loras_text` in two files (Edits 1.2, 1.5).
  - `test_qet15`'s parity lines (Edit 1.6).
  - `BASELINE` (Task 3).

  If any other existing test newly fails, stop and report.

---

## Review Focus

These are the inputs most likely to bite. Each is pinned by a named test in the task that owns the code.

1. **A custom HF entry whose registry trigger is `null`.** The registry allows it (`movie_ui_seedgen.py:356`), and
   `settings_item` records `"trigger": None`. Accepted: CLV-T1 (`clv_good_items`) and the local item in
   `CLV_ITEMS`.
2. **NaN and bool scales.** `_is_number(True)` is False, and `0 < nan` is False. Both are refused: CLV-T2 and CLV-T4
   (`clv_bad_items`). `%r` of NaN prints `nan` on both sides of the equality.
3. **A mixed `loras` list** (a built-in followed by custom and removed items, the real shape of a qwen21 selection
   plus a custom LoRA). It validates as one list: CLV-T1 and CLV-T3.
4. **The retry after a refused create keeps the same trigger.** The orphan bug's user-visible symptom was
   `already exists` on retry. It is pinned by CLV-T7 (`kyrawmn`, `.triggers` exactly one line) and CLV-T8.
5. **`_code_of` needs a docstring.** It raises `ValueError` on a function without one. `_edit_lora_ok` has one in both
   libs, and `test_qet15` compares both functions.

---

## Task 0: pre-flight (controller; no code)

- [ ] **Step 0.1: Compressed snapshot outside the repo, and disk space.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad && tar -czf clv-snapshot-pre-c1.tgz clv-wt && ls -l clv-snapshot-pre-c1.tgz && tar -tzf clv-snapshot-pre-c1.tgz | grep -c 'qwen-agent-workspace/character_lib.py$' && git -C clv-wt log -1 --format=%s && git -C clv-wt status --short | wc -l && df -h /System/Volumes/Data | tail -1
```

Expected:
- The archive exists (a few MB).
- `1`.
- `docs: implementation plan for custom edit LoRAs in character and location records`.
- `0`.
- The free-space line. Below about 20 GiB free, expect the disk-reserve flakes.

- [ ] **Step 0.2: Record the baseline failures of the full suite.** This takes about 20 minutes. Let it finish before
  Task 1 Step 1 writes anything, because several tests read other test files while they run.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && mkdir -p ../../clv-baseline && python3 -m pytest -q -p no:cacheprovider 2>&1 | tee ../../clv-baseline/full-base.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../clv-baseline/full-base-failures.txt; tail -1 ../../clv-baseline/full-base.log; cat ../../clv-baseline/full-base-failures.txt
```

Expected: `2 failed, P passed, K skipped, ... in ...` (call the counts F, P and K), followed by exactly these lines:

```
FAILED tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike
FAILED tests/test_story_engine.py::test_rst62_import_sets
```

More lines (the disk-reserve tests in `tests/test_movie_ui_http.py`, `test_bt30`, memory or load flakes) are
acceptable. The file is the list. **This file is the allowed-failure list for every task.**

- [ ] **Step 0.3: Confirm the current pin.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -c "
import re, subprocess
text = open('tests/test_movie_ui_builder.py', encoding='utf-8').read()
start = text.index('PIPELINE_FILES = (')
files = re.findall(r'\"([^\"]+)\"', text[start:text.index(')', start)])
print(len(files), subprocess.run(['git', 'log', '-1', '--format=%H', '--'] + files, capture_output=True, text=True).stdout.strip())
print(re.search(r'BASELINE = \"([0-9a-f]{40})\"', text).group(1))"
```

Expected: `23 319224ec33d017e9e4ca9d9f431e9e2a2ba021e3`, then `319224ec33d017e9e4ca9d9f431e9e2a2ba021e3`. Anything
else means the base moved: stop and report.

---

### Task 1: the validator accepts the recorded shapes (commit C1; spec V1-V5; CLV-T1 to CLV-T6)

**Files:**
- Modify `qwen-agent-workspace/character_lib.py`: the constants (line 239), `_edit_lora_ok` (new, before
  `_edit_problem` at line 364) and the `loras` check (lines 373-379).
- Modify `qwen-agent-workspace/location_lib.py`: the same three changes (lines 67, 195 and 204-210), identical.
- Modify `qwen-agent-workspace/tests/test_character_lib.py`: one import, `_bad_edits`'s text, and the shared CLV
  fixtures plus CLV-T1 and CLV-T2 appended.
- Modify `qwen-agent-workspace/tests/test_location_lib.py`: imports, `_bad_edits`'s text, the parity lines, and
  CLV-T3 and CLV-T4 appended.
- Modify `qwen-agent-workspace/tests/test_character_tool.py`: one import, and CLV-T5 appended.
- Modify `qwen-agent-workspace/tests/test_location_dataset.py`: one import, and CLV-T6 appended.

**Interfaces:**
- Produces, in both libs:
  - `_EDIT_HF_LORA_KEYS`, `_EDIT_LOCAL_LORA_KEYS` and `_EDIT_REMOVED_LORA_KEYS` (frozensets).
  - `_EDIT_LORA_SHAPES` (a tuple of the four frozensets, built-in first).
  - `_edit_lora_ok(item) -> bool`.
  - `_edit_problem(edit) -> str | None`, unchanged except for the `loras` rule and its text.
- Produces, in `tests/test_character_lib.py` (imported by the other three test files):
  - `LORAS_TEXT` (str with one `%r`).
  - `CLV_SHA`, `CLV_TRIGGER` and `CLV_USER_LORAS` (two registry entries, family `qwen2511`).
  - `CLV_SELECTION` (`[{"id", "scale"}] * 3`) and `CLV_CUSTOM` (its first two items).
  - `CLV_ITEMS` (the three expected `qwen_settings` items).
  - `clv_write_registry() -> None`, `clv_good_items() -> list` and `clv_bad_items() -> list` (95 items).
- Consumes: `movie_ui_seedgen.qwen_settings` (unchanged); `$SEED_EDIT_USER_LORAS` (set per test by
  `tests/conftest.py::seed_lora_isolation`).

- [ ] **Step 1: Write the tests (Edits 1.1-1.11).**

**Edit 1.1** — `qwen-agent-workspace/tests/test_character_lib.py`

Old text (occurs exactly once):

````python
import character_lib  # noqa: E402
````

New text:

````python
import character_lib  # noqa: E402
import movie_ui_seedgen as seedgen  # noqa: E402
````

**Edit 1.2** — `qwen-agent-workspace/tests/test_character_lib.py`

Old text (occurs exactly once):

````python
    loras_text = ("loras must be a list of objects with exactly the keys file, id, repo (non-empty strings) and "
                  "scale (a number in (0, 2]), got %r")
````

New text:

````python
    loras_text = LORAS_TEXT
````

**Edit 1.3** — `qwen-agent-workspace/tests/test_character_lib.py`

Old text (occurs exactly once):

````python
        assert _raises(character_lib.validate_character, dict(descriptor, edit=bad)) == "edit: " + text, bad
    del descriptor["edit"]
    character_lib.validate_character(descriptor, name="kyra")
````

New text:

````python
        assert _raises(character_lib.validate_character, dict(descriptor, edit=bad)) == "edit: " + text, bad
    del descriptor["edit"]
    character_lib.validate_character(descriptor, name="kyra")


# --- CLV-T1, CLV-T2 (custom LoRA validator spec V1-V5): the recorded LoRA items of qwen_settings -------------
# The CLV fixtures are shared: tests/test_location_lib.py, tests/test_character_tool.py and
# tests/test_location_dataset.py import them.

LORAS_TEXT = ("loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, "
              "scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); "
              "file, id, scale, sha256, source, trigger (a custom local file, source \"local\"); or id, removed, "
              "scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are "
              "non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r")
CLV_SHA = "e8f98cb5f976c9431f2bef47bd1a97caa1ee4ce7"
CLV_TRIGGER = "transform the image to realistic photograph"
CLV_USER_LORAS = [
    {"id": "user-hf", "label": "Anything to Real Characters 2511", "family": "qwen2511", "source": "hf",
     "repo": "WarmBloodAban/Anything_to_Real_Characters_2511", "revision": CLV_SHA,
     "file": "AnythingtoRealCharacters2511_20.safetensors", "bytes": 354082336, "default_on": False,
     "default_scale": 1.0, "license": "apache-2.0", "steps": None, "scheduler": None, "trigger": CLV_TRIGGER,
     "user": True},
    {"id": "user-local", "label": "real.safetensors", "family": "qwen2511", "source": "local",
     "path": "/fixtures/real.safetensors", "file": "real.safetensors", "sha256": "ab" * 32, "bytes": 1024,
     "default_on": False, "default_scale": 1.0, "license": "not stated (local file)", "steps": None,
     "scheduler": None, "trigger": None, "user": True}]
CLV_SELECTION = [{"id": "user-hf", "scale": 0.8}, {"id": "user-local", "scale": 0.5},
                 {"id": "user-gone", "scale": 1.0}]
CLV_CUSTOM = CLV_SELECTION[:2]
CLV_ITEMS = [
    {"id": "user-hf", "repo": "WarmBloodAban/Anything_to_Real_Characters_2511", "revision": CLV_SHA,
     "file": "AnythingtoRealCharacters2511_20.safetensors", "scale": 0.8, "trigger": CLV_TRIGGER},
    {"id": "user-local", "source": "local", "file": "real.safetensors", "sha256": "ab" * 32, "scale": 0.5,
     "trigger": None},
    {"id": "user-gone", "scale": 1.0, "removed": True}]


def clv_write_registry():
    """Write CLV_USER_LORAS as this test's registry file ($SEED_EDIT_USER_LORAS, set per test by tests/conftest.py)."""
    path = os.environ["SEED_EDIT_USER_LORAS"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"schema": "seed-edit.user-loras.v1", "loras": CLV_USER_LORAS}, f)


def clv_good_items():
    """Spec V2's accepted items: EDIT's built-in item, CLV_ITEMS, and boundary values of each shape."""
    return EDIT["loras"] + CLV_ITEMS + [dict(CLV_ITEMS[0], trigger=None, scale=2), dict(CLV_ITEMS[1], scale=1),
                                        dict(EDIT["loras"][0], scale=0.01)]


def clv_bad_items():
    """Spec V2's refusals (95 items): for each recorded shape (EDIT's built-in item and CLV_ITEMS) an unknown key,
    every one-key removal, the bad scales and the bad values of its string fields; then the bad source, removed
    and trigger values, an HF item with a source key, and two items that are not objects."""
    out = []
    for item in EDIT["loras"] + CLV_ITEMS:
        out.append(dict(item, extra="x"))
        out += [dict((k, v) for k, v in item.items() if k != key) for key in item]
        out += [dict(item, scale=bad) for bad in (0, -1, 2.5, True, "1", None, float("nan"))]
        out += [dict(item, **{key: bad}) for key in item if key not in ("scale", "removed", "trigger", "source")
                for bad in ("", 7, None)]
    out += [dict(CLV_ITEMS[0], trigger=""), dict(CLV_ITEMS[0], trigger=7), dict(CLV_ITEMS[1], trigger=""),
            dict(CLV_ITEMS[1], source="hf"), dict(CLV_ITEMS[1], source=""), dict(CLV_ITEMS[2], removed=False),
            dict(CLV_ITEMS[2], removed=1), dict(CLV_ITEMS[2], removed="true"), dict(CLV_ITEMS[0], source="local"),
            "uncensored", ["user-hf", 0.8]]
    return out


def test_clv_t1_every_recorded_lora_item_validates(lib_dir):
    clv_write_registry()
    edit = seedgen.qwen_settings("qwen2511-q4", CLV_SELECTION)
    assert edit["loras"] == CLV_ITEMS
    for source in ({"type": "seed_image", "path": "/fixtures/seed.png"}, {"type": "descriptor"}):
        data = dict(make_character(lib_dir, status="untrained"), source=source, edit=edit)
        character_lib.validate_character(data, name="kyra")
        character_lib.write_character(data)
        assert character_lib.load_character("kyra")["edit"] == edit
        character_lib.validate_character(dict(data, edit=dict(EDIT, loras=clv_good_items())), name="kyra")


def test_clv_t2_other_lora_items_are_refused(lib_dir):
    data = make_character(lib_dir, status="untrained")
    cases = [EDIT["loras"] + [bad] for bad in clv_bad_items()] + [{"id": "uncensored"}, None]
    assert len(cases) == 97
    for loras in cases:
        assert _raises(character_lib.validate_character, dict(data, edit=dict(EDIT, loras=loras))) == (
            "edit: " + LORAS_TEXT % (loras,)), loras
````

**Edit 1.4** — `qwen-agent-workspace/tests/test_location_lib.py`

Old text (occurs exactly once):

````python
import story_engine_testutil as seu  # noqa: E402
````

New text:

````python
import story_engine_testutil as seu  # noqa: E402
import movie_ui_seedgen as seedgen  # noqa: E402
from test_character_lib import (CLV_ITEMS, CLV_SELECTION, LORAS_TEXT, clv_bad_items,  # noqa: E402
                                clv_good_items, clv_write_registry)
````

**Edit 1.5** — `qwen-agent-workspace/tests/test_location_lib.py`

Old text (occurs exactly once):

````python
    loras_text = ("loras must be a list of objects with exactly the keys file, id, repo (non-empty strings) and "
                  "scale (a number in (0, 2]), got %r")
````

New text:

````python
    loras_text = LORAS_TEXT
````

**Edit 1.6** — `qwen-agent-workspace/tests/test_location_lib.py`

Old text (occurs exactly once):

````python
    assert _code_of(sources[0], "_edit_problem") == _code_of(sources[1], "_edit_problem")
    for name in ("_OPTIONAL_KEYS", "_EDIT_KEYS", "_EDIT_MODEL_KEYS", "_EDIT_LORA_KEYS"):
        assert getattr(ll, name) == getattr(cl, name), name
````

New text:

````python
    for function in ("_edit_lora_ok", "_edit_problem"):
        assert _code_of(sources[0], function) == _code_of(sources[1], function), function
    for name in ("_OPTIONAL_KEYS", "_EDIT_KEYS", "_EDIT_MODEL_KEYS", "_EDIT_LORA_KEYS", "_EDIT_HF_LORA_KEYS",
                 "_EDIT_LOCAL_LORA_KEYS", "_EDIT_REMOVED_LORA_KEYS", "_EDIT_LORA_SHAPES"):
        assert getattr(ll, name) == getattr(cl, name), name
````

**Edit 1.7** — `qwen-agent-workspace/tests/test_location_lib.py`

Old text (occurs exactly once):

````python
        assert _raises(ll.validate_location, dict(data, edit=bad)) == "edit: " + text, bad
    del data["edit"]
    ll.validate_location(data, name="harbour-street")
````

New text:

````python
        assert _raises(ll.validate_location, dict(data, edit=bad)) == "edit: " + text, bad
    del data["edit"]
    ll.validate_location(data, name="harbour-street")


# --- CLV-T3, CLV-T4 (custom LoRA validator spec V1-V5): the recorded LoRA items in location.json -----------

def test_clv_t3_every_recorded_lora_item_validates(env):
    clv_write_registry()
    edit = seedgen.qwen_settings("qwen2511-q4", CLV_SELECTION)
    assert edit["loras"] == CLV_ITEMS
    for data, name in ((lt.harbour(env["locations"]), "harbour-street"),
                       (lt.mill(env["locations"], status="untrained", source="photos"), "old-mill")):
        data = dict(data, edit=edit)
        ll.validate_location(data, name=name)
        ll.write_location(data)
        assert ll.load_location(name)["edit"] == edit
        ll.validate_location(dict(data, edit=dict(EDIT, loras=clv_good_items())), name=name)


def test_clv_t4_other_lora_items_are_refused(env):
    data = lt.harbour(env["locations"])
    cases = [EDIT["loras"] + [bad] for bad in clv_bad_items()] + [{"id": "uncensored"}, None]
    assert len(cases) == 97
    for loras in cases:
        assert _raises(ll.validate_location, dict(data, edit=dict(EDIT, loras=loras))) == (
            "edit: " + LORAS_TEXT % (loras,)), loras
````

**Edit 1.8** — `qwen-agent-workspace/tests/test_character_tool.py`

Old text (occurs exactly once):

````python
from test_location_dataset import QWEN_FAILURE, _FakeRunJobs  # noqa: E402
````

New text:

````python
from test_location_dataset import QWEN_FAILURE, _FakeRunJobs  # noqa: E402
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, clv_write_registry  # noqa: E402
````

**Edit 1.9** — `qwen-agent-workspace/tests/test_character_tool.py`

Old text (occurs exactly once):

````python
    data = character_lib.load_character("ronin")
    assert (data["status"], data["dataset"]["kept"], data["dataset"]["reference"]) == ("dataset", 1, "char_01")
````

New text:

````python
    data = character_lib.load_character("ronin")
    assert (data["status"], data["dataset"]["kept"], data["dataset"]["reference"]) == ("dataset", 1, "char_01")


# --- CLV-T5, CLV-T7 (custom LoRA validator spec V1, V6): custom edit LoRAs in a character record -----------

def test_clv_t5_a_seed_create_with_custom_edit_loras(tmp_path, lib_dir, monkeypatch, capsys):
    clv_write_registry()
    fakes = _Fakes(monkeypatch, face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)
    assert tool.main(_kyra_seed_create(tmp_path, "--no-review", "--qwen-model", "qwen2511-q4",
                                       "--lora", "user-hf=0.8", "--lora", "user-local=0.5")) == 0
    assert fakes.child_specs[0][0]["edit"] == {"qwen_model": "qwen2511-q4", "loras": CLV_CUSTOM}
    data = character_lib.load_character("kyra")
    assert data["edit"] == qwen_edit.settings("qwen2511-q4", CLV_CUSTOM)
    assert data["edit"]["loras"] == CLV_ITEMS[:2]
    with open(os.path.join(lib_dir, "kyra", "character.json"), encoding="utf-8") as f:
        assert json.load(f)["edit"]["loras"] == CLV_ITEMS[:2]
    text = qwen_edit.generator_text("qwen2511-q4", CLV_CUSTOM)
    assert "edit model: %s" % text in capsys.readouterr().out.splitlines()
````

**Edit 1.10** — `qwen-agent-workspace/tests/test_location_dataset.py`

Old text (occurs exactly once):

````python
import story_engine_testutil as seu  # noqa: E402
````

New text:

````python
import story_engine_testutil as seu  # noqa: E402
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, clv_write_registry  # noqa: E402
````

**Edit 1.11** — `qwen-agent-workspace/tests/test_location_dataset.py`

Old text (occurs exactly once):

````python
    assert data["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [r["round"] for r in _manifest(env)["rounds"]] == [1]
````

New text:

````python
    assert data["edit"] == qwen_edit.settings("qwen21-q4", UNC)
    assert [r["round"] for r in _manifest(env)["rounds"]] == [1]


# --- CLV-T6, CLV-T8 (custom LoRA validator spec V1, V6): custom edit LoRAs in a location record ------------

def test_clv_t6_a_photo_location_with_custom_edit_loras(env, monkeypatch, tmp_path, capsys):
    clv_write_registry()
    fakes = _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=_photos(tmp_path, 2), description=lt.MILL_DESC,
                                  qwen_model="qwen2511-q4", lora=["user-hf=0.8", "user-local=0.5"])) == 0
    ((spec, step),) = fakes.child_specs
    assert (step, spec["edit"]) == ("edit", {"qwen_model": "qwen2511-q4", "loras": CLV_CUSTOM})
    data = _record(env, "old-mill")
    assert data["edit"] == qwen_edit.settings("qwen2511-q4", CLV_CUSTOM)
    assert data["edit"]["loras"] == CLV_ITEMS[:2]
    assert _manifest(env, "old-mill")["edit"] == data["edit"]
````


- [ ] **Step 2: Run the new and edited tests to see them fail.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_lib.py tests/test_location_lib.py 2>&1 | grep -E '^(FAILED|ERROR)|passed|failed' | sed 's/ - .*//'; python3 -m pytest -q -p no:cacheprovider tests/test_character_tool.py tests/test_location_dataset.py -k clv 2>&1 | grep -E '^(FAILED|ERROR)|passed|failed|^E  .*Error: edit' | cut -c1-120
```

Expected (measured in the replay):

```
FAILED tests/test_character_lib.py::test_qet23_the_optional_edit_key
FAILED tests/test_character_lib.py::test_qclt16_a_descriptor_character_records_its_qwen_engine
FAILED tests/test_character_lib.py::test_clv_t1_every_recorded_lora_item_validates
FAILED tests/test_character_lib.py::test_clv_t2_other_lora_items_are_refused
FAILED tests/test_location_lib.py::test_qet15_the_optional_edit_key
FAILED tests/test_location_lib.py::test_qclt6_a_text_location_records_its_qwen_engine
FAILED tests/test_location_lib.py::test_clv_t3_every_recorded_lora_item_validates
FAILED tests/test_location_lib.py::test_clv_t4_other_lora_items_are_refused
8 failed, 63 passed, 3 warnings in ...
E               character_lib.CharacterError: edit: loras must be a list of objects with exactly the keys file, id, repo
E               location_lib.LocationError: edit: loras must be a list of objects with exactly the keys file, id, repo (
FAILED tests/test_character_tool.py::test_clv_t5_a_seed_create_with_custom_edit_loras
FAILED tests/test_location_dataset.py::test_clv_t6_a_photo_location_with_custom_edit_loras
2 failed, 125 deselected, 2 warnings in ...
```

CLV-T5 reproduces the user's traceback exactly. Any other failure means an Edit went wrong: stop and report.

- [ ] **Step 3: Implement V1-V3 in both libs (Edits 1.12-1.17).** Edits 1.12-1.14 (`character_lib.py`) and
  1.15-1.17 (`location_lib.py`) carry identical text.

**Edit 1.12** — `qwen-agent-workspace/character_lib.py`

Old text (occurs exactly once):

````python
_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])
````

New text:

````python
_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])
_EDIT_HF_LORA_KEYS = frozenset(["id", "repo", "revision", "file", "scale", "trigger"])
_EDIT_LOCAL_LORA_KEYS = frozenset(["id", "source", "file", "sha256", "scale", "trigger"])
_EDIT_REMOVED_LORA_KEYS = frozenset(["id", "scale", "removed"])
_EDIT_LORA_SHAPES = (_EDIT_LORA_KEYS, _EDIT_HF_LORA_KEYS, _EDIT_LOCAL_LORA_KEYS, _EDIT_REMOVED_LORA_KEYS)
````

**Edit 1.13** — `qwen-agent-workspace/character_lib.py`

Old text (occurs exactly once):

````python
def _edit_problem(edit):
    """The problem of a recorded Qwen edit settings block (qwen edit models spec QE31), or None. Shape
    only: the registry is not consulted."""
````

New text:

````python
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


def _edit_problem(edit):
    """The problem of a recorded Qwen edit settings block (qwen edit models spec QE31), or None. Shape
    only: the registry is not consulted."""
````

**Edit 1.14** — `qwen-agent-workspace/character_lib.py`

Old text (occurs exactly once):

````python
    loras = edit["loras"]
    if not (isinstance(loras, list) and all(
            isinstance(l, dict) and set(l) == _EDIT_LORA_KEYS
            and all(isinstance(l[k], str) and l[k] for k in ("id", "repo", "file"))
            and _is_number(l["scale"]) and 0 < l["scale"] <= 2 for l in loras)):
        return ("loras must be a list of objects with exactly the keys file, id, repo (non-empty strings) and "
                "scale (a number in (0, 2]), got %r" % (loras,))
````

New text:

````python
    loras = edit["loras"]
    if not (isinstance(loras, list) and all(_edit_lora_ok(l) for l in loras)):
        return ("loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, "
                "scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); "
                "file, id, scale, sha256, source, trigger (a custom local file, source \"local\"); or id, removed, "
                "scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are "
                "non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r"
                % (loras,))
````

**Edit 1.15** — `qwen-agent-workspace/location_lib.py`

Old text (occurs exactly once):

````python
_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])
````

New text:

````python
_EDIT_LORA_KEYS = frozenset(["id", "repo", "file", "scale"])
_EDIT_HF_LORA_KEYS = frozenset(["id", "repo", "revision", "file", "scale", "trigger"])
_EDIT_LOCAL_LORA_KEYS = frozenset(["id", "source", "file", "sha256", "scale", "trigger"])
_EDIT_REMOVED_LORA_KEYS = frozenset(["id", "scale", "removed"])
_EDIT_LORA_SHAPES = (_EDIT_LORA_KEYS, _EDIT_HF_LORA_KEYS, _EDIT_LOCAL_LORA_KEYS, _EDIT_REMOVED_LORA_KEYS)
````

**Edit 1.16** — `qwen-agent-workspace/location_lib.py`

Old text (occurs exactly once):

````python
def _edit_problem(edit):
    """The problem of a recorded Qwen edit settings block (qwen edit models spec QE31), or None. Shape
    only: the registry is not consulted."""
````

New text:

````python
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


def _edit_problem(edit):
    """The problem of a recorded Qwen edit settings block (qwen edit models spec QE31), or None. Shape
    only: the registry is not consulted."""
````

**Edit 1.17** — `qwen-agent-workspace/location_lib.py`

Old text (occurs exactly once):

````python
    loras = edit["loras"]
    if not (isinstance(loras, list) and all(
            isinstance(l, dict) and set(l) == _EDIT_LORA_KEYS
            and all(isinstance(l[k], str) and l[k] for k in ("id", "repo", "file"))
            and _is_number(l["scale"]) and 0 < l["scale"] <= 2 for l in loras)):
        return ("loras must be a list of objects with exactly the keys file, id, repo (non-empty strings) and "
                "scale (a number in (0, 2]), got %r" % (loras,))
````

New text:

````python
    loras = edit["loras"]
    if not (isinstance(loras, list) and all(_edit_lora_ok(l) for l in loras)):
        return ("loras must be a list of recorded LoRA items, each an object with exactly the keys file, id, repo, "
                "scale (a built-in LoRA); file, id, repo, revision, scale, trigger (a custom Hugging Face LoRA); "
                "file, id, scale, sha256, source, trigger (a custom local file, source \"local\"); or id, removed, "
                "scale (a LoRA no longer in the registry, removed true); id, file, repo, revision and sha256 are "
                "non-empty strings, trigger is null or a non-empty string and scale is a number in (0, 2], got %r"
                % (loras,))
````


- [ ] **Step 4: Run the focused tests to see them pass.** The second command takes about 3 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_lib.py tests/test_location_lib.py 2>&1 | tail -1; python3 -m pytest -q -p no:cacheprovider tests/test_character_tool.py tests/test_location_dataset.py 2>&1 | tail -1
```

Expected: `71 passed, 3 warnings in ...` (49 + 2 and 18 + 2), then `127 passed, 2 warnings in ...` (60 + 1 and
65 + 1).

- [ ] **Step 5: The pins.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_dialogue.py::test_dk3_import_sets_are_unchanged tests/test_shots_mode.py::test_s20_character_lib_imports tests/test_location_lib.py::test_ll1_every_new_and_changed_file_compiles tests/test_character_dataset.py::test_d37_no_heavy_top_level_imports 2>&1 | tail -1; python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1
```

Expected: `5 passed, ... in ...` (`test_ll1` runs for two Pythons; `4 passed, 1 skipped` if `/usr/bin/python3` is
missing), then `1 failed, 11 deselected in ...`. `test_mut26` fails by design: `character_lib.py` changed.

- [ ] **Step 6: Commit C1.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && git add character_lib.py location_lib.py tests/test_character_lib.py tests/test_location_lib.py tests/test_character_tool.py tests/test_location_dataset.py && git diff --cached --name-only && git commit -q -m "fix: character and location records accept the custom edit LoRA items qwen_settings records" -m "character_lib._edit_problem and its location_lib copy required every edit.loras item to have exactly the keys id, repo, file and scale, so a create with a custom Hugging Face or local LoRA (settings_item, custom edit LoRAs spec CL10) raised CharacterError/LocationError. Both libs now accept exactly the four qwen_settings shapes (built-in, custom HF, custom local, removed id) through an identical _edit_lora_ok; everything else is still refused. Spec: docs/superpowers/specs/2026-12-06-custom-lora-validator-design.md V1-V5." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format='%h %s' && git status --short -- . | wc -l
```

Expected: the six paths (`qwen-agent-workspace/character_lib.py`, `qwen-agent-workspace/location_lib.py` and the four
test files), then the C1 line, then `0`.

---

### Task 2: no side effects on a refused record (commit C2; spec V6; CLV-T7, CLV-T8)

**Files:**
- Modify `qwen-agent-workspace/character_dataset.py` (`create`, lines 1412-1440): the record and its `edit` move up
  before the first `os.makedirs` and are validated there. The old block after `register_trigger` goes.
- Modify `qwen-agent-workspace/location_dataset.py` (`create`, lines 910-924): the same change.
- Modify `qwen-agent-workspace/tests/test_character_tool.py`: the import gains `LORAS_TEXT`, and CLV-T7 is appended.
- Modify `qwen-agent-workspace/tests/test_location_dataset.py`: the import gains `LORAS_TEXT`, and CLV-T8 is appended.

**Interfaces:**
- Produces: `character_dataset.create(args)` and `location_dataset.create(args)`, with the same signatures and exit
  codes. A record refused by `validate_character`/`validate_location` now returns 2 with `Error: <reason>` instead of
  raising, and leaves no `<lib>/<name>/` and no `.triggers` line.
- Consumes (Task 1): `LORAS_TEXT`; `character_lib.validate_character` and `location_lib.validate_location` (both
  read no files).

- [ ] **Step 1: Write the tests (Edits 2.1-2.4).**

**Edit 2.1** — `qwen-agent-workspace/tests/test_character_tool.py`

Old text (occurs exactly once):

````python
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, clv_write_registry  # noqa: E402
````

New text:

````python
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, LORAS_TEXT, clv_write_registry  # noqa: E402
````

**Edit 2.2** — `qwen-agent-workspace/tests/test_character_tool.py`

Old text (occurs exactly once):

````python
    text = qwen_edit.generator_text("qwen2511-q4", CLV_CUSTOM)
    assert "edit model: %s" % text in capsys.readouterr().out.splitlines()
````

New text:

````python
    text = qwen_edit.generator_text("qwen2511-q4", CLV_CUSTOM)
    assert "edit model: %s" % text in capsys.readouterr().out.splitlines()


def test_clv_t7_a_refused_character_record_leaves_nothing_behind(tmp_path, lib_dir, monkeypatch, capsys):
    real = qwen_edit.settings

    def bad_settings(model_id, loras):
        out = real(model_id, loras)
        out["loras"] = [dict(item, bogus=1) for item in out["loras"]]
        return out

    bad = bad_settings("qwen21-q4", UNC)["loras"]
    _Fakes(monkeypatch, face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)
    monkeypatch.setattr(qwen_edit, "settings", bad_settings)
    assert tool.main(_kyra_seed_create(tmp_path, "--no-review")) == 2
    assert capsys.readouterr().err.splitlines()[-1] == "Error: edit: " + LORAS_TEXT % (bad,)
    assert not os.path.exists(os.path.join(lib_dir, "kyra"))
    assert not os.path.exists(os.path.join(lib_dir, ".triggers"))
    monkeypatch.setattr(qwen_edit, "settings", real)
    _Fakes(monkeypatch, face=[350, 100, 650, 500], describe=KYRA_DESCRIBE, scores=[9] * 25)
    assert tool.main(_kyra_seed_create(tmp_path, "--no-review")) == 0
    assert character_lib.load_character("kyra")["trigger"] == "kyrawmn"
    with open(os.path.join(lib_dir, ".triggers")) as f:
        assert f.read() == "kyrawmn kyra\n"
````

**Edit 2.3** — `qwen-agent-workspace/tests/test_location_dataset.py`

Old text (occurs exactly once):

````python
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, clv_write_registry  # noqa: E402
````

New text:

````python
from test_character_lib import CLV_CUSTOM, CLV_ITEMS, LORAS_TEXT, clv_write_registry  # noqa: E402
````

**Edit 2.4** — `qwen-agent-workspace/tests/test_location_dataset.py`

Old text (occurs exactly once):

````python
    assert data["edit"]["loras"] == CLV_ITEMS[:2]
    assert _manifest(env, "old-mill")["edit"] == data["edit"]
````

New text:

````python
    assert data["edit"]["loras"] == CLV_ITEMS[:2]
    assert _manifest(env, "old-mill")["edit"] == data["edit"]


def test_clv_t8_a_refused_location_record_leaves_nothing_behind(env, monkeypatch, tmp_path, capsys):
    real = qwen_edit.settings

    def bad_settings(model_id, loras):
        out = real(model_id, loras)
        out["loras"] = [dict(item, bogus=1) for item in out["loras"]]
        return out

    bad = bad_settings("qwen21-q4", UNC)["loras"]
    photos = _photos(tmp_path, 2)
    _Fakes(monkeypatch)
    monkeypatch.setattr(qwen_edit, "settings", bad_settings)
    assert ld.create(_create_args(name="old-mill", photos=photos, description=lt.MILL_DESC)) == 2
    assert capsys.readouterr().err.splitlines()[-1] == "Error: edit: " + LORAS_TEXT % (bad,)
    assert not os.path.exists(os.path.join(env["locations"], "old-mill"))
    assert not os.path.exists(os.path.join(env["locations"], ".triggers"))
    monkeypatch.setattr(qwen_edit, "settings", real)
    _Fakes(monkeypatch)
    assert ld.create(_create_args(name="old-mill", photos=photos, description=lt.MILL_DESC)) == 0
    trigger = _record(env, "old-mill")["trigger"]
    with open(os.path.join(env["locations"], ".triggers")) as f:
        assert f.read() == "%s old-mill\n" % trigger
````


- [ ] **Step 2: Run them to see them fail.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_tool.py tests/test_location_dataset.py -k "clv_t7 or clv_t8" 2>&1 | grep -E '^(FAILED|ERROR)|passed|failed|^E  .*Error: edit' | cut -c1-120
```

Expected (measured in the replay): the refused record still raises out of `create`:

```
E               character_lib.CharacterError: edit: loras must be a list of recorded LoRA items, each an object with exa
E               location_lib.LocationError: edit: loras must be a list of recorded LoRA items, each an object with exact
FAILED tests/test_character_tool.py::test_clv_t7_a_refused_character_record_leaves_nothing_behind
FAILED tests/test_location_dataset.py::test_clv_t8_a_refused_location_record_leaves_nothing_behind
2 failed, 127 deselected, 2 warnings in ...
```

- [ ] **Step 3: Validate before any side effect (Edits 2.5-2.7).**

**Edit 2.5** — `qwen-agent-workspace/character_dataset.py`

Old text (occurs exactly once):

````python
        if args.trigger is not None and trigger == cls:
            return _error("trigger %s must not be a word of the phrase or the class noun" % trigger)

        for sub in ("stills", "captions", "videos"):
            os.makedirs(os.path.join(char_dir, "dataset", sub), exist_ok=True)
````

New text:

````python
        if args.trigger is not None and trigger == cls:
            return _error("trigger %s must not be a word of the phrase or the class noun" % trigger)
        data = {"schema_version": character_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                "class_noun": cls, "referring_phrase": phrase, "descriptor": descriptor,
                "seed": seed,
                "source": ({"type": "seed_image", "path": seed_path} if seed_path is not None
                           else {"type": "descriptor"}),
                "strength": None, "status": "dataset", "created_at": character_lib.utc_now(),
                "dataset": None, "loras": {"video": None, "stills": None},
                "stills_skip_reason": None}
        if seed_path is not None or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        try:
            # Validated before anything is written: a refused record leaves no directory and no registered
            # trigger (custom LoRA validator spec V6).
            character_lib.validate_character(data)
        except character_lib.CharacterError as e:
            return _error(e)

        for sub in ("stills", "captions", "videos"):
            os.makedirs(os.path.join(char_dir, "dataset", sub), exist_ok=True)
````

**Edit 2.6** — `qwen-agent-workspace/character_dataset.py`

Old text (occurs exactly once):

````python
        character_lib.register_trigger(trigger, name)
        data = {"schema_version": character_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                "class_noun": cls, "referring_phrase": phrase, "descriptor": descriptor,
                "seed": seed,
                "source": ({"type": "seed_image", "path": seed_path} if seed_path is not None
                           else {"type": "descriptor"}),
                "strength": None, "status": "dataset", "created_at": character_lib.utc_now(),
                "dataset": None, "loras": {"video": None, "stills": None},
                "stills_skip_reason": None}
        if seed_path is not None or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        character_lib.write_character(data)
````

New text:

````python
        character_lib.register_trigger(trigger, name)
        character_lib.write_character(data)
````

**Edit 2.7** — `qwen-agent-workspace/location_dataset.py`

Old text (occurs exactly once):

````python
        subs = ["stills", "captions", "videos", "logs"] + (["photos"] if photos else [])
        for sub in subs:
            os.makedirs(os.path.join(loc_dir, sub), exist_ok=True)
        for k, (_path, img, _sha) in enumerate(photos, start=1):
            img.save(photo_copy_path(loc_dir, k), format="PNG")
        location_lib.register_trigger(trigger, name)
        data = {"schema_version": location_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                "description": description, "source": "photos" if photos else "text",
                "photos": [{"path": path, "sha256": sha} for path, _img, sha in photos],
                "seed": seed, "status": "dataset", "created_at": location_lib.utc_now(),
                "trained_at": None, "dataset": None, "loras": {"video": None, "stills": None},
                "stills_skip_reason": None, "strength": None}
        if photos or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        location_lib.write_location(data)
````

New text:

````python
        data = {"schema_version": location_lib.SCHEMA_VERSION, "name": name, "trigger": trigger,
                "description": description, "source": "photos" if photos else "text",
                "photos": [{"path": path, "sha256": sha} for path, _img, sha in photos],
                "seed": seed, "status": "dataset", "created_at": location_lib.utc_now(),
                "trained_at": None, "dataset": None, "loras": {"video": None, "stills": None},
                "stills_skip_reason": None, "strength": None}
        if photos or qwen_text:
            data["edit"] = qwen_edit.settings(edit_model, edit_loras)
        try:
            # Validated before anything is written: a refused record leaves no directory and no registered
            # trigger (custom LoRA validator spec V6).
            location_lib.validate_location(data)
        except location_lib.LocationError as e:
            return _error(e)
        subs = ["stills", "captions", "videos", "logs"] + (["photos"] if photos else [])
        for sub in subs:
            os.makedirs(os.path.join(loc_dir, sub), exist_ok=True)
        for k, (_path, img, _sha) in enumerate(photos, start=1):
            img.save(photo_copy_path(loc_dir, k), format="PNG")
        location_lib.register_trigger(trigger, name)
        location_lib.write_location(data)
````


- [ ] **Step 4: Run the focused tests to see them pass.** About 3 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_character_tool.py tests/test_location_dataset.py 2>&1 | tail -1; python3 -m pytest -q -p no:cacheprovider tests/test_character_dataset.py tests/test_location_tool.py tests/test_character_lib.py tests/test_location_lib.py 2>&1 | grep -E '^(FAILED|ERROR)|passed|failed' | sed 's/ - .*//'
```

Expected: `129 passed, 2 warnings in ...`, then
`FAILED tests/test_character_dataset.py::test_d2_copied_literals_match_the_spike` (baseline) and
`1 failed, 139 passed, ... in ...` (54 + 15 + 51 + 20 = 140 tests).

- [ ] **Step 5: Commit C2.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && git add character_dataset.py location_dataset.py tests/test_character_tool.py tests/test_location_dataset.py && git diff --cached --name-only && git commit -q -m "fix: character and location creates validate the record before writing anything" -m "bin/character create and bin/location create made the directories, copied the seed or photos and registered the trigger before write_character/write_location validated the record, outside any try, so a refused record crashed with a traceback, left an orphaned directory and burned the trigger in the append-only .triggers, and a retry failed with 'already exists'. Both creates now build and validate the record first and exit 2 with Error: <reason>. Spec: docs/superpowers/specs/2026-12-06-custom-lora-validator-design.md V6." -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format='%h %s' && git status --short -- . | wc -l
```

Expected: the four paths, then the C2 line, then `0`. `test_mut26` still fails. C3 comes next, with no commit in
between.

---

### Task 3: re-pin `test_mut26` to C2 (commit C3, test-only; spec 8)

**Files:**
- Modify `qwen-agent-workspace/tests/test_movie_ui_builder.py`: `test_mut26`'s comment chain and `BASELINE`
  (`    BASELINE = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"`).
- Nothing else.

**Interfaces:**
- Consumes (Task 2): the C2 commit, the last commit touching any `PIPELINE_FILES` member.
- Produces: `BASELINE = "<C2 full sha>"`. From here on `test_mut26` is green. A later commit that changes a member
  needs its own re-pin right after it (Global Constraints).

- [ ] **Step 1: Check that `HEAD` is C2 and that C2 is the last commit touching a member.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && git log -1 --format='%H %s' && git status --short -- . | wc -l && python3 -c "
import re, subprocess
text = open('tests/test_movie_ui_builder.py', encoding='utf-8').read()
start = text.index('PIPELINE_FILES = (')
files = re.findall(r'\"([^\"]+)\"', text[start:text.index(')', start)])
print(len(files), subprocess.run(['git', 'log', '-1', '--format=%H', '--'] + files, capture_output=True, text=True).stdout.strip())"
```

Expected: `<C2 sha> fix: character and location creates validate the record before writing anything`, then `0`, then
`23 <the same C2 sha>`. Anything else: stop.

- [ ] **Step 2: See `test_mut26` fail.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py -k mut26 2>&1 | tail -1`

Expected: `1 failed, 11 deselected in ...`.

- [ ] **Step 3: Write C2's sha into the pin.** The sha is known only now, so this step runs a script instead of the
  Edit tool. The script reads `PIPELINE_FILES` and takes `git log -1 --format=%H -- <those 23 paths>`, which must
  equal `HEAD`. It replaces exactly two texts, each of which must occur once:
  - The line `    BASELINE = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"` becomes `    BASELINE = "<C2 sha>"`.
  - The chain's end `319224ec33d017e9e4ca9d9f431e9e2a2ba021e3 (Qwen stills cast warning).` becomes
    `319224ec33d017e9e4ca9d9f431e9e2a2ba021e3 (Qwen stills cast warning), then to <C2 sha> (custom LoRA validator).`

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 - <<'EOF'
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
old_base = '    BASELINE = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3"\n'
old_chain = "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3 (Qwen stills cast warning).\n"
assert text.count(old_base) == 1 and text.count(old_chain) == 1
text = text.replace(old_base, '    BASELINE = "%s"\n' % sha)
text = text.replace(old_chain, "319224ec33d017e9e4ca9d9f431e9e2a2ba021e3 (Qwen stills cast warning), then to %s "
                               "(custom LoRA validator).\n" % sha)
with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("BASELINE ->", sha)
EOF
git diff --stat
```

Expected: `BASELINE -> <C2 sha>`, then ` qwen-agent-workspace/tests/test_movie_ui_builder.py | 4 ++--` and
`1 file changed, 2 insertions(+), 2 deletions(-)`.

- [ ] **Step 4: Run the builder tests.**

Run: `cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_builder.py 2>&1 | tail -1`

Expected: `12 passed in ...`.

- [ ] **Step 5: Commit C3.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && git add tests/test_movie_ui_builder.py && git diff --cached --name-only && git commit -q -m "test: re-pin test_mut26 to the custom LoRA validator fix" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" && git log -1 --format='%h %s'
```

Expected: `qwen-agent-workspace/tests/test_movie_ui_builder.py` only, then the C3 line.

---

### Task 4: final verification (controller)

- [ ] **Step 1: The full suite.** About 20 minutes.

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && python3 -m pytest -q -p no:cacheprovider 2>&1 | tee ../../clv-baseline/full-c3.log | grep -E '^(FAILED|ERROR) ' | sed 's/ - .*//' | sort > ../../clv-baseline/full-c3-failures.txt; tail -1 ../../clv-baseline/full-c3.log; comm -13 ../../clv-baseline/full-base-failures.txt ../../clv-baseline/full-c3-failures.txt
```

Expected: `F failed, P+8 passed, K skipped, ... in ...`, with F, P and K from Step 0.2 (Task 1 adds 6 tests and
Task 2 adds 2). After that, `comm` prints **nothing**. If `comm` prints a line in a file no task touches, rerun that
file three times: green every time is a flake to report, red is a stop-and-report. A line in one of the six touched
test files is always a stop-and-report.

- [ ] **Step 2: Scope check.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && PLAN="$(git log -1 --format=%H -- docs/superpowers/plans/2026-12-06-custom-lora-validator.md)" && git diff --name-only "$PLAN" HEAD && git log --format='%s' "$PLAN"..HEAD && git log --format=%B "$PLAN"..HEAD | grep -c '^Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>$'
```

Expected: exactly these nine paths (in `git`'s order):

```
qwen-agent-workspace/character_dataset.py
qwen-agent-workspace/character_lib.py
qwen-agent-workspace/location_dataset.py
qwen-agent-workspace/location_lib.py
qwen-agent-workspace/tests/test_character_lib.py
qwen-agent-workspace/tests/test_character_tool.py
qwen-agent-workspace/tests/test_location_dataset.py
qwen-agent-workspace/tests/test_location_lib.py
qwen-agent-workspace/tests/test_movie_ui_builder.py
```

Then the C3, C2 and C1 subjects (newest first), then `3`.

- [ ] **Step 3: Secret scan of the code commits.**

```bash
cd /private/tmp/claude-502/-Users-reubenpatterson/19c452c6-34f7-42df-83ac-562127f4caf9/scratchpad/clv-wt/qwen-agent-workspace && PLAN="$(git log -1 --format=%H -- docs/superpowers/plans/2026-12-06-custom-lora-validator.md)" && git diff "$PLAN" HEAD | grep -nEi 'api[_-]?key|secret|passw|token|bearer|hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY'; echo "exit $?"
```

Expected: `exit 1` and nothing else (no match). Any match: stop. Do not print the matched value anywhere else, and
report to the controller.

- [ ] **Step 4: Opus review (house rule).** The controller dispatches `design-reviewer` with:
  - the spec;
  - `git diff <plan sha> HEAD`;
  - Review Focus 1-5;
  - two questions: whether the two libs' blocks are identical, and whether the creates can still leave anything
    behind on a refused record.

  A review fix that touches `character_lib.py` or `character_dataset.py` is followed at once by its own test-only
  re-pin commit (Global Constraints). A fix to `location_*.py` or a test file needs none.

- [ ] **Step 5: Hand back.** Report to the user:
  - the C1, C2 and C3 shas;
  - the Step 1 summary line and any flakes;
  - CC1 and CC2 as implemented, and the spec's open questions;
  - live checks L0-L4 (spec Section 7). L0 is the manual cleanup of the earlier failed create's orphaned directory.
    Its burned trigger line stays in `.triggers` unless the user removes it.
  - the merge order (Global Constraints).

  Never push.

---

## Self-review

**1. Spec coverage.**

| Spec item | Where |
|---|---|
| V1 constants | Edits 1.12, 1.15 |
| V2 `_edit_lora_ok` | Edits 1.13, 1.16 |
| V3 message | Edits 1.14, 1.17 |
| V4 parity | Edit 1.6 |
| V5 removed (CC1) | in `_EDIT_LORA_SHAPES`; CLV-T1, CLV-T3 |
| V6 creates (CC2) | Edits 2.5-2.7; CLV-T7, CLV-T8 |
| `_bad_edits` text | Edits 1.2, 1.5 |
| CLV-T1 to CLV-T6 | Edits 1.3, 1.7, 1.9, 1.11 |
| CLV-T7, CLV-T8 | Edits 2.2, 2.4 |
| re-pin | Task 3 |
| secret scan, scope, review | Task 4 |

**2. Step scan.** No step says TBD, "similar to", "handle errors" or "add tests". Every Edit carries its exact old and
new text, and every run carries its command and expected summary.

**3. Names.**
- `LORAS_TEXT` is defined once, in `tests/test_character_lib.py`. It is used by `_bad_edits` in both lib test files,
  by CLV-T2, CLV-T4, CLV-T7 and CLV-T8, and it equals the code's literal byte for byte. Edit 1.14's string pieces
  concatenate to the Global Constraints text (replay-checked through CLV-T2's equality).
- `CLV_CUSTOM` is `CLV_SELECTION[:2]`, with floats 0.8 and 0.5. These are what `check_lora_args` returns for
  `user-hf=0.8 user-local=0.5`.

**4. Pins.** These are edited: `_bad_edits` (two files), `test_qet15`'s parity lines and `BASELINE`.

These are not edited, and were verified passing in the replay: `test_dk3`, `test_s20`, `test_ll1`, `test_d37`,
`test_qet13`, `test_qet20` to `test_qet22`, `test_qclt7`, and every other test in the six touched test files plus
`tests/test_character_dataset.py` and `tests/test_location_tool.py` (bar the baseline `test_d2`).

## Risks and failure modes (for the reviewer; not changed by this plan)

- **`location_dataset._regenerate` deletes a trained location's LoRAs (with `--force`) before `write_location`
  validates** (`location_dataset.py:999-1001`, `:1009`). Spec R4 marks this out of scope and a follow-up. After V2 it
  is not reachable with valid inputs.
- **Non-validation failures between `mkdir` and write** (a full disk, SIGTERM) still orphan. This is pre-existing
  (spec R5).
- **Older checkouts cannot load records holding custom items** (spec R2). The merge order keeps
  `qwen-agent-redteam` consistent.
- **The cross-test import from `tests/test_character_lib.py`** pulls `character_lib` (by name) into
  `tests/test_location_lib.py`'s process, which also loads it by path under an alias. Only plain data and functions
  cross, so the class-identity caveat (`tests/test_character_lib.py:23-27`) does not apply (spec R7).
