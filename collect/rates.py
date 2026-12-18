"""한국은행 ECOS 금리 → data/rates.json

환경변수: ECOS_API_KEY(필수), 시험용 ECOS_API_URL·RATES_DATA_DIR·RATES_TODAY(YYYYMMDD)

data/rates.json
  months : ["201501", ...]                 월별 시점
  m      : {이름: [값(연%) 또는 null, ...]}   월별 계열
  days   : ["20261216", ...]               최근 일별 시점
  d      : {이름: [...]}                    일별 계열(국고채 3년)
  names  : {이름: "화면에 쓸 이름"}
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KEY = os.environ.get("ECOS_API_KEY", "").strip()
URL = os.environ.get("ECOS_API_URL", "https://ecos.bok.or.kr/api").rstrip("/")
DATA = os.environ.get("RATES_DATA_DIR", "data")
KST = timezone(timedelta(hours=9))
TODAY = os.environ.get("RATES_TODAY") or datetime.now(KST).strftime("%Y%m%d")
SINCE = "201501"
# (이름, 통계표, 항목, 화면 이름)
MONTHLY = [
    ("base", "722Y001", "0101000", "기준금리"),
    ("mort", "121Y006", "BECBLA0302", "주택담보대출"),
    ("mortFix", "121Y006", "BECBLA030201", "주담대 고정형"),
    ("mortVar", "121Y006", "BECBLA030202", "주담대 변동형"),
    ("group", "121Y006", "BECBLA03052", "집단대출"),
    ("jeonse", "121Y006", "BECBLA03041", "전세자금대출"),
    ("house", "121Y006", "BECBLA03", "가계대출"),
    ("ktb3", "721Y001", "5020000", "국고채 3년"),
    ("ktb5", "721Y001", "5040000", "국고채 5년"),
    ("cd", "721Y001", "2010000", "CD 91일"),
]
DAILY = [("ktb3", "817Y002", "010200000", "국고채 3년")]


def log(*a):
    print(*a, flush=True)


def search(table, cycle, start, end, item):
    u = "%s/StatisticSearch/%s/json/kr/1/10000/%s/%s/%s/%s/%s" % (URL, KEY, table, cycle, start, end, item)
    err = ""
    for w in (0, 2, 6, 15):
        time.sleep(w)
        try:
            d = json.loads(urllib.request.urlopen(u, timeout=40).read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            err = "HTTP %s" % e.code
        except Exception as e:  # 키가 담긴 주소는 찍지 않는다
            err = type(e).__name__
    else:
        sys.exit("::error::한국은행 API 응답 없음 (" + err + ")")
    if "StatisticSearch" in d:
        return [(r["TIME"], float(r["DATA_VALUE"])) for r in d["StatisticSearch"]["row"] if r.get("DATA_VALUE") not in (None, "")]
    r = d.get("RESULT") or {}
    code, msg = r.get("CODE", ""), r.get("MESSAGE", "")
    if code == "INFO-200":  # 해당하는 데이터가 없습니다
        return []
    if code.startswith("INFO-100") or "인증키" in msg:
        sys.exit("::error::한국은행 인증키가 거부되었습니다(" + code + "). ECOS_API_KEY 를 확인해 주세요.")
    sys.exit("::error::한국은행 API 오류 " + code + " " + msg)


def main():
    if not KEY:
        sys.exit("::error::ECOS_API_KEY 가 없습니다. GitHub Secrets 에 등록해 주세요.")
    end_m = TODAY[:6]
    m, names = {}, {}
    for key, table, item, nm in MONTHLY:
        m[key] = dict(search(table, "M", SINCE, end_m, item))
        names[key] = nm
        log(nm, len(m[key]), "달 · 최근", max(m[key]) if m[key] else "-", m[key][max(m[key])] if m[key] else "")
    months = sorted(set().union(*[set(v) for v in m.values()]))
    start_d = (datetime.strptime(TODAY, "%Y%m%d") - timedelta(days=200)).strftime("%Y%m%d")
    d = {}
    for key, table, item, nm in DAILY:
        d[key] = dict(search(table, "D", start_d, TODAY, item))
        log(nm, "일별", len(d[key]), "일 · 최근", max(d[key]) if d[key] else "-")
    days = sorted(set().union(*[set(v) for v in d.values()])) if d else []
    if not months or not m["base"]:
        sys.exit("::error::한국은행에서 기준금리를 받지 못했습니다.")
    out = {"asof": datetime.now(KST).isoformat(timespec="seconds"), "months": months,
           "m": {k: [v.get(t) for t in months] for k, v in m.items()},
           "days": days, "d": {k: [v.get(t) for t in days] for k, v in d.items()}, "names": names}
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "rates.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    log("저장: 월별", len(months), "달(", months[0], "~", months[-1], ") · 일별", len(days), "일")


if __name__ == "__main__":
    main()
