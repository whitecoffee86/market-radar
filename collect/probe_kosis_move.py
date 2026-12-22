"""확인용: KOSIS 에서 앞으로 나올 분양 물량을 가늠할 표(주택 인허가·착공·분양 실적)를 찾고, 시군구 단위로 나오는지 본다. 키는 출력하지 않는다."""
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


def show(org, tbl, prd, n=1):
    for extra in ({}, {"objL2": "ALL"}, {"objL2": "ALL", "objL3": "ALL"}, {"objL2": "ALL", "objL3": "ALL", "objL4": "ALL"}):
        q = {"method": "getList", "apiKey": key, "itmId": "ALL", "objL1": "ALL", "objL2": "", "format": "json", "jsonVD": "Y",
             "prdSe": prd, "newEstPrdCnt": str(n), "orgId": org, "tblId": tbl}
        q.update(extra)
        r = get("https://kosis.kr/openapi/Param/statisticsParameterData.do", q)
        if not isinstance(r, list):
            last = str(r)[:160]
            continue
        uniq = lambda k: sorted({str(x.get(k)) for x in r if x.get(k) is not None})
        print("  표", org, tbl, prd, list(extra), "→", len(r), "줄 | 시점", uniq("PRD_DE")[-3:], "| 항목", sorted({(str(a.get("ITM_ID")), str(a.get("ITM_NM"))) for a in r})[:10], "| 단위", uniq("UNIT_NM")[:3])
        for k in ("C1", "C2", "C3", "C4"):
            cs = sorted({(str(a.get(k)), str(a.get(k + "_NM"))) for a in r if a.get(k)})
            if cs:
                print("     ", k, a_name(r, k), len(cs), "개 · 예", cs[:10], "…", cs[-4:])
        print("      줄 예", [(x.get("PRD_DE"), x.get("C1_NM"), x.get("C2_NM"), x.get("C3_NM"), x.get("ITM_NM"), x.get("DT")) for x in r[:4]])
        return True
    print("  표", org, tbl, prd, "→", last)
    return False


def a_name(r, k):
    return str(r[0].get(k + "_OBJ_NM") or "")


seen, cand = set(), []
for word in ("주택건설 인허가실적", "주택 착공실적", "시군구별 착공", "공동주택 분양실적", "분양승인", "주택건설실적 시군구"):
    r = get("https://kosis.kr/openapi/statisticsSearch.do", {"method": "getList", "apiKey": key, "searchNm": word, "format": "json", "jsonVD": "Y", "resultCount": 25})
    print("검색", word, "→", len(r) if isinstance(r, list) else str(r)[:200])
    if not isinstance(r, list):
        continue
    for x in r:
        k = (str(x.get("ORG_ID")), str(x.get("TBL_ID")))
        nm = str(x.get("TBL_NM"))
        if k in seen:
            continue
        seen.add(k)
        print("   ", k[0], k[1], nm, "|", x.get("STAT_NM"), "|", x.get("STRT_PRD_DE"), "~", x.get("END_PRD_DE"))
        if any(w in nm for w in ("인허가", "착공", "분양")) and str(x.get("END_PRD_DE") or "") >= "2026":
            cand.append((("시군구" in nm) * 2 + ("월" in nm), k, nm))
cand.sort(key=lambda t: -t[0])
print("\n구조 확인:", len(cand), "개 가운데 앞 10개")
for _, (org, tbl), nm in cand[:10]:
    print(" ·", nm)
    show(org, tbl, "M") or show(org, tbl, "Y")
