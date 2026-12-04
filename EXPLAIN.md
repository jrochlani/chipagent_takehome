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
