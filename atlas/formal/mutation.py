"""Step O check: do the drafted properties notice a broken design?

A property that passes on the real RTL might be too weak to ever fail. So each property is also run against small,
deliberate bugs ("mutants") put into a COPY of the RTL in a temporary folder (opentitan/ is never touched).
A mutant is `killed` if the property fails on it. A mutant that survives shows what the property does not check.
Mutants are written by hand here, not by the AI.

Run it:  python -m atlas.formal.mutation        (writes results/rv_timer/proofs/mutation.json)
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from atlas.formal import harness as H
from atlas.formal.run_sby import run_gap
from atlas.ingest.common import IP_DIR, REPO_ROOT, rel

OUT = REPO_ROOT / "results" / "rv_timer" / "proofs" / "mutation.json"
TC = "timer_core.sv"
MUTANTS = [
    # name, target, file, (old text, new text), what the bug is
    ("signed_compare", "timer_core", TC, ("(mtime >= mtimecmp[t])", "($signed(mtime) >= $signed(mtimecmp[t]))"),
     "interrupt compare treats mtime and mtimecmp as signed numbers"),
    ("low32_compare", "timer_core", TC, ("(mtime >= mtimecmp[t])", "(mtime[31:0] >= mtimecmp[t][31:0])"),
     "interrupt compare looks at the low 32 bits only"),
    ("strict_compare", "timer_core", TC, ("(mtime >= mtimecmp[t])", "(mtime > mtimecmp[t])"),
     "interrupt needs mtime > mtimecmp instead of >="),
    ("compare_next_value", "timer_core", TC, ("(mtime >= mtimecmp[t])", "(mtime_d >= mtimecmp[t])"),
     "interrupt compares the NEXT counter value (mtime_d) instead of mtime"),
    ("saturating_add", "timer_core", TC, ("assign mtime_d = mtime + 64'(step);",
                                          "assign mtime_d = (mtime + 64'(step) < mtime) ? '1 : mtime + 64'(step);"),
     "counter sticks at all-ones instead of wrapping"),
    ("wrap_to_zero", "timer_core", TC, ("assign mtime_d = mtime + 64'(step);",
                                        "assign mtime_d = (mtime + 64'(step) < mtime) ? 64'd0 : mtime + 64'(step);"),
     "counter wraps to exactly zero, losing the remainder"),
    ("update_lower_only", "rv_timer", "rv_timer.sv",
     ("assign mtimecmp_update[0][0] = reg2hw.compare_upper0_0.qe | reg2hw.compare_lower0_0.qe;",
      "assign mtimecmp_update[0][0] = reg2hw.compare_lower0_0.qe;"),
     "only a write to COMPARE_LOWER0_0 counts as updating mtimecmp"),
    ("clear_value_dropped", "rv_timer", "rv_timer.sv",
     ("assign hw2reg.intr_state0[0].d  = intr_timer_state_d & ~mtimecmp_update[0][0];",
      "assign hw2reg.intr_state0[0].d  = intr_timer_state_d;"),
     "a compare write no longer forces the interrupt state to 0"),
    ("clear_enable_dropped", "rv_timer", "rv_timer.sv",
     ("assign hw2reg.intr_state0[0].de = intr_timer_state_de | mtimecmp_update[0][0];",
      "assign hw2reg.intr_state0[0].de = intr_timer_state_de;"),
     "a compare write no longer enables a hardware write to the interrupt state"),
]


def run_mutation(assertions):
    results = []
    tmp = Path(tempfile.mkdtemp(prefix="atlas_mut_")).resolve()   # resolve symlinks so relative paths work
    try:
        for name, target, fname, (old, new), desc in MUTANTS:
            src = (IP_DIR / "rtl" / fname).read_text()
            if src.count(old) != 1:
                raise ValueError(f"mutant {name}: the text to change must appear exactly once in {fname} (found {src.count(old)})")
            mut_dir = tmp / name
            mut_dir.mkdir()
            (mut_dir / fname).write_text(src.replace(old, new))
            files = [mut_dir / fname if Path(f).name == fname else f for f in H.rtl_files_for(target)]
            for a in assertions:
                if a["target"] != target:
                    continue
                gdir = tmp / f"{name}_{a['gap_id']}"
                gdir.mkdir()
                (gdir / "harness.sv").write_text(H.render_harness(a["target"], a))
                (gdir / "harness.sby").write_text(H.render_sby(a["target"], a["depth"], files, gdir))
                r = run_gap(gdir)
                results.append({"mutant": name, "bug": desc, "gap_id": a["gap_id"], "prove": r["prove"]["status"],
                                "cover": r["cover"]["status"], "killed": r["prove"]["status"] == "base_fail"})
                verdict = "KILLED" if results[-1]["killed"] else ("survived" if r["prove"]["status"] == "pass" else "NOT CONCLUSIVE")
                results[-1]["outcome"] = verdict.lower().replace(" ", "_")
                print(f"  {name:22s} {a['gap_id']}: prove={r['prove']['status']:15s} -> {verdict}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results


def main(argv):
    from atlas.formal.props import load_properties
    assertions = load_properties()
    res = run_mutation(assertions)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"mutants": [{"name": m[0], "target": m[1], "file": m[2], "bug": m[4]} for m in MUTANTS],
                               "properties": {a["gap_id"]: a.get("source", "ai") for a in assertions}, "results": res}, indent=1) + "\n")
    print(f"\n{sum(r['killed'] for r in res)} of {len(res)} property/mutant runs killed; {sum(r['outcome'] == 'not_conclusive' for r in res)} not conclusive. Saved {rel(OUT)}")


if __name__ == "__main__":
    main(sys.argv)
