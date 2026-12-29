# 文字转曲与字体登记

命令沿用[主流程](../SKILL.md#开始前)确认的设计仓和授权范围，示例省略 `--repo <名称>`。`./logo fonts` 会汇总多仓使用情况，未获准时只核对[字体登记](../../../../assets/fonts/fonts.toml)及本次获准资料。下载新字体前须本人同意，转曲带 `--project` 会更新该项目的用字记录。

> 字体选择、汉字的视觉大小与灰度、字距、中西混排、拼音写法等排版经验见 [chinese-typography.md](chinese-typography.md)。

1. 核准读取范围后，查看已登记字体及下载状态。获准下载时用 `./logo fonts fetch <id>` 从官方地址获取并校验 SHA-256。
   **字体文件不进 Git**，只提交 fonts.toml 登记与授权原文。
2. 新字体入库：需要新字体时，先看 [font-candidates.md](font-candidates.md) 里核对过的备选，登记用的数据在同目录的 [font-candidates.toml](font-candidates.toml)，
   两份都不是登记表，里面的字体登记后才能使用。没有合适的再另找。优先 OFL/Apache 等开源字体，授权原文存入 `assets/fonts/<目录>/`，
   先核对官方固定下载地址、字体文件摘要及格式。只有第三方地址、没有直链或只有不支持的压缩格式时，暂不登记。
   在 `assets/fonts/fonts.toml` 新增独立的 `[[font]]` 条目，填全字段（含 sha256、download_url、retrieved_on，ZIP 包另填 archive_member），
   之后用 `./logo fonts fetch <id>` 下载并校验。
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
