#!/usr/bin/env python3
"""Alertas de Cazaofertas por Telegram.

Lee TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID de variables de entorno (GitHub Secrets).
Nunca se escriben tokens en el código ni en el repo.

    python notify_telegram.py                 # alerta solo ofertas nuevas (silencio total si no hay nada nuevo)
    python notify_telegram.py --digest        # resumen diario: top 5 por categoría
    python notify_telegram.py --dry-run       # imprime los mensajes, no envía ni marca nada como enviado

Dedupe: data/seen_alerts.json guarda lo ya avisado. Una oferta ya avisada solo vuelve a salir si bajó
de precio, o si pasaron 7 días y sigue siendo oferta.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
DEALS = os.path.join(ROOT, "docs", "data", "deals.json")
SEEN = os.path.join(ROOT, "data", "seen_alerts.json")
GT = timezone(timedelta(hours=-6))
REPEAT_DAYS = 7
MAX_ALERTS = 25

CAT_ORDER = ["laptops_mac", "consolas", "componentes", "ram", "perifericos", "audifonos", "wearables"]
CAT_LABEL = {
    "laptops_mac": "Laptops / Mac", "consolas": "Consolas / Handhelds", "componentes": "Componentes PC",
    "ram": "RAM", "perifericos": "Periféricos", "audifonos": "Audífonos", "wearables": "Smartwatches / Bands",
}


def money(v, cur):
    if v is None:
        return "—"
    s = "Q{:,.2f}".format(v) if cur == "GTQ" else "US${:,.2f}".format(v)
    return s[:-3] if s.endswith(".00") else s


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def parse_dt(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=GT)
    except Exception:
        return None


def _norm(s):
    import re, unicodedata
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _prev_match(deal, seen):
    """Busca en lo enviado antes de la migración (claves prev:tienda|titulo)."""
    dt, ds = _norm(deal["title"]), _norm(deal["store"])
    for k, rec in seen.items():
        if not k.startswith("prev:"):
            continue
        rs, rt = _norm(rec.get("store", "")), _norm(rec.get("title", ""))
        if not rt:
            continue
        store_ok = rs.split(" ")[0] == ds.split(" ")[0] if rs and ds else False
        if store_ok and (rt == dt or (len(rt) > 25 and (dt.startswith(rt[:40]) or rt.startswith(dt[:40])))):
            return rec
    return None


def is_new(deal, seen, now) -> bool:
    rec = seen.get(deal["id"]) or _prev_match(deal, seen)
    if not rec:
        return True
    try:
        if float(deal["price"]) < float(rec.get("price", 0)) - 0.009:
            return True
    except Exception:
        pass
    sent = parse_dt(rec.get("sent"))
    if sent and now - sent >= timedelta(days=REPEAT_DAYS):
        return True
    return False


def line(d, n=None):
    e = html.escape
    prefix = "{}. ".format(n) if n else "• "
    out = [prefix + "<b>" + e(d["title"][:140]) + "</b>"]
    price = '<a href="{}">{}</a>'.format(e(d["url"], quote=True), money(d["price"], d["currency"]))
    ref = ""
    if d.get("ref_price"):
        label = "historial" if d.get("ref_basis") == "historial" else "antes publicado"
        ref = " (antes {}, {})".format(money(d["ref_price"], d["currency"]), label)
    disc = " · <b>-{:.0f}%</b>".format(d["discount_pct"]) if d.get("discount_pct") else ""
    out.append("   " + price + ref + disc)
    tags = " · 🎯 " + e(", ".join(d["targets"])) if d.get("targets") else ""
    out.append("   🏬 " + e(d["store"]) + " · " + e(d["category_label"]) + tags)
    out.append("   🔗 " + e(d["url"]))
    return "\n".join(out)


def store_warning(data) -> str:
    failed = [s["name"] + ("" if s.get("status") in ("error", "bloqueada") else " (parcial)") for s in data.get("stores", []) if s.get("status") != "ok"]
    if not failed:
        return ""
    return "\n\n⚠️ Tiendas con falla en esta corrida (sus datos viejos no se muestran como en vivo): " + html.escape(", ".join(failed))


def chunk(lines, header, footer="", limit=3900):
    msgs, cur = [], header
    for ln in lines:
        if len(cur) + len(ln) + 2 > limit:
            msgs.append(cur)
            cur = ""
        cur += ("\n\n" if cur else "") + ln
    if footer:
        if len(cur) + len(footer) > limit:
            msgs.append(cur)
            cur = ""
        cur += footer
    if cur.strip():
        msgs.append(cur)
    return msgs


def build_alerts(data, seen, now, site_url):
    new = [d for d in data.get("deals", []) if is_new(d, seen, now)]
    new.sort(key=lambda d: (0 if d.get("targets") else 1, -d.get("discount_pct", 0)))
    if not new:
        return [], []
    shown = new[:MAX_ALERTS]
    plural = "s" if len(new) != 1 else ""
    header = "🔥 <b>Cazaofertas: {} oferta{} nueva{}</b> · {}".format(len(new), plural, plural, html.escape(data.get("generated_at_gt", "")))
    footer = store_warning(data)
    if len(new) > MAX_ALERTS:
        footer = "\n\n… y {} más.".format(len(new) - MAX_ALERTS) + footer
    if site_url:
        footer += '\n\n📊 <a href="{}">Ver catálogo completo</a>'.format(html.escape(site_url, quote=True))
    return chunk([line(d) for d in shown], header, footer), new


def build_digest(data, site_url):
    deals = data.get("deals", [])
    lines = []
    for cat in CAT_ORDER:
        group = sorted([d for d in deals if d["category"] == cat], key=lambda d: -d.get("discount_pct", 0))[:5]
        if not group:
            lines.append("<b>{}</b>\n   Sin ofertas verificadas hoy.".format(CAT_LABEL[cat]))
            continue
        body = "\n".join(line(d, i + 1) for i, d in enumerate(group))
        note = "" if len(group) == 5 else "\n   (solo {} oferta{} real{} en esta categoría)".format(len(group), "s" if len(group) != 1 else "", "es" if len(group) != 1 else "")
        lines.append("<b>{}</b>\n{}{}".format(CAT_LABEL[cat], body, note))
    header = "☀️ <b>Cazaofertas · resumen diario</b> · {}\n{} ofertas verificadas".format(html.escape(data.get("generated_at_gt", "")), data.get("total_deals", 0))
    footer = store_warning(data)
    if site_url:
        footer += '\n\n📊 <a href="{}">Ver catálogo completo</a>'.format(html.escape(site_url, quote=True))
    return chunk(lines, header, footer)


def send(token, chat_id, text):
    r = requests.post("https://api.telegram.org/bot{}/sendMessage".format(token),
                      json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("Telegram HTTP {}: {}".format(r.status_code, r.text[:200].replace(token, "***")))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--deals", default=DEALS)
    ap.add_argument("--seen", default=SEEN)
    args = ap.parse_args(argv)

    data = load_json(args.deals, None)
    if data is None:
        print("No existe deals.json; nada que enviar.")
        return 1
    site_url = os.environ.get("SITE_URL", "").strip()
    now = datetime.now(GT)
    seen_doc = load_json(args.seen, {"items": {}})
    seen = seen_doc.setdefault("items", {})

    if args.digest:
        msgs, to_mark = build_digest(data, site_url), []
    else:
        msgs, to_mark = build_alerts(data, seen, now, site_url)
        if not msgs:
            print("Sin ofertas nuevas: no se envía nada (silencio).")
            return 0

    if args.dry_run:
        print("[dry-run] {} mensaje(s):\n".format(len(msgs)))
        for m in msgs:
            print(m)
            print("-" * 60)
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Faltan TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (GitHub Secrets). No se envió nada.")
        return 0
    for m in msgs:
        send(token, chat_id, m)
        time.sleep(1)
    if to_mark:
        for d in to_mark:
            seen[d["id"]] = {"price": d["price"], "currency": d["currency"], "title": d["title"][:120], "store": d["store"],
                             "sent": now.isoformat(timespec="seconds")}
        seen_doc["updated"] = now.isoformat(timespec="seconds")
        tmp = args.seen + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(seen_doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, args.seen)
    print("Enviados {} mensaje(s).".format(len(msgs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
