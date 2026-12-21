"""확인용: KOSIS 에서 시군구끼리 오간 인구이동(전출지→전입지) 표를 찾고 한 번 불러 본다. 키는 출력하지 않는다."""
import json
import os
import urllib.parse
import urllib.request

key = (os.environ.get("KOSIS_API_KEY") or "").strip()
if not key:
    raise SystemExit("KOSIS_API_KEY 없음")


def get(url, q):
    u = url + "?" + urllib.parse.urlencode(q)
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode("utf-8", "replace")
    except Exception as e:
        return "실패 " + type(e).__name__
    try:
        return json.loads(b)
    except Exception:
        return b[:300]


for word in ("전출지 전입지 시군구", "전입지 시군구별 이동자수", "시군구간 이동", "인구이동 전출지별"):
    r = get("https://kosis.kr/openapi/statisticsSearch.do", {"method": "getList", "apiKey": key, "searchNm": word, "format": "json", "jsonVD": "Y", "resultCount": 30})
    print("검색", word, "→", type(r).__name__)
    if isinstance(r, list):
        for x in r[:30]:
            print("   ", x.get("ORG_ID"), x.get("TBL_ID"), x.get("TBL_NM"), "|", x.get("STAT_NM"), "|", x.get("STRT_PRD_DE"), "~", x.get("END_PRD_DE"))
    else:
        print("   ", str(r)[:300])
# 후보 표 한 번 불러 보기(시도→시군구 단위 확인)
for tbl in ("DT_1B26003_A01", "DT_1B26003", "DT_1B26002", "DT_1B26004_A01"):
    q = {"method": "getList", "apiKey": key, "itmId": "ALL", "objL1": "ALL", "objL2": "ALL", "objL3": "", "format": "json", "jsonVD": "Y",
         "prdSe": "Y", "newEstPrdCnt": "1", "orgId": "101", "tblId": tbl}
    r = get("https://kosis.kr/openapi/Param/statisticsParameterData.do", q)
    if isinstance(r, list):
        print("표", tbl, len(r), "줄 · 예", [(x.get("C1_NM"), x.get("C2_NM"), x.get("ITM_NM"), x.get("DT")) for x in r[:5]])
    else:
        print("표", tbl, str(r)[:200])
