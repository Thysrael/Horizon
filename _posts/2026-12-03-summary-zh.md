---
layout: default
title: "Horizon Summary: 2026-12-03 (ZH)"
date: 2026-12-03
lang: zh
---

> 从 38 条内容中筛选出 14 条重要资讯。

---

**科技新闻**
1. [WireGuard 维护者讨论后量子支持与 v2 方向](#item-tech-news-1) ⭐️ 8.0/10
2. [腾讯拟将至多一半英伟达预算转向国产芯片，阿里字节同步跟进](#item-tech-news-2) ⭐️ 8.0/10
3. [DeepMind 公布癌症治疗发现模型 CellGemma](#item-tech-news-3) ⭐️ 7.0/10
4. [NSA 建议立即启动后量子密码迁移](#item-tech-news-4) ⭐️ 7.0/10
5. [Amber Eye：瞄准顶尖水平的《杀戮尖塔》AI 引擎](#item-tech-news-5) ⭐️ 7.0/10
6. [英伟达与 SpaceX 据报合作将数据中心送入太空](#item-tech-news-6) ⭐️ 7.0/10
7. [Dwarkesh 呼吁 Anthropic 与 OpenAI 公开内部模型](#item-tech-news-7) ⭐️ 7.0/10
8. [OpenSSH 后量子密钥文档与版本兼容讨论](#item-tech-news-8) ⭐️ 7.0/10
9. [Mastodon 5.0 发布，审核工具整合并减少跨服务器通知](#item-tech-news-9) ⭐️ 7.0/10
10. [Linux 内核补丁拟强化系统调用分发路径](#item-tech-news-10) ⭐️ 7.0/10
11. [中科院空天院完成 1 Tbps 下行激光通信实验](#item-tech-news-11) ⭐️ 7.0/10
12. [小米发布 Xiaomi-Robotics-U1 多视角生成与编辑模型](#item-tech-news-12) ⭐️ 7.0/10
13. [OpenAI 模型经 Amazon Bedrock 进驻客户自有数据中心](#item-tech-news-13) ⭐️ 7.0/10

**科技博客**
1. [多模态 LLM 如何“看”图](#item-tech-blog-1) ⭐️ 6.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [WireGuard 维护者讨论后量子支持与 v2 方向](https://lists.zx2c4.com/pipermail/wireguard/2026-December/009817.html) ⭐️ 8.0/10

WireGuard 邮件列表上出现一篇维护者状态更新，主题覆盖后量子 WireGuard、WireGuard v2 以及持续的 AI 相关发现等。该帖原文未随本次信息提供，因此具体协议设计、版本号、兼容性安排和发布时间表都无法确认；可以确认的只是这些方向正在被讨论，而非已经发布的能力。可见的社区反应以正面为主，评论多次向名为“Jason”的维护者致谢。

hackernews · cpach · 12月2日 21:26 · [社区讨论](https://news.ycombinator.com/item?id=50736464)

**「背景」** WireGuard 目前的握手依赖椭圆曲线等非对称密码，抗量子的余量主要来自可选的 256 位预共享密钥（PSK）：它提供一层对称保护，有评论者表示正是依靠这一选项才放心把 WireGuard 端口暴露在公网。Horizon 4 月 7 日的日报曾报道，有密码学工程师梳理量子计算时间线并呼吁尽快采用 ML-KEM 等后量子标准；所谓“后量子 WireGuard”要解决的，正是把这类密钥封装机制纳入握手流程。

**「影响」** 由于目前没有可部署的代码或版本，依赖 WireGuard 的组织暂时不需要为后量子或 v2 做迁移与兼容性准备；对公网暴露端口的用户来说，评论中提到的预共享密钥仍是当下可用的加固手段。

**「社区讨论」** 评论普遍肯定这次沟通的语气，一位用户称自己一直在服务器上启用 WireGuard 预共享密钥，认为这让开放的公网端口比 SSH 更安全；IVPN 的员工则贴出该公司早前完成的抗量子 VPN 工作链接，表示正在修订改进并征求反馈，另有评论希望 Tailscale 跟进。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://words.filippo.io/crqc-timeline/">2026-04-07 — Cryptography engineer analyzes quantum computing timelines and urges adoption of post-quantum standards like ML-KEM.</a></li>
<li><a href="https://tldr.tech/story/d3aeaff7-0ed6-4be9-a866-0bb6d2053414">Post Quantum WireGuard, WireGuard v2, ongoing AI… | TLDR</a></li>

</ul>
</details>

**标签**: `#WireGuard`, `#post-quantum cryptography`, `#VPN`, `#networking`, `#open source`

---

<a id="item-tech-news-2"></a>
### [腾讯拟将至多一半英伟达预算转向国产芯片，阿里字节同步跟进](https://www.reuters.com/business/retail-consumer/tencent-alibaba-bytedance-shift-nvidia-budgets-domestic-chips-after-us-curbs-2026-12-02/) ⭐️ 8.0/10

据路透社报道，因美国收紧海外数据中心高端算力租用限制，腾讯、阿里和字节跳动正把部分 2027 年英伟达芯片与算力预算转投国产芯片。腾讯原计划明年投入至少 300 亿元人民币采购英伟达芯片，现拟将其中至多一半预算转向国内供应商；英伟达预算更高的阿里和字节也在同步推进转移。具体方向上，腾讯拟加大向华为和燧原科技的采购，阿里增持自研芯片团队平头哥，字节则在加码自研的同时继续采购华为与寒武纪芯片。报道同时指出，受先进制程代工收紧和国内扩产受限制约，国产产能短期内仍难满足需求，腾讯明年总支出预计回落，阿里也可能下调 20 吉瓦数据中心的长期目标。上述内容来自一则转述路透社的简短消息，尚无各公司确认或具体采购合同细节。

telegram · zaihuapd · 12月2日 05:34

**「背景」** 8 月 20 日的日报曾报道，中国放宽英伟达 H200 入境限制后，字节跳动和腾讯各获约 1 万枚，但北京要求企业将大部分芯片留在境外，以支持国产芯片厂商。11 月 21 日的日报又报道，美国众议院披露 2025 年 12 月至 2026 年 5 月批准对华出口 879,868 颗 AI 芯片，腾讯和字节跳动各获批 15 万颗、阿里 7.5 万颗，但截至 5 月 11 日这些许可均未发货。此次腾讯、阿里和字节跳动将 2027 年部分英伟达预算转向国产芯片，正是在高端芯片实际供应与境内使用仍受限制的背景下发生的。

**「影响」** 对这几家云与 AI 厂商而言，预算转向并不等于算力等量替换：在国产先进制程产能受限的情况下，短期内可能出现预算已划出、但芯片供给跟不上的缺口，从而影响训练与推理集群的扩产节奏。报道提到腾讯明年总支出预计回落、阿里可能下调 20 吉瓦数据中心长期目标，说明调整已波及整体基建规划，而不只是采购结构。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.ft.com/content/6c5650fb-969d-4d4e-80d6-8d11002a8cf7?syn-25a6b1a6=1">2026-08-20 — 中国放宽 H200 入境限制，字节腾讯各获约 1 万枚</a></li>
<li><a href="https://foreignaffairs.house.gov/news/press-releases/chairman-brian-mast-exercises-legislative-authority-to-publicly-release-ai-chip-license-information-for-china">2026-11-21 — 美众院披露近 88 万颗 AI 芯片对华出口获批</a></li>

</ul>
</details>

**标签**: `#Nvidia`, `#China AI chips`, `#semiconductor supply chain`, `#export controls`, `#AI compute`

---

<a id="item-tech-news-3"></a>
### [DeepMind 公布癌症治疗发现模型 CellGemma](https://deepmind.google/models/gemma/cellgemma/) ⭐️ 7.0/10

DeepMind 公布了 CellGemma，一个旨在帮助加速新癌症疗法发现的模型。现有材料只支持这是一项模型发布公告：尚无独立验证结果，也没有明确版本号、性能数字或访问方式，因此不能视为已经证实的治疗突破。

hackernews · estebandalelr · 12月2日 08:41 · [社区讨论](https://news.ycombinator.com/item?id=50726701)

**「背景」** CellGemma 是 DeepMind 以开放权重形式发布的 Gemma 系列模型之一；Horizon 6 月 4 日的日报曾报道该系列（Gemma 4）提供 2B 至 31B 参数、可从 Hugging Face 获取的开放模型，研究者可在此基础上做领域适配。它针对的是计算生物学中长期存在的“扰动响应预测”问题：给定药物处理或基因敲低等条件，预测细胞（据 Google 介绍主要为癌细胞系与免疫细胞）的表达变化，据此在湿实验之前排序候选治疗方案。这类工作通常以“均值位移”等简单基线衡量增益，因此基线是否公平、模型是否提供上下文均值，成为评估其实际价值的关键前提。

**「对研究者的直接影响」** 模型可从 Hugging Face 下载、并在 Google Colab 中试用，因此计算生物学团队能直接复现或微调，而不必从零训练。Google 博客称，在其研究的 32 项评估中，CellGemma 是唯一全部超过群体平均水平的模型；但这是厂商自述结果，比较基准本身即为群体平均，团队在据此设计实验前应先用自己的数据核验。

**「社区讨论」** 评论者 LarsDu88 根据论文指出，部分对比模型连均值漂移基线都未超过，而 CellGemma 的上下文窗口包含均值表达信息，令基线比较的公平性受到质疑；brunohaid 和 awongh 则怀疑这类高层预测缺乏对细胞机制的理解。meowface 对 DeepMind 近期模型进展表示肯定，ray\_\_ 认为此类模型当前更实际的价值是判断实验结果是否反映已知生物学或已知通路。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.reddit.com/r/LocalLLaMA/comments/1tvtn6m/googlegemma412b_hugging_face/">2026-06-04 — Google DeepMind Releases Gemma 4 Open Multimodal Models</a></li>
<li><a href="https://blog.google/innovation-and-ai/models-and-research/google-deepmind/cellgemma/">CellGemma : Predicting cell responses to help accelerate cancer ...</a></li>
<li><a href="https://deepmind.google/models/gemma/cellgemma/">CellGemma — Google DeepMind</a></li>
<li><a href="https://blog.google/innovation-and-ai/models-and-research/google-deepmind/cellgemma/">CellGemma : Predicting cell responses to help accelerate cancer ...</a></li>

</ul>
</details>

**标签**: `#AI for science`, `#computational biology`, `#cancer research`, `#LLMs`, `#model evaluation`

---

<a id="item-tech-news-4"></a>
### [NSA 建议立即启动后量子密码迁移](https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/) ⭐️ 7.0/10

美国国家安全局（NSA）发布新闻稿，建议各组织立即开始向后量子密码（PQC）迁移，以降低未来量子计算能力对加密通信的威胁。公开材料没有提供当前 RSA 或 ECDSA 已被破解的技术证据，也未列出具体算法清单或迁移期限；评论注意到其措辞是“迁移”和“优先实施”，并未要求立即停用所有非 PQC 算法。这是一项迁移规划信号，而不是已经发生的算法破解事件。

hackernews · intunderflow · 12月2日 15:52 · [社区讨论](https://news.ycombinator.com/item?id=50730738)

**「背景」** 这一建议建立在联邦层面已启动的后量子密码迁移安排之上：NIST 于 2026 年 10 月发布 NISTIR 8547，给出从现行公钥密码标准迁向后量子标准的官方路线图和时间表。NSA 本次针对的是国家安保系统（NSS）的所有者、运营者和供应商，要求其立即加速迁移。

**「企业应清点依赖并安排迁移时间」** 对受影响的组织而言，最直接的动作是先清点依赖 RSA/ECC 的证书、VPN、固件和第三方接口，并把后量子密码（PQC）支持写入采购与续约要求。由于 NSA 的措辞是“优先实施”迁移，并非要求立即停用现有算法，过渡期内仍需保留经典算法与 PQC 并用的混合方案，以免与尚未升级的旧系统不兼容。Cloudflare 已将迁移目标定在 2029 年，并称其网络中超过 65% 由人类发起的流量已使用后量子加密；供应商的时间表可能早于客户自身计划，组织应据此倒推升级窗口。

**「社区讨论」** 多位评论者认为，这份新闻稿更像是在推动迁移和采用，而不是宣布 RSA/ECDSA 已被破解：有人指出其措辞是“迁移”和“优先实施”，并未要求立即停用非 PQC 算法，主要理由是攻击者“先收集、后解密”。也有评论提到英国 NCSC 的同类建议节奏更慢，将最高优先级行动的目标定在 2031 年 1 月 1 日，并指出 RSA 只是被临时允许且密钥长度至少为 3072 位。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/">NSA Advises Immediate Transition to Post - Quantum Cryptography ...</a></li>
<li><a href="https://www.nist.gov/news-events/news/2026/10/nist-report-provides-guidelines-transition-post-quantum-cryptography">NIST Report Provides Guidelines for Transition to Post - Quantum ...</a></li>
<li><a href="https://sudosecurity.org/big-tech-pqc-readiness-2029-deadline-divergence/">Google and Cloudflare Set a 2029 Post - Quantum Deadline</a></li>

</ul>
</details>

**标签**: `#post-quantum cryptography`, `#cybersecurity`, `#NSA`, `#cryptography policy`, `#harvest-now-decrypt-later`

---

<a id="item-tech-news-5"></a>
### [Amber Eye：瞄准顶尖水平的《杀戮尖塔》AI 引擎](https://8e9f.github.io/amber_eye/) ⭐️ 7.0/10

Amber Eye 是一个针对《杀戮尖塔》（Slay the Spire）的 AI/引擎项目，其项目页面称它的水平正接近顶尖玩家；这是项目方的说法，尚无独立验证。讨论中引述的项目说明称，模型学习的是“理想尖塔”——一种随机结果真正随机、而非取自带种子 RNG 的抽象版本玩法。该项目以网页形式公开，并附有模型对具体局面的评估，由此引发了关于理想化出牌建模与游戏随机性的讨论。

hackernews · gcmeplz · 12月2日 18:38 · [社区讨论](https://news.ycombinator.com/item?id=50733552)

**「背景」** Amber Eye 是一个专攻《杀戮尖塔》铁甲战士 A20H（Ascension 20 并击杀心脏）整局流程的引擎，采用 AlphaZero 式训练：神经网络几乎不预置游戏机制知识，主要通过大量对局学习取胜。其代码库使用 sts\_lightspeed 进行树搜索与游戏模拟，这与 AlphaZero 把神经网络评估和搜索结合起来的思路一致。

**「社区讨论」** 有评论者指出，模型把 Searing Blow 评为最差卡牌，但这张卡每次升级的边际提升递增，集中升级的路线实际很强，说明模型的卡牌估值与高水平玩家经验存在分歧。另一位评论者认为，该引擎的优势主要在宏观策略层面，强到足以弥补微观层面的不足；也有人追问，“理想尖塔”的随机性与真实游戏的伪随机机制到底有何差别。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://8e9f.github.io/amber_eye/">Amber Eye: a Slay the Spire engine approaching top-level play</a></li>
<li><a href="https://github.com/8e9f/amber_eye">GitHub - 8e9f/amber_eye</a></li>
<li><a href="https://zeli.app/story/50733552">Amber Eye wins 90 of 100 Slay the Spire · Hacker News | Zeli</a></li>

</ul>
</details>

**标签**: `#game AI`, `#Slay the Spire`, `#machine learning`, `#game engine`, `#Hacker News`

---

<a id="item-tech-news-6"></a>
### [英伟达与 SpaceX 据报合作将数据中心送入太空](https://www.nextplatform.com/compute/2026/12/02/nvidia-partners-with-spacex-to-launch-datacenters-into-space/5313880) ⭐️ 7.0/10

据 The Next Platform 报道，英伟达与 SpaceX 据报将合作把数据中心送入太空。现有条目只提供了这一合作消息，没有给出任务时间表、算力规模、轨道参数、成本或合同状态，因此不能把它视为已经部署的能力。报道把 AI 算力基础设施与太空发射结合起来，但这类方案的可行性仍取决于散热、供电和发射经济性等关键条件。

hackernews · jonbaer · 12月2日 15:41 · [社区讨论](https://news.ycombinator.com/item?id=50730556)

**「此前进展」** 太空数据中心并非全新构想：Horizon 11 月 27 日的日报曾报道，美国联邦通信委员会（FCC）批准 SpaceX 最多部署 100 万颗 Starmind 卫星，轨道高度为 500 至 1002 公里，这是美国首次批准太空数据中心星座；但该授权附有条件，包括首颗卫星不晚于 2033 年投入运行、整个星座在 2040 年前全部运行，以及提交轨道碎片减缓详细方案，而且获批并不等于卫星已经发射或服务已经可用。更早的 5 月 13 日日报则记录了 Google 与 SpaceX 洽谈发射协议，为其 Project Suncatcher 在轨数据中心原型做准备，目标是在 2027 年发射。

**「影响」** 由于报道没有公布可用容量、上线时间或部署条件，开发者和企业目前无法据此规划依赖太空算力的工作负载；在散热面积、供电和发射成本等参数明确前，应将其视为早期合作消息，而非可采购的基础设施。

**「社区讨论」** 有评论者依据 Stefan–Boltzmann 定律估算，若要把 1 GW 计算负载维持在 40°C，约需 2.04 平方公里的辐射散热面积；按 30% 光伏效率计算，还需约 2.45 平方公里的太阳能收集面积。其他评论者则质疑，这种方案相对地面可再生能源加闭式冷却的数据中心是否更具经济性或可持续性，并提到轨道物体再入及对天文观测的影响；这些都属于评论中的估算与质疑，并非报道提供的技术参数。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.wsj.com/tech/spacex-google-in-talks-to-explore-data-centers-in-orbit-7b7799e2">2026-05-13 — SpaceX, Google in Talks for Orbital Data Centers</a></li>
<li><a href="https://www.geekwire.com/2026/fcc-clears-spacex-million-satellites-starmind-data-center/">2026-11-27 — FCC 批准 SpaceX 部署最多 100 万颗 Starmind 卫星</a></li>

</ul>
</details>

**标签**: `#Nvidia`, `#SpaceX`, `#space datacenters`, `#AI infrastructure`, `#cooling and energy`

---

<a id="item-tech-news-7"></a>
### [Dwarkesh 呼吁 Anthropic 与 OpenAI 公开内部模型](https://www.dwarkesh.com/p/no-internal-external-gap) ⭐️ 7.0/10

Dwarkesh Patel 发表评论文章《Anthropic and OpenAI should release their secret internal models》，主张这两家前沿实验室应公开其未对外发布的内部模型，而不是让最强能力只留在公司内部。文章围绕权力集中、安全主张与公开披露展开论证，并在 Hacker News 上引发讨论。需要说明的是，这是一篇观点文章，不是新模型发布，也没有 OpenAI 或 Anthropic 的回应、发布计划变更或独立测量结果作为佐证。

hackernews · jekude · 12月2日 20:28 · [社区讨论](https://news.ycombinator.com/item?id=50735572)

**「背景」** 这篇评论延续了作者 Dwarkesh Patel 此前的论点：据 10 月的一篇报道，他援引一位 Anthropic 内部人士的说法称 AI 有望在九个月内达到人类 AI 研究员水平，并呼吁实验室公开支撑该判断的内部证据（tool-2-2）。当前争论围绕其文章所称的“内外差距”展开——前沿实验室把最强模型留作内部 AI 研发工具，只向公众发布较弱版本，公众可见的能力因此落后于实验室内部水平。与此同时，Horizon 5 月 6 日的日报曾报道，在 Anthropic 的 Mythos 模型引发安全担忧后，特朗普政府正考虑对新模型实行发布前审查（tool-1-1），显示“模型如何发布”已从企业自行决定变成政策议题。

**「社区讨论」** 评论者普遍认同模型构建者与社会之间的权力不对称值得警惕，itkovian\_ 称这一反馈回路意味着“等到问题明显时已经太晚”，modeless 则主张行业反复高估风险、不必要地保留模型。dojomouse 质疑文章前后不一致：若实验室在 90 天内不得用新模型训练新 AI，为何同时主张立即向公众发布；rhdunn 更希望公开架构细节以便他人学习和评估，tmvphil 则担心若以立法强制公开，企业可能把价格定得高到无人可用。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.nytimes.com/2026/05/04/technology/trump-ai-models.html">2026-05-06 — Trump Administration Considers Pre-Release Review for AI Models</a></li>
<li>Dwarkesh: Anthropic Insider Expects AI To Match Human AI Researchers Within 9 Months Based On Inside Information They Can&#x27;t Share, Urges Labs To Make The Evidence Public</li>

</ul>
</details>

**标签**: `#AI governance`, `#model release policy`, `#OpenAI`, `#Anthropic`, `#open-weight models`

---

<a id="item-tech-news-8"></a>
### [OpenSSH 后量子密钥文档与版本兼容讨论](https://www.openssh.org/pq.html) ⭐️ 7.0/10

OpenSSH 网站上的后量子密码页面是一份参考文档，而不是新版本发布公告；其中涉及 ML-DSA/Ed25519 组合密钥，以及不同 OpenSSH 版本之间的兼容性。Hacker News 讨论中，一名用户报告 macOS 27 自带的 OpenSSH\_10.5p1 可以生成 mldsa44-ed25519 密钥，但连接运行 OpenSSH 10.6 的服务器时未能成功；该用户安装 10.6 并用同一命令重新生成密钥后恢复正常，具体原因尚未查明。

hackernews · pmontra · 12月2日 19:42 · [社区讨论](https://news.ycombinator.com/item?id=50734745)

**「背景」** SSH 连接需要客户端与服务器协商双方都支持的密钥交换、主机密钥和用户认证算法；引入新的后量子签名密钥类型时，只要任何一端版本较旧，就可能造成互操作失败。后量子迁移因此不只是算法替换，还取决于部署环境中的 OpenSSH 版本和周边终端工具是否跟进。

**「影响」** 对使用 macOS 自带 OpenSSH 的用户来说，在依赖 mldsa44-ed25519 这类新密钥前，应先确认目标服务器和本地客户端版本均支持该类型，并准备升级客户端或重新生成密钥后复测连接。

**「社区讨论」** 评论主要提供了互操作经验：上述 OpenSSH\_10.5p1 与 10.6 的差异被描述为实际测试结果，但失败原因没有定论。另有评论提到，在 VAX/VMS 环境中使用 Tinyssh 启用 NTRU Prime 时，Reflections 和 Rocket Bluezone 终端模拟器不支持该算法，显示后量子算法能否落地还受客户端生态限制。

**标签**: `#OpenSSH`, `#post-quantum cryptography`, `#SSH`, `#cryptography`, `#interoperability`

---

<a id="item-tech-news-9"></a>
### [Mastodon 5.0 发布，审核工具整合并减少跨服务器通知](https://lwn.net/Articles/1111126/) ⭐️ 7.0/10

开源 fediverse 平台 Mastodon 5.0 已发布。此次更新包含多项界面调整，将审核工具集中到一个页面，并修复了一项性能问题：删除账号时发往其他服务器的通知数量因此减少。该版本面向运行 Mastodon 的服务器及其用户，但现有信息未说明具体升级步骤或兼容性要求。

rss · LWN.net · 12月2日 17:57

**「背景」** Mastodon 是一个开源的去中心化微博客平台，由众多独立运营的实例（服务器）组成，这些实例通过 ActivityPub 协议互相传递用户、帖子和互动，形成所谓的 fediverse。正因为内容会跨实例分发，当一个账号被删除时，本实例需要向其他曾经接收过该账号内容的服务器发送大量删除通知，这也是 5.0 版把减少这类跨服务器通知数量作为性能修复点的原因。此次公告本身篇幅很短，未说明具体版本号细节、迁移注意事项或发布时间表。

**「影响」** 对服务器管理员和版主而言，审核工具现在集中在单一页面，相关操作入口随之改变；删除账号时发往其他服务器的通知减少，也有助于降低联邦通信中的通知量。

**标签**: `#Mastodon`, `#fediverse`, `#open source`, `#social media`, `#software release`

---

<a id="item-tech-news-10"></a>
### [Linux 内核补丁拟强化系统调用分发路径](https://lwn.net/Articles/1110591/) ⭐️ 7.0/10

LWN 报道，Peter Zijlstra 在 11 月初提交的一组 Linux 内核补丁提案，目标是强化 x86 系统调用分发路径。其中一项改动让 x86 构建无条件使用 -fno-jump-tables，使系统调用的 switch 不再编译成跳转表和间接调用，即使未启用推测执行防御也是如此；这还可移除分发路径中的部分推测执行屏障。配合前向边控制流完整性（CFI），补丁把系统调用实现标记为不可作为间接调用目标，从而减少攻击者劫持间接调用时可利用的目标。该系列还新增 instrumentation\_weak\(\) 宏，在保护 noinstr 分发器的同时保留尾调用优化，并限制在分发路径上设置断点或 kprobe。

rss · LWN.net · 12月2日 15:45

**「背景」** Linux 系统调用由小整数编号标识，内核通常用 switch 将编号映射到处理函数；编译器会把这种 switch 编译为函数指针跳转表，经边界检查后执行间接调用。在开启推测执行防御的内核中，构建系统已用 -fno-jump-tables 改成二分查找，以避免推测执行越界调用，并免去 retpolines 的开销；前向边 CFI 则通过检查函数序言标记来限制间接调用目标。

**「影响」** 若补丁合入，使用 x86 且未开启推测执行防御的内核构建也不再在系统调用分发中产生间接调用，CFI 可将数百个系统调用处理函数移出合法间接调用目标集合。与此同时，依赖在分发路径设置 kprobe 或断点的内核追踪与调试方式将受到限制。

**标签**: `#Linux kernel`, `#system calls`, `#security hardening`, `#kernel security`, `#patch series`

---

<a id="item-tech-news-11"></a>
### [中科院空天院完成 1 Tbps 下行激光通信实验](https://www.ithome.com/1/035/627.htm) ⭐️ 7.0/10

中国科学院空天信息创新研究院联合多家单位，在中国遥感卫星地面站密云站完成超高速率激光通信实验，最高下行速率达 1 Tbps，并称刷新国内激光通信速率纪录。实验在较强大气湍流条件下实现小时级稳定零误码通信，传输效率保持在 95% 以上。研究团队表示，该方案可为遥感卫星和 6G 卫星网络提供 Tbps 级通信技术方案；不过现有信息来自项目方介绍，尚未给出在轨业务验证或独立复现结果。

telegram · zaihuapd · 12月2日 10:40

**「背景」** 激光通信用光载波替代微波，理论上能提供更高带宽，但大气湍流会造成光束畸变与耦合损耗，是地面站链路保持稳定的主要难点。Horizon 11 月 18 日的日报曾报道，同一研究院在丽江中国遥感卫星地面站完成 Q/V 频段双向 27 Gbps 无线通信验证，并称团队下一步目标是超过 50 Gbps；8 月 28 日的日报则记录了国内首次地月双向激光通信，下行速率为 100 Mbps。此次实验把速率推到 1 Tbps，是同一技术路线从微波转向激光、从百兆级迈向 T 级速率的又一次推进。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.news.cn/tech/20261117/d6323540dccf4e2a976c48a762795956/c.html">2026-11-18 — 中科院完成 Q/V 频段双向 27 Gbps 无线通信验证</a></li>
<li><a href="https://www.stdaily.com/web/gdxw/2026-08/26/content_570163.html">2026-08-28 — 地月双向高速激光通信首次实现，下行速率达 100Mbps</a></li>

</ul>
</details>

**标签**: `#laser communication`, `#satellite networks`, `#6G`, `#optical wireless`, `#China research`

---

<a id="item-tech-news-12"></a>
### [小米发布 Xiaomi-Robotics-U1 多视角生成与编辑模型](https://card.weibo.com/article/m/show/id/2309405371737000247323) ⭐️ 7.0/10

小米于 12 月 2 日发布具身智能模型 Xiaomi-Robotics-U1，称其把多视角生成与编辑统一在同一模型中，支持迁移、替换、添加、移除和移动五类操作。小米表示，在自建评测集上，该模型的总分、指令遵循和多视角一致性三项得分均最高。小米还称，在每项仅有 1—8 小时真实示范时，用其编辑数据训练 Xiaomi-Robotics-1，可使未见环境中五项任务的平均成功率从 11.1% 提升至 82.2%。上述结果均来自小米自建评测和自报数据，尚无法从该来源确认模型权重、代码或独立复现结果。

telegram · zaihuapd · 12月2日 11:42

**「背景」** Horizon 3 月 3 日的日报曾报道，小米人形机器人进入其汽车工厂压铸车间，基于 Xiaomi-Robotics-0 大模型完成自攻螺母上件作业，连续自主运行 3 小时、双侧安装成功率达 90.2%，并满足最快 76 秒的产线节拍。此次发布的 Xiaomi-Robotics-U1 面向机器人训练数据的多视角生成与编辑；来源称，加入编辑数据后训练的是 Xiaomi-Robotics-1。

**「影响」** 对希望降低示教数据采集成本的机器人学习团队，可优先验证多视角编辑数据在自有任务上的增益；由于小米未在该来源中披露模型权重、代码或独立复现结果，现阶段不宜直接把 82.2% 当作选型依据。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://tech.ifeng.com/c/8r8o2RyjnbI">2026-03-03 — 小米人形机器人入驻汽车工厂，完成压铸零件自动化装配</a></li>

</ul>
</details>

**标签**: `#embodied AI`, `#robotics`, `#multi-view generation`, `#model release`

---

<a id="item-tech-news-13"></a>
### [OpenAI 模型经 Amazon Bedrock 进驻客户自有数据中心](https://x.com/OpenAI/status/2128193948124619259) ⭐️ 7.0/10

OpenAI 于 12 月 2 日宣布，客户现可借助 AWS AI Factories，通过 Amazon Bedrock 在自有数据中心运行 OpenAI 模型。亚马逊云科技负责搭建和运营这些专用基础设施，模型推理在客户的安全边界内完成。客户可沿用其在 AWS 区域使用的 Amazon Bedrock API。

telegram · zaihuapd · 12月2日 19:49

**「背景」** Amazon Bedrock 是 AWS 的托管模型服务，客户通过一套统一 API 调用多家厂商的模型；AWS AI Factories 则是 AWS 在客户自有数据中心内搭建并运营的专用 AI 基础设施。按来源描述，此次并非推出新的调用方式，而是把客户在 AWS 区域已使用的 Bedrock API 延伸到自建机房，使原有接口与代码路径可以沿用。Horizon 9 月 30 日的日报曾依据一份二手汇总提到 OpenAI 将 Agents API 交由 AWS Bedrock 托管，但该说法未获独立验证，只能视为双方集成方向的早期迹象。

**「影响」** 对受监管要求或数据主权约束的企业而言，这套部署让模型推理可以在客户自有数据中心内完成，同时仍沿用现有的 Amazon Bedrock API 与工具，无需自行搭建或运维底层 AI 基础设施。AWS 称其 Nitro 系统对 Trainium 与 NVIDIA GPU 实施零操作员访问，使 AWS 运维人员和模型提供方均无法接触客户数据；但 AWS 也说明各地区可用的模型范围不同，客户需先确认本地支持哪些 OpenAI 模型。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://openai.com/zh-Hant/index/devday-2026-recap/">2026-09-30 — OpenAI 开发者大会据称推出 dots 常驻智能体与 GPT-6.1 系列</a></li>
<li><a href="https://aws.amazon.com/about-aws/whats-new/2026/12/ai-factories-frontiermodels-on-premises/">AWS AI Factories now bring Anthropic and OpenAI models to ...</a></li>
<li><a href="https://aws.amazon.com/bedrock/openai/">OpenAI frontier models on Amazon Bedrock – AWS</a></li>
<li><a href="https://www.aboutamazon.com/news/aws/aws-openai-partnership-enterprise-ai">AWS and OpenAI partner to help enterprises scale AI securely</a></li>

</ul>
</details>

**标签**: `#OpenAI`, `#AWS`, `#Amazon Bedrock`, `#enterprise AI`, `#data sovereignty`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [多模态 LLM 如何“看”图](https://blog.bytebytego.com/p/how-llms-see-a-picture) ⭐️ 6.0/10

rss · ByteByteGo · 12月2日 16:30

**「背景」** LLM 擅长文本，但图表和图像细节难以仅用文字表达，多模态模型必须把视觉信息接入语言处理，而不是只给聊天界面加一个上传按钮。

**「方案」** 文章按“分块—编码—连接—共享推理”梳理：图像先切成固定网格的图像块，再经学习变换成向量；块不是物体，可能只覆盖部分物体，块数随分辨率上升，宽高翻倍且块大小不变时会增至四倍。Vision Transformer 用多层注意力和位置信息让区域互相影响，输出分布式视觉特征而非可读标签。连接器（如投影层）把特征映射到语言模型可接受的维度和表示空间，有的保留向量数，有的合并压缩，同时影响能力与效率。常见做法是把视觉嵌入与文本嵌入放进同一 Transformer 序列，让视觉证据参与生成；所谓“视觉 token”通常只是输入序列中的视觉向量，不对应文本词表。训练通过图像-文本关联、描述目标或视觉指令数据，教系统提取并使用视觉信息，不同方案会冻结或联合更新编码器、连接器和 LLM，冻结只是不更新参数而非停用组件；作者还提醒，更高分辨率保留更多细节但计算更重，文件大小不等于视觉处理成本，跨注意力和早期/晚期融合等架构各有取舍，更高分辨率也不保证正确理解。

**「启示」** 作者的核心结论是：多模态 LLM 的“看图”不是把图像翻译成一句话，而是把视觉表示接入语言模型的计算流程并由训练教会它按问题取用；分辨率、连接方式和融合架构决定看得多细、算得多重，却不自动保证理解正确。

**标签**: `#multimodal-llm`, `#vision-transformer`, `#image-tokenization`, `#embeddings`, `#model-architecture`

---