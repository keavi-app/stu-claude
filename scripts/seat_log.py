#!/usr/bin/env python3
"""Record which model each stu seat was dispatched on, against the run skill's routing table.

Two entry points, one file:

  seat_log.py                     PreToolUse hook on the Agent tool (hooks/hooks.json). Reads the
                                  hook payload on stdin and appends one JSONL line per stu:*
                                  dispatch to <RUN_HOME>/runs/seats.jsonl.
  seat_log.py report [--since <iso>] [--session <id>]
                                  (bin/stu-seats) summarises that log.

RECORD, AND REFUSE ONE CASE. The hook exits 0 on every path and writes nothing when it cannot find
RUN_HOME. A seat dispatched off its table row is a record, not a refusal: measurement showed
off-table seats were no likelier to block or be redone, so the cost is visibility and spend. The
one exception is an orchestrator resume (cycle 2+, groomed briefs on disk) sent on a model other
than sonnet with no ESCALATION: or OWNER: line (refusal_reason; the line may sit anywhere in the prompt's first 30 lines): the hook prints a PreToolUse deny
on stdout and the row is marked `refused`. It fails open: any error, an unreadable run directory,
a cycle that is not exactly `2+`, or an unresolvable model never denies. DEEP-PASS does not count
for an orchestrator, matching the run skill's "Before every orchestrator dispatch". Only the first 200 characters of the prompt's reason line (the first line after any dispatch header lines)
are kept; the rest of the prompt is never logged.

THE TABLE lives here as data and is checked against the run skill's routing table by
scripts/seat_log_test.py, so the two cannot drift. Judgment seats (settler, groomer, designer)
read their model from the `judgment-model` config section (empty: opus), and a DEEP-PASS
dispatch compares against the `deep-pass-model` section's model ID, the same sections
`stu-env section judgment-model` / `deep-pass-model` print.

Models compare by family (opus, sonnet, haiku, ...): an alias and a pinned ID of one family match.
An omitted `model` is the agent definition's own frontmatter model, recorded as `default`.

The orchestrator row splits on cycle: `HANDOFF: NONE` in the prompt is cycle 1 (opus). A
`HANDOFF: <path>` is cycle 2+ (sonnet) when the run directory (the parent of the handoff's
directory) holds a groomed brief (`briefs/*-brief.md`), and a resume with none in a readable `briefs/` (opus)
otherwise. When the
run directory cannot be read, or the prompt has no HANDOFF line, the row is `unknown`, never
`on`. A DEEP-PASS dispatch compares the exact configured ID, not the family.

Python 3.9, standard library only.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

AGENT_PREFIX = "stu:"
LINE_MAX = 200

# seat type -> model its routing-table row names. "judgment" reads the config section;
# "orchestrator" splits on cycle; None means the seat has no row (it inherits).
TABLE = {
    "scout": "haiku",
    "verifier": "sonnet",
    "implementer": "sonnet",
    "reviewer": "sonnet",
    "merge-gate": "sonnet",
    "orchestrator": "orchestrator",
    "settler": "judgment",
    "groomer": "judgment",
    "designer": "judgment",
}
ORCHESTRATOR_CYCLE1 = "opus"
ORCHESTRATOR_CYCLE2 = "sonnet"

# The model an omitted `model` field takes: the agent definition's frontmatter.
FRONTMATTER = {
    "scout": "haiku", "verifier": "sonnet", "implementer": "sonnet", "reviewer": "sonnet",
    "merge-gate": "sonnet", "orchestrator": "opus", "settler": "opus", "groomer": "opus",
    "designer": "opus",
}

LINE_KINDS = (("ESCALATION:", "escalation"), ("OWNER:", "owner"), ("DEEP-PASS:", "deep-pass"))
FAMILIES = ("opus", "sonnet", "haiku", "fable")


def family(model):
    """opus / sonnet / haiku ... from an alias or a pinned ID; else the lowercased string."""
    m = (model or "").strip().lower()
    for f in FAMILIES:
        if f in m:
            return f
    return m


# Header lines a dispatch opens with before its reason line (run skill, "Stamp every orchestrator
# dispatch"; fleet skill, supervisor launch). line_kind and cycle_of read past them.
HEADER_PREFIXES = ("SUPERVISED:", "STU-SUPERVISED:", "STU-NONCE:", "HANDOFF:")


def line_kind(prompt):
    """(kind, first 200 chars of the reason line): the first non-blank line that is not a dispatch
    header line. Only that line can be an ESCALATION:/OWNER:/DEEP-PASS: line."""
    for raw in (prompt or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(HEADER_PREFIXES):
            continue
        for prefix, kind in LINE_KINDS:
            if line.startswith(prefix):
                return kind, line[:LINE_MAX]
        return "none", ""
    return "none", ""


BRIEF_MARKERS = ("## What to do", "## Verification bar")


def _filled(path):
    """A brief counts as groomed only when it carries the headings skills/run/brief-format.md's
    shape requires for dispatch (what to do, the verification bar): a just-created or partly
    written file is not groomed."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            heads = {l.rstrip() for l in fh if l.startswith("## ")}
    except OSError:
        return False
    return all(m in heads for m in BRIEF_MARKERS)


def cycle_of(prompt):
    """'1', '2+' (groomed briefs on disk), '2+ungroomed' (a resume with none) or 'unknown'.

    Cycle 1 is `HANDOFF: NONE`, or `SUPERVISED: /stu:run cycle 1` with no handoff line. For a
    `HANDOFF: <path>` the run directory (the parent of the handoff's directory) holds `briefs/`."""
    text = prompt or ""
    m = re.search(r"^[ \t]*HANDOFF:[ \t]*(\S+)", text, re.M)
    if not m:
        c = re.search(r"^[ \t]*SUPERVISED:[ \t]*/stu:run cycle (\d+)", text, re.M)
        return "1" if c and int(c.group(1)) == 1 else "unknown"
    if m.group(1).upper() == "NONE":
        return "1"
    run_dir = os.path.dirname(os.path.dirname(os.path.abspath(m.group(1))))
    if not os.path.isdir(run_dir):
        return "unknown"
    briefs = os.path.join(run_dir, "briefs")
    try:
        names = os.listdir(briefs)
    except OSError:
        return "unknown"   # no readable briefs directory: the grooming state is not known
    groomed = any(n.endswith("-brief.md") and _filled(os.path.join(briefs, n)) for n in names)
    return "2+" if groomed else "2+ungroomed"


def first_model(text, ids_only=False):
    """The model named by a config section body: its first model alias or ID, '' when none."""
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]*", text or ""):
        low = tok.lower()
        if any(f in low for f in FAMILIES) and (not ids_only or low.startswith("claude-")):
            return tok
    return ""


def table_model(seat, kind, prompt, judgment, deep_pass):
    """What the table says this dispatch should run on: (model, cycle_state).

    model '' means the table cannot say (unknown); None means the seat has no row."""
    row = TABLE.get(seat)
    if row is None:
        return None
    if row == "orchestrator":
        cyc = cycle_of(prompt)
        if cyc == "1":
            return ORCHESTRATOR_CYCLE1
        if cyc == "2+":
            return ORCHESTRATOR_CYCLE2
        if cyc == "2+ungroomed":
            return ORCHESTRATOR_CYCLE1   # a resume with no groomed brief is the opus row
        return ""
    if row == "judgment":
        if kind == "deep-pass" and deep_pass:
            return deep_pass
        return judgment or "opus"
    return row


def classify(seat, requested, prompt, judgment="", deep_pass=""):
    """One record's judgment fields. Pure: no I/O."""
    kind, line = line_kind(prompt)
    effective = requested or FRONTMATTER.get(seat, "")
    want = table_model(seat, kind, prompt, judgment, deep_pass)
    if want is None:
        on = "n/a"
        want = ""
    elif want == "":
        on = "unknown"
    elif kind == "deep-pass" and deep_pass and TABLE.get(seat) == "judgment":
        # The last row pins the exact ID: a sibling version can price cache reads very differently.
        on = "on" if effective.strip().lower() == want.strip().lower() else "off"
    elif family(effective) == family(want):
        on = "on"
    else:
        on = "off"
    return {"table": want, "on_table": on, "line_kind": kind, "line": line}


ORCH_LINE_KINDS = ("escalation", "owner")


HEADER_LINES = 30


def has_reason_line(prompt):
    """True when ESCALATION: or OWNER: starts any of the prompt's first HEADER_LINES lines. Wider
    than line_kind on purpose: a refusal must not hit a dispatch whose reason follows an
    objective or models header the recorded line kind does not read past."""
    for raw in (prompt or "").splitlines()[:HEADER_LINES]:
        if raw.strip().startswith(("ESCALATION:", "OWNER:")):
            return True
    return False


def refusal_reason(seat, requested, rec, prompt=""):
    """The deny reason for the one refused case, else ''. Pure: reads only the classified record.

    Refused: a stu:orchestrator at cycle 2+ (groomed briefs on disk) whose effective model is a known
    family other than sonnet and with no ESCALATION: or OWNER: line among
    the prompt's first HEADER_LINES lines."""
    if seat != "orchestrator" or rec.get("cycle") != "2+":
        return ""
    effective = requested or FRONTMATTER.get(seat, "")
    fam = family(effective)
    if fam not in FAMILIES or fam == ORCHESTRATOR_CYCLE2:
        return ""
    if rec.get("line_kind") in ORCH_LINE_KINDS or has_reason_line(prompt):
        return ""
    return ("stu: refused. This is an orchestrator resume with groomed briefs on disk, which the "
            "routing table sends on sonnet, and it was dispatched on %s with no ESCALATION: or "
            "OWNER: line in its first %d lines. Resend it with model \"sonnet\", or open the prompt with `ESCALATION: condition <n> \u2014 "
            "<specific>` or `OWNER: <the owner's words>` (run skill, \"Routing\")."
            % (requested or "the agent definition's default (" + effective + ")", HEADER_LINES))


def run_home(cwd):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import stu_env
    env = stu_env.resolve(cwd=cwd, require_config=True, forge_lookup=False)
    return env["RUN_HOME"], env


def section_model(env, sid, ids_only=False):
    import stu_env
    try:
        body = stu_env.section(env["_BODY"], sid, env.get("_NAME"), env.get("_HOME", True))
    except Exception:
        return ""
    return first_model(body, ids_only)


def log_path(cwd=None):
    override = os.environ.get("SEAT_LOG_FILE")
    if override:
        return override, None
    home, env = run_home(cwd)
    if not home:
        raise RuntimeError("no RUN_HOME")
    return os.path.join(home, "runs", "seats.jsonl"), env


def hook(payload):
    if payload.get("tool_name") not in ("Agent", "Task"):
        return
    ti = payload.get("tool_input") or {}
    st = ti.get("subagent_type") or ""
    if not isinstance(st, str) or not st.startswith(AGENT_PREFIX):
        return
    seat = st[len(AGENT_PREFIX):]
    path, env = log_path(payload.get("cwd") or None)
    judgment = deep = ""
    if TABLE.get(seat) == "judgment":
        if env is None:
            env = run_home(payload.get("cwd") or None)[1]
        judgment = section_model(env, "judgment-model")
        deep = section_model(env, "deep-pass-model", ids_only=True)
    requested = ti.get("model") if isinstance(ti.get("model"), str) else ""
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "session": str(payload.get("session_id") or ""), "type": st,
           "model": requested or "default"}
    rec.update(classify(seat, requested, ti.get("prompt") or "", judgment, deep))
    reason = ""
    if seat == "orchestrator":
        try:
            rec["cycle"] = cycle_of(ti.get("prompt") or "")
            reason = refusal_reason(seat, requested, rec, ti.get("prompt") or "")
        except Exception:
            reason = ""   # fail open
        if reason:
            rec["refused"] = True
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(rec, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return reason


def pct(on, off):
    return "-" if on + off == 0 else "%d%%" % round(100.0 * on / (on + off))


def report(rows, malformed=0):
    def tally(key):
        out = {}
        for r in rows:
            t = out.setdefault(r.get(key, "?"), {"n": 0, "on": 0, "off": 0, "unknown": 0, "nl": 0})
            t["n"] += 1
            on = r.get("on_table")
            if on in ("on", "off", "unknown"):
                t[on] += 1
            if on == "off" and r.get("line_kind") == "none":
                t["nl"] += 1
        return out
    lines = []
    for title, key in (("seat type", "type"), ("line kind", "line_kind")):
        lines.append("%-22s %5s %5s %5s %8s %12s %9s" % (
            title, "n", "on", "off", "unknown", "off-no-line", "on-table"))
        for name, t in sorted(tally(key).items()):
            lines.append("%-22s %5d %5d %5d %8d %12d %9s" % (
                name, t["n"], t["on"], t["off"], t["unknown"], t["nl"], pct(t["on"], t["off"])))
        lines.append("")
    if malformed:
        lines.append("unreadable log lines skipped: %d" % malformed)
    off = sum(1 for r in rows if r.get("on_table") == "off")
    nl = sum(1 for r in rows if r.get("on_table") == "off" and r.get("line_kind") == "none")
    lines.append("Dispatches refused: %d" % sum(1 for r in rows if r.get("refused")))
    lines.append("Seats off-table: %d (no line: %d)" % (off, nl))
    return "\n".join(lines) + "\n"


def cmd_report(args):
    since = session = None
    it = iter(args)
    for a in it:
        if a in ("--since", "--session"):
            v = next(it, None)
            if not v:
                sys.stderr.write("stu-seats: %s needs a value\n" % a)
                return 2
            if a == "--since":
                since = v
            else:
                session = v
        else:
            sys.stderr.write("usage: stu-seats report [--since <iso>] [--session <id>]\n")
            return 2
    try:
        path, _ = log_path(os.getcwd())
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except Exception as e:
        sys.stdout.write("NO LOG: %s\n" % (str(e) or type(e).__name__))
        return 1
    rows, bad = [], 0
    for raw in text.splitlines():
        if not raw.strip():
            continue
        try:
            r = json.loads(raw)
            if not isinstance(r, dict) or "type" not in r:
                raise ValueError
        except ValueError:
            bad += 1
            continue
        if since and str(r.get("ts", "")) < since:
            continue
        if session and r.get("session") != session:
            continue
        rows.append(r)
    if not rows:
        sys.stdout.write("NO LOG: no seat rows in %s%s%s\n" % (
            path, " since " + since if since else "", " for session " + session if session else ""))
        return 1
    sys.stdout.write(report(rows, bad))
    return 0


def main(argv):
    if len(argv) > 1 and argv[1] == "report":
        return cmd_report(argv[2:])
    try:
        raw = sys.stdin.read()
        reason = hook(json.loads(raw))
        if reason:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": reason}}))
    except BaseException:
        pass   # a hook is inert: any error is no deny and never fails a dispatch
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
