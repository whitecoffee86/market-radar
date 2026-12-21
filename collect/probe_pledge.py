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


P = "https://apis.data.go.kr/9760000/ElecPrmsInfoInqireService/getCnddtElecPrmsInfoInqire"
st, b = get(P, sgId="20260603", sgTypecode="4", cnddtId="100000000", numOfRows="1", pageNo="1", resultType="json")
show("공약(가짜 후보 ID로 등록 여부만)", st, b.replace("\n", " "), 400)
for svc in ("WinnerInfoInqireService2", "WinnerInfoInqireService3", "WinnerInfoInqireService"):
    st, b = get(f"https://apis.data.go.kr/9760000/{svc}/getWinnerInfoInqire", sgId="20260603", sgTypecode="4", sdName="경기도", numOfRows="3", pageNo="1", resultType="json")
    show("당선인 " + svc, st, b.replace("\n", " "), 500)
for svc, op in (("PofelcddInfoInqireService", "getPofelcddRegistSttusInfoInqire"), ("CommonCodeService", "getCommonSgCodeList")):
    st, b = get(f"https://apis.data.go.kr/9760000/{svc}/{op}", sgId="20260603", sgTypecode="4", sdName="경기도", numOfRows="3", pageNo="1", resultType="json")
    show(svc, st, b.replace("\n", " "), 500)
raise SystemExit
B = "https://apis.data.go.kr/1140100/minAnalsInfoView8/minPrcsInstInfo"
for code in ("1140100", "1613000", "6410000"):          # 권익위 · 국토부 · 경기도
    st, b = get(B, target="pttn", searchword="주차", dateFrom="20251101", dateTo="20251130", mainSubCode=code)
    show("민원 minPrcsInstInfo 기관 " + code, st, b.replace("\n", " "), 700)
