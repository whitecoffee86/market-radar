"""새로 활용신청한 API들이 키를 받는지 한 번씩만 불러 본다(강남구 이번 달 · 종합병원 1쪽). 키는 출력하지 않는다."""
import datetime as dt
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trades as T  # noqa: E402

key = T.get_key()
if not key:
    sys.exit("DATA_GO_KR_KEY 없음")
ym = dt.datetime.now(T.KST).strftime("%Y%m")
APIS = [("전월세", "아파트 전월세 실거래가 자료", "https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent"),
        ("분양권전매", "아파트 분양권전매 실거래가 자료", "https://apis.data.go.kr/1613000/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade"),
        ("오피스텔 매매", "오피스텔 매매 실거래가 자료", "https://apis.data.go.kr/1613000/RTMSDataSvcOffiTrade/getRTMSDataSvcOffiTrade")]
for nm, api, url in APIS:
    T.URL, T.API_NAME, T.stop, T.fail_streak = url, api, "", 0
    try:
        got = T.call(key, "11680", ym, 1)
    except SystemExit as e:
        print(f"[{nm}] " + str(e).replace(key, "***"))
        continue
    if got is None:
        print(f"[{nm}] 응답 없음(연결 끊김) — 잠시 뒤 다시")
        continue
    n, items = got
    print(f"[{nm}] 정상 · 강남구 {ym} {n:,}건")
    if items:
        print(f"[{nm}] 열: " + ", ".join(items[0].keys()))
        print(f"[{nm}] 예: " + str({k: items[0][k] for k in list(items[0])[:16]}))
# 심평원 병원정보서비스(종합병원 1쪽)
q = urllib.parse.urlencode({"serviceKey": key, "pageNo": 1, "numOfRows": 3, "clCd": "11"})
try:
    with urllib.request.urlopen("https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList?" + q, timeout=60) as r:
        body = r.read().decode("utf-8", "replace")
    print("[병원] " + ("정상 · " + body[body.find("<totalCount>"):body.find("</totalCount>") + 13] if "<totalCount>" in body else body[:300]).replace(key, "***"))
except Exception as e:  # noqa: BLE001
    print(f"[병원] {type(e).__name__} {str(e)[:200]}".replace(key, "***"))
