import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leadhunter import categories, db, export, extract, geo, score  # noqa: E402
from leadhunter.sources import gmaps, osm, reddit  # noqa: E402


class TmpDB(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.db")
        self.con = db.connect(self.path)

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()


class TestDedupe(TmpDB):
    def test_merge_osm_then_gmaps(self):
        a, created = db.upsert_business(self.con, {"name": "Smile Dental Clinic", "lat": 33.5, "lng": 73.9,
                                                   "osm_id": "node/1", "website": "http://smile.pk"}, "osm")
        self.assertTrue(created)
        b, created = db.upsert_business(self.con, {"name": "Smile Dental Clinic!", "lat": 33.5001, "lng": 73.9001,
                                                   "gmaps_id": "0x1:0x2", "rating": 4.7, "reviews": 88}, "gmaps")
        self.assertFalse(created)
        self.assertEqual(a, b)
        row = self.con.execute("SELECT * FROM businesses WHERE id=?", (a,)).fetchone()
        self.assertEqual(row["reviews"], 88)
        self.assertEqual(row["website"], "http://smile.pk")
        self.assertEqual(json.loads(row["sources"]), ["gmaps", "osm"])

    def test_different_places_stay_apart(self):
        db.upsert_business(self.con, {"name": "Cafe One", "lat": 33.5, "lng": 73.9}, "osm")
        _, created = db.upsert_business(self.con, {"name": "Cafe One", "lat": 34.5, "lng": 73.9}, "osm")
        self.assertTrue(created)


class TestQueue(TmpDB):
    def test_claim_each_task_once(self):
        job = db.create_job(self.con, "osm", "t", {})
        db.add_tasks(self.con, job, "osm", [{"i": i} for i in range(5)])
        other = db.connect(self.path)
        got = set()
        for c in (self.con, other) * 3:
            t = db.claim_task(c, job, "w")
            if t:
                self.assertNotIn(t["id"], got)
                got.add(t["id"])
        self.assertEqual(len(got), 5)
        other.close()


class TestExtract(unittest.TestCase):
    def test_emails(self):
        html = ('<a href="mailto:Info@Clinic.pk">x</a> sales [at] clinic [dot] pk '
                'logo@2x.png test@example.com <span data-cfemail="543d3a323b1437383d3a3d377a243f"></span>')
        found = extract.emails(html)
        self.assertIn("info@clinic.pk", found)
        self.assertIn("sales@clinic.pk", found)
        self.assertIn("info@clinic.pk", found)
        self.assertNotIn("test@example.com", found)
        self.assertFalse(any(e.endswith(".png") for e in found))

    def test_cfemail(self):
        self.assertEqual(extract.decode_cfemail("543d3a323b1437383d3a3d377a243f"), "info@clinic.pk")

    def test_socials_skip_share_links(self):
        urls = ["https://www.facebook.com/sharer/sharer.php?u=x", "https://facebook.com/SmileDental",
                "https://instagram.com/smile.pk/", "https://wa.me/923001234567"]
        s = extract.socials(urls)
        self.assertEqual(s["facebook"], "https://facebook.com/SmileDental")
        self.assertIn("instagram", s)
        self.assertIn("whatsapp", s)

    def test_tech(self):
        t = extract.tech("<script src='https://connect.facebook.net/en_US/fbevents.js'></script> wp-content/")
        self.assertTrue(t["meta_pixel"] and t["wordpress"])


class TestSources(unittest.TestCase):
    def test_osm_parse(self):
        el = {"type": "way", "id": 7, "center": {"lat": 33.1, "lon": 73.2},
              "tags": {"name": "IQ Traders", "shop": "hardware", "phone": "0300 1234567", "website": "iq.pk"}}
        rec = osm.parse(el, "all")
        self.assertEqual(rec["osm_id"], "way/7")
        self.assertEqual(rec["website"], "http://iq.pk")
        self.assertEqual(rec["category"], "shop:hardware")
        self.assertEqual(rec["lat"], 33.1)

    def test_osm_query_uses_area(self):
        area = geo.Area("Region", "relation", 3780130, 32.7, 73.3, 35.1, 74.9)
        q = osm.build_query(area, (32.7, 73.3, 33.2, 73.8), categories.expand(["dentist"]))
        self.assertIn("area(3603780130)", q)
        self.assertIn('["amenity"="dentist"]', q)

    def test_tiles_and_split(self):
        area = geo.Area("x", "relation", 1, 0, 0, 2, 3)
        self.assertEqual(len(geo.tiles(area, 1.0)), 6)
        self.assertEqual(len(geo.split_tile((0, 0, 1, 1))), 4)

    def test_categories(self):
        self.assertIn('["shop"="bakery"]', categories.expand(["shop=bakery"]))
        self.assertTrue(len(categories.expand(["health"])) > 5)
        with self.assertRaises(SystemExit):
            categories.expand(["not_a_category"])

    def test_gmaps_url_and_card(self):
        href = "https://www.google.com/maps/place/X/data=!4m7!3m6!1s0x38e0:0xabc12!8m2!3d33.5123!4d73.9012!16s"
        p = gmaps.parse_place_url(href)
        self.assertEqual(p["gmaps_id"], "0x38e0:0xabc12")
        self.assertAlmostEqual(p["lat"], 33.5123)
        card = gmaps.parse_card_text("Smile Dental\n4.6(132)\nDentist · Main Bazar\nOpen · 0300 1234567")
        self.assertEqual(card["rating"], 4.6)
        self.assertEqual(card["reviews"], 132)
        self.assertEqual(card["category"], "Dentist")
        self.assertEqual(card["phone"], "0300 1234567")

    def test_reddit_intent(self):
        hi, _ = reddit.intent("Looking for a web developer, budget $500, need a site ASAP")
        lo, _ = reddit.intent("[For Hire] I am a freelancer offering my services")
        self.assertGreater(hi, 50)
        self.assertEqual(lo, 0)


class TestOffline(unittest.TestCase):
    def test_matcher(self):
        from leadhunter import categories as c
        m = c.matcher(["all"])
        self.assertTrue(m({"name": "A", "shop": "bakery"}))
        self.assertTrue(m({"name": "B", "amenity": "dentist"}))
        self.assertFalse(m({"name": "C", "amenity": "bench"}))
        self.assertFalse(m({"shop": "bakery"}))
        d = c.matcher(["dentist"])
        self.assertTrue(d({"name": "D", "healthcare": "dentist"}))
        self.assertFalse(d({"name": "E", "shop": "bakery"}))

    def test_border(self):
        from leadhunter.sources.pbf import Border
        square = [[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)], [(4, 4), (6, 4), (6, 6), (4, 6), (4, 4)]]]
        b = Border(square)
        self.assertTrue(b.contains(1, 1))
        self.assertFalse(b.contains(5, 5))  # inside the hole
        self.assertFalse(b.contains(11, 5))


class TestScoreExport(TmpDB):
    def test_score_and_export(self):
        bid, _ = db.upsert_business(self.con, {"name": "=HYPERLINK(evil)", "phone": "0300", "reviews": 120}, "osm")
        db.update_business(self.con, bid, email="a@b.pk", email_status="valid")
        score.score_all(self.con, "website")
        row = self.con.execute("SELECT score, score_reasons FROM businesses").fetchone()
        self.assertGreaterEqual(row["score"], 80)
        self.assertIn("no website", row["score_reasons"])
        rows = export.query(self.con, has_email=True)
        out = export.write(rows, os.path.join(self.dir.name, "x.csv"), "csv")
        text = out.read_text("utf-8-sig")
        self.assertIn("'=HYPERLINK", text)
        export.write(rows, os.path.join(self.dir.name, "x.xlsx"), "xlsx")
        export.write(rows, os.path.join(self.dir.name, "h.csv"), "hubspot")


if __name__ == "__main__":
    unittest.main()
