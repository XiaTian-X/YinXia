# 首页展示卡

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。先确认是否带标语、浅色和可选的深色底、短线颜色。系列成员已有骨架时，先核对是否套用。家族封面不能用作单品牌首页头图。

设计仓库首页的头图也是封面，属于**宣传资料**：仅供展示，不是标志或标志组合版式，不发版、不做系列评审。
- 平台 `readme`（1280×600，宽屏）与 `readme-narrow`（720×608，视口宽度不超过 1080px 时优先），平台尺寸即画布，不裁切。只能用矢量，颜色限色板及各配色的映射色。
- 在 GitHub 小屏页面、出现侧栏的布局和宽窄稿切换点两侧检查浅色与深色稿。按图片实际占宽换算标志尺寸，对照发布指南核对最小宽度和留白。视口还包含页边距与侧栏。
- 立项：`./logo cover new <slug> readme --platforms readme,readme-narrow --background <色名> [--rule <色名>] [--dark-background <色名> --dark-rule <色名> --dark-logo <配色>]`。
  系列已登记骨架时，按本人决定加 `--from-skeleton` 或 `--no-skeleton`。套用骨架的画幅不自动生成深色稿，逐幅核对。
  未套用骨架的画幅沿用原展示卡版式，标志居中、短线、生效标语图的各行居中；有 `slogan.svg` 时标志分组直接用它，不另放标语。给了 `--dark-background` 时另起深色稿 `<画幅>.dark.svg`（标语用 `tagline.dark.svg`，见[标语图](../../logo-workflow/references/tagline.md)）；有深色稿时每个首页头图画幅都要有。
- 标语分组 `<g id="tagline" data-source="…">`：由生效的标语图逐行嵌入，各行可以分别移动、缩放（`translate` / `scale`），字形和颜色不能改，每行出现且只出现一次，check 逐行核对指纹。与登记标语相同的转曲文字只能在标语分组里，不能在 content 里自排。
- 预览给用户看（`cover preview` 含深色稿一行），`cover status … live` 后 `./logo cover select <slug> <编号> --readme --decision <编号>` 设为首页头图（每个品牌一个，只记在 cover.toml；换头图须新的决策记录，`--readme --clear --decision <编号>` 取消；设为首页头图期间不能直接下线或改回草稿，先换掉或取消）。`[readme.hero]` 不能同时指定同一品牌。
- `./logo latest <slug>` 把设计稿去掉参考线写入 `latest/<slug>-card[-narrow][-dark]-latest.svg`（check 逐字节核对）。它是固定副本中唯一的宣传资料。首页用 `<picture>` 展示这张卡，取代头图和其下的标语图。按[看板与首页](../../../../README.md#生成看板与首页)先 `./logo index --preview`，确认后再生成、检查。引用片段注明“宣传资料，仅供展示，不可当作标志或标志组合使用”。
- 出新发布或换了生效的标语图：`cover sync-logo` 同时更新 Logo 与标语分组（各行位置不变、深色稿一并更新），预览给用户看后重新 `./logo latest`。设为首页头图的封面不跟上时 check 报错。
- 核对信息表第一行的主版原件，默认高 96px。根据 `guide.md` 的最小宽度核对实际尺寸，以及主版与边线和说明文字的留白。无法识别下限时按提示核实。旧配置 `[readme.card]` 已停用，按 `index` 与 `check` 的迁移提示处理。
- 是否授权展示卡由许可人决定。获准提交时核对新旧封面配置和说明、决策、固定副本、看板与首页，一并保存。
