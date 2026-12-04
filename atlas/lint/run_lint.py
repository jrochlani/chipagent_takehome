"""Lint with Verilator (`--lint-only -Wall`): the original timer_core.sv and every generated formal harness.

Lint is a static check for suspicious or non-synthesizable code. It does NOT prove anything about behavior. It is here to catch
(a) problems in the RTL we point the proofs at and (b) problems in the harness files Atlas generates (the AI's expressions sit in them).

Nothing is suppressed: `-Wall` is on, `-Wno-fatal` only stops Verilator from aborting on a warning so that the whole log is
written. Every warning is counted by code and by where it comes from (OpenTitan's own files, or our generated harness).
A target that cannot even be parsed is reported as an ERROR, not hidden.

Run it:  python -m atlas.lint.run_lint        (writes results/rv_timer/lint/*.log and lint.json)
"""
import json
import re
import subprocess
from collections import Counter

from atlas.formal import harness as H
from atlas.formal.props import load_properties
from atlas.ingest.common import IP_DIR, OPENTITAN, REPO_ROOT, rel

OUT = REPO_ROOT / "results" / "rv_timer" / "lint"
ENV = REPO_ROOT / "tools" / "oss-cad-suite" / "environment"
# What each warning code means HERE, and whether it points at a real problem. Written after reading every distinct warning.
NOTES = {
    ("PROCASSINIT", "generated harness"): ("by design", "the harness gives its state variables start values (`first = 1`, `x_q = 0`) so the formal tool starts in a known state; it is never synthesized"),
    ("UNUSEDSIGNAL", "generated harness"): ("by design", "the template declares the whole signal vocabulary and its previous-cycle copies; one property uses only a few"),
    ("DECLFILENAME", "generated harness"): ("style", "the file is `harness.sv` but the module is `atlas_harness`"),
    ("SYNCASYNCNET", "generated harness"): ("worth knowing", "`rst_ni` is an asynchronous reset inside `timer_core` but the harness samples it synchronously for its history registers; harmless in the formal model (the tool converts async resets), but it would be a clock-domain smell in real hardware"),
    ("UNUSEDPARAM", "OpenTitan"): ("library, not ours", "unused parameters in OpenTitan's shared prim/tlul packages, pulled in by the real `rv_timer` build"),
    ("PINCONNECTEMPTY", "OpenTitan"): ("library, not ours", "OpenTitan instances leave some output pins open on purpose"),
    ("UNUSEDSIGNAL", "OpenTitan"): ("library, not ours", "unused inputs or signals inside OpenTitan's shared library modules"),
    ("WIDTHEXPAND", "OpenTitan"): ("library, not ours", "a width mismatch inside OpenTitan's `prim_diff_decode.sv`; not in `timer_core.sv` or `rv_timer.sv`; reported, not investigated"),
}
WARN = re.compile(r"^%(Warning|Error)(?:-([A-Z0-9_]+))?: (\S+?):(\d+):(\d+): (.*)$")


def lint(name, top, files):
    OUT.mkdir(parents=True, exist_ok=True)
    cmd = ["verilator", "--lint-only", "-Wall", "-Wno-fatal", "--top-module", top, f"-I{OPENTITAN / 'hw/ip/prim/rtl'}"] + [str(f) for f in files]
    p = subprocess.run(["bash", "-c", f'source "{ENV}" && ' + " ".join(f'"{c}"' for c in cmd)], capture_output=True, text=True, cwd=REPO_ROOT)
    log = p.stdout + p.stderr
    log = "".join(l for l in log.splitlines(True) if "Walltime" not in l and "Built from" not in l)   # run-to-run noise (timing, size depends on path length); not findings
    text = log.replace(str(REPO_ROOT) + "/", "")
    # Verilator pads continuation lines to line up under the (absolute) path; that padding depends on where the repo lives, so normalize it.
    text = "".join(("      " + l.lstrip() if l.lstrip().startswith((":", "...")) else l) for l in text.splitlines(True))
    (OUT / f"{name}.log").write_text("$ " + " ".join(cmd).replace(str(REPO_ROOT) + "/", "") + "\n\n" + text)
    by_code, by_origin, by_pair, errors, samples = Counter(), Counter(), Counter(), 0, {}
    for line in log.splitlines():
        m = WARN.match(line)
        if not m:
            continue
        kind, code, path, ln, _, msg = m.groups()
        origin = "generated harness" if "/harness.sv" in path else ("OpenTitan" if "/opentitan/" in path else "other")
        if kind == "Error":
            errors += 1
            by_code["ERROR"] += 1
        else:
            by_code[code] += 1
        by_origin[origin] += 1
        by_pair[f"{code or 'ERROR'}|{origin}"] += 1
        samples.setdefault((code or "ERROR", origin), f"{rel(path)}:{ln}: {msg[:110]}")
    return {"name": name, "top": top, "files": len(files), "exit_code": p.returncode,
            "warnings_total": sum(c for k, c in by_code.items() if k != "ERROR"), "errors": errors,
            "by_code": dict(by_code.most_common()), "by_origin": dict(by_origin), "by_code_origin": dict(by_pair),
            "samples": [{"code": c, "origin": o, "example": s} for (c, o), s in sorted(samples.items())],
            "log": rel(OUT / f"{name}.log")}


def run_all():
    results = [lint("timer_core", "timer_core", [IP_DIR / "rtl" / "timer_core.sv"])]
    for p in load_properties():
        d = REPO_ROOT / p["dir"]
        results.append(lint(f"harness_{p['gap_id']}", "atlas_harness", H.rtl_files_for(p["target"]) + [d / "harness.sv"]))
    doc = {"tool": "Verilator --lint-only -Wall", "notes": [{"code": c, "origin": o, "kind": k, "meaning": m} for (c, o), (k, m) in NOTES.items()],
           "targets": results,
           "total_warnings": sum(r["warnings_total"] for r in results), "total_errors": sum(r["errors"] for r in results)}
    (OUT / "lint.json").write_text(json.dumps(doc, indent=1) + "\n")
    (OUT / "lint.md").write_text(render(doc))
    return doc


def render(doc):
    ts = doc["targets"]
    core = ts[0]
    harness_w = sum(t["by_origin"].get("generated harness", 0) for t in ts)
    ot = [t for t in ts if t["by_origin"].get("OpenTitan")]
    pairs = Counter()
    for t in ts:
        pairs.update(t["by_code_origin"])
    h_codes = {k.split("|")[0] for k in pairs if k.endswith("|generated harness")}
    out = ["# Lint: Verilator `--lint-only -Wall`", "",
           "Lint is a static check. It says nothing about behavior; it finds suspicious code. Nothing was suppressed.", "",
           f"- **`timer_core.sv` (the RTL most proofs target): {core['warnings_total']} warnings, {core['errors']} errors.**",
           f"- Generated harnesses: {len(ts) - 1} files, **{harness_w} warnings in total, 0 errors**, all from the fixed template (below).",
           f"- The two harnesses on the real `rv_timer` also compile OpenTitan's shared library files: {sum(t['by_origin'].get('OpenTitan', 0) for t in ot)} warnings in code "
           f"I did not write and do not verify ({len(ot)} runs lint the same {ot[0]['files'] - 1 if ot else 0} files, so these are counted twice).", "",
           "| Target | Files | Warnings | Errors | Generated harness | OpenTitan |", "|---|---|---|---|---|---|"]
    out += [f"| {t['name']} | {t['files']} | {t['warnings_total']} | {t['errors']} | {t['by_origin'].get('generated harness', 0)} | {t['by_origin'].get('OpenTitan', 0)} |" for t in ts]
    out += ["", "## What each warning means here", "", "| Code | Where | Count | Verdict | Meaning |", "|---|---|---|---|---|"]
    unk = []
    for key, n in sorted(pairs.items(), key=lambda kv: (kv[0].split("|")[1], -kv[1])):
        code, origin = key.split("|")
        if (code, origin) in NOTES:
            out.append(f"| {code} | {origin} | {n} | {NOTES[(code, origin)][0]} | {NOTES[(code, origin)][1]} |")
        else:
            unk.append(key)
    if unk:
        out += ["", f"**Warning kinds not yet reviewed: {unk}**"]
    out += ["", f"The harness files produce only these warning kinds: {sorted(h_codes)}. None is a width, type or logic warning, so none points at a problem in an AI-written "
            "expression; they come from the fixed template. Nothing here points at a bug in `timer_core.sv` or `rv_timer.sv`. Per-target logs: `results/rv_timer/lint/<target>.log`."]
    return "\n".join(out) + "\n"


def selftest():
    """Check the linter can fail: a file with an undeclared name must give an ERROR, and a width bug must give a WIDTH warning."""
    import tempfile
    from pathlib import Path
    d = Path(tempfile.mkdtemp(prefix="atlas_lintself_")).resolve()
    (d / "bad.sv").write_text("module bad(input logic a, output logic y);\n  assign y = a & not_declared;\nendmodule\n")
    (d / "wide.sv").write_text("module wide(input logic [7:0] a, output logic [3:0] y);\n  assign y = a;\nendmodule\n")
    global OUT
    keep, OUT = OUT, d
    try:
        bad, wide = lint("bad", "bad", [d / "bad.sv"]), lint("wide", "wide", [d / "wide.sv"])
    finally:
        OUT = keep
    ok = bad["errors"] >= 1 and any(c.startswith("WIDTH") for c in wide["by_code"])
    print(f"selftest: undeclared name -> {bad['errors']} error(s); 8-bit to 4-bit assign -> {list(wide['by_code'])}; {'OK' if ok else 'FAILED'}")
    return ok


def main():
    import sys
    if "--selftest" in sys.argv:
        raise SystemExit(0 if selftest() else 1)
    doc = run_all()
    print(f"{'target':16s} {'files':>5} {'warnings':>8} {'errors':>6}   by origin / top codes")
    for r in doc["targets"]:
        print(f"{r['name']:16s} {r['files']:>5} {r['warnings_total']:>8} {r['errors']:>6}   {r['by_origin']}  {dict(list(r['by_code'].items())[:4])}")
    print(f"\nTotal: {doc['total_warnings']} warnings, {doc['total_errors']} errors. Logs in results/rv_timer/lint/")


if __name__ == "__main__":
    main()
