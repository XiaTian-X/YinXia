"""与其他 Agent 交接：说明书、通用 skill、交接文本（截断检测）、收进收件箱、只读自查与修改意见。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import HAS_RENDER, PRIMARY, Workspace, fill_doc
from test_series import SeriesBase


def block(n: int, total: int, name: str, svg: str, meta: str = 'source = "ChatBot X"\n', end: bool = True) -> str:
    return (f"=== YinXia 交接 v1 · 文件 {n}/{total} ===\n[说明]\n{meta}[文件 {name}]\n```xml\n{svg}\n```\n"
            + (f"=== 结束 {n}/{total} ===\n" if end else ""))


GOOD = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path fill="{PRIMARY}" d="M10 10h80v80H10Z"/></svg>'
BAD = GOOD.replace(PRIMARY, "#FF6600").replace("</svg>", '<text x="5" y="5">DEMO</text></svg>')


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.reply = self.ws.root / ".cache" / "reply.txt"
        self.reply.parent.mkdir(exist_ok=True)

    def say(self, text: str) -> str:
        self.reply.write_text(text, encoding="utf-8")
        return ".cache/reply.txt"

    def test_brief(self):
        self.assertIn("印夏 YìnXià 项目管理工具", self.ws.logo("--help").stdout)
        brief = self.p / "brief.md"
        brief.write_text(brief.read_text(encoding="utf-8").replace("- **用户确认的要点**： 测试内容", "- **用户确认的要点**： 私密备注"),
                         encoding="utf-8")
        out = self.ws.logo("handoff", "brief", "demo", "--plain").stdout
        for part in ("# 为 印夏 YìnXià 项目「Demo」设计 Logo", "## 色板（只能用这些颜色）", f"- primary：{PRIMARY}", "## SVG 硬性要求", "必须有 viewBox",
                     "=== YinXia 交接 v1 · 文件 1/N ===", "=== 结束 1/N ===", "不要写使用条款与授权判断",
                     "发给外部工具前请确认用户同意", "提醒对方按交接格式回复。\n按 印夏 YìnXià 交接格式 v1 输出",
                     "导入时只保存这段说明。接收方需另用 `./logo outline`",
                     "wordmark-pinyin", "## 设计质量要求", "先用一种深色画出结构"):
            self.assertIn(part, out)
        self.assertNotIn("私密备注", out)  # 需求确认一节不外发
        self.assertTrue((self.ws.root / ".cache" / "handoff" / "demo-logo-brief-plain.md").exists())
        self.assertIn("访谈确认日期：未核实", out)
        self.assertNotIn("行业常见套路", out)
        files = self.ws.logo("handoff", "brief", "demo").stdout
        self.assertIn("inbox/demo/<英文短名>.svg", files)  # 能写文件的 Agent：直接放进收件箱并附来源说明
        self.assertIn("./logo handoff validate", files)
        for result in (files, self.ws.read(".cache/handoff/demo-logo-brief.md")):
            self.assertNotIn("=== 结束", result)
            self.assertIn(".svg.import.toml", result)

    def test_brief_separates_dated_interview_and_project_records(self):
        ws = self.ws
        brief = self.p / "brief.md"
        text = brief.read_text(encoding="utf-8")
        text = text.replace("**确认日期**： 测试内容", "**确认日期**：2024-01-02")
        text = text.replace("**主要用途**： 测试内容", "**主要用途**：目前暂无仓库，./logo new 只是举例")
        text += "\n- **内部说明**：不要转发\n<!--\n- **确认日期**：2023-01-01\n-->\n"
        brief.write_text(text, encoding="utf-8")
        ws.logo("repo", "new", "other", "--kind", "single")
        ws.logo("repo", "use", "other")
        args = ("--repo", "default", "handoff", "brief", "demo")
        out = ws.logo(*args).stdout
        history, current = out.split("## 当前项目记录")
        self.assertIn("原始访谈", history)
        self.assertIn("访谈确认日期：2024-01-02", history)
        self.assertIn("目前暂无仓库，./logo new 只是举例", history)
        self.assertNotIn("不要转发", out)
        self.assertNotIn("2023-01-01", out)
        self.assertIn("未指定当前发布", current)
        self.assertIn("./logo --repo default outline", current)
        self.assertIn("./logo --repo default handoff validate", current)
        self.assertEqual(brief.read_text(encoding="utf-8"), text)
        brief.write_text(text.replace("2024-01-02", "2024-02-31"), encoding="utf-8")
        self.assertIn("访谈确认日期：未核实", ws.logo(*args, "--plain").stdout)

    def test_validation_does_not_rewrite_user_paths(self):
        ws = self.ws
        ws.logo("repo", "new", "other")
        ws.logo("repo", "use", "other")
        prefix = ("--repo", "default")
        src = ws.write(".cache/bad.svg", BAD)
        for args in (("import", str(src), "--project", "demo", "--analyze"),
                     ("handoff", "validate", str(src), "--project", "demo")):
            result = ws.logo(*prefix, *args, ok=False)
            self.assertIn("./logo --repo default outline", result.stdout + result.stderr)
        path = "draft./logo new.svg"
        result = ws.logo(*prefix, "import", path, "--project", "demo", "--analyze", ok=False)
        self.assertIn(path, result.stderr)

    def test_parse_receive_and_truncation(self):
        ws = self.ws
        text = "好的，设计如下：\n" + block(1, 2, "badge.svg", GOOD,
                                         'source = "ChatBot X"\nterms = "可商用"\nlayout = "primary"\nproject = "acme"\n') \
            + block(2, 2, "icon.svg", GOOD, end=False)
        r = ws.logo("handoff", "receive", self.say(text), "--project", "demo", ok=False)
        self.assertIn("第 2/2 段没有结束标记（可能被截断）", r.stderr)
        self.assertFalse((ws.root / "inbox").exists())  # 不完整就什么都不写
        r = ws.logo("handoff", "receive", self.say(block(1, 3, "a.svg", GOOD) + block(3, 3, "c.svg", GOOD)), "--project", "demo", ok=False)
        self.assertIn("第 2/3 段没有收到", r.stderr)
        r = ws.logo("handoff", "receive", self.say(block(1, 1, "A b.svg", GOOD)), "--project", "demo", ok=False)
        self.assertIn("缺少“[文件 <英文短名>.svg]”行", r.stderr)
        r = ws.logo("handoff", "receive", self.say(block(1, 1, "a.svg", GOOD, "source = \n")), "--project", "demo", ok=False)
        self.assertIn("不是合法 TOML", r.stderr)
        r = ws.logo("handoff", "receive", self.say(block(1, 2, "a.svg", GOOD) + block(2, 2, "a.svg", GOOD)), "--project", "demo", ok=False)
        self.assertIn("文件名 a.svg 重复", r.stderr)
        ws.logo("handoff", "receive", self.say(text + "</svg>\n=== 结束 2/2 ===\n"), "--project", "demo")
        inbox = ws.root / "inbox" / "demo"
        self.assertEqual((inbox / "badge.svg").read_text(encoding="utf-8"), GOOD + "\n")  # SVG 原样保存（去掉代码块标记）
        side = (inbox / "badge.svg.import.toml").read_text(encoding="utf-8")
        self.assertIn('terms = "可商用"', side)
        self.assertIn('project = "demo"', side)  # 来源方写的 acme 不能改变去向
        self.assertNotIn("acme", side)
        self.assertIn("已有同名文件", ws.logo("handoff", "receive", self.say(block(1, 1, "badge.svg", GOOD)), "--project", "demo",
                                         ok=False).stderr)
        # 收进来之后照常预演导入：来源方写的条款只作参考
        ws.logo("direction", "demo", "A", "mark")
        out = ws.logo("import", "demo/badge.svg", "--direction", "A", "--analyze").stdout
        self.assertIn("来源方声明（仅供参考，须向用户确认）：使用条款 可商用", out)
        self.assertIn("--terms", ws.logo("import", "demo/badge.svg", "--direction", "A", "--kind", "final", ok=False).stderr)

    def test_generated_template_round_trip(self):
        out = self.ws.logo("handoff", "brief", "demo", "--plain").stdout
        template = out.split("```", 2)[1]
        self.assertIn("=== YinXia 交接 v1 · 文件 1/N ===", template)
        reply = template.replace("1/N", "1/1").replace(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">…</svg>', GOOD)
        self.ws.logo("handoff", "receive", self.say(reply), "--project", "demo")
        self.assertEqual((self.ws.root / "inbox" / "demo" / "badge.svg").read_text(encoding="utf-8"), GOOD + "\n")

    def test_validate_and_feedback(self):
        ws = self.ws
        good = ws.write("good.svg", GOOD)
        r = ws.logo("handoff", "validate", str(good), "--project", "demo")
        self.assertIn("可以交付", r.stdout)
        path = self.say(block(1, 1, "badge.svg", BAD))
        r = ws.logo("handoff", "validate", path, "--project", "demo", "--json", ok=False)
        self.assertNotEqual(r.returncode, 0)
        res = json.loads(r.stdout)
        self.assertEqual(set(res), {"ready", "files", "problems", "palette"})
        self.assertFalse(res["ready"])
        self.assertEqual(res["files"][0]["conflicts"], ["#FF6600"])
        self.assertTrue(any("文字必须转为路径" in h for h in res["files"][0]["hard"]))
        self.assertFalse((ws.root / ".cache" / "import" / "previewed.json").exists())  # 只读：不留预演记录
        self.assertFalse((ws.root / "inbox").exists())
        out = ws.logo("handoff", "feedback", path, "--project", "demo").stdout
        self.assertIn("badge.svg：删除 <text> / <tspan>", out)
        self.assertNotIn("#FF6600", out)  # 色板外颜色让不让对方改，由用户决定
        out = ws.logo("handoff", "feedback", path, "--project", "demo", "--color", "#FF6600=primary").stdout
        self.assertIn(f"badge.svg：把颜色 #FF6600 改为 {PRIMARY}", out)
        self.assertIn("输出格式：按 印夏 YìnXià 交接格式 v1 输出", out)
        raw = ws.write("revise.svg", BAD)
        feedback = ws.logo("handoff", "feedback", str(raw), "--project", "demo").stdout
        self.assertIn(".svg.import.toml", feedback)
        self.assertNotIn("=== 结束", feedback)
        no_fixes = ws.logo("handoff", "feedback", str(good), "--project", "demo").stdout
        self.assertIn("没有需要对方修改的硬性问题", no_fixes)
        self.assertIn("--color '#RRGGBB=色名'", no_fixes)
        self.assertIn("--color '#RRGGBB=色名'", ws.logo("handoff", "feedback", "--help").stdout)
        r = ws.logo("handoff", "feedback", path, "--project", "demo", "--color", "#FF6600", ok=False)
        self.assertIn("--color 写法为", r.stderr)  # 可读的报错，而不是报错堆栈
        self.assertIn("--color '#FF6600=primary'", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        dup = self.say(block(1, 2, "a.svg", GOOD) + block(1, 2, "b.svg", GOOD))
        self.assertIn("第 1/2 段重复出现", ws.logo("handoff", "validate", dup, ok=False).stdout)
        two = self.say(block(1, 2, "badge.svg", BAD) + block(2, 2, "icon.svg", GOOD))
        out = ws.logo("handoff", "feedback", two, "--project", "demo", "--color", "#FF6600=primary").stdout
        self.assertNotIn("icon.svg：", out)  # 只对用到这个颜色的文件提出
        self.assertIn("本次检查列出的色板外颜色不包括 #123456。请用 --project 指定项目，按检查结果填写 --color。",
                      ws.logo("handoff", "feedback", two, "--project", "demo", "--color", "#123456=primary", ok=False).stderr)
        r = ws.logo("handoff", "validate", self.say(block(1, 1, "x.svg", '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "b">]>' + GOOD)),
                    ok=False)
        self.assertIn("DOCTYPE / ENTITY", r.stdout)  # 不指定项目也能自查硬性问题

    def test_skill(self):
        ws = self.ws
        self.assertIn("仓库之外", ws.logo("handoff", "skill", str(ws.root / "tools"), ok=False).stderr)
        ws.logo("handoff", "skill", str(ws.tmp / "skills"))
        text = (ws.tmp / "skills" / "yinxia-handoff" / "SKILL.md").read_text(encoding="utf-8")
        for part in ("name: yinxia-handoff", "description: 为 印夏 YìnXià 生成 Logo", "# 印夏 YìnXià 交接",
                     "必须有 viewBox", "=== YinXia 交接 v1 · 文件 n/N ===", "=== 结束 n/N ===", "不要写使用条款",
                     "导入时只保存这段说明。接收方需另用 `./logo outline`", "## 设计质量要求", "16 / 32px 下仍能认出"):
            self.assertIn(part, text)
        self.assertNotIn(PRIMARY, text)  # 通用 skill 不含项目信息
        self.assertIn("避开同行常用的做法", text)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class SeriesHandoffTest(SeriesBase):
    def test_brief_includes_series_rules(self):
        self.family()
        out = self.ws.logo("handoff", "brief", "food").stdout
        self.assertIn("## 品牌系列：Pets（背书型，本项目是子品牌）", out)
        self.assertIn("共同的设计特点 · 构图与网格", out)
        self.assertNotIn("须遵守以下系列规则", out)
        self.assertIn("请先与用户核对", out)
        rules = self.ws.projects / "_series" / "pets" / "series.md"
        with rules.open("a", encoding="utf-8") as f:
            f.write("\n### 2024-01-03 确定新版配色（此处是内部评语）\n")
        number = len(rules.read_text(encoding="utf-8").splitlines())
        self.ws.logo("series", "rule", "pets", "--section", "色板角色", "--field", "共用色",
                     "--source", str(number), "--text", "只共用米白色")
        out = self.ws.logo("handoff", "brief", "food", "--plain").stdout
        self.assertIn("色板角色 · 共用色：只共用米白色", out)
        self.assertIn(f"第 {number} 行（2024-01-03）", out)
        self.assertNotIn("内部评语", out)
        self.assertNotIn("色板角色 · 共用色：测试内容", out)


if __name__ == "__main__":
    unittest.main()
