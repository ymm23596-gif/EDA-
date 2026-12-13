"""实体导出与文件读回，长度单位 mm。"""

import math
import struct
import xml.etree.ElementTree as ET
from collections import Counter
from zipfile import ZIP_DEFLATED, ZipFile

from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message, Message_Fail
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS

from m10_model import solid, volume

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"


def mesh(shape):
    mesher = BRepMesh_IncrementalMesh(shape, 0.04, False, 0.2, False)
    if not mesher.IsDone():
        raise ValueError("网格生成失败")
    it = TopExp_Explorer(shape, TopAbs_FACE)
    tris = []
    while it.More():
        face = TopoDS.Face_s(it.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        for i in range(1, tri.NbTriangles() + 1):
            ids = tri.Triangle(i).Get()
            if face.Orientation() == TopAbs_REVERSED:
                ids = ids[::-1]
            pts = [tri.Node(n).Transformed(loc.Transformation()) for n in ids]
            tris.append(tuple(tuple(round(v, 6) for v in p.Coord()) for p in pts))
        it.Next()
    return tris


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def validate(tris, expected):
    edges = Counter()
    vol = 0
    for a, b, c in tris:
        if len({a, b, c}) != 3:
            raise ValueError("网格含退化三角形")
        for x, y in ((a, b), (b, c), (c, a)):
            edges[x, y] += 1
        vol += sum(x * y for x, y in zip(a, cross(b, c))) / 6
    if not edges or any(count != 1 or edges[b, a] != 1 for (a, b), count in edges.items()):
        raise ValueError("网格存在非流形或开口边")
    if not math.isclose(vol, expected, rel_tol=0.002, abs_tol=0.0001):
        raise ValueError("读回实体体积不符")


def stl(path, tris):
    with path.open("wb") as f:
        f.write(b"Enclosure millimeters".ljust(80, b"\0") + struct.pack("<I", len(tris)))
        for a, b, c in tris:
            normal = cross(tuple(y - x for x, y in zip(a, b)), tuple(y - x for x, y in zip(a, c)))
            length = math.hypot(*normal)
            f.write(struct.pack("<12fH", *(v / length for v in normal), *a, *b, *c, 0))
    data = path.read_bytes()
    if len(data) != 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
        raise ValueError("STL 长度异常")
    return [(row[3:6], row[6:9], row[9:12]) for row in struct.iter_unpack("<12fH", data[84:])]


def model3mf(path, tris):
    root = ET.Element("model", xmlns=NS, unit="millimeter")
    obj = ET.SubElement(ET.SubElement(root, "resources"), "object", id="1", type="model")
    m = ET.SubElement(obj, "mesh")
    vertices = ET.SubElement(m, "vertices")
    faces = ET.SubElement(m, "triangles")
    index = {}
    for tri in tris:
        for v in tri:
            if v not in index:
                index[v] = len(index)
                ET.SubElement(vertices, "vertex", {k: str(n) for k, n in zip("xyz", v)})
        ET.SubElement(faces, "triangle", {f"v{i}": str(index[v]) for i, v in enumerate(tri, 1)})
    ET.SubElement(ET.SubElement(root, "build"), "item", objectid="1")
    rel = ET.Element("Relationships", xmlns=REL)
    ET.SubElement(
        rel,
        "Relationship",
        Id="rel0",
        Target="/3D/3dmodel.model",
        Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel",
    )
    types = ET.Element("Types", xmlns=CONTENT)
    for ext, mime in (
        ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
        ("model", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"),
    ):
        ET.SubElement(types, "Default", Extension=ext, ContentType=mime)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, tree in (
            ("3D/3dmodel.model", root),
            ("_rels/.rels", rel),
            ("[Content_Types].xml", types),
        ):
            archive.writestr(name, ET.tostring(tree, encoding="utf-8", xml_declaration=True))
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("3D/3dmodel.model"))
        pts = [tuple(float(v.attrib[k]) for k in "xyz") for v in root.iter("{" + NS + "}vertex")]
        return [
            tuple(pts[int(t.attrib[f"v{i}"])] for i in (1, 2, 3))
            for t in root.iter("{" + NS + "}triangle")
        ]


def export(body, name, formats, folder):
    expected = volume(body)
    tris = mesh(body) if {"stl", "3mf"}.intersection(formats) else None
    for fmt in formats:
        path = folder / (name + "." + fmt)
        if fmt == "step":
            writer = STEPControl_Writer()
            printers = [(p, p.GetTraceLevel()) for p in Message.DefaultMessenger_s().Printers()]
            try:
                for printer, _ in printers:
                    printer.SetTraceLevel(Message_Fail)
                if (
                    writer.Transfer(body, STEPControl_AsIs) != IFSelect_RetDone
                    or writer.Write(str(path)) != IFSelect_RetDone
                ):
                    raise ValueError("STEP 写入失败")
            finally:
                for printer, level in printers:
                    printer.SetTraceLevel(level)
            reader = STEPControl_Reader()
            if reader.ReadFile(str(path)) != IFSelect_RetDone or reader.TransferRoots() != 1:
                raise ValueError("STEP 读回失败")
            if not math.isclose(volume(solid(reader.OneShape())), expected, rel_tol=1e-6):
                raise ValueError("STEP 体积不符")
        elif fmt in ("stl", "3mf"):
            validate((stl if fmt == "stl" else model3mf)(path, tris), expected)
        else:
            raise ValueError("未知格式")
