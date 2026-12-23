#!/usr/bin/env python3
"""Regression suite for `merge_command`: stu-fleet lock merge-row, lock gated, handed-over and the
fleet's return to a finished run, through the bin/ wrapper with a fake merge command.

The fake records its argv, so a test proves what ran; a fake `gh` that records any call proves that
nothing fell back to it. Nothing touches the network or the real HOME.
Run: python3 scripts/merge_command_test.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "stu-fleet")
FAILURES, COUNT = [], [0]
SLUG, SHA, SHA2 = "acme/app", "a" * 40, "b" * 40
UNKNOWN = "ERROR forge outcome unknown, merge_command "


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILURES.append("%s: got %r, want %r" % (name, got, want))


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)
    return path


class Env:
    """A temp HOME, a repo `app` with a config outside it, a fake command, forge and gh."""

    def __init__(self, extra="", command=True, lock="off"):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="stu-merge-command-"))
        t = lambda *p: os.path.join(self.tmp, *p)
        self.t, self.home = t, t("home")
        os.makedirs(self.home)
        for r in ("app", "other"):
            subprocess.run(["git", "init", "-q", "-b", "main", t(r)], check=True)
            subprocess.run(["git", "-C", t(r), "remote", "add", "origin", "https://github.com/acme/%s.git" % r],
                           check=True)
        # what: exit code, stdout, then optional shell to run first; read at each call
        self.tool = write(t("bin", "mergetool"), "#!/bin/sh\necho \"$*\" >> '%s'\ncase \"$*\" in *--check) . '%s';; "
                          "*) . '%s';; esac\n" % (t("calls"), t("check.sh"), t("run.sh")), 0o755)
        write(t("bin", "gh"), "#!/bin/sh\necho \"$*\" >> '%s'\nexit 1\n" % t("gh-calls"), 0o755)
        self.forge = write(t("bin", "forge"), "#!/bin/sh\necho \"$*\" >> '%s'\ncat '%s' || exit 3\necho OK\n" % (
            t("forge-calls"), t("pr")), 0o755)
        self.config = write(t("cfg", "stu.md"), "---\nowner: o\nproject: demo\nmerge_lock: %s\n---\n\n## repos\n\n### app\n"
                            "path: %s\nslug: %s\nremote: origin\nbase: main\nvisibility: private\nmode: work\nmerge_mode: direct\n"
                            "ci: aggregator\n%s%s\n### lib\npath: %s\nslug: acme/other\nremote: origin\nbase: main\nvisibility: private\n"
                            "mode: work\nmerge_mode: direct\nci: aggregator\n\n## verification-commands\n```\ntrue\n```\n\n"
                            "## verification-commands @lib\n```\ntrue\n```\n" % (
                                lock, t("app"), SLUG, "merge_command: %s merge {slug}#{pr} --sha {sha} --method "
                                "{method}\n" % self.tool if command else "", extra, t("other")))
        self.does(0, "merged")
        self.checks(10)
        self.pr()

    def does(self, rc, said="", first=""):
        write(self.t("run.sh"), "%s\n%sexit %d\n" % (first, "echo '%s'\n" % said if said else "", rc))

    def checks(self, rc, first=""):
        write(self.t("check.sh"), "%s\nexit %d\n" % (first, rc))

    def pr(self, state="open", sha=SHA):
        write(self.t("pr"), "STATE %s\nHEAD_SHA %s\nLABELS -\nAUTO_MERGE off\n" % (state, sha))

    def run(self, *args, cwd=None, config=True, **extra):
        env = dict(os.environ)
        for k in list(env):
            if k.startswith("STU_"):
                del env[k]
        env.update({"HOME": self.home, "GIT_CONFIG_GLOBAL": os.devnull, "STU_FLEET_FORGE": self.forge,
                    "PATH": self.t("bin") + os.pathsep + env["PATH"], "STU_FLEET_NONCE": "tok",
                    "STU_FLEET_NO_SWEEP": "1", "STU_FLEET_MAX_LANES": "4", "STU_PROJECTS_ROOT": self.t("none")})
        env.update(extra)
        p = subprocess.run([BIN] + list(args) + (["--config", self.config] if config else []),
                           capture_output=True, text=True, env=env, cwd=cwd or self.t("app"))
        self.err = p.stderr
        return p.returncode, p.stdout.splitlines()

    def merge(self, *more, sha=SHA, **kw):
        return self.run("lock", "merge-row", "app", "--pr", "5", "--sha", sha, *more, **kw)

    def lines(self, name):
        try:
            with open(self.t(name)) as f:
                return f.read().splitlines()
        except FileNotFoundError:
            return []

    def close(self):
        shutil.rmtree(self.tmp)


def env(**kw):
    e = Env(**kw)
    ENVS.append(e)
    return e


ENVS = []


def test_every_exit_code():
    want = {
        0: (0, ["MERGED " + SHA, "OK"]),
        10: (14, ["OWNER because of this"]),
        2: (15, ["WAITING because of this"]),
        1: (3, ["ERROR merge-refused because of this"]),
        5: (3, [UNKNOWN + "exited 5: because of this"]),
        7: (3, [UNKNOWN + "exited 7: because of this"]),
        127: (3, [UNKNOWN + "exited 127: because of this"])}
    for lock in ("off", "on"):
        e = env(lock=lock)
        for rc, expect in sorted(want.items()):
            tok = ()
            if lock == "on":
                check("take before %d" % rc, e.run("lock", "take", "--slug", SLUG, "--pr", "5", "--sha", SHA)[0], 0)
                tok = ("--token", "tok")
            e.does(rc, "because of this")
            check("exit %d, lock %s" % (rc, lock), e.merge(*tok), expect)
            check("exit %d ran the filled command" % rc, e.lines("calls")[-1],
                  "merge %s#5 --sha %s --method squash" % (SLUG, SHA))
            if lock == "on":
                out = e.run("lock", "release", "--slug", SLUG, "--pr", "5", *tok)[1][0]
                known = rc in (0, 1, 2, 10)
                check("exit %d: lock %s" % (rc, "freed" if known else "kept"), out.split()[1],
                      "released" if known else "kept")
                e.run("lock", "release", "--slug", SLUG, "--pr", "5")
        check("one run per call, lock %s" % lock, len(e.lines("calls")), len(want))
        check("no outcome fell back to gh or the forge merge, lock %s" % lock,
              (e.lines("gh-calls"), e.lines("forge-calls")), ([], []))


def test_no_reason_is_unknown():
    """A Python crash exits 1 and a bad flag exits 2, both with nothing on stdout."""
    e = env()
    for rc in (1, 2, 10):
        e.does(rc, first="echo Traceback >&2")
        check("silent exit %d" % rc, e.merge(), (3, [UNKNOWN + "exited %d and gave no reason on stdout" % rc]))
    e.does(0)
    check("a silent 0 is still a merge", e.merge()[0], 0)


def test_timeout_and_missing_command():
    e = env()
    e.does(0, "late", first="sleep 20")
    check("a slow command is killed", e.merge(STU_FLEET_ACT_TIMEOUT="0.5"), (3, [UNKNOWN + "timed out"]))
    os.remove(e.tool)
    rc, out = e.merge()
    check("a missing command never ran", (rc, out[0].startswith("ERROR merge-refused cannot run")), (3, True))
    check("no fallback", (e.lines("gh-calls"), e.lines("forge-calls")), ([], []))


def test_hold_and_lock_are_re_read():
    e = env(lock="on")
    e.run("lock", "take", "--slug", SLUG, "--pr", "5", "--sha", SHA)
    e.run("hold", "set", "--reason", "freeze")
    check("a hold set after the take", e.merge("--token", "tok"), (10, ["REFUSED fleet-hold: freeze"]))
    e.run("hold", "clear")
    check("another sha", e.merge("--token", "tok", sha=SHA2)[0], 11)
    check("an old token", e.merge("--token", "old")[0], 11)
    check("no refusal ran the command", e.lines("calls"), [])
    check("a lock row needs a token", e.merge()[0], 2)
    e.does(0, "ok", first="'%s' hold status --config '%s' > '%s' 2>&1" % (BIN, e.config, e.t("inner")))
    check("the command can read the hold while it holds the step", (e.merge("--token", "tok")[0], e.lines("inner")),
          (0, ["HOLD none"]))
    off = env()
    check("a row without the lock takes no token", off.merge("--token", "tok")[0], 2)
    off.run("hold", "set", "--reason", "freeze")
    check("lock off re-reads the hold", (off.merge()[0], off.lines("calls")), (10, []))


def test_merge_at_never_stands_in():
    e = env()
    act = ("--pr", "5", "--sha", SHA, "--method", "squash", "--no-lock")
    for slug in (SLUG, SLUG.upper()):
        rc, out = e.run("lock", "merge-at", "--slug", slug, *act)
        check("merge-at refuses a merge_command row", (rc, out[0].startswith("ERROR merge-command")), (3, True))
        for more in ((), ("--label", "x"), ("--label", "x", "--no-auto")):
            rc, out = e.run("lock", "arm", "--slug", slug, *(act + more))
            check("arm refuses it too %s" % (more,), (rc, out[0].startswith("ERROR merge-command")), (3, True))
    check("and merged nothing", (e.lines("forge-calls"), e.lines("calls")), ([], []))
    check("a sibling row is as before", e.run("lock", "merge-at", "--slug", "acme/other", *act)[0], 0)
    check("with the same forge call", e.lines("forge-calls"),
          ["merge-at --slug acme/other --pr 5 --sha %s --method squash" % SHA])
    rc, out = e.run("lock", "merge-row", "lib", "--pr", "5", "--sha", SHA)
    check("merge-row refuses a row without the key", (rc, "no merge_command" in e.err), (3, True))
    plain = env(command=False)
    check("a config without the key: merge-at as before", (plain.run("lock", "merge-at", "--slug", SLUG, *act),
          plain.lines("forge-calls")), ((0, plain.lines("pr") + ["OK"]),
                                        ["merge-at --slug %s --pr 5 --sha %s --method squash" % (SLUG, SHA)]))
    check("the row comes first", e.run("lock", "merge-row", "--pr", "5", "--sha", SHA)[0], 2)


def test_state_from_any_folder():
    e = env()
    e.run("hold", "set", "--reason", "freeze")
    for name, cwd in (("another row", e.t("other")), ("no repo", e.tmp)):
        check("hold status from %s" % name, e.run("hold", "status", cwd=cwd)[0], 10)
        check("merge-row from %s" % name, e.merge(cwd=cwd)[0], 10)
    subprocess.run(["git", "init", "-q", e.t("stranger")], check=True)
    rc, out = e.run("hold", "status", cwd=e.t("stranger"), config=False)
    check("no config is an error, never `HOLD none`", (rc, out, "--config" in e.err), (3, [], True))
    check("an unreadable config is an error", e.run("hold", "status", "--config", e.t("nope"), config=False)[0], 3)


def test_flat_config_from_any_folder():
    e = env()
    e.config = write(e.t("flat", "x.md"), "---\nowner: o\nproject: demo\nmerge_command: %s merge {slug}#{pr} --sha {sha}\n"
                     "---\n" % e.tool)
    for name, cwd in (("no repo", e.tmp), ("another repo", e.t("other")), ("its repo", e.t("app"))):
        rc, out = e.run("lock", "merge-at", "--slug", SLUG, "--pr", "5", "--sha", SHA, "--method", "squash",
                        "--no-lock", cwd=cwd)
        check("flat config: merge-at refused from %s" % name, (rc, out[0].startswith("ERROR merge-command")), (3, True))
        e.pr("merged")
        check("flat config: handed-over from %s" % name,
              e.run("handed-over", "--objective", objective(e), cwd=cwd)[1][0].split()[0], "READY")
    check("and nothing merged", [c for c in e.lines("forge-calls") if "merge-at" in c] + e.lines("calls"), [])


def test_gate_records_a_held_pass():
    e = env()
    at = ("--slug", SLUG, "--pr", "5")
    check("recorded", e.run("lock", "gated", *at, "--sha", SHA), (0, ["GATED " + SHA]))
    check("read back", e.run("lock", "gated", *at)[1], ["GATED " + SHA])
    check("a short sha is refused", e.run("lock", "gated", *at, "--sha", SHA[:9])[0], 2)
    e.checks(0)
    check("a held pass alone is never `approved`", e.run("handed-over", "--objective", objective(e))[1], ["OK"])
    e.does(10, "risk 8")
    e.merge()
    check("approved after the command's ask", e.run("handed-over", "--objective", objective(e))[1][0][:5], "READY")
    e.run("lock", "gated", *at, "--sha", SHA)
    check("a PASS held elsewhere afterwards cannot loop it", e.run("handed-over", "--objective", objective(e))[1], ["OK"])
    e.pr("merged")
    check("its landing is still seen", e.run("handed-over", "--objective", objective(e))[1][0][:5], "READY")


def objective(e, passed="app#1@%s#5@%s" % (SLUG, SHA), closed="app#1", merged="NONE"):
    return write(e.t("obj.md"), "# O\n\nCycle cap: 4\nMode: plain\n\n| ID | What it is |\n|---|---|\n| app#1 | x |\n\n"
                 "## Scoreboard\n\nRun state: stopped — DONE\nCycles used: 1/4\nClosed: %s\nMerged: %s\nPassed: %s\n"
                 "Outstanding: NONE\nParked: NONE\nLast handoff: /x/h.md\n" % (closed, merged, passed))


def test_gated_and_handed_over():
    e = env()
    who = "app#1 %s#5@%s " % (SLUG, SHA)
    obj = objective(e)
    ask = lambda **kw: e.run("handed-over", "--objective", obj, **kw)
    gated = lambda: e.run("lock", "gated", "--slug", SLUG, "--pr", "5")[1]
    check("nothing gated yet", gated(), ["GATED none"])
    e.checks(0)
    check("held by something other than the command: not approved", ask(), (0, ["OK"]))
    e.does(10, "risk 8")
    e.merge()
    check("the gated sha is on record", gated(), ["GATED " + SHA])
    check("approved", ask(), (0, ["READY " + who + "approved", "OK"]))
    check("the check adds only --check", e.lines("calls")[-1],
          "merge %s#5 --sha %s --method squash --check" % (SLUG, SHA))
    for rc in (1, 2, 10):
        e.checks(rc)
        check("--check %d" % rc, ask(), (0, ["OK"]))
    e.checks(5)
    check("--check 5 is not checked", ask()[1][0].startswith("UNCHECKED app#1"), True)
    e.checks(0, first="sleep 20")
    check("a slow --check is not checked", ask(STU_FLEET_CHECK_TIMEOUT="0.5")[1][0].startswith("UNCHECKED"), True)
    e.checks(0)
    e.run("hold", "set", "--reason", "freeze")
    check("no approval during a hold", ask(), (0, ["OK"]))
    e.pr("merged")
    check("a landing is reported even then", ask()[1][0], "READY " + who + "merged")
    e.run("hold", "clear")
    e.pr("merged", SHA2)
    check("landed at another sha", ask()[1][0], "MOVED " + who + "merged at %s, which the gate did not pass" % SHA2)
    e.pr("closed")
    check("closed unmerged", ask(), (0, ["OK"]))
    e.pr()
    e.merge()
    e.merge()
    check("three asks at one sha stop it", ask(), (0, ["OK"]))
    os.remove(e.t("pr"))
    check("an unreadable PR changes nothing", ask()[1][0].startswith("UNCHECKED app#1"), True)
    e.pr("merged")
    for name, kw in (("merged unit", {"merged": "app#1@" + SHA}), ("reopened unit", {"closed": "NONE"}),
                     ("other row", {"passed": "app#1@acme/other#5@" + SHA})):
        objective(e, **kw)
        check("not handed over: " + name, ask(), (0, ["OK"]))
    objective(e, passed="app#1@%s#4@%s, app#1@%s#5@%s" % (SLUG, SHA2, SLUG, SHA))
    check("the latest pass counts", ask()[1][0], "READY " + who + "merged")


def test_fleet_returns_to_a_finished_run():
    e = env()
    obj = objective(e)
    prog = e.t("prog.md")
    row = ("- alpha | state: done | cycles: 1 | launches: 1 | from: 0 | closed: 0 | dry: 0 | nonce: none | agents: 0 | "
           "out: 0 | draft: none | written: none | handoff: /x/h.md | stop: none\n")

    def program(header=""):
        write(prog, "# Fleet program: demo\nOwner: pat\nSettle mode: draft\n%s\n## Runs\n- alpha: %s | after: none | "
              "resources: none\n- beta: %s | after: none | resources: none\n\n## Fleet board\n%s%s" % (
                  header, obj, write(e.t("b.md"), open(obj).read().replace("app#1@", "app#9@")), row,
                  row.replace("alpha", "beta").replace("state: done", "state: live")))
    program()
    e.does(10, "risk 8")
    e.merge()
    check("not approved: still done", e.run("next", prog)[1][:2], ["done alpha", "live beta"])
    e.checks(0)
    check("approved while another run is live", e.run("next", prog)[1][:2],
          ["relaunch alpha \u2014 handed over: app#1", "live beta"])
    check("a second next says the same", e.run("next", prog)[1][0], "relaunch alpha \u2014 handed over: app#1")
    rc, out = e.run("board", "relaunch", prog, "--run", "alpha")
    check("relaunch works on it", (rc, "state: live" in out[0], "closed: 0" in out[0]), (0, True, True))
    check("the objective is open again", "Run state: fleet-relaunch" in open(obj).read(), True)
    objective(e)
    program("Cycle budget: 1\n")
    check("a spent budget asks the owner", e.run("next", prog)[1][0].startswith("owner alpha \u2014 cycle budget spent"), True)
    program()
    e.pr("merged", SHA2)
    first = e.run("next", prog)[1]
    check("a landing at another sha is said once", (first[0].startswith("moved alpha \u2014 app#1"),
          "done alpha" in first, e.run("next", prog)[1][0]), (True, True, "done alpha"))
    never = env()
    objective(never)
    never.pr("merged", SHA2)
    write(prog, open(prog).read().replace(e.t("obj.md"), never.t("obj.md")))
    check("a moved PR no gate recorded is still said", never.run("next", prog)[1][0].startswith("moved alpha"), True)
    check("and leaves no gated sha", never.run("lock", "gated", "--slug", SLUG, "--pr", "5")[1], ["GATED none"])
    program()
    os.remove(e.t("pr"))
    check("an unreachable forge leaves the run done", (lambda o: (o[0].startswith("handed-over: alpha app#1 not checked"),
          "done alpha" in o))(e.run("next", prog)[1]), (True, True))


for t in (test_every_exit_code, test_no_reason_is_unknown, test_timeout_and_missing_command,
          test_hold_and_lock_are_re_read, test_merge_at_never_stands_in, test_state_from_any_folder,
          test_flat_config_from_any_folder, test_gate_records_a_held_pass,
          test_gated_and_handed_over, test_fleet_returns_to_a_finished_run):
    t()
for e in ENVS:
    e.close()

if FAILURES:
    print("FAIL %d of %d checks" % (len(FAILURES), COUNT[0]))
    for f in FAILURES:
        print("  " + f)
    sys.exit(1)
print("ok: %d checks" % COUNT[0])
