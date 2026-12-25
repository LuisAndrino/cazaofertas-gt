#!/usr/bin/env python3
"""Scraper de precios de tiendas de tecnología en Guatemala.
Uso: python3 scraper.py [tienda ...]   (sin argumentos = todas)
Fuentes públicas únicamente, respeta robots.txt, 1 petición/seg por tienda, no evade captchas."""
import json, re, sqlite3, sys, time, html, urllib.robotparser as rp
from datetime import datetime, timezone
from urllib.parse import urlparse, urljoin
import requests, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gt_cats import categorize
from images import photo, card_photo
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get("SCRAPER_DB", os.path.join(ROOT, "data", ".work.db"))  # BD temporal, se reconstruye desde data/precios_history.json
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
DELAY = 1.0
MAX_PAGES_JSONLD = 50   # tope de páginas de producto por tienda (sitemap + JSON-LD)

# ---------- red ----------
def _robots_rules(txt):
    """robots.txt con comodines (* y $) como Google; solo el grupo User-agent: * (no nos anunciamos como otro bot)."""
    groups, cur, last_ua = [], None, False
    for line in txt.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line: continue
        k, v = [x.strip() for x in line.split(":", 1)]; k = k.lower()
        if k == "user-agent":
            if not last_ua: cur = {"ua": [], "rules": []}; groups.append(cur)
            cur["ua"].append(v.lower()); last_ua = True
        elif k in ("allow", "disallow") and cur is not None:
            last_ua = False
            if v: cur["rules"].append((k == "allow", v, re.compile(re.escape(v.rstrip("$")).replace(r"\*", ".*") + ("$" if v.endswith("$") else ""))))
        else: last_ua = False
    return [r for g in groups if "*" in g["ua"] for r in g["rules"]]

class Fetcher:
    def __init__(self):
        self.s = requests.Session(); self.s.headers.update({"User-Agent": UA, "Accept-Language": "es-GT,es;q=0.9", "Accept-Encoding": "gzip, deflate", "Connection": "keep-alive"})
        self.robots, self.last, self.delay = {}, {}, DELAY
        self.deadline = time.monotonic() + 15 * 60
    def set_delay(self, seconds): self.delay = max(self.delay, seconds)
    def set_ua(self, ua): self.s.headers["User-Agent"] = ua
    def allowed(self, url):
        p = urlparse(url); base = f"{p.scheme}://{p.netloc}"
        if base not in self.robots:
            try:
                self._wait(p.netloc)
                resp = self.s.get(base + "/robots.txt", timeout=20)
                self.robots[base] = _robots_rules(resp.text) if resp.status_code == 200 else []
            except Exception: self.robots[base] = []
        path = (p.path or "/") + (("?" + p.query) if p.query else "")
        best = None
        for al, pat, rx in self.robots[base]:
            if rx.match(path) and (best is None or len(pat) > len(best[1]) or (len(pat) == len(best[1]) and al)): best = (al, pat)
        return True if best is None else best[0]
    def _wait(self, host):
        if time.monotonic() >= self.deadline:
            raise Blocked("Tiempo de rastreo agotado para esta fuente")
        wait = self.delay - (time.time() - self.last.get(host, 0))
        if wait > 0: time.sleep(wait)
        self.last[host] = time.time()
    def get(self, url, **kw):
        if not self.allowed(url): raise Blocked(f"robots.txt no permite {url}")
        host = urlparse(url).netloc
        for attempt in range(3):
            for net in range(3):
                self._wait(host)
                try:
                    r = self.s.get(url, timeout=30, **kw); break
                except requests.RequestException:
                    if net == 2: raise
                    time.sleep(5 * (net + 1))
            if r.status_code in (429, 503) and attempt < 2:
                # backoff educado: respeta Retry-After (máx 90 s) y baja el ritmo de esta tienda
                ra = r.headers.get("Retry-After", "")
                time.sleep(min(90, max(20, int(ra) if ra.isdigit() else 30 * (attempt + 1))))
                self.delay = max(self.delay, 3.0)
                continue
            break
        if r.status_code in (403, 406, 429, 503) or re.search(r"captcha|cf-chl|Incapsula|px-captcha|Just a moment\.\.\.", r.text[:5000], re.I):
            raise Blocked(f"HTTP {r.status_code} / anti-bot en {url}")
        return r
class Blocked(Exception): pass
_tl = threading.local()
class _FProxy:
    """Cada tienda corre en su propio hilo con su propia sesión (keep-alive) y su propio límite de ~1 req/s."""
    def __getattr__(self, k):
        if not hasattr(_tl, "f"): _tl.f = Fetcher()
        return getattr(_tl.f, k)
F = _FProxy()

def money(x):
    if x is None or x == "": return None
    if isinstance(x, (int, float)): return float(x)
    x = re.sub(r"[^\d.,]", "", str(x))
    if x.count(",") and x.count("."): x = x.replace(",", "")
    elif x.count(",") == 1 and len(x.split(",")[1]) == 2: x = x.replace(",", ".")
    else: x = x.replace(",", "")
    try: return float(x)
    except ValueError: return None

def item(store, title, url, price, compare=None, brand=None, sku=None, avail=None, cat=None, image=None):
    cat = categorize(title, cat)
    if not cat or price is None or price <= 0:
        return None
    if compare is not None and compare <= price: compare = None
    return dict(store=store, title=html.unescape(title.strip()), brand=brand, sku=sku, url=url,
                price=round(price, 2), compare_at=compare, available=avail, category=cat, image=photo(url, image))

# ---------- métodos ----------
def shopify(store, base):
    out, page = [], 1
    while page <= 60:
        try:
            js = F.get(f"{base}/products.json?limit=250&page={page}").json()["products"]
        except (Blocked, ValueError, requests.RequestException) as exc:
            if not out:
                raise
            return out, f"Parcial: Shopify página {page}, {exc}"
        if not js: break
        for p in js:
            cat = categorize(p["title"])
            vs = p.get("variants") or []
            if not vs: continue
            avail = [v for v in vs if v.get("available")]
            v = min(avail or vs, key=lambda v: money(v["price"]) or 9e9)
            it = item(store, p["title"] + ("" if v.get("title") in (None, "Default Title") else f" - {v['title']}"),
                      f"{base}/products/{p['handle']}", money(v["price"]), money(v.get("compare_at_price")),
                      p.get("vendor"), v.get("sku") or str(v["id"]), bool(avail), cat, image=[p.get("images"), p.get("image")])
            if it: out.append(it)
        page += 1
    return out, "Shopify /products.json"

VTEX_TERMS = ["celular", "tablet", "monitor", "router", "bocina", "smart tv", "camara", "microSD", "disco duro", "webcam", "laptop", "audifonos", "audifonos bluetooth", "auriculares", "galaxy buds", "freebuds", "moto buds", "airpods", "earpods", "audifonos sony", "audifonos jbl", "audifonos bose", "audifonos beats",
              "smartwatch", "smart band", "galaxy watch", "apple watch", "huawei watch", "amazfit", "consola", "playstation", "xbox",
              "nintendo switch", "teclado", "mouse", "tarjeta de video", "procesador", "memoria ram", "ddr5", "ddr4", "ssd", "ipad", "macbook", "steam deck", "rog ally", "legion go", "logitech", "keychron", "teclado mecanico"]
def vtex(store, base, cat_ids=()):
    out, seen = [], set()
    def take(js):
        for p in js:
            if p["productId"] in seen: continue
            seen.add(p["productId"])
            try:
                sk = p["items"][0]; off = sk["sellers"][0]["commertialOffer"]
            except (IndexError, KeyError): continue
            catpath = " ".join(p.get("categories", []))
            it = item(store, p["productName"], f"{base}/{p['linkText']}/p", off.get("Price"), off.get("ListPrice"),
                      p.get("brand"), p.get("productReference") or sk.get("itemId"), (off.get("AvailableQuantity") or 0) > 0,
                      categorize(p["productName"]) or (categorize(catpath) if re.search(r"comput|audio|aud[ií]fono|videojuego|gaming|consola|wearable|smartwatch", catpath, re.I) else None),
                      image=[sku.get("images") for sku in p["items"]])
            if it: out.append(it)
    ncat = 0
    for cid in cat_ids:   # catálogo completo por categoría (cid = ruta de ids del árbol, p. ej. "13/107")
        for start in range(0, 2500, 50):
            r = F.get(f"{base}/api/catalog_system/pub/products/search", params={"fq": f"C:/{cid}/", "_from": start, "_to": start + 49, "O": "OrderByReleaseDateDESC"})
            if r.status_code not in (200, 206): break
            js = r.json()
            if not js: break
            ncat += len(js); take(js)
            if len(js) < 50: break
    for term in VTEX_TERMS:   # búsqueda por términos (atrapa lo que esté fuera de esas categorías)
        for start in range(0, 500, 50):
            r = F.get(f"{base}/api/catalog_system/pub/products/search", params={"ft": term, "_from": start, "_to": start + 49})
            if r.status_code not in (200, 206): break
            js = r.json()
            if not js: break
            take(js)
            if len(js) < 50: break
    return out, f"VTEX API pública de catálogo (/api/catalog_system/pub; {len(cat_ids)} categorías completas = {ncat} fichas + {len(VTEX_TERMS)} búsquedas)"

def jsonld_products(h):
    res = []
    for b in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
        try: d = json.loads(b.strip())
        except Exception: continue
        stack = d if isinstance(d, list) else [d]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                if o.get("@type") in ("Product", ["Product"]): res.append(o)
                stack += [v for k, v in o.items() if k == "@graph"] and o["@graph"] or []
            elif isinstance(o, list): stack += o
    return res

def from_jsonld(store, url, h):
    for p in jsonld_products(h):
        offers = p.get("offers") or {}
        if isinstance(offers, list): offers = offers[0] if offers else {}
        price = money(offers.get("price") or offers.get("lowPrice"))
        if offers.get("priceCurrency") not in (None, "GTQ"): continue
        comp = None
        ps = offers.get("priceSpecification")
        if isinstance(ps, list):
            for s in ps:
                if "ListPrice" in str(s.get("priceType", "")) or "StrikethroughPrice" in str(s.get("priceType", "")): comp = money(s.get("price"))
        brand = p.get("brand"); brand = brand.get("name") if isinstance(brand, dict) else brand
        av = offers.get("availability"); av = None if av is None else ("InStock" in av)
        text = p.get("name", "") + " " + str(p.get("category", ""))
        return item(store, p.get("name", ""), url, price, comp, brand, p.get("sku") or p.get("mpn"), av, categorize(p.get("name", "")) or categorize(text), image=p.get("image"))
    return None

def sitemap_entries(index):
    """Devuelve [(url, lastmod|None)] recorriendo índices de sitemap."""
    out = []
    r = F.get(index)
    if "<sitemapindex" in r.text:
        for sm in [html.unescape(x) for x in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)]:
            if re.search(r"brand|[Cc]ategory|categoria|marca|static|section|Content|Custom", sm) or ".xml" not in sm or not F.allowed(sm): continue
            try: out += sitemap_entries(sm)
            except Blocked: raise
            except Exception as e: print("   sitemap falló:", sm, e, flush=True)
    else:
        for blk in re.findall(r"<url>(.*?)</url>", r.text, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", blk)
            if not loc: continue
            lm = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", blk)
            out.append((html.unescape(loc.group(1)), lm.group(1) if lm else None))
    return out
def sitemap_urls(index): return [u for u, _ in sitemap_entries(index)]

INTELAF_PREFIX = r"^(cel|tab|spkr|cam|wl|led|fla|mpad|vdj|micro|gampd|juego|sw|wlrtr|wcam|ssdex|hdd|aud|audif|audf|tec|tecla|mou|mb|ssd|vd|amd|cas|case|slv\d*|sl15|not|lap|mid\d*|md10|led[a-z]{2,}|ddr[45]|notddr[45]|d[45]kn|ntkn|ps5|xbx|nin|fuente|ventcor|cor|proc|msi|asu|msft|len|hp\d|wlm|wlt|tmwl|gmkit|te1|steam|rog)$"
TECH_SLUG = r"laptop|notebook|galaxy-buds|galaxy-watch|smartwatch|smart-band|freebuds|audifon|auricular|headset|airpods|buds|consola|playstation|ps5|xbox|nintendo-switch|steam-deck|rog-ally|legion-go|monitor|teclado|keyboard|mouse|logitech|tarjeta-de-video|rtx|radeon|procesador|ryzen|intel-core|memoria-ram|ddr5|ddr4|ssd|nvme|fuente-de-poder|motherboard|tarjeta-madre|macbook|ipad|keychron"
REFRESH_DAYS = 7
def sitemap_jsonld(store, index, url_filter, max_pages=MAX_PAGES_JSONLD, refresh_hours=REFRESH_DAYS * 24):
    """Incremental: solo abre páginas nuevas, con lastmod cambiado o leídas hace más de 7 días (las más viejas primero)."""
    ents = [(u, lm) for u, lm in sitemap_entries(index) if url_filter(u) and F.allowed(u)]
    db = sqlite3.connect(DB, timeout=60)
    db.execute("CREATE TABLE IF NOT EXISTS paginas(url TEXT PRIMARY KEY, tienda TEXT, lastmod TEXT, leido TEXT)")
    known = {u: (lm, rd) for u, lm, rd in db.execute("SELECT url, lastmod, leido FROM paginas WHERE tienda=?", (store,))}
    limit = (datetime.now(timezone.utc) - timedelta(hours=refresh_hours)).isoformat()
    new, changed, stale = [], [], []
    for u, lm in ents:
        if u not in known: new.append((u, lm))
        elif lm and lm != known[u][0]: changed.append((u, lm))
        elif (known[u][1] or "") < limit: stale.append((u, lm))
    stale.sort(key=lambda x: known[x[0]][1] or "")
    todo = (changed + new + stale)[:max_pages]
    out = []
    for u, lm in todo:
        try: r = F.get(u)
        except Blocked as exc:
            db.close()
            if not out:
                raise
            return out, f"Parcial: {exc}"
        except Exception: continue
        db.execute("INSERT OR REPLACE INTO paginas VALUES(?,?,?,?)", (u, store, lm, datetime.now(timezone.utc).isoformat()))
        db.commit()   # no retener el lock de escritura mientras se descargan páginas (evita 'database is locked')
        if r.status_code != 200: continue
        it = from_jsonld(store, u, r.text)
        if it: out.append(it)
    db.commit(); db.close()
    return out, (f"sitemap + JSON-LD incremental ({len(ents)} URLs tech; leídas {len(todo)}: {len(changed)} cambiadas, "
                 f"{len(new)} nuevas, {len(stale)} vencidas >{refresh_hours:g}h; tope {max_pages})")

PACIFIKO_CATS = ["celulares-y-smartphones-desbloqueados", "tablets", "monitores", "monitores-gaming", "almacenamiento", "camara-y-fotografia", "laptops", "laptops-gaming", "audifonos", "relojes-inteligentes", "memorias-ram", "apple", "componentes-para-computadoras", "perifericos-gaming",
  "playstation-consolas", "nintendo-consolas", "videojuegos", "tienda-logitech"]
def opencart_listing(store, base):
    """Pacifiko (sin lastmod): precios en lote desde páginas de categoría, 100 productos por página."""
    out, seen = [], set()
    for c in PACIFIKO_CATS:
        for pg in range(1, 26):
            r = F.get(f"{base}/{c}?limit=100&page={pg}")
            if r.status_code != 200: break
            new = 0
            previous = 0
            for m in re.finditer(r'<h4><a class="listing-product-link" href="([^"]+)">([^<]+)</a></h4>(.*?)(?=<h4><a class="listing-product-link"|$)', r.text, re.S):
                prefix = r.text[previous:m.start()]
                # La foto precede al título y el precio lo sigue.
                prefix = prefix.rsplit("product-image-container", 1)[-1]
                previous = m.start()
                href = html.unescape(m.group(1)).split("?ref=")[0]
                if href in seen: continue
                seen.add(href); new += 1
                blk = m.group(3)[:3000]
                tit = re.search(r'title="([^"]+)"', blk)
                title = (tit.group(1) if tit else m.group(2)).strip()
                pn = re.search(r'class="price-new[^"]*">\s*([^<]+)', blk) or re.search(r'class="price">\s*<a[^>]*>\s*(Q[^<]+)', blk) or re.search(r'class="price">\s*(Q[^<]+)', blk)
                po = re.search(r'class="price-old">\s*([^<]+)', blk)
                pid = re.search(r"pid=([A-Za-z0-9]+)", href)
                it = item(store, title, urljoin(base, href), money(pn.group(1)) if pn else None, money(po.group(1)) if po else None,
                          None, pid.group(1) if pid else None, None if "agotado" not in blk.lower() else False,
                          categorize(title) or (categorize(c.replace("-", " ")) if c.startswith(("laptops", "relojes", "memorias")) else None),
                          image=card_photo(base, prefix))
                if it: out.append(it)
            if new == 0: break
    out, n = confirm(store, list({i["url"]: i for i in out}.values()))
    return out, f"páginas de categoría OpenCart (precios en lote, 100/pág; {n} fichas abiertas para confirmar)"

def nextjs_categories(store, base, cat_rx):
    """robots.txt de Max/Tecnofacil prohíbe URLs con '?', así que no se pagina: se lee la 1a página (12) de cada subcategoría tech."""
    cats = sorted(set(u.replace("http://", "https://") for u in sitemap_urls(f"{base}/server-sitemap.xml") if re.search(cat_rx, u)))
    out, seen, total = [], set(), 0
    for c in cats:
        try: r = F.get(c)
        except Blocked: raise
        except Exception: continue
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
        if not m: continue
        pp = json.loads(m.group(1))["props"]["pageProps"]
        total += pp.get("totalCount") or 0
        for p in (pp.get("productsList") or []) + (pp.get("sponsoredProductsList") or []):
            if not isinstance(p, dict) or "sku" not in p or p["sku"] in seen: continue
            seen.add(p["sku"])
            sp = (p.get("salesPrice") or {}).get("value"); rg = (p.get("regularPrice") or {}).get("value")
            cattxt = " ".join(x["title"] for x in p.get("categories", []))
            it = item(store, p["title"], f"{base}/{p['slug']}", money(sp), money(rg), (p.get("brand") or {}).get("name"),
                      p["sku"], p.get("status") == "IN_STOCK", categorize(p["title"]) or categorize(cattxt + " " + c),
                      image=[p.get(k) for k in ("thumbnailImage", "image", "images", "smallImage")])
            if it: out.append(it)
    return out, f"subcategorías Next.js (__NEXT_DATA__; {len(cats)} subcategorías, 1a pág c/u: robots.txt prohíbe '?page')"
MAX_CATS = r"/(electronicos/(computacion(/(laptops|desktops|pc-alto-rendimiento|mac))?|gaming[a-z0-9/-]*|tablets/ipad|prendas-electronicas/(galaxy-watch|apple-watch|relojes|bandas))|videojuegos(/[a-z0-9-]+)?(/(consolas[a-z0-9-]*|pc-gaming[a-z0-9-]*|consolas-portatiles|consolas-realidad-virtual))?|audio/audifonos[a-z0-9/-]*|ofertas-web/ofertas-(videojuegos|computacion))$"

TF_CATS = r"/(electronicos-en-guatemala/(computacion(/(computadoras|pc-alto-rendimiento|accesorios))?|gaming[a-z0-9/-]*|prendas-electronicas/(relojes|bandas))|videojuegos-en-guatemala(/[a-z0-9-]+)?(/(consola[a-z0-9-]*|pc-gaming[a-z0-9-]*))?|audio-en-guatemala/audifonos[a-z0-9/-]*|ofertas[a-z0-9-]*/[a-z0-9-]*(audifonos|reloj|videojuego|computacion|tecnolog)[a-z0-9-]*)$"
EXTRA_CATS = r"/(?:celulares(?:-en-guatemala)?/(?:liberados|prepago)|tablets|monitores|bocinas|televisores|camaras|smart-home|redes)(?:/[a-z0-9-]+){0,2}$"
MAX_CATS += "|" + EXTRA_CATS
TF_CATS += "|" + EXTRA_CATS

SPIRIT_CATS = ["portatiles", "tablets-y-moviles/smartwach", "audio/auriculares", "audio/headset-cascos", "entretenimiento/consolas",
               "partes-de-computadora/teclados", "partes-de-computadora/mouse",
               "partes-de-computadora/tarjetas-graficas", "partes-de-computadora/procesador", "partes-de-computadora/memoria-ram",
               "partes-de-computadora/mother-board", "partes-de-computadora/fuentesdepoder", "partes-de-computadora/cases",
               "almacenamiento/unidad-estado-solido", "almacenamiento/unidad-ssd-m-2-nvme"]
def spirit(store, base):
    out, seen = [], set()
    for c in SPIRIT_CATS:
        for start in range(0, 720, 24):
            r = F.get(f"{base}/productos/{c}" + (f"?start={start}" if start else ""))
            blocks = re.split(r'<div\s+class="product-container\b', r.text, flags=re.I)[1:]
            new = 0
            for b in blocks:
                m = re.search(r'class="item-title"[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', b)
                if not m or m.group(1) in seen: continue
                seen.add(m.group(1)); new += 1
                pr = re.search(r'<span class="PricesalesPrice">([^<]+)</span>', b)
                base_p = re.search(r'<span class="PricebasePriceWithTax">([^<]+)</span>', b)
                pid = re.search(r'name="pid" value="(\d+)"', b)
                it = item(store, m.group(2), urljoin(base, m.group(1)), money(pr.group(1)) if pr else None,
                          money(base_p.group(1)) if base_p else None, None, pid.group(1) if pid else None, None,
                          categorize(m.group(2)) or categorize(c.replace("-", " ")), image=card_photo(base, b))
                if it: out.append(it)
            if new == 0: break
    return out, "páginas de categoría VirtueMart (HTML; sin sitemap ni API)"

def claro(store, base):
    out, seen, pages = [], set(), 0
    for c in ["equipos-y-accesorios", "audifonos", "smartwatch", "telefonos", "tablets"]:
        total, off = None, 0
        while off < 600:
            try: r = F.get(f"{base}/personas/tiendaenlinea/category/{c}" + (f"?offset={off}" if off else ""))
            except Blocked: raise
            except Exception: break
            if r.status_code != 200: break
            pages += 1
            if total is None:
                t = re.search(r'"total":(\d+)', r.text); total = int(t.group(1)) if t else 0
            new = 0
            for m in re.finditer(r'"productId":"([^"]+)","productName":"([^"]+)"', r.text):
                pid = m.group(1)
                pre = r.text[max(0, m.start() - 400):m.start()]
                pm = re.findall(r'"price":([\d.]+)', pre); om = re.findall(r'"orderable":(true|false)', pre)
                if not pm or pid in seen: continue
                seen.add(pid); new += 1
                links = re.findall(r'"link":"([^"]+)"', pre)
                image = links[-1].replace(r"\u002F", "/") if links else None
                brand = re.findall(r'"c_brand":"([^"]+)"', r.text[m.end():m.end() + 3000])
                link = re.search(r'href="(/personas/tiendaenlinea/product/[^"]*/' + re.escape(pid) + r'\.html)"', r.text)
                url = base + link.group(1) if link else f"{base}/personas/tiendaenlinea/category/{c}#{pid}"
                it = item(store, m.group(2), url, float(pm[-1]), None, brand[0] if brand else None, pid, (om[-1] == "true") if om else None,
                          categorize(m.group(2)) or {"audifonos": "audio", "smartwatch": "wearables", "telefonos": "celulares_tablets", "tablets": "celulares_tablets"}.get(c), image=image)
                if it: out.append(it)
            off += 12
            if off >= (total or 0) or new == 0 and off > 12: break
    return out, f"categorías Salesforce Commerce (JSON embebido, ?offset de 12 en 12; {pages} páginas)"


SAMSUNG_CATS = ["audio", "wearables", "informatica", "smartphones", "tablets", "televisores"]
STEREN_CATS = ["audio/audifonos", "audio/bocinas", "audio/microfonos", "computacion/mouse-y-teclados",
               "computacion/memorias-usb-y-sd", "computacion/equipo-y-cables-de-red",
               "smart-home/camaras-de-seguridad-wifi", "smart-home/repetidores-y-routers-wifi",
               "smart-home/asistentes-de-voz", "smart-home/casa-y-oficina-smart"]


def magento(store, base, cats, path):
    out, seen = [], set()
    for c in cats:
        for pg in range(1, 15 if "{pg}" in path else 2):
            r = F.get(base + path.format(c=c, pg=pg))
            blocks = r.text.split('<li class="item product product-item"')[1:]
            new = 0
            for b in blocks:
                m = re.search(r'class="product-item-link[^"]*"[^>]*href="([^"]+)">\s*(?:<h2>)?([^<]+)', b)
                if not m or m.group(1) in seen: continue
                seen.add(m.group(1)); new += 1
                fp = re.search(r'data-price-amount="([\d.]+)" data-price-type="finalPrice"', b)
                op = re.search(r'data-price-amount="([\d.]+)" data-price-type="oldPrice"', b)
                sku = re.search(r'data-flix-sku="([^"]+)"', b)
                it = item(store, m.group(2), m.group(1), money(fp.group(1)) if fp else None, money(op.group(1)) if op else None,
                          None, sku.group(1) if sku else None, "Agotado" not in b[:4000],
                          categorize(m.group(2)) or {"audio": "audio", "wearables": "wearables", "smartphones": "celulares_tablets", "tablets": "celulares_tablets"}.get(c),
                          image=card_photo(base, b, "product-image-photo"))
                if it: out.append(it)
            if new == 0: break
    return out, "páginas de categoría Magento (HTML)"


def woocommerce(store, base):
    out, page = [], 1
    while page <= 80:
        r = F.get(f"{base}/wp-json/wc/store/v1/products", params={"per_page": 100, "page": page})
        if r.status_code != 200: break
        try:
            js = r.json()
            if not isinstance(js, list):
                raise ValueError("respuesta inesperada")
        except ValueError:
            if not out:
                raise
            return out, f"Parcial: WooCommerce sin JSON válido en página {page}"
        if not js: break
        for p in js:
            pr = p.get("prices") or {}; div = 10 ** int(pr.get("currency_minor_unit", 2))
            if pr.get("currency_code") not in (None, "GTQ"): continue
            price = money(pr.get("price")); reg = money(pr.get("regular_price"))
            price = price / div if price else None; reg = reg / div if reg else None
            cats = " ".join(c["name"] for c in p.get("categories", []))
            brand = (p.get("brands") or [{}])[0].get("name") if p.get("brands") else None
            name = html.unescape(p["name"])
            it = item(store, name, p["permalink"], price, reg, brand, p.get("sku") or str(p["id"]), p.get("is_in_stock"),
                      categorize(name) or categorize(cats),
                      image=p.get("images"))
            if it: out.append(it)
        if len(js) < 100: break
        page += 1
    return out, "WooCommerce Store API (/wp-json/wc/store/v1/products)"


MAX_CONFIRM = 50
def confirm(store, items):
    """Abre la página de producto solo si el precio cambió vs la BD o hay posible descuento >=30%."""
    db = sqlite3.connect(DB, timeout=60)
    prev = {u: p for u, p in db.execute("SELECT url, precio FROM productos WHERE tienda=?", (store,))}
    db.close(); n = 0; out = []
    for it in items:
        need = it["url"] in prev and it["price"] < prev[it["url"]]   # solo bajadas reales
        if need and n < MAX_CONFIRM:
            n += 1
            try:
                r = F.get(it["url"]); c = from_jsonld(store, it["url"], r.text) if r.status_code == 200 else None
                if c:
                    c["compare_at"] = c["compare_at"] or it["compare_at"]; c["category"] = it["category"]
                    c["image"] = c["image"] or it["image"]
                    if c["compare_at"] and c["compare_at"] <= c["price"]: c["compare_at"] = None
                    it = c
            except Blocked: raise
            except Exception: pass
        out.append(it)
    return out, n

KEMIK_CAT_RX = r"/(audifonos|auriculares|reloj|smartwatch|wearable|smart-?band|laptop|computadora|consola|nintendo|playstation|xbox|teclado|mouse|tarjeta-de-video|tarjetas-de-video|procesador|memoria-ram|disco-solido|ssd|fuente|tarjeta-madre|motherboard|gaming|gamer|apple|ipad|macbook)[a-z0-9-]*$"
def itemlist_listing(store, base, cat_sitemap, cat_rx):
    """Kemik: precios y stock en lote desde el JSON-LD ItemList de páginas de categoría (40 por página)."""
    cats = [u for u in sitemap_urls(cat_sitemap) if re.search(cat_rx, u) and not re.search(EXCLUDE, u.replace("-", " "))]
    out, seen = [], set()
    for c in cats:
        for pg in range(1, 40):
            try: r = F.get(c if pg == 1 else f"{c}?page={pg}")
            except Blocked: raise
            except Exception: break
            if r.status_code != 200: break
            new = 0
            for b in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', r.text, re.S):
                if "ItemList" not in b: continue
                try: lst = json.loads(b)["itemListElement"]
                except Exception: continue
                for li in lst:
                    p = li.get("item") or {}; u = p.get("url")
                    if not u or u in seen: continue
                    seen.add(u); new += 1
                    off = p.get("offers") or {}
                    brand = p.get("brand"); brand = brand.get("name") if isinstance(brand, dict) else brand
                    it = item(store, p.get("name", ""), u, money(off.get("price")), None, brand, p.get("sku"),
                              "InStock" in str(off.get("availability")) if off.get("availability") else None, image=p.get("image"))
                    if it: out.append(it)
            if new == 0: break
    out, n = confirm(store, list({i["url"]: i for i in out}.values()))
    return out, f"categorías (JSON-LD ItemList, 40/pág; {len(cats)} categorías tech; {n} fichas abiertas para confirmar)"


def rech(store):
    """Parser BeautifulSoup propio: bloques div.product (precio normal tachado + precio actual)."""
    from bs4 import BeautifulSoup
    base = "https://www.rech.com.gt/"
    pages = [base] + [urljoin(base, f"categoria?id={i}") for i in (2, 9, 10, 12, 16, 31)]
    out, seen = [], set()
    for pg in pages:
        try: r = F.get(pg)
        except Blocked: raise
        except Exception: continue
        soup = BeautifulSoup(r.text, "html.parser")
        for p in soup.select("div.product"):
            a = p.select_one("h2.product-title a") or p.select_one("a[href*=detalle_producto]")
            if not a or not a.get("href"): continue
            url = urljoin(base, a["href"])
            if url in seen: continue
            seen.add(url)
            normal = p.select_one(".product-price-normal")
            prices = [x for x in p.select(".product-price") if "product-price-normal" not in x.get("class", [])]
            pid = re.search(r"id=(\d+)", url)
            it = item(store, a.get_text(" ", strip=True), url, money(prices[-1].get_text()) if prices else None,
                      money(normal.get_text()) if normal else None, None, pid.group(1) if pid else None, None, image=card_photo(base, str(p)))
            if it: out.append(it)
    return out, f"HTML propio con BeautifulSoup (portada + {len(pages)-1} categorías)"

HONEST_UA = "scraper-gt/1.0 (monitor de precios personal; 1 req/s; respeta robots.txt)"
def curacao(store):
    """La Curacao (Magento + Fastly). Su WAF responde 406 a clientes que dicen ser Chrome sin serlo; con un User-Agent
    honesto de bot responde normal. Sitemap de productos GT -> filtro tech por título -> ficha con JSON-LD (precio) y
    data-price-amount oldPrice (precio antes). ~460 fichas a 1 req/s (~8-10 min)."""
    F.set_ua(HONEST_UA)
    base = "https://www.lacuracaonline.com/guatemala"
    r = F.get("https://www.lacuracaonline.com/media/sitemap/sitemap_lco_gt_products.xml")
    cand = []
    for blk in re.findall(r"<url>(.*?)</url>", r.text, re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", blk)
        if not loc: continue
        u = html.unescape(loc.group(1)); t = re.search(r"<image:title>([^<]*)", blk)
        title = html.unescape(t.group(1)) if t else ""
        slug = u.rstrip("/").rsplit("/", 2)[-2].replace("-", " ") if u.endswith("/p") else ""
        if (categorize(title) or categorize(slug)) and F.allowed(u): cand.append(u)   # salta /catalog/product/view/... (robots)
    out, t0, done, nota = [], time.time(), 0, ""
    for u in cand:
        if time.time() - t0 > 18 * 60: nota = "; cortado por tope de 18 min"; break
        try: pg = F.get(u)
        except Blocked as e:
            if not out: raise
            nota = f"; cortado: {e}"; break
        except Exception: continue
        done += 1
        if pg.status_code != 200: continue
        it = from_jsonld(store, u, pg.text)
        if not it: continue
        fp = re.search(r'data-price-amount="([\d.]+)" data-price-type="finalPrice"', pg.text)
        op = re.search(r'data-price-amount="([\d.]+)" data-price-type="oldPrice"', pg.text)
        if fp and op and abs(money(fp.group(1)) - it["price"]) < 1 and money(op.group(1)) > it["price"]:
            it["compare_at"] = money(op.group(1))
        out.append(it)
    return out, f"sitemap de productos GT + JSON-LD en ficha ({len(cand)} fichas tech; leídas {done}; User-Agent honesto)"

HYBRIS_CATS = ["C%C3%B3mputo/c/04-0-0-0", "Consolas-Y-Computadoras/c/04-036-1-0", "Electr%C3%B3nica/c/05-0-0-0", "Audio/c/03-029-0-0"]
def hybris_listing(store, base):
    """Office Depot (SAP Hybris): las URLs del sitemap dan 404; se usan las páginas de categoría (48 por página)."""
    out, seen, pages = [], set(), 0
    for c in HYBRIS_CATS:
        for pg in range(0, 60):
            try: r = F.get(f"{base}/officedepotGuatemala/en/{c}?q=%3Arelevance&page={pg}&pageSize=48")
            except Blocked: raise
            except Exception: break
            if r.status_code != 200: break
            pages += 1; new = 0
            for b in r.text.split('<div class="product-item">')[1:]:
                m = re.search(r"onProductClickDataLayer\('([^']*)','([^']*)','([^']*)','([^']*)','([^']*)'", b)
                h = re.search(r'href="(/officedepotGuatemala/[^"]+/p/[^"]+)"', b)
                if not m or not h or m.group(1) in seen: continue
                seen.add(m.group(1)); new += 1
                pr = re.search(r'discountedPrice-grid[^"]*">\s*(Q[\d,]+)\.<span[^>]*>(\d+)', b)
                bf = re.search(r'beforePrice-grid[^"]*">\s*(Q[\d,]+)\.<span[^>]*>(\d+)', b)
                price = money(pr.group(1) + "." + pr.group(2)) if pr else money(m.group(5))
                title = html.unescape(m.group(2))
                it = item(store, title, urljoin(base, h.group(1)), price, money(bf.group(1) + "." + bf.group(2)) if bf else None,
                          m.group(4) or None, m.group(1), f'id="item-agotado{m.group(1)}"' not in b, image=card_photo(base, b))
                if it: out.append(it)
            if new == 0: break
    return out, f"páginas de categoría SAP Hybris (48/pág; {pages} páginas; el sitemap trae URLs viejas que dan 404)"

def silvergames(store):
    """Plataforma propia (no Shopify). /products.json daba 429; se leen las categorías del sitemap (HTML con precio) a 1 req/5 s."""
    F.delay = 10.0
    base = "https://silvergames.com.gt"
    cats = [u for u in sitemap_urls(f"{base}/sitemap.xml") if "/categorias/" in u or u.rstrip("/").endswith("/catalogo")]
    out, seen, nota = [], set(), ""
    for i, c in enumerate(cats):
        try: r = F.get(c)
        except Blocked as e:
            if not out: raise
            nota = f"; cortado por 429 tras {i} de {len(cats)} páginas"; break
        except Exception: continue
        if r.status_code != 200: continue
        for m in re.finditer(r'<li><a href="(/productos/[^"]+)">([^<]+)</a>\s*(?:&mdash;|—|-)\s*Q\s?([\d,]+(?:\.\d+)?)', r.text):
            u = urljoin(base, m.group(1))
            if u in seen: continue
            seen.add(u)
            it = item(store, html.unescape(m.group(2)), u, money(m.group(3)), image=card_photo(base, m.group()))
            if it: out.append(it)
    return out, f"categorías HTML del sitemap ({len(cats)} páginas, 1 req/10 s{nota})"

WIZARD_CATS = ["laptops", "complementos-pc", "complementos-pc/tarjetas-de-video", "complementos-pc/fuentes-de-poder",
               "unidades-de-almacenamiento", "gaming", "accesorios/monitores", "accesorios/mouse", "accesorios/teclados", "audio/audifonos-audio", "accesorios/audifonos", "complementos-pc/memorias-ram", "reloj", "tablet", "celulares", "redes", "audio/bocinas", "accesorios/webcams"]
def woo_html(store, base, cats):
    """WooCommerce por HTML de categorías (/cat/page/N/) cuando la Store API responde 429."""
    out, seen, pages, nota = [], set(), 0, ""
    F.set_delay(8.0)
    for c in cats:
        if nota: break
        for pg in range(1, 40):
            if pages >= 100:
                nota = "; cortado por límite de páginas"
                break
            try: r = F.get(f"{base}/{c}/" + (f"page/{pg}/" if pg > 1 else ""))
            except Blocked:
                if not out: raise
                nota = f"; cortado por 429 tras {pages} páginas"; break
            except Exception: break
            if r.status_code != 200: break
            pages += 1; new = 0
            for b in re.split(r'<div class="[^"]*\btype-product\b', r.text)[1:]:
                m = re.search(r'class="wd-entities-title"><a href="([^"]+)">([^<]+)</a>', b) or re.search(r'woocommerce-loop-product__link" href="([^"]+)".*?<h2[^>]*>([^<]+)</h2>', b, re.S)
                if not m or m.group(1) in seen: continue
                seen.add(m.group(1)); new += 1
                pb = re.search(r'<span class="price">(.*?)</span>\s*(?:</span>\s*)*(?:</div>|<div)', b, re.S)
                pb = pb.group(1) if pb else b[:6000]
                ins = re.search(r"<ins[^>]*>.*?<bdi>(.*?)</bdi>", pb, re.S); dl = re.search(r"<del[^>]*>.*?<bdi>(.*?)</bdi>", pb, re.S)
                one = re.search(r"<bdi>(.*?)</bdi>", pb, re.S)
                cl = lambda x: re.sub(r"<[^>]+>|&[a-z#0-9]+;", "", x)
                price = money(cl(ins.group(1))) if ins else (money(cl(one.group(1))) if one else None)
                pid = re.search(r'data-id="(\d+)"', b)
                it = item(store, html.unescape(m.group(2)), m.group(1), price, money(cl(dl.group(1))) if dl else None, None,
                          pid.group(1) if pid else None, "outofstock" not in b[:400],
                          categorize(m.group(2)) or (categorize(c.replace("-", " ").replace("/", " ")) if c.startswith(("laptops", "complementos", "unidades")) else None), image=card_photo(base, b))
                if it: out.append(it)
            if new == 0 or f"/{c}/page/{pg + 1}/" not in r.text: break
    return out, f"WooCommerce HTML de categorías ({pages} páginas, 1 req/8 s; la Store API responde 429{nota})"

def techmania(store, base="https://www.techmaniagt.com"):
    """TechManía GT (Wix headless): catalogo.html se arma en JS desde /data.json (un solo GET, ~20 ítems).
    price=[min,max] por variante -> se usa el mínimo; los 'En camino' no traen precio (Consultar) y se omiten.
    No hay fichas propias: la URL es catalogo.html#p-<ref>, que abre el detalle del producto."""
    d = F.get(f"{base}/data.json").json()
    out, sin_precio = [], 0
    for i in d.get("items", []):
        name, specs, cond = (i.get("name") or "").strip(), (i.get("specs") or "").strip(), (i.get("cond") or "").strip()
        pr = i.get("price") or []
        price = money(min(pr)) if pr else None
        if i.get("st") != "ok" or not price: sin_precio += 1; continue
        full = f"{name} · {specs}" if specs else name
        if cond and not re.match(r"^sellad", cond, re.I): full += f" ({'Open Box' if re.match(r'^open', cond, re.I) else cond})"
        cat = "laptop" if i.get("cat") == "Laptops" else (categorize(f"{name} {specs}") or ("apple" if i.get("cat") == "Apple" else None))
        it = item(store, full, f"{base}/catalogo.html#p-{i.get('id')}", price, None, name.split()[0] if name else None,
                  i.get("id"), True, cat, image=[i.get(k) for k in ("image", "img", "photo", "images", "imageUrl")])
        if it: out.append(it)
    return out, f"JSON /data.json del catálogo (actualizado {d.get('updated')}; {sin_precio} 'en camino' sin precio omitidos)"

def odoo(store, base, categories=()):
    from bs4 import BeautifulSoup
    out = []
    for path in ["shop"] + [f"shop/category/{cid}" for cid in categories]:
        for page in range(1, 16):
            r = F.get(f"{base}/{path}" + (f"/page/{page}" if page > 1 else ""))
            soup = BeautifulSoup(r.text, "html.parser")
            for block in soup.select("form[itemtype$=Product]"):
                a = block.select_one("[itemprop=url][href]")
                name = block.select_one("[itemprop=name]")
                price = block.select_one("[itemprop=price]")
                currency = block.select_one("[itemprop=priceCurrency]")
                if not (a and name and price and currency and currency.text.strip() == "GTQ"):
                    continue
                it = item(store, name.get_text(strip=True), urljoin(base, a["href"]), money(price.text),
                          image=card_photo(base, str(block)))
                if it:
                    out.append(it)
            if not soup.select_one(f'a[href*="/page/{page+1}"]'):
                break
    return out, "Odoo, catálogo público en GTQ"


def featured(store, base, selector, title_css, price_css, image_css, path="/"):
    """Productos destacados con precio en quetzales y enlace individual."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(F.get(base + path).content.decode("utf-8", "replace"), "html.parser")
    out = []
    for block in soup.select(selector):
        link = block if block.name == "a" else block.select_one("a[href]")
        name = block.select_one(title_css)
        price = block.select_one(price_css)
        img = block.select_one(image_css)
        if not (link and link.get("href") and name and price and img):
            continue
        match = re.search(r"Q\s*([\d,.]+)", price.get_text(" ", strip=True))
        if not match:
            continue
        title = img.get("alt") if name == img else name.get_text(" ", strip=True)
        if not title:
            continue
        it = item(store, title, urljoin(base, link["href"]), money(match.group(1)), image=card_photo(base, str(img)))
        if it and it["image"]:
            out.append(it)
    return out, "Productos destacados de portada en GTQ"


STORES = {
 "DCI Tech":     lambda s: shopify(s, "https://shop.dcitech.com.gt"),
 "PCI Guatemala": lambda s: shopify(s, "https://pcigt.com"),
 "La Electrónica": lambda s: shopify(s, "https://laelectronica.com.gt"),
 "Tiendas TS":   lambda s: woocommerce(s, "https://tiendasts.com.gt"),
 "Romiplus":     lambda s: odoo(s, "https://www.romiplus.com"),
 "Todotek":      lambda s: odoo(s, "https://www.todotek.com.gt"),
 "IMEQMO":       lambda s: odoo(s, "https://www.imeqmo.com", (372, 58, 53, 66, 8)),
 "Nexotech GT":  lambda s: featured(s, "https://nexotechgt.com", "article.bm-banner",
                                   ".bm-producto img", ".bm-ahora", ".bm-producto img"),
 "Mercado Tecnológico": lambda s: featured(s, "https://mercadotecnologico.com.gt", "a.ins-tile__product-link",
                                         ".ins-tile__product-name", ".ins-tile__product-current-price", "img"),
 "Izzy":         lambda s: featured(s, "https://izzy.com.gt", "article", "h3 a", "span.tabular-nums", "img",
                                   "/categoria/tecnologia"),
 "Siman GT":     lambda s: vtex(s, "https://gt.siman.com"),
 "Cemaco":       lambda s: vtex(s, "https://www.cemaco.com"),
 "Steren GT":    lambda s: magento(s, "https://www.steren.com.gt", STEREN_CATS, "/{c}"),
 "Click":        lambda s: shopify(s, "https://click.gt"),
 "iShop":        lambda s: shopify(s, "https://ishop.gt"),
 "Tienda Xiaomi": lambda s: shopify(s, "https://xiaomistore.com.gt"),
 "Walmart":      lambda s: vtex(s, "https://www.walmart.com.gt", ("13/107", "13/108", "13/109", "13/110", "13/111", "13/819", "13/822", "13/843", "13/956")),
    "Maxi Despensa": lambda s: vtex(s, "https://www.maxidespensa.com.gt", ("13/107", "13/108", "13/109", "13/110", "13/111", "13/819", "13/822", "13/843", "13/956")),
 "Elektra":      lambda s: vtex(s, "https://www.elektra.com.gt", ("8", "28", "123/33", "123/127", "123/129", "473/474", "367")),
 "Max":          lambda s: nextjs_categories(s, "https://www.max.com.gt", MAX_CATS),
 "Tecnofacil":   lambda s: nextjs_categories(s, "https://www.tecnofacil.com.gt", TF_CATS),
 "Intelaf":      lambda s: sitemap_jsonld(s, "https://www.intelaf.com/sitemap.xml",
                    lambda u: "/precios_stock_detallado/" in u and (re.match(INTELAF_PREFIX, u.rsplit("/", 1)[1].split("-")[0] or "") or re.match(r"reloj-(?!arg|lam)", u.rsplit("/", 1)[1])),   # reloj-* = smartwatches/bands (arg/lam son relojes de pared)
                    max_pages=650, refresh_hours=20),
# DESACTIVADA 15-dic-2026 (bloquea siempre, pedido de Boss): "Kemik":        lambda s: itemlist_listing(s, "https://www.kemik.gt", "https://www.kemik.gt/sitemap-category.xml?page=1", KEMIK_CAT_RX),
 "Pacifiko":     lambda s: opencart_listing(s, "https://www.pacifiko.com"),
 "Spirit":       lambda s: spirit(s, "https://spiritcomputacion.com"),
 "Claro":        lambda s: claro(s, "https://www.claro.com.gt"),
# DESACTIVADA 15-dic-2026 (bloquea siempre, pedido de Boss): "Curacao":      curacao,
 "Samsung":      lambda s: magento(s, "https://shop.samsung.com/latin/cac/gt", SAMSUNG_CATS, "/shop/{c}.html?product_list_limit=36&p={pg}"),
 "Tera":         lambda s: shopify(s, "https://www.tera.com.gt"),
 "Fons":         lambda s: shopify(s, "https://www.fons.gt"),
 "XD Videogames": lambda s: woocommerce(s, "https://xdvideogames.com"),
 "Macrosistemas": lambda s: woocommerce(s, "https://www.macrosistemas.com"),
 "DigitalPC":    lambda s: woocommerce(s, "https://digitalpc.com.gt"),
 "Office Depot": lambda s: hybris_listing(s, "https://www.officedepot.com.gt"),
# DESACTIVADA 15-dic-2026 (bloquea siempre, pedido de Boss): "SilverGames":  silvergames,
 "Wizard":       lambda s: woo_html(s, "https://wizardcomputacion.com.gt", WIZARD_CATS),   # wizard-gt.com falla el TLS; la tienda vigente es wizardcomputacion.com.gt
 "Rech Gamer":   rech,
 "Techmania":    techmania,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS productos(id INTEGER PRIMARY KEY, tienda TEXT, url TEXT UNIQUE, titulo TEXT, marca TEXT, sku TEXT,
  categoria TEXT, precio REAL, compare_at REAL, disponible INTEGER, primera_vez TEXT, actualizado TEXT);
CREATE TABLE IF NOT EXISTS historial(id INTEGER PRIMARY KEY, producto_id INTEGER REFERENCES productos(id), precio REAL,
  compare_at REAL, disponible INTEGER, ts TEXT);
CREATE INDEX IF NOT EXISTS ix_hist ON historial(producto_id, ts);
CREATE TABLE IF NOT EXISTS corridas(id INTEGER PRIMARY KEY, tienda TEXT, estado TEXT, metodo TEXT, productos INTEGER,
  detalle TEXT, inicio TEXT, fin TEXT);
"""
def now(): return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

def save(db, items):
    ts = now()
    for it in items:
        cur = db.execute("SELECT id, precio, compare_at, disponible FROM productos WHERE url=?", (it["url"],)).fetchone()
        av = None if it["available"] is None else int(it["available"])
        if cur:
            pid = cur[0]
            db.execute("UPDATE productos SET titulo=?,marca=?,sku=?,categoria=?,precio=?,compare_at=?,disponible=?,actualizado=? WHERE id=?",
                       (it["title"], it["brand"], it["sku"], it["category"], it["price"], it["compare_at"], av, ts, pid))
            changed = (cur[1], cur[2], cur[3]) != (it["price"], it["compare_at"], av)
        else:
            pid = db.execute("INSERT INTO productos(tienda,url,titulo,marca,sku,categoria,precio,compare_at,disponible,primera_vez,actualizado) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (it["store"], it["url"], it["title"], it["brand"], it["sku"], it["category"], it["price"], it["compare_at"], av, ts, ts)).lastrowid
            changed = True
        if changed:
            db.execute("INSERT INTO historial(producto_id,precio,compare_at,disponible,ts) VALUES(?,?,?,?,?)", (pid, it["price"], it["compare_at"], av, ts))
    db.commit()

def run_store(name):
    t0 = now(); start = time.time()
    _tl.f = Fetcher()
    try:
        items, method = STORES[name](name)
        state = "parcial" if method.startswith("Parcial:") or "cortado por" in method else "ok"
        return name, t0, start, state, method, list({i["url"]: i for i in items}.values()), ""
    except Blocked as e: return name, t0, start, "bloqueada", "", [], str(e)
    except Exception as e: return name, t0, start, "error", "", [], f"{type(e).__name__}: {e}"

def main(names):
    db = sqlite3.connect(DB, timeout=60); db.executescript(SCHEMA)
    names = names or list(STORES); T = time.time()
    with ThreadPoolExecutor(max_workers=len(names)) as ex:   # una tienda por hilo; cada hilo ~1 req/s a su tienda
        for fut in as_completed([ex.submit(run_store, n) for n in names]):
            name, t0, start, state, method, items, det = fut.result()
            try:
                if items: save(db, items)
            except Exception as e:
                db.rollback(); state, det = "error", f"al guardar: {type(e).__name__}: {e}"
            db.execute("INSERT INTO corridas(tienda,estado,metodo,productos,detalle,inicio,fin) VALUES(?,?,?,?,?,?,?)", (name, state, method, len(items), det, t0, now()))
            db.commit()
            print(f"== {name}: {state} | {method} | {len(items)} productos | {det} | {time.time()-start:.0f}s", flush=True)
    print(f"TOTAL {time.time()-T:.0f}s", flush=True)
if __name__ == "__main__":
    main(sys.argv[1:])
