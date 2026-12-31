"""부동산원(R-ONE)이 응답하지 않아 못 받은 자료를 몇 분 뒤 다시 받고, 알림이 필요한지 정한다.

부동산원 서버는 가끔 몇 시간씩 멈춘다. 한 번 못 받았다고 실패 메일을 보내지 않고,
마지막으로 받은 지 ALERT_HOURS(기본 36시간 = 이틀 연속 실패)가 넘었을 때만 알린다.
인증키·코드 문제처럼 기다려도 낫지 않는 실패는 바로 알린다.

  python collect/rone_again.py rone unsold demand     (응답이 없어 못 받은 것만 적는다)

환경변수
  AGAIN_WAITS   다시 받기 전에 기다리는 초(기본 "180,360" = 3분 뒤, 그래도 안 되면 6분 뒤)
  ALERT_HOURS   기본 36 · RONE_DATA_DIR 기본 data · GITHUB_OUTPUT 에 alert=<알릴 내용> 을 남긴다(없으면 알리지 않음)
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = {"rone": "주간 시세", "unsold": "미분양", "demand": "매수심리"}
QUIET = {"demand"}      # 화면의 보조 자료라 예전부터 알리지 않는다


def run(what):
    """→ "ok" | "noresp"(서버가 답하지 않음) | "error"(그 밖의 실패)"""
    fd, path = tempfile.mkstemp(prefix="again-")
    os.close(fd)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, what + ".py")], env=dict(os.environ, GITHUB_OUTPUT=path))
        if r.returncode == 0:
            return "ok"
        with open(path, encoding="utf-8") as f:
            return "noresp" if "noresp=1" in f.read() else "error"
    finally:
        os.remove(path)


def hours(what):
    """마지막으로 받은 뒤 지난 시간. 받은 적이 없거나 읽지 못하면 None"""
    try:
        with open(os.path.join(os.environ.get("RONE_DATA_DIR", "data"), what + ".json"), encoding="utf-8") as f:
            t = datetime.fromisoformat(json.load(f)["asof"])
        return (datetime.now(timezone.utc) - t).total_seconds() / 3600
    except Exception:
        return None


def main():
    left = [w for w in sys.argv[1:] if w in NAME]
    alert = []
    for wait in [int(x) for x in (os.environ.get("AGAIN_WAITS") or "180,360").split(",")]:
        if not left:
            break
        print(f"부동산원: {wait}초 뒤 다시 받습니다 —", ", ".join(NAME[w] for w in left), flush=True)
        time.sleep(wait)
        for w in list(left):
            r = run(w)
            if r == "noresp":       # 아직 멈춰 있다 → 나머지도 마찬가지라 더 두드리지 않고 다음 차례로
                break
            left.remove(w)
            if r == "error" and w not in QUIET:
                alert.append(NAME[w] + " 수집 오류")
    limit = float(os.environ.get("ALERT_HOURS") or 36)
    for w in left:
        h = hours(w)
        ago = "받은 적 없음" if h is None else f"마지막 수집 {h:.0f}시간 전"
        print(f"::warning::부동산원 응답 없음: {NAME[w]} ({ago}). 지난 값을 그대로 씁니다.", flush=True)
        if w not in QUIET and (h is None or h >= limit):
            alert.append(f"{NAME[w]} 부동산원 응답 없음({ago})")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("alert=" + " · ".join(alert) + "\n")
    print("알림:", " · ".join(alert) or "없음", flush=True)


if __name__ == "__main__":
    main()
