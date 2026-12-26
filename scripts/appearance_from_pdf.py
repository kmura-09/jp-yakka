#!/usr/bin/env python3
"""添付文書 PDF の「製剤の性状」から外観の値をルールで取り出す（LLM を使わない）。

  python3 scripts/appearance_from_pdf.py PDFのフォルダ [--eval]

PDF のファイル名は「薬価コード.pdf」。--eval を付けると、build_appearance.py の
転記表（手で確認した値）と突き合わせて、項目ごとの一致率を出す。

やり方:
  1. 「製剤の性状」の見出しを探し、その段（2段組みの左右どちらか）を見出しの下から
     「4. 効能」の見出しまで切り出す
  2. 1つの添付文書に複数の規格が並ぶとき（1mg/3mg/6mg…）は、規格の並び順から列の位置を決める
  3. ラベル（直径・長径・短径・厚さ・質量/重量/重さ・識別コード/本体表示）と数値を正規表現で取る
  4. 色名と剤形は語彙で探す
取れなかった項目は None のまま返し、人の確認に回す。
"""
import os
import re
import sys
import unicodedata

NUM = r"([0-9]+(?:\.[0-9]+)?)"
FORMS = [  # 先に書いたものを優先
    ("口腔内崩壊錠", r"口腔内崩壊錠|OD錠"),
    ("フィルムコーティング錠", r"フィルム\s*コー\s*ティ?\s*ン?\s*グ?\s*錠|フィルムコート錠|フィルムコーティング"),
    ("糖衣錠", r"糖衣錠"),
    ("硬カプセル", r"硬カプセル"),
    ("軟カプセル", r"軟カプセル"),
    ("素錠", r"素\s*錠|素の錠|裸\s*錠"),
]
COLOR_RE = re.compile(r"(白色[～~〜]帯黄白色|(?:ごく|ごく薄い|ごくうすい|微|淡|うすい|薄い|帯)?(?:赤白|黄白|赤|紅|黄|白|青|緑|褐|灰|黒|だいだい|橙|紫)色)")


def nfkc(s):
    return unicodedata.normalize("NFKC", s)


def section_text(pdf_path):
    """「製剤の性状」の段を切り出した文字列（行のリスト）"""
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages[:3]:
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            heads = [w for w in words if "製剤の性状" in w["text"]]
            if not heads:
                continue
            h = heads[0]
            mid = page.width / 2
            x0, x1 = (0, mid) if h["x0"] < mid else (mid, page.width)
            ends = [w for w in words
                    if w["top"] > h["top"] + 5 and x0 <= w["x0"] < x1
                    and re.match(r"^4\s*[.．]?\s*効能|^効能又は効果|^4\.効能", nfkc(w["text"]))]
            # 「4. 効能」が別の単語に分かれている場合
            if not ends:
                for i, w in enumerate(words[:-1]):
                    if (w["top"] > h["top"] + 5 and x0 <= w["x0"] < x1 and re.fullmatch(r"4\s*[.．]?", nfkc(w["text"]))
                            and "効能" in words[i + 1]["text"]):
                        ends.append(w)
            bottom = min((w["top"] for w in ends), default=page.height)
            crop = page.crop((x0, h["top"] - 1, x1, bottom))
            txt = crop.extract_text(layout=False) or ""
            return [nfkc(l) for l in txt.splitlines() if l.strip()]
    return []


def strength_index(lines, strength, is_od=False):
    """複数規格の表で、対象の品目が何列目か（1列だけなら 0）"""
    if not strength:
        return 0, 1
    for l in lines:
        toks = re.findall(r"([0-9.]+)\s*mg", l)
        if len(toks) < 2 or strength not in toks:
            continue
        if len(set(toks)) == len(toks):
            return toks.index(strength), len(toks)
        # 同じ規格の錠と OD 錠が並ぶ表（「錠5mg」「OD錠5mg」）
        if toks.count(strength) == 2 and len(toks) == 2:
            return (1 if is_od else 0), 2
    return 0, 1


def pick(nums, idx, ncol):
    if not nums:
        return None
    if ncol > 1 and len(nums) >= ncol:
        return nums[idx]
    return nums[0]


LABELS = {"diameter": r"直\s*径|錠\s*径", "length": r"長\s*径", "width": r"短\s*径",
          "thickness": r"厚\s*[さみ]|錠\s*厚", "mass": r"質\s*量|重\s*量|重\s*さ"}


def header_table(lines, idx, ncol):
    """ラベルが1行に並び、数値が後の行に同じ順で並ぶ表（「直径 厚さ 重量 / (mm)(mm)(mg) / 8.1 3.5 185」）"""
    for i, l in enumerate(lines):
        found = sorted((m.start(), k) for k, pat in LABELS.items() for m in re.finditer(pat, l))
        if len(found) < 2 or re.search(r"[0-9]", l):   # 数値が同じ行にあるならラベル付きの値（表の見出しではない）
            continue
        keys = [k for _, k in found]
        for nl in lines[i + 1:i + 8]:
            vals = re.findall(r"(約\s*)?" + NUM + r"\s*(mm|mg|g)?(?![0-9.]*\s*mg「)", nl)
            if len(vals) >= len(keys):
                vals = vals[:len(keys)] if ncol == 1 else vals[idx * len(keys):(idx + 1) * len(keys)] or vals[:len(keys)]
                return {k: (bool(a), float(v), u) for k, (a, v, u) in zip(keys, vals)}
    return {}


def labeled(lines, label_re, idx, ncol):
    """ラベルのある行の数値（約の有無つき）。ラベルの行に無ければ次の行を見る。
    ラベルの直後に数値が来るものを優先する（「寸法・重量」のような見出しを避ける）"""
    hits = []
    for i, l in enumerate(lines):
        for m in re.finditer(label_re, l):
            near = re.match(r"[\s(（mm）):：]*(約\s*)?[0-9]", l[m.end():])
            hits.append((0 if near else 1, i, m))
    for _, i, m in sorted(hits, key=lambda h: (h[0], h[1])):
        l = lines[i]
        for cand in (l[m.end():], lines[i + 1] if i + 1 < len(lines) else ""):
            vals = re.findall(r"(約\s*)?" + NUM + r"\s*(mm|mg|g)?", cand)
            vals = [(bool(a), float(v), u) for a, v, u in vals]
            if vals:
                return pick(vals, idx, ncol)
    return None


def extract(pdf_path, strength=None, is_od=False):
    lines = section_text(pdf_path)
    text = " ".join(lines)
    idx, ncol = strength_index(lines, strength, is_od)
    r = {"lines": len(lines)}

    # 剤形: 改行で切れた語（「フィル／ムコーティング／錠」）も拾えるよう、空白を除いた文でも探す
    flat = re.sub(r"\s+", "", text)
    hits = sorted((m.start(), name) for name, pat in FORMS for m in re.finditer(pat, flat))
    seen = []
    for _, name in hits:
        if name not in seen:
            seen.append(name)
    if seen:
        r["form"] = seen[idx] if ncol > 1 and len(seen) == ncol else seen[0]
    colors = [c for c in COLOR_RE.findall(text)]
    r["color"] = pick(colors, idx, ncol) if colors else None

    ht = header_table(lines, idx, ncol)
    get = lambda k: ht.get(k) or labeled(lines, LABELS[k], idx, ncol)
    # 長径×短径（「直径（mm） 13.6×6.9」「12.6／6.4（長径／短径）」「長径：13.8mm/短径：7.1mm」）
    pairs = re.findall(NUM + r"\s*(?:mm)?\s*[×xX/／]\s*" + NUM + r"(?![0-9])", text)
    lg, sh = get("length"), get("width")
    if pairs and re.search(r"直\s*径|長径|大きさ", text):
        a, b = pick(pairs, idx, ncol)
        r["length"], r["width"] = float(a), float(b)
    elif lg and sh:
        r["length"], r["width"] = lg[1], sh[1]
    else:
        d = get("diameter")
        if d:
            r["diameter"] = d[1]
    t = get("thickness")
    if t:
        r["thickness"] = t[1]
    w = get("mass")
    if w:
        r["mass"] = round(w[1] * 1000, 1) if w[2] == "g" else w[1]
    return r


def evaluate(folder):
    sys.path.insert(0, os.path.dirname(__file__))
    import build_appearance as B
    B.ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    yakka = B.latest_yakka()
    fields = ["form", "color", "size", "thickness", "mass"]
    ok = {f: 0 for f in fields}
    n = 0
    for code, doc, form, cname, outline, dim, th, mass, *_ in B.ROWS:
        path = os.path.join(folder, code + ".pdf")
        if not os.path.exists(path):
            continue
        n += 1
        k = nfkc(yakka[code]["kikaku"])
        st = re.match(r"([0-9.]+)mg", k)
        got = extract(path, st.group(1) if st else None, "OD" in nfkc(yakka[code]["hinmei"]))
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
    print(f"\n{n} 件の一致率: " + ", ".join(f"{f} {ok[f]}/{n}" for f in fields))


if __name__ == "__main__":
    folder = sys.argv[1]
    if "--eval" in sys.argv:
        evaluate(folder)
    else:
        for f in sorted(os.listdir(folder)):
            if f.endswith(".pdf"):
                print(f, extract(os.path.join(folder, f)))
