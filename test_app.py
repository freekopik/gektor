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
        for state in ("offer", "paid", "shipped"):
            self.assertEqual(self.order(state)["reviews"]["1"], replacement)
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

    def test_invoice(self):
        with self.client.get(self.order()["invoice"]["url"]) as response:
            self.assertEqual(response.mimetype, "application/pdf")
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertEqual(response.data, (DATA / "invoice-demo.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
