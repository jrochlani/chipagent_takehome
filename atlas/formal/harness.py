"""Step N/O helpers: signal vocabularies, expression checks, and the generated formal harness.

Everything here is deterministic. The AI only supplies short boolean expressions; this code decides which names
they may use, wraps them in a fixed template, and writes the SymbiYosys job.

Why immediate assertions in a clocked block and not `assert property`: the slang front end of the open-source
toolchain used here rejects concurrent SVA (`|=>`, `##`, `property`), so "previous cycle" is done with `_q` registers.
"""
import os
import re
from pathlib import Path

from atlas.ingest.common import IP_DIR, OPENTITAN, REPO_ROOT

FORMAL_DIR = REPO_ROOT / "formal" / "rv_timer"
ALLOWED_FUNCS = {"$signed", "$unsigned"}

# (name, width, how the harness gets it, one-line meaning)
VOCAB = {
    "timer_core": [
        ("active", 1, "active", "timer enabled (input)"),
        ("prescaler", 12, "prescaler", "prescaler value (input)"),
        ("step", 8, "step", "step value (input)"),
        ("mtime", 64, "mtime", "current counter value (FREE INPUT)"),
        ("mtimecmp0", 64, "mtimecmp0", "compare value, mtimecmp[0] (FREE INPUT)"),
        ("tick", 1, "dut_tick", "tick output of timer_core"),
        ("mtime_d", 64, "dut_mtime_d", "next counter value output of timer_core (mtime + step)"),
        ("intr0", 1, "dut_intr[0]", "interrupt output intr[0] of timer_core"),
    ],
    "rv_timer": [
        ("active", 1, "dut.active[0]", "timer enabled (CTRL bit 0)"),
        ("mtime", 64, "dut.mtime[0]", "counter value as held in the TIMER_V registers"),
        ("mtimecmp0", 64, "dut.mtimecmp[0][0]", "compare value from the COMPARE registers"),
        ("tick", 1, "dut.tick[0]", "tick from timer_core"),
        ("mtime_d", 64, "dut.mtime_d[0]", "next counter value from timer_core"),
        ("intr_set", 1, "dut.intr_timer_set[0]", "timer_core interrupt output feeding the interrupt logic"),
        ("cmp_lower_qe", 1, "dut.reg2hw.compare_lower0_0.qe", "software write strobe to COMPARE_LOWER0_0"),
        ("cmp_upper_qe", 1, "dut.reg2hw.compare_upper0_0.qe", "software write strobe to COMPARE_UPPER0_0"),
        ("mtimecmp_update", 1, "dut.mtimecmp_update[0][0]", "cmp_lower_qe | cmp_upper_qe (rv_timer.sv line 81)"),
        ("intr_state_q", 1, "dut.reg2hw.intr_state0[0].q", "INTR_STATE0 bit 0 register value"),
        ("intr_state_de", 1, "dut.hw2reg.intr_state0[0].de", "hardware write-enable into INTR_STATE0 bit 0"),
        ("intr_state_d", 1, "dut.hw2reg.intr_state0[0].d", "hardware write value into INTR_STATE0 bit 0"),
        ("intr_o", 1, "dut_intr_o", "the interrupt output pin of rv_timer"),
    ],
}
BASE_NAMES = {"clk_i", "rst_ni"}


def vocab_text(target):
    out = []
    for name, width, _, meaning in VOCAB[target]:
        w = f"[{width - 1}:0]" if width > 1 else "     "
        out.append(f"  {name:16s} {w:7s} {meaning}")
    return "\n".join(out)


def allowed_names(target):
    names = {n for n, *_ in VOCAB[target]}
    return names | {f"{n}_q" for n in names}


_TOKEN = re.compile(r"(?P<lit>\d*\s*'[sS]?[bBoOdDhH]\s*[0-9a-fA-F_xXzZ]+|'[01xXzZ])|(?P<id>[A-Za-z_]\w*)|(?P<fn>\$\w+)|(?P<num>\d[\d_]*)")


def check_expression(expr, target):
    """Return None if `expr` only uses allowed names/literals/operators, else a reason string."""
    if not isinstance(expr, str) or not expr.strip():
        return "empty expression"
    if re.search(r"[;`]|//|/\*|\bassert\b|\bassume\b|\bcover\b|\|->|\|=>|##|\balways\b|\bproperty\b", expr):
        return f"forbidden syntax in {expr!r}"
    ids, funcs = set(), set()
    for m in _TOKEN.finditer(expr):
        if m.group("id"):
            ids.add(m.group("id"))
        elif m.group("fn"):
            funcs.add(m.group("fn"))
    if funcs - ALLOWED_FUNCS:
        return f"system function(s) {sorted(funcs - ALLOWED_FUNCS)} not allowed (only {sorted(ALLOWED_FUNCS)})"
    bad = sorted(ids - allowed_names(target))
    if bad:
        return f"unknown signal name(s) {bad} (allowed: the vocabulary for target {target})"
    if expr.count("(") != expr.count(")"):
        return "unbalanced parentheses"
    return None


# ---- dependency closure of rv_timer.sv ------------------------------------------------------------------

def rv_timer_files():
    """Every OpenTitan file `rv_timer.sv` needs, found by following module/package names (no edits to any file).

    top_pkg and top_racl_pkg come from the top_earlgrey configuration, because rv_timer has no standalone version.
    """
    H = OPENTITAN / "hw"

    def clean(s):
        return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))

    dirs = [H / "ip/prim/rtl", H / "ip/prim_generic/rtl", H / "ip/tlul/rtl", H / "ip/rv_timer/rtl",
            H / "top_earlgrey/rtl", H / "top_earlgrey/rtl/autogen"]
    defs = {}
    for d in dirs:
        for f in sorted(d.glob("*.sv")):
            for m in re.finditer(r"^\s*(?:module|package)\s+(\w+)", clean(f.read_text()), re.M):
                defs.setdefault(m.group(1), f)
    seen, order, queue = set(), [], [IP_DIR / "rtl" / "rv_timer.sv"]
    while queue:
        f = queue.pop()
        if f in seen:
            continue
        seen.add(f); order.append(f)
        for w in sorted(set(re.findall(r"\b([A-Za-z_]\w*)\b", clean(f.read_text())))):
            if w in defs and defs[w] not in seen:
                queue.append(defs[w])
    pk = sorted(f for f in order if f.name.endswith("_pkg.sv"))
    # packages depend on each other: keep top_pkg and prim_* ahead of tlul/racl packages
    first = [f for f in pk if f.name in ("top_pkg.sv", "prim_util_pkg.sv", "prim_mubi_pkg.sv", "prim_secded_pkg.sv",
                                          "prim_subreg_pkg.sv", "prim_alert_pkg.sv")]
    return first + [f for f in pk if f not in first] + sorted(f for f in order if f not in pk)


# ---- harness rendering ----------------------------------------------------------------------------------

def render_harness(target, spec):
    """SystemVerilog text of the harness for one gap. `spec` has gap_id, guard, check, cover_when, assumptions."""
    vocab = VOCAB[target]
    gid = spec["gap_id"]
    head = [f"// GENERATED by atlas/agents/write_sva.py for gap {gid} (rule {spec['rule_id']}). Do not edit by hand.",
            f"// Target module: {target}. The property text below is the AI's; everything else is fixed template."]
    if target == "timer_core":
        decl = ["module atlas_harness (",
                "  input logic clk_i, input logic rst_ni, input logic active,",
                "  input logic [11:0] prescaler, input logic [7:0] step,",
                "  input logic [63:0] mtime, input logic [63:0] mtimecmp0",
                ");",
                "  logic dut_tick; logic [63:0] dut_mtime_d; logic [0:0] dut_intr;",
                "  timer_core #(.N(1)) dut (.clk_i, .rst_ni, .active, .prescaler, .step,",
                "    .tick(dut_tick), .mtime_d(dut_mtime_d), .mtime, .mtimecmp('{mtimecmp0}), .intr(dut_intr));"]
    else:
        decl = ["module atlas_harness (",
                "  input logic clk_i, input logic rst_ni, input tlul_pkg::tl_h2d_t tl_i,",
                "  input prim_alert_pkg::alert_rx_t [0:0] alert_rx_i, input top_racl_pkg::racl_policy_vec_t racl_policies_i",
                ");",
                "  tlul_pkg::tl_d2h_t tl_o; prim_alert_pkg::alert_tx_t [0:0] alert_tx_o;",
                "  top_racl_pkg::racl_error_log_t racl_error_o; logic dut_intr_o;",
                "  rv_timer dut (.clk_i, .rst_ni, .tl_i, .tl_o, .alert_rx_i, .alert_tx_o, .racl_policies_i, .racl_error_o,",
                "    .intr_timer_expired_hart0_timer0_o(dut_intr_o));"]
    names = []
    for name, width, expr, _ in vocab:
        t = f"logic [{width - 1}:0]" if width > 1 else "logic"
        names.append(name)
        decl.append(f"  {t} {name}; assign {name} = {expr};" if expr not in (name,) else f"  // {name} is a module input")
    hist = [f"  logic first = 1'b1; logic past_valid = 1'b0;"]
    for name, width, *_ in vocab:
        t = f"logic [{width - 1}:0]" if width > 1 else "logic"
        hist.append(f"  {t} {name}_q = '0;")
    seq = ["  always_ff @(posedge clk_i) begin", "    first <= 1'b0; past_valid <= rst_ni;"]
    seq += [f"    {n}_q <= {n};" for n in names]
    seq.append("  end")
    props = ["  always @(posedge clk_i) begin",
             "    if (first) assume (!rst_ni);     // start in reset"]
    for a in spec.get("assumptions", []):
        props.append(f"    if (rst_ni && past_valid) assume ({a['expr']});   // assumption: {a['why']}".replace("\n", " "))
    props.append(f"    if (rst_ni && past_valid && ({spec['guard']})) P_{gid}: assert ({spec['check']});")
    props.append(f"    C_{gid}: cover (rst_ni && past_valid && ({spec['guard']}) && ({spec['cover_when']}));")
    props.append("  end")
    return "\n".join(head + decl + hist + seq + props + ["endmodule", ""])


def render_sby(target, depth, files, sby_dir):
    """SymbiYosys job: tasks prove (k-induction, `depth`) and cover (reach the cover statement).

    [files] lists the RTL by path relative to the .sby file; sby copies them flat into src/, so reads use base names.
    """
    files = [Path(f) for f in files]
    headers = include_headers(files)
    if len({f.name for f in files + headers}) != len(files) + len(headers):
        raise ValueError("duplicate file names in the closure; sby flattens paths")
    rels = [os.path.relpath(f, sby_dir) for f in files + headers]
    reads = " ".join(f.name for f in files) + " harness.sv"
    return (f"[tasks]\nprove\ncover\n\n[options]\nprove: mode prove\nprove: depth {depth}\n"
            f"cover: mode cover\ncover: depth {depth}\n\n[engines]\nsmtbmc\n\n[script]\nplugin -i slang\n"
            f"read_slang --top atlas_harness {reads}\nprep -top atlas_harness\n\n[files]\n"
            + "\n".join(rels) + "\nharness.sv\n")


def include_headers(sources):
    """Files pulled in by `include "x" (followed recursively), found under prim/rtl. They are copied, not read directly."""
    inc_dir = OPENTITAN / "hw" / "ip" / "prim" / "rtl"
    found, queue = [], [Path(f) for f in sources]
    while queue:
        f = queue.pop()
        for name in re.findall(r'`include\s+"([^"]+)"', f.read_text()):
            h = inc_dir / name
            if h.exists() and h not in found and h not in sources:
                found.append(h); queue.append(h)
    return sorted(found)


def rtl_files_for(target):
    return [IP_DIR / "rtl" / "timer_core.sv"] if target == "timer_core" else rv_timer_files()
