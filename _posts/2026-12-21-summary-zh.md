---
layout: default
title: "Horizon Summary: 2026-12-21 (ZH)"
date: 2026-12-21
lang: zh
---

{% raw %}
> 从 27 条内容中筛选出 9 条重要资讯。

---

**科技新闻**
1. [Linux 7.4 内核发布：近 2.4 万次提交，sched-ext 支持惰性抢占与代理执行](#item-tech-news-1) ⭐️ 9.0/10
2. [Gemini 聊天标题经实时流跨账号泄露](#item-tech-news-2) ⭐️ 8.0/10
3. [TypeScript Content Mapper API：非 TS 内容的类型化映射](#item-tech-news-3) ⭐️ 8.0/10
4. [Emby 字幕转换接口曝未授权参数注入，可致 RCE](#item-tech-news-4) ⭐️ 8.0/10
5. [Datasette Lite 封装为 npm Web Component](#item-tech-news-5) ⭐️ 7.0/10
6. [OpenAI 介绍 ChatGPT「智能 UI」专属界面](#item-tech-news-6) ⭐️ 7.0/10
7. [国安部披露 Optimizely 漏洞致 178 家机构官网遭恶意代码注入](#item-tech-news-7) ⭐️ 7.0/10
8. [OpenAI 研究：用户常不清楚 Codex 智能体做了什么](#item-tech-news-8) ⭐️ 7.0/10

**科技博客**
1. [内蒙古 34GW 数据中心：承诺与落地之差](#item-tech-blog-1) ⭐️ 7.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [Linux 7.4 内核发布：近 2.4 万次提交，sched-ext 支持惰性抢占与代理执行](https://lwn.net/Articles/1115143/) ⭐️ 9.0/10

Linus Torvalds 已发布 Linux 7.4 内核，发布最后一周提交量很大，整体创下多项纪录：包含近 2.4 万个非合并变更集，来自近 3500 名贡献者，其中超过 1000 人是首次贡献者。此次版本为 sched-ext 调度器加入惰性抢占（lazy preemption）和代理执行（proxy execution）支持，并引入基于 steal time 的虚拟机调度 governor、BPF 循环验证改进、TCP ROCCET 拥塞控制算法以及新的 close\_range\(\) 选项，同时包含大量修复。

rss · LWN.net · 12月20日 21:16

**「背景」** Horizon 10 月 19 日日报曾报道 Linux 7.3 发布，并提到 7.4 的合并窗口于次日开启；当时 Torvalds 表示自己正值年度家庭休假，合并节奏会在一段时间内不太常规。此次 7.4 发布即为该合并窗口的收尾。

**「影响」** 对于发行版维护者和 sched-ext 开发者，7.4 引入了可被调度器使用的惰性抢占、代理执行以及基于 steal time 的虚拟机调度 governor，升级时需要针对调度策略和虚拟化工作负载进行验证；BPF 循环验证与 close\_range\(\) 选项的变化也可能影响依赖这些接口的用户态工具和程序。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lwn.net/Articles/1101143/">2026-10-19 — Linux 7.3 内核发布：逾 1.8 万次提交，7.4 合并窗口开启</a></li>

</ul>
</details>

**标签**: `#linux-kernel`, `#kernel-release`, `#sched-ext`, `#bpf`, `#virtualization`

---

<a id="item-tech-news-2"></a>
### [Gemini 聊天标题经实时流跨账号泄露](https://paul.koeck.dev/writeups/gemini-chat-titles) ⭐️ 8.0/10

一份公开的安全调查报告显示，使用 Gemini 的用户其会话标题曾出现在一个实时信息流中，并可被其他用户看到。问题涉及聊天标题这类元数据，报告方给出的修复周期约为 70 天。

hackernews · sdko · 12月20日 19:52 · [社区讨论](https://news.ycombinator.com/item?id=50980867)

**「背景」** 据搜索结果，研究员 Paul Koeck 在 12 月 20 日发布的报告中将问题指向 Gemini 的任务更新（task-update）流；时间线显示 Google 于 11 月 19 日将问题标记为已修复，Koeck 于 11 月 28 日复测确认。上述时间线来自报告者一方和搜索索引，并非独立审计结论。

**「影响」** 在该问题修复前，把客户名、项目代号或内部系统名写入 Gemini 会话标题的用户和组织，应把标题视为可能已被其他账号看到的元数据。企业用户还需要确认暴露范围是否仅限于个人 Google 账号，还是也涉及 Workspace 或 Cloud 环境，再决定是否进行内部通报。

**「社区讨论」** 多名评论者批评 70 天才完成修复不可接受，并质疑 Google 的框架、审查流程与 AI 工具为何没有更早发现跨账号的数据暴露。另有评论者追问影响范围是否仅限个人 @gmail.com 账号、是否波及企业 VPC 或 Cloud 组织，并认为 31,337 美元赏金相对于该问题的潜在公关风险偏低。

<details><summary>参考链接</summary>
<ul>
<li>How I Got a Live Feed of Everyone’s Gemini Chat Titles | Paul Koeck</li>
<li>Gemini chat titles leaked across accounts through Punctual task updates | LavX News</li>
<li>Gemini update feed sent other users&#x27; chat titles to signed-out... | Pivot News</li>

</ul>
</details>

**标签**: `#security`, `#privacy`, `#Google Gemini`, `#bug bounty`, `#AI systems`

---

<a id="item-tech-news-3"></a>
### [TypeScript Content Mapper API：非 TS 内容的类型化映射](https://colinhacks.com/essays/typescript-content-mappers) ⭐️ 8.0/10

TypeScript 的 Content Mapper API 让 SQL、GraphQL、JSON、XML 等非 TypeScript 内容可以映射为带类型的 TypeScript；Colin McDonnell 撰文认为，这会对开发者工具和 ORM 设计产生重要影响。文章的核心论点是，把外部内容纳入 TypeScript 的类型与工具链，可以减少这些格式与 TypeScript 代码之间的类型断层。需要区分的是，这是对一项新兴 API 潜力的论证，并非已展示成熟生态或独立实测结果的发布公告。

hackernews · colinmcd · 12月20日 07:48 · [社区讨论](https://news.ycombinator.com/item?id=50974454)

**「背景」** 在 Content Mappers 出现前，tsc 直接理解的是 TypeScript/JavaScript 与声明文件，SQL、GraphQL、Vue 等文件通常要另生成声明或依赖外部插件才能参与检查。检索到的报道称，TypeScript 7.1 已于 12 月 17 日稳定，并把 Content Mappers 作为内置于 tsc 的一方插件机制，使 .sql、.graphql、.vue 等文件可通过 JSON-RPC 接受类型检查。

**「影响」** 对使用 SQL、GraphQL 等格式的团队，直接后果是这些内容可以在 TypeScript 的类型系统中被检查，减少为每个外部格式手写声明或单独运行生成器的需要；ORM 也可能更多承担运行时执行和迁移，而不是类型映射。前提是映射器能准确覆盖所用语法，并与相应格式的版本保持同步。

**「社区讨论」** 评论者把这一方向与 Java 的 Manifold 类比，认为严格类型可为 AI 提供现成的验证回路，并认为 SQL 映射会让许多 ORM 变得不必要。也有评论质疑全局共享类型，引用 Rich Hickey 的观点主张类型应按具体上下文定义，另有人对工具最终主要供 AI 使用表达了复杂感受。

<details><summary>参考链接</summary>
<ul>
<li>TypeScript&#x27;s new Content Mapper API is a big deal</li>
<li>TypeScript 7.1 ships Content Mappers for .sql, .vue, and .graphql imports | LavX News</li>
<li>TypeScript 7.1 content mappers: tsc reads .sql, .graphql, .vue - Sulat AI &amp; Tech News</li>

</ul>
</details>

**标签**: `#TypeScript`, `#Compiler API`, `#Type Systems`, `#Developer Tooling`, `#SQL/ORM`

---

<a id="item-tech-news-4"></a>
### [Emby 字幕转换接口曝未授权参数注入，可致 RCE](http://4.10.2.0/) ⭐️ 8.0/10

GitHub 安全通告披露，Emby Server 的未授权字幕转换接口存在参数注入漏洞，攻击者可通过特制请求向 ffmpeg 注入参数。通告称，该问题还可影响内置 AC-4 解码器，造成堆越界写，并进一步实现任意文件写入或控制流劫持。在 Emby Server 4.10.2.0 上已验证一条无需凭据的确定性利用链：创建或截断服务用户可写路径下的文件，通过重置配置进入启动向导并取得管理员权限，最终以服务用户身份执行代码；任何可访问 HTTP 端口的部署均受影响。

telegram · zaihuapd · 12月20日 11:18

**「背景」** Emby Server 的字幕转换功能会调用 ffmpeg 处理字幕；如果未授权接口没有隔离传入参数，攻击者就能把请求内容变成 ffmpeg 的命令行选项。参数注入本身不直接等于代码执行，还需要与解码器内存破坏等后续环节结合，才能形成通告所述的完整利用链。

**「影响」** 对外网开放 HTTP 端口的 Emby 部署无需账户即可触发该链路，并可能以服务账户权限写入文件或执行代码；由于来源未提及修复版本或缓解措施，应优先限制该端口的公网可达性并关注后续更新。

**标签**: `#security vulnerability`, `#remote code execution`, `#Emby Server`, `#ffmpeg`, `#parameter injection`

---

<a id="item-tech-news-5"></a>
### [Datasette Lite 封装为 npm Web Component](https://simonwillison.net/2026/Dec/20/datasette-lite-web-component/) ⭐️ 7.0/10

Simon Willison 发布了 datasette-lite npm 包，把完全在浏览器中借助 Pyodide 和 WebAssembly 运行的 Datasette Lite 封装为可复用的 Web Component。该组件既可通过 npm 安装，也可直接从 CDN 加载。配套的配置工具提供界面和可复制的 HTML 片段，用户可将其放入应用中，从 UNPKG 加载组件并展示自己的数据。此前在自有网站上自托管 Datasette Lite 的流程既缺乏文档，又较为繁琐。

rss · Simon Willison · 12月20日 22:50

**「背景」** Horizon 11 月 18 日的日报曾报道，Datasette Lite 已重写为借助 Service Worker 与 Pyodide 在浏览器中运行完整 Datasette 服务端应用的版本，并可通过 URL 参数加载 SQLite 数据库、CSV、JSON、SQL 脚本以及 PyPI 上的插件。此次发布进一步解决的是如何把这一浏览器内应用部署到自有网站并嵌入页面。

**「影响」** 对于希望在文章或应用中嵌入交互式数据界面的开发者，配置工具生成的 HTML 片段可直接从 UNPKG 加载组件，无需再自行摸索未文档化的自托管流程。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://simonwillison.net/2026/Nov/17/datasette-lite/">2026-11-18 — Datasette Lite 重写为浏览器内完整 Datasette 应用</a></li>

</ul>
</details>

**标签**: `#Datasette`, `#Web Components`, `#WebAssembly`, `#Pyodide`, `#Open Source`

---

<a id="item-tech-news-6"></a>
### [OpenAI 介绍 ChatGPT「智能 UI」专属界面](https://openai.com/index/how-we-built-intelligent-ui/) ⭐️ 7.0/10

OpenAI 发文介绍 ChatGPT 的 Intelligent UI（智能 UI）：模型不再只以文本作答，而是为每个回答生成专属界面，例如用图示解释难懂概念，或搭建帮助用户完成任务的工具。OpenAI 称这些界面会根据用户和当前任务个性化生成，用户可通过文字、语音或触控进行交互。所给材料未说明该功能的具体版本、上线范围、可用地区或性能数据。

telegram · zaihuapd · 12月20日 00:01

**「背景」** Horizon 2026 年 10 月 8 日日报曾报道，OpenAI 宣布 GPT-6 与 Intelligent UI，但当时提供的来源没有正文，无法确认具体版本、可用地区、定价或上线时间。此次 OpenAI 的技术介绍页称，该系统采用新的响应格式、服务端编译器、客户端运行时和各平台原生渲染器。

**「影响」** 对 ChatGPT 用户而言，若该界面按文章描述开放，交互可能从阅读连续文本转为操作针对当前任务生成的图表或工具，并可用语音或触控完成同一任务；但材料没有公布适用套餐、地区或 API，开发者和企业目前无法据此判断集成与部署时间。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://openai.com/index/gpt-6-for-everyone/">2026-10-08 — OpenAI 宣布 GPT-6 与 Intelligent UI</a></li>
<li><a href="https://openai.com/index/how-we-built-intelligent-ui/">How we built Intelligent UI in ChatGPT | OpenAI</a></li>

</ul>
</details>

**标签**: `#generative UI`, `#ChatGPT`, `#OpenAI`, `#human-computer interaction`

---

<a id="item-tech-news-7"></a>
### [国安部披露 Optimizely 漏洞致 178 家机构官网遭恶意代码注入](https://mp.weixin.qq.com/s/Bmow0vF0ZcqGOUW_AewdVA) ⭐️ 7.0/10

中国国家安全部披露，攻击者利用网站优化平台 Optimizely 的漏洞，借助其官方 CDN 随正常资源下发恶意脚本，在 BBC、CNN、汇丰银行、Zoom、宜家等 178 家机构的官网注入恶意代码，受害网站自身服务器并未被攻破。国安部称，事发当日恶意载荷被改写 26 次；链上记录显示攻击者钱包已收到多笔加密货币，但有多少银行卡号和登录凭据流向攻击者服务器仍不清楚。现有信息来自社交平台上的二手摘要，未提供漏洞细节、攻击时间或修复状态。

telegram · zaihuapd · 12月20日 03:02

**「背景」** Optimizely 是常用于 A/B 测试和页面优化的第三方脚本平台，机构网站一般从 Optimizely 的 CDN 加载相关脚本；一旦该渠道被篡改，恶意代码就能在访客浏览器中借助该机构页面的执行环境运行，而无需入侵机构服务器。安全研究者 Scott Helme 的 Report URI 团队据称在检查 1,611 个 Optimizely 脚本后发现 188 个受感染片段、涉及 178 家机构，另有报道称 Optimizely 已修复注册流程中的漏洞。

**「影响」** 对受影响机构而言，服务器未被攻破并不意味着访客安全：据报道，被劫持的脚本被用于投放支付卡盗刷代码和针对 iOS 设备的利用工具包，因此依赖第三方 CDN 脚本的网站需要审计并尽快移除或限制相关脚本，访客也应检查支付卡和登录凭据是否可能已泄露。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://coinpedia.org/news/178-organizations-hit-by-optimizely-javascript-supply-chain-attack/">178 Organization Hit by Optimizely JavaScript Supply-Chain Attack</a></li>
<li><a href="https://www.abijita.com/optimizely-hack-malware-178-organizations/">Optimizely Hack Injected Malware Into 178 Organizations ’ Sites</a></li>
<li><a href="https://thinkpattern.ai/story/sy_76794410ec55">Optimizely Vulnerability Exposes 178 Organizations to Malware...</a></li>
<li>Hijacked Optimizely Scripts Served Card Skimmer and iOS Exploit Kits to CNN, BBC and Zoom Visitors</li>

</ul>
</details>

**标签**: `#cybersecurity`, `#supply-chain-attack`, `#web-security`, `#CDN`, `#Optimizely`

---

<a id="item-tech-news-8"></a>
### [OpenAI 研究：用户常不清楚 Codex 智能体做了什么](https://thenextweb.com/news/openai-codex-research-decisions-human-oversight-study) ⭐️ 7.0/10

OpenAI 发布题为《Staying in the loop》的研究，让 94 名研究人员完成关于自己近期 Codex 会话的 540 道选择题，结果显示他们在 43% 的情况下表示不知道智能体做了什么，答题正确率为 45%。研究分析了 4 月至 11 月的 15 万个内部上下文窗口，发现 Codex 在最终答复中提及的设计决策不到一半。OpenAI 同时指出，许多被考察的任务风险较低，重要结果会经过额外检查。

telegram · zaihuapd · 12月20日 16:56

**「背景」** Codex 是 OpenAI 的编程智能体，可在会话中执行多步骤任务；对这类系统的人类监督，通常依赖用户查看最终答复、代码变更或中间执行轨迹来判断智能体作出了哪些决策。

**「实际影响」** 这一结果提示，使用编码智能体的开发者和团队如果只审阅最终答复，可能难以确认其中的关键设计决策，因此对重要变更应检查中间执行记录并设置额外复核。

**标签**: `#AI agents`, `#human oversight`, `#AI safety`, `#OpenAI Codex`, `#research`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [内蒙古 34GW 数据中心：承诺与落地之差](https://newsletter.semianalysis.com/p/chinas-west-texas-inside-inner-mongolias) ⭐️ 7.0/10

rss · SemiAnalysis · 12月20日 05:34

**「背景」** 中国数据中心扩张常被简化为装机规模竞赛，外界此前普遍假定中国不缺电。SemiAnalysis 实地走访内蒙古乌兰察布与和林格尔两大集群，试图检验这一假设。

**「方案」** 作者的核心方法是将容量拆成承诺、建成、运营和实际使用四层：截至 2026 年 11 月，内蒙古承诺容量约 34GW（乌兰察布约 25GW），但仅约 4GW 已交付、4GW 在建、7GW 有明确开工时间，其余仍处土地或电力指标早期阶段；乌兰察布建成 2GW、运营 1.3GW，作者预计 2026 至 2028 年投运容量将增至三倍。实地数据显示，机柜利用率保持 65%以上，隐含负载率由 2025 年约 60%升至 2026 年 8 月约 80%，数据中心用电占全市约 9%、为居民用电 6 倍多，城市自 2025 年起转为净受电。作者认为电力总量充足但送电到园区困难，当地拟以专用输电设施配可再生能源支撑 7.6GW 负荷，2027 年预计偏紧，且风光仍需电网备用；土地指标、缺水导致的风冷要求也限制扩张。作者称更完整测算在付费墙后。

**「启示」** 因此，34GW 应被理解为尚待落地的项目储备，而非可立即承载算力的规模；评估中国数据中心扩张，必须同时追踪交付、上电、利用率以及输电和土地等瓶颈。

**标签**: `#datacenter infrastructure`, `#China`, `#power grids`, `#capacity forecasting`, `#cooling`

---
{% endraw %}
