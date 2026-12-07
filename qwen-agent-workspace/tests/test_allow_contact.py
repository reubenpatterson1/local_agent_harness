"""Tests for the contact variants of the shots rules and checks (ACT1, ACT1b, ACT2-ACT7, ACT7b, ACT7d):
--allow-contact swaps the no-contact texts for _CONTACT variants and skips S7 and S8.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_allow_contact.py
Stdlib plus pytest. Prompts and checks are built in memory under the story_env fixture.
"""

import importlib.machinery
import inspect
import json
import os
import sys

import pytest

WS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tests"))

import character_lib  # noqa: E402
import movie_ui_batch as batch  # noqa: E402
import movie_ui_lib as lib  # noqa: E402
import movie_ui_testutil as mt  # noqa: E402
import story_engine_testutil as seu  # noqa: E402
import test_shots_mode as sm  # noqa: E402
from test_shots_mode import lib_dir  # noqa: E402,F401
import test_ltx_movie_shots_seed as sse  # noqa: E402
from test_ltx_movie_shots_seed import clean_env  # noqa: E402,F401
from test_ltx_movie_zimage_critic import DOC_ZIMAGE  # noqa: E402
from test_movie_ui_critic import v1_env  # noqa: E402,F401
from test_movie_ui_qwen_stills import STILLS_FAKE  # noqa: E402
from test_movie_ui_shots_zimage import _compose_page_code, _node  # noqa: E402


def _load(name, rel):
    return importlib.machinery.SourceFileLoader(name, os.path.join(WS, rel)).load_module()


se = _load("story_engine_for_allow_contact", "story_engine.py")
movie = sse.movie

CONTACT_LINE = ("ONE sentence naming BOTH characters of this shot by their referring phrases and the ONE "
                "exchange between them during these")
SOLO_LINE = ("ONE sentence naming ONE character by their referring phrase and the ONE physical action they "
             "perform during these")

TEXT = sm._variant(
    "The woman in grey turns her head slowly toward the ferns on her right.",
    "The ronin pushes the woman in grey behind him with his left arm.")
TEXT = sm._variant(
    "The bearded robber lunges forward out of the ferns with his short knife raised.",
    "The ronin pushes the bearded robber back into the ferns with both hands.", TEXT)
TEXT = sm._variant("The ronin offers his open hand to the woman in grey.",
                   "The ronin raises his sword; he steps forward.", TEXT)


@pytest.fixture
def story_env(monkeypatch, tmp_path):
    return seu.set_story_env(monkeypatch, tmp_path)


@pytest.fixture
def ws(tmp_path):
    return seu.make_ws(tmp_path)


def test_act1_violations_skip_s7_s8_only(tmp_path, lib_dir):
    members = sm._cast_kyra_ronin(lib_dir)
    panels = sm._panels(tmp_path, TEXT)
    off = character_lib.shots_violations(TEXT, panels, 3, members)
    on = character_lib.shots_violations(TEXT, panels, 3, members, allow_contact=True)
    assert [v.split(":")[1].split()[0] for v in off] == ["S8", "S7", "S8", "S10", "S5"]
    assert on == [v for v in off if ": S7 " not in v and ": S8 " not in v]


MONK_PHRASE = "the old monk"


def _contact_story(ws, story_env, motion, ctx_kw=None):
    """(ctx, plan, parts, text, parsed, members) for a 3-panel shots story whose beat 1 casts the
    catalog ronin and the non-catalog old monk, panel 1 Motion: motion."""
    seu.ronin(story_env["lib"])
    members = character_lib.resolve_cast([(None, "ronin")])
    ctx = seu.make_ctx(se, ws, mode="shots", members=members, **(ctx_kw or {}))
    raw = seu.plan_json("shots", 3, cast=[
        {"id": "c1", "phrase": "the ronin", "descriptor": seu.DESC_R},
        {"id": "c2", "phrase": MONK_PHRASE, "descriptor": seu.MONK}])
    raw["beats"][0]["cast"] = ["c1", "c2"]
    plan, _shape = se.normalize_plan(ctx, raw)
    parts = []
    for k in (1, 2, 3):
        reply = seu.panel_json("shots", k, "the ronin")
        if k == 1:
            reply["motion"] = motion
        parts.append(se.parse_panel_reply(ctx, plan, k, json.dumps(reply)))
    text = se.assemble(ctx, plan, parts)
    path = os.path.join(ctx.story_dir, "story.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    text, parsed = se._read_story(ctx, path)
    return ctx, plan, parts, text, parsed, members


SHOVE = "The ronin shoves the old monk back against the harbour wall with both hands. The camera stays static."


def test_act1b_robust_engine_catalog_vs_roster_contact(ws, story_env):
    ctx, plan, parts, text, parsed, members = _contact_story(ws, story_env, SHOVE,
                                                             dict(allow_contact=True))
    assert CONTACT_LINE in se.build_panel_prompt(ctx, plan, parts, 1)
    lib = se._character_lib(ws)
    hard, adv = se.split_shots(lib.shots_violations(text, parsed, 3, members, True, ignore_facing=True,
                                                    allow_contact=True), ctx)
    assert not [v for v in hard + adv if ": S7 " in v or ": S8 " in v]
    hard, adv = se.split_shots(lib.shots_violations(text, parsed, 3, members, True, ignore_facing=True), ctx)
    assert any(": S8 " in v for v in adv) and not any(": S8 " in v for v in hard)


def test_act2_cast_block_and_rewrite_constants(lib_dir):
    c = character_lib
    members = sm._cast_kyra_ronin(lib_dir)
    assert (c.SHOTS_CAST_BLOCK_RULES.count(c.SHOTS_CAST_RULE_THREE),
            c.SHOTS_CAST_BLOCK_RULES.count(c.SHOTS_CAST_RULE_FOUR),
            c.SHOTS_REWRITE_TEMPLATE.count(c.SHOTS_REWRITE_SPLIT_SENTENCE)) == (1, 1, 1)
    assert c.SHOTS_CAST_BLOCK_RULES_CONTACT == c.SHOTS_CAST_BLOCK_RULES.replace(
        c.SHOTS_CAST_RULE_THREE, c.SHOTS_CAST_RULE_THREE_CONTACT).replace(
        c.SHOTS_CAST_RULE_FOUR, c.SHOTS_CAST_RULE_FOUR_CONTACT)
    contact = c.SHOTS_CAST_BLOCK_RULES_CONTACT
    assert c.SHOTS_CAST_RULE_THREE_CONTACT in contact and c.SHOTS_CAST_RULE_FOUR_CONTACT in contact
    assert c.SHOTS_CAST_RULE_THREE not in contact and c.SHOTS_CAST_RULE_FOUR not in contact
    assert c.build_cast_block(members, shots=True, allow_contact=True).endswith(c.SHOTS_CAST_BLOCK_RULES_CONTACT)
    assert c.build_cast_block(members, shots=True).endswith(c.SHOTS_CAST_BLOCK_RULES)
    assert c.build_cast_block(members, allow_contact=True) == c.build_cast_block(members)
    # not an S8 violation: the S8 guidance line (SHOTS_RULE_GUIDANCE) itself says "wind-up" and is unchanged
    v = ["story: S1 panel count: expected exactly 3 panels, found 2"]
    assert "wind-up" not in c.shots_rewrite_block(v, 3, allow_contact=True)
    assert "wind-up" in c.shots_rewrite_block(v, 3)


def test_act3_story_context_field(ws):
    assert se.StoryContext._fields[-1] == "allow_contact"
    assert seu.make_ctx(se, ws).allow_contact is False


def test_act4_plan_prompt_rules(ws):
    on = se.build_plan_prompt(seu.make_ctx(se, ws, mode="shots", allow_contact=True), [], [])
    off = se.build_plan_prompt(seu.make_ctx(se, ws, mode="shots"), [], [])
    assert se.SHOTS_CONTACT_MODE_RULES in on and se.MODE_RULES["shots"] not in on
    assert se.MODE_RULES["shots"] in off and se.SHOTS_CONTACT_MODE_RULES not in off
    assert se.MODE_RULES["chained"] in se.build_plan_prompt(seu.make_ctx(se, ws, allow_contact=True), [], [])


def _panel_prompts(ctx, plan, n, speaker_beat=None):
    parts = []
    for k in range(1, n + 1):
        reply = seu.panel_json(ctx.mode, k, plan["cast"][0]["phrase"])
        if "dialogue" in se.panel_keys(ctx, plan, k):
            reply["dialogue"] = "The letter is here."
        parts.append(se.parse_panel_reply(ctx, plan, k, json.dumps(reply)))
    return {k: se.build_panel_prompt(ctx, plan, parts, k) for k in range(1, n + 1)}


def test_act5_panel_prompt_rules_and_key_line(ws):
    ctx = seu.make_ctx(se, ws, mode="shots", panels=4)
    raw = seu.plan_json("shots", 4)
    raw["beats"][2]["speaker"] = "c1"
    plan = se.normalize_plan(ctx, raw)[0]
    plan["cast"].append({"id": "c3", "phrase": "the masked bandit",
                         "descriptor": "a wiry man in a black mask and a torn grey cloak",
                         "cast_name": "kyra"})
    for beat, cast in zip(plan["beats"], (["c1", "c2"], ["c1"], ["c1", "c2"], ["c3", "c2"])):
        beat["cast"] = cast
    ctx_on = ctx._replace(allow_contact=True)
    p_on = _panel_prompts(ctx_on, plan, 4)
    p_off = _panel_prompts(ctx, plan, 4)
    for k in (1, 4):
        assert se.SHOTS_PANEL_RULES_CONTACT in p_on[k] and CONTACT_LINE in p_on[k]
    for k in (2, 3):
        assert SOLO_LINE in p_on[k] and CONTACT_LINE not in p_on[k]
    for k in (1, 2, 3, 4):
        assert se.SHOTS_PANEL_RULES in p_off[k] and SOLO_LINE in p_off[k]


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


def _recheck_setup(ws, story_env, monkeypatch, flag):
    """(ctx_on, seen) with story.md and plan.json written (plan.json's allow_contact set to flag
    when it is not the key's absence); seen collects each shots_violations allow_contact kwarg."""
    ctx_on, plan, parts, _text, _parsed, _members = _contact_story(
        ws, story_env, SHOVE, dict(allow_contact=True))
    plan = dict(plan)
    if flag is None:
        plan.pop("allow_contact", None)
    else:
        plan["allow_contact"] = flag
    with open(os.path.join(ctx_on.story_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(plan, f)
    real = se._character_lib(ws)
    orig = real.shots_violations
    seen = []
    monkeypatch.setattr(se, "_character_lib", lambda _ws: real)
    monkeypatch.setattr(real, "shots_violations",
                        lambda *a, **kw: seen.append(kw.get("allow_contact")) or orig(*a, **kw))
    return ctx_on, seen


def test_act7b_recheck_keeps_the_plan_contact(ws, story_env, monkeypatch, capsys):
    ctx_on, seen = _recheck_setup(ws, story_env, monkeypatch, True)
    ctx_off = ctx_on._replace(allow_contact=False)
    _rc, adv = se.recheck(ctx_off, lambda *a: [])
    assert capsys.readouterr().out.count(se.PLAN_ALLOW_CONTACT_NOTE) == 1
    assert seen and set(seen) == {True} and not [a for a in adv if ": S8 " in a]
    # plan.json without the key: no note, the flag alone decides
    ctx_on, seen = _recheck_setup(ws, story_env, monkeypatch, None)
    _rc, adv = se.recheck(ctx_on._replace(allow_contact=False), lambda *a: [])
    assert se.PLAN_ALLOW_CONTACT_NOTE not in capsys.readouterr().out
    assert seen and set(seen) == {False} and any(": S8 " in a for a in adv)
    # the flag given and the key present: no note
    ctx_on, seen = _recheck_setup(ws, story_env, monkeypatch, True)
    se.recheck(ctx_on, lambda *a: [])
    assert se.PLAN_ALLOW_CONTACT_NOTE not in capsys.readouterr().out


def test_act7d_non_bool_plan_flag_stays_off(ws, story_env, monkeypatch, capsys):
    ctx_on, seen = _recheck_setup(ws, story_env, monkeypatch, 1)
    _rc, adv = se.recheck(ctx_on._replace(allow_contact=False), lambda *a: [])
    assert se.PLAN_ALLOW_CONTACT_NOTE not in capsys.readouterr().out
    assert seen and set(seen) == {False} and any(": S8 " in a for a in adv)


NEEDS_SHOTS = ("Error: --allow-contact needs --shots: it lifts the shots-mode rule that two people never touch on "
               "screen\n")
HELP_CONTACT = (
    "with --shots: any two characters in a shot may touch on screen -- a strike that lands, a block, a grapple, a "
    "hand-off -- in one shot with both in frame, instead of the default split into a shot of the one acting and a "
    "shot of the one acted on; the S7 and S8 shot rules are not checked. A story planned with it keeps it on a "
    "re-check (plan.json). Contact shots render less reliably. See "
    "docs/superpowers/specs/2026-12-06-zimage-critic-and-allow-contact-design.md.")
DOC_CONTACT = " ".join(
    "Allow contact (the same spec): --allow-contact with --shots lets any two characters in a shot touch on screen, "
    "both in frame: the planner, the panel writer, the legacy template, the cast block and the rewrite request say "
    "so, and the S7 and S8 shot rules are not checked. plan.json records \"allow_contact\": true, and a re-check "
    "of that story keeps contact on even without the flag.".split())
HINT = "Hint: if this story was written with --allow-contact, pass --allow-contact again."


def test_act7c_replan_without_the_flag_drops_contact(ws, clean_env):
    story_dir = movie._story_paths("s1")["story_dir"]
    os.makedirs(story_dir, exist_ok=True)
    with open(os.path.join(story_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump({"mode": "shots", "allow_contact": True}, f)
    assert "allow_contact" not in se.normalize_plan(seu.make_ctx(se, ws, mode="shots"), seu.plan_json("shots", 3))[0]
    args = sse._parse("--shots", "--panels", "3")
    args.allow_contact = False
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
    args = sse._parse("--shots", "--panels", "3")
    args.allow_contact = True
    assert movie._story_context(args).allow_contact is True


def test_act10b_legacy_rerun_hint(tmp_path, capsys):
    story = sm._variant("Motion: The ronin offers his open hand to the woman in grey.",
                        "Motion: The ronin pushes the woman in grey behind him with his left arm.")
    md = str(tmp_path / "story.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(story)
    args = sse._parse("--shots", "--story-legacy", "--no-review")
    args.panels = 3
    args.cast_members = []
    assert movie._phase1_shots_finish(args, md, None) == 2
    assert capsys.readouterr().err.splitlines()[-1] == HINT
    args.allow_contact = True
    assert movie._phase1_shots_finish(args, md, None) != 2 and "Hint: if this story" not in capsys.readouterr().err
    # a story that breaks only S5 never gets the hint
    with open(md, "w", encoding="utf-8") as f:
        f.write(sm._variant("Motion: The ronin offers his open hand to the woman in grey.",
                            "Motion: The ronin raises his sword; he steps forward."))
    args.allow_contact = False
    assert movie._phase1_shots_finish(args, md, None) == 2
    assert "Hint: if this story" not in capsys.readouterr().err
    assert open(os.path.join(WS, "bin", "ltx-movie"), encoding="utf-8").read().count("ALLOW_CONTACT_RERUN_HINT") == 2


def test_act10c_rewrite_path_passes_the_flag(tmp_path, monkeypatch, capsys):
    """Both shots_violations and shots_rewrite_block see allow_contact in the legacy rewrite loop."""
    lib = movie._character_lib()
    seen = {"viol": [], "rewrite": []}
    orig_v, orig_r = lib.shots_violations, lib.shots_rewrite_block
    monkeypatch.setattr(lib, "shots_violations",
                        lambda *a, **kw: seen["viol"].append(kw.get("allow_contact")) or orig_v(*a, **kw))
    monkeypatch.setattr(lib, "shots_rewrite_block",
                        lambda *a, **kw: seen["rewrite"].append(kw.get("allow_contact")) or orig_r(*a, **kw))
    monkeypatch.setattr(movie, "_character_lib", lambda: lib)
    bad = sm._variant("Motion: The ronin offers his open hand to the woman in grey.",
                      "Motion: The ronin raises his sword; he steps forward.")
    md = str(tmp_path / "story.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(bad)

    def fake_agent(cmd, timeout, story_md):
        with open(story_md, "w", encoding="utf-8") as f:
            f.write(sm.SHOTS_OK)
        return 0

    monkeypatch.setattr(movie, "_run_story_agent", fake_agent)
    args = sse._parse("--shots", "--story-legacy", "--no-review", "--allow-contact")
    args.panels = 3
    args.cast_members = []
    authored = {"prompt": "P", "cmd": ["x", "y"], "timeout": 1, "before": None}
    assert movie._phase1_shots_finish(args, md, authored) == 0
    assert seen["rewrite"] == [True] and seen["viol"] and set(seen["viol"]) == {True}


iterate = _load("iterate_story_for_allow_contact", "bin/iterate-story")


def test_act11_iterate_story():
    plan = dict(seu.plan_json("shots", 3), mode="shots", narrative="n", panels=3, seed_image=None, goal=None)
    cmd = iterate.build_engine_cmd("s", dict(plan, allow_contact=True))
    assert cmd[cmd.index("--shots") + 1] == "--allow-contact"
    for value in (None, False, 1, "true"):                     # None = key absent; 1 and "true": Review Focus 4
        p = dict(plan) if value is None else dict(plan, allow_contact=value)
        assert "--allow-contact" not in iterate.build_engine_cmd("s", p), value
    assert "--allow-contact" not in iterate.build_engine_cmd("s", dict(plan, mode="chained", allow_contact=True))


# --- ACT20-ACT23: the movie-ui carries allow_contact (spec 3.7, 3.8) ---------------------------------------------

CONTACT_HTML = ('    <label id="c-allow-contact-box" hidden><input id="c-allow-contact" type="checkbox"> Allow contact: '
                'any two characters in a shot may touch (a strike that lands, a grapple, a taken hand) instead of '
                'being cut into a shot of each. Contact shots render less reliably.</label>\n')
JS_CONTACT = (
    '    show($("#c-allow-contact-box"), mode === "shots" && !(S.options && S.options.supported && '
    'S.options.supported.allow_contact === false));   // allow contact spec 3.7\n',
    '    out.allow_contact = out.mode === "shots" && supported.allow_contact !== false && '
    '$("#c-allow-contact").checked;   // allow contact spec 3.7\n',
    '    $("#c-allow-contact").checked = f.allow_contact === true;   // allow contact spec 3.7\n')


def _page():
    static = os.path.join(WS, "static", "movie-ui")
    with open(os.path.join(static, "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(static, "app.js"), encoding="utf-8") as f:
        js = f.read()
    return html, js


def test_act20_fields_flags_argv_v1(v1_env):
    state, ws = v1_env["state"], v1_env["ws"]

    def errors(**kw):
        return lib.validate_fields(mt.fields(ws, **kw), ws, state)

    keys = list(lib.DEFAULT_FIELDS)
    flags = [k for k, _f in lib.FIELD_FLAGS]
    assert lib.DEFAULT_FIELDS["allow_contact"] is False and keys[keys.index("judge") + 1] == "allow_contact"
    assert flags[flags.index("shots") + 1] == "allow_contact"
    assert dict(lib.FIELD_FLAGS)["allow_contact"] == ("--allow-contact",)
    argv = lib.build_argv(mt.fields(mt.WS, action="movie", mode="shots", critic=True, allow_contact=True),
                          mt.WS, state)
    assert argv[argv.index("--shots"):argv.index("--shots") + 3] == ["--shots", "--critic", "--allow-contact"]
    assert argv[-1] == "--no-review"
    assert "--allow-contact" not in lib.build_argv(mt.fields(mt.WS, action="movie", mode="shots"), mt.WS, state)
    assert errors(mode="shots", allow_contact="yes") == ["allow contact must be true or false"]
    assert errors(mode="chained", allow_contact=True) == ["allow contact needs shots mode"]
    assert errors(mode="shots", allow_contact=True) == []
    with open(os.path.join(mt.FIXTURES, "ltx-movie-help-old.txt"), encoding="utf-8") as f:
        old = lib.parse_help_flags(f.read())
    assert lib.supported_map(old)["allow_contact"] is False


def test_act21_page():
    html, js = _page()
    assert html.count('id="c-allow-contact-box"') == 1 and html.count('id="c-allow-contact"') == 1
    assert html.count(CONTACT_HTML) == 1 and "data-field" not in CONTACT_HTML and " hidden>" in CONTACT_HTML
    assert html.index('id="c-mode"') < html.index('id="c-allow-contact-box"') < html.index('id="c-engine"')
    for line in JS_CONTACT:
        assert js.count(line) == 1, line
    assert '["judge", "Judge with Claude"], ["allow_contact", "Allow contact"]]]' in js
    assert 'judge: "#c-judge", allow_contact: "#c-allow-contact"' in js
    assert '["no_low_ram", "auto_lora", "story_legacy", "judge", "allow_contact"]' in js


def test_act22_compose_and_fill_in_node():
    import shutil
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'function run(mode, ticked) {\n'
        '  $("#c-mode").value = mode;\n'
        '  $("#c-allow-contact").checked = ticked;\n'
        '  return composeFields("movie").allow_contact;\n'
        '}\n'
        'const out = [run("shots", true), run("chained", true)];\n'
        'S.options = {supported: {allow_contact: false}};\n'
        'out.push(run("shots", true));\n'
        'fillCompose({allow_contact: true});\n'
        'out.push($("#c-allow-contact").checked);\n'
        'fillCompose({});\n'
        'out.push($("#c-allow-contact").checked);\n'
        'console.log(JSON.stringify(out));')
    assert _node(script) == [True, False, False, True, False]


def test_act23_batch_level_and_merge(v1_env):
    state = v1_env["state"]
    assert batch.FIELD_LEVELS["allow_contact"] == "replan"
    orig = mt.fields(mt.WS, action="movie", mode="shots", allow_contact=True)

    def fork(s):
        return batch.merge(orig, {"settings": s, "prompt": {}}, "s1", None, mt.WS)[1]

    assert fork({"mode": "chained"})["allow_contact"] is False and fork({"narrative": "Later."})["allow_contact"] is True
    level, _diff, _w = batch.classify(orig, dict(orig, allow_contact=False), "s1", mt.WS, state, True)
    assert level == "replan"
    with open(os.path.join(mt.WS, "movie_ui_batch.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.count("seed_conform") == 2 and "image_critic" not in src
