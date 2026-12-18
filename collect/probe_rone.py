"""부동산원 R-ONE Open API: 통계표 목록에서 아파트 매매·전세 가격 표를 찾고, 항목·지역 코드 모양을 확인."""
import json, os, sys, time, urllib.request, urllib.parse
B = "https://www.reb.or.kr/r-one/openapi/"
KEY = os.environ.get("RONE_API_KEY", "").strip()
if not KEY: sys.exit("::error::RONE_API_KEY 가 없습니다")
def get(name, **q):
    u = B + name + "?" + urllib.parse.urlencode(dict(q, KEY=KEY, Type="json"))
    for w in (0, 2, 6):
        time.sleep(w)
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
            d = json.loads(r.read().decode("utf-8", "replace"))
            v = d.get(name[:-3])
            if not v: print(name, q, "답:", json.dumps(d, ensure_ascii=False)[:300]); return 0, []
            return v[0]["head"][0]["list_total_count"], v[1]["row"]
        except Exception as e:
            err = type(e).__name__
    print(name, q, "실패", err); return 0, []
rows = []
for p in range(1, 10):
    n, r = get("SttsApiTbl.do", pIndex=p, pSize=200)
    rows += r
    if len(rows) >= n or not r: break
print("통계표", len(rows), "/", n)
hit = [r for r in rows if "아파트" in r["STATBL_NM"] and ("매매" in r["STATBL_NM"] or "전세" in r["STATBL_NM"]) and r["DTACYCLE_CD"] in ("WK", "MM")]
for r in hit: print(r["STATBL_ID"], r["DTACYCLE_CD"], r["STATBL_NM"], r.get("DATA_START_YY"), r.get("DATA_END_YY"))
print("주기 종류", sorted({r["DTACYCLE_CD"] for r in rows}))
for r in [h for h in hit if h["DTACYCLE_CD"] == "WK"][:4]:
    sid = r["STATBL_ID"]; print("==", sid, r["STATBL_NM"])
    n, it = get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000)
    print(" 항목·분류", n, "개. 열:", sorted(it[0].keys()) if it else "")
    for x in it[:12]: print("  ", json.dumps(x, ensure_ascii=False)[:260])
    n, d = get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="WK", START_WRTTIME="202611", pSize=5)
    print(" 자료", n, "건"); 
    for x in d[:3]: print("  ", json.dumps(x, ensure_ascii=False)[:400])
