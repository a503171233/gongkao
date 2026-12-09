#!/bin/bash
# gongkao 云端启动包装：幂等启动 compose 双容器，前台持有进程。
# 由发布平台拉起，PORT 环境变量（3000）由 frontend 容器端口映射承接。

set -e
cd "$(dirname "$0")"

# docker daemon 兜底（沙箱休眠恢复后可能未自动拉起）
if ! docker info >/dev/null 2>&1; then
  (service docker start || dockerd >/var/log/dockerd-recover.log 2>&1 &)
  for i in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
fi

# 幂等启动/保活双容器（镜像已预先 build 好；容器自挂掉由 restart 策略自愈）
docker compose up -d

# 在线更新守护（跑在宿主机，容器重建时不受影响）：轮询数据卷触发文件执行 git 更新
UPDATER_PID=/tmp/gongkao-online-updater.pid
start_updater() {
  nohup python3 scripts/online_updater.py --daemon >> data/online_updater.log 2>&1 &
  echo $! > "$UPDATER_PID"
  echo "[online-updater] 守护已启动 pid=$(cat "$UPDATER_PID")"
}
if [ -f "$UPDATER_PID" ] && kill -0 "$(cat "$UPDATER_PID")" 2>/dev/null; then
  echo "[online-updater] 守护已在运行 pid=$(cat "$UPDATER_PID")"
else
  start_updater
fi

# 守护 watchdog：每 30s 检查守护进程，异常退出自动拉起。
# 独立于前台 logs 进程，确保长时间运行下守护不因意外崩溃而失联。
(
  while true; do
    sleep 30
    if ! [ -f "$UPDATER_PID" ] || ! kill -0 "$(cat "$UPDATER_PID" 2>/dev/null)" 2>/dev/null; then
      echo "[online-updater] 检测到守护退出，自动拉起 $(date '+%F %T')" >> data/online_updater.log
      start_updater
    fi
  done
) &
WATCHDOG_PID=$!
echo "[online-updater] watchdog 已启动 pid=$WATCHDOG_PID"

# 前台跟随容器状态，保持进程存活
docker compose logs -f --tail 5
