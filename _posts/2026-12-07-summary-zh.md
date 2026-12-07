---
layout: default
title: "Horizon Summary: 2026-12-07 (ZH)"
date: 2026-12-07
lang: zh
---

{% raw %}
> 从 31 条内容中筛选出 5 条重要资讯。

---

**科技新闻**
1. [腾讯 HyMath：Hy4 与 HyProver 解出 65/140 道开放数学基准题](#item-tech-news-1) ⭐️ 8.0/10
2. [DeepMind 开源 Formal Papers：近 2.8 万篇论文的 Lean 4 形式化](#item-tech-news-2) ⭐️ 8.0/10
3. [ecdlp.live 挑战引发破解成本讨论](#item-tech-news-3) ⭐️ 7.0/10
4. [Datasette Apps：在 Datasette 内运行沙箱化 HTML+JS 应用](#item-tech-news-4) ⭐️ 7.0/10
5. [NSA 拟限制 AI 密码学研究，谷歌等暂停相关项目](#item-tech-news-5) ⭐️ 7.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [腾讯 HyMath：Hy4 与 HyProver 解出 65/140 道开放数学基准题](https://hy.tencent.ai/research/hymath?langVersion=en) ⭐️ 8.0/10

腾讯 HyMath 的研究页面称，Hy4 与 HyProver 在 140 道开放数学基准题中解出 65 道：其中 52 道由单独的 Hy4 完成，另有 13 道在 Hy4 搭配多智能体定理证明系统 HyProver 后完成。该结果来自团队自报的基准测试，并非独立复现；它反映的是模型与证明工具链在固定题集上的表现，不能直接外推为对任意未解数学问题的能力。

hackernews · iamjs · 12月6日 16:04 · [社区讨论](https://news.ycombinator.com/item?id=50784883)

**「背景」** Hy4 是腾讯混元此前开源的大模型系列：Horizon 2026 年 8 月 29 日的日报曾报道，Hy4 preview 总参数 770B、激活 49B，支持 1M token 上下文，并已在腾讯云、GitHub、HuggingFace、ModelScope、OpenRouter 等渠道上线；11 月 17 日的日报则报道了主打低成本的 Hy4 flash，它是总参数 224B、激活 12B 的多模态 MoE 模型。此次 HyMath 报告把同系列模型（评论中提到 Hy4 为 800B 参数、50B 激活）与多智能体定理证明系统 HyProver 组合起来，在 140 道开放数学基准题上评估解题能力，宣传口径仍属厂商自报结果。

**「影响」** 对使用 Lean 等证明助手的研究团队而言，这一对比的关键在工具链：同一 Hy4 加入 HyProver 后多解出 13 题，因此评估数学 AI 时应同时记录单模型成绩与证明器或搜索组件带来的增量，并核对题目筛选和计算预算。

**「社区讨论」** 评论者对结果的解读存在分歧：lsb 认为 Hy4 在较低的 Artificial Analysis Intelligence 指数下仍取得这些结果很难得，并称 Hy4 为 800B 参数、50B 激活；coffinbirth 则认为真正关键的是 Lean 提供的试错反馈循环和可投入的 token 预算，而非模型本身。buildbot 还报告在 AutoFormBench 的 74 题子集上，Hy4-Flash 的 Lean 形式化成绩为 32%，低于 Astra 6.2 的 74% 和 6.0 的 63%。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://mp.weixin.qq.com/s/5yBbf-ctYziM5r0i6Y17lA">2026-11-17 — 腾讯混元发布 Hy4 flash，主打低成本日常任务</a></li>
<li><a href="https://mp.weixin.qq.com/s/ymr3X878B8oa2XP15CH8TQ">2026-08-29 — 腾讯开源 Hy4 preview 发布，盲测小胜 GLM-5.3 与 Kimi K3</a></li>

</ul>
</details>

**标签**: `#AI for mathematics`, `#open-source LLMs`, `#theorem proving`, `#Lean`, `#multi-agent systems`

---

<a id="item-tech-news-2"></a>
### [DeepMind 开源 Formal Papers：近 2.8 万篇论文的 Lean 4 形式化](https://github.com/google-deepmind/formal-papers) ⭐️ 8.0/10

谷歌 DeepMind 已在 GitHub 开源 Formal Papers，收录由 AI 自主生成、经 Lean 4 内核检查的数学与计算机科学论文形式化版本，共分布在 43 个仓库中，初始版本覆盖近 2.8 万篇论文。项目将 1,109 篇论文标注为“关键结论被证伪”，但 DeepMind 预计这些标注中可能存在错误，定理表述也可能偏离原论文，因此这些标签不能直接视为对原论文结论的独立推翻。

telegram · zaihuapd · 12月7日 00:19

**「背景：Lean 4 与 DeepMind 的形式化验证路线」** Lean 4 是交互式定理证明器，定理及其证明需写成能由内核逐步检查的代码，因此“通过内核检查”只说明证明在逻辑上成立，是否忠实于原论文仍取决于定理陈述本身。Horizon 2026 年 11 月 11 日的日报曾报道 DeepMind 介绍 AlphaProof Code——一个面向软件形式化验证的 AI 证明代理，但当时没有版本、可用范围和独立评测等信息，只能算发布方介绍。此次开源的 Formal Papers 转而处理既有论文，公开的是由 AI 自主生成、经 Lean 4 内核检查的形式化语料，而非新的证明代理。

**「影响」** 对使用该语料的研究者而言，1,109 条“被证伪”记录更适合作为待复核线索：在引用或据此判定原论文错误前，需要检查形式化定理是否忠实对应原文表述。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://deepmind.google/blog/introducing-alphaproof-code/">2026-11-11 — DeepMind 介绍 AlphaProof Code：AI 软件形式化验证代理</a></li>

</ul>
</details>

**标签**: `#Lean 4`, `#formal verification`, `#AI for mathematics`, `#DeepMind`, `#open source`

---

<a id="item-tech-news-3"></a>
### [ecdlp.live 挑战引发破解成本讨论](https://ecdlp.live/) ⭐️ 7.0/10

一个名为 ecdlp.live 的站点把椭圆曲线离散对数（ECDLP）攻击做成挑战或演示，并在 Hacker News 上引发关于模型曲线与生产曲线安全边界的讨论。现有材料没有给出该站点的具体规则、曲线参数、排行榜或奖励机制，也没有证据表明任何广泛部署的椭圆曲线密码已被实际破解。评论者讨论的核心是：玩具或模型曲线可以用 Python 演示攻击，而针对 P-256 等生产曲线的利用成本仍被估算在七到八位数美元，这属于评论者判断，未经独立验证。

hackernews · grittygrease · 12月6日 17:44 · [社区讨论](https://news.ycombinator.com/item?id=50785772)

**「背景」** 椭圆曲线密码的安全性通常以“比特”衡量，所谓破解曲线就是求解椭圆曲线离散对数问题；模型曲线常被用来展示攻击成本如何随参数变化，而生产曲线的安全裕度要高得多。2026 年 12 月 6 日，以太坊基金会发布警告称 BN254 应被视为不安全，且这一判断适用于经典（非量子）攻击者；相关报道还提到，Tornado Cash 用户被敦促提取约 4.9 亿美元资金。

**「对实际部署的影响」** 这项挑战主要影响的是“模型曲线”与生产曲线之间的区分：NIST 资料给出的 P-256 安全强度约为 128 位，而评论者 tptacek 估算，即便只是针对约 80 位安全强度的目标做一次带排行榜的公开演示，成本也达八位数美元量级，借助 AI 或可降到七位数，因此以这种方式演示破解 P-256 在短期内不可行，使用 P-256 等标准曲线的系统无需据此调整部署。讨论中 NelsonMinar 还提到 BN254 已被用于生产环境、并称以太坊基金会已就其安全性发出提醒；使用配对友好曲线（如部分零知识证明系统）的团队应单独跟踪该类曲线的安全公告。

**「社区讨论」** tptacek 推测该站点意在展示用 Python 攻击玩具或模型曲线的成本梯度，并称对 P-256 的实际利用即便有 AI 辅助也仍是七位数美元级别；NelsonMinar 则提到 BN254 已在生产中以约 2^100 的工作因子使用，并引用以太坊基金会博客称其安全性受到质疑。另有评论者抱怨页面把 2^126 的排版读起来像 2^1 26，并称原以为挑战能靠手算完成。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://blog.ethereum.org/2026/12/06/bn254-security-warning">A security warning about the BN 254 curve | Ethereum Foundation ...</a></li>
<li><a href="https://decrypt.co/384656/tornado-cash-users-told-to-calmly-withdraw-as-ethereum-foundation-flags-bn254-flaw">Tornado Cash Users Told to &#x27;Calmly&#x27; Withdraw Funds as Ethereum ...</a></li>
<li><a href="https://www.gncrypto.news/news/ethereum-foundation-urges-tornado-cash-users-to-withdraw-490-million/">Ethereum Foundation Urges Tornado Cash Users to Withdraw $490M</a></li>
<li><a href="https://news.ycombinator.com/item?id=50785772">How fast can you break an elliptic curve ? | Hacker News</a></li>
<li><a href="https://csrc.nist.gov/csrc/media/events/workshop-on-elliptic-curve-cryptography-standards/documents/papers/session6-adalier-mehmet.pdf">Efficient and Secure ECC Implementation of Curve P - 256</a></li>

</ul>
</details>

**标签**: `#elliptic-curve cryptography`, `#cryptanalysis`, `#ECD LP`, `#security`, `#Hacker News`

---

<a id="item-tech-news-4"></a>
### [Datasette Apps：在 Datasette 内运行沙箱化 HTML+JS 应用](https://simonwillison.net/2026/Dec/6/datasette-apps/) ⭐️ 7.0/10

Simon Willison 在 Datasette Advent 第 6 天介绍了 Datasette Apps 插件，它让 HTML+JavaScript 应用运行在 Datasette 内部，并在沙箱中以受控方式对已附加数据库执行查询。演示中，他用 iNaturalist 鹈鹕观测数据搭建了一个自定义仪表盘。该条目主要提供视频演示和 datasette-apps README 入口，未给出版本号、兼容范围或独立的安全评估结果。

rss · Simon Willison · 12月6日 21:40

**「背景」** Datasette 通过插件扩展功能，Datasette Apps 便是其中一个插件：它把 HTML+JavaScript 应用放进沙箱，只授予其运行受控数据库查询的权限，而不是让应用直接访问附加数据库。Horizon 11 月 18 日的日报曾报道 Datasette Lite 的完整重写版借助 service workers 与 Pyodide 把整个 Datasette 服务端搬进浏览器；这次的方向相反，应用本身运行在 Datasette 内部提供的沙箱里，再通过受控查询读取数据。

**「影响」** 对需要为特定数据集构建轻量交互前端的 Datasette 用户，这提供了一条在应用内实现的路径；采用前应核对沙箱允许的查询范围及 README 中的配置要求。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://simonwillison.net/2026/Nov/17/datasette-lite/">2026-11-18 — Datasette Lite 重写为浏览器内完整 Datasette 应用</a></li>

</ul>
</details>

**标签**: `#datasette`, `#sandboxing`, `#javascript`, `#data-apps`, `#plugins`

---

<a id="item-tech-news-5"></a>
### [NSA 拟限制 AI 密码学研究，谷歌等暂停相关项目](https://www.reuters.com/world/us-nsa-weighing-restrictions-ai-powered-cryptography-work-2026-12-06/) ⭐️ 7.0/10

据路透社援引两名知情人士报道，美国国家安全局（NSA）正考虑限制 AI 公司的密码学研究，措施包括要求研究人员持有安全许可，并让 NSA 优先查看 AI 破解密码的重大发现。谷歌、OpenAI 和 Anthropic 已应 NSA 要求暂停此类研究。报道称，若安全许可要求实施，这将是 1990 年代以来美国最严格的密码技术限制；OpenAI 和 Anthropic 周六表示，放缓正当研究无法阻止对手取得类似发现。

telegram · zaihuapd · 12月7日 01:24

**「背景」** 相关讨论发生在密码学敏感度上升的背景下：12 月 5 日的日报提到一篇未经证实的文章，追问 AI 是否独立重现了 NSA 可能自 2015 年就已掌握的椭圆曲线攻击；12 月 3 日的日报则记录 NSA 公开建议各组织立即启动后量子密码迁移。前者仍缺乏可核对的正文与技术细节，后者属于迁移规划信号，两者都不构成对当前限制举措的独立确认。

**「影响」** 若安全许可要求落地，参与相关 AI 密码学研究的的人员范围、企业研究流程和成果发布安排都可能受到限制；谷歌、OpenAI 和 Anthropic 当前暂停相关工作，已使这类研究短期内出现中断。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://an.dywa.ng/ecc.html">2026-12-05 — AI 是否独立重现了 NSA 自 2015 年已知的椭圆曲线攻击？</a></li>
<li><a href="https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation/">2026-12-03 — NSA 建议立即启动后量子密码迁移</a></li>

</ul>
</details>

**标签**: `#AI policy`, `#cryptography`, `#NSA`, `#research restrictions`, `#AI security`

---
{% endraw %}
