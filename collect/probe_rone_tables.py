"""확인용: R-ONE 통계표 목록에서 이름에 '수급'·'매수'가 들어간 표를 찾고, 주간 아파트 매매수급 표의 최근 주 값과 지역 칸을 본다. 키는 출력하지 않는다."""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rone as R  # noqa: E402

key = (os.environ.get("RONE_API_KEY") or "").strip()
if not key:
    sys.exit("RONE_API_KEY 없음")
R.KEY = key
found, page = [], 1
while page < 40:
    q = {"KEY": key, "Type": "json", "pIndex": page, "pSize": 1000}
    u = "https://www.reb.or.kr/r-one/openapi/SttsApiTbl.do?" + urllib.parse.urlencode(q)
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
    blk = d.get("SttsApiTbl") or []
    rows = []
    for b in blk:
        if isinstance(b, dict) and "row" in b:
            rows = b["row"]
    if not rows:
        print("목록 끝 또는 응답 모양 다름:", str(d)[:300]); break
    for r in rows:
        nm = r.get("STATBL_NM", "")
        if any(k in nm for k in ("수급", "매수", "매도", "전망", "심리")):
            found.append((r.get("STATBL_ID"), nm, r.get("DTACYCLE_CD") or r.get("DTACYCLE_NM")))
    if len(rows) < 1000:
        break
    page += 1
print("찾은 표", len(found))
for f in found:
    print("  ", f)
for sid, nm, cyc in found:
    if "아파트" in nm and "매매" in nm and "수급" in nm:
        for cyc2 in ("WK", "MM"):
            try:
                rows = R.fetch(sid, "202648" if cyc2 == "WK" else "202610", cycle=cyc2)
            except SystemExit as e:
                print(f"[{sid} {cyc2}] 실패 {str(e)[:160]}"); continue
            names = sorted({r.get("CLS_FULLNM") for r in rows})
            print(f"[{sid} {nm} {cyc2}] {len(rows)}줄 · 지역 {len(names)}개 · 예 {names[:30]}")
            print("   값 예", [(r.get("CLS_FULLNM"), r.get("WRTTIME_IDTFR_ID"), r.get("DTA_VAL")) for r in rows[:6]])
