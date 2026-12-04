# Atlas: A-to-Z Build Plan

**Owner:** Janvi Rochlani
**For:** ChipAgents FDE take-home, presented Friday Dec 4, 4:00 PM PST to Keller Huckaby
**Design:** OpenTitan `hw/ip/rv_timer` (formal proofs on `rtl/timer_core.sv`)

---

## 0. What we are building (read this first)

**One-liner:**
> "On a real chip, nobody can quickly answer *'is this requirement actually verified?'* Atlas reads the spec, finds the rules nothing really checks, writes assertions to fill those holes, and uses a formal tool (math, not AI) to prove whether each assertion is right."

**The five steps of the product:**

1. **Read the rules.** AI reads the rv_timer spec and lists every requirement, each with a quote and its source file and line.
2. **Match rules to tests.** AI proposes which testpoint (and which RTL signal) covers each rule, with a confidence score and quoted evidence. A deterministic **evidence checker** then reads the real test code to confirm the test actually touches that behavior.
3. **Find the holes.** Rules with no testpoint, or with a testpoint whose code never touches the behavior ("covered on paper, not in code").
4. **Fill the holes.** For each confirmed hole that `timer_core.sv` implements, AI drafts an SVA assertion plus a cover property. SymbiYosys proves or refutes it.
5. **Catch the AI's mistakes.** Every AI error (wrong signal, sounds-related test, missed import, wrong timing, wrong reset assumption, vacuous proof) is logged with the check that caught it.

**Trust model (say this out loud in the talk):**
- `parsed` edges come from tools and files (reliable).
- `ai` edges are suggestions with confidence plus evidence (not trusted until checked).
- `proven` means SymbiYosys passed **and** the cover property was reached (not vacuous).
- **Janvi approves** every gap and every assertion before it counts.

> "The AI doesn't get trusted. It gets checked."

---

## 1. Rules for Claude Code (follow on every step)

1. Do **one lettered step at a time**. Stop after each step, show the result, and wait for "next".
2. After each step, append a short plain-English explanation to `EXPLAIN.md` (what was built, why, and how it works), written so Janvi can explain it in an interview.
3. **Never invent numbers.** Every metric must come from a script output or Janvi's hand labels.
4. Every AI prompt lives as a versioned file in `prompts/` (not buried in code).
5. Every AI call saves its raw input and output to `results/rv_timer/ai_logs/`.
6. Everything must run with **one command**: `python -m atlas run --ip rv_timer`.
7. Keep code simple and readable. Prefer small files with clear names.
8. For AI calls, use Claude Code headless mode (`claude -p`) through `subprocess`, or the Anthropic API if `ANTHROPIC_API_KEY` is set. Put this behind one function, `atlas/llm.py: ask(prompt) -> str`.
9. Do not modify anything inside `opentitan/`. Read only.

---

## 2. Repo layout

```
atlas/
  README.md
  ATLAS_PLAN.md
  EXPLAIN.md
  requirements.txt
  atlas/
    __main__.py          # one-command entry point
    llm.py               # single AI call wrapper
    ingest/              # parsers: hjson, testplan, sim_cfg, RTL (parsed edges)
    graph/               # schema, store, gap hunter
    agents/              # rule extractor, linker, closer
    evidence/            # deterministic evidence checker
  prompts/               # every prompt as a file
  formal/                # .sby templates, harness, generated properties
  eval/
    labels.csv           # Janvi's hand labels (made BEFORE seeing AI output)
    score.py             # precision, recall, confusion matrix
  results/rv_timer/
    graph.json
    rules.json
    links.json
    evidence.json
    gaps.md
    proofs/              # .sby files, logs, counterexample VCDs
    failures.md          # AI failure taxonomy
    report.md
  demo/
    script.md
  tools/                 # OSS CAD Suite (gitignored)
```

---

## 3. The A-to-Z steps

### Tonight (Thursday)

**A. Repo setup** (10 min)
Create the folder layout above, `git init`, a `.gitignore` (ignore `tools/`, `opentitan/`, `__pycache__`), `requirements.txt` (hjson, networkx, pyslang, pyvis), and a README skeleton.

**B. Formal toolchain go/no-go** (30 min) - do this early to de-risk
Install the YosysHQ **OSS CAD Suite** for macOS Apple Silicon into `./tools` (no admin rights). Write one trivial assertion on `rtl/timer_core.sv` (for example: `intr` is only high when the timer is active and `mtime >= mtimecmp`), plus a cover property, and run SymbiYosys. Report PASS or FAIL in simple words.
- If Yosys cannot read the file, try `read_verilog -sv -formal`, then `sv2v` to convert to plain Verilog.
- If it still fails, stop and tell Janvi. Steps C-M still work without formal.

**C. Parse the register hjson** (20 min)
From `data/rv_timer.hjson`: features (e.g., `RV_TIMER.ENABLE`), registers, fields, access types, reset values. Nodes: `feature`, `register`, `field`. Edges: `has_field` (parsed).

**D. Parse the testplans, resolving imports** (30 min)
From `data/rv_timer_testplan.hjson` and `data/rv_timer_sec_cm_testplan.hjson`, plus any imported shared testplans under `hw/dv/tools/dvsim/`. Nodes: `testpoint` (name, description, stage, tests). Edges: `planned_by` testpoint -> test (parsed). Record any explicit feature -> testpoint links that already exist in the files.

**E. Parse the existing tests** (20 min)
From `dv/rv_timer_sim_cfg.hjson` and its imports: which tests actually exist, and which sequence class each test runs. Edge: `runs_sequence` test -> sequence file (parsed). Flag testpoints whose tests do not exist.

**F. Parse the RTL** (30 min)
Use pyslang on `rtl/rv_timer.sv` and `rtl/timer_core.sv`: modules, ports, internal signals, instantiations. Edges: `instantiates`, `has_signal` (parsed). Map register fields to RTL signals through the generated `rv_timer_reg_top.sv` where possible (parsed).

**G. Build and export the graph** (15 min)
Combine C-F into one NetworkX graph. Every edge has `source="parsed"`. Save `results/rv_timer/graph.json` and print counts of each node and edge type.

**H. Janvi's hand labels** (45 min) - Janvi does this, NOT the AI
Generate `eval/labels.csv` as a blank template: one row per (feature or doc requirement, candidate testpoint, candidate signal). Janvi fills in `is_correct_link` (yes/no) by reading the spec, testplan and RTL herself, **before looking at any AI output**. Target about 40 rows.

**I. Rule extractor (AI)** (40 min)
Prompt file: `prompts/extract_rules.md`. Input: features from rv_timer.hjson, `README.md`, `doc/theory_of_operation.md`, `doc/programmers_guide.md`. Output `rules.json`: each rule has `id`, `text`, `quote`, `source_file`, `line`, `kind` (functional, register, reset, interrupt, security). Then check every quote actually appears in the source file; drop or flag any rule whose quote is not found (a hallucination check).

**J. Linker (AI)** (45 min)
Prompt file: `prompts/link_rules.md`. For each rule, propose: the testpoint(s) that cover it and the RTL signal(s) that implement it, with `confidence` (0-1) and quoted evidence from the testplan and RTL. Save `links.json`. Add to the graph as `source="ai"` edges `checked_by` (rule -> testpoint) and `realized_by` (rule -> signal). Verify every quoted RTL line and testplan text exists.

**K. Evidence checker (deterministic, no AI)** (45 min) - the key "new" piece
For each `checked_by` link: follow testpoint -> test -> sequence file, and also look at `dv/env/rv_timer_scoreboard.sv`, `dv/env/rv_timer_env_cov.sv`, `dv/sva/`, and `fpv/`. Check whether that code actually references the registers or signals tied to the rule. Label each link `evidenced` (code touches it) or `unevidenced` (covered on paper, not in code). Save `evidence.json` with the file and line found.

**L. Gap hunter (deterministic)** (20 min)
Write `results/rv_timer/gaps.md` listing three kinds of holes:
1. Rule with no testpoint.
2. Rule whose testpoint is `unevidenced`.
3. Rule whose RTL signal is not observed by any scoreboard, covergroup, or assertion.
Each gap shows the rule quote, what is missing, and the evidence searched.

**M. Janvi confirms gaps** (30 min) - human gate
Generate `eval/gap_review.csv`. Janvi marks each gap `real`, `false_alarm`, or `unsure` with a one-line reason. Only `real` gaps go to step N.

### Tomorrow morning (Friday)

**N. Closer: AI drafts assertions** (60 min)
Prompt file: `prompts/write_sva.md`. For each confirmed gap that `timer_core.sv` implements, draft:
- one `assert property` that captures the rule, and
- one `cover property` that proves the assertion's trigger can actually happen (vacuity check).
Generate a small formal harness in `formal/` that binds the properties to `timer_core`, with explicit reset handling.

**O. Formal run with SymbiYosys** (45 min)
Run each property in `prove` mode (state the depth or k-induction used) and `cover` mode. Retry loop: if a property fails, give the AI the counterexample log, let it decide whether the property or the RTL is wrong and say why, and retry at most 3 times. Record each verdict: `proven`, `refuted_with_counterexample`, `vacuous` (cover unreachable), or `gave_up`. Save logs and VCDs in `results/rv_timer/proofs/`.
- A counterexample that survives Janvi's review is a headline finding.

**P. AI failure taxonomy** (30 min)
Write `results/rv_timer/failures.md`: every AI miss from steps I, J, N and O, tagged by cause, with the check that caught it:

| Cause | Caught by |
|---|---|
| Quote not in source (hallucination) | Quote check (I, J) |
| Wrong signal with a similar name | Hand labels (H) / evidence checker (K) |
| Test name sounds related but code doesn't check it | Evidence checker (K) |
| Missed an imported testplan or test | Import resolution (D, E) |
| Wrong cycle timing in SVA | SymbiYosys counterexample (O) |
| Wrong reset assumption in SVA | SymbiYosys counterexample (O) |
| Vacuous assertion | Cover property (O) |

**Q. Scoring** (30 min)
`eval/score.py`: Linker precision and recall vs. `labels.csv`, a confusion matrix, gaps flagged vs. gaps confirmed real, and closure rate (proven / refuted / vacuous / gave up). Also time: Janvi's estimate of a manual trace of rv_timer vs. Atlas run time plus review time (clearly labeled as an estimate).

**R. Results report** (20 min)
`results/rv_timer/report.md`: metrics tables, the confirmed gap list, the best finding, the failure taxonomy, and known limitations (UVM tests not run because they need a commercial simulator; formal limited to `timer_core.sv`; bounded proof depth stated).

**S. Graph view** (20 min, optional)
A simple HTML graph (pyvis) of rules, testpoints, tests and signals, so the panel can click a rule and see its path. Cut this first if behind.

**T. One-command run** (15 min)
`python -m atlas run --ip rv_timer` runs C through R end to end. Steps that need Janvi (H, M) read her CSV files.

**U. README** (20 min)
Problem, architecture, trust model, how to run in one command, results summary, known failure modes, and a "where it goes next" section (more IPs, nightly runs, change-impact tracing from git diffs).

**V. GitHub** (10 min)
Push to a private GitHub repo and share it with luke@alphadesign.ai and keller@alphadesign.ai (or send a zip).

**W. Slide deck** (90 min) - about 10 slides
1. "Is this requirement verified?" Nobody can answer it quickly.
2. Today's manual trace: five artifacts read side by side, days per IP.
3. Atlas in one picture: 5 steps, parsed vs. AI edges, formal as the trust layer.
4. Where AI is trusted and where it is checked.
5. Live demo (or recorded).
6. Findings: confirmed gaps in OpenTitan rv_timer.
7. Numbers: precision/recall, gaps confirmed, closure rate, time.
8. Where AI was confidently wrong: the failure taxonomy, with real examples.
9. Where it goes: fits into testplan review and sign-off; human gates; what to cut at scale.
10. Close: "The AI doesn't get trusted. It gets checked."

**X. Demo script + backup recording** (20 min)
`demo/script.md`: run the command, open one rule and walk its path, show one `unevidenced` link, show one AI-written assertion getting proven, show one AI assertion the cover check rejected. Record a screen video as backup.

**Y. Q&A prep** (30 min)
Be ready to answer simply:
- How do you know an AI link is right? (Quotes checked, evidence checker, hand labels, precision/recall.)
- Isn't this just RAG? (No. RAG answers questions. Atlas produces checkable artifacts: gaps, proofs, counterexamples.)
- Covered by a test vs. checked by a test? (A test running something is not the same as a test checking it.)
- How do you catch vacuous assertions? (A cover property must be reachable.)
- What does the formal proof actually prove? (State the depth; bounded vs. k-induction.)
- Why not run the UVM tests? (Needs a commercial simulator; with a license, add per-test coverage as edges.)
- How does it scale? (Per IP, cached edges, re-link only what changed.)
- Where does the human gate belong? (Approving gaps and approving assertions before they count.)

**Z. Final checklist** (15 min)
- [ ] One command runs end to end
- [ ] README explains problem, architecture, trust model, results
- [ ] All prompts in `prompts/`
- [ ] `labels.csv` and `gap_review.csv` filled in by Janvi
- [ ] `report.md` has real numbers only
- [ ] `failures.md` has real examples
- [ ] Proof logs and counterexamples saved
- [ ] Repo shared with Luke and Keller by 3:30 PM
- [ ] Deck ready, demo video ready
- [ ] Practiced out loud twice

---

## 4. Cut order if behind

1. Graph view (S)
2. Formal retry loop (keep a single attempt per property)
3. Third gap type in L
4. **Never cut:** hand labels (H), gap review (M), failure taxonomy (P), honest numbers (Q)

## 5. Standout lines for the talk

- "The AI doesn't get trusted. It gets checked."
- "Traceability tells you a requirement has a test. Atlas tells you whether that test actually checks it."
- "Covered by a test and checked by a test are not the same thing."
- "I measured where the AI was confidently wrong, and built the check that catches each failure."
