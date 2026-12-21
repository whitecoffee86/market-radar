import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import demand as D  # noqa: E402

rows = {"sale": [{"CLS_FULLNM": "서울", "WRTTIME_IDTFR_ID": "202650", "WRTTIME_DESC": "2026-12-14", "DTA_VAL": "98.7", "ITM_NM": "매매수급동향"},
                 {"CLS_FULLNM": "전남광주>광주", "WRTTIME_IDTFR_ID": "202650", "WRTTIME_DESC": "2026-12-14", "DTA_VAL": "91.2"},
                 {"CLS_FULLNM": "서울", "WRTTIME_IDTFR_ID": "202649", "WRTTIME_DESC": "2026-12-07", "DTA_VAL": "100.1"}],
        "rent": [{"CLS_FULLNM": "서울", "WRTTIME_IDTFR_ID": "202650", "WRTTIME_DESC": "2026-12-14", "DTA_VAL": None}]}
o = D.build(rows)
assert o["wids"] == ["202649", "202650"], o["wids"]
assert o["sale"]["서울"] == [1001, 987], o["sale"]
assert o["sale"]["광주"] == [None, 912], o["sale"]
assert o["weeks"][-1] == "2026-12-14"
print("demand 시험 통과")
