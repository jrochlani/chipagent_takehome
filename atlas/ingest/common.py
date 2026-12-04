"""Small helpers shared by the ingest parsers."""
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENTITAN = REPO_ROOT / "opentitan"
IP_DIR = OPENTITAN / "hw" / "ip" / "rv_timer"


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
