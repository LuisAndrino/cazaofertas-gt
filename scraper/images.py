"""Fotos de producto en catálogos y feeds públicos."""
import html
import re
from urllib.parse import urljoin, urlsplit

PLACEHOLDER = re.compile(r'placeholder|loading[.-]|pixel\.gif|(?:^|[/_.-])(?:1x1|spacer|blank|transparent|no[-_]?image|lazyload)(?:[./_-]|$)', re.I)


def photo(base, value):
    if isinstance(value, dict):
        value = [value.get(k) for k in ("imageUrl", "src", "url", "contentUrl", "link", "thumbnail")]
    if isinstance(value, list):
        return next((url for v in value if (url := photo(base, v))), None)
    if not isinstance(value, str):
        return None
    value = html.unescape(value).strip()
    if value.lower() in ("", "null", "undefined", "none") or value.startswith(("#", "?", "data:")) or PLACEHOLDER.search(value):
        return None
    try:
        p = urlsplit(urljoin(base, value))
        if p.scheme in ("https", "http") and p.hostname and " " not in p.netloc and p.path.strip("/"):
            return p._replace(scheme="https").geturl().replace(" ", "%20")
    except ValueError:
        pass
    return None


def card_photo(base, block, marker=""):
    for tag in re.findall(r"<img\b[^>]*>", block, re.I):
        if marker not in tag:
            continue
        attrs = {k.lower(): v for k, _, v in re.findall(r"""\s([\w-]+)\s*=\s*(["'])(.*?)\2""", tag, re.S)}
        if attrs.get("width") == attrs.get("height") == "1":
            continue
        for key in ("data-src", "data-lazy-src", "data-original", "src", "data-srcset", "srcset"):
            src = attrs.get(key, "")
            if key.endswith("set"):
                src = [part.split()[0] for part in src.split(",") if part.strip() and not src.startswith("data:")]
            if url := photo(base, src):
                return url
    return None
