# 标语图

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。`tagline.md` 和版本笔记提交后只追加。

只有标语、不含标志的排版有两种来源，**按用户的需要任选其一或同时使用**，先问用户：
- 和标志发布绑定：发布版式 `releases/rN/layouts/tagline.svg`，随发布冻结，适合出新发布时一起定稿；
- 独立管理：`<slug>/taglines/NNN-名称/`，单独出版本迭代、不出新发布，适合标志已发布后补做，或只调整标语排版。

1. `./logo tagline new <slug> <英文短名> --title "<中文名>"`（标语须已在当前发布登记），与用户填写 `tagline.md` 的“用途”“排版说明”。
2. 起稿：`./logo tagline version <slug> 001` 按登记的标语起稿，按中 / 拼 / 英排列、居中；同时有中文与拼音时，拼音逐音节居中注在对应汉字下方，与汉字合成一行注音组（封面里整组移动、缩放），汉字字距按“相邻音节不相撞”自动取最小值，英文另成一行。拼音须逐字分写登记，音节数与汉字对不上时报错（已冻结的发布改不了登记时，用 `--no-ruby` 按行起稿）。字体默认项目 `[fonts] used`，`--font` 可按顺序指定多个，或按字段指定（`--font 中文=lxgw-wenkai-medium,拼音=lxgw-pinyin-regular,英文=lxgw-wenkai-medium`），`--fill` 指定色板颜色；标语的纯文字写法见 [中文排版第 11 节](chinese-typography.md#11-标语)；
   没有字体能排的行会跳过并提示。之后默认基于最新版本，`--draft` 按登记的标语重新起稿。文字只能是登记的标语，用 `./logo outline --project <slug>` 转曲，颜色用色板。提交后 `tagline.svg` 冻结。
3. 预览：`./logo tagline preview <slug> 001[/v002]`（各配色、反白放深色底、首页 48px 与 24px 小尺寸），多个版本用 `./logo tagline compare <slug> 001`（附当前发布的 tagline.svg）；**图都发给用户**，notes.md 的“自查”如实填写。
4. 选定：先 `./logo decision` 记录理由，再 `./logo tagline select <slug> 001 v002 --decision <编号>`。同一项目只选定一个，选定另一个会自动取消原来的并留下记录；
   要改回发布里的 `tagline.svg`：`./logo tagline select <slug> --release --decision <编号>`。`./logo tagline list <slug>` 显示当前生效的是哪一份。已替换或取消的稿件仍可查询，之后有新稿再请用户决定是否选用。
5. 生效顺序：选定的独立标语图（文字须与该发布登记的标语一致）→ 发布里的 `tagline.svg` → 没有（引用片段改用标语文字）。
   latest/（仍是 `<slug>-tagline[-配色]-latest.svg`）、仓库首页、`./logo latest` 的引用片段、svg 导出与 `render` 都用生效的那份；选定或取消后，如已启用[展示卡](../../cover-workflow/references/readme-card.md)，核对是否需要同步并重新预览。按[看板与首页](../../../../README.md#生成看板与首页)核准后运行 `./logo latest <slug>`、`./logo index --preview`，确认再更新和检查，获准后一起提交。
   使用声明逐项列出授权图样时，check 会提醒尚未列入的标语图，是否纳入由许可人决定。
   首页展示卡等封面的深色稿要用深色版：`./logo tagline dark <slug> 001 v001 --map 浅色名=深色名,…` 生成同版本的 `tagline.dark.svg`（路径与 `tagline.svg` 逐一相同，只换色板色），预览给用户看后与版本一起提交，提交后冻结。
6. 发布的标语改了以后：不一致的独立标语图暂不生效（check 与 status 会提醒）；问用户后 `./logo tagline follow <slug> 001 --result follow|keep --note "…"`，
   跟进时 `./logo tagline version <slug> 001 --draft` 按新标语起稿并选定才算完成。标语没改的新发布不需要跟进。仅改拼音大小写时，独立标语图仍生效，仍须问是否跟进。改选或取消选定时，先前决定跟进的任务会保留。若用户决定停止跟进当前发布，用 `--result keep` 和 `--note` 记录新决定。
