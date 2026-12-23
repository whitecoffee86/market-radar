"""시공사 이름 정리와 10대 건설사 분류.

- 10대 건설사 기준: 2026년 시공능력평가 순위. 매년 7월 말 발표 뒤 TOP10만 고치면 된다.
- 컨소 규칙: 시공사 표기에 10대 건설사가 한 곳이라도 있으면 그 회사 실적으로 잡는다.
  두 곳 이상이면 각 회사에 모두 잡고, 10대 전체 합계에서는 단지를 한 번만 센다.
- 자회사 브랜드: '자이르네'는 자이S&D(자회사) 단지다. 모회사(GS건설)가 시공사에 같이 적혀 있어도(지분 10%쯤)
  컨소가 아니므로 GS건설 분양으로 세지 않는다.
"""
import re

# (표시 이름, 포함되면 해당하는 표기들, 포함되면 제외하는 표기들)
TOP10 = [
    ("삼성물산", ["삼성물산"], []),
    ("현대건설", ["현대건설"], []),
    ("GS건설", ["지에스건설", "GS건설"], []),
    ("현대엔지니어링", ["현대엔지니어링"], []),
    ("대우건설", ["대우건설"], []),
    ("DL이앤씨", ["디엘이앤씨", "DL이앤씨"], []),
    ("롯데건설", ["롯데건설"], []),
    ("포스코이앤씨", ["포스코이앤씨", "포스코건설"], []),
    ("SK에코플랜트", ["에스케이에코플랜트", "SK에코플랜트", "에스케이건설", "SK건설"], []),
    ("IPARK현대산업개발", ["현대산업개발"], []),
]
TOP10_NAMES = [t[0] for t in TOP10]
# (단지 이름에 들어 있는 자회사 브랜드, 실적에서 뺄 모회사)
SUB_BRANDS = [("자이르네", "GS건설")]

_CORP = re.compile(r"\(주\)|㈜|주식회사|\(유\)|유한회사")
_SPLIT = re.compile(r"[,/·ㆍ;\n]|\s+및\s+|\s*외\s*\d+\s*(?:개\s*사|개\s*업체|사|인)?|컨소시엄")
_MULTI = re.compile(r"컨소시엄|외\s*\d+\s*(?:개\s*사|개\s*업체|사|인)")


def _norm(s):
    """비교용: 법인 표기와 공백을 지우고 영문은 대문자로."""
    s = (s or "").replace("E&C", "이앤씨").replace("e&c", "이앤씨")
    s = _CORP.sub("", s)
    return re.sub(r"\s+", "", s).upper()


def split_parts(raw):
    """시공사 표기를 회사별로 나눈다."""
    s = (raw or "").replace("E&C", "이앤씨").replace("e&c", "이앤씨")
    parts = [_CORP.sub("", p).strip() for p in _SPLIT.split(s)]
    return [p for p in parts if p]


def classify(raw, house=None):
    """시공사 표기(와 단지 이름) → {'top10': [표시 이름…], 'consortium': bool, 'parts': [회사…]}"""
    n = _norm(raw)
    found = []
    for name, includes, excludes in TOP10:
        if any(_norm(x) in n for x in includes) and not any(_norm(x) in n for x in excludes):
            found.append(name)
    parts = split_parts(raw)
    hn = re.sub(r"\s+", "", house or "")
    for brand, parent in SUB_BRANDS:                   # 자회사 단지: 모회사는 실적에서도, 회사 수에서도 뺀다
        if brand in hn and parent in found:
            found.remove(parent)
            inc = [_norm(x) for t in TOP10 if t[0] == parent for x in t[1]]
            parts = [p for p in parts if not any(x in _norm(p) for x in inc)]
    multi = len(parts) > 1 or len(found) > 1 or bool(_MULTI.search(raw or ""))
    return {"top10": found, "consortium": multi, "parts": parts}


if __name__ == "__main__":
    tests = [
        "지에스건설(주)", "GS건설㈜, 현대건설(주)", "(주)자이에스앤디", "디엘건설(주)",
        "에이치디씨현대산업개발(주), 지에스건설(주)", "(주)포스코이앤씨 / 롯데건설(주)",
        "현대엔지니어링 주식회사", "에스케이에코플랜트(주)", "DL E&C", "(주)호반건설", "",
        "삼성물산(주) 및 현대건설(주)", "대우건설 컨소시엄", "현대건설(주)외 2개사",
    ]
    for t in tests:
        print(repr(t), "→", classify(t))
