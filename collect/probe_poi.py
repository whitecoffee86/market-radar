"""OpenStreetMap(Overpass)로 역·학교·병원·대형마트를 받을 수 있는지, 태그가 어떤지 살펴본다 (시험용).

키가 필요 없다. 수원~서울 남부 한 칸만 받아 개수와 표본 태그를 찍고, 전국 개수는 count 로만 본다.
"""
import collections
import json
import time
import urllib.parse
import urllib.request

EPS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
       "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
UA = {"User-Agent": "market-radar/1.0 (+https://github.com/whitecoffee86/market-radar)"}
BB = "37.20,126.90,37.55,127.15"
KR = 'area["ISO3166-1"="KR"][admin_level=2]->.kr;'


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
            print(f"  ✗ {ep.split('/')[2]} {type(e).__name__}: {str(e)[:120]}")
    return {"elements": []}


def keys(els, n=25):
    c = collections.Counter(k for e in els for k in (e.get("tags") or {}))
    print("  태그:", ", ".join(f"{k}:{v}" for k, v in c.most_common(n)))


def show(els, n=8, fields=("name", "railway", "station", "subway", "train", "network", "operator", "line", "ref",
                            "amenity", "healthcare", "healthcare:speciality", "beds", "brand", "shop", "isced:level",
                            "school", "grades")):
    for e in els[:n]:
        t = e.get("tags") or {}
        print("   ·", e["type"], {k: t[k] for k in fields if k in t})


def main():
    print("== 1. 노선(route 관계) — 수원~서울 남부")
    j = q(f'[out:json][timeout:180];rel["route"~"^(subway|light_rail|train|monorail)$"]({BB});out tags;')
    els = j["elements"]
    keys(els)
    c = collections.Counter((e["tags"].get("route"), e["tags"].get("ref") or e["tags"].get("name")) for e in els)
    for k, v in sorted(c.items(), key=str)[:60]:
        print("   ", k, v)

    print("== 2. 역 노드 (railway=station/halt)")
    j = q(f'[out:json][timeout:180];node["railway"~"^(station|halt)$"]({BB});out;')
    els = j["elements"]
    keys(els, 40)
    print("  station=", collections.Counter((e["tags"].get("station") or "-") for e in els))
    show(els, 15)

    print("== 2b. 역에 노선 이름 붙이기: route 관계 멤버(정차 위치) — 한 노선만 표본")
    j = q(f'[out:json][timeout:180];rel["route"="subway"]({BB});out body 2;')
    for e in j["elements"][:2]:
        roles = collections.Counter(m.get("role") for m in e.get("members", []))
        print("   rel", e["tags"].get("name"), "members", len(e.get("members", [])), dict(roles))

    print("== 3. 학교")
    j = q(f'[out:json][timeout:180];nwr["amenity"="school"]({BB});out center tags;')
    els = j["elements"]
    keys(els)
    suf = collections.Counter()
    for e in els:
        nm = (e.get("tags") or {}).get("name", "")
        suf["초" if nm.endswith("초등학교") else "중" if nm.endswith("중학교") else "고" if nm.endswith("고등학교") else "기타"] += 1
    print("  이름 끝:", dict(suf))
    show([e for e in els if not (e.get("tags") or {}).get("name", "").endswith("학교")], 10)

    print("== 4. 병원")
    j = q(f'[out:json][timeout:180];nwr["amenity"="hospital"]({BB});out center tags;')
    els = j["elements"]
    keys(els)
    show(els, 30)

    print("== 5. 대형마트·백화점")
    j = q(f'[out:json][timeout:180];nwr["shop"~"^(department_store|mall|supermarket|wholesale)$"]({BB});out center tags;')
    els = j["elements"]
    keys(els)
    print("  brand:", collections.Counter((e.get("tags") or {}).get("brand") or "-" for e in els).most_common(20))
    show([e for e in els if (e.get("tags") or {}).get("shop") != "supermarket"], 15)

    print("== 6. 전국 개수")
    for lab, sel in [("역", 'node["railway"~"^(station|halt)$"]'), ("학교", 'nwr["amenity"="school"]'),
                     ("병원", 'nwr["amenity"="hospital"]'), ("백화점·몰", 'nwr["shop"~"^(department_store|mall)$"]'),
                     ("공원(면)", 'way["leisure"="park"]')]:
        j = q(f'[out:json][timeout:200];{KR}{sel}(area.kr);out count;')
        for e in j["elements"]:
            print(f"   {lab}: {e.get('tags')}")
        time.sleep(2)


if __name__ == "__main__":
    main()
