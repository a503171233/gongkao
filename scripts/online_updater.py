#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在线更新守护（宿主机侧，独立于 docker 容器运行）。

设计要点：
- 更新会重建 backend 容器，故执行者必须跑在宿主机，不能被自己更新掉。
- 与容器内 API 通过数据卷 ./data 通信：
    * 触发文件 data/.update_trigger.json  —— API 写，守护读后删除
    * 检查文件 data/.update_check.json    —— API 写，守护读后删除（仅刷新远端版本）
    * 心跳文件 data/.update_heartbeat     —— 守护每轮写，API 据此判定守护存活
    * 状态文件 data/online_update.json    —— 守护写，API/前端读
- 版本语义（关键）：
    * deployed_commit = 上次"成功部署并冒烟通过"的版本（唯一回滚锚点）
    * current_commit  = 对外展示的线上版本 = deployed_commit
    * remote_commit   = 远端 origin/<branch> 最新提交
    守护循环只刷新 remote_commit，绝不用工作区 HEAD 覆盖 current_commit
    （否则本地 commit 未部署时会被误判为"已是最新"，见 P0 修复）。
- 流程：fetch → 记录锚点 → reset --hard origin/<branch> → build → up → 冒烟
        → 成功更新锚点 / 失败回滚到锚点。
- 单实例：flock 锁 data/.update.lock；心跳超时由 API 侧判定 stale 允许重试。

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
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent
DATA = PROJ / "data"
STATE_FILE = DATA / "online_update.json"
TRIGGER_FILE = DATA / ".update_trigger.json"
CHECK_FILE = DATA / ".update_check.json"
HEARTBEAT_FILE = DATA / ".update_heartbeat"
LOCK_FILE = DATA / ".update.lock"
DAEMON_LOCK_FILE = DATA / ".updater.daemon.lock"

POLL_INTERVAL = 3          # 秒
REFRESH_EVERY = 10         # 每 N 轮刷新一次远端版本（约 30s）
BRANCH = os.environ.get("UPDATE_BRANCH", "master")
SMOKE_PORT = int(os.environ.get("UPDATE_SMOKE_PORT", "3000"))
# 服务器可能用独立 compose 文件（如端口 3100 的 docker-compose.local.yml）
COMPOSE_FILE = os.environ.get("UPDATE_COMPOSE_FILE", "").strip()
COMPOSE = "docker compose" + (f" -f {COMPOSE_FILE}" if COMPOSE_FILE else "")
# 构建器：compose（默认，带 bake/buildkit）或 docker（逐镜像 docker build）。
# 部分服务器缺少 buildx，compose build 会卡在导出层；可切 docker 逐镜像构建。
BUILDER = os.environ.get("UPDATE_BUILDER", "compose").strip().lower()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    # 唯一临时名：多实例/多线程同时写同一目标时互不覆盖。
    # 历史缺陷：固定 <name>.tmp 在并发守护下会被彼此 replace 掉，
    # 启动阶段 beat() 直接抛 FileNotFoundError → watchdog 反复拉起形成崩溃循环。
    tmp = path.with_name(
        f"{path.name}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _acquire_daemon_lock():
    """守护单实例锁（与更新互斥锁 .update.lock 分开，避免自锁）。

    返回持有锁的文件对象；已有实例在跑时返回 None。
    """
    DAEMON_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lf = open(DAEMON_LOCK_FILE, "a+")
    try:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lf.close()
        return None
    lf.seek(0)
    lf.truncate()
    lf.write(str(os.getpid()))
    lf.flush()
    return lf


def beat():
    """写心跳时间戳（epoch 秒），供 API 侧判定守护存活。"""
    _atomic_write(HEARTBEAT_FILE, str(int(time.time())))


_HB_STOP = threading.Event()


def _heartbeat_loop():
    """独立心跳线程：即使 do_update 长时间阻塞，心跳也持续，避免误判假死。"""
    while not _HB_STOP.is_set():
        try:
            beat()
        except Exception:
            pass
        _HB_STOP.wait(POLL_INTERVAL)


def start_heartbeat():
    t = threading.Thread(target=_heartbeat_loop, name="hb", daemon=True)
    t.start()
    return t


def default_state():
    return {"status": "idle", "stage": "", "progress": 0, "message": "",
            "error": "", "current_commit": "", "deployed_commit": "",
            "remote_commit": "", "target_commit": "",
            "history": [], "updated_at": "", "heartbeat": 0,
            "last_check": "", "duration": 0, "warning": ""}


def load_state():
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        # schema 迁移：旧版状态缺字段时补齐，deployed_commit 兜底 = current_commit
        base = default_state()
        for k, v in base.items():
            st.setdefault(k, v)
        if not st.get("deployed_commit") and st.get("current_commit"):
            st["deployed_commit"] = st["current_commit"]
        return st
    except Exception:
        return default_state()


def save_state(st, with_beat=False):
    st["updated_at"] = now()
    if with_beat:
        st["heartbeat"] = int(time.time())
    _atomic_write(STATE_FILE, json.dumps(st, ensure_ascii=False, indent=2))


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


def dirty_files():
    """返回未提交改动列表（更新会 reset --hard 丢弃它们，需预警）。"""
    rc, out = run("git status --porcelain", check=False)
    if rc != 0:
        return []
    return [ln for ln in out.splitlines() if ln.strip()]


def smoke_test():
    """冒烟：容器 up + 核心端点 200。任一失败抛异常。"""
    import urllib.request
    base = f"http://127.0.0.1:{SMOKE_PORT}"
    # 等服务起来（最多 60s）
    for _ in range(30):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=3)
            break
        except Exception:
            time.sleep(2)
    endpoints = ["/api/health", "/api/teachers", "/"]
    results = {}
    for ep in endpoints:
        last = None
        for _ in range(3):
            try:
                resp = urllib.request.urlopen(base + ep, timeout=8)
                results[ep] = resp.status
                if resp.status != 200:
                    last = RuntimeError(f"冒烟失败 {ep} → {resp.status}")
                else:
                    last = None
                    break
            except Exception as e:
                last = e
            time.sleep(2)
        if last:
            raise last
    return results


def build_images():
    """构建前后端镜像。compose 构建器失败时建议切 UPDATE_BUILDER=docker。"""
    if BUILDER == "docker":
        run("DOCKER_BUILDKIT=0 docker build -t gongkao-backend:latest backend", timeout=2400)
        run("DOCKER_BUILDKIT=0 docker build -t gongkao-frontend:latest frontend", timeout=2400)
    else:
        build_images()


def _push_history(st, old, new, result, error, duration=0, reason="", by=""):
    hist = st.setdefault("history", [])
    ent = {"from": old, "to": new, "result": result, "error": error,
           "time": now(), "duration": duration, "reason": reason[:80], "by": by}
    hist.insert(0, ent)
    del hist[30:]


def refresh_remote():
    """轻量刷新远端版本（供 check 触发 / 定期刷新），不做重建。"""
    st = load_state()
    st["last_check"] = now()
    save_state(st, with_beat=True)
    beat()
    rc, out = run(f"git fetch origin {BRANCH}", check=False, timeout=300)
    if rc != 0:
        st = load_state()
        st["error"] = f"检查远端失败：{out[-200:]}"
        save_state(st, with_beat=True)
        return
    remote = git_remote_commit()
    st = load_state()
    st["remote_commit"] = remote
    st["last_check"] = now()
    save_state(st, with_beat=True)
    beat()
    print(f"[{now()}] 检查远端版本 → {remote}", flush=True)


def do_update(trigger):
    """执行一次更新。返回 None；状态全程写入 state 文件。"""
    st = load_state()
    if st.get("status") == "running":
        return  # 并发保护（双层：API 检查 + 本处 + flock）
    # 回滚锚点：只认"上次成功部署版本"，绝不取工作区 HEAD
    old = st.get("deployed_commit") or git_commit()
    target = trigger.get("target_commit") or ""
    force = bool(trigger.get("force"))
    reason = trigger.get("reason") or "管理端触发"
    by = trigger.get("requested_by") or "未知"
    started = time.time()

    # 未提交改动预警（会被 reset --hard 丢弃）
    dirty = dirty_files()
    warn = ""
    if dirty:
        warn = f"检测到 {len(dirty)} 个未提交改动，重置到远端时将被丢弃"
        print(f"[{now()}] ⚠ {warn}", flush=True)

    st.update(status="running", stage="拉取远端代码", progress=5,
              message=f"{reason} · 由 {old or '未知'} 更新", current_commit=old,
              deployed_commit=old, target_commit=target, error="", warning=warn,
              duration=0)
    save_state(st, with_beat=True)
    beat()

    try:
        # 1. fetch
        run(f"git fetch origin {BRANCH}", timeout=300)
        remote = git_remote_commit()
        st.update(stage="拉取远端代码", progress=15, target_commit=remote)
        save_state(st, with_beat=True)

        # 2. reset 到远端最新（数据卷 ./data 不受影响）
        run(f"git reset --hard origin/{BRANCH}")
        new = git_commit()
        st.update(stage="切换到新版本", progress=30, message=f"{old} → {new}",
                  target_commit=new)
        save_state(st, with_beat=True)

        if new == old and not force:
            dur = int(time.time() - started)
            st.update(status="success", stage="已是最新版本", progress=100,
                      message=f"当前已是最新版本 {new}（未重建）",
                      remote_commit=remote, duration=dur, warning="")
            _push_history(st, old, new, "success", "已是最新", dur, reason, by)
            save_state(st, with_beat=True)
            beat()
            return

        # 3. build + up
        st.update(stage="构建镜像", progress=50)
        save_state(st, with_beat=True)
        run(f"{COMPOSE} build backend frontend", timeout=2400)

        st.update(stage="重启服务", progress=70)
        save_state(st, with_beat=True)
        run(f"{COMPOSE} up -d", timeout=600)

        # 4. 冒烟
        st.update(stage="冒烟验证", progress=88)
        save_state(st, with_beat=True)
        smoke_test()

        dur = int(time.time() - started)
        st.update(status="success", stage="完成", progress=100,
                  message=f"更新成功：{old or '?'} → {new}",
                  current_commit=new, deployed_commit=new, remote_commit=remote,
                  duration=dur, warning=warn)  # 保留未提交改动预警，告知用户改动已被丢弃
        _push_history(st, old, new, "success", "", dur, reason, by)
        save_state(st, with_beat=True)
        beat()
        print(f"[{now()}] 更新成功 {old}→{new}（{dur}s）", flush=True)

    except Exception as e:
        err = str(e)[:500]
        traceback.print_exc()
        # 回滚到锚点（上次成功部署版本），而非工作区 HEAD
        st.update(stage="更新失败，回滚中", progress=95, error=err)
        save_state(st, with_beat=True)
        rollback_ok = False
        rb_err = ""
        if old:
            try:
                run(f"git reset --hard {old}")
                build_images()
                run(f"{COMPOSE} up -d", timeout=600)
                smoke_test()
                rollback_ok = True
            except Exception as re:
                rb_err = str(re)[:300]
        dur = int(time.time() - started)
        final_msg = f"更新失败：{err}" + ("；已回滚到旧版本" if rollback_ok else "；回滚失败，需人工介入")
        st.update(status="failed",
                  stage="已回滚" if rollback_ok else "回滚失败（需人工介入）",
                  progress=100, message=final_msg,
                  current_commit=old if rollback_ok else git_commit(),
                  deployed_commit=old if rollback_ok else st.get("deployed_commit", ""),
                  duration=dur,
                  error=err + (f"；回滚异常: {rb_err}" if rb_err else ""))
        _push_history(st, old, remote if 'remote' in dir() else (target or new or ""),
                      "failed", err, dur, reason, by)
        save_state(st, with_beat=True)
        beat()
        print(f"[{now()}] 更新失败并回滚: {err}", flush=True)


def check_once():
    """处理触发/检查文件（共用 flock）。返回是否处理了任一文件。"""
    if not TRIGGER_FILE.exists() and not CHECK_FILE.exists():
        return False
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False  # 另一个守护正在更新
        acted = False
        # 更新触发优先于检查
        if TRIGGER_FILE.exists():
            try:
                trig = json.loads(TRIGGER_FILE.read_text(encoding="utf-8"))
                TRIGGER_FILE.unlink(missing_ok=True)
                do_update(trig)
                acted = True
            except Exception:
                TRIGGER_FILE.unlink(missing_ok=True)
                traceback.print_exc()
        if CHECK_FILE.exists():
            try:
                CHECK_FILE.unlink(missing_ok=True)
                refresh_remote()
                acted = True
            except Exception:
                traceback.print_exc()
        fcntl.flock(lf, fcntl.LOCK_UN)
    return acted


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

    # 守护单实例：重复启动（watchdog + 手动）直接退出，避免多实例互相覆盖心跳
    _lock = _acquire_daemon_lock()
    if _lock is None:
        print(f"[{now()}] 已有更新守护实例在运行，本次启动退出", flush=True)
        return

    start_heartbeat()
    # 首次启动：若状态空，用工作区 HEAD 初始化锚点（仅此一次合理）
    st = load_state()
    if not st.get("deployed_commit"):
        cur = git_commit()
        st.update(deployed_commit=cur, current_commit=cur)
        save_state(st, with_beat=True)
    try:
        beat()
    except Exception:  # noqa: BLE001  心跳失败不应导致守护启动即崩
        traceback.print_exc()
    print(f"[{now()}] 在线更新守护启动（分支={BRANCH}, 间隔={POLL_INTERVAL}s, "
          f"线上版本={st['deployed_commit']}）", flush=True)

    def stop(sig, frame):
        print(f"[{now()}] 守护退出", flush=True)
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    loop = 0
    while True:
        try:
            beat()
            check_once()
            # 定期刷新远端版本（仅 remote_commit，不碰 current/deployed）
            if loop % REFRESH_EVERY == 0:
                st = load_state()
                if st.get("status") != "running":
                    st["remote_commit"] = git_remote_commit()
                    save_state(st, with_beat=True)
        except Exception:
            traceback.print_exc()
        loop += 1
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
