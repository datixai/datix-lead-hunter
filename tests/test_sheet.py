import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leadhunter import db, sheet  # noqa: E402
from leadhunter.sources import gmaps  # noqa: E402


class TestPhones(unittest.TestCase):
    def test_pk_formats(self):
        self.assertEqual(sheet.format_phone("0300-1234567", "92"), "+92 300 1234567")
        self.assertEqual(sheet.format_phone("+92 300 1234567", "92"), "+92 300 1234567")
        self.assertEqual(sheet.format_phone("00923001234567", "92"), "+92 300 1234567")
        self.assertEqual(sheet.format_phone("05822 444555", "92"), "+92 5822444555")

    def test_mobile_preferred(self):
        main, rest = sheet.pick_phones(["05822 444555", "0345 7654321", "0345-7654321"], "92")
        self.assertEqual(main, "+92 345 7654321")
        self.assertEqual(rest, ["+92 5822444555"])

    def test_plain(self):
        self.assertEqual(sheet.plain("Best\nBiryani \U0001F35B"), "Best Biryani")
        self.assertEqual(sheet.plain("N/A"), "")
        self.assertEqual(sheet.plain("=HYPERLINK(x)"), "HYPERLINK(x)")
        self.assertEqual(sheet.plain("کوٹلی ہوٹل"), "کوٹلی ہوٹل")

    def test_closed_card(self):
        self.assertEqual(gmaps.parse_card_text("Old Cafe\nPermanently closed")["closed"], "permanent")


class TestSheetFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.con = db.connect(os.path.join(self.dir.name, "t.db"))

    def tearDown(self):
        self.con.close()
        self.dir.cleanup()

    def add(self, **rec):
        return db.upsert_business(self.con, rec, "gmaps")[0]

    def test_rules_and_append(self):
        a = self.add(name="Shan Restaurant", category="Restaurant", city="Kotli", address="Main Bazar, Kotli",
                     phone="05826 123456", rating=4.3, reviews=128, gmaps_id="0x1:0x1",
                     website="https://facebook.com/shanrest", maps_url="https://www.google.com/maps/place/a")
        db.update_business(self.con, a, other_phones=["0300 1112223"], emails=["shan@shanrest.pk"])
        self.add(name="Closed Diner", closed="permanent", gmaps_id="0x2:0x2")
        out = os.path.join(self.dir.name, "leads.csv")
        r = sheet.write(self.con, out, cc="92")
        self.assertEqual(r["added_now"], 1)
        with open(out, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], sheet.HEADERS)
        row = dict(zip(rows[0], rows[1]))
        self.assertEqual(row["Phone"], "+92 300 1112223")
        self.assertEqual(row["Other phones"], "+92 5826123456")
        self.assertEqual(row["Email"], "shan@shanrest.pk")
        self.assertEqual(row["Website"], "https://facebook.com/shanrest")
        self.assertEqual(row["Owner"], "")
        self.assertEqual(row["Rating"], "4.3")
        self.assertEqual(row["Reviews"], "128")
        self.assertEqual(len(rows), 2)

        self.add(name="Kotli Grill", city="Kotli", phone="0345 0000001", gmaps_id="0x3:0x3")
        r = sheet.write(self.con, out, cc="92")
        self.assertEqual((r["added_now"], r["rows_in_file"]), (1, 2))

    def test_xlsx_single_sheet(self):
        from openpyxl import load_workbook
        self.add(name="A1 Bakers", phone="0300 5556667", rating=4.0, reviews=12, gmaps_id="0x9:0x9")
        out = os.path.join(self.dir.name, "leads.xlsx")
        sheet.write(self.con, out, cc="92")
        sheet.write(self.con, out, cc="92")  # second run adds nothing
        wb = load_workbook(out)
        self.assertEqual(len(wb.worksheets), 1)
        rows = list(wb.active.iter_rows(values_only=True))
        self.assertEqual(list(rows[0]), sheet.HEADERS)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][4], "+92 300 5556667")
        self.assertEqual(rows[1][10], 12)


if __name__ == "__main__":
    unittest.main()


class TestAllSearch(unittest.TestCase):
    def test_expand_all(self):
        q = gmaps.expand_queries("all, restaurant, tailor shop")
        self.assertIn("pharmacy", q)
        self.assertIn("tailor shop", q)
        self.assertEqual(len(q), len(set(q)))
        self.assertGreater(len(q), 40)


class TestMessages(unittest.TestCase):
    def test_template_and_columns(self):
        d = tempfile.TemporaryDirectory()
        con = db.connect(os.path.join(d.name, "t.db"))
        db.upsert_business(con, {"name": "Shan Restaurant", "category": "Restaurant", "city": "Kotli",
                                 "phone": "0300 1112223", "rating": 4.5, "reviews": 80, "gmaps_id": "0x1:0x1"}, "gmaps")
        db.upsert_business(con, {"name": "City Clinic", "category": "Medical clinic", "city": "Mirpur",
                                 "website": "https://cityclinic.pk", "gmaps_id": "0x2:0x2"}, "gmaps")
        out = os.path.join(d.name, "s.xlsx")
        r = sheet.write(con, out, cc="92", with_message=True, sender="Datix AI")
        self.assertEqual(r["messages_written"], 2)
        from openpyxl import load_workbook
        rows = list(load_workbook(out).active.iter_rows(values_only=True))
        self.assertEqual(list(rows[0]), sheet.HEADERS + sheet.EXTRA)
        by = {row[0]: row for row in rows[1:]}
        self.assertEqual(by["Shan Restaurant"][12], "No")
        self.assertIn("does not have its own website", by["Shan Restaurant"][13])
        self.assertIn("4.5 star", by["Shan Restaurant"][13])
        self.assertEqual(by["City Clinic"][12], "Yes")
        self.assertIn("appointment", by["City Clinic"][13])
        # Running again keeps the same file and its messages.
        r = sheet.write(con, out, cc="92")
        self.assertEqual((r["added_now"], r["messages_written"]), (0, 0))
        con.close()
        d.cleanup()

def test_check_rewrite_keeps_good_and_rejects_cut_text():
    from leadhunter.messages import check_rewrite
    facts = {"business": "Shan Cafe"}
    good = "Hi Shan Cafe \u2014 nice 4.5\u2011star place. If you are not interested, reply 'no' and we will not message again."
    out = check_rewrite(good, facts, "DRAFT")
    assert out.startswith("Hi Shan Cafe, nice 4.5-star") and "\u2014" not in out
    assert check_rewrite("Hi Shan Cafe, we are Datix AI,", facts, "DRAFT") == "DRAFT"
    assert check_rewrite("Hi there. If you are not interested, reply 'no' and we will not message again.", facts, "DRAFT") == "DRAFT"
