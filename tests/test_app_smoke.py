"""Headless Streamlit smoke test for the Member 4 pages. No ArangoDB and no API key."""
import os
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
PAGES = ["Home", "Paper search", "Paper details", "Publication trends"]


def _ok(at: AppTest) -> bool:
    """AppTest stores exceptions in an element list; an empty list means the script ran."""
    return len(at.exception) == 0


def _text(at: AppTest) -> str:
    chunks = []
    for name in ("markdown", "header", "subheader", "caption", "info", "warning", "text",
                 "metric", "dataframe", "json", "selectbox"):
        for element in getattr(at, name, []):
            chunks.append(str(getattr(element, "value", element)))
    return "\n".join(chunks)


class StreamlitSmokeTest(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.get("RESEARCHGRAPH_DATA_SOURCE")
        os.environ["RESEARCHGRAPH_DATA_SOURCE"] = "mock"

    def tearDown(self):
        if self._env is None:
            os.environ.pop("RESEARCHGRAPH_DATA_SOURCE", None)
        else:
            os.environ["RESEARCHGRAPH_DATA_SOURCE"] = self._env

    def _run(self) -> AppTest:
        app = AppTest.from_file(str(APP), default_timeout=40)
        app.run()
        return app

    def test_home_marks_mock_data(self):
        app = self._run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        text = _text(app)
        self.assertIn("MOCK DATA", text)
        self.assertIn("ResearchGraph", text)

    def test_each_page_renders(self):
        app = self._run()
        for label in PAGES:
            app.sidebar.radio[0].set_value(label).run()
            self.assertTrue(_ok(app), msg=f"{label}: {app.exception}")
            self.assertIn("MOCK DATA", _text(app))

    def test_search_page_shows_sample_paper_link(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Paper search").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertIn("W100", _text(app))


if __name__ == "__main__":
    unittest.main()
