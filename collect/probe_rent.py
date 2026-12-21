"""전월세 API가 키를 받는지 한 번만 불러 본다(강남구 이번 달). 키는 출력하지 않는다."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rents  # noqa: E402,F401  (주소·이름을 전월세로 바꿔 둔다)
import trades as T  # noqa: E402

key = T.get_key()
if not key:
    sys.exit("DATA_GO_KR_KEY 없음")
ym = dt.datetime.now(T.KST).strftime("%Y%m")
try:
    got = T.call(key, "11680", ym, 1)
except SystemExit as e:
    print(str(e).replace(key, "***"))
    sys.exit(0)
if got is None:
    print("응답 없음(연결 끊김) — 잠시 뒤 다시")
else:
    n, items = got
    print(f"전월세 API 정상 · 강남구 {ym} {n:,}건")
    if items:
        print("열: " + ", ".join(items[0].keys()))
        print("예: " + str({k: items[0][k] for k in list(items[0])[:14]}))
