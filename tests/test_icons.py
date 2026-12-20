"""应用图标：由标志派生、单独设计迭代的 App 图标、网站图标与头像（./logo icon）。"""
from __future__ import annotations

import json
import shlex
import struct
import unittest

from helpers import HAS_RENDER, PRIMARY, Workspace, fill_doc, logo
from test_series import SeriesBase
from test_workflow import pixel, prepare_release, set_targets

# 分层的 App 图标：深色底（background）上一个灰色圆点（foreground）
LAYERED = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
           '<g id="background"><rect width="100" height="100" fill="#111111"/></g>'
           '<g id="foreground"><circle cx="50" cy="50" r="20" fill="#666666"/></g></svg>\n')


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class IconWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        ws = self.ws
        self.p = ws.new_project()
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        prepare_release(ws)
        set_targets(self.p)
        self.assertEqual(ws.commit("projects", "[demo] targets").returncode, 0)

    def new_icon(self, name: str = "app", uses: str = "app,favicon") -> tuple:
        ws = self.ws
        out = ws.logo("icon", "new", "demo", name, "--uses", uses, "--title", "演示图标").stdout
        idir = next(d for d in (self.p / "icons").iterdir() if d.name.endswith("-" + name))
        self.assertIn("依据标志 r1", out)
        self.assertNotIn("还是旧模板", out)  # 测试工作区由 setup 生成的 .gitignore 是新模板
        fill_doc(idir / "icon.md")
        ws.logo("icon", "version", "demo", idir.name[:3])
        vdir = idir / "v001"
        fill_doc(vdir / "notes.md")
        return idir, vdir

    def decision(self, name: str) -> str:
        self.ws.logo("decision", "demo", name, "--title", "选定图标")
        f = sorted((self.p / "decisions").glob(f"*-{name}.md"))[-1]
        fill_doc(f)
        return f.name[:3]

    def test_designed_icon_drives_export(self):
        ws = self.ws
        self.assertIn("app（App 图标）← 按 r1/primary.svg 自动排版", ws.logo("icon", "list", "demo").stdout)
        idir, vdir = self.new_icon()
        starter = (vdir / "icon.svg").read_text(encoding="utf-8")
        self.assertIn('id="background"', starter)  # 起稿已分好 Android 两层
        self.assertIn('id="foreground"', starter)
        (vdir / "icon.svg").write_text(LAYERED, encoding="utf-8")
        out = ws.logo("icon", "preview", "demo", "001").stdout
        self.assertIn("预览：", out)
        self.assertTrue((ws.root / out.split("预览：", 1)[1].split()[0]).exists())
        self.assertIn("尚未选定", ws.logo("status").stdout)
        self.assertIn("决策记录不存在", ws.logo("icon", "select", "demo", "001", "v001", "--decision", "009", ok=False).stderr)
        num = self.decision("pick-icon")
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", num)
        self.assertIn(f"decisions/{num}-pick-icon.md", (idir / "icon.md").read_text(encoding="utf-8"))
        ws.logo("index")
        r = ws.commit("projects", "[demo] app icon")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

        out = ws.logo("export", "demo").stdout
        self.assertIn("app（App 图标）← 图标 001-app v001", out)
        self.assertIn("⚠ avatar 本次按标志自动排版", out)  # 没有选定的用途：自动排版并提醒
        dist = self.p / "dist" / "r1"
        self.assertEqual(pixel(dist / "ios/AppIcon-1024.png", "w/2", "h/2")[:6], "666666")
        self.assertEqual(pixel(dist / "ios/AppIcon-1024.png", "4", "4")[:6], "111111")
        self.assertEqual(pixel(dist / "android/adaptive/ic_launcher_background.png", "w/2", "h/2")[:6], "111111")
        self.assertEqual(pixel(dist / "android/adaptive/ic_launcher_foreground.png", "4", "4")[6:], "00")  # 前景透明
        self.assertEqual(pixel(dist / "favicon/favicon-32.png", "w/2", "h/2")[:6], "666666")
        manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["targets"]["ios"]["sources"]["app"], {"icon": "001-app", "version": "v001", "release": "r1"})
        self.assertIn("auto", manifest["targets"]["avatar"]["sources"]["avatar"])

        ws.logo("latest", "demo")
        latest = self.p / "latest" / "demo-icon-001-app-latest.svg"
        self.assertEqual(latest.read_text(encoding="utf-8"), LAYERED)
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        ws.logo("index")  # 应用图标在信息表中各占一行：图在上，名称、用途、版本与说明在下，都链接到固定地址
        src = "demo/latest/demo-icon-001-app-latest.svg"
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        doc = lambda key: f'v001 · <a href="demo/icons/{key}/icon.md">说明</a>'
        item = lambda s, name, notes: (f'<td><a href="{s}"><img src="{s}" alt="{name}" height="64"></a><br>'
                                       f'<a href="{s}">{name}</a><br><sub>{notes}</sub></td></tr>')
        self.assertIn('<tr><td nowrap><b>应用图标</b></td>' + item(src, "演示图标", "App 图标、网站图标<br>" + doc("001-app")),
                      readme)

        # 多个应用图标：共用一格标签；名称与用途相同时不重复写用途
        aidir, avdir = self.new_icon("avatar", "avatar")
        (avdir / "icon.svg").write_text(LAYERED, encoding="utf-8")
        ws.logo("icon", "select", "demo", aidir.name[:3], "v001", "--decision", self.decision("pick-avatar"))
        toml = aidir / "icon.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('title = "演示图标"', 'title = "社交头像"'),
                        encoding="utf-8")
        ws.logo("latest", "demo")
        ws.logo("index")
        asrc = f"demo/latest/demo-icon-{aidir.name}-latest.svg"
        self.assertIn('<tr><td nowrap rowspan="2"><b>应用图标</b></td>'
                      + item(src, "演示图标", "App 图标、网站图标<br>" + doc("001-app"))
                      + "\n<tr>" + item(asrc, "社交头像", doc(aidir.name)),
                      (ws.projects / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(ws.commit("projects", "[demo] latest").returncode, 0)
        (vdir / "icon.svg").write_text(LAYERED.replace("#666666", PRIMARY), encoding="utf-8")
        r = ws.commit("projects", "[demo] 改写已提交的图标")
        self.assertNotEqual(r.returncode, 0)  # 版本提交后冻结
        self.assertIn("icon.svg", "\n".join(ws.blocked(r)))

    def test_export_checks_only_the_requested_icon_use(self):
        ws = self.ws
        _, vdir = self.new_icon()
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", "001")
        avatar, _ = self.new_icon("portrait", "avatar")
        cfg = avatar / "icon.toml"
        cfg.write_text(cfg.read_text().replace('selected = ""', 'selected = false'))
        (vdir / "small.svg").write_bytes(b"")
        ws.logo("export", "demo", "ios")
        self.assertIn("icon.toml", ws.logo("export", "demo", "avatar", ok=False).stderr)
        self.assertIn("small.svg", ws.logo("export", "demo", "favicon", ok=False).stderr)

    def test_missing_frozen_small_icon_cannot_fall_back_to_full_size(self):
        ws = self.ws
        idir, vdir = self.new_icon()
        small = vdir / "small.svg"
        small.write_text(LAYERED, encoding="utf-8")
        choose = ("icon", "select", "demo", "001", "v001", "--decision", self.decision("pick-web"))
        ws.logo(*choose)
        original = small.read_bytes()
        ws.git("projects", "add", "--", str(small))
        small.unlink()  # 还没提交，但暂存区已有原件
        self.assertIn("small.svg", ws.logo("export", "demo", "favicon", ok=False).stderr)
        small.write_bytes(original)
        ws.logo("index")
        r = ws.commit("projects", "freeze both icon sizes")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("export", "demo", "favicon")
        dist = self.p / "dist/r1"

        def snapshot():
            return {f: f.read_bytes() for root in (dist, idir) for f in root.rglob("*") if f.is_file()}

        small.unlink()
        before = snapshot()
        for command in (("export", "demo", "favicon"), ("icon", "preview", "demo", "001"), choose):
            with self.subTest(command=command):
                self.assertIn("small.svg", ws.logo(*command, ok=False).stderr)
                self.assertEqual(snapshot(), before)
        ws.git("projects", "add", "-u", "--", str(small))
        self.assertIn("small.svg", ws.logo("export", "demo", "favicon", ok=False).stderr)
        self.assertEqual(snapshot(), before)
        ws.logo("export", "demo", "ios")  # 同一图标的其他用途不依赖简化稿
        small.write_bytes(original)
        ws.git("projects", "add", "--", str(small))
        ws.logo("export", "demo", "favicon")
        for path in (dist / "favicon").iterdir():
            self.assertEqual(path.read_bytes(), before[path])

    def test_rectangular_icons_fit_square_exports_without_stretching(self):
        ws = self.ws
        _, vdir = self.new_icon(uses="app,favicon,avatar")
        wide = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="background"><rect width="200" height="100" fill="#111111"/></g>'
                '<g id="foreground"><circle cx="100" cy="50" r="20" fill="#666666"/></g></svg>')
        # 简化图中画布以外的内容应继续裁掉，不能溢到两侧留白处。
        tall = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="25 0 50 100">'
                '<rect width="100" height="100" fill="#666666"/></svg>')
        (vdir / "icon.svg").write_text(wide, encoding="utf-8")
        (vdir / "small.svg").write_text(tall, encoding="utf-8")
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", self.decision("pick-wide"))
        ws.logo("check", "demo")
        ws.logo("export", "demo", "ios", "android", "favicon", "avatar")
        dist = self.p / "dist" / "r1"
        sizes = {"ios/AppIcon-1024.png": 1024, "android/play-store-512.png": 512,
                 "android/mipmap-mdpi/ic_launcher.png": 48, "favicon/apple-touch-icon.png": 180,
                 "avatar/demo-avatar@400.png": 400, "favicon/favicon-16.png": 16,
                 "favicon/favicon-32.png": 32, "favicon/favicon-48.png": 48}
        for name in ("background", "foreground", "monochrome"):
            sizes[f"android/adaptive/ic_launcher_{name}.png"] = 432
        for name, size in sizes.items():
            with self.subTest(name):
                self.assertEqual(struct.unpack(">II", (dist / name).read_bytes()[16:24]), (size, size))
        # 宽图上下留边，App 图标按配置铺底，网站图标留透明。简化稿是竖图，应左右留边。
        self.assertEqual(pixel(dist / "ios/AppIcon-1024.png", "w/2", "h/8"), PRIMARY[1:] + "FF")
        self.assertEqual(pixel(dist / "ios/AppIcon-1024.png", "w/2", "h/2")[:6], "666666")
        self.assertEqual(pixel(dist / "android/mipmap-mdpi/ic_launcher.png", "w/2", "h/8"), PRIMARY[1:] + "FF")
        self.assertEqual(pixel(dist / "avatar/demo-avatar@400.png", "w/2", "h/8")[6:], "00")
        # 第一排第二格为 Android 圆形，第三格为头像圆形，透明补边应透出灰色预览底。
        out = ws.logo("icon", "preview", "demo", "001").stdout
        preview = ws.root / out.split("预览：", 1)[1].split()[0]
        def rgb(x, y):
            sample = pixel(preview, x, y)
            return sample[:6] if len(sample) <= 8 else sample[0:2] + sample[4:6] + sample[8:10]  # 16 位拼图

        self.assertEqual(rgb("3*w/8", "60"), PRIMARY[1:])
        self.assertEqual(rgb("5*w/8", "60"), "E8E8E8")
        for x in ("3*w/8", "5*w/8"):
            self.assertEqual(rgb(x, "155"), "666666")
        self.assertEqual(pixel(dist / "favicon/favicon-48.png", "w/2", "h/8")[6:], "00")
        self.assertEqual(pixel(dist / "favicon/favicon-16.png", "w/8", "h/2")[6:], "00")
        self.assertEqual(pixel(dist / "favicon/favicon-16.png", "w/2", "h/8")[:6], "666666")
        self.assertEqual((vdir / "icon.svg").read_text(encoding="utf-8"), wide)
        self.assertEqual((vdir / "small.svg").read_text(encoding="utf-8"), tall)

    def test_status_flags_delivery_made_before_icon_selection(self):
        ws = self.ws
        ws.logo("export", "demo", "ios")
        self.assertNotIn("不是用当前的应用图标生成的", ws.logo("status").stdout)
        self.new_icon()
        num = self.decision("pick-icon")
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", num)
        out = ws.logo("status").stdout
        self.assertIn("dist/r1 中的 ios 不是用当前的应用图标生成的", out)
        ws.logo("export", "demo", "ios")
        self.assertNotIn("不是用当前的应用图标生成的", ws.logo("status").stdout)

    def test_one_icon_per_use_and_documents_required(self):
        ws = self.ws
        self.new_icon()
        num = self.decision("pick-icon")
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", num)
        idir2 = self.new_icon("app2", "app")[0]
        r = ws.logo("icon", "select", "demo", "002", "v001", "--decision", num, ok=False)
        self.assertIn("已由 001-app", r.stderr)
        decision = next((self.p / "decisions").glob(f"{num}-*.md"))
        kept = decision.read_bytes()
        decision.unlink()
        self.assertIn(f"引用的决策记录不存在 decisions/{decision.name}", ws.logo("check", ok=False).stdout)
        decision.write_bytes(kept)
        (idir2 / "icon.md").write_text((ws.root / "templates" / "icon.md").read_text(encoding="utf-8"), encoding="utf-8")
        ws.logo("index")
        r = ws.commit("projects", "[demo] icons")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("icon.md", "\n".join(ws.blocked(r)))

    def test_legacy_overrides_kept_and_adopted(self):
        ws = self.ws
        avatar = self.p / "releases" / "r1" / "layouts" / "avatar.svg"
        avatar.write_text(LAYERED, encoding="utf-8")
        r = ws.commit("projects", "[demo] 新放的手工头像")
        self.assertNotEqual(r.returncode, 0)  # 新发布不再接受手工覆盖
        self.assertIn("新发布不再接受 avatar.svg", "\n".join(ws.blocked(r)))
        ws.git("projects", "add", "-A")
        ws.git("projects", "commit", "-q", "--no-verify", "-m", "[demo] 规则出台前的头像")  # 模拟已冻结的旧文件
        self.assertNotIn("新发布不再接受", ws.logo("check").stdout)
        self.assertIn("avatar（社交头像）← 旧发布中的 r1/avatar.svg", ws.logo("export", "demo", "avatar").stdout)
        avatar.unlink()
        self.assertIn("avatar.svg", ws.logo("export", "demo", "avatar", ok=False).stderr)
        self.assertIn("avatar.svg", ws.logo("render", "demo", "avatar", "--format", "svg", ok=False).stderr)
        avatar.write_text(LAYERED, encoding="utf-8")
        out = ws.logo("release", "demo", "--from", "r1").stdout
        self.assertIn("未继承 r1 中的 avatar.svg", out)
        self.assertFalse((self.p / "releases" / "r2" / "layouts" / "avatar.svg").exists())
        ws.logo("icon", "adopt", "demo", "r1", "avatar")
        adopted = next((self.p / "icons").glob("*-avatar"))
        self.assertEqual((adopted / "v001" / "icon.svg").read_text(encoding="utf-8"), LAYERED)
        self.assertIn("原样转入", (adopted / "v001" / "notes.md").read_text(encoding="utf-8"))

    def test_auto_icon_needs_frozen_source_only_when_used(self):
        ws = self.ws
        icon = self.p / "releases/r1/layouts/icon.svg"
        icon.write_text(LAYERED, encoding="utf-8")
        r = ws.commit("projects", "release icon layout")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("export", "demo", "favicon")
        manifest = self.p / "dist/r1/manifest.json"
        original = manifest.read_bytes()
        self.assertEqual(json.loads(original)["targets"]["favicon"]["sources"]["favicon"], {"auto": "r1/icon.svg"})
        self.new_icon()
        icon.unlink()
        for args in (("export", "demo", "favicon"), ("export", "demo", "ios"),
                     ("render", "demo", "avatar", "--format", "svg")):
            self.assertIn("icon.svg", ws.logo(*args, ok=False).stderr)
            self.assertEqual(manifest.read_bytes(), original)
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", "001")
        ws.logo("export", "demo", "favicon")
        sources = json.loads(manifest.read_bytes())["targets"]["favicon"]["sources"]
        self.assertEqual(sources["favicon"]["icon"], "001-app")

    def test_logo_update_needs_follow_decision(self):
        ws = self.ws
        idir, _ = self.new_icon()
        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases" / "r2"
        fill_doc(r2 / "release.md")
        with (r2 / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(r2 / "guide.md")
        self.assertIn("标志已更新到 r2", ws.logo("check").stdout)
        self.assertIn("标志已更新到 r2", ws.logo("status").stdout)
        ws.logo("icon", "follow", "demo", "001", "--result", "follow", "--note", "用户：按新标志重做")
        out = ws.logo("check").stdout
        self.assertNotIn("标志已更新到 r2", out)
        self.assertIn("已决定跟进标志 r2", out)
        ws.logo("icon", "version", "demo", "001")
        self.assertIn("**依据的标志发布**: r2", (idir / "v002" / "notes.md").read_text(encoding="utf-8"))
        fill_doc(idir / "v002" / "notes.md")
        num = self.decision("follow-r2")
        ws.logo("icon", "select", "demo", "001", "v002", "--decision", num)
        self.assertNotIn("已决定跟进标志", ws.logo("check").stdout)
        record = (idir / "icon.md").read_text(encoding="utf-8")
        self.assertIn("标志 r1 → r2：跟进", record)
        self.assertIn("用户：按新标志重做", record)

    def test_copy_follow_command_writes_only_to_the_selected_repository(self):
        ws = self.ws
        for repo in ("alpha", "beta"):
            ws.git("system", "clone", "--quiet", "--no-local", str(ws.projects), str(ws.tmp / repo))
            ws.logo("repo", "add", repo, str(ws.tmp / repo))
            ws.logo("--repo", repo, "icon", "new", "demo", "app", "--uses", "app")
        ws.logo("repo", "use", "alpha")
        beta = ("--repo", "beta")
        ws.logo(*beta, "release", "demo", "--from", "r1")
        note = "保留用户原话 ./logo icon version demo 001"
        out = ws.logo(*beta, "icon", "follow", "demo", "001", "--result", "follow", "--note", note).stdout
        command = next(line for line in out.splitlines() if line.startswith("./logo "))
        self.assertEqual(command, "./logo --repo beta icon version demo 001")
        self.assertEqual(ws.logo(*beta, "status", "demo").stdout.count(command), 1)
        preview = ws.logo(*shlex.split(command)[1:]).stdout
        self.assertIn("./logo --repo beta icon preview demo 001/v001", preview)
        icon = "demo/icons/001-app"
        self.assertIn(note, (ws.tmp / "beta" / icon / "icon.md").read_text())
        self.assertTrue((ws.tmp / "beta" / icon / "v001/icon.svg").is_file())
        self.assertFalse((ws.tmp / "alpha" / icon / "v001").exists())


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class IconSeriesTest(SeriesBase):
    def test_sub_brand_icon_needs_no_series_review(self):
        """应用图标可以与标志、系列风格不同：子品牌选定图标不要求系列评审，需要时仍可与系列对比。"""
        ws = self.ws
        food = self.released_family("endorsed")
        ws.logo("index")
        self.assertEqual(ws.commit("projects", "[food] r1").returncode, 0)
        ws.logo("icon", "new", "food", "app", "--uses", "app")
        fill_doc(food / "icons" / "001-app" / "icon.md")
        ws.logo("icon", "version", "food", "001")
        fill_doc(food / "icons" / "001-app" / "v001" / "notes.md")
        ws.logo("decision", "food", "icon", "--title", "选定图标")
        fill_doc(sorted((food / "decisions").glob("*-icon.md"))[-1])
        num = sorted((food / "decisions").glob("*-icon.md"))[-1].name[:3]
        ws.logo("icon", "select", "food", "001", "v001", "--decision", num)
        self.assertNotIn("icon:", (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8"))  # 没有为图标补评审
        out = ws.logo("series", "compare", "pets", "--with", "food=icon:001").stdout  # 可选的对比仍然可用
        self.assertIn("food（子品牌，icon:001-app/v001）", out)
        self.assertIn("选定图标不要求系列评审", out)
        self.assertNotIn("series review", out)  # 不引导为图标补评审


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class IconMaskTest(unittest.TestCase):
    def test_square_padding_preserves_source_pixels_and_is_deterministic(self):
        import tempfile
        from pathlib import Path
        import icons
        text = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" opacity="0.5" transform="translate(20)">'
                '<style>rect { fill: #111111 }</style><rect width="30" height="50"/></svg>')
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            raw = logo.render_text(text, t / "raw.png", 100)
            padded = icons.render_square(text, t / "padded.png", 100, padding=PRIMARY)
            # 根节点的透明度和位移只应用一次，透明区域不铺底，原稿样式也不能改变补边色。
            for x in ("10", "25", "45", "60"):
                self.assertEqual(pixel(padded, x, "50"), pixel(raw, x, "25"))
            self.assertEqual(pixel(padded, "25", "10"), PRIMARY[1:] + "FF")
            opaque = icons.render_square(text, t / "opaque.png", 100, PRIMARY)
            self.assertEqual(pixel(opaque, "10", "50"), PRIMARY[1:] + "FF")
            self.assertEqual(pixel(opaque, "10", "10"), PRIMARY[1:] + "FF")
            data = padded.read_bytes()
            self.assertEqual(data, icons.render_square(text, t / "again.png", 100, padding=PRIMARY).read_bytes())
            i = 8
            while i < len(data):
                self.assertNotIn(data[i + 4:i + 8], (b"tEXt", b"zTXt", b"iTXt", b"tIME"))
                i += 12 + struct.unpack_from(">I", data, i)[0]
            # 已是方形时不二次编码。
            self.assertEqual(icons.render_square(LAYERED, t / "square.png", 100, padding=PRIMARY).read_bytes(),
                             logo.render_text(LAYERED, t / "ref.png", 100).read_bytes())

    def test_masked_keeps_icon_inside_shape(self):
        import subprocess
        import tempfile
        from pathlib import Path
        import icons
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "icon.png"
            subprocess.run(["magick", "-size", "260x260", "xc:#336699", str(png)], check=True)
            for shape in ("rounded", "circle"):
                out = icons.masked(png, shape, Path(td) / f"{shape}.png", 260)
                self.assertEqual(pixel(out, "w/2", "h/2")[:6], "336699")  # 遮罩内保留图标
                self.assertEqual(pixel(out, "1", "1")[:6], "E8E8E8")      # 遮罩外是灰底
            # 非方形头像居中后，遮罩内的透明补边仍应透出预览底色。
            wide = LAYERED.replace("0 0 100 100", "0 0 200 100")
            icons.render_square(wide, png, 260)
            out = icons.masked(png, "circle", Path(td) / "wide.png", 260)
            self.assertEqual(pixel(out, "w/2", "h/8")[:6], "E8E8E8")


class IconRulesTest(unittest.TestCase):
    def test_readme_escapes_the_same_title_once_for_each_context(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td, patch.object(logo, "PROJECTS", Path(td)):
            base = Path(td) / "demo"
            base.mkdir()
            (base / "project.toml").touch()
            project = logo.Project("demo")
            for key, title in (("001-app", "A&B_1"), ("002-avatar", '图 | [像] "晴"')):
                idir = base / "icons" / key
                (idir / "v001").mkdir(parents=True)
                (idir / "v001" / "icon.svg").touch()
                (idir / "icon.toml").write_text(
                    f'[icon]\ntitle = {json.dumps(title, ensure_ascii=False)}\n[state]\nselected = "v001"\n',
                    encoding="utf-8")
                cells = logo.readme_icons(project, Path.exists)
                text = "\n".join(cells)
                self.assertIn('<a href="demo/icons/001-app/v001/icon.svg">A&amp;B_1</a>', text)
                self.assertIn('alt="A&amp;B_1"', text)
            self.assertEqual(len(cells), 2)
            self.assertIn('alt="图 | [像] &quot;晴&quot;"', cells[1])  # HTML 中 | 与方括号按字面
            self.assertIn('>图 | [像] "晴"</a>', cells[1])

    def test_paths_and_templates(self):
        for ok in ("demo/icons/001-app/icon.toml", "demo/icons/001-app/icon.md", "demo/icons/001-app/v001/icon.svg",
                   "demo/icons/001-app/v001/small.svg", "demo/icons/001-app/v001/notes.md"):
            self.assertTrue(logo.path_allowed(ok, "projects"), ok)
        for bad in ("demo/icons/app/icon.toml", "demo/icons/001-app/v001/icon.png", "demo/icons/001-app/draft.svg"):
            self.assertFalse(logo.path_allowed(bad, "projects"), bad)
        self.assertTrue(any(pt.match("demo/icons/001-app/v002/icon.svg") for pt in logo.FROZEN_PATTERNS))
        self.assertTrue(any(pt.match("demo/icons/001-app/icon.md") for pt in logo.APPEND_ONLY_PATTERNS))


if __name__ == "__main__":
    unittest.main()
