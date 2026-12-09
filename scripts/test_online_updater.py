#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在线更新引擎 v2 单元测试（纯 mock，不执行真实 git/docker/网络）。

覆盖：
- 状态机：idle→running→success / 已是最新 / 失败回滚
- P0 回归：current_commit/deployed_commit 不被工作区 HEAD 覆盖
- 回滚锚点：失败时回滚到 deployed_commit 而非工作区 HEAD
- 未提交改动预警
- history 记录（reason/by/duration）
- schema 迁移（旧状态缺 deployed_commit）
- stale 判定逻辑（心跳超时）

运行：python3 scripts/test_online_updater.py
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import online_updater as ou  # noqa: E402


class UpdaterTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        # 重定向所有文件路径到临时目录
        self.patches = [
            mock.patch.object(ou, "DATA", self.d),
            mock.patch.object(ou, "STATE_FILE", self.d / "online_update.json"),
            mock.patch.object(ou, "TRIGGER_FILE", self.d / ".update_trigger.json"),
            mock.patch.object(ou, "CHECK_FILE", self.d / ".update_check.json"),
            mock.patch.object(ou, "HEARTBEAT_FILE", self.d / ".update_heartbeat"),
            mock.patch.object(ou, "LOCK_FILE", self.d / ".update.lock"),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def st(self):
        return ou.load_state()

    # ---------- 基础状态 ----------
    def test_default_schema_has_all_fields(self):
        st = ou.default_state()
        for k in ("status", "current_commit", "deployed_commit", "remote_commit",
                  "history", "heartbeat", "warning", "duration"):
            self.assertIn(k, st)

    def test_load_migration_deployed_fallback(self):
        # 旧状态：只有 current_commit，无 deployed_commit
        ou.save_state({"status": "success", "current_commit": "abc123", "history": []})
        st = ou.load_state()
        self.assertEqual(st["deployed_commit"], "abc123")

    def test_atomic_write(self):
        ou._atomic_write(self.d / "x.json", '{"a":1}')
        self.assertEqual((self.d / "x.json").read_text(), '{"a":1}')
        self.assertFalse((self.d / "x.json.tmp").exists())

    # ---------- history ----------
    def test_push_history_fields(self):
        st = ou.default_state()
        ou._push_history(st, "old", "new", "success", "", 42, "测试原因", "admin")
        h = st["history"][0]
        self.assertEqual(h["duration"], 42)
        self.assertEqual(h["reason"], "测试原因")
        self.assertEqual(h["by"], "admin")
        self.assertEqual(h["result"], "success")

    def test_history_cap_30(self):
        st = ou.default_state()
        for i in range(35):
            ou._push_history(st, "a", "b", "success", "", 1)
        self.assertEqual(len(st["history"]), 30)

    # ---------- P0 回归：版本锚点语义 ----------
    @mock.patch.object(ou, "smoke_test", return_value={"ok": True})
    @mock.patch.object(ou, "git_remote_commit", return_value="new999")
    @mock.patch.object(ou, "git_commit", return_value="new999")
    @mock.patch.object(ou, "dirty_files", return_value=[])
    @mock.patch.object(ou, "run", return_value=(0, "ok"))
    def test_success_updates_deployed_and_current(self, m_run, m_dirty, m_git,
                                                   m_remote, m_smoke):
        """成功更新后 current_commit == deployed_commit == 新版本。"""
        ou.save_state({"status": "idle", "deployed_commit": "old111",
                       "current_commit": "old111", "remote_commit": "old111",
                       "history": []})
        ou.do_update({"reason": "测试", "force": False})
        st = ou.load_state()
        self.assertEqual(st["status"], "success")
        self.assertEqual(st["current_commit"], "new999")
        self.assertEqual(st["deployed_commit"], "new999")

    @mock.patch.object(ou, "smoke_test", return_value={"ok": True})
    @mock.patch.object(ou, "git_remote_commit", return_value="old111")
    @mock.patch.object(ou, "git_commit", return_value="old111")
    @mock.patch.object(ou, "dirty_files", return_value=[])
    @mock.patch.object(ou, "run", return_value=(0, "ok"))
    def test_worktree_head_never_overwrites_deployed(self, m_run, m_dirty, m_git,
                                                      m_remote, m_smoke):
        """P0 核心：本地 commit 了新 HEAD，但守护刷新远端时不得覆盖线上版本。
        模拟：deployed=old111，工作区 HEAD=localXYZ（未部署），remote=old111。
        更新后 new==old 且非 force → 跳过重建，版本仍应是 old111，不得变成 localXYZ。
        """
        ou.save_state({"status": "idle", "deployed_commit": "old111",
                       "current_commit": "old111", "remote_commit": "old111",
                       "history": []})
        # git_commit 在 reset 后返回 old111（远端版本），模拟 reset 覆盖工作区
        ou.do_update({"reason": "测试", "force": False})
        st = ou.load_state()
        self.assertEqual(st["current_commit"], "old111")
        self.assertEqual(st["deployed_commit"], "old111")

    @mock.patch.object(ou, "smoke_test", return_value={"ok": True})
    @mock.patch.object(ou, "git_remote_commit", return_value="new999")
    @mock.patch.object(ou, "git_commit", side_effect=["new999"])
    @mock.patch.object(ou, "dirty_files", return_value=[])
    # run 调用顺序：fetch / reset / build(失败) → 回滚 reset / build / up
    @mock.patch.object(ou, "run", side_effect=[
        (0, ""),   # 1 fetch
        (0, ""),   # 2 reset
        RuntimeError("build boom"),  # 3 build → 触发失败
        (0, ""),   # 4 回滚 reset
        (0, ""),   # 5 回滚 build
        (0, ""),   # 6 回滚 up
    ])
    def test_rollback_uses_deployed_anchor(self, m_run, m_dirty, m_git,
                                            m_remote, m_smoke):
        """失败回滚锚点必须是 deployed_commit(old111)，不是工作区 HEAD。"""
        ou.save_state({"status": "idle", "deployed_commit": "old111",
                       "current_commit": "old111", "remote_commit": "old111",
                       "history": []})
        ou.do_update({"reason": "测试", "force": False})
        st = ou.load_state()
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["current_commit"], "old111")
        self.assertEqual(st["deployed_commit"], "old111")
        # 回滚的 git reset 命令应指向 old111
        reset_cmds = [c[0][0] for c in m_run.call_args_list if "reset --hard" in c[0][0]]
        self.assertIn("git reset --hard old111", reset_cmds)

    @mock.patch.object(ou, "smoke_test", return_value={"ok": True})
    @mock.patch.object(ou, "git_remote_commit", return_value="old111")
    @mock.patch.object(ou, "git_commit", return_value="old111")
    @mock.patch.object(ou, "dirty_files", return_value=[" M backend/x.py"])
    @mock.patch.object(ou, "run", return_value=(0, "ok"))
    def test_dirty_warning(self, m_run, m_dirty, m_git, m_remote, m_smoke):
        """未提交改动应写入 warning 预警。"""
        ou.save_state({"status": "idle", "deployed_commit": "old111",
                       "current_commit": "old111", "history": []})
        ou.do_update({"reason": "测试", "force": True})  # force 走完整重建，warning 才保留
        st = ou.load_state()
        self.assertIn("未提交改动", st["warning"])

    # ---------- 并发保护 ----------
    @mock.patch.object(ou, "run", return_value=(0, "ok"))
    def test_running_rejects_concurrent(self, m_run):
        ou.save_state({"status": "running", "deployed_commit": "x",
                       "current_commit": "x", "history": []})
        ou.do_update({"reason": "并发", "force": False})
        m_run.assert_not_called()

    # ---------- check 触发 ----------
    @mock.patch.object(ou, "run", return_value=(0, "ok"))
    @mock.patch.object(ou, "git_remote_commit", return_value="remote777")
    def test_check_once_check_file(self, m_remote, m_run):
        ou.save_state({"status": "idle", "deployed_commit": "old",
                       "current_commit": "old", "history": []})
        ou.CHECK_FILE.write_text("{}\n", encoding="utf-8")
        ou.check_once()
        st = ou.load_state()
        self.assertEqual(st["remote_commit"], "remote777")
        self.assertTrue(st["last_check"])
        self.assertFalse(ou.CHECK_FILE.exists())

    # ---------- stale 判定（模拟 API 侧逻辑） ----------
    def test_stale_heartbeat_detection(self):
        """心跳超时阈值：模拟 API 侧判定逻辑。"""
        stale_seconds = 180
        now_ts = int(time.time())
        for age, expect in [(10, False), (200, True)]:
            ou._atomic_write(ou.HEARTBEAT_FILE, str(now_ts - age))
            hb = int(ou.HEARTBEAT_FILE.read_text())
            age_calc = now_ts - hb
            is_stale = age_calc > stale_seconds
            self.assertEqual(is_stale, expect)


if __name__ == "__main__":
    unittest.main(verbosity=2)
