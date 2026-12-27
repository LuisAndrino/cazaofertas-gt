import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
import notify_telegram as tg


class Delivery(unittest.TestCase):
    now = datetime(2026, 1, 1, tzinfo=tg.GT)

    def deal(self, i):
        return dict(id=str(i), url=f"https://example.org/{i}", title=f"Modelo {i}",
                    store="Example", category="audio", price=100, currency="GTQ")

    def test_queue(self):
        rows = [self.deal(i) for i in range(tg.MAX_ALERTS + 1)]
        data = dict(deals=[*rows, dict(rows[0], price=90)], generated_at=self.now.isoformat())
        messages, marked = tg.build_alerts(data, {}, self.now, "")
        self.assertEqual(len(marked), tg.MAX_ALERTS)
        self.assertEqual(marked[0]["price"], 90)
        for row in marked:
            self.assertEqual("".join(messages).count('href="' + row["url"] + '"'), 1)
        seen = {r["id"]: dict(price=r["price"], sent=self.now.isoformat()) for r in marked}
        self.assertEqual(tg.build_alerts(data, seen, self.now, "")[1], rows[-1:])

    def test_repeat(self):
        seen = {"1": dict(price=100, sent=self.now.isoformat())}
        self.assertFalse(tg.is_new(self.deal(1), seen, self.now + timedelta(days=6)))
        self.assertTrue(tg.is_new(self.deal(1), seen, self.now + timedelta(days=7)))
        self.assertTrue(tg.is_new(dict(self.deal(1), price=99), seen, self.now))

    @patch.object(tg.requests, "post")
    def test_unconfirmed(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"ok": False}
        with self.assertRaises(RuntimeError):
            tg.send("example", "example", "test")
        post.side_effect = tg.requests.Timeout("sensitive-url")
        with self.assertRaises(RuntimeError) as error:
            tg.send("example", "example", "test")
        self.assertTrue(error.exception.__suppress_context__)
        self.assertNotIn("sensitive-url", str(error.exception))


class Migration(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(tg.GT).replace(microsecond=0)
        self.ts = self.now.isoformat()
        self.old = (self.now - timedelta(hours=4)).isoformat()
        self.state = dict(through=self.old, confirmed={}, suppressed={}, uncertain=[])
        self.before = dict(last_run=self.old, products={})
        self.data = dict(generated_at=self.ts, stores=[dict(name="Example", status="ok")], deals=[])
        for i in range(8):
            row = dict(Delivery().deal(i), region="GT", available=True, last_seen=self.ts,
                       discount_pct=20, ref_basis="historial", ref_price=125, prev_price=120)
            self.data["deals"].append(row)
            self.before["products"][row["id"]] = [None, None, None, 120]

    def test_cutover(self):
        state = {}
        for digest in [False, True]:
            plan, _ = tg.reserve(self.data, self.before, {}, state, self.now, digest)
            self.assertIsNone(plan)
        self.assertEqual(state["confirmed"], {})
        self.assertEqual(state["suppressed"][self.ts], {"baseline": 8})

    def test_filters(self):
        for i, change in enumerate([dict(available=None), dict(available=False),
                                    dict(last_seen=self.old), dict(ref_basis="published"),
                                    dict(store="missing"), dict(prev_price=90)]):
            self.data["deals"][i].update(change)
        self.before["products"]["6"][3] = 100
        self.data["deals"].append(self.data["deals"][-1])
        plan, _ = tg.reserve(self.data, self.before, {}, self.state, self.now, True)
        self.assertEqual(self.state["pending"]["prices"], {"7":100})
        self.assertEqual(plan["text"].count("Modelo 7"), 1)

    def test_cli(self):
        import tempfile, json, os
        from pathlib import Path
        for failure in (False, True):
            with tempfile.TemporaryDirectory() as folder:
                base = Path(folder)
                args = []
                for key, obj in dict(deals=self.data, previous=self.before, state=self.state,
                                     seen={"items":{"old":{"price":50}}}).items():
                    (base/key).write_text(json.dumps(obj))
                    args.extend(["--"+key, str(base/key)])
                path = str(base/"plan")
                with patch.dict(os.environ, TELEGRAM_BOT_TOKEN="fake", TELEGRAM_CHAT_ID="fake"), patch.object(tg,"send") as fake:
                    tg.main(args+["--prepare",path])
                    if failure:
                        fake.side_effect = RuntimeError("timeout")
                        with self.assertRaises(RuntimeError):
                            tg.main(args+["--deliver",path])
                    else:
                        tg.main(args+["--deliver",path])
                    tg.main(args+["--deliver",path])
                    tg.main(args+["--digest","--prepare",path])
                    tg.main(args+["--deliver",path])
                    fake.assert_called_once()
                    state=json.loads((base/"state").read_text())
                    self.assertEqual(len(state["confirmed"]), 0 if failure else 5)
                    self.assertEqual(state["suppressed"][self.ts]["capacity"],3)
                    self.assertEqual(json.loads((base/"seen").read_text()),{"items":{"old":{"price":50}}})
                    newer=(self.now+timedelta(hours=4))
                    data=dict(self.data,generated_at=newer.isoformat(),deals=[
                        dict(d,last_seen=newer.isoformat()) for d in self.data["deals"]])
                    prev=dict(self.before,last_run=self.ts,products={str(i):[None]*3+[100] for i in range(8)})
                    self.assertIsNone(tg.reserve(data,prev,{},state,newer)[0])
                    self.assertEqual(len(state["uncertain"]),int(failure))

    def test_post_cutover(self):
        state = {}
        baseline = dict(self.data, generated_at=self.old, deals=[])
        tg.reserve(baseline, self.before, {}, state, tg.parse_dt(self.old))
        plan, _ = tg.reserve(self.data, self.before, {}, state, self.now)
        self.assertIn("Modelo 0", plan["text"])
        self.assertEqual(state["confirmed"], {})
        self.assertIsNone(tg.reserve(self.data, self.before, {}, state, self.now, True)[0])

    def test_expired_and_gap(self):
        self.assertIsNone(tg.reserve(self.data, self.before, {}, self.state,
                                     self.now + timedelta(hours=3))[0])
        self.before["last_run"] = None
        self.assertIsNone(tg.reserve(self.data, self.before, {}, self.state, self.now)[0])
