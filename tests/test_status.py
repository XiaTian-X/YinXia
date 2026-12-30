"""./logo status：新会话的 Agent 据此知道各项目做到哪、下一步做什么（只读、不渲染、结论与 check 一致）。"""
from __future__ import annotations

import hashlib
import json
import unittest

from helpers import HAS_RENDER, Workspace, fill_doc
from test_series import SeriesBase


def todo(ws: Workspace, slug: str) -> list[dict]:
    data = json.loads(ws.logo("status", slug, "--json").stdout)
    return data["projects"][0]["todo"]


def texts(items: list[dict]) -> str:
    return "\n".join(f"[{t['kind']}] {t['text']}" for t in items)


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def test_help_and_limited_status_respect_the_reading_scope(self):
        ws = self.ws
        bad = ws.write(".yinxia/repositories.toml", "[x")
        for args in (("motion", "--help"), ("--repo", "unknown", "assets", "show", "-h"),
                     ("import", "--help"), ("series", "compare", "--help")):
            self.assertIn("usage:", ws.logo(*args).stdout)
        self.assertNotEqual(ws.logo("status", ok=False).returncode, 0)
        bad.unlink()
        ws.new_project("other")
        ws.logo("series", "new", "team", "--name", "组合", "--architecture", "independent")
        ws.logo("new", "part", "--series", "team", "--role", "sub")
        ws.write("inbox/part/new.svg", "<svg/>")
        report = ws.py("""
from pathlib import Path
def audit(event, args):
    if event == "open" and isinstance(args[0], str):
        path = Path(args[0]).resolve()
        for folder in ("inbox", "projects/_series", "projects/other"):
            if path.is_relative_to(logo.ROOT / folder):
                raise AssertionError(path)
sys.addaudithook(audit)
logo.main(["--repo", "default", "status", "part", "--project-only", "--json"])
""")
        data = json.loads(report)
        self.assertIn("系列", str(data["global"]))
        self.assertIn("访谈", texts(data["projects"][0]["todo"]))
        self.assertIn("收件箱", texts(todo(ws, "part")))
        cfg = ws.projects / "part/project.toml"
        cfg.write_text(cfg.read_text().replace('current_release = ""', 'current_release = "../../other"'))
        limited = json.loads(ws.logo("status", "part", "--project-only", "--json").stdout)
        self.assertIn("current_release", texts(limited["projects"][0]["todo"]))
        for extra in ((), ("--all-repos",)):
            self.assertNotEqual(ws.logo("status", "--project-only", *extra, ok=False).returncode, 0)

    def test_interview_uncommitted_and_design(self):
        ws = self.ws
        ws.logo("new", "solo")
        items = todo(ws, "solo")
        self.assertEqual(items[0]["kind"], "访谈")  # 访谈排在最前
        self.assertIn("brief.md 还有", items[0]["text"])
        self.assertIn("请和用户补齐需求说明 brief.md", ws.logo("status", "solo").stdout)
        self.assertIn("未提交", texts(items))
        self.assertIn("文档缺失内容或仍有模板占位：solo/brief.md", texts(items))
        hint = next(t["command"] for t in items if t["kind"] == "未提交")
        self.assertIn("./logo index --preview", hint)
        self.assertIn("git -C projects --no-optional-locks status --short", hint)
        self.assertNotIn("add -A", hint)
        self.assertNotIn("还没有设计方向", texts(items))  # 访谈没做完不提示开始设计
        fill_doc(ws.projects / "solo" / "brief.md")
        ws.logo("index")
        ws.commit("projects", "[solo] init")
        items = todo(ws, "solo")
        self.assertEqual([t["kind"] for t in items], ["设计"])
        self.assertIn("./logo direction solo A", items[0]["command"])
        ws.new_version("solo")
        ws.logo("state", "solo", "selected_version=A-v001")
        self.assertIn("选定版本 A-v001 尚未发布", texts(todo(ws, "solo")))
        out = ws.logo("status").stdout
        self.assertIn("请把待办讲给用户，问从哪一项开始", out)
        self.assertIn("设计仓库没有配置远程仓库", out)  # 全局：备份
        self.assertIn("未经授权不添加远程或推送", out)

    def test_backup_without_upstream_does_not_suggest_a_push(self):
        self.ws.git("projects", "remote", "add", "origin", "https://example.org/studio.git")
        data = json.loads(self.ws.logo("status", "--json").stdout)
        item = next(t for t in data["global"] if "项目仓库当前分支没有设置上游" in t["text"])
        self.assertIn("未经授权", item["command"])
        self.assertNotIn("push", item["text"] + item["command"])
        # JSON 沿用原文字，给人看的输出统一称“设计仓库”
        self.assertIn("设计仓库当前分支没有设置上游", self.ws.logo("status").stdout)

    def test_named_repo_review_keeps_other_staged_changes(self):
        ws = self.ws
        ws.logo("repo", "new", "studio", "--kind", "workspace")
        for slug in ("solo", "other"):
            ws.logo("--repo", "studio", "new", slug)
        ws.git("system", "-C", "repositories/studio", "add", "--", "other/brief.md")
        index = ws.root / "repositories/studio/.git/index"
        before = index.read_bytes()
        data = json.loads(ws.logo("--repo", "studio", "status", "solo", "--json").stdout)
        self.assertEqual(index.read_bytes(), before)
        item = next(t for t in data["projects"][0]["todo"] if t["kind"] == "未提交")
        self.assertEqual(set(item), {"kind", "text", "command"})
        hint = item["command"]
        self.assertLess(hint.index("./logo --repo studio index --preview"), hint.index("./logo --repo studio check"))
        self.assertIn("git -C repositories/studio --no-optional-locks status --short", hint)
        self.assertIn("分别审查工作区、未跟踪文件和暂存区", hint)
        self.assertIn("获准后提交", hint)
        for unsafe in ("add -A", " commit ", " push ", "git -C projects"):
            self.assertNotIn(unsafe, hint)
        (ws.root / "repositories/studio/solo/project.toml").write_text("[state\nbroken", encoding="utf-8")
        self.assertIn("./logo --repo studio check solo", ws.logo("status", "--all-repos").stdout)
        entry = json.loads(ws.logo("--repo", "studio", "status", "solo", "--json").stdout)["projects"][0]
        self.assertEqual(entry["todo"][0]["command"], "./logo --repo studio check solo")

    def test_project_title_uses_one_line_without_rewriting_json(self):
        ws = self.ws
        name = "第一行\n第二行\u2028第三行 ./logo new"
        ws.logo("repo", "new", "studio")
        ws.logo("--repo", "studio", "new", "solo", "--name", name)
        for args in (("--repo", "studio", "status"), ("status", "--all-repos")):
            self.assertIn("solo（第一行 第二行 第三行 ./logo new · briefing · 尚未发布）", ws.logo(*args).stdout)
            data = json.loads(ws.logo(*args, "--json").stdout)
            if "repositories" in data:
                data = next(repo for repo in data["repositories"] if repo["repository"] == "studio")
            self.assertEqual(data["projects"][0]["name"], name)

    def test_git_failure_reports_unknown_changes_without_hiding_project(self):
        self.ws.logo("new", "solo")
        raw = self.ws.py("""
import subprocess
original = logo.git
def git(*args, **kwargs):
    if "status" in args:
        assert args[:2] == ("--no-optional-locks", "status")
        return subprocess.CompletedProcess(args, 1, b"", b"internal diagnostics")
    return original(*args, **kwargs)
logo.git = git
logo.main(["status", "solo", "--json"])
""")
        project = json.loads(raw)["projects"][0]
        self.assertEqual(project["stage"], "briefing")
        item = next(t for t in project["todo"] if t["kind"] == "未提交")
        self.assertIn("改动范围待确认", item["text"])
        self.assertNotIn("internal diagnostics", raw)
        self.assertNotIn("index", item["command"])

    def test_broken_project_does_not_hide_others(self):
        ws = self.ws
        ws.new_project("good")
        ws.new_project("bad")
        (ws.projects / "bad" / "project.toml").write_text("[state\nbroken", encoding="utf-8")
        data = json.loads(ws.logo("status", "--json").stdout)
        by = {p["slug"]: p for p in data["projects"]}
        self.assertIn("项目配置无法读取", by["bad"]["todo"][0]["text"])
        self.assertEqual(by["good"]["stage"], "briefing")  # 其他项目照常显示
        self.assertEqual(by["bad"]["todo"][0]["command"], "./logo check bad")
        for args in ((), ("--all-repos",)):
            report = ws.logo("status", *args).stdout
            self.assertIn("bad（发布状态未知）", report)
            self.assertIn("good（Good · briefing · 尚未发布）", report)

    def test_legacy_brief_is_reported_and_blocks_new_direction(self):
        ws = self.ws
        project = ws.new_project("legacy")
        brief = project / "brief.md"
        complete = brief.read_text(encoding="utf-8")
        brief.write_text(complete.split("## 需求确认", 1)[0], encoding="utf-8")
        # 已提交旧简报也持续提醒，草稿可以保存；开始设计必须补齐。
        result = ws.commit("projects", "[legacy] historical brief")
        self.assertEqual(result.returncode, 0, ws.blocked(result))
        self.assertIn("缺少章节“需求确认”", ws.logo("check").stdout)
        self.assertIn("缺少章节“需求确认”", texts(todo(ws, "legacy")))
        self.assertNotIn("还没有设计方向", texts(todo(ws, "legacy")))
        result = ws.logo("direction", "legacy", "A", "mountain", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("缺少章节“需求确认”", result.stderr)
        self.assertFalse((project / "directions" / "A-mountain").exists())
        brief.write_text(complete, encoding="utf-8")
        self.assertNotIn("访谈", texts(todo(ws, "legacy")))
        ws.logo("direction", "legacy", "A", "mountain")

    def test_stage_based_items(self):
        ws = self.ws
        ws.new_project("solo")
        ws.new_version("solo")
        ws.new_version("solo")
        self.assertIn("已有 2 个版本，尚未选定", texts(todo(ws, "solo")))
        ws.logo("state", "solo", "selected_version=A-v001")
        items = texts(todo(ws, "solo"))
        self.assertIn("选定版本 A-v001 之后又有新版本：A-v002", items)
        self.assertNotIn("尚未选定", items)
        self.assertIn("目前选的是 A-v001。同一方向还有更新的稿件：A-v002", ws.logo("status", "solo").stdout)
        ws.logo("state", "solo", "stage=paused")
        self.assertEqual(todo(ws, "solo")[0]["text"], "项目已暂停（以下待办供恢复时参考）")

    def test_empty_repo(self):
        self.assertIn("还没有项目", self.ws.logo("status").stdout)


class SeriesStatusTest(SeriesBase):
    def test_series_items(self):
        ws = self.ws
        ws.logo("series", "new", "group", "--architecture", "independent")
        ws.logo("new", "one", "--series", "group", "--role", "sub")
        fill_doc(ws.projects / "one" / "brief.md")
        self.assertIn("系列规则 _series/group/series.md 还有", texts(todo(ws, "one")))
        fill_doc(ws.projects / "_series" / "group" / "series.md")
        self.assertNotIn("系列规则", texts(todo(ws, "one")))
        self.family()
        ws.logo("state", "food", "selected_version=A-v001")
        items = texts(todo(ws, "food"))
        self.assertIn("选定版本 A-v001 尚未通过系列评审", items)
        self.release_master_again()
        items = texts(todo(ws, "food"))
        self.assertIn("母品牌 brand 已发布 r2（本项目依据 r1）", items)
        report = ws.logo("status", "food").stdout
        self.assertIn("母品牌 brand 的当前发布是 r2。这个子品牌依据的是 r1。", report)
        self.assertIn("--palette none", report)
        self.assertNotIn("哪些颜色要同步", report)
        self.assertIn("图形是否需要调整", report)
        cfg = ws.projects / "food/project.toml"
        cfg.write_text(cfg.read_text().replace("#00897B", "#A62521"))
        report = ws.logo("status", "food").stdout
        self.assertIn("#A62521→#00897B", report)
        self.assertIn("哪些颜色要同步，哪些要保留", report)
        self.assertNotIn("--palette none", report)
        ws.logo("series", "review", "pets", "--result", "pass", "--note", "通过", "--with", "food=A-v001")
        self.assertNotIn("系列评审", texts(todo(ws, "food")))

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_cover_sync_commands_appear_once_in_the_correct_repository(self):
        ws = self.ws
        self.released_family()
        ws.logo("cover", "new", "series:pets", "pair", "--members", "brand,food", "--platforms", "x")
        ws.logo("cover", "new", "brand", "spring", "--platforms", "x")
        self.release_master_again()
        ws.logo("repo", "new", "studio")
        ws.logo("repo", "use", "studio")
        report = ws.logo("status", "--all-repos").stdout
        self.assertEqual(report.count("cover sync-logo"), 2)
        data = json.loads(ws.logo("--repo", "default", "status", "--json").stdout)
        brand = next(p for p in data["projects"] if p["slug"] == "brand")
        for owner, items in (("brand", brand["todo"]), ("series:pets", data["global"])):
            cmd = f"./logo --repo default cover sync-logo {owner} 001"
            self.assertEqual(report.count(cmd), 1)
            cover = next(t for t in items if t["kind"] == "封面")
            self.assertEqual(cover["command"], cmd)
            self.assertNotIn("./logo", cover["text"])


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class DeliveryStatusTest(unittest.TestCase):
    def setUp(self):
        from test_workflow import prepare_release
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.ws.new_version()
        assert self.ws.commit("projects", "[demo] A-v001").returncode == 0
        prepare_release(self.ws)

    def test_no_current_release_keeps_publication_history(self):
        ws = self.ws
        ws.logo("state", "demo", "stage=iterating", "current_release=")
        for args in (("demo",), ("--all-repos",)):
            report = ws.logo("status", *args).stdout
            self.assertIn("demo（Demo · iterating · 未指定当前发布）", report)
            self.assertNotIn("尚未发布", report)
            self.assertNotIn("release demo --from", report)
        project = json.loads(ws.logo("status", "demo", "--json").stdout)["projects"][0]
        self.assertEqual(project["current_release"], "")
        self.assertNotIn("尚未发布", texts(project["todo"]))

    def test_guide_export_records_the_checked_bytes_and_only_warns_locally(self):
        ws = self.ws
        source = self.p / "releases/r1/guide.md"
        original = source.read_bytes() + "补充。\r\n".encode()
        source.write_bytes(original)
        # 在校验读完的一瞬间追加。清单摘要与排版都应采用已校验的原始版本。
        ws.py(r"""
from pathlib import Path
source = logo.PROJECTS / "demo/releases/r1/guide.md"
read = Path.read_bytes
def racing_read(path):
    data = read(path)
    if path == source:
        with path.open("a", encoding="utf-8") as stream:
            stream.write("后续勘误。\n")
    return data
Path.read_bytes = racing_read
logo.main(["export", "demo", "svg"])
""")
        self.assertEqual(source.read_text().count("后续勘误"), 1)
        dist = self.p / "dist/r1"
        manifest = json.loads((dist / "manifest.json").read_bytes())
        self.assertEqual(manifest["guide_source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertNotIn("后续勘误", (dist / "guide.md").read_text())
        paths = [dist / "guide.md", dist / "manifest.json", self.p / "project.toml", source]
        before = [f.read_bytes() for f in paths]
        stale = "dist/r1/guide.md 已过期"
        self.assertIn(stale, texts(todo(ws, "demo")))
        self.assertIn(stale, ws.logo("check", "demo").stdout)
        for scope in ("projects", "system"):
            self.assertNotIn(stale, ws.logo("check", "--scope", scope, "--staged").stdout)
        self.assertEqual(before, [f.read_bytes() for f in paths])
        ws.logo("export", "demo", "svg")
        self.assertIn("后续勘误", (dist / "guide.md").read_text())
        self.assertNotIn("dist/r1", texts(todo(ws, "demo")))

    def test_legacy_guide_ignores_generated_title_and_appendix_but_detects_historical_errata(self):
        ws = self.ws
        ws.write("projects/repository.toml", '[repository]\nkind = "workspace"\n\n[readme.names]\ndemo = "Démo"\n')
        ws.logo("export", "demo", "svg")
        record = self.p / "dist/r1/manifest.json"
        manifest = json.loads(record.read_bytes())
        del manifest["guide_source_sha256"]
        record.write_text(json.dumps(manifest))
        self.assertIn("# Demo Démo", (record.parent / "guide.md").read_text())
        limited = ws.py("""
def guard(event, args):
    if event == "open" and str(args[0]).endswith("/repository.toml"):
        raise AssertionError("限定查阅不应读取仓级补名")
sys.addaudithook(guard)
logo.main(["status", "demo", "--project-only"])
""")
        self.assertIn("仓库补充名", limited)
        self.assertNotIn("dist/r1", texts(todo(ws, "demo")))
        ws.logo("state", "demo", "stage=iterating", "current_release=")
        with (self.p / "releases/r1/guide.md").open("a", encoding="utf-8") as f:
            f.write("\n## 勘误\n保留圆印。\n")
        item = next(t for t in todo(ws, "demo") if "dist/r1/guide.md 已过期" in t["text"])
        self.assertEqual(item["kind"], "交付")
        self.assertIn("export demo svg --release r1", item["command"])
        self.assertIn("dist/r1/guide.md 已过期", ws.logo("check", "demo").stdout)
        ws.logo("export", "demo", "svg", "--release", "r1")
        self.assertNotIn("dist/r1", texts(todo(ws, "demo")))

    def test_missing_or_damaged_export_guide_and_manifest_are_reported(self):
        ws = self.ws
        ws.logo("export", "demo", "svg")
        guide = self.p / "dist/r1/guide.md"
        manifest = guide.with_name("manifest.json")
        invalid = dict(json.loads(manifest.read_bytes()), guide_source_sha256=None)
        for file, damaged, expected in (
                (guide, None, "缺少 guide.md"), (guide, b"modified", "文件摘要不一致"),
                (manifest, None, "缺少 manifest.json"), (manifest, b"{", "无法核对"),
                (manifest, b"[]", "文件记录有误"), (manifest, json.dumps(invalid).encode(), "来源摘要格式有误")):
            with self.subTest(file=file.name, damaged=damaged):
                saved = file.read_bytes()
                if damaged is None:
                    file.unlink()
                else:
                    file.write_bytes(damaged)
                self.assertIn(expected, texts(todo(ws, "demo")))
                file.write_bytes(saved)
        self.assertNotIn("dist/r1", texts(todo(ws, "demo")))

    def test_guide_status_matches_export_for_indented_empty_and_missing_fields(self):
        ws = self.ws
        ws.logo("release", "demo", "--from", "r1")
        guide = self.p / "releases/r2/guide.md"
        fill_doc(guide.parent / "release.md")
        fill_doc(guide)
        line = "- **最小尺寸**："
        filled = guide.read_text().replace(line + " 测试内容", line + "\n  120 px")
        self.assertIn(line + "\n  120 px", filled)
        guide.write_text(filled)
        ws.logo("export", "demo", "svg")
        self.assertNotIn("无法导出", texts(todo(ws, "demo")))
        for text in (filled + "\n- **补充说明**：\n", "# 只有标题\n"):
            guide.write_text(text)
            self.assertIn("guide.md 未填完，无法导出", texts(todo(ws, "demo")))
            self.assertIn("未填写", ws.logo("export", "demo", "svg", ok=False).stderr)
        guide.unlink()
        self.assertIn("缺少 guide.md，无法导出", texts(todo(ws, "demo")))
        self.assertIn("缺少 guide.md", ws.logo("export", "demo", "svg", ok=False).stderr)

    def test_covers_inbox_and_delivery(self):
        ws = self.ws
        self.assertEqual([t["text"] for t in todo(ws, "demo")], ["当前发布 r1 尚未标记交付"])
        for args in (("demo",), ("--all-repos",)):
            message = ws.logo("status", *args).stdout
            self.assertIn("r1 还没标为“已交付”", message)
            self.assertIn("需要生成文件时运行 ./logo export demo。确认已交付后，再运行 ./logo state demo stage=delivered", message)
        ws.logo("state", "demo", "stage=delivered")
        self.assertEqual([t for t in todo(ws, "demo") if t["kind"] != "未提交"], [])
        ws.logo("cover", "new", "demo", "spring", "--platforms", "x")
        ws.logo("cover", "status", "demo", "001", "live", "--on", "x")
        ws.logo("release", "demo", "--from", "r1")
        items = todo(ws, "demo")
        self.assertIn("上线中的封面（x）仍在使用旧 Logo r1", texts(items))
        self.assertIn("当前发布 r2 的 guide.md 未填完", texts(items))
        inbox = ws.root / "inbox"
        (inbox / "demo").mkdir(parents=True)
        (inbox / "demo" / "a.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>', encoding="utf-8")
        (inbox / "loose.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>', encoding="utf-8")
        self.assertIn("inbox/demo/a.svg 待导入", texts(todo(ws, "demo")))
        data = json.loads(ws.logo("status", "--json").stdout)
        self.assertIn("inbox/loose.svg 去向待定", "\n".join(t["text"] for t in data["global"]))
        kinds = [t["kind"] for t in todo(ws, "demo")]
        self.assertEqual(kinds, sorted(kinds, key=["暂停", "访谈", "未提交", "设计", "系列", "交付", "封面", "收件箱"].index))


if __name__ == "__main__":
    unittest.main()
