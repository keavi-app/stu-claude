#!/usr/bin/env bash
# Content lint: no unresolved {{PLACEHOLDER}}, no kit-era paths, no unprefixed agent or
# skill names anywhere in the plugin's instruction text.
cd "$(dirname "$0")/.." || exit 1
fails=0
none() {  # description, then grep args; passes when grep prints nothing
  local desc="$1"; shift
  local out; out=$(grep -rnE "$@" 2>/dev/null)
  if [ -n "$out" ]; then
    echo "FAIL $desc"; printf '%s\n' "$out" | head -40 | sed 's/^/    /'
    echo "    ($(printf '%s\n' "$out" | wc -l | tr -d ' ') hits)"; fails=$((fails + 1))
  else echo "ok   $desc"; fi
}
none "no {{PLACEHOLDER}}" '\{\{[A-Z_]+\}\}' skills agents scripts bin
none "no .claude/skills/ paths" '\.claude/skills/' skills agents scripts bin
none "no .claude/agents/ paths" '\.claude/agents/' skills agents scripts bin
none "no scripts/ paths in skills/agents (use stu-claims, stu-ctx, stu-ci-wait)" \
  'scripts/(run_claims|ctx|ci-wait)' skills agents
none "no unprefixed subagent_type" \
  'subagent_type: "(orchestrator|implementer|reviewer|merge-gate|scout|verifier|settler|groomer|designer)"' skills agents
none "no unprefixed backticked agent names" \
  '`(orchestrator|implementer|reviewer|merge-gate|scout|verifier|settler|groomer|designer)`' skills agents
none "no /autonomous-run" '/autonomous-run' skills agents scripts bin
none "no bare autonomous-run" 'autonomous-run' skills agents
none "no unprefixed /settle" '(^|[^a-z])/settle([^/]|$)' skills agents scripts bin
none "no unprefixed /fix-campaign" '(^|[^a-z])/fix-campaign([^/]|$)' skills agents scripts bin
none "no python3 run_claims/ctx invocation" 'python3 .*(run_claims|ctx)\.py' skills agents
none "a command the owner copies carries no Next: prefix (triple-click takes the whole line)" \
  'Next: /stu:' skills agents README.md
none "the gate arms and merges through stu-fleet lock, which re-reads the hold (never bare stu-forge)" \
  'stu-forge (arm|merge-at)' skills agents codex
none "no PROJECT-SPECIFIC blocks (answers live in the stu config)" 'PROJECT-SPECIFIC' skills agents
if grep -q 'No pre-gate CI wait where the merge label also gates CI' agents/orchestrator.md
then echo "ok   orchestrator states the label-gates-CI exception"
else echo "FAIL orchestrator states the label-gates-CI exception"; fails=$((fails + 1)); fi

# Config sections: every `stu-env section <id>` in skills/agents has a `## <id>` in the
# template, and every template section is referenced. The template is the closed registry.
TEMPLATE=skills/init/stu.template.md
refs=$(grep -rhoE 'stu-env (section|commands|records) [a-z0-9-]+' skills agents | awk '{print $3}' | sort -u)
heads=$(grep -E '^## ' "$TEMPLATE" | sed 's/^## //; s/[[:space:]]*$//' | sort -u)
check_set() {  # description, then the ids that should be empty
  if [ -n "$2" ]; then
    echo "FAIL $1"; printf '%s\n' "$2" | sed 's/^/    /'; fails=$((fails + 1))
  else echo "ok   $1"; fi
}
check_set "every referenced section has a template heading" "$(comm -23 <(printf '%s\n' "$refs") <(printf '%s\n' "$heads") | grep .)"
check_set "every template heading is referenced" "$(comm -13 <(printf '%s\n' "$refs") <(printf '%s\n' "$heads") | grep .)"
[ -n "$heads" ] || check_set "template has sections" "none found"
# Each section carries its /stu:init question as an HTML comment right under the heading.
uncommented=$(awk '/^## /{id=substr($0,4); want=1; next} want && NF{ if ($0 !~ /^<!--/) print id; want=0 }
  END{ if (want) print id }' "$TEMPLATE")
check_set "every template section opens with an HTML-comment question" "$uncommented"
# Spec H guards. skills/init/stu.template.md holds owner-written config answers, so the
# new checks below skip it; every other file under skills and agents is scanned.
EXCL=--exclude=stu.template.md
none "no literal origin/main" "$EXCL" 'origin/main' skills agents
none "no backticked main or == main used as a branch" "$EXCL" '`main`|== main' skills agents
none "no backticked origin/<branch> (use <remote>/<base>)" "$EXCL" '`origin/[^`]+`' skills agents

# A line starting with gh or $ gh is allowed only inside a fenced block whose first content
# line is "# GitHub example". Fence markers and that line may be indented. Inline mentions
# in prose are ignored.
rawgh=$(find skills agents -type f -name '*.md' ! -path skills/init/stu.template.md | sort | while read -r f; do
  awk -v F="$f" '
    /^[[:space:]]*```/ { if (infence) { infence = 0; exempt = 0 } else { infence = 1; first = 1; exempt = 0 } ; next }
    infence && first && NF { first = 0; if ($0 ~ /^[[:space:]]*# GitHub example[[:space:]]*$/) exempt = 1; next }
    /^[[:space:]]*(\$ )?gh / && !exempt { print F ":" NR ": " $0 }' "$f"
done)
check_set "no raw gh command outside a '# GitHub example' fence" "$rawgh"

# Every backticked `stu-forge <verb>` names a verb in the VERBS table of scripts/stu_forge.py
# (parsed as text; the module is never imported).
verbs=$(sed -n '/^VERBS = {/,/^}/p' scripts/stu_forge.py | grep -oE '^    "[a-z-]+"' | tr -d ' "' | sort -u)
[ -n "$verbs" ] || check_set "stu_forge.py VERBS table parsed" "none found"
badverbs=$(grep -rnoE '`stu-forge [a-z-]+' --exclude=stu.template.md skills agents | while IFS= read -r hit; do
  v=${hit##* }
  printf '%s\n' "$verbs" | grep -qxF "$v" || echo "$hit"
done)
check_set "every backticked stu-forge verb is in scripts/stu_forge.py" "$badverbs"

# In agents/, a repo-scoped stu-env section/commands/records call carries --repo. Family-only
# ids come from FAMILY_ONLY_SECTIONS in scripts/stu_env.py, imported rather than grepped: the
# tuple wraps across lines, and a line grep silently dropped every id after the first line.
famonly=$(python3 -c 'import sys; sys.path.insert(0, "scripts"); import stu_env
print("\n".join(stu_env.FAMILY_ONLY_SECTIONS))')
[ -n "$famonly" ] || check_set "stu_env.py FAMILY_ONLY_SECTIONS parsed" "none found"
# Every section the config template calls family-only must be in the set the lint reads.
famgap=$(for id in completion-mode stop-condition-2 deep-pass-model judgment-model; do
  printf '%s\n' "$famonly" | grep -qxF "$id" || echo "$id"; done)
check_set "the lint's family-only set holds every family-only section" "$famgap"
norepo=$(grep -rnE 'stu-env (section|commands|records) [a-z0-9-]+' agents | grep -vF -e '--repo' | while IFS= read -r hit; do
  id=$(printf '%s\n' "$hit" | grep -oE 'stu-env (section|commands|records) [a-z0-9-]+' | head -1 | awk '{print $3}')
  printf '%s\n' "$famonly" | grep -qxF "$id" || echo "$hit"
done)
check_set "repo-scoped stu-env calls in agents carry --repo" "$norepo"

# Required tokens: relay keys in the run skill and orchestrator, gate outcomes in the gate.
need() {  # file, tokens...
  local f="$1" t miss=""; shift
  for t in "$@"; do grep -qF -e "$t" "$f" || miss="$miss$f: missing $t"$'\n'; done
  printf '%s' "$miss"
}
missing=$(need skills/run/SKILL.md PASSED_IDS HUMAN_MERGE_IDS TAGGED_IDS AFTER_PASS_FAILED WAITING_IDS APPROVAL_IDS
  need agents/orchestrator.md PASSED_IDS HUMAN_MERGE_IDS TAGGED_IDS AFTER_PASS_FAILED WAITING_IDS APPROVAL_IDS
  need agents/merge-gate.md HUMAN_MERGE HUMAN_PUSH 'TAG:' 'AFTER_PASS:')
check_set "relay keys and gate outcomes are present" "$missing"

# A waiting merge command is "not yet" to every reader, and the gate never merges around the command.
missing=$(need agents/merge-gate.md 'merge-wait:' 'stu-fleet lock merge-row <name> --pr' 'OWNER <reason>' \
    'WAITING <reason>' 'stu-fleet lock gated --slug' 'never merge another way' \
    'merged before the gate passed it'
  need agents/orchestrator.md 'merge-wait:' 'merged before the gate passed it' \
    'Nor is one with a `HUMAN_MERGE:` value on a row with a `MERGE_COMMAND`'
  need skills/run/SKILL.md 'merge-wait:' 'stu-fleet handed-over --objective' 'REOPENED (gate again'
  need skills/fleet/SKILL.md 'handed over: <ids>' 'moved <slug>')
check_set "the merge command's outcomes have a reader" "$missing"

# The base-branch reading rule (J1) appears in the verifier and the scout.
read -r J1 <<'EOF_J1'
Read the base branch's files (`git fetch`, then `git show <remote>/<base>:<path>` or a fresh worktree), never the main checkout's working tree.
EOF_J1
missing=$(need agents/verifier.md "$J1"
  need agents/scout.md "$J1")
check_set "the base-branch reading rule is in the verifier and the scout" "$(printf '%s' "$missing" | sed 's/: missing .*/: J1 sentence missing/')"
# A nested child's completion reaches the supervisor, not the orchestrator, in a headless
# session; the supervisor relays it (content-free), and the orchestrator treats the relay as the
# child's own stop signal. Without both halves the orchestrator sleeps until the deadline timer.
missing=$(need skills/run/SKILL.md 'Relay: your background agent' 'never count the relay as the cycle'
  need agents/orchestrator.md 'Relay: your background agent')
check_set "nested completions are relayed to the orchestrator" "$missing"
# A VACUOUS premise whose author cannot be reached is restated by a fresh orchestrator, not a stop:
# the supervisor dispatches with the VACUOUS stamp, the orchestrator knows that stamp and its
# one-line return, and both writers' instructions forbid the claim that causes it (completed work).
missing=$(need skills/run/SKILL.md '#### Restating a premise whose author is gone' \
    'premise VACUOUS:' 'stu-run-check --restate-premise' 'the one line `PREMISE_CLAIM: <claim>` is the return'
  need agents/orchestrator.md '<HOLDS|STALE|PARTIAL|VACUOUS|NONE>' '**`VACUOUS`** -> a restate dispatch' \
    'never the work this cycle completed'
  need skills/run/handoff-format.md 'never the work this cycle completed')
check_set "a vacuous premise with no reachable author is restated" "$missing"
# Check 5's "Parked only" carve-out (a cycle whose remaining units are all parked is not
# non-convergence) is named in the run skill and in the handoff format's counter text.
missing=$(need skills/run/SKILL.md '**Parked only.**' 'with six carve-outs' 'as **0** for it'
  need skills/run/handoff-format.md '"Parked only"' 'resets it to 0')
check_set "check 5 names the Parked only carve-out" "$missing"
# A condition-10 stop under a fleet is relaunched with a fresh cap, never an owner ask.
missing=$(need skills/run/SKILL.md 'the coordinator relaunches with a fresh cap'
  need skills/fleet/SKILL.md 'cap: this launch starts at 0/<cap>' 'never ask the owner to raise the cap')
check_set "condition 10 under a fleet relaunches with a fresh cap" "$missing"
# Cache TTL: only the orchestrator and the supervisor wait long enough to win back 1-hour writes
# (rationale, "Cache TTL"). The key must be in each one's frontmatter and in no other agent's.
fm() { awk 'NR==1&&/^---$/{f=1;next} f&&/^---$/{exit} f' "$1"; }
ttl=""
for f in agents/*.md; do
  if [ "$f" = agents/orchestrator.md ] || [ "$f" = agents/supervisor.md ]; then
    fm "$f" | grep -qxE 'experimental:[[:space:]]*' && fm "$f" | grep -qxE '[[:space:]]+cacheTtl: 1h[[:space:]]*' \
      || ttl="$ttl$f: missing experimental: cacheTtl: 1h"$'\n'
  elif fm "$f" | grep -q 'cacheTtl'; then ttl="$ttl$f: carries cacheTtl"$'\n'; fi
done
check_set "only the orchestrator and the supervisor carry a 1-hour cache TTL" "$ttl"
# Every hand-off prints its command alone on a line, so one triple-click copies all of it.
missing=$(need skills/run/SKILL.md 'Next up, settle in a new session with:' 'Next up, resume in a new session with:' 'triple-click'
  need skills/settle/SKILL.md 'Next up, resume in a new session (`/clear` first) with:' 'triple-click'
  need skills/init/SKILL.md 'Next up, start a run with:' 'triple-click')
check_set "hand-off commands stand alone on their own line" "$missing"
# The routing table has the judgment-seat row, and it reads the configured model.
if grep -E '^\| .*judgment seat' skills/run/SKILL.md | grep -qF 'stu-env section judgment-model'
then echo "ok   routing table has the judgment-seat row naming judgment-model"
else echo "FAIL routing table has the judgment-seat row naming judgment-model"; fails=$((fails + 1)); fi
# The designer runs one round: writes only under OUTPUT, stops after it, reads VERDICT.md.
missing=$(need agents/designer.md 'OUTPUT/round-<n>/' 'VERDICT.md' 'never start round' 'DESIGNER: BLOCKED' 'usage limit' '120k soft / 160k hard' 'stu-run-check')
check_set "designer writes under OUTPUT, stops after one round, names VERDICT.md" "$missing"
none "designer is not a dispatcher of orchestrators, implementers, reviewers or gates" \
  'stu:(orchestrator|implementer|reviewer|merge-gate)' agents/designer.md
if fm agents/designer.md | grep -qxE 'model: opus' && fm agents/designer.md | grep -E '^tools:' | grep -qF 'Agent'
then echo "ok   designer is on the default judgment model and holds Agent"
else echo "FAIL designer is on the default judgment model and holds Agent"; fails=$((fails + 1)); fi
# The settler performs settle step 5a only: its text names 5a, says it never performs 5b, and it
# never dispatches an orchestrator, implementer or merge gate.
missing=$(need agents/settler.md '5a' 'You never perform 5b' 'MODE: draft' 'MODE: write' 'stu-run-check' 'SCOREBOARD-TODO')
check_set "settler names 5a and never performs 5b" "$missing"
# The groomer files only under the filing test, never touches an existing objective, scoreboard or ledger.md.
missing=$(need agents/groomer.md 'Phase 1' 'filing test' 'never edit an existing objective' 'Never' 'ledger.md' 'ledger-inbox' 'KIND: groom' 'KIND: audit' 'Not reached' 'GROOMER: SPLIT' 'nothing to feed' 'audit does not feed a run' 'by: program' 'Never write extra copies of your return block')
check_set "groomer names the filing test, the ledger inbox and its context rules" "$missing"
none "groomer is not a dispatcher of orchestrators, implementers, reviewers or gates" \
  'stu:(orchestrator|implementer|reviewer|merge-gate)' agents/groomer.md
if fm agents/groomer.md | grep -qxE 'model: opus' && fm agents/groomer.md | grep -E '^tools:' | grep -qF 'Agent'
then echo "ok   groomer is on the default judgment model and holds Agent"
else echo "FAIL groomer is on the default judgment model and holds Agent"; fails=$((fails + 1)); fi
none "settler is not a dispatcher of orchestrators, implementers or gates" \
  'stu:(orchestrator|implementer|merge-gate)' agents/settler.md
if fm agents/settler.md | grep -qxE 'model: opus' && fm agents/settler.md | grep -E '^tools:' | grep -qF 'Agent'
then echo "ok   settler is on the default judgment model and holds Agent"
else echo "FAIL settler is on the default judgment model and holds Agent"; fails=$((fails + 1)); fi
# No agent or skill names a literal Claude model ID; models come from config or aliases.
none "no literal Claude model ID in agents or skills" "$EXCL" 'claude-(opus|sonnet|haiku|fable|[0-9])' skills agents
none "no sleep 5400 deadline timer in skills (use stu-deadline)" 'sleep 5400' skills
# Runtime binding: the fleet skill names Claude tools and agent-invocation details only inside
# its "## Runtime binding" section (fleet-design.md, "Built for a second runtime"). The YAML
# frontmatter is the Claude skill manifest, not instruction text, so it is not scanned.
fleet_leak=$(awk '
  NR==1 && /^---$/ { fm = 1; next }
  fm { if (/^---$/) fm = 0; next }
  /^[[:space:]]*```/ { fence = !fence }
  !fence && /^## / { bind = ($0 == "## Runtime binding") }
  !bind && /(^|[^A-Za-z_])(Agent|TaskStop|ListAgents|SendMessage|PushNotification|Monitor|ToolSearch|Bash|Write|Read|Edit|Task|Skill|WebFetch|subagent_type|run_in_background|cacheTtl)([^A-Za-z_]|$)/ { print FILENAME ":" NR ": " $0 }
' skills/fleet/SKILL.md)
check_set "no Claude tool name in the fleet skill outside its Runtime binding section" "$fleet_leak"
# Inside the binding, a line naming SendMessage must forbid it (the coordinator never messages a
# supervisor): the line contains "never" or "Never".
fleet_msg=$(awk '
  /^[[:space:]]*```/ { fence = !fence }
  !fence && /^## / { bind = ($0 == "## Runtime binding") }
  bind && /SendMessage/ && !/[Nn]ever/ { print FILENAME ":" NR ": " $0 }
' skills/fleet/SKILL.md)
check_set "the fleet skill's Runtime binding names SendMessage only to forbid it" "$fleet_msg"
grep -qxF '## Runtime binding' skills/fleet/SKILL.md \
  && echo "ok   the fleet skill has a Runtime binding section" \
  || { echo "FAIL the fleet skill has a Runtime binding section"; fails=$((fails + 1)); }
# Supervisor return path and coordinator context (issue 32): the fixed return file is named
# where a supervisor writes it, and the coordinator measures its context and copies, never retypes.
missing=$(need skills/run/SKILL.md supervisor-return.txt
  need agents/supervisor.md supervisor-return.txt
  need skills/run/handoff-format.md supervisor-return.txt
  need skills/fleet/SKILL.md supervisor-return.txt)
check_set "the supervisor return's fixed path is named in the run skill, supervisor, handoff format and fleet skill" "$missing"
check_set "the fleet skill names stu-ctx for the coordinator's own context" "$(need skills/fleet/SKILL.md 'stu-ctx')"
none "the fleet skill never retypes a return through a heredoc or echo" \
  '<<-?[ ]*.?EOF|cat >|echo .*STU-RUN' skills/fleet/SKILL.md
check_set "the fleet skill ends owner messages with one Open for you list" \
  "$(need skills/fleet/SKILL.md 'Open for you')"
check_set "the fleet skill tells the owner only what report prints, confirms it with --sent, and ends replies with the open list" \
  "$(need skills/fleet/SKILL.md 'stu-fleet report <program path>' '--sent' 'Open for you' 'report <program path> --open')"
check_set "the fleet skill puts ask add first on a refusal, a BLOCKED return or an unclear reply" \
  "$(need skills/fleet/SKILL.md '**`ask add` first.**' 'a refusal' 'a `BLOCKED` settler' 'a reply you cannot map' 'before' 'any other step')"
check_set "the fleet skill attaches a verdict or a draft's words to the board's own ask, not a second one" \
  "$(need skills/fleet/SKILL.md '--key verdict:<slug>' '--key brief:<slug>' 'never add a second ask')"
check_set "the fleet skill puts a refusal into an ask, and shows it raw only when ask or report fail" \
  "$(need skills/fleet/SKILL.md 'put its `REFUSED` or `BLOCKED` lines into an ask' 'themselves fail')"
none "the fleet skill has no wave report, five-line status or notice: handling" \
  'wave report|wave brief|five lines|`notice: ' skills/fleet/SKILL.md
none "the fleet skill never tells the coordinator to paraphrase the owner's words" \
  'paraphrase (that|the owner|their)' skills/fleet/SKILL.md
check_set "the fleet skill keeps owner words verbatim and one-to-one" \
  "$(need skills/fleet/SKILL.md 'Owner words, verbatim and one-to-one' 'ask which')"
none "the fleet skill never sends accept for a design verdict on the owner's behalf" \
  'sends? the owner.s .accept <n>. as usual' skills/fleet/SKILL.md
check_set "the fleet skill shows the verdict words beside the draft and never auto-accepts" \
  "$(need skills/fleet/SKILL.md 'never sends `accept` for the' 'next to the drafted recommendation')"
check_set "the fleet skill checks a program line on a scratch copy before showing it" \
  "$(need skills/fleet/SKILL.md 'A program line shown to the owner is checked first' 'scratch')"
# Dispatch lines: the fleet skill shows each seat's dispatch lines (a fenced block after a
# `<!-- dispatch-lines: <seat> -->` marker); their keys, in order, must equal the keys the agent
# file defines, so the two cannot drift. The groomer's and designer's lines match in full; the
# settler's only by key (its agent file gives the values in prose).
# A crash must fail the check, not print nothing: capture stderr and the exit status too.
drift=$(python3 tests/dispatch_lines_lint.py 2>&1); rc=$?
[ "$rc" -eq 0 ] || drift="${drift}${drift:+
}dispatch_lines_lint.py exited $rc"
check_set "the fleet skill's dispatch lines match each seat's agent file" "$drift"
# Commands agents run are one plain statement: permission hooks commonly refuse an env prefix and
# command substitution, and two fleets lost about 1,000 turns to the refusals (rationale,
# "Agent commands are single statements").
none "no VAR=value prefix on a stu-*, git or make command in skills or agents (use a flag)" \
  '(^|`|[[:space:]])[A-Z][A-Z0-9_]*=[^[:space:]`]*[[:space:]]+(stu-[a-z]+|git|make)([[:space:]]|`|$)' skills agents
none "no NAME=\$(...) capture in skills or agents" '[A-Z][A-Z0-9_]*=\$\(' skills agents
none "no cd <dir> && in skills or agents (use git -C, make -C)" '(^|`|[[:space:]])cd [^`]*&&' skills agents
shellrule=""
for f in agents/*.md; do
  grep -qF 'one plain statement per call' "$f" || shellrule="$shellrule$f: no single-statement Shell line"$'\n'
done
check_set "every seat agent says to prefer single-statement commands" "$shellrule"
exit $((fails > 0))
