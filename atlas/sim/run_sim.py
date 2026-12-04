"""Directed simulation of timer_core.sv for the tricky cases in the "unsure" gaps (G02, G18, G19, G20, X01).

THIS COMPLEMENTS THE FORMAL PROOFS. IT IS NOT THE OPENTITAN UVM TESTBENCH (that needs a commercial simulator and a
full environment). It is a small self-checking testbench (sim/rv_timer/tb_timer_core.sv) around the unmodified
timer_core.sv. A handful of hand-picked cases show the behavior the proofs talk about, as a waveform you can look at.
Simulation shows only the cases it runs; the proofs cover all of them.

What this does:
  1. Runs the testbench with Icarus Verilog (fast) on the real RTL. Every check prints PASS/FAIL. A FAIL fails this step.
  2. Runs it again with Verilator as an independent second simulator and checks both agree.
  3. Negative control: runs the same testbench on the 6 timer_core bugs from the mutation check. A check that can never
     fail proves nothing, so we show which planted bugs this simulation catches, next to the formal result.
  4. Reads the VCD (the saved waveform) and writes, per case, a text table and an SVG picture for slides.

Run it:  python -m atlas.sim.run_sim        (writes results/rv_timer/sim/)
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from atlas.formal.mutation import MUTANTS
from atlas.ingest.common import IP_DIR, REPO_ROOT, rel

TB = REPO_ROOT / "sim" / "rv_timer" / "tb_timer_core.sv"
RTL = IP_DIR / "rtl" / "timer_core.sv"
OUT = REPO_ROOT / "results" / "rv_timer" / "sim"
ENV = REPO_ROOT / "tools" / "oss-cad-suite" / "environment"
CHECK = re.compile(r"^CHECK case(\d+) (\S+) (PASS|FAIL)$", re.M)

CASES = {
    1: ("Counter wraps at the 64-bit top", "G02, G18", "mtime = 0xFFFF_FFFF_FFFF_FFFF, step 1: the next value must wrap to 0, not stick or saturate; then a big step (255) from 0x...FE must wrap to 0xFD."),
    2: ("Big step skips the target across the wrap", "G19", "mtime = 0x...FE, compare = 0x...FF (top), step 3: mtime jumps over the target, wraps to 1, and no interrupt is ever raised."),
    3: ("Compare value already below the count fires at once", "G20", "Writing a compare value below mtime raises the interrupt in the same cycle (including top bit set vs small value, so the compare is unsigned); an inactive timer stays quiet."),
    4: ("Equal values fire", "X01", "mtime == compare raises the interrupt; one below does not; counting up, it rises exactly when mtime reaches the compare value and stays high."),
}


def sh(cmd, cwd, timeout=300):
    return subprocess.run(["bash", "-c", f'source "{ENV}" && ' + cmd], capture_output=True, text=True, cwd=cwd, timeout=timeout)


def parse_checks(text):
    return [{"case": int(c), "name": n, "passed": r == "PASS"} for c, n, r in CHECK.findall(text)]


def icarus(rtl, work, vcd_name="tb_timer_core.vcd"):
    work.mkdir(parents=True, exist_ok=True)
    c = sh(f'iverilog -g2012 -o tb.vvp "{rtl}" "{TB}"', work)
    if c.returncode != 0:
        return {"ok": False, "error": (c.stdout + c.stderr)[-600:], "checks": [], "log": c.stdout + c.stderr}
    r = sh("vvp tb.vvp", work)
    return {"ok": r.returncode == 0, "checks": parse_checks(r.stdout), "log": r.stdout + r.stderr, "vcd": work / vcd_name}


def verilator(rtl, work):
    work.mkdir(parents=True, exist_ok=True)
    c = sh(f'verilator --binary --timing --trace -Wno-fatal --top-module tb_timer_core -Mdir obj "{rtl}" "{TB}"', work, timeout=600)
    if c.returncode != 0:
        return {"ok": False, "error": (c.stdout + c.stderr)[-600:], "checks": []}
    r = sh("./obj/Vtb_timer_core", work)
    return {"ok": r.returncode == 0, "checks": parse_checks(r.stdout), "log": r.stdout}


# ---- reading the waveform ------------------------------------------------------------------------------------
def read_vcd(path, scope="tb_timer_core"):
    """Return ({name: [(time_ps, value_int_or_None)]}, widths). Only signals directly in `scope`."""
    ids, widths, sig, depth, in_scope = {}, {}, {}, [], False
    t, body = 0, False
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not body:
            if line.startswith("$scope"):
                depth.append(line.split()[2])
            elif line.startswith("$upscope"):
                depth.pop()
            elif line.startswith("$var") and depth == [scope]:
                p = line.split()
                ids[p[3]] = p[4]; widths[p[4]] = int(p[2]); sig[p[4]] = []
            elif line.startswith("$enddefinitions"):
                body = True
            continue
        if not line or line.startswith("$"):
            continue
        if line[0] == "#":
            t = int(line[1:])
        elif line[0] == "b":
            v, i = line[1:].split()
            if i in ids:
                sig[ids[i]].append((t, int(v, 2) if set(v) <= {"0", "1"} else None))
        elif line[0] in "01xXzZ" and line[1:] in ids:
            sig[ids[line[1:]]].append((t, int(line[0]) if line[0] in "01" else None))
    return sig, widths


def value_at(series, t):
    v = None
    for ts, x in series:
        if ts > t:
            break
        v = x
    return v


COLS = ["case_id", "sw_load", "active", "step", "mtime", "mtimecmp0", "mtime_d", "tick", "intr"]


def sample_rows(vcd):
    """One row per clock cycle, sampled 4 ns after each falling clock edge (inputs have settled, rising edge not yet).
    That is the same moment the testbench checks. `sw_load` marks the cycle where the testbench writes mtime like software would."""
    sig, widths = read_vcd(vcd)
    sig["sw_load"] = sig["load_en"]
    clk = sig["clk_i"]
    falls = [t for (t, v), (_, pv) in zip(clk[1:], clk[:-1]) if v == 0 and pv == 1]
    rows = []
    for t in falls:
        rows.append({"time_ns": t / 1000, **{c: value_at(sig[c], t + 4000) for c in COLS}})
    return rows


def fmt(row, col):
    v = row[col]
    if v is None:
        return "x"
    if col in ("mtime", "mtimecmp0", "mtime_d"):
        return f"{v:016X}"
    if col == "step":
        return str(v)
    return str(v)


def case_table(rows, n):
    mine = [x for x in rows if x["case_id"] == n]
    first_load = next((i for i, x in enumerate(mine) if x["sw_load"]), -1)
    r = [x for x in mine[first_load + 1:] if not x["sw_load"]]   # drop leftovers from the previous case and the testbench's own mtime loads
    head = ["time_ns", "active", "step", "mtime", "mtimecmp0", "mtime_d", "tick", "intr"]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for x in r:
        out.append(f"| {x['time_ns']:.0f} | {fmt(x, 'active')} | {fmt(x, 'step')} | {fmt(x, 'mtime')} | {fmt(x, 'mtimecmp0')} | {fmt(x, 'mtime_d')} | {fmt(x, 'tick')} | {fmt(x, 'intr')} |")
    return "\n".join(out), r


def case_svg(rows, title):
    """A plain SVG waveform: 1-bit signals as lines, 64-bit values as labelled boxes. No libraries needed."""
    W, H, LEFT, TOP = 118, 26, 90, 40
    sigs = [("active", 1), ("tick", 1), ("intr", 1), ("step", 8), ("mtime", 64), ("mtimecmp0", 64), ("mtime_d", 64)]
    n = len(rows)
    width, height = max(LEFT + n * W + 20, 760), TOP + len(sigs) * (H + 12) + 30
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="Menlo,monospace" font-size="11">',
         f'<rect width="100%" height="100%" fill="white"/>', f'<text x="8" y="18" font-size="13" font-weight="bold">{title}</text>']
    for i, r in enumerate(rows):
        s.append(f'<text x="{LEFT + i * W + 4}" y="{TOP - 6}" fill="#666" font-size="9">{r["time_ns"]:.0f} ns</text>')
        s.append(f'<line x1="{LEFT + i * W}" y1="{TOP - 2}" x2="{LEFT + i * W}" y2="{height - 22}" stroke="#ddd"/>')
    for k, (name, w) in enumerate(sigs):
        y = TOP + k * (H + 12)
        s.append(f'<text x="6" y="{y + H / 2 + 4}">{name}</text>')
        if w == 1:
            pts = []
            for i, r in enumerate(rows):
                yy = y + 3 if r[name] == 1 else y + H - 3
                pts += [f"{LEFT + i * W},{yy}", f"{LEFT + (i + 1) * W},{yy}"]
            colour = "#c0392b" if name == "intr" else "#2c3e50"
            s.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{colour}" stroke-width="2"/>')
        else:
            i = 0
            while i < n:
                j = i
                while j + 1 < n and rows[j + 1][name] == rows[i][name]:
                    j += 1
                x0, x1 = LEFT + i * W + 2, LEFT + (j + 1) * W - 2
                v = rows[i][name]
                label = "x" if v is None else (f"{v:016X}" if w == 64 else f"{v}")
                s.append(f'<rect x="{x0}" y="{y + 2}" width="{x1 - x0}" height="{H - 4}" rx="4" fill="#eef3f8" stroke="#2c3e50"/>')
                s.append(f'<text x="{(x0 + x1) / 2}" y="{y + H / 2 + 4}" text-anchor="middle">{label}</text>')
                i = j + 1
    s.append(f'<text x="8" y="{height - 8}" font-size="10" fill="#666">Directed simulation of timer_core.sv, one sample per clock cycle. Complements formal; not the UVM testbench.</text>')
    s.append("</svg>")
    return "\n".join(s)


CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def svg_to_png(svg_path):
    """PNG for slides, if headless Chrome is installed (macOS path). Returns True if written. The SVG is always kept."""
    if not CHROME.exists():
        return False
    m = re.search(r'width="(\d+)" height="(\d+)"', svg_path.read_text())
    png = svg_path.with_suffix(".png")
    r = subprocess.run([str(CHROME), "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        f"--window-size={m.group(1)},{m.group(2)}", f"--screenshot={png}", f"file://{svg_path}"], capture_output=True, text=True, timeout=60)
    return png.exists()


# ---- main ---------------------------------------------------------------------------------------------------
def run_all(with_verilator=True):
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="atlas_sim_")).resolve()
    try:
        real = icarus(RTL, tmp / "real")
        if not real["ok"]:
            raise SystemExit("Icarus failed to build or run the testbench:\n" + real.get("error", real["log"][-600:]))
        (OUT / "sim_log.txt").write_text(real["log"].replace(str(REPO_ROOT) + "/", ""))   # no machine-specific paths in saved files
        # The VCD header holds the run date; drop it so the saved file is identical from run to run.
        (OUT / "tb_timer_core.vcd").write_text(re.sub(r"\$date\n.*?\n\$end\n", "$date\n   (removed for reproducibility)\n$end\n", Path(real["vcd"]).read_text(), flags=re.S))
        rows = sample_rows(OUT / "tb_timer_core.vcd")

        ver = None
        if with_verilator:
            ver = verilator(RTL, tmp / "verilator")
            if ver.get("log"):
                (OUT / "sim_log_verilator.txt").write_text("".join(l for l in ver["log"].splitlines(True) if l.startswith(("CHECK", "SUMMARY"))))
        agree = ver is not None and ver["ok"] and [(c["case"], c["name"], c["passed"]) for c in ver["checks"]] == [(c["case"], c["name"], c["passed"]) for c in real["checks"]]

        mutants = []
        for name, target, fname, (old, new), desc in MUTANTS:
            if target != "timer_core":
                continue
            src = RTL.read_text()
            assert src.count(old) == 1, name
            d = tmp / f"mut_{name}"
            d.mkdir()
            (d / fname).write_text(src.replace(old, new))
            m = icarus(d / fname, d / "run")
            failed = [c for c in m["checks"] if not c["passed"]]
            mutants.append({"mutant": name, "bug": desc, "build_ok": m["ok"], "checks_failed": [f"case{c['case']}:{c['name']}" for c in failed], "caught": bool(failed)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    formal = {}
    mj = REPO_ROOT / "results" / "rv_timer" / "proofs" / "mutation.json"
    if mj.exists():
        for r in json.loads(mj.read_text()).get("results", []):
            formal[r["mutant"]] = formal.get(r["mutant"], False) or r.get("killed", False)
    for m in mutants:
        m["formal_caught"] = formal.get(m["mutant"])

    cases = []
    md_tables = {}
    (OUT / "waveforms").mkdir(exist_ok=True)
    for n, (title, gaps, what) in CASES.items():
        cs = [c for c in real["checks"] if c["case"] == n]
        table, r = case_table(rows, n)
        md_tables[n] = table
        svg = OUT / "waveforms" / f"case{n}.svg"
        svg.write_text(case_svg(r, f"Case {n} ({gaps}): {title}"))
        png_ok = svg_to_png(svg)
        cases.append({"case": n, "title": title, "gaps": gaps, "what": what, "checks": cs, "passed": sum(c["passed"] for c in cs), "total": len(cs), "cycles_shown": len(r), "png": png_ok})

    doc = {"simulator": "Icarus Verilog (main) + Verilator (cross-check)", "testbench": rel(TB), "dut": rel(RTL),
           "checks_total": len(real["checks"]), "checks_passed": sum(c["passed"] for c in real["checks"]),
           "verilator": None if ver is None else {"ok": ver["ok"], "checks": len(ver["checks"]), "agrees_with_icarus": agree},
           "cases": cases, "mutants": mutants,
           "vcd": rel(OUT / "tb_timer_core.vcd")}
    (OUT / "sim.json").write_text(json.dumps(doc, indent=1) + "\n")
    (OUT / "sim.md").write_text(render(doc, md_tables))
    return doc


def render(doc, tables):
    caught = [m for m in doc["mutants"] if m["caught"]]
    out = ["# Directed simulation of `timer_core.sv`", "",
           "**This complements the formal proofs. It is not the OpenTitan UVM testbench** (that needs a commercial simulator and the full environment). "
           "It is a small self-checking testbench (`sim/rv_timer/tb_timer_core.sv`) around the unmodified `timer_core.sv`. It shows a few hand-picked cases as waveforms; "
           "a proof covers all cases, a simulation covers only the ones it runs. The only thing modeled outside `timer_core` is `rv_timer`'s register feedback: `mtime` loads `mtime_d` on a tick.", "",
           f"- **{doc['checks_passed']} of {doc['checks_total']} automatic checks pass** on the real RTL (Icarus Verilog). "
           + (f"Verilator, run independently, {'gives the same result for every check' if doc['verilator']['agrees_with_icarus'] else 'DISAGREES'}." if doc["verilator"] else "Verilator cross-check was not run."),
           f"- Waveform saved as `{doc['vcd'].split('/')[-1]}` (open with GTKWave). Per-case pictures for slides: `waveforms/case1` to `case4` (`.svg`, and `.png` where Chrome was available).",
           f"- **Negative control:** the same testbench on the {len(doc['mutants'])} planted `timer_core` bugs catches **{len(caught)} of {len(doc['mutants'])}** "
           f"(the formal proofs caught {sum(1 for m in doc['mutants'] if m['formal_caught'])} of {len(doc['mutants'])}).", "",
           "## Cases", "", "| Case | Gaps | Checks passed | What it shows |", "|---|---|---|---|"]
    out += [f"| {c['case']}. {c['title']} | {c['gaps']} | {c['passed']}/{c['total']} | {c['what']} |" for c in doc["cases"]]
    out += ["", "## Every check", "", "| Case | Check | Result |", "|---|---|---|"]
    out += [f"| {c['case']} | `{k['name']}` | {'PASS' if k['passed'] else '**FAIL**'} |" for c in doc["cases"] for k in c["checks"]]
    out += ["", "## Can these checks fail? Planted bugs", "",
            "A check that can never fail proves nothing, so the same testbench runs on each planted `timer_core` bug (the same hand-made bugs as the mutation check).", "",
            "| Planted bug | What it is | Simulation | Formal proofs | Checks that failed |", "|---|---|---|---|---|"]
    out += [f"| {m['mutant']} | {m['bug']} | {'caught' if m['caught'] else '**not caught**'} | {'caught' if m['formal_caught'] else ('not caught' if m['formal_caught'] is False else 'n/a')} | "
            f"{', '.join('`' + x.split(':')[1] + '`' for x in m['checks_failed']) or '-'} |" for m in doc["mutants"]]
    missed = [m for m in doc["mutants"] if not m["caught"]]
    if missed:
        out += ["", "**Not caught by simulation:** " + ", ".join(m["mutant"] for m in missed) + ". These are exactly the cases where a handful of directed examples is weaker than a proof: "
                "the bug only shows for operand values the testbench did not try. That is the reason to have both."]
    out += ["", "## Waveform tables (one row per clock cycle)", "",
            "Values sampled just before each rising clock edge. `mtime`, `mtimecmp0`, `mtime_d` are 64-bit hex. Rows where the testbench loads `mtime` (as software would), and leftover rows from the previous case, are left out. In case 1 the interrupt line is high only because the compare value is 7; it drops when `mtime` wraps below it."]
    for c in doc["cases"]:
        out += ["", f"### Case {c['case']} ({c['gaps']}): {c['title']}", "", tables[c["case"]]]
    return "\n".join(out) + "\n"


def main(argv):
    doc = run_all(with_verilator="--no-verilator" not in argv)
    print(f"{doc['checks_passed']}/{doc['checks_total']} checks pass on the real RTL (Icarus)" +
          (f"; Verilator agrees: {doc['verilator']['agrees_with_icarus']}" if doc["verilator"] else ""))
    for m in doc["mutants"]:
        print(f"  planted bug {m['mutant']:20s} simulation={'caught' if m['caught'] else 'NOT caught':10s} formal={m['formal_caught']}")
    print("Saved results/rv_timer/sim/")
    raise SystemExit(0 if doc["checks_passed"] == doc["checks_total"] and (not doc["verilator"] or doc["verilator"]["agrees_with_icarus"]) else 1)


if __name__ == "__main__":
    main(sys.argv)
