"""The graph schema: which kinds of nodes and edges exist, and what they must carry.

Nodes (attribute "type"):
  feature, register, field        from the register hjson          (step C)
  testpoint, test                 from the testplans / sim config  (steps D, E)
  sequence                        from the sim config              (step E)
  module, signal                  from the RTL                     (step F)
  rule                            requirement extracted by AI      (step I, not built yet)

Edges (attribute "type"; attribute "source" is "parsed" or "ai"):
  parsed (tools and files, reliable):
    has_field      register -> field
    planned_by     testpoint -> test
    runs_sequence  test -> sequence
    has_signal     module -> signal
    instantiates   module -> module
    connects       signal -> signal
    drives         signal -> signal
    maps_to        field | register -> signal
    explicit_link  feature -> testpoint        (only if a testplan names one; none do today)
  ai (suggestions with a confidence and quoted evidence, NOT trusted until checked; steps J-K):
    checked_by     rule -> testpoint
    realized_by    rule -> signal

Step G builds only parsed edges. The ai edge types are declared here so the trust model is
written down in one place before any AI step exists.
"""

NODE_TYPES = {
    # type: attributes every node of that type must have (besides id and type)
    "feature":   {"name", "kind", "source_file", "line"},
    "register":  {"name", "offset", "source_file"},
    "field":     {"name", "register", "msb", "lsb", "source_file"},
    "testpoint": {"name", "stage", "tests", "scope", "source_file"},
    "test":      {"name", "exists"},
    "sequence":  {"name", "exists"},
    "module":    {"name", "external"},
    "signal":    {"name", "module", "kind"},
    "rule":      {"name", "text", "quote", "source_file", "line"},
}

# edge type: (allowed source node types, allowed target node types, allowed values of "source")
EDGE_TYPES = {
    "has_field":     ({"register"}, {"field"}, {"parsed"}),
    "planned_by":    ({"testpoint"}, {"test"}, {"parsed"}),
    "runs_sequence": ({"test"}, {"sequence"}, {"parsed"}),
    "has_signal":    ({"module"}, {"signal"}, {"parsed"}),
    "instantiates":  ({"module"}, {"module"}, {"parsed"}),
    "connects":      ({"signal"}, {"signal"}, {"parsed"}),
    "drives":        ({"signal"}, {"signal"}, {"parsed"}),
    "maps_to":       ({"field", "register"}, {"signal"}, {"parsed"}),
    "explicit_link": ({"feature"}, {"testpoint"}, {"parsed"}),
    "checked_by":    ({"rule"}, {"testpoint"}, {"ai"}),
    "realized_by":   ({"rule"}, {"signal"}, {"ai"}),
}


def validate(nodes, edges):
    """Check nodes and edges against the schema. Returns a list of problems (empty = valid).

    nodes: dict id -> attribute dict.  edges: list of attribute dicts with "src" and "dst".
    """
    problems = []
    for nid, attrs in nodes.items():
        t = attrs.get("type")
        if t not in NODE_TYPES:
            problems.append(f"node {nid}: unknown type {t!r}")
            continue
        missing = NODE_TYPES[t] - set(attrs)
        if missing:
            problems.append(f"node {nid}: missing attributes {sorted(missing)}")
    for e in edges:
        t = e.get("type")
        if t not in EDGE_TYPES:
            problems.append(f"edge {e.get('src')} -> {e.get('dst')}: unknown type {t!r}")
            continue
        src_types, dst_types, sources = EDGE_TYPES[t]
        for end, allowed in (("src", src_types), ("dst", dst_types)):
            node = nodes.get(e[end])
            if node is None:
                problems.append(f"{t} edge: {end} {e[end]!r} is not a node (dangling edge)")
            elif node["type"] not in allowed:
                problems.append(f"{t} edge: {end} {e[end]!r} is a {node['type']}, expected {sorted(allowed)}")
        if e.get("source") not in sources:
            problems.append(f"{t} edge {e['src']} -> {e['dst']}: source {e.get('source')!r}, expected {sorted(sources)}")
    return problems
