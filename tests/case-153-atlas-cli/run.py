import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import hashlib
import re
import subprocess
import tempfile
from copy import deepcopy

from sheet_atlas_cli import generate

demo = CASE / "sample"
source = demo / "atlas.json"
obj = json.loads(source.read_text("utf8"))
original = generate(source)
assert original["pins"] == 3 and original["pages"] == 1 and not original["written"]
blocked = 0
with tempfile.TemporaryDirectory(dir=CASE) as temp:
    here = Path(temp)
    manifest = here / "atlas.json"
    snapshot = (demo / "sheet.svg").read_bytes()
    (here / "sheet.svg").write_bytes(snapshot)

    def put(row):
        manifest.write_text(json.dumps(row, ensure_ascii=False), encoding="utf8")

    def reject(row, out="bad.html"):
        global blocked
        put(row)
        try:
            generate(manifest, out)
        except (ValueError, OSError):
            blocked += 1
        else:
            raise AssertionError("错误快照未拦截")
        assert not (here / "bad.html").exists()

    put(obj)
    run = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "src/sheet_atlas_cli.py"),
            str(manifest),
            "--output",
            "read.html",
        ],
        check=False,
        capture_output=True,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    data = json.loads(run.stdout)
    page = (here / "read.html").read_bytes()
    result = hashlib.sha256(page).hexdigest()
    assert result == data["sha256"] == original["sha256"] and data["written"]
    info = json.loads(
        re.search(r'id="payload">(.*?)</script>', page.decode("utf8"), re.DOTALL)[1]
    )
    rows = info["pages"][0]["rows"]
    assert rows[0][3][0][2] == "VCC" and rows[1][3][0][2] == "vcc"
    for path in [
        "read.html",
        "../outside.html",
        "drive:name.html",
        "CON.html",
        "other.svg",
        "missing/out.html",
        "x\\..\\dir.html",
    ]:
        reject(obj, path)
    assert (here / "read.html").read_bytes() == page
    for path in [
        "../sheet.svg",
        (here / "sheet.svg").absolute().as_posix(),
        "//share/file.svg",
        "./sheet.svg",
        "https://example.invalid/f.svg",
        "..\\sheet.svg",
        "file.svg:more",
    ]:
        bad = deepcopy(obj)
        bad["pages"][0]["current"]["svg"] = path
        reject(bad)
    for key in obj["expected"]:
        bad = deepcopy(obj)
        bad["expected"][key] += 1
        reject(bad)
    for index, value in [(2, 1), (3, 20), (5, "none-pin")]:
        bad = deepcopy(obj)
        bad["pages"][0]["current"]["items"][0]["pins"][0][index] = value
        reject(bad)
    bad = deepcopy(obj)
    bad["extra"] = 0
    reject(bad)
    bad = deepcopy(obj)
    bad["pages"][0]["current"]["sha256"] = "0" * 64
    reject(bad)
    bad = deepcopy(obj)
    bad["pages"][0]["pairs"] = [["a", "b"]]
    bad["expected"]["pairs"] = 1
    reject(bad)
    prior = deepcopy(obj)
    prior["reference"] = "A0"
    prior["pages"][0]["prior"] = deepcopy(obj["pages"][0]["current"])
    prior["pages"][0]["pairs"] = [["a", "b"]]
    prior["expected"]["pairs"] = 1
    put(prior)
    assert generate(manifest)["pairs"] == 1
    prior["pages"][0]["prior"]["items"][0]["pins"][0][6] = "vcc"
    reject(prior)
    put(obj)
    manifest.write_text(
        '{"schema":"other",' + manifest.read_text("utf8")[1:], encoding="utf8"
    )
    bad = subprocess.run(
        [sys.executable, "-B", str(ROOT / "src/sheet_atlas_cli.py"), str(manifest)],
        check=False,
        capture_output=True,
        timeout=20,
    )
    assert bad.returncode == 2 and b"Traceback" not in bad.stderr
    blocked += 1
print(json.dumps({"passed": True, "pins": 3, "blocked": blocked, "release": False}))
