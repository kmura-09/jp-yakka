#!/usr/bin/env python3
"""薬価コードごとの価格推移を作る。

入力:
  archive/yakka_*.json(.gz)  過去年度の最終版(厚労省に残っている年度末の品目リスト)
  docs/data/yakka_*.json     現行年度の各版
出力:
  docs/data/history/index.json   成分名 → シャード(薬価コード先頭3桁)の一覧
  docs/data/history/{abc}.json   シャードごとの {dates, items:{code:{n,s,k,m,t,p}}}

画面は成分を選んだときに index と該当シャードだけを読むので、初期表示は重くならない。
"""

import gzip
import json
import re
import sys
from pathlib import Path


def load(p: Path) -> dict:
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def kind_of(r: dict) -> str:
    if r.get("senpatu") == "先発品":
        return "sen"
    if r.get("senpatu") == "準先発品":
        return "jun"
    if r.get("kouhatsu") == "後発品":
        return "gen"
    if r.get("kouhatsu") == "★":
        return "star"
    return ""


def fiscal_year(d: str) -> int:
    y, m = int(d[:4]), int(d[4:6])
    return y if m >= 4 else y - 1


def effective_dates(dates: list[str]) -> list[str]:
    """グラフの横軸に使う「その薬価が適用され始めた日」の近似。

    過去年度は年度末の版しか残っていない(例: 2022/2/1版は 2021年4月改定後の薬価)。
    そのまま版の日付に置くと値下がりが約10か月遅れて見えるため、
    各年度で一番早い版は、その年度の4月1日(通常の改定日)から適用されたものとして扱う。
    同じ年度の2つめ以降の版は、版の日付のまま置く。
    """
    eff, seen = [], set()
    for d in dates:
        fy = fiscal_year(d)
        eff.append(f"{fy}0401" if fy not in seen else d)
        seen.add(fy)
    return eff


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    archive = root / "archive"
    data_dir = root / "docs" / "data"
    out_dir = data_dir / "history"

    snaps = {}
    for p in list(archive.glob("yakka_*.json*")) + list(data_dir.glob("yakka_*.json")):
        m = re.search(r"yakka_(\d{8})\.json", p.name)
        if m:
            snaps[m.group(1)] = p
    dates = sorted(snaps)

    items: dict[str, dict] = {}
    for i, d in enumerate(dates):
        for r in load(snaps[d])["records"]:
            code = r.get("code")
            if not code or r.get("yakka") is None:
                continue
            it = items.setdefault(code, {"p": [None] * len(dates)})
            it["p"][i] = r["yakka"]
            # 名前などは最後に現れた版のものを使う
            it.update(n=r["hinmei"], s=r["seibun"], k=r["kikaku"], m=r["maker"], t=kind_of(r))

    shards: dict[str, dict] = {}
    index: dict[str, set] = {}
    for code, it in items.items():
        key = code[:3]
        shards.setdefault(key, {})[code] = it
        index.setdefault(it["s"], set()).add(key)

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.json"):
        old.unlink()
    dump = lambda obj, path: path.write_text(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for key, its in shards.items():
        dump({"dates": dates, "items": its}, out_dir / f"{key}.json")
    dump({"dates": dates, "eff": effective_dates(dates),
          "seibun": {s: sorted(k) for s, k in index.items()}}, out_dir / "index.json")

    print(f"history: {len(dates)} 時点, {len(items)} 品目, {len(shards)} シャード")


if __name__ == "__main__":
    main()
