# Atlas

> The AI doesn't get trusted. It gets checked.

Atlas is a requirements-traceability and verification-gap tool for chip designs. It reads a design's spec, finds the
rules that nothing clearly checks, drafts formal properties to fill those holes, and uses a formal tool (SymbiYosys) to
prove or refute each property. This repository runs it on OpenTitan's `hw/ip/rv_timer`.

## The problem

A chip block has a spec (prose and a register description), a testplan, tests, and RTL. Nothing guarantees that every
requirement in the spec is checked by something. Finding the holes by hand means reading five kinds of file and tracing
each rule through them. A language model can do the reading quickly, but it can also invent quotes, link the wrong
signal, or call a rule "covered" because a test name sounds related. Atlas puts a deterministic check behind every step where the model
speaks, and a human behind every judgment.

## How it works

```
 spec docs + hjson ──► rules (AI, quote-checked) ──┐
 register hjson ─┐                                  ├─► links: rule→testpoint, rule→signal (AI, quote-checked)
 testplans ──────┼─► graph (parsed, no AI) ─────────┘            │
 sim cfg/tests ──┤                                               ▼
 RTL ────────────┘              evidence checker (no AI): does the test's code touch the rule's registers?
                                                                 │
                                                                 ▼
                          gap hunter (no AI) ──► YOU review gaps ──► AI drafts property + cover (names and syntax checked)
                                                                 │
                                                                 ▼
                          SymbiYosys: k-induction + cover ──► verdict: proven / refuted / vacuous / gave up
                                                                 │
                          mutation check (bugs planted in a copy of the RTL) ──► scores, failure taxonomy, report
```

| Step | What | AI? |
|---|---|---|
| C–G | Parse registers, testplans (with imports), sim config, RTL; merge into one validated graph | no |
| H | **You** hand-label 36 candidate links | human |
| I–J | Extract rules; link each to testpoints and RTL signals, each link with confidence and a quote | yes |
| K | Evidence checker: does the linked test's code name the rule's registers? | no |
| L | Gap hunter: no testpoint / untouched by tests / unobserved signal | no |
| M | **You** mark each gap `real`, `false_alarm` or `unsure` | human |
| N | Draft an assert and a cover per gap sent to formal | yes |
| N review | **You** approve each property (`eval/property_review.csv`): approved, partly, or rejected | human |
| O | Prove each property, retry with the counterexample up to 3 times, mutation-test them | solver; AI only to diagnose a failure |
| P–R | Failure taxonomy, scoring, results report | no |
| S | Clickable graph of rules, tests, signals | no |
| impact | Change-impact tracer: a git diff in, affected rules/tests and the proofs to re-run out; demo diffs and a self-test against the planted bugs | no |
| lint | Verilator `--lint-only -Wall` on `timer_core.sv` and every generated harness | no |
| sim | Directed simulation of `timer_core.sv` (Icarus, cross-checked with Verilator): wrap, skipped target, fire-at-once, equal-fires; self-checking, with VCD and waveform pictures | no |

## Trust model

1. **Parsed facts are trusted; AI output is a suggestion.** Every graph edge is labeled `parsed` or `ai`, and AI edges carry a confidence and a quote.
2. **Every AI quote is checked in code.** It must appear word for word in the source file (and, for signals, in the right module). A reply that fails is rejected and logged. Line numbers in the results are the checker's, never the model's.
3. **Every AI call is logged** (full prompt, raw reply, tokens, cost) in `results/rv_timer/ai_logs/`. Every prompt is a versioned file in `prompts/`.
4. **A property may only use a fixed list of signal names**, is run in a fixed template that forces reset and switches checks off during reset, and must pass a **cover** (so it cannot pass vacuously).
5. **"Proven" means the solver said so**, from its own log lines. The AI never decides a verdict. If a property fails, the AI must say whether the property, the harness or the RTL is wrong, and a hand-checked counterexample is required before it can blame the RTL.
6. **Humans approve:** hand labels (H), every gap verdict (M), and every property (the property review; 7 of 8 approved, G18 partly, see `results/rv_timer/property_review.md`). Nothing is called a finding until you have reviewed it.
7. **Properties are tested too:** each one is run against planted bugs in a copy of the RTL. `opentitan/` is never modified.

## Run it

Needs: Python 3.13 and the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases) (this repo was built and tested only with release 2026-12-03 on macOS arm64; Linux should work with the Linux build but is untested).
For the AI steps either the `claude` command line tool, or `ANTHROPIC_API_KEY` (the API path is written but **untested**).

```
git clone https://github.com/lowRISC/opentitan opentitan      # this repo used commit bf671a7; read only
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# unpack the OSS CAD Suite into ./tools/oss-cad-suite   (gitignored)

python -m atlas run --ip rv_timer
```

I tested this in a fresh `git clone` of this repo (with `opentitan/` and `tools/` linked in): it ran all stages in about 46 seconds (about 20 of them are the simulation, which compiles a second simulator as a cross-check) and reproduced the committed results, including the lint, simulation and change-impact outputs; only timings and SymbiYosys log timestamps differ. That run reuses the saved AI outputs; a `--refresh-ai` run was not tested.

That runs steps C to S plus the extra checks (lint, the directed simulation, and the change-impact demo and self-test), prints a table of stages with timings, and writes `results/rv_timer/report.md`,
`graph.html` and `run_summary.json`. Options: `--dry-run` (list the stages), `--skip-view`, `--refresh-ai`.

- The **AI steps (I, J, N) reuse their saved outputs by default.** A fresh AI run produces different rules and so different gap
  numbers, which would no longer match your review sheet. `--refresh-ai` re-runs them (about 16 AI calls, about 7 minutes) and you must then redo H and M by hand.
- Steps **H, M and the property review need you.** The run reads `eval/labels.csv`, `eval/gap_review.csv` and `eval/property_review.csv` and stops (exit code 2) with the exact problem if a file is missing or incomplete.
- Open `results/rv_timer/graph.html` in a browser and pick a rule; `graph.html#R21` opens straight to one.

## Change impact: what does this diff touch?

```
python -m atlas.impact --diff change.diff       # or --worktree (uncommitted changes in opentitan/), --rev A..B, or "-" for stdin
python -m atlas.formal.prove --only=G22,G23      # re-run only the proofs it tells you to
```

The tracer maps each changed line to graph entries (signals and wiring in RTL; testpoints, tests and sequences in testplans and DV files; the quoted evidence of AI links),
then lists the rules, testpoints, tests and sequences affected, the AI links whose quotes now sit on changed lines, and the formal proofs to re-run.
The proof list is exact: a proof reads only the RTL files its harness compiles, so it must be re-run if and only if one of those changed (a testplan-only change needs none).
The rule list can miss rules (part of the links are AI-made) and downstream data flow through assignments is not traced. Demo: `results/rv_timer/impact/demo.md`; the three example diffs are in `demo/impact/`.

## Results on rv_timer (details in [results/rv_timer/report.md](results/rv_timer/report.md))

- 46 rules extracted, 40 testpoint links and 98 signal links, all quotes verified. 25 gaps flagged: **0 confirmed real, 7 sent to formal, 18 false alarms** (your verdicts).
- **7 of 7 gaps sent to formal are proven**; you approved 7 of the 8 properties and marked G18 partly (it proves the wrap, but not that counting continues after it, or that rv_timer loads the value) (k-induction plus a reachable cover, no assumptions). 0 refuted. **No RTL bug was found.**
- The repo's own `fpv/` files are empty `TODO` placeholders; no formal assertion observes any rule. Atlas added 8 machine-checked properties (6 AI-drafted, G22 AI-drafted then hand-strengthened, X01 hand-written).
- The properties catch planted bugs: **9 of 9** (8 of 9 before two weaknesses were fixed; the mutants are mine).
- Link precision against your labels 8/8, recall 8/28 on 36 labeled rows (a lenient bound is 26/28; see the report for why).
- A short directed simulation of `timer_core.sv` passes 19 of 19 checks on two simulators (Icarus, Verilator) and catches 5 of the 6 planted `timer_core` bugs; it complements the proofs and is not the UVM testbench. Lint: 0 warnings on `timer_core.sv`.
- **Change-impact tracer:** on the 9 planted bugs, every proof that really failed was on its re-run list (none missed); re-running only proofs that quote a changed line would have missed 3. The rule list is a lower bound.
- Time: 16 AI calls, about 7 minutes. Your manual-trace estimate is not provided, so no time comparison is claimed.

## Known failure modes

Full list with evidence in [results/rv_timer/failures.md](results/rv_timer/failures.md).

- **Over-extraction.** Limitations, configuration facts and software advice become "requirements", so 18 of 25 gaps were false alarms. Only a human catches this.
- **The evidence checker is weak here.** It only checks that a test's code names the registers; every sequence shares helpers that do. It caught nothing.
- **Invented quotes happen** (1 of 8 property drafts) and are caught by the quote check.
- **The AI is not exactly repeatable**, which is why saved outputs are reused by default.
- **A proof is only as good as the property.** G22's AI draft was too weak to see one planted bug, and no property covered `>` versus `>=`, until mutation testing showed it.
- **UVM tests are not run** (they need a commercial simulator), so "tested" always means "the code names it", never "the OpenTitan testbench passed". The small directed simulation of `timer_core` (4 cases, 19 checks) is mine, not OpenTitan's, and shows only the cases it runs; it misses one of the 6 planted bugs that the proofs catch.
- **Formal is narrow:** the `timer_core` properties treat `mtime` and `mtimecmp` as free inputs; two properties cover the interrupt-clear path of the real `rv_timer`. Proofs are for that harness only.
- **One IP, 36 labels.** Recall is measured on those rows only.

## Where it goes next

- **More IPs.** The parsers are OpenTitan-conventional (hjson registers and testplans, `dvsim` sim configs), so other OpenTitan IPs need path configuration, not new parsers.
  The main work is a better rule filter so advice and limitations are not flagged.
- **Nightly runs.** Re-run on every merge and report only gaps that are new or closed. The saved-output and logging design already makes a run reproducible.
- **Change-impact tracing in CI.** A first version exists (`python -m atlas.impact`). Next: run it on every pull request, pick proofs by cone of influence instead of by file (today it re-runs every proof that compiles the changed file), and trace data flow through assignments.
- **Use the properties.** Move the proven properties into `fpv/` so the repo's own formal flow keeps them.
- **Better evidence.** Replace name matching with a simulation or coverage report where a simulator is available.

## Layout

| Path | What lives there |
|---|---|
| `atlas/ingest/` | parsers: hjson, testplan, sim_cfg, RTL |
| `atlas/graph/` | graph schema, store, HTML view |
| `atlas/agents/` | rule extractor, linker, property drafter (AI) |
| `atlas/evidence/` | deterministic evidence checker |
| `atlas/gaps/` | gap hunter |
| `atlas/lint/` | Verilator lint runner |
| `atlas/impact.py`, `demo/impact/` | change-impact tracer and its three example diffs |
| `atlas/sim/`, `sim/rv_timer/` | directed simulation runner and its SystemVerilog testbench |
| `atlas/formal/` | harness template, SymbiYosys runner, retry loop, mutation check |
| `prompts/` | every AI prompt as a versioned file |
| `formal/` | generated harnesses and SymbiYosys jobs, one folder per property |
| `eval/` | your labels and gap review, scoring, taxonomy, report generator |
| `results/rv_timer/` | graph, rules, links, evidence, gaps, proofs, scores, report |
| `EXPLAIN.md` | a plain-English account of every step and what it does and does not show |
| `ATLAS_PLAN.md` | the build plan |
| `tools/`, `opentitan/` | gitignored: OSS CAD Suite and the OpenTitan checkout |
