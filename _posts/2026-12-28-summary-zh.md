---
layout: default
title: "Horizon Summary: 2026-12-28 (ZH)"
date: 2026-12-28
lang: zh
---

{% raw %}
> 从 31 条内容中筛选出 8 条重要资讯。

---

**科技新闻**
1. [SK 海力士提前量产 HBM4E，八层 32GB 版本先行](#item-tech-news-1) ⭐️ 8.0/10
2. [JSON Huang：在 GPU 上并行解析 JSON 的算法](#item-tech-news-2) ⭐️ 7.0/10
3. [Asahi Linux 7.4 进展报告详解触控板与音频逆向工程](#item-tech-news-3) ⭐️ 7.0/10
4. [SHA-512 缩减步数碰撞攻击取得进展](#item-tech-news-4) ⭐️ 7.0/10
5. [英伟达 AI 芯片占全球 EUV 产能 6%–9%](#item-tech-news-5) ⭐️ 7.0/10
6. [dav1d 1.6.0“Concorde”发布，聚焦解码线程改进](#item-tech-news-6) ⭐️ 7.0/10
7. [OpenAI 称 AI 证明 BSD 猜想更强形式](#item-tech-news-7) ⭐️ 7.0/10

**财经新闻**
1. [前 11 月工业企业利润同比增长 14.8%，电子设备制造业利润翻倍](#item-finance-news-1) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [SK 海力士提前量产 HBM4E，八层 32GB 版本先行](https://www.bloomberg.com/news/articles/2026-12-27/sk-hynix-starts-mass-output-of-hbm4e-early-amid-samsung-rivalry) ⭐️ 8.0/10

SK 海力士 12 月 27 日宣布已完成下一代 AI 用 DRAM“HBM4E”的开发，并较原计划提前启动量产。率先投产的是八层 32 GB 版本，由 8 颗 32 Gb DRAM 裸片垂直堆叠。该产品采用第六代 10 纳米级工艺 DRAM、12 纳米基底芯片和 Advanced MR-MUF 封装；SK 海力士公布的数据为每引脚速度超过 16 Gbps，能效较上一代 HBM4 提升逾 20%。彭博称，此举正值 SK 海力士与三星电子的竞争加剧。

telegram · zaihuapd · 12月27日 06:06

**「背景」** HBM4E 是继 HBM4 之后面向 AI 的高带宽内存产品，通过垂直堆叠 DRAM 裸片来提高容量与带宽。SK 海力士今年 6 月已开始 12 层 48 GB 版本的送样；此次先行量产的是八层 32 GB 堆叠。

**「影响」** 对计划采用 HBM4E 的 AI 加速器厂商而言，初期可用的量产配置是八层 32 GB，系统容量规划需以此为基础；12 层 48 GB 版本自 6 月起送样，但尚未宣布量产，其量产时间仍不确定。

**标签**: `#HBM4E`, `#SK海力士`, `#AI存储`, `#先进封装`, `#半导体竞争`

---

<a id="item-tech-news-2"></a>
### [JSON Huang：在 GPU 上并行解析 JSON 的算法](http://chunkofcoal.com/posts/gpu-json/) ⭐️ 7.0/10

《JSON Huang》是一篇技术说明文章，介绍如何把 JSON 解析放到 GPU 上，借助并行前缀和（parallel prefix sum）与状态机把解析过程拆成可并行执行的阶段；文章的直接目的是分享算法，并顺带展示 \`pleasant\`。作者 matthewmatthew 表示，收到不少与 CPU 解析器 simdjson 对比的基准测试请求，但他目前仍在本地优化，目标是让该解析器在原始吞吐量和能效上都超过 simdjson，并用 \`graph.profile\(\)\` 查看计算图中各阶段的 GPU 时间。目前提供的材料中未见包含数据传输的端到端基准，因此这仍是算法演示，而非已经验证的吞吐量结论。

hackernews · matthewmatthew · 12月27日 16:51 · [社区讨论](https://news.ycombinator.com/item?id=51075712)

**「背景」** 在 CPU 上，simdjson 使用常见的 SIMD 指令和微并行算法，官方称其解析速度比 RapidJSON 快 4 倍、比 JSON for Modern C++ 快 25 倍，因此常被作为 JSON 解析吞吐量的对照基线。外部资料还列出了名为 slurpjson 的项目，它完全在 GPU 上通过 wgpu 计算着色器解析 JSON，并把解析分解为一系列并行前缀扫描，说明 GPU 并行解析 JSON 已有先例。

**「社区讨论」** 评论中，resarytrew 认为小文档上的 GPU 开销可能吃掉全部收益，真正值得测量的是大文件或批处理的适用阈值，尤其是结果能一直留在 GPU 上时；他还指出，没有计入数据传输的测量，这篇文章更多是并行扫描的演示。GodelNumbering 则报告了一个独立实验：在 Apple Metal 上用 gpu\_rg 搜索缓存预热的 256 MiB 合成访问日志中的 256 个请求 ID 时，选择性负载下比原生 ripgrep 快 3.4–3.8 倍；这属于其他实现的单次实验，不能当作 JSON Huang 的性能证据。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/simdjson/simdjson">GitHub - simdjson / simdjson : Parsing gigabytes of JSON per second...</a></li>
<li><a href="https://github.com/friendlymatthew/slurpjson">GitHub - friendlymatthew/slurpjson: slurp through json using ...</a></li>

</ul>
</details>

**标签**: `#GPU programming`, `#JSON parsing`, `#parallel algorithms`, `#performance engineering`

---

<a id="item-tech-news-3"></a>
### [Asahi Linux 7.4 进展报告详解触控板与音频逆向工程](https://asahilinux.org/2026/12/progress-report-7-4/) ⭐️ 7.0/10

Asahi Linux 发布了 7.4 进展报告，面向在 Apple Silicon Mac 上运行 Linux 的用户和驱动开发者，详细拆解了触控板与音频子系统的逆向工程工作。报告解释了 Taptic Engine 如何由电磁感应驱动微型配重，并通过精确控制振动时序在触控板表面形成相长干涉波前，也深入讨论了音频采样率行为。

hackernews · hjun1052 · 12月27日 10:13 · [社区讨论](https://news.ycombinator.com/item?id=51072336)

**「背景」** Asahi Linux 的目标是在 Apple 没有公开 SoC 文档的情况下，通过逆向工程把 Linux 移植到 Apple Silicon Mac 上。上一期 7.3 进展报告（Horizon 11 月 8 日日报曾报道）称 Fedora Asahi Remix 首次与 Fedora Linux 45 同日发布，同时仍缺少 USB-C 外接显示器支持。7.4 报告延续这一更新系列，进一步说明 Taptic Engine 通过触控板同一接口接收 HID 请求，并已有项目成员 Yicong 编写 HID 驱动，以便像 macOS 那样初始化和配置它。

**「影响」** 对考虑在 Apple Silicon Mac 上安装 Asahi Linux 的用户而言，实际可用功能应按官方支持页核对：Fedora Asahi Remix 目前覆盖 M1/M2 系列并为 M3 提供初步支持，而 7.4 报告中的触控板与音频工作属于仍需结合具体机型评估的底层进展。

**「社区讨论」** 多位评论者赞赏报告的技术深度，尤其是对 Taptic Engine 波前干涉和音频采样率问题的拆解；有用户称自己在 M1 Pro 上使用 NixOS 时更偏好 Asahi Linux 而非 Aurora Silicon，也有人表示会等到 Touch ID 得到支持后再安装。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://asahilinux.org/2026/12/progress-report-7-4/">Progress Report : Linux 7 . 4 - Asahi Linux</a></li>
<li><a href="https://asahilinux.org/2026/11/progress-report-7-3/">2026-11-08 — Asahi Linux 7.3 进度报告：Fedora Asahi Remix 首次同日发布</a></li>
<li><a href="https://asahilinux.org/docs/platform/feature-support/m1/">M1 Series Feature Support - Asahi Linux Documentation</a></li>
<li><a href="https://asahilinux.org/fedora/">Fedora Asahi Remix - Asahi Linux</a></li>

</ul>
</details>

**标签**: `#Asahi Linux`, `#Apple Silicon`, `#reverse engineering`, `#Linux hardware support`, `#open source`

---

<a id="item-tech-news-4"></a>
### [SHA-512 缩减步数碰撞攻击取得进展](https://eprint.iacr.org/2026/3595) ⭐️ 7.0/10

一篇新的密码分析论文报告了对缩减步数 SHA-512 的碰撞攻击改进，针对的是步数减少的版本，而非完整的 80 步标准。评论者 xyzmrm 称，碰撞攻击现已推进到 38 步（2024 年为 28 步），38 步碰撞的代价在一年内从 2^99 降至 2^53.58（约 1,479 V100-hours）；另一名评论者则强调完整 SHA-512 尚未被攻破。

hackernews · quantumauditlab · 12月27日 11:10 · [社区讨论](https://news.ycombinator.com/item?id=51072633)

**「背景」** SHA-512 是 NIST SHA-2 家族中的 64 位成员，完整标准运行 80 步。由于直接攻击完整算法极难，密码学界通常先在缩减步数的版本上寻找碰撞，以衡量其剩余安全余量。

**「影响」** 对依赖完整 80 步 SHA-512 的组织和开发者而言，这些缩减步数结果目前不构成需要紧急迁移或处置的碰撞风险；其直接用途是更新对 SHA-2 安全余量的评估，并跟踪攻击前沿离完整算法还有多远。

**「社区讨论」** 评论区的主要分歧在于如何解读进展：有评论者强调 38 步攻击与 80 步标准之间仍有明显距离，并指出 SHA-512 已使用约 25 年而未被攻破；另一些评论者则认为攻击进展迅速，主张选择更大的密钥和内部状态以保留更大安全余量。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://eprint.iacr.org/2026/3595">New Collision Attacks on SHA - 512 | IACR Cryptology ePrint Archive</a></li>

</ul>
</details>

**标签**: `#cryptography`, `#SHA-512`, `#hash functions`, `#cryptanalysis`, `#security`

---

<a id="item-tech-news-5"></a>
### [英伟达 AI 芯片占全球 EUV 产能 6%–9%](https://epoch.ai/data-insights/nvidia-euv-capacity-share) ⭐️ 7.0/10

Epoch AI 估计，2026 年英伟达 AI 芯片消耗了全球 6%–9% 的 EUV 光刻产能，高于 2023 年的约 1%。这是对产能占用的估算，而非直接测量的产量数据，反映出 AI 硬件不断扩大的半导体供应链足迹。

hackernews · acossta · 12月27日 13:29 · [社区讨论](https://news.ycombinator.com/item?id=51073598)

**「背景」** EUV 即极紫外光刻，是先进制程芯片大规模量产的关键工序。Epoch AI 的估算还显示，HBM 在相关 EUV 用量中占 58%，而 2023 年约为 2%。

**「影响」** 根据行业分析，2026 年可用的 EUV 产能大多已在 2024–2025 年预定，当前下单对应 18–30 个月后的产能；同时 HBM 扩产会挤占 EUV 机台分配，成为 AI 加速器供应链的上游约束。因此，AI 芯片与 HBM 厂商需要更早锁定 EUV 产能，而不是按当期需求临时采购。

**「社区讨论」** 有评论质疑其余约 91% 的 EUV 产能用途何在，并认为 EUV 设备集中在一家荷兰公司手中是供应链脆弱点；另有读者讨论未来算力瓶颈转向能源和散热。以上均为评论区观点，并非本文数据结论。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.vlsi.kr/en/nvidia-euv-6-9-58-factcheck-en/">NVIDIA AI Chips Use 6% to 9% of World EUV Capacity, HBM 58% ...</a></li>
<li><a href="https://siliconanalysts.com/analysis/asml-euv-2026-europe-china-export-controls-fab-capex">The Lithography Chokepoint: ASML EUV Shipment Ramp…</a></li>
<li><a href="https://siliconanalysts.com/analysis/asml-euv-shipments-60-units-2026-memory-demand">ASML EUV 2026: 60+ Shipments and the High-NA Ramp</a></li>

</ul>
</details>

**标签**: `#AI hardware`, `#semiconductor manufacturing`, `#EUV lithography`, `#Nvidia`, `#supply chain`

---

<a id="item-tech-news-6"></a>
### [dav1d 1.6.0“Concorde”发布，聚焦解码线程改进](https://jbkempf.com/blog/2026/dav1d-1.6.0/) ⭐️ 7.0/10

dav1d 1.6.0“Concorde”已发布，Hacker News 上的讨论主要聚焦其解码器线程改进，以及该项目在 AV1 播放中的作用。评论者 JoelJacobson 以 1.5.5 为例说明旧版问题：线程每次取任务都会唤醒另一个线程，后者取得锁后常发现队列为空，又回去睡眠。评论者 sylware 称 FFmpeg 使用 dav1d 进行 AV1 解码，并希望更多流媒体平台采用 AV1；可获取的源内容未提供 1.6.0 的独立性能数据。

hackernews · ksec · 12月27日 06:48 · [社区讨论](https://news.ycombinator.com/item?id=51071146)

**「背景」** dav1d 是 VideoLAN 社区维护的开源 AV1 解码器；项目博客称，1.6.0“Concorde”是该系列的首个版本。Horizon 2026 年 6 月 1 日日报曾报道，同一社区已推出面向 AV2 的 dav2d 解码器，这为本次讨论中关于 dav1d 是否扩展到 AV2 的提问提供了背景。

**「影响」** 对使用 dav1d 的 AV1 播放软件，线程调度改动影响多核 CPU 上的解码扩展性；评论者以 1.5.5 指出的空唤醒会带来额外加锁与上下文切换，因此升级后应重点验证这一路径的实际收益。

**「社区讨论」** JoelJacobson 将 1.5.5 的无效唤醒类比为 PostgreSQL 19 之前 LISTEN/NOTIFY 的同类问题，认为都会造成不必要的上下文切换；sylware 则称这类优化是精细工作，并主张进一步转向全汇编实现。上述均为评论者观点，不是项目路线图或独立测量结果。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://jbkempf.com/blog/2026/dav2d/">2026-06-01 — VideoLAN Unveils Dav2d: Open-Source AV2 Decoder</a></li>
<li><a href="https://jbkempf.com/blog/2026/dav1d-1.6.0/">dav1d 1.6.0 Concorde | Jean-Baptiste Kempf</a></li>

</ul>
</details>

**标签**: `#dav1d`, `#AV1`, `#video decoding`, `#open source`, `#multithreading`

---

<a id="item-tech-news-7"></a>
### [OpenAI 称 AI 证明 BSD 猜想更强形式](https://the-decoder.com/openai-says-its-ai-has-now-solved-the-stronger-version-of-a-millennium-prize-problem/) ⭐️ 7.0/10

OpenAI 声称，其内部 AI 已证明伯奇和斯温纳顿-戴尔（BSD）猜想的更强形式；BSD 是七大千禧年大奖难题之一。相关结果已发布在 GitHub 上，距该公司 12 月 19 日公布较弱形式证明仅 6 天，且该模型在过程中提出两个新数学理论，其中一个横跨 4 篇配套长文。不过，两份证明均尚未经过独立审查和验证，现有公开内容仍只是二手摘要，缺少可核查的技术细节。

telegram · zaihuapd · 12月27日 13:53

**「背景」** BSD 猜想是七大千禧年大奖难题之一，涉及有理数域上椭圆曲线的算术性质。据 DataCamp 梳理，OpenAI 此次在公开数学仓库中加入了四份手稿、总计约 2,570 页，其中主论文《On the Birch and Swinnerton-Dyer Conjecture for elliptic curves over ℚ》长 896 页。

**「影响」** 在独立审查、同行评审或形式化检查完成前，数论研究者和形式化验证社区不能将这项声明当作已确立的 BSD 结果来引用或作为后续证明的前提；把材料发布到 GitHub 本身并不构成验证。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.datacamp.com/blog/openai-claims-proof-birch-and-swinnerton-dyer">Birch and Swinnerton-Dyer: OpenAI &#x27;s AI Proof Explained | DataCamp</a></li>

</ul>
</details>

**标签**: `#AI for Math`, `#BSD Conjecture`, `#OpenAI`, `#Theorem Proving`, `#Independent Verification`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [前 11 月工业企业利润同比增长 14.8%，电子设备制造业利润翻倍](https://www.peopleapp.com/column/30053859878-500007847075) ⭐️ 8.0/10

国家统计局 12 月 27 日公布，2026 年前 11 个月中国工业企业利润同比增长 14.8%，利润总额 7.45 万亿元人民币。其中电子设备制造商利润同比增长 103.1%，统计局将增长归因于人工智能相关设备的持续需求；11 月当月利润同比增长 4.9%。

telegram · zaihuapd · 12月27日 04:27

**「背景」** 此前公布的前 10 个月规模以上工业企业利润同比增长 16.0%，统计局当时已将电子行业列为主要拉动因素，并称 1—11 月电子行业利润同比增长 1.0 倍，拉动全部规模以上工业企业利润增长 10.0 个百分点。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.stats.gov.cn/sj/sjjd/202612/t20261227_1966159.html">国家统计局工业司首席统计师于卫宁解读2026年1—11月份工业企业利润数...</a></li>
<li><a href="https://news.qq.com/rain/a/20261127A0CA6B00">（图表）数说中国丨2026年前10个月全国规模以上工业企业利润增长16.0%</a></li>

</ul>
</details>

**标签**: `#China economy`, `#industrial profits`, `#electronics manufacturing`, `#AI equipment demand`, `#macroeconomic data`

---
{% endraw %}
