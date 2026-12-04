# Atlas: plain-English explanations

One section per build step, written so it can be explained in an interview.

## Step A: Repo setup

**What was built:** the empty skeleton of the project. The folders from the plan
(`atlas/ingest`, `atlas/graph`, `atlas/agents`, `atlas/evidence`, `prompts`,
`formal`, `eval`, `results/rv_timer`, `demo`, `tools`), a git repository, a
`.gitignore`, a `requirements.txt` and a README skeleton.

**Why:** so every later step has an obvious home for its files, and so the work
is under version control from the start. Each part of the pipeline gets its own
folder: parsing, the graph, the AI steps and the deterministic checker are kept
separate. That separation is what makes the trust model easy to explain: the AI
folders never mix with the checking folders.

**How it works:**
- `.gitignore` keeps `opentitan/` (the big cloned design, read only) and `tools/`
  (the formal toolchain, installed in step B) out of our repo.
- `requirements.txt` lists the four Python libraries the plan needs: `hjson`
  (read OpenTitan's config files), `networkx` (the graph), `pyslang` (read the
  SystemVerilog RTL) and `pyvis` (the optional HTML graph view).
- Empty folders hold a `.gitkeep` file, because git does not track empty folders.
- Nothing inside `opentitan/` was touched.

## Step B: Formal toolchain go/no-go

**What was built:** a working formal-verification toolchain and one tiny proof on
OpenTitan's `timer_core.sv`. Result: **GO**. Formal works on this machine.

**Why:** the formal proofs are the trust layer of the whole product, and they are
the riskiest part to get working (new tool, Apple Silicon, no admin rights). So
we test them first. If they had failed, steps C-M would still work without them.

**How it works:**
- The YosysHQ OSS CAD Suite (release 2026-12-03, macOS arm64) is unpacked in
  `tools/oss-cad-suite`. Run `source tools/oss-cad-suite/environment` to use it.
  It contains Yosys (reads the RTL), SymbiYosys `sby` (the proof driver) and SMT
  solvers (yices, z3, boolector) that do the actual math.
- `formal/smoke/smoke_timer_core.sv` is a small wrapper around the untouched
  `timer_core`. It states one rule: *the interrupt is high only if the timer is
  active and mtime >= mtimecmp*. It also has a **cover** property: *the
  interrupt can actually go high*. The cover is the vacuity check. A proof is
  worthless if the thing it talks about can never happen.
- `formal/smoke/smoke.sby` tells SymbiYosys what to run: a `prove` task and a
  `cover` task.

**What happened:**
1. Yosys's default SystemVerilog reader failed on `timer_core.sv` line 20,
   because of the array port `input [63:0] mtimecmp [N]`.
2. The plan's fallback is `sv2v`, which is not in the suite. The suite does ship
   a better SystemVerilog reader, the **slang plugin** (`read_slang`). It read the
   file unchanged. This is a small deviation from the plan. The RTL is not
   modified, only the reader differs. We will keep using it for later formal steps.
3. Prove task: PASS, by k-induction (proven for all time, not just a few cycles).
   Cover task: PASS, the interrupt is reachable.
4. Sanity check: a deliberately wrong assertion (`intr` is never high) FAILED with
   a counterexample, so the tool really checks and does not just say PASS.

**Caveat:** this rule is nearly a restatement of one line of RTL
(`intr = active & (mtime >= mtimecmp)`), so passing it is expected. The point of
step B was to prove the toolchain works, not to find a bug.

## Step C: Parse the register hjson

**What was built:** `atlas/ingest/regs_hjson.py` reads `data/rv_timer.hjson` and
returns graph nodes and edges. No AI is involved. Everything it outputs is
`source="parsed"`. It also builds `atlas/ingest/regs_crosscheck.py`, a checker that
compares the result to OpenTitan's own generated `doc/registers.md`.

**Why:** the register hjson is the "answer key" for what the chip is supposed to
have: its named features, its registers, and each register's bit fields,
access type (rw, rw1c, wo) and reset value. Later steps link rules to these
nodes, so they have to be exactly right and come from the file, not from an AI.

**What it produces (run `python -m atlas.ingest.regs_hjson`):**
- 8 `feature` nodes: the 7 features (`RV_TIMER.ENABLE`, `.DISABLE`, `.INTERRUPT`,
  `.CONFIG`, `.COUNTER`, `.COMPARE`, `.RISCV_CSRS_INTEGRATION`) plus the one
  security countermeasure `RV_TIMER.BUS.INTEGRITY` (marked `kind=countermeasure`;
  the plan did not list it, but the security testplan refers to it in step D).
- 10 `register` nodes, 11 `field` nodes, 11 `has_field` edges (register -> field).
- Each node has its source file and line number, so any later claim can point
  back to the exact line. The hjson library gives no line numbers, so the code
  searches the text; if it cannot find a line it leaves it empty rather than guess.

**Two things the hjson does not say out loud:**
1. **ALERT_TEST is hidden.** The hjson declares an alert but never lists an
   `ALERT_TEST` register. OpenTitan's generator adds one at offset 0 on its own.
   That is why `CTRL` sits at 0x4, not 0x0. The parser adds it explicitly and marks
   it `implicit`, with only the field the hjson implies (`fatal_fault`).
2. **Reset values have defaults.** If a field gives no `resval`, the reset is 0.
   If the register is `hwext` (hardware-external, like INTR_TEST0) there is no
   stored value, shown as `x`. We store the declared value (`resval`) and the
   effective one (`resval_effective`) separately, so the source is never hidden.

**How we know it is right:** `regs_crosscheck.py` compares the parsed result with
`doc/registers.md`, which OpenTitan generated independently from the same hjson:
10 registers, 43 checks (offsets, bit ranges, access types, reset values). All
match. The one reported difference is the generated `regwen` bit of ALERT_TEST,
which exists only in the doc. We deliberately do not model it. We also
confirmed the checker can fail: a deliberately wrong offset and reset value were
caught.

**Known limits:** multi-instance registers (count > 1) raise `NotImplementedError`
instead of guessing; rv_timer has one hart and one timer, so none occur here.
Interrupts and alerts are not nodes yet (only features, registers, fields).

## Step D: Parse the testplans, resolving imports

**What was built:** `atlas/ingest/testplans.py` reads rv_timer's testplan and
follows every `import_testplans` line to collect the full set of planned tests.
Still no AI; every edge is `source="parsed"`. A small shared helper file,
`atlas/ingest/common.py`, now holds the path and line-number helpers that steps C
and D both use.

**Why:** a testplan is the list of things the team *promised* to verify. If we
only read `rv_timer_testplan.hjson` we would miss most of the promises, because
rv_timer imports shared testplans from OpenTitan's common folder. The failure
"AI missed an imported testplan" is in the plan's failure table, so we make
import resolution a deterministic step instead of leaving it to an AI.

**What it produces (run `python -m atlas.ingest.testplans`):**
- 8 testplan files: rv_timer's own two, plus 6 shared ones. The imports nest:
  `tl_device_access_types` imports `tl_device_access_types_wo_intg`.
- 23 `testpoint` nodes. Only 9 are rv_timer-specific (8 in its main plan, 1 in
  its security plan). The other 14 come from shared plans (CSR, alerts,
  interrupts, bus access, stress), tagged `scope="shared"`.
- 19 `test` nodes and 31 `planned_by` edges (testpoint -> test). Several testpoints
  share one test, e.g. `rv_timer_csr_rw` is used by 4 testpoints.
- 0 explicit feature -> testpoint links. No testpoint in these files names an
  `RV_TIMER.*` feature. That is a real finding: **today nothing in the plans ties
  a requirement to a testpoint**, so the linker in step J has to propose every link.

**Two details worth knowing:**
1. **Test names are templates.** The files say `{name}{intf}_csr_rw`. We fill in
   `{name}` = `rv_timer` and `{intf}` = nothing (rv_timer has one bus interface; the
   shared test lists write `{name}_csr_rw` without `{intf}`, so both name the same
   test). Anything else in braces is left alone and flagged, not guessed.
2. **Test nodes are not proof a test exists.** They are names the plan *promises*.
   Their `exists` flag is `None` until step E checks the real simulation config.

**How we know it is right:** counting `stage:` lines with grep in the 8 files gives
23, the same as the parser. We also tested the failure paths: a missing import is
printed as `UNRESOLVED`, and an unknown `{weird}` placeholder is flagged.

**Known limits:** testplan `covergroups` (coverage goals, listed in some of the
shared plans) are not nodes yet. Import paths follow the two conventions seen in
these files; OpenTitan's own dvsim tool is not in the repo, so I could not read its
exact rules.

## Step E: Parse the existing tests

**What was built:** `atlas/ingest/sim_cfg.py` reads `dv/rv_timer_sim_cfg.hjson` and
every file it imports, and answers two questions with no AI: *which tests really
exist?* and *which UVM sequence class (the stimulus code) does each one run?*

**Why:** step D gave us the tests the plans *promise*. This step gives us the tests
that are *actually defined*. A testpoint that points at a test nobody wrote would be
the cheapest kind of gap, so we check it first. It also gives step K its path
from a test to the code it runs: testpoint -> test -> sequence file.

**What it produces (run `python -m atlas.ingest.sim_cfg`):**
- 14 config files read (the sim cfg, 6 shared test lists, `common_sim_cfg` and its
  5 imports). The imports nest: `stress_tests` imports `stress_all_test`.
- 19 `test` nodes (same ids as step D, so the graphs merge in step G) and 8
  `sequence` nodes. Each sequence points at its file and line, and records what it
  extends (for example `rv_timer_min_vseq` extends `rv_timer_random_vseq`).
- 20 `runs_sequence` edges, each noting *how* we know: the test names it, an enabled
  run mode supplies it (the shared CSR tests), the cfg default, or a command-line
  option (`+stress_seq=`).

**Result: the plans and the real tests agree.** All 19 tests the testplans promise
exist, none are missing, and none are defined without being planned. So names alone
reveal no gaps. A gap, if any, is deeper: a test that exists but never touches the
behavior it is supposed to check. That is what the evidence checker in step K is for.

**Two observations along the way:**
1. `rv_timer_stress_all` is not in rv_timer's own test list; it arrives through two
   levels of imports. Reading only the top file would have wrongly called it missing.
2. The sim cfg points at a `rv_timer_vplan.hjson` that does not exist. It is not used
   by our flow, so it only gets reported.

**How we know it is right:** the 19 test count matches a manual count of the files
(6 + 6 + 1 + 1 + 2 + 1 + 1 + 1). The class line numbers match the source. We also
checked that the "test does not exist" flag can fire: dropping a real test and adding
an invented one were both caught.

**Known limits:** shared sequences from OpenTitan's common DV library (for example
`cip_base_vseq`, which `rv_timer_base_vseq` builds on) are not followed. We only
look for classes under rv_timer's own `dv/` folder. Nothing is simulated; UVM tests
need a commercial simulator, so this step says a test is *defined*, not that it passes.

## Step F: Parse the RTL

**What was built:** `atlas/ingest/rtl.py` reads the chip's actual hardware code with
`pyslang` (a SystemVerilog parser) and lists what is in it: modules, their ports and
internal signals, which module contains which, how signals are wired together, and
which register field feeds which RTL signal. No AI; every edge is `source="parsed"`.

**Why:** the linker (step J) will say things like "this rule is implemented by signal
`prescaler`". To check that claim we need a trustworthy list of real signals and how
they connect. Without it the AI could name a signal that does not exist, or a similar
name from the wrong module (a failure the plan lists by name).

**What it produces (run `python -m atlas.ingest.rtl`):**
- 5 `module` nodes: `rv_timer`, `timer_core`, `rv_timer_reg_top`, plus 2 OpenTitan
  library modules it uses (`prim_intr_hw`, `prim_alert_sender`), marked `external` because we do
  not look inside them.
- 70 `signal` nodes: 28 ports, 21 internal signals, and 21 "register-interface leaves"
  such as `reg2hw.cfg0.step.q` (the wire from a register bit into the logic).
  Widths are kept as the source text (`[11:0]`), not computed.
- Edges: 49 `has_signal`, 4 `instantiates` (which module sits inside which, with its
  instance name and generate block), 19 `connects` (a wire into an instance port),
  32 `drives` (one signal feeds another through an `assign`), 21 `maps_to`.

**The register-to-RTL mapping (the useful part).** The generated `rv_timer_reg_top.sv`
wires each register cell to the logic, e.g. `.q (reg2hw.cfg0.step.q)`. We read those
connections directly, so the mapping comes from the RTL, not from guessing names. Chaining
the edges gives a real path, for example:
`CFG0.prescale` -> `reg2hw.cfg0.prescale.q` -> `rv_timer.prescaler` -> `timer_core.prescaler`
and `COMPARE_UPPER0_0.v` -> ... -> `timer_core.mtimecmp` -> `timer_core.intr`.
Each edge carries the file and line it came from.

**Guards against our own mistakes:**
- Every register-interface leaf is checked against the struct in the generated
  `rv_timer_reg_pkg.sv`. A path that does not exist is reported, not added. (This caught
  a real bug in my first version, which flagged every path until I fixed it.)
- Port counts match a separate count of the source: 9 for `rv_timer`, 10 for `timer_core`, 9
  for `rv_timer_reg_top`. The 21 `maps_to` edges match the 21 lines in `reg_top`
  that touch `reg2hw`/`hw2reg`, at the same line numbers.

**Known limits:**
- `drives` only follows `assign` statements. Signals changed inside `always_ff` blocks
  (for example `tick_count` and the counter update) have no incoming edges yet.
- Array indexes are dropped in leaf names (`ctrl[0].q` is `ctrl.q`); rv_timer has one hart
  and one timer, so nothing is lost.
- The generated `ALERT_TEST` register is mapped at register level, because its second
  field (`regwen`) is not in the hjson (see step C).
- We parse syntax, not a full elaboration, so parameters such as `N_HARTS` are not
  evaluated and library modules are not entered.

## Step G: Build and export the graph

**What was built:** `atlas/graph/store.py` runs the four parsers from steps C-F and
combines them into one NetworkX graph; `atlas/graph/schema.py` writes down what node
and edge types are allowed. The result is saved to `results/rv_timer/graph.json`.
Run it with `python -m atlas.graph.store`.

**Why:** until now each parser printed its own list. A graph lets later steps ask
"follow this rule to the testpoint, the test, the sequence code and the RTL signal"
as one walk, and it is the single file the rest of the tool (and a reviewer) reads.

**What is in it:** 154 nodes and 187 edges, every edge `source="parsed"`.
- Nodes: 8 feature, 10 register, 11 field, 23 testpoint, 19 test, 8 sequence,
  5 module, 70 signal.
- Edges: 11 has_field, 31 planned_by, 20 runs_sequence, 49 has_signal,
  4 instantiates, 19 connects, 32 drives, 21 maps_to.
- The totals equal the sum of what steps C-F reported, so nothing was lost or
  double counted.

**How the merge works:** steps D and E both describe each test. The merged `test` node
says `planned` (a testpoint lists it, from D) and `exists` (the sim config defines it,
from E). Today all 19 are both. Every other node comes from exactly one parser; if two
parsers ever produced the same id, the build stops with an error.

**The schema is a checker, not just documentation.** Every node type has required
attributes. Every edge type has allowed endpoint types and an allowed `source`. The build
fails on a dangling edge, a wrong-typed edge, or an edge whose source is not allowed.
We tried all three on purpose and each was caught. The schema also already declares
the two future AI edge types (`checked_by`, `realized_by`) as `source="ai"` only. A
parsed edge can never be labelled as an AI one, or the other way round.

**Same input, same file:** two builds give byte-identical `graph.json`, and loading the
file gives back exactly the graph that was saved. There are no timestamps in it.

**The most important result is what is NOT connected.** The graph falls into separate
pieces:
- One big piece of 96 nodes: registers, fields, modules and signals. This is the
  design side, and it is well connected.
- Several pieces made of testpoints, tests and sequences. This is the verification side.
- 8 feature nodes that are completely alone.

There is not a single edge between the design side and the verification side, and no
feature is tied to anything. Today nobody has written down "this requirement is checked by
this testpoint, and implemented by this signal". Steps I and J propose those links (as
`ai` edges), and steps K and L check them. The empty space between the pieces is exactly
the gap this tool exists to fill.

## Step H: Hand labels (template; the labeling is Janvi's job)

**What was built:** `eval/make_labels.py` writes a blank `eval/labels.csv`, and
`eval/README.md` explains how to fill it in. **No AI is involved and no answer is
filled in.** The AI is not allowed to label, because this file is the answer key the AI
linker is scored against in step Q.

**Why it must be done by hand, first:** precision and recall (step Q) only mean
something if the answer key was made independently. If the labels were made after
looking at the AI's links, they would be pulled toward what the AI said, and the score
would flatter it. So the key is made before any AI output exists.

**What a row is:** one requirement (an `RV_TIMER.*` feature) and one candidate, with a
blank `is_correct_link` for a yes/no. There are two kinds. `checked_by`: is this
testpoint meant to verify the requirement? `realized_by`: is this RTL signal part of
how the hardware implements it? The plan says one row per (requirement, testpoint, signal),
but a testpoint can be right while a signal is wrong, so each row holds one candidate
and step J's two link types are scored separately.

**How candidates were chosen, so the labels are not biased toward the AI:** by plain word overlap
between the requirement text and each testpoint or signal name, taking the top 3 testpoints
and top 2 signals per requirement. This surfaces look-alikes on purpose, the kind of
candidate an AI is most likely to get wrong. Ties go to `timer_core` signals first, then
alphabetical. Zero-overlap candidates are skipped, never padded in. Rows are listed
alphabetically so the order does not hint at a ranking.

**Result:** 36 blank rows (23 testpoint, 13 signal) over the 8 features, close to the plan's
target of about 40.

**Known weakness (and the fix):** word overlap misses true links whose names share no word
with the requirement. For example `timer_core.active` has no overlap with "enable". So
the template is not the full answer key: Janvi adds a row for every real link she finds
that is missing. Without that, the AI's recall could not be measured fairly.

**Safety:** the generator refuses to overwrite an existing `labels.csv` (it may hold
hand-made labels). `--check` reports progress and any value that is not yes/no/blank.

**Update: labels filled in by Janvi.** All 36 rows are labeled by hand, before any AI output
existed: 28 `yes`, 8 `no`, 0 blank (L04 and L05 were first `no`, then corrected to `yes` by Janvi, still before any AI output) (`python -m eval.make_labels --check`). No rows were added,
so step Q will score the AI's *recall* only on these 36 candidates; any true link the template
did not list is invisible to the score. That limit has to be stated next to the numbers in the report.

## Step I: Rule extractor (AI)

**What was built:** the first AI step. `atlas/llm.py` is the single function every AI call goes
through, `ask(prompt) -> str`. `prompts/extract_rules.md` is the prompt (versioned, never buried in
code). `atlas/agents/extract_rules.py` runs it on four sources and checks the answers. Output:
`results/rv_timer/rules.json`. Run: `python -m atlas.agents.extract_rules`.

**Why:** the feature list in the hjson has only 8 one-line items, but the spec prose (README, theory
of operation, programmer's guide) holds many more testable statements. The AI reads the prose and lists
each requirement as a *rule* with the exact words it came from. Those rules are what steps J-L link to
tests and signals, and they are what the gap list will be about.

**How the AI is called:** `llm.py` uses Claude Code's headless mode (`claude -p`), since there is no
`ANTHROPIC_API_KEY` here. (A direct API path is written but untested on this machine.) The call runs from an
empty temporary folder with tools, extensions, settings and session saving all turned off, so nothing from
this project goes along. Only the prompt text is sent, which is spec text only. Every call is saved to
`results/rv_timer/ai_logs/` with the exact prompt, the exact reply, the model that ran, the time and the
cost. A call that fails is logged too.

**How the AI is checked, so it is not trusted:**
1. The AI is shown each document with line numbers and must return, for every rule, a `quote` copied
   word for word.
2. Code then looks for that quote in the text the AI was shown, ignoring only spacing and line breaks.
   Not found means rejected as a hallucination and kept in a separate `rejected` list, so it is visible.
3. The `line` in `rules.json` is the line the *checker* found, not the AI's claim. If they differ the rule is
   marked `line_corrected`.
4. A rule with a bad `kind`, an empty field, or a duplicate is also rejected.
We tested the checker before spending any AI calls: a real quote, a quote wrapped over two lines,
a wrong claimed line, an invented quote and a bad kind were each handled correctly.

**Result:** 4 AI calls (about 1 minute, about $0.26 at list price, model `claude-opus-5-5`): 46 rules proposed,
**46 verified, 0 rejected**, and the AI's line numbers were right every time. An independent second check (a
different method, re-reading every file) agrees on all 46.

| source | rules |
|---|---|
| `rv_timer.hjson` (features and countermeasure) | 9 |
| `README.md` | 8 |
| `doc/theory_of_operation.md` | 13 |
| `doc/programmers_guide.md` | 16 |

**What the quote check does and does not prove.** It proves the AI did not invent the *quoted words*. It
does not prove that the one-sentence `text` is a faithful reading of the quote, or that the statement is a
checkable requirement. Those are judged later by the evidence checker (K), your gap review (M) and the
scoring (Q).

**Things worth knowing about the 46:**
- Some are statements of *limitation or assumption*, not behavior to test. Examples: "only one timer for one
  hart", "no low-power modes", "no latching mechanism". They will likely show up as rules with no testpoint
  in step L, and a reviewer may call those false alarms in step M. They are left in on purpose, so the
  measurement of the AI stays honest.
- The same behavior appears several times from different documents, for example "interrupt when mtime >=
  mtimecmp" appears in 4 rules (R04, R15, R21, R43). Each keeps its own source and line, so a reviewer can
  see which document says what.
- Output is not exactly repeatable: another run can word or pick rules differently. `rules.json` is
  overwritten each run; the logs show what each version was built from.

## Step J: Linker (AI)

**What was built:** `atlas/agents/link_rules.py` plus the prompt `prompts/link_rules.md`. For each of the 46
rules from step I, the AI proposes two kinds of links, each with a confidence and a quote as evidence:
- `checked_by`: which verification **testpoint** is meant to check the rule;
- `realized_by`: which RTL **signal** implements it.
Output: `results/rv_timer/links.json`. Run: `python -m atlas.agents.link_rules` (4 AI calls, one per source
document). The verified links are added to the graph as `source="ai"` edges next to the parsed ones.

**Why:** this is the missing bridge the graph showed in step G: no edge between the requirements and either
the testplan or the RTL. Step J proposes those edges. They are *suggestions*, clearly labelled `ai`, until
the later steps check them.

**What the AI is shown:** the batch of rules, all 23 testpoints with their descriptions, the two RTL files with
line numbers, and the list of 61 signal ids it may name. It is told to judge a testpoint by what its description
says it checks, not how its name sounds, to be selective, and that an empty list is a correct answer.

**How each link is checked in code (nothing is taken on trust):**
1. The rule, testpoint and signal ids must exist in our graph. An invented id is rejected.
2. A testpoint quote must appear word for word inside **that testpoint's own** block of the testplan file. A real
   sentence taken from a different testpoint is rejected.
3. A signal quote must appear in the RTL file of **that signal's own module** and must contain the signal's name.
   So `rv_timer.mtime` cannot borrow evidence from `timer_core.sv`, and a quote that does not mention the signal
   is rejected. This is the "wrong signal with a similar name" failure from the plan.
4. Confidence must be a number from 0 to 1; duplicates are dropped; line numbers come from the checker.
Rejected links are kept in `links.json` with the reason. Before spending any AI calls we tested every one of these
rejections with deliberately bad links (an invented quote, a quote from the wrong testpoint, a wrong-module signal,
a missing name, a bad confidence, a duplicate); each was caught, and one test caught a mistake in the checker's
own ordering, which we fixed.

**Result:** 138 links proposed, **138 verified, 0 rejected**: 40 `checked_by` and 98 `realized_by`. A second,
different check (re-reading the parsed testplan text and the RTL lines) agrees on all 138. The AI answered every rule.
4 calls, 199 seconds, about $0.96 at list price, model `claude-opus-5-5`; no personal data in any prompt.

**What "verified" means here, and what it does not.** It means the evidence is real and points at the right
place. It does **not** mean the link is correct: a testpoint can quote a sentence that really is in its
description and still not check the rule. The honest test of correctness is your hand labels (step Q); the
test of whether the test code really touches the behavior is the evidence checker (step K).

**What the AI said:**
- 23 of the 46 rules got **no testpoint**. This is the AI's claim, not yet a confirmed gap. Some are real
  behavior (counter wraps, unsigned comparison, clearing the interrupt by rewriting `mtimecmp`); others are
  limitations or software advice (one hart only, no low-power modes, "software must configure X first"), which
  a reviewer may call false alarms in step M.
- Confidence runs from 0.35 to 0.95 with a median of 0.70. These are the AI's own numbers, not calibrated
  probabilities, so we never treat them as such. The lowest ones are mostly "this test only exercises the
  behavior", exactly the "covered on paper" cases step K is built to test.
- 9 testpoints were never linked, including the shared bus and CSR ones (`alert_test`, `tl_d_*`).
- The testpoint `random` was linked to 11 rules and `cfg_update_on_fly` to 7: broad tests soak up many
  links, a likely source of "sounds related but does not check it" errors.

**Graph now:** 200 nodes (46 new `rule` nodes) and 325 edges (187 parsed + 138 `ai`). The big connected piece now
spans design and verification (185 nodes), because the rules bridge the two sides. 7 rules have no link
at all, and the 8 features are still alone: nothing yet connects a feature to the rules derived from it.

**Known limits:** the AI sees only `rv_timer.sv` and `timer_core.sv`, not `reg_top`; the batch is per
document, so the same rule from two documents may be linked slightly differently; replies vary run to run
and `links.json` is overwritten on each run (the logs keep the evidence).

## Step K: the evidence checker (no AI)

**What it does, in plain words.** Step J let the AI say "this testpoint checks that rule". Step K asks the
*code* whether that is believable. It never calls the AI. For each of the 40 `checked_by` links it does three
things:

1. **Find what the rule is about.** The rule's AI-chosen RTL signals are followed backwards through the parsed
   wiring (`drives`, `connects`, `maps_to`) to the registers behind them (for example, "interrupt when
   mtime >= mtimecmp" leads to `ctrl`, `timer_v_lower0/upper0`, `compare_lower0_0/upper0_0`).
2. **Search the test's code.** Test, then sequence class, then its parent classes, plus the helper tasks those
   actually call. Does any of it name those registers? Comments are stripped first. Names like
   `"timer_v_lower%0d"` and `ral.cfg0.prescale` are understood.
3. **Search the checkers.** The scoreboard, the covergroups, `dv/sva/` and `fpv/`. Only real
   assert/assume/cover statements count in `sva/` and `fpv/`, not port lists or declarations.

**Labels** (each with the file and line it found, in `results/rv_timer/evidence.json`):
- `evidenced`: the test's reachable code names a register behind the rule.
- `unevidenced`: it names none ("covered on paper, not in code").
- `unchecked`: the search cannot decide, because the rule has no register behind it (`no_terms`), or the test
  only runs the shared library `rv_timer_common_vseq`, whose stimulus lives outside rv_timer (`generic_shared_test`).

**Result:** 30 evidenced, 0 unevidenced, 10 unchecked (2 no_terms, 8 generic_shared_test).

**How I checked it:** I ran 8 controlled cases through the labeler (a register the test never touches gives
`unevidenced`, a generic test gives `unchecked`, a mixed testpoint is `evidenced`, and so on). All 8 behaved as
expected. I re-read the raw files for all 365 recorded hits: every one is on the stated line and is real code,
not a comment.

**What the result honestly means:**
- **Zero `unevidenced` is not proof that everything is covered.** In rv_timer every sequence (`random`, `min`,
  `max`, `disabled`, `cfg_update_on_fly`, `random_reset`, `stress_all`) goes through the same base-class
  helpers, which touch almost every register. So "the test touches the register" is a weak filter here: it
  can only fail for registers no sequence names (`alert_test`, `intr_test`), and no linked rule needed those.
- **Evidenced means touched, not checked.** It does not show the test verifies the rule's behavior. Nothing is
  simulated.
- **No assertions exist.** The `sva/` bind file only instantiates the bus and CSR checkers, and the two
  `fpv/vip/` files say `// TODO: populate me with FPV`. So every "observed" credit comes from the UVM
  scoreboard and coverage, never a formal property. That is the actual verification gap Atlas is built to close.
- **The terms depend on the AI's `realized_by` choice** (followed through parsed wiring), so a wrong AI signal
  would move the search. Matching is by name, so a register reached only through a variable would be missed.
- The 8 shared CSR and interrupt tests (`csr_rw`, `csr_bit_bash`, `csr_hw_reset`, `intr_test`) cannot be
  judged from rv_timer's own files. They are reported as `unchecked`, not guessed.

## Step L: the gap hunter (no AI)

**What it does, in plain words.** It reads the rules (I), the AI links (J) and the evidence labels (K) and writes
a list of *candidate* holes to `results/rv_timer/gaps.md` (to read) and `gaps.json` (for step M). Each gap shows
the rule quote and its source line, what is missing, and what was searched. Three kinds:
1. **No testpoint:** no testpoint was linked to the rule.
2. **Unevidenced:** every testpoint linked to the rule has test code that never names the rule's registers.
3. **Unobserved:** the rule has an RTL signal, but no scoreboard line, covergroup line or assertion names its
   registers or signals.

**Result:** 46 rules produce 25 candidate gaps on 24 rules: **23 no-testpoint, 0 unevidenced, 2 unobserved**.
No rule is observed by a formal assertion (0 hits in `sva/` and `fpv/`).

**How I checked it:** I recomputed the three sets straight from `links.json` and `evidence.json` without using
the hunter's code. The 23 no-testpoint rules are exactly "all rules minus those with a `checked_by` link". The
unevidenced list is empty because step K labeled nothing `unevidenced`. The 7 rules the hunter says it cannot
judge are exactly the rules with no `realized_by`.

**What the result honestly means:**
- Every gap is a **candidate**. Many no-testpoint rules are limitations or software advice (one hart only, no
  low-power modes), which you may call false alarms in step M.
- **Kind 2 is empty because K's filter is weak here**, not because everything is verified (see Step K).
- **Kind 3 is coarse.** A rule counts as observed if any scoreboard or covergroup line names one of its
  registers, so the scoreboard's `ctrl*` or `cfg*` handlers cover many rules. Only 2 rules are flagged, and one
  of them (R09, bus integrity) is probably a false alarm: `rv_timer_bind.sv` attaches the shared `tlul_assert`
  checker to `tl_i`, but inside a port connection, not an assert statement, so my strict check does not count it.
- **7 rules have no RTL signal from the AI**, so kind 3 is not judged for them. A missing label is not a pass.
- The sense in which "no formal assertion observes any rule" is the real finding: all current checking is in the UVM
  scoreboard and coverage.

## Step M: your gap review (human gate, sheet prepared)

I built only the blank sheet; the verdicts are yours. `eval/gap_review.csv` has one row per candidate gap (25),
with the rule quote, what is missing, and what was searched. Fill two columns per row:
`verdict` = `real`, `false_alarm` or `unsure`, and `reason` = one line. Only `real` gaps go on to step N.
`python -m eval.make_gap_review --check` validates your marks and counts them. The generator refuses to
overwrite a started sheet (use `--force` to recreate it).

## Step N: the closer, AI drafts properties

**What it does, in plain words.** Your 7 `unsure` gaps (G02, G17, G18, G19, G20, G22, G23) are the formal targets.
For each, the AI is shown the rule, its quote, both RTL files and a fixed list of signal names, and answers: which
module can express this (`timer_core`, `rv_timer`, or `none`), a **guard** ("if"), a **check** ("then"), a **cover**
condition (proves the "if" can happen, so the check isn't vacuous), any assumptions, and what the property does
*not* cover. The prompt is `prompts/write_sva.md` and every call is logged in `results/rv_timer/ai_logs/`.

**Deterministic checks before anything is generated:**
- the RTL quote must appear word for word in the named file (line number computed by the checker);
- every expression may use only vocabulary names, literals and operators. An invented signal, `$past`, or
  `|=>` is rejected;
- the chosen file must match the target module.
A failed reply gets one retry with the exact reason.

**Result:** 7 gaps, 7 properties drafted (5 on `timer_core`, 2 on the real `rv_timer`), 0 judged not expressible,
**0 assumptions in any property**. One AI reply was rejected: for G19 the first attempt quoted RTL that is not in
the file, and the retry fixed it. The properties are in `results/rv_timer/assertions.md` (read this) and each
harness is under `formal/rv_timer/<gap>/` (`harness.sv`, `harness.sby`).

**Two things I found out about the toolchain and designed around:**
- The slang front end here rejects concurrent SVA (`assert property`, `|=>`, `##`). Properties are written as
  clocked immediate assertions, and "previous cycle" uses `_q` registers the harness keeps. Reset is handled
  explicitly: the first cycle is forced into reset, and every assertion is switched off while in reset.
- The whole `rv_timer.sv` (78 OpenTitan files, found by following module names, none edited) does elaborate, so the two
  register-level gaps (G22, G23) are checked on the real top module with a free TL-UL bus. `top_pkg` and
  `top_racl_pkg` come from the `top_earlgrey` configuration, since rv_timer has no standalone version.

**Checks I ran on my own code:** the validator turned away 7 deliberately bad replies (invented quote, unknown
signal, `$past`, wrong gap, wrong module, assumption without reason) and accepted the 2 good ones. A hand-written
true property proved and covered in the template; a deliberately false one failed with a counterexample.

**Limits:**
- These are AI-drafted and not yet trusted. A passing proof only means the AI's own formula holds. Your review of
  `assertions.md` is what makes it count.
- G02 and G18 are nearly the same property and are not independent evidence.
- Several properties are close to the RTL line they quote (`timer_core` is tiny). G17 and G20 were chosen to
  pick operand cases where a signed or truncated compare would differ, and the AI's own `does_not_cover` notes say
  what is left unchecked (for example, that `rv_timer` really loads `mtime_d` into the register on a tick).

## Step O: formal runs with SymbiYosys

**What it does, in plain words.** Each of the 7 drafted properties is run two ways in SymbiYosys:
- `prove`: **k-induction** at depth 16 (`timer_core`) or 12 (`rv_timer`). The base case checks every trace of that
  many cycles starting from reset. The induction step then shows the property cannot be broken from any state
  that satisfies it. When both pass, the property holds for ALL time, not just 16 cycles.
- `cover`: finds a trace that actually reaches the guard, so the proof is not empty.

A gap is **proven** only if both succeed. A failed base case is **refuted_with_counterexample**. A passing proof
whose cover is unreachable is **vacuous**. Anything else is **gave_up**. Code decides these from sby's own log lines.
The retry loop (max 3 retries) gives the AI the log and a table of the counterexample and makes it say whether the
property, the harness or the RTL is wrong. A revised property must pass the same expression checks as in step N.

**Result: 7 proven, 0 refuted, 0 vacuous, 0 gave up. No property needed a retry** (`results/rv_timer/proofs.md`).
Every attempt's harness, logs and VCDs are in `results/rv_timer/proofs/<gap>/attempt1/`. I re-read the saved raw
logs without my classifier: each shows base case pass, induction pass, `DONE (PASS)` and a reached cover.
**No counterexample was found, so there is no RTL-bug finding.** The honest headline is that 7 behaviors the
testplan did not clearly check now have machine-checked proofs.

**Because nothing failed, I tested the pieces separately:**
- **Mutation check.** Each property was run on hand-made bugs in a *copy* of the RTL (`opentitan/` untouched).
  It caught what it is about: signed, low-32-bit or next-value compare (G17, G20); saturating or zero-wrapping adder
  (G02, G18); a dropped clear or a dropped clear-enable (G22, G23); a lower-only compare update (G23).
  16 of 36 property/bug pairs failed (a property is only expected to catch bugs it is about).
  **Holes this showed:** nobody catches `mtime > mtimecmp` instead of `>=` (no property covers the equality case);
  **G22 misses the lower-only-update bug**, because its guard uses the already-merged `mtimecmp_update` signal, while G23 uses the two raw strobes
  and does catch it; G19 is only caught by the signed-compare bug.
- **Retry loop self-test**, on two seeded failures (not findings). (1) A property with the wrong timing: the AI
  said `property_wrong`, fixed it, and it proved on attempt 2 (the same property as the original, not a weakened one).
  (2) A correct property run against a seeded RTL bug: the AI said `rtl_wrong` after one counterexample and did not
  weaken the property. **My first version of this test was flawed:** I showed the AI the real RTL instead of the
  mutated one, so it (correctly) refused to blame the RTL and said "harness problem" three times. I fixed the test to
  show the RTL that actually ran. That was my bug, not the AI's.

**What "proven" does and does not mean:**
- It holds for the property text in `assertions.md`, with **no assumptions** in any of the 7. **Those are still
  AI-drafted properties that you have not reviewed.** A proof of the wrong sentence is still a proof of the wrong
  sentence, so please read `assertions.md`.
- On `timer_core`, `mtime` and `mtimecmp` are free inputs. G02, G18 and G20 therefore prove the adder and the
  compare logic, **not** that `rv_timer` loads `mtime_d` into the TIMER_V registers on a tick. G19 is the
  conditional form: it assumes nothing, but its guard only covers cases where `mtime` follows `mtime_d`.
- G22 and G23 run on the real `rv_timer` (78 files, unedited, `top_earlgrey` packages) with a free TL-UL bus. They check the register
  state one cycle after a compare write, **not** the `intr_o` pin, which lags by a flop in `prim_intr_hw`.
- The two wrap gaps (G02, G18) are almost the same property; they are not independent evidence.

### Update to step O: closing the holes the mutation check found

**What was missing.** Two holes: nobody caught `>` in place of `>=` (`strict_compare`), and G22 missed the
"lower-only update" bug (`update_lower_only`) that G23 caught.

**What I changed (hand-written, not AI output, kept apart from the AI's drafts):**
- **New property X01** (rule R21): when the timer is active and `mtime == mtimecmp` exactly, the interrupt must be
  high. Equal values are the only case where `>` and `>=` differ, so this is the discriminating test.
- **G22 strengthened.** Its AI-drafted guard used the already-merged signal `mtimecmp_update`, so a bug in how that
  signal is built was invisible. The guard now also fires on the two raw write strobes, and the check also demands
  `mtimecmp_update == (lower strobe || upper strobe)`.
These live in `formal/rv_timer/manual_properties.json` (the AI's `assertions.json` is unchanged; the original G22 is
kept as `ai_original`). `results/rv_timer/manual_properties.md` shows the before and after text. Both pass the same
expression checks as the AI's drafts. They have **no assumptions**, and you should review them.

**Proof on the real RTL still holds:** 8 of 8 proven (the 7 from before plus X01), each with a reachable cover.

**Mutation matrix, before and after** (`results/rv_timer/mutation_compare.md`):
- Bugs caught by at least one property: **8 of 9 before, 9 of 9 after.**
- `strict_compare`: none before, **X01 now**. `update_lower_only`: G23 only before, **G22 and G23 now**.
- Property/bug runs that failed: 16 of 36 before, 19 of 42 after. 7 pairs changed, all involving X01 or G22;
  every other result is identical.

**Pairs that still survive, in simple words.** No bug is uncaught any more. The surviving pairs are a property
meeting a bug it was never about, and the properties are meant to work as a team:
- *Adder properties (G02, G18) never see compare bugs, and compare properties (G17, G20, X01) never see adder bugs.*
  Different lines of the RTL.
- *X01 survives the signed and low-32-bit compare bugs.* Two equal numbers compare the same signed or unsigned, so
  equality cannot expose them. G17 and G20 catch those.
- *G17, G20 survive `strict_compare`.* They only look at cases where the numbers differ, which is exactly why X01 exists.
- *G19 survives most compare and adder bugs.* G19 is conditional: "if the counter skips past the compare value, no
  interrupt fires". It is only caught by the signed compare. For `saturating_add` its cover is unreachable, because
  that bug removes the skip entirely and the property goes quiet. G02 and G18 are what catch that bug, so G19 should
  not be read as protection against it.

**Still true:** these are mutants I chose, so "9 of 9" means "the bugs I thought of", not "every possible bug".

## Step P: AI failure taxonomy

**What it is.** `results/rv_timer/failures.md` lists the ways the AI (and some checks) got things wrong, how often each
was **observed**, and which check caught it. It is generated by `eval/failures.py` from the saved result files, so no
number is typed by hand. Entries that were **seeded** (planted by me to test a check) are kept apart from real misses.

**What the real run shows:**
- **Invented quotes:** 0 of 46 rules (I) and 0 of 138 links (J) were rejected. In step N, **1 of 8 replies** was
  rejected (G19 quoted RTL that is not in the file). The quote check caught it.
- **Wrong links:** none of the AI links I hand-labeled were wrong (0 wrong signals, 0 wrong tests).
- **SVA failures:** none in the real run. All 8 properties proved on the first try and every cover was reachable.
  Wrong timing was seen only as a **seeded** test, and the AI repaired it. The reset behavior is fixed by the template,
  so the AI cannot get it wrong.
- **The big miss is not on the planned list:** 18 of 25 candidate gaps were false alarms, because the extractor turns
  limitations, software advice, configuration facts and width facts into "requirements". Only your review caught this.
- **The evidence checker caught nothing:** 30 evidenced, 0 unevidenced. It is a weak filter here (see Step K).
- **Mutation testing caught two real weaknesses** (G22's guard, and no property for `>` vs `>=`).

**Limits:** only the final run's outputs are saved, so earlier development runs are not counted. "0 observed" means
none were found among the cases I could check, not that the AI never fails.

## Step Q: scoring

**What it does.** `python -m eval.score` computes every figure from the saved results and your two CSVs and writes
`results/rv_timer/scores.md` and `scores.json`. The only things not computed are your time estimates (see below).

**Linker vs your 36 hand labels.** A label row counts as "proposed" when a rule from that feature's block in
`rv_timer.hjson` linked that candidate (`eval/matching.py`).
- Confusion matrix: TP 8, FP 0, FN 20, TN 8. **Precision 8/8 = 100%, recall 8/28 = 29%.**
- **Do not read the 100% on its own:** it rests on 8 labeled proposals, and the AI made **21 more links on those same
  rules that were never labeled**, so their quality is unknown.
- **The low recall is mostly granularity.** Labels are per feature and the AI links per rule: if any of the 46 rules
  linked a labeled candidate, recall would be **26/28 = 93%** (a deliberately lenient upper bound). It is not the headline.
- **Recall is measured only on the 36 labeled rows.** I added no extra labeled candidates.

**Gaps:** 25 flagged; you confirmed **0 real**, sent 7 to formal, called 18 false alarms. Honestly: the gap hunter's
useful yield was 7 of 25 (28%).

**Closure:** 7 of 7 gaps sent to formal are proven (100%), 0 refuted, 0 vacuous, 0 gave up. 7 of the 25 flagged gaps
were closed by proof; the other 18 were dismissed by you. All 8 properties are proven; G22 (revised) and X01 are
hand-made.

**Time.** Measured: 16 AI calls in the real run took about 6.7 minutes (about $1.95); the solver runs each
took under a second. **Your manual-trace estimate and review time are NOT provided**: they are blank in
`eval/time_estimate.json`. I did not guess them. Fill them (hours) and re-run `python -m eval.score`.

## Step R: results report

`results/rv_timer/report.md`, generated by `python -m eval.report` from the saved files, so no figure is typed by hand.
It has: summary, metrics table, the confirmed gap list, the best finding, the mutation check, a failure-taxonomy
summary, and known limitations.

**What it says, plainly.** 46 rules, 40 testpoint links and 98 signal links, all quotes verified. 25 gaps flagged: you
confirmed 0 real, sent 7 to formal, and called 18 false alarms. All 7 are proven. **No RTL bug was found, and none is
claimed.** The best finding is that the repo's own FPV files are empty `TODO` placeholders and no formal assertion
observes any rule; Atlas filled part of that with 8 machine-checked properties and showed they can fail (9 of 9
planted bugs caught).

**A minor incidental finding:** in `programmers_guide.md` lines 104 and 106, the links for `INTR_STATE0`,
`COMPARE_LOWER0_0` and `COMPARE_UPPER0_0` point to `spi_device.hjson` instead of `rv_timer.hjson`. I saw it while
checking a quote, not through a dedicated check, so it is reported as incidental.

**Limitations stated in the report:** UVM tests not run (commercial simulator); formal covers 6 properties on
`timer_core.sv` and 2 on the interrupt-clear path of `rv_timer.sv`; proofs are k-induction at depth 16 / 12 with the
induction step passing and no assumptions, for that harness only; the properties are not yet reviewed by you; the
mutants are mine; link recall is measured on 36 labeled rows only; and **the manual-trace time comparison is not
provided** because you have not filled `eval/time_estimate.json`.

## Step S: graph view (optional)

`python -m atlas.graph.view` writes `results/rv_timer/graph.html`, one self-contained page that opens in any browser
(no internet needed). Signals sit on the left, rules in the middle, testpoints and tests on the right. **Pick a rule in the menu, click it, or
open `graph.html#R21`** and the page dims everything except that rule's path. The side panel then shows the rule quote and
source line, each AI link with its confidence and the evidence checker's label, your gap verdict and reason, and the formal
result with the property text. Rule colors: green = gap sent to formal and proven, grey = false alarm, blue = linked with no gap.

Everything shown is read from the saved result files. The AI links are labeled as suggestions.

**How I checked it:** I loaded the page in headless Chrome, caught a real JavaScript error (a name clash with pyvis, fixed) and a
bad layout (everything squeezed into a strip, fixed with explicit positions), then screenshot-checked R21 (4 evidenced
testpoints), R41 (the proven G20), and R06 (no testpoint, false alarm). **Limit:** I did not test it by hand in an interactive
browser, only through headless screenshots opened at `#R21`, `#R41` and `#R06`; the 14 testpoints, 13 tests and 35 signals shown are
only those that some AI link reaches.

## Step T: one-command run

`python -m atlas run --ip rv_timer` runs steps C through S in order. Each stage runs in its own process, is timed, and its
output is saved under `results/rv_timer/run_logs/`; a summary goes to `run_summary.json`. Options: `--dry-run` (list
stages), `--skip-view`, `--refresh-ai`. Only `--ip rv_timer` is supported (the parsers read `hw/ip/rv_timer`).

**Three kinds of stage:**
- **Deterministic** stages always re-run from the source files.
- **AI stages (I, J, N) reuse their saved outputs by default.** A fresh AI run produces different rules and so different
  gap numbers (G01, G02...), which would no longer match your review sheet. `--refresh-ai` re-runs them (about 16 calls,
  about 7 minutes), and you must then redo H and M by hand.
- **Your steps (H, M) read your CSV files.** If a file is missing, the run writes the blank template and stops; if it is
  incomplete or no longer matches the gaps, it stops and prints the exact problem. Exit code 2 means "waiting for you";
  1 means a stage failed; 0 means everything ran.

**What I checked:**
- The full run finished in **about 22 seconds** with exit code 0 (about 21 s of that is the mutation check and the proofs).
- It **reproduced the committed results**: `evidence.json` had identical content (only key order differed, left over from
  my step-K refactor), and the only other changes were timestamps inside the SymbiYosys logs.
- The gates work: with a blank verdict it stopped at M with the exact problem; with the review sheet deleted it wrote
  a blank template and stopped with exit code 2. Your sheet was restored byte-for-byte afterward.

**Limits:** the 22 seconds does not include AI time (the AI steps were reused). The measured AI time for those steps is
in the score report (16 calls, about 6.7 minutes). A `--refresh-ai` run was **not** tested end to end here, because it would
replace your rules and gap numbers.

## Step U: README

`README.md` now has the problem, the architecture (a diagram and a step table with which steps use the AI), the trust model (seven rules), how to run it in one command, the results summary, known failure modes, and where it goes next
(more IPs, nightly runs, change-impact tracing from git diffs, moving the proven properties into `fpv/`).

**How I checked it:** I cloned the committed repo into a scratch folder, linked in the two ignored folders (`opentitan/`, `tools/`), and ran the one
command. That found **two real bugs**, both of the same kind: results depended on whether `opentitan/` was a symlink, because a path was compared in resolved
and unresolved form. One broke the label matching (precision showed "n/a"), the other flipped the testpoint `scope` field. Both are fixed
and the fresh clone now reproduces the committed results; only timing and solver-log timestamps differ. Every number in the README was
cross-checked against the freshly generated `scores.json` and `run_summary.json`.

**Limits stated in the README:** built and tested only on macOS arm64; the Anthropic API path is written but untested; `--refresh-ai` was not tested
end to end; and the results are for one IP and 36 labeled rows. The time comparison against a manual trace is still **not provided** because it needs your estimate.

## Extra check 1: lint (Verilator)

**What it does.** `python -m atlas.lint.run_lint` runs `verilator --lint-only -Wall` on the original `timer_core.sv` and on every
generated formal harness (8 of them) and saves one log per target in `results/rv_timer/lint/`, plus a summary (`lint.md`, `lint.json`).
Lint is a static check for suspicious code. **It says nothing about behavior.** Nothing is suppressed; `-Wno-fatal` only stops Verilator
from aborting at the first warning so the whole log is written.

**Result, reported as it came:**
- **`timer_core.sv`: 0 warnings, 0 errors.**
- The 8 harnesses: **170 warnings, 0 errors**, and only four kinds: start values on the harness's state variables (`PROCASSINIT`, 90, by design for formal),
  signals the template declares that one property does not use (`UNUSEDSIGNAL`, 64), a file-name style rule (`DECLFILENAME`, 8), and `rst_ni` being used both
  asynchronously (inside `timer_core`) and synchronously (in the harness history registers) (`SYNCASYNCNET`, 8). That last one is harmless in the formal model but would
  be a clock-domain smell in real hardware, so I listed it as "worth knowing". There is no width or logic warning, so none points at an AI-written expression.
- The two harnesses on the real `rv_timer` also compile 78 OpenTitan library files, which add **224 warnings in code I did not write** (counted twice, once per harness).
  One kind, `WIDTHEXPAND` in `prim_diff_decode.sv`, is a real width mismatch in OpenTitan's library. It is not in the RTL we verify and I did not investigate it.

**How I checked the linter itself:** a self-test (`--selftest`) feeds it a file with an undeclared name (it reports an error) and an 8-bit to 4-bit assignment (it reports
`WIDTHTRUNC`), so it is not a step that cannot fail. I also fixed my first summary table, which attributed some OpenTitan warnings to the harness; it now counts every warning by code **and** origin.

**Limits:** lint is Verilator's opinion only. Another lint tool would produce a different list.

## Extra check 2: directed simulation of timer_core

**What it is, and what it is not.** A small self-checking testbench (`sim/rv_timer/tb_timer_core.sv`) wrapped around the unmodified
`timer_core.sv`. **It complements the formal proofs. It is not the OpenTitan UVM testbench**, which needs a commercial simulator and the full
environment. The only thing I model outside `timer_core` is `rv_timer`'s register feedback (`mtime` loads `mtime_d` on a tick), because in `rv_timer` that register is
what feeds `timer_core`. A simulation shows only the cases it runs; a proof covers all of them.

**The four cases (19 automatic checks, each printed PASS or FAIL):**
1. *G02 / G18, wrap at the top:* `mtime = 0xFFFF_FFFF_FFFF_FFFF`, step 1 gives 0 (not stuck, not saturated), counting continues 1, 2; a step of 255 from `0x...FE` gives `0xFD`; the sum is compared against an independent 65-bit addition.
2. *G19, step skips the target across the wrap:* compare value `0x...FF`, `mtime = 0x...FE`, step 3: `mtime` jumps to 1 and the interrupt is never high in any cycle.
3. *G20, compare below the count fires at once:* writing compare 500 under `mtime` 1000 raises the interrupt in the same cycle; top bit set against a small value still fires (so the compare is unsigned); an inactive timer stays quiet.
4. *X01, equal fires:* equal values fire; one below does not; counting up it rises exactly when `mtime` reaches the compare value and stays high.

**Result:** 19 of 19 checks pass with Icarus Verilog. I ran the same testbench with Verilator as an independent second simulator and every check agrees.
The cycle-by-cycle waveform is in `results/rv_timer/sim/tb_timer_core.vcd` (open with GTKWave). For slides, each case has a table in `sim.md` and a picture
(`waveforms/case1` to `case4`, `.png` and `.svg`), both generated from the VCD, not typed by hand. The PNGs come from headless Chrome and are skipped if Chrome is not installed (the SVGs are always written).

**Can the checks fail? (negative control)** All 19 passing proves little unless a bug would make some fail. So the same testbench runs on the 6 planted `timer_core` bugs from the mutation check:
- Caught by simulation: signed compare, strict `>` instead of `>=`, comparing the next value, saturating add, wrap to zero (5 of 6).
- **Not caught: `low32_compare`** (compare uses only the low 32 bits). None of my directed examples has operands that differ only above bit 31 in the way that would expose it. The formal proofs do catch it. That is
  a good, honest illustration of why a handful of examples cannot replace a proof, and I report it as a weakness of the simulation, not hide it.

**What I fixed while building it:** my first waveform tables had leftover rows from the previous case at the top of each case, and case 3 showed the compare write and the interrupt in
one row so you could not see "before". I added a clock cycle between them and dropped the setup rows.

**Limits:** four hand-picked cases, not a regression suite; `timer_core` only (not `rv_timer`'s bus, register or interrupt-latch logic); the samples are one per clock cycle, so they show cycle-level behavior, not combinational glitches.
The Verilator cross-check adds about 16 seconds (it compiles C++), which is why the full one-command run is now about 43 seconds.

## Extra check 3: change-impact tracer

**The question it answers.** Someone changes a line of RTL or the testplan. What does that touch, and what do we have to re-check?
`python -m atlas.impact --diff change.diff` (also `--worktree`, `--rev A..B`, or `-` for stdin) reads a git diff and uses the graph to answer.

**How it works.**
1. It reads the diff on the **old** side, because the graph describes the checkout as it is now. Every removed or replaced line counts as changed; a pure addition counts as touching the lines before and after it.
   It compares the diff's old lines with the file on disk and warns if they differ (the diff was made against another version).
2. It maps the changed lines to the graph: RTL signals and wiring edges by line, testpoints, tests and sequences by the extent of their entry, rule source text,
   and **AI links whose quoted evidence sits on a changed line** (those quotes must be re-checked).
3. It walks the graph: signal to rules, testpoint to tests and rules, sequence to the tests that run it and the sequences that extend it.
   Rules come in three tiers: *direct*, *reached across a module port*, and *same file only*.
4. **Which proofs to re-run is exact, not a guess.** A proof reads only the RTL files its harness compiles plus its own harness file, so it must be re-run if and only if one of those files changed.
   It prints the command, now possible because `prove.py` got `--only=G22,G23` (it re-proves just those and keeps the others' saved results). It also says whether to re-run lint and the simulation.

**Demo (three small changes, each a real `git diff` made in a throwaway repo; `opentitan/` is never edited; diffs are in `demo/impact/`):**
- `>=` to `>` in `timer_core.sv`: 12 rules directly affected, 7 more across a module port, **8 of 8 proofs to re-run**, plus lint and the simulation.
- One line in `rv_timer.sv` (compare write no longer enables the interrupt-state write): 4 rules directly, **only G22 and G23** to re-run (the `timer_core` proofs do not compile `rv_timer.sv`).
- A wording change inside one testpoint of the testplan: 1 rule, 1 test, **no proof needs re-running**, because no RTL changed.

**Checked against reality, not just by eye.** The mutation check already ran the proofs on each planted bug, so I know which proofs really failed. The self-test gives the tracer each
bug's real diff and checks that **every proof that really failed is on its re-run list: true for all 9 bugs.** I also compared a cheaper rule (re-run only proofs that quote a changed line):
it would have missed **3** failing proofs (G19 on the signed-compare bug, which quotes the adder but fails on the compare; G22 and G23 on the lower-only bug, which quote line 82 but depend on line 75).
That is why the tracer uses file dependence. This test is partly by construction (the rule is "compiles the changed file"); its value is showing the rule is safe and that the cheaper one is not.

**What I fixed or found while testing it:** the graph has no node for the base sequence `rv_timer_base_vseq` (every other sequence extends it), so a change there traced to nothing; it now maps `*_vseq.sv` files by name
and treats shared DV environment files as affecting every test (a change to the base sequence reaches 9 sequences, 19 tests, 23 testpoints and 23 rules). A replaced line was also counting its neighbours; fixed.
`--rev HEAD~1` fails with a clear message because the `opentitan/` checkout is a one-commit shallow clone.

**Limits (printed in every report):**
- The **rule list can miss rules**: part of the rule links are AI-made and their recall on your hand labels is low. The proof list does not have this problem.
- **Downstream data flow through assignments is not traced** (the graph has no expression-level data flow); a changed signal reaches its own rules and the signal across a module port, not everything computed from it.
- A file that is not in the graph (for example a shared library module) gets no rules traced; the report says so, so an empty rule list is not read as "no impact".
- Entry extents run from an entry's first line to the next entry's first line, because the graph stores start lines only.
- The tracer **re-runs more than it needs**: every proof that compiles the changed file. Choosing proofs by cone of influence is future work.

## Property review (human gate)

You reviewed all 8 formal properties; the verdicts are in `eval/property_review.csv` (yours, never filled by Atlas) and rendered in `results/rv_timer/property_review.md` and the report.
**7 approved** (G02, G17, G19, G20, G22 hand-revised, G23, X01) and **1 partly** (G18).

**G18, your note:** the property proves the wrap, but the rule (R39) also says mtime keeps counting after the wrap. The property only checks the first step after the wrap, and does not check that
`rv_timer` loads the value. So G18 is proven but narrower than its rule: that rule is **only partly verified** and the gap is not fully closed. No follow-up property is written yet; that needs your decision.
(For context only: the directed simulation does show mtime counting 0, 1, 2 after a wrap, but it models the register feedback itself rather than testing `rv_timer`'s, so it does not close G18 either.)

**The gate:** the one-command run now has a "your property review" stage. Like H and M, it stops with exit code 2 and the exact problem if the file is missing or any property lacks a verdict
(a `partly` or `rejected` verdict needs a reason), and it never overwrites your file.
