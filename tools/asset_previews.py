"""索引原件与受控预览。只写当前仓的独立本地快照，不改原稿和对外页面。"""
from __future__ import annotations

import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import asset_sources
import covers
import gif_check
import importer
import logo
import motions
import visual_library


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path, staged, history):
    data = visual_library._read(path, staged)
    if len(data) > gif_check.MAX_BYTES:
        raise ValueError
    asset_sources.verify_bytes(path, data, history)
    return data


def _registered_image(path, raw, staged, history):
    """单列参考图和封面嵌图共用原始登记头。后续说明里的文件名和摘要不能替换初次登记。"""
    text = _read(path.with_suffix(".md"), staged, history).decode("utf-8-sig")
    header = re.split(r"(?m)^##\s", text, maxsplit=1)[0]
    concept = path.parent.name == "concepts"
    if concept:
        names = re.findall(r"(?m)^- \*\*图片\*\*[:：](.*)$", header)
        digests = re.findall(r"(?mi)^- \*\*SHA256\*\*[:：](.*)$", header)
    else:
        # 旧封面登记可只有摘要，兼容原有列表符号与冒号前的空白。
        prefix = r"(?m)^[ \t]*(?:[-*+][ \t]*)?\*\*"
        names = re.findall(prefix + r"文件\*\*[ \t]*[:：](.*)$", header)
        digests = re.findall(prefix + r"sha256\*\*[ \t]*[:：](.*)$", header)
    if (concept or names) and (len(names) != 1 or names[0].strip() not in {path.name, f"`{path.name}`"}):
        raise ValueError
    digest = _sha(raw)
    if len(digests) != 1 or digests[0].strip().lower() != digest:
        raise ValueError
    return digest


def _svg(raw, path, staged, history, embed=False):
    text = raw.decode("utf-8-sig")
    if importer.ENTITY_RE.search(text):
        raise ValueError
    root = ET.fromstring(text)
    logo.validate_svg_canvas(root, path.name)
    deps = {}
    cover = path.parent.parent.name == "covers" and path.relative_to(logo.PROJECTS).parts[0] != "_visual"
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag.lower() in {"script", "foreignobject", "feimage"}:
            raise ValueError
        for attr, value in el.attrib.items():
            key = attr.rsplit("}", 1)[-1].lower()
            if key.startswith("on") or key in ("src", "base") or logo.EXTERNAL_CSS_RE.search(value):
                raise ValueError
            if key == "href" and not value.startswith("#") and tag != "image":
                raise ValueError
        if tag == "style" and logo.external_css("".join(el.itertext())):
            raise ValueError
        if tag != "image":
            continue
        ref = covers.cover_href(el)
        if not cover or not re.fullmatch(r"assets/[0-9]{3}-[a-z0-9-]+\.(?:png|jpe?g|webp)", ref or ""):
            raise ValueError
        img = path.parent / ref
        picture = _read(img, staged, history)
        digest = _registered_image(img, picture, staged, history)
        kind = importer.sniff(picture)
        if kind not in ("png", "jpg", "webp"):
            raise ValueError
        deps[ref] = digest
        if embed:
            covers.check_static_image(picture, ref)
            mime = "jpeg" if kind == "jpg" else kind
            el.attrib.pop("href", None)
            el.set(covers.XLINK_HREF, f"data:image/{mime};base64," + base64.b64encode(picture).decode())
    if cover:
        covers.remove_guides(root)
    return root, deps


def snapshot(name, staged=False, *, cache=None):
    if not logo.path_allowed(name, "projects") or re.match(r"^[a-z0-9-]+/latest/", name):
        raise ValueError
    path = logo.PROJECTS / name
    history = asset_sources.brand_history(path, {} if cache is None else cache)
    raw = _read(path, staged, history)
    deps = _svg(raw, path, staged, history)[1] if path.suffix == ".svg" else {}
    if name.startswith("_visual/"):
        deps["record.json"] = _sha(_read(path.with_name("record.json"), staged, history))
    elif path.suffix in logo.CONCEPT_SUFFIXES and path.parent.name in ("concepts", "assets"):
        _registered_image(path, raw, staged, history)
    else:
        # 画幅稿可编辑。方向名、稿号依据与发布登记需保留已有记录，不能由旧副本覆盖。
        for doc in asset_sources.registrations(path):
            if any(doc in tree for tree in history):
                record = _read(doc, staged, history)
                if doc.name == "release.md":
                    for ref in set(logo.DECISION_REF_RE.findall(record.decode("utf-8-sig"))):
                        decision = doc.parent.parent.parent / "decisions" / ref
                        if any(decision in tree for tree in history):
                            _read(decision, staged, history)
    return raw, deps


def describe(file, warnings, *, cache=None):
    path = logo.PROJECTS / file["path"]
    try:
        raw, deps = snapshot(file["path"], cache=cache)
        digest = _sha(raw)
        if file.get("sha256", digest) != digest or file.get("record_sha256") != deps.get("record.json"):
            raise ValueError
        seconds, nanos = divmod(path.stat().st_mtime_ns, 1_000_000_000)
        stamp = datetime.fromtimestamp(seconds).isoformat(" ", timespec="seconds")
        file.update(sha256=digest, dependencies=deps, updated=f"{stamp}.{nanos:09d}")
        if path.suffix == ".svg":
            root = ET.fromstring(raw.decode("utf-8-sig"))
            _, _, w, h = logo.svg_viewbox(root, path.name)
            file["size"] = f"{w:g}×{h:g}"
            file["colors"] = list(dict.fromkeys(c.upper() for c in logo.svg_colors(raw.decode("utf-8-sig"))))[:16]
        elif path.suffix == ".gif":
            info = gif_check._inspect(raw)
            file["size"] = f"{info['width']}×{info['height']}"
            file["frames"] = info["decoded_frames"]
        else:
            fmt = importer.sniff(raw)
            if fmt not in ("png", "jpg", "webp"):
                raise ValueError
            if fmt == "png" and len(raw) >= 24:
                file["size"] = f"{int.from_bytes(raw[16:20], 'big')}×{int.from_bytes(raw[20:24], 'big')}"
    except (OSError, logo.LogoError, ValueError, ET.ParseError, OverflowError, RecursionError) as exc:
        file.pop("historical", None)
        file.update(missing=True, selected=False, sha256="", preview_error="原件或依赖待核对")
        if isinstance(exc, asset_sources.HistoryConflict):
            warnings.append(f"{file['path']} 原件或登记与已提交、已暂存的记录不符，请核实原稿")
        else:
            warnings.append(f"{file['path']} 无法核对，检查格式、大小、文件及素材登记")


def _convert(raw, fmt, animated):
    size = "440x320>"
    cmd = ["magick", *importer.MAGICK_LIMITS, "-limit", "width", str(importer.MAX_SIDE),
           "-limit", "height", str(importer.MAX_SIDE), "-regard-warnings"]
    if animated:
        cmd += ["gif:-", "-coalesce", "-thumbnail", size, "-strip", "-loop", "0", "gif:-"]
    else:
        cmd += [f"{fmt}:-[0]", "-auto-orient", "-thumbnail", size, "-strip", "png:-"]
    return subprocess.run(cmd, input=raw, timeout=20, check=True, capture_output=True).stdout


def _render(file, dest, *, cache=None):
    cache = {} if cache is None else cache
    blob, deps = snapshot(file["path"], cache=cache)
    if file["sha256"] != _sha(blob) or file["dependencies"] != deps:
        raise logo.LogoError("生成期间原件发生变化")
    path = logo.PROJECTS / file["path"]
    fmt = path.suffix[1:].replace("jpeg", "jpg")
    key = _sha(json.dumps([file["sha256"], deps, file["motion"], path.parent.parent.name == "covers"],
                          sort_keys=True).encode())
    png, gif = dest / f"{key}.png", dest / f"{key}.gif"
    if not png.is_file():
        if fmt == "svg":
            root, embedded = _svg(blob, path, False, asset_sources.brand_history(path, cache), embed=True)
            if embedded != {k: v for k, v in deps.items() if k != "record.json"}:
                raise logo.LogoError("封面素材发生变化")
            svg = ET.tostring(root, encoding="unicode")
            still = motions.frame_svg(svg, None) if file["motion"] else svg
            result = subprocess.run(["resvg", "--skip-system-fonts", "-w", "440", "-h", "320", "-", "-c"],
                                    input=still.encode(), cwd=dest, capture_output=True, timeout=15, check=True)
            poster = result.stdout
        else:
            poster = _convert(blob, fmt, False)
        if importer.sniff(poster) != "png":
            raise ValueError
        png.write_bytes(poster)
        if file["motion"]:
            try:
                if fmt == "svg":
                    cfg = dict(motions.motion_config(), gif_size=320, fps=10, gif_background="none")
                    _, seconds, _ = motions.frame_times(svg, 2)
                    if seconds > cfg["max_seconds"]:
                        raise ValueError
                    motions.build_gif(svg, gif, cfg)
                elif fmt == "gif":
                    gif.write_bytes(_convert(blob, fmt, True))
            except (ValueError, OSError, logo.LogoError, subprocess.SubprocessError):
                gif.unlink(missing_ok=True)
    file["thumb"] = "assets/" + png.name
    if gif.exists():
        file["animation"] = "assets/" + gif.name
    elif file["motion"]:
        file["preview_error"] = "动效未生成，仅供查看静态画面"


def _markdown(data):
    from asset_catalog import KINDS, STATES, file_state, target_name

    esc = logo.markdown_text

    lines = ["# 视觉资产清单", "", f"{esc(data['repository'])} · {data['generated']} · {len(data['items'])} 项",
             "", "本机快照。引用仅记录设计用途，使用前请核实原件、许可及实际采用情况。", ""]
    invalid = []
    for kind, category in KINDS.items():
        group = [i for i in data["items"] if i["kind"] == kind]
        if not group:
            continue
        lines += [f"## {category}", ""]
        for item in group:
            files = [f for f in item["files"] if f["matched"]]
            title = (files[0].get("title") if files else None) or item["title"]
            scope = "共享" if item.get("shared") else item.get("work") or item.get("project")
            if item.get("history_only"):
                scope = "待核对的原引用，见文末"
            lines += ["### " + esc(title), "",
                      esc(" · ".join(filter(None, (item["id"], scope,
                          None if item.get("history_only") else item.get("episode"))))), ""]
            if item.get("pin_hint"):
                lines += [esc(item["pin_hint"]), ""]
            if files and files[0].get("thumb"):
                lines += [f'<img src="{files[0]["thumb"]}" alt="{logo.html.escape(title, quote=True)}" width="192">', ""]
            for f in files:
                parts = (STATES[file_state(item, f)], f.get("hit_reason"), f["version"],
                         f.get("title"), f["label"], f["path"], "仅本地（未跟踪）" if f.get("untracked") else "")
                lines.append("- " + esc(" · ".join(filter(None, parts))))
                for n in f.get("matched_links", []):
                    link = item["links"][n]
                    if link["valid"]:
                        label = "多稿候选（未确认采用）" if link["candidates"] > 1 else "引用"
                        lines.append(f"  - {label} " + esc(target_name(link)))
            invalid.extend(link for n, link in enumerate(item["links"]) if not link["valid"]
                           and ("matched_issues" not in item or n in item["matched_issues"]))
            lines.append("")
    # 原路径可能已丢失或指向另一张图。把旧引用单列，不能挂在当前同名稿下。
    shown = {item["id"] for item in data["items"]}
    invalid.extend(link for link in data.get("unresolved", []) if link["op"] == "link" and link["id"] not in shown)
    if invalid:
        lines += ["## 待复核的引用", ""]
        for link in invalid:
            lines.append("- " + esc(f"{target_name(link)} · {link['path']} · 原件 SHA-256 {link['sha256']}"))
        lines.append("")
    if data["warnings"]:
        lines += ["## 待核对", ""] + ["- " + esc(w) for w in data["warnings"]]
    return "\n".join(lines) + "\n"


def publish(data):
    """单次生成独立目录；最后一次改名才让整份可见。不复用同名仓库曾经生成的页面。"""
    import asset_gallery

    root = logo.CACHE / "_assets"
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=root, prefix=".building-") as td:
        folder = Path(td)
        dest = folder / "assets"
        dest.mkdir()
        cache = {}
        for item in data["items"]:
            for f in item["files"]:
                if f.get("missing"):
                    continue
                try:
                    _render(f, dest, cache=cache)
                except (ValueError, OSError, ET.ParseError, logo.LogoError, subprocess.SubprocessError, RecursionError):
                    f["preview_error"] = "预览不可用，请核对原件和本机渲染工具"
                if f.get("preview_error"):
                    data["warnings"].append(f"{f['path']} · {f['preview_error']}")
        (folder / "index.html").write_text(asset_gallery.render(data), encoding="utf-8")
        (folder / "ASSETS.md").write_text(_markdown(data), encoding="utf-8")
        (folder / "index.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        final = root / (datetime.now().strftime("%Y%m%d-%H%M%S-") + folder.name.removeprefix(".building-"))
        os.rename(folder, final)
    return {"html": str(final / "index.html"), "markdown": str(final / "ASSETS.md"),
            "json": str(final / "index.json"), "count": len(data["items"]), "warnings": data["warnings"]}
