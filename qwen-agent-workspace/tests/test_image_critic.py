"""Tests for image_critic.py and bin/image-critic (docs/superpowers/specs/2026-11-27-image-critic-design.md,
Section 6.1: ICT1-ICT13): the derived seeds, the verdict parser, judge_image, the VLM lifecycle around the judge
phases, edit_with_critic's redo loop, records and log lines, the interrupt cleanup, the calibration CLI and the
import hygiene.

Run from the workspace root: python3 -m pytest -q -p no:cacheprovider tests/test_image_critic.py

Rules (spec 6.1): image_critic is a plain import. ic._cd is replaced by FakeCD, which records every call in order in
a shared log (FakeQE writes to the same log, so the order of Qwen and VLM work is visible); its extract_json is the
real character_dataset.extract_json and its image_data_url returns "data:" + path, so replies are scripted per file
and per call. ic.subprocess is replaced by a namespace whose Popen only records. No test contacts a server, starts a
process other than the importtime child of ICT13, or touches port 8177 or 8178. Stdlib and pytest.
"""

import glob
import hashlib
import importlib.machinery
import importlib.util
import inspect
import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import types

import pytest

import movie_ui_testutil as mt  # noqa: F401  (puts the workspace on sys.path)
import character_dataset
import image_critic as ic

WS = mt.WS
MODELS_URL = "http://127.0.0.1:8177/v1/models"
JUDGE_PROMPT = (
    "The picture to check was made by an AI image editor. Check only the bodies of the people and animals in it for "
    "anatomy errors. Defects to look for: extra, missing or fused arms, legs, hands or fingers; melted, stretched, "
    "twisted or warped bodies or limbs; a distorted, doubled or smeared face; malformed hands; a body merging into "
    "the background, an object or another person. Ignore the art style, lighting, composition, framing, clothing, "
    "setting, image quality, and whether the picture matches any description; a dynamic or unusual pose is not a "
    "defect when the body is anatomically possible. Reply with only a JSON object with three keys. \"score\": an "
    "integer from 1 to 10 for how anatomically correct every body is, where 10 means every body is natural and "
    "complete, 7 means only small flaws a viewer would not notice at a glance, and 4 or less means an obvious "
    "defect; a picture with no people or animals scores 10. \"defects\": a list of at most 8 short phrases, one per "
    "defect you see, such as \"fused left hand\" (an empty list when there is none). \"reason\": one sentence.")
SEED_PREFACE = ("You get two images. The first is the photo the edit started from; the second is the picture to "
                "check. Use the first only to see what these people's bodies normally look like, and do not count "
                "differences in pose, setting, clothing or style. ")
START = "critic: starting the VLM (bin/story-server-restore mlx-vision --wait)"
STOP_END = "critic: stopping the VLM (it was stopped before the critic started)"
STOP_REDO = "critic: stopping the VLM for the Qwen redo"
HANDS_OFF = "the story server is SERVING text; the image critic needs it stopped or serving mlx-vision"


def verdict(score, defects=(), reason="r"):
    """A well-formed VLM reply."""
    return json.dumps({"score": score, "defects": list(defects), "reason": reason})


class FakeCD(object):
    """ic._cd's stand-in (spec 6.1). replies maps a judged file's path to its replies, one per vlm_call; a reply is a
    str, an exception (raised) or a callable (called, and its value used). The story server's state follows the
    calls: a successful stop makes vlm_ready False, a successful restore makes it True."""
    STORY_SERVER = "/fake-ws/bin/story-server"
    VLM_SERVE_MODE = "mlx-vision"
    VLM_WAIT_S = 600
    AVAIL_WAIT_S = 600
    MODELS_URL = MODELS_URL
    extract_json = staticmethod(character_dataset.extract_json)

    def __init__(self, log, state="STOPPED"):
        self.log = log
        self.state = state
        self.up = state.startswith("SERVING")
        self.replies, self.calls, self.parts, self.max_tokens = {}, {}, [], []
        self.avail, self.restore_rc, self.stop_rc, self.wait_ok = True, 0, 0, True
        self.unreadable = set()

    def story_server_state(self):
        self.log.append(("story_server_state",))
        return self.state

    def restore_story_server(self, wait=False):
        self.log.append(("restore_story_server", wait))
        if self.restore_rc == 0:
            self.up = True
        return self.restore_rc

    def story_server(self, cmd):
        self.log.append(("story_server", cmd))
        if cmd == "stop" and self.stop_rc == 0:
            self.up = False
        return self.stop_rc

    def wait_for_vlm(self, timeout_s):
        self.log.append(("wait_for_vlm", timeout_s))
        return self.wait_ok

    def wait_for_avail(self, min_gib, timeout_s):
        self.log.append(("wait_for_avail", min_gib, timeout_s))
        return self.avail

    def vlm_ready(self):
        self.log.append(("vlm_ready",))
        return self.up

    def image_data_url(self, path, max_side=768):
        self.log.append(("image_data_url", path, max_side))
        if path in self.unreadable:
            raise OSError("gone")
        return "data:" + path

    def vlm_call(self, parts, max_tokens=600):
        path = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"][-1][len("data:"):]
        self.log.append(("vlm_call", path))
        self.parts.append(parts)
        self.max_tokens.append(max_tokens)
        i = self.calls.get(path, 0)
        self.calls[path] = i + 1
        reply = self.replies[path][i]
        if callable(reply):
            reply = reply()
        if isinstance(reply, BaseException):
            raise reply
        return reply


class FakeQE(object):
    """The qwen_edit stand-in (spec 6.1): run_jobs with the real signature handles the jobs in order by
    outcomes.get((n, seed), "ok"): "ok" writes b"img:<n>:<seed>" to output_path, "blocked" and "failed" write
    nothing, and an exception is raised after writing the job's stage file. failure maps a call index to the failure
    that call returns."""

    class Unavailable(Exception):
        pass

    def __init__(self, log):
        self.log = log
        self.outcomes, self.failure, self.calls, self.returns = {}, {}, [], []
        self.wait_error = None

    def run_jobs(self, model_id, loras, jobs, width, height, skill, work_dir, log_path=None, on_result=None,
                 noun="job"):
        index = len(self.calls)
        self.calls.append({"jobs": [dict(j) for j in jobs], "on_result": on_result is not None, "noun": noun,
                           "work_dir": work_dir})
        self.log.append(("run_jobs", [j["n"] for j in jobs]))
        results = []
        for job in jobs:
            outcome = self.outcomes.get((job["n"], job["seed"]), "ok")
            if isinstance(outcome, BaseException):
                with open(job["stage_path"], "wb") as f:
                    f.write(b"pending")
                raise outcome
            if outcome == "ok":
                with open(job["output_path"], "wb") as f:
                    f.write(b"img:%d:%d" % (job["n"], job["seed"]))
            result = {"n": job["n"], "output_path": job["output_path"], "status": outcome,
                      "seconds": None if outcome == "failed" else 1.0}
            if on_result is not None and outcome != "failed":
                on_result(dict(result))
            results.append(result)
        got = (results, self.failure.get(index))
        self.returns.append(got)
        return got

    def wait_for_memory(self, floor, label, tag="seed-edit"):
        self.log.append(("wait_for_memory", floor, label, tag))
        if self.wait_error is not None:
            raise self.wait_error

    def memory_floor(self, model_id, references=1):
        return 20.0

    def label(self, model_id):
        return "Fake"


class Env(object):
    """One test's fakes, its jobs and its recorders."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.log = []
        self.cd = FakeCD(self.log)
        self.qe = FakeQE(self.log)
        self.popens = []
        self.verdicts = []
        self.bests = []
        self.results = []

    def jobs(self, count, sub="run"):
        """count bin/seed-edit-shaped jobs under <tmp>/<sub>: seeds 11, 12, ...; work dir <tmp>/<sub>/work."""
        run_dir = os.path.join(self.tmp, sub)
        self.work = os.path.join(run_dir, "work")
        os.makedirs(self.work)
        return [{"n": n, "seed": 10 + n, "prompt": "make it night", "source": os.path.join(self.work, "source.png"),
                 "stage_path": os.path.join(self.work, "cand_%02d.pending.png" % n),
                 "output_path": os.path.join(run_dir, "cand_%02d.png" % n)} for n in range(1, count + 1)]

    def attempt(self, job, k):
        return os.path.join(os.path.dirname(job["stage_path"]), "critic", "cand_%02d.r%d.png" % (job["n"], k))

    def run(self, jobs, **kw):
        kw.setdefault("on_verdict", lambda n, block: self.verdicts.append((n, block)))
        kw.setdefault("on_best", lambda n, path: self.bests.append((n, path)))
        kw.setdefault("on_result", lambda r: self.results.append(r))
        return ic.edit_with_critic(self.qe, "qwen21-q4", [], jobs, 64, 64, "seed_edit", self.work, **kw)

    def block(self, n):
        """The newest block on_verdict got for job n."""
        return [b for m, b in self.verdicts if m == n][-1]

    def lifecycle(self):
        return [e for e in self.log if e[0] != "image_data_url"]


@pytest.fixture
def env(monkeypatch, tmp_path):
    e = Env(os.path.realpath(str(tmp_path)))
    monkeypatch.setattr(ic, "_cd", lambda: e.cd)
    monkeypatch.setattr(ic, "subprocess", types.SimpleNamespace(
        Popen=lambda argv, **kw: e.popens.append((argv, kw)), DEVNULL=subprocess.DEVNULL))
    return e


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _lines(capsys):
    return capsys.readouterr().out.splitlines()


def _att(round_n, seed, score, defects=(), note=None):
    return {"round": round_n, "seed": seed, "score": score, "defects": list(defects), "note": note}


# --- ICT1: constants, prompts and seeds ----------------------------------------------------------------------

def test_ict1_constants_prompts_and_seeds():
    assert (ic.PASS_SCORE, ic.DEFAULT_ROUNDS, ic.MAX_ROUNDS) == (7, 2, 4)
    assert ic.JUDGE_WITH_SEED is False
    assert (ic.JUDGE_MAX_SIDE, ic.JUDGE_ATTEMPTS, ic.JUDGE_MAX_TOKENS) == (1024, 2, 400)
    assert (ic.DEFECTS_MAX, ic.DEFECT_CHARS, ic.REASON_CHARS) == (8, 60, 300)
    assert (ic.VLM_MIN_AVAIL_GIB, ic.SEED_MAX, ic.CRITIC_DIR) == (28.0, 2147483647, "critic")
    assert ic.LINE_STATES == {"passed": "ok", "flagged": "flagged", "unjudged": "unjudged"}
    assert ic.JUDGE_PROMPT == JUDGE_PROMPT
    assert ic.SEED_PREFACE == SEED_PREFACE and ic.JUDGE_SEED_PROMPT == SEED_PREFACE + JUDGE_PROMPT
    assert ic.JUDGE_RETRY == ('Your previous reply was rejected: %s. Previous reply: %s\n'
                              'Reply again with only the JSON object: "score" an integer from 1 to 10, "defects" a '
                              'list of short phrases (empty when there is none) and "reason" one sentence.')
    expected = int(hashlib.sha256(b"image-critic:7:1:2").hexdigest()[:8], 16) & 2147483647
    assert ic.critic_seed(7, 1, 2) == expected
    assert ic.critic_seed(7, 2, 2) != expected and ic.critic_seed(7, 1, 3) != expected
    rng = random.Random(27)
    for _ in range(100):
        seed = ic.critic_seed(rng.randrange(0, 2 ** 31), rng.randrange(1, 5), rng.randrange(1, 16))
        assert 0 <= seed <= ic.SEED_MAX


# --- ICT2: parse_verdict --------------------------------------------------------------------------------------

def test_ict2_parse_verdict(env):
    good = '{"score": 8, "defects": ["fused left hand"], "reason": "One hand is fused."}'
    want = {"score": 8, "defects": ["fused left hand"], "reason": "One hand is fused."}
    assert ic.parse_verdict(good) == want
    assert ic.parse_verdict("```json\n" + good + "\n```") == want
    assert ic.parse_verdict('<think>{"score": 1}</think>' + good) == want
    for score, message in ((True, "score must be an integer, got True"), (8.0, "score must be an integer, got 8.0"),
                           ("8", "score must be an integer, got '8'"), (None, "score must be an integer, got None"),
                           (0, "score must be 1-10, got 0"), (11, "score must be 1-10, got 11")):
        with pytest.raises(ValueError) as e:
            ic.parse_verdict(json.dumps({"score": score, "defects": [], "reason": "r"}))
        assert str(e.value) == message, score
    for reply, message in (('{"score": 8, "reason": "r"}', "missing key: defects"),
                           ('{"score": 8, "defects": "x"}', "defects must be a list of strings"),
                           ('{"score": 8, "defects": ["a", 2]}', "defects must be a list of strings"),
                           ("no json", "no JSON object found in text")):
        with pytest.raises(ValueError) as e:
            ic.parse_verdict(reply)
        assert str(e.value) == message, reply
    with pytest.raises(ValueError) as e:
        ic.parse_verdict(None)
    assert str(e.value) == "the reply has no text"
    messy = ["  fused \n left   hand ", "", "   ", "x" * 80] + ["d%d" % i for i in range(10)]
    got = ic.parse_verdict(json.dumps({"score": 5, "defects": messy}))
    assert got == {"score": 5, "defects": ["fused left hand", "x" * 60, "d0", "d1", "d2", "d3", "d4", "d5"],
                   "reason": ""}
    assert ic.parse_verdict('{"score": 5, "defects": [], "reason": 7}')["reason"] == ""
    assert ic.parse_verdict(json.dumps({"score": 5, "defects": [], "reason": " a \n b " + "c" * 400}))["reason"] == (
        "a b " + "c" * 296)


# --- ICT3: judge_image ----------------------------------------------------------------------------------------

def test_ict3_judge_image(env):
    cd = env.cd
    img, seed = os.path.join(env.tmp, "edit.png"), os.path.join(env.tmp, "seed.png")
    cd.replies[img] = ["no json here", verdict(8, ["fused hand"])]
    assert ic.judge_image(img) == {"score": 8, "defects": ["fused hand"], "reason": "r"}
    first, second = cd.parts
    assert first == [{"type": "text", "text": JUDGE_PROMPT}, {"type": "image_url", "image_url": {"url": "data:" + img}}]
    assert second[:-1] == first
    assert second[-1] == {"type": "text", "text": ic.JUDGE_RETRY % ("no JSON object found in text", "no json here")}
    assert cd.max_tokens == [400, 400]
    assert [e[2] for e in env.log if e[0] == "image_data_url"] == [1024]
    cd.replies[img] = ["a", "b", "c", "d"]
    cd.calls = {}
    with pytest.raises(ic.JudgeError) as e:
        ic.judge_image(img)
    assert type(e.value) is ic.JudgeError and str(e.value) == "unparseable: no JSON object found in text"
    for error, text in ((RuntimeError("HTTP 500"), "VLM request failed: RuntimeError: HTTP 500"),
                        (OSError("connection refused"), "VLM request failed: OSError: connection refused")):
        cd.replies[img], cd.calls = [error], {}
        with pytest.raises(ic.VLMUnavailable) as e:
            ic.judge_image(img)
        assert str(e.value) == text
    del cd.parts[:]
    cd.replies[img], cd.calls = [verdict(9)], {}
    assert ic.judge_image(img, seed)["score"] == 9
    assert cd.parts[-1] == [{"type": "text", "text": SEED_PREFACE + JUDGE_PROMPT},
                            {"type": "image_url", "image_url": {"url": "data:" + seed}},
                            {"type": "image_url", "image_url": {"url": "data:" + img}}]
    cd.unreadable.add(seed)
    with pytest.raises(ic.JudgeError) as e:
        ic.judge_image(img, seed)
    assert type(e.value) is ic.JudgeError and str(e.value) == "cannot read %s: OSError: gone" % seed


# --- ICT4 (K5): every image passes ----------------------------------------------------------------------------

def test_ict4_all_pass_one_start_one_stop(env, capsys):
    jobs = env.jobs(3)
    for job in jobs:
        env.cd.replies[job["output_path"]] = [verdict(8)]
    got = env.run(jobs)
    assert got[0] is env.qe.returns[0][0] and got[1] is None
    assert len(env.qe.calls) == 1 and env.qe.calls[0]["on_result"] is True
    assert env.lifecycle() == [("run_jobs", [1, 2, 3]), ("story_server_state",), ("wait_for_avail", 28.0, 600),
                               ("restore_story_server", True), ("wait_for_vlm", 600)] + [
        ("vlm_call", job["output_path"]) for job in jobs] + [("story_server", "stop")]
    for job in jobs:
        assert env.block(job["n"]) == {"status": "passed", "score": 8, "defects": [], "reason": "r",
                                       "seed_used": job["seed"], "pass_score": 7,
                                       "attempts": [_att(0, job["seed"], 8)]}
    assert [n for n, _b in env.verdicts] == [1, 2, 3, 1, 2, 3]
    assert glob.glob(os.path.join(env.work, "critic", "*.png")) == [] and env.bests == []
    assert [r["n"] for r in env.results] == [1, 2, 3]
    assert _lines(capsys) == ["critic: judging 3 jobs with the VLM (round 0)", START,
                              "critic 1/3: ok (score 8, attempt 1)", "critic 2/3: ok (score 8, attempt 1)",
                              "critic 3/3: ok (score 8, attempt 1)",
                              "critic: done: 3 passed, 0 flagged, 0 unjudged; 0 redo round(s) run", STOP_END]


# --- ICT5 (K2, K3): only the failed job is redone, and the VLM and Qwen take turns ----------------------------

def test_ict5_only_the_failed_job_is_redone_in_order(env, capsys):
    jobs = env.jobs(3)
    two = jobs[1]
    seed = ic.critic_seed(12, 1, 2)
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3, ["fused left hand"])],
                           jobs[2]["output_path"]: [verdict(8)], env.attempt(two, 1): [verdict(8, [], "fixed")]})
    assert env.run(jobs, total=3)[1] is None
    (_first, redo) = env.qe.calls
    critic = os.path.join(env.work, "critic")
    assert redo["jobs"] == [dict(two, seed=seed, stage_path=os.path.join(critic, "cand_02.r1.pending.png"),
                                 output_path=os.path.join(critic, "cand_02.r1.png"))]
    assert redo["on_result"] is False and redo["noun"] == "job" and redo["work_dir"] == env.work
    assert env.lifecycle() == [
        ("run_jobs", [1, 2, 3]), ("story_server_state",), ("wait_for_avail", 28.0, 600),
        ("restore_story_server", True), ("wait_for_vlm", 600)] + [("vlm_call", j["output_path"]) for j in jobs] + [
        ("story_server", "stop"), ("wait_for_memory", 20.0, "Fake", "seed-edit"), ("run_jobs", [2]),
        ("wait_for_avail", 28.0, 600), ("restore_story_server", True), ("wait_for_vlm", 600),
        ("vlm_call", env.attempt(two, 1)), ("story_server", "stop")]
    assert _read(two["output_path"]) == b"img:2:%d" % seed
    assert _read(env.attempt(two, 0)) == b"img:2:12"
    assert sorted(os.listdir(critic)) == ["cand_02.r0.png", "cand_02.r1.png", "critic-log.jsonl"]
    assert env.bests == [(2, two["output_path"])]
    assert env.block(2) == {"status": "passed", "score": 8, "defects": [], "reason": "fixed", "seed_used": seed,
                            "pass_score": 7, "attempts": [_att(0, 12, 3, ["fused left hand"]), _att(1, seed, 8)]}
    assert env.block(1)["attempts"] == [_att(0, 11, 8)]
    assert two["seed"] == 12 and "critic" not in two
    out = _lines(capsys)
    assert [line for line in out if line.startswith("critic 2/3")] == [
        "critic 2/3: redo (score 3: fused left hand)", "critic 2/3: ok (score 8, attempt 2)"]
    assert out[5:9] == [STOP_REDO, "critic: redo round 1 of 2: job 2 with new seeds",
                        "critic: judging 1 job with the VLM (round 1)", START]
    assert out[-2:] == ["critic: done: 3 passed, 0 flagged, 0 unjudged; 1 redo round(s) run", STOP_END]


# --- ICT6: flagged on exhaustion, the best attempt kept ---------------------------------------------------------

def test_ict6_flagged_on_exhaustion_keeps_the_best(env, capsys):
    (job,) = env.jobs(1, "a")
    env.cd.replies.update({job["output_path"]: [verdict(5, ["melted arm"])], env.attempt(job, 1): [verdict(3, ["x"])],
                           env.attempt(job, 2): [verdict(4, ["y"])]})
    assert env.run([job], rounds=2)[1] is None
    assert [len(c["jobs"]) for c in env.qe.calls] == [1, 1, 1]
    assert _read(job["output_path"]) == b"img:1:11" and env.bests == []
    block = env.block(1)
    assert (block["status"], block["score"], block["defects"], block["seed_used"]) == ("flagged", 5, ["melted arm"], 11)
    assert [a["score"] for a in block["attempts"]] == [5, 3, 4]
    assert [a["seed"] for a in block["attempts"]] == [11, ic.critic_seed(11, 1, 1), ic.critic_seed(11, 2, 1)]
    assert [line for line in _lines(capsys) if line.startswith("critic 1/1")] == [
        "critic 1/1: redo (score 5: melted arm)", "critic 1/1: redo (score 3: x)",
        "critic 1/1: flagged (best score 5 of 3 attempts: melted arm)"]
    (tie,) = env.jobs(1, "b")
    env.cd.replies.update({tie["output_path"]: [verdict(5, ["a"])], env.attempt(tie, 1): [verdict(5, ["b"])],
                           env.attempt(tie, 2): [verdict(2, ["c"])]})
    env.run([tie])
    assert _read(tie["output_path"]) == b"img:1:11"
    assert (env.block(1)["seed_used"], env.block(1)["defects"]) == (11, ["a"])
    capsys.readouterr()
    (once,) = env.jobs(1, "c")
    env.cd.replies[once["output_path"]] = [verdict(5, ["melted arm"])]
    calls = len(env.qe.calls)
    env.run([once], rounds=0)
    assert len(env.qe.calls) == calls + 1
    assert env.block(1)["status"] == "flagged" and len(env.block(1)["attempts"]) == 1
    assert [line for line in _lines(capsys) if line.startswith("critic 1/1")] == [
        "critic 1/1: flagged (best score 5 of 1 attempts: melted arm)"]


# --- ICT7: unjudged when the VLM is down or the reply is unusable -----------------------------------------------

def test_ict7a_the_vlm_does_not_start(env, capsys):
    jobs = env.jobs(2)
    env.cd.restore_rc = 1
    env.run(jobs)
    reason = "bin/story-server-restore mlx-vision --wait exited 1"
    for job in jobs:
        assert env.block(job["n"]) == {"status": "unjudged", "score": None, "defects": [], "reason": reason,
                                       "seed_used": job["seed"], "pass_score": 7,
                                       "attempts": [_att(0, job["seed"], None, note="not judged: " + reason)]}
    assert len(env.qe.calls) == 1
    assert env.lifecycle()[-2:] == [("restore_story_server", True), ("story_server", "stop")]
    out = _lines(capsys)
    assert "critic 1/2: unjudged (%s)" % reason in out and "critic 2/2: unjudged (%s)" % reason in out
    assert "critic: done: 0 passed, 0 flagged, 2 unjudged; 0 redo round(s) run" in out


def test_ict7b_a_transport_error_ends_the_phase(env, capsys):
    jobs = env.jobs(3)
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(3)],
                           jobs[1]["output_path"]: [OSError("connection refused")],
                           jobs[2]["output_path"]: [verdict(9)]})
    env.run(jobs)
    assert jobs[2]["output_path"] not in env.cd.calls
    assert len(env.qe.calls) == 1
    reason = "VLM request failed: OSError: connection refused"
    assert [env.block(n)["status"] for n in (1, 2, 3)] == ["flagged", "unjudged", "unjudged"]
    assert env.block(3)["reason"] == reason and env.block(3)["attempts"][0]["note"] == "not judged: " + reason
    assert [line for line in _lines(capsys) if line.startswith("critic ")] == [
        "critic 1/3: redo (score 3: no defect named)", "critic 2/3: unjudged (%s)" % reason,
        "critic 3/3: unjudged (%s)" % reason, "critic 1/3: flagged (best score 3 of 1 attempts: no defect named)"]


def test_ict7c_an_unparseable_image_is_never_redone(env):
    jobs = env.jobs(2)
    env.cd.replies.update({jobs[0]["output_path"]: ["nope", "still nope"], jobs[1]["output_path"]: [verdict(3)],
                           env.attempt(jobs[1], 1): [verdict(8)]})
    env.run(jobs)
    assert [[j["n"] for j in call["jobs"]] for call in env.qe.calls] == [[1, 2], [2]]
    assert env.block(1)["status"] == "unjudged"
    assert env.block(1)["reason"] == "unparseable: no JSON object found in text"
    assert env.block(2)["status"] == "passed"


def test_ict7d_a_foreign_story_server_is_left_alone(env, capsys):
    jobs = env.jobs(2)
    env.cd.state = "SERVING text"
    env.run(jobs)
    assert env.lifecycle() == [("run_jobs", [1, 2]), ("story_server_state",)]
    assert [env.block(n)["reason"] for n in (1, 2)] == [HANDS_OFF, HANDS_OFF]
    assert [env.block(n)["status"] for n in (1, 2)] == ["unjudged", "unjudged"]
    assert "critic 1/2: unjudged (%s)" % HANDS_OFF in _lines(capsys)


# --- ICT8 (K4): the VLM is restored on an exception and on a signal ---------------------------------------------

def test_ict8a_an_exception_restores_synchronously(env, capsys):
    jobs = env.jobs(1)
    env.cd.replies[jobs[0]["output_path"]] = [verdict(8)]

    def broken(n, block):
        raise RuntimeError("record write failed")

    with pytest.raises(RuntimeError, match="^record write failed$"):
        env.run(jobs, on_verdict=broken)
    assert env.lifecycle()[-1] == ("story_server", "stop") and env.popens == []
    assert _lines(capsys)[-1] == STOP_END


def test_ict8b_an_interrupted_redo_and_its_judge_phase(env, capsys):
    jobs = env.jobs(2, "a")
    two = jobs[1]
    seed = ic.critic_seed(12, 1, 2)
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3)]})
    env.qe.outcomes[(2, seed)] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        env.run(jobs)
    assert glob.glob(os.path.join(env.work, "critic", "*.pending.png")) == []
    assert _read(two["output_path"]) == b"img:2:12"
    assert env.lifecycle()[-3:] == [("story_server", "stop"), ("wait_for_memory", 20.0, "Fake", "seed-edit"),
                                    ("run_jobs", [2])]
    assert env.popens == []
    capsys.readouterr()
    jobs = env.jobs(2, "b")
    two = jobs[1]
    del env.qe.outcomes[(2, seed)]
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3)],
                           env.attempt(two, 1): [KeyboardInterrupt()]})
    del env.log[:]
    with pytest.raises(KeyboardInterrupt):
        env.run(jobs)
    assert env.popens == [([FakeCD.STORY_SERVER, "stop"], {
        "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
        "start_new_session": True, "close_fds": True})]
    assert [e for e in env.log if e == ("story_server", "stop")] == [("story_server", "stop")]
    assert env.lifecycle()[-1] == ("vlm_call", env.attempt(two, 1))
    assert _read(two["output_path"]) == b"img:2:12"
    assert capsys.readouterr().err == "critic: interrupted; stopping the VLM in its own session\n"


def test_ict8c_sigterm_during_judging(env, monkeypatch):
    previous = signal.signal(signal.SIGTERM, signal.SIG_DFL)
    hup = signal.getsignal(signal.SIGHUP)
    try:
        jobs = env.jobs(1)

        def terminate():
            assert signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL, "no SIGTERM handler: not sending it"
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(2)
            return verdict(8)

        env.cd.replies[jobs[0]["output_path"]] = [terminate]
        with pytest.raises(KeyboardInterrupt):
            env.run(jobs)
        assert [argv for argv, _kw in env.popens] == [[FakeCD.STORY_SERVER, "stop"]]
        assert ("story_server", "stop") not in env.log
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL and signal.getsignal(signal.SIGHUP) is hup
    finally:
        signal.signal(signal.SIGTERM, previous)


def test_ict8d_a_serving_vlm_is_left_serving(env):
    env.cd.state, env.cd.up = "SERVING mlx-vision", True
    jobs = env.jobs(2, "a")
    two = jobs[1]
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3)],
                           env.attempt(two, 1): [verdict(8)]})
    env.run(jobs)
    assert env.lifecycle() == [
        ("run_jobs", [1, 2]), ("story_server_state",), ("vlm_ready",), ("vlm_call", jobs[0]["output_path"]),
        ("vlm_call", two["output_path"]), ("story_server", "stop"), ("wait_for_memory", 20.0, "Fake", "seed-edit"),
        ("run_jobs", [2]), ("vlm_ready",), ("wait_for_avail", 28.0, 600), ("restore_story_server", True),
        ("wait_for_vlm", 600), ("vlm_call", env.attempt(two, 1))]
    env.cd.state, env.cd.up = "SERVING mlx-vision", True
    jobs = env.jobs(2, "b")
    two = jobs[1]
    env.qe.outcomes[(2, ic.critic_seed(12, 1, 2))] = "blocked"
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3)]})
    del env.log[:]
    env.run(jobs, rounds=1)
    assert env.lifecycle()[-4:] == [("story_server", "stop"), ("wait_for_memory", 20.0, "Fake", "seed-edit"),
                                    ("run_jobs", [2]), ("restore_story_server", False)]
    assert env.block(2)["status"] == "flagged"


def test_ict8e_an_install_is_reported_before_the_phase_ends(env):
    jobs = env.jobs(2)
    one, two = jobs
    seed = ic.critic_seed(11, 1, 1)
    env.cd.replies.update({one["output_path"]: [verdict(3)], two["output_path"]: [verdict(3)],
                           env.attempt(one, 1): [verdict(8)], env.attempt(two, 1): [KeyboardInterrupt()]})
    with pytest.raises(KeyboardInterrupt):
        env.run(jobs)
    assert env.bests == [(1, one["output_path"])]
    assert _read(one["output_path"]) == b"img:1:%d" % seed
    last = env.block(1)
    assert (last["status"], last["score"], last["seed_used"]) == ("passed", 8, seed)


# --- ICT9: blocked outputs are skipped, not judged ------------------------------------------------------------

def test_ict9_blocked_outputs_are_skipped(env, capsys):
    jobs = env.jobs(3, "a")
    env.qe.outcomes[(2, 12)] = "blocked"
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], jobs[2]["output_path"]: [verdict(9)]})
    env.run(jobs)
    assert ("vlm_call", jobs[1]["output_path"]) not in env.log
    assert sorted(set(n for n, _b in env.verdicts)) == [1, 3]
    assert not [line for line in _lines(capsys) if line.startswith("critic 2/3")]
    env.verdicts[:] = []
    (job,) = env.jobs(1, "b")
    seed = ic.critic_seed(11, 1, 1)
    env.qe.outcomes[(1, seed)] = "blocked"
    env.cd.replies[job["output_path"]] = [verdict(3, ["fused hand"])]
    env.run([job], rounds=1)
    block = env.block(1)
    assert (block["status"], block["score"], block["seed_used"]) == ("flagged", 3, 11)
    assert block["attempts"] == [_att(0, 11, 3, ["fused hand"]),
                                 _att(1, seed, None, note="blocked by the content screen")]
    assert [b["attempts"][-1]["note"] for _n, b in env.verdicts] == [None, "blocked by the content screen",
                                                                      "blocked by the content screen"]
    assert _read(job["output_path"]) == b"img:1:11"
    assert [line for line in _lines(capsys) if line.startswith("critic 1/1")] == [
        "critic 1/1: redo (score 3: fused hand)", "critic 1/1: flagged (best score 3 of 2 attempts: fused hand)"]


# --- Review Focus 2: an unparseable last attempt still ends flagged, with the earlier best kept ---------------------

def test_ic_review_focus_2_an_unparseable_last_attempt_still_flags(env, capsys):
    (job,) = env.jobs(1)
    env.cd.replies.update({job["output_path"]: [verdict(4, ["warped face"])], env.attempt(job, 1): ["nope", "nope"]})
    assert env.run([job], rounds=1)[1] is None
    block = env.block(1)
    assert (block["status"], block["score"], block["seed_used"]) == ("flagged", 4, 11)
    assert block["attempts"][1]["note"] == "not judged: unparseable: no JSON object found in text"
    assert _read(job["output_path"]) == b"img:1:11" and env.bests == []
    assert [line for line in _lines(capsys) if line.startswith("critic 1/1")] == [
        "critic 1/1: redo (score 4: warped face)", "critic 1/1: flagged (best score 4 of 2 attempts: warped face)"]


# --- ICT10: nothing to judge ----------------------------------------------------------------------------------

def test_ict10_nothing_to_judge(env, capsys):
    jobs = env.jobs(2, "a")
    env.qe.failure[0] = "Fake child exited 1: boom"
    assert env.run(jobs) == env.qe.returns[0]
    assert env.lifecycle() == [("run_jobs", [1, 2])] and env.verdicts == []
    assert _lines(capsys) == ["critic: not run; the job batch failed"]
    jobs = env.jobs(2, "b")
    env.qe.outcomes.update({(1, 11): "blocked", (2, 12): "blocked"})
    got = env.run(jobs)
    assert got == env.qe.returns[1] and got[1] is None
    assert env.lifecycle() == [("run_jobs", [1, 2]), ("run_jobs", [1, 2])] and env.verdicts == []
    assert _lines(capsys) == ["critic: not run; no job produced an image"]
    assert not os.path.exists(os.path.join(env.work, "critic"))


# --- ICT11: the redo is not run ---------------------------------------------------------------------------------

def test_ict11_the_redo_is_not_run(env, capsys):
    (job,) = env.jobs(1, "a")
    env.cd.replies[job["output_path"]] = [verdict(3)]
    env.qe.wait_error = FakeQE.Unavailable("x")
    env.run([job])
    assert len(env.qe.calls) == 1 and env.block(1)["status"] == "flagged"
    assert "critic: redo round 1 of 2 not run: x" in _lines(capsys)
    env.qe.wait_error = None
    (job,) = env.jobs(1, "b")
    env.cd.replies[job["output_path"]] = [verdict(3)]
    env.cd.stop_rc = 3
    env.run([job])
    assert len(env.qe.calls) == 2 and env.block(1)["status"] == "flagged"
    captured = capsys.readouterr()
    assert "critic: redo round 1 of 2 not run: bin/story-server stop exited 3" in captured.out.splitlines()
    assert captured.err == "critic: warning: bin/story-server stop exited 3; the VLM may still hold its memory\n"


# --- ICT12: bin/image-critic ----------------------------------------------------------------------------------

def _cli():
    loader = importlib.machinery.SourceFileLoader("image_critic_cli", os.path.join(WS, "bin", "image-critic"))
    spec = importlib.util.spec_from_loader("image_critic_cli", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _files(env, *names):
    paths = []
    for name in names:
        path = os.path.join(env.tmp, name)
        with open(path, "wb") as f:
            f.write(b"png")
        paths.append(path)
    return paths


def test_ict12_the_calibration_cli(env, capsys):
    cli = _cli()
    assert cli.ic is ic
    a, b, c, seed = _files(env, "a.png", "b.png", "c.png", "seed.png")
    env.cd.up = True
    env.cd.replies.update({a: [verdict(8, ["small hand"], "fine")], b: [verdict(4, [], "")], c: ["x", "y"]})
    assert cli.main(["score", a, b]) == 0
    assert capsys.readouterr().out.splitlines() == ["%s: score 8 PASS: small hand -- fine" % a,
                                                    "%s: score 4 FAIL: no defect named -- -" % b,
                                                    "pass score 7: 1 pass, 1 fail, 0 unjudged"]
    env.cd.calls = {}
    assert cli.main(["score", a, b, "--pass-score", "9", "--json"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows == [{"path": a, "score": 8, "verdict": "fail", "defects": ["small hand"], "reason": "fine",
                     "error": None},
                    {"path": b, "score": 4, "verdict": "fail", "defects": [], "reason": "", "error": None}]
    env.cd.calls = {}
    del env.cd.parts[:]
    assert cli.main(["score", a, c, "--seed", seed]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "%s: score 8 PASS: small hand -- fine" % a, "%s: UNJUDGED: unparseable: no JSON object found in text" % c,
        "pass score 7: 1 pass, 0 fail, 1 unjudged"]
    assert env.cd.parts[0][1] == {"type": "image_url", "image_url": {"url": "data:" + seed}}
    env.cd.calls = {}
    env.cd.replies[b] = [OSError("refused")]
    assert cli.main(["score", b, a, "--json"]) == 1
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(r["verdict"], r["score"], r["error"]) for r in rows] == [
        ("unjudged", None, "VLM request failed: OSError: refused")] * 2
    assert a not in env.cd.calls
    del env.log[:]
    missing = os.path.join(env.tmp, "missing.png")
    assert cli.main(["score", a, missing]) == 2
    assert capsys.readouterr().err == "Error: %s is not a file\n" % missing
    assert cli.main(["score", a, "--seed", missing]) == 2
    assert capsys.readouterr().err == "Error: %s is not a file\n" % missing
    assert ("vlm_ready",) not in env.log
    assert cli.main(["score", a, "--pass-score", "11"]) == 2
    assert capsys.readouterr().err == "Error: --pass-score must be an integer from 1 to 10\n"
    env.cd.up = False
    assert cli.main(["score", a]) == 2
    assert capsys.readouterr().err == (
        "Error: the VLM is not serving at %s; start it with bin/story-server mlx-vision\n" % MODELS_URL)
    with pytest.raises(SystemExit) as e:
        cli.main([])
    assert e.value.code == 2


# --- ICT13: import hygiene ------------------------------------------------------------------------------------

def test_ict13_import_hygiene(tmp_path):
    with open(os.path.join(WS, "image_critic.py"), encoding="utf-8") as f:
        source = f.read()
    assert re.findall(r"^(?:import|from)\s+([A-Za-z_][\w.]*)", source, re.M) == [
        "glob", "hashlib", "os", "re", "shutil", "signal", "subprocess", "sys", "threading"]
    proc = subprocess.run([sys.executable, "-B", "-X", "importtime", "-c", "import image_critic"], cwd=WS,
                          capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME=str(tmp_path)))
    assert proc.returncode == 0, proc.stderr
    imported = set(line.rsplit("|", 1)[1].strip().split(".")[0] for line in proc.stderr.splitlines()
                   if line.startswith("import time:") and line.count("|") == 2)
    assert "image_critic" in imported
    assert not imported & {"character_dataset", "PIL", "psutil"}, sorted(imported)
    with open(os.path.join(WS, "bin", "image-critic"), encoding="utf-8") as f:
        cli = f.read()
    assert re.findall(r"^(?:import|from)\s+([A-Za-z_][\w.]*)", cli, re.M) == [
        "argparse", "json", "os", "sys", "image_critic"]
    assert os.stat(os.path.join(WS, "bin", "image-critic")).st_mode & 0o111 == 0o111


# --- ICL: the critic log (image_critic module docstring) and bin/image-critic log ---------------------------------

TS_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
RUN_RE = re.compile(r"^\d{8}T\d{6}Z-%d-\d+$" % os.getpid())
STARTED = "started with bin/story-server-restore mlx-vision --wait"
STOPPED_0 = "bin/story-server stop exited 0"
REDO_DOWN = "stopped for the Qwen redo"
UNPARSEABLE = "unparseable: no JSON object found in text"


def _log_path(env):
    return os.path.join(env.work, "critic", "critic-log.jsonl")


def _raw_events(env):
    with open(_log_path(env), encoding="utf-8") as f:
        text = f.read()
    assert text.endswith("\n")
    return [json.loads(line) for line in text.splitlines()]


def _events(env):
    """The critic log of env's newest work dir: one run, each line's ts, run and timings checked, then removed."""
    events = _raw_events(env)
    assert len(set(e["run"] for e in events)) == 1
    for e in events:
        assert list(e)[:3] == ["ts", "run", "event"], e
        assert TS_RE.match(e.pop("ts")) and RUN_RE.match(e.pop("run")), e
        for key in ("seconds", "memory_wait_seconds"):
            if key in e:
                assert isinstance(e.pop(key), float), e
    return events


def _logs(root):
    return [os.path.join(d, name) for d, _dirs, names in os.walk(root) for name in names if name == "critic-log.jsonl"]


def _v(score, defects=(), reason="r"):
    """A parsed verdict."""
    return {"score": score, "defects": list(defects), "reason": reason}


def _start(jobs, rounds=2, state="STOPPED"):
    return {"event": "run_start", "model_id": "qwen21-q4", "rounds": rounds, "pass_score": 7, "judge_with_seed": False,
            "judge_prompt": JUDGE_PROMPT, "jobs": [{"n": j["n"], "seed": j["seed"], "output_path": j["output_path"],
                                                     "source": j["source"]} for j in jobs],
            "width": 64, "height": 64, "vlm_original_state": state}


def _vlm(action, detail):
    return {"event": "vlm", "action": action, "detail": detail}


def _judge(n, r, path, seed, replies, v=None, error=None):
    return {"event": "judge", "n": n, "round": r, "attempt_file": path, "seed": seed, "replies": replies,
            "verdict": v, "error": error}


def _decision(n, r, score, previous, became, status, installed_path=None):
    return {"event": "decision", "n": n, "round": r, "score": score, "previous_best_score": previous,
            "became_best": became, "installed": installed_path is not None, "installed_path": installed_path,
            "status_after": status}


def _not_judged(n, r, reason):
    return {"event": "not_judged", "n": n, "round": r, "reason": reason}


def _end(summary, counts, redo_runs, interrupted=False):
    return {"event": "run_end", "summary": [{"n": n, "status": status, "score": score, "winning_round": won,
                                             "seed_used": seed} for n, status, score, won, seed in summary],
            "counts": dict(zip(("passed", "flagged", "unjudged"), counts)), "redo_rounds_run": redo_runs,
            "interrupted": interrupted}


def test_icl1_every_image_passes_in_round_0(env):
    jobs = env.jobs(2)
    for job in jobs:
        env.cd.replies[job["output_path"]] = [verdict(8)]
    env.run(jobs)
    assert _events(env) == [
        _start(jobs), _vlm("up", STARTED),
        _judge(1, 0, jobs[0]["output_path"], 11, [verdict(8)], _v(8)), _decision(1, 0, 8, None, True, "passed"),
        _judge(2, 0, jobs[1]["output_path"], 12, [verdict(8)], _v(8)), _decision(2, 0, 8, None, True, "passed"),
        _vlm("restore", STOPPED_0),
        _end([(1, "passed", 8, 0, 11), (2, "passed", 8, 0, 12)], (2, 0, 0), 0)]


def test_icl2_a_redo_that_wins(env):
    (job,) = env.jobs(1)
    seed = ic.critic_seed(11, 1, 1)
    r1 = env.attempt(job, 1)
    env.cd.replies.update({job["output_path"]: [verdict(3, ["fused left hand"])], r1: [verdict(8, [], "fixed")]})
    env.run([job])
    assert _events(env) == [
        _start([job]), _vlm("up", STARTED),
        _judge(1, 0, job["output_path"], 11, [verdict(3, ["fused left hand"])], _v(3, ["fused left hand"])),
        _decision(1, 0, 3, None, True, "redo"),
        _vlm("down", REDO_DOWN),
        {"event": "redo_start", "round": 1, "jobs": [1], "seeds": {"1": seed}},
        {"event": "redo_end", "round": 1, "results": {"1": "ok"}, "failure": None},
        _vlm("up", STARTED),
        _judge(1, 1, r1, seed, [verdict(8, [], "fixed")], _v(8, [], "fixed")),
        _decision(1, 1, 8, 3, True, "passed", job["output_path"]),
        _vlm("restore", STOPPED_0),
        _end([(1, "passed", 8, 1, seed)], (1, 0, 0), 1)]


def test_icl3_a_redo_that_loses_and_a_blocked_redo(env):
    jobs = env.jobs(2)
    one, two = jobs
    s1, s2 = ic.critic_seed(11, 1, 1), ic.critic_seed(12, 1, 2)
    env.qe.outcomes[(2, s2)] = "blocked"
    env.cd.replies.update({one["output_path"]: [verdict(3, ["x"])], two["output_path"]: [verdict(4, ["y"])],
                           env.attempt(one, 1): [verdict(2, ["z"])]})
    env.run(jobs, rounds=1)
    assert _read(one["output_path"]) == b"img:1:11"
    assert _events(env) == [
        _start(jobs, rounds=1), _vlm("up", STARTED),
        _judge(1, 0, one["output_path"], 11, [verdict(3, ["x"])], _v(3, ["x"])),
        _decision(1, 0, 3, None, True, "redo"),
        _judge(2, 0, two["output_path"], 12, [verdict(4, ["y"])], _v(4, ["y"])),
        _decision(2, 0, 4, None, True, "redo"),
        _vlm("down", REDO_DOWN),
        {"event": "redo_start", "round": 1, "jobs": [1, 2], "seeds": {"1": s1, "2": s2}},
        {"event": "redo_end", "round": 1, "results": {"1": "ok", "2": "blocked"}, "failure": None},
        _vlm("up", STARTED),
        _judge(1, 1, env.attempt(one, 1), s1, [verdict(2, ["z"])], _v(2, ["z"])),
        _decision(1, 1, 2, 3, False, "flagged"),
        _vlm("restore", STOPPED_0),
        _end([(1, "flagged", 3, 0, 11), (2, "flagged", 4, 0, 12)], (0, 2, 0), 1)]


def test_icl4_rejected_replies_are_logged_raw(env):
    jobs = env.jobs(2)
    long_defect, long_reason = "a badly fused left hand " * 4, "word " * 80
    good = json.dumps({"score": 8, "defects": [long_defect], "reason": long_reason})
    env.cd.replies.update({jobs[0]["output_path"]: ["<think>hmm</think> no json", good],
                           jobs[1]["output_path"]: ["nope", "still nope"]})
    env.run(jobs)
    parsed = ic.parse_verdict(good)
    assert (len(parsed["defects"][0]), len(parsed["reason"])) == (60, 300)
    assert _events(env) == [
        _start(jobs), _vlm("up", STARTED),
        _judge(1, 0, jobs[0]["output_path"], 11, ["<think>hmm</think> no json", good], parsed),
        _decision(1, 0, 8, None, True, "passed"),
        _judge(2, 0, jobs[1]["output_path"], 12, ["nope", "still nope"], None, UNPARSEABLE),
        _not_judged(2, 0, UNPARSEABLE),
        _vlm("restore", STOPPED_0),
        _end([(1, "passed", 8, 0, 11), (2, "unjudged", None, None, 12)], (1, 0, 1), 0)]
    img = os.path.join(env.tmp, "edit.png")
    env.cd.replies[img] = ["x", verdict(9)]
    trace = []
    assert ic.judge_image(img, trace=trace) == _v(9) and trace == ["x", verdict(9)]
    env.cd.replies[img], env.cd.calls, trace = [OSError("refused")], {}, []
    with pytest.raises(ic.VLMUnavailable):
        ic.judge_image(img, trace=trace)
    assert trace == []


def test_icl5_the_vlm_is_unavailable_or_hands_off(env):
    jobs = env.jobs(2, "a")
    env.cd.restore_rc = 1
    env.run(jobs)
    reason = "bin/story-server-restore mlx-vision --wait exited 1"
    assert _events(env) == [
        _start(jobs), _vlm("unavailable", reason), _not_judged(1, 0, reason), _not_judged(2, 0, reason),
        _vlm("restore", STOPPED_0),
        _end([(1, "unjudged", None, None, 11), (2, "unjudged", None, None, 12)], (0, 0, 2), 0)]
    env.cd.restore_rc = 0
    jobs = env.jobs(2, "b")
    env.cd.replies.update({jobs[0]["output_path"]: [OSError("connection refused")],
                           jobs[1]["output_path"]: [verdict(9)]})
    env.run(jobs)
    reason = "VLM request failed: OSError: connection refused"
    assert _events(env) == [
        _start(jobs), _vlm("up", STARTED),
        _judge(1, 0, jobs[0]["output_path"], 11, [], None, reason), _vlm("unavailable", reason),
        _not_judged(1, 0, reason), _not_judged(2, 0, reason),
        _vlm("restore", STOPPED_0),
        _end([(1, "unjudged", None, None, 11), (2, "unjudged", None, None, 12)], (0, 0, 2), 0)]
    jobs = env.jobs(2, "c")
    env.cd.state = "SERVING text"
    env.run(jobs)
    assert _events(env) == [
        _start(jobs, state="SERVING text"), _vlm("hands_off", HANDS_OFF),
        _not_judged(1, 0, HANDS_OFF), _not_judged(2, 0, HANDS_OFF),
        _end([(1, "unjudged", None, None, 11), (2, "unjudged", None, None, 12)], (0, 0, 2), 0)]


def test_icl6_an_interrupt_ends_the_log_with_run_end_interrupted(env):
    jobs = env.jobs(2, "a")
    two = jobs[1]
    seed = ic.critic_seed(12, 1, 2)
    env.cd.replies.update({jobs[0]["output_path"]: [verdict(8)], two["output_path"]: [verdict(3)],
                           env.attempt(two, 1): [KeyboardInterrupt()]})
    with pytest.raises(KeyboardInterrupt):
        env.run(jobs)
    assert _events(env) == [
        _start(jobs), _vlm("up", STARTED),
        _judge(1, 0, jobs[0]["output_path"], 11, [verdict(8)], _v(8)), _decision(1, 0, 8, None, True, "passed"),
        _judge(2, 0, two["output_path"], 12, [verdict(3)], _v(3)), _decision(2, 0, 3, None, True, "redo"),
        _vlm("down", REDO_DOWN),
        {"event": "redo_start", "round": 1, "jobs": [2], "seeds": {"2": seed}},
        {"event": "redo_end", "round": 1, "results": {"2": "ok"}, "failure": None},
        _vlm("up", STARTED),
        _vlm("restore", "interrupted; bin/story-server stop started in its own session"),
        _end([(1, "passed", 8, 0, 11), (2, "flagged", 3, 0, 12)], (1, 1, 0), 1, interrupted=True)]
    jobs = env.jobs(1, "b")
    env.cd.replies[jobs[0]["output_path"]] = [verdict(8)]

    def broken(n, block):
        raise RuntimeError("record write failed")

    with pytest.raises(RuntimeError, match="^record write failed$"):
        env.run(jobs, on_verdict=broken)
    assert [e["event"] for e in _events(env)] == ["run_start", "vlm", "judge", "decision", "vlm"]


def test_icl7_a_second_run_appends(env):
    jobs = env.jobs(1)
    env.cd.replies[jobs[0]["output_path"]] = [verdict(8), verdict(9)]
    env.run(jobs)
    first = _read(_log_path(env))
    env.run(jobs)
    both = _read(_log_path(env))
    assert both.startswith(first) and len(both) > len(first)
    events = _raw_events(env)
    a, b = events[0]["run"], events[-1]["run"]
    assert a != b and RUN_RE.match(a) and RUN_RE.match(b)
    assert [e["run"] for e in events] == [a] * 6 + [b] * 6
    assert [e["event"] for e in events[6:]] == ["run_start", "vlm", "judge", "decision", "vlm", "run_end"]
    assert events[8]["verdict"]["score"] == 9


def test_icl8_a_log_that_cannot_be_written_changes_nothing(env, monkeypatch, capsys):
    def run(sub):
        jobs = env.jobs(2, sub)
        env.cd.replies.update({jobs[0]["output_path"]: [verdict(3, ["x"])], jobs[1]["output_path"]: [verdict(8)],
                               env.attempt(jobs[0], 1): [verdict(9)]})
        del env.verdicts[:]
        del env.bests[:]
        got = env.run(jobs)
        outcome = ([(r["n"], r["status"]) for r in got[0]], got[1], list(env.verdicts), [n for n, _p in env.bests],
                   [_read(j["output_path"]) for j in jobs])
        return outcome, _lines(capsys)

    def refuse(*args, **kwargs):
        raise OSError("disk full")

    want, want_out = run("a")
    assert os.path.isfile(_log_path(env)) and want[3] == [1]
    with monkeypatch.context() as m:
        m.setattr(ic, "open", refuse, raising=False)
        got, out = run("b")
    warning = ("critic: warning: cannot write the critic log %s (OSError: disk full); continuing without it"
               % _log_path(env))
    assert got == want and not os.path.exists(_log_path(env))
    assert out.count(warning) == 1 and [line for line in out if line != warning] == want_out
    with monkeypatch.context() as m:
        m.setattr(os, "fsync", refuse)
        got, out = run("c")
    warning = ("critic: warning: cannot write the critic log %s (OSError: disk full); continuing without it"
               % _log_path(env))
    assert got == want
    assert out.count(warning) == 1 and [line for line in out if line != warning] == want_out
    assert [e["event"] for e in _raw_events(env)] == ["run_start"]


def test_icl9_no_log_without_a_judge_phase(env):
    jobs = env.jobs(2, "a")
    env.qe.failure[0] = "Fake child exited 1: boom"
    env.run(jobs)
    jobs = env.jobs(2, "b")
    env.qe.outcomes.update({(1, 11): "blocked", (2, 12): "blocked"})
    env.run(jobs)
    (img,) = _files(env, "edit.png")
    env.cd.up = True
    env.cd.replies[img] = [verdict(8), verdict(8)]
    ic.judge_image(img)
    assert _cli().main(["score", img]) == 0
    assert _logs(env.tmp) == []


RUN_A = "20261128T100000Z-100-1"
RUN_B = "20261128T101500Z-200-1"
RUN_C = "20261128T103000Z-300-1"
HAND_SPACED = ('{"run": "%s",   "ts": "2026-11-28T10:15:20Z", "event": "redo_end", "round": 1, '
               '"results": {"2": "blocked", "1": "ok", "4": "ok"}, "failure": null}' % RUN_B)


def _fixture_lines():
    """A critic log of three runs as CriticLog writes them; run B's redo_end line is HAND_SPACED (other key order and
    spacing), so a passthrough that re-encodes would change it."""
    def ev(ts, run, event, **fields):
        record = {"ts": "2026-11-28T" + ts + "Z", "run": run, "event": event}
        record.update(fields)
        return json.dumps(record)

    def job(n, seed, d, name="cand_%02d"):
        return {"n": n, "seed": seed, "output_path": "/w/%s/%s.png" % (d, name % n),
                "source": "/w/%s/work/source.png" % d}

    def start(ts, run, rounds, jobs, state):
        return ev(ts, run, "run_start", model_id="qwen21-q4", rounds=rounds, pass_score=7, judge_with_seed=False,
                  judge_prompt=JUDGE_PROMPT, jobs=jobs, width=1024, height=576, vlm_original_state=state)

    def judge(ts, run, n, r, path, seed, seconds, replies, v=None, error=None):
        return ev(ts, run, "judge", n=n, round=r, attempt_file=path, seed=seed, seconds=seconds, replies=replies,
                  verdict=v, error=error)

    def decision(ts, run, n, r, score, previous, became, status, installed_path=None):
        return ev(ts, run, "decision", n=n, round=r, score=score, previous_best_score=previous, became_best=became,
                  installed=installed_path is not None, installed_path=installed_path, status_after=status)

    def vlm(ts, run, action, detail):
        return ev(ts, run, "vlm", action=action, detail=detail)

    def end(ts, run, summary, counts, redo_runs, seconds, interrupted=False):
        return ev(ts, run, "run_end", summary=[{"n": n, "status": status, "score": score, "winning_round": won,
                                                "seed_used": seed} for n, status, score, won, seed in summary],
                  counts=dict(zip(("passed", "flagged", "unjudged"), counts)), redo_rounds_run=redo_runs,
                  interrupted=interrupted, seconds=seconds)

    a, b, c = RUN_A, RUN_B, RUN_C
    down3 = "bin/story-server stop exited 3"
    lost = "VLM request failed: OSError: connection refused"
    return [
        start("10:00:00", a, 2, [job(1, 11, "a")], "STOPPED"),
        vlm("10:00:01", a, "up", STARTED),
        judge("10:00:05", a, 1, 0, "/w/a/cand_01.png", 11, 2.5, [verdict(3, ["extra finger"], "Six fingers.")],
              _v(3, ["extra finger"], "Six fingers.")),
        decision("10:00:05", a, 1, 0, 3, None, True, "redo"),
        vlm("10:00:06", a, "down", down3),
        ev("10:00:06", a, "redo_end", round=1, results={}, failure="not run: " + down3),
        vlm("10:00:07", a, "restore", STOPPED_0),
        end("10:00:07", a, [(1, "flagged", 3, 0, 11)], (0, 1, 0), 0, 7.25),
        start("10:15:00", b, 1, [job(1, 11, "b"), job(2, 12, "b"), job(3, 13, "b"), job(4, 14, "b")],
              "SERVING mlx-vision"),
        vlm("10:15:00", b, "up", "already serving"),
        judge("10:15:03", b, 1, 0, "/w/b/cand_01.png", 11, 3.0, [verdict(3, ["fused left hand"], "One hand is fused.")],
              _v(3, ["fused left hand"], "One hand is fused.")),
        decision("10:15:03", b, 1, 0, 3, None, True, "redo"),
        judge("10:15:06", b, 2, 0, "/w/b/cand_02.png", 12, 2.75, [verdict(4, ["melted arm"], "")],
              _v(4, ["melted arm"], "")),
        decision("10:15:06", b, 2, 0, 4, None, True, "redo"),
        judge("10:15:12", b, 3, 0, "/w/b/cand_03.png", 13, 6.5, ["no json", "still no json"], None, UNPARSEABLE),
        ev("10:15:12", b, "not_judged", n=3, round=0, reason=UNPARSEABLE),
        judge("10:15:15", b, 4, 0, "/w/b/cand_04.png", 14, 2.0, [verdict(5, ["warped face"], "The face is warped.")],
              _v(5, ["warped face"], "The face is warped.")),
        decision("10:15:15", b, 4, 0, 5, None, True, "redo"),
        vlm("10:15:16", b, "down", REDO_DOWN),
        ev("10:15:17", b, "redo_start", round=1, jobs=[1, 2, 4], seeds={"1": 1111, "2": 2222, "4": 4444},
           memory_wait_seconds=0.5),
        HAND_SPACED,
        vlm("10:16:00", b, "up", STARTED),
        judge("10:16:04", b, 1, 1, "/w/b/work/critic/cand_01.r1.png", 1111, 4.0, ["nope", verdict(8, [], "Fixed.")],
              _v(8, [], "Fixed.")),
        decision("10:16:04", b, 1, 1, 8, 3, True, "passed", "/w/b/cand_01.png"),
        judge("10:16:07", b, 4, 1, "/w/b/work/critic/cand_04.r1.png", 4444, 3.25, [verdict(3, ["x"], "Worse.")],
              _v(3, ["x"], "Worse.")),
        decision("10:16:07", b, 4, 1, 3, 5, False, "flagged"),
        vlm("10:16:08", b, "restore", "bin/story-server-restore mlx-vision started in the background"),
        end("10:16:08", b, [(1, "passed", 8, 1, 1111), (2, "flagged", 4, 0, 12), (3, "unjudged", None, None, 13),
                            (4, "flagged", 5, 0, 14)], (1, 2, 1), 1, 68.5),
        start("10:30:00", c, 2, [job(1, 5, "c", "panel_%02d"), job(2, 5, "c", "panel_%02d"),
                                 job(3, 5, "c", "panel_%02d")], "STOPPED"),
        vlm("10:30:01", c, "up", STARTED),
        judge("10:30:03", c, 1, 0, "/w/c/panel_01.png", 5, 1.25, [verdict(2, ["doubled face", "extra arm"],
                                                                          "Two faces.")],
              _v(2, ["doubled face", "extra arm"], "Two faces.")),
        decision("10:30:03", c, 1, 0, 2, None, True, "redo"),
        judge("10:30:05", c, 2, 0, "/w/c/panel_02.png", 5, 0.75, [], None, lost),
        vlm("10:30:05", c, "unavailable", lost),
        ev("10:30:05", c, "not_judged", n=2, round=0, reason=lost),
        ev("10:30:05", c, "not_judged", n=3, round=0, reason=lost),
    ]


GOLDEN_A = [
    "run %s (2026-11-28T10:00:00Z): model qwen21-q4, 1024x576, up to 2 redo round(s), pass score 7, judge with seed "
    "no, story server was STOPPED" % RUN_A,
    "job 1: seed 11 -> /w/a/cand_01.png",
    "  round 0: score 3: extra finger -- Six fingers. (2.5 s)",
    "  round 0: decision redo (new best)",
    "  final: flagged, score 3 from round 0, seed 11",
    "redo round 1: not run: bin/story-server stop exited 3",
    "vlm: up: started with bin/story-server-restore mlx-vision --wait",
    "vlm: down: bin/story-server stop exited 3",
    "vlm: restore: bin/story-server stop exited 0",
    "end: 0 passed, 1 flagged, 0 unjudged; 0 redo round(s) run; 7.25 s",
]
GOLDEN_B = [
    "run %s (2026-11-28T10:15:00Z): model qwen21-q4, 1024x576, up to 1 redo round(s), pass score 7, judge with seed "
    "no, story server was SERVING mlx-vision" % RUN_B,
    "job 1: seed 11 -> /w/b/cand_01.png",
    "  round 0: score 3: fused left hand -- One hand is fused. (3.0 s)",
    "  round 0: decision redo (new best)",
    "  round 1: redo with seed 1111: ok",
    "  round 1: score 8: no defect named -- Fixed. (4.0 s, 2 replies)",
    "  round 1: decision passed (new best, installed)",
    "  final: passed, score 8 from round 1, seed 1111",
    "job 2: seed 12 -> /w/b/cand_02.png",
    "  round 0: score 4: melted arm -- - (2.75 s)",
    "  round 0: decision redo (new best)",
    "  round 1: redo with seed 2222: blocked",
    "  final: flagged, score 4 from round 0, seed 12",
    "job 3: seed 13 -> /w/b/cand_03.png",
    "  round 0: judge failed: unparseable: no JSON object found in text (6.5 s, 2 replies)",
    "  final: unjudged, seed 13",
    "job 4: seed 14 -> /w/b/cand_04.png",
    "  round 0: score 5: warped face -- The face is warped. (2.0 s)",
    "  round 0: decision redo (new best)",
    "  round 1: redo with seed 4444: ok",
    "  round 1: score 3: x -- Worse. (3.25 s)",
    "  round 1: decision flagged (best stays 5)",
    "  final: flagged, score 5 from round 0, seed 14",
    "redo round 1: jobs 1, 2, 4; waited 0.5 s for memory; failure: none",
    "vlm: up: already serving",
    "vlm: down: stopped for the Qwen redo",
    "vlm: up: started with bin/story-server-restore mlx-vision --wait",
    "vlm: restore: bin/story-server-restore mlx-vision started in the background",
    "end: 1 passed, 2 flagged, 1 unjudged; 1 redo round(s) run; 68.5 s",
]
GOLDEN_C = [
    "run %s (2026-11-28T10:30:00Z): model qwen21-q4, 1024x576, up to 2 redo round(s), pass score 7, judge with seed "
    "no, story server was STOPPED" % RUN_C,
    "job 1: seed 5 -> /w/c/panel_01.png",
    "  round 0: score 2: doubled face; extra arm -- Two faces. (1.25 s)",
    "  round 0: decision redo (new best)",
    "job 2: seed 5 -> /w/c/panel_02.png",
    "  round 0: judge failed: VLM request failed: OSError: connection refused (0.75 s, 0 replies)",
    "job 3: seed 5 -> /w/c/panel_03.png",
    "  round 0: not judged: VLM request failed: OSError: connection refused",
    "vlm: up: started with bin/story-server-restore mlx-vision --wait",
    "vlm: unavailable: VLM request failed: OSError: connection refused",
    "end: no run_end line (the run did not finish)",
]


def _write_log(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in lines))


def _fixture_log(env):
    """The fixture log at <tmp>/fixture/critic/critic-log.jsonl; returns its critic dir."""
    critic = os.path.join(env.tmp, "fixture", "critic")
    os.makedirs(critic)
    _write_log(os.path.join(critic, "critic-log.jsonl"), _fixture_lines())
    return critic


def test_icl10_the_log_reader_timeline(env, capsys):
    cli = _cli()
    critic = _fixture_log(env)
    assert cli.main(["log", critic]) == 0
    assert capsys.readouterr().out.splitlines() == GOLDEN_C
    assert cli.main(["log", os.path.join(critic, "critic-log.jsonl"), "--run", RUN_B]) == 0
    assert capsys.readouterr().out.splitlines() == GOLDEN_B
    assert cli.main(["log", critic, "--run", RUN_A]) == 0
    assert capsys.readouterr().out.splitlines() == GOLDEN_A
    assert env.log == []


def test_icl11_run_filter_and_json_passthrough(env, capsys):
    cli = _cli()
    critic = _fixture_log(env)
    lines = _fixture_lines()

    def of(run):
        return [line for line in lines if json.loads(line)["run"] == run]

    assert [len(of(run)) for run in (RUN_A, RUN_B, RUN_C)] == [8, 20, 8] and len(lines) == 36
    assert cli.main(["log", critic, "--json"]) == 0
    assert capsys.readouterr().out.splitlines() == of(RUN_C)
    assert cli.main(["log", critic, "--run", RUN_B, "--json"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == of(RUN_B) and HAND_SPACED in out
    assert cli.main(["log", critic, "--json", "--run", RUN_A]) == 0
    assert capsys.readouterr().out == "".join(line + "\n" for line in of(RUN_A))


def test_icl12_the_log_reader_errors(env, capsys):
    cli = _cli()
    critic = os.path.join(env.tmp, "critic")
    os.makedirs(critic)
    path = os.path.join(critic, "critic-log.jsonl")
    missing = os.path.join(env.tmp, "nope.jsonl")
    for arg, named in ((critic, path), (missing, missing)):
        assert cli.main(["log", arg]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err == "Error: no critic log at %s\n" % named
    lines = _fixture_lines()
    not_event = 'is not a critic log event (no "run" or "event")'
    for bad, number, why in ((lines[:2] + ["not json{"] + lines[2:], 3,
                              "is not valid JSON: Expecting value: line 1 column 1 (char 0)"),
                             (lines[:4] + ["", "[1, 2]"], 6, not_event),
                             ([lines[0], '{"run": "x"}'], 2, not_event),
                             ([lines[0], '{"run": 7, "event": "vlm"}'], 2, not_event)):
        _write_log(path, bad)
        assert cli.main(["log", critic]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err == "Error: %s line %d %s\n" % (path, number, why)
    _write_log(path, ["", "  "])
    assert cli.main(["log", path]) == 2
    assert capsys.readouterr().err == "Error: %s has no critic log events\n" % path
    _write_log(path, lines)
    assert cli.main(["log", path, "--run", "nope"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "Error: no run nope in %s; its runs: %s, %s, %s\n" % (
        path, RUN_A, RUN_B, RUN_C)
    assert env.log == []


def test_icl13_the_score_subcommand_is_unchanged(env, capsys):
    cli = _cli()
    a, b = _files(env, "a.png", "b.png")
    env.cd.up = True
    env.cd.replies.update({a: [verdict(8, ["small hand"], "fine")], b: [verdict(4, [], "")]})
    assert cli.main(["score", a, b]) == 0
    assert capsys.readouterr().out.splitlines() == ["%s: score 8 PASS: small hand -- fine" % a,
                                                    "%s: score 4 FAIL: no defect named -- -" % b,
                                                    "pass score 7: 1 pass, 1 fail, 0 unjudged"]
    assert cli.main(["score", a, "--pass-score", "0"]) == 2
    assert capsys.readouterr().err == "Error: --pass-score must be an integer from 1 to 10\n"
    for argv in (["score", a, "--run", "x"], ["log"], ["log", a, "--seed", b]):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        assert e.value.code == 2
    capsys.readouterr()
    assert _logs(env.tmp) == []


# --- review fixes: handler restore, torn log lines, unencodable fields -----------------------------------------------

def test_icl_i1_handlers_are_restored_when_log_end_is_interrupted(env, monkeypatch):
    sigs = (signal.SIGTERM, signal.SIGHUP)
    originals = [signal.signal(sig, signal.SIG_DFL) for sig in sigs]
    try:
        real_write = ic.CriticLog.write

        def write(self, event, **fields):
            if event == "run_end":
                raise KeyboardInterrupt
            return real_write(self, event, **fields)

        monkeypatch.setattr(ic.CriticLog, "write", write)
        jobs = env.jobs(1)
        env.cd.replies[jobs[0]["output_path"]] = [verdict(8)]
        with pytest.raises(KeyboardInterrupt):
            env.run(jobs)
        assert [signal.getsignal(sig) for sig in sigs] == [signal.SIG_DFL, signal.SIG_DFL]
    finally:
        for sig, previous in zip(sigs, originals):
            signal.signal(sig, previous)


def test_icl_i2_a_torn_last_line_stays_alone(env, capsys):
    cli = _cli()
    jobs = env.jobs(1)
    critic = os.path.join(env.work, "critic")
    os.makedirs(critic)
    path = os.path.join(critic, "critic-log.jsonl")
    first = json.dumps({"ts": "2026-11-28T10:00:00Z", "run": RUN_A, "event": "vlm", "action": "up", "detail": "x"})
    with open(path, "w", encoding="utf-8") as f:
        f.write(first + "\n" + '{"ts": "2026-11-28T10:00:01Z", "run": "' + RUN_A + '", "ev')
    env.cd.replies[jobs[0]["output_path"]] = [verdict(8)]
    env.run(jobs)
    lines = _read(path).decode("utf-8").split("\n")
    assert lines[0] == first and lines[1].endswith('"ev') and lines[-1] == ""
    later = lines[2:-1]
    assert len(later) == 6 and all(json.loads(line)["run"] != RUN_A for line in later)
    capsys.readouterr()
    assert cli.main(["log", critic]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("Error: %s line 2 is not valid JSON" % path)
    assert " line 3 " not in captured.err
    # a clean file gets no extra blank line
    env.cd.replies[jobs[0]["output_path"]] = [verdict(8)]
    os.remove(path)
    env.run(jobs)
    env.run(jobs)
    assert b"\n\n" not in _read(path)


def test_icl_i3_an_unencodable_field_turns_the_log_off_once(tmp_path):
    said = []
    path = str(tmp_path / "critic-log.jsonl")
    clog = ic.CriticLog(path, "r", said.append)
    clog.write("vlm", action="up", detail={1, 2})
    clog.write("vlm", action="up", detail="fine")
    assert len(said) == 1 and said[0].startswith("critic: warning: cannot write the critic log %s (TypeError: " % path)
    assert clog.dead and not os.path.exists(path)


# --- ZCT1-ZCT4 (zimage critic spec 2.2): results0, a caller-made round 0 ---------------------------------------
def _r0(jobs, statuses):
    return [{"n": j["n"], "output_path": j["output_path"], "status": s, "seconds": None}
            for j, s in zip(jobs, statuses)]


def _write_img(job):
    with open(job["output_path"], "wb") as f:
        f.write(b"img:%d" % job["n"])


def test_zct1_results0_skips_round_zero(env):
    jobs = env.jobs(3)
    for j in jobs:
        _write_img(j)
        env.cd.replies[j["output_path"]] = [verdict(9)]
    results0 = _r0(jobs, ["ok"] * 3)
    got = env.run(jobs, results0=results0)
    assert env.qe.calls == [] and env.results == []
    assert got == (results0, None) and got[0] is not results0
    assert [env.block(n)["status"] for n in (1, 2, 3)] == ["passed"] * 3


def test_zct2_results0_failed_and_blocked_are_not_judged_and_redo_runs(env):
    jobs = env.jobs(3)
    job1 = jobs[0]
    _write_img(job1)
    env.cd.replies[job1["output_path"]] = [verdict(3, ["fused hand"])]
    env.cd.replies[env.attempt(job1, 1)] = [verdict(8)]
    env.run(jobs, results0=_r0(jobs, ["ok", "blocked", "failed"]))
    assert [[j["n"] for j in c["jobs"]] for c in env.qe.calls] == [[1]]
    assert env.qe.calls[0]["jobs"][0]["seed"] == ic.critic_seed(11, 1, 1)
    assert env.qe.calls[0]["on_result"] is False
    judged = [e[1] for e in env.log if e[0] == "vlm_call"]
    assert jobs[1]["output_path"] not in judged and jobs[2]["output_path"] not in judged
    assert env.block(1)["status"] == "passed" and [n for n, _b in env.verdicts if n != 1] == []
    assert env.bests == [(1, job1["output_path"])]


def test_zct3_results0_without_ok_does_not_start_the_vlm(env, capsys):
    jobs = env.jobs(2)
    results0 = _r0(jobs, ["failed", "failed"])
    got = env.run(jobs, results0=results0)
    assert "critic: not run; no job produced an image" in _lines(capsys)
    assert not [e for e in env.log if e[0] == "restore_story_server"]
    assert got == (results0, None) and got[0] is not results0


def test_zct4_signature():
    params = inspect.signature(ic.edit_with_critic).parameters
    assert list(params)[-1] == "results0" and params["results0"].default is None
