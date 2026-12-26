"""动态标志：SMIL 子集的校验与取样，以及 ./logo motion 的完整流程。"""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc, logo
import motions  # noqa: E402  helpers 先把 tools/ 加入搜索路径
from test_series import SeriesBase
from test_workflow import pixel, prepare_release


def svg(body: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{body}</svg>\n'


FADE = svg(f'<g><animate attributeName="opacity" values="0;1" dur="1s" fill="freeze"/>'
           f'<path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"/></g>')


def frame(text: str, t: float | None):
    return motions.parse_svg(motions.frame_svg(text, t))


# 描边生长：长 80 的线段，pathLength=1 后虚线与偏移都按 0–1 写
DRAW = svg(f'<path fill="none" stroke="{PRIMARY}" stroke-width="6" d="M10 50 H90" pathLength="1" stroke-dasharray="1 1">'
           '<animate attributeName="stroke-dashoffset" values="1;0" dur="1s" fill="freeze"/></path>')
# 遮罩逐笔露出已转曲的填充图形：遮罩里用纯白描边，画面上只有色板色
REVEAL = svg('<defs><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="100" height="100">'
             '<path d="M10 50 H90" fill="none" stroke="#FFFFFF" stroke-width="40" pathLength="1" stroke-dasharray="1 1">'
             '<animate attributeName="stroke-dashoffset" values="1;0" dur="1s" fill="freeze"/></path></mask></defs>'
             f'<g mask="url(#m)"><path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"/></g>')


class SmilSubsetTest(unittest.TestCase):
    """系统自己取样动画：只接受能准确取样的 SMIL 子集，静态画面与各时刻的取值按 SMIL 规则计算。"""

    def test_sampling_follows_smil_timing(self):
        self.assertEqual(motions.smil_problems(FADE), [])
        g = lambda t: frame(FADE, t)[0].get("opacity")  # noqa: E731
        self.assertEqual((g(0), g(0.5), g(1), g(3)), ("0", "0.5", "1", "1"))  # fill=freeze：结束后保持
        self.assertIsNone(g(None))  # 静态画面去掉动画、保留元素本身的属性
        removed = FADE.replace('fill="freeze"', "")
        self.assertIsNone(frame(removed, 2)[0].get("opacity"))  # 不保持：结束后回到元素本身的属性
        late = FADE.replace('dur="1s"', 'dur="1s" begin="0.5s"')
        self.assertIsNone(frame(late, 0.2)[0].get("opacity"))  # 还没开始
        self.assertEqual(motions.timeline(motions.parse_animations(motions.parse_svg(late))[0]), (1.5, False))

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_gif_holds_exact_end_only_for_one_shot(self):
        # 25 fps，最后 1% 时间才显示标志。0.81 秒若只采到 0.80 秒，整张 GIF 会是白底。
        late = FADE.replace('values="0;1"', 'values="0;0;1" keyTimes="0;0.99;1"')
        cfg = dict(motions.motion_config(), fps=25, gif_size=64, gif_background="#FFFFFF", hold=1.5)
        with tempfile.TemporaryDirectory() as td:
            gif = Path(td) / "intro.gif"
            for duration in (0.79, 0.80, 0.81):
                with self.subTest(duration):
                    text = late.replace('dur="1s"', f'dur="{duration}s"')
                    self.assertEqual(motions.build_gif(text, gif, cfg), (duration, False, 21))
                    # 优化后的帧可能是局部图像，先还原完整画布再核对最后停留的颜色和时长。
                    frames = subprocess.run(["magick", str(gif), "-coalesce", "-format", "%T %[hex:p{32,32}]\n", "info:"],
                                            capture_output=True, text=True, check=True).stdout.splitlines()
                    self.assertTrue(frames[-1].upper().startswith("154 " + PRIMARY[1:]), frames[-1])
            loop = FADE.replace('dur="1s"', 'dur="0.81s" repeatCount="indefinite"')
            self.assertEqual(motions.build_gif(loop, gif, cfg), (0.81, True, 20))

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_transparent_gif_leaves_no_trail(self):
        # 透明底时，移动的图形不能留下上一帧。每帧的不透明区域须与该时刻单独渲染的一致。
        # 图形对齐像素、每帧移动 10 像素，不受抗锯齿影响。方块裁剪后不含透明像素，空白处也不能变成不透明。
        for background, shape in (("none", "M0 35H10V55H30V65H0Z"), ("transparent", "M0 35H30V65H0Z")):
            text = svg(f'<path fill="{PRIMARY}" d="{shape}"><animateTransform attributeName="transform" type="translate" '
                       'values="0 0;70 0" dur="0.7s" fill="freeze"/></path>')
            cfg = dict(motions.motion_config(), fps=10, gif_size=100, gif_background=background)
            with self.subTest(background), tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                self.assertEqual(motions.build_gif(text, tmp / "move.gif", cfg), (0.7, False, 8))
                subprocess.run(["magick", str(tmp / "move.gif"), "-coalesce", "-alpha", "extract", "-threshold", "50%",
                                str(tmp / "gif-%d.png")], check=True)
                for i in range(8):
                    still = logo.render_text(motions.frame_svg(text, i / 10), tmp / "still.png", 100, None)
                    subprocess.run(["magick", str(still), "-alpha", "extract", "-threshold", "50%", str(still)], check=True)
                    self.assertTrue(motions.same_picture(tmp / f"gif-{i}.png", still), f"第 {i} 帧与单独渲染的不一致")

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_transparent_gif_clears_full_canvas_frames(self):
        # 满幅帧可能使用色表的全部两个颜色。预留透明索引时，任何一个实色像素都不能被挖掉。
        for bg, offsets in (("none", (0, 20, 40, 60, 80)), ("transparent", (80, 40, 0, 40, 80))):
            values = ";".join(f"{x} 0" for x in offsets)
            text = svg(f'<g><animateTransform attributeName="transform" type="translate" values="{values}" '
                       f'dur="0.4s" fill="freeze"/><path fill="{PRIMARY}" d="M0 0H100V100H0Z"/>'
                       '<path fill="#111111" d="M0 0H50V100H0Z"/></g>')
            cfg = dict(motions.motion_config(), fps=10, gif_size=100, gif_background=bg, hold=1.5)
            with self.subTest(bg), tempfile.TemporaryDirectory() as td:
                gif = Path(td) / "full.gif"
                self.assertEqual(motions.build_gif(text, gif, cfg), (0.4, False, 5))
                # ImageMagick 自己回读会忽略缺少透明标记的问题。逐帧核对控制扩展中的清屏方式与透明标记。
                self.assertEqual(gif.read_bytes().count(b"\x21\xf9\x04\x09"), 5)
                frames = subprocess.check_output(["magick", str(gif), "-coalesce", "-depth", "8", "RGBA:-"])
                self.assertEqual(len(frames), 5 * 100 * 100 * 4)
                for i, x in enumerate(offsets):
                    rgba = frames[i * 40000:(i + 1) * 40000]
                    self.assertEqual(rgba[3::4], (bytes(x) + b"\xff" * (100 - x)) * 100, i)
                    row = (bytes.fromhex("111111ff") * 50 + bytes.fromhex(PRIMARY[1:] + "ff") * 50)[:(100 - x) * 4]
                    for y in range(100):
                        self.assertEqual(rgba[y * 400 + x * 4:(y + 1) * 400], row, (i, y))

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_transparent_gif_keeps_alpha_threshold_when_quantizing(self):
        # 超过 GIF 的色表容量，同时让部分像素的透明度跨过 50% 分界。
        tiles = "".join(f'<path fill="#{i * 40751:06x}" d="M{i % 20} {i // 20}h1v1h-1Z"/>' for i in range(400))
        text = svg('<g transform="scale(5)"><animate attributeName="opacity" values="0;0.25;1;0.75;0" '
                   f'dur="0.4s" fill="freeze"/>{tiles}</g>')
        cfg = dict(motions.motion_config(), fps=10, gif_size=100, gif_background="transparent")
        with tempfile.TemporaryDirectory() as td:
            gif = Path(td) / "multi.gif"
            motions.build_gif(text, gif, cfg)
            frames = subprocess.check_output(["magick", str(gif), "-coalesce", "-depth", "8", "RGBA:-"])
            self.assertEqual(frames[3::4], bytes(20000) + b"\xff" * 20000 + bytes(10000))

    def test_easing_discrete_transform_and_morph(self):
        spline = FADE.replace('dur="1s"', 'dur="1s" calcMode="spline" keySplines="0.42 0 1 1"')
        self.assertLess(float(frame(spline, 0.5)[0].get("opacity")), 0.4)  # 缓入：一半时间走不到一半
        discrete = FADE.replace('values="0;1"', 'values="0;1;0.5" calcMode="discrete"')
        self.assertEqual([frame(discrete, t)[0].get("opacity") for t in (0.1, 0.4, 0.9, 2)], ["0", "1", "0.5", "0.5"])
        spin = svg(f'<g transform="translate(10 0)"><animateTransform attributeName="transform" type="rotate" '
                   f'values="0 50 50;360 50 50" dur="2s" repeatCount="indefinite" additive="sum"/>'
                   f'<path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"/></g>')
        self.assertEqual(frame(spin, 2.5)[0].get("transform"), "translate(10 0) rotate(90 50 50)")  # sum 叠在原变换后
        self.assertEqual(motions.timeline(motions.parse_animations(motions.parse_svg(spin))[0]), (2.0, True))
        morph = svg(f'<path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"><animate attributeName="d" '
                    'values="M50 90 50 50 50 90Z;M10 90 50 10 90 90Z" dur="1s" fill="freeze"/></path>')
        self.assertEqual(frame(morph, 0.5)[0].get("d"), "M 30 90 50 30 70 90 Z")

    def test_delayed_start_that_jumps_is_flagged(self):
        late = FADE.replace('dur="1s"', 'dur="1s" begin="0.3s"')
        self.assertIn("画面会闪一下", "\n".join(motions.start_jumps(late)))  # 开始前完整可见，开始时跳到透明
        waited = FADE.replace('values="0;1"', 'values="0;0;1" keyTimes="0;0.3;1"')
        self.assertEqual(motions.start_jumps(waited), [])  # 从 0s 开始、用 keyTimes 等待：不闪
        self.assertEqual(motions.start_jumps(late.replace('values="0;1"', 'values="1;0.5;1"')), [])

    def test_stroke_draw_on_resolves_path_length(self):
        self.assertEqual(motions.smil_problems(DRAW), [])
        el = lambda t: frame(DRAW, t)[0]  # noqa: E731
        # resvg 不支持 pathLength：取样时按实际长度换算，与浏览器一致
        self.assertEqual((el(0.5).get("stroke-dasharray"), el(0.5).get("stroke-dashoffset")), ("80 80", "40"))
        self.assertIsNone(el(0.5).get("pathLength"))
        self.assertEqual(el(1).get("stroke-dashoffset"), "0")  # 画完：偏移为 0，不能写成空值
        self.assertEqual((el(None).get("stroke-dasharray"), el(None).get("stroke-dashoffset")), ("80 80", None))
        styled = DRAW.replace(' stroke-dasharray="1 1"', ' style="stroke-dasharray: 1 1; opacity: 1"')
        self.assertEqual((el(None).get("stroke-dasharray"), frame(styled, None)[0].get("style")), ("80 80", "opacity: 1"))
        inherited = svg(f'<g stroke-dasharray="0.5 0.5"><path fill="none" stroke="{PRIMARY}" d="M0 0 H30 V40" '
                        'pathLength="1"><animate attributeName="stroke-dashoffset" values="1;0" dur="1s"/></path></g>')
        self.assertEqual(frame(inherited, None)[0][0].get("stroke-dasharray"), "35 35")  # 继承的虚线同样换算
        dash = DRAW.replace('attributeName="stroke-dashoffset" values="1;0"',
                            'attributeName="stroke-dasharray" values="0 1;1 0"')
        self.assertEqual(frame(dash, 0)[0].get("stroke-dasharray"), "0 80")  # 虚线由 0 增长到全长
        self.assertEqual(frame(dash, 0.25)[0].get("stroke-dasharray"), "20 60")
        # 起点与元素本身的取值不同，又推迟开始：画面会闪
        late = DRAW.replace('dur="1s"', 'dur="1s" begin="0.3s"')
        self.assertIn("画面会闪一下", "\n".join(motions.start_jumps(late)))
        self.assertEqual(motions.start_jumps(DRAW), [])

    def test_mask_reveal_may_use_black_and_white_only_inside_mask(self):
        self.assertEqual(motions.smil_problems(REVEAL, {PRIMARY}), [])
        self.assertEqual(frame(REVEAL, 0.5)[0][0][0].get("stroke-dasharray"), "80 80")
        leaks = {
            "rect": REVEAL.replace("</defs>", '</defs><rect width="9" height="9" fill="#FFFFFF"/>'),
            "style": REVEAL.replace("<defs>", "<defs><style>path { stroke: #000000 }</style>"),
            "stop": REVEAL.replace("<defs>", '<defs><linearGradient id="g"><stop stop-color="#ffffff"/></linearGradient>'),
        }
        for tag, text in leaks.items():
            with self.subTest(tag):
                self.assertIn(f"<{tag}> 用了色板外的", "\n".join(motions.smil_problems(text, {PRIMARY})))
        self.assertEqual(motions.smil_problems(leaks["rect"], {PRIMARY, "#FFFFFF"}), [])  # 白色本在色板里

    def test_rejects_what_cannot_be_sampled(self):
        cases = {
            "CSS 动画": svg('<style>@keyframes a { to { opacity: 0 } }</style><path d="M0 0h1v1z"/>'),
            "<set>": svg('<g><set attributeName="opacity" to="0"/><path d="M0 0h1v1z"/></g>'),
            "沿路径运动": svg('<g><animateMotion path="M0 0h10" dur="1s"/><path d="M0 0h1v1z"/></g>'),
            "begin 不支持事件": FADE.replace('dur="1s"', 'dur="1s" begin="click"'),
            "不支持的属性 href": FADE.replace("<animate ", '<animate href="#x" '),
            "attributeName 只能是": FADE.replace('"opacity"', '"fill"').replace('values="0;1"', 'values="#000;#fff"'),
            "命令或数字个数不一致": svg('<path d="M0 0h1v1z"><animate attributeName="d" values="M0 0h1v1z;M0 0h1v1h1z" '
                               'dur="1s"/></path>'),
            "超过上限": FADE.replace('dur="1s"', 'dur="11s"'),
            "没有动画": TRIANGLE.format(c=PRIMARY),
            "keySplines": FADE.replace('dur="1s"', 'dur="1s" calcMode="spline"'),
            "不能直接放在根元素下": svg('<animate attributeName="opacity" values="0;1" dur="1s"/>'),
            "数字个数须相同": DRAW.replace('attributeName="stroke-dashoffset" values="1;0"',
                                     'attributeName="stroke-dasharray" values="0 1;1 0 1"'),
            "stroke-dashoffset 的值须为一个数字": DRAW.replace('values="1;0"', 'values="1 1;0"'),
            "pathLength 只能用在": svg(f'<ellipse rx="9" ry="4" stroke="{PRIMARY}" pathLength="1" stroke-dasharray="1 1">'
                                    '<animate attributeName="stroke-dashoffset" values="1;0" dur="1s"/></ellipse>'),
            "pathLength 须为正数": DRAW.replace('pathLength="1"', 'pathLength="0"'),
        }
        for expect, text in cases.items():
            with self.subTest(expect):
                self.assertIn(expect, "\n".join(motions.smil_problems(text)))
        with self.assertRaises(logo.LogoError):
            motions.frame_svg(cases["<set>"], 0)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class MotionWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        ws = self.ws
        self.p = ws.new_project()
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        prepare_release(ws)

    def decision(self, name: str) -> str:
        self.ws.logo("decision", "demo", name, "--title", "选定动态标志")
        f = sorted((self.p / "decisions").glob(f"*-{name}.md"))[-1]
        fill_doc(f)
        return f.name[:3]

    def new_motion(self) -> tuple:
        ws = self.ws
        out = ws.logo("motion", "new", "demo", "intro", "--title", "开场").stdout
        self.assertIn("依据标志 r1", out)
        self.assertNotIn("还是旧模板", out)
        mdir = self.p / "motions" / "001-intro"
        fill_doc(mdir / "motion.md")
        ws.logo("motion", "version", "demo", "001")
        vdir = mdir / "v001"
        fill_doc(vdir / "notes.md")
        return mdir, vdir

    def test_motion_commands_keep_repository_and_leave_title_unchanged(self):
        ws = self.ws
        ws.logo("repo", "new", "studio")
        ws.logo("repo", "use", "studio")
        repo = ("--repo", "default")
        title = "开场 ./logo motion new"
        hint = ws.logo(*repo, "motion", "new", "demo", "intro", "--title", title).stdout
        self.assertIn("./logo --repo default motion version demo 001", hint)
        self.assertIn(title, ws.logo(*repo, "motion", "list", "demo").stdout)
        hint = ws.logo(*repo, "motion", "version", "demo", "001").stdout
        self.assertIn("./logo --repo default motion preview demo 001/v001", hint)
        ws.logo(*repo, "latest", "demo")
        selected = ws.logo(*repo, "motion", "select", "demo", "001", "v001", "--decision", "001").stdout
        for cmd in ("latest demo", "index --preview", "index 更新"):
            self.assertIn(f"./logo --repo default {cmd}", selected)
        self.assertNotIn("./logo motion", selected)

    def test_motion_flows_to_preview_export_latest_and_readme(self):
        ws = self.ws
        mdir, vdir = self.new_motion()
        text = (vdir / "motion.svg").read_text(encoding="utf-8")
        self.assertIn("<animate", text)  # 起稿附淡入示例
        self.assertEqual(motions.smil_problems(text), [])
        out = ws.logo("motion", "preview", "demo", "001").stdout
        for kind in ("关键帧：", "动画："):
            path = ws.root / out.split(kind, 1)[1].split()[0].split("（")[0]
            self.assertTrue(path.exists(), out)
        self.assertNotIn("⚠", out)  # 起稿的结束画面就是完整标志
        self.assertIn("尚未选定", ws.logo("status").stdout)
        self.assertIn("决策记录不存在", ws.logo("motion", "select", "demo", "001", "v001", "--decision", "009", ok=False).stderr)
        num = self.decision("pick-motion")
        ws.logo("motion", "select", "demo", "001", "v001", "--decision", num)
        self.assertIn(f"decisions/{num}-pick-motion.md", (mdir / "motion.md").read_text(encoding="utf-8"))
        ws.logo("latest", "demo")
        self.assertTrue((self.p / "latest" / "demo-motion-001-intro-latest.svg").exists())
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n'
                        'notice = "授权图样：demo/releases/r1"\n', encoding="utf-8")
        ws.logo("index")
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        src = "demo/latest/demo-motion-001-intro-latest.svg"
        self.assertIn(f'<tr><td nowrap><b>动态标志</b></td><td><a href="{src}"><img src="{src}" alt="开场" height="64"></a>'
                      f'<br><a href="{src}">开场</a><br><sub>v001 · <a href="demo/motions/001-intro/motion.md">说明</a></sub>'
                      '</td></tr>', readme)
        self.assertIn("demo 动态标志 001-intro/v001", ws.logo("check").stdout)  # 声明逐项列出授权图样时提醒
        r = ws.commit("projects", "[demo] motion")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        tracked = ws.git("projects", "ls-files", "demo/motions").stdout
        for f in ("motion.toml", "motion.md", "v001/motion.svg", "v001/notes.md"):
            self.assertIn(f"demo/motions/001-intro/{f}", tracked)

        ws.logo("export", "demo", "motion")
        dist = self.p / "dist" / "r1"
        self.assertEqual((dist / "motion" / "demo-motion-001-intro.svg").read_text(encoding="utf-8"), text)
        gif = dist / "motion" / "demo-motion-001-intro.gif"
        frames = subprocess.run(["magick", "identify", str(gif)], capture_output=True, text=True, check=True).stdout
        self.assertGreater(len(frames.splitlines()), 10)
        self.assertEqual(pixel(Path(f"{gif}[0]"), "w/2", "h*0.6")[:6], "FFFFFF")  # 第一帧：淡入前，白底
        manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["targets"]["motion"]["sources"],
                         {"001-intro": {"motion": "001-intro", "version": "v001", "release": "r1"}})

        # 母版提交后冻结；改动要出新版本，换选定后交付过期
        (vdir / "motion.svg").write_text(text.replace("0.8s", "1.2s"), encoding="utf-8")
        r = ws.commit("projects", "[demo] edit frozen")
        self.assertNotEqual(r.returncode, 0)
        ws.git("projects", "checkout", "--", "demo/motions")
        ws.logo("motion", "version", "demo", "001")
        fill_doc(mdir / "v002" / "notes.md")
        ws.logo("motion", "select", "demo", "001", "v002", "--decision", num)
        self.assertIn("dist/r1/motion 不是用当前选定的动态标志生成的", ws.logo("status").stdout)

    def test_readme_hero_uses_selected_motion_once(self):
        ws = self.ws
        mdir, vdir = self.new_motion()
        num = self.decision("pick-motion")
        ws.logo("motion", "select", "demo", "001", "v001", "--decision", num)
        ws.logo("latest", "demo")
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n[readme.hero]\ndemo = "motion:009"\n', encoding="utf-8")
        self.assertIn("motion:009 不存在或尚未选定", ws.logo("index", ok=False).stderr)
        meta.write_text(meta.read_text(encoding="utf-8").replace("motion:009", "motion:001"), encoding="utf-8")
        ws.logo("index")
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        src = "demo/latest/demo-motion-001-intro-latest.svg"
        self.assertIn(f'<a href="{src}"><img src="{src}" alt="Demo" height="200"></a>', readme)  # 头图改用动态标志
        self.assertNotIn('<img src="demo/latest/demo-primary-latest.svg"', readme)  # 主版只在“取用”中链接
        self.assertNotIn("<b>动态标志</b>", readme)  # 已作头图，不在信息表中重复
        self.assertNotIn("用作首页头图", ws.logo("check").stdout)  # 起稿的静态画面就是主版
        # 首页文字不变时，换选定版本也要让预览摘要失效
        token = ws.logo("index", "--preview").stdout.split("预览摘要：")[1].split()[0]
        ws.logo("motion", "version", "demo", "001")
        v2 = mdir / "v002"
        fill_doc(v2 / "notes.md")
        (v2 / "motion.svg").write_text(FADE.replace("M10 90 50 10 90 90Z", "M20 20h60v60h-60z"), encoding="utf-8")
        ws.logo("motion", "select", "demo", "001", "v002", "--decision", num)
        self.assertNotEqual(token, ws.logo("index", "--preview").stdout.split("预览摘要：")[1].split()[0])
        ws.logo("latest", "demo")
        self.assertIn("用作首页头图", ws.logo("check").stdout)  # 静态画面与主版不符

    def test_check_flags_static_animation_and_mismatched_rest_frame(self):
        ws = self.ws
        mdir, vdir = self.new_motion()
        # 结束时停在半透明：不播放动画的环境与播放完的样子不一致
        (vdir / "motion.svg").write_text(FADE.replace('values="0;1"', 'values="0;0.3"'), encoding="utf-8")
        ws.logo("motion", "select", "demo", "001", "v001", "--decision", self.decision("pick"))
        self.assertIn("播放结束的画面与静态画面不一致", ws.logo("check").stdout)
        (vdir / "motion.svg").write_text(FADE.replace("<animate ", '<animate begin="click" '), encoding="utf-8")
        r = ws.logo("check", ok=False)
        self.assertIn("begin 不支持事件", r.stdout + r.stderr)
        # 遮罩里的纯白不算色板外颜色，画面上的纯白要报错
        (vdir / "motion.svg").write_text(REVEAL, encoding="utf-8")
        self.assertNotIn("✗", ws.logo("check").stdout)
        out = ws.logo("motion", "preview", "demo", "001").stdout
        self.assertIn("关键帧：", out)
        (vdir / "motion.svg").write_text(REVEAL.replace("</defs>", '</defs><rect width="9" height="9" fill="#FFFFFF"/>'),
                                         encoding="utf-8")
        r = ws.logo("check", ok=False)
        self.assertIn("纯黑白只能直接写在 <mask> 遮罩里的元素上", r.stdout + r.stderr)
        layout = self.p / "releases" / "r1" / "layouts" / "icon.svg"
        layout.write_text(FADE, encoding="utf-8")  # 发布版式是静态标志，不能藏动画
        r = ws.logo("check", ok=False)
        self.assertIn("静态 SVG 不能含动画", r.stdout + r.stderr)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class SeriesMotionTest(SeriesBase):
    """系列的动效语言：写在 series.md，成员做动态标志时提示；可逐帧对比各成员节奏，不要求系列评审。"""

    def motion(self, slug: str) -> None:
        ws = self.ws
        ws.logo("motion", "new", slug, "intro", "--title", "开场")
        fill_doc(ws.projects / slug / "motions" / "001-intro" / "motion.md")
        ws.logo("motion", "version", slug, "001")
        fill_doc(ws.projects / slug / "motions" / "001-intro" / "v001" / "notes.md")

    def test_motion_language_guides_members_and_compare(self):
        ws = self.ws
        self.released_family("unified")
        self.commit_ok("[food] r1")
        import series
        lang = ws.py("import series; print(series.motion_language('pets'))")
        self.assertIn("共同动作", lang)
        review = ws.logo("series", "compare", "pets").stdout
        self.assertNotIn("动效语言", review)  # 动效约定不进标志的评审清单
        self.assertIn("系列 pets 的动效语言", ws.logo("motion", "new", "brand", "intro").stdout)
        fill_doc(ws.projects / "brand" / "motions" / "001-intro" / "motion.md")
        ws.logo("motion", "version", "brand", "001")
        self.motion("food")
        out = ws.logo("series", "compare", "pets", "--with", "brand=motion:001", "--with", "food=motion:001").stdout
        self.assertIn("动态标志对比图：", out)
        self.assertTrue((ws.root / out.split("动态标志对比图：", 1)[1].split("（")[0]).exists())
        self.assertIn("food（子品牌，motion:001-intro/v001）", out)
        self.assertIn("系列动效语言", out)
        self.assertNotIn("series review", out)
        self.assertEqual(series.MOTION_SECTION, "动效语言")

    def test_inheriting_series_without_motion_language_is_reminded(self):
        ws = self.ws
        self.released_family("endorsed")
        md = ws.projects / "_series" / "pets" / "series.md"  # 模拟旧系列：规则里没有“动效语言”一节
        text = md.read_text(encoding="utf-8")
        start, end = text.index("## 动效语言"), text.index("## 评审（追加区）")
        md.write_text(text[:start] + text[end:], encoding="utf-8")
        self.commit_ok("[food] r1")
        self.assertIn("还没有约定动效语言", ws.logo("motion", "new", "food", "intro").stdout)
        fill_doc(ws.projects / "food" / "motions" / "001-intro" / "motion.md")
        ws.logo("motion", "version", "food", "001")
        self.assertIn("系列 pets（背书型）还没有约定动效语言", ws.logo("check").stdout)
        self.assertIn("系列 pets 还没有约定动效语言", ws.logo("status").stdout)
        with md.open("a", encoding="utf-8") as f:  # 旧系列在末尾追加约定（只追加）
            f.write("\n## 动效语言\n- **共同的一拍**：各自设定\n")
        self.assertNotIn("动效语言", ws.logo("check").stdout)
        self.assertEqual(ws.py("import series; print(series.motion_language('pets'))").strip(), "['共同的一拍：各自设定']")


if __name__ == "__main__":
    unittest.main()
