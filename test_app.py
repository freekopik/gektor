import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from app import DATA, STATES, app, rub


class OrderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = patch.dict(app.config, DATABASE=Path(tmp.name) / "test.db")
        config.start()
        self.addCleanup(config.stop)
        self.client = app.test_client()

    def order(self, state="matching"):
        return self.client.get("/api/orders/853933", query_string={"state": state}).get_json()

    def test_default(self):
        order = self.order()
        self.assertEqual((order["processedCount"], order["totalCount"]), (9, 10))
        self.assertEqual(order["totalKopecks"], 13178600)
        for item in order["items"][:9]:
            self.assertEqual(item["lineTotalKopecks"], item["quantity"] * item["unitPriceKopecks"])
        self.assertIsNone(order["items"][-1]["lineTotalKopecks"])
        self.assertEqual(order["paymentStatus"], "unpaid")

    def test_money(self):
        self.assertEqual(rub(123456), "1\xa0234,56\xa0₽")
        self.assertEqual(rub(None), "—")
        self.assertEqual(rub(0), "0\xa0₽")

    def test_snapshots(self):
        for state in STATES:
            self.assertEqual(self.client.get("/?state=" + state).status_code, 200)
        self.assertEqual(self.client.get("/?state=unknown").status_code, 404)
        received = self.order("received")
        self.assertIsNone(received["invoice"])
        self.assertIsNone(received["totalKopecks"])
        self.assertTrue(all(i["supplierName"] is None for i in received["items"]))
        self.assertEqual(self.order("paid")["paymentStatus"], "paid")
        for state in ("offer", "paid", "shipped"):
            items = self.order(state)["items"]
            self.assertNotIn("pending", [item["status"] for item in items])
            self.assertEqual(items[-1]["status"], "unavailable")
        self.assertEqual(self.order()["items"][-1]["status"], "pending")

    def test_reviews(self):
        path = "/api/orders/853933/items/1/review"
        self.client.get("/")
        replacement = {"decision": "replace", "comment": "Другой производитель"}
        self.assertEqual(self.client.put(path, json=replacement).status_code, 200)
        self.assertEqual(self.order()["reviews"]["1"], replacement)
        self.assertEqual(self.order("offer")["reviews"]["1"], replacement)
        for state in ("paid", "shipped"):
            self.assertEqual(self.client.get("/api/orders/853933?state=" + state).status_code, 409)
            self.assertEqual(self.client.get("/?state=" + state).location, "/?state=matching")
        self.assertEqual(self.order("received")["reviews"], {})
        self.assertEqual(self.client.delete(path + "?state=paid").status_code, 409)
        other = app.test_client()
        self.assertEqual(other.get("/api/orders/853933").get_json()["reviews"], {})
        other.delete(path)
        self.assertEqual(self.order()["reviews"]["1"], replacement)
        self.client.put(path + "?state=offer", json={"decision": "approved"})
        self.assertEqual(self.order()["reviews"]["1"], {"decision": "approved", "comment": ""})
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.order("offer")["reviews"], {})
        self.assertEqual(self.order()["reviews"], {})

    def test_review_validation(self):
        path = "/api/orders/853933/items/{}/review"
        data = {"decision": "approved"}
        self.assertEqual(self.client.put(path.format(1), json=data).status_code, 403)
        self.order()
        for state in ("paid", "shipped", "received"):
            result = self.client.put(path.format(1), json=data, query_string={"state": state})
            self.assertEqual(result.status_code, 409)
        self.assertEqual(self.client.put(path.format(10), json=data).status_code, 409)
        self.assertEqual(self.client.put(path.format(42), json=data).status_code, 404)
        for invalid in ({"decision": "unknown"}, {"decision": "replace", "comment": "  "},
                        {"decision": "replace", "comment": "a" * 501}, []):
            self.assertEqual(self.client.put(path.format(1), json=invalid).status_code, 400)
        self.assertEqual(self.order()["reviews"], {})

    def test_offer_collects_multiple_edits_before_selection(self):
        self.order()
        route = "/api/orders/853933/items/{}/review?state=offer"
        for i in range(1, 10):
            self.client.put(route.format(i), json={"decision": "approved"})
        for i in (1, 5, 7):
            result = self.client.put(route.format(i), json={"decision": "replace", "comment": "test"})
            self.assertEqual(result.status_code, 200)
            self.assertFalse(result.get_json()["choosingReplacements"])
            self.assertTrue(result.get_json()["paymentBlocked"])
        self.assertEqual(self.client.get("/?state=offer").status_code, 200)
        self.assertEqual(self.order("offer")["replacementIds"], [1, 5, 7])
        self.client.put(route.format(5), json={"decision": "approved"})
        self.assertEqual(self.order("offer")["replacementIds"], [1, 7])
        self.assertEqual(self.client.get("/?state=paid").status_code, 302)

    def test_direct_replacement_prices(self):
        initial = self.order()
        for item in initial["items"][:9]:
            prices = [v["unitPriceKopecks"] for v in item["options"]]
            self.assertLess(min(prices), item["unitPriceKopecks"])
            self.assertGreater(max(prices), item["unitPriceKopecks"])
        path = "/api/orders/853933/items/1/review"
        for sku, price in [("DEMO-001-A", 189000), ("DEMO-001-B", 219000), ("DEMO-001", 203800)]:
            result = self.client.put(path, json={"decision": "approved", "sku": sku, "unitPriceKopecks": 1})
            order = result.get_json()
            self.assertEqual(order["items"][0]["lineTotalKopecks"], price * 8)
            self.assertEqual(order["totalKopecks"], 13178600 + (price - 203800) * 8)
            self.assertEqual(self.order("offer")["totalKopecks"], order["totalKopecks"])
            self.assertFalse(order["paymentBlocked"])
        self.assertEqual(self.order()["invoice"]["filename"], "invoice-demo.pdf")
        self.assertEqual(self.client.put(path, json={"decision":"approved","sku":"DEMO-002-A"}).status_code, 409)

    def test_replacement_round(self):
        self.order()
        path = "/api/orders/853933/items/{}/review"
        for i in range(1, 10):
            choice = "replace" if i in (2, 4) else "approved"
            result = self.client.put(path.format(i), json={"decision": choice, "comment": "test"})
            self.assertEqual(result.status_code, 200)
        order = self.order("offer")
        self.assertFalse(order["choosingReplacements"])
        self.assertEqual(order["state"], "offer")
        view = "?state=matching&view=replacements"
        order = self.client.get("/api/orders/853933" + view).get_json()
        self.assertTrue(order["choosingReplacements"])
        self.assertEqual(order["state"], "matching")
        self.assertEqual(set(order["replacementIds"]), {2, 4})
        self.assertEqual(self.client.delete(path.format(2) + view).status_code, 409)
        for bad in (None, "DEMO-003-A", "bad"):
            res = self.client.put(path.format(2) + view, json={"decision": "approved", "sku": bad})
            self.assertEqual(res.status_code, 409)
        self.client.put(path.format(2) + view, json={"decision": "approved", "sku": "DEMO-002-A"})
        self.assertEqual(self.order()["replacementIds"], [4])
        self.assertEqual(self.client.get("/api/orders/853933?state=paid").status_code, 409)
        self.client.put(path.format(4) + view, json={"decision": "approved", "sku": "DEMO-004"})
        paid = self.order("paid")
        self.assertFalse(paid["paymentBlocked"])
        self.assertEqual(paid["items"][1]["supplierSku"], "DEMO-002-A")
        self.assertEqual(paid["totalKopecks"], 13178600 - 32 * 5500)
        url = paid["invoice"]["url"]
        self.assertEqual(url, "/materials/invoice-revised.pdf")
        self.assertEqual(app.test_client().get(url).status_code, 404)
        with self.client.get(url) as pdf:
            self.assertTrue(pdf.data.startswith(b"%PDF"))

    def test_progress_steps(self):
        for index, state in enumerate(("received", "matching", "offer", "paid", "shipped")):
            self.assertEqual(self.order(state)["step"], index)
            html = self.client.get("/?state=" + state).get_data(as_text=True)
            self.assertEqual(html.count('aria-current="step"'), 1)
            self.assertEqual(html.count('<li class="done"'), 5 if state == "shipped" else index)
        paid = self.client.get("/?state=paid").get_data(as_text=True)
        self.assertIn('aria-current="step"><b>4</b>Оплачен', ''.join(paid.splitlines()))

    def test_paid_orders_hide_review_controls(self):
        self.client.get("/")
        self.client.put("/api/orders/853933/items/1/review", json={"decision": "approved"})
        for state in ("paid", "shipped"):
            html = self.client.get("/?state=" + state).get_data(as_text=True)
            for token in ("review-item", "review-bar", "reviews.js", 'id="review"'):
                self.assertNotIn(token, html)
            self.assertIn('class="eta"', html)
            self.assertIn("invoice-demo.pdf", html)
        self.assertIn("review-item", self.client.get("/?state=offer").get_data(as_text=True))
        self.assertEqual(self.order()["reviews"]["1"]["decision"], "approved")

    def test_invoice(self):
        with self.client.get(self.order()["invoice"]["url"]) as response:
            self.assertEqual(response.mimetype, "application/pdf")
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertEqual(response.data, (DATA / "invoice-demo.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
