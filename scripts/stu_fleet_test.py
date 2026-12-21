#!/usr/bin/env python3
"""Regression suite for stu_fleet.py (merge hold and lock), through the bin/ wrapper.

The forge is a stand-in script (STU_FLEET_FORGE) except for one case that runs the real
stu-forge against the shared fake `gh`. Nothing touches the network or the real run home.
Run: python3 scripts/stu_fleet_test.py
"""
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "stu-fleet")
FAKE_GH = os.path.join(ROOT, "tests", "fake_gh.py")
FAILURES = []
COUNT = [0]
SLUG = "acme/app"
SHA = "a" * 40
SHA2 = "b" * 40
T0 = 1700000000


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILURES.append("%s: got %r, want %r" % (name, got, want))


TMP = tempfile.mkdtemp(prefix="stu-fleet-test-")
STATE = os.path.join(TMP, "run", "merge-hold.json")
PRS = os.path.join(TMP, "prs")
os.makedirs(PRS)
STUB = os.path.join(TMP, "forge-stub")
with open(STUB, "w") as f:
    f.write("""#!/bin/sh
# usage: pr-state --slug S --pr N ; reads $PRS/N: "STATE <s>" "LABELS <l>" lines, or "FAIL"
n=$5
file="%s/$n"
[ -f "$file" ] || { echo "ERROR not-found no such PR"; exit 3; }
if [ "$(cat "$file")" = FAIL ]; then echo "ERROR forge boom"; exit 3; fi
cat "$file"; echo OK
""" % PRS)
os.chmod(STUB, 0o755)


def pr(n, state="open", labels="merge-ok", auto="off"):
    with open(os.path.join(PRS, str(n)), "w") as f:
        f.write("STATE %s\nLABELS %s\nAUTO_MERGE %s\n" % (state, labels or "-", auto))


def pr_unreachable(n):
    with open(os.path.join(PRS, str(n)), "w") as f:
        f.write("FAIL")


def reset():
    for p in (STATE, STATE + ".lock"):
        if os.path.exists(p):
            os.remove(p)


def fleet(*args, now=T0, extra=None, cwd=None):
    env = dict(os.environ)
    env.update({"STU_FLEET_FILE": STATE, "STU_FLEET_FORGE": STUB, "STU_FLEET_NOW": str(now),
                "STU_FLEET_NO_SWEEP": "1"})  # `report` starts no sweep unless a test asks
    env.update(extra or {})
    p = subprocess.run([BIN] + list(args), capture_output=True, text=True, env=env, cwd=cwd)
    return p.returncode, p.stdout.splitlines(), p.stderr


def take(n, slug=SLUG, sha=SHA, label="merge-ok", now=T0, token="t-fixed"):
    return fleet("lock", "take", "--slug", slug, "--pr", str(n), "--sha", sha,
                 "--label", label, now=now, extra={"STU_FLEET_NONCE": token})


def state():
    with open(STATE) as f:
        return json.load(f)


def test_no_file_means_no_hold():
    reset()
    check("hold status, no file", fleet("hold", "status")[:2], (0, ["HOLD none"]))
    check("lock status, no file", fleet("lock", "status")[:2], (0, ["LOCK none"]))
    check("no file created by a read", os.path.exists(STATE), False)


def test_lock_take_basics():
    reset()
    pr(1)
    pr(2)
    check("take", take(1)[:2], (0, ["TOKEN t-fixed", "LOCK held %s#1 %s" % (SLUG, SHA)]))
    check("status shows holder", fleet("lock", "status")[1][0].startswith("LOCK %s#1" % SLUG), True)
    check("re-entrant, new sha", take(1, sha=SHA2, now=T0 + 60)[:2],
          (0, ["TOKEN t-fixed", "LOCK held %s#1 %s" % (SLUG, SHA2)]))
    st = state()["lock"]
    check("re-entry updates sha, keeps taken_at", (st["sha"], st["taken_at"]),
          (SHA2, "2023-11-14T22:13:20Z"))
    check("another PR refused", take(2)[:2],
          (11, ["REFUSED fleet-lock: held by %s#1" % SLUG]))
    check("same number, other repo refused", take(1, slug="acme/lib")[0], 11)
    check("release other PR is a no-op", fleet("lock", "release", "--pr", "2")[0], 0)
    check("lock survives the no-op", state()["lock"]["pr"], 1)
    check("release", fleet("lock", "release", "--pr", "1")[1], ["LOCK released %s#1" % SLUG])
    check("release twice", fleet("lock", "release", "--pr", "1")[0], 0)
    check("take after release", take(2)[0], 0)


def test_hold_refuses_take():
    reset()
    pr(1)
    check("hold set, nothing held", fleet("hold", "set", "--reason", "deploy freeze")[:2],
          (0, ["HOLD set deploy freeze", "DISARM none"]))
    check("take refused", take(1)[:2], (10, ["REFUSED fleet-hold: deploy freeze"]))
    check("no lock recorded", state()["lock"], None)
    check("hold status exit", fleet("hold", "status")[0], 10)
    check("clear", fleet("hold", "clear")[1], ["HOLD cleared; nothing re-armed"])
    check("hold status after clear", fleet("hold", "status")[:2], (0, ["HOLD none"]))
    check("take after clear", take(1)[0], 0)
    check("hold set needs a reason", fleet("hold", "set")[0], 2)


def test_hold_returns_holder_and_records_landing():
    reset()
    pr(7)
    pr(8)
    take(7)
    rc, out, _ = fleet("hold", "set", "--reason", "peer asked")
    check("hold set returns the holder", (rc, out[1]), (0, "DISARM %s#7 %s" % (SLUG, SHA)))
    check("holder recorded in the file", state()["hold"]["disarm"],
          {"slug": SLUG, "pr": 7, "sha": SHA})
    check("hold does not release the lock", state()["lock"]["pr"], 7)
    check("hold set again keeps the first reason",
          fleet("hold", "set", "--reason", "other")[1][0], "HOLD already set peer asked")
    pr(7, state="merged")
    # a later gate on another PR observes the holder landed during the hold
    check("take refused for the hold", take(8)[0], 10)
    got = state()
    check("lock released on observation", got["lock"], None)
    check("landed-during-hold recorded", [(e["slug"], e["pr"]) for e in got["landed_during_hold"]],
          [(SLUG, 7)])
    rc, out, _ = fleet("hold", "status")
    check("status lists it", (rc, any(l.startswith("LANDED-DURING-HOLD %s#7" % SLUG) for l in out)),
          (10, True))
    rc, out, _ = fleet("hold", "clear")
    check("clear surfaces it", any(l.startswith("LANDED-DURING-HOLD") for l in out), True)
    check("clear empties the log", state()["landed_during_hold"], [])


def test_release_landed_during_hold():
    reset()
    take(5)
    fleet("hold", "set", "--reason", "h")
    rc, out, _ = fleet("lock", "release", "--pr", "5", "--slug", SLUG, "--landed")
    check("release --landed during hold", out[0], "LANDED-DURING-HOLD %s#5" % SLUG)
    check("recorded", len(state()["landed_during_hold"]), 1)
    reset()
    take(5)
    fleet("lock", "release", "--pr", "5", "--landed")
    check("release --landed with no hold records nothing", state()["landed_during_hold"], [])
    reset()
    take(5)
    check("release with the wrong slug is a no-op",
          (fleet("lock", "release", "--pr", "5", "--slug", "acme/lib")[0], state()["lock"]["pr"]),
          (0, 5))


def test_stale_holder_released_on_the_forge():
    for why, kw in (("merged", {"state": "merged"}), ("closed", {"state": "closed"})):
        reset()
        pr(1, **kw)
        pr(2)
        take(1)
        rc, out, _ = take(2)
        check("%s holder released, new take wins" % why, (rc, out[-1].startswith("LOCK held")), (0, True))
        check("%s: note printed" % why, out[0], "LOCK released %s#1 (%s)" % (SLUG, why))
        check("%s: not a hold landing" % why, state()["landed_during_hold"], [])
    reset()
    pr(1, labels="")
    pr(2)
    take(1)
    check("fresh lock without its label is not abandoned", take(2, now=T0 + 60)[0], 11)
    check("lock older than the grace without its label is released",
          take(2, now=T0 + 1000)[0], 0)
    reset()
    pr(1, labels="", auto="on")
    pr(2)
    take(1)
    check("label gone but auto-merge still on keeps the lock", take(2, now=T0 + 99999)[0], 11)
    reset()
    pr(1, labels="")
    pr(2)
    take(1, label="")
    check("no label recorded: label check is skipped", take(2, now=T0 + 99999)[0], 11)
    reset()
    pr(1)
    pr(2)
    take(1)
    check("open and labelled holder keeps the lock", take(2, now=T0 + 99999)[0], 11)


def test_forge_unreachable_refuses():
    reset()
    pr_unreachable(1)
    pr(2)
    take(1)
    rc, out, _ = take(2)
    check("unreachable: refused, distinct code", rc, 12)
    check("unreachable: reason prefix", out[0].startswith("REFUSED fleet-lock: held by %s#1, forge" % SLUG), True)
    check("lock untouched", state()["lock"]["pr"], 1)
    os.remove(os.path.join(PRS, "1"))
    check("unknown PR is also unreachable", take(2)[0], 12)
    rc, out, _ = fleet("lock", "take", "--slug", SLUG, "--pr", "2", "--sha", SHA,
                       extra={"STU_FLEET_FORGE": os.path.join(TMP, "missing-binary")})
    check("missing forge command refuses", rc, 12)
    # with the hold set the refusal is the hold's, and nothing is assumed about the holder
    pr_unreachable(1)
    fleet("hold", "set", "--reason", "freeze")
    check("hold wins over unreachable", take(2)[:2], (10, ["REFUSED fleet-hold: freeze"]))
    check("holder kept", state()["lock"]["pr"], 1)


def test_real_forge_through_fake_gh():
    reset()
    ghdir = os.path.join(TMP, "ghbin")
    os.makedirs(ghdir, exist_ok=True)
    if not os.path.exists(os.path.join(ghdir, "gh")):
        os.symlink(FAKE_GH, os.path.join(ghdir, "gh"))
    fx = os.path.join(TMP, "fx.json")

    def doc(state, labels):
        return {"rc": 0, "json": {
            "state": state, "headRefName": "b", "headRefOid": SHA, "baseRefName": "main",
            "mergeCommit": None, "labels": [{"name": l} for l in labels],
            "autoMergeRequest": None, "url": "https://github.com/%s/pull/1" % SLUG}}
    with open(fx, "w") as f:
        json.dump({"pr view 1": doc("MERGED", ["merge-ok"])}, f)
    extra = {"PATH": ghdir + os.pathsep + os.environ["PATH"], "FAKE_GH_FIXTURES": fx,
             "FAKE_GH_STATE": os.path.join(TMP, "gh.state")}
    env = dict(os.environ)
    env.pop("STU_FLEET_FORGE", None)
    env.update(extra)
    env.update({"STU_FLEET_FILE": STATE, "STU_FLEET_NOW": str(T0)})
    take(1)
    p = subprocess.run([BIN, "lock", "take", "--slug", SLUG, "--pr", "2", "--sha", SHA],
                       capture_output=True, text=True, env=env)
    check("real stu-forge: merged holder released", (p.returncode, p.stdout.splitlines()[:1]),
          (0, ["LOCK released %s#1 (merged)" % SLUG]))


def gh_env(name, merge=None):
    """-> (run, writes): the real stu-forge over fake gh, PR 5 open and disarmed."""
    d = os.path.join(TMP, "act-" + name)
    os.makedirs(os.path.join(d, "bin"))
    os.symlink(FAKE_GH, os.path.join(d, "bin", "gh"))
    fixtures = {"pr edit 5": {"rc": 0, "stdout": ""}, "pr merge 5": merge or {"rc": 0, "stdout": ""},
                  "pr view 5": {"rc": 0, "json": {"labels": [], "autoMergeRequest": None,
                                                   "headRefName": "b"}}}
    with open(os.path.join(d, "fx"), "w") as f:
        json.dump(fixtures, f)
    env = dict(os.environ)
    env.pop("STU_FLEET_FORGE", None)
    env.update({"HOME": d, "STU_FLEET_FILE": STATE, "STU_FLEET_NOW": str(T0),
                "PATH": os.path.join(d, "bin") + os.pathsep + os.environ["PATH"],
                "FAKE_GH_FIXTURES": os.path.join(d, "fx"), "FAKE_GH_STATE": os.path.join(d, "st"),
                "FAKE_GH_LOG": os.path.join(d, "log"), "STU_FLEET_NONCE": "t-fixed"})
    open(env["FAKE_GH_LOG"], "w").close()

    def run(tool, *args):
        p = subprocess.run([os.path.join(ROOT, "bin", tool)] + list(args), capture_output=True,
                           text=True, env=env)
        return p.returncode, p.stdout.splitlines()

    def writes():
        with open(env["FAKE_GH_LOG"]) as f:
            return [l for l in f.read().splitlines()
                    if "--add-label" in l or "--match-head-commit" in l]
    return run, writes


PR5 = ("--slug", SLUG, "--pr", "5")
ACT = PR5 + ("--sha", SHA, "--method", "squash")
NEXT = ("NEXT re-gate that PR (a finished arm or merge-at settles it), or dispatch revoke-only for it, "
        "which releases the lock without --token")
UNKNOWN = ["LOCK kept %s#5 (a forge write under it has no known outcome)" % SLUG, NEXT]
TOK = ("--token", "t-fixed")
VERBS = (("arm", ("--label", "merge-ok")), ("merge-at", ()))


def test_act_after_hold_and_revoke_refuses():
    for verb, more in VERBS:
        # the lock on: take, hold set, the whole revoke-only pass, then the gate acts
        reset()
        run, writes = gh_env("race-" + verb)
        check("%s: take" % verb, run("stu-fleet", "lock", "take", *(PR5 + ("--sha", SHA)))[0], 0)
        check("%s: hold names it" % verb, run("stu-fleet", "hold", "set", "--reason", "freeze")[1][1],
              "DISARM %s#5 %s" % (SLUG, SHA))
        check("%s: hold alone refuses" % verb, run("stu-fleet", "lock", verb, *(ACT + more + TOK)),
              (10, ["REFUSED fleet-hold: freeze"]))
        check("%s: disarm" % verb, run("stu-forge", "disarm", "--label", "merge-ok", *PR5)[0], 0)
        check("%s: release" % verb, run("stu-fleet", "lock", "release", *PR5)[0], 0)
        check("%s: refused after the revoke" % verb, run("stu-fleet", "lock", verb, *(ACT + more + TOK)),
              (10, ["REFUSED fleet-hold: freeze"]))
        check("%s: lock off refuses too" % verb,
              run("stu-fleet", "lock", verb, "--no-lock", *(ACT + more))[0], 10)
        # the hold cleared again: the revoked lock still refuses
        run("stu-fleet", "hold", "clear")
        check("%s: revoked lock refuses" % verb, run("stu-fleet", "lock", verb, *(ACT + more + TOK)),
              (11, ["REFUSED fleet-lock: no longer held by %s#5 at %s" % (SLUG, SHA)]))
        run("stu-fleet", "lock", "take", *(PR5 + ("--sha", SHA2)))
        check("%s: lock at another sha refuses" % verb,
              run("stu-fleet", "lock", verb, *(ACT + more + TOK))[0], 11)
        run("stu-fleet", "lock", "release", *PR5)
        run("stu-fleet", "lock", "take", "--slug", SLUG, "--pr", "6", "--sha", SHA)
        check("%s: another holder refuses" % verb, run("stu-fleet", "lock", verb, *(ACT + more + TOK)),
              (11, ["REFUSED fleet-lock: held by %s#6" % SLUG]))
        with open(STATE, "w") as f:
            f.write("{not json")
        check("%s: unreadable state refuses" % verb,
              run("stu-fleet", "lock", verb, "--no-lock", *(ACT + more))[0], 3)
        check("%s: no refusal wrote to the forge" % verb, writes(), [])


def test_act_runs_the_verb():
    for verb, more in VERBS:
        for lock in (True, False):
            reset()
            run, writes = gh_env("ok-%s-%s" % (verb, lock))
            flags = TOK if lock else ("--no-lock",)
            if lock:
                run("stu-fleet", "lock", "take", *(PR5 + ("--sha", SHA)))
            rc, out = run("stu-fleet", "lock", verb, *(ACT + more + flags))
            check("%s lock=%s acts" % (verb, lock), (rc, out[-1]), (0, "OK"))
            check("%s lock=%s binds the sha" % (verb, lock), writes()[-1].endswith(
                "--match-head-commit " + SHA), True)
        reset()
        run, _ = gh_env("err-" + verb, {"rc": 1, "stderr": "boom"})
        rc, out = run("stu-fleet", "lock", verb, "--no-lock", *(ACT + more))
        check("%s failure passes through" % verb, (rc, out[-1].startswith("ERROR forge")), (3, True))
    run, writes = gh_env("noauto")
    reset()
    check("--no-auto labels only", (run("stu-fleet", "lock", "arm", "--label", "merge-ok", "--no-auto",
                                        "--no-lock", *ACT)[1], len(writes())),
          (["ARMED label", "OK"], 1))
    check("act needs --method", fleet("lock", "arm", "--sha", SHA, "--no-lock", *PR5)[0], 2)
    check("merge-at takes no label", fleet("lock", "merge-at", "--label", "x", *(ACT + TOK))[0], 2)
    reset()
    run, writes = gh_env("admin")
    check("merge-at --admin passes it on", (run("stu-fleet", "lock", "merge-at", "--admin", "--no-lock",
                                                 *ACT)[0], writes()[-1].endswith(" --admin")), (0, True))
    reset()
    run, writes = gh_env("no-admin")
    run("stu-fleet", "lock", "merge-at", "--no-lock", *ACT)
    check("merge-at without --admin adds none", "--admin" in writes()[-1], False)
    check("arm takes no --admin", fleet("lock", "arm", "--label", "x", "--admin", *(ACT + TOK))[0], 2)


def test_hold_waits_for_an_act_in_flight():
    """`hold set` cannot return while the forge write is running, so its DISARM is complete."""
    reset()
    started, go, done = (os.path.join(TMP, x) for x in ("act-started", "act-go", "act-done"))
    slow = os.path.join(TMP, "slow-forge")
    with open(slow, "w") as f:
        f.write("#!/bin/sh\n: > '%s'\ni=0\nwhile [ ! -e '%s' ] && [ $i -lt 300 ]; do sleep 0.1; i=$((i+1)); done\n"
                ": > '%s'\necho OK\n" % (started, go, done))
    os.chmod(slow, 0o755)
    take(5)
    env = dict(os.environ)
    env.update({"STU_FLEET_FILE": STATE, "STU_FLEET_FORGE": slow})
    for kill in (False, True):  # a killed gate does not drop the flock under a running write
        for p in (started, go, done):
            if os.path.exists(p):
                os.remove(p)
        act = subprocess.Popen([sys.executable, os.path.join(HERE, "stu_fleet.py"), "lock", "arm",
                                "--label", "merge-ok"] + list(ACT + TOK),
                               env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(300):
            if os.path.exists(started):
                break
            time.sleep(0.1)
        check("write started", os.path.exists(started), True)
        if kill:
            act.kill()
            act.wait()
        hold = subprocess.Popen([BIN, "hold", "set", "--reason", "freeze"], env=env,
                                stdout=subprocess.PIPE, text=True)
        time.sleep(1)
        check("hold waits (killed=%s)" % kill, (hold.poll(), os.path.exists(done)), (None, False))
        open(go, "w").close()
        out = hold.communicate(timeout=60)[0].splitlines()
        check("then names the armed PR", (os.path.exists(done), out[1:]),
              (True, ["DISARM %s#5 %s" % (SLUG, SHA)]))
        act.wait()
        fleet("hold", "clear")
    os.remove(go)
    rc, out, _ = fleet("lock", "arm", *(ACT + TOK + ("--label", "merge-ok")),
                       extra={"STU_FLEET_FORGE": slow, "STU_FLEET_ACT_TIMEOUT": "1"})
    check("a hung write is an error, outcome unknown, lock kept", (rc, out, state()["lock"]["pr"]),
          (3, ["ERROR forge outcome unknown, stu-forge arm timed out"], 5))
    check("a hung write drops the flock", fleet("hold", "set", "--reason", "x")[0], 0)
    reset()
    # a gate killed over a hung write: the flock stays, so hold set gives up and says so
    for p in (started, done):
        if os.path.exists(p):
            os.remove(p)
    take(5)
    act = subprocess.Popen([sys.executable, os.path.join(HERE, "stu_fleet.py"), "lock", "arm",
                            "--label", "merge-ok"] + list(ACT + TOK),
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        if os.path.exists(started) and open(STATE + ".lock").read():
            break
        time.sleep(0.1)
    act.kill()
    act.wait()
    group = open(STATE + ".lock").read().split(" ")[0]
    try:
        p = subprocess.run([BIN, "hold", "set", "--reason", "x"], capture_output=True, text=True,
                           env=dict(env, STU_FLEET_LOCK_WAIT="1"), timeout=20)
        got = (p.returncode, p.stdout, "NOTHING WAS CHANGED" in p.stderr,
               bool(group) and "kill -9 -- -%s`" % group in p.stderr)
    except subprocess.TimeoutExpired:
        got = "hold set never returned"
    check("a hung write bounds the wait", got, (3, "", True, True))
    check("nothing changed, the write untouched",
          (state()["hold"], state()["lock"]["pr"], os.path.exists(done)), (None, 5, False))
    if group:
        os.killpg(int(group), signal.SIGKILL)
    check("after the kill the hold names the PR", fleet("hold", "set", "--reason", "x")[:2],
          (0, ["HOLD set x", "DISARM %s#5 %s" % (SLUG, SHA)]))
    # release after the killed command: the gate's own token cannot free it
    check("killed command: own release keeps the lock",
          fleet("lock", "release", *(PR5 + TOK))[:2], (0, UNKNOWN))
    # way out 1: a revoke-only pass; way out 2: the next gate acts with a known outcome
    check("killed command: a revoke releases it",
          (fleet("lock", "release", *PR5)[0], state()["lock"]), (0, None))
    reset()


def test_unknown_outcome_and_ways_out():
    """stu-forge dies alone while its gh runs: gh is stopped before the flock drops."""
    for verb, more in VERBS:
        reset()
        run, _ = gh_env("orphan-" + verb)
        d = os.path.join(TMP, "act-orphan-" + verb)
        ghpid, wrote = os.path.join(d, "ghpid"), os.path.join(d, "wrote")
        gh = os.path.join(d, "bin", "gh")
        os.remove(gh)
        with open(gh, "w") as f:
            f.write("#!/bin/sh\necho $PPID > '%s.t'; mv '%s.t' '%s'\nsleep 4\n: > '%s'\n" % (
                ghpid, ghpid, ghpid, wrote))
        os.chmod(gh, 0o755)
        env = dict(os.environ)
        env.pop("STU_FLEET_FORGE", None)
        env.update({"HOME": d, "STU_FLEET_FILE": STATE, "STU_FLEET_NONCE": "t-fixed",
                    "PATH": os.path.join(d, "bin") + os.pathsep + os.environ["PATH"]})
        take(5)
        act = subprocess.Popen([BIN, "lock", verb] + list(ACT + more + TOK), env=env,
                               stdout=subprocess.PIPE, text=True)
        for _ in range(300):
            if os.path.exists(ghpid):
                break
            time.sleep(0.1)
        os.kill(int(open(ghpid).read()), signal.SIGKILL)
        out = act.communicate(timeout=60)[0].splitlines()
        check("%s: stu-forge killed alone" % verb, (act.returncode, out),
              (3, ["ERROR forge outcome unknown, stu-forge %s died" % verb]))
        check("%s: own release keeps the lock" % verb,
              fleet("lock", "release", *(PR5 + TOK))[:2], (0, UNKNOWN))
        check("%s: a hold still names it" % verb, fleet("hold", "set", "--reason", "x")[1][1:],
              ["DISARM %s#5 %s" % (SLUG, SHA)])
        time.sleep(5)
        check("%s: gh did not finish its write" % verb, os.path.exists(wrote), False)
        # the way out: re-gate. A refused re-entry keeps it, a finished act settles it
        fleet("hold", "clear")
        take(5, token="tB")
        check("%s: re-entry keeps the mark" % verb, (
            fleet("lock", "release", "--token", "tB", *PR5)[1][0].startswith("LOCK kept"),
            state()["lock"]["writing"]), (True, True))
        run, _ = gh_env("settle-" + verb, {"rc": 1, "stderr": "boom"})
        check("%s: a definite ERROR settles it" % verb, (
            run("stu-fleet", "lock", verb, "--token", "tB", *(ACT + more))[0],
            fleet("lock", "release", "--token", "tB", *PR5)[1], state()["lock"]),
            (3, ["LOCK released %s#5" % SLUG], None))
    reset()


def test_tokenless_lock_reentry():
    for way in ("act", "revoke", "grace"):
        reset()
        pr(5, labels="")
        pr(6)
        take(5)
        doc = state()
        del doc["lock"]["token"]  # as an older stu wrote it
        with open(STATE, "w") as f:
            json.dump(doc, f)
        fleet("hold", "clear")
        take(5, token="tB")
        check("tokenless re-entry: maybe armed, so kept",
              fleet("lock", "release", "--token", "tB", *PR5)[1],
              ["LOCK kept %s#5 (another gate's)" % SLUG, NEXT])
        if way == "act":
            run, _ = gh_env("old", {"rc": 1, "stderr": "boom"})
            run("stu-fleet", "lock", "merge-at", "--token", "tB", *ACT)
            fleet("lock", "release", "--token", "tB", *PR5)
        elif way == "revoke":
            fleet("lock", "release", *PR5)
        if way == "grace":  # label gone, nothing else done: another PR gets in after the grace
            check("way out: grace", take(6, now=T0 + 1000)[0], 0)
        else:
            check("way out: %s" % way, state()["lock"], None)
    reset()


def test_group_note():
    reset()
    run, _ = gh_env("note")
    take(5)
    run("stu-fleet", "lock", "merge-at", *(ACT + TOK))
    check("the note is cleared when the act ends", open(STATE + ".lock").read(), "")
    # a note whose group is alive but runs something else is never offered for a kill
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    with open(STATE + ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        held.write("%d merge-at --slug %s --pr 5" % (other.pid, SLUG))
        held.flush()
        rc, _, err = fleet("hold", "set", "--reason", "x", extra={"STU_FLEET_LOCK_WAIT": "0.5"})
    check("stale group: no kill, the holder is findable", (rc, "kill" in err, "lsof" in err),
          (3, False, True))
    other.kill()
    other.wait()
    reset()


def test_token_tells_gates_apart():
    for verb, more in VERBS:
        for sha in (SHA, SHA2):  # gate B at the same SHA as A, and at another
            reset()
            run, writes = gh_env("tok-%s-%s" % (verb, sha[0]))
            take(5, token="tA")
            fleet("hold", "set", "--reason", "x")
            fleet("lock", "release", *PR5)
            fleet("hold", "clear")
            take(5, sha=sha, token="tB")
            check("%s: the overtaken gate refuses" % verb,
                  run("stu-fleet", "lock", verb, "--token", "tA", *(ACT + more)),
                  (11, ["REFUSED fleet-lock: no longer held by %s#5 at %s" % (SLUG, SHA)]))
            check("%s: nothing written" % verb, writes(), [])
            check("%s: its release keeps the successor's lock" % verb,
                  (fleet("lock", "release", "--token", "tA", *PR5)[:2], state()["lock"]["token"]),
                  ((0, ["LOCK kept %s#5 (another gate's)" % SLUG, NEXT]), "tB"))
            check("%s: the owner's release works" % verb,
                  (fleet("lock", "release", "--token", "tB", *PR5)[0], state()["lock"]), (0, None))
    # re-entry: the older token loses; a lock whose PR the older gate armed is not released by it
    reset()
    run, _ = gh_env("reenter")
    take(5, token="tA")
    check("A arms", run("stu-fleet", "lock", "arm", "--label", "m", "--token", "tA", *ACT)[0], 0)
    take(5, token="tB")
    check("re-entry keeps the older arm's record",
          (fleet("lock", "release", "--token", "tB", *PR5)[1], state()["lock"]["acted"]),
          (["LOCK kept %s#5 (another gate's)" % SLUG, NEXT], "tA"))
    check("a hold still names it", fleet("hold", "set", "--reason", "x")[1][1],
          "DISARM %s#5 %s" % (SLUG, SHA))
    check("a revoke releases without a token",
          (fleet("lock", "release", *PR5)[0], state()["lock"]), (0, None))
    reset()
    toks = [fleet("lock", "take", "--sha", SHA, *PR5)[1][0] for _ in range(2)]
    check("every take makes a new token", toks[0] != toks[1], True)
    check("neither --token nor --no-lock", fleet("lock", "arm", "--label", "m", *ACT)[0], 2)
    check("both", fleet("lock", "arm", "--label", "m", "--no-lock", *(ACT + TOK))[0], 2)
    reset()


def test_fail_closed_on_bad_state():
    reset()
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    for text in ("{not json", "[]", '{"hold": 3}'):
        with open(STATE, "w") as f:
            f.write(text)
        check("bad state %r: take" % text, take(1)[0], 3)
        check("bad state %r: hold status" % text, fleet("hold", "status")[0], 3)
    reset()


def test_usage():
    check("no args", fleet()[0], 2)
    check("unknown subcommand", fleet("hold", "toggle")[0], 2)
    check("take without sha", fleet("lock", "take", "--slug", SLUG, "--pr", "1")[0], 2)
    check("bad pr", fleet("lock", "take", "--slug", SLUG, "--pr", "x", "--sha", SHA)[0], 2)
    check("bad slug", fleet("lock", "take", "--slug", "nope", "--pr", "1", "--sha", SHA)[0], 2)
    check("unknown flag", fleet("lock", "status", "--pr", "1")[0], 2)


def test_concurrent_takes_serialise():
    reset()
    for n in range(1, 9):
        pr(n)
    env = dict(os.environ)
    env.update({"STU_FLEET_FILE": STATE, "STU_FLEET_FORGE": STUB, "STU_FLEET_NOW": str(T0)})
    procs = [subprocess.Popen([BIN, "lock", "take", "--slug", SLUG, "--pr", str(n),
                               "--sha", SHA, "--label", "merge-ok"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
             for n in range(1, 9)]
    codes = sorted(p.wait() for p in procs)
    for p in procs:
        p.stdout.close()
        p.stderr.close()
    check("exactly one of eight takes wins", codes, [0] + [11] * 7)
    check("file is valid and names one holder", state()["lock"]["pr"] in range(1, 9), True)

# ---- program, board, spend, next -------------------------------------------------------

sys.path.insert(0, HERE)
import stu_fleet  # noqa: E402

PDIR = os.path.join(TMP, "prog")
os.makedirs(PDIR, exist_ok=True)
PROG = os.path.join(PDIR, "program.md")
HANDOFF = "/abs/handoffs/h1.md"


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def objective(name, cap="4", mode="plain", scoreboard="", lanes=0):
    head = "# Objective: %s\n\nWritten 2026-01-01. Mode: %s. Cycle cap: %s.\n" % (
        name, mode, cap) if cap else "# Objective: %s\n\nWritten 2026-01-01. Mode: %s.\n" % (name, mode)
    body = head + "\n## Scoreboard\n\n" + scoreboard
    for i in range(lanes):
        body += "\nLane: lane%d\nLane state: running\n" % i
    return write(os.path.join(PDIR, "%s-objective.md" % name), body)


HEADER = "# Fleet program: demo\nOwner: pat\nSettle mode: draft\n"


def program(runs, header=HEADER, tail=""):
    if os.path.exists(PROG + ".report.json"):
        os.remove(PROG + ".report.json")  # each program starts with a fresh report state
    return write(PROG, header + "\n## Runs\n" + "".join(
        "- %s: %s | after: %s | resources: %s%s\n" % (r[:4] + (
            " | lanes: %s" % r[4] if len(r) > 4 else "",)) for r in runs) + tail)


NO_PROJECTS = os.path.join(TMP, "no-projects")


def pfleet(*args, **kw):
    kw.setdefault("extra", {})
    kw["extra"].setdefault("STU_FLEET_MAX_LANES", "4")
    kw["extra"].setdefault("STU_PROJECTS_ROOT", NO_PROJECTS)  # never the real transcripts
    return fleet(*args, **kw)


def run_ret(path, obj, run="STOPPED", cond="10 — cycle cap exhausted", cycles="3/4",
            nxt="relaunch", state="stopped — BLOCKED: cap"):
    return write(path, "STU-RUN: %s\nOBJECTIVE: %s\nRUN-STATE: %s\nSTOP-CONDITION: %s\n"
                       "CYCLES: %s\nLAST-HANDOFF: %s\nPARKED: 0\nNEXT: %s\n" % (
                           run, obj, state, cond, cycles, HANDOFF, nxt))


def test_resume_count():
    rc = stu_fleet.resume_count
    sb = lambda st, used="3/4", extra="": "Run state: %s\nCycles used: %s\n%s" % (st, used, extra)
    check("settled nothing to settle continues", rc(sb("settled 2026-01-02 — nothing to settle")), 3)
    # A settle never grants a fresh cap (fleet trial 3: cap 2 ran 3 cycles across a settle).
    check("settled with answers continues", rc(sb("settled 2026-01-02 — 1 answered, 1 unparked, "
                                                  "0 added, 0 dropped", used="1/2")), 1)
    check("stopped plain continues", rc(sb("stopped — BLOCKED: x")), 3)
    check("stopped with self-stop lane continues",
          rc(sb("stopped — BLOCKED: x", extra="Lane state: stopped — self-stop: context\n")), 3)
    check("running continues", rc(sb("running", extra="Lane state: self-stop: x\n")), 3)
    check("fleet-relaunch starts 0", rc(sb("fleet-relaunch 2026-01-03")), 0)
    check("waiting-on-human continues", rc(sb("waiting-on-human")), 3)
    check("no scoreboard starts 0", rc("# Objective: x\n"), 0)
    check("no cycles used starts 0", rc("Run state: settled 2026-01-02 — nothing to settle\n"), 0)
    check("template text above the scoreboard is ignored",
          rc("Run state: settled 2026-01-02 — nothing to settle\nCycles used: 9/9\n"
             "## Scoreboard\nRun state: fleet-relaunch 2026-01-03\nCycles used: 1/4\n"), 0)


def test_program_check():
    a = objective("a")
    b = objective("b", mode="overnight", lanes=3)
    program([("alpha", a, "none", "db"), ("beta", b, "alpha", "sim, db", 3)],
            header=HEADER + "Max live lanes: 6\nCycle budget: 20\nJudgment jobs: none\n"
                   "Stop at: 2026-11-12T18:00:00+00:00\nMerge lock: off\n",
            tail="\n## Judgment work\n- g1: groom | scope: the ledger | output: /out/g1.md | "
                 "feeds: alpha\n\n## Excluded (owned by peer sessions)\nnotes\n\n## Machine limits\nx\n")
    rc, out, err = pfleet("program", "check", PROG)
    check("valid program exits 0", rc, 0)
    check("summary ends OK", out[-1], "OK")
    check("summary run line", "run beta: objective %s | cap 4 | lanes 3 | after alpha | "
          "resources sim,db" % b in out, True)
    check("summary header fields", ("max-live-lanes: 6" in out, "merge-lock: off" in out,
                                    "cycle-budget: 20" in out), (True, True, True))
    program([("alpha", a, "none", "none")])
    rc, out, err = pfleet("program", "check", PROG)
    check("defaults normalised", (rc, "merge-lock: on" in out, "cycle-budget: sum-of-caps" in out,
                                  "max-live-lanes: config" in out), (0, True, True, True))

    def blocked(name, text_or_runs, want, **kw):
        if isinstance(text_or_runs, str):
            write(PROG, text_or_runs)
        else:
            program(text_or_runs, **kw)
        rc, out, err = pfleet("program", "check", PROG)
        check("%s: exit 1" % name, (rc, out[-1]), (1, "BLOCKED"))
        check("%s: names it" % name, any(want in ln and "BLOCKED:" in ln for ln in out[:-1]), True)

    ok = [("alpha", a, "none", "none")]
    blocked("owner missing", "# x\nSettle mode: draft\n\n## Runs\n- r: %s | after: none | resources: none\n" % a,
            "Owner")
    blocked("settle mode missing", "# x\nOwner: p\n\n## Runs\n- r: %s | after: none | resources: none\n" % a,
            "Settle mode")
    blocked("settle mode bad", ok, "Settle mode", header="Owner: p\nSettle mode: maybe\n")
    for k, v, w in (("Max live lanes", "0", "Max live lanes"), ("Max live lanes", "x", "Max live lanes"),
                    ("Cycle budget", "0", "Cycle budget"), ("Cycle budget", "-3", "Cycle budget"),
                    ("Judgment jobs", "many", "Judgment jobs"), ("Stop at", "tomorrow", "Stop at"),
                    ("Stop at", "2026-11-12T18:00:00", "Stop at"), ("Stop at", "2026-13-40T18:00:00Z", "Stop at"),
                    ("Merge lock", "maybe", "Merge lock"), ("Colour", "red", "unknown header")):
        blocked("%s %s" % (k, v), ok, w, header=HEADER + "%s: %s\n" % (k, v))
    check("none and Z accepted", pfleet("program", "check", program(ok, header=HEADER +
          "Cycle budget: none\nJudgment jobs: none\nStop at: 2026-11-12T18:00Z\n"))[0], 0)
    blocked("no runs", HEADER + "\n## Runs\n", "no runs")
    blocked("run shape", HEADER + "\n## Runs\n- alpha %s\n" % a, "run line must be")
    blocked("relative objective", [("alpha", "rel/o.md", "none", "none")], "not absolute")
    blocked("missing objective", [("alpha", os.path.join(PDIR, "nope.md"), "none", "none")], "does not exist")
    blocked("no cycle cap", [("alpha", objective("nocap", cap=""), "none", "none")], "Cycle cap")
    blocked("dup slug", [("alpha", a, "none", "none"), ("alpha", a, "none", "none")], "appears twice")
    blocked("unknown after", [("alpha", a, "ghost", "none")], "not a run")
    blocked("self after", [("alpha", a, "alpha", "none")], "itself")
    blocked("cycle", [("alpha", a, "gamma", "none"), ("beta", a, "alpha", "none"),
                      ("gamma", a, "beta", "none")], "cycle among runs")
    blocked("unknown section", HEADER + "\n## Runz\n", "unknown section")
    blocked("judgment kind", ok, "judgment line", tail="\n## Judgment work\n- g: fix | scope: s | output: /o | feeds: none\n")
    blocked("judgment feeds unknown", ok, "feeds",
            tail="\n## Judgment work\n- g: groom | scope: s | output: /o | feeds: ghost\n")
    rc, out, err = pfleet("program", "check", os.path.join(PDIR, "absent.md"))
    check("unreadable exits 3", rc, 3)
    check("usage exits 2", (pfleet("program", "check")[0], pfleet("program")[0],
                            pfleet("board", "launch", PROG)[0]), (2, 2, 2))


BOARD_HEAD = ("- {s} | state: {st} | cycles: {c} | launches: {l} | from: {f} | closed: {k} | "
              "dry: {d} | nonce: {n} | agents: {a} | out: {o} | draft: {dr} | written: {w} | "
              "handoff: {h} | stop: {p}")
FLEET0 = "- fleet | judgment: 0 | agents: 0 | out: 0 | notices: none"
NONCE = "stu-testnonce01"


def brd(s, st="queued", c=0, l=0, f=0, h="none", p="none", k=0, d=0, n="none", a=0, o=0,
        dr="none", w="none"):
    return BOARD_HEAD.format(s=s, st=st, c=c, l=l, f=f, h=h, p=p, k=k, d=d, n=n, a=a, o=o, dr=dr, w=w)


def v3(s, st="queued", c=0, l=0, f=0, h="none", p="none", k=0, d=0, n="none", a=0, o=0):
    return ("- %s | state: %s | cycles: %d | launches: %d | from: %d | closed: %d | dry: %d | "
            "nonce: %s | agents: %d | out: %d | handoff: %s | stop: %s") % (
        s, st, c, l, f, k, d, n, a, o, h, p)


def v2(s, st="queued", c=0, l=0, f=0, h="none", p="none", k=0, d=0, n="none"):
    return ("- %s | state: %s | cycles: %d | launches: %d | from: %d | closed: %d | dry: %d | "
            "nonce: %s | handoff: %s | stop: %s") % (s, st, c, l, f, k, d, n, h, p)


def v1(s, st="queued", c=0, l=0, f=0, h="none", p="none"):
    return "- %s | state: %s | cycles: %d | launches: %d | from: %d | handoff: %s | stop: %s" % (
        s, st, c, l, f, h, p)


def two_runs(extra_tail="", board=None):
    a = objective("a", cap="4")
    b = objective("b", cap="6")
    program([("alpha", a, "none", "db"), ("beta", b, "alpha", "none")],
            tail=extra_tail + ("\n## Fleet board\n" + "".join(x + "\n" for x in board) if board is not None else ""))
    return a, b


def test_board():
    a, b = two_runs()
    rc, out, err = pfleet("board", "show", PROG)
    check("show defaults queued", (rc, out), (0, [brd("alpha"), brd("beta"), FLEET0]))
    check("show does not write", os.path.exists(PROG + ".lock"), False)
    before = open(PROG).read()
    check("show leaves the file", open(PROG).read(), before)
    # launch
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": NONCE})
    check("launch ok", (rc, out), (0, [brd("alpha", "live", l=1, n=NONCE), "nonce: " + NONCE]), )
    txt = open(PROG).read()
    check("sections before the board untouched", txt.startswith(before.rstrip("\n")), True)
    check("board section appended with every run", txt.endswith("## Fleet board\n%s\n%s\n%s\n" % (
        brd("alpha", "live", l=1, n=NONCE), brd("beta"), FLEET0)), True)
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("launch live refused 13", (rc, out[0].startswith("REFUSED fleet-board:")), (13, True))
    check("refused launch wrote nothing", open(PROG).read(), txt)
    check("unknown run is usage", pfleet("board", "launch", PROG, "--run", "ghost")[0], 2)
    # record
    ret = run_ret(os.path.join(PDIR, "ret.txt"), a)
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)
    check("record ok", (rc, out[:1], len(out), out[1].startswith("actuals: unavailable \u2014 ")),
          (0, [brd("alpha", "relaunch", c=3, l=1, h=HANDOFF, d=1, n=NONCE,
                   p="10 — cycle cap exhausted")], 2, True))
    check("record on non-live refused", pfleet("board", "record", PROG, "--run", "alpha",
                                               "--return", ret)[0], 13)
    # requeue
    rc, out, err = pfleet("board", "requeue", PROG, "--run", "alpha")
    check("requeue ok keeps counts", (rc, out[0].split(" | ")[1:4]),
          (0, ["state: queued", "cycles: 3", "launches: 1"]))
    check("requeue queued refused", pfleet("board", "requeue", PROG, "--run", "alpha")[0], 13)
    # relaunch resumes from the objective's count rule: a fleet-relaunch state starts at 0
    with open(a, "a") as f:
        f.write("Run state: fleet-relaunch 2026-01-05\nCycles used: 3/4\n")
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("relaunch from fleet-relaunch resumes at 0", out[0].split(" | ")[4], "from: 0")
    ret2 = run_ret(os.path.join(PDIR, "ret2.txt"), a, cycles="2/4")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret2)
    check("cycles accumulate across launches", out[0].split(" | ")[2:4], ["cycles: 5", "launches: 2"])


def test_board_continue_and_negative():
    a = objective("a", scoreboard="Run state: settled 2026-01-02 — nothing to settle\nCycles used: 3/4\n")
    b = objective("b", scoreboard="Run state: stopped — BLOCKED: x\nCycles used: 2/4\n"
                                  "Lane state: stopped — self-stop: context\n")
    program([("alpha", a, "none", "none"), ("beta", b, "none", "none")])
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("launch continues a settled run", out[0].split(" | ")[4], "from: 3")
    rc, out, err = pfleet("board", "launch", PROG, "--run", "beta")
    check("launch continues a self-stop run", out[0].split(" | ")[4], "from: 2")
    ret = run_ret(os.path.join(PDIR, "neg.txt"), a, cycles="1/4")
    before = open(PROG).read()
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)
    check("negative delta refused", (rc, "negative delta" in out[0]), (13, True))
    check("negative delta wrote nothing", open(PROG).read(), before)
    other = objective("other")
    wrong = run_ret(os.path.join(PDIR, "wrong.txt"), other, cycles="4/4")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", wrong)
    check("return for another objective refused", rc, 13)
    junk = write(os.path.join(PDIR, "junk.txt"), "STU-RUN: STOPPED\nNEXT: owner\n")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", junk)
    check("invalid return is BLOCKED, exit 1", (rc, out[-1], any("BLOCKED missing" in x for x in out)),
          (1, "BLOCKED", True))
    inconsistent = run_ret(os.path.join(PDIR, "inc.txt"), a, nxt="none")
    check("NEXT inconsistent with condition is BLOCKED",
          pfleet("board", "record", PROG, "--run", "alpha", "--return", inconsistent)[0], 1)
    check("unreadable return exits 3", pfleet("board", "record", PROG, "--run", "alpha",
                                              "--return", os.path.join(PDIR, "absent.txt"))[0], 3)
    # NEXT mapping and pipe sanitising
    for nxt, cond, run, state, want in (("none", "none", "DONE", "settled 2026-01-01 — x", "done"),
                                        ("settle", "2 — a | b", "STOPPED", "stopped — BLOCKED: q", "settle"),
                                        ("owner", "4 — stuck", "STOPPED", "stopped — BLOCKED: q", "owner")):
        program([("alpha", a, "none", "none")])
        pfleet("board", "launch", PROG, "--run", "alpha")
        r = run_ret(os.path.join(PDIR, "m.txt"), a, run=run, cond=cond, nxt=nxt, state=state, cycles="3/4")
        rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", r)
        check("NEXT %s -> %s" % (nxt, want), (rc, out[0].split(" | ")[1]), (0, "state: %s" % want))
        if "|" in cond:
            check("pipe in stop replaced", out[0].endswith("stop: 2 — a / b"), True)
        check("launch of a %s run refused 13" % want,
              pfleet("board", "launch", PROG, "--run", "alpha")[0], 13)
    for st in ("queued", "live", "done"):
        program([("alpha", a, "none", "none")],
                tail="\n## Fleet board\n" + brd("alpha", st) + "\n")
        check("requeue from %s refused" % st, pfleet("board", "requeue", PROG, "--run", "alpha")[0], 13)


def test_launch_only_from_queued():
    a = objective("a")
    for st in ("settle", "relaunch", "owner", "done", "live"):
        program([("alpha", a, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", st, p="10 — c") + "\n")
        before = open(PROG).read()
        rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
        check("launch from %s refused 13" % st, (rc, "not queued" in out[0], open(PROG).read()), (13, True, before))


def test_board_errors_and_preservation():
    a = objective("a")
    program([("alpha", a, "none", "none")], tail="\n## Fleet board\n" + brd("ghost") + "\n")
    rc, out, err = pfleet("board", "show", PROG)
    check("board slug not in Runs exits 3", (rc, "ghost" in err), (3, True))
    check("check also exits 3", pfleet("program", "check", PROG)[0], 3)
    program([("alpha", a, "none", "none")], tail="\n## Fleet board\n- alpha | state: busy | cycles: 1\n")
    check("malformed board line exits 3", pfleet("board", "show", PROG)[0], 3)
    program([("alpha", a, "none", "none")], tail="\n## Fleet board\n" + brd("alpha") + "\n" + brd("alpha") + "\n")
    check("duplicate board line exits 3", pfleet("board", "show", PROG)[0], 3)
    # a board between other sections: nothing outside it changes, the file keeps its mode
    write(PROG, HEADER + "\n## Runs\n- alpha: %s | after: none | resources: none\n\n"
          "## Fleet board        (coordinator writes)\n%s\n\n## Machine limits\nkeep  me \n" % (a, brd("alpha")))
    os.chmod(PROG, 0o640)
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": NONCE})
    txt = open(PROG).read()
    check("heading and later section preserved", ("## Fleet board        (coordinator writes)\n" in txt,
          txt.endswith("\n\n## Machine limits\nkeep  me \n")), (True, True))
    check("board line replaced", brd("alpha", "live", l=1, n=NONCE) in txt, True)
    check("mode preserved", oct(os.stat(PROG).st_mode & 0o777), "0o640")
    leftovers = [f for f in os.listdir(PDIR) if f.startswith(".fleet-program-")]
    check("no temp files left", leftovers, [])
    # program problems block every command that reads one
    write(PROG, "Owner: p\n")
    check("board launch on invalid program is exit 1", pfleet("board", "launch", PROG, "--run", "x")[0], 1)
    check("spend on invalid program is exit 1", pfleet("spend", PROG)[0], 1)
    check("next on invalid program is exit 1", pfleet("next", PROG)[0], 1)


def test_spend():
    a = objective("a", cap="4")
    b = objective("b", cap="6")
    program([("alpha", a, "none", "none"), ("beta", b, "none", "none")],
            tail="\n## Fleet board\n" + brd("alpha", "done", c=5, l=2) + "\n" + brd("beta", "live", c=3, l=1) + "\n")
    rc, out, err = pfleet("spend", PROG)
    check("spend default budget is the sum of caps", (rc, out), (0, [
        "run alpha: cycles 5, launches 2, dry 0, agents 0, out 0", "run beta: cycles 3, launches 1, dry 0, agents 0, out 0",
        "fleet: cycles 8, agents 0, out 0", "budget: 8/10 (80%)", "judgment-jobs: 0/none", "stop-at: none (not passed)"]))
    program([("alpha", a, "none", "none")], header=HEADER + "Cycle budget: 40\n")
    check("explicit budget", pfleet("spend", PROG)[1][-3], "budget: 0/40 (0%)")
    program([("alpha", a, "none", "none")], header=HEADER + "Cycle budget: none\n")
    check("budget none", pfleet("spend", PROG)[1][-3], "budget: 0/none")


def test_next():
    reset()
    a = objective("a")
    b = objective("b")
    c = objective("c", mode="overnight", lanes=3)
    d = objective("d")
    program([("alpha", a, "none", "db"), ("beta", b, "alpha", "none"), ("gamma", c, "none", "db, sim", 3),
             ("delta", d, "none", "sim")])
    rc, out, err = pfleet("next", PROG)
    check("fresh fleet", (rc, out), (0, [
        "start alpha", "wait beta — after alpha", "wait gamma — resource db held by alpha",
        "start delta", "hold: clear", "lanes: 0/4", "budget: 0/16", "judgment-jobs: 0/none"]))
    # resources held by a live run; lane accounting
    program([("alpha", a, "none", "db"), ("gamma", c, "none", "sim", 3), ("delta", d, "none", "sim"),
             ("eps", d, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live") + "\n")
    rc, out, err = pfleet("next", PROG)
    check("overnight run counts its lanes, later start sees earlier start",
          out, ["live alpha", "start gamma", "wait delta — resource sim held by gamma",
                "wait eps — lane cap 4/4", "hold: clear", "lanes: 1/4", "budget: 0/16",
                "judgment-jobs: 0/none"])
    rc, out, err = pfleet("next", PROG, extra={"STU_FLEET_MAX_LANES": "2"})
    check("cap from config hook", (out[1], out[-3]), ("owner gamma — needs 3 lanes, cap 2", "lanes: 1/2"))
    program([("alpha", a, "none", "db"), ("gamma", c, "none", "sim", 3)],
            header=HEADER + "Max live lanes: 9\n", tail="\n## Fleet board\n" + brd("alpha", "live") + "\n")
    check("program cap overrides config", pfleet("next", PROG, extra={"STU_FLEET_MAX_LANES": "2"})[1],
          ["live alpha", "start gamma", "hold: clear", "lanes: 1/9", "budget: 0/8",
           "judgment-jobs: 0/none"])
    # board states
    program([("r1", a, "none", "none"), ("r2", a, "none", "none"), ("r3", a, "none", "none"),
             ("r4", a, "none", "none"), ("r5", a, "none", "none"), ("r6", a, "none", "none"),
             ("r7", a, "none", "none")],
            tail="\n## Fleet board\n" + "".join(x + "\n" for x in (
                brd("r1", "settle", p="1 — q"), brd("r2", "settle", p="2 — sc2"),
                brd("r3", "settle", p="3 — row"), brd("r4", "owner", p="4 — stuck"),
                brd("r5", "relaunch", p="10 — cap"), brd("r6", "done"),
                brd("r7", "queued"))))
    rc, out, err = pfleet("next", PROG)
    check("state lines", out, [
        "settle r1", "settle r2 owner-only", "settle r3 owner-only", "owner r4 — 4 — stuck",
        "relaunch r5 — 10 — cap", "done r6", "start r7", "hold: clear", "lanes: 0/4",
        "budget: 0/28", "judgment-jobs: 0/none"])
    program([("alpha", a, "none", "none"), ("beta", b, "alpha", "none")],
            tail="\n## Fleet board\n" + brd("alpha", "done") + "\n")
    check("after done starts", pfleet("next", PROG)[1][:2], ["done alpha", "start beta"])
    # hold line
    check("hold set", pfleet("hold", "set", "--reason", "deploy first")[0], 0)
    check("hold shown", pfleet("next", PROG)[1][-4:-2], ["hold: set — deploy first", "lanes: 0/4"])
    reset()
    # lock release by observation
    pr(7, state="merged")
    take(7)
    rc, out, err = pfleet("next", PROG)
    check("merged holder released", (rc, out[0]), (0, "lock: released %s#7 (merged)" % SLUG))
    check("lock cleared in the state file", state()["lock"], None)
    pr(8, state="open", labels="merge-ok")
    take(8)
    rc, out, err = pfleet("next", PROG)
    check("open labelled holder stays", (rc, out[0].startswith("lock:"), state()["lock"]["pr"]), (0, False, 8))
    reset()
    pr(9, state="closed")
    take(9)
    check("closed holder released", pfleet("next", PROG)[1][0].endswith("(closed)"), True)
    reset()
    pr(10)
    take(10)
    pr_unreachable(10)
    rc, out, err = pfleet("next", PROG)
    check("unreachable forge: full output, exit 12, lock kept",
          (rc, out[0].startswith("lock: held by %s#10" % SLUG), out[-1], state()["lock"]["pr"]),
          (12, True, "judgment-jobs: 0/none", 10))
    reset()
    check("no state file is not an error", pfleet("next", PROG)[0], 0)


def test_review_fixes():
    a = objective("a")
    obj = write(os.path.join(PDIR, "hd-objective.md"),
                "# O\n\nWritten x. Mode: overnight. Cycle cap: 4.\n\n## Scoreboard\n\n"
                "### Lane: A\nLane state: running\n## Lane: B\nLane state: running\n")
    check("markdown lane headings counted", stu_fleet.objective_facts(obj)[1], 2)
    # a handoff path with a space round-trips through record, show and next
    program([("alpha", a, "none", "none")])
    pfleet("board", "launch", PROG, "--run", "alpha")
    ret = run_ret(os.path.join(PDIR, "sp.txt"), a, cycles="1/4")
    text = open(ret).read().replace(HANDOFF, "/x/my handoff.md")
    write(ret, text)
    check("record with spaced handoff", pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)[0], 0)
    rc, out, err = pfleet("board", "show", PROG)
    check("show reads it back", (rc, "handoff: /x/my handoff.md | stop:" in out[0]), (0, True))
    check("next reads it back", pfleet("next", PROG)[0], 0)
    # a run needing more lanes than the cap
    big = objective("big", mode="overnight", lanes=3)
    program([("big", big, "none", "none", 3)])
    rc, out, err = pfleet("next", PROG, extra={"STU_FLEET_MAX_LANES": "2"})
    check("oversize run goes to the owner", out[0], "owner big \u2014 needs 3 lanes, cap 2")
    program([("big", big, "none", "none", 3)], header=HEADER + "Max live lanes: 2\n")
    rc, out, err = pfleet("program", "check", PROG)
    check("check blocks oversize run", (rc, any("3 lanes" in x for x in out)), (1, True))


def test_fleet_usage():
    check("unknown program subcommand", pfleet("program", "run", PROG)[0], 2)
    check("unknown flag", pfleet("spend", PROG, "--run", "x")[0], 2)
    check("spend needs a path", pfleet("spend")[0], 2)


OH = "# O\n\nWritten 2026-01-01. Mode: plain. Cycle cap: 4.\n\n"


def field(line, name):
    return [x.split(": ", 1)[1] for x in line.split(" | ") if x.startswith(name + ": ")][0]


def test_declared_lanes():
    a = objective("a")
    c = objective("c", mode="overnight", lanes=1)
    c3 = objective("c3", mode="overnight", lanes=3)

    def blocked(name, runs, want, **kw):
        program(runs, **kw)
        rc, out, err = pfleet("program", "check", PROG)
        check(name, (rc, any(want in x and "BLOCKED:" in x for x in out)), (1, True))

    blocked("overnight without lanes", [("alpha", c, "none", "none")], "must declare '| lanes: <n>'")
    blocked("plain with lanes 2", [("alpha", a, "none", "none", 2)], "plain objective runs one lane")
    blocked("lanes zero", [("alpha", a, "none", "none", 0)], "lanes: must be a positive integer")
    program([("alpha", a, "none", "none", 1)])
    check("plain with lanes 1 ok", pfleet("program", "check", PROG)[0], 0)
    program([("alpha", c, "none", "none", 3)])
    rc, out, err = pfleet("program", "check", PROG)
    check("declared beats counted", (rc, any("| lanes 3 |" in x for x in out)), (0, True))
    program([("alpha", c3, "none", "none", 2)])
    check("counted beats declared", any("| lanes 3 |" in x for x in pfleet("program", "check", PROG)[1]), True)
    blocked("declared over Max live lanes", [("alpha", c, "none", "none", 3)], "declares 3 lanes",
            header=HEADER + "Max live lanes: 2\n")
    blocked("counted over Max live lanes", [("alpha", c3, "none", "none", 2)], "declares 3 lanes",
            header=HEADER + "Max live lanes: 2\n")
    rc, out, err = pfleet("next", PROG, extra={"STU_FLEET_MAX_LANES": "2"})
    check("next refuses the invalid program", rc, 1)
    blocked("fleet is a reserved slug", [("fleet", a, "none", "none")], "reserved")


def test_closed_count():
    cc = stu_fleet.closed_count
    check("NONE is zero", cc("## Scoreboard\nClosed: NONE\n"), 0)
    check("plain list", cc("## Scoreboard\nClosed: S1, S2 (merged), #3\n"), 3)
    check("union across lanes", cc("## Scoreboard\n### Lane: A\nClosed: S1, S2\n### Lane: B\nClosed: S2, S3\n"), 3)
    check("overnight with a NONE lane", cc("## Scoreboard\nLane: A\nClosed: NONE\nLane: B\nClosed: S9\n"), 1)
    check("template text above the scoreboard ignored", cc("Closed: X, Y\n## Scoreboard\nClosed: NONE\n"), 0)
    check("no Closed line", cc("# x\n"), 0)


def test_board_v2_grammar():
    a = objective("a")
    b = objective("b")
    prog_runs = [("alpha", a, "none", "none"), ("beta", b, "none", "none")]
    # a v1 board reads as closed 0, dry 0, nonce none, and no fleet line reads judgment 0
    program(prog_runs, tail="\n## Fleet board\n" + v1("alpha", "relaunch", c=2, l=1, h="/h.md", p="10 — cap") + "\n" +
            v1("beta") + "\n")
    rc, out, err = pfleet("board", "show", PROG)
    check("v1 board migrates on read", (rc, out), (0, [
        brd("alpha", "relaunch", c=2, l=1, h="/h.md", p="10 — cap"), brd("beta"), FLEET0]))
    rc, out, err = pfleet("board", "requeue", PROG, "--run", "alpha")
    check("next write emits v4 for every line", open(PROG).read().endswith(
        "## Fleet board\n%s\n%s\n%s\n" % (brd("alpha", c=2, l=1, h="/h.md", p="10 — cap"), brd("beta"), FLEET0)), True)
    # mixed v1 and v2, a fleet line with notices
    program(prog_runs, tail="\n## Fleet board\n" + brd("alpha", "live", k=2, d=1, n="stu-x1234567") + "\n" +
            v1("beta", "done", c=3) + "\n- fleet | judgment: 2 | notices: cycle-80,stop-at\n")
    rc, out, err = pfleet("board", "show", PROG)
    check("mixed board", (rc, out), (0, [brd("alpha", "live", k=2, d=1, n="stu-x1234567"),
                                         brd("beta", "done", c=3),
                                         "- fleet | judgment: 2 | agents: 0 | out: 0 | notices: cycle-80,stop-at"]))
    for name, tail in (
            ("fleet line not last", brd("alpha") + "\n- fleet | judgment: 0 | notices: none\n" + brd("beta") + "\n"),
            ("duplicate fleet line", FLEET0 + "\n" + FLEET0 + "\n"),
            ("unknown notice id", "- fleet | judgment: 0 | notices: cycle-90\n"),
            ("malformed fleet line", "- fleet | notices: none\n"),
            ("v2 line with a bad nonce field", brd("alpha").replace("nonce: none", "nonse: none") + "\n")):
        program(prog_runs, tail="\n## Fleet board\n" + tail)
        check(name + " exits 3", pfleet("board", "show", PROG)[0], 3)


def asst_rec(rid, model, out):
    return {"type": "assistant", "requestId": rid, "message": {
        "id": "m-" + rid, "model": model, "usage": {"output_tokens": out}}}


def put_agent(root, session, aid, seat, parent=None, nonce=None, recs=(), finished=True):
    sdir = os.path.join(root, "proj", session, "subagents")
    os.makedirs(sdir, exist_ok=True)
    meta = {"agentType": seat, "finished": finished}
    if parent:
        meta["parentAgentId"] = parent
    with open(os.path.join(sdir, "agent-%s.meta.json" % aid), "w") as f:
        json.dump(meta, f)
    first = {"type": "user", "message": {"content": "go\n" + ("STU-SUPERVISED: %s\n" % nonce if nonce else "")}}
    with open(os.path.join(sdir, "agent-%s.jsonl" % aid), "w") as f:
        for r in [first] + list(recs):
            f.write(json.dumps(r) + "\n")


def test_actuals():
    root = os.path.join(TMP, "projects")
    env = {"STU_PROJECTS_ROOT": root}
    o = lifecycle()
    log = PROG + ".actuals.jsonl"
    if os.path.exists(log):
        os.remove(log)  # earlier tests share this program path and left records
    ret = run_ret(os.path.join(PDIR, "act.txt"), o, nxt="owner", cond="4 \u2014 x")
    check("actuals on an empty log", pfleet("actuals", PROG), (0, ["actuals: none recorded"], ""))
    check("actuals needs a path", pfleet("actuals")[0], 2)
    # launch one: the supervisor lives in another session than its subagents' consumer would
    put_agent(root, "s1", "sup", "stu:supervisor", nonce="stu-act-one", recs=[asst_rec("a", "claude-opus-x", 10)])
    put_agent(root, "s1", "imp", "stu:implementer", parent="sup", recs=[
        asst_rec("b", "claude-sonnet-x", 5), asst_rec("b", "claude-sonnet-x", 50), asst_rec("c", "claude-opus-x", 20)])
    put_agent(root, "s1", "rev", "stu:reviewer", parent="imp", recs=[asst_rec("d", "claude-sonnet-x", 8)])
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": "stu-act-one"})
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret, extra=env)
    check("record adds agents and out, prints no actuals line", (rc, len(out), field(out[0], "agents"),
          field(out[0], "out")), (0, 1, "3", "88"))
    entries = [json.loads(x) for x in open(log)]
    check("one log line with the shape", (len(entries), sorted(entries[0]), entries[0]["agents"], entries[0]["out"]),
          (1, ["agents", "by_seat_model", "nonce", "out", "recorded_at", "slug"], 3, 88))
    check("log rows", entries[0]["by_seat_model"], [
        {"seat": "stu:implementer", "model": "claude-opus-x", "agents": 1, "turns": 1, "out": 20},
        {"seat": "stu:implementer", "model": "claude-sonnet-x", "agents": 1, "turns": 1, "out": 50},
        {"seat": "stu:reviewer", "model": "claude-sonnet-x", "agents": 1, "turns": 1, "out": 8},
        {"seat": "stu:supervisor", "model": "claude-opus-x", "agents": 1, "turns": 1, "out": 10}])
    check("fleet line carries the totals", pfleet("board", "show", PROG)[1][-1],
          "- fleet | judgment: 0 | agents: 3 | out: 88 | notices: none")
    # launch two: transcript missing -> still succeeds, adds nothing, logs unavailable
    pfleet("board", "requeue", PROG, "--run", "alpha")
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": "stu-act-gone"})
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret, extra=env)
    check("missing transcript never blocks the record", (rc, field(out[0], "agents"), field(out[0], "out"),
          out[1].startswith("actuals: unavailable \u2014 no agent file under ")), (0, "3", "88", True))
    # launch three: ambiguous nonce, via idle
    put_agent(root, "s2", "d1", "stu:supervisor", nonce="stu-act-two")
    put_agent(root, "s3", "d2", "stu:supervisor", nonce="stu-act-two")
    pfleet("board", "requeue", PROG, "--run", "alpha")
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": "stu-act-two"})
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha", extra=env)
    check("idle with an ambiguous nonce still succeeds", (rc, field(out[0], "state"), "ambiguous" in out[1]),
          (0, "owner", True))  # the loop guard fired: three dry launches
    # launch four: idle adds actuals too
    put_agent(root, "s4", "sup4", "stu:supervisor", nonce="stu-act-four", recs=[asst_rec("z", "claude-opus-x", 7)])
    pfleet("board", "requeue", PROG, "--run", "alpha")
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": "stu-act-four"})
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha", extra=env)
    check("idle is cumulative", (rc, field(out[0], "agents"), field(out[0], "out")), (0, "4", "95"))
    entries = [json.loads(x) for x in open(log)]
    check("log is append-only, one line per launch", [("unavailable" in e, e["nonce"]) for e in entries], [
        (False, "stu-act-one"), (True, "stu-act-gone"), (True, "stu-act-two"), (False, "stu-act-four")])
    check("log entry is unavailable with a reason", sorted(entries[1]), ["nonce", "recorded_at", "slug", "unavailable"])
    # the report
    before = open(log).read(), open(PROG).read()
    rc, out, err = pfleet("actuals", PROG)
    check("actuals output", (rc, out), (0, [
        "run alpha: launches 4, agents 4, out 95, unavailable 2",
        "seat model agents turns out",
        "stu:implementer claude-opus-x 1 1 20",
        "stu:implementer claude-sonnet-x 1 1 50",
        "stu:reviewer claude-sonnet-x 1 1 8",
        "stu:supervisor claude-opus-x 2 2 17",
        "off-route stu:implementer: 1/2 turns not on sonnet (50%)",
        "off-route stu:reviewer: 0/1 turns not on sonnet (0%)",
        "routing unknown: stu:supervisor",
        "fleet: launches 4, agents 4, out 95, unavailable 2",
        "seat model agents turns out",
        "stu:implementer claude-opus-x 1 1 20",
        "stu:implementer claude-sonnet-x 1 1 50",
        "stu:reviewer claude-sonnet-x 1 1 8",
        "stu:supervisor claude-opus-x 2 2 17",
        "off-route stu:implementer: 1/2 turns not on sonnet (50%)",
        "off-route stu:reviewer: 0/1 turns not on sonnet (0%)",
        "routing unknown: stu:supervisor"]))
    check("actuals is read-only", (open(log).read(), open(PROG).read()), before)
    check("spend carries agents and out", pfleet("spend", PROG)[1][0], "run alpha: cycles 6, launches 4, dry 4, agents 4, out 95")
    with open(log, "a") as f:
        f.write("not json\n" + json.dumps(entries[0]) + "\n")
    check("a damaged middle line is exit 3", pfleet("actuals", PROG)[0], 3)


def test_actuals_review_fixes():
    # family token match, never a substring; a full-id model: line is accepted
    on = stu_fleet.on_route
    check("family in id position", (on("sonnet", "claude-sonnet-5-5"), on("sonnet", "claude-3-5-sonnet-20241022")),
          (True, True))
    check("substring inside another token is off route", (on("sonnet", "claude-opus-sonnetx"),
          on("opus", "claude-opus-5"), on("opus", "claude-sonnet-5")), (False, True, False))
    check("full id compares by its family", (on("claude-sonnet-4-5", "claude-sonnet-5-5"),
          on("claude-sonnet-4-5", "claude-opus-5")), (True, False))
    check("settler routing is not knowable", (stu_fleet.routed_model("stu:settler"),
          stu_fleet.routed_model("stu:implementer")), (None, "sonnet"))
    # a no-model record is in the table but not in the off-route share; settler is routing unknown
    root = os.path.join(TMP, "projects-review")
    o = lifecycle()
    log = PROG + ".actuals.jsonl"
    entry = {"slug": "alpha", "nonce": "stu-r1", "recorded_at": "2023-11-14T22:13:20Z", "agents": 3, "out": 9,
             "by_seat_model": [
                 {"seat": "stu:implementer", "model": "unknown", "agents": 1, "turns": 4, "out": 1},
                 {"seat": "stu:implementer", "model": "claude-sonnet-5", "agents": 1, "turns": 3, "out": 3},
                 {"seat": "stu:settler", "model": "claude-opus-5", "agents": 1, "turns": 2, "out": 5}]}
    with open(log, "w") as f:
        f.write(json.dumps(entry) + "\n")
    rc, out, err = pfleet("actuals", PROG)
    check("unknown model excluded from the share", "off-route stu:implementer: 0/3 turns not on sonnet (0%)" in out, True)
    check("settler is routing unknown", "routing unknown: stu:settler" in out, True)
    # a torn final line is skipped with a warning; the next append does not glue onto it
    with open(log, "a") as f:
        f.write('{"slug": "alpha", "nonce"')
    rc, out, err = pfleet("actuals", PROG)
    check("torn final line skipped with a warning", (rc, out[0].startswith("actuals: skipped damaged final log line 2")), (0, True))
    with open(log, "a") as f:
        f.write("\n" + json.dumps(entry) + "\n")
    check("a damaged line that is not last is exit 3", pfleet("actuals", PROG)[0], 3)
    with open(log, "w") as f:
        f.write(json.dumps(entry) + "\n" + '{"slug": "al')
    pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": "stu-r2"})
    pfleet("board", "record", PROG, "--run", "alpha", "--return", run_ret(os.path.join(PDIR, "r.txt"), o, nxt="owner",
           cond="4 \u2014 x"))
    check("append starts a fresh line after a torn one", open(log).read().count("\n"), 3)
    # wrong fleet-line totals are rewritten from the run lines
    a = objective("a")
    program([("alpha", a, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "settle", a=3, o=40) +
            "\n- fleet | judgment: 0 | agents: 99 | out: 99 | notices: none\n")
    pfleet("board", "requeue", PROG, "--run", "alpha")
    check("fleet totals rewritten", open(PROG).read().rstrip().endswith(
        "- fleet | judgment: 0 | agents: 3 | out: 40 | notices: none"), True)


def test_v2_board_migrates():
    a = objective("a")
    program([("alpha", a, "none", "none")], tail="\n## Fleet board\n" + v2("alpha", "live", c=2, l=1, n="stu-x1234567") +
            "\n- fleet | judgment: 1 | notices: none\n")
    check("v2 line reads as agents 0, out 0", pfleet("board", "show", PROG)[1], [
        brd("alpha", "live", c=2, l=1, n="stu-x1234567"), "- fleet | judgment: 1 | agents: 0 | out: 0 | notices: none"])
    rc = pfleet("board", "idle", PROG, "--run", "alpha")[0]
    check("the next write adds the fields", ("agents: 0 | out: 0 | draft: none" in open(PROG).read(),
          open(PROG).read().rstrip().endswith("| agents: 0 | out: 0 | notices: none")), (True, True))


def lifecycle(name="loop", scoreboard="Run state: running\nCycles used: 0/4\nClosed: NONE\n", header=HEADER):
    o = objective(name, scoreboard=scoreboard)
    program([("alpha", o, "none", "none")], header=header)
    return o


def test_loop_guard():
    o = lifecycle()
    ret = run_ret(os.path.join(PDIR, "lg.txt"), o)
    pfleet("board", "launch", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)
    check("first dry launch relaunches", (field(out[0], "state"), field(out[0], "dry")), ("relaunch", "1"))
    pfleet("board", "requeue", PROG, "--run", "alpha")
    pfleet("board", "launch", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)
    check("second dry launch trips the guard", (field(out[0], "state"), field(out[0], "dry"),
          field(out[0], "stop")),
          ("owner", "2", "loop guard — 2 launches closed no unit; last stop: 10 — cycle cap exhausted"))
    # a closed unit resets the count
    pfleet("board", "requeue", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("launch snapshots closed", field(out[0], "closed"), "0")
    with open(o, "a") as f:
        f.write("Closed: S1, S2\n")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", ret)
    check("new closed unit resets dry", (field(out[0], "state"), field(out[0], "dry")), ("relaunch", "0"))
    pfleet("board", "requeue", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("closed snapshot is now 2", field(out[0], "closed"), "2")
    # done, settle and owner outcomes keep their state while dry still updates
    for nxt, cond, run, state, want in (("none", "none", "DONE", "settled 2026-01-01 — x", "done"),
                                        ("settle", "1 — q", "STOPPED", "stopped — BLOCKED: q", "settle"),
                                        ("owner", "4 — stuck", "STOPPED", "stopped — BLOCKED: q", "owner")):
        o2 = lifecycle("lg2")
        program([("alpha", o2, "none", "none")], tail="\n## Fleet board\n" +
                brd("alpha", "live", d=5, n="stu-n123456") + "\n")
        r = run_ret(os.path.join(PDIR, "lg2.txt"), o2, run=run, cond=cond, nxt=nxt, state=state, cycles="1/4")
        rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", r)
        check("guard leaves %s alone" % want, (field(out[0], "state"), field(out[0], "dry"),
              field(out[0], "stop").startswith("loop guard")), (want, "6", False))


def test_nonces():
    o = lifecycle()
    seen = set()
    for i in range(4):
        rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
        n = out[-1].split(": ")[1]
        check("launch prints nonce last and stores it", (out[-1].startswith("nonce: stu-"), field(out[-2], "nonce")),
              (True, n))
        check("nonce matches agent_tree's rule", bool(re.match(r"^[A-Za-z0-9._-]{6,80}$", n)), True)
        seen.add(n)
        pfleet("board", "record", PROG, "--run", "alpha", "--return", run_ret(os.path.join(PDIR, "n.txt"), o, nxt="owner",
               cond="4 — x"))
        pfleet("board", "requeue", PROG, "--run", "alpha")
    check("never reused", len(seen), 4)
    check("board show carries the nonce", field(pfleet("board", "show", PROG)[1][0], "nonce") in seen, True)


def test_idle():
    # fleet-relaunch is the one state a resume counts from 0 (resume_count).
    o = lifecycle(scoreboard="Run state: fleet-relaunch 2026-01-01\nCycles used: 3/4\nClosed: NONE\nLast handoff: /x/last.md\n"
                             "Last handoff: /x/later.md\n")
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha")
    check("idle on queued refused 13", (rc, out[0].startswith("REFUSED fleet-board:")), (13, True))
    check("idle needs --run", pfleet("board", "idle", PROG)[0], 2)
    pfleet("board", "launch", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha")
    check("idle sets relaunch", (rc, field(out[0], "state"), field(out[0], "stop"), field(out[0], "handoff"),
          field(out[0], "cycles"), field(out[0], "dry")), (0, "relaunch", "idle — no return", "/x/last.md", "3", "1"))
    check("idle on relaunch refused", pfleet("board", "idle", PROG, "--run", "alpha")[0], 13)
    pfleet("board", "requeue", PROG, "--run", "alpha")
    pfleet("board", "launch", PROG, "--run", "alpha")
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha")
    check("idle applies the loop guard", (field(out[0], "state"), field(out[0], "stop")),
          ("owner", "loop guard — 2 launches closed no unit; last stop: idle — no return"))
    # no handoff -> none; negative delta refused and nothing written
    o2 = lifecycle("idle2", scoreboard="Run state: settled 2026-01-02 — nothing to settle\nCycles used: 3/4\n")
    pfleet("board", "launch", PROG, "--run", "alpha")
    with open(o2, "w") as f:
        f.write(OH + "## Scoreboard\nRun state: running\nCycles used: 1/4\n")
    before = open(PROG).read()
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha")
    check("negative idle delta refused", (rc, "negative delta" in out[0], open(PROG).read()), (13, True, before))
    with open(o2, "w") as f:
        f.write(OH + "## Scoreboard\nRun state: running\nCycles used: 5/4\n")
    rc, out, err = pfleet("board", "idle", PROG, "--run", "alpha")
    check("no Last handoff reads none; delta from the resume point", (rc, out),
          0) if rc else check("no Last handoff reads none; delta from the resume point",
          (field(out[0], "handoff"), field(out[0], "cycles")), ("none", "2"))


SB = "Run state: stopped — BLOCKED: cap\nCycles used: 4/4\nClosed: NONE\nLast handoff: /x/h.md\n"


def relaunch_setup(header=HEADER, scoreboard=SB, tail_text="\nNotes: Run state: unrelated\n"):
    o = objective("rl", scoreboard=scoreboard)
    with open(o, "a") as f:
        f.write(tail_text)
    program([("alpha", o, "none", "none")], header=header)
    pfleet("board", "launch", PROG, "--run", "alpha")
    pfleet("board", "record", PROG, "--run", "alpha", "--return", run_ret(os.path.join(PDIR, "rl.txt"), o, cycles="4/4"))
    return o


def test_one_supervisor_per_run():
    root = os.path.join(TMP, "projects-one")
    shutil.rmtree(root, ignore_errors=True)
    env = {"STU_PROJECTS_ROOT": root}
    nonce = "stu-one-prev"
    snap = lambda o: (open(o, "rb").read(), open(PROG, "rb").read())

    def at_relaunch():
        o = relaunch_setup(header=HEADER + "Cycle budget: 20\n")  # first launch used NONCE
        write(PROG, re.sub(r"nonce: stu-[0-9a-f]+", "nonce: " + nonce, open(PROG).read()))
        return o

    def at_queued():
        o = lifecycle()
        pfleet("board", "launch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": nonce})
        pfleet("board", "idle", PROG, "--run", "alpha", extra=env)
        pfleet("board", "requeue", PROG, "--run", "alpha")
        return o

    def tree(sup_finished, kid_finished, session="s1", sup_nonce=nonce):
        shutil.rmtree(root, ignore_errors=True)
        put_agent(root, session, "sup", "stu:supervisor", nonce=sup_nonce, finished=sup_finished)
        put_agent(root, session, "kid", "stu:implementer", parent="sup", finished=kid_finished)

    for verb, setup in (("relaunch", at_relaunch), ("launch", at_queued)):
        for name, sf, kf in (("a live supervisor", False, True),
                             ("a finished root with a live descendant", True, False)):
            o = setup()
            tree(sf, kf)
            before = snap(o)
            rc, out, err = pfleet("board", verb, PROG, "--run", "alpha", extra=env)
            check("%s refused 13 on %s" % (verb, name), (rc, out[0].startswith("REFUSED fleet-board: alpha previous supervisor sup (nonce %s) still has live agents: " % nonce)), (13, True))
            check("%s on %s wrote nothing" % (verb, name), snap(o), before)
        o = setup()
        tree(True, True)
        rc, out, err = pfleet("board", verb, PROG, "--run", "alpha", extra=env)
        check("%s accepted when every agent finished" % verb, (rc, out[-1].startswith("nonce: ")), (0, True))
        o = setup()
        shutil.rmtree(root, ignore_errors=True)
        rc, out, err = pfleet("board", verb, PROG, "--run", "alpha", extra=env)
        check("%s accepted when no transcript matches" % verb, rc, 0)
        o = setup()
        tree(True, True)
        put_agent(root, "s2", "twin", "stu:supervisor", nonce=nonce, finished=True)
        before = snap(o)
        rc, out, err = pfleet("board", verb, PROG, "--run", "alpha", extra=env)
        check("%s refused 13 on two matches" % verb, (rc, "matches 2 agent files" in out[0]), (13, True))
        check("%s on two matches wrote nothing" % verb, snap(o), before)


def test_relaunch():
    o = relaunch_setup(header=HEADER + "Cycle budget: 20\n")
    check("next says relaunch", pfleet("next", PROG)[1][0], "relaunch alpha \u2014 10 \u2014 cycle cap exhausted")
    before = open(o, "rb").read()
    rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": NONCE})
    after = open(o, "rb").read()
    want = before.replace(b"Run state: stopped \xe2\x80\x94 BLOCKED: cap", b"Run state: fleet-relaunch 2023-11-14", 1)
    check("relaunch exits 0 and prints the nonce last", (rc, out[-1]), (0, "nonce: " + NONCE))
    check("only the Run state line changed", after, want)
    check("board is live from 0, launches 2", (field(out[0], "state"), field(out[0], "from"), field(out[0], "launches"),
          field(out[0], "cycles")), ("live", "0", "2", "0"))  # the first launch resumed at 4/4
    check("relaunch states the fresh cap and the budget, before the nonce",
          out[-2], "cap: this launch starts at 0/4; the fleet cycle budget 0/20 bounds it")
    # cycles already used count against the budget; with no budget the line claims no bound
    for budget, want in (("20", "cap: this launch starts at 0/4; the fleet cycle budget 3/20 bounds it"),
                         ("none", "cap: this launch starts at 0/4; no fleet cycle budget is set (3 used)")):
        o = objective("rl3", scoreboard=SB.replace("4/4", "1/4"))
        program([("alpha", o, "none", "none")], header=HEADER + "Cycle budget: %s\n" % budget)
        pfleet("board", "launch", PROG, "--run", "alpha")
        s = open(o).read().replace("Cycles used: 1/4", "Cycles used: 4/4")
        open(o, "w").write(s)
        pfleet("board", "record", PROG, "--run", "alpha", "--return", run_ret(os.path.join(PDIR, "rl3.txt"), o, cycles="4/4"))
        rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": NONCE})
        check("relaunch cap line, budget %s" % budget, (rc, out[-2]),
              (0, want))
    check("objective lock file is the only extra", sorted(f for f in os.listdir(PDIR) if f.startswith("rl-objective")),
          ["rl-objective.md", "rl-objective.md.lock"])
    rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha")
    check("relaunch on live refused 13", (rc, out[0].startswith("REFUSED fleet-board:")), (13, True))
    # a limit hit between next and relaunch refuses, objective untouched
    o = relaunch_setup(header=HEADER + "Cycle budget: 20\n")
    check("next says relaunch again", pfleet("next", PROG)[1][0].startswith("relaunch alpha"), True)
    program([("alpha", o, "none", "none")], header=HEADER + "Cycle budget: 4\n",
            tail="\n## Fleet board\n" + brd("alpha", "relaunch", c=4, l=1, h="/x/h.md", p="10 — cycle cap exhausted", d=1) + "\n")
    frozen = open(o, "rb").read()
    board_before = open(PROG).read()
    rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha")
    check("stale next cannot override the budget", (rc, "cycle budget spent 4/4" in out[0]), (13, True))
    check("refusal wrote nothing", (open(o, "rb").read(), open(PROG).read()), (frozen, board_before))
    program([("alpha", o, "none", "none")], header=HEADER + "Cycle budget: 20\nStop at: 2023-11-14T00:00:00+00:00\n",
            tail="\n## Fleet board\n" + brd("alpha", "relaunch", c=4, l=1, p="10 — cap") + "\n")
    rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha")
    check("stop at refuses relaunch", (rc, "stop at 2023-11-14T00:00:00+00:00 passed" in out[0]), (13, True))
    check("objective still untouched", open(o, "rb").read(), frozen)
    # other refusals
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "owner", p="4 — x") + "\n")
    check("relaunch from owner refused", pfleet("board", "relaunch", PROG, "--run", "alpha")[0], 13)
    for name, text in (("no Scoreboard heading", OH + "Run state: stopped\n"),
                       ("no Run state line", OH + "## Scoreboard\nCycles used: 1/4\n"),
                       ("Run state only above the Scoreboard", OH + "Run state: x\n\n## Scoreboard\nCycles used: 1/4\n")):
        write(o, text)
        program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "relaunch", p="10 — c") + "\n")
        rc, out, err = pfleet("board", "relaunch", PROG, "--run", "alpha")
        check(name + " refused 13, objective untouched", (rc, open(o).read()), (13, text))


def test_limits_and_next():
    a = objective("la")
    b = objective("lb")
    two = [("alpha", a, "none", "none"), ("beta", b, "alpha", "none")]
    # cycle budget spent: a queued start and a relaunch become owner lines; a live run is untouched
    program([("alpha", a, "none", "none"), ("beta", b, "none", "none"), ("gamma", a, "none", "none")],
            header=HEADER + "Cycle budget: 8\n",
            tail="\n## Fleet board\n" + brd("alpha", "live", c=8, l=1) + "\n" +
                 brd("gamma", "relaunch", p="10 — cap") + "\n")
    rc, out, err = pfleet("next", PROG)
    check("spent budget: owner for start and relaunch, live untouched", out[:3], [
        "live alpha", "owner beta \u2014 cycle budget spent 8/8", "owner gamma \u2014 cycle budget spent 8/8"])
    check("next prints no notice lines", (out[3], [x for x in out if x.startswith("notice")]), ("hold: clear", []))
    check("budget lines last", out[-2:], ["budget: 8/8", "judgment-jobs: 0/none"])
    check("the report names both budget notices", limits_line(pfleet), "Limits: 80% of the cycle budget is used (8/8). "
          "100% of the cycle budget is used (8/8).")
    check("each notice is reported once", limits_line(pfleet), None)
    check("fleet line records them at --sent", open(PROG).read().rstrip().endswith(
        "- fleet | judgment: 0 | agents: 0 | out: 0 | notices: cycle-80,cycle-100"), True)
    # 80% only
    program(two, header=HEADER + "Cycle budget: 10\n", tail="\n## Fleet board\n" + brd("alpha", "done", c=8) + "\n")
    out = pfleet("next", PROG)[1]
    check("80% notice, then the start is still allowed", (out[1], out[2]), ("start beta", "hold: clear"))
    check("80% is reported", limits_line(pfleet), "Limits: 80% of the cycle budget is used (8/10).")
    check("80% second report silent", limits_line(pfleet), None)
    # stop at: owner line, one notice, relaunch becomes owner, cycle budget first
    program([("alpha", a, "none", "none"), ("beta", b, "none", "none")],
            header=HEADER + "Stop at: 2023-11-14T00:00:00+00:00\n",
            tail="\n## Fleet board\n" + brd("beta", "relaunch", p="10 — cap") + "\n")
    out = pfleet("next", PROG)[1]
    check("stop at passed", out[:3], ["owner alpha \u2014 stop at 2023-11-14T00:00:00+00:00 passed",
                                      "owner beta \u2014 stop at 2023-11-14T00:00:00+00:00 passed",
                                      "hold: clear"])
    check("stop-at is a Limits item", limits_line(pfleet), "Limits: Stop at 2023-11-14T00:00:00+00:00 has passed.")
    check("stop-at reported once", limits_line(pfleet), None)
    program([("alpha", a, "none", "none")], header=HEADER + "Cycle budget: 3\nStop at: 2023-11-14T00:00:00+00:00\n",
            tail="\n## Fleet board\n" + brd("alpha", "relaunch", c=3, p="10 — cap") + "\n")
    check("cycle budget reported before stop at", pfleet("next", PROG)[1][0],
          "owner alpha \u2014 cycle budget spent 3/3")
    program([("alpha", a, "none", "none")], header=HEADER + "Stop at: 2099-01-01T00:00:00+00:00\n")
    out = pfleet("next", PROG)[1]
    check("stop at in the future is quiet", (out[0], limits_line(pfleet)), ("start alpha", None))
    # relaunch obeys after:, resources and lanes exactly as start does
    program([("alpha", a, "none", "db"), ("beta", b, "alpha", "db"), ("gamma", a, "none", "db")],
            tail="\n## Fleet board\n" + brd("alpha", "live") + "\n" + brd("beta", "relaunch", p="1 — x") + "\n" +
                 brd("gamma", "relaunch", p="10 — cap") + "\n")
    out = pfleet("next", PROG)[1]
    check("relaunch waits on after: and resources", out[:3], [
        "live alpha", "wait beta \u2014 after alpha", "wait gamma \u2014 resource db held by alpha"])
    program([("alpha", a, "none", "none"), ("beta", b, "none", "none")],
            tail="\n## Fleet board\n" + brd("alpha", "relaunch", p="10 — cap") + "\n" + brd("beta", "relaunch", p="10 — cap") + "\n")
    out = pfleet("next", PROG, extra={"STU_FLEET_MAX_LANES": "1"})[1]
    check("relaunch waits at the lane cap", out[:2], ["relaunch alpha \u2014 10 \u2014 cap", "wait beta \u2014 lane cap 1/1"])
    # judgment jobs
    j = "\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
    program([("alpha", a, "none", "none")], header=HEADER + "Judgment jobs: 5\n", tail=j)
    check("judgment unknown job is BLOCKED exit 1", pfleet("board", "judgment", PROG, "--job", "nope")[0], 1)
    check("judgment needs --job", pfleet("board", "judgment", PROG)[0], 2)
    for i in range(1, 6):
        rc, out, err = pfleet("board", "judgment", PROG, "--job", "g1")
        check("judgment %d counted" % i, (rc, out), (0, ["judgment-jobs: %d/5" % i]))
        if i < 5:  # a job takes one dispatch per round: stop it and requeue it
            pfleet("board", "idle", PROG, "--job", "g1")
            pfleet("board", "requeue", PROG, "--job", "g1")
    out = pfleet("next", PROG)[1]
    check("judgment notices at 80 and 100", limits_line(pfleet),
          "Limits: 80% of the judgment jobs is used (5/5). 100% of the judgment jobs is used (5/5).")
    check("judgment line in next", out[-1], "judgment-jobs: 5/5")
    pfleet("board", "idle", PROG, "--job", "g1")
    pfleet("board", "requeue", PROG, "--job", "g1")
    rc, out, err = pfleet("board", "judgment", PROG, "--job", "g1")
    check("spent judgment refused 13", (rc, out[0]), (13, "REFUSED fleet-board: judgment jobs spent 5/5"))
    check("spend shows judgment", pfleet("spend", PROG)[1][-2], "judgment-jobs: 5/5")
    program([("alpha", a, "none", "none")], header=HEADER + "Judgment jobs: 5\n", tail=j)
    pfleet("board", "judgment", PROG, "--job", "g1")
    check("judgment 20% has no notice", limits_line(pfleet), None)
    program([("alpha", a, "none", "none")], header=HEADER + "Stop at: 2023-11-14T00:00:00+00:00\n", tail=j)
    rc, out, err = pfleet("board", "judgment", PROG, "--job", "g1")
    check("stop at refuses judgment", (rc, "stop at" in out[0]), (13, True))
    program([("alpha", a, "none", "none")], tail=j)
    check("no judgment limit counts freely", pfleet("board", "judgment", PROG, "--job", "g1")[1], ["judgment-jobs: 1/none"])
    # spend
    program([("alpha", a, "none", "none")], header=HEADER + "Stop at: 2099-01-01T00:00:00+00:00\n")
    check("spend stop-at not passed", pfleet("spend", PROG)[1][-1], "stop-at: 2099-01-01T00:00:00+00:00 (not passed)")
    program([("alpha", a, "none", "none")], header=HEADER + "Stop at: 2023-11-14T00:00:00+00:00\n")
    check("spend stop-at passed", pfleet("spend", PROG)[1][-1], "stop-at: 2023-11-14T00:00:00+00:00 (passed)")
    check("spend never writes", os.path.exists(PROG + ".lock") and "notices" not in open(PROG).read(), True)

R1 = ("R1: q-recurring-label | rec: keep the label | reverses-if: support sees confusion | "
      "precondition: none | row: 7 | verifier: HOLDS | flags: none")
R2 = ("R2: q-new-screen | rec: add the screen | reverses-if: the owner dislikes it | "
      "precondition: hold the deploy until the migration ran | row: 5 | verifier: STALE | "
      "flags: owner-only")
R3 = ("R3: q-export | rec: ship the export | reverses-if: it is slow | precondition: none | "
      "row: 7 | verifier: HOLDS | flags: none")
BRIEF3 = ("BRIEF:\nRun demo: 3 rulings drafted\n1. Keep the label? -> recommend yes. Reverses if "
          "support sees confusion.\n2. Add the screen? -> recommend yes. Reverses if disliked. "
          "[owner-only]\n3. Ship the export? -> recommend yes.\n"
          "Answer: fine | accept 2 | reverse 2, 5 | talk about 3\n")


def drafted_text(obj, draft="/runs/demo/settle/draft.md", n=3):
    rs = [R1, R2, R3][:n]
    brief = BRIEF3 if n == 3 else BRIEF3.replace("3. Ship the export? -> recommend yes.\n", "")
    return ("SETTLER: DRAFTED \u2014 %d rulings ready\nOBJECTIVE: %s\nDRAFT: %s\nRULINGS: %d\n%s\n%s" % (
        n, obj, draft, n, "\n".join(rs), brief))


def written_text(obj, written, unanswered, todos=(), draft="/runs/demo/settle/draft.md", hold="none", n=3):
    rs = [R1, R2, R3][:n]
    return ("SETTLER: WRITTEN \u2014 some written\nOBJECTIVE: %s\nDRAFT: %s\nRULINGS: %d\n%s\n"
            "WRITTEN: %s\nUNANSWERED: %s\nHOLD: %s\n%s" % (
        obj, draft, n, "\n".join(rs), written, unanswered, hold,
        "".join("SCOREBOARD-TODO: %s\n" % x for x in todos)))


def settle_board(slug="alpha", dr="none", w="none", st="settle", p="1 \u2014 q"):
    return "\n## Fleet board\n" + brd(slug, st, c=2, l=1, p=p, dr=dr, w=w) + "\n"


def test_board_v4_and_draft():
    a = objective("a")
    prog_runs = [("alpha", a, "none", "none")]
    program(prog_runs, tail="\n## Fleet board\n" + v3("alpha", "settle", c=2, l=1, p="1 \u2014 q") + "\n")
    check("v3 line reads draft none, written none", pfleet("board", "show", PROG)[1],
          [brd("alpha", "settle", c=2, l=1, p="1 \u2014 q"), FLEET0])
    check("next says settle without a draft", pfleet("next", PROG)[1][0], "settle alpha")
    ret = write(os.path.join(PDIR, "d.txt"), drafted_text(a))
    rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", ret)
    check("draft stores the absolute path", (rc, out), (0, [brd("alpha", "settle", c=2, l=1, p="1 \u2014 q", dr=ret)]))
    check("the write emitted v4", ("draft: %s | written: none | handoff" % ret) in open(PROG).read(), True)
    check("next says brief with a draft", pfleet("next", PROG)[1][0], "brief alpha")
    rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", ret)
    check("a second draft is refused 13", (rc, out[0].startswith("REFUSED fleet-board:")), (13, True))
    # refusals and BLOCKED
    program(prog_runs, tail=settle_board())
    other = objective("other")
    for name, text, code in (
            ("other objective", drafted_text(other), 1),
            ("a WRITTEN return", written_text(a, "R1, R2, R3", "none"), 1),
            ("malformed", drafted_text(a).replace("RULINGS: 3", "RULINGS: 4"), 1),
            ("blocked status", "SETTLER: BLOCKED \u2014 nothing\n", 1)):
        before = open(PROG).read()
        rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", write(os.path.join(PDIR, "x.txt"), text))
        check("draft refuses %s with BLOCKED" % name, (rc, out[-1], out[0].startswith("BLOCKED: "),
              open(PROG).read()), (code, "BLOCKED", True, before))
    check("draft needs --return", pfleet("board", "draft", PROG, "--run", "alpha")[0], 2)
    check("draft unreadable return is 3", pfleet("board", "draft", PROG, "--run", "alpha",
          "--return", os.path.join(PDIR, "nope.txt"))[0], 3)
    for st in ("queued", "live", "relaunch", "owner", "done"):
        program(prog_runs, tail=settle_board(st=st, p="none"))
        rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", ret)
        check("draft refused 13 on %s" % st, (rc, out[0].startswith("REFUSED fleet-board:")), (13, True))
    # a settle run with owner-only still prints settle owner-only without a draft
    program(prog_runs, tail=settle_board(p="2 \u2014 q"))
    check("owner-only unchanged", pfleet("next", PROG)[1][0], "settle alpha owner-only")
    # every reset
    for how in ("requeue", "idle", "record", "launch", "relaunch"):
        o = lifecycle("rs", scoreboard="Run state: stopped \u2014 BLOCKED: x\nCycles used: 4/4\nClosed: NONE\n")
        st = {"requeue": "settle", "idle": "live", "record": "live", "launch": "queued", "relaunch": "relaunch"}[how]
        p = {"relaunch": "10 \u2014 cap"}.get(how, "none")
        program([("alpha", o, "none", "none")], tail=settle_board(st=st, p=p, dr="/x/d.txt", w="1,2"))
        args = ["board", how, PROG, "--run", "alpha"]
        if how == "record":
            args += ["--return", run_ret(os.path.join(PDIR, "rs.txt"), o, cycles="4/4")]
        rc, out, err = pfleet(*args)
        check("%s resets draft and written" % how, (rc, field(out[0], "draft"), field(out[0], "written")),
              (0, "none", "none"))

SB_PLAIN = ("Run state: stopped \u2014 BLOCKED: 1 \u2014 q\nCycles used: 4/4\nUnits issued: S1, S2, S3, S4\n"
            "Closed: S1\nAwaiting approval: NONE\nWaiting: NONE\nParked: S2, S3\nOutstanding: S4\n"
            "Last handoff: /x/h.md\n")
SB_TAIL = "\n## Notes\nParked: S9\nRun state: untouched\n"
SB_LANES = ("Run state: stopped \u2014 BLOCKED: 1 \u2014 q\nCycles used: 4/4\nUnits added: 0/3\n\n"
            "Lane: one\nLane state: stopped \u2014 BLOCKED: q\nUnits issued: A1, A2\nClosed: NONE\n"
            "Awaiting approval: NONE\nWaiting: NONE\nParked: A1\nOutstanding: A2\n\n"
            "Lane: two\nLane state: running\nUnits issued: B1, B2\nClosed: B1\n"
            "Awaiting approval: NONE\nWaiting: NONE\nParked: B2\nOutstanding: NONE\n")


def settle_fixture(sb=SB_PLAIN, name="st", lanes=None, drafted=True):
    o = objective(name, scoreboard=sb, mode="overnight" if lanes else "plain")
    with open(o, "a") as f:
        f.write(SB_TAIL)
    program([("alpha", o, "none", "none") + ((lanes,) if lanes else ())], tail=settle_board())
    d = write(os.path.join(PDIR, name + "-draft.txt"), drafted_text(o))
    if drafted:
        pfleet("board", "draft", PROG, "--run", "alpha", "--return", d)
    return o, d


def wret(o, name, written, unanswered, todos=()):
    return write(os.path.join(PDIR, name + ".txt"), written_text(o, written, unanswered, todos))


def settled(o, name, written, unanswered, todos=()):
    return pfleet("board", "settled", PROG, "--run", "alpha", "--return", wret(o, name, written, unanswered, todos))


def test_board_settled():
    o, d = settle_fixture()
    orig, prog0 = open(o, "rb").read(), open(PROG).read()
    # refusals and BLOCKED, each leaving everything untouched
    cases = (("an add", ("add S9 \u2014 a new export",), 13,
              "REFUSED fleet-board: alpha adds unit S9; settle it with /stu:settle %s" % o),
             ("add after a good todo", ("unpark S2", "add S9 \u2014 x"), 13, "adds unit S9"),
             ("unpark of an unknown id", ("unpark S7",), 13, "unpark S7"),
             ("unpark of a closed id", ("unpark S1",), 13, "unpark S1"),
             ("drop of an unknown id", ("drop S7",), 13, "drop S7"),
             ("drop of a merged id", ("drop S1",), 13, "drop S1"),
             ("a second bad todo after a good one", ("unpark S2", "drop S7"), 13, "drop S7"))
    for name, todos, code, needle in cases:
        rc, out, err = settled(o, "s1", "R1, R2, R3", "none", todos)
        check("%s refused" % name, (rc, needle in out[0], out[0].startswith("REFUSED fleet-board:"),
              open(o, "rb").read() == orig, open(PROG).read() == prog0), (code, True, True, True, True))
    check("the add refusal text exactly", settled(o, "s1", "R1, R2, R3", "none", ("add S9 \u2014 x",))[1],
          ["REFUSED fleet-board: alpha adds unit S9; settle it with /stu:settle %s" % o])
    other = objective("elsewhere")
    for name, text in (("a DRAFTED return", drafted_text(o)),
                       ("another objective", written_text(other, "R1, R2, R3", "none")),
                       ("another DRAFT", written_text(o, "R1, R2, R3", "none", draft="/runs/other.md")),
                       ("a malformed todo", written_text(o, "R1, R2, R3", "none", ("move S2",)))):
        rc, out, err = pfleet("board", "settled", PROG, "--run", "alpha", "--return", write(os.path.join(PDIR, "bad.txt"), text))
        check("%s is BLOCKED exit 1" % name, (rc, out[0].startswith("BLOCKED: "), out[-1],
              open(o, "rb").read() == orig, open(PROG).read() == prog0), (1, True, "BLOCKED", True, True))
    # no Scoreboard
    nosb = o + ".nosb"
    write(nosb, OH + "no scoreboard here\n")
    program([("alpha", nosb, "none", "none")], tail=settle_board(dr=d))
    p0 = open(PROG).read()
    rc, out, err = settled(nosb, "s2", "R1, R2, R3", "none")
    check("no Scoreboard refused 13", (rc, "Scoreboard" in out[0], open(PROG).read()), (13, True, p0))
    # not settle, or no draft
    for st, dr in (("settle", "none"), ("queued", d), ("live", "none"), ("owner", "none"), ("done", "none")):
        program([("alpha", o, "none", "none")], tail=settle_board(st=st, dr=dr, p="none"))
        rc, out, err = settled(o, "s3", "R1, R2, R3", "none")
        check("settled refused 13 on %s/%s" % (st, dr), (rc, out[0].startswith("REFUSED fleet-board:"),
              open(o, "rb").read() == orig), (13, True, True))
    check("settled needs --return", pfleet("board", "settled", PROG, "--run", "alpha")[0], 2)

    # partial answer: unpark S2, drop S3; stays settle with its draft
    o, d = settle_fixture()
    rc, out, err = settled(o, "p1", "R1", "R2, R3", ("unpark S2", "drop S3"))
    check("partial exits 0 with pending last", (rc, out[-1]), (0, "pending alpha: R2, R3"))
    check("partial board line", out[0], brd("alpha", "settle", c=2, l=1, p="1 \u2014 q", dr=d, w="1"))
    want = orig.decode().replace("Parked: S2, S3\n", "Parked: NONE\n", 1).replace(
        "Outstanding: S4\n", "Outstanding: S4, S2\n", 1).replace(
        "Closed: S1\n", "Closed: S1, S3 (dropped by the owner 2023-11-14)\n", 1)
    check("exactly three scoreboard lines changed, Run state untouched", open(o).read(), want)
    check("next says brief again", pfleet("next", PROG)[1][0], "brief alpha")
    mid = open(o, "rb").read()
    rc, out, err = settled(o, "p2", "R1, R2, R3", "none", ("unpark S2", "drop S3"))
    check("final settled requeues", (rc, out[-1], out[0]), (0, "requeued alpha", brd("alpha", "queued", c=2, l=1, p="1 \u2014 q")))
    fin = open(o, "rb").read()
    check("no-op repeats leave the lines; Run state carries the summed counts",
          fin, mid.replace(b"Run state: stopped \xe2\x80\x94 BLOCKED: 1 \xe2\x80\x94 q",
                           "Run state: settled 2023-11-14 \u2014 3 answered, 1 unparked, 0 added, 1 dropped".encode(), 1))
    check("the Notes section untouched", b"## Notes\nParked: S9\nRun state: untouched\n" in fin, True)
    check("sidecar cleared", "alpha" in (json.load(open(PROG + ".settle.json")) if os.path.exists(PROG + ".settle.json") else {}), False)

    # Waiting keeps waiting-on-human
    o, d = settle_fixture(sb=SB_PLAIN.replace("Waiting: NONE", "Waiting: S4 needs: merge acme/app#9"), name="wt")
    rc, out, err = settled(o, "w1", "R1, R2, R3", "none", ("unpark S2",))
    check("waiting lane gives waiting-on-human", (rc, out[-1], "Run state: waiting-on-human\n" in open(o).read()),
          (0, "requeued alpha", True))
    o, d = settle_fixture(sb=SB_PLAIN.replace("Awaiting approval: NONE", "Awaiting approval: S4@br@abc"), name="aw")
    rc, out, err = settled(o, "w2", "R1, R2, R3", "none")
    check("awaiting approval gives waiting-on-human", "Run state: waiting-on-human\n" in open(o).read(), True)
    # everything answered with no todos: nothing to move
    o, d = settle_fixture(name="nt")
    rc, out, err = settled(o, "n1", "R1, R2, R3", "none")
    check("no todos settles with 0 unparked", (rc, "Run state: settled 2023-11-14 \u2014 3 answered, 0 unparked, 0 added, 0 dropped\n" in open(o).read()),
          (0, True))
    # a drop of an outstanding unit
    o, d = settle_fixture(name="do")
    rc, out, err = settled(o, "d1", "R1, R2, R3", "none", ("drop S4",))
    txt = open(o).read()
    check("drop of an outstanding unit", (rc, "Outstanding: NONE\n" in txt,
          "Closed: S1, S4 (dropped by the owner 2023-11-14)\n" in txt, "Units issued: S1, S2, S3, S4\n" in txt),
          (0, True, True, True))
    # overnight: two lanes, a global Run state
    o, d = settle_fixture(sb=SB_LANES, name="ln", lanes="2")
    rc, out, err = settled(o, "l1", "R1, R2, R3", "none", ("unpark A1", "drop B2", "unpark B2"))
    check("an id dropped then unparked in one return", (rc, out[0].startswith("REFUSED")), (13, True))
    rc, out, err = settled(o, "l1", "R1, R2, R3", "none", ("unpark A1", "drop B2"))
    txt = open(o).read()
    check("lane lines edited per lane", (rc, "Parked: NONE\nOutstanding: A2, A1\n" in txt,
          "Closed: B1, B2 (dropped by the owner 2023-11-14)\nAwaiting approval: NONE\nWaiting: NONE\nParked: NONE\nOutstanding: NONE\n" in txt,
          "Run state: settled 2023-11-14 \u2014 3 answered, 1 unparked, 0 added, 1 dropped\n" in txt), (0, True, True, True))
    # a v3 board settles into v4
    o, d = settle_fixture(name="v3")
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + v3("alpha", "settle", c=2, l=1, p="1 \u2014 q") + "\n")
    rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", d)
    check("a v3 board takes a draft", (rc, field(out[0], "draft")), (0, d))


SB_SKIM = ("Run state: stopped \u2014 DONE\nCycles used: 2/4\nUnits issued: S1, S2\n"
           "Closed: S1, S2\nAwaiting approval: NONE\nWaiting: NONE\nParked: NONE\nOutstanding: NONE\n"
           "Last handoff: /x/h.md\n")


def test_skim_only_run_settles_to_done():
    """A finished run (every unit closed, nothing parked) whose handoff carries only [skim]
    decisions: record -> settle -> draft -> brief -> answer -> settled -> done, no relaunch."""
    o = objective("skim", scoreboard=SB_SKIM)
    program([("alpha", o, "none", "none")])
    pfleet("board", "launch", PROG, "--run", "alpha")
    r = run_ret(os.path.join(PDIR, "skim-ret.txt"), o, run="DONE", cond="none", nxt="settle",
                state="stopped \u2014 DONE", cycles="2/4")
    rc, out, err = pfleet("board", "record", PROG, "--run", "alpha", "--return", r)
    check("skim: DONE + stopped records as settle", (rc, out[0].split(" | ")[1]), (0, "state: settle"))
    check("skim: next says settle", pfleet("next", PROG)[1][0], "settle alpha")
    d = write(os.path.join(PDIR, "skim-draft.txt"), drafted_text(o))
    rc, out, err = pfleet("board", "draft", PROG, "--run", "alpha", "--return", d)
    check("skim: draft accepted with nothing parked", rc, 0)
    check("skim: next says brief", pfleet("next", PROG)[1][0], "brief alpha")
    rc, out, err = pfleet("brief", PROG)
    check("skim: brief prints", (rc, out[0]), (0, "Run alpha: 3 rulings drafted"))
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: fine")
    check("skim: answer routes", (rc, out[0].startswith("answer alpha | draft: ")), (0, True))
    before = open(o).read()
    rc, out, err = settled(o, "skim-w", "R1, R2, R3", "none")
    check("skim: settled ends done, never requeued", (rc, out[-1]), (0, "done alpha"))
    check("skim: board line is done with no draft", (field(out[0], "state"), field(out[0], "draft")),
          ("done", "none"))
    check("skim: scoreboard Run state settled", "Run state: settled 2023-11-14" in open(o).read()
          and "Run state: stopped" in before, True)
    check("skim: next says done and starts nothing", pfleet("next", PROG)[1][0], "done alpha")
    # the same shape with a unit still Outstanding stays requeued
    o2 = objective("skim2", scoreboard=SB_SKIM.replace("Outstanding: NONE", "Outstanding: S3"))
    program([("alpha", o2, "none", "none")], tail=settle_board())
    d2 = write(os.path.join(PDIR, "skim2-draft.txt"), drafted_text(o2))
    pfleet("board", "draft", PROG, "--run", "alpha", "--return", d2)
    check("skim: an Outstanding unit still requeues", settled(o2, "skim2-w", "R1, R2, R3", "none")[1][-1],
          "requeued alpha")


def test_settled_crash_and_guards():
    side = PROG + ".settle.json"
    # crash after the objective write, before the board/sidecar write: the retry counts the same
    for finishing in (True, False):
        o, d = settle_fixture(name="cr%d" % finishing)
        prog0 = open(PROG).read()
        un = "none" if finishing else "R2, R3"
        rc, out, err = settled(o, "c1", "R1, R2, R3" if finishing else "R1", un, ("unpark S2", "drop S3"))
        if os.path.exists(side):
            os.remove(side)
        write(PROG, prog0)
        rc, out, err = settled(o, "c1", "R1, R2, R3" if finishing else "R1", un, ("unpark S2", "drop S3"))
        if not finishing:
            rc, out, err = settled(o, "c2", "R1, R2, R3", "none", ("unpark S2", "drop S3"))
        check("retry after a crash (finishing=%s) keeps the counts" % finishing,
              (rc, "Run state: settled 2023-11-14 — 3 answered, 1 unparked, 0 added, 1 dropped\n" in open(o).read()),
              (0, True))
    # a retried identical partial call is idempotent on the sidecar
    o, d = settle_fixture(name="cs")
    settled(o, "s1", "R1", "R2, R3", ("unpark S2", "drop S3"))
    first = open(side).read()
    settled(o, "s1", "R1", "R2, R3", ("unpark S2", "drop S3"))
    check("sidecar holds id sets, stable on retry", (open(side).read(), json.load(open(side))["alpha"]["unparked"]),
          (first, ["S2"]))
    # Run state: running refuses before writing
    o, d = settle_fixture(sb=SB_PLAIN.replace("stopped — BLOCKED: 1 — q", "running"), name="rn")
    orig, prog0 = open(o, "rb").read(), open(PROG).read()
    rc, out, err = settled(o, "r1", "R1, R2, R3", "none", ("unpark S2",))
    check("running refused 13, nothing written", (rc, out[0].startswith("REFUSED fleet-board:"), "running" in out[0],
          open(o, "rb").read() == orig, open(PROG).read() == prog0), (13, True, True, True, True))
    # drop of an id already dropped in Closed: with a stale Parked: entry
    sb = SB_PLAIN.replace("Closed: S1\n", "Closed: S1, S3 (dropped by the owner 2023-11-01)\n")
    o, d = settle_fixture(sb=sb, name="dd")
    rc, out, err = settled(o, "dd1", "R1, R2, R3", "none", ("drop S3",))
    txt = open(o).read()
    check("drop of an already-dropped id only cleans the stale list", (rc, "Parked: S2\n" in txt,
          txt.count("S3 (dropped"), "Closed: S1, S3 (dropped by the owner 2023-11-01)\n" in txt,
          "0 unparked, 0 added, 1 dropped" in txt), (0, True, 1, True, True))


def two_drafts():
    """alpha (3 rulings, R1 written) and beta (2 rulings) both with a recorded draft."""
    oa = objective("ba")
    ob = objective("bb")
    program([("alpha", oa, "none", "none"), ("beta", ob, "none", "none"), ("gamma", objective("bc"), "none", "none")],
            tail="\n## Fleet board\n" + "".join(x + "\n" for x in (
                brd("alpha", "settle", p="1 \u2014 q"), brd("beta", "settle", p="1 \u2014 q"), brd("gamma"))))
    da = write(os.path.join(PDIR, "ba-d.txt"), drafted_text(oa, draft="/runs/a/draft.md"))
    db = write(os.path.join(PDIR, "bb-d.txt"), drafted_text(ob, draft="/runs/b/draft.md", n=2))
    pfleet("board", "draft", PROG, "--run", "alpha", "--return", da)
    pfleet("board", "draft", PROG, "--run", "beta", "--return", db)
    return oa, ob, da, db


def test_brief_and_answer():
    program([("alpha", objective("bq0"), "none", "none")], tail=settle_board())
    check("brief with no drafts", pfleet("brief", PROG)[:2], (0, ["brief: none"]))
    check("answer with no drafts is BLOCKED", pfleet("answer", PROG, "--line", "fine")[:2],
          (1, ["BLOCKED: 'fine' answers nothing: no run has a draft", "BLOCKED"]))
    o, d = settle_fixture(name="bq")
    before = open(PROG).read()
    rc, out, err = pfleet("brief", PROG)
    check("brief for one run: the block, a blank line, one Answer line", (rc, out), (0, [
        "Run alpha: 3 rulings drafted",
        "1. Keep the label? -> recommend yes. Reverses if support sees confusion.",
        "2. Add the screen? -> recommend yes. Reverses if disliked. [owner-only]",
        "3. Ship the export? -> recommend yes.", "",
        "Answer: alpha: fine | accept 1 | reverse 1, 2 | talk about 3"]))
    check("brief never writes", open(PROG).read(), before)
    # written items vanish, numbering stays
    rc, out, err = settled(o, "bw", "R1, R3", "R2")
    rc, out, err = pfleet("brief", PROG)
    check("brief hides written items and keeps numbering", out[1:3], [
        "2. Add the screen? -> recommend yes. Reverses if disliked. [owner-only]", ""])
    check("one item left: header singular, answer line uses its number", (out[0], out[-1]), (
        "Run alpha: 3 rulings drafted", "Answer: alpha: fine | accept 2 | reverse 2 | talk about 2"))
    one = stu_fleet.answer_example
    check("answer example, none left", one([]), "fine")
    check("two lines of the block gone", ("1. Keep" in "\n".join(out), "3. Ship" in "\n".join(out)), (False, False))
    # answers, single run
    rc, out, err = pfleet("answer", PROG, "--line", "accept 2")
    check("single run, no prefix", (rc, out), (0, ["answer alpha | draft: /runs/demo/settle/draft.md | line: accept 2"]))
    check("single run with prefix and extra words", pfleet("answer", PROG, "--line", "alpha: reverse 2 because the label is wrong")[1],
          ["answer alpha | draft: /runs/demo/settle/draft.md | line: reverse 2 because the label is wrong"])
    check("fine passes and names the one item it accepts", pfleet("answer", PROG, "--line", "fine")[1][0].endswith(
        "line: fine | fine accepts: 2"), True)
    # the write dispatch's model is read fresh at answer time, so a Fable cap reached since the brief applies
    saved = open(PROG).read()
    first, rest = saved.split("\n", 1)
    write(PROG, first + "\nFable cap: 100%\nModels: supervisor sonnet; judgment fable; fallback sonnet\n" + rest)
    quota(40, fable=100)
    check("an answer line carries the fresh judgment model", lfleet("answer", PROG, "--line", "fine")[1][0],
          "answer alpha | draft: /runs/demo/settle/draft.md | line: fine | fine accepts: 2 | model: sonnet")
    write(PROG, saved)
    for name, line, needle in (("number 0", "accept 0", "outside the draft's 1..3"),
                               ("number past RULINGS", "reverse 2, 4", "reverse 4 is outside"),
                               ("talk about past", "talk about 9", "talk about 9 is outside"),
                               ("already written", "accept 1", "accept 1 is already written"),
                               ("unknown slug", "ghost: fine", "ghost is not a run"),
                               ("twice", "alpha: fine; alpha: accept 2", "alpha is answered twice")):
        rc, out, err = pfleet("answer", PROG, "--line", line)
        check("answer BLOCKED: %s" % name, (rc, out[-1], any(needle in x for x in out), len(out) >= 2), (1, "BLOCKED", True, True))
    rc, out, err = pfleet("answer", PROG, "--line", "accept 1")
    check("BLOCKED prints nothing but BLOCKED lines", all(x.startswith("BLOCKED") for x in out), True)
    # several runs
    oa, ob, da, db = two_drafts()
    rc, out, err = pfleet("brief", PROG)
    check("brief for several runs: blocks in Runs order, one Answer line", (rc, out[0], out[-1], len([x for x in out if re.match(r"Run \S+: 3 rulings drafted$", x)])),
          (0, "Run alpha: 3 rulings drafted", "Answer per run, one per line or separated by ';': <slug>: <answer>", 2))
    rc, out, err = pfleet("answer", PROG, "--line", "beta: reverse 1\nalpha: fine; ")
    check("several runs answered in Runs order", (rc, out), (0, [
        "answer alpha | draft: /runs/a/draft.md | line: fine | fine accepts: 1, 2, 3",
        "answer beta | draft: /runs/b/draft.md | line: reverse 1"]))
    # a semicolon in prose stays in that run's answer; only `; <slug>:` starts the next run's
    rc, out, err = pfleet("answer", PROG, "--line",
                          "alpha: reverse 2; the label confuses people; keep it short; beta: accept 1")
    check("a semicolon in prose is kept", (rc, out), (0, [
        "answer alpha | draft: /runs/a/draft.md | line: reverse 2; the label confuses people; keep it short",
        "answer beta | draft: /runs/b/draft.md | line: accept 1"]))
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: reverse 2; note: it is risky\nbeta: talk about 2")
    check("a prose `word:` after a semicolon is prose", (rc, out[0]), (
        0, "answer alpha | draft: /runs/a/draft.md | line: reverse 2; note: it is risky"))
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: fine; bta-2: accept 1")
    check("a mistyped run prefix after a semicolon is refused, not read as prose", (
        rc, any("'bta-2' after a ';' looks like a run prefix" in x for x in out)), (1, True))
    # fine accepts every item the line does not otherwise name
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: reverse 2, talk about 3, otherwise fine")
    check("fine accepts only the items not otherwise named", (rc, out[0]), (
        0, "answer alpha | draft: /runs/a/draft.md | line: reverse 2, talk about 3, otherwise fine | fine accepts: 1"))
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: accept 1, 2, 3, fine")
    check("a fine with every item named accepts nothing more", (rc, out[0]), (
        0, "answer alpha | draft: /runs/a/draft.md | line: accept 1, 2, 3, fine"))
    for line in ("alpha: that is not fine", "alpha: the label isn't fine, reverse 2",
                 "alpha: accept 2, the label is fine for now", "alpha: reverse 2 (fine by me otherwise)",
                 "alpha: not really fine"):
        rc, out, err = pfleet("answer", PROG, "--line", line)
        check("a fine inside other words is refused: %s" % line, (rc, any("uses 'fine' inside other words" in x for x in out)),
              (1, True))
    fc = stu_fleet.fine_covers
    check("fine_covers skips written items", fc("fine", 4, [2]), [1, 3, 4])
    check("fine_covers needs the word", fc("refined 2", 3, []), [])
    for text in ("fine", "Fine.", "reverse 2, otherwise fine", "talk about 3; the rest is fine",
                 "accept 1 | fine", "reverse 2. Everything else is fine", "all fine", "reverse 2 and the rest fine"):
        check("a fine clause: %s" % text, bool(fc(text, 3, [])), True)
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: accept 2")
    check("an unanswered run is reported", (rc, out), (0, ["answer alpha | draft: /runs/a/draft.md | line: accept 2", "unanswered beta"]))
    check("beta has 2 rulings", pfleet("answer", PROG, "--line", "alpha: fine; beta: accept 3")[1][:1],
          ["BLOCKED: beta: accept 3 is outside the draft's 1..2"])
    rc, out, err = pfleet("answer", PROG, "--line", "fine")
    check("several runs, no prefix is BLOCKED", (rc, out[0].startswith("BLOCKED: 'fine' names no run")), (1, True))
    rc, out, err = pfleet("answer", PROG, "--line", "gamma: fine")
    check("a run with no draft is BLOCKED", (rc, out[0]), (1, "BLOCKED: gamma has no draft to answer"))
    rc, out, err = pfleet("answer", PROG, "--line", "alpha: fine\nbeta: fine\nbeta: fine")
    check("duplicate across newlines", (rc, out[0]), (1, "BLOCKED: beta is answered twice"))
    check("answer needs --line", pfleet("answer", PROG)[0], 2)
    check("answer and brief never write", ("brief" in open(PROG).read()), False)


def jobline(slug, state="queued", d=0, out="none", stop="none"):
    return "- job %s | state: %s | dispatches: %d | output: %s | stop: %s" % (slug, state, d, out, stop)


GROOM_RET = ("GROOMER: DONE \u2014 filed\nJOB: {job}\nKIND: groom\nOUTPUT: /out/{job}.md\n"
             "ISSUES: 1\nOBJECTIVES: {obj}\nLEDGER: none\nNOT-REACHED: 0\n")
DESIGN_RET = ("DESIGNER: READY \u2014 drawn\nJOB: d1\nROUND: 1\nOUTPUT: {out}\n"
              "ARTIFACTS: /x/a.png\nDECISION: which one\nD1: a | first (recommended)\nD2: b | second\n"
              "NOT-REACHED: 0\n")


def jobs_of(path=None):
    return [ln for ln in open(path or PROG).read().splitlines() if ln.startswith("- job ")]


def test_judgment_jobs():
    a = objective("ja")
    fedobj = os.path.join(PDIR, "fed-objective.md")
    if os.path.exists(fedobj):
        os.remove(fedobj)
    tail = ("\n## Judgment work\n- g1: groom | scope: s | output: /out | feeds: none\n"
            "- g2: groom | scope: s | output: /out | feeds: beta\n"
            "- d1: design | scope: s | output: " + PDIR + " | feeds: none\n")
    program([("alpha", a, "none", "none"), ("beta", fedobj, "none", "none")], tail=tail)
    rc, out, err = pfleet("program", "check", PROG)
    check("a fed run's missing objective is info, not a problem", rc, 0)
    check("program check says pending", "run beta: objective pending (fed by g2)" in out, True)
    out = pfleet("next", PROG)[1]
    check("v4 board reads every job queued; fed run waits", out[:5], [
        "start alpha", "wait beta \u2014 fed by g2 (queued)", "judge g1", "judge g2", "judge d1"])
    check("a read writes no job lines", jobs_of(), [])
    shown = pfleet("board", "show", PROG)[1]
    at = [i for i, x in enumerate(shown) if x.startswith("- beta | ")]
    check("board show says a fed run waits, under its line", (len(at), shown[at[0] + 1]),
          (1, "  wait: fed by g2 (queued)"))
    check("only the fed run gets a wait line", [x for x in shown if x.startswith("  wait:")],
          ["  wait: fed by g2 (queued)"])
    # v4 -> v5 on first write
    check("judgment counts", pfleet("board", "judgment", PROG, "--job", "g1")[1], ["judgment-jobs: 1/none"])
    check("v5 job lines written for every job", jobs_of(), [
        jobline("g1", "live", 1), jobline("g2"), jobline("d1")])
    check("show prints job lines", [x for x in pfleet("board", "show", PROG)[1] if x.startswith("- job")],
          jobs_of())
    check("live job is not re-dispatched", pfleet("board", "judgment", PROG, "--job", "g1")[0], 13)
    check("next shows live job", "live job g1" in pfleet("next", PROG)[1], True)
    # judged: not live, bad returns, then DONE
    check("judged on a queued job refused", pfleet("board", "judged", PROG, "--job", "g2",
          "--return", write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="g2", obj=fedobj)))[0], 13)
    check("judged needs --return", pfleet("board", "judged", PROG, "--job", "g1")[0], 2)
    bad = write(os.path.join(PDIR, "r.txt"), "GROOMER: DONE \u2014 x\n")
    rc, out, err = pfleet("board", "judged", PROG, "--job", "g1", "--return", bad)
    check("a bad return is BLOCKED exit 1 and changes nothing", (rc, out[-1], jobs_of()[0]),
          (1, "BLOCKED", jobline("g1", "live", 1)))
    wrong = write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="zz", obj="none"))
    check("a return for another job is BLOCKED", pfleet("board", "judged", PROG, "--job", "g1",
          "--return", wrong)[0], 1)
    ok = write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="g1", obj="none"))
    rc, out, err = pfleet("board", "judged", PROG, "--job", "g1", "--return", ok)
    check("groomer DONE -> done with output", (rc, out), (0, [jobline("g1", "done", 1, "/out/g1.md")]))
    check("a done job is printed done", "done job g1" in pfleet("next", PROG)[1], True)
    # fed job: DONE must list the fed objective
    pfleet("board", "judgment", PROG, "--job", "g2")
    nolist = write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="g2", obj="none"))
    rc, out, err = pfleet("board", "judged", PROG, "--job", "g2", "--return", nolist)
    check("a fed job's DONE must list the objective", (rc, "OBJECTIVES must list" in out[0]), (1, True))
    listed = write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="g2", obj=fedobj))
    pfleet("board", "judged", PROG, "--job", "g2", "--return", listed)
    out = pfleet("next", PROG)[1]
    check("done feeder with no objective: owner", out[1].startswith(
        "owner beta \u2014 fed by g2, objective missing or invalid:"), True)
    objective("fed")
    out = pfleet("next", PROG)[1]
    check("done feeder with a valid objective: the run starts", out[1], "start beta")
    # SPLIT, BLOCKED, usage limit, requeue
    tail2 = ("\n## Judgment work\n- g1: groom | scope: s | output: /out | feeds: none\n"
             "- g2: audit | scope: s | output: /out | feeds: none\n")
    program([("alpha", a, "none", "none")], tail=tail2)
    pfleet("board", "judgment", PROG, "--job", "g1")
    split = write(os.path.join(PDIR, "r.txt"), "GROOMER: SPLIT \u2014 wide\nJOB: g1\nKIND: groom\n"
                  "OUTPUT: /out/g1.md\nISSUES: none\nOBJECTIVES: none\nLEDGER: none\nNOT-REACHED: 2\n"
                  "SPLIT: 2\nS1: one\nS2: two\n")
    check("SPLIT -> owner", pfleet("board", "judged", PROG, "--job", "g1", "--return", split)[1],
          [jobline("g1", "owner", 1, "/out/g1.md", "split into 2 scopes; add them as Judgment work lines")])
    check("next shows the owner job", "owner job g1 \u2014 split into 2 scopes; add them as Judgment "
          "work lines" in pfleet("next", PROG)[1], True)
    check("requeue --job: owner -> queued", pfleet("board", "requeue", PROG, "--job", "g1")[1],
          [jobline("g1", "queued", 1, "/out/g1.md")])
    check("requeue a queued job refused", pfleet("board", "requeue", PROG, "--job", "g1")[0], 13)
    check("--run and --job are exclusive", pfleet("board", "requeue", PROG, "--run", "alpha",
          "--job", "g1")[0], 2)
    check("requeue needs --run or --job", pfleet("board", "requeue", PROG)[0], 2)
    pfleet("board", "judgment", PROG, "--job", "g1")
    blocked = write(os.path.join(PDIR, "r.txt"), "GROOMER: BLOCKED \u2014 no repo\n")
    check("BLOCKED -> owner with the reason", pfleet("board", "judged", PROG, "--job", "g1",
          "--return", blocked)[1], [jobline("g1", "owner", 2, "/out/g1.md", "BLOCKED \u2014 no repo")])
    pfleet("board", "requeue", PROG, "--job", "g1")
    pfleet("board", "judgment", PROG, "--job", "g1")
    cap = write(os.path.join(PDIR, "r.txt"), "GROOMER: BLOCKED \u2014 usage limit\n")
    out = pfleet("board", "judged", PROG, "--job", "g1", "--return", cap)[1]
    check("usage limit -> queued with the stop", out, [jobline("g1", "queued", 3, "/out/g1.md", "usage limit")])
    out = pfleet("next", PROG)[1]
    check("usage limit pauses every queued job", [x for x in out if x.startswith("owner job")], [
        "owner job g1 \u2014 usage limit; requeue this job to lift the pause for all judgment work",
        "owner job g2 \u2014 usage limit; groom, audit and design paused"])
    check("a dispatch is refused while paused", pfleet("board", "judgment", PROG, "--job", "g2")[0], 13)
    check("requeue --job lifts the pause", pfleet("board", "requeue", PROG, "--job", "g1")[1],
          [jobline("g1", "queued", 3, "/out/g1.md")])
    check("after the lift both queue again", [x for x in pfleet("next", PROG)[1] if x.startswith("judge")], ["judge g1", "judge g2"])
    # idle
    check("idle --job on a queued job refused", pfleet("board", "idle", PROG, "--job", "g1")[0], 13)
    pfleet("board", "judgment", PROG, "--job", "g2")
    check("idle --job: live -> owner", pfleet("board", "idle", PROG, "--job", "g2")[1],
          [jobline("g2", "owner", 1, "none", "idle; stopped")])
    pfleet("board", "judgment", PROG, "--job", "g1")
    shown = pfleet("board", "show", PROG)[1]
    elsewhere = write(os.path.join(PDIR, "r.txt"), GROOM_RET.format(job="g1", obj="none").replace(
        "/out/g1.md", "/elsewhere/g1.md"))
    rc, out, err = pfleet("board", "judged", PROG, "--job", "g1", "--return", elsewhere)
    check("groomer OUTPUT outside the program output is BLOCKED, job stays live", (
        rc, any(x.startswith("BLOCKED: OUTPUT /elsewhere/g1.md") for x in out),
        pfleet("board", "show", PROG)[1]), (1, True, shown))
    check("unknown job on judged is BLOCKED exit 1", pfleet("board", "judged", PROG, "--job", "nope",
          "--return", ok)[0], 1)


def test_design_verdict_loop():
    a = objective("jb")
    rdir = os.path.join(PDIR, "round1")
    os.makedirs(rdir, exist_ok=True)
    vf = os.path.join(rdir, "VERDICT.md")
    if os.path.exists(vf):
        os.remove(vf)
    tail = "\n## Judgment work\n- d1: design | scope: s | output: " + rdir + " | feeds: none\n"
    program([("alpha", a, "none", "none")], header=HEADER + "Judgment jobs: 2\n", tail=tail)
    check("verdict on a queued job refused", pfleet("board", "verdict", PROG, "--job", "d1",
          "--line", "x")[0], 13)
    pfleet("board", "judgment", PROG, "--job", "d1")
    ret = write(os.path.join(PDIR, "dr.txt"), DESIGN_RET.format(out=rdir))
    check("designer READY -> verdict", pfleet("board", "judged", PROG, "--job", "d1", "--return", ret)[1],
          [jobline("d1", "verdict", 1, rdir)])
    check("next shows the verdict job", "verdict job d1 \u2014 " + rdir in pfleet("next", PROG)[1], True)
    check("verdict needs --line", pfleet("board", "verdict", PROG, "--job", "d1")[0], 2)
    check("verdict without --done queues the next round",
          pfleet("board", "verdict", PROG, "--job", "d1", "--line", "option 2, wider")[1],
          [jobline("d1", "queued", 1, rdir)])
    check("VERDICT.md has the dated line", open(vf).read(), "2023-11-14 \u2014 option 2, wider\n")
    pfleet("board", "judgment", PROG, "--job", "d1")
    pfleet("board", "judged", PROG, "--job", "d1", "--return", ret)
    check("--done finishes the job", pfleet("board", "verdict", PROG, "--job", "d1",
          "--line", "approved", "--done")[1], [jobline("d1", "done", 2, rdir)])
    check("VERDICT.md is appended, not replaced", open(vf).read().splitlines()[-1],
          "2023-11-14 \u2014 approved")
    check("judgment count is one per round", pfleet("next", PROG)[1][-1], "judgment-jobs: 2/2")
    # a job whose output is not an existing directory
    tail = "\n## Judgment work\n- d1: design | scope: s | output: /nonexistent/x | feeds: none\n"
    program([("alpha", a, "none", "none")], tail=tail)
    pfleet("board", "judgment", PROG, "--job", "d1")
    shown = pfleet("board", "show", PROG)[1]
    rc, out, err = pfleet("board", "judged", PROG, "--job", "d1", "--return",
           write(os.path.join(PDIR, "dr.txt"), DESIGN_RET.format(out="/nonexistent/x")))
    check("READY with a missing OUTPUT directory is BLOCKED exit 1", rc, 1)
    check("BLOCKED names the output", any(x.startswith("BLOCKED: OUTPUT /nonexistent/x") for x in out), True)
    check("the job stays live, nothing written", pfleet("board", "show", PROG)[1], shown)
    # a READY whose OUTPUT is an existing directory that is not the job's output
    other = os.path.join(PDIR, "other-round")
    os.makedirs(other, exist_ok=True)
    tail = "\n## Judgment work\n- d1: design | scope: s | output: " + rdir + " | feeds: none\n"
    program([("alpha", a, "none", "none")], tail=tail)
    pfleet("board", "judgment", PROG, "--job", "d1")
    shown = pfleet("board", "show", PROG)[1]
    rc, out, err = pfleet("board", "judged", PROG, "--job", "d1", "--return",
           write(os.path.join(PDIR, "dr.txt"), DESIGN_RET.format(out=other)))
    check("designer OUTPUT that is not the program output is BLOCKED", (
        rc, any("not the program line's output" in x for x in out)), (1, True))
    check("the job stays live, nothing written (designer OUTPUT)", pfleet("board", "show", PROG)[1], shown)
    # requeue from verdict is the escape hatch
    pfleet("board", "judged", PROG, "--job", "d1", "--return",
           write(os.path.join(PDIR, "dr.txt"), DESIGN_RET.format(out=rdir)))
    check("requeue --job: verdict -> queued, output kept", pfleet("board", "requeue", PROG, "--job", "d1")[1],
          [jobline("d1", "queued", 1, rdir)])


def test_job_grammar():
    a = objective("jc")
    program([("alpha", a, "none", "none")],
            tail="\n## Judgment work\n- alpha: groom | scope: s | output: /o | feeds: none\n")
    rc, out, err = pfleet("program", "check", PROG)
    check("a job slug equal to a run slug is a problem", (rc, any("same slug as a run" in x for x in out)), (1, True))
    program([("alpha", a, "none", "none")],
            tail="\n## Judgment work\n- fleet: groom | scope: s | output: /o | feeds: none\n")
    check("a job slug fleet is a problem", pfleet("program", "check", PROG)[0], 1)
    program([("alpha", a, "none", "none")],
            tail="\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
                 "\n## Fleet board\n" + jobline("g1", "bogus") + "\n")
    check("an unknown job state is a malformed line (3)", pfleet("next", PROG)[0], 3)
    program([("alpha", a, "none", "none")],
            tail="\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
                 "\n## Fleet board\n" + jobline("zz") + "\n")
    check("a job line for no Judgment work line is rejected (3)", pfleet("next", PROG)[0], 3)


def only_line_differs(before, after, at, want):
    """True when after is before with exactly line index `at` replaced by `want`."""
    b, a = before.splitlines(keepends=True), after.splitlines(keepends=True)
    return len(b) == len(a) and all(x == y for i, (x, y) in enumerate(zip(b, a)) if i != at) and a[at] == want


def test_set_cap_and_budget():
    o = lifecycle(scoreboard="Run state: running\nCycles used: 3/4\nClosed: NONE\n")
    before = open(o).read()
    prog_before = open(PROG, "rb").read()
    rc, out, err = pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", "9")
    after = open(o).read()
    check("set-cap prints old and new", (rc, out), (0, ["fleet-board: alpha cycle cap 4 -> 9"]))
    check("set-cap changes only the header line", only_line_differs(
        before, after, 2, "Written 2026-01-01. Mode: plain. Cycle cap: 9.\n"), True)
    check("set-cap leaves the scoreboard denominator and the program", ("Cycles used: 3/4" in after,
          open(PROG, "rb").read()), (True, prog_before))
    check("objective_facts reads the new cap", stu_fleet.objective_facts(o)[0], 9)
    frozen = open(o, "rb").read()
    rc, out, err = pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", "2")
    check("set-cap below cycles used refused 13", (rc, out[0].startswith("REFUSED "), open(o, "rb").read()),
          (13, True, frozen))
    rc, out, err = pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", "3")
    check("set-cap equal to cycles used accepted", rc, 0)
    for bad in ("0", "x", "-1", "2.5"):
        check("set-cap --cap %s is usage" % bad, pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", bad)[0], 2)
    check("set-cap needs --cap", pfleet("board", "set-cap", PROG, "--run", "alpha")[0], 2)
    o2 = objective("nocap", cap="", scoreboard="Run state: running\nCycles used: 0/4\n")
    program([("alpha", o2, "none", "none")])
    frozen = open(o2, "rb").read()
    rc, out, err = pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", "5")
    check("set-cap with no Cycle cap line is refused (the program check blocks it, 1), objective untouched", (rc, open(o2, "rb").read()), (1, frozen))
    # a Cycle cap line below the first heading is not the header
    write(o2, "# Objective: nocap\n\n## Scoreboard\nCycle cap: 4\nCycles used: 0/4\n")
    frozen = open(o2, "rb").read()
    check("a Cycle cap below the first heading is not the header", (
        pfleet("board", "set-cap", PROG, "--run", "alpha", "--cap", "5")[0], open(o2, "rb").read()), (1, frozen))

    # set-budget
    o = lifecycle(header=HEADER + "Cycle budget: 20\n")
    pfleet("board", "launch", PROG, "--run", "alpha")
    pfleet("board", "record", PROG, "--run", "alpha", "--return", run_ret(os.path.join(PDIR, "sb.txt"), o, cycles="3/4"))
    text = open(PROG).read()
    used = sum(b["cycles"] for b in stu_fleet.effective_board(stu_fleet.load_program(PROG)))
    rc, out, err = pfleet("board", "set-budget", PROG, "--budget", "30")
    check("set-budget prints old and new", (rc, out), (0, ["fleet-board: cycle budget 20 -> 30"]))
    check("set-budget changes only that line", only_line_differs(
        text, open(PROG).read(), text.splitlines().index("Cycle budget: 20"), "Cycle budget: 30\n"), True)
    check("program check reads it", "cycle-budget: 30" in pfleet("program", "check", PROG)[1], True)
    frozen = open(PROG, "rb").read()
    rc, out, err = pfleet("board", "set-budget", PROG, "--budget", str(used - 1))
    check("set-budget below the used total refused 13", (used > 0, rc, open(PROG, "rb").read()), (True, 13, frozen))
    check("set-budget equal to the used total accepted", pfleet("board", "set-budget", PROG, "--budget", str(used))[0], 0)
    rc, out, err = pfleet("board", "set-budget", PROG, "--budget", "none")
    check("set-budget none accepted", (rc, "Cycle budget: none" in open(PROG).read()), (0, True))
    for bad in ("0", "x", "-3"):
        check("set-budget --budget %s is usage" % bad, pfleet("board", "set-budget", PROG, "--budget", bad)[0], 2)
    check("set-budget takes no --run", pfleet("board", "set-budget", PROG, "--run", "alpha", "--budget", "9")[0], 2)
    # an absent line is added after the header
    lifecycle()
    text = open(PROG).read()
    rc, out, err = pfleet("board", "set-budget", PROG, "--budget", "12")
    new = open(PROG).read()
    check("set-budget adds a missing line and says sum-of-caps", (rc, out, new), (
        0, ["fleet-board: cycle budget sum-of-caps -> 12"], text.replace("Settle mode: draft\n", "Settle mode: draft\nCycle budget: 12\n")))
    # a program that already fails its check is refused and left unchanged
    write(PROG, open(PROG).read() + "\nnot a section line\n")
    broken = open(PROG, "rb").read()
    rc, out, err = pfleet("board", "set-budget", PROG, "--budget", "13")
    check("set-budget on a program that fails its check changes nothing", (rc, open(PROG, "rb").read()), (1, broken))


QUOTA_FILE = os.path.join(TMP, "quota-reading.txt")
QUOTA_CMD = os.path.join(TMP, "fake-quota")
write(QUOTA_CMD, "#!/bin/sh\n[ \"$(head -n1 %s)\" = FAIL ] && { echo boom >&2; exit 1; }\ncat %s\n" % (QUOTA_FILE, QUOTA_FILE))
os.chmod(QUOTA_CMD, 0o755)


def quota(seven_day, fable=None):
    write(QUOTA_FILE, "seven_day: %s%% resets 2023-11-20T00:00:00Z\n%s" % (
        seven_day, "" if fable is None else "seven_day_fable: %s%% resets 2023-11-20T00:00:00Z\n" % fable))


def lfleet(*args, free="500", cmd=QUOTA_CMD, **kw):
    """pfleet with the quota command faked (a script printing `seven_day: N% resets ...`) and the
    free disk space injected, never the real volume."""
    kw.setdefault("extra", {})
    kw["extra"].update({"STU_FLEET_QUOTA_COMMAND": cmd, "STU_FLEET_FREE_GB": free})
    return pfleet(*args, **kw)


def limits_line(fl=None, **kw):
    """Run `report`, confirm the batch with --sent, and return its Limits line (None when absent)."""
    fl = fl or lfleet
    rc, out, err = fl("report", PROG, **kw)
    line = [x for x in out if x.startswith("Limits:")]
    for x in out:
        if x.startswith("batch: "):
            fl("report", PROG, "--sent", x[len("batch: "):], **kw)
    return line[0] if line else None


def test_standing_limits_check():
    a = objective("sl0")
    ok = HEADER + "Quota cap: 88%\nFable cap: 100%\nModels: supervisor sonnet; judgment opus; fallback sonnet\nDisk floor: 100G\n"
    program([("alpha", a, "none", "none")], header=ok)
    rc, out, err = lfleet("program", "check", PROG)
    check("standing headers parse", (rc, out[-1], "quota-cap: 88%" in out, "models: supervisor sonnet; judgment opus; fallback sonnet" in out,
                                      "disk-floor: 100G" in out), (0, "OK", True, True, True))
    for name, line in (("quota above 100", "Quota cap: 101%"), ("quota no percent sign", "Quota cap: 88"),
                       ("quota zero", "Quota cap: 0%"), ("fable word", "Fable cap: lots"),
                       ("disk no unit", "Disk floor: 100"), ("disk zero", "Disk floor: 0G"),
                       ("models missing a seat", "Models: supervisor sonnet; judgment opus"),
                       ("models unknown model", "Models: supervisor gpt; judgment opus; fallback sonnet"),
                       ("models seat twice", "Models: supervisor sonnet; supervisor opus; judgment opus; fallback sonnet"),
                       ("models fallback fable", "Models: supervisor sonnet; judgment opus; fallback fable"),
                       ("models fallback inherit", "Models: supervisor sonnet; judgment opus; fallback inherit"),
                       ("fable cap with no models line", "Fable cap: 100%"),
                       ("models none", "Models: none")):
        program([("alpha", a, "none", "none")], header=HEADER + line + "\n")
        rc, out, err = lfleet("program", "check", PROG)
        check("check refuses " + name, (rc, out[-1]), (1, "BLOCKED"))
    program([("alpha", a, "none", "none")], header=HEADER + "Quota cap: 88%\nQuota cap: 90%\n")
    check("check refuses a header twice", lfleet("program", "check", PROG)[0], 1)
    for line in ("Quota cap: 88%", "Fable cap: 50%"):
        program([("alpha", a, "none", "none")], header=HEADER + line + "\n")
        rc, out, err = lfleet("program", "check", PROG, cmd="")
        check("a cap with no quota_command is refused: " + line, (rc, "quota_command" in out[0]), (1, True))
    program([("alpha", a, "none", "none")], header=HEADER + "Quota cap: none\nFable cap: none\nDisk floor: 100G\n")
    check("no cap needs no quota_command", lfleet("program", "check", PROG, cmd="")[0], 0)


def test_quota_cap_and_disk_floor():
    a, b = objective("sl1"), objective("sl2")
    j = "\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
    g = objective("sl2g", scoreboard=SB)
    runs = [("alpha", a, "none", "none"), ("beta", b, "none", "none"), ("gamma", g, "none", "none")]
    tail = "\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n" + brd("gamma", "relaunch", p="10 \u2014 cap") + "\n"
    program(runs, header=HEADER + "Quota cap: 88%\n", tail=j + tail)
    open(PROG + ".limits.log", "w").close()
    os.remove(PROG + ".limits.log")
    quota(91)
    rc, out, err = lfleet("next", PROG)
    check("at the quota cap: nothing starts, the live run is untouched", out[:3], [
        "live alpha", "wait beta \u2014 quota 91% at cap 88%", "wait gamma \u2014 quota 91% at cap 88%"])
    check("at the cap a judgment job waits, one owner fleet line names the cap", out[3:5], [
        "wait job g1 \u2014 quota 91% at cap 88%", "owner fleet \u2014 quota 91% at cap 88%"])
    check("the wave line shows the reading", out[-1], "quota: 91%/88%")
    check("the reading is logged with the time", open(PROG + ".limits.log").read(),
          "2023-11-14T22:13:20Z seven_day=91%\n")
    check("the 80% notice is a Limits item", limits_line(),
          "Limits: quota is at 80% of its cap (91% of 88%). quota is at its cap (91% of 88%), so nothing new starts.")
    rc, out, err = lfleet("board", "relaunch", PROG, "--run", "gamma")
    check("relaunch refused 13 at the cap, nothing written", (rc, out[0].startswith("REFUSED "), "quota 91% at cap 88%" in out[0]), (13, True, True))
    rc, out, err = lfleet("board", "judgment", PROG, "--job", "g1")
    check("judgment refused 13 at the cap", (rc, "quota 91% at cap 88%" in out[0]), (13, True))
    # exactly at the cap counts; one below does not
    quota(88)
    check("exactly at the cap holds", lfleet("next", PROG)[1][1], "wait beta \u2014 quota 88% at cap 88%")
    quota(87)
    out = lfleet("next", PROG)[1]
    check("under the cap, starts and judging run", (out[1], out[3]), ("start beta", "judge g1"))
    check("nothing printed about the cap under it", [x for x in out if x.startswith("owner fleet")], [])
    rc, out, err = lfleet("board", "relaunch", PROG, "--run", "gamma", extra={"STU_FLEET_NONCE": NONCE})
    check("relaunch allowed under the cap", (rc, out[-1]), (0, "nonce: " + NONCE))
    # the 80% notice is not a hold
    program(runs[:2], header=HEADER + "Quota cap: 88%\n")
    quota(72)
    out = lfleet("next", PROG)[1]
    check("80% of the cap: a notice once, still starts", (out[1], limits_line()), (
        "start beta", "Limits: quota is at 80% of its cap (72% of 88%)."))
    check("the 80% notice is silent the second time", limits_line(), None)
    quota(10)
    program(runs[:2], header=HEADER + "Quota cap: none\n")
    open(PROG + ".limits.log", "w").close()
    check("cap none reads nothing", (lfleet("next", PROG, cmd="/no/such/command")[1][1], open(PROG + ".limits.log").read()), ("start beta", ""))
    # disk floor, free space injected
    program(runs[:2], header=HEADER + "Disk floor: 100G\n", tail=j)
    out = lfleet("next", PROG, free="64.5")[1]
    check("disk floor holds the first start", out[0], "wait alpha \u2014 disk 64.5G below floor 100G")
    check("disk floor owner line and wave line", ("owner fleet \u2014 disk 64.5G below floor 100G" in out, out[-1]), (True, "disk: 64.5G/100G"))
    check("disk holds judging too", "wait job g1 \u2014 disk 64.5G below floor 100G" in out, True)
    check("at the floor does not hold", lfleet("next", PROG, free="100")[1][0], "start alpha")
    check("the disk reading is logged", open(PROG + ".limits.log").read().splitlines()[-1].endswith("disk_free=100.0G"), True)
    check("quota and disk both hold", [x for x in lfleet("next", PROG, free="5")[1] if x.startswith("owner fleet")],
          ["owner fleet \u2014 disk 5G below floor 100G"])


def test_fable_cap_and_models():
    a, b = objective("sl3"), objective("sl4")
    j = "\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
    runs = [("alpha", a, "none", "none")]
    hdr = HEADER + "Fable cap: 100%\nModels: supervisor fable; judgment fable; fallback sonnet\n"
    program(runs, header=hdr, tail=j)
    quota(40, fable=30)
    out = lfleet("next", PROG)[1]
    check("under the Fable cap the seats keep fable", out[:2], ["start alpha | model: fable", "judge g1 | model: fable"])
    quota(40, fable=100)
    out = lfleet("next", PROG)[1]
    check("at the Fable cap, fable seats use the fallback", out[:2], ["start alpha | model: sonnet", "judge g1 | model: sonnet"])
    check("one notice names the fallback", limits_line(), "Limits: the Fable cap is reached (100% of 100%); fable seats use sonnet.")
    check("the notice is silent the second time", limits_line(), None)
    check("the Fable cap is not a hold", [x for x in out if x.startswith("owner fleet")], [])
    program(runs, header=HEADER + "Models: supervisor opus; judgment fable; fallback sonnet\n", tail=j)
    out = lfleet("next", PROG, cmd="")[1]
    check("a Models line with no cap: supervisor and judgment as written", out[:2], ["start alpha | model: opus", "judge g1 | model: fable"])
    program(runs, header=HEADER + "Models: supervisor inherit; judgment opus; fallback opus\n", tail=j)
    check("inherit is printed as the value", lfleet("next", PROG)[1][0], "start alpha | model: inherit")
    program(runs, header=HEADER + "Fable cap: 100%\nModels: supervisor inherit; judgment inherit; fallback opus\n", tail=j)
    quota(40, fable=100)
    check("at the Fable cap, inherit seats use the fallback", lfleet("next", PROG)[1][:2],
          ["start alpha | model: opus", "judge g1 | model: opus"])
    program(runs, header=HEADER, tail=j)
    check("no Models line leaves the lines as they were", lfleet("next", PROG)[1][:2], ["start alpha", "judge g1"])
    sb = objective("sl3s")
    program(runs, header=HEADER + "Fable cap: 100%\nModels: supervisor sonnet; judgment fable; fallback opus\n",
            tail="\n## Fleet board\n" + brd("alpha", "settle", p="none") + "\n")
    quota(40, fable=30)
    check("a settle line carries the judgment model", lfleet("next", PROG)[1][0], "settle alpha | model: fable")
    quota(40, fable=100)
    check("at the Fable cap the settle line uses the fallback", lfleet("next", PROG)[1][0], "settle alpha | model: opus")
    # relaunch carries the model too
    o = relaunch_setup(header=HEADER + "Models: supervisor sonnet; judgment opus; fallback sonnet\n")
    check("a relaunch line carries the model", pfleet("next", PROG)[1][0],
          "relaunch alpha \u2014 10 \u2014 cycle cap exhausted | model: sonnet")


def test_quota_reading_fails():
    a, b = objective("sl5"), objective("sl6")
    runs = [("alpha", a, "none", "none"), ("beta", b, "none", "none")]
    program(runs, header=HEADER + "Quota cap: 88%\n")
    write(QUOTA_FILE, "FAIL\n")
    rc, out, err = lfleet("next", PROG)
    why = "quota command exited 1"
    def note(why):
        return ("Limits: the quota reading failed (%s); the cap is not enforced until a reading succeeds." % why)
    note0 = note(why)
    check("a failed reading holds nothing and notices once", (rc, out[0], limits_line()), (0, "start alpha", note0))
    check("the failure is logged", open(PROG + ".limits.log").read().splitlines()[-1], "2023-11-14T22:13:20Z quota-failed " + why)
    check("the notice is not repeated while it keeps failing", limits_line(), None)
    g = objective("slqf", scoreboard=SB)
    j = "\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
    program([("alpha", g, "none", "none")], header=HEADER + "Quota cap: 88%\n", tail=j + "\n## Fleet board\n" + brd("alpha", "relaunch", p="10 \u2014 cap") + "\n")
    check("relaunch runs through a failed reading", lfleet("board", "relaunch", PROG, "--run", "alpha", extra={"STU_FLEET_NONCE": NONCE})[0], 0)
    check("judgment runs through a failed reading", lfleet("board", "judgment", PROG, "--job", "g1")[0], 0)
    program(runs, header=HEADER + "Quota cap: 88%\n")
    quota(10)
    check("a good reading is quiet and re-arms the notice", limits_line(), None)
    write(QUOTA_FILE, "FAIL\n")
    check("a later failure notices again", limits_line(), note0)
    quota(10)
    limits_line()  # a good reading re-arms the notice
    write(QUOTA_FILE, "weekly: 3%\n")
    check("output with no seven_day line is a failed reading", limits_line(), note("quota command printed no seven_day line"))
    quota(20)
    limits_line()  # a good reading re-arms the notice
    check("a command that cannot run is a failed reading", (lfleet("next", PROG, cmd="/no/such/command")[0],
          "quota reading failed" in (limits_line(cmd="/no/such/command") or "")), (0, True))
    program(runs, header=HEADER + "Fable cap: 90%\nModels: supervisor opus; judgment opus; fallback sonnet\n")
    quota(20)
    check("a Fable cap with no seven_day_fable line is a failed reading", limits_line(),
          note("quota command printed no seven_day_fable line"))


def test_set_limit():
    a = objective("sl7")
    runs = [("alpha", a, "none", "none")]
    program(runs, header=HEADER + "Cycle budget: 9\nModels: supervisor opus; judgment opus; fallback sonnet\n")
    for flag, val, line, said in (
            ("--quota", "88%", "Quota cap: 88%", "fleet-board: quota cap none -> 88%"),
            ("--quota", "40", "Quota cap: 40%", "fleet-board: quota cap 88% -> 40%"),
            ("--fable", "100%", "Fable cap: 100%", "fleet-board: fable cap none -> 100%"),
            ("--disk", "100G", "Disk floor: 100G", "fleet-board: disk floor none -> 100G"),
            ("--disk", "80", "Disk floor: 80G", "fleet-board: disk floor 100G -> 80G"),
            ("--models", "supervisor sonnet; judgment opus; fallback sonnet",
             "Models: supervisor sonnet; judgment opus; fallback sonnet", "fleet-board: models supervisor opus; judgment opus; fallback sonnet -> supervisor sonnet; judgment opus; fallback sonnet"),
            ("--quota", "none", "Quota cap: none", "fleet-board: quota cap 40% -> none")):
        before = open(PROG).read()
        rc, out, err = lfleet("board", "set-limit", PROG, flag, val)
        new = open(PROG).read()
        want_lines = [l for l in new.splitlines() if l.startswith(line.split(":")[0] + ":")]
        check("set-limit %s %s" % (flag, val), (rc, out, want_lines), (0, [said], [line]))
        gone = [l for l in before.splitlines() if l not in new.splitlines()]
        check("set-limit %s %s changes only that header" % (flag, val), all(
            l.startswith(line.split(":")[0] + ":") for l in gone), True)
    check("the header sits among the headers, not in a section", open(PROG).read().index("Disk floor:") < open(PROG).read().index("## Runs"), True)
    check("the program still checks", lfleet("program", "check", PROG)[0], 0)
    frozen = open(PROG, "rb").read()
    for flag, val in (("--quota", "150%"), ("--quota", "x"), ("--fable", "0"), ("--disk", "10GB"), ("--disk", "-3"),
                      ("--models", "supervisor sonnet"), ("--models", "none")):
        check("set-limit %s %s is usage, file unchanged" % (flag, val), (lfleet("board", "set-limit", PROG, flag, val)[0], open(PROG, "rb").read()), (2, frozen))
    check("set-limit needs a flag", lfleet("board", "set-limit", PROG)[0], 2)
    rc, out, err = lfleet("board", "set-limit", PROG, "--quota", "50%", cmd="")
    check("a cap with no quota_command is refused, file unchanged", (rc, "quota_command" in out[0], open(PROG, "rb").read()), (1, True, frozen))
    rc, out, err = lfleet("board", "set-limit", PROG, "--quota", "50%", "--disk", "60G")
    check("two flags in one call", (rc, len(out)), (0, 2))
    program(runs, header=HEADER)
    rc, out, err = lfleet("board", "set-limit", PROG, "--fable", "100%", "--models", "supervisor opus; judgment fable; fallback sonnet")
    check("set-limit sets a Fable cap and its Models line in one call", (rc, sorted(l for l in open(PROG).read().splitlines()
          if l.startswith(("Fable cap:", "Models:")))), (0, ["Fable cap: 100%", "Models: supervisor opus; judgment fable; fallback sonnet"]))
    program(runs, header=HEADER)
    frozen = open(PROG, "rb").read()
    rc, out, err = lfleet("board", "set-limit", PROG, "--models", "supervisor opus; judgment fable; fallback sonnet", "--fable", "100%", cmd="")
    check("a refused Fable cap undoes the Models line set in the same call", (rc, open(PROG, "rb").read() == frozen), (1, True))
    check("set-limit takes no --run", lfleet("board", "set-limit", PROG, "--run", "alpha", "--disk", "9G")[0], 2)



def test_free_gb_without_a_config():
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", d], check=True)
    home = tempfile.mkdtemp()  # never the real ~/.stu
    keys = ("STU_FLEET_FREE_GB", "STU_CONFIG", "HOME")
    cwd, saved = os.getcwd(), {k: os.environ.pop(k, None) for k in keys}
    os.environ["HOME"] = home
    seen = []
    real = shutil.disk_usage
    try:
        os.chdir(d)
        stu_fleet.shutil.disk_usage = lambda p: (seen.append(p), real(p))[1]
        try:
            got = stu_fleet.free_gb(os.path.join(d, "program.md"))
        except stu_fleet.Fail as e:
            got = "Fail: %s" % e
        check("a disk floor reads the default run home when there is no Stu config",
              (isinstance(got, float), bool(seen) and os.path.realpath(seen[0]).startswith(os.path.realpath(home))), (True, True))
    finally:
        stu_fleet.shutil.disk_usage = real
        os.chdir(cwd)
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(d, ignore_errors=True)
        shutil.rmtree(home, ignore_errors=True)


def test_set_limit_undo_on_error():
    a = objective("sl9")
    program([("alpha", a, "none", "none")], header=HEADER)
    frozen = open(PROG, "rb").read()
    real = stu_fleet.put_header
    calls = []
    def boom(path, prog, key, v):
        calls.append(key)
        if len(calls) == 2:
            raise stu_fleet.Fail(stu_fleet.EXIT_ERROR, "simulated config error")
        return real(path, prog, key, v)
    stu_fleet.put_header = boom
    try:
        try:
            stu_fleet.board_set_limit({"program": PROG, "models": "supervisor opus; judgment opus; fallback sonnet",
                                       "disk": "50G"})
            raised = False
        except stu_fleet.Fail:
            raised = True
    finally:
        stu_fleet.put_header = real
    check("an error mid set-limit undoes the headers already written", (raised, calls == ["Models", "Disk floor"],
          open(PROG, "rb").read() == frozen), (True, True, True))

SBQ = "Run state: running\nCycles used: 1/4\nMerged: NONE\nReadied: NONE\nClosed: NONE\nLast handoff: /x/h.md\n"


def sb_set(path, text):
    write(path, "# Objective: q\n\nWritten 2026-01-01. Mode: plain. Cycle cap: 4.\n\n## Scoreboard\n\n" + text)


def rep(*args, **kw):
    return pfleet("report", PROG, *args, **kw)


def rep_l(*args, free="500", **kw):
    return lfleet("report", PROG, *args, free=free, **kw)


def batch_id(out):
    return [x[len("batch: "):] for x in out if x.startswith("batch: ")][0]


def test_quiet_report():
    o = objective("qr", scoreboard=SBQ)
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    rc, out, err = rep()
    check("a live board with nothing new is silent", (rc, out), (0, ["report: nothing"]))
    sb_set(o, SBQ.replace("Merged: NONE", "Merged: u1@abcdef1, u2@abcdef2").replace("Readied: NONE", "Readied: u3@abcdef3, u2@abcdef2"))
    rc, out, err = rep()
    check("new landings and a ready unit are listed once", out[:-1], [
        "Landed: u1 (alpha), u2 (alpha). Ready, not merged: u3 (alpha)."])
    first = batch_id(out)
    rc, out2, err = rep()
    check("an unconfirmed batch reprints with the repeat line", (out2[0], out2[1], batch_id(out2)), (
        "May repeat an earlier message.", out[0], batch_id(out2)))
    first = batch_id(out2)
    check("--sent with a wrong id is refused 13 and changes nothing", (rep("--sent", "nope")[0], batch_id(rep()[1])), (13, first))
    check("--sent confirms the batch", rep("--sent", first), (0, ["sent " + first], ""))
    check("then the report is silent", rep()[1], ["report: nothing"])
    check("the sidecar is valid JSON and no temp file is left", (
        isinstance(json.load(open(PROG + ".report.json")), dict),
        [f for f in os.listdir(os.path.dirname(PROG)) if f.startswith(".fleet-report-")]), (True, []))
    # a torn entry is never a landing; Closed items and drops
    sb_set(o, SBQ.replace("Merged: NONE", "Merged: u1@abcdef1, u2@abc").replace(
        "Closed: NONE", "Closed: u5 (superseded), u6 (dropped by the owner on 2026-02-01)"))
    out = rep()[1]
    check("torn Merged entry ignored; a closed unit is finished another way; a drop is silent",
          out[0], "Finished another way: u5 (alpha).")
    rep("--sent", batch_id(out))
    # done is an item
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "done", c=1, l=1) + "\n")
    out = rep()[1]
    check("an unknown run that is done baselines: the note alone is the report", out[:-1], [
        "Earlier results were taken as the starting point; only new ones are listed."])
    rep("--sent", batch_id(out))
    check("the baseline note is cleared by --sent", rep()[1], ["report: nothing"])
    # asks: numbering is permanent, only the first ask is in full
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    txt = write(os.path.join(PDIR, "ask1.txt"), "line one\nline two\n")
    txt2 = write(os.path.join(PDIR, "ask2.txt"), "other text\n")
    check("ask add", pfleet("ask", "add", PROG, "--key", "k1", "--title", "First question", "--file", txt)[1], ["ask k1 added"])
    check("ask add again updates", pfleet("ask", "add", PROG, "--key", "k1", "--title", "First question", "--file", txt)[1], ["ask k1 updated"])
    pfleet("ask", "add", PROG, "--key", "k2", "--title", "Second question", "--file", txt2)
    rc, out, err = rep()
    check("the first ask is in full, the rest are titles, and a new ask pushes", out[:-1], [
        "Earlier results were taken as the starting point; only new ones are listed.", "Open for you:", "Q1. First question", "line one", "line two", "Q2. Second question", "push: yes"])
    rep("--sent", batch_id(out))
    check("an unchanged ask list is silent", rep()[1], ["report: nothing"])
    check("--open lists the asks without confirming anything", rep("--open")[1], [
        "Open for you:", "Q1. First question", "Q2. Second question"])
    check("ask close by number", pfleet("ask", "close", PROG, "--id", "Q1")[1], ["ask Q1 closed"])
    pfleet("ask", "add", PROG, "--key", "k3", "--title", "Third question", "--file", txt2)
    out = rep()[1]
    check("numbers are never reused", [x for x in out if x.startswith("Q")], ["Q2. Second question", "Q3. Third question"])
    check("close of an unknown number refused 13", pfleet("ask", "close", PROG, "--id", "Q9")[0], 13)
    check("--sent stands alone", rep("--sent", "x", "--open")[0], 2)
    # every ask kind: brief, verdict job, owner run, owner job, limit-grouped
    a2, b2 = objective("qr2"), objective("qr3")
    j = "\n## Judgment work\n- g1: groom | scope: s | output: /o | feeds: none\n"
    program([("alpha", o, "none", "none"), ("beta", a2, "none", "none"), ("gamma", b2, "none", "none")],
            header=HEADER + "Cycle budget: 2\n", tail=j + "\n## Fleet board\n" + brd("alpha", "live", c=2, l=1) + "\n")
    rc, out, err = rep()
    check("runs stopped by one limit are one ask", [x for x in out if x.startswith("Q")], ["Q1. Cycle budget spent 2/2"])
    check("the limit ask lists who waits", any(x.startswith("Waiting: beta, gamma") for x in out), True)
    check("a spent budget is also a Limits item and pushes", (any(x.startswith("Limits:") for x in out), "push: yes" in out), (True, True))
    # standing holds: reported once while true, again after the condition clears and returns
    a3 = objective("qh")
    program([("alpha", a3, "none", "none")], header=HEADER + "Quota cap: 88%\nDisk floor: 100G\n")
    quota(50)
    check("no limit, no report", rep_l()[1], ["report: nothing"])
    quota(90)
    rc, out, err = rep_l(free="50")
    check("quota at cap and disk below floor are Limits items and push", (
        [x for x in out if x.startswith("Limits:")], "push: yes" in out), ([
            "Limits: quota is at 80% of its cap (90% of 88%). quota is at its cap (90% of 88%), so nothing new starts. "
            "free disk is below its floor (50G of 100G), so nothing new starts."], True))
    rep_l("--sent", batch_id(out), free="50")
    check("the same holds are not repeated", rep_l(free="50")[1], ["report: nothing"])
    quota(50)
    check("clearing is quiet", rep_l()[1], ["report: nothing"])
    quota(90)
    out = rep_l()[1]
    check("a hold that returns is reported again", [x for x in out if x.startswith("Limits:")], [
        "Limits: quota is at its cap (90% of 88%), so nothing new starts."])
    # the merge hold
    fleet("hold", "set", "--reason", "main is red")
    out = rep_l(free="500")[1]
    check("the merge hold is a Limits item", any("the merge hold is set: main is red" in x for x in out), True)
    fleet("hold", "clear")
    quota(10)

    # a corrupt sidecar is exit 3, not silence
    write(PROG + ".report.json", "{not json")
    rc, out, err = rep_l()
    check("an unreadable sidecar is exit 3", (rc, "unreadable" in err), (3, True))
    os.remove(PROG + ".report.json")
    # answer refuses accept/reverse/talk about
    program([("alpha", o, "none", "none")])
    rc, out, err = pfleet("answer", PROG, "--line", "accept Q7")
    check("answer refuses accept Q7", (rc != 0, "Q7" in "".join(out) + err), (True, True))



def test_quiet_report_asks():
    # a drafted brief is one ask; --hold-briefs withholds it but keeps its number
    settle_fixture(name="qb")
    out = rep()[1]
    check("a drafted brief is one ask with the brief block and the Answer line", (
        "Q1. Rulings for alpha" in out, "1. Keep the label? -> recommend yes. Reverses if support sees confusion." in out,
        any(x.startswith("Answer: alpha: fine") for x in out), "push: yes" in out), (True, True, True, True))
    program_text = open(PROG).read()
    os.remove(PROG + ".report.json")
    out = rep("--hold-briefs")[1]
    check("--hold-briefs leaves the brief out", [x for x in out if x.startswith("Q")], [])
    out = rep()[1]
    check("the held brief takes the next number once released", [x for x in out if x.startswith("Q")], ["Q1. Rulings for alpha"])
    # two jobs paused by one usage limit are one ask; an owner job and a verdict job are asks of their own
    a = objective("qj")
    tail2 = ("\n## Judgment work\n- g1: groom | scope: s | output: /out | feeds: none\n"
             "- g2: audit | scope: s | output: /out | feeds: none\n")
    program([("alpha", a, "none", "none")], tail=tail2)
    pfleet("board", "judgment", PROG, "--job", "g1")
    cap = write(os.path.join(PDIR, "r.txt"), "GROOMER: BLOCKED \u2014 usage limit\n")
    pfleet("board", "judged", PROG, "--job", "g1", "--return", cap)
    out = rep()[1]
    check("usage-limit jobs are one ask", [x for x in out if x.startswith("Q")], ["Q1. Judgment work is paused by a usage limit"])
    check("it lists both jobs", sum(x.startswith("owner job g") for x in out), 2)
    pfleet("board", "requeue", PROG, "--job", "g1")
    check("a lifted pause drops the ask", rep("--open")[1], ["Open for you: none"])
    pfleet("board", "judgment", PROG, "--job", "g1")
    blocked = write(os.path.join(PDIR, "r.txt"), "GROOMER: BLOCKED \u2014 no repo\n")
    pfleet("board", "judged", PROG, "--job", "g1", "--return", blocked)
    check("an owner job is its own ask", rep("--open")[1][1], "Q2. owner job g1 \u2014 BLOCKED \u2014 no repo")
    rdir = os.path.join(PDIR, "round1")
    os.makedirs(rdir, exist_ok=True)
    vf = os.path.join(rdir, "VERDICT.md")
    if os.path.exists(vf):
        os.remove(vf)
    program([("alpha", a, "none", "none")], header=HEADER + "Judgment jobs: 2\n",
            tail="\n## Judgment work\n- d1: design | scope: s | output: " + rdir + " | feeds: none\n")
    pfleet("board", "judgment", PROG, "--job", "d1")
    ret = write(os.path.join(PDIR, "dr.txt"), DESIGN_RET.format(out=rdir))
    pfleet("board", "judged", PROG, "--job", "d1", "--return", ret)
    check("a design verdict job is a design choice ask", rep("--open")[1][1], "Q1. Design choice: d1")
    # an owner run line
    b = objective("qo", cap="4")
    program([("alpha", b, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "owner", c=2, l=2, p="loop guard \u2014 2 launches closed no unit; last stop: 10 \u2014 cap") + "\n")
    check("an owner run line is an ask", [x for x in rep("--open")[1] if x.startswith("Q")][:1], ["Q1. alpha stopped: two launches closed no unit"])


def test_quiet_report_fixes():
    o = objective("qf", scoreboard=SBQ)
    # --open numbers are saved before they are shown: the asks keep their numbers and close
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    t1 = write(os.path.join(PDIR, "f1.txt"), "one\n")
    pfleet("ask", "add", PROG, "--key", "k1", "--title", "First", "--file", t1)
    check("--open shows the number", rep("--open")[1], ["Open for you:", "Q1. First"])
    check("a number shown by --open is saved", json.load(open(PROG + ".report.json"))["asks"]["added:k1"]["n"], 1)
    check("and its ask closes by that number", pfleet("ask", "close", PROG, "--id", "Q1")[1], ["ask Q1 closed"])
    # an unconfirmed batch survives its condition clearing, and is replayed until --sent
    a3 = objective("qf2")
    program([("alpha", a3, "none", "none")], header=HEADER + "Quota cap: 88%\nDisk floor: 100G\n")
    quota(90)
    out = rep_l()[1]
    first = [x for x in out if x.startswith("Limits:")]
    quota(10)
    out2 = rep_l()[1]
    check("a batch not sent is replayed after its condition clears", (out2[0], [x for x in out2 if x.startswith("Limits:")]),
          ("May repeat an earlier message.", first))
    rep_l("--sent", batch_id(out2))
    check("sent clears it", rep_l()[1], ["report: nothing"])
    check("a hold that cleared before --sent is not marked reported", json.load(open(PROG + ".report.json"))["limits"], [])
    quota(90)
    check("so it is reported again when it returns", [x for x in rep_l()[1] if x.startswith("Limits:")], [
        "Limits: quota is at its cap (90% of 88%), so nothing new starts."])
    quota(10)
    rep_l()
    # a recorded hold that clears before the next --sent is dropped from the reported set
    quota(90)
    rep_l("--sent", batch_id(rep_l()[1]))
    tk = write(os.path.join(PDIR, "lk.txt"), "x\n")
    lfleet("ask", "add", PROG, "--key", "lk", "--title", "Q", "--file", tk)
    out = rep_l()[1]
    quota(10)
    rep_l("--sent", batch_id(out))
    check("a cleared hold is dropped from the reported set at --sent", json.load(open(PROG + ".report.json"))["limits"], [])
    quota(90)
    check("and is reported again on return", any(x.startswith("Limits:") for x in rep_l()[1]), True)
    quota(10)
    rep_l()
    # a notice the fleet line already holds (crash between the notice write and the sidecar save)
    # still replays from the pending batch
    quota(90)
    out = rep_l()[1]
    fleet("hold", "status")
    doc = json.load(open(PROG + ".report.json"))
    check("the pending batch keeps the texts of its limits", sorted(doc["pending"]["texts"]), sorted(
        doc["pending"]["notices"] + doc["pending"]["limits"]))
    quota(10)
    # the baseline note is itself a report, cleared by --sent
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "done", c=1, l=1) + "\n")
    sb_set(o, SBQ.replace("Merged: NONE", "Merged: u1@abcdef1"))
    out = rep()[1]
    check("a seeded board's first report is the baseline note", out[:-1], [
        "Earlier results were taken as the starting point; only new ones are listed."])
    # a malformed sidecar cannot abort a launch
    program([("alpha", objective("qf3"), "none", "none")])
    write(PROG + ".report.json", json.dumps(dict(report_dummy(), confirmed=[1, "a"])))
    rc, out, err = pfleet("board", "launch", PROG, "--run", "alpha")
    check("a malformed report sidecar does not abort board launch", rc, 0)
    # answer refuses any Q<n> anywhere in the reply
    settle_fixture(name="qfa")
    rc, out, err = pfleet("answer", PROG, "--line", "accept 1, Q7")
    check("answer refuses a Q token after a list", (rc, "Q7" in "".join(out)), (1, True))
    rc, out, err = pfleet("answer", PROG, "--line", "fine, as Q3 said")
    check("answer refuses a Q token in free words", (rc, "Q3" in "".join(out)), (1, True))
    # text attaches to the board's own ask, with the same number
    settle_fixture(name="qfb")
    check("--open before attaching", rep("--open")[1][:2], ["Open for you:", "Q1. Rulings for alpha"])
    vt = write(os.path.join(PDIR, "v.txt"), "verdict words here\n")
    rc, out, err = pfleet("ask", "add", PROG, "--key", "brief:alpha", "--file", vt)
    check("ask add brief: attaches", (rc, out), (0, ["ask brief:alpha attached"]))
    out = rep()[1]
    check("the attached text sits in the same ask, with no second ask", (
        "verdict words here" in out, [x for x in out if x.startswith("Q")]), (True, ["Q1. Rulings for alpha"]))
    check("a title with an attach key is refused", pfleet("ask", "add", PROG, "--key", "brief:alpha", "--title", "x", "--file", vt)[0], 2)
    check("nothing to attach to is refused 13", pfleet("ask", "add", PROG, "--key", "verdict:zz", "--file", vt)[0], 13)
    # a design verdict
    rdir = os.path.join(PDIR, "roundf")
    os.makedirs(rdir, exist_ok=True)
    a = objective("qfd")
    program([("alpha", a, "none", "none")], header=HEADER + "Judgment jobs: 2\n",
            tail="\n## Judgment work\n- d1: design | scope: s | output: " + rdir + " | feeds: none\n")
    pfleet("board", "judgment", PROG, "--job", "d1")
    pfleet("board", "judged", PROG, "--job", "d1", "--return", write(os.path.join(PDIR, "dr2.txt"), DESIGN_RET.format(out=rdir)))
    rc, out, err = pfleet("ask", "add", PROG, "--key", "verdict:d1", "--file", vt)
    out = rep()[1]
    check("a design verdict's text rides on its Design choice ask", (
        rc, [x for x in out if x.startswith("Q")], "verdict words here" in out), (0, ["Q1. Design choice: d1"], True))


def sweep_state(**kw):
    sys.path.insert(0, HERE)
    import fleet_sweep
    st = fleet_sweep.empty_state()
    st.update(kw)
    fleet_sweep.save_state(PROG + ".sweep.json", st)


def test_sweep_report():
    o = objective("sw")
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    for p in (".sweep.json", ".report.json", ".sweep.lock", ".sweep.log"):
        if os.path.exists(PROG + p):
            os.remove(PROG + p)
    check("no sweep state, no sweep items", rep()[1], ["report: nothing"])
    sweep_state(stuck=[11, 12], stuck_gen=1, ledger=420, ledger_bucket=4, ledger_gen=1, finished=T0,
                kept={"w1": {"t": T0 - 8 * 86400, "kind": "a"}, "w2": {"t": T0 - 9 * 86400, "kind": "b"}},
                kept_count=2, kept_gen=1, errors={"forge: auth": 3})
    rc, out, err = rep()
    lim = [x for x in out if x.startswith("Limits:")]
    check("stuck, ledger, kept and failing items show once", (
        len(lim), "Stuck PRs: 2 (#11, #12)" in lim[0], "Ledger inbox: 420 entries" in lim[0],
        "Worktrees kept: 2 (1 with unpushed or uncommitted work, 1 PR closed unmerged)" in lim[0],
        "Cleanup failing: forge: auth" in lim[0]), (1, True, True, True, True))
    check("sweep items never push", "push: yes" in out, False)
    out2 = rep()[1]
    check("an unconfirmed batch replays them", (out2[0], lim[0] in out2), ("May repeat an earlier message.", True))
    rep("--sent", batch_id(out2))
    check("confirmed, they are silent", rep()[1], ["report: nothing"])
    sweep_state(stuck=[], stuck_gen=1, ledger=420, ledger_bucket=4, ledger_gen=1, finished=T0)
    check("cleared findings are quiet", rep()[1], ["report: nothing"])
    sweep_state(stuck=[13], stuck_gen=2, ledger=420, ledger_bucket=4, ledger_gen=1, finished=T0)
    check("a finding that returns is reported again", [x for x in rep()[1] if x.startswith("Limits:")],
          ["Limits: Stuck PRs: 1 (#13)."])
    os.remove(PROG + ".report.json")
    os.remove(PROG + ".sweep.json")

    # detached start, gated at 60 minutes, skipped when the lock is held, report never waits
    marker = os.path.join(PDIR, "sweep-marker")
    script = write(os.path.join(PDIR, "fake-sweep.sh"), "#!/bin/sh\necho \"$@\" > %s\nsleep 3\n" % marker)
    os.chmod(script, 0o755)
    ex = {"STU_FLEET_NO_SWEEP": "", "STU_FLEET_SWEEP_COMMAND": script}

    def started():
        for _ in range(40):
            if os.path.exists(marker):
                os.remove(marker)
                return True
            time.sleep(0.1)
        return False
    t = time.time()
    rep(extra=dict(ex))
    check("report starts the sweep when none ever ran, naming the program", started(), True)
    check("report did not wait for the sweep", time.time() - t < 3, True)
    sweep_state(finished=T0 - 30 * 60)
    rep(extra=dict(ex))
    check("a sweep that finished 30 minutes ago is not restarted", started(), False)
    sweep_state(finished=T0 - 61 * 60)
    rep(extra=dict(ex))
    check("one that finished 61 minutes ago is", started(), True)
    sys.path.insert(0, HERE)
    import fleet_sweep
    with fleet_sweep.SweepLock(PROG + ".sweep.lock") as lk:
        rep(extra=dict(ex))
        check("a held lock skips the start", (lk.held, started()), (True, False))
    time.sleep(3.2)

    # one end-to-end sweep: no worktrees, a ledger inbox, a lsof stub, the forge stub
    ledger = os.path.join(PDIR, "ledger")
    os.makedirs(ledger, exist_ok=True)
    for i in range(3):
        write(os.path.join(ledger, "e%d.md" % i), "x\n")
    wt = os.path.join(PDIR, "worktrees")
    os.makedirs(wt, exist_ok=True)
    lsof = write(os.path.join(PDIR, "lsof.sh"), "#!/bin/sh\necho p1\necho n/\n")
    os.chmod(lsof, 0o755)
    os.remove(PROG + ".sweep.json") if os.path.exists(PROG + ".sweep.json") else None
    rc, out, err = pfleet("sweep", PROG, extra={"STU_FLEET_LSOF": lsof, "STU_FLEET_WORKTREES_DIR": wt,
                                                "STU_FLEET_LEDGER_DIR": ledger})
    check("sweep runs end to end and says what it did", (rc, out[:1] and out[0].startswith("sweep: removed 0")), (0, True))
    st = json.load(open(PROG + ".sweep.json"))
    check("it records the ledger count and its finish time", (st["ledger"], st["finished"]), (3, T0))

    # cleanup_command: below the floor, at most every 30 minutes, with a timeout
    program([("alpha", o, "none", "none")], header=HEADER + "Disk floor: 100G\n",
            tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    cm = os.path.join(PDIR, "cleanup-marker")
    cscript = write(os.path.join(PDIR, "cleanup.sh"), "#!/bin/sh\necho x >> %s\n" % cm)
    os.chmod(cscript, 0o755)
    cex = {"STU_FLEET_LSOF": lsof, "STU_FLEET_WORKTREES_DIR": wt, "STU_FLEET_LEDGER_DIR": ledger,
           "STU_FLEET_CLEANUP_COMMAND": cscript, "STU_FLEET_FREE_GB": "50",
           # never the real HOME or the repo's Stu config: its run home may not exist on this machine
           "HOME": os.path.join(PDIR, "home"), "STU_CONFIG": os.path.join(PDIR, "no-such-stu.md")}
    os.remove(PROG + ".sweep.json")
    pfleet("sweep", PROG, extra=dict(cex))
    pfleet("sweep", PROG, extra=dict(cex), now=T0 + 10 * 60)
    check("the cleanup command runs once inside the 30 minute gap", len(open(cm).read().split()), 1)
    pfleet("sweep", PROG, extra=dict(cex), now=T0 + 31 * 60)
    check("and again after it", len(open(cm).read().split()), 2)
    pfleet("sweep", PROG, extra=dict(cex, STU_FLEET_FREE_GB="500"), now=T0 + 90 * 60)
    check("never when free disk is above the floor", len(open(cm).read().split()), 2)
    slow = write(os.path.join(PDIR, "slow.sh"), "#!/bin/sh\nsleep 30\n")
    os.chmod(slow, 0o755)
    os.remove(PROG + ".sweep.json")
    t = time.time()
    pfleet("sweep", PROG, extra=dict(cex, STU_FLEET_CLEANUP_COMMAND=slow, STU_FLEET_CLEANUP_TIMEOUT="1"))
    check("a cleanup command past its timeout is killed and recorded", (
        time.time() - t < 15, "cleanup command timed out" in json.load(open(PROG + ".sweep.json"))["errors"]), (True, True))


def test_sweep_epics():
    o = objective("se")
    program([("alpha", o, "none", "none")], tail="\n## Fleet board\n" + brd("alpha", "live", c=1, l=1) + "\n")
    for p in (".sweep.json", ".report.json", ".sweep.lock", ".sweep.log"):
        if os.path.exists(PROG + p):
            os.remove(PROG + p)
    # report once, grows, clears, through `report` and --sent
    sweep_state(unfiled=[4, 5], unfiled_gen=1, finished=T0)
    lim = [x for x in rep()[1] if x.startswith("Limits:")]
    check("unfiled issues are reported, never pushed", (lim, "push: yes" in rep()[1]), (["Limits: Unfiled issues: 2 (#4, #5)."], False))
    out = rep()[1]
    rep("--sent", batch_id(out))
    check("confirmed, silent", rep()[1], ["report: nothing"])
    sweep_state(unfiled=[4, 5, 6], unfiled_gen=2, finished=T0)
    check("a set that gained an issue is said again", [x for x in rep()[1] if x.startswith("Limits:")],
          ["Limits: Unfiled issues: 3 (#4, #5, #6)."])
    out = rep()[1]
    rep("--sent", batch_id(out))
    sweep_state(unfiled=[], unfiled_gen=2, finished=T0)
    check("an empty set clears it", rep()[1], ["report: nothing"])
    sweep_state(epics_closed=[[7, T0 - 60], [9, T0 - 60]], epics_closed_gen=1, finished=T0)
    check("Epics closed is a Limits item", [x for x in rep()[1] if x.startswith("Limits:")], ["Limits: Epics closed: #7, #9."])
    os.remove(PROG + ".report.json")
    os.remove(PROG + ".sweep.json")

    # one end-to-end sweep against a stub forge: the verbs, their order, and no call when the key is blank
    calls = os.path.join(PDIR, "epic-calls")
    stub = write(os.path.join(PDIR, "epic-forge.sh"), """#!/bin/sh
echo "$@" >> %s
case "$1" in
epics) case "$*" in
       *--issue*) echo "EPIC 10 2023-11-01T00:00:00Z 2 2 2023-11-01T00:00:00Z no no 2 21,org/other#22" ;;
       *) echo "EPIC 10 2023-11-01T00:00:00Z 2 2 2023-11-01T00:00:00Z no no 2 21,org/other#22"
          echo "EPIC 11 2023-11-01T00:00:00Z 0 0 - no no 0 -"
          echo "EPIC 12 2023-11-01T00:00:00Z 1 1 2023-11-01T00:00:00Z yes no 1 23"
          echo "EPIC 13 2023-11-01T00:00:00Z 1 1 2023-11-01T00:00:00Z no reopened 1 24"
          echo "EPIC 14 2023-11-01T00:00:00Z 1 1 2023-11-01T00:00:00Z no marked 1 25" ;; esac; echo OK ;;
unfiled) echo "ISSUE 30 2023-11-10T00:00:00Z no yes no"; echo "ISSUE 31 2023-11-10T00:00:00Z yes no no"; echo OK ;;
epic-close) echo "CLOSED $5"; echo OK ;;
*) echo "ERROR usage"; exit 3 ;;
esac
""" % calls)
    os.chmod(stub, 0o755)
    ledger = os.path.join(PDIR, "ledger")
    wt = os.path.join(PDIR, "worktrees")
    os.makedirs(ledger, exist_ok=True)
    os.makedirs(wt, exist_ok=True)
    lsof = os.path.join(PDIR, "lsof.sh")
    base = {"STU_FLEET_LSOF": lsof, "STU_FLEET_WORKTREES_DIR": wt, "STU_FLEET_LEDGER_DIR": ledger,
            "STU_FLEET_FORGE": stub, "HOME": os.path.join(PDIR, "home"),
            "STU_CONFIG": os.path.join(PDIR, "no-such-stu.md"), "STU_FLEET_GITHUB_REPO": "acme/app"}
    rc, out, err = pfleet("sweep", PROG, extra=dict(base), now=T0)
    check("a blank epic_label makes no forge call at all", (rc, os.path.exists(calls)), (0, False))
    os.remove(PROG + ".sweep.json")
    rc, out, err = pfleet("sweep", PROG, extra=dict(base, STU_FLEET_EPIC_LABEL="epic", STU_FLEET_ISSUE_PROJECT="Board"), now=T0)
    log = open(calls).read().splitlines()
    check("the sweep reads epics, closes only the finished one, then reads unfiled", (
        rc, [l.split()[0] for l in log]), (0, ["epics", "epics", "epic-close", "unfiled"]))
    check("the close carries the repository, issue and comment", (
        "--slug acme/app --issue 10 --body Closed by the fleet sweep: all 2 sub-issues are closed: #21, org/other#22. "
        "Closing as completed. --reason completed" in log[2]), True)
    check("the re-read names the one epic", "--issue 10" in log[1], True)
    check("the unfiled read carries the label and board", ("--label epic" in log[3] and "--project Board" in log[3]), True)
    st = json.load(open(PROG + ".sweep.json"))
    check("the sidecar records both, and the epic already commented on", (st["epics_closed"], st["unfiled"], st["half_closed"]),
          ([[10, T0]], [30, 31], [14]))
    lim = " ".join(x for x in rep()[1] if x.startswith("Limits:"))
    check("the report shows both", ("Epics closed: #10" in lim, "Unfiled issues: 2 (#30, #31)" in lim), (True, True))
    check("and the half-closed one", "Epic #14: commented but close failed" in lim, True)
    # the sweep works on the HOME row, whichever row the cwd is in
    seen = []
    import stu_env
    real = stu_env.resolve
    stu_env.resolve = lambda **kw: seen.append(kw) or {"GITHUB_REPO": "acme/home", "_HOME": True}
    try:
        cwd_row = {"GITHUB_REPO": "acme/other", "_HOME": False, "_ROWS": [{"name": "homerow"}, {"name": "other"}]}
        check("a non-home cfg is re-resolved on the home row", (stu_fleet.home_config(cwd_row)["GITHUB_REPO"], seen), ("acme/home", [{"require_config": True, "repo": "homerow"}]))
        home = {"GITHUB_REPO": "acme/home", "_HOME": True, "_ROWS": [{"name": "homerow"}]}
        check("a home cfg is left alone", (stu_fleet.home_config(home) is home, len(seen)), (True, 1))
    finally:
        stu_env.resolve = real


def report_dummy():
    return {"version": 1, "last_n": 0, "runs": [], "confirmed": [], "asks": {}, "added": {},
            "attached": {}, "limits": [], "note": False, "pending": None}

# ---- plain launch: the check states ---------------------------------------------------

SB0 = "Run state: running\nCycles used: 0/4\nMerged: NONE\nReadied: NONE\nClosed: NONE\nLast handoff: none\n"


def cprogram(runs, header=HEADER, tail=""):
    """runs: (slug, objective, after, check issue or None)."""
    if os.path.exists(PROG + ".report.json"):
        os.remove(PROG + ".report.json")
    return write(PROG, header + "\n## Runs\n" + "".join(
        "- %s: %s | after: %s | resources: none%s\n" % (r[0], r[1], r[2], " | check: #%d" % r[3] if r[3] else "")
        for r in runs) + tail)


def rulings_objective(name, body="", cap="4"):
    return write(os.path.join(PDIR, "%s-objective.md" % name),
                 "# Objective: %s\n\nWritten 2026-01-01. Mode: plain. Cycle cap: %s.\n\n"
                 "## Rulings already given\n\n%s\n## Scoreboard\n\n%s" % (name, cap, body, SB0))


def verdict_file(text):
    return write(os.path.join(PDIR, "verifier-return.md"), text)


def board_row(slug):
    rc, out, err = pfleet("board", "show", PROG)
    return [x for x in out if x.startswith("- %s |" % slug)][0]


def start_check(slug):
    rc, out, err = pfleet("board", "check-start", PROG, "--run", slug)
    return rc, out, [x[len("nonce: "):] for x in out if x.startswith("nonce: ")]


def test_check_states():
    oa = rulings_objective("ca")
    ob = rulings_objective("cb")
    cprogram([("issue-1", oa, "none", 1), ("issue-2", ob, "issue-1", 2)])
    rc, out, err = pfleet("program", "check", PROG)
    check("a check field passes program check", rc, 0)
    rc, out, err = pfleet("board", "show", PROG)
    check("a run with a check field starts in the check state", (out[0].split(" | ")[1], out[1].split(" | ")[1]),
          ("state: check", "state: check"))
    rc, out, err = pfleet("next", PROG)
    check("next prints check for a check run, with the verifier model", (out[0], out[1]), (
        "check issue-1 \u2014 issue #1 | model: sonnet", "check issue-2 \u2014 issue #2 | model: sonnet"))
    rc, out, nonces = start_check("issue-1")
    check("check-start prints a nonce and moves the run to checking", (rc, len(nonces), "state: checking" in out[0]),
          (0, 1, True))
    n1 = nonces[0]
    rc, out, err = pfleet("next", PROG)
    check("next never prints check for a run in checking", (out[0], out[1]), (
        "checking issue-1", "check issue-2 \u2014 issue #2 | model: sonnet"))
    rc, out, _ = start_check("issue-1")
    check("a second check-start is refused", (rc, out[0].startswith("REFUSED")), (13, True))
    # late and wrong returns change nothing
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-2", "--nonce", n1,
                          "--return", verdict_file("PREMISE HOLDS\n"))
    check("checked refuses a run not in checking", rc, 13)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-1", "--nonce", "stu-other",
                          "--return", verdict_file("PREMISE HOLDS\n"))
    check("checked refuses a wrong nonce", (rc, "state: checking" in board_row("issue-1")), (13, True))
    # PARTIAL queues and writes nothing to the objective
    before = open(oa, "rb").read()
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-1", "--nonce", n1, "--return",
                          verdict_file("PREMISE PARTIAL \u2014 part of it is fixed\n- item one\n- item two\n"))
    check("PARTIAL queues the run", (rc, "state: queued" in board_row("issue-1"), "nonce: none" in board_row("issue-1")),
          (0, True, True))
    check("PARTIAL writes nothing to the objective", open(oa, "rb").read(), before)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-1", "--nonce", n1,
                          "--return", verdict_file("PREMISE HOLDS\n"))
    check("a duplicate return after the verdict changes nothing", (rc, "state: queued" in board_row("issue-1")), (13, True))
    rc, out, err = pfleet("next", PROG)
    check("a held issue starts and its dependent waits", (out[0].startswith("start issue-1"), out[1]), (
        True, "check issue-2 \u2014 issue #2 | model: sonnet"))


def test_check_verdicts():
    def run_verdict(text, issue=5):
        o = rulings_objective("cv")
        cprogram([("issue-%d" % issue, o, "none", issue)])
        rc, out, nonces = start_check("issue-%d" % issue)
        rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-%d" % issue, "--nonce", nonces[0],
                              "--return", verdict_file(text))
        return rc, board_row("issue-%d" % issue)
    rc, row = run_verdict("PREMISE HOLDS\n")
    check("HOLDS queues", (rc, "state: queued" in row, "stop: none" in row), (0, True, True))
    rc, row = run_verdict("PREMISE STALE \u2014 fixed in abc | with a pipe\n")
    o = rulings_objective("cv")
    cprogram([("issue-6", o, "none", 6)])
    _rc, _out, nonces = start_check("issue-6")
    vf = verdict_file("PREMISE STALE \u2014 fixed in abc\n")
    rc6, out6, _err = pfleet("board", "checked", PROG, "--run", "issue-6", "--nonce", nonces[0], "--return", vf)
    check("STALE prints the issue to comment on and the evidence file", (rc6, out6[-1]),
          (0, "comment: issue #6 | evidence: %s" % os.path.abspath(vf)))
    cprogram([("issue-7", o, "none", 7)])
    _rc, _out, nonces = start_check("issue-7")
    rc7, out7, _err = pfleet("board", "checked", PROG, "--run", "issue-7", "--nonce", nonces[0],
                             "--return", verdict_file("PREMISE HOLDS\n"))
    check("HOLDS prints no comment line", any(x.startswith("comment:") for x in out7), False)
    check("STALE is done and not started, the pipe replaced", (rc, "state: done" in row, row.endswith(
        "stop: check: STALE fixed in abc / with a pipe")), (0, True, True))
    rc, row = run_verdict("PREMISE WRONG\nthe code differs\nload-bearing because: the handler is not there\n")
    check("WRONG with its load-bearing line is done", (rc, "state: done" in row, "stop: check: WRONG the code differs" in row),
          (0, True, True))
    rc, row = run_verdict("PREMISE WRONG\nthe code differs\n")
    check("WRONG without a load-bearing line is no verdict, an owner ask", (
        "state: owner" in row, row.endswith("stop: check: no verdict in the verifier return")), (True, True))
    rc, row = run_verdict("PREMISE VACUOUS: nothing to test\n")
    check("VACUOUS is an owner ask with its line", ("state: owner" in row, row.endswith("stop: check: nothing to test")),
          (True, True))
    rc, row = run_verdict("PREMISE UNVERIFIED\nI could not reach the repo\n")
    check("UNVERIFIED takes the next line", row.endswith("stop: check: I could not reach the repo"), True)
    rc, row = run_verdict("**PREMISE HOLDS**\n")
    check("a bold verdict is no verdict", ("state: owner" in row, "no verdict" in row), (True, True))
    rc, row = run_verdict("Looking at it...\nPREMISE HOLDS\n")
    check("a preamble is no verdict", ("state: owner" in row, "no verdict" in row), (True, True))
    rc, row = run_verdict("PREMISE HOLDS\nPREMISE STALE\n")
    check("two verdict lines are no verdict", ("state: owner" in row, "no verdict" in row), (True, True))
    rc, row = run_verdict("")
    check("an empty return is no verdict", ("state: owner" in row, "no verdict" in row), (True, True))


def test_check_owner_go_and_drop():
    o = rulings_objective("cg", body="- 2026-01-01 earlier (by: owner)\n")
    cprogram([("issue-7", o, "none", 7), ("later", rulings_objective("cl"), "issue-7", None)])
    rc, out, nonces = start_check("issue-7")
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-7", "--owner", "go", "--line", "go")
    check("an owner go is refused while the run is checking", rc, 13)
    pfleet("board", "checked", PROG, "--run", "issue-7", "--nonce", nonces[0],
           "--return", verdict_file("PREMISE STALE \u2014 already fixed\n"))
    rc, out, err = pfleet("next", PROG)
    check("a not-started run does not release its after dependent", (out[0].startswith("done issue-7"), out[1]),
          (True, "owner later \u2014 after issue-7 not started"))
    rc, out, err = pfleet("board", "launch", PROG, "--run", "later")
    check("board launch refuses a dependent of a not-started run", (rc, "not started" in str(out) + str(err)),
          (13, True))
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-7", "--owner", "go")
    check("an owner go needs the line", rc, 2)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "later", "--owner", "go", "--line", "go")
    check("an owner go on a queued run is refused", rc, 13)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-7", "--owner", "go", "--line",
                          "yes, start it anyway")
    text = open(o).read()
    check("an owner go writes the ruling with the owner mark and queues the run", (
        rc, "yes, start it anyway (by: owner)" in text, text.index("yes, start it") < text.index("## Scoreboard"),
        "state: queued" in board_row("issue-7"), board_row("issue-7").endswith("stop: none")), (0, True, True, True, True))
    check("the earlier ruling is kept", "- 2026-01-01 earlier (by: owner)" in text, True)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-7", "--owner", "drop", "--line", "no")
    check("a drop after the go is refused", rc, 13)
    # drop keeps the check stop
    o2 = rulings_objective("cd")
    cprogram([("issue-8", o2, "none", 8)])
    rc, out, nonces = start_check("issue-8")
    pfleet("board", "checked", PROG, "--run", "issue-8", "--nonce", nonces[0],
           "--return", verdict_file("PREMISE VACUOUS: unclear\n"))
    before = open(o2, "rb").read()
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-8", "--owner", "drop", "--line", "drop it")
    row = board_row("issue-8")
    check("an owner drop leaves the run done with its check stop and the objective untouched", (
        rc, "state: done" in row, "stop: check: dropped by you" in row, open(o2, "rb").read()), (0, True, True, before))
    # an owner-state check stop is answered, never requeued
    o5 = rulings_objective("cq")
    cprogram([("issue-6", o5, "none", 6)])
    rc, out, nonces = start_check("issue-6")
    pfleet("board", "checked", PROG, "--run", "issue-6", "--nonce", nonces[0],
           "--return", verdict_file("PREMISE VACUOUS: unclear\n"))
    rc, out, err = pfleet("board", "requeue", PROG, "--run", "issue-6")
    check("requeue of a run stopped at its check is refused and names checked", (
        rc, "board checked --owner" in out[0], "state: owner" in board_row("issue-6")), (13, True, True))
    rc, out, err = pfleet("board", "launch", PROG, "--run", "issue-6")
    check("launch of it names checked, not requeue", (rc, "board checked --owner" in out[0], "requeue" in out[0]), (13, True, False))
    # a run that ever launched is not "not started", whatever its stop says
    o4 = rulings_objective("cl4")
    cprogram([("issue-4", o4, "none", 4)], tail="\n## Fleet board\n" + brd(
        "issue-4", "done", l=1, p="check: STALE x") + "\n" + FLEET0 + "\n")
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-4", "--owner", "go", "--line", "go")
    check("an owner go on a run with launches is refused", (rc, "state: done" in board_row("issue-4")), (13, True))
    # an objective with no rulings heading refuses and writes nothing
    o3 = write(os.path.join(PDIR, "cn-objective.md"), "# Objective: cn\n\nWritten 2026-01-01. Mode: plain. Cycle cap: 4.\n\n## Scoreboard\n\n" + SB0)
    cprogram([("issue-9", o3, "none", 9)])
    rc, out, nonces = start_check("issue-9")
    pfleet("board", "checked", PROG, "--run", "issue-9", "--nonce", nonces[0], "--return", verdict_file("PREMISE STALE x\n"))
    before = open(o3, "rb").read()
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-9", "--owner", "go", "--line", "go")
    check("an owner go with no rulings section is refused and writes nothing", (
        rc, open(o3, "rb").read(), "state: done" in board_row("issue-9")), (13, before, True))


def test_check_budget_and_holds():
    oa, ob = rulings_objective("ba", cap="4"), rulings_objective("bb", cap="6")
    cprogram([("issue-1", oa, "none", 1), ("issue-2", ob, "none", 2)])
    rc, out, err = pfleet("next", PROG)
    check("the budget is the sum of caps before any check", [x for x in out if x.startswith("budget:")], ["budget: 0/10"])
    rc, out, nonces = start_check("issue-2")
    pfleet("board", "checked", PROG, "--run", "issue-2", "--nonce", nonces[0], "--return", verdict_file("PREMISE STALE x\n"))
    rc, out, err = pfleet("next", PROG)
    check("a not-started run's cap is out of the sum-of-caps budget", [x for x in out if x.startswith("budget:")], ["budget: 0/4"])
    # standing holds stop check dispatches
    cprogram([("issue-3", rulings_objective("bc"), "none", 3)], header=HEADER + "Quota cap: 50%\nDisk floor: 100G\n")
    rc, out, err = lfleet("next", PROG, free="500", cmd=QUOTA_CMD)
    check("a check is dispatched under the limits", out[0].startswith("check issue-3"), True)
    rc, out, err = lfleet("board", "check-start", PROG, "--run", "issue-3", free="50")
    check("check-start is refused while disk is below its floor", (rc, "disk" in out[0]), (13, True))
    rc, out, err = lfleet("next", PROG, free="50")
    check("next holds a check while disk is below its floor", out[0].startswith("wait issue-3"), True)


def test_check_idle():
    cprogram([("issue-3", rulings_objective("bi"), "none", 3)])
    rc, out, nonces = start_check("issue-3")
    rc, out, err = pfleet("board", "idle", PROG, "--run", "issue-3")
    check("idle on a checking run takes the check back", (rc, "state: check" in out[0], "nonce: none" in out[0]), (0, True, True))
    check("idle on a checking run takes no actuals", [l for l in out if l.startswith("actuals")], [])
    rc, out, nonces2 = start_check("issue-3")
    check("a new check gets a new nonce", nonces2[0] != nonces[0], True)
    rc, out, err = pfleet("board", "checked", PROG, "--run", "issue-3", "--nonce", nonces[0],
                          "--return", verdict_file("PREMISE HOLDS\n"))
    check("the old check's return is refused", (rc, "state: checking" in board_row("issue-3")), (13, True))


def test_check_limits():
    cprogram([("issue-3", rulings_objective("bl"), "none", 3)],
             header=HEADER + "Stop at: 2023-11-14T00:00:00+00:00\n")
    rc, out, err = pfleet("next", PROG)
    check("a check obeys Stop at in next", out[0], "owner issue-3 \u2014 stop at 2023-11-14T00:00:00+00:00 passed")
    rc, out, err = pfleet("board", "check-start", PROG, "--run", "issue-3")
    check("check-start obeys Stop at", (rc, "stop at" in out[0], "state: check" in board_row("issue-3")), (13, True, True))


def test_check_report():
    o = rulings_objective("rn")
    cprogram([("issue-4", o, "none", 4), ("issue-5", rulings_objective("rm"), "none", 5),
              ("after-4", rulings_objective("ra"), "issue-4", None)],
             tail="\n## Fleet board\n" + brd("issue-4", "done", p="check: STALE already fixed in abc") + "\n" + brd(
                 "issue-5", "owner", p="check: the issue does not say which screen") + "\n" + FLEET0 + "\n")
    rc, out, err = pfleet("report", PROG)
    text = "\n".join(out)
    check("a run not started is reported as Not started, never Done, on the first report", (
        "Not started: #4 (already fixed in abc); say go to start it." in out, "Done:" in text), (True, False))
    check("a check ask has its own title", "Q1. #5 the issue does not say which screen" in out, True)
    check("a dependent of a not-started run is an ordinary owner ask", "Q2. after-4 waits on a run that was not started" in out, True)
    rc, out2, err = pfleet("report", PROG)
    check("an unconfirmed Not started item replays", ("Not started: #4 (already fixed in abc); say go to start it." in out2,
                                                       out2[0]), (True, "May repeat an earlier message."))
    pfleet("report", PROG, "--sent", batch_id(out2))
    rc, out3, err = pfleet("report", PROG)
    check("a confirmed Not started item is not reported again", "Not started" in "\n".join(out3), False)
    # an owner drop keeps the check stop and reports nothing more
    pfleet("board", "checked", PROG, "--run", "issue-5", "--owner", "drop", "--line", "drop it")
    rc, out4, err = pfleet("report", PROG)
    check("a dropped run reports once as Not started", [x for x in out4 if x.startswith("Not started")],
          ["Not started: #5 (dropped by you)"])
    # a drop after a reported STALE is reported once more, as dropped
    pfleet("board", "checked", PROG, "--run", "issue-4", "--owner", "drop", "--line", "drop it")
    rc, out5, err = pfleet("report", PROG)
    check("a drop after a reported STALE is reported as dropped", "Not started: #4 (dropped by you)" in out5, True)


def test_program_new():
    stub = os.path.join(PDIR, "issue-forge.sh")
    write(stub, """#!/bin/sh
[ "$1" = issue-info ] || { echo "ERROR usage"; exit 3; }
case "$5" in
2) echo "STATE closed"; echo "PULL no"; echo "TITLE Already done" ;;
3) echo "STATE open"; echo "PULL yes"; echo "TITLE A change" ;;
4) echo "ERROR not-found"; exit 3 ;;
5) echo "STATE open"; echo "PULL no"; echo "TITLE Sort A | B  correctly" ;;
6) echo "ERROR auth"; exit 3 ;;
*) echo "STATE open"; echo "PULL no"; echo "TITLE Issue $5" ;;
esac
echo OK
""")
    os.chmod(stub, 0o755)
    home = os.path.join(PDIR, "newhome")
    shutil.rmtree(home, ignore_errors=True)
    env = {"STU_FLEET_FORGE": stub, "STU_FLEET_RUN_HOME": home, "STU_FLEET_GITHUB_REPO": "acme/app",
           "STU_FLEET_OWNER": "pat", "STU_CONFIG": os.path.join(PDIR, "no-such-stu.md"),
           "STU_FLEET_QUOTA_COMMAND": ""}

    def new(*args, **extra):
        e = dict(env, **extra)
        return pfleet("program", "new", *args, extra=e)
    rc, out, err = new("--issues", "1,2,3,4,5,1,7")
    pf = os.path.join(home, "runs", "issues-1-2-3-and-3-more", "program.md")
    check("program new succeeds and names the program", (rc, out[0]), (0, "program: " + pf))
    rc2, out2, err2 = pfleet("program", "check", pf, extra=env)
    check("the program it writes passes program check", rc2, 0)
    text = open(pf).read()
    check("the program states the merge lock", "Merge lock: off" in text, True)
    rc3, out3, _ = new("--issues", "8", "--name", "locked", STU_FLEET_MERGE_LOCK="on")
    check("a configured merge lock is written to match", (rc3, "Merge lock: on" in open(
        os.path.join(home, "runs", "locked", "program.md")).read()), (0, True))
    check("one run per open issue, each with its check field", [l for l in text.splitlines() if l.startswith("- issue-")] == [
        "- issue-%d: %s | after: none | resources: none | check: #%d" % (
            n, os.path.join(home, "handoffs", "%s-issue-%d-objective.md" % (stu_fleet.stamp(T0)[:10], n)), n)
        for n in (1, 5, 7)], True)
    check("the issues that get no run are named with a reason", (
        '#2 "Already done": not started, closed' in out, '#3 "A change": not started, a pull request, not an issue' in out,
        "#4: not started, not found" in out, "#1: not started, named twice" in out), (True, True, True, True))
    check("an Excluded section lists them in the program", "## Excluded" in text and "- #2" in text and "- #4: not found" in text, True)
    check("the title's pipe is replaced", '#5 "Sort A / B correctly": checking' in out, True)
    check("defaults are marked and quota is none without a quota command", (
        "Quota cap: none (default)" in out, "Disk floor: 60G (default)" in out,
        "Models: supervisor sonnet; judgment opus; fallback sonnet (default)" in out), (True, True, True))
    obj = open(os.path.join(home, "handoffs", "%s-issue-5-objective.md" % stu_fleet.stamp(T0)[:10])).read()
    check("the objective names the issue, plain mode, cap 4 and a seeded scoreboard", (
        "Mode: plain. Cycle cap: 4." in obj, "| 5 | Sort A / B correctly |" in obj, "Run state:              running" in obj,
        "Cycles used:            0/4" in obj, "Units issued:           5" in obj, "Ever issued:            5" in obj),
        (True, True, True, True, True, True))
    # a second call finds every issue claimed by the first run
    rc, out, err = new("--issues", "1,5", "--name", "again")
    check("issues already in another run get no run, and with none left nothing is written", (
        rc, os.path.exists(os.path.join(home, "runs", "again"))), (1, False))
    check("each is named as already running", ("#1 \"Issue 1\": not started, already in another run" in out), True)
    # explicit limits, defaults only where unstated
    rc, out, err = new("--issues", "11", "--name", "lim", "--quota", "60", "--disk", "100G",
                       "--models", "supervisor sonnet; judgment opus; fallback sonnet",
                       STU_FLEET_QUOTA_COMMAND=QUOTA_CMD)
    check("explicit limits override and carry no default marker", (
        rc, "Quota cap: 60%" in out, "Disk floor: 100G" in out), (0, True, True))
    rc, out, err = new("--issues", "12", "--name", "qd", STU_FLEET_QUOTA_COMMAND=QUOTA_CMD)
    check("the quota cap defaults to 85% only with a quota command", "Quota cap: 85% (default)" in out, True)
    rc, out, err = new("--issues", "13", "--name", "bad", "--quota", "banana")
    check("a bad limit value is a usage error and writes nothing", (rc, os.path.exists(os.path.join(home, "runs", "bad"))), (2, False))
    # a forge failure writes nothing
    rc, out, err = new("--issues", "14,6", "--name", "forgefail")
    check("a forge failure stops with nothing written", (
        rc, os.path.exists(os.path.join(home, "runs", "forgefail")),
        os.path.exists(os.path.join(home, "handoffs", "%s-issue-14-objective.md" % stu_fleet.stamp(T0)[:10]))), (3, False, False))
    # an existing file refuses everything and removes only what this call made
    today = stu_fleet.stamp(T0)[:10]
    keep = write(os.path.join(home, "handoffs", "%s-issue-22-objective.md" % today), "Run state: stopped — DONE: x\nkeep me\n")
    rc, out, err = new("--issues", "21,22", "--name", "clash")
    check("an existing objective refuses the whole command", (rc, os.path.exists(os.path.join(home, "runs", "clash", "program.md"))), (1, False))
    check("it leaves nothing it created and never touches the existing file", (
        os.path.exists(os.path.join(home, "handoffs", "%s-issue-21-objective.md" % today)), open(keep).read()), (False, "Run state: stopped — DONE: x\nkeep me\n"))
    pf2 = os.path.join(home, "runs", "taken", "program.md")
    os.makedirs(os.path.dirname(pf2))
    write(pf2, "mine\n")
    rc, out, err = new("--issues", "31", "--name", "taken")
    check("an existing program file is refused and left as it was", (rc, open(pf2).read(), os.path.exists(
        os.path.join(home, "handoffs", "%s-issue-31-objective.md" % today))), (1, "mine\n", False))
    # a failing program check removes what was written
    rc, out, err = new("--issues", "41", "--name", "chk", "--quota", "60")
    check("a limit the config cannot serve fails program check and leaves no file", (
        rc, os.path.exists(os.path.join(home, "runs", "chk")), os.path.exists(
            os.path.join(home, "handoffs", "%s-issue-41-objective.md" % today))), (1, False, False))
    # a check run in a not-done program holds its issue; a done one releases it
    other = os.path.join(home, "runs", "hold", "program.md")
    os.makedirs(os.path.dirname(other))
    write(other, HEADER + "\n## Runs\n- issue-51: %s | after: none | resources: none | check: #51\n" % rulings_objective("h51"))
    rc, out, err = new("--issues", "51,52", "--name", "second")
    check("an issue checked in another program is already in a run", ('#51 "Issue 51": not started, already in another run' in out, rc), (True, 0))
    done_prog = os.path.join(home, "runs", "rel", "program.md")
    os.makedirs(os.path.dirname(done_prog))
    write(done_prog, HEADER + "\n## Runs\n- issue-61: %s | after: none | resources: none | check: #61\n" % rulings_objective("h61")
          + "\n## Fleet board\n" + brd("issue-61", "done", p="check: STALE x") + "\n" + FLEET0 + "\n")
    rc, out, err = new("--issues", "61", "--name", "third")
    check("a done check releases its issue", (rc, '#61 "Issue 61": checking' in out), (0, True))
    # an unreadable program is named, not skipped silently
    bad = os.path.join(home, "runs", "broken", "program.md")
    os.makedirs(bad)
    rc, out, err = new("--issues", "71", "--name", "fourth")
    check("an unreadable program is named and the rest carry on", (rc, "could not read %s; its check lines were not considered" % bad in out), (0, True))
    # a dated objective for the issue names the file and the reason
    clash = os.path.join(home, "handoffs", "%s-issue-81-objective.md" % today)
    write(clash, "Run state: stopped — DONE: x\n")
    rc, out, err = new("--issues", "81", "--name", "fifth")
    msg = " ".join(out + err) if isinstance(err, list) else " ".join(out) + err
    check("a second same-day objective is refused in plain words", (
        rc, clash in msg, "second objective the same day" in msg), (1, True, True))
    # which existing objectives keep their issue claimed
    for n, st in ((101, "stopped \u2014 BLOCKED: x"), (102, "settled"), (103, "waiting-on-human"),
                  (104, "running"), (105, "fleet-relaunch 2026-01-01"), (106, "stopped \u2014 DONE: x"),
                  (108, "stopped \u2014 BLOCKED: cannot reach DONE")):
        write(os.path.join(home, "handoffs", "2020-01-01-issue-%d-objective.md" % n), "Run state: %s\n" % st)
    held_prog = os.path.join(home, "runs", "heldrow", "program.md")
    os.makedirs(os.path.dirname(held_prog))
    o107 = write(os.path.join(home, "handoffs", "2020-01-01-issue-107-objective.md"), "Run state: stopped \u2014 DONE: x\n")
    write(held_prog, HEADER + "\n## Runs\n- issue-107: %s | after: none | resources: none\n" % o107)
    claimed = stu_fleet.plain_claimed(home)
    check("only a stopped DONE objective frees its issue", sorted(n for n in range(101, 109) if n in claimed),
          [101, 102, 103, 104, 105, 107, 108])
    # a run dir that already holds files is refused and kept
    held_dir = os.path.join(home, "runs", "sixth")
    os.makedirs(held_dir)
    write(os.path.join(held_dir, "report.json"), "{}\n")
    rc, out, err = new("--issues", "91", "--name", "sixth")
    check("a run dir with old state is refused and left", (
        rc, os.path.exists(os.path.join(held_dir, "report.json")),
        os.path.exists(os.path.join(home, "handoffs", "%s-issue-91-objective.md" % today))), (1, True, False))
    # a failed call does not remove a run dir it did not create
    keepdir = os.path.join(home, "runs", "seventh")
    os.makedirs(keepdir)
    rc, out, err = new("--issues", "92", "--name", "seventh", "--quota", "60")
    check("a failed call leaves an existing empty run dir", (rc, os.path.isdir(keepdir)), (1, True))


def test_program_new_family_ids():
    """In a config whose repos table has two rows, the objective `program new` writes names its
    unit `<home row>#<n>`: run_check refuses a bare id there (id-form) and stops the run."""
    stub = os.path.join(PDIR, "issue-forge-fam.sh")
    write(stub, "#!/bin/sh\necho STATE open; echo PULL no; echo TITLE Issue $5; echo OK\n")
    os.chmod(stub, 0o755)
    root = os.path.join(PDIR, "family")
    shutil.rmtree(root, ignore_errors=True)
    repos = {}
    for name in ("app", "lib"):
        repos[name] = os.path.join(root, name)
        os.makedirs(repos[name])
        subprocess.run(["git", "init", "-q", repos[name]], check=True)
    home = os.path.join(root, "home")

    def conf(names):
        body = "\n".join("### %s\npath: %s\nslug: acme/%s\nremote: origin\nbase: main\nvisibility: private\n"
                         "mode: work\nmerge_mode: direct\nci: none\n" % (n, repos[n], n) for n in names)
        body += "\n## verification-commands\n```\nmake test\n```\n"
        body += "".join("\n## verification-commands @%s\n```\n./check\n```\n" % n for n in names[1:])
        return write(os.path.join(root, "stu-%d.md" % len(names)),
                     "---\nowner: pat\nrun_home: %s\n---\n\n## repos\n%s" % (home, body))
    env = {"STU_FLEET_FORGE": stub, "STU_FLEET_QUOTA_COMMAND": "", "STU_CONFIG": conf(["app", "lib"])}
    for cwd, name in ((repos["app"], "fam"), (repos["lib"], "fam2")):
        n = 7 if name == "fam" else 8
        rc, out, err = pfleet("program", "new", "--issues", str(n), "--name", name, extra=dict(env), cwd=cwd)
        check("program new in a two-row family succeeds from %s" % os.path.basename(cwd), rc, 0)
        obj = open(os.path.join(home, "handoffs", "%s-issue-%d-objective.md" % (stu_fleet.stamp(T0)[:10], n))).read()
        uid = "app#%d" % n
        check("the unit is the home row's qualified id from %s" % os.path.basename(cwd), (
            "| %s | Issue %d |" % (uid, n) in obj, "Units issued:           " + uid in obj,
            "Ever issued:            " + uid in obj, "Outstanding:            " + uid in obj),
            (True, True, True, True))
        check("no bare id is left in the objective from %s" % os.path.basename(cwd),
              re.findall(r"(?m)^(?:Units issued|Ever issued|Outstanding):\s+%d\s*$|^\| %d \|" % (n, n), obj), [])
    env1 = dict(env, STU_CONFIG=conf(["app"]))
    rc, out, err = pfleet("program", "new", "--issues", "9", "--name", "solo", extra=env1, cwd=repos["app"])
    obj = open(os.path.join(home, "handoffs", "%s-issue-9-objective.md" % stu_fleet.stamp(T0)[:10])).read()
    check("a one-row table keeps the bare id", (rc, "| 9 | Issue 9 |" in obj, "Outstanding:            9\n" in obj),
          (0, True, True))


def test_program_new_objective():
    home = os.path.join(PDIR, "objhome")
    shutil.rmtree(home, ignore_errors=True)
    hand = os.path.join(home, "handoffs")
    os.makedirs(hand)
    env = {"STU_FLEET_RUN_HOME": home, "STU_FLEET_OWNER": "pat",
           "STU_CONFIG": os.path.join(PDIR, "no-such-stu.md"), "STU_FLEET_QUOTA_COMMAND": ""}

    def new(*args, **extra):
        return pfleet("program", "new", *args, extra=dict(env, **extra))

    def obj(name, mode="plain", state="running", cap="6"):
        return write(os.path.join(hand, "%s-objective.md" % name),
                     "# Objective: %s\n\nWritten 2026-01-01. Mode: %s. Cycle cap: %s.\n\n"
                     "## Rulings already given\n\n## Scoreboard\n\n%s" % (
                         name, mode, cap, SB0.replace("Run state: running", "Run state: %s" % state)))
    o = obj("2026-01-01-build")
    rc, out, err = new("--objective", o)
    pf = os.path.join(home, "runs", "2026-01-01-build-fleet", "program.md")
    check("program new --objective writes a one-run program named after the run", (
        rc, out[0], out[1]), (0, "program: " + pf, "2026-01-01-build: queued"))
    text = open(pf).read()
    check("its one Runs line names the objective, with no check field", [
        l for l in text.splitlines() if l.startswith("- ")],
        ["- 2026-01-01-build: %s | after: none | resources: none" % o])
    check("the program passes program check and keeps the merge lock and defaults", (
        pfleet("program", "check", pf, extra=env)[0], "Merge lock: off" in text,
        "Disk floor: 60G (default)" in out), (0, True, True))
    check("the objective is never written", open(o).read().count("Run state: running"), 1)
    rc, out, err = pfleet("next", pf)
    check("next takes the run straight to its start, with no issue check first", (
        rc, out[0].split(" ")[:2] in (["start", "2026-01-01-build"], ["wait", "2026-01-01-build"]),
        any(x.startswith("check ") for x in out)), (0, True, False))
    rc, out, err = new("--objective", o, "--name", "again")
    check("an objective a not-done program already runs is refused, nothing written", (
        rc, os.path.exists(os.path.join(home, "runs", "again"))), (1, False))
    rc, out, err = new("--objective", obj("2026-01-01-done", state="stopped \u2014 DONE: all merged"))
    check("a finished objective is refused", (rc, os.path.exists(
        os.path.join(home, "runs", "2026-01-01-done-fleet"))), (1, False))
    bare = write(os.path.join(hand, "2026-01-01-bare-objective.md"), "# Objective\n\nCycle cap: 3.\n")
    rc, out, err = new("--objective", bare)
    check("an objective with no scoreboard Run state is refused", rc, 1)
    elsewhere = write(os.path.join(PDIR, "2026-01-01-away-objective.md"), "x\n")
    rc, out, err = new("--objective", elsewhere)
    check("an objective outside the run home's handoffs is refused", rc, 1)
    rc, out, err = new("--objective", os.path.join(hand, "2026-01-01-build.md"))
    check("a path not ending -objective.md is a usage error", rc, 2)
    rc, out, err = new("--objective", o, "--issues", "5", "--name", "both")
    check("--objective with --issues is a usage error", rc, 2)
    rc, out, err = new("--issues", "5", "--lanes", "2", "--name", "lanes")
    check("--lanes without --objective is a usage error", rc, 2)
    on = obj("2026-01-01-night", mode="overnight")
    rc, out, err = new("--objective", on)
    check("an overnight objective without --lanes fails program check and leaves nothing", (
        rc, os.path.exists(os.path.join(home, "runs", "2026-01-01-night-fleet"))), (1, False))
    rc, out, err = new("--objective", on, "--lanes", "2")
    check("with --lanes it declares them", (rc, "| lanes: 2" in open(os.path.join(
        home, "runs", "2026-01-01-night-fleet", "program.md")).read()), (0, True))
    alias = os.path.join(hand, "2026-01-01-alias-objective.md")
    os.symlink(o, alias)
    rc, out, err = new("--objective", alias)
    check("a second name for a held objective is refused", (
        rc, os.path.exists(os.path.join(home, "runs", "2026-01-01-alias-fleet"))), (1, False))
    o2 = obj("2026-01-01-other")
    bad = os.path.join(home, "runs", "badprog", "program.md")
    os.makedirs(os.path.dirname(bad))
    write(bad, "# Fleet program: badprog\nOwner: pat\n\n## runs (as the parser allows)\n- other: %s | after: nowhere | resources: none\n" % o2)
    rc, out, err = new("--objective", o2)
    check("a program that names the objective but fails program check refuses", (
        rc, os.path.exists(os.path.join(home, "runs", "2026-01-01-other-fleet"))), (1, False))
    of = obj("2026-01-01-free")
    with open(bad, "a") as f:
        f.write("\n## Machine limits\nsee also %s\n" % of)
    rc, out, err = new("--objective", of)
    check("an invalid program that only mentions the objective outside Runs does not block it", rc, 0)
    os.remove(bad)
    broken = os.path.join(home, "runs", "broken", "program.md")
    os.makedirs(broken)
    rc, out, err = new("--objective", obj("2026-01-01-later"))
    check("an unreadable program refuses rather than risk a second supervisor", (
        rc, os.path.exists(os.path.join(home, "runs", "2026-01-01-later-fleet"))), (1, False))


for t in (test_no_file_means_no_hold, test_lock_take_basics, test_hold_refuses_take,
          test_hold_returns_holder_and_records_landing, test_release_landed_during_hold,
          test_stale_holder_released_on_the_forge, test_forge_unreachable_refuses,
          test_real_forge_through_fake_gh, test_act_after_hold_and_revoke_refuses,
          test_act_runs_the_verb, test_hold_waits_for_an_act_in_flight, test_token_tells_gates_apart,
          test_unknown_outcome_and_ways_out, test_tokenless_lock_reentry, test_group_note, test_fail_closed_on_bad_state, test_usage,
          test_concurrent_takes_serialise, test_resume_count, test_program_check, test_board,
          test_board_continue_and_negative, test_board_errors_and_preservation, test_launch_only_from_queued, test_spend,
          test_next, test_review_fixes, test_fleet_usage, test_declared_lanes, test_closed_count,
          test_board_v2_grammar, test_loop_guard, test_nonces, test_idle, test_relaunch, test_one_supervisor_per_run, test_set_cap_and_budget,
          test_limits_and_next, test_board_v4_and_draft, test_board_settled, test_skim_only_run_settles_to_done, test_settled_crash_and_guards, test_brief_and_answer, test_actuals, test_actuals_review_fixes, test_v2_board_migrates,
          test_judgment_jobs, test_design_verdict_loop, test_job_grammar,
          test_standing_limits_check, test_quota_cap_and_disk_floor, test_fable_cap_and_models,
          test_free_gb_without_a_config, test_set_limit_undo_on_error,
          test_quota_reading_fails, test_set_limit, test_quiet_report, test_quiet_report_asks, test_quiet_report_fixes, test_sweep_report, test_sweep_epics,
          test_check_states, test_check_verdicts, test_check_owner_go_and_drop, test_check_budget_and_holds, test_check_limits, test_check_report, test_check_idle,
          test_program_new, test_program_new_family_ids, test_program_new_objective):
    t()

if FAILURES:
    print("FAIL %d of %d checks" % (len(FAILURES), COUNT[0]))
    for f in FAILURES:
        print("  " + f)
    sys.exit(1)
print("ok: %d checks" % COUNT[0])
