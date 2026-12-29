"""仅在临时 HOME 演练提示核查。合成规则只在单元测试进程中替代正式规则摘要。"""
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import Workspace, logo
from test_gif_check import GIF
import notice


class NoticeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, HOME=tmp.name))
        self.state = self.home / ".yinxia" / "notice.json"
        self.parser = logo.build_parser(with_notice=True)
        self.rules = self.home / "standard.json"
        rows = {"notice": ["channels", "reading", "recovery"], "sensory": ["sensory", "flash"],
                "ai": ["packaging", "ai-role.disclosure"], "ar": ["ar", "reading"]}
        fixture = {"reading": {"followups": {key: {"rules": ids} for key, ids in rows.items()}}}
        self.rules.write_bytes(json.dumps(fixture).encode())
        self.pin = hashlib.sha256(self.rules.read_bytes()).hexdigest()
        self.enterContext(patch.object(notice, "RULES_SHA256", self.pin))
        self.common = ["--task", "t2", "--asset", "icon", "--purpose", "片尾模拟界面提示",
                       "--scope", "preview", "--revision", "r2", "--ai", "--ar"]
        self.job = [*self.common, "--work", "series", "--episode", "ep02",
                    "--basis", json.dumps(notice.REFERENCE)]
        self.own = [*self.common, "--independent"]

    def call(self, expected, *args):
        parsed = self.parser.parse_args(["notice", *args])
        result = notice.run(parsed)
        self.assertEqual(result["status"], expected, result)
        return result

    def check(self, expected, *args):
        return self.call(expected, "check", *args, "--rules", str(self.rules))

    def restore(self, *job):
        token = self.call("confirm-required", "grant", *job)["expect"]
        self.call("updated", "grant", *job, "--expect", token)

    def test_initial_and_read_only_never_create_settings(self):
        self.assertIsNone(self.call("settings", "status")["default"])
        self.call("disabled", "start", *self.own)
        self.check("not-authorized", *self.job)
        self.check("not-authorized", *self.own)
        self.call("disabled", "grant", *self.job, "--disabled")
        self.assertFalse(self.state.parent.exists())

    def test_only_new_independent_tasks_use_default(self):
        self.call("updated", "default", "on")
        self.call("conflict", "start", *self.job)
        self.check("not-authorized", *self.job)
        self.check("not-authorized", *self.own)
        self.call("updated", "start", *self.own)
        self.call("not-new", "start", *self.own)
        self.call("updated", "default", "off")
        self.check("evidence", *self.own)
        self.check("not-authorized", *self.job)
        self.call("updated", "revoke", "--task", "t2")
        self.call("updated", "default", "on")
        self.call("not-new", "start", *self.own)
        self.check("not-authorized", *self.own)

    def test_no_fallback_on_legacy_unknown_or_wrong_source(self):
        self.call("updated", "default", "on")
        original = self.state.read_bytes()
        ep1 = ["ep01" if value == "ep02" else value for value in self.job[:-1]]
        self.call("legacy", "grant", *ep1, '{"id":"video-notice","version":"v0.1-draft.14","skill":"r5"}')
        self.check("unknown", *self.job[:-2])
        self.check("unknown", *ep1, '{"id":"video-notice","version":"0.2.0"}')
        self.check("invalid-reference", *ep1, '{"id":"a","id":"b"}')
        for field in ("source_commit", "manifest_sha256"):
            ref = dict(notice.REFERENCE, **{field: self.pin})
            self.call("wrong-source", "grant", *self.job[:-1], json.dumps(ref))
        self.assertEqual(original, self.state.read_bytes())

    def test_commission_needs_exact_current_grant_and_rules(self):
        self.call("updated", "grant", *self.job)
        saved = self.state.stat()
        self.assertEqual(saved.st_mode & 0o777, 0o600)
        self.call("unchanged", "grant", *self.job)
        self.check("disabled", *self.job, "--disabled")
        first = self.check("evidence", *self.job)
        self.assertEqual(first, self.check("evidence", *self.job))
        self.assertEqual(first["standard"], notice.REFERENCE)
        self.assertEqual(first["rules_sha256"], self.pin)
        self.assertNotIn(str(self.home), json.dumps(first))
        self.assertIn("未验文件", first["file_check"])
        self.assertEqual(first["review_required"]["ai"]["rules"], ["packaging", "ai-role.disclosure"])
        self.assertIn("ar", first["review_required"])
        for old, new in (("series", "other"), ("ep02", "ep03"), ("icon", "other"),
                         ("preview", "delivery"), ("r2", "r3"), ("片尾模拟界面提示", "片头提示")):
            changed = [new if value == old else value for value in self.job]
            self.check("not-authorized", *changed)
            self.call("conflict", "grant", *changed)
        self.rules.write_bytes(self.rules.read_bytes() + b" ")
        self.check("wrong-source", *self.job)
        self.assertTrue(os.path.samestat(saved, self.state.stat()))
        self.assertEqual(saved.st_mtime_ns, self.state.stat().st_mtime_ns)

    def test_changed_use_needs_new_evidence(self):
        self.call("updated", "grant", *self.job)
        a = self.check("evidence", *self.job)
        changed = ["片头" if s == "片尾模拟界面提示" else s for s in self.job]
        self.call("updated", "revoke", "--task", "t2")
        self.restore(*changed)
        b = self.check("evidence", *changed)
        self.assertNotEqual(a["subject"]["purpose_sha256"], b["subject"]["purpose_sha256"])
        self.check("not-authorized", *self.job)

    def test_revoke_and_regrant_during_check_discard_old_result(self):
        self.call("updated", "grant", *self.job)
        review = notice._review

        def interrupt(args, subject, still_authorized):
            result = review(args, subject, still_authorized)
            self.call("updated", "revoke", "--task", "t2")
            self.restore(*self.job)
            return result

        with patch.object(notice, "_review", interrupt):
            self.assertEqual(self.check("not-authorized", *self.job), {"status": "not-authorized"})

    def test_file_digest_dimensions_and_scope_do_not_transfer(self):
        gif = self.home / "intro.gif"
        gif.write_bytes(GIF)
        digest = hashlib.sha256(GIF).hexdigest()
        job = [*self.job, "--sha256", digest, "--width", "3", "--height", "2"]
        self.call("updated", "grant", *job)
        self.check("incomplete", *job)
        a = self.check("evidence", *job, "--file", str(gif))
        self.assertEqual(a["gif"]["sha256"], digest)
        self.assertEqual(a["gif"]["status"], "pass")
        other = job[:-1] + ["5"]
        self.check("not-authorized", *other, "--file", str(gif))
        self.call("updated", "revoke", "--task", "t2")
        self.restore(*other)
        self.check("mismatch", *other, "--file", str(gif))
        gif.write_bytes(GIF.replace(b"89a", b"87a"))
        self.check("wrong-file", *other, "--file", str(gif))

    def test_queued_grant_cannot_undo_revocation(self):
        self.call("updated", "grant", *self.job)
        lock = notice.fcntl.flock

        def delayed(fd, mode):
            with patch.object(notice.fcntl, "flock", lock):
                self.call("updated", "revoke", "--task", "t2")
            lock(fd, mode)

        with patch.object(notice.fcntl, "flock", delayed):
            self.call("stale", "grant", *self.job)
        self.check("not-authorized", *self.job)
        token = self.call("confirm-required", "grant", *self.job)["expect"]
        changed = ["ep03" if x == "ep02" else x for x in self.job]
        self.call("stale", "grant", *changed, "--expect", token)
        with patch.object(notice.fcntl, "flock", delayed):
            self.call("stale", "grant", *self.job, "--expect", token)
        self.call("stale", "grant", *self.job, "--expect", token)
        self.check("not-authorized", *self.job)
        self.restore(*self.job)
        self.check("evidence", *self.job)

    def test_revocation_after_rules_stops_before_gif_read(self):
        gif = self.home / "intro.gif"
        gif.write_bytes(GIF)
        job = [*self.job, "--sha256", hashlib.sha256(GIF).hexdigest(), "--width", "3", "--height", "2"]
        self.call("updated", "grant", *job)
        snapshot = notice.gif_check._snapshot

        def read_rules(path):
            self.assertEqual(path, self.rules)
            raw = snapshot(path)
            self.call("updated", "revoke", "--task", "t2")
            return raw

        with patch.object(notice.gif_check, "_snapshot", read_rules), patch.object(notice.gif_check, "verify") as verify:
            self.check("not-authorized", *job, "--file", str(gif))
            verify.assert_not_called()

    def test_revocation_during_each_settings_read_stops_the_check(self):
        gif = self.home / "intro.gif"
        gif.write_bytes(GIF)
        file_id = notice._file_id
        for when in (1, 2, 3):
            with self.subTest(when=when):
                task = f"task-{when}"
                job = ["--task", task, *self.job[2:], "--sha256", hashlib.sha256(GIF).hexdigest(),
                       "--width", "3", "--height", "2"]
                self.call("updated", "grant", *job)
                reads = 0

                def interrupt(stream):
                    nonlocal reads
                    reads += 1
                    if reads == when:
                        with patch.object(notice, "_file_id", file_id):
                            self.call("updated", "revoke", "--task", task)
                    return file_id(stream)

                with patch.object(notice, "_file_id", interrupt), patch.object(
                        notice.gif_check, "_snapshot", wraps=notice.gif_check._snapshot) as snapshot:
                    result = self.check("not-authorized", *job, "--file", str(gif))
                self.assertEqual(result, {"status": "not-authorized"})
                self.assertEqual([c.args[0] for c in snapshot.call_args_list], [self.rules, gif][:when - 1])
                self.check("not-authorized", *job, "--file", str(gif))

    def test_changed_settings_do_not_become_an_empty_grant_list(self):
        file_id = notice._file_id
        for change in ("delete", "rewrite"):
            with self.subTest(change=change):
                self.call("updated", "default", "on")

                def interrupt(stream):
                    if change == "delete":
                        self.state.unlink()
                    else:
                        self.state.write_bytes(self.state.read_bytes() + b" ")
                    return file_id(stream)

                with patch.object(notice, "_file_id", interrupt):
                    self.call("stale", "grant", *self.job)
                self.assertEqual(self.state.exists(), change != "delete")
                self.check("not-authorized", *self.job)

    def test_special_settings_file_never_blocks_or_gets_replaced(self):
        self.state.parent.mkdir()
        os.mkfifo(self.state)
        for args in (("status",), ("revoke", "--task", "t2")):
            proc = subprocess.run([str(logo.ROOT / "logo"), "notice", *args], capture_output=True,
                                  timeout=10, text=True)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "unverified")
            self.assertTrue(self.state.is_fifo())

    def test_independent_restore_needs_original_reference(self):
        self.call("updated", "default", "on")
        self.call("updated", "start", *self.own)
        self.call("updated", "revoke", "--task", "t2")
        self.call("unknown", "grant", *self.own)
        self.call("wrong-source", "grant", *self.own, "--basis",
                  json.dumps(dict(notice.REFERENCE, manifest_sha256=self.pin)))
        self.restore(*self.own, "--basis", json.dumps(notice.REFERENCE))
        self.check("evidence", *self.own)

    def test_other_home_retains_preference_only(self):
        self.call("updated", "default", "on")
        self.call("updated", "grant", *self.job)
        self.call("updated", "revoke", "--task", "old")
        copy = self.home / "another"
        pref = copy / ".yinxia" / "notice.json"
        pref.parent.mkdir(parents=True)
        pref.write_bytes(self.state.read_bytes())
        new = ["new" if v == "t2" else v for v in self.own]
        old = ["old" if v == "t2" else v for v in self.own]
        with patch.dict(os.environ, HOME=str(copy)):
            status = self.call("settings", "status")
            self.assertEqual(status["default"], notice.REFERENCE)
            self.assertFalse(status["can_start"])
            self.check("not-authorized", *self.job)
            self.call("disabled", "start", *new)
            self.call("updated", "default", "on")
            self.call("not-new", "start", *old)
            self.call("updated", "start", *new)
            self.check("not-authorized", *self.job)
            self.restore(*self.job)
            self.check("evidence", *self.job)
        self.check("evidence", *self.job)
        self.check("not-authorized", *new)

    def test_legacy_grants_need_individual_confirmation(self):
        self.call("updated", "grant", *self.job)
        key = notice._digest("t2")
        old = json.loads(self.state.read_bytes())["grants"][key].rsplit(":", 1)[0]
        legacy = {"default": notice.REFERENCE, "grants": {key: old, notice._digest("old"): None}}
        self.state.write_text(json.dumps(legacy))
        before = self.state.read_bytes()
        self.assertFalse(self.call("settings", "status")["can_start"])
        self.check("not-authorized", *self.job)
        self.call("confirm-required", "grant", *self.job)
        self.assertEqual(before, self.state.read_bytes())
        self.call("updated", "default", "on")
        self.check("not-authorized", *self.job)
        self.restore(*self.job)
        self.check("evidence", *self.job)
        self.call("not-new", "start", *["old" if v == "t2" else v for v in self.own])

    def test_restored_copy_does_not_undo_revocation(self):
        self.call("updated", "default", "on")
        self.call("updated", "grant", *self.job)
        copy = self.state.with_suffix(".backup")
        copy.write_bytes(self.state.read_bytes())
        self.call("updated", "revoke", "--task", "t2")
        token = self.call("confirm-required", "grant", *self.job)["expect"]
        copy.replace(self.state)
        self.assertFalse(self.call("settings", "status")["can_start"])
        self.check("not-authorized", *self.job)
        self.call("stale", "grant", *self.job, "--expect", token)
        self.restore(*self.job)
        self.check("evidence", *self.job)

    def test_cli_no_design_repo_no_authority_from_input(self):
        ws = Workspace(setup=False)
        self.addCleanup(ws.cleanup)
        ws.env["HOME"] = str(self.home)
        ws.write(".yinxia/repositories.toml", "[broken")
        ws.write(".cache", "不可用")
        cmd = ["notice", "check", *self.job, "--rules", str(self.rules)]
        self.assertEqual(json.loads(ws.logo(*cmd, ok=False).stdout)["status"], "not-authorized")
        self.assertFalse(self.state.exists())
        ws.logo("notice", "grant", *self.job)
        # CLI 子进程仅接受正式规则。上面的单元测试替身和伪造的委托权限均不生效。
        self.assertEqual(json.loads(ws.logo(*cmd, ok=False).stdout)["status"], "wrong-source")
        fake = [*self.job[:-1], json.dumps(dict(notice.REFERENCE, execute=True))]
        self.assertEqual(json.loads(ws.logo("notice", "grant", *fake, ok=False).stdout)["status"], "wrong-source")
        ws.logo("notice", "revoke", "--task", "t2")
        self.assertEqual(json.loads(ws.logo(*cmd, ok=False).stdout)["status"], "not-authorized")
        prompt = ws.logo("notice", "grant", *self.job, ok=False)
        self.assertEqual(prompt.returncode, 2)
        self.assertEqual(json.loads(prompt.stdout)["status"], "confirm-required")
        regrant = ["notice", "grant", *self.job, "--expect", json.loads(prompt.stdout)["expect"]]
        self.assertEqual(json.loads(ws.logo(*regrant).stdout)["status"], "updated")
        self.assertEqual(json.loads(ws.logo(*regrant, ok=False).stdout)["status"], "stale")
        self.assertEqual(json.loads(ws.logo(*cmd, ok=False).stdout)["status"], "wrong-source")
        self.state.write_text("invalid", encoding="utf-8")
        self.assertEqual(json.loads(ws.logo(*cmd, ok=False).stdout)["status"], "unverified")
        self.assertEqual(self.state.read_text(), "invalid")
        self.assertFalse(ws.projects.exists())

    def test_ordinary_logo_motion_and_gif_skip_notice_even_with_default_on(self):
        ws = Workspace(setup=False)
        self.addCleanup(ws.cleanup)
        ws.env["HOME"] = str(self.home)
        ws.git("system", "init", "-q", "-b", "main", "projects")
        ws.logo("notice", "default", "on")
        gif = self.home / "ordinary.gif"
        gif.write_bytes(GIF)
        # 临时副本只要导入专项模块就报错，同时防止从其他入口直接读取用户设置。
        ws.write("tools/notice.py", 'raise AssertionError("普通设计不应调用专项")\n')
        ws.write("tools/sitecustomize.py", """import sys
def audit(event, args):
    if event == "open" and str(args[0]).rsplit("/", 1)[-1] == "notice.json":
        raise AssertionError("普通工作不应读写专项设置")
sys.addaudithook(audit)
""")
        ws.env["PYTHONPATH"] = str(ws.root / "tools")
        for slug in ("intro", "outro"):
            if slug == "outro":
                self.state.write_text("invalid", encoding="utf-8")
            before = self.state.read_bytes()
            ws.logo("new", slug, "--name", "普通片头片尾标志")
            ws.logo("motion", "rules")
            run = ws.logo("verify-gif", str(gif), "--width", "3", "--height", "2")
            self.assertEqual(json.loads(run.stdout)["status"], "pass")
            self.assertEqual(self.state.read_bytes(), before)
