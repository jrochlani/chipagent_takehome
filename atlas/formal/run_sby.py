"""Step O helpers: run SymbiYosys on one harness and read the outcome. Deterministic, no AI.

One harness directory (formal/rv_timer/<gap>/) holds harness.sv and harness.sby. `run_gap` runs both tasks:
  prove  - k-induction at the depth in the .sby: a base case (from reset, `depth` cycles) and an induction step.
  cover  - search for a trace that reaches the cover statement.
and classifies what happened. Nothing is guessed: each field comes from sby's own log lines.
"""
import re
import shutil
import subprocess
from pathlib import Path

from atlas.ingest.common import REPO_ROOT

ENV = REPO_ROOT / "tools" / "oss-cad-suite" / "environment"
TIMEOUT_S = 600


def _sby(dir_, task):
    cmd = f'source "{ENV}" && cd "{dir_}" && sby -f harness.sby {task}'
    try:
        p = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=TIMEOUT_S)
        out, rc = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        out, rc = (e.stdout or b"").decode(errors="replace") + "\nTIMEOUT", -9
    return out, rc


def classify_prove(log, rc):
    """-> dict(status, basecase, induction, failed_assert, errors).

    status: pass | base_fail (counterexample from reset) | induction_fail (cannot conclude) | error | timeout
    """
    base = re.search(r"Status returned by engine for basecase: (\w+)", log)
    ind = re.search(r"Status returned by engine for induction: (\w+)", log)
    errs = re.findall(r"(?:ERROR|error):? [^\n]*|\w*Error: [^\n]*", log)
    errs = [e for e in errs if "task failed" not in e and "Design elaboration failed" not in e][:6]
    failed = re.findall(r"Assert failed in \w+: (\w+)", log)
    res = {"basecase": base.group(1) if base else None, "induction": ind.group(1) if ind else None,
           "failed_assert": failed[0] if failed else None, "errors": errs}
    if "TIMEOUT" in log:
        res["status"] = "timeout"
    elif rc == 0 and res["basecase"] == "pass" and res["induction"] == "pass":
        res["status"] = "pass"
    elif res["basecase"] and res["basecase"].upper() == "FAIL":
        res["status"] = "base_fail"
    elif res["induction"] and res["induction"].upper() == "FAIL":
        res["status"] = "induction_fail"
    else:
        res["status"] = "error"
    return res


def classify_cover(log, rc):
    reached = re.findall(r"Reached cover statement at? ?[^\n]*|reached cover statement [^\n]*", log)
    unreached = re.findall(r"[Uu]nreached cover statement[^\n]*", log)
    step = re.search(r"Reached cover statement in step (\d+)", log)
    errs = [e for e in re.findall(r"ERROR:? [^\n]*", log) if "task failed" not in e and "Design elaboration failed" not in e][:6]
    if "TIMEOUT" in log:
        st = "timeout"
    elif rc == 0 and reached and not unreached:
        st = "reached"
    elif unreached:
        st = "unreached"
    else:
        st = "error"
    return {"status": st, "step": int(step.group(1)) if step else None, "errors": errs}


def run_gap(gap_dir):
    gap_dir = Path(gap_dir)
    for old in gap_dir.glob("harness_*"):
        shutil.rmtree(old, ignore_errors=True)
    plog, prc = _sby(gap_dir, "prove")
    clog, crc = _sby(gap_dir, "cover")
    return {"prove": classify_prove(plog, prc), "cover": classify_cover(clog, crc), "_logs": {"prove": plog, "cover": clog}}


# ---- minimal VCD reader, to show a counterexample as a table -----------------------------------------------

def read_vcd(path, top="atlas_harness"):
    """-> (names, rows): rows[i] = {signal: int or None} at clock step i. Only the harness top-level signals."""
    ids, names, cur, rows = {}, [], {}, []
    scope, in_top = [], False
    t_last = None
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line.startswith("$scope"):
                scope.append(line.split()[2])
            elif line.startswith("$upscope"):
                scope.pop()
            elif line.startswith("$var") and scope == [top]:
                p = line.split()
                ids.setdefault(p[3], []).append(p[4]); names.append(p[4])
            elif line.startswith("#"):
                if t_last is not None:
                    rows.append(dict(cur))
                t_last = int(line[1:])
            elif line and line[0] in "01xXzZ" and line[1:] in ids:
                for n in ids[line[1:]]:
                    cur[n] = int(line[0]) if line[0] in "01" else None
            elif line.startswith("b"):
                val, ident = line[1:].split()
                for n in ids.get(ident, []):
                    cur[n] = int(val, 2) if set(val) <= {"0", "1"} else None
    if t_last is not None:
        rows.append(dict(cur))
    return sorted(set(names)), rows


def table(path, signals, last=6):
    """Text table of the last `last` clock steps of the trace, for the given signal names."""
    names, rows = read_vcd(path)
    sig = [s for s in signals if s in names]
    # one VCD time unit per half clock in sby traces; keep the sampled rows as they come
    rows = rows[-last:]
    def fmt(v): return "x" if v is None else (f"{v:#x}" if v > 9 else str(v))
    head = "step " + " ".join(f"{s:>20s}" for s in sig)
    body = [f"{i:>4d} " + " ".join(f"{fmt(r.get(s)):>20s}" for s in sig) for i, r in enumerate(rows)]
    return "\n".join([head] + body)
