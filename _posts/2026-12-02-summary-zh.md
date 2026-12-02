---
layout: default
title: "Horizon Summary: 2026-12-02 (ZH)"
date: 2026-12-02
lang: zh
---

> 从 45 条内容中筛选出 13 条重要资讯。

---

**科技新闻**
1. [Astral 发布 Ty 1.0，推荐生产使用](#item-tech-news-1) ⭐️ 8.0/10
2. [亚马逊 Ergo 发布：低价高吞吐与受限许可](#item-tech-news-2) ⭐️ 8.0/10
3. [AT Protocol 推出 Spaces 公测，支持私有与群组数据共享](#item-tech-news-3) ⭐️ 8.0/10
4. [公钥密码数学假设受到新挑战](#item-tech-news-4) ⭐️ 8.0/10
5. [Claude 5 分钟与 GPT 30 分钟提示缓存的成本差异](#item-tech-news-5) ⭐️ 7.0/10
6. [Datasette 1.0a45 支持多对多关系展示与编辑](#item-tech-news-6) ⭐️ 7.0/10
7. [Linux 5.15 和 5.10 稳定版终止支持](#item-tech-news-7) ⭐️ 7.0/10
8. [帖文称 DeepSeek 开源升腾 DeepInfer 推理代码](#item-tech-news-8) ⭐️ 7.0/10

**科技博客**
1. [Pinterest 如何用 LLM 蒸馏构建多语言搜索相关性](#item-tech-blog-1) ⭐️ 6.0/10
2. [NVIDIA 太空计算平台：轨道数据中心与地理空间智能体](#item-tech-blog-2) ⭐️ 4.0/10
3. [NVIDIA Aerial Sense：四级蜂窝网络感知平台](#item-tech-blog-3) ⭐️ 4.0/10

**财经新闻**
1. [沃伦·巴菲特去世，享年 96 岁](#item-finance-news-1) ⭐️ 8.0/10
2. [Nscale 与腾讯、字节跳动签算力租约，FT 估算约 30 亿美元](#item-finance-news-2) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [Astral 发布 Ty 1.0，推荐生产使用](https://astral.sh/blog/ty-1.0) ⭐️ 8.0/10

Astral 发布了 Ty 1.0，这是一款面向 Python 的快速类型检查器和语言服务器；该版本已进入稳定阶段，官方推荐用于生产环境。Astral 公告称，OpenAI 已将 ty 作为默认且部署最广的类型检查器，覆盖数百万行关键 Python 代码，并称迁移到 ty 后中位速度提升 24 倍、峰值内存占用降低 73%。Ty 对 Django 提供内置支持，但前提是额外安装 django-types 包；上述性能和采用情况均来自 Astral 的公告，并非独立测量。

hackernews · burntsushi · 12月1日 16:55 · [社区讨论](https://news.ycombinator.com/item?id=50717444)

**「背景」** Horizon 3 月 20 日的日报曾报道，OpenAI 宣布收购 Astral，Astral 团队将加入 OpenAI 的 Codex 团队，并承诺继续支持其开源产品。这一较早的发展有助于理解 ty 目前与 OpenAI 的关系：本次 1.0 公告称，ty 已是 OpenAI 默认且部署最广的类型检查器。

**「影响」** 对 Django 项目而言，采用 Ty 1.0 并非零配置：要获得其 Django 支持，必须额外安装 django-types 包，迁移前需要把这一依赖纳入评估。

**「社区讨论」** 评论中既有用户报告在测试版阶段从 Pyright 迁移到 Ty 后获得明显速度提升、遇到的问题也已修复，也有人表示曾因效果不如 Pyrefly 而放弃 Ty，并希望看到两者的实际对比。另有评论批评公告的基准图表标注不清，并指出要让 Django、SQLAlchemy 等动态 ORM 代码获得良好类型检查，通常需要调整代码写法。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://simonwillison.net/2026/Mar/19/openai-acquiring-astral/#atom-everything">2026-03-20 — OpenAI acquires Astral, the company behind Python tools uv, ruff, and ty</a></li>

</ul>
</details>

**标签**: `#Python`, `#type-checker`, `#language-server`, `#developer-tools`, `#Astral`

---

<a id="item-tech-news-2"></a>
### [亚马逊 Ergo 发布：低价高吞吐与受限许可](https://www.aboutamazon.com/amazon-ergo) ⭐️ 8.0/10

亚马逊发布 Ergo 模型，并通过 Amazon Bedrock 提供：每百万输入 token 收费 1 美元，每百万输出 token 收费 3 美元，缓存输入每百万 token 收费 0.03 美元；发布信息称，其在 Trainium3 上的输出速度超过 400 token/s。评论者查看 Hugging Face 页面后称，其架构为 8192 隐藏维度、262k 词表的标准 MoE 和常规注意力；性能提升可能主要来自预训练与后训练。该模型许可证禁止用户修改权重以绕过亚马逊设置的安全拒答，因此“开放权重”这一标签受到直接质疑。

hackernews · mtw14 · 12月1日 17:52 · [社区讨论](https://news.ycombinator.com/item?id=50718402)

**「背景」** 在开放权重模型领域，此前已有厂商采用宽松许可发布模型：6 月 17 日的日报曾报道，GLM-5.2 以 MIT 许可在 Hugging Face 和 Ollama 上发布，并成为首个在 Terminal-Bench 2.1 上突破 80% 的开放权重模型。相比之下，Ergo 的许可条款明确禁止用户利用其权重绕过 Amazon 设置的安全对齐，这也成为社区质疑其「开放」成色的直接参照。

**「影响」** 对于希望在 Bedrock 上以较低成本获得高吞吐推理的开发者，Ergo 的定价和速度具有吸引力；但若计划修改权重、进行安全对齐研究或移除拒答行为，许可证限制会直接阻断这类用途，使用前需要核对条款。

**「社区讨论」** 评论区的核心分歧是“开放权重”是否成立：有评论者引用许可证中的禁止条款，指出用户不得修改权重以绕过亚马逊的安全对齐，因此这不符合开放权重定义；另一部分讨论则认为模型架构常规，优势可能来自预训练和后训练。也有评论者报告，不同 reasoning\_effort 档位与耗时、token 用量并不呈现清晰对应关系。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.reddit.com/r/LocalLLaMA/comments/1u7mexd/glm52_is_the_first_openweights_model_to_cross_80/">2026-06-17 — GLM-5.2 First Open-weights Model to Surpass 80% on Terminal-Bench</a></li>

</ul>
</details>

**标签**: `#open-weights models`, `#LLM licensing`, `#model benchmarks`, `#inference performance`, `#AWS Trainium`

---

<a id="item-tech-news-3"></a>
### [AT Protocol 推出 Spaces 公测，支持私有与群组数据共享](https://simonwillison.net/2026/Dec/1/at-protocol-spaces/) ⭐️ 8.0/10

AT Protocol 已上线 Spaces 公开测试版，首次为这一 Bluesky 所用的开放协议引入私有和按群组选择性共享的数据模型。数据仍存放在用户自己的 PDS（个人数据服务器，免费 Bluesky 托管的 bsky.social 是最流行选项）中；用户可以创建“space”，让其他成员加入，成员由此获得从该 PDS 读取数据的权限。官方将其定位为供开发者构建应用的基础平台，而非直接面向终端用户的功能；空间规模可从个人日志到数千甚至数百万人。

rss · Simon Willison · 12月1日 20:48

**「背景：PDS 与 AT Protocol 架构」** AT Protocol 的架构并不像 Mastodon 那样由“实例”组成，而是拆分为中继（relay）、应用视图（app view）和个人数据服务器（PDS）；Horizon 6 月 20 日的日报曾解释，中继只搬运而不解释内容，应用视图可独立扩展。Spaces 正是把可选择性共享的数据挂在用户自己的 PDS 上，再由“空间”成员权限控制读取。

**「影响」** 对开发者而言，Spaces 是以提案 0016 形式加入 AT Protocol 的扩展，数据仍存放在用户自己的 PDS 上，只是读取权限限定给空间成员，因此应用和 PDS 需要按空间成员关系做访问控制，而不能像过去那样假定所有记录都会被公开镜像和索引。该能力从 2026 年 8 月的 alpha 走到 12 月 1 日的公测，期间参考 PDS 已加入 spaces 支持并提供示例应用和 SDK，但仍是公测阶段，各 PDS 的存储与限额策略尚不明确。

**「社区讨论」** 有评论者称已在 Spaces 的 alpha 阶段与朋友搭建小型应用，认为公测将释放 atproto 的潜力；也有人提出，如果 tangled.org 能支持私有仓库，将移除其采用的一项障碍，并追问各 PDS 设定何种存储限制以及如何执行这些限制。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://overreacted.io/there-are-no-instances-in-atproto/">2026-06-20 — ATProto Has No Instances Like Mastodon</a></li>
<li><a href="https://atproto.com/blog/atproto-spaces-alpha">The Atproto Spaces Alpha is Live - AT Protocol</a></li>
<li><a href="https://atproto.com/blog/getting-ready-for-the-spaces-public-beta">Getting Ready for the Spaces Public Beta - AT Protocol</a></li>
<li><a href="https://cirrus.earth/concepts/spaces/">Atproto spaces (beta) | Cirrus</a></li>

</ul>
</details>

**标签**: `#AT Protocol`, `#Bluesky`, `#decentralized social`, `#privacy`, `#protocol design`

---

<a id="item-tech-news-4"></a>
### [公钥密码数学假设受到新挑战](https://lwn.net/Articles/1110270/) ⭐️ 8.0/10

LWN 在 12 月 1 日的文章中报道，2026 年 10 月 OpenAI 和 Anthropic 都发布了关于 3-SAT 新算法的论文；相关论文称推翻了长期存在的指数时间假设，且在不到一天后出现了利用同一理论框架的亚指数整数分解方法，触及 RSA 的安全基础。浙江大学研究者还可能找到了经典计算机上的亚指数离散对数算法，直接影响椭圆曲线密码；另一项独立进展则可能暴露基于格的抗量子加密的理论缺陷。LWN 明确表示，这些发现目前不对现有密码系统构成实际风险，但说明长期不能只靠增大密钥长度来维持安全。可见正文没有给出完整复杂度、适用条件或独立验证结果。

rss · LWN.net · 12月1日 14:03

**「背景」** RSA 依赖分解大整数质因数的困难性，椭圆曲线密码依赖离散对数的困难性，而基于格的 ML-KEM 等抗量子方案依赖带误差学习（LWE）问题的难度。长期以来，非对称算法通过使用大得多的密钥或有限域来维持约 128 位安全强度，例如 3072 位 RSA 和大于 256 位的椭圆曲线有限域。

**「影响」** 目前运行中的 RSA 或椭圆曲线证书和协议无需因这些结果立即更换密钥，因为 LWN 明确说它们没有实际风险。需要调整的是长期密码规划：如果这些结果经受住验证，继续靠 3072 位 RSA 或更大有限域的 ECC 来吸收攻击进步，将不再是有依据的策略。

**标签**: `#cryptography`, `#RSA`, `#elliptic-curve cryptography`, `#discrete logarithm`, `#integer factorization`

---

<a id="item-tech-news-5"></a>
### [Claude 5 分钟与 GPT 30 分钟提示缓存的成本差异](https://www.requesty.ai/blog/claude-5-minute-prompt-cache) ⭐️ 7.0/10

Requesty 的一篇分析比较了 Claude API 的 5 分钟提示缓存与 GPT 的 30 分钟缓存，指出请求之间的停顿会让缓存前缀过期，从而改变长会话的实际成本。文章还讨论了用约每 4.5 分钟一次、将 max\_tokens 设为 0 的 keep-alive 请求重置缓存计时器；一位评论者引用其回放结果称，按会话深度限制这类 ping 可使 Claude 编程账单净降约 8% 至 9%。对 API 付费用户而言，缓存时长因此是需要按工作节奏配置的成本变量。

hackernews · danvdb · 12月1日 16:27 · [社区讨论](https://news.ycombinator.com/item?id=50717029)

**「背景：提示缓存与 TTL」** 提示缓存会把此前请求的上下文前缀保留在服务端，后续请求命中时无需重新处理这部分输入；但缓存条目有生存时间，过期后就要重新写入。Anthropic 的 Claude API 默认缓存 5 分钟，OpenAI 默认缓存 30 分钟，Claude 还提供 1 小时缓存但价格更高，因此请求之间的停顿会直接影响缓存命中率与成本。

**「影响」** API 付费用户需要按任务停顿调整缓存策略：长时间编译、测试或审阅输出可能超过 Claude 的 5 分钟窗口，而订阅版 Claude Code 默认主对话使用 1 小时缓存、子代理使用 5 分钟，并可在设置中强制切换。

**「社区讨论」** 评论区的争议集中在 5 分钟是否过短：Wowfunhappy 认为编译和测试常超过 5 分钟，而 Anthropic 的订阅方案使用 1 小时缓存，说明更长缓存未必不经济。Aurornis 则补充了订阅版 Claude Code 的默认缓存时长，并建议按主对话或子代理等会话类型分别配置。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://news.ycombinator.com/item?id=50717029">Claude 5 - minute prompt cache vs GPT 30 - minute ... | Hacker News</a></li>

</ul>
</details>

**标签**: `#prompt caching`, `#LLM API costs`, `#Anthropic Claude`, `#OpenAI GPT`, `#developer tooling`

---

<a id="item-tech-news-6"></a>
### [Datasette 1.0a45 支持多对多关系展示与编辑](https://simonwillison.net/2026/Dec/1/datasette/) ⭐️ 7.0/10

Datasette 1.0a45 已发布，这是一个 alpha 版本，新增跨表页和行页的多对多关系展示与编辑功能。以电影数据为例，表页会用标签展示“people via movie\_actors”和“genres via movie\_genres”等通过关联表连接的值，例如“Sigourney Weaver \| Ripley”。官方文档提供了说明和截图，演示视频位于该功能的 PR \#3133 中；由于仍是 1.0 的 alpha 预发布版，尚不宜视为稳定版能力。

rss · Simon Willison · 12月1日 00:04

**「背景」** 在 SQLite 这类关系数据库中，多对多关系通常通过一张中间表实现：中间表分别用外键指向两张表，因此读取或修改一条记录与另一张表多条记录的对应关系，需要跨三张表操作。Datasette 是 Simon Willison 开发的开源 SQLite 数据浏览与发布工具，1.0a45 属于 1.0 正式版之前的 alpha 预发布版本。

**「对用户的影响」** 使用关联表建模的 Datasette 和 SQLite 用户可以在表页和行页直接查看并编辑多对多关系，减少为读取或修改连接记录而另写 SQL 的需要；但该功能目前仅存在于 alpha 版本，升级前应评估预发布版带来的兼容性与稳定性风险。

**标签**: `#datasette`, `#sqlite`, `#open-source`, `#data-tools`, `#release`

---

<a id="item-tech-news-7"></a>
### [Linux 5.15 和 5.10 稳定版终止支持](https://lwn.net/Articles/1110634/) ⭐️ 7.0/10

Greg Kroah-Hartman 宣布发布 Linux 5.15.227 和 5.10.276，这是 5.15.x 与 5.10.x 系列的最后一个稳定版本，两个系列就此进入生命周期终止（EOL）。他建议用户迁移到更新的内核系列，并称截至发布时 5.10.276 仍有 2366 个未修复 CVE、5.15.227 仍有 2264 个，且这一数字只会继续增加。

rss · LWN.net · 12月1日 13:25

**「背景」** 5.15.x 和 5.10.x 属于 Linux 长期支持（LTS）系列，在主线内核继续更新后仍由稳定版维护者回移修复补丁。Horizon 5 月 16 日的日报曾报道，5.15.207 和 5.10.256 与其他稳定版本一起修复了已有公开利用代码的 CVE-2026-46333；如今这两个系列分别以 5.15.227 和 5.10.276 收尾，不再继续获得此类修复。

**「影响」** 仍使用这两个系列的系统将不再获得上游稳定更新，所列未修复漏洞也不会再通过该内核树解决；运维者应计划迁移到仍在维护的内核系列，而不是继续依赖 5.10 或 5.15 的后续补丁。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lwn.net/Articles/1073060/">2026-05-16 — Seven stable kernels patch CVE-2026-46333 with exploit available</a></li>

</ul>
</details>

**标签**: `#Linux kernel`, `#end of life`, `#security vulnerabilities`, `#stable releases`, `#LTS`

---

<a id="item-tech-news-8"></a>
### [帖文称 DeepSeek 开源升腾 DeepInfer 推理代码](https://mp.weixin.qq.com/s/8Y1J1SYx3F6qTCtIlD3pWg) ⭐️ 7.0/10

据一则 Telegram 聚合帖，DeepSeek 开源了面向华为升腾平台的 DeepInfer 生产级推理代码，优化范围包括核心算子、通信与内存管理、推理流程和任务调度。帖文称该系统已承接 DeepSeek V4.1 Flash 的大规模线上流量，并在升腾 950DT-PC16 UBL128 机型上，以平均 98K Tokens 输入实现 P50 首字时延 277 ms、单流输出速度 138 Tokens/s。帖文还给出按闲时价格折算的单卡每小时 118 元收入，但这些部署与性能数据均来自该帖，尚未经过独立验证。

telegram · zaihuapd · 12月1日 12:34

**「背景」** DeepInfer 是 DeepSeek 面向自家模型的高性能推理框架；Horizon 2026 年 10 月 21 日的日报曾记录其 GitHub 仓库上线，但当时没有文档、版本号或基准数据，硬件兼容清单与性能均无法核实。更早，Horizon 2026 年 6 月 10 日的日报提到 SemiAnalysis 对 DeepSeekV4 在升腾 950DT 等多平台上的推理优化追踪，说明升腾已被纳入其推理性能优化范围。

**「部署影响」** 对计划在升腾上部署 DeepSeek-V4.1-Flash 的团队来说，DeepInfer 已在 GitHub 开源，README 列出的支持范围包括升腾 950 NPU（aarch64 主机）和 NVIDIA SM100，选型时需据此核对硬件与主机架构。相关梳理还指出，官方 Q&amp;A 披露有三个组件未开源，因此不能把 DeepInfer 当作开箱即用的完整生产栈，部署前应确认这些组件的替代或获取方式。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://newsletter.semianalysis.com/p/deepseekv4-16t-day-0-to-day-43-performance">2026-06-10 — DeepSeekV4 在 26 天内实现 100 倍推理加速</a></li>
<li><a href="https://github.com/deepseek-ai/DeepInfer">2026-10-21 — DeepSeek 上线 DeepInfer 推理框架仓库，细节与基准尚未披露</a></li>
<li><a href="https://www.cnblogs.com/vibecodinghuanzhe/p/23843406">刚刚，DeepSeek 开源生产级升腾推理代码：DeepInfer 是什么、怎么部署...</a></li>

</ul>
</details>

**标签**: `#DeepSeek`, `#Huawei Ascend`, `#LLM inference`, `#open source`, `#AI infrastructure`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [Pinterest 如何用 LLM 蒸馏构建多语言搜索相关性](https://blog.bytebytego.com/p/how-pinterest-built-llm-powered-search) ⭐️ 6.0/10

rss · ByteByteGo · 12月1日 16:30

**「背景」** 在 Pinterest 搜索中，用户用几个词表达意图，平台既要判断候选 Pin 是否满足这个意图，又要决定排序。参与度预估回答的是“用户会不会互动”，相关性回答的是“内容是否对得上查询”，二者不能互相替代；但直接在线上对每个「查询-Pin」对跑大模型，计算成本和延迟都难以承受。

**「方案」** 这篇由 ByteByteGo 转述的公开材料介绍了 Pinterest 的做法：先用人工标注把相关性分成 L5 到 L1 五档，作为多分类任务的基准。为了让模型看懂以图片为主的内容，Pinterest 把 Pin 标题与描述、外链网页文本、BLIP 生成的合成图像描述、用户收藏夹标题，以及历史上高互动查询词拼成一段文本，与查询一起送入 cross-encoder 教师模型联合编码，再用交叉熵在人工样本上微调。教师模型离线运行，产出带概率分布的软标签；这些软标签覆盖了来自数十亿行搜索日志的样本，使知识蒸馏与半监督学习结合，并借多语言教师模型扩展到不同国家和语言。学生模型是轻量的前馈网络，输入查询侧特征（含 SearchSAGE 查询嵌入）、Pin 侧特征（PinSAGE、视觉与 SearchSAGE 嵌入）以及查询-Pin 关系特征（文本匹配分、BM25、历史互动率），在线快速输出五档分数并参与最终排序。训练成本则靠 QLoRA、混合精度和梯度检查点压低。报告的结果显示：固定其他条件时，SearchSAGE 基线准确率为 50.3%，Llama-3-8B 教师达到 60.2%；只用合成图像描述为 45.7%，加入全部文本特征后升至 58%；约 30 万人工标签训练的学生为 48.4%，换成 3000 万条教师标签后升至 54.8%。线上 A/B 实验中 nDCG@20 提升 2.18%，搜索完成率在美国提升 0.7%、非美国提升 2.0%，并在美、德、法、英的人工相关性评估中有改善。不过原文标题所说的 20 种语言，主要只体现在多语言教师与多国评估上，缺少实验细节；作者也提示学生模型可能依赖历史互动率这一教师看不到的捷径。

**「启示」** 作者的结论是：让强模型离线生产监督信号、让轻量模型在线复现判断，是把相关性建模扩展到海量查询与多语言场景的可行路径；但其收益数字来自二手转述，语言覆盖与潜在特征捷径仍需更细的证据支撑。

**标签**: `#LLM search`, `#knowledge distillation`, `#search relevance`, `#learning-to-rank`, `#Pinterest`

---

<a id="item-tech-blog-2"></a>
### [NVIDIA 太空计算平台：轨道数据中心与地理空间智能体](https://developer.nvidia.com/blog/nvidia-space-computing-platform-expands-computing-in-orbit-and-accelerates-geospatial-agents/) ⭐️ 4.0/10

rss · NVIDIA CUDA Technical Blog · 12月1日 19:40

**「背景」** 卫星星座持续产生海量影像和雷达数据，而地面下行与处理能力有限；NVIDIA 因而提出把加速计算和 AI 智能体直接放到轨道上，以缩短从采集到洞察的时间。

**「方案」** NVIDIA Space Computing 是覆盖轨道与地面的全栈平台。硬件核心 Kyber Galaxy 计划把 Vera Rubin NVL72 级算力做成适应发射和低轨环境的系统：用无缆 NVLink 中板连接 18 个计算刀片和 9 个交换刀片，官方称其质量和体积约为地面同类系统的三分之一，单星 NVFP4 推理性能最高 3.6 exaflops、为 H100 的 900 倍；它依靠晨昏太阳同步轨道近乎连续的日照和辐射散热，降低对地面式供电与制冷的依赖。软件侧 GeoNeMo 是开放工具包，整合 cuGeo 的栅格、矢量和投影 GPU 处理、cuRF 的雷达与 SAR 成像、cuVS 的嵌入检索及 Little Engine 模型训练，让智能体按需获得地理空间技能。NVIDIA 称早期测试中 SpatialBench 比 x86 CPU 快至 17 倍、SAR 反投影快至 32 倍，但未说明测试方法，也无独立验证。Planet Labs 正在用 GeoNeMo 构建地面影像处理和超分辨率管线，其 Pelican 卫星载 Jetson AGX Orin，下一代 Owl 计划采用 Jetson Thor。

**「启示」** 文章的结论是：NVIDIA 正以“在轨数据中心＋地理空间智能体”把计算推向数据源头，试图同时缓解地面算力瓶颈和卫星数据时效问题；但关键性能、发射经济性和空间可靠性目前多是厂商前瞻性指标，仍需独立验证。

**标签**: `#orbital data centers`, `#geospatial AI`, `#GPU acceleration`, `#space-qualified computing`, `#NVIDIA GeoNeMo`

---

<a id="item-tech-blog-3"></a>
### [NVIDIA Aerial Sense：四级蜂窝网络感知平台](https://developer.nvidia.com/blog/nvidia-aerial-sense-unlocking-high-fidelity-sensing-in-cellular-networks/) ⭐️ 4.0/10

rss · NVIDIA CUDA Technical Blog · 12月1日 19:00

**「背景」** 蜂窝网络本就持续收发无线信号，这些信号经车辆、建筑等反射后，可被 ISAC（通信感知一体化）用于目标检测与跟踪，从而让 5G 基础设施兼做传感器、减少对专用硬件的依赖。但要把这一想法变成应用，开发者需要可编程的射频数据接口、感知算法和可重复的评估手段。

**「方案」** NVIDIA Aerial Sense 被定位为 AI Aerial 组合中的开放可编程平台，提供 UE、DU、多模态和 RU 四个切入层级。UE 侧用 CUDA 加速软件 UE 配合 OAI 上层，通过 uApp 暴露下行 IQ 与遥测；该实现已在 DGX Spark、Jetson Thor/Orin 加 USRP 上测试，处于早期访问、计划 2027 年初公开，Highway 9 用它演示机器人依据干扰测量触发 ICIC。DU 侧 dApp 经 E3 获取 85 路以上 RAN 数据流，可做距离-多普勒处理、定位和 AI 杂波抑制；E3 Agent 支持离线测试，Aerial、OAI、OCUDU 共享同一 E3 设计。作者报告 GPU 距离-多普勒在 DGX Spark 约 2.4 ms、较 CPU 快 11 倍，GH200 约 1.6 ms、快 17 倍；NeuralMTI 仿真中检测准确率平均提升 41.2%、误检减少 60.7%、杂波功率低 85 倍。多模态参考设计尚未推出，RU 级原始 IQ 工具计划 2027 年发布；平台另提供 Hugging Face 数据集、AODT 数字孪生与 Sionna RT 笔记本。上述指标均为厂商自报，未披露基线与方法细节。

**「启示」** Aerial Sense 的价值在于把射频数据、GPU 处理和 AI 算法接入同一可编程栈，让开发者在现网部署前探索 ISAC；但多数能力仍处早期或规划阶段，厂商自报指标也缺少可复现验证，离生产级定论尚远。

**标签**: `#ISAC`, `#AI-RAN`, `#5G sensing`, `#GPU signal processing`, `#NVIDIA Aerial`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [沃伦·巴菲特去世，享年 96 岁](https://www.cnbc.com/2026/12/01/warren-buffett-dies-at-age-96.html) ⭐️ 8.0/10

伯克希尔-哈撒韦宣布，前董事长兼首席执行官沃伦·巴菲特于周二去世，享年 96 岁。公司称，他执掌伯克希尔约六十年间实现了接近 20%的年化复合回报，约为同期标普 500 指数回报的两倍。

rss · CNBC Finance · 12月1日 23:33

**「背景」** 巴菲特已在 2025 年底卸任首席执行官，由格雷格·阿贝尔接任；今年 9 月他又卸任董事长、转任名誉董事长，董事长一职由其子霍华德·巴菲特接任，因此公司的管理层交接在他去世前已完成。按公司公布的数据，伯克希尔周二收盘市值约 1.2 万亿美元，并在 2024 年 8 月成为首家市值突破 1 万亿美元的非科技公司。

**标签**: `#Berkshire Hathaway`, `#Warren Buffett`, `#executive succession`, `#investing`, `#philanthropy`

---

<a id="item-finance-news-2"></a>
### [Nscale 与腾讯、字节跳动签算力租约，FT 估算约 30 亿美元](https://www.ft.com/content/29cbb76b-4482-4515-913b-3f0fb090f20f) ⭐️ 8.0/10

英国算力租赁商 Nscale 据报与腾讯和字节跳动签署未公开的 AI 算力租约，容量至少 30MW；《金融时报》估算价值约 30 亿美元，其中腾讯在其印尼站点获得 6,000 张 Nvidia GB300 芯片，计划 2027 年初交付。美国 11 月 19 日生效的新规要求向中国客户出租芯片算力须申请许可证，这批租约已进入审查范围。

telegram · zaihuapd · 12月1日 09:18

**「背景」** 美国商务部工业与安全局（BIS）一项临时最终规则已于 2026 年 11 月 19 日生效，把先进芯片出口管制扩大到“远程访问”，也就是向中国客户出租美国先进算力的交易同样需要申请许可证，且不设过渡期，这批租约因此进入审查。

**「影响」** 这批租约被纳入美国许可证审查，直接关系到腾讯印尼站点初始 24MW 容量中约一半的部署能否按期落地，也让 Nvidia 投资的 Nscale 在筹备上市之际面对中国业务的不确定性。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.cnbc.com/2026/11/26/neoclouds-nvidia-china-ai.html">Nvidia chip buyers told to rule out Chinese renters to ... - CNBC</a></li>
<li><a href="https://www.mayerbrown.com/en/insights/publications/2026/11/bis-extends-chip-controls-to-remote-access-and-tightens-license-requirements">BIS Extends Chip Controls to Remote Access and Tightens ...</a></li>
<li><a href="https://www.ft.com/content/29cbb76b-4482-4515-913b-3f0fb090f20f?syn-25a6b1a6=1">Nscale ’s Chinese AI deals face scrutiny amid new US chip controls</a></li>
<li><a href="https://cryptobriefing.com/nscale-bytedance-deal-us-chip-curbs/">Nscale &#x27;s ByteDance GPU deal draws scrutiny over US chip curbs</a></li>

</ul>
</details>

**标签**: `#AI compute`, `#Nscale`, `#Tencent`, `#ByteDance`, `#US export controls`

---