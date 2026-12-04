"""Step T: the one-command run, steps C through S.

    python -m atlas run --ip rv_timer [--refresh-ai] [--skip-view] [--dry-run]

Each stage is one of the commands you ran step by step, run in order in its own process, timed, with its output saved in
results/rv_timer/run_logs/. A summary goes to results/rv_timer/run_summary.json.

Three kinds of stage:
  det   deterministic: always re-run from the source files.
  ai    steps I, J and N. By DEFAULT the saved AI outputs are reused (rules.json, links.json, assertions.json), because a fresh
        AI run gives different rules and therefore different gap numbers, which would no longer match your review sheet.
        `--refresh-ai` re-runs them (about 16 AI calls). After that you must redo your own steps H/M by hand.
  gate  steps H and M need YOU. They read eval/labels.csv and eval/gap_review.csv. If a file is missing the template is made and
        the run stops; if it is incomplete or does not match the current gaps the run stops with the exact problem.
Exit code: 0 all stages ok, 1 a stage failed, 2 stopped at a gate waiting for you.
"""
import argparse
import json
import subprocess
import sys
import time

from atlas.ingest.common import REPO_ROOT

R = REPO_ROOT / "results" / "rv_timer"
LOGS = R / "run_logs"
PY = [sys.executable, "-m"]

# (letter, name, kind, command module + args, output that makes an `ai` stage skippable)
STAGES = [
    ("C", "registers: parse the hjson", "det", ["atlas.ingest.regs_hjson"], None),
    ("C", "registers: cross-check against generated RTL package", "det", ["atlas.ingest.regs_crosscheck"], None),
    ("D", "testplans: parse with imports", "det", ["atlas.ingest.testplans"], None),
    ("E", "sim config: tests and sequences", "det", ["atlas.ingest.sim_cfg"], None),
    ("F", "RTL: modules, signals, wiring", "det", ["atlas.ingest.rtl"], None),
    ("G", "graph: merge, validate, save", "det", ["atlas.graph.store"], None),
    ("H", "your hand labels", "gate", ["eval.make_labels"], R.parent.parent / "eval" / "labels.csv"),
    ("I", "AI: extract rules", "ai", ["atlas.agents.extract_rules"], R / "rules.json"),
    ("J", "AI: link rules to testpoints and signals", "ai", ["atlas.agents.link_rules"], R / "links.json"),
    ("J", "graph: add the AI layer and save", "det", ["atlas.graph.store"], None),
    ("K", "evidence checker", "det", ["atlas.evidence.checker"], None),
    ("L", "gap hunter", "det", ["atlas.gaps.hunter"], None),
    ("M", "your gap review", "gate", ["eval.make_gap_review"], R.parent.parent / "eval" / "gap_review.csv"),
    ("N", "AI: draft properties for your unsure gaps", "ai", ["atlas.agents.write_sva"], R / "assertions.json"),
    ("N", "formal: write harnesses (AI drafts + hand-written changes)", "det", ["atlas.formal.props"], None),
    ("N", "your property review", "gate", ["eval.make_property_review"], R.parent.parent / "eval" / "property_review.csv"),
    ("lint", "Verilator lint of timer_core.sv and every harness", "det", ["atlas.lint.run_lint"], None),
    ("O", "formal: mutation check on a copy of the RTL", "formal", ["atlas.formal.mutation"], None),
    ("O", "formal: prove and cover every property (AI retry loop if needed)", "formal", ["atlas.formal.prove"], None),
    ("O", "formal: before/after mutation comparison", "det", ["atlas.formal.compare"], None),
    ("sim", "directed simulation of timer_core.sv (Icarus + Verilator cross-check)", "sim", ["atlas.sim.run_sim"], None),
    ("impact", "change-impact tracer: demo diffs and self-test against the planted bugs", "det", ["atlas.impact", "--demo", "--selftest"], None),
    ("P", "AI failure taxonomy", "det", ["eval.failures"], None),
    ("Q", "scoring", "det", ["eval.score"], None),
    ("R", "results report", "det", ["eval.report"], None),
    ("S", "graph view (HTML)", "view", ["atlas.graph.view"], None),
]


def run_cmd(args, log):
    t = time.time()
    p = subprocess.run(PY + args, cwd=REPO_ROOT, capture_output=True, text=True, env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    log.write_text(f"$ python -m {' '.join(args)}\n\n{p.stdout}\n{p.stderr}")
    return p.returncode, time.time() - t, p.stdout.strip().splitlines()[-1:] or p.stderr.strip().splitlines()[-1:]


def gate(letter, module, path):
    """-> (ok, message). Creates the template when the file is missing."""
    if not path.exists():
        rc, _, _ = run_cmd([module], LOGS / f"{letter}_template.log")
        return False, f"{path.name} did not exist; I created the blank template. Fill it in, then re-run."
    rc, _, last = run_cmd([module, "--check"], LOGS / f"{letter}_check.log")
    if rc != 0:
        tail = (LOGS / f"{letter}_check.log").read_text().strip().splitlines()[-6:]
        return False, f"{path.name} is not ready:\n    " + "\n    ".join(tail)
    return True, " ".join(last)


def main(argv):
    ap = argparse.ArgumentParser(prog="python -m atlas")
    ap.add_argument("command", choices=["run"])
    ap.add_argument("--ip", required=True)
    ap.add_argument("--refresh-ai", action="store_true", help="re-run the AI steps I, J, N (changes rules and gap numbers)")
    ap.add_argument("--skip-view", action="store_true", help="skip the optional HTML graph (step S)")
    ap.add_argument("--dry-run", action="store_true", help="list the stages and what each would do, then stop")
    a = ap.parse_args(argv)
    if a.ip != "rv_timer":
        print(f"Only --ip rv_timer is supported: the parsers read hw/ip/rv_timer (got {a.ip!r}).")
        return 1
    LOGS.mkdir(parents=True, exist_ok=True)

    print(f"Atlas run: {a.ip}   (AI steps: {'REFRESH' if a.refresh_ai else 'reuse saved outputs'})\n")
    rows, t0 = [], time.time()
    for letter, name, kind, cmd, out in STAGES:
        label = f"{letter}  {name}"
        if kind == "view" and a.skip_view:
            rows.append({"step": letter, "name": name, "kind": kind, "status": "skipped", "seconds": 0}); print(f"  - {label}: skipped"); continue
        if kind == "ai" and not a.refresh_ai and out.exists():
            rows.append({"step": letter, "name": name, "kind": kind, "status": "reused saved output", "seconds": 0})
            print(f"  = {label}: reused {out.relative_to(REPO_ROOT)}"); continue
        if a.dry_run:
            print(f"  ? {label} [{kind}]: python -m {' '.join(cmd)}"); continue
        if kind == "gate":
            t = time.time()
            ok, msg = gate(letter, cmd[0], out)
            rows.append({"step": letter, "name": name, "kind": kind, "status": "ok" if ok else "WAITING FOR YOU", "seconds": round(time.time() - t, 1), "note": msg})
            print(f"  {'+' if ok else '!'} {label}: {msg}")
            if not ok:
                write_summary(a, rows, t0, stopped=letter)
                print(f"\nStopped at step {letter}: this step needs you. Nothing after it was run.")
                return 2
            continue
        rc, secs, last = run_cmd(cmd, LOGS / f"{letter}_{cmd[0].split('.')[-1]}.log")
        rows.append({"step": letter, "name": name, "kind": kind, "status": "ok" if rc == 0 else f"FAILED (exit {rc})", "seconds": round(secs, 1),
                     "log": str((LOGS / f'{letter}_{cmd[0].split(".")[-1]}.log').relative_to(REPO_ROOT))})
        print(f"  {'+' if rc == 0 else 'X'} {label}  ({secs:.1f}s)" + ("" if rc == 0 else f"\n      see {rows[-1]['log']}"))
        if rc != 0:
            write_summary(a, rows, t0, stopped=letter)
            return 1
    if a.dry_run:
        return 0
    write_summary(a, rows, t0)
    print(f"\nDone in {time.time() - t0:.0f}s. Report: results/rv_timer/report.md   Graph: results/rv_timer/graph.html   Summary: results/rv_timer/run_summary.json")
    return 0


def write_summary(a, rows, t0, stopped=None):
    by_kind = {}
    for r in rows:
        by_kind[r["kind"]] = round(by_kind.get(r["kind"], 0) + r["seconds"], 1)
    doc = {"ip": a.ip, "refresh_ai": a.refresh_ai, "stopped_at": stopped, "total_seconds": round(time.time() - t0, 1),
           "seconds_by_kind": by_kind, "stages": rows}
    (R / "run_summary.json").write_text(json.dumps(doc, indent=1) + "\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
