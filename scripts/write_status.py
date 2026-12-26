#!/usr/bin/env python3
"""docs/data/status.json に「最後に厚労省のページを確認した日時」を書く。

週次ワークフローの最後に実行する。データに変化がなくても確認日時は更新されるので、
画面の「データについて」で鮮度を示せる(リポジトリの活動記録にもなる)。
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/data")
    now = datetime.now(JST)
    # 薬価基準のページは年度ごと(4月始まり)に置かれる
    year = now.year if now.month >= 4 else now.year - 1
    status = {
        "checked_at": now.isoformat(timespec="minutes"),
        "source_page": f"https://www.mhlw.go.jp/topics/{year}/04/tp{year}0401-01.html",
    }
    (data_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"status.json: {status['checked_at']}")


if __name__ == "__main__":
    main()
