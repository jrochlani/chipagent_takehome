"""Step O: run every drafted property in SymbiYosys, with the AI retry loop, and record a verdict.

For each property: run `prove` (k-induction at the depth in the .sby: base case from reset + induction step) and `cover`.
If the result is not a clean proof, the AI gets the log and the counterexample and must say who is wrong:
the property, the harness, or the RTL. A revised property goes through the same expression checks as in step N and is
re-run. At most 3 retries. Every attempt, log and VCD is saved under results/rv_timer/proofs/<gap>/attemptN/.

Verdicts (decided by code from the tool's own output, never by the AI):
  proven                       prove passed (base case and induction) AND the cover statement is reachable
  refuted_with_counterexample  the base case failed: a trace from reset violates the property as written
  vacuous                      prove passed but the cover is unreachable, so the property proves nothing
  gave_up                      error or induction failure that no retry resolved
`proven` holds only for the property text and assumptions recorded here; a human reviews them (see assertions.md).
A `refuted` verdict says the property and the RTL disagree. Whether that is an RTL bug is for you to judge.

Run it:   python -m atlas.formal.prove                 (runs the 7 drafted properties)
          python -m atlas.formal.prove --selftest      (tests the retry loop on two seeded failures)
"""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from atlas.agents.extract_rules import numbered
from atlas.agents.write_sva import RTL, parse_object, validate
from atlas.formal import harness as H
from atlas.formal import run_sby as S
from atlas.ingest.common import REPO_ROOT, portable, rel
from atlas.llm import AI_LOGS, ask

PROMPT_FILE = REPO_ROOT / "prompts" / "sva_retry.md"
ASSERTIONS = REPO_ROOT / "results" / "rv_timer" / "assertions.json"
PROOFS = REPO_ROOT / "results" / "rv_timer" / "proofs"
MAX_RETRIES = 3


# ---- reading one run ------------------------------------------------------------------------------------

def outcome_of(r, depth):
    """-> (outcome keyword, plain explanation) from a run_gap result."""
    p, c = r["prove"], r["cover"]
    if p["status"] == "pass" and c["status"] == "reached":
        return "proven", "The base case and the induction step passed, and the cover statement is reachable."
    if p["status"] == "pass" and c["status"] == "unreached":
        return "vacuous", "The assertion passed, but the cover statement is UNREACHABLE: the guard never happens, so nothing was proven."
    if p["status"] == "base_fail":
        return "base_fail", (f"The assertion {p['failed_assert']} FAILED in the base case: a trace of at most {depth} cycles "
                             "that starts from reset violates it. This is a real counterexample for the property as written.")
    if p["status"] == "induction_fail":
        return "induction_fail", (f"The base case passed ({depth} cycles from reset) but k-induction at depth {depth} could not prove it. "
                                  "The induction counterexample starts from an arbitrary state that may be unreachable.")
    if p["status"] == "timeout":
        return "timeout", "The solver did not finish in time."
    return "error", "The tool failed before reaching a result (build or syntax error). " + " ".join(p["errors"] + c["errors"])[:300]


def log_excerpt(log, n=22):
    keep = [re.sub(r"^SBY \d\d:\d\d:\d\d \[[^\]]+\] ", "", l) for l in log.splitlines()
            if re.search(r"ERROR|rror:|Assert failed|Status returned|failed|unreached|Unreached|Reached|DONE|syntax|unknown", l)]
    return "\n".join(keep[:n]) or "(no relevant lines)"


def counterexample(work_dir, status, signals):
    sub = {"base_fail": "trace.vcd", "induction_fail": "trace_induct.vcd"}.get(status)
    path = Path(work_dir) / "harness_prove" / "engine_0" / sub if sub else None
    if not path or not path.exists():
        return ""
    names = [s for n in signals for s in (n, n + "_q")] + ["rst_ni", "first", "past_valid"]
    return ("Counterexample (the last cycles of the failing trace; the last row is where the assertion fails):\n\n"
            + S.table(path, names, last=5))


def property_lines(a):
    return (f"    if (rst_ni && past_valid && ({a['guard']})) P_{a['gap_id']}: assert ({a['check']});\n"
            f"    C_{a['gap_id']}: cover (rst_ni && past_valid && ({a['guard']}) && ({a['cover_when']}));\n"
            + "".join(f"    if (rst_ni && past_valid) assume ({x['expr']});   // {x['why']}\n" for x in a["assumptions"]))


# ---- the AI retry step ----------------------------------------------------------------------------------

def build_prompt(a, rule, outcome, explanation, plog, cex, attempt, rtl_text=None):
    """`rtl_text` maps file name -> source shown to the AI (only the self-test overrides it, to show the mutated RTL)."""
    rtl_text = rtl_text or {}
    rtl = "\n\n".join(f"--- file: {rel(p)} ---\n{numbered(1, rtl_text.get(p.name, p.read_text()).splitlines())}" for p in RTL.values())
    assumptions = "none" if not a["assumptions"] else "; ".join(f"{x['expr']} (because {x['why']})" for x in a["assumptions"])
    return (PROMPT_FILE.read_text().replace("{{GAP_ID}}", a["gap_id"]).replace("{{RULE_ID}}", a["rule_id"])
            .replace("{{RULE_TEXT}}", rule["text"]).replace("{{RULE_SOURCE}}", f"{rule['source_file']}:{rule['line']}")
            .replace("{{RULE_QUOTE}}", " ".join(rule["quote"].split())).replace("{{RTL_SOURCE}}", rtl)
            .replace("{{TARGET}}", a["target"]).replace("{{GUARD}}", a["guard"]).replace("{{CHECK}}", a["check"])
            .replace("{{COVER_WHEN}}", a["cover_when"]).replace("{{ASSUMPTIONS}}", assumptions)
            .replace("{{HARNESS_PROPERTY_LINES}}", property_lines(a)).replace("{{ATTEMPT}}", str(attempt))
            .replace("{{OUTCOME}}", outcome.replace("_", " ")).replace("{{OUTCOME_EXPLANATION}}", explanation)
            .replace("{{LOG_EXCERPT}}", log_excerpt(plog)).replace("{{COUNTEREXAMPLE}}", cex)
            .replace("{{VOCAB}}", H.vocab_text(a["target"])))


def diagnose(a, rule, outcome, explanation, plog, cex, attempt, purpose, rtl_text=None):
    """Ask the AI. Returns (diagnosis dict or None, rejection reason or None, ai log names)."""
    before = set(AI_LOGS.glob("*.json")) if AI_LOGS.exists() else set()
    reply = ask(build_prompt(a, rule, outcome, explanation, plog, cex, attempt, rtl_text), purpose=purpose)
    logs = sorted(p.name for p in AI_LOGS.glob("*.json") if p not in before)
    try:
        obj = parse_object(reply)
    except (ValueError, json.JSONDecodeError) as e:
        return None, f"reply was not a usable JSON object ({e})", logs
    d = obj.get("diagnosis")
    if d not in ("property_wrong", "rtl_wrong", "harness_problem"):
        return None, f"diagnosis {d!r} is not one of property_wrong / rtl_wrong / harness_problem", logs
    if not isinstance(obj.get("explanation"), str) or not obj["explanation"].strip():
        return None, "explanation is missing", logs
    if d == "rtl_wrong":
        if outcome != "base_fail":
            return None, f"rtl_wrong is only valid after a base-case counterexample, not after '{outcome}'", logs
        return {"diagnosis": d, "explanation": obj["explanation"], "rtl_line": obj.get("rtl_line"), "revised": None}, None, logs
    rev = obj.get("revised")
    if not isinstance(rev, dict):
        return None, f"diagnosis {d} needs a `revised` property", logs
    probe = {"gap_id": a["gap_id"], "target": a["target"], "why_target": a["why_target"], "rtl_file": Path(a["rtl_file"]).name,
             "rtl_quote": a["rtl_quote"], "guard": rev.get("guard"), "check": rev.get("check"), "cover_when": rev.get("cover_when"),
             "assumptions": rev.get("assumptions") or [], "covers": a["covers"], "does_not_cover": a["does_not_cover"]}
    ok, why = validate(probe, {"gap_id": a["gap_id"], "rule_id": a["rule_id"]})
    if not ok:
        return None, f"revised property rejected by the checks: {why}", logs
    return {"diagnosis": d, "explanation": obj["explanation"], "rtl_line": obj.get("rtl_line"),
            "revised": {k: ok[k] for k in ("guard", "check", "cover_when", "assumptions")}}, None, logs


# ---- one gap, full loop ---------------------------------------------------------------------------------

def save_attempt(art_dir, n, work_dir, r, a):
    d = Path(art_dir) / f"attempt{n}"
    d.mkdir(parents=True, exist_ok=True)
    for f in ("harness.sv", "harness.sby"):
        (d / f).write_text(portable((Path(work_dir) / f).read_text()))      # no machine-specific paths in saved files
    (d / "prove.log").write_text(portable(r["_logs"]["prove"]))
    (d / "cover.log").write_text(portable(r["_logs"]["cover"]))
    for sub, pat in (("harness_prove", "trace*.vcd"), ("harness_cover", "trace*.vcd")):
        for v in sorted((Path(work_dir) / sub / "engine_0").glob(pat)):
            shutil.copy(v, d / f"{sub.split('_')[1]}_{v.name}")
    return rel(d) if str(d).startswith(str(REPO_ROOT)) else str(d)


def final_verdict(outcome):
    return {"proven": "proven", "base_fail": "refuted_with_counterexample", "vacuous": "vacuous"}.get(outcome, "gave_up")


def run_loop(a, rule, work_dir, art_dir, purpose_prefix="sva_retry", rtl_text=None):
    """Run property `a` (dict from assertions.json) in work_dir, retrying with the AI up to MAX_RETRIES times."""
    work_dir = Path(work_dir)
    shutil.rmtree(art_dir, ignore_errors=True)          # no stale attempts from an earlier run
    cur, attempts, diagnosis_note = dict(a), [], None
    signals = [n for n, *_ in H.VOCAB[a["target"]]]
    for n in range(1, MAX_RETRIES + 2):
        (work_dir / "harness.sv").write_text(H.render_harness(cur["target"], cur))
        r = S.run_gap(work_dir)
        outcome, explanation = outcome_of(r, a["depth"])
        rec = {"attempt": n, "guard": cur["guard"], "check": cur["check"], "cover_when": cur["cover_when"],
               "assumptions": cur["assumptions"], "prove": r["prove"]["status"], "cover": r["cover"]["status"],
               "outcome": outcome, "artifacts": save_attempt(art_dir, n, work_dir, r, cur)}
        if diagnosis_note:
            rec["revised_after"] = diagnosis_note
        attempts.append(rec)
        print(f"    attempt {n}: prove={r['prove']['status']}, cover={r['cover']['status']} -> {outcome}")
        if outcome == "proven":
            break
        if n > MAX_RETRIES:
            break
        cex = counterexample(work_dir, r["prove"]["status"], signals)
        d, bad, logs = diagnose(cur, rule, outcome, explanation, r["_logs"]["prove"], cex, n, f"{purpose_prefix}_{a['gap_id']}_{n}", rtl_text)
        rec["ai_logs"] = logs
        if bad:
            rec["diagnosis_rejected"] = bad
            print(f"      AI diagnosis rejected: {bad}")
            diagnosis_note = None
            continue
        rec["diagnosis"] = {k: d[k] for k in ("diagnosis", "explanation", "rtl_line")}
        print(f"      AI says {d['diagnosis']}: {d['explanation'][:110]}")
        if d["diagnosis"] == "rtl_wrong":
            rec["stopped"] = "AI judged the RTL wrong after a base-case counterexample"
            break
        changed = [k for k in ("guard", "check", "cover_when", "assumptions") if d["revised"][k] != cur[k]]
        diagnosis_note = {"diagnosis": d["diagnosis"], "changed": changed}
        cur = {**cur, **d["revised"]}
    last = attempts[-1]
    verdict = final_verdict(last["outcome"])
    flags = []
    if len(attempts) > 1:
        flags.append("property was revised by the AI after a failed run: review the final text")
    if cur["assumptions"]:
        flags.append(f"{len(cur['assumptions'])} assumption(s): the proof holds only under them")
    if a.get("source", "ai") != "ai":
        flags.append(f"{a['source'].replace('_', ' ')} (not AI output)")
    if last.get("stopped"):
        flags.append("AI blames the RTL: needs your review before calling it a finding")
    return {"gap_id": a["gap_id"], "rule_id": a["rule_id"], "target": a["target"], "depth": a["depth"], "verdict": verdict,
            "attempts": attempts, "final_property": {k: cur[k] for k in ("guard", "check", "cover_when", "assumptions")},
            "review_flags": flags}


# ---- driver ---------------------------------------------------------------------------------------------

def rules_by_id():
    return {r["id"]: r for r in json.loads((REPO_ROOT / "results/rv_timer/rules.json").read_text())["rules"]}


def run_all(only=None):
    """Prove every property, or only the gaps in `only` (used after a change: see `python -m atlas.impact`).
    With `only`, the other gaps' saved results are kept as they were and just those entries are replaced."""
    from atlas.formal.props import load_properties
    rules = rules_by_id()
    props = load_properties()
    if only:
        unknown = sorted(set(only) - {a["gap_id"] for a in props})
        if unknown:
            raise SystemExit(f"unknown gap id(s): {unknown}")
    out = []
    for a in props:
        if only and a["gap_id"] not in only:
            continue
        print(f"  {a['gap_id']} ({a['target']}, depth {a['depth']})")
        gap_art = PROOFS / a["gap_id"]
        shutil.rmtree(gap_art, ignore_errors=True)
        out.append(run_loop(a, rules[a["rule_id"]], REPO_ROOT / a["dir"], gap_art))
    if only:
        old = json.loads((PROOFS / "proofs.json").read_text())["results"]
        fresh = {o["gap_id"]: o for o in out}
        out = [fresh.get(o["gap_id"], o) for o in old]
    res = {"meta": {"tool": "SymbiYosys (smtbmc, k-induction + cover)", "max_retries": MAX_RETRIES,
                    "verdicts": {v: sum(o["verdict"] == v for o in out) for v in
                                 ("proven", "refuted_with_counterexample", "vacuous", "gave_up")},
                    "needed_retry": [o["gap_id"] for o in out if len(o["attempts"]) > 1]},
           "results": out}
    (PROOFS / "proofs.json").write_text(json.dumps(res, indent=1) + "\n")
    return res


def render_md(res, mutation):
    m = res["meta"]
    out = ["# Atlas formal results: rv_timer", "",
           "Tool: SymbiYosys with the smtbmc engine. `prove` = k-induction (base case from reset plus induction step) at the depth shown;",
           "`cover` = search for a trace that reaches the guard. A verdict is `proven` only when BOTH succeed.", "",
           "| Gap | Rule | Module | Depth | Verdict | Attempts | Flags |", "|---|---|---|---|---|---|---|"]
    out += [f"| {o['gap_id']} | {o['rule_id']} | {o['target']} | {o['depth']} | **{o['verdict']}** | {len(o['attempts'])} | "
            f"{'; '.join(o['review_flags']) or 'none'} |" for o in res["results"]]
    out += ["", "Verdict counts: " + ", ".join(f"{v} {n}" for v, n in m["verdicts"].items()), ""]
    if m["needed_retry"]:
        out += [f"Needed the AI retry loop: {', '.join(m['needed_retry'])}.", ""]
    else:
        out += ["**No property needed the retry loop**: every one proved and covered on its first run. The loop is tested separately "
                "on seeded failures (see below).", ""]
    for o in res["results"]:
        f = o["final_property"]
        out += [f"## {o['gap_id']} ({o['rule_id']}): {o['verdict']}", "", f"- guard: `{f['guard']}`", f"- check: `{f['check']}`",
                f"- assumptions: {'none' if not f['assumptions'] else '; '.join(x['expr'] for x in f['assumptions'])}"]
        for a in o["attempts"]:
            out.append(f"- attempt {a['attempt']}: prove {a['prove']}, cover {a['cover']} ({a['outcome']}); logs and traces in `{a['artifacts']}`")
            if "diagnosis" in a:
                out.append(f"  - AI diagnosis: {a['diagnosis']['diagnosis']}: {a['diagnosis']['explanation']}")
        out.append("")
    if mutation:
        out += ["## Do the properties catch a broken design? (mutation check)", "",
                "Each property was also run on hand-made bugs in a COPY of the RTL. `KILLED` = the property failed (it notices the bug).",
                "A property is only expected to catch bugs it is about. `survived` on a related bug is a hole to know about.", ""]
        by = {}
        for r in mutation["results"]:
            by.setdefault(r["gap_id"], []).append(r)
        bugs = {m_["name"]: m_["bug"] for m_ in mutation["mutants"]}
        for gid in sorted(by):
            out.append(f"- **{gid}**: " + "; ".join(f"{r['mutant']} {r['outcome'].upper() if r['killed'] else 'survived'}"
                                                   + ("" if r["killed"] or r["cover"] == "reached" else " (cover unreachable on this mutant)") for r in by[gid]))
        out += ["", "Bugs tried: " + "; ".join(f"`{k}` = {v}" for k, v in bugs.items()), ""]
    return "\n".join(out)


# ---- self-test of the retry loop ------------------------------------------------------------------------

def selftest():
    """Seed two failures and check the loop behaves: (1) a wrong property must be repaired, (2) a real RTL bug must be
    reported as an RTL problem, not hidden by weakening the property. These are tests of the loop, not findings."""
    from atlas.formal.mutation import MUTANTS
    doc = json.loads(ASSERTIONS.read_text())
    base = next(a for a in doc["assertions"] if a["gap_id"] == "G20")
    rule = rules_by_id()[base["rule_id"]]
    tmp = Path(tempfile.mkdtemp(prefix="atlas_selftest_")).resolve()
    results = []
    try:
        cases = [("wrong_property", {**base, "check": "intr0_q"}, None),
                 ("seeded_rtl_bug", dict(base), next(m for m in MUTANTS if m[0] == "low32_compare"))]
        only = [x for x in sys.argv if x.startswith("--case=")]
        for name, a, mut in cases:
            if only and f"--case={name}" not in only:
                continue
            print(f"  selftest {name}")
            wd = tmp / name
            wd.mkdir()
            rtl, shown = H.rtl_files_for(a["target"]), None
            if mut:
                (wd / "m").mkdir()
                src = (REPO_ROOT / "opentitan/hw/ip/rv_timer/rtl" / mut[2]).read_text()
                (wd / "m" / mut[2]).write_text(src.replace(mut[3][0], mut[3][1]))
                shown = {mut[2]: src.replace(mut[3][0], mut[3][1])}      # the AI is shown the RTL that actually ran
                rtl = [wd / "m" / mut[2] if Path(f).name == mut[2] else f for f in rtl]
            (wd / "harness.sby").write_text(H.render_sby(a["target"], a["depth"], rtl, wd))
            res = run_loop(a, rule, wd, PROOFS / "_selftest" / name, purpose_prefix=f"sva_retry_selftest_{name}", rtl_text=shown)
            res["case"] = name
            res["seeded"] = "check replaced by the previous-cycle signal intr0_q" if not mut else f"RTL bug: {mut[4]}"
            results.append(res)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = PROOFS / "_selftest" / "selftests.json"
    old = {r["case"]: r for r in json.loads(out.read_text())} if out.exists() else {}
    old.update({r["case"]: r for r in results})
    out.write_text(json.dumps(list(old.values()), indent=1) + "\n")
    return results


def main(argv):
    PROOFS.mkdir(parents=True, exist_ok=True)
    if "--selftest" in argv:
        for r in selftest():
            print(f"{r['case']}: verdict {r['verdict']} after {len(r['attempts'])} attempt(s); flags: {r['review_flags']}")
        return
    only = None
    for x in argv:
        if x.startswith("--only="):
            only = [g.strip() for g in x.split("=", 1)[1].split(",") if g.strip()]
    res = run_all(only)
    mpath = PROOFS / "mutation.json"
    mutation = json.loads(mpath.read_text()) if mpath.exists() else None
    (REPO_ROOT / "results/rv_timer/proofs.md").write_text(render_md(res, mutation))
    print("\nverdicts:", res["meta"]["verdicts"], "| needed retry:", res["meta"]["needed_retry"] or "none")
    print("Saved results/rv_timer/proofs/proofs.json and results/rv_timer/proofs.md")


if __name__ == "__main__":
    main(sys.argv)
