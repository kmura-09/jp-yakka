#!/usr/bin/env python3
"""外観データ用に、指定した成分の電子添文 XML を PMDA から取ってくる（手元のキャッシュ用）。

  python3 scripts/appearance_fetch.py 1149019 2171022 ...   # 薬価コードの先頭7桁（成分）

やり方:
  1. 成分ごとに PMDA の「同じ一般名の品目一覧」（/PmdaSearch/iyakuDetail/GeneralList/{7桁}）を1回開き、
     添付文書の文書番号を集める
  2. 文書ごとの XML（https://www.info.pmda.go.jp/go/xml/{文書番号}）を1件ずつ取る

PMDA は自動巡回ダウンロードを認めていないので、全件は取らない。成分を指定したときだけ、
1件ごとに間隔(既定 5 秒)をあけて取り、取ったものは .cache/pmda/ に置いて二度と取りに行かない。
キャッシュ（XML・PDF）はリポジトリに入れない（.gitignore）。公開するのは抜き出した事実だけ。
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CACHE = os.path.join(ROOT, ".cache", "pmda")
UA = "Mozilla/5.0 (jp-yakka appearance; low-rate, per-ingredient)"
DOC_RE = re.compile(r"ResultDataSetPDF/([0-9]{6}_[0-9A-Z]{12}_[0-9]_[0-9]{2})")


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def doc_ids(seibun7, wait):
    path = os.path.join(CACHE, "lists", f"{seibun7}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)["docs"]
    html = get(f"https://www.pmda.go.jp/PmdaSearch/iyakuDetail/GeneralList/{seibun7}").decode("utf-8", "replace")
    time.sleep(wait)
    docs = sorted(set(DOC_RE.findall(html)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seibun7": seibun7, "retrieved_at": time.strftime("%Y-%m-%d"), "docs": docs}, f, ensure_ascii=False)
    return docs


def fetch_xml(doc, wait):
    path = os.path.join(CACHE, "xml", doc + ".zip")
    if os.path.exists(path):
        return "cached"
    data = get(f"https://www.info.pmda.go.jp/go/xml/{doc}")
    time.sleep(wait)
    if not data.startswith(b"PK"):
        return "not-zip"   # 旧様式(SGML)のみの文書など
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seibun7", nargs="+", help="薬価コードの先頭7桁")
    ap.add_argument("--wait", type=float, default=5.0, help="1件ごとの待ち時間(秒)")
    a = ap.parse_args()
    for s7 in a.seibun7:
        if not re.fullmatch(r"[0-9]{4}[0-9A-Z]{3}", s7):
            sys.exit(f"成分コードは7桁: {s7}")
        try:
            docs = doc_ids(s7, a.wait)
        except Exception as e:  # 一覧が取れない成分は飛ばして次へ
            print(f"{s7}: 一覧を取得できません（{e}）", flush=True)
            time.sleep(a.wait * 3)
            continue
        print(f"{s7}: 添付文書 {len(docs)} 件", flush=True)
        for d in docs:
            try:
                st = fetch_xml(d, a.wait)
            except Exception as e:  # 1件の失敗で止めない
                st = f"error: {e}"
                time.sleep(a.wait)
            if st != "cached":
                print(f"  {d} {st}", flush=True)


if __name__ == "__main__":
    main()
