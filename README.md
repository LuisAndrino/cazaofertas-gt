# Cazaofertas Cloud

Ofertas de tecnología (Guatemala + EE.UU.) con historial real de precios, catálogo web en GitHub Pages y alertas por Telegram. Todo gratis: GitHub Actions + GitHub Pages + API de bots de Telegram. Sin APIs pagadas.

## Qué hace
- `scraper/run.py` consulta tiendas de Guatemala, fuentes RSS de Estados Unidos y búsquedas públicas de Amazon US para los objetivos PC/Mac.
- Las fuentes de Guatemala incluyen Siman GT, Cemaco, Steren GT, IMEQMO, DCI Tech, PCI Guatemala, La Electrónica, Tiendas TS, Romiplus, Todotek, Nexotech GT, Mercado Tecnológico e Izzy. La cobertura depende de las páginas públicas de cada tienda. Algunas solo publican una selección de productos destacados.
- En Estados Unidos se consultan Slickdeals, DealNews, TechBargains, CamelCamelCamel, Ben’s Bargains, 9to5Toys, TechRadar, Tom’s Hardware, Android Authority, Tom’s Guide y 9to5Google. En los artículos con precio explícito, el enlace lleva a la publicación y se indica la fuente cuando el titular no identifica al vendedor.
- Guarda el historial en `data/precios_history.json` (sembrado con el historial real de `scraper-gt/precios.db` hasta el 19-dic-2026 y `scraper-us/precios_us.db`). Solo se guardan cambios de precio.
- Una oferta verificada = precio actual al menos 10% bajo la mediana del historial propio del producto (mínimo 2 precios anteriores). Caídas de 70% o más, o de 50% o más nunca vistas antes, se descartan como posible error de precio. Para EE.UU. sin historial propio se usa el precio anterior publicado en la oferta, y se indica en la tarjeta.
- El catálogo en `docs/index.html` lee `docs/data/deals.json`. Guatemala usa quetzales y Estados Unidos usa dólares. La vista Todas mantiene las dos regiones separadas en cuadrícula y tabla.
- Al migrar el historial, el scraper recupera las fotos ya publicadas por URL exacta. Cada vez que vuelve a aparecer un producto con foto, se guarda la URL HTTPS en `images` dentro del historial. La lista de precios de cada producto conserva su formato. Si la foto falta o falla, se muestra una placa con texto.
- `notify_telegram.py` agrupa por región y categoría. Guarda silencio si no hay ofertas nuevas. El resumen `--digest` incluye hasta cinco ofertas por categoría en cada región. El catálogo y cada mensaje muestran la hora de actualización en Guatemala.

## Reglas aplicadas
- Se excluyen artículos usados o reacondicionados, planes, tarjetas de regalo y repuestos. También se excluyen Facebook Marketplace, Micro Center y las tiendas locales desactivadas.
- El catálogo incluye Laptops y Mac, Componentes PC, RAM y Almacenamiento, Monitores, Consolas y Gaming, Periféricos, Audio, Wearables, Celulares y Tablets, Redes y Smart Home, y Cámaras y Otros.
- RAM y Almacenamiento incluye SSD, NVMe, discos duros, microSD y memorias USB. Los mandos de videojuegos se agrupan con las consolas y las cámaras de seguridad con las demás cámaras.
- Objetivos destacados en el catálogo, como teclado mecánico gaming, combo 3 en 1 (CPU + motherboard + RAM, AM5/DDR5 o AM4/X3D), RTX 5070 bajo US$800, RTX 5070 Ti, MacBook Neo, Mac mini, Bose USB-C con cable.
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
python3 -m pip install -r requirements.txt
python3 scraper/run.py
python3 notify_telegram.py --dry-run
python3 notify_telegram.py --digest --dry-run
python3 -m http.server -d docs 8080
```

## Verificación

Las pruebas locales se ejecutan con `python3 -m unittest discover -s tests`. El [informe de fuentes](AUDITORIA.md) detalla las peticiones reales y la cobertura de imágenes.

## Límites conocidos
- Newegg bloquea las peticiones directas (HTTP 403) desde servidores; sus ofertas solo entran si aparecen en los RSS de agregadores.
- GitHub desactiva los workflows programados de repos públicos tras 60 días sin actividad; el commit automático del historial normalmente cuenta como actividad.
