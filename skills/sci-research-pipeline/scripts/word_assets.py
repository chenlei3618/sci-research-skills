"""Fill diagram slots in a new copy of a preformatted Word draft. Never touch original."""

import csv
import io
import re
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET

from blueprint import label, TOKEN
from project import inside, read, require

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
O = "{urn:schemas-microsoft-com:office:office}"


def inspect_word(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as doc:
        xml = ET.fromstring(doc.read("word/document.xml"))
        embedded = {
            n: doc.read(n) for n in doc.namelist() if n.startswith("word/embeddings/")
        }
        progids = [a.get("ProgID") for a in xml.iter(O + "OLEObject")]
    return embedded, progids


def validate(root, doc, assets, source):
    """Match titles, exact embedded bytes, table rows and unresolved labels."""
    body = [" ".join(p.text.split()) for p in doc.paragraphs]
    require(not any("[[" in t for t in body), "unresolved Word source tokens")
    images = Counter(
        rel.target_part.blob
        for rel in doc.part.rels.values()
        if not rel.is_external and rel.reltype.endswith("/image")
    )
    tables = [[[c.text.strip() for c in r.cells] for r in t.rows] for t in doc.tables]
    labels = {a["id"]: label(a) for a in assets}
    expected = [labels[key] for kind, key in TOKEN.findall(source) if kind == "REF"]
    captions = set()
    for a in assets:
        for en in (False, True):
            text = " ".join(
                (label(a, en) + " " + a["title_en" if en else "title_zh"]).split()
            )
            require(body.count(text) == 1, f"expected one standalone caption: {text}")
            captions.add(text)
        path = inside(root, a["file"])
        if a["kind"] == "table":
            cells = [
                [c.strip() for c in row] for row in csv.reader(io.StringIO(read(path)))
            ]
            require(cells in tables, "Word table differs from CSV: " + a["id"])
        else:
            require(
                path.read_bytes() in images,
                "missing or altered image in Word: " + a["id"],
            )
    refs = [
        kind + " " + n
        for t in body
        if t not in captions
        for kind, n in re.findall(r"([图表])\s*(\d+)", t)
    ]
    require(refs == expected, "Word references differ from the annotated manuscript")


def fill(root, path, plan, width, source):
    from docx import Document
    from docx.shared import Mm
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    require(0 < width <= 300, "invalid figure width in mm")
    original = path.read_bytes()
    doc = Document(io.BytesIO(original))
    placeholders = {
        a["id"]: a for a in plan["assets"] if a["kind"] not in ("result", "table")
    }
    used = set()
    for p in doc.paragraphs:
        match = re.fullmatch(r"\[\[FIG:([a-zA-Z0-9_-]+)\]\]", p.text.strip())
        if not match:
            continue
        key = match[1]
        require(
            key in placeholders and key not in used,
            "unexpected or repeated Word slot " + key,
        )
        require(
            not any(
                n.tag in {W + "drawing", W + "object", W + "fldChar"}
                for n in p._p.iter()
            ),
            "slot paragraph must contain only the placeholder",
        )
        used.add(key)
        image = inside(root, placeholders[key]["file"])
        p.clear()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(image), width=Mm(width))
    require(
        used == set(placeholders),
        "missing Word slots: " + str(set(placeholders) - used),
    )
    validate(root, doc, plan["assets"], source)
    buf = io.BytesIO()
    doc.save(buf)
    blob = buf.getvalue()
    require(
        inspect_word(original) == inspect_word(blob), "embedded objects changed on save"
    )
    validate(root, Document(io.BytesIO(blob)), plan["assets"], source)
    return blob
