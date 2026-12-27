#!/usr/bin/env python3
"""Alertas de Cazaofertas por Telegram.

Lee TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID de variables de entorno (GitHub Secrets).
Nunca se escriben tokens en el código ni en el repo.

    python notify_telegram.py --dry-run
    El workflow guarda la reserva en Git antes de consumir el plan local.
    seen_alerts.json se conserva sin cambios como historial heredado.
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
MAX_ALERTS = 5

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
    # Conservar la oferta más barata por identificador dentro de esta corrida.
    unique = {}
    for d in data.get("deals", []):
        if LEGACY.get(d["category"], d["category"]) not in CAT_ORDER:
            continue
        if d.get("region", "GT") not in ("GT", "US"):
            continue
        if d["id"] not in unique or d["price"] < unique[d["id"]]["price"]:
            unique[d["id"]] = d
    new = [d for d in unique.values() if is_new(d, seen, now)]
    new.sort(key=lambda d: (0 if d.get("targets") else 1, -d.get("discount_pct", 0)))
    if not new:
        return [], []
    shown = new[:MAX_ALERTS]
    plural = "s" if len(new) != 1 else ""
    header = f"<b>Cazaofertas · {len(new)} oferta{plural} nueva{plural}</b>"
    note = f"… y {len(new) - MAX_ALERTS} más." if len(new) > MAX_ALERTS else ""
    return grouped_messages(data, shown, header, site_url, note=note), shown


def build_digest(data, site_url):
    deals = data.get("deals", [])
    header = f"<b>Cazaofertas · resumen diario</b>\n{len(deals)} ofertas del catálogo"
    return grouped_messages(data, deals, header, site_url, digest=True)


def send(token, chat_id, text):
    try:
        r = requests.post("https://api.telegram.org/bot{}/sendMessage".format(token),
                          json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=30)
        if r.status_code != 200 or r.json().get("ok") is not True:
            raise RuntimeError(f"Telegram no confirmó el envío (HTTP {r.status_code})")
    except (requests.RequestException, ValueError, AttributeError):
        # La URL de la excepción de requests incluye el token.
        raise RuntimeError("Telegram no confirmó el envío") from None


def reserve(data, previous, legacy, state, now, digest=False, site=""):
    """Only a new verified change since the preceding saved scrape can enter."""
    from collections import Counter
    ts = data["generated_at"]
    when = parse_dt(ts)
    if not when or not timedelta(0) <= now - when <= timedelta(hours=2):
        return None, {"expired": len(data["deals"])}
    if not state:
        state.update(cutover=ts, through=ts, confirmed={}, uncertain=[], suppressed={})
        state["suppressed"][ts] = {"baseline": len(data["deals"])}
        return None, state["suppressed"][ts]
    if when <= parse_dt(state["through"]):
        return None, {"already_processed": len(data["deals"])}
    if state.get("pending"):
        state["uncertain"].append(state.pop("pending"))
    prior_ok = previous.get("last_run") == state["through"]
    state["through"] = ts
    stores = {s["name"] for s in data["stores"] if s["status"] == "ok"}
    seen = {**legacy, **state["confirmed"]}
    blocked = {k for batch in state["uncertain"] for k in batch["prices"]}
    counts = Counter()
    rows = []
    ids = set()
    for d in sorted(data["deals"], key=lambda x: -x["discount_pct"]):
        k = d["id"]
        prior = previous["products"].get(k)
        if not prior_ok:
            reason = "gap"
        elif (LEGACY.get(d["category"], d["category"]) not in CAT_ORDER
              or d.get("region") not in ("GT", "US")):
            reason = "unsupported"
        elif k in ids or k in blocked:
            reason = "duplicate_or_uncertain"
        elif d["last_seen"] != ts or d["store"] not in stores or d.get("available") is not True:
            reason = "stale_or_unconfirmed"
        elif not prior or prior[3] != d.get("prev_price") or not prior[3] or prior[3] <= d["price"]:
            reason = "no_new_drop"
        elif (d.get("ref_basis") != "historial" or not d.get("ref_price")
              or not 0 < d["price"] <= 0.9 * d["ref_price"] or not d["url"].startswith("https://")):
            reason = "unverified"
        elif not is_new(d, seen, now):
            reason = "cooldown"
        elif len(rows) >= MAX_ALERTS:
            reason = "capacity"
        else:
            ids.add(k)
            rows.append(d)
            continue
        counts[reason] += 1
    # One atomic Telegram message. Overflow expires, never becomes a backlog.
    while rows:
        subset = dict(data, deals=rows)
        if digest:
            messages = build_digest(subset, site)
        else:
            messages, _ = build_alerts(subset, {}, now, site)
        if len(messages) == 1:
            state["pending"] = dict(at=ts, prices={d["id"]: d["price"] for d in rows})
            break
        rows.pop()
        counts["capacity"] += 1
    state["suppressed"][ts] = dict(counts)
    return (dict(at=ts, text=messages[0]) if rows else None), dict(counts)


def save(path, doc):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--deals", default=DEALS)
    ap.add_argument("--seen", default=SEEN)
    ap.add_argument("--state", default=os.path.join(ROOT, "data", "delivery.json"))
    ap.add_argument("--previous", default=os.path.join(ROOT, "data", "precios_history.json"))
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--prepare")
    mode.add_argument("--deliver")
    args = ap.parse_args(argv)
    now = datetime.now(GT)
    state = load_json(args.state, {})
    if args.deliver:
        if args.dry_run:
            ap.error("No combinar --deliver con --dry-run")
        plan = load_json(args.deliver, None)
        if not plan:
            print("Sin novedades elegibles.")
            return 0
        pending = state["pending"]
        if plan["at"] != pending["at"] or not timedelta(0) <= now - parse_dt(plan["at"]) <= timedelta(hours=2):
            raise RuntimeError("Reserva vencida o incorrecta")
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if not token or not chat:
            raise RuntimeError("Falta configuración de Telegram")
        os.replace(args.deliver, args.deliver + ".consumed")
        send(token, chat, plan["text"])
        for k, price in pending["prices"].items():
            state["confirmed"][k] = dict(price=price, sent=datetime.now(GT).isoformat(timespec="seconds"))
        del state["pending"]
        save(args.state, state)
        return 0
    if not args.dry_run and not args.prepare:
        ap.error("Usar --dry-run o reservar antes de enviar con --prepare")
    plan, reasons = reserve(load_json(args.deals, None), load_json(args.previous, None),
                            load_json(args.seen, None)["items"], state, now, args.digest,
                            os.environ.get("SITE_URL", "").strip())
    print("Suprimidas:", reasons)
    if args.dry_run:
        print(plan["text"] if plan else "Sin novedades elegibles.")
    else:
        save(args.state, state)
        save(args.prepare, plan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
