# Fleet standing limits: quota cap, model policy, disk floor

Status: approved by the owner 2026-12-01, with the two decisions at the end.

## Problem

In a long fleet trial (2026-11-20 to 11-30) the owner restated the same three rules again and again:

- **Quota** about 10 times: 88% careful, then go to 100%, then 20%, 35%, 40%, no cap,
  "Opus and Sonnet, Fable only if truly required", "use up the last 5%".
- **Models** 5 or 6 times: use Fable freely, then Sonnet where it fits, then stop Fable once the
  last reset is used.
- **Disk** 5 times: "disk is at 71G", "how's disk space?", "keep an eye on it".

The coordinator held each rule as prose: a `## Machine limits` paragraph, a chat message or a
compaction summary. Each compaction or relayed message was a chance to lose it, so the owner kept
saying it again. The cap was also checked by a hand-written `until` loop around
a quota-check script, not by `stu-fleet`.

## Goal

The owner says a limit once, in words. The coordinator writes it to the program with one command,
and `stu-fleet` applies it at every start, relaunch and judgment dispatch until the owner changes
it. Changing a value stays one sentence from the owner and one command from the coordinator.

Not in scope: cleanup when disk is low (step 3, end-of-wave cleanup), the quiet report, and
deciding *which* work deserves the best model.

## Program headers

Four optional headers, beside `Cycle budget:`:

```
Quota cap: <n>% | none              (week's usage; default none)
Fable cap: <n>% | none              (the Fable pool's week; default none)
Models: supervisor <m>; judgment <m>; fallback <m>     (m: opus | sonnet | fable | inherit)
Disk floor: <n>G | none             (free space on the run home's volume; default none)
```

- `Models:` replaces today's two sources (supervisor inherits the launcher; judgment seats use
  `stu-env section judgment-model`, empty means opus). With no `Models:` line, today's behavior
  is unchanged.
- `fallback` (opus or sonnet) is the model used for any seat whose model is `fable` or `inherit`
  once the Fable cap is reached; an inherited model may be Fable. A `Fable cap:` needs a `Models:` line.
  This is the owner's "if we hit 100% on Fable, stop all Fable and go back to Opus/Sonnet".
- `program check` validates each line. A `Quota cap:` or `Fable cap:` without a quota source
  (below) is refused.

## Reading usage and disk

- **Quota source:** a new Stu config key, `quota_command`, a command that prints lines like
  `seven_day: 24% resets <time>` and `seven_day_fable: 5% resets <time>`. For example, a project-local script that prints that format. Stu ships no credential reading of its
  own, so the public repo never touches a token.
- **Disk:** free space on the volume that holds `RUN_HOME`, read with the standard library.
- Each reading `stu-fleet` takes is appended to `<program>.limits.log` with the time, so the
  hand-kept `quota-log.txt` goes away.

## What a limit does

`next` (which also prints the judge lines) and `board relaunch` already re-check the cycle budget. They check
these limits the same way.

| Limit reached | Effect |
|---|---|
| Quota cap | No new start, relaunch or judgment dispatch. `next` prints `owner fleet — quota <q>% at cap <c>%`. |
| Fable cap | Seats set to `fable` or `inherit` use `fallback` instead. `next` prints one `notice:` the first time. |
| Disk floor | No new start, relaunch or judgment dispatch. `next` prints `owner fleet — disk <n>G below floor <f>G`. |
| A quota reading fails | Work carries on as if under the cap. `next` prints one `notice: quota reading failed (<why>); not enforcing the cap until a reading succeeds`, and the failure is logged. |

- Live supervisors are not stopped, the same as the cycle budget today. Their current cycle
  finishes, so usage can overshoot a cap by what one cycle per live run spends.
- At 80% of a quota cap `next` prints one `notice:`, like the budget notices.
- `next` prints the model on every launch and judge line (`model: sonnet`). The coordinator
  passes exactly that value. A supervisor gets an explicit model instead of inheriting one.

## Changing a limit

- New command: `stu-fleet board set-limit <program> --quota <n%|none> | --fable <n%|none> |
  --models "<line>" | --disk <nG|none>`. It rewrites the header under the program lock, the
  same way `set-budget` does.
- The coordinator runs it in the same message that records the owner's answer, and only on the
  owner's explicit words, as it does for budget changes. A message relayed by another session is
  not the owner's words: the coordinator asks the owner first.
- The coordinator's prose rule: when the owner states a quota, model or disk rule in any form
  ("go to 40%", "Fable only if truly required", "keep 100G free"), turn it into a header with
  `set-limit`, then echo the new line back in one sentence. A rule that does not fit a header
  ("Fable only if truly required") is written as the closest header (`judgment opus`) plus a note
  in `## Machine limits`, and the coordinator says which part is only a note.

## Files touched (estimate)

`scripts/stu_fleet.py` (parse, check, `next`/`relaunch` gates, `set-limit`, the log) and its
test; `skills/fleet/SKILL.md` (the prose rule, the new `owner fleet` lines, the runtime binding's
model lines); `docs/fleet-design.md` (program headers); `skills/init` (the `quota_command` key);
README, CHANGELOG, version bump. One implementer and one reviewer. Roughly the size of the
merge-gate fix, without its concurrency.

## Owner decisions (2026-12-01)

1. At a quota cap, hold new work only. Live supervisors finish; overshoot of about one cycle per
   live run is accepted.
2. When a reading fails, carry on, with one notice. A network blip never pauses the fleet; the
   cost is that a long outage of the quota source leaves the cap unenforced, which the notice says.
