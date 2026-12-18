# D3 交付包

## 0. 口径与术语表（强制前置）

本文件遵循"先口径、后结论"。以下术语在本包内含义固定，后文不再重复解释。

| 术语 | 定义 | 备注 |
| --- | --- | --- |
| **D3** | 课程作业的第三项交付物集合，本次为：论文 PDF + 代码仓库 + 网页链接 | 用户原话："D3：交付论文 PDF + GitHub 代码仓库 + 网页链接" |
| **论文 PDF** | 由排版版 docx 导出的只读版式文件 | 生成方式与参数见第 5 节 |
| **本地 git 仓库** | 已 `git init`/`add`/`commit`、可直接 `push` 的仓库目录 | 不等于已存在于 GitHub 远程 |
| **GitHub 代码仓库** | 严格意义上指托管在 github.com 的远程仓库 | 本次**未**创建，原因见第 4 节；当前以本地 git 仓库 + zip 替代 |
| **sharecode** | 网页链接的访问凭证查询参数（`?sharecode=...`） | 不是营销跟踪码，是能否打开页面的凭证，详见第 3 节 |
| **裸链** | 不带 sharecode 参数的 URL | 实测返回 HTTP 403，打不开 |
| **P / M / C / D / V、SH / CAP** | 评价函数与网络指标的自定义符号 | 定义不在本文件重复，见第 2 节指引 |

**术语指引（不重复定义）**：评价函数与网络环节的自造符号（P/M/C/D/V、SH 结构洞分、CAP 供给能力等）已在代码仓库 README 的 **"0. 口径与术语表（强制前置）"** 章节就地定义，位置：`02_代码仓库/大豆贸易网络论文_可复现仓库/README.md`。本交付包不复制、不改写该术语表，以免出现两套口径。

## 1. 一句话说明

这是课程 **D3 交付包**：论文 PDF、代码仓库（本地 git 仓库 + zip）、网页链接（含二维码），三类分别归入 `01_论文`、`02_代码仓库`、`03_网页链接` 三个子目录。

## 2. 交付物清单表

| 类别 | 内容 | 包内路径 | 状态 |
| --- | --- | --- | --- |
| 论文 | 论文 PDF | `01_论文/地缘政治冲击与全球大豆贸易网络的结构重构.pdf` | 已生成（19 页，739 KB），生成方式见第 5 节 |
| 论文 | 论文 docx 原件（排版版） | `01_论文/地缘政治冲击与全球大豆贸易网络的结构重构.docx` | 已放入（53 KB，原件副本） |
| 代码 | 可复现仓库（本地 git 仓库） | `02_代码仓库/大豆贸易网络论文_可复现仓库/` | 已放入并 `git init/add/commit`，32 文件，工作树干净 |
| 代码 | 可复现仓库 zip 备份 | `02_代码仓库/大豆贸易网络论文_可复现仓库.zip` | 已放入（约 1.0 MB） |
| 网页 | 网页链接清单（3 个 URL + sharecode 说明） | `03_网页链接/网页链接清单.md` | 已放入 |
| 网页 | 三个页面对应二维码 PNG | `03_网页链接/qr_导航首页.png`、`qr_数据看板.png`、`qr_语义网络.png` | 已放入 |

事实与判断分离：以上"已放入""已生成"为文件存在性事实；页数、大小为实测值，不含"应当如此"的判断。

## 3. 网页链接

三个页面均已实测可访问（HTTP 200），**必须带 sharecode 参数**：

| 页面 | URL | 二维码 |
| --- | --- | --- |
| 导航首页 | `https://soybean-network-sna.app.workbuddy.host/?sharecode=46SS7KWIP2` | `qr_导航首页.png` |
| 数据看板 | `https://soybean-network-sna.app.workbuddy.host/soybean_network_dashboard.html?sharecode=46SS7KWIP2` | `qr_数据看板.png` |
| 语义网络 | `https://soybean-network-sna.app.workbuddy.host/soybean_semantic_network.html?sharecode=46SS7KWIP2` | `qr_语义网络.png` |

**sharecode 是什么**：`sharecode=46SS7KWIP2` 是访问凭证查询参数——服务端据此判断访客是否有权查看页面。它不是可选的跟踪参数：**去掉它即为裸链，实测返回 HTTP 403**。转发链接或扫码时必须保留完整参数。三个页面共用同一个 sharecode。

## 4. GitHub 状态（如实）

- **事实**：本机无 `gh` CLI、无 GitHub 授权证据；交付包内是**本地 git 仓库**，已就绪，尚未推送任何远程。
- **事实**：初始提交 hash `056101d772800eb879899a82b3be1f6357d14fb8`，分支 `main`，32 个已跟踪文件，`git status` 干净。
- **判断**：因此当前不能声称"已交付 GitHub 代码仓库链接"，本包以"本地 git 仓库 + zip"如实替代。

推送方法（需用户先在 GitHub 网页端新建一个空仓库，再把 `<URL>` 换成该仓库地址）：

```bash
cd "D3_交付包/02_代码仓库/大豆贸易网络论文_可复现仓库"
git remote add origin <URL>
git push -u origin main
```

若用户授权 `gh` CLI，可由助手代为建仓并推送；在此之前不编造任何 GitHub 链接。

## 5. PDF 生成方式与页数（如实）

- **产物**：`01_论文/地缘政治冲击与全球大豆贸易网络的结构重构.pdf`，已生成。
- **生成方式**：Word 与 Pages 的 AppleScript 导出均被 macOS TCC 自动化权限拦截（`-10004`），改用纯命令行链路完成：pandoc 转 HTML → 注入中文论文打印样式 → Google Chrome 无头模式 `--print-to-pdf` 输出。全程不依赖 GUI 自动化。
- **页数**：19 页。`mdls` 的 `kMDItemNumberOfPages` 与 PDF 结构解析（`/Type /Page` 计数）双验证一致。
- **大小**：739 KB（757176 bytes）。
- **格式与中文**：`file` 识别为 PDF document version 1.4；CJK 字体已嵌入，中文可正常显示。
