"""ECOS 키로 금리 항목 코드 확인."""
import json, os, sys, urllib.request, urllib.parse
K = os.environ.get("ECOS_API_KEY", "").strip()
if not K: sys.exit("::error::ECOS_API_KEY 없음")
B = "https://ecos.bok.or.kr/api/"
def get(path):
    try:
        return json.loads(urllib.request.urlopen(B + path.replace("{K}", K), timeout=40).read().decode("utf-8"))
    except Exception as e:
        return {"err": type(e).__name__}
for sc in ("121Y006", "721Y001", "121Y013"):
    d = get("StatisticItemList/{K}/json/kr/1/300/" + sc)
    rows = (d.get("StatisticItemList") or {}).get("row", [])
    print("==", sc, rows[0]["STAT_NAME"] if rows else d)
    for r in rows:
        if r["CYCLE"] == "M":
            print("  ", r["ITEM_CODE"], r["ITEM_NAME"], "|", r.get("P_ITEM_NAME"), "|", r["START_TIME"], "~", r["END_TIME"])
d = get("StatisticSearch/{K}/json/kr/1/100/722Y001/M/202501/202612/0101000")
print("기준금리", [(r["TIME"], r["DATA_VALUE"]) for r in (d.get("StatisticSearch") or {}).get("row", [])] or d)
d = get("StatisticSearch/{K}/json/kr/1/5/817Y002/D/20261210/20261218/010200000")
print("국고채3년 일별", [(r["TIME"], r["DATA_VALUE"], r["ITEM_NAME1"]) for r in (d.get("StatisticSearch") or {}).get("row", [])] or d)
