---
name: logo-workflow
description: 印夏 YìnXià 的核心操作流，包括需求访谈、独立/系列立项、概念图与概念筛选、设计方向、迭代精修与自查、评审、决策记录、文字转曲与中文排版、发布、检查导出。
---

# Logo Workflow

> 所有 `./logo` 命令都在仓库根目录执行。首次使用前核对 [安装条件和写入范围](../../../README.md#安装)，再运行 `./logo setup`。重跑前保留自定义钩子与忽略规则。
> 先用 `./logo repo list` 确认目标设计仓库。`default` 在 `projects/`，其他仓库独立保存于 `repositories/<名称>/` 或登记路径；下文以 default 为例。操作其他仓库时统一使用 `./logo --repo <名称> …`，路径与 Git 提交位置替换为该仓库目录。`single` 每库一个独立品牌，系列须放在支持多品牌的 `workspace` 中。
> 设计工作只在对应的**设计仓库**内保存。按[设计仓提交检查](../../../README.md#核对设计仓库的提交)限定路径并复核暂存内容，提交、推送须分别获准。
> 任何中间产物（描摹、调试图、脚本）都放 `.cache/<slug>/`，不要放到根目录或项目目录。缓存内不允许符号链接；临时 Python 虚拟环境例外，放 `.cache/<名称>/` 或 `.cache/<slug>/<名称>/`（名称不与项目、系统缓存目录相同）。
> 设计仓库的 `repository.toml` 有 `[readme]` 时，`./logo index` 还会生成首页 `README.md`。每个品牌都有固定锚点 `#brand-<slug>`。有当前发布时展示头图和信息表，按实际情况列出品牌关系、标语、发布、文件、应用图标和动态标志。标志优先引用 `latest/`。没有当前发布时显示发布状态。首页还会按内容列出品牌导航、系列、字体和使用声明。头图默认是静态主版，`[readme.hero]` 可按项目短名改用选定的动态标志（`"motion:<编号>"`），生效的标语图（选定的独立标语图，否则发布的 `tagline.svg`）显示在头图下方、`slogan.svg` 列在信息表中。品牌有封面设为首页头图（展示卡，宣传资料）时，由它取代头图和标语图（见 4.8 节）。
> 可按项目短名在 `[readme.usage]` 填单行纯文本用途，在 `[readme.links]` 用数组按展示顺序列出主仓库、模板仓库或社交主页，每项填写单行 `label` 和完整的公开 HTTP/HTTPS 地址 `url`。
> 首页的 `title` 是完整标题，`[readme.names]`、`[readme.series]` 只填追加的补充名。使用声明由许可人确认后维护在 `notice`，新纳入图样时在记录表中加一行，不往已有段落里续写。获取原件前必读的条件可按项目短名填入 `[readme.before_download]`，链接到同页使用声明。其他工具不要补写成品。
> 发布、latest/ 或首页配置变化后，用 `./logo --repo <名称> index --preview` 核对看板和首页。遇到未确认改动或缺失，保留原状，核实来源、迁移要保留的内容并重新预览。只有用户明确同意替换或重建才使用 `index --confirm <预览摘要>`。正常刷新用 `index`，随后对同仓运行 `check`，核对声明、固定链接及文件摘要，将成品与来源一起提交。
> **设计方法**：怎么从简报得出概念、怎么画、怎么精修和自查，见 [references/design-method.md](references/design-method.md)；
> 标志里有汉字、拼音或中西混排时，再看 [references/chinese-typography.md](references/chinese-typography.md)。本文只管流程与命令。
> **模板占位必须在提交前填完**：新建的 direction.md、notes.md、release.md、guide.md、决策与概念记录提交后只能追加，
> 带着“（…）”提示或空字段提交会被钩子拦截。

**会话开始先运行 `./logo repo list` 和 `./logo status --all-repos`**（`--json` 供读取）；确认仓库后用 `./logo --repo <名称> status` 查看其待办。完整全局检查用 `./logo check --all-repos`。
把待办讲给用户，问从哪一项开始；用户提出新需求时再进入下面的访谈。

## 0. 需求访谈（任何设计之前）
**先问清楚再生成。** 用户提出做 Logo 时，不要直接画：按下面的轮次向用户提问（有提问工具时用选择题，每轮最多 4 题；
同一项超过 4 题就分轮问，用户已经说清的不再重复问），据答案建立对应结构的项目。brief.md 未填完时 `./logo direction` 会拒绝开始设计；系列成员还须系列规则 series.md 已填完。

| 轮次 | 问什么 | 答案用于 |
|---|---|---|
| 1. 项目类型 | 独立 Logo / 新建品牌系列 / 加入已有系列（`./logo series` 查看已有系列） | 是否需要系列 |
| 2. 系列（仅系列） | 新系列先问“子品牌要沿用母品牌的标志，还是各自设计？如果各自设计，要让人看出与母品牌的关系，还是只放在一起管理？”对照下方说明确认系列架构。已有系列按原约定核对。<br>本项目是母品牌还是子品牌？新系列里，各品牌标志的哪些地方要保持一致，比如线条粗细、圆角、字体或配色？哪些可以各自设计？<br>母品牌改色时，子品牌默认跟随（只确认一次），还是逐色确认？图形改动时怎么跟进？<br>各品牌的封面要不要用同一套版式（封面骨架）？是否需要同时展示多个品牌的家族封面？用在哪些平台？<br>动态标志要不要共用动作、节奏和含义（动效语言）？暂不做时写“暂不规定”。 | `series new`、`--series/--role`、series.md（含“改版跟进”“系列封面”“动效语言”） |
| 3. 品牌 | 名称、行业、主要同类品牌、受众和品牌故事。标志里要放哪些文字（中文 / 英文 / 拼音 / 不放）？你希望品牌给人什么感觉？请用 3–5 个词形容，比如可靠、温暖、利落。有没有标语（slogan）？ | brief 品牌理念（同类品牌写进“行业/领域”，形容词写进“核心关键词”。标语先记在“品牌故事/愿景”，定稿时写进发布）、字体策略 |
| 4. 视觉 | 喜欢和不喜欢的风格、色彩偏好。同行常用的图形或配色中，哪些是你想避开的？<br>你希望标志只用品牌名称（字标）、把图形和名称放在一起（图文组合），还是只用图形（纯图形）？也可以提出其他想法，或看过方案再定。有没有参考图？有则用 `./logo concept` 登记。 | brief 视觉偏好（要避开的图形和配色写进“禁忌”，结构倾向写进“喜欢的风格”）、概念图 |
| 5. 使用场景 | 网站 / App / 社交头像 / 印刷；需要哪些平台的封面（`./logo cover platforms`） | `--targets`、计划的封面平台 |
| 6. 确认 | 把整理好的需求摘要复述给用户，确认或修改 | brief“需求确认”一节 |

三种系列架构（向用户解释时可用）：
- **统一型**：子品牌就是母品牌加名字，如 Google 地图、Google 日历。子品牌不设计新图形，用母品牌标志加名称或换主题色。
- **背书型**：子品牌有自己的标志，遵守系列约定的设计规则（如线条、圆角或配色），用名称、文字或图形表明与母品牌的关系。例如 Courtyard by Marriott 用“by Marriott”表明归属。
- **独立型**：各品牌独立，如宝洁旗下的海飞丝与汰渍。视觉上不要求统一，只归为一组管理。

据答案建项目：
- **独立 Logo**：`./logo new <slug> --name <名称> --targets <目标>`
- **新建系列**：`./logo series new <系列名> --name <名称> --architecture unified|endorsed|independent`，填完 `projects/_series/<系列名>/series.md`
  （系列规则，全系列的设计依据，只追加）；再 `./logo new <slug> --series <系列名> --role master --targets …` 建母品牌。
- **子品牌**：`./logo new <slug> --series <系列名> --role sub --targets …`。统一型 / 背书型须母品牌已发布：
  色板、配色模式与 App 图标配色自动继承母品牌当前发布；统一型子品牌开始设计时用 `./logo version <slug> A --from-master`
  以母品牌主版起稿。独立型子品牌不继承，按独立项目设计。
- **已有项目加入系列**：`./logo series add <系列名> <slug> --role master|sub`（只登记关系，不改已有设计）。

建好后把访谈结果写进 `brief.md`，包括“需求确认”一节（确认日期、用户确认的要点），再开始第 2 步。
检查会按当前模板核对必需章节、字段、空值及残留占位，删除章节或字段不能代替填写。补齐历史简报时据已有配置与决策记录填写，明确区分本次补记授权与历史设计评审，不补造历史访谈日期或用户意见。
系列项目的每个版本都要对照 `series.md` 设计与评审（见第 3.5 节）；`[series]` 由命令写入，不要手改。
**子品牌立项时**：先 `./logo series compare <系列名>` 把系列现有成员与 `series.md` 给用户看，再问子品牌要沿用系列的哪些设计特点、主题色是什么，写进 brief。

用户带来**别处生成的 Logo**（其他 Agent、对话窗口、设计工具）时，按 `import-workflow` 技能导入：
导入 SVG 时，先按该技能第 2 步核对条件。符合条件且用户同意时，可用 `./logo import … --init` 将默认色板替换为图中的颜色。普通导入遇到色板外的颜色时，逐个问用户换成色板里的颜色，还是保留原色并加入色板。

## 1. 新建项目（细节）
1. 按第 0 步的命令新建；`project.toml` 的 `[series]`（所属系列与角色）与 brief 的“项目类型与架构”由命令写入。
2. 填写 `projects/<slug>/brief.md`（含字体策略，引用 fonts.toml 的 id）。
3. 在 `project.toml` 中定义 `[palette]`（系列子品牌已继承母品牌，按 series.md 调整）、按需调整 `[color_modes]` 与 `[export]`（生成目标、App 图标底色与图形配色）。
   生成哪些标志版式以发布中实际存在的文件为准；`check` 提示“旧写法”时按提示迁移（`[layouts]`、`profiles` 等已被取代）。
   `[state]` 不要手改。

## 2. 探索概念
1. 用 `generate_image` 生成图片，或使用用户提供的参考图。**凡是设计依据的图片（包括用户上传的参考图）都必须登记**，
   否则追溯链在“灵感来源”处断开。
2. 登记：`./logo concept <slug> <图片路径> --name <短名> --prompt "<提示词或来源说明>" [--tool <工具>]`
   用户参考图用 `--tool user-upload --prompt "<用户原话/来源>"`。
3. 在提交前填写 `concepts/NNN-<短名>.md` 的“灵感提取”。图片和同名说明一起登记、一起暂存，核对文件名和摘要。概念图提交后冻结。缺图或缺说明时，先核对并恢复原件，再登记新图。
4. **概念筛选**（新项目开始设计前；统一型子品牌以母品牌起稿、外部导入的设计已有方案时可跳过）：按 design-method 第 2–4 节，列出同行常用的图形和配色，做词汇联想，写 8–12 个一句话概念并打分，
   选出差异最大的 2–3 个作为方向；用 `./logo decision <slug> shortlist-concepts --title "概念筛选"` 记录长名单、分数与入选理由。
   长名单对用户判断有帮助时给用户看。

## 3. 设计迭代
1. 新建方向：`./logo direction <slug> <字母> <英文短名> --title <中文标题>`，并在 `direction.md` 写一句话理念、核心理念、标志结构与视觉基调。
2. 新建版本：`./logo version <slug> <字母> [--from B-v002 | --blank] [--inspired-by 001]`
   基于概念图起稿时用 `--inspired-by` 引用概念编号，notes.md 会记录 `concepts/NNN-*.md`。
3. 编写 SVG：`projects/<slug>/directions/<字母>-<名>/vNNN/logo.svg`。新起稿时先在 notes.md 的“改动说明”写下构造
   （基本形、圆角、角度、网格），先用一种深色画出结构，站得住再上色（design-method 第 5 节）。
   文字用 `./logo outline --font <id> --text "…" --fill "#HEX" --project <slug>` 生成 `<path>` 粘贴进来。
4. 预览自查：`./logo preview <slug> <字母>-vNNN`，**自己先看渲染图**：第一行彩色/单色/反白，第二行 16/32/64px，
   第三行剪影/眯眼（模糊）/水平镜像/旋转 180°。按 design-method 第 6–7 节精修并逐项自查。
   出现“非彩色版只保留了彩色版部分细节”时，说明单色/反白版会糊成一块（印章、单色印刷、Android 主题图标都会用到）：
   在 `project.toml` 的 `[color_modes.mono]` 中把部分颜色映射为 `#FFFFFF`、`[color_modes.reversed]` 中映射为 `#000000` 作为留白，
   或在发布时提供 `<版式>.mono.svg` / `<版式>.reversed.svg`（可用黑白）。
5. 写 `notes.md`：替换“改动说明”“理念体现”“自查”的占位；声明的效果必须与实际 SVG 一致，不夸大；
   “自查”逐项写结论，没检查的写“未检查”，不要声称做过没做的检查。
6. 多方向时出对比图：先 `./logo compare <slug> [A-v003 B-v002 …] --mode mono` 看结构，再不带 `--mode` 看彩色，都展示给用户。
7. 用户反馈：以“日期 + 原话/要点”的形式**追加**到该版本 `notes.md` 的“评审与反馈”段。
8. 选定方向时：`./logo decision <slug> select-direction-<x> --title "选定方向 X"`，写明取舍理由；
   然后 `./logo state <slug> selected_version=<字母>-vNNN`（方向会自动对齐）。
9. 按开头说明先预览，再更新看板和已启用的首页，运行同仓 `check`。
10. 核对本次版本、项目记录与生成文件，保留其他改动。获准后按上方提交检查保存，提交说明可用 `[<slug>] <字母>-vNNN: <说明>`。提交后该版本冻结。

## 3.5 系列评审（系列项目）
统一型和背书型的子品牌从设计稿定稿发布前，须与用户逐项评审。母品牌、独立型系列和以已有发布为基础的修订没有这项要求。

1. 核对 `series.md` 和后续决定。旧约定有明确变动时，先核实用户已确认的完整要求和依据。用 `./logo series rule <系列名> --section "<原章节>" --field "<原字段>" --source <行号> --text "<完整要求>" --preview` 预览。例如把“共同的设计特点”中的“字体”更新为用户已确认的完整字体要求。章节与字段按原文填写，行号从 1 开始，指向评审追加区中带日期的记录或对应的用户意见。多条依据可重复写 `--source`。核对后去掉 `--preview` 再运行，保留原文，逐项追加。评审清单与交接说明书采用该字段最后一次明确登记的要求。普通评语不能自动替换规则，决定不明确时先问用户。
2. 用 `./logo series compare <系列名> --with <子品牌>=<待评版本>` 指定这一稿，如 `--with food=A-v003`。未指定的成员优先显示当前发布，可能与选定稿不同。核对每列的成员和稿号，**把对比图给用户看，按清单逐条提问**。三行依次为彩色、单色和放大的 32px 效果。例如先问“和母品牌相比，子品牌的线条一样粗、偏粗还是偏细？”再问“转角看起来一样圆、更圆还是更尖？”有提问工具时用选择题，保留用户自己的判断。
3. 沿用对比结果中的 `./logo series review` 命令，保留全部 `--with`，把 `--result` 填为 `pass`（通过）或 `revise`（需修改），在 `--note` 填入用户原话或要点。若成员、稿号、图样或规则有变化，重新对比并请用户确认。补记已在线下完成的评审时才用 `--offline`，用 `--with` 逐一列出用户实际看过的稿件。
4. 结论追加到 `series.md`。需修改时按意见出新稿，再对比、再评审。以这一稿最近一次结论为准，通过后才能运行 `./logo release <子品牌> --from <待评版本>`。

## 3.6 母品牌改版后（系列项目）
母品牌出新发布后，按 `series.md` 中的“改版跟进”约定，逐个子品牌确认是否跟进。`./logo check` 会提醒尚未跟进的统一型和背书型子品牌。

1. 对照母品牌新旧发布说明，讲清实际改动。若要看两版图，分两次运行 `./logo series compare`，一次指定 `--with <母品牌>=<旧发布>`，另一次指定新发布。每次给用户看对应的图，下一次对比会更新同一文件。每个成员在一张图中只能出现一次。
2. 列出母子品牌**当前**同名但色值不同的颜色，以及母品牌有、子品牌没有的颜色。核对以前特意保留的差异。只凭这份清单不能判断母品牌这次改过哪些颜色。
   - 约定整组确认时，问“这次要同步列出的全部颜色吗？”
   - 约定逐色确认时，分别问“这个颜色要改成和母品牌一样，还是保留原色？”或“要把这个颜色加入子品牌的色板吗？”
   - 没有配色差异时跳过改色问题。图形有调整时，另问“这个子品牌的图形也要跟着改吗？”
3. 用 `./logo series sync <子品牌> --palette all|none|色名,色名 --note "<用户的决定>"` 记录并执行。`all` 同步列出的全部颜色，指定色名只同步这些颜色。若要单选名为 `all` 或 `none` 的颜色，在色名后保留一个英文逗号，如 `--palette 'all,'`。保持原色或没有配色差异时用 `none`，仍会记录跟进的母品牌发布。已有设计仍在使用的旧色值会保留，已冻结的图样不变。
4. 需要改图时另出新版本，按第 3.5 节重新评审后发布。按开头说明预览并更新看板，运行同仓检查。获准后将子品牌的 `project.toml`、`series.md` 和有变化的看板等文件一起提交到设计仓库。

## 4. 定稿发布
1. 用 `./logo decision <slug> finalize-<字母>-vNNN` 新建定稿决策。先填完决策记录，写清用户选定的稿号和理由。
2. 创建发布：`./logo release <slug> --from <字母>-vNNN`（自动把 selected_version/direction 同步为该版本，
   并以该版本的 `logo.svg` 起稿主版 `layouts/primary.svg`，提交前可调整留白等，提交后冻结）。
   修订旧版可用 `./logo release <slug> --from rN`。创建时会切换当前发布并进入 `releasing`。稿次 `vNNN` 与各品牌独立递增的发布号 `rN` 分开。发布前核对本地不可见的历史和在办编号，防止旧号重用。
3. 放入版式（`releases/rN/layouts/`）：
   - **必需** `primary.svg`（主版，已由版本起稿）；
   - 可选 `icon.svg`（纯图形，用于小尺寸与图标类目标，缺省时用 primary）、`horizontal.svg` / `wordmark-cn.svg` / `wordmark-en.svg` / `wordmark-pinyin.svg`（带文字的组合版；拼音字标用 wordmark-pinyin，英文名用 wordmark-en）、`slogan.svg`（标志与标语的组合版，文字须转曲）、`tagline.svg`（只有标语，不含标志与品牌名，用登记的字体转曲，供首页和其他项目放在标志下方；也可不随发布，用 `./logo tagline` 单独管理，见第 4.7 节）；
   - App 图标、网站图标与头像**不放在发布里**：需要专门设计时用 `./logo icon`（见第 4.5 节）；未选定时优先沿用本次导出的发布中已提交的对应图标或头像，再按标志自动排版
     （品牌底色 `app_background` + 图形配色 `icon_mode`）。旧发布中已提交的 `app-icon.svg` / `avatar.svg` 照常使用，新发布不再接受；
   - 单色/反白自动换色效果不好时，可提供 `<版式>.mono.svg` / `<版式>.reversed.svg`。
4. 提交前必须：在 `release.md` 的“决策依据”中写明并引用 `decisions/NNN-*.md`（钩子校验存在）；
   填写 `release.md` 的“标语”（中文 / 拼音 / 英文，没有则填“无”；拼音逐字分写、全部小写，只有专名首字母大写），标语随发布冻结，改标语要出新发布；`release --from rN` 会沿用指定发布 `rN` 中登记的主标语和副标语。
   另问用户要不要**副标语**（可选，最多一条，句式不限，用于项目 README、封面文案与宣传，不进标语图），没有则填“无”。
   有 `slogan.svg` / `tagline.svg` 时必须登记标语，检查会核对转曲的文字与登记的标语一致（`tagline.svg` 不能有标语以外的文字）；
   填完 `guide.md`（标志结构、名称写法、最小尺寸、安全留白、错误用法、商标与授权）——它会进入交付物，未填完时 `export` 会拒绝。
   商标检索如实填写：没做过就写“未做”，并提醒用户正式使用或注册前请专业机构检索。导出时会自动附上色板（HEX 与 RGB）、标语和标志所用字体及授权。
5. 预览：`./logo preview <slug> rN`（全部版式 + 自动排版的 App 图标与头像）或 `./logo preview <slug> rN/icon`。
6. 需要给外部（README、其他项目）固定地址时，先核对引用和迁移安排，刷新会删除已不再生成的固定副本。如果刷新失败，检查文件权限和其他编辑器的改动，核实提示中的文件后再重试。`./logo latest <slug>` 把当前发布的各标志版式（彩色/单色/反白）写入 `<slug>/latest/<slug>-<版式>[-<配色>]-latest.svg`，并打印“标志 + 标语”的引用片段，**发给用户**供其他项目的 README 使用。引用前核对指南中的最小尺寸、实际显示宽度、许可和署名。
   latest/ 一旦存在，之后每次发布都须重新运行并与发布同一次提交（check 与钩子核对它与当前发布逐字节一致）；不得手改。
7. 按开头说明预览、更新并检查。核对本次发布、声明、固定副本及对应生成文件，获准后在目标设计仓库提交。
8. 按需生成交付物（不提交）：
   - `./logo export <slug>`：生成项目 `[export] targets` 声明的目标（svg、favicon、ios、android、avatar、motion）；
   - `./logo export <slug> ios avatar`：只生成点名的目标；`--list` 查看可用与已声明的目标；
   - `./logo render <slug> [版式] --mode mono --size 800`：任意版式、配色、尺寸的单张图；
   - 产物在 `projects/<slug>/dist/<发布号>/`，附 `manifest.json`（每个目标由哪个系统版本与渲染器生成、各文件和发布指南原件的 SHA-256）。交付前先用 `status` 查看当前及历史版本有没有过期的导出指南，有勘误时按需重新导出。
     需要交付时把该目录发给对方。`render` 的单张图在 `dist/render/<发布号>/`，不属于交付目录；
     app-icon / avatar 按导出时的实际来源输出（选定的应用图标、旧的手工覆盖或自动排版），不接受 `--mode`。
   - 导出会列出 app、favicon、avatar 各用途的来源；某用途还在按标志自动排版时会提醒，由用户决定是否单独设计。
   - 需要标记交付时：`./logo state <slug> stage=delivered` 并提交。

## 4.5 应用图标与头像（./logo icon）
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
5. 选定后，有 `latest/` 的项目运行 `./logo latest <slug>`（图标固定地址 `<slug>-icon-<编号-名称>-latest.svg`）。按开头说明预览、更新并检查。
   若使用声明逐项列出授权图样，check 会提醒尚未列入的新图标。询问许可人是否纳入，获准变更声明后更新配置并重新预览、生成、检查。获准提交时一并核对图标、固定副本和生成文件。
   `./logo export <slug> ios android favicon avatar` 改用选定的图标，manifest 记录每个用途来自哪个图标版本。
6. 标志出新发布后：`check` / `status` 会持续提醒，问用户后 `./logo icon follow <slug> 001 --result follow|keep --note "…"`；
   选择跟进时按新标志出新版本并选定，跟进才算完成。
7. 旧发布里的 `app-icon.svg` / `avatar.svg`：`./logo icon adopt <slug> rN avatar` 转成图标的 v001（注明来源），补写文档后照常选定。

## 4.6 动态标志（./logo motion）
开场动画、循环动效等由标志派生，单独放在 `<slug>/motions/NNN-名称/`，不是标志的新版本。母版是带 SMIL 动画的 SVG，
可直接在网页和 GitHub README 中播放；系统自己按时间取样出静态帧，导出 GIF。视频（MP4/WebM）暂不支持。
1. 先问用户用在哪里（README / 网页、社交平台 GIF、App 开场动画）、一遍多长、哪些部分动。SVG 可按需要播放一次或循环，当前导出的 GIF 会循环播放。再问用户希望 SVG 怎样播放，
   并确认**动效含义**。这个动作表达什么，为什么这样动，和品牌理念、关键词有什么关系？例如用印章落下表示落款与承诺。
   `./logo motion new <slug> <英文短名> --title "<中文名>"`（默认依据当前发布），填写 `motion.md` 的“用途与时长”“动效含义”“动画说明”。
   系列成员会同时显示系列的**动效语言**（见下）；统一型 / 背书型系列还没有约定时，先与用户商定再做。
2. 起稿与迭代：`./logo motion version <slug> 001`。首个版本由发布的 primary.svg 起稿并附淡入示例（`--layout horizontal` 换版式），
   之后默认基于最新版本。写法只用 `./logo motion rules` 列出的 SMIL 子集（`<animate>` 透明度、形变或描边生长，`<animateTransform>` 平移缩放旋转）；
   不用 CSS 动画、脚本与颜色动画，颜色只用色板。**描边生长**（线条或笔画沿笔顺画出）：线条路径直接动 `stroke-dashoffset`；
   已转曲的文字是填充图形，要放进 `<mask>`，用沿笔顺、比笔画更粗的描边路径逐笔露出（每笔一条路径，用 keyTimes 等待段错开），
   遮罩里可用纯黑白，画面上仍只用色板；路径写 `pathLength="1"`，虚线与偏移按 0–1 书写，系统取样时会换算成实际长度。**元素本身的属性写成完整标志的样子**，动画从 values 的第一个值开始：
   不播放动画的环境（部分移动端、社交卡片、文件预览）显示的就是这个静态画面。提交后 `motion.svg` 冻结。
3. 预览：`./logo motion preview <slug> 001[/v002]` 生成关键帧拼图（第一格为静态画面）和 GIF，**两张都发给用户**；
   多个版本用 `./logo motion compare <slug> 001`。结束画面与静态画面不一致时会提醒。notes.md 的“静态画面与结束画面”“自查”如实填写。
4. 选定：先 `./logo decision` 记录理由，再 `./logo motion select <slug> 001 v002 --decision <编号>`；可以同时选定多个动态标志（如开场与循环）。
5. 选定后，有 `latest/` 的项目运行 `./logo latest <slug>`（固定地址 `<slug>-motion-<编号-名称>-latest.svg`）。首页会播放选定的动态标志。
   如果动画不播放时的静态画面与当前发布的主版一致，征得用户同意后，可在 `repository.toml` 的 `[readme.hero]` 中将它设为头图（`<slug> = "motion:<编号>"`）。设为头图后，下方不再重复展示。
   使用声明逐项列出授权图样时，check 会提醒尚未列入的动态标志，是否纳入由许可人决定。`./logo export <slug> motion` 导出母版 SVG 与 GIF。
6. 标志出新发布后：问用户后 `./logo motion follow <slug> 001 --result follow|keep --note "…"`；跟进时出新版本并选定才算完成。
7. 系列的动效语言：写在 `series.md` 的“动效语言”一节（新系列由模板带出；旧系列与用户商定后在末尾追加 `## 动效语言`，只追加）。
   按架构约定：统一型共用出场与收尾动作、节奏和含义，子品牌只换内容；背书型保留母品牌的一个动作（如都以印章落下收尾），其余各自设计；
   独立型通常写“各自设定”。不做动态标志时写“暂不规定”。统一型 / 背书型成员有动态标志而系列没有这一节时，check 与 status 会提醒。
   对比节奏：`./logo series compare <系列> --with <母品牌>=motion:001 --with <子品牌>=motion:001`，按同一时间轴逐帧取样，
   并列出系列动效语言供逐条对照；对比图发给用户。动态标志不做系列评审，用户意见追加到对应版本的 notes.md。

## 4.7 标语图（./logo tagline）
只有标语、不含标志的排版有两种来源，**按用户的需要任选其一或同时使用**，先问用户：
- 和标志发布绑定：发布版式 `releases/rN/layouts/tagline.svg`，随发布冻结，适合出新发布时一起定稿；
- 独立管理：`<slug>/taglines/NNN-名称/`，单独出版本迭代、不出新发布，适合标志已发布后补做，或只调整标语排版。

1. `./logo tagline new <slug> <英文短名> --title "<中文名>"`（标语须已在当前发布登记），与用户填写 `tagline.md` 的“用途”“排版说明”。
2. 起稿：`./logo tagline version <slug> 001` 按登记的标语起稿，按中 / 拼 / 英排列、居中；同时有中文与拼音时，拼音逐音节居中注在对应汉字下方，与汉字合成一行注音组（封面里整组移动、缩放），汉字字距按“相邻音节不相撞”自动取最小值，英文另成一行。拼音须逐字分写登记，音节数与汉字对不上时报错（已冻结的发布改不了登记时，用 `--no-ruby` 按行起稿）。字体默认项目 `[fonts] used`，`--font` 可按顺序指定多个，或按字段指定（`--font 中文=lxgw-wenkai-medium,拼音=lxgw-pinyin-regular,英文=lxgw-wenkai-medium`），`--fill` 指定色板颜色；标语的纯文字写法见 `references/chinese-typography.md` 第 11 节；
   没有字体能排的行会跳过并提示。之后默认基于最新版本，`--draft` 按登记的标语重新起稿。文字只能是登记的标语，用 `./logo outline --project <slug>` 转曲，颜色用色板。提交后 `tagline.svg` 冻结。
3. 预览：`./logo tagline preview <slug> 001[/v002]`（各配色、反白放深色底、首页 48px 与 24px 小尺寸），多个版本用 `./logo tagline compare <slug> 001`（附当前发布的 tagline.svg）；**图都发给用户**，notes.md 的“自查”如实填写。
4. 选定：先 `./logo decision` 记录理由，再 `./logo tagline select <slug> 001 v002 --decision <编号>`。同一项目只选定一个，选定另一个会自动取消原来的并留下记录；
   要改回发布里的 `tagline.svg`：`./logo tagline select <slug> --release --decision <编号>`。`./logo tagline list <slug>` 显示当前生效的是哪一份。已替换或取消的稿件仍可查询，之后有新稿再请用户决定是否选用。
5. 生效顺序：选定的独立标语图（文字须与该发布登记的标语一致）→ 发布里的 `tagline.svg` → 没有（引用片段改用标语文字）。
   latest/（仍是 `<slug>-tagline[-配色]-latest.svg`）、仓库首页、`./logo latest` 的引用片段、svg 导出与 `render` 都用生效的那份；选定或取消后运行 `./logo latest <slug>` 与 `./logo index`，一起提交。
   使用声明逐项列出授权图样时，check 会提醒尚未列入的标语图，是否纳入由许可人决定。
   首页展示卡等封面的深色稿要用深色版：`./logo tagline dark <slug> 001 v001 --map 浅色名=深色名,…` 生成同版本的 `tagline.dark.svg`（路径与 `tagline.svg` 逐一相同，只换色板色），预览给用户看后与版本一起提交，提交后冻结。
6. 发布的标语改了以后：不一致的独立标语图暂不生效（check 与 status 会提醒）；问用户后 `./logo tagline follow <slug> 001 --result follow|keep --note "…"`，
   跟进时 `./logo tagline version <slug> 001 --draft` 按新标语起稿并选定才算完成。标语没改的新发布不需要跟进。改选或取消选定时，先前决定跟进的任务会保留。若用户决定停止跟进当前发布，用 `--result keep` 和 `--note` 记录新决定。

## 4.8 首页展示卡（首页头图封面）
展示卡是**宣传资料**：设计仓库首页的头图，仅供展示，不是标志或标志组合版式。它按封面流程管理（`readme` / `readme-narrow` 平台，见 cover-workflow 技能“首页展示卡”一节），起稿沿用原展示卡版式：标志居中，其下是朱色短线和生效标语图的各行，宽版和窄版各有浅色稿和可选的深色稿。视口宽度不超过 1080px 时优先使用窄版。
1. 先问用户：首页头图要不要带标语、浅色底与可选深色底、短线颜色（色板色名）。深色稿要用独立标语图的深色版 `tagline.dark.svg`（`./logo tagline dark`，4.7 节）。有 `slogan.svg` 时起稿直接嵌入它，不另放标语。
2. 起稿、预览（**图发给用户**）、上线后，`./logo cover select <slug> <编号> --readme --decision <编号>` 设为首页头图（只记这一处；换头图要新的决策记录，取消用 `--readme --clear`）。
3. `./logo latest <slug>` 把设计稿去掉参考线写入 `latest/<slug>-card[-narrow][-dark]-latest.svg`，再 `./logo index`，首页头图换成 `<picture>`，不再显示头图下的标语图。信息表第一行放主版原件，默认高 96px。在 `guide.md` 的“留白与最小尺寸”一节中，“最小尺寸”以“主标志宽度不小于 180px”这样的写法开头时，系统会按比例调高过小的主版。无法判断时按提示核实。展示卡内的标志会随整张图缩放。请在 GitHub 页面上核对手机、侧栏出现前后和宽窄版切换时的图片实际占宽，确认卡内标志尺寸达标，表内主版与边线和说明文字之间留白充足。连同封面一起提交。
4. `[readme.hero]` 与首页头图封面不能同时指定同一品牌（check 报冲突）。旧的 `repository.toml` `[readme.card]` 已废弃，check 与 `index` 会报错并给出迁移步骤。
5. 出新发布或换了生效的标语图后，首页头图封面须 `./logo cover sync-logo` 跟上（check 报错），预览给用户看后重新 `./logo latest`。宣传资料不自动列入使用声明，是否对外授权由许可人决定。

## 5. 检查结果的处理
- ✗ 错误：必须修复后才能提交（钩子会拦截）。
- ⚠ 提醒：在回复中如实告诉用户，例如“选定版本尚未发布”“自动排版的图标中图形与底色几乎无法区分”“平台规格待核实”。
- “发布 rN 无法导出”：guide.md 已冻结补不上，按提示 `./logo release <slug> --from rN` 新建发布并在提交前填完。
- 已填完的 guide.md 存在事实错误：在末尾追加日期、适用范围和明确的勘误，再 `./logo export` 更新交付指南；不改写原文或已冻结的 SVG。仍留有模板占位时按上一条新建发布。
- “没有引用决策记录”：`./logo decision` 补写决策，再在 `release.md` **末尾追加**引用（不要改动已有内容）。
- “历史中有提交违反不可变规则”：告诉用户是哪些提交；**绝不要用 `--no-verify` 绕过钩子**，被拦截就按规则新建版本/发布。
- “没有配置远程仓库 / 尚未推送”：提醒用户备份，不要自行添加远程或推送。

## 文字转曲
> 字体选择、汉字的视觉大小与灰度、字距、中西混排、拼音写法等排版经验见 [references/chinese-typography.md](references/chinese-typography.md)。

1. `./logo fonts` 查看已登记字体及是否已下载；未下载时 `./logo fonts fetch <id>`（从官方地址下载并校验 sha256）。
   **字体文件不进 Git**，只提交 fonts.toml 登记与授权原文。
2. 新字体入库：需要新字体时，先看 [references/font-candidates.md](references/font-candidates.md) 里核对过的备选，登记用的数据在同目录的 `font-candidates.toml`，
   两份都不是登记表，里面的字体登记后才能使用。没有合适的再另找。优先 OFL/Apache 等开源字体，授权原文存入 `assets/fonts/<目录>/`，
   先核对官方固定下载地址、字体文件摘要及格式。只有第三方地址、没有直链或只有不支持的压缩格式时，暂不登记。
   在 `assets/fonts/fonts.toml` 新增独立的 `[[font]]` 条目，填全字段（含 sha256、download_url、retrieved_on，ZIP 包另填 archive_member），
   之后用 `./logo fonts fetch <id>` 下载并校验。新字体下载前须征得用户同意。
   非开源的免费商用字体（tier = "free-commercial"）还须 `./logo fonts review <id>` 创建并填完授权复核，
   “允许用于 Logo / 商标”“允许转曲”都为“是”才能使用。
3. 项目使用某字体：转曲时带上 `--project <slug>`，字体会自动写入该项目的 `[fonts] used`；
   `./logo fonts` 可查看每款字体被哪些项目使用。
4. 转曲：`./logo outline --font <id> --text "TEXT" --size 120 --fill "#HEX" --project <slug>`，将输出粘贴至 svg。
   由 HarfBuzz 排版：默认开字距（kern），连字与上下文替换（liga、clig、calt、dlig）关闭，字形所见即所得；
   需要时用 `--features` 开启，如 `--features calt,ss02` 或选择风格变体 `cv05=2`（关闭写作 `--features=-kern`，等同 `--no-kern`）；
   `--lang zh-Hans` / `zh-Hant` 选择地区字形。字体里没有的字会报错，不会转出空框。
   以 `-` 开头的值须用 `=` 连写，如 `--text=-ACME`。
   已入库：`inter`（英文）、`source-han-sans-sc-bold`（思源黑体 SC Bold，中文）、`lxgw-pinyin-regular`（霞鹜拼音，汉语拼音）、
   `lxgw-wenkai-medium`（霞鹜文楷 Medium，中文楷体；上游 v1.400 起原 Bold 改名 Medium）。
   霞鹜拼音用 `--features liga` 把“字母+数字”连写成声调（`Xia4` → Xià，`lv4` → lǜ）；该字体只有 liga，没有 dlig。
