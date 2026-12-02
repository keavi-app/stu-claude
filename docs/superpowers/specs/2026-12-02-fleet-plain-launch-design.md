# Fleet from plain words: write the program, check each issue, launch

Status: approach approved by the owner 2026-12-02. Builds on 0.2.26 (standing limits) and 0.2.27
(the quiet report). A three-review self-review (builder check, safety, scope) is reconciled at the
end.

## Problem

Starting a fleet takes two steps that are mostly typing: write a program file and one objective
per issue by hand, then run `/stu:fleet <program path>`. For the common case, a handful of
issues and a few limits, the owner wants one sentence, for example:

    /stu:fleet #123, #124 and #130, one run each. Quota cap 60%, Sonnet for supervisors,
    Opus for judgment, keep 100G free.

The owner also asked for a lightweight check before launch, so a fleet does not spend a
supervisor on an issue that is already fixed or that describes the code wrongly. A fresh run's
first cycle has no premise check of its own, so this is the only check before work starts.

## Goal

One message from the owner writes a valid program, checks each issue, and starts the ones that
pass. Nothing is dropped silently: every issue named ends up started, not started with a reason
the owner sees, or as one numbered ask.

Non-goals: choosing which issues to run; grouping several issues into one run (one run per issue
in this cut); issues outside the home row's repo; editing an existing program from plain words
(limits already change through `board set-limit`); judgment jobs from plain words.

Anti-goals: a launch that silently drops an issue; a check that blocks the issues that passed
while another is still being checked; a default limit the owner was never shown; verifier text
becoming an instruction to a run.

## Approaches

1. **A script writes the files; the check is a board state `next` drives (chosen).** The loop
   launches each issue as soon as its own check passes, and an owner's later "go" on a held issue
   needs no new program.
2. **The coordinator checks every issue first, then writes a program with only the passing
   ones.** No new state, but launch waits for the slowest check, and a held issue the owner later
   approves needs a program edit nothing supports.
3. **The coordinator writes the files itself, or a groom job does.** Format rules in prose turn a
   typo into a startup `BLOCKED`; a groom job costs a judgment seat for issues already filed.

## How it works

### 1. The skill reads plain words

`/stu:fleet` accepts either a program path (unchanged) or words. With words, the coordinator
extracts the issue numbers and any limits, then runs `program new`. It never guesses an issue
number: text it cannot turn into numbers is one question to the owner before anything is written.
A limit with no header follows the 0.2.26 rule (the closest header plus a `## Machine limits`
note).

### 2. `stu-fleet program new`

    stu-fleet program new --issues 123,124,130 [--name NAME] [--quota N%|none]
        [--fable N%|none] [--models LINE] [--disk NG|none]

The limit flags take exactly the values `board set-limit` takes, through the same parser.

- **Reads each issue** (title, state, and whether it is a pull request) from the home row's
  `GITHUB_REPO` through a new `stu-forge` read. A forge failure stops with nothing written.
- **Issues that get no run**, each with one printed line and a line under the program's
  `## Excluded` section: closed, not found, a pull request, or already in another run (an
  objective under `RUN_HOME/handoffs/` for that issue whose `Run state:` is not stopped or settled,
  or a `check: #<n>` line in another program under `RUN_HOME/runs/` whose board row is not `done`).
- **Writes** `RUN_HOME/runs/<name>/program.md`. The default name is `issues-` plus the numbers
  joined by `-` (the first three plus `-and-<k>-more` past three).
- **Writes one objective per issue** at `RUN_HOME/handoffs/<date>-issue-<n>-objective.md` from the
  `handoff-format.md` template: `Mode: plain`, `Cycle cap: 4`, one unit (the issue number and its
  title, with `|` replaced), "What done means" naming the issue, and a scoreboard seeded with
  `Run state: running`, `Cycles used: 0/4`, and the issue in `Units issued` and `Ever issued`.
  Nothing from the issue body is copied in.
- **Every file is created exclusively** (`O_EXCL`); any existing file refuses the whole command.
  On a failure it removes only files this invocation created.
- **Each Runs line** is `- issue-<n>: <objective path> | after: none | resources: none | check: #<n>`.
- **Unstated limits get defaults**, marked as defaults in the output:
  - `Quota cap: 85%` when the config has a `quota_command`, else `none`;
  - `Disk floor: 60G`;
  - `Models: supervisor sonnet; judgment opus; fallback sonnet`;
  - `Owner:` from `stu-env`, `Settle mode: draft`, no `Cycle budget` (the sum of caps).
- Runs `program check` on what it wrote; a failure removes its files and exits nonzero.
- **Prints** the program path, one line per issue with its title (`#123 "<title>": checking`, or
  the reason it got no run) and the header lines.

### 3. The check: two board states

A Runs line may carry `| check: #<n>` (hand-written programs can use it too). Such a run starts in
board state `check` instead of `queued`.

- `next` prints `check <slug> issue #<n> model: <m>`; the coordinator runs `stu-fleet board check-start <program> --run
  <slug>`, which moves it to `checking`, stores a nonce and prints it, the way `board launch`
  does. `next` never prints `check` for a run in `checking`. Check dispatches obey the quota cap and
  disk floor like any dispatch and do not count against `Judgment jobs`.
- The coordinator dispatches one `stu:verifier` per claimed run, in one message, on the model the
  run skill's routing table gives the verifier, with the repo row, the base branch, the issue
  number and the claim "issue #<n>'s described problem exists on the base branch today". It writes
  the return byte for byte with `Write` under the return directory, then runs
  `stu-fleet board checked <program> --run <slug> --nonce <n> --return <file>`.
- `board checked` refuses (13) unless the run is in `checking` with that nonce, so a late or
  duplicate return changes nothing. A coordinator taking over puts a `checking` run whose verifier
  it does not hold back to `check` with `board idle`.
- **Reading the verdict:** the first non-blank line must match
  `^PREMISE (HOLDS|STALE|WRONG|VACUOUS|PARTIAL|UNVERIFIED)\b`, exactly one such line may appear in
  the return, and a `WRONG` must carry its `load-bearing because:` line. Anything else counts as no
  verdict.

  | Verdict | Board | Reported as |
  |---|---|---|
  | `HOLDS`, `PARTIAL` | `queued`; `next` starts it | nothing until `board launch` |
  | `STALE`, `WRONG` | `done`, stop `check: <verdict> <one line>` | `Not started: #124 (<the line>); say go to start it` |
  | `VACUOUS`, `UNVERIFIED`, no verdict | `owner`, stop `check: <one line>` | one ask, `Q<n>: #130 <the line>` |

  Verifier text is never written into the objective: `PARTIAL`'s enumeration stays in the saved
  return, and the run checks its own scope.
- **Owner go or drop:** `stu-fleet board checked <program> --run <slug> --owner go|drop --line
  "<the owner's words verbatim>"`. It refuses (13) unless the run has 0 launches and its stop
  starts with `check:`. Go writes the line to the objective's `## Rulings already given` with
  `(by: owner)` through the existing objective writer, and queues the run; drop leaves it `done`,
  not started. The coordinator never writes the objective.
- **A run that never started** (stop starting with `check:`) does not release its `after:`
  dependents: they go to `owner` with `after <slug> not started`. Its cap does not count toward a
  sum-of-caps cycle budget.
- Checks never wait on each other: each run queues as soon as its own return is recorded.

### 4. What the owner sees

The first reply is the program path, one line per issue with its title (checking, or why it got no
run), and the limits in force with defaults marked. From then on, outcomes come only through
`report`: a new `Not started:` category (kept out of `Done:`), check asks as numbered asks, and
starts as today.

### 5. The run skill: an objective written for it

A supervised run given an objective file that has never run (no handoff for its slug, `Cycles
used: 0/<cap>`) starts as a fresh run at step 4: the objective and unit list already exist, so it
dispatches cycle 1 with `HANDOFF: NONE` and no premise check. Groom-fed objectives already rely on
this; the rule is now written down.

## Files touched (estimate)

`scripts/stu_fleet.py` (`program new`, the `check:` field, the `check` and `checking` states,
`next`, `board check-start`, `board checked`, the `Not started:` report item, `after:` and budget
handling) and its tests; `scripts/stu_forge.py` (an issue read); `skills/fleet/SKILL.md`
(plain-words startup, the check lines, the first reply); `skills/run/SKILL.md` (section 5);
`docs/fleet-design.md`; README, CHANGELOG, version 0.2.30.

## Left to the builder

Exact output wording, the forge read, tests with a faked forge in the style of 0.2.28 and 0.2.29.

## Reconciliation of the self-review (2026-12-02)

The first draft had no in-flight marker for a check, so `next` would have re-dispatched a verifier
every pass and a late return could flip a live or dropped run; it now claims with a nonce. It wrote
`PARTIAL`'s enumeration into the objective as a ruling, which would let issue text steer a run; it
no longer writes verifier text anywhere. It reported not-started issues as `Done:`; they now have
their own category and stay overridable. It had the coordinator write the objective for an owner
"go", which the fleet skill forbids; the script writes it. It also gained: exclusive file creation,
duplicate-run detection, titles on every line, pull requests refused, `after:` not released by a
run that never started, the verifier given its repo row, and the run-skill rule for a pre-written
objective.

Calls made without the owner: the defaults stay as shown to the owner (a reviewer suggested no
quota cap or disk floor by default); `VACUOUS` and `UNVERIFIED` stay a numbered ask as approved;
`STALE` and `WRONG` stay "not started" but can be overridden with one word; the verifier runs on
its routing-table model (Sonnet), not the judgment model.
