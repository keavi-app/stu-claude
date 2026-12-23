---
name: fleet
description: Use when the owner wants several objectives run at once from one coordinator session — /stu:fleet <program path>. Experimental. Interactive main session only; it launches one supervisor per objective, keeps the fleet board, and brings the owner what needs them.
allowed-tools:
  - Agent
  - TaskStop
  - Bash
  - Write
  - PushNotification
---

# `/stu:fleet` — one coordinator, several supervised runs

**Startup:** run `stu-env` once and keep its values: `RUN_HOME`, `WORKTREES_DIR`, `PROJECT_GUIDE`, `GITHUB_REPO`, `MAIN_CHECKOUT`. This file names them that way. `PROJECT_GUIDE` is a path under `MAIN_CHECKOUT`.

Experimental. The design is `docs/fleet-design.md` (the program file format is there). You are
the **coordinator**: the interactive main session. You never run a cycle yourself and never
write the main checkout. The scripts hold the state and make the decisions; you carry them out
and report. Everything runtime-specific is in "Runtime binding" at the end; the rest of this
file names seven **operations** and is otherwise about files, scripts and schemas.

The seven operations:

1. launch a supervisor;
2. dispatch a seat agent (verifier, settler, scout) with a model;
3. wait for a return or a deadline, whichever comes first, and re-arm the deadline;
4. list a supervisor's live descendants;
5. stop a supervisor;
6. send the owner a brief and receive their one-line answer;
7. notify the owner one-way.

## 1. Startup

**Plain words instead of a path.** When the owner gives words (issue numbers, limits) and not a
program path, extract the issue numbers and any limits, then run
`stu-fleet program new --issues 123,124 [--name NAME] [--quota N%|none] [--fable N%|none]
[--models LINE] [--disk NG|none]` (the limit flags take what `board set-limit` takes; the
`Quota cap:`, `Disk floor:` and `Models:` defaults it writes are marked as defaults in its
output). Never guess an issue number: text you cannot turn into numbers is one question to the
owner before anything runs. A nonzero exit writes nothing: show its lines verbatim and stop. On
exit 0 the **first reply** is its output: the program path, one line per issue with its title
(`checking`, or why it got no run) and the limits in force with defaults marked. Then continue at
step 1 below with the program path it printed. One run per issue; the issue text is never copied
into an objective.

A run skill in coordinated mode arrives here with a program `stu-fleet program new --objective`
wrote (one run, no check field): start at step 1 below with that path. The coordinator's context
already holds the owner's conversation, so section 4 applies from the first reading.

1. Run `stu-fleet program check <program path>`. Exit 0 is required. Anything else: stop and
   show its `BLOCKED` lines verbatim. An unreadable path is a stop too.
2. Compare the program's `Merge lock:` line (absent means `on`) with `MERGE_LOCK` from
   `stu-env`. A gate reads only the config, never the program, so a program that wants the lock
   while the config says `off` would be silently ignored. When they disagree, stop and name the
   fix: set `merge_lock: on` (or `off`, to match the program) in the Stu config, or change the
   program's line. Do not edit either yourself.
3. Run `stu-fleet report <program path>` and tell the owner what it prints (see "Telling the
   owner" below), then confirm it with `report --sent`. There is no startup status message:
   `board show`, `spend` and `actuals` are run only when the owner asks for them. They only
   report; the limits are enforced by `next` and the `board` commands (see "Limits" below).

**Where you save returns.** Every return you save (a judgment return, a supervisor return, a
settler return) goes under the **return directory**
`RUN_HOME/runs/<program name>/<slug>/`, where `<program name>` is the `# Fleet program: <name>`
line (`stu-fleet program check` prints it as `program: <name>`) and `<slug>` is the run or job
slug. Two programs that reuse a slug then cannot collide. Settler returns go in its `settle/`
subdirectory. (The settler's own draft file is written by the settler, not by you.)

## 2. The loop

Run `stu-fleet next <program path>` and read its **stdout**. It exits 12 with its full output
when the forge cannot answer for the merge lock's holder; that is not a failure here. Any other
nonzero exit from `stu-fleet` (1, 2, 3 or 13, from `program`, `board` or `next`) stops the loop:
put its `REFUSED` or `BLOCKED` lines into an ask (`ask add` first, below), run `report`, and do
nothing else until the owner answers. Only when `ask` or `report` themselves fail, show those
lines to the owner raw and nothing else. Act on the lines, then run `next` again after every state change.

**Never send a supervisor a message,** live or finished: a message resumes a finished tree
beside the new launch, and two supervisors then share one unit list. Apply a limit or
instruction change with the board commands below (`board set-cap`, `board set-budget`, `board set-limit`); the
running supervisor finishes under the old value and the next launch reads the new one.
`board launch` and `board relaunch` refuse (13) while the run's previous supervisor tree has a
live agent: stop it (operation 5) and retry.

- `start <slug>`: first compare the cycles that remain with the units outstanding. Remaining is
  the run's `cap` from `stu-fleet program check` minus the numerator of the objective
  scoreboard's `Cycles used:` (the count a launch resumes from; `stu-fleet spend` cycles are
  cumulative across launches and do not apply to the cap); outstanding is the objective scoreboard's
  `Outstanding:` line. When fewer cycles remain than units, ask the owner the cap question
  first (a raise of the objective's cap, and of the program's cycle budget if it would then be
  short) and launch after the answer. Then run
  `stu-fleet board launch <program path> --run <slug>` (it accepts only a
  `queued` run). Its **last stdout line** is `nonce: <nonce>`; launch a supervisor (operation 1)
  for that run with `STU-SUPERVISED: <nonce>` using exactly that nonce, never one you generate,
  and the objective path in its prompt, so it runs `/stu:run` in supervised mode. Keep its agent
  id and the nonce. Then wait (operation 3) with **one deadline per supervisor**, armed alongside
  the launch; never one shared deadline.
  **When the deadline fires,** check the supervisor's tree (operation 4). Alive: re-arm the
  deadline, with no bound on the number of re-arms, because a healthy supervisor legitimately
  runs 4 to 7 hours or more. Idle (nothing live and no return has arrived): first stop the old
  supervisor (operation 5), and only after it is stopped run
  `stu-fleet board idle <program path> --run <slug>`, then `next`. Never two supervisors on one
  unit list: `board idle` comes only after the stop. A refusal (13) goes to the owner as printed.
  The run skill's repair message, single restart and 6-hour re-arm bound are for orchestrators
  and do not apply to supervisors.
- `check <slug> — issue #<n> | model: sonnet`: a run whose Runs line carries `check: #<n>` and
  has not been checked. Run `stu-fleet board check-start <program path> --run <slug>` (it moves
  the run to `checking` and prints a nonce as its last line; a refusal (13) goes to the owner as
  printed). Dispatch one `stu:verifier` (operation 2) per claimed run, all in one message, on the
  model the line names, carrying the repo row, the base branch, the issue number and the claim
  "issue #<n>'s described problem exists on the base branch today". Keep the agent id and the
  nonce. When it returns, save its return **byte for byte** (your file-writing tool, never a shell echo) under the return
  directory (never retype it), then run
  `stu-fleet board checked <program path> --run <slug> --nonce <nonce> --return <file>`. The
  script reads the verdict: `HOLDS` or `PARTIAL` queues the run, so `next` prints its `start`;
  `STALE` or `WRONG` leaves it not started, which `report` says once as `Not started:`. On
  `STALE` it also prints `comment: issue #<n> | evidence: <file>`: post one comment on that
  issue, `gh issue comment <n> --repo <its repo slug> --body-file <file you write>`, saying a
  check found the problem already fixed on the base branch and giving the verifier's evidence
  lines from the evidence file verbatim, so the issue does not go quiet. Never close the issue: the
  owner does;
  `VACUOUS`, `UNVERIFIED` or no verdict goes to the owner as one numbered ask. A refusal (13)
  means a late or duplicate return: nothing changed, tell the owner as printed. A `checking` run
  whose verifier you no longer hold (you took over) goes back with
  `stu-fleet board idle <program path> --run <slug>`. Checks never wait on each other, and the
  verifier's words are never written into an objective. The owner's answer to a held issue:
  `stu-fleet board checked <program path> --run <slug> --owner go|drop --line "<their words
  verbatim>"` (refused, 13, unless the run never launched and stopped at a check); you never
  write the objective.
- `start <slug> | model: <m>`, `relaunch <slug> — <stop> | model: <m>` and `judge <slug> | model:
  <m>`: when the program has a `Models:` header, `next` ends these lines with the model. Pass
  exactly that value as the `model` of the launch or dispatch (`inherit` means pass none). At the
  Fable cap `next` has already swapped `fable` and `inherit` for the fallback.
- `relaunch <slug> — handed over: <ids>`: a finished run whose PRs the owner has approved in the row's
  merge tool, or that merged there. Relaunch it like any other; its supervisor sends them back to the
  gate. `next` looks each time it runs, finished runs included.
- `moved <slug> — <id> <slug>#<pr> ...` (printed once): that PR is at a head the gate never passed.
  `ask add` it with `--key moved:<slug>:<id>` and the line as its text. Never re-gate or relaunch for it.
- `handed-over: <slug> ... not checked — ...`: the forge or the merge tool did not answer. Nothing to do;
  the next `next` tries again.
- `wait <slug> — quota <q>% at cap <c>%`, `wait <slug> — disk <n>G below floor <f>G` and `wait job
  <slug> — ...`: a standing limit holds new starts, relaunches and judgment work; nothing to do.
  `owner fleet — quota ...` or `owner fleet — disk ...` follows: nothing to send, since `report`
  says it once as a Limits item. Live supervisors are not stopped. `board relaunch` and `board judgment` refuse (13) at
  the same cap; the refusal goes to the owner as printed.
- A failed quota reading is not a hold: the cap is not enforced until a reading succeeds.
  Nothing to do; `report` says so once, as a Limits item.
- `wait <slug> — <reason>`: nothing to do. `wait <run> — fed by <job> (<state>)` is the same
  (`board show` says it too, as an indented `wait:` line under that run): a
  groom or audit job is still to write that run's objective, and the run starts only after it.
- `judge <slug>`: a queued judgment job. Run `stu-fleet board judgment <program path> --job <slug>`;
  a refusal (13) goes to the owner as printed and nothing is dispatched. On success dispatch the
  seat (operation 2) for the job's kind (groom or audit: the groomer; design: the designer) with
  the program line's scope, output and feeds, the objective path it must write when the job feeds
  a run, and the repo row, as these dispatch lines (the agent files define them; these are copied):

  <!-- dispatch-lines: groomer -->
  ```
  JOB: <slug>
  KIND: groom | audit
  SCOPE: <one line>
  OUTPUT: <absolute path of the report>
  FEEDS: none | <run slug> <absolute objective path>
  REPO: <row>
  ```

  `FEEDS` is `none` unless the job feeds a run, then that run's slug and the absolute path of its
  objective. An audit job always carries `FEEDS: none`.

  <!-- dispatch-lines: designer -->
  ```
  JOB: <slug>
  SCOPE: <one line>
  OUTPUT: <absolute directory>
  REPO: <row>
  ```

  Wait (operation 3) with one deadline per job. When the return arrives
  save it under the return directory (so a fresh coordinator can read a designer's DECISION),
  then run `stu-fleet board judged <program path> --job <slug> --return <file>`. Exit 1: show the
  `BLOCKED` lines to the owner and leave the job. When the deadline fires, check the tree
  (operation 4); alive: re-arm; idle: stop it (operation 5), then
  `stu-fleet board idle <program path> --job <slug>`. Seat agents are never relaunched on their
  own. A usage-limit return pauses all judgment work: tell the owner once, as `next` prints it.
  Only the job that returned the limit is marked; `next` names it (`owner job <slug> — usage limit;
  requeue this job ...`) and the other queued jobs say `groom, audit and design paused`. When the owner says the limit is
  lifted, run `stu-fleet board requeue <program path> --job <slug>` for that one marked job: it
  lifts the pause for all, and no other job needs a requeue. A designer READY whose OUTPUT is not
  an existing directory is refused at `judged` (the job stays live). A job stuck in `verdict` can
  be sent back with `board requeue --job` (its output is kept). Several `judge` lines in one message are dispatched together.
- `owner job <slug> — <reason>`: a judgment job that waits on the owner (a split to add as
  Judgment work lines, a BLOCKED seat, a spent limit, the usage-limit pause). `report` lists it
  as an ask. After they fix the scope, run
  `stu-fleet board requeue <program path> --job <slug>`.
- `verdict job <slug> — <output>`: a designer round waits on the owner. `report` already lists it
  as `Design choice: <slug>`; never add a second ask. Attach its DECISION and options (from the
  saved return, artifacts by path) to that ask with
  `stu-fleet ask add <program path> --key verdict:<slug> --file <text file>` (no `--title`). Their
  answer goes through
  `stu-fleet board verdict <program path> --job <slug> --line "<answer verbatim>"`, with `--done`
  when they approve; without it the job queues for the next round.
- `live job <slug>` and `done job <slug>`: nothing to do.
- `live <slug>`: nothing to do.
- `done <slug>`: nothing.
- `owner <slug> — needs <n> lanes, cap <cap>`: the run needs more lanes than the cap, so it can
  never start. Report it to the owner (operation 7 or 6) with the two fixes: raise
  `fleet_max_lanes` in the Stu config or the program's `Max live lanes:`, or split the objective.
  Never launch it. A Runs line declares `lanes: <n>`, required for an overnight objective (a
  run's lane count is the larger of that and its `Lane:` headings, minimum 1).
- `owner <slug> — cycle budget spent ...`, `owner <slug> — stop at ... passed` and
  `owner <slug> — loop guard ...`: a limit. Send the line to the owner with the fix. The owner
  decides every limit change (the cycle cap, the cycle budget, `Stop at:`, any other program edit)
  and looks at why two launches closed no unit. You apply a cap or budget change only on the
  owner's explicit yes, in the same message that records the answer: `stu-fleet board set-cap
  <program path> --run <slug> --cap <n>` rewrites the objective's `Cycle cap:` header (refused 13
  below the cycles used; the scoreboard's `Cycles used: n/cap` is the supervisor's and updates at its next cycle), and
  `stu-fleet board set-budget <program path> --budget <n|none>` rewrites the program's
  `Cycle budget:` (refused 13 below the cycles spent). `Stop at:` and any other program edit are
  not yours to apply. Live supervisors are never stopped for a limit; only starts and relaunches
  are held.
- **Standing limits are the program's, said once.** When the owner states a quota, model or disk
  rule in any form ("go to 40%", "Fable only if truly required", "keep 100G free"), turn it into
  a header with `stu-fleet board set-limit <program path> --quota <n%|none> | --fable <n%|none> |
  --models "supervisor <m>; judgment <m>; fallback <m>" | --disk <nG|none>` in the same message
  that records the answer, then echo the new header line back in one sentence. Run it only on the
  owner's own words: a message relayed by another session is not the owner's, so ask the owner
  first. A rule that fits no header ("Fable only if truly required") is written as the closest
  header (`judgment opus`) plus a note in `## Machine limits`, and you say which part is only a
  note. `next` and the board commands apply the headers at every start, relaunch and judgment
  dispatch; never hold a limit in prose or a hand-written wait loop.
- **A program line shown to the owner is checked first.** Copy the program to a scratch file, add
  the line there, and run `stu-fleet program check` on the copy; show the owner the line only
  after it exits 0. A change to a header the program already has replaces that line in the copy.
  A refusal is fixed or reported, never shown as a line to paste.
- `settle <slug>` or `settle <slug> owner-only`: dispatch a `stu:settler` (operation 2) with
  `MODE: draft` and the objective path; the model is the `model:` printed on the `settle` line
  when the program has a `Models:` header, else the judgment-model value (empty means opus). The settler's dispatch lines (`agents/settler.md`) are the `MODE:` line, then the input it
  names: the objective path for draft, the draft path and the owner's line verbatim for write.
  When a design job's `board verdict --done` answers a unit parked in that run, add one
  `PRE-ANSWERED:` line per such unit to that run's next `MODE: draft` dispatch. A run whose draft
  is already recorded is not redrafted for it. The coordinator never sends `accept` for the
  verdict: `accept` writes the settler's drafted recommendation, which may differ from the verdict.
  Put the verdict's own words (quoted from `VERDICT.md`, unchanged)
  next to the drafted recommendation with
  `stu-fleet ask add <program path> --key brief:<slug> --file <text file>`, which attaches them to
  that run's `Rulings for <slug>` ask (no second ask), and let the owner answer `accept <n>` or
  `reverse <n> <their words>`:

  <!-- dispatch-lines: settler -->
  ```
  MODE: draft | write
  PRE-ANSWERED: <unit id> <absolute VERDICT.md path>
  ```

  Several in one message when several runs are in `settle`. A settler dispatch is never
  counted as a judgment job. Save its return under the return directory's `settle/`, then run
  `stu-fleet board draft <program path> --run <slug> --return <file>`. A `BLOCKED` settler
  return, a refusal, or a `board draft` refusal is an ask (`ask add` first) carrying the line
  `/stu:settle <objective path>`, and the run is left alone. `owner-only` changes nothing in
  draft mode (every item is drafted for the owner already); it matters only to the later
  auto-narrow mode.
- `brief <slug>`: once every settler you dispatched has returned and been recorded or handed
  to the owner, run `stu-fleet report <program path>`: it carries each drafted brief as one ask,
  exactly as `stu-fleet brief <program path>` prints it (`report --hold-briefs` keeps a brief back
  while a settler is still out). Send it as in "Telling the owner" (operation 6). A `settle` line you already handed to the owner does not hold the brief back and is
  not re-dispatched. The report shows each brief once: `next` keeps printing `brief <slug>` until the
  answer is applied, and that is not a cue to resend. A `pending` or `unanswered` run is re-shown
  only in the next brief you send for a new answer. Other runs keep moving while it is open.
- **The owner's answer.** Run `stu-fleet answer <program path> --line "<reply verbatim>"`. Exit 1:
  show its `BLOCKED` lines and ask again. For each line
  `answer <slug> | draft: <path> | line: <text>`, dispatch a `stu:settler` with `MODE: write`
  (the model is the `model:` on that `answer` line, read fresh at answer time, else as for draft),
  the draft path, the text verbatim and, when the line has one, its `fine accepts: <n>, ...` field
  as printed (a `fine` accepts every item the answer does not otherwise name; the script lists
  them so no settler has to work it out); save its return under the return directory's `settle/`; run
  `stu-fleet board settled <program path> --run <slug> --return <file>`. Exit 1 (the written
  return is malformed, or its DRAFT differs from the recorded draft): show the `BLOCKED` lines to
  the owner and leave the run; do not re-dispatch the settler more than once for it. Otherwise its
  last line is
  `requeued <slug>` (the run is queued, and `next` starts it),
  `done <slug>` (every unit is finished and only decisions needed the owner's look, so the run is
  done and is not relaunched) or
  `pending <slug>: <ids>` (the run stays in the brief). An `unanswered <slug>` line from
  `answer` also stays in the brief.
- **Telling the owner.** You say nothing to the owner that `stu-fleet report <program path>` did
  not print. Run it after you act on each `next` pass, after a supervisor return is recorded,
  and after an owner answer is applied. `report: nothing` means say nothing. Otherwise send its
  text as printed (not its `batch:` and `push:` lines; a `push: yes` line also means a one-way
  notify, operation 7), then run `stu-fleet report <program path> --sent <id>` with the id on its
  `batch:` line. An id the script does not recognise is refused (13): run `report` again. Never
  retell a landing or a limit yourself, and never send a brief, a refusal or a question outside
  the report. The text lists what landed, what limits were hit (including the hourly sweep's findings: stuck PRs, a growing ledger inbox, worktrees kept, a cleanup that keeps failing, epics it closed, unfiled issues; you take no action on them and run no sweep step), and `Open for you`: one numbered
  list of every open ask, numbers permanent (`Q3` stays `Q3`), the first ask in full and the rest
  by title. `brief <slug>` and `stu-fleet brief` still print a run's rulings; the report carries
  that brief as one ask, and its items (`1`, `2`) are that run's own numbers.
- **`ask add` first.** When something needs the owner and the board does not already list it (a
  refusal or exit 1 or 13 from a `stu-fleet` command, a `BLOCKED` settler or `board draft` or
  `board settled` return, a reply you cannot map to one question, a question you must put), run
  `stu-fleet ask add <program path> --key <key> --title "<one line>" --file <text file>` before
  any other step, with the text in a file under the return directory. When the board already
  lists it (a drafted brief, a design verdict), attach the text instead:
  `--key brief:<slug>` or `--key verdict:<slug>`, no `--title`; the ask keeps its number. Run `stu-fleet ask close
  <program path> --id Q<n>` when that ask is answered. A reply that says `accept`, `reverse` or
  `talk about` with `Q<n>` is BLOCKED by `answer`: ask which run's item they mean. End each
  reply to the owner with `stu-fleet report <program path> --open`'s list.
- `talk about <n>`: discuss that item with the owner in this session, one question per message,
  as the settle skill's step 4 does (the worked example, the options, your recommendation first).
  The original answer line (the one containing `talk about <n>`) first goes through `answer` and a
  write dispatch like any other; the item comes back unanswered (`pending`), and then you discuss
  it. The discussion ends in a follow-up answer for that run, `<slug>: accept <n>` or
  `<slug>: reverse <n> <their words>`, which also goes through `answer` and a write dispatch.
- **Owner words, verbatim and one-to-one.** The owner's words go to `answer`, `board verdict` and
  every dispatch unchanged. A letter choice maps mechanically to that option's own text as written
  in the brief, with nothing added. `answer` starts a run's answer at each newline and at each `;` followed by a
  run's own `<slug>:` (a `;` inside prose stays in it), and reads
  `accept|reverse|talk about <number>` anywhere: pass the reply as it is, and when the words
  hold one of those keywords followed by a number, send it back for the owner to reword; never
  paraphrase it. An answer applies only to the question it answers; when a reply could cover more
  than one question, ask which. A `fine` accepts every item of that run's brief the answer does not
  otherwise name, flagged items included: if the owner said it about one item, ask for
  `accept <n>` and send that.
- A `board settled` refusal (13) for an `add`: give the owner the printed line, which names
  `/stu:settle <objective path>`. After the owner says that settle is done, run
  `stu-fleet board requeue <program path> --run <slug>`.
- Any other `board settled` exit 13 (an unknown unpark or drop id, no scoreboard or Run state, a
  `running` objective): give the owner the printed line and leave the run in `settle`. Never
  requeue it on your own.
- You never write the objective or the scoreboard, and you never perform a `SCOREBOARD-TODO`
  yourself: `board settled` does. (A run skill in coordinated mode writes its objective once,
  before the program exists; after that it is the coordinator and this rule applies.)
- `owner <slug> — <stop>` from the board: a stop that goes straight to the owner (conditions 4,
  7, 8, 9 and 11 of the run skill, or a wait on a merge, tag or approval). Send it to the owner
  as it is. Never relaunch it and never settle around it.
  The exception is `owner <slug> — check: ...`: that run has not started, and `board requeue` and
  `board launch` refuse it (13). It leaves only by the owner's word, through
  `stu-fleet board checked <program path> --run <slug> --owner go|drop --line <their words>`.
- `relaunch <slug> — <stop>`: an instruction. Run
  `stu-fleet board relaunch <program path> --run <slug>`; it re-checks the limits under its lock,
  writes `Run state: fleet-relaunch <date>` into the objective (you never write the objective),
  prints the fresh cap and the budget it runs under (`cap: this launch starts at 0/<cap>; the fleet cycle budget <used>/<limit> bounds it`, or `...; no fleet cycle budget is set (<used> used)` when there is none), goes
  live and prints the nonce as its last line. A condition-10 stop needs nothing from the owner while the
  budget allows the relaunch; never ask the owner to raise the cap for it. Then launch a supervisor with that nonce,
  exactly as for `start`, with its own deadline. A refusal (13) goes to the owner as printed.
- `next` prints no `notice:` lines. A limit passed 80% or 100%, Stop at passed, the Fable cap,
  a failed quota reading, a quota or disk hold and the merge hold reach the owner through
  `report`, once each (a hold again after it clears and returns).
- `budget: ...`, `judgment-jobs: ...` and, when a program sets them, `quota: ...`, `fable: ...` and
  `disk: ...`: for you; the owner sees them only when they ask for `spend` or `board show`.
- `lock: held by <pr> — <reason>; not released`: the merge lock holder could not be checked on
  the forge. The lock stays held and gates handle it; nothing to say.
- `hold: set — <reason>`: the merge hold is set. Gates refuse on their own; `report` says it once.
- `lanes: <live>/<cap>`: the lane use. The cap counts lanes, not supervisors.

**A notification that carries no supervisor return block is interim:** no action and no reply
text at all. A supervisor return is the block that ends with `STU-RUN:` through `NEXT:`
(`skills/run/handoff-format.md`, section 4). The supervisor has already written it to
`<run-dir>/supervisor-return.txt`. When one arrives, archive that file with
`mkdir -p <return directory> && cp <run-dir>/supervisor-return.txt <return directory>/supervisor-return.txt`,
then, only if that succeeded, run
`stu-fleet board record <program path> --run <slug> --return <return directory>/supervisor-return.txt`.
Never retype a return or settler block (no heredoc, no echo of one): copy the file. A refusal
(exit 1 or 13) is an ask: put it in with `ask add` first (below), and do not edit the board to
get past it. Then run `next`, which now shows the board state `record` set, act on it, and run
`report`. If `record` or `idle` prints `actuals: unavailable — <reason>`, it is never a stop and
the record still succeeded; say nothing.

`requeue` (`stu-fleet board requeue`) is for a settle the owner did by hand with `/stu:settle`,
and only after they say it is done, never before and never on your own judgment. A settle done
through `answer` and `board settled` requeues itself.

## 3. What you read, and what you do not

You read board lines, supervisor return blocks, settler returns, and `next`, `report`, `ask`,
`spend`, `actuals`, `brief` and `answer` output, and a design job's `VERDICT.md` when you quote it to the owner. Not
diffs, logs, handoffs, reports or the settler's draft files. A fact you need that is not on those
goes to a `stu:verifier` (operation 2), which returns HOLDS, STALE, WRONG or VACUOUS with evidence. You never run a cycle, groom a
brief, review a diff, merge, or write an objective, scoreboard or the main checkout. The board is
written only by `stu-fleet`.

## 4. Context and handoff

Measure your own context; do not estimate it. After every `board record`, every `board idle`
and every report you confirm with `--sent`, run `stu-ctx --soft 120000` and read the band in brackets on its first line
(`context: <n> tokens  [<band>]`):

- `OK`: carry on.
- `SOFT EXCEEDED - finish this unit, then hand off`: make sure the handoff (below) is current.
  Carry on.
- `HARD EXCEEDED - hand off now, mid-unit if necessary`, or exit 2 (the read failed, which counts
  as the hard ceiling): make the handoff current, then ask the owner in one line to run
  `/compact`, and carry on working. Ask once; ask again only after another 100k tokens without a
  compaction. Never stop the loop, end a turn on the ask, or hand the owner a command to start a
  new session. After the compaction, reread the handoff and continue at "Startup", then `next`.

A fresh coordinator session started from the handoff works too, for an owner who asks for one.
The board is the resume state. The handoff is always written to
`RUN_HOME/runs/<program name>/coordinator-handoff.md`, overwritten whole each time, so another
session can find it from the program alone. Rewrite it in the same message as every `stu-fleet board`
command that changes a run's state (launch, relaunch, record, idle, settled, requeue), so a
compaction or a dead session loses nothing. On resume the board wins: only a run the board shows
`live` has a live supervisor, and a handoff entry for any other run is stale and ignored. It names the program path, the supervisors still live
(slug, agent id, nonce and session id each), and never stops one. Items you were carrying
survive the handoff too ("When no run is live"). The next coordinator starts at "Startup", then `next`;
for each live supervisor it re-arms one deadline (operation 3) and checks it is still alive
(operation 4). An inherited supervisor sends no completion notice to this session, so when its
tree reads finished (`stu-tree --root <agent id>` searches every session, so it finds one
launched from a previous coordinator's session; exit 1 means finished; when the handoff lacks
its agent id, `stu-tree --nonce <the board's nonce>` finds it the same way), read
`<run-dir>/supervisor-return.txt` and record it as in section 2.

**When no run is live,** work through the handoff's carried items in order. Dispatch any item
already decided without asking the owner again. An item marked "raise at that run's settle"
whose run ends without a settle goes to the owner in your next message.

## 5. Judgment jobs

A groom, audit or design dispatch happens only from a `judge <slug>` line, after
`stu-fleet board judgment <program path> --job <slug>` succeeds (section 2); a refusal means do
not dispatch, and show it to the owner as printed. Settler
drafts and verifier or scout dispatches are never counted.

## 6. Not built yet

Stated here so nothing assumes it:

- The groomer (`stu:groomer`) and the designer (`stu:designer`) are built; the board, `next` and the
  return checks schedule them. No seat among the judgment seats is left unbuilt.
- Auto-narrow settle mode (a program that asks for it behaves as draft mode).
- Codex: there is no Codex binding for this skill; `codex/runtime.md` says `fleet: not bound yet`.

## Runtime binding

This is the only section that names a Claude tool or agent-invocation detail. A runtime that is
not Claude Code writes its own seven lines in `codex/runtime.md`.

1. **Launch a supervisor:** a background `Agent` call with `subagent_type: "stu:supervisor"`,
   `run_in_background: true`, and a prompt of the `STU-SUPERVISED: <nonce>` line plus the
   objective path, and the `model` that `next` printed on the `start` or `relaunch` line (none when
   the program has no `Models:` header: the supervisor then inherits the launcher's model).
2. **Dispatch a seat:** an `Agent` call with the seat's `stu:` type (`stu:verifier`,
   `stu:settler`, `stu:scout`, `stu:groomer`, `stu:designer`)
   and its `model`. When the program has a `Models:` header, the groomer's and designer's model is
   the `model:` on its `judge` line, and the settler's is the one on its `settle` line (draft) or
   `answer` line (write); else the value of
   `stu-env section judgment-model` (empty means `opus`). Verifier and scout use the models the run
   skill's routing table gives them. A seat sent on a model other than its table row (a `Models:`
   value, an owner's words) opens its prompt with `OWNER: <the words or the program line>` or
   `DEEP-PASS: <the large context read>` (run skill, "Routing"); a missing line is recorded by the
   seat hook, and refused only for an orchestrator resume on groomed briefs (run skill, "Routing"). The fleet board does not carry the seat count: each run's morning
   line does.
3. **Wait:** the completion notification of the background `Agent` call, plus one background
   `Bash` command per supervisor (`stu-deadline --seconds 5400 --label <supervisor>` with `run_in_background` and
   `timeout: 5500000`),
   the same arming as the run skill's "Liveness" (timer arming and `TaskStop` on return only).
   Keep its task id, and `TaskStop` it when the return is accepted. When it fires, take
   operation 4 and apply the supervisor rule in "The loop": re-arm with no bound while the tree is
   alive, stop it (operation 5) and run `board idle`, as in "The loop". The run skill's repair, restart and 6-hour bound do not
   apply to supervisors.
   A fire line reporting `late` over 600 s means the machine likely slept. Never a stop, and
   nothing to say.
4. **List descendants:** `stu-tree --root <supervisor agent id>` (exit 0 means something in the
   tree is live). `ListAgents` is not available inside a subagent and is not used.
5. **Stop a supervisor:** `TaskStop` with its agent id. Never use `SendMessage` on a supervisor.
6. **Owner brief and answer:** a message to the owner and their reply in the same session.
7. **One-way notify:** `PushNotification` if it is available, otherwise an ordinary message.
