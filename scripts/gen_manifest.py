#!/usr/bin/env python3
"""docs/data/ をスキャンして manifest.json を生成する。

index.html はこの manifest を読んでバージョン一覧（薬価一覧・先発後発比較・改定差分）を
動的に構築するため、データファイルを追加してもHTMLを手で書き換える必要がなくなる。
"""

import json
import re
import sys
from pathlib import Path


def label_of(d: str) -> str:
    """'20260401' -> '2026年4月1日'"""
    return f"{int(d[0:4])}年{int(d[4:6])}月{int(d[6:8])}日"


KUBUN_ORDER = ["内用薬", "注射薬", "外用薬", "歯科用薬剤"]


KUBUN_SHORT = {"内用薬": "内用", "注射薬": "注射", "外用薬": "外用", "歯科用薬剤": "歯科"}


def short_label(d: str) -> str:
    """'20261204' -> '12/4'"""
    return f"{int(d[4:6])}/{int(d[6:8])}"


def sources_of(data_dir: Path, d: str) -> dict:
    """yakka_{d}.json に記録された区分ごとの元ファイル日付。古いデータには無い。"""
    p = data_dir / f"yakka_{d}.json"
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f).get("sources") or {}


def version_label(d: str, sources: dict) -> str:
    """'2026年12月15日（外用 12/4・歯科 4/1 時点）' のように、
    版の日付と異なる区分だけ注記する(スマホのセレクトに収まる短さにする)。"""
    others = [f"{KUBUN_SHORT[k]} {short_label(v)}" for k in KUBUN_ORDER
              if (v := sources.get(k)) and v != d]
    base = label_of(d)
    return f"{base}（{'・'.join(others)} 時点）" if others else base


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/data")
    names = {p.name for p in data_dir.glob("*.json")}

    # 薬価一覧（新しい日付が上）
    versions = []
    for name in sorted(names, reverse=True):
        m = re.fullmatch(r"yakka_(\d{8})\.json", name)
        if m:
            d = m.group(1)
            src = sources_of(data_dir, d)
            versions.append({"label": version_label(d, src), "file": f"data/{name}", "sources": src})

    # 先発・後発比較（compare_delta_* は対応する compare_ の deltaFile として紐づける）
    compares = []
    for name in sorted(names, reverse=True):
        m = re.fullmatch(r"compare_(\d{8})\.json", name)
        if not m:
            continue
        d = m.group(1)
        delta = next(
            (f"data/{n}" for n in names if re.fullmatch(rf"compare_delta_\d{{8}}_{d}\.json", n)),
            None,
        )
        src = sources_of(data_dir, d)
        compares.append({"label": version_label(d, src), "file": f"data/{name}", "deltaFile": delta, "sources": src})

    # 改定前後の差分
    diffs = []
    for name in sorted(names, reverse=True):
        m = re.fullmatch(r"diff_(\d{8})_(\d{8})\.json", name)
        if m:
            diffs.append({
                "label": f"{label_of(m.group(1))} → {label_of(m.group(2))}",
                "file": f"data/{name}",
            })

    manifest = {"versions": versions, "compares": compares, "diffs": diffs}
    out = data_dir / "manifest.json"
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest.json: {len(versions)} versions, {len(compares)} compares, {len(diffs)} diffs")


if __name__ == "__main__":
    main()
