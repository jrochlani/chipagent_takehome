"""Step I: the rule extractor (AI), with a deterministic quote check.

For each source document the AI lists the requirements it states, each with a verbatim quote and a
line number. Code then checks every quote: it must appear, word for word (whitespace aside), in the
text the AI was shown. A rule whose quote is not found is rejected as a hallucination and kept in a
separate list so the failure is visible. The line number in rules.json is the one the CHECKER
computed, never the AI's claim.

Sources (plan step I): the features and countermeasures block of data/rv_timer.hjson, README.md,
doc/theory_of_operation.md, doc/programmers_guide.md.

Run it:  python -m atlas.agents.extract_rules          (4 AI calls; writes results/rv_timer/rules.json)
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from atlas.ingest.common import IP_DIR, REPO_ROOT, rel
from atlas.llm import AI_LOGS, AIError, ask

PROMPT_FILE = REPO_ROOT / "prompts" / "extract_rules.md"
OUT = REPO_ROOT / "results" / "rv_timer" / "rules.json"
KINDS = {"functional", "register", "reset", "interrupt", "security"}
SOURCES = [
    # (path, note shown to the AI, restrict to the features/countermeasures block of the hjson?)
    (IP_DIR / "data" / "rv_timer.hjson",
     "This is an excerpt of a configuration file: the list of named features and security countermeasures of the block.", True),
    (IP_DIR / "README.md", "", False),
    (IP_DIR / "doc" / "theory_of_operation.md", "", False),
    (IP_DIR / "doc" / "programmers_guide.md", "", False),
]


def load_source(path, features_only):
    """Return (first_line_number, lines) of the text the AI will be shown."""
    lines = Path(path).read_text().splitlines()
    if not features_only:
        return 1, lines
    start = next(i for i, l in enumerate(lines) if re.match(r"\s*features:", l))
    end = next(i for i, l in enumerate(lines) if i > start and re.match(r"\s*regwidth:", l))
    return start + 1, lines[start:end]


def numbered(first, lines):
    return "\n".join(f"{first + i:>4}| {l}" for i, l in enumerate(lines))


def build_prompt(path, note, first, lines):
    template = PROMPT_FILE.read_text()
    return (template.replace("{{SOURCE_FILE}}", rel(path)).replace("{{SOURCE_NOTE}}", note)
            .replace("{{NUMBERED_TEXT}}", numbered(first, lines)))


def parse_json_array(reply):
    """Pull the JSON array out of the reply (tolerates a code fence or stray words around it)."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip())
    a, b = text.find("["), text.rfind("]")
    if a < 0 or b < a:
        raise ValueError("no JSON array in the reply")
    data = json.loads(text[a:b + 1])
    if not isinstance(data, list):
        raise ValueError("reply is not a JSON array")
    return data


def _normalize(text):
    """Collapse all whitespace runs to one space; return (normalized, list mapping each char to its original index)."""
    out, index, prev_space = [], [], False
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space and out:
                out.append(" "); index.append(i)
            prev_space = True
        else:
            out.append(ch); index.append(i); prev_space = False
    return "".join(out), index


def quote_hits(quote, first_line, lines):
    """Every line number (in the real file) where `quote` starts inside the shown text.

    Matching ignores differences in whitespace only.
    """
    shown = "\n".join(lines)
    norm, index = _normalize(shown)
    q = " ".join(quote.split())
    if not q:
        return []
    hits, pos = [], norm.find(q)
    while pos >= 0:
        hits.append(first_line + shown.count("\n", 0, index[pos]))
        pos = norm.find(q, pos + 1)
    return hits


def find_quote(quote, first_line, lines, claimed_line=None):
    """Line number where `quote` appears in the shown text, or None.

    If the quote occurs several times, the occurrence closest to the line the AI claimed is used.
    """
    hits = quote_hits(quote, first_line, lines)
    if not hits:
        return None
    if claimed_line is None or not isinstance(claimed_line, int):
        return hits[0]
    return min(hits, key=lambda h: abs(h - claimed_line))


def check_rules(proposed, path, first_line, lines):
    """Split the AI's proposals into (verified, rejected). Each carries what happened."""
    verified, rejected, seen = [], [], set()
    for p in proposed:
        item = {"text": p.get("text"), "quote": p.get("quote"), "claimed_line": p.get("line"),
                "kind": p.get("kind"), "source_file": rel(path)}
        bad = [k for k in ("text", "quote") if not isinstance(p.get(k), str) or not p[k].strip()]
        if bad:
            rejected.append({**item, "reason": f"missing or empty field: {', '.join(bad)}"}); continue
        if p.get("kind") not in KINDS:
            rejected.append({**item, "reason": f"kind {p.get('kind')!r} is not one of {sorted(KINDS)}"}); continue
        line = find_quote(p["quote"], first_line, lines, p.get("line"))
        if line is None:
            rejected.append({**item, "reason": "quote_not_found: the quote does not appear in the source text"}); continue
        key = (" ".join(p["quote"].split()), " ".join(p["text"].split()))
        if key in seen:
            rejected.append({**item, "reason": "duplicate of an earlier rule"}); continue
        seen.add(key)
        verified.append({**item, "line": line, "line_corrected": line != p.get("line"), "verified": True})
    return verified, rejected


def extract():
    prompt_sha = hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()[:12]
    version = re.search(r"version:\s*(\d+)", PROMPT_FILE.read_text()).group(1)
    all_verified, all_rejected, per_source, logs = [], [], [], []
    for order, (path, note, features_only) in enumerate(SOURCES):
        first, lines = load_source(path, features_only)
        prompt = build_prompt(path, note, first, lines)
        before = set(AI_LOGS.glob("*.json")) if AI_LOGS.exists() else set()
        proposed = None
        for attempt in (1, 2):                       # one retry if the reply is not a JSON array
            reply = ask(prompt, purpose=f"extract_rules_{Path(path).name}")
            try:
                proposed = parse_json_array(reply); break
            except (ValueError, json.JSONDecodeError) as e:
                print(f"  {Path(path).name}: attempt {attempt}: reply was not a usable JSON array ({e})")
        new_logs = sorted(p.name for p in AI_LOGS.glob("*.json") if p not in before)
        logs += new_logs
        if proposed is None:
            raise AIError(f"{path.name}: no usable JSON after 2 attempts; see {new_logs}")
        verified, rejected = check_rules(proposed, path, first, lines)
        for r in verified:
            r["_order"] = order
        all_verified += verified
        all_rejected += rejected
        per_source.append({"source_file": rel(path), "lines_shown": [first, first + len(lines) - 1],
                           "proposed": len(proposed), "verified": len(verified), "rejected": len(rejected),
                           "ai_logs": new_logs})
    all_verified.sort(key=lambda r: (r["_order"], r["line"]))
    rules = []
    for i, r in enumerate(all_verified, 1):
        r.pop("_order")
        rules.append({"id": f"R{i:02d}", "text": r["text"], "quote": r["quote"], "source_file": r["source_file"],
                      "line": r["line"], "kind": r["kind"], "line_corrected": r["line_corrected"], "verified": True})
    doc = {"meta": {"prompt_file": rel(PROMPT_FILE), "prompt_version": int(version), "prompt_sha256_12": prompt_sha,
                    "sources": per_source,
                    "counts": {"proposed": sum(s["proposed"] for s in per_source), "verified": len(rules),
                               "rejected": len(all_rejected)}},
           "rules": rules, "rejected": all_rejected}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def main(argv):
    doc = extract()
    c = doc["meta"]["counts"]
    print(f"Prompt v{doc['meta']['prompt_version']} ({doc['meta']['prompt_sha256_12']})")
    print(f"{'source':58s} {'proposed':>8} {'verified':>8} {'rejected':>8}")
    for s in doc["meta"]["sources"]:
        print(f"{s['source_file']:58s} {s['proposed']:>8} {s['verified']:>8} {s['rejected']:>8}")
    print(f"{'TOTAL':58s} {c['proposed']:>8} {c['verified']:>8} {c['rejected']:>8}")
    print(f"\nSaved {rel(OUT)}")


if __name__ == "__main__":
    main(sys.argv)
