# 发布、固定副本与交付

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。只导出现有发布时，核准发布及来源后直接看第 8 项。系列成员发版前，按[系列规则](series.md)判断是否需要子品牌评审。修改已有发布不能覆盖旧版。

## 4. 定稿发布
1. 用 `./logo decision <slug> finalize-<字母>-vNNN` 新建定稿决策。先填完决策记录，写清用户选定的稿号和理由。
2. 创建发布：`./logo release <slug> --from <字母>-vNNN`（自动把 selected_version/direction 同步为该版本，
   并以该版本的 `logo.svg` 起稿主版 `layouts/primary.svg`，提交前可调整留白等，提交后冻结）。
   修订旧版可用 `./logo release <slug> --from rN`。创建时会切换当前发布并进入 `releasing`。稿次 `vNNN` 与各品牌独立递增的发布号 `rN` 分开。发布前核对本地不可见的历史和在办编号，防止旧号重用。
3. 放入版式（`releases/rN/layouts/`）：
   - **必需** `primary.svg`（主版，已由版本起稿）；
   - 可选 `icon.svg`（纯图形，用于小尺寸与图标类目标，缺省时用 primary）、`horizontal.svg` / `wordmark-cn.svg` / `wordmark-en.svg` / `wordmark-pinyin.svg`（带文字的组合版；拼音字标用 wordmark-pinyin，英文名用 wordmark-en）、`slogan.svg`（标志与标语的组合版，文字须转曲）、`tagline.svg`（只有标语，不含标志与品牌名，用登记的字体转曲，供首页和其他项目放在标志下方；也可不随发布，用 `./logo tagline` 单独管理，见[标语图](tagline.md)）；
   - App 图标、网站图标与头像**不放在发布里**：需要专门设计时用 `./logo icon`（见[应用图标](icon.md)）；未选定时优先沿用本次导出的发布中已提交的对应图标或头像，再按标志自动排版
     （品牌底色 `app_background` + 图形配色 `icon_mode`）。旧发布中已提交的 `app-icon.svg` / `avatar.svg` 照常使用，新发布不再接受；
   - 单色/反白自动换色效果不好时，可提供 `<版式>.mono.svg` / `<版式>.reversed.svg`。
4. 提交前必须：在 `release.md` 的“决策依据”中写明并引用 `decisions/NNN-*.md`（核对记录及正文）；
   填写 `release.md` 的“标语”（中文 / 拼音 / 英文，没有则填“无”；拼音逐字分写、全部小写，只有专名首字母大写），标语随发布冻结，改标语要出新发布；`release --from rN` 会沿用指定发布 `rN` 中登记的主标语和副标语。
   另问用户要不要**副标语**（最多一条，句式不限，用于项目 README、封面文案与宣传，不进标语图），没有则填“无”。主副标语的空格和标点按[标语写法](chinese-typography.md#11-标语)。
   有 `slogan.svg` / `tagline.svg` 时必须登记标语，检查会核对转曲的文字与登记的标语一致（`tagline.svg` 不能有标语以外的文字）；
   填完 `guide.md`（标志结构、名称写法、最小尺寸、安全留白、错误用法、商标与授权）——它会进入交付物，未填完时 `export` 会拒绝。
   商标检索如实填写：没做过就写“未做”，并提醒用户正式使用或注册前请专业机构检索。导出时会自动附上色板（HEX 与 RGB）、标语和标志所用字体及授权。
5. 把发布预览发给用户审看，确认通过再继续。用 `./logo preview <slug> rN`（全部版式 + 自动排版的 App 图标与头像）或 `./logo preview <slug> rN/icon`。
6. 先按[主流程](../SKILL.md#4-定稿发布)核实改版影响，再核对[发布原件与指南](../../../../README.md#3-记录定稿决策并发布)。已有版式、选定稿或依据缺失时先恢复，不能按从未提供处理。需要给外部（README、其他项目）固定地址时，先核对引用和迁移安排，刷新会删除已不再生成的固定副本。选定的展示卡须先同步、预览通过，再生成固定副本。如果刷新失败，检查文件权限和其他编辑器的改动，核实提示中的文件后再重试。`./logo latest <slug>` 把当前发布的各标志版式（彩色/单色/反白）写入 `<slug>/latest/<slug>-<版式>[-<配色>]-latest.svg`，并打印“标志 + 标语”的引用片段，**发给用户**供其他项目的 README 使用。引用前核对指南中的最小尺寸、实际显示宽度、许可和署名。
   latest/ 一旦存在，之后每次发布都须重新运行并与发布同一次提交（check 与钩子核对它与当前发布逐字节一致）；不得手改。
7. 按[主流程](../SKILL.md#开始前)的要求预览、更新并检查。核对本次发布、声明、固定副本及对应生成文件，获准后在目标设计仓库提交。
8. 按需生成交付物，不提交 `dist/`。先看[导出并交付](../../../../README.md#4-导出并交付)，另存需保留的旧件。导出会替换所选目标的完整目录、指南和清单，单张渲染会覆盖同名文件。
   - `./logo export <slug>`：生成项目 `[export] targets` 声明的目标（svg、favicon、ios、android、avatar、motion）；
   - `./logo export <slug> ios avatar`：只生成点名的目标；`--list` 查看可用与已声明的目标；
   - `./logo render <slug> [版式] --mode mono --size 800`：任意版式、配色、尺寸的单张图；
   - 产物在 `<实际设计仓>/<slug>/dist/<发布号>/`，附 `manifest.json`（每个目标由哪个系统版本与渲染器生成、各文件和发布指南原件的 SHA-256）。交付前在授权范围内用 `status` 查看当前及历史版本有没有过期的导出指南。
   - 补交旧版先核对原交付清单。确需重导时明确指定仓、发布号和目标，例如 `./logo --repo studio export demo svg --release r1`。核对派生稿和配置，不能把重导件当成原交付件。
     确认接收方、内容及交付授权后再交付该目录。`render` 的单张图在 `dist/render/<发布号>/`，不属于交付目录；
     app-icon / avatar 按导出时的实际来源输出（选定的应用图标、旧的手工覆盖或自动排版），不接受 `--mode`。
   - 导出会列出 app、favicon、avatar 各用途的来源；某用途还在按标志自动排版时会提醒，由用户决定是否单独设计。
   - 先用 `./logo state <slug>` 核对当前发布号。补交历史版本或仅导出文件不更新阶段。实际交付当前发布后，按授权用 `./logo state <slug> stage=delivered` 标记完成，获准提交时一起保存状态和看板。
