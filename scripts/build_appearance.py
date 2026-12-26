#!/usr/bin/env python3
"""製剤の外観: 手元の電子添文 XML（.cache/pmda/xml/）から docs/data/appearance.json を作る。

XML は scripts/appearance_fetch.py で、成分を指定して少しずつ取る（PMDA は自動巡回を認めていない）。
値は scripts/appearance_from_xml.py の規則で取り出す（LLM は使わない）。人の確認前なので needs_review=True。
大きさ・色などの事実だけを持ち、添付文書の文章・画像・原文(raw)は公開データに入れない
（schema/APPEARANCE.md「公開データの決まり」）。

下の ROWS は、試作の25品目を Claude が PDF から手で転記した値。抽出規則の検証（--eval）と、
XML に値が無いとき（寸法が図の中にしかない場合など）の補完にだけ使う。

使い方: python3 scripts/build_appearance.py [リポジトリのルート]
"""
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..")
LICENSE = "事実情報（剤形・色・大きさ・質量・識別表示）のみ抽出。添付文書の文章・画像は再配布しない"

# 列: 薬価コード, 添付文書番号, 剤形, 色名, 輪郭, 直径 or (長径,短径), 厚さ, 質量, 割線, 識別表示[(面, 文字, 対象)], 約の項目, 輪郭の出どころ
#   輪郭の出どころ: "text"=性状に「円形」「楕円形」と書いてある / "image"=外形図を見て判定 / "infer"=直径1つ→円形、長径×短径→だ円形と推定
#   割線: True / None(記載なし)
#   約: 原文に「約」がある項目（"d","t","m"）
ROWS = [
    # デスロラタジン 5mg
    ("4490032F1023", "181615_4490032F1023_2_06", "フィルムコーティング錠", "うすい赤色", "円形", 6.4, 3.0, 107, None, [("不明", "C5", "本体")], "m", "text"),
    ("4490032F1040", "300119_4490032F1040_1_01", "フィルムコーティング錠", "うすい赤色", "円形", 6.5, 2.8, 104, None, [("不明", "デスロラタジン 5 サワイ", "本体")], "m", "infer"),
    ("4490032F2020", "480235_4490032F2020_1_01", "口腔内崩壊錠", "うすい赤色", "円形", 6.5, 3.1, 112, None, [("不明", "デスロラタジン 5 OD トーワ", "本体")], "", "infer"),
    # アジスロマイシン 250mg
    ("6149004F1028", "672212_6149004F1028_3_03", "フィルムコーティング錠", "白色", "長円形", (13.6, 6.9), 5.6, None, None, [("表面", "Pfizer", "本体"), ("裏面", "ZTM 250", "本体")], "", "image"),
    ("6149004F1036", "380087_6149004F1036_1_13", "フィルムコーティング錠", "白色～帯黄白色", "だ円形", (13.8, 7.1), 5.5, 468, None, [("不明", "AZM EP", "本体"), ("不明", "AZM250", "本体")], "", "infer"),
    ("6149004F1125", "300119_6149004F1125_1_10", "フィルムコーティング錠", "白色", "だ円形", (13.6, 6.9), 5.6, 468, None, [("不明", "アジスロマイシン 250 SW", "本体")], "m", "infer"),
    ("6149004F1141", "400186_6149004F1141_1_11", "フィルムコーティング錠", "白色", "だ円形", (12.7, 6.5), 5.1, 370, None, [("表面", "A250", "本体"), ("不明", "TTS-668", "不明")], "dtm", "infer"),
    ("6149004F1168", "480235_6149004F1168_1_12", "フィルムコーティング錠", "白色", "だ円形", (12.6, 6.4), 4.9, 298, None, [("不明", "Tw718", "本体")], "", "infer"),
    # リナグリプチン 5mg
    ("3969014F1024", "650168_3969014F1024_1_21", "フィルムコーティング錠", "淡赤色", "円形", 8.0, 3.5, 185, None, [("不明", "D5", "本体")], "dtm", "infer"),
    ("3969014F1032", "380087_3969014F1032_1_01", "フィルムコーティング錠", "淡赤色", "円形", 8.1, 3.5, 185, None, [("不明", "リナグリプチン 5 ZE", "本体")], "", "infer"),
    ("3969014F1040", "480209_3969014F1040_1_01", "フィルムコーティング錠", "淡赤色", "円形", 8.2, 3.4, 185, None, [], "", "infer"),
    ("3969014F1067", "480235_3969014F1067_1_01", "フィルムコーティング錠", "淡赤色", "円形", 7.1, 3.2, 135, None, [("不明", "リナグリプチン 5 トーワ", "本体")], "", "infer"),
    ("3969014F1083", "530100_3969014F1083_1_01", "フィルムコーティング錠", "淡赤色", "円形", 8.1, 3.5, 185, None, [], "", "infer"),
    ("3969014F2020", "580591_3969014F2020_1_01", "口腔内崩壊錠", "淡赤色", "円形", 8.1, 3.4, 183, None, [("不明", "リナグリプチン OD 5 JG", "本体")], "", "infer"),
    ("3969014F2039", "480235_3969014F1067_1_01", "口腔内崩壊錠", "淡紅色", "円形", 7.0, 3.1, 135, None, [("不明", "リナグリプチン OD 5 トーワ", "本体")], "", "infer"),
    # ラロキシフェン 60mg
    ("3999021F1023", "850372_3999021F1023_3_02", "フィルムコーティング錠", "白色", "だ円形", (12.1, 6.6), 4.3, 250, None, [("不明", "4165", "本体")], "dtm", "text"),
    ("3999021F1031", "300119_3999021F1031_1_03", "フィルムコーティング錠", "白色", "だ円形", (12.2, 6.6), 4.5, 250, None, [("不明", "ラロキシフェン 60 サワイ", "本体")], "m", "infer"),
    ("3999021F1074", "400042_3999021F1074_1_03", "フィルムコーティング錠", "ごく薄い黄白色", "だ円形", (10.9, 6.0), 4.4, 248, None, [("不明", "RXF", "本体")], "", "text"),
    ("3999021F1090", "480235_3999021F1090_1_03", "フィルムコーティング錠", "白色", "だ円形", (12.1, 6.6), 4.4, 250, None, [("不明", "ラロキシフェン 60 トーワ", "本体")], "", "text"),
    ("3999021F1104", "530169_3999021F1104_1_03", "フィルムコーティング錠", "白色", "だ円形", (12.2, 6.6), 4.5, 250, None, [("不明", "ラロキシフェン 60 日医工", "本体"), ("不明", "020", "包装")], "", "infer"),
    ("3999021F1120", "340409_3999021F1120_1_02", "素錠", "微黄色", "だ円形", (10.8, 5.9), 4.3, 240, None, [("不明", "SK4", "本体")], "", "text"),
    # アリピプラゾール 1mg
    ("1179045F8028", "180078_1179045B1021_1_40", "素錠", "微赤白色", "円形", 6.0, 2.5, 95, None, [("不明", "OG74", "本体")], "m", "infer"),
    ("1179045F8036", "300119_1179045F1074_1_14", "素錠", "微赤白色", "円形", 6.0, 2.6, 90, None, [("不明", "アリピプラゾール 1 サワイ", "本体")], "m", "infer"),
    ("1179045F8044", "480235_1179045B1056_1_16", "素錠", "淡赤色", "円形", 6.0, 2.5, 95, None, [("不明", "アリピプラゾール 1 トーワ", "本体")], "", "infer"),
    ("1179045F8052", "672173_1179045F8052_1_01", "素錠", "微赤白色", "円形", 5.0, 2.2, 53.3, None, [("不明", "アリピ 1 アメル", "本体")], "dtm", "infer"),
]

def color_family(name):
    """添付文書の色名 → (系統, 濃さ)。APPEARANCE.md 3.1 の対応表を規則にしたもの"""
    n = name.split("~")[0].split("～")[0]
    if re.search(r"(赤白|黄白|帯黄白|乳白|灰白)色$", n) or n.endswith("白色"):
        fam = "gray" if "灰白" in n else "white"
    elif "紅" in n or "ピンク" in n:
        fam = "pink"
    elif "赤紫" in n or "紫" in n:
        fam = "purple"
    elif "黄赤" in n:
        fam = "orange"
    elif "赤" in n:
        fam = "red"
    elif "橙" in n or "だいだい" in n:
        fam = "orange"
    elif "黄緑" in n or "緑" in n:
        fam = "turquoise" if "青緑" in n else "green"
    elif "青" in n:
        fam = "blue"
    elif "黄" in n:
        fam = "yellow"
    elif "褐" in n or "茶" in n:
        fam = "brown"
    elif "灰" in n:
        fam = "gray"
    elif "黒" in n:
        fam = "black"
    else:
        return None, None
    if fam == "white":
        tone = "普通"
    elif re.match(r"(ごく|微)", n):
        tone = "ごく淡"
    elif re.match(r"(淡|うすい|薄い)", n):
        tone = "淡"
    else:
        tone = "普通"
    return fam, tone


def norm_imprint(t):
    return re.sub(r"[^0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]", "", t).upper()


def measure(v, approx):
    m = {"value": v}
    if approx:
        m["approx"] = True
    return m


def latest_yakka():
    files = sorted(glob.glob(os.path.join(ROOT, "docs/data/yakka_*.json")))
    with open(files[-1], encoding="utf-8") as f:
        return {r["code"]: r for r in json.load(f)["records"]}


def build():
    import appearance_from_xml as X
    yakka = latest_yakka()
    by9 = collections.defaultdict(list)
    for c, p in yakka.items():
        by9[c[:9]].append(p)
    manual = {r[0]: r for r in ROWS}
    lists = {}
    for f in glob.glob(os.path.join(ROOT, ".cache/pmda/lists/*.json")):
        with open(f, encoding="utf-8") as fh:
            j = json.load(fh)
        lists.update({d: j["retrieved_at"] for d in j["docs"]})

    got = {}
    for z in sorted(glob.glob(os.path.join(ROOT, ".cache/pmda/xml/*.zip"))):
        for yj, v in X.extract_zip(z).items():
            # 同じ品目が複数の文書にあれば、版の新しいほう
            if yj not in got or v["doc"] > got[yj]["doc"]:
                got[yj] = v

    out = []
    for yj, v in sorted(got.items()):
        price = yakka.get(yj)
        grp = by9.get(yj[:9], [])
        if price is None and not grp:
            continue   # 薬価収載が無い（販売中止など）
        # 薬価表に個別の行が無いものは、統一名収載の後発品（販売名が「一般名＋屋号」）のときだけ使う。
        # 先発品の名前（「」なし）で行が無いものは、収載が無い・経過措置切れなどなので出さない
        if price is None and not ("「" in X.nfkc(v["name"]) and any(not g["maker"] for g in grp)):
            continue
        base = price or grp[0]
        if base["kubun"] != "内用薬":
            continue
        if price is not None:
            kind = price["senpatu"] or {"★": "後発品★"}.get(price["kouhatsu"], price["kouhatsu"]) or "その他"
            maker = price["maker"] or v["maker"]
        else:
            # 統一名収載の後発品（薬価表では1行にまとまっている）
            kind, maker = "後発品", v["maker"]
        m = manual.get(yj)
        name = X.nfkc(v["name"])
        form = "口腔内崩壊錠" if re.search(r"OD錠|口腔内崩壊", name) else v.get("form")
        if m and not form:
            form = m[2]
        if not form or not v.get("color"):
            continue   # 錠剤・カプセル以外（散剤など）や、性状が読めないもの
        fam, tone = color_family(v["color"])
        if fam is None:
            continue
        ap = v.get("approx", set())
        size = {}
        if "length" in v:
            size["length_mm"] = measure(v["length"], "size" in ap)
            size["width_mm"] = measure(v["width"], "size" in ap)
            size["max_dimension_mm"] = v["length"]
        elif v.get("diameter"):
            size["diameter_mm"] = measure(v["diameter"], "size" in ap)
            size["max_dimension_mm"] = v["diameter"]
        size_src = "field"
        if not size and m:   # XML に寸法が無い（図の中だけ）→ 手で転記した値
            dim = m[5]
            if isinstance(dim, tuple):
                size = {"length_mm": measure(dim[0], False), "width_mm": measure(dim[1], False), "max_dimension_mm": dim[0]}
            else:
                size = {"diameter_mm": measure(dim, False), "max_dimension_mm": dim}
            size_src = "manual"
        if v.get("thickness"):
            size["thickness_mm"] = measure(v["thickness"], "thickness" in ap)
        elif m and m[6]:
            size["thickness_mm"] = measure(m[6], False)
        outline = v.get("outline")
        outline_src = "text_rule"
        if not outline and size:
            outline = "だ円形" if "length_mm" in size else "円形"
        fields = {
            "dosage_form": {"method": "text_rule", "needs_review": True},
            "color": {"method": "text_rule", "needs_review": True},
            "size": {"method": size_src, "needs_review": True},
            "imprint": {"method": "field", "needs_review": True, "note": "面・刻印か印字かは未確認"},
        }
        if outline:
            fields["shape"] = {"method": outline_src, "needs_review": True,
                               **({} if v.get("outline") else {"note": "寸法の書き方から推定"})}
        imp = v.get("idcode", "").strip()
        rec = {
            "schema_version": "0.1",
            "product": {"yakka_code": yj, "name": name, "seibun": base["seibun"], "kikaku": base["kikaku"],
                        "maker": maker, "kind": kind},
            "dosage_form": {"form": form, "release": "普通", "orally_disintegrating": form == "口腔内崩壊錠"},
            "color": {"parts": [{"part": "全体", "family": fam, "tone": tone, "name": v["color"]}]},
            "size": size,
            "imprint": ([{"target": "本体", "side": "不明", "method": "不明", "text": imp, "normalized": norm_imprint(imp)}]
                        if imp and imp not in ("―", "-", "－") else []),
            "provenance": {
                "source": "PMDA電子添文XML", "document_id": v["doc"],
                "retrieved_at": lists.get(v["doc"], "2026-12-26"),
                "note": "電子添文 XML から規則で抽出（人の確認前）",
                "license": LICENSE, "fields": fields,
            },
        }
        if outline:
            rec["shape"] = {"outline": outline}
        if v.get("mass"):
            rec["mass_mg"] = measure(v["mass"], "mass" in ap)
            fields["mass_mg"] = {"method": "field", "needs_review": True}
        if v.get("score"):
            rec["score"] = {"present": True}
        out.append(rec)

    # 先発品と後発品がそろう成分・規格だけ残す（比べられないものは出さない）
    groups = collections.defaultdict(list)
    for r in out:
        groups[(r["product"]["seibun"], r["product"]["kikaku"])].append(r)
    keep = []
    for recs in groups.values():
        kinds = {r["product"]["kind"] for r in recs}
        if kinds & {"先発品", "準先発品"} and kinds - {"先発品", "準先発品"}:
            keep += recs
    return keep


def missing(records):
    """同じ成分・規格で、外観データの無い品目（添付文書を取得できなかったもの）"""
    yakka = latest_yakka()
    have = {r["product"]["yakka_code"] for r in records}
    keys = {(r["product"]["seibun"], r["product"]["kikaku"]) for r in records}
    return [{"seibun": p["seibun"], "kikaku": p["kikaku"], "code": c, "name": p["hinmei"]}
            for c, p in sorted(yakka.items())
            if (p["seibun"], p["kikaku"]) in keys and c not in have and p["kubun"] == "内用薬" and p["maker"]]


def validate(records):
    try:
        import jsonschema
    except ImportError:
        print("jsonschema が無いので検証を省略", file=sys.stderr)
        return
    with open(os.path.join(ROOT, "schema/appearance.schema.json"), encoding="utf-8") as f:
        v = jsonschema.Draft202012Validator(json.load(f))
    errs = [(r["product"]["yakka_code"], e.message) for r in records for e in v.iter_errors(r)]
    if errs:
        for e in errs:
            print("スキーマ違反:", *e, file=sys.stderr)
        sys.exit(1)


def main():
    records = build()
    validate(records)
    # 公開データに原文(raw)を含めない（APPEARANCE.md「公開データの決まり」）
    if '"raw"' in json.dumps(records, ensure_ascii=False):
        sys.exit("公開データに raw（原文）が含まれています")
    data = {
        "note": "PMDA 掲載の電子添文 XML から規則で抽出した事実情報。人の確認前。",
        "records": records,
        "missing": missing(records),
    }
    path = os.path.join(ROOT, "docs/data/appearance.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(records)} 件 → {path}")


if __name__ == "__main__":
    main()
