"""부동산원 R-ONE Open API가 깃허브 서버에서 열리는지, 어떤 통계표가 있는지 확인(키 없이 sample 모드)."""
import json, time, urllib.request, urllib.parse
B = "https://www.reb.or.kr/r-one/openapi/"
def get(name, **q):
    u = B + name + "?" + urllib.parse.urlencode(dict(q, Type="json"))
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=25)
        s = r.read().decode("utf-8", "replace")
        print(name, q, r.status, round(time.time() - t, 1), "s", len(s), "자")
        return s
    except Exception as e:
        print(name, q, "실패", type(e).__name__, str(e)[:150]); return ""
s = get("SttsApiTblData.do", STATBL_ID="A_2024_00903", DTACYCLE_CD="MM", CLS_ID="500001", ITM_ID="100001", START_WRTTIME="2025")
print(s[:700])
for kw in ("아파트", "매매가격", "전세가격"):
    s = get("SttsApiTbl.do", STATBL_NM=kw, pSize="100")
    print(s[:1500])
