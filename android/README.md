# Cazaofertas Android 1.0.0

Cliente Kotlin y Jetpack Compose para Android 8 o posterior. Paquete gt.caza.ofertas, código de versión 1. Compilar en android/ con JDK 17, SDK 35 y Gradle Wrapper 8.9.

    ./gradlew testDebugUnitTest assembleDebug bundleRelease

La prueba usa ../docs/data/deals.json como copia de la fuente pública. Robolectric simula una pantalla de 412 × 915 dp y omite descargas de imágenes en las pruebas. Las pruebas de caché, campos y costes usan datos sintéticos. La compilación CI no utiliza secretos de firma.

La app consulta únicamente el catálogo de GitHub Pages para los precios. Las imágenes HTTPS se solicitan a los servidores indicados en ese catálogo, que reciben las peticiones de red. Ver en tienda abre el navegador. Sin cuentas ni analítica. Los favoritos y la selección de hasta tres comparaciones se guardan por URL en preferencias privadas. Una oferta ausente de la última descarga no se muestra aunque siga marcada.

El último corte es relativo a la fecha de generación del catálogo. No equivale a stock en tiempo real. El historial muestra los cambios disponibles en spark. El coste se estima mediante (precio + envío y seguro) × (1 + DAI/100) × (1 + IVA/100) × cambio. No sustituye una cotización.

El APK debug de CI utiliza certificado de prueba efímero. Si otra compilación tiene certificado distinto, Android exigirá desinstalar antes de instalarla, lo que borra los datos locales. El bundle release sale sin firma. Conservar claves fuera del repositorio y confirmar el ID definitivo antes de publicar. No se incluye distribución a tiendas.
