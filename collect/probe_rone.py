"""부동산원 R-ONE: 주택 공급(인허가·착공·준공·분양·입주) 통계표 찾기 — 공급 파이프라인 확인용."""
import json, os, re, time, urllib.parse, urllib.request
from collections import Counter
KEY = os.environ.get("RONE_API_KEY", "").strip()
BASE = "https://www.reb.or.kr/r-one/openapi/"
def get(api, **q):
    q = {"KEY": KEY, "Type": "json", **q}
    err = ""
    for w in (0, 3, 8):
        time.sleep(w)
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(BASE + api + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace"))
        except Exception as e:
            err = type(e).__name__
    print("실패", api, q.get("STATBL_ID"), err); return {}
def rows(d):
    for k, v in d.items():
        if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) and "row" in v[1]:
            return v[1]["row"], v[0].get("head", [{}])[0].get("list_total_count")
    return [], 0
tabs, p = [], 1
while p < 20:
    r, n = rows(get("SttsApiTbl.do", pIndex=p, pSize=1000))
    tabs += r
    if len(r) < 1000: break
    p += 1
print("통계표", len(tabs), "열", list(tabs[0].keys()) if tabs else [])
RX = re.compile(r"인허가|착공|준공|입주|분양|사용검사|건설실적|공급|물량")
hit = [t for t in tabs if RX.search(t.get("STATBL_NM", ""))]
print("찾은 표", len(hit))
for t in hit:
    print(" ", t.get("STATBL_ID"), "|", t.get("STATBL_NM"), "|", t.get("DTACYCLE_INFO") or t.get("DTACYCLE_CD"), "|", t.get("DATA_START_YY"), t.get("DATA_END_YY"), "|", (t.get("TOP_LVL_NM") or ""), (t.get("STATBL_CMMT") or "")[:60])
def look(t):
    sid = t["STATBL_ID"]
    it, n = rows(get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000))
    cls = [x for x in it if x.get("ITM_TAG") != "항목"]
    itm = [x for x in it if x.get("ITM_TAG") == "항목"]
    depth = Counter((x.get("ITM_FULLNM") or "").count(">") for x in cls)
    print("\n==", sid, t.get("STATBL_NM"), "| 분류", len(cls), "깊이", dict(depth), "| 항목", [(x["ITM_ID"], x["ITM_NM"], x.get("UI_NM")) for x in itm][:12])
    print("   분류 예", [x.get("ITM_FULLNM") for x in cls][:14])
    deep = [x.get("ITM_FULLNM") for x in cls if "수원" in (x.get("ITM_FULLNM") or "") or "강남" in (x.get("ITM_FULLNM") or "")]
    print("   시군구 예", deep[:8])
    for cyc in ("MM", "QY", "HY", "YY"):
        d, n = rows(get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD=cyc, START_WRTTIME="2024" if cyc == "YY" else "202401", pSize=1000))
        if d:
            tp = sorted(Counter(x["WRTTIME_IDTFR_ID"] for x in d))
            print("   자료", cyc, "총", n, "시점", tp[:3], "…", tp[-3:])
            for x in [x for x in d if (x.get("CLS_FULLNM") or "") in ("전국", "전국>계", "전국>총계", "서울", "서울>계", "경기>수원시", "경기>수원시>영통구")][:8]:
                print("     ", {k: x.get(k) for k in ("WRTTIME_IDTFR_ID", "CLS_FULLNM", "GRP_FULLNM", "ITM_NM", "DTA_VAL", "UI_NM")})
            break
for t in hit[:24]:
    try:
        look(t)
    except Exception as e:  # noqa: BLE001
        print("오류", t.get("STATBL_ID"), type(e).__name__)
