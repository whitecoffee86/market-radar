"""확인용: 브이월드 법정동(읍면동) 경계를 받을 수 있는지 — 동 단위 지도용."""
import json, os, urllib.parse, urllib.request
K = (os.environ.get("VWORLD_KEY") or "").strip()
print("키 있음" if K else "키 없음")
for dom in ("whitecoffee86.github.io", "https://whitecoffee86.github.io", ""):
    q = {"service": "data", "request": "GetFeature", "data": "LT_C_ADEMD_INFO", "key": K, "format": "json", "size": 100, "page": 1,
         "geometry": "true", "attribute": "true", "crs": "EPSG:4326", "attrFilter": "emd_cd:like:41117"}
    if dom: q["domain"] = dom
    try:
        r = urllib.request.urlopen(urllib.request.Request("https://api.vworld.kr/req/data?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=40)
        b = r.read(); d = json.loads(b)
        resp = d.get("response", {})
        st = resp.get("status"); err = resp.get("error")
        fc = (resp.get("result") or {}).get("featureCollection") or {}
        fs = fc.get("features") or []
        print("domain=", dom or "(없음)", "| 상태", st, err, "| 크기", len(b), "| 동", len(fs), "| 전체", (resp.get("record") or {}), "| 쪽", resp.get("page"))
        if fs:
            f = fs[0]; g = f["geometry"]
            npt = sum(len(ring) for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]) for ring in poly)
            print("   속성", f["properties"], "| 모양", g["type"], "점", npt)
            print("   이름들", [x["properties"].get("emd_kor_nm") for x in fs][:20])
            break
    except Exception as e:
        print("domain=", dom, "실패", type(e).__name__, str(e)[:200])
