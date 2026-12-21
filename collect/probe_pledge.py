"""새로 승인된 API가 DATA_GO_KR_KEY로 불러지는지만 확인한다(키는 찍지 않는다).
1) 선관위 당선인 정보 → 2026.6.3 지방선거 구·시·군의 장(4), 시·도지사(3), 교육감(11) 당선인
2) 선관위 선거공약 정보 → 그 당선인의 공약 제목·분야
3) 권익위 민원빅데이터 2025 → 요청 주소가 문서에만 있어 몇 가지 이름을 시험
"""
import json
import os
import urllib.parse
import urllib.request

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()


def get(url, **q):
    q = {"serviceKey": urllib.parse.unquote(KEY), **q}
    u = url + "?" + urllib.parse.urlencode(q)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "market-radar"}), timeout=30)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, type(e).__name__


def show(tag, st, body, n=400):
    print(f"[{tag}] HTTP {st} · {len(body)}자 · {body[:n]}")


W = "https://apis.data.go.kr/9760000/WinnerInfoInqireService2/getWinnerInfoInqire"
P = "https://apis.data.go.kr/9760000/ElecPrmsInfoInqireService/getCnddtElecPrmsInfoInqire"
first = None
for sg, tc, sd in (("20260603", "4", "경기도"), ("20260603", "3", ""), ("20260603", "11", "")):
    q = {"sgId": sg, "sgTypecode": tc, "numOfRows": "5", "pageNo": "1", "resultType": "json"}
    if sd:
        q["sdName"] = sd
    st, b = get(W, **q)
    show(f"당선인 {sg} 종류{tc} {sd}", st, b)
    try:
        items = json.loads(b)["response"]["body"]["items"]["item"]
        items = items if isinstance(items, list) else [items]
        for it in items[:3]:
            print("   ", it.get("huboid"), it.get("sdName"), it.get("wiwName"), it.get("sggName"), it.get("name"), it.get("jdName"))
        first = first or (sg, tc, items[0].get("huboid"))
    except Exception as e:
        print("   (해석 못 함)", type(e).__name__)

if first:
    sg, tc, hid = first
    st, b = get(P, sgId=sg, sgTypecode=tc, cnddtId=hid, numOfRows="1", pageNo="1", resultType="json")
    show(f"공약 {hid}", st, b, 300)
    try:
        it = json.loads(b)["response"]["body"]["items"]["item"]
        it = it[0] if isinstance(it, list) else it
        print("    공약 수", it.get("prmsCnt"))
        for i in range(1, 6):
            print("   ", it.get(f"prmsOrd{i}"), it.get(f"prmsRealmName{i}"), "|", (it.get(f"prmsTitle{i}") or "")[:60])
    except Exception as e:
        print("   (해석 못 함)", type(e).__name__)

B = "https://apis.data.go.kr/1140100/minAnalsInfoView8"
q = {"target": "pttn", "searchword": "주차", "dateFrom": "20251101", "dateTo": "20251130", "mainSubCode": "1140100"}
for op in ("", "/minPttnOrgSearch", "/minPttnKeywordOrgInfo", "/getKeywordOrgInfo", "/keywordOrgInfo", "/minKeywordOrgPttnCnt",
           "/minPttnSigunguInfo", "/minPttnLawSearch", "/getKeywordLawInfo"):
    st, b = get(B + op, **q)
    show("민원 " + (op or "(기본 주소)"), st, b, 200)
