#!/usr/bin/env python3
"""電子添文 XML（新様式）の「製剤の性状」から外観の値を取り出す（LLM を使わない）。

  python3 scripts/appearance_from_xml.py XMLのフォルダ [--eval]

フォルダの下を再帰的に探し、*.xml を読む。
販売名ごとの性状（<PropertyForBrand ref=...>）を、<DetailBrandName> の YJ コードで品目に対応づける。
複数規格が1文書に並んでいても列の推測は要らない。

値の取り方:
  - タグがあるもの: <SizeDiameter> <SizeLongDiameter> <SizeShortDiameter> <SizeThickness> <Weight> <ColorTone> <Formulation> <IdCode>
  - 会社が「その他の項目」（<OtherProperty> の項目名＋内容）に書いたもの: 項目名と内容を PDF 用と同じ規則で読む
  - 値は自由記述（「約8mm」「0.25g」）なので、数値と単位は正規表現で取る
--eval: build_appearance.py の転記表（手で確認した値）と突き合わせて一致率を出す。
"""
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from appearance_from_pdf import COLOR_RE, FORMS, NUM, LABELS, nfkc, labeled  # noqa: E402


DEC = r"([0-9]+\.[0-9]+)"   # 長径×短径は小数で書かれる（「1/2割線」と区別する）


def local(tag):
    return tag.rsplit("}", 1)[-1]


def text_of(el):
    return nfkc(re.sub(r"\s+", " ", "".join(el.itertext())).strip()) if el is not None else ""


def child(el, name):
    for c in el.iter():
        if local(c.tag) == name:
            return c
    return None


def number(s):
    m = re.search(r"(約\s*)?" + NUM + r"\s*(mm|mg|g)?", s or "")
    if not m:
        return None
    v = float(m.group(2))
    return round(v * 1000, 1) if m.group(3) == "g" else v


def brands(root):
    out = {}
    for b in root.iter():
        if local(b.tag) == "DetailBrandName":
            yj = child(b, "YJCode")
            out[b.get("id")] = {"yj": text_of(yj), "name": text_of(child(b, "ApprovalBrandName"))}
    return out


def parse_table(pt):
    tagged = {local(c.tag): c for c in pt}
    size = tagged.get("Size")
    sz = {local(c.tag): text_of(c) for c in size} if size is not None else {}
    others = []
    for op in pt:
        if local(op.tag) == "OtherProperty":
            contents = [text_of(c) for c in op if local(c.tag) == "Content"]
            others.append((text_of(child(op, "CategoryName")), " ".join(contents)))
    # <Size> の中の <OtherSize>（「重量 185mg」など）も項目として読む
    if size is not None:
        others += [("", text_of(c)) for c in size if local(c.tag) == "OtherSize"]
    other_lines = [f"{c} {v}" for c, v in others]
    form_text = " ".join([text_of(tagged.get("Formulation")), text_of(tagged.get("ColorTone"))] + other_lines)
    r = {"source_tags": sorted(tagged)}

    # 販売名ごとに分かれているので列の推測は要らない。語彙の優先順（OD錠が先）で決める
    flat = re.sub(r"\s+", "", form_text)
    for name, pat in FORMS:
        if re.search(pat, flat):
            r["form"] = name
            break
    for src in (text_of(tagged.get("ColorTone")), text_of(tagged.get("Formulation")), " ".join(other_lines)):
        m = COLOR_RE.search(src)
        if m:
            r["color"] = m.group(1)
            break

    approx = set()
    for k, f in (("SizeDiameter", "size"), ("SizeLongDiameter", "size"), ("SizeThickness", "thickness")):
        if "約" in sz.get(k, ""):
            approx.add(f)
    if "約" in text_of(tagged.get("Weight")):
        approx.add("mass")
    r["approx"] = approx
    lg, sh = number(sz.get("SizeLongDiameter")), number(sz.get("SizeShortDiameter"))
    d, t = number(sz.get("SizeDiameter")), number(sz.get("SizeThickness"))
    # 「直径」の欄に「13.6×6.9」と書く会社がある
    pair = re.search(DEC + r"\s*(?:mm)?\s*[×xX/／]\s*" + DEC, sz.get("SizeDiameter", ""))
    if lg and sh:
        r["length"], r["width"] = lg, sh
    elif pair:
        r["length"], r["width"] = float(pair.group(1)), float(pair.group(2))
    elif d:
        r["diameter"] = d
    if t:
        r["thickness"] = t
    w = number(text_of(tagged.get("Weight")))
    if w:
        r["mass"] = w

    # タグに無い値は「その他の項目」から（PDF と同じ規則）
    if others:
        idx, ncol = 0, 1
        if "diameter" not in r and "length" not in r:
            pair = re.search(DEC + r"\s*(?:mm)?\s*[×xX/／]\s*" + DEC, " ".join(other_lines))
            l2, s2 = labeled(other_lines, LABELS["length"], idx, ncol), labeled(other_lines, LABELS["width"], idx, ncol)
            if pair:
                r["length"], r["width"] = float(pair.group(1)), float(pair.group(2))
            elif l2 and s2:
                r["length"], r["width"] = l2[1], s2[1]
            else:
                d2 = labeled(other_lines, LABELS["diameter"], idx, ncol)
                if d2:
                    r["diameter"] = d2[1]
        if "thickness" not in r:
            t2 = labeled(other_lines, LABELS["thickness"], idx, ncol)
            if t2:
                r["thickness"] = t2[1]
                if t2[0]:
                    approx.add("thickness")
        if "mass" not in r:
            w2 = labeled(other_lines, LABELS["mass"], idx, ncol)
            if w2:
                r["mass"] = round(w2[1] * 1000, 1) if w2[2] == "g" else w2[1]
                if w2[0]:
                    approx.add("mass")
    # 形と割線は文で書かれていれば拾う（「楕円形の」「割線入り」）
    if re.search(r"長円形|カプセル形", flat):
        r["outline"] = "長円形"
    elif re.search(r"楕円|だ円", flat):
        r["outline"] = "だ円形"
    elif re.search(r"(?<![楕だ長])円形", flat):
        r["outline"] = "円形"
    if re.search(r"割線", flat):
        r["score"] = True
    r["idcode"] = text_of(tagged.get("IdCode")) or next((v for c, v in others if re.search("本体表示|識別", c)), "")
    return r


def makers(root):
    """製造販売元の社名（無ければ最初の社名）"""
    names = []
    for m in root.iter():
        if local(m.tag) == "Manufacturer":
            kind, name = text_of(child(m, "TypeOfIndustry")), text_of(child(m, "Name"))
            names.append((0 if "製造販売" in kind else 1, name))
    return sorted(names)[0][1] if names else ""


def extract_zip(path):
    """キャッシュの ZIP（文書番号.zip）から、YJ コード → 値"""
    import zipfile
    doc = os.path.basename(path)[:-4]
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.endswith(".xml")), None)
        if name is None:
            return {}
        root = ET.fromstring(z.read(name))
    out = extract_root(root)
    maker = makers(root)
    for v in out.values():
        v["doc"], v["maker"] = doc, maker
    return out


def extract_file(path):
    return extract_root(ET.parse(path).getroot())


def extract_root(root):
    bmap = brands(root)
    out = {}
    for pb in root.iter():
        if local(pb.tag) != "PropertyForBrand":
            continue
        b = bmap.get(pb.get("ref"), {})
        pt = child(pb, "PropertyTable")
        if pt is not None and b.get("yj"):
            out[b["yj"]] = {"name": b["name"], **parse_table(pt)}
    return out


def extract_dir(folder):
    out = {}
    for f in sorted(glob.glob(os.path.join(folder, "**", "*.xml"), recursive=True)):
        try:
            out.update(extract_file(f))
        except ET.ParseError as e:
            print(f"読めない XML: {f}: {e}", file=sys.stderr)
    return out


def evaluate(folder):
    import build_appearance as B
    B.ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    yakka = B.latest_yakka()
    got_all = extract_dir(folder)
    fields = ["form", "color", "size", "thickness", "mass"]
    ok = {f: 0 for f in fields}
    n = 0
    for code, doc, form, cname, outline, dim, th, mass, *_ in B.ROWS:
        got = got_all.get(code)
        if got is None:
            print(f"{code} XML に該当品目なし")
            continue
        n += 1
        exp = {"form": form, "color": cname, "thickness": th, "mass": mass,
               "size": dim if isinstance(dim, tuple) else (dim,)}
        gsize = (got.get("length"), got.get("width")) if "length" in got else (got.get("diameter"),)
        res = {
            "form": got.get("form") == form,
            "color": got.get("color") == nfkc(cname),
            "size": gsize == exp["size"],
            "thickness": got.get("thickness") == th,
            "mass": (mass is None and got.get("mass") is None) or got.get("mass") == mass,
        }
        for f in fields:
            ok[f] += res[f]
        bad = [f"{f}: {got.get(f) if f != 'size' else gsize} ≠ {exp[f]}" for f in fields if not res[f]]
        print(f"{code} {yakka[code]['hinmei'][:24]:<24} {'OK' if not bad else '; '.join(bad)}")
    total = sum(ok.values())
    print(f"\n{n} 件の一致率: " + ", ".join(f"{f} {ok[f]}/{n}" for f in fields) + f"（項目単位 {total}/{n * len(fields)}）")


if __name__ == "__main__":
    folder = sys.argv[1]
    if "--eval" in sys.argv:
        evaluate(folder)
    else:
        for yj, r in extract_dir(folder).items():
            print(yj, r)
