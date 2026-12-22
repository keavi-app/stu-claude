#!/usr/bin/env python3
"""Tests for scripts/run_check.py (stu-run-check), through the bin/ wrapper.

Every case builds temp repos with local bare remotes, a temp HOME and a config named by
STU_CONFIG; nothing touches the network. Run: python3 scripts/run_check_test.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin", "stu-run-check")
APPROVE = os.path.join(ROOT, "bin", "stu-approve")
FAKE_GH = os.path.join(ROOT, "tests", "fake_gh.py")

FAILURES = []
COUNT = [0]


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILURES.append("%s: got %r, want %r" % (name, got, want))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def rp(p):
    return os.path.realpath(p)


# ---- git fixtures -----------------------------------------------------------------------

class World:
    """A family (or a flat one-repo config) of temp repos, each with a bare origin."""

    def __init__(self, tmp, rows=None, flat=False):
        self.tmp = rp(tmp)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        write(os.path.join(self.home, ".gitconfig"), "[init]\n\tdefaultBranch = main\n")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.pop("STU_CONFIG", None)
        self.env.update({"HOME": self.home,
                         "GIT_CONFIG_GLOBAL": os.path.join(self.home, ".gitconfig"),
                         "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "T",
                         "GIT_AUTHOR_EMAIL": "t@e", "GIT_COMMITTER_NAME": "T",
                         "GIT_COMMITTER_EMAIL": "t@e"})
        # The fake gh logs every call: the git-only checks must never reach for it.
        self.ghlog = os.path.join(self.tmp, "gh.called")
        self.fixtures = os.path.join(self.tmp, "gh.fixtures.json")
        self.ghstate = os.path.join(self.tmp, "gh.state")
        gh = os.path.join(self.tmp, "ghbin", "gh")
        os.makedirs(os.path.dirname(gh))
        os.symlink(FAKE_GH, gh)
        self.env["PATH"] = os.path.dirname(gh) + os.pathsep + self.env["PATH"]
        self.env.update({"FAKE_GH_LOG": self.ghlog, "FAKE_GH_FIXTURES": self.fixtures,
                         "FAKE_GH_STATE": self.ghstate, "STU_FORGE_REQUERY_DELAY": "0"})
        self.set_gh({})
        self.flat = flat
        rows = rows or {"app": {}, "lib": {"merge_mode": "report-only"}}
        if flat:
            rows = {"app": rows.get("app", {})}
        self.rows = rows
        self.path = {}
        self.remote = {}
        for name in rows:
            self.path[name] = self.make_repo(name)
        self.run_home = os.path.join(self.home, ".stu", "fam")
        if flat:
            self.cfg = os.path.join(self.path["app"], ".claude", "stu.md")
            fm = {"project": "app", "slug": "acme/app", "remote": "origin", "base": "main",
                  "visibility": "private", "mode": "work", "merge_mode": "direct",
                  "ci": "none"}
            fm.update(rows["app"])
            write(self.cfg, "---\nowner: o\n%s---\n" % "".join(
                "%s: %s\n" % (k, v) for k, v in fm.items() if v is not None))
            self.run_home = os.path.join(self.home, ".stu", "app")
        else:
            self.cfg = os.path.join(self.home, ".stu", "fam", "stu.md")
            write(self.cfg, self.fam_text())
        self.env["STU_CONFIG"] = self.cfg

    def set_gh(self, fixtures):
        write(self.fixtures, json.dumps(fixtures))
        if os.path.exists(self.ghstate):
            os.remove(self.ghstate)

    def make_repo(self, name):
        parent = os.path.join(self.tmp, "x")
        os.makedirs(parent, exist_ok=True)
        path = os.path.join(parent, name)
        os.makedirs(path)
        self.g(path, "init", "-q", "-b", "main")
        self.commit(path, "README.txt", "init")
        bare = os.path.join(self.tmp, "remotes", name + ".git")
        os.makedirs(os.path.dirname(bare), exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", bare], env=self.env,
                       check=True, capture_output=True)
        self.g(path, "remote", "add", "origin", bare)
        self.g(path, "push", "-q", "origin", "main")
        self.remote[name] = bare
        return rp(path)

    def fam_text(self):
        blocks = []
        for name, over in self.rows.items():
            d = {"slug": "acme/" + name, "remote": "origin", "base": "main",
                 "visibility": "private", "mode": "work", "merge_mode": "direct",
                 "ci": "none", "path": self.path[name]}
            d.update(over)
            blocks.append("\n".join(["### " + name] + ["%s: %s" % (k, v)
                                                       for k, v in d.items() if v is not None]))
        names = list(self.rows)
        text = "---\nowner: o\n---\n\n## repos\n%s\n\n## verification-commands\n```\nmake test\n```\n" % (
            "\n".join(blocks))
        for n in names[1:]:
            text += "\n## verification-commands @%s\n```\n./check\n```\n" % n
        return text

    def g(self, cwd, *args):
        p = subprocess.run(["git"] + list(args), cwd=cwd, env=self.env, capture_output=True,
                           text=True)
        if p.returncode != 0:
            raise RuntimeError("git %s: %s" % (" ".join(args), p.stderr))
        return p.stdout.strip()

    def commit(self, repo, fname, msg):
        write(os.path.join(repo, fname), msg + "\n")
        self.g(repo, "add", fname)
        self.g(repo, "commit", "-q", "-m", msg)
        return self.g(repo, "rev-parse", "HEAD")

    def landed(self, name, msg="work"):
        """A new commit on main, pushed to the bare origin. -> its sha."""
        sha = self.commit(self.path[name], msg + ".txt", msg)
        self.g(self.path[name], "push", "-q", "origin", "main")
        return sha

    def local_only(self, name, msg="local"):
        """A commit on a side branch that is never pushed. -> (branch, sha)."""
        repo = self.path[name]
        self.g(repo, "checkout", "-q", "-b", "feat-" + msg)
        sha = self.commit(repo, msg + ".txt", msg)
        self.g(repo, "checkout", "-q", "main")
        return "feat-" + msg, sha

    def tag(self, name, tag, sha):
        repo = self.path[name]
        self.g(repo, "tag", "-a", tag, sha, "-m", tag)
        self.g(repo, "push", "-q", "origin", "refs/tags/" + tag)

    def run(self, args, cwd=None):
        p = subprocess.run([BIN] + list(args), cwd=cwd or self.path["app"], env=self.env,
                           capture_output=True, text=True)
        return p.returncode, p.stdout.splitlines(), p.stderr

    def check_files(self, objective, ret, **kw):
        o = os.path.join(self.tmp, "objective.md")
        r = os.path.join(self.tmp, "return.txt")
        write(o, objective)
        write(r, ret)
        return self.run(["--objective", o, "--return", r], **kw)

    def gh_called(self):
        return os.path.exists(self.ghlog)


def pr_doc(sha, slug="acme/lib", pr=5, state="OPEN", labels=(), merge=None):
    return {"json": {"state": state, "headRefName": "feat", "headRefOid": sha,
                     "baseRefName": "main", "mergeCommit": {"oid": merge} if merge else None,
                     "labels": [{"name": n} for n in labels], "autoMergeRequest": None,
                     "url": "https://github.com/%s/pull/%d" % (slug, pr)}}


def table(rows, header="| ID | Repo | After |"):
    cols = header.count("|") - 1
    out = [header, "|" + "---|" * cols]
    for r in rows:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


def objective(rows=None, scoreboard=None, header="| ID | Repo | After |", extra="", issued=True):
    text = "# Objective: test\n\nWritten 2026-10-26. Mode: plain.\n%s\n" % extra
    if rows is not None and issued and not any(k == "Units issued" for k, _ in scoreboard or []):
        scoreboard = [("Units issued", ", ".join(r[0] for r in rows))] + list(scoreboard or [])
    if rows is not None:
        text += "\n## Units\n\n%s\n" % table(rows, header)
    if scoreboard is not None:
        text += "\n## Scoreboard\n\n%s\n" % "\n".join("%s: %s" % kv for kv in scoreboard)
    return text


def ret(**fields):
    lines = ["STATUS: CONTINUE", "CYCLE: 1"]
    for k, v in fields.items():
        lines.append("%s: %s" % (k, v))
    return "\n".join(lines) + "\n"


def status(out, ident):
    for l in out:
        if l.startswith(ident + " "):
            return l.split(" ", 2)[1:]
    return None


def term(out):
    return out[-1] if out else None


def blocked_with(out, ident, code):
    st = status(out, ident)
    return bool(st) and st[0] == "BLOCKED" and st[1].startswith(code)


FULL = "a" * 40


# ---- tests ------------------------------------------------------------------------------

def test_closing_by_ancestry():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app")
        rows = [("app#1", "app", "-")]
        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha))
        check("direct_merged_closes", (rc, status(out, "app#1"), term(out)),
              (0, ["CLOSED", "merged-on-base"], "OK"))

        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha[:12]))
        check("short_sha_blocked", (rc, blocked_with(out, "app#1", "non-full-sha"), term(out)),
              (1, True, "BLOCKED"))
        up = sha.upper()
        rc, out, err = w.check_files(objective(rows), ret(MERGED_IDS="app#1@" + up))
        check("uppercase sha blocked", blocked_with(out, "app#1", "non-full-sha"), True)

        branch, unpushed = w.local_only("app")
        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + unpushed))
        check("direct_merged_not_on_base_blocked",
              (rc, blocked_with(out, "app#1", "merged-not-on-base"), term(out)),
              (1, True, "BLOCKED"))

        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", MERGED_IDS="app#1"))
        check("merged_ids_bare_id_blocked",
              (rc, blocked_with(out, "app#1", "merged-needs-sha")), (1, True))

        check("no gh needed for ancestry", w.gh_called(), False)


def test_wrong_field_for_mode():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("lib")
        rows = [("app#1", "app", "-"), ("lib#2", "lib", "-")]
        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="lib#2", MERGED_IDS="lib#2@" + sha))
        check("wrong_field_for_mode_blocked",
              (rc, blocked_with(out, "lib#2", "wrong-field-for-mode"), term(out)),
              (1, True, "BLOCKED"))
        check("wrong_field_for_mode needs no gh", w.gh_called(), False)
        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", INTEGRATED_IDS="app#1@" + sha))
        check("integrated field needs completion integrated",
              blocked_with(out, "app#1", "wrong-field-for-mode"), True)


def test_after_pass_failed():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app")
        rows = [("app#1", "app", "-")]
        rc, out, err = w.check_files(
            objective(rows), ret(MERGED_IDS="app#1@" + sha, AFTER_PASS_FAILED="app#1 tag"))
        check("after_pass_failed_keeps_landed_open",
              (rc, status(out, "app#1"), term(out)), (0, ["OPEN", "after-pass-failed:tag"], "OK"))
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha,
                                 AFTER_PASS_FAILED="app#1 tag"))
        check("after_pass_failed_with_merged_is_open",
              (rc, status(out, "app#1")), (0, ["OPEN", "after-pass-failed:tag"]))
        # A failed required:false step is relayed as nothing at all: the unit closes.
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha,
                                 AFTER_PASS_FAILED="NONE",
                                 NOTE="notes step failed-optional"))
        check("after_pass_failed_optional_closes",
              (rc, status(out, "app#1")), (0, ["CLOSED", "merged-on-base"]))


def test_before_push():
    with tempfile.TemporaryDirectory() as tmp:
        rows = {"app": {}, "lib": {"merge_mode": "report-only",
                                   "human_checkpoints": "before-push"}}
        w = World(tmp, rows)
        branch, sha = w.local_only("lib")
        unit = [("lib#3", "lib", "-")]
        rc, out, err = w.check_files(
            objective(unit), ret(CLOSED_IDS="lib#3",
                                 APPROVAL_IDS="lib#3@%s@%s" % (branch, sha)))
        check("approval_ids_closes_before_push_unit",
              (rc, status(out, "lib#3"), term(out)),
              (0, ["CLOSED", "approval-branch-at-sha"], "OK"))

        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#3"))
        check("before_push_bare_close_blocked",
              (rc, blocked_with(out, "lib#3", "closed-without-gate-field")), (1, True))

        # The branch moves after the gate: the recorded sha is no longer its tip.
        w.g(w.path["lib"], "checkout", "-q", branch)
        w.commit(w.path["lib"], "more.txt", "more")
        w.g(w.path["lib"], "checkout", "-q", "main")
        rc, out, err = w.check_files(
            objective(unit), ret(CLOSED_IDS="lib#3",
                                 APPROVAL_IDS="lib#3@%s@%s" % (branch, sha)))
        check("approval_ids_branch_moved_blocked",
              (rc, blocked_with(out, "lib#3", "approval-branch-moved")), (1, True))

        # Leg 1 cannot be returned twice.
        branch2, sha2 = w.local_only("lib", "second")
        sb = [("Awaiting approval", "lib#3@%s@%s" % (branch2, sha2))]
        rc, out, err = w.check_files(
            objective(unit, sb), ret(CLOSED_IDS="lib#3",
                                     APPROVAL_IDS="lib#3@%s@%s" % (branch2, sha2)))
        check("approval_ids_repeat_blocked",
              (rc, blocked_with(out, "lib#3", "approval-repeat")), (1, True))
        sb = [("Awaiting approval", "lib#3@%s@%s" % (branch, sha))]
        rc, out, err = w.check_files(
            objective(unit, sb), ret(CLOSED_IDS="lib#3",
                                     APPROVAL_IDS="lib#3@%s@%s" % (branch2, sha2)))
        check("a new sha is not a repeat", (rc, status(out, "lib#3")),
              (0, ["CLOSED", "approval-branch-at-sha"]))


def test_approved():
    with tempfile.TemporaryDirectory() as tmp:
        rows = {"app": {}, "lib": {"merge_mode": "report-only",
                                   "human_checkpoints": "before-push"}}
        w = World(tmp, rows)
        b1, s1 = w.local_only("lib", "one")
        b2, s2 = w.local_only("lib", "two")
        b3, s3 = w.local_only("lib", "three")
        p = subprocess.run([APPROVE, "lib#3", s1], cwd=w.path["lib"], env=w.env,
                           capture_output=True, text=True)
        check("fixture: approval written", p.returncode, 0)
        p = subprocess.run([APPROVE, "lib#9", s3], cwd=w.path["lib"], env=w.env,
                           capture_output=True, text=True)
        check("fixture: other id approved", p.returncode, 0)
        sb = [("Awaiting approval", "lib#3@%s@%s, lib#4@%s@%s, lib#5@%s@%s" % (
            b1, s1, b2, s2, b3, s3))]
        o = os.path.join(tmp, "o.md")
        write(o, objective([("lib#3", "lib", "-"), ("lib#4", "lib", "-"),
                            ("lib#5", "lib", "-")], sb))
        rc, out, err = w.run(["--approved", "--objective", o])
        # lib#3 has its own record; lib#4 has none; lib#5's sha is approved under lib#9 only.
        check("approved_lists_records", (rc, out), (0, ["lib#3 APPROVED " + s1, "OK"]))
        write(o, objective([("lib#3", "lib", "-")], [("Awaiting approval", "NONE")]))
        rc, out, err = w.run(["--approved", "--objective", o])
        check("approved with nothing awaiting", (rc, out), (0, ["OK"]))


def test_tagged():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app", "one")
        sha2 = w.landed("app", "two")
        w.tag("app", "v1.4.1", sha)
        rows = [("app#1", "app", "-")]
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha,
                                 TAGGED_IDS="app#1=v1.4.1@" + sha))
        check("tagged_ids_peel_ok", (rc, status(out, "app#1")),
              (0, ["CLOSED", "merged-on-base,tagged"]))
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha2,
                                 TAGGED_IDS="app#1=v1.4.1@" + sha2))
        check("tagged_ids_wrong_sha_blocked",
              (rc, blocked_with(out, "app#1", "tag-peel-mismatch")), (1, True))
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha,
                                 TAGGED_IDS="app#1=v9.9.9@" + sha))
        check("an absent tag is a mismatch",
              blocked_with(out, "app#1", "tag-peel-mismatch"), True)
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1", MERGED_IDS="app#1@" + sha2,
                                 TAGGED_IDS="app#1=v1.4.1@" + sha))
        check("tagged_sha_not_merged_sha_blocked",
              (rc, blocked_with(out, "app#1", "tag-sha-not-merged-sha")), (1, True))
        rc, out, err = w.check_files(
            objective(rows), ret(TAGGED_IDS="app#1=v1.4.1@" + sha))
        check("a tag with no merged sha anywhere",
              blocked_with(out, "app#1", "tag-without-merged-sha"), True)
        # The merged sha may come from an earlier cycle's scoreboard.
        rc, out, err = w.check_files(
            objective(rows, [("Merged", "app#1@" + sha)]),
            ret(TAGGED_IDS="app#1=v1.4.1@" + sha))
        check("tag against the scoreboard Merged line", (rc, status(out, "app#1")),
              (0, ["CLOSED", "tagged"]))


def test_park_and_closes():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"mode": "park"}})
        rc, out, err = w.check_files(objective([("lib#1", "lib", "-")]),
                                     ret(CLOSED_IDS="lib#1"))
        check("park_row_unit_blocked",
              (rc, blocked_with(out, "lib#1", "park-row"), term(out)), (1, True, "BLOCKED"))
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        rc, out, err = w.check_files(objective([("app#1", "app", "-")]),
                                     ret(CLOSED_IDS="app#1"))
        check("no_pr_close_ok_direct", (rc, status(out, "app#1"), term(out)),
              (0, ["CLOSED", "no-pr"], "OK"))
        rc, out, err = w.check_files(objective([("app#1", "app", "-")]),
                                     ret(REMAINING_IDS="app#1", PARKED_IDS="NONE"))
        check("remaining ids print no line", (rc, out), (0, ["OK"]))
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff"}})
        rc, out, err = w.check_files(objective([("lib#1", "lib", "-")]),
                                     ret(CLOSED_IDS="lib#1"))
        check("no_pr_close_ok_label_handoff", (rc, status(out, "lib#1")),
              (0, ["CLOSED", "no-pr"]))


def test_integrated():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        repo = w.path["app"]
        w.g(repo, "checkout", "-q", "-b", "epic")
        sha = w.commit(repo, "unit.txt", "unit")
        w.g(repo, "push", "-q", "origin", "epic")
        w.g(repo, "checkout", "-q", "main")
        rows = [("app#1", "app", "-")]
        obj = objective(rows, extra="Base branch: origin/epic\ncompletion: integrated")
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1",
                                              INTEGRATED_IDS="app#1@" + sha))
        check("integrated_close_ok", (rc, status(out, "app#1"), term(out)),
              (0, ["CLOSED", "integrated"], "OK"))
        obj = objective(rows, extra="Base branch: origin/epic\ncompletion: integrated")
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1",
                                              INTEGRATED_IDS="app#1@" + FULL))
        check("integrated sha not in the epic branch",
              blocked_with(out, "app#1", "integrated-not-on-base"), True)
        # The epic branch is the scope base: a MERGED sha there is on base for that unit.
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1",
                                              MERGED_IDS="app#1@" + sha))
        check("epic branch counts as the scope base", status(out, "app#1"),
              ["CLOSED", "merged-on-base"])


def test_legacy_and_flat():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, flat=True)
        sha = w.landed("app")
        old = "| ID | What it is | Contended resource |"
        obj = objective([("42", "the thing", "src/")], header=old)
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="42", MERGED_IDS="42@" + sha))
        check("legacy_objective_columns", (rc, status(out, "42"), term(out)),
              (0, ["CLOSED", "merged-on-base"], "OK"))
        w.tag("app", "v1.4.2", sha)
        obj = objective([("42", "the thing", "src/")],
                        [("Merged/readied", "42@" + sha)], header=old)
        rc, out, err = w.check_files(obj, ret(TAGGED_IDS="42=v1.4.2@" + sha))
        check("legacy_merged_readied_line_read", (rc, status(out, "42")),
              (0, ["CLOSED", "tagged"]))
        # No table at all: the scoreboard's Units issued is the unit list.
        obj = objective(None, [("Units issued", "7, 8")])
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="7, 9"))
        check("epic_argument_without_table",
              (rc, status(out, "7"), blocked_with(out, "9", "not-issued")),
              (1, ["CLOSED", "no-pr"], True))
        # A unit added this return is not in the table yet.
        obj = objective([("42", "the thing", "src/")], header=old)
        rc, out, err = w.check_files(
            obj, ret(UNITS_ADDED="43 — found while testing", CLOSED_IDS="43"))
        check("units_added_same_return_ok", (rc, status(out, "43")),
              (0, ["CLOSED", "no-pr"]))
        rc, out, err = w.check_files(
            obj, ret(UNITS_CHANGED="42 -> 42a, 42b — split", CLOSED_IDS="42a"))
        check("units_changed children are issued", (rc, status(out, "42a")),
              (0, ["CLOSED", "no-pr"]))


def test_units_changed_child_inherits_after():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {"tag_by": "human", "tag_format": "v{version}"}, "lib": {}})
        sha = w.landed("app", "pred")
        rows = [("app#1", "app", "-"), ("lib#2", "lib", "app#1 (landed, tagged)")]
        sb = [("Merged", "app#1@" + sha), ("Closed", "app#1")]
        split = ret(UNITS_CHANGED="lib#2 -> lib#3, lib#4 \u2014 split", CLOSED_IDS="lib#3")
        rc, out, err = w.check_files(objective(rows, sb), split)
        check("units_changed_child_inherits_after_blocked",
              (rc, blocked_with(out, "lib#3", "predecessor-not-tagged")), (1, True))
        w.tag("app", "v1.4.1", sha)
        rc, out, err = w.check_files(objective(rows, sb), split)
        check("units_changed_child_inherits_after_passes_once_tagged",
              (rc, status(out, "lib#3")), (0, ["CLOSED", "no-pr"]))


def test_exit_3():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        rc, out, err = w.check_files(objective([("5", "app", "-")]), ret(CLOSED_IDS="5"))
        check("bare_id_in_family_is_exit_3", (rc, out, err.startswith("stu-run-check: id-form")),
              (3, [], True))
        rc, out, err = w.check_files(objective([("app#1", "app", "-")]),
                                     ret(REMAINING_IDS="5"))
        check("bare_remaining_id_in_family_is_exit_3",
              (rc, out, err.startswith("stu-run-check: id-form")), (3, [], True))
        rc, out, err = w.check_files(objective([("lib#2", "app", "-")]),
                                     ret(CLOSED_IDS="lib#2"))
        check("repo prefix differs from the repo column", (rc, out), (3, []))
        rc, out, err = w.check_files(objective([("app#1", "app", "-")]),
                                     ret(CLOSED_IDS="9"))
        check("a bare returned id in a family", (rc, out), (3, []))
        rc, out, err = w.check_files(objective([("nope#1", "nope", "-")]),
                                     ret(CLOSED_IDS="nope#1"))
        check("unknown repo", (rc, out), (3, []))

        o = os.path.join(tmp, "o.md")
        r = os.path.join(tmp, "r.txt")
        write(o, objective([("app#1", "app", "-")]))
        write(r, ret(CLOSED_IDS="app#1"))
        rc, out, err = w.run(["--objective", o, "--return", os.path.join(tmp, "missing")])
        check("exit_3_prints_no_terminal_line",
              (rc, out, re.match(r"stu-run-check: [a-z-]+: .+", err.strip()) is not None,
               len(err.strip().splitlines())), (3, [], True, 1))
        rc, out, err = w.run(["--objective", os.path.join(tmp, "missing"), "--return", r])
        check("missing objective", (rc, out), (3, []))
        rc, out, err = w.run(["--objective", o])
        check("missing --return", (rc, out), (3, []))
        rc, out, err = w.run(["--objective", o, "--return", r, "--bogus"])
        check("bad flag is exit 3", (rc, out), (3, []))
        write(o, "## Units\n\n| ID | Repo |\n|---|---|\n| only-one-cell |\n")
        rc, out, err = w.run(["--objective", o, "--return", r])
        check("unparseable table", (rc, out, "table" in err), (3, [], True))
        write(o, objective([("app#1", "app", "after-ish nonsense")]))
        rc, out, err = w.run(["--objective", o, "--return", r])
        check("unparseable after cell", (rc, out), (3, []))
        rc, out, err = w.run(["--approved", "--objective", os.path.join(tmp, "missing")])
        check("--approved with no objective file", (rc, out), (3, []))
        # A flat config in its repo's .claude/ names that repo, so it is judged from anywhere,
        # exactly as from inside the repo. One kept outside any checkout names no repo: run from
        # outside a repo, it cannot be judged.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, flat=True)
        o = os.path.join(tmp, "o.md")
        r = os.path.join(tmp, "r.txt")
        write(o, objective([("1", "the thing", "x")], header="| ID | What | Res |"))
        write(r, ret(CLOSED_IDS="1"))
        inside = w.run(["--objective", o, "--return", r])[:2]
        rc, out, err = w.run(["--objective", o, "--return", r], cwd=tmp)
        check("flat config in its checkout, run from outside the repo", (rc, out), inside)
        check("and that judgement is a real one", inside, (0, ["1 CLOSED no-pr", "OK"]))
        loose = os.path.join(tmp, "loose", "stu.md")
        write(loose, open(w.cfg).read())
        w.env["STU_CONFIG"] = loose
        rc, out, err = w.run(["--objective", o, "--return", r], cwd=tmp)
        check("flat config in no checkout, run from outside a repo", (rc, out), (3, []))


def pr_at(w, pr, **kw):
    """Serve `pr view <pr>` with the given doc fields (sha first)."""
    return {"pr view %d" % pr: pr_doc(pr=pr, **kw)}


def test_passed_and_ready():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = "b" * 40
        unit = [("lib#2", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        w.set_gh(pr_at(w, 5, sha=sha))
        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#2", PASSED_IDS=entry))
        check("report_only_passed_closes", (rc, status(out, "lib#2"), term(out)),
              (0, ["CLOSED", "passed:acme/lib#5@" + sha[:12]], "OK"))
        w.set_gh(pr_at(w, 5, sha="c" * 40))
        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#2", PASSED_IDS=entry))
        check("report_only_passed_wrong_sha_blocked",
              (rc, blocked_with(out, "lib#2", "passed-wrong-sha"), term(out)),
              (1, True, "BLOCKED"))
        w.set_gh(pr_at(w, 5, sha=sha, state="CLOSED"))
        rc, out, err = w.check_files(objective(unit), ret(PASSED_IDS=entry))
        check("a closed unmerged PR is not a pass",
              blocked_with(out, "lib#2", "passed-pr-closed"), True)
        w.set_gh(pr_at(w, 5, sha=sha, slug="acme/app"))
        rc, out, err = w.check_files(objective(unit), ret(PASSED_IDS=entry))
        check("pr-state slug differs from the entry",
              blocked_with(out, "lib#2", "passed-other-slug"), True)
        w.set_gh(pr_at(w, 5, sha=sha))
        rc, out, err = w.check_files(
            objective(unit), ret(CLOSED_IDS="lib#2", PASSED_IDS="lib#2@acme/app#5@" + sha))
        check("passed_ids_other_slug_blocked",
              (rc, blocked_with(out, "lib#2", "passed-other-slug")), (1, True))
        rc, out, err = w.check_files(objective(unit), ret(PASSED_IDS="lib#2"))
        check("a bare PASSED_IDS id", blocked_with(out, "lib#2", "passed-needs-pr-and-sha"), True)
        rc, out, err = w.check_files(objective(unit),
                                     ret(PASSED_IDS="lib#2@acme/lib#5@" + sha[:9]))
        check("a short PASSED_IDS sha", blocked_with(out, "lib#2", "non-full-sha"), True)
        w.set_gh({})
        rc, out, err = w.check_files(objective(unit), ret(PASSED_IDS=entry))
        check("a forge failure is exit 3", (rc, out), (3, []))
    # label-handoff under completion: ready
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff",
                                           "ci_merge_label": "go"}})
        sha = "d" * 40
        unit = [("lib#2", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        obj = objective(unit, extra="completion: ready")
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="lib#2", READY_IDS=entry))
        check("ready_ids_closes", (rc, status(out, "lib#2"), term(out)),
              (0, ["CLOSED", "ready-labelled:acme/lib#5,auto-merge-off"], "OK"))
        w.set_gh(pr_at(w, 5, sha=sha, labels=("other",)))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="lib#2", READY_IDS=entry))
        check("ready_ids_label_absent_blocked",
              (rc, blocked_with(out, "lib#2", "ready-label-absent")), (1, True))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="lib#2", READY_IDS="lib#2"))
        check("ready_ids_bare_id_blocked",
              (rc, blocked_with(out, "lib#2", "ready-needs-pr-and-sha")), (1, True))
        rc, out, err = w.check_files(obj, ret(READY_IDS="lib#2@acme/lib#5"))
        check("ready entry without sha", blocked_with(out, "lib#2", "ready-needs-pr-and-sha"),
              True)
        w.set_gh(pr_at(w, 5, sha="e" * 40, labels=("go",)))
        rc, out, err = w.check_files(obj, ret(READY_IDS=entry))
        check("ready head is not the gated sha", blocked_with(out, "lib#2", "ready-wrong-sha"),
              True)
    # label-handoff under completion: merged: READY_IDS tracks a labelled PR, never closes it.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff",
                                           "ci_merge_label": "go"}})
        sha = "d" * 40
        unit = [("lib#2", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        obj = objective(unit)
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(obj, ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("ready_ids_tracks_under_merged", (rc, status(out, "lib#2"), term(out)),
              (0, ["OPEN", "ready-labelled:acme/lib#5,auto-merge-off"], "OK"))
        w.set_gh(pr_at(w, 5, sha=sha, labels=("other",)))
        rc, out, err = w.check_files(obj, ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("tracked ready entry still needs the label",
              (rc, blocked_with(out, "lib#2", "ready-label-absent")), (1, True))
        w.set_gh(pr_at(w, 5, sha="e" * 40, labels=("go",)))
        rc, out, err = w.check_files(obj, ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("tracked ready entry still needs the gated sha",
              (rc, blocked_with(out, "lib#2", "ready-wrong-sha")), (1, True))
        w.set_gh(pr_at(w, 5, sha=sha, state="CLOSED", labels=("go",)))
        rc, out, err = w.check_files(obj, ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("tracked ready entry on a closed PR",
              (rc, blocked_with(out, "lib#2", "ready-pr-closed")), (1, True))
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="lib#2", READY_IDS=entry))
        check("CLOSED_IDS on a tracking field alone is blocked",
              (rc, blocked_with(out, "lib#2", "tracking-field-does-not-close")), (1, True))
        rc, out, err = w.check_files(obj, ret(PARKED_IDS="lib#2", READY_IDS=entry))
        check("a tracked unit cannot be parked",
              (rc, blocked_with(out, "lib#2", "tracked-not-remaining")), (1, True))
        rc, out, err = w.check_files(obj, ret(READY_IDS=entry))
        check("a tracked unit must stay in REMAINING_IDS",
              (rc, blocked_with(out, "lib#2", "tracked-not-remaining")), (1, True))
        landed = w.landed("lib")
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="lib#2", MERGED_IDS="lib#2@" + landed,
                                              READY_IDS=entry))
        check("a landing in the same return closes a tracked unit",
              (rc, status(out, "lib#2"), term(out)), (0, ["CLOSED", "merged-on-base"], "OK"))
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff", "ci_merge_label": None}})
        sha = "d" * 40
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(objective([("lib#2", "lib", "-")], extra="completion: ready"),
                                     ret(READY_IDS="lib#2@acme/lib#5@" + sha))
        check("an empty merge label is exit 3", (rc, out, "ci_merge_label" in err), (3, [], True))
        rc, out, err = w.check_files(objective([("lib#2", "lib", "-")]), ret(CLOSED_IDS="lib#2"))
        check("no_pr_close_ok_label_handoff (no label needed)", (rc, status(out, "lib#2")),
              (0, ["CLOSED", "no-pr"]))


def test_human_merge_ids():
    # A held gate PASS on a direct or label-handoff row closes as the owner's merge.
    for mode in ("direct", "label-handoff"):
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {}, "lib": {"merge_mode": mode, "ci_merge_label": "go"}})
            sha = "b" * 40
            unit = [("lib#2", "lib", "-")]
            entry = "lib#2@acme/lib#5@" + sha
            w.set_gh(pr_at(w, 5, sha=sha))
            rc, out, err = w.check_files(objective(unit),
                                         ret(CLOSED_IDS="lib#2", HUMAN_MERGE_IDS=entry))
            check("human_merge_ids closes a %s row" % mode,
                  (rc, status(out, "lib#2"), term(out)),
                  (0, ["CLOSED", "human-merge:acme/lib#5@" + sha[:12]], "OK"))
            rc, out, err = w.check_files(objective(unit),
                                         ret(CLOSED_IDS="lib#2", PASSED_IDS=entry))
            check("PASSED_IDS is still the wrong field on a %s row" % mode,
                  blocked_with(out, "lib#2", "wrong-field-for-mode"), True)
            rc, out, err = w.check_files(objective(unit), ret(REMAINING_IDS="lib#2",
                                                               HUMAN_MERGE_IDS=entry))
            check("a human-merge unit is not remaining on a %s row" % mode,
                  blocked_with(out, "lib#2", "closed-but-remaining"), True)
            w.set_gh(pr_at(w, 5, sha="c" * 40))
            rc, out, err = w.check_files(objective(unit), ret(HUMAN_MERGE_IDS=entry))
            check("human_merge_ids head moved on a %s row" % mode,
                  blocked_with(out, "lib#2", "human-merge-wrong-sha"), True)
            rc, out, err = w.check_files(objective(unit), ret(HUMAN_MERGE_IDS="lib#2"))
            check("a bare HUMAN_MERGE_IDS id on a %s row" % mode,
                  blocked_with(out, "lib#2", "human-merge-needs-pr-and-sha"), True)
    for over in ({"merge_mode": "report-only"}, {"merge_mode": "direct-push"},
                 {"merge_mode": "direct", "human_checkpoints": "before-push"}):
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {}, "lib": over})
            sha = "b" * 40
            w.set_gh(pr_at(w, 5, sha=sha))
            rc, out, err = w.check_files(objective([("lib#2", "lib", "-")]), ret(
                CLOSED_IDS="lib#2", HUMAN_MERGE_IDS="lib#2@acme/lib#5@" + sha))
            check("HUMAN_MERGE_IDS is the wrong field on %r" % over,
                  blocked_with(out, "lib#2", "wrong-field-for-mode"), True)


def test_before_push_leg2():
    with tempfile.TemporaryDirectory() as tmp:
        rows = {"app": {}, "lib": {"merge_mode": "report-only",
                                   "human_checkpoints": "before-push"}}
        w = World(tmp, rows)
        branch, sha = w.local_only("lib")
        unit = [("lib#3", "lib", "-")]
        entry = "lib#3@acme/lib#6@" + sha
        w.set_gh(pr_at(w, 6, sha=sha))
        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#3", PASSED_IDS=entry))
        check("before_push_leg2_unapproved_blocked",
              (rc, blocked_with(out, "lib#3", "leg2-unapproved"), term(out)),
              (1, True, "BLOCKED"))
        p = subprocess.run([APPROVE, "lib#3", sha], cwd=w.path["lib"], env=w.env,
                           capture_output=True, text=True)
        check("fixture: approval written", p.returncode, 0)
        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#3", PASSED_IDS=entry))
        check("before_push_leg2_approved_closes", (rc, status(out, "lib#3"), term(out)),
              (0, ["CLOSED", "passed:acme/lib#6@" + sha[:12]], "OK"))
        # An approval for another id at the same sha does not count.
        rc, out, err = w.check_files(
            objective([("lib#4", "lib", "-")]),
            ret(CLOSED_IDS="lib#4", PASSED_IDS="lib#4@acme/lib#6@" + sha))
        check("leg 2 needs the unit's own record", blocked_with(out, "lib#4", "leg2-unapproved"),
              True)


def test_before_push_wrong_fields():
    # A before-push row closes only on APPROVAL_IDS (leg 1) or PASSED_IDS (leg 2); MERGED_IDS
    # and READY_IDS are the wrong field whatever the merge mode.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "direct",
                                           "human_checkpoints": "before-push"}})
        sha = w.landed("lib")
        unit = [("lib#3", "lib", "-")]
        rc, out, err = w.check_files(objective(unit), ret(CLOSED_IDS="lib#3",
                                                           MERGED_IDS="lib#3@" + sha))
        check("before_push_merged_ids_blocked",
              (rc, blocked_with(out, "lib#3", "wrong-field-for-mode"), term(out)),
              (1, True, "BLOCKED"))
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff", "ci_merge_label": "go",
                                           "human_checkpoints": "before-push"}})
        sha = "d" * 40
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(
            objective([("lib#2", "lib", "-")], extra="completion: ready"),
            ret(CLOSED_IDS="lib#2", READY_IDS="lib#2@acme/lib#5@" + sha))
        check("before_push_ready_ids_blocked",
              (rc, blocked_with(out, "lib#2", "wrong-field-for-mode"), term(out)),
              (1, True, "BLOCKED"))
        rc, out, err = w.check_files(
            objective([("lib#2", "lib", "-")]),
            ret(REMAINING_IDS="lib#2", READY_IDS="lib#2@acme/lib#5@" + sha))
        check("before_push_ready_ids_not_tracked_under_merged",
              (rc, blocked_with(out, "lib#2", "wrong-field-for-mode")), (1, True))


def pr_at_slug(pr, head, slug, state, merge=None):
    return {"pr view %d" % pr: pr_doc(head, slug=slug, pr=pr, state=state, merge=merge)}


def test_waiting_and_after():
    pred_head = "b" * 40
    rows = [("lib#4", "lib", "-"), ("app#1", "app", "lib#4 (landed)")]
    sb = [("Passed", "lib#4@acme/lib#9@" + pred_head), ("Closed", "lib#4")]
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        w.set_gh(pr_at_slug(9, pred_head, "acme/lib", "OPEN"))
        obj = objective(rows, sb)
        rc, out, err = w.check_files(obj, ret(WAITING_IDS="app#1 needs: merge acme/lib#9"))
        check("waiting_valid", (rc, status(out, "app#1"), term(out)),
              (0, ["WAITING", "needs: merge acme/lib#9"], "OK"))
        rc, out, err = w.check_files(
            objective([("lib#4", "lib", "-"), ("app#1", "app", "-")], sb),
            ret(WAITING_IDS="app#1 needs: merge acme/lib#9"))
        check("waiting_without_after_blocked",
              (rc, blocked_with(out, "app#1", "waiting-without-after")), (1, True))
        rc, out, err = w.check_files(objective(rows, [("Passed", "lib#4@acme/lib#9@" + pred_head)]),
                                     ret(WAITING_IDS="app#1 needs: merge acme/lib#9"))
        check("a predecessor that is not closed", blocked_with(
            out, "app#1", "waiting-predecessor-not-closed"), True)
        rc, out, err = w.check_files(objective(rows, [("Passed", "lib#4@acme/lib#9@" + pred_head)]),
                                     ret(CLOSED_IDS="lib#4",
                                         WAITING_IDS="app#1 needs: merge acme/lib#9"))
        check("a predecessor closed in this return", status(out, "app#1")[0], "WAITING")
        rc, out, err = w.check_files(obj, ret(WAITING_IDS="app#1 reason: merge acme/lib#9"))
        check("a malformed waiting entry", blocked_with(out, "app#1", "malformed-entry"), True)
        # The predecessor has not landed: the dependent may not close.
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1"))
        check("dependent_closed_before_predecessor_landed_blocked",
              (rc, blocked_with(out, "app#1", "predecessor-not-landed")), (1, True))
        # Now it lands: the dependent closes and may no longer wait.
        m = w.landed("lib", "merge9")
        w.set_gh(pr_at_slug(9, pred_head, "acme/lib", "MERGED", m))
        rc, out, err = w.check_files(obj, ret(WAITING_IDS="app#1 needs: merge acme/lib#9"))
        check("waiting_predecessor_landed_blocked",
              (rc, blocked_with(out, "app#1", "waiting-predecessor-landed")), (1, True))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1"))
        check("dependent closes once the predecessor landed", (rc, status(out, "app#1")),
              (0, ["CLOSED", "no-pr"]))
        # The PR merged with a head other than the gated sha.
        w.set_gh(pr_at_slug(9, "f" * 40, "acme/lib", "MERGED", m))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1"))
        check("predecessor_passed_moved_head_blocked",
              (rc, blocked_with(out, "app#1", "predecessor-moved-head")), (1, True))
        rc, out, err = w.check_files(obj, ret(MOVED_IDS="app#1@" + "9" * 40))
        check("a moved unit is held to the same predecessor test",
              blocked_with(out, "app#1", "predecessor-moved-head"), True)
        # Nothing recorded for the predecessor at all.
        rc, out, err = w.check_files(objective(rows, [("Closed", "lib#4")]),
                                     ret(CLOSED_IDS="app#1"))
        check("a predecessor with no evidence", blocked_with(
            out, "app#1", "predecessor-unverified"), True)

    # Merged: cycles, squash merges and bare entries (direct predecessor in app).
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app", "pred")
        rows = [("app#1", "app", "-"), ("lib#2", "lib", "app#1 (landed)")]
        rc, out, err = w.check_files(
            objective(rows, [("Merged", "app#1@" + sha)]), ret(CLOSED_IDS="lib#2"))
        check("predecessor_from_earlier_cycle_scoreboard", (rc, status(out, "lib#2"), term(out)),
              (0, ["CLOSED", "no-pr"], "OK"))
        branch, unpushed = w.local_only("app", "side")
        rc, out, err = w.check_files(
            objective(rows, [("Merged", "app#1@" + unpushed)]), ret(CLOSED_IDS="lib#2"))
        check("a scoreboard Merged sha that is not on base", blocked_with(
            out, "lib#2", "predecessor-not-landed"), True)
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1, lib#2", MERGED_IDS="app#1"))
        check("predecessor_in_after_without_sha_blocked",
              (rc, blocked_with(out, "lib#2", "predecessor-unverified"),
               blocked_with(out, "app#1", "merged-needs-sha")), (1, True, True))
        # A squash merge: the landing commit is on base though the branch head is not.
        repo = w.path["app"]
        w.g(repo, "checkout", "-q", "-b", "feat-sq")
        w.commit(repo, "sq1.txt", "sq1")
        w.commit(repo, "sq2.txt", "sq2")
        w.g(repo, "checkout", "-q", "main")
        w.g(repo, "merge", "--squash", "feat-sq")
        w.g(repo, "commit", "-q", "-m", "squashed")
        squash = w.g(repo, "rev-parse", "HEAD")
        w.g(repo, "push", "-q", "origin", "main")
        rc, out, err = w.check_files(
            objective(rows), ret(CLOSED_IDS="app#1, lib#2", MERGED_IDS="app#1@" + squash))
        check("predecessor_direct_squash_landed",
              (rc, status(out, "app#1"), status(out, "lib#2")),
              (0, ["CLOSED", "merged-on-base"], ["CLOSED", "no-pr"]))
        check("squash ancestry needs no gh", w.gh_called(), False)

    # (landed, tagged): the tag by a human, and by stu.
    for by in ("human", "stu"):
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {"tag_by": by, "tag_format": "v{version}"}, "lib": {}})
            sha = w.landed("app", "pred")
            rows = [("app#1", "app", "-"), ("lib#2", "lib", "app#1 (landed, tagged)")]
            sb = [("Merged", "app#1@" + sha), ("Closed", "app#1")]
            rc, out, err = w.check_files(objective(rows, sb), ret(CLOSED_IDS="lib#2"))
            check("dependent_closed_tag_missing_blocked (%s)" % by,
                  (rc, blocked_with(out, "lib#2", "predecessor-not-tagged")), (1, True))
            waiting = ret(WAITING_IDS="lib#2 needs: tag app at " + sha)
            rc, out, err = w.check_files(objective(rows, sb), waiting)
            if by == "human":
                check("human_tag_waiting_valid", (rc, status(out, "lib#2"), term(out)),
                      (0, ["WAITING", "needs: tag app at " + sha], "OK"))
            w.tag("app", "v1.4.1", sha)
            if by == "stu":
                sb.append(("Tagged", "app#1=v1.4.1@" + sha))
            rc, out, err = w.check_files(objective(rows, sb), ret(CLOSED_IDS="lib#2"))
            check("dependent closes once tagged (%s)" % by, (rc, status(out, "lib#2")),
                  (0, ["CLOSED", "no-pr"]))
            rc, out, err = w.check_files(objective(rows, sb), waiting)
            check("a tagged predecessor is not waited on (%s)" % by,
                  blocked_with(out, "lib#2", "waiting-predecessor-landed"), True)
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app", "pred")
        rows = [("app#1", "app", "-"), ("lib#2", "lib", "app#1 (landed, tagged)")]
        rc, out, err = w.check_files(objective(rows, [("Merged", "app#1@" + sha)]),
                                     ret(CLOSED_IDS="lib#2"))
        check("tagged needed but the row has no tag_by", (rc, out), (3, []))


def test_close_paths():
    sha = "a1" * 20
    cases = [
        ("direct-push", {}, "", "MERGED", "PASSED"),
        ("label-handoff", {"ci_merge_label": "go"}, "completion: ready", "READY", "PASSED"),
        ("report-only", {}, "", "PASSED", "MERGED"),
    ]
    for mode, over, extra, good, bad in cases:
        with tempfile.TemporaryDirectory() as tmp:
            row = {"merge_mode": mode}
            row.update(over)
            w = World(tmp, {"lib": {}, "app": row})
            head = w.landed("app", "close-" + mode)
            w.set_gh(pr_at_slug(5, head, "acme/app", "OPEN", None))
            if mode == "label-handoff":
                w.set_gh({"pr view 5": pr_doc(head, slug="acme/app", labels=("go",))})
            obj = objective([("app#1", "app", "-")], extra=extra)

            def entry(field):
                if field == "MERGED":
                    return "MERGED_IDS", "app#1@" + head
                return field + "_IDS", "app#1@acme/app#5@" + head
            k, v = entry(good)
            rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1", **{k: v}))
            check("close_paths_direct_push_label_handoff_pr_only %s closes" % mode,
                  (rc, status(out, "app#1")[0]), (0, "CLOSED"))
            k, v = entry(bad)
            rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1", **{k: v}))
            check("close_paths_direct_push_label_handoff_pr_only %s rejects %s" % (mode, bad),
                  (rc, blocked_with(out, "app#1", "wrong-field-for-mode")), (1, True))
            if mode != "label-handoff":
                # READY_IDS tracks only on a label-handoff row; elsewhere it is the wrong field.
                k, v = entry("READY")
                rc, out, err = w.check_files(obj, ret(REMAINING_IDS="app#1", **{k: v}))
                check("close_paths %s rejects READY_IDS" % mode,
                      (rc, blocked_with(out, "app#1", "wrong-field-for-mode")), (1, True))


def test_park_anywhere():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"mode": "park"}})
        unit = [("app#1", "app", "-"), ("lib#1", "lib", "-")]
        for field, val in (("REMAINING_IDS", "lib#1"), ("PARKED_IDS", "lib#1"),
                           ("UNITS_ADDED", "lib#7 — found"),
                           ("UNITS_CHANGED", "app#1 -> lib#8 — split")):
            rc, out, err = w.check_files(objective(unit), ret(**{field: val}))
            ident = val.split()[0] if field == "UNITS_ADDED" else \
                ("lib#8" if field == "UNITS_CHANGED" else "lib#1")
            check("park_row_unit_blocked (only in %s)" % field,
                  (rc, blocked_with(out, ident, "park-row"), term(out)), (1, True, "BLOCKED"))
        rc, out, err = w.check_files(objective(unit), ret(REMAINING_IDS="app#1"))
        check("a non-park remaining id stays silent", (rc, out), (0, ["OK"]))
        # The unit table never widens the issued set.
        rc, out, err = w.check_files(objective(unit, issued=False), ret(CLOSED_IDS="app#1"))
        check("the table does not issue units", (rc, blocked_with(out, "app#1", "not-issued")),
              (1, True))


def test_closed_but_remaining():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = "b" * 40
        units = [("lib#2", "lib", "-"), ("lib#3", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        w.set_gh(pr_at(w, 5, sha=sha))
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="NONE", REMAINING_IDS="lib#2",
                                         PASSED_IDS=entry))
        check("passed_and_remaining_blocked",
              (rc, blocked_with(out, "lib#2", "closed-but-remaining"), term(out)),
              (1, True, "BLOCKED"))
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="lib#2", PARKED_IDS="lib#2",
                                         PASSED_IDS=entry))
        check("passed_and_parked_blocked",
              (rc, blocked_with(out, "lib#2", "closed-but-remaining")), (1, True))
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="lib#2", REMAINING_IDS="NONE",
                                         PASSED_IDS=entry))
        check("passed_and_closed_accepted", (rc, status(out, "lib#2"), term(out)),
              (0, ["CLOSED", "passed:acme/lib#5@" + sha[:12]], "OK"))
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="lib#2", REMAINING_IDS="lib#3",
                                         PASSED_IDS=entry))
        check("an unrelated remaining id beside a passed, closed one",
              (rc, status(out, "lib#2"), status(out, "lib#3"), term(out)),
              (0, ["CLOSED", "passed:acme/lib#5@" + sha[:12]], None, "OK"))
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = w.landed("app")
        rows = [("app#1", "app", "-")]
        rc, out, err = w.check_files(objective(rows),
                                     ret(REMAINING_IDS="app#1", MERGED_IDS="app#1@" + sha))
        check("merged_and_remaining_blocked (direct row)",
              (rc, blocked_with(out, "app#1", "closed-but-remaining")), (1, True))
        # A failed after-pass step keeps a landed unit outstanding: remaining is right there.
        rc, out, err = w.check_files(objective(rows),
                                     ret(REMAINING_IDS="app#1", MERGED_IDS="app#1@" + sha,
                                         AFTER_PASS_FAILED="app#1 tag"))
        check("after_pass_failed_may_stay_remaining",
              (rc, status(out, "app#1")), (0, ["OPEN", "after-pass-failed:tag"]))
        # ...but never a CLOSED_IDS entry: a unit with a failed after-pass step is not closed.
        rc, out, err = w.check_files(objective(rows),
                                     ret(CLOSED_IDS="app#1", REMAINING_IDS="app#1",
                                         MERGED_IDS="app#1@" + sha,
                                         AFTER_PASS_FAILED="app#1 tag"))
        check("after_pass_failed_does_not_excuse_closed_and_remaining",
              (rc, blocked_with(out, "app#1", "closed-but-remaining")), (1, True))
    # before-push leg 1: APPROVAL_IDS closes the unit.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "report-only",
                                           "human_checkpoints": "before-push"}})
        branch, sha = w.local_only("lib")
        unit = [("lib#3", "lib", "-")]
        rc, out, err = w.check_files(
            objective(unit), ret(REMAINING_IDS="lib#3",
                                 APPROVAL_IDS="lib#3@%s@%s" % (branch, sha)))
        check("approval_and_remaining_blocked",
              (rc, blocked_with(out, "lib#3", "closed-but-remaining")), (1, True))
    # completion: integrated: INTEGRATED_IDS closes; INTEGRATING_IDS counts as outstanding.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        repo = w.path["app"]
        w.g(repo, "checkout", "-q", "-b", "epic")
        sha = w.commit(repo, "unit.txt", "unit")
        w.g(repo, "push", "-q", "origin", "epic")
        w.g(repo, "checkout", "-q", "main")
        rows = [("app#1", "app", "-")]
        obj = objective(rows, extra="Base branch: origin/epic\ncompletion: integrated")
        for name, extra in (("integrated_and_remaining_blocked",
                             {"REMAINING_IDS": "app#1"}),
                            ("integrated_and_integrating_blocked",
                             {"INTEGRATING_IDS": "app#1"}),
                            ("closed_integrated_and_integrating_blocked",
                             {"CLOSED_IDS": "app#1", "INTEGRATING_IDS": "app#1"})):
            rc, out, err = w.check_files(obj, ret(INTEGRATED_IDS="app#1@" + sha, **extra))
            check(name, (rc, blocked_with(out, "app#1", "closed-but-remaining")), (1, True))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="app#1", INTEGRATED_IDS="app#1@" + sha,
                                              REMAINING_IDS="NONE", INTEGRATING_IDS="NONE"))
        check("integrated_and_closed_accepted", (rc, status(out, "app#1")),
              (0, ["CLOSED", "integrated"]))
        rc, out, err = w.check_files(obj, ret(CLOSED_IDS="NONE", INTEGRATING_IDS="app#1",
                                              REMAINING_IDS="app#1"))
        check("integrating_and_remaining_alone_is_silent", (rc, out), (0, ["OK"]))
    # label-handoff: READY_IDS closes under completion: ready, not under merged.
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff",
                                           "ci_merge_label": "go"}})
        sha = "d" * 40
        unit = [("lib#2", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
        rc, out, err = w.check_files(objective(unit, extra="completion: ready"),
                                     ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("ready_and_remaining_blocked_under_ready",
              (rc, blocked_with(out, "lib#2", "closed-but-remaining")), (1, True))
        # A landed MERGED_IDS closes under ready too (the actor merged before the gate's READY).
        rc, out, err = w.check_files(objective(unit, extra="completion: ready"),
                                     ret(CLOSED_IDS="lib#2", MERGED_IDS="lib#2@" + sha))
        check("label_handoff_merged_not_landed_blocked_under_ready",
              (rc, blocked_with(out, "lib#2", "merged-not-on-base")), (1, True))
        lsha = w.landed("lib", "ready-merged")
        rc, out, err = w.check_files(objective(unit, extra="completion: ready"),
                                     ret(CLOSED_IDS="lib#2", MERGED_IDS="lib#2@" + lsha))
        check("label_handoff_merged_landed_closes_under_ready",
              (rc, status(out, "lib#2")[0]), (0, "CLOSED"))
        # Under merged READY_IDS only tracks the unit, so it belongs beside REMAINING_IDS.
        rc, out, err = w.check_files(objective(unit), ret(REMAINING_IDS="lib#2", READY_IDS=entry))
        check("ready_and_remaining_under_merged_stays_outstanding",
              (rc, status(out, "lib#2")[0], any("closed-but-remaining" in l for l in out),
               term(out)), (0, "OPEN", False, "OK"))


def test_closed_and_moved():
    with tempfile.TemporaryDirectory() as tmp:
        w = World(tmp)
        sha = "b" * 40
        moved = "lib#2@" + sha
        units = [("lib#2", "lib", "-")]
        entry = "lib#2@acme/lib#5@" + sha
        w.set_gh(pr_at(w, 5, sha=sha))
        # (a) a closed unit that also moved this cycle is CLOSED, not OPEN moved.
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="lib#2", PASSED_IDS=entry, MOVED_IDS=moved))
        check("closed_and_moved_is_closed",
              (rc, term(out), any("lib#2 CLOSED" in l for l in out),
               any("lib#2 OPEN" in l for l in out)), (0, "OK", True, False))
        # (b) a not-closed unit with a MOVED entry is still OPEN.
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="NONE", REMAINING_IDS="lib#2",
                                         MOVED_IDS=moved))
        check("not_closed_and_moved_stays_open",
              any("lib#2 OPEN moved" in l for l in out), True)
        # (c) closed + moved + remaining is still closed-but-remaining.
        rc, out, err = w.check_files(objective(units),
                                     ret(CLOSED_IDS="lib#2", REMAINING_IDS="lib#2",
                                         PASSED_IDS=entry, MOVED_IDS=moved))
        check("closed_moved_and_remaining_blocked",
              (rc, blocked_with(out, "lib#2", "closed-but-remaining")), (1, True))


SUP_GOOD = {
    "STU-RUN": "STOPPED", "OBJECTIVE": "/runs/x/objective.md",
    "RUN-STATE": "stopped \u2014 BLOCKED: condition 8 \u2014 CI failed twice",
    "STOP-CONDITION": "8 \u2014 CI failed twice", "CYCLES": "3/12",
    "LAST-HANDOFF": "/runs/x/handoffs/c3.md", "PARKED": "0", "NEXT": "owner",
}


def sup(tmp, **over):
    f = dict(SUP_GOOD)
    f.update(over)
    path = os.path.join(tmp, "ret.md")
    write(path, "prose before\n" + "".join(
        "%s: %s\n" % (k, v) for k, v in f.items() if v is not None))
    r = subprocess.run([sys.executable, os.path.join(HERE, "run_check.py"),
                        "--supervisor-return", path], capture_output=True, text=True)
    return r.returncode, r.stdout.strip().splitlines(), r.stderr


def test_supervisor_return():
    with tempfile.TemporaryDirectory() as tmp:
        check("sup_good", sup(tmp)[:2], (0, ["OK"]))
        check("sup_done", sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none", "NEXT": "none",
                                      "RUN-STATE": "settled 2026-01-01 \u2014 x"})[:2], (0, ["OK"]))
        check("sup_done_parked", sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none",
                                             "NEXT": "settle", "PARKED": "2"})[0], 0)
        # every unit done, nothing parked, but Run state stopped (skim decisions): settle
        check("sup_done_stopped_settle", sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none",
                                                     "NEXT": "settle", "PARKED": "0",
                                                     "RUN-STATE": "stopped \u2014 DONE"})[0], 0)
        rc, out, _ = sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none", "NEXT": "none",
                                 "PARKED": "0", "RUN-STATE": "stopped \u2014 DONE"})
        check("sup_done_stopped_needs_settle", (rc, out[-1]), (1, "BLOCKED"))
        check("sup_done_waiting_on_human_none", sup(tmp, **{
            "STU-RUN": "DONE", "STOP-CONDITION": "none", "NEXT": "none", "PARKED": "0",
            "RUN-STATE": "waiting-on-human"})[0], 0)
        rc, out, _ = sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none", "NEXT": "settle",
                                 "PARKED": "0", "RUN-STATE": "settled 2026-01-01 \u2014 x"})
        check("sup_done_settled_needs_none", (rc, out[-1]), (1, "BLOCKED"))
        check("sup_waiting", sup(tmp, **{"STU-RUN": "WAITING", "STOP-CONDITION": "none",
                                         "NEXT": "owner"})[0], 0)
        check("sup_self_stop", sup(tmp, **{"STU-RUN": "SELF-STOP", "STOP-CONDITION": "none",
                                           "NEXT": "relaunch"})[0], 0)
        check("sup_cond6", sup(tmp, **{"STOP-CONDITION": "6 -- ctx", "NEXT": "relaunch"})[0], 0)
        for n, nxt in ((1, "settle"), (4, "owner"), (5, "settle"), (7, "owner"), (9, "owner"),
                       (10, "relaunch"), (11, "owner")):
            check("sup_cond%d" % n, sup(tmp, **{"STOP-CONDITION": "%d \u2014 why" % n, "NEXT": nxt})[0], 0)
        # each field malformed or absent
        cases = [
            ("STU-RUN", "RUNNING", "bad-enum"), ("STU-RUN", None, "missing"),
            ("OBJECTIVE", "rel/path.md", "not-absolute"), ("OBJECTIVE", None, "missing"),
            ("RUN-STATE", "finished", "bad-state"), ("RUN-STATE", None, "missing"),
            ("STOP-CONDITION", "8", "bad-form"), ("STOP-CONDITION", "12 \u2014 x", "bad-form"),
            ("STOP-CONDITION", None, "missing"),
            ("CYCLES", "13/12", "bad-form"), ("CYCLES", "3", "bad-form"), ("CYCLES", None, "missing"),
            ("LAST-HANDOFF", "h.md", "not-absolute"), ("LAST-HANDOFF", None, "missing"),
            ("PARKED", "-1", "bad-form"), ("PARKED", "two", "bad-form"), ("PARKED", None, "missing"),
            ("NEXT", "later", "bad-enum"), ("NEXT", None, "missing"),
            ("NEXT", "relaunch", "inconsistent"),
        ]
        for key, val, code in cases:
            rc, out, _ = sup(tmp, **{key: val})
            check("sup_%s_%s" % (key, val), (rc, out[-1], any(
                l.startswith("%s BLOCKED %s:" % (key, code)) for l in out)), (1, "BLOCKED", True))
        rc, out, _ = sup(tmp, **{"STU-RUN": "DONE", "STOP-CONDITION": "none", "NEXT": "none",
                                 "PARKED": "1"})
        check("sup_done_parked_needs_settle", (rc, out[-1]), (1, "BLOCKED"))
        rc, out, _ = sup(tmp, **{"STU-RUN": "WAITING", "STOP-CONDITION": "none", "NEXT": "none"})
        check("sup_waiting_needs_owner", (rc, out[-1]), (1, "BLOCKED"))
        # cannot judge: unreadable path -> exit 3, empty stdout
        r = subprocess.run([sys.executable, os.path.join(HERE, "run_check.py"),
                            "--supervisor-return", os.path.join(tmp, "absent.md")],
                           capture_output=True, text=True)
        check("sup_unreadable", (r.returncode, r.stdout), (3, ""))
        r = subprocess.run([sys.executable, os.path.join(HERE, "run_check.py"),
                            "--supervisor-return", os.path.join(tmp, "ret.md"),
                            "--objective", "x"], capture_output=True, text=True)
        check("sup_usage", (r.returncode, r.stdout), (3, ""))


def test_restate_premise():
    """--restate-premise swaps the handoff's one PREMISE: claim and keeps the original file."""
    old = "PREMISE: main contains abc1234, the commit this cycle merged"
    body = ("# Handoff: x \u2014 cycle 3\n\n%s\n\nGOAL:        ship it\n"
            "NEXT:        1. build unit 2 on the lock\nWRONG:       the PREMISE: field is prose here\n")
    claim = "claims.py takes the lock before it reads `runs`; $HOME isn't used"

    def go(tmp, handoff, ret="PREMISE_CLAIM: %s\n" % claim, extra=()):
        h, r = os.path.join(tmp, "h.md"), os.path.join(tmp, "r.txt")
        if handoff is not None:
            write(h, handoff)
        write(r, ret)
        p = subprocess.run([sys.executable, os.path.join(HERE, "run_check.py"), "--restate-premise",
                            h, "--return", r] + list(extra), capture_output=True, text=True)
        return p.returncode, p.stdout.strip().splitlines(), h

    def read(path):
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()

    def blocked(name, handoff, code, ret="PREMISE_CLAIM: %s\n" % claim):
        with tempfile.TemporaryDirectory() as tmp:
            rc, out, h = go(tmp, handoff, ret)
            check("restate_%s" % name, (rc, out[-1:], bool(out) and out[0].startswith(
                "PREMISE BLOCKED %s:" % code)), (1, ["BLOCKED"], True))
            check("restate_%s leaves the handoff alone" % name,
                  (read(h), sorted(os.listdir(tmp))), (handoff, ["h.md", "r.txt"]))

    with tempfile.TemporaryDirectory() as tmp:
        rc, out, h = go(tmp, body % old)
        check("restate_ok", (rc, out), (0, ["PREMISE RESTATED original: %s.orig" % h, "OK"]))
        check("restate_only_the_claim_changes", read(h), body % (
            "PREMISE: " + claim + "\nSUPERSEDED PREMISE (vacuous): " + old[len("PREMISE: "):]))
        check("restate_keeps_original", read(h + ".orig"), body % old)
        # a second restate never overwrites the first original
        first = read(h)
        rc, out, h = go(tmp, None, "PREMISE_CLAIM: another claim\n")
        check("restate_again", (rc, out[0]), (0, "PREMISE RESTATED original: %s.orig.2" % h))
        check("restate_first_original_survives", (read(h + ".orig"), read(h + ".orig.2")),
              (body % old, first))
    # Whatever follows the old claim survives byte for byte: a wrapped claim, a table, steps, prose.
    for name, rest in (("wrapped", "             the commit merged\nGOAL: g\n"),
                       ("table", "| id | state |\n| --- | --- |\n| 2 | open |\n"),
                       ("steps", "1. step one\n2. step two\n"),
                       ("mixed_case", "---\nGoal: ship\nNext:\n1. do x\n"),
                       ("crlf", "\r\nGOAL: g\r\n"), ("nothing", "")):
        with tempfile.TemporaryDirectory() as tmp:
            rc, _, h = go(tmp, "# H\n**PREMISE:** old claim\n" + rest)
            check("restate_loses_nothing_%s" % name, (rc, read(h)), (
                0, "# H\nPREMISE: %s\nSUPERSEDED PREMISE (vacuous): old claim\n%s" % (claim, rest)))
    with tempfile.TemporaryDirectory() as tmp:
        rc, _, h = go(tmp, "GOAL: g\nPREMISE: old")   # no newline at the end of the file
        check("restate_last_line", (rc, read(h)), (
            0, "GOAL: g\nPREMISE: %s\nSUPERSEDED PREMISE (vacuous): old" % claim))
    with tempfile.TemporaryDirectory() as tmp:
        rc, _, h = go(tmp, body % old, "PREMISE_CLAIM: None of the writers takes the lock\n")
        check("restate_claim_may_open_with_none", rc, 0)
        rc, _, h = go(tmp, None, "PREMISE_CLAIM: `None` is returned while the lock is held\n")
        check("restate_claim_may_open_with_the_word_None", rc, 0)
    blocked("no_premise_line", "GOAL: g\n", "premise-lines")
    blocked("two_premise_lines", "PREMISE: a\nGOAL: g\nPREMISE: b\n", "premise-lines")
    blocked("no_claim", body % old, "no-claim", "I could not find one\n")
    blocked("claim_none", body % old, "no-claim", "PREMISE_CLAIM: NONE\n")
    blocked("claim_none_reason", body % old, "no-claim",
            "PREMISE_CLAIM: NONE \u2014 no next step depends on any claim\n")
    blocked("claim_none_angle", body % old, "no-claim", "PREMISE_CLAIM: <none>\n")
    blocked("claim_none_paren", body % old, "no-claim", "PREMISE_CLAIM: NONE (no step depends)\n")
    blocked("claim_none_stop", body % old, "no-claim", "PREMISE_CLAIM: NONE. No step depends\n")
    blocked("claim_wrapped", body % old, "not-one-line",
            "PREMISE_CLAIM: the lock is taken before\n  runs is read\n")
    blocked("claim_with_prose", body % old, "not-one-line", "Here it is:\nPREMISE_CLAIM: x\n")
    blocked("same_claim", body % old, "unchanged", old.replace("PREMISE:", "PREMISE_CLAIM:") + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        check("restate_unreadable", go(tmp, None)[:2], (3, []))
        check("restate_usage", go(tmp, body % old, extra=("--objective", "x"))[:2], (3, []))


def test_owner_question_hold():
    """An unanswered row 2-6 question holds its unit: parked, never armed (owner_hold)."""
    q6 = ("# Questions\n\n## lib#2 — Option S or C?\n\n**Why it is the owner's:** row 6 — scope\n"
          "**Recommendation:** S — strong — x\n")
    q7 = q6.replace("row 6 — scope", "row 7 — wording")
    answered = q6 + "\n## Answers — 2026-11-13\n\n- lib#2 — Option S or C?: **S**\n"
    for hold, qtext, fields, want in (
            ("", q6, dict(CLOSED_IDS="lib#2", READY_IDS="R"), "held"),
            ("", q6, dict(PARKED_IDS="lib#2"), "ok"),
            ("", q6, dict(REMAINING_IDS="lib#2"), "held"),
            ("", answered, dict(CLOSED_IDS="lib#2", READY_IDS="R"), "ok"),
            ("", q7, dict(CLOSED_IDS="lib#2", READY_IDS="R"), "ok"),
            ("owner_hold: any-question\n", q7, dict(CLOSED_IDS="lib#2", READY_IDS="R"), "held"),
            ("owner_hold: none\n", q6, dict(CLOSED_IDS="lib#2", READY_IDS="R"), "ok"),
            ("owner_hold: none\n", q6, dict(REMAINING_IDS="lib#2"), "ok")):
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {}, "lib": {"merge_mode": "label-handoff",
                                               "ci_merge_label": "go"}})
            if hold:
                write(w.cfg, open(w.cfg).read().replace("owner: o\n", "owner: o\n" + hold, 1))
            sha = "d" * 40
            w.set_gh(pr_at(w, 5, sha=sha, labels=("go",)))
            o = os.path.join(w.tmp, "h", "2026-11-13-run-objective.md")
            r = os.path.join(w.tmp, "return.txt")
            write(o, objective([("lib#2", "lib", "-")], extra="completion: ready"))
            write(os.path.join(w.tmp, "h", "2026-11-13-run-questions.md"), qtext)
            f = dict((k, v.replace("R", "lib#2@acme/lib#5@" + sha) if v == "R" else v)
                     for k, v in fields.items())
            write(r, ret(**f))
            rc, out, err = w.run(["--objective", o, "--return", r])
            name = "hold %s %s %s" % (hold.strip() or "default", qtext.count("Answers"),
                                      sorted(fields))
            if want == "held":
                check(name, (rc, blocked_with(out, "lib#2", "owner-question-not-held"),
                             term(out)), (1, True, "BLOCKED"))
            else:
                check(name, (rc, term(out), err), (0, "OK", ""))


def test_owner_question_hold_shapes():
    """Heading shapes, missing rows, two questions, comma answers, exemptions, children."""
    def q(head, row="**Why it is the owner's:** row 6 — scope"):
        return "## %s\n\n%s\n**Recommendation:** x — strong — y\n" % (head, row)
    two = q("lib#2 — First?") + q("lib#2 — Second?")
    cases = [
        ("missing file", None, dict(CLOSED_IDS="lib#2"), {}, "ok"),
        ("missing row holds", q("lib#2 — X?", row="no row line"), dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("colon outside bold", q("lib#2 — X?", row="**Why it is the owner's**: row 5 — v"),
         dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("rows 4 and 5", q("lib#2 — X?", row="**Why it is the owner's:** rows 4 and 5"),
         dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("row 1 skipped", q("lib#2 — X?", row="**Why it is the owner's:** row 1"),
         dict(CLOSED_IDS="lib#2"), {}, "ok"),
        ("hash heading", q("#lib#2 — X?"), dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("ascii dash heading", q("lib#2 - X?"), dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("comma heading", q("lib#2, lib#3 — X?"), dict(CLOSED_IDS="lib#3", PARKED_IDS="lib#2"),
         {}, "held3"),
        ("paren heading", q("lib#3 (and lib#2) — X?"), dict(CLOSED_IDS="lib#2", PARKED_IDS="lib#3"),
         {}, "held"),
        ("no prefix collision", q("lib#2-ios — X?"), dict(CLOSED_IDS="lib#2"), {}, "unread"),
        ("unreadable heading", q("something else — X?"), dict(PARKED_IDS="lib#2"), {}, "unread"),
        ("two questions, one answered", two + "\n## Answers — d\n\n- lib#2 — First?: A\n",
         dict(CLOSED_IDS="lib#2"), {}, "held"),
        ("two questions, both answered", two + "\n## Answers — d\n\n- lib#2 — First?: A\n"
         "- lib#2 — Second?: B\n", dict(CLOSED_IDS="lib#2"), {}, "ok"),
        ("comma answer releases both", q("lib#2, lib#3 — X?") + "\n## Answers — d\n\n- lib#2, lib#3: B\n",
         dict(CLOSED_IDS="lib#2, lib#3"), {}, "ok"),
        ("not issued is exempt", q("lib#9 — X?") + q("lib#2 — Y?", row="**Why it is the owner's:** row 7"),
         dict(CLOSED_IDS="lib#2"), {"Ever issued": "lib#2, lib#3, lib#9"}, "ok"),
        ("already closed is exempt", q("lib#2 — X?"), dict(REMAINING_IDS="lib#3"),
         {"Closed": "lib#2"}, "ok"),
        ("after-pass-failed arms", q("lib#2 — X?"), dict(PARKED_IDS="lib#2", AFTER_PASS_FAILED="lib#2 tag"),
         {}, "held"),
        ("split of a held parent blocks", q("lib#2 — X?"),
         dict(UNITS_CHANGED="lib#2 -> lib#4 — split", PARKED_IDS="lib#4"), {}, "held"),
        ("split of an answered parent passes", q("lib#2 — X?") + "\n## Answers — d\n\n- lib#2: A\n",
         dict(UNITS_CHANGED="lib#2 -> lib#4 — split", REMAINING_IDS="lib#4"), {}, "ok"),
    ]
    for name, qtext, fields, board, want in cases:
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {}, "lib": {}})
            sb = [("Units issued", "lib#2, lib#3")] + list(board.items())
            o = os.path.join(w.tmp, "h", "2026-11-13-run-objective.md")
            write(o, objective([("lib#2", "lib", "-"), ("lib#3", "lib", "-")], scoreboard=sb))
            if qtext is not None:
                write(os.path.join(w.tmp, "h", "2026-11-13-run-questions.md"), "# Questions\n\n" + qtext)
            r = os.path.join(w.tmp, "return.txt")
            write(r, ret(**fields))
            rc, out, err = w.run(["--objective", o, "--return", r])
            if want == "ok":
                check("hold shape: " + name, (rc, term(out), err), (0, "OK", ""))
            elif want == "unread":
                check("hold shape: " + name, (rc, any("owner-question-unreadable" in l for l in out)),
                      (1, True))
            else:
                ident = {"held": "lib#2", "held3": "lib#3"}[want]
                check("hold shape: " + name, (rc, blocked_with(out, ident, "owner-question-not-held")),
                      (1, True))


def test_answer_line_ids():
    """The id list of an answer line ends at a spaced dash or a colon followed by whitespace;
    a colon inside a qualified slug id does not end it."""
    sys.path.insert(0, HERE)
    import run_check
    a = run_check.answered
    cases = [
        ("slug id, colon answer", "lib:some-slug", ["- lib:some-slug: yes"], True),
        ("slug id, dash answer", "lib:some-slug", ["- lib:some-slug \u2014 Ship it?: yes"], True),
        ("slug id, en dash", "lib:some-slug", ["- lib:some-slug \u2013 Ship it?: yes"], True),
        ("slug id, ascii dashes", "lib:some-slug", ["- lib:some-slug -- Ship it?: yes"], True),
        ("hash id, colon answer", "app#42", ["- app#42: yes"], True),
        ("hash id, dash answer", "app#42", ["- app#42 \u2014 Ship it?: yes"], True),
        ("several ids", "lib:b-slug", ["- app#42, lib:a-slug, lib:b-slug: all yes"], True),
        ("several ids, dash", "app#42", ["- lib:a-slug, app#42 \u2014 Ship it?: yes"], True),
        ("the prefix alone is not the unit", "lib", ["- lib:some-slug: yes"], False),
        ("an id in the answer prose is not named", "app#7", ["- app#42: yes, and app#7 too"], False),
        ("an id after the dash is not named", "app#7", ["- app#42 \u2014 does app#7 wait?: no"], False),
        ("colon at the line's end", "app#42", ["- app#42:"], True),
        ("bold id", "app#42", ["- **app#42:** yes"], True),
        ("backticked id", "lib:some-slug", ["- `lib:some-slug`: yes"], True),
        ("bold slug id", "lib:some-slug", ["- **lib:some-slug:** yes"], True),
        ("number id, no space", "app#42", ["- app#42:yes"], True),
        ("flat number id, no space", "42", ["- 42:yes"], True),
        ("a slug ending in digits is whole", "lib:v2", ["- lib:v2: yes"], True),
    ]
    for name, ident, lines, want in cases:
        check("answer ids: " + name, a(ident, "Ship it?", 1, lines), want)
    # end to end: a slug-id unit answered with a colon is released
    def q(head):
        return "## %s\n\n**Why it is the owner's:** row 6 \u2014 scope\n**Recommendation:** x\n" % head
    for name, answer in (("colon", "- lib:some-slug: yes\n"),
                         ("dash", "- lib:some-slug \u2014 Ship it?: yes\n")):
        with tempfile.TemporaryDirectory() as tmp:
            w = World(tmp, {"app": {}, "lib": {}})
            o = os.path.join(w.tmp, "h", "2026-11-13-run-objective.md")
            write(o, objective([("lib:some-slug", "lib", "-"), ("lib#3", "lib", "-")],
                               scoreboard=[("Units issued", "lib:some-slug, lib#3")]))
            write(os.path.join(w.tmp, "h", "2026-11-13-run-questions.md"), "# Questions\n\n"
                  + q("lib:some-slug \u2014 Ship it?") + "\n## Answers \u2014 d\n\n" + answer)
            r = os.path.join(w.tmp, "return.txt")
            write(r, ret(CLOSED_IDS="lib:some-slug", REMAINING_IDS="lib#3"))
            rc, out, err = w.run(["--objective", o, "--return", r])
            check("a slug-id unit answered with a %s is released" % name, (rc, term(out), err), (0, "OK", ""))


for t in (test_supervisor_return, test_restate_premise, test_closing_by_ancestry, test_wrong_field_for_mode, test_after_pass_failed,
          test_before_push, test_approved, test_tagged, test_park_and_closes,
          test_integrated, test_legacy_and_flat, test_units_changed_child_inherits_after, test_exit_3,
          test_passed_and_ready, test_human_merge_ids, test_before_push_leg2, test_before_push_wrong_fields,
          test_waiting_and_after,
          test_close_paths, test_park_anywhere, test_closed_but_remaining, test_closed_and_moved,
          test_owner_question_hold, test_owner_question_hold_shapes, test_answer_line_ids):
    t()

if FAILURES:
    print("FAIL: %d of %d checks" % (len(FAILURES), COUNT[0]))
    for f in FAILURES:
        print("  " + f)
    sys.exit(1)
print("ok: %d checks" % COUNT[0])
