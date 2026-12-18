"""부동산원 미분양주택현황 등 공급 통계표의 지역·항목·최신 달 확인."""
import json, os, sys, time, urllib.request, urllib.parse
B = "https://www.reb.or.kr/r-one/openapi/"
KEY = os.environ.get("RONE_API_KEY", "").strip()
def get(name, **q):
    u = B + name + "?" + urllib.parse.urlencode(dict(q, KEY=KEY, Type="json"))
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode("utf-8", "replace"))
    v = d.get(name[:-3]); return (v[0]["head"][0]["list_total_count"], v[1]["row"]) if v else (0, [json.dumps(d, ensure_ascii=False)[:300]])
for sid, nm in (("T237973129847263", "미분양"), ("T244633134461863", "신규분양"), ("T237273130004614", "준공")):
    n, it = get("SttsApiTblItm.do", STATBL_ID=sid, pSize=1000)
    print("==", nm, sid, "분류·항목", n)
    tags = {}
    for x in it:
        if isinstance(x, dict): tags.setdefault(x["ITM_TAG"], []).append("%s:%s" % (x["ITM_ID"], x["ITM_FULLNM"]))
    for t, L in tags.items(): print(" ", t, len(L), "|".join(L[:400]) if t != "분류" else "|".join(L[:400]))
    n, d = get("SttsApiTblData.do", STATBL_ID=sid, DTACYCLE_CD="MM", START_WRTTIME="202609", pSize=1000)
    print(" 자료", n, "시점", sorted({x.get("WRTTIME_IDTFR_ID") for x in d if isinstance(x, dict)}))
    for x in d[:4]: print("  ", json.dumps(x, ensure_ascii=False)[:500])
