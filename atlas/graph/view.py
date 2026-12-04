"""Step S: an interactive HTML view of rules -> testpoints -> tests and rules -> RTL signals (pyvis / vis-network).

Open results/rv_timer/graph.html in a browser. Pick a rule in the menu (or click it, or open graph.html#R21): its path is
highlighted and the side panel shows the rule quote and source, each AI link with its confidence and the evidence checker's
label, your gap verdict, and the formal result. Everything shown is read from the saved result files.

Colors: rule green = a gap you sent to formal that is now proven; grey = a gap you called a false alarm; blue = linked, no gap;
orange outline = flagged but no verdict row. Edges: solid green = evidenced, dashed grey = evidence checker could not decide,
thin = signal link. The AI links are suggestions (source "ai"), shown dashed outline on the link rows in the panel.

Run it:  python -m atlas.graph.view      (writes results/rv_timer/graph.html)
"""
import csv
import html
import json
from collections import defaultdict

from pyvis.network import Network

from atlas.formal.props import load_properties
from atlas.ingest.common import REPO_ROOT

R = REPO_ROOT / "results" / "rv_timer"
OUT = R / "graph.html"
J = lambda p: json.loads((R / p).read_text())
COLORS = {"proven": "#2e9e5b", "false_alarm": "#9aa0a6", "plain": "#4a7fd4", "other": "#e08a1e", "testpoint": "#f2b134", "test": "#c9d3e6", "signal": "#8e5bd6"}


def place(ids, key, gap):
    """{id: y}: order ids by `key` (average height of what they connect to) and space them at least `gap` apart."""
    y, last = {}, None
    for i in sorted(ids, key=lambda k: (key[k], k)):
        y[i] = key[i] if last is None else max(key[i], last + gap)
        last = y[i]
    return y


def layout(rules, links, nodes, tps, sigs, tests):
    ry = {r["id"]: i * 34 for i, r in enumerate(rules)}
    def bary(targets, side):
        acc = defaultdict(list)
        for l in links:
            if l["type"] == side and l["target"] in targets:
                acc[l["target"]].append(ry[l["rule_id"]])
        return {t: sum(v) / len(v) for t, v in acc.items()}
    tpk, sgk = bary(tps, "checked_by"), bary(sigs, "realized_by")
    tpy, sgy = place(tpk, tpk, 40), place(sgk, sgk, 28)
    tk = defaultdict(list)
    for tp in tps:
        for t in nodes[tp].get("tests", []):
            tk[f"test:{t}"].append(tpy[tp])
    tek = {k: sum(v) / len(v) for k, v in tk.items() if k[5:] in tests}
    return ry, tpy, sgy, place(tek, tek, 30)


def build():
    graph, rules, links, ev = J("graph.json"), J("rules.json")["rules"], J("links.json")["links"], J("evidence.json")["links"]
    gaps = {g["gap_id"]: g for g in J("gaps.json")["gaps"]}
    review = {r["gap_id"]: r for r in csv.DictReader((REPO_ROOT / "eval/gap_review.csv").open())}
    proofs = {o["gap_id"]: o for o in J("proofs/proofs.json")["results"]}
    props = {p["gap_id"]: p for p in load_properties()}
    nodes = {n["id"]: n for n in graph["nodes"]}
    evid = {(e["rule_id"], e["testpoint"]): e for e in ev}

    rule_gaps = defaultdict(list)
    for gid, g in gaps.items():
        rule_gaps[g["rule_id"]].append(gid)
    rule_links = defaultdict(lambda: {"checked_by": [], "realized_by": []})
    for l in links:
        rule_links[l["rule_id"]][l["type"]].append(l)

    tps = {l["target"] for l in links if l["type"] == "checked_by"}
    sigs = {l["target"] for l in links if l["type"] == "realized_by"}
    tests = {t for tp in tps for t in nodes[tp].get("tests", []) if f"test:{t}" in nodes}
    for x in props.values():                                   # properties from X01 etc. may belong to non-gap rules
        pass

    ry, tpy, sgy, tey = layout(rules, links, nodes, tps, sigs, tests)
    net = Network(height="100vh", width="100%", cdn_resources="in_line", directed=True, bgcolor="#ffffff")
    detail = {}
    for r in rules:
        rid = r["id"]
        status, shape_border = "plain", None
        gs = rule_gaps.get(rid, [])
        if gs:
            vs = [review[g]["verdict"] for g in gs if g in review]
            if "unsure" in vs and all(proofs.get(g, {}).get("verdict") == "proven" for g in gs if review.get(g, {}).get("verdict") == "unsure"):
                status = "proven"
            elif vs and all(v == "false_alarm" for v in vs):
                status = "false_alarm"
            else:
                status = "other"
        # shape "circle" draws the label inside the node; "dot" draws it below, which lands on the next rule's circle (rows are 34 apart)
        net.add_node(rid, label=rid, title=html.escape(r["text"]), color=COLORS[status], shape="circle", margin=5,
                     x=0, y=ry[rid], physics=False, font={"size": 13, "color": "#111111"})
        rl = rule_links[rid]
        d = {"type": "rule", "title": f"{rid}: {r['text']}", "kind": r["kind"],
             "quote": f"\"{' '.join(r['quote'].split())}\" ({r['source_file'].split('/')[-1]}:{r['line']})", "links": [], "signals": [], "gaps": [], "proofs": []}
        for l in sorted(rl["checked_by"], key=lambda x: x["target"]):
            e = evid.get((rid, l["target"].split(":", 1)[1]), {})
            d["links"].append({"target": l["target"].split(":", 1)[1], "confidence": l["confidence"], "label": e.get("label", "?"),
                               "detail": e.get("strength") or e.get("reason", ""), "why": l["why"], "evidence": f"{l['evidence_file'].split('/')[-1]}:{l['evidence_line']}"})
        for l in sorted(rl["realized_by"], key=lambda x: x["target"]):
            d["signals"].append({"target": l["target"].split(":", 1)[1], "confidence": l["confidence"], "evidence": f"{l['evidence_file'].split('/')[-1]}:{l['evidence_line']}"})
        for g in gs:
            rv = review.get(g, {})
            d["gaps"].append({"id": g, "kind": gaps[g]["gap_kind"], "verdict": rv.get("verdict", ""), "reason": rv.get("reason", "")})
            if g in proofs:
                pr, p = proofs[g], props[g]
                d["proofs"].append({"id": g, "verdict": pr["verdict"], "text": f"when {p['guard']} then {p['check']}", "target": p["target"], "source": p["source"]})
        detail[rid] = d
    for tp in sorted(tps):
        n = nodes[tp]
        net.add_node(tp, label=n["name"], color=COLORS["testpoint"], shape="diamond", size=16, x=420, y=tpy[tp], physics=False, title=html.escape(n.get("desc", "")[:300]))
        detail[tp] = {"type": "testpoint", "title": f"testpoint {n['name']}", "text": n.get("desc", ""), "tests": n.get("tests", []),
                      "source": f"{n['source_file'].split('/')[-1]}:{n['line']}", "stage": n.get("stage")}
    for s in sorted(sigs):
        n = nodes.get(s, {})
        net.add_node(s, label=s.split(":", 1)[1].replace("rv_timer.", "").replace("reg2hw.", "r2h.").replace("hw2reg.", "h2r."), color=COLORS["signal"],
                     shape="ellipse", size=12, x=-420, y=sgy[s], physics=False, font={"size": 11})
        detail[s] = {"type": "signal", "title": f"signal {s.split(':', 1)[1]}", "text": f"module {n.get('module')}, kind {n.get('kind')}, defined at line {n.get('line')}"}
    for t in sorted(tests):
        n = nodes[f"test:{t}"]
        net.add_node(f"test:{t}", label=t, color=COLORS["test"], shape="box", x=800, y=tey[f"test:{t}"], physics=False, font={"size": 11})
        detail[f"test:{t}"] = {"type": "test", "title": f"test {t}", "text": f"planned: {n.get('planned')}, defined in sim config: {n.get('exists')}"}

    for l in links:
        rid = l["rule_id"]
        if l["type"] == "checked_by":
            e = evid.get((rid, l["target"].split(":", 1)[1]), {})
            lab = e.get("label")
            net.add_edge(rid, l["target"], color="#2e9e5b" if lab == "evidenced" else "#9aa0a6", dashes=lab != "evidenced", width=2,
                         title=f"checked_by (AI, confidence {l['confidence']}); evidence: {lab}")
        else:
            net.add_edge(rid, l["target"], color="#c6b3ec", width=1, title=f"realized_by (AI, confidence {l['confidence']})")
    for e in graph["edges"]:
        if e["type"] == "planned_by" and e["src"] in tps and e["dst"] in nodes and e["dst"] in {f"test:{t}" for t in tests}:
            net.add_edge(e["src"], e["dst"], color="#b8c2d6", width=1, title="planned_by")

    net.set_options(json.dumps({"physics": {"enabled": False}, "interaction": {"hover": True, "tooltipDelay": 120},
                                "edges": {"arrows": {"to": {"enabled": True, "scaleFactor": 0.5}}, "smooth": {"type": "curvedCW", "roundness": 0.15}}}))
    net.write_html(str(OUT))
    page = OUT.read_text()
    inject = (PANEL_HTML + "<script>const DETAIL = " + json.dumps(detail) + ";const RULE_IDS = " + json.dumps([r["id"] for r in rules]) + ";" + PANEL_JS + "</script></body>")
    OUT.write_text(page.replace("</body>", inject, 1))
    return detail


PANEL_HTML = """
<style>
 body{margin:0;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif}
 #wrap{position:relative} .card{border:0 !important;margin:0 !important} #mynetwork{height:100vh !important;width:calc(100% - 400px) !important;border:0 !important}
 #panel{position:fixed;top:0;right:0;width:400px;height:100vh;overflow:auto;background:#fafafa;border-left:1px solid #ddd;padding:12px 14px;box-sizing:border-box;font-size:13px;line-height:1.4}
 #panel h3{margin:6px 0 4px;font-size:14px} #panel .q{background:#fff;border-left:3px solid #4a7fd4;padding:6px 8px;margin:6px 0}
 #panel table{border-collapse:collapse;width:100%;margin:4px 0} #panel td,#panel th{border-bottom:1px solid #e3e3e3;padding:3px 4px;text-align:left;vertical-align:top}
 .tag{display:inline-block;padding:0 6px;border-radius:8px;font-size:11px;color:#fff} .evidenced{background:#2e9e5b}.unchecked{background:#8a8f95}.unevidenced{background:#c0392b}
 .proven{background:#2e9e5b}.false_alarm{background:#8a8f95}.unsure{background:#e08a1e}.real{background:#c0392b}
 #bar{position:fixed;top:8px;left:8px;background:#ffffffee;border:1px solid #ddd;border-radius:6px;padding:6px 8px;font-size:12px;z-index:5}
 #bar select{font-size:12px;max-width:260px}
</style>
<div id="bar"><b>Atlas: rv_timer</b> &nbsp; Rule: <select id="pick"></select>
 <div style="margin-top:4px"><span style="color:#2e9e5b">&#9679;</span> gap proven &nbsp;<span style="color:#9aa0a6">&#9679;</span> false alarm &nbsp;<span style="color:#4a7fd4">&#9679;</span> linked, no gap
 &nbsp;<span style="color:#f2b134">&#9670;</span> testpoint &nbsp;<span style="color:#8e5bd6">&#11044;</span> signal &nbsp;<span style="color:#9aa0a6">&#9633;</span> test</div>
 <div style="color:#666">Links are AI suggestions. Green edge = evidence checker found the registers in the test code; dashed = could not decide.</div></div>
<div id="panel"><i>Pick a rule (menu, or click a rule) to see its path.</i></div>
"""

PANEL_JS = r"""
const esc = s => String(s==null?'':s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const tag = (cls, txt) => '<span class="tag '+cls+'">'+esc(txt||cls)+'</span>';
const pick = document.getElementById('pick');
pick.innerHTML = '<option value="">(choose a rule)</option>' + RULE_IDS.map(r => '<option value="'+r+'">'+r+': '+esc(DETAIL[r].title.slice(r.length+2, r.length+62))+'</option>').join('');
const atlasNodes = nodes.get().map(n => n.id), atlasEdges = edges.get().map(e => ({id:e.id, from:e.from, to:e.to}));
function reset(){ nodes.update(atlasNodes.map(id => ({id, opacity:1}))); edges.update(atlasEdges.map(e => ({id:e.id, hidden:false}))); }
function focusNode(id){
  const keep = new Set([id]);
  if (DETAIL[id] && DETAIL[id].type === 'rule') {
    atlasEdges.forEach(e => { if (e.from === id) { keep.add(e.to); } });
    atlasEdges.forEach(e => { if (keep.has(e.from) && DETAIL[e.from] && DETAIL[e.from].type === 'testpoint') keep.add(e.to); });
  } else {
    atlasEdges.forEach(e => { if (e.from === id || e.to === id) { keep.add(e.from); keep.add(e.to); } });
  }
  nodes.update(atlasNodes.map(n => ({id:n, opacity: keep.has(n) ? 1 : 0.1})));
  edges.update(atlasEdges.map(e => ({id:e.id, hidden: !(keep.has(e.from) && keep.has(e.to))})));
}
function show(id){
  const d = DETAIL[id]; if (!d) return;
  let h = '<h3>'+esc(d.title)+'</h3>';
  if (d.type === 'rule') {
    h += '<div>kind: '+esc(d.kind)+'</div><div class="q">'+esc(d.quote)+'</div>';
    h += '<h3>Tested by (AI links)</h3>';
    h += d.links.length ? '<table><tr><th>testpoint</th><th>conf.</th><th>evidence checker</th></tr>' + d.links.map(l =>
      '<tr><td>'+esc(l.target)+'<br><small>'+esc(l.why)+'<br>quote at '+esc(l.evidence)+'</small></td><td>'+l.confidence+'</td><td>'+tag(l.label)+'<br><small>'+esc(l.detail)+'</small></td></tr>').join('') + '</table>'
      : '<div><b>No testpoint was linked.</b></div>';
    h += '<h3>Implemented by (AI links)</h3>';
    h += d.signals.length ? '<table>' + d.signals.map(s => '<tr><td>'+esc(s.target)+'<br><small>quote at '+esc(s.evidence)+'</small></td><td>'+s.confidence+'</td></tr>').join('') + '</table>' : '<div>No signal linked.</div>';
    if (d.gaps.length) h += '<h3>Gaps</h3><table>' + d.gaps.map(g => '<tr><td>'+esc(g.id)+'<br><small>'+esc(g.kind)+'</small></td><td>'+tag(g.verdict)+'<br><small>'+esc(g.reason)+'</small></td></tr>').join('') + '</table>';
    if (d.proofs.length) h += '<h3>Formal result</h3><table>' + d.proofs.map(p => '<tr><td>'+esc(p.id)+' on '+esc(p.target)+(p.source!=='ai'?' <small>(hand-changed)</small>':'')+'<br><small>'+esc(p.text)+'</small></td><td>'+tag(p.verdict)+'</td></tr>').join('') + '</table>';
  } else if (d.type === 'testpoint') {
    h += '<div>'+esc(d.text)+'</div><div>stage: '+esc(d.stage)+'<br>source: '+esc(d.source)+'<br>tests: '+esc((d.tests||[]).join(', '))+'</div>';
  } else { h += '<div>'+esc(d.text)+'</div>'; }
  document.getElementById('panel').innerHTML = h;
}
function select(id){ reset(); if (!id) { document.getElementById('panel').innerHTML = '<i>Pick a rule.</i>'; return; } focusNode(id); show(id); network.selectNodes([id]); network.focus(id, {scale:0.7, animation:false}); }
pick.onchange = () => { select(pick.value); history.replaceState(null, '', pick.value ? '#'+pick.value : location.pathname); };
network.on('click', p => { if (p.nodes.length) { const id = p.nodes[0]; reset(); focusNode(id); show(id); if (DETAIL[id].type==='rule') pick.value = id; } else { reset(); } });
if (location.hash && DETAIL[location.hash.slice(1)]) { pick.value = location.hash.slice(1); setTimeout(() => select(pick.value), 400); }
"""

if __name__ == "__main__":
    d = build()
    print(f"Wrote {OUT.relative_to(REPO_ROOT)} ({OUT.stat().st_size // 1024} KB): "
          f"{sum(v['type'] == 'rule' for v in d.values())} rules, {sum(v['type'] == 'testpoint' for v in d.values())} testpoints, "
          f"{sum(v['type'] == 'test' for v in d.values())} tests, {sum(v['type'] == 'signal' for v in d.values())} signals")
