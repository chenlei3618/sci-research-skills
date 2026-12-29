"""Inspect basic editability of scientific diagram slides using the standard library."""
import argparse
import json
import posixpath
import xml.etree.ElementTree as ET
from zipfile import ZipFile


def inspect(filename, pages=1):
    with ZipFile(filename) as doc:
        p = ET.fromstring(doc.read("ppt/presentation.xml"))
        size = p.find("{*}sldSz")
        rel = ET.fromstring(doc.read("ppt/_rels/presentation.xml.rels"))
        links = {e.get("Id"): e.get("Target") for e in rel}
        slides = p.findall("{*}sldIdLst/{*}sldId")
        warnings, info = [], []
        if len(slides) != pages:
            warnings.append(f"Expected {pages} slides, found {len(slides)}")
        for i, ident in enumerate(slides, 1):
            rid = next(v for k, v in ident.items() if k.endswith("}id"))
            path = posixpath.normpath(posixpath.join("ppt", links[rid])).lstrip("/")
            root = ET.fromstring(doc.read(path)).find("{*}cSld/{*}spTree")
            def elements(tag):
                return root.findall(".//{*}" + tag)
            shapes = elements("sp")
            texts = sum(any((t.text or "").strip() for t in s.findall(".//{*}t"))
                        for s in shapes)
            metrics = dict(slide=i, text_shapes=texts, other_shapes=len(shapes)-texts,
                           connectors=len(elements("cxnSp")), groups=len(elements("grpSp")),
                           pictures=len(elements("pic")), charts=len(elements("chart")),
                           tables=len(elements("tbl")), equations=len(elements("oMath")))
            info.append(metrics)
            if not (texts or metrics["tables"] or metrics["charts"] or metrics["equations"]):
                warnings.append(f"Slide {i} has no detected editable text or native evidence")
            if not any(metrics[k] for k in ("other_shapes", "connectors", "charts", "tables")):
                warnings.append(f"Slide {i} needs manual inspection of diagram elements")
            for picture in root.findall(".//{*}pic"):
                extent = picture.find("{*}spPr/{*}xfrm/{*}ext")
                if extent is not None and size is not None and all(
                        int(extent.get(k)) >= 0.94 * int(size.get(k)) for k in ("cx", "cy")):
                    warnings.append(f"Slide {i} contains a near-full-slide image")
        return {"slides": info, "review": warnings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--pages", type=int, default=1)
    args = parser.parse_args()
    result = inspect(args.file, args.pages)
    print(json.dumps(result, indent=2))
    raise SystemExit(1 if result["review"] else 0)
