# Fleet: quiet report

Status: approved by the owner 2026-11-25, with all three recommendations below. Nothing is built. Before
building: check on a live display that text sent just before a tool call is shown.

## Intent

The fleet coordinator talks in its own machinery's words (board lines, lane counts, nonces) and often when nothing the
owner cares about has changed. A script should decide what the owner is told and when; otherwise the coordinator says
nothing. This stands alone: the same questions reach the owner, the same answers are recorded, and the coordinator
still never messages a supervisor.

## What the owner sees

```
Landed: export retries (alpha). Ready, not merged: search filters (beta).
Done: alpha.
Limits: 80% of the cycle budget is used (8/10).
Open for you:
Q7. Rulings for beta
Run beta: 2 rulings drafted
1. Hide the filter on an empty list? -> recommend yes. Reverses if support sees confusion.
2. Keep the old label? -> recommend no. Reverses if a saved link uses it.
Answer: beta: fine | accept 1 | reverse 1, 2 | talk about 2
Q8. Design choice: empty-state
```

- A heading prints only with content. Nothing about waits, starts, relaunches, lanes, deadlines or tokens.
- **Landed** is the scoreboard's `Merged:`. **Ready, not merged** is `Readied:` less `Merged:`. **Finished another
  way** is any other `Closed:` unit, except one the owner dropped. Names are the unit table's "What it is"; with none,
  the id. **Done** names runs that reached `done`.
- **Limits** is each 80%, 100% and stop-at notice once, plus the merge hold when set, with its reason.
- **Open for you** keeps 0.2.24's rule: the first ask in full, the rest by title. A plain title comes from a fixed
  table; a kind not in it prints its raw `next` line, so nothing is hidden. Full text carries the stop line, refusal
  or `brief` output unchanged. The coordinator adds only its recommendation and, for a design round, the saved
  return's DECISION and options (and the verdict's words beside a draft, as today).

## When a report is sent

The coordinator runs `stu-fleet report <program>` at startup, after each pass that acts on `next`, and after an
owner's answer is applied. It prints `report: nothing` (send no message) unless there is a new Landed, Ready,
Finished, Done or Limits item, a new ask, an ask whose text changed, or an ask now first whose full text was never
shown. An open ask alone triggers nothing; while open it is listed in each report, in full only the first time it
heads the list.

- `--hold-briefs` leaves drafted briefs out while a dispatched settler is still running, keeping today's one brief per
  wave.
- A reply to the owner is still allowed, and ends with `report --open` (read-only; titles only).
- A push notification goes out when a report has a new ask or a 100% limit (decision 3).

## The asks, and how they are numbered and answered

Most asks come from the state behind `next`: a drafted brief, a `verdict job`, an `owner` line, an `owner job` line.
Runs stopped by the same limit are one ask; so are jobs paused by one usage limit. What only the coordinator knows (a
refusal, a `BLOCKED` return, a settle handed to `/stu:settle`, the cap question, an unanswerable merge lock, an
ambiguous reply) goes in with `stu-fleet ask add <program> --key <key> --title <text> --file <text file>`, and out
with `ask close <program> --id Q<n>`. Adding a key already open updates it.

- An ask gets `Q<n>` the first time it is printed. Numbers are program-wide and never reused, and the list is oldest
  first. An ask's identity includes the run's launch count or the job's dispatch count (the text, for a limit), so a
  later ask never inherits an old number. One that is no longer open drops out of the list by itself; only added asks
  need closing.
- `Q<n>` says which ask; `1`, `2` inside a brief stay that run's item numbers. Answers travel exactly as in 0.2.24:
  `answer`, `board verdict`, `set-cap`, `requeue`, words unchanged, unclear replies asked about. `answer` gains one
  refusal: `accept`, `reverse` or `talk about` followed by `Q<n>` is `BLOCKED`, since today it would pass the number
  check unread.
- If `report` or `ask add` itself fails, the coordinator shows the printed lines directly and stops.

## Confirming "sent", and crashes

`report` stores what it printed as one pending batch and ends with `batch: <id>` (a content hash; not part of the
message). The coordinator sends the text, then runs `report --sent <id>`, which marks exactly that batch. An id that
is not the pending one is refused (13) and changes nothing.

- **Crash between print and send, or send and confirm:** the batch is still unconfirmed, so the next `report` prints
  it again, with anything newer, headed `May repeat an earlier message.` No printed item is lost; a message may arrive twice.
  "Sent" means the coordinator emitted it, not that it was read.
- **Crash before an ask is added:** the coordinator runs `ask add` for a refusal, a `BLOCKED` return or an unclear
  reply as soon as it appears, before any other step. A crash in that gap can still lose it: a retried step may act
  again (a blocked settler may be dispatched again) rather than refuse again, and nothing recreates an unclear reply.
- State is `<program>.report.json`: baselines, confirmed items, asks, the last number, and the pending batch; written
  atomically under the program lock. Unreadable is exit 3, never "nothing to report".

## What goes away

The wave report (`board show`, `spend` and `actuals` at startup and each wave; now only when the owner asks), the
five-line status message, hold and lock lines said "once in the wave report", the "late deadline" remark, and
`notice:` lines in `next`. The `stu-ctx` check after a wave report moves to after a report is confirmed; those after
`board record` and `board idle` stay.

Notices keep their place on the fleet line, so the board format does not change. They are now written by `report
--sent` instead of before printing, which closes the documented hole where a crash loses one.

## Reconciliation with 0.2.26 (standing limits)

0.2.26 added notices `quota-80`, `fable-cap` and `quota-failed`, and the quota and disk holds, after this design
was approved. All of them are Limits items, each once: the notices through the fleet line at `--sent`, the holds
through the report state's `limits` list, and a hold is reported again after the condition clears and returns.
`quota:`, `fable:` and `disk:` lines are dropped from the wave report, and they stay in `next` as plain lines (a
departure from "what goes away", which listed only the `notice:` lines). Other departures accepted with the
build: a limit item re-reports after it clears and returns; an ask held by `--hold-briefs` keeps its number;
`ask close` takes only the `Q<n>` of an ask added by `ask add`; a run's scoreboard is seeded as a baseline only
when the run is absent from the report state.

## Upgrading a live board

Upgrade between waves and hand off: an old coordinator session would no longer see notices, though spent limits still
show as `owner` lines. With no state file, or a run not in it, the run's scoreboard is taken as a silent baseline, so
old landings are not announced (`board launch` also seeds one). The first report says so in one line. Recorded notices
stay recorded. Open asks are numbered and shown once. Deleting the file does the same and restarts numbering, so the
exit-3 text says which.

## What changes together

One PR, next version: `stu_fleet.py` and its usage text, `stu_fleet_test.py`, `skills/fleet/SKILL.md` (startup, loop,
return handling, context, reading list), `tests/content_lint_test.sh`, `docs/fleet-design.md`,
`docs/design-rationale.md`, README, both `plugin.json` files, CHANGELOG. Unchanged: settler, supervisor,
`handoff-format.md`, return checks, board lines, Codex (no binding).

## Tests

- Each item kind prints once after `--sent`, again without it; nothing new is `report: nothing`.
- Crash at each step, a wrong id, unreadable state, two reports racing: no recorded item is lost, and none is marked that was
  not printed. Ask numbers survive a restart and are never reused.
- Scoreboards: lanes, torn lines, `Merged/readied:`, drops, no objective. Unparsed is never "landed".
- Live board with no state; existing notices; `notice:` cases move from `next` to `report`.
- `brief`, valid `answer` lines and board writes match today, and no ask kind goes unlisted.
- Lints: the skill puts `ask add` first on a refusal, and names `report`, `--sent` and `Open for you`, and no longer says "wave report".

## Out of scope

Delegated or precedent settling, overrules, messaging workers, quotas, a plain-English start, unit holds, changes to
`/stu:settle`, and proof that the owner read a message.

## Ideas cut from the earlier draft

- "Decided for you", `why`, `overrule`: they need delegation, which tested at no benefit.
- Program-wide ruling numbers: `answer` and the settler would have to map or rewrite the owner's words.
- `fix:`/`owner:` tags and repeat rules on refusals: a second contract; refusals are just asks here.
- `| title:` on Runs lines: slugs read well enough.

## Decisions (owner accepted each recommendation, 2026-11-25)

1. **Landings at run returns only, or also at each 90-minute deadline?** Returns can be hours apart. Recommend returns
   only (and whenever another event wakes the coordinator); it is the quieter one.
2. **Drop the wave report, or keep one short cost line per wave?** Recommend drop: limits still speak up, and `spend`
   and `actuals` answer on request.
3. **Push a notification for new asks?** Today only lane-cap stops are clearly pushed. Recommend yes, one per report
   with a new ask or a 100% limit, since a quiet fleet is one nobody is watching.
