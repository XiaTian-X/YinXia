# 开源字体备选清单

> 新增字体前先看这份清单，选定后按“登记一款字体”操作。怎么选字体见 [chinese-typography.md](chinese-typography.md)。
> 这里的字体**都还没有登记**，不能直接用于转曲。已登记的字体以 `assets/fonts/fonts.toml` 为准。

核对日期：2026-12-24。已找到的下载地址、许可原文链接和登记字段在同目录的 [font-candidates.toml](font-candidates.toml)。系统不读取这两个文件。

## 登记一款字体

1. 从清单中选定字体，打开来源页，核对字体版本、字重和许可。下载前先征得用户同意。
2. 核实官方提供的固定下载地址。标有 `reference_only = true` 的条目目前只供选型。全像素 8px 暂无固定直链，月星楷只有 7z 包，猫啃珠圆体和素材集市社会体只记录了第三方 npm 地址。找到可直接使用的官方字体文件或 ZIP 包并核实来源后，再办理登记。
3. 核对实际字体文件的 SHA-256。清单里的 `sha256` 为空时，先从核实过的来源取得文件并计算摘要。ZIP 包要取出 `archive_member` 指定的字体文件来计算。
4. 在 `assets/fonts/fonts.toml` 新起一个 `[[font]]` 条目，按实际情况填写候选记录中“登记字段”一段的内容，补上 `retrieved_on`（登记日期）。检查 ID 和文件路径是否重复，按 `license_file` 的相对路径把许可原文存到 `assets/fonts/` 下。
5. 运行 `./logo fonts fetch <id>` 下载校验，再用 `./logo outline --project <项目短名>` 试转实际用字。核对字形、拼音声调和最终字重。
6. 确认登记完成后，把这一款从清单和 `font-candidates.toml` 中移除，避免重复。

## 挑选时留意

- **放大看轮廓**：有些字体小字看着正常，放大后笔画有起伏或折角，例如霞鹜臻楷。做标志前先试转，放大检查。
- **AI 生成的字形**：“注意”和“说明”里标出了上游写明用 AI 生成或补字的字体。仿书法的几款不要当成名家字或原帖使用。
- **拼音**：“拼音声调”没有或不全时，拼音改用已登记的霞鹜拼音。
- **工具限制**：`./logo fonts fetch` 只能读取单个字体文件或 zip 包；`./logo outline` 遇到可变字体只能用默认字重。

## 推荐

最值得先看的四款，详情见下面的分类表。

- **寒蝉活宋体**：铅字毛边，适合刻印、活字主题的大字，小字会糊。
- **朱雀仿宋**：清瘦古雅，像民国活字。
- **马善政楷书**：毛笔楷书，厚重。
- **EB Garamond**：古典书卷，和文楷最协调。

## 中文字体（已看过字样，42 款）

除余繁新语是 MIT 许可，其余都是 OFL。除齐伋体外，核对用的 134 个字都不缺。

### 宋体、仿宋与刻本

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [寒蝉活宋体](https://github.com/Warren2060/ChillMovableType) | 1.000 | 铅字毛边，适合刻印、活字主题的大字，小字会糊。包内还有 Bold、ExBold 和窄体；同一仓库另有活楷体、活仿宋、活黑体 | 缺 āǎēěīǐōǒūǔǖǘǚǜ | — |
| [朱雀仿宋](https://github.com/TrionesType/zhuque) | 0.212 | 清瘦古雅，像民国活字 | 齐全 | 上游仍是技术预览版，设计过程用到 AI 工具 |
| [思源宋体 Bold](https://github.com/adobe-fonts/source-han-serif) | 2.003 | 端正大气，共七个字重 | 齐全 | — |
| [寒蝉锦书宋 Bold](https://github.com/Warren2060/ChillJinshuSong) | 2.0 | 圆角，比思源宋体柔和 | 齐全 | 压缩包内的中文路径没有标明编码，archive_member 里的乱码是工具读到的原样，照抄即可；zip 包有 235 MB |
| [香萃刻宋](https://github.com/Miiiller/Xiangcui-Kesong) | 1.501 | 字形扁，刀刻感强 | 齐全 | — |
| [齐伋体](https://github.com/LingDong-/qiji-font) | 0.0.4 | 取自明代刻本，简体会显示成繁体 | 没有 | 缺“允熄绘醒们做涵找亮” |
| [仙人掌明体](https://github.com/MoonlitOwen/CactusSerif) | 1.005 | 传统印刷宋体，香港字形 | 齐全 | — |

### 楷体与书法

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [霞鹜臻楷](https://github.com/lxgw/LxgwZhenKai) | 0.825 | 文楷的加粗衍生 | 齐全 | v0.700 起汉字全部由 AI 生成；上游说明轮廓质量有所下降，放大能看出起伏，不建议做标志；固定用 v0.825，之后的版本只发布 SlabGB |
| [马善政楷书](https://github.com/googlefonts/mashanzheng) | 2.003 | 毛笔楷书，厚重 | 没有 | — |
| [悠哉字体](https://github.com/lxgw/yozai-font) | 0.868 | 轻松手写，和文楷很像 | 齐全 | v0.860 起用 AI 补生僻字 |
| [猫啃硬笔楷书](https://github.com/maoken-fonts/MaokenYingBiKaiShuJ) | 0.20 | 笔画细，像钢笔字。发布页只到 0.10，0.20 在仓库里 | 齐全 | — |
| [志莽行书](https://github.com/m4rc1e/zhimangxing) | 2.001 | 行书，洒脱 | 没有 | — |
| [龙藏体](https://github.com/googlefonts/longcang) | 2.001 | 硬笔行楷 | 没有 | — |
| [玄冬楷书](https://github.com/Skr-ZERO/Xuandong-Kaishu) | 0.12 | 由马善政楷书扩充，字形几乎一样 | 没有 | 仓库没有许可文件，只在说明文件里写明 OFL，登记时要补许可原文 |
| [原侠正楷](https://github.com/tonyhuan/GuanKiapTsingKhai) | 1.20 | 端正楷体，传统字形。发布页有多种变体 | 齐全 | 仓库没有许可文件，只在说明文件里写明 OFL，登记时要补许可原文 |
| [月星楷](https://github.com/GuiWonder/MoonStarsKai) | 1.105 | 和文楷同源，偏传统字形 | 齐全 | 仅供选型。目前只有 7z 包，工具只支持 ZIP 包或单个字体文件 |
| [ToneOZ 拼音文楷](https://github.com/jeffreyxuan/toneoz-font-pinyin-wenkai) | 0.241128 | 自动带拼音。多音字默认读音可能不对（“来”显示 lài），要用上游的选音工具校正 | 齐全 | 上游标为预发布 |
| [小赖字体](https://github.com/lxgw/kose-font) | 3.126 | 随性手写 | 齐全 | — |
| [刘建毛草](https://github.com/googlefonts/liujianmaocao) | 1.003 | 毛笔草书 | 没有 | 上游已归档，不再更新 |

### 黑体与圆体

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [更纱黑体 Bold](https://github.com/be5invis/Sarasa-Gothic) | 1.0.44 | 汉字取自思源黑体，西文是 Inter。单独的简体包（45 MB）只有 7z 格式 | 齐全 | 可用的 zip 包约 440 MB |
| [975 圆体](https://github.com/lxgw/975Yuan) | 26.07.26 | 圆润的正文体，另有 400、700 字重 | 齐全 | — |
| [寒蝉圆体](https://github.com/Warren2060/ChillRound) | 1.805 | 圆润干净，和 975 圆体相近 | 缺 āǎēěīǐōǒūǔǖǘǚǜ | — |
| [霞鹜漫黑](https://github.com/lxgw/LxgwMarkerGothic) | 1.016 | 马克笔质感 | 齐全 | — |
| [得意黑](https://github.com/atelier-anchor/smiley-sans) | 2.0.1 | 窄斜体，标题感强 | 齐全 | — |
| [昭源环方](https://github.com/chiron-fonts/chiron-go-round-tc) | 1.012 | 圆角黑体，香港字形，共十个字重 | 齐全 | — |
| [朱古力黑体](https://github.com/MoonlitOwen/ChocolateSans) | 1.005 | 传统印刷黑体，香港字形 | 齐全 | — |
| [猫啃什锦黑](https://github.com/maoken-fonts/MaokenAssortedSans) | 1.70 | 粗壮醒目 | 齐全 | — |
| [余繁新语](https://github.com/chilingg/yufanxinyu) | 1.0 | 细线，带篆书意味 | 没有 | MIT 许可 |
| [快去写作业](https://github.com/Partyb0ssishere/cef-fonts-cjk) | 2.25 | 鼠标手绘的趣味字形 | 齐全 | — |
| [Maple Mono CN](https://github.com/subframe7536/maple-font) | 7.9 | 圆角等宽，适合代码场景。v8.0 还在测试，先记正式版 | 齐全 | zip 包有 134 MB |

### 标题与装饰

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [站酷小薇体](https://github.com/googlefonts/zcool-xiaowei) | 1.000 | 介于宋体和黑体之间，文艺 | 没有 | 上游已归档，不再更新 |
| [滑油字](https://github.com/NightFurySL2001/WD-XL-font) | 2.100 | 窄长复古，方厚醒目 | 齐全 | — |
| [站酷庆科黄油体](https://github.com/googlefonts/zcool-qingke-huangyou) | 1.000 | 和滑油字几乎一样，留一款即可 | 没有 | 上游已归档，不再更新 |
| [站酷快乐体](https://github.com/googlefonts/zcool-kuaile) | 2.001 | 活泼童趣 | 没有 | — |
| [铁蒺藜体](https://github.com/Buernia/Tiejili) | 1.100 | 棱角粗犷 | 齐全 | — |
| [标小智龙珠体](https://github.com/maoken-fonts/LongZhuTi) | 1.000 | 漫画标题感 | 齐全 | — |
| [猫啃珠圆体](https://www.maoken.com/freefonts/17948.html) | 1.000 | 龙珠体的圆润版 | 齐全 | 仅供选型。发布页没有固定直链，记录的第三方 npm 地址不能直接用于登记 |
| [猫啃网糖圆体](https://github.com/NightFurySL2001/TangYuan-font) | 0.12beta | 圆体。上游停在 2021 年的测试版 | 齐全 | — |
| [游趣体](https://github.com/Des-Magmeta/ChildFunSans) | 1.310 | 俏皮 | 齐全 | 上游标为预发布 |
| [素材集市社会体](http://www.sucaijishi.com/font-37-1646-1.html) | 3.20 | 粗重，带磨损质感，由思源黑体改造 | 没有 | 仅供选型。发布页没有固定直链，记录的第三方 npm 地址不能直接用于登记 |
| [目哉像素体](https://github.com/DWNfonts/MuzaiPixel) | 2.0.20260705 | 像素风 | 齐全 | — |
| [全像素 8px](https://diaowinner.itch.io/galmuri-extended) | 1.920 | 像素风，8 像素 | 齐全 | 仅供选型。itch.io 提供手动下载的 QuanPixel.zip，暂无可供工具使用的固定直链 |

## 西文字体（已看过字样，28 款）

都是 OFL 许可。

### 西文衬线

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [EB Garamond](https://github.com/octaviopardo/EBGaramond12) | 1.002 | 古典书卷，和文楷最协调 | 齐全 | — |
| [Cormorant Garamond](https://github.com/CatharsisFonts/Cormorant) | 4.005 | 纤细优雅，和文楷并排会显得细 | 齐全 | — |
| [Fraunces](https://github.com/undercasetype/Fraunces) | 1.003 | 柔软复古，和文楷并排偏重 | 缺 ǎǐǒǔǖǘǜ | — |
| [Playfair Display](https://github.com/aaronbell/Playfair-Display) | 1.203 | 粗细反差大，和文楷并排偏重 | 缺 ǐǒǖǘǚǜ | — |
| [Instrument Serif](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/instrumentserif) | 1.000 | 窄长现代，和文楷并排会显得细 | 缺 ǐǒǔǖǘǚǜ | — |
| [Source Serif 4](https://github.com/adobe-fonts/source-serif) | 4.005 | 思源宋体的西文搭档 | 齐全 | 固定字重没有 Medium |
| [Literata](https://github.com/googlefonts/literata) | 3.103 | 电子书正文 | 齐全 | 上游已归档，不再更新 |
| [Alegreya](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/alegreya) | 2.009 | 有书写笔意 | 齐全 | 上游只有可变字体，登记工具只取默认字重 Regular |
| [Gentium Book Plus](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/gentiumbookplus) | 6.101 | 学术排版，注音符号全 | 齐全 | — |
| [Noto Serif](https://github.com/notofonts/notofonts.github.io) | 2.015 | 中性正文 | 齐全 | — |

### 西文无衬线与等宽

| 字体 | 版本 | 特点 | 拼音声调 | 注意 |
|---|---|---|---|---|
| [Space Grotesk](https://github.com/floriankarsten/space-grotesk) | 2.000 | 科技个性，和文楷也协调 | 齐全 | — |
| [Geist](https://github.com/vercel/geist-font) | 1.800 | 极简工具感，和文楷也协调 | 缺 ǐǒǔǖǘǚǜ | — |
| [Outfit](https://github.com/Outfitio/Outfit-Fonts) | 1.100 | 几何 | 缺 ǐǒǔǖǘǚǜ | 上游已归档，不再更新 |
| [Plus Jakarta Sans](https://github.com/tokotype/PlusJakartaSans) | 2.071 | 亲和现代 | 缺 ǎǐǒǔǖǘǚǜ | — |
| [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) | 1.001 | 有手作味 | 缺 ǐǒǔǖǘǚǜ | — |
| [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) | 2.305 | 等宽，适合代码场景 | 齐全 | — |
| [更纱等宽 SemiBold](https://github.com/be5invis/Sarasa-Gothic) | 1.0.44 | 两个字母正好等于一个汉字宽。单独的简体包（47 MB）只有 7z 格式 | 齐全 | 可用的 zip 包约 460 MB |
| [Montserrat](https://github.com/JulietaUla/Montserrat) | 9.000 | 几何，宽阔 | 齐全 | — |
| [Urbanist](https://github.com/coreyhu/Urbanist) | 1.330 | 几何，轻盈 | 齐全 | — |
| [Onest](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/onest) | 2.001 | 亲和现代 | 齐全 | 上游只有可变字体，登记工具只取默认字重 Regular |
| [IBM Plex Sans](https://github.com/IBM/plex) | 3.006 | 工程感 | 齐全 | — |
| [Source Sans 3](https://github.com/adobe-fonts/source-sans) | 3.052 | 思源黑体的西文搭档 | 齐全 | — |
| [Noto Sans](https://github.com/notofonts/notofonts.github.io) | 2.015 | 中性正文 | 齐全 | — |
| [Andika](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/andika) | 6.101 | 识字教学，字形易辨 | 齐全 | — |
| [IBM Plex Mono](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/ibmplexmono) | 2.3 | 等宽 | 齐全 | — |
| [Source Code Pro](https://github.com/adobe-fonts/source-code-pro) | 2.042 | 等宽 | 齐全 | — |
| [Space Mono](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl/spacemono) | 1.003 | 等宽，复古科技 | 齐全 | — |
| [Noto Sans Mono](https://github.com/notofonts/notofonts.github.io) | 2.015 | 等宽 | 齐全 | — |

## 其他开源字体（还没看字样，74 款）

许可都核对过，除权衡度量体是 MIT，其余都是 OFL。标“未核对”的 15 款，字体在压缩包里，缺字和拼音都没有核对；其余字体均包含本次核对的 134 个汉字。

### 宋体、仿宋与刻本

| 字体 | 版本 | 说明 | 拼音声调 |
|---|---|---|---|
| [猫啃网风雅宋](https://github.com/maoken-fonts/fengyasong) | 1.30 | 由思源宋体和狮尾四季春改造 | 齐全 |
| [源流明体](https://github.com/ButTaiwan/genryu-font) | 2.100 | 由思源宋体改造的旧字形宋体 | 齐全 |
| [初夏明朝体](https://github.com/GuiWonder/EarlySummerSerif) | 1.008 | 由思源宋体改造 | 未核对 |
| [寒蝉端黑宋](https://github.com/Warren2060/ChillDuanHeiSong) | 1.200 | 思源宋体横画加粗，横竖粗细更接近 | 未核对 |
| [香萃潮汐宋](https://github.com/Miiiller/Xiangcui-Chaoxisong) | 1.000 | — | 齐全 |
| [香萃等粗宋](https://github.com/Miiiller/Xiangcui-Dengcusong) | 1.0 | — | 齐全 |
| [香萃积雪宋](https://github.com/Miiiller/Xiangcui-Jixuesong) | 1.000 | — | 缺 āǎēěīǐōǒūǔǖǘǚǜ |
| [余繁丹青宋](https://github.com/chilingg/YufanDanQingSong) | 1.0 | 程序生成的中文字体 | 没有 |
| [奶盖乌龙宋](https://github.com/InkPantherType/CheeseFoamOolongSong) | 0.103 | 融合圆体笔形的宋体 | 齐全 |
| [梦源宋体 / 梦源黑体](https://github.com/Pal3love/dream-han-cjk) | 3.03 | 思源宋体、思源黑体的多字重版本 | 未核对 |
| [文津宋体](https://github.com/takushun-wu/WenJinMincho) | 2.101 | 大字符集宋体，按大陆字形 | 齐全 |
| [SuperHan](https://github.com/takushun-wu/SuperHan) | 0.918 | 大字符集宋体，上游建议改用文津宋体；上游已归档，不再更新 | 没有 |
| [剔骨仿宋](https://github.com/LingDong-/tk-fangsong-font) | 0.0.1 | 实验性质的仿宋 | 没有 |

### 楷体与书法

| 字体 | 版本 | 说明 | 拼音声调 |
|---|---|---|---|
| [演示夏行楷（演示字体系列）](https://github.com/maoken-fonts/slidefont) | 1.000 | 同一仓库还有春风楷、佛系体、秋鸿楷、悠然小楷 | 没有 |
| [寒蝉正楷体](https://github.com/Warren2060/Chillkai) | 2.000 | 优化中西文混排的楷体 | 未核对 |
| [糯楷](https://github.com/Euphrosina/nuokai) | 0.4 | 由霞鹜文楷改造的手写楷体 | 没有 |
| [寒蝉手拙体](https://github.com/Warren2060/ChillZhuoKai) | 1.300 | 由“佑字·肃”扩充简体；补的简体字由 AI 生成 | 没有 |
| [寒蝉书体](https://github.com/Warren2060/ChillCalligraphy) | 3.52 | 书法字体扩充，含龙藏、春秋 | 没有 |
| [馆阁楷](https://github.com/wainshine/guangeti) | 1.7.3 | 以明代写本为字形来源；字体为 OFL，代码为 MIT；约九成汉字由 AI 生成，另有只收写本原字的版本（2261 字） | 未核对 |
| [漓雨手书](https://github.com/InkPantherType/LiyuShoushu) | 0.107 | 由 Yuji Syuku 改造；部分汉字由 AI 生成；许可只在说明文件里写明 | 齐全 |
| [玄宗体](https://github.com/kaonashi-tyc/Zi-XuanZongTi) | 0.1 | 取自唐玄宗《鹡鸰颂》；由 AI 生成 | 齐全 |
| [缝合楷](https://github.com/lxgw/FusionKai) | 24.134 | 合并文楷 GB、芫荽和 Klee One；上游已归档，不再更新 | 齐全 |
| [秋水书体](https://github.com/NoHeartPen/QiushuiShotai) | 1.511 | 由 Klee One 衍生 | 齐全 |
| [清松手写体](https://github.com/jasonhandwriting/JasonHandwriting) | 1.48 | 共九款不同手写风格；许可只在说明文件里写明 | 齐全 |
| [何某手写体](https://github.com/max32002/nanifont) | 1.046 | 由日本字体扩充 | 齐全 |
| [内海字体](https://github.com/max32002/naikaifont) | 1.67 | 由濑户字体扩充 | 齐全 |
| [萌神拼音](https://github.com/21d4e/Mengshen-pinyin-font) | 3.1.0 | 自动带拼音 | 齐全 |
| [晓声通秋茄](https://github.com/jeffreyxuan/toneoz-font-tsuipita) | 0.251009 | 可带拼音或注音 | 齐全 |
| [落文](https://github.com/tw93/Luo) | 0.4.12 | 还在造字，未完成 | 没有 |

### 黑体与圆体

| 字体 | 版本 | 说明 | 拼音声调 |
|---|---|---|---|
| [抖音美好体](https://github.com/bytedance/fonts) | 1.01 | 只有粗体一个字重 | 齐全 |
| [械黑 GB](https://github.com/maoken-fonts/frex-sans) | 1.100 | 由 IBM Plex Sans SC 改造，八个字重 | 齐全 |
| [源石黑体](https://github.com/ButTaiwan/genseki-font) | 2.100 | 由思源黑体改造的旧字形黑体 | 齐全 |
| [未来荧黑](https://github.com/welai/glow-sans) | 0.93 | 由思源黑体改造，多种宽度；字体为 OFL，代码为 MIT；上游已归档，不再更新 | 未核对 |
| [空源黑体](https://github.com/Miiiller/Kongyuan-Sans) | — | — | 未核对 |
| [香萃零度黑](https://github.com/Miiiller/Xiangcui-ZeroHei) | 1.000 | — | 缺 āǎēěīǐōǒūǔǖǘǚǜ |
| [寒蝉德黑体](https://github.com/Warren2060/ChillDIN-ChillDINGothic) | 1.300 | DIN 风格 | 齐全 |
| [寒蝉高黑体](https://github.com/Warren2060/ChillGSans) | 1.102 | 窄黑，带手写感 | 齐全 |
| [寒蝉宽黑体](https://github.com/Warren2060/ChillKSans) | 2.002 | 由未来荧黑改造，带隶意 | 缺 ǐǒǖǘǚǜ |
| [寒蝉云墨黑](https://github.com/Warren2060/ChillYunmoGothic) | 2.000 | 思源黑体加圆角 | 齐全 |
| [秋空黑体](https://github.com/ChiuMing-Neko/ChiuKongGothic) | 1.300 | 由思源黑体改造 | 未核对 |
| [源音黑体](https://github.com/MoneMizuno/Genne-Gothic) | 1.004 | 思源黑体旧字形版，2018 年后未更新 | 齐全 |
| [KaloSans](https://github.com/Kalooos0/KaloSans) | 2.1.0 | — | 未核对 |
| [荆南麦圆体](https://github.com/maoken-fonts/KNMaiyuan) | 1.20 | 荆南字坊的手写字 | 齐全 |
| [荆南缘默体](https://github.com/maoken-fonts/KNYuanmo) | 0.74 | — | 齐全 |
| [阅圆](https://github.com/hiforrest/yueyuan) | 1.0 | — | 齐全 |
| [狮尾半月字体](https://github.com/max32002/swei-halfmoon) | 2.101 | 由思源黑体改造 | 齐全 |
| [马路口圆体](https://github.com/max32002/maruko-gothic) | 1.002 | 由 Zen Maru Gothic 扩充 | 齐全 |
| [苦累蛙圆体](https://github.com/max32002/kurewa-gothic) | 1.100 | 由 Zen Kurenaido 扩充 | 齐全 |
| [伴旅圆体](https://github.com/tomben479/delivlog-rounded) | 1.1.0-rc.1 | 繁体圆体，测试版 | 齐全 |
| [纳米扁界黑](https://github.com/Hansha2011/NanoPyongHanHei) | 1.0 | 许可只在说明文件里写明 | 缺 ǎǐǒǔǖǘǚǜ |

### 标题与装饰

| 字体 | 版本 | 说明 | 拼音声调 |
|---|---|---|---|
| [荆南波波黑](https://github.com/maoken-fonts/KNBobohei) | 1.710 | 荆南字坊的手写字 | 齐全 |
| [无界黑](https://github.com/maoken-fonts/unbounded-sans) | 1.100 | — | 齐全 |
| [香萃自在舒畅黑](https://github.com/Miiiller/Xiangcui-Wave-Sans) | 0.920 | — | 齐全 |
| [香萃打字机体](https://github.com/Miiiller/Xiangcui-Dazijiti) | — | — | 未核对 |
| [寒蝉有机体 / 无机体](https://github.com/Warren2060/ChillTanHei) | 1.00 | 美术风格的字体探索，尝鲜版 | 未核对 |
| [寒蝉团圆体](https://github.com/Warren2060/ChillReunion) | 2.700 | 由得意黑改造 | 未核对 |
| [余繁细柳体](https://github.com/chilingg/yufanxiliu) | 1.0 | 程序生成的中文字体 | 没有 |
| [余繁真素体](https://github.com/chilingg/yufanzhensu) | 1.0 | 程序生成的中文字体 | 没有 |
| [权衡度量体](https://github.com/kaonashi-tyc/Zi-QuanHengDuLiang) | 0.1 | 取自清代写本《权衡度量实验考》；除 338 个原字外由 AI 生成 | 没有 |
| [嗷呜碎瘾黑](https://github.com/howlingFounts/ShatteredDisplay) | 1.0.0 | 破碎风格黑体 | 齐全 |
| [逐浪萌芽字](https://github.com/z01font/ZoomlaMengyas) | 1.00 | — | 齐全 |
| [谐灵附体](https://github.com/justfont/AllPunType) | 1.0 | 把同音字换成生肖的趣味字体 | 齐全 |

### 像素与点阵

| 字体 | 版本 | 说明 | 拼音声调 |
|---|---|---|---|
| [缝合像素](https://github.com/TakWolf/fusion-pixel-font) | 2026.11.10 | 8、10、12 像素；字体为 OFL，代码为 MIT | 未核对 |
| [方舟像素](https://github.com/TakWolf/ark-pixel-font) | 2026.11.10 | 10、12、16 像素；字体为 OFL，代码为 MIT | 未核对 |
| [寒蝉点阵体](https://github.com/Warren2060/ChillBitmap) | 2.502 | 7、16 像素 | 未核对 |
| [精品点阵体](https://github.com/scott0107000/BoutiqueBitmap9x9) | 1.900 | 9 像素 | 齐全 |
| [俐方体 11 号](https://github.com/ACh-K/Cubic-11) | 1.451 | 11 像素，繁体 | 缺 āǎēěīǐūǔǖǘǚǜ |
| [美绩点阵体](https://github.com/ItMarki/MisekiBitmap) | 1.15.2 | 8 像素 | 齐全 |
| [人偶仿宋](https://github.com/yzdnn/RenOuFangSong-16) | 1.1.2 | 16 像素 | 齐全 |
| [长坂点宋](https://github.com/yzdnn/ChangBanDianSong-16) | 1.3.2 | 16 像素 | 齐全 |
| [八丁饰尾体](https://github.com/yzdnn/BaDingShiWeiTi-16) | 1.1.1 | 16 像素 | 齐全 |
| [秋叶圆体](https://github.com/yzdnn/QiuYeYuanTi-16) | 1.0.1 | 16 像素 | 齐全 |
| [正格点黑](https://github.com/yzdnn/ZhengGeDianHei-16) | 1.1.0 | 16 像素 | 齐全 |
| [袖珍像素体](https://github.com/yzdnn/XiuZhenXiangSuTi) | 1.0.0 | 由 k6x8 衍生 | 齐全 |

## 许可待确认（10 款）

确认清楚之前不要用。

| 字体 | 情况 |
|---|---|
| [喜脉喜欢体](https://www.maoken.com/freefonts/22002.html) | 说法不一致：字体信息写 OFL，猫啃网发布页写可免费商用但不允许修改。使用前先向作者（字制区）确认 |
| [宣和瘦金](https://github.com/gradetwo/shoujin) | 汉字用文鼎公众授权，西文用 Bitstream Vera 条款，代码 MIT |
| [九成宫欧楷](https://github.com/gradetwo/jiuchenggong) | 主协议 OFL，基础汉字轮廓来自文鼎公众授权 |
| [灵飞清楷](https://github.com/gradetwo/lingfei) | 汉字用文鼎公众授权，西文用 Bitstream Vera 条款 |
| [苏轼行书](https://github.com/gradetwo/sushi) | 汉字用文鼎公众授权，西文用 Bitstream Vera 条款 |
| [莲生灵光体](https://github.com/kim-wing/liansheng-lingguangti) | 文鼎公众授权 |
| [爪迹等宽](https://github.com/Carlown/Clawd-Mono) | 文鼎公众授权 |
| [飞花宋体](https://github.com/Skr-ZERO/FlyFlowerSong) | 只写明沿用字形维基（GlyphWiki）的条款，可自由使用，但不是标准开源许可 |
| [中文像素字体](https://github.com/wixette/dotted-chinese-fonts) | GPL-2.0，条款面向软件，用在标志上的影响没有核实 |
| [逐浪粗宋](https://github.com/z01font/ZoomlaCusong) | 仓库里没有任何许可说明 |

## 查过但没有收

- **字太少或只有标点**：[花馆宋体](https://github.com/buwuzhengyedexiaoji/huaguansongti)、[计划楷](https://github.com/Des-Magmeta/PlanKai)、[煮豆黑体](https://github.com/Buernia/Zhudou-Sans)。
- **缺简体字**：[莫大毛笔字体](https://github.com/max32002/bakudaifont)、[正风毛笔字体](https://github.com/max32002/masafont)、[辰宇落雁体](https://github.com/Chenyu-otf/chenyuluoyan_thin)、[Charlie 手写体](https://github.com/charlie-moomoo/CharlieHandwriting)、[简语生活体](https://github.com/justfont/AbbrFesFont)、[芫荽](https://github.com/ButTaiwan/iansui)、[粉圆](https://github.com/justfont/Huninn)、[宇文天穹](https://github.com/MoonlitOwen/ThenKhung)、随峰体、装甲明朝体、The Write Right Font。
- **香港繁体字型，没有核对简体**：[芫茜雅楷](https://github.com/ItMarki/jyunsaikaai)。
- **IPA 开源字体许可，条件和 OFL 不同**：[霞鹜新晰黑](https://github.com/lxgw/LxgwNeoXiHei)、[霞鹜新致宋](https://github.com/lxgw/LxgwNeoZhiSong)、[霞鹜铭心宋](https://github.com/lxgw/LxgwHeartSerif)、[霞鹜致宋](https://github.com/lxgw/LxgwZhiSong)、[霞鹜尚智黑](https://github.com/lxgw/LxgwXiHei)、[华英明朝](https://github.com/GuiWonder/HuayingMincho)、[一点明体](https://github.com/ichitenfont/I.Ming)。
- **与已登记字体相近、共用汉字字形或属于其他地区版本**：[昭源黑体](https://github.com/chiron-fonts/chiron-hei-hk)、[LXGW Bright](https://github.com/lxgw/LxgwBright)、[霞鹜文楷 TC](https://github.com/lxgw/LxgwWenkaiTC)。
- **没有查到开源许可**：优设标题黑、汇文明朝体、江西拙楷、京华老宋体。
- **西文拼音声调不全**：Newsreader、Crimson Pro、Spectral、Libre Caslon Text、Bodoni Moda、DM Serif Display、Young Serif、IBM Plex Serif、Manrope、DM Sans、Work Sans、Sora、Red Hat Display、Raleway、Jost、Fira Code、Gloock、Figtree、Instrument Sans、Schibsted Grotesk、Geist Mono、Martian Mono、Lora、Mulish、Public Sans、Lexend、Hanken Grotesk。这是按谷歌网页版测的，上游版可能更全，JetBrains Mono 就是这样。

## 核对方法和局限

- **许可**：逐款读了仓库里的许可文件、说明文件或发布页。公开字体清单上的标注可能有误，以官方仓库为准。
- **缺字**：中文字体用 `check_text` 中的 134 个汉字核对。西文字体不据此判断汉字覆盖情况。拼音另用 24 个带声调的字母核对。压缩包里的候选有的用同名单文件核对，有的用网页版，逐款见 `checked_from`。登记后用实际字体文件再核一次。
- **AI 生成**：只看了上游的说明文件，没有写明的不代表一定没用。
- **没有查的**：日文字体，以及谷歌字体库里其余的西文。
- **会过时**：版本和链接以核对日期为准。下载链接都固定到具体版本，上游删除文件时会失效。
