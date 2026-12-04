"""Step J: the linker (AI), with deterministic evidence checks.

For each rule from step I the AI proposes
  - checked_by   rule -> testpoint   (which planned test is meant to verify it)
  - realized_by  rule -> signal      (which RTL signal implements it)
each with a confidence and quoted evidence. These are `ai` edges: suggestions, not facts.

Code then checks every link and keeps only those that pass:
  * the rule id, testpoint id and signal id exist in our graph (no invented ids);
  * a testpoint quote appears, word for word, inside THAT testpoint's own block of the testplan file;
  * a signal quote appears, word for word, in the RTL file of the signal's OWN module (so a similarly named
    signal from another module is caught) and contains the signal's name;
  * confidence is a number between 0 and 1.
Links that fail go to `rejected` with the reason. Line numbers in links.json are the checker's, not the AI's.

Passing these checks means the evidence EXISTS and points at the right place. It does not mean the link is
right: that is judged later by the evidence checker (K), your gap review (M) and your hand labels (Q).

Run it:  python -m atlas.agents.link_rules       (4 AI calls; writes results/rv_timer/links.json)
"""
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from atlas.agents.extract_rules import OUT as RULES_FILE
from atlas.agents.extract_rules import find_quote, numbered, parse_json_array, quote_hits
from atlas.graph.store import build_graph
from atlas.ingest.common import IP_DIR, REPO_ROOT, rel
from atlas.llm import AI_LOGS, AIError, ask

PROMPT_FILE = REPO_ROOT / "prompts" / "link_rules.md"
OUT = REPO_ROOT / "results" / "rv_timer" / "links.json"
RTL_FILES = {"rv_timer": IP_DIR / "rtl" / "rv_timer.sv", "timer_core": IP_DIR / "rtl" / "timer_core.sv"}
LEAF_INDEX = re.compile(r"\[[^\]]*\]")


def load_context():
    """Everything the linker needs from the parsed graph and the rules file (no AI)."""
    g = build_graph(include_ai=False)
    rules = json.loads(RULES_FILE.read_text())["rules"]
    testpoints = {n: d for n, d in g.nodes(data=True) if d["type"] == "testpoint"}
    signals = {n: d for n, d in g.nodes(data=True)
               if d["type"] == "signal" and d["module"] in RTL_FILES}
    return rules, testpoints, signals


def testpoint_blocks(testpoints):
    """{testpoint id: (first_line, last_line)} - the lines of the testplan file that belong to each testpoint."""
    by_file = defaultdict(list)
    for tid, d in testpoints.items():
        by_file[d["source_file"]].append((d["line"], tid))
    blocks = {}
    for f, items in by_file.items():
        items.sort()
        n_lines = len((REPO_ROOT / f).read_text().splitlines())
        for i, (line, tid) in enumerate(items):
            blocks[tid] = (line, items[i + 1][0] - 1 if i + 1 < len(items) else n_lines)
    return blocks


def render_testpoints(testpoints):
    out = []
    for tid in sorted(testpoints):
        d = testpoints[tid]
        out.append(f"### {tid}   (stage {d['stage']})\nname: {d['name']}\ndescription: {d['desc']}")
    return "\n\n".join(out)


def render_signals(signals):
    out = []
    for sid in sorted(signals):
        d = signals[sid]
        kind = "register-interface wire" if d["kind"] == "struct_member" else d["kind"]
        decl = " ".join(x for x in (d.get("data_type"), d.get("dims")) if x)
        out.append(f"{sid}   ({kind}{', ' + decl if decl else ''})")
    return "\n".join(out)


def render_rtl():
    parts = []
    for mod, path in RTL_FILES.items():
        lines = path.read_text().splitlines()
        parts.append(f"--- file: {rel(path)}  (module {mod}) ---\n{numbered(1, lines)}")
    return "\n\n".join(parts)


def render_rules(rules):
    return "\n".join(f"{r['id']} [{r['kind']}] {r['text']}\n    (source: {r['source_file']}:{r['line']}; "
                     f"quote: \"{' '.join(r['quote'].split())}\")" for r in rules)


def build_prompt(batch, testpoints, signals):
    return (PROMPT_FILE.read_text().replace("{{RULES}}", render_rules(batch))
            .replace("{{TESTPOINTS}}", render_testpoints(testpoints))
            .replace("{{RTL_SOURCE}}", render_rtl()).replace("{{SIGNALS}}", render_signals(signals)))


def _confidence_ok(c):
    return isinstance(c, (int, float)) and not isinstance(c, bool) and 0 <= c <= 1


def check_links(reply_items, batch, testpoints, signals, blocks):
    """Split the AI's reply into (verified links, rejected links, rule ids the AI skipped)."""
    rule_ids = {r["id"] for r in batch}
    verified, rejected, seen = [], [], set()
    answered = set()
    texts = {}                                                 # file -> (lines)

    def lines_of(path):
        if path not in texts:
            texts[path] = Path(path).read_text().splitlines()
        return texts[path]

    for item in reply_items:
        rid = item.get("rule_id") if isinstance(item, dict) else None
        if rid not in rule_ids:
            rejected.append({"rule_id": rid, "reason": f"unknown rule id {rid!r} (not in this batch)"}); continue
        answered.add(rid)
        for kind, key in (("checked_by", "testpoints"), ("realized_by", "signals")):
            for link in item.get(key) or []:
                base = {"rule_id": rid, "type": kind, "target": link.get("id") if isinstance(link, dict) else None,
                        "confidence": link.get("confidence") if isinstance(link, dict) else None,
                        "quote": link.get("quote") if isinstance(link, dict) else None,
                        "claimed_line": link.get("line") if isinstance(link, dict) else None,
                        "why": link.get("why") if isinstance(link, dict) else None}
                reason = None
                if not isinstance(link, dict) or not isinstance(base["quote"], str) or not base["quote"].strip():
                    reason = "missing or empty quote"
                elif not _confidence_ok(base["confidence"]):
                    reason = f"confidence {base['confidence']!r} is not a number between 0 and 1"
                elif kind == "checked_by":
                    reason, ev = _check_testpoint(base, testpoints, blocks, lines_of)
                else:
                    reason, ev = _check_signal(base, link, signals, lines_of)
                if reason is None and (rid, base["target"]) in seen:
                    reason = "duplicate of an earlier link"
                if reason:
                    rejected.append({**base, "reason": reason}); continue
                seen.add((rid, base["target"]))
                verified.append({**base, **ev, "verified": True})
    return verified, rejected, sorted(rule_ids - answered)


def _check_testpoint(base, testpoints, blocks, lines_of):
    tid = base["target"]
    if tid not in testpoints:
        return f"unknown testpoint id {tid!r}", None
    d = testpoints[tid]
    lines = lines_of(REPO_ROOT / d["source_file"])
    first, last = blocks[tid]
    hits = [h for h in quote_hits(base["quote"], 1, lines) if first <= h <= last]
    if not hits:
        return (f"quote_not_found: the quote is not inside testpoint {d['name']!r} "
                f"({d['source_file']}:{first}-{last})"), None
    return None, {"evidence_file": d["source_file"], "evidence_line": hits[0]}


def _check_signal(base, link, signals, lines_of):
    sid = base["target"]
    if sid not in signals:
        return f"unknown signal id {sid!r}", None
    d = signals[sid]
    path = RTL_FILES[d["module"]]
    claimed_file = link.get("file")
    if claimed_file is not None and Path(str(claimed_file)).name != path.name:
        return (f"wrong_module_file: {sid} belongs to module {d['module']} ({path.name}) but the evidence was "
                f"taken from {claimed_file}"), None
    q = base["quote"]
    probe = LEAF_INDEX.sub("", q) if d["kind"] == "struct_member" else q
    needle = d["name"]
    present = (needle in probe) if d["kind"] == "struct_member" else bool(re.search(rf"\b{re.escape(needle)}\b", probe))
    if not present:
        return f"signal_name_not_in_quote: the quote does not contain {needle!r}", None
    line = find_quote(q, 1, lines_of(path), base["claimed_line"] if isinstance(base["claimed_line"], int) else None)
    if line is None:
        return f"quote_not_found: the quote does not appear in {path.name}", None
    return None, {"evidence_file": rel(path), "evidence_line": line}


def link_all():
    rules, testpoints, signals = load_context()
    blocks = testpoint_blocks(testpoints)
    order = []                                                  # one batch per source document, in order
    for r in rules:
        if r["source_file"] not in order:
            order.append(r["source_file"])
    all_verified, all_rejected, skipped, per_batch, proposed_total = [], [], [], [], 0
    for src in order:
        batch = [r for r in rules if r["source_file"] == src]
        prompt = build_prompt(batch, testpoints, signals)
        before = set(AI_LOGS.glob("*.json"))
        items = None
        for attempt in (1, 2):
            reply = ask(prompt, purpose=f"link_rules_{Path(src).name}")
            try:
                items = parse_json_array(reply); break
            except (ValueError, json.JSONDecodeError) as e:
                print(f"  {Path(src).name}: attempt {attempt}: reply was not a usable JSON array ({e})")
        logs = sorted(p.name for p in AI_LOGS.glob("*.json") if p not in before)
        if items is None:
            raise AIError(f"{src}: no usable JSON after 2 attempts; see {logs}")
        verified, rejected, missing = check_links(items, batch, testpoints, signals, blocks)
        proposed = len(verified) + len(rejected)
        proposed_total += proposed
        all_verified += verified; all_rejected += rejected; skipped += missing
        per_batch.append({"source_file": src, "rules": len(batch), "proposed": proposed, "verified": len(verified),
                          "rejected": len(rejected), "rules_skipped_by_ai": missing, "ai_logs": logs})
    all_verified.sort(key=lambda l: (l["rule_id"], l["type"], l["target"]))
    doc = {"meta": {"prompt_file": rel(PROMPT_FILE), "prompt_version": int(re.search(r"version:\s*(\d+)", PROMPT_FILE.read_text()).group(1)),
                    "prompt_sha256_12": hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()[:12],
                    "batches": per_batch,
                    "counts": {"rules": len(rules), "proposed": proposed_total, "verified": len(all_verified),
                               "rejected": len(all_rejected),
                               "checked_by": sum(l["type"] == "checked_by" for l in all_verified),
                               "realized_by": sum(l["type"] == "realized_by" for l in all_verified)}},
           "links": all_verified, "rejected": all_rejected}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def main(argv):
    doc = link_all()
    c = doc["meta"]["counts"]
    print(f"Prompt v{doc['meta']['prompt_version']} ({doc['meta']['prompt_sha256_12']})")
    print(f"{'batch':58s} {'rules':>5} {'proposed':>8} {'verified':>8} {'rejected':>8}")
    for b in doc["meta"]["batches"]:
        print(f"{b['source_file']:58s} {b['rules']:>5} {b['proposed']:>8} {b['verified']:>8} {b['rejected']:>8}"
              + (f"   (AI skipped {b['rules_skipped_by_ai']})" if b["rules_skipped_by_ai"] else ""))
    print(f"{'TOTAL':58s} {c['rules']:>5} {c['proposed']:>8} {c['verified']:>8} {c['rejected']:>8}")
    print(f"verified links: {c['checked_by']} checked_by, {c['realized_by']} realized_by")
    print(f"\nSaved {rel(OUT)}")


if __name__ == "__main__":
    main(sys.argv)
