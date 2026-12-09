#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在线更新守护（宿主机侧，独立于 docker 容器运行）。

设计要点：
- 更新会重建 backend 容器，故执行者必须跑在宿主机，不能被自己更新掉。
- 与容器内 API 通过数据卷 ./data 通信：
    * 触发文件 data/.update_trigger.json  —— API 写，守护读后删除
    * 状态文件 data/online_update.json     —— 守护写，API/前端读
- 流程：git fetch → 记录旧 commit → reset --hard origin/master →
        docker compose build → up -d → 冒烟 → 成功提交版本 / 失败回滚。
- 单实例：文件锁 data/.update.lock（flock），防并发触发。

用法：
  python3 scripts/online_updater.py --once     # 检查一次触发并执行（供手动/测试）
  python3 scripts/online_updater.py --daemon   # 常驻轮询（start-cloud.sh 拉起）
  python3 scripts/online_updater.py --status   # 打印当前状态
"""
import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
DATA = PROJ / "data"
STATE_FILE = DATA / "online_update.json"
TRIGGER_FILE = DATA / ".update_trigger.json"
LOCK_FILE = DATA / ".update.lock"

POLL_INTERVAL = 3  # 秒
BRANCH = os.environ.get("UPDATE_BRANCH", "master")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"status": "idle", "stage": "", "progress": 0, "message": "",
                "current_commit": "", "target_commit": "", "history": [],
                "updated_at": ""}


def save_state(st):
    st["updated_at"] = now()
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)


def run(cmd, timeout=1800, check=True):
    """在宿主机项目根目录执行命令，返回 (rc, 合并输出末2000字)。"""
    p = subprocess.run(cmd, cwd=str(PROJ), shell=True, capture_output=True,
                       text=True, timeout=timeout)
    out = (p.stdout or "") + (p.stderr or "")
    if check and p.returncode != 0:
        raise RuntimeError(f"命令失败(rc={p.returncode}): {cmd}\n{out[-1200:]}")
    return p.returncode, out[-2000:]


def git_commit():
    rc, out = run("git rev-parse --short HEAD", check=False)
    return out.strip().splitlines()[-1] if rc == 0 else ""


def git_remote_commit():
    rc, out = run(f"git rev-parse --short origin/{BRANCH}", check=False)
    return out.strip().splitlines()[-1] if rc == 0 else ""


def smoke_test():
    """冒烟：容器 up + 核心端点 200。任一失败抛异常。"""
    import urllib.request
    endpoints = ["/api/health", "/api/teachers", "/"]
    for i in range(30):
        try:
            urllib.request.urlopen("http://127.0.0.1:3000/api/health", timeout=3)
            break
        except Exception:
            time.sleep(2)
    for ep in endpoints:
        resp = urllib.request.urlopen("http://127.0.0.1:3000" + ep, timeout=8)
        if resp.status != 200:
            raise RuntimeError(f"冒烟失败 {ep} → {resp.status}")
    return True


def do_update(trigger):
    st = load_state()
    # 并发保护：已在 running 直接拒绝
    if st.get("status") == "running":
        return
    old = git_commit()
    target = trigger.get("target_commit") or ""
    remote = target  # fetch 成功后会被刷新
    reason = trigger.get("reason") or "管理端触发"
    st.update(status="running", stage="拉取远端代码", progress=5,
              message=f"{reason} · 由 {old or '未知'} 更新", current_commit=old,
              target_commit=target, error="")
    save_state(st)

    try:
        # 1. fetch
        run(f"git fetch origin {BRANCH}")
        remote = git_remote_commit()
        st.update(stage="拉取远端代码", progress=15, target_commit=remote)
        save_state(st)

        # 2. reset 到远端最新（数据卷 ./data 不受影响）
        run(f"git reset --hard origin/{BRANCH}")
        new = git_commit()
        st.update(stage="切换到新版本", progress=30, message=f"{old} → {new}",
                  target_commit=new)
        save_state(st)

        if new == old and not trigger.get("force"):
            st.update(status="success", stage="已是最新版本", progress=100,
                      message=f"当前已是最新版本 {new}（未重建）")
            _push_history(st, old, new, "success", "已是最新")
            save_state(st)
            return

        # 3. build + up
        st.update(stage="构建镜像", progress=50)
        save_state(st)
        run("docker compose build backend frontend", timeout=2400)

        st.update(stage="重启服务", progress=70)
        save_state(st)
        run("docker compose up -d", timeout=600)

        # 4. 冒烟
        st.update(stage="冒烟验证", progress=88)
        save_state(st)
        smoke_test()

        st.update(status="success", stage="完成", progress=100,
                  message=f"更新成功：{old or '?'} → {new}",
                  current_commit=new)
        _push_history(st, old, new, "success", "")
        save_state(st)
        print(f"[{now()}] 更新成功 {old}→{new}", flush=True)

    except Exception as e:
        err = str(e)[:500]
        traceback.print_exc()
        # 回滚：切回旧 commit 并重建
        st.update(stage="更新失败，回滚中", progress=95, error=err)
        save_state(st)
        rollback_ok = False
        if old:
            try:
                run(f"git reset --hard {old}")
                run("docker compose build backend frontend", timeout=2400)
                run("docker compose up -d", timeout=600)
                smoke_test()
                rollback_ok = True
            except Exception:
                pass
        st.update(status="failed",
                  stage="已回滚" if rollback_ok else "回滚失败（需人工介入）",
                  progress=100,
                  message=f"更新失败：{err}" + ("；已回滚到旧版本" if rollback_ok else ""),
                  current_commit=old if rollback_ok else git_commit())
        _push_history(st, old, remote or target, "failed", err)
        save_state(st)
        print(f"[{now()}] 更新失败并回滚: {err}", flush=True)


def _push_history(st, old, new, result, error):
    hist = st.setdefault("history", [])
    hist.insert(0, {"from": old, "to": new, "result": result,
                    "error": error, "time": now()})
    del hist[30:]


def check_once():
    if not TRIGGER_FILE.exists():
        return False
    try:
        trig = json.loads(TRIGGER_FILE.read_text(encoding="utf-8"))
    except Exception:
        TRIGGER_FILE.unlink(missing_ok=True)
        return False
    # 单实例文件锁：拿到锁才执行
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False  # 另一个守护正在更新
        TRIGGER_FILE.unlink(missing_ok=True)
        try:
            do_update(trig)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--daemon", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    if args.status:
        print(json.dumps(load_state(), ensure_ascii=False, indent=2))
        return
    if args.once:
        check_once()
        return

    # 首次启动填充当前版本，供前端首屏展示
    st = load_state()
    if not st.get("current_commit"):
        st["current_commit"] = git_commit()
        save_state(st)
    print(f"[{now()}] 在线更新守护启动（分支={BRANCH}, 间隔={POLL_INTERVAL}s, 当前版本={st['current_commit']}）", flush=True)

    def stop(sig, frame):
        print(f"[{now()}] 守护退出", flush=True)
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    loop = 0
    while True:
        try:
            check_once()
            # 每 10 轮刷新版本信息（本地 commit + 远端 commit），供前端对比
            if loop % 10 == 0:
                st = load_state()
                if st.get("status") != "running":
                    st["current_commit"] = git_commit()
                    st["remote_commit"] = git_remote_commit()
                    save_state(st)
        except Exception:
            traceback.print_exc()
        loop += 1
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
