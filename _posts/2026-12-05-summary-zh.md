---
layout: default
title: "Horizon Summary: 2026-12-05 (ZH)"
date: 2026-12-05
lang: zh
---

> 从 48 条内容中筛选出 12 条重要资讯。

---

**科技新闻**
1. [SGLang v1.0.0 发布：引入 Rust 服务前端并整合路由](#item-tech-news-1) ⭐️ 9.0/10
2. [Weavon 发布 9.3 MB 的 Rust 版 Pandoc，声称 99.93% 兼容](#item-tech-news-2) ⭐️ 8.0/10
3. [美国银行被指向 Reddit、X 发送社保号哈希](#item-tech-news-3) ⭐️ 8.0/10
4. [无线程操作系统：用 Actor 模型替代线程的设计探讨](#item-tech-news-4) ⭐️ 7.0/10
5. [eMudhra d=4 弱 ECDSA 私钥调查](#item-tech-news-5) ⭐️ 7.0/10
6. [AI 是否独立重现了 NSA 自 2015 年已知的椭圆曲线攻击？](#item-tech-news-6) ⭐️ 7.0/10
7. [一篇哲学评论：生成式 AI 如何累积「智识债务」](#item-tech-news-7) ⭐️ 7.0/10
8. [Linux dma-buf 拟用 dma\_shared\_buf 替代 scatterlist](#item-tech-news-8) ⭐️ 7.0/10
9. [千问开源 Qwen4-35B-A3B 多模态 MoE 模型](#item-tech-news-9) ⭐️ 7.0/10
10. [Chrome 计划 2027 年停止信任 ECDSA P-256 证书](#item-tech-news-10) ⭐️ 7.0/10

**科技博客**
1. [GPU 走私的贸易数据证据与中美双向依赖](#item-tech-blog-1) ⭐️ 6.0/10
2. [亚马逊 Annapurna 自研芯片走向对外销售](#item-tech-blog-2) ⭐️ 5.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [SGLang v1.0.0 发布：引入 Rust 服务前端并整合路由](https://github.com/sgl-project/sglang/releases/tag/v1.0.0) ⭐️ 9.0/10

SGLang 发布首个 1.x 正式版本 v1.0.0，整合 0.5 系列积累的能力，共包含 1835 个 PR、418 位贡献者。新版本以 sgl-router 0.1.0 取代旧的 sgl-model-gateway 网关，并让实验性的 Rust 前端服务器 sglang-server 覆盖几乎全部 HTTP API；默认关闭，需设置 SGLANG\_RUST\_SERVER=1 启用。官方给出的数据显示，DeepSeek-V4.1-Flash PD 部署在 GB300 上每 GPU 吞吐最多提升 59%，长共享前缀场景首 token 快 36%–49%，同时新增 Kimi-K3.1-Pro、ERNIE-5.5-Flash 等 12 个模型以及寒武纪 MLU 平台支持。升级并不完全平滑：0.5 中仅告警或忽略的设置现在会在启动时报错，已弃用的参数被移除，管理路由必须单独提供 --admin-api-key。

github · Fridge003 · 12月4日 22:25

**「背景」** SGLang 是开源的 LLM 推理服务框架，负责把请求调度到 GPU 工作节点，并在其上提供注意力、MoE 等后端与多种模型支持。Horizon 2026 年 9 月 19 日的日报曾报道 v0.5.20（含 237 名贡献者的 713 个 PR），该版本退役 CUDA 12 lane 并列出多项破坏性变更，显示 0.5 系列后期已开始收紧兼容面。此次 1.0.0 把 0.5 系列积累的能力收拢，并将“先弃用、后移除”以及“不得静默覆盖用户显式设置”写成 1.x 的明确规则。

**「升级影响」** 从 0.5 升级的团队需要先检查启动命令：该版本移除的 flag、枚举值和环境变量会在启动时直接报错并提示替代项；仅配置 --api-key 已无法访问管理路由，必须额外指定 --admin-api-key。原本依赖 sgl-model-gateway 的部署需改用 PyPI 上的 sgl-router 包或 Docker Hub 的 lmsysorg/sgl-router:v0.1.0 镜像，SGLang 官方 Docker 镜像已内置该路由。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/sgl-project/sglang/releases/tag/v0.5.20">2026-09-19 — SGLang v0.5.20 发布：新增多模型并退役 CUDA 12</a></li>

</ul>
</details>

**标签**: `#SGLang`, `#LLM serving`, `#major release`, `#Rust`, `#inference optimization`

---

<a id="item-tech-news-2"></a>
### [Weavon 发布 9.3 MB 的 Rust 版 Pandoc，声称 99.93% 兼容](https://github.com/weavon/weavon) ⭐️ 8.0/10

Weavon 作者发布了 v0.2.0，称其是用安全 Rust 编写的 Pandoc 3.13 直接替代品：在 macOS ARM64 上为 9.3 MB 单文件二进制，支持 52 种输入和 77 种输出格式，并内置不依赖 TeX Live 的 PDF 引擎。作者称在 65,937 个 Pandoc 3.13 基线测试中匹配 65,891 个（99.93%），其余 46 个为有意差异；在 1 MB 基准上比 Pandoc 3.13 快 15.3 至 49.7 倍，峰值内存低 5.6 至 19.2 倍。上述兼容性、性能和二进制大小均为项目方自报，尚未见独立验证。

hackernews · deyvium · 12月4日 16:03 · [社区讨论](https://news.ycombinator.com/item?id=50762625)

**「背景」** Pandoc 是用 Haskell 编写的通用文档转换器，长期被当作格式互转的参照实现；但它自己并不直接排版 PDF，通常要调用外部 LaTeX 引擎，而 TeX Live 这类发行版的安装体积可达数 GB，这正是 Weavon 把「无需 TeX 的 PDF 引擎」作为卖点的前提。Pandoc 以 GPL 发布，Weavon 仓库则标注为 MIT 或 Apache-2.0 双许可，因此「drop-in 替代」在实际采用时还牵涉授权差异。

**「影响」** 如果兼容性声明成立，部署文档转换流水线的团队可免装数 GB 的 TeX Live，并用单一 9.3 MB 二进制替代 Pandoc；但 46 个有意差异意味着依赖这些输出的工作流需先做回归测试，且性能与兼容数字均未独立验证。

**「社区讨论」** 评论中有人质疑对 GPL 软件做“洁净室”重写是否合乎伦理，认为这暴露了许可证在 LLM 时代难以执行；也有人表示更愿继续支持 Pandoc 原作者和 Haskell 生态。另有评论拿 Typst 作为无 LaTeX 的替代方案作比较。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/weavon/weavon">weavon / weavon : Drop-in Pandoc 3.13 replacement in safe Rust .</a></li>

</ul>
</details>

**标签**: `#Rust`, `#Pandoc`, `#document conversion`, `#PDF rendering`, `#open-source licensing`

---

<a id="item-tech-news-3"></a>
### [美国银行被指向 Reddit、X 发送社保号哈希](https://www.melurna.com/research/psa-online-forms-can-collect-your-data-even-if-you-never-hit-submit/) ⭐️ 8.0/10

一份研究报告指称，美国部分银行通过在线表单追踪脚本，在用户点击提交前就把社保号（SSN）以哈希形式发送给 Reddit、X 等广告平台，涉及使用这些银行在线服务的客户。报道称这种哈希保护很弱：SSN 只有约 10 亿种可能，若没有随机盐，第三方可用预计算查找表还原出真实号码。当前这是媒体与研究方的指称，摘要未列出全部涉事银行，也未见银行确认或独立复现，应视为待核实的泄露风险而非已证实的大规模事件。

hackernews · DeepLogin · 12月4日 12:37 · [社区讨论](https://news.ycombinator.com/item?id=50759957)

**「背景：哈希并不能让 SSN 匿名」** 美国社会安全号（SSN）只是一个 9 位数字，全部可能取值约 10 亿个，因此对 SSN 做哈希并不等于匿名化：由于熵太低，任何拿到哈希的一方都能用预先计算好的查找表将几乎全部取值还原成原始号码（有评论者估算，在现代 CPU 上生成 10 亿条 SHA-256 哈希只需约两分钟）。另一个前提是网页表单追踪脚本一般按字段输入事件触发，所以数据可能在用户点击“提交”之前就已被发出。TechCrunch 的报道称，在研究人员发现某家银行将账户申请人的 SSN 和个人信息分享给科技与广告公司后，该银行已移除相关代码。

**「实际影响」** 由于美国社保号只有约 10 亿种可能，评论者指出，在现代 CPU 上生成全部 SHA-256 哈希只需几分钟；因此，一旦这些哈希进入广告平台的追踪链路，接收方或任何截获该请求的一方几乎都能还原出真实号码。对受影响银行的客户而言，这意味着应把自身社保号视为已经外泄并加以防范；而银行方面若要避免这一后果，就应停止在表单提交前加载这类追踪脚本，或至少对其中的敏感字段采用带随机盐的哈希处理。

**「社区讨论」** 有评论者质疑银行为何认为这种做法可以接受，并追问把数据共享给 X 或 Reddit 对银行究竟有何好处；也有人指出，SSN 只有约 10 亿种可能，生成全部 SHA-256 哈希只需约两分钟，因此哈希几乎等同明文。还有评论者点名 CIT Bank 和 Northwest Bank，要求公开完整涉事银行名单，但这些点名属于评论者说法，未获银行确认。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://techcrunch.com/2026/12/03/us-banks-are-sharing-social-security-numbers-with-advertising-giants-reddit-and-x/">US banks are sharing Social Security numbers with ... | TechCrunch</a></li>
<li><a href="https://www.ssa.gov/number-card/request-number-first-time">Request Social Security number for the first time | SSA</a></li>

</ul>
</details>

**标签**: `#privacy`, `#web tracking`, `#security`, `#data leakage`, `#banking`

---

<a id="item-tech-news-4"></a>
### [无线程操作系统：用 Actor 模型替代线程的设计探讨](https://www.timdbg.com/posts/dbgos-actor-model/) ⭐️ 7.0/10

一篇技术博客展示了一个不设线程、完全围绕 Actor 模型构建的操作系统设计，面向操作系统与并发编程开发者。其核心思路是以消息传递和状态隔离替代共享内存加锁，让并发单元通过消息交互，而不是争用线程与锁。文章属于设计探讨，未提供可运行版本、性能对比数据或可用性时间表。

hackernews · ingve · 12月4日 09:34 · [社区讨论](https://news.ycombinator.com/item?id=50758542)

**「背景」** Actor 模型是一种并发设计：相互隔离的 actor 只通过消息通信，不共享线程栈和可变内存，因此常被拿来与线程模型对比。它因 Erlang 而广为人知；相关材料指出，Erlang 式系统证明了大规模系统可以用 actor 风格并发运行，而 DbgOS 正尝试把这种模型直接放到操作系统层。

**「社区讨论」** 评论者对“非阻塞”这一说法存疑：torginus 认为，最简 Actor 系统只支持单向消息，发送确实非阻塞，但表达能力有限，通常还要叠加 RPC，而 RPC 会重新引入阻塞问题。zoom6628 把这种基于队列的 Actor 式结构追溯到 1970 年代使用队列的 COBOL 程序与事务处理，tancop 则提出用线性类型传递对象所有权，以避免消息拷贝并维持单一写者约束。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.timdbg.com/posts/dbgos-actor-model/">An OS with no threads - The Actor Model // TimDbg</a></li>

</ul>
</details>

**标签**: `#actor model`, `#operating systems`, `#concurrency`, `#OS design`, `#software architecture`

---

<a id="item-tech-news-5"></a>
### [eMudhra d=4 弱 ECDSA 私钥调查](https://blog.hboeck.de/archives/910-How-I-almost-found-the-eMudhra-d4-Private-Key.html) ⭐️ 7.0/10

安全研究者 Hanno Böck 在博客中复盘了对 eMudhra 一个 ECDSA 私钥指数仅为 d=4 的密钥的追查。文章围绕这个异常小的私钥值如何出现、为何危险，以及他为何只能“几乎”找到私钥展开。就目前信息看，这是一项有限范围的调查记录，而非已公开的完整私钥恢复或新漏洞利用。

hackernews · hannob · 12月4日 09:15 · [社区讨论](https://news.ycombinator.com/item?id=50758376)

**「背景」** Horizon 2026 年 10 月 21 日的日报曾转述社区指认，称 eMudhra 被列为遭攻破的 8 个中间 CA 私钥都只有一个字节，其中一个私钥就是“4”，但当时强调这一说法尚未得到独立验证。次日的日报进一步报道，这些中间 CA 私钥在生成时随机性极弱，总共只有 256 种可能，可被快速穷举，其中 6 张可签发 TLS 网站证书、2 张可签发代码签名证书。当前文章正是围绕这个 d=4 的 ECDSA 私钥展开的调查。

**「影响与处置」** 对仍将 eMudhra 根证书纳入信任库的机构来说，直接后果是需要主动清理，而不能只依赖上游吊销：据 Habr 的排查记录，即便把相关条目从 update-ca-certificates 配置中移除，镜像里预生成的 /etc/ssl/certs/ca-certificates.crt 仍包含这两个根证书，curl 请求照常返回 200，因此必须核对实际打包分发的 CA bundle。eMudhra 方面称这些弱 ECDSA 中间 CA 未签发过任何终端证书、也未发现滥用迹象，但已有 16 个中间 CA 证书（8 个 ECDSA、8 个 RSA-4096）和 8 个 Sectigo 交叉证书被吊销。

**「社区讨论」** 评论者主要争论这种弱密钥能否被大规模穷举：有人设想扫描全网 HTTPS 服务，或在浏览器端分布式尝试，也有人询问 Baby-Step Giant-Step 算法是否适用。另有评论追问 d=4 是配置错误还是为了速度，并援引 xkcd 的随机数漫画；这些都属于猜测和讨论，未形成共识。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://emudhra.we-have-a-problem.com/">2026-10-21 — eMudhra 中间 CA 私钥被指仅一字节</a></li>
<li><a href="https://scotthelme.co.uk/eight-bits-of-trust-emudhras-ca-keys-cracked-in-milliseconds/">2026-10-22 — eMudhra 中间 CA 私钥仅 256 种可能，Firefox 等紧急封锁</a></li>
<li><a href="https://habr.com/ru/companies/mws/articles/1106558/">Ваш CI всё ещё доверяет eMudhra : как мы вычищали... / Хабр</a></li>
<li><a href="https://dzen.ru/a/avsslLTmP0dR7Y-f">eMudhra объяснила слабые ключи УЦ ошибкой... | Дзен</a></li>

</ul>
</details>

**标签**: `#cryptography`, `#security`, `#ECDSA`, `#TLS`, `#vulnerability research`

---

<a id="item-tech-news-6"></a>
### [AI 是否独立重现了 NSA 自 2015 年已知的椭圆曲线攻击？](https://an.dywa.ng/ecc.html) ⭐️ 7.0/10

一篇发布在 an.dywa.ng 的文章提出疑问：某个 AI 系统是否独立重现了一种针对椭圆曲线密码学的攻击，而美国 NSA 可能自 2015 年起就已掌握这种攻击。该文在 Hacker News 上引发讨论，但提供的材料中没有文章正文，因此“AI 独立重现”这一说法既未获证实，也无法核对具体技术细节与时间线。讨论中最具体的技术推测来自评论者转述的密码学专家 Alfred Menezes 的假设：NSA 或许找到了使破解椭圆曲线所需代价与 \(2^N\)^\(1/3\) 成正比的算法；若如此，256 位曲线可能被美国、中国等国家力量攻破，而 384 位曲线仍然安全。另有评论者认为，用 NSA 对“秘密/绝密”级加密的取舍来反推其真实能力，未必站得住脚。

hackernews · cbeuw · 12月4日 16:00 · [社区讨论](https://news.ycombinator.com/item?id=50762585)

**「背景」** 椭圆曲线密码学（ECC）是基于有限域上椭圆曲线代数结构的公钥密码方法，256 位曲线长期是业界主流推荐配置。原文提到，外界一直猜测 NSA 最迟自 2015 年起就知晓 ECC 的某种弱点，使 256 位曲线的攻击虽然代价高昂但仍可行；这一猜测本身尚未获得公开证据确认。Horizon 10 月 17 日的日报曾报道，Claude 在不到半小时内找出 NIST P-192、P-224、P-256、P-384 和 P-521 曲线种子可能源自 C 库 lrand48 随机数生成器，那解决的是种子如何生成的长期疑问，并不等于这些曲线被刻意挑选，也不代表 ECDSA 已被攻破。

**「影响」** 若 256 位椭圆曲线确实比预期更弱，仍使用 P-256 或 Curve25519 的系统就需要评估迁移到更大曲线或混合后量子方案；有讨论者据此推测 384 位曲线仍可保持安全。但现有材料只提到 NSA 的模糊声明和社区推测，并未证实 AI 独立复现了攻击，因此不能把这些曲线当作已被实际攻破。

**「社区讨论」** 评论者 adrian\_b 转述 Menezes 的 \(2^N\)^\(1/3\) 假设，并提到 Bernstein 与 Lange 此前已发表过具有该复杂度的算法；dathinab 则质疑以密钥分级惯例推断 NSA 掌握秘密攻击的逻辑，认为按行业推荐逐级提高标准是很自然的做法。Kotlopou 对文中“截至 2026 年 11 月，LLM 有能力产出人类已发现的所有数学结果”这一说法提出疑问，认为其成立与否取决于 LLM 是依赖公开文献，还是主要依靠 Lean 自我对弈。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://en.wikipedia.org/wiki/Elliptic-curve_cryptography">Elliptic - curve cryptography - Wikipedia</a></li>
<li><a href="https://an.dywa.ng/ecc.html">Did AI rediscover a cryptographic attack NSA had known since ...</a></li>
<li><a href="https://www.anthropic.com/research/ecdsa-curve-origins">2026-10-17 — Claude 溯源 NIST 椭圆曲线种子：来自 lrand48</a></li>
<li><a href="https://an.dywa.ng/ecc.html">Did AI rediscover a cryptographic attack NSA had known since 2015?</a></li>
<li><a href="https://words.filippo.io/nsa-advisory/">What to Make of the NSA Advisory</a></li>
<li><a href="https://news.ycombinator.com/item?id=50762585">Did AI rediscover a cryptographic attack NSA had... | Hacker News</a></li>

</ul>
</details>

**标签**: `#cryptography`, `#elliptic curves`, `#AI for security`, `#NSA`, `#security research`

---

<a id="item-tech-news-7"></a>
### [一篇哲学评论：生成式 AI 如何累积「智识债务」](https://www.noemamag.com/intellectual-debt-after-generative-ai/) ⭐️ 7.0/10

Noema 杂志刊出一篇哲学评论，用「智识债务」（intellectual debt）这一概念分析生成式 AI 的长期代价：当人们让模型代替自己写作、思考或写代码时，虽然短期内省下了力气，却同时积累起对所用系统与观念之底层机制的理解缺口。文章的核心论点是，这笔债不会消失，只是被推给未来某个必须理解、修改或排查这些产出的时刻。需要说明的是，这是一篇概念性评论提出的分析框架，而非实证测量或技术发布。

hackernews · theanonymousone · 12月4日 07:24 · [社区讨论](https://news.ycombinator.com/item?id=50757517)

**「背景」** “智力债务”沿用软件工程中“技术债务”的隐喻：把当下省下的理解成本推迟到未来偿还，即系统给出的结论可以直接使用，但使用者说不清它为何成立、何时会失效。据这篇 Noema 文章所述，这一概念此前主要用于医院、征信机构等算法决策场景，而生成式 AI 让它进入日常知识工作，并延伸到文化内容的消费与生产环节。

**「影响」** 按该文的论证，采用生成式 AI 的团队并不会因为模型代劳而消除理解成本，只是把成本转移到系统需要维护、排错或交接的时候；也就是说，交付速度的提升要以可维护性为代价来交换。这一判断属于作者的概念推演，尚无量化证据支撑。

**「社区讨论」** 评论者 randcraw 提出一个反对意见：这笔技术债未必需要由人类偿还，如果未来软件的维护与演进主要由 AI agent 协调完成，偿债方就是 agent 而非人；他还质疑，若用于构建应用的知识已足以交付一个可用应用，这笔债是否真的存在。caidan 则从体验出发称，一旦把思考外包就很难停下，包括自称热爱编程的人在用 AI 写代码后彻底停止手写代码；pton\_xd 也表示随着对 LLM 的依赖加深，感觉自己的「品味」在退化。这些均为个人观点与主观体验，不构成共识或实证结论。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.noemamag.com/intellectual-debt-after-generative-ai/">Intellectual Debt After Generative AI</a></li>

</ul>
</details>

**标签**: `#generative AI`, `#intellectual debt`, `#AI philosophy`, `#software maintenance`, `#cognitive offloading`

---

<a id="item-tech-news-8"></a>
### [Linux dma-buf 拟用 dma\_shared\_buf 替代 scatterlist](https://lwn.net/Articles/1111121/) ⭐️ 7.0/10

Alistair Popple 发布了 v1 补丁系列，试图把 Linux 的 dma-buf 子系统从 scatterlist 迁移到新的 dma\_shared\_buf/dma\_addr\_list 接口。CPU 侧用 dma\_shared\_buf 的 phys\_vec 数组描述物理地址区间；调用 dma\_shared\_buf\_map\(\) 后返回面向设备的 dma\_addr\_list，其中只含设备可用地址和长度。由于不再依赖 page 结构，该方案可表示 P2PDMA 设备内存等没有 page 结构的内存，并让驱动无需接触源缓冲区的 page 信息；目前它仍是待评审的 v1 提案，所给材料未包含性能数据或合入结论。

rss · LWN.net · 12月4日 14:51

**「背景：scatterlist 为何老化」** scatterlist 最早随 SCSI 子系统在 1992 年的 Linux 0.98.6 中引入，用来在 CPU 与设备各自的地址空间中描述一次 DMA 传输，其条目以 struct page 指针加偏移、长度来表示内存。正因如此，它会把本应属于内存管理内部的 page 结构暴露给驱动，也无法表示根本没有 page 结构的内存（例如 P2PDMA 使用的设备内存），所以内核长期在推动摆脱它——正在进行中的 folio 转换目标之一就是减少对 page 结构的广泛依赖，块子系统如今已很少使用 scatterlist。dma-buf 子系统仍在使用 scatterlist，这正是 Alistair Popple 这组补丁要处理的对象。

**「对 dma-buf 使用者与驱动的影响」** 按该补丁集的设想，dma-buf 的导出方和使用方将不再传递 scatterlist／sg\_table，而是先填充 dma\_shared\_buf（以 phys\_addr\_t 物理地址加长度描述区间），再由 dma\_shared\_buf\_map\(\) 返回 dma\_addr\_list；设备驱动因此只拿到设备可用的地址与长度区间，不再获得 page 结构，也不再需要区分系统内存与另一台设备的内存，这正是支持 P2PDMA 等无 page 结构内存的前提。代价是现有依赖 scatterlist 的 dma-buf 路径需要迁移或与新接口并存。需要注意的是，这是 Alistair Popple 的 v1 补丁系列（邮件标识含 dmabuf\_shared\_buf\_v1），所给原文在讨论处即被截断，尚未提供合并状态、性能数据或完整转换范围，因此上述接口变化目前属于提案而非已落地能力。

**标签**: `#Linux kernel`, `#DMA`, `#dma-buf`, `#scatterlist`, `#memory management`

---

<a id="item-tech-news-9"></a>
### [千问开源 Qwen4-35B-A3B 多模态 MoE 模型](https://mp.weixin.qq.com/s/Mbuj_B5_cB-M-ZEtW_3_Ug) ⭐️ 7.0/10

12 月 4 日，千问团队在魔搭社区和 Hugging Face 发布了 Qwen4-35B-A3B 的模型权重，采用 Apache 2.0 协议，允许免费下载、部署和商用。该模型为原生多模态混合专家架构，支持 100 万词元上下文，每次推理激活 30 亿个参数。千问团队还称，量化版本可在单张显卡上运行；但此次公告未附基准测试、模型卡细节或独立验证结果。

telegram · zaihuapd · 12月4日 02:50

**「背景：A3B 命名与 Qwen4 架构的前身」** “35B-A3B”这一命名沿用自千问此前的稀疏混合专家产品线：Horizon 4 月 17 日的日报曾报道 Qwen3.6-35B-A3B，该模型总参数 350 亿、每次推理激活 30 亿，支持 256K 上下文并保留多模态理解能力。Horizon 8 月 27 日的日报则记录 Qwen3.8-Flash-Next 已作为“Qwen4 架构预览”开源，原生上下文 262K、可扩展至 1M。此次 Qwen4-35B-A3B 沿用 Qwen4 代际命名，并把上下文规格提高到百万词元。

**「对开发者的直接影响」** 对开发者而言，Apache 2.0 协议意味着权重可直接下载用于商用部署和二次微调，无需额外授权谈判；该模型采用混合专家架构，每次推理只激活 30 亿参数，推理成本主要随激活参数而非 350 亿总参数增长。千问团队称量化版本可在单张显卡上运行，第三方视频则称量化后约 18GB 显存即可运行，但该说法尚未得到官方模型卡证实。由于发布公告未附基准测试和模型卡细节，团队在替换现有模型前，仍需自行验证该模型在百万词元上下文下的实际表现与显存开销。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://qwen.ai/blog?id=qwen3.8-flash-next">2026-08-27 — Qwen3.8-Flash-Next：新架构以 1/9 成本超越 Qwen3.7-Plus</a></li>
<li><a href="https://qwen.ai/blog?id=qwen3.6-35b-a3b">2026-04-17 — Qwen3.6-35B-A3B：面向代理式编程的开源权重 AI 模型现已公开</a></li>
<li><a href="https://www.youtube.com/watch?v=iVrWgGR-taA">Alibaba&#x27;s Qwen 4 35 B - A 3 B IS HERE! (7x Faster, 18GB...) - YouTube</a></li>

</ul>
</details>

**标签**: `#Qwen`, `#open-source AI`, `#multimodal models`, `#Mixture-of-Experts`, `#LLM release`

---

<a id="item-tech-news-10"></a>
### [Chrome 计划 2027 年停止信任 ECDSA P-256 证书](https://blog.google/security/keeping-https-connections-safe-in-chrome/) ⭐️ 7.0/10

Chrome 安全团队宣布，从 2027 年 3 月 15 日起，Chrome 将停止信任使用 ECDSA P-256 密钥的 CA；证书链位于这类 CA 下的网站必须更换证书，否则访问时会看到全屏警告。该措施目前是面向未来生效日的政策公告，并非已经生效的拦截。同日 Mozilla 表示，因美国国家安全局建议尽快迁移后量子密码，Firefox 将调整密钥共享配置：在无法使用混合后量子方案时优先 P-384 而非 P-256。

telegram · zaihuapd · 12月4日 06:27

**「背景」** HTTPS 的信任是分级建立的：浏览器信任根 CA，再由证书链中的 CA 密钥为下级 CA 或网站证书签名，因此 CA 密钥使用什么算法，属于浏览器信任策略的一部分。ECDSA P-256（secp256r1）是 Web 上常见的椭圆曲线密钥类型；Chrome 此次针对的是证书链中 CA 使用的 P-256 密钥，而不是所有使用 P-256 的终端实体证书。

**「证书链运营方的期限压力」** 凡证书链锚定在使用 ECDSA P-256 密钥的 CA 下的站点，需在 2027 年 3 月 15 日前向该 CA 重新签发证书或迁移到其他 CA，否则 Chrome 用户会看到全屏警告页；受影响的是一整条 CA 链下的所有站点，而非单张证书。与 Chrome 不同，Mozilla 并未给出自己的不信任日期，只表示会先与受影响的 CA 协调、之后再公布 Web PKI 计划，因此目前带硬性截止时间的只有 Chrome 的时间表。Firefox 的改动属于 TLS 密钥交换优先级调整——在无法使用混合后量子方案时优先 P-384 而非 P-256——并不等同于不信任 P-256 证书，运维方不应把两者混为一谈。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://blog.google/security/keeping-https-connections-safe-in-chrome/">Keeping HTTPS Connections Safe in Chrome</a></li>
<li><a href="https://thehackernews.com/2026/12/google-chrome-to-distrust-p-256-ca-keys.html">Google Chrome to Distrust P - 256 CA Keys in March 2027 Amid...</a></li>
<li><a href="https://thehackernews.com/2026/12/google-chrome-to-distrust-p-256-ca-keys.html">Google Chrome to Distrust P - 256 CA Keys in March 2027 Amid...</a></li>
<li><a href="https://blog.mozilla.org/en/mozilla/post-quantum-transition/">Accelerating Mozilla &#x27;s post - quantum cryptography transition</a></li>

</ul>
</details>

**标签**: `#Chrome`, `#ECDSA P-256`, `#后量子密码`, `#HTTPS/TLS`, `#浏览器安全`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [GPU 走私的贸易数据证据与中美双向依赖](https://newsletter.semianalysis.com/p/no-red-flags-jensen-is-back-but-things) ⭐️ 6.0/10

rss · SemiAnalysis · 12月4日 22:19

**「背景」** 在作者看来，AI 已进入政府直接介入的阶段：黄仁勋被叫到国会听证，美国对华芯片管制持续加码，但管制是否奏效、代价由谁承担，缺乏可公开核查的证据。

**「方案」** 作者的核心证据是贸易统计错位：中国报告的台湾服务器进口额约为台湾记录出口额的 75 倍，因为台湾按发货目的地、中国按原产国统计，经马来西亚、印尼中转的货物被记成台湾芯片，即其所谓“无国界 GPU”。他承认进出口数据本就有偏差，但用单价排除普通服务器——中转地单位价值折算约 35 万–45 万美元，作者认为只有 AI 加速器能达到这一价位。政策上他预计美国将把 BIS 的 IFR 写入法律（RASA）并扩大晶圆设备管制（MATCH）；中国已用镓、锗、锑和稀土许可反制，釜山会晤后虽暂停部分措施，却把期限分别压到 2027 年 1 月和 1 月 27 日。作者更强调相互依赖：光模块、冷板等供应链仍靠中国，而开源内核带来可测收益——DeepGEMM 让 B300 在 SGLang 上吞吐提升 3 倍，WideEP/DeepEP 令 GB200 NVL72 达单节点 B200 的 5 倍、GB300 NVL72 对 H100 达 100 倍，替换 PyTorch 回退内核后 MI355X 月内提升超 100 倍。但 1.5GW 的估算、方法与全部预测都在付费墙后或被截断，只能视为作者主张。

**「启示」** 作者的结论是：走私规模被统计口径掩盖，而脱钩并非单向施压——切断中国研究者使用美国 GPU，也会拖慢让美国芯片变快的软件，因此旧现状不会回来，代价由双方共担。

**标签**: `#export-controls`, `#semiconductor-supply-chain`, `#trade-data-analysis`, `#GPU-inference-optimization`, `#open-source-kernels`

---

<a id="item-tech-blog-2"></a>
### [亚马逊 Annapurna 自研芯片走向对外销售](https://newsletter.semianalysis.com/p/the-everything-store-now-sells-annapurna) ⭐️ 5.0/10

rss · SemiAnalysis · 12月4日 04:01

**「背景」** 亚马逊在 2025 年 12 月把自研芯片团队 Annapurna 划入直接向 CEO Andy Jassy 汇报、拥有独立损益的组织，并在 2026 年 Q3 财报电话会上确认 Trainium3 将于次年对外销售。SemiAnalysis 以此为线索，梳理 Re:Invent 2026 的芯片发布。

**「方案」** 作者称 Trainium3 已在 InferenceX 上展现出优于 GB300 的每美元性能，微基准也印证了它“为机器学习从零设计”的思路。最出人意料的新品 Trainium3SR 是 SRAM 低延迟解码芯片，直接对标 Cerebras CS-3/CS-4 以及 Nvidia 通过 200 亿美元授权获得的 Groq 3 LPX：它的每芯片、每机架 SRAM 明显更多，并用 DRAM 池承载 KVCache，而 Nvidia 让 LPX 避开 attention 层，迫使客户采用 AFD。AWS 内部只按 BOM 成本计价，Nvidia 客户却要承担 70% 以上的毛利率，作者据此认为亚马逊有充足的降价空间。模型侧，Amazon Ergo 是 1.1T 参数 MoE（55B 激活、256 选 8 加 1 个共享专家、GQA、滑动窗口与全局注意力 3:1），架构刻意保守，用 ReLU² 取代 SwiGLU 以省去一次门控投影，并便于算子融合。Trainium4 只给出最高 1152 卡扩展域，尚未流片；Graviton5 的 X9gdz 靠每插槽关掉一半核心把频率推到 3.75 GHz（+14%），声称 EDA 负载最多领先 5 GHz 的 AMD EPYC Turin-HF 29%，但对手是 2024 年的 Zen 5，作者提醒 Zen 6 Venice 很可能夺回优势。

**「启示」** 作者的核心判断是，Annapurna 已从追随者成长为能在训练和推理上与商用芯片正面竞争的产品线，独立损益加上外售策略，使亚马逊有机会用成本结构优势切走竞争对手的高毛利。不过，最强的性能结论大多缺乏公开数据支撑。

**标签**: `#AI accelerators`, `#custom silicon`, `#Trainium`, `#Graviton`, `#model architecture`

---