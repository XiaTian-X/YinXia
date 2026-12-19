"""常用输入、交接、导出与暂存区边界的功能回归。"""
import hashlib
import json
import tomllib
import unittest
from concurrent.futures import ThreadPoolExecutor

from helpers import FONT_BINARIES, HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc
from test_workflow import prepare_release
from test_handoff import block, GOOD


def snapshot(root):
    """连同原件的 inode 核对，避免内容相同的重写掩盖了不应改动的路径。"""
    return {p.relative_to(root).as_posix(): (p.stat().st_ino, hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
            for p in root.rglob('*')}


def delivery_hashes(dist):
    return {p.relative_to(dist).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in dist.rglob('*') if p.is_file() and p != dist / 'manifest.json'}


class FunctionalAuditTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def test_brand_name_round_trips_quotes_backslashes_and_template_tokens(self):
        name = '印夏 | "Studio" \\ {{date}}\n第二行'
        self.ws.logo('new', 'brand', '--name', name)
        cfg = tomllib.loads((self.ws.projects / 'brand/project.toml').read_text())
        self.assertEqual(cfg['project']['name'], name)
        self.assertIn(name, (self.ws.projects / 'brand/brief.md').read_text())
        self.ws.logo('index')
        board = (self.ws.projects / 'PROJECTS.md').read_text()
        self.assertIn('&#124;', board)
        self.assertIn('<br>第二行', board)
        self.assertEqual(json.loads(self.ws.logo('status', 'brand', '--json').stdout)['projects'][0]['name'], name)

    def test_invalid_release_stage_is_rejected_without_writing_state(self):
        p = self.ws.new_project()
        before = (p / 'project.toml').read_bytes()
        for stage in ('releasing', 'delivered'):
            r = self.ws.logo('state', 'demo', f'stage={stage}', ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('current_release', r.stderr)
            self.assertEqual((p / 'project.toml').read_bytes(), before)

    def test_receive_does_not_overwrite_orphan_sidecar(self):
        self.ws.new_project()
        side = self.ws.write('inbox/demo/badge.svg.import.toml', 'source = "original"\n')
        reply = self.ws.write('.cache/reply.txt', block(1, 2, 'first.svg', GOOD) + block(2, 2, 'badge.svg', GOOD))
        r = self.ws.logo('handoff', 'receive', str(reply), '--project', 'demo', ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('badge.svg.import.toml', r.stderr)
        self.assertEqual(side.read_text(), 'source = "original"\n')
        self.assertFalse((side.parent / 'badge.svg').exists())
        self.assertFalse((side.parent / 'first.svg').exists())

    def test_staged_project_config_cannot_hide_behind_clean_worktree(self):
        p = self.ws.new_project()
        cfg = p / 'project.toml'
        original = cfg.read_bytes()
        cfg.write_bytes(original.replace(b'stage = "briefing"', b'stage = "invalid"'))
        self.ws.git('projects', 'add', '-A')
        cfg.write_bytes(original)
        r = self.ws.commit('projects', 'reject invalid state', add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('stage', r.stdout + r.stderr)

    def test_staged_svg_removed_from_worktree_is_not_skipped(self):
        self.ws.new_project()
        v = self.ws.new_version(svg=TRIANGLE.format(c='#FF0000'))
        self.ws.git('projects', 'add', '-A')
        (v / 'logo.svg').unlink()
        # 保持已有方向，但把新增版本整体移出工作区来绕过目录遍历。
        v.rename(self.ws.tmp / 'hidden-version')
        self.ws.logo('index')
        r = self.ws.commit('projects', 'reject hidden svg', add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('logo.svg', r.stdout + r.stderr)

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_duplicate_export_targets_keep_complete_delivery(self):
        p = self.ws.new_project()
        self.ws.new_version()
        self.assertEqual(self.ws.commit('projects', 'version').returncode, 0)
        prepare_release(self.ws)
        self.ws.logo('export', 'demo', 'svg')
        before = {f.name: f.read_bytes() for f in (p / 'dist/r1/svg').iterdir()}
        self.ws.logo('export', 'demo', 'svg', 'svg')
        self.assertEqual(before, {f.name: f.read_bytes() for f in (p / 'dist/r1/svg').iterdir()})
        self.assertEqual(set(json.loads((p / 'dist/r1/manifest.json').read_text())['targets']), {'svg'})

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_palette_change_requires_new_import_preview(self):
        p = self.ws.new_project()
        self.ws.new_version()
        self.assertEqual(self.ws.commit('projects', 'version').returncode, 0)
        source = self.ws.write('.cache/source.svg', TRIANGLE.format(c='#FF0000'))
        args = ('import', str(source), '--project', 'demo', '--direction', 'A', '--resolve', '#FF0000=map:primary')
        self.ws.logo(*args, '--analyze')
        cfg = p / 'project.toml'
        cfg.write_text(cfg.read_text().replace(f'primary = "{PRIMARY}"', 'primary = "#445566"', 1))
        r = self.ws.logo(*args, '--source', 'test', '--terms', 'unknown', '--kind', 'candidate', '--note', '用户确认', ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('请先用同样的文件', r.stderr)
        self.assertFalse((p / 'directions/A-mountain/v002').exists())
        self.ws.logo(*args, '--analyze')
        self.ws.logo(*args, '--source', 'test', '--terms', 'unknown', '--kind', 'candidate', '--note', '用户重新确认')
        self.assertTrue((p / 'directions/A-mountain/v002/logo.svg').exists())

    def test_board_counts_only_staged_directions(self):
        ws = self.ws
        ws.new_project()
        ws.new_version()
        self.assertEqual(ws.commit('projects', 'direction A').returncode, 0)
        ws.new_version(letter='B', name='wave')
        ws.git('projects', 'add', 'PROJECTS.md')
        r = ws.commit('projects', 'board without B', add=False)
        self.assertIn('PROJECTS.md 不是最新', '\n'.join(ws.blocked(r)))
        ws.git('projects', 'reset', '-q', 'PROJECTS.md')
        ws.logo('check', '--scope', 'projects', '--staged')
        r = ws.commit('projects', 'direction B with board')
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    def test_partial_project_cannot_skip_project_checks(self):
        ws = self.ws
        ws.logo('new', 'demo')
        fill_doc(ws.projects / 'demo/brief.md')
        ws.git('projects', 'add', 'demo/brief.md')
        r = ws.commit('projects', 'orphaned brief', add=False)
        self.assertIn('demo/project.toml', '\n'.join(ws.blocked(r)))
        ws.logo('index')
        ws.git('projects', 'reset', '-q', 'demo/brief.md')
        ws.git('projects', 'add', 'demo/project.toml', 'PROJECTS.md')
        r = ws.commit('projects', 'missing brief', add=False)
        self.assertIn('brief.md', '\n'.join(ws.blocked(r)))

    def test_notes_only_version_outside_worktree_still_checked(self):
        ws = self.ws
        ws.new_project()
        ws.new_version()
        self.assertEqual(ws.commit('projects', 'v1').returncode, 0)
        version = ws.new_version()
        ws.git('projects', 'add', str(version / 'notes.md'))
        version.rename(ws.tmp / 'removed')
        r = ws.commit('projects', 'notes only', add=False)
        self.assertIn('v002: 缺少 logo.svg', '\n'.join(ws.blocked(r)))

    def test_every_selected_version_and_its_base_must_be_staged(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.logo('icon', 'new', 'demo', 'app', '--uses', 'app')
        group = p / 'icons/001-app'
        fill_doc(group / 'icon.md')
        for v in ('v001', 'v002'):
            ws.logo('icon', 'version', 'demo', '001')
            fill_doc(group / v / 'notes.md')
            ws.logo('icon', 'select', 'demo', '001', v, '--decision', '001')
        ws.git('projects', 'add', str(group / 'icon.toml'), str(group / 'icon.md'), str(group / 'v002'))
        r = ws.commit('projects', 'skip v001', add=False)
        blocked = '\n'.join(ws.blocked(r))
        self.assertIn('选定 v001', blocked)
        self.assertIn('基于的版本 v001', blocked)
        self.assertEqual(ws.commit('projects', 'both versions').returncode, 0)

    def test_derived_notes_follow_and_delivery_use_their_own_release(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        kinds = {'icon': p / 'icons/001-app', 'motion': p / 'motions/001-intro'}
        ws.logo('icon', 'new', 'demo', 'app', '--uses', 'app')
        ws.logo('motion', 'new', 'demo', 'intro')
        for kind, group in kinds.items():
            fill_doc(group / f'{kind}.md')
            ws.logo(kind, 'version', 'demo', '001')
            fill_doc(group / 'v001/notes.md')
            ws.logo(kind, 'select', 'demo', '001', 'v001', '--decision', '001')
        self.assertEqual(ws.commit('projects', 'r1 assets').returncode, 0)
        ws.logo('release', 'demo', '--from', 'r1')
        for kind, group in kinds.items():
            ws.logo(kind, 'follow', 'demo', '001', '--result', 'follow', '--note', '跟进新版')
            ws.logo(kind, 'version', 'demo', '001')
            fill_doc(group / 'v002/notes.md')
            ws.git('projects', 'add', str(group / 'v002'))
        r = ws.commit('projects', 'r2 outside index', add=False)
        for group in kinds.values():
            self.assertTrue(any(f'{group.name}/v002/notes.md' in msg and 'r2' in msg for msg in ws.blocked(r)), ws.blocked(r))
        md = p / 'releases/r2/release.md'
        fill_doc(md)
        with md.open('a', encoding='utf-8') as f:
            f.write('\n依据：decisions/001-finalize-a-v001.md\n')
        fill_doc(p / 'releases/r2/guide.md')
        ws.logo('index')
        ws.git('projects', 'add', 'demo/releases', 'demo/project.toml', 'PROJECTS.md',
               *(str(group / f'{kind}.toml') for kind, group in kinds.items()))
        r = ws.commit('projects', 'omit both follow records', add=False)
        for kind in kinds:
            self.assertTrue(any(f'{kind}.md' in msg and '跟进' in msg for msg in ws.blocked(r)), ws.blocked(r))
        self.assertEqual(ws.commit('projects', 'follow r2').returncode, 0)
        sources = json.loads(ws.py("""
import icons, motions, json
p = logo.Project("demo")
print(json.dumps([icons.source(p, p.release_dir("r2")/"layouts", "app")[1], motions.export_sources(p)["001-intro"]]))
"""))
        self.assertEqual([s['release'] for s in sources], ['r1', 'r1'])
        for kind in kinds:
            ws.logo(kind, 'select', 'demo', '001', 'v002', '--decision', '001')
        r = ws.commit('projects', 'finish both follow actions')
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_missing_asset_notes_never_advance_selection_or_home(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.write('projects/repository.toml', '[repository]\nkind = "workspace"\n[readme]\ntitle = "演示"\n')
        groups = {'icon': p / 'icons/001-app', 'motion': p / 'motions/001-intro'}
        ws.logo('icon', 'new', 'demo', 'app', '--uses', 'app')
        ws.logo('motion', 'new', 'demo', 'intro')
        for kind, group in groups.items():
            fill_doc(group / f'{kind}.md')
            for version in ('v001', 'v002'):
                ws.logo(kind, 'version', 'demo', '001')
                fill_doc(group / version / 'notes.md')
            ws.logo(kind, 'select', 'demo', '001', 'v001', '--decision', '001')
        ws.logo('latest', 'demo')
        ws.logo('index')
        self.assertEqual(ws.commit('projects', 'first selection').returncode, 0)
        # 尚无交付目录时也应指出选定稿的实际缺件。
        first = groups['motion'] / 'v001/notes.md'
        first.rename(ws.tmp / 'original')
        self.assertIn('motions/001-intro/v001/notes.md', ws.logo('status', 'demo').stdout)
        (ws.tmp / 'original').rename(first)
        ws.logo('export', 'demo', 'ios', 'motion')
        home = ws.projects / 'README.md'

        for kind, group in groups.items():
            select = (kind, 'select', 'demo', '001', 'v002', '--decision', '001')
            notes = group / 'v002/notes.md'
            original = notes.read_bytes()
            for bad in (None, b'', original.replace(b'r1', b'r999'), original.replace(b'v001', b'v999')):
                with self.subTest(kind=kind, bad=bad and bad[:25]):
                    if bad is None:
                        notes.unlink()
                    else:
                        self.assertNotEqual(bad, original)
                        notes.write_bytes(bad)
                    before = snapshot(group)
                    r = ws.logo(*select, ok=False)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn('notes.md', r.stderr)
                    self.assertEqual(snapshot(group), before)
            notes.write_bytes(original)
            ws.logo(*select)

        # 已选定后说明丢失。无关目标仍能单独生成，首页、固定副本和旧交付记录不能被换掉。
        before = (home.read_bytes(), snapshot(p / 'latest'))
        notes = [g / 'v002/notes.md' for g in groups.values()]
        for i, path in enumerate(notes):
            path.rename(ws.tmp / f'missing-{i}')
        ws.logo('export', 'demo', 'avatar')
        dist = snapshot(p / 'dist')
        for args in (('index', '--preview'), ('index',), ('latest', 'demo'),
                     ('export', 'demo', 'ios'), ('export', 'demo', 'motion')):
            with self.subTest(command=args):
                self.assertIn('notes.md', ws.logo(*args, ok=False).stderr)
                self.assertEqual((home.read_bytes(), snapshot(p / 'latest')), before)
                self.assertEqual(snapshot(p / 'dist'), dist)
        state = json.loads(ws.logo('status', 'demo', '--json').stdout)['projects'][0]
        self.assertNotEqual(state['stage'], '?')
        issues = '\n'.join(t['text'] for t in state['todo'] if t['kind'] == '交付')
        for i, path in enumerate(notes):
            self.assertIn(str(path.relative_to(p)), issues)
            (ws.tmp / f'missing-{i}').rename(path)
        status = ws.logo('status', 'demo').stdout
        self.assertIn('ios 不是用当前的应用图标生成的', status)
        self.assertIn('motion 不是用当前选定的动态标志生成的', status)
        ws.logo('latest', 'demo')
        ws.logo('index')
        self.assertEqual(home.read_text().count('v002'), 2)
        ws.logo('export', 'demo', 'ios', 'motion')
        self.assertNotIn('dist/r1', ws.logo('status', 'demo').stdout)
        r = ws.commit('projects', 'restored selection')
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_asset_chain_requires_readable_files_and_valid_nested_canvas(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.write('projects/repository.toml', '[repository]\nkind = "workspace"\n[readme]\ntitle = "演示"\n')
        group = p / 'icons/001-app'
        ws.logo('icon', 'new', 'demo', 'app', '--uses', 'app')
        fill_doc(group / 'icon.md')
        for version in ('v001', 'v002', 'v003'):
            ws.logo('icon', 'version', 'demo', '001')
            fill_doc(group / version / 'notes.md')
        select = ('icon', 'select', 'demo', '001', 'v003', '--decision', '001')
        ws.logo(*select)
        ws.logo('latest', 'demo')
        ws.logo('index')
        ws.logo('export', 'demo', 'ios')
        before = (snapshot(p / 'latest'), snapshot(p / 'dist'), (ws.projects / 'README.md').read_bytes())

        def blocked(message):
            saved = snapshot(group)
            for cmd in (select, ('index', '--preview'), ('latest', 'demo'), ('export', 'demo', 'ios')):
                with self.subTest(cmd=cmd, message=message):
                    r = ws.logo(*cmd, ok=False)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn(message, r.stderr)
            self.assertEqual(snapshot(group), saved)
            self.assertEqual((snapshot(p / 'latest'), snapshot(p / 'dist'),
                              (ws.projects / 'README.md').read_bytes()), before)
            entry = json.loads(ws.logo('status', 'demo', '--json').stdout)['projects'][0]
            self.assertEqual(entry['stage'], 'releasing')
            self.assertTrue(any(t['kind'] == '交付' and message in t['text'] for t in entry['todo']), entry)

        for version in ('v002', 'v001'):
            notes = group / version / 'notes.md'
            notes.rename(ws.tmp / 'saved')
            if version == 'v002':
                notes.mkdir()
            blocked('notes.md')
            if notes.is_dir():
                notes.rmdir()
            (ws.tmp / 'saved').rename(notes)
        svg = group / 'v003/icon.svg'
        original = svg.read_bytes()
        svg.write_bytes(original.replace(b'</svg>', b'<svg viewBox="0 0 0 1"/></svg>', 1))
        blocked('viewBox')
        svg.write_bytes(original)
        ws.logo('index', '--preview')
        ws.logo('export', 'demo', 'ios')
        self.assertNotIn('选定来源无法核对', ws.logo('status', 'demo').stdout)

    def test_staged_board_cannot_hide_behind_current_worktree(self):
        self.ws.new_project()
        board = self.ws.projects / 'PROJECTS.md'
        original = board.read_bytes()
        board.write_text('# Outdated board\n')
        self.ws.git('projects', 'add', '-A')
        board.write_bytes(original)
        r = self.ws.commit('projects', 'reject outdated board', add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('PROJECTS.md 不是最新', r.stdout + r.stderr)

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_partial_export_does_not_reaffirm_modified_old_outputs(self):
        p = self.ws.new_project()
        self.ws.new_version()
        self.assertEqual(self.ws.commit('projects', 'version').returncode, 0)
        prepare_release(self.ws)
        self.ws.logo('export', 'demo', 'svg', 'ios')
        exported = p / 'dist/r1/svg/demo-primary-color.svg'
        changed = exported.read_bytes() + b'\n<!-- edited after export -->\n'
        exported.write_bytes(changed)
        self.ws.logo('export', 'demo', 'ios')
        manifest = json.loads((p / 'dist/r1/manifest.json').read_text())
        self.assertEqual(exported.read_bytes(), changed)
        self.assertTrue(all(value is None for value in manifest['targets']['svg'].values()))
        self.assertIsNotNone(manifest['targets']['ios']['git_head'])
        self.assertEqual(manifest['files'], delivery_hashes(p / 'dist/r1'))

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_avatar_export_keeps_motion_without_rereading_its_notes(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.logo('motion', 'new', 'demo', 'intro')
        motion = p / 'motions/001-intro'
        fill_doc(motion / 'motion.md')
        ws.logo('motion', 'version', 'demo', '001')
        fill_doc(motion / 'v001/notes.md')
        ws.logo('motion', 'select', 'demo', '001', 'v001', '--decision', '001')
        ws.logo('export', 'demo', 'motion', 'avatar')
        dist = p / 'dist/r1'
        old = json.loads((dist / 'manifest.json').read_text())
        preserved = snapshot(dist / 'motion')
        ws.logo('icon', 'new', 'demo', 'profile', '--uses', 'avatar')
        icon = p / 'icons/001-profile'
        fill_doc(icon / 'icon.md')
        ws.logo('icon', 'version', 'demo', '001')
        fill_doc(icon / 'v001/notes.md')
        (icon / 'v001/icon.svg').write_text(TRIANGLE.format(c='#111111'))
        ws.logo('icon', 'select', 'demo', '001', 'v001', '--decision', '001')
        (motion / 'v001/notes.md').rename(ws.tmp / 'missing')
        ws.logo('export', 'demo', 'avatar')
        new = json.loads((dist / 'manifest.json').read_text())
        self.assertEqual(new['files'], delivery_hashes(dist))
        self.assertNotEqual(new['files']['avatar/demo-avatar@400.png'], old['files']['avatar/demo-avatar@400.png'])
        self.assertEqual(new['targets']['avatar']['sources']['avatar']['icon'], '001-profile')
        self.assertEqual(new['targets']['motion'], old['targets']['motion'])
        self.assertEqual(snapshot(dist / 'motion'), preserved)
        with next((dist / 'motion').glob('*.svg')).open('a') as f:
            f.write('\n<!-- modified -->\n')
        ws.logo('export', 'demo', 'avatar')
        changed = json.loads((dist / 'manifest.json').read_text())
        self.assertEqual(changed['files'], delivery_hashes(dist))
        self.assertEqual(changed['targets']['motion'], {'git_head': None, 'system_head': None, 'renderer': None})
        before = snapshot(dist.parent)
        self.assertIn('notes.md', ws.logo('export', 'demo', 'avatar', 'motion', ok=False).stderr)
        self.assertEqual(snapshot(dist.parent), before)

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_concurrent_exports_keep_each_others_targets_and_sources(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        targets = ('avatar', 'ios', 'favicon')
        with ThreadPoolExecutor(max_workers=len(targets)) as pool:
            jobs = [pool.submit(ws.logo, 'export', 'demo', target) for target in targets]
            for job in jobs:
                job.result()
        dist = p / 'dist/r1'
        manifest = json.loads((dist / 'manifest.json').read_text())
        self.assertEqual(set(manifest['targets']), set(targets))
        self.assertEqual(manifest['files'], delivery_hashes(dist))
        for target in targets:
            self.assertTrue(manifest['targets'][target]['sources'])
            self.assertTrue(any(name.startswith(target + '/') for name in manifest['files']))
        self.assertEqual(list(dist.parent.iterdir()), [dist])

    @unittest.skipUnless(HAS_RENDER, '需要 resvg 与 magick')
    def test_export_rolls_back_targets_guide_and_manifest(self):
        ws = self.ws
        p = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.logo('export', 'demo', 'svg', 'avatar')
        # 强制新旧 SVG、指南和清单不同，ios 是本次新增的目标。
        ws.write('projects/demo/dist/r1/svg/old.svg', 'old')
        with (p / 'releases/r1/guide.md').open('a') as f:
            f.write('\n指南补充\n')
        ws.write('projects/demo/dist/r1/render/old.png', 'old render')
        (p / 'dist/r1/guide.md').chmod(0o600)
        before = snapshot(p / 'dist')
        code = """
from pathlib import Path
from unittest.mock import patch
stage = STAGE
dist = logo.PROJECTS / 'demo/dist/r1'
write, rename, iterdir, replace = Path.write_text, Path.rename, Path.iterdir, Path.replace
def fail_scan(path):
    if stage == 'scan' and path == dist / 'avatar':
        raise OSError('injected scan')
    return iterdir(path)
def fail_write(path, *args, **kwargs):
    if stage == 'write' and path.name == 'manifest.json':
        raise OSError('injected write')
    return write(path, *args, **kwargs)
def fail_restore(path, dst):
    if stage == 'restore' and dst == dist / 'svg':
        raise OSError('injected restore')
    return replace(path, dst)
def fail_rename(path, dst):
    if dst == dist / stage or (stage == 'restore' and dst == dist / 'manifest.json'):
        raise OSError('injected ' + stage)
    result = rename(path, dst)
    if stage == 'moved' and path == dist / 'guide.md':
        raise OSError('injected moved')
    return result
with (patch.object(Path, 'write_text', fail_write), patch.object(Path, 'rename', fail_rename),
      patch.object(Path, 'replace', fail_restore),
      patch.object(Path, 'iterdir', fail_scan)):
    try:
        logo.cmd_export(logo.build_parser().parse_args(['export', 'demo', 'svg', 'ios']))
    except (OSError, logo.LogoError) as e:
        print(e)
"""
        for stage in ('scan', 'write', 'ios', 'guide.md', 'moved', 'manifest.json'):
            with self.subTest(stage=stage):
                result = ws.py(code.replace('STAGE', repr(stage)))
                self.assertIn('injected ' + stage, result)
                self.assertNotIn('已生成', result)
                self.assertEqual(snapshot(p / 'dist'), before)
        # 与早期固定的备份和暂存名冲突时，不能借用或清空已有目录。
        ws.write('projects/demo/dist/.build-r1/keep', 'keep')
        ws.write('projects/demo/dist/r1/.old-svg/keep', 'keep')
        ws.logo('export', 'demo', 'svg', 'ios')
        dist = p / 'dist/r1'
        self.assertEqual((dist.parent / '.build-r1/keep').read_text(), 'keep')
        self.assertEqual((dist / '.old-svg/keep').read_text(), 'keep')
        self.assertEqual((dist / 'render/old.png').read_text(), 'old render')
        self.assertIn('指南补充', (dist / 'guide.md').read_text())
        self.assertEqual((dist / 'guide.md').stat().st_mode & 0o777, 0o600)
        self.assertFalse((dist / 'svg/old.svg').exists())
        self.assertTrue((dist / 'ios/AppIcon-1024.png').is_file())
        files = json.loads((dist / 'manifest.json').read_text())['files']
        self.assertEqual(files, {k: v for k, v in delivery_hashes(dist).items()
                                 if k not in ('render/old.png', '.old-svg/keep')})
        # 回退本身也发生 I/O 错误时，提示恢复路径并保留原件。
        original = snapshot(dist / 'svg')
        out = ws.py(code.replace('STAGE', "'restore'"))
        backup, = dist.parent.glob('.old-r1-*')
        self.assertIn(backup.name, out)
        self.assertEqual(snapshot(backup / 'svg'), original)


@unittest.skipUnless(HAS_RENDER and any(f.name == 'Inter-Regular.ttf' for f in FONT_BINARIES), '需要 resvg、magick 与 Inter')
class PartialTaglineExportTest(unittest.TestCase):
    def test_favicon_export_keeps_svg_without_rereading_tagline_notes(self):
        ws = Workspace(with_fonts=True)
        self.addCleanup(ws.cleanup)
        p = ws.new_project()
        ws.new_version()
        ws.logo('decision', 'demo', 'finalize')
        fill_doc(next((p / 'decisions').glob('001-*.md')))
        ws.logo('release', 'demo', '--from', 'A-v001')
        md = p / 'releases/r1/release.md'
        lines = ['- **英文**：Better every day' if line.startswith('- **英文**：') else
                 line.split('：')[0] + '：无' if line.startswith(('- **中文**：', '- **拼音**：')) else line
                 for line in md.read_text().splitlines()]
        md.write_text('\n'.join(lines) + '\n依据：decisions/001-finalize.md\n')
        fill_doc(md)
        fill_doc(p / 'releases/r1/guide.md')
        ws.logo('tagline', 'new', 'demo', 'first')
        group = p / 'taglines/001-first'
        fill_doc(group / 'tagline.md')
        ws.logo('tagline', 'version', 'demo', '001', '--font', 'inter')
        fill_doc(group / 'v001/notes.md')
        ws.logo('tagline', 'select', 'demo', '001', 'v001', '--decision', '001')
        ws.logo('export', 'demo', 'svg')
        dist = p / 'dist/r1'
        old = json.loads((dist / 'manifest.json').read_text())['targets']['svg']
        self.assertEqual(old['sources']['tagline']['tagline'], '001-first')
        preserved = snapshot(dist / 'svg')
        (group / 'v001/notes.md').rename(ws.tmp / 'missing')
        self.assertIn('taglines/001-first/v001/notes.md', ws.logo('status', 'demo').stdout)
        ws.logo('export', 'demo', 'favicon')
        manifest = json.loads((dist / 'manifest.json').read_text())
        self.assertEqual(snapshot(dist / 'svg'), preserved)
        self.assertEqual(manifest['targets']['svg'], old)
        self.assertIn('favicon/favicon.ico', manifest['files'])
        self.assertEqual(manifest['files'], delivery_hashes(dist))
