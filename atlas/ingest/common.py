"""Small helpers shared by the ingest parsers."""
import posixpath
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENTITAN = REPO_ROOT / "opentitan"
IP_DIR = OPENTITAN / "hw" / "ip" / "rv_timer"


def portable(text):
    """Make text free of machine-specific paths, so saved results are identical wherever the repo lives.

    Used on every log or script copied into results/ (solver logs, .sby files). Rewrites:
      * the repo folder (and a symlinked opentitan/ target) to repo-relative paths;
      * paths that climb out of a temp folder with `../../..` and back down into the repo (SymbiYosys writes these);
      * system temp folders (macOS /var/folders/..., /tmp/...) to `<tmp>`;
      * `a/c` to `a/c` where that is what the path means.
    """
    root = str(REPO_ROOT)
    rel_root = re.escape(root.lstrip("/"))
    for tmp in (r"(?:/private)?/var/folders/[^/\s]+/[^/\s]+/T/[^/\s]+", r"(?:/private)?/tmp/[^/\s]+"):
        text = re.sub(tmp + r"/(?:[^/\s]+/)*?(?:\.\./)+" + rel_root + "/", "", text)   # temp dir -> back up -> repo file
        text = re.sub(tmp, "<tmp>", text)
    text = re.sub(r"(?:\.\./)+" + rel_root + "/", "", text)
    for base, name in ((root, ""), (str(OPENTITAN.resolve()), "opentitan")):
        for pre in (base, "/private" + base):
            text = text.replace(pre + "/", name + "/" if name else "").replace(pre, name or ".")
    return re.sub(r"[\w./<>-]*/\.\./[\w./<>-]*", lambda m: posixpath.normpath(m.group(0)) if "<tmp>" not in m.group(0) else m.group(0), text)


def rel(path):
    """Path as shown in graph nodes: relative to our repo root when possible.

    `opentitan/` may be a symlink to a checkout elsewhere (resolve() then leaves the repo), so a path inside the real
    OpenTitan folder is still written as `opentitan/...`. That keeps every result file identical on any machine.
    """
    path = Path(path).resolve()
    if path.is_relative_to(REPO_ROOT):
        return str(path.relative_to(REPO_ROOT))
    ot = OPENTITAN.resolve()
    if path.is_relative_to(ot):
        return str(Path("opentitan") / path.relative_to(ot))
    return str(path)


def find_line(lines, name, start=0):
    """1-based line number of the first `name: "<name>"` at or after index `start`.

    The hjson library does not report line numbers, so we search the text.
    Returns None if not found (we never guess).
    """
    pattern = re.compile(r'\bname:\s*"?' + re.escape(name) + r'"?(?=[\s,}]|$)')
    for i in range(start, len(lines)):
        if pattern.search(lines[i]):
            return i + 1
    return None


def clean(text):
    """Collapse the multi-line descriptions hjson gives us into one line."""
    return " ".join(str(text).split())
