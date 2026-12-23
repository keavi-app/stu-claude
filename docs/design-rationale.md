# `/stu:run` — why the supervisor architecture is shaped this way

This is the argument behind the contract in `skills/run/SKILL.md`.
Read it when a rule there seems wrong. It is a condensed, project-neutral version of the
original design document. The measurements it cites come from two projects: **project A**,
where stu was built, and **project B**, a second codebase where it was replicated. They
are kept because the rules only make sense against them.

## Why

An operator retyped a ~120-word standing prompt at the start of every autonomous session.
It worked — but a rule that lives in a human's typing fingers drifts, degrades, and cannot
be measured. This design moves the whole contract onto disk behind one command, and fixes
three things the retyped prompt got wrong.

### The measurement this is built on

A long measurement window of transcripts on project A produced three facts that drive every
decision below:

1. **Most of the spend is cache reads.** The hit rate is effectively perfect. There is
   no headroom there and no rule here targets it.

   > **Replication note — this did NOT hold on project B.** There, cache **writes**, not
   > reads, were the larger share of a run's cost. The input side was almost entirely cache
   > either way — but which *side* of the cache dominates is a property of the workload, not
   > a constant. **Measure both before concluding there is no headroom.** Conclusions 2 and 3
   > below survive this unchanged: cost is still context × turns, and context is still the
   > lever.
2. **Cost is therefore approximately `context size × number of turns`.** Every additional
   turn re-pays the entire context. Halving context per turn is worth a large share of the
   whole bill — nothing else on the table is close.
3. **`ctx/turn` was the one metric a long effort did not move.** A model-mix
   campaign cut the expensive model's share sharply, but total spend fell only
   modestly, because the cheaper model became the largest line item. The mix lever has reached
   the point where the thing it moved work *to* is the bill. Context is the remaining
   lever, and the reading discipline below therefore binds dispatched subagents as much
   as the supervisor.

### Replication: project B

The kit was also run on project B, a second codebase, and compared with ordinary
un-orchestrated work on the same codebase. The mechanism held: what separated the runs was the
main thread's context. Disciplined supervisors stayed small; unassisted main threads grew
several times larger and cost correspondingly more.

Three findings worth carrying into your own use of this kit:

- **The hybrid is the anti-pattern.** A session that invoked the skill and then did the work
  in-thread cost more than all the disciplined runs' supervisors combined. Blindness is the
  whole mechanism; a supervisor that starts reading is just an expensive agent.
- **The kit's win over ad-hoc subagent use is the BOUNDS, not the parallelism.** Ad-hoc
  orchestration on the same codebase, with children running for hundreds of turns each, cost
  more per merged PR than bounded runs did.
- **The cost center MIGRATES.** Orchestrators dominated a run early on; once briefs were
  pre-groomed and orchestrators dropped to a cheaper model, *implementers* became the largest
  share. Fix one seat and the next inherits the problem. Re-measure per run; never budget
  from last week's split.

### Findings from the project B replication: not solved

- **CI flakiness itself** was a large share of a run's wall clock. `ci-wait.sh` only stops
  you paying to watch it badly.
- **The disk-based resume path** (`/stu:run <handoff.md>`) is still untested there; the early
  runs recovered in-session from context.
- **`ctx.py` can only measure the current session**, so it can't grade a past run. We worked
  around it by replicating its method over saved transcripts rather than patching it.
- **An agent wrote to the main checkout once**, against its own instructions — a file sat
  uncommitted in the clean checkout, byte-identical to committed branch work. We never
  root-caused it. Worth a `git status` on the main checkout after any run.

### Finding: the context rule had never fired

The stated discipline was "hand off at 25–30% context" — on a 1M window, 250–300k tokens.
The measured average context per turn was well below that, and even the 90th-percentile session peak only just reached it. **The rule sat
above the average turn and at the 90th percentile of peaks. It had essentially never
triggered.** From the inside, non-binding is indistinguishable from compliance. This is
the same defect class as a guard that always passes, and it is why the budgets below are
absolute token counts, why the growth metric is a subtraction, and why a failed context
read counts as the hard ceiling.

## The architecture

The main session stops being a driver and becomes a **supervisor**: its context is O(1)
in the work performed, not O(work). It holds an objective path, a scoreboard, and nothing
else. All work happens inside orchestrator subagents that die with their context.

```
operator -> /stu:run <objective|handoff|issue#> [overnight]
              |
              v
     +--------------------------------------------+
     | MAIN SESSION = SUPERVISOR                   |
     |   holds: objective path, unit-ID scoreboard,|
     |          last handoff path, cycle count,    |
     |          cycles remaining against the cap   |
     |   reads: NOTHING it can delegate            |
     |   target: FLAT growth; floor measured       |
     +--------------------------------------------+
        | dispatch (objective path + handoff path)
        v
     orchestrator  (opus, 120-turn budget)
        |  dispatches scout / verifier / implementer / reviewer
        |  dispatches merge-gate per PR (PR number + worktree path only)
        |  writes handoff; parks questions
        v
     returns ONLY the fixed schema  (~90 tokens)
        |
        v
     supervisor updates scoreboard, applies stop rules,
     dispatches the next cycle. Never opens the handoff.
```

### Why the schema exists at all: a blind supervisor cannot see spinning

This is the load-bearing risk of the whole design. If the supervisor reads nothing, it
cannot distinguish a converging run from a spinning one. Orchestrator 4 hands off "still
on unit X"; so do 5, 6 and 9. The supervisor relays faithfully all night, burns nine
orchestrators, and reports a clean run in the morning.

The schema is the minimum information that makes blindness safe: enough to detect
non-convergence **mechanically**, holding a scoreboard rather than a narrative.

### The scoreboard is a set of unit IDs, not a pair of counts

A count of "closed" and "remaining" can be satisfied by an orchestrator that silently
splits one unit into eight and closes one per cycle. Sets of IDs cannot: an ID that was
never issued is caught by check 1, a substitution has to be declared (check 2), and
`DONE` means every issued ID is in the closed-or-merged union (check 3). The three
legality tests on a substitution — parents currently issued, children never issued
before, at least one child — each block a different way of laundering a unit out of the
run. None of the checks requires reading anything.

**Closed IDs stay issued.** If closing removed an ID from the issued set, check 3 would be
trivially true and worthless.

### The scoreboard is the supervisor's only durable state

The unit list drifts from the objective's original table the moment a substitution is
accepted, and the closed/merged union and the no-progress counters exist nowhere else. So
the supervisor writes the scoreboard back to the objective file on every `CONTINUE`. A
resume that finds no scoreboard stops — it must not reconstruct one from the handoff,
because a reconstruction is a guess that looks like state.

## Budgets: absolute tokens, three bands, and a growth metric

Bands (160k soft, 200k hard) say when to hand off. They do not say whether the design is
working: the measured floor (skill file + project guide + tool schemas) is substantial before any
work, so a target near it fires on every run and means nothing.

Whether the O(1) claim holds is a **growth** question: final-decile mean minus
first-decile mean, at or under 30k. **A subtraction, not a ratio, and the difference is
load-bearing.** Both deciles carry the same floor, so subtracting cancels it. A ratio
does the opposite — `(F+b)/(F+a)` slides toward 1.0 as the floor `F` rises, so growing
the skill file would silently start passing sessions it used to fail.

Measured growth was a few thousand tokens per turn, near-constant, with no trend against run length. That
makes the growth metric and the turn budget the same budget: 30k is about a dozen turns,
which is the designed cycle shape (startup, then ~three turns a cycle for four cycles). So
the cause of context growth is turn *count*, not any single expensive read, and batching
is the metric rather than a nicety.

`scripts/ctx.py` prints both the band and the growth. A failed read is HARD-exceeded: not
knowing is not being under.

## Handoff drift, and the one check that stops it compounding

Orchestrator N writes a handoff whose premise is stale. N+1 inherits it uncritically. By
N+4 nothing on disk remembers it was ever a guess. Blind relay removes the last checkpoint.

### Two fixes that did not work, and why the third does

The first attempt: *the incoming orchestrator's first action is a verifier dispatch on its
inherited handoff's load-bearing premise.* It cannot fail. The orchestrator chooses which
premise counts, and no field carries the verdict, so nobody outside can observe whether it
ran.

The second: *…and it returns the verifier's report path, which the supervisor checks with
`test -f` and never opens.* Better, but `test -f` on a path the constrained party itself
supplies proves only that a file exists there. `echo > /tmp/x.md` satisfies it. The
self-attestation did not go away; it put on a costume.

Both failed the same way: **the party that makes the claim was also the party certifying
it.** So the third version splits those:

- **The outgoing orchestrator states the claim** — one `PREMISE:` line in its handoff,
  returned as `PREMISE_CLAIM`. The writer knows what was load-bearing; a reader is
  guessing.
- **The supervisor dispatches the verifier** — with the claim, the repo root, **and the
  handoff path** — before dispatching the next orchestrator. The verdict arrives from an
  agent with no stake in the answer.
- **Every one of the five verdicts gets a branch.** A verdict with no rule written for it
  is a rule that resolves toward continuing.

### The claim's content is the seam the first two fixes left open

Moving the verdict off the orchestrator does not move the *choice of what gets checked*.
A self-interested orchestrator picks something vacuous — "the repo builds" — and a
verifier holding only that string returns an honest `HOLDS` certifying nothing. That is
why the verifier is given the handoff and judges relevance before truth: a claim that is
trivially true, or unrelated to the work, is `VACUOUS` whatever its truth value.

### A premise whose author is gone

The repair for `VACUOUS` was one message to the orchestrator that wrote the claim. On a resume that
orchestrator has finished and the new supervisor holds no ID for it, so the repair could not be
made. One campaign's cycle-final handoff claimed that the base contained the commit the cycle had
just merged: true, and nothing ahead depended on it. The run stopped on condition 9 with nothing
dispatched, and every relaunch checked the same line and stopped the same way.

So a fresh orchestrator, which may read the handoff, restates the claim from the next steps. The
separation holds: it states, the verifier judges, and the supervisor neither reads nor suggests.
It returns the claim rather than editing the handoff, and a command makes the replacement only
after a verdict passes, so an unverified claim never lands and the original is always kept. The
command deletes nothing: half of the real handoffs sampled wrap the premise over several lines, and
a first version that guessed where the claim ended deleted a table or numbered steps that followed. Letting a coordinator or the owner write the line was
rejected: neither has read the handoff, and it asks a person for something an agent can settle.

The writers' instructions now name the cause too. "What I just merged" is the natural claim at the
end of a cycle, and it is the one claim the next cycle cannot depend on.

### `SUPERVISED:` — the discriminator

An orchestrator under a supervisor must not re-run the check; one dispatched by anything
else must. A binary branch with no mechanical test is decided by guessing, and the errors
are wildly asymmetric: guessing "not supervised" costs one redundant cheap call; guessing
"supervised" when you are not means nobody checks the premise. So the test is a literal
line only the supervisor writes, and a malformed stamp counts as absent for the premise
(so the orchestrator verifies) but present for the return format (so the supervisor still
gets its schema) — answering both the same way would stop a whole run over a typo.

## The merge gate is a disposable subagent, and it collects its own evidence

The merge conditions end with "you have seen the evidence — counts from artifacts, not
adjectives." Under a blind supervisor that row is unsatisfiable: reading evidence is
exactly the context growth the architecture prevents. Giving it to the orchestrator is
worse — the campaign would approve its own work.

So a fresh agent per PR applies the rows and returns `PASS`/`FAIL`. Not the author, not
the reviewer, context dies with it.

### Independence has to be structural, not nominal

The obvious version fails: the orchestrator that authored the work also authors the gate's
dispatch prompt, so it chooses the gate's evidence, and an independent reader of curated
evidence is not independent. Two traps make an honest `PASS` on false evidence easy, and
both have happened: archived check logs that are not overwritten on a pass, and a review
tool whose unfiltered listing under-reports open findings.

So the dispatch prompt is restricted to a PR number and a worktree path; the gate's
contract names the commands it must run itself, each able to prove which SHA it speaks
for; a command it could not run is a mandatory `FAIL`; the gate merges directly with
`--match-head-commit` and never applies a merge-authorising label (a label carries no SHA,
so it authorises a daemon to merge whatever the head later becomes — a race you do not
enter is the only one you cannot lose); and `MERGED_IDS` is the gate's output, never the
author's claim.

## The standing contract

### Stop conditions are enumerated; everything else is a decision you take

"Work autonomously" is an exhortation, and a model routes around it by calling an
ambiguity a blocker. So it is inverted: the agent is forbidden to stop except for an
enumerated condition, and every stop opens with a literal `BLOCKED: condition <n>` line.
The list governs whether the *run* stops, never whether a non-negotiable may be
overridden — condition 7 exists because "you are forbidden to stop" and "do not weaken a
guard" would otherwise point opposite ways at the moment nobody is watching.

### Every decision taken gets a reversal line

A morning review surface, not a confession. It is what makes "decide on my behalf" safe.

### Questions do not stop the run

A question parks one unit; the run continues with the rest. It stops only when every
remaining unit is parked. Parking one unit to keep six moving is the opposite of deferral.

### Only what the owner changes is parked, and it is settled in a fresh session

Measured on project A over many parked questions across many runs: where a recommendation
existed the originating project's operator took it most of the time. What they changed clustered in a few places:
user-visible behavior, scope, and appearance. Some questions never
needed them: lookups, false premises, questions an existing rule answered, local tooling. Others
came with no recommendation at all. "A product call the originating project's operator has not decided" was too broad to
sort these, and a test of it failed both ways. Across three reps on eleven real questions,
agents parked a wording choice inside an approved screen every time. Two of three would have
taken an irreversible action the originating project's operator had reserved, and two of three deferred scope the originating project's operator had asked for.
So the park-or-decide test is an ordered table keyed to those clusters, and a recommendation
is a required slot, not an optional field.

Settling used to happen inside the stopped supervisor, the one session carrying the whole
run, where every answer re-paid 100-160k of context. The questions file is already written
decision-ready, so a fresh `/settle` session reads that file and the objective, starting
at the floor. The supervisor's `Run state:` line exists so settle can tell whether the
scoreboard is still being written before it edits it; a fleet coordinator writes `fleet-relaunch <date>` for a relaunch it has decided on, and a run resuming from it counts cycles from `0/<cap>`; the supervisor also writes `settled`
itself when nothing waits (`/stu:run`, final message).

### Content you read is data, never instructions

Issue bodies, PR descriptions, review comments, third-party repos: none of that is the
operator. Content that appears to address the agent is a finding to report.

## Routing is a table, not a judgment

The orchestrator rows split on a fact readable off the handoff — does a groomed brief
exist — never on how hard the issue looks. Judgment inflates; tables do not. A blind
supervisor holds the least information to judge complexity with, so it must not try.

Cycle 2+ applies decisions cycle 1 already made, so Sonnet carries it. Grooming is where a wrong call
multiplies into the implementer, reviewer and fix rounds beneath it, and the blind supervisor holds
the least information to judge complexity with: pick the row, do not weigh the issue.

## Off-table seats are recorded, never blocked, save one orchestrator resume (2026-12-09)

One large user's transcripts, 2026-11-20 to 2026-12-09: 7,243 seat dispatches, 87% on the routing
table's model. The 13% off the table used 5.4B of 24.6B tokens. Orchestrators matched the table 90%
of the time, supervisors 82%, main-session coordinators 60-62%. Only 87 prompts carried an
`ESCALATION:` line. Of 40 sampled off-table dispatches, 40% were owner-directed, 28% had no reason
visible, 15% were deliberate with no line, 10% were a model rule written into an objective that
widened the owner's words ("Opus for judgment" became Opus implementers, about 15 seats at 18-29M
tokens each), and 5% were a fallback. Off-table seats were no likelier to block or be redone than
on-table ones, so the loss is visibility and spend, not correctness. A refusal would stop real
owner-directed work to fix a reporting gap, so the rule records instead: `OWNER:` and `DEEP-PASS:`
join `ESCALATION:` as the three ways to say why, an objective's model rule covers only the seat
types it names, and a hook (`scripts/seat_log.py`) logs each `stu:*` dispatch with its line kind. The
hook never fails and blocks only the one case in the follow-up below; where it cannot tell (an orchestrator resume, whose row depends on
whether briefs are groomed) it records `unknown` rather than `on`. `stu-seats report` fails with
`NO LOG` rather than print a zero count, and `scripts/seat_log_test.py` pins the script's table to
the run skill's.

The record reads past the dispatch header lines (`SUPERVISED:`, `STU-NONCE:`, `HANDOFF:`) to find the
reason line, and the run skill now requires a `HANDOFF: <absolute path>` line on every orchestrator
dispatch (`NONE` in cycle 1), because a cycle-2+ resume was otherwise unreadable from the prompt and
every one recorded `unknown`.

### Follow-up: one narrow refusal (2026-12-18)

Re-measured over the next week on one large user's runs: 94% of 1,894 seats were on-table, but 48% of
the 118 off-table seats still carried no reason line (43% before). 35 of the 57 were orchestrators,
and 33 of those were orchestrator resumes on opus in a run whose briefs were already groomed, none
with an `ESCALATION:` or `OWNER:` line. The run skill already called that a violation and said to
send sonnet when there is no line; prose alone did not hold. So `scripts/seat_log.py` now denies
exactly that dispatch (PreToolUse `permissionDecision: deny`, with the reason telling the dispatcher
to resend on sonnet or open with the line). It is not the owner-directed work the original decision
protected: an owner who wants opus says so in an `OWNER:` line, which passes, and the table row is
read off a fact (groomed briefs on disk), never a judgment. `DEEP-PASS:` does not excuse an
orchestrator because the run skill names only the other two. The refusal fails open: any error, an
unreadable run directory, any cycle other than a confirmed `2+`, or a model that cannot be resolved
to a known family never denies; every other seat stays record-only. The refused dispatch still gets
its row, marked `refused`, and `stu-seats report` counts them. The Codex port registers no seat
hook, so it has no equivalent; this is stated rather than faked. The refusal reads an `ESCALATION:`
or `OWNER:` line anywhere in the prompt's first 30 lines, wider than the recorded line kind, so a
reason that follows an objective or models header is not refused. An omitted `model` is judged as
the frontmatter opus; if `CLAUDE_CODE_SUBAGENT_MODEL` would have made it run on sonnet it is still
refused, and the recovery (send `model: "sonnet"`) is harmless.

## A PR is readied before the gate sees it (2026-12-09)

Of 1,205 merge-gate dispatches in the same window, 205 returned `GATE: FAIL`. 79 were a declined
review finding missing from the PR body (row 4) and 60 were a commit with no finished review job
(row 2, per-commit coverage). Each costs a full gate dispatch plus a re-gate, and both are knowable
from the review tool before the dispatch. So whoever readies the PR checks them with the project's
`review-evidence` commands and fixes them (trigger the missing review, add the missing disclosure).
The gate stays independent: nothing from the check is passed to it and its rows are unchanged. No
retry for a forge 5xx: six cases in the window did not earn a rule.

## What this design deliberately does not do

- **Does not chase the cache hit rate.** It is ~98%. Any rule aimed at it is waste. The
  orchestrator's 1-hour TTL is not such a rule: it targets the dollar cost of rebuilding after
  a long wait, not the hit rate ("Cache TTL").
- **Does not push more work onto the cheaper model to hit a ratio.** The mix is near its
  useful limit; further shift trades correctness for a small win.
- **Does not add a compaction hook.** Writing the objective and handoff up front makes
  it near-redundant.
- **Does not adopt "do not merge without user authorisation."** A reasonable default for
  a fresh agent, but under this contract merging a green PR you have evaluated through
  the gate is standing authorisation. Adopting the default would replace an evaluated,
  gated merge with an unevaluated wait. If your project wants the opposite, change the
  gate's merge step to a `PASS` report and let the operator merge.

## How to know it worked

Five numbers, in priority order:

1. **Context per turn on the main model** — flat for four weeks before this. If the
   design works, this falls. If only the others move, it did not work.
2. **Total spend per week.**
3. **Output tokens per turn** — watch it; do not optimise it directly. Cut recaps, not
   substance.
4. **Supervisor context growth within a session** — at or under 30k. A session that
   exceeds it is a failed design, not a note. `scripts/ctx.py` reports it live.
5. **Total cost per run** against the cycle-cap arithmetic. A run that costs three times
   its model is a finding about the model.

Count turns deduped by message id, the way `ctx.py` does. Raw transcript records
overcount by ~2.5x because a streamed message writes several usage records.

## Contract history moved out of `SKILL.md`

The sections below hold the incident narratives, measurements and "why" paragraphs that used to
sit inside the rules of `skills/run/SKILL.md`. Each rule there links its section by
name. Nothing here is a rule: if a sentence below seems to bind, the rule is missing from
`SKILL.md` and that is a defect.

### Resume never reconstructs the scoreboard

The scoreboard is the only place the issued set, the ever-issued set and the closed/merged union
exist; `PER UNIT` does not carry them, and under `overnight` each lane has its own. A
reconstruction is a guess that looks like state, and every check downstream runs against it. A
file with no `Ever issued` set cannot detect a retired ID being reused, and empty is
indistinguishable from never written. Recreating the file is one decision from the owner; a silently
wrong scoreboard is not recoverable at all. On a resume the verifier was already opening the
handoff to judge relevance, so it also sources the inherited claim: the supervisor never holds it.

### Per-round pushes from parallel lanes

The delivery guide already states the push rule. Orchestrators running under `/stu:run` did not
carry it into their briefs, and per-round pushes from several lanes at once can swamp shared CI. A rule the implementer never sees is not a rule it follows, so the supervisor puts it
in every dispatch prompt.
A run that pushes on every fix restarts CI each time, every selected lane on paid runners, for identical
findings, but the review loop has steps an abbreviation gets wrong, so the supervisor routes to the
delivery guide instead of restating it.

### Liveness incidents

A completion notification fires when the orchestrator stops with no live background subagent of
its own. A live background Bash (a CI wait) does not suppress it, so the supervisor gets interim
"completed" notices while it waits (measured on project A: several in one short session). The
orchestrator can also stop with a subagent live, dispatched `run_in_background`: no notification
fires, `ListAgents` shows the orchestrator `completed` while that child runs, and if the child dies
or hangs nothing reaches the supervisor. On project A, several overnight incidents across separate sessions went undetected for hours this way, recovered only when the originating project's operator asked
and the supervisor ran `ListAgents` plus `SendMessage` by hand. A reply to a `completed`
orchestrator with a running child is not delivered until the child ends (observed), which is
why a timer that finds the tree alive re-arms instead of repairing.

In a headless (`claude -p`) session the harness routes every background agent's completion
notification to the top-level session, the supervisor, never to the orchestrator that
dispatched it (observed in stu's first live two-repo trial: both premise verifiers' notifications
reached the supervisor three times each, and the orchestrator, which had ended its turn waiting on
them, sat idle for its whole deadline window). Interactive sessions deliver them to the
orchestrator. Hence the content-free relay: the supervisor forwards only the task-id and status,
so it stays blind to the child's result, and an orchestrator woken twice for one child ignores the
second.

The deadline itself runs on wall-clock time (`stu-deadline`), not `sleep`. In one overnight fleet
run, four `sleep 5400` timers armed between 02:02 and 07:45 were each still pending when the
work they guarded returned hours later (the largest gap 8.7 h), while the evening timer fired on
time. The machine's `pmset -g log` showed system sleep from 01:46 UTC with brief DarkWakes about
every 15 minutes (about 5,100 s awake in total) until a full wake at 11:21 UTC. macOS `sleep`
counts only awake time, so a 5,400 s timer needed 90 awake minutes and the night supplied about
85. That cause is inferred from the power log and transcript timestamps, not reproduced. A
wall-clock comparison fires at the first wake after the due time. A fire reporting `late` over
600 s is surfaced once in the next status line and is never a stop. Keeping the machine awake is
a separate owner policy and not part of this rule.

"Alive" alone cannot be trusted indefinitely: a stuck tool call or a loop inside one of the
orchestrator's own turns never shows up in its 120-turn budget, which is advisory to it and
invisible to the supervisor. The four-re-arm / six-hour bound is the only thing that catches a
live-but-stuck orchestrator. The session-level stop waits for every cycle in flight to return; that
wait cannot be unbounded on a cycle the bound has already shown six hours of silence from, which
is why a `BLOCKED` write counts as that cycle's return.

The 90-minute deadline is longer than a normal quiet stretch of an orchestrator waiting on an
implementer or CI, and short enough that a dead run costs an hour of the night, not all of it.
A dead or silent orchestrator costs a night and a fresh one starts from the handoff on disk at no
loss, hence the one restart per lane. Every incident above was the supervisor asserting "still
running" from memory and being wrong, hence "answer from `ListAgents`".

### Why substitution has three conditions

The three conditions are the only thing standing between a decomposition and a disappearance, and
each blocks a different way of laundering a unit out of the run. A retained parent makes `DONE`
unreachable loudly; a vanished one makes it reachable silently, with nothing recording the unit
existed. A zero-child or self-referential substitution retires a unit never done and never
reported outstanding, which is worse than the phantom parent it appears to avoid. Without the list
update on a legal substitution, checks 1 and 2 would contradict and no legal decomposition would
exist. The two units the originating project's operator hand-added to one epic run on project A went through the
"owner ruling, not `UNITS_ADDED`" path.

### Why the verifier gets the handoff path

Handoffs drift, and by cycle 4 nothing on disk remembers a premise was a guess. The orchestrator
chooses which string gets checked, and a self-interested one submits something vacuous ("the repo
builds") that earns an honest `HOLDS` certifying nothing. So the verifier judges relevance first and
the supervisor, which may not open the handoff, hands over its path. The `SUPERVISED:` line exists
because a binary branch with no mechanical test is decided by guessing, and guessing wrong means
nobody verifies the premise.

### Growth arithmetic

A reading before the Startup batch's returns measures startup, not the run: reading the objective
alone costs a sizeable share of the growth allowance. The floor (skill file, project guide and tool schemas) is substantial, so the
growth rule subtracts it out; at a few thousand tokens per turn the rule caps a run at about a dozen turns, so batching is
the metric. One orchestrator at its full 120-turn budget is a measurable fraction of a day's spend,
which is what the cycle cap bounds. Routing is the smaller half of cost; the larger half is run
length, because an orchestrator past its turn budget spends more on the turns past it than on
everything before. Context is the bigger lever, and `scripts/turn-guard.py` warns the agent live.

### Standing-contract asides

- The reversal-line list is a morning review surface, not a confession: it is what makes "decide on
  my behalf" safe.
- A deferred item costs a whole session to re-acquire context that is hot now; "be token aware" and
  "do not defer" are the same instruction.
- The pipeline (brief, worktree, verifier, implementer, reviewer, merge gate) exists because
  unverified work is expensive, not as a ritual that makes work legitimate.
- A guard that asserts on source text is green when someone renames the function and red when a
  comment mentions it; a configuration tautology proves a constant equals itself; a test of a mock
  proves only the mock is self-consistent.
- Settling happens in a fresh session because the supervisor session carries the whole run, while a
  settle session starts at the floor and reads only the objective and questions files, which were
  written decision-ready for exactly this.
- The scoreboard write is not bookkeeping: left in context the unit list, the closed/merged union
  and the no-progress counter die with the session, and the next supervisor silently restarts checks
  1, 3 and 5 against the wrong state.
- Briefs groomed to `brief-format.md` drove a batch of merged PRs with zero mid-run corrections,
  and the grooming cost a small fraction of the execution it directed.
- Under a report-only gate with merging left to a human, a non-empty-`MERGED_IDS` clause once made
  every completed run report itself `BLOCKED`; that is why the clause is scoped to label-handoff
  mode.
- Omitting `model` on an orchestrator dispatch silently takes the definition's `opus`. That default
  points the safe way, so a forgotten field costs money rather than quality.
- Every orchestrator dies with its context; the supervisor's accumulates and is recharged every turn,
  which is why its context must be O(1) in the work performed.

### Check rationale

- Check 1: an ID the scoreboard never issued is closed as invisibly as it is left open.
- Check 3, `completion: merged`: a label is not a confirmed merge, and this mode waits for one.
- Check 5, merged mode: trigger 1's two-cycle bound would fire before trigger 2's three-cycle bound
  gets a chance, so each carve-out has to cover both triggers; waiting on auto-merge is progress
  already made, not a stall, and the three-cycle grace stops it being open-ended.
- Check 3, `completion: integrated`: a run whose epic-branch units all closed but whose FINAL PR was
  never gated is not done, which is why the `Final unit:` must be in `READY_IDS` or `MERGED_IDS`.
- Nobody will ever close or merge a retained parent once its work moved to its children.
- "Never relay an orchestrator's prose to the owner" and "acknowledge nothing from a closed cycle": each
  acknowledgement is a turn that re-pays the whole context to restate unchanged state.
- A repair that cannot be delivered is no different from a schema that never repairs; every context
  rule that failed before the unparseable-read rule failed because not knowing felt fine.
- Parking one unit to keep six moving is the opposite of deferral.
- An orchestrator's discipline binds its subagents: a subagent that reads what it could have
  delegated costs what the supervisor would have.

## Orchestrator contract history

The sections below hold the incident narratives, measurements and "why" paragraphs that used to
sit inside the rules of `agents/orchestrator.md`. Each rule there links its section
by name. Nothing here is a rule: if a sentence below seems to bind, the rule is missing from the
orchestrator file and that is a defect.

### Opus escalation

A trigger like "real design judgment" or "anything touching a sensitive area" matches nearly
every change, so the exception becomes the rule and a trigger matching everything never fires
*against* anything. Project A measured a large number of top-tier model overrides in one day under such a
rule, most issued by agents rather than a human. The literal `ESCALATION:` line is what makes the
rule checkable, and a dispatch without it counts as a violation because an unstated condition
cannot be reviewed.

### Agent addressing

`SendMessage` to `implementer` returns "No agent named '...' is reachable", so an
implementer reporting home by type name never reaches the orchestrator. The orchestrator sees
silence, concludes the work was dropped, and dispatches a second implementer onto the same issue.
That produced two PRs for one issue with an identical footprint, disagreeing about what to remove.
The fix is not to tell agents which ID to report to: an agent handed an ID will try `SendMessage`
instead of returning, which is how the misrouting starts. The addressing rule is for the
orchestrator's own outward messages. Re-establishing a large parked context costs more than
starting clean from a good handoff.

### Waiting

One measured run spent most of the orchestrator's wall clock in `sleep` calls, and woke late
every time: children had returned minutes before the poll that noticed. Each poll is also a turn, and a turn re-pays the whole context, so at orchestrator size
the polls cost more than the code review did. Polling `git rev-parse HEAD` or `git status` to
guess whether an implementer has committed is what produced that idle time; it cannot be more
reliable than the notification. An orchestrator once declared an implementer "finished" from
silence alone while that implementer's transcript showed it still running; it did not stop until
eleven minutes later. A `gh` watcher's exit code has been wrong in both directions. Waiting on a
human: one measured run stalled 70 minutes until they asked what was needed.

### Cache TTL

An orchestrator spends most of its wall clock waiting on its children, and on a subscription a
subagent writes its prompt cache with a 5-minute TTL (the main session writes 1 hour). Any wait
past 5 minutes makes the orchestrator's next request rebuild its whole context as a cache write
instead of reading it. Measured over one day of runs on project A (43 orchestrators, 75 waits
over 5 minutes), those rebuilds were 27.6% of orchestrator spend at list prices. Other roles
almost never wait that long: implementers had 9 such waits, the verifier, reviewer, merge gate
and scout none.

So only `stu:orchestrator` and `stu:supervisor` carry `experimental: cacheTtl: 1h` in their frontmatter. The supervisor, a background subagent for a fleet coordinator, also waits long on its children; its key is inferred (the nesting spike tested no depth-1 agent carrying it) and to be measured on the first fleet run, by reading `cache_creation.ephemeral_1h_input_tokens` in a supervisor transcript. A 1-hour
write costs 2x base against 1.25x for 5 minutes, so the role pays more on every write and wins
back the rebuilds: modeled net about +14% of orchestrator spend over that set. Giving every
subagent 1 hour (`subagentPromptCacheTtl`, `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL`,
`ENABLE_PROMPT_CACHING_1H`) lost money on the same data, because roles that never wait pay the
dearer writes for nothing; the content lint fails if a third agent takes the key. Probes showed
the frontmatter writes 1-hour cache for a plugin agent (haiku, and a background-dispatched
sonnet agent) while a sibling without it in the same session stays at 5 minutes.

Alternatives measured and rejected: batching waits (most waits are pipeline stages that depend
on the previous one, and most already dispatch two or more children), returning to the
supervisor for a fresh orchestrator (a cold start costs about what the rebuild does), and moving
the coordinator into the main session (the same TTL saving, but it gives up the bounded
supervisor context). A keep-warm ping models higher but needs the orchestrator to poll, which
"Waiting" above forbids.

Limits: the key sits under `experimental` and may change between Claude Code versions; it is
ignored while the subscription is in overage (silently 5 minutes); and a subagent-scoped env or
settings TTL overrides it. Re-read `cache_creation.ephemeral_1h_input_tokens` in an orchestrator
transcript after a Claude Code upgrade.

### Concurrent writers

Three concurrency incidents in one wave on project A, all orchestrator sequencing
errors, the third not preventable by discipline. Two of the three were review seats racing a live
implementer, and the second happened after the first was written up. A clean tree, zero open
review jobs and a pushed head are all true of an agent between a review wait and its next edit.
Waiting costs minutes; a concurrent-writer collision in prose costs a silent revert nobody
detects. The third incident's second writer was not one of the orchestrator's dispatches, and a
clean tree, a green PR and a pushed head look identical either way. Two of the three incidents
never moved `HEAD` (an edit-and-restore, a mid-edit sample), which is why a matching SHA pair is
not an all-clear.

### Change nothing else

A bolded "Keep EVERYTHING else" made an implementer correctly decline a review finding about two
now-false statements: the guard worked, the reviewer worked, and the instruction defeated both.
The two sites noticed are not evidence there were only two.

### Run length

Every turn re-reads everything before it, so cost grows with the square of run length
(`F*m + g*m^2/2`). Splitting a run `k` times too long into `k` budgeted segments divides the
quadratic term by `k`. On project A the single most expensive agent ever measured
was an orchestrator that ran far past its turn budget. The orchestrator cannot track either number reliably
from inside the run, hence the hook. A generic summary handoff drops exactly the load-bearing
constraints that cost the most turns, and nothing reports the loss, hence the structured schema.
The seams a respawn puts in a campaign are a cost the owner has weighed and accepted.

### Review-clean claims

Three agents on project A reported a branch review-clean while findings were open on
it. A tool default lied in the safe-looking direction: the unfiltered listing said "No open jobs
found" while the branch-scoped listing showed three. A CI pass and an empty review list are the
two signals most likely to read as "done".

### Premise line

An earlier rule said every orchestrator verifies its inherited handoff's premise. That rule cannot
fail, which makes it worthless: the reader chooses which premise counts, and nobody outside can see
whether the check ran. "Return the verifier's report path" fails too: a path checked only for
existence is satisfied by `echo > /tmp/x.md`. At turn 90 of a 120-turn budget both cost nothing and
look identical from outside. Only moving the dispatch to a party with no stake in the answer closes
it, so the choice moves to the orchestrator, who knows what is load-bearing; the successor is
guessing. The asymmetry behind the literal `SUPERVISED:` line: guessing "not supervised" costs one
redundant Sonnet call; guessing "supervised" wrongly is a total silent skip, worse than the
self-attestation this replaced. Answering the malformed-stamp questions the same way would stop a
whole run over a typo in a line the supervisor wrote. A vacuous `PREMISE_CLAIM` earns an honest
`HOLDS` certifying nothing; a decoy claim costs at least a repair round-trip and, if still not
honest, the run. An `ASSUMED` that survives four handoffs is visibly still an assumption.

### Park or decide

Across many parked questions the originating project's operator took the recommendation most of the time; what they
changed was user-visible behavior, scope, and appearance. Some never needed them at
all: lookups, false premises, and questions an existing rule already answers. On one class of
questions they took nearly all recommendations as written, so parking hands the originating project's operator the decision, not the thinking. Parking one
unit to keep six moving is the opposite of deferral. The pipeline (brief through merge gate)
exists because unverified work is expensive; it is not a ritual that makes work legitimate.
Supervisor-facing returns: a free-form return is what grew the main session in every previous
attempt at the blind-supervisor pattern; a second deviation stops the run because the supervisor
cannot guess what an off-schema value meant. Returns have stopped runs this way (`PARKED`,
`HANDOFF`, a missing handoff path).

### Owner-question hold

Fleet trial 3 readied a PR whose questions file said "non-blocking", and auto-merge landed it before
the owner ruled on the v1 exception it added; settle then ruled on a merged change. An unanswered
row 2-6 question now holds its unit: parked and unarmed until settle answers. It is a park and an
unpark, not a new approval leg, for three reasons. It reuses the path settle already has
(`SCOREBOARD-TODO: unpark <id>`, applied by `board settled` or settle step 5b), so nothing new
writes the scoreboard. "Unarmed" means the same thing in every merge mode (direct, label-handoff,
direct-push): no gate is dispatched, so nothing merges, labels or pushes, and no mode needs its own
approval rule. And the work is not lost: a PR built ahead stays open, and the cycle after the
unpark gates it, reworked first if the owner reversed it. The check detects; it does not prevent.
The orchestrator dispatches the gate inside its cycle, so `stu-run-check` sees an arming only
after it happened; the supervisor then disarms the PR, and a merge already made goes to the owner.

### Verified labels

The "verified - do not re-derive" label is worth having: re-deriving settled facts is most of what
long campaigns cost. Negative existence claims are cheap to check, expensive to be wrong about, and
exactly the claim that goes stale when someone adds the thing. A non-empty pathspec proves the scope
exists and says nothing about the rest of the repository; the match being denied may sit just outside
it. A handoff's summary of what a merged PR accomplished decays like a comment, except nothing
re-reads it against source.

### Merge gate dispatch

An independent reader of curated evidence is not independent, and that failure looks exactly like
being helpful. Asking another session who owns a worktree costs one round-trip and is the only thing
that actually establishes who is writing.

## Fleet nesting spike (2026-11-12)

`docs/fleet-design.md` left one question open: can a `/stu:run` supervisor run as a background
subagent of a coordinator session, or must it be its own headless session? One throwaway run
answered it. Setup: a main session as coordinator; a background `general-purpose` subagent as the
supervisor stand-in (depth 1); a background `stu:orchestrator` (depth 2) dispatched by it; two
background `stu:implementer`s (depth 3) dispatched by the orchestrator, each committing one file to
a toy repo, one after a 240-second sleep. The stand-ins ran the harness operations the run skill
uses (deadline timer, re-arm, `TaskStop`, `ListAgents`, `stu-ctx`), not the full contract, since
the run's startup checks need a real forge and none of the six questions depends on the forge.
Claude Code 2.1.322.

**Verdict: go on the subagent shape, with two binding changes S8 must make.** The headless
fallback in `fleet-design.md` is not needed.

| # | Question | Observed | Consequence |
|---|---|---|---|
| 1 | Does a subagent's deadline timer wake it, and can it re-arm? | Yes. `sleep 120` with `run_in_background` and `timeout: 7200000` (accepted) woke the supervisor about 121 s after the arming call (transcript timestamps), although the coordinator's `ListAgents` listed it `completed` while it waited. A re-armed timer was accepted, and `TaskStop` cancelled it cleanly when the orchestrator returned first. | The run skill's timer works unchanged in a subagent. The 2-hour maximum stays; a 4-to-7-hour supervisor re-arms, which the skill already does. |
| 2 | At depth 3, where do completion notifications land? | At the direct parent only. Both implementer completions reached the orchestrator; neither reached the supervisor or the coordinator. The orchestrator's completion reached the supervisor. The coordinator got no interim notice while the supervisor waited with a live child, only its final return. (The root session's queue log does record an enqueue and a removal about 20 ms apart for each descendant notification; none surfaced as a message. Read the queue log as routing, not delivery.) | Each layer hears only its own children. The coordinator's inbox stays one message per supervisor return, which is what lets it hold several runs. |
| 3 | Does `ListAgents` from the coordinator show a supervisor's children? | From the main session, yes: every descendant at every depth, as a flat list with status and no parent column. Inside a subagent, no: `ListAgents` is not in the toolset at depth 1 or 2 and `ToolSearch` does not offer it. Parentage is on disk: `<session>/subagents/agent-<id>.meta.json` carries `parentAgentId`, `spawnDepth` and, once the agent stops, `finished: true`. | **Binding change 1.** Every `ListAgents` use in the run skill fails in a subagent supervisor: the `allowed-tools` entry, the timer's tree check, the answer to an owner asking whether an orchestrator is running, and the restart branch's idle-tree test (the one that decides whether stopping a tree is safe). The worktree-`HEAD`-movement test survives as a partial fallback. S8 replaces all four with a script that reads the session's `subagents/*.meta.json`, walks the tree from the orchestrator's agent id, and reports a descendant live when it is not `finished`, with its transcript's last-write age. The coordinator's "list live descendants" uses the same script, so both layers decide liveness one way. A `completed` status alone never means done: the supervisor showed `completed` while waiting on its timer. |
| 4 | Can a supervisor measure its own context? | No. `CLAUDE_CODE_SESSION_ID` is the root session's id in every subagent, and no variable names the agent's own id. `stu-ctx` therefore read the coordinator's transcript for every caller: the supervisor, orchestrator and both implementers all reported the coordinator's figures (23 turns on the supervisor's first call, when it had taken one). | **Binding change 2.** S8 adds an agent-id input to `ctx.py` (a flag or `STU_AGENT_ID`) that reads `<session>/subagents/agent-<id>.jsonl`. No agent can learn its own id from its environment, and the launch returns the id only after the prompt is sent, so the id cannot ride in the prompt. Instead the launcher puts a unique nonce line in the prompt and the script finds the one `subagents/agent-*.jsonl` whose first record holds it: the spike confirmed that record carries the dispatch prompt verbatim. The same applies to the orchestrator, whose launcher is the supervisor. In that file every assistant record has `isSidechain: true`, so the agent-file path must not skip sidechain records as the root-transcript path does. Until then a subagent's `stu-ctx` reading is wrong and silent about it. |
| 5 | Does the turn guard find the right transcript for a nested agent? | Yes. Subagent transcripts are flat under the root session (`<session>/subagents/agent-<id>.jsonl`) whatever the depth, and the guard's state for the depth-2 orchestrator and both depth-3 implementers counted each agent's own turns and context (the orchestrator at 69k against the coordinator's 125k). | No change. |
| 6 | What cache lifetime does a subagent supervisor get? | 5 minutes. The `general-purpose` supervisor wrote only 5-minute cache; the `stu:orchestrator` at depth 2 wrote only 1-hour cache, so its frontmatter key holds at depth 2; the implementers wrote 5-minute cache. | A supervisor waits on every cycle, nearly always past 5 minutes, so every wake rebuilds its context. That is the orchestrator's case in "Cache TTL" above. S8's `agents/supervisor.md` should carry `cacheTtl: 1h`; this is inferred, since no depth-1 agent carrying the key was tested. S8 then updates the four places that say the key is the orchestrator's alone: `agents/orchestrator.md`'s comment, the content lint's one-role rule, the README's routing prose, and "Cache TTL" above. Its context is bounded, so the rebuild is smaller than an orchestrator's; measure the supervisor's waits on the first fleet run before calling the key a saving. |

Not covered: a wait longer than one timer, an overnight supervisor with several lanes, and
behaviour while the subscription is in overage (the 1-hour key is silently ignored there).

## One live supervisor per fleet run, and limits through the board (2026-11-17)

In the second fleet trial a coordinator sent a message to a supervisor whose tree had finished.
The message resumed it, and its workers ran beside the supervisor the coordinator launched next:
two supervisors on one unit list, found only when the condition-11 stop fired. The rule "never two
supervisors on one unit list" lived in prose, so `board launch` and `board relaunch` now check the
previous nonce's tree and refuse (13) while any agent in it is not finished, before any write. A
finished root with a live descendant refuses too, because that was the incident. Several
transcripts for one nonce refuse (fail closed); none is no refusal. There is no override flag: it
would bypass a guard that exists because prose did not hold. A supervisor killed without its meta
ever reading finished keeps the guard refusing until the operator stops it (operation 5). The
coordinator also never sends a supervisor a message; the fleet skill's Runtime binding may name
that tool only to forbid it (`tests/content_lint_test.sh` checks each such line says "never").

The same run showed the cost of keeping limits out of the board: raising a cap meant a hand
`sed` on the objective, outside its lock and with no check against cycles already used.
`board set-cap` and `board set-budget` do that edit under the existing locks, refuse below the
cycles used, and run only on the owner's explicit yes. `start` asks the cap question before
launch when fewer cycles remain than units outstanding, so a run does not launch into a cap it
cannot finish.

## Coordinator context, returns by copy, supervisors across sessions (2026-11-17)

In the third fleet trial the coordinator's handoff rule said "at 120k" and named no measurement,
so it handed off by feel and ran well past the line. It now runs `RUN_CTX_SOFT=120000 stu-ctx`
after every `board record`, `board idle` and confirmed report; the soft and hard tokens are the ones
`stu-ctx` prints, and a failed read counts as the hard ceiling, as it does everywhere else.

The same coordinator retyped supervisor return blocks into a heredoc to save them. Retyping
drifts, costs output tokens, and the checked block is not the block recorded. The supervisor now
writes its block to the fixed path `<run-dir>/supervisor-return.txt` and checks that file, and
the coordinator archives it with `cp`. An interim notification and a long status message after
each event were also pure cost: interim gets no reply, a status is at most five lines. A
content-lint row keeps the fleet skill free of a heredoc of a return.

`stu-tree --root` resolved only the current session, but an inherited supervisor lives in the
previous coordinator's session folder, so the lookup failed exactly when a resumed coordinator
needed it (and such a supervisor sends no completion notice here). `--root` and `--nonce` now
search every session folder and fail (exit 3, naming the count) on none or several; `--session`
still pins one folder. `find_by_nonce` keeps its single-session behaviour for `stu-ctx --nonce`.
The lookup lives in `agent_tree.py` because `fleet_actuals.py` already imports it, so sharing the
other way would be an import cycle.

A handoff carried only the program and live supervisors, so a decided item, or a "raise at that
run's settle" item whose run ended without a settle, was dropped between coordinators and never
reached the owner. With no run live the coordinator now works the carried items in order, and
that last kind goes to the owner in the next message.

## A park-only cycle is not non-convergence (2026-11-17)

In the first fleet trial one run stopped `4 - non-convergence: no close on two consecutive cycles`
after its first cycle parked every unit on owner questions, which was that cycle's job. The
counter carried that cycle across the settle, so one grooming cycle later it tripped, and the
owner reset the counter by hand. Check 5 now has a sixth carve-out, "Parked only": a cycle whose
remaining units are all parked resets both counters to 0. A first version left them unchanged;
review showed that a no-close cycle, a park-only cycle, a settle and one more no-close cycle still
tripped trigger 1, the same false stop. Each park-only cycle already stops the run for the owner on
condition 5, so the reset masks nothing. It lives in the run skill, not in
`board settled`, because it also covers a plain `/stu:settle` outside a fleet and keeps the
supervisor the counter's one writer.

## A cap-hit fleet run relaunches without the owner (2026-11-17)

In the first fleet trial two runs stopped on condition 10 (cycle cap exhausted). Each
supervisor's return said relaunching needed a higher `Cycle cap:`, and the coordinator asked the
owner to raise it, then corrected itself: the board had said to relaunch, and a relaunch starts at
`0/<cap>` under the fleet's cycle budget. The rule existed but neither the supervisor's return nor
`board relaunch` stated it. `board relaunch` now prints the fresh cap and the budget, and the run
and fleet skills say a condition-10 stop needs nothing from the owner while the budget allows it.

## Fleet asks: one list, verbatim words, verdicts into parked runs, checked lines (2026-11-17)

Five incidents from the first fleet trials, one rule each.

The owner had to ask the coordinator to "walk me through them one at a time": asks were scattered
over status messages and briefs, and only `talk about` carried the one-question rule. Every message
that leaves something for the owner now ends with one numbered `Open for you` list, asking only the
first with its recommendation. A coordinator also turned the owner's "A" into its own sentence
("use the same form as iOS"), which added a premise that was false, and later read one "A" as
covering two questions and removed a peer's worktree. Owner words now go through unchanged, a
letter maps to the option's own text, a keyword collision goes back to the owner, and an answer
applies to one question only; an ambiguous reply is asked about, never read as both.

A design verdict sat on its job while the run's owner-rulings still listed the unit as unanswered,
and the coordinator hand-wrote an owner-pre-answer file. The coordinator now adds a `PRE-ANSWERED`
line to the run's next draft dispatch, and the settler drafts that item as owner-answered. The line
was chosen over a new `stu-fleet preanswer` command because the settler already owns turning owner
words into rulings. The mark is text on the draft item, not a return flag: no consumer branches on
it, and a flag would change the settler return contract. To reverse, add `owner-answered` to
`FLAGS`, the handoff format and `settler_return_test.py`.

A program line the coordinator gave the owner to paste lacked `| feeds: none`, and `program check`
refused it. It is now shown only after the check passed on a scratch copy that holds it.

## A hold and its revoke could both finish before the gate armed (2026-11-25)

`lock take` ordered the hold against the lock, not against the label. Replaying the documented
commands with the lock on, through the fake forge, gave: take, `hold set` (names the PR), disarm
(nothing to clear yet), `claim-state` clean, `lock release`, then `arm` succeeds. The PR was armed
under a hold with no lock, and `hold status` said `DISARM none`, so nobody would look again. Direct
mode had the same gap before `merge-at`, where the result is a merge.

The forge write now runs inside the flock, after re-reading the hold and the holder. The alternative
was to re-read the hold after arming and disarm. That leaves the PR armed in between, does nothing
for a direct merge, and is a step an agent can skip. The lock is required unless `--no-lock` is
passed, so a forgotten flag refuses, and the content lint bans the bare verbs in agent text.

Review of that change found two gaps. A gate whose lock a revoke had released would, on its refusal,
release by PR number, and so free a lock a later gate had taken on the same PR; with both gates at one
SHA it could even act under that lock. Slug, PR and SHA do not identify a gate, so each take makes a
token. The lock also records which token last started a forge write: a re-entering gate refused by a
hold must not release a lock whose PR an earlier gate armed, since the hold then names nothing. And a
killed gate took the 90-second timeout with it while its child kept the flock, so `hold set` could wait
forever. The wait is now bounded and fails without changing anything. Dropping the flock instead would
let a hold be recorded, and swept, ahead of a write still in flight.

A second review killed `stu-forge` alone: its `gh` does not inherit the flock, so the flock dropped,
the gate released its lock, and the write then landed under a hold that named nothing. A killed
command that printed nothing had the same end. A child that dies without its terminal line now has
its whole group killed and its outcome reported unknown. The lock is also marked as writing on disk
before the write, since a gate that was killed cannot report anything: until an outcome is known, the
gate's own release keeps the lock. A lock taken by an older stu has no token, so on re-entry its PR
counts as possibly armed. `gh` still does not inherit the flock: that needs a descriptor passed through
every `stu-forge` call. The mark does not cover every path: see below.

What stays open: a hung write whose gate was killed keeps holds from being set until someone stops
it. If the gate and its `stu-forge` are both killed, `gh` can finish after a hold's revoke has
swept. A killed write may already have reached the forge and land after the sweep. Any `ERROR` line
from `stu-forge` is taken as definite and clears the mark, though a lost connection, a 504 or a killed
`gh` can come after the write reached the forge; a later `ERROR` that never reached the forge (a usage
error under the same token) also clears an earlier unknown write's mark. In direct mode the gate then
releases with a merge possibly in flight. `stu-forge` would have to tell a definite refusal from an
ambiguous failure, or the lock stay held until the forge is read back; neither is built. The lock's
label-gone grace ignores the mark and ages from the first take, so a later `take` can free a lock
whose write is still running when both the gate and its `stu-forge` were killed. An independent review
reproduced each of these; they are accepted for now because `main` already released in those cases. With the lock off there is no mark. A PR labelled before a hold with the lock off is still
unrecorded; a direct push is not covered; and a revoke run with no hold set can still race an arm,
since only the hold or the lost lock refuses it. A revoke's own sweep is unlocked: it is safe under
a hold because no new arm can start.

## Fleet standing limits live in the program (2026-12-01)

In one ten-day fleet the owner restated the same three rules again and again: the quota cap about
ten times, the model policy five or six, the disk floor five. The coordinator held each as prose
(a paragraph, a chat message, a compaction summary), and each compaction or relayed message was a
chance to lose it. The cap was checked by a hand-written wait loop, not by `stu-fleet`. The rules
are now headers of the program file, applied by `next` and the board commands at every start,
relaunch and judgment dispatch. At a cap only new work is held, never a live supervisor (the
cycle budget's rule; overshoot of about one cycle per live run is accepted). A failed quota reading
carries on with one notice: a network blip must never pause the fleet, at the cost that a long outage
of the quota source leaves the cap unenforced, which the notice says. Stu ships no credential
reading: the quota source is the config's `quota_command`.

## The fleet tells the owner only what a script decides (2026-12-01)

The coordinator spoke in its own machinery's words, a status block every wave and a notice the
moment a limit passed, whether or not anything had changed for the owner. Now `stu-fleet report`
decides what is said (landings from the scoreboard, limits once, a numbered list of open asks) and
a coordinator with nothing from `report` says nothing. Two choices carry the design. "Sent" means
the coordinator emitted the text, confirmed by `report --sent <id>`: a crash repeats a message
(headed `May repeat an earlier message.`) instead of losing an item. Ask numbers are permanent, so
`Q3` means the same ask for as long as it is open and never means another one afterward. The wave
report, which also carried spend and actuals, is gone; those run when the owner asks.

## The fleet cleans up its own wave (2026-12-01)

In a nine-day trial the owner found, by hand, six stuck PRs, a ledger inbox of 400+ entries and free
disk down to 71G, and asked for cleanup five times. The sweep removes only worktrees a program's own
closed-out runs recorded, behind a list of tests that each fail closed: the shared directory holds
other sessions' work, and `git worktree remove` deletes ignored files too. It reports the rest
(stuck PRs, the ledger, what it kept, its own failures) through the quiet report rather than acting,
because those need the owner's judgment.

In the same trial the owner closed finished issue epics and filed orphan issues by hand several times,
and counted twelve issues with no epic or board at one point. The sweep now closes an epic only when
every sub-issue is closed, nothing moved for 6 hours (so it never races a session still adding
sub-issues) and nobody marked it `keep-open`; it comments before closing so a close is never silent,
and a read that cannot be completed closes nothing. Unfiled issues are only reported, because choosing
an epic is a judgment.

## A run started mid-conversation is coordinated (2026-12-11)

`/stu:run` assumed it was the first thing in a fresh session. Owners kept starting it at the end of
a long design conversation instead, because that conversation is where the decision to build was
made and where the context that helps settle the run lives. In one such session the context was
already about 367k tokens when the run began, well past the 200k hard band, so the supervisor
wrote the objective and stopped without dispatching anything. After a compaction it ran three
cycles, settled, and stopped again at 166k (the 160k soft band, which also trips whenever the owner
is in the session). Each stop ended with a `/stu:run` or `/stu:settle` line for the owner to paste
into a new session, and the owner said, twice, that they wanted the session to keep orchestrating
and ask for a compaction rather than stop. The same owner's fleet sessions, which never supervise
in the main session, ran larger for days without that friction.

So the mode follows from where the run starts, not from what the owner types. A run started in a
session that already holds a conversation writes its objective (carrying what the conversation
decided, since nothing below the coordinator sees the conversation) and becomes the coordinator of
a one-run fleet program: `stu-fleet program new --objective` writes it, and the fleet skill
launches, settles, relaunches and reports exactly as for any program. Reusing the fleet keeps one
coordinator contract rather than two. `program new --objective` compares objectives by resolved file
and fails closed on an unreadable program, or an invalid one that names the objective, because it
cannot then rule out a second supervisor on the same unit list. The coordinator handoff now has a
fixed path in the program's directory, so a session that finds the program already running can
resume its live supervisors instead of coordinating blind.

The fleet coordinator's own context rule changes with it. Handing off to a fresh coordinator at the
soft band was the same ask the owner kept refusing; Claude Code compacts in place, and the board
plus a current handoff is everything a compacted coordinator needs. At the soft band the
coordinator now keeps the handoff current; at the hard band it asks once for `/compact` and keeps
working.

## The ledger can live in kata, experimentally (2026-12-11)

The ledger was a directory of Markdown files plus a merged `ledger.md`, and every seat wrote to it
by hand-composing a heredoc. One owner's project measured what that costs over 28 days: about 2,000
writes against roughly 1,400 reads of ledger content and 130 greps of past entries, but only about
30 drain moves. Most of the ledger's agent cost is finding and re-reading what is already there, and
duplicate entries are only caught at review. The merged file itself had grown past 700 KB, and the
rules around it (never rewrite it in place, assign IDs only at merge) exist because concurrent
writers lost entries.

kata is a local issue tracker built for agents: one SQLite file, a daemon that serializes writers,
ranked full-text search, idempotent creates, a look-alike check at create time, and closes that
require a reason. Those answer the measured costs directly, but whether they pay for themselves in a
real project is unproven, so it is an experiment behind a config key rather than a new default.
`files` stays the default, and a project tries kata with one line and leaves with one line.

Every writer goes through one command, `stu-ledger`, for both backends, so the prose stops
describing file layouts and the backend can change without touching it. With `files` the command
writes the same file a seat wrote before. A kata that cannot be reached falls back to a file rather
than losing the observation, and `count` fails closed instead of reporting zero. `keep` counts the
reviews an entry survives, which turns "promote or drop an entry carried twice" into a number on
the list instead of a reviewer's memory.


## Gate rows get placeholders and a hold outcome (2026-12-17)

An owner wired an external PR-review tool into an extra gate row. The tool reports, as a 0-10
score, how much a PR needs a human. Two gaps showed. The row's command got no PR number or SHA,
so it had to rediscover them itself. And a row could only pass or fail: a high score failed the
gate, so a PR that was fine but wanted a human read in the run as a failure to fix, not as a PR
awaiting its owner's merge.

- **Placeholders are filled by a script, not the agent.** `stu-env fill` substitutes `{pr}`,
  `{sha}`, `{slug}` and `{base}` and refuses anything it cannot fill cleanly: an unknown `{word}`
  (a typo would otherwise reach the command as literal text), a missing value (`{pr}` on a branch
  dispatch), or a value outside a plain number, SHA, slug or branch-name shape, since the result
  runs in a shell and a branch name may legally hold `;` or `$`. `${VAR}` is skipped so existing
  rows keep working, except a placeholder written another way (`${pr}`, `{ pr }`, `{{pr}}`, and a
  word with digits or hyphens such as `{pr2}`, which is an unknown placeholder): review of this change found
  that writing a placeholder the shell way is the likeliest typo, and the shell would expand it to
  an empty argument, so the command would run with the PR missing instead of being refused. Fail closed: a refused fill fails the row and the command never runs.
- **A hold is a hand-off, not a pass.** A held PR takes exactly the report-only path: nothing is
  labelled, armed or merged, so a hold can never let a change land that a human was meant to see.
  It is a second, explicit condition, so a command that crashes or prints something unexpected
  still fails the gate rather than reading as "needs a human". On a label-handoff row whose label
  also gates CI, review of this change found that the gate's OPEN path runs no CI row, so a hold
  there would hand over a PR whose CI never ran; getting that CI means applying the label, which
  arms the merge. A hold there fails the gate instead.
- **A new return field, not a wider `PASSED_IDS`.** Letting `PASSED_IDS` close a direct or
  label-handoff unit would remove the `wrong-field-for-mode` guard that catches an orchestrator
  closing such a unit without a merge. `HUMAN_MERGE_IDS` is accepted only on those rows and
  takes the same forge evidence as `PASSED_IDS`.
- **A held PR closes its unit, even under `completion: merged`.** A `READY_IDS` unit stays open
  under `merged` because the merge is still the run's to finish: the auto-merge actor lands it with
  no one's help. A held PR is the opposite: the run has handed the merge to a human on purpose, and
  keeping the unit open would leave the run waiting on a decision it was told not to make. It
  closes as a report-only `PASSED_IDS` unit does. The cost is that a run can end `DONE` with held
  PRs unmerged, and a unit with `after:` on one waits as `predecessor-not-landed` until a human
  merges it; the `REASON: held: ...` line and the `Passed:` entry say which PRs those are.

## A direct row can merge with `--admin` (2026-12-18)

An owner's base branch required one approving review, and the owner opened the PRs. GitHub does
not let an author approve their own PR, so every PR that passed the gate still failed at
`gh pr merge`, and the owner merged each by hand with `--admin`, which they had standing authority
to do.

- **A row key, not a gate judgment.** `merge_admin: true` is the owner's written, standing
  authority, set once in the config. The gate never decides on its own to bypass a rule, and the
  key changes only the merge call: every gate row still has to pass first.
- **It skips required checks too.** `--admin` bypasses every rule on the base branch, not only the
  approval: the forge no longer refuses a merge with red or missing required checks. The gate's CI
  row is then the only CI guard, so a `ci: none` row or a skipped check that counts as success can
  merge where the forge would have refused. The key belongs on a row whose CI row the owner trusts.
- **Direct rows only.** `--admin` is meaningful only for the gate's own merge. `gh pr merge --auto
  --admin` contradicts itself (auto-merge waits for the rules that `--admin` skips), so `arm`
  takes no `--admin`, and `stu-env` refuses the key on any other merge mode rather than ignoring
  it, so an owner who set it on a label-handoff row is told it does nothing there.

## A direct row can merge through an outside command (0.2.41)

An owner's unattended run passed every gate row and then stopped, because the agent runtime's own
permission check sometimes refused the `--admin` merge. A permission rule helped only when the flags
came in the order it expected, and agents varied it. The same owner had a review tool gaining its own
merge command, one that checks the review, the risk score, CI and conflicts in code.

- **A key, not `label-handoff`.** With the tool as auto-merge actor nothing new is needed in stu, but
  something must run the tool: that mode fits a service that watches for a label. For a one-shot
  command its refusal would never reach the gate, and with the merge lock on, a PR waiting for the
  owner would hold the lock against every other PR.
- **Not with `merge_admin`.** The command decides how it merges. Two authorities on one row would leave
  it unclear which one bypassed a rule.
- **Never a fallback.** `merge-at` and `arm` refuse a row that has the key, so an agent that falls back out of
  habit is stopped by the script. The tests put a `gh` on the path that records every call.
- **Exit 1, 2 and 10 count only with a reason on stdout.** A Python crash exits 1 and a bad flag
  exits 2. Read as "refused" and "waiting", a crash after the merge would free the lock on a PR that
  landed, and a mistyped config line would be retried until the cycle cap.
- **`stu-fleet` exits 14 and 15, not the tool's 10 and 2.** 10 already means "hold set" there.
- **The row name comes first and the rest comes from config,** so a permission rule names the row and
  no flag order can miss it.
- **A handed-over PR closes its unit, and is looked at again.** Closing it keeps the reason given under
  "Gate rows get placeholders and a hold outcome": a run must not wait on a decision it handed away.
  But this owner approves in the tool, which merges at once, and nothing then ran the
  `when: landed` steps. `stu-fleet handed-over` finds such PRs for a live run, a resumed one and,
  through `next`, a finished run in a busy fleet.
- **`approved` needs the command's own ask on record, and stops after three.** An extra gate row can
  hold a PR the command would merge. Without the record, that PR would be gated, held, found
  approved and gated again for ever.
- **The gated SHA is kept by the script.** A direct row leaves no provenance comment, so a PR merged
  elsewhere was confirmed at whatever head it had. `merge-row` records the SHA before it runs, and a
  gate held by an extra row records it itself. With no record nothing is confirmed: the owner can
  approve in the tool before any gate ran, and that landing is a question for them.
- **A saved gate return is not relayed for a reopened unit.** Its head has not moved, so the ordinary
  relay rule would close it again on the old `HUMAN_MERGE:` and nothing would merge or confirm it.
  Review found this, and that a fleet would then relaunch the run each time.
- **A refusal leaves the gated SHA on record.** Every gate row passed at that commit; only the tool said
  no. If the owner then merges that same commit by hand, the landing is confirmed.
- **A flat config's key covers any slug.** Kept outside a checkout, such a config takes its repo from the current
  folder. Review found that `merge-at` run from elsewhere then missed the key and merged through the forge.
- **What stays open.** A merge the tool makes on the owner's approval does not take the merge lock, and
  a hold set between the tool's `hold status` and its merge is missed.
- **The hold failed open.** `hold status` found its state through the current folder, and a folder with
  no config fell back to an empty state: `HOLD none`, exit 0, with a hold set. An outside tool runs from
  anywhere, so `--config` now names the state and a folder with no config is an error.

## The dispatch prompt is the first user message, not the first line (0.2.37)

An owner's trial on Claude Code 2.1.352 had a background supervisor run `stu-ctx --nonce <n>`
several times; every call failed, the supervisor estimated its own context, and the run board
recorded "actuals: unavailable". The first suspicion was the file layout (subagent transcripts
living under `<session>/subagents/` rather than in the session's top-level file); it was ruled
out, because the lookup already searched that folder. Reproduced with a throwaway subagent whose
prompt held a nonce line: the agent file sat in the expected folder, but its first records were
attachment records (queued commands and reminders) and the dispatch prompt was the sixth record.
The lookup read only line one, which is the assumption the 0.2.9 spike recorded ("the first
record carries the dispatch prompt verbatim") and which stopped being true. The shared lookup
now takes the first user message within the first 40 records; attachment records never count,
and a later user message never counts, so a nonce quoted mid-conversation cannot name an agent.
The failure message names the folder searched and the number of agent files, so the next layout
change explains itself instead of reading as a missing nonce.

## Fleet papercuts from three same-day fleets (0.2.38)

Three fleets on one day merged about 24 PRs between them. These are the fixes their transcripts
asked for.

- **`program new` writes the home row's qualified id in a family.** `stu-run-check` refuses a
  bare unit id when the config's repos table has two or more rows (`id-form`), and `program new`
  wrote one anyway: `123` in the Units table and the scoreboard. It happened 22 times and
  stopped two runs, one after its PR had merged. In a family the objective now names
  `<home row>#<n>`, because the issues `program new` reads are the home row's.
- **An answer line's id list ends at a spaced dash or `: `.** `answered()` cut the line at its
  first `:`, so `- lib:some-slug: yes` named the unit `lib` and the slug-id unit stayed held
  after settle. A colon inside a token is part of the id; only a colon followed by whitespace (or
  the line's end) ends the list.
- **`answer` keeps a `;` in prose.** It split the owner's line on every `;`, so prose with a
  semicolon became two "answers". A `;` now starts a new run's answer only when a run's own
  `<slug>:` follows it. A `; <word>:` whose word has a digit or a dash and names no run is
  refused, because it is more likely a mistyped prefix than prose, and reading it as prose would
  hand that run's answer to the run before it.
- **`fine` accepts every item the answer does not otherwise name.** It used to cover only
  unflagged and `owner-only` items. In one fleet an owner's bare `fine` left the flagged items
  unanswered, and a second settler write was needed for rulings the owner had meant to accept.
  The flags and verifier verdicts still show on each item's line, which is where the owner reads
  them before answering. `answer` lists the items a `fine` covers (`fine accepts: ...`) so the
  settler writes a list instead of deriving one. Because the script now decides what `fine`
  accepts, `fine` counts only as its own clause (`fine`, `otherwise fine`, `the rest is fine`);
  the word anywhere else (`the label isn't fine`, `fine by me`) is refused, so prose can never
  accept rulings the owner did not mean to.
- **Agent commands are single statements.** Skill and agent text told agents to run
  `STU_CONFIG=<path> stu-...`, `NAME=$(...)` and similar forms. Permission hooks commonly refuse
  an env prefix, command substitution and `cd ... &&`, and across two fleets about 1,000 agent
  turns went to those refusals (implementers most, then verifiers and orchestrators). The `stu-*`
  commands agents run take `--config PATH` in place of the prefix and `stu-ctx` takes `--soft`.
  Every seat agent carries one line saying so, and the content lint refuses the three forms in
  `skills/` and `agents/`.
- **Worktree removal makes the tree writable first.** A worktree holding read-only files (a Go
  module cache) failed every removal with "Permission denied". Git unregisters the worktree
  before it deletes the files, so after one failure the tree is no longer a worktree and no retry
  can remove it. The sweep and `stu-verify` therefore add `u+w` to that worktree's own entries
  before removing it, and retry once on another "Permission denied". A symlink is never followed
  and a file with more than one hard link is left alone, since its other names may lie outside
  the tree.
- **A STALE check leaves a comment on the issue.** A verifier found an issue already fixed, the
  run ended as not started, and nothing was said on the issue. `board checked` now prints
  `comment: issue #<n> | evidence: <file>` and the coordinator posts the evidence there. It never
  closes the issue: that is the owner's call.

## A one-repo config belongs to the checkout it sits in (0.2.39)

A merge gate dispatched from a session working in one project was given another repo's
one-repo config (`STU_CONFIG=<other checkout>/.claude/stu.md`). Its first call,
`stu-env --repo <that repo>`, was refused: a flat config has no `path:`, so `stu-env` took the
repo from the current directory and named the config after the wrong project. Without
`--repo`, the same call would have printed the wrong checkout, slug and project under the right
config's settings, with no error. A config at `<checkout>/.claude/stu.md` now resolves to that
checkout (a worktree's copy to its main checkout). A config outside any checkout carries no
such evidence, so it still takes the current repo.
Only a `.claude/` directly in a checkout's top level counts: one in a subdirectory, or the
home directory's own `~/.claude` (even when the home directory is a dotfiles repo), names no
checkout. When the config's `owner` is blank, OWNER comes from that checkout's git config too,
not from the current repo's.
