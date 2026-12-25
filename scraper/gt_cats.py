"""Clasificación común del catálogo y las alertas."""
import html
import re
import unicodedata

# ---------- celulares ----------
ALLOW_ACC = re.compile(r"buds|earbud|earphone|airpods|earpods|aud[ií]fono|auricular|headset|headphone|\bwatch|smart ?band|\bband\b|galaxy fit|free ?clip|free ?arc|\bipad\b|macbook")
PHONE_CORE = re.compile(
    r"\biphone\b|galaxy ?[sazmf] ?\d{1,3}\b|galaxy z? ?(fold|flip)|\bsm-[asmfgz]\d{3}|redmi\s+(note\s*)?\d|redmi\s+[ac]\d|redmi\s+turbo|"
    r"\bpoco\s*[a-z]?\d|xiaomi\s+(mix|\d{2})|red ?magic|moto(rola)?\s*(g|e)\s?(\d|power|play|stylus|fast|pure|fusion)|"
    r"moto(rola)?\s*(edge|razr|one\b|signature|thinkphone)|pixel ?\d{1,2}[a-z]?\b|honor\s*(x\d|magic\s?\d|\d{2,3}\b|win\b|power\d?\b|play\d)|"
    r"oppo\s*(a\d|reno|find)|vivo\s*[yvxt]\d|realme\s*(c\d|gt|\d{2}|note|narzo)|tecno\s*(spark|camon|pova|pop)|infinix|zte\s*(blade|nubia|a\d)|"
    r"nokia\s*[cg]?\d|blackview|ulefone|cubot|nubia|alcatel|unnecto|oukitel|doogee|umidigi|rugone|nothing phone|cmf phone|oneplus\s*(\d|nord|open)|"
    r"xperia|huawei\s*(pura|nova|mate\s?\d|p\d{2}|enjoy)|tcl\s*\d{2,3}\s*(se|pro|5g|nxt)")
PHONE_GENERIC = re.compile(r"celular|smartphone|tel[eé]fono\s*(m[oó]vil|inteligente|celular)|liberado\s*5g")
FOR_PHONE = re.compile(r"\b(para|for|compatible|compatibles)\b")

def is_phone(t):
    """True si el texto es un celular. Audífonos/relojes/iPad/MacBook NO son celulares (Galaxy Buds, Moto Buds, Galaxy Watch...)."""
    t = (t or "").lower()
    m = PHONE_CORE.search(t)
    if m:
        if ALLOW_ACC.search(t):
            # accesorio "para iPhone/Galaxy S.." -> no es celular; paquete celular + buds -> sí es celular
            return not FOR_PHONE.search(t[:m.start()])
        return True
    return bool(PHONE_GENERIC.search(t)) and not ALLOW_ACC.search(t)

CATEGORIES = [
    ("laptops_mac", "Laptops y Mac"),
    ("componentes", "Componentes PC"),
    ("ram", "RAM y Almacenamiento"),
    ("monitores", "Monitores"),
    ("consolas", "Consolas y Gaming"),
    ("perifericos", "Periféricos"),
    ("audio", "Audio"),
    ("wearables", "Wearables"),
    ("celulares_tablets", "Celulares y Tablets"),
    ("redes", "Redes y Smart Home"),
    ("otros", "Cámaras y Otros"),
]
LABELS = dict(CATEGORIES)
LEGACY = {
    "laptop": "laptops_mac", "mac": "laptops_mac", "consola": "consolas", "handheld": "consolas",
    "audifonos": "audio", "wearable": "wearables", "celular": "celulares_tablets", "tablet": "celulares_tablets",
    "teclado": "perifericos", "mouse": "perifericos", "monitor": "monitores", "ssd": "ram",
    "gpu": "componentes", "cpu": "componentes", "mobo": "componentes", "psu": "componentes",
}

JUNK = re.compile(
    r"\b(?:sofa|sillon|portavasos|procesador de alimentos|food processor|backpack|laptop bag|sleeve|dock|"
    r"strike ?pack|precision rings|adventure pack|carrying case|all-in-one case|almohadillas)\b|"
    r"\botterbox\b|\b(?:protective|phone|rugged|silicone|clear|magsafe|leather) case\b|"
    r"\b(plans?|planes|cuotas?|pospago|postpago|al mes|mensual|recarga|gift ?cards?|tarjeta de regalo|"
    r"repuestos?|replacement|suscripcion|subscription|membresia|winfun|juguete|mochilas?|fundas?|maletin|carcasa|"
    r"estuche(?! de carga)|cover|screen protector|protector|mica|cargador|charger|adaptador|adapter|soporte|correa|strap|watch band|titanium band|earpads?|toner|tinta)\b|"
    r"^(?:cables?|base para|vidrio templado|bateria para|porta laptop)\b|\bcase (?:para|for|iphone|galaxy)|\b(?:iphone|phone|tablet|ipad|laptop) case\b"
)
PLATFORM = r"(?:ps[45]|playstation(?:\s*[45])?|xbox|nintendo(?: switch)?|nsw)"
GAME = re.compile(
    rf"\b(?:plataforma (?:para visualizacion|{PLATFORM})|steelbook|code in box|base game|"
    r"game of the year|goty|videojuego|video game|juego para|control ultimate edition)\b"
)
CONTROLLER = re.compile(
    r"\b(?:controllers?|gamepads?|joysticks?|mandos?|dualsense|dualshock|joy[ -]?con|horipad|"
    r"8bitdo|pdp|nacon|hori|powera|control (?:inalambrico|gaming|con cable|ps[45]|xbox|nintendo))\b"
)
CONSOLE = re.compile(
    r"\b(?:consola|console|steam ?deck|rog (?:xbox )?ally|legion go|msi claw|playstation portal)\b"
)
MODEL = re.compile(
    r"^(?:(?:sony|microsoft) )?(?:ps[45]|playstation ?[45]|xbox(?: series [xs]| one)?|"
    r"nintendo switch|switch (?:oled|lite|2))\b"
    r"(?:$|\s*(?:\+|(?:slim|pro|oled|lite|2|digital|disc|standard|bundle|edicion digital|\d+ ?[gt]b)\b))"
)
RULES = [
    ("audio", r"\baudio (?:mixer|interface)\b"),
    ("perifericos", r"\bcapture card\b|\bhandbrake\b"),
    ("otros", r"\be[ -]?(?:book )?reader\b|development kit"),
    ("laptops_mac", r"surface (?:pro|laptop)|acer aspire|lenovo slim|elitebook|probook|macbook|\bimac|mac (mini|studio|pro)|laptops?|notebook|chromebook|ultrabook|ideapad|vivobook|thinkpad|omnibook"),
    ("consolas", r"\bhandheld\b"),
    ("componentes", r"\bdesktop\b|\b(?:b[56]|x[68]|z[67])\d{2}m?\b|expansion card|(?:pc|atx|tower) case|gabinete|mini[ -]?pc|pc (gamer|gaming|de escritorio)|gaming pc|computadora (?:de escritorio|.*\baio\b)|all.in.one|todo en uno|optiplex|prebuilt|\baio pc"),
    ("wearables", r"g-shock|timex|smart ?watch|smart ?band|smartwach|(?:apple|galaxy|pixel|redmi|xiaomi|huawei|honor|oneplus|oppo|moto|realme) watch|\bwatch (?:gt|fit|ultra|se|series)|galaxy fit|fitness tracker|(?:mi|huawei|honor|redmi|xiaomi) band|fitbit|amazfit|reloj(?:es)? inteligente|pulsera inteligente|garmin|whoop"),
    ("audio", r"consola (?:de audio|\d+ canales)|audifono|auricular|headset|headphone|earbud|earphone|buds|airpods|earpods|in-ear|over-ear|diadema gamer|\biem\b|free ?clip|free ?arc|\bw[fh]-\w+|quietcomfort|soundcore|blackshark|arctis|bocina|parlante|altavoz|speaker|sound ?bar|barra de sonido|microfono|microphone"),
    ("perifericos", r"teclado|keyboard|keychron|kinesis|mouse|raton|mx master|mx anywhere|web ?cam|camara web|alfombrilla"),
    ("monitores", r"(?<!camera )(?<!baby )\bmonitor(?:es|s)?\b|ultrawide"),
    ("celulares_tablets", r"\btablets?\b|\bipad|galaxy tab|matepad|redmi pad|xiaomi pad|\bphone\b|\btelefono movil"),
    ("redes", r"router|switch (?:poe|administrable|no administrable)|\bmesh\b|access point|punto de acceso|repetidor|extensor wifi|smart ?home|casa inteligente|alexa|echo (dot|show)|smart (plug|bulb)|(?:network|ethernet|gigabit) switch|switch(?:es)? (?:de red|tp|ethernet|gigabit|\d+ ?(?:port|puerto))"),
    ("otros", r"e-?reader|esp32|camara|camera|gopro|\bdrones?\b|proyector|projector|impresora|printer|televisor|\b(?:smart ?)?tv\b|\bhdtv\b"),
    ("componentes", r"mother ?board|tarjeta madre|placa (madre|base)|tarjeta (de )?(video|grafica)|graphics card|\b(gpu|cpu|psu)\b|fuente (de )?(poder|alimentacion)|power supply|gabinete|(?:pc|atx|tower) case|case (?:atx|gamer|pc)|cooler|disipador|enfriamiento liquido"),
    ("ram", r"\b(?:ssd|nvme|hdd|ram|ddr[345]|so-?dimm|dimm|sdxc)\b|\dgb (?:ram|ddr)|m\.2|disco (?:duro|solido)|hard (?:disk|drive)|micro ?sd|memorias? (?:usb|sd|flash)|usb (?:flash|drive|memory)|flash drive|pendrive|unidad de estado solido"),
    ("componentes", r"procesador|processor|\brtx ?\d|\bgtx\b|radeon|ryzen|core (?:i[3579]|ultra)|computadora"),
]
RULES = [(cat, re.compile(rx)) for cat, rx in RULES]


def _fold(text):
    return unicodedata.normalize("NFKD", html.unescape(text or "").lower()).encode("ascii", "ignore").decode().strip()


def detect_condition(title: str, store: str = "", url: str = "") -> str:
    t = _fold(title)
    if re.search(r"refurb|renewed|restored|recertif|reacondicion|renovad|open[ -]?box|caja abierta|factory reconditioned", t):
        return "refurbished"
    if re.search(r"\b(used|usad[oa]s?|pre-?owned|semi[ -]?nuev[oa]s?|segunda mano|exhibicion|like new|grade [abc]|grado [abc])\b", t):
        return "usado"
    if _fold(store) in ("compumayoristas", "compumayoristas xela") and not re.search(r"\b(?:nuev|sellad)[oa]s?\b", t):
        return "refurbished"
    return "nuevo"


def categorize(text, fallback=None):
    t = _fold(text)
    if not t or JUNK.search(t):
        return None
    main = re.split(r"\b(?:para|for|compatible (?:con|with))\b", t)[0]
    # Una plataforma en el título no basta para identificar hardware.
    if CONTROLLER.search(main) or re.match(r"control para (?:ps|playstation|xbox|nintendo)", t):
        return "consolas"
    if CONSOLE.search(main) and not re.search(r"consola (?:de audio|\d+ canales)", main):
        return "consolas"
    if MODEL.search(main.strip()) or (MODEL.fullmatch(main.split(" - ")[0]) and "bundle" in main):
        return "consolas"
    if GAME.search(t):
        return None
    # El nombre del producto prevalece sobre las especificaciones y accesorios incluidos.
    if re.search(r"\b(?:sodimm|so-dimm|(?:laptop|desktop) memory|ram kit|kit de memoria)\b", main) and not re.search(r"ryzen|core i|motherboard", main):
        return "ram"
    if re.match(r"^(?:disco duro|memoria (?:usb|ram)|ssd|nvme|hdd|ram|micro ?sd)\b", main):
        return "ram"
    if re.match(r"^(?:web ?cam|camara web)\b", main):
        return "perifericos"
    if is_phone(main):
        return "celulares_tablets"
    if re.match(r"^(?:camara|camera)\b", main):
        return "otros"
    if re.search(r"\b(?:headset|headphones?|earbuds?)\b", main) and not re.search(r"laptop|macbook", main):
        return "audio"
    if re.search(r"\bportatil\b.*(?:\bci[3579]|ryzen|windows|w11|intel)", main):
        return "laptops_mac"
    for cat, rx in RULES:
        if rx.search(main):
            return cat
    # No rescatar juegos con la categoría histórica durante el rebuild.
    if re.search(rf"\b{PLATFORM}\b", t):
        return None
    if re.search(r"\b(?:edition|edicion|european version)\b", t) and fallback in ("consolas", "consola", "handheld"):
        return None
    fallback = LEGACY.get(fallback, fallback)
    return fallback if fallback in LABELS else None
