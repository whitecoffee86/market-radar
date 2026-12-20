"""생활시설 시험 2: 역에 노선 붙이기(OSM route 관계), 공공데이터 학교·병원 API 활용신청 여부, 넓은 범위 요청 시간.

키 값은 찍지 않는다. 응답의 머리 부분과 개수만 본다.
"""
import collections
import json
import os
import time
import urllib.parse
import urllib.request

EPS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass.private.coffee/api/interpreter",
       "https://overpass-api.de/api/interpreter"]
UA = {"User-Agent": "market-radar/1.0 (+https://github.com/whitecoffee86/market-radar)"}
BB = "37.20,126.90,37.55,127.15"


def q(ql, timeout=200):
    for ep in EPS:
        t0 = time.time()
        try:
            data = urllib.parse.urlencode({"data": ql}).encode()
            req = urllib.request.Request(ep, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                j = json.load(r)
            print(f"  ← {ep.split('/')[2]} {time.time() - t0:.1f}s, {len(j.get('elements', []))} elements")
            return j
        except Exception as e:
            print(f"  ✗ {ep.split('/')[2]} {type(e).__name__}: {str(e)[:100]}")
    return {"elements": []}


def get(url, timeout=40):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.status, r.read(600).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(300).decode("utf-8", "replace")
    except Exception as e:
        return 0, type(e).__name__ + ": " + str(e)[:120]


def main():
    print("== A. 노선 관계 + 정차 노드 (수원~서울 남부)")
    j = q(f'[out:json][timeout:180];rel["route"~"^(subway|light_rail|train|monorail)$"]({BB})->.r;.r out body;node(r.r:"stop");out;'
          f'node(r.r:"stop_entry_only");out;node(r.r:"stop_exit_only");out;')
    rels = [e for e in j["elements"] if e["type"] == "relation"]
    nodes = {e["id"]: e for e in j["elements"] if e["type"] == "node"}
    print(f"  관계 {len(rels)} · 정차 노드 {len(nodes)}")
    for r in rels[:6]:
        t = r["tags"]
        stops = [nodes.get(m["ref"]) for m in r["members"] if m["type"] == "node" and m.get("role", "").startswith("stop")]
        print("   ", t.get("route"), "|", t.get("ref"), "|", t.get("name"), "|", t.get("colour"), "|", t.get("network"),
              "→", [((s or {}).get("tags") or {}).get("name") for s in stops[:6]])
    print("  정차 노드 태그 표본:", [n.get("tags") for n in list(nodes.values())[:3]])

    print("== B. 지하철 출입구 개수 (같은 범위)")
    j = q(f'[out:json][timeout:120];node["railway"="subway_entrance"]({BB});out count;')
    print("   ", [e.get("tags") for e in j["elements"]])

    print("== C. 경기도 범위 학교 이름만 (넓은 범위 요청 시간)")
    j = q('[out:json][timeout:200];nwr["amenity"="school"](36.89,126.37,38.30,127.86);out center tags;')
    suf = collections.Counter()
    for e in j["elements"]:
        nm = (e.get("tags") or {}).get("name", "")
        suf["초" if nm.endswith("초등학교") else "중" if nm.endswith("중학교") else "고" if nm.endswith("고등학교") else "기타"] += 1
    print("   ", dict(suf))

    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    print("== D. 공공데이터포털 API 활용신청 여부 (키 값은 찍지 않음)")
    if not key:
        print("   키 없음")
        return
    k = urllib.parse.quote(key, safe="")
    tests = {
        "학교 위치 표준데이터": f"http://api.data.go.kr/openapi/tn_pubr_public_elesch_mskul_lc_api?serviceKey={k}&pageNo=1&numOfRows=2&type=json",
        "심평원 병원정보 v2": f"https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList?serviceKey={k}&pageNo=1&numOfRows=2&clCd=11&_type=json",
        "도시철도 역사 표준데이터": f"http://api.data.go.kr/openapi/tn_pubr_public_cty_rlrd_stn_info_api?serviceKey={k}&pageNo=1&numOfRows=2&type=json",
        "대규모점포 표준데이터": f"http://api.data.go.kr/openapi/tn_pubr_public_lrgsclstr_api?serviceKey={k}&pageNo=1&numOfRows=2&type=json",
    }
    for lab, u in tests.items():
        st, body = get(u)
        body = body.replace(key, "***")
        print(f"   {lab}: HTTP {st} · {' '.join(body.split())[:260]}")


if __name__ == "__main__":
    main()
