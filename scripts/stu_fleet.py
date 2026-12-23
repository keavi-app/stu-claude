#!/usr/bin/env python3
"""stu-fleet: the merge hold and lock, and the fleet program, board, spend and next.

  stu-fleet hold set --reason TEXT      set the hold; prints the lock holder to disarm
  stu-fleet hold clear                  clear the hold; re-arms nothing
  stu-fleet hold status                 exit 10 while the hold is set, else 0
  stu-fleet lock take --slug OWNER/REPO --pr N --sha SHA [--label NAME]
                                        take the lock in one locked step
  stu-fleet lock release --pr N [--slug OWNER/REPO] [--landed] [--token T]
                                        release it (idempotent); --landed records a landing;
                                        --token releases only the lock that take gave T for
  stu-fleet lock status                 the holder, if any
  stu-fleet lock arm --slug OWNER/REPO --pr N --sha SHA --method M [--label NAME] [--no-auto] --token T|--no-lock
  stu-fleet lock merge-at --slug OWNER/REPO --pr N --sha SHA --method M [--admin] --token T|--no-lock
                                        run that stu-forge verb in the same locked step that
                                        re-reads the hold and the lock (--no-lock: the hold only)
  stu-fleet lock merge-row ROW --pr N --sha SHA [--token T]
                                        merge through the row's `merge_command`; the slug, method,
                                        command and whether a lock is needed come from the config
  stu-fleet lock gated --slug OWNER/REPO --pr N [--sha SHA]
                                        `GATED <sha>`: the SHA the gate last passed, or `GATED none`.
                                        merge-row records it; --sha records a PASS held before it,
                                        after which `approved` waits for the command to ask again
  stu-fleet handed-over --objective PATH
                                        closed units whose PR was handed to the owner by
                                        merge-row and now needs the gate again
  --config PATH                         on any form: use the Stu config at PATH, from any folder

  stu-fleet program check PROGRAM       parse and validate a fleet program file
  stu-fleet program new --issues N,N [--name NAME] [--quota N%|none] [--fable N%|none]
                        [--models LINE] [--disk NG|none]
                                        write RUN_HOME/runs/<name>/program.md and one objective per
                                        open issue of the home row (each run starts in `check`);
                                        closed, missing, pull-request, duplicate and already-running
                                        issues get no run and an Excluded line; every file is created
                                        exclusively, a failure removes only what it created
  stu-fleet program new --objective PATH [--lanes N] [--name NAME] [limit flags]
                                        a one-run program (default name <run slug>-fleet) for an
                                        objective already under RUN_HOME/handoffs/ with a scoreboard;
                                        the objective is never written; refused when it is finished
                                        or another program's not-done run holds it
  stu-fleet board show PROGRAM          print the board (a queued row for every run with none); under a
                                        queued run that `next` holds as fed, an indented
                                        `  wait: fed by <job> (<job state>)` line (display only)
  stu-fleet board launch PROGRAM --run SLUG
                                        mark a queued run live (any other state is refused 13); records the cycle count it resumes from
  stu-fleet board record PROGRAM --run SLUG --return FILE
                                        fold a supervisor return into the run's board line
  stu-fleet board requeue PROGRAM --run SLUG
                                        settle|relaunch|owner -> queued
  stu-fleet board idle PROGRAM --run SLUG
                                        a live supervisor found idle and stopped, no return -> relaunch
  stu-fleet board relaunch PROGRAM --run SLUG
                                        relaunch a run the policy allows now; prints the new nonce
                                        (launch and relaunch refuse 13 while the previous nonce's
                                        supervisor tree has a live agent, or several carry it)
  stu-fleet board check-start PROGRAM --run SLUG
                                        a run in `check` -> `checking`; prints the nonce (refused 13
                                        unless the policy says `check` now)
  stu-fleet board checked PROGRAM --run SLUG --nonce N --return FILE
                                        fold a verifier return into a `checking` run (refused 13 on
                                        a wrong state or nonce); a STALE also prints
                                        `comment: issue #N | evidence: FILE` (the issue to comment
                                        on with that evidence); or
  stu-fleet board checked PROGRAM --run SLUG --owner go|drop --line TEXT
                                        the owner's word on a run not started (0 launches, stop
                                        `check: ...`); go writes TEXT to the objective's rulings
  stu-fleet board set-cap PROGRAM --run SLUG --cap N
                                        rewrite only the objective's `Cycle cap:` header; refused 13
                                        with no such line or N below the cycles used; prints old and
                                        new; leaves the scoreboard's `Cycles used: n/cap` to the
                                        supervisor's next cycle. Run only on the owner's yes
  stu-fleet board set-budget PROGRAM --budget N|none
                                        rewrite the program's `Cycle budget:` (added when absent);
                                        refused 13 below the cycles used, 1 if the program check then
                                        fails (file unchanged); prints old and new. Owner's yes only
  stu-fleet board set-limit PROGRAM --quota N%|none | --fable N%|none | --models LINE | --disk NG|none
                                        rewrite (or add) that standing-limit header; refused 1 if the
                                        program check then fails (file unchanged); prints old and
                                        new. Owner's explicit words only
  stu-fleet board judgment PROGRAM --job SLUG
                                        a queued groom, audit or design job -> live; counts one dispatch
  stu-fleet board judged PROGRAM --job SLUG --return FILE
                                        fold a live job's GROOMER or DESIGNER return (exit 1 unless it
                                        validates): done, owner, verdict, or queued on a usage limit
  stu-fleet board verdict PROGRAM --job SLUG --line TEXT [--done]
                                        append the owner's line, dated, to <output>/VERDICT.md; a verdict
                                        job -> done (--done) or queued (the next round)
  stu-fleet board requeue PROGRAM --job SLUG
                                        owner or verdict -> queued; requeuing the one job marked
                                        `usage limit` lifts the pause for every judgment job
  stu-fleet board idle PROGRAM --job SLUG
                                        a live job's seat found idle and stopped -> owner
  stu-fleet spend PROGRAM               cycles, launches, dry launches, agents and output tokens per
                                        run; budget, judgment jobs and Stop at
  stu-fleet actuals PROGRAM             read-only: per run and fleet, launches, agents, output tokens
                                        and a seat/model table from the detail log
  stu-fleet board draft PROGRAM --run SLUG --return FILE
                                        record a settle run's DRAFTED settler return (refused 13 unless
                                        settle with no draft; exit 1 unless it validates for the run)
  stu-fleet board settled PROGRAM --run SLUG --return FILE
                                        apply a WRITTEN settler return to the scoreboard and board
  stu-fleet brief PROGRAM               read-only: every drafted brief, written items hidden, one Answer line
  stu-fleet answer PROGRAM --line TEXT  read-only: route the owner's reply to the runs with drafts
  stu-fleet report PROGRAM [--open|--hold-briefs|--sent ID]
                                        what to tell the owner: new landings, limits, open asks
  stu-fleet ask add|close PROGRAM ...   add a coordinator ask (--key --title --file), or close one (--id Q<n>)
  stu-fleet next PROGRAM                one decision line per run, hold, lanes, limits

State: <RUN_HOME>/merge-hold.json (override: STU_FLEET_FILE), RUN_HOME from stu-env. Every
read-modify-write runs under an exclusive flock on a sibling `.lock` file and replaces the
state file atomically. An unreadable state file is an error (exit 3), never "no hold".

The program file (docs/fleet-design.md, "The program file") carries the board in its
`## Fleet board` section, one run line per run in Runs order, then one fleet line, always last:

  - <slug> | state: <queued|live|settle|relaunch|owner|done> | cycles: <n> | launches: <n> |
    from: <n> | closed: <n> | dry: <n> | nonce: <nonce|none> | agents: <n> | out: <n> |
    draft: <abs path|none> | written: <comma list of item numbers|none> |
    handoff: <abs path|none> | stop: <none|STOP-CONDITION verbatim>
  - fleet | judgment: <n> | agents: <n> | out: <n> | notices: <none|comma list of cycle-80,
    cycle-100,judgment-80,judgment-100,stop-at,quota-80,fable-cap,quota-failed>

After the run lines and before the fleet line come the job lines (v5), one per `## Judgment work`
line, in that order:

  - job <slug> | state: <queued|live|verdict|owner|done> | dispatches: <n> | output: <abs path|none> |
    stop: <none|one line>

A v4 board (no job lines) reads as every job queued, dispatches 0; the next write emits v5. A job
line for a slug not under Judgment work, a run line after a job line, or a duplicate is exit 3. A
job slug equal to a run slug or `fleet` is a `program check` problem. `feeds: <run>` means the job
writes that run's objective: `program check` reports `run <slug>: objective pending (fed by <job>)`
instead of blocking a missing objective, `next` prints `wait <run> — fed by <job> (<state>)` until the
job is done, then `owner <run> — fed by <job>, objective missing or invalid: <detail>` if the file
fails the objective checks. `next` prints each job after the run lines: `judge <slug>` (queued, limits
allow), `owner job <slug> — <reason>` (owner state, spent judgment jobs, Stop at passed, or the
usage-limit pause: every queued job prints it, the one job marked `usage limit` says to requeue it),
`verdict job <slug> — <output>`, `live job <slug>`,
`done job <slug>`. `board judgment` is refused (13) on a job that is not queued or while paused;
`judged` on a job that is not live; `verdict` on a job not in verdict or whose output is not an
existing absolute directory; `requeue --job` on a job that is none of owner, verdict or the
marked usage-limit job; `judged` on a designer READY whose OUTPUT is not an existing directory
(exit 1, BLOCKED, the job stays live, nothing written); `idle --job`
on a job that is not live. `--run` and `--job` are mutually exclusive (exit 2).

(one physical line each; `|` inside copied text is written `/`). `fleet` is reserved: a run slug
named `fleet` is a `program check` problem. A v1 run line (the seven fields without closed, dry
and nonce) reads as closed 0, dry 0, nonce none, a v2 line (no agents, out) as agents 0, out 0,
and a missing fleet line as judgment 0, notices none; the next write emits v4. A v3 line (no
draft, written) reads as `draft: none`, `written: none`. Anything else malformed, a fleet line that is not last, a
duplicate, or an unknown notice id is exit 3. Only stu-fleet writes the section: under an
exclusive flock on `<program>.lock`, replacing the program file atomically and touching nothing
outside that section. `cycles` is fleet-cumulative; `from` is the count the current launch
resumed from, taken from the objective's `Run state:` and `Cycles used:` by `resume_count`
(the run skill's "The cycle cap"); `closed` is the number of distinct unit IDs in the
objective's `Closed:` lines (first word of each comma-separated item, union across `Lane:`
blocks, NONE is 0) when the current launch began; `dry` counts consecutive launches that ended
with no new closed unit; `nonce` is the current launch's. A board line naming a slug not in
Runs, or a malformed one, is an error (exit 3), never dropped. `program check` prints a
normalized summary, or one `line N BLOCKED: <detail>` per problem then `BLOCKED`. Every other
program command refuses a program with problems the same way (exit 1).

A Runs line takes an optional trailing `| lanes: <n>`. A run's lane count is
max(declared, counted `Lane:` headings, 1). `program check` blocks an objective whose header
says `Mode: overnight` without `lanes:`, and a plain objective declaring anything but 1.

`board launch` marks a run live, snapshots `from` and `closed`, stores a fresh random nonce
(`stu-<hex>`, agent_tree's NONCE_RE) and prints the board line, then `nonce: <nonce>` as its
last line. `board record` validates the return with `run_check.check_supervisor_return` (the
same validator as `stu-run-check --supervisor-return`), refuses a return for another objective,
and refuses unless the run is live and the cycle delta is not negative. `board record` and
`board idle` apply the loop guard (always on): the objective's closed count now, not greater than
the launch's `closed`, adds 1 to `dry`, else resets it; a resulting `relaunch` with dry >= 2
becomes `owner` with stop `loop guard — 2 launches closed no unit; last stop: <that stop>`.
`done`, `settle` and `owner` outcomes keep their state. `board idle` (refused 13 unless live)
is for a supervisor the coordinator found idle and already stopped: state relaunch, stop
`idle — no return`, handoff = the objective scoreboard's first `Last handoff:` (`none` if
absent), cycles += `Cycles used` numerator - `from` (a negative delta is refused, never clamped).

Actuals (docs/fleet-design.md, "The board records actuals"): `agents` and `out` (output tokens) are
cumulative across launches. `board record` and `board idle` call fleet_actuals.launch_actuals on
the launch's nonce (the supervisor is found in any session under the projects root; its tree is
every agent its `parentAgentId` chain reaches), add the launch's agent count and output tokens to
the run line, and append one JSON line to `<program>.actuals.jsonl`, under the same flock:
`{slug, nonce, recorded_at, agents, out, by_seat_model: [{seat, model, agents, turns, out}]}` or
`{slug, nonce, recorded_at, unavailable: <reason>}`. Unavailable actuals (no transcript, zero or
several nonce matches) add nothing, print `actuals: unavailable \u2014 <reason>` after the board line
and never fail the command. The fleet line's `agents` and `out` are the sums over the run lines,
recomputed at every write. `actuals` prints, from the log, for each run with entries and then the
fleet: `<run <slug>|fleet>: launches <n>, agents <n>, out <n>` (`, unavailable <n>` appended when
some launches were), the header `seat model agents turns out`, one `<seat> <model> <agents> <turns>
<out>` row per seat and model, then `off-route <seat>: <off>/<total> turns not on <family> (<pct>%)`
for each `stu:` seat whose `agents/<name>.md` names a `model:` (a model counts as on route when
its id contains the family name), and `routing unknown: <seats>` for the rest; an empty or absent
log prints `actuals: none recorded`. A damaged final log line is skipped with a printed warning
(a crash mid-append); a damaged line anywhere else is exit 3. A `stu:` seat whose routing a
dispatch can override (the settler) prints under `routing unknown`; records with no model are in
the table but not in the off-route share. Actuals are a report: nothing enforces on them.

`board relaunch` is refused (13) unless the run is `relaunch` and the `next` policy says
`relaunch` for it right now (re-evaluated under the lock, so a stale `next` cannot override a
limit). Then, in one step, it rewrites the first `Run state:` line inside the objective's
`## Scoreboard` to `fleet-relaunch <YYYY-MM-DD>` (the program clock's date) and launches as
`board launch` does (so `from` is 0), printing the board line and the nonce. This is one of
two places stu-fleet writes an objective (the other is `board settled`, below), both through one
writer: under a flock on `<objective>.lock`, atomic replace, nothing else in the file changes; an objective with no `## Scoreboard` or no `Run state:` there
is refused (13) before anything is written. Only `board set-cap` edits a `Cycle cap:`.

The settle loop (docs/fleet-design.md, "Settling"). `draft` is the absolute path of the saved
DRAFTED settler return for the run's current settle, `written` the brief item numbers already
written from it; `board record`, `launch`, `relaunch`, `idle` and `requeue` reset both to none.
`board draft` is refused (13) unless the run is `settle` with `draft: none`; the return must
validate (settler_return.check), be `SETTLER: DRAFTED` and name the run's objective (exit 1,
`BLOCKED: <problem>` lines then `BLOCKED`, otherwise); it also clears the run's counts in the
sidecar `<program>.settle.json`. That sidecar holds, per run, the draft path and the SETS of ids
named by `unpark` and `drop` TODOs under it (applied or already done; the summary counts are the
set sizes, so a retry after a crash between the objective write and the board write counts the
same). `board settled` writes it when the run stays `settle`; `board draft` and a finishing
`board settled` clear the run's entry; it is the only place those ids live between calls. `next` prints `brief <slug>` for a
`settle` run with a draft, else `settle <slug>[ owner-only]` as before.
`board settled` is refused (13) unless the run is `settle` with a draft. The return must validate
as `SETTLER: WRITTEN` with the same OBJECTIVE and DRAFT as the stored drafted return (exit 1
otherwise). Under the program lock and a flock on `<objective>.lock` it checks everything before it
writes anything, then rewrites only scoreboard lines, atomically. Refused (13), nothing written: an
`add` TODO (`fleet-board: <slug> adds unit <id>; settle it with /stu:settle <objective path>`), an
`unpark` of an id in no lane's `Parked:` and not already `Outstanding:`, a `drop` of an id in no
lane's `Parked:`/`Outstanding:` and not already dropped in `Closed:`, an objective with no
`## Scoreboard` (or, finishing, no `Run state:` in it), a `Run state:` reading `running`. `unpark` and `drop` move the id between the
lane's `Parked:`/`Outstanding:`/`Closed:` lines (`NONE` when empty; a drop appends `<id> (dropped
by the owner <date>)` unless `Closed:` already has one); repeats are no-ops. `written` becomes its union with the return's WRITTEN
ids. With `UNANSWERED: none` the first `Run state:` in the scoreboard becomes `waiting-on-human`
when any lane's `Waiting:` or `Awaiting approval:` is not NONE, else `settled <date> — <w>
answered, <u> unparked, 0 added, <d> dropped`, and the run goes to `queued` with draft and
written reset, unless no unit is left Outstanding, Parked, Waiting or Awaiting approval in any
lane (a finished run whose only open items were `[skim]` decisions): then it goes to `done`, never
`requeued`, since a relaunch would spend a cycle on nothing. Otherwise the run stays `settle`. The
last stdout line is `requeued <slug>`, `done <slug>` or `pending <slug>: <unanswered R ids>`. `brief` (read-only) prints, for each run with a draft in
Runs order, the drafted BRIEF block without its `BRIEF:` label (its `Run <x>: <n> rulings drafted`
header renamed to the program's run slug, singular for one ruling), its own `Answer:` line and the
numbered item lines already written, then a blank line, then one `Answer:` line for the whole
brief (`Answer: <slug>: fine | accept <a> | reverse <a>, <b> | talk about <z>` for one run, built
from the items still shown, `Answer per
run, one per line or separated by ';': <slug>: <answer>` for several); `brief: none` with no
drafts. `answer` (writes nothing but the limits log) splits `--line` into `<slug>: <answer>` segments at
each newline and at each `;` followed by a run's own `<slug>:`, so a `;` in prose stays in it (a
segment with no slug belongs to the only run with a draft); it prints `answer <slug>
| draft: <DRAFT path> | line: <answer>` for each answered run, with ` | fine accepts: <n>, ...` after
the line when it has a `fine` clause (every item not written and not named by accept, reverse
or talk about) and `unanswered <slug>` for each
drafted run left out, or exit 1 with `BLOCKED: <detail>` lines then `BLOCKED` for an unknown or
draft-less slug, a slug twice, an accept, reverse or talk about number outside 1..RULINGS or
already written, a `fine` that is not its own clause (`fine`, `otherwise fine`, `the rest is
fine`; `isn't fine` or `fine by me` is refused), or a `; <word>:` whose word has a digit or a
dash and names no run (a mistyped prefix). It does not interpret the answer further. With a `Models:` header it takes a
fresh reading and each `answer` line ends `| model: <judgment model>`. An answer that says `accept`,
`reverse` or `talk about` followed by `Q<n>` is BLOCKED: `Q<n>` is a report ask, not a run's item.

The quiet report (docs/fleet-design.md): the coordinator tells the owner only what `report` prints, and
`next` prints no `notice:` lines. `report` lists what is new since the last confirmed batch: `Landed:`
(a scoreboard `Merged:` unit), `Ready, not merged:`, `Finished another way:`, `Done:`, one `Limits:` line
(budget and judgment notices, Stop at, the Fable cap, a failed quota reading, a quota or disk hold, the
merge hold; each once, a hold again after it clears and returns), and `Open for you:` with every open ask
numbered `Q<n>` (numbers permanent, never reused; the first ask in full, the rest by title). Asks are
derived from `next` (drafted briefs, verdict jobs, `owner` and `owner job` lines; runs or jobs stopped by
one limit are one ask) plus those added by `ask add` (`--key`, `--title`, one line, `--file` the text;
the same key updates it; `ask close --id Q<n>` closes an added one). `report` ends with `batch: <id>`
and `push: yes` when the owner should also be notified (a new ask, a 100% limit, a hold). The coordinator
sends the text, then `report --sent <id>` marks exactly that batch confirmed and writes its notices to
the fleet line; an unconfirmed batch prints again headed `May repeat an earlier message.`; a wrong id is
refused 13. `--open` prints only `Open for you`, `--hold-briefs` leaves drafted briefs out (their numbers
are kept). State is `<program>.report.json`, written atomically under the program lock; unreadable is
exit 3. A run the state does not know takes its scoreboard as a silent baseline (also at `board launch`).

Limits, evaluated by one function for `next`, `spend`, `board relaunch` and `board judgment`:
the cycle budget (used = sum of board `cycles`; limit = `Cycle budget:`, default the sum of the
runs' caps, `none` = no limit; spent at used >= limit), judgment jobs (used = the fleet line's
`judgment`; `Judgment jobs:`, default none; spent at used >= limit) and `Stop at:` (passed when
the program clock is at or after it). Limits change only through `board set-cap` and `board set-budget`. `board judgment
--job SLUG` counts one dispatch (SLUG must be a `## Judgment work` line, else exit 1); it is
refused (13) when judgment jobs are spent or Stop at has passed; it prints
`judgment-jobs: <used>/<limit|none>`.

Standing limits (headers `Quota cap:`, `Fable cap:`, `Models:`, `Disk floor:`, all optional): `next`,
`board relaunch` and `board judgment` take one reading of what a header names (the Stu config's
`quota_command` prints `seven_day: N% resets ...` and `seven_day_fable: N% ...`; free space on the run
home's volume) and append it to `<program>.limits.log`. At the quota cap or below the disk floor a run
that would start or relaunch prints `wait <slug> — quota <q>% at cap <c>%` (`disk <n>G below floor
<f>G`), a queued job `wait job <slug> — ...`, and one `owner fleet — ...` line follows; relaunch and
judgment are refused 13. A live run is never stopped. At the Fable cap a seat whose model is `fable`
or `inherit` uses the `fallback` model (opus or sonnet; a Fable cap needs a `Models:` line). A failed quota reading is not a hold: `report` says once that the reading failed and the cap is not enforced. With a `Models:` header, `start`,
`relaunch`, `judge` and `settle` lines end `| model: <m>`; the coordinator passes exactly that value.

`next` first runs `handed-over` for every `done` run: one with a READY unit goes to `relaunch` with
the stop `handed over: <ids>`, and `moved <slug> — <id> ...` is printed once per PR and SHA.
`next` prints, in Runs order, `start|wait|settle|owner|relaunch|live|done <slug>` lines (`—`
separates the reason). A queued run that would start, and a `relaunch` run, become
`owner <slug> — cycle budget spent <used>/<limit>` or `owner <slug> — stop at <time> passed`
(cycle budget first); otherwise a `relaunch` run prints `relaunch <slug> — <stop>`, after the
same `after:`, resource and lane checks as `start` (`wait` with the same reasons when they block).
A live run is never stopped by a limit. After the run lines (the limit notices, once per program
ever, are written to the fleet line's `notices` by `report --sent` and are told to the owner by
`report`, not by `next`): `hold: set — <reason>` or `hold: clear`, then
`lanes: <live>/<cap>`, `budget: <used>/<limit|none>` and `judgment-jobs: <used>/<limit|none>`.
`spend` prints `run <slug>: cycles <n>, launches <n>, dry <n>, agents <n>, out <n>` per run,
`fleet: cycles <n>, agents <n>, out <n>`,
`budget: <used>/<limit> (<pct>%)` or `<used>/none`, `judgment-jobs: <used>/<limit|none>` and
`stop-at: <time|none> (passed|not passed)`. Before `next` prints anything else it observes the
merge lock holder on the forge and releases it when its PR merged, closed or lost its label
(`lock: released ...`); a holder the forge cannot answer for stays held, the full output is still
printed, and the exit is 12. The effective lane cap is the program's `Max live lanes:`, else
FLEET_MAX_LANES from stu-env (default 4), lowered by `runtime_lane_limit()` where a runtime
reports a slot limit (none on Claude).

`lock take`, in one locked step: if the lock is held by another PR, the holder is checked on
the forge (`stu-forge pr-state`) and released when its PR is merged or closed, or when its
merge label is gone, its auto-merge is off, and the lock is older than a grace period (a gate takes the lock before it
labels, so a fresh lock with no label yet is not abandoned). The forge being unreachable is a
refusal, never an assumption. Then it refuses if the hold is set, then if another PR still
holds the lock; otherwise it records slug, PR, sha and time (re-entrant for the same slug+PR) and prints
`TOKEN <t>` before its `LOCK held` line. Every take, a re-entry too, makes a new token, so an older
gate on the same PR (even at the same SHA) no longer owns the lock.

`lock arm` and `lock merge-at` refuse (10) if the hold is set, and (11) unless the lock is still
this PR at this SHA under --token, then run the stu-forge verb before the flock is dropped. So `hold set` either
comes first and the verb never runs, or waits and returns after the verb did; a lock released in
between (a revoke) also refuses. The verb's output is printed as it came; exit 0 only when it
ended in OK, 3 otherwise. A verb past 90 seconds is killed and reported as
`ERROR forge outcome unknown ...`, and so is one that died without its terminal line: its write
may still have reached the forge. The lock is marked as writing before the verb starts and unmarked
only once its outcome is known.
`lock merge-row` is `merge-at` for a row whose config sets `merge_command`, and `merge-at` refuses
such a row (3), so the forge verb never stands in for the command. The command runs without a shell
in the same locked step, and its exit code decides, with nothing ever tried after it (`arm` refuses such a row too):
  0   `MERGED <sha>`, `OK`, exit 0 (merged, or already merged at that SHA)
  10  `OWNER <reason>`, exit 14: the owner must approve it in the tool
  2   `WAITING <reason>`, exit 15: review or CI is not finished
  1   `ERROR merge-refused <reason>`, exit 3
  any other code, a timeout, or 1, 2 or 10 with nothing on stdout (a crash or a bad flag looks like
  that): `ERROR forge outcome unknown ...`, exit 3, as for the forge verbs.
`handed-over` reads the objective's `Passed:` entries for closed units on such rows, and prints
`READY <id> <slug>#<pr>@<sha> merged|approved` or `MOVED <id> <slug>#<pr>@<sha> <why>`, then OK. merged: the
forge shows it merged at the gated SHA. approved: it is open at that SHA, the command itself asked
for the owner there, no hold is set, and the command with `--check` added now exits 0. After three
asks at one SHA it stops reporting `approved`, so a tool that contradicts itself cannot loop a run.
A PR it could not check is `UNCHECKED <id> ...`: nothing changes, and the next call tries again.

`release --token` leaves alone a lock with another token, and one whose last forge write was started
under another token (that PR may be armed), and one marked as writing. It prints what to do next:
acting again under a new take settles it, and a revoke releases it. Without --token it releases by PR: for a
revoke, or a PR seen merged or closed, where whoever holds it is done.

Every locked step waits at most 100 seconds for the flock, then fails (3) having changed nothing. A
killed gate's forge write keeps the flock; the error names its process group if `ps` still shows
that write in it.

  sweep P                       the hourly cleanup `report` starts on its own (docs/fleet-design.md,
                                "The sweep"): removes merged worktrees this program's closed-out
                                runs created, counts stuck PRs and the ledger inbox, runs the
                                project's cleanup command below the disk floor. Prints a summary;
                                findings go to <program>.sweep.json, read by `report`.

The environment variables STU_FLEET_FILE, STU_FLEET_FORGE, STU_FLEET_NOW,
STU_FLEET_ACT_TIMEOUT, STU_FLEET_CHECK_TIMEOUT, STU_FLEET_LOCK_WAIT,
STU_FLEET_LABEL_GRACE, STU_FLEET_MAX_LANES, STU_FLEET_NONCE, STU_FLEET_NO_SWEEP (non-empty: `report`
starts no sweep), STU_FLEET_SWEEP_COMMAND (replaces the sweep child's argv), STU_FLEET_LSOF,
STU_FLEET_WORKTREES_DIR, STU_FLEET_LEDGER_DIR, STU_FLEET_CLEANUP_COMMAND and
STU_FLEET_CLEANUP_TIMEOUT are TEST-ONLY hooks (state file
path, stand-in forge command, clock, grace, lane cap used when the program has no `Max live
lanes:`, a fixed launch nonce; STU_PROJECTS_ROOT, agent_tree's, points actuals at a fixture); nothing
in a real run sets them. `hold status` and `lock status` are read-only: they take no
flock (writes replace the file atomically) and never call the forge. `program check`,
`board show`, `spend` and `actuals` are read-only too.

Exit codes: 0 ok; 1 the program file or a supervisor return is invalid (BLOCKED lines);
2 usage; 3 error (state file, run home, unreadable program, malformed board); 10 refused, hold
set; 11 refused, lock held; 12 refused, holder not checkable on the forge; 14 the merge command needs
the owner; 15 the merge command is waiting; 13 refused, board
state (launching a run that is not queued, recording or idling a run that is not live, a negative cycle
delta, requeuing from a state that cannot be requeued, relaunching a run the policy does not
allow, a judgment job past its limit or Stop at, an objective with no `Run state:` to rewrite, `board draft` or `board settled` on a run in the wrong
state, a `board settled` that would move an id that is not there or add a unit). A refusal prints one line that
begins `REFUSED ` followed by the reason text a gate returns (`fleet-hold: ...`,
`fleet-lock: ...` or `fleet-board: ...`).
"""
import fcntl
import glob
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import stat
import tempfile
import time
from datetime import datetime, timezone

EXIT_INVALID, EXIT_USAGE, EXIT_ERROR = 1, 2, 3
EXIT_HOLD, EXIT_LOCKED, EXIT_FORGE, EXIT_BOARD = 10, 11, 12, 13
EXIT_OWNER, EXIT_WAITING = 14, 15
MAX_ASKS = 3  # `approved` is not reported again after the command asked this often at one SHA
HANDED = "handed over: "
FMT = "%Y-%m-%dT%H:%M:%SZ"
DEFAULT_GRACE = 900  # seconds a lock may sit without its label before it counts as abandoned
HERE = os.path.dirname(os.path.abspath(__file__))


class Fail(Exception):
    def __init__(self, code, msg):
        Exception.__init__(self, msg)
        self.code = code
        self.msg = msg


def now_epoch():
    override = os.environ.get("STU_FLEET_NOW")  # tests only
    return float(override) if override else time.time()


def stamp(epoch=None):
    return datetime.fromtimestamp(now_epoch() if epoch is None else epoch,
                                  timezone.utc).strftime(FMT)


def parse_stamp(text):
    return datetime.strptime(text, FMT).replace(tzinfo=timezone.utc).timestamp()


def state_path(strict=False):
    override = os.environ.get("STU_FLEET_FILE")
    if override:
        return override
    sys.path.insert(0, HERE)
    try:
        import stu_env
        try:
            if os.environ.get("STU_CONFIG"):  # named: one run home, whatever the current folder is
                path = os.path.expanduser(os.environ["STU_CONFIG"])
                if not os.path.isfile(path):
                    raise Fail(EXIT_ERROR, "config not found: %s" % path)
                return os.path.join(stu_env.config_run_home(path), "merge-hold.json")
            try:
                env = stu_env.resolve(require_config=True)
            except stu_env.NoConfig:
                if strict:  # another project's empty state would read as "no hold"
                    raise Fail(EXIT_ERROR, "no Stu config for this folder; name one with --config PATH")
                env = stu_env.resolve(require_config=False)
        except stu_env.ConfigError as e:
            raise Fail(EXIT_ERROR, "cannot resolve RUN_HOME: %s" % e)
        except stu_env.NotInRepo as e:
            raise Fail(EXIT_ERROR, "cannot resolve RUN_HOME (%s); set STU_FLEET_FILE" % e)
        return os.path.join(env["RUN_HOME"], "merge-hold.json")
    except Fail:
        raise
    except Exception as e:
        raise Fail(EXIT_ERROR, "cannot resolve RUN_HOME: %s: %s" % (type(e).__name__, e))


def empty_state():
    return {"hold": None, "lock": None, "landed_during_hold": [], "gated": {}}


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return empty_state()
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot read %s: %s" % (path, e))
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise Fail(EXIT_ERROR, "%s is not valid JSON (%s); fix or remove it" % (path, e))
    if not isinstance(doc, dict) or not isinstance(doc.get("landed_during_hold", []), list) \
            or not isinstance(doc.get("gated", {}), dict) \
            or not all(isinstance(g, dict) for g in doc.get("gated", {}).values()) \
            or not all(isinstance(doc.get(k), (dict, type(None))) for k in ("hold", "lock")):
        raise Fail(EXIT_ERROR, "%s has an unexpected shape; fix or remove it" % path)
    for k, v in empty_state().items():
        doc.setdefault(k, v)
    return doc


def atomic_write(path, text, prefix=".merge-hold-"):
    """Replace `path` with `text` atomically (temp file in the same directory, fsync, rename)."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=prefix, dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(path, doc):
    atomic_write(path, json.dumps(doc, indent=2, sort_keys=True) + "\n")


def verified_group(note):
    """The process group in a lock-file note, only if it still runs that very forge write."""
    group, _, call = note.strip().partition(" ")
    if not call:
        return None
    try:
        out = subprocess.run(["ps", "-A", "-ww", "-o", "pgid=,command="], capture_output=True,
                             text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for ln in out.splitlines():
        g, _, cmd = ln.strip().partition(" ")
        if g == group and cmd.endswith(call):
            return group
    return None


class Locked:
    """Exclusive flock on <state>.lock for the with-block; .doc is the loaded state."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        d = os.path.dirname(self.path) or "."
        try:
            os.makedirs(d, exist_ok=True)
            self.fh = open(self.path + ".lock", "a+")
        except OSError as e:
            raise Fail(EXIT_ERROR, "cannot lock %s: %s" % (self.path, e))
        try:
            self.wait()
            self.note("")
            self.doc = load(self.path)
        except OSError as e:
            self.fh.close()
            raise Fail(EXIT_ERROR, "cannot lock %s: %s" % (self.path, e))
        except BaseException:
            self.fh.close()
            raise
        return self

    def wait(self):
        """Bounded: a hung forge write whose gate was killed keeps the flock, and must not be
        overtaken, so give up loudly instead of waiting on it forever."""
        end = time.monotonic() + float(os.environ.get("STU_FLEET_LOCK_WAIT", "100"))
        while True:
            try:
                return fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if time.monotonic() >= end:
                    break
            time.sleep(0.1)
        self.fh.seek(0)
        group = verified_group(self.fh.read())
        raise Fail(EXIT_ERROR, "%s.lock is still held; NOTHING WAS CHANGED (a hold was not set). "
                   "Retry. If it stays held, %s" % (self.path, (
                       "a forge write is hung in process group %s: stop it with `kill -9 -- -%s`, "
                       "treat its PR as possibly armed, and retry" % (group, group))
                       if group else "find the holder with `lsof %s.lock`" % self.path))

    def note(self, text):
        """Write the running forge write's group and call into the lock file, for wait()'s error."""
        self.fh.truncate(0)
        self.fh.write(text)
        self.fh.flush()

    def save(self):
        save(self.path, self.doc)

    def __exit__(self, *exc):
        self.fh.close()  # closing drops the flock
        return False


def ref(h):
    return "%s#%s" % (h["slug"], h["pr"])


# ---- forge ------------------------------------------------------------------------------


def forge_state(slug, pr):
    """-> (state, labels, auto_merge_on) of one PR via stu-forge pr-state; raises Fail(EXIT_FORGE)."""
    got = forge_pr(slug, pr)
    labels = [] if got.get("LABELS", "-") == "-" else got["LABELS"].split(",")
    return got["STATE"], labels, got.get("AUTO_MERGE") != "off"


def forge_pr(slug, pr):
    """-> {field: value} of one PR via stu-forge pr-state; raises Fail(EXIT_FORGE)."""
    cmd = os.environ.get("STU_FLEET_FORGE")  # tests only: a stand-in for stu-forge
    argv = ([cmd] if cmd else [sys.executable, os.path.join(HERE, "stu_forge.py")]) + \
        ["pr-state", "--slug", slug, "--pr", str(pr)]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=90,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        raise Fail(EXIT_FORGE, "forge unreachable")
    lines = p.stdout.splitlines()
    if p.returncode != 0 or not lines or lines[-1] != "OK":
        detail = lines[-1] if lines else (p.stderr.strip().splitlines() or ["no output"])[-1]
        raise Fail(EXIT_FORGE, "forge unreachable (%s)" % " ".join(detail.split())[:120])
    got = {}
    for ln in lines[:-1]:
        k, _, v = ln.partition(" ")
        got[k] = v
    if got.get("STATE") not in ("open", "merged", "closed"):
        raise Fail(EXIT_FORGE, "forge unreachable (no PR state)")
    return got


def gated_key(slug, pr):
    return "%s#%s" % (slug.lower(), pr)


def record_gated(doc, a):
    """Record the SHA the gate passed; the command's asks count only at one SHA. Keeps the newest 500."""
    key, gated = gated_key(a["slug"], a["pr"]), doc["gated"]
    was = gated.get(key, {})
    gated[key] = {"sha": a["sha"], "at": stamp(), "asks": was.get("asks", 0) if was.get("sha") == a["sha"] else 0}
    for old in sorted(gated, key=lambda k: gated[k].get("at", ""))[:-500]:
        del gated[old]


def command_rows():
    """-> a function from a slug to its row's {REPO_SLUG, MERGE_COMMAND, MERGE_METHOD}, or None when
    that row sets no `merge_command` (always None with no config). A row that cannot be resolved is an
    error, never "no such row". A flat config describes one repo, so its key covers every slug asked
    about: kept outside a checkout it cannot say which repo that is, and the current folder may be another."""
    sys.path.insert(0, HERE)
    import stu_env
    try:
        named = os.environ.get("STU_CONFIG")
        if named:
            raw = stu_env._load(os.path.expanduser(named))["rows"]
        else:
            raw = stu_env.resolve(require_config=True, forge_lookup=False)["_ROWS"]
    except (stu_env.NoConfig, stu_env.NotInRepo):
        return lambda slug: None
    except (stu_env.ConfigError, OSError) as e:
        raise Fail(EXIT_ERROR, "cannot read the Stu config: %s" % e)
    keyed = [r for r in raw if (r.get("merge_command") or "").strip()]
    if keyed and keyed[0].get("_flat"):
        r = keyed[0]
        return lambda slug: {"REPO_SLUG": slug, "MERGE_COMMAND": r["merge_command"].strip(),
                             "MERGE_METHOD": r.get("merge_method") or "squash"}
    try:
        found = [stu_env.resolve(repo=r["name"]) for r in keyed]
    except (stu_env.NoConfig, stu_env.NotInRepo, stu_env.ConfigError) as e:
        raise Fail(EXIT_ERROR, "cannot resolve a merge_command row: %s" % e)
    by_slug = {env["REPO_SLUG"].lower(): env for env in found}
    return lambda slug: by_slug.get(slug.lower())


def command_argv(env, pr, sha):
    import stu_env
    try:
        return stu_env.merge_argv(env["MERGE_COMMAND"], {
            "slug": env["REPO_SLUG"], "pr": str(pr), "sha": sha, "method": env["MERGE_METHOD"]})
    except stu_env.ConfigError as e:
        raise Fail(EXIT_ERROR, "merge_command: %s" % e)


def merge_row(a):
    """Fill `a` with what merge-at takes, from the row's config. -> the command's argv."""
    need(a, "row", "pr", "sha")
    sys.path.insert(0, HERE)
    import stu_env
    try:
        env = stu_env.resolve(repo=a["row"])
    except (stu_env.NoConfig, stu_env.NotInRepo, stu_env.ConfigError) as e:
        raise Fail(EXIT_ERROR, "cannot resolve row %s: %s" % (a["row"], e))
    if not env["MERGE_COMMAND"]:
        raise Fail(EXIT_ERROR, "row %s has no merge_command; use lock merge-at" % a["row"])
    if (env["MERGE_LOCK"] == "on") != bool(a.get("token")):
        raise Fail(EXIT_USAGE, "merge_lock is %s, so %s" % (env["MERGE_LOCK"], (
            "pass --token from lock take" if env["MERGE_LOCK"] == "on" else "pass no --token")))
    if env["MERGE_LOCK"] != "on":
        a["no-lock"] = True
    a["slug"], a["method"] = env["REPO_SLUG"], env["MERGE_METHOD"]
    return command_argv(env, a["pr"], a["sha"])


def command_act(argv, sha, st):
    """Run the row's merge command and print what its exit code means. -> (exit code, whether the
    outcome is known). Like forge_act, the child shares the flock."""
    limit = float(os.environ.get("STU_FLEET_ACT_TIMEOUT", "90"))
    try:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             text=True, errors="replace", pass_fds=(st.fh.fileno(),), start_new_session=True)
    except OSError as e:
        print("ERROR merge-refused cannot run %s: %s" % (argv[0], e.strerror or e))
        return EXIT_ERROR, True  # it never started, so nothing was merged
    try:
        st.note("%d %s" % (p.pid, " ".join(argv[1:])))
    except OSError:
        pass  # only the hung-write error loses its process group
    try:
        out, err = p.communicate(timeout=limit)
        rc, why = p.returncode, "exited %d" % p.returncode
    except subprocess.TimeoutExpired:
        out, err, rc, why = "", "", None, "timed out"
    said = " ".join(out.split())[:300]
    known = rc == 0 or (rc in (1, 2, 10) and bool(said))
    if not known:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass  # nothing left in it
        p.communicate()
        if rc in (1, 2, 10):
            why += " and gave no reason on stdout"
    try:
        st.note("")
    except OSError:
        pass
    sys.stderr.write(err)
    if not known:
        print("ERROR forge outcome unknown, merge_command %s%s" % (why, ": " + said if said else ""))
        return EXIT_ERROR, False
    if rc == 0:
        print("MERGED %s\nOK" % sha)
        return 0, True
    word, code = {10: ("OWNER", EXIT_OWNER), 2: ("WAITING", EXIT_WAITING),
                  1: ("ERROR merge-refused", EXIT_ERROR)}[rc]
    print("%s %s" % (word, said))
    return code, True


def command_check(argv):
    """-> True when the merge command, asked with --check, would merge now; None when it did not answer."""
    limit = float(os.environ.get("STU_FLEET_CHECK_TIMEOUT", "20"))
    try:
        p = subprocess.Popen(argv + ["--check"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return None
    try:
        rc = p.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.wait()
        return None
    return True if rc == 0 else False if rc in (1, 2, 10) else None


def forge_act(argv, st):
    """Run one stu-forge write, printing its output. -> (0 only if it ended in OK, else EXIT_ERROR;
    whether the outcome is known).

    The child shares the flock, so killing this process does not drop it mid-write.
    """
    verb, call, cmd = argv[0], " ".join(argv), os.environ.get("STU_FLEET_FORGE")
    argv = ([cmd] if cmd else [sys.executable, os.path.join(HERE, "stu_forge.py")]) + argv
    limit = float(os.environ.get("STU_FLEET_ACT_TIMEOUT", "90"))
    try:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             stdin=subprocess.DEVNULL, pass_fds=(st.fh.fileno(),), start_new_session=True)
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot run stu-forge: %s" % e)
    try:
        st.note("%d %s" % (p.pid, call))
    except OSError:
        pass  # only the hung-write error loses its process group
    why = "died"
    try:
        out, err = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        out, err, why = "", "", "timed out"
    lines = out.splitlines() or [""]
    ok = p.returncode == 0 and lines[-1] == "OK"
    known = ok or (p.returncode == EXIT_ERROR and lines[-1].startswith("ERROR "))
    if not known:  # the whole group, so no gh outlives the flock
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass  # nothing left in it
        p.communicate()
    try:
        st.note("")
    except OSError:
        pass
    sys.stdout.write(out)
    sys.stderr.write(err)
    if not known:
        print("ERROR forge outcome unknown, stu-forge %s %s" % (verb, why))
    return (0 if ok else EXIT_ERROR), known


def holder_gone(lock):
    """Observe the lock holder. -> (gone?, why) where why is merged|closed|label-gone|None."""
    state, labels, auto_on = forge_state(lock["slug"], lock["pr"])
    if state in ("merged", "closed"):
        return True, state
    label = lock.get("label") or ""
    # a PR with auto-merge still enabled is still armed, label or not
    if label and label not in labels and not auto_on:
        grace = float(os.environ.get("STU_FLEET_LABEL_GRACE", DEFAULT_GRACE))
        try:
            age = now_epoch() - parse_stamp(lock["taken_at"])
        except (KeyError, ValueError):
            age = 0.0
        if age > grace:
            return True, "label-gone"
    return False, None


def record_landing(doc, h, sha=None):
    if doc["hold"] is None:
        return False
    doc["landed_during_hold"].append({"slug": h["slug"], "pr": h["pr"],
                                      "sha": sha or h.get("sha") or "-", "at": stamp()})
    return True


# ---- hold -------------------------------------------------------------------------------


def disarm_line(lock):
    return "DISARM %s %s" % (ref(lock), lock.get("sha") or "-") if lock else "DISARM none"


def hold_status(doc):
    if doc["hold"] is None:
        print("HOLD none")
        return 0
    print("HOLD set %s (since %s)" % (doc["hold"]["reason"], doc["hold"].get("set_at", "?")))
    print(disarm_line(doc["lock"]))
    for e in doc["landed_during_hold"]:
        print("LANDED-DURING-HOLD %s#%s %s %s" % (e["slug"], e["pr"], e["sha"], e["at"]))
    return EXIT_HOLD


def cmd_hold(sub, a):
    if sub == "status":  # read-only: no flock, no forge (writes replace the file atomically)
        return hold_status(load(state_path(True)))
    with Locked(state_path(True)) as st:
        doc = st.doc
        if sub == "set":
            if not a.get("reason"):
                raise Fail(EXIT_USAGE, "hold set needs --reason")
            if doc["hold"] is None:
                doc["hold"] = {"reason": " ".join(a["reason"].split()), "set_at": stamp()}
                print("HOLD set %s" % doc["hold"]["reason"])
            else:
                print("HOLD already set %s" % doc["hold"]["reason"])
            doc["hold"]["disarm"] = (
                {"slug": doc["lock"]["slug"], "pr": doc["lock"]["pr"],
                 "sha": doc["lock"].get("sha")} if doc["lock"] else None)
            st.save()
            print(disarm_line(doc["lock"]))
            return 0
        if sub == "clear":
            if doc["hold"] is None:
                print("HOLD none")
            else:
                print("HOLD cleared; nothing re-armed")
            for e in doc["landed_during_hold"]:
                print("LANDED-DURING-HOLD %s#%s %s %s" % (e["slug"], e["pr"], e["sha"], e["at"]))
            doc["hold"] = None
            doc["landed_during_hold"] = []
            st.save()
            return 0
        raise Fail(EXIT_USAGE, "unreachable")


# ---- lock -------------------------------------------------------------------------------


def need(a, *names):
    for n in names:
        if not a.get(n):
            raise Fail(EXIT_USAGE, "missing --%s" % n)


def check_ids(a):
    if "pr" in a and not re.fullmatch(r"[0-9]+", a["pr"]):
        raise Fail(EXIT_USAGE, "--pr must be a number")
    if "slug" in a and not re.fullmatch(r"[^/\s]+/[^/\s]+", a["slug"]):
        raise Fail(EXIT_USAGE, "--slug must be owner/repo")
    if "sha" in a and not re.fullmatch(r"[0-9a-f]{7,64}", a["sha"]):
        raise Fail(EXIT_USAGE, "--sha must be hex")


def refuse(code, text):
    print("REFUSED " + text)
    return code


RELEASE_NEXT = ("NEXT re-gate that PR (a finished arm or merge-at settles it), or dispatch revoke-only for "
                "it, which releases the lock without --token")


def cmd_lock(sub, a):
    check_ids(a)
    if sub == "status":
        doc = load(state_path(True))
        lock = doc["lock"]
        print("LOCK none" if not lock else "LOCK %s %s since %s" % (
            ref(lock), lock.get("sha") or "-", lock.get("taken_at", "?")))
        return 0
    if sub == "release":
        need(a, "pr")
        with Locked(state_path(True)) as st:
            lock = st.doc["lock"]
            if not lock or str(lock["pr"]) != a["pr"] or \
                    (a.get("slug") and lock["slug"] != a["slug"]):
                print("LOCK not held for PR %s" % a["pr"])
                return 0
            if a.get("token") and (lock.get("token") != a["token"]
                                   or lock.get("acted", a["token"]) != a["token"]):
                print("LOCK kept %s (another gate's)" % ref(lock))
                print(RELEASE_NEXT)
                return 0
            if a.get("token") and lock.get("writing"):
                print("LOCK kept %s (a forge write under it has no known outcome)" % ref(lock))
                print(RELEASE_NEXT)
                return 0
            if a.get("landed") and record_landing(st.doc, lock):
                print("LANDED-DURING-HOLD %s" % ref(lock))
            st.doc["lock"] = None
            st.save()
            print("LOCK released %s" % ref(lock))
            return 0
    if sub == "gated":
        need(a, "slug", "pr")
        if a.get("sha"):
            if len(a["sha"]) != 40:
                raise Fail(EXIT_USAGE, "--sha must be the full 40 characters")
            with Locked(state_path(True)) as st:
                record_gated(st.doc, a)
                st.doc["gated"][gated_key(a["slug"], a["pr"])]["asks"] = 0  # held elsewhere: not the command's ask
                st.save()
        rec = load(state_path(True))["gated"].get(gated_key(a["slug"], a["pr"]))
        print("GATED %s" % ((rec or {}).get("sha") or "none"))
        return 0
    command = None
    if sub == "merge-row":
        command = merge_row(a)
    need(a, "slug", "pr", "sha")
    if sub in ("arm", "merge-at", "merge-row"):
        need(a, "method")
        if bool(a.get("token")) == bool(a.get("no-lock")):
            raise Fail(EXIT_USAGE, "give one of --token or --no-lock")
        if sub != "merge-row" and command_rows()(a["slug"]):
            print("ERROR merge-command %s merges through its merge_command; use stu-fleet lock merge-row" % a["slug"])
            return EXIT_ERROR
        with Locked(state_path(True)) as st:
            doc, lock = st.doc, st.doc["lock"]
            if doc["hold"] is not None:
                return refuse(EXIT_HOLD, "fleet-hold: %s" % doc["hold"]["reason"])
            if not a.get("no-lock"):
                if lock and (lock["slug"] != a["slug"] or str(lock["pr"]) != a["pr"]):
                    return refuse(EXIT_LOCKED, "fleet-lock: held by %s" % ref(lock))
                if not lock or lock.get("sha") != a["sha"] or lock.get("token") != a["token"]:
                    return refuse(EXIT_LOCKED, "fleet-lock: no longer held by %s at %s" % (ref(a), a["sha"]))
                lock["acted"], lock["writing"] = a["token"], True  # on disk before the write starts
                st.save()
            if command:
                record_gated(doc, a)
                st.save()
                code, known = command_act(command, a["sha"], st)
                if code == EXIT_OWNER:
                    doc["gated"][gated_key(a["slug"], a["pr"])]["asks"] += 1
                if known and not a.get("no-lock"):
                    del lock["writing"]
                try:
                    st.save()
                except OSError:
                    pass  # stricter, never looser: the lock stays marked, the ask goes uncounted
                return code
            argv = [sub]
            for k in ("slug", "pr", "sha", "method", "label"):
                if a.get(k):
                    argv += ["--" + k, a[k]]
            if a.get("no-auto"):
                argv.append("--no-auto")
            if a.get("admin"):
                argv.append("--admin")
            code, known = forge_act(argv, st)
            if known and not a.get("no-lock"):
                del lock["writing"]
                try:
                    st.save()
                except OSError:
                    pass  # still marked as writing: only stricter
            return code
    with Locked(state_path(True)) as st:
        doc, lock = st.doc, st.doc["lock"]
        same = lock and lock["slug"] == a["slug"] and str(lock["pr"]) == a["pr"]
        if lock and not same:
            try:
                gone, why = holder_gone(lock)
            except Fail as e:
                if doc["hold"] is None:
                    return refuse(EXIT_FORGE, "fleet-lock: held by %s, %s" % (ref(lock), e.msg))
                gone, why = False, None  # the hold refuses below; nothing to assume
            if gone:
                if why == "merged":
                    record_landing(doc, lock)
                print("LOCK released %s (%s)" % (ref(lock), why))
                doc["lock"] = lock = None
                st.save()
        if doc["hold"] is not None:
            return refuse(EXIT_HOLD, "fleet-hold: %s" % doc["hold"]["reason"])
        if lock and not same:
            return refuse(EXIT_LOCKED, "fleet-lock: held by %s" % ref(lock))
        doc["lock"] = {"slug": a["slug"], "pr": int(a["pr"]), "sha": a["sha"],
                       "label": a.get("label") or "",
                       "taken_at": lock["taken_at"] if same else stamp()}
        if same:
            doc["lock"]["updated_at"] = stamp()
            if "token" not in lock:
                doc["lock"]["acted"] = "unknown"  # an older stu took it, and may have armed the PR
            for k in ("acted", "writing"):
                if k in lock:
                    doc["lock"][k] = lock[k]
        doc["lock"]["token"] = new_nonce()
        st.save()
        print("TOKEN %s" % doc["lock"]["token"])
        print("LOCK held %s %s" % (ref(doc["lock"]), a["sha"]))
        return 0


# ---- program file -----------------------------------------------------------------------

SLUG_RE = r"[A-Za-z0-9][A-Za-z0-9._-]*"
STATES = ("queued", "live", "settle", "relaunch", "owner", "done", "check", "checking")
NEXT_STATE = {"none": "done", "settle": "settle", "relaunch": "relaunch", "owner": "owner"}
HEADER_KEYS = ("Owner", "Max live lanes", "Cycle budget", "Judgment jobs", "Stop at",
               "Settle mode", "Merge lock", "Quota cap", "Fable cap", "Models", "Disk floor")
PCT_RE = r"(?:100|[1-9][0-9]?)%"
DISK_RE = r"[1-9][0-9]*G"
MODEL_NAMES = ("opus", "sonnet", "fable", "inherit")
MODEL_SEATS = ("supervisor", "judgment", "fallback")
STOP_AT_RE = r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)"
JUDGMENT_KINDS = ("groom", "audit", "design")
JOB_STATES = ("queued", "live", "verdict", "owner", "done")
USAGE_LIMIT_STOP = "usage limit"
SEC_RUNS, SEC_JUDGMENT, SEC_EXCLUDED, SEC_LIMITS, SEC_BOARD = (
    "runs", "judgment", "excluded", "limits", "board")


def section_of(heading):
    """Map a `## ...` heading to its section key, or None when it is not one of the five."""
    h = heading[2:].strip().lower()
    for key, word in ((SEC_RUNS, "runs"), (SEC_JUDGMENT, "judgment work"),
                      (SEC_EXCLUDED, "excluded"), (SEC_LIMITS, "machine limits"),
                      (SEC_BOARD, "fleet board")):
        if h == word or h.startswith(word + " ") or h.startswith(word + "("):
            return key
    return None


def read_text(path, what="file"):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Fail(EXIT_ERROR, "cannot read %s %s: %s" % (what, path, e))


def objective_facts(path):
    """-> (cap or None, counted lanes, mode) from an objective file's header lines and scoreboard.
    counted lanes = the number of `Lane: <name>` headings, at least 1 (plain runs, and an
    overnight run that has not written its lane blocks yet, count as one lane); mode is
    `overnight` when the header says `Mode: overnight`, else `plain`."""
    text = read_text(path, "objective")
    head = []
    for ln in text.splitlines():
        if ln.startswith("## "):
            break
        head.append(ln)
    m = re.search(r"\bCycle cap:\s*(\d+)", "\n".join(head))
    cap = int(m.group(1)) if m and int(m.group(1)) >= 1 else None
    mm = re.search(r"\bMode:\s*(\w+)", "\n".join(head))
    mode = "overnight" if mm and mm.group(1) == "overnight" else "plain"
    lanes = len(re.findall(r"(?m)^\s*(?:#+\s*)?Lane:\s*\S", text))
    return cap, max(1, lanes), mode


def resume_count(text):
    """The count a supervisor resuming from this objective starts from (the run skill's "The
    cycle cap", At Resume): the scoreboard's `Cycles used:` numerator in every `Run state:`,
    `/stu:settle` and `board settled` lines included, so a settle never grants a fresh cap; 0
    only for `fleet-relaunch <date>` (the coordinator's relaunch, counted against the fleet's
    cycle budget) or a missing field."""
    if "## Scoreboard" in text:
        text = text[text.index("## Scoreboard"):]
    state = re.search(r"(?m)^\s*Run state:\s*(.*)$", text)
    used = re.search(r"(?m)^\s*Cycles used:\s*(\d+)\s*/\s*\d+", text)
    if not state or not used or state.group(1).strip().startswith("fleet-relaunch"):
        return 0
    return int(used.group(1))


def split_list(v):
    return [x.strip() for x in v.split(",") if x.strip()]


NOTICE_IDS = ("cycle-80", "cycle-100", "judgment-80", "judgment-100", "stop-at",
              "quota-80", "fable-cap", "quota-failed")
V4_LINE = (r"- (%s) \| state: (\S+) \| cycles: (\d+) \| launches: (\d+) \| from: (\d+) \| "
           r"closed: (\d+) \| dry: (\d+) \| nonce: (\S+) \| agents: (\d+) \| out: (\d+) \| "
           r"draft: (.+?) \| written: (none|\d+(?:,\d+)*) \| handoff: (.+?) \| stop: (.+)" % SLUG_RE)
V3_LINE = (r"- (%s) \| state: (\S+) \| cycles: (\d+) \| launches: (\d+) \| from: (\d+) \| "
           r"closed: (\d+) \| dry: (\d+) \| nonce: (\S+) \| agents: (\d+) \| out: (\d+) \| "
           r"handoff: (.+?) \| stop: (.+)" % SLUG_RE)
V2_LINE = (r"- (%s) \| state: (\S+) \| cycles: (\d+) \| launches: (\d+) \| from: (\d+) \| "
           r"closed: (\d+) \| dry: (\d+) \| nonce: (\S+) \| handoff: (.+?) \| stop: (.+)" % SLUG_RE)
V1_LINE = (r"- (%s) \| state: (\S+) \| cycles: (\d+) \| launches: (\d+) \| from: (\d+) \| "
           r"handoff: (.+?) \| stop: (.+)" % SLUG_RE)
FLEET_LINE = r"- fleet \| judgment: (\d+) \| (?:agents: (\d+) \| out: (\d+) \| )?notices: (\S+)"


def parse_board_line(ln, where):
    """A v2 run line, or a v1 one (S9a's seven fields) read with closed 0, dry 0, nonce none."""
    ln = ln.rstrip("\n")
    m = re.fullmatch(V4_LINE, ln)
    if m and m.group(2) in STATES:
        g = m.groups()
        return {"slug": g[0], "state": g[1], "cycles": int(g[2]), "launches": int(g[3]),
                "from": int(g[4]), "closed": int(g[5]), "dry": int(g[6]), "nonce": g[7],
                "agents": int(g[8]), "out": int(g[9]), "draft": g[10],
                "written": [] if g[11] == "none" else [int(x) for x in g[11].split(",")],
                "handoff": g[12], "stop": g[13]}
    m = re.fullmatch(V3_LINE, ln)
    if m and m.group(2) in STATES:
        g = m.groups()
        return {"slug": g[0], "state": g[1], "cycles": int(g[2]), "launches": int(g[3]),
                "from": int(g[4]), "closed": int(g[5]), "dry": int(g[6]), "nonce": g[7],
                "agents": int(g[8]), "out": int(g[9]), "draft": "none", "written": [],
                "handoff": g[10], "stop": g[11]}
    m = re.fullmatch(V2_LINE, ln)
    if m and m.group(2) in STATES:
        g = m.groups()
        return {"slug": g[0], "state": g[1], "cycles": int(g[2]), "launches": int(g[3]),
                "from": int(g[4]), "closed": int(g[5]), "dry": int(g[6]), "nonce": g[7],
                "agents": 0, "out": 0, "draft": "none", "written": [], "handoff": g[8], "stop": g[9]}
    m = re.fullmatch(V1_LINE, ln)
    if m and m.group(2) in STATES:
        g = m.groups()
        return {"slug": g[0], "state": g[1], "cycles": int(g[2]), "launches": int(g[3]),
                "from": int(g[4]), "closed": 0, "dry": 0, "nonce": "none",
                "agents": 0, "out": 0, "draft": "none", "written": [], "handoff": g[5], "stop": g[6]}
    raise Fail(EXIT_ERROR, "%s: malformed board line %r; fix or delete it" % (where, ln.strip()))


JOB_LINE = (r"- job (%s) \| state: (\S+) \| dispatches: (\d+) \| output: (.+?) \| stop: (.+)"
            % SLUG_RE)


def parse_job_line(ln, where):
    m = re.fullmatch(JOB_LINE, ln.rstrip("\n"))
    if not m or m.group(2) not in JOB_STATES:
        raise Fail(EXIT_ERROR, "%s: malformed job line %r; fix or delete it" % (where, ln.strip()))
    return {"slug": m.group(1), "state": m.group(2), "dispatches": int(m.group(3)),
            "output": m.group(4), "stop": m.group(5)}


def job_line(j):
    clean = lambda v: str(v).replace("|", "/").replace("\n", " ")
    return "- job %s | state: %s | dispatches: %d | output: %s | stop: %s" % (
        j["slug"], j["state"], j["dispatches"], clean(j["output"]) or "none", clean(j["stop"]) or "none")


def parse_fleet_line(ln, where):
    m = re.fullmatch(FLEET_LINE, ln.rstrip("\n"))
    notices = [] if not m or m.group(4) == "none" else m.group(4).split(",")
    if not m or any(x not in NOTICE_IDS for x in notices) or len(set(notices)) != len(notices):
        raise Fail(EXIT_ERROR, "%s: malformed fleet line %r; fix or delete it" % (where, ln.strip()))
    # agents and out on the line are totals derived from the run lines at every write; read, not trusted
    return {"judgment": int(m.group(1)), "notices": notices}


def board_line(b):
    clean = lambda v: str(v).replace("|", "/").replace("\n", " ")
    return ("- %s | state: %s | cycles: %d | launches: %d | from: %d | closed: %d | dry: %d | "
            "nonce: %s | agents: %d | out: %d | draft: %s | written: %s | handoff: %s | stop: %s") % (
        b["slug"], b["state"], b["cycles"], b["launches"], b["from"], b["closed"], b["dry"],
        b["nonce"], b["agents"], b["out"], clean(b["draft"]) or "none",
        ",".join(str(n) for n in sorted(b["written"])) or "none",
        clean(b["handoff"]) or "none", clean(b["stop"]) or "none")


def fleet_line(f, board):
    """The fleet line; agents and out are the sums over the run lines `board`."""
    return "- fleet | judgment: %d | agents: %d | out: %d | notices: %s" % (
        f["judgment"], sum(b["agents"] for b in board), sum(b["out"] for b in board),
        ",".join(f["notices"]) or "none")


def parse_program(text):
    """The one parse function. -> program dict; problems (list of `line N BLOCKED: ...`) in
    prog["problems"]. Raises Fail(EXIT_ERROR) for a malformed or foreign board line."""
    lines = text.splitlines(keepends=True)
    prog = {"name": "", "header": {}, "runs": [], "judgment": [], "board": {}, "problems": [],
            "board_span": None, "lines": lines, "fleet": {"judgment": 0, "notices": []},
            "jobboard": {}}
    fleet_seen = False
    bad = prog["problems"]

    def block(n, detail):
        bad.append("line %d BLOCKED: %s" % (n, detail))

    sec, start = None, 0
    seen_sections = set()
    for i, raw in enumerate(lines):
        n, ln = i + 1, raw.rstrip("\n")
        if ln.startswith("## "):
            if sec == SEC_BOARD:
                prog["board_span"] = (start, i)
            sec = section_of(ln)
            if sec is None:
                block(n, "unknown section %r; use Runs, Judgment work, Excluded, Machine "
                         "limits or Fleet board" % ln.strip())
                continue
            if sec in seen_sections:
                block(n, "section %r appears twice" % ln.strip())
            seen_sections.add(sec)
            if sec == SEC_BOARD:
                start = i
            continue
        if not ln.strip():
            continue
        if sec is None and ln.startswith("# "):
            prog["name"] = ln[2:].replace("Fleet program:", "").strip()
            continue
        if sec is None:
            m = re.match(r"([A-Z][A-Za-z ]*?):\s*(.*)$", ln)
            if not m:
                continue  # prose before the first section is ignored
            k, v = m.group(1), m.group(2).strip()
            if k not in HEADER_KEYS:
                block(n, "unknown header %r; the keys are %s" % (k, ", ".join(HEADER_KEYS)))
            elif k in prog["header"]:
                block(n, "header %r appears twice" % k)
            else:
                prog["header"][k] = (v, n)
        elif sec == SEC_RUNS:
            m = re.fullmatch(r"- (%s): (\S+) \| after: ([^|]+?) \| resources: ([^|]+?)"
                             r"(?: \| lanes: (\d+))?(?: \| check: #([1-9][0-9]*))?" % SLUG_RE, ln)
            if not m:
                block(n, "run line must be '- <slug>: <objective path> | after: <slug or none> "
                         "| resources: <names> [| lanes: <n>] [| check: #<issue>]'")
                continue
            after = [] if m.group(3).strip() == "none" else split_list(m.group(3))
            res = [] if m.group(4).strip() == "none" else split_list(m.group(4))
            prog["runs"].append({"slug": m.group(1), "objective": m.group(2), "after": after,
                                 "resources": res, "line": n,
                                 "declared": int(m.group(5)) if m.group(5) else None,
                                 "check": int(m.group(6)) if m.group(6) else None})
        elif sec == SEC_JUDGMENT:
            m = re.fullmatch(r"- (%s): (\S+) \| scope: (.+?) \| output: (\S+) \| feeds: (\S+)"
                             % SLUG_RE, ln)
            if not m or m.group(2) not in JUDGMENT_KINDS:
                block(n, "judgment line must be '- <slug>: <groom|audit|design> | scope: <one "
                         "line> | output: <path> | feeds: <run slug or none>'")
                continue
            prog["judgment"].append({"slug": m.group(1), "kind": m.group(2), "scope": m.group(3),
                                     "output": m.group(4), "feeds": m.group(5), "line": n})
        elif sec == SEC_BOARD:
            if fleet_seen:
                raise Fail(EXIT_ERROR, "line %d: the fleet line must be the last line of the "
                                       "board; fix or delete the lines after it" % n)
            if re.match(r"- fleet\b", ln):
                prog["fleet"] = parse_fleet_line(ln, "line %d" % n)
                fleet_seen = True
                continue
            if re.match(r"- job ", ln):
                j = parse_job_line(ln, "line %d" % n)
                if j["slug"] in prog["jobboard"]:
                    raise Fail(EXIT_ERROR, "line %d: board names job %s twice; delete one line"
                               % (n, j["slug"]))
                prog["jobboard"][j["slug"]] = j
                continue
            if prog["jobboard"]:
                raise Fail(EXIT_ERROR, "line %d: a run line comes after a job line; the job lines "
                                       "follow the run lines" % n)
            b = parse_board_line(ln, "line %d" % n)
            if b["slug"] in prog["board"]:
                raise Fail(EXIT_ERROR, "line %d: board names %s twice; delete one line" % (n, b["slug"]))
            prog["board"][b["slug"]] = b
    if sec == SEC_BOARD:
        prog["board_span"] = (start, len(lines))
    validate_program(prog, block)
    for slug in prog["board"]:
        if slug not in [r["slug"] for r in prog["runs"]]:
            raise Fail(EXIT_ERROR, "board line for %r, which is not in Runs; delete the line "
                                   "or add the run" % slug)
    for slug in prog["jobboard"]:
        if slug not in [j["slug"] for j in prog["judgment"]]:
            raise Fail(EXIT_ERROR, "board line for job %r, which is not under Judgment work; "
                                   "delete the line or add the job" % slug)
    return prog


def validate_program(prog, block):
    h = prog["header"]
    if "Owner" not in h or not h["Owner"][0]:
        block(1, "Owner: is required")
    if "Settle mode" not in h or h["Settle mode"][0] not in ("draft", "auto-narrow"):
        block(h.get("Settle mode", ("", 1))[1], "Settle mode: is required, draft | auto-narrow")
    pos = lambda v: re.fullmatch(r"[0-9]+", v) and int(v) >= 1
    if "Max live lanes" in h and not pos(h["Max live lanes"][0]):
        block(h["Max live lanes"][1], "Max live lanes: must be a positive integer")
    for k in ("Cycle budget", "Judgment jobs"):
        if k in h and h[k][0] != "none" and not pos(h[k][0]):
            block(h[k][1], "%s: must be a positive integer or none" % k)
    if "Stop at" in h and h["Stop at"][0] != "none":
        v = h["Stop at"][0]
        ok = bool(re.fullmatch(STOP_AT_RE, v))
        if ok:
            try:
                datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                ok = False
        if not ok:
            block(h["Stop at"][1], "Stop at: must be an ISO-8601 time with an offset "
                                   "(2026-11-12T18:00:00+00:00) or none")
    if "Merge lock" in h and h["Merge lock"][0] not in ("on", "off"):
        block(h["Merge lock"][1], "Merge lock: must be on or off")
    for k in ("Quota cap", "Fable cap"):
        if k in h and h[k][0] != "none" and not re.fullmatch(PCT_RE, h[k][0]):
            block(h[k][1], "%s: must be a whole percent from 1 to 100 (88%%) or none" % k)
        elif k in h and h[k][0] != "none" and not quota_command():
            block(h[k][1], "%s: needs a quota source, but the Stu config has no quota_command; "
                           "set it, or use none" % k)
    if "Disk floor" in h and h["Disk floor"][0] != "none" and not re.fullmatch(DISK_RE, h["Disk floor"][0]):
        block(h["Disk floor"][1], "Disk floor: must be whole gigabytes (100G) or none")
    if "Fable cap" in h and h["Fable cap"][0] != "none" and "Models" not in h:
        block(h["Fable cap"][1], "Fable cap: needs a Models: line, so the cap has a fallback "
                                 "to switch fable seats to")
    if "Models" in h:
        _, bad = parse_models(h["Models"][0])
        if bad:
            block(h["Models"][1], "Models: %s" % bad)
    slugs = {}
    for r in prog["runs"]:
        if r["slug"] in slugs:
            block(r["line"], "run %s appears twice (first at line %d)" % (r["slug"], slugs[r["slug"]]))
        slugs[r["slug"]] = r["line"]
    if not prog["runs"]:
        block(1, "no runs: add '- <slug>: <objective path> | after: none | resources: none' "
                 "under '## Runs'")
    fed = {}
    for j in prog["judgment"]:
        if j["feeds"] != "none":
            fed.setdefault(j["feeds"], []).append(j["slug"])
    for r in prog["runs"]:
        if r["slug"] == "fleet":
            block(r["line"], "run slug 'fleet' is reserved for the board's fleet line")
        r["cap"], r["lanes"], r["mode"] = None, max(1, r["declared"] or 1), "plain"
        # a run some judgment line feeds waits for its objective: what is wrong with the file is
        # kept for `next` (r["obj_problem"]) instead of blocking the program
        r["fed_by"], r["obj_problem"], r["pending"] = fed.get(r["slug"], []), None, False
        deferred = []

        def flag(detail, r=r, deferred=deferred):
            if r["fed_by"]:
                deferred.append(detail)
            else:
                block(r["line"], "run %s: %s" % (r["slug"], detail))

        if not r["objective"].startswith("/"):
            block(r["line"], "run %s: objective path %r is not absolute" % (r["slug"], r["objective"]))
        elif not os.path.isfile(r["objective"]):
            r["pending"] = True
            flag("objective %s does not exist" % r["objective"])
        else:
            try:
                r["cap"], counted, r["mode"] = objective_facts(r["objective"])
                r["lanes"] = max(r["declared"] or 0, counted, 1)
            except Fail as e:
                flag(e.msg)
            else:
                if r["declared"] is not None and r["declared"] < 1:
                    flag("lanes: must be a positive integer")
                elif r["mode"] == "overnight" and r["declared"] is None:
                    flag("its objective is Mode: overnight, so the Runs line "
                         "must declare '| lanes: <n>'")
                elif r["mode"] == "plain" and r["declared"] not in (None, 1):
                    flag("a plain objective runs one lane, but the Runs line "
                         "declares lanes: %d" % r["declared"])
                if r["cap"] is None:
                    flag("objective has no 'Cycle cap: <n>' line; a fleet "
                         "objective states its cap (startup stop)")
        mx = h.get("Max live lanes")
        if mx and pos(mx[0]) and r["lanes"] > int(mx[0]):
            flag("its objective declares %d lanes but Max live lanes: is %s; "
                 "raise the cap or cut the lanes" % (r["lanes"], mx[0]))
        r["obj_problem"] = "; ".join(deferred) or None
        for a in r["after"]:
            if a not in slugs:
                block(r["line"], "run %s: after: names %r, which is not a run" % (r["slug"], a))
            elif a == r["slug"]:
                block(r["line"], "run %s: after: names itself" % r["slug"])
    cyc = after_cycle(prog["runs"])
    if cyc:
        block(slugs[cyc[0]], "after: cycle among runs: %s" % " -> ".join(cyc + cyc[:1]))
    judged = {}
    for j in prog["judgment"]:
        if j["slug"] in judged:
            block(j["line"], "judgment job %s appears twice" % j["slug"])
        judged[j["slug"]] = True
        if j["slug"] in slugs:
            block(j["line"], "judgment job %s has the same slug as a run" % j["slug"])
        if j["slug"] == "fleet":
            block(j["line"], "judgment job slug 'fleet' is reserved for the board's fleet line")
        if j["feeds"] != "none" and j["feeds"] not in slugs:
            block(j["line"], "judgment job %s: feeds: names %r, which is not a run" % (
                j["slug"], j["feeds"]))


def after_cycle(runs):
    """-> a list of slugs forming a cycle in the after: graph, or []."""
    deps = {r["slug"]: [a for a in r["after"]] for r in runs}
    state = {}

    def visit(s, path):
        state[s] = 1
        for d in deps.get(s, []):
            if d not in deps:
                continue
            if state.get(d) == 1:
                return path[path.index(d):] if d in path else [d]
            if d not in state:
                got = visit(d, path + [d])
                if got:
                    return got
        state[s] = 2
        return []

    for r in runs:
        if r["slug"] not in state:
            got = visit(r["slug"], [r["slug"]])
            if got:
                return got
    return []


def load_program(path):
    prog = parse_program(read_text(path, "program"))
    prog["path"] = path
    return prog


def need_valid(prog):
    if prog["problems"]:
        for p in prog["problems"]:
            print(p)
        print("BLOCKED")
        return EXIT_INVALID
    return 0


def effective_board(prog):
    """Board lines in Runs order, a queued row for every run that has none."""
    out = []
    for r in prog["runs"]:
        out.append(prog["board"].get(r["slug"]) or {
            "slug": r["slug"], "state": "check" if r.get("check") else "queued", "cycles": 0, "launches": 0, "from": 0,
            "closed": 0, "dry": 0, "nonce": "none", "agents": 0, "out": 0, "draft": "none",
            "written": [], "handoff": "none", "stop": "none"})
    return out


def effective_jobs(prog):
    """Job lines in Judgment work order, a queued line for every job that has none (a v4 board)."""
    return [prog["jobboard"].get(j["slug"]) or {
        "slug": j["slug"], "state": "queued", "dispatches": 0, "output": "none", "stop": "none"}
        for j in prog["judgment"]]


def render_program(prog, board, fleet, jobs=()):
    """The program file text with its Fleet board section replaced by `board`, the job lines
    `jobs` and the fleet line."""
    lines = list(prog["lines"])
    body = ([board_line(b) + "\n" for b in board] + [job_line(j) + "\n" for j in jobs] +
            [fleet_line(fleet, board) + "\n"])
    if prog["board_span"] is None:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        return "".join(lines) + ("\n" if lines else "") + "## Fleet board\n" + "".join(body)
    a, b = prog["board_span"]
    heading = lines[a] if lines[a].endswith("\n") else lines[a] + "\n"
    tail = ["\n"] if b < len(lines) else []
    return "".join(lines[:a]) + heading + "".join(body) + "".join(tail) + "".join(lines[b:])


class ProgramLocked:
    """Exclusive flock on <program>.lock; .prog is the program re-read under the lock."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        try:
            self.fh = open(self.path + ".lock", "a")
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        except OSError as e:
            raise Fail(EXIT_ERROR, "cannot lock %s: %s" % (self.path, e))
        try:
            self.prog = load_program(self.path)
        except BaseException:
            self.fh.close()
            raise
        return self

    def write(self, board, jobs=None):
        atomic_write(self.path, render_program(
            self.prog, board, self.prog["fleet"],
            effective_jobs(self.prog) if jobs is None else jobs), prefix=".fleet-program-")

    def __exit__(self, *exc):
        self.fh.close()
        return False


# ---- program, board, spend, next --------------------------------------------------------


def scoreboard(text):
    """The objective text from `## Scoreboard` on (all of it when there is no such heading)."""
    return text[text.index("## Scoreboard"):] if "## Scoreboard" in text else text


def closed_ids(text):
    """The distinct unit IDs in an objective's `Closed:` lines (the union across `Lane:` blocks;
    `NONE` is none). The line is split on commas and the first word of each item is the ID.
    Annotated entries with inner commas, or a list wrapped onto a continuation line, miscount;
    that makes the loop guard trip earlier, never later."""
    ids = set()
    for m in re.finditer(r"(?m)^\s*Closed:[ \t]*(.*)$", scoreboard(text)):
        for item in m.group(1).split(","):
            word = item.split()[0] if item.split() else ""
            if word and word != "NONE":
                ids.add(word)
    return ids


def closed_count(text):
    return len(closed_ids(text))


def cycles_used(text):
    m = re.search(r"(?m)^\s*Cycles used:\s*(\d+)\s*/\s*\d+", scoreboard(text))
    return int(m.group(1)) if m else 0


def last_handoff(text):
    m = re.search(r"(?m)^\s*Last handoff:[ \t]*(\S.*?)\s*$", scoreboard(text))
    return m.group(1) if m else "none"


def new_nonce():
    override = os.environ.get("STU_FLEET_NONCE")  # tests only
    return override or "stu-" + secrets.token_hex(8)


def begin_launch(run, b):
    """What `board launch` does to a board line; -> the new nonce."""
    text = read_text(run["objective"], "objective")
    b["from"] = resume_count(text)
    b["closed"] = closed_count(text)
    b["state"] = "live"
    b["draft"], b["written"] = "none", []
    b["launches"] += 1
    b["nonce"] = new_nonce()
    return b["nonce"]


def loop_guard(run, b):
    """Always on. Count the closed IDs now; a launch that closed nothing new adds to `dry`.
    A `relaunch` outcome with dry >= 2 becomes `owner`."""
    now = closed_count(read_text(run["objective"], "objective"))
    b["dry"] = b["dry"] + 1 if now <= b["closed"] else 0
    if b["state"] == "relaunch" and b["dry"] >= 2:
        b["state"] = "owner"
        b["stop"] = "loop guard \u2014 2 launches closed no unit; last stop: %s" % b["stop"]


# ---- standing limits: readings and models -----------------------------------------------


def parse_models(v):
    """-> ({seat: model}, None) for `supervisor <m>; judgment <m>; fallback <m>`, else (None, why)."""
    out = {}
    for part in [x.strip() for x in v.split(";") if x.strip()]:
        m = re.fullmatch(r"(%s) (%s)" % ("|".join(MODEL_SEATS), "|".join(MODEL_NAMES)), part)
        if not m:
            return None, ("%r is not '<seat> <model>' with seat %s and model %s" % (
                part, "|".join(MODEL_SEATS), "|".join(MODEL_NAMES)))
        if m.group(1) in out:
            return None, "%s appears twice" % m.group(1)
        out[m.group(1)] = m.group(2)
    if set(out) != set(MODEL_SEATS):
        return None, "must name all of supervisor, judgment and fallback, as 'supervisor <m>; judgment <m>; fallback <m>'"
    if out["fallback"] not in ("opus", "sonnet"):
        return None, "fallback must be opus or sonnet (it replaces fable and inherit at the Fable cap)"
    return out, None


def config_values():
    """The Stu config's values for this repo, or {} when there is none. A config that exists but
    is wrong surfaces its own message (exit 3)."""
    sys.path.insert(0, HERE)
    import stu_env
    try:
        return stu_env.resolve(require_config=True)
    except stu_env.NoConfig:
        return {}
    except Exception as e:
        raise Fail(EXIT_ERROR, "cannot read the Stu config: %s" % e)


def quota_command():
    """The command that prints the week's usage, or "". STU_FLEET_QUOTA_COMMAND (tests only)
    replaces the config's `quota_command`."""
    override = os.environ.get("STU_FLEET_QUOTA_COMMAND")
    if override is not None:
        return override.strip()
    return (config_values().get("QUOTA_COMMAND") or "").strip()


def ledger_counter(cfg, inbox):
    """None for the files backend (the sweep counts inbox files itself), else a function that
    returns the open-entry count from stu-ledger, or None when kata cannot be read."""
    if (cfg.get("LEDGER_BACKEND") or "files") != "kata":
        return None
    sys.path.insert(0, HERE)
    import stu_ledger
    project = cfg.get("LEDGER_KATA_PROJECT") or cfg.get("PROJECT") or ""

    def count():
        try:
            return len(stu_ledger.open_entries("kata", inbox or "", project))
        except stu_ledger.Fail:
            return None
    return count


def cleanup_command():
    """The project's disk cleanup command, or "". STU_FLEET_CLEANUP_COMMAND (tests only) replaces
    the config's `cleanup_command`."""
    override = os.environ.get("STU_FLEET_CLEANUP_COMMAND")
    if override is not None:
        return override.strip()
    return (config_values().get("CLEANUP_COMMAND") or "").strip()


def read_quota(cmd):
    """-> ({"seven_day": pct, "seven_day_fable": pct}, None), or (None, why) when the command
    fails, times out or prints no `seven_day:` line."""
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None, "quota command timed out"
    except OSError as e:
        return None, "quota command cannot run: %s" % e
    if p.returncode != 0:
        return None, "quota command exited %d" % p.returncode
    got = {}
    for key in ("seven_day", "seven_day_fable"):
        m = re.search(r"^\s*%s:\s*(\d+(?:\.\d+)?)%%" % key, p.stdout, re.M)
        if m:
            got[key] = float(m.group(1))
    if "seven_day" not in got:
        return None, "quota command printed no seven_day line"
    return got, None


def free_gb(program):
    """Free gigabytes on the volume holding the run home (STU_FLEET_FREE_GB, tests only, replaces
    the reading)."""
    override = os.environ.get("STU_FLEET_FREE_GB")
    if override is not None:
        return float(override)
    path = config_values().get("RUN_HOME")
    if not path:
        # no Stu config: the default run home, as state_path resolves it
        sys.path.insert(0, HERE)
        import stu_env
        try:
            path = stu_env.resolve(require_config=False).get("RUN_HOME")
        except stu_env.NotInRepo:
            path = None
    if not path:
        raise Fail(EXIT_ERROR, "cannot read free disk space: no run home resolved from the Stu "
                               "config (run /stu:init), so the Disk floor cannot be checked")
    while path and not os.path.exists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    try:
        return shutil.disk_usage(path).free / float(1024 ** 3)
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot read free disk space at %s: %s" % (path, e))


def header_number(prog, key):
    v = prog["header"].get(key, ("none",))[0]
    return None if v == "none" else int(v.rstrip("%G"))


def take_readings(prog, program):
    """One reading of each standing limit the program sets, appended to <program>.limits.log.
    -> {"quota", "fable", "free": number or None, "err": why the quota reading failed or None,
    "ok": True when a quota reading succeeded}. A failed quota reading is not an exception."""
    r = {"quota": None, "fable": None, "free": None, "err": None, "ok": False}
    parts = []
    if header_number(prog, "Quota cap") is not None or header_number(prog, "Fable cap") is not None:
        got, why = read_quota(quota_command())
        if got is None:
            r["err"] = why
            parts.append("quota-failed %s" % why)
        else:
            r["ok"] = True
            r["quota"], r["fable"] = got["seven_day"], got.get("seven_day_fable")
            parts.append("seven_day=%g%%" % r["quota"])
            if r["fable"] is not None:
                parts.append("seven_day_fable=%g%%" % r["fable"])
            if header_number(prog, "Fable cap") is not None and r["fable"] is None:
                r["err"] = "quota command printed no seven_day_fable line"
                parts.append("quota-failed %s" % r["err"])
    if header_number(prog, "Disk floor") is not None:
        r["free"] = free_gb(program)
        parts.append("disk_free=%.1fG" % r["free"])
    if parts:
        try:
            with open(program + ".limits.log", "a") as fh:
                fh.write("%s %s\n" % (stamp(), " ".join(parts)))
        except OSError:
            pass  # the log is a record, never a gate
    return r


# ---- limits and the next policy ---------------------------------------------------------


def limits(prog, board, fleet, readings=None):
    """The one evaluation of the program's limits. -> dict of
    cycle (used, limit or None, spent), judgment (same), stop (text or None, passed), quota,
    fable (reading or None, cap or None, reached), disk (free or None, floor or None, below),
    qerr (why a quota reading failed, or None) and models (the seats' effective models, or None).
    `readings` is take_readings' result; without it no standing limit is reached."""
    rd = readings or {}
    h = {k: v[0] for k, v in prog["header"].items()}
    used = sum(b["cycles"] for b in board)
    raw = h.get("Cycle budget")
    # a run whose objective a judgment job has yet to write has no cap to add; with nothing known
    # there is no default limit yet (the budget is never 0)
    unstarted = {b["slug"] for b in board if b["state"] == "done" and b["stop"].startswith("check:")}
    caps = sum(r["cap"] or 0 for r in prog["runs"] if r["slug"] not in unstarted)
    limit = None if raw == "none" else int(raw) if raw else caps or None
    jraw = h.get("Judgment jobs", "none")
    jlimit = None if jraw == "none" else int(jraw)
    stop = h.get("Stop at")
    if stop == "none":
        stop = None
    passed = bool(stop) and now_epoch() >= datetime.fromisoformat(
        stop.replace("Z", "+00:00")).timestamp()
    def at(reading, cap, below=False):
        return (reading, cap, reading is not None and cap is not None and (
            reading < cap if below else reading >= cap))
    out = {"cycle": (used, limit, limit is not None and used >= limit),
           "judgment": (fleet["judgment"], jlimit, jlimit is not None and fleet["judgment"] >= jlimit),
           "stop": (stop, passed),
           "quota": at(rd.get("quota"), header_number(prog, "Quota cap")),
           "fable": at(rd.get("fable"), header_number(prog, "Fable cap")),
           "disk": at(rd.get("free"), header_number(prog, "Disk floor"), below=True),
           "qerr": rd.get("err"), "models": None}
    if "Models" in prog["header"]:
        models, _ = parse_models(prog["header"]["Models"][0])
        if models:
            if out["fable"][2]:
                # an inherited model may be fable, so it switches too
                models = dict(models, **{k: models["fallback"] for k, v in models.items()
                                         if v in ("fable", "inherit")})
            out["models"] = models
    return out


def fmt_num(x):
    return "%g" % round(x, 1)


def standing_holds(lim):
    """The reasons no new work starts: quota at its cap, disk below its floor."""
    out = []
    q, qcap, reached = lim["quota"]
    if reached:
        out.append("quota %s%% at cap %s%%" % (fmt_num(q), qcap))
    free, floor, below = lim["disk"]
    if below:
        out.append("disk %sG below floor %sG" % (fmt_num(free), floor))
    return out


def model_suffix(lim, seat):
    return " | model: %s" % lim["models"][seat] if lim["models"] else ""


def limit_text(lim):
    """Why a new dispatch is refused, or None. Cycle budget first."""
    used, limit, spent = lim["cycle"]
    if spent:
        return "cycle budget spent %d/%d" % (used, limit)
    if lim["stop"][1]:
        return "stop at %s passed" % lim["stop"][0]
    return None


def fmt_limit(t):
    return "%d/%s" % (t[0], "none" if t[1] is None else t[1])


def decide(prog, board, cap, lim):
    """The one policy: -> [(slug, word, text)] in Runs order, and the live lane count.
    word is start|wait|settle|owner|relaunch|live|done."""
    runs = {r["slug"]: r for r in prog["runs"]}
    jobmap = {j["slug"]: j for j in effective_jobs(prog)}
    live, held = 0, {}
    for slug, b in board.items():
        if b["state"] == "live":
            live += runs[slug]["lanes"]
            for x in runs[slug]["resources"]:
                held.setdefault(x, slug)
    shown_live = live
    out = []
    for r in prog["runs"]:
        b, slug = board[r["slug"]], r["slug"]
        hold = fed_hold(r, jobmap) if b["state"] == "queued" else None
        if hold:
            out.append((slug,) + hold)
        elif b["state"] == "check":
            if limit_text(lim):
                out.append((slug, "owner", limit_text(lim)))
            elif standing_holds(lim):
                out.append((slug, "wait", standing_holds(lim)[0]))
            else:
                out.append((slug, "check", "issue #%d" % r["check"]))
        elif b["state"] in ("queued", "relaunch"):
            unstarted = [x for x in r["after"] if board[x]["state"] == "done"
                         and board[x]["stop"].startswith("check:")]
            pending = [x for x in r["after"] if board[x]["state"] != "done"]
            clash = [(x, held[x]) for x in r["resources"] if x in held]
            word = "start" if b["state"] == "queued" else "relaunch"
            if unstarted:
                out.append((slug, "owner", "after %s not started" % ",".join(unstarted)))
            elif pending:
                out.append((slug, "wait", "after %s" % ",".join(pending)))
            elif clash:
                out.append((slug, "wait", "resource %s held by %s" % clash[0]))
            elif r["lanes"] > cap:
                out.append((slug, "owner", "needs %d lanes, cap %d" % (r["lanes"], cap)))
            elif live + r["lanes"] > cap:
                out.append((slug, "wait", "lane cap %d/%d" % (live, cap)))
            elif limit_text(lim):
                out.append((slug, "owner", limit_text(lim)))
            elif standing_holds(lim):
                out.append((slug, "wait", standing_holds(lim)[0]))
            else:
                out.append((slug, word, b["stop"] if word == "relaunch" else ""))
                live += r["lanes"]
                for x in r["resources"]:
                    held.setdefault(x, slug)
        elif b["state"] == "settle" and b["draft"] != "none":
            out.append((slug, "brief", ""))
        elif b["state"] == "settle":
            out.append((slug, "settle", "owner-only" if re.match(r"[23]\b", b["stop"]) else ""))
        elif b["state"] == "owner":
            out.append((slug, "owner", b["stop"]))
        else:
            out.append((slug, b["state"], ""))
    return out, shown_live


def fed_hold(r, jobs):
    """-> (word, text) when a run fed by judgment jobs cannot start yet, else None. `jobs` maps a
    job slug to its board line. wait while a feeding job is not done; once they are, owner when
    the objective is missing or fails an objective check."""
    notdone = [j for j in r["fed_by"] if jobs[j]["state"] != "done"]
    if notdone:
        return "wait", "fed by %s (%s)" % (notdone[0], jobs[notdone[0]]["state"])
    if r["obj_problem"]:
        return "owner", "fed by %s, objective missing or invalid: %s" % (
            r["fed_by"][0], r["obj_problem"])
    return None


def decide_jobs(prog, lim):
    """-> the `next` lines for the judgment jobs, in Judgment work order. A queued job is
    `judge <slug>` unless a usage limit paused judgment work, judgment jobs are spent or Stop at
    passed. Jobs take no lane and name no resources."""
    jobs = effective_jobs(prog)
    paused = any(j["state"] == "queued" and j["stop"] == USAGE_LIMIT_STOP for j in jobs)
    out = []
    for j in jobs:
        slug, st = j["slug"], j["state"]
        if st == "queued":
            if paused and j["stop"] == USAGE_LIMIT_STOP:
                out.append("owner job %s \u2014 usage limit; requeue this job to lift the pause "
                           "for all judgment work" % slug)
            elif paused:
                out.append("owner job %s \u2014 usage limit; groom, audit and design paused" % slug)
            elif lim["judgment"][2]:
                out.append("owner job %s \u2014 judgment jobs spent %s" % (slug, fmt_limit(lim["judgment"])))
            elif lim["stop"][1]:
                out.append("owner job %s \u2014 stop at %s passed" % (slug, lim["stop"][0]))
            elif standing_holds(lim):
                out.append("wait job %s \u2014 %s" % (slug, standing_holds(lim)[0]))
            else:
                out.append("judge %s%s" % (slug, model_suffix(lim, "judgment")))
        elif st == "owner":
            out.append("owner job %s \u2014 %s" % (slug, j["stop"]))
        elif st == "verdict":
            out.append("verdict job %s \u2014 %s" % (slug, j["output"]))
        else:
            out.append("%s job %s" % (st, slug))
    return out


VERIFIER_MODEL = "sonnet"  # the run skill's routing table gives the verifier this model


def decision_line(slug, word, text):
    if word == "settle":
        return "settle %s%s" % (slug, " " + text if text else "")
    if text:
        return "%s %s \u2014 %s" % (word, slug, text)
    return "%s %s" % (word, slug)


def new_notices(lim, seen):
    """-> [(id, text)] of the limit notices not yet in `seen`, in print order. The text is a Limits
    item of `report` (a sentence without its final full stop)."""
    out = []
    for key, name, pre in (("cycle", "cycle budget", "cycle"), ("judgment", "judgment jobs", "judgment")):
        used, limit, _ = lim[key]
        if limit is None:
            continue
        for pct in (80, 100):
            nid = "%s-%d" % (pre, pct)
            if used * 100 >= pct * limit and nid not in seen:
                out.append((nid, "%d%% of the %s is used (%d/%d)" % (pct, name, used, limit)))
    if lim["stop"][1] and "stop-at" not in seen:
        out.append(("stop-at", "Stop at %s has passed" % lim["stop"][0]))
    q, qcap, _ = lim["quota"]
    if q is not None and qcap is not None and q * 100 >= 80 * qcap and "quota-80" not in seen:
        out.append(("quota-80", "quota is at 80%% of its cap (%s%% of %s%%)" % (fmt_num(q), qcap)))
    f, fcap, freached = lim["fable"]
    if freached and "fable-cap" not in seen:
        fb = "; fable seats use %s" % lim["models"]["fallback"] if lim["models"] else ""
        out.append(("fable-cap", "the Fable cap is reached (%s%% of %s%%)%s" % (fmt_num(f), fcap, fb)))
    if lim["qerr"] and "quota-failed" not in seen:
        out.append(("quota-failed", "the quota reading failed (%s); the cap is not enforced until a "
                                    "reading succeeds" % lim["qerr"]))
    return out


# ---- program, board, spend, next --------------------------------------------------------


PLAIN_DEFAULTS = (("quota", "85%"), ("disk", "60G"),
                  ("models", "supervisor sonnet; judgment opus; fallback sonnet"))


def plain_issue_numbers(text):
    nums = []
    for tok in text.split(","):
        tok = tok.strip().lstrip("#")
        if not re.fullmatch(r"[1-9][0-9]*", tok):
            raise Fail(EXIT_USAGE, "--issues is a comma-separated list of issue numbers, got %r" % tok)
        nums.append(int(tok))
    return nums


def plain_name(nums):
    shown = "-".join(str(n) for n in nums[:3])
    return "issues-" + shown + ("-and-%d-more" % (len(nums) - 3) if len(nums) > 3 else "")


def plain_claimed(run_home, programs_skip=None):
    """-> {issue number: where} for issues another run already holds. An objective under handoffs/
    frees its issue only when its run is finished (`Run state: stopped` with a DONE line) or never
    started (a check stop: done, no launches, `check:` stop). Any other state, or any program board
    row for that objective that is not done, keeps the issue claimed. A `check: #<n>` run of
    another program whose board row is not done also holds its issue."""
    held, dropped, live, progs = {}, set(), set(), []
    for path in sorted(glob.glob(os.path.join(run_home, "runs", "*", "program.md"))):
        try:
            prog = load_program(path)
        except (Fail, OSError):
            print("could not read %s; its check lines were not considered" % path)
            continue
        board = {b["slug"]: b for b in effective_board(prog)}
        progs.append((path, prog, board))
        for r in prog["runs"]:
            b = board[r["slug"]]
            obj = os.path.abspath(r["objective"])
            if b["state"] != "done":
                live.add(obj)
            elif b["launches"] == 0 and b["stop"].startswith("check:"):
                dropped.add(obj)  # a run that never started holds nothing
    for path in sorted(glob.glob(os.path.join(run_home, "handoffs", "*-issue-*-objective.md"))):
        ap = os.path.abspath(path)
        m = re.search(r"-issue-([0-9]+)-objective\.md$", path)
        try:
            text = open(path, encoding="utf-8").read()
        except OSError:
            continue
        if not m:
            continue
        st = re.search(r"(?m)^Run state:\s*(.*)$", text)
        finished = bool(st and re.match(r"stopped\s*(?:\u2014|--|-)?\s*DONE\b", st.group(1).strip(), re.I))
        if ap in live or not (ap in dropped or finished):
            held.setdefault(int(m.group(1)), path)
    for path, prog, board in progs:
        for r in prog["runs"]:
            if r.get("check") and board[r["slug"]]["state"] != "done":
                held.setdefault(r["check"], path)
    return held


def unit_prefix(cfg):
    """`<home row>#` when the config's repos table has two or more rows, else "". run_check
    refuses a bare unit id in such a family (class id-form), so `program new` must not write one."""
    rows = cfg.get("_ROWS") or []
    if len(rows) >= 2 and rows[0].get("name"):
        return rows[0]["name"] + "#"
    return ""


def plain_objective(n, title, today, prefix=""):
    uid = "%s%d" % (prefix, n)
    return (
        "# Objective: issue #%d, %s\n\n"
        "Written %s. Mode: plain. Cycle cap: 4.\n\n"
        "## What done means\n\n"
        "Issue #%d is resolved: its described problem is fixed and the change is merged, or the run "
        "reports why it cannot be.\n\n"
        "## Units\n\n| ID | What it is | Contended resource |\n|---|---|---|\n| %s | %s | - |\n\n"
        "## Rulings already given\n\n"
        "## Scoreboard\n\n"
        "Run state:              running\n"
        "Cycles used:            0/4\n"
        "Units issued:           %s\n"
        "Ever issued:            %s\n"
        "Closed:                 NONE\n"
        "Merged:                 NONE\n"
        "Readied:                NONE\n"
        "Parked:                 NONE\n"
        "Outstanding:            %s\n"
        "Last handoff:           none\n" % (n, title, today, n, uid, title, uid, uid, uid))


def plain_create(path, text, created):
    """Create `path` exclusively; record it in `created` once it exists."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise Fail(EXIT_INVALID, "%s already exists; nothing was written" % path)
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot create %s: %s" % (path, e))
    created.append(path)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def plain_header(given, owner, cfg):
    """-> [(key, value, is_default)] for a program `program new` writes: the owner, draft settle,
    the merge lock matching the config, then each limit (stated, or its marked default)."""
    header = [("Owner", owner, False), ("Settle mode", "draft", False),
              ("Merge lock", os.environ.get("STU_FLEET_MERGE_LOCK") or cfg.get("MERGE_LOCK") or "off", False)]
    quota_default = bool(quota_command())
    for flag, key, _rx, _shape in LIMIT_FLAGS:
        if flag in given:
            header.append((key, given[flag], False))
        else:
            dflt = dict(PLAIN_DEFAULTS).get(flag)
            if flag == "quota":
                dflt = dflt if quota_default else "none"
            if dflt and not (flag == "fable"):
                header.append((key, dflt, True))
    return header


def plain_write(ddir, ppath, text, objs, run_home):
    """Create the objectives in `objs` and the program at `ppath`, each exclusively; a failure
    removes only what this call created (and `ddir` only if this call made it)."""
    if os.path.isdir(ddir) and os.listdir(ddir):
        raise Fail(EXIT_INVALID, "%s already holds files; a new program there would inherit their "
                                 "report and settle state; nothing was written (use --name)" % ddir)
    made_dir = not os.path.exists(ddir)
    created = []
    try:
        os.makedirs(ddir, exist_ok=True)
        os.makedirs(os.path.join(run_home, "handoffs"), exist_ok=True)
        for opath, otext in objs:
            plain_create(opath, otext, created)
        probs = parse_program(text)["problems"]
        if probs:
            raise Fail(EXIT_INVALID, "the program it would write fails program check: %s" % probs[0])
        plain_create(ppath, text, created)
        prog = load_program(ppath)
        if need_valid(prog):
            raise Fail(EXIT_INVALID, "the program it wrote fails program check; files removed")
    except BaseException:
        for p in created:  # only what this call created
            try:
                os.unlink(p)
            except OSError:
                pass
        if made_dir:
            try:
                os.rmdir(ddir)  # only a directory this call created
            except OSError:
                pass
        raise


def program_new_objective(a, given, cfg, run_home, owner):
    """program new --objective: a one-run program for an objective a coordinator already wrote
    (the run skill's coordinated mode). The objective is read, never written."""
    if "issues" in a:
        raise Fail(EXIT_USAGE, "--objective and --issues cannot be given together")
    opath = os.path.abspath(a["objective"])
    base = os.path.basename(opath)
    if not base.endswith("-objective.md"):
        raise Fail(EXIT_USAGE, "--objective must name a file ending -objective.md, got %s" % base)
    if os.path.realpath(os.path.dirname(opath)) != os.path.realpath(os.path.join(run_home, "handoffs")):
        raise Fail(EXIT_INVALID, "%s is not under %s; a supervisor finds its objective there, so "
                                 "nothing was written" % (opath, os.path.join(run_home, "handoffs")))
    if not os.path.isfile(opath):
        raise Fail(EXIT_INVALID, "objective %s does not exist; nothing was written" % opath)
    slug = base[:-len("-objective.md")]
    if not re.fullmatch(SLUG_RE, slug) or slug == "fleet":
        raise Fail(EXIT_USAGE, "the objective's run slug %r is not a usable run slug" % slug)
    lanes = a.get("lanes")
    if lanes is not None and not re.fullmatch(r"[1-9][0-9]*", lanes):
        raise Fail(EXIT_USAGE, "--lanes must be a positive integer, got %r" % lanes)
    text = read_text(opath, "objective")
    sb = text[text.index("## Scoreboard"):] if "## Scoreboard" in text else ""
    st = re.search(r"(?m)^\s*Run state:\s*(.*)$", sb)
    if not st:
        raise Fail(EXIT_INVALID, "objective %s has no scoreboard Run state; write it before the "
                                 "program (the run skill's Fresh run, steps 1 to 3)" % opath)
    if re.match(r"stopped\s*(?:\u2014|--|-)?\s*DONE\b", st.group(1).strip(), re.I):
        raise Fail(EXIT_INVALID, "objective %s is finished (%s); nothing to run" % (opath, st.group(1).strip()))
    real = os.path.realpath(opath)
    for path in sorted(glob.glob(os.path.join(run_home, "runs", "*", "program.md"))):
        # Identity is the resolved file, so a second name (a symlink) for a held objective is
        # caught. Any program that names it must load valid and show its run done; one that
        # cannot be read at all might name it. Either way: refuse rather than risk a second
        # supervisor on the same unit list.
        try:
            raw = read_text(path, "program")
        except Fail:
            raise Fail(EXIT_INVALID, "could not read %s, so whether it already runs %s is unknown; "
                                     "nothing was written" % (path, opath))
        # only the `## Runs` section can hold a run, malformed lines there included
        runs, sec = [], None
        for ln in raw.splitlines():
            if ln.startswith("## "):
                sec = section_of(ln)
            elif sec == SEC_RUNS:
                runs.append(ln)
        runs = "\n".join(runs)
        cands = re.findall(r"(?m)^\s*-\s*[^:\n]+:\s*(/[^|\n]*?)\s*(?:\||$)", runs)
        cands += re.findall(r"(/[^\s|]*\.md)", runs)
        if not any(os.path.realpath(c) == real for c in cands):
            continue
        prog = parse_program(raw)
        prog["path"] = path
        if prog["problems"]:
            raise Fail(EXIT_INVALID, "%s names %s but fails program check (%s); fix it first, "
                                     "nothing was written" % (path, opath, prog["problems"][0]))
        board = {b["slug"]: b for b in effective_board(prog)}
        for r in prog["runs"]:
            if os.path.realpath(r["objective"]) == real and board[r["slug"]]["state"] != "done":
                raise Fail(EXIT_INVALID, "objective %s is already run by %s (board state %s); "
                                         "nothing was written" % (opath, path, board[r["slug"]]["state"]))
    name = a.get("name") or slug + "-fleet"
    if not re.fullmatch(SLUG_RE, name):
        raise Fail(EXIT_USAGE, "--name must be letters, digits, . _ -")
    ddir = os.path.join(run_home, "runs", name)
    ppath = os.path.join(ddir, "program.md")
    header = plain_header(given, owner, cfg)
    lines = ["# Fleet program: %s" % name] + ["%s: %s" % (k, v) for k, v, d in header]
    lines += ["", "## Runs", "- %s: %s | after: none | resources: none%s" % (
        slug, opath, " | lanes: %s" % lanes if lanes else "")]
    plain_write(ddir, ppath, "\n".join(lines) + "\n", [], run_home)
    print("program: %s" % ppath)
    print("%s: queued" % slug)
    for k, v, d in header:
        print("%s: %s%s" % (k, v, " (default)" if d else ""))
    return 0


def program_new(a):
    """program new: write a program, one objective per issue, from issue numbers and limits; or,
    with --objective, a one-run program for an objective that already exists."""
    import fleet_sweep
    if "objective" not in a:
        need(a, "issues")
        if "lanes" in a:
            raise Fail(EXIT_USAGE, "--lanes goes with --objective only")
    given = {f[0]: normalize_limit(f[0], a[f[0]]) for f in LIMIT_FLAGS if f[0] in a}
    cfg = home_config(config_values())
    run_home = os.environ.get("STU_FLEET_RUN_HOME") or cfg.get("RUN_HOME")
    owner = os.environ.get("STU_FLEET_OWNER") or cfg.get("OWNER")
    if "objective" in a:
        if not (run_home and owner):
            raise Fail(EXIT_ERROR, "program new needs a Stu config with a run home and an owner")
        return program_new_objective(a, given, cfg, run_home, owner)
    nums = plain_issue_numbers(a["issues"])
    slug = os.environ.get("STU_FLEET_GITHUB_REPO") or cfg.get("GITHUB_REPO")
    if not (run_home and slug and owner):
        raise Fail(EXIT_ERROR, "program new needs a Stu config with a run home, a GitHub repo and an owner")
    name = a.get("name") or plain_name(list(dict.fromkeys(nums)))
    if not re.fullmatch(SLUG_RE, name):
        raise Fail(EXIT_USAGE, "--name must be letters, digits, . _ -")
    claimed = plain_claimed(run_home)
    runs, excluded, seen = [], [], set()
    for n in nums:  # read every issue first: a forge failure writes nothing
        if n in seen:
            excluded.append((n, "", "named twice"))
            continue
        seen.add(n)
        try:
            got = dict(ln.partition(" ")[::2] for ln in forge_lines(
                "issue-info", ["--slug", slug, "--issue", str(n)]))
        except fleet_sweep.ForgeError as e:
            if str(e) == "not-found":
                excluded.append((n, "", "not found"))
                continue
            raise Fail(EXIT_ERROR, "cannot read issue #%d from the forge (%s); nothing written" % (n, e))
        title = " ".join(got.get("TITLE", "").split()).replace("|", "/") or "(no title)"
        if got.get("STATE") != "open":
            excluded.append((n, title, "closed"))
        elif got.get("PULL") == "yes":
            excluded.append((n, title, "a pull request, not an issue"))
        elif n in claimed:
            excluded.append((n, title, "already in another run"))
        else:
            runs.append((n, title))
    if not runs:
        for n, title, why in excluded:
            print('#%d%s: not started, %s' % (n, ' "%s"' % title if title else "", why))
        raise Fail(EXIT_INVALID, "no issue is left to run; nothing written")
    today = stamp()[:10]
    ddir = os.path.join(run_home, "runs", name)
    ppath = os.path.join(ddir, "program.md")
    header = plain_header(given, owner, cfg)
    lines = ["# Fleet program: %s" % name] + [
        "%s: %s" % (k, v) for k, v, d in header]
    lines += ["", "## Runs"]
    objs = []
    for n, title in runs:
        opath = os.path.join(run_home, "handoffs", "%s-issue-%d-objective.md" % (today, n))
        objs.append((opath, plain_objective(n, title, today, unit_prefix(cfg))))
        lines.append("- issue-%d: %s | after: none | resources: none | check: #%d" % (n, opath, n))
    if excluded:
        lines += ["", "## Excluded"] + ["- #%d%s: %s" % (n, ' "%s"' % t if t else "", why)
                                         for n, t, why in excluded]
    text = "\n".join(lines) + "\n"
    for opath, _t in objs:
        if os.path.exists(opath):
            raise Fail(EXIT_INVALID, "%s already exists: that issue already has an objective dated "
                                     "today, and the same issue cannot get a second objective the "
                                     "same day; nothing was written" % opath)
    plain_write(ddir, ppath, text, objs, run_home)
    print("program: %s" % ppath)
    for n, title in runs:
        print('#%d "%s": checking' % (n, title))
    for n, title, why in excluded:
        print('#%d%s: not started, %s' % (n, ' "%s"' % title if title else "", why))
    for k, v, d in header:
        print("%s: %s%s" % (k, v, " (default)" if d else ""))
    return 0


def cmd_program(sub, a):
    if sub == "new":
        return program_new(a)
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    h = {k: v[0] for k, v in prog["header"].items()}
    print("program: %s" % (prog["name"] or "-"))
    print("owner: %s" % h["Owner"])
    print("settle-mode: %s" % h["Settle mode"])
    print("max-live-lanes: %s" % h.get("Max live lanes", "config"))
    print("cycle-budget: %s" % h.get("Cycle budget", "sum-of-caps"))
    print("judgment-jobs: %s" % h.get("Judgment jobs", "none"))
    print("stop-at: %s" % h.get("Stop at", "none"))
    print("merge-lock: %s" % h.get("Merge lock", "on"))
    print("quota-cap: %s" % h.get("Quota cap", "none"))
    print("fable-cap: %s" % h.get("Fable cap", "none"))
    print("models: %s" % h.get("Models", "inherit"))
    print("disk-floor: %s" % h.get("Disk floor", "none"))
    for r in prog["runs"]:
        if r["obj_problem"]:
            print("run %s: objective %s (fed by %s)%s" % (
                r["slug"], "pending" if r["pending"] else "invalid", r["fed_by"][0],
                "" if r["pending"] else ": " + r["obj_problem"]))
            continue
        print("run %s: objective %s | cap %d | lanes %d | after %s | resources %s" % (
            r["slug"], r["objective"], r["cap"], r["lanes"], ",".join(r["after"]) or "none",
            ",".join(r["resources"]) or "none"))
    for j in prog["judgment"]:
        print("judgment %s: %s | feeds %s" % (j["slug"], j["kind"], j["feeds"]))
    print("OK")
    return 0


def find_run(prog, slug):
    for r in prog["runs"]:
        if r["slug"] == slug:
            return r
    raise Fail(EXIT_USAGE, "--run %s is not a run in this program" % slug)


class ObjectiveRefusal(Exception):
    """Raised inside a rewrite_objective transform: refuse, write nothing."""


def find_run_state(lines):
    """-> (line index, current value) of the first `Run state:` line inside `## Scoreboard` (the
    heading line up to the next `## ` heading), or None. The one parser of that line."""
    at = next((i for i, ln in enumerate(lines) if ln.startswith("## Scoreboard")), None)
    if at is None:
        return None
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    for i in range(at, end):
        m = re.match(r"^[ \t]*Run state:[ \t]*([^\r\n]*)", lines[i])
        if m:
            return i, m.group(1).strip()
    return None


def rewrite_objective(path, transform):
    """The one objective writer: under a flock on <objective>.lock, read the file, call
    transform(lines) -> (changed lines or None for no change, result), replace the file
    atomically when the text changed. -> (refusal text or None, result). transform refuses by
    raising ObjectiveRefusal, before anything is written."""
    try:
        with open(path + ".lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
            lines = text.splitlines(keepends=True)
            try:
                out, result = transform(lines)
            except ObjectiveRefusal as e:
                return str(e), None
            new = "".join(lines if out is None else out)
            if new != text:
                atomic_write(path, new, prefix=".fleet-objective-")
            return None, result
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot rewrite objective %s: %s" % (path, e))


def set_run_state(path, date):
    """Write `Run state: fleet-relaunch <date>` over the first `Run state:` line inside the
    objective's `## Scoreboard`, nothing else changed. -> None, or the refusal text when there is
    no such scoreboard or line."""
    def transform(lines):
        at = find_run_state(lines)
        if not at:
            raise ObjectiveRefusal("fleet-board: %s has no '## Scoreboard' with a 'Run state:' line "
                                   "to rewrite" % path)
        m = re.match(r"^([ \t]*Run state:)[ \t]*[^\r\n]*(\r?\n?)$", lines[at[0]])
        lines[at[0]] = "%s fleet-relaunch %s%s" % (m.group(1), date, m.group(2))
        return None, None
    return rewrite_objective(path, transform)[0]


def previous_tree_refusal(run, b):
    """The one-supervisor-per-run guard for launch and relaunch, called before any write.
    -> refusal text, or None when the board line's previous nonce has no live agent. A nonce of
    `none`, or one no transcript carries, is nothing to refuse; several transcripts carrying one
    nonce refuse (fail closed). A finished root with a live descendant refuses."""
    nonce = b["nonce"]
    if nonce == "none":
        return None
    import agent_tree
    import fleet_actuals
    try:
        hits = fleet_actuals.supervisor_matches(nonce)
    except agent_tree.NotFound:
        return None  # a nonce that is not a launch nonce names no supervisor
    if not hits:
        return None
    if len(hits) > 1:
        return "fleet-board: %s previous nonce %s matches %d agent files (%s); stop it (operation 5) and retry" % (
            run["slug"], nonce, len(hits), ", ".join(h[1] for h in hits))
    sdir, root = hits[0]
    agents = agent_tree.load_agents(sdir)
    live = [x for x in agent_tree.walk(agents, root) if agents[x]["meta"].get("finished") is not True]
    if live:
        return ("fleet-board: %s previous supervisor %s (nonce %s) still has live agents: %s; "
                "stop it (operation 5) and retry" % (run["slug"], root, nonce, ", ".join(live)))
    return None


def board_set_cap(a):
    """board set-cap: rewrite only the objective header's `Cycle cap: <n>` (the match
    objective_facts reads), through the one objective writer. Refused (13) with no such header or
    N below the cycles used. The scoreboard's `Cycles used: n/cap` is supervisor-owned and keeps
    its old denominator until the supervisor's next cycle."""
    need(a, "cap")
    if not re.fullmatch(r"[1-9][0-9]*", a["cap"]):
        raise Fail(EXIT_USAGE, "--cap must be a positive whole number")
    new = int(a["cap"])
    with ProgramLocked(a["program"]) as st:
        rc = need_valid(st.prog)
        if rc:
            return rc
        run = find_run(st.prog, a["run"])
        path = run["objective"]

        def transform(lines):
            text = "".join(lines)
            head_end = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
            head = "".join(lines[:head_end])
            m = re.search(r"\bCycle cap:\s*(\d+)", head)
            if not m:
                raise ObjectiveRefusal("fleet-board: %s objective %s has no 'Cycle cap:' header "
                                       "line; nothing changed" % (run["slug"], path))
            used = cycles_used(text)
            if new < used:
                raise ObjectiveRefusal("fleet-board: %s has used %d cycles; a cap of %d is below "
                                       "that; nothing changed" % (run["slug"], used, new))
            out = head[:m.start(1)] + str(new) + head[m.end(1):] + "".join(lines[head_end:])
            return [out], (m.group(1), new)

        bad, got = rewrite_objective(path, transform)
        if bad:
            return refuse(EXIT_BOARD, bad)
        print("fleet-board: %s cycle cap %s -> %d" % (run["slug"], got[0], got[1]))
        return 0


def board_set_budget(a):
    """board set-budget: rewrite (or add) the program's `Cycle budget:` header line under the
    program lock, re-run the program check on the result (refused 1, file unchanged, if it fails),
    and refuse (13) N below the cycles used (sum of board `cycles`, as `spend` shows)."""
    need(a, "budget")
    raw = a["budget"]
    if raw != "none" and not re.fullmatch(r"[1-9][0-9]*", raw):
        raise Fail(EXIT_USAGE, "--budget must be a positive whole number or none")
    with ProgramLocked(a["program"]) as st:
        prog = st.prog
        rc = need_valid(prog)
        if rc:
            return rc
        used = sum(b["cycles"] for b in effective_board(prog))
        if raw != "none" and int(raw) < used:
            return refuse(EXIT_BOARD, "fleet-board: the fleet has used %d cycles; a budget of %s "
                          "is below that; nothing changed" % (used, raw))
        old = prog["header"].get("Cycle budget")
        rc = put_header(a["program"], prog, "Cycle budget", raw)
        if rc:
            return rc
        print("fleet-board: cycle budget %s -> %s" % (old[0] if old else "sum-of-caps", raw))
        return 0


def put_header(path, prog, key, value):
    """Rewrite (or add after the last header line) `key: value` in the program file, re-run the
    program check on the result and write it only if it passes. -> 0, or EXIT_INVALID with the
    problems printed and the file unchanged. The caller holds the program lock."""
    lines = list(prog["lines"])
    old = prog["header"].get(key)
    if old:
        at = old[1] - 1
        end = re.search(r"\r?\n?$", lines[at]).group(0)
        lines[at] = "%s: %s%s" % (key, value, end)
    else:
        at = max(n for _, n in prog["header"].values())  # after the last header line
        end = re.search(r"\r?\n?$", lines[at - 1]).group(0) or "\n"
        if not lines[at - 1].endswith("\n"):
            lines[at - 1] += end
        lines.insert(at, "%s: %s%s" % (key, value, end))
    text = "".join(lines)
    again = parse_program(text)
    if again["problems"]:
        for p in again["problems"]:
            print(p)
        print("BLOCKED")
        return EXIT_INVALID
    atomic_write(path, text, prefix=".fleet-program-")
    return 0


LIMIT_FLAGS = (("quota", "Quota cap", PCT_RE, "a whole percent like 88% or none"),
               ("fable", "Fable cap", PCT_RE, "a whole percent like 100% or none"),
               ("disk", "Disk floor", DISK_RE, "whole gigabytes like 100G or none"),
               ("models", "Models", None, "'supervisor <m>; judgment <m>; fallback <m>'"))


CHECK_VERDICTS = ("HOLDS", "STALE", "WRONG", "VACUOUS", "PARTIAL", "UNVERIFIED")
NO_VERDICT = "no verdict in the verifier return"


def parse_check_verdict(text):
    """-> (verdict or None, one line). The first non-blank line must be `PREMISE <VERDICT>`
    exactly (no bold, no preamble), no other line may start a verdict, and a WRONG must carry its
    `load-bearing because:` line; anything else is no verdict."""
    alt = "|".join(CHECK_VERDICTS)
    lines = text.splitlines()
    first = next((i for i, x in enumerate(lines) if x.strip()), None)
    if first is None:
        return None, ""
    m = re.match(r"PREMISE (%s)\b(.*)" % alt, lines[first])
    if not m or sum(1 for x in lines if re.match(r"\s*PREMISE (%s)\b" % alt, x)) != 1:
        return None, ""
    verdict = m.group(1)
    if verdict == "WRONG" and not any(
            re.search(r"load-bearing because:\s*\S", x) for x in lines):
        return None, ""
    rest = re.sub(r"^[\s\u2014\u2013:-]+", "", m.group(2)).strip()
    if not rest:
        rest = next((x.strip() for x in lines[first + 1:] if x.strip()), "")
    return verdict, " ".join(rest.split()).replace("|", "/")[:200]


def record_checked(a, run, b):
    """board checked: a verifier's return, or the owner's go or drop on a run not started. -> an
    exit code, or 0 with the board line changed in place."""
    name = run["slug"]
    if "owner" in a:
        need(a, "line")
        if "return" in a or "nonce" in a:
            raise Fail(EXIT_USAGE, "--owner goes with --line only")
        if a["owner"] not in ("go", "drop"):
            raise Fail(EXIT_USAGE, "--owner is go or drop")
        if b["launches"] != 0 or not b["stop"].startswith("check:") or b["state"] not in ("done", "owner"):
            return refuse(EXIT_BOARD, "fleet-board: %s is %s with %d launches, stop %r; an owner "
                                      "go or drop is only for a run not started" % (
                                          name, b["state"], b["launches"], b["stop"]))
        if a["owner"] == "drop":
            b["state"], b["stop"] = "done", "check: dropped by you"
            return 0
        words = " ".join(a["line"].split())
        ruling = "%s %s (by: owner)\n" % (stamp()[:10], words)

        def put(lines):
            for i, ln in enumerate(lines):
                if ln.strip().lower() == "## rulings already given":
                    j = i + 1
                    if j < len(lines) and not lines[j].strip():
                        j += 1
                    new = lines[:j] + [ruling]
                    if j >= len(lines) or lines[j].startswith("#"):
                        new.append("\n")
                    return new + lines[j:], None
            raise ObjectiveRefusal("fleet-board: %s has no '## Rulings already given' section; "
                                   "nothing written" % name)
        bad, _ = rewrite_objective(run["objective"], put)
        if bad:
            return refuse(EXIT_BOARD, bad)
        b["state"], b["stop"], b["nonce"] = "queued", "none", "none"
        return 0
    need(a, "return", "nonce")
    if b["state"] != "checking" or b["nonce"] != a["nonce"]:
        return refuse(EXIT_BOARD, "fleet-board: %s is %s with nonce %s; this return is late or "
                                  "not for this check" % (name, b["state"], b["nonce"]))
    verdict, line = parse_check_verdict(read_text(a["return"], "verifier return"))
    b["nonce"] = "none"
    if verdict in ("HOLDS", "PARTIAL"):
        b["state"], b["stop"] = "queued", "none"
    elif verdict in ("STALE", "WRONG"):
        b["state"], b["stop"] = "done", "check: %s %s" % (verdict, line or "no reason given")
    else:
        b["state"] = "owner"
        b["stop"] = "check: %s" % (line or verdict or NO_VERDICT) if verdict else "check: " + NO_VERDICT
    return 0


def normalize_limit(flag, v):
    """A limit flag's value as the program file spells it, or a usage refusal. Shared by
    `board set-limit` and `program new`."""
    _, _, rx, shape = [f for f in LIMIT_FLAGS if f[0] == flag][0]
    v = v.strip()
    if rx and v != "none" and re.fullmatch(r"[0-9]+", v):
        v += "G" if flag == "disk" else "%"  # `88` means 88%, `100` means 100G
    if (v != "none" or flag == "models") and not (re.fullmatch(rx, v) if rx else parse_models(v)[0]):
        raise Fail(EXIT_USAGE, "--%s must be %s" % (flag, shape))
    return v


def board_set_limit(a):
    """board set-limit: rewrite (or add) each standing-limit header named, under the program lock,
    re-running the program check on the result (refused 1, file unchanged, if it fails)."""
    # Models first: each write is re-checked alone, and a Fable cap needs a Models line
    given = sorted([f for f in LIMIT_FLAGS if f[0] in a], key=lambda f: f[0] != "models")
    if not given:
        raise Fail(EXIT_USAGE, "set-limit needs one of --quota, --fable, --models, --disk")
    new = {key: normalize_limit(flag, a[flag]) for flag, key, _rx, _shape in given}
    with ProgramLocked(a["program"]) as st:
        prog = st.prog
        rc = need_valid(prog)
        if rc:
            return rc
        before = {k: (prog["header"].get(k) or ("none",))[0] for k in new}
        with open(a["program"], encoding="utf-8", newline="") as f:
            original = f.read()
        done = False
        try:
            for key, v in new.items():
                rc = put_header(a["program"], prog, key, v)
                if rc:
                    return rc
                prog = load_program(a["program"])
            done = True
        finally:
            if not done:
                # all or nothing, on a refusal or an error: earlier headers in this call are undone
                atomic_write(a["program"], original, prefix=".program-")
        for key, v in new.items():
            print("fleet-board: %s %s -> %s" % (key.lower(), before[key], v))
        return 0


def cmd_board(sub, a):
    if sub == "show":
        prog = load_program(a["program"])
        rc = need_valid(prog)
        if rc:
            return rc
        runs = {r["slug"]: r for r in prog["runs"]}
        jobmap = {j["slug"]: j for j in effective_jobs(prog)}
        for b in effective_board(prog):
            print(board_line(b))
            hold = fed_hold(runs[b["slug"]], jobmap) if b["state"] == "queued" else None
            if hold and hold[0] == "wait":
                print("  wait: %s" % hold[1])
        for j in effective_jobs(prog):
            print(job_line(j))
        print(fleet_line(prog["fleet"], effective_board(prog)))
        return 0
    if sub in ("judgment", "judged", "verdict") or (sub in ("requeue", "idle") and "job" in a):
        if "run" in a:
            raise Fail(EXIT_USAGE, "--run and --job are mutually exclusive")
        return cmd_job(sub, a)
    if sub == "set-budget":
        return board_set_budget(a)
    if sub == "set-limit":
        return board_set_limit(a)
    need(a, "run")
    if sub == "set-cap":
        return board_set_cap(a)
    if sub in ("record", "draft", "settled"):
        need(a, "return")
    with ProgramLocked(a["program"]) as st:
        prog = st.prog
        rc = need_valid(prog)
        if rc:
            return rc
        run = find_run(prog, a["run"])
        board = effective_board(prog)
        b = [x for x in board if x["slug"] == run["slug"]][0]
        nonce = None
        idle_check = False
        if sub == "launch":
            if b["state"] != "queued":
                why = {"live": "never two supervisors on one unit list",
                       "done": "a done run is not launched again",
                       "relaunch": "a relaunch goes through board relaunch",
                       "settle": "requeue it first",
                       "owner": ("answer it with board checked --owner go|drop"
                                 if b["stop"].startswith("check:") else "requeue it first"),
                       "check": "its check has not run", "checking": "its check is running"}[b["state"]]
                return refuse(EXIT_BOARD, "fleet-board: %s is %s, not queued; %s" % (
                    run["slug"], b["state"], why))
            held = fed_hold(run, {j["slug"]: j for j in effective_jobs(prog)})
            if held:
                return refuse(EXIT_BOARD, "fleet-board: %s" % decision_line(run["slug"], *held))
            unstarted = [x["slug"] for x in board if x["slug"] in run["after"]
                         and x["state"] == "done" and x["stop"].startswith("check:")]
            if unstarted:
                return refuse(EXIT_BOARD, "fleet-board: %s waits on %s, which was not started" % (
                    run["slug"], ",".join(unstarted)))
            why = previous_tree_refusal(run, b)
            if why:
                return refuse(EXIT_BOARD, why)
            nonce = begin_launch(run, b)
            report_seed(a["program"], run, b["state"])
        elif sub == "relaunch":
            if b["state"] != "relaunch":
                return refuse(EXIT_BOARD, "fleet-board: %s is %s, not relaunch" % (
                    run["slug"], b["state"]))
            bmap = {x["slug"]: x for x in board}
            decided, _ = decide(prog, bmap, lane_cap(prog), limits(
                prog, board, prog["fleet"], take_readings(prog, a["program"])))
            slug, word, text = [d for d in decided if d[0] == run["slug"]][0]
            if word != "relaunch":
                return refuse(EXIT_BOARD, "fleet-board: policy says %s for %s now, not relaunch" % (
                    decision_line(slug, word, text), run["slug"]))
            why = previous_tree_refusal(run, b)
            if why:
                return refuse(EXIT_BOARD, why)
            bad = set_run_state(run["objective"], stamp()[:10])
            if bad:
                return refuse(EXIT_BOARD, bad)
            nonce = begin_launch(run, b)
            if b["stop"].startswith(HANDED):  # closing these again is progress to the loop guard
                b["closed"] = max(0, b["closed"] - len(b["stop"][len(HANDED):].split(", ")))
        elif sub == "check-start":
            if b["state"] != "check":
                return refuse(EXIT_BOARD, "fleet-board: %s is %s, not check" % (run["slug"], b["state"]))
            decided, _ = decide(prog, {x["slug"]: x for x in board}, lane_cap(prog), limits(
                prog, board, prog["fleet"], take_readings(prog, a["program"])))
            slug, word, text = [d for d in decided if d[0] == run["slug"]][0]
            if word != "check":
                return refuse(EXIT_BOARD, "fleet-board: policy says %s for %s now, not check" % (
                    decision_line(slug, word, text), run["slug"]))
            b["state"] = "checking"
            b["nonce"] = nonce = new_nonce()
        elif sub == "checked":
            rc = record_checked(a, run, b)
            if rc:
                return rc
        elif sub == "idle" and b["state"] == "checking":
            b["state"], b["nonce"] = "check", "none"
            idle_check = True  # no supervisor ran, so there are no actuals to take
        elif sub == "idle":
            if b["state"] != "live":
                return refuse(EXIT_BOARD, "fleet-board: %s is %s, not live; nothing is idle" % (
                    run["slug"], b["state"]))
            text = read_text(run["objective"], "objective")
            used = cycles_used(text)
            if used < b["from"]:
                return refuse(EXIT_BOARD, "fleet-board: %s shows %d cycles used but resumed from "
                                          "%d; a negative delta is never clamped, so check the "
                                          "objective's scoreboard" % (run["slug"], used, b["from"]))
            b["cycles"] += used - b["from"]
            b["state"] = "relaunch"
            b["stop"] = "idle \u2014 no return"
            b["handoff"] = last_handoff(text)
            b["draft"], b["written"] = "none", []
            loop_guard(run, b)
        elif sub == "requeue":
            if b["state"] == "owner" and b["stop"].startswith("check:"):
                return refuse(EXIT_BOARD, "fleet-board: %s stopped at its check (%s); requeue would "
                                          "skip the owner's answer; use board checked --owner go|drop "
                                          "--line TEXT" % (run["slug"], b["stop"]))
            if b["state"] not in ("settle", "relaunch", "owner"):
                return refuse(EXIT_BOARD, "fleet-board: %s is %s; only settle, relaunch or "
                                          "owner can be requeued" % (run["slug"], b["state"]))
            b["state"] = "queued"
            b["draft"], b["written"] = "none", []
        elif sub == "draft":
            rc = record_draft(run, b, a["return"])
            if rc:
                return rc
            write_settle_counts(a["program"], run["slug"], None, (), ())
        elif sub == "settled":
            rc, last = record_settled(a["program"], run, b, a["return"])
            if rc:
                return rc
            st.write(board)
            print(board_line(b))
            print(last)
            return 0
        else:  # record
            rc = record_return(run, b, a["return"])
            if rc:
                return rc
        entry = None
        if sub in ("record", "idle") and not idle_check:
            entry = take_actuals(run["slug"], b)
        st.write(board)
        print(board_line(b))
        if sub == "checked" and "owner" not in a and b["stop"].startswith("check: STALE") and run.get("check"):
            # An already-fixed issue gets its evidence on the issue, so the run's end is not silent
            print("comment: issue #%d | evidence: %s" % (run["check"], os.path.abspath(a["return"])))
        if entry is not None:
            if "unavailable" in entry:
                print("actuals: unavailable \u2014 %s" % entry["unavailable"])
            append_actuals(a["program"], entry)
        if sub == "relaunch":
            used, limit, _spent = limits(prog, board, prog["fleet"])["cycle"]
            if limit is None:
                print("cap: this launch starts at 0/%s; no fleet cycle budget is set (%d used)" % (
                    run["cap"], used))
            else:
                print("cap: this launch starts at 0/%s; the fleet cycle budget %d/%s bounds it" % (
                    run["cap"], used, limit))
        if nonce:
            print("nonce: %s" % nonce)
        return 0


def actuals_path(program):
    return program + ".actuals.jsonl"


def take_actuals(slug, b):
    """Read the launch's actuals from the transcripts, add agents and out to the board line, and
    return the detail-log entry. Never fails: unavailable actuals add nothing."""
    import fleet_actuals
    entry = {"slug": slug, "nonce": b["nonce"], "recorded_at": stamp()}
    got, why = fleet_actuals.launch_actuals(b["nonce"])
    if got is None:
        entry["unavailable"] = why
        return entry
    n, out = fleet_actuals.totals(got)
    b["agents"] += n
    b["out"] += out
    entry.update({"agents": n, "out": out, "by_seat_model": fleet_actuals.by_seat_model(got)})
    return entry


def append_actuals(program, entry):
    """One JSON line, appended under the program lock the caller holds. A log that cannot be
    written is reported, never fatal: the board line is already written."""
    try:
        with open(actuals_path(program), "a+") as fh:
            fh.seek(0, 2)
            if fh.tell():
                fh.seek(fh.tell() - 1)
                if fh.read(1) != "\n":
                    fh.write("\n")  # a torn final line must not swallow this entry
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError as e:
        print("actuals: log not written \u2014 %s" % e)


def read_actuals(program):
    """-> list of log entries (oldest first); [] when there is no log. A damaged line is exit 3."""
    try:
        with open(actuals_path(program), "r") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot read %s: %s" % (actuals_path(program), e))
    out = []
    last = max([i for i, ln in enumerate(lines, 1) if ln.strip()] or [0])
    for n, ln in enumerate(lines, 1):
        if not ln.strip():
            continue
        try:
            e = json.loads(ln)
            ok = isinstance(e, dict) and isinstance(e.get("slug"), str)
            if ok and "unavailable" not in e:
                ok = (isinstance(e["agents"], int) and isinstance(e["out"], int) and
                      all(isinstance(r["seat"], str) and isinstance(r["model"], str) and
                          all(isinstance(r[k], int) for k in ("agents", "turns", "out"))
                          for r in e["by_seat_model"]))
        except (ValueError, KeyError, TypeError):
            ok = False
        if not ok and n == last:
            print("actuals: skipped damaged final log line %d (a crash mid-append?)" % n)
            continue
        if not ok:
            raise Fail(EXIT_ERROR, "%s line %d is not an actuals entry; fix or delete it" % (
                actuals_path(program), n))
        out.append(e)
    return out


# Seats whose model a dispatch can override from config (the settler's `judgment-model`): the
# file's line is only a default, so their routing is not knowable from a script.
OVERRIDABLE_SEATS = ("stu:settler",)
MODEL_FAMILIES = ("opus", "sonnet", "haiku", "fable")


def model_tokens(model):
    return [t for t in re.split(r"[-._:/@ ]+", model.lower()) if t]


def on_route(want, model):
    """True when `model` (a transcript model id) is the routed one. `want` is a family or a full
    id; compared by whole tokens of the id, never as a substring."""
    fams = [t for t in model_tokens(want) if t in MODEL_FAMILIES]
    if fams:
        return fams[0] in model_tokens(model)
    return want == model.lower()


def routed_model(seat):
    """The model family a `stu:<name>` seat is routed to: the `model:` line in agents/<name>.md,
    or None when the seat has no file, inherits, or can be overridden at dispatch (the settler)."""
    if not seat.startswith("stu:") or seat in OVERRIDABLE_SEATS:
        return None
    path = os.path.join(os.path.dirname(HERE), "agents", seat[4:] + ".md")
    try:
        with open(path, "r") as fh:
            lines = fh.read().split("\n")
    except OSError:
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        m = re.fullmatch(r"model:\s*(\S+)\s*", ln)
        if m:
            return None if m.group(1) == "inherit" else m.group(1).lower()
    return None


def print_actuals_block(entries):
    """The table and the off-route lines for the available entries in `entries`."""
    acc = {}
    for e in entries:
        for r in e.get("by_seat_model", []):
            v = acc.setdefault((r["seat"], r["model"]), [0, 0, 0])
            v[0] += r["agents"]
            v[1] += r["turns"]
            v[2] += r["out"]
    print("seat model agents turns out")
    for (seat, model), v in sorted(acc.items()):
        print("%s %s %d %d %d" % (seat, model, v[0], v[1], v[2]))
    seats = sorted({k[0] for k in acc})
    unknown = []
    for seat in seats:
        want = routed_model(seat)
        if want is None:
            unknown.append(seat)
            continue
        # a record with no model is counted in the table but says nothing about routing
        known = {k: v for k, v in acc.items() if k[0] == seat and k[1] != "unknown"}
        total = sum(v[1] for v in known.values())
        off = sum(v[1] for k, v in known.items() if not on_route(want, k[1]))
        print("off-route %s: %d/%d turns not on %s (%d%%)" % (
            seat, off, total, want, off * 100 // total if total else 0))
    if unknown:
        print("routing unknown: %s" % ", ".join(unknown))


def cmd_actuals(sub, a):
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    entries = read_actuals(a["program"])
    if not entries:
        print("actuals: none recorded")
        return 0
    slugs = [r["slug"] for r in prog["runs"]]
    slugs += sorted({e["slug"] for e in entries} - set(slugs))
    def head(label, es):
        good = [e for e in es if "unavailable" not in e]
        bad = len(es) - len(good)
        print("%s: launches %d, agents %d, out %d%s" % (
            label, len(es), sum(e["agents"] for e in good), sum(e["out"] for e in good),
            ", unavailable %d" % bad if bad else ""))
        print_actuals_block(good)
    for slug in slugs:
        es = [e for e in entries if e["slug"] == slug]
        if es:
            head("run %s" % slug, es)
    head("fleet", entries)
    return 0


def job_paused(jobs):
    """True while any queued job carries the usage-limit stop (the Cap fallback pause)."""
    return any(j["state"] == "queued" and j["stop"] == USAGE_LIMIT_STOP for j in jobs)


def _job_refuse(j, why):
    return refuse(EXIT_BOARD, "fleet-board: job %s is %s, %s" % (j["slug"], j["state"], why))


def fold_judged(prog, spec, job, ret_path):
    """Validate the return for `spec` and fold it into `job`. -> rc after printing problems, or 0."""
    import judgment_return
    text = read_text(ret_path, "judgment return")
    if spec["kind"] == "design":
        block, problems = judgment_return.check_designer(text, spec["slug"])
    else:
        block, problems = judgment_return.check_groomer(text, spec["slug"], spec["kind"])
    if (not problems and block["status"] == "DONE" and spec["feeds"] != "none"):
        run = [r for r in prog["runs"] if r["slug"] == spec["feeds"]]
        listed = [p for p in re.split(r"\s*,\s*", block["fields"].get("OBJECTIVES", "")) if p]
        if run and not any(os.path.realpath(p) == os.path.realpath(run[0]["objective"])
                           for p in listed):
            problems.append("the job feeds run %s, so OBJECTIVES must list %s" % (
                spec["feeds"], run[0]["objective"]))
    if (not problems and spec["kind"] == "design" and block["status"] == "READY"):
        o = block["fields"].get("OUTPUT", "none")
        if not os.path.isabs(o) or not os.path.isdir(o):
            problems.append("OUTPUT %s is not an existing directory; board verdict could never "
                            "write VERDICT.md there" % o)
    if not problems and block["status"] in ("DONE", "SPLIT", "READY"):
        # The program line's output: is where the job writes. A designer's OUTPUT is that
        # directory itself; a groomer's OUTPUT is its report, which may sit inside it.
        want = os.path.realpath(spec["output"])
        got = os.path.realpath(block["fields"].get("OUTPUT", "none"))
        if spec["kind"] == "design":
            ok = got == want
        else:
            ok = got == want or got.startswith(want.rstrip(os.sep) + os.sep)
        if not ok:
            problems.append("OUTPUT %s is not the program line's output %s for job %s" % (
                block["fields"].get("OUTPUT", "none"), spec["output"], spec["slug"]))
    if problems:
        for p in problems:
            print("BLOCKED: %s" % p)
        print("BLOCKED")
        return EXIT_INVALID
    st = block["status"]
    out = block["fields"].get("OUTPUT", "none")
    if st == "DONE":
        job["state"], job["output"], job["stop"] = "done", out, "none"
    elif st == "SPLIT":
        job["state"], job["output"] = "owner", out
        job["stop"] = "split into %d scopes; add them as Judgment work lines" % len(block["scopes"])
    elif st == "READY":
        job["state"], job["output"], job["stop"] = "verdict", out, "none"
    elif judgment_return.is_usage_limit(block["summary"]):
        job["state"], job["stop"] = "queued", USAGE_LIMIT_STOP
    else:
        job["state"], job["stop"] = "owner", "BLOCKED — %s" % block["summary"]
    return 0


def cmd_job(sub, a):
    need(a, "job")
    if sub == "judged":
        need(a, "return")
    if sub == "verdict":
        need(a, "line")
    with ProgramLocked(a["program"]) as st:
        prog = st.prog
        rc = need_valid(prog)
        if rc:
            return rc
        specs = [j for j in prog["judgment"] if j["slug"] == a["job"]]
        if not specs:
            print("BLOCKED: %s is not a line under '## Judgment work'" % a["job"])
            return EXIT_INVALID
        spec = specs[0]
        board = effective_board(prog)
        jobs = effective_jobs(prog)
        job = [j for j in jobs if j["slug"] == spec["slug"]][0]
        if sub == "judgment":
            if job["state"] != "queued":
                return _job_refuse(job, "not queued")
            if job_paused(jobs):
                return refuse(EXIT_BOARD, "fleet-board: judgment jobs are paused on a usage limit; "
                                          "board requeue --job lifts it")
            lim = limits(prog, board, prog["fleet"], take_readings(prog, a["program"]))
            if lim["judgment"][2]:
                return refuse(EXIT_BOARD, "fleet-board: judgment jobs spent %s" % fmt_limit(lim["judgment"]))
            if lim["stop"][1]:
                return refuse(EXIT_BOARD, "fleet-board: stop at %s passed" % lim["stop"][0])
            if standing_holds(lim):
                return refuse(EXIT_BOARD, "fleet-board: %s; no new judgment work" % standing_holds(lim)[0])
            job["state"], job["stop"] = "live", "none"
            job["dispatches"] += 1
            prog["fleet"]["judgment"] += 1
            st.write(board, jobs)
            print("judgment-jobs: %d/%s" % (prog["fleet"]["judgment"],
                                            "none" if lim["judgment"][1] is None else lim["judgment"][1]))
            return 0
        if sub == "judged":
            if job["state"] != "live":
                return _job_refuse(job, "not live; only a live job takes a return")
            rc = fold_judged(prog, spec, job, a["return"])
            if rc:
                return rc
        elif sub == "verdict":
            if job["state"] != "verdict":
                return _job_refuse(job, "not verdict; only a job awaiting the owner takes a verdict")
            out = job["output"]
            if not os.path.isabs(out) or not os.path.isdir(out):
                return _job_refuse(job, "its output %s is not an existing absolute directory" % out)
            path = os.path.join(out, "VERDICT.md")
            try:
                with open(path, "a", encoding="utf-8") as f:
                    f.write("%s — %s\n" % (stamp()[:10], a["line"]))
            except OSError as e:
                raise Fail(EXIT_ERROR, "cannot write %s: %s" % (path, e))
            job["state"], job["stop"] = ("done" if a.get("done") else "queued"), "none"
        elif sub == "requeue":
            if job["state"] == "owner":
                job["state"], job["stop"] = "queued", "none"
            elif job["state"] == "verdict":
                job["state"], job["stop"] = "queued", "none"  # escape hatch; output kept
            elif job["state"] == "queued" and job["stop"] == USAGE_LIMIT_STOP:
                job["stop"] = "none"
            else:
                return _job_refuse(job, "not owner, verdict or paused; nothing to requeue")
        elif sub == "idle":
            if job["state"] != "live":
                return _job_refuse(job, "not live; nothing is idle")
            job["state"], job["stop"] = "owner", "idle; stopped"
        else:
            raise Fail(EXIT_USAGE, "unknown board subcommand %s" % sub)
        st.write(board, jobs)
        print(job_line(job))
        return 0


def read_settler_return(path, status, run):
    """Validate a settler return file with settler_return.check. -> (block, None) or (None, rc)
    after printing `BLOCKED: <problem>` lines and `BLOCKED` (exit 1): the file must check clean,
    carry SETTLER: <status>, and name the run's objective."""
    import settler_return
    text = read_text(path, "settler return")
    problems = settler_return.check(text)
    block = settler_return.parse(text)[0]
    if not problems and block["status"] != status:
        problems.append("the return says SETTLER: %s, but this command takes %s" % (
            block["status"], status))
    if not problems and os.path.realpath(block["objective"]) != os.path.realpath(run["objective"]):
        problems.append("the return is for objective %s, not %s's %s" % (
            block["objective"], run["slug"], run["objective"]))
    if problems:
        for p in problems:
            print("BLOCKED: %s" % p)
        print("BLOCKED")
        return None, EXIT_INVALID
    return block, None


def record_draft(run, b, ret_path):
    """`board draft`: store the DRAFTED return's absolute path on a settle run with no draft."""
    if b["state"] != "settle" or b["draft"] != "none":
        return refuse(EXIT_BOARD, "fleet-board: %s is %s%s; a draft is recorded only on a settle "
                                  "run that has none" % (
            run["slug"], b["state"], " with a draft" if b["draft"] != "none" else ""))
    block, rc = read_settler_return(ret_path, "DRAFTED", run)
    if rc:
        return rc
    b["draft"] = os.path.abspath(ret_path)
    b["written"] = []
    return 0


def settle_counts_path(program):
    return program + ".settle.json"


def read_settle_counts(program, slug, draft):
    """-> (unparked ids, dropped ids) named by `unpark` / `drop` TODOs of earlier `board settled`
    calls under this draft, applied or not."""
    try:
        with open(settle_counts_path(program), encoding="utf-8") as f:
            e = json.load(f).get(slug) or {}
    except FileNotFoundError:
        return set(), set()
    except (OSError, ValueError, AttributeError) as e:
        raise Fail(EXIT_ERROR, "cannot read %s: %s; fix or delete it" % (settle_counts_path(program), e))
    if not isinstance(e, dict) or e.get("draft") != draft:
        return set(), set()
    try:
        return set(map(str, e.get("unparked", []))), set(map(str, e.get("dropped", [])))
    except TypeError:
        raise Fail(EXIT_ERROR, "%s has an unexpected shape; fix or delete it" % settle_counts_path(program))


def write_settle_counts(program, slug, draft, unparked, dropped):
    """Record the id sets for `slug`'s current draft (draft None clears the entry); called under
    the program lock. The file is a sidecar of the program, never part of it."""
    path = settle_counts_path(program)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        doc = {}
    except (OSError, ValueError) as e:
        raise Fail(EXIT_ERROR, "cannot read %s: %s; fix or delete it" % (path, e))
    if not isinstance(doc, dict):
        raise Fail(EXIT_ERROR, "%s has an unexpected shape; fix or delete it" % path)
    if draft is None:
        if slug not in doc:
            return
        del doc[slug]
    else:
        doc[slug] = {"draft": draft, "unparked": sorted(unparked), "dropped": sorted(dropped)}
    atomic_write(path, json.dumps(doc, indent=2, sort_keys=True) + "\n", prefix=".fleet-settle-")


_FIELD = r"^([ \t]*%s:[ \t]*)(.*?)([ \t]*)((?:\r?\n)?)$"


def _sb_blocks(lines):
    """-> list of (start, end) line ranges inside `## Scoreboard`: one per `Lane:` heading (the
    preamble before the first heading too, when there are headings), or the whole scoreboard
    when it has none. None when there is no `## Scoreboard`."""
    at = next((i for i, ln in enumerate(lines) if ln.startswith("## Scoreboard")), None)
    if at is None:
        return None
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    heads = [i for i in range(at + 1, end) if re.match(r"\s*(?:#+\s*)?Lane:\s*\S", lines[i])]
    if not heads:
        return [(at, end)]
    cuts = [at] + heads + [end]
    return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)]


def _field_at(lines, block, label):
    """-> (line index, items) of the first `<label>:` line in the block, or None."""
    for i in range(block[0], block[1]):
        m = re.match(_FIELD % label, lines[i])
        if m:
            v = m.group(2).strip()
            items = [] if not v or v.upper() == "NONE" else [x.strip() for x in v.split(",") if x.strip()]
            return i, items
    return None


def _set_items(lines, i, label, items):
    m = re.match(_FIELD % label, lines[i])
    lines[i] = m.group(1) + (", ".join(items) or "NONE") + m.group(3) + m.group(4)


def _has(items, uid):
    return any(x.split()[0] == uid for x in items)


def _without(items, uid):
    return [x for x in items if x.split()[0] != uid]


def edit_scoreboard(path, todos, written_n, prior, finish, date):
    """Apply `unpark` and `drop` TODOs to the objective's scoreboard lines and, when `finish`,
    rewrite the first `Run state:` there, all in memory first: a refusal writes nothing. Refused
    too while `Run state:` reads `running`. Only scoreboard lines change. `prior` is the
    (unparked ids, dropped ids) already named under this draft. -> (refusal or None, unparked
    ids, dropped ids): the ids named by this call's TODOs, whether applied now or already done."""
    def transform(lines):
        blocks = _sb_blocks(lines)
        if blocks is None:
            raise ObjectiveRefusal("fleet-board: %s has no '## Scoreboard' to settle into" % path)
        rs = find_run_state(lines)
        if rs and re.match(r"running\b", rs[1]):
            raise ObjectiveRefusal("fleet-board: %s reads 'Run state: running'; settles edit only "
                                   "while it reads stopped, waiting-on-human, settled or "
                                   "fleet-relaunch" % path)
        unparked, dropped = set(), set()
        for verb, uid in todos:
            found = {lab: [(b, _field_at(lines, b, lab)) for b in blocks] for lab in
                     ("Parked", "Outstanding", "Closed")}
            hit = lambda lab: [(b, f) for b, f in found[lab] if f and _has(f[1], uid)]
            if verb == "unpark":
                if hit("Parked"):
                    b, f = hit("Parked")[0]
                    out = _field_at(lines, b, "Outstanding")
                    if not out:
                        raise ObjectiveRefusal("fleet-board: no 'Outstanding:' line to move %s into" % uid)
                    _set_items(lines, f[0], "Parked", _without(f[1], uid))
                    _set_items(lines, out[0], "Outstanding", out[1] + [uid])
                elif not hit("Outstanding"):
                    raise ObjectiveRefusal("fleet-board: unpark %s, which is in no lane's Parked: and "
                                           "not already Outstanding:" % uid)
                unparked.add(uid)
            else:
                live = hit("Parked") + hit("Outstanding")
                dropped_already = any(_has(f[1], uid) and "dropped by the owner" in
                                      [x for x in f[1] if x.split()[0] == uid][0]
                                      for b, f in found["Closed"] if f)
                if live:
                    b = live[0][0]
                    clo = _field_at(lines, b, "Closed")
                    if not clo and not dropped_already:
                        raise ObjectiveRefusal("fleet-board: no 'Closed:' line to record %s in" % uid)
                    for lab in ("Parked", "Outstanding"):
                        f = _field_at(lines, b, lab)
                        if f and _has(f[1], uid):
                            _set_items(lines, f[0], lab, _without(f[1], uid))
                    if not dropped_already:
                        _set_items(lines, clo[0], "Closed",
                                   clo[1] + ["%s (dropped by the owner %s)" % (uid, date)])
                elif not dropped_already:
                    raise ObjectiveRefusal("fleet-board: drop %s, which is in no lane's Parked: or "
                                           "Outstanding: and is not already dropped" % uid)
                dropped.add(uid)
        if finish:
            at = find_run_state(lines)
            if at is None:
                raise ObjectiveRefusal("fleet-board: %s has no 'Run state:' line in its Scoreboard" % path)
            waiting = any(f and f[1] for b in blocks for lab in ("Waiting", "Awaiting approval")
                          for f in [_field_at(lines, b, lab)])
            m = re.match(_FIELD % "Run state", lines[at[0]])
            state = "waiting-on-human" if waiting else (
                "settled %s \u2014 %d answered, %d unparked, 0 added, %d dropped" % (
                    date, written_n, len(set(prior[0]) | unparked), len(set(prior[1]) | dropped)))
            lines[at[0]] = m.group(1) + state + m.group(3) + m.group(4)
        return None, (unparked, dropped)
    bad, res = rewrite_objective(path, transform)
    return (bad, set(), set()) if bad else (None,) + res


def units_left(path):
    """True when the objective's scoreboard still has a unit Outstanding, Parked, Waiting or
    Awaiting approval in any lane (the same fields `edit_scoreboard` reads)."""
    lines = read_text(path, "objective").splitlines()
    blocks = _sb_blocks(lines) or []
    return any(f and f[1] for blk in blocks
               for lab in ("Outstanding", "Parked", "Waiting", "Awaiting approval")
               for f in [_field_at(lines, blk, lab)])


def record_settled(program, run, b, ret_path):
    """`board settled`: fold a WRITTEN settler return into the board and the objective's
    scoreboard lines. -> (rc, last line to print or None); the caller writes the board."""
    import settler_return
    if b["state"] != "settle" or b["draft"] == "none":
        return refuse(EXIT_BOARD, "fleet-board: %s is %s%s; settled applies to a settle run that "
                                  "has a recorded draft" % (
            run["slug"], b["state"], " with no draft" if b["state"] == "settle" else "")), None
    block, rc = read_settler_return(ret_path, "WRITTEN", run)
    if rc:
        return rc, None
    drafted = settler_return.parse(read_text(b["draft"], "drafted settler return"))[0]
    if os.path.realpath(block["draft"]) != os.path.realpath(drafted["draft"] or ""):
        print("BLOCKED: the return's DRAFT %s is not the recorded draft's %s" % (
            block["draft"], drafted["draft"]))
        print("BLOCKED")
        return EXIT_INVALID, None
    todos = [settler_return.parse_todo(t) for t in block["todos"]]
    for verb, uid, _ in todos:
        if verb == "add":
            return refuse(EXIT_BOARD, "fleet-board: %s adds unit %s; settle it with /stu:settle %s" % (
                run["slug"], uid, run["objective"])), None
    ids = [int(x[1:]) for x in block["written"]]
    union = sorted(set(b["written"]) | set(ids))
    finish = not block["unanswered"]
    prior = read_settle_counts(program, run["slug"], b["draft"])
    date = stamp()[:10]
    bad, u, d = edit_scoreboard(run["objective"], [(v, i) for v, i, _ in todos], len(union),
                                prior, finish, date)
    if bad:
        return refuse(EXIT_BOARD, bad), None
    b["written"] = union
    if finish:
        write_settle_counts(program, run["slug"], None, (), ())
        b["draft"], b["written"] = "none", []
        if not units_left(run["objective"]):
            b["state"], b["stop"] = "done", "none"
            return 0, "done %s" % run["slug"]
        b["state"] = "queued"
        return 0, "requeued %s" % run["slug"]
    write_settle_counts(program, run["slug"], b["draft"], prior[0] | u, prior[1] | d)
    return 0, "pending %s: %s" % (run["slug"], ", ".join(block["unanswered"]))


def record_return(run, b, ret_path):
    import run_check
    text = read_text(ret_path, "supervisor return")
    bad = run_check.check_supervisor_return(text)
    if bad:
        for p in bad:
            print(p)
        print("BLOCKED")
        return EXIT_INVALID
    f = {}
    for ln in text.splitlines():
        m = run_check.SUP_KEY.match(ln)
        if m and m.group(1) not in f:
            f[m.group(1)] = m.group(2)
    if os.path.realpath(f["OBJECTIVE"]) != os.path.realpath(run["objective"]):
        return refuse(EXIT_BOARD, "fleet-board: the return is for objective %s, not %s's %s" % (
            f["OBJECTIVE"], run["slug"], run["objective"]))
    if b["state"] != "live":
        return refuse(EXIT_BOARD, "fleet-board: %s is %s, not live; nothing to record into" % (
            run["slug"], b["state"]))
    used = int(f["CYCLES"].split("/")[0])
    if used < b["from"]:
        return refuse(EXIT_BOARD, "fleet-board: %s returned %d cycles used but resumed from %d; "
                                  "a negative delta is never clamped, so check the objective's "
                                  "scoreboard" % (run["slug"], used, b["from"]))
    b["cycles"] += used - b["from"]
    b["state"] = NEXT_STATE[f["NEXT"]]
    b["handoff"] = f["LAST-HANDOFF"]
    b["stop"] = f["STOP-CONDITION"]
    b["draft"], b["written"] = "none", []
    loop_guard(run, b)
    return 0


def cmd_spend(sub, a):
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    board = effective_board(prog)
    for b in board:
        print("run %s: cycles %d, launches %d, dry %d, agents %d, out %d" % (
            b["slug"], b["cycles"], b["launches"], b["dry"], b["agents"], b["out"]))
    lim = limits(prog, board, prog["fleet"])
    used, limit, _ = lim["cycle"]
    print("fleet: cycles %d, agents %d, out %d" % (
        used, sum(b["agents"] for b in board), sum(b["out"] for b in board)))
    if limit is None:
        print("budget: %d/none" % used)
    else:
        print("budget: %d/%d (%d%%)" % (used, limit, used * 100 // limit))
    print("judgment-jobs: %s" % fmt_limit(lim["judgment"]))
    print("stop-at: %s (%s)" % (lim["stop"][0] or "none", "passed" if lim["stop"][1] else "not passed"))
    return 0


def runtime_lane_limit():
    """The hook where a runtime that reports its own slot limit lowers the lane cap. Claude
    reports none, so this returns None; a runtime binding returns its limit as an int."""
    return None


def lane_cap(prog):
    raw = prog["header"].get("Max live lanes", (None,))[0]
    if raw is None:
        raw = os.environ.get("STU_FLEET_MAX_LANES")  # tests only
    if raw is None:
        sys.path.insert(0, HERE)
        import stu_env
        try:
            raw = stu_env.resolve(require_config=True).get("FLEET_MAX_LANES", "4")
        except stu_env.NoConfig:
            raw = "4"
        except Exception as e:
            raise Fail(EXIT_ERROR, "cannot resolve FLEET_MAX_LANES: %s; set 'Max live lanes:' "
                                   "in the program" % e)
    cap = int(raw)
    limit = runtime_lane_limit()
    return min(cap, limit) if limit else cap


PASSED_ENTRY = r"(\S+)@([^@/\s]+/[^@#\s]+)#([0-9]+)@([0-9a-f]{40})"


def handed_over(path):
    """-> [(word, unit id, slug, pr, sha, why)] for the objective's closed units whose PR waits on the
    owner on a merge_command row; word is READY, MOVED or UNCHECKED."""
    lines = read_text(path, "objective").splitlines()
    facts, last = scoreboard_facts(path), {}
    if facts is None:
        raise Fail(EXIT_ERROR, "%s has no '## Scoreboard'" % path)
    for blk in _sb_blocks(lines):
        f = _field_at(lines, blk, "Passed")
        for item in (f[1] if f else []):
            m = re.fullmatch(PASSED_ENTRY, item)
            if m:
                last[m.group(1)] = m.groups()[1:]  # the latest pass of a unit gated twice
    last = {u: v for u, v in last.items() if u in facts["closed"] and u not in facts["merged"]
            and u not in facts["dropped"]}
    row_of = command_rows() if last else None
    out = []
    for uid, (slug, pr, sha) in last.items():
        env = row_of(slug)
        if not env:
            continue
        doc = load(state_path(True))
        try:
            got = forge_pr(slug, pr)
        except Fail as e:
            out.append(("UNCHECKED", uid, slug, pr, sha, e.msg))
            continue
        if got["STATE"] == "closed":
            continue
        if got.get("HEAD_SHA") != sha:
            out.append(("MOVED", uid, slug, pr, sha, "%s at %s, which the gate did not pass" % (
                "merged" if got["STATE"] == "merged" else "open", got.get("HEAD_SHA") or "an unknown head")))
            continue
        if got["STATE"] == "merged":
            out.append(("READY", uid, slug, pr, sha, "merged"))
            continue
        rec = doc["gated"].get(gated_key(slug, pr)) or {}
        if doc["hold"] is not None or rec.get("sha") != sha or not 0 < rec.get("asks", 0) < MAX_ASKS:
            continue
        said = command_check(command_argv(env, pr, sha))
        if said is None:
            out.append(("UNCHECKED", uid, slug, pr, sha, "the merge command's --check did not answer"))
        elif said:
            out.append(("READY", uid, slug, pr, sha, "approved"))
    return out


def cmd_handed_over(sub, a):
    need(a, "objective")
    for word, uid, slug, pr, sha, why in handed_over(a["objective"]):
        print("%s %s %s#%s@%s %s" % (word, uid, slug, pr, sha, why))
    print("OK")
    return 0


def reopen_handed_over(program):
    """Move each `done` run whose handed-over PR was approved or merged to `relaunch`. -> the lines
    `next` prints about the PRs it could not move. The forge and the command run outside the lock."""
    prog = load_program(program)
    ready, lines = {}, []
    for r, b in zip(prog["runs"], effective_board(prog)):
        if b["state"] != "done" or b["stop"].startswith("check:"):
            continue
        try:
            found = handed_over(r["objective"])
        except Fail as e:
            lines.append("handed-over: %s not checked \u2014 %s" % (r["slug"], e.msg))
            continue
        ids = [x[1] for x in found if x[0] == "READY"]
        if ids:
            ready[r["slug"]] = HANDED + ", ".join(ids)
        for word, uid, slug, pr, sha, why in found:
            if word == "UNCHECKED":
                lines.append("handed-over: %s %s not checked \u2014 %s" % (r["slug"], uid, why))
            elif word == "MOVED" and say_moved_once(slug, pr, why):
                lines.append("moved %s \u2014 %s %s#%s %s" % (r["slug"], uid, slug, pr, why))
    if ready:
        with ProgramLocked(program) as st:
            board = effective_board(st.prog)
            for b in board:
                if b["state"] == "done" and b["slug"] in ready:
                    b["state"], b["stop"] = "relaunch", ready[b["slug"]]
            st.write(board)
    return lines


def say_moved_once(slug, pr, why):
    with Locked(state_path()) as st:
        rec = st.doc["gated"].setdefault(gated_key(slug, pr), {"at": stamp()})
        if rec.get("moved") == why:
            return False
        rec["moved"] = why
        st.save()
        return True


def cmd_next(sub, a):
    """One decision line per run and job, then hold, lanes and limits. Limit notices are `report`'s."""
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    lines = reopen_handed_over(a["program"])
    prog = load_program(a["program"])
    cap = lane_cap(prog)
    code = 0
    with Locked(state_path()) as st:  # release by observation, the one write
        lock = st.doc["lock"]
        if lock:
            try:
                gone, why = holder_gone(lock)
            except Fail as e:
                lines.append("lock: held by %s \u2014 %s; not released" % (ref(lock), e.msg))
                code = e.code
            else:
                if gone:
                    if why == "merged":
                        record_landing(st.doc, lock)
                    st.doc["lock"] = None
                    st.save()
                    lines.append("lock: released %s (%s)" % (ref(lock), why))
        hold = st.doc["hold"]
    board = effective_board(prog)
    readings = take_readings(prog, a["program"])
    lim = limits(prog, board, prog["fleet"], readings)
    decided, shown_live = decide(prog, {b["slug"]: b for b in board}, cap, lim)
    lines += [decision_line(*d) + (
        model_suffix(lim, "supervisor") if d[1] in ("start", "relaunch") else
        model_suffix(lim, "judgment") if d[1] == "settle" else
        " | model: %s" % VERIFIER_MODEL if d[1] == "check" else "") for d in decided]
    lines += decide_jobs(prog, lim)
    lines += ["owner fleet \u2014 %s" % h for h in standing_holds(lim)]
    lines.append("hold: set \u2014 %s" % hold["reason"] if hold else "hold: clear")
    lines.append("lanes: %d/%d" % (shown_live, cap))
    lines.append("budget: %s" % fmt_limit(lim["cycle"]))
    lines.append("judgment-jobs: %s" % fmt_limit(lim["judgment"]))
    for key, label, unit in (("quota", "quota", "%"), ("fable", "fable", "%"), ("disk", "disk", "G")):
        reading, cap_, _ = lim[key]
        if cap_ is not None:
            lines.append("%s: %s/%s%s" % (label, "unread" if reading is None else fmt_num(reading) + unit,
                                           cap_, unit))
    print("\n".join(lines))
    return code


def drafted_runs(prog):
    """-> [(run, board line, parsed drafted return)] for every run with a draft, in Runs order."""
    import settler_return
    out = []
    for b in effective_board(prog):
        if b["draft"] != "none":
            run = find_run(prog, b["slug"])
            out.append((run, b, settler_return.parse(read_text(b["draft"], "drafted settler return"))[0]))
    return out


def answer_example(nums):
    """The example answer line, built from the brief's own item numbers."""
    if not nums:
        return "fine"
    a, b, z = nums[0], nums[1] if len(nums) > 1 else None, nums[-1]
    return "fine | accept %d | reverse %s | talk about %d" % (
        a, "%d, %d" % (a, b) if b else str(a), z)


def brief_block(run, b, d):
    """-> (the run's brief lines as `brief` shows them, the item numbers still shown)."""
    nums, keep = [], []
    for ln in (d["brief"] or "").splitlines():
        h = re.match(r"^Run\s+\S+:\s*(\d+)\s+rulings?\s+drafted\s*$", ln)
        if h and not keep:
            # The settler heads its brief with the run-directory slug; `answer` takes the
            # program's slug, so the header names that one.
            n = int(h.group(1))
            ln = "Run %s: %d ruling%s drafted" % (run["slug"], n, "" if n == 1 else "s")
        m = re.match(r"^\s*(\d+)\.\s", ln)
        if m and int(m.group(1)) in b["written"]:
            continue
        if m:
            nums.append(int(m.group(1)))
        keep.append(ln)
    while keep and (not keep[-1].strip() or keep[-1].startswith("Answer:")):
        keep.pop()  # the run's own Answer: line; one line for the whole brief follows
    return keep, nums


def cmd_brief(sub, a):
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    drafts = drafted_runs(prog)
    if not drafts:
        print("brief: none")
        return 0
    nums = []
    for run, b, d in drafts:
        keep, more = brief_block(run, b, d)
        nums += more
        print("\n".join(keep))
        print()
    if len(drafts) == 1:
        print("Answer: %s: %s" % (drafts[0][0]["slug"], answer_example(nums)))
    else:
        print("Answer per run, one per line or separated by ';': <slug>: <answer>")
    return 0


ANSWER_WORDS = ("fine", "accept", "reverse", "talk")
ANSWER_NAMED = r"\b(accept|reverse|talk about)\b\s+(\d+(?:\s*,\s*\d+)*)"


def answer_segments(line, slugs):
    """The owner's reply split into per-run segments, prose intact. A newline always ends a
    segment; a `;` ends one only when a run's own `<slug>:` follows it, so a semicolon inside
    an answer's prose stays in that answer. -> ([segment], [problem]): a `;` followed by a
    `<word>:` that has a digit or a dash and is no run's slug looks like a mistyped prefix, and
    is refused rather than read as prose."""
    segs, problems = [], []
    known = "|".join(re.escape(x) for x in sorted(slugs, key=len, reverse=True))
    for ln in line.split("\n"):
        parts = re.split(r";\s*(?=(?:%s)\s*:)" % known, ln) if known else [ln]
        for part in parts:
            for m in re.finditer(r";\s*(%s)\s*:" % SLUG_RE, part):
                word = m.group(1)
                if word not in slugs and re.search(r"[0-9-]", word):
                    problems.append("%r after a ';' looks like a run prefix but names no run in "
                                    "this program; fix the slug, or put each run's answer on its "
                                    "own line" % word)
            segs.append(part.strip().rstrip(";").strip())
    return [x for x in segs if x], problems


# `fine` counts only as its own clause: the whole answer, or a clause such as `otherwise fine`
# or `the rest is fine`. Anywhere else (`the label isn't fine`, `fine by me`) `answer` refuses it,
# since the script, not the settler, decides what a `fine` accepts.
FINE_CLAUSE = re.compile(r"(?i)^(?:(?:and|but|so)\s+)?(?:(?:otherwise|else|the\s+rest|rest|"
                         r"the\s+others|others|everything\s+else|all\s+else)(?:\s+(?:is|are))?"
                         r"\s+)?(?:all\s+)?fine[.!]?$")


def fine_clauses(text):
    """-> (has a `fine` clause, has `fine` anywhere else). Clauses split at `,` `;` `|`, a
    sentence's `. ` and a spaced `and` or `but`; accept, reverse and talk about clauses never hold
    the word."""
    clause = stray = False
    for c in re.split(r"(?i)[,;|]|\.\s|\s+(?:and|but)\s+", text):
        c = c.strip()
        if not re.search(r"(?i)\bfine\b", c):
            continue
        if FINE_CLAUSE.match(c):
            clause = True
        else:
            stray = True
    return clause, stray


def fine_covers(text, n, written):
    """The ruling numbers a `fine` clause in `text` accepts: every item of 1..n not already
    written and not named by accept, reverse or talk about. [] when `text` has no such clause."""
    if not fine_clauses(text)[0]:
        return []
    named = {int(x) for _k, nums in re.findall(ANSWER_NAMED, text, re.I) for x in re.findall(r"\d+", nums)}
    return [k for k in range(1, n + 1) if k not in written and k not in named]


def cmd_answer(sub, a):
    need(a, "line")
    prog = load_program(a["program"])
    rc = need_valid(prog)
    if rc:
        return rc
    drafts = drafted_runs(prog)
    by_slug = {r["slug"]: (b, d) for r, b, d in drafts}
    known = [r["slug"] for r in prog["runs"]]
    segs, problems = answer_segments(a["line"], known)
    answers, covers = {}, {}
    for seg in segs:
        m = re.match(r"^(%s)\s*:\s*(.*)$" % SLUG_RE, seg)
        if m and m.group(1).lower() not in ANSWER_WORDS:
            slug, text = m.group(1), m.group(2).strip()
        elif len(drafts) == 1:
            slug, text = drafts[0][0]["slug"], seg
        elif drafts:
            problems.append("%r names no run; several runs have a draft, so prefix it with "
                            "<slug>:" % seg)
            continue
        else:
            problems.append("%r answers nothing: no run has a draft" % seg)
            continue
        if slug not in known:
            problems.append("%s is not a run in this program" % slug)
            continue
        if slug not in by_slug:
            problems.append("%s has no draft to answer" % slug)
            continue
        if slug in answers:
            problems.append("%s is answered twice" % slug)
            continue
        answers[slug] = text
        b, d = by_slug[slug]
        n = int(d["rulings_n"])
        for num in dict.fromkeys(re.findall(r"\bQ(\d+)\b", text, re.I)):
            problems.append("%s: Q%s names an ask, not a ruling; use the ruling's own number "
                            "inside the brief (1..%d)" % (slug, num, n))
        if fine_clauses(text)[1]:
            problems.append("%s: %r uses 'fine' inside other words; 'fine' accepts every item not "
                            "named only as its own clause ('fine', 'otherwise fine'), so ask the "
                            "owner to reword it" % (slug, text))
        covers[slug] = fine_covers(text, n, b["written"])
        for kind, nums in re.findall(ANSWER_NAMED, text):
            for num in re.findall(r"\d+", nums):
                k = int(num)
                if not 1 <= k <= n:
                    problems.append("%s: %s %d is outside the draft's 1..%d" % (slug, kind, k, n))
                elif k in b["written"]:
                    problems.append("%s: %s %d is already written" % (slug, kind, k))
    if problems:
        for p in problems:
            print("BLOCKED: %s" % p)
        print("BLOCKED")
        return EXIT_INVALID
    # a fresh reading: the brief may be hours old, and the Fable cap may have been reached since
    lim = limits(prog, effective_board(prog), prog["fleet"], take_readings(prog, a["program"]))
    for run, b, d in drafts:
        if run["slug"] in answers:
            fine = covers.get(run["slug"])
            print("answer %s | draft: %s | line: %s%s%s" % (
                run["slug"], d["draft"], answers[run["slug"]],
                " | fine accepts: %s" % ", ".join(str(k) for k in fine) if fine else "",
                model_suffix(lim, "judgment")))
        else:
            print("unanswered %s" % run["slug"])
    return 0


# ---- the quiet report -------------------------------------------------------------------
# docs/fleet-design.md, "The quiet report". The coordinator tells the owner only what `report`
# prints. State is <program>.report.json: the runs baselined, the items already confirmed, the
# asks and their numbers, and one pending batch; every write is atomic and under the program lock.

REPORT_KEYS = {"version": int, "last_n": int, "runs": list, "confirmed": list, "asks": dict,
               "added": dict, "attached": dict, "limits": list, "note": bool, "pending": (dict, type(None))}
PUSH_LIMITS = ("cycle-100", "judgment-100", "stop-at", "hold-quota", "hold-disk")
REPEAT_HEAD = "May repeat an earlier message."
BASELINE_NOTE = "Earlier results were taken as the starting point; only new ones are listed."
ASK_KEY_RE = r"[A-Za-z0-9][A-Za-z0-9._:#-]*"


# ---- the sweep ---------------------------------------------------------------------------


def sweep_path(program):
    return program + ".sweep.json"


def sweep_findings(program):
    """-> [(key, text)] the last finished sweep left for the report; [] when there is none."""
    import fleet_sweep
    try:
        return fleet_sweep.findings(fleet_sweep.load_state(sweep_path(program)))
    except (KeyError, TypeError, ValueError):
        return []


def maybe_start_sweep(program):
    """`report` starts `sweep` as a detached child when the last one finished more than 60 minutes
    ago and none is running. Never waits and never fails the report."""
    if os.environ.get("STU_FLEET_NO_SWEEP"):
        return
    import fleet_sweep
    try:
        st = fleet_sweep.load_state(sweep_path(program))
        if not fleet_sweep.due(st, now_epoch()) or not fleet_sweep.lock_free(program + ".sweep.lock"):
            return
        override = os.environ.get("STU_FLEET_SWEEP_COMMAND")
        argv = (override.split() if override else [sys.executable, os.path.abspath(__file__)]) + \
            ([] if override else ["sweep"]) + [program]
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # the report must not fail over a sweep that could not start


def lsof_cwds():
    """-> ([working directories of every process], None) or (None, why). STU_FLEET_LSOF (tests
    only) replaces `lsof -d cwd -Fn`: a command printing the same `n<path>` lines."""
    override = os.environ.get("STU_FLEET_LSOF")
    argv = [override] if override else ["lsof", "-d", "cwd", "-Fn"]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "cannot run lsof (%s)" % type(e).__name__
    paths = [ln[1:] for ln in p.stdout.splitlines() if ln.startswith("n") and len(ln) > 1]
    if p.returncode not in (0, 1) or (p.returncode == 1 and not paths and p.stderr.strip()):
        return None, "lsof failed (exit %d)" % p.returncode
    if not paths:
        return None, "lsof listed no processes"  # a machine always has some; empty is unread
    return paths, None


def forge_lines(verb, flags):
    """Run one stu-forge verb (the test stand-in when STU_FLEET_FORGE is set) -> its result lines, or
    raise ForgeError carrying the error class only."""
    import fleet_sweep
    cmd = os.environ.get("STU_FLEET_FORGE")
    argv = ([cmd] if cmd else [sys.executable, os.path.join(HERE, "stu_forge.py")]) + [verb] + list(flags)
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise fleet_sweep.ForgeError("unreachable")
    lines = p.stdout.splitlines()
    if p.returncode != 0 or not lines or lines[-1] != "OK":
        m = re.match(r"ERROR (\S+)", lines[-1]) if lines else None
        raise fleet_sweep.ForgeError(m.group(1) if m else "unreachable")
    return lines[:-1]


def sweep_pr_info(slug, num):
    """One PR's facts through the forge."""
    import fleet_sweep
    lines = forge_lines("pr-info", ["--slug", slug, "--pr", str(num)])
    got = dict(ln.partition(" ")[::2] for ln in lines)
    try:
        updated = parse_stamp(got["UPDATED"])
        return {"state": got["STATE"], "draft": got["DRAFT"] == "yes", "head_sha": got["HEAD_SHA"],
                "head_repo": got["HEAD_REPO"], "updated": updated}
    except (KeyError, ValueError):
        raise fleet_sweep.ForgeError("unparsed")


def parse_epic_line(ln):
    w = ln.split(" ")
    if len(w) != 10 or w[0] != "EPIC" or w[7] not in ("no", "reopened", "marked", "unsure"):
        raise ValueError(ln)
    refs = []
    for x in ([] if w[9] == "-" else w[9].split(",")):
        refs.append(int(x) if x.isdigit() else x)
    return {"number": int(w[1]), "updated": parse_stamp(w[2]), "subs": int(w[3]),
            "closed": int(w[4]), "last_closed": None if w[5] == "-" else parse_stamp(w[5]),
            "keep": w[6] == "yes", "hold": w[7], "completed": int(w[8]), "sub_numbers": refs}


def sweep_epics(slug, label, issue=None):
    """-> the open epics (issues carrying `label`) with their sub-issue facts; with `issue`, that one
    epic read afresh ([] when it is no longer an open epic)."""
    import fleet_sweep
    flags = ["--slug", slug, "--label", label] + (["--issue", str(issue)] if issue else [])
    try:
        return [parse_epic_line(ln) for ln in forge_lines("epics", flags)]
    except ValueError:
        raise fleet_sweep.ForgeError("unparsed")


def sweep_unfiled(slug, label, project, since):
    """-> the open issues created since `since` (epoch) with their parent, board and epic facts."""
    import fleet_sweep
    flags = ["--slug", slug, "--label", label, "--since", datetime.fromtimestamp(
        since, timezone.utc).strftime(FMT)]
    if project:
        flags += ["--project", project]
    out = []
    try:
        for ln in forge_lines("unfiled", flags):
            w = ln.split(" ")
            if len(w) != 6 or w[0] != "ISSUE":
                raise ValueError(ln)
            out.append({"number": int(w[1]), "created": parse_stamp(w[2]), "parent": w[3] == "yes",
                        "on_project": w[4] == "yes", "epic": w[5] == "yes"})
    except ValueError:
        raise fleet_sweep.ForgeError("unparsed")
    return out


def sweep_epic_close(slug, number, body, reason="completed"):
    forge_lines("epic-close", ["--slug", slug, "--issue", str(number), "--body", body, "--reason", reason])


def home_config(cfg):
    """`cfg` as the HOME row (the family's first) sees it. The sweep works on the home repository
    whichever repository it was started from, so the slug must not be the cwd's row's."""
    rows = cfg.get("_ROWS") or []
    if cfg.get("_HOME", True) or not rows:
        return cfg
    sys.path.insert(0, HERE)
    import stu_env
    try:
        return stu_env.resolve(require_config=True, repo=rows[0]["name"])
    except Exception as e:
        raise Fail(EXIT_ERROR, "cannot read the Stu config's home row: %s" % e)


def cmd_sweep(sub, a):
    import fleet_sweep
    program = a["program"]
    prog = load_program(program)
    rc = need_valid(prog)
    if rc:
        return rc
    board = {b["slug"]: b for b in effective_board(prog)}
    runs = []
    for r in prog["runs"]:
        facts = scoreboard_facts(r["objective"])
        handoff = None
        try:
            with open(r["objective"], encoding="utf-8") as f:
                path = last_handoff(f.read())
            if path != "none" and os.path.isabs(path):
                with open(path, encoding="utf-8") as f:
                    handoff = f.read()
        except (OSError, UnicodeDecodeError):
            pass
        readied = set((facts or {}).get("readied", [])) - set((facts or {}).get("merged", []))
        runs.append({"slug": r["slug"], "state": board[r["slug"]]["state"], "handoff": handoff,
                     "readied": readied})
    with fleet_sweep.SweepLock(program + ".sweep.lock") as lk:
        if not lk.held:
            print("sweep: already running")
            return 0
        try:
            cfg = config_values()
        except Fail:
            cfg = {}
        run_home = os.environ.get("STU_FLEET_LEDGER_DIR") or (
            os.path.join(cfg["RUN_HOME"], "ledger-inbox") if cfg.get("RUN_HOME") else None)
        floor = header_number(prog, "Disk floor")
        logpath = program + ".sweep.log"

        def log(text):
            try:
                with open(logpath, "a") as fh:
                    fh.write("%s %s\n" % (stamp(), text))
            except OSError:
                pass
        try:
            timeout = float(os.environ.get("STU_FLEET_CLEANUP_TIMEOUT") or fleet_sweep.CLEANUP_TIMEOUT)
        except ValueError:
            timeout = fleet_sweep.CLEANUP_TIMEOUT
        ctx = fleet_sweep.Ctx(
            now=now_epoch(), runs=runs, pr_info_fn=sweep_pr_info, lsof_fn=lsof_cwds, log_fn=log,
            worktrees_dir=os.environ.get("STU_FLEET_WORKTREES_DIR") or cfg.get("WORKTREES_DIR"),
            disposable=fleet_sweep.disposable_names(cfg.get("CLEANUP_DISPOSABLE")),
            ledger_dir=run_home, floor=floor, cleanup_dir=cfg.get("RUN_HOME") or os.path.dirname(
                os.path.abspath(program)),
            cleanup_timeout=timeout, free_fn=(lambda: free_gb(program)))
        try:
            ctx.cleanup_cmd = cleanup_command()
        except Fail:
            ctx.cleanup_cmd = ""
        if not os.environ.get("STU_FLEET_LEDGER_DIR"):
            ctx.ledger_count_fn = ledger_counter(cfg, run_home)
        label = os.environ.get("STU_FLEET_EPIC_LABEL")
        project = os.environ.get("STU_FLEET_ISSUE_PROJECT")
        try:
            hcfg = home_config(cfg)
        except Fail:
            hcfg = {}  # an unreadable home row means no epic work, never the cwd's row
            label = ""
        slug = os.environ.get("STU_FLEET_GITHUB_REPO") or hcfg.get("GITHUB_REPO") or ""
        ctx.epic_label = (hcfg.get("EPIC_LABEL") or "" if label is None else label).strip()
        ctx.issue_project = (hcfg.get("ISSUE_PROJECT") or "" if project is None else project).strip()
        ctx.slug = slug.strip()
        if ctx.epic_label and ctx.slug:  # blank key: no forge call about issues at all
            ctx.epics_fn = lambda: sweep_epics(ctx.slug, ctx.epic_label)
            ctx.unfiled_fn = lambda since: sweep_unfiled(ctx.slug, ctx.epic_label, ctx.issue_project, since)
            ctx.epic_reread_fn = lambda n: sweep_epics(ctx.slug, ctx.epic_label, n)
            ctx.epic_close_fn = lambda n, body, reason: sweep_epic_close(ctx.slug, n, body, reason)
        if not ctx.worktrees_dir:
            ctx.log("no worktrees directory resolved; nothing will be removed")
        st = fleet_sweep.load_state(sweep_path(program))
        try:
            st, lines = fleet_sweep.sweep(ctx, st)
        except Exception as e:  # a sweep that crashes still records the failure and its finish time
            st["errors"] = {"sweep crashed (%s)" % type(e).__name__: st["errors"].get(
                "sweep crashed (%s)" % type(e).__name__, 0) + 1}
            st["finished"] = ctx.now
            lines = ["sweep: crashed (%s: %s)" % (type(e).__name__, e)]
            log(lines[0])
        fleet_sweep.save_state(sweep_path(program), st)
    print("\n".join(lines))
    return 0


def report_path(program):
    return program + ".report.json"


def report_empty():
    return {"version": 1, "last_n": 0, "runs": [], "confirmed": [], "asks": {}, "added": {},
            "attached": {}, "limits": [], "note": False, "pending": None}


def report_load(program):
    """The sidecar, or an empty one when there is no file. Unreadable is exit 3, never "nothing
    to report": it would silently re-announce every landing and renumber every ask."""
    path = report_path(program)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return report_empty()
    except OSError as e:
        raise Fail(EXIT_ERROR, "cannot read %s: %s" % (path, e))
    try:
        doc = json.loads(text)
        if not isinstance(doc, dict) or any(
                not isinstance(doc.get(k), t) or isinstance(doc.get(k), bool) != (t is bool)
                for k, t in REPORT_KEYS.items() if k in doc):
            raise ValueError("unexpected shape")
    except ValueError as e:
        raise Fail(EXIT_ERROR, "%s is unreadable (%s); fix it, or delete it, which takes every run's "
                               "scoreboard as a new silent baseline and restarts ask numbering at Q1" % (
                                   path, e))
    for k, v in report_empty().items():
        doc.setdefault(k, v)
    return doc


def report_save(program, doc):
    atomic_write(report_path(program), json.dumps(doc, indent=2, sort_keys=True) + "\n",
                 prefix=".fleet-report-")


def unit_names(text):
    """-> {unit id: what it is} from the objective's unit table (a `| ID | What it is |` header)."""
    names, cols = {}, None
    for ln in text.splitlines():
        if not ln.lstrip().startswith("|"):
            cols = None if not ln.strip() else cols
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        low = [c.lower() for c in cells]
        if "id" in low and "what it is" in low:
            cols = (low.index("id"), low.index("what it is"))
        elif cols and len(cells) > max(cols) and not re.fullmatch(r"[-: ]+", cells[cols[0]]):
            if cells[cols[0]] and cells[cols[1]]:
                names[cells[cols[0]]] = cells[cols[1]]
    return names


SHA_ENTRY = r"(\S+)@[0-9a-f]{7,64}"


def scoreboard_facts(path):
    """-> {"merged", "readied", "closed", "dropped": [unit ids], "names": {id: what}} from an
    objective's scoreboard, or None when the file or its `## Scoreboard` cannot be read. The union
    runs over every lane. A Merged or Readied entry that is not `<id>@<sha>` (a torn line) is
    ignored, so an unparsed entry is never a landing. `Merged/readied:` reads as both."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    blocks = _sb_blocks(lines)
    if blocks is None:
        return None
    facts = {"merged": [], "readied": [], "closed": [], "dropped": [], "names": unit_names(text)}

    def add(key, uid):
        if uid not in facts[key]:
            facts[key].append(uid)

    for blk in blocks:
        for label, keys in (("Merged", ("merged",)), ("Readied", ("readied",)),
                            ("Merged/readied", ("merged", "readied"))):
            f = _field_at(lines, blk, label)
            for item in (f[1] if f else []):
                m = re.fullmatch(SHA_ENTRY, item)
                if m:
                    for k in keys:
                        add(k, m.group(1))
        f = _field_at(lines, blk, "Closed")
        for item in (f[1] if f else []):
            word = item.split()[0]
            if word.upper() == "NONE":
                continue
            add("closed", word)
            if "(dropped by the owner" in item:
                add("dropped", word)
    return facts


def run_items(slug, facts, state, stop="none"):
    """-> [(key, kind, unit id or slug)] a run has reached: landed (`Merged:`), ready (`Readied:`
    less `Merged:`), finished another way (any other `Closed:` unit the owner did not drop), done."""
    out = []
    for uid in facts["merged"]:
        out.append(("landed:%s:%s" % (slug, uid), "landed", uid))
    for uid in facts["readied"]:
        if uid not in facts["merged"]:
            out.append(("ready:%s:%s" % (slug, uid), "ready", uid))
    for uid in facts["closed"]:
        if uid not in facts["dropped"] and uid not in facts["merged"] and uid not in facts["readied"]:
            out.append(("finished:%s:%s" % (slug, uid), "finished", uid))
    if state == "done" and stop.startswith("check:"):
        # never started: not `Done:`. A later owner drop is a new outcome, so it gets its own key.
        key = "notstarted:%s%s" % (slug, ":dropped" if stop == "check: dropped by you" else "")
        out.append((key, "notstarted", slug))
    elif state == "done":
        out.append(("done:%s" % slug, "done", slug))
    return out


def not_started_text(run, stop):
    """The report sentence for a run whose check kept it from starting."""
    line = re.sub(r"^check: (?:(?:STALE|WRONG) )?", "", stop).strip().rstrip(".")
    who = "#%d" % run["check"] if run.get("check") else run["slug"]
    if line == "dropped by you":
        return "Not started: %s (dropped by you)" % who
    return "Not started: %s (%s); say go to start it." % (who, line)


def brief_asks_text(run, b, d):
    keep, nums = brief_block(run, b, d)
    return keep + ["Answer: %s: %s" % (run["slug"], answer_example(nums))]


OWNER_TITLES = ((r"needs \d+ lanes, cap \d+$", "%(slug)s needs more lanes than the cap allows"),
                (r"fed by .+, objective missing or invalid", "Objective missing or invalid for %(slug)s"),
                (r"loop guard", "%(slug)s stopped: two launches closed no unit"),
                (r"after .+ not started$", "%(slug)s waits on a run that was not started"))
LIMIT_REASON = r"(?:cycle budget spent \d+/\d+|stop at \S+ passed)$"
JOB_LIMIT_REASON = r"(?:usage limit.*|judgment jobs spent \S+|stop at \S+ passed)$"


def derive_asks(prog, board, lim, hold_briefs):
    """-> ([{key, title, lines}] oldest-first discovery order, held keys). Every `next` line that
    needs the owner (a drafted brief, a verdict job, an `owner` line, an `owner job` line) is one
    ask; runs stopped by one limit, and jobs paused by one limit, are one ask. A key carries the
    run's launch count or the job's dispatch count, so a later ask is never an old one."""
    bmap = {b["slug"]: b for b in board}
    decided, _ = decide(prog, bmap, lane_cap(prog), lim)
    asks, held, groups = [], set(), {}
    drafts = {r["slug"]: (r, b, d) for r, b, d in drafted_runs(prog)}
    jobs = {j["slug"]: j for j in prog["judgment"]}
    for slug, word, text in decided:
        b = bmap[slug]
        if word == "brief":
            key = "brief:%s#%d" % (slug, b["launches"])
            if hold_briefs:
                held.add(key)
            else:
                asks.append({"key": key, "title": "Rulings for %s" % slug,
                             "lines": brief_asks_text(*drafts[slug])})
        elif word == "owner":
            raw = "owner %s — %s" % (slug, text)
            if re.match(LIMIT_REASON, text):
                key = "limit:%s" % text
                if key not in groups:
                    groups[key] = {"key": key, "title": text[0].upper() + text[1:], "lines": [text], "runs": []}
                    asks.append(groups[key])
                groups[key]["runs"].append(slug)
                continue
            title = next((t % {"slug": slug} for pat, t in OWNER_TITLES if re.match(pat, text)), None)
            if text.startswith("check:"):
                rr = [x for x in prog["runs"] if x["slug"] == slug][0]
                title = "%s %s" % ("#%d" % rr["check"] if rr.get("check") else slug,
                                   text[len("check:"):].strip())
            asks.append({"key": "owner:%s#%d" % (slug, b["launches"]),
                         "title": title or raw, "lines": [text] if title else []})
    for g in groups.values():
        g["lines"].append("Waiting: %s" % ", ".join(g.pop("runs")))
    jgroups = {}
    jb = {j["slug"]: j for j in effective_jobs(prog)}
    for ln in decide_jobs(prog, lim):
        m = re.match(r"owner job (\S+) — (.*)$", ln)
        v = re.match(r"verdict job (\S+) — (.*)$", ln)
        if m and re.match(JOB_LIMIT_REASON, m.group(2)):
            reason = m.group(2).split(";")[0] if m.group(2).startswith("usage limit") else m.group(2)
            key = "joblimit:%s" % reason
            if key not in jgroups:
                title = ("Judgment work is paused by a usage limit" if reason == "usage limit" else
                         "Judgment jobs: %s" % reason)
                jgroups[key] = {"key": key, "title": title, "lines": [], "jobs": []}
                asks.append(jgroups[key])
            jgroups[key]["jobs"].append(ln)
        elif m:
            asks.append({"key": "ownerjob:%s#%d" % (m.group(1), jb[m.group(1)]["dispatches"]),
                         "title": ln, "lines": []})
        elif v:
            slug = v.group(1)
            title = ("Design choice: %s" % slug) if jobs[slug]["kind"] == "design" else ln
            asks.append({"key": "verdict:%s#%d" % (slug, jb[slug]["dispatches"]),
                         "title": title, "lines": [ln] if title != ln else []})
    for g in jgroups.values():
        g["lines"] = g.pop("jobs")
    return asks, held


def ask_hash(ask):
    return hashlib.sha1(("%s\n%s" % (ask["title"], "\n".join(ask["lines"]))).encode("utf-8")).hexdigest()[:12]


def report_asks(doc, prog, board, lim, hold_briefs):
    """-> the open asks in number order, each {key, n, title, lines, hash}; assigns a number to an
    ask printed for the first time (never reused) and forgets one that is no longer open."""
    derived, held = derive_asks(prog, board, lim, hold_briefs)
    open_asks = list(derived)
    for key, v in doc["added"].items():
        open_asks.append({"key": "added:" + key, "title": v["title"], "lines": v["text"].splitlines()})
    live = {x["key"] for x in open_asks} | held
    for key in [k for k in doc["asks"] if k not in live]:
        del doc["asks"][key]
    for x in open_asks:
        m = re.fullmatch(r"(verdict|brief):(.+)#(\d+)", x["key"])
        att = doc["attached"].get("%s:%s" % (m.group(1), m.group(2))) if m else None
        if att and att.get("n") == int(m.group(3)):  # text attached to this very ask, not an earlier round
            x["lines"] = x["lines"] + att["text"].splitlines()
    for x in open_asks:
        ent = doc["asks"].get(x["key"])
        if ent is None:
            doc["last_n"] += 1
            ent = doc["asks"][x["key"]] = {"n": doc["last_n"], "seen": None, "full": None}
        x["n"], x["hash"], x["ent"] = ent["n"], ask_hash(x), ent
    return sorted(open_asks, key=lambda x: x["n"])


def limit_phrases(prog, lim, hold, program=None):
    """-> [(key, text)] of the standing limit conditions that are true now (each reported once per
    time it becomes true): quota at its cap, disk below its floor, the merge hold with its reason."""
    out = []
    q, qcap, reached = lim["quota"]
    if reached:
        out.append(("hold-quota", "quota is at its cap (%s%% of %s%%), so nothing new starts" % (fmt_num(q), qcap)))
    free, floor, below = lim["disk"]
    if below:
        out.append(("hold-disk", "free disk is below its floor (%sG of %sG), so nothing new starts" % (
            fmt_num(free), floor)))
    if hold:
        out.append(("merge-hold:%s" % hold["reason"], "the merge hold is set: %s" % hold["reason"]))
    if program:
        out += sweep_findings(program)  # kept, stuck, ledger and failing items: never `push: yes`
    return out


def cmd_report(sub, a):
    program = a["program"]
    if "sent" in a and ("open" in a or "hold-briefs" in a):
        raise Fail(EXIT_USAGE, "--sent stands alone")
    if "sent" in a:
        return report_sent(a)
    prog = load_program(program)
    rc = need_valid(prog)
    if rc:
        return rc
    if "open" in a:
        with ProgramLocked(program) as pl:  # a number shown is a number kept: save before printing
            prog = pl.prog
            rc = need_valid(prog)
            if rc:
                return rc
            doc = report_load(program)
            board = effective_board(prog)
            lim = limits(prog, board, prog["fleet"])
            asks = report_asks(doc, prog, board, lim, False)
            report_save(program, doc)
        if not asks:
            print("Open for you: none")
            return 0
        print("Open for you:")
        for x in asks:
            print("Q%d. %s" % (x["n"], x["title"]))
        return 0
    maybe_start_sweep(program)
    readings = take_readings(prog, program)
    hold = load(state_path())["hold"]
    with ProgramLocked(program) as pl:
        prog = pl.prog
        rc = need_valid(prog)
        if rc:
            return rc
        board = effective_board(prog)
        if readings["ok"] and not readings["err"] and "quota-failed" in prog["fleet"]["notices"]:
            # a good reading re-arms the failure notice
            prog["fleet"]["notices"] = [n for n in prog["fleet"]["notices"] if n != "quota-failed"]
            pl.write(board)
        lim = limits(prog, board, prog["fleet"], readings)
        doc = report_load(program)
        confirmed = set(doc["confirmed"])
        seeded = False
        for r in prog["runs"]:  # a run not yet in the state: its scoreboard is the silent baseline
            if r["slug"] in doc["runs"]:
                continue
            facts = scoreboard_facts(r["objective"])
            b = [x for x in board if x["slug"] == r["slug"]][0]
            if facts is None and b["state"] != "done":
                continue
            keys = [k for k, kind, _ in run_items(r["slug"], facts or {
                "merged": [], "readied": [], "closed": [], "dropped": []}, b["state"], b["stop"])
                if kind != "notstarted"]  # a not-started run is news the first report must carry
            seeded = seeded or bool(keys)
            confirmed.update(keys)
            doc["runs"].append(r["slug"])
        doc["confirmed"] = sorted(confirmed)
        if seeded:
            doc["note"] = True
        items = []  # (kind, key, text)
        for r in prog["runs"]:
            if r["slug"] not in doc["runs"]:
                continue
            facts = scoreboard_facts(r["objective"])
            b = [x for x in board if x["slug"] == r["slug"]][0]
            for key, kind, uid in run_items(r["slug"], facts or {
                    "merged": [], "readied": [], "closed": [], "dropped": [], "names": {}}, b["state"], b["stop"]):
                if key not in confirmed:
                    name = uid if kind == "done" else (facts or {}).get("names", {}).get(uid, uid)
                    items.append((kind, key, not_started_text(r, b["stop"]) if kind == "notstarted" else
                                  name if kind == "done" else "%s (%s)" % (name, r["slug"])))
        now_true = limit_phrases(prog, lim, hold, program)
        doc["limits"] = [k for k in doc["limits"] if k in {k2 for k2, _ in now_true}]
        notices = new_notices(lim, prog["fleet"]["notices"])
        phrases = list(notices) + [(k, t) for k, t in now_true if k not in doc["limits"]]
        old = doc["pending"] or {}
        have = {k for k, _ in phrases}
        # an unconfirmed batch is replayed until --sent, even after its condition has cleared
        carried = [(k, old["texts"][k]) for k in old.get("notices", []) + old.get("limits", [])
                   if k not in have and k in old.get("texts", {})]
        notice_keys = {k for k, _ in notices} | set(old.get("notices", []))
        phrases = carried + phrases
        asks = report_asks(doc, prog, board, lim, "hold-briefs" in a)
        new_ask = any(x["ent"]["seen"] is None for x in asks)
        changed = any(x["ent"]["seen"] not in (None, x["hash"]) for x in asks)
        first_unshown = bool(asks) and asks[0]["ent"]["full"] != asks[0]["hash"]
        if not (items or phrases or new_ask or changed or first_unshown or doc["note"]):
            doc["pending"] = None
            report_save(program, doc)
            print("report: nothing")
            return 0
        lines = []
        if doc["pending"]:
            lines.append(REPEAT_HEAD)
        if doc["note"]:
            lines.append(BASELINE_NOTE)
        head = []
        for kind, label in (("landed", "Landed"), ("ready", "Ready, not merged"),
                            ("finished", "Finished another way")):
            got = [t for k, _, t in items if k == kind]
            if got:
                head.append("%s: %s" % (label, ", ".join(got)))
        if head:
            lines.append(". ".join(head) + ".")
        done = [t for k, _, t in items if k == "done"]
        if done:
            lines.append("Done: %s." % ", ".join(done))
        lines += [t for k, _, t in items if k == "notstarted"]
        if phrases:
            lines.append("Limits: %s." % ". ".join(t for _, t in phrases))
        listed = {}
        if asks:
            lines.append("Open for you:")
            for i, x in enumerate(asks):
                lines.append("Q%d. %s" % (x["n"], x["title"]))
                if i == 0 and x["ent"]["full"] != x["hash"]:
                    lines += x["lines"]
                listed[x["key"]] = {"hash": x["hash"], "full": i == 0}
        push = new_ask or any(k in PUSH_LIMITS for k, _ in phrases)
        pend = {"items": [k for _, k, _ in items],
                "notices": [k for k, _ in phrases if k in notice_keys],
                "limits": [k for k, _ in phrases if k not in notice_keys],
                "texts": {k: t for k, t in phrases},
                "asks": listed, "note": doc["note"]}
        pend["id"] = hashlib.sha1(json.dumps([lines, pend], sort_keys=True).encode("utf-8")).hexdigest()[:12]
        doc["pending"] = pend
        report_save(program, doc)
    print("\n".join(lines))
    if push:
        print("push: yes")
    print("batch: %s" % pend["id"])
    return 0


def report_sent(a):
    """`report --sent <id>`: the coordinator emitted that batch. Marks exactly its items confirmed
    and writes its notices to the fleet line (after the send, so a crash cannot lose one)."""
    program = a["program"]
    prog = load_program(program)
    rc = need_valid(prog)
    if rc:
        return rc
    with ProgramLocked(program) as pl:
        prog = pl.prog
        rc = need_valid(prog)
        if rc:
            return rc
        doc = report_load(program)
        pend = doc["pending"]
        if not pend or pend["id"] != a["sent"]:
            return refuse(EXIT_BOARD, "fleet-board: %s is not the pending batch (%s); nothing changed" % (
                a["sent"], pend["id"] if pend else "none pending"))
        # the sidecar is saved first: a crash after it can only re-announce a notice, and a crash
        # before it leaves the batch pending, so no crash counts a notice as delivered unsent
        fresh = [n for n in pend["notices"] if n not in prog["fleet"]["notices"]]
        doc["confirmed"] = sorted(set(doc["confirmed"]) | set(pend["items"]))
        # only a hold still true now is marked reported: one seen to clear is reportable again
        lim = limits(prog, effective_board(prog), prog["fleet"], take_readings(prog, program))
        active = {k for k, _ in limit_phrases(prog, lim, load(state_path())["hold"], program)}
        doc["limits"] = [k for k in dict.fromkeys(doc["limits"] + pend["limits"]) if k in active]
        for key, v in pend["asks"].items():
            ent = doc["asks"].get(key)
            if ent:
                ent["seen"] = v["hash"]
                if v["full"]:
                    ent["full"] = v["hash"]
        if pend["note"]:
            doc["note"] = False
        doc["pending"] = None
        report_save(program, doc)
        if fresh:
            prog["fleet"]["notices"] += fresh
            pl.write(effective_board(prog))
    print("sent %s" % a["sent"])
    return 0


def report_seed(program, run, state):
    """`board launch`: a run the report state does not know takes its scoreboard as a silent
    baseline. Called under the program lock; an unreadable sidecar is left for `report` to refuse."""
    try:
        doc = report_load(program)
        if run["slug"] in doc["runs"]:
            return
        facts = scoreboard_facts(run["objective"])
        if facts is None:
            return
        doc["confirmed"] = sorted(set(doc["confirmed"]) | {k for k, _, _ in run_items(
            run["slug"], facts, state)})  # state is never done here: a launch is of a queued run
        doc["runs"].append(run["slug"])
        report_save(program, doc)
    except (Fail, OSError, TypeError, ValueError, KeyError, AttributeError):
        pass  # the launch must not abort over the report state


def cmd_ask(sub, a):
    program = a["program"]
    with ProgramLocked(program) as pl:
        rc = need_valid(pl.prog)
        if rc:
            return rc
        doc = report_load(program)
        if sub == "add" and re.match(r"(verdict|brief):", a.get("key", "")):
            need(a, "key", "file")
            if "title" in a:
                raise Fail(EXIT_USAGE, "a verdict: or brief: key attaches text to the board's own ask; "
                                       "it takes no --title")
            kind, _, slug = a["key"].partition(":")
            board = effective_board(pl.prog)
            derived, _ = derive_asks(pl.prog, board, limits(pl.prog, board, pl.prog["fleet"]), False)
            hit = [x["key"] for x in derived if x["key"].startswith("%s:%s#" % (kind, slug))]
            if not hit:
                return refuse(EXIT_BOARD, "fleet-board: the board has no open %s ask for %s; nothing "
                                          "to attach to" % (kind, slug))
            text = read_text(a["file"], "ask text").rstrip("\n")
            verb = "updated" if a["key"] in doc["attached"] else "attached"
            doc["attached"][a["key"]] = {"n": int(hit[0].rsplit("#", 1)[1]), "text": text}
            report_save(program, doc)
            print("ask %s %s" % (a["key"], verb))
            return 0
        if sub == "add":
            need(a, "key", "title", "file")
            if not re.fullmatch(ASK_KEY_RE, a["key"]):
                raise Fail(EXIT_USAGE, "--key must be letters, digits and . _ : # -")
            title = a["title"].strip()
            if not title or "\n" in title:
                raise Fail(EXIT_USAGE, "--title must be one non-empty line")
            text = read_text(a["file"], "ask text").rstrip("\n")
            verb = "updated" if a["key"] in doc["added"] else "added"
            doc["added"][a["key"]] = {"title": title, "text": text}
            report_save(program, doc)
            print("ask %s %s" % (a["key"], verb))
            return 0
        need(a, "id")
        m = re.fullmatch(r"Q(\d+)", a["id"])
        if not m:
            raise Fail(EXIT_USAGE, "--id must be Q<n>")
        n = int(m.group(1))
        hit = [k for k, v in doc["asks"].items() if v["n"] == n]
        if not hit:
            return refuse(EXIT_BOARD, "fleet-board: Q%d is not an open ask" % n)
        if not hit[0].startswith("added:"):
            return refuse(EXIT_BOARD, "fleet-board: Q%d comes from the board; it drops out of the "
                                      "list by itself when its state changes" % n)
        doc["added"].pop(hit[0][len("added:"):], None)
        del doc["asks"][hit[0]]
        report_save(program, doc)
        print("ask Q%d closed" % n)
        return 0


# ---- command line -----------------------------------------------------------------------

SPEC = {
    ("program", "new"): (("issues", "objective", "lanes", "name", "quota", "fable", "models", "disk"), ()),
    ("hold", "set"): (("reason",), ()),
    ("hold", "clear"): ((), ()),
    ("hold", "status"): ((), ()),
    ("lock", "take"): (("slug", "pr", "sha", "label"), ()),
    ("lock", "release"): (("pr", "slug", "token"), ("landed",)),
    ("lock", "status"): ((), ()),
    ("lock", "arm"): (("slug", "pr", "sha", "method", "label", "token"), ("no-auto", "no-lock")),
    ("lock", "merge-at"): (("slug", "pr", "sha", "method", "token"), ("no-lock", "admin")),
    ("lock", "merge-row"): (("pr", "sha", "token"), ()),
    ("lock", "gated"): (("slug", "pr", "sha"), ()),
    ("handed-over", None): (("objective",), ()),
}
# commands whose first argument after the subcommand is the program file
PROGRAM_SPEC = {
    ("program", "check"): ((), ()),
    ("board", "show"): ((), ()),
    ("board", "launch"): (("run",), ()),
    ("board", "record"): (("run", "return"), ()),
    ("board", "requeue"): (("run", "job"), ()),
    ("board", "idle"): (("run", "job"), ()),
    ("board", "relaunch"): (("run",), ()),
    ("board", "check-start"): (("run",), ()),
    ("board", "checked"): (("run", "return", "nonce", "owner", "line"), ()),
    ("board", "judgment"): (("job",), ()),
    ("board", "judged"): (("job", "return"), ()),
    ("board", "verdict"): (("job", "line"), ("done",)),
    ("board", "draft"): (("run", "return"), ()),
    ("board", "settled"): (("run", "return"), ()),
    ("board", "set-cap"): (("run", "cap"), ()),
    ("board", "set-budget"): (("budget",), ()),
    ("board", "set-limit"): (("quota", "fable", "models", "disk"), ()),
    ("brief", None): ((), ()),
    ("answer", None): (("line",), ()),
    ("spend", None): ((), ()),
    ("actuals", None): ((), ()),
    ("next", None): ((), ()),
    ("report", None): (("sent",), ("open", "hold-briefs")),
    ("sweep", None): ((), ()),
    ("ask", "add"): (("key", "title", "file"), ()),
    ("ask", "close"): (("id",), ()),
}
USAGE = ("usage: stu-fleet hold set|clear|status | lock take|release|status|arm|merge-at|merge-row ROW|gated [flags] | "
         "handed-over --objective P | "
         "program check P | program new --issues N,N|--objective PATH [--lanes N] [--name NAME] [--quota N%|none] [--fable N%|none] [--models LINE] [--disk NG|none] | board show|launch|record|requeue|idle|relaunch|check-start|checked|judgment|judged|verdict|draft|settled|set-cap|set-budget|set-limit P [flags] | spend P | actuals P | next P | "
         "brief P | answer P --line TEXT | report P [--open] [--hold-briefs] [--sent ID] | sweep P | "
         "ask add P --key K [--title T] --file F | ask close P --id Q<n>")


def parse(argv):
    if argv and argv[0] in ("spend", "next", "actuals", "brief", "answer", "report", "sweep", "handed-over"):
        key, rest = (argv[0], None), argv[1:]
    elif len(argv) >= 2 and (argv[0], argv[1]) in PROGRAM_SPEC:
        key, rest = (argv[0], argv[1]), argv[2:]
    elif len(argv) >= 2 and (argv[0], argv[1]) in SPEC:
        key, rest = (argv[0], argv[1]), argv[2:]
    else:
        raise Fail(EXIT_USAGE, USAGE)
    values, bools = (PROGRAM_SPEC if key in PROGRAM_SPEC else SPEC)[key]
    a, i = {}, 0
    if key in PROGRAM_SPEC:
        if not rest or rest[0].startswith("--"):
            raise Fail(EXIT_USAGE, "%s needs the program file path" % " ".join(
                x for x in key if x))
        a["program"], rest = rest[0], rest[1:]
    if key == ("lock", "merge-row"):  # the row comes first, so one permission rule can name it
        if not rest or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", rest[0]):
            raise Fail(EXIT_USAGE, "lock merge-row needs the row name first")
        a["row"], rest = rest[0], rest[1:]
    while i < len(rest):
        tok = rest[i]
        name = tok[2:] if tok.startswith("--") else ""
        if name in bools:
            a[name] = True
            i += 1
        elif name in values:
            if i + 1 >= len(rest):
                raise Fail(EXIT_USAGE, "%s needs a value" % tok)
            a[name] = rest[i + 1]
            i += 2
        else:
            raise Fail(EXIT_USAGE, "unexpected argument %r" % tok)
    return key[0], key[1], a


DISPATCH = {"hold": cmd_hold, "lock": cmd_lock, "program": cmd_program, "board": cmd_board,
            "spend": cmd_spend, "actuals": cmd_actuals, "next": cmd_next, "brief": cmd_brief,
            "answer": cmd_answer, "report": cmd_report, "ask": cmd_ask, "sweep": cmd_sweep,
            "handed-over": cmd_handed_over}


def main(argv):
    try:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
        sys.path.insert(0, HERE)
        import stu_env
        try:
            argv = stu_env.take_config_flag(argv)
        except stu_env.UsageError as e:
            raise Fail(EXIT_USAGE, "%s" % e)
        group, sub, a = parse(argv)
        return DISPATCH[group](sub, a)
    except Fail as e:
        sys.stderr.write("stu-fleet: %s\n" % e.msg)
        return e.code
    except Exception as e:  # fail closed: a gate reads a nonzero exit as a refusal
        sys.stderr.write("stu-fleet: %s: %s\n" % (type(e).__name__, e))
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
