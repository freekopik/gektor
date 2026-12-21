import unittest

from app import DATA, STATES, app, rub


class OrderTests(unittest.TestCase):
    def setUp(self):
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
        self.assertEqual(self.order("shipped")["items"][-1]["status"], "unavailable")
        self.assertEqual(self.order()["items"][-1]["status"], "pending")

    def test_invoice(self):
        with self.client.get(self.order()["invoice"]["url"]) as response:
            self.assertEqual(response.mimetype, "application/pdf")
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertEqual(response.data, (DATA / "invoice-demo.pdf").read_bytes())


if __name__ == "__main__":
    unittest.main()
