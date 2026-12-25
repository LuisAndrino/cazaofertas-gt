#!/usr/bin/env python3
"""Cazaofertas Cloud: corre los scrapers, actualiza el historial real de precios y genera docs/data/deals.json.

Uso:
    python scraper/run.py                 # corrida completa (GT + EE.UU.)
    python scraper/run.py --stores Click Max   # solo algunas tiendas GT (pruebas)
    python scraper/run.py --no-us         # sin fuentes de EE.UU.
    python scraper/run.py --rebuild-only  # solo regenera deals.json desde el historial guardado

Todo es gratis: solo páginas públicas / RSS. Sin APIs pagadas, sin tokens.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import statistics
import sys
import time
import html as htmlmod
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone, date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

HIST_PATH = os.path.join(ROOT, "data", "precios_history.json")
WORK_DB = os.path.join(ROOT, "data", ".work.db")
DEALS_PATH = os.path.join(ROOT, "docs", "data", "deals.json")
GT_TZ = timezone(timedelta(hours=-6))

EXCLUDED_STORES = re.compile(r"cura[cç]ao|kemik|silver\s*games|micro\s*center|facebook|marketplace", re.I)

MIN_DROP_PCT = 10.0
MIN_PRIOR = 2
ERROR_DROP_PCT = 50.0
CRASH_DROP_PCT = 70.0
MAX_GTQ = 15000.0
MAX_USD = 3000.0
MIN_GTQ = 50.0
MIN_USD = 5.0
STALE_DAYS = 3          # producto no visto en una corrida exitosa hace > N días: no se muestra
NEW_HOURS = 24

CATEGORIES = [
    ("laptops_mac", "Laptops / Mac"),
    ("consolas", "Consolas / Handhelds"),
    ("componentes", "Componentes PC"),
    ("ram", "RAM"),
    ("perifericos", "Periféricos"),
    ("audifonos", "Audífonos"),
    ("wearables", "Smartwatches / Bands"),
]
CAT_LABEL = dict(CATEGORIES)


def now_gt() -> datetime:
    return datetime.now(GT_TZ)


def fold(s):
    import unicodedata
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


# ---------------------------------------------------------------- historial
def load_history() -> dict:
    with open(HIST_PATH, encoding="utf-8") as f:
        d = json.load(f)
    d.setdefault("products", {})
    d.setdefault("intelaf_pages", {})
    d.setdefault("stores", {})
    return d


def save_history(d: dict) -> None:
    tmp = HIST_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, HIST_PATH)


def build_work_db(hist: dict) -> None:
    """Reconstruye la BD SQLite temporal que usan las funciones incrementales del scraper GT (Intelaf, confirmación Pacifiko)."""
    if os.path.exists(WORK_DB):
        os.remove(WORK_DB)
    db = sqlite3.connect(WORK_DB)
    import scraper as gt
    db.executescript(gt.SCHEMA)
    db.execute("CREATE TABLE IF NOT EXISTS paginas(url TEXT PRIMARY KEY, tienda TEXT, lastmod TEXT, leido TEXT)")
    for url, p in hist["products"].items():
        if p[0].startswith("US: "):
            continue
        db.execute("INSERT OR IGNORE INTO productos(tienda,url,titulo,categoria,precio,compare_at,disponible,primera_vez,actualizado) VALUES(?,?,?,?,?,?,?,?,?)",
                   (p[0], url, p[1], p[2], p[3], p[4], p[5], p[6], p[7]))
    for url, (lm, rd) in hist["intelaf_pages"].items():
        db.execute("INSERT OR REPLACE INTO paginas VALUES(?,?,?,?)", (url, "Intelaf", lm, rd))
    db.commit()
    db.close()


def record(hist: dict, url: str, store: str, title: str, cat: str, price: float, compare, avail, currency: str, ts: str) -> None:
    P = hist["products"]
    day = ts[:10]
    price = round(float(price), 2)
    p = P.get(url)
    if p is None:
        P[url] = [store, title, cat, price, compare, None if avail is None else int(bool(avail)), day, ts, [[day, price]]]
        if currency == "USD":
            P[url].append("USD")
        return
    p[1] = title or p[1]
    p[2] = cat or p[2]
    p[3] = price
    p[4] = compare
    if avail is not None:
        p[5] = int(bool(avail))
    p[7] = ts
    if not p[8] or p[8][-1][1] != price:
        p[8].append([day, price])
    if len(p[8]) > 60:
        p[8] = p[8][-60:]


# ---------------------------------------------------------------- GT
def run_gt(hist: dict, only: list[str] | None, ts: str) -> list[dict]:
    import scraper as gt
    build_work_db(hist)
    names = [n for n in gt.STORES if not EXCLUDED_STORES.search(n)]
    if only:
        names = [n for n in names if n in only]
    statuses = []
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, len(names))) as ex:
        for fut in as_completed([ex.submit(gt.run_store, n) for n in names]):
            name, t0, start, state, method, items, det = fut.result()
            results[name] = (state, method, items, det, time.time() - start)
    db = sqlite3.connect(WORK_DB, timeout=60)
    for name in names:
        state, method, items, det, secs = results[name]
        items = [i for i in items if i and not EXCLUDED_STORES.search(i.get("store") or "")]
        if state == "ok" and not items:
            state, det = "error", (det + " | 0 productos (posible cambio de la tienda)").strip(" |")
        if state == "ok":
            try:
                gt.save(db, items)
            except Exception as e:
                state, det = "error", f"al guardar: {e}"
        for it in items if state == "ok" else []:
            record(hist, it["url"], name, it["title"], it["category"], it["price"], it.get("compare_at"), it.get("available"), "GTQ", ts)
        prev = hist["stores"].get(name, {})
        statuses.append({"name": name, "region": "GT", "status": state, "products": len(items) if state == "ok" else 0,
                         "detail": (det or method or "")[:200], "seconds": round(secs),
                         "last_ok": ts if state == "ok" else prev.get("last_ok")})
        print(f"== {name}: {state} | {len(items)} productos | {secs:.0f}s | {det}", flush=True)
    hist["intelaf_pages"] = {u: [lm, rd] for u, t, lm, rd in db.execute("SELECT url, tienda, lastmod, leido FROM paginas WHERE tienda='Intelaf'")}
    db.close()
    return statuses


# ---------------------------------------------------------------- EE.UU.
def run_us(hist: dict, ts: str) -> tuple[list[dict], dict]:
    """Fuentes RSS públicas de ofertas de EE.UU. Devuelve estados y metadatos por URL (precio de referencia publicado, tienda real)."""
    import scraper_us as us
    import gt_cats
    statuses, meta = [], {}
    for name, fn in us.SOURCES:
        t0 = time.time()
        try:
            raw, ok, total, err = fn()
        except Exception as e:
            raw, ok, total, err = [], 0, 1, [f"{type(e).__name__}: {e}"]
        kept = 0
        for r in raw:
            title = (r.get("titulo") or "").strip()
            price = r.get("precio")
            url = (r.get("url") or "").strip()
            store = (r.get("tienda") or "").strip() or name
            if not title or not url or not price or price <= 0:
                continue
            if EXCLUDED_STORES.search(store) or EXCLUDED_STORES.search(url):
                continue
            # "$35" de "Free Shipping ... on $35+" no es el precio del producto
            if re.search(r"on\s*\$\s*%s\s*\+" % re.escape(("%g" % price)), title) or re.search(r"\$\s*%s\s*\+" % re.escape(("%g" % price)), title):
                tp = us.precio_titulo(re.sub(r"\$\s*[\d,.]+\s*\+", " ", title))
                tp2 = [float(v.replace(",", "")) for v in re.findall(r"\$\s*([\d,]+(?:\.\d{1,2})?)(?!\+)", title)]
                if tp2:
                    tp = tp2[0]
                if tp and tp != price:
                    price = tp
                else:
                    continue
            if gt_cats.is_phone(title):
                continue
            cat, why = us.clasificar(title, price)
            if not cat:
                continue
            kept += 1
            label = f"US: {store}"
            record(hist, url, label, title, cat, price, r.get("ref"), None, "USD", ts)
            meta[url] = {"ref": r.get("ref"), "source": name}
        state = "ok" if ok == total and total else ("parcial" if ok else "error")
        prev = hist["stores"].get("US " + name, {})
        statuses.append({"name": f"{name} (RSS EE.UU.)", "region": "US", "status": state, "products": kept,
                         "detail": f"feeds {ok}/{total}" + (f"; {'; '.join(err)[:150]}" if err else ""),
                         "seconds": round(time.time() - t0), "last_ok": ts if state != "error" else prev.get("last_ok")})
        print(f"== US {name}: {state} feeds {ok}/{total} | {kept} en categoría | {time.time()-t0:.0f}s", flush=True)
    return statuses, meta


AMZ_QUERIES = [
    ("macbook neo", "macbook neo"),
    ("mac mini", "mac mini"),
    ("rtx 5070", "rtx 5070"),
    ("rtx 5070 ti", "rtx 5070 ti"),
    ("english mechanical gaming keyboard", "teclado mecanico ingles"),
    ("bose usb-c wired earbuds", "bose usb-c"),
    ("amd ryzen motherboard ddr5 combo", "combo am5"),
]


def run_amazon(hist: dict, ts: str) -> tuple[dict, dict]:
    """Búsqueda pública de Amazon US para los objetivos PC/Mac. Si Amazon responde con captcha o vacío, se marca como fallida."""
    import requests
    import gt_cats
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                      "Accept-Language": "en-US,en;q=0.9", "Accept": "text/html,application/xhtml+xml"})
    meta, kept, errors, ok = {}, 0, [], 0
    t0 = time.time()
    for q, _ in AMZ_QUERIES:
        try:
            r = s.get("https://www.amazon.com/s", params={"k": q}, timeout=30)
        except Exception as e:
            errors.append(f"{q}: {type(e).__name__}"); time.sleep(2); continue
        h = r.text
        if r.status_code != 200 or re.search(r"captcha|Robot Check", h[:20000], re.I):
            errors.append(f"{q}: HTTP {r.status_code} / captcha"); time.sleep(3); continue
        blocks = re.split(r'(?=<div[^>]+data-component-type="s-search-result")', h)[1:]
        if not blocks:
            errors.append(f"{q}: sin resultados legibles"); time.sleep(2); continue
        ok += 1
        for b in blocks:
            m = re.search(r'data-asin="([A-Z0-9]{10})"', b)
            if not m:
                continue
            asin = m.group(1)
            tm = re.search(r'<h2[^>]*aria-label="([^"]+)"', b) or re.search(r"<h2.*?<span[^>]*>(.*?)</span>", b, re.S)
            if not tm:
                continue
            title = htmlmod.unescape(re.sub(r"<[^>]+>", "", tm.group(1))).strip()
            prices = re.findall(r'a-offscreen">\s*\$([\d,]+(?:\.\d{2})?)', b)
            if not prices:
                continue
            price = float(prices[0].replace(",", ""))
            ref = None
            lm = re.search(r'(?:List Price|Typical price|Was Price|List):\s*</span>\s*<span class="a-offscreen">\$([\d,]+(?:\.\d{2})?)', b) or \
                 re.search(r'(?:List Price|Typical price|Was Price):\s*\$([\d,]+(?:\.\d{2})?)', b)
            if lm:
                v = float(lm.group(1).replace(",", ""))
                if v > price:
                    ref = v
            if re.search(r"renewed|refurbished|used|pre-owned", title, re.I) or gt_cats.is_phone(title):
                continue
            sponsored = "Sponsored" in b[:3000]
            url = f"https://www.amazon.com/dp/{asin}"
            record(hist, url, "US: Amazon", title, "amazon", price, ref, None, "USD", ts)
            meta[url] = {"ref": ref, "source": "amazon", "sponsored": sponsored}
            kept += 1
        time.sleep(2.5)
    total = len(AMZ_QUERIES)
    state = "ok" if ok == total else ("parcial" if ok else "error")
    prev = hist["stores"].get("US Amazon", {})
    st = {"name": "Amazon US (búsqueda)", "region": "US", "status": state, "products": kept,
          "detail": f"búsquedas {ok}/{total}" + (f"; {'; '.join(errors)[:150]}" if errors else ""),
          "seconds": round(time.time() - t0), "last_ok": ts if ok else prev.get("last_ok")}
    print(f"== Amazon US: {state} {ok}/{total} | {kept} productos", flush=True)
    return st, meta


# ---------------------------------------------------------------- clasificación de salida
RX_USED = re.compile(r"reacondicionad|refurb|renewed|renovad|recertificad|seminuev|semi\s*nuev|\busad[oa]\b|\bused\b|open\s*box|exhibicion|pre-?owned|caja\s*abierta", re.I)
RX_ACC = re.compile(r"funda|carcasa|estuche(?!\s*de\s*carga)|protector|\bmica\b|vidrio\s*templado|\bcables?\b|cargador|adaptador|soporte|mochila|maletin|"
                    r"\bcontrol\b|\bmando\b|gamepad|joystick|videojuego|\bjuego\b|amiibo|gift\s*card|tarjeta\s*de\s*regalo|mouse\s*pad|alfombrilla|"
                    r"\bplan\b|cuota|\bal\s*mes\b|teclado\s*para|case|cover|skin|dock|hub\b|repuesto|correa|strap", re.I)
RX_MAC = re.compile(r"macbook|\bimac\b|mac\s*mini|mac\s*studio", re.I)
RX_LAPTOP = re.compile(r"laptop|notebook|chromebook|ultrabook|portatil", re.I)
RX_LAPTOP_SPEC = re.compile(r'\bwin(dows)?\s*1\d|\bw11\b|\bssd\b|core\s*(i[3579]|ultra)|ryzen|\bsnapdragon\b|\bn\d{3}\b|celeron|pantalla|\b1[1-8](\.\d)?\s*(p\b|"|pulg)', re.I)
RX_NOT_LAPTOP = re.compile(r"bocina|parlante|speaker|altavoz|soundbar|barra de sonido|bateria portatil|power ?bank|cargador|impresora|proyector|disco duro|monitor|audifono|consola", re.I)
RX_CONSOLE = re.compile(r"\bps5\b|playstation\s*5|xbox\s*series|nintendo\s*switch|switch\s*2|steam\s*deck|rog\s*ally|legion\s*go|msi\s*claw|consola", re.I)
RX_GAME = re.compile(r"plataforma (para|de) ?visualiza|nombre de estilo|launch edition|steelbook|\((ps5|nsw|ps4)\)|\b(ps5|ps4|xbox one) edition\b|deluxe edition \(ps5|standard edition|\bgame of the year\b|edicion digital del juego", re.I)
RX_CONSOLE_JUNK = re.compile(r"headset|audifono|auricular|controller|control|mando|strike pack|paddle|charging|base de carga|stand|soporte|monitor|disco|tarjeta|keyboard|teclado|mouse|chair|silla|camera|camara|remote|media remote|portal(?!.*consola)|ps portal|volante|wheel|arcade stick|fight stick|grip|estuche|funda|case|skin|protector", re.I)
RX_CONSOLE_HW = re.compile(r"\bconsolas?\b|\bconsole\b|\bbundle\b|paquete|steam\s*deck|rog\s*ally|legion\s*go|msi\s*claw|handheld|switch\s*(2\s*)?(oled|lite)|^(nintendo switch( 2)?|playstation ?5|ps5|xbox series [xs])\b", re.I)
RX_NOT_CONSOLE = re.compile(r"stream deck|dvr|hikvision|sillon|sofa|mezcladora|reproductor remoto|dock|micro\s*sd|sdxc|protector|controller|control inalambrico|gamepad|fight stick|wheel|volante|mount|ventilador|cooling fan|expansion|cetra|audifono|auricular|headset|earbuds", re.I)
RX_CONSOLE_ACC = re.compile(r"\b(para|for)\s+(ps5|playstation|xbox|nintendo|switch)|dualsense|volante|headset\s*stand|charging\s*station|base\s*de\s*carga", re.I)
RX_KB = re.compile(r"teclado|keyboard|keychron|\bakko\b|nuphy", re.I)
RX_MECH = re.compile(r"mecanic|mechanical|keychron|gateron|cherry\s*mx|switch|blackwidow|huntsman|\bakko\b|royal\s*kludge|\brk\s*\d|gmmk|monsgeek|nuphy|optical|magneti", re.I)
RX_MOUSE = re.compile(r"\bmouse\b|raton|mx master|mx anywhere", re.I)
RX_SPANISH_LAYOUT = re.compile(r"espa[nñ]ol|spanish|\blatam\b|latino", re.I)
RX_GPU = re.compile(r"tarjeta\s*(de\s*)?(video|grafica)|graphics\s*card|\bgpu\b|\b(rtx|gtx)\s*\d{3,4}|radeon\s*rx\s*\d", re.I)
RX_CPU = re.compile(r"procesador|\bprocessor\b|\bcpu\b", re.I)
RX_MOBO = re.compile(r"motherboard|tarjeta\s*madre|placa\s*(madre|base)|\bmother\s*board\b|\b(b|x|a|z)\d{3}m?\b", re.I)
RX_SSD = re.compile(r"\bssd\b|\bnvme\b|disco\s*solido", re.I)
RX_PSU = re.compile(r"fuente\s*de\s*poder|power\s*supply|\bpsu\b", re.I)
RX_SYSTEM = re.compile(r"\blaptop\b|notebook|computadora|pc\s*gamer|\bdesktop\b|\bpc\b|prebuilt|gaming\s*pc|torre|windows|\bwin\s*1\d|\d\d(\.\d)?\s*(\"|''|pulg)", re.I)


def out_category(db_cat: str, title: str) -> str | None:
    import gt_cats
    t = fold(title)
    if not t or RX_USED.search(t):
        return None
    if gt_cats.is_phone(t) or db_cat == "celular":
        return None
    if re.search(r"wi-?fi card|wireless card|tarjeta wifi|adaptador", t) and not re.search(r"\blaptop\b.*\bssd\b", t):
        return None
    t_self = re.split(r"compatible|compatibles|\bfor\b|\bpara\b", t)[0]
    if (RX_SSD.search(t) or re.search(r"disco duro|hard drive|\bhdd\b", t)) and not re.search(r"laptop|notebook|macbook|handheld|claw|steam\s*deck|rog\s*ally|legion\s*go|\bw11\b|windows 1", t_self):
        return "componentes"
    if RX_MAC.search(t):
        return None if re.search(r"funda|case|sleeve|hub|adaptador|soporte|stand", t) else "laptops_mac"
    if gt_cats.is_strap(t):
        return None
    if db_cat == "wearable" or gt_cats.is_wearable(t):
        return "wearables" if gt_cats.is_wearable(t) else None
    if db_cat == "audifonos" or gt_cats.is_highend_audio(t):
        if re.search(r"redmi buds", t) and "pro" not in t:
            return None
        return "audifonos" if gt_cats.is_highend_audio(t) else None
    if RX_ACC.search(t) and not RX_CONSOLE.search(t):
        return None
    if gt_cats.is_ram_module(t) or db_cat == "ram":
        if RX_GAME.search(t) or re.search(r"playstation|nintendo|xbox", t):
            return None
        return "ram" if gt_cats.is_ram_module(t) else None
    if db_cat in ("consola", "handheld") or RX_CONSOLE.search(t) or re.search(r"handheld|msi\s*claw", t):
        if RX_GAME.search(t) or RX_CONSOLE_JUNK.search(t):
            return None
        if RX_SSD.search(t) and not re.search(r"handheld|claw|steam\s*deck|rog\s*ally|legion\s*go|consola|console", t):
            return "componentes"
        if RX_CONSOLE.search(t) and RX_CONSOLE_HW.search(t) and not RX_CONSOLE_ACC.search(t) and not RX_NOT_CONSOLE.search(t) and not re.search(r"videojuego|\bjuego\b|sofa|sillon|mueble", t):
            return "consolas"
        return None
    if re.search(r"bocina|parlante|speaker|altavoz|soundbar|barra de sonido|power ?bank|impresora|proyector|procesador de alimentos|licuadora|cafetera", t):
        return None
    if re.search(r"gaming pc|\bomen 45l|desktop computer|computadora de escritorio|mini laptop for kids|netbook for", t) and not RX_MAC.search(t):
        return None
    if re.search(r"smart ?watch(es)? for (women|men)|smartwatch for (women|men)", t):
        return None
    if re.search(r"keycaps?|teclas de repuesto|wrist rest|reposamunecas", t):
        return None
    if re.search(r"vivobook|omnibook|ideapad|thinkpad|aspire|zenbook", t) and re.search(r"\bw11\b|windows|\d+\s*gb\s*ram", t):
        return "laptops_mac"
    if RX_SSD.search(t) and not re.search(r"laptop|notebook|\bw11\b|windows", t):
        return "componentes" if not re.search(r"expansion card", t) else None
    if re.search(r"\bdesktop\b|computadora de escritorio|\btorre\b|all[- ]in[- ]one|\baio\b", t) and not RX_MAC.search(t):
        return None

    is_laptop = bool((RX_LAPTOP.search(t) or re.search(r"copilot\+? ?pc|aspire|vivobook|ideapad|thinkpad|omnibook|zenbook|chromebook", t)) and RX_LAPTOP_SPEC.search(t) and not RX_NOT_LAPTOP.search(t)) or \
        bool(db_cat in ("laptop", "teclado", "componentes") and RX_LAPTOP_SPEC.search(t) and re.search(r"\bwin(dows)?\s*1\d|\bw11\b", t) and not RX_NOT_LAPTOP.search(t))
    if is_laptop:
        return "laptops_mac"
    if RX_KB.search(t):
        if RX_MECH.search(t) and not RX_SPANISH_LAYOUT.search(t):
            return "perifericos"
        return None
    if db_cat == "mouse" or RX_MOUSE.search(t):
        return "perifericos" if not re.search(r"mouse ?pad", t) else None
    if db_cat == "laptop" or RX_LAPTOP.search(t):
        return None
    if db_cat in ("componentes", "amazon") or RX_GPU.search(t):
        if RX_SYSTEM.search(t) and not re.search(r"\bcombo\b", t):
            return None
        if RX_GPU.search(t) or RX_CPU.search(t) or RX_MOBO.search(t) or RX_SSD.search(t) or RX_PSU.search(t) or "combo" in t:
            return "componentes"
    return None


def clean_title(title: str) -> str:
    t = htmlmod.unescape(title or "")
    t = re.sub(r"\s*\(\$[\d,.]+\)\s*$", "", t)
    t = re.sub(r"\s*\$[\d,.]+(\s*(w/|with) coupon)?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*\(\d+% off\)\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*\|\s*Plataforma.*$", "", t)
    t = re.sub(r"\s*\$\s*[\d,.]+\s*(\+.*|@.*|-.*)?$", "", t)
    t = re.sub(r"\s*[-|]?\s*Nombre de estilo.*$", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -|,")
    return t[:220]


def targets_for(title: str, price: float, currency: str) -> list[str]:
    t = fold(title)
    out = []
    if RX_KB.search(t) and not RX_MOUSE.search(t) and RX_MECH.search(t) and not RX_SPANISH_LAYOUT.search(t) and re.search(r"gam|gaming|gamer|rog|logitech g|razer|corsair|hyperx|redragon|keychron|akko|nuphy|steelseries", t):
        out.append("Teclado mecánico gaming")
    has_cpu = bool(re.search(r"ryzen|procesador|cpu", t))
    has_mb = bool(re.search(r"motherboard|tarjeta madre|placa|\b[abx]\d{3}m?\b", t))
    has_ram = bool(re.search(r"ddr[45]|\bram\b|\d+\s*gb\s*(ddr|memoria)", t))
    if ("combo" in t or "kit" in t or "bundle" in t) and has_cpu and has_mb and has_ram and not RX_SYSTEM.search(t.replace("pc", "")):
        if re.search(r"am5|ddr5", t) or re.search(r"am4|x3d", t):
            out.append("Combo 3 en 1")
    if re.search(r"rtx\s*5070(?!\s*ti)", t) and not RX_SYSTEM.search(t):
        if currency == "USD" and price < 800:
            out.append("RTX 5070 < US$800")
        elif currency == "GTQ":
            out.append("RTX 5070")
    if re.search(r"rtx\s*5070\s*ti", t) and not RX_SYSTEM.search(t):
        out.append("RTX 5070 Ti")
    if "macbook neo" in t:
        out.append("MacBook Neo")
    if re.search(r"mac\s*mini", t):
        out.append("Mac mini")
    if "bose" in t and re.search(r"usb-?c", t) and re.search(r"wired|cable|alambric|con cable", t):
        out.append("Bose USB-C con cable")
    return out


# ---------------------------------------------------------------- deals
def parse_dt(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=GT_TZ)
        return d
    except Exception:
        try:
            return datetime.fromisoformat(str(s)[:10]).replace(tzinfo=GT_TZ)
        except Exception:
            return None


def evaluate(url: str, p: list, meta: dict, now: datetime) -> dict | None:
    store, title, db_cat, price, compare, avail, first, last, hist = p[:9]
    currency = p[9] if len(p) > 9 else ("USD" if store.startswith("US: ") else "GTQ")
    if price is None or price <= 0 or avail == 0:
        return None
    if EXCLUDED_STORES.search(store or ""):
        return None
    if currency == "USD" and price and re.search(r"\$\s*%s\s*\+" % re.escape("%g" % float(price)), title or ""):
        tp2 = [float(v.replace(",", "")) for v in re.findall(r"\$\s*([\d,]+(?:\.\d{1,2})?)(?!\+)", title or "")]
        if tp2 and tp2[0] < price:
            price = tp2[0]
        else:
            return None
    cat = out_category(db_cat or "", title or "")
    if not cat:
        return None
    if currency == "GTQ" and not (MIN_GTQ <= price <= MAX_GTQ):
        return None
    if currency == "USD" and not (MIN_USD <= price <= MAX_USD):
        return None
    last_dt = parse_dt(last)
    if last_dt and (now - last_dt) > timedelta(days=STALE_DAYS):
        return None
    prices = [h[1] for h in hist if h and h[1]]
    # precios anteriores al precio vigente
    prior = prices[:-1] if prices and prices[-1] == price else prices
    ref = None
    basis = None
    if len(prior) >= MIN_PRIOR:
        ref = statistics.median(prior)
        basis = "historial"
    m = meta.get(url) or {}
    pub_ref = m.get("ref") or (compare if currency == "USD" else None)
    if ref is None and currency == "USD" and pub_ref and pub_ref > price:
        ref = float(pub_ref)
        basis = "precio anterior publicado"
    targets = targets_for(title or "", float(price), currency)
    drop = 0.0
    if ref and ref > 0:
        drop = 100.0 * (ref - price) / ref
    # Precio que ya se había visto antes y que no es un mínimo nuevo: precio recurrente (Pacifiko alterna entre 2 precios), no es bajada.
    recurring = any(abs(x - price) <= 0.03 * price for x in prior) and not (prior and price < min(prior) * 0.97)
    if recurring:
        return None
    possible_error = False
    if drop >= CRASH_DROP_PCT or (drop >= ERROR_DROP_PCT and not any(abs(x - price) / max(price, 1) <= 0.02 for x in prior)):
        possible_error = True
    is_drop = ref is not None and drop >= MIN_DROP_PCT and not possible_error
    # objetivos: solo si hay una razón de precio (bajada real, o umbral RTX 5070 < US$800)
    target_ok = bool(targets) and (is_drop or "RTX 5070 < US$800" in targets or (basis == "precio anterior publicado" and drop >= MIN_DROP_PCT))
    if not is_drop and not target_ok:
        return None
    prev = prior[-1] if prior else None
    first_dt = parse_dt(first)
    new_today = bool(prior) and prior[-1] > price and last_dt is not None and (now - last_dt) < timedelta(hours=NEW_HOURS) and \
        len(hist) >= 2 and hist[-1][0] == (last_dt.astimezone(GT_TZ).date().isoformat() if last_dt else "")
    return {
        "id": url,
        "title": clean_title(title),
        "store": store[4:] if store.startswith("US: ") else store,
        "region": "US" if currency == "USD" else "GT",
        "category": cat,
        "category_label": CAT_LABEL[cat],
        "price": round(float(price), 2),
        "currency": currency,
        "ref_price": round(float(ref), 2) if ref else None,
        "ref_basis": basis,
        "prev_price": round(float(prev), 2) if prev else None,
        "discount_pct": round(drop, 1) if ref else 0.0,
        "savings": round(float(ref - price), 2) if ref else 0.0,
        "url": url,
        "targets": targets,
        "new_today": bool(new_today),
        "first_seen": first,
        "last_seen": last,
        "history_points": len(hist),
    }


def build_deals(hist: dict, statuses: list[dict], meta: dict, generated: str) -> dict:
    now = parse_dt(generated) or now_gt()
    deals = []
    for url, p in hist["products"].items():
        try:
            d = evaluate(url, p, meta, now)
        except Exception:
            d = None
        if d:
            deals.append(d)
    # dedupe mismo producto misma tienda
    best = {}
    for d in deals:
        k = (d["store"].lower(), re.sub(r"\W+", " ", fold(d["title"])).strip())
        if k not in best or d["discount_pct"] > best[k]["discount_pct"]:
            best[k] = d
    deals = sorted(best.values(), key=lambda d: (-d["discount_pct"], d["price"]))
    failed = [s["name"] for s in statuses if s["status"] not in ("ok",)]
    biggest = max((d for d in deals), key=lambda d: d["discount_pct"], default=None)
    return {
        "generated_at": generated,
        "generated_at_gt": (parse_dt(generated) or now_gt()).astimezone(GT_TZ).strftime("%d/%m/%Y %H:%M") + " GT",
        "total_deals": len(deals),
        "biggest_discount": {"pct": biggest["discount_pct"], "title": biggest["title"], "store": biggest["store"]} if biggest else None,
        "stores": statuses,
        "stores_checked": len(statuses),
        "stores_ok": sum(1 for s in statuses if s["status"] == "ok"),
        "stores_failed": failed,
        "categories": [{"id": c, "label": l} for c, l in CATEGORIES],
        "rules": {
            "deal": "Precio actual al menos 10% bajo la mediana del historial propio del producto (mín. 2 precios anteriores). EE.UU. sin historial: precio anterior publicado en la oferta.",
            "excluded_stores": ["Facebook Marketplace", "Micro Center"],
            "excluded": ["celulares"],
        },
        "deals": deals,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stores", nargs="*", help="solo estas tiendas GT")
    ap.add_argument("--no-us", action="store_true")
    ap.add_argument("--no-gt", action="store_true")
    ap.add_argument("--rebuild-only", action="store_true")
    args = ap.parse_args(argv)
    t0 = time.time()
    hist = load_history()
    ts = now_gt().isoformat(timespec="seconds")
    statuses = []
    meta = {}
    meta_path = os.path.join(ROOT, "data", ".us_meta.json")
    if not args.rebuild_only:
        if not args.no_gt:
            statuses += run_gt(hist, args.stores, ts)
        if not args.no_us and not args.stores:
            st_us, m1 = run_us(hist, ts)
            st_amz, m2 = run_amazon(hist, ts)
            statuses += st_us + [st_amz]
            meta = {**m1, **m2}
            json.dump(meta, open(meta_path, "w"), ensure_ascii=False)
        # tiendas no corridas conservan su último estado conocido
        done = {s["name"] for s in statuses}
        for name, s in hist.get("stores", {}).items():
            if name not in done and (args.stores or args.no_us or args.no_gt):
                statuses.append(s)
        for s in statuses:
            hist["stores"][s["name"]] = s
        hist["last_run"] = ts
        save_history(hist)
    else:
        statuses = list(hist.get("stores", {}).values())
        if os.path.exists(meta_path):
            meta = json.load(open(meta_path))
        ts = hist.get("last_run") or ts
    deals = build_deals(hist, statuses, meta, ts)
    os.makedirs(os.path.dirname(DEALS_PATH), exist_ok=True)
    with open(DEALS_PATH, "w", encoding="utf-8") as f:
        json.dump(deals, f, ensure_ascii=False, indent=1)
    if os.path.exists(WORK_DB):
        os.remove(WORK_DB)
    print(f"deals.json: {deals['total_deals']} ofertas verificadas | tiendas ok {deals['stores_ok']}/{deals['stores_checked']} | fallidas: {deals['stores_failed']} | {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
