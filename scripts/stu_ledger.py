#!/usr/bin/env python3
"""stu-ledger: record and review observation-ledger entries through one interface.

The ledger holds things an agent noticed while doing something else. Where entries live is
the config key `ledger_backend`:

  files (default)  one Markdown file per entry in RUN_HOME/ledger-inbox/, as stu has always
                   written them. Review merges survivors into RUN_HOME/ledger.md by hand.
  kata             EXPERIMENTAL. One issue per entry, labelled `ledger`, in the kata project
                   named by `ledger_kata_project` (default: the stu project name). Review closes
                   each entry (drop or promote) or marks it kept.

Usage:
  stu-ledger backend                       print files|kata
  stu-ledger add --title T [--key K] [--seat NAME] [--force-new]   body on stdin
      -> "LEDGER: <ref>"   (a file path, or project#short_id)
      kata finds a look-alike -> exit 5, one "LEDGER-DUPLICATE: <ref> <title>" line each;
      add a note to it instead (stu-ledger note), or re-run with --force-new.
      kata unreachable (not launchable, or its daemon-unavailable exit) -> the entry is written
      as a file, its path is the LEDGER ref, and stderr says why. Any other kata failure or
      ambiguous answer exits 6 and writes nothing, since kata may have recorded it.
  stu-ledger note REF                      body on stdin; kata only
  stu-ledger count                         open entries (kata: open issues + fallback files)
  stu-ledger list [--json]                 open entries: REF<TAB>DAYS<TAB>KEPT<TAB>TITLE
  stu-ledger search WORD...                open and closed entries containing every word
  stu-ledger drop REF --message M          kata only; M is at least 60 characters
  stu-ledger promote REF --issue URL [--message M]   kata only
  stu-ledger keep REF --message M          kata only; counts reviews survived (KEPT)

Every subcommand takes --config PATH (the stu config, as STU_CONFIG=PATH does), --repo (a family
row, as for stu-env) and --backend, --inbox and --kata-project to override the config (tests,
and callers such as stu-ci-wait that resolve RUN_HOME themselves). Outside a git repository, with no --inbox, it exits 3 rather than guess.

In kata mode, a fallback file (a path ref in `list`) is reviewed like any entry: `drop` and
`promote` move it to ledger-inbox/dropped/ or ledger-inbox/promoted/, and `keep` records it in
kata (printing the new ref) and moves the file to ledger-inbox/imported/.

Exit codes: 0 ok; 2 usage; 3 config error; 4 not supported by this backend; 5 look-alike
found; 6 backend error (nothing recorded). Python 3.9, standard library only.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKENDS = ("files", "kata")
LABEL = "ledger"
KEPT_KEY = "ledger.kept"
DROP_MIN = 60
DONE_MIN = 40
EXIT_USAGE, EXIT_CONFIG, EXIT_UNSUPPORTED, EXIT_DUPLICATE, EXIT_BACKEND = 2, 3, 4, 5, 6
KATA_UNAVAILABLE = 7  # kata's own exit code for "daemon unavailable"


class Fail(Exception):
    def __init__(self, code, msg):
        Exception.__init__(self, msg)
        self.code = code


def _ex(p):
    return os.path.expanduser(p) if p else p


def settings(args):
    """-> (backend, inbox_dir, kata_project) from flags, else config, else defaults."""
    cfg = {}
    if not (args.backend and args.inbox and (args.backend == "files" or args.kata_project)):
        sys.path.insert(0, HERE)
        import stu_env
        try:
            # A repo with no stu config still has a derived RUN_HOME (~/.stu/<project>).
            cfg = stu_env.resolve(require_config=False, repo=args.repo, forge_lookup=False)
        except stu_env.NotInRepo:
            if args.inbox and args.backend != "kata":
                cfg = {}  # an explicit inbox needs no repository for the files backend
            else:
                raise Fail(EXIT_CONFIG, "not inside a git repository, so no RUN_HOME resolves; "
                                        "run from the repo (or a worktree) or pass --inbox")
        except (stu_env.ConfigError, stu_env.UsageError) as e:
            raise Fail(EXIT_CONFIG, str(e))
    backend = (args.backend or cfg.get("LEDGER_BACKEND") or "files").strip().lower()
    if backend not in BACKENDS:
        raise Fail(EXIT_CONFIG, "ledger backend must be %s, not %r" % ("|".join(BACKENDS), backend))
    run_home = cfg.get("RUN_HOME") or os.path.join(_ex("~/.stu"), "unresolved")  # flags only
    inbox = _ex(args.inbox) or os.path.join(run_home, "ledger-inbox")
    project = (args.kata_project or cfg.get("LEDGER_KATA_PROJECT") or cfg.get("PROJECT") or "").strip()
    if backend == "kata" and not project:
        raise Fail(EXIT_CONFIG, "ledger_backend is kata but no kata project resolves; set "
                                "ledger_kata_project")
    return backend, inbox, project


# ---- files backend ---------------------------------------------------------------------------

def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return (s[:50].rstrip("-") or "entry")


def files_add(inbox, title, body, now=None):
    now = now or datetime.datetime.now()
    os.makedirs(inbox, exist_ok=True)
    stem = "%s-%s" % (now.strftime("%Y-%m-%d-%H%M"), slugify(title))
    path, n = os.path.join(inbox, stem + ".md"), 2
    while os.path.exists(path):
        path, n = os.path.join(inbox, "%s-%d.md" % (stem, n)), n + 1
    with open(path, "x") as fh:
        fh.write("**%s**\n\n%s\n" % (title.strip(), body.rstrip("\n")))
    return path


def files_entries(inbox):
    """Entry files in the inbox, oldest name first. A missing inbox is empty; one that exists
    but cannot be read raises, so a count is never a silent zero."""
    if not inbox:
        return []
    try:
        names = sorted(n for n in os.listdir(inbox) if n.endswith(".md") and not n.startswith(".")
                       and n.upper() != "README.MD" and os.path.isfile(os.path.join(inbox, n)))
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Fail(EXIT_BACKEND, "cannot read the ledger inbox %s: %s" % (inbox, e))
    return [os.path.join(inbox, n) for n in names]


def file_title(path):
    try:
        with open(path) as fh:
            for line in fh:
                t = re.sub(r"[*#`]", "", line).strip(" -\n")
                if t:
                    return t[:110]
    except OSError:
        pass
    return os.path.basename(path)


def age_days(epoch, now=None):
    now = now or datetime.datetime.now().timestamp()
    return max(0, int((now - epoch) // 86400))


# ---- kata backend ----------------------------------------------------------------------------

def kata_bin():
    return os.environ.get("STU_KATA_BIN") or "kata"


def teammate(seat):
    """A seat name as a kata teammate: 1-64 of [A-Za-z0-9._-], starting alphanumeric
    (`stu:orchestrator` -> `stu-orchestrator`)."""
    t = re.sub(r"[^A-Za-z0-9._-]+", "-", seat).lstrip("._-")[:64]
    return t or "stu"


def kata(project, argv, stdin=None, seat=None):
    """-> (exit_code, parsed_json_or_None). Raises Fail when kata cannot run at all."""
    env = dict(os.environ)
    if seat:
        env["KATA_TEAMMATE"] = teammate(seat)
    try:
        p = subprocess.run([kata_bin()] + argv + ["--project", project, "--json"], input=stdin,
                           capture_output=True, text=True, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise Fail(EXIT_BACKEND, "kata did not run: %s" % e)
    out = p.stdout.strip() or p.stderr.strip()
    try:
        data = json.loads(out) if out else None
    except ValueError:
        data = None
    return p.returncode, data


def kata_error(code, data):
    err = data.get("error") if isinstance(data, dict) else None
    msg = err.get("message") if isinstance(err, dict) else None
    return "kata exit %d: %s" % (code, msg or "no parseable answer")


def kata_ref(project, issue):
    return "%s#%s" % (project, issue.get("short_id"))


def kata_open(project):
    code, data = kata(project, ["list", "--label", LABEL, "--status", "open", "--limit", "10000"])
    if code != 0 or not isinstance(data, dict) or "issues" not in data:
        raise Fail(EXIT_BACKEND, kata_error(code, data))
    return data["issues"]


def parse_time(s):
    try:
        return datetime.datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def kept_of(issue):
    v = (issue.get("metadata") or {}).get(KEPT_KEY)
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def need_kata(backend, what):
    if backend != "kata":
        raise Fail(EXIT_UNSUPPORTED, "stu-ledger %s needs ledger_backend: kata; with files, "
                                     "follow the review steps in /stu:fix-campaign" % what)


def short(ref):
    return ref.rpartition("#")[2]


def file_ref(inbox, ref):
    """The path when ref is an entry file in the inbox (a kata-mode fallback), else None."""
    p = os.path.abspath(_ex(ref))
    if os.path.dirname(p) != os.path.abspath(inbox) or not os.path.lexists(p):
        return None
    if os.path.islink(p) or not os.path.isfile(p):
        raise Fail(EXIT_BACKEND, "%s is not a regular file; review it by hand" % p)
    return p


def move_file(path, sub):
    """Move an entry file into inbox/<sub>/, never overwriting: a name already there gets a
    -2, -3, ... suffix, so both files are kept."""
    dest = os.path.join(os.path.dirname(path), sub)
    os.makedirs(dest, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    target, n = os.path.join(dest, stem + ext), 2
    while os.path.exists(target):
        target, n = os.path.join(dest, "%s-%d%s" % (stem, n, ext)), n + 1
    os.rename(path, target)
    return target


def same_archive(target, head, tail):
    """True when target is an archived copy of this entry with this outcome, whatever date it
    was written on. An unreadable or non-regular file is never a match (and never touched)."""
    if os.path.islink(target) or not os.path.isfile(target):
        return False
    try:
        with open(target, errors="replace") as fh:
            got = fh.read()
    except OSError:
        return False
    return (got.startswith(head) and got.endswith(tail)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", got[len(head):len(got) - len(tail)]) is not None)


def archive(path, sub, line):
    """Move a reviewed fallback file into inbox/<sub>/ with the outcome appended, all or
    nothing: the new file is written in full first, and the original is removed only after
    it exists. Any failure leaves the original entry untouched, open and reviewable."""
    dest = os.path.join(os.path.dirname(path), sub)
    stem, ext = os.path.splitext(os.path.basename(path))
    tmp = created = None
    try:
        os.makedirs(dest, exist_ok=True)
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, errors="replace") as fh:
            text = fh.read()
        head = text.rstrip("\n") + "\n\n---\n"
        tail = " %s\n" % line
        body = head + datetime.date.today().isoformat() + tail
        target, n = os.path.join(dest, stem + ext), 2
        while os.path.lexists(target):
            if same_archive(target, head, tail):
                os.remove(path)  # an interrupted earlier run already archived it
                return target
            target, n = os.path.join(dest, "%s-%d%s" % (stem, n, ext)), n + 1
        fd, tmp = tempfile.mkstemp(prefix=".%s." % stem, suffix=".tmp", dir=dest)
        with os.fdopen(fd, "w") as fh:
            fh.write(body)
        os.rename(tmp, target)
        tmp, created = None, target
        os.remove(path)
    except OSError as e:
        # Remove only what this run wrote; an archive that was already there is never touched.
        for leftover in (tmp, created if os.path.exists(path) else None):
            if leftover:
                try:
                    os.remove(leftover)
                except OSError:
                    pass
        raise Fail(EXIT_BACKEND, "cannot archive %s (%s); the entry stays open" % (path, e))
    return target


def close(project, ref, argv):
    code, data = kata(project, ["close", short(ref)] + argv)
    if code != 0:
        raise Fail(EXIT_BACKEND, kata_error(code, data))


# ---- commands --------------------------------------------------------------------------------

def cmd_add(args, backend, inbox, project):
    body = sys.stdin.read()
    title = (args.title or "").strip()
    if not title or not body.strip():
        raise Fail(EXIT_USAGE, "add needs --title and a body on stdin")
    if backend == "files":
        print("LEDGER: %s" % files_add(inbox, title, body))
        return 0
    key = args.key or "stu-ledger-" + hashlib.sha256(
        (title + "\0" + body).encode("utf-8")).hexdigest()[:24]
    argv = ["create", title, "--label", LABEL, "--body-stdin", "--idempotency-key", key]
    if args.force_new:
        argv.append("--force-new")
    try:
        code, data = kata(project, argv, stdin=body, seat=args.seat)
    except Fail as e:
        code, data, why = None, None, str(e)
    if code == 0 and isinstance(data, dict) and isinstance(data.get("issue"), dict) \
            and data["issue"].get("short_id"):
        print("LEDGER: %s" % kata_ref(project, data["issue"]))
        return 0
    err = data.get("error") if isinstance(data, dict) else None
    err = err if isinstance(err, dict) else {}
    if code == EXIT_DUPLICATE and err.get("code") == "duplicate_candidates":
        for c in (err.get("data") or {}).get("candidates") or []:
            print("LEDGER-DUPLICATE: %s %s" % (c.get("qualified_id") or c.get("short_id"),
                                               c.get("title", "")))
        return EXIT_DUPLICATE
    if code is not None:
        why = kata_error(code, data)
        if code != KATA_UNAVAILABLE:
            # kata ran and refused, or answered ambiguously: it may have recorded the entry,
            # so a fallback file could duplicate it. Nothing more is written.
            raise Fail(EXIT_BACKEND, why)
    path = files_add(inbox, title, body)
    sys.stderr.write("stu-ledger: kata unavailable, entry written as a file (%s)\n" % why)
    print("LEDGER: %s" % path)
    return 0


def cmd_note(args, backend, inbox, project):
    need_kata(backend, "note")
    body = sys.stdin.read()
    if not body.strip():
        raise Fail(EXIT_USAGE, "note needs a body on stdin")
    code, data = kata(project, ["comment", short(args.ref), "--body-stdin"], stdin=body,
                      seat=args.seat)
    if code != 0:
        raise Fail(EXIT_BACKEND, kata_error(code, data))
    print("LEDGER: %s" % args.ref)
    return 0


def open_entries(backend, inbox, project):
    """-> [(ref, age_days, kept, title)] oldest first."""
    rows = [(p, age_days(os.path.getmtime(p)), 0, file_title(p)) for p in files_entries(inbox)]
    if backend == "kata":
        for i in kata_open(project):
            t = parse_time(i.get("created_at"))
            rows.append((kata_ref(project, i), age_days(t) if t else -1, kept_of(i),
                         i.get("title", "")))
    return sorted(rows, key=lambda r: -r[1])


def cmd_count(args, backend, inbox, project):
    print(len(open_entries(backend, inbox, project)))
    return 0


def cmd_list(args, backend, inbox, project):
    rows = open_entries(backend, inbox, project)
    if args.json:
        print(json.dumps([{"ref": r, "days": d, "kept": k, "title": t} for r, d, k, t in rows]))
    else:
        for r, d, k, t in rows:
            print("%s\t%d\t%d\t%s" % (r, d, k, t))
    return 0


def cmd_search(args, backend, inbox, project):
    words = [w.lower() for w in args.words if w.strip()]
    if not words:
        raise Fail(EXIT_USAGE, "search needs at least one word")
    for p in files_entries(inbox):
        try:
            text = open(p, errors="replace").read().lower()
        except OSError:
            continue
        if all(w in text for w in words):
            print("%s\t%s" % (p, file_title(p)))
    if backend == "kata":
        code, data = kata(project, ["search"] + args.words + ["--label", LABEL, "--limit", "50"])
        if code != 0 or not isinstance(data, dict):
            raise Fail(EXIT_BACKEND, kata_error(code, data))
        for hit in data.get("results") or data.get("issues") or []:
            i = hit.get("issue", hit)
            print("%s\t%s\t%s" % (kata_ref(project, i), i.get("status", ""), i.get("title", "")))
    return 0


def cmd_drop(args, backend, inbox, project):
    need_kata(backend, "drop")
    if len(args.message.strip()) < DROP_MIN:
        raise Fail(EXIT_USAGE, "drop --message needs at least %d characters: say why" % DROP_MIN)
    path = file_ref(inbox, args.ref)
    if path:
        archive(path, "dropped", "Dropped at ledger review: " + args.message)
    else:
        close(project, args.ref, ["--wontfix", "-m", args.message])
    print("LEDGER: %s dropped" % args.ref)
    return 0


def cmd_promote(args, backend, inbox, project):
    need_kata(backend, "promote")
    msg = args.message or "Promoted by the owner at ledger review to %s." % args.issue
    if len(msg.strip()) < DONE_MIN:
        raise Fail(EXIT_USAGE, "promote --message needs at least %d characters" % DONE_MIN)
    path = file_ref(inbox, args.ref)
    if path:
        archive(path, "promoted", "Promoted to %s: %s" % (args.issue, msg))
    else:
        close(project, args.ref, ["--done", "-m", msg, "--evidence", "external:" + args.issue])
    print("LEDGER: %s promoted to %s" % (args.ref, args.issue))
    return 0


def cmd_keep(args, backend, inbox, project):
    need_kata(backend, "keep")
    if len(args.message.strip()) < DONE_MIN:
        raise Fail(EXIT_USAGE, "keep --message needs at least %d characters: say why it stays"
                   % DONE_MIN)
    path = file_ref(inbox, args.ref)
    if path:
        return keep_file(path, project, args.message)
    code, data = kata(project, ["show", short(args.ref)])
    if code != 0 or not isinstance(data, dict) or not data.get("issue"):
        raise Fail(EXIT_BACKEND, kata_error(code, data))
    n = kept_of(data["issue"]) + 1
    for argv, stdin in ((["meta", "set", short(args.ref), KEPT_KEY, str(n)], None),
                        (["comment", short(args.ref), "--body-stdin"],
                         "Kept at ledger review (%d): %s" % (n, args.message))):
        code, data = kata(project, argv, stdin=stdin)
        if code != 0:
            raise Fail(EXIT_BACKEND, kata_error(code, data))
    print("LEDGER: %s kept (%d)" % (args.ref, n))
    return 0


def keep_file(path, project, message):
    """A kept fallback file becomes a kata entry (kept once) and the file moves to imported/."""
    text = open(path, errors="replace").read()
    name = os.path.basename(path)
    code, data = kata(project, ["create", file_title(path), "--label", LABEL, "--body-stdin",
                                "--force-new", "--idempotency-key", "stu-ledger-file-" + name,
                                "--meta", "%s=1" % KEPT_KEY], stdin=text)
    if code != 0 or not isinstance(data, dict) or not isinstance(data.get("issue"), dict):
        raise Fail(EXIT_BACKEND, kata_error(code, data))
    ref = kata_ref(project, data["issue"])
    code, data = kata(project, ["comment", short(ref), "--body-stdin"],
                      stdin="Kept at ledger review (1): %s" % message)
    if code != 0:
        raise Fail(EXIT_BACKEND, kata_error(code, data))
    move_file(path, "imported")
    print("LEDGER: %s kept (1), from %s" % (ref, name))
    return 0


def cmd_backend(args, backend, inbox, project):
    print(backend)
    return 0


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Fail(EXIT_USAGE, message)


def parser():
    p = _Parser(prog="stu-ledger")
    common = _Parser(add_help=False)
    common.add_argument("--repo")
    common.add_argument("--config")
    common.add_argument("--backend", choices=BACKENDS)
    common.add_argument("--inbox")
    common.add_argument("--kata-project")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    s = sub.add_parser("backend", parents=[common])
    s.set_defaults(fn=cmd_backend)
    s = sub.add_parser("add", parents=[common])
    s.add_argument("--title", required=True)
    s.add_argument("--key")
    s.add_argument("--seat")
    s.add_argument("--force-new", action="store_true")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("note", parents=[common])
    s.add_argument("ref")
    s.add_argument("--seat")
    s.set_defaults(fn=cmd_note)
    s = sub.add_parser("count", parents=[common])
    s.set_defaults(fn=cmd_count)
    s = sub.add_parser("list", parents=[common])
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("search", parents=[common])
    s.add_argument("words", nargs="+")
    s.set_defaults(fn=cmd_search)
    s = sub.add_parser("drop", parents=[common])
    s.add_argument("ref")
    s.add_argument("--message", "-m", required=True)
    s.set_defaults(fn=cmd_drop)
    s = sub.add_parser("promote", parents=[common])
    s.add_argument("ref")
    s.add_argument("--issue", required=True)
    s.add_argument("--message", "-m")
    s.set_defaults(fn=cmd_promote)
    s = sub.add_parser("keep", parents=[common])
    s.add_argument("ref")
    s.add_argument("--message", "-m", required=True)
    s.set_defaults(fn=cmd_keep)
    return p


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        if args.config is not None:
            if not args.config:
                raise Fail(EXIT_USAGE, "--config needs a config file path")
            # the flag form of a STU_CONFIG=PATH prefix, which permission hooks often refuse
            os.environ["STU_CONFIG"] = os.path.abspath(os.path.expanduser(args.config))
        backend, inbox, project = settings(args)
        return args.fn(args, backend, inbox, project)
    except Fail as e:
        sys.stderr.write("stu-ledger: %s\n" % e)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
