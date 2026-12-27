"""Pruebas locales del catálogo. No acceden a tiendas ni envían mensajes."""
import unittest
from unittest.mock import Mock, patch

import notify_telegram as telegram
from scraper import run, scraper as gt, scraper_us as us
from scraper.gt_cats import categorize, detect_condition
from scraper.images import card_photo, photo

TS = "2026-12-25T21:38:00+00:00"
URL = "https://example.org/product/1"


class CatalogTest(unittest.TestCase):
    def test_games_never_use_legacy_category(self):
        for title in [
            "CONTROL Ultimate Edition - PlayStation 5", "MAFIA THE OLD COUNTRY PS5",
            "Star Ocean (NSW) - Plataforma para visualización Nintendo Switch",
            "Elden Ring (PS5)", "Just Dance 2024 (Code in Box)", "Halo - Xbox Series X",
            "Hoa - Nintendo Switch", "Nioh SteelBook", "Witcher 3 Base Game",
            "Zelda (European Version)", "Fallout Game of the Year", "Sifu Edición Deluxe",
            "Death Stranding Directors Cut - Playstation 5", "MLB - Plataforma PlayStation 5",
        ]:
            with self.subTest(title=title):
                self.assertIsNone(run.out_category("consolas", title))
                self.assertIsNone(us.clasificar(title, 50)[0])

    def test_gaming_hardware_and_compatibility(self):
        for title in [
            "Steam Deck OLED", "Legion Go 1TB SSD", "ASUS ROG Ally", "MSI Claw",
            "PS5 Slim Digital Edition", "Nintendo Switch 2 + Mario Kart Bundle",
            "Xbox Series X - Forza Bundle", "Control inalámbrico", "DualSense (PS5)",
            "8BitDo Ultimate", "PDP Controller for Switch", "Nacon Gamepad",
            "Hori HORIPAD - Nintendo Switch", "PowerA Mando Xbox",
        ]:
            self.assertEqual(run.out_category("", title), "consolas", title)
        for title, cat in [
            ("Silicon Power NVMe SSD Compatible with Steam Deck", "ram"),
            ("Lexar Internal SSD Compatible with PC Laptops", "ram"),
            ("Keyboard compatible with Steam Deck", "perifericos"),
            ("GPD Pocket Mini Laptop Modular Handheld PC", "laptops_mac"),
            ("Audio Mixer PS5", "audio"), ("Capture Card for PS5", "perifericos"),
            ("Pocket eBook Reader", "otros"),
        ]:
            self.assertEqual(run.out_category("consolas", title), cat, title)

    def test_categories(self):
        examples = {
            "laptops_mac": ["Laptop 16GB DDR5 SSD RTX 4070", "Mac Mini"],
            "componentes": ["mini PC con SSD", "Motherboard DDR5", "Gabinete ATX", "CPU Ryzen 5"],
            "ram": ["Memoria USB", "SSD NVMe", "microSD para Nintendo Switch", "Disco duro externo", "RAM para laptop"],
            "monitores": ["Monitor 27 pulgadas"],
            "consolas": ["Steam Deck 512GB SSD", "Nintendo Switch OLED", "Mando Xbox"],
            "perifericos": ["Teclado en español", "Mousepad", "Webcam"],
            "audio": ["Audífonos económicos", "Soundbar", "Galaxy Buds", "Bocina portátil"],
            "wearables": ["Apple Watch", "Galaxy Watch"],
            "celulares_tablets": ["Samsung Galaxy S25 8GB RAM", "iPhone 16", "iPad", "Tablet Android"],
            "redes": ["Switch de red 8 puertos", "Router mesh", "Access point"],
            "otros": ["Cámara de seguridad wifi", "Proyector", "Smart TV"],
        }
        for cat, titles in examples.items():
            for title in titles:
                with self.subTest(title=title):
                    self.assertEqual(gt.item("GT", title, URL, 100)["category"], cat)
                    self.assertEqual(us.clasificar(title, 100)[0], cat)
                    self.assertEqual(run.out_category("", title), cat)
        self.assertEqual(run.out_category("audifonos", "Modelo X"), "audio")
        for title in ["Galaxy S25 con plan", "Xbox gift card", "Repuesto tablet"]:
            self.assertIsNone(gt.item("GT", title, URL, 100, cat="consolas"))
            self.assertIsNone(us.clasificar(title, 100)[0])

    def test_conditions(self):
        for condition, terms in {
            "nuevo": ["", "nuevo", "Sellada"],
            "refurbished": ["Refurbished", "RENEWED", "restored", "recertified", "reacondicionado",
                            "renovada", "Open Box", "open-box", "OpenBox", "caja abierta",
                            "factory reconditioned", "certified refurb"],
            "usado": ["usado", "usadas", "Seminuevo", "semi nueva", "pre-owned", "preowned",
                      "USED", "segunda mano", "exhibición", "Like New", "Grade A", "grado C"],
        }.items():
            for term in terms:
                title = "Laptop Dell " + term
                with self.subTest(title=title):
                    self.assertEqual(detect_condition(title), condition)
                    self.assertEqual(categorize(title), "laptops_mac")
        for store in ("CompuMayoristas", "CompuMayoristas Xela"):
            for term, expected in [("", "refurbished"), ("Nueva", "nuevo"), ("sellado", "nuevo"),
                                   ("usado", "usado"), ("semi-nuevo", "usado")]:
                self.assertEqual(detect_condition("Laptop " + term, store, URL), expected)

    def test_cases(self):
        for kind in ("OtterBox", "protective case", "phone case", "rugged case", "silicone case",
                     "clear case", "MagSafe case", "leather case"):
            self.assertIsNone(categorize("iPhone 16 " + kind, "celulares_tablets"), kind)
        self.assertEqual(categorize("ATX tower case"), "componentes")

    def test_gt_reference(self):
        def deal(price, prior, compare=1000):
            history = [[str(i), v] for i, v in enumerate([*prior, price])]
            row = ["GT", "Laptop Renewed", "", price, compare, 1, TS, TS, history, "GTQ"]
            return run.evaluate(URL, row, {}, run.parse_dt(TS))

        for prior in ([], [1300]):
            for price in (900, 500, 351):
                result = deal(price, prior)
                self.assertEqual(result["condition"], "refurbished")
                self.assertEqual(result["ref_basis"], "precio anterior publicado")
                self.assertEqual(result["ref_price"], 1000)
            for price in (350, 100, 901, 1000, 1100):
                self.assertIsNone(deal(price, prior))
            self.assertIsNone(deal(800, prior, None))
        result = deal(800, [900, 1000], 2000)
        self.assertEqual(result["ref_basis"], "historial")
        self.assertEqual(result["ref_price"], 950)
        self.assertIsNone(deal(800, [820, 860], 1200))

    @patch.object(gt, "F")
    def test_techmania(self, fetch):
        fetch.get.return_value.json.return_value = {"items": [
            dict(id=i, name="Laptop Dell", price=[900], cat="Laptops", st="ok", cond=cond)
            for i, cond in enumerate(["OpenBox caja original", "Refurbished", "Usada"])
        ]}
        items, _ = gt.techmania("Techmania")
        self.assertIn("OpenBox caja original", items[0]["title"])
        self.assertEqual([detect_condition(x["title"]) for x in items],
                         ["refurbished", "refurbished", "usado"])

    def test_claro_prices(self):
        self.assertEqual(gt.claro_prices({"price": 800, "regularPrice": 900}), (800, 900))
        self.assertEqual(gt.claro_prices({"price": 800, "listPrice": 950}), (800, 950))
        self.assertEqual(gt.claro_prices({"price": 800}), (800, None))
        self.assertEqual(gt.claro_prices({"price": 309, "representedProduct": {
            "c_pre_listPrice": 5299, "c_pre_salePrice": 3999}}), (3999, 5299))

    @patch.object(gt, "PACIFIKO_CATS", ["a", "b"])
    @patch.object(gt, "confirm", side_effect=lambda store, items: (items, 0))
    @patch.object(gt, "F")
    def test_partial_listing(self, fetch, confirm):
        page = Mock(status_code=200, text='<h4><a class="listing-product-link" href="/1">Laptop</a></h4>'
                                        '<span class="price-new">Q800</span>')
        fetch.get.side_effect = [gt.Blocked("403"), page, page]
        items, note = gt.opencart_listing("GT", URL)
        self.assertEqual(len(items), 1)
        self.assertIn("a: 403", note)
        fetch.get.side_effect = gt.Blocked("403")
        with self.assertRaises(gt.Blocked):
            gt.opencart_listing("GT", URL)

    @patch.object(us, "get")
    def test_ebay(self, get):
        tile = """<div class="dne-itemtile"><a href="https://www.ebay.com/itm/1?tracking"></a>
            <h3 class="dne-itemtile-title">Laptop Dell</h3><meta itemprop="priceCurrency" content="USD">
            <span itemprop="price">$800</span><span class="itemtile-price-strikethrough">$1,000</span>
            <div class="dne-itemtile-badge">eBay Refurbished</div></div>"""
        get.return_value = (200, tile)
        row, = us.src_ebay()[0]
        self.assertEqual((row["precio"], row["ref"]), (800, 1000))
        self.assertEqual(detect_condition(row["titulo"]), "refurbished")
        for response in [(403, ""), (200, tile.replace("USD", "GTQ")), (200, "")]:
            get.return_value = response
            self.assertEqual(us.src_ebay()[:3], ([], 0, 1))

    def test_images(self):
        for value in ["data:image/png;base64,AB", "loading.gif", "1x1.png", "placeholder.jpg", "javascript:test"]:
            self.assertIsNone(photo(URL, value))
        self.assertEqual(photo(URL, [{"src": "//cdn.example.org/i.jpg"}]), "https://cdn.example.org/i.jpg")
        self.assertEqual(card_photo(URL, '<img src="data:," data-lazy-src="../i.jpg">'), "https://example.org/i.jpg")
        self.assertEqual(card_photo(URL, '<img srcset="/i.jpg 1x, /large.jpg 2x">'), "https://example.org/i.jpg")
        for markup in ['<enclosure url="/i.jpg"/>', '<media:content url="/i.jpg"/>',
                       '<media:thumbnail url="/i.jpg"/>', '<description>&lt;img src="/i.jpg"&gt;</description>',
                       '<content:encoded><![CDATA[<img src="/i.jpg">]]></content:encoded>']:
            self.assertEqual(us.rss_image(f"<link>{URL}</link>" + markup), "https://example.org/i.jpg")

    def test_backfill(self):
        hist = {"products": {}}
        args = (hist, URL, "US: Example", "iPhone 16", "celular", 800, 1000, True, "USD", TS)
        run.record(*args)
        original = hist["products"][URL].copy()
        run.record(*args, image="/photo.jpg")
        run.record(*args, image="placeholder.jpg")
        self.assertEqual(hist["products"][URL], original)
        deal = run.build_deals(hist, [], {}, TS)["deals"][0]
        self.assertEqual(deal["image"], "https://example.org/photo.jpg")
        self.assertEqual(deal["category"], "celulares_tablets")

    def test_messages(self):
        deals = [dict(id=str(i), title="Headphones & <A>" * 10, store="Test", price=100,
                      currency="GTQ" if i % 2 else "USD", region="GT" if i % 2 else "US",
                      url=URL, category="audifonos", discount_pct=20) for i in range(20)]
        data = dict(deals=deals, generated_at=TS, stores=[dict(name="Test", status="parcial")])
        now = telegram.parse_dt(TS)
        seen = {d["id"]: dict(price=100, sent=TS) for d in deals}
        self.assertEqual(telegram.build_alerts(data, seen, now, ""), ([], []))
        for messages in [telegram.build_alerts(data, {}, now, "")[0], telegram.build_digest(data, "")]:
            body = "".join(messages)
            self.assertLess(body.index("Guatemala — Audio"), body.index("Estados Unidos — Audio"))
            self.assertIn("Test (parcial)", body)
            for msg in messages:
                self.assertLessEqual(len(msg), 4096)
                self.assertTrue(msg.endswith("Actualizado: 25 dic 2026, 3:38 PM GT"))
                self.assertIn("— Audio", msg)

    def test_unknown_stock_and_rebound(self):
        hist = {"products": {}}
        for price, available in [(1000, True), (1100, True), (600, True), (700, None)]:
            run.record(hist, URL, "Example", "Laptop", "", price, None, available, "GTQ", TS)
        deal = run.build_deals(hist, [], {}, TS)["deals"][0]
        self.assertIsNone(deal["available"])
        self.assertEqual(deal["quality_label"], "Bajo la mediana")
        run.record(hist, URL, "Example", "Laptop", "", 700, None, False, "GTQ", TS)
        self.assertEqual(run.build_deals(hist, [], {}, TS)["deals"], [])
