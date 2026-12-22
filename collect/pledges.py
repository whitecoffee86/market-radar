"""2026 지방선거 당선인 공약(중앙선거관리위원회) → data/pledges.json

당선인 정보(WinnerInfoInqireService2)로 당선인과 후보자 ID를 받고,
선거공약 정보(ElecPrmsInfoInqireService)로 그 사람의 공약을 받는다. DATA_GO_KR_KEY 하나로 둘 다 쓴다.
  3  시도지사   → 시도 전체
  4  구시군장   → 그 시군구(시장 공약은 그 시의 모든 구에)
  11 교육감     → 시도 전체
공약은 선거 뒤에는 거의 바뀌지 않아서 한 달에 한 번만 다시 받는다.

data/pledges.json
  asof : 받은 시각
  sg   : 선거 ID(20260603)
  w    : [[종류(3/4/11), 시도 코드, 자리 이름, 이름, 정당, [[순서, 분야, 제목, 내용 앞부분, 주제("rail,school")], …]], …]
  g    : {시군구 코드: [w 번호, …]}   구시군장
  s    : {시도 코드: [w 번호, …]}     시도지사·교육감
  miss : 지도 시군구에 못 붙인 자리 이름(확인용)
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import issues  # noqa: E402  (주제 낱말을 같이 쓴다)

KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
BASE = os.environ.get("NEC_BASE", "https://apis.data.go.kr/9760000")
W_URL = BASE + "/WinnerInfoInqireService2/getWinnerInfoInqire"
P_URL = BASE + "/ElecPrmsInfoInqireService/getCnddtElecPrmsInfoInqire"
SG = os.environ.get("PLEDGE_SG", "20260603")
TYPES = ("3", "4", "11")
DATA = os.environ.get("PLEDGE_DATA_DIR", "data")
GEO = os.environ.get("GEO_JSON", "geo.json")
NOW = datetime.now(timezone(timedelta(hours=9)))
CUT = 300

SD = {"서울특별시": "11", "부산광역시": "21", "대구광역시": "22", "인천광역시": "23", "광주광역시": "24", "대전광역시": "25",
      "울산광역시": "26", "세종특별자치시": "29", "경기도": "31", "강원특별자치도": "32", "강원도": "32", "충청북도": "33",
      "충청남도": "34", "전북특별자치도": "35", "전라북도": "35", "전라남도": "36", "경상북도": "37", "경상남도": "38",
      "제주특별자치도": "39"}
# 지도(2018 시군구)에 없는 새 자치구 → 그 땅이 들어 있는 시군구
ALIAS = {("23", "제물포구"): ["23010", "23020"], ("23", "영종구"): ["23010"], ("23", "검단구"): ["23080"]}


def log(*a):
    print(*a, flush=True)


def get(url, **q):
    q = {"serviceKey": urllib.parse.unquote(KEY), "resultType": "json", **q}
    u = url + "?" + urllib.parse.urlencode(q)
    err = ""
    for w in (0, 3, 10):
        time.sleep(w)
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "market-radar"}), timeout=30).read()
            j = json.loads(b.decode("utf-8", "replace"))
            body = j["response"].get("body") or {}
            items = (body.get("items") or {}).get("item") or []
            return (items if isinstance(items, list) else [items]), int(body.get("totalCount") or 0)
        except Exception as e:
            err = type(e).__name__
    log("  받기 실패:", url.rsplit("/", 1)[-1], q.get("sgTypecode"), q.get("cnddtId", ""), err)
    return None, 0


def winners(tc):
    out, page = [], 1
    while True:
        items, total = get(W_URL, sgId=SG, sgTypecode=tc, numOfRows="100", pageNo=str(page))
        if items is None:
            return None
        out += items
        if len(out) >= total or not items:
            return out
        page += 1


HEADS = re.compile(r"[□■]\s*(?:목\s*표|주요\s*내용|이행\s*방법|이행\s*기간|추진\s*배경|현\s*황|재원\s*조달\s*방안[^:：]*)\s*[:：]?\s*")
CORE = ("rail", "road", "school", "medical")


def clean(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = HEADS.sub("", s)
    s = re.sub(r"\s*[□■○◦●▶]\s*", " · ", s)
    s = re.sub(r"\s+", " ", s).strip(" ·")
    return s[:CUT] + ("…" if len(s) > CUT else "")


def pledges_of(tc, huboid):
    items, _ = get(P_URL, sgId=SG, sgTypecode=tc, cnddtId=huboid, numOfRows="10", pageNo="1")
    if items is None:
        return None
    if not items:
        return []
    it = items[0]
    out = []
    for i in range(1, 31):
        t = clean(it.get(f"prmsTitle{i}"))
        if not t:
            continue
        cont = clean(it.get(f"prmmCont{i}") or it.get(f"prmsCont{i}"))
        th = [k for k, r in issues.THEMER if r.search(t)]           # 주제는 제목으로, 제목에 없으면 내용에서 교통·학교·병원만
        if not th:
            th = [k for k, r in issues.THEMER if k in CORE and r.search(cont[:160])]
        out.append([int(it.get(f"prmsOrd{i}") or i), clean(it.get(f"prmsRealmName{i}")), t, cont, ",".join(th)])
    return out


def main():
    if not KEY and "NEC_BASE" not in os.environ:
        log("DATA_GO_KR_KEY 가 없어 건너뜁니다.")
        return
    recs = [r for r in json.load(open(GEO, encoding="utf-8")) if r["t"] == "sgg"]

    def geos(sd, place):
        if (sd, place) in ALIAS:
            return ALIAS[(sd, place)]
        mine = [r for r in recs if r["c"][:2] == sd]
        hit = [r["c"] for r in mine if r["n"] == place] or [r["c"] for r in mine if r["n"].startswith(place + " ")]
        if hit:
            return hit
        other = [r["c"] for r in recs if r["n"] == place]          # 대구로 옮긴 군위군 같은 곳
        return other if len(other) == 1 else []

    W, G, S, miss, fails, later = [], {}, {}, [], 0, []
    for tc in TYPES:
        ws = winners(tc)
        if ws is None:
            log(f"종류 {tc}: 당선인 목록을 못 받아 멈춥니다(지난 파일 유지).")
            sys.exit(1)
        log(f"종류 {tc}: 당선인 {len(ws)}명")
        for w in ws:
            sd = SD.get(w.get("sdName", ""), "")
            place = w.get("sggName") or w.get("sdName") or ""
            ps = pledges_of(tc, w.get("huboid"))
            time.sleep(0.15)
            if ps is None:
                later.append((tc, w))
                continue
            i = len(W)
            W.append([int(tc), sd, place, w.get("name", ""), w.get("jdName", ""), ps])
            if tc == "4":
                cs = geos(sd, place)
                if not cs:
                    miss.append(f"{w.get('sdName')} {place}")
                for c in cs:
                    G.setdefault(c, []).append(i)
            elif sd:
                S.setdefault(sd, []).append(i)
    for tc, w in later:                                             # 끊긴 사람은 30초 쉬고 한 번 더
        time.sleep(30)
        ps = pledges_of(tc, w.get("huboid"))
        if ps is None:
            fails += 1
            ps = []
        sd = SD.get(w.get("sdName", ""), "")
        place = w.get("sggName") or w.get("sdName") or ""
        i = len(W)
        W.append([int(tc), sd, place, w.get("name", ""), w.get("jdName", ""), ps])
        if tc == "4":
            for c in geos(sd, place):
                G.setdefault(c, []).append(i)
        elif sd:
            S.setdefault(sd, []).append(i)
    if fails > len(W) // 5:
        log(f"공약 받기 실패가 {fails}건이라 저장하지 않습니다.")
        sys.exit(1)
    out = {"asof": NOW.strftime("%Y-%m-%dT%H:%M"), "sg": SG, "w": W, "g": G, "s": S, "miss": miss}
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "pledges.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    n = sum(len(x[5]) for x in W)
    log(f"당선인 {len(W)}명 · 공약 {n}건 · 시군구 {len(G)}곳에 붙임 · 실패 {fails} · 못 붙인 곳 {miss}")
    for x in W[:2]:
        log("  보기:", x[2], x[3], x[4], [p[1:3] + [p[3][:60], p[4]] for p in x[5][:3]])


if __name__ == "__main__":
    main()
