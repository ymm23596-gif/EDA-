import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tempfile import TemporaryDirectory

from PIL import Image

import preview_audit as pa

pages = [{"uuid": str(i)} for i in range(6)]
with TemporaryDirectory(dir=CASE) as folder:
    d = Path(folder)
    images = {}
    for i in range(5):
        path = d / f"{i}.png"
        images[str(i)] = path
        im = Image.new("RGBA", (20, 20), "white")
        if i == 0:
            im = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
        if i >= 2:
            im.putpixel((1, 1), (5, 9, 8, 255))
        im.save(path)
    images["4"].write_bytes(b"broken")
    first = pa.audit(pages, images)
    assert first["pending"] == list("012345")
    assert first["previews"]["0"]["reason"] == "透明画布"
    assert first["previews"]["1"]["reason"] == "单色画布"
    assert "重复" in first["previews"]["2"]["reason"]
    assert "损坏" in first["previews"]["4"]["reason"]
    calls = []

    def simulate(code, *, project, uuid, path):
        calls.append(uuid)
        im = Image.new("RGB", (20, 20), "white")
        if uuid != "1" or calls.count("1") == 2:
            im.putpixel((int(uuid), 1), (20, 8, 25))
        im.save(path)
        return {"uuid": uuid, "size": Path(path).stat().st_size}

    out = d / "out"
    out.mkdir()
    got, result = pa.recapture(simulate, "project", pages, images, out)
    assert calls == list("0123451") and result["complete"] and len(got) == 6
    assert pa.audit(pages, images) == first
    for fn in (
        lambda: pa.audit(pages + [pages[0]], images),
        lambda: pa.audit(pages, dict(images, extra=out)),
        lambda: pa.recapture(simulate, "project", pages, images, out),
    ):
        try:
            fn()
        except ValueError:
            pass
        else:
            raise AssertionError("未阻断无效输入")
print(
    json.dumps(
        {
            "passed": True,
            "pages": 6,
            "first_pending": 6,
            "retried_again": 1,
            "pending": 0,
        }
    )
)
