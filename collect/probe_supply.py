"""확인용: 공급 단계(인허가·착공·분양·준공) 표에 시군구 칸이 있는지, 미분양 표가 몇 년부터 있는지. 키는 출력하지 않는다."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import supply as S  # noqa: E402

key = (os.environ.get("RONE_API_KEY") or "").strip()
if not key:
    sys.exit("RONE_API_KEY 없음")
for st, (sid, tail, cum) in S.TABLES.items():
    it = S.rone_items(key, sid)
    names = [x.get("ITM_FULLNM") for x in it]
    sgg = [n for n in names if n and (">" in n) and any(n.split(">")[-1].endswith(s) for s in ("구", "시", "군"))]
    print(f"[{st}] {sid} 항목 {len(names)}개 · 시군구 같은 것 {len(sgg)}개 · 예 {names[:6]} · 시군구 예 {sgg[:8]}")
    try:
        cls = S.rone_items.__name__ and None
    except Exception:
        pass
# 미분양 표: 2015-01 부터 한 달만
import rone as R  # noqa: E402
R.KEY = key
for ym in ("200801", "201501", "201801"):
    try:
        rows = R.fetch("T237973129847263", ym, ym, cycle="MM")
        print(f"[미분양] {ym}: {len(rows)}줄 · 예 {[ (r.get('CLS_FULLNM'), r.get('DTA_VAL')) for r in rows[:4]]}")
    except SystemExit as e:
        print(f"[미분양] {ym}: {str(e)[:200]}")
