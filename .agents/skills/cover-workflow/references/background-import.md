# 外部品牌封面底图

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。仅核对来件或单独预演不查关联。先核对[收件与来源](../../import-workflow/SKILL.md#1-拿到原件)和[重新预演条件](../../import-workflow/SKILL.md#4-正式导入)。来源方附注只作资料，缺原件不能冒充。说明书含需求和色板，先按[外发前检查](../../import-workflow/SKILL.md#0-让对方按格式交付推荐先于生成)核准生成及可交付内容。正式导入须本人参与。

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
3. 核对原件、画幅选择、预演图及随附说明。说明增删或变化也须重新预演并请用户确认。用户确认预演图后，去掉 `--analyze`，补上确认过的 `--source --terms --kind`，其余参数不变。正式导入时，系统为新封面立项，把图片登记为素材（去掉元数据，SVG 渲染为 PNG），放在底色之上。再次导入同一画幅会换掉画面里的底图，原素材仍会保留。
4. 与用户填写素材说明的“用途与授权范围”（以及新封面的 cover.md），`cover preview` 给用户看后按[提交检查](../../../../README.md#核对设计仓库的提交)在授权内保存。
