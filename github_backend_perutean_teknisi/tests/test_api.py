import io
import csv
import unittest

from fastapi.testclient import TestClient

from main import app


class BackendRoutingAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.client.post("/api/tickets/load-sample")

    def test_service_info_and_health(self):
        r_root = self.client.get("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertEqual(r_root.json()["docs_url"], "/docs")

        r_health = self.client.get("/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["status"], "ok")
        self.assertEqual(r_health.json()["tickets_loaded"], 12)

    def test_clear_add_manual_and_bulk(self):
        r_clr = self.client.post("/api/tickets/clear")
        self.assertEqual(r_clr.status_code, 200)
        self.assertEqual(r_clr.json()["total_tickets"], 0)

        r_add = self.client.post(
            "/api/tickets/add",
            json={
                "id_tiket": "WO-TEST-01",
                "titik_distribusi": "ODP-TEST-01",
                "alamat": "Jl. Uji Coba No. 1, Bandung",
                "latitude": -6.912,
                "longitude": 107.651,
            },
        )
        self.assertEqual(r_add.status_code, 200)
        self.assertEqual(r_add.json()["total_tickets"], 1)

        r_bulk = self.client.post(
            "/api/tickets/bulk",
            json={
                "raw_text": (
                    "WO-TEST-02;ODP-TEST-02;Jl. Uji Coba No. 2;-6.918;107.661\n"
                    "WO-TEST-03;ODP-TEST-03;Jl. Uji Coba No. 3;-6.925;107.648"
                )
            },
        )
        self.assertEqual(r_bulk.status_code, 200)
        self.assertEqual(r_bulk.json()["added_count"], 2)
        self.assertEqual(r_bulk.json()["total_tickets"], 3)

    def test_generate_balanced_routes_and_exports(self):
        r_route = self.client.post(
            "/api/route",
            json={
                "k": 3,
                "depot_lat": -6.9140,
                "depot_lon": 107.6550,
                "tech_names": ["Andi", "Budi", "Candra"],
            },
        )
        self.assertEqual(r_route.status_code, 200)
        body = r_route.json()
        self.assertEqual(body["summary"]["total_tickets"], 12)
        self.assertEqual(body["summary"]["k"], 3)
        self.assertEqual(len(body["routes"]), 3)
        for route in body["routes"]:
            self.assertEqual(route["ticket_count"], 4)
            self.assertIn("https://www.google.com/maps?q=", route["wa_message"])

        r_csv = self.client.get("/api/export/csv")
        self.assertEqual(r_csv.status_code, 200)
        rows = list(csv.reader(io.StringIO(r_csv.text)))
        self.assertEqual(len(rows), 13)  # 1 header + 12 stops

        r_json = self.client.get("/api/export/json?tech_id=1")
        self.assertEqual(r_json.status_code, 200)
        self.assertEqual(len(r_json.json()["routes"]), 1)
        self.assertEqual(r_json.json()["routes"][0]["tech_name"], "Andi")


if __name__ == "__main__":
    unittest.main()
