---
layout: default
title: "Horizon Summary: 2026-12-16 (ZH)"
date: 2026-12-16
lang: zh
---

{% raw %}
> 从 40 条内容中筛选出 11 条重要资讯。

---

**科技新闻**
1. [Anthropic 与 OpenAI 的 Go SDK 增加约 75 MB 二进制体积](#item-tech-news-1) ⭐️ 8.0/10
2. [comma.ai 的 OpenPilot 达到 1.0 版本](#item-tech-news-2) ⭐️ 8.0/10
3. [报道称英伟达暂停对华供应四款合规 AI 芯片](#item-tech-news-3) ⭐️ 8.0/10
4. [研究员称苹果五个月未回应后公开 iOS 零日漏洞](#item-tech-news-4) ⭐️ 7.0/10
5. [Go 团队明确 LLM 辅助贡献须由作者负责](#item-tech-news-5) ⭐️ 7.0/10
6. [Loop Engineering 讨论聚焦 AI 代理 harness 与反馈循环](#item-tech-news-6) ⭐️ 7.0/10
7. [shadow-utils 与 AccountsService 存在本地提权漏洞，多版本获修复](#item-tech-news-7) ⭐️ 7.0/10
8. [BPF 统一取消机制合并并收紧加载权限](#item-tech-news-8) ⭐️ 7.0/10

**科技博客**
1. [微软 AI 智能体平台的四个控制层](#item-tech-blog-1) ⭐️ 6.0/10

**财经新闻**
1. [纽约联储主席威廉姆斯：明年或需进一步加息](#item-finance-news-1) ⭐️ 8.0/10
2. [中国 11 月固定资产投资加速下滑，主要经济指标低于预期](#item-finance-news-2) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [Anthropic 与 OpenAI 的 Go SDK 增加约 75 MB 二进制体积](https://jo3-l.dev/posts/chonky-sdk/) ⭐️ 8.0/10

一位开发者的调查文章称，将 Anthropic 与 OpenAI 的 Go SDK 同时引入项目后，其二进制文件增大了约 75 MB。文章在 Hacker News 上引发关于依赖膨胀的讨论；OpenAI API 团队维护者 justinblat 回应称，团队在文章发布后立即通过一次提交将相关二进制体积削减了 20%，并正在评估进一步优化，包括推出仅含 Responses API 端点的包。20% 的削减幅度来自该维护者的自述，文章与评论并未提供独立测量。

hackernews · jo3\_l · 12月15日 16:19 · [社区讨论](https://news.ycombinator.com/item?id=50906767)

**「Go 链接裁剪与反射依赖」** Go 编译器和链接器通常会移除未被引用的函数，但当依赖链引入依赖反射的代码（例如 html/template）时，这种裁剪可能失效，使看似未被直接调用的包仍被保留在二进制中。对本次案例的报道指出，正是这类机制让引入两个 LLM SDK 的程序出现异常的体积膨胀。

**「对 Go 开发者的直接影响」** 对同时依赖 Anthropic 与 OpenAI Go SDK 的二进制发布者，体积已成为需要主动控制的发布成本：OpenAI 维护者称已在该文发布后立即削减约 20% 的二进制体积，当前可依赖的是已合并的优化，而仅包含 Responses API 的超小包仍在讨论、尚未发布。在意体积的团队还可评估不引入完整 SDK 而直接调用 HTTP API；一位评论者报告，其覆盖七家提供商的实现仅增加约 0.2 MB。

**「社区讨论」** 评论中，一位开发者称其 Go 桌面应用同时包含这些 SDK 及其他依赖，但通过处理阻碍方法裁剪的因素，将各平台下载体积维持在约 30 MB；他提到相关因素包括 html/template、由 Google genai SDK 引入的 gRPC x/net/trace，以及 GUI 框架的反射等。另有开发者主张直接调用 HTTP API，称支持七家服务商的流式客户端只需约 4,331 行代码，仅增加约 0.2 MB；一名 .NET 开发者则表示自己一直使用 HttpClient，因为官方 SDK 对 reasoning effort levels 等新功能的支持滞后。

<details><summary>参考链接</summary>
<ul>
<li>Anthropic and OpenAI Go SDKs add 75 MB to binary size, dev finds | MLQ.ai</li>

</ul>
</details>

**标签**: `#Go`, `#SDK design`, `#binary size`, `#dependency bloat`, `#OpenAI`

---

<a id="item-tech-news-2"></a>
### [comma.ai 的 OpenPilot 达到 1.0 版本](https://blog.comma.ai/openpilot1.0/) ⭐️ 8.0/10

comma.ai 的 OpenPilot 达到 1.0 版本，系统采用端到端方式并以人类驾驶数据训练；社区评论引述的材料称训练规模为 1000 万分钟。该版本面向 OpenPilot 的驾驶辅助用户，但提供的材料没有列出支持车型、硬件兼容性、地区可用性或独立安全验证结果。

hackernews · aghuang · 12月15日 19:14 · [社区讨论](https://news.ycombinator.com/item?id=50909348)

**「背景」** openpilot 是 comma.ai 的开源驾驶辅助软件；其发布说明称 1.0 是首个完整端到端版本，即转向、油门和刹车均由同一个驾驶模型输出，而不是由彼此独立的感知、规划和控制模块分别处理。该模型从 1000 万分钟人类驾驶数据中端到端学习得到。

**「安全与监管影响」** openpilot 1.0 发布之际，NHTSA 正在调查 5 起使用 comma.ai 设备撞上静止或慢速车辆的事故：据 9 月报道，其中两起造成 3 人死亡，四起共导致 11 人重伤，调查当时仍在进行。对现有车主和集成开发者而言，这意味着 1.0 的端到端驾驶能力不能仅凭发布说明评估，在依赖系统前需关注调查范围、未明结论带来的使用风险，以及自身车型的支持条件。

**「社区讨论」** 社区讨论中，一名用户称 comma 显著改善了高速公路走走停停通勤体验，并批评原车车道保持和自适应巡航的体验；另一名评论者则认为 1000 万分钟训练数据不足以覆盖足够多的边缘情况，还有人引用 NHTSA 文件对安全记录表示担忧。另有用户建议先把它定位为面向新手的人类驾驶教练，而不是直接让系统自动驾驶。

<details><summary>参考链接</summary>
<ul>
<li>Introducing openpilot 1.0 - comma.ai blog</li>
<li>openpilot 1.0 - comma.ai blog</li>
<li>NHTSA investigates comma.ai&#x27;s openpilot over 5 crashes that killed 3 | Electrek</li>
<li>Aftermarket driver assist under federal probe following fatal crashes - Ars Technica</li>
<li>NHTSA Investigates Comma AI Openpilot After Fatal Crashes</li>

</ul>
</details>

**标签**: `#openpilot`, `#autonomous driving`, `#end-to-end learning`, `#open source`, `#driver assistance`

---

<a id="item-tech-news-3"></a>
### [报道称英伟达暂停对华供应四款合规 AI 芯片](https://www.reuters.com/world/china/nvidia-halts-china-shipments-ai-chips-that-comply-with-us-export-rules-sources-2026-12-15/) ⭐️ 8.0/10

路透社援引两名知情人士报道，英伟达已通知中国客户，暂停供应 L20、RTX Pro 5000、RTX Pro 6000D 等四款符合美国出口管制规定的 AI 芯片。报道还称，英伟达取消了原定于 12 月小批量交付 RTX Pro 5500 的计划。目前尚不清楚暂停发货的原因和期限。

telegram · zaihuapd · 12月15日 06:31

**「背景」** 在美国出口管制下，英伟达面向中国市场供应合规版 AI 芯片，L20、RTX Pro 5000 与 RTX Pro 6000D 均属此类。12 月 12 日的 Horizon 日报曾报道，英伟达表示计划对交付给部分海外云服务商的 AI 芯片保留所有权并定期检查，以防芯片被转运至中国，而美国和新加坡有关部门正调查其前客户 Megaspeed 是否涉嫌走私；11 月 12 日的日报则提到 The Information 调查指约 24 万颗被禁英伟达芯片流入中国。路透社此次报道未说明暂停发货是否与上述合规审查有关。

**「对采购方的影响」** 此次暂停波及的是本身符合美国出口管制的四款型号，意味着中国客户此前被视为“合规可购”的选项暂时也无法交付。据 ZeroHedge 报道，英伟达原计划在 2027 年第一季度开始商业交付 RTX Pro 5500，如今却取消了 12 月的小批量发货；由于原因和期限均未披露，有采购计划的中国客户难以评估替代型号与交付时间表。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.tomshardware.com/tech-industry/policy/alice-huang-reportedly-instrumental-in-securing-over-usd7-5-billion-of-nvidia-ai-gpu-imports-during-three-year-relationship-with-jensen-huang-helped-move-240-000-banned-chips-into-china-mostly-h100-and-h200">2026-11-12 — The Information 调查：Alice Huang 被指助 24 万颗英伟达芯片入华</a></li>
<li><a href="https://www.reuters.com/business/us-lawmakers-grill-nvidia-ceo-classified-intelligence-briefing-2026-12-10/">2026-12-12 — 英伟达拟保留部分海外 AI 芯片所有权并定期检查以防走私</a></li>
<li><a href="https://www.zerohedge.com/ai/nvidia-quietly-cuts-china-even-legal-chips-megaspeed-scandal-spirals">Nvidia Quietly Cuts Off China Even On Legal Chips As... | ZeroHedge</a></li>

</ul>
</details>

**标签**: `#Nvidia`, `#AI chips`, `#export controls`, `#China`, `#semiconductor supply chain`

---

<a id="item-tech-news-4"></a>
### [研究员称苹果五个月未回应后公开 iOS 零日漏洞](https://github.com/lostfnm/hotd0g) ⭐️ 7.0/10

一名安全研究员在 GitHub 公开了 iOS 零日漏洞仓库 hotd0g，称此前约五个月未收到苹果回应。来源只提供仓库链接，未说明漏洞影响版本、触发条件，也未说明苹果是否确认收到报告。对 iOS 用户和开发者而言，目前公开信息仍有限，苹果方面尚无回应或补丁信息。

hackernews · edent · 12月15日 16:03 · [社区讨论](https://news.ycombinator.com/item?id=50906571)

**「背景」** 据相关报道，hotd0g 是一个 iOS 零日漏洞，可让恶意 iPhone 和 iPad 应用访问并修改其他应用的私有数据，从而突破苹果沙箱。研究者 lostfnm 在 GitHub 页面称，他于 2026 年 7 月 24 日发现并上报该漏洞，到公开发布时已过去约五个月。

**「影响」** 在缺少苹果回应或补丁信息的情况下，iOS 用户和开发者只能依据公开仓库自行评估风险，漏洞细节也可能被第三方用于复现和利用。

**「社区讨论」** 评论者一方面批评苹果响应迟缓，另一方面也质疑研究员在公开前是否发送过跟进或事先通知；还有人提出可用 SHA-256 或 SHA-512 哈希作加密承诺，以证明自己更早发现漏洞。另有评论认为，未经充分清理的 XPC 接口是当前苹果平台漏洞的常见入口，并把编程大模型视为潜在的发现手段。

<details><summary>参考链接</summary>
<ul>
<li>Hotd0g lets malicious iPhone apps break out of Apple&#x27;s sandbox</li>
<li>GitHub - lostfnm/hotd0g · GitHub</li>

</ul>
</details>

**标签**: `#security`, `#iOS`, `#vulnerability-disclosure`, `#zero-day`, `#Apple`

---

<a id="item-tech-news-5"></a>
### [Go 团队明确 LLM 辅助贡献须由作者负责](https://go.dev/blog/llm-era) ⭐️ 7.0/10

Go 团队发布博客，说明在 LLM 时代对代码贡献的期望：作者必须审阅并能为自己的提交负责。文章指出，如果作者没有花时间审阅并支持自己的贡献，却指望维护者投入稀缺时间处理，这是不可接受且不专业的。团队还强调，安全、银行、医疗、工业控制及其所依赖的操作系统、库、编译器和数据库等基础软件，必须满足更严格的质量标准。这是一份关于贡献责任和质量标准的表态，而非新工具或版本发布。

hackernews · technics256 · 12月15日 14:53 · [社区讨论](https://news.ycombinator.com/item?id=50905666)

**「背景」** 开源项目长期依赖志愿者维护者审阅外部提交的补丁与缺陷报告；随着 LLM 能以极低成本生成代码，维护者面对的待审内容规模随之上升。Go 官方博客在文中把责任明确归于人：项目今后要求贡献者在请求审查前已自行审阅并完全理解自己的提交，问责归于人而非 AI 或其他工具。

**「对 Go 贡献流程的实际影响」** 对 Go 贡献者而言，LLM 辅助的改动需要作者本人先审阅、并能在评审中解释和辩护每一处修改；不符合这一要求的提交可能被维护者在未审查的情况下直接关闭。相关报道还指出，Go 项目保留对反复违规者实施封禁的可能，这意味着依赖批量生成补丁的提交者将面临更高的被拒风险。该治理规则主要约束 Go 项目的贡献者与维护者，而非 Go 语言的下游使用者。

**「社区讨论」** 多位评论者认为这一立场比禁用 LLM 更现实：有评论指出禁令无法执行，把责任放在评审阶段才真正有效；也有人认为 LLM 倾向偷工减料，作者需要深入理解所构建的内容。一位创始人结合 SpiceDB 表示，开源项目本就会面对替换开发，LLM 并未改变这一点。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://go.dev/blog/llm-era">Go Contributions in the LLM Era - The Go Programming Language</a></li>
<li>Go Contributions in the LLM Era - The Go Programming Language</li>
<li>Go Project Sets Policy for LLM-Generated Contributions | LDS</li>
<li>Go LLM Contribution Policy: Rules, Bans, AGENTS.md Plan | explainx.ai Blog</li>

</ul>
</details>

**标签**: `#Go`, `#open-source`, `#LLM-assisted-development`, `#software-quality`, `#maintainer-burden`

---

<a id="item-tech-news-6"></a>
### [Loop Engineering 讨论聚焦 AI 代理 harness 与反馈循环](https://jonathannen.com/principles-of-loop-engineering/) ⭐️ 7.0/10

一篇题为《Principles of Loop Engineering》的文章在 Hacker News 引发讨论，主题是反馈驱动开发、代理 harness 设计以及长时程 AI 任务中编排的实用边界；条目未提供文章正文。讨论中，一位开发者描述了为 100 多个外部集成搭建“软件工厂”时，桌面式元 harness（如 T3 Code）难以驾驭，因而转向工单式指令；另一位开发者则认为，在 Opus 4.5 上，过去需要复杂 harness 才能维持一两小时的任务，如今可改用详细指令。还有评论把 TDD 视为反馈驱动开发的第一步，并提出以形式化验证作为 AI 代码的补充保障。

hackernews · goatley · 12月15日 11:35 · [社区讨论](https://news.ycombinator.com/item?id=50903585)

**「背景」** Loop engineering（循环工程）讨论的是如何设计反馈循环，让 AI 能自主执行任务、评估结果并自我纠正；在编码智能体场景中，它通常体现为让智能体在“尝试—测试—修复—保存”的循环中持续运行、减少人工盯守的编排方式。理解这一概念，是看清当前讨论中代理 harness、反馈驱动开发和长时程任务实用边界的前提。

**「影响」** 对于要让代理长时间自主执行任务的开发者，实践者的报告提出了一个具体的成本取舍：复杂 harness 可能不再必要，但该判断来自个人经验，尚无对照评测，团队在替换现有编排前应先用自身任务验证可靠性。

**「社区讨论」** 讨论的主要分歧在于长时程代理是否还需要复杂编排：ttul 描述了用 T3 Code 管理 100 多个集成时失控、转而以工单驱动的“软件工厂”，jrflo 则认为在 Opus 4.5 上，复杂 harness 已可被详细指令替代。Geof25 强调 TDD 是反馈驱动开发的第一步，zumtrotz 则建议用 Hoare 逻辑、最弱前置条件等形式化方法为 AI 代码提供额外保障。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://jonathannen.com/principles-of-loop-engineering/">Principles of Loop Engineering</a></li>
<li><a href="https://www.linkedin.com/posts/kodekloud_loopengineering-aiagents-agenticai-activity-7491102541410385920-4IBV">Loop Engineering for AI Agents on KodeKloud | LinkedIn</a></li>

</ul>
</details>

**标签**: `#AI agents`, `#loop engineering`, `#feedback loops`, `#software engineering`, `#agent harnesses`

---

<a id="item-tech-news-7"></a>
### [shadow-utils 与 AccountsService 存在本地提权漏洞，多版本获修复](https://lwn.net/Articles/1114185/) ⭐️ 7.0/10

Alejandro Colomar 公开披露，shadow-utils 在与 AccountsService D-Bus 服务配合使用时可被用于本地权限提升。开发者已发布 shadow-utils 4.20.5、4.19.5、4.18.1、4.17.5、4.16.1、4.15.4、4.14.9 和 4.13.1 修复该问题，并建议使用 AccountsService 的用户立即升级，未使用者也应尽快升级。公告称该缺陷已存在数十年，因此可假定所用 shadow-utils 版本易受影响；公告未提供 CVE 编号或利用细节。

rss · LWN.net · 12月15日 14:56

**「背景：shadow-utils 与 AccountsService」** shadow-utils 是 Linux 中处理用户账号与密码的基础工具集（如 useradd、passwd 及 /etc/shadow 等文件），AccountsService 则是通过 D-Bus 向桌面会话和显示管理器等提供账户信息查询与修改的公共服务；本公告描述的提权问题即发生在这两者配合使用的路径上。Horizon 2026 年 8 月 8 日的日报曾报道 shadow-utils 4.20.0 移除定期密码过期功能和旧散列算法，本次修复版本 4.20.5 属于该 4.20 分支的后续发布。

**「影响与处置」** 使用 AccountsService 的系统应尽快将 shadow-utils 升级到对应分支的修复版本（4.20.5、4.19.5、4.18.1、4.17.5、4.16.1、4.15.4、4.14.9、4.13.1），因为公告称该缺陷已有数十年历史，未打补丁的版本应默认视为可被本地用户利用来提升权限。公告未提供 CVE 编号、利用方式或受影响配置的细节，因此发行版维护者和系统管理员需自行确认本机分支与版本，并核对是否确实通过 AccountsService 暴露该路径。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://tproger.ru/news/v-shadow-utils-zakryli-lpe-cherez-accountsservice-patchi-vywli-dl">shadow - utils : LPE через AccountsService и патчи для 8 веток</a></li>
<li><a href="https://lwn.net/Articles/1086949/">2026-08-08 — shadow-utils 4.20.0 移除密码过期与旧散列功能</a></li>
<li><a href="https://tproger.ru/news/v-shadow-utils-zakryli-lpe-cherez-accountsservice-patchi-vywli-dl">shadow - utils : LPE через AccountsService и патчи для 8 веток</a></li>

</ul>
</details>

**标签**: `#security`, `#linux`, `#vulnerability`, `#privilege-escalation`, `#open-source`

---

<a id="item-tech-news-8"></a>
### [BPF 统一取消机制合并并收紧加载权限](https://lwn.net/Articles/1112695/) ⭐️ 7.0/10

Linux 内核 BPF 补丁集为运行中的程序引入了统一的取消机制，并已由 BPF 维护者 Alexei Starovoitov 于 12 月 2 日合并；该系列包含 73 个补丁，为验证器增加约 1.2 万行代码。验证器在可能失败的路径生成 may\_goto 跳转到 landing pad，插入资源释放调用，再以仅验证器可生成的 cancel\_exit/cancel\_goto 逐层退出；展开所需的额外栈空间放在不计入程序栈用量的隐藏栈槽中，现有 BPF 程序无需修改即可获得取消能力。由于这些 landing pad 未做推测执行加固，加载可取消程序以及 unwind\_exit/unwind\_goto 指令现被限制给具有 CAP\_PERFMON 的进程；struct\_ops 程序还新增 cancelled\(\) 回调，可在返回前覆写返回值。

rss · LWN.net · 12月15日 14:50

**「背景」** BPF 程序此前会因循环超时、递归栈检查或显式 bpf\_throw\(\) 等不同原因异常退出，各类路径的处理方式并不统一。Dwivedi 自 2023 年中便开始尝试让程序从中间退出并自动释放资源，而此次通用机制复用了其异常处理工作的部分代码。为支持 Rust、C++ 等语言实现可捕获的异常，Alexei Starovoitov 又在 2026 年 10 月加入了 unwind\_exit 和 unwind\_goto 指令。

**「影响」** 由于 landing pad 尚未针对推测执行漏洞加固，缺少 CAP\_PERFMON 的加载进程将无法加载可取消程序，连与取消无直接关系的 unwind\_exit/unwind\_goto 也受同一限制；相关部署需要调整加载进程权限，或等待后续可选的加固方案。

**标签**: `#BPF`, `#Linux kernel`, `#eBPF`, `#resource management`, `#patch set`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [微软 AI 智能体平台的四个控制层](https://blog.bytebytego.com/p/inside-microsofts-ai-agent-platform) ⭐️ 6.0/10

rss · ByteByteGo · 12月15日 16:30

**「背景」** 微软的平台每天运行超过 100 万个沙箱，Agent 365 追踪超过 5000 万个智能体。作者指出，单个智能体还能靠人盯着，但规模化后必须用平台层来替代这种人工监督。

**「方案」** 文章借微软 Ignite 2026 的四位负责人访谈，用一个差旅审批智能体串起四个层面。首先是沙箱：与其在提示词里写禁止事项，不如由操作系统强制执行，Windows 11 的 MXC 让开发者声明可访问的目录和主机并拦截其余操作，同时按风险选择进程容器或微虚拟机，并用预热池缓解冷启动。其次是网络：Agent Grid 在沙箱外放置 broker，使工具调用必须经过检查，规则只需写一次且智能体无法篡改；为了识别秒级生灭的沙箱，平台用短期证书式的工作负载身份确认调用方。数据库层要承受智能体突发写入并追踪“谁改了什么”，Azure HorizonDB 围绕更快的提交和更轻的主节点设计，还建议用准入控制限制并发、用数据库副本做演练。最后的改进闭环从真实运行轨迹提炼黄金测试集和评分规则，自动优化提示词、工具描述、技能、上下文乃至模型；微软称 Foundry 的优化器在示例中约 10 分钟尝试了两个候选，使得分从 0.692 升至 0.885 并通过全部 20 个测试用例。

**「启示」** 作者的核心结论是，规模化运行智能体的关键不在于让模型更守规矩，而在于把沙箱规则、网络检查、数据变更记录和评估基准都放在智能体无法触及的外部。正如沙箱和网络无法阻止一次被允许但错误的审批，真正可靠的是这些基础控制层，而不是附加功能。

**标签**: `#AI agents`, `#sandboxing`, `#workload identity`, `#agent observability`, `#database scaling`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [纽约联储主席威廉姆斯：明年或需进一步加息](https://www.cnbc.com/2026/12/15/rate-hikes-ai-new-york-fed-williams.html) ⭐️ 8.0/10

纽约联储主席威廉姆斯周二表示，为支持美联储实现充分就业和物价稳定双重使命，明年可能有必要进一步收紧货币政策；此前不到一周，联邦公开市场委员会刚将基准利率上调 25 个基点至 4%–4.25%区间。

rss · CNBC Finance · 12月15日 20:34

**「背景」** 威廉姆斯称其展望假设政策立场需进一步收紧，并预计失业率将降至 3.75%、通胀到 2029 年回落至 2%目标；他还指出，AI 热潮带来的定价压力已成为持续的通胀驱动因素。

**「影响」** 市场目前预计美联储在 1 月 26 日至 27 日会议上再次加息 25 个基点的概率很高，若成真，与基准利率挂钩的借贷成本可能进一步上升。

**标签**: `#monetary policy`, `#Federal Reserve`, `#interest rates`, `#inflation`, `#AI`

---

<a id="item-finance-news-2"></a>
### [中国 11 月固定资产投资加速下滑，主要经济指标低于预期](https://www.cnbc.com/2026/12/15/china-economy-retail-sales-november.html) ⭐️ 8.0/10

中国 11 月主要经济指标普遍低于预期：1—11 月固定资产投资（建筑、设备等长期投资）同比下降 8.9%，为 2020 年 4 月以来最大降幅，也差于 LSEG 调查经济学家预期的 8.3%降幅。同期零售销售和工业产出分别同比增长 0.5%和 4.6%，经济学家此前预期分别为增长 0.7%和 5.0%。

rss · CNBC Finance · 12月15日 03:30

**「背景」** 这些数据发布前，中央经济工作会议于 12 月 10 日结束；国家统计局称国际环境“复杂严峻”、经济转型仍面临许多困难，并呼吁实施“积极有为”的宏观政策。房地产投资 1—11 月同比下降 22.1%，降幅大于截至 10 月的 21.6%，继续拖累经济。

**标签**: `#China economy`, `#fixed-asset investment`, `#real estate`, `#retail sales`, `#industrial production`

---
{% endraw %}
