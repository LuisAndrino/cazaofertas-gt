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

from scraper.gt_cats import LABELS as CAT_LABEL, LEGACY

ROOT = os.path.dirname(os.path.abspath(__file__))
DEALS = os.path.join(ROOT, "docs", "data", "deals.json")
SEEN = os.path.join(ROOT, "data", "seen_alerts.json")
GT = timezone(timedelta(hours=-6))
REPEAT_DAYS = 7
MAX_ALERTS = 25

CAT_ORDER = list(CAT_LABEL)
MONTHS = "ene feb mar abr may jun jul ago sep oct nov dic".split()


def updated(data):
    dt = parse_dt(data.get("generated_at"))
    if dt is None:
        try:
            dt = datetime.strptime(data["generated_at_gt"], "%d/%m/%Y %H:%M GT").replace(tzinfo=GT)
        except (KeyError, ValueError, TypeError):
            return "Actualizado: fecha no disponible"
    dt = dt.astimezone(GT)
    return (f"Actualizado: {dt.day} {MONTHS[dt.month-1]} {dt.year}, "
            f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'} GT")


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
    disc = " · <b>-{:.0f}%</b>".format(d.get("discount_pct") or 0)
    out.append("   " + e(d["store"][:90]) + " · " + price + ref + disc)
    if d.get("targets"):
        out.append("   " + e(", ".join(d["targets"])[:160]))
    return "\n".join(out)


def store_warning(data) -> str:
    failed = [s["name"] + ("" if s.get("status") in ("error", "bloqueada") else " (parcial)") for s in data.get("stores", []) if s.get("status") != "ok"]
    if not failed:
        return ""
    return "Fuentes con fallas o resultados parciales: " + html.escape(", ".join(failed))


def grouped_messages(data, deals, header, site_url, digest=False, note=""):
    groups = {}
    for d in deals:
        cat = LEGACY.get(d["category"], d["category"])
        region = d.get("region") or ("US" if d["currency"] == "USD" else "GT")
        groups.setdefault((region, cat), []).append(d)

    footer = "\n\n" + updated(data)
    messages = []
    current = header
    for region, country in (("GT", "Guatemala"), ("US", "Estados Unidos")):
        for cat in CAT_ORDER:
            group = groups.get((region, cat), [])
            if digest:
                group = sorted(group, key=lambda d: -d.get("discount_pct", 0))[:5]
            heading = f"<b>{country} — {CAT_LABEL[cat]}</b>\n"
            for i, deal in enumerate(group):
                body = line(deal, i + 1 if digest else None)
                part = ("\n\n" + heading if not i else "\n") + body
                if len(current + part + footer) > 4096:
                    messages.append(current + footer)
                    current = header
                    part = "\n\n" + heading + body
                if len(current + part + footer) > 4096:
                    raise ValueError("Enlace demasiado largo para un mensaje de Telegram")
                current += part
    link = f'<a href="{html.escape(site_url, quote=True)}">Ver catálogo completo</a>' if site_url else ""
    for extra in (note, store_warning(data), link):
        if not extra:
            continue
        if len(current + "\n\n" + extra + footer) > 4096:
            messages.append(current + footer)
            current = header
        current += "\n\n" + extra
    messages.append(current + footer)
    if any(len(msg) > 4096 for msg in messages):
        raise ValueError("Aviso demasiado largo para Telegram")
    return messages


def build_alerts(data, seen, now, site_url):
    new = [d for d in data.get("deals", []) if is_new(d, seen, now)]
    new.sort(key=lambda d: (0 if d.get("targets") else 1, -d.get("discount_pct", 0)))
    if not new:
        return [], []
    shown = new[:MAX_ALERTS]
    plural = "s" if len(new) != 1 else ""
    header = f"<b>Cazaofertas · {len(new)} oferta{plural} nueva{plural}</b>"
    note = f"… y {len(new) - MAX_ALERTS} más." if len(new) > MAX_ALERTS else ""
    return grouped_messages(data, shown, header, site_url, note=note), new


def build_digest(data, site_url):
    deals = data.get("deals", [])
    header = f"<b>Cazaofertas · resumen diario</b>\n{len(deals)} ofertas verificadas"
    return grouped_messages(data, deals, header, site_url, digest=True)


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
