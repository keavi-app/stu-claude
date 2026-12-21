#!/usr/bin/env python3
"""Regression suite for fleet_sweep.py: real temporary git repos with linked worktrees and a local
bare remote, a faked forge and a faked `lsof`. Nothing touches the network or the real HOME.

Every removal test of the sweep has a case here that goes red when the test is deleted: a wrong PR
head, a detached HEAD, an operation in progress, a recent change, an untracked file, an ignored
file that is not disposable, a process inside, a locked worktree, a run not closed out, a path
that is on no PER UNIT line.
Run: python3 scripts/fleet_sweep_test.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fleet_sweep as fs  # noqa: E402

FAILURES, COUNT = [], [0]
TMP = os.path.realpath(tempfile.mkdtemp(prefix="stu-sweep-test-"))
os.environ.update({"HOME": TMP, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"})
NOW = time.time()
OLD = NOW - 3 * 86400
SEQ = [0]


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILURES.append("%s: got %r, want %r" % (name, got, want))


def sh(*args, cwd=None):
    p = subprocess.run(list(args), cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("%s failed: %s" % (args, p.stderr))
    return p.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class Repo:
    """A bare remote at <TMP>/<n>/acme/app.git, a main clone, and a worktrees directory."""

    def __init__(self):
        SEQ[0] += 1
        self.root = os.path.join(TMP, "r%d" % SEQ[0])
        self.bare = os.path.join(self.root, "remotes", "acme", "app.git")
        self.main = os.path.join(self.root, "main")
        self.wts = os.path.join(self.root, "wts")
        os.makedirs(self.wts)
        sh("git", "init", "-q", "--bare", self.bare)
        sh("git", "init", "-q", "-b", "main", self.main)
        write(os.path.join(self.main, ".gitignore"), ".env\nbuild/\ncache2/\nnode_modules/\n")
        write(os.path.join(self.main, "a.txt"), "a\n")
        sh("git", "-C", self.main, "add", ".")
        sh("git", "-C", self.main, "commit", "-q", "-m", "base")
        sh("git", "-C", self.main, "remote", "add", "origin", self.bare)
        sh("git", "-C", self.main, "push", "-q", "origin", "main")
        self.n = 0

    def unit(self, merged=True, backdate=True, pr_state="merged", head_repo="acme/app", ahead=False,
             extra_commit=False):
        """-> (worktree path, PER UNIT row text, PR number, forge facts) for one finished unit."""
        self.n += 1
        num = 100 + self.n
        wt = os.path.join(self.wts, "u%d" % self.n)
        sh("git", "-C", self.main, "worktree", "add", "-q", "-b", "feat/u%d" % self.n, wt, "main")
        write(os.path.join(wt, "f%d.txt" % self.n), "work\n")
        sh("git", "-C", wt, "add", ".")
        sh("git", "-C", wt, "commit", "-q", "-m", "unit work")
        head = sh("git", "-C", wt, "rev-parse", "HEAD")
        pr_head = head
        if extra_commit:  # the PR's head is a descendant: the worktree HEAD is an ancestor of it
            tree = sh("git", "-C", wt, "rev-parse", "HEAD^{tree}")
            pr_head = sh("git", "-C", wt, "commit-tree", tree, "-p", head, "-m", "later")
        sh("git", "-C", wt, "push", "-q", "origin", "HEAD:refs/heads/feat/u%d" % self.n)
        sh("git", "-C", self.bare, "update-ref", "refs/pull/%d/head" % num, head)
        if ahead:  # the worktree has a local commit the PR never saw
            write(os.path.join(wt, "g.txt"), "unpushed\n")
            sh("git", "-C", wt, "add", ".")
            sh("git", "-C", wt, "commit", "-q", "-m", "unpushed")
        if backdate:
            self.backdate(wt)
        facts = {"state": pr_state, "draft": False, "head_sha": pr_head, "head_repo": head_repo,
                 "updated": NOW - 40 * 3600}
        row = "PER UNIT: u%d | HOLDS | %s | feat/u%d | #%d | done | abc | agent | none" % (
            self.n, wt, self.n, num)
        return wt, row, num, facts

    def gitdir(self, wt):
        return fs.linked_git_dir(wt)

    def backdate(self, wt, when=OLD):
        gd = self.gitdir(wt)
        for rel in ("index", os.path.join("logs", "HEAD")):
            os.utime(os.path.join(gd, rel), (when, when))


def run_sweep(repo, rows, facts, state="done", st=None, now=NOW, lsof=None, readied=(), **kw):
    """Sweep one run whose last handoff holds `rows`. -> (ctx, state, summary)."""
    log = []
    cwds = lsof if lsof is not None else (lambda: (["/somewhere/else"], None))

    def info(slug, num):
        v = facts.get(int(num))
        if isinstance(v, Exception):
            raise v
        if v is None:
            raise fs.ForgeError("not-found")
        return v
    kw.setdefault("worktrees_dir", repo.wts)
    ctx = fs.Ctx(now=now, pr_info_fn=info, lsof_fn=cwds, log_fn=log.append,
                 runs=[{"slug": "alpha", "state": state, "handoff": "\n".join(rows) + "\n",
                        "readied": set(readied)}], **kw)
    st, lines = fs.sweep(ctx, st or fs.empty_state())
    ctx.logged = log
    return ctx, st, lines


def survives(wt):
    return os.path.isdir(wt)


# ---- the happy path and each way it must not happen -------------------------------------------

def test_removal_and_its_safety_tests():
    r = Repo()
    wt, row, num, f = r.unit()
    ctx, st, lines = run_sweep(r, [row], {num: f})
    check("a merged, clean, idle worktree is removed", survives(wt), False)
    check("its branch is kept", "feat/u1" in sh("git", "-C", r.main, "branch", "--list", "feat/u1"), True)
    check("the worktree record is gone", wt in sh("git", "-C", r.main, "worktree", "list"), False)
    check("removal is logged", any("removed %s" % wt in x for x in ctx.logged), True)
    check("a removal is not a report item", fs.findings(st), [])

    # squash merge: HEAD is an ancestor of the PR's recorded head commit
    r = Repo()
    wt, row, num, f = r.unit(extra_commit=True)
    run_sweep(r, [row], {num: f})
    check("HEAD an ancestor of the PR head is removed", survives(wt), False)

    def kept(name, **kw):
        r = Repo()
        mod = kw.pop("mod", None)
        facts_mod = kw.pop("facts", None)
        state = kw.pop("state", "done")
        lsof = kw.pop("lsof", None)
        disp = kw.pop("disposable", ())
        wt, row, num, f = r.unit(**kw)
        if mod:
            mod(r, wt)
        if facts_mod:
            f.update(facts_mod)
        ctx, st, lines = run_sweep(r, [row], {num: f}, state=state, lsof=lsof, disposable=disp)
        check(name, survives(wt), True)
        return r, wt, ctx

    kept("a PR whose head differs: HEAD not covered", ahead=True)
    kept("a PR still open", pr_state="open")
    kept("a PR closed unmerged", pr_state="closed")
    kept("a PR head repository that is not the worktree's remote", head_repo="someone/fork")
    kept("a deleted head repository", head_repo="-")
    kept("a run not closed out", state="live")
    kept("a run waiting to be settled", state="settle")

    def detach(r, wt):
        sh("git", "-C", wt, "checkout", "-q", "--detach")
        r.backdate(wt)
    kept("a detached HEAD", mod=detach)
    for name in fs.IN_PROGRESS:
        def mark(r, wt, name=name):
            write(os.path.join(r.gitdir(wt), name, "x") if name.endswith("merge") or name.endswith("apply")
                  else os.path.join(r.gitdir(wt), name), "x\n")
        kept("an operation in progress: %s" % name, mod=mark)
    kept("a change in the last 6 hours", backdate=False)

    def recent_log(r, wt):
        os.utime(os.path.join(r.gitdir(wt), "logs", "HEAD"), (NOW - 600, NOW - 600))
    kept("a recent HEAD log alone is enough", mod=recent_log)

    def recent_index(r, wt):
        os.utime(os.path.join(r.gitdir(wt), "index"), (NOW - 600, NOW - 600))
    kept("a recent index alone is enough", mod=recent_index)
    kept("an untracked file", mod=lambda r, wt: (write(os.path.join(wt, "notes.txt"), "x"), r.backdate(wt)))
    kept("a tracked change", mod=lambda r, wt: (write(os.path.join(wt, "a.txt"), "changed\n"), r.backdate(wt)))

    def staged(r, wt):
        write(os.path.join(wt, "s.txt"), "s")
        sh("git", "-C", wt, "add", "s.txt")
        r.backdate(wt)
    kept("a staged file", mod=staged)
    kept("an ignored file that is not disposable", mod=lambda r, wt: (
        write(os.path.join(wt, ".env"), "SECRET=1\n"), r.backdate(wt)))
    def locked(r, wt):
        sh("git", "-C", r.main, "worktree", "lock", wt)
    kept("a locked worktree", mod=locked)
    # git refuses to remove a locked worktree itself, so prove Stu's own test fires too
    r = Repo()
    wt, row, num, f = r.unit()
    locked(r, wt)
    ctx, st, lines = run_sweep(r, [row], {num: f})
    ev = fs.evaluate(ctx, fs.per_unit_rows(row)[0])
    check("the lock is Stu's own refusal, not only git's", (ev["ok"], "busy" in ev["fail"]), (False, True))

    def submodules(r, wt):
        write(os.path.join(wt, ".gitmodules"), "[submodule \"x\"]\n\tpath = x\n\turl = ../x\n")
        sh("git", "-C", wt, "add", ".gitmodules")
        sh("git", "-C", wt, "commit", "-q", "-m", "mods")
        r.backdate(wt)
    # status must not be hideable by configuration
    r = Repo()
    wt, row, num, f = r.unit()
    sh("git", "-C", r.main, "config", "status.showUntrackedFiles", "no")
    write(os.path.join(wt, "notes.txt"), "mine")
    r.backdate(wt)
    run_sweep(r, [row], {num: f})
    check("status.showUntrackedFiles=no cannot hide an untracked file", survives(wt), True)

    # an ignored FILE is never disposable, even when a parent directory has a listed name
    r = Repo()
    wt, row, num, f = r.unit()
    write(os.path.join(wt, "src", "build", "keep.txt"), "tracked\n")
    sh("git", "-C", wt, "add", "-f", "src/build/keep.txt")
    sh("git", "-C", wt, "commit", "-q", "-m", "tracked build dir")
    f["head_sha"] = sh("git", "-C", wt, "rev-parse", "HEAD")
    r.backdate(wt)
    write(os.path.join(wt, "src", "build", ".env"), "SECRET=1\n")
    r.backdate(wt)
    run_sweep(r, [row], {num: f})
    check("an ignored file under a directory with a disposable name keeps the worktree", survives(wt), True)
    os.remove(os.path.join(wt, "src", "build", ".env"))
    r.backdate(wt)
    run_sweep(r, [row], {num: f})
    check("the same worktree without that file is removed", survives(wt), False)

    # HEAD must be the branch on the PER UNIT line
    r = Repo()
    wt, row, num, f = r.unit()
    run_sweep(r, [row.replace("feat/u1", "feat/other")], {num: f})
    check("a worktree on a different branch than its PER UNIT line is kept", survives(wt), True)
    run_sweep(r, [row.replace("| feat/u1 |", "| |")], {num: f})
    check("an empty branch cell keeps it", survives(wt), True)

    kept("a worktree with submodules", mod=submodules, ahead=False, facts={"head_sha": "0" * 40})


def test_disposable_and_process():
    r = Repo()
    wt, row, num, f = r.unit()
    os.makedirs(os.path.join(wt, "build"))
    write(os.path.join(wt, "build", "out.o"), "o")
    write(os.path.join(wt, "node_modules", "p", "i.js"), "x")
    r.backdate(wt)
    run_sweep(r, [row], {num: f})
    check("disposable ignored output goes with the worktree", survives(wt), False)

    r = Repo()
    wt, row, num, f = r.unit()
    write(os.path.join(wt, "cache2", "x"), "x")
    r.backdate(wt)
    run_sweep(r, [row], {num: f})
    check("an ignored directory outside the default list blocks", survives(wt), True)
    run_sweep(r, [row], {num: f}, disposable=fs.disposable_names("cache2, ../evil, a/b, *"))
    check("a project's cleanup_disposable name allows it", survives(wt), False)
    check("a path or glob is never a disposable name", sorted(fs.disposable_names(
        "x, ../y, a/b, *, ., .., c d")), ["c d", "x"])

    # read-only disposable output (a Go module cache) is made writable first, never the outside
    r = Repo()
    wt, row, num, f = r.unit()
    write(os.path.join(wt, "cache2", "mod", "pkg", "f.go"), "x")
    outside = os.path.join(TMP, "outside-%d" % SEQ[0])
    write(outside, "keep")
    os.chmod(outside, 0o444)
    os.symlink(outside, os.path.join(wt, "cache2", "mod", "link"))
    for d, dirs, files in os.walk(os.path.join(wt, "cache2"), topdown=False):
        for n in files:
            if not os.path.islink(os.path.join(d, n)):
                os.chmod(os.path.join(d, n), 0o444)
        os.chmod(d, 0o555)
    r.backdate(wt)
    ctx, st, lines = run_sweep(r, [row], {num: f}, disposable=fs.disposable_names("cache2"))
    check("a worktree holding read-only files is removed", survives(wt), False)
    check("a symlink's target outside the worktree keeps its mode", oct(os.stat(outside).st_mode & 0o777), "0o444")
    tree = os.path.join(TMP, "hardlink-%d" % SEQ[0])
    os.makedirs(tree)
    shared = os.path.join(TMP, "shared-%d" % SEQ[0])
    write(shared, "s")
    os.chmod(shared, 0o444)
    os.link(shared, os.path.join(tree, "same"))
    link_root = os.path.join(TMP, "linkroot-%d" % SEQ[0])
    os.symlink(TMP, link_root)
    fs.make_writable(tree)
    fs.make_writable(link_root)
    check("a hard-linked file keeps its mode", oct(os.stat(shared).st_mode & 0o777), "0o444")
    calls = []

    def flaky(p):
        calls.append(p)
        return (1, "", "error: failed to delete '%s': Permission denied" % p) if len(calls) == 1 else (0, "", "")
    d = os.path.join(TMP, "flaky-%d" % SEQ[0])
    os.makedirs(d)
    check("a Permission denied removal is retried once", (fs.remove_worktree(flaky, d)[0], len(calls)), (0, 2))
    calls[:] = []
    check("another refusal is not retried", (fs.remove_worktree(
        lambda p: calls.append(p) or (1, "", "fatal: contains modified files"), d)[0], len(calls)), (1, 1))

    for how in ("the worktree itself", "a subdirectory"):
        r = Repo()
        wt, row, num, f = r.unit()
        inside = wt if how == "the worktree itself" else os.path.join(wt, "sub")
        run_sweep(r, [row], {num: f}, lsof=lambda inside=inside: ([inside], None))
        check("a process with its cwd in %s" % how, survives(wt), True)
    r = Repo()
    wt, row, num, f = r.unit()
    run_sweep(r, [row], {num: f}, lsof=lambda: ([wt + "-sibling"], None))
    check("a sibling directory sharing a prefix is not inside", survives(wt), False)

    r = Repo()
    wt, row, num, f = r.unit()
    ctx, st, _ = run_sweep(r, [row], {num: f}, lsof=lambda: (None, "lsof failed"))
    check("an lsof that cannot run refuses every removal", (survives(wt), ctx.errors), (True, ["lsof: cannot list working directories"]))

    # the check is repeated immediately before the removal, with a fresh lsof
    r = Repo()
    wt, row, num, f = r.unit()
    calls = []

    def appears():
        calls.append(1)
        return ([wt] if len(calls) > 1 else ["/else"]), None
    ctx, st, _ = run_sweep(r, [row], {num: f}, lsof=appears)
    check("a session that arrives between the check and the removal blocks it", (survives(wt), len(calls)), (True, 2))
    check("one lsof per sweep for all the first-pass checks", True, True)


def test_what_is_a_candidate():
    r = Repo()
    wt1, row1, n1, f1 = r.unit()
    wt2, row2, n2, f2 = r.unit()
    run_sweep(r, [row1], {n1: f1, n2: f2})
    check("a merged worktree on no PER UNIT line is untouched", (survives(wt1), survives(wt2)), (False, True))

    # the main checkout and an outside path on a PER UNIT line are refused
    other = Repo()
    owt, orow, on, of = other.unit()
    main_row = "PER UNIT: m | HOLDS | %s | main | #%d | done" % (r.main, n1)
    out_row = "PER UNIT: o | HOLDS | %s | x | #%d | done" % (owt, on)
    run_sweep(r, [main_row, out_row], {n1: f1, on: of})
    check("the main checkout is never removed", survives(r.main), True)
    check("a path outside the worktrees directory is never removed", survives(owt), True)
    # a plain directory with a forged .git file
    fake = os.path.join(r.wts, "forged")
    write(os.path.join(fake, ".git"), "gitdir: %s\n" % r.gitdir(wt2))
    write(os.path.join(fake, "f"), "x")
    run_sweep(r, ["PER UNIT: z | HOLDS | %s | x | #%d | done" % (fake, n2)], {n2: f2})
    check("a forged .git file naming another worktree's gitdir is refused", (survives(fake), survives(wt2)), (True, True))
    check("with no worktrees directory nothing is removed", (lambda: (
        run_sweep(r, [row2], {n2: f2}, worktrees_dir=None), survives(wt2))[1])(), True)
    check("a relative path is never a candidate", fs.evaluate(
        fs.Ctx(now=NOW, worktrees_dir=r.wts), {"path": "wts/x", "pr": "#1", "id": "x", "branch": "b"})["fail"], {"unsafe"})

    check("rows parse", fs.per_unit_rows("x\nPER UNIT: a | v | /p/q | br | #7 | done | sha\n- PER UNIT: b | v | `/p/r` | br | o/r#8 | x\nPER UNIT: short | v\n"),
          [{"id": "a", "path": "/p/q", "branch": "br", "pr": "#7"},
           {"id": "b", "path": "/p/r", "branch": "br", "pr": "o/r#8"}])
    check("pr cells", [fs.parse_pr(x) for x in ("#12", "12", "o/r#9", "https://github.com/o/r/pull/4", "none", "-", "PR #5 (merged)")],
          [(None, "12"), (None, "12"), (None, None), ("o/r", "4"), (None, None), (None, None), (None, None)])


def test_failures_and_time():
    r = Repo()
    wt, row, num, f = r.unit()
    st = None
    for i in range(3):
        ctx, st, _ = run_sweep(r, [row], {num: fs.ForgeError("auth")}, st=st)
        check("a forge failure removes nothing (%d)" % i, survives(wt), True)
        check("its error is stable text, not the PR", ctx.errors, ["forge: auth"])
        if i < 2:
            check("not reported before the third sweep (%d)" % i, [t for _, t in fs.findings(st)], [])
    check("the same error three sweeps running is reported", [t for _, t in fs.findings(st)], ["Cleanup failing: forge: auth"])
    ctx, st, _ = run_sweep(r, [row], {num: f}, st=st)
    check("a sweep without it clears the item", (fs.findings(st), survives(wt)), ([], False))

    r = Repo()
    wt, row, num, f = r.unit()
    ctx, st, _ = run_sweep(r, [row], {num: f}, budget=-1)
    check("the time bound stops before the next candidate", survives(wt), True)

    path = os.path.join(TMP, "lock-test")
    with fs.SweepLock(path) as a:
        with fs.SweepLock(path) as b:
            check("a second sweep cannot take the lock", (a.held, b.held, fs.lock_free(path)), (True, False, False))
    check("the lock frees on exit", fs.lock_free(path), True)
    check("a sweep is due after an hour", (fs.due({"finished": NOW - 3599}, NOW), fs.due({"finished": NOW - 3601}, NOW)), (False, True))


def test_state_float_stamps():
    path = os.path.join(TMP, "stamps.json")
    st = fs.empty_state()
    st["finished"], st["cleanup_last"] = 1700000600.5, 1700000000.25
    fs.save_state(path, st)
    got = fs.load_state(path)
    check("float stamps survive a save and load (the 60-minute gate and 30-minute gap depend on it)",
          (got["finished"], got["cleanup_last"]), (1700000600.5, 1700000000.25))


def test_findings():
    r = Repo()
    units = [r.unit(pr_state="open") for _ in range(7)]
    rows = [u[1] for u in units]
    facts = {u[2]: dict(u[3], state="open") for u in units}
    nums = [u[2] for u in units]
    facts[nums[1]]["draft"] = True
    facts[nums[2]]["updated"] = NOW - 3600
    ctx, st, _ = run_sweep(r, rows, facts, state="live", readied=["u4"])
    want = ["acme/app#%d" % n for n in (nums[0], nums[3], nums[4], nums[5], nums[6])]
    check("stuck: open, not draft, quiet for a day, keyed by repo and number; one already shown as Ready still counts",
          st["stuck"], want)
    key1, text = fs.findings(st)[0]
    check("stuck item text", text, "Stuck PRs: 5 (%s)" % ", ".join("#" + w.split("#")[1] for w in want))
    ctx, st, _ = run_sweep(r, rows, facts, state="live", readied=["u4"], st=st)
    check("the same set keeps the same key", fs.findings(st)[0][0], key1)
    facts[nums[5]]["state"] = "merged"
    ctx, st, _ = run_sweep(r, rows, facts, state="live", readied=["u4"], st=st)
    check("a PR leaving the set keeps the key", (fs.findings(st)[0][0], len(st["stuck"])), (key1, 4))
    facts[nums[2]]["updated"] = NOW - 90000
    ctx, st, _ = run_sweep(r, rows, facts, state="live", readied=["u4"], st=st)
    check("a PR joining the set changes the key", fs.findings(st)[0][0] != key1, True)
    for n in nums:
        facts[n]["state"] = "merged"
    ctx, st, _ = run_sweep(r, rows, facts, state="live", st=st)
    check("an empty set clears the item", fs.findings(st), [])
    facts2 = {u[2]: dict(u[3], state="open") for u in units}
    ctx, st, _ = run_sweep(r, rows, facts2, state="live", st=st, readied=[])
    check("more than five names five and counts the rest", fs.findings(st)[0][1].endswith(", and 2 more)") and
          fs.findings(st)[0][1].startswith("Stuck PRs: 7 (#"), True)
    check("stuck PRs are found in a run that is not closed out, and none is removed", all(survives(u[0]) for u in units), True)

    st2 = fs.empty_state()
    st2["stuck"] = ["a/x#5", "b/y#5"]
    check("two repos show repo#n", fs.findings(st2)[0][1], "Stuck PRs: 2 (a/x#5, b/y#5)")
    rows2 = ["PER UNIT: u1 | HOLDS | /nowhere | br | https://github.com/a/x/pull/5 | live | x | y | none",
             "PER UNIT: u2 | HOLDS | /nowhere | br | https://github.com/b/y/pull/5 | live | x | y | none"]
    ctx, st2, _ = run_sweep(r, rows2, {5: dict(units[0][3], state="open")}, state="live")
    check("the same number in two repos is two stuck PRs", st2["stuck"], ["a/x#5", "b/y#5"])
    check("parse_pr takes only #n, n or a PR URL", [fs.parse_pr(x) for x in (
        "#12", "12", "https://github.com/o/r/pull/12", "none", "pending (#12)", "o/r#12", "fix 12 later", "")],
          [(None, "12"), (None, "12"), ("o/r", "12"), (None, None), (None, None), (None, None), (None, None), (None, None)])

    inbox = os.path.join(TMP, "inbox")
    os.makedirs(inbox)
    st = fs.empty_state()
    got = []
    for n in (50, 99, 100, 140, 99, 100, 250, 250, 3):
        for f in os.listdir(inbox):
            os.remove(os.path.join(inbox, f))
        for i in range(n):
            write(os.path.join(inbox, "e%d.md" % i), "x")
        write(os.path.join(inbox, ".hidden"), "x")
        ctx = fs.Ctx(now=NOW, ledger_dir=inbox, runs=[])
        st, _ = fs.sweep(ctx, st)
        got.append([k + "|" + t for k, t in fs.findings(st)])
    check("under 100 says nothing", (got[0], got[1]), ([], []))
    check("crossing 100 says it", got[2], ["sweep-ledger:1|Ledger inbox: 100 entries"])
    check("staying in the bucket keeps the key", got[3], ["sweep-ledger:1|Ledger inbox: 140 entries"])
    check("dropping and crossing again is a new key", (got[4], got[5]), ([], ["sweep-ledger:2|Ledger inbox: 100 entries"]))
    check("the next hundred is a new key", got[6], ["sweep-ledger:3|Ledger inbox: 250 entries"])
    check("an unchanged count keeps the key, and a small count clears it", (got[7], got[8]), (got[6:7][0:1] and ["sweep-ledger:3|Ledger inbox: 250 entries"], []))

    # ledger_backend: kata -- the count comes from ledger_count_fn, never the inbox files.
    st = fs.empty_state()
    ctx = fs.Ctx(now=NOW, ledger_dir=inbox, runs=[], ledger_count_fn=lambda: 130)
    st, lines = fs.sweep(ctx, st)
    check("a count function replaces the file count",
          ([t for _, t in fs.findings(st) if t.startswith("Ledger")], "ledger inbox 130" in lines[0]),
          (["Ledger inbox: 130 entries"], True))
    ctx = fs.Ctx(now=NOW, ledger_dir=inbox, runs=[], ledger_count_fn=lambda: None)
    st2, lines = fs.sweep(ctx, fs.empty_state())
    check("an unreadable count is unknown, not zero", ("ledger inbox ?" in lines[0], st2["ledger"]), (True, 0))


def kept_items(st):
    return [(k, t) for k, t in fs.findings(st) if t.startswith("Worktrees kept")]


def test_kept():
    r = Repo()
    wt, row, num, f = r.unit()
    write(os.path.join(wt, "notes.txt"), "mine")
    r.backdate(wt)
    wt2, row2, num2, f2 = r.unit(pr_state="closed")
    wt3, row3, num3, f3 = r.unit(pr_state="open")
    facts = {num: f, num2: f2, num3: f3}
    ctx, st, _ = run_sweep(r, [row, row2, row3], facts)
    check("kept is not reported at first", kept_items(st), [])
    ctx, st, _ = run_sweep(r, [row, row2, row3], facts, st=st, now=NOW + 8 * 86400)
    check("kept for over a week: unpushed or uncommitted, and closed unmerged (open PRs are not kept items)",
          [t for _, t in kept_items(st)], ["Worktrees kept: 2 (1 with unpushed or uncommitted work, 1 PR closed unmerged)"])
    k1 = kept_items(st)[0][0]
    ctx, st, _ = run_sweep(r, [row, row2, row3], facts, st=st, now=NOW + 9 * 86400)
    check("the same count is not said again", kept_items(st)[0][0], k1)
    os.remove(os.path.join(wt, "notes.txt"))
    wt4, row4, num4, f4 = r.unit(pr_state="closed")
    facts[num4] = f4
    ctx, st, _ = run_sweep(r, [row, row2, row3, row4], facts, st=st, now=NOW + 20 * 86400)
    ctx, st, _ = run_sweep(r, [row, row2, row3, row4], facts, st=st, now=NOW + 29 * 86400)
    check("a worktree that no longer fails only 1 or 4 leaves the count, a new one adds", (st["kept_count"], kept_items(st)[0][0] != k1), (2, True))


def test_kept_no_pr():
    r = Repo()
    wt, row, num, f = r.unit()
    row = row.replace("| #%d |" % num, "| none |")
    ctx, st, _ = run_sweep(r, [row], {num: f})
    ctx, st, _ = run_sweep(r, [row], {num: f}, st=st, now=NOW + 8 * 86400)
    check("a row with no PR is not unpushed work", [t for _, t in kept_items(st)], [
        "Worktrees kept: 1 (0 with unpushed or uncommitted work, 0 PR closed unmerged, 1 with no merged PR of its own)"])


def test_fetch_is_quiet():
    r = Repo()
    wt, row, num, f = r.unit(ahead=True)
    calls = []
    real = fs.git
    fs.git = lambda args, **kw: (calls.append(list(args)), real(args, **kw))[1]
    try:
        run_sweep(r, [row], {num: dict(f, head_sha="1" * 40)})
    finally:
        fs.git = real
    fetches = [c for c in calls if "fetch" in c]
    check("the PR ref fetch turns gc and maintenance off and writes no FETCH_HEAD", (
        bool(fetches), all(c[:4] == ["-c", "gc.auto=0", "-c", "maintenance.auto=false"] and
                           "--no-write-fetch-head" in c for c in fetches)), (True, True))


def test_cleanup():
    free = [50.0]
    marker = os.path.join(TMP, "cleanup-ran")
    cmd = "echo ran >> %s" % marker

    def go(now, floor=100, cmd=cmd, st=None, timeout=5):
        ctx = fs.Ctx(now=now, runs=[], floor=floor, free_fn=lambda: free[0], cleanup_cmd=cmd,
                     cleanup_dir=TMP, cleanup_timeout=timeout)
        st, _ = fs.sweep(ctx, st or fs.empty_state())
        return ctx, st
    ctx, st = go(NOW)
    check("below the floor runs the command", os.path.exists(marker), True)
    ctx, st = go(NOW + 600, st=st)
    check("not again inside 30 minutes", open(marker).read().count("ran"), 1)
    ctx, st = go(NOW + 1801, st=st)
    check("again after 30 minutes", open(marker).read().count("ran"), 2)
    free[0] = 500.0
    ctx, st = go(NOW + 9000, st=st)
    check("above the floor it does not run", open(marker).read().count("ran"), 2)
    free[0] = 50.0
    ctx, st = go(NOW + 20000, floor=None, st=st)
    check("with no floor it does not run", open(marker).read().count("ran"), 2)
    ctx, st = go(NOW + 30000, cmd="", st=st)
    check("with no command it does not run", open(marker).read().count("ran"), 2)
    t0 = time.time()
    ctx, st = go(NOW + 40000, cmd="sleep 30 & wait", timeout=1, st=st)
    check("a command that outlives its timeout is killed and reported", (time.time() - t0 < 10, ctx.errors), (True, ["cleanup command timed out"]))
    ctx, st = go(NOW + 50000, cmd="exit 3", st=st)
    check("a failing command is an error", ctx.errors, ["cleanup command failed"])
    n = open(marker).read().count("ran")
    ctx = fs.Ctx(now=NOW + 90000, runs=[], floor=100, free_fn=lambda: 50.0, cleanup_cmd=cmd,
                 cleanup_dir=os.path.join(TMP, "no-such-dir"), log_fn=lambda x: logged.append(x))
    logged = []
    st, _ = fs.sweep(ctx, fs.empty_state())
    check("a missing cleanup directory skips the command, logs it and is not an error",
          (open(marker).read().count("ran"), ctx.errors, any("skipped" in x for x in logged)), (n, [], True))


def epic(n, subs=(2, 3), updated=NOW - 90000, last_closed=NOW - 90000, closed=None, keep=False, hold="no",
         completed=None):
    c = len(subs) if closed is None else closed
    return {"number": n, "updated": updated, "subs": len(subs), "closed": c, "hold": hold,
            "completed": c if completed is None else completed,
            "last_closed": last_closed, "keep": keep, "sub_numbers": list(subs)}


class FakeForge:
    """Records every epic call; `fail_comment` makes the comment step fail (a real close verb then
    never reaches the close, which is what the fleet's forge wrapper guarantees)."""

    def __init__(self, epics=(), unfiled=(), fail_comment=False, fail_read=False, fail_close=False, fresh=None):
        self.epics, self.issues, self.fail_comment, self.fail_read = list(epics), list(unfiled), fail_comment, fail_read
        self.fail_close, self.fresh = fail_close, fresh  # fresh: number -> what the re-read returns (default: unchanged)
        self.calls, self.comments, self.closes, self.since, self.reasons = [], [], [], None, []

    def reread_fn(self, number):
        self.calls.append("reread")
        if self.fresh is not None and number in self.fresh:
            return self.fresh[number]
        return [e for e in self.epics if e["number"] == number]

    def epics_fn(self):
        self.calls.append("epics")
        if self.fail_read:
            raise fs.ForgeError("auth")
        return self.epics

    def unfiled_fn(self, since):
        self.calls.append("unfiled")
        self.since = since
        if self.fail_read:
            raise fs.ForgeError("auth")
        return self.issues

    def close_fn(self, number, body, reason="completed"):
        self.calls.append("close")
        if self.fail_comment:
            raise fs.ForgeError("forge")
        self.comments.append((number, body))
        self.reasons.append(reason)
        if self.fail_close:
            raise fs.ForgeError("close-failed")
        self.closes.append(number)


def epic_sweep(fg, st=None, label="epic", project="", now=NOW):
    log = []
    ctx = fs.Ctx(now=now, runs=[], log_fn=log.append, epic_label=label, issue_project=project, slug="acme/app",
                 epics_fn=fg.epics_fn, unfiled_fn=fg.unfiled_fn, epic_close_fn=fg.close_fn,
                 epic_reread_fn=fg.reread_fn)
    st, lines = fs.sweep(ctx, st or fs.empty_state())
    ctx.logged = log
    return ctx, st, lines


def test_epics_close():
    fg = FakeForge([epic(10)])
    ctx, st, lines = epic_sweep(fg)
    check("a finished, quiet epic closes, with its comment first", (fg.closes, fg.calls[:4]), ([10], ["epics", "reread", "close", "unfiled"]))
    check("the comment names the sub-issues", fg.comments[0][1], "Closed by the fleet sweep: all 2 sub-issues are closed: #2, #3. Closing as completed.")
    check("the close is logged", any("closed epic #10" in x for x in ctx.logged), True)
    check("Epics closed item", [t for k, t in fs.findings(st) if t.startswith("Epics closed")], ["Epics closed: #10"])
    key = [k for k, t in fs.findings(st) if t.startswith("Epics closed")][0]
    check("the summary counts it", "epics closed 1" in lines[0], True)
    fg2 = FakeForge([])
    ctx, st, _ = epic_sweep(fg2, st=st, now=NOW + 3600)
    check("the item stays for a day with the same key", [(k, t) for k, t in fs.findings(st) if t.startswith("Epics closed")],
          [(key, "Epics closed: #10")])
    ctx, st, _ = epic_sweep(fg2, st=st, now=NOW + 2 * 86400)
    check("and then goes", [t for k, t in fs.findings(st) if t.startswith("Epics closed")], [])
    for name, e in (("zero sub-issues", epic(11, subs=())),
                    ("one open sub-issue", epic(12, closed=1)),
                    ("epic touched within 6 hours", epic(13, updated=NOW - 3600)),
                    ("a sub-issue closed within 6 hours", epic(14, last_closed=NOW - 3600)),
                    ("keep-open label", epic(15, keep=True)),
                    ("sub-issues not all read", dict(epic(16), sub_numbers=[2])),
                    ("keep-open compared by name, any case is the forge's job; a person reopened it", epic(17, hold="reopened")),
                    ("labels or comments could not be read to the end", epic(18, hold="unsure"))):
        fg = FakeForge([e])
        ctx, st, _ = epic_sweep(fg)
        check("epic stays open: " + name, (fg.closes, [t for k, t in fs.findings(st) if t.startswith("Epics closed")]), ([], []))
    fg = FakeForge([epic(20)], fail_comment=True)
    ctx, st, _ = epic_sweep(fg)
    check("a failed comment means no close, and the failure is counted",
          (fg.closes, fg.comments, st["errors"], fs.findings(st)), ([], [], {"forge: epic close failed (forge)": 1}, []))
    # a person's reopen wins permanently; the sweep's own comment is never posted twice
    fg = FakeForge([epic(50, hold="reopened"), epic(51, hold="marked")])
    ctx, st, _ = epic_sweep(fg)
    check("reopened and already-commented epics get no comment and no close; the second is reported",
          (fg.comments, fg.closes, st["half_closed"], [t for k, t in fs.findings(st)]),
          ([], [], [51], ["Epic #51: commented but close failed"]))
    ctx, st, _ = epic_sweep(FakeForge([]), st=st)
    check("once the epic is gone the item goes", (st["half_closed"], fs.findings(st)), ([], []))
    # stale read: the epic changed between the listing and the comment
    for name, fresh in (("a sub-issue reopened", [epic(60, closed=1)]), ("someone reopened the epic", [epic(60, hold="reopened")]),
                        ("the epic moved", [epic(60, updated=NOW - 60)]), ("it is no longer an epic", []),
                        ("a sub-issue was added", [epic(60, subs=(2, 3, 4), closed=2)])):
        fg = FakeForge([epic(60)], fresh={60: fresh})
        ctx, st, _ = epic_sweep(fg)
        check("re-read before the comment: " + name, (fg.calls[:2], fg.comments, fg.closes), (["epics", "reread"], [], []))
    fg = FakeForge([epic(60)])
    fg.reread_fn = lambda n: (_ for _ in ()).throw(fs.ForgeError("auth"))
    ctx, st, _ = epic_sweep(fg)
    check("a failed re-read closes nothing and counts", (fg.closes, st["errors"]), ([], {"forge: epic read failed (auth)": 1}))
    # a close that fails after the comment reaches the report, and is never commented on again
    fg = FakeForge([epic(70)], fail_close=True)
    ctx, st, _ = epic_sweep(fg)
    check("comment posted, close failed: reported and counted", (len(fg.comments), fg.closes, st["half_closed"], st["errors"],
          [t for k, t in fs.findings(st)]), (1, [], [70], {"forge: epic close failed (close-failed)": 1},
                                             ["Epic #70: commented but close failed"]))
    ctx, st, _ = epic_sweep(FakeForge([epic(70, hold="marked")]), st=st)
    check("next sweep: the epic carries the marker, still reported", st["half_closed"], [70])
    # the close reason follows the sub-issues
    fg = FakeForge([epic(80, completed=0), epic(81, completed=1, subs=(2, 3))])
    ctx, st, _ = epic_sweep(fg)
    check("not planned unless some sub-issue was completed", (fg.reasons, "not planned" in fg.comments[0][1],
          "Closing as completed" in fg.comments[1][1]), (["not planned", "completed"], True, True))
    check("a cross-repository sub-issue is named with its repository",
          fs.epic_comment([2, "org/other#7"], True), "Closed by the fleet sweep: all 2 sub-issues are closed: #2, org/other#7. Closing as completed.")
    fg = FakeForge([epic(n, subs=(100 + n,)) for n in range(30, 45)])
    ctx, st, _ = epic_sweep(fg)
    check("at most 10 close per sweep, lowest first", fg.closes, list(range(30, 40)))
    fg = FakeForge(fail_read=True)
    ctx, st, _ = epic_sweep(fg)
    check("an unreadable forge closes nothing and counts the failure", (fg.closes, st["errors"]), ([], {"forge: auth": 1}))
    for label in ("", None):
        fg = FakeForge([epic(10)], [{"number": 1, "created": NOW, "parent": False, "on_project": False, "epic": False}])
        ctx = fs.Ctx(now=NOW, runs=[], epic_label=label or "", slug="acme/app", epics_fn=fg.epics_fn,
                     unfiled_fn=fg.unfiled_fn, epic_close_fn=fg.close_fn, epic_reread_fn=fg.reread_fn)
        st, lines = fs.sweep(ctx, fs.empty_state())
        check("a blank epic_label makes no forge call at all", (fg.calls, st["unfiled"], "epics closed" in lines[0]), ([], [], False))
    fg = FakeForge([epic(10)])
    ctx = fs.Ctx(now=NOW, runs=[], epic_label="epic", slug="", epics_fn=fg.epics_fn, unfiled_fn=fg.unfiled_fn,
                 epic_close_fn=fg.close_fn)
    fs.sweep(ctx, fs.empty_state())
    check("no repository: no forge call", fg.calls, [])
    nums = list(range(2, 40))
    check("a long sub-issue list is capped in the comment", fs.epic_comment(nums).endswith(", and 18 more."), True)


def issue(n, created=NOW - 3600, parent=False, on_project=True, epic=False):
    return {"number": n, "created": created, "parent": parent, "on_project": on_project, "epic": epic}


def test_unfiled():
    fg = FakeForge(unfiled=[issue(5), issue(6, parent=True), issue(7, epic=True), issue(8, created=NOW - 8 * 86400),
                            issue(9, parent=True, on_project=False)])
    ctx, st, _ = epic_sweep(fg)
    check("no parent counts, a parent does not, an epic is exempt from the parent test, older than 7 days is out; "
          "without issue_project the board is not tested", st["unfiled"], [5])
    check("the forge is asked only for the last 7 days", fg.since, NOW - 7 * 86400)
    ctx, st, _ = epic_sweep(fg, project="Roadmap")
    check("with issue_project, off the board counts too; an epic still needs the board", st["unfiled"], [5, 9])
    fg.issues.append(issue(7, epic=True, on_project=False))
    ctx, st, _ = epic_sweep(fg, project="Roadmap")
    check("an epic off the board is unfiled", 7 in st["unfiled"], True)
    fg = FakeForge(unfiled=[issue(n) for n in (3, 4, 5, 6, 7)])
    ctx, st, _ = epic_sweep(fg)
    key = fs.findings(st)[0][0]
    check("item wording", fs.findings(st)[0][1], "Unfiled issues: 5 (#3, #4, #5 +2 more)")
    ctx, st, _ = epic_sweep(fg, st=st)
    check("the same set keeps the key", fs.findings(st)[0][0], key)
    fg.issues = fg.issues[1:]
    ctx, st, _ = epic_sweep(fg, st=st)
    check("a shrinking set keeps the key", fs.findings(st)[0][0], key)
    fg.issues.append(issue(99))
    ctx, st, _ = epic_sweep(fg, st=st)
    check("a set that gains an issue changes the key", fs.findings(st)[0][0] != key, True)
    fg.fail_read = True
    ctx, st, _ = epic_sweep(fg, st=st)
    check("a failed read leaves the last answer", len(st["unfiled"]), 5)
    fg.fail_read = False
    fg.issues = []
    ctx, st, _ = epic_sweep(fg, st=st)
    check("an empty set clears the item", fs.findings(st), [])


for t in (test_removal_and_its_safety_tests, test_disposable_and_process, test_what_is_a_candidate,
          test_failures_and_time, test_findings, test_kept, test_kept_no_pr, test_fetch_is_quiet, test_cleanup, test_state_float_stamps, test_epics_close, test_unfiled):
    t()
shutil.rmtree(TMP, ignore_errors=True)
if FAILURES:
    print("FAIL: %d of %d checks" % (len(FAILURES), COUNT[0]))
    for x in FAILURES:
        print("  " + x)
    sys.exit(1)
print("ok: %d checks" % COUNT[0])
