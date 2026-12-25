# Cazaofertas Cloud

Ofertas de tecnología (Guatemala + EE.UU.) con historial real de precios, catálogo web en GitHub Pages y alertas por Telegram. Todo gratis: GitHub Actions + GitHub Pages + API de bots de Telegram. Sin APIs pagadas.

## Qué hace
- `scraper/run.py` corre el scraper de tiendas de Guatemala (adaptado de `scraper-gt`), los RSS públicos de ofertas de EE.UU. (Slickdeals, DealNews, TechBargains, CamelCamelCamel, Ben`s Bargains) y búsquedas públicas de Amazon US para los objetivos PC/Mac.
- Guarda el historial en `data/precios_history.json` (sembrado con el historial real de `scraper-gt/precios.db` hasta el 19-dic-2026 y `scraper-us/precios_us.db`). Solo se guardan cambios de precio.
- Una oferta verificada = precio actual al menos 10% bajo la mediana del historial propio del producto (mínimo 2 precios anteriores). Caídas de 70% o más, o de 50% o más nunca vistas antes, se descartan como posible error de precio. Para EE.UU. sin historial propio se usa el precio anterior publicado en la oferta, y se indica en la tarjeta.
- Escribe `docs/data/deals.json`, que lee `docs/index.html` (catálogo oscuro, pensado para celular).
- `notify_telegram.py` avisa solo ofertas nuevas (silencio total si no hay nada nuevo). `--digest` manda el top 5 por categoría.

## Reglas aplicadas
- Sin celulares.
- Tiendas excluidas: Facebook Marketplace, Micro Center y tiendas locales desactivadas en el filtro.
- Categorías: Laptops / Mac, Consolas / Handhelds, Componentes PC, RAM, Periféricos, Audífonos de gama alta, Smartwatches y Smart Bands (estas últimas solo Xiaomi, Samsung, Fitbit y Huawei).
- Objetivos marcados con 🎯: teclado mecánico gaming, combo 3 en 1 (CPU + motherboard + RAM, AM5/DDR5 o AM4/X3D), RTX 5070 bajo US$800, RTX 5070 Ti, MacBook Neo, Mac mini, Bose USB-C con cable.
- Si una tienda falla, queda marcada en el catálogo y en el mensaje; sus precios viejos no se muestran como si fueran en vivo (solo se muestran productos vistos en los últimos 3 días).

## Puesta en marcha
1. Crear un repo en GitHub y subir esta carpeta a `main`.
2. Settings → Secrets and variables → Actions → New repository secret:
   - `TELEGRAM_BOT_TOKEN`: token del bot de Telegram (de @BotFather).
   - `TELEGRAM_CHAT_ID`: tu chat id.
3. Settings → Pages → Build and deployment → Source: **GitHub Actions**.
4. Settings → Actions → General → Workflow permissions: **Read and write permissions** (para que el workflow guarde el historial).
5. Actions → Cazaofertas → Run workflow.

Opcional: variable de repo `SITE_URL` con la URL de Pages, para que los mensajes de Telegram enlacen el catálogo.

## Horarios (hora de Guatemala)
- Scraper + alertas: 6 AM, 10 AM, 2 PM, 6 PM y 10 PM (`0 12,16,20,0,4 * * *` UTC).
- Resumen diario: 8:00 AM (`0 14 * * *` UTC).

## Local
```bash
pip install -r requirements.txt
python scraper/run.py
python notify_telegram.py --dry-run
python notify_telegram.py --digest --dry-run
python -m http.server -d docs 8080
```

## Límites conocidos
- Newegg bloquea las peticiones directas (HTTP 403) desde servidores; sus ofertas solo entran si aparecen en los RSS de agregadores.
- GitHub desactiva los workflows programados de repos públicos tras 60 días sin actividad; el commit automático del historial normalmente cuenta como actividad.
