---
layout: default
title: "Horizon Summary: 2026-12-23 (ZH)"
date: 2026-12-23
lang: zh
---

{% raw %}
> 从 44 条内容中筛选出 13 条重要资讯。

---

**科技新闻**
1. [SpaceX 星舰第 16 次试飞完成两级塔架捕获](#item-tech-news-1) ⭐️ 9.0/10
2. [SGLang v1.0.1 发布：需 PyTorch 2.15 并拆分 Docker 仓库](#item-tech-news-2) ⭐️ 8.0/10
3. [Mistral 推出 Discovery 科研计划与新 nano 模型](#item-tech-news-3) ⭐️ 8.0/10
4. [Aurora Silicon 发布 M1–M6 Mac 的 Linux 公测版](#item-tech-news-4) ⭐️ 8.0/10
5. [Samba 修复 CVSS 9.8 漏洞：匿名攻击者可读取内存并窃取密码哈希](#item-tech-news-5) ⭐️ 8.0/10
6. [OpenWrt 25.12.7 修复 uhttpd 未登录 root 执行漏洞](#item-tech-news-6) ⭐️ 8.0/10
7. [月之暗面发布首个 Flash 模型 Kimi K3.2 Flash：100 万 token 上下文、输入 2 元/百万 token](#item-tech-news-7) ⭐️ 7.0/10
8. [Git 2.98 发布：改进大仓库推送，跳号为 Git 3.0 铺路](#item-tech-news-8) ⭐️ 7.0/10
9. [IETF 个人草案提议弃用 TLS 1.2](#item-tech-news-9) ⭐️ 7.0/10
10. [MiniMax 与四家国产 EDA 合作，M4 完成百万门级设计](#item-tech-news-10) ⭐️ 7.0/10
11. [堪萨斯州失业保险系统遭 AI 攻击后宣布紧急状态](#item-tech-news-11) ⭐️ 7.0/10
12. [SemiAnalysis：内蒙古数据中心承诺容量 34GW，已交付约 4GW](#item-tech-news-12) ⭐️ 7.0/10

**科技博客**
1. [模型权重合并：SLERP、TIES、DARE 与层拼接](#item-tech-blog-1) ⭐️ 6.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [SpaceX 星舰第 16 次试飞完成两级塔架捕获](https://www.space.com/news/live/spacex-starship-flight-16-live-updates-december-22-2026-starship-launch-double-landing-attempt) ⭐️ 9.0/10

SpaceX 的星舰第 16 次飞行测试（Flight 16）在得克萨斯州 Starbase 完成发射塔捕获，直播页面将任务标为“双着陆尝试”，即同时回收超重型助推器和星舰飞船上面级。Hacker News 评论将这一结果描述为轨道运载工具的完整回收，并围绕其成本与复用前景展开讨论。

hackernews · iamronaldo · 12月22日 19:46 · [社区讨论](https://news.ycombinator.com/item?id=51012156)

**「背景」** 10 月 22 日的 Horizon 日报曾报道，马斯克在财报电话会上表示 SpaceX 计划下月首次同时回收星舰与超重型助推器，并提醒首次尝试不保证成功；报道称若成功，这将是轨道运载工具首次被完整回收，但当时仍只是计划。该报道还提到，此前一次飞行因一台发动机提前关机而缩短，助推器和飞船均未回收。

**「影响」** 回收成功后，SpaceX 的下一步检验点从“能否捕获”转向对返回助推器和飞船的检查、翻新与再次飞行；只有两级周转周期和可靠性满足高频发射要求，完整回收才可能降低每次任务中的硬件消耗。

**「社区讨论」** 评论者 Diederich 按整箭约 100 万美元的甲烷和液氧、约 6 万公斤入轨载荷估算，仅燃料成本约为 17 美元/公斤；他强调这只是燃料项，能否达到类似航空业的复用和可靠性、以及摊薄地面设备等其余成本，才是决定入轨价格的关键。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.theverge.com/science/1014913/spacex-will-try-catching-starship-and-its-booster-for-first-time-musk-says">2026-10-22 — SpaceX 下月首次尝试同时回收星舰与助推器</a></li>

</ul>
</details>

**标签**: `#SpaceX Starship`, `#reusable rockets`, `#aerospace engineering`, `#hardware systems`, `#spaceflight`

---

<a id="item-tech-news-2"></a>
### [SGLang v1.0.1 发布：需 PyTorch 2.15 并拆分 Docker 仓库](https://github.com/sgl-project/sglang/releases/tag/v1.0.1) ⭐️ 8.0/10

面向 LLM 与多模态推理部署的 SGLang 发布 v1.0.1，包含 2256 个 PR、485 位贡献者，并新增对 Qwen4-35B-A3B、Mistral-Large-4、Nemotron 3.5、Vidu S3、Motubrain 2.0 等多类模型的支持。运行时新增无需重训练的 \`--training-free-loop\`，以及可在稠密模型上直接以 NVFP4 提供 BF16 或 FP8 检查点的 \`--quantization nvfp4\_online\`；发布说明称后者让 Qwen3.6-27B 在单张 B300 上解码快 1.8 倍、显存从 51 GB 降至 19 GB。1.0.1 要求 CUDA 13.4 对应的 PyTorch 2.15，安装时需添加 PyTorch cu134 额外索引。Docker Hub 布局也已调整：各平台使用独立仓库，nightly 构建不再与正式版本混放。

github · Fridge003 · 12月22日 05:08

**「背景」** Horizon 12 月 5 日日报曾报道，SGLang v1.0.0 是其首个 1.x 正式版本，包含 1835 个 PR 和 418 位贡献者，并以 sgl-router 0.1.0 取代旧网关、引入实验性 Rust 前端服务器。此次 v1.0.1 是该系列的后续版本，PR 数和贡献者数分别增至 2256 和 485，同时要求 CUDA 13.4 对应的 PyTorch 2.15。

**「影响」** 升级影响集中在部署流程：通过 pip 安装的用户必须改用 PyTorch 2.15 并显式加入 cu134 索引，拉取镜像的脚本也需同步仓库名，例如 AMD 镜像已迁至 \`lmsysorg/sglang-rocm\`，nightly 镜像则单独位于 \`lmsysorg/sglang-nightly\` 和 \`lmsysorg/sglang-rocm-nightly\`。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/sgl-project/sglang/releases/tag/v1.0.0">2026-12-05 — SGLang v1.0.0 发布：引入 Rust 服务前端并整合路由</a></li>

</ul>
</details>

**标签**: `#SGLang`, `#LLM inference`, `#Open source`, `#Model support`, `#Release`

---

<a id="item-tech-news-3"></a>
### [Mistral 推出 Discovery 科研计划与新 nano 模型](https://mistral.ai/news/mistral-discovery/) ⭐️ 8.0/10

Mistral 公布 Discovery 科研计划，面向科学家，将新 nano 模型的发布与 CNRS、INRIA、高校、CERN、ASML、三星等机构的合作放在同一计划中，并称要让这些机构最难的问题反哺 Mistral 的研究。该公告为厂商自述，目前可见材料以伙伴名单和计划愿景为主，缺少新模型的参数、许可、价格、交付时间及独立评测。可以确认的是新 nano 模型被宣布推出并与该计划绑定；各机构合作是否已进入实际模型开发或部署，尚待披露。

hackernews · notfried · 12月22日 15:58 · [社区讨论](https://news.ycombinator.com/item?id=51008586)

**「背景」** Horizon 的 12 月 18 日日报曾报道 Mistral 推出 Mistral 5 Nano 与 Flash，重点在效率、基准表现与本地部署，但因官方正文缺失，具体参数、许可、价格和官方基准当时均未获一手确认。此次 Discovery 公告把 nano 模型与科研合作放在一起，列出 CNRS、INRIA、高校、CERN、ASML 和三星等伙伴。外部报道补充称，Mistral 与 CERN 签署的是构建专用物理模型的意向声明，目标是用数十亿个模拟 LHC 碰撞事件训练模型，并计划公开方法、数据集和思考轨迹。

**「影响」** 对科研机构而言，评估是否参与时应先确认模型访问、知识产权和成果公开条款；OpenAI 的 Voyager 计划以向入选企业和实验室提供前沿模型访问为核心，而 Discovery 尚未公开这些条件。

**「社区讨论」** 有评论者称正把新 nano 模型作为 Qwen 3.8 Flash Next 的替代方案进行测试，并把 Mistral 视为既非美国也非中国阵营的“第三选项”；也有人对其小模型的能力表示惊讶，并期待更大的 Mistral 5 模型。另有评论认为 Discovery 与 OpenAI 的 Voyager 计划相似，主要差异在公众信任，实际成效仍待观察。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://mistral.ai/news/mistral-5/">2026-12-18 — Mistral 推出 Mistral 5 Nano 与 Flash</a></li>
<li>Mistral Discovery: Open Science Research Team | Mistral</li>
<li>Mistral Discovery Launches as Open AI Science Research Team</li>
<li><a href="https://openai.com/index/voyager/">Introducing OpenAI Voyager | OpenAI</a></li>
<li><a href="https://www.testingcatalog.com/openai-launches-voyager-program-with-new-gpt-ada-model/">OpenAI launches Voyager program with new GPT-Ada model</a></li>

</ul>
</details>

**标签**: `#AI for science`, `#Mistral`, `#small language models`, `#research partnerships`, `#AI industry`

---

<a id="item-tech-news-4"></a>
### [Aurora Silicon 发布 M1–M6 Mac 的 Linux 公测版](https://aurorasilicon.org/) ⭐️ 8.0/10

Aurora Silicon 发布公开测试版，为 Apple Silicon M1 至 M6 Mac 提供 Linux 支持，面向希望在 Mac 硬件上运行 Linux 的开发者和用户。该版本仍处于 beta 阶段，早期用户报告已能在多款 M1、M4、M5 和 M6 机器上运行，并称其具备日常使用潜力，不过 M3 机型的游戏表现以及显示、GPU 兼容性仍需优化。围绕其与 Omarchy 的打包关系，以及它与 Asahi Linux 在生成式 AI 政策上的路线差异，社区仍有明显分歧。

hackernews · jgoyvaerts · 12月22日 13:38 · [社区讨论](https://news.ycombinator.com/item?id=51006486)

**「背景」** Asahi Linux 是较早为 Apple Silicon 提供原生 Linux 支持的项目，但该项目明确禁止将生成式 AI 工具用于实质性贡献。一个采用 LLM 的 Asahi 分支已在 9 月实现 Linux 在 M4 Mac mini 上的支持，显示社区正在尝试不同路线。

**「影响」** 对希望在 Apple Silicon 上使用 Linux 的用户，基于 Asahi Linux 的 Aurora Silicon beta 提供了与 macOS 并存、无需虚拟机的原生安装路径，覆盖多数 M1 至 M6 Mac 以及 A18 Pro 驱动的 MacBook Neo。项目方目前列出的适配包括内核以及显示、扬声器和 Wi‑Fi 驱动；由于仍是 beta，用户应在安装前确认具体机型的兼容性。

**「社区讨论」** 多名实际用户报告该移植已具日常使用价值：有人称在 M1 Air、M4 Air 和 M5 Max MacBook Pro 上运行 alpha 数月，电池与深度睡眠表现良好；一名 M6 Mac Mini 用户则表示初期需要折腾，但补丁迭代很快。批评意见主要针对 Omarchy 基础选择，另有争论认为 Asahi Linux 禁止 LLM 代码的立场会使其在硬件支持上落后。

<details><summary>参考链接</summary>
<ul>
<li>Generative AI Policy - Asahi Linux</li>
<li>Asahi fork embraces LLMs and lands Linux on the M4 Mac mini</li>
<li><a href="https://appleinsider.com/articles/26/12/22/aurora-silicon-beta-brings-linux-to-every-apple-silicon-generation">Aurora Silicon beta brings Linux to all Apple Silicon variants</a></li>
<li><a href="https://www.macrumors.com/2026/12/22/linux-beta-supports-macbook-neo-and-m6/">New Linux Beta Supports MacBook Neo and M 6 Macs - MacRumors</a></li>
<li><a href="https://aurorasilicon.org/">Aurora Silicon | Linux and Windows on Apple Silicon</a></li>

</ul>
</details>

**标签**: `#Linux`, `#Apple Silicon`, `#open source`, `#hardware support`, `#operating systems`

---

<a id="item-tech-news-5"></a>
### [Samba 修复 CVSS 9.8 漏洞：匿名攻击者可读取内存并窃取密码哈希](https://www.samba.org/samba/security/CVE-2026-125632.html) ⭐️ 8.0/10

Samba 发布了 4.25.4、4.24.11 和 4.23.15 三个安全版本，用于修复编号为 CVE-2026-125632（CVSS 9.8）的漏洞；该漏洞影响 3.4.0 以来的所有版本。攻击者无需认证，每次请求最多可读取 8 KiB 服务器内存，从而窃取密码哈希，甚至接管域控制器。公告强调，已经泄露的密码在升级后仍然有效，因此怀疑遭到攻击的管理员需要更换相关密码；而将 restrict anonymous 设置为 2 只能阻断匿名攻击。

telegram · zaihuapd · 12月22日 06:31

**「背景」** 同一批安全版本还修复了另一个 CVSS 9.8 漏洞和四个与 AD DC 相关的漏洞，因此管理员需要整体升级到上述版本，而不能只针对单个 CVE 打补丁。另有安全站点报道称，该漏洞的 PoC 利用代码已经公开。

**「影响」** 将 restrict anonymous 设置为 2 会拒绝匿名用户和访客访问 IPC$，因此能挡住未认证攻击；但任何拥有账户的用户仍然可以利用该漏洞，例如在域控制器上窃取 Administrator 的密码哈希。此外，一些较旧的客户端和应用依赖对 IPC$ 的匿名访问，因此这项缓解措施可能影响它们正常运行。

<details><summary>参考链接</summary>
<ul>
<li>Samba patches two CVSS 9.8 flaws and four AD DC vulnerabilities across 4.25.4, 4.24.11, and 4.23.15 | ForeThreat</li>
<li>CVE-2026-125632: Samba Hash Leak PoC Exploit Released</li>
<li><a href="https://www.samba.org/samba/security/CVE-2026-125632.html">Samba - Security Announcement Archive</a></li>
<li><a href="https://blog.ostorlab.co/samba-ad-dc-heap-leak-domain-takeover-cve-2026-125632.html">Samba AD DC Heap Leak Enables Domain Takeover (CVE-2026-125632)</a></li>

</ul>
</details>

**标签**: `#security-vulnerability`, `#samba`, `#CVE`, `#open-source`, `#authentication`

---

<a id="item-tech-news-6"></a>
### [OpenWrt 25.12.7 修复 uhttpd 未登录 root 执行漏洞](https://thehackernews.com/2026/12/openwrt-patches-13-year-old-router-web.html) ⭐️ 8.0/10

OpenWrt 本周发布 25.12.7，修复了 uhttpd 中一个 CVSS 评分为 9.8 的漏洞；能访问路由器网页界面的人无需登录，即可以 root 身份执行命令。项目称相关代码可追溯到 2013 年，所有带有 uhttpd-mod-ubus 的版本均受影响。默认防火墙不允许从互联网访问该服务，攻击者必须处于能访问网页界面的网络中；目前只在一个构建上演示了 root 执行，已经停止支持的 24.10 也没有专门修复。

telegram · zaihuapd · 12月22日 11:40

**「背景」** uhttpd 是 OpenWrt 默认启用的轻量级 Web 服务器，其 uhttpd-mod-ubus 模块向网页界面提供路由器的 ubus 接口，而未认证的请求正是通过这一接口获得了执行命令的能力。根据项目安全公告，修复包含在 25.12.7 及之后的版本，以及 11 月 6 日之后生成的 snapshot 构建中。

**「影响」** 仍在运行 24.10 或更早版本的用户需要升级到 25.12 系列才能获得修复：这些分支已停止支持，其中 24.10 在 2026 年 9 月到达生命周期终点，仍包含修复前的源码，并且没有提供专门的修复版本。

<details><summary>参考链接</summary>
<ul>
<li>OpenWrt Patches 13-Year-Old Router Web Interface Flaw That Can Give Attackers Root Access</li>
<li>OpenWrt 25.12.7 Fixes Critical Flaw Allowing Unauthenticated Root Access</li>
<li>OpenWrt patches 13-year-old router flaw granting root access</li>
<li>OpenWrt uhttpd Unauthenticated RCE Fixed in 25.12.7</li>
<li>OpenWrt uhttpd Root RCE via ubus List (GHSA-788h-w5m4-j5xv) | Ostorlab</li>

</ul>
</details>

**标签**: `#security`, `#OpenWrt`, `#vulnerability`, `#networking`, `#open source`

---

<a id="item-tech-news-7"></a>
### [月之暗面发布首个 Flash 模型 Kimi K3.2 Flash：100 万 token 上下文、输入 2 元/百万 token](https://mp.weixin.qq.com/s/y3ARlOFyQjcdhjWur7eg4g) ⭐️ 7.0/10

月之暗面于 12 月 22 日发布其首个 Flash 系列模型 Kimi K3.2 Flash，支持 100 万 token 上下文以及原生图片、视频输入，当天起陆续上线 Kimi 全系产品，预计 24 小时内覆盖全量用户。公司称 API 与模型权重将在未来几周内开放，定价为每百万 token 输入 2 元、输出 8 元，缓存命中输入 0.04 元。月之暗面将这一档位定位为适合高频任务的性价比选择，同时承认它在难题上仍不及 K3.1 Pro。

telegram · zaihuapd · 12月22日 02:09

**「背景」** 10 月 24 日的 Horizon 日报曾报道，月之暗面已在 Kimi API 上线 Kimi K3.1 Pro，当时 API 定价为每百万输入 token 2 美元、每百万输出 token 10 美元，并承诺在 11 月 4 日前开放完整权重。此次 K3.2 Flash 是同一产品线新增的轻量档位，并非替换 K3.1 Pro；定价改用人民币计价，因此两者价格不能直接折算比较。

**「影响」** 按 IT 之家的说明，缓存命中输入价格相当于输入价格的 2%，因此提示缓存复用率高、调用频繁的批处理任务受益最大，适用场景包括文档处理、信息抽取、内容分类，以及实时助手、浏览器操作等延迟敏感应用。不过在 API 按计划于未来几周内开放之前，开发者还只能通过 Kimi 自有产品使用这一模型。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://simonwillison.net/2026/Oct/23/kimi-k31-pro/">2026-10-24 — Kimi K3.1 Pro 上线 API，权重定于 11 月 4 日前开放</a></li>
<li><a href="https://www.ithome.com/1/045/486.htm">月之暗面首个 Flash 模型 Kimi K3.2 Flash 发布：百万 Tokens 上下文...</a></li>

</ul>
</details>

**标签**: `#model-release`, `#multimodal-llm`, `#long-context`, `#open-weights`, `#llm-pricing`

---

<a id="item-tech-news-8"></a>
### [Git 2.98 发布：改进大仓库推送，跳号为 Git 3.0 铺路](https://blog.github.com/open-source/git/highlights-from-git-2-98/) ⭐️ 7.0/10

Git 2.98 已发布，包含 707 个非合并提交，重点提升向大型仓库推送以及通过 alternates 共享对象时的性能，并为 git history 新增 squash 子命令。版本号从 2.56.1 跳到 2.98，意在提示 Git 3.0 临近；按现有计划，2.99 之后将发布 3.0，届时新仓库默认使用 SHA-256 和 reftable，从源码构建需要 Rust，但具体时间尚未确定。

telegram · zaihuapd · 12月22日 05:53

**「背景」** Horizon 9 月 29 日日报曾报道 Git 2.56.0，当时实验性的 git history 命令新增了 drop 子命令，此次的 squash 子命令是在同一命令上的继续扩展。12 月 19 日日报已报道 2.98 的第二个候选版本，并记录项目从 2.56 系列跳号至 2.98 的安排；该报道还称，2.99 计划作为长期支持版本与 3.0 同步发布。

**「影响」** 对依赖 alternates 或经常向大型仓库推送的团队，2.98 的性能改进直接关系到等待时间；而计划升级至 3.0 的团队需要提前评估新仓库默认使用 SHA-256 和 reftable、源码构建依赖 Rust 所带来的工具链与流程兼容性变化。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lwn.net/Articles/1113183/">2026-12-19 — Git 3.0 筹备中：拟默认 SHA-256，2.99 将长期支持</a></li>
<li><a href="https://lwn.net/Articles/1097213/">2026-09-29 — Git 2.56.0 发布：新增 git history drop 与更安全的冲突解决</a></li>

</ul>
</details>

**标签**: `#Git`, `#open source`, `#developer tools`, `#version control`, `#performance`

---

<a id="item-tech-news-9"></a>
### [IETF 个人草案提议弃用 TLS 1.2](https://www.ietf.org/archive/id/draft-usama-tls-1-2-deprecated-00.txt) ⭐️ 7.0/10

德累斯顿工业大学的 Muhammad Usama Sardar 于 12 月 12 日提交 IETF 个人草案，提议弃用 TLS 1.2，并要求新应用改用支持后量子密码的 TLS 1.3。草案援引近期密码分析进展和 NSA 公告，并主张 TLS 工作组不再承担 TLS 1.2 的紧急安全修复。该文件只是个人草案，尚未被 IETF 采纳为标准或形成工作组共识，实际影响仍不确定。

telegram · zaihuapd · 12月22日 07:10

**「背景」** 此前 RFC 9851 没有为 TLS 1.2 增加后量子支持，但仍允许紧急安全修复；新草案试图取消这一保留，把新应用引向支持后量子密码的 TLS 1.3。Horizon 12 月 4 日日报曾报道，NSA 于 12 月 1 日发布公告，建议国家安全系统运营方加快后量子迁移、先将 TLS 升级至 1.3，随后八家科技公司发表联合支持声明。

**「影响」** 若该提议进入 IETF 标准流程并被采纳，仍依赖 TLS 1.2 的应用和客户端将需要迁移到 TLS 1.3 及其后量子配置；在此之前，现有 TLS 1.2 部署不受新的协议要求约束，但长期维护的系统应评估后量子密码兼容性。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.anthropic.com/news/joint-statement-post-quantum-cryptography">2026-12-04 — 八家科技公司支持后量子密码迁移</a></li>

</ul>
</details>

**标签**: `#IETF`, `#TLS`, `#post-quantum cryptography`, `#network security`, `#internet standards`

---

<a id="item-tech-news-10"></a>
### [MiniMax 与四家国产 EDA 合作，M4 完成百万门级设计](https://mp.weixin.qq.com/s/L3OVsCe4ocYAH7yqVM5isg) ⭐️ 7.0/10

MiniMax 12 月 22 日宣布与四家国产 EDA 企业达成战略合作：与华大九天研发芯片设计智能体，与概伦电子、鸿芯微纳分别推进模拟和数字芯片设计，与芯和半导体探索封装方案。MiniMax 同时称，M4 模型已调用七款国产 EDA 工具，完成百万门级加速器从 RTL 到 55 nm 版图的设计，并通过 FPGA 验证。该流程尚未流片签核，公告也未提供技术基准或独立验证结果。

telegram · zaihuapd · 12月22日 10:15

**「背景」** Horizon 12 月 4 日日报曾报道，MiniMax 发布原生多模态 MoE 模型 M4，总参数 2.74 万亿、每 token 激活 660 亿、上下文窗口 100 万 token，但模型权重尚未公布。另据 12 月 22 日报道，MiniMax 此前已将电路工程纳入 M4 的强化学习训练体系，并联合华大九天与中国科学院计算技术研究所 ChipGPT 团队，用 M4 和国产 EDA 工具完成过一款百万门级专用加速器设计，在两种 FPGA 平台上通过硬件验证。

**「影响」** 对正在评估“国产 EDA 工具加大模型”流程的芯片设计团队而言，这一案例可作为前端到版图协作的参考，但 FPGA 验证并不等同于流片签核。由于公告未给出公开基准或独立验证，生产项目在采用类似流程前，仍需单独验证签核结果、PPA 与时序收敛等指标的可复现性；合作覆盖模拟、数字和封装，也意味着实际落地需要跨工具链集成。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/MiniMax-AI/MiniMax-M4">2026-12-04 — MiniMax 发布 2.74 万亿参数多模态 MoE 模型 M4</a></li>
<li><a href="https://m.21jingji.com/article/20261222/herald/c9494e231ba505b249bf0d03fde16478.html">重磅！国产大模型企业MiniMax宣布：与华大九天、概伦电子、鸿芯微纳、...</a></li>
<li><a href="https://www.nbd.com.cn/articles/2026-12-22/4684314.html">MiniMax联手华大九天、概伦电子等四家国产EDA，研发芯片设计智能体</a></li>

</ul>
</details>

**标签**: `#AI for EDA`, `#chip design`, `#MiniMax M4`, `#EDA`, `#China semiconductor`

---

<a id="item-tech-news-11"></a>
### [堪萨斯州失业保险系统遭 AI 攻击后宣布紧急状态](https://content.govdelivery.com/attachments/KSOG/2026/12/21/file_attachments/3905562/EO%2026-08%20KDOL%20Cyberattack%20Response%20Executed.pdf) ⭐️ 7.0/10

美国堪萨斯州州长劳拉·凯利 12 月 21 日宣布进入灾难紧急状态并签署行政令，临时放宽失业金补报期限，以应对迫使州失业保险系统下线的网络攻击。州政府将该攻击称为 AI 网络攻击，但未提供技术细节；州劳工部称攻击已得到控制，系统全面恢复时间尚未确定。

telegram · zaihuapd · 12月22日 12:01

**「背景」** 州劳工部表示，2018 年 7 月 1 日至 2026 年 12 月 9 日期间申领者的社会安全号码、银行账户等信息可能外泄。行政令还称，30 多个州的失业保险系统受到此类攻击影响。

**「影响」** 对在上述日期区间申领过失业金的人而言，社会安全号码和银行账户信息存在潜在暴露风险，而系统恢复时间未定可能继续影响补报和申领安排；行政令目前只放宽补报期限，并未说明数据是否已被实际外泄。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.newsmax.com/us/kansas-cyberattack-unemployment-insurance/2026/12/22/id/1280434/">Kansas Declares Emergency After AI Cyberattack - Newsmax</a></li>
<li><a href="https://www2.ljworld.com/news/state-government/2026/dec/21/gov-kelly-declares-state-of-disaster-related-to-cyberattack-on-unemployment-website-personal-data-perhaps-hacked/">Gov. Kelly declares state of disaster related to cyberattack ...</a></li>

</ul>
</details>

**标签**: `#cybersecurity`, `#AI security`, `#government IT`, `#data breach`

---

<a id="item-tech-news-12"></a>
### [SemiAnalysis：内蒙古数据中心承诺容量 34GW，已交付约 4GW](https://newsletter.semianalysis.com/p/chinas-west-texas-inside-inner-mongolias) ⭐️ 7.0/10

SemiAnalysis 在 12 月 20 日的报告中估算，截至 11 月，内蒙古数据中心承诺容量约 34GW，其中乌兰察布约 25GW；对计划在该地区部署算力的运营商而言，已交付容量仅约 4GW，另有约 4GW 在建。报告预计，在运容量将在 2026 年至 2028 年间增至三倍，但电力输送是扩张的主要瓶颈：当地发电充足却难以送达园区，预计 2027 年供电偏紧。报告还称，在建专用电力设施按规划可支撑 7.6GW 负载，仍不足以满足全部承诺容量。

telegram · zaihuapd · 12月22日 13:43

**「背景」** 上述估算来自 SemiAnalysis 的中国数据中心模型；该机构在 12 月 20 日发布的报告中，将内蒙古数据中心市场称为“中国的西得克萨斯”。

**「影响」** 由于在建专用电力设施按规划只能支撑 7.6GW 负载，而全区承诺容量约 34GW，内蒙古新增数据中心容量的投运节奏将受电力接入进度约束；报告预计 2027 年供电偏紧，运营商评估项目时，电网配套可能比本地发电能力更关键。

<details><summary>参考链接</summary>
<ul>
<li>China’s West Texas: Inside Inner Mongolia’s 34GW Datacenter Market</li>
<li>SemiAnalysis: Inner Mongolia Has 34GW of Committed Datacenter Capacity, About 4GW Delivered</li>

</ul>
</details>

**标签**: `#AI infrastructure`, `#data centers`, `#power grids`, `#China`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [模型权重合并：SLERP、TIES、DARE 与层拼接](https://blog.bytebytego.com/p/how-to-make-a-stronger-model-by-stitching) ⭐️ 6.0/10

rss · ByteByteGo · 12月22日 16:30

**「背景」** 模型合并通过组合已有模型的权重或层来生成新模型，无需额外训练，部署时仍只需运行一个模型而不是集成。但作者强调，平均一个编码模型和一个写作模型，并不会自动得到兼具两种能力的新模型。

**「方案」** 作者认为，合并结果取决于源模型的共同祖先、合并方法和评估方式。共享同一基座时，微调模型形状兼容、参数对应，可用相对基座的变化定义任务向量；仅形状相同但独立训练的模型，对应位置可能代表不同计算。线性平均按比例平均权重，相当于把微调增量的均值加回基座，可能像“模型汤”那样消除各自怪癖，但相反增量会抵消，单边增量也会被削弱。SLERP 沿权重向量的球面弧线插值，避免等长向量线性平均时范数缩短，但这是几何选择，且不等长向量不保证保持范数。TIES 裁剪小幅增量、按正负总幅度选方向，再平均同向增量：+0.06、+0.04、−0.08 会得到 +0.05，普通平均仅约 +0.0067，但被丢弃的更新可能原本重要。DARE 随机丢弃如 90% 的增量，并将幸存者放大 10 倍，说明不少微调更新是冗余的；它不减少参数或推理成本，激进丢弃需要评估和多种子验证。Frankenmerging 直接拼接不同检查点的层，例如前 16 层取自模型 A、后 16 层取自模型 B，但层间表示可能不匹配，还要确保嵌入、分词器和输出层一致。

**「启示」** 作者的核心结论是，权重合并能否成功，关键在于共享基座提供的兼容性，以及评估能否确认合并确实保留或增强了能力；张量形状匹配或某种合并技巧本身都无法替代这一验证。

**标签**: `#model merging`, `#LLM fine-tuning`, `#weight averaging`, `#TIES/DARE`, `#SLERP`

---
{% endraw %}
