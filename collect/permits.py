#!/usr/bin/env python3
"""주택 사업계획승인 → '승인은 났는데 아직 분양 공고가 없는 단지' → pdata/permits.json

자료: 국토교통부 건축HUB 주택인허가정보(공공데이터포털). 법정동마다 따로 물어야 하고 한 번에 100줄만 준다.
법정동이 2만 개라 한 번에 다 못 받는다 → 정해진 시간만큼 받고, 어디까지 받았는지 적어 두었다가 다음 실행에서 잇는다.

 1) 법정동 코드표 — 행정표준코드관리시스템(code.go.kr) '법정동코드 전체자료'(지금 쓰는 코드만). 30일에 한 번.
 2) 법정동의 기본개요(getHpBasisOulnInfo)를 끝까지 받아 대지(지번·블록)별로 묶고, 2019년 이후 승인된 30세대 이상
    공동주택만 남긴다. 하루에 10,000번까지만 물을 수 있어(기능별) 첫 바퀴는 사흘쯤 걸린다.
    순서: 한 번도 안 받은 곳(수도권 전부 → 다른 시도의 동·읍·면) → 오래된 곳(승인 단지가 있는 곳 7일, 없는 곳 45일) → 다른 시도의 리.
 3) 대기 후보의 동별개요(getHpDongOulnInfo)로 민간분양·공공분양·임대 세대를 나눈다.
 4) 청약홈 분양 공고(2020년~)와 주소·블록·이름을 맞춰 이미 분양한 단지를 뺀다.
 5) 남은 것 = 승인 뒤 착공·사용검사 기록이 없고, 준공 예정일이 아직 먼 단지 → 시군구(지도 코드)별 목록.
 6) 지도 핀용 위치: 번지는 주소 검색(카카오 로컬), 블록처럼 번지가 없으면 법정동 중심에 '대략'으로.

이 자료의 한계(화면에도 적는다): 착공일이 비어 있는 줄이 많다(LH·일부 민간). 그래서 착공일만 믿지 않고 청약홈 공고와
맞춰 거르고, 착공 예정일이 1년 넘게 지난 곳은 '기록이 빠졌거나 밀린 곳'으로 따로 센다.

환경 변수
  DATA_GO_KR_KEY   공공데이터포털 키
  KAKAO_REST_KEY   카카오 로컬(주소 → 좌표). 없으면 이미 찾아 둔 좌표만 쓴다
  PERMIT_MINUTES   이번 실행에서 받을 시간(분). 비우면 한 번도 안 받은 법정동이 남아 있을 때 280분, 다 받은 뒤엔 45분
  PERMIT_WORKERS   동시에 묻는 수(기본 20)    PERMIT_RATE  1초에 내보내는 호출 수(기본 4)
  PERMIT_ONLY      시군구 코드 앞자리(쉼표로 여럿) — 이 곳만 받기(시험)   PERMIT_FIRST  먼저 받을 시군구 코드 앞자리
  PERMIT_DIR, PERMIT_DATA_DIR, PERMIT_NOW, PERMIT_API_BASE, PERMIT_CODE_URL  시험용
키와 키가 들어간 주소는 출력하지 않는다.
"""
import collections
import concurrent.futures as cf
import datetime as dt
import io
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

OUT = Path(os.environ.get("PERMIT_DIR") or HERE.parent / "pdata")
DATA = Path(os.environ.get("PERMIT_DATA_DIR") or HERE.parent / "data")
BASE = (os.environ.get("PERMIT_API_BASE") or "https://apis.data.go.kr/1613000/HsPmsHubService").rstrip("/") + "/"
CODE_URL = os.environ.get("PERMIT_CODE_URL") or "https://www.code.go.kr/etc/codeFullDown.do"
MINUTES = max(5.0, min(300.0, float(os.environ.get("PERMIT_MINUTES") or 0))) if os.environ.get("PERMIT_MINUTES") else None   # 비우면 아래 main 에서 정한다
WORKERS = int(os.environ.get("PERMIT_WORKERS") or 20)      # 응답이 느리고 자주 끊겨 여럿이 기다리게 한다(내보내는 간격은 Pace 가 지킨다)
ONLY = tuple(x.strip() for x in (os.environ.get("PERMIT_ONLY") or "").split(",") if x.strip())
FIRST = tuple(x.strip() for x in (os.environ.get("PERMIT_FIRST") or "41,11,28").split(",") if x.strip())   # 수도권은 리까지 먼저
KST = dt.timezone(dt.timedelta(hours=9))
MIN_APPRV = "20190101"          # 이보다 전에 승인된 사업은 보지 않는다
MIN_HH = 30
FRESH_HIT, FRESH_NONE = 7, 45   # 다시 받는 주기(일): 승인 단지가 있는 법정동 / 없는 법정동
MAX_PAGES = 80
STATE_V = 2

lock = threading.Lock()
stop = threading.Event()
stat = collections.Counter()


def log(m):
    print(m, flush=True)


def now():
    s = os.environ.get("PERMIT_NOW")
    return dt.datetime.fromisoformat(s).replace(tzinfo=KST) if s else dt.datetime.now(KST)


def ymd(d=None):
    return (d or now()).strftime("%Y%m%d")


def days_since(s, today=None):
    try:
        return ((today or now()).date() - dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))).days
    except (ValueError, TypeError):
        return 10 ** 6


def load(name, default=None):
    try:
        return json.loads((OUT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if default is None else default


def save(name, obj):
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / (name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(OUT / name)


def get_key():
    k = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    return urllib.parse.unquote(k) if "%" in k else k


# ── 1) 법정동 코드표 ─────────────────────────────────────────────────────────
def parse_codes(blob):
    """zip 안의 '법정동코드 전체자료.txt'(cp949, 탭) → {10자리 코드: 이름} · 지금 쓰는 읍면동·리만"""
    z = zipfile.ZipFile(io.BytesIO(blob))
    out = {}
    for n in z.namelist():
        for line in z.read(n).decode("cp949", "replace").splitlines()[1:]:
            p = line.rstrip("\r\n").split("\t")
            if len(p) >= 3 and p[2].strip() == "존재" and len(p[0]) == 10 and p[0].isdigit() and p[0][5:] != "00000":
                out[p[0]] = re.sub(r"\s+", " ", p[1]).strip()
    return out


def load_codes():
    old = load("bdong.json")
    if old.get("codes") and days_since((old.get("checked") or "")[:10].replace("-", "")) < 30:
        return old["codes"]
    try:
        req = urllib.request.Request(CODE_URL, data=urllib.parse.urlencode({"codeseId": "법정동코드"}).encode(),
                                     headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.code.go.kr/stdcode/regCodeL.do"})
        with urllib.request.urlopen(req, timeout=90) as r:
            codes = parse_codes(r.read())
        if len(codes) < 15000:
            raise ValueError(f"코드가 {len(codes)}개뿐")
        save("bdong.json", {"checked": now().isoformat(timespec="seconds"), "source": "행정표준코드관리시스템 법정동코드 전체자료", "codes": codes})
        log(f"법정동 코드표 새로 받음: {len(codes):,}개")
        return codes
    except Exception as e:  # noqa: BLE001
        if old.get("codes"):
            log(f"::warning::법정동 코드표를 새로 못 받아 지난 것을 씁니다({type(e).__name__}).")
            return old["codes"]
        raise SystemExit(f"::error::법정동 코드표를 받지 못했습니다({type(e).__name__} {e}).")


# ── 2) 건축HUB 호출 ──────────────────────────────────────────────────────────
class Quota(Exception):
    pass


class Pace:
    """모든 호출을 한 줄로 세워 일정한 간격으로 내보낸다. 서버가 '너무 잦다'(429)고 하면 간격을 벌린다."""

    def __init__(self, per_sec):
        self.gap, self.next, self.lock = 1.0 / per_sec, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            t = time.monotonic()
            at = max(t, self.next)
            self.next = at + self.gap
        if at > t:
            time.sleep(at - t)

    def slow(self):
        with self.lock:
            self.gap = min(2.0, self.gap * 1.5)
            self.next = time.monotonic() + 8


pace = Pace(float(os.environ.get("PERMIT_RATE") or 4))
remain = {}                      # 기능별로 오늘 남은 호출 수(응답 머리의 X-RateLimit-Remaining)
sample = {}                      # 읽지 못한 응답의 첫 보기


def api(op, key, **q):
    """한 쪽을 받아 (줄 목록, 전체 줄 수). 못 받으면 None. 하루 호출 한도에 걸리면 Quota."""
    q = {"serviceKey": key, "_type": "json", "numOfRows": "100", "pageNo": "1", **q}
    url = BASE + op + "?" + urllib.parse.urlencode(q)
    for k in range(6):
        if stop.is_set():
            return None
        if remain.get(op, 10 ** 9) <= 20:                      # 오늘 몫을 거의 다 씀
            raise Quota()
        pace.wait()
        try:
            with lock:
                stat["calls"] += 1
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=45) as r:
                raw = r.read().decode("utf-8", "replace")
                left = r.headers.get("X-RateLimit-Remaining")
                if left and left.isdigit():
                    remain[op] = int(left)
            if "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS" in raw or "<returnReasonCode>22<" in raw:
                raise Quota()
            if "SERVICE_KEY_IS_NOT_REGISTERED" in raw or "SERVICE_ACCESS_DENIED" in raw:
                raise SystemExit("::error::건축HUB 주택인허가정보: 키가 등록되지 않았거나 활용신청이 승인되지 않았습니다.")
            try:
                d = json.loads(raw)
            except ValueError:
                sample.setdefault("text", re.sub(r"\s+", " ", raw[:160]).replace(key, "***"))     # 왜 못 읽었는지 한 번만 적어 둔다(키는 가린다)
                raise
            res = d.get("response") or d
            code = str((res.get("header") or {}).get("resultCode") or "")
            if code == "22":
                raise Quota()
            if code not in ("00", "0", "03", "3"):
                sample.setdefault("code", code + " " + str((res.get("header") or {}).get("resultMsg") or "")[:80])
                raise ValueError("resultCode " + code)
            with lock:
                stat["ok"] += 1
            bod = res.get("body") or {}
            items = bod.get("items") or {}
            items = items.get("item") if isinstance(items, dict) else items
            if isinstance(items, dict):
                items = [items]
            return items or [], int(bod.get("totalCount") or 0)
        except Quota:
            raise
        except urllib.error.HTTPError as e:
            with lock:
                stat["http" + str(e.code)] += 1
            sample.setdefault("http", str(e.code))
            if e.code in (401, 403):
                raise SystemExit(f"::error::건축HUB 주택인허가정보: 인증 거부({e.code}).")
            if e.code == 429:                                   # 너무 잦게 물었다 → 간격을 벌리고 다시
                left = e.headers.get("X-RateLimit-Remaining")
                if left and left.isdigit() and int(left) <= 0:
                    remain[op] = 0
                    raise Quota()
                pace.slow()
                with lock:
                    stat["slow"] += 1
                if stat["slow"] > 40:
                    raise Quota()
                time.sleep(6)
                continue
        except (urllib.error.URLError, ConnectionError, TimeoutError, ValueError, OSError) as e:
            with lock:
                stat["retry"] += 1
                stat[type(e).__name__] += 1
        time.sleep(0.8 + 1.4 * k)
    with lock:
        stat["fail"] += 1
    return None


def all_pages(op, key, **q):
    rows, page, total = [], 1, None
    while True:
        got = api(op, key, pageNo=str(page), **q)
        if got is None:
            return None, 0
        items, total = got
        rows += items
        if not items or len(rows) >= total or page >= MAX_PAGES:
            return rows, total
        page += 1


# ── 3) 줄 → 대지별 사업 ──────────────────────────────────────────────────────
def s_(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def d8(v):
    v = s_(v)
    return v if len(v) == 8 and v.isdigit() and "1950" <= v[:4] <= "2060" else ""


def i_(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def block_token(*parts):
    """'양주회천지구 A-18BL' '동탄2택지개발지구 A38블록' 'A-4(2)' → 'A18' 'A38' 'A4(2)'. 블록이 아니면 ''."""
    s = re.sub(r"\s+", " ", " ".join(str(p or "") for p in parts)).upper().strip()
    if not s:
        return ""
    m = re.findall(r"([A-Z가-힣]{0,4}\s?-?\s?\d+(?:\s?-\s?\d+)?(?:\(\d+\))?)\s?(?:BL|B/L|블록|블럭|블락|BLOCK)", s)
    tok = m[-1] if m else ""
    if not tok:
        last = s.split(" ")[-1]
        if re.fullmatch(r"[A-Z]{1,4}-?\d+(?:-\d+)?(?:\(\d+\))?", last):
            tok = last
    tok = re.sub(r"[^0-9A-Z가-힣()]", "", tok)
    m2 = re.search(r"[A-Z]+\d.*$", tok)
    return m2.group(0) if m2 else tok


APT_NAME = re.compile(r"아파트|공동주택|주상복합|주택|APT|단지|타운|빌|캐슬|자이|힐스|푸르지오|더샵|래미안|아이파크|롯데|e편한|편한세상|LH|BL|블록")


def tidy(r):
    return {"pk": s_(r.get("mgmHsrgstPk")), "gb": s_(r.get("platGbCd")) or "0", "bun": s_(r.get("bun")) or "0000", "ji": s_(r.get("ji")) or "0000",
            "sp": s_(r.get("splotNm")), "bl": s_(r.get("block")), "lot": s_(r.get("lot")), "nm": s_(r.get("bldNm")), "pu": s_(r.get("purpsCdNm")),
            "dn": i_(r.get("mainBldCnt")), "hh": i_(r.get("totHhldCnt")), "ap": d8(r.get("apprvDay")), "ss": d8(r.get("stcnsSchedDay")),
            "st": d8(r.get("stcnsDay")), "us": d8(r.get("useInsptSchedDay")), "ud": d8(r.get("useInsptDay")), "cr": d8(r.get("crtnDay"))}


def lot_key(t):
    tok = block_token(t["sp"], t["bl"], t["lot"])
    if t["bun"] not in ("", "0000"):
        return "J" + t["bun"] + "-" + t["ji"], tok
    if tok:
        return "B" + tok, tok
    nm = re.sub(r"[^0-9A-Za-z가-힣]", "", t["nm"])
    return ("N" + nm if len(nm) >= 4 else "P" + t["pk"]), tok


def year_add(d, n):
    return str(int(d[:4]) + n) + d[4:]


def derive(rows):
    """한 법정동의 줄 → 2019년 이후 승인된 30세대 이상 공동주택 사업(대지별 한 줄)"""
    lots = collections.defaultdict(list)
    toks = {}
    for r in rows:
        t = tidy(r)
        k, tok = lot_key(t)
        lots[k].append(t)
        toks.setdefault(k, tok)
    out = []
    for k, v in lots.items():
        big = [t for t in v if t["hh"] >= MIN_HH and t["ap"] and ("공동주택" in t["pu"] or "아파트" in t["pu"] or (not t["pu"] and APT_NAME.search(t["nm"] + t["bl"] + t["sp"])))]
        if not big:
            continue
        main = max(big, key=lambda t: (t["ap"], t["cr"], t["hh"]))
        if main["ap"] < MIN_APPRV:
            continue
        fam = [t for t in big if abs(t["hh"] - main["hh"]) <= 0.3 * main["hh"] and t["ap"] >= year_add(main["ap"], -8)]
        start = min(t["ap"] for t in fam)
        st = max((t["st"] for t in fam if t["st"] >= start), default="")
        ud = max((t["ud"] for t in fam if t["ud"] >= start), default="")
        names = [t["nm"] for t in sorted(fam, key=lambda t: (t["ap"], t["cr"]), reverse=True) if t["nm"]]
        good = [n for n in names if not re.fullmatch(r"(LH|엘에이치)?\s?(아파트|공동주택)|[○OX0\s]*공동주택", n)]
        ss = main["ss"] or max((t["ss"] for t in fam), default="")
        us = main["us"] or max((t["us"] for t in fam), default="")
        ob = 1 if us and us < main["ap"] else 0                    # 준공 예정일이 마지막 승인보다 앞 → 옛 일정(다시 승인받은 사업이거나, 다 짓고 난 뒤의 변경)
        la = 1 if any((t["st"] and t["st"] >= start) or (t["ud"] and t["ud"] >= start) for t in v) else 0     # 대지 전체에서 승인 뒤 착공·사용검사가 적힌 줄이 있나
        old_cut = year_add(start, -8)
        re_ = 1 if any((t["hh"] >= MIN_HH and t["ap"] and t["ap"] < old_cut) or (t["ud"] and t["ud"] < old_cut) for t in v) else 0   # 같은 대지에 오래된 단지 기록 → 재건축·리모델링
        out.append({"k": k, "pk": [t["pk"] for t in sorted(fam, key=lambda t: (t["ap"], t["cr"]), reverse=True)][:4], "n": (good or names or [""])[0],
                    "h": main["hh"], "dn": main["dn"], "a0": start, "a1": main["ap"], "ss": "" if ob and ss < main["ap"] else ss,
                    "st": st, "us": "" if ob else us, "ud": ud, "ob": ob, "la": la, "re": re_, "gb": main["gb"], "bun": main["bun"], "ji": main["ji"],
                    "sp": (main["sp"] + " " + main["bl"] + " " + main["lot"]).strip(), "tk": toks.get(k) or ""})
    return out


# ── 4) 청약홈 공고와 맞추기 ──────────────────────────────────────────────────
def norm_name(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", str(s or ""))
    s = re.sub(r"무순위|임의공급|잔여세대|추가입주자모집공고|입주자모집공고|조합원\s*취소분|계약취소주택|취소후재공급|공공분양주택|공공분양|신혼희망타운|본청약|사전청약|\d+회차|\d+차|신축공사|공동주택|아파트|주상복합", "", s)
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s).upper()


GENERIC = re.compile(r"(택지개발사업지구|택지개발지구|공공주택지구|국제화계획지구|도시개발사업구역|도시개발구역|택지지구|신도시|지구|구역|블록|블럭)$")


def zone_words(sp, place):
    """'양주회천지구 A7블록' → {'양주회천','회천'} · 시군구 이름과 겹치는 말은 뺀다"""
    out = set()
    for w in re.findall(r"[가-힣]{2,}\d?", sp or ""):
        w2 = w
        for _ in range(3):
            w2 = GENERIC.sub("", w2)
        if len(w2) < 2:
            continue
        for c in {w2, w2[-2:], w2[-3:]}:
            if len(c) >= 2 and c not in place and not re.fullmatch(r"(택지|개발|공공|주택|사업|도시|계획|국제|일원|단지)+", c):
                out.add(c)
    return out


class Sold:
    """청약홈 공고 색인. match(lot, geo, 법정동 이름) → 맞는 공고({'name','units',…}) 또는 None"""

    def __init__(self, apts):
        self.by = collections.defaultdict(list)
        for a in apts:
            g = a.get("geo")
            if not g:
                continue
            addr, name = s_(a.get("addr")), s_(a.get("name"))
            text = (addr + " " + name).upper()
            self.by[g].append({"name": name, "addr": addr, "text": text, "units": a.get("units") or 0, "nn": norm_name(name), "id": a.get("id"),
                               "toks": set(filter(None, [block_token(x) for x in re.findall(r"[A-Z가-힣]{0,4}\s?-?\s?\d+(?:\s?-\s?\d+)?(?:\(\d+\))?\s?(?:BL|B/L|블록|블럭|블락)", text)]))})

    @staticmethod
    def jibun_after(addr, dong):
        """주소에서 동·리 이름 바로 뒤에 오는 본번들"""
        out = set()
        for m in re.finditer(re.escape(dong) + r"\s*(?:산\s*)?(\d+)(?:-(\d+))?", addr):
            out.add(int(m.group(1)))
        for m in re.finditer(r"(?<![\d-])(\d+)(?:-(\d+))?\s*번지", addr):
            out.add(int(m.group(1)))
        return out

    def match(self, lot, geo, place):
        parts = place.split(" ")
        dong = parts[-1] if parts else ""
        dongs = [p for p in parts[-2:] if re.search(r"(동|가|읍|면|리)$", p)] or [dong]
        nn = norm_name(lot.get("n"))
        zw = zone_words(lot.get("sp"), place)
        h = lot.get("h") or 0
        for a in self.by.get(geo, ()):
            in_dong = any(d and d in a["addr"] for d in dongs)
            near = a["units"] and h and abs(a["units"] - h) <= max(3, 0.05 * h)
            if lot.get("bun") not in (None, "", "0000") and in_dong and int(lot["bun"]) in self.jibun_after(a["addr"], dong):
                return a
            if lot.get("tk") and lot["tk"] in a["toks"] and (in_dong or near or any(w in a["text"] for w in zw)):
                return a
            if len(nn) >= 5 and a["nn"] and (nn == a["nn"] or (min(len(nn), len(a["nn"])) >= 6 and (nn in a["nn"] or a["nn"] in nn) and (in_dong or near))):
                return a
            if in_dong and a["units"] and h >= 100 and abs(a["units"] - h) <= 2:
                return a
        return None


def cy_notices(key):
    """청약홈 공고 목록: 2024년~ 은 data/cheongyak_full.json, 2020~2023년은 한 번 받아 pdata/cy_old.json 에 둔다."""
    out = []
    try:
        full = json.loads((DATA / "cheongyak_full.json").read_text(encoding="utf-8"))
        out += [{"geo": a.get("geo"), "name": a.get("name"), "addr": a.get("addr"), "units": a.get("units"), "id": a.get("id")} for a in full.get("apt") or []]
        geo_by_id = {a.get("id"): a.get("geo") for a in full.get("apt") or []}
        out += [{"geo": geo_by_id.get(r.get("apt")), "name": r.get("name"), "addr": "", "units": 0} for r in full.get("renotice") or [] if geo_by_id.get(r.get("apt"))]
    except (OSError, ValueError):
        log("::warning::data/cheongyak_full.json 이 없어 2024년 이후 공고와는 맞추지 못했습니다.")
    old = load("cy_old.json")
    if not old.get("apt") and key:
        try:
            import cheongyak
            from addr_geo import AddrGeo
            ag = AddrGeo()
            rows = cheongyak.fetch(cheongyak.DETAIL + "getAPTLttotPblancDetail", key, {"cond[RCRIT_PBLANC_DE::GTE]": "2020-01-01", "cond[RCRIT_PBLANC_DE::LT]": "2024-01-01"})
            apt = []
            for d in rows:
                r = cheongyak.base_record(d)
                if r["id"]:
                    apt.append({"geo": ag(r["addr"], r["sido"]), "name": r["name"], "addr": r["addr"], "units": r["units"]})
            old = {"checked": now().isoformat(timespec="seconds"), "since": "2020-01-01", "until": "2024-01-01", "apt": apt}
            save("cy_old.json", old)
            log(f"청약홈 2020~2023년 공고 {len(apt):,}건 받아 둠")
        except SystemExit as e:
            log(f"::warning::청약홈 옛 공고를 받지 못했습니다: {str(e)[:120]}")
        except Exception as e:  # noqa: BLE001
            log(f"::warning::청약홈 옛 공고를 받지 못했습니다({type(e).__name__}).")
    out += old.get("apt") or []
    return out


# ── 5) 분류 ──────────────────────────────────────────────────────────────────
RENT_NAME = re.compile(r"임대|행복주택|영구|매입약정|기숙사|사원")
PUB_NAME = re.compile(r"LH|엘에이치|공공|신혼희망|[가-힣]+도시공사|SH|GH|iH")
JOHAP_NAME = re.compile(r"재건축|재개발|정비|조합|가로주택|리모델링|소규모")


def classify(lot, split, sold, today):
    """→ (상태, 종류). 상태: wait 대기 · late 착공 예정일이 1년 넘게 지남 · sold 분양함 · built 착공·준공 · stale 낡은 기록 · rent 임대"""
    kind = "j" if JOHAP_NAME.search(lot["n"] + lot["sp"]) or lot.get("re") else "p" if PUB_NAME.search(lot["n"]) else "m"
    if RENT_NAME.search(lot["n"]) and "분양" not in lot["n"]:
        return "rent", "r"
    if split:
        cvl, pub, rent = split
        if cvl + pub == 0 and rent > 0:
            return "rent", "r"
        if kind != "j":
            if pub > 0 and pub >= cvl:
                kind = "p"
            elif cvl > 0 and kind == "p":
                kind = "m"
            if 0 < cvl + pub <= 0.5 * (lot.get("h") or 0) and rent < 0.3 * (lot.get("h") or 0):
                kind = "j"                                                  # 늘어나는 세대만 분양(리모델링 등)
    if lot["st"] or lot["ud"] or (lot.get("ob") and lot.get("la")):
        return "built", kind
    if sold:
        return "sold", kind
    if lot.get("ob"):                                                  # 옛 일정은 지났고 다시 승인만 받음 → 확실하지 않은 쪽으로
        return "late", kind
    t = today.strftime("%Y%m%d")
    if lot["us"] and days_since(t, dt.datetime.strptime(lot["us"], "%Y%m%d").replace(tzinfo=KST)) < 180:     # 준공 예정일이 지났거나 반년 안
        return "stale", kind
    if days_since(lot["a1"], today) > 365 * 5:                       # 마지막 승인이 5년도 더 됨
        return "stale", kind
    ss = lot["ss"] if lot["ss"] >= lot["a1"] else ""                    # 마지막 승인보다 앞선 착공 예정일은 옛 일정
    if ss and days_since(ss, today) > 365:
        return "late", kind
    if not ss and days_since(lot["a1"], today) > 365 * (3 if lot["us"] else 2):
        return "late", kind
    return "wait", kind


def split_of(rows):
    """동별개요 줄 → {관리번호: [민간분양, 공공분양, 임대]}"""
    out = collections.defaultdict(lambda: [0, 0, 0])
    for x in rows:
        pk = s_(x.get("mgmHsrgstPk"))
        g = lambda k: i_(x.get(k))  # noqa: E731
        pub_rent = g("hhldCntPubRentTot") or (g("hhldCntPubRent_5") + g("hhldCntPubRent_10") + g("hhldCntPubRentEtc"))
        o = out[pk]
        o[0] += g("hhldCntCvlLotou")
        o[1] += g("hhldCntPubLotou")
        o[2] += g("hhldCntCvlRent") + g("hhldCntPeplRent") + pub_rent + g("hhldCntEmplRent") + g("hhldCntLaborWlfar")
    return dict(out)


def ym(d):
    return d[:6] if d else ""


def build(state, codes, geo_of, sold, today):
    """상태 파일 → 화면용 permits.json"""
    by = collections.defaultdict(list)
    cov = collections.defaultdict(lambda: [0, 0])
    cnt = collections.Counter()
    dong = state.get("dong") or {}
    ratios = []                                    # 정비·조합 사업: 청약홈 공급 세대 ÷ 승인 세대(이미 분양한 곳에서)
    for code, name in codes.items():
        g = geo_of.get(code[:5])
        if not g:
            continue
        cov[g][1] += 1
        st = (state.get("codes") or {}).get(code)
        if not st:
            continue
        cov[g][0] += 1
        place = name
        for lot in st.get("lots") or []:
            split = next((dong[p] for p in lot["pk"] if p in dong and sum(dong[p]) > 0), None)
            hit = sold.match(lot, g, place) if sold else None
            status, kind = classify(lot, split, hit, today)
            cnt[status] += 1
            if status == "sold" and kind == "j" and hit and hit.get("units") and lot["h"] >= 100 and JOHAP_NAME.search(lot["n"] + lot["sp"]) and hit["units"] <= lot["h"]:
                ratios.append(hit["units"] / lot["h"])
            if status not in ("wait", "late"):
                continue
            tail = " ".join(place.split(" ")[-2:] if re.search(r"(읍|면)$", (place.split(" ") + ["", ""])[-2]) else place.split(" ")[-1:])
            where = lot["sp"] if lot["bun"] in ("", "0000") else (str(int(lot["bun"])) + ("-" + str(int(lot["ji"])) if lot["ji"] not in ("", "0000") and int(lot["ji"]) else "") + "번지")
            sale = min(lot["h"], split[0] + split[1]) if split and (split[0] + split[1]) > 0 else lot["h"]
            remodel = 1 if split and kind == "j" and sale <= 0.5 * lot["h"] else 0      # 늘어나는 세대만 분양 → 그대로 둔다
            jibun = "" if lot["bun"] in ("", "0000") else ("산 " if lot["gb"] == "1" else "") + str(int(lot["bun"])) + ("-" + str(int(lot["ji"])) if lot["ji"] not in ("", "0000") and int(lot["ji"]) else "")
            by[g].append([lot["n"], tail, where, lot["h"], sale, ym(lot["a1"]), ym(lot["ss"]) if lot["ss"] >= lot["a1"] else "", ym(lot["us"]), kind, 1 if status == "late" else 0, 1 if split else 0,
                          0 if remodel or kind != "j" else 1, {"q": (place + " " + jibun) if jibun else "", "dq": place}])        # 끝의 dict 는 locate() 가 좌표로 바꾼다
    ratios.sort()
    jr = round(ratios[len(ratios) // 2], 2) if len(ratios) >= 15 else None
    for g in by:
        for r in by[g]:
            if r[11] and jr:
                r[4] = int(round(r[4] * jr))          # 일반분양 추정
            else:
                r[11] = 0
        by[g].sort(key=lambda r: (r[9], -r[4]))
    done = sum(v[0] for v in cov.values())
    total = sum(v[1] for v in cov.values())
    return {"v": 1, "asof": today.isoformat(timespec="seconds"), "source": "국토교통부 건축HUB 주택인허가정보 · 한국부동산원 청약홈",
            "note": "2019년 이후 사업계획승인을 받은 30세대 이상 공동주택 가운데, 착공·사용검사 기록과 청약홈 분양 공고가 없고 준공 예정일이 아직 먼 곳. "
                    "착공일이 비어 있는 기록이 있어 이미 공사 중인 곳이 섞일 수 있음. 임대만 짓는 곳은 뺌. "
                    "재개발·재건축·조합 사업(est=1)의 sale 은 이미 분양한 같은 종류 단지의 '청약홈 공급 세대 ÷ 승인 세대' 중앙값(jr)을 곱한 일반분양 추정.",
            "cols": ["name", "dong", "where", "hh", "sale", "apprv", "startPlan", "donePlan", "kind", "late", "split", "est", "lat", "lng", "approx"],
            "jr": jr, "jrN": len(ratios),
            "kinds": {"m": "민간", "p": "공공", "j": "정비·조합·리모델링"},
            "done": done, "total": total, "cov": {g: v for g, v in cov.items()}, "by": dict(by), "count": dict(cnt)}


# ── 6) 위치(지도 핀) ─────────────────────────────────────────────────────────
class GeoFail(Exception):
    """좌표 검색이 답하지 않음(못 찾음과 다르다)"""


def kakao_addr(key, query):
    """카카오 로컬 주소 검색 → (경도, 위도) · 결과가 없으면 None · 서버가 답하지 않으면 GeoFail. 키는 출력하지 않는다."""
    url = "https://dapi.kakao.com/v2/local/search/address.json?" + urllib.parse.urlencode({"query": query, "size": 1})
    last = ""
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "KakaoAK " + key}), timeout=10) as r:
                docs = json.loads(r.read().decode("utf-8", "replace")).get("documents") or []
            return (round(float(docs[0]["x"]), 5), round(float(docs[0]["y"]), 5)) if docs else None
        except urllib.error.HTTPError as e:
            if e.code == 400:
                return None
            last = "HTTP %d" % e.code
            if e.code in (401, 403, 429):
                break
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
        time.sleep(1 + 2 * k)
    raise GeoFail(last)


GEO_V = 2


def locate(out, ask=None, deadline=None):
    """대기 단지마다 끝의 {'q','dq'} 를 [위도, 경도, 대략] 으로 바꾼다.
    번지가 있으면 주소 검색(카카오 로컬), 블록처럼 번지가 없거나 못 찾으면 법정동 중심(대략=1).
    같은 동 중심에 여럿이 겹치면 둥글게 조금씩 벌린다. 찾은 좌표는 pdata/permit_geo.json 에 두고 다시 묻지 않는다."""
    import math
    cache = load("permit_geo.json")
    if cache.get("v") != GEO_V:                       # 못 찾은 기록은 버리고(예전엔 통신 실패도 섞였다) 찾은 좌표만 잇는다
        cache = {"v": GEO_V, "pos": cache.get("pos") or {}, "miss": {}}
    pos, miss = cache.setdefault("pos", {}), cache.setdefault("miss", {})
    recs = [r for v in out["by"].values() for r in v if isinstance(r[-1], dict)]
    want = []
    for r in recs:
        for q in (r[-1]["q"], r[-1]["dq"]):
            if q and q not in pos and miss.get(q, 0) < 2 and q not in want:
                want.append(q)
    asked = failed = 0
    if ask and want:
        bad = {"n": 0, "why": ""}

        def one(q):
            if (deadline and time.monotonic() > deadline) or bad["n"] >= 12:      # 시간이 다 됐거나 서버가 계속 답이 없으면 남은 곳은 다음 실행에서
                return q, False
            try:
                p = ask(q)
                bad["n"] = 0
                return q, p
            except Exception as e:  # noqa: BLE001
                bad["n"] += 1
                bad["why"] = type(e).__name__ + " " + str(e)[:40]
                return q, False
        with cf.ThreadPoolExecutor(6) as ex:
            for q, p in ex.map(one, want):
                if p is False:
                    failed += 1
                    continue
                asked += 1
                if p:
                    pos[q] = [p[0], p[1]]
                    miss.pop(q, None)
                else:
                    miss[q] = miss.get(q, 0) + 1
        if failed:
            log(f"::warning::좌표를 묻지 못한 주소 {failed:,}개는 다음 실행에서 다시 찾습니다({bad['why'] or '시간이 다 됨'}).")
    groups = collections.defaultdict(list)
    n_exact = n_dong = 0
    for r in recs:
        m = r.pop()
        p = pos.get(m["q"]) if m["q"] else None
        if p:
            r += [p[1], p[0], 0]
            n_exact += 1
        elif pos.get(m["dq"]):
            groups[m["dq"]].append(r)
        else:
            r += [None, None, 0]
    for dq, rs in groups.items():                      # 동 중심에 놓는 곳: 여럿이면 약 300m 원 위에 고르게
        lon, lat = pos[dq]
        rs.sort(key=lambda r: (r[2], r[0]))
        for i, r in enumerate(rs):
            if len(rs) > 1:
                a = 2 * math.pi * i / len(rs)
                dy, dx = 0.0027 * math.cos(a), 0.0027 * math.sin(a) / max(0.3, math.cos(math.radians(lat)))
            else:
                dy = dx = 0.0
            r += [round(lat + dy, 5), round(lon + dx, 5), 1]
            n_dong += 1
    if asked or cache.get("checked") is None:
        cache["checked"] = now().isoformat(timespec="seconds")
        save("permit_geo.json", cache)
    return {"exact": n_exact, "dong": n_dong, "none": len(recs) - n_exact - n_dong, "asked": asked}


# ── 실행 ─────────────────────────────────────────────────────────────────────
def order(codes, state, today):
    st = state.get("codes") or {}
    first, never0, never1, stale = [], [], [], []
    for c in codes:
        if ONLY and not c.startswith(ONLY):
            continue
        s = st.get(c)
        if not s:
            (first if c.startswith(FIRST) else never0 if c[8:] == "00" else never1).append(c)
            continue
        age = days_since(s.get("d"), today)
        if age >= (FRESH_HIT if s.get("lots") else FRESH_NONE):
            stale.append((-(age / (FRESH_HIT if s.get("lots") else FRESH_NONE)), c))
    pri = lambda c: (next((i for i, p in enumerate(FIRST) if c.startswith(p)), len(FIRST)), c[8:] != "00", c)  # noqa: E731
    return sorted(first, key=pri) + sorted(never0) + [c for _, c in sorted(stale)] + sorted(never1)


def crawl(code, key):
    rows, total = all_pages("getHpBasisOulnInfo", key, sigunguCd=code[:5], bjdongCd=code[5:])
    if rows is None:
        return code, None
    return code, {"d": ymd(), "n": total, "lots": derive(rows)}


def main():
    key = get_key()
    if not key:
        raise SystemExit("::error::DATA_GO_KR_KEY 가 없습니다.")
    today = now()
    t_begin = time.monotonic()
    codes = load_codes()
    regions = json.loads((HERE / "regions.json").read_text(encoding="utf-8"))
    geo_of = {r["lawd"]: r["geo"] for r in regions}
    miss = sorted({c[:5] for c in codes} - set(geo_of))
    if miss:
        log(f"지도 코드가 없는 시군구 {len(miss)}곳은 건너뜀: {', '.join(miss[:12])}")
    codes = {c: n for c, n in codes.items() if c[:5] in geo_of}
    state = load("permit_state.json")
    if state.get("v") != STATE_V:
        state = {"v": STATE_V, "codes": {}, "dong": {}}
    state["codes"] = {c: s for c, s in state["codes"].items() if c in codes}        # 없어진 법정동은 버린다
    todo = order(codes, state, today)
    minutes = MINUTES or (280.0 if any(c not in state["codes"] for c in codes) else 45.0)
    t_end = t_begin + minutes * 60
    t_crawl = t_end - max(240, min(900, minutes * 60 * 0.12))      # 끝의 일부는 동별개요(분양·임대 구분)에 남겨 둔다
    log(f"법정동 {len(codes):,}개 · 받은 적 있음 {len(state['codes']):,}개 · 이번에 받을 차례 {len(todo):,}개 · {minutes:.0f}분 · 동시 {WORKERS}")

    quota = False
    done = 0
    t0 = time.monotonic()
    with cf.ThreadPoolExecutor(WORKERS) as ex:
        it = iter(todo)
        pending = set()
        try:
            while True:
                while len(pending) < WORKERS * 3 and time.monotonic() < t_crawl and not stop.is_set():
                    c = next(it, None)
                    if c is None:
                        break
                    pending.add(ex.submit(crawl, c, key))
                if not pending:
                    break
                fin, pending = cf.wait(pending, timeout=30, return_when=cf.FIRST_COMPLETED)
                for f in fin:
                    try:
                        code, res = f.result()
                    except Quota:
                        quota = True
                        stop.set()
                        continue
                    if res is not None:
                        state["codes"][code] = res
                        done += 1
                        if done % 500 == 0:
                            el = time.monotonic() - t0
                            log(f"  {done:,}개 받음 · {el / 60:.1f}분(분당 {done / max(el, 1) * 60:.0f}개) · 호출 {stat['calls']:,} · 다시 시도 {stat['retry']:,} · 실패 {stat['fail']:,}")
                if (stat["calls"] > 300 and stat["fail"] > 0.5 * max(1, done)) or (stat["calls"] >= 80 and not stat["ok"]):     # 서버가 계속 끊거나 한 번도 답이 없으면 그만둔다
                    log(f"::warning::건축HUB 응답을 받지 못해 이번 실행은 여기서 멈춥니다(오늘 몫을 이미 다 썼을 수 있음). 응답 보기: {sample}")
                    stop.set()
                    break
        finally:
            stop.set()
            for f in pending:
                f.cancel()
    stop.clear()
    el = time.monotonic() - t0
    log(f"기본개요: 법정동 {done:,}개 받음 · {el / 60:.1f}분 · 호출 {stat['calls']:,}(초당 {stat['calls'] / max(el, 1):.1f}) · 다시 시도 {stat['retry']:,} · 실패 {stat['fail']:,}"
        + f" · 너무 잦다는 응답 {stat['slow']:,}번 · 오늘 남은 호출 {remain.get('getHpBasisOulnInfo', '?')}" + (" · 오늘 몫을 다 써서 멈춤" if quota else "")
        + (f" · 못 읽은 응답 {dict((k, v) for k, v in stat.items() if k not in ('calls', 'ok', 'retry', 'fail', 'slow'))} {sample}" if stat["fail"] else ""))

    sold = Sold(cy_notices(key))
    # 대기 후보의 동별개요(민간분양·공공분양·임대 세대)
    dong = state.setdefault("dong", {})
    need = collections.OrderedDict()
    for code, st in state["codes"].items():
        g = geo_of.get(code[:5])
        for lot in st.get("lots") or []:
            if any(p in dong for p in lot["pk"]):
                continue
            status, _ = classify(lot, None, sold.match(lot, g, codes.get(code, "")), today)
            if status in ("wait", "late", "rent"):
                need.setdefault((code, lot["gb"], lot["bun"], lot["ji"]), []).append(lot)
    calls0, got = stat["calls"], 0
    quota2 = False
    if need:
        def one(k):
            if time.monotonic() > t_end - 30:                   # 시간이 다 되면 남은 곳은 다음 실행에서
                return k, None
            code, gb, bun, ji = k
            rows, _ = all_pages("getHpDongOulnInfo", key, sigunguCd=code[:5], bjdongCd=code[5:], platGbCd=gb, bun=bun, ji=ji)
            return k, rows
        with cf.ThreadPoolExecutor(WORKERS) as ex:
            futs = []
            for k in need:
                futs.append(ex.submit(one, k))
            for f in cf.as_completed(futs):
                try:
                    k, rows = f.result()
                except Quota:
                    quota2 = True
                    stop.set()
                    continue
                if rows is None:
                    continue
                sp = split_of(rows)
                for pk, v in sp.items():
                    dong[pk] = v
                for lot in need[k]:
                    if not any(p in dong for p in lot["pk"]):
                        dong[lot["pk"][0]] = [0, 0, 0]                 # 동별개요가 없는 사업 — 다시 묻지 않는다
                got += 1
        stop.clear()
        log(f"동별개요: 대지 {got:,}/{len(need):,}곳 · 호출 {stat['calls'] - calls0:,} · 오늘 남은 호출 {remain.get('getHpDongOulnInfo', '?')}" + (" · 오늘 몫을 다 씀" if quota2 else ""))
    live_pk = {p for st in state["codes"].values() for lot in st.get("lots") or [] for p in lot["pk"]}
    state["dong"] = {p: v for p, v in dong.items() if p in live_pk}

    state["checked"] = today.isoformat(timespec="seconds")
    save("permit_state.json", state)
    out = build(state, codes, geo_of, sold, today)
    out["quota"] = bool(quota)
    kakao = (os.environ.get("KAKAO_REST_KEY") or "").strip()
    ask = None
    if kakao:
        ask = lambda q: kakao_addr(kakao, q)  # noqa: E731
    else:
        log("::warning::KAKAO_REST_KEY 가 없어 새 단지의 좌표는 찾지 못합니다(이미 찾아 둔 좌표만 씁니다).")
    geo_stat = locate(out, ask, time.monotonic() + 300)
    log(f"위치: 번지로 찾음 {geo_stat['exact']:,}곳 · 동 중심(대략) {geo_stat['dong']:,}곳 · 못 찾음 {geo_stat['none']:,}곳 · 이번에 물은 주소 {geo_stat['asked']:,}개")
    save("permits.json", out)
    n_wait = sum(1 for v in out["by"].values() for r in v if not r[9])
    n_late = sum(1 for v in out["by"].values() for r in v if r[9])
    log(f"법정동 {out['done']:,}/{out['total']:,}개({out['done'] / max(1, out['total']) * 100:.0f}%) 반영 · 사업 분류 {out['count']} · 분양 대기 {n_wait:,}곳 · 예정일 지난 곳 {n_late:,}곳"
        f" · 정비·조합 일반분양 비율 {out['jr']}(표본 {out['jrN']}곳)")
    if os.environ.get("PERMIT_SHOW"):
        for g in os.environ["PERMIT_SHOW"].split(","):
            log(f"── {g} ({out['cov'].get(g)})")
            for r in out["by"].get(g, []):
                log("   " + json.dumps(r, ensure_ascii=False))
    if os.environ.get("PERMIT_SHOW_ALL"):
        for g in os.environ["PERMIT_SHOW_ALL"].split(","):
            for code, st in sorted(state["codes"].items()):
                if geo_of.get(code[:5]) != g:
                    continue
                for lot in st.get("lots") or []:
                    split = next((dong[p] for p in lot["pk"] if p in dong and sum(dong[p]) > 0), None)
                    hit = sold.match(lot, g, codes[code])
                    log(f"   [{classify(lot, split, hit, today)[0]}] {codes[code].split(' ')[-1]} {lot['n'] or lot['sp']} {lot['h']}세대 승인 {lot['a0']}~{lot['a1']} 착공예정 {lot['ss']} 착공 {lot['st']} "
                        f"준공예정 {lot['us']} 사용검사 {lot['ud']} · {lot['k']} · 세대 {split} · 공고 {hit and hit['name']}")


if __name__ == "__main__":
    main()
