# Cazaofertas Cloud

Ofertas de tecnología (Guatemala + EE.UU.) con historial real de precios, catálogo web en GitHub Pages y alertas por Telegram. Todo gratis: GitHub Actions + GitHub Pages + API de bots de Telegram. Sin APIs pagadas.

## Qué hace
- `scraper/run.py` consulta tiendas de Guatemala, fuentes RSS de Estados Unidos y búsquedas públicas de Amazon US para los objetivos PC/Mac.
- Las fuentes de Guatemala incluyen Siman GT, Cemaco, Steren GT, IMEQMO, DCI Tech, PCI Guatemala, La Electrónica, Tiendas TS, Romiplus, Todotek, Nexotech GT, Mercado Tecnológico e Izzy. La cobertura depende de las páginas públicas de cada tienda. Algunas solo publican una selección de productos destacados.
- En Estados Unidos se consultan Slickdeals, DealNews, TechBargains, CamelCamelCamel, Ben’s Bargains, 9to5Toys, TechRadar, Tom’s Hardware, Android Authority, Tom’s Guide y 9to5Google. En los artículos con precio explícito, el enlace lleva a la publicación y se indica la fuente cuando el titular no identifica al vendedor.
- Guarda el historial en `data/precios_history.json` (sembrado con el historial real de `scraper-gt/precios.db` hasta el 19-dic-2026 y `scraper-us/precios_us.db`). Solo se guardan cambios de precio.
- Una oferta requiere al menos 10% de descuento frente a la mediana de dos o más precios anteriores. Con menos historial se usa el precio anterior publicado por la tienda. En Guatemala se descartan descuentos publicados de 65% o más. Para el historial y las referencias de EE.UU. se mantienen los controles de caídas atípicas.
- El catálogo en `docs/index.html` lee `docs/data/deals.json`. Guatemala usa quetzales y Estados Unidos usa dólares. La vista Todas ordena ambas regiones juntas en cuadrícula y tabla. Los precios se muestran en su moneda original y se comparan en quetzales.
- Al migrar el historial, el scraper recupera las fotos ya publicadas por URL exacta. Cada vez que vuelve a aparecer un producto con foto, se guarda la URL HTTPS en `images` dentro del historial. La lista de precios de cada producto conserva su formato. Si la foto falta o falla, se muestra una placa con texto.
- `notify_telegram.py` agrupa por región y categoría. Guarda silencio si no hay ofertas nuevas. El resumen `--digest` incluye hasta cinco ofertas por categoría en cada región. El catálogo y cada mensaje muestran la hora de actualización en Guatemala.

## Cómo comparar ofertas
- El índice distingue **Mínimo histórico** (al menos dos registros), **Bajada verificada** frente al historial propio y **Precio anterior publicado**. El gráfico muestra los últimos 24 cambios como máximo. Mínimo, promedio y máximo usan todos los registros disponibles, sin ponderar por días.
- El índice suma 0.8 puntos por punto de descuento (hasta 40), 30 por referencia histórica o 12 en los demás casos, 18 por mínimo y un punto por registro desde dos hasta seis. Para referencias publicadas resta 12 desde 40% y otros 8 desde 55%. Desde 60% resta 6 si no es mínimo. Se redondea y limita a 0–100. El índice solo ordena ofertas ya seleccionadas.
- **Puesto en GT** permite ajustar cambio, envío en dólares, DAI e IVA. El DAI se calcula sobre precio y envío. El IVA opcional del 12% incluye también el DAI en su base. Podés usar el total estimado en filtros y orden por precio. El ahorro siempre se convierte al cambio configurado.
- Usá filtros rápidos, rangos de precio y descuento, guardá favoritos o compará hasta tres ofertas. Podés compartir una oferta o la búsqueda. Los favoritos y ajustes se guardan en el navegador de cada persona. **Estado de fuentes** muestra la última actualización y los problemas por tienda.

## Reglas aplicadas
- El catálogo permite filtrar productos nuevos, reacondicionados y usados. Se excluyen planes, tarjetas de regalo, repuestos, Facebook Marketplace y Micro Center.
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

Las pruebas locales se ejecutan con `python3 -m unittest discover -s tests` y `node tests/test_landed.mjs`. El [informe de fuentes](AUDITORIA.md) detalla las peticiones reales y la cobertura de imágenes.

## Límites conocidos
- Newegg bloquea las peticiones directas (HTTP 403) desde servidores; sus ofertas solo entran si aparecen en los RSS de agregadores.
- GitHub desactiva los workflows programados de repos públicos tras 60 días sin actividad; el commit automático del historial normalmente cuenta como actividad.
