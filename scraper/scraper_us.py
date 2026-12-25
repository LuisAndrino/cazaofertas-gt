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

SLICK_QUERIES = ["ddr5", "ddr4 ram", "ddr5 memory kit", "32gb ddr5", "rtx 50", "radeon rx", "ryzen", "intel core ultra", "motherboard",
    "nvme ssd", "power supply", "laptop", "macbook", "mac mini", "ps5", "xbox series", "nintendo switch",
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
R = lambda p: re.compile(p, re.I)
USED = R(r"\b(refurb\w*|renewed|restored|like new|open[- ]box(es)?|pre-?owned|used|recertified|certified refurb|grade [abc])\b")
JUNK = R(r"\b(case|cases|cover|screen protector|tempered glass|cable|cables|charger|charging (dock|station|stand)|adapter|"
         r"watch ?bands?|replacement bands?|straps?|sleeve|skin|decal|mount|holder|ear ?tips|backpack|bag|stand for|laptop stand|"
         r"cooling pad|mouse ?pad|desk ?mat|wrist rest|gift card|keycaps?|enclosure|docking station|dock\b|hub\b|lock\b|stylus|"
         r"amiibo|controller|dualsense|joy-?con|thumb ?grips?|carrying|docking|camera for|expansion card|smart scale|(sport|fabric|silicone|nylon|leather|metal|magnetic|milanese|solo|braided|replacement) (loop|band)s?|monitor for)\b")
PHONE = R(r"\b(iphone \d+|iphone|galaxy (s\d{2}\w*|z ?fold\d*|z ?flip\d*|a\d{2})|(?<!head)(?<!ear)(?<!micro)(?<!smart)phone|pixel \d+a?(?! ?(buds|watch))|smartphones?|"
          r"unlocked phone|cell ?phone|razr|moto g\b|moto g\d|motorola edge|oneplus \d+(?! ?buds)|nothing phone|cmf phone|"
          r"xiaomi \d+t?|redmi note)\b")
CATS = [
    ("handheld", R(r"steam deck|rog (xbox )?ally|legion go|msi claw")),
    ("consola", R(r"\b(ps5|playstation 5|xbox series [xs]|nintendo switch|switch 2|switch oled|switch lite)\b")),
    ("mac", R(r"\b(macbook|mac mini|imac|mac studio)\b")),
    ("laptop", R(r"\b(laptop|notebook|chromebook|ultrabook|zenbook|vivobook|thinkpad|ideapad|omnibook|elitebook|omen transcend|"
                 r"probook|inspiron|xps 1\d|yoga \d|surface laptop|predator helios|rog strix g|rog zephyrus|legion (pro|slim) \d|"
                 r"tuf gaming [af]\d|swift go|aspire)\b")),
    ("laptop", R(r"\b1[1-8](\.\d)?(\"|”|''|-inch| inch| in\b).*\b(ssd|core|ryzen|ultra [579x]|snapdragon|\d+gb)\b")),
    ("_prebuilt", R(r"\b(gaming desktop(?! processor)|pc(?=:)|workstation(?! motherboard)|desktop:|desktop pc|desktop computer|gaming pc|tower pc|mini pc|all-in-one|aio pc|acemagic|gmktec|beelink|minisforum|bosgame|geekom|nucbox)\b")),
    ("gpu", R(r"\b(rtx ?\d{4}|radeon rx|rx ?\d{4} ?(xt|gre)?|arc b\d{3}|graphics card|geforce)\b")),
    ("cpu", R(r"\b(ryzen [3579] \d{4}x?3?d?|ryzen [3579] \d{3,4}|core i[3579][- ]\d{4,5}|core ultra [579] \d{3}k?|threadripper|desktop processor)\b")),
    ("mobo", R(r"\b(motherboard|b650e?|x670e?|x870e?|b850|z790|z890|b760|b860|a620|b550|x570)\b")),
    ("ram", R(r"\b(ddr[45])\b.*\b(ram|memory|dimm|so-?dimm|kit)\b|\b(ram|memory) kit\b.*ddr[45]|\b\d+gb \(\d ?x ?\d+gb\) ddr[45]")),
    ("ssd", R(r"\b(ssd|nvme|solid state drive|m\.2 2280)\b")),
    ("psu", R(r"\b(power supply|psu|atx 3\.\d)\b")),
    ("audifonos", R(r"\b(earbuds?|headphones?|headset|airpods|galaxy buds\d*|moto buds|freebuds|pixel buds|buds\d* ?(pro|fe|live)?|"
                    r"iems?|in-ear monitors?|wf-1000xm\d|wh-1000xm\d|quietcomfort|ultra open|powerbeats|beats (studio|solo|fit|flex)|"
                    r"true wireless|momentum (4|true)|jabra elite|soundcore liberty)\b")),
    ("wearable", R(r"\b(smart ?watch(es)?|apple watch|galaxy watch\d*|galaxy fit\d*|smart ?band|mi band|xiaomi band|"
                   r"huawei (band|watch)|fitbit|amazfit|garmin (forerunner|venu|fenix|f[eē]nix|vivoactive|instinct|epix|vivosmart|lily|enduro)|"
                   r"pixel watch|fitness tracker|whoop)\b")),
    ("teclado", R(r"\b(keyboard)\b")),
    ("mouse", R(r"\b(gaming|wireless|wired|bluetooth|optical|ergonomic|vertical|logitech|razer|steelseries|corsair|glorious|pulsar|zowie|lamzu|finalmouse|hyperx|roccat)\b.*\b(mouse|mice)\b")),
]
WEAR_BRANDS = R(r"\b(apple|samsung|galaxy|huawei|xiaomi|redmi|mi band|amazfit|garmin|fitbit|google|pixel|whoop|polar|coros|suunto|withings|oneplus|cmf|motorola|moto watch|ticwatch|mobvoi)\b")
BAND_KW_US = R(r"smart ?band|\bmi band|xiaomi band|redmi (smart )?band|samsung band|huawei band|honor band|galaxy fit|fit ?band|fitness tracker|\bvivosmart\b|\bwhoop\b")
BAND_BRANDS_US = R(r"\b(xiaomi|redmi|mi|samsung|galaxy|fitbit|huawei)\b")
MIN_PRECIO = {"laptop": 5, "mac": 5, "consola": 5, "handheld": 5, "gpu": 5, "cpu": 5, "mobo": 5, "psu": 5,
              "ram": 5, "ssd": 5, "audifonos": 5, "wearable": 5, "teclado": 5, "mouse": 5}
SKIP_CATS = R(r"\b(tablet|ipad|monitor|tv|hdtv|projector|printer|router)\b")
AUDIO_BRANDS = R(r"\b(samsung|galaxy|motorola|moto|huawei|apple|airpods|sony|bose|sennheiser|beats|jbl|jabra|nothing|google|"
                 r"audio-technica|shure|moondrop|truthear|bang ?& ?olufsen|b&o|marshall|akg|beyerdynamic|focal|technics|"
                 r"hyperx|steelseries|razer|logitech|corsair|astro|turtle beach|soundcore|anker|skullcandy|oneplus|bowers)\b")

def clasificar(titulo, precio):
    t = titulo
    if USED.search(t):
        return None, "usado"
    hits = [(c, rx.search(t)) for c, rx in CATS]
    hits = [(c, m) for c, m in hits if m]
    ph = PHONE.search(t)
    if ph:
        # si un audifono/wearable aparece ANTES del telefono en el titulo, el producto principal es ese
        ok = [c for c, m in hits if c in ("audifonos", "wearable") and m.start() < ph.start()]
        if not ok:
            return None, "celular"
    if not hits:
        return None, "sin_categoria"
    cat, m = hits[0]
    if cat == "_prebuilt":
        return None, "prebuilt"
    if JUNK.search(t):
        # excepcion: bundles de consola con control incluido
        if not (cat == "consola" and re.search(r"\b(console|bundle)\b", t, re.I) and not re.search(r"\bcase|cover|charging\b", t, re.I)):
            return None, "accesorio"
    if re.search(r"\b(monitor|hdtv|projector|printer|router)\b", t, re.I) and cat not in ("audifonos",):
        return None, "otra categoria"
    if SKIP_CATS.search(t) and cat in ("teclado", "mouse", "laptop"):
        if re.search(r"\b(tablet|ipad)\b", t, re.I):
            return None, "tablet"
    if cat == "consola" and (not re.search(r"\b(console|bundle|system|(ps5|playstation 5) (slim|pro|digital)|switch (2|oled|lite)\s*(\$|console|bundle|system|-|$))", t, re.I)
                             or re.search(r"\b(download|digital games?|steam key|camera|for (the )?(nintendo|ps5|playstation|switch|xbox)|ps4/ps5|game\b)", t, re.I)):
        return None, "juego/accesorio consola"
    if (precio or 0) < MIN_PRECIO.get(cat, 0):
        return None, "precio bajo/no es el producto"
    if re.match(r"\s*save up to", t, re.I):
        return None, "promo generica"
    if cat == "audifonos" and not (AUDIO_BRANDS.search(t) or (precio or 0) >= 80):
        return None, "audifono generico"
    if cat == "wearable":
        if not WEAR_BRANDS.search(t):
            return None, "marca wearable desconocida"
        if BAND_KW_US.search(t) and not re.search(r"\b(watch|smartwatch)\b", t, re.I) and not BAND_BRANDS_US.search(t):
            return None, "smart band fuera de marcas permitidas"
    if False:
        return None, "wearable generico"
    return cat, None

# ---------------- utilidades ----------------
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
    r = SESSION.get(url, timeout=30)
    return r.status_code, r.text


def tag(it, name):
    m = re.search(r"<%s\b[^>]*>(.*?)</%s>" % (re.escape(name), re.escape(name)), it, re.S)
    if not m:
        return ""
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[|\]\]>$", "", v).strip()
    return html.unescape(v)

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
            err.append("%s: %s" % (name, type(e).__name__)); continue
        if st != 200:
            err.append("%s: HTTP %s" % (name, st)); continue
        ok += 1
        for it in items(x):
            t = tag(it, "title"); d = clean(tag(it, "description"))
            p = precio_titulo(t)
            out.append(dict(fuente="slickdeals", tienda=tienda_slick(d, t), titulo=t, precio=p,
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
            out.append(dict(fuente="dealnews", tienda=tag(it, "dealnews:retailer"), titulo=re.sub(r"\s+for \$.*$", "", t) + (" ($%s)" % pr if pr else ""),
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
        out.append(dict(fuente="techbargains", tienda=tag(it, "vendorname"), titulo=t, precio=p, ref=None, url=tag(it, "link")))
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
            out.append(dict(fuente="camelcamelcamel", tienda="Amazon", titulo=m.group(1), precio=float(m.group(3).replace(",", "")),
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
            out.append(dict(fuente="bensbargains", tienda=m.group(2).strip() if m else "", titulo=t, precio=p,
                            ref=precio_ref(d, p), url=tag(it, "link").split("#")[0]))
    return out, ok, len(BENS_FEEDS), err

SOURCES = [("slickdeals", src_slickdeals), ("dealnews", src_dealnews), ("techbargains", src_techbargains),
           ("camelcamelcamel", src_camel), ("bensbargains", src_bens)]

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
