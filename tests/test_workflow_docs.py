"""印夏文档入口回归。仅在系统文件清单内解析链接，不按链接访问文件系统。"""
from __future__ import annotations

import posixpath
import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).absolute().parents[1]
SKILLS = ".agents/skills"
# 被直接引用的流程和专题。删掉整个专题和它的所有入链时也必须有意复核。
WORKFLOWS = {
    "logo": ("design-method", "chinese-typography", "font-candidates", "fonts",
             "icon", "motion", "release", "series", "tagline"),
    "cover": ("background-import", "readme-card", "series-cover"),
    "import": (),
    "asset": ("creation", "related-projects", "reuse"),
}
# README 等引用的系统附件只核对存在性，不读取配置或遍历字体目录。
ATTACHMENTS = ("LICENSE.md", "PROJECT-RIGHTS.md", "THIRD-PARTY.md", "tools/requirements.txt",
               "assets/fonts", "assets/fonts/fonts.toml", "config/cover-platforms.toml", "config/logo-targets.toml")


def public_files():
    docs, resources = {}, set()
    # 限定为本次支持的入口与随附资源，不扫描本机未交付的草稿或其他目录。
    names = ["AGENTS.md", "README.md", *ATTACHMENTS, f"{SKILLS}/logo-workflow/references/font-candidates.toml"]
    for kind, topics in WORKFLOWS.items():
        folder = f"{SKILLS}/{kind}-workflow"
        names.append(f"{folder}/SKILL.md")
        names.extend(f"{folder}/references/{topic}.md" for topic in topics)
    for name in names:
        path = ROOT
        for part in Path(name).parts:
            path /= part
            if path.is_symlink():
                raise AssertionError(f"系统文档路径含符号链接：{name}")
        if name not in ATTACHMENTS and path.suffix == ".md":
            docs[name] = path.read_text(encoding="utf-8")
        elif path.is_file() or (name == "assets/fonts" and path.is_dir()):
            resources.add(name)
    return docs, resources


def navigation(docs):
    """本仓使用的 ATX 标题和行内链接。跳过代码围栏内的命令、注释和示例。"""
    anchors, links = {}, {}
    for name, text in docs.items():
        text = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?^ {0,3}\1[ \t]*$", "", text)
        anchors[name], links[name] = set(), set()
        for title in re.findall(r"(?m)^ {0,3}#{1,6}[ \t]+(.+)$", text):
            slug = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
            anchor, index = slug, 0
            while anchor in anchors[name]:
                index += 1
                anchor = f"{slug}-{index}"
            anchors[name].add(anchor)
        prose = re.sub(r"`[^`\n]*`", "", text)
        anchors[name].update(re.findall(r'<a\s+(?:id|name)="([^"]+)"', prose))
        targets = re.findall(r"\[[^\]\n]*\]\(([^)\s]+)\)", prose)
        targets.extend(re.findall(r'<a\s+[^>]*href="([^"]+)"', prose))
        for href in targets:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            dest = posixpath.join(posixpath.dirname(name), unquote(url.path)) if url.path else name
            links[name].add((posixpath.normpath(dest), unquote(url.fragment)))
    return anchors, links


def broken(anchors, links, resources=()):
    return {(source, dest, fragment) for source, targets in links.items() for dest, fragment in targets
            if (dest not in anchors and dest not in resources) or (fragment and fragment not in anchors.get(dest, ()))}


class WorkflowDocsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs, cls.resources = public_files()
        cls.anchors, cls.links = navigation(cls.docs)

    def test_local_links_and_anchors(self):
        self.assertEqual(broken(self.anchors, self.links, self.resources), set())

    def test_existing_entry_points(self):
        self.assertIn("印夏-yìn-xià", self.anchors["README.md"])
        self.assertIn(("AGENTS.md", "系统开发"), self.links["README.md"])
        for skill in ("cover", "logo"):
            self.assertIn(("AGENTS.md", "按需查询关联作品"), self.links[f"{SKILLS}/{skill}-workflow/SKILL.md"])
        logo = f"{SKILLS}/logo-workflow"
        self.assertIn(f"{logo}/references/font-candidates.toml", self.resources)
        self.assertTrue(any(key.startswith("0-") and "访谈" in key for key in self.anchors[f"{logo}/SKILL.md"]),
                        "缺少 Logo 第 0 步访谈")

    def test_workflow_routes(self):
        root = {name for name, _ in self.links["AGENTS.md"]}
        required = {f"{SKILLS}/{kind}-workflow/SKILL.md" for kind in WORKFLOWS}
        required.add(f"{SKILLS}/asset-workflow/references/related-projects.md")
        self.assertEqual(required - root, set(), "AGENTS.md 缺少入口")

    def test_skill_topics_reachable(self):
        for kind in WORKFLOWS:
            with self.subTest(workflow=kind):
                folder = f"{SKILLS}/{kind}-workflow"
                entry = f"{folder}/SKILL.md"
                self.assertIn(entry, self.anchors)
                self.assertRegex(self.docs[entry], rf"(?m)^name: +{kind}-workflow$")
                self.assertRegex(self.docs[entry], r"(?m)^description: +\S")
                # 仅在所属工作流内追踪专题，防止 README 或其他流程的链接掩盖断路。
                topics = {name for name in self.docs if name.startswith(f"{folder}/references/")}
                pending = [entry]
                while pending:
                    for dest, _ in self.links[pending.pop()]:
                        if dest in topics:
                            topics.remove(dest)
                            pending.append(dest)
                self.assertEqual(topics, set())

    def test_removed_heading_or_missing_file(self):
        docs = {"入口/SKILL.md": "[访问](../资料%20甲.md#2-复验-gif)", "资料 甲.md": "## 2. 复验 GIF"}
        self.assertFalse(broken(*navigation(docs)))
        docs["资料 甲.md"] = "```sh\n## 2. 复验 GIF\n```"
        expected = {("入口/SKILL.md", "资料 甲.md", "2-复验-gif")}
        self.assertEqual(broken(*navigation(docs)), expected)
        docs = {"入口/SKILL.md": "[查看](references/缺件.md)"}
        self.assertEqual(broken(*navigation(docs)), {("入口/SKILL.md", "入口/references/缺件.md", "")})


if __name__ == "__main__":
    unittest.main()
