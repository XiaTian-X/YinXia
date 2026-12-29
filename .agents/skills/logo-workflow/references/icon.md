# 应用图标与头像

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。图标说明和版本笔记提交后只追加。

App 图标、网站图标、社交头像从标志派生，但显示方式（满版底色、圆角或圆形裁切、16px）和表达（简化、只取一部分、换底色）都可能与标志不同。
它们不是标志的新版本，单独放在 `<slug>/icons/NNN-名称/`，有自己的版本、评审和决策，并记录依据的是哪个标志发布。
1. 新建：`./logo icon new <slug> <英文短名> --uses app,favicon,avatar --title "<中文名>"`（用途按需选；默认依据当前发布）。
   填写 `icon.md` 的“与标志的关系”（取自标志哪些元素、为什么不同）与“视觉说明”。
2. 起稿与迭代：`./logo icon version <slug> 001`。首个版本按标志自动排版起稿，底色在 `<g id="background">`、图形在 `<g id="foreground">`
   （Android 自适应图标据此拆层；没有分组时整张图当前景、品牌底色当背景）。16/32px 需要简化时在同一版本放 `small.svg`。
   颜色用色板，另可用配色模式的映射色与纯黑白（如品牌色底上的白色图形）；文字须转曲。提交后 `icon.svg` / `small.svg` 冻结。
3. 预览：`./logo icon preview <slug> 001[/v002]`（iOS 圆角、Android 圆形与分层安全区、16/32/64px、深色底、单色），**把图发给用户**；
   多个版本用 `./logo icon compare <slug> 001 [--mode mono]`。notes.md 的“与标志的差异”“自查”如实填写。
4. 选定：先 `./logo decision <slug> …` 记下为什么选这个版本，再 `./logo icon select <slug> 001 v002 --decision <编号>`。
   每个用途（app / favicon / avatar）同时只能由一个图标负责。图标是标志的延伸，风格可以与标志和系列不同，
   选定不要求系列评审；用户想和系列放在一起看时，可用 `./logo series compare <系列> --with <子品牌>=icon:001 [--with <母品牌>=icon:001]`。
5. 选定后，有 `latest/` 的项目运行 `./logo latest <slug>`（图标固定地址 `<slug>-icon-<编号-名称>-latest.svg`）。按[主流程](../SKILL.md#开始前)的要求预览、更新并检查。
   若使用声明逐项列出授权图样，check 会提醒尚未列入的新图标。询问许可人是否纳入，获准变更声明后更新配置并重新预览、生成、检查。获准提交时一并核对图标、固定副本和生成文件。
   `./logo export <slug> ios android favicon avatar` 改用选定的图标，manifest 记录每个用途来自哪个图标版本。
6. 标志出新发布后：`check` / `status` 会持续提醒，问用户后 `./logo icon follow <slug> 001 --result follow|keep --note "…"`；
   选择跟进时按新标志出新版本并选定，跟进才算完成。
7. 旧发布里的 `app-icon.svg` / `avatar.svg`：`./logo icon adopt <slug> rN avatar` 转成图标的 v001（注明来源），补写文档后照常选定。
