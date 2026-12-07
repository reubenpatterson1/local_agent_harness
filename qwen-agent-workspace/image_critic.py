"""image_critic -- the local VLM judges Qwen seed edits for broken bodies, and the failures are re-edited with new
seeds (docs/superpowers/specs/2026-11-27-image-critic-design.md).

judge_image scores one picture with the local 27B VLM (bin/story-server mlx-vision, 127.0.0.1:8177) and returns
{"score": 1-10, "defects": [...], "reason": "..."}. edit_with_critic wraps qwen_edit.run_jobs: after the Qwen batch
has returned it starts the VLM, judges every ok output, stops the VLM, re-edits only the jobs scored below
PASS_SCORE with derived seeds (at most `rounds` redo batches), keeps the best-scored attempt at each job's
output_path and flags the jobs whose best attempt never passed. Qwen and the VLM are never resident together, and
the story server is left in the state the critic found it in.

Critic log: every edit_with_critic call that reaches its first judge phase appends one run to
<work_dir>/critic/critic-log.jsonl (CRITIC_LOG), one JSON object per line, each line flushed and fsync'd so an
interrupted run still leaves its events. Every line has "ts" (UTC, seconds), "run" (unique per call) and "event":
run_start, vlm, judge (with every raw VLM reply, untruncated), not_judged, decision, redo_start, redo_end and run_end.
run_end is written when the run completes and, with "interrupted": true, after a KeyboardInterrupt; any other
exception leaves no run_end. A call that judges nothing (the batch failed or no output was ok) writes nothing, and a
failed write never changes the run: CriticLog warns once with say and stops logging. bin/image-critic log reads it.

Python 3.9 and 3.13. The top level imports only the standard library; character_dataset (PIL, psutil) is imported
inside the functions that call the VLM or bin/story-server. movie_ui_server never imports this module.
"""

import glob
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import threading

PASS_SCORE = 7              # a score >= PASS_SCORE passes; calibrated live (spec ICL1)
DEFAULT_ROUNDS = 2          # redo rounds when --critic-rounds is not given
MAX_ROUNDS = 4
JUDGE_WITH_SEED = False     # edit_with_critic sends the edit alone (spec Q2); bin/image-critic --seed sends both
JUDGE_MAX_SIDE = 1024       # image_data_url's long side for a judged image
JUDGE_ATTEMPTS = 2          # one call, then one retry that quotes the rejected reply
JUDGE_MAX_TOKENS = 400
DEFECTS_MAX = 8
DEFECT_CHARS = 60
REASON_CHARS = 300
VLM_MIN_AVAIL_GIB = 28.0    # available memory awaited before the VLM starts
SEED_MAX = 2147483647
CRITIC_DIR = "critic"
CRITIC_LOG = "critic-log.jsonl"
THINK_RE = re.compile(r"(?s)<think>.*?</think>")          # bin/seam-report THINK_RE
LINE_STATES = {"passed": "ok", "flagged": "flagged", "unjudged": "unjudged"}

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
SEED_PREFACE = (
    "You get two images. The first is the photo the edit started from; the second is the picture to check. Use the "
    "first only to see what these people's bodies normally look like, and do not count differences in pose, setting, "
    "clothing or style. ")
JUDGE_SEED_PROMPT = SEED_PREFACE + JUDGE_PROMPT
JUDGE_RETRY = ("Your previous reply was rejected: %s. Previous reply: %s\n"
               "Reply again with only the JSON object: \"score\" an integer from 1 to 10, \"defects\" a list of short "
               "phrases (empty when there is none) and \"reason\" one sentence.")


class JudgeError(Exception):
    """This image could not be judged."""


class VLMUnavailable(JudgeError):
    """The VLM is not usable for any further image."""


def _cd():
    """character_dataset, imported here and only here (spec 2.1); the tests replace this function."""
    import character_dataset
    return character_dataset


def _say(text):
    print(text, flush=True)


# ---------------------------------------------------------------------------
# The critic log (module docstring)
# ---------------------------------------------------------------------------

_RUN_SEQ = [0]


def _run_id():
    """A run id unique per edit_with_critic call: the UTC time, the process id and a per-process counter."""
    import time
    _RUN_SEQ[0] += 1
    return "%s-%d-%d" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), os.getpid(), _RUN_SEQ[0])


class CriticLog(object):
    """Appends one JSON line per write(event, **fields) to path: "ts", "run" and "event" first, then the fields. The
    file is opened on the first write and every line is flushed and fsync'd. write() and close() never raise an
    Exception: the first failure is reported once with say and turns the log off for the rest of the run."""

    def __init__(self, path, run, say):
        self.path, self.run, self.say = path, run, say
        self.f = None
        self.dead = False

    def write(self, event, **fields):
        if self.dead:
            return
        try:
            import json
            import time
            record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "run": self.run, "event": event}
            record.update(fields)
            line = json.dumps(record) + "\n"
            if self.f is None:
                try:
                    with open(self.path, "rb") as g:
                        g.seek(-1, 2)
                        if g.read(1) != b"\n":
                            line = "\n" + line
                except OSError:
                    pass
                self.f = open(self.path, "a", encoding="utf-8")
            self.f.write(line)
            self.f.flush()
            os.fsync(self.f.fileno())
        except Exception as e:
            self.dead = True
            self.close()
            self.say("critic: warning: cannot write the critic log %s (%s: %s); continuing without it"
                     % (self.path, type(e).__name__, e))

    def close(self):
        f, self.f = self.f, None
        if f is not None:
            try:
                f.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Seeds, verdicts and judge_image (spec 2.2)
# ---------------------------------------------------------------------------

def critic_seed(seed, round_n, n):
    """The seed of job n's redo in round round_n: derived from the job's requested seed (the
    location_dataset.topup_seed pattern), so a rerun derives the same seeds."""
    return int(hashlib.sha256(("image-critic:%d:%d:%d" % (seed, round_n, n)).encode("ascii")).hexdigest()[:8],
               16) & SEED_MAX


def parse_verdict(reply):
    """{"score", "defects", "reason"} of one VLM reply, else ValueError naming the first problem (spec 2.2)."""
    if not isinstance(reply, str):
        raise ValueError("the reply has no text")
    d = _cd().extract_json(THINK_RE.sub("", reply))
    score = d.get("score")
    if isinstance(score, bool) or not isinstance(score, int):
        raise ValueError("score must be an integer, got %r" % (score,))
    if not 1 <= score <= 10:
        raise ValueError("score must be 1-10, got %d" % score)
    if "defects" not in d:
        raise ValueError("missing key: defects")
    defects = d["defects"]
    if not (isinstance(defects, list) and all(isinstance(x, str) for x in defects)):
        raise ValueError("defects must be a list of strings")
    cleaned = [x for x in (" ".join(x.split())[:DEFECT_CHARS] for x in defects) if x][:DEFECTS_MAX]
    r = d.get("reason")
    reason = " ".join(r.split())[:REASON_CHARS] if isinstance(r, str) else ""
    return {"score": score, "defects": cleaned, "reason": reason}


def judge_image(path, seed_path=None, trace=None, prompt=None):
    """The verdict of the picture at path (with seed_path, the edit's source, sent first): one VLM call, then one
    retry that quotes the rejected reply. JudgeError when this image cannot be judged; VLMUnavailable (a
    JudgeError) when the VLM itself failed. With trace (a list), every raw reply is appended to it as received,
    before it is parsed, so trace also holds the replies of a call that raises JudgeError. prompt, when given,
    replaces the prompt text (seed outpaint spec 2.4)."""
    cd = _cd()
    parts = [{"type": "text", "text": prompt if prompt is not None else (JUDGE_SEED_PROMPT if seed_path else JUDGE_PROMPT)}]
    for p in ([seed_path] if seed_path else []) + [path]:
        try:
            url = cd.image_data_url(p, JUDGE_MAX_SIDE)
        except Exception as e:
            raise JudgeError("cannot read %s: %s: %s" % (p, type(e).__name__, e))
        parts.append({"type": "image_url", "image_url": {"url": url}})
    reply, error = None, None
    for _attempt in range(JUDGE_ATTEMPTS):
        content = parts if error is None else parts + [{"type": "text", "text": JUDGE_RETRY % (error, reply)}]
        try:
            reply = cd.vlm_call(content, max_tokens=JUDGE_MAX_TOKENS)
        except Exception as e:
            raise VLMUnavailable("VLM request failed: %s: %s" % (type(e).__name__, e))
        if trace is not None:
            trace.append(reply)
        try:
            return parse_verdict(reply)
        except ValueError as e:
            error = e
    raise JudgeError("unparseable: %s" % error)


def vlm_ready():
    return _cd().vlm_ready()


def vlm_models_url():
    return _cd().MODELS_URL


# ---------------------------------------------------------------------------
# The VLM lifecycle (spec 2.3)
# ---------------------------------------------------------------------------

class VLMSession(object):
    """Starts the VLM for the judge phases, stops it for each Qwen redo, and returns bin/story-server to the state
    it was in before the first judge phase. A story server in any other state (text mode, FOREIGN, UNKNOWN) is left
    alone: up() then returns the hands-off reason and nothing is started or stopped."""

    def __init__(self, say):
        self.original = None
        self.hands_off = None
        self.serving = False
        self.maybe_up = False
        self.say = say
        self.log = None             # a CriticLog: up, down and restore write "vlm" events to it
        self.on_original = None     # called with the story server state when up() first reads it

    def _note(self, action, detail):
        if self.log is not None:
            self.log.write("vlm", action=action, detail=detail)

    def _unavailable(self, reason):
        self._note("unavailable", reason)
        return reason

    def up(self):
        """None when the VLM can judge, else the reason it cannot."""
        cd = _cd()
        mode = cd.VLM_SERVE_MODE
        if self.original is None:
            self.original = cd.story_server_state()
            if self.on_original is not None:
                self.on_original(self.original)
            if self.original not in ("STOPPED", "SERVING " + mode, "LOADING " + mode):
                self.hands_off = ("the story server is %s; the image critic needs it stopped or serving %s"
                                  % (self.original, mode))
                self._note("hands_off", self.hands_off)
        if self.hands_off:
            return self.hands_off
        if self.serving:
            return None
        if self.original != "STOPPED" and cd.vlm_ready():
            self.serving = self.maybe_up = True
            self._note("up", "already serving")
            return None
        self.say("critic: starting the VLM (bin/story-server-restore %s --wait)" % mode)
        if not cd.wait_for_avail(VLM_MIN_AVAIL_GIB, cd.AVAIL_WAIT_S):
            return self._unavailable("less than %g GiB available for the VLM after waiting %d s"
                                     % (VLM_MIN_AVAIL_GIB, cd.AVAIL_WAIT_S))
        self.maybe_up = True
        rc = cd.restore_story_server(wait=True)
        if rc != 0:
            return self._unavailable("bin/story-server-restore %s --wait exited %d" % (mode, rc))
        if not cd.wait_for_vlm(cd.VLM_WAIT_S):
            return self._unavailable("the VLM did not answer within %d s" % cd.VLM_WAIT_S)
        self.serving = True
        self._note("up", "started with bin/story-server-restore %s --wait" % mode)
        return None

    def down(self):
        """None when the VLM is down, else the reason it may not be."""
        if not self.maybe_up:
            return None
        self.say("critic: stopping the VLM for the Qwen redo")
        rc = _cd().story_server("stop")
        self.serving = False
        if rc != 0:
            self._note("down", "bin/story-server stop exited %d" % rc)
            return "bin/story-server stop exited %d" % rc
        self.maybe_up = False
        self._note("down", "stopped for the Qwen redo")
        return None

    def restore(self, interrupted):
        """Back to the state before the first judge phase; never raises. After an interrupt the stop runs detached
        in its own session, so it outlives the movie-ui's cancel sweep."""
        try:
            cd = _cd()
            if self.original is None or self.hands_off:
                return
            if self.original == "STOPPED":
                if not self.maybe_up:
                    return
                if interrupted:
                    sys.stderr.write("critic: interrupted; stopping the VLM in its own session\n")
                    sys.stderr.flush()
                    subprocess.Popen([cd.STORY_SERVER, "stop"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
                    self._note("restore", "interrupted; bin/story-server stop started in its own session")
                    return
                self.say("critic: stopping the VLM (it was stopped before the critic started)")
                rc = cd.story_server("stop")
                if rc != 0:
                    sys.stderr.write("critic: warning: bin/story-server stop exited %d; the VLM may still hold its "
                                     "memory\n" % rc)
                    sys.stderr.flush()
                self._note("restore", "bin/story-server stop exited %d" % rc)
                return
            if not self.serving:
                cd.restore_story_server()
                self.say("critic: restarting the VLM in the background (it was serving before the critic started)")
                self._note("restore", "bin/story-server-restore %s started in the background" % cd.VLM_SERVE_MODE)
            else:
                self._note("restore", "left serving")
        except Exception as e:
            sys.stderr.write("critic: warning: restoring the VLM failed: %s\n" % e)
            sys.stderr.flush()


# ---------------------------------------------------------------------------
# edit_with_critic (spec 2.4)
# ---------------------------------------------------------------------------

def _raise_interrupt(signum, frame):
    raise KeyboardInterrupt


def _install_interrupt_handlers():
    """Spec 2.4.6: on the main thread, SIGTERM and SIGHUP raise KeyboardInterrupt while the critic runs, when their
    handler is SIG_DFL (bin/ltx-movie installs none; bin/seed-edit's own handlers stay). Returns [(signal, the
    previous handler)] for _restore_handlers."""
    saved = []
    if threading.current_thread() is not threading.main_thread():
        return saved
    for sig in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(sig) is signal.SIG_DFL:
            saved.append((sig, signal.signal(sig, _raise_interrupt)))
    return saved


def _restore_handlers(saved):
    for sig, previous in saved:
        signal.signal(sig, previous)


def edit_with_critic(qe, model_id, loras, jobs, width, height, skill, work_dir, rounds=DEFAULT_ROUNDS, total=None,
                     on_result=None, on_verdict=None, on_best=None, noun="job", tag="seed-edit", say=None, judge=None,
                     results0=None):
    """(results, failure) of round 0, exactly as qe.run_jobs returns them; between Qwen batches the VLM judges every
    ok output, the jobs scored below PASS_SCORE are re-edited with critic_seed seeds (at most rounds redo batches)
    and each job's output_path ends as its best-scored attempt (spec 2.4). on_result goes to the round-0 run_jobs
    only; on_verdict(n, block) is called whenever job n's critic block changes; on_best(n, output_path) after a
    better redo attempt replaced output_path. qe is the caller's qwen_edit module; jobs are not changed. The run is
    appended to the critic log, CRITIC_DIR/CRITIC_LOG under work_dir (module docstring). judge(path, job), when
    given, replaces judge_image and returns the same verdict dict or raises the same errors (seed outpaint spec 2.4);
    the log then holds no raw replies for it. results0, when given, is round 0's results list already made by the
    caller (zimage critic spec 2.2): run_jobs is not called for round 0, on_result is never called, and the returned
    results are a copy of results0 with failure None."""
    import time
    say = _say if say is None else say
    total = len(jobs) if total is None else total

    def plural(k):
        return noun if k == 1 else noun + "s"

    if results0 is None:
        results, failure = qe.run_jobs(model_id, loras, jobs, width, height, skill, work_dir, on_result=on_result,
                                       noun=noun)
    else:
        results, failure = [dict(r) for r in results0], None
    if failure is not None:
        say("critic: not run; the %s batch failed" % noun)
        return results, failure
    ok = [r["n"] for r in results if r["status"] == "ok"]
    if not ok:
        say("critic: not run; no %s produced an image" % noun)
        return results, failure
    by_n = dict((job["n"], job) for job in jobs)
    critic_dir = os.path.join(work_dir, CRITIC_DIR)
    os.makedirs(critic_dir, exist_ok=True)
    clog = CriticLog(os.path.join(critic_dir, CRITIC_LOG), _run_id(), say)
    t_start = time.monotonic()

    def stem(n):
        return os.path.splitext(os.path.basename(by_n[n]["output_path"]))[0]

    def image(n, k):
        return os.path.join(critic_dir, "%s.r%d.png" % (stem(n), k))

    def stage(n, k):
        return os.path.join(critic_dir, "%s.r%d.pending.png" % (stem(n), k))

    for n in ok:
        for old in glob.glob(os.path.join(critic_dir, stem(n) + ".r*.png")):
            os.remove(old)
    state = {}
    for n in ok:
        state[n] = {"attempts": [{"round": 0, "seed": by_n[n]["seed"], "score": None, "defects": [], "note": None}],
                    "best": None, "reason": None, "seed_used": by_n[n]["seed"], "line": None}

    def best_of(n):
        s = state[n]
        return s["attempts"][s["best"]] if s["best"] is not None else None

    def status_of(n):
        best = best_of(n)
        if best is None:
            return "unjudged"
        return "passed" if best["score"] >= PASS_SCORE else "flagged"

    def block(n):
        s, best = state[n], best_of(n)
        return {"status": status_of(n), "score": best["score"] if best else None,
                "defects": list(best["defects"]) if best else [], "reason": s["reason"], "seed_used": s["seed_used"],
                "pass_score": PASS_SCORE,
                "attempts": [dict(a, defects=list(a["defects"])) for a in s["attempts"]]}

    def verdicts(ns):
        if on_verdict is not None:
            for n in ns:
                on_verdict(n, block(n))

    def d_text(att):
        return "; ".join(att["defects"]) or "no defect named"

    def emit(n, word, detail):
        state[n]["line"] = word
        say("critic %d/%d: %s (%s)" % (n, total, word, detail))

    def ok_line(n, att):
        emit(n, "ok", "score %d, attempt %d" % (att["score"], att["round"] + 1))

    def flagged_line(n):
        best = best_of(n)
        emit(n, "flagged", "best score %d of %d attempts: %s" % (best["score"], len(state[n]["attempts"]),
                                                                  d_text(best)))

    def not_judged(n, r, reason):
        clog.write("not_judged", n=n, round=r, reason=reason)
        s = state[n]
        s["attempts"][-1]["note"] = "not judged: " + reason
        if s["best"] is None:
            s["reason"] = reason
        if r == 0:
            emit(n, "unjudged", reason)

    def install(n, k):
        out = by_n[n]["output_path"]
        shutil.copyfile(image(n, k), out + ".critic-tmp")
        os.replace(out + ".critic-tmp", out)

    session = VLMSession(say)
    session.log = clog
    logged = False

    def log_start(original):
        nonlocal logged
        logged = True
        clog.write("run_start", model_id=model_id, rounds=rounds, pass_score=PASS_SCORE,
                   judge_with_seed=JUDGE_WITH_SEED, judge_prompt=JUDGE_SEED_PROMPT if JUDGE_WITH_SEED else JUDGE_PROMPT,
                   jobs=[{"n": n, "seed": by_n[n]["seed"], "output_path": by_n[n]["output_path"],
                          "source": by_n[n].get("source")} for n in sorted(ok)],
                   width=width, height=height, vlm_original_state=original)

    session.on_original = log_start
    saved = _install_interrupt_handlers()
    redo_runs = 0

    def log_judge(n, r, path, t0, replies, v, error):
        clog.write("judge", n=n, round=r, attempt_file=path, seed=state[n]["attempts"][-1]["seed"],
                   seconds=round(time.monotonic() - t0, 2), replies=replies, verdict=v, error=error)

    def log_end(was_interrupted):
        summary = []
        for n in sorted(state):
            best = best_of(n)
            summary.append({"n": n, "status": status_of(n), "score": best["score"] if best else None,
                            "winning_round": best["round"] if best else None, "seed_used": state[n]["seed_used"]})
        words = [x["status"] for x in summary]
        clog.write("run_end", summary=summary, counts={"passed": words.count("passed"),
                                                       "flagged": words.count("flagged"),
                                                       "unjudged": words.count("unjudged")},
                   redo_rounds_run=redo_runs, interrupted=was_interrupted, seconds=round(time.monotonic() - t_start, 2))

    def judge_phase(r, phase):
        """Judge the newest attempt of every job in phase; True when the loop must stop after this phase."""
        say("critic: judging %d %s with the VLM (round %d)" % (len(phase), plural(len(phase)), r))
        reason = session.up()
        if reason is not None:
            for n in phase:
                not_judged(n, r, reason)
            verdicts(phase)
            return True
        for i, n in enumerate(phase):
            s = state[n]
            att = s["attempts"][-1]
            path = by_n[n]["output_path"] if r == 0 else image(n, r)
            replies, t0 = [], time.monotonic()
            try:
                v = (judge_image(path, by_n[n]["source"] if JUDGE_WITH_SEED else None, trace=replies) if judge is None
                     else judge(path, by_n[n]))
            except VLMUnavailable as e:
                log_judge(n, r, path, t0, replies, None, str(e))
                clog.write("vlm", action="unavailable", detail=str(e))
                for m in phase[i:]:
                    not_judged(m, r, str(e))
                verdicts(phase)
                return True
            except JudgeError as e:
                log_judge(n, r, path, t0, replies, None, str(e))
                not_judged(n, r, str(e))
                continue
            log_judge(n, r, path, t0, replies, v, None)
            att["score"], att["defects"] = v["score"], v["defects"]
            best = best_of(n)
            became = best is None or v["score"] > best["score"]
            if became:
                s["best"] = len(s["attempts"]) - 1
                s["seed_used"] = att["seed"]
                s["reason"] = v["reason"]
                if r > 0:
                    install(n, r)
                    if on_best is not None:
                        on_best(n, by_n[n]["output_path"])
                    verdicts([n])
            after = "passed" if v["score"] >= PASS_SCORE else "redo" if r < rounds else "flagged"
            clog.write("decision", n=n, round=r, score=v["score"], previous_best_score=best["score"] if best else None,
                       became_best=became, installed=became and r > 0,
                       installed_path=by_n[n]["output_path"] if became and r > 0 else None, status_after=after)
            if v["score"] >= PASS_SCORE:
                ok_line(n, att)
            elif r < rounds:
                emit(n, "redo", "score %d: %s" % (v["score"], d_text(att)))
            else:
                flagged_line(n)
        verdicts(phase)
        return False

    def redo_phase(rr, active):
        """Re-edit the active jobs with new seeds; (the jobs whose redo output is ok, stop), or (None, True) when the
        redo did not run."""
        nonlocal redo_runs
        reason = session.down()
        if reason is not None:
            say("critic: redo round %d of %d not run: %s" % (rr, rounds, reason))
            clog.write("redo_end", round=rr, results={}, failure="not run: %s" % reason)
            return None, True
        refs = max(len(by_n[n].get("sources") or [by_n[n]["source"]]) for n in active)
        t0 = time.monotonic()
        try:
            qe.wait_for_memory(qe.memory_floor(model_id, refs), qe.label(model_id), tag=tag)
        except qe.Unavailable as e:
            say("critic: redo round %d of %d not run: %s" % (rr, rounds, e))
            clog.write("redo_end", round=rr, results={}, failure="not run: %s" % e)
            return None, True
        waited = round(time.monotonic() - t0, 2)
        for n in active:
            if len(state[n]["attempts"]) == 1:
                shutil.copyfile(by_n[n]["output_path"], image(n, 0))
        redo_jobs = []
        for n in active:
            seed = critic_seed(by_n[n]["seed"], rr, n)
            redo_jobs.append(dict(by_n[n], seed=seed, stage_path=stage(n, rr), output_path=image(n, rr)))
            state[n]["attempts"].append({"round": rr, "seed": seed, "score": None, "defects": [], "note": None})
        clog.write("redo_start", round=rr, jobs=list(active),
                   seeds=dict((str(job["n"]), job["seed"]) for job in redo_jobs), memory_wait_seconds=waited)
        say("critic: redo round %d of %d: %s %s with new seeds" % (rr, rounds, plural(len(active)),
                                                                    ", ".join(str(n) for n in active)))
        try:
            res, fail = qe.run_jobs(model_id, loras, redo_jobs, width, height, skill, work_dir, noun=noun)
        except qe.Unavailable as e:
            res, fail = [], str(e)
        redo_runs += 1
        status = dict((x["n"], x["status"]) for x in res)
        clog.write("redo_end", round=rr, results=dict(
            (str(n), status.get(n) if status.get(n) in ("ok", "blocked") else "failed") for n in active), failure=fail)
        next_phase, noted = [], []
        for n in active:
            if status.get(n) == "ok":
                next_phase.append(n)
                continue
            state[n]["attempts"][-1]["note"] = ("blocked by the content screen" if status.get(n) == "blocked"
                                                else "the edit failed")
            noted.append(n)
        verdicts(noted)
        if fail is not None:
            say("critic: redo round %d failed: %s; keeping the best attempts" % (rr, fail))
            return next_phase, True
        return next_phase, False

    interrupted, done = False, False
    try:
        r, phase, stop = 0, sorted(ok), False
        while True:
            if phase:
                stop = judge_phase(r, phase) or stop
            active = sorted(n for n in state if best_of(n) is not None and best_of(n)["score"] < PASS_SCORE)
            if stop or r == rounds or not active:
                break
            phase, stop = redo_phase(r + 1, active)
            if phase is None:
                break
            r += 1
        for n in sorted(state):
            final = status_of(n)
            if state[n]["line"] == LINE_STATES[final]:
                continue
            if final == "passed":
                ok_line(n, best_of(n))
            elif final == "flagged":
                flagged_line(n)
            else:
                emit(n, "unjudged", state[n]["reason"])
        verdicts(sorted(state))
        counts = [status_of(n) for n in state]
        say("critic: done: %d passed, %d flagged, %d unjudged; %d redo round(s) run"
            % (counts.count("passed"), counts.count("flagged"), counts.count("unjudged"), redo_runs))
        done = True
        return results, failure
    except KeyboardInterrupt:
        interrupted = True
        raise
    finally:
        for path in glob.glob(os.path.join(critic_dir, "*.pending.png")):
            try:
                os.remove(path)
            except OSError:
                pass
        for job in jobs:
            try:
                os.remove(job["output_path"] + ".critic-tmp")
            except OSError:
                pass
        try:
            session.restore(interrupted)
            if logged and (done or interrupted):
                log_end(interrupted)
            clog.close()
        finally:
            _restore_handlers(saved)
