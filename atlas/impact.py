"""Change-impact tracer: given a git diff, use the Atlas graph to say what it touches and what must be re-run.

    python -m atlas.impact --diff change.diff          # a unified diff file ("-" reads stdin)
    python -m atlas.impact --worktree                  # uncommitted changes in the opentitan/ checkout
    python -m atlas.impact --rev A..B                  # a commit range in the opentitan/ checkout
    python -m atlas.impact --demo                      # three small example changes (see demo/impact/)
    python -m atlas.impact --selftest                  # check against the planted bugs: no failing proof may be left off the list

What it answers, for the files and lines the diff changes:
  * which rules, testpoints, tests and sequences are affected, and WHY (the changed line, the signal or entry it belongs to);
  * which AI links cite a changed line (their quotes need re-checking);
  * which formal proofs to re-run. This part is exact, not a guess: a proof depends only on the RTL files its harness compiles
    plus its own harness file, so a proof must be re-run if, and only if, one of those files changed;
  * which other checks to re-run (lint, simulation, evidence checker) and the commands.

How lines are mapped: the diff is read on its OLD side, because the graph describes the checkout as it is now. Each removed line counts
as changed; a pure addition counts as touching the old lines just before and after it. Every removed or context line is compared with the
file on disk; if they differ, the diff was made against another version than the graph and the report says so.
Nothing here modifies opentitan/ (git diff only reads).

Honest limits (also printed in every report): rule links come partly from the AI (recall on hand labels is low), so the rule list can miss rules;
downstream data flow through assignments is not traced (the graph has no expression-level data flow); entry extents in testplans and
sequences run from an entry's first line to the next entry's first line.
"""
import difflib
import json
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from atlas.agents.extract_rules import _normalize
from atlas.formal import harness as H
from atlas.formal.props import load_properties
from atlas.ingest.common import OPENTITAN, REPO_ROOT, rel

R = REPO_ROOT / "results" / "rv_timer"
OUT = R / "impact"
DEMO_DIR = REPO_ROOT / "demo" / "impact"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# ---- 1. read the diff ------------------------------------------------------------------------------------
def norm_path(p):
    p = p.split("\t")[0].strip()
    if p.startswith(("a/", "b/")):
        p = p[2:]
    if p.startswith("hw/") or p.startswith("util/"):
        p = "opentitan/" + p                      # diff made from inside the opentitan checkout
    return p


def parse_diff(text):
    files, cur, old_ln, rem_old, rem_new, old_name, removed_in_block = {}, None, 0, 0, 0, None, False
    for line in text.splitlines():
        in_hunk = rem_old > 0 or rem_new > 0
        if not in_hunk and line.startswith("--- "):
            old_name = line[4:].split("\t")[0].strip()
            continue
        if not in_hunk and line.startswith("+++ "):
            new_name = line[4:].split("\t")[0].strip()
            path = norm_path(old_name if new_name == "/dev/null" else new_name)
            cur = files.setdefault(path, {"lines": set(), "removed": {}, "context": {}, "new_file": old_name == "/dev/null",
                                          "deleted": new_name == "/dev/null"})
            continue
        m = HUNK.match(line) if not in_hunk else None
        if m and cur is not None:
            removed_in_block = False
            old_ln, rem_old, rem_new = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1), int(m.group(4) if m.group(4) is not None else 1)
            if rem_old == 0:                       # pure insertion after old line `old_ln`
                cur["lines"].update({max(old_ln, 1), old_ln + 1})
                old_ln += 1
            continue
        if not in_hunk or cur is None:
            continue
        if line.startswith("-"):
            cur["lines"].add(old_ln); cur["removed"][old_ln] = line[1:]; old_ln += 1; rem_old -= 1; removed_in_block = True
        elif line.startswith("+"):
            if not removed_in_block:             # a pure addition touches its neighbours; a replacement is already covered by the removed lines
                cur["lines"].update({max(old_ln - 1, 1), old_ln})
            rem_new -= 1
        elif line.startswith("\\"):
            pass
        else:
            cur["context"][old_ln] = line[1:]; old_ln += 1; rem_old -= 1; rem_new -= 1; removed_in_block = False
    return files


def base_check(path, info):
    """Compare the diff's old-side lines with the file on disk. Returns (checked, mismatched)."""
    f = REPO_ROOT / path
    if not f.exists():
        return 0, 0
    lines = f.read_text(errors="replace").splitlines()
    checked = bad = 0
    for ln, txt in {**info["context"], **info["removed"]}.items():
        checked += 1
        if ln > len(lines) or lines[ln - 1].rstrip() != txt.rstrip():
            bad += 1
    return checked, bad


def ranges(lines):
    out, s = [], None
    for n in sorted(lines):
        if s is None:
            s = p = n
        elif n == p + 1:
            p = n
        else:
            out.append((s, p)); s = p = n
    if s is not None:
        out.append((s, p))
    return ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in out)


# ---- 2. the graph --------------------------------------------------------------------------------------------
class Model:
    def __init__(self):
        g = json.loads((R / "graph.json").read_text())
        self.nodes = {n["id"]: n for n in g["nodes"]}
        self.edges = g["edges"]
        self.out = defaultdict(list)
        self.inn = defaultdict(list)
        for e in self.edges:
            self.out[e["src"]].append(e)
            self.inn[e["dst"]].append(e)
        self._text = {}
        self.spans = self._entry_spans()
        self.props = load_properties()
        self.gaps = {}
        gp = R / "gaps.json"
        if gp.exists():
            for gp_ in json.loads(gp.read_text())["gaps"]:
                self.gaps.setdefault(gp_["rule_id"], []).append(gp_["gap_id"])
        self._deps = {}

    def lines_of(self, path):
        if path not in self._text:
            f = REPO_ROOT / path
            self._text[path] = f.read_text(errors="replace").splitlines() if f.exists() else []
        return self._text[path]

    def quote_span(self, path, quote, line):
        """(first_line, last_line) of `quote` in the file, using the occurrence that starts at `line`."""
        text = "\n".join(self.lines_of(path))
        norm, index = _normalize(text)
        q = " ".join(quote.split())
        pos = norm.find(q) if q else -1
        while pos >= 0:
            a = 1 + text.count("\n", 0, index[pos])
            if a == line:
                return a, 1 + text.count("\n", 0, index[pos + len(q) - 1])
            pos = norm.find(q, pos + 1)
        return line, line

    def _entry_spans(self):
        """Extent of each testpoint/test/sequence/feature entry: first line to the line before the next entry in the same file."""
        by_file = defaultdict(list)
        for n in self.nodes.values():
            if n["type"] in ("testpoint", "test", "sequence", "feature") and n.get("source_file") and n.get("line"):
                by_file[n["source_file"]].append(n)
        spans = {}
        for f, ns in by_file.items():
            total = len(self.lines_of(f)) or 10 ** 9
            ns.sort(key=lambda x: x["line"])
            for i, n in enumerate(ns):
                start = 1 if n["type"] == "sequence" else n["line"]      # a sequence file's changes before the class line still count
                end = (ns[i + 1]["line"] - 1) if i + 1 < len(ns) else total
                spans[n["id"]] = (f, start, max(end, n["line"]))
        return spans

    def deps_of(self, prop):
        """Files a proof depends on: the RTL its harness compiles, `include`d headers, and its own harness file."""
        t = prop["target"]
        if t not in self._deps:
            files = H.rtl_files_for(t)
            self._deps[t] = {rel(f) for f in files} | {rel(h) for h in H.include_headers(files)}
        return self._deps[t] | {f"{prop['dir']}/harness.sv"}


def overlaps(lines, a, b):
    return any(a <= n <= b for n in lines)


def hit_lines(lines, a, b):
    return sorted(n for n in lines if a <= n <= b)


# ---- 3. trace ------------------------------------------------------------------------------------------------
def trace(diff_text, name):
    M = Model()
    files = parse_diff(diff_text)
    for path, info in files.items():
        if info["deleted"] and (REPO_ROOT / path).exists():
            info["lines"] = set(range(1, len(M.lines_of(path)) + 1))
    res = {"name": name, "files": [], "rules": {}, "testpoints": {}, "tests": {}, "sequences": {}, "signals": {}, "relink": [], "proofs": {}, "other": [], "notes": []}
    rules = defaultdict(lambda: {"tier": 3, "why": []})   # 1 = direct, 2 = via the same net across a port, 3 = same file only

    def hit_rule(rid, tier, why):
        r = rules[rid]
        r["tier"] = min(r["tier"], tier)
        if (tier, why) not in r["why"]:
            r["why"].append((tier, why))

    touched_sig, touched_tp, touched_test, touched_seq = {}, {}, {}, {}
    for path, info in sorted(files.items()):
        lines = info["lines"]
        checked, bad = base_check(path, info)
        known = [n for n in M.nodes.values() if n.get("source_file") == path]
        kind = ("rtl" if "/rtl/" in path else "testplan" if "testplan" in path else "dv" if "/dv/" in path else "hjson" if path.endswith(".hjson")
                else "doc" if path.endswith(".md") else "formal" if path.startswith("formal/") else "other")
        res["files"].append({"path": path, "kind": kind, "changed_lines": ranges(lines), "in_graph": bool(known), "new_file": info["new_file"],
                             "base_lines_checked": checked, "base_lines_mismatched": bad})
        if info["new_file"]:
            res["notes"].append(f"{path} is a new file: it is not in the graph yet, so nothing can be traced to it until the graph is rebuilt (`python -m atlas run --ip rv_timer`).")
        if not known and not info["new_file"] and (REPO_ROOT / path).exists() and kind in ("rtl", "other", "dv"):
            if kind == "rtl":
                res["notes"].append(f"{path} is not parsed into the graph (it is a library or shared module, or outside rv_timer). No rules or tests can be traced from it, "
                                    "so an empty rule list here does NOT mean no impact. The proofs and lint that compile it are still listed exactly.")
        if bad:
            res["notes"].append(f"{path}: {bad} of {checked} lines in the diff do not match the file on disk. The diff was made against a different version than the one the graph describes, so line numbers may be off.")

        # (a) signals and wiring in RTL files
        for n in known:
            if n["type"] == "signal" and n.get("line") and n["line"] in lines:
                touched_sig[n["id"]] = (f"declared on changed line {n['line']}", 1)
        for e in M.edges:
            if e["type"] in ("drives", "connects", "maps_to", "instantiates") and e.get("source_file") == path:
                extra = [c["line"] for c in e.get("connections", []) if c.get("line")]
                at = [x for x in [e.get("line")] + extra if x and x in lines]
                if at:
                    for end in (e["src"], e["dst"]):
                        if end.startswith("signal:"):
                            touched_sig.setdefault(end, (f"{e['type']} wiring on changed line {at[0]}", 1))
        # (b) entries in testplans / sim config / dv files
        for nid, (f, a, b) in M.spans.items():
            if f == path and overlaps(lines, a, b):
                n = M.nodes[nid]
                why = f"lines {', '.join(map(str, hit_lines(lines, a, b)[:4]))}{'...' if len(hit_lines(lines, a, b)) > 4 else ''} fall inside this entry ({a}-{b})"
                {"testpoint": touched_tp, "test": touched_test, "sequence": touched_seq}.get(n["type"], {})[nid] = why
        # (c) rules whose own source text changed
        for n in known:
            if n["type"] == "rule":
                a, b = M.quote_span(path, n.get("quote", ""), n.get("line") or 0) if n.get("line") else (0, 0)
                if overlaps(lines, a, b):
                    hit_rule(n["id"], 1, f"its source text ({path.split('/')[-1]}:{a}-{b}) changed")
        # (d) AI links whose evidence quote sits on a changed line
        for e in M.edges:
            if e.get("source") == "ai" and e.get("evidence_file") == path and e.get("evidence_line"):
                a, b = M.quote_span(path, e.get("quote", ""), e["evidence_line"])
                if overlaps(lines, a, b):
                    res["relink"].append({"rule": e["src"].split(":")[1], "type": e["type"], "to": e["dst"], "evidence": f"{path.split('/')[-1]}:{a}-{b}", "confidence": e.get("confidence")})
                    hit_rule(e["src"], 1, f"the quote for its {e['type']} link to {e['dst'].split(':', 1)[1]} ({path.split('/')[-1]}:{a}-{b}) changed")

    # (b2) sequence files that are not graph nodes. A base sequence (here rv_timer_base_vseq) is only ever named by `extends`, so it has no node;
    # OpenTitan names the file after the class, so the file name gives the sequence. Shared environment files affect every test.
    all_tests = [n["id"] for n in M.nodes.values() if n["type"] == "test"]
    for path in files:
        stem = Path(path).stem
        if "/dv/env/seq_lib/" in path and stem.endswith("_vseq"):
            touched_seq.setdefault(f"sequence:{stem}", f"{Path(path).name} changed (the file name is the class name)")
        elif "/dv/env/" in path or "/dv/tb/" in path:
            for t in all_tests:
                touched_test.setdefault(t, f"{Path(path).name} is part of the shared UVM environment used by every test")
    # (e) same net across a module boundary: one hop
    for sid in list(touched_sig):
        for e in M.out[sid] + M.inn[sid]:
            if e["type"] == "connects":
                other = e["dst"] if e["src"] == sid else e["src"]
                touched_sig.setdefault(other, (f"connected to {sid.split(':')[1]} (same net), which changed", 2))
    # signals -> rules
    for sid, (why, tier) in touched_sig.items():
        for e in M.inn[sid]:
            if e["type"] == "realized_by":
                hit_rule(e["src"], tier, f"signal {sid.split(':')[1]}: {why}")
    # coarse tier: any signal that lives in a changed file
    changed_paths = set(files)
    for n in M.nodes.values():
        if n["type"] == "signal" and n.get("source_file") in changed_paths:
            for e in M.inn[n["id"]]:
                if e["type"] == "realized_by":
                    hit_rule(e["src"], 3, f"realized by signal {n['id'].split(':')[1]} in a changed file, but no changed line touches it")

    # testpoints, tests, sequences
    ext = defaultdict(list)
    for n in M.nodes.values():
        if n["type"] == "sequence" and n.get("extends"):
            ext[f"sequence:{n['extends']}"].append(n["id"])

    def descendants(sid, seen=None):
        seen = seen if seen is not None else set()
        for c in ext.get(sid, []):
            if c not in seen:
                seen.add(c); descendants(c, seen)
        return seen

    all_seq = dict(touched_seq)
    for s in list(touched_seq):
        for d in descendants(s):
            all_seq.setdefault(d, f"extends {s.split(':')[1]}, which changed")
    for s, why in all_seq.items():
        for e in M.inn[s]:
            if e["type"] == "runs_sequence":
                touched_test.setdefault(e["src"], f"runs sequence {s.split(':')[1]}: {why}")
    for t, why in list(touched_test.items()):
        for e in M.inn[t]:
            if e["type"] == "planned_by":
                touched_tp.setdefault(e["src"], f"planned by test {t.split(':')[1]}: {why}")
    for tp, why in touched_tp.items():
        for e in M.out[tp]:
            if e["type"] == "planned_by":
                touched_test.setdefault(e["dst"], f"planned by testpoint {tp.split(':')[1]}: {why}")
        for e in M.inn[tp]:
            if e["type"] == "checked_by":
                hit_rule(e["src"], 1, f"checked by testpoint {tp.split(':')[1]} (AI link, confidence {e.get('confidence')})")

    res["signals"] = {k: v[0] for k, v in touched_sig.items()}
    res["testpoints"], res["tests"], res["sequences"] = touched_tp, touched_test, all_seq
    res["rules"] = {k: {"tier": v["tier"], "why": [w for t, w in v["why"] if t == v["tier"]], "why_all": [w for _, w in v["why"]], "gaps": M.gaps.get(k, []), "text": M.nodes[k]["text"],
                        "proofs": [p["gap_id"] for p in M.props if p["rule_id"] == k.split(":")[1]]} for k, v in rules.items()}

    # ---- proofs: exact, by file dependence ----
    for p in M.props:
        deps = M.deps_of(p)
        hit = sorted(deps & changed_paths)
        direct = False
        if p.get("rtl_file") in files:
            q = p.get("rtl_quote", "")
            a, b = M.quote_span(p["rtl_file"], q, p["rtl_line"]) if q else (p["rtl_line"], p["rtl_line"])
            direct = overlaps(files[p["rtl_file"]]["lines"], a, b)
        entry = {"gap": p["gap_id"], "rule": p["rule_id"], "target": p["target"], "files": hit, "cites_changed_line": direct}
        res["proofs"][p["gap_id"]] = {**entry, "rerun": bool(hit)}
    rerun = [g for g, v in res["proofs"].items() if v["rerun"]]
    res["commands"] = []
    if rerun:
        res["commands"].append(("formal proofs", f"python -m atlas.formal.prove --only={','.join(rerun)}"))
    lint_inputs = {"opentitan/hw/ip/rv_timer/rtl/timer_core.sv"}
    for p in M.props:
        lint_inputs |= M.deps_of(p)
    if changed_paths & lint_inputs:
        res["commands"].append(("lint", "python -m atlas.lint.run_lint"))
    if "opentitan/hw/ip/rv_timer/rtl/timer_core.sv" in changed_paths:
        res["commands"].append(("directed simulation", "python -m atlas.sim.run_sim"))
    if any(f["kind"] in ("testplan", "dv", "hjson", "doc") or f["kind"] == "rtl" for f in res["files"]):
        res["commands"].append(("graph, evidence, gaps", "python -m atlas run --ip rv_timer      (saved AI outputs are reused; steps H and M re-check your sheets)"))
    if res["relink"] or any(v["tier"] == 1 and any("source text" in w for w in v["why"]) for v in res["rules"].values()):
        res["notes"].append("Some AI rules or links cite changed lines. Their quotes can no longer be trusted until re-checked. A fresh AI run does that "
                            "(`python -m atlas run --ip rv_timer --refresh-ai`) but it renumbers rules and gaps, so you would have to redo your labels and gap review.")
    if not rerun:
        res["notes"].append("No formal proof needs re-running: a proof depends only on the RTL files its harness compiles and its own harness file, and none of those changed.")
    return res


# ---- 4. report -----------------------------------------------------------------------------------------------
LIMITS = ["Rule links are partly AI-made (recall against hand labels is low), so the rule list can MISS rules; the proof list does not have this problem.",
          "Downstream data flow through assignments is not traced: the graph has no expression-level data flow. A changed signal affects its own rules and the signal on the other side of a module port, not everything computed from it.",
          "Entry extents in testplans, tests and sequences run from an entry's first line to the next entry's first line (the graph stores start lines only).",
          "A pure addition counts as touching the old lines just before and after it, so the report can over-report by a line; a removed or replaced line is always counted."]


def render(res, truth=None):
    rules = res["rules"]
    t1 = {k: v for k, v in rules.items() if v["tier"] == 1}
    t2 = {k: v for k, v in rules.items() if v["tier"] == 2}
    t3 = {k: v for k, v in rules.items() if v["tier"] == 3}
    rerun = [g for g, v in res["proofs"].items() if v["rerun"]]
    order = lambda ks: sorted(ks, key=lambda x: int(x.split(":")[1][1:]))
    out = [f"# Change impact: {res['name']}", "",
           f"**{len(res['files'])} file(s) changed. Rules: {len(t1)} directly affected, {len(t2)} reached across a module port, {len(t3)} more in the same file only. "
           f"{len(rerun)} of {len(res['proofs'])} formal proofs need re-running.**", "",
           "## Files changed", "", "| File | Kind | Changed (old) lines | In graph | Diff matches disk |", "|---|---|---|---|---|"]
    for f in res["files"]:
        ok = "n/a" if not f["base_lines_checked"] else ("yes" if not f["base_lines_mismatched"] else f"**NO ({f['base_lines_mismatched']}/{f['base_lines_checked']} lines differ)**")
        out.append(f"| `{f['path'].replace('opentitan/hw/ip/rv_timer/', '.../')}` | {f['kind']} | {f['changed_lines']} | {'yes' if f['in_graph'] else 'no'} | {ok} |")
    out += ["", "## Rules directly affected", "",
            "Direct = the rule's own source text changed, a quoted evidence line of one of its links changed, or a signal it is realized by is wired or declared on a changed line.", ""]
    if t1:
        out += ["| Rule | Why | Gaps | Formal proofs for it | Rule text |", "|---|---|---|---|---|"]
        for k in order(t1):
            v = t1[k]
            out.append(f"| {k.split(':')[1]} | {'; '.join(v['why'][:2])}{' (+%d more)' % (len(v['why']) - 2) if len(v['why']) > 2 else ''} | {', '.join(v['gaps']) or '-'} | {', '.join(v['proofs']) or '-'} | {v['text'][:90]} |")
    else:
        out.append("None.")
    if t2:
        out += ["", f"**Reached across a module port** (a signal they are realized by is on the same net as a changed signal; {len(t2)}): " + ", ".join(k.split(":")[1] for k in order(t2))]
    if t3:
        out += ["", f"**Same file only** (realized by a signal in a changed file, but no changed line touches it; {len(t3)}): " + ", ".join(k.split(":")[1] for k in order(t3))]
    out += ["", "## Testpoints, tests and sequences affected", ""]
    for label, d in (("Testpoints", res["testpoints"]), ("Tests", res["tests"]), ("Sequences", res["sequences"])):
        out.append(f"- **{label}** ({len(d)}): " + (", ".join(k.split(':', 1)[1] for k in sorted(d)) or "none"))
    if res["signals"]:
        out += ["", "Signals touched: " + ", ".join(f"`{k.split(':')[1]}`" for k in sorted(res["signals"]))]
    if res["relink"]:
        out += ["", "## AI links whose quoted evidence is on a changed line (re-check these)", "", "| Rule | Link | Evidence | AI confidence |", "|---|---|---|---|"]
        out += [f"| {r['rule']} | {r['type']} -> {r['to'].split(':', 1)[1]} | {r['evidence']} | {r['confidence']} |" for r in res["relink"]]
    out += ["", "## Formal proofs", ""]
    out += ["| Proof | Rule | Module | Re-run? | Why |", "|---|---|---|---|---|"]
    for g, v in res["proofs"].items():
        why = ("cites a changed line, and compiles " if v["cites_changed_line"] else "compiles ") + ", ".join(f"`{x.split('/')[-1]}`" for x in v["files"][:3]) if v["rerun"] else "none of its files changed"
        out.append(f"| {g} | {v['rule']} | {v['target']} | {'**YES**' if v['rerun'] else 'no'} | {why} |")
    out += ["", "## What to re-run", ""]
    out += [f"- {what}: `{cmd}`" for what, cmd in res["commands"]] or ["- nothing"]
    if truth:
        out += ["", "## Check against reality", "", truth]
    if res["notes"]:
        out += ["", "## Notes", ""] + [f"- {n}" for n in res["notes"]]
    out += ["", "## Limits of this trace", ""] + [f"- {x}" for x in LIMITS]
    return "\n".join(out) + "\n"


# ---- 5. demo -------------------------------------------------------------------------------------------------
TC = "hw/ip/rv_timer/rtl/timer_core.sv"
RV = "hw/ip/rv_timer/rtl/rv_timer.sv"
TP = "hw/ip/rv_timer/data/rv_timer_testplan.hjson"
DEMOS = [
    ("rtl_compare_change", "A one-character change in timer_core.sv: the interrupt compare `>=` becomes `>`", TC,
     "(mtime >= mtimecmp[t])", "(mtime > mtimecmp[t])", "strict_compare"),
    ("rtl_interrupt_clear_change", "A one-line change in rv_timer.sv: a compare write no longer enables the interrupt-state write", RV,
     "assign hw2reg.intr_state0[0].de = intr_timer_state_de | mtimecmp_update[0][0];", "assign hw2reg.intr_state0[0].de = intr_timer_state_de;", "clear_enable_dropped"),
    ("testplan_text_change", "A wording change inside one testpoint of the testplan (no RTL change at all)", TP,
     "min_value", "min_value_zero", None),
]


def make_git_diff(rel_in_ot, old, new):
    """A real `git diff` (with the usual 3 lines of context) for a one-spot edit, made in a throwaway repo. opentitan/ is only read."""
    src = (OPENTITAN / rel_in_ot).read_text()
    if src.count(old) < 1:
        raise SystemExit(f"demo edit: text {old!r} not found in {rel_in_ot}")
    new_src = src.replace(old, new, 1)
    with tempfile.TemporaryDirectory(prefix="atlas_impact_demo_") as d:
        d = Path(d).resolve()
        f = d / rel_in_ot
        f.parent.mkdir(parents=True)
        f.write_text(src)
        env = ["-c", "user.name=demo", "-c", "user.email=demo@example.invalid"]
        subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        subprocess.run(["git", *env, "add", "-A"], cwd=d, check=True)
        subprocess.run(["git", *env, "commit", "-q", "-m", "base"], cwd=d, check=True)
        f.write_text(new_src)
        return subprocess.run(["git", "diff"], cwd=d, capture_output=True, text=True, check=True).stdout


def demo_truth(mutant, res):
    """For a demo that equals one of the mutation-check bugs, compare the tracer's re-run list with the proofs that really failed."""
    mj = R / "proofs" / "mutation.json"
    if not mutant or not mj.exists():
        return None
    mine = [r for r in json.loads(mj.read_text())["results"] if r["mutant"] == mutant]
    failed = sorted({r["gap_id"] for r in mine if r["killed"]})
    ran = sorted({r["gap_id"] for r in mine})
    rerun = sorted(g for g, v in res["proofs"].items() if v["rerun"])
    missed = [g for g in failed if g not in rerun]
    verdict = f"**The tracer MISSED {missed}.**" if missed else "Every proof that failed was on the tracer's re-run list: **sound on this example.**"
    return (f"This edit is the same as the planted bug `{mutant}` from the mutation check, where the proofs were really run on the changed RTL. "
            f"Proofs that actually FAILED on it: {', '.join(failed) or 'none'}. The tracer said to re-run: {', '.join(rerun) or 'none'}. {verdict} "
            f"The tracer's list is every proof that compiles the changed file, so it is longer than the set that fails; it cannot know in advance which will fail.")


def run_demo():
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    allres = []
    for name, title, path, old, new, mutant in DEMOS:
        diff = make_git_diff(path, old, new)
        (DEMO_DIR / f"{name}.diff").write_text(diff)
        res = trace(diff, name)
        res["title"] = title
        save(res, title, demo_truth(mutant, res))
        allres.append(res)
    index = ["# Change-impact tracer: demo", "",
             "Three small example changes, each a real `git diff` made in a throwaway repo from the OpenTitan source (`opentitan/` itself is never edited). Diffs are in `demo/impact/`.", "",
             "| Example | Rules: direct / across a port / same file only | Tests | Proofs to re-run |", "|---|---|---|---|"]
    for r in allres:
        tiers = [sum(1 for v in r["rules"].values() if v["tier"] == i) for i in (1, 2, 3)]
        rr = [g for g, v in r["proofs"].items() if v["rerun"]]
        index.append(f"| [{r['name']}]({r['name']}.md): {r['title']} | {tiers[0]} / {tiers[1]} / {tiers[2]} | {len(r['tests'])} | {len(rr)} of {len(r['proofs'])}: {', '.join(rr) or 'none'} |")
    (OUT / "demo.md").write_text("\n".join(index) + "\n")
    (OUT / "demo.json").write_text(json.dumps([{"name": r["name"], "title": r["title"], "rules_direct": sorted(k for k, v in r["rules"].items() if v["tier"] == 1),
                                                "rules_across_port": sorted(k for k, v in r["rules"].items() if v["tier"] == 2),
                                                "rules_same_file_only": sorted(k for k, v in r["rules"].items() if v["tier"] == 3),
                                                "tests": sorted(r["tests"]), "proofs_to_rerun": [g for g, v in r["proofs"].items() if v["rerun"]]} for r in allres], indent=1) + "\n")
    return allres


def selftest():
    """Soundness check against reality. For each planted bug in the mutation check, make the real diff, trace it, and test the claim
    "every proof that actually FAILED on that bug is on the tracer's re-run list". A tracer that skipped a failing proof would be unsafe."""
    from atlas.formal.mutation import MUTANTS
    mj = json.loads((R / "proofs" / "mutation.json").read_text())["results"]
    rows = []
    for name, target, fname, (old, new), desc in MUTANTS:
        diff = make_git_diff(f"hw/ip/rv_timer/rtl/{fname}", old, new)
        res = trace(diff, f"selftest_{name}")
        rerun = sorted(g for g, v in res["proofs"].items() if v["rerun"])
        ran = sorted({r["gap_id"] for r in mj if r["mutant"] == name})
        failed = sorted({r["gap_id"] for r in mj if r["mutant"] == name and r["killed"]})
        line_only = sorted(g for g, v in res["proofs"].items() if v["cites_changed_line"])
        rows.append({"mutant": name, "bug": desc, "file": fname, "proofs_run_by_mutation_check": ran, "proofs_that_failed": failed, "tracer_rerun": rerun,
                     "missed": [g for g in failed if g not in rerun], "rules_direct": sum(1 for v in res["rules"].values() if v["tier"] == 1),
                     "line_only_rule_would_rerun": line_only, "line_only_rule_misses": [g for g in failed if g not in line_only]})
    ok = all(not r["missed"] for r in rows)
    out = ["# Change-impact tracer: self-test against the planted bugs", "",
           "For each of the 9 planted bugs, the tracer is given the real diff and asked which proofs to re-run. The mutation check already ran the proofs on the changed RTL, "
           "so we know which ones really failed. **A safe tracer never leaves a failing proof off its list.**", "",
           f"**Result: {'every failing proof was on the re-run list in all 9 cases' if ok else 'THE TRACER MISSED A FAILING PROOF'}.**", "",
           "| Planted bug | Edited file | Proofs that really failed | Tracer says re-run | Tracer missed | A cheaper rule (only proofs that cite the changed line) would miss |", "|---|---|---|---|---|---|"]
    out += [f"| {r['mutant']} | {r['file']} | {', '.join(r['proofs_that_failed']) or 'none'} | {', '.join(r['tracer_rerun'])} | {', '.join(r['missed']) or 'none'} | {', '.join(r['line_only_rule_misses']) or 'none'} |" for r in rows]
    cheap = sum(len(r["line_only_rule_misses"]) for r in rows)
    out += ["", f"**Why the tracer uses file dependence, not changed lines:** the cheaper rule would have left {cheap} really-failing proofs off the list across the 9 bugs "
            "(a proof can depend on a line it does not quote: G19 quotes the adder on line 41 but fails when the compare on line 45 is changed; G22 and G23 quote line 82 "
            "but fail when the definition of `mtimecmp_update` on line 75 is changed). That is the reason for the longer list."]
    out += ["", "The re-run list is longer than the failing set on purpose: the tracer re-runs every proof that compiles the changed file, because it cannot know in advance which will fail. "
            "Edits to `rv_timer.sv` leave the `timer_core` proofs off the list, and edits to `timer_core.sv` do not skip anything that compiles it.", "",
            "Not tested here: that a proof outside the list could never fail. It follows from how proofs are built (they read only the files in their harness), not from this test."]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "selftest.md").write_text("\n".join(out) + "\n")
    (OUT / "selftest.json").write_text(json.dumps(rows, indent=1) + "\n")
    return ok, rows


def save(res, title, truth=None):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{res['name']}.md").write_text(render(res, truth))
    (OUT / f"{res['name']}.json").write_text(json.dumps(res, indent=1, default=list) + "\n")


def main(argv):
    if "--demo" in argv or "--selftest" in argv:
        code = 0
        if "--demo" in argv:
            for r in run_demo():
                t1 = sum(1 for v in r["rules"].values() if v["tier"] == 1)
                rr = [g for g, v in r["proofs"].items() if v["rerun"]]
                print(f"{r['name']:28s} rules(direct)={t1:2d} tests={len(r['tests']):2d} re-run proofs: {', '.join(rr) or 'none'}")
        if "--selftest" in argv:
            ok, rows = selftest()
            print(f"(a cheaper 'only proofs that cite the changed line' rule would have missed {sum(len(r['line_only_rule_misses']) for r in rows)} failing proofs)")
            for r in rows:
                print(f"{r['mutant']:22s} failed={','.join(r['proofs_that_failed']) or '-':10s} tracer re-run={','.join(r['tracer_rerun']):28s} missed={','.join(r['missed']) or 'none'}")
            print("selftest:", "OK, no failing proof was missed" if ok else "FAILED")
            code = 0 if ok else 1
        print("Saved results/rv_timer/impact/ and demo/impact/")
        return code
    if "--diff" in argv:
        src = argv[argv.index("--diff") + 1]
        text = sys.stdin.read() if src == "-" else Path(src).read_text()
        name = "stdin" if src == "-" else Path(src).stem
    elif "--worktree" in argv or "--rev" in argv:
        rev = argv[argv.index("--rev") + 1] if "--rev" in argv else None
        cmd = ["git", "-C", str(OPENTITAN), "diff"] + ([rev] if rev else [])
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            print(f"git could not make that diff in the opentitan/ checkout: {p.stderr.strip()}\n"
                  "(this checkout is a shallow clone: it may hold only one commit, so a range like HEAD~1 does not exist)")
            return 2
        text, name = p.stdout, ("rev_" + re.sub(r"\W+", "_", rev)) if rev else "worktree"
    else:
        print(__doc__)
        return 2
    if not text.strip():
        print("The diff is empty: nothing changed.")
        return 0
    res = trace(text, name)
    save(res, name)
    print(render(res))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
