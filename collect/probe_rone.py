"""부동산원 통계표 중 미분양·분양·입주·준공 관련 표 찾기."""
import json, os, sys, time, urllib.request, urllib.parse
B = "https://www.reb.or.kr/r-one/openapi/"
KEY = os.environ.get("RONE_API_KEY", "").strip()
def get(name, **q):
    u = B + name + "?" + urllib.parse.urlencode(dict(q, KEY=KEY, Type="json"))
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
    v = d.get(name[:-3]); return (v[0]["head"][0]["list_total_count"], v[1]["row"]) if v else (0, [])
rows = []
for p in range(1, 6):
    n, r = get("SttsApiTbl.do", pIndex=p, pSize=200); rows += r
    if len(rows) >= n or not r: break
print("통계표", len(rows))
for r in rows:
    if any(k in r["STATBL_NM"] for k in ("미분양", "분양", "입주", "준공", "인허가", "착공", "청약")):
        print(r["STATBL_ID"], r["DTACYCLE_CD"], r["STATBL_NM"], r.get("DATA_START_YY"), r.get("DATA_END_YY"), r.get("TOP_ORG_NM"))
