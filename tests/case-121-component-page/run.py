import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from html.parser import HTMLParser
from urllib.parse import unquote

from component_index import plan
from component_page import build
from project_limits import METRICS
from workbench import catalog


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = {}
        self.links = 0
        self.tests = []
        self.card = None

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "article":
            self.card = attr["id"]
            assert self.card not in self.cards
            self.tests = []
            self.cards[self.card] = (
                attr["data-kind"],
                attr["data-tests"].split(),
                self.tests,
            )
        if tag == "input" and attr["type"] == "checkbox":
            assert attr["value"] == self.card
        if tag == "a":
            path = unquote(attr["href"])
            assert path.startswith("../../../")
            target = (ROOT / path[9:]).resolve()
            assert target.is_relative_to(ROOT) and target.is_file(), path
            self.links += 1
            if target.name == "run.py":
                self.tests.append(target.parent.name)
        assert "src" not in attr


doc = build(ROOT)
audit = Audit()
audit.feed(doc)
audit.close()
assert len(audit.cards) == 100
full = plan(ROOT)
for row in full["parts"]:
    assert audit.cards[row["code"]] == (
        row["category"],
        [s.split("-")[1] for s in row["cases"]],
        row["cases"],
    )
assert all(k in doc for fields in METRICS.values() for k in fields.split())
assert all(f"data.{x['source']}" in doc for x in catalog()["groups"].values())
assert "@cards@" not in doc and "data.trace" in doc and "--isolated --jobs 4" in doc
print(
    json.dumps(
        {
            "passed": True,
            "parts": len(audit.cards),
            "links_verified": True,
            "external_assets": False,
        },
        ensure_ascii=False,
    )
)
