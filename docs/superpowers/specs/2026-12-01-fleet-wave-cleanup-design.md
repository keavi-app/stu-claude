# Fleet wave cleanup: merged worktrees, stuck PRs, the ledger inbox, disk

Status: approach approved by the owner 2026-12-01 ("fix the routine ones automatically, report the
rest"). In place of a second read the owner asked for a multi-reviewer self-review, reconciled, and
then to proceed. Three reviews ran (builder check, safety, scope); the reconciliation is at the end.

## Problem

In a nine-day fleet trial the owner caught, by hand, six stuck PRs, an epic that needed closing,
a ledger inbox of 400+ unsorted entries and free disk down to 71G, and asked for cleanup five
times. Nothing in Stu looks for these. Nothing removes a run's worktree after its PR merges, and
0.2.26's disk floor only holds new work; it frees nothing.

## Goal

The fleet checks the same list on its own, about hourly, without a new coordinator step. Cleanup
that cannot lose work happens silently. What needs a person reaches the owner once, in the quiet
report.

Non-goals: touching any worktree this program's runs did not create; deleting branches, local or
remote; filing or moving ledger entries; epics (deferred, below); build-cache or Docker cleanup
beyond calling a project's own command.

Anti-goals: removing a worktree that holds work of any kind or that a session is in; a report item
that repeats every wave or lists other people's PRs; a sweep that stalls the coordinator.

## Approaches

1. **A `stu-fleet sweep` command started by `report` (chosen).** Deterministic script work that
   reads git, the forge and the file system and removes only what passes fixed tests.
2. **A cleanup agent dispatched each wave.** Costs a seat every wave, and its judgment about what
   is safe to delete is the thing we least want to vary.
3. **Prose in the fleet skill only.** The coordinator had that freedom in the trial and did not do
   it.

## When it runs

`report` starts `stu-fleet sweep <program>` as a detached child when the last sweep finished more
than 60 minutes ago and none is running (a sweep lock under the state directory). `report` never
waits for it; it reads the findings the last finished sweep left in the report sidecar. The
coordinator gains no step and reads no new output. `sweep` can also be run by hand and prints a
short summary.

## What it does

### 1. Removes merged worktrees this program's runs created (silent)

Candidates are only the worktree paths recorded in this program's runs' handoffs (`PER UNIT:` lines:
`id | premise verdict | worktree abs path | branch | PR | state`), and only for runs whose board
state is closed out (done or finished), never live, stopped or waiting to be settled. Anything else
under `WORKTREES_DIR` is never looked at.

A candidate is removed only if every test passes, checked in this order and all re-checked
immediately before removal:

1. The unit's PR is merged, its head repository is the worktree's own remote, and the worktree's
   `HEAD` commit equals, or is an ancestor of, the PR's recorded head commit (`refs/pull/<n>/head`;
   it survives the remote branch's deletion and squash merges).
2. `HEAD` is a branch, not detached, and no operation is in progress (no `rebase-merge/`,
   `rebase-apply/`, `MERGE_HEAD`, `CHERRY_PICK_HEAD`, `BISECT_LOG` in its git directory).
3. Nothing changed in the last 6 hours: the modification times of the worktree's index and `HEAD`
   log in its git directory, read before any git command runs.
4. `git --no-optional-locks status --porcelain --ignored` shows no tracked change, no untracked
   file, and no ignored path outside a disposable list (build output, dependency and cache
   directories; the default list is in the code and a project can extend it with the
   `cleanup_disposable` config key).
5. No process has its working directory inside it (one `lsof` per sweep, rechecked per removal),
   it is not `git worktree lock`ed, and it has no submodules.

Removal is `git worktree remove` without `--force`. No `git worktree prune`, no branch deletion.
The time bound (120 s) is checked only between candidates, never during a removal. Every removal,
skip reason and error goes to `<program>.sweep.log`; removals are not reported to the owner.

### 2. Reports stuck PRs (one item)

PRs on the runs' PER UNIT lines that are open, not drafts,
and with no push, review or comment for 24 hours (a PR already shown as Ready still counts). One Limits item, with at most five numbers:
`Stuck PRs: 3 (#12, #15, #18)`. It is reported when the set gains a PR, not again while the same
PRs stay stuck, and clears when the set empties.

### 3. Reports the ledger inbox size (one item)

Counts the files in `RUN_HOME/ledger-inbox/`. One Limits item, `Ledger inbox: <n> entries`, each
time the count crosses a multiple of 100 upward. Stu files nothing and moves nothing: promotion is
the owner's (the fleet design already requires an opt-in for it). The owner can start a groom job
from the report like any other.

### 4. Frees disk when below the floor

When the program has a `Disk floor:` and free space on the run home's volume (the same reading
0.2.26 uses) is below it after the removals, the sweep runs the project's `cleanup_command` (new
optional Stu config key) from `RUN_HOME` (the main checkout is read-only while agents run, so the
command must use absolute paths or locate the project itself; a missing directory skips it, logged), with a 10-minute timeout and at most once per 30 minutes.
No separate disk item: the 0.2.26 disk hold already reports it and clears when space returns.

### 5. Reports what it keeps and its own failures (at most two items)

- `Worktrees kept: <n> (<a> with unpushed or uncommitted work, <b> PR closed unmerged)`, for
  candidates that failed only tests 1 or 4 for more than 7 days, reported when the count grows.
- `Cleanup failing: <error>`, when the same error recurs on three sweeps in a row (for example the
  forge login has expired). Cleared by a sweep without it.

All sweep items live in the quiet report's sidecar beside the 0.2.27 Limits items, under the
Limits heading, are replayed until `--sent`, and never set `push: yes`.

## Headers and config

No new program headers; the intervals are fixed for the first cut (60 minutes, 24 hours, 6 hours,
7 days). Two new optional Stu config keys, added through the closed registry with their tests:
`cleanup_command` and `cleanup_disposable`.

## Deferred

- **Epics.** The trial's epic was most likely a forge issue epic with every child closed, not an
  epic branch; which one needs the owner's word. Not in this cut.
- **Automatic ledger grooming.** It conflicts with owner-only promotion and races with the sessions
  appending to the shared inbox. A proposal-only groom could come later.
- **Stuck-PR actions** (a CI rerun, a merge-gate re-dispatch). Reported only for now.

## Reconciliation of the self-review (2026-12-01)

The first draft removed any merged worktree in the shared directory, used branch names to find
PRs, deleted local branches, pruned worktree records, auto-dispatched a ledger groom, added four
program headers, and gave the coordinator a new `sweep` step. The reviews found that:
- the directory is shared by every session, so only worktrees on this program's own PER UNIT lines
  may be candidates;
- a squash merge plus deleted remote branch made the unpushed-work test fail on almost every
  worktree, and branch-name lookup could match the wrong PR; the PR head commit test fixes both;
- `git worktree remove` deletes ignored files such as local env files and databases;
- the idle test alone does not show a live session; `lsof` and the in-progress checks do. The
  process check sees working directories only, so a process that merely has a file open elsewhere
  is invisible to it; protection rests on the run being done, the PR-head test, the clean-tree test
  and the 6-hour idle test together;
- `git worktree prune` acts on the whole repo, and `git branch -d` always refuses after a squash;
- a script cannot dispatch a groom job (jobs are program lines), and auto-grooming conflicts with
  owner-only promotion;
- a separate disk item duplicated 0.2.26's hold, and per-PR items and a removal count would have
  made the coordinator talk more.
The design above takes each fix. Calls made without the owner: no new headers, epics deferred,
ledger grooming not automatic, branches kept.

## Build notes

The build departs from the design in five places, each on the safe side. Removal also requires the
path to sit inside `WORKTREES_DIR` and to be a worktree the repository's git records as linked
(stricter than the design's path tests). Only each run's last handoff is read for `PER UNIT` lines.
"Closed out" means the board state `done`. A merged-PR candidate whose PR is still open is never a
"kept" item, because the stuck-PR item already covers it. A forge failure is reported by its class
alone (`forge: auth`), never with a PR number or message. A `lsof` that lists no processes counts as
unreadable, and the worktree is kept. Sweep state stamps are saved as floats; the loader accepts
them, since a type match would have reset the 60-minute gate and the 30-minute cleanup gap.

Review fixes (same day): status is read with `--untracked-files=all --ignored=matching`; only a
collapsed ignored directory named in the list is disposable, never an ignored file; HEAD must be
the branch on the PER UNIT line; a PR cell is `#n`, a bare number or a PR URL, else no PR; rows with
no PR of their own are counted apart from unpushed work; stuck PRs are keyed by repo and number;
the PR-ref fetch runs with gc and maintenance off and no FETCH_HEAD write.
