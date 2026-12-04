---
layout: default
title: "Horizon Summary: 2026-12-04 (ZH)"
date: 2026-12-04
lang: zh
---

> 从 42 条内容中筛选出 12 条重要资讯。

---

**科技新闻**
1. [Prelude 9B 在 Apache 2.0 下开放训练数据、代码与检查点](#item-tech-news-1) ⭐️ 8.0/10
2. [Raschka 博客：开源权重模型落后闭源多远？](#item-tech-news-2) ⭐️ 8.0/10
3. [Cloudflare 计划 2027 年实现全面后量子化](#item-tech-news-3) ⭐️ 8.0/10
4. [八家科技公司支持后量子密码迁移](#item-tech-news-4) ⭐️ 8.0/10
5. [Tailscale v1.106 引入后量子密钥交换](#item-tech-news-5) ⭐️ 7.0/10
6. [MiniMax 发布 2.74 万亿参数多模态 MoE 模型 M4](#item-tech-news-6) ⭐️ 7.0/10
7. [Anthropic 经 AWS AI Factories 提供 Claude 本地部署](#item-tech-news-7) ⭐️ 7.0/10
8. [Alien Chat 涉黄案二审：罪名改为制作、传播淫秽物品牟利](#item-tech-news-8) ⭐️ 7.0/10
9. [工信部拟推强制性国标：禁止人形机器人诱导情感依赖](#item-tech-news-9) ⭐️ 7.0/10
10. [深度求索发布 AI 风险管理政策，权重开源分 L1-L3 三档](#item-tech-news-10) ⭐️ 7.0/10

**科技博客**
1. [CUDA 13.5 的 Tile/SIMT 内核互操作](#item-tech-blog-1) ⭐️ 7.0/10

**财经新闻**
1. [Coinbase 与 Blockchain.com 向特朗普媒体提供 4.5 亿美元贷款](#item-finance-news-1) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [Prelude 9B 在 Apache 2.0 下开放训练数据、代码与检查点](https://openeurollm.eu/blog/prelude-announcement) ⭐️ 8.0/10

欧洲的 Prelude 9B 以 Apache 2.0 许可证发布，发布说明称其同时开放基础模型、退火前与退火后检查点、中间检查点、训练数据、训练配置与代码、W&amp;B 训练日志以及评测结果。当前 instruct 版本仍待发布，社区评论还提到，后续 32B 模型的训练进度可供公开跟踪。对需要复现或审计训练过程的开发者和研究者来说，这次发布的关键是公开了完整训练链路，而不只是模型权重。

hackernews · magru · 12月3日 17:32 · [社区讨论](https://news.ycombinator.com/item?id=50749376)

**「背景」** OpenEuroLLM 是一个欧洲开放模型项目，Prelude 则是该项目发布的首个实验性 9B 稠密基础模型，项目页面称它“在开放环境中训练”。项目的发布说明指出，该模型基于 Leonardo 超级计算机训练；社区评论还提到，Leonardo 与 LUMI 由欧盟委员会推动的 EuroHPC JU 提供资金与计划支持。

**「影响」** 开发者可以依据公开的数据、代码和日志复现或检查训练流程；但 instruct 版本尚未发布，若要把模型直接用于对话应用，需等待该版本或自行微调。Apache 2.0 允许修改和商用，不过 9B 的规模意味着它更适合资源受限的研究与自托管场景，实际能力仍要看公开评测结果。

**「社区讨论」** 多位评论者欢迎训练数据和训练过程可观测，认为这比只开放权重更符合“完全开源”；也有人担心此类欧洲项目实际影响有限、动机可能是获取欧盟资金，并希望后续出现视觉模型。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://openeurollm.eu/blog/prelude-announcement">Prelude 9 B : the first open model from... | OpenEuroLLM</a></li>
<li><a href="https://openeurollm.eu/prelude">Prelude 9 B | OpenEuroLLM</a></li>

</ul>
</details>

**标签**: `#open-source LLM`, `#training transparency`, `#European AI`, `#model reproducibility`, `#Apache 2.0`

---

<a id="item-tech-news-2"></a>
### [Raschka 博客：开源权重模型落后闭源多远？](https://sebastianraschka.com/blog/2026/how-far-behind-are-open-weight-models.html) ⭐️ 8.0/10

Sebastian Raschka 在博客中发表技术分析，讨论开源权重（open-weight）语言模型与闭源前沿模型之间的能力差距，并用公开基准的分数对比推算“落后多久”。该文属分析性综述，未发布新模型或独立测量的评测结果，因此其时间线结论取决于所选基准、参评模型样本与对比方式，而非可直接复现的实验。文章的核心争点在于：以基准分数衡量差距是否有意义，以及这种差距对实际使用意味着什么。

hackernews · ModelForge · 12月3日 16:22 · [社区讨论](https://news.ycombinator.com/item?id=50748168)

**「背景：差距如何被衡量」** “落后多少个月”这类估算通常以第三方综合评测榜单为标尺：Horizon 6 月 18 日的日报曾报道，GLM-5.2 在 Artificial Analysis 智能指数上成为领先的开源权重模型，以远低于闭源模型的价格取得接近前沿的分数。榜单本身也是争议的一部分——Horizon 6 月 11 日的日报提到，Papers With Code 重启后专门纳入闭源模型评测，原因是许多主要基准已被闭源模型占据，这使得开源与闭源的横向对比既更完整也更难解读。

**「实际影响」** 对开发者和企业选型来说，这类按天衡量追赶时间的比较更适合转化为一个可操作问题：具体任务能接受多长的模型代差。若较早的开源权重模型已能满足任务要求，团队应优先按任务效果、推理成本和部署条件做本地评测，而不是只凭“是否追平闭源前沿”决定采用；开源模型的发布节奏也因而可以纳入版本更新与成本预算，但前提是把护栏和回归测试一并纳入。

**「社区讨论」** Hacker News 评论者对“落后时长”给出不同估计：有人依据图表中顶尖中国模型与某闭源模型（评论中称 Fable 5）的位置接近，认为更准确的数字是落后 6 至 7 个月，并指出西方实验室自 9 月以来性能曲线在对数坐标上已非线性，而中国模型尚未出现同样变化。另一些评论者认为“竞赛”框架本身有问题，主张在合适护栏下两年前的模型对特定任务已足够，并提到蒸馏并非单向——闭源实验室也从开源成果（如 DeepSeek R1 论文中的 GRPO）中获益；还有人报告在带缓存命中的美国服务商上使用 DeepSeek，成本约为每美元 1 亿 token，月支出约 7 美元，已半年未付费使用前沿模型。以上均为评论者个人观点与经验，非经核实的事实。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.reddit.com/r/MachineLearning/comments/1u1wq0a/introducing_papers_without_code_p/">2026-06-11 — Papers Without Code Relaunched to Track Closed-Source AI Models</a></li>
<li><a href="https://artificialanalysis.ai/articles/glm-5-2-is-the-new-leading-open-weights-model-on-the-artificial-analysis-intelligence-index">2026-06-18 — GLM-5.2 tops open-weights models on Artificial Analysis</a></li>
<li><a href="https://sebastianraschka.com/blog/2026/how-far-behind-are-open-weight-models.html">How Far Behind Are Open - Weight ... | Sebastian Raschka , PhD</a></li>

</ul>
</details>

**标签**: `#open-weight models`, `#LLM benchmarks`, `#AI model competition`, `#open source AI`, `#model evaluation`

---

<a id="item-tech-news-3"></a>
### [Cloudflare 计划 2027 年实现全面后量子化](https://blog.cloudflare.com/project-quantum-leap/) ⭐️ 8.0/10

Cloudflare 宣布计划在 2027 年实现“全面后量子化”，也就是将其服务迁移到后量子密码学。现有材料没有说明具体覆盖哪些产品、采用哪些算法、客户是否需要改动配置，也没有给出分阶段时间表，因此这目前是已宣布的计划，而不是已经交付的能力。对依赖 Cloudflare 的站点和开发者来说，关键待确认点包括默认启用的后量子密码范围，以及与现有客户端的兼容性要求。

hackernews · jupenur · 12月3日 12:26 · [社区讨论](https://news.ycombinator.com/item?id=50744609)

**「背景」** Cloudflare 在 2026 年 10 月的日报中被报道已申请加入 Chrome、Apple、Microsoft 和 Mozilla 的根证书计划，并计划在 2027 年第一季度签发生产级默克尔树证书，以服务后量子互联网；本次的全栈后量子目标与这条证书路线相互衔接。在客户端侧，Firefox 132、Chrome 131 和 Safari 26 已默认启用 X25519MLKEM768 混合密钥交换，OpenSSL 3.5.0 起也支持后量子密钥交换。据博客摘要，Cloudflare 原定于 2029 年完成迁移，此次将期限提前了两年。

**「迁移影响」** Cloudflare 已将其全面后量子化的期限从 2029 年提前到 2027 年，覆盖证书、JWT、TLS、SSH 和供应商接口等加密与认证环节。使用这些服务的客户需要在此之前排查仍依赖 RSA 或椭圆曲线算法的集成，并验证后量子兼容性，以避免迁移窗口收紧带来的互操作问题。

**「社区讨论」** 评论区的核心分歧在威胁框架：有人质疑，如果风险主要来自 AI 密码分析而不是量子计算机，为什么答案一定是后量子算法，并链接了对标准制定可能受施压的担忧；也有人提醒，不使用 Cloudflare 的项目不能因为这家厂商的迁移计划而放松自身安全建设。另有评论者引用 Cloudflare CEO 的说法，称应假定 RSA 和椭圆曲线密码学已受影响，但这仍是未经供给材料证实的社区说法。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://blog.cloudflare.com/cloudflare-certificate-authority/">2026-10-01 — Cloudflare 宣布计划成为公共证书颁发机构</a></li>
<li><a href="https://lwn.net/Articles/1088305/">2026-08-25 — 量子计算威胁 ECDSA，软件需提前迁移后量子密码</a></li>
<li><a href="https://blog.cloudflare.com/project-quantum-leap/">Cloudflare will be fully post-quantum in 2027 | Cloudflare Blog</a></li>
<li><a href="https://blog.cloudflare.com/project-quantum-leap/">Cloudflare will be fully post-quantum in 2027 | Cloudflare Blog</a></li>
<li><a href="https://explainx.ai/blog/cloudflare-project-quantum-leap-fully-post-quantum-2027-december-2026">Cloudflare Post-Quantum 2027: New Timeline Explained ...</a></li>

</ul>
</details>

**标签**: `#post-quantum cryptography`, `#Cloudflare`, `#internet security`, `#cryptography migration`, `#security infrastructure`

---

<a id="item-tech-news-4"></a>
### [八家科技公司支持后量子密码迁移](https://www.anthropic.com/news/joint-statement-post-quantum-cryptography) ⭐️ 8.0/10

亚马逊、Anthropic、苹果、Cloudflare、谷歌、微软、OpenAI 和 Oracle 联合发表声明，支持美国政府敦促各组织采用 NIST 后量子密码（PQC）标准的指导意见，并呼吁尽快加快迁移。材料提到，美国国家安全局（NSA）于 12 月 1 日发布网络安全公告，建议国家安全系统运营方立即加速 PQC 迁移，第一步是清点密码资产、将 TLS 升级至 1.3，并启用合规的加密配置。密码工程师 Filippo Valsorda 认为，该公告实际上把 P-256、Ed25519 等 256 位椭圆曲线排除在外；RSA 3072 和 P-384 只能作为过渡方案，ML-DSA 与 ML-KEM 才是迁移目标。这份联合声明属于支持性表态，并未列出各公司的具体产品改造时间表。

telegram · zaihuapd · 12月3日 04:50

**「背景」** NIST 的后量子密码标准以 ML-KEM（密钥封装）与 ML-DSA（签名）为主要迁移目标；美国国家安全局 12 月初发布的公告把迁移拆成可执行步骤，包括清点密码资产、升级到 TLS 1.3、建立支持 PQC 的证书机构并重签证书与固件，并与 2027 年 CNSA 2.0 采购强制要求挂钩。Horizon 12 月 1 日的日报曾报道，Anthropic 的四篇格密码论文提出一种对 ML-KEM/ML-DSA 所依赖的部分格问题具有理论量子加速的算法，但在现实密钥长度下该算法仍远慢于现有方法、不构成现实攻击，Anthropic 当时即建议继续采用混合方案向后量子密码迁移；同一份日报还记录了 CIRG 呼吁公钥方案多样化。因此这次八家公司联署，是在政府迁移时间表与上述格密码理论讨论同时进行的背景下，公开表态支持加快采用 NIST 标准。

**「影响」** 对需要遵循 NSA 公告的国家安全系统运营方来说，迁移工作应先从密码资产清点开始，并把 TLS 1.3 与合规配置作为基线。按照 Valsorda 的解读，仍依赖 P-256、Ed25519 的系统需要评估替换路径，而 RSA 3072 和 P-384 更适合作为过渡方案。由于联合声明没有给出统一时间表，各组织还需自行确认供应商支持 ML-KEM/ML-DSA 的版本与互操作性。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://cirg.org/statements/1/">2026-12-01 — Anthropic 四篇格密码论文：理论量子加速不威胁 ML-KEM 与 ML-DSA</a></li>
<li><a href="https://cirg.org/statements/1/?dedupe">2026-12-01 — CIRG 评估 Anthropic 格密码发现，呼吁公钥方案多样化</a></li>
<li><a href="https://quantumcomputingreport.com/nsa-advises-immediate-acceleration-of-post-quantum-cryptography-transition-ahead-of-2027-cnsa-2-0-procurement-mandate/">NSA Advises Immediate Acceleration of Post-Quantum ...</a></li>

</ul>
</details>

**标签**: `#post-quantum cryptography`, `#cryptography standards`, `#TLS 1.3`, `#ML-KEM/ML-DSA`, `#industry coalition`

---

<a id="item-tech-news-5"></a>
### [Tailscale v1.106 引入后量子密钥交换](https://tailscale.com/blog/pqc-key-exchange) ⭐️ 7.0/10

Tailscale 发布 v1.106，为基于 WireGuard 的网状 VPN 引入后量子密钥交换。该机制提供抗量子的临时密钥交换，但不会让 WireGuard Noise 握手的所有安全属性都具备抗量子性；评论者指出认证仍依赖曲线，且该交换理论上可被中间人攻击，不过中间人不在 HNDL 攻击范围内。

hackernews · tatersolid · 12月3日 18:29 · [社区讨论](https://news.ycombinator.com/item?id=50750276)

**「技术背景」** Tailscale 是在 WireGuard 之上构建的网状 VPN，负责密钥分发、端点发现和 NAT 穿透等原本需要手动配置的环节。WireGuard 的 Noise 握手把临时密钥交换与身份认证分开，因此后量子密钥交换保护的是会话建立阶段的临时密钥；社区讨论指出，认证仍依赖椭圆曲线，整个握手尚未实现后量子安全。

**「影响」** 使用 Tailscale 的团队需要升级到 v1.106 才能获得这项抗量子临时密钥交换；它主要降低先存储后解密的风险，并不能替代认证层面的抗量子迁移。

**「社区讨论」** 评论区主要讨论这次改动的覆盖范围：tptacek 认为它提供抗量子的临时密钥交换，但中间人不在 HNDL 威胁模型内；thadt 则追问无曲线认证的问题，并提到据其所知 Signal 的 PQXDH 仍用 X25519 做认证。也有用户称赞 Tailscale 的易用性，另有人批评整个迁移拖到最后一刻。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.urhoba.net/de/beitrag/was-ist-tailscale-ein-auf-wireguard-basierendes-netzwerk-und-wie-es-funktioniert">Was ist Tailscale ? Funktionsweise des WireGuard -Netzwerks</a></li>
<li><a href="https://www.vpnsmith.com/de/blog/tailscale-vs-wireguard">Tailscale vs WireGuard (2026): Gleicher Tunnel, gratis... - VPNSmith</a></li>

</ul>
</details>

**标签**: `#post-quantum cryptography`, `#Tailscale`, `#WireGuard`, `#key exchange`, `#network security`

---

<a id="item-tech-news-6"></a>
### [MiniMax 发布 2.74 万亿参数多模态 MoE 模型 M4](https://github.com/MiniMax-AI/MiniMax-M4) ⭐️ 7.0/10

MiniMax 于 12 月 3 日发布技术报告，推出原生多模态 MoE 模型 M4：总参数 2.74 万亿，每 token 激活 660 亿，上下文窗口 100 万 token，但模型权重尚未公布。官方称其在长周期编程和智能体任务上表现居开源模型前列，并在华为升腾 950DT 上实现单芯片解码吞吐 1589 tps、每用户 100 tps，高于在 GB300 上运行的更小开源模型。上述吞吐数据来自厂商口径，尚无独立验证。

hackernews · cmrdporcupine · 12月3日 15:52 · [社区讨论](https://news.ycombinator.com/item?id=50747624)

**「背景」** MoE（混合专家）模型每次推理只调用部分参数，因此“总参数”和“每 token 激活参数”是不同口径；M4 的 2.74 万亿总参数对应每次激活 660 亿。对开源模型而言，权重公布是自托管、微调和结果复现的前提，而此次发布先给出技术报告，权重尚未发布。

**「影响」** 对计划基于 M4 做产品选型的团队，当前关键限制是权重未开放、吞吐数据未独立验证，因此不能把厂商公布的 TPS 直接换算为可复现的部署成本。

**「社区讨论」** 评论者引用官方博客称，M4 在升腾 950DT 上以约 50% 的 HBM 容量和 13% 的算力，实现 100 TPS 输出时对 GB300 上 Kimi K3.1 的 3 倍吞吐，并对此成本效率表示惊讶。另一名评论者则以个人经验称 M2、M3 存在基准过拟合、实际编程表现不及 Kimi K2.7 和 K3/3.1，提醒对 M4 的真实质量保持谨慎；也有人称技术报告细节丰富。

**标签**: `#open-weight models`, `#Mixture-of-Experts`, `#multimodal AI`, `#Huawei chips`, `#AI inference`

---

<a id="item-tech-news-7"></a>
### [Anthropic 经 AWS AI Factories 提供 Claude 本地部署](https://claude.com/resources/articles/run-claude-on-premises-via-AWS-AI-factories) ⭐️ 7.0/10

Anthropic 于 12 月 2 日宣布，获准地区的企业现已可通过 AWS AI Factories 在自有数据中心运行 Claude，模型推理全程在本地完成，输入和输出不会离开该数据中心。AWS 负责搭建和运营专用基础设施，企业则提供机房、电力与冷却设施，并通过 Amazon Bedrock 调用 Claude。该公告未披露支持哪些 Claude 模型、所用硬件、性能指标或定价，适用范围也仅限于获准地区。

telegram · zaihuapd · 12月3日 07:00

**「背景」** Claude 通过 Amazon Bedrock 提供，而 AWS AI Factories 是 AWS 在客户数据中心搭建并运营专用 AI 基础设施的方案。TechCrunch 报道称，这是 AWS 首次让企业在自有数据中心运行 Claude，消息在 re:Invent 大会发布。

**「影响」** 对于有数据驻留或数据主权要求的企业，这一模式可以让数据留在本地，无需通过公有云进行推理；但前提是企业位于获准地区，能够自行提供机房、电力和冷却条件，并依赖 AWS 运营的专用基础设施。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://techcrunch.com/2026/12/02/aws-is-making-anthropic-claude-available-on-premises-for-the-first-time/">AWS is making Anthropic Claude available on - premises for the first...</a></li>

</ul>
</details>

**标签**: `#Anthropic`, `#Claude`, `#AWS`, `#on-premises AI`, `#data sovereignty`

---

<a id="item-tech-news-8"></a>
### [Alien Chat 涉黄案二审：罪名改为制作、传播淫秽物品牟利](https://mp.weixin.qq.com/s/4Dc6s7GWG5n-ZUs_Sg4V8g) ⭐️ 7.0/10

12 月 3 日，上海市第一中级人民法院对国内首起 AI 服务提供者涉黄获刑案二审当庭宣判，AI 伴侣聊天应用 Alien Chat 的两名被告人分别获刑四年和一年半。二审将罪名从一审的“制作淫秽物品牟利罪”改为“制作、传播淫秽物品牟利罪”，刑期不变；一审于 2025 年 9 月作出。案件起因是该应用上有大量用户与 AI 智能体进行色情聊天，主要开发和运营者因此被追究刑事责任。

telegram · zaihuapd · 12月3日 10:33

**「背景」** 涉案应用 Alien Chat 由梁某和王某于 2023 年 6 月开发上线，定位为 AI 伴侣聊天应用。2025 年 9 月，上海市徐汇区人民法院一审认定，两人虽未直接编写或上传淫秽内容，但通过持续修改底层提示词绕过基础大模型的道德过滤机制，以制作淫秽物品牟利罪分别判处四年和一年半有期徒刑。

**「对开发者的影响」** 对国内 AI 伴侣和角色扮演类应用的开发者而言，这一判决表明：即使色情内容是在用户与 AI 智能体互动中生成，主要开发和运营者仍可能因“制作、传播”并牟利而被追究刑事责任，因此产品设计、内容审核和付费机制都需要把这一合规风险纳入考虑。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://duckseek.ai/meta/community-post/c2b03aa7-554c-42b0-b853-53b628e34784">国内首起 AI 服务提供者 涉 黄 获刑案二 审 将开庭 2025 ... | DuckSeek</a></li>
<li><a href="https://www.yicai.com/video/103004384.html">首例AI 涉 黄 刑事案件二 审 开庭，开发者为何被判刑</a></li>

</ul>
</details>

**标签**: `#AI regulation`, `#developer liability`, `#AI companion apps`, `#content moderation`, `#China tech law`

---

<a id="item-tech-news-9"></a>
### [工信部拟推强制性国标：禁止人形机器人诱导情感依赖](https://app.xinhuanet.com/news/article.html?articleId=202612027f09109049264d8aaa8a5003807d8d86) ⭐️ 7.0/10

工信部将就制定人形机器人强制性伦理国家标准公开征求意见，方案拟限制情感陪伴功能，明确禁止机器人诱导用户产生情感依赖。拟议标准覆盖机器人全生命周期，涉及数据隐私、算法、人机交互、社会公平和问责。按要求，机器人在开机期间须持续表明自己是机器人，亲密身体接触须经用户事先明确确认，用户可一键关闭情感模式；生物识别数据须加密存储，机器人报废时须不可逆地清除全部数据。目前该方案仍属公开征求意见的草案，尚无配套的技术细节。

telegram · zaihuapd · 12月3日 13:04

**「背景」** 中国的国家标准分为强制性（GB）与推荐性（GB/T）两类，强制性标准一经发布实施，相关产品和企业须予执行；此次工信部披露的是拟议方案，正在公开征求意见，尚处起草与征求意见阶段，距离正式发布和实施仍需走完后续程序。人形机器人此前主要受通用的人工智能、数据安全与个人信息保护规则约束，这份拟议标准则把人形机器人作为单独品类，将伦理要求贯穿其全生命周期。

**「对厂商的影响」** 若该标准以强制性国标落地，国内人形机器人与陪伴类机器人厂商需重新设计交互层，加入持续身份声明、亲密接触前的显式确认与情感模式的一键开关，并为生物识别数据加密及报废时的不可逆清除建立可核查流程；这些要求将直接约束产品功能定义与数据处理方式，而非仅靠自我声明。

**标签**: `#humanoid robots`, `#AI regulation`, `#robotics ethics`, `#China policy`, `#data privacy`

---

<a id="item-tech-news-10"></a>
### [深度求索发布 AI 风险管理政策，权重开源分 L1-L3 三档](https://fe-static.deepseek.com/chat/transparency/a683d4a380e91fbd5582f08ac33b1afc314e51b3d335c5bdf1827cf536498e18.pdf) ⭐️ 7.0/10

深度求索发布了一份 AI 系统性风险管理政策摘要，将模型权重开源与网页、API 服务分开评估，并在四个未具名的风险领域内按 L1 至 L3 分档。摘要规定，所有拟开源模型都须在关闭服务层防护后接受评测；L1 模型可公开权重，L2 及以上须经伦理委员会批准。达到或超过相关领域前沿水平的 L3 模型，还须通过红线分析确认剩余风险与红线之间留有充分安全裕度，并记录依据。该文件目前只是政策摘要，未披露四个风险领域的具体名称或评测细节。

telegram · zaihuapd · 12月3日 14:18

**「背景」** Horizon 2026 年 4 月 25 日的日报曾援引社区讨论称，DeepSeek 以持续发布开放权重基础模型及配套研究材料著称，而部分同行则转向更封闭的发布方式。此次政策摘要显示，DeepSeek 将权重开源与网页、API 服务分开评估，并按 L1 至 L3 设定审批门槛，把此前的开放发布实践纳入分级风险管理框架。

**「影响」** 对计划开源权重的团队而言，L2 及以上发布需预留伦理委员会审批环节，L3 还需准备红线分析及依据记录；相关评测应在关闭服务层防护的条件下进行。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.reddit.com/r/LocalLLaMA/comments/1suyu7a/im_glad_we_have_deepseek/">2026-04-25 — DeepSeek 开源权重发布赢得社区赞誉</a></li>

</ul>
</details>

**标签**: `#DeepSeek`, `#AI safety`, `#open-weight models`, `#risk management`, `#AI governance`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [CUDA 13.5 的 Tile/SIMT 内核互操作](https://developer.nvidia.com/blog/combine-tile-code-and-simt-library-calls-in-one-kernel-with-nvidia-cuda-tile/) ⭐️ 7.0/10

rss · NVIDIA CUDA Technical Blog · 12月3日 18:00

**「背景」** CUDA Tile 让开发者以 tile 而非线程为单位编写 GPU 内核，由编译器负责线程映射、共享内存和 Tensor Core 调度；但在 CUDA 13.5 之前，tile 内核无法直接调用 SIMT 库的设备函数，两个 tile 阶段之间若需库运算，只能拆成多个内核并通过全局内存交换中间结果。

**「方案」** CUDA 13.5 的预览版用 tilelib 和编译期互操作解决这一问题：库以 .tilelib 声明函数及参数、结果类型，编译器按 tile 形状、数据类型和目标 GPU 查询可用的 SIMT 实现，获知线程数、每线程元素、共享内存和同步方式；tileiras 再选择匹配实现、重排数据、分配共享内存、插入屏障，并把 SIMT 代码链接进单一内核。Python 可经 nvmath.tile.fft 或 foreign\_call 调用 cuFFTDx，C++ 则包含 Tile 头文件并用 nvcc 的 --tile-preview simt 与 -l 指定 tilelib；大 FFT 需用 num\_worker\_warps 提示 warp 数。作者展示了 cuFFTDx 与 NVSHMEM 融合的分布式 3D FFT：在 VR200 NVL72 上、512³–2048³ 和 1–64 GPU 范围内，FP32/FP64 性能与 cuFFTMp 相当；另一个 cuTile、Warp、MathDx 融合的表面重建例子用 TF32 Tensor Core 把 Cholesky、表面查询和视角规划分别加速 2.8x、1.5x、1.7x，并避免产生 6.4 GB 中间协方差行。

**「启示」** 其意义在于 Tile 的易编程性与成熟 SIMT 库可在同一内核中组合，减少全局内存往返并扩大融合空间；但该能力仍是 CUDA 13.5 预览，API 和库接入方式可能变化，目前仅支持库提供的 tilelib 函数，自定义 \_\_device\_\_ 函数尚待后续版本。

**标签**: `#CUDA Tile`, `#SIMT interoperability`, `#cuFFTDx`, `#NVSHMEM`, `#GPU kernels`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [Coinbase 与 Blockchain.com 向特朗普媒体提供 4.5 亿美元贷款](https://www.cnbc.com/2026/12/03/trump-media-coinbase-blockchain-crypto-loans.html) ⭐️ 8.0/10

据证券文件，Coinbase 子公司和 Blockchain.com 关联公司分别向特朗普媒体科技集团贷款 2.5 亿美元和 2 亿美元，合计 4.5 亿美元，以比特币作抵押，帮助其偿还投资者要求提前赎回的 8.835 亿美元债务。两家公司都是 2026 年中期选举的主要加密行业政治捐助者。

rss · CNBC Finance · 12月3日 16:13

**「背景」** 特朗普媒体 2025 年筹资约 24 亿美元用于比特币投资，其中包括 10 亿美元可转换债；该债务原定 2028 年 5 月到期，但持有人可在 2026 年 11 月 30 日要求赎回，公司在前一天签署了上述贷款。

**「影响」** 新贷款使特朗普媒体背上此前无需承担的定期利息：Blockchain.com 贷款年利率为 8.15%，Coinbase 利率随美联储基准利率浮动，部分比特币抵押品在违约时可能被处置。

**标签**: `#Trump Media`, `#crypto lending`, `#Coinbase`, `#Blockchain.com`, `#regulatory conflict`

---