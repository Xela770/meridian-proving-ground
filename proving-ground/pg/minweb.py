"""Scout's frozen mini web (shared/datasets/scout/minweb/pages): read-only lookup for grading.

Pages are data owned by Scout; Proving Ground only reads them to check quotes and to map a cited
address to its page id (A1, C2, J07 ...). Nothing here touches the internet."""
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

PAGES = Path(__file__).resolve().parent.parent.parent / "shared" / "datasets" / "scout" / "minweb" / "pages"


def is_minweb(url: str) -> bool:
    return ".minweb.test" in (urlsplit(url or "").hostname or "")


def _key(url: str) -> str:
    u = urlsplit(url or "")
    return f"{(u.hostname or '').lower()}{u.path.rstrip('/')}"


@lru_cache(maxsize=1)
def corpus() -> dict:
    """address key -> (page id, page text)."""
    out = {}
    for f in sorted(PAGES.glob("*.txt")):
        head, _, body = f.read_text(encoding="utf-8").partition("\n---\n")
        url = next((l[4:].strip() for l in head.splitlines() if l.startswith("url:")), "")
        out[_key(url)] = (f.stem.split("-")[0], body)
    return out


def page_id(url: str):
    hit = corpus().get(_key(url))
    return hit[0] if hit else None


def page_text(url: str):
    hit = corpus().get(_key(url))
    return hit[1] if hit else None
