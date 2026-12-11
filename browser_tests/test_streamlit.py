"""End-to-end import and approval against an isolated local Streamlit server."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from storage import WorkflowStore

ROOT = Path(__file__).resolve().parents[1]


class StreamlitImport(unittest.TestCase):
    def test_upload_review_release_and_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "workflows.sqlite3")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {**os.environ, "VP_LLM_MODEL": "", "VP_LLM_API_KEY": "", "VP_LLM_BASE_URL": "",
                   "VP_AUTH_REQUIRED": "false", "VP_DB_PATH": database}
            process = subprocess.Popen(
                [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
                 "--server.address", "127.0.0.1", "--server.headless", "true", "--browser.gatherUsageStats", "false"],
                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                address = f"http://127.0.0.1:{port}"
                for attempt in range(100):
                    if process.poll() is not None:
                        self.fail(f"Streamlit stopped during startup: {process.stdout.read()}")
                    try:
                        with urlopen(address + "/_stcore/health", timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.2)
                else:
                    self.fail("Streamlit did not become ready.")
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch()
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 1000})
                        page.set_default_timeout(30000)
                        page.goto(address)
                        page.get_by_role("tab", name="Import requests", exact=True).click()
                        page.locator('input[type="file"]').first.set_input_files(ROOT / "examples/requests.csv")
                        page.get_by_role("button", name="Process imported requests", exact=True).click()
                        expect(page.get_by_text("Open Saved workflows to review decisions, release a proposal, or export its JSON.")).to_be_visible()
                        store = WorkflowStore(database)
                        rows = store.list_runs()
                        self.assertEqual(len(rows), 4)
                        variant = next(store.load(row["run_id"]) for row in rows
                                       if store.load(row["run_id"]).part["tolerance_class"] == "IT7")
                        page.get_by_role("tab", name="Saved workflows", exact=True).click()
                        page.get_by_role("combobox", name="Saved run", exact=True).click()
                        page.get_by_role("option", name=f"{variant.run_id} · ON_HOLD", exact=True).click()
                        page.get_by_role("textbox", name="Your name", exact=True).fill("Browser Reviewer")
                        page.get_by_role("textbox", name="Your name", exact=True).press("Tab")
                        page.get_by_role("button", name="Use plan QM-TIGHT-01", exact=True).click()
                        release = page.get_by_role("button", name="Release", exact=True)
                        expect(release).to_be_enabled()
                        release.click()
                        message = f"{variant.run_id} was released by Browser Reviewer."
                        expect(page.get_by_text(message, exact=True)).to_be_visible()
                        self.assertEqual(store.load(variant.run_id).proposal["status"], "RELEASED")
                        page.reload()
                        page.get_by_role("tab", name="Saved workflows", exact=True).click()
                        expect(page.get_by_text(message, exact=True)).to_be_visible()
                        self.assertEqual(page.get_by_test_id("stException").count(), 0)
                    finally:
                        browser.close()
            finally:
                process.terminate()
                try:
                    process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate(timeout=10)


if __name__ == "__main__":
    unittest.main()
