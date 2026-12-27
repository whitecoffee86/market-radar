"""부동산 뉴스 제목 모으기(구글 뉴스 검색 RSS) → data/news.json

키가 필요 없다. 기사 본문은 가져오지 않고 제목·언론사·시각·원문 링크만 쓴다.
환경변수(시험용): NEWS_RSS_URL(검색 주소 앞부분), NEWS_DATA_DIR, GEO_JSON, NEWS_NOW(ISO 시각)

data/news.json
  items : [{t 제목, s 언론사, u 링크, d 시각(ISO, KST), c [주제], g [지도 코드], n 같은 소식 기사 수(2 이상일 때),
            w 중요도 점수, y 중요한 까닭(짧은 말), k 1 = 더 높은 점수의 같은 사안 기사가 따로 있음, r 그 사안의 다른 기사 수}]  최근 10일, 최신순

중요도(w): 제목에 '시장을 움직이는 일'의 낱말이 있는지(정책·규제가 바뀜, 금리·대출 규제, 세제, 통계 발표, 청약 결과, 건설업 위험),
여러 언론이 같이 다뤘는지(n), 언론사 성격을 더하고, 홍보·행사·해외·정치·칼럼·분양 광고성 낱말은 깎는다. STAR(30점) 이상을 화면에서 ⭐ 로 올린다.
점수가 아주 낮은 기사(DROP 미만: 행사·수상·해외 부동산 등)는 아예 뺀다. 본문은 읽지 않으므로 제목만으로 가린다.

주제는 제목 낱말로 붙이고(낱말이 없을 때만 검색어 주제), 주제가 하나도 없는 기사(지역 검색에 섞여 든 행사·스포츠 등)는 뺀다.
제목이 거의 같은 기사(글자 두 개씩 묶은 겹침 45% 이상, 또는 30% 이상이면서 짧은 제목의 60% 이상, 3일 안)는 처음 나온 기사 하나로 모으고 n 에 수를 적는다.
"""
import email.utils
import json
import math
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


# ── 중요도 ─────────────────────────────────────────────────────────────────────
STAR, DROP = 30, -15
# (점수, 까닭, 낱말) — 묶음마다 가장 높은 하나만 더한다(낱말을 많이 넣은 제목이 유리하지 않게)
SIG = {
    "pol": [
        (30, "규제 지역", r"토지거래허가|토허(제|구역)?|조정대상지역|투기과열|규제지역|분양가 ?상한제"),
        (30, "정부 대책", r"(부동산|주택|공급|전세|가계부채|미분양) ?(종합)?대책|대책 ?발표|공급 ?방안|후속 ?조치|매입확약|매입 ?임대 ?확대"),
        (24, "제도 변경", r"시행령|입법예고|개정안|법 ?개정|국회 ?통과|본회의 ?통과|(내년|새해|\d+월 ?\d*일?)부터 ?(시행|적용|의무|바뀐|달라)"
                         r"|시행 ?(예정|된다|한다)|제도 ?개편|청약 ?제도|특례법|특별법|일몰|(\d+개월|\d+년) ?(더 ?)?연장|재지정"),
        (18, "공급 계획", r"신도시|공공택지|공공주택|공공분양|도심 ?복합|정비구역|정비사업|재건축|재개발|리모델링|착공|인허가|사업시행|관리처분"),
        (12, "정부 기관", r"국토부|국토교통부|금융위|금감원|기재부|재경부|재정경제부|HUG|주택도시보증|LH(?![A-Za-z])"),
    ],
    "loan": [
        (30, "금리 결정", r"기준금리|금통위|금리 ?(인하|인상|동결)|빅컷|베이비컷"),
        (28, "대출 규제", r"스트레스 ?DSR|DSR|LTV|대출 ?(규제|한도|총량|중단|제한|문턱)|가계대출|가계부채|주담대 ?(금리|한도|규제|중단)"),
        (16, "정책 대출", r"디딤돌|보금자리|신생아 ?특례|특례 ?대출|버팀목|중도금 ?대출|집단대출|전세대출"),
        (10, "대출", r"주담대|주택담보대출|대출"),
    ],
    "tax": [
        (26, "세제 변경", r"세제 ?개편|세법|양도세 ?(중과|완화|감면|비과세)|종부세|종합부동산세|취득세 ?(중과|감면|비과세|완화)|보유세|공시가격|공시지가"
                         r"|다주택자 ?(중과|규제|완화)"),
        (10, "세금", r"양도세|양도소득세|취득세|재산세|증여세|세금"),
    ],
    "stat": [
        (24, "미분양 통계", r"미분양 ?(주택|아파트)?[^,]{0,12}(\d[\d,.]*만? ?(가구|세대|호)|증가|감소|급증|최대|최고|쌓)|준공 ?후 ?미분양|악성 ?미분양"),
        (22, "주간 시세", r"(아파트값|집값|매매가|전셋값|전세가)[^,]{0,14}(\d+주 ?(연속|째)|상승폭|하락폭|낙폭|상승 ?전환|하락 ?전환|보합 ?전환)"
                         r"|\d+주 ?(연속|째) ?(상승|하락|내림|오름)"),
        (22, "거래·수급", r"거래량[^,]{0,10}(급감|급증|감소|증가|반토막|최저|최대)|매매 ?\d+(\.\d+)?% ?[↓↑]|매수 ?심리|수급 ?(지수|균형)|매매수급"
                         r"|거래 ?\d+(\.\d+)? ?[%％] ?(급감|뚝|감소|급증)"),
        (20, "분양 지표", r"분양전망|분양 ?물량|입주 ?물량|입주전망|초기 ?분양률|인허가 ?실적|착공 ?실적|분양가[^,]{0,10}(최고|역대|돌파|3\.3㎡|평당)"
                         r"|평당 ?\d|3\.3㎡당"),
        (14, "전망", r"내년 ?(집값|전망|주택|부동산)|\d{4}년 ?(전망|주택시장)|주산연|주택산업연구원|건산연|건설산업연구원|전망 ?지수|전망"),
    ],
    "sale": [
        (24, "청약 결과", r"1순위 ?(마감|미달)|청약 ?(미달|한파|흥행|참패|참사|마감)|순위 ?내 ?마감|경쟁률 ?\d|\d+(\.\d+)? ?대 ?1|완판|계약률|미계약"),
        (14, "분양 일정", r"(이번 ?주|다음 ?주|내달|내년 ?\d+월|\d+월) ?(분양|청약)|분양 ?(돌입|개시|시작|예정)|청약 ?(접수|시작|개시)|입주자 ?모집|무순위|줍줍"
                         r"|전국 ?\d[\d,]*가구 ?(청약|분양)"),
        (6, "분양", r"분양|청약"),
    ],
    "biz": [
        (22, "건설업 위험", r"법정관리|워크아웃|(?<![가-힣])부도(?![가-힣])|부도 ?(처리|위기|설)|부실 ?(PF|사업장|시공)|PF ?(위기|부실|경색|대출)|유동성 ?위기"
                           r"|영업정지|구조조정"),
        (12, "건설사 실적", r"(영업이익|실적|수주|매출)[^,]{0,10}(\d|급감|급증|흑자|적자)|시공능력|수주 ?잔고"),
    ],
}
SIG = {g: [(p, l, re.compile(r)) for p, l, r in v] for g, v in SIG.items()}
HOUSE_W = re.compile(r"아파트|주택|부동산|집값|전세|월세|분양|청약|재건축|재개발|정비사업|토지거래|토허|주담대|담보대출|DSR|LTV|종부세|양도세|취득세|임대|입주"
                     r"|미분양|건설|공공택지|신도시|가계대출|가계부채|기준금리|매매|국평|\d+가구")
OWN = re.compile(r"GS건설|(?<![가-힣])자이(?![너언로브])|자이에스앤디|자이S&D")     # 우리 회사·브랜드
MAJOR = re.compile(r"^(연합뉴스|연합뉴스TV|한국경제|매일경제|조선일보|조선비즈|중앙일보|동아일보|한겨레|경향신문|서울경제|머니투데이|이데일리|뉴스1|뉴시스|헤럴드경제"
                   r"|아시아경제|파이낸셜뉴스|한국일보|국민일보|서울신문|세계일보|문화일보|디지털타임스|이투데이|뉴스핌|대한경제|국토일보|땅집고|비즈워치|연합인포맥스"
                   r"|머니S|데일리안|아주경제|노컷뉴스|YTN|MBN|JTBC.*|KBS.*|SBS.*|MBC.*|채널A|TV조선)$")
LOW_SRC = re.compile(r"브런치|프리미엄콘텐츠|블로그|티스토리|유튜브|YouTube|홈두부|리얼캐스트|Dosya|씬짜오|톱뉴스|https?://|www\.|카페|포스트")
NOISE = [(p, l, re.compile(r)) for p, l, r in [
    (-40, "해외", r"(美|미국|중국|일본|베트남|호주|캐나다|영국|유럽|홍콩|두바이)[^,…]{0,12}(부동산|주택|집값|모기지|주담대|대출자)"
                  r"|(부동산|주택|집값)[^,…]{0,12}(美|미국)(?![가-힣])|해외 ?부동산|글로벌 ?부동산|모기지"),
    (-40, "정치", r"탄핵|총선|대선(?![가-힣])|여야|민주당|국민의힘|규탄|집회|특검|청문회"),
    (-30, "행사·홍보", r"수상|표창|우수상|장려상|감사패|(?<![가-힣])기부|전달식|(성금|물품|김장|장학금|후원금)[^,]{0,6}(전달|나눔)|봉사|업무 ?협약|상생 ?협약"
                       r"|협약 ?체결|MOU|캠페인|개최|성료|인증 ?획득|경진대회|박람회|공모전|패밀리데이"),
    (-16, "분양 광고", r"견본주택 ?(개관|오픈)|모델하우스 ?(개관|오픈)|갤러리 ?개관|선착순|분양 ?중|눈길|주목|관심 ?(집중|↑|쏠|높)|실수요자 ?관심|프리미엄|수혜"
                       r"|[가-힣]세권|초품아|특별 ?혜택|계약금 ?\d+%|잔여 ?세대"),
    (-16, "모음", r"정리｜|총정리|한눈에|모음|\d+건 ?정리|일정 ?정리|10대 ?뉴스|나들이\]"),
    (-14, "칼럼", r"칼럼|기고|사설|\[[^\]]*(기획|리포트|Q&A|문답|잘살아보세|머니|재테크|상담|오피니언|주말)[^\]]*\]|셈법|전략은|일까|할까|될까|어떻게"
                  r"|얼마나 ?오를|지금 ?사야|유망|투자 ?(지역|전략|처)|노하우|꿀팁"),
]]


def score(t, src="", n=1):
    """제목·언론사·같이 다룬 기사 수로 중요도 점수와 까닭을 낸다 → (점수, 까닭)"""
    w, why = 0, []
    for rules in SIG.values():
        best = max(((p, l) for p, l, rx in rules if rx.search(t)), default=None)
        if best:
            w += best[0]
            why.append(best)
    if OWN.search(t):
        w += 14
        why.append((14, "우리 회사"))
    if n > 1:
        w += min(26, round(8 * math.log2(n)))
    src = (src or "").strip()
    if LOW_SRC.search(src):
        w -= 14
    elif MAJOR.match(src):
        w += 6
    for p, _, rx in NOISE:
        if rx.search(t):
            w += p
    if not HOUSE_W.search(t):
        w -= 15                                    # 집·대출·세금 낱말이 제목에 없으면 곁가지 기사
    why.sort(reverse=True)
    return w, (why[0][1] if why else "")


def mark_related(items):
    """⭐ 기사 가운데 같은 사안을 다룬 것(제목이 느슨하게 겹침, 4일 안)은 점수가 가장 높은 하나만 앞에 세운다.
    나머지에는 k=1 을 달고, 앞에 선 기사에는 r(같은 사안의 다른 기사 수)를 단다."""
    lead = []
    for x in sorted((x for x in items if x["w"] >= STAR), key=lambda x: (-x["w"], x["d"])):
        b = bigrams(x["t"])
        for l in lead:
            j = len(b & l["b"]) / max(1, len(b | l["b"]))
            o = len(b & l["b"]) / max(1, min(len(b), len(l["b"])))
            if abs((x["d"] - l["x"]["d"]).days) <= 4 and (j >= 0.2 or o >= 0.42):
                x["k"] = 1
                l["x"]["r"] = l["x"].get("r", 0) + 1
                break
        else:
            lead.append({"x": x, "b": b})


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
    for x in merged:
        x["w"], x["y"] = score(x["t"], x["s"], x["n"])
    noise = [x for x in merged if x["w"] < DROP]
    merged = [x for x in merged if x["w"] >= DROP]
    mark_related(merged)
    merged.sort(key=lambda x: x["d"], reverse=True)
    out = []
    for x in merged[:600]:
        o = {"t": x["t"], "s": x["s"], "u": x["u"], "d": x["d"].isoformat(timespec="minutes"), "c": sorted(x["c"]), "g": sorted(x["g"]), "w": x["w"]}
        if x["n"] > 1:
            o["n"] = x["n"]
        if x["w"] >= STAR:
            o["y"] = x["y"]
            for k in ("k", "r"):
                if x.get(k):
                    o[k] = x[k]
        out.append(o)
    log("부동산과 상관없는 기사", dropped, "건 뺌 · 같은 소식", len(keep) - len(merged) - len(noise), "건 묶음 · 행사·해외 등", len(noise), "건 뺌 · ⭐",
        sum(1 for x in out if x["w"] >= STAR and not x.get("k")), "건")
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "news.json"), "w", encoding="utf-8") as f:
        json.dump({"asof": NOW.isoformat(timespec="minutes"), "items": out}, f, ensure_ascii=False, separators=(",", ":"))
    log("저장: 기사", len(out), "건 · 지역이 붙은 기사", sum(1 for x in out if x["g"]), "건 · 검색", calls, "번(실패", fails, ")")


if __name__ == "__main__":
    main()
