#!/usr/bin/env python3
"""Scraper de ofertas de tiendas de EE.UU. (via agregadores de ofertas publicos).

Fuentes que pasaron prueba en vivo (12-dic-2026): Slickdeals RSS (busquedas por palabra
clave + frontpage/popular), DealNews RSS (categorias), TechBargains RSS, CamelCamelCamel
(top drops Amazon) y Ben's Bargains RSS. Las tiendas directas (Newegg, Best Buy, Amazon,
B&H, Adorama, Micro Center, Walmart, PCPartPicker) bloquean HTTP simple; no se intentan aqui.

Salidas: precios_us.db (SQLite con historial) y ofertas_us.csv (items vistos en esta corrida).
"""
import csv, hashlib, html, json, os, re, sqlite3, sys, time
from datetime import datetime
from urllib.parse import quote_plus
import requests
from email.utils import parsedate_to_datetime
from datetime import timezone, timedelta
MAX_DIAS = 21  # ignorar ofertas publicadas hace mas de N dias (busquedas de Slickdeals devuelven hilos viejos)

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "precios_us.db")
CSV = os.path.join(BASE, "ofertas_us.csv")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 (personal-deal-tracker)"
DELAY = 2.0  # segundos entre requests al mismo sitio

SLICK_QUERIES = ["refurbished", "open box", "renewed", "ebay refurbished",
    "ddr5", "ddr4 ram", "ddr5 memory kit", "32gb ddr5", "rtx 50", "radeon rx", "ryzen", "intel core ultra", "motherboard",
    "iphone", "galaxy s", "tablet", "monitor", "wifi router", "microSD", "soundbar", "nvme ssd", "power supply", "laptop", "macbook", "mac mini", "ps5", "xbox series", "nintendo switch",
    "steam deck", "rog ally", "legion go", "galaxy buds", "airpods", "sony wf-1000", "sony wh-1000",
    "bose", "freebuds", "moto buds", "sennheiser", "beats", "galaxy watch", "apple watch", "garmin",
    "amazfit", "smart band", "fitbit", "mechanical keyboard", "gaming mouse"]
SLICK_FEEDS = {"slickdeals-frontpage": "https://slickdeals.net/newsearch.php?mode=frontpage&searcharea=deals&searchin=first&rss=1",
               "slickdeals-popular": "https://slickdeals.net/newsearch.php?mode=popdeals&searcharea=deals&searchin=first&rss=1"}
DEALNEWS_FEEDS = ["https://www.dealnews.com/c39/Computers/?rss=1", "https://www.dealnews.com/c142/Electronics/?rss=1",
                  "https://www.dealnews.com/?rss=1"]
TECHBARGAINS_FEED = "https://www.techbargains.com/rss.xml"
CAMEL_FEEDS = ["https://camelcamelcamel.com/top_drops/feed?bn=electronics", "https://camelcamelcamel.com/top_drops/feed?bn=pc",
               "https://camelcamelcamel.com/top_drops/feed"]
BENS_FEEDS = ["https://bensbargains.com/rss/", "https://bensbargains.com/categories/computers/rss/"]

# ---------------- clasificador ----------------
if __package__:
    from .gt_cats import categorize
    from .images import card_photo, photo
else:
    from gt_cats import categorize
    from images import card_photo, photo


def clasificar(titulo, precio):
    if (precio or 0) < 5:
        return None, "precio"
    cat = categorize(titulo)
    return cat, "" if cat else "fuera de categoría"


SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                        "Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8"})
_last = {}

def get(url):
    host = url.split("/")[2]
    wait = DELAY - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.time()
    r = SESSION.get(url, timeout=15)
    return r.status_code, r.text


def tag(it, name):
    m = re.search(r"<%s\b[^>]*>(.*?)</%s>" % (re.escape(name), re.escape(name)), it, re.S)
    if not m:
        return ""
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[|\]\]>$", "", v).strip()
    return html.unescape(v)

def rss_image(it):
    base = tag(it, "link")
    for element in re.findall(r"<(?:enclosure|media:content|media:thumbnail)\b[^>]*>", it, re.I):
        if re.search(r"""(?:medium|type)=["'](?:audio|video)""", element, re.I):
            continue
        m = re.search(r"""\burl\s*=\s*["']([^"']+)""", element, re.I)
        if m and (url := photo(base, m.group(1))):
            return url
    return card_photo(base, tag(it, "description") + tag(it, "content:encoded"))


def viejo(it):
    p = tag(it, "pubDate")
    if not p:
        return False
    try:
        return datetime.now(timezone.utc) - parsedate_to_datetime(p) > timedelta(days=MAX_DIAS)
    except Exception:
        return False

def items(xml):
    return [i for i in re.findall(r"<item\b.*?</item>", xml, re.S) if not viejo(i)]

def clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

PRICE = r"\$\s?([\d,]+(?:\.\d{1,2})?)"
def precio_titulo(t):
    ps = re.findall(PRICE, t)
    # ignorar montos de credito/descuento tipo "$400 credit", "$50 off", "w/ $25"
    vals = []
    for m in re.finditer(PRICE, t):
        after = t[m.end():m.end() + 12].lower(); before = t[max(0, m.start() - 6):m.start()].lower()
        if re.match(r"\s*(off|credit|gift|back|rebate|reward|savings)", after) or re.search(r"w/\s*$|save\s*$|up to\s*$|over\s*$", before):
            continue
        vals.append(float(m.group(1).replace(",", "")))
    return vals[-1] if vals else None

def precio_ref(texto, precio):
    t = texto
    for p in [r"(?:list(?: price)?|reg(?:ular(?:ly)?)?\.?(?: price)?|original(?:ly)?(?: price)?|was|msrp|retail)\s*(?:of|is|:)?\s*" + PRICE,
              r"off the " + PRICE, r"down from (?:its |the )?(?:original |list |regular )?" + PRICE,
              r"(?:from|vs\.?) " + PRICE + r" (?:list|regular|original)"]:
        m = re.search(p, t, re.I)
        if m:
            v = float(m.group(1).replace(",", ""))
            if precio and v > precio:
                return v
    m = re.search(PRICE + r" off\b", t, re.I)
    if m and precio:
        off = float(m.group(1).replace(",", ""))
        if 0 < off < precio * 4:
            return round(precio + off, 2)
    return None

DOMAINS = {"amazon.com": "Amazon", "bestbuy.com": "Best Buy", "newegg.com": "Newegg", "walmart.com": "Walmart",
           "bhphotovideo.com": "B&H", "adorama.com": "Adorama", "microcenter.com": "Micro Center", "target.com": "Target",
           "costco.com": "Costco", "ebay.com": "eBay", "woot.com": "Woot", "samsung.com": "Samsung", "apple.com": "Apple",
           "dell.com": "Dell", "hp.com": "HP", "lenovo.com": "Lenovo", "gamestop.com": "GameStop", "antonline.com": "Antonline"}

def tienda_slick(desc, titulo):
    m = re.search(r"\[([\w.-]+\.(?:com|net|org|us|co))\]", desc)
    if m:
        d = m.group(1).lower().replace("www.", "")
        return DOMAINS.get(d, d)
    m = re.search(r"(?:\bat|@)\s+([A-Z][\w&.' -]{1,25})\s*$", titulo)
    return m.group(1).strip() if m else ""

# ---------------- fuentes ----------------
def src_slickdeals():
    out = []
    feeds = dict(SLICK_FEEDS)
    for q in SLICK_QUERIES:
        feeds["slickdeals:" + q] = ("https://slickdeals.net/newsearch.php?q=%s&searcharea=deals&searchin=first&rss=1&forumchoice%%5B%%5D=9"
                                     % quote_plus(q))
    ok = 0; err = []
    for name, url in feeds.items():
        try:
            st, x = get(url)
        except Exception as e:
            err.append("%s: %s" % (name, type(e).__name__))
            if not ok and len(err) >= 3:
                break
            continue
        if st in (403, 429):
            err.append(f"{name}: HTTP {st}")
            break
        if st != 200:
            err.append("%s: HTTP %s" % (name, st)); continue
        ok += 1
        for it in items(x):
            t = tag(it, "title"); d = clean(tag(it, "description"))
            p = precio_titulo(t)
            out.append(dict(image=rss_image(it), fuente="slickdeals", tienda=tienda_slick(d, t), titulo=t, precio=p,
                            ref=precio_ref(d, p), url=tag(it, "link").split("?utm_")[0]))
    return out, ok, len(feeds), err

def src_dealnews():
    out = []; ok = 0; err = []
    for url in DEALNEWS_FEEDS:
        try:
            st, x = get(url)
        except Exception as e:
            err.append("%s: %s" % (url, type(e).__name__)); continue
        if st != 200:
            err.append("%s: HTTP %s" % (url, st)); continue
        ok += 1
        for it in items(x):
            t = tag(it, "title"); d = clean(tag(it, "description"))
            pr = tag(it, "dealnews:price")
            try:
                p = float(pr) if pr else precio_titulo(t)
            except ValueError:
                p = precio_titulo(t)
            out.append(dict(image=rss_image(it), fuente="dealnews", tienda=tag(it, "dealnews:retailer"), titulo=re.sub(r"\s+for \$.*$", "", t) + (" ($%s)" % pr if pr else ""),
                            precio=p, ref=precio_ref(d, p), url=tag(it, "link").split("?iref=")[0]))
    return out, ok, len(DEALNEWS_FEEDS), err

def src_techbargains():
    try:
        st, x = get(TECHBARGAINS_FEED)
    except Exception as e:
        return [], 0, 1, ["techbargains: %s" % type(e).__name__]
    if st != 200:
        return [], 0, 1, ["techbargains: HTTP %s" % st]
    out = []
    for it in items(x):
        t = tag(it, "title"); p = precio_titulo(t)
        out.append(dict(image=rss_image(it), fuente="techbargains", tienda=tag(it, "vendorname"), titulo=t, precio=p, ref=None, url=tag(it, "link")))
    return out, 1, 1, []

def src_camel():
    out = []; ok = 0; err = []
    for url in CAMEL_FEEDS:
        try:
            st, x = get(url)
        except Exception as e:
            err.append("%s: %s" % (url, type(e).__name__)); continue
        if st != 200:
            err.append("%s: HTTP %s" % (url, st)); continue
        ok += 1
        for it in items(x):
            t = tag(it, "title")
            m = re.search(r"^(.*) - down ([\d.]+)% \(\$[\d,.]+\) to \$([\d,.]+) from \$([\d,.]+)\s*$", t)
            if not m:
                continue
            out.append(dict(image=rss_image(it), fuente="camelcamelcamel", tienda="Amazon", titulo=m.group(1), precio=float(m.group(3).replace(",", "")),
                            ref=float(m.group(4).replace(",", "")), url=tag(it, "link")))
    return out, ok, len(CAMEL_FEEDS), err

def src_bens():
    out = []; ok = 0; err = []
    for url in BENS_FEEDS:
        try:
            st, x = get(url)
        except Exception as e:
            err.append("%s: %s" % (url, type(e).__name__)); continue
        if st != 200:
            err.append("%s: HTTP %s" % (url, st)); continue
        ok += 1
        for it in items(x):
            t = re.sub(r"\s+", " ", tag(it, "title")); d = clean(tag(it, "description"))
            m = re.search(r"\$([\d,.]+)\s+at\s+(.+)$", t)
            p = float(m.group(1).replace(",", "").rstrip(".")) if m else precio_titulo(t)
            out.append(dict(image=rss_image(it), fuente="bensbargains", tienda=m.group(2).strip() if m else "", titulo=t, precio=p,
                            ref=precio_ref(d, p), url=tag(it, "link").split("#")[0]))
    return out, ok, len(BENS_FEEDS), err

EDITORIAL_FEEDS = {
    "Tom's Guide": "https://www.tomsguide.com/feeds/tag/deals",
    "9to5Google": "https://9to5google.com/feed/",
    "9to5Toys": "https://9to5toys.com/feed/",
    "TechRadar": "https://www.techradar.com/feeds/tag/deals",
    "Tom's Hardware": "https://www.tomshardware.com/feeds/tag/deals",
    "Android Authority": "https://www.androidauthority.com/deals/feed/",
}


def editorial(name, url):
    status, xml = get(url)
    if status != 200 or "<item" not in xml:
        return [], 0, 1, [f"HTTP {status}, sin RSS"]
    out = []
    for it in items(xml):
        title = clean(tag(it, "title"))
        # En estos titulares también se anuncian ahorros, cuotas y recopilaciones.
        match = re.search(r"\b(?:for|at|drops? to|down to|now|is|costs|just|only)\s+" + PRICE, title, re.I)
        if not match or re.search(r"^\s*(?:off|less|cheaper|savings|discount|/|a month|per month)", title[match.end():], re.I):
            continue
        if re.search(r"days of deals|up to |£|€|AU\$|CA\$|\band more\b", title, re.I):
            continue
        price = float(match.group(1).replace(",", ""))
        if not clasificar(title, price)[0]:
            continue
        # Solo asociar un comercio si el titular lo identifica como vendedor.
        store = next((v for v in DOMAINS.values() if re.search(
            r"\b(?:at|from|via) " + re.escape(v) + r"\b", title, re.I)), name)
        ref = precio_ref(title, price)
        saving = re.search(r"\bsave " + PRICE, title, re.I)
        if not ref and saving:
            ref = round(price + float(saving.group(1).replace(",", "")), 2)
        out.append(dict(fuente=name, titulo=title, precio=price, ref=ref,
                        tienda=store, url=tag(it, "link"), image=rss_image(it)))
    return out, 1, 1, []


def src_ebay():
    from bs4 import BeautifulSoup

    try:
        status, page = get("https://www.ebay.com/deals/tech")
    except requests.RequestException as exc:
        return [], 0, 1, [str(exc)]
    if status != 200:
        return [], 0, 1, [f"HTTP {status}"]

    def dollars(node):
        match = node and re.fullmatch(r"(?:US\s*)?" + PRICE, node.get_text(strip=True))
        return float(match[1].replace(",", "")) if match else None

    out = []
    for tile in BeautifulSoup(page, "html.parser").select(".dne-itemtile"):
        currency = tile.select_one('[itemprop="priceCurrency"]')
        if currency and currency.get("content") != "USD":
            continue
        link = tile.select_one('a[href^="https://www.ebay.com/itm/"]')
        name = tile.select_one(".dne-itemtile-title")
        price = dollars(tile.select_one('[itemprop="price"]'))
        if not link or not name or not price:
            continue
        title = name.get_text(" ", strip=True)
        badge = tile.select_one(".dne-itemtile-badge")
        if badge and re.search(r"refurb|open[ -]?box|renewed|\bused\b", badge.get_text(), re.I):
            title += " · " + badge.get_text(" ", strip=True)
        ref = dollars(tile.select_one(".itemtile-price-strikethrough"))
        img = tile.select_one("img")
        out.append(dict(fuente="ebay", tienda="eBay", titulo=title, precio=price,
                        ref=ref if ref and ref > price else None, url=link["href"].split("?")[0],
                        image=(img.get("data-src") or img.get("src")) if img else None))
    if not out:
        return [], 0, 1, ["Sin productos legibles en USD"]
    return out, 1, 1, []


SOURCES = [("eBay Tech Deals", src_ebay), ("slickdeals", src_slickdeals), ("dealnews", src_dealnews), ("techbargains", src_techbargains),
           ("camelcamelcamel", src_camel), ("bensbargains", src_bens)]

SOURCES.extend((name, lambda n=name, u=url: editorial(n, u)) for name, url in EDITORIAL_FEEDS.items())

# ---------------- base de datos ----------------
def db_init(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS productos(id TEXT PRIMARY KEY, fuente TEXT, tienda TEXT, categoria TEXT, titulo TEXT,
        url TEXT, precio_usd REAL, precio_ref_usd REAL, descuento_pct REAL, primera_vez TEXT, actualizado TEXT);
    CREATE TABLE IF NOT EXISTS historial(id TEXT, precio_usd REAL, fecha TEXT);
    CREATE INDEX IF NOT EXISTS ix_hist ON historial(id, fecha);
    CREATE TABLE IF NOT EXISTS corridas(inicio TEXT, fin TEXT, resumen TEXT);
    """)

def main():
    inicio = datetime.now().isoformat(timespec="seconds")
    con = sqlite3.connect(DB); db_init(con)
    resumen = {}; vistos = {}
    for name, fn in SOURCES:
        try:
            raw, ok, total, err = fn()
        except Exception as e:
            resumen[name] = {"estado": "ERROR %s: %s" % (type(e).__name__, e)}; continue
        motivos = {}; n = 0
        for r in raw:
            if not r["titulo"] or not r["url"] or not r["precio"] or r["precio"] <= 0:
                motivos["sin_precio"] = motivos.get("sin_precio", 0) + 1; continue
            cat, why = clasificar(r["titulo"], r["precio"])
            if not cat:
                motivos[why] = motivos.get(why, 0) + 1; continue
            pid = hashlib.sha1(r["url"].encode()).hexdigest()[:16]
            if pid in vistos:
                continue
            ref = r["ref"] if r["ref"] and r["ref"] > r["precio"] else None
            desc = round((1 - r["precio"] / ref) * 100, 1) if ref else None
            vistos[pid] = dict(r, cat=cat, ref=ref, desc=desc); n += 1
        resumen[name] = {"feeds_ok": "%d/%d" % (ok, total), "items_feed": len(raw), "items_categoria": n,
                         "descartados": motivos, "errores": err[:10]}
    now = datetime.now().isoformat(timespec="seconds")
    for pid, v in vistos.items():
        row = con.execute("SELECT precio_usd FROM productos WHERE id=?", (pid,)).fetchone()
        if row is None:
            con.execute("INSERT INTO productos VALUES(?,?,?,?,?,?,?,?,?,?,?)", (pid, v["fuente"], v["tienda"], v["cat"], v["titulo"],
                        v["url"], v["precio"], v["ref"], v["desc"], now, now))
        else:
            con.execute("UPDATE productos SET tienda=?, categoria=?, titulo=?, precio_usd=?, precio_ref_usd=?, descuento_pct=?, actualizado=? WHERE id=?",
                        (v["tienda"], v["cat"], v["titulo"], v["precio"], v["ref"], v["desc"], now, pid))
        last = con.execute("SELECT precio_usd FROM historial WHERE id=? ORDER BY fecha DESC LIMIT 1", (pid,)).fetchone()
        if last is None or last[0] != v["precio"]:
            con.execute("INSERT INTO historial VALUES(?,?,?)", (pid, v["precio"], now))
    con.execute("INSERT INTO corridas VALUES(?,?,?)", (inicio, now, json.dumps(resumen)))
    con.commit()
    rows = con.execute("""SELECT fuente, tienda, categoria, titulo, precio_usd, precio_ref_usd, descuento_pct, url, actualizado
                          FROM productos WHERE actualizado=? ORDER BY COALESCE(descuento_pct,-1) DESC, categoria, precio_usd""", (now,)).fetchall()
    with open(CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fuente", "tienda", "categoria", "titulo", "precio_usd", "precio_ref_usd", "descuento_pct", "url", "actualizado"])
        w.writerows(rows)
    con.close()
    print(json.dumps({"inicio": inicio, "fin": now, "items_csv": len(rows), "fuentes": resumen}, indent=1, ensure_ascii=False))
    if all("items_categoria" not in v or v["items_categoria"] == 0 for v in resumen.values()):
        sys.exit(2)

if __name__ == "__main__":
    main()
