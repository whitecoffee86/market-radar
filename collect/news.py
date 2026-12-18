"""부동산 뉴스 제목 모으기(구글 뉴스 검색 RSS) → data/news.json

키가 필요 없다. 기사 본문은 가져오지 않고 제목·언론사·시각·원문 링크만 쓴다.
환경변수(시험용): NEWS_RSS_URL(검색 주소 앞부분), NEWS_DATA_DIR, GEO_JSON, NEWS_NOW(ISO 시각)

data/news.json
  items : [{t 제목, s 언론사, u 링크, d 시각(ISO, KST), c [주제], g [지도 코드], n 같은 소식 기사 수(2 이상일 때)}]  최근 10일, 최신순

주제는 제목 낱말로 붙이고(낱말이 없을 때만 검색어 주제), 주제가 하나도 없는 기사(지역 검색에 섞여 든 행사·스포츠 등)는 뺀다.
제목이 거의 같은 기사(글자 두 개씩 묶은 겹침 45% 이상, 또는 30% 이상이면서 짧은 제목의 60% 이상, 3일 안)는 처음 나온 기사 하나로 모으고 n 에 수를 적는다.
"""
import email.utils
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

BASE = os.environ.get("NEWS_RSS_URL", "https://news.google.com/rss/search")
DATA = os.environ.get("NEWS_DATA_DIR", "data")
GEO = os.environ.get("GEO_JSON", "geo.json")
KST = timezone(timedelta(hours=9))
NOW = datetime.fromisoformat(os.environ["NEWS_NOW"]) if os.environ.get("NEWS_NOW") else datetime.now(KST)
KEEP_DAYS = 10
UA = {"User-Agent": "Mozilla/5.0 (compatible; market-radar/1.0; +https://whitecoffee86.github.io/market-radar/)"}

TOPICS = [
    ("policy", "부동산 대책 OR 주택공급 OR 국토교통부 주택 OR 규제지역 OR 토지거래허가"),
    ("sale", "아파트 분양 OR 청약 경쟁률 OR 1순위 청약 OR 무순위 청약"),
    ("unsold", "미분양 아파트 OR 준공 후 미분양 OR 악성 미분양"),
    ("loan", "주택담보대출 OR 주담대 금리 OR DSR OR 대출 규제 OR 집단대출"),
    ("tax", "양도세 OR 종부세 OR 취득세 OR 재산세 부동산"),
    ("market", "아파트값 OR 집값 OR 아파트 매매가 OR 아파트 거래량 OR 전셋값"),
    ("brand", "자이 OR 래미안 OR 힐스테이트 OR 푸르지오 OR 아이파크 OR 롯데캐슬 OR 더샵 OR e편한세상 OR 디에이치 OR 드파인 분양"),
]
# 제목 낱말로 붙이는 주제(검색어로 붙은 주제에 더한다)
KW = {
    "policy": r"규제|토허|토지거래허가|대책|국토부|국토교통부|조정대상|투기과열|재건축|재개발|정비사업|주택공급|공급 확대|공공주택|공공분양|신도시|3기|임대차|법 개정|개정안|시행령|특례|부동산 정책",
    "sale": r"특공|특별공급|분양|청약|견본주택|모델하우스|1순위|경쟁률|무순위|줍줍|입주자 ?모집|선착순|당첨",
    "unsold": r"미분양|미계약|할인 ?분양|준공 ?후",
    "loan": r"대출|주담대|DSR|LTV|금리|스트레스|디딤돌|보금자리|가계부채",
    "tax": r"세금|종부세|종합부동산세|양도세|양도소득세|취득세|보유세|재산세|공시가|세제|과세|증여세",
    "market": r"매매|국평|집값|아파트값|아파트 ?가격|매맷값|전셋값|전세가|전세|월세|거래량|실거래|신고가|매물|부동산 ?시장|등기|경매|낙찰|상승률|하락률|시세",
    "brand": r"(?<!디)자이(?![너언로브])|래미안|힐스테이트|푸르지오|아이파크|롯데캐슬|더샵|e편한세상|디에이치|드파인|아크로|써밋|르엘|오티에르|GS건설|삼성물산|"
             r"현대건설|대우건설|포스코이앤씨|DL이앤씨|롯데건설|HDC현대산업개발|SK에코플랜트|현대엔지니어링|건설사|건설업|수주|시공사",
}
KWR = {k: re.compile(v) for k, v in KW.items()}
HOUSING = re.compile(r"아파트|주택|부동산|입주|가구 공급")   # 다른 주제가 없을 때 '집값·거래'로
SAME = 0.45

SIDO = [("11", "서울"), ("21", "부산"), ("22", "대구"), ("23", "인천"), ("24", "광주광역시"), ("25", "대전"), ("26", "울산"), ("29", "세종"),
        ("31", "경기"), ("32", "강원"), ("33", "충북"), ("34", "충남"), ("35", "전북"), ("36", "전남"), ("37", "경북"), ("38", "경남"), ("39", "제주")]
SIDO_WORDS = {"11": ["서울"], "21": ["부산"], "22": ["대구"], "23": ["인천"], "24": ["광주광역시", "광주시 광산", "광주 광산", "광주 북구", "광주 서구", "광주 남구", "광주 동구"],
              "25": ["대전"], "26": ["울산"], "29": ["세종"], "31": ["경기"], "32": ["강원"], "33": ["충북", "충청북도"], "34": ["충남", "충청남도"],
              "35": ["전북", "전라북도"], "36": ["전남", "전라남도"], "37": ["경북", "경상북도"], "38": ["경남", "경상남도"], "39": ["제주"]}
AMBIG = {"중구", "동구", "서구", "남구", "북구", "광주", "광주시", "고성", "고성군", "강서구"}   # 여러 곳에 있는 이름은 시도와 같이 나올 때만
# 지명이면서 흔한 낱말(전주 대비, 고양이, 강화, 예산, 진도, 화성 탐사 …)은 시도 이름이 함께 있을 때만 붙인다
RISKY = {"구리", "안성", "상주", "경주", "양주", "화성", "전주", "구미", "진주", "양산", "오산", "고양", "동해", "남해", "영주", "영양", "보은", "영동",
         "음성", "예산", "완주", "장수", "강진", "영광", "장성", "진도", "고령", "하동", "거창", "기장", "달성", "강화", "광명", "성주", "부안", "광산"}


def log(*a):
    print(*a, flush=True)


def fetch(q):
    u = BASE + "?" + urllib.parse.urlencode({"q": q + " when:7d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    for w in (0, 3, 10):
        time.sleep(w)
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read()
        except Exception as e:
            err = type(e).__name__
    log("  받기 실패:", q[:30], err)
    return None


def parse(xml):
    out = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src_el = it.find("source")
        src = (src_el.text or "").strip() if src_el is not None else ""
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3].strip()
        elif " - " in title and not src:
            title, src = title.rsplit(" - ", 1)
        try:
            d = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(KST)
        except Exception:
            continue
        link = (it.findtext("link") or "").strip()
        if title and link.startswith("http"):
            out.append({"t": title, "s": src, "u": link, "d": d})
    return out


def key_of(t):
    return re.sub(r"[\W_]+", "", re.sub(r"\[[^\]]*\]|\([^)]*\)", "", t)).lower()[:40]


def region_rules():
    recs = json.load(open(GEO, encoding="utf-8"))
    names = {}
    for r in recs:
        if r["t"] != "sgg":
            continue
        parts = r["n"].split(" ")
        cands = {r["n"]}
        if len(parts) == 2:                       # 수원시 영통구 → 영통구, 수원 영통
            cands.add(parts[1])
            cands.add(parts[0][:-1] + " " + parts[1][:-1])
        else:
            n = parts[0]
            if len(n) >= 3:
                cands.add(n[:-1])                 # 과천시 → 과천 (두 글자 이상 남을 때만)
        for c in cands:
            names.setdefault(c, set()).add(r["c"])
    rules = []
    for word, codes in names.items():
        if len(word) < 2:
            continue
        # 앞 글자가 한글이면 다른 낱말의 일부(도안동의 '안동', 대구의 '구')라 붙이지 않는다
        rules.append((word, sorted(codes), word in AMBIG or word in RISKY or len(codes) > 1, re.compile("(?<![가-힣])" + re.escape(word))))
    rules.sort(key=lambda x: -len(x[0]))          # 긴 이름부터
    return rules


def tag(title, rules, hint=None):
    sidos = {s for s, ws in SIDO_WORDS.items() if any(w in title for w in ws)}
    if hint:
        sidos.add(hint)
    g = set(sidos)
    for word, codes, amb, rx in rules:
        if word not in title or not rx.search(title):
            continue
        hit = [c for c in codes if not amb or c[:2] in sidos]
        if len(hit) == 1 or (hit and not amb):
            g.update(hit)
            g.update(c[:2] for c in hit)
    return sorted(g)


def topics(t, cats):
    """제목 낱말로 주제를 정하고, 제목에 주제 낱말이 없을 때만 검색어 주제를 쓴다(본문에만 걸린 기사가 엉뚱한 칩에 들어가지 않게)."""
    c = {k for k, r in KWR.items() if r.search(t)} or set(cats)
    if not c and HOUSING.search(t):
        c = {"market"}
    return c


def bigrams(t):
    t = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)", "", t)
    t = re.sub(r"[^0-9A-Za-z가-힣]", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def same(a, b):
    j = len(a & b) / max(1, len(a | b))            # 겹침 / 합침
    o = len(a & b) / max(1, min(len(a), len(b)))   # 짧은 제목이 긴 제목에 거의 들어 있으면
    return j >= SAME or (j >= 0.3 and o >= 0.6)


def merge_same(items):
    """제목이 거의 같은 기사를 처음 나온 기사 하나로 모은다(주제·지역은 합친다)."""
    groups = []
    for x in sorted(items, key=lambda x: x["d"]):
        b = bigrams(x["t"])
        for g in groups:
            if (x["d"] - g["last"]).days <= 3 and any(same(b, o) for o in g["bs"]):
                g["bs"].append(b)
                g["last"] = x["d"]
                g["x"]["c"] |= x["c"]
                g["x"]["g"] |= x["g"]
                g["x"]["n"] += 1
                break
        else:
            x["n"] = 1
            groups.append({"x": x, "bs": [b], "last": x["d"]})
    return [g["x"] for g in groups]


def main():
    rules = region_rules()
    pool = {}
    calls = fails = 0

    def add(items, cat=None, sido=None):
        for x in items:
            if (NOW - x["d"]).days > KEEP_DAYS:
                continue
            k = key_of(x["t"])
            cur = pool.get(k)
            if not cur:
                cur = pool[k] = {"t": x["t"], "s": x["s"], "u": x["u"], "d": x["d"], "c": set(), "g": set(), "hint": set()}
            elif x["d"] < cur["d"]:
                cur["d"] = x["d"]                 # 같은 기사는 처음 나온 시각
            if cat:
                cur["c"].add(cat)
            if sido:
                cur["hint"].add(sido)

    for cat, q in TOPICS:
        b = fetch(q)
        calls += 1
        if b is None:
            fails += 1
            continue
        items = parse(b)
        add(items, cat=cat)
        log(cat, len(items), "건")
        time.sleep(1)
    for code, name in SIDO:
        b = fetch(name + " 아파트 OR " + name + " 분양 OR " + name + " 부동산")
        calls += 1
        if b is None:
            fails += 1
            continue
        add(parse(b), sido=code)
        time.sleep(1)
    if fails == calls:
        sys.exit("::error::뉴스를 하나도 받지 못했습니다.")
    keep, dropped = [], 0
    for x in pool.values():
        g = set(tag(x["t"], rules))
        if not g and len(x["hint"]) == 1:          # 시도별 검색에서만 나왔고 제목에 지역이 없으면 그 시도로
            g = set(x["hint"])
        c = topics(x["t"], x["c"])
        if not c:                                  # 부동산과 상관없는 기사
            dropped += 1
            continue
        keep.append(dict(x, c=c, g=g))
    merged = merge_same(keep)
    merged.sort(key=lambda x: x["d"], reverse=True)
    out = []
    for x in merged[:600]:
        o = {"t": x["t"], "s": x["s"], "u": x["u"], "d": x["d"].isoformat(timespec="minutes"), "c": sorted(x["c"]), "g": sorted(x["g"])}
        if x["n"] > 1:
            o["n"] = x["n"]
        out.append(o)
    log("부동산과 상관없는 기사", dropped, "건 뺌 · 같은 소식", len(keep) - len(merged), "건 묶음")
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "news.json"), "w", encoding="utf-8") as f:
        json.dump({"asof": NOW.isoformat(timespec="minutes"), "items": out}, f, ensure_ascii=False, separators=(",", ":"))
    log("저장: 기사", len(out), "건 · 지역이 붙은 기사", sum(1 for x in out if x["g"]), "건 · 검색", calls, "번(실패", fails, ")")


if __name__ == "__main__":
    main()
