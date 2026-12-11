"""Browser regression tests. Install requirements-browser.txt and Chromium first."""
import csv
import io
import json
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = [("Larger bore", "400110", 1), ("Material swap to stainless", "400174", 2),
            ("Near-duplicate", "400202", 1), ("Deep, tight bore in 42CrMo4", "400146", 3),
            ("Longer shaft, more holes", "400138", 0), ("Unfamiliar geometry", None, 4)]


class WebDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
        self.context.set_offline(True)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto((ROOT / "web_demo.html").as_uri())
        self.page.locator("#reviewer").fill("Browser Reviewer")

    def tearDown(self):
        try:
            self.assertEqual(self.errors, [])
        finally:
            self.context.close()

    def payload(self):
        return json.loads(self.page.locator("#out").text_content())

    def select(self, index):
        self.page.locator("#presets button").nth(index).click()
        self.assertFalse(self.page.locator("#err").is_visible())

    def answer(self):
        for decision in self.payload()["decisions"]:
            self.page.locator(f'[data-d="{decision["id"]}"][data-c="0"]').click()

    def download(self, format):
        with self.page.expect_download() as downloaded:
            self.page.locator(f'[data-dl="{format}"]').click()
        return Path(downloaded.value.path()).read_text(encoding="utf-8-sig")

    def test_all_examples_trace_decisions_and_release(self):
        ids = set()
        for index, (name, parent, questions) in enumerate(EXAMPLES):
            with self.subTest(example=name):
                self.select(index)
                initial = self.payload()
                self.assertEqual(len(initial["decisions"]), questions)
                if parent:
                    self.assertEqual(initial["parent"]["matnr"], parent)
                self.assertIsNone(initial["segments"]["MARA"]["MATNR"])
                self.page.locator("#agRun").click()
                self.page.locator("#agE h3").wait_for(state="visible")
                self.assertEqual(self.payload()["status"], "DRAFT")
                self.answer()
                self.page.locator("#relB").click()
                released = self.payload()
                self.assertEqual(released["status"], "RELEASED")
                self.assertEqual(released["released_by"], "Browser Reviewer")
                self.assertEqual(released["sap_sync_status"], "NOT_SENT")
                self.assertNotIn(released["proposal_id"], ids)
                ids.add(released["proposal_id"])
                if index == 2:
                    self.assertEqual(released["action"], "REUSE_EXISTING")
                    self.assertEqual(released["segments"]["MARA"]["MATNR"], "400202")
                else:
                    self.assertIsNone(released["segments"]["MARA"]["MATNR"])

    def test_identity_required_and_hold_exports_blank_price(self):
        self.select(1)
        self.assertIsNone(self.payload()["segments"]["MBEW"]["STPRS"])
        self.answer()
        self.page.locator("#reviewer").fill("")
        self.assertTrue(self.page.locator("#relB").is_disabled())
        self.page.locator("#actB").click()
        self.assertEqual(self.payload()["status"], "DRAFT")
        self.page.locator("#reviewer").fill("Kim")
        self.page.locator('[data-d="pr"][data-c="1"]').click()
        self.page.locator("#relB").click()
        held = self.payload()
        self.assertEqual(held["status"], "ON_HOLD")
        self.assertEqual(held["waiting_on"], ["costing"])
        self.assertIsNone(held["released_by"])
        self.assertEqual(held["on_hold_by"], "Kim")
        self.assertIsNone(held["segments"]["MBEW"]["STPRS"])
        self.assertEqual(json.loads(self.download("json")), held)
        rows = list(csv.DictReader(io.StringIO(self.download("csv"))))
        price = next(row for row in rows if row["field"] == "STPRS")
        self.assertEqual(price["proposed_value"], "")
        self.page.locator('[data-d="pr"][data-c="0"]').click()
        self.assertNotEqual(self.payload()["proposal_id"], held["proposal_id"])

    def test_invalid_input_cannot_export_a_stale_proposal(self):
        self.select(0)
        self.page.locator("#d_d").fill("999")
        self.assertTrue(self.page.locator("#err").is_visible())
        self.assertTrue(self.page.locator("#relB").is_disabled())
        self.assertTrue(self.page.locator("#cpB").is_disabled())
        self.assertEqual(self.payload()["status"], "INVALID_INPUT")
        self.assertNotIn("segments", self.payload())
        self.page.locator("#agRun").click()
        self.assertFalse(self.page.locator("#s-agent").is_visible())
        self.select(0)
        self.assertEqual(self.payload()["status"], "DRAFT")

    def test_mobile_layout_and_inbox(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        for index, (name, _, _) in enumerate(EXAMPLES):
            with self.subTest(example=name):
                self.select(index)
                self.assertFalse(self.page.locator("#fd").evaluate("element => element.open"))
                self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
        self.page.locator("#inRun").click()
        self.page.wait_for_function("document.getElementById('inS').textContent.startsWith('Nothing was released')")
        self.page.locator("#inM").click()
        self.assertEqual(self.page.locator("#inT tbody tr").count(), 25)
        self.page.locator('[data-rq="0"]').click()
        self.assertEqual(self.payload()["status"], "DRAFT")


if __name__ == "__main__":
    unittest.main()
