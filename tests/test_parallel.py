"""并行运行器与工作区模板：分组（共享夹具整类）、最长任务优先分配、结果核对、模板隔离。"""
from __future__ import annotations

import unittest

import parallel
from helpers import Workspace


class WithFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pass

    def test_a(self):
        pass

    def test_b(self):
        pass


class Plain(unittest.TestCase):
    def test_c(self):
        pass

    def test_d(self):
        pass


class RunnerLogicTest(unittest.TestCase):
    def tests(self):
        loader = unittest.defaultTestLoader
        return parallel.flatten(loader.loadTestsFromTestCase(WithFixture)) + parallel.flatten(loader.loadTestsFromTestCase(Plain))

    def test_units_keep_shared_fixtures_together(self):
        units = parallel.make_units(self.tests())
        self.assertIn([f"{__name__}.WithFixture.test_a", f"{__name__}.WithFixture.test_b"], units)
        self.assertIn([f"{__name__}.Plain.test_c"], units)  # 无共享夹具：逐个测试分配
        self.assertIn([f"{__name__}.Plain.test_d"], units)
        self.assertTrue(parallel.has_shared_fixture(WithFixture("test_a")))
        self.assertFalse(parallel.has_shared_fixture(Plain("test_c")))

    def test_longest_first_balances_load(self):
        units = [[f"t{i}"] for i in range(6)]
        times = {"t0": 10, "t1": 9, "t2": 8, "t3": 1, "t4": 1, "t5": 1}
        buckets = parallel.plan(units, times, 2)
        loads = sorted(sum(times[i] for i in b) for b in buckets)
        self.assertEqual(loads, [13, 17])  # {10,1,1,1} 与 {9,8}：这组数据能分出的最均衡结果
        self.assertEqual(sorted(i for b in buckets for i in b), [f"t{i}" for i in range(6)])  # 不漏不重
        self.assertEqual(len(parallel.plan(units, {}, 8)), 6)  # 进程数不超过单元数；无记录时按默认估算

    def test_account_detects_missing_and_fixture_errors(self):
        expected = ["m.A.test_1", "m.A.test_2", "m.B.test_3"]
        records = [{"id": "m.B.test_3", "fixture": False}]
        self.assertEqual(parallel.account(expected, records), ["m.A.test_1", "m.A.test_2"])  # 漏跑被发现
        records.append({"id": "setUpClass (m.A)", "fixture": True})
        self.assertEqual(parallel.account(expected, records), [])  # 夹具出错：错误已记在夹具上


class StagedSelftestTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def test_staged_test_uses_exact_index_and_isolated_imports(self):
        ws = self.ws
        ws.env["PYTHONPATH"] = str(ws.root / "tests")
        ws.write("tests/test_snapshot.py", """
from pathlib import Path
import importlib.util
import unittest
class Snapshot(unittest.TestCase):
    def test_tree(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn('INDEX ONLY', (root / 'README.md').read_text())
        self.assertFalse((root / 'tests/test_untracked.py').exists())
        self.assertFalse((root / 'projects').exists())
        self.assertFalse((root / '.yinxia').exists())
        self.assertIsNone(importlib.util.find_spec('test_untracked'))
        self.assertFalse((root / '.venv').is_symlink())
        self.assertTrue((root / '.venv/bin/python').is_file())
""")
        ws.write("README.md", ws.read("README.md") + "\nINDEX ONLY\n")
        ws.git("system", "add", "--", "tests/test_snapshot.py", "README.md")
        tree = ws.git("system", "write-tree").stdout.strip()
        ws.write("README.md", "WORKTREE")
        ws.write("tests/test_snapshot.py", "raise AssertionError('WORKTREE')")
        ws.write("tests/test_untracked.py", "raise AssertionError('UNTRACKED')")
        for jobs in ("1", "2"):
            r = ws.logo("selftest", "--staged", "-j", jobs, "test_snapshot")
            self.assertIn(tree, r.stdout)
            self.assertIn("OK", r.stdout + r.stderr)
        ws.git("system", "add", "--", "README.md")
        failed = ws.logo("selftest", "--staged", "-j", "1", "test_snapshot", ok=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("INDEX ONLY", failed.stderr)
        self.assertIn("WORKTREE", ws.read("tests/test_snapshot.py"))

    def test_staged_test_rejects_symlinks(self):
        ws = self.ws
        (ws.root / "tools/alias.py").symlink_to("logo.py")
        ws.git("system", "add", "--", "tools/alias.py")
        r = ws.logo("selftest", "--staged", "test_unit", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("非普通文件", r.stderr)

    def test_staged_test_rejects_design_selector_and_changed_index(self):
        r = self.ws.logo("--repo", "default", "selftest", "--staged", "test_unit", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("只验证系统仓库", r.stderr)
        out = self.ws.py("""
import argparse
from unittest.mock import patch
with patch.object(logo, 'staged_test_copy', return_value='initial-tree'), \\
     patch.object(logo, 'run_selftests', return_value=0):
    try:
        logo.cmd_selftest(argparse.Namespace(staged=True))
    except logo.LogoError as exc:
        print(exc)
""")
        self.assertIn("暂存树发生变化", out)


class TemplateIsolationTest(unittest.TestCase):
    def test_copied_workspaces_are_independent(self):
        a, b = Workspace(), Workspace()
        self.addCleanup(a.cleanup)
        self.addCleanup(b.cleanup)
        b.logo("new", "demo")
        b.write("tools/extra.txt", "x")
        self.assertFalse((a.projects / "demo").exists())
        self.assertFalse((a.root / "tools" / "extra.txt").exists())
        c = Workspace()  # 之后复制出来的工作区仍是干净的模板
        self.addCleanup(c.cleanup)
        self.assertFalse((c.projects / "demo").exists())
        self.assertEqual(c.git("projects", "status", "--porcelain").stdout.strip(), "")
        self.assertEqual(c.git("projects", "config", "core.hooksPath").stdout.strip(), "../.githooks/projects")


if __name__ == "__main__":
    unittest.main()
