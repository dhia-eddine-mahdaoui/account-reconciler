import unittest
from acctrec.normalise import normalise_domain, normalise_name, parse_amount, valid_email
from acctrec.resolve import find_duplicates, match_to_universe, name_similarity
from acctrec import pipeline
from pathlib import Path

S = Path(__file__).resolve().parent.parent / "acctrec" / "sample"


class Normalise(unittest.TestCase):
    def test_names(self):
        self.assertEqual(normalise_name("Bauwerk Lindner GmbH"), "bauwerk lindner")
        self.assertEqual(normalise_name("Müller & Söhne AG"), "muller sohne")

    def test_domains(self):
        self.assertEqual(normalise_domain("https://www.Foo.de/path?x=1"), "foo.de")
        self.assertEqual(normalise_domain("a@foo.com"), "foo.com")
        self.assertEqual(normalise_domain("a@gmail.com"), "")
        self.assertEqual(normalise_domain("not a website"), "")

    def test_amounts(self):
        self.assertEqual(parse_amount("1.250.000,00"), 1250000.0)
        self.assertEqual(parse_amount("1,250,000.50"), 1250000.5)
        self.assertEqual(parse_amount("2.4m"), 2400000.0)
        self.assertEqual(parse_amount("£ 800k", "EUR"), round(800000 * 1.17, 2))
        self.assertEqual(parse_amount("250,000"), 250000.0)
        self.assertIsNone(parse_amount("about 500k"))
        self.assertIsNone(parse_amount(""))

    def test_email(self):
        self.assertTrue(valid_email("a@b.co"))
        self.assertFalse(valid_email("not-an-email"))


class Resolve(unittest.TestCase):
    U = [{"id": "U1", "name": "Chemie Rhein AG", "domain": "chemie-rhein.com", "country": "DE"},
         {"id": "U2", "name": "Rhein Logistik AG", "domain": "", "country": "DE"}]

    def test_domain_match(self):
        m = match_to_universe([{"id": "1", "name": "Whatever", "website": "http://www.chemie-rhein.com"}], self.U)[0]
        self.assertEqual((m.status, m.universe_id), ("auto", "U1"))

    def test_name_match_and_unmatched(self):
        m = match_to_universe([{"id": "1", "name": "Chemie Rhein Aktiengesellschaft", "country": "DE"},
                               {"id": "2", "name": "Totally Other Corp", "country": "DE"}], self.U)
        self.assertNotEqual(m[0].status, "unmatched")
        self.assertEqual(m[1].status, "unmatched")

    def test_country_penalty(self):
        self.assertGreater(name_similarity("Acme Ltd", "Acme Limited"), 0.9)

    def test_dupes(self):
        rows = [{"id": "a", "name": "Foo GmbH", "website": "foo.de", "country": "DE"},
                {"id": "b", "name": "Foo", "website": "www.foo.de", "country": "DE"},
                {"id": "c", "name": "Bar", "website": "bar.de", "country": "DE"}]
        self.assertEqual(find_duplicates(rows), [["a", "b"]])


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.r = pipeline.run((S / "crm_export.csv").read_text(encoding="utf-8"),
                              (S / "market_universe.csv").read_text(encoding="utf-8"))

    def test_summary(self):
        s = self.r["summary"]
        self.assertEqual(s["crm_rows"], 16)
        self.assertEqual(s["rejected_rows"], 2)
        self.assertEqual(s["duplicates_merged"], 3)
        self.assertEqual(s["valid_rows"] - s["duplicates_merged"], s["unique_accounts"])
        self.assertGreater(s["pipeline_matched_pct"], 70)

    def test_merge_sums_pipeline(self):
        a = next(x for x in self.r["accounts"] if "C001" in x["crm_ids"])
        self.assertEqual(a["crm_ids"], ["C001", "C002"])
        self.assertEqual(a["pipeline_eur"], 1500000.0)
        self.assertEqual(a["segment"], "Construction")

    def test_issues(self):
        text = " ".join(i["issue"] for i in self.r["issues"])
        for needle in ("invalid contact email", "duplicate CRM id", "missing id or name", "unparseable pipeline value"):
            self.assertIn(needle, text)

    def test_whitespace(self):
        names = {u["name"] for u in self.r["whitespace"]}
        self.assertIn("Saltmarsh Resins Ltd", names)

    def test_csv_out(self):
        self.assertIn("crm_ids", pipeline.to_csv(self.r["accounts"]).splitlines()[0])

    def test_bad_input(self):
        with self.assertRaises(pipeline.IngestError):
            pipeline.run("", "id,name\n1,a")
        with self.assertRaises(pipeline.IngestError):
            pipeline.run("foo,bar\n1,2", "id,name\n1,a")


class Api(unittest.TestCase):
    def test_http(self):
        import json, threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from acctrec.server import Handler
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            sample = json.load(urllib.request.urlopen(base + "/api/sample"))
            req = urllib.request.Request(base + "/api/reconcile", json.dumps(sample).encode(), {"Content-Type": "application/json"})
            self.assertEqual(json.load(urllib.request.urlopen(req))["summary"]["unique_accounts"], 11)
            bad = urllib.request.Request(base + "/api/reconcile", json.dumps({"crm": "", "universe": ""}).encode())
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(bad)
            self.assertEqual(cm.exception.code, 422)
            self.assertIn(b"Account reconciler", urllib.request.urlopen(base + "/").read())
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()


