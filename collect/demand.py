"""한국부동산원 주간 아파트 매매·전세 수급동향(수급지수) → data/demand.json

수급지수는 0~200, 100이 균형. 100보다 크면 사려는(구하려는) 쪽이 많다.
지역은 전국·권역·시도와 시도 안 권역(서울 5권역, 경기 7권역 등)까지만 있다. 시군구 값은 없다.

data/demand.json
  weeks : ["2023-01-02", ...]   wids : ["202301", ...]
  sale / rent : {"서울>강남지역>동남권": [값×10 또는 null, ...]}  (부동산원 지역 이름 그대로)
  asof
환경변수: RONE_API_KEY(필수), DEMAND_SINCE(기본 202301), RONE_DATA_DIR
"""
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rone as R  # noqa: E402

TABLES = {"sale": "T248163133074619", "rent": "T245423133086632"}
SINCE = os.environ.get("DEMAND_SINCE", "").strip() or "202301"
DATA = os.environ.get("RONE_DATA_DIR", "data")
KST = timezone(timedelta(hours=9))


def build(rows_by):
    wk, val = {}, {m: {} for m in TABLES}
    for m, rows in rows_by.items():
        for r in rows:
            if r.get("DTA_VAL") is None or r.get("ITM_NM") not in (None, "수급동향", "지수", "매매수급동향", "전세수급동향"):
                continue
            full = r.get("CLS_FULLNM")
            if not full:
                continue
            if full.startswith("전남광주>"):
                full = full.split(">", 1)[1]
            w = r["WRTTIME_IDTFR_ID"]
            wk[w] = (r.get("WRTTIME_DESC") or "")[:10]
            val[m].setdefault(full, {})[w] = round(float(r["DTA_VAL"]) * 10)
    wids = sorted(wk)
    out = {"asof": datetime.now(KST).isoformat(timespec="seconds"), "weeks": [wk[w] for w in wids], "wids": wids}
    for m in TABLES:
        out[m] = {k: [d.get(w) for w in wids] for k, d in sorted(val[m].items())}
    return out


def main():
    key = (os.environ.get("RONE_API_KEY") or "").strip()
    if not key:
        sys.exit("::error::RONE_API_KEY 가 없습니다.")
    R.KEY = key
    rows_by = {}
    for m, t in TABLES.items():
        rows_by[m] = R.fetch(t, SINCE, cycle="WK")
        print(m, "행", len(rows_by[m]), flush=True)
    out = build(rows_by)
    if not out["wids"]:
        sys.exit("::error::수급지수 값을 하나도 못 받았습니다")
    Path(DATA).mkdir(parents=True, exist_ok=True)
    Path(DATA, "demand.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print("지역", len(out["sale"]), "주", len(out["wids"]), out["weeks"][-1], "서울", (out["sale"].get("서울") or [None])[-1], flush=True)


if __name__ == "__main__":
    main()
