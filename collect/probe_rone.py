"""부동산원 주간 매매·전세 가격지수의 지역 분류 전체와 최근 주 확인."""
import json, os, sys, time, urllib.request, urllib.parse
B = "https://www.reb.or.kr/r-one/openapi/"
KEY = os.environ.get("RONE_API_KEY", "").strip()
if not KEY: sys.exit("::error::RONE_API_KEY 가 없습니다")
def get(name, **q):
    u = B + name + "?" + urllib.parse.urlencode(dict(q, KEY=KEY, Type="json"))
    for w in (0, 2, 6):
        time.sleep(w)
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read().decode("utf-8", "replace"))
            v = d.get(name[:-3])
            if not v: print(name, q, "답:", json.dumps(d, ensure_ascii=False)[:300]); return 0, []
            return v[0]["head"][0]["list_total_count"], v[1]["row"]
        except Exception as e:
            err = type(e).__name__
    print(name, q, "실패", err); return 0, []
for sid in ("T244183132827305", "T247713133046872"):
    n, it = get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000)
    print("==", sid, n)
    print("|".join("%s:%s:%s" % (x["ITM_ID"], x["PAR_ITM_ID"], x["ITM_FULLNM"]) for x in it if x["ITM_TAG"] == "분류"))
    n, d = get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="WK", START_WRTTIME="202648", pSize=1000)
    print("최근", n, sorted({(x["WRTTIME_IDTFR_ID"], x["WRTTIME_DESC"]) for x in d}))
n, d = get("SttsApiTblData.do", STATBL_ID="T244183132827305", DTACYCLE_CD="WK", START_WRTTIME="202301", END_WRTTIME="202302", pSize=1000)
print("2023 첫 주", n, sorted({(x["WRTTIME_IDTFR_ID"], x["WRTTIME_DESC"]) for x in d}))
