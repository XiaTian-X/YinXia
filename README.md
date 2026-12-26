<p align="center">
  <img src="https://raw.githubusercontent.com/XiaTian-X/xia-logo/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/yinxia/releases/r1/layouts/primary.svg" alt="印夏 YìnXià Logo" width="240">
</p>

<a name="印夏-yìn-xià"></a>
<h1 align="center">印夏 YìnXià</h1>

<p align="center"><strong>设计者和 AI 助手可以一起在本地管理标志（Logo）、图标、封面等设计资料</strong></p>

<p align="center">
  <a href="#用途">用途</a> ·
  <a href="#安装">安装</a> ·
  <a href="#系统与设计仓库">系统与设计仓库</a> ·
  <a href="#使用流程">使用流程</a> ·
  <a href="#扩展工作流">扩展工作流</a> ·
  <a href="#检查与安全规则">检查与安全规则</a> ·
  <a href="#开发与维护">开发与维护</a> ·
  <a href="#常见问题">常见问题</a> ·
  <a href="#许可与标识">许可与标识</a>
</p>

你可以用自己选的 AI 助手或设计工具完成设计。印夏帮你把需求、概念图、设计方案、各版稿件、评审意见和交付记录放在一起。通过 SVG、Markdown、TOML 和 Git，你可以从最终交付物追溯到设计版本、参考图与关键决策。

本公开仓库只包含系统代码、模板、规则和测试，**不附带维护者的业务项目或本地测试项目**。安装后会创建默认设计仓库；也可接入多个独立仓库，分别存放自己的设计资料。

系统原创内容按[逐文件授权范围](PROJECT-RIGHTS.md)采用[《允夏宽松许可证》`2026.12.12`](LICENSE.md)。**页首图样另有使用条件**，引用、转载或分叉前请查阅[许可与标识](#许可与标识)。

## 用途

从讨论第一版方案到交付文件，你都可以用印夏记录设计过程。

- **比较设计方案**　保存需求简报和参考图，同时尝试几种设计方案，记下每版改了什么、用户怎么看、为什么这样选。
- **检查 SVG**　核对色板、图形结构和文字转曲情况（是否已把文字转成路径）。预览彩色、单色、反白和小尺寸效果，也可以看剪影、模糊、镜像和倒转后的图形。
- **生成交付文件**　从定稿版式生成 SVG、网站图标（Favicon）、iOS 和 Android 图标、社交头像，并附上使用指南和文件校验清单。
- **设计应用图标**　以已发布的标志为基础设计 App 图标、网站图标或社交头像。同一图标可以兼顾多种用途。图标单独保存各版稿件，并记录所用的标志和选择理由。
- **管理品牌系列**　子品牌可以沿用母品牌的标志，也可以自己设计标志并表明与母品牌的关系。各品牌还可以只分组管理。评审时可以对比各个标志，改版后记录哪些品牌需要一起调整。
- **制作封面**　用已发布的标志制作不同尺寸和比例的封面，记录图片来源、各平台的裁切方式和上线情况。
- **导入外部设计**　先把预览图给用户看，核实来源和使用条款，逐项处理冲突。符合要求的 SVG 可以存为设计稿，位图只登记为概念图。

日常操作通过 `./logo` 命令完成。系统没有图形编辑界面；SVG 和文档由设计者或 AI 助手编辑，预览结果以图片文件输出。印夏的命令行工具（CLI）本身不会调用 AI 模型接口。需要用哪种 AI 服务或绘图工具，由你决定。

## 安装

首次使用时，先装好所需工具，用 Git 克隆仓库（下载一份本地副本），再运行 `./logo setup` 完成初始化。运行 `./logo status` 即可查看当前设计仓库的待办，空仓库会提示还没有项目。

### 1. 准备环境

以下步骤适用于 **macOS + Homebrew**。其他环境须支持 Bash 和 Python 的 `fcntl` 文件锁，并提供下表所列工具，请自行验证运行情况。

| 依赖 | 用途 |
|---|---|
| Git | 系统与项目版本管理、提交前检查 |
| Python 3.11+ | 运行 CLI，首次安装时须可通过 `python3` 调用，支持 `venv` 及 `pip` |
| resvg | SVG 渲染与位图导出 |
| ImageMagick（`magick`） | 预览拼图、图片处理与像素检查 |
| FontTools、uharfbuzz | 字体读取、排版和文字转曲，由 `setup` 安装 |

安装 Homebrew 后，联网执行下列命令。下例使用本地验证过的 Python 3.14，并将它的 `python3` 放到当前终端的 PATH 前部。

```bash
brew install git python@3.14 resvg imagemagick
export PATH="$(brew --prefix python@3.14)/libexec/bin:$PATH"
```

### 2. 克隆并初始化

先[准备环境](#1-准备环境)。首次克隆和安装依赖需要联网。请选择可写的工作目录，确保能够写入两个仓库及其本地 Git 配置。

`setup` 会创建 `.venv`、安装 [Python 依赖](tools/requirements.txt)，并在 `projects/` 初始化独立的设计仓库、忽略规则和看板。**在已有安装上重跑时**，它仍会安装依赖、设置系统和目标设计仓库的 `core.hooksPath`，并用系统模板替换目标设计仓库中有差异的 `.gitignore`。请先检查自定义钩子与忽略规则，保留需要的设置。若检测到原有看板缺失，安装依赖后会停止生成，请按[预览和恢复步骤](#生成看板与首页)核实。

```bash
git clone https://github.com/XiaTian-X/YinXia.git
cd YinXia
python3 --version
./logo setup
./logo --help
./logo status
```

此后在印夏系统仓库根目录运行 `./logo`，它会自动使用 `.venv`。`setup` 还会检查渲染工具和已登记的字体。预览和导出前请补齐缺失的渲染工具，[按需下载字体](#4-按需下载字体)。

<a name="3-配置提交身份并保存初始项目仓库"></a>

### 3. 配置提交身份并保存初始设计仓库

[完成初始化](#2-克隆并初始化)后，两个仓库都需要可用的 Git 提交身份。已有合适的全局配置时可跳过下一组命令。否则将示例姓名和邮箱替换为自己的信息，以下命令会设置或更新各仓库的本地身份。

```bash
git config --local user.name "Your Name"
git config --local user.email "you@example.com"
git -C projects config --local user.name "Your Name"
git -C projects config --local user.email "you@example.com"
```

以下仅适用于新初始化的空仓库。先核对看板与忽略规则，确认没有其他暂存内容，获准后保存初始提交。

```bash
./logo check
git -C projects add -- .gitignore PROJECTS.md
git -C projects diff --cached --no-ext-diff --no-textconv
git -C projects commit -m "chore: initialize design workspace"
```

新设计仓库没有远程地址时会出现备份提醒，不影响本地使用。是否保留测试数据、何时为正式项目配置独立远程，由你决定。

### 4. 按需下载字体

[完成初始化](#2-克隆并初始化)后，`./logo fonts` 会汇总所有已登记且可用的设计仓库中的字体使用情况。`fetch` 需要写入 `.cache/` 和 `assets/fonts/`，没有缓存时使用 `curl` 联网下载。已就绪的字体会跳过，校验不符的本地文件会被通过 SHA-256 校验的副本替换。

```bash
./logo fonts
./logo fonts fetch inter
# 需要中文字体时再执行：
./logo fonts fetch source-han-sans-sc-bold
# 需要汉语拼音（带声调）时再执行：
./logo fonts fetch lxgw-pinyin-regular
# 需要中文楷体（霞鹜文楷）时再执行：
./logo fonts fetch lxgw-wenkai-medium
```

字体登记与授权原文位于 [assets/fonts](assets/fonts)。字体文件本身不进入 Git。新增字体须先登记，非开源字体还须完成授权复核。详细流程见 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md)。

## 系统与设计仓库

印夏的拼音品牌名为 YìnXià。仓库名、工作区目录名和交接标记沿用 ASCII 兼容标识 `YinXia`。无法显示声调时也可使用这一写法。

**一个系统仓库可以管理多个独立的设计 Git 仓库。** 每个设计仓库都有自己的提交历史、远程地址与访问权限；系统与设计改动分别提交。

| 仓库 | 内容 | 提交位置 |
|---|---|---|
| 系统仓库：根目录 | CLI、模板、平台规格、字体登记与授权、工作流、测试和钩子 | 根目录运行 `git …`，推送至本公开仓库 |
| 默认设计仓库：`projects/`，名称 `default` | 安装时初始化的多品牌工作区，兼容已有项目 | `git -C projects …` |
| 其他设计仓库：`repositories/<名称>/` 或系统目录外 | 单品牌仓库或多品牌工作区，可分别配置私有远程 | `git -C <仓库路径> …` |

系统仓库忽略 `projects/`、`repositories/` 和本机登记表 `.yinxia/`。推送系统改动不会上传设计数据；克隆本公开仓库也不会获得实际品牌项目或本机仓库清单。

### 两种组织方式可以并存

| 模式 | 适用范围 | 约束 |
|---|---|---|
| `single` | 一个独立品牌单独存放、授权和备份 | 最多一个品牌，不建立品牌系列 |
| `workspace` | 多个品牌集中管理，或同一品牌系列协作 | 可包含多个品牌与 `_series/`；同一系列的成员必须在同一工作区 |

两种模式都用项目短名（`<slug>`）作目录名。例如，短名为 `demo` 的品牌资料放在设计仓库的 `demo/` 中。`inbox` 留给收件箱使用。仓库根目录的 `repository.toml` 记录仓库模式。旧 `projects/` 没有此文件时按 `workspace` 处理，无需迁移历史。不同仓库可以使用相同品牌短名，因此操作目标由“仓库名 + 品牌短名”共同确定。

[安装并初始化](#安装)后，在系统根目录操作。`repo new` 会在 `repositories/` 中创建独立 Git 仓库、忽略规则、提交钩子、模式文件与看板，并写入本机登记表。品牌、提交和远程地址均由你按需创建。

```bash
./logo repo list
./logo repo new studio --kind workspace
./logo repo new acme --kind single

# 只为本次命令选择仓库，不改变其他会话的默认选择
./logo --repo studio status

# 切换本机默认，影响所有会话后续省略 --repo 的命令
./logo repo use studio
./logo status

# 查看所有已登记仓库的待办和检查结果
./logo status --all-repos
./logo check --all-repos
```

新建仓库后，先按[提交身份说明](#3-配置提交身份并保存初始设计仓库)替换示例值，或沿用已配置的身份。以下仅在新建的 `studio` 中执行。先确认没有无关暂存项，获准后保存初始文件。

```bash
git -C repositories/studio config --local user.name "Your Name"
git -C repositories/studio config --local user.email "you@example.com"
./logo --repo studio check
git -C repositories/studio add -- .gitignore repository.toml PROJECTS.md
git -C repositories/studio diff --cached --no-ext-diff --no-textconv
git -C repositories/studio commit -m "chore: initialize design workspace"
```

`single` 仓库也执行相同的初始化提交。完成需求访谈后，再通过 `./logo --repo acme new <slug> …` 创建其中的品牌。

### 接入已有设计仓库

[安装印夏](#安装)后，将已有的独立 Git 仓库克隆到系统目录外或 `repositories/<名称>/`。仓库须符合 `<slug>/project.toml` 等目录规范。请将示例路径换成实际路径。

**登记会改动目标仓库**。`repo add` 会将目标仓库的 `core.hooksPath` 指向印夏的钩子，并按系统模板替换有差异的 `.gitignore`。请先确认有写权限，检查并保存自定义设置。

```bash
./logo repo add client /absolute/path/to/design-repo
./logo --repo client index --preview
```

核对预览后按[生成看板与首页](#生成看板与首页)更新并检查该仓库。忽略规则等维护改动需在该设计仓库单独提交。登记表只保存在本机，登记和切换使用文件锁。换机器后需重新登记，分别核对 Git 提交身份与远程地址。

仅在需要取消登记时运行 `./logo repo forget client`。它保留目录、设计文件和 Git 历史，也保留登记时写入的忽略规则和钩子设置。若 `client` 是本机默认仓库，默认选择将回到 `default`。

### 目录布局

```text
YinXia/                           # 系统仓库
├── .git/
├── logo                          # 统一命令入口
├── AGENTS.md                     # Agent 必须遵守的规则
├── .agents/skills/               # Logo、封面、导入工作流
├── .githooks/                    # 系统及设计仓库的提交钩子
├── tools/                        # Python 实现
├── templates/                    # 项目、版本、发布等模板
├── config/                       # Logo 目标与封面平台规格
├── assets/fonts/                 # 字体登记、授权；字体文件被忽略
├── tests/                        # 隔离的自动化测试
├── projects/                     # default：兼容保留的独立设计仓库
│   ├── .git/
│   ├── .gitignore
│   ├── PROJECTS.md               # 由 ./logo --repo default index 生成
│   ├── _series/                  # 按需创建：系列规则与家族封面
│   └── <slug>/
│       ├── project.toml          # 元数据、状态、色板、字体、导出配置
│       ├── brief.md              # 需求简报与确认记录
│       ├── concepts/             # 概念图及来源记录
│       ├── directions/           # 各方向及 vNNN/{logo.svg, notes.md}
│       ├── decisions/            # 关键取舍记录
│       ├── releases/             # 定稿版式、发布说明、使用指南
│       ├── covers/               # 按需创建：封面稿及已登记素材
│       ├── icons/                # 按需创建：由标志派生的应用图标与头像（./logo icon）
│       ├── motions/              # 按需创建：由标志派生的动态标志（./logo motion）
│       ├── taglines/             # 按需创建：独立管理的标语图（./logo tagline）
│       ├── latest/               # 按需创建：当前发布的固定地址副本（./logo latest，需提交）
│       └── dist/                 # 按需生成的交付物，不提交
├── repositories/                 # 按需创建，整个目录被系统 Git 忽略
│   ├── studio/                   # workspace：独立 .git、repository.toml、PROJECTS.md
│   │   ├── <slug>/               # 与默认仓库相同的品牌目录结构
│   │   ├── _series/              # 本工作区内的系列
│   │   └── inbox/                # 本仓库收件箱，不提交
│   └── acme/                     # single：独立 Git，最多一个 <slug>/
├── .yinxia/                      # 本机登记表与默认选择，不提交
├── inbox/                        # default 专用收件箱，不提交
├── .cache/                       # 按仓库隔离的预览、预演与临时文件，不提交
└── .venv/                        # 共享的本地 Python 环境，不提交
```

系统代码、模板、平台规格与字体登记由所有仓库共享；品牌需求、系列、版本、封面、看板和交付物在各设计仓库内独立保存。默认仓库沿用根目录 `inbox/`；其他仓库使用各自根目录的 `inbox/`。预演记录按仓库与路径隔离，不能用一个仓库的预演记录直接导入另一个仓库。色板、发布、系列或封面规格变化后，需要重新预演并确认。

`project.toml` 的 `[state]` 由 CLI 维护，`PROJECTS.md` 是自动生成的视图。色板、配色模式、字体和导出配置可按需求维护。创建项目、方向、版本、发布和决策记录时，统一使用 `./logo`。

### 生成看板与首页

[安装印夏](#安装)后，在系统仓库根目录运行 `index`。它会更新目标设计仓库的看板 `PROJECTS.md`，启用 `[readme]` 时还会整页更新 `README.md`。内容相同的文件跳过写入。没有 `[readme]` 时，已有首页不会被覆盖或删除，但不能随仓库提交。

请在设计仓库的 `repository.toml` 中维护首页。其他工具可提供已确认的资料，由印夏统一生成页面。不要直接改写成品或向其中插入章节。

- `[readme]` 中的 `title` 填写仓库完整展示名（单行纯文本），`description` 用于简介及必要的首步提示，`notice` 用于使用声明。后两项支持多行 Markdown。变更图样授权范围需先征得许可人同意。
- `notice` 内容较多时，用 `###` 小标题分开使用方式、授权图样、纳入记录和许可版本。共同适用的规则写成列表，只写一次。每次新纳入图样，在记录表中加一行，写明日期、图样和固定提交，不要往已有段落里续写。
- 若点击图片或链接取得原件前有须知条件，在 `[readme.before_download]` 中以项目短名填写经许可人确认的单行纯文本。提示会出现在该品牌首个获取入口之前，并链接到末尾的“使用声明”。此时 `notice` 应提供完整声明或原文入口。没有此类限制时省略该项。仅写普通用途或页首简介可能让从品牌标题进入的读者错过限制。
- `[readme.names]` 和 `[readme.series]` 分别按品牌短名和系列短名**追加**拼音或英文等单行纯文本。例如已有项目名“晴夏”，希望显示“晴夏 QíngXià”，只填 `QíngXià`。原名已经完整时，省略该项或留空。系列未填补充名时，名称后保留括号内的系列 ID。
- 两个及以上品牌会显示导航，每行三个。默认使用主版缩略图和名称（`[readme]` 下的 `navigation = "thumbnails"`）。若 56px 高的缩略图不满足品牌的最小尺寸要求，可将 `navigation` 设为 `"text"`，只显示名称链接。两种模式共用原有锚点，品牌正文中的主图和文件入口保持不变。协作者重新生成首页前需更新印夏，旧版本会忽略此设置。
- 品牌之间用分隔线隔开。没有当前发布时，标题下会说明是尚未发布，还是已有发布但未指定当前使用哪一版。有当前发布时，显示头图或展示卡和两栏信息表。若设置了获取原件前的提示，会在头图前显示。表中列出品牌关系、当前发布和文件入口，按实际内容补充用途、标语、副标语、链接、标语组合版、应用图标和动态标志。标语第一行加粗，拼音用小字。使用展示卡时，表格第一行另放主版原件。生成了 `latest/` 才列出相应的主版配色和目录链接，否则“查看文件”只列主版。每个有成员的系列各有一张表，说明各品牌如何体现系列关系，并列出成员。品牌导航和系列表都链接到每个品牌标题前的固定锚点 `#brand-<项目短名>`，它不随展示名变化，外部也可以引用。品牌标题若在 GitHub 上生成同名锚点（如名称“Brand Demo”），`index` 会拒绝生成。
- 品牌头图默认是当前发布的静态主版。选定的动态标志在不播放时画面与当前主版一致，就可以在 `[readme.hero]` 中按项目短名改用它，如 `demo = "motion:002"`。`check` 会渲染比对，画面不一致时会提醒。该动画不再在信息表中重复。生效的标语图（选定的独立标语图，否则发布里的 `tagline.svg`）显示在头图下方，`latest/` 有反白版时深色页面自动换用它，有 `slogan.svg`（标志与标语）时列在信息表中，登记的标语文字也照常列在信息表中。
- 想让头图同时带上标语，可以给品牌做一张**展示卡**：它是 `readme`（1280×600）与 `readme-narrow`（720×608）平台的封面，属于宣传资料，仅供展示，不是标志或标志组合版式。`./logo cover new demo readme --platforms readme,readme-narrow --background paper --rule vermilion --dark-background indigo_5 --dark-rule vermilion` 按原展示卡版式起稿：标志居中，其下是短线和生效标语图的各行（有 `slogan.svg` 时直接嵌入它），给了 `--dark-background` 时另起深色稿 `<画幅>.dark.svg`，标语改用标语图的深色版 `tagline.dark.svg`（`./logo tagline dark` 生成）。标志与标语分组都只能移动、缩放，标语可以逐行调整，`check` 逐行核对；展示卡只能用矢量与色板色，不能在其他位置自排标语。预览给用户看、上线（`cover status … live`）后，用 `./logo cover select demo 001 --readme --decision 004` 设为首页头图（每个品牌一个，换头图须新的决策记录，`--readme --clear` 取消；设为首页头图期间不能直接下线）。`./logo latest` 再把设计稿去掉参考线写入 `latest/<slug>-card[-narrow][-dark]-latest.svg`，`check` 逐字节核对；首页用它取代头图和头图下的标语图，窄屏（640 px 以下）与深色模式自动切换，替代文字为“<品牌名> 宣传图”。信息表第一行另放主版原件，默认高 96px。能从当前发布的 `guide.md` 识别出主标志最小宽度时，系统会按比例调高过小的主版。识别不了时，`index` 和 `check` 会提醒你核对。展示卡内的标志随整张图缩放。请按页面中图片实际占用的宽度核对标志尺寸和四周留白，屏幕宽度还包括页面边距。同一品牌不能同时在 `[readme.hero]` 中指定动态标志。出新发布或换了生效的标语图后，用 `./logo cover sync-logo` 更新展示卡，否则 `check` 报错。展示卡超过 100 KB 时会提醒。旧的 `[readme.card]` 配置已废弃，`index` 与 `check` 会报错并给出迁移步骤。
- 品牌改名时，可在 `[readme.legacy_anchors]` 中按项目短名保留旧链接。例如旧链接末尾是 `#晴夏-qíng-xià`，可填 `demo = ["晴夏-qíng-xià"]`。从旧页面核对锚点，填解码后的文字，不带 `#` 或 GitHub 添加的 `user-content-` 前缀。印夏会在对应标题前、固定锚点之后生成隐形锚点，旧锚点不能用 `brand-<项目短名>`。请核对它与简介、声明中的自定义入口没有重名，发布后分别试用新旧链接。旧版印夏会忽略此表，协作者重新生成首页前须先更新工具。没有旧链接时省略此表。

要在某个品牌下展示项目仓库、独立模板仓库或社交主页，可在 `[readme.links]` 中以该品牌的项目短名列出公开链接。每项填写单行名称 `label` 和完整的 HTTP 或 HTTPS 地址 `url`，首页按数组顺序展示。模板仓库公开后再添加其地址。`[readme.usage]` 可以单独填写一句用途说明，值为单行纯文本。假设仓库中已有项目 `demo`，可添加以下配置。

```toml
[readme.links]
demo = [
  { label = "主仓库", url = "https://example.org/demo" },
  { label = "模板仓库", url = "https://example.org/demo-templates" },
]

[readme.usage]
demo = "本项目的官方社交账号也用这个标志作头像。"
```

以下以 `studio` 为例。先只读预览两份输出，核对目标、差异和需要保留的内容。旧仓库首次使用或本地 `.cache/` 被清空后，若现有文件与预览完全一致，可先运行一次普通 `index` 记录生成文件的校验值，再改动来源。下次更新时，印夏会用这个值核对文件是否变过。

```bash
./logo --repo studio index --preview
```

若文件来源不明、有未解释的手改或其他工具的内容，或旧文件意外缺失，印夏会阻止写入。先核实来源和删除意图，将要保留的内容迁回相应配置或记录，再预览。只有明确批准替换或重建时，才用 `./logo --repo studio index --confirm <预览摘要>` 代替下面的生成命令。摘要绑定本仓、输入和两份输出，变化后需重新预览。

正常刷新会替换有变化的看板和已启用的首页。展示卡配置无法读取或缺少必需的设计稿时，请先核对并恢复来源，再更新 `latest/` 和首页。撤下展示卡请用 `./logo cover select <项目> --readme --clear --decision <编号>`。生成期间请暂停编辑相关文件。目录锁会串行执行印夏的生成命令，外部工具仍可改动文件。发生中断时请检查两份文件的实际差异，保留外来编辑，再重新预览。请检查命令结果，再核对声明、固定链接和其他工具维护的文件摘要。将配置、项目记录与相应生成文件在同一设计仓库一起提交。

```bash
./logo --repo studio index
./logo --repo studio check
```

## 使用流程

```mermaid
flowchart LR
    A[需求访谈与确认] --> B[概念图与设计方向]
    B --> C[SVG 版本与预览]
    C --> D[用户评审与决策]
    D -->|修改| C
    D -->|定稿| E[发布版式与指南]
    E --> F[导出交付物]
    F --> G[确认交付并记录状态]
```

### 与 Agent 协作

[完成安装](#安装)后，请先确认 AI 助手（Agent）有权查看已登记仓库的待办，并能读取本地文件、编辑 SVG 和运行命令。让它先阅读 [AGENTS.md](AGENTS.md)，再按对应工作流操作。可以从下面的请求开始：

> 请阅读 AGENTS.md 和 .agents/skills/logo-workflow/SKILL.md，先运行 ./logo repo list 和 ./logo status --all-repos 告诉我现有仓库与待办，确认目标仓库。我想为一个品牌设计 Logo，请先完成需求访谈，确认项目类型、品牌信息、视觉偏好和使用场景，再开始设计。

设计方法（从简报到概念筛选、起稿、精修与自查）见 [设计方法](.agents/skills/logo-workflow/references/design-method.md)；标志含汉字、拼音或中西混排时，另见 [中文字标与中西混排](.agents/skills/logo-workflow/references/chinese-typography.md)。

每次开始 Logo 工作先看 `./logo repo list` 和 `./logo status --all-repos`，确认目标仓库。后续可用 `./logo --repo <名称> status` 查看该仓库。预览或对比图生成后，需要打开并交给用户审阅，再把结论记录进项目。

### 1. 确认需求并建立项目

以下以虚构项目 `demo` 演示独立 Logo 流程。**按阶段执行；中间的文档填写、设计和用户评审完成后，再执行下一阶段。**

先[完成安装](#安装)，确认有权写入目标设计仓库。下例会将本机默认选择切到 `default`，影响各会话后续未指定 `--repo` 的命令，并在 `projects/demo/` 创建项目。

使用其他仓库或多人并行时，跳过 `repo use`，改用 `./logo --repo <名称> …`，并将 `projects/` 和 `git -C projects` 替换为对应的仓库路径和提交位置。

```bash
./logo repo use default
./logo new demo --name "示例品牌" --targets svg,favicon,ios,android,avatar
```

填写 `projects/demo/brief.md`，包括品牌理念、文字内容、视觉偏好、使用场景、字体策略和需求确认；再维护 `project.toml` 的色板与导出配置。简报缺少必需章节、字段或仍有占位时，系统会拒绝新建设计方向。

有参考图时先用 `./logo concept` 登记来源；后续版本可通过 `--inspired-by` 引用。品牌系列项目还需要先建立系列并填写系列规则，详见下方扩展工作流。

### 2. 建立方向并迭代 SVG

先[建立项目](#1-确认需求并建立项目)并填完简报。以下命令创建方向 A 和首个版本，新项目从 `briefing` 进入 `exploring`。

```bash
./logo direction demo A geometric --title "几何方向"
./logo version demo A
```

完成以下文件：

- `directions/A-geometric/direction.md`：一句话理念、核心理念、标志结构与视觉基调。
- `directions/A-geometric/v001/logo.svg`：实际设计，使用项目色板中的颜色。
- `directions/A-geometric/v001/notes.md`：改动说明、理念体现、自查（没检查的如实写“未检查”）与评审记录。

上述路径均位于 `projects/demo/`。文字须使用[已登记并下载的字体](#4-按需下载字体)，通过 `./logo outline --project demo …` 转曲。预览和对比需要[渲染工具](#1-准备环境)，重跑会更新缓存中的同名图片。

```bash
./logo preview demo A-v001   # 配色、小尺寸、剪影 / 眯眼 / 镜像 / 倒转三行
# 有多个候选版本时，可生成对比图（先看单色结构，再看彩色）：
./logo compare demo --mode mono
./logo compare demo
```

审阅预览、填完文档后，[核对设计仓库的提交](#核对设计仓库的提交)。**提交会冻结本版 SVG**。本例的提交说明可用 `[demo] A-v001: geometric direction`。

下一次修改用 `./logo version demo A` 创建 `A-v002`，评审文字在原记录末尾追加。

### 3. 记录定稿决策并发布

完成[设计迭代](#2-建立方向并迭代-svg)，请用户确认最终选了哪一版、为什么选它。把选择和理由写进决策记录，再设置选定版本。下面以 `A-v001` 为例。

```bash
./logo decision demo finalize-a-v001 --title "确认 A-v001 定稿"
```

先填写新建的决策文档，记录选项、取舍和用户结论。核对稿号后，再设置选定版本并创建发布。

`release` 创建发布目录时就会把它设为当前发布，同步选定方向和版本，并将阶段改为 `releasing`。此时还需完成版式、指南和评审。

```bash
./logo state demo selected_version=A-v001
./logo release demo --from A-v001
```

首次发布生成 `projects/demo/releases/r1/`。修订已有发布时可用 `./logo release demo --from rN`，它会沿用指定发布的主标语和副标语。各品牌单独编号。设计稿 `A-v001` 是方向 A 的第 1 稿，图标稿 `v001` 是这个图标的第 1 稿，发布号 `r1` 表示这个品牌的第 1 次发布。三种编号分开计算。新发布取该品牌已占用的最大序号加一，撤下或回退也不回收。命令只核对本仓工作区、暂存区和本地可见的 Git 历史。浅克隆、离线分支或多人并行发布时，先核实完整历史和在办编号。

提交前须完成以下内容。

- `layouts/primary.svg`：必需主版，由选定版本起稿。按需增加 `icon.svg`、`horizontal.svg`、`wordmark-cn.svg`、`wordmark-en.svg`、`wordmark-pinyin.svg`，以及标志与标语的组合版 `slogan.svg`、只有标语的 `tagline.svg`（不含标志与品牌名；也可不随发布，改用 `./logo tagline` 单独管理）；单色、反白可用 `<版式>.mono.svg`、`<版式>.reversed.svg` 覆盖。App 图标、网站图标与头像不放在发布里，需要专门设计时用 `./logo icon`（见扩展工作流）。
- `release.md`：填写发布说明和标语（按中文、拼音、英文排列，没有则填“无”；两句之间用 2 个半角空格、不加标点，拼音逐字分写、全部小写，只有专名首字母大写，如“不止为正  习以成常 / bù zhǐ wéi zhèng  xí yǐ chéng cháng / KeepTrue  DayForge”，当前发布不合规范时 `check` 提醒），并引用真实的 `decisions/NNN-*.md`；编号以命令输出为准。另可登记一条副标语（句式不限，用于项目 README、封面文案与宣传，不进标语图），没有则填“无”。主标语和副标语随发布冻结，追加评审不能改变登记内容。改标语要出新发布。提交、导出和更新固定副本时会核对 `slogan.svg`、`tagline.svg` 及各配色覆盖稿的转曲文字。中文和英文中的数字须与登记一致，合行、分行和与品牌名混排时都要保留原数值，包括小数点、负号、百分号和数值间的区间符号、斜线。拼音兼容 `Xia4` 这样的音节末尾声调写法，独立数字和音节用空格分开。旧稿把两种语言合写在一行时，`ying2ye4/24 hours` 这样的写法可按两侧登记的完整字段识别，`24/7` 和 `12:30` 中的符号仍须保留。两种语言之间的破折号 `—` 用于分隔文字，负数请明确写出负号 `−` 或 `-`。复制旧稿或新增配色稿时，原来登记的正文数字不能改作拼音声调。跟进新文字时可用 `./logo tagline version demo 001 --draft` 重新起稿。`tagline.svg` 里只能有登记的标语。
- `guide.md` 的标题使用项目名称和 `[readme.names]` 中登记的补充名。请在首次介绍品牌时核对完整展示名，填完标志结构、名称写法、最小尺寸、安全留白、错误用法与商标检索情况。指南会随交付物一起导出，附上所用字体及授权。

更新前请核对选定配置与原稿。图标、动态标志和独立标语图的选定配置读不出来或选定稿缺失时，先恢复来源再运行 `latest` 或相关导出命令。已提交或已暂存的版式、手工配色稿和网站图标简化稿 `small.svg` 意外缺失时，恢复后再生成相关目标。原本没提供这些可选稿时仍可自动排版或换色。生效的独立标语图须符合项目色板。用 `tagline select --release` 切回发布时会先检查发布标语图及其配色稿，发布没有标语图时可以直接取消独立稿。

需要固定地址时，**先核对外部引用**。刷新会覆盖当前副本，删除已不再提供的 `*-latest.svg`。若有入口将失效，先安排迁移。遇到只读文件时，先核对权限。如果写入或删除失败，印夏会尝试恢复整批副本。遇到其他程序同时编辑时，请核对提示中列出的文件再重试。运行 `./logo latest demo` 可将标志各版式和配色写入 `projects/demo/latest/demo-<版式>[-<配色>]-latest.svg`，选定的应用图标写入 `demo-icon-<编号-名称>-latest.svg`，生效的标语图写入 `demo-tagline[-<配色>]-latest.svg`，有封面设为首页头图时写入展示卡 `demo-card…-latest.svg`。命令最后会打印一段给其他项目 README 引用的 HTML：居中的主版（有反白版时深色模式自动切换），其下是生效的标语图，没有时用登记的标语文字；有展示卡时另附一段展示卡的 `<picture>`，并注明它是宣传资料，不可当作标志或标志组合使用。设计仓库是 GitHub 远程时地址指向当前分支，推送后生效。启用 `latest/` 后，每次发布、变更选定图标或生效的标语图时都要刷新并一起提交。

引用前请核对使用许可、署名和页面上的实际尺寸。主版引用片段默认高 120px。它和首页展示卡下方的主版使用同一套尺寸判断。若当前 `guide.md` 的“留白与最小尺寸”一节中，“最小尺寸”字段以“主标志宽度不小于 180px”这样的文字开头，印夏会按给出的最小宽度和图形比例，在需要时调高主版的显示高度。有多处下限、涉及尺寸的勘误或无法确定下限时，请按指南核对并调整。页面布局仍可能缩小图片。

```bash
./logo preview demo r1
```

用户审阅通过后，核对使用声明是否涵盖本次图样。新增授权需由许可人确认。按[设计仓提交检查](#核对设计仓库的提交)一并核实发布、固定副本与生成文件。提交会冻结版式，发布说明与指南此后只能追加。本例的提交说明可用 `[demo] release r1`。

### 4. 导出并交付

完成[发布和评审](#3-记录定稿决策并发布)，确认[渲染工具](#1-准备环境)可用。**导出会替换当前发布下所选目标的整个目录，重写 `guide.md` 和 `manifest.json`**，其他目标的产物保留。请先另存需要保留的旧文件。以下两种命令按需任选一种。

```bash
./logo export demo
# 也可只重新生成指定目标：
./logo export demo ios avatar
```

交付物位于 `projects/demo/dist/r1/`，包含目标文件、`guide.md` 和 `manifest.json`，不提交 Git。旧指南首行仍是只含当前项目原名的默认模板标题时，导出副本会按当前 `[readme.names]` 补全品牌名。发布原文、自定义标题和已有全名保持不变。导出的 `guide.md` 末尾会自动附上色板（HEX 与 RGB）、标语和标志所用字体及授权；有标语时，设计仓库首页和交接说明书也会显示。

| 导出目标 | 主要产物 |
|---|---|
| `svg` | 发布中的标志版式及彩色、单色、反白配色 |
| `favicon` | 多尺寸 PNG、ICO、Apple 触控图标 |
| `ios` | 不透明 App 图标 |
| `android` | 多密度图标、Play 图标、自适应背景/前景/单色层 |
| `avatar` | 多尺寸社交头像，图形留在圆形安全区内，适配圆形裁切 |
| `motion` | 选定的动态标志：可在网页中播放的 SVG 母版与 GIF（帧率、尺寸见配置的 `[motion]`） |

各用途优先采用 `./logo icon` 选定的图标。未选定时，App 图标和头像分别查找本次导出的发布中已有的 `app-icon.svg` 和 `avatar.svg`。只查这一版，缺少对应文件时自动排版并提醒，图形优先取 `icon.svg`，缺省时用 `primary.svg`。自动生成的网站图标使用透明底彩色图形，App 图标与头像按项目底色和配色配置排版。非方形原稿会等比居中放入方形画布，App 图标用品牌底色补边，网站图标和头像用透明补边。同一份非方形稿兼作 App 图标和头像时，`icon preview` 分开显示两种圆形裁切。此处理不改原稿和固定地址副本。具体尺寸与规则见 [Logo 导出配置](config/logo-targets.toml)。

`manifest.json` 记录仓库名称、发布来源、设计版本、每个目标对应的系统提交、项目提交、渲染器版本及文件 SHA-256。部分导出只核对本次生成目标需要的选定来源。其余目标的文件与清单一致时保留原来源，文件已被改动时将来源字段标为空。导出命令先备齐成品、指南和清单，再一起替换。替换报错时会尝试恢复原件。若恢复失败，保留命令提示的备份，核对文件后再操作。图标类目标（favicon、ios、android、avatar）还记录各用途来自选定版本、旧发布手工版式或自动排版。导出后又选定了新图标时，`./logo status` 会提醒重新导出。独立图标、动态标志与标语图的来源发布按所选版本的 `notes.md` 记录。仅记录跟进意见不会改变已有稿件的制作依据。复现导出时应保持这些版本与配置一致。

实际完成交付后，再用 `./logo state demo stage=delivered` 更新阶段。按[设计仓提交检查](#核对设计仓库的提交)保存状态和看板，保留已生成的交付目录在本地。

### 核对设计仓库的提交

先[确认目标仓库](#系统与设计仓库)，检查用户授权的操作范围。以下示例只适用于 `default`。其他仓库需将命令前缀换为 `./logo --repo <名称>`，并把 `git -C projects` 的路径换成实际仓库路径。依次执行，遇到错误先停下。

1. **先看现状**。分别检查准备提交的内容（暂存区）、工作区里尚未暂存的改动，以及 Git 尚未跟踪的文件。已暂存的其他工作也会进入普通提交，应先保留并隔离。只获准查看时，做到预览为止。

```bash
git -C projects --no-optional-locks status --short --branch --untracked-files=all
git -C projects --no-optional-locks -c diff.autoRefreshIndex=false diff --no-ext-diff --no-textconv --cached
git -C projects --no-optional-locks -c diff.autoRefreshIndex=false diff --no-ext-diff --no-textconv
./logo --repo default index --preview
```

2. **核对后再生成**。看板和已启用的首页会一起更新。遇到手改、缺失或其他来源的内容，按[生成看板与首页](#生成看板与首页)处理。确认差异后运行 `./logo --repo default index` 和 `./logo --repo default check`，检查图样授权、固定地址和受影响的摘要。

3. **按路径暂存并复核**。只选本次确认的文件或改动块，包含对应的来源和变更过的 `PROJECTS.md`、`README.md`。例如只更新交付阶段和看板时，可以用 `git -C projects add -- demo/project.toml PROJECTS.md`。不要把其他项目或同一项目的无关修改带入提交。

```bash
git -C projects diff --cached --check
git -C projects diff --cached --no-ext-diff --no-textconv
./logo --repo default check --scope projects --staged
```

4. **获准后提交**。核对新增、删除、路径、权限位、二进制内容及生成结果，确认暂存区仅含本次改动，再按实际阶段提交。例如交付记录可用 `git -C projects commit -m "[demo] mark r1 delivered"`。提交后核对父提交、文件树和剩余改动。推送须另有授权。

## 扩展工作流

先[完成安装](#安装)并[确认目标仓库](#系统与设计仓库)。下列涉及发布成果的操作需要已有的[发布记录](#3-记录定稿决策并发布)。

| 场景 | 入口与说明 |
|---|---|
| 品牌系列 | 用 `./logo series` 查看系列。子品牌若沿用母品牌的标志，或有自己的标志但要表明与母品牌的关系，都要等母品牌发布后才能加入系列。规则调整后，用 `./logo series rule` 引用已有决定，先用 `--preview` 核对，再追加完整的现行要求。上述两类子品牌要把设计稿定为发布版时，用 `./logo series compare <系列> --with <子品牌>=<待评版本>` 生成对比图，给用户看并按清单逐项确认。用对比结果里的全部稿号记录评审。这一稿最近一次系列评审必须通过并有记录。母品牌改版后，逐个确认子品牌是否也要改，并记录决定。详见 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md) |
| 外部 Logo | `./logo inbox`、`./logo import … --analyze`；先展示预演，逐项确认颜色、来源和使用条款。同一种原色只能有一个处理方案。修改选择或同名预演图被替换后，请重新预演。详见 [导入工作流](.agents/skills/import-workflow/SKILL.md) |
| 外部 Agent 交接 | `./logo handoff brief`、`receive`、`validate`、`feedback`；外发说明书前确认用户同意。交接标记为 `YinXia`，生成的通用 skill 标识为 `yinxia-handoff` |
| 封面与家族封面 | `./logo cover platforms` 查看[平台规格](config/cover-platforms.toml)。先立项、登记素材，再设计和预览。标志只能引用发布版并移动、缩放。静态封面请用完整、可读取的单帧图片。标志和成品要用的图形定义请放在参考线层外。CMYK 照片建议先转为 RGB 并核对颜色。`./logo cover export` 默认每个平台导出 PNG 和 SVG。**SVG 含整张素材，包括裁切后看不见的部分**，转交前请核对授权。只要 PNG 时加 `--format png`，已有 SVG 会保留。详见 [封面工作流](.agents/skills/cover-workflow/SKILL.md) |
| 母品牌与封面同步 | 命令列出母子品牌当前的配色差异，其中可能有之前决定保留的颜色。先确认哪些要改，再用 `./logo series sync` 记录跟进的母品牌发布。用 `--palette all` 同步全部列出的颜色，或只指定确认要改的色名。保留原色用 `--palette none`。保留旧色时会避开本次新增的色名。若合并后的色值或配色映射无法兼容已有设计，同步会在写入配置和跟进记录前停止。封面同步会改写各画幅（含预备稿）的 Logo 和封面配置，用 `./logo cover sync-logo` 后重新预览 |
| 应用图标与头像 | `./logo icon`；以标志为基础单独设计 App 图标、网站图标和社交头像，记录依据的发布号。选定图标须引用决策记录。标志改版后，确认图标是否也要更新并记录决定。详见 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md) 第 4.5 节 |
| 动态标志 | 用 `./logo motion` 为标志设计开场或循环动画，单独保存各版动画稿。在 `motion.md` 写清动作表达的含义。母版只用 `./logo motion rules` 列出的 SMIL 子集（淡入、位移缩放旋转、形变、描边生长与遮罩逐笔露出），预览输出关键帧与 GIF。SVG 可播放一次或循环，导出的 GIF 会循环播放。选定须引用决策，标志改版后记录是否跟进。系列在 `series.md` 的“动效语言”约定共同的动作与节奏，可用 `./logo series compare … --with <项目>=motion:001` 逐帧对比。详见 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md) 第 4.6 节 |
| 标语图 | `./logo tagline`；只有标语的排版可不随发布、单独设计迭代：首版按登记的标语与项目字体转曲起稿，选定须引用决策，同一项目只选定一个，`select --release` 取消选定，有发布版 `tagline.svg` 时改用发布版。保留历次稿件和决定。改选或取消后，有新稿或尚未完成的跟进任务时仍会提醒。选定且文字与当前发布的标语一致时优先生效，latest/、首页、引用片段与 svg 导出都用它；标语改了以后记录是否跟进。新发布取消标语时，问用户后用 `./logo tagline follow demo 001 --result keep --note "用户意见"` 记录不跟进。之后重新登记标语时再核对。详见 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md) 第 4.7 节 |
| 首页展示卡 | `readme` 平台的封面（宣传资料）：`./logo cover new` 起稿、`cover preview` 给用户看、上线后 `./logo cover select <项目> <编号> --readme --decision <编号>`，再 `./logo latest` 写入 `latest/`，`./logo index` 用它取代头图与标语图。详见上文[生成看板与首页](#生成看板与首页) |
| 单张渲染 | 会覆盖 `dist/render/<发布号>/` 中的同名文件。示例 `./logo render demo primary --mode mono --size 800` |

查看完整参数：

```bash
./logo --help
./logo import --help
./logo series --help
./logo cover --help
./logo icon --help
./logo motion --help
./logo handoff --help
```

## 检查与安全规则

[完成初始化](#2-克隆并初始化)后，系统与各设计仓库的提交钩子都会运行对应的 `check`。如有错误，请先修复再提交。规则总览见 [AGENTS.md](AGENTS.md)。

| 对象 | 规则 |
|---|---|
| 版本 SVG、发布版式、图标、动态标志、独立标语图及其深色稿、概念图、已登记封面素材 | 提交后不可修改或删除；通过新版本、新发布或新素材继续迭代 |
| 方向、版本说明、决策、概念记录、发布说明、指南、系列规则、应用图标说明等过程文档 | 提交后只允许在末尾追加，保留原有字节、换行格式和末尾空行 |
| SVG | 使用 `viewBox`，由四个有限数值组成。原点坐标可以为负，宽和高必须大于零。文字转曲；颜色来自色板（应用图标另可用配色模式的映射色与纯黑白）；禁止脚本、事件、外链与 Logo 内嵌位图 |
| 新建文档 | 提交前填完模板占位；发布说明引用决策，参考图须登记 |
| 提交内容 | 系统与各设计仓库均采用目录白名单；设计资料禁止符号链接和嵌套 Git 仓库（不进 Git 的收件箱除外，其中的链接不会被导入）；缓存、依赖、临时文件、生成物、字体文件和凭据受忽略与钩子检查保护 |
| 敏感内容 | 扫描已知密钥特征和敏感字段中的长字符串，覆盖大文件及二进制中的明文；诊断不回显匹配内容 |

新项目需一并提交 `project.toml` 和 `brief.md`。新发布须包含发布记录、使用指南和主版，并能沿来源追溯到设计版本。指南和决策记录须填写正文。列表字段可在同一行填写，也可在下一行缩进后填写文字或子列表。只有注释、标题或同级的下一项仍算空字段。旧发布原本就缺少指南时，检查会提醒，仍可提交无关改动。导出该发布前须补齐指南，已提交的指南仍只能追加。

图标、动态标志和标语图每次选定、切换或跟进时，须一起核对配置、追加记录和引用的版本。跟进记录须保留用户意见和前后两次发布。一次选定多个稿次时，涉及的中间版本和依据的发布也要能在提交中找到。动态标志按版式起稿时须保留该版式。可引用已有决策或与本次改动一起提交，新引用的旧决策也须有正文。向已提交的发布记录追加新引用时，同样要核对本次提交中的决策内容。系统沿版本说明逐级核对所引用的基稿和发布。来源缺失或无法读取时，请先恢复原记录再选定、更新首页或导出。已选版本的依据缺失时，`./logo status` 会提示哪些来源无法核对。只生成不依赖这些稿件的目标仍可继续。

概念图和封面素材的图片与说明一起登记。若缺了其中一份，先从原件或历史记录恢复，再登记新图。不要用同名新图补旧记录。

更新首页和固定副本前，系统会核对展示卡各画幅和深色稿的画布尺寸、配色与引用。展示卡只用静态矢量图。若含动画、位图或相互冲突的引用，命令会在写入前停止。更换展示卡时，请将新旧封面的 `cover.toml`、`cover.md`、相应决策及更新的固定副本和首页一起提交。取消时也要保留撤下记录和决策。若选定期间其他操作改变了封面配置，先核对最新的头图和决策，再决定是否重试。旧卡若漏记过撤下，先核对已提交的配置和决策，在原说明末尾用普通段落补记当时的操作和决策文件名。不要照抄命令生成的操作标题，检查会把它当作本次新动作。

子品牌跟进母品牌发布时，须一并提交 `project.toml`、系列的 `series.md` 跟进意见和更新后的看板。同一发布后续补色也要一起提交。检查按品牌核对本次记录写明的色值、为旧稿保留的色名和配色映射。多次跟进同一色名或映射时，以本次最后一条涉及该项的记录为准。未涉及的颜色仍可单独维护。系列同步、写入项目配置的命令和向 `series.md` 追加记录的操作共用仓库锁。遇到并发更新时，先核对最新意见再重试。导入预演后如果色板或系列规则有变化，请重新预演并与用户确认。

提交时以暂存区中的设计配置、方向数、项目看板及生成的首页为准，检查 SVG、不可变文件及敏感内容；几何与目录一致性检查仍需工作区文件，暂存区中的 SVG 或配置文件若在工作区缺失，须先恢复再提交。设计仓库钩子根据实际提交目录选择检查对象，不受 `repo use` 切换或其他仓库 Git 环境变量影响；部分提交仍检查该次提交自己的暂存区。系统检查的范围见[系统验收](#系统验收)。

手动运行 `./logo check` 还会查看当前发布是否可交付、历史不可变性、钩子状态和备份情况。历史检查也会核对合并时新增的冻结稿和标语改动。浅克隆每次只检查本地可见的历史，补齐历史后请再运行一次检查。`check` 也会提醒单色细节丢失、图标安全区、封面过时或平台规格需复核等问题；视觉与授权判断仍需要用户参与。

预览、临时脚本放 `.cache/`；外部原件进入所选仓库的收件箱；导出结果放对应品牌的 `dist/`。这些目录均不进入版本控制。字体只提交登记和授权文件，密钥应存放在仓库之外或环境变量中。

## 开发与维护

### 系统验收

先[完成安装](#安装)，在系统仓根目录核对当前分支、基线、已暂存和未暂存差异及未跟踪文件。只改系统时，无需打开设计仓或执行全仓状态查询。按 [AGENTS.md](AGENTS.md#系统开发) 确认目标、需保留的行为和验收证据。可在当前任务中记录，不必另建流程文件。

| 场景 | 命令 | 检查对象 |
|---|---|---|
| 开发中快速核对 | `./logo check --system-only` | 系统配置、模板、字体登记、目录、敏感内容、钩子及本地备份状态。跳过设计仓、登记表、收件箱和设计缓存 |
| 定位问题 | `./logo selftest test_unit` | 先跑相关用例，必要时用 `-j 1` 串行排查 |
| 回归旧流程 | `./logo selftest` | 当前系统工作区，包括未忽略的新文件。修改代码、模板、配置或钩子后，提交前须完整运行并通过 |
| 核对拟提交内容 | `./logo check --system-only --staged` | 系统暂存区的配置、模板清单和变动文件，仍会核对工作区的模板及本机字体 |
| 复验准备提交的完整文件树（暂存树） | `./logo selftest --staged` | 在临时副本中运行暂存版本的用例。输出 Git 树 ID，便于和提交后的 `git rev-parse HEAD^{tree}` 对照 |

**先审查再运行测试**。测试会执行仓库内的代码并在临时仓库中演练初始化、提交、导出等流程。默认最多 8 个进程，留意缺少渲染工具或字体导致的跳过。暂存自测会在本地生成 Git 树对象，使用临时环境和本机已安装的依赖、字体。它隔离文件版本，仍需信任被执行的代码。

提交前复核全部暂存差异和许可清单。若工作区测试用到了未暂存的文件，或两次检查之间内容发生了变化，按最终暂存树复验。修复缺陷时保留触发输入，用相同条件检查修复效果和相邻边界。涉及实际使用体验时，另记使用者的反馈和未覆盖的场景。

**检查范围**　系统提交钩子沿用 `--repo default check --staged --scope system`，可能读取默认设计仓并报告提醒。仅获准检查系统时，用 `--system-only` 做开发检查，实际提交前另核钩子的访问范围。只有确需联查且有权访问所有登记仓库时，才运行 `./logo check --all-repos`。

### 交付与维护

- **许可清单**　将本次拟交付的系统文件放入干净副本，按已确认的授权范围用允夏工具更新清单。私有采用记录留在本机 `.yunxia/source-delivery/`。更新前先将该目录的 `PROJECT-RIGHTS.md` 和清单所列文件逐一与本次修改前的提交核对。若记录落后，保留旧副本，找回与提交对应的记录或请许可人重新确认当前范围，不能从公开摘要推断授权。最终用 `git archive` 导出核定版本的 ZIP，运行 `verify-all --artifact` 核验。设计资料、字体文件和缓存另行管理。
- **协作与交付**　分工前明确各自的写入范围和最终整合人。交接时带上仓库、基线、改动、验证证据和未决事项。获准提交后核对实际文件树和剩余差异。获准推送前检查目标引用、实际推送地址及将新增的完整历史，推送后逐仓读回。不要把本地测试通过当作远端交付完成。
- **清理与归档**　已纳入 Git 的历史版本由 Git 保留。可重建的临时输出确认无用后清理。需追溯的本地审查资料按任务归档并核对文件摘要。不要整目录清空 `.cache/`，其中还可能有导入原件、来源说明和生成凭据。

系统改动在根目录提交，设计改动在各自仓库提交。更新或搬迁系统后，先[重新登记失效的路径](#接入已有设计仓库)。同步会重设系统和目标仓库的 `core.hooksPath`，按模板覆盖有差异的设计仓库 `.gitignore`，并重新安装 Python 依赖。请核对[权限与联网条件](#2-克隆并初始化)，保存自定义设置后，对每个已登记仓库运行 `./logo --repo <名称> setup`。如 `.gitignore` 有更新，在对应设计仓库单独提交。

## 常见问题

首次运行请先[安装](#安装)，已有仓库的登记和切换见[系统与设计仓库](#系统与设计仓库)。

**为什么 GitHub 上没有项目看板或示例品牌？** 公开仓库只分发系统；看板和实际项目在本地独立的设计仓库中生成，示例中的 `demo` 只是流程演示。

**旧 `projects/` 需要拆分或迁移吗？** 不需要，它继续作为 `default` 多品牌工作区运行。新仓库可与它并存；`repo add` 只登记符合结构的独立仓库，不拆分已有历史。

**只用命名仓库时，默认仓库能删吗？** `projects/` 是独立仓库。**删除它会一并删除本地设计文件和 Git 历史**，系统仓库无法恢复未备份的资料。先核实备份可恢复，并用 `./logo repo use <名称>` 将本机各会话的默认选择切到可用仓库，再决定是否删除。仍有其他可用仓库时，普通 `setup` 不会自动重建它。按[初始化说明](#2-克隆并初始化)运行 `./logo --repo default setup` 可重建空仓库，同时重新安装依赖并设置钩子。

**切换仓库后操作不明确怎么办？** 先运行 `./logo repo list` 核对路径，再显式使用 `./logo --repo <名称> …`。可用 `./logo repo use <名称>` 切回常用仓库（如 `default`；默认仓库已删除时用其他仓库名）；`--repo` 只影响当前命令。

**`direction` 提示需求未完成怎么办？** 补齐简报必需章节、字段和用户确认；系列成员还须填完系列规则。删掉占位所在的整段不能代替填写。

**已提交文件需要修改怎么办？** SVG 用新版本或新发布，只追加文档在末尾补充记录。指南事实错误可追加明确勘误，再按[导出步骤](#4-导出并交付)替换对应目标和交付指南。已提交指南仍留有模板占位时，须[新建发布](#3-记录定稿决策并发布)并填完。`./logo release demo --from rN` 会把新发布设为当前发布，`rN` 请换成原发布号。

**为什么新安装后有字体或备份提醒？** 字体按需下载；设计仓库默认只在本地初始化，远程地址由你自行配置。正式设计资料建议单独备份，系统仓库的远程不会备份项目数据。

**在哪里查找操作细节？** 命令参数看 `./logo <命令> --help`；完整设计流程看 [Logo 工作流](.agents/skills/logo-workflow/SKILL.md)，外部设计与品牌物料分别看 [导入工作流](.agents/skills/import-workflow/SKILL.md) 和 [封面工作流](.agents/skills/cover-workflow/SKILL.md)。

## 许可与标识

夏 Xià 以个人身份将本仓库中有权授权的原创代码、工具、配置、模板、测试、工作流和文档按《允夏宽松许可证》向公众提供。基准版和本次选用版均为 `2026.12.12`。接收者可在授权范围内完整选用该版或同一协议的任一后续正式版，同一次使用须遵守所选版本的全部条款。[许可全文](LICENSE.md) · [逐文件授权范围、采用日期与选版声明](PROJECT-RIGHTS.md) · [正式发布](https://github.com/XiaTian-X/YunXia-Agreements/releases/tag/yunxia-license/v2026.12.12)

页首图样是 夏 Xià 的「印夏 YìnXià」r1 主版，用于标识本官方项目。该图样单独适用《允夏品牌标识展示许可证》。夏 Xià 自 2026 年 12 月 13 日起以 `2026.12.12` 为基准并选用该版，允许接收者在原图样和用途范围内完整选用该版或同一协议的任一后续正式版。系统的宽松许可不授予标识使用权。引用、转载或分叉时，请保留图样来源与署名，按标识许可核对展示及项目身份用途。[图样与视觉规范](https://github.com/XiaTian-X/xia-logo/blob/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/yinxia/releases/r1/guide.md) · [反白版底板说明勘误](https://github.com/XiaTian-X/xia-logo/blob/95252ee234f821c0901688a258682e20a936b8f8/yinxia/releases/r1/guide.md?plain=1#L22-L24) · [设计仓库使用声明](https://github.com/XiaTian-X/xia-logo#使用声明) · [标识许可全文](https://github.com/XiaTian-X/YunXia-Agreements/blob/939f81e54e4915131d233e0ff1ce310c9fc3c18f/agreements/yunxia-brand-mark-display-license/LICENSE.md)

2026 年 11 月 30 日起已取得的[宽松许可 `2026.11.29`](https://github.com/XiaTian-X/YinXia/blob/1b63297faca29aafee3423765cf3e74cba1e128f/PROJECT-RIGHTS.md)和[标识许可 `2026.11.30`](https://github.com/XiaTian-X/xia-logo/blob/9fc6b19015150a349b5ccae4ca399400c0f3b6aa/README.md#使用声明)继续按原条件有效。转交历史材料时请保留原署名。

字体保留各自的 OFL-1.1 声明，系统调用的第三方依赖依各自许可提供。[字体登记](assets/fonts/fonts.toml) · [第三方与保留声明](THIRD-PARTY.md)
