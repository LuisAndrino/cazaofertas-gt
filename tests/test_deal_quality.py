import unittest

from scraper.deal_quality import indicators

PUBLISHED = "precio anterior publicado"


class DealQualityTest(unittest.TestCase):
    def test_low(self):
        single = indicators([80], 80, PUBLISHED, 20)
        self.assertEqual(single["hist_obs"], 1)
        self.assertFalse(single["at_low"])
        self.assertNotIn("spark", single)
        self.assertNotIn("hist_min", single)
        for price in (79, 80, 80.001):
            deal = indicators([100, 80], price, PUBLISHED, 20)
            self.assertTrue(deal["at_low"])
            self.assertEqual(deal["quality"], "minimo_historico")

    def test_reference(self):
        for basis, label in [(PUBLISHED, "precio_publicado"), ("historial", "bajada_verificada")]:
            self.assertEqual(indicators([60, 100, 80], 80, basis, 20)["quality"], label)

    def test_score(self):
        low = indicators([110, 90, 80], 80, "historial", 20)
        self.assertEqual(low["score"], 67)
        self.assertGreater(low["score"], indicators([80], 80, PUBLISHED, 20)["score"])
        for discount, penalty in [(39, 0), (40, -12), (55, -20), (60, -26)]:
            deal = indicators([80], 80, PUBLISHED, discount)
            self.assertEqual(deal["score_parts"]["sanity"], penalty)
            self.assertTrue(0 <= deal["score"] <= 100)
        self.assertEqual(indicators([], 80, "historial", -50)["score"], 0)

    def test_history(self):
        deal = indicators(list(range(1, 31)), 30, PUBLISHED, 20)
        self.assertEqual(deal["spark"], list(range(7, 31)))
        self.assertEqual((deal["hist_min"], deal["hist_avg"], deal["hist_max"],
                          deal["hist_n"]), (1, 15.5, 30, 30))
