#!/usr/bin/env python3
"""stu-tree: which agents under this session are still running, and who owns the agent file.

  stu-tree --root <agent-id> [--session <id>]     (no --session: search every session)
  stu-tree --nonce <nonce>   [--session <id>]     (root = the agent whose prompt carries it;
                                                   no --session: search every session)
  stu-tree                   [--session <id>]     (every agent of the session; defaults to
                                                   CLAUDE_CODE_SESSION_ID)

Reads `<projects root>/*/<session>/subagents/agent-*.meta.json` and the matching `.jsonl`.
`ListAgents` does not exist inside a subagent; this is the one way a supervisor or a
coordinator decides liveness (docs/design-rationale.md, "Fleet nesting spike", change 1).

One line per agent (the root first, then its descendants by `parentAgentId`):
    <agent-id> depth=<spawnDepth> state=live|finished last-write=<seconds>s
An agent is `finished` only when its meta file says `finished: true`. A status of
`completed` is never read: a supervisor shows it while it waits on its timer.

Exit 0 if any listed agent (the root included) is live, 1 if none is, 2 on a usage error,
3 when the session or the root is not found, or when a root or nonce search without --session
matches several agents. The bare listing's session defaults to CLAUDE_CODE_SESSION_ID (a
--root or --nonce search ignores it: a coordinator looks up supervisors of other sessions);
the projects root to ~/.claude/projects, overridable with
STU_PROJECTS_ROOT (tests).

`find_by_nonce` is shared with ctx.py: the launcher puts a `STU-SUPERVISED: <nonce>` or
`STU-NONCE: <nonce>` line in an agent's prompt, and the one agent file whose dispatch prompt (first user message) holds
that line is that agent's. Zero or several matches is an error, never a guess.
"""
import argparse
import glob
import json
import os
import re
import sys
import time

NONCE_RE = re.compile(r"^[A-Za-z0-9._-]{6,80}$")


class NotFound(Exception):
    """Session, agent or nonce could not be resolved to exactly one thing."""


def projects_root():
    return os.environ.get("STU_PROJECTS_ROOT") or os.path.expanduser("~/.claude/projects")


def subagents_dir(session):
    if not session:
        raise NotFound("no session: pass --session or set CLAUDE_CODE_SESSION_ID")
    hits = [d for d in glob.glob(os.path.join(projects_root(), "*", session))
            if os.path.isdir(d)]
    if not hits:
        raise NotFound("no session directory for %s under %s" % (session, projects_root()))
    if len(hits) > 1:
        raise NotFound("ambiguous: %d session directories match %s" % (len(hits), session))
    return os.path.join(hits[0], "subagents")


def agent_id(path):
    base = os.path.basename(path)
    return base[len("agent-"):base.index(".")]


def load_agents(sdir):
    """-> {agent id: {"meta": dict, "jsonl": path}} for every agent-*.meta.json."""
    agents = {}
    for m in sorted(glob.glob(os.path.join(sdir, "agent-*.meta.json"))):
        try:
            with open(m, "r") as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        aid = agent_id(m)
        agents[aid] = {"meta": meta, "jsonl": m[:-len(".meta.json")] + ".jsonl"}
    return agents


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


PROMPT_SCAN_RECORDS = 40


def first_record_text(path):
    """The text of an agent file's dispatch prompt: its first user message, or ''.

    Claude Code 2.1.x writes attachment records (queued commands, reminders) ahead of the
    dispatch prompt, so the prompt is no longer line one. Only the first user message within
    the first PROMPT_SCAN_RECORDS records counts; a later user message never does.
    """
    try:
        with open(path, "r", errors="replace") as fh:
            for _ in range(PROMPT_SCAN_RECORDS):
                line = fh.readline()
                if not line:
                    break
                try:
                    rec = json.loads(line)
                    msg = rec.get("message")
                except (ValueError, AttributeError):
                    continue
                if isinstance(msg, dict) and msg.get("role", "user") == "user" \
                        and rec.get("type", "user") == "user":
                    return _content_text(msg.get("content"))
    except OSError:
        return ""
    return ""


def nonce_hits(sdir, nonce):
    """Every agent file under one subagents dir whose dispatch prompt (first user message) holds the nonce line."""
    line = re.compile(r"(?m)^(?:STU-SUPERVISED|STU-NONCE):[ \t]*%s[ \t]*$" % re.escape(nonce))
    return [p for p in sorted(glob.glob(os.path.join(sdir, "agent-*.jsonl")))
            if line.search(first_record_text(p))]


def find_by_nonce(session, nonce):
    """-> (agent id, jsonl path) of the one agent whose first record has the nonce line."""
    if not nonce or not NONCE_RE.match(nonce):
        raise NotFound("nonce must be 6-80 characters of letters, digits, . _ -")
    sdir = subagents_dir(session)
    hits = nonce_hits(sdir, nonce)
    if not hits:
        raise NotFound("no agent file under %s has the nonce line %s (searched %d agent file%s; "
                       "the line must start a line of an agent's first user message, within "
                       "its first %d records)"
                       % (sdir, nonce, len(glob.glob(os.path.join(sdir, "agent-*.jsonl"))),
                          "" if len(glob.glob(os.path.join(sdir, "agent-*.jsonl"))) == 1 else "s",
                          PROMPT_SCAN_RECORDS))
    if len(hits) > 1:
        raise NotFound("ambiguous: %d agent files carry the nonce line %s" % (len(hits), nonce))
    return agent_id(hits[0]), hits[0]


def all_subagent_dirs():
    return sorted(d for d in glob.glob(os.path.join(projects_root(), "*", "*", "subagents"))
                  if os.path.isdir(d))


def one_hit(hits, what):
    """hits is [(subagents dir, agent id)]; exactly one, else NotFound naming the count."""
    if not hits:
        raise NotFound("%s not found in any session under %s" % (what, projects_root()))
    if len(hits) > 1:
        sessions = len(set(d for d, _ in hits))
        raise NotFound("ambiguous: %d agents match %s, in %d session%s"
                       % (len(hits), what, sessions, "" if sessions == 1 else "s"))
    return hits[0]


def find_root_any_session(aid):
    """-> (subagents dir, agent id) of the one session folder holding agent `aid`."""
    return one_hit([(d, aid) for d in all_subagent_dirs()
                    if os.path.isfile(os.path.join(d, "agent-%s.meta.json" % aid))],
                   "agent %s" % aid)


def find_nonce_any_session(nonce):
    """-> (subagents dir, agent id) of the one agent, in any session, carrying the nonce line."""
    if not nonce or not NONCE_RE.match(nonce):
        raise NotFound("nonce must be 6-80 characters of letters, digits, . _ -")
    return one_hit([(d, agent_id(p)) for d in all_subagent_dirs() for p in nonce_hits(d, nonce)],
                   "the nonce line %s" % nonce)


def walk(agents, root):
    """The root, then its descendants by parentAgentId, breadth first, ids sorted."""
    order, queue = [], [root]
    while queue:
        cur = queue.pop(0)
        if cur in order:
            continue
        order.append(cur)
        queue.extend(sorted(a for a, v in agents.items()
                            if v["meta"].get("parentAgentId") == cur))
    return order


def describe(aid, entry, now):
    meta = entry["meta"]
    live = meta.get("finished") is not True
    try:
        age = "%ds" % max(0, int(now - os.path.getmtime(entry["jsonl"])))
    except OSError:
        age = "unknown"
    return live, "%s depth=%s state=%s last-write=%s" % (
        aid, meta.get("spawnDepth", "?"), "live" if live else "finished", age)


def main(argv):
    p = argparse.ArgumentParser(prog="stu-tree", description=__doc__.split("\n")[0])
    p.add_argument("--session", help="pin one session folder (a bare listing defaults to "
                   "CLAUDE_CODE_SESSION_ID)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--root", help="agent id whose descendants to list")
    g.add_argument("--nonce", help="the root is the agent whose prompt carries this nonce")
    args = p.parse_args(argv)   # exits 2 on a usage error
    try:
        root = args.root
        if root and root.startswith("agent-"):
            root = root[len("agent-"):]
        if args.session or not (root or args.nonce):
            session = args.session or os.environ.get("CLAUDE_CODE_SESSION_ID")
            sdir = subagents_dir(session)
            if args.nonce:
                root = find_by_nonce(session, args.nonce)[0]
        elif args.nonce:
            sdir, root = find_nonce_any_session(args.nonce)
        else:
            sdir, root = find_root_any_session(root)
        agents = load_agents(sdir) if os.path.isdir(sdir) else {}
        if root and root not in agents:
            raise NotFound("agent %s not found under %s" % (root, sdir))
    except NotFound as e:
        sys.stderr.write("stu-tree: %s\n" % e)
        return 3
    order = walk(agents, root) if root else sorted(agents)
    now = time.time()
    any_live = False
    for aid in order:
        live, line = describe(aid, agents[aid], now)
        any_live = any_live or live
        print(line)
    return 0 if any_live else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
