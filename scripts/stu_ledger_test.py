#!/usr/bin/env python3
"""Tests for stu_ledger. A fake `kata` (a Python script holding its state in a JSON file)
stands in for the real one; HOME is a temp directory; nothing touches the network."""
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "stu_ledger.py")
CHECKS = 0
FAILED = []

FAKE_KATA = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    state_path = os.environ["FAKE_KATA_STATE"]
    st = json.load(open(state_path)) if os.path.exists(state_path) else {"issues": [], "calls": []}
    argv = sys.argv[1:]
    st["calls"].append({"argv": argv, "teammate": os.environ.get("KATA_TEAMMATE", "")})
    def out(obj, code=0):
        json.dump(st, open(state_path, "w"))
        print(json.dumps(obj))
        sys.exit(code)
    def err(kind, code, msg, exit_code, data=None):
        out({"error": {"kind": kind, "code": code, "message": msg, "exit_code": exit_code,
                       "data": data or {}}}, exit_code)
    if os.environ.get("FAKE_KATA_DOWN"):
        err("unavailable", "daemon_unavailable", "daemon unavailable", 7)
    if os.environ.get("FAKE_KATA_GARBAGE"):
        print(os.environ.get("FAKE_KATA_GARBAGE_OUT", "panic: something odd"))
        sys.exit(int(os.environ["FAKE_KATA_GARBAGE"]))
    cmd = argv[0]
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv else None
    def find(ref):
        for i in st["issues"]:
            if i["short_id"] == ref:
                return i
        err("not_found", "not_found", "no issue", 4)
    if cmd == "create":
        title = argv[1]
        body = sys.stdin.read()
        if title == "REFUSE":
            err("validation", "bad_title", "title refused", 3)
        same = [i for i in st["issues"] if i["title"] == title]
        if same and "--force-new" not in argv:
            err("conflict", "duplicate_candidates", "1 existing issue matches this title", 5,
                {"candidates": [{"short_id": same[0]["short_id"], "title": title,
                                 "qualified_id": opt("--project") + "#" + same[0]["short_id"]}]})
        i = {"short_id": "s%03d" % (len(st["issues"]) + 1), "title": title, "body": body,
             "status": "open", "labels": [opt("--label")],
             "metadata": dict(m.split("=", 1) for m in [opt("--meta")] if m),
             "created_at": "2026-01-01T00:00:00.000Z", "comments": []}
        st["issues"].append(i)
        out({"issue": i})
    if cmd == "list":
        out({"issues": [i for i in st["issues"] if i["status"] == "open"
                        and opt("--label") in i["labels"]]})
    if cmd == "search":
        words = [w for w in argv[1:argv.index("--label")]]
        hits = [i for i in st["issues"] if all(w.lower() in (i["title"] + i["body"]).lower()
                                               for w in words)]
        out({"results": [{"issue": i} for i in hits]})
    if cmd == "show":
        out({"issue": find(argv[1])})
    if cmd == "comment":
        find(argv[1])["comments"].append(sys.stdin.read())
        out({"ok": True})
    if cmd == "meta":
        find(argv[2])["metadata"][argv[3]] = argv[4]
        out({"ok": True})
    if cmd == "close":
        i = find(argv[1])
        i["status"] = "closed"
        i["close"] = argv[2:]
        out({"issue": i})
    err("usage", "unknown", "unknown command", 2)
''')


def check(name, got, want):
    global CHECKS
    CHECKS += 1
    if got != want:
        FAILED.append("%s: got %r, want %r" % (name, got, want))


class Env:
    def __init__(self, tmp):
        self.tmp = tmp
        self.inbox = os.path.join(tmp, "rh", "ledger-inbox")
        self.state = os.path.join(tmp, "kata-state.json")
        self.kata = os.path.join(tmp, "kata")
        with open(self.kata, "w") as fh:
            fh.write(FAKE_KATA)
        os.chmod(self.kata, 0o755)
        self.env = dict(os.environ, HOME=os.path.join(tmp, "home"), STU_KATA_BIN=self.kata,
                        FAKE_KATA_STATE=self.state)
        self.env.pop("STU_CONFIG", None)
        self.env.pop("KATA_TEAMMATE", None)

    def run(self, *args, stdin="", backend="kata", extra_env=None):
        flags = ["--backend", backend, "--inbox", self.inbox]
        if backend == "kata":
            flags += ["--kata-project", "proj"]
        env = dict(self.env, **(extra_env or {}))
        p = subprocess.run([sys.executable, LEDGER] + list(args) + flags, input=stdin,
                           capture_output=True, text=True, env=env, cwd=self.tmp)
        return p.returncode, p.stdout, p.stderr

    def state_json(self):
        return json.load(open(self.state)) if os.path.exists(self.state) else {"issues": [], "calls": []}

    def files(self):
        return sorted(os.listdir(self.inbox)) if os.path.isdir(self.inbox) else []


def test_files_backend():
    with tempfile.TemporaryDirectory() as tmp:
        e = Env(tmp)
        rc, out, err = e.run("add", "--title", "Sweep hangs on a stale mount", backend="files",
                             stdin="lsof blocks for minutes.\n")
        check("files add rc", rc, 0)
        names = e.files()
        check("files add writes one YYYY-MM-DD-HHMM-slug.md file",
              (len(names), bool(names) and bool(re.fullmatch(
                  r"\d{4}-\d{2}-\d{2}-\d{4}-sweep-hangs-on-a-stale-mount\.md", names[0]))), (1, True))
        check("files add prints the path", out.strip(), "LEDGER: " + os.path.join(e.inbox, names[0]))
        text = open(os.path.join(e.inbox, names[0])).read()
        check("files entry holds title and body", text, "**Sweep hangs on a stale mount**\n\nlsof blocks for minutes.\n")
        e.run("add", "--title", "Sweep hangs on a stale mount", backend="files", stdin="again")
        check("a same-minute same-title entry gets its own file", len(e.files()), 2)
        open(os.path.join(e.inbox, "README.md"), "w").write("how to write entries")
        check("files count ignores the README", e.run("count", backend="files")[1].strip(), "2")
        rc, out, _ = e.run("list", backend="files")
        check("files list shows titles", [l.split("\t")[3] for l in out.splitlines()],
              ["Sweep hangs on a stale mount"] * 2)
        rc, out, _ = e.run("search", "LSOF", "minutes", backend="files")
        check("files search matches every word, any case", len(out.splitlines()), 1)
        check("files never touches kata", os.path.exists(e.state), False)
        for cmd in (["drop", "x", "-m", "y" * 60], ["promote", "x", "--issue", "u"],
                    ["keep", "x", "-m", "y" * 40], ["note", "x"]):
            rc, _, err = e.run(*cmd, backend="files", stdin="body")
            check("files refuses %s" % cmd[0], (rc, "ledger_backend: kata" in err), (4, True))
        rc, _, _ = e.run("add", "--title", "empty body", backend="files", stdin="  \n")
        check("an empty body is a usage error", rc, 2)


def test_kata_add_and_review():
    with tempfile.TemporaryDirectory() as tmp:
        e = Env(tmp)
        rc, out, _ = e.run("add", "--title", "Sweep hangs", "--seat", "stu:orchestrator",
                           stdin="lsof blocks.")
        check("kata add", (rc, out.strip()), (0, "LEDGER: proj#s001"))
        call = e.state_json()["calls"][-1]
        check("kata add labels, keys and scopes the create",
              ("--label" in call["argv"] and "ledger" in call["argv"], "--idempotency-key" in call["argv"],
               call["argv"][-3:]), (True, True, ["--project", "proj", "--json"]))
        check("the seat becomes a valid kata teammate", call["teammate"], "stu-orchestrator")
        check("kata add writes no file", e.files(), [])
        rc, out, _ = e.run("add", "--title", "Sweep hangs", stdin="same thing again")
        check("a look-alike exits 5 and names it", (rc, out.strip()),
              (5, "LEDGER-DUPLICATE: proj#s001 Sweep hangs"))
        check("a look-alike records nothing", (len(e.state_json()["issues"]), e.files()), (1, []))
        rc, out, _ = e.run("add", "--title", "Sweep hangs", "--force-new", stdin="really new")
        check("--force-new creates anyway", (rc, out.strip()), (0, "LEDGER: proj#s002"))
        rc, out, _ = e.run("note", "proj#s001", stdin="also seen on the second mount")
        check("note comments on the entry", (rc, e.state_json()["issues"][0]["comments"]),
              (0, ["also seen on the second mount"]))
        check("kata count", e.run("count")[1].strip(), "2")
        rc, out, _ = e.run("keep", "proj#s001", "-m", "Still real on main; the owner rules next week.")
        rc, out, _ = e.run("keep", "proj#s001", "-m", "Still real on main; the owner rules next week.")
        check("keep counts the reviews an entry survived", out.strip(), "LEDGER: proj#s001 kept (2)")
        rc, out, _ = e.run("list", "--json")
        rows = json.loads(out)
        check("list shows kept counts", [(r["ref"], r["kept"]) for r in rows],
              [("proj#s001", 2), ("proj#s002", 0)])
        rc, _, err = e.run("drop", "proj#s002", "-m", "too short")
        check("drop needs a 60-character reason", rc, 2)
        rc, out, _ = e.run("drop", "proj#s002", "-m", "Dropped at review: a duplicate of s001 with nothing new in it at all.")
        i2 = e.state_json()["issues"][1]
        check("drop closes wontfix", (rc, i2["status"], i2["close"][0]), (0, "closed", "--wontfix"))
        rc, out, _ = e.run("promote", "proj#s001", "--issue", "https://forge.example/o/r/issues/9")
        i1 = e.state_json()["issues"][0]
        check("promote closes done with the issue as evidence",
              (rc, i1["close"][0], "external:https://forge.example/o/r/issues/9" in i1["close"]),
              (0, "--done", True))
        check("nothing open after review", e.run("count")[1].strip(), "0")
        rc, out, _ = e.run("search", "lsof")
        check("search finds closed entries too", out.split("\t")[:2], ["proj#s001", "closed"])


def test_kata_failures():
    with tempfile.TemporaryDirectory() as tmp:
        e = Env(tmp)
        rc, out, err = e.run("add", "--title", "Seen while down", stdin="body",
                             extra_env={"FAKE_KATA_DOWN": "1"})
        check("an unavailable daemon falls back to a file, the ref is the bare path",
              (rc, out.strip() == "LEDGER: " + os.path.join(e.inbox, (e.files() or [""])[0]),
               "kata unavailable" in err, len(e.files())), (0, True, True, 1))
        for code in ("0", "1"):
            rc, out, _ = e.run("add", "--title", "Ambiguous " + code, stdin="body",
                               extra_env={"FAKE_KATA_GARBAGE": code})
            check("an ambiguous kata answer (exit %s) fails and writes nothing" % code,
                  (rc, out, len(e.files())), (6, "", 1))
        rc, out, err = e.run("add", "--title", "Non-object", stdin="body",
                             extra_env={"FAKE_KATA_GARBAGE": "1", "FAKE_KATA_GARBAGE_OUT": "[]"})
        check("non-object JSON from kata is exit 6, not a traceback",
              (rc, "Traceback" in err, len(e.files())), (6, False, 1))
        rc, out, _ = e.run("add", "--title", "Seen with no kata", stdin="body",
                           extra_env={"STU_KATA_BIN": os.path.join(tmp, "missing")})
        check("a missing kata falls back to a file", (rc, len(e.files())), (0, 2))
        rc, out, err = e.run("add", "--title", "REFUSE", stdin="body")
        check("a kata refusal records nothing and fails", (rc, len(e.files()), "title refused" in err),
              (6, 2, True))
        e.run("add", "--title", "An open kata entry", stdin="body")
        check("count includes fallback files", e.run("count")[1].strip(), "3")
        rc, out, _ = e.run("count", extra_env={"FAKE_KATA_DOWN": "1"})
        check("count fails closed when kata is down", (rc, out), (6, ""))
        # Fallback files are reviewable in kata mode: drop, promote and keep take the path.
        rows = [l.split("\t")[0] for l in e.run("list")[1].splitlines()]
        paths = [r for r in rows if r.startswith("/")]
        check("list shows the fallback files as paths", len(paths), 2)
        rc, out, _ = e.run("drop", paths[0], "-m", "Dropped at review: written while kata was down and already fixed on main.")
        moved = os.path.join(e.inbox, "dropped", os.path.basename(paths[0]))
        check("drop moves a fallback file to dropped/ and keeps the reason",
              (rc, os.path.isfile(moved) and "already fixed on main" in open(moved).read()), (0, True))
        os.makedirs(os.path.join(e.inbox, "imported"), exist_ok=True)
        open(os.path.join(e.inbox, "imported", os.path.basename(paths[1])), "w").write("older")
        if os.geteuid() != 0:
            before = open(paths[1]).read()
            os.makedirs(os.path.join(e.inbox, "dropped"), exist_ok=True)
            os.chmod(os.path.join(e.inbox, "dropped"), 0o555)
            try:
                rc, out, err = e.run("drop", paths[1], "-m", "Dropped at review: the archive folder refuses writes in this test case.")
                check("an archive that cannot be written leaves the entry open and unmodified",
                      (rc, open(paths[1]).read() == before), (6, True))
            finally:
                os.chmod(os.path.join(e.inbox, "dropped"), 0o755)
            # A run interrupted after archiving: an identical copy exists and the original
            # is still open. The retry removes the original and writes no second copy.
            import datetime as _dt
            msg = "Dropped at review: interrupted after the archive copy was already written."
            open(os.path.join(e.inbox, "dropped", os.path.basename(paths[1])), "w").write(
                before.rstrip("\n") + "\n\n---\n%s Dropped at ledger review: %s\n"
                % ("2020-01-01", msg))  # written on an earlier day
            open(os.path.join(e.inbox, "dropped", ".stale.tmp"), "w").write("x")
            rc, out, err = e.run("drop", paths[1], "-m", msg)
            check("a retry after an interrupted archive finishes with one copy",
                  (rc, os.path.exists(paths[1]), sorted(n for n in os.listdir(os.path.join(e.inbox, "dropped"))
                                                         if os.path.basename(paths[1])[:-3] in n)),
                  (0, False, [os.path.basename(paths[1])]))
            open(paths[1], "w").write(before)  # restore the entry for the keep case below
            # An unreadable archive already there is never deleted, and the entry stays open.
            other = os.path.join(e.inbox, "dropped", os.path.basename(paths[1]))
            os.chmod(other, 0)
            try:
                rc, out, err = e.run("drop", paths[1], "-m", "Dropped at review: a second reason, while the first archive is unreadable.")
                check("an unreadable existing archive survives a new drop",
                      (os.path.lexists(other), rc), (True, 0))
            finally:
                os.chmod(other, 0o644)
            for n in os.listdir(os.path.join(e.inbox, "dropped")):
                if os.path.basename(paths[1])[:-3] + "-2" in n:
                    os.rename(os.path.join(e.inbox, "dropped", n), paths[1])  # back for keep
        outside = os.path.join(e.tmp, "outside.md")
        open(outside, "w").write("not ledger")
        link = os.path.join(e.inbox, "2026-01-01-0000-link.md")
        os.symlink(outside, link)
        rc, out, err = e.run("drop", link, "-m", "Dropped at review: a symlink must never be followed out of the inbox.")
        check("a symlinked entry is refused and nothing outside is touched",
              (rc, open(outside).read(), os.path.islink(link)), (6, "not ledger", True))
        os.remove(link)
        rc, out, _ = e.run("keep", paths[1], "-m", "Still real; recorded in kata so the next review counts it.")
        issue = e.state_json()["issues"][-1]
        check("keep records a fallback file in kata, kept once, and moves it",
              (rc, out.startswith("LEDGER: proj#"), issue["metadata"].get("ledger.kept"),
               os.path.isfile(os.path.join(e.inbox, "imported", os.path.basename(paths[1])[:-3] + "-2.md")),
               [r for r in [l.split("\t")[0] for l in e.run("list")[1].splitlines()] if r.startswith("/")]),
              (0, True, "1", True, []))
        if os.geteuid() != 0:
            os.chmod(e.inbox, 0)
            try:
                rc, out, err = e.run("count", backend="files")
                check("an unreadable inbox fails closed, never zero",
                      (rc, out, "cannot read the ledger inbox" in err), (6, "", True))
            finally:
                os.chmod(e.inbox, 0o755)
            parent = os.path.dirname(e.inbox)
            os.chmod(parent, 0)
            try:
                rc, out, err = e.run("count", backend="files")
                check("an inbox under an untraversable parent fails closed, never zero",
                      (rc, out), (6, ""))
            finally:
                os.chmod(parent, 0o755)


def test_config_resolution():
    with tempfile.TemporaryDirectory() as tmp:
        e = Env(tmp)
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, ".claude"))
        subprocess.run(["git", "init", "-q", repo], check=True)
        cfg = os.path.join(repo, ".claude", "stu.md")
        rh = os.path.join(tmp, "runhome")

        def run(*args, stdin=""):
            p = subprocess.run([sys.executable, LEDGER] + list(args), input=stdin,
                               capture_output=True, text=True, cwd=repo,
                               env=dict(e.env, STU_CONFIG=cfg))
            return p.returncode, p.stdout.strip(), p.stderr
        base = ("---\nowner: o\nproject: demo\nrun_home: %s\nslug: o/r\nremote: origin\nbase: main\n"
                "visibility: private\nmode: work\nmerge_mode: direct\nci: none\n" % rh)
        open(cfg, "w").write(base + "---\n")
        check("default backend is files", run("backend")[1], "files")
        other = os.path.join(tmp, "other-stu.md")
        open(other, "w").write(base + "ledger_backend: kata\n---\n")
        p = subprocess.run([sys.executable, LEDGER, "backend", "--config", other], capture_output=True,
                           text=True, cwd=repo, env={k: v for k, v in e.env.items() if k != "STU_CONFIG"})
        check("--config names the config with no STU_CONFIG prefix", (p.returncode, p.stdout.strip()), (0, "kata"))
        p = subprocess.run([sys.executable, LEDGER, "backend", "--config", other], capture_output=True,
                           text=True, cwd=repo, env=dict(e.env, STU_CONFIG=cfg))
        check("--config beats STU_CONFIG", p.stdout.strip(), "kata")
        rc, out, _ = run("add", "--title", "From config", stdin="body")
        check("files add lands in RUN_HOME/ledger-inbox",
              (rc, out.startswith("LEDGER: " + os.path.join(rh, "ledger-inbox"))), (0, True))
        open(cfg, "w").write(base + "ledger_backend: kata\n---\n")
        rc, out, _ = run("add", "--title", "Into kata", stdin="body")
        check("kata project defaults to the stu project", out, "LEDGER: demo#s001")
        open(cfg, "w").write(base + "ledger_backend: kata\nledger_kata_project: work-ledger\n---\n")
        rc, out, _ = run("add", "--title", "Into the named project", stdin="body")
        check("ledger_kata_project names the project", out, "LEDGER: work-ledger#s002")
        open(cfg, "w").write(base + "ledger_backend: notes\n---\n")
        check("a bad backend is a config error", run("backend")[0], 3)
        outside = os.path.join(tmp, "not-a-repo")
        os.makedirs(outside)
        p = subprocess.run([sys.executable, LEDGER, "add", "--title", "Lost?"], input="body",
                           capture_output=True, text=True, cwd=outside,
                           env={k: v for k, v in e.env.items() if k != "STU_CONFIG"})
        check("outside a repo with no --inbox it refuses, never guesses",
              (p.returncode, os.path.exists(os.path.join(e.env["HOME"], ".stu"))), (3, False))
        p = subprocess.run([sys.executable, LEDGER, "add", "--title", "Explicit inbox",
                            "--inbox", os.path.join(outside, "inbox")], input="body",
                           capture_output=True, text=True, cwd=outside,
                           env={k: v for k, v in e.env.items() if k != "STU_CONFIG"})
        check("outside a repo an explicit --inbox works for files",
              (p.returncode, len(os.listdir(os.path.join(outside, "inbox")))), (0, 1))
        bare = os.path.join(tmp, "bare-proj")
        subprocess.run(["git", "init", "-q", bare], check=True)
        p = subprocess.run([sys.executable, LEDGER, "add", "--title", "No config here"], input="body",
                           capture_output=True, text=True, cwd=bare,
                           env={k: v for k, v in e.env.items() if k != "STU_CONFIG"})
        check("a repo without stu config uses its derived RUN_HOME",
              (p.returncode, bool(re.match(re.escape("LEDGER: " + os.path.join(
                  e.env["HOME"], ".stu", "bare-proj")) + r"-[0-9a-f]+/ledger-inbox/", p.stdout))),
              (0, True))


if __name__ == "__main__":
    for t in (test_files_backend, test_kata_add_and_review, test_kata_failures, test_config_resolution):
        t()
    if FAILED:
        for f in FAILED:
            print("FAIL " + f)
        print("failed: %d of %d checks" % (len(FAILED), CHECKS))
        sys.exit(1)
    print("ok: %d checks" % CHECKS)
