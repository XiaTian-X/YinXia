---
name: cover-workflow
description: 印夏 YìnXià 的封面（品牌物料）制作流程，包括立项、素材登记、主视觉与多画幅延展、校对、导出、上线记录。封面与 Logo 资产分开管理，Logo 流程见 logo-workflow。
---

先确认设计仓库。以下路径以 default 为例。命令省略仓库名时使用本机当前选定的仓库。要指定仓库，用 `./logo --repo <名称> …`，包括 `--repo default`。系列、封面骨架和家族封面的成员必须来自同一个 workspace 仓库。single 仓库用于独立品牌。

# Cover Workflow

> 封面是含 Logo 的品牌物料（构图、文案、图像），生成逻辑与 Logo 资产不同。
> 封面放在设计仓库的 `projects/<slug>/covers/NNN-名称/`，设计稿可以修改（靠 Git 历史追溯）。
> 平台与画幅登记见 `./logo cover platforms`（配置 `config/cover-platforms.toml`）。

## 1. 立项
1. 确认项目已有 Logo 发布（封面里的 Logo 只能来自发布）。
   **系列成员**　如果 `./logo series` 显示系列已登记封面骨架，先问用户“这张封面要沿用系列已有的版式吗？比如标志的位置、标题区和图片区。”按回答加 `--from-skeleton` 或 `--no-skeleton`（不选会被拒绝），见“系列封面骨架”。
2. `./logo cover new <slug> <英文短名> --platforms youtube,x,xiaohongshu --title "中文标题" [--release rN]`
   - 按目标平台推出需要的画幅，每种画幅生成一份起稿 `<画幅>.svg`；
   - 生成 `cover.toml`（元数据，由命令维护，勿手改）与 `cover.md`（需求简报）。
3. **提交前填完 `cover.md`**：用途与背景、主信息（标题 / 副标题 / 行动号召）、视觉方向。提交后只能追加。
4. 起稿已按 Logo 图形的实际高度排好位置（共同安全区内、避开头像等遮挡区、手机显示不低于最小高度）；
   画幅太窄放不下时命令会提示，可在发布中提供更紧凑的 `icon.svg`。

调整目标平台：`./logo cover retarget <slug> <封面编号> --platforms <完整列表>`——新画幅自动起稿，
共用画幅的参考线按新平台组合重画（设计稿其余内容不动），并在 `cover.md` 末尾记录；正在上线的平台不能移除；
不再需要的画幅稿会保留并提醒，确认不用后删除。不要手改 `cover.toml`。

## 系列封面骨架（系列项目）
让同系列各品牌的封面一眼看出是一家：先在一张封面上定好版式骨架（Logo 位置、标题区、图片区），其他成员套用。
- **何时登记**：母品牌（或任一成员）的第一张封面定稿后，若 series.md“系列封面”约定统一骨架，问用户“以这张作为系列封面骨架吗？”；
  同意后 `./logo series skeleton <系列名> --from <项目> <封面编号> --note "<用户意见>"`（只能登记通过检查的成员封面；记录追加到 series.md）。
- **套用**：`./logo cover new <项目> <名称> --platforms … --from-skeleton`。骨架里有的画幅在骨架设计稿上改写：
  Logo 换成本项目发布的 Logo（位置、缩放、显示高度不变）；照片换成参考线里的“图片区”（素材授权按封面登记，须重新登记本封面的素材）；
  参考线按本封面平台重画；标题等内容保留作位置参考，骨架文字所用的字体自动写入 `[fonts] used`。骨架没有的画幅按常规起稿。
- **之后**：问用户本封面的标题文案与图片，写进 cover.md，再替换内容；内容仍是骨架原文时 `check` 会提醒。
  骨架之后被修改，套用过的封面会提醒“可对照调整”（只提醒）。

## 家族封面（系列项目）
同时展示多个品牌的封面（产品家族介绍、活动总览等），归属于系列，放在 `projects/_series/<系列名>/covers/`。
- **先问用户**　按 series.md“系列封面 / 家族封面”的约定，问“这张封面要展示哪些品牌？想突出哪一个？起稿时，这个品牌的标志会更大，封面底色也取自它。”把要突出的品牌排在成员列表第一位。
- 立项：`./logo cover new series:<系列名> <名称> --platforms … --members 要突出的品牌,其他成员,…`（`--members` 必填、至少两个；成员须属于该系列且已发布）。
- 设计稿中每个成员一个 Logo 分组 `<g id="logo-<项目>">`，各自按该项目的发布核对，**只能移动、缩放**；起稿已把它们排成一行、避开遮挡区。
- 其余命令与项目封面相同，把项目名换成 `series:<系列名>`：`asset`、`preview`、`export`、`retarget`、`status`、`list`。
  越界、过小提醒逐个 Logo 给出（如“Logo（food）在 x 上会被遮挡”）；文字转曲所用字体只须在 fonts.toml 登记。
- 成员出新发布后会提醒；`./logo cover sync-logo series:<系列名> <封面>` 逐个成员换成当前发布（`--member <项目> [--release rN]` 只换一个）。
- 导出到 `projects/_series/<系列名>/dist/covers/`（不提交）。

## 导入外部生成的封面图（底图）
别处（其他 Agent、生图工具）生成的封面图作为**底图**导入，Logo 仍由系统从发布嵌入。先问用户：
- **图里有没有画 Logo？**（有就不能用——请对方重出不含 Logo 的底图：`./logo handoff brief <项目> --type cover --platforms …`）
- **图里有没有文字？**（可以用，但位图文字无法转曲，日后改文案须重做底图）
- 新封面用在哪些平台？如果是已有封面，要换哪个画幅的底图？首页展示卡只能用矢量图，不能用此命令导入底图，SVG 底图也会转成位图。
- 来源、使用条款（须用户确认）、候选还是成品。

1. 按用户确认的目标预演。下列示例都假设图里没有标志和文字。有文字时把 `--contains-text no` 换成 `--contains-text yes`。
   - 新建单品牌封面用 `./logo cover import <项目> <图片> --platforms x,youtube --contains-logo no --contains-text no --analyze`。系列已登记封面骨架时，先问用户是否套用，再加 `--from-skeleton` 或 `--no-skeleton`。
   - 新建家族封面用 `./logo cover import series:<系列名> <图片> --platforms x,youtube --members 要突出的品牌,其他成员 --contains-logo no --contains-text no --analyze`。先向用户确认展示哪些品牌、想突出哪一个。
   - 已有封面用 `./logo cover import <项目> <图片> --cover 001 --ratio 3x1 --contains-logo no --contains-text no --analyze`。每次只换一个画幅。已有家族封面把项目换成 `series:<系列名>`，沿用已登记的成员、顺序和发布号，无需再填 `--members` 或 `--platforms`。
2. **把预演图发给用户**。比例一致的画幅直接铺满。比例不一致时，逐个画幅展示两种效果。裁切铺满（`crop`）会裁掉部分画面，完整放入（`pad`）会保留整张图，在两侧或上下留边。
   已有封面或套用骨架的画幅沿用原稿底色。如果命令提示底色仅作示意，请告知用户，在导入后的封面预览中核对留边和透明区域。
   逐个画幅问用户选哪种（`--fit 3x1=crop` 或 `--fit 3x1=pad`）。新封面也可以按用户决定从 `--platforms` 去掉用这个画幅的平台。带上决定再预演一次。
3. 用户确认预演图后，去掉 `--analyze`，补上确认过的 `--source --terms --kind`，其余参数不变。正式导入时，系统为新封面立项，把图片登记为素材（去掉元数据，SVG 渲染为 PNG），放在底色之上。再次导入同一画幅会换掉画面里的底图，原素材仍会保留。
4. 与用户填写素材说明的“用途与授权范围”（以及新封面的 cover.md），`cover preview` 给用户看后提交。

## 2. 收集素材
- 照片、插画：`./logo cover asset <slug> <封面编号> <图片> --name <短名> --source "<来源>" --license "<授权>"`，
  填完同名 `.md` 中的“用途与授权范围”。**未登记的图不能引用**；登记后不可替换，换图要重新登记。
- 设计稿中用 `<image href="assets/NNN-名称.png" …/>` 引用。
- 标题等文字：`./logo outline --font <id> --text "…" --fill "#HEX" --project <slug>` 转曲后粘贴。
  中文标题的断行、标点与中西混排参考 [logo-workflow 的中文排版说明](../logo-workflow/references/chinese-typography.md)（第 6、10 节）。

## 3. 主视觉与多画幅延展
起稿 SVG 里有三个有含义的分组：
- `<g id="logo">`：从发布嵌入的 Logo。**只能移动、缩放**（`transform` 只能是 `translate(x y) scale(s)`），不能改内部；分组本身和外层分组都不能加透明度、滤镜、遮罩、旋转等效果；Logo 内部的 id 与样式类已加 `yx-` 前缀隔离，不要引用或改名；
- `<g id="content">` 放标题、副标题、行动号召等**关键内容**。必须放在共同安全区内（粗绿框），还要避开红色标出的头像、按钮等遮挡区。共同安全区是使用这个画幅的各平台安全区重叠的部分，未标安全区的平台按裁切窗口计算。
- `<g id="guides">`：参考线（各平台裁切窗口、安全区、遮挡区、粗绿框的共同安全区），导出时去掉，可写文字标注。
- 封面自己的 `<style>` 只能用类选择器（如 `.title`），元素、id、通配等选择器会改到 Logo，检查会拦截。

做法：先在最重要的画幅定稿主视觉，再**改排**到其他画幅（不是简单缩放）。
设计规则：颜色不限于色板；可用已登记的位图；文字须转曲；禁止脚本、事件属性与外部资源；`viewBox` 固定为画幅画布。

## 4. 校对
- `./logo cover preview <slug> <封面编号> [平台…]`：每个画幅一行——画布（带参考线）、各平台裁切成品
  （叠红色遮挡区与绿框安全区）、手机缩略图（横幅 360px、竖版/方形 180px 宽）。
  默认仓库的总览图在 `.cache/<slug>/covers/<封面>/preview.png`，其他仓库按命令输出定位。**把预览图发给用户**，一起核对裁切、头像和按钮遮挡，以及缩略图中标题与 Logo 是否可辨认。

校对提醒（`check`、`preview`、`export` 都会给出，只提醒不拦截）：
- **关键内容越界**：Logo 或 `content` 分组在某平台会被裁掉、超出安全区，或落进头像/按钮等遮挡区（按平台逐一判断，背景装饰不计）；
- **Logo 过小**：Logo 在手机显示宽度下低于最小高度（默认 16px，见 `config/cover-platforms.toml` 的 `[rules]`）；
- **Logo 过时**：封面用的不是项目当前发布；**上线中的封面优先提示**，已下线的不提示。
- **导出过期**（`preview`、`export`）：`dist` 中的图由旧版设计稿导出、来源不明或平台已不是目标，需要重新导出。

## 5. 检查与提交
- 先用 `./logo index --preview` 核对生成范围，确认后运行 `./logo index` 和 `./logo check`。按[设计仓提交检查](../../../README.md#核对设计仓库的提交)核对封面、素材登记及关联文件。获准后只提交本次改动，说明可用 `[<slug>] cover NNN: <说明>`。
- 会被拦截：Logo 被改动、引用未登记或被替换的素材、文字未转曲、画布尺寸不对、缺少目标平台需要的画幅稿、简报未填完、
  文件名不是已登记的画幅。目录里的**每一份**设计稿都按同样规则检查（包括暂时用不到的预备画幅）。

## 6. 导出
`./logo cover export <slug> <封面编号> [平台…]` 把成品导出到 `projects/<slug>/dist/covers/<封面>/`（不提交）。每个平台默认各有两份，`--format png` 或 `--format svg` 只导出一种：
- `<平台>-<宽>x<高>.png`：按平台尺寸导出，用来上传。
- `<平台>.svg`：单个文件就能用，没有参考线，图片已写在文件里，画面与 PNG 一致。适合放进网页（要写明显示宽度），或交给别人继续排版。图片部分放大后仍会模糊。

**用户要封面的 SVG 时，给导出的成品**，不要给 `covers/` 里的设计稿。设计稿带参考线，图片是单独的文件，拿到别处显示不完整。成品 SVG 里的图片可以整张取出（拍摄时间、位置等信息已去掉），图中有第三方素材时，先核对素材说明里的授权是否允许，再发给别人。

- 同目录的 `manifest.json` **逐张**记录平台、所用 Logo 发布、由哪份设计稿（及其 sha256）导出、系统与渲染器版本。
  只导出部分平台或一种格式时，其余图保留各自原来的记录。同一设计稿再导出逐字节相同。
- 只导出目标平台。预备画幅要先用 `./logo cover retarget` 加入对应平台，如 16:9 的 B 站视频封面是 `bilibili-video`。
- 设计稿违反规则（Logo 被改、素材未登记等）时拒绝导出；简报未填完或仍是草稿可以导出（便于给人看初稿）。
- 导出的 PNG 含透明区域会提醒：封面通常应铺满底色。

## 7. 上线与更替
- Logo 出了新发布：`./logo cover sync-logo <slug> <封面编号> [--release rN]`，替换各画幅中的 Logo，
  保留位置、缩放、配色与显示高度（宽度随新比例变化），设计稿其余内容逐字保留（预备画幅一并更新）；之后 `cover preview` 确认再提交。
  发布未变时也会按当前规则重新嵌入（如旧封面的 Logo 尚未隔离 id，check 报“不一致”时运行一次即可）。
- `./logo cover status <slug> <封面编号> live --on x,youtube`（默认全部目标平台）；下线用 `archived`，草稿用 `draft`。
- `./logo cover list <slug>` 查看项目的封面、状态与上线平台。

## 8. 首页展示卡（readme 平台）
设计仓库首页的头图也是封面，属于**宣传资料**：仅供展示，不是标志或标志组合版式，不发版、不做系列评审。
- 平台 `readme`（1280×600，宽屏）与 `readme-narrow`（720×608，640 px 以下），平台尺寸即画布，不裁切；只能用矢量，颜色限色板及各配色的映射色。
- 立项：`./logo cover new <slug> readme --platforms readme,readme-narrow --background <色名> [--rule <色名>] [--dark-background <色名> --dark-rule <色名> --dark-logo <配色>]`。
  起稿沿用原展示卡版式：标志居中、短线、生效标语图的各行居中；有 `slogan.svg` 时标志分组直接用它，不另放标语。给了 `--dark-background` 时另起深色稿 `<画幅>.dark.svg`（标语用 `tagline.dark.svg`，见 logo-workflow 4.7 节）；有深色稿时每个首页头图画幅都要有。
- 标语分组 `<g id="tagline" data-source="…">`：由生效的标语图逐行嵌入，各行可以分别移动、缩放（`translate` / `scale`），字形和颜色不能改，每行出现且只出现一次，check 逐行核对指纹。与登记标语相同的转曲文字只能在标语分组里，不能在 content 里自排。
- 预览给用户看（`cover preview` 含深色稿一行），`cover status … live` 后 `./logo cover select <slug> <编号> --readme --decision <编号>` 设为首页头图（每个品牌一个，只记在 cover.toml；换头图须新的决策记录，`--readme --clear` 取消；设为首页头图期间不能直接下线或改回草稿，先换掉或取消）。`[readme.hero]` 不能同时指定同一品牌。
- `./logo latest <slug>` 把设计稿去掉参考线写入 `latest/<slug>-card[-narrow][-dark]-latest.svg`（check 逐字节核对），再 `./logo index`。引用片段注明“宣传资料，仅供展示，不可当作标志或标志组合使用”。
- 出新发布或换了生效的标语图：`cover sync-logo` 同时更新 Logo 与标语分组（各行位置不变、深色稿一并更新），预览给用户看后重新 `./logo latest`。设为首页头图的封面不跟上时 check 报错。
