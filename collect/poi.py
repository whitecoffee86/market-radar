"""생활시설: 지하철·철도역(노선·환승), 초·중·고, 종합병원, 백화점·대형마트 → poi/poi.json

- 역·마트: 오픈스트리트맵(Overpass, 키 불필요). 역은 노선(route 관계)의 정차 위치를 가장 가까운 역에 붙여 노선 목록을 만든다.
- 학교: 공공데이터포털 '전국초중등학교위치표준데이터'(DATA_GO_KR_KEY 활용신청 필요). 안 되면 오픈스트리트맵 학교로 대신한다.
- 병원: 건강보험심사평가원 병원정보서비스의 상급종합·종합병원(활용신청 필요). 안 되면 비워 둔다(의원·요양병원과 섞이지 않게).

한 출처가 실패해도 지난 파일의 그 부분을 그대로 둔다. 지도 데이터 © OpenStreetMap contributors (ODbL).
"""
import datetime as dt
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "poi" / "poi.json"
ENT = ROOT / "poi" / "ent.json"
LINES = ROOT / "poi" / "lines.json"       # 전철·지하철 노선 경로(지도에 얇은 선으로)           # 지하철 출입구(보고서 빌더의 ver8 교통 점수용, 지도에는 안 씀)
KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "market-radar/1.0 (+https://github.com/whitecoffee86/market-radar)"}
EPS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
       "https://overpass.private.coffee/api/interpreter"]
# 남한을 여덟 칸으로 나눠 받는다(한 번에 받으면 서버가 시간 초과를 낸다)
BOXES = [(37.40, 126.00, 38.70, 127.30), (37.40, 127.30, 38.70, 129.60), (36.30, 125.90, 37.40, 127.30),
         (36.30, 127.30, 37.40, 129.70), (35.20, 125.90, 36.30, 127.60), (35.20, 127.60, 36.30, 129.70),
         (33.90, 125.00, 35.20, 127.60), (33.90, 127.60, 35.20, 129.40)]
EXTRA_BOXES = [(33.05, 126.05, 33.65, 127.00), (37.40, 130.75, 37.60, 131.00)]     # 제주, 울릉
CALLS = 0


def log(*a):
    print(*a, flush=True)


# ── 남한 안인지 (북한·대마도 빼기) ─────────────────────────────────────────────
MDL = [(126.55, 37.77), (126.68, 37.95), (127.10, 38.10), (127.50, 38.30), (128.10, 38.32), (128.36, 38.62)]


def in_south(lon, lat):
    if not (124.5 <= lon <= 131.0 and 33.0 <= lat <= 38.7):
        return False
    if 129.15 <= lon <= 129.55 and 34.05 <= lat <= 34.75:          # 대마도
        return False
    if lat < 37.70:
        return True
    if lon < MDL[0][0]:
        return lat < 37.82
    if lon >= MDL[-1][0]:
        return lat < 38.62
    for (x0, y0), (x1, y1) in zip(MDL, MDL[1:]):
        if x0 <= lon <= x1:
            return lat < y0 + (y1 - y0) * (lon - x0) / (x1 - x0)
    return True


def dist_m(a, b):
    dy = (a[1] - b[1]) * 111320
    dx = (a[0] - b[0]) * 111320 * math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot(dx, dy)


# ── Overpass ─────────────────────────────────────────────────────────────────
def overpass(ql, tries=2):
    global CALLS
    for _ in range(tries):
        for ep in EPS:
            CALLS += 1
            t0 = time.time()
            try:
                req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": ql}).encode(), headers=UA)
                with urllib.request.urlopen(req, timeout=190) as r:
                    j = json.load(r)
                if j.get("remark") and "runtime error" in j["remark"]:
                    raise RuntimeError(j["remark"][:80])
                log(f"    ← {ep.split('/')[2]} {time.time() - t0:.0f}초 · {len(j.get('elements', []))}개")
                return j.get("elements", [])
            except Exception as e:
                log(f"    ✗ {ep.split('/')[2]} {type(e).__name__}: {str(e)[:90]}")
                time.sleep(3)
    raise RuntimeError("Overpass 응답 없음")


def bb(b):
    return f"{b[0]},{b[1]},{b[2]},{b[3]}"


# ── 노선 이름 ───────────────────────────────────────────────────────────────
SKIP_TRAIN = re.compile(r"무궁화|새마을|누리로|ITX[- ]?마음|관광|화물|O-train|V-train|S-train|해랑")


def tidy_line(lab):
    """같은 노선의 갈래(급행·계통·지선·방향·셔틀·직통/일반)를 하나로 묶는다."""
    if not lab:
        return lab
    lab = re.sub(r"\s*\([^)]*방향\)", "", lab)
    lab = re.sub(r"\s+(급행|셔틀|.+계통|.+지선)$", "", lab)
    if "공항철도" in lab and "자기부상" not in lab:
        return "공항철도"
    if re.search(r"ITX[- ]?마음", lab):
        return None
    return lab.strip()
PREFIX = [("수도권 전철 ", ""), ("서울 지하철 ", ""), ("서울 도시철도 ", ""), ("부산 도시철도 ", "부산 "), ("부산 지하철 ", "부산 "),
          ("대구 도시철도 ", "대구 "), ("광주 도시철도 ", "광주 "), ("대전 도시철도 ", "대전 "), ("인천 도시철도 ", "인천 "),
          ("인천 지하철 ", "인천 ")]


def line_label(t):
    """route 관계 태그 → 짧은 노선 이름. 일반 열차(무궁화·새마을 등)는 None."""
    route, ref, name = t.get("route", ""), (t.get("ref") or "").strip(), (t.get("name") or "").strip()
    head = name.split(":")[0].strip()
    if "GTX" in ref or "GTX" in head:
        m = re.search(r"GTX-?([A-Z])", ref + " " + head)
        return "GTX-" + m.group(1) if m else "GTX"
    if "SRT" in head:
        return "SRT"
    if "KTX" in head:
        return "KTX"
    if "ITX-청춘" in head:
        return "ITX-청춘"
    if route == "train" and SKIP_TRAIN.search(head):
        return None
    for a, b in PREFIX:
        if head.startswith(a):
            head = b + head[len(a):]
            break
    if not head:
        if not ref:
            return None
        head = ref + ("호선" if ref.isdigit() else "")
    head = head.replace("·", "")
    if head == "AREX":
        head = "공항철도"
    return tidy_line(head)


def norm(nm):
    nm = re.sub(r"\([^)]*\)", "", nm or "")
    nm = re.sub(r"\s+", "", nm)
    return re.sub(r"역$", "", nm)


def build_stations(elements):
    """Overpass 결과(역 노드 + route 관계 + 정차 노드) → [{n, lon, lat, lines:set, colours}]"""
    nodes = {e["id"]: e for e in elements if e["type"] == "node"}
    stations = [e for e in nodes.values() if (e.get("tags") or {}).get("railway") in ("station", "halt")
                and (e.get("tags") or {}).get("name") and in_south(e["lon"], e["lat"])]
    st = [{"n": norm(e["tags"].get("name:ko") or e["tags"]["name"]), "lon": e["lon"], "lat": e["lat"], "lines": set(),
           "kind": e["tags"].get("station", ""), "id": e["id"]} for e in stations]
    grid = {}

    def cell(lon, lat):
        return int(lat * 200), int(lon * 160)            # 약 0.55km × 0.6km 칸

    def put(x):
        grid.setdefault(cell(x["lon"], x["lat"]), []).append(x)

    def near(lon, lat):
        cy, cx = cell(lon, lat)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yield from grid.get((cy + dy, cx + dx), ())

    for x in st:
        put(x)
    colours = {}
    for r in (e for e in elements if e["type"] == "relation"):
        lab = line_label(r.get("tags") or {})
        if not lab:
            continue
        if r["tags"].get("colour") and lab not in colours:
            colours[lab] = r["tags"]["colour"]
        for m in r.get("members", []):
            if m["type"] != "node" or not str(m.get("role", "")).startswith("stop"):
                continue
            s = nodes.get(m["ref"])
            if not s or "lon" not in s or not in_south(s["lon"], s["lat"]):
                continue
            sn = norm((s.get("tags") or {}).get("name:ko") or (s.get("tags") or {}).get("name", ""))
            cands = [(dist_m((x["lon"], x["lat"]), (s["lon"], s["lat"])), i, x) for i, x in enumerate(near(s["lon"], s["lat"]))]
            cands = [c for c in cands if c[0] < 450]
            same = [c for c in cands if sn and c[2]["n"] == sn]
            pick = min(same or cands, key=lambda c: (c[0], c[1]))[2] if (same or cands) else None
            if pick is None and sn:
                pick = {"n": sn, "lon": s["lon"], "lat": s["lat"], "lines": set(), "kind": "", "id": m["ref"]}
                st.append(pick)
                put(pick)
            if pick is not None:
                pick["lines"].add(lab)
    # 같은 이름이 500m 안에 여러 개(노선별 역 노드)면 하나로 합친다
    out = []
    for x in sorted(st, key=lambda v: -len(v["lines"])):
        y = next((o for o in out if o["n"] == x["n"] and dist_m((o["lon"], o["lat"]), (x["lon"], x["lat"])) < 500), None)
        if y:
            y["lines"] |= x["lines"]
            y["kind"] = y["kind"] or x["kind"]
        else:
            out.append({**x, "lines": set(x["lines"])})
    out = [o for o in out if o["lines"] or o["kind"] in ("subway", "light_rail")]
    return out, colours


LINE_ORDER = ["KTX", "SRT", "GTX-A", "GTX-B", "GTX-C"]


def station_rows(stations):
    rows = []
    for s in stations:
        ln = sorted(s["lines"], key=lambda v: (LINE_ORDER.index(v) if v in LINE_ORDER else 9, len(v) > 4, v))
        hub = any(v in ("KTX", "SRT") or v.startswith("GTX") for v in ln)
        rows.append(["r" if hub else "s", s["n"], round(s["lon"], 5), round(s["lat"], 5), "|".join(ln)])
    return rows


def fetch_stations():
    els, seen = [], set()
    for b in BOXES + EXTRA_BOXES:
        log(f"  역 {bb(b)}")
        ql = (f'[out:json][timeout:180];(node["railway"~"^(station|halt)$"]({bb(b)}););out;'
              f'rel["route"~"^(subway|light_rail|monorail|train)$"]({bb(b)})->.r;.r out body;'
              f'node(r.r:"stop");out;node(r.r:"stop_entry_only");out;node(r.r:"stop_exit_only");out;')
        for e in overpass(ql):
            k = (e["type"], e["id"])
            if k not in seen:
                seen.add(k)
                els.append(e)
        time.sleep(2)
    return build_stations(els)


MART = re.compile(r"이마트|홈플러스|롯데마트|코스트코|트레이더스|하나로마트|하나로클럽|메가마트")
NOT_BIG = re.compile(r"이마트\s*24|에브리데이|익스프레스|노브랜드|슈퍼|편의점")


def big_mart(nm):
    """대형마트만 (하나로마트는 '클럽'만, 이마트24·익스프레스·에브리데이 같은 작은 가게는 뺀다)"""
    if NOT_BIG.search(nm) or not MART.search(nm):
        return False
    if "하나로" in nm and "클럽" not in nm:
        return False
    return True
DEPT = re.compile(r"백화점|아울렛|현대|롯데|신세계|갤러리아|AK|NC|더현대|스타필드")


def mart_rows(elements):
    rows, seen = [], []
    for e in elements:
        t = e.get("tags") or {}
        nm = t.get("name:ko") or t.get("name") or ""
        lon, lat = (e.get("lon"), e.get("lat")) if "lon" in e else ((e.get("center") or {}).get("lon"), (e.get("center") or {}).get("lat"))
        if not nm or lon is None or not in_south(lon, lat):
            continue
        shop = t.get("shop", "")
        if shop == "department_store" or (shop == "mall" and DEPT.search(nm)):
            k = "D"
        elif shop in ("supermarket", "wholesale", "mall", "hypermarket") and big_mart(nm):
            k = "M"
        else:
            continue
        if any(s[0] == nm and dist_m(s[1], (lon, lat)) < 300 for s in seen):
            continue
        seen.append((nm, (lon, lat)))
        rows.append([k, nm, round(lon, 5), round(lat, 5), ""])
    return rows


def fetch_marts():
    els = []
    for b in BOXES + EXTRA_BOXES:
        log(f"  마트·백화점 {bb(b)}")
        els += overpass(f'[out:json][timeout:180];nwr["shop"~"^(department_store|mall|supermarket|wholesale|hypermarket)$"]'
                        f'["name"~"{MART.pattern}|백화점|아울렛|스타필드"]({bb(b)});out center tags;')
        time.sleep(2)
    return mart_rows(els)


def simplify(pts, tol):
    """Douglas–Peucker (경도·위도를 미터로 어림해 계산)"""
    if len(pts) < 3:
        return pts
    k = math.cos(math.radians(pts[0][1]))
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a][0] * 111320 * k, pts[a][1] * 111320
        bx, by = pts[b][0] * 111320 * k, pts[b][1] * 111320
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) or 1e-9
        best, bi = -1, -1
        for i in range(a + 1, b):
            px, py = pts[i][0] * 111320 * k, pts[i][1] * 111320
            d = abs(dy * px - dx * py + bx * ay - by * ax) / L
            if d > best:
                best, bi = d, i
        if best > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, f in zip(pts, keep) if f]


def build_lines(elements, tol=28):
    """route 관계(멤버 목록) + 선로 way(geometry) → {노선: {"c": 색, "p": [[경도,위도,…], …]}}"""
    ways = {e["id"]: e for e in elements if e["type"] == "way" and e.get("geometry")}
    out = {}
    for r in (e for e in elements if e["type"] == "relation"):
        t = r.get("tags") or {}
        lab = line_label(t)
        if not lab or lab in ("KTX", "SRT", "ITX-청춘"):
            continue
        o = out.setdefault(lab, {"c": t.get("colour") or "", "ids": set()})
        o["c"] = o["c"] or t.get("colour") or ""
        for m in r.get("members", []):
            if m["type"] == "way" and m["ref"] in ways and not str(m.get("role", "")).startswith("platform"):
                o["ids"].add(m["ref"])
    res = {}
    for lab, o in out.items():
        polys = []
        for wid in sorted(o["ids"]):
            g = [(p["lon"], p["lat"]) for p in ways[wid]["geometry"]]
            if not any(in_south(x, y) for x, y in g):
                continue
            g = simplify(g, tol)
            if len(g) >= 2:
                polys.append([v for x, y in g for v in (round(x, 4), round(y, 4))])
        if polys:
            res[lab] = {"c": o["c"] or "#8A919C", "p": polys}
    return res


def fetch_lines():
    els, seen = [], set()
    for b in BOXES + EXTRA_BOXES:
        log(f"  노선 경로 {bb(b)}")
        ql = (f'[out:json][timeout:180];(rel["route"~"^(subway|light_rail|monorail)$"]({bb(b)});'
              f'rel["route"="train"]["network"~"전철|도시철도|광역|지하철"]({bb(b)}););out body;'
              f'way(r)["railway"];out geom;')
        for e in overpass(ql):
            k = (e["type"], e["id"])
            if k not in seen:
                seen.add(k)
                els.append(e)
        time.sleep(2)
    return build_lines(els)


def fetch_entrances():
    pts, seen = [], set()
    for b in BOXES + EXTRA_BOXES:
        log(f"  출입구 {bb(b)}")
        for e in overpass(f'[out:json][timeout:180];node["railway"~"^(subway_entrance|train_station_entrance)$"]({bb(b)});out;'):
            if e["id"] in seen or not in_south(e["lon"], e["lat"]):
                continue
            seen.add(e["id"])
            pts.append([round(e["lon"], 5), round(e["lat"], 5)])
        time.sleep(2)
    return sorted(pts)


SCHOOL_K = {"초등학교": "e", "중학교": "m", "고등학교": "h"}


def school_kind(nm, se=""):
    for suf, k in SCHOOL_K.items():
        if (se or "").startswith(suf) or nm.endswith(suf):
            return k
    return None


def osm_school_rows(elements):
    rows = []
    for e in elements:
        t = e.get("tags") or {}
        nm = (t.get("name:ko") or t.get("name") or "").strip()
        k = school_kind(nm)
        c = e if "lon" in e else (e.get("center") or {})
        if k and c.get("lon") is not None and in_south(c["lon"], c["lat"]):
            rows.append([k, nm, round(c["lon"], 5), round(c["lat"], 5), ""])
    return rows


def fetch_osm_schools():
    els = []
    for b in BOXES + EXTRA_BOXES:
        log(f"  학교(OSM) {bb(b)}")
        els += overpass(f'[out:json][timeout:180];nwr["amenity"="school"]["name"~"(초등|중|고등)학교$"]({bb(b)});out center tags;')
        time.sleep(2)
    return osm_school_rows(els)


# 병원(OSM): 심평원 서버가 안 될 때 대신. 대학·종합병원·의료원·응급실 위주, 요양·한방·치과·전문 의원은 뺀다
HOSP_SKIP = re.compile(r"요양|한방|한의|치과|정신|재활|동물|산후|노인|의원$|클리닉|피부|성형|안과|이비인후|비뇨|여성병원|아동병원|척추|관절|통증|검진")
HOSP_BIG = re.compile(r"대학|의료원|종합병원|의료센터|메디컬센터|국립|시립|도립|보훈|적십자|세브란스|아산|성모|기독|백병원|중앙병원|차병원|길병원|일산병원|보라매|녹색병원|명지병원")


def osm_hospital_rows(elements):
    rows = []
    for e in elements:
        t = e.get("tags") or {}
        nm = (t.get("name:ko") or t.get("name") or "").strip()
        if not nm or HOSP_SKIP.search(nm):
            continue
        er = t.get("emergency") == "yes"
        if not (er or HOSP_BIG.search(nm)):
            continue
        lon, lat = (e.get("lon"), e.get("lat")) if e["type"] == "node" else ((e.get("center") or {}).get("lon"), (e.get("center") or {}).get("lat"))
        if lon is None or not in_south(lon, lat):
            continue
        if any(r[1] == nm and dist_m((r[2], r[3]), (lon, lat)) < 400 for r in rows):    # 같은 병원이 점·건물로 두 번
            continue
        rows.append(["H", nm, round(lon, 5), round(lat, 5), "응급실 있음" if er else "병원"])
    return rows


def fetch_osm_hospitals():
    els = []
    for b in BOXES + EXTRA_BOXES:
        log(f"  병원(OSM) {bb(b)}")
        els += overpass(f'[out:json][timeout:180];nwr["amenity"="hospital"]["name"]({bb(b)});out center tags;')
        time.sleep(2)
    return osm_hospital_rows(els)


# ── 공공데이터포털 ─────────────────────────────────────────────────────────────
def get_key():
    return (os.environ.get("DATA_GO_KR_KEY") or "").strip()


class Skip(Exception):
    pass


class NotRegistered(Exception):
    pass


def http_get(url, timeout=60):
    global CALLS
    CALLS += 1
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if "NOT_REGISTERED" in body or "ACCESS_DENIED" in body or "PERMISSION_DENIED" in body:
            raise NotRegistered() from None
        raise


def school_rows_api(key):
    """전국초중등학교위치표준데이터 → [[e/m/h, 이름, 경도, 위도, '']]"""
    base = "https://api.data.go.kr/openapi/tn_pubr_public_elesch_mskul_lc_api"
    rows, page = [], 1
    while page < 60:
        q = {"serviceKey": key, "pageNo": page, "numOfRows": 1000, "type": "json"}
        txt = http_get(base + "?" + urllib.parse.urlencode(q))
        if "NOT_REGISTERED" in txt or "SERVICE_ACCESS_DENIED" in txt:
            raise NotRegistered()
        j = json.loads(txt)
        body = (j.get("response") or {}).get("body") or {}
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        for it in items:
            nm = (it.get("schoolNm") or "").strip()
            k = school_kind(nm, it.get("schoolSe") or "")
            try:
                lat, lon = float(it.get("latitude")), float(it.get("longitude"))
            except (TypeError, ValueError):
                continue
            if k and in_south(lon, lat) and (it.get("operSttus") or "운영") == "운영":
                rows.append([k, nm, round(lon, 5), round(lat, 5), ""])
        total = int(body.get("totalCount") or 0)
        if page * 1000 >= total or not items:
            break
        page += 1
        time.sleep(.3)
    return rows


def hospital_rows_api(key):
    """심평원 병원정보서비스: 상급종합(01)·종합병원(11) → [['H', 이름, 경도, 위도, 종별]]"""
    base = "https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList"
    rows = []
    for cl in ("01", "11"):
        page = 1
        while page < 10:
            q = {"serviceKey": key, "pageNo": page, "numOfRows": 500, "clCd": cl}
            txt = http_get(base + "?" + urllib.parse.urlencode(q), timeout=120)
            if "NOT_REGISTERED" in txt or "SERVICE_ACCESS_DENIED" in txt:
                raise NotRegistered()
            root = ET.fromstring(txt)
            items = root.findall(".//item")
            for it in items:
                g = lambda k: (it.findtext(k) or "").strip()
                try:
                    lon, lat = float(g("XPos")), float(g("YPos"))
                except ValueError:
                    continue
                if in_south(lon, lat):
                    rows.append(["H", g("yadmNm"), round(lon, 5), round(lat, 5), g("clCdNm") or ("상급종합" if cl == "01" else "종합병원")])
            total = int(root.findtext(".//totalCount") or 0)
            if page * 500 >= total or not items:
                break
            page += 1
            time.sleep(.3)
    return rows


def tidy_rows(rows):
    out = []
    for r in rows:
        r = list(r)
        if r[0] in "sr":
            ln = []
            for l in r[4].split("|"):
                l = tidy_line(l)
                if l and l not in ln:
                    ln.append(l)
            r[4] = "|".join(sorted(ln, key=lambda v: (LINE_ORDER.index(v) if v in LINE_ORDER else 9, len(v) > 4, v)))
        if r[0] == "M" and not big_mart(r[1]):
            continue
        out.append(r)
    return out


# ── 모으기 ────────────────────────────────────────────────────────────────────
def main():
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    old_rows = old.get("rows") or []
    keep = lambda ks: [r for r in old_rows if r[0] in ks]
    src = dict(old.get("srcs") or {})
    rows, lines = [], {tidy_line(k): v for k, v in (old.get("lines") or {}).items() if tidy_line(k)}
    only = {x for x in os.environ.get("POI_ONLY", "").split(",") if x}    # 예: POI_ONLY=H 면 병원만 새로 받고 나머지는 지난 것
    run = lambda k: not only or k in only

    log("역(오픈스트리트맵)")
    try:
        if not run("sr"):
            raise RuntimeError("이번엔 건너뜀")
        st, colours = fetch_stations()
        r = station_rows(st)
        if len(r) < 300:
            raise RuntimeError(f"역이 {len(r)}곳뿐 — 받다 만 것으로 보고 지난 파일을 둔다")
        rows += r
        lines.update({tidy_line(k): v for k, v in colours.items() if tidy_line(k)})
        src["역"] = "오픈스트리트맵"
        log(f"  역 {len(r)}곳 · 환승 {sum(1 for x in r if '|' in x[4])}곳 · 노선 {len(colours)}개")
    except Exception as e:
        log(f"::warning::역을 받지 못해 지난 것을 둡니다: {e}")
        rows += keep("sr")

    log("지하철 출입구(오픈스트리트맵)")
    try:
        if not run("ent"):
            raise RuntimeError("이번엔 건너뜀")
        ent = fetch_entrances()
        if len(ent) < 1000:
            raise RuntimeError(f"{len(ent)}곳뿐")
        ENT.parent.mkdir(parents=True, exist_ok=True)
        ENT.write_text(json.dumps({"v": 1, "src": "© OpenStreetMap 기여자", "at": dt.datetime.now(KST).strftime("%Y-%m-%d"),
                                   "cols": ["경도", "위도"], "pts": ent}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        log(f"  {len(ent)}곳")
    except Exception as e:
        log(f"::warning::출입구를 받지 못해 지난 것을 둡니다: {e}")

    log("노선 경로(오픈스트리트맵)")
    try:
        if not run("ln"):
            raise RuntimeError("이번엔 건너뜀")
        L = fetch_lines()
        if len(L) < 15:
            raise RuntimeError(f"노선 {len(L)}개뿐")
        txt = json.dumps({"v": 1, "src": "© OpenStreetMap 기여자", "at": dt.datetime.now(KST).strftime("%Y-%m-%d"),
                          "note": "노선 이름 → c 색, p 선 목록(경도,위도,경도,위도,…)", "lines": L}, ensure_ascii=False, separators=(",", ":"))
        LINES.parent.mkdir(parents=True, exist_ok=True)
        LINES.write_text(txt + "\n", encoding="utf-8")
        log(f"  노선 {len(L)}개 · 점 {sum(len(x) // 2 for v in L.values() for x in v['p']):,}개 · {len(txt.encode()) // 1024}KB")
    except Exception as e:
        log(f"::warning::노선 경로를 받지 못해 지난 것을 둡니다: {e}")

    log("백화점·대형마트(오픈스트리트맵)")
    try:
        if not run("DM"):
            raise RuntimeError("이번엔 건너뜀")
        r = mart_rows([]) if os.environ.get("POI_SKIP_MART") else fetch_marts()
        if len(r) < 50:
            raise RuntimeError(f"{len(r)}곳뿐")
        rows += r
        src["마트"] = "오픈스트리트맵"
        log(f"  {len(r)}곳")
    except Exception as e:
        log(f"::warning::마트를 받지 못해 지난 것을 둡니다: {e}")
        rows += keep("DM")

    key = get_key()
    log("학교")
    try:
        if not run("emh"):
            raise Skip()
        if not key:
            raise NotRegistered()
        r = school_rows_api(key)
        src["학교"] = "전국초중등학교위치표준데이터(공공데이터포털)"
        log(f"  표준데이터 {len(r)}곳")
    except Skip:
        r = keep("emh")
    except (NotRegistered, Exception) as e:
        if not isinstance(e, NotRegistered):
            log(f"  표준데이터 실패: {type(e).__name__}")
        else:
            log("  표준데이터 활용신청 전 — 오픈스트리트맵 학교로 대신합니다")
        r = []
        if src.get("학교", "").startswith("전국") and keep("emh"):
            r = keep("emh")
        else:
            try:
                r = fetch_osm_schools()
                src["학교"] = "오픈스트리트맵"
            except Exception as e2:
                log(f"::warning::학교를 받지 못했습니다: {e2}")
                r = keep("emh")
        log(f"  {len(r)}곳")
    rows += r

    log("종합병원")
    try:
        if not run("H"):
            raise Skip()
        if not key:
            raise NotRegistered()
        r = hospital_rows_api(key)
        if not r:
            raise RuntimeError("0곳")
        rows += r
        src["병원"] = "건강보험심사평가원 병원정보서비스(상급종합·종합병원)"
        log(f"  {len(r)}곳")
    except Skip:
        rows += keep("H")
    except Exception as e:
        log(f"  병원정보서비스 실패({type(e).__name__}: {str(e)[:80]})")
        if src.get("병원", "").startswith("건강보험") and keep("H"):
            log("  지난번 심평원 병원을 그대로 둡니다")
            rows += keep("H")
        else:
            try:
                r = fetch_osm_hospitals()
                if len(r) < 100:
                    raise RuntimeError(f"{len(r)}곳뿐")
                rows += r
                src["병원"] = "오픈스트리트맵(대학·종합병원·의료원·응급실, 요양·한방·치과 제외)"
                log(f"  오픈스트리트맵 병원 {len(r)}곳 (응급실 {sum(1 for x in r if x[4] == '응급실 있음')}곳)")
            except Exception as e2:
                log(f"::warning::병원을 받지 못해 지난 것을 둡니다: {e2}")
                rows += keep("H")

    rows = tidy_rows(rows)
    rows.sort(key=lambda r: ("srHDMemh".index(r[0]) if r[0] in "srHDMemh" else 9, r[1]))
    used = {l for r in rows if r[0] in "sr" for l in r[4].split("|") if l}
    doc = {"v": 1, "src": "© OpenStreetMap 기여자 · 공공데이터포털", "srcs": src,
           "at": dt.datetime.now(KST).strftime("%Y-%m-%d"),
           "cols": ["종류(s 전철·지하철역, r KTX·SRT·GTX역, e 초, m 중, h 고, H 종합병원, D 백화점, M 대형마트)", "이름", "경도", "위도", "노선·종별"],
           "lines": {k: v for k, v in sorted(lines.items()) if k in used}, "rows": rows}
    if old_rows and json.dumps(old_rows, ensure_ascii=False) == json.dumps(rows, ensure_ascii=False) and old.get("lines") == doc["lines"]:
        log("바뀐 것이 없습니다.")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({k: v for k, v in doc.items() if k != "rows"}, ensure_ascii=False, separators=(",", ":"))[:-1]
    body += ',"rows":[\n' + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]}\n"
    OUT.write_text(body, encoding="utf-8")
    cnt = {}
    for r in rows:
        cnt[r[0]] = cnt.get(r[0], 0) + 1
    log(f"저장: {OUT.relative_to(ROOT)} · {cnt} · 호출 {CALLS}회 · {OUT.stat().st_size // 1024}KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
