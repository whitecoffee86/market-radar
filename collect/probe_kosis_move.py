"""확인용: KOSIS 에서 ① HUG 민간아파트 초기분양률 ② 시군구별 전입·전출 표를 찾고 한 번씩 불러 본다. 키는 출력하지 않는다."""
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


def show(org, tbl, prd, n=2, **kw):
    q = {"method": "getList", "apiKey": key, "itmId": "ALL", "objL1": "ALL", "objL2": "", "format": "json", "jsonVD": "Y",
         "prdSe": prd, "newEstPrdCnt": str(n), "orgId": org, "tblId": tbl}
    q.update(kw)
    r = get("https://kosis.kr/openapi/Param/statisticsParameterData.do", q)
    if not isinstance(r, list):
        print("표", org, tbl, prd, kw, "→", str(r)[:200])
        return None
    uniq = lambda k: sorted({str(x.get(k)) for x in r if x.get(k) is not None})
    print("표", org, tbl, prd, kw, "→", len(r), "줄 | 시점", uniq("PRD_DE"), "| 항목", [(x, y) for x, y in sorted({(str(a.get("ITM_ID")), str(a.get("ITM_NM"))) for a in r})][:14],
          "| 단위", uniq("UNIT_NM")[:4])
    c1 = sorted({(str(a.get("C1")), str(a.get("C1_NM"))) for a in r})
    print("   C1", len(c1), "개 · 예", c1[:24])
    if any(a.get("C2") for a in r):
        c2 = sorted({(str(a.get("C2")), str(a.get("C2_NM"))) for a in r})
        print("   C2", len(c2), "개 · 예", c2[:14])
    print("   줄 예", [(x.get("PRD_DE"), x.get("C1_NM"), x.get("C2_NM"), x.get("ITM_NM"), x.get("DT")) for x in r[:6]])
    return r


found = []
for word in ("초기분양률", "민간아파트 분양률", "시군구별 이동자수"):
    r = get("https://kosis.kr/openapi/statisticsSearch.do", {"method": "getList", "apiKey": key, "searchNm": word, "format": "json", "jsonVD": "Y", "resultCount": 20})
    print("검색", word, "→", type(r).__name__, len(r) if isinstance(r, list) else "")
    if isinstance(r, list):
        for x in r[:20]:
            print("   ", x.get("ORG_ID"), x.get("TBL_ID"), x.get("TBL_NM"), "|", x.get("STAT_NM"), "|", x.get("STRT_PRD_DE"), "~", x.get("END_PRD_DE"))
            if "분양률" in str(x.get("TBL_NM")):
                found.append((str(x.get("ORG_ID")), str(x.get("TBL_ID"))))
    else:
        print("   ", str(r)[:300])
seen = set()
for org, tbl in found[:4]:
    if (org, tbl) in seen:
        continue
    seen.add((org, tbl))
    for prd in ("Q", "M"):
        if show(org, tbl, prd, 2):
            break
        if show(org, tbl, prd, 2, objL2="ALL"):
            break
# 전입·전출: 시군구별 이동자수(월)
show("101", "DT_1B26001_A01", "M", 1)
show("101", "DT_1B26001_A01", "M", 1, objL2="ALL")
show("101", "DT_1B26001", "M", 1)
