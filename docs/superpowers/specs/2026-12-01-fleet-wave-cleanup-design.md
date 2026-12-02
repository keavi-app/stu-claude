# Fleet wave cleanup: merged worktrees, stuck PRs, epics, the ledger inbox, disk

Status: approach approved by the owner 2026-12-01 ("fix the routine ones automatically, report the
rest"). The owner asked for a multi-reviewer self-review of this design in place of a second read,
then to proceed.

## Problem

In a nine-day fleet trial the owner caught, by hand, six stuck PRs, an epic that needed closing,
a ledger inbox of 400+ unsorted entries and free disk down to 71G, and asked for cleanup five
times. Nothing in Stu looks for these: the board records no worktree, PR or epic per run, nothing
removes a run's worktree after its PR merges, and 0.2.26's disk floor only holds new work; it frees
nothing.

## Goal

After every wave the fleet checks the same list without being asked. Routine cleanup that cannot
lose work happens on its own. Anything that needs a judgment reaches the owner once, as an item in
the quiet report.

Non-goals: cleaning other sessions' work; deleting branches on the forge; build-cache or Docker
cleanup (project-specific; a project can do that in its own command, below); changing how runs
create worktrees.

Anti-goals (a failure even if it works): removing a worktree that holds uncommitted or unpushed
work, or one a live session is using; a check that reports the same stuck PR every wave; a sweep
slow enough to stall the coordinator's loop.

## Approaches

1. **A `stu-fleet sweep` command (chosen).** Deterministic script work: it reads git, the forge and
   the file system, removes only what passes fixed safety tests, and hands findings to `report` as
   items. Cheap, testable, the same every time.
2. **A cleanup agent dispatched each wave.** Flexible, but costs a seat's tokens every wave, and
   its judgment about what is safe to delete is the thing we least want to vary.
3. **Prose in the fleet skill only.** The coordinator already had that freedom in the trial and did
   not do it; the owner had to ask five times.

## When it runs

There is no wave marker today. A wave ends when a supervisor returns and the coordinator runs
`report`. The coordinator runs `stu-fleet sweep <program>` just before `report` at each return,
and `sweep` itself skips (prints `sweep: skipped (last <n>m ago)`) if it ran within the last
`Sweep every:` minutes (program header, default 60, `none` turns sweeping off). `next` printing a
disk hold also triggers a sweep regardless of the interval, since freeing space is then the point.

## What it checks and does

| Check | Action | Report item |
|---|---|---|
| **Merged worktrees** under `WORKTREES_DIR` | Remove when all safety tests pass | `Cleanup: removed <n> merged worktrees (<G> freed)` once per sweep that removed any |
| **Stuck PRs**: open PRs on the fleet's repos with no push, review or comment for `Stuck after:` hours (header, default 24) | None | `Stuck PR #<n> <title>: no activity for <h>h` once per PR until it moves |
| **Epics**: an objective with an epic branch whose run is DONE and whose epic branch has no open PR to base, or whose final-unit PR is open | None | `Epic <slug>: all units landed; epic branch not merged` once |
| **Ledger inbox**: number of files in `RUN_HOME/ledger-inbox/` | At or above `Ledger cap:` (header, default none), dispatch one groom job on the inbox through the existing `job` path, if none is open | `Ledger: <n> entries; groom job started` or, with no cap, `Ledger: <n> entries` once each time it crosses a multiple of 100 |
| **Disk**: free GB on `RUN_HOME`'s volume | After removals, run the project's `cleanup_command` (new optional config key) if still below the floor | `Disk: <n>G free, below floor <f>G after cleanup` once until it clears |

Items go into the quiet report's sidecar like the 0.2.27 Limits items: reported once, reported
again only if the condition clears and returns, replayed until `--sent`.

### Worktree safety tests (all must pass)

1. Its branch's PR is **merged** on the forge (squash merges are not ancestors, so `git branch
   --merged` is not enough), or the branch is an ancestor of the base.
2. `git status --porcelain` is empty (no uncommitted or untracked files, ignoring files git ignores).
3. No local commit is missing from the remote branch or the base (`git log @{u}..` empty, or no
   upstream and every commit reachable from base).
4. Nothing in it changed for `Idle after:` hours (header, default 6): newest mtime of the index and
   `HEAD` log. This is the guard against a live session another owner started there.
5. It is not the main checkout, not the worktree any live board run names in its handoff, and
   holds no Stu lock file.

A worktree that fails a test is left alone silently; one that fails only test 2 or 3 for more than
7 days becomes one report item (`Worktree <name>: merged but holds unpushed work`), since that is
lost work in waiting. Removal is `git worktree remove` (never `--force`) then `git worktree prune`;
the local branch is deleted with `git branch -d` (never `-D`).

### Config and headers

- New program headers: `Sweep every: <n>m|none`, `Stuck after: <n>h`, `Idle after: <n>h`,
  `Ledger cap: <n>|none`. `program check` validates them; `board set-limit` gains matching flags
  so the owner's words become a header the same way as 0.2.26's limits.
- New optional Stu config key `cleanup_command`: a project command run from the repo root when
  disk is below the floor after worktree removal (a project's own cache reaper). Stu ships none.
- Every sweep appends one line to `<program>.sweep.log`: time, what was removed, freed GB, errors.

## Failure handling

A forge or git error on one item skips that item and is logged; the sweep carries on. A sweep
that cannot read the forge at all reports one item (`Cleanup: forge unreadable, PR checks skipped`)
once. The sweep has a wall-clock bound (120s); work left over waits for the next sweep.

## Left to the builder

Exact item wording; how the epic check finds an objective's epic branch (objective file's
`Final unit:` and branch name); forge calls through `stu_forge.py`; tests faking git, forge and
disk the way 0.2.26 fakes quota.
