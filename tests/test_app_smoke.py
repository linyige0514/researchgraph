"""Headless Streamlit smoke test for the Member 4 pages. No ArangoDB and no API key."""
import os
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from app.pages import PAGES

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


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
        self._key = os.environ.get("OPENAI_API_KEY")
        os.environ["RESEARCHGRAPH_DATA_SOURCE"] = "mock"
        os.environ["OPENAI_API_KEY"] = ""

    def tearDown(self):
        if self._env is None:
            os.environ.pop("RESEARCHGRAPH_DATA_SOURCE", None)
        else:
            os.environ["RESEARCHGRAPH_DATA_SOURCE"] = self._env
        if self._key is None:
            os.environ.pop("OPENAI_API_KEY", None)
        else:
            os.environ["OPENAI_API_KEY"] = self._key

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

    def test_assistant_explains_missing_key(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Research assistant").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertIn("OPENAI_API_KEY", _text(app))
        self.assertIn("search_papers", _text(app))

    def test_network_pages_draw_images(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Citation network").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertGreaterEqual(len(app.image), 1)
        self.assertIn("W400", _text(app))
        app.sidebar.radio[0].set_value("Coauthor network").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertGreaterEqual(len(app.image), 1)
        self.assertIn("A2", _text(app))

    def _button(self, app: AppTest, label: str):
        matches = [button for button in app.button if button.label == label]
        self.assertEqual(len(matches), 1, msg=f"{label}: {[b.label for b in app.button]}")
        return matches[0]

    def _input(self, app: AppTest, label: str) -> str:
        matches = [box for box in app.text_input if box.label == label]
        self.assertEqual(len(matches), 1, msg=f"{label}: {[b.label for b in app.text_input]}")
        return matches[0].value

    def test_open_paper_details_navigates_without_session_error(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Paper search").run()
        self._button(app, "Open paper details").click().run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertEqual(app.sidebar.radio[0].value, "Paper details")
        self.assertIn("Paper details", _text(app))
        self.assertEqual(self._input(app, "OpenAlex paper id"), "W100")
        self.assertIn("We study graphs and citations", _text(app))
        app.sidebar.radio[0].set_value("Paper search").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self._button(app, "Open paper details").click().run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertEqual(app.sidebar.radio[0].value, "Paper details")
        self.assertEqual(self._input(app, "OpenAlex paper id"), "W100")

    def test_open_coauthor_network_navigates_without_session_error(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Authors and institutions").run()
        self._button(app, "Open coauthor network").click().run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertEqual(app.sidebar.radio[0].value, "Coauthor network")
        self.assertIn("Coauthor network", _text(app))
        self.assertEqual(self._input(app, "Author id"), "A1")
        self.assertIn("A2", _text(app))
        app.sidebar.radio[0].set_value("Authors and institutions").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self._button(app, "Open coauthor network").click().run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertEqual(app.sidebar.radio[0].value, "Coauthor network")
        self.assertEqual(self._input(app, "Author id"), "A1")

    def test_search_page_shows_sample_paper_link(self):
        app = self._run()
        app.sidebar.radio[0].set_value("Paper search").run()
        self.assertTrue(_ok(app), msg=repr(app.exception))
        self.assertIn("W100", _text(app))


if __name__ == "__main__":
    unittest.main()
