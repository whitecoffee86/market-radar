"""동네 숙원·이슈 모으기(구글 뉴스 검색 RSS) → data/issues.json

키가 필요 없다. 기사 본문은 가져오지 않고 제목·언론사·날짜·원문 링크만 쓴다.
시군구마다 두 번 검색한다.
  바람: 숙원사업·유치·촉구·연장·신설·착공 … (이 동네가 바라는 것)
  걱정: 반대·갈등·반발·백지화·지연·기피시설 … (이 동네가 걱정하는 것)
제목에 그 시군구 이름이 들어 있고, 아래 주제 낱말이 하나라도 있는 기사만 남긴다.

매일 시군구의 1/7씩 돈다(일주일에 한 바퀴). ISSUES_ALL=1 이면 전부, ISSUES_ONLY=31193,11230 이면 그 곳만.
ISSUES_DRY=1 이면 저장하지 않고 찾은 것만 찍는다(시험용).

data/issues.json
  asof : 마지막으로 돈 시각
  done : {시군구 코드: 마지막으로 검색한 날(YYYYMMDD)}
  g    : {시군구 코드: [[제목, 언론사, 링크, 날짜 YYYYMMDD, 주제("rail,school"), 갈래(w 바람 / x 걱정 / i 그 밖)], …]}  최근 2년, 최신순, 곳마다 40건까지
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import news  # noqa: E402  (받기·RSS 읽기·제목 열쇠·시도 낱말을 같이 쓴다)

DATA = os.environ.get("ISSUES_DATA_DIR", news.DATA)
NOW = news.NOW
KEEP_DAYS = 730
PER_GEO = 40

THEMES = [   # (열쇠, 제목 낱말) — 앞에 있을수록 먼저 붙는다. 한 기사에 여러 주제가 붙을 수 있다.
    ("rail", r"GTX|지하철|도시철도|경전철|트램|철도|전철|신설역|역 ?신설|역 ?유치|역사 ?유치|복선|KTX|SRT|신분당|[0-9]호선|[가-힣]{1,6}(?<!노)선 ?(연장|신설|유치|개통|착공|전철화)"),
    ("road", r"도로|고속도로|나들목|IC\b|교차로|BRT|버스|교통 ?체증|교통난|정체|우회도로|광역교통|교량|대교|터널|지하차도"),
    ("school", r"학교|초등|중학|고등학|과밀|학군|교육청|특목고|자사고|유치원|분교|통학"),
    ("medical", r"병원|의료원|응급의료|응급실|대학병원|종합병원|공공의료|의료시설|의료 ?인프라|보건소"),
    ("park", r"공원|도서관|체육관|수영장|문화센터|복합문화|아트센터|공연장|생태(?!계)|하천|둘레길|녹지|체육시설|파크골프"),
    ("job", r"산업단지|산단|기업 ?유치|일자리|캠퍼스|클러스터|테크노밸리|반도체|연구단지|R&D|첨단|공장|본사 ?이전|공공기관 ?이전"),
    ("dev", r"재개발|재건축|정비사업|신도시|택지|도시개발|역세권 ?개발|원도심|구도심|뉴타운|리모델링|복합개발|도시재생|개발사업|그린벨트"),
    ("nimby", r"소각장|소각시설|쓰레기|매립|자원회수|송전탑|송전선로|변전소|데이터센터|물류센터|하수처리|군부대|사격장|화장장|장례|폐기물|악취|소음 ?피해|비행장|공항 ?소음|LNG|발전소"),
    ("life", r"주차|침수|노후 ?(주택|아파트|시설|도심)|상권|공실|치안|횡단보도|보행로|통학로"),
]
THEMER = [(k, re.compile(v)) for k, v in THEMES]
WANT = re.compile(r"숙원|유치|촉구|건의|청원|신설|개통|착공|확정|예타|예비타당성|선정|추진|조기|연장|확충|건립|조성|반영|첫 ?삽|기공|전철화|복선화|추가 ?검토")
WORRY = re.compile(r"반대|갈등|반발|철회|백지화|무산|지연|표류|우려|불만|민원|피해|논란|중단|좌초|취소|소송|집회|시위|규탄")
NOISE = re.compile(r"후원|기부|봉사|나눔|성금|김장|축제 ?개막|공연 ?안내|부고|인사\b|동정|날씨|경기 ?결과|[0-9]+-[0-9]+ ?(승|패)|노인 ?일자리|공공 ?일자리|일자리 ?모집|채용|참여자 ?모집")
SOLVED = re.compile(r"해소|해결|풀었다|풀려|일단락|합의|타결")

Q_WANT = "(숙원사업 OR 유치 OR 촉구 OR 연장 OR 신설 OR 착공 OR 건립)"
Q_WORRY = "(반대 OR 갈등 OR 반발 OR 백지화 OR 지연 OR 기피시설 OR 주민 민원)"
SIDO_SHORT = dict(news.SIDO)
SIDO_SHORT["24"] = "광주"


def names_of(rec):
    """검색에 쓸 이름과, 제목에서 그 곳으로 볼 낱말들."""
    n = rec["n"]
    parts = n.split(" ")
    sd = SIDO_SHORT.get(rec["c"][:2], "")
    if len(parts) == 2:                                    # 수원시 영통구 → '수원 영통구', 제목엔 영통구·영통
        city, gu = parts
        return f"{city[:-1]} {gu}", [gu, city[:-1] + " " + gu[:-1], n]
    nm = parts[0]
    if nm in news.AMBIG or nm[:-1] in news.RISKY or len(nm) <= 2:   # 중구·화성시·양주시 … 시도와 같이
        q = f"{sd} {nm}"
        words = [nm] if len(nm) >= 3 and nm not in news.AMBIG else [f"{sd} {nm}", f"{sd}{nm}"]
        if nm[:-1] in news.RISKY:
            words = [nm, f"{sd} {nm[:-1]}"]
        return q, words
    return nm, [nm, nm[:-1]] if len(nm) >= 3 else [nm]


def classify(t):
    th = [k for k, r in THEMER if r.search(t)]
    if not th or NOISE.search(t):
        return None
    kind = "x" if WORRY.search(t) and not SOLVED.search(t) else "w" if WANT.search(t) else "i"
    return th, kind


def fetch(q):
    u = news.BASE + "?" + urllib.parse.urlencode({"q": q, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    for w in (0, 3, 10):
        time.sleep(w)
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=news.UA), timeout=30).read()
        except Exception as e:
            err = type(e).__name__
    news.log("  받기 실패:", q[:40], err)
    return None


def collect_geo(rec):
    q, words = names_of(rec)
    alt = "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))
    rx = re.compile("(?<![가-힣])(?:" + alt + ")")
    away = re.compile("(?:" + alt + ")(?:역)?(?:까지|행\\b|으로 가는|로 가는| 가는| 오가는| 출퇴근| 직결| 연결)")   # 'OO에서 강남까지'는 그 동네 일이 아니다
    out, calls, fails = {}, 0, 0
    for qq in (q + " " + Q_WANT, q + " " + Q_WORRY):
        calls += 1
        xml = fetch(qq)
        if xml is None:
            fails += 1
            continue
        for it in news.parse(xml):
            t = it["t"]
            if not rx.search(t) or away.search(t):
                continue
            c = classify(t)
            if not c:
                continue
            if (NOW - it["d"]).days > KEEP_DAYS:
                continue
            k = news.key_of(t)
            if k not in out:
                out[k] = [t, it["s"], it["u"], it["d"].strftime("%Y%m%d"), ",".join(c[0]), c[1]]
        time.sleep(0.6)
    return list(out.values()), calls, fails


def main():
    recs = [r for r in json.load(open(news.GEO, encoding="utf-8")) if r["t"] == "sgg"]
    recs.sort(key=lambda r: r["c"])
    only = [x for x in os.environ.get("ISSUES_ONLY", "").split(",") if x]
    if only:
        todo = [r for r in recs if r["c"] in only]
    elif os.environ.get("ISSUES_ALL") == "1":
        todo = recs
    else:
        todo = [r for i, r in enumerate(recs) if i % 7 == NOW.weekday()]
    dry = os.environ.get("ISSUES_DRY") == "1"
    path = os.path.join(DATA, "issues.json")
    try:
        old = json.load(open(path, encoding="utf-8"))
    except Exception:
        old = {"g": {}, "done": {}}
    G, done = old.get("g", {}), old.get("done", {})
    cut = (NOW - timedelta(days=KEEP_DAYS)).strftime("%Y%m%d")
    calls = fails = found = 0
    t0 = time.time()
    for r in todo:
        if time.time() - t0 > float(os.environ.get("ISSUES_BUDGET", "600")):
            news.log("시간이 다 돼 여기까지:", r["c"])
            break
        rows, c, f = collect_geo(r)
        calls += c
        fails += f
        if f == c:
            continue                                   # 둘 다 못 받았으면 지난 것을 그대로 둔다
        found += len(rows)
        if dry:
            news.log(f"== {r['c']} {r['n']} ({names_of(r)[0]}) {len(rows)}건")
            for x in sorted(rows, key=lambda x: x[3], reverse=True)[:12]:
                news.log("  ", x[3], {"w": "바람", "x": "걱정", "i": "그밖"}[x[5]], x[4], "|", x[0][:60], "-", x[1])
            continue
        keep = {news.key_of(x[0]): x for x in G.get(r["c"], []) if x[3] >= cut}
        for x in rows:
            keep[news.key_of(x[0])] = x
        L = sorted(keep.values(), key=lambda x: x[3], reverse=True)
        L.sort(key=lambda x: (x[5] == "i",))            # 바람·걱정을 앞에(같은 갈래 안에선 최신순)
        G[r["c"]] = sorted(L[:PER_GEO], key=lambda x: x[3], reverse=True)
        done[r["c"]] = NOW.strftime("%Y%m%d")
    news.log("이번에", len(todo), "곳 · 검색", calls, "번(실패", fails, ") · 기사", found, "건")
    if dry:
        return
    os.makedirs(DATA, exist_ok=True)
    json.dump({"asof": NOW.isoformat(timespec="minutes"), "done": done, "g": G}, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    news.log("저장:", len(G), "곳")


if __name__ == "__main__":
    main()
