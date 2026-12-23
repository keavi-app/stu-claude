# Changelog

## 0.2.41

- A `direct` row can hand the final merge to your own tool with the new row key `merge_command`. The
  tool can merge, refuse, say it is waiting, or ask for your approval, and Stu never falls back to
  `gh pr merge`. The gate runs it as `stu-fleet lock merge-row <row> --pr N --sha SHA`, in the same
  step that re-reads the hold and the lock. The key is a config error with `merge_admin: true` or on
  another merge mode. Rows without it merge as before. See "Merging through your own tool" in the README.
- A PR such a tool handed to you is picked up again once you approve it or it merges: by its run, by a
  fleet that still has a live run (which relaunches the finished one), or when you resume. The landing is
  confirmed only at the commit the gate passed.
- `stu-fleet` takes `--config PATH` and then reads the same hold and lock from any folder. The merge
  gate now passes it. `hold status` run from a folder with no Stu config used to print `HOLD none` and
  exit 0 whatever hold was set; the hold and lock commands now exit 3 there. A one-repo config kept
  outside its checkout and outside `~/.stu/<project>/` needs `project:`, `run_home:` or `slug:`, or the
  gate's hold check exits 3 and says so.
- The gate writes the `merge-at` flags in one fixed order, so one permission rule matches it.

## 0.2.40

- A resumed run no longer stops for you when its handoff's `PREMISE:` line is true but carries
  nothing (`VACUOUS`). The only repair was a message to the orchestrator that wrote it, which had
  finished, so every relaunch stopped on the same line. A fresh orchestrator now restates the claim
  from the handoff's next steps, a verifier checks it, and `stu-run-check --restate-premise` puts it
  in the handoff, with the old claim marked superseded and the original kept as `<handoff>.orig`. A restated claim that also fails still stops
  the run.
- Orchestrators are told that the premise is a claim the next steps depend on, never the work the
  cycle just completed.

## 0.2.39

- A one-repo config at `<checkout>/.claude/stu.md` now always describes that checkout. Naming it
  with `STU_CONFIG` or `--config` from another repo's directory used to resolve the other repo
  (its checkout, slug and project name) under this config with no error, so `--repo <its name>`
  was refused and a merge gate dispatched from another project's session could not start. It
  also works from outside any git repository now. Discovery with no config named is unchanged,
  as is a config kept outside any checkout (`~/.stu/<project>/stu.md`), which still takes the
  current repo.

## 0.2.38

- `stu-fleet program new` in a config with two or more repo rows now writes the unit as
  `<home row>#<n>` (Units table, `Units issued`, `Ever issued`, `Outstanding`). It wrote a bare
  `<n>`, which `stu-run-check` refuses there (`id-form`), and that stopped runs.
- A settle answer line such as `- lib:some-slug: yes` now releases the `lib:some-slug` unit. The
  id list used to end at the first `:`, so a slug id read as `lib` and its unit stayed held. Only
  a spaced dash (em, en or `--`), a colon followed by whitespace, markup or the line's end, or a
  colon right after a number id (`app#42:yes`) ends the list.
- `stu-fleet answer` keeps a `;` inside an answer's prose: a `;` starts the next run's answer only
  when a run's own `<slug>:` follows it. A `; <word>:` that looks like a mistyped run prefix is
  refused rather than read as prose.
- `fine` now accepts every item of a brief that the answer does not otherwise name with `accept`,
  `reverse` or `talk about`, flagged items included. It counts only as its own clause (`fine`,
  `otherwise fine`, `the rest is fine`). `stu-fleet answer` prints the items it covers
  (`fine accepts: 1, 3`) for the settler, and refuses the word anywhere else (`isn't fine`,
  `fine by me`). Flags and verifier verdicts still show on each item's line.
- `stu-env`, `stu-run-check`, `stu-forge`, `stu-verify`, `stu-ci-wait`, `stu-claims` and
  `stu-ledger` take `--config PATH` in
  place of a `STU_CONFIG=PATH` prefix, and `stu-ctx` takes `--soft N` and `--hard N`. Agent and
  skill text now uses those flags, `git -C` and plain commands, with no env prefixes, `$(...)`
  or `cd ... &&`, which permission hooks commonly refuse. Each seat agent says to prefer
  single-statement commands, and the content lint keeps the three forms out.
- Worktree cleanup (the fleet sweep and `stu-verify`) adds owner write permission to a worktree's
  own files before removing it (never through a symlink or to a hard-linked file), then retries
  once on "Permission denied". A worktree holding
  read-only files, such as a Go module cache, could not be removed before.
- When a fleet check finds an issue STALE (already fixed), `stu-fleet board checked` prints
  `comment: issue #<n> | evidence: <file>`, and the coordinator comments on the issue with the
  verifier's evidence. It does not close the issue.

## 0.2.37

- `stu-ctx --nonce`, `stu-tree --nonce` and the fleet run board's actuals found no supervisor
  on current Claude Code: it writes attachment records ahead of an agent's dispatch prompt, so
  the prompt is no longer the file's first line and the nonce line was never seen (the board
  recorded "actuals: unavailable"). The lookup now reads the agent's first user message within
  the first 40 records. A nonce that appears only in an attachment still does not match, and
  the old layout (prompt on line one) still does. When nothing matches, the error now says how
  many agent files it searched and where.

## 0.2.36

- The seat hook now refuses one dispatch: a `stu:orchestrator` resume with groomed briefs on disk
  that is sent on a model other than sonnet (an omitted `model` inherits opus) with no
  `ESCALATION:` or `OWNER:` line. The refusal tells the dispatcher to resend on sonnet or add the
  line. Measured: 33 such orchestrator dispatches went out on opus over a week, none with a line,
  despite the run skill already calling it a violation. Everything else stays record-only, and the
  hook fails open on any error or unreadable state. `stu-seats report` prints `Dispatches refused`.
  The Codex port has no seat hook, so nothing changes there.

## 0.2.35

- A `direct` row can merge with `--admin`. The new row key `merge_admin: true|false` (default
  `false`) makes the merge gate's own merge pass `gh pr merge --admin`, for an owner whose base
  branch requires an approval they cannot give their own PR. It is the owner's standing authority
  to bypass the base branch's rules; every gate row still has to pass first. `stu-env` prints it
  as `MERGE_ADMIN` and refuses it (exit 3) on any merge mode but `direct`. `stu-forge merge-at`
  and `stu-fleet lock merge-at` take a new `--admin` flag; `arm` does not, since an auto-merge
  waits for the rules that `--admin` skips.
- The run's objective template now says that in a family of two or more rows every unit ID is
  written `<repo>#<n>` or `<repo>:<slug>`; `stu-run-check` rejects a bare `42` there.
- Documented that `stu-forge visibility` prints `VISIBILITY <public|private>` and then `OK`, so a
  caller compares the word, not the whole output. The output is unchanged.

## 0.2.34

- Extra gate rows and after-pass steps can use placeholders. A row's `run:` and a step's `run:`
  and `check:` may name `{pr}`, `{sha}`, `{slug}` and `{base}`; the merge gate fills them with
  the new `stu-env fill`, so a row that asks an outside service about the PR no longer has to
  find the PR and SHA itself. An unknown `{word}`, `{pr}` on a branch dispatch, or a value that is
  not a plain number, SHA, slug or branch name fails the row (or the step) rather than running
  the command. A placeholder written another way (`${pr}`, `{ pr }`, `{{pr}}`) is refused too,
  since it would reach the command unfilled; any other `${VAR}`, awk's `{ print }` and a regex
  count like `a{2}` are left alone.
  **Upgrading:** filling now applies to every existing extra-row `run:` and after-pass `run:` and
  `check:`, so one holding a bare `{word}` (awk's `'{print}'`, jq's `'{name}'`) now fails where it
  used to run. Move such a command into a script. `{print $1}` and `${VAR}` are unaffected.
- An extra gate row can hold a PR for a human instead of failing it. The new optional key
  `hold: exit <n> | contains <text>` names a second outcome: when `pass` does not hold but `hold`
  does, and every other row passes, the gate hands the PR to the owner exactly as report-only
  does (`HUMAN_MERGE:`, the row and its output in `REASON`), whatever the row's merge mode. The
  orchestrator relays it as the new `HUMAN_MERGE_IDS` field, which `stu-run-check` accepts on a
  direct or label-handoff row and closes like `PASSED_IDS`. A row that matches neither still
  fails the gate, and so does a hold on a label-handoff row whose label also gates CI (CI has not
  run there, and applying the label would arm the merge). A held PR closes its unit without merging, also under `completion: merged`, and
  `when: pass` after-pass steps run on a held PASS as they do on report-only.
- `stu-run-check` no longer warns on Python 3.13 and later (a positional `maxsplit`), which broke
  four checks there.

## 0.2.33

- Experimental: the observation ledger can live in kata. A new family-only config key,
  `ledger_backend: files | kata` (default `files`), with `ledger_kata_project` naming the kata
  project (default: the stu project name). Every seat now records ledger entries through the new
  `stu-ledger` command (`stu-ledger add --title ... --seat ...`, body on stdin), which prints
  `LEDGER: <ref>`. With `files` nothing changes for an owner: entries are still one file each in
  `RUN_HOME/ledger-inbox/`. With `kata`, each entry is a kata issue labelled `ledger`; a look-alike
  title is refused (exit 5) so the seat adds to the existing entry instead; a kata that cannot be
  reached falls back to an inbox file, so no entry is lost. `/stu:fix-campaign` reviews a kata
  ledger with `stu-ledger list`, `drop`, `promote` and `keep`, and `keep` counts the reviews an
  entry has survived. The fleet sweep counts open kata entries, `stu-ci-wait` records flaky reruns
  through it, and the groomer return's `LEDGER:` line accepts `project#id` refs.
- In kata mode, a fallback file (an entry written while kata was unreachable) shows in
  `stu-ledger list` as its path and takes `drop`, `promote` and `keep` like any entry: `keep`
  records it in kata. `stu-ledger` resolves `RUN_HOME` from the repo (or `--repo`); outside a git
  repository it needs `--inbox`, and refuses rather than writing to an unreviewed directory.
  A dropped or promoted fallback file keeps the reason or issue link appended to it; a symlink
  in the inbox is refused rather than followed.

## 0.2.32

- `/stu:run` started mid-conversation coordinates instead of supervising. When the session already
  holds a conversation (a design or planning discussion, or a compaction summary), or the owner
  says to proceed with implementation using stu, the session writes the objective with what the
  conversation decided, runs the new `stu-fleet program new --objective <path>` for a one-run
  program, and follows the fleet skill: a background `stu:supervisor` does the work, and the
  session settles, relaunches and brings the owner only what needs them. It no longer stops at
  startup on the conversation's size or ends with a `/stu:run` or `/stu:settle` line to paste. A
  `/stu:run` that opens a fresh session is unchanged.
- The fleet coordinator asks for `/compact` at the hard context band and keeps working, instead of
  handing off to a fresh coordinator session. At the soft band it keeps its handoff current.

## 0.2.31

- Seats dispatched off their model row are recorded, never blocked. A seat on a model other than its
  routing-table row now opens its prompt with `ESCALATION:`, `OWNER: <your words>` or `DEEP-PASS:
  <the read>`; a model rule in an objective covers only the seat types it names ("Opus for
  judgment" no longer reaches implementers). A new hook logs every `stu:*` dispatch, its model and
  line kind to `<run home>/runs/seats.jsonl`, and `stu-seats report [--since <iso>] [--session <id>]`
  summarises it (`NO LOG` when there is none). A run's morning line adds `Seats off-table: n (no
  line: m)`; the fleet board does not carry it yet.
- A PR is readied before the merge gate sees it: whoever opens it checks, with the project's
  `review-evidence` commands, that every commit has a finished review and every declined review
  finding is in the PR body, and fixes either, instead of letting the gate fail and be re-run.

## 0.2.30

- Fleet from plain words, with a check before launch. `/stu:fleet #123, #124, quota cap 60%` now
  runs the new `stu-fleet program new`, which reads each issue (new `stu-forge issue-info`), writes a
  program and one objective per issue, and marks any default limit as a default. A run whose Runs line
  carries `| check: #<n>` is first checked by a `stu:verifier` (new board states `check` and
  `checking`, `board check-start`, `board checked`): a held or fixed issue is reported once as
  `Not started:` and can be started with one word. Nothing from an issue body reaches an objective.
  An objective written for a run, never run before, starts at cycle 1 with no premise check.
  A check obeys `Stop at:` and the cycle budget; `board requeue` refuses a run stopped at its check;
  an owner drop reports as `Not started: #n (dropped by you)`; `program new` names an unreadable
  program, refuses a same-day objective for an issue and a run directory that already holds files.

## 0.2.29

- Fleet sweep closes finished issue epics and reports unfiled issues. Set the new `epic_label` Stu
  config key (and optionally `issue_project`, the board new issues belong on) to turn it on. An open
  epic whose sub-issues are all closed, with nothing moving on it for 6 hours and no `keep-open`
  label, gets a comment and is closed as completed (at most 10 a sweep); the report says
  `Epics closed: #a, #b` so you can reopen one. Open issues from the last 7 days with no parent epic,
  or off the board, are reported once as `Unfiled issues: <n>`. New `stu-forge` verbs: `epics`,
  `unfiled`, `epic-close`. Reopening a closed epic, or labelling it `keep-open`, keeps it open for good:
  the sweep never closes an epic a person reopened or one it has already commented on. Each epic is read
  again just before it is commented on, and closes as not planned when no sub-issue was completed.

## 0.2.28

- Fleet wave cleanup. `stu-fleet report` starts `stu-fleet sweep` in the background at most hourly.
  The sweep removes the worktrees that a finished run's handoff lists once their PR has merged and
  every safety test passes (never forced, no prune, no branch deletion), and tells the owner, once
  each, about stuck PRs, a growing ledger inbox, worktrees it kept and a cleanup that keeps failing.
  Below the `Disk floor:` it runs the new `cleanup_command` Stu config key; `cleanup_disposable`
  names more ignored directories a removal may delete (an ignored file always keeps the worktree). `stu-forge pr-info` reads a PR's state and head.

## 0.2.27

- Fleet quiet report. The fleet coordinator now tells the owner only what the new `stu-fleet report`
  prints: units that landed, ready, or finished another way, runs done, limits (each once), and a
  numbered `Open for you` list whose `Q<n>` numbers are permanent. With nothing new it says nothing.
  The wave report and five-line status are gone. `report --sent <id>` confirms a message after it is
  sent, so a crash repeats a message rather than losing one; `stu-fleet ask add|close` records an
  ask the board does not list. `stu-fleet next` no longer prints `notice:` lines: limit notices come
  from `report`. State is `<program>.report.json`; a run it does not know is taken as a silent
  baseline. `answer` refuses `accept`, `reverse` or `talk about` with a `Q<n>`.

## 0.2.26

- Fleet standing limits. A fleet program takes four optional headers: `Quota cap:` and `Fable cap:`
  (percent of the week's usage), `Models:` (`supervisor`, `judgment` and `fallback` models) and
  `Disk floor:`. `stu-fleet next`, `board relaunch` and `board judgment` apply them at every start,
  relaunch and judgment dispatch, so the owner says a rule once instead of restating it. At the quota
  cap or below the disk floor, new work is held (live supervisors finish); at the Fable cap `fable` and `inherit`
  seats use the fallback model; a failed quota reading carries on with one notice. `next` prints the
  model on every start, relaunch and judge line. `stu-fleet board set-limit` changes a header. The
  quota is read by the new `quota_command` Stu config key, and each reading is logged to
  `<program>.limits.log`.

## 0.2.25

- Fix: a merge gate could label or merge a PR under a merge hold, even with the merge lock on, when
  the hold was set and its revoke-only pass finished between the gate taking the lock and acting.
  The gate now acts through the new `stu-fleet lock arm` and `stu-fleet lock merge-at`, which re-read
  the hold and the lock and run the forge write in one locked step. `stu-fleet hold set` now waits
  for a write in progress, at most 100 seconds; then it fails, says the hold was not set, and how
  to find the write that is holding it. `lock take` prints a token that acting and a gate's own release need,
  so an overtaken gate cannot act on, or release, the lock a later gate took on the same PR. A
  gate cannot release its lock while the outcome of its forge write is unknown (a killed or timed-out
  command); re-gating or a revoke-only dispatch on that PR settles it. With the lock off, the hold is re-read the same way.
  Known gaps, in `docs/design-rationale.md`: any forge `ERROR` (including a dropped connection after
  the write reached the forge) counts as a definite failure and lets the lock go, and the label-gone
  grace can free a lock while a write whose gate and `stu-forge` were both killed is still running.

## 0.2.24

- The fleet coordinator never messages a supervisor. `board launch` and `board relaunch` refuse (13)
  while the previous supervisor's tree is still live, with no override. New `board set-cap` and
  `board set-budget` change a run's cycle cap or the program's cycle budget under the board locks,
  refused below what is already used, and only on the owner's explicit yes. `start` asks the cap
  question before launch when fewer cycles remain than units outstanding.
- New `stu-deadline`, a wall-clock timer. Liveness deadlines use it instead of `sleep`, so a
  sleeping laptop no longer stretches one.
- The fleet coordinator measures its own context with `stu-ctx` and hands off at 120k. A supervisor
  writes its return to a fixed path that the coordinator archives with `cp`, never retyping it.
  `stu-tree --root` and `--nonce` find a supervisor in any session, and fail on none or several.
  With no run live, the coordinator works its carried items.
- Fix: a cycle that only parked questions no longer trips the non-convergence guard. `board
  relaunch` states the fresh cycle cap and budget it gives, and the supervised stop condition 10
  wording is corrected.
- The fleet coordinator ends every message that leaves something for the owner with one numbered
  `Open for you` list, asking only the first item (with its recommendation) and listing the rest
  by title.
- The coordinator passes the owner's words to `answer`, `board verdict` and every dispatch
  unchanged. A letter choice maps to the option's own text, a keyword collision goes back to the
  owner to reword, and an answer applies only to the question it answers; an ambiguous reply is
  asked about.
- A design verdict that answers a unit parked in a run now reaches that run: the coordinator adds
  `PRE-ANSWERED: <unit id> <VERDICT.md path>` to the next settler draft dispatch, and the settler
  drafts that item as answered by the owner, marked `[owner-answered]`.
- The coordinator shows a program line only after `stu-fleet program check` passed on a scratch copy
  holding it.
- Fix: `ci_wait_test` clears `STU_CONFIG`, so an exported config cannot leak into the test.

## 0.2.23

- An unanswered questions-file entry on park-or-decide row 2-6 now holds its unit: it stays in
  `PARKED_IDS`, no merge gate is dispatched for it, and it is in no closing or arming field until
  `/stu:settle` answers and unparks it. The orchestrator may build the PR ahead and resumes from it
  after the unpark. `stu-run-check` reads the run's questions file and blocks a held unit that is
  armed (a gate field or `AFTER_PASS_FAILED`) or not parked (`owner-question-not-held`), and a
  question heading that names no unit (`owner-question-unreadable`). A missing row holds, and
  splitting a held unit is blocked. The check detects after the cycle, it does not prevent: on a
  block the supervisor disarms the PR with `stu-forge disarm`, and a merge already made goes to the
  owner. There is no "non-blocking" owner question.
- New family-only config key `owner_hold` (`owner-only`, default; `any-question`; `none`, the old
  behaviour), exported by `stu-env` as `OWNER_HOLD`.
- Fix: a settle reset a run's cycle count, so a fleet run with `Cycle cap: 2` ran three cycles
  across one settle. Resume now continues from `Cycles used:` in every run state except
  `fleet-relaunch`. Outside a fleet the owner raises `Cycle cap:` to grant more; inside one a cap-hit
  run can still be relaunched, and `fleet-relaunch` gets a fresh cap bounded by the cycle budget. `stu-fleet`'s `resume_count`
  follows the same rule.
- `stu-fleet brief` heads each run with the program's run slug (the one `answer` takes), not the
  settler's run-directory slug, says `1 ruling` for one, and builds the single-run `Answer:`
  example from the brief's own item numbers.
- The groomer writes only its report, the objective it feeds, filed issues and ledger-inbox files,
  never stray copies of its return block, and marks a program or scope instruction in an
  objective's rulings `(by: program)`, never `(by: owner)`. `(by: program)` joins the provenance
  marks in the handoff format.
- `docs/fleet-design.md` records an open problem: two runs that share a file can each finish
  `completion: ready` while the second PR goes CONFLICTING after the first lands, unnoticed.

## 0.2.22

- Fix: a run that finished every unit but whose handoffs carried `[skim]` decisions was marked done
  on the fleet board and its decisions were never shown to the owner. Its return now says
  `NEXT: settle` (the check requires it whenever `RUN-STATE` starts with `stopped`), the run skill
  prints the `/stu:settle` line for it, and the fleet settle loop accepts a run with no parked
  questions. When the owner's answer leaves no unit outstanding, parked or waiting, `board settled`
  ends the run as `done` (last line `done <slug>`) instead of requeuing it for a cycle that would do
  nothing.
- `board show` prints an indented `wait: fed by <job> (<state>)` line under a queued run that is
  waiting for a groom or audit job. The stored board line is unchanged.
- The fleet skill gives the exact dispatch lines for the groomer, designer and settler, copied from
  the agent files, and a content-lint check keeps the two in step.
- Returns the coordinator saves now live under `RUN_HOME/runs/<program name>/<slug>/`, so two
  programs that reuse a slug cannot collide.
- Removed an older duplicate `cmd_program` and `find_run` from `stu_fleet.py` (the later ones
  already won).

## 0.2.21

- New `stu:designer` agent: one decision-ready design round. It writes one question, two to four
  options (one recommended) and something to look at (rendered images when the project guide names
  a way to render, else a text-wireframe spec) under `OUTPUT/round-<n>/`, reads the owner's latest
  `VERDICT.md` entry as binding direction, checks claims with a verifier, and stops. Its context
  band is 120k/160k.
- The designer return's `OUTPUT:` is the job's OUTPUT directory (where `VERDICT.md` lives), not the
  round directory, so the owner's verdict stays where the next round reads it.
- The turn guard now watches the designer and the settler with a 120-turn backstop (the designer's
  context band was previously dead without a turn-budget row).
- `board judged` rejects a groomer or designer return whose `OUTPUT:` is not the job's program-line
  `output:` (exit 1, BLOCKED, job stays live). A designer's must equal it; a groomer's report may sit
  inside it.

## 0.2.20

- New `stu:groomer` agent, the second judgment seat. `KIND: groom` turns an audit report, epic or
  ledger batch into verified issues (filed only under the filing test, otherwise dropped or written
  to the ledger inbox) and, when it feeds a run, writes that run's objective at a new path.
  `KIND: audit` tries to break a stated invariant and reports what was tried, what held and what
  broke. It writes its report as it goes, returns `SPLIT` for an oversized scope, and carries
  context bands of 120k/160k in the turn guard. Codex: fleet is still not bound.

## 0.2.19

- The fleet board now tracks judgment jobs. Each line under `## Judgment work` gets a job line
  (queued, live, verdict, owner or done), and `stu-fleet next` prints `judge <slug>` for a queued
  job, `owner job ...` when a job needs the owner or judgment work is paused, and `verdict job ...`
  when a design round waits for an answer. `feeds: <run>` now means the job writes that run's
  objective: the run waits (`wait <run> — fed by <job>`) instead of failing the program check.
- New `stu-fleet board judged` (folds a groomer or designer return), `board verdict` (writes the
  owner's answer to the round's `VERDICT.md`), and `--job` forms of `board requeue` and `board idle`.
  A usage-limit return pauses all judgment jobs until the owner lifts it with `board requeue --job`.
- Groomer and designer return blocks are defined in the handoff format, and `stu-run-check` has
  `--groomer-return` and `--designer-return` to check them. The groomer and designer agents
  themselves are not built yet.

## 0.2.18

- `/stu:fleet` now runs the settle brief loop. A run in `settle` gets a `stu:settler` draft, the
  drafts of a wave go to the owner as one brief, the owner's one-line answer goes through
  `stu-fleet answer`, the settler writes the rulings, and `stu-fleet board settled` applies the
  scoreboard changes and requeues the run. An `add` that `board settled` refuses is sent to `/stu:settle`.
- The settler's `SCOREBOARD-TODO:` lines are `unpark`, `drop` or `add`, and it no longer emits a
  `Run state` line. A write dispatch on a partly written draft skips items already answered.

## 0.2.17

- `stu-fleet` now carries a stopped run's settle through to the next launch. `board draft` records
  the settler's drafted return against a run in `settle`; `next` then says `brief <slug>`; `brief`
  prints every draft as one owner brief, hiding items already written; `answer` splits the owner's
  one-line reply per run and checks the item numbers; `board settled` takes the settler's written
  return, moves unparked and dropped units on the scoreboard itself, writes the `Run state:` line,
  and requeues the run once nothing is left unanswered. A new unit the owner asks for is refused
  there and stays with the interactive `/stu:settle`.
- A `SCOREBOARD-TODO:` line from the settler is now exactly `unpark <id>`, `drop <id>` or
  `add <id> — <one line>`; the settler no longer returns a `Run state` line.
- The board line gains `draft:` and `written:` after `out:`. A 0.2.16 board reads as none and gains
  the fields on its next write.

## 0.2.16

- `/stu:fleet` now acts on what `stu-fleet` decides: it launches with the nonce `board launch`
  prints, runs `board relaunch` for a `relaunch` line, stops an idle supervisor and then runs
  `board idle`, sends limit and loop-guard `owner` lines and `notice:` lines to the owner, runs
  `board judgment` before any groom, audit or design dispatch, and adds `stu-fleet actuals` to the
  wave report. The "not built yet" list shrinks to the settle brief loop, the groom, audit and
  design seats, and Codex.

## 0.2.15

- The fleet board now records actuals. `board record` and `board idle` read the launch's
  supervisor tree from the agent transcripts (found by its launch nonce in any session) and add
  its agent count and output tokens to the run line as `agents: <n> | out: <n>`, cumulative across
  launches; the fleet line carries the totals. A board from 0.2.14 reads as 0 and gains the fields
  on its next write. When the transcripts cannot be found, or the nonce matches zero or several
  agents, the command prints `actuals: unavailable — <reason>` and still succeeds.
- Each of those commands also appends one JSON line per launch to `<program>.actuals.jsonl`, with
  turns and output tokens by seat and model.
- New `stu-fleet actuals PROGRAM` (read-only) prints, per run and for the fleet, launches, agents,
  output tokens, a seat/model table, and each `stu:` seat's share of turns off its routed model.
  `spend` adds `agents` and `out`. Actuals are a report; the cycle budget stays the only limit.

## 0.2.14

- `stu-fleet` now decides relaunches and enforces limits. `next` prints `relaunch <slug>` for a run
  whose supervisor stopped with units left, and turns any start or relaunch into an `owner` line
  once the cycle budget is spent or the program's `Stop at:` has passed. A live run is never
  stopped by a limit. Each limit prints one `notice:` line at 80% and at 100%, once per program.
- New `board idle` (for a supervisor that went quiet and was stopped without returning),
  `board relaunch` (re-checks the limits under the lock, writes `Run state: fleet-relaunch <date>`
  into the objective, then launches), and `board judgment` (counts one groom, audit or design job
  against `Judgment jobs:`). `spend` now reports judgment jobs, `Stop at` and each run's dry count.
- A loop guard, always on: two launches in a row that close no unit stop the relaunching and send
  the run to the owner.
- Each launch gets a nonce, printed last by `board launch` and `board relaunch`, for the
  coordinator to put in the supervisor's `STU-SUPERVISED:` line.
- A Runs line takes `| lanes: <n>`; an overnight objective must declare it. The board lines gain
  `closed`, `dry` and `nonce` fields and a final `fleet` line; boards from 0.2.12 still read. An existing program with an overnight
  run fails `program check` until its Runs line adds `| lanes: <n>`.

## 0.2.13

- New experimental skill `/stu:fleet <program path>`. It runs several objectives from one
  coordinator session: it checks the program with `stu-fleet program check`, stops when the
  program's `Merge lock:` disagrees with the config's `merge_lock`, then loops on `stu-fleet next`,
  launching one supervised run per `start` line, recording each supervisor's return on the board,
  and listing everything that needs the owner. It reads board lines and return blocks only.
- Not built yet, and the skill says so: relaunching a stopped supervisor, enforcing the cycle
  budget and the loop guard, and the settle brief loop. `spend` reports at each wave and enforces
  nothing. A run that needs more lanes than the cap goes to the owner instead of starting.
- The fleet skill names Claude tools only inside its "Runtime binding" section, and the content
  lint now fails if one appears anywhere else in it. The Codex adapter does not render the skill,
  and a test pins that, so `fleet: not bound yet` stays true.
- The fleet design now says the program's `Merge lock:` line is checked against the config and
  never overrides it.
## 0.2.12

- `stu-fleet` can now read a fleet program file. `stu-fleet program check <program>` validates it
  (header lines, runs, judgment work) and prints a one-line-per-field summary, or one `BLOCKED`
  line per problem: a missing owner or settle mode, a bad number or time, an objective that is not
  an absolute existing path, a run whose objective has no `Cycle cap:` line, an unknown or circular
  `after:`.
- The program file's `## Fleet board` section is the board, one line per run with its state,
  fleet-cumulative cycles, launches, the count the current launch resumed from, last handoff and
  last stop. Only `stu-fleet` writes it, under a lock and by atomic replace, and never touches
  anything outside that section. `board show`, `launch`, `record` and `requeue` read and move it:
  a live or done run is never launched, a return is checked with the same validator as
  `stu-run-check --supervisor-return` before its cycles are counted, and a negative cycle delta is
  refused rather than clamped. A board line that names no run, or is malformed, is an error.
- `stu-fleet spend <program>` reports cycles and launches per run and the fleet's cycle budget (the
  program's `Cycle budget:`, or by default the sum of the runs' caps). It reports only; enforcement
  and judgment-job counting come later, and the output says so.
- `stu-fleet next <program>` says what to do for each run (`start`, `wait` with the reason,
  `settle`, `owner`, `relaunch`, `live`, `done`), then the merge hold and the live lane count. It
  first releases a merge lock whose PR has merged, closed or lost its label.
- New family-only config key `fleet_max_lanes` (positive integer, default 4, no ceiling), exposed by
  `stu-env` as `FLEET_MAX_LANES`. A program's `Max live lanes:` overrides it.

## 0.2.11

- The content lint that checks every repo-scoped `stu-env` call in `agents/` carries `--repo` now
  reads the full list of family-only sections. It used to read only the first line of that list,
  so `judgment-model` counted as repo-scoped and a correct call without `--repo` would have failed
  the lint. A new check fails if any section the config template calls family-only is missing from
  the set the lint reads.

## 0.2.10

- New `stu:settler` agent, the first judgment seat. Given a stopped run's objective in draft mode,
  it drafts a ruling for every unanswered question (a plain-language question, a recommendation, a
  "reverses if" line, any deploy precondition, which park-or-decide row it falls on, and flags),
  has a `stu:verifier` check each one against the project guide and the code on the base branch,
  saves the draft to the run's `settle/` folder, and returns one brief the owner answers in a line:
  `fine`, `reverse 2, 5` or `talk about 3`.
- In write mode it takes the owner's line and does the ruling writes only (settle step 5a): an
  accepted ruling is marked `(by: settler; owner-approved <date>)`, a reversed one is written as
  the opposite and marked `(by: owner)`, and a deploy precondition goes to the merge hold. It never
  touches the scoreboard; it hands back `SCOREBOARD-TODO` lines for the dispatcher to do.
- Rows 2 to 6 of park-or-decide, a possible stop-condition-2 disagreement (which implies
  `owner-only`), and any reversal of an earlier ruling are always flagged for the owner. Bare `fine`
  covers only unflagged items and items flagged only `owner-only`; a `reversal` or `sc2-candidate`
  item, or one whose verifier verdict is not `HOLDS` (verdicts now include `PARTIAL` and
  `UNVERIFIED`), needs an explicit `accept <n>` in the answer line, which is now
  `fine | accept 2 | reverse 2, 5 | talk about 3`. The return check also rejects a brief line that
  omits a flag its `R` line carries.
- The settler's return is a fixed block, defined in the handoff format and checked by a new
  `stu-run-check --settler-return FILE` mode. The settle skill gains a short "Drafting by
  `stu:settler`" section; the interactive `/stu:settle` path is unchanged. The run skill's routing
  row now lists the settler as built. Codex: fleet is still not bound.

## 0.2.9

- `/stu:run` now has a supervised mode for a fleet coordinator: a run whose prompt carries a
  `STU-SUPERVISED: <nonce>` line never asks the owner anything and ends with a fixed return block
  (`STU-RUN`, `RUN-STATE`, `STOP-CONDITION`, `CYCLES`, `PARKED`, `NEXT` and the rest). A table maps
  each stop condition to what should happen next: settle, relaunch or the owner.
  `stu-run-check --supervisor-return PATH` validates the block. New agent `stu:supervisor` runs it
  as a background subagent, with a 1-hour prompt cache like the orchestrator; it takes its
  launcher's model.
- New `stu-tree` lists a subagent's live descendants by parent id. The run skill uses it for its
  deadline-timer tree check, the "is it still running" answer and the restart idle test, in place
  of `ListAgents`, which does not exist inside a subagent.
- `stu-ctx --nonce <n>` measures a subagent's own transcript, found by a `STU-NONCE` or
  `STU-SUPERVISED` line in its prompt, instead of the root session's. Every orchestrator dispatch
  now carries a fresh `STU-NONCE` line. Zero or several matches is an error, never a fallback.
- New run state `fleet-relaunch <date>`, written only by a fleet coordinator. A run resuming from
  it starts its cycle count at `0/<cap>`, and `/stu:settle` treats it like `settled`.

## 0.2.7

- `/stu:settle` now writes its results in two named parts. Ruling writes (the answers, the
  rulings, what the owner reviewed, and any deploy precondition, which goes to the merge hold with
  `stu-fleet hold set` rather than a notes file) are safe for a settler agent to do. Scoreboard
  writes stay with the settle session itself, or the fleet coordinator, and are never done by an
  agent that drafted rulings.
- Every line under `Rulings already given` now ends in a mark saying who ruled: `(by: owner)`,
  or `(by: settler; owner-approved <date>)`. A later reversal names the ruling it reverses. Old
  lines with no mark read as the owner's. Nothing parses these lines, so older runs are unaffected.
- The settle skill lists what is always the owner's: reversing any ruling, deciding whether a
  question is a stop-condition-2 disagreement, and promoting ledger entries.

## 0.2.6

- New family-only config section `judgment-model`: one model (a runtime alias such as `opus` or an
  exact model ID) for the judgment seats that later fleet work adds (settler, groomer/auditor,
  designer). Empty means `opus`. A repo row cannot override it.
- The run skill's routing table gains one row for judgment seats, reading that section. The
  coordinator and supervisor never read it, and a seat that falls back to a lower model on a
  usage limit may only draft, never auto-apply.
- The content lint now checks the judgment row exists and that no agent or skill names a literal
  Claude model ID.

## 0.2.5

- New `stu-fleet` helper keeps one merge hold and one merge lock in a single file under the run
  home. `stu-fleet hold set --reason ...` makes every merge gate refuse to label or merge until
  `hold clear`; it also prints the one armed PR, if any, that must be disarmed. The lock lets only
  one PR sit between label and landing at a time, taken and released through `stu-fleet lock`.
- The merge gate checks the hold (and, with the new `merge_lock: on` config key, takes the lock)
  immediately before it labels or merges, and releases the lock when it confirms the landing. A
  refused gate returns `GATE: FAIL` with a `fleet-hold:` or `fleet-lock:` reason, which the
  orchestrator and supervisor treat as "try again later", not a failure or a stop.
- The gate gains a `revoke-only` dispatch that disarms one PR without evaluating it. `merge_lock`
  defaults to off for plain runs; a fleet program will turn it on. Codex notes `fleet: not bound yet`.

## 0.2.4

- A run no longer stops at startup just because the repo's config file is behind the base branch
  in the main checkout. When the checkout only lags (no local edits), the run prints one note
  naming the file and the base-branch commits it is missing, then goes on; every agent of the run
  reads the same file, so the run stays consistent. A config that is ahead, diverged, or edited
  still stops. A run whose objective names a repo row the on-disk config lacks still stops on the
  "no repo row matches" error.

## 0.2.3

- A label-handoff unit under `completion: ready` now closes on a landed `MERGED_IDS` entry as well
  as on `READY_IDS`. When the auto-merge actor merges the PR before the merge gate returns, the gate
  reports `LANDED:` rather than `READY:`, and the checker used to block that unit as the wrong field
  so it could never close. The landed sha is verified on the base exactly as on a direct row; a sha
  that did not land is still blocked.

## 0.2.2

- Every command stu hands the owner to paste (`/stu:settle`, the `/stu:run` that resumes a run,
  the first `/stu:run` after `/stu:init`) prints alone on its own line, under a short lead-in such
  as `Next up, settle in a new session with:`, so a triple-click copies exactly the command. The
  old `Next: ` prefix and trailing note are gone, and the content lint keeps them out.

## 0.2.1

- A `fix-when-touched` record's `resolve:` command can use `{pr}` (the unit's PR number, digits
  only) and `{sha}` (the unit's head commit SHA when resolve runs, full length) next to
  `{finding}`. Both are optional; a record that omits them is unchanged. If the record uses one
  and the orchestrator has no value for it (the unit has no PR yet), it does not run the command,
  reports the finding as unresolved, and never passes the literal placeholder.

## 0.2.0

- Add a separate Codex package with four skills, native nested-agent runtime bindings, session-specific context telemetry and advisory child budget hooks. Shared safety contracts remain canonical.
- Recognize Codex agent pushes and protect approval files through Codex patches, moves and aliases. Preserve the existing Claude hook declarations and runtime contracts.
- Use the existing shared config paths in both runtimes without changing Claude lookup, and add a shared `make test` entry point.


## 0.1.4

- `stu:orchestrator` writes its prompt cache with a 1-hour TTL (`experimental: cacheTtl: 1h`
  in its frontmatter), so a wait of 5 to 60 minutes on its children reads its context instead
  of rebuilding it. Every other role keeps the 5-minute default, and the content lint fails if
  another agent takes the key. Rationale, measurements and limits: `docs/design-rationale.md`,
  "Cache TTL".

## 0.1.3

- `stu-run-check` accepts `READY_IDS` for a unit still in `REMAINING_IDS` on a label-handoff row
  under `completion: merged`, as the run contract asks: the entry is checked as a labelled PR and
  the unit prints `OPEN ready-labelled:<slug>#<pr>,auto-merge-<on|off>` until `MERGED_IDS`
  records its landing. A `CLOSED_IDS` entry backed only by it is `BLOCKED
  tracking-field-does-not-close`, and a tracked unit outside `REMAINING_IDS` is `BLOCKED
  tracked-not-remaining`. Before-push, direct and report-only rows still reject it.

## 0.1.2

- The handoff format says run folders hold reports, briefs, logs and handoffs, never build products,
  derived data or source copies.
- The orchestrator no longer waits for CI before the gate on a label-handoff row where the merge
  label also gates CI; the CI evidence is read at the gate's confirm dispatch.
- `stu-run-check` reads a unit in both `CLOSED_IDS` and `MOVED_IDS` as CLOSED, not `OPEN moved`.

## 0.1.1

- `stu-run-check` blocks a return that lists an ID in `REMAINING_IDS` or `PARKED_IDS` and also in
  `CLOSED_IDS` or its row's closing field (`BLOCKED closed-but-remaining`), so a passed unit is
  closed in the cycle that passed it rather than one cycle later.
- The orchestrator puts an ID whose closing field it relays in `CLOSED_IDS`, never in
  `REMAINING_IDS`.
- A gate return saved in an earlier cycle may be relayed only when the unit's head is verified
  unchanged at the gate's sha in the current cycle.

## 0.1.0

- First release as a Claude Code plugin: install with `claude plugin install stu@keavi`.
- Skills `/stu:run`, `/stu:settle` and `/stu:fix-campaign`, and six agents namespaced `stu:`.
- `/stu:init` writes a per-repo config, kept in the repo or in `~/.stu/<project>/`, in place of
  hand-edited `PROJECT-SPECIFIC` blocks.
- The turn guard ships as a plugin hook, with a native `maxTurns` backstop on the
  orchestrator (190) and implementer (220).
- Helper commands on the plugin `PATH`: `stu-env`, `stu-claims`, `stu-ctx`, `stu-ci-wait`,
  `stu-approve`, `stu-forge`, `stu-pre-push`, `stu-run-check`, `stu-verify`.
- `stu-verify --retry` re-runs a failed commit's verification once; the merge gate uses it for a
  suspected flake and treats a second failure as final.
- In a headless session the supervisor relays a nested agent's completion to the orchestrator
  that dispatched it, without reading the agent's result.
- Multi-repo families: a `## repos` table with `### <name>` rows and `## <id> @<name>` sections,
  and merge modes `direct`, `label-handoff`, `report-only` and `direct-push` per row.
- New config keys: `host`, `initial_version`, `merge_method`, `ci_timeout`, `ci_triage_command`,
  `ci_triage_wait`, `ci_no_rerun_branch_prefix`, `ci_gate_source` and `ci_skipped_is_success`.
- The publish guard: a git `pre-push` hook on public and before-push repos (its approval rule
  applies to Claude Code pushes only; the leak scan applies to every push), and a `PreToolUse`
  hook that protects the approvals file.
- Minimum Claude Code version 2.1.310; macOS, Linux and WSL.
