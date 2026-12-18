#!/usr/bin/env python3
"""Regression suite for seat_log.py (the seat-model record and its stu-seats report).

Decisions pinned: the script's table equals the run skill's routing table and the agents'
frontmatter; a model is judged by family; a missing line is a record, never a refusal, except for one orchestrator resume (test_refusal); the hook
exits 0, writes no stdout and nothing to the log when it cannot find RUN_HOME, for a non-stu type, or on
garbage input; only the first 200 characters of the opening line are logged; the report prints
NO LOG (exit 1) for a missing, empty or fully filtered log, never a zero-count pass.

Run: python3 scripts/seat_log_test.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(HERE, "seat_log.py")
sys.path.insert(0, HERE)
import seat_log  # noqa: E402

FAILURES = []
COUNT = [0]


def check(name, got, want):
    COUNT[0] += 1
    if got != want:
        FAILURES.append("%s: got %r, want %r" % (name, got, want))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def test_table_matches_skill_and_agents():
    rows = {}
    for line in read("skills/run/SKILL.md").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or not line.startswith("|"):
            continue
        for seat in re.findall(r"`stu:([a-z-]+)`", cells[1]):
            if "orchestrator" == seat:
                key = "orchestrator@2+" if "cycle 2+" in cells[0] else "orchestrator@1"
            else:
                key = seat
            rows[key] = cells[2]
    want = {k: v for k, v in rows.items()}
    check("skill table has every seat", sorted(want), sorted(
        ["scout", "verifier", "implementer", "reviewer", "merge-gate", "orchestrator@1",
         "orchestrator@2+", "settler", "groomer", "designer"]))
    for seat, model in want.items():
        if seat.startswith("orchestrator@"):
            continue
        row = seat_log.TABLE[seat]
        if row == "judgment":
            check("%s row reads judgment-model" % seat, "judgment-model" in model, True)
        else:
            check("%s table model" % seat, model, row)
    check("orchestrator cycle 1", want["orchestrator@1"], seat_log.ORCHESTRATOR_CYCLE1)
    check("orchestrator cycle 2+", want["orchestrator@2+"], seat_log.ORCHESTRATOR_CYCLE2)
    check("script has no seat the skill lacks", sorted(seat_log.TABLE),
          sorted([k for k in want if "@" not in k] + ["orchestrator"]))
    for seat, model in seat_log.FRONTMATTER.items():
        m = re.search(r"^model:\s*(\S+)", read("agents/%s.md" % seat), re.M)
        check("%s frontmatter model" % seat, m and m.group(1), model)


def test_brief_markers_are_in_the_brief_format():
    fmt = read("skills/run/brief-format.md").splitlines()
    for m in seat_log.BRIEF_MARKERS:
        check("brief-format has heading %r" % m, m in [l.rstrip() for l in fmt], True)


def test_run_skill_dispatch_carries_handoff_line():
    skill = read("skills/run/SKILL.md")
    check("run skill requires a HANDOFF: <path> line on cycle 2+ dispatches",
          "`HANDOFF: <absolute path>`" in skill, True)


def test_family_and_line_kind():
    check("alias", seat_log.family("opus"), "opus")
    check("pinned id", seat_log.family("claude-sonnet-4-5-20250929"), "sonnet")
    check("one-million alias", seat_log.family("Opus[1m]"), "opus")
    check("escalation", seat_log.line_kind("ESCALATION: condition 2 \u2014 auth\nrest")[0], "escalation")
    check("owner after blank lines", seat_log.line_kind("\n\n  OWNER: \"use opus\"")[0], "owner")
    check("deep-pass", seat_log.line_kind("DEEP-PASS: whole branch")[0], "deep-pass")
    check("a non-header first line ends the scan", seat_log.line_kind("hello\nOWNER: x")[0], "none")
    hdr = "SUPERVISED: /stu:run cycle 2 \u2014 premise HOLDS: as stated\nSTU-NONCE: n1\nHANDOFF: /x/h.md\n"
    check("reason line after dispatch headers", seat_log.line_kind(hdr + "ESCALATION: condition 1 \u2014 x\nbody"),
          ("escalation", "ESCALATION: condition 1 \u2014 x"))
    check("headers only is none", seat_log.line_kind(hdr), ("none", ""))
    check("cycle 2+ SUPERVISED line alone is unknown", seat_log.cycle_of(hdr.split("\n")[0] + "\n"), "unknown")
    check("SUPERVISED cycle 1 no handoff", seat_log.cycle_of("SUPERVISED: /stu:run cycle 1 \u2014 premise NONE: as stated\n"), "1")
    check("empty prompt", seat_log.line_kind(""), ("none", ""))
    long = "OWNER: " + "x" * 500
    check("first 200 chars only", len(seat_log.line_kind(long)[1]), 200)


def judge(seat, model, prompt="", judgment="", deep=""):
    r = seat_log.classify(seat, model, prompt, judgment, deep)
    return r["on_table"], r["line_kind"]


def test_classify():
    check("scout on", judge("scout", "haiku"), ("on", "none"))
    check("scout omitted is frontmatter haiku", judge("scout", ""), ("on", "none"))
    check("implementer opus no line is off", judge("implementer", "opus"), ("off", "none"))
    check("implementer opus with owner line", judge("implementer", "opus", "OWNER: \"opus\""),
          ("off", "owner"))
    check("pinned id matches family", judge("reviewer", "claude-sonnet-4-5"), ("on", "none"))
    check("cycle 1 opus on", judge("orchestrator", "opus", "HANDOFF: NONE\n"), ("on", "none"))
    check("cycle 1 sonnet off", judge("orchestrator", "sonnet", "HANDOFF: NONE\n"), ("off", "none"))
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "handoffs"))
        h = os.path.join(d, "handoffs", "h.md")
        check("cycle 2+ no briefs dir is unknown", judge("orchestrator", "opus", "HANDOFF: %s\n" % h),
              ("unknown", "none"))
        os.makedirs(os.path.join(d, "briefs"))
        open(os.path.join(d, "briefs", ".DS_Store"), "w").close()
        check("cycle 2+ no brief, opus on", judge("orchestrator", "opus", "HANDOFF: %s\n" % h),
              ("on", "none"))
        check("cycle 2+ no brief, sonnet off", judge("orchestrator", "sonnet", "HANDOFF: %s\n" % h),
              ("off", "none"))
        open(os.path.join(d, "briefs", "7-brief.md"), "w").close()
        check("cycle 2+ empty brief file is not groomed",
              judge("orchestrator", "opus", "HANDOFF: %s\n" % h), ("on", "none"))
        with open(os.path.join(d, "briefs", "7-brief.md"), "w") as fh:
            fh.write("# Brief\n## What to do\n")
        check("cycle 2+ partial brief is not groomed",
              judge("orchestrator", "opus", "HANDOFF: %s\n" % h), ("on", "none"))
        with open(os.path.join(d, "briefs", "7-brief.md"), "w") as fh:
            fh.write("# Brief\n## What to do\nx\n## Verification bar\ny\n")
        check("cycle 2+ groomed, sonnet on", judge("orchestrator", "sonnet", "HANDOFF: %s\n" % h),
              ("on", "none"))
        check("cycle 2+ groomed, opus off", judge("orchestrator", "opus", "HANDOFF: %s\n" % h),
              ("off", "none"))
        check("cycle 2+ groomed, omitted (opus) off", judge("orchestrator", "", "HANDOFF: %s\n" % h),
              ("off", "none"))
    check("cycle 2+ unreadable run dir unknown",
          judge("orchestrator", "sonnet", "HANDOFF: /nonexistent/x/handoffs/h.md\n"),
          ("unknown", "none"))
    check("no HANDOFF line unknown", judge("orchestrator", "opus", "go"), ("unknown", "none"))
    check("judgment default opus", judge("settler", "opus"), ("on", "none"))
    check("judgment configured sonnet, opus requested", judge("groomer", "opus", "", "sonnet"),
          ("off", "none"))
    check("judgment configured pinned", judge("designer", "opus", "", "claude-opus-4-1"),
          ("on", "none"))
    check("deep-pass id matches", judge("groomer", "claude-fable-1", "DEEP-PASS: big", "opus",
                                         "claude-fable-1"), ("on", "deep-pass"))
    check("deep-pass off family", judge("groomer", "sonnet", "DEEP-PASS: big", "opus",
                                         "claude-fable-1"), ("off", "deep-pass"))
    check("deep-pass sibling id is off", judge("groomer", "claude-fable-2", "DEEP-PASS: big", "opus",
                                                "claude-fable-1"), ("off", "deep-pass"))
    check("deep-pass with no configured id compares family", judge("groomer", "opus",
          "DEEP-PASS: big", "opus", ""), ("on", "deep-pass"))
    check("supervisor has no row", judge("supervisor", "opus"), ("n/a", "none"))
    check("first_model skips prose", seat_log.first_model("As of today: `claude-fable-1`.", True),
          "claude-fable-1")
    check("first_model empty", seat_log.first_model("", False), "")


def make_world(d, configured=True):
    repo = os.path.join(d, "repo")
    home = os.path.join(d, "home")
    subprocess.run(["git", "init", "-q", repo], check=True)
    cfg = os.path.join(d, "stu.md")
    if configured:
        with open(cfg, "w") as fh:
            fh.write("---\nrun_home: %s\ngithub_repo: acme/app\n---\n\n## judgment-model\nsonnet\n"
                     % home)
    env = dict(os.environ, STU_CONFIG=cfg, HOME=os.path.join(d, "fakehome"))
    env.pop("SEAT_LOG_FILE", None)
    return repo, home, env


def hook(repo, env, payload, raw=None):
    p = subprocess.run([sys.executable, SCRIPT], cwd=repo, env=env, capture_output=True, text=True,
                       input=raw if raw is not None else json.dumps(payload))
    return p


def agent(session, st, model=None, prompt="", cwd=None):
    ti = {"subagent_type": st, "prompt": prompt, "description": "d"}
    if model:
        ti["model"] = model
    return {"session_id": session, "tool_name": "Agent", "tool_input": ti, "cwd": cwd}


def test_hook():
    with tempfile.TemporaryDirectory() as d:
        repo, home, env = make_world(d)
        log = os.path.join(home, "runs", "seats.jsonl")
        secret = "SECRETBODY" * 40
        p = hook(repo, env, agent("s1", "stu:implementer", "opus",
                                  "OWNER: \"opus please\"\n" + secret, repo))
        check("exit 0", p.returncode, 0)
        check("an implementer is never denied: no stdout", p.stdout, "")
        rows = [json.loads(l) for l in open(log)]
        check("one row", len(rows), 1)
        r = rows[0]
        check("fields", (r["session"], r["type"], r["model"], r["table"], r["on_table"],
                         r["line_kind"], r["line"]),
              ("s1", "stu:implementer", "opus", "sonnet", "off", "owner", 'OWNER: "opus please"'))
        check("prompt body never logged", secret in open(log).read(), False)
        check("timestamp is UTC ISO", bool(re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", r["ts"])), True)
        hook(repo, env, agent("s1", "stu:scout", None, "find x", repo))
        rows = [json.loads(l) for l in open(log)]
        check("omitted model is default, on table", (rows[1]["model"], rows[1]["on_table"]),
              ("default", "on"))
        hook(repo, env, agent("s1", "stu:settler", "opus", "MODE: draft", repo))
        rows = [json.loads(l) for l in open(log)]
        check("judgment-model read from config (sonnet): opus is off", rows[2]["on_table"], "off")
        check("table names the configured model", rows[2]["table"], "sonnet")
        n = len(rows)
        hook(repo, env, agent("s1", "general-purpose", "opus", "x", repo))
        hook(repo, env, agent("s1", "claude", "opus", "x", repo))
        p = hook(repo, env, {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": repo})
        check("non-stu and non-Agent write nothing", len(open(log).readlines()), n)
        for raw in ("not json", "", "[]", "null"):
            p = hook(repo, env, None, raw=raw)
            check("garbage input %r exits 0 silently" % raw, (p.returncode, p.stdout), (0, ""))
        check("garbage wrote nothing", len(open(log).readlines()), n)
    with tempfile.TemporaryDirectory() as d:
        repo, home, env = make_world(d, configured=False)
        p = hook(repo, env, agent("s1", "stu:implementer", "opus", "x", repo))
        check("no RUN_HOME: exit 0", (p.returncode, p.stdout), (0, ""))
        check("no RUN_HOME: nothing written", os.path.exists(home), False)


def make_run_dir(d, groomed=True, briefs=True):
    run = os.path.join(d, "run")
    os.makedirs(os.path.join(run, "handoffs"))
    if briefs:
        os.makedirs(os.path.join(run, "briefs"))
        if groomed:
            with open(os.path.join(run, "briefs", "1-brief.md"), "w") as fh:
                fh.write("# b\n## What to do\nx\n## Verification bar\ny\n")
    return os.path.join(run, "handoffs", "h.md")


def test_refusal():
    with tempfile.TemporaryDirectory() as d:
        repo, home, env = make_world(d)
        log = os.path.join(home, "runs", "seats.jsonl")
        handoff = make_run_dir(d)

        def go(model, prompt, st="stu:orchestrator"):
            p = hook(repo, env, agent("s1", st, model, prompt, repo))
            last = json.loads(open(log).readlines()[-1])
            return p, last

        resume = "HANDOFF: %s\n" % handoff
        p, r = go("opus", resume + "run it")
        out = json.loads(p.stdout)["hookSpecificOutput"]
        check("refused: exit 0", p.returncode, 0)
        check("refused: deny decision", (out["hookEventName"], out["permissionDecision"]),
              ("PreToolUse", "deny"))
        check("refusal tells the dispatcher both ways out",
              ('"sonnet"' in out["permissionDecisionReason"],
               "ESCALATION:" in out["permissionDecisionReason"],
               "OWNER:" in out["permissionDecisionReason"]), (True, True, True))
        check("refused row is logged and marked", (r["refused"], r["on_table"]), (True, "off"))
        p, r = go(None, resume + "run it")
        check("omitted model inherits opus: refused", (p.stdout != "", r.get("refused")), (True, True))
        p, r = go("claude-opus-4-1", resume + "x")
        check("pinned opus ID: refused", r.get("refused"), True)
        for line in ("ESCALATION: condition 2 \u2014 big\n", "OWNER: \"use opus\"\n"):
            p, r = go("opus", line + resume + "x")
            check("allowed with %s" % line.split(":")[0], (p.stdout, r.get("refused")), ("", None))
        for hdr in ("Objective: x\nOWNER: \"use opus\"\n", "Models: opus\nRUN: r\n\nESCALATION: condition 1 \u2014 y\n"):
            p, r = go("opus", hdr + resume + "x")
            check("reason line after another header is allowed", (p.stdout, r.get("refused")), ("", None))
        p, r = go("opus", resume + "filler\n" * 40 + "OWNER: \"too late\"\n")
        check("a reason line past line 30 does not count", r.get("refused"), True)
        p, r = go("opus", resume + "\n" * 40 + "OWNER: \"too late\"\n")
        check("a reason line past 30 blank lines does not count", r.get("refused"), True)
        p, r = go("opus", "DEEP-PASS: big\n" + resume + "x")
        check("DEEP-PASS does not excuse an orchestrator", r.get("refused"), True)
        p, r = go("sonnet", resume + "x")
        check("sonnet allowed", (p.stdout, r.get("refused")), ("", None))
        p, r = go("inherit", resume + "x")
        check("unresolvable model never refused", (p.stdout, r.get("refused")), ("", None))
        p, r = go("opus", "HANDOFF: NONE\nx")
        check("cycle 1 never refused", (p.stdout, r.get("refused")), ("", None))
        p, r = go("opus", "no handoff line")
        check("unknown cycle never refused", (p.stdout, r.get("refused")), ("", None))
        p, r = go("opus", "HANDOFF: %s/nowhere/handoffs/h.md\nx" % d)
        check("unreadable run dir never refused", (p.stdout, r.get("refused")), ("", None))
        for st in ("stu:implementer", "stu:reviewer", "stu:settler", "stu:scout"):
            p, r = go("opus", resume + "x", st)
            check("%s never refused" % st, (p.stdout, r.get("refused")), ("", None))
        p = hook(repo, env, None, raw="{broken")
        check("malformed input never refused", (p.returncode, p.stdout), (0, ""))
    with tempfile.TemporaryDirectory() as d:
        repo, home, env = make_world(d)
        for kw, name in (({"groomed": False}, "2+ungroomed"), ({"briefs": False}, "no briefs dir")):
            sub = os.path.join(d, name.replace(" ", ""))
            os.makedirs(sub)
            h = make_run_dir(sub, **kw)
            p = hook(repo, env, agent("s", "stu:orchestrator", "opus", "HANDOFF: %s\nx" % h, repo))
            check("%s never refused" % name, p.stdout, "")
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "seats.jsonl")
        write_log(log, [row("2026-12-01T00:00:00Z", "a", "stu:orchestrator", "off", "none"),
                        dict(row("2026-12-01T00:00:01Z", "a", "stu:orchestrator", "off", "none"),
                             refused=True)])
        rc, out = report(dict(os.environ, SEAT_LOG_FILE=log))
        check("report counts refusals", "Dispatches refused: 1" in out.splitlines(), True)
        check("summary stays last", out.splitlines()[-1], "Seats off-table: 2 (no line: 2)")


def write_log(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        for r in rows:
            fh.write((r if isinstance(r, str) else json.dumps(r)) + "\n")


def row(ts, session, st, on, kind):
    return {"ts": ts, "session": session, "type": st, "model": "m", "table": "t",
            "on_table": on, "line_kind": kind, "line": ""}


def report(env, *args, cwd=None):
    p = subprocess.run([sys.executable, SCRIPT, "report"] + list(args), env=env, cwd=cwd,
                       capture_output=True, text=True)
    return p.returncode, p.stdout


def test_report():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "seats.jsonl")
        env = dict(os.environ, SEAT_LOG_FILE=log)
        rc, out = report(env)
        check("missing log exits nonzero", rc != 0, True)
        check("missing log says NO LOG", out.startswith("NO LOG"), True)
        write_log(log, [])
        rc, out = report(env)
        check("empty log is not a zero-count pass", (rc != 0, out.startswith("NO LOG")), (True, True))
        write_log(log, [
            row("2026-12-01T00:00:00Z", "a", "stu:implementer", "on", "none"),
            row("2026-12-01T00:00:01Z", "a", "stu:implementer", "off", "none"),
            row("2026-12-01T00:00:02Z", "a", "stu:implementer", "off", "owner"),
            row("2026-12-02T00:00:00Z", "b", "stu:scout", "on", "none"),
            "this is not json",
        ])
        rc, out = report(env)
        check("report exits 0", rc, 0)
        check("summary line", out.splitlines()[-1], "Seats off-table: 2 (no line: 1)")
        impl = [l for l in out.splitlines() if l.startswith("stu:implementer")][0].split()
        check("implementer n/on/off/unknown/no-line/pct", impl[1:], ["3", "1", "2", "0", "1", "33%"])
        none = [l for l in out.splitlines() if l.startswith("none")][0].split()
        check("line-kind none row", none[1:], ["3", "2", "1", "0", "1", "67%"])
        check("malformed line reported", "unreadable log lines skipped: 1" in out, True)
        rc, out = report(env, "--session", "b")
        check("session filter", out.splitlines()[-1], "Seats off-table: 0 (no line: 0)")
        check("session filter exits 0 with rows", rc, 0)
        rc, out = report(env, "--since", "2026-12-02T00:00:00Z")
        check("since filter", [l for l in out.splitlines() if l.startswith("stu:")][0].split()[0],
              "stu:scout")
        rc, out = report(env, "--session", "nobody")
        check("filter matching nothing is NO LOG", (rc != 0, out.startswith("NO LOG")), (True, True))
        rc, out = report(env, "--bogus")
        check("bad flag exits 2", rc, 2)
    with tempfile.TemporaryDirectory() as d:
        repo, home, env = make_world(d)
        hook(repo, env, agent("s9", "stu:reviewer", "sonnet", "x", repo))
        rc, out = report(env, "--session", "s9", cwd=repo)
        check("report finds RUN_HOME log via config", (rc, out.splitlines()[-1]),
              (0, "Seats off-table: 0 (no line: 0)"))
        os.chmod(os.path.join(home, "runs", "seats.jsonl"), 0)
        rc, out = report(env, "--session", "s9", cwd=repo)
        if os.geteuid() != 0:
            check("unreadable log exits nonzero", (rc != 0, out.startswith("NO LOG")), (True, True))


def test_hooks_json():
    with open(os.path.join(ROOT, "hooks", "hooks.json")) as fh:
        pre = json.load(fh)["hooks"]["PreToolUse"]
    ours = [e for e in pre if any("seat_log.py" in h.get("command", "") for h in e["hooks"])]
    check("one seat_log entry", len(ours), 1)
    e = ours[0]
    check("matcher is the Agent tool", re.match(e["matcher"], "Agent") is not None, True)
    check("matcher excludes Bash", re.match(e["matcher"], "Bash") is None, True)
    h = e["hooks"][0]
    check("never blocks", h.get("onFailure"), None)
    check("command", h["command"], 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/seat_log.py"')
    check("wrapper exists", os.access(os.path.join(ROOT, "bin", "stu-seats"), os.X_OK), True)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAILURES:
        print("\n".join("FAIL " + f for f in FAILURES))
        print("%d checks, %d failed" % (COUNT[0], len(FAILURES)))
        sys.exit(1)
    print("seat_log_test: %d checks ok" % COUNT[0])
