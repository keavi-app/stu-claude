# Fleet sweep: close finished issue epics, report unfiled issues

Status: approved by the owner 2026-12-02. Extends the 0.2.28 wave cleanup
(`2026-12-01-fleet-wave-cleanup-design.md`), which deferred epics.

## Problem

Operators of a fleet kept tidying forge issue epics by hand: epics whose sub-issues were all closed
stayed open, and newly filed issues sat with no parent epic or outside the project board. The epic
here is a forge issue with sub-issues, not an epic branch.

## What the sweep adds

Both checks are off unless the project opts in with a new Stu config key, `epic_label` (the label
its epics carry, e.g. `epic`). A second optional key, `issue_project`, names the forge project
board new issues belong on. Both are family-only keys added through the closed registry with tests.
They run on the sweep's existing schedule (hourly, detached, started by `report`), against the home
row's `GITHUB_REPO` only.

### 1. Close finished epics (automatic, silent)

An open issue carrying `epic_label` is closed when all of these hold:

1. It has at least one sub-issue, and every sub-issue is closed (`subIssuesSummary.total > 0` and
   `completed == total`).
2. Nothing happened on it, or on any sub-issue, for 6 hours (its `updatedAt` and every sub-issue's
   `closedAt`). This keeps a sweep from racing a session that is still adding sub-issues.
3. It is not marked to stay open: no `keep-open` label (fixed name, matched in any case; a label list
   not read to the end counts as marked).
4. No person ever reopened it (a reopened event on its timeline), and it carries no earlier comment
   from the sweep (one starting `Closed by the fleet sweep:`). A reopen wins permanently.

Just before the comment the sweep reads that one epic and all its sub-issues again and re-runs every
test; any change keeps it open for this sweep. It closes as completed when any sub-issue was closed as
completed, else as not planned, and the comment says which.

Closing posts one comment first ("Closed by the fleet sweep: all N sub-issues are closed: #a, #b,
..."), then closes the issue as completed. A nested epic closes on one sweep and its parent on a
later one, once the 6 hours pass. At most 10 epics close per sweep. Every close goes to
`<program>.sweep.log`; a sweep that closed any adds one Limits item, `Epics closed: #a, #b`, so
the owner can reopen one. A forge write that fails is logged and counts toward the existing
`Cleanup failing` streak.

### 2. Report unfiled issues (one item)

Open issues created in the last 7 days that have no parent issue, or (when `issue_project` is set)
are not on that project, excluding issues that carry `epic_label` from the no-parent test (an epic
needs a project, not a parent). One Limits item, `Unfiled issues: <n> (#a, #b, #c +k more)`, reported
when the set gains an issue, cleared when it empties, never `push: yes`. Stu files nothing itself:
choosing an epic is a judgment.

## Not doing

Reopening epics, creating epics, moving issues into epics or onto the board, or touching repos
other than the home row's.

## Left to the builder

The `stu_forge.py` verbs (GraphQL through the existing `gh` wrapper, paginated), item wording,
tests faking the forge the way 0.2.28 does, and the docs.
