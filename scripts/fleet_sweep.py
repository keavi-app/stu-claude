#!/usr/bin/env python3
"""fleet_sweep: the fleet's hourly cleanup, deterministic and conservative.

The coordinator never calls it; `stu-fleet report` starts `stu-fleet sweep` as a detached child
when the last one finished more than 60 minutes ago, and reads what it left in
`<program>.sweep.json`. The design is docs/fleet-design.md, "The sweep".

  sweep(ctx, st) -> (st, summary lines)

What it does, in one pass:
  1. Removes a merged worktree a closed-out run of this program created (silent). A candidate is
     only a worktree path on a `PER UNIT:` line of a run's last handoff, inside the worktrees
     directory, and only when EVERY test passes, re-checked immediately before the removal:
       - the unit's PR is merged, its head repository is one of the worktree's own remotes, and
         the worktree's HEAD equals or is an ancestor of the PR's recorded head commit;
       - HEAD is a branch, and no rebase, merge, cherry-pick, revert or bisect is in progress;
       - nothing changed in the last 6 hours (the mtimes of the index and the HEAD log, read before
         any git command);
       - `status --porcelain --ignored` shows no tracked change, no untracked file, and no ignored
         path outside the disposable list;
       - no process has its working directory inside it, it is not `git worktree lock`ed, and it
         has no submodules.
     Removal is `git worktree remove` without --force. Never `prune`, never a branch deletion.
     Just before it, the worktree's own files and directories get `u+w` (read-only files, such as
     a Go module cache, otherwise fail it with "Permission denied"); that refusal gets one retry.
  2. Counts stuck PRs (open, not draft, no activity for 24 hours), the ledger inbox, and the
     worktrees it has kept for over 7 days.
  3. Below the program's disk floor, runs the project's cleanup command (once per 30 minutes).
  4. Counts each failure it hits; the same one on three sweeps in a row is reported.
  5. When the project sets `epic_label`: closes finished issue epics (every sub-issue closed, quiet
     for 6 hours, no `keep-open` label; a comment first, at most 10 a sweep) and counts open issues
     of the last 7 days that have no parent epic or are not on the project board (`issue_project`).

Everything here fails closed: a check that cannot run is a refusal to remove, never a pass.
Standard library only.
"""
import fcntl
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import time

IDLE_SECONDS = 6 * 3600
STUCK_SECONDS = 24 * 3600
KEPT_SECONDS = 7 * 86400
BUDGET_SECONDS = 120
CLEANUP_GAP = 30 * 60
CLEANUP_TIMEOUT = 600
LEDGER_STEP = 100
FAIL_STREAK = 3
EPIC_CLOSE_MAX = 10
UNFILED_SECONDS = 7 * 86400
CLOSED_SHOWN_SECONDS = 86400
INTERVAL_SECONDS = 3600
IN_PROGRESS = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
               "BISECT_LOG")
DEFAULT_DISPOSABLE = ("node_modules", "build", "dist", "target", ".gradle", "__pycache__",
                      ".pytest_cache", ".mypy_cache", ".ruff_cache", ".cache", ".next", ".turbo",
                      ".tox", "DerivedData", ".build", "coverage")


class ForgeError(Exception):
    """The forge could not answer; the message is a stable class like `auth` (no PR numbers)."""


def empty_state():
    return {"version": 1, "finished": 0, "stuck": [], "stuck_gen": 0, "ledger": 0, "ledger_bucket": 0,
            "ledger_gen": 0, "kept": {}, "kept_count": 0, "kept_gen": 0, "errors": {},
            "cleanup_last": 0, "epics_closed": [], "epics_closed_gen": 0, "unfiled": [],
            "unfiled_gen": 0, "half_closed": []}


def load_state(path):
    """The sidecar, or an empty one. An unreadable file is replaced: it holds only findings that
    the next sweep recomputes, so the worst case is one repeated report item."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            raise ValueError("shape")
    except (OSError, ValueError):
        return empty_state()
    out = empty_state()
    for k, v in out.items():
        num = isinstance(v, (int, float))  # stamps are saved as floats; a type match would drop them
        if k in doc and not isinstance(doc[k], bool) and (
                isinstance(doc[k], (int, float)) if num else isinstance(doc[k], type(v))):
            out[k] = doc[k]
    return out


def save_state(path, st):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(st, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


class SweepLock:
    """A non-blocking flock on <program>.sweep.lock; `held` is False when another sweep has it."""

    def __init__(self, path):
        self.path, self.fh, self.held = path, None, False

    def __enter__(self):
        self.fh = open(self.path, "a+")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.held = True
        except OSError:
            self.fh.close()
            self.fh = None
        return self

    def __exit__(self, *exc):
        if self.fh:
            self.fh.close()
        return False


def lock_free(path):
    """True when no sweep holds the lock (report uses this before starting one)."""
    with SweepLock(path) as lk:
        return lk.held


def due(st, now):
    return now - st.get("finished", 0) > INTERVAL_SECONDS


# ---- reading handoffs --------------------------------------------------------------------


def per_unit_rows(text):
    """-> [{"id", "path", "branch", "pr"}] from the `PER UNIT:` lines of a handoff
    (`id | premise verdict | worktree abs path | branch | PR | state | ...`)."""
    rows = []
    for ln in text.splitlines():
        m = re.match(r"^\s*(?:[-*]\s+)?PER UNIT:\s*(.*)$", ln)
        if not m:
            continue
        cells = [c.strip().strip("`").strip() for c in m.group(1).split("|")]
        if len(cells) < 5:
            continue
        rows.append({"id": cells[0], "path": cells[2], "branch": cells[3], "pr": cells[4]})
    return rows


def parse_pr(field):
    """-> (slug or None, number or None) from a PER UNIT PR cell. Only `#12`, a bare `12` or a PR URL
    count; anything else (prose, a branch name, `none`) is no PR."""
    field = field.strip()
    m = re.match(r"^https?://[^/\s]+/([\w.-]+/[\w.-]+)/pull/(\d+)/?$", field)
    if m:
        return m.group(1), m.group(2)
    m = re.match(r"^#?(\d+)$", field)
    return (None, m.group(1)) if m else (None, None)


# ---- git ---------------------------------------------------------------------------------


def _env():
    env = dict(os.environ)
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(k, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def git(args, cwd=None, timeout=60):
    """-> (rc, stdout, stderr); rc 127 when git cannot run or times out."""
    try:
        p = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True,
                           timeout=timeout, env=_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", str(e)
    return p.returncode, p.stdout, p.stderr


def slug_of(url):
    m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", url.strip())
    return m.group(1) if m else None


def remotes_of(wt):
    """-> [(remote name, owner/repo slug or None)] from the worktree's configuration."""
    rc, out, _ = git(["config", "--get-regexp", r"^remote\..*\.url$"], cwd=wt)
    got = []
    if rc == 0:
        for ln in out.splitlines():
            key, _, url = ln.partition(" ")
            name = key[len("remote."):-len(".url")]
            got.append((name, slug_of(url)))
    return got


def linked_git_dir(wt):
    """The git directory of a linked worktree, or None when `wt` is not one that git itself
    recorded (a `.git` file whose gitdir sits under <common>/worktrees/ and points back at it).
    Reads files only: no git command runs before the idle test."""
    dotgit = os.path.join(wt, ".git")
    if os.path.islink(dotgit) or not os.path.isfile(dotgit):
        return None
    try:
        with open(dotgit, encoding="utf-8") as f:
            first = f.readline().strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not first.startswith("gitdir:"):
        return None
    gd = first[len("gitdir:"):].strip()
    gd = os.path.normpath(gd if os.path.isabs(gd) else os.path.join(wt, gd))
    if os.path.basename(os.path.dirname(gd)) != "worktrees" or not os.path.isdir(gd):
        return None
    try:
        with open(os.path.join(gd, "gitdir"), encoding="utf-8") as f:
            back = f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None
    if os.path.realpath(back) != os.path.realpath(dotgit):
        return None
    return gd


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path != root and path.startswith(root.rstrip(os.sep) + os.sep)


def disposable_ignored(path, names):
    """Only a collapsed ignored directory (status prints it with a trailing `/`) whose own final
    name is listed. An ignored file, anywhere, is never disposable."""
    return path.endswith("/") and path.rstrip("/").split("/")[-1] in names


def read_status(wt, names):
    """-> (problems, why): problems is [] when the tree has no tracked change, no untracked file and
    no ignored path outside `names`; `why` is False when status could not be read (a refusal)."""
    rc, out, _ = git(["--no-optional-locks", "status", "--porcelain", "-z", "--untracked-files=all",
                      "--ignored=matching"], cwd=wt)
    if rc != 0:
        return ["cannot read status"], False
    problems, parts, i = [], out.split("\0"), 0
    while i < len(parts):
        ent = parts[i]
        i += 1
        if len(ent) < 4:
            continue
        code, path = ent[:2], ent[3:]
        if code[0] in "RC":
            i += 1  # the source path of a rename or copy
        if code == "!!":
            if not disposable_ignored(path, names):
                problems.append("ignored file %s" % path)
        elif code == "??":
            problems.append("untracked %s" % path)
        else:
            problems.append("changed %s" % path)
    return problems, True


# ---- one candidate -----------------------------------------------------------------------


def evaluate(ctx, row, fresh_lsof=False):
    """Run every removal test on one PER UNIT row. -> {"ok", "fail": set of tags, "why": [text],
    "pr_state"}. Tags: unsafe (not a worktree this sweep may touch), gone, idle, state, busy, pr,
    dirty, error. A tag set that is empty means removable."""
    ev = {"ok": False, "fail": set(), "why": [], "pr_state": None, "path": row["path"]}

    def bad(tag, why):
        ev["fail"].add(tag)
        ev["why"].append(why)

    wt = row["path"]
    if not os.path.isabs(wt):
        bad("unsafe", "path is not absolute")
        return ev
    if not os.path.lexists(wt):
        bad("gone", "no such path")
        return ev
    if not ctx.worktrees_dir or not inside(wt, ctx.worktrees_dir):
        bad("unsafe", "not inside the worktrees directory")
        return ev
    gd = linked_git_dir(wt)
    if gd is None:
        bad("unsafe", "not a linked git worktree")
        return ev
    # idle: file mtimes, before any git command touches the directory
    newest = 0
    for rel in ("index", os.path.join("logs", "HEAD")):
        try:
            newest = max(newest, os.stat(os.path.join(gd, rel)).st_mtime)
        except OSError:
            bad("idle", "cannot read %s" % rel)
    if newest and ctx.now - newest < IDLE_SECONDS:
        bad("idle", "changed within the last 6 hours")
    # state
    try:
        with open(os.path.join(gd, "HEAD"), encoding="utf-8") as f:
            head = f.read().strip()
    except (OSError, UnicodeDecodeError):
        head = ""
    if not head.startswith("ref: refs/heads/"):
        bad("state", "HEAD is detached or unreadable")
    elif not row["branch"] or head != "ref: refs/heads/" + row["branch"]:
        bad("state", "HEAD is not the branch on its PER UNIT line")
    for name in IN_PROGRESS:
        if os.path.exists(os.path.join(gd, name)):
            bad("state", "%s in progress" % name)
    # busy
    if os.path.exists(os.path.join(gd, "locked")):
        bad("busy", "worktree is locked")
    if os.path.exists(os.path.join(wt, ".gitmodules")):
        bad("busy", "has submodules")
    cwds, why = ctx.cwds(fresh_lsof)
    if cwds is None:
        bad("busy", why)
    else:
        real = os.path.realpath(wt)
        for c in cwds:
            if c == wt or c == real or c.startswith(real.rstrip(os.sep) + os.sep) or \
                    c.startswith(wt.rstrip(os.sep) + os.sep):
                bad("busy", "a process has its working directory inside it")
                break
    if ev["fail"]:
        return ev
    check_pr(ctx, wt, row, ev)
    problems, readable = read_status(wt, ctx.disposable)
    if problems:
        ev["fail"].add("dirty")
        ev["why"].append(problems[0] + (" (+%d more)" % (len(problems) - 1) if len(problems) > 1 else ""))
    ev["ok"] = not ev["fail"]
    return ev


def check_pr(ctx, wt, row, ev):
    """Test 1: the PR is merged, its head repository is the worktree's own remote, and HEAD is
    covered by the PR's recorded head commit."""
    def bad(tag, why):
        ev["fail"].add(tag)
        ev["why"].append(why)

    hint, num = parse_pr(row["pr"])
    if not num:
        ev["no_pr"] = True
        bad("pr", "no PR on its PER UNIT line")
        return
    remotes = remotes_of(wt)
    mine = {s.lower() for _, s in remotes if s}
    slugs = [hint] if hint else list(dict.fromkeys(s for _, s in remotes if s))
    info, used = None, None
    for s in slugs:
        try:
            info, used = ctx.pr_info(s, num), s
            break
        except ForgeError as e:
            ctx.error("forge: %s" % e)
    if info is None:
        bad("error", "forge could not answer")
        return
    ev["pr_state"] = info["state"]
    if info["state"] != "merged":
        bad("pr", "PR is %s" % info["state"])
        return
    if info["head_repo"].lower() not in mine:
        ev["no_pr"] = True
        bad("pr", "PR head repository is not one of the worktree's remotes")
        return
    rc, head, _ = git(["rev-parse", "HEAD"], cwd=wt)
    head = head.strip()
    if rc != 0 or not head:
        bad("pr", "cannot read HEAD")
        return
    sha = info["head_sha"]
    rc = 0 if head == sha else git(["merge-base", "--is-ancestor", head, sha], cwd=wt)[0]
    if rc not in (0, 1):  # the PR's head commit is not here yet: fetch the PR ref, then ask again
        for name, s in remotes:
            if s and s.lower() == used.lower():
                git(["-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet",
                     "--no-write-fetch-head", name, "refs/pull/%s/head" % num], cwd=wt, timeout=90)
        rc = git(["merge-base", "--is-ancestor", head, sha], cwd=wt)[0]
    if rc != 0:
        bad("pr", "HEAD is not covered by the PR's head commit" if rc == 1 else
            "cannot compare HEAD with the PR's head commit")


# ---- the pass ----------------------------------------------------------------------------


class Ctx:
    """What a sweep needs from outside. Tests build one with fakes.
      now: epoch seconds.            worktrees_dir: the only tree a removal may touch.
      runs: [{"slug", "state", "handoff": text or None, "readied": set of unit ids}].
      pr_info_fn(slug, number) -> {"state","draft","head_sha","head_repo","updated"} (epoch) or
        raises ForgeError.           lsof_fn() -> ([cwd paths], None) or (None, why).
      disposable: extra directory names.     ledger_dir: the inbox directory or None.
      ledger_count_fn() -> open ledger entries or None (unreadable); when set it replaces the
        inbox file count (ledger_backend: kata, where open entries are kata issues).
      floor: the program's disk floor in G or None.   free_fn() -> free G.
      cleanup_cmd: shell command or "".      cleanup_dir: its cwd (RUN_HOME: the main checkout is
        read-only while agents run, so the command must use absolute paths or find the project itself).   cleanup_timeout seconds.
      log(text): appends one line to the sweep log.
      epic_label: the label the project's epics carry ("" = no epic work, no forge call at all).
      issue_project: the project board new issues belong on ("" = no board test).   slug: the home repo.
      epics_fn() -> [{"number","updated","subs","closed","completed","last_closed","keep","hold",
        "sub_numbers"}] (epoch stamps; last_closed None when no sub-issue is closed; hold is "no",
        "reopened", "marked" or "unsure"; sub_numbers are ints, or "owner/repo#n" for another repo)
        or raises ForgeError.   epic_reread_fn(number) -> the same list for that one epic, read afresh
        ([] when it is no longer an open epic).
      unfiled_fn(since) -> [{"number","created","parent","on_project","epic"}] or raises ForgeError.
      epic_close_fn(number, body, reason) comments, then closes (reason "completed" or "not planned");
        raises ForgeError, whose message is `close-failed` when the comment is already posted."""

    def __init__(self, **kw):
        self.now = time.time()
        self.worktrees_dir = None
        self.runs = []
        self.pr_info_fn = None
        self.lsof_fn = None
        self.disposable = set(DEFAULT_DISPOSABLE)
        self.ledger_dir = None
        self.ledger_count_fn = None
        self.floor = None
        self.free_fn = None
        self.cleanup_cmd = ""
        self.cleanup_dir = None
        self.cleanup_timeout = CLEANUP_TIMEOUT
        self.log_fn = None
        self.epic_label = ""
        self.issue_project = ""
        self.slug = ""
        self.epics_fn = None
        self.unfiled_fn = None
        self.epic_close_fn = None
        self.epic_reread_fn = None
        self.budget = BUDGET_SECONDS
        extra = kw.pop("disposable", ())
        for k, v in kw.items():
            setattr(self, k, v)
        self.disposable |= set(extra)
        self.errors = []
        self._pr, self._cwds = {}, None
        self._start = time.monotonic()

    def log(self, text):
        if self.log_fn:
            self.log_fn(text)

    def error(self, text):
        if text not in self.errors:
            self.errors.append(text)

    def out_of_time(self):
        return time.monotonic() - self._start > self.budget

    def pr_info(self, slug, num):
        key = (slug, num)
        if key not in self._pr:
            try:
                self._pr[key] = self.pr_info_fn(slug, num)
            except ForgeError as e:
                self._pr[key] = e
        got = self._pr[key]
        if isinstance(got, ForgeError):
            raise got
        return got

    def cwds(self, fresh=False):
        if self._cwds is None or fresh:
            self._cwds = self.lsof_fn() if self.lsof_fn else (None, "lsof is not available")
            if self._cwds[0] is None:
                self.error("lsof: cannot list working directories")
        return self._cwds


def make_writable(root):
    """`chmod -R u+w root`: add owner write to `root` and every file and directory under it. A
    symlink is never followed or changed (nor a `root` that is one), and a file with more than one
    hard link is left alone, since its other names may lie outside the tree. Best effort: an
    entry it cannot change is left for the retried removal to report."""
    def fix(p):
        try:
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode) or st.st_mode & stat.S_IWUSR:
                return
            if not stat.S_ISDIR(st.st_mode) and st.st_nlink > 1:
                return
            os.chmod(p, stat.S_IMODE(st.st_mode) | stat.S_IWUSR)
        except OSError:
            pass
    if os.path.islink(root):
        return
    fix(root)
    for d, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            fix(os.path.join(d, name))


def remove_worktree(run_git, wt):
    """Make `wt` writable, then run `run_git(wt)` (a `git worktree remove` of `wt`, -> (rc, out,
    err)), and retry once, writable again, when git says "Permission denied". The chmod comes
    first because git unregisters the worktree before it deletes the files: after a failed
    removal the tree is no longer a worktree, so no retry could remove it. Only `wt` itself is
    changed; a read-only file inside (a Go module cache, for one) otherwise fails every cleanup."""
    if os.path.isdir(wt):
        make_writable(wt)
    rc, out, err = run_git(wt)
    if rc != 0 and "permission denied" in ((err or "") + (out or "")).lower() and os.path.isdir(wt):
        make_writable(wt)
        rc, out, err = run_git(wt)
    return rc, out, err


def remove(wt, gd):
    """`git worktree remove`, never forced. -> (ok, message)."""
    common = os.path.dirname(os.path.dirname(gd))
    rc, out, err = remove_worktree(lambda p: git(["--git-dir", common, "worktree", "remove", p]), wt)
    return rc == 0, (err or out).strip()[:200]


def disposable_names(raw):
    """The names a project's `cleanup_disposable` adds: bare names only (never a path, a glob or
    `.`/`..`), comma separated."""
    got = set()
    for n in (raw or "").split(","):
        n = n.strip()
        if n and n not in (".", "..") and not re.search(r"[/*?\[\]\\]", n):
            got.add(n)
    return got


def stuck_prs(ctx, rows_by_run):
    """-> sorted `repo#number` keys of PRs that are open, not draft, idle for over 24 hours (a PR
    already shown as Ready counts: open and idle is stuck); None when the time bound cut the pass
    short."""
    found = set()
    for run, rows in rows_by_run:
        for row in rows:
            if ctx.out_of_time():
                return None
            hint, num = parse_pr(row["pr"])
            if not num:
                continue
            slugs = [hint] if hint else []
            if not slugs and os.path.isabs(row["path"]) and os.path.isdir(row["path"]) and \
                    ctx.worktrees_dir and inside(row["path"], ctx.worktrees_dir):
                slugs = list(dict.fromkeys(s for _, s in remotes_of(row["path"]) if s))
            for s in slugs:
                try:
                    info = ctx.pr_info(s, num)
                except ForgeError as e:
                    ctx.error("forge: %s" % e)
                    continue
                if info["state"] == "open" and not info["draft"] and \
                        ctx.now - info["updated"] > STUCK_SECONDS:
                    found.add("%s#%d" % (s.lower(), int(num)))
                break
    return sorted(found, key=lambda k: (k.rpartition("#")[0], int(k.rpartition("#")[2])))


def run_cleanup(ctx, st):
    """Below the floor after the removals: the project's cleanup command, at most every 30 minutes,
    with a timeout, in its own process group so a timeout kills what it started."""
    if ctx.floor is None or not ctx.cleanup_cmd or ctx.free_fn is None:
        return
    try:
        free = ctx.free_fn()
    except Exception as e:  # a failed reading is reported, not fatal
        ctx.error("disk: cannot read free space")
        ctx.log("disk reading failed: %s" % e)
        return
    if free >= ctx.floor or ctx.now - st["cleanup_last"] < CLEANUP_GAP:
        return
    if not ctx.cleanup_dir or not os.path.isdir(ctx.cleanup_dir):
        ctx.log("cleanup command skipped: its directory %s does not exist" % ctx.cleanup_dir)
        return
    st["cleanup_last"] = ctx.now
    try:
        p = subprocess.Popen(ctx.cleanup_cmd, shell=True, cwd=ctx.cleanup_dir, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except OSError as e:
        ctx.error("cleanup command cannot run")
        ctx.log("cleanup command cannot run: %s" % e)
        return
    try:
        rc = p.wait(timeout=ctx.cleanup_timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.wait()
        ctx.error("cleanup command timed out")
        ctx.log("cleanup command timed out after %ds" % ctx.cleanup_timeout)
        return
    ctx.log("cleanup command exited %d (free was %.1fG, floor %sG)" % (rc, free, ctx.floor))
    if rc != 0:
        ctx.error("cleanup command failed")


EPIC_MARKER = "Closed by the fleet sweep:"  # every sweep comment starts with it; stu_forge reads it back


def sub_ref(r):
    return r if isinstance(r, str) else "#%d" % r


def epic_comment(refs, completed=None):
    refs = sorted(refs, key=lambda r: (1, 0, r) if isinstance(r, str) else (0, r, ""))
    shown = ", ".join(sub_ref(r) for r in refs[:20])
    if len(refs) > 20:
        shown += ", and %d more" % (len(refs) - 20)
    text = "%s all %d sub-issues are closed: %s." % (EPIC_MARKER, len(refs), shown)
    if completed is not None:
        text += (" Closing as completed." if completed else
                 " None of them was completed, so closing as not planned.")
    return text


def epic_closable(ctx, e):
    """True only when the epic has sub-issues, every one is closed, nothing moved on it or them for
    6 hours, it is not marked to stay open, nobody ever reopened it and the sweep never commented
    on it before (a person's reopen wins permanently)."""
    if e["keep"] or e["hold"] != "no" or e["subs"] <= 0 or e["closed"] != e["subs"]:
        return False
    if len(e["sub_numbers"]) != e["subs"]:
        return False
    newest = max(e["updated"], e["last_closed"] or 0)
    return ctx.now - newest >= IDLE_SECONDS


def close_epics(ctx, st):
    """Close finished epics, silently, at most EPIC_CLOSE_MAX a sweep. Each one is read again just
    before its comment and must still pass every test. A comment that fails means no close; either
    failure counts toward the failure streak. An open epic that already carries the sweep's comment
    is never commented on again and is reported (the close half-failed)."""
    if not ctx.epic_label or not ctx.slug or ctx.epics_fn is None or ctx.epic_close_fn is None:
        return []
    try:
        epics = ctx.epics_fn()
    except ForgeError as e:
        ctx.error("forge: %s" % e)
        return []
    closed, half = [], set()
    for e in epics:
        if e["hold"] == "marked":
            half.add(e["number"])
    for e in sorted(epics, key=lambda x: x["number"]):
        if len(closed) >= EPIC_CLOSE_MAX or ctx.out_of_time():
            break
        if not epic_closable(ctx, e):
            continue
        if ctx.epic_reread_fn is not None:
            try:
                fresh = ctx.epic_reread_fn(e["number"])
            except ForgeError as err:
                ctx.error("forge: epic read failed (%s)" % err)
                continue
            fresh = [x for x in fresh if x["number"] == e["number"]]
            if len(fresh) != 1 or not epic_closable(ctx, fresh[0]):
                ctx.log("epic #%d changed since it was listed; kept open" % e["number"])
                continue
            e = fresh[0]
        completed = e.get("completed", e["closed"]) > 0
        body = epic_comment(e["sub_numbers"], completed)
        try:
            ctx.epic_close_fn(e["number"], body, "completed" if completed else "not planned")
        except ForgeError as err:
            ctx.error("forge: epic close failed (%s)" % err)
            ctx.log("epic #%d not closed: %s" % (e["number"], err))
            if str(err) == "close-failed":
                half.add(e["number"])
            continue
        closed.append(e["number"])
        ctx.log("closed epic #%d (%d sub-issues, all closed, %s)" % (
            e["number"], e["subs"], "completed" if completed else "not planned"))
    st["half_closed"] = sorted(half)
    keep = [x for x in st["epics_closed"] if isinstance(x, list) and len(x) == 2 and
            ctx.now - x[1] <= CLOSED_SHOWN_SECONDS]
    if closed:
        st["epics_closed_gen"] += 1
    st["epics_closed"] = keep + [[n, ctx.now] for n in closed]
    return closed


def find_unfiled(ctx, st):
    """Open issues from the last 7 days with no parent epic (epics are exempt from that test) or, with
    an `issue_project`, not on that board. A failed read leaves the last answer alone."""
    if not ctx.epic_label or not ctx.slug or ctx.unfiled_fn is None:
        return
    try:
        issues = ctx.unfiled_fn(ctx.now - UNFILED_SECONDS)
    except ForgeError as e:
        ctx.error("forge: %s" % e)
        return
    found = set()
    for i in issues:
        if ctx.now - i["created"] > UNFILED_SECONDS:
            continue
        if (not i["parent"] and not i["epic"]) or (ctx.issue_project and not i["on_project"]):
            found.add(i["number"])
    found = sorted(found)
    if any(n not in st["unfiled"] for n in found):
        st["unfiled_gen"] += 1
    st["unfiled"] = found


def count_ledger(ctx):
    if ctx.ledger_count_fn is not None:
        return ctx.ledger_count_fn()
    if not ctx.ledger_dir:
        return None
    try:
        return sum(1 for n in os.listdir(ctx.ledger_dir)
                   if not n.startswith(".") and os.path.isfile(os.path.join(ctx.ledger_dir, n)))
    except OSError:
        return None


def sweep(ctx, st):
    """One pass. -> (new state, summary lines). Never raises for a per-candidate problem."""
    removed, skipped = [], 0
    rows_by_run = []
    for run in ctx.runs:
        rows = per_unit_rows(run["handoff"] or "")
        rows_by_run.append((run, rows))
    # 1. merged worktrees of closed-out runs
    kept_now, seen = {}, set()
    complete = True
    for run, rows in rows_by_run:
        if run["state"] != "done":
            continue
        for row in rows:
            if row["path"] in seen:
                continue
            seen.add(row["path"])
            if ctx.out_of_time():
                complete = False
                ctx.log("time bound reached; the rest waits for the next sweep")
                break
            ev = evaluate(ctx, row)
            if ev["fail"] == {"gone"}:
                continue
            if not ev["ok"]:
                skipped += 1
                ctx.log("skip %s: %s" % (row["path"], "; ".join(ev["why"])))
                f = ev["fail"]
                if f and f <= {"pr", "dirty"} and ev["pr_state"] != "open":
                    closed = ev["pr_state"] == "closed" and "dirty" not in f
                    kept_now[row["path"]] = "c" if ev.get("no_pr") else "b" if closed else "a"
                continue
            again = evaluate(ctx, row, fresh_lsof=True)  # everything again, right before removal
            if not again["ok"]:
                skipped += 1
                ctx.log("skip %s: %s (changed during the sweep)" % (row["path"], "; ".join(again["why"])))
                continue
            ok, msg = remove(row["path"], linked_git_dir(row["path"]))
            if ok:
                removed.append(row["path"])
                ctx.log("removed %s" % row["path"])
            else:
                ctx.error("git worktree remove refused")
                ctx.log("remove failed %s: %s" % (row["path"], msg))
        else:
            continue
        break
    kept = {} if complete else dict(st["kept"])  # a cut-short pass keeps what it did not reach
    for p, kind in kept_now.items():
        old = st["kept"].get(p)
        kept[p] = {"t": old["t"] if isinstance(old, dict) and "t" in old else ctx.now, "kind": kind}
    st["kept"] = kept
    n_kept = sum(1 for v in kept.values() if ctx.now - v["t"] > KEPT_SECONDS)
    if n_kept > st["kept_count"]:
        st["kept_gen"] += 1
    st["kept_count"] = n_kept
    # 2. stuck PRs
    stuck = stuck_prs(ctx, rows_by_run)
    if stuck is not None:
        if any(n not in st["stuck"] for n in stuck):
            st["stuck_gen"] += 1
        st["stuck"] = stuck
    # 3. the ledger inbox
    n = count_ledger(ctx)
    if n is not None:
        bucket = n // LEDGER_STEP
        if bucket > st["ledger_bucket"]:
            st["ledger_gen"] += 1
        st["ledger_bucket"], st["ledger"] = bucket, n
    # 4. disk
    run_cleanup(ctx, st)
    # 5. issue epics: close the finished ones, count the unfiled
    epics_closed = close_epics(ctx, st)
    find_unfiled(ctx, st)
    # 6. failures
    st["errors"] = {e: st["errors"].get(e, 0) + 1 for e in ctx.errors}
    st["finished"] = ctx.now
    lines = ["sweep: removed %d, skipped %d, kept %d, stuck PRs %d, ledger inbox %s, errors %d" % (
        len(removed), skipped, n_kept, len(st["stuck"]), "?" if n is None else n, len(ctx.errors))]
    if ctx.epic_label:
        lines[0] += ", epics closed %d, unfiled %d" % (len(epics_closed), len(st["unfiled"]))
    return st, lines


def findings(st):
    """-> [(key, text)] the report shows from a sweep state. Keys are stable while a finding stays
    true and change only when it should be said again."""
    out = []
    if st["stuck"]:
        nums = st["stuck"]
        repos = {x.rpartition("#")[0] for x in nums if isinstance(x, str)}

        def name(x):  # old states held bare numbers
            return "#%d" % x if isinstance(x, int) else (x if len(repos) > 1 else "#" + x.rpartition("#")[2])
        shown = ", ".join(name(x) for x in nums[:5])
        if len(nums) > 5:
            shown += ", and %d more" % (len(nums) - 5)
        out.append(("sweep-stuck:%d" % st["stuck_gen"], "Stuck PRs: %d (%s)" % (len(nums), shown)))
    if st["ledger"] >= LEDGER_STEP:
        out.append(("sweep-ledger:%d" % st["ledger_gen"], "Ledger inbox: %d entries" % st["ledger"]))
    if st["kept_count"]:
        old = [v for v in st["kept"].values() if st["finished"] - v["t"] > KEPT_SECONDS]
        a = sum(1 for v in old if v["kind"] == "a")
        b = sum(1 for v in old if v["kind"] == "b")
        c = sum(1 for v in old if v["kind"] == "c")
        out.append(("sweep-kept:%d" % st["kept_gen"],
                    "Worktrees kept: %d (%d with unpushed or uncommitted work, %d PR closed unmerged%s)" % (
                        st["kept_count"], a, b, ", %d with no merged PR of its own" % c if c else "")))
    recent = [x[0] for x in st["epics_closed"] if isinstance(x, list) and len(x) == 2 and
              st["finished"] - x[1] <= CLOSED_SHOWN_SECONDS]
    if recent:
        out.append(("sweep-epics:%d" % st["epics_closed_gen"],
                    "Epics closed: %s" % ", ".join("#%d" % n for n in sorted(recent))))
    if st["unfiled"]:
        nums = st["unfiled"]
        shown = ", ".join("#%d" % n for n in nums[:3])
        if len(nums) > 3:
            shown += " +%d more" % (len(nums) - 3)
        out.append(("sweep-unfiled:%d" % st["unfiled_gen"], "Unfiled issues: %d (%s)" % (len(nums), shown)))
    for n in st["half_closed"]:
        if isinstance(n, int):
            out.append(("sweep-halfclosed:%d" % n, "Epic #%d: commented but close failed" % n))
    bad = sorted(e for e, k in st["errors"].items() if k >= FAIL_STREAK)
    if bad:
        out.append(("sweep-failing:" + hashlib.sha1(bad[0].encode("utf-8")).hexdigest()[:8],
                    "Cleanup failing: %s" % bad[0]))
    return out
