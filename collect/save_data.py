#!/usr/bin/env python3
"""수집한 data/ 폴더를 data 브랜치에 한 벌로 저장한다(이력은 남기지 않는다).

오래 도는 작업이 끝에 저장할 때, 그 사이 다른 작업(먼저 끝난 빠른 수집·동네 이슈·청약만 다시 받기)이
저장해 둔 것을 덮어쓰지 않도록 '시작할 때 받은 것(DATA_OLD)과 달라진 파일만' 지금 data 브랜치 위에 얹는다.
같은 작업 안에서 여러 번 불러도 된다(한 번 저장하면 그 커밋이 다음 저장의 기준이 된다).

  python collect/save_data.py "data: 2026-12-26 07:10"

환경 변수
  DATA_OLD        시작할 때 받은 data 브랜치 커밋. 없으면 처음 저장으로 본다
  DATA_DIR        저장할 폴더(기본 data)
  DATA_BRANCH     브랜치 이름(기본 data) · DATA_REMOTE 원격 이름(기본 origin)
  GITHUB_OUTPUT   changed=true/false 를 남긴다 · GITHUB_ENV 다음 저장의 기준(DATA_OLD)을 남긴다
"""
import os
import subprocess
import sys
import tempfile

DIR = os.environ.get("DATA_DIR") or "data"
BRANCH = os.environ.get("DATA_BRANCH") or "data"
REMOTE = os.environ.get("DATA_REMOTE") or "origin"
WHO = ["-c", "user.name=market-radar-bot",
       "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]


def git(*args, index=None, ok=(0,), data=None):
    env = dict(os.environ)
    if index:
        env["GIT_INDEX_FILE"] = index
    r = subprocess.run(["git", *args], env=env, input=data, capture_output=True)
    if r.returncode not in ok:
        raise RuntimeError("git " + " ".join(args[:3]) + " 실패: " + r.stderr.decode("utf-8", "replace")[-300:])
    return r


def out(*args, **kw):
    return git(*args, **kw).stdout.decode("utf-8", "replace").strip()


def tree_of(commit):
    return out("rev-parse", commit + "^{tree}")


def remote_head():
    """지금 원격 data 브랜치의 커밋(없으면 '')."""
    r = git("fetch", "--quiet", "--depth", "1", REMOTE, BRANCH, ok=(0, 128, 1))
    if r.returncode != 0:
        return ""
    return out("rev-parse", "FETCH_HEAD")


def changes(old_tree, new_tree):
    """old → new 사이에 달라진 파일: [(상태, 모드, 블롭, 경로)]"""
    raw = git("diff-tree", "-r", "-z", "--raw", "--no-renames", old_tree, new_tree).stdout
    parts = raw.split(b"\0")
    res = []
    for i in range(0, len(parts) - 1, 2):
        meta, path = parts[i].decode(), parts[i + 1].decode("utf-8", "surrogateescape")
        f = meta.lstrip(":").split(" ")
        res.append((f[4][0], f[1], f[3], path))
    return res


def note(key, value, var):
    path = os.environ.get(var)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{key}={value}\n")


def main():
    msg = sys.argv[1] if len(sys.argv) > 1 else "data"
    old = (os.environ.get("DATA_OLD") or "").strip()
    tmp = tempfile.mkdtemp(prefix="save-data-")
    idx = os.path.join(tmp, "index")
    wt = ["--work-tree=" + DIR]

    git(*wt, "add", "-A", ".", index=idx)
    mine = out("write-tree", index=idx)
    if not out("ls-tree", "--name-only", mine):
        print("저장할 데이터가 없습니다.")
        note("changed", "false", "GITHUB_OUTPUT")
        return 0
    if old and mine == tree_of(old):
        print("바뀐 데이터가 없습니다.")
        note("changed", "false", "GITHUB_OUTPUT")
        return 0
    diff = changes(tree_of(old), mine) if old else None

    for attempt in range(5):
        cur = remote_head()
        tree = mine
        merged = bool(cur and old and cur != old)
        if merged:                      # 그 사이 다른 작업이 저장했다 → 그 위에 내가 바꾼 파일만 얹는다
            git("read-tree", cur, index=idx)
            lines = []
            for st, mode, blob, path in diff:
                if st == "D":
                    lines.append(f"0 {'0' * 40}\t{path}\0")
                else:
                    lines.append(f"{mode} {blob}\t{path}\0")
            git("update-index", "-z", "--index-info", index=idx,
                data="".join(lines).encode("utf-8", "surrogateescape"))
            tree = out("write-tree", index=idx)
            print(f"그 사이 저장된 것이 있어 그 위에 바뀐 파일 {len(diff)}개만 얹습니다.")
        if cur and tree == tree_of(cur):
            print("바뀐 데이터가 없습니다(이미 같은 내용이 저장돼 있음).")
            note("changed", "false", "GITHUB_OUTPUT")
            note("DATA_OLD", cur, "GITHUB_ENV")
            return 0
        commit = out(*WHO, "commit-tree", tree, "-m", msg)
        if cur:                         # 바로 전 것을 한 벌 남겨 둔다(실패해도 저장은 계속)
            git("push", "--quiet", "--force", REMOTE, f"{cur}:refs/heads/{BRANCH}-prev", ok=(0, 1, 128))
        lease = [f"--force-with-lease=refs/heads/{BRANCH}:{cur}"] if cur else ["--force"]
        r = git("push", "--quiet", *lease, REMOTE, f"{commit}:refs/heads/{BRANCH}", ok=(0, 1, 128))
        if r.returncode == 0:
            if merged:                  # 폴더도 합친 결과로 맞춰 둔다(같은 작업의 다음 저장이 남의 파일을 되돌리지 않게)
                git(*wt, "checkout-index", "-a", "-f", index=idx)
                keep = set(out("ls-tree", "-r", "--name-only", "-z", tree).split("\0"))
                for root, _, files in os.walk(DIR):           # 합친 결과에 없는 파일(그 사이 지워진 것)은 폴더에서도 지운다
                    for fn in files:
                        rel = os.path.relpath(os.path.join(root, fn), DIR).replace(os.sep, "/")
                        if rel not in keep:
                            os.remove(os.path.join(root, fn))
            n = len(out("ls-tree", "-r", "--name-only", tree).splitlines())
            print(f"저장: {n}개 파일" + (f" · 바뀐 파일 {len(diff)}개" if diff is not None else ""))
            note("changed", "true", "GITHUB_OUTPUT")
            note("DATA_OLD", commit, "GITHUB_ENV")
            return 0
        print(f"저장이 겹쳤습니다. 다시 해 봅니다({attempt + 1}/5).")
    print("저장하지 못했습니다(다른 작업과 계속 겹침).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
