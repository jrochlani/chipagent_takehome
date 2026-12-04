# Atlas

> The AI doesn't get trusted. It gets checked.

Atlas is a requirements-traceability and verification-gap tool for chip designs.
It reads a spec, finds the rules that nothing really checks, drafts assertions to
fill those holes, and uses a formal tool (SymbiYosys) to prove whether each
assertion is right.

Target design: OpenTitan `hw/ip/rv_timer` (formal proofs on `rtl/timer_core.sv`).

*(Skeleton only. Problem, architecture, trust model, results and failure modes
are filled in at step U. The full build plan is in [ATLAS_PLAN.md](ATLAS_PLAN.md).)*

## Setup

```
git clone <opentitan>  # expected at ./opentitan (read only, never modified)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```
python -m atlas run --ip rv_timer   # not built yet (step T)
```

## Layout

| Path | What lives there |
|---|---|
| `atlas/ingest/` | parsers: hjson, testplan, sim_cfg, RTL |
| `atlas/graph/` | graph schema, store, gap hunter |
| `atlas/agents/` | rule extractor, linker, closer (AI) |
| `atlas/evidence/` | deterministic evidence checker |
| `prompts/` | every AI prompt as a versioned file |
| `formal/` | SymbiYosys templates, harness, generated properties |
| `eval/` | hand labels and scoring |
| `results/rv_timer/` | graph, rules, links, evidence, gaps, proofs, report |
| `demo/` | demo script |
| `tools/` | OSS CAD Suite (gitignored) |
