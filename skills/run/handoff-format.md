# Objective, handoff, and questions — the three files a run writes

Read this when you are **writing** one of them. Not needed to dispatch a cycle.

All three are absolute paths. Objectives and questions live under `RUN_HOME/handoffs/`;
a campaign handoff lives under `<run-dir>` (`RUN_HOME/runs/<slug>/`, defined in
`orchestrator-charter.md`'s Artifacts section) — never the session's temp scratchpad. A resume
after that session's temp directory is gone (a reboot, a `/tmp` cleanup) must still find the
handoff, the briefs, and the ledger.

Run folders hold reports, briefs, logs and handoffs, never build products, derived data or source
copies.

---

## 1. The objective file — written once, at startup, before any work

`RUN_HOME/handoffs/YYYY-MM-DD-<slug>-objective.md`

It exists so a session that dies leaves a recoverable objective on disk, and so the unit
list exists before there is any incentive to change it.

```markdown
# Objective: <one line>

Written <YYYY-MM-DD>. Mode: plain | overnight. Cycle cap: <n> (absent: the default in `SKILL.md`, "The cycle cap").
Max implementers: <n> (optional; absent: 2, `orchestrator-charter.md`), with the machine rule stated in the objective.
Base branch: [<repo>:] <branch>[, <branch> ...] [<note>] (optional; absent: each row's own base branch from `stu-env --repo <name>`. Every worktree's branch point and every diff base. An `origin/` prefix is stripped, a note after ` -- ` is ignored and must not contain a comma, an unprefixed branch belongs to the home row.)
Final unit: <id> (required under `completion: integrated`, else omit: the one unit whose PR targets the row's base branch.)
Integration lane: <agent name and charter> (required under `completion: integrated`, else omit: who merges units into the epic branch, and how.)
completion: ready | merged | integrated (default: the project default in `SKILL.md`, "Completion mode").
<`ready` — the run ends when every issued unit's PR is labelled at a verified SHA; auto-merge
merges on green, unattended. Only a label-handoff merge gate can produce it.
`merged` — the run keeps cycling and waits for the merge, confirming each unit's merge on
`<remote>/<base>` (the row's remote and base branch, from `stu-env --repo <name>`) before it can count as done. A labelled, not-yet-landed unit stays in
`REMAINING_IDS` in this mode, never counted done by the label alone (`SKILL.md` check 3,
check 5's carve-out).
`integrated` — units merge into the epic branch named by `Base branch:`. A non-FINAL unit
closes when its reviewed head SHA is verified an ancestor of that branch (`INTEGRATED_IDS`); the
`Final unit:` closes on the gate's `READY:` as under `ready` (`SKILL.md` check 3, check 5's
integration carve-out).>

## What done means

<Two or three sentences. Not a task list — the condition under which the run stops being
needed. An orchestrator given only progress invents its own definition of done, which is
why this file is passed on every dispatch.>

## Units — enumerated at cycle 1, held by the supervisor for the life of the run

| ID | What it is | Contended resource | repo | after |
|---|---|---|---|---|
| 42 | <one-line description of the issue> | <the directory, table, or worktree it touches> | <row name> | - |
| some-slug | <a unit with no issue number> | <resource> | <row name> | 42 (landed) |

`repo` and `after` are optional columns. Without `repo` every unit is the home row (legal only in
a one-row family); without `after` no unit has a predecessor. `after` is `<id> (landed)`,
`<id> (landed, tagged)`, or `-`/empty, and a unit and its predecessor share a lane under
`overnight`. `stu-run-check` reads `after:` from this table alone, so a unit a later cycle adds
(`UNITS_CHANGED` / `UNITS_ADDED`) is appended here as a row, with the repo and, for a substituted
child, the `after:` of its parent. The 3-column table is valid as it is.

**The bare IDs above (`42`, `some-slug`) are for a one-row family only.** With two or more rows,
qualify every ID by repo, `<repo>#<n>` or `<repo>:<slug>` (`app#42`, `lib:some-slug`), here, in
`after`, and in every scoreboard field, even when the `repo` column is filled: `stu-run-check`
rejects a bare ID there (`id-form: bare unit id '42' in a family of 2 repos`).

The **ID column is the scoreboard's vocabulary** — every `CLOSED_IDS`, `REMAINING_IDS`,
`PARKED_IDS`, `MERGED_IDS`, `READY_IDS`, `INTEGRATED_IDS`, and `INTEGRATING_IDS` value comes
from here.

**Adding a unit later requires an explicit `UNITS_CHANGED: <parent id> -> <new ids> —
<reason>` line, or a `UNITS_ADDED: <new ids> — <reason>` line for a unit that is no piece of
an issued one,** naming every new ID; the supervisor blocks without it. Either way the
scoreboard, not this table, is the run's unit list from then on (the table still carries each
child's `repo` and `after`). Silent
decomposition is what defeats the non-convergence test: one issue split into eight
sub-units reports `CLOSED_IDS: <one>` honestly every cycle, with `REMAINING_IDS` falling,
while nine orchestrators spend the night on one issue.

**The tests a substitution or an addition (`UNITS_ADDED`) must pass, and the cap on additions,
are in `SKILL.md` check 2, which is the contract; this file does not restate them.** In short: parents currently issued and not
already closed or merged, children never issued by this run, at least one child. Two units
that turn out to be one are written `A,B -> AB-merged`. **Descoping is the owner's call**,
and it travels through the questions file and `PARKED_IDS`, never through this line.

## Rulings already given

<Anything the owner decided before or during the run, one per line. Constraints a later
cycle must not re-litigate.>

Every line ends with a provenance mark, so a later reversal is detectable:

- `(by: owner)` — the owner gave the ruling.
- `(by: settler; owner-approved <YYYY-MM-DD>)` — a settler drafted it and the owner accepted it in a brief.
- `(by: program)` — an instruction from the fleet program or the job's scope, which a groomer
  copied in; it is not the owner's ruling.
- `(by: settler; auto-narrow)` — reserved for the opt-in auto-narrow mode; nothing writes it yet.

A reversal line names the ruling it reverses by date and text, and carries its own mark. A line
written before this grammar has no mark and is read as `(by: owner)`. The mark is trailing text
only: nothing parses a ruling line, and `stu-run-check` does not read this section.

## Scoreboard — written by the supervisor every cycle and by /stu:settle between runs, never by an orchestrator

**The block below is the run's state; nothing else in the objective file is.** Rewrite it in
place each cycle. Run narrative (what a cycle did, why) goes in the handoffs, never appended
to the objective. A supervisor resuming from an objective that has grown anyway reads the
`## Scoreboard` block and the unit table, and ignores narrative below or beside them.

Run state:              running | stopped — <the BLOCKED/DONE line, verbatim> |
                         waiting-on-human |
                         settled <YYYY-MM-DD> — <what /stu:settle changed, one line> |
                         fleet-relaunch <YYYY-MM-DD>
                         (`fleet-relaunch` is written by a fleet coordinator alone, never by a
                         run or by /stu:settle: a relaunch is pending, and the run that resumes
                         from it starts its cycle count at `0/<cap>`.)
                         (global, never per lane. `waiting-on-human`: nothing is outstanding or
                         parked, but a unit is Waiting or awaits approval. Precedence at the last
                         write: stopped > waiting-on-human > settled. The supervisor writes
                         `settled ... nothing to settle` only per the run skill's final-message
                         rule. /stu:settle edits this section,
                         only while this line reads stopped, waiting-on-human, settled or fleet-relaunch, and only as its
                         step 5 lists: Run state, Parked, Outstanding, Closed for a
                         dropped unit, and the issued sets for a unit the owner adds.)
Cycles used:            <n>/<cap>
Lane state:             running | stopped — <that lane's BLOCKED/DONE line, verbatim>
                         (the only per-lane stop record. A stopped lane is never
                         dispatched until a resume finds it has units outstanding.)
Restarts used:          n/1   (per lane, written by the supervisor only. One fresh
                         re-dispatch per lane per run, after a failed liveness repair —
                         SKILL.md, "Restart once per lane". 1/1 means the next liveness
                         failure stops the lane BLOCKED. A lane block with no such line,
                         from before this field existed, reads 0/1.)
Units added:            n/3   (global; IDs accepted through UNITS_ADDED, SKILL.md check 2.
                         A unit the owner adds is a ruling and does not count.)
Model overrides:        n   (global, written by the supervisor only: cycle-2+ orchestrator
                         dispatches with a groomed brief whose `model` was not sonnet, each
                         with its `ESCALATION: condition <n>` line — SKILL.md, "Routing". A
                         file with no such line reads 0.)
Units issued:           <the run's vocabulary: the cycle-1 list, plus every child a
                         UNITS_CHANGED line added and every ID a UNITS_ADDED line or the owner
                         added, minus every parent a UNITS_CHANGED line retired.
                         Closing or merging an ID does NOT remove it from here.>
Ever issued:             <every ID this run has ever issued, including retired parents.
                         Never shrinks. New children are checked against THIS set.>
Closed:                 <the running union across every cycle so far, or NONE — a unit is
                         closed by the gate field its own row's merge mode names (MERGED_IDS,
                         READY_IDS, PASSED_IDS, HUMAN_MERGE_IDS or APPROVAL_IDS; the closing table in
                         SKILL.md, "The return fields, as `stu-run-check` reads them"), or (completion: integrated) its
                         reviewed head SHA is verified an ancestor of the epic branch
                         (INTEGRATED_IDS; the Final unit closes as its row does), or its issue
                         closes directly with no PR (a legal CLOSED_IDS entry except on a
                         before-push row). READY: alone does NOT close a unit in completion:
                         merged mode — SKILL.md, "CLOSED_IDS, defined">
Integrated:             <completion: integrated only: INTEGRATED_IDS as <id>@<unit head sha>, accumulated;
                         INTEGRATING_IDS as of the last return. Omit otherwise.>
Merged:                 <MERGED_IDS accumulated as <id>@<landed sha>, ... — evidence for WHY a
                         unit closed, not a second closed set. A `Merged/readied:` line from
                         before the split is read as both Merged and Readied.>
Readied:                <READY_IDS accumulated as <id>@<sha>, ... — evidence for why a unit is
                         labelled (or, in completion: merged, why a unit is still outstanding
                         despite being labelled)>
Passed:                 <PASSED_IDS and HUMAN_MERGE_IDS accumulated as <id>@<slug>#<pr>@<sha>, ...>
Tagged:                 <TAGGED_IDS accumulated as <id>=<tag>@<sha>, ...>
Approved:               <accumulated <id>@<sha>, ... — a push approval the owner gave, recorded
                         by a resume (SKILL.md, "Resume") when `stu-run-check --approved`
                         reports it>
Awaiting approval:      <current state, not accumulated: <id>@<branch>@<sha>, ... — units
                         whose branch awaits the owner's push approval (APPROVAL_IDS), or NONE>
Waiting:                <current state: <id> needs: <action> <ref>; ... — <action> is
                         `merge <slug>#<pr>`, `tag <repo> at <sha>` or `approve <id> at <sha>`;
                         the accepted WAITING_IDS of the last return, or NONE. A Waiting unit
                         is neither Closed nor Outstanding.>
Parked:                 <ids, or NONE>
Outstanding:            <issued minus closed, parked and Waiting, or NONE — closed already covers
                         MERGED_IDS in both modes and READY_IDS in completion: ready mode,
                         per the definition above, and a verified INTEGRATED_IDS entry in
                         completion: integrated; a readied-but-unlanded unit in
                         completion: merged mode is not closed and stays outstanding>
Cycles with no close:   <n>   (check 5, trigger 1: fires at 2 consecutive — a "Parked only"
                         cycle, whose REMAINING_IDS minus PARKED_IDS is NONE, resets it to 0; exempt in
                         completion: merged while every remaining ID is in the accumulated
                         READY_IDS, the same carve-out as trigger 2, below; in
                         completion: integrated on a cycle whose INTEGRATING_IDS lists a
                         remaining ID, only while this counter is below 3; and on a cycle
                         whose verified MOVED_IDS lists a remaining ID, same bound)
REMAINING_IDS was:      <last cycle's value> — unchanged <n> cycles (a "Parked only" cycle
                         resets <n> to 0, as above), all of them in
                         `READY_IDS`, with no new `LANDED:` in that span
                         (check 5, trigger 2: fires at 3 — same carve-out and the same
                         three-cycle bound as trigger 1, above; past the bound the
                         SUPERVISOR itself — not the orchestrator — runs the read-only
                         PR status commands and stops BLOCKED naming what is stuck,
                         SKILL.md check 5)
Last heads:             <id>@<sha>, ... — each unit's branch head as of the last cycle's
                         rev-parse-verified MOVED_IDS entries only, the baseline the next cycle's `git merge-base
                         --is-ancestor` runs against (SKILL.md check 5, moving-branch carve-out)
Last handoff:           /absolute/path.md

(Under `overnight`, repeat every field above **once per lane**, under a `Lane: <name>`
heading. Only `Run state`, `Cycles used`, `Units added` and `Model overrides` are global — the cap is counted across all lanes, while the
held list, the union, both counters, and the handoff path are per lane, exactly as
`overnight.md` evaluates them. One merged block cannot reconstruct several lanes.)
```

The warning and the ID-column sentence sit **inside** the template on purpose. The
objective file is carried on every dispatch; `handoff-format.md` is not. Moving them out
of the fence is how an orchestrator stops being told the rule before it breaks it.

**The `## Scoreboard` block is the supervisor's own state, and it is the only thing that
survives the supervisor's death.** The unit list drifts from the table above the moment a
`UNITS_CHANGED` or `UNITS_ADDED` line is accepted or the owner adds a unit, and the closed/merged union and both of check 5's
counters exist nowhere else — not in the handoff, not in the objective's original table. A
supervisor that does not write this back leaves its successor restarting checks 1, 3 and 5
against state that looks complete and is not. **An orchestrator never writes this block**;
reading it is fine.

**Check 5 has two independent triggers and therefore needs two records.** "No close twice
running" and "`REMAINING_IDS` unchanged for three cycles" catch different stagnation: the
second is the one that fires when an orchestrator keeps closing trivial IDs while the
genuinely blocked unit never moves. Persist only the first and a resumed supervisor
silently resets the second to zero. In `completion: merged` mode, both share one
carve-out — waiting on auto-merge while every remaining ID is already `READY_IDS` is not
stagnation — so both records exist regardless, but neither fires on that basis alone.

---

## 2. The handoff — appended every cycle, the only thing that crosses the boundary

Prose summaries drop exactly the load-bearing constraints that took the most turns to
establish, and nothing reports the loss. So it is structured state.

```markdown
# Handoff: <objective slug> — cycle <n>

PREMISE: <the ONE claim the NEXT steps depend on: if it is false, they fail>
```

**`PREMISE:` is mandatory, exactly one line, and only the outgoing writer can produce
it** — you know what was load-bearing; the next orchestrator is guessing. Return the same
string as `PREMISE_CLAIM` so the supervisor holds it. It is a claim the `NEXT:` steps depend on,
never the work this cycle completed ("the base contains the commit I merged"), which is vacuous
for the next cycle by construction. The one exception to the writer rule: when a claim came back
`VACUOUS` and its writer is gone, a fresh orchestrator restates it and `stu-run-check
--restate-premise` writes it, leaving the old claim on a `SUPERSEDED PREMISE (vacuous):` line (not a
premise; ignore it) and the original file as `<handoff>.orig` (run skill,
"Restating a premise whose author is gone").

**You never verify your own claim.** Who verifies it instead depends on who dispatched
you, and **this file does not decide that** — it defines the field only. The test is a
literal `SUPERVISED:` line on the dispatch prompt, stated in
`agents/orchestrator.md`. Do not read this file as saying the check is always
handled for you; reading it that way is the silent total skip the stamp prevents. What is
invariant is only this: **the party that makes a claim never certifies it.**

Then, per the orchestrator charter's structure:

```
GOAL:        the objective, verbatim
CONSTRAINTS: every ruling given or escalated-and-answered, one per line
DECIDED:     decisions made and not to be revisited, each with its reason
PER UNIT:    id | premise verdict | worktree abs path | branch | PR | state
             | reviewed SHA | last agent ID | what is left
OPEN:        questions parked, each with the measurement already settled
NEXT:        the ordered next actions, specific enough to act on without re-deriving
WRONG:       any premise found false, so the successor does not re-test it
```

### Every load-bearing claim carries an epistemic tag

`VERIFIED` / `INFERRED` / `ASSUMED`. This prevents an inference hardening into a fact as
it is copied forward; by cycle 4 nothing on disk remembers a claim was a guess.

`VERIFIED` carries its evidence inline, and the two kinds take different evidence:

| Claim | Evidence |
|---|---|
| positive ("X does Y at Z") | `file:line` |
| **negative** ("X has no such value") | the **exact search command, the ref, the output, and the exit status** — never a `file:line`, which cannot exist for something absent |

Match the search's scope to the claim's scope. `git grep <pat> <ref> -- wrong/path` exits
1 cleanly, indistinguishably from a true absence. "Does not exist anywhere" requires an
**unscoped** search; "does not exist in `<path>`" requires the scoped search **plus**
`git ls-tree -r --name-only <ref> -- <pathspec>` showing the scope is non-empty, and the
claim must never be generalised beyond it.

### `## Decisions taken`

Every decision made in the owner's absence:

```
- [skim]? <decision> — <one line of reasoning> — reverse by: <the specific action>
```

The orchestrator starts the line with a literal `[skim] ` only when the decision is still
reversible AND touches core domain semantics, a user-visible surface or data; otherwise it writes no tag.
Untagged is never shown at settle. **This is the one definition of the tag.** Each handoff
carries forward every earlier `[skim]` line of the run that the objective's `## Decisions
reviewed` does not yet list, cumulatively, so a lane's `Last handoff:` alone holds all of that
lane's unreviewed tagged decisions (a resumed run does not recount what the owner already saw). The supervisor counts tags over
exactly those files, one per lane, and never opens them.

---

## 3. The questions file — one per run, appended; each entry holds its unit

`RUN_HOME/handoffs/YYYY-MM-DD-<slug>-questions.md`

A question parks **one unit** and the run continues. Only a question the park-or-decide test
parks belongs here (`agents/orchestrator.md`, "Park or decide"); a row-7
decision goes to `## Decisions taken` in the handoff instead. Each entry:

```markdown
## <unit id> — <the question in one line>

**Why it is the owner's:** row <2-6> — <production write | core semantics | visual | surface | scope>
**How it arose:** <one or two sentences, in plain product language>
**Already measured:** <what is settled, so the owner is not re-deriving it>
**Look at:** <an absolute path to something openable — a screenshot, a rendered
prototype, a diff file. A reference the owner cannot open is not a reference.>
**Options:** <at most three, each one line>
**Recommendation:** <one option> — strong | lean — <one line of why>
```

**An unanswered entry holds its unit.** There is no non-blocking owner question: a decision that
need not wait is row 7 and goes to `## Decisions taken` with its `[skim]` tag; an entry here is a
park. While no line under a `## Answers` heading names the unit, the unit is held: it is in
`PARKED_IDS` in every return, and nothing arms it, so it is in none of `CLOSED_IDS`, `MERGED_IDS`,
`READY_IDS`, `PASSED_IDS`, `HUMAN_MERGE_IDS`, `TAGGED_IDS`, `APPROVAL_IDS` or `INTEGRATED_IDS`, and no merge gate is
dispatched for it (no merge, no label, no direct push). **Building ahead is allowed:** the
orchestrator may implement the unit and open or push its PR without dispatching the gate, then park
it; the PR stays open and unarmed. After settle answers and unparks it, the next cycle resumes the
unit from that PR, applies the ruling (reworking it if the owner reversed the recommendation) and
gates it as usual. The Stu config's `owner_hold` sets which entries hold: `owner-only` (default)
rows 2-6, `any-question` every entry, `none` no entry (the entry still reaches settle).
A held unit is not split (`UNITS_CHANGED`) until settle answers its question: descoping is the
owner's call, and a split would free the children while the question is open. `stu-run-check` checks it (`owner-question-not-held`),
after the fact: it cannot undo an arming, so the rule is the orchestrator's to keep.

**The answer line shape the checker reads:** `- <id>[, <id> ...] — <question>: <answer>`, or
`- <id>[, <id> ...]: <answer>`. The ids before the first separator are the units it answers,
every one of them; for a unit with more than one entry the line must also quote that entry's
question. A separator is a spaced dash (` — `, ` – ` or ` -- `) or a colon followed by
whitespace, `*`, a backtick or the line's end; a colon inside a token is part of the id, so
`- lib:some-slug: yes` answers `lib:some-slug`. A number id may also end at a bare colon
(`- app#42:yes`).

`/stu:settle` reads the `Why it is the owner's:` row to order the walk-through and the
`Recommendation:` line to offer the one-word answer, so both are required.
Answers are appended below the questions by `/stu:settle`, under
`## Answers — <YYYY-MM-DD>`: one line per unit, with the owner's own words whenever they went beyond
taking the recommendation.

Plain language, not session shorthand: translate internal vocabulary into what the user
sees, and ask with a worked example rather than a principle — "Before the change the screen
showed X; after it, the same screen shows Y. Which should it be?" lands where a doctrine
name does not.

The supervisor pushes this path to the owner and keeps relaying. **The run stops only when
every remaining unit is parked.**

---

## 4. The supervisor return — the last thing a supervised run returns

A run is supervised when its prompt carries a `STU-SUPERVISED: <nonce>` line (run skill,
"Supervised mode"). Its final message ends with this block, and the block replaces the printed
`/stu:settle` or resume line. Plain `KEY: value` lines, one each, nothing after them:

```
STU-RUN: DONE | STOPPED | WAITING | SELF-STOP
OBJECTIVE: <absolute path>
RUN-STATE: <the scoreboard's Run state line, verbatim>
STOP-CONDITION: none | <n> — <one line>
CYCLES: <used>/<cap>
LAST-HANDOFF: <absolute path>
PARKED: <n>
NEXT: none | settle | relaunch | owner
```

`DONE` is the run finished its units; `STOPPED` it hit a stop condition; `WAITING` it stopped with
nothing outstanding or parked but a unit Waiting or awaiting approval (`Run state: waiting-on-human`);
`SELF-STOP` a lane stopped itself on a `self-stop:` line and the run can relaunch.
`RUN-STATE` is copied, never paraphrased. `PARKED` is the count of parked questions in the
questions file. A coordinator decides what to do from `NEXT`, and reads `STOP-CONDITION` as well
when `NEXT` is `settle`: a stop on condition 2 or 3 is the owner's to rule on (a stop-condition-2
candidate, or a park-or-decide row 2 to 6), so its questions are drafted for the owner's brief and
never auto-narrowed (`docs/fleet-design.md`, "Always the owner's").

| Why the run ended | `STOP-CONDITION` | `NEXT` |
| --- | --- | --- |
| Every unit done, nothing parked, `Run state: settled` (or `waiting-on-human`) | `none` | `none` |
| Every unit done, questions parked or `Run state: stopped` (the handoffs carry `[skim]` decisions) | `none` | `settle` |
| Waiting on a merge, tag or approval | `none` | `owner` |
| 1, 2, 3 or 5: a question for the owner (parked in the questions file) | the number | `settle` |
| 4 non-convergence | `4` | `owner` |
| 6 hard context ceiling with work outstanding | `6` | `relaunch` |
| 7 a guard would have to be weakened | `7` | `owner` |
| 8 an evidence command failed twice | `8` | `owner` |
| 9 the inherited premise verified wrong | `9` | `owner` |
| 10 cycle cap exhausted, units left | `10` | `relaunch` |
| 11 durable state missing or incomplete | `11` | `owner` |
| A lane stopped on a `self-stop:` line | `none` or `6` or `10` | `relaunch` |

`stu-run-check --supervisor-return PATH` validates the block: every field present, the enums, the
absolute paths, `CYCLES` as `<used>/<cap>`, and that `NEXT` matches this table. Exit 0 prints `OK`,
exit 1 prints one `<KEY> BLOCKED <code>: <detail>` line per bad field then `BLOCKED`, exit 3 means
the file could not be read. A supervised run writes its block to `<run-dir>/supervisor-return.txt` (a fixed path the
coordinator archives with `cp`) and checks that file with it before returning.

---

## 5. The settler return — one fixed block per `stu:settler` return

Defined once here; `agents/settler.md` and the settle skill refer to it. `stu-run-check
--settler-return <file>` checks it (exit 1 and `SETTLER BLOCKED malformed: <problem>` lines when it
is malformed), so the dispatcher saves the return to a file and runs it before trusting it.

```
SETTLER: DRAFTED | WRITTEN | BLOCKED — <one line>
OBJECTIVE: <absolute path>
DRAFT: <absolute path>
RULINGS: <n>
R<k>: <question id> | rec: <one line> | reverses-if: <one line> | precondition: none | <text> | row: <1-7> | verifier: HOLDS | STALE | WRONG | VACUOUS | PARTIAL | UNVERIFIED | flags: none | <comma list of owner-only, sc2-candidate, reversal>
BRIEF:
<the brief block, ending in the Answer: line>
```

Written as above, `precondition:` is `none` or the text, `verifier:` is one word and `flags:` is `none`
or a comma list; the `R<k>` fields are separated by ` | ` and carry their labels. One `R` line per
ruling, numbered 1 to n. A ruling on row 2 to 6 must carry `owner-only`, and `sc2-candidate` implies `owner-only`. Every flag on an `R` line must also appear, in brackets, on the matching numbered `BRIEF` line (a mismatch is malformed). `BLOCKED` needs only the
first line. `DRAFTED` needs `BRIEF:`, which ends in an `Answer:` line, and carries none of the
`WRITTEN` additions.

`WRITTEN` (write mode) adds, after the `R` lines:

```
WRITTEN: <R ids written>
UNANSWERED: <R ids or none>
HOLD: none | set — <reason>
SCOREBOARD-TODO: unpark <id> | drop <id> | add <id> — <one line>      (zero or more lines)
```

`WRITTEN` and `UNANSWERED` together cover exactly the `R` ids. `fine` accepts every item the answer does not otherwise name with `accept`, `reverse` or `talk about`, whatever its flags or verifier verdict; an item the draft marks `[owner-answered]` needs no `accept <n>`. The brief's `Answer:` line is `Answer: fine | accept 2 | reverse 2, 5 | talk about 3`, combinable. A `SCOREBOARD-TODO` line is one
scoreboard change under the settle skill's step 5b, and is exactly one of three forms; anything else is malformed:

- `unpark <id>`: an answered unit moves from Parked to Outstanding;
- `drop <id>`: the owner dropped the unit;
- `add <id> — <one line>`: the owner asked for new work.

The settler never writes a `Run state` line, and never returns a `Run state` TODO: `stu-fleet board settled` owns that
line, and applies `unpark` and `drop` itself. It refuses an `add`, which needs the interactive `/stu:settle`
(lane choice, the units table, ID checks).

---

## 6. The groomer return — one fixed block per groom or audit job

Defined once here; the fleet skill refers to it. `stu-run-check --groomer-return <file> [--job
<slug>] [--kind groom|audit]` checks it (exit 1 and `GROOMER BLOCKED malformed: <problem>` lines when
it is malformed), and `stu-fleet board judged` runs the same check before it moves the job on, so the
coordinator saves the return to a file under `RUN_HOME/runs/<job>/` first.

```
GROOMER: DONE | SPLIT | BLOCKED — <one line>
JOB: <slug>
KIND: groom | audit
OUTPUT: <absolute path of the report>
ISSUES: <comma list of issue numbers filed, or none>
OBJECTIVES: <comma list of absolute objective paths written, or none>
LEDGER: <comma list of the refs stu-ledger add printed (paths or project#id), or none>
NOT-REACHED: <n>
SPLIT: <n>                       (SPLIT only; then n lines)
S<k>: <one-line scope>
```

`JOB` is the job's slug on the program and must equal `--job`; `KIND` must equal the job's kind. Every
path is absolute. `SPLIT` carries the count and then exactly that many `S` lines, numbered 1 to n, and
`DONE` carries neither. `BLOCKED` needs only the first line (`JOB` is optional, and must match when
present). A usage limit is a `BLOCKED` whose reason starts with `usage limit` after the dash (case-insensitive): the board
puts that job back to `queued` and pauses judgment work until the owner lifts it. A job that feeds a
run reports `DONE` only with that run's objective path in `OBJECTIVES`.

---

## 7. The designer return — one fixed block per design round

Defined once here. `stu-run-check --designer-return <file> [--job <slug>]` checks it the same way.

```
DESIGNER: READY | BLOCKED — <one line>
JOB: <slug>
ROUND: <n>
OUTPUT: <absolute path of the job's OUTPUT directory, which holds VERDICT.md and round-<n>/>
ARTIFACTS: <comma list of absolute paths: images or spec files>
DECISION: <the one question the owner answers, plain language>
D<k>: <option> | <one line>      (one per option, at least two; mark the recommended one "(recommended)")
NOT-REACHED: <n>
```

`READY` puts the job in `verdict`: the owner's answer goes through `stu-fleet board verdict`, which
appends it, dated, to `<OUTPUT>/VERDICT.md`. `BLOCKED` follows the groomer's rule, including the
`usage limit` reading.
