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
import story_engine_testutil as seu  # noqa: E402
import test_shots_mode as sm  # noqa: E402
from test_shots_mode import lib_dir  # noqa: E402,F401


def _load(name, rel):
    return importlib.machinery.SourceFileLoader(name, os.path.join(WS, rel)).load_module()


se = _load("story_engine_for_allow_contact", "story_engine.py")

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
