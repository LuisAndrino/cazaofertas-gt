"""Reglas compartidas (scraper.py y prefiltro.py) para celulares / audífonos gama alta / wearables / RAM.
Todo opera sobre texto en minúsculas (con o sin acentos). Regla del usuario (12-dic-2026): NO celulares;
SÍ audífonos TWS/cableados de gama alta, smart bands/smartwatches y RAM."""
import re

# ---------- celulares (se excluyen) ----------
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

# ---------- audífonos de gama alta (TWS o cableados) ----------
AUDIO_KW = re.compile(r"aud[ií]fono|auricular|headset|headphone|earbud|earphone|buds|in-?ear|over-?ear|diadema|\biem\b")
AUDIO_MODEL = re.compile(
    r"galaxy ?buds|moto ?buds|motorola buds|free ?buds|free ?clip|free ?arc|airpods|earpods|powerbeats|beats\s*(studio|solo|flex|fit|pill|pro)|studio buds|"
    r"\bw[fh]-[a-z0-9]+|\bult ?wear|quietcomfort|\bqc ?(ultra|45|35|se)\b|nothing ear|\bear ?\((a|\d)\)|cmf buds|xiaomi buds|redmi buds\s*(\d+\s*)?pro|"
    r"soundcore|liberty ?\d|momentum|jbl\s*(tour|live|quantum|endurance|reflect|club|vibe)|pixel buds|oppo enco|oneplus buds|honor (earbuds|choice)|"
    r"arctis|blackshark|kraken|barracuda|cloud (ii|iii|alpha|stinger|flight|mix|core)|astro a\d|inzone|audio[- ]technica|\bath-[a-z0-9]+|beyerdynamic|sennheiser|shure|"
    r"hesh|crusher")
AUDIO_BRAND = re.compile(
    r"sony|bose|sennheiser|beats|jbl|nothing|cmf|xiaomi|redmi|soundcore|anker|audio[- ]?technica|shure|beyerdynamic|hyperx|logitech|steelseries|razer|marshall|"
    r"skullcandy|huawei|samsung|galaxy|motorola|moto\b|apple|honor|oppo|oneplus|google|pixel|jabra|akg|corsair|turtle beach|astro|bang|b&o|bowers|plantronics|\bpoly\b|epos")
AUDIO_ACC = re.compile(
    r"(?<!charging )\bcase\b(?! de carga)|\b(cover|skin|sleeve|replacement|adapter|adaptador|stand|hook|hanger|mount|holder|dac|amp|amplifier|vr|walkie|radios?|"
    r"earrings?|ear ?tips?|ear ?pads?|cushions?|splitter|truck|drivers?)\b|compatible|"
    r"\b(for|para)\s+(apple|samsung|sony|bose|iphone|galaxy|airpods|pixel|motorola|beats|jbl)\b")
def is_highend_audio(t):
    t = (t or "").lower()
    if AUDIO_ACC.search(t): return False
    if AUDIO_MODEL.search(t): return True
    return bool(AUDIO_KW.search(t) and AUDIO_BRAND.search(t))

# ---------- smart bands / smartwatches ----------
WEAR_KW = re.compile(
    r"smart ?band|\bmi ?(smart )?band|huawei band|honor band|galaxy fit|smart ?watch|smartwach|galaxy watch|huawei watch|honor (magic )?watch|apple watch|xiaomi watch|"
    r"redmi watch|moto watch|amazfit|fitbit|pixel watch|oneplus watch|oppo watch|realme watch|relojes? inteligentes?|pulsera inteligente|fit band|"
    r"\bwatch (gt|fit|ultra|se|d2?)\b|forerunner|fenix ?\d|garmin\s*(venu|vivo|instinct|epix|lily|enduro)|\bvenu ?\d|vivoactive|ticwatch|whoop|polar\s*(pacer|vantage|grit|ignite)|suunto|haylou\s*(watch|solar|rs\d|ls\d)")
WEAR_BRAND = re.compile(
    r"samsung|galaxy|huawei|honor|xiaomi|redmi|\bmi\b|amazfit|garmin|fitbit|apple|moto|oppo|oneplus|realme|google|pixel|polar|suunto|whoop|withings|haylou|zepp|coros|cmf|nothing|ticwatch|forerunner|fenix|venu|vivoactive")
STRAP_RX = re.compile(r"correa|strap|pulsera(?!\s*(inteligente|de\s*actividad))|watch\s*band|banda\s*(para|de\s*repuesto)|sport\s*loop|solo\s*loop|milan[eé]s\b|braided")
WATCH_BODY = re.compile(r"caja\s*(de|en)|\bgps\b|cellular")
def is_strap(t):
    """Correa/pulsera de repuesto (accesorio). Un Apple Watch completo (caja de aluminio, GPS) con correa incluida NO cuenta."""
    t = (t or "").lower()
    if not STRAP_RX.search(t): return False
    return not WATCH_BODY.search(t) or bool(FOR_PHONE.search(t)) or bool(re.search(r"repuesto|replacement", t))
WEAR_ACC = re.compile(
    r"\b(glass|tempered|vidrio|screen|protector|zagg|meshloop|mesh ?loop|panzerglass|snappie|clearcase|case|cover|funda|links?|leather|loop|mesh|strap|cargador|charger|dock|stand|clip|film|bumper|armor)\b|"
    r"\b(sport|stainless|milanese|nylon|silicone?|metal)\s*band\b|\bwatch\s*bands?\b|\bpara\s+(apple|galaxy|samsung|xiaomi|huawei|garmin|redmi|honor|watch)\b|\b(for|compatible)\b.{0,15}\b(watch|band)\b")
BAND_KW = re.compile(r"smart ?band|\bmi ?(smart )?band|xiaomi band|redmi (smart )?band|samsung band|huawei band|honor band|galaxy fit|pulsera inteligente|fit ?band|fitness tracker|\bvivosmart\b|\bwhoop\b")
BAND_ALLOWED_BRAND = re.compile(r"\b(xiaomi|redmi|mi|samsung|galaxy|fitbit|huawei)\b")
def is_wearable(t):
    t = (t or "").lower()
    if not (WEAR_KW.search(t) and WEAR_BRAND.search(t)) or is_strap(t) or WEAR_ACC.search(t):
        return False
    # Smart bands: solo Xiaomi, Samsung, Fitbit y Huawei
    if BAND_KW.search(t) and not re.search(r"\b(watch|smartwatch|smartwach|reloj)\b", t):
        return bool(BAND_ALLOWED_BRAND.search(t))
    return True
# ---------- RAM (DDR4/DDR5) ----------
RAM_KW = re.compile(r"memorias?\s*ram|\bddr[45]\b|\bsodimm\b|so-dimm|\budimm\b|\bdimm\b|valueram|value\s*ram|fury\s*(beast|renegade|impact)|vengeance|ripjaws|trident\s*z|dominator|lancer|spectrix")
SYSTEM_SPEC = re.compile(r"core\s*(i[3579]|ultra)|ryzen|\bssd\b|nvme|\brtx\b|\bgtx\b|pantalla|windows|\bwin\s*1\d|\d\d(\.\d)?\s*(\"|''|pulg)|combo|tarjeta madre|mother ?board|placa (madre|base)|\blga ?\d{3,4}|\bam[45]\b|\batx\b|chipset|tarjeta de video")
def is_ram_module(t):
    """Módulo de RAM suelto (incluye SODIMM 'para laptop'); no laptops/PCs que mencionan DDR en sus specs."""
    t = (t or "").lower()
    return bool(RAM_KW.search(t)) and not SYSTEM_SPEC.search(t)
