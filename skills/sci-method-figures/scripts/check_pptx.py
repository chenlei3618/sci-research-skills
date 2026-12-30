"""Inspect PPTX structure and explicit run styles without Office. Render separately."""
import argparse
import json
import posixpath
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from zipfile import BadZipFile, ZipFile


def references(doc, part):
    directory, name = posixpath.split(part)
    rel = posixpath.join(directory, "_rels", name + ".rels")
    if rel not in doc.namelist():
        return {}
    links = {}
    for link in ET.fromstring(doc.read(rel)):
        if link.get("TargetMode") != "External":
            part = posixpath.normpath(posixpath.join(directory, link.attrib["Target"])).lstrip("/")
            links[link.attrib["Id"]] = part
    return links


def relation(obj, key="id"):
    return next((v for k, v in obj.items() if k.endswith("}" + key)), None)


def style_counts(root):
    """Report unverified runs separately from explicit violations."""
    counts = Counter(checked=0, mismatch=0, unresolved=0)
    for paragraph in root.findall(".//{*}p"):
        default = paragraph.find("{*}pPr/{*}defRPr")
        for run in paragraph.findall("{*}r"):
            text = run.findtext("{*}t", "").strip()
            if not text:
                continue
            props = [prop for prop in (run.find("{*}rPr"), default) if prop is not None]
            bold = next((p.attrib["b"] for p in props if "b" in p.attrib), None)
            families = []
            if any(ch.isascii() and ch.isalnum() for ch in text):
                families.append(("latin", {"times new roman", "times new roman bold", "times new roman bold italic"}))
            if any("\u3400" <= ch <= "\u9fff" for ch in text):
                families.append(("ea", {"simsun", "宋体"}))
            invalid = bold in ("0", "false", "off")
            unknown = bold not in ("1", "true", "on") or not families
            for tag, expected in families:
                face = next((r.get("typeface", "") for p in props for r in p.findall("{*}" + tag)), "")
                if not face or face.startswith("+"):
                    unknown = True
                elif face.casefold() not in expected:
                    invalid = True
            counts["mismatch" if invalid else "unresolved" if unknown else "checked"] += 1
    return dict(counts)


def pictures(parent, scale=(1., 1.)):
    """Account for scaled groups when estimating picture size. Rotation is not modeled."""
    for pic in parent.findall("{*}pic"):
        extent = pic.find("{*}spPr/{*}xfrm/{*}ext")
        if extent is not None:
            yield [factor * int(extent.attrib[k]) for k, factor in zip(("cx", "cy"), scale)]
    for group in parent.findall("{*}grpSp"):
        ext = group.find("{*}grpSpPr/{*}xfrm/{*}ext")
        child = group.find("{*}grpSpPr/{*}xfrm/{*}chExt")
        factors = scale
        if ext is not None and child is not None:
            factors = tuple(s * int(ext.attrib[k]) / max(1, int(child.attrib[k]))
                            for k, s in zip(("cx", "cy"), scale))
        yield from pictures(group, factors)


def inspect(filename, pages=1, strict_style=False):
    if pages < 1:
        raise ValueError("pages must be positive")
    with ZipFile(filename) as doc:
        parts = set(doc.namelist())
        p = ET.fromstring(doc.read("ppt/presentation.xml"))
        size = p.find("{*}sldSz")
        links = references(doc, "ppt/presentation.xml")
        slides = p.findall("{*}sldIdLst/{*}sldId")
        warnings, info = [], []
        if len(slides) != pages:
            warnings.append(f"Expected {pages} slides, found {len(slides)}")
        for i, ident in enumerate(slides, 1):
            path = links[relation(ident)]
            slide = ET.fromstring(doc.read(path))
            root = slide.find("{*}cSld/{*}spTree")
            if root is None:
                raise ValueError(f"No shape tree on slide {i}")
            assets = references(doc, path)

            def elements(tag):
                return root.findall(".//{*}" + tag)

            shapes = elements("sp")
            texts = sum(any((t.text or "").strip() for t in s.findall(".//{*}t"))
                        for s in shapes)
            metrics = dict(slide=i, text_shapes=texts, other_shapes=len(shapes)-texts,
                           connectors=len(elements("cxnSp")), groups=len(elements("grpSp")),
                           pictures=len(elements("pic")), charts=len(elements("chart")),
                           tables=len(elements("tbl")), equations=len(elements("oMath")),
                           run_style=style_counts(root))
            info.append(metrics)
            if strict_style and metrics["run_style"]["mismatch"]:
                warnings.append(f"Slide {i} has explicit font or weight mismatches")
            if not (texts or metrics["tables"] or metrics["charts"] or metrics["equations"]):
                warnings.append(f"Slide {i} has no detected editable text or native evidence")
            if not any(metrics[k] for k in ("other_shapes", "connectors", "charts", "tables", "equations")):
                warnings.append(f"Slide {i} needs manual inspection of diagram elements")
            if slide.find("{*}cSld/{*}bg//{*}blip") is not None:
                warnings.append(f"Slide {i} has a picture background, inspect editability")
            for width, height in pictures(root):
                if size is not None and (width >= 0.94 * int(size.attrib["cx"]) and
                                         height >= 0.94 * int(size.attrib["cy"])):
                    warnings.append(f"Slide {i} contains a near-full-slide image")
            for img in elements("blip"):
                if assets.get(relation(img, "embed")) not in parts:
                    warnings.append(f"Slide {i} has a linked or missing picture")
            for chart in elements("chart"):
                part = assets.get(relation(chart))
                if part not in parts:
                    warnings.append(f"Slide {i} has a missing chart part")
                    continue
                ext = ET.fromstring(doc.read(part)).find("{*}externalData")
                target = references(doc, part).get(relation(ext)) if ext is not None else None
                if target not in parts:
                    warnings.append(f"Slide {i} chart {part} has no detectable embedded data source")
        return {"slides": info, "review": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--strict-style", action="store_true", help="flag explicit run font/weight violations")
    args = parser.parse_args()
    try:
        result = inspect(args.file, args.pages, args.strict_style)
    except (OSError, ET.ParseError, KeyError, ValueError, BadZipFile) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result["review"] else 0


if __name__ == "__main__":
    sys.exit(main())
