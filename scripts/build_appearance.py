#!/usr/bin/env python3
"""製剤の外観（試作）: 転記表から docs/data/appearance.json を作る。

外観の値は、PMDA の添付文書 PDF（2026-12-26 取得）の「3.2 製剤の性状」から
Claude が文字と画像を見て転記したもの。人の確認前なので needs_review=True。
大きさ・色などの事実だけを持ち、添付文書の文章・画像は再配布しない
（schema/APPEARANCE.md 5章）。

使い方: python3 scripts/build_appearance.py [リポジトリのルート]
"""
import glob
import json
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..")
RETRIEVED = "2026-12-26"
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

# 添付文書の色名 → (系統, 濃さ)。APPEARANCE.md 3.1 の対応表
COLOR = {
    "白色": ("white", "普通"), "白色～帯黄白色": ("white", "普通"), "ごく薄い黄白色": ("white", "普通"),
    "微赤白色": ("white", "普通"), "うすい赤色": ("red", "淡"), "淡赤色": ("red", "淡"),
    "淡紅色": ("pink", "淡"), "微黄色": ("yellow", "ごく淡"),
}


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
    yakka = latest_yakka()
    out = []
    for code, doc, form, cname, outline, dim, th, mass, score, imprints, approx, outline_src in ROWS:
        p = yakka.get(code)
        if p is None:
            print(f"警告: {code} が最新の薬価データにありません", file=sys.stderr)
            continue
        fam, tone = COLOR[cname]
        size = {}
        if isinstance(dim, tuple):
            size["length_mm"] = measure(dim[0], "d" in approx)
            size["width_mm"] = measure(dim[1], "d" in approx)
            size["max_dimension_mm"] = dim[0]
        else:
            size["diameter_mm"] = measure(dim, "d" in approx)
            size["max_dimension_mm"] = dim
        size["thickness_mm"] = measure(th, "t" in approx)
        rec = {
            "schema_version": "0.1",
            "product": {
                "yakka_code": code, "name": p["hinmei"], "seibun": p["seibun"], "kikaku": p["kikaku"],
                "maker": p["maker"], "kind": p["senpatu"] or p["kouhatsu"] or "その他",
            },
            "dosage_form": {"form": form, "release": "普通", "orally_disintegrating": form == "口腔内崩壊錠"},
            "color": {"parts": [{"part": "全体", "family": fam, "tone": tone, "name": cname}]},
            "shape": {"outline": outline},
            "size": size,
            "imprint": [
                {"target": tg, "side": side, "method": "不明", "text": t, "normalized": norm_imprint(t)}
                for side, t, tg in imprints
            ],
            "provenance": {
                "source": "添付文書PDF", "document_id": doc, "retrieved_at": RETRIEVED,
                "note": "PMDA 掲載の添付文書 PDF から Claude が転記（人の確認前）",
                "license": LICENSE,
                "fields": {
                    "dosage_form": {"method": "text_rule", "needs_review": True},
                    "color": {"method": "text_rule", "needs_review": True},
                    "shape": {"method": {"text": "text_rule", "image": "image", "infer": "text_rule"}[outline_src],
                              "needs_review": True,
                              **({"note": "直径の記載の仕方から推定"} if outline_src == "infer" else {})},
                    "size": {"method": "field", "needs_review": True},
                    "imprint": {"method": "field", "needs_review": True, "note": "面・刻印か印字かは未確認"},
                },
            },
        }
        if mass is not None:
            rec["mass_mg"] = measure(mass, "m" in approx)
            rec["provenance"]["fields"]["mass_mg"] = {"method": "field", "needs_review": True}
        if score is not None:
            rec["score"] = {"present": score}
        out.append(rec)
    return out


def missing(records):
    """同じ成分・規格で、外観データの無い品目（添付文書を取得できなかったもの）"""
    yakka = latest_yakka()
    have = {r["product"]["yakka_code"] for r in records}
    keys = {(r["product"]["seibun"], r["product"]["kikaku"]) for r in records}
    return [{"seibun": p["seibun"], "kikaku": p["kikaku"], "code": c, "name": p["hinmei"]}
            for c, p in sorted(yakka.items())
            if (p["seibun"], p["kikaku"]) in keys and c not in have and p["kubun"] == "内用薬"]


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
        "retrieved_at": RETRIEVED,
        "note": "試作。5成分・規格のみ。PMDA 掲載の添付文書 PDF から転記した事実情報で、人の確認前。",
        "records": records,
        "missing": missing(records),
    }
    path = os.path.join(ROOT, "docs/data/appearance.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(records)} 件 → {path}")


if __name__ == "__main__":
    main()
