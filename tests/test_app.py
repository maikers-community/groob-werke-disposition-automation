import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


class App(unittest.TestCase):
    def test_decision_release_restart_and_shared_validation(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "VP_LLM_MODEL": "", "VP_LLM_API_KEY": "", "VP_LLM_BASE_URL": "", "VP_AUTH_REQUIRED": "false",
            "VP_DB_PATH": str(Path(directory) / "app.sqlite3"),
        }), patch("time.sleep"):
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            next(button for button in app.button if button.label == "Run agent").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.button("run 1 release").disabled)
            app.text_input("run 1 person").input("Kim").run()
            app.button("run 1 quality_inspection_plan 0").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.button("run 1 release").disabled)
            app.button("run 1 release").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["run"].proposal["status"], "RELEASED")
            restarted = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
            self.assertFalse(restarted.exception)
            self.assertTrue(any("released by Kim" in message.value for message in restarted.success))
            app.sidebar.slider[4].set_value(20.0).run()
            self.assertFalse(app.exception)
            self.assertTrue(any("deeper than the part" in error.value for error in app.error))
            self.assertFalse(any(button.label == "Run agent" for button in app.button))

    def test_authenticated_mode_does_not_show_workflows_to_anonymous_users(self):
        with patch.dict(os.environ, {"VP_AUTH_REQUIRED": "true"}):
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertTrue(any(button.label == "Sign in" for button in app.button))
            self.assertFalse(app.tabs)
