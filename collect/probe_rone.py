"""부동산원 R-ONE: 매입자 연령대·거주지별 아파트 매매거래 통계표 찾기(수요자 보기용 확인)."""
import json, os, time, urllib.parse, urllib.request
KEY = os.environ.get("RONE_API_KEY", "").strip()
BASE = "https://www.reb.or.kr/r-one/openapi/"
def get(api, **q):
    q = {"KEY": KEY, "Type": "json", **q}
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
print("통계표", len(tabs))
hit = [t for t in tabs if "매입자" in t.get("STATBL_NM", "") or ("거래" in t.get("STATBL_NM", "") and ("연령" in t.get("STATBL_NM", "") or "거주지" in t.get("STATBL_NM", "")))]
for t in hit:
    print(" ", t.get("STATBL_ID"), t.get("STATBL_NM"), t.get("DTACYCLE_INFO") or t.get("DTACYCLE_CD"), {k: v for k, v in t.items() if k not in ("STATBL_ID", "STATBL_NM")})
for t in hit[:8]:
    sid = t["STATBL_ID"]
    it, n = rows(get("SttsApiTblItm.do", STATBL_ID=sid, pSize=200))
    print("\n==", sid, t.get("STATBL_NM"), "항목", n)
    for x in it[:30]: print("   ", {k: x[k] for k in x if k in ("ITM_ID", "ITM_NM", "ITM_FULLNM", "UI_NM", "ITM_TAG")})
    for cyc in ("MM", "QY", "YY"):
        d, n = rows(get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD=cyc, START_WRTTIME="202607", END_WRTTIME="202612", pSize=60))
        if d:
            print("   자료", cyc, "총", n, "열", list(d[0].keys()))
            for x in d[:12]: print("    ", {k: x.get(k) for k in ("WRTTIME_IDTFR_ID", "CLS_ID", "CLS_NM", "CLS_FULLNM", "ITM_ID", "ITM_NM", "DTA_VAL", "UI_NM")})
            gu = [x for x in d if "강남" in (x.get("CLS_FULLNM") or "") or "수성" in (x.get("CLS_FULLNM") or "")]
            for x in gu[:8]: print("     구", {k: x.get(k) for k in ("WRTTIME_IDTFR_ID", "CLS_FULLNM", "ITM_NM", "DTA_VAL")})
            break
