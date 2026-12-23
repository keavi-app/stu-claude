# Stu fleet mode and judgment seats

Status: design, partly built (S1 to S11 and S12a). Base: the 0.2.2 line. The owner's decisions are listed
under "Decisions". The nesting spike (S3) chose subagent supervisors, with two binding changes for
S8; findings in `design-rationale.md`, "Fleet nesting spike".

## Outcome

The owner stops typing `/stu:run` and `/stu:settle` once per cycle. One coordinator session runs
several objectives, relaunches them when they stop, and brings the owner one brief per wave that
they answer in a line. The owner still rules on everything the settle skill reserves for the
owner.

## Why

Evidence is one project's coordinator sessions over roughly two weeks of daily use.

- On the heaviest day the owner opened 11 `/stu:settle` and 9 `/stu:run` sessions by hand. Most
  settle answers were one word.
- Coordinator sessions the same week made 25 dispatches on 8 prompts, and 7 on 1.
- That saving is real but overstated. The owner also chased two stalled runs, and on the one
  parked question walked through in detail, chose differently from the recommendation. Their
  delegations ("you can decide") came after they saw each batch; they were not standing.

So the cost to remove is the typing and the session-juggling, not the owner's judgment.

## Shape

| Layer | Runs as | Holds | Model |
|---|---|---|---|
| Coordinator (`/stu:fleet`) | the main session, interactive only | the fleet board | the run skill's supervisor model |
| Supervisor (`/stu:run`) | background subagent, one per objective (spike: go) | the unit scoreboard | unchanged |
| Orchestrator | subagent of the supervisor | briefs and cycle state | existing table |
| Workers | subagents of the orchestrator | one brief, one diff | existing table |

The supervisor layer stays rather than folding into the coordinator: it keeps every cycle return
out of the coordinator's context, which is what lets one coordinator hold several runs.

**Fallback if the spike had failed** (it did not: see "The nesting spike"; kept as the binding for a runtime without nested agents). The coordinator launches each supervisor as its own top-level
headless session instead of a subagent, and reads only its board line and final return. The
program file, board, budget, merge hold and settle brief are unchanged. Three operations change
binding, and one rule weakens:

- **Wait** is the process exiting or its return file appearing, not a completion notification.
- **List live descendants** is not available: the coordinator cannot see a headless session's
  subagents. Liveness becomes the session's process plus the age of its transcript's last write.
- **Stop** is a signal to the session's process.
- **The idle-tree check before a relaunch** becomes "process gone, or process alive with no
  transcript write for longer than the deadline, then stopped". That is weaker: a supervisor
  waiting quietly on a long child looks the same as a hung one. So in the fallback, a relaunch on
  the quiet rule goes in the brief instead of happening on its own.

## The nesting spike (done: S3, go)

Answered 2026-11-12; findings in `design-rationale.md`, "Fleet nesting spike". The questions as posed:

The subagent-supervisor shape assumes harness behaviour that Stu's own docs call unreliable or
unobserved. One throwaway run, with a toy objective, answers these:

1. Does a subagent supervisor's deadline timer wake it, and can it re-arm one? The timer maximum
   is 2 hours against supervisors that ran 4 to 7.
2. At depth 3, where do completion notifications land: the supervisor, or the coordinator?
3. Does `ListAgents` from the coordinator show a supervisor's children, so an idle-tree check is
   possible?
4. Can a supervisor measure its own context? `scripts/ctx.py` picks the transcript by session ID
   and skips sidechain records, so `stu-ctx` would report the coordinator's context.
5. Does the turn guard find the right transcript for a nested agent?
6. What cache lifetime does a subagent supervisor get? The content lint forbids the 1-hour
   `cacheTtl` outside the orchestrator.

Output: a short findings section in `design-rationale.md`, and a go or no-go on the subagent
shape.

## The program file

`/stu:fleet <program path>`. Rules for every workstream live here once and are read by path.

```
# Fleet program: <name>
Owner: <name>
Max live lanes: <n>            (optional; overrides the config default)
Cycle budget: <n> | none      (optional; see "Budget")
Judgment jobs: <n> | none     (optional)
Stop at: <time> | none        (optional)
Settle mode: draft | auto-narrow
Merge lock: on | off          (optional; default on, see "Merge hold and lock")
Quota cap: <n>% | none        (optional; week's usage, read by the config's quota_command)
Fable cap: <n>% | none        (optional; the Fable pool's week)
Models: supervisor <m>; judgment <m>; fallback <m>   (optional; m: opus | sonnet | fable | inherit)
Disk floor: <n>G | none       (optional; free space on the run home's volume)

## Runs
- <slug>: <objective path> | after: <slug or none> | resources: <names> [| lanes: <n>] [| check: #<n>]

## Judgment work
- <slug>: <groom | audit | design> | scope: <one line> | output: <path> | feeds: <run slug or none>

## Excluded (owned by peer sessions)
## Machine limits
## Fleet board        (coordinator writes)
```

The merge hold is not a section of this file; it lives in its own file (see "Merge hold and
lock"), so a merge gate that has no program path can still read it.

- The program's `Merge lock:` line is checked against the Stu config's `merge_lock` at startup and
  never overrides it: a gate reads only the config, so a disagreement stops the coordinator rather
  than being ignored. The line defaults to on while the config key defaults to off.
- The cycle cap stays in each objective, which owns it. A fleet objective with no `Cycle cap:`
  is a startup stop.
- `resources:` names what actually conflicts: worktrees, databases, simulators, device runners,
  and migration numbers.
- The cap counts lanes, not supervisors. An `overnight` supervisor with three lanes counts three.
- `| lanes: <n>` on a Runs line declares the run's lanes (positive integer). A run's lane count is
  the larger of the declared number, the objective's counted `Lane:` headings, and 1, so an
  overnight objective that has not written its lane blocks yet cannot make `next` over-start.
  `program check` blocks an objective whose header says `Mode: overnight` without it, and a
  `plain` objective that declares anything but 1. Lanes are declared in the program, never in
  the objective. `fleet` is reserved as a run slug.
- The lane cap is `fleet_max_lanes` in the Stu config, default 4, and a program may override it.
  It has no hard ceiling: a team on an unmetered plan, or a week with spare quota, raises it.
  The effective cap is the lower of the configured value and any concurrency limit the runtime
  itself reports. Resources still gate: two runs naming the same resource never run together,
  whatever the cap.

## The coordinator

It dispatches, watches liveness, relaunches, assembles the brief, and reports.

- **Board, on disk.** One line per run: state, cycles and launches spent, last handoff path,
  last stop condition. A fresh coordinator resumes from the file alone.
- **Budget.** See "Budget" below. A settle never resets it. The owner decides every change to it;
  the coordinator applies the owner's yes with `board set-budget`.
- **Liveness.** A notification without the return schema is interim: one line, no action. A
  relaunch happens only after the deadline, an idle-tree check, and an explicit stop of the old
  supervisor. Never two supervisors on one unit list.
- **Relaunch without a settle** only for a self-stop on context or growth (condition 6, or a
  `self-stop:` lane), or a cycle cap hit with units left (condition 10). Today's count rule does
  not fit the cap-hit case: a clean cap hit ends `settled <date> — nothing to settle`, and Resume
  continues the count, so a relaunch would start exhausted. Supervised mode (S8) therefore adds one
  explicit rule: a relaunch by the coordinator writes `Run state: fleet-relaunch <date>`, and a
  run resuming from that state starts at `0/<cap>`. The objective's cap becomes per launch, and the
  fleet's cycle budget bounds the total. The coordinator edits an objective's cap only through
  `board set-cap`, on the owner's explicit yes. With no
  cycle budget room left, a cap hit goes in the brief. Under the default budget (the sum of the
  runs' caps), the only room a cap-hit relaunch has is cycles other runs left unspent; a program
  that wants cap-hit relaunches as a matter of course sets a larger budget or `none`.
- **Stops that go straight to the owner**, never relaunched or settled around: conditions 4, 7,
  8, 9 and 11 of the run skill (non-convergence, a guard would have to be weakened, a command
  that failed twice, a wrong premise, missing durable state).
- **What it reads.** Board lines, return schemas, the verifier's verdict on each ruling, and the
  brief it sends. Not diffs, logs or reports; a fact it needs goes to a `stu:verifier`.
- **Handoff** to a fresh coordinator at 120k, at a wave boundary.
- **Coordinator death** is not detected by anything. The board makes resuming cheap; noticing is
  still the owner's. Stated here so it is not assumed away.
- **Main checkout.** Never written.

## The quiet report

The coordinator tells the owner only what a script decides. `stu-fleet report` prints what is new
since the last batch the coordinator confirmed: units that landed (the scoreboard's `Merged:`), units
ready but not merged (`Readied:` less `Merged:`), units finished another way (any other `Closed:`
unit the owner did not drop), runs done, one `Limits:` line, and `Open for you:`. A heading prints
only with content, and with nothing new it prints `report: nothing` and the coordinator says
nothing. There is no wave report or status message: board lines, lanes, waits, relaunches and
deadlines stay with the coordinator, and `board show`, `spend` and `actuals` run only when the
owner asks.

- **Asks.** Every open ask is numbered `Q<n>`; the number is permanent and never reused. Asks come
  from `next` (a drafted brief, a verdict job, an `owner` or `owner job` line; runs stopped by one
  limit, or jobs paused by one limit, are one ask) and from `ask add`, which the coordinator runs
  first whenever something needs the owner that the board does not list: a refusal, a `BLOCKED`
  return, a reply it cannot map to one question. The first ask is shown in full, the rest by title,
  `ask add --key verdict:<slug>` or `--key brief:<slug>` attaches text to the board's own ask (same number), and a reply that holds a `Q<n>` token is `BLOCKED` by `answer`.
  `1`, `2` inside a brief stay that run's own item numbers.
- **Sent means emitted.** `report` ends with `batch: <id>`; the coordinator sends the text, then
  `report --sent <id>` confirms exactly that batch and writes its limit notices to the fleet line. A
  crash between leaves the batch unconfirmed, so it prints again headed `May repeat an earlier
  message.`: a message may arrive twice, an item is never lost. A crash before `ask add` can still
  lose an ask.
- **Limits.** Cycle and judgment notices at 80% and 100%, Stop at, the Fable cap, a failed quota
  reading, a quota or disk hold and the merge hold are each reported once; a hold is reported again
  after it clears and returns. `push: yes` marks a new ask or a 100% limit, a hold or Stop at.
- **State** is `<program>.report.json`, written atomically under the program lock. Unreadable is
  exit 3, never "nothing to report". A run the file does not know takes its scoreboard as a silent
  baseline (so old landings are not announced), and `board launch` seeds one.

## Budget

### What was measured

Five coordinator sessions over two days, from the subagent transcripts: 30 run launches that
reached an orchestrator, 75 orchestrator cycles, 872 agents in all.

| Per orchestrator cycle | Low quartile | Median | High quartile | Max |
|---|---|---|---|---|
| Output tokens | 51k | 89k | 122k | 263k |
| Cache-read tokens | 6.8M | 13.1M | 16.7M | 40.3M |
| Agents | 6 | 9 | 11 | 18 |

- **Cycles are the unit of spend.** Cost per cycle varies about 2x around the median, with a
  tail to 3x. Nothing else Stu can count tracks spend as well.
- **Launches are not spend.** 12 of 30 launches ran a single cycle and together made 8.5% of run
  output. A launch that does nothing costs a skill load. A launch count is a loop guard only.
- **The supervisor layer is cheap.** Supervisors' own turns were 5.9% of run output.
- **Judgment work is a quarter of the total.** 60 audit, groom, settle and deploy jobs made 2.8M
  output tokens against 8.2M for the runs. A cycle budget alone misses it.
- **Scale.** One coordinator ran 8 to 26 cycles in a day. All five together ran 75.

Not measured: what a cycle costs as a share of a plan's weekly limit. Nothing in the transcripts
reports quota, the limit weighs models differently, and the top model has its own allowance.
Stu cannot read remaining quota today, so a budget stated as a percentage of the plan is not
buildable.

Model mix, checked against each dispatch: the sonnet seats that ran on opus were all explicit
escalations. 16 of 183 implementers and 5 of 115 reviewers ran on opus, and every one was
dispatched with `model: opus` and an `ESCALATION:` line, as the orchestrator's rules require.
11 of the 16 were in one run. So the routing table held; a cycle budget should expect roughly
one implementer in ten to escalate, more on high-stakes work.

What did leave the table: 2 orchestrators and 9 verifiers or reviewers ran on the top model, all
under coordinators told to use it freely. Also, 12 orchestrators were dispatched by a supervisor
with no `model` passed, which the run skill counts as a skipped check on cycle 2 or later; which
cycle each was has not been checked.

### What the budget is for

Four different needs:

1. **A ceiling that survives settling.** The cycle cap is per run; since S16 a settle no longer
   resets it, but a coordinator relaunch (`fleet-relaunch`) does. In an
   ordinary week something has to say "this fleet may spend this much, total".
2. **A loop guard.** A run that relaunches without closing anything.
3. **A deadline.** Three of the big sessions were the opposite of a ceiling: spare quota and a
   reset hours away. The constraint there is the clock and the machine, not tokens.
4. **A cap on the top-model allowance.** Judgment jobs draw on a separate, smaller pool. Stu
   cannot read that pool, so the judgment-jobs count below is the proxy for it.

A team with unmetered tokens needs only the loop guard.

### Design

Every limit is optional, and they are separate:

- **`Cycle budget: <n> | none`.** Counts every orchestrator cycle of every run. When absent, the
  default is the sum of the runs' own cycle caps: the fleet may spend what the objectives already
  authorise, once, and a settle reset cannot exceed it. `none` removes the ceiling.
- **Loop guard, always on.** A run with two consecutive launches that close no unit stops and
  goes in the brief. This replaces a launch count; it cannot be configured off.
- **`Judgment jobs: <n> | none`.** Counts groom, audit and design dispatches, continuations
  included. Settler drafts are not counted: they are small (10k to 30k output each) and bounded
  by the number of stops. Default `none`.
- **`Stop at: <time> | none`.** No new dispatch after this time; cycles in flight finish. For the
  spare-quota case, set this and `Cycle budget: none`, and raise the lane cap.
- **Standing limits: `Quota cap`, `Fable cap`, `Models`, `Disk floor`.** At the quota cap or below
  the disk floor `next` holds new starts, relaunches and judgment work (live supervisors finish;
  usage can overshoot by about one cycle per live run). At the Fable cap seats set to `fable` or `inherit` use
  `fallback`. `next` prints the model on every launch and judge line. A failed quota reading
  carries on, and `report` says so once. Each reading is appended to `<program>.limits.log`. The owner says a
  rule once; the coordinator writes it with `board set-limit`.
- **Paid API spend** stays where it is, as a dollar line in the objective that incurs it.

At 80% of any limit `report` says so once. At 100% it dispatches nothing new, lets cycles
in flight finish, and reports. It never raises a limit on its own: `board set-cap` and
`board set-budget` apply a raise only on the owner's explicit yes, and `board launch` and
`board relaunch` refuse while the run's previous supervisor tree has a live agent.

**The board records actuals** per run and for the fleet: cycles, launches, agents, output
tokens, and turns by seat and model, read from the transcripts by a script. That is what makes
the next budget a number chosen from evidence, and it shows the escalation rate and any seat
running off its routed model without a transcript dig.

Planning figures until there is more data: a cycle is about 90k output tokens and 9 agents; a
six-unit lane took 4 to 9 cycles, so one pass of four lanes is 16 to 36 cycles. The busiest
single coordinator ran 26 in a day.

## Settling

### Draft mode (default)

When a run stops with parked questions, a `stu:settler` drafts a ruling for each, with a
recommendation, a reversal line, and any deploy precondition. A `stu:verifier` checks each
drafted ruling against the project guide and the spec it touches. The coordinator batches them
into one brief per wave:

```
Run <slug>: 4 rulings drafted
1. <question in plain language> -> recommend <x>. Reverses if <y>.
2. ...
Answer: fine | reverse 2, 5 | talk about 3
```

On "fine" the settler writes the rulings and the run relaunches. Other runs keep moving while a
brief is open. This is the settle skill's existing skim-list shape, moved from one session per
objective to one brief per wave.

`stu-fleet` holds the state this needs, so the coordinator edits no scoreboard. `board draft`
records the settler's drafted return against a `settle` run (`next` then says `brief <slug>`);
`brief` prints every recorded draft as one block, hiding items already written; `answer` splits
the owner's reply into per-run segments and checks the item numbers; the settler's write mode
returns a `WRITTEN` block and `board settled` applies it: it moves `unpark` and `drop` units on
the scoreboard, refuses an `add` (new units need the interactive `/stu:settle`), writes `Run
state:`, and requeues the run once no question is unanswered (`done` instead when no unit is left
outstanding, parked or waiting, as for a finished run that only had `[skim]` decisions to show). A partial answer leaves the run in
`settle` with its draft, and `next` asks for the brief again. Between those calls the ids already
named by `unpark` and `drop` live in the sidecar `<program>.settle.json`, cleared when the draft is
replaced or the settle finishes.

### Auto-narrow mode (opt-in per program)

The settler may apply a ruling without waiting only when all hold: the question is row 7 of the
park-or-decide table ("anything else": implementation approach, wording inside an approved
surface, order of work), which the settle skill already decides without asking; the verifier
passed it; it amends no spec, public
API contract or project-guide rule; and it carries no deploy precondition. Everything else is
drafted for the brief as above.

### Always the owner's

- Rows 2 to 6 of park-or-decide: accounts and production, core semantics, visual calls,
  user-visible surfaces, dropped scope.
- Whether a question is a stop-condition-2 disagreement (two sources of truth the project guide
  says never to pick a side on). The settler flags the candidate and the owner rules. In the evidence, a settler
  reclassified two such questions away on its own; that is the failure this row prevents.
- Any reversal of an earlier ruling, including a settler's.
- Promoting an observation-ledger entry to an issue, unless the program opts in.

### Writes

- A settler ruling is marked as the settler's in `Rulings already given`, so a later reversal is
  detectable.
- `## Decisions reviewed` records only what the owner saw.
- The settler never edits the scoreboard, `Readied` entries or any field `stu-run-check` reads.
  Two settlers did this by hand to get past the checker.
- A ruling's deploy precondition is written to the merge hold, not to a notes file. One such
  note was missed and the change reached a deployed environment first.
- The coordinator, not the settler, writes `Run state:` for a supervisor found dead.

## Judgment jobs on the board (S12a)

Each `## Judgment work` line is a job with one job line on the board (v5), after the run lines
and before the fleet line, in Judgment work order:

```
- job <slug> | state: <queued|live|verdict|owner|done> | dispatches: <n> | output: <abs path|none> | stop: <none|one line>
```

A v4 board (no job lines) reads as every job `queued`, dispatches 0; the next write emits v5.
Commands: `board judgment --job` (queued -> live), `board judged --job --return` (live -> done,
owner, verdict, or queued on a usage limit), `board verdict --job --line [--done]` (verdict ->
done or queued), `board requeue --job` (owner -> queued), `board idle --job` (live -> owner).
`next` prints `judge <slug>`, `wait <run> — fed by <job> (<state>)`, `owner job <slug> — <reason>`,
`verdict job <slug> — <output>`, `live job <slug>`, `done job <slug>`. The return schemas are in
`skills/run/handoff-format.md` sections 6 and 7.

Decisions taken in S12a, each with what would reverse it:

1. **One job line per Judgment work line.** A job slug equal to a run slug, or `fleet`, is a
   `program check` problem. Reverses if jobs need their own section or several dispatch records.
2. **`feeds: <run>` means the job writes that run's objective file** at the Runs line's path, and
   the run waits for it. `program check` reports `objective pending (fed by <job>)` as info; `next`
   prints `wait` until the job is done, then applies every objective check, else `owner <run> — fed
   by <job>, objective missing or invalid: <detail>`. A job never edits an existing objective or
   scoreboard. Reverses if owners want a groomer to extend a live run's units; that would go
   through `add` in `/stu:settle`, not here.
3. **`next` prints `judge <slug>`** for each queued job when judgment jobs are not spent and Stop
   at has not passed, else an `owner job` line. Jobs take no lane and name no resources. Reverses
   if a seat starts needing a worktree.
4. **`board judgment` requires a queued job** and moves it to live, counting one dispatch and one
   judgment job. Reverses if a job should be dispatchable while live (parallel seats).
5. **`board judged` validates the return and folds it**: groomer DONE -> done, SPLIT -> owner,
   designer READY -> verdict, BLOCKED -> owner, a usage-limit BLOCKED -> queued with stop `usage
   limit` and every queued job prints `owner job` until the owner lifts it (the Cap fallback; tell
   the owner once). A fed job's DONE must list the fed objective. Reverses if a usage limit should
   hold only the seat kind that hit it.
6. **`board verdict` appends the owner's line, dated, to `<output>/VERDICT.md`** before it moves
   the job (a crash duplicates a line, never loses one); `--done` -> done, else queued for the next
   round. A design job loops round by round, one judgment-job count per round. Reverses if rounds
   should not count against the judgment limit.
7. **`board requeue --job`**: owner -> queued, and verdict -> queued (an escape hatch for a job
   whose round cannot take a verdict; output kept). `board judged` also refuses a designer READY
   whose OUTPUT is not an existing directory, so a job never reaches an unusable verdict. It also lifts a usage-limit pause: on a queued job
   whose stop is `usage limit` it clears the stop. (Decision 5 returns the job to queued, so
   without this the pause could never be lifted.) Reverses if the pause should lift by itself on a
   later dispatch.
8. **`board idle --job`**: a live job whose seat was found idle and stopped -> owner, stop `idle;
   stopped`. Seats are never relaunched automatically. Reverses if a seat is cheap enough to retry.
9. **`next` prints `verdict job <slug> — <output>`** for a job in verdict, so the coordinator can
   find the round to put before the owner. Reverses if the wave brief should carry it instead.

## Decisions taken after the first fleet trial (S15)

One groom job fed one run of three units; it ran end to end and showed one silent loss and three
rough edges. Decisions, each with what would reverse it:

1. **A finished run whose handoffs carry `[skim]` decisions reaches the owner.** The run skill
   writes `Run state: stopped` for such a run (the settled rule needs zero `[skim]` lines), so
   `STU-RUN: DONE` now takes `NEXT: settle` when `PARKED > 0` or `RUN-STATE` starts with
   `stopped`; `NEXT: none` stays for `settled` and `waiting-on-human`. The run goes
   `record` -> `settle` -> draft -> brief -> answer -> `board settled`, with zero parked questions.
   Before this, `DONE` required `NEXT: none` unless something was parked, so the board marked the
   run `done` and the owner never saw the decisions. **Reverses** the earlier rule (S12a and
   before) that a DONE return with nothing parked says `NEXT: none` whatever `Run state:` says;
   it reverses if skim decisions are surfaced some other way, such as a coordinator reading the
   last handoff (which the coordinator never does).
2. **`board settled` ends a run with nothing left to do in `done`, not `requeued`.** When no unit is
   Outstanding, Parked, Waiting or Awaiting approval in any lane after the write, relaunching would
   spend a cycle on nothing. Its last line is `done <slug>`. Reverses if a settled run should
   always get one more cycle to pick up the owner's rulings.
3. **`board show` prints `  wait: fed by <job> (<job state>)` under a queued run held for a
   feeding job.** Display only: the stored board line and its format version do not change, and
   `next` is unchanged. Reverses if the hold should be a board state of its own.
4. **The fleet skill states each seat's dispatch lines verbatim**, and a content-lint check
   compares them to the agent files. **Coordinator-saved returns** go under
   `RUN_HOME/runs/<program name>/<slug>/`, so two programs reusing a slug cannot collide.

## Decisions taken after the third fleet trial (S16)

1. **An unanswered owner question holds its unit.** A questions-file entry on park-or-decide row
   2-6 keeps its unit in `PARKED_IDS` and out of every arming field until settle answers; the run
   may build the PR ahead but never gates it, and `stu-run-check` blocks a violation
   (`owner-question-not-held`). There is no non-blocking owner question. The Stu config's
   `owner_hold` (`owner-only` default, `any-question`, `none`) sets which entries hold. Owner:
   `skills/run/handoff-format.md`, section 3. Reverses if held units cost more than a ruled-after-merge
   change does, which `none` already allows per family.
2. **A settle does not reset the cycle cap.** Trial 3's undo-bar-spec (`Cycle cap: 2`) ran one cycle,
   settled, and the relaunch counted from `0/2` (any `/stu:settle` line reset the count), so the
   board showed 3 cycles. Resume now continues from `Cycles used:` in every state but
   `fleet-relaunch`, and `resume_count` agrees, so the board's `from` matches. Reverses if a settle
   should grant a fresh cap; that would then be counted against the cycle budget explicitly.

## The sweep (0.2.28)

`stu-fleet report` starts `stu-fleet sweep <program>` as a detached child when the last sweep
finished more than 60 minutes ago and none holds `<program>.sweep.lock`; `report` never waits. The
sweep removes a worktree only if it is a path on a run's last handoff `PER UNIT` line, the run is
`done` on the board, the path is a linked worktree inside the worktrees directory, the PR is merged
from the worktree's own remote and its head commit equals or contains the worktree's `HEAD`, `HEAD`
is a branch with no rebase, merge or cherry-pick in progress, nothing was touched for six hours, no
process has its working directory inside (`lsof`, read again right before removal), it is not
locked and has no submodules, and `git status --ignored` shows no ignored file and only ignored
directories with disposable names. It never
uses `--force`, `prune` or branch deletion. It also reports (Limits items, each once, never
`push: yes`): PRs stuck for a day, a ledger inbox grown by another hundred entries, worktrees kept
for over a week, and a failure that repeated three sweeps. Below the `Disk floor:` it runs the
`cleanup_command` Stu config key (run from `RUN_HOME`, so it needs absolute paths or must locate the
project itself) at most every 30 minutes with a timeout; `cleanup_disposable`
adds names to the ignored directories a removal may delete. State is `<program>.sweep.json`, the log is
`<program>.sweep.log`. The full design is `docs/superpowers/specs/2026-12-01-fleet-wave-cleanup-design.md`.

### Handed-over PRs (0.2.41)

On a row with `merge_command`, a PR can wait for the owner's approval in an outside tool after its run
is `done`. `next` therefore runs the `handed-over` check for every `done` run before it decides. A run
with a PR that was approved, or merged at the SHA the gate passed, goes to `relaunch` with the stop
`handed over: <ids>`, under the usual lane and budget limits, and the loop guard counts closing those
units again as progress. Runs with no such PR cost no forge call. Nothing polls: with every run
finished, the owner's resume does it.

### Issue epics (0.2.29)

Off unless the Stu config sets `epic_label` (family-only; `issue_project` optionally names the board
new issues belong on), and then only against the home row's `GITHUB_REPO`. The sweep reads the open
issues carrying the label with `stu-forge epics` (GraphQL, sub-issues read to the end; a count the
forge reports that disagrees with the sub-issues read is a partial read, never a guess). It closes an
epic only when it has at least one sub-issue, every sub-issue is closed, neither the epic's
`updatedAt` nor any sub-issue's `closedAt` is under 6 hours old, and it has no `keep-open` label (matched in
any case; a label list that was not read to the end counts as `keep-open`). An epic that was ever reopened
by a person, or that already carries a comment starting `Closed by the fleet sweep:`, is never closed or
commented on again: reopening it (or labelling it `keep-open`) keeps it open for good. An open epic that
carries the sweep's comment is reported as `Epic #n: commented but close failed`. Immediately before
commenting, the sweep reads that one epic and all its sub-issues again and re-runs every test; any change
keeps it open until a later sweep. It closes as completed when any sub-issue was closed as completed, else
as not planned, and the comment says which; a sub-issue in another repository is named `owner/repo#n`.
`stu-forge epic-close` comments first and closes second; a failed comment means no
close, and a failed write counts toward the `Cleanup failing` streak. The sweep resolves the home row's
repository itself, whichever row it was started from. At most 10 close per sweep, each
is logged to `<program>.sweep.log`, and the report says `Epics closed: #a, #b` for a day so the owner
can reopen one. A nested epic closes on a later sweep than its children. Separately, `stu-forge
unfiled` finds open issues from the last 7 days with no parent epic (epics are exempt from that test)
or, with `issue_project`, not on the board; the report carries one item, `Unfiled issues: <n> (#a, #b,
#c +k more)`, said again only when the set gains an issue, never `push: yes`. Stu files and moves
nothing itself. Design: `docs/superpowers/specs/2026-12-02-fleet-epic-cleanup-design.md`.

## Starting from plain words, with a check (0.2.30)

`stu-fleet program new --issues N,N [limit flags]` reads each issue from the home row's repository
(`stu-forge issue-info`), writes `RUN_HOME/runs/<name>/program.md` and one objective per issue
(`Mode: plain`, one unit, cap 4, nothing from the issue body), and prints the first reply. Every file
is created exclusively; a closed issue, a pull request, a missing issue or one already in another run
gets no run and a line under `## Excluded`. An existing objective frees its issue only when its run
stopped with a DONE line or never started; any other state, or a board row not done, keeps it claimed.
The program carries a `Merge lock:` line matching the config's `merge_lock`. Unstated limits get
defaults, marked as such.

A Runs line may carry `| check: #<n>`. That run starts in board state `check`, not `queued`. `next`
prints `check <slug> — issue #<n> | model: sonnet` (a fixed constant, the verifier's routing model);
`board check-start` moves it to `checking` with a nonce; the coordinator dispatches a `stu:verifier`
and `board checked --return --nonce` reads the verdict. `HOLDS` and `PARTIAL` queue the run. `STALE`
and `WRONG` end it `done` with stop `check: ...`, reported once as `Not started:` and never under
`Done:`. `VACUOUS`, `UNVERIFIED` or no verdict is a numbered ask. `board checked --owner go|drop`
overrides, only for a run with no launches and a `check:` stop; `go` writes the owner's words to the
objective's rulings through the script. A run that never started does not release its `after:`
dependents (they go to the owner) and its cap does not count in a sum-of-caps budget. A drop sets the stop to
`check: dropped by you` and is reported once, with no offer to start it. `requeue` refuses a run stopped at its check; use `checked --owner`. A check obeys `Stop at:` and the cycle budget like any dispatch. Checks never wait on each other, and verifier text is never
written into an objective.

## A one-run program from an existing objective (0.2.32)

`stu-fleet program new --objective <path> [--lanes N] [--name NAME] [limit flags]` writes
`RUN_HOME/runs/<run slug>-fleet/program.md` with one Runs line for an objective that already exists
under `RUN_HOME/handoffs/` and has a scoreboard `Run state:`. The objective is never written, and the
line has no `check:` field (the coordinator wrote the objective from a conversation, not from an
issue). It refuses a finished objective, one another program's not-done run already holds (compared
by resolved file, so a symlink is the same objective), a program that names the objective but fails
program check, and any unreadable program: it cannot then rule out a second supervisor. The run skill's coordinated mode
uses it: a `/stu:run` started in a session that already holds a conversation coordinates instead of
supervising. The coordinator asks for `/compact` at the hard band rather than handing off.

## Merge hold and lock

Stu serialises merges inside one supervisor. A fleet has several, merging into a base branch
that may deploy unpinned. In the evidence, a peer session's hold request reached one
orchestrator after two PRs were already armed.

One file under the run home holds both, so a gate with no program path can read it. Both are read
from disk at the gate, so they do not depend on a message reaching each layer.

- **One writer at a time.** Every change to the file (setting or clearing the hold, taking or
  releasing the lock) happens under an exclusive file lock held by `stu-fleet`, so the reads and
  writes below are ordered, never interleaved.
- **Hold.** Any session or the owner sets it with a reason, through `stu-fleet hold`. A gate
  refuses while it is set.
- **Lock.** One PR at a time between label and landing, across the fleet. Before it labels or
  merges, a gate asks `stu-fleet` for the lock. In one locked step `stu-fleet` refuses if the hold
  is set or the lock is held, and otherwise records the PR, head SHA and time as the lock holder.
  The gate labels only after that step succeeds. This serialises landings, not just labelling, and
  it closes the race between reading the hold and labelling: a hold set after the lock is taken
  finds that PR recorded as the holder. The label or merge itself runs inside a second locked step
  (`stu-fleet lock arm`, `lock merge-at`) that re-reads the hold and the holder, so a hold and its
  revoke that both finish between the take and the label refuse it. `lock take` gives a new token
  each time; acting and a gate's own release need it, so two gates on one PR are never confused.
- **Disarm on hold.** Refusing new labels does not stop a PR already armed: under label-handoff
  the gate labels and an auto-merge actor merges later. Setting the hold returns the lock
  holder, if any, as the one PR to disarm. Disarming is not reimplemented in `stu-fleet`: the
  coordinator dispatches a `stu:merge-gate` in a new revoke-only mode for that PR, which runs the
  gate's existing "Revoke a claim" sequence (stop the daemon if it is acting, then
  `stu-forge disarm`). A peer session that sets the hold without a coordinator gets the PR number
  back and is told to dispatch the same revoke. Releasing the hold re-arms nothing: the PR goes
  back through a fresh gate dispatch at its current head. A PR that lands before the revoke is
  recorded as landed-during-hold, never hidden.
- **Release.** Under `completion: merged` the gate's landing confirmation releases the lock.
  Under `completion: ready` no later gate confirms a landing, so release is by observation: before
  taking the lock, any gate, and `stu-fleet next` on every coordinator wake, checks the holder on
  the forge and releases it when the PR has merged or closed, or its label is gone. Landing
  throughput is then one PR per auto-merge cycle plus the gap until the next gate or coordinator
  wake notices. That is the price of serialising landings into a base branch that deploys
  unpinned; a program whose base does not deploy on merge may turn the lock off.
- **With the lock off**, the hold still makes every gate refuse to label or merge, but no armed
  PR is recorded, so setting the hold disarms nothing: a PR labelled before the hold may still
  land. A program that needs a hold to stop armed PRs keeps the lock on.
- **Stale lock.** A lock older than the run deadline with its PR still open and labelled goes in
  the brief; nothing clears that one on its own.

## Judgment seats

A `judgment_model` key in the Stu config names the model. This adds a row to the routing table,
which is itself a check, so the row and its lint land together.

| Seat | Agent | Job | Ends in |
|---|---|---|---|
| Settler | `stu:settler` | Drafts rulings for one stopped objective | a ruling list for the brief |
| Groomer | `stu:groomer` | Turns an audit, epic or ledger batch into groomed issues and objectives | issue numbers, objective paths |
| Auditor | `stu:groomer`, `audit` scope | Tries to break a stated invariant | a report, filed issues, ledger entries |
| Designer | `stu:designer` | One decision-ready design round | an image set or spec, then stops |

Coordinator and supervisor do not read `judgment_model`; both are relays and keep the model the
run skill already gives the supervisor, even when the two keys name the same model.

Context discipline, since nearly every agent in one wave of judgment work hit its context
ceiling in under 20 minutes: a scope it can finish; locating goes to `stu:scout` and claim checks
to `stu:verifier`; the report is written as it goes with a "not reached" list; each seat has a
turn-guard band. The groomer splits an oversized scope and returns the split for parallel
dispatch.

Cap fallback: when a judgment dispatch fails on a usage limit, groom, audit and design work
pauses and the coordinator tells the owner once. A settler falling back to a lower model may only
draft, never auto-apply. Nothing redeems a usage-limit reset on the owner's behalf.

Design rounds always end in something to look at and wait for the owner's verdict.

## Built for a second runtime

Codex support is not in the first build, but adding it must be a binding, not a refactor. Stu
already has the pattern: canonical skill text states the contract, `codex/runtime.md` binds it
to Codex operations, and the adapter renders canonical text live and fails closed on drift.
Fleet follows it from the first PR.

- **State and rules live in files and scripts, not in tool calls.** The program file, board,
  merge hold, budget accounting, loop guard and the relaunch decision are plain files plus one
  `stu-fleet` script (`board`, `spend`, `hold`, `next`). Both runtimes call the same script, so
  the logic exists once.
- **The skill names seven operations and nothing runtime-specific outside them:**
  1. launch a supervisor;
  2. dispatch a seat agent (settler, verifier, groomer, designer, scout) with a model;
  3. wait for a return or a deadline, whichever comes first, and re-arm the deadline;
  4. list a supervisor's live descendants (in the subagent shape, the descendant-tree script, since `ListAgents` is not available inside a subagent; absent in the headless fallback; see "Shape");
  5. stop a supervisor;
  6. send the owner a brief and receive their one-line answer;
  7. notify the owner one-way (a limit reached, a stop that goes straight to them).

  Everything else in `skills/fleet` is prose about files and schemas.
- **One "Runtime binding" section** maps those seven to the Claude tools. Codex later adds its own
  seven lines to `codex/runtime.md`. A content lint fails if a Claude tool name appears in the
  fleet skill outside that section.
- **The supervisor launch is already abstract** because of the spike fallback: "background
  subagent" and "separate headless session" are two bindings of the same operation. Codex is a
  third.
- **Seats are roles.** `judgment_model` is read through `stu-env`, per runtime, the way the
  deep-pass model is. No agent definition or skill names a model ID.
- **Returns are schemas.** Supervisor, settler and groomer returns are fixed field blocks, the
  same kind `stu-run-check` parses, so nothing depends on how a runtime delivers a message.
- **The lane cap already defers to the runtime's own slot limit**, which Codex has and Claude
  does not.
- Each unit's PR states, in `codex/runtime.md`, "fleet: not bound yet", so the Codex adapter's
  drift check stays honest rather than silent.

## Fixes that stand alone

1. **`stu-run-check` and ready-mode rows.** `allowed_fields` in `scripts/run_check.py` allows
   only `READY_IDS` for a label-handoff row under `completion: ready`. The run skill says a gate
   return's `LANDED: <sha>` counts for `MERGED_IDS` whatever its verdict, so a PR the merge actor
   lands before the gate returns `READY:` cannot close. `test_close_paths` in
   `scripts/run_check_test.py` asserts the rejection, so the fix changes that test, the closing
   table and its copy in the run skill.
2. **Stale-config startup stop.** The stop is shell text in the run skill's startup
   ("Stale config"), not `stu_env.py`. Every agent re-reads the on-disk file, so reading the base
   branch in the supervisor alone would split the config. The fix: when the on-disk file is
   strictly behind the base branch with no local edits, proceed with a one-line note; keep
   stopping when it is ahead or edited.

   Today's probe cannot make that split: `behind=0` covers both "checkout behind" and "local
   edits". The fix adds a `git diff --quiet HEAD -- <config>` test, so "strictly behind" means
   `HEAD` is an ancestor of `<remote>/<base>` and the file has no uncommitted change.

   What running behind costs: every agent of the run reads the same older file, so the run is
   consistent, but a row or key added on the base branch is not seen until the owner pulls. The
   one-line note names the base-branch commit range for the file, so the owner sees what the run
   is missing. A run whose objective names a repo row the on-disk config lacks still stops, on
   `stu-env`'s own "no repo row matches" error.
3. **Explicit cycle cap.** Covered by the program-file rule above; no change to plain runs.

## Build order

Each unit carries its own changelog entry, version bump, lint-list and test updates, and its
Codex note in the same PR.

| Unit | Change | Depends on |
|---|---|---|
| S1 | Fix 1: ready-mode `MERGED_IDS` | none |
| S2 | Fix 2: stale-config stop | none |
| S3 | Nesting spike and its findings section | none |
| S4 | Merge hold and lock file; `stu-fleet` created with only its `hold` and `lock` subcommands; the gate's lock step and its revoke-only mode. Also settles what a gate returns when refused the lock, and whether a gate re-run on the lock-holder PR re-enters it | none |
| S5 | `judgment_model` key, routing row, lint | none |
| S6 | Settle skill refactor: ruling provenance mark, settler-safe writes | none |
| S7 | `stu:settler` in draft mode, with ruling verification | S5, S6 |
| S8 | Supervised mode for `/stu:run`: return schema, own-context measurement by agent id (`ctx.py`), a descendant-tree script replacing all four `ListAgents` uses in the run skill (allowed-tools, timer tree check, owner liveness answer, restart idle-tree test), agent-transcript lookup by a prompt nonce, `agents/supervisor.md` with `cacheTtl: 1h` (the lint's second role), and the `fleet-relaunch` run state with every reader of `Run state:` (the handoff format's grammar, Resume's count rule, `/stu:settle`) | S3 |
| S9 | Fleet: program file, board, `stu-fleet` `board`, `spend` and `next` (extending S4's script), `fleet_max_lanes` key, runtime-binding lint | S4, S8 |
| S10 | Fleet: liveness and relaunch, budget limits and loop guard, actuals on the board | S9 |
| S11 | Fleet: settle brief loop | S7, S10 |
| S12a | Judgment jobs on the board (v5 job lines), `next` schedules them, `board judged`/`verdict`, groomer and designer return schemas and their `stu-run-check` modes, the fleet skill's handling | S5, S11 |
| S12b | `stu:groomer`, the agent; plugs into S12a | S12a |
| S13 | `stu:designer`, the agent; plugs into S12a (its round loop is `board verdict`) | S12a |
| S15 | Fixes from the first fleet trial: skim-only runs reach settle and end `done`, `board show` wait line, dispatch lines in the fleet skill, program-scoped return paths | S12b, S13 |
| S16 | Fixes from the third fleet trial: owner-question hold and `owner_hold`, cycle cap held across a settle, brief header and answer line, groomer hygiene | S15 |
| S14 | Auto-narrow settle mode | S11, after a few weeks of draft-mode briefs |

S1, S2 and S4 help today's hand-run coordinators at once. S7 alone removes most settle sessions:
a coordinator can dispatch it by hand before any fleet code exists.

## Decisions

- A separate `/stu:fleet` skill, not a mode of `/stu:run`.
- Lane cap defaults to 4 and is configurable, with no hard ceiling.
- Budget defaults: cycle budget is the sum of the runs' caps, judgment jobs and stop-at default
  to none, the loop guard is always on.
- Settling is draft-first; auto-narrow is a per-program opt-in.
- Judgment seats run on a configurable `judgment_model`.
- No Codex support in the first build; designed so adding it is a binding, not a refactor.

## Open problems

### Runs that share a file

Fleet trial 2: two runs edited adjacent lines of one file. Each finished `completion: ready`; after
the first PR merged the second went CONFLICTING, and nothing in the fleet noticed (it was resolved
by hand). `completion: ready` cannot see this: a run is done when its PR carries the merge label at
a verified SHA, and nothing afterwards confirms the PR landed. Candidate fixes, not chosen:

- A landing sweep by the coordinator after the fleet ends (or after each `done`): `stu-forge`
  reads every readied PR's state and reports one that is open and conflicting, or closed unmerged.
- Program resources that name shared files, so two runs touching one file serialize the way runs
  sharing a database or simulator already do (`after:` or a common resource).
- A run under `completion: ready` stays `waiting` on the board until its readied PRs land, so a
  conflict surfaces as a run that never finishes.

### The owner-question hold is detected, not prevented

`stu-run-check` sees a held unit armed only after the orchestrator's cycle; the supervisor disarms
it, but a direct merge cannot be undone. The merge gate itself could refuse a held unit if it were
given the objective path and read the questions file. Not built: today the gate takes no objective
for a non-epic PR, on purpose (its evidence is its own).

## Not verified

- The spike's own gaps: a wait longer than one timer, an overnight supervisor, overage.
- Which cycle each of the 12 model-less orchestrator dispatches was.
