"""URL-resolution + quote-presence verification for cited web sources (no API needed).

Fetches each cited URL once (cached on disk per run), turns HTML or PDF into plain
text, and checks the quoted span is on the page. Polite: one request per URL,
1 s pause between requests to the same site, generic user agent, no retries
around blocks, never bypasses logins or CAPTCHAs."""
import hashlib
import html
import io
import re
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

try:  # verify HTTPS with the operating system's certificate store (handles sites that omit intermediate certs)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

CACHE = Path(__file__).resolve().parent.parent / "data" / "url_cache"
UA = "Mozilla/5.0 (compatible; mhp-eval-harness/0.1)"
_last_hit = {}


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("–", "-").replace("—", "-").replace(" ", " ")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r" ([,.;:!?)\]])", r"\1", t).replace("( ", "(")  # HTML tags leave spaces before punctuation
    return t.strip().lower()


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return html.unescape(raw)


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)


def fetch_text(url: str, run_id: str):
    """Returns (text or None, error or None)."""
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    folder = CACHE / run_id
    hit = folder / f"{key}.txt"
    if hit.exists():
        body = hit.read_text(encoding="utf-8")
        return (None, body[6:]) if body.startswith("ERROR:") else (body, None)
    folder.mkdir(parents=True, exist_ok=True)
    host = urlparse(url).netloc
    wait = 1.0 - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(20_000_000)
            ctype = r.headers.get("Content-Type", "")
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            text = pdf_to_text(data)
        else:
            text = html_to_text(data.decode(r.headers.get_content_charset() or "utf-8", errors="replace"))
        hit.write_text(text, encoding="utf-8")
        return text, None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
        err = f"did not resolve ({type(e).__name__}: {str(e)[:80]})"
        hit.write_text("ERROR:" + err, encoding="utf-8")
        return None, err
    except Exception as e:  # unreadable PDF etc.
        err = f"could not read page ({type(e).__name__})"
        hit.write_text("ERROR:" + err, encoding="utf-8")
        return None, err


def check(url: str, quote: str, run_id: str):
    """(ok, reason) for one citation."""
    if not url:
        return False, "no URL"
    if not quote:
        return False, "no quoted span"
    from . import minweb
    if minweb.is_minweb(url):  # frozen grading corpus: check against the page file, never the internet
        text, err = minweb.page_text(url), None
        if text is None:
            return False, "address is not a page in the mini web"
    else:
        text, err = fetch_text(url, run_id)
    if err:
        return False, err
    if normalize(quote) in normalize(text):
        return True, "resolves; quote found"
    if len(text) < 2000 and CHALLENGE_RE.search(text):
        return False, "site served a bot check instead of the page (inconclusive)"
    return False, "resolves, but quoted span not found on page"


CHALLENGE_RE = re.compile(r"client challenge|enable javascript|are you a robot|captcha|checking your browser|"
                          r"access denied|verify you are human", re.I)
