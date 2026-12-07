"""Tests for the Z-Image shots stills critic, movie-ui side (docs/superpowers/specs/
2026-12-06-zimage-critic-and-allow-contact-design.md, Section 2.9 and 2.10: ZCT30-ZCT35).

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_movie_ui_zimage_critic.py

No test starts a server, a job or a model; the page tests evaluate app.js functions with node when it is installed.
Stdlib and pytest.
"""

import os
import shutil

import movie_ui_testutil as mt
import movie_ui_lib as lib
import movie_ui_batch as batch
from test_movie_ui_critic import v1_env, UP  # noqa: F401
from test_movie_ui_qwen_stills import QS, STILLS_FAKE
from test_movie_ui_shots_zimage import _compose_page_code, _node, _page
from test_movie_ui_qwen_edit import _function

RULE_12F_NEW = ("the image critic needs shots mode with a seed image and a Qwen seed edit model, or shots mode "
                "without a seed image")
ZI_BOX = '<label id="c-zi-critic-box" hidden>'
JS_SHOW = ('    show($("#c-zi-critic-box"), mode === "shots" && engine === "zimage"\n'
           '      && !(($("#c-res-seed").checked && Boolean(S.seedUpload)) || $("#c-res-folder").checked)\n'
           '      && !(S.options && S.options.supported && S.options.supported.critic === false));'
           '   // zimage critic spec 2.9\n')
JS_FIELDS = ('    if (out.mode === "shots" && !out.seed_upload && !byFolder && !qwenStills) { out.critic = '
             'supported.critic !== false && $("#c-zi-critic").checked; }   // zimage critic spec 2.9\n')
JS_FILL = ('    $("#c-zi-critic").checked = f.critic === true && f.mode === "shots" && !f.seed_upload '
           '&& !f.qwen_stills_model;   // zimage critic spec 2.9\n')


def _errors(env, **kw):
    state = env["state"]
    return lib.validate_fields(mt.fields(env["ws"], **kw), env["ws"], state)


def test_zct30_rule_12f(v1_env):
    def errors(**kw):
        return _errors(v1_env, **kw)

    assert errors(critic=True, mode="shots") == [] and errors(critic=True, **QS) == []
    assert errors(critic=True, mode="chained") == [RULE_12F_NEW]
    assert errors(critic=True, seed_upload=UP, mode="shots", seed_edit_model="as-is") == [RULE_12F_NEW]


def test_zct31_build_argv(v1_env):
    state = v1_env["state"]

    def argv(**kw):
        return lib.build_argv(mt.fields(mt.WS, action="movie", **kw), mt.WS, state)

    on = argv(mode="shots", critic=True)
    assert on[on.index("--shots") + 1] == "--critic" and on.count("--critic") == 1
    assert "--critic" not in argv(mode="shots", critic=False)
    assert "--critic" not in argv(mode="chained", critic=True)


def test_zct32_page():
    html, js = _page()
    assert html.count('id="c-zi-critic-box"') == 1 and ZI_BOX in html
    tag = html[html.index(ZI_BOX):html.index(">", html.index(ZI_BOX)) + 1]
    assert "data-field" not in tag
    assert html.index('id="c-st-qwen-box"') < html.index('id="c-zi-critic-box"') < html.index(
        '<label data-field="model">')
    for head, line in (("  function updateComposeButtons() {", JS_SHOW), ("  function composeFields(action) {", JS_FIELDS),
                       ("  function fillCompose(fields) {", JS_FILL)):
        assert js.count(line) == 1 and line in _function(js, head)
    assert js.count('$("#c-critic").checked') == 2


def test_zct33_compose_and_fill_in_node():
    if not shutil.which("node"):
        import pytest
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'function zi(mode, radio, ticked) {\n'
        '  $("#c-mode").value = mode;\n'
        '  $("#c-res-seed").checked = radio === "seed";\n'
        '  $("#c-res-folder").checked = radio === "folder";\n'
        '  $("#c-res-size").checked = radio === "size";\n'
        '  S.seedUpload = null;\n'
        '  S.composeStillsEngine = "zimage";\n'
        '  $("#c-critic").checked = false;\n'
        '  $("#c-st-critic").checked = false;\n'
        '  $("#c-zi-critic").checked = ticked;\n'
        '  return composeFields("movie").critic;\n'
        '}\n'
        'const out = [zi("shots", "size", true), zi("shots", "size", false), zi("shots", "folder", true),\n'
        '  zi("chained", "size", true)];\n'
        'S.options = {supported: {qwen_stills: true, critic: false}};\n'
        'out.push(zi("shots", "size", true));\n'
        'S.options = {supported: {qwen_stills: true}};\n'
        'fillCompose({mode: "shots", seed_upload: null, critic: true});\n'
        'out.push($("#c-zi-critic").checked);\n'
        'fillCompose({mode: "shots", seed_upload: null, qwen_stills_model: "qwen21-q4", critic: true});\n'
        'out.push($("#c-zi-critic").checked);\n'
        'console.log(JSON.stringify(out));')
    assert _node(script) == [True, False, False, False, False, True, False]


def test_zct34_batch_merge_facts(v1_env):
    orig = mt.fields(mt.WS, action="movie", mode="shots", critic=True, qwen_stills_model=None)

    def fork(settings):
        return batch.merge(orig, {"settings": settings, "prompt": {}}, "s1", None, mt.WS)[1]

    def v1(fields):
        return lib.validate_fields(fields, v1_env["ws"], v1_env["state"])

    new = fork({"narrative": "A new night."})
    assert new["critic"] is True and v1(new) == []
    assert fork({"width": 960})["critic"] is False and fork({"mode": "chained"})["critic"] is False
    up = fork({"seed_upload": UP})
    assert up["critic"] is True and RULE_12F_NEW in v1(up)
    with open(os.path.join(mt.WS, "movie_ui_batch.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.count("seed_conform") == 2 and "image_critic" not in src


def test_zct35_hidden_zimage_box_never_leaks():
    if not shutil.which("node"):
        import pytest
        pytest.skip("node is not installed")
    script = _compose_page_code() + STILLS_FAKE + (
        'function leak(radio, upload, engine) {\n'
        '  $("#c-mode").value = "shots";\n'
        '  $("#c-res-seed").checked = radio === "seed";\n'
        '  $("#c-res-folder").checked = false;\n'
        '  $("#c-res-size").checked = radio === "size";\n'
        '  S.seedUpload = upload;\n'
        '  S.composeEngine = "qwen";\n'
        '  S.composeStillsEngine = engine;\n'
        '  $("#c-critic").checked = false;\n'
        '  $("#c-st-critic").checked = false;\n'
        '  $("#c-zi-critic").checked = true;\n'
        '  return composeFields("movie").critic;\n'
        '}\n'
        'console.log(JSON.stringify([leak("seed", "u.png", "zimage"), leak("size", null, "qwen")]));')
    assert _node(script) == [False, False]
