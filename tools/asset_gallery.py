"""一份可离线打开的只读画廊。生成预览图和收集仓库数据由 asset_catalog 负责。"""
from __future__ import annotations

import hashlib
import json
import re
from base64 import b64encode


def _fields(row: dict, names: str) -> dict:
    return {k: row[k] for k in names.split() if k in row}


_LINK = "work episode frame cut path sha256 version"


def _file(row: dict) -> dict:
    result = _fields(row, "path version title label frame untracked selected released historical motion source rights tags sha256 size "
                          "colors missing version_issue updated matched matched_owner matched_links pinned hit_reason search preview_error")
    # 只给浏览器分配缓存图地址。原件路径即使碰巧像网址也只作文字。
    for field, ext in (("thumb", "png"), ("animation", "gif")):
        path = row.get(field)
        if isinstance(path, str) and re.fullmatch(r"assets/[0-9a-f]{64}\." + ext, path):
            result[field] = path
    return result


def _item(row: dict) -> dict:
    result = _fields(row, "id title kind project name work episode shared tags summary rights uid "
                          "state link_issue matched_issues history_only pin_hint warnings updated search owner_search platforms live_on")
    result["files"] = [_file(f) for f in row["files"]]
    result["links"] = [_fields(link, _LINK + " valid search candidates")
                       for link in row.get("links", [])]
    return result


def render(data: dict) -> str:
    """只嵌入明确用于展示和筛选的数据，不能用任意设计字段拼 HTML。"""
    from asset_catalog import KINDS, STATES

    view = _fields(data, "repository warnings generated total sort")
    view.update(kinds=KINDS, states=STATES)
    view["items"] = [_item(row) for row in data["items"]]
    view["orphan_issues"] = [_item(row) for row in data.get("orphan_issues", [])]
    shown = {item["id"] for item in view["items"]}
    view["unresolved"] = [_fields(link, _LINK) for link in data.get("unresolved", [])
                          if link["op"] == "link" and link["id"] not in shown]
    payload = json.dumps(view, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    def digest(value: str) -> str:
        return b64encode(hashlib.sha256(value.encode()).digest()).decode()

    head = _PAGE.replace("SCRIPT_DIGEST", digest(_SCRIPT)).replace("STYLE_DIGEST", digest(_STYLE))
    return (head + "<style>" + _STYLE + "</style>" + _BODY + '<script id="catalog" type="application/json">'
            + payload + "</script>\n<script>" + _SCRIPT + "</script>\n</body>\n</html>\n")


_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; img-src 'self'; style-src 'sha256-STYLE_DIGEST'; script-src 'sha256-SCRIPT_DIGEST'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>设计画廊 · 印夏 YìnXià</title>
"""

_STYLE = r"""
:root { --paper:#f8f7f2; --ink:#26241f; --gray:#6a675f; --rule:#e0ded5; --red:#ad3926;
  --serif:"Songti SC","Noto Serif CJK SC","STSong",serif; color:var(--ink); background:var(--paper);
  font:15px/1.55 system-ui,"PingFang SC","Microsoft YaHei",sans-serif; font-variant-numeric:tabular-nums }
* { box-sizing:border-box }
body,h1,h2,p,dl,dd { margin:0 }
[hidden] { display:none!important }
header,main,footer { width:min(1440px,91%); margin:auto }
body { overflow-wrap:anywhere }
button,input,select { font:inherit; color:inherit; min-width:0 }
button,select { cursor:pointer }
button,fieldset { background:none; border:0; margin:0; padding:0 }
button:disabled { opacity:.4; cursor:default }
button:hover:not(:disabled) { color:var(--red) }
:focus-visible { outline:3px solid var(--red); outline-offset:3px }
svg { width:18px; height:18px; fill:none; stroke:currentColor; stroke-linejoin:round; stroke-linecap:round;
  stroke-width:1.65; flex:none }
header,.brand,.line,.heading,.toolbar,.cardtitle,.controls { display:flex; gap:10px; align-items:center }
header,.heading,.toolbar,.cardtitle { justify-content:space-between }
header { padding:21px 0; border-bottom:1px solid var(--rule); font-size:14px; color:var(--gray) }
.brand { font:700 21px var(--serif); letter-spacing:.02em; white-space:nowrap; color:var(--ink) }
.seal { color:white; background:var(--red); border-radius:6px 5px 6px 4px; width:33px; text-align:center;
  line-height:33px; font-size:22px; box-shadow:inset 0 0 0 2px var(--red),inset 0 0 0 3px #ffffff91 }
header .line { min-width:0 }
#repo { text-overflow:ellipsis; overflow:hidden; white-space:nowrap }
.heading { padding:35px 0 24px }
h1 { font:700 clamp(28px,3vw,37px)/1.22 var(--serif); letter-spacing:.05em }
#count { margin-top:6px; font-size:14px; color:var(--gray) }
.search { background:white; padding:0 14px; color:var(--gray); width:min(460px,48%); border-radius:10px;
  border:1px solid #d6d4ca; box-shadow:0 2px 4px #42372105 }
.search:focus-within { border-color:var(--red); box-shadow:0 0 0 3px #ad39261a }
#q { height:46px; width:100%; background:none; color:var(--ink); border:0; outline:0 }
kbd { border:1px solid var(--rule); border-radius:4px; padding:0 6px; background:var(--paper); font-size:13px }
.toolbar { align-items:flex-start; gap:12px; margin-bottom:24px }
.filters { display:flex; gap:8px; flex-wrap:wrap; min-width:0 }
select,.action { background:white; border:1px solid var(--rule); padding:7px 13px; border-radius:8px;
  min-height:38px; font-size:14px; text-overflow:ellipsis }
select { max-width:200px; padding-right:6px }
select:hover,.action:hover:not(:disabled) { border-color:#bdb7ac }
.filters select.active { color:var(--red); border-color:#ca9789; background:#fff5ef }
#clear { font-size:14px; color:var(--red); padding:0 6px }
#order { background:transparent; border:0; font-weight:550; padding-left:0; flex:none }
details { font-size:14px; margin:0 0 22px }
summary { cursor:pointer }
.warning,details { color:#92401c; background:#fff0db; border-radius:8px; padding:9px 14px }
section { margin:0 0 32px }
section h2 { font-size:18px; margin:26px 0 14px }
section h2 small { color:var(--gray); font-weight:400; font-size:14px; margin-left:10px }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(min(100%,248px),1fr)); gap:22px 18px }
.card { overflow:hidden; border:1px solid var(--rule); border-radius:13px; background:#fff; text-align:left;
  display:flex; flex-direction:column; align-items:stretch; transition:box-shadow .16s,border-color .16s }
.card:hover:not(:disabled) { border-color:#b7aca2; box-shadow:0 6px 24px #35240d0e }
.canvas { display:grid; place-items:center; position:relative; color:var(--gray); background:#f1f0eb;
  background-image:repeating-conic-gradient(#00000006 0 25%,transparent 0 50%); background-size:20px 20px }
.card .canvas { aspect-ratio:4/3; border-bottom:1px solid #00000008 }
.canvas img { width:100%; height:100%; position:absolute; object-fit:contain; padding:6% }
.canvas .missing { text-align:center; max-width:80%; font-size:14px; color:inherit; padding:20px 0 }
.badge { background:#fffffff2; border:1px solid #30282014; border-radius:6px; font-size:12px; line-height:22px;
  position:absolute; top:10px; left:10px; padding:0 8px; color:var(--ink) }
.stamp { left:auto; right:10px; color:var(--red) }
.cardinfo { display:grid; gap:6px; padding:14px 15px 16px }
.cardtitle { font-size:16px; font-weight:600 }
.truncate { display:block; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; min-width:0 }
.state { flex:none; font-size:12px; font-weight:500; color:var(--gray) }
.meta { font-size:13px; color:var(--gray) }
.chosen { color:#286146 }
.alert { color:var(--red) }
.more { display:block; margin:20px auto }
.empty { text-align:center; border:1px dashed #ccc8bd; border-radius:12px; padding:64px 12px }
.empty p { color:var(--gray); margin:6px auto 18px }
footer { padding:18px 0 32px; border-top:1px solid var(--rule); color:var(--gray); font-size:13px }
dialog { width:min(990px,94vw); max-height:92vh; padding:0; color:var(--ink); background:white;
  border:0; border-radius:17px; box-shadow:0 20px 80px #29231926 }
dialog::backdrop { background:#25211c70 }
body:has(dialog[open]) { overflow:hidden }
.top { padding:15px 20px; border-bottom:1px solid var(--rule); position:sticky; top:0; background:white; z-index:1 }
.top h2 { font-size:20px; flex:1; max-height:16vh; overflow:auto }
#close { font-size:25px; width:36px; height:36px; flex:none; line-height:1; background:var(--paper); border-radius:50% }
.split { display:grid; grid-template-columns:minmax(0,1.25fr) minmax(320px,1fr); gap:25px; padding:24px }
.stage { align-self:start; position:sticky; top:88px; min-width:0 }
#poster { height:min(43vh,390px); border-radius:10px }
#poster.dark { background:#252725; color:#e0ded5 }
.controls { flex-wrap:wrap; font-size:14px; padding:12px 0 }
.controls span { flex:1 }
#play { background:var(--red); color:white; border-color:var(--red) }
#variant { width:100%; max-width:none; flex:1 }
#info { min-width:0; font-size:14px }
#info p { margin-bottom:10px }
dl { display:grid; grid-template-columns:5em minmax(0,1fr); gap:9px; padding:14px 0; border-top:1px solid var(--rule) }
dt { color:var(--gray) }
dd { white-space:pre-wrap }
code { font:13px/1.45 ui-monospace,monospace; user-select:all }
.copy { color:var(--red); margin-left:10px; font-size:13px }
.swatch { display:inline-block; width:14px; height:14px; border-radius:50%; vertical-align:-2px;
  margin-right:6px; border:1px solid #0002 }
.color { display:inline-block; margin-right:10px }
@media (max-width:800px) {
  .split { display:block; padding:14px }
  .stage { position:static; margin-bottom:18px }
  #poster { height:30vh }
  .top { padding:10px 14px }
  .filters select { max-width:150px }
}
@media (max-width:620px) {
  header { padding:14px 0 }
  .brand { font-size:18px }
  .heading { align-items:stretch; flex-direction:column; gap:16px; padding:22px 0 12px }
  .search { width:100% }
  kbd { display:none }
  #q { font-size:16px; height:42px }
  .filters { display:contents }
  .toolbar { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; margin-bottom:16px }
  #clear { grid-column:1/-1; min-height:36px; order:1 }
  .filters select,#order { width:100%; max-width:none; font-size:13px }
  .grid { gap:14px }
  dialog { width:96vw; max-width:none }
  .controls { gap:6px }
  .controls button { padding:6px 9px }
}
"""

_BODY = r"""
</head>
<body>
<header>
  <div class="brand"><span class="seal" aria-hidden="true">印</span>印夏 YìnXià</div>
  <div class="line">
    <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>
    <span id="repo"></span>
  </div>
</header>
<main>
  <div class="heading">
    <div><h1>设计画廊</h1><div id="count" role="status"></div></div>
    <label class="search line">
      <svg aria-hidden="true" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></svg>
      <input type="search" id="q" aria-label="搜索画廊" placeholder="搜索名称、标签、用途或稿号" autocomplete="off" spellcheck="false">
      <kbd aria-hidden="true">/</kbd>
    </label>
  </div>
  <div class="toolbar" role="group" aria-label="筛选和排序">
    <div class="filters">
      <select id="kind" aria-label="类型"><option value="">全部类型</option></select>
      <select id="work" aria-label="所属或引用的作品、项目"><option value="">全部作品与项目</option></select>
      <select id="episode" aria-label="所属或引用的分集"><option value="">全部分集</option></select>
      <select id="frame" aria-label="画幅或版式"><option value="">全部画幅与版式</option></select>
      <select id="cut" aria-label="引用剪辑版"><option value="">全部剪辑版</option></select>
      <select id="linked" aria-label="引用范围"><option value="">不限引用</option>
        <option value="yes">仅看引用</option></select>
      <select id="state" aria-label="状态"><option value="">全部状态</option></select>
      <select id="motion" aria-label="动态或静态"><option value="">动静不限</option>
        <option value="yes">动态</option><option value="no">静态</option></select>
      <button id="clear" hidden>清空筛选</button>
    </div>
    <select id="order" aria-label="排序"><option value="relevance">相关度优先</option>
      <option value="recent">最近更新</option><option value="title">按名称</option></select>
  </div>
  <details id="alerts" hidden><summary></summary></details>
  <noscript>请允许此本地页面运行 JavaScript 以浏览画廊。</noscript>
  <div id="results"></div>
</main>
<footer>本地快照<span id="time"></span>　选定与引用仅记录设计侧信息。复用前请核对使用条件，实际采用以制作方记录为准。</footer>
<dialog id="details" aria-labelledby="title">
  <div class="top line"><h2 id="title"></h2><button id="close" aria-label="关闭" autofocus>×</button></div>
  <div class="split">
    <div class="stage">
      <div class="canvas" id="poster"></div>
      <div class="controls">
        <button class="action" id="play">播放动效</button><span id="media"></span>
        <button class="action" id="dark" aria-pressed="false">深色底</button>
      </div>
      <div class="line" id="picker">
        <button class="action" id="prev" aria-label="上一份">‹</button>
        <select id="variant" aria-label="稿次与变体"></select>
        <button class="action" id="next" aria-label="下一份">›</button>
      </div>
    </div>
    <div id="info"></div>
  </div>
</dialog>
"""

_SEARCH = r"""
const {kinds, states} = data;
const join = (...parts) => parts.filter(Boolean).join(" · ");
const targetName = l => join(l.work, l.episode, l.frame && "画幅 " + l.frame, l.cut && "剪辑版 " + l.cut);
const norm = s => s.normalize("NFKC").toLowerCase();
const compare = new Intl.Collator("zh", {numeric:true}).compare;
// 检索的最小单位是一份稿及其有效引用。空设计保留一项占位以便发现缺损。
// 作品名为单行文本，使用换行符区分共享筛选和任何真实名称。
const works = new Set(), episodes = new Set(), frames = new Set(), cuts = new Set();
const sharedOnly = "\n", names = Object.create(null);
const rows = data.items.concat(data.orphan_issues).map(item => {
  const project = item.project && !item.uid ? "\n" + item.project : "";
  if (project) {
    names[project] = join(item.project.startsWith("series:") ? "系列" : "品牌", item.name !== item.project && item.name, item.project);
    works.add(project);
  }
  const linksByPath = new Map(), invalid = new Set(item.links);
  for (const l of item.links) {
    if (!l.valid) continue;
    if (!linksByPath.has(l.path)) linksByPath.set(l.path, []);
    linksByPath.get(l.path).push(l);
  }
  const files = (item.files.length ? item.files : [null]).map((f, i) => {
    const links = !f || f.missing || !f.sha256 ? [] :
      (linksByPath.get(f.path) || []).filter(l => l.sha256 === f.sha256 && l.version === f.version);
    for (const l of links) invalid.delete(l);
    // 详情保留全部引用，页面二次筛选只在同一条命令行命中范围中做。
    const allowed = f?.matched_links && new Set(f.matched_links.map(j => item.links[j]));
    const scopes = allowed ? links.filter(l => allowed.has(l)) : links;
    if (f?.matched !== false) {
      if (f?.matched_owner !== false && !item.history_only) {
        works.add(item.work); episodes.add(item.episode); frames.add(f?.frame); frames.add(f?.label);
      }
      for (const s of scopes) {
        works.add(s.work); episodes.add(s.episode); frames.add(s.frame); cuts.add(s.cut);
      }
    }
    return {f, i, links, scopes, updated:f?.updated ?? "",
            search:(item.search ?? norm(join(item.title, item.id, item.project))) + " " +
                   (f?.search ?? norm(join(f?.version, f?.label, f?.path)))};
  });
  // 原路径可能已被新稿占用。待核记录单独匹配，绝不附着在同路径的稿件上。
  const issues = item.matched_issues ? item.matched_issues.map(n => item.links[n]) : [...invalid];
  for (const s of issues) {
    works.add(s.work); episodes.add(s.episode); frames.add(s.frame); cuts.add(s.cut);
  }
  return {item, files, project, invalid:new Set(issues)};
});
function displayState(item, f) {
  if (f?.version_issue && !f.historical) return "issue";
  if (item.state === "issue" && item.kind === "logo" && f?.released)
    return f.historical ? "historical" : "released";
  if (["archived","disabled","reference","issue"].includes(item.state)) return item.state;
  return f?.historical ? "historical" : f?.released ? "released" : f?.selected ? "selected" : "draft";
}
function hasState(item, f, state) {
  if (state === "issue" && f?.version_issue) return true;
  const actual = displayState(item, f);
  return state === actual || (state === "selected" && actual === "released" && f.selected) ||
    (state === "released" && actual === "historical");
}
function query({q="", kind, work="", episode, frame, cut, linked, state, motion, order}) {
  const text = norm(q).trim();
  const words = text.split(/\s+/).filter(Boolean);
  const byProject = work.startsWith("\n") && work !== sharedOnly;
  const target = byProject || work === sharedOnly ? "" : work;
  const scoped = target || episode || linked || frame || cut;
  const inScope = s => (!target || target === s.work) && (!episode || episode === s.episode);
  const matches = (l, rest) => inScope(l) && (!frame || l.frame === frame) &&
    (!cut || l.cut === cut) && rest.every(w => (l.search ?? norm(join(l.work,l.episode,l.frame,l.cut))).includes(w));
  const result = [];
  for (const row of rows) {
    const {item, files} = row;
    if (kind && item.kind !== kind || work === sharedOnly && !item.shared ||
        byProject && work !== row.project) continue;
    const issues = [...row.invalid].filter(l => {
      const common = norm(join(item.id, l.path, l.version));
      return matches(l, words.filter(w => !common.includes(w)));
    });
    if (item.history_only || state === "issue" && item.link_issue && (issues.length || scoped || item.state !== "issue")) {
      if (state && state !== "issue" || linked || !issues.length ||
          (!state && data.orphan_issues.includes(item)) ||
          (motion && (item.id.startsWith("_visual/") || item.kind === "unknown" ||
                      (item.kind === "motion") !== (motion === "yes")))) continue;
      const first = {f:null, i:0, updated:"", links:[], targets:[], reason:"原引用待核"};
      const old = {id:item.id, kind:item.kind, title:item.id, state:"issue", files:[], links:issues, history_only:true};
      result.push({...row, item:old, title:old.title,
                   files:[first], hits:[first], first, invalid:new Set(issues), rank:7});
      continue;
    }
    const hits = [];
    for (const v of files) {
      const {f, scopes, search} = v;
      if (f?.matched === false || (state && !hasState(item, f, state))) continue;
      if (motion && (!f || Boolean(f.motion) !== (motion === "yes"))) continue;
      const rest = words.filter(w => !search.includes(w));
      const owner = !linked && !cut && f?.matched_owner !== false && inScope(item) &&
        (!frame || frame === f?.frame || frame === f?.label) && rest.every(w => item.owner_search?.includes(w));
      const targets = scopes.filter(l => matches(l, rest));
      if (!owner && !targets.length) continue;
      const pinned = targets.length > 0 && Boolean(scoped || !owner || f?.pinned);
      let reason = "";
      if (pinned) reason = episode ? "本集引用" : target ? "作品引用" : "固定引用";
      else if (owner && (target || episode)) reason = episode ? "归属本集" : "归属作品";
      if (!scoped && f?.hit_reason && scopes.length === targets.length) reason = f.hit_reason;
      else if (targets.some(l => l.candidates > 1)) reason = join(reason, "多稿候选");
      hits.push({...v, targets, reason, pinned});
    }
    if (hits.length) {
      hits.sort((a,b) => Number(b.pinned) - Number(a.pinned) ||
                         Number(!!b.f?.selected) - Number(!!a.f?.selected));
      if (order === "recent") hits.sort((a,b) => b.updated.localeCompare(a.updated));
      const title = hits[0].f?.title || item.title;
      const exact = text && [title, item.id, item.id.split("/").pop()].some(t => norm(t) === text);
      const rank = 8 * Number(["disabled","archived"].includes(item.state)) + 4 * Number(!hits[0].pinned) +
                   2 * Number(!exact) + Number(!hits[0].f?.selected);
      const otherPin = !scoped && (text || item.pin_hint) &&
        files.some(v => v.f !== hits[0].f && v.links.length);
      result.push({...row, title, hits, first:hits[0], rank, otherPin,
                   invalid:new Set(linked ? [] : issues)});
    }
  }
  if (order === "recent") result.sort((a,b) => b.first.updated.localeCompare(a.first.updated));
  else if (order === "title") result.sort((a,b) => compare(a.title,b.title));
  else result.sort((a,b) => a.rank - b.rank);
  return result;
}
"""

_SCRIPT = r"""
"use strict";
const el = id => document.getElementById(id);
const data = JSON.parse(el("catalog").textContent);
""" + _SEARCH + r"""
function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}
function action(label, fn) {
  const b = make("button", "action", label);
  b.onclick = fn;
  return b;
}
function addOptions(select, values, names) {
  for (const v of [...new Set(values)].filter(Boolean).sort(compare))
    select.add(new Option(names?.[v] || v, v));
}
function warnings(parent, list) {
  for (const text of list || []) parent.append(make("p", "warning", text));
}

el("repo").textContent = data.repository || "本地设计仓";
if (data.generated) el("time").textContent = " · " + data.generated;
if (data.warnings?.length || data.unresolved.length) {
  const alerts = el("alerts");
  alerts.hidden = false;
  alerts.firstElementChild.textContent = join(data.warnings?.length && data.warnings.length + " 条提醒",
    data.unresolved.length && data.unresolved.length + " 条待核引用未关联到结果");
  warnings(alerts, data.warnings);
  for (const l of data.unresolved) alerts.append(oldReference(l));
}
addOptions(el("kind"), rows.map(row => row.item.kind), kinds);
if (data.items.some(x => x.shared)) el("work").add(new Option("共享设计", sharedOnly));
addOptions(el("work"), works, names);
addOptions(el("episode"), episodes);
addOptions(el("frame"), frames);
addOptions(el("cut"), cuts);
for (const id of ["frame","cut"]) el(id).hidden = el(id).options.length === 1;
addOptions(el("state"), Object.keys(states), states);
el("order").value = data.sort || "relevance";

function art(parent, f, playing=false) {
  const src = playing ? f?.animation : f?.thumb;
  const reason = f?.preview_error || (f?.missing ? "原件待核对" : f ? "暂无预览" : "暂无稿件");
  const message = make("span", "missing", reason);
  if (!src || f.missing) { parent.append(message); return; }
  const image = make("img");
  image.loading = parent.id === "poster" ? "eager" : "lazy";
  image.alt = "";
  image.onerror = () => {
    message.textContent = "预览文件无法读取";
    image.replaceWith(message);
  };
  image.src = src;
  parent.append(image);
}
function ownership(item) {
  const project = item.name || item.project;
  return join(item.shared ? "共享" : "", project, item.work !== project && item.work !== item.project && item.work,
              item.episode);
}
function card(row) {
  const {item, files, first:{f, i, updated, reason}} = row;
  const b = make("button", "card");
  b.setAttribute("aria-haspopup", "dialog");
  b.onclick = () => openDetails(row);
  const canvas = make("span", "canvas");
  art(canvas, f);
  if (f?.motion) canvas.append(make("span", "badge", "动态"));
  if (i && row.hits.length < files.length) canvas.append(make("span", "badge stamp", "匹配其他稿"));
  const info = make("span", "cardinfo");
  const title = make("span", "cardtitle");
  title.append(make("span", "truncate", row.title));
  const state = displayState(item, f);
  const tone = state === "issue" ? "alert" : ["selected","released"].includes(state) ? "chosen" : "";
  if (state !== "reference") title.append(make("span", "state " + tone, states[state]));
  const context = item.history_only ? targetName([...row.invalid][0]) : ownership(item);
  info.append(title, make("span", "meta truncate", join(kinds[item.kind] || item.kind, context)));
  const version = join(f?.version, f?.label) || f?.path?.split("/").pop() || item.id;
  const extra = el("order").value === "recent" ? updated.slice(0,10) :
    (item.files.length > 1 ? "共 " + item.files.length + " 份" : "");
  info.append(make("span", "meta truncate", join(version, extra)));
  if (f?.untracked) info.append(make("span", "meta", "仅本地（未跟踪）"));
  if (row.otherPin) info.append(make("span", "meta", "另有固定稿，请按作品和分集筛选，选择“仅看引用”。"));
  const multi = row.hits.some(h => h.targets.some(l => l.candidates > 1));
  const hint = join(reason, multi && !reason.includes("多稿候选") && "多稿候选",
                    !item.history_only && row.invalid.size && "引用待核对");
  if (hint) info.append(make("span", multi || row.invalid.size ? "meta alert" : "meta chosen", hint));
  b.append(canvas, info);
  return b;
}
function section(list, label) {
  if (!list.length) return;
  const section = make("section");
  if (label) {
    const heading = make("h2", "", label);
    heading.append(make("small", "", String(list.length)));
    section.append(heading);
  }
  const grid = make("div", "grid");
  const more = action("", () => show(true));
  more.classList.add("more");
  let position = 0;
  function show(focus) {
    const batch = list.slice(position, position + 48).map(card);
    grid.append(...batch);
    position += batch.length;
    more.hidden = position === list.length;
    more.textContent = "继续显示（剩余 " + (list.length - position) + " 项）";
    if (focus) batch[0].focus();
  }
  show(false);
  section.append(grid, more);
  el("results").append(section);
}
const filters = document.querySelectorAll(".filters select");
function reset() {
  for (const select of filters) select.value = "";
  el("q").value = "";
  refresh();
  el("q").focus();
}
function refresh() {
  for (const select of filters) select.classList.toggle("active", !!select.value);
  el("clear").hidden = !el("q").value && ![...filters].some(s => s.value);
  const found = query(Object.fromEntries([...filters, el("q"), el("order")].map(s => [s.id, s.value])));
  const design = found.filter(r => r.item.kind !== "reference");
  const refs = found.filter(r => r.item.kind === "reference");
  const limit = data.total > data.items.length ? "快照收录前 " + data.items.length + " 项" : "";
  el("count").textContent = join(design.length + " 项设计", refs.length && refs.length + " 份参考", limit);
  el("results").replaceChildren();
  section(design, refs.length ? "设计" : "");
  section(refs, "参考素材");
  if (!found.length) {
    const empty = make("div", "empty");
    const filtered = !el("clear").hidden;
    empty.append(make("h2", "", filtered ? "没有匹配的设计" : "这份快照暂无内容"));
    if (filtered) empty.append(make("p", "", "试试更短的关键词，或放宽筛选条件。"), action("清空筛选", reset));
    el("results").append(empty);
  }
}

const dialog = el("details"), poster = el("poster"), picker = el("variant");
function field(parent, label, text, copy=false) {
  if (!text) return;
  const value = make("dd");
  if (copy) {
    const code = make("code", "", text);
    const button = action("复制", async () => {
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = "已复制";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        button.textContent = "请手动复制";
      }
    });
    button.className = "copy";
    button.setAttribute("aria-label", "复制" + label);
    value.append(code, button);
  } else value.textContent = text;
  parent.append(make("dt", "", label), value);
}
function oldReference(l) {
  const record = make("dl");
  field(record, "待核引用", targetName(l));
  field(record, "原稿号", l.version);
  field(record, "原路径", l.path, true);
  field(record, "原摘要", l.sha256, true);
  return record;
}
function describe({item, invalid}, {f, links, updated}, hit) {
  const info = el("info");
  info.replaceChildren();
  if (item.history_only) {
    info.append(make("p", "warning", "原引用待核，仅显示登记时的证据。"));
    const record = make("dl");
    field(record, "设计编号", item.id, true);
    info.append(record);
    for (const l of invalid) info.append(oldReference(l));
    return;
  }
  warnings(info, item.warnings);
  if (item.kind === "reference") info.append(make("p", "warning", "仅作参考，使用前请另核来源与许可。"));
  if (invalid.size) info.append(make("p", "warning", "有引用待核对，原记录单列在下方。"));
  if (hit?.reason) info.append(make("p", "chosen", hit.reason));
  if (item.summary) info.append(make("p", "", item.summary));
  const base = make("dl");
  field(base, "设计", join(kinds[item.kind] || item.kind, states[displayState(item, f)]));
  field(base, "归属", ownership(item));
  field(base, "目标平台", item.platforms?.join("、"));
  field(base, "已上线平台", item.live_on?.join("、"));
  field(base, "检索标签", item.tags?.join("、"));
  field(base, "设计编号", item.id, true);
  field(base, "固定标识", item.uid);
  info.append(base);
  if (f) {
    const current = make("dl");
    const choice = item.kind === "reference" ? "" : f.version_issue ? "本稿待核对" : f.historical ? "历史发布" :
      f.released ? "当前发布" : f.selected ? "本方已选" : "未选";
    field(current, "当前稿件", join(f.version, f.label, choice, f.missing && "原件待核对",
                                    f.untracked && "仅本地（未跟踪）"));
    const matches = new Set(hit?.targets);
    field(current, "本稿引用", links.map(l => join(hit?.pinned && matches.has(l) && "匹配",
      targetName(l), l.candidates > 1 && "多稿候选（" + l.candidates + " 份）")).join("\n"));
    field(current, "来源", f.source);
    field(current, "本稿标签", f.tags?.join("、"));
    field(current, "更新", updated.slice(0,19));
    field(current, "相对路径", f.path, true);
    field(current, "SHA-256", f.sha256, true);
    const colors = make("dd");
    for (const c of f.colors || []) {
      if (!/^#[a-f0-9]{6}$/i.test(c)) continue;
      const dot = make("span", "swatch");
      dot.style.backgroundColor = c;
      const swatch = make("span", "color", c);
      swatch.prepend(dot);
      colors.append(swatch);
    }
    if (colors.childElementCount) current.append(make("dt", "", "颜色"), colors);
    info.append(current);
  }
  const use = make("dl");
  field(use, "使用条件", f?.rights || item.rights || "待核对");
  info.append(use, make("p", "meta", "引用固定到具体稿件。引用和选定均不能证明已获许可或实际采用。"));
  for (const l of invalid) info.append(oldReference(l));
}
function openDetails(row) {
  const {item, files, hits, first} = row;
  el("picker").hidden = !item.files.length;
  picker.replaceChildren();
  const matched = new Map(hits.map(v => [v.i, v]));
  if (first.f) {
    for (const v of files) {
      const f = v.f;
      picker.add(new Option(join((v.i+1) + "/" + files.length, f.version, f.label || f.path.split("/").pop(),
                                 f.historical ? "历史发布" : f.selected && "已选", v.links.length && "有引用",
                                 matched.size !== files.length && matched.has(v.i) && "匹配"), v.i));
    }
    picker.selectedIndex = first.i;
  }
  function change(index) {
    const v = files[index];
    picker.selectedIndex = index;
    el("prev").disabled = index === 0;
    el("next").disabled = index === files.length - 1;
    const f = v.f, play = el("play");
    el("title").textContent = f?.title || item.title;
    const playable = !!(f?.motion && f.animation && !f.missing);
    play.hidden = !playable;
    el("media").textContent = join(f?.size, f?.motion && !playable && "暂无动态预览");
    let playing = false;
    function paint() {
      poster.replaceChildren();
      art(poster, f, playing);
      play.textContent = playing ? "停止播放" : "播放动效";
    }
    play.onclick = () => { playing = !playing; paint(); };
    paint();
    describe(row, v, matched.get(index));
    dialog.scrollTop = 0;
  }
  el("prev").onclick = () => change(picker.selectedIndex - 1);
  el("next").onclick = () => change(picker.selectedIndex + 1);
  picker.onchange = () => change(picker.selectedIndex);
  change(first.i);
  dialog.showModal();
}
el("dark").onclick = () => {
  const dark = poster.classList.toggle("dark");
  el("dark").setAttribute("aria-pressed", String(dark));
  el("dark").textContent = dark ? "浅色底" : "深色底";
};
el("close").onclick = () => dialog.close();
dialog.onclose = () => {
  // 关闭事件可能在下一稿打开后才送达。
  if (!dialog.open) poster.replaceChildren();
};
el("clear").onclick = reset;
let timer;
el("q").oninput = () => { clearTimeout(timer); timer = setTimeout(refresh, 90); };
for (const select of [...filters, el("order")]) select.onchange = refresh;
document.addEventListener("keydown", e => {
  if (e.key === "/" && !dialog.open && !e.altKey && !e.ctrlKey && !e.metaKey && e.target !== el("q")) {
    e.preventDefault();
    el("q").focus();
  }
});
refresh();
"""
