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
wk = [r for r in rows if "WK" in r["DTACYCLE_CD"]]
for r in wk: print(r["STATBL_ID"], r["DTACYCLE_CD"], r["STATBL_NM"], r.get("DATA_START_YY"), r.get("DATA_END_YY"))
pick = [r for r in wk if ("매매가격지수" in r["STATBL_NM"] or "전세가격지수" in r["STATBL_NM"])][:2] + [r for r in rows if r["STATBL_ID"] in ("A_2024_00045",)]
for r in pick:
    sid = r["STATBL_ID"]; cyc = r["DTACYCLE_CD"].split(",")[-1]; print("==", sid, r["STATBL_NM"])
    n, it = get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000)
    print(" 항목·분류", n, "개. 열:", sorted(it[0].keys()) if it else "")
    for x in it[:8]: print("  ", json.dumps(x, ensure_ascii=False)[:300])
    print("  구분값:", {k: sorted({str(x.get(k)) for x in it})[:8] for k in it[0] if "GB" in k or "TAG" in k or "LVL" in k or "LEVEL" in k} if it else "")
    n, d = get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD=cyc, START_WRTTIME="202611", pSize=1000)
    print(" 자료", n, "건 · 시점:", sorted({x["WRTTIME_IDTFR_ID"] for x in d})[-6:], "· 항목:", sorted({x["ITM_NM"] for x in d}), "· 지역 수:", len({x["CLS_ID"] for x in d}))
    for x in d[:2]: print("  ", json.dumps(x, ensure_ascii=False)[:420])
