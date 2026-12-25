# Pruebas de fuentes del 25 de diciembre de 2026

La cobertura cuenta productos con precio aceptados por el clasificador y con URL de imagen HTTPS. Se usaron muestras de una o más páginas, salvo las corridas indicadas. No se descargó cada foto. Un sitio puede bloquear su carga en el navegador. Las cifras describen las pruebas de esta fecha y no actualizan el estado de las fuentes del catálogo publicado.

## Guatemala

La prueba de WooCommerce devolvió 106 productos de CompuMayoristas y 11 de CompuMayoristas Xela. Ambas tiendas se clasifican por defecto como Refurbished, salvo condición explícita. El catálogo distingue Nuevo, Refurbished y Usado. Techmania conserva el texto de condición.

La misma prueba obtuvo 29 productos de Techmania, 121 de Claro y 94 de Tienda Xiaomi. Claro usa el par de precios de prepago cuando está disponible. Con menos de dos precios previos, se aceptan descuentos publicados en quetzales desde el 10 % hasta menos del 65 %. Con historial suficiente prevalece la mediana.

| Tienda incorporada | Fuente | Con foto / productos | Cobertura |
|---|---|---:|---:|
| Siman GT | VTEX | 27/27 | 100 % |
| Cemaco | VTEX | 58/58 | 100 % |
| Steren GT | Magento, primera página de cada categoría permitida | 167/167 | 100 % |
| IMEQMO | Odoo | 32/32 | 100 % |
| Romiplus | Odoo | 36/36 | 100 % |
| Todotek | Odoo | 23/23 | 100 % |
| DCI Tech | Shopify | 218/218 | 100 % |
| PCI Guatemala | Shopify | 32/32 | 100 % |
| La Electrónica | Shopify | 9/9 | 100 % |
| Tiendas TS | WooCommerce | 13/14 | 92.9 % |
| Nexotech GT | Destacados de portada | 12/12 | 100 % |
| Mercado Tecnológico | Destacados de portada | 2/2 | 100 % |
| Izzy | Categoría de tecnología | 11/11 | 100 % |

| Tiendas existentes | Con foto / productos | Cobertura |
|---|---|---:|
| Click, iShop | 1037/1037, 714/714 | 100 % |
| Spirit | 823/824 | 99.9 % |
| Claro, Rech Gamer, XD Videogames | 122/122, 74/74, 56/56 | 100 % |
| DigitalPC | 154/157 | 98.1 % |
| Pacifiko, muestra de diez categorías | 9419/9419 | 100 % |
| Max, Tecnofacil, Intelaf | 355/355, 21/21, 9/9 | 100 % |
| Fons, Tienda Xiaomi | 416/416, 94/94 | 100 % |
| Walmart, Maxi Despensa, Elektra | 46/46, 59/59, 41/41 | 100 % |
| Samsung, Office Depot, Wizard | 6/6, 40/40, 11/11 | 100 % |
| Macrosistemas | 367/398 | 92.2 % |
| Techmania | 0/12 | 0 % |
| Tera, primeras dos páginas | 200/200 | 100 % |

La corrida parcial de nueve tiendas con `run.py` tardó 139 segundos. Incluyó Steren GT, Click, iShop, Spirit, Claro, Rech Gamer, XD Videogames, DigitalPC y Tera. Tera devolvió HTTP 429 en la página 15. Después de esta prueba se modificó Shopify para conservar resultados parciales. Techmania entregó precios sin campo de foto. La duración del flujo completo queda sin medir.

### Candidatas que quedaron fuera

Los errores de conexión corresponden a los dominios probados. No confirman si existe otra URL oficial.

| Candidatas | Resultado observado |
|---|---|
| Electrónica Panamericana, Agencias Way, Macrocity GT, Tecnomundo | HTTP 403 |
| Tigo | Falló TLS en el subdominio de tienda y la portada respondió HTTP 403 |
| Distelsa, Dell GT | HTTP 404 en la ruta consultada |
| PriceSmart GT | La portada respondió, la consulta de tecnología agotó el tiempo de espera |
| Epsoltec, Compumax | HTTP 429 en portada |
| Compudigital, Movistar, Compuworking, PC Actual, CompuExpress, Jetstereo GT, Sears GT, TecnoMega, Compu Centro, Intelec, PC Digital, El Duende Mall, Compumarcas | Fallo TLS o certificado inválido |
| Gamers Arena GT, Computers1000, AllComputerGT, Compucenter, Yasteq, Computadoras para Todos, CompraBien | Portadas accesibles. No se verificó una extracción fiable de producto tecnológico, precio, foto y enlace individual |

## Estados Unidos

Slickdeals y Amazon incluyen búsquedas de equipos reacondicionados y de caja abierta. eBay Tech Deals respondió HTTP 200 con importes en GTQ. El scraper de EE. UU. omite esos importes y solo admite precios en USD.

| RSS incorporado | Con foto / entradas con precio | Cobertura |
|---|---:|---:|
| 9to5Toys | 2/2 | 100 % |
| 9to5Google | 1/1 | 100 % |
| TechRadar | 5/5 | 100 % |
| Tom’s Hardware | 1/1 | 100 % |
| Tom’s Guide | 1/1 | 100 % |
| Android Authority | 5/5 | 100 % |

Los enlaces editoriales abren el artículo de la oferta. Una entrada con un precio válido todavía debe cumplir las reglas de descuento para aparecer en el catálogo.

| Otras fuentes probadas | Resultado observado |
|---|---|
| DealNews Computers y Electronics, Ben’s Bargains | RSS con precios, ya integrados |
| Slickdeals portada, TechBargains | HTTP 403 en la prueba. Se mantienen como fuentes existentes |
| Woot Computers y Electronics, DealCatcher, Windows Central, PC Gamer, Android Central, iMore, Android Headlines, Laptop Mag, GamesRadar | HTTP 403 |
| r/buildapcsales, Android Police, XDA, Dealhack | HTTP 404 |
| r/laptopdeals | HTTP 429 |
| DealsPlus | Falló TLS |
| Dealmoon | Respuesta vacía |
| PCWorld, TechSpot, Engadget, 9to5Mac, MacRumors | Sin oferta individual elegible con precio de compra explícito en la muestra |
| ADSLZone | Cobertura española fuera del mercado solicitado |
