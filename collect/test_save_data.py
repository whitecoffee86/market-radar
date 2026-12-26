#!/usr/bin/env python3
"""save_data.py 시험: 임시 저장소 두 개(원격 흉내 + 작업 폴더)로 '그 사이 남이 저장한 것을 덮어쓰지 않는지' 본다. 외부 호출 없음."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV0 = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "DATA_", "GITHUB_"))}
ENV0.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def sh(cwd, *a, env=None):
    r = subprocess.run(a, cwd=cwd, env={**ENV0, **(env or {})}, capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr[-400:])
    return r.stdout.strip()


def worker(root, remote, name):
    """Actions 작업 하나 흉내: main 을 받아 두고 data 브랜치를 data/ 에 푼다."""
    w = root / name
    sh(root, "git", "clone", "-q", str(remote), name)
    (w / "data").mkdir()
    sh(w, "git", "fetch", "-q", "--depth", "1", "origin", "data")
    old = sh(w, "git", "rev-parse", "FETCH_HEAD")
    subprocess.run("git archive FETCH_HEAD | tar -x -C data", cwd=w, shell=True, check=True, env=ENV0)
    return w, old


def save(w, old, msg):
    envf, outf = w / ".env", w / ".out"
    for f in (envf, outf):
        f.write_text("")
    r = subprocess.run([sys.executable, str(HERE / "save_data.py"), msg], cwd=w, capture_output=True, text=True,
                       env={**ENV0, "DATA_OLD": old, "GITHUB_ENV": str(envf), "GITHUB_OUTPUT": str(outf)})
    assert r.returncode == 0, r.stdout + r.stderr
    new = [x.split("=", 1)[1] for x in envf.read_text().splitlines() if x.startswith("DATA_OLD=")]
    return (new[-1] if new else old), outf.read_text().strip(), r.stdout.strip()


def remote_files(root, remote, tag):
    d = root / ("see-" + tag)
    sh(root, "git", "clone", "-q", "--branch", "data", str(remote), d.name)
    return {p.relative_to(d).as_posix(): p.read_text() for p in d.rglob("*") if p.is_file() and ".git" not in p.parts}


def main():
    root = Path(tempfile.mkdtemp(prefix="save-test-"))
    remote = root / "remote.git"
    sh(root, "git", "init", "-q", "--bare", "-b", "main", remote.name)
    seed = root / "seed"
    sh(root, "git", "clone", "-q", str(remote), "seed")
    (seed / "readme").write_text("code")
    sh(seed, "git", "add", "-A"); sh(seed, "git", "commit", "-qm", "main"); sh(seed, "git", "push", "-q", "origin", "HEAD:main")
    sh(seed, "git", "checkout", "-q", "--orphan", "data"); sh(seed, "git", "rm", "-qrf", ".")
    for n, t in (("cheongyak.json", "c0"), ("issues.json", "i0"), ("trades/a.json", "t0"), ("gone.json", "g0")):
        (seed / n).parent.mkdir(parents=True, exist_ok=True); (seed / n).write_text(t)
    sh(seed, "git", "add", "-A"); sh(seed, "git", "commit", "-qm", "data0"); sh(seed, "git", "push", "-q", "origin", "data")

    # 오래 도는 작업 A 가 시작한 뒤, 빠른 작업 B 가 issues 를 바꾸고 gone 을 지워 먼저 저장한다
    A, oldA = worker(root, remote, "A")
    B, oldB = worker(root, remote, "B")
    (B / "data/issues.json").write_text("i1"); (B / "data/gone.json").unlink()
    oldB, o, _ = save(B, oldB, "B1"); assert o == "changed=true", o
    # A 는 실거래만 바꿨다 → B 가 바꾼 issues·지운 gone 은 그대로, A 의 trades 만 얹혀야 한다
    (A / "data/trades/a.json").write_text("t1"); (A / "data/trades/b.json").write_text("t2")
    oldA, o, log = save(A, oldA, "A1"); assert o == "changed=true" and "얹습니다" in log, (o, log)
    f = remote_files(root, remote, "1")
    assert f == {"cheongyak.json": "c0", "issues.json": "i1", "trades/a.json": "t1", "trades/b.json": "t2"}, f
    assert (A / "data/issues.json").read_text() == "i1" and not (A / "data/gone.json").exists()      # A 폴더도 합친 결과로
    # A 가 같은 작업 안에서 한 번 더 저장: 남의 파일을 되돌리지 않고 자기 것만
    (A / "data/cheongyak.json").write_text("c1")
    oldA, o, log = save(A, oldA, "A2"); assert o == "changed=true" and "얹습니다" not in log, (o, log)
    f = remote_files(root, remote, "2")
    assert f == {"cheongyak.json": "c1", "issues.json": "i1", "trades/a.json": "t1", "trades/b.json": "t2"}, f
    # 바뀐 게 없으면 저장하지 않는다
    _, o, _ = save(A, oldA, "A3"); assert o == "changed=false", o
    # 바로 전 것이 data-prev 에 남는다
    assert sh(root, "git", "--git-dir", str(remote), "rev-parse", "--verify", "-q", "refs/heads/data-prev")
    print("save_data 시험 통과: 겹친 저장 3번 · 덮어쓰기 없음")


if __name__ == "__main__":
    main()
