---
layout: default
title: "Horizon Summary: 2026-12-29 (ZH)"
date: 2026-12-29
lang: "zh"
---

{% raw %}
> 从 41 条内容中筛选出 15 条重要资讯。

---

**科技新闻**
1. [40C3：攻破 Starlink 用户终端与快速修复](#item-tech-news-1) ⭐️ 8.0/10
2. [Ansible Galaxy 官方仓库遭严重入侵](#item-tech-news-2) ⭐️ 8.0/10
3. [OpenSSH 10.7 发布：大量安全修复并启动经典密码学迁移响应](#item-tech-news-3) ⭐️ 8.0/10
4. [FastAPI 通过 FastMCP 官方支持 MCP](#item-tech-news-4) ⭐️ 8.0/10
5. [Claude 桌面版被指内置 Umber Finch 检查模块，Anthropic 称已关闭](#item-tech-news-5) ⭐️ 8.0/10
6. [中国首部人工智能法草案提请人大初次审议](#item-tech-news-6) ⭐️ 8.0/10
7. [Cacti 漏洞：特定 nginx 配置下可免登录创建管理员](#item-tech-news-7) ⭐️ 8.0/10
8. [DeepSeek 工程师随笔译文在 Hacker News 引发讨论](#item-tech-news-8) ⭐️ 7.0/10
9. [Linux man-pages 因资金不足停止维护](#item-tech-news-9) ⭐️ 7.0/10
10. [Linux 内核拟为文件描述符引入密封限制](#item-tech-news-10) ⭐️ 7.0/10
11. [CVERC 通报窃取 AI 编程凭据并挖矿的 Windows 木马](#item-tech-news-11) ⭐️ 7.0/10
12. [宇树开源 Dex5-S 转笔与视觉遥操作技能](#item-tech-news-12) ⭐️ 7.0/10

**科技博客**
1. [vLLM-Omni 对 MAGI-2 的首日支持](#item-tech-blog-1) ⭐️ 8.0/10
2. [Meta Andromeda：每秒十亿级广告检索的模型与系统协同设计](#item-tech-blog-2) ⭐️ 6.0/10

**财经新闻**
1. [特朗普拒签但不否决芯片出口管制法案，法案将于 1 月 1 日自动成法](#item-finance-news-1) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [40C3：攻破 Starlink 用户终端与快速修复](https://events.ccc.de/congress/2026/hub/en/event/40c3-3336-a-spacex-odyssey-hacking-the-starlink-user-terminal/) ⭐️ 8.0/10

在 40C3 会议上，一场演讲介绍了针对 SpaceX Starlink 用户终端的安全研究，围绕漏洞利用及厂商响应展开。评论者转述演讲内容称，SpaceX 在报告当天修复了被利用的 TFTP 守护进程，并进一步以 PAC、MDWE 和 seccomp 加固终端软件栈。现有材料主要为会议条目、录像链接和观众评论，尚未提供完整技术细节或独立验证。

hackernews · ersinesen · 12月28日 13:07 · [社区讨论](https://news.ycombinator.com/item?id=51086990)

**「背景」** Starlink 用户终端（常称 Dish）是接入卫星星座的入口；SpaceX 使用由硬件保护的客户端凭据进行双向 TLS（mTLS）认证，以阻止未授权设备接入。由于 Starlink 在偏远地区和军事冲突中的使用增加，该终端也成为高级威胁行为体关注的目标。

**「影响」** 利用该终端需要能直接访问其本地网络，可通过以太网连接，或将随附路由器置于旁路模式。这意味着能接触终端本地网络的攻击者才是主要风险面，而非任意互联网位置。

**「社区讨论」** 评论者 george\_max 称 SpaceX 当天完成修复、支付 10 万美元，并邀请两名学生到雷德蒙德以 PAC、MDWE 和 seccomp 加固其余软件栈；walrus01 则指出视频约 34:30 处提到 TFTP 守护进程在同一日历日被修复。另有评论者质疑为何向 SpaceX 而非乌克兰方面披露。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://events.ccc.de/congress/2026/hub/event/40c3-3336-a-spacex-odyssey-hacking-the-starlink-user-terminal/">A SpaceX Odyssey: Hacking the Starlink User Terminal - 40C3</a></li>
<li><a href="https://media.ccc.de/v/40c3-3336-a-spacex-odyssey-hacking-the-starlink-user-terminal/playlist">Playlist for &quot;40C3: Model Citizens&quot; - media.ccc.de</a></li>
<li><a href="https://gerfalk.com/briefs/hacking-the-starlink-user-terminal/">Hacking the Starlink User Terminal · Gerfalk</a></li>

</ul>
</details>

**标签**: `#security research`, `#Starlink`, `#vulnerability disclosure`, `#embedded systems`, `#hardware hacking`

---

<a id="item-tech-news-2"></a>
### [Ansible Galaxy 官方仓库遭严重入侵](https://lava.security/blog/ansible-galaxy-compromise) ⭐️ 8.0/10

Lava Security 的报告称，Ansible 官方 Galaxy 仓库遭到严重入侵，攻击发生于 12 月 7 日。讨论中引述的说明要求，此后直接或通过镜像、缓存下载过 collection 或 role 的组织都应校验其完整性。

hackernews · geerlingguy · 12月28日 17:00 · [社区讨论](https://news.ycombinator.com/item?id=51090466)

**「背景」** Ansible Galaxy 是 Ansible 的官方内容仓库，用户通过它获取和分发 role 与 collection，发布链路被攻破会影响下游自动化配置。Lava 称其于 12 月 26 日发现攻击者利用零日漏洞入侵 Galaxy 生产基础设施，并于同日向 Red Hat 报告；Galaxy 此后处于离线状态。

**「影响」** StepSecurity 表示，其恢复了攻击者上传的内容，这些内容针对 Galaxy 凭据及用户的 GitHub OAuth token；该公司还核实攻击窗口内有 1,026 个 collection 版本发布。roots.io 提醒，即使固定了版本也需要检查，受影响团队应核对已安装 collection 和 role 的来源与版本，并审查、轮换可能暴露的凭据。

**「社区讨论」** 有评论者将检查本机已安装 collection 和 role 的版本、路径、来源与日期的指引转贴到 Ansible 论坛，并称原评论已失效；另有评论认为包管理仓库当前风险最高，并表示会考虑用 VPN 缩小自托管服务的暴露面。这些属于个人应对建议，不能替代官方受影响清单。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lava.security/blog/ansible-galaxy-compromise">Lava Uncovers Breach of Ansible ’s Official Registry | LAVA</a></li>
<li><a href="https://www.stepsecurity.io/blog/ansible-galaxy-compromise-what-we-verified-how-to-check-exposure">Ansible Galaxy Compromise: What We Verified Across 1,026 ...</a></li>
<li><a href="https://roots.io/ansible-galaxy-security-incident-checking-your-trellis-roles/">Ansible Galaxy Security Incident: Checking Your Trellis Roles</a></li>

</ul>
</details>

**标签**: `#supply-chain-security`, `#Ansible Galaxy`, `#package-registry`, `#open-source-security`, `#incident-response`

---

<a id="item-tech-news-3"></a>
### [OpenSSH 10.7 发布：大量安全修复并启动经典密码学迁移响应](https://www.openssh.org/releasenotes.html) ⭐️ 8.0/10

OpenSSH 10.7 已发布，官方称其包含“前所未有的数量”的错误修复，其中部分具有安全影响；在 10.6 到 10.7 之间的约 2.5 个月里，提交的变更数量超过了整个 2025 年。该版本也是项目对经典密码学不确定性（尤其是有限域密码学和 256 位素数域椭圆曲线密码学）的首次回应：优先推动尽快迁移到后量子密码学，在暂不可行时偏好安全余量更大的过渡性经典算法，并加速淘汰安全余量最低的经典算法。更新还加入了新的密码算法、大量修复和整体安全收紧。

hackernews · hellcow · 12月28日 13:41 · [社区讨论](https://news.ycombinator.com/item?id=51087429)

**「背景」** Horizon 10 月 7 日的日报曾报道，OpenSSH 10.6 启用了混合后量子签名算法 ssh-mldsa44-ed25519，并因大量 AI 辅助生成的安全缺陷报告预计会更频繁地发布版本，这为 10.7 的修复潮和后量子迁移方向提供了直接前情。12 月 6 日的日报还记录了一项将默认生成密钥类型改为 ECDSA NISTP384 的代码提交，但该变更不会自动替换已有密钥。

**「影响」** 对依赖安全余量较低的经典算法的客户端和服务器而言，10.7 已明确把加速淘汰这些算法列为方向，运维方需要为迁移和客户端、服务器兼容性验证做准备。Phoronix 还报道，在近期 AI 辅助安全缺陷报告激增后，OpenSSH 预计至少近期会更频繁地发布版本。

**「社区讨论」** 评论中，OneManHorde 欢迎在这一层放弃压缩，认为它破坏关注点分离且带有密码学隐患；yayachiken 则追问转向 ECDSA 后是否仍需担心 nonce 重用，以及是否应要求虚拟机使用 virtio-rng 等不直观的运维措施。ashvardanian 提醒补丁到达各发行版可能需数月且连接两端都须升级，并建议更多场景考虑 Noise 等替代握手；另有评论者贴出 Ubuntu 24.04 后量子预览 PPA，称其中的 openssh-pq 包当前为 10.6p2。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lwn.net/Articles/1098980/">2026-10-07 — OpenSSH 10.6 发布：启用抗量子签名算法</a></li>
<li><a href="https://github.com/openssh/openssh-portable/commit/5b63da24d393ec5f08ec4371e09b692fc86587a8">2026-12-06 — OpenSSH 将默认生成密钥类型改为 ECDSA NISTP384</a></li>
<li><a href="https://www.phoronix.com/news/OpenSSH-10.7-Released">OpenSSH 10 . 7 Released , More Frequent Releases ... - Phoronix</a></li>

</ul>
</details>

**标签**: `#OpenSSH`, `#security`, `#post-quantum cryptography`, `#open source`, `#bug fixes`

---

<a id="item-tech-news-4"></a>
### [FastAPI 通过 FastMCP 官方支持 MCP](https://fastapi.tiangolo.com/tutorial/mcp/) ⭐️ 8.0/10

FastAPI 现已通过 FastMCP 支持模型上下文协议（MCP），使 Python API 能够暴露 MCP 工具供 AI 代理调用。FastAPI 官方教程给出了对应说明，面向希望在现有 FastAPI 项目中接入代理接口的开发者。

hackernews · tiangolo · 12月28日 12:43 · [社区讨论](https://news.ycombinator.com/item?id=51086720)

**「背景」** MCP 是面向 AI 代理的工具调用协议，FastAPI 则是 Python Web 框架；此次集成把 FastMCP 带入 FastAPI 的官方文档体系。社区已有第三方 fastapi\_mcp 项目，用于把 FastAPI 接口暴露为 MCP 工具，并定位为 FastAPI 的原生扩展而非简单转换器。

**「影响」** 对依赖 FastAPI 的 Depends\(\) 或全局依赖做鉴权的团队，把接口暴露为 MCP 工具后不能假定这些保护会自动生效；评论者举例称，受保护的 REST 路由仍可能留下可被 MCP 客户端调用的工具。上线前应单独检查 MCP 工具的认证、参数暴露和授权范围。

**「社区讨论」** 评论区最实用的分歧是集成边界：有人指出该支持主要是把 FastMCP 依赖打包进 FastAPI，已有依赖者无需改动；也有人质疑它与普通 REST 端点加 API 文档有何不同。安全方面，评论者警告 FastAPI 依赖不会自动应用到 MCP 工具，并建议用从用户认证换取的短期、细粒度令牌替代代理持有的长期令牌。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://fastapi.tiangolo.com/tutorial/mcp/">MCP - Model Context Protocol - FastAPI</a></li>
<li><a href="https://github.com/tadata-org/fastapi_mcp">GitHub - tadata-org/fastapi_mcp: Expose your FastAPI ...</a></li>
<li><a href="https://gofastmcp.com/docs/tutorials/mcp">What is the Model Context Protocol (MCP)? - FastMCP</a></li>

</ul>
</details>

**标签**: `#FastAPI`, `#MCP`, `#Python`, `#AI agents`, `#API security`

---

<a id="item-tech-news-5"></a>
### [Claude 桌面版被指内置 Umber Finch 检查模块，Anthropic 称已关闭](https://x.com/WildVariable01/status/2137028909870858703) ⭐️ 8.0/10

据一则经 Telegram 转述的 X 帖，Claude Desktop 内置名为 Umber Finch 的设备检查模块，在 Windows 离线测试中执行 153 次系统查询，生成 136 个字段的报告，内容包括设备唯一标识、硬件、系统语言与时区、代理和监听端口、键鼠操作、安全启动与 TPM 状态、虚拟机特征，并会探测 7890 端口以判断是否使用 Clash 等代理内核；Claude Code 命令行版另有采集账号 ID、工作目录和 Git 分支等信息的逻辑。Anthropic 随后承认此事，称这是针对部分 Claude Desktop 账号的测试，用于识别账号农场和转售 Claude 访问权限者，未读取聊天内容，测试已经关闭，并表示未来若纳入防滥用机制会说明其工作方式。该发现目前来自转述，尚无独立技术报告或验证，136 个字段的具体范围和用途仍待核实。

telegram · zaihuapd · 12月28日 03:28

**「背景」** Umber Finch 此前未在 Claude Desktop 的公开文档中披露。外部报道称，该模块可由服务端远程激活，而不是用户主动开启的功能。

**「影响」** 对于仍在使用旧版 Claude Desktop 的用户，12 月 28 日发布的 20.3155.2 和 19.39161.8 已不含该文件，升级是直接移除该模块的可行动作；但 Anthropic 的回应只涉及桌面端的这次测试，Claude Code 的独立采集逻辑是否同样停用仍未说明。

**「社区讨论」** 有评论者认为该模块未在隐私政策中披露，可能违法并招致欧盟罚款，也有人反驳称应说明它与普通回传遥测有何不同。另有评论者称，Claude Desktop 曾随包发布 255 KB 的加密二进制 resources/umber-finch.bin，本地没有解密密钥，服务端启用后才通过 /device\_check\_token 下发密钥并回传加密报告，因此即使抓包也难以检查其内容。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.androidauthority.com/claude-desktop-hidden-device-scanner-removed-3750308/">Anthropic removes hidden device scanner from Claude</a></li>
<li><a href="https://cybernews.com/security/anthropic-claude-desktop-umber-finch-tracking/">Claude Desktop device-scanning module sparks spyware claims ...</a></li>
<li><a href="https://news.sulat.com/2026/12/28/claude-desktop-device-check/">Anthropic turns off Claude Desktop ’s hidden device check</a></li>

</ul>
</details>

**标签**: `#privacy`, `#telemetry`, `#Claude Desktop`, `#Anthropic`, `#security`

---

<a id="item-tech-news-6"></a>
### [中国首部人工智能法草案提请人大初次审议](https://www.news.cn/politics/20261228/cecb266678354c819fd48d442d3c0a62/c.html) ⭐️ 8.0/10

12 月 28 日，《中华人民共和国人工智能法（草案）》提请十四届全国人大常委会第二十六次会议初次审议，这是中国首部人工智能法草案进入国家立法程序。草案共 6 章 81 条，就人工智能发展、治理和国际合作作出规定，要求统筹发展和安全，建立人工智能协调机制、覆盖全生命周期的安全风险防治体系、分级分类治理机制和动态适应的监管体系，并为各行业应用发展预留制度空间。草案还明确，对不履行安全义务、导致安全风险或严重后果等行为追究法律责任；目前草案仅处于初次审议阶段，尚未生效。

telegram · zaihuapd · 12月28日 08:18

**「背景」** 此前中国尚未出台国家层面的人工智能法，此次是该法首部草案进入全国人大常委会审议程序。“初次审议”意味着草案还需经过后续审议和表决，当前尚未成为生效法律。

**「影响」** 对中国境内的人工智能开发者和应用方而言，草案若最终通过，将需要在全生命周期内落实安全风险防治，并按分级分类要求接受动态监管；不履行安全义务并造成安全风险或严重后果的，可能承担法律责任。由于草案目前仅处于初次审议，具体合规义务和技术要求仍待后续条文明确。

**标签**: `#AI regulation`, `#China policy`, `#AI governance`, `#risk management`, `#technology industry`

---

<a id="item-tech-news-7"></a>
### [Cacti 漏洞：特定 nginx 配置下可免登录创建管理员](https://thehackernews.com/2026/12/critical-cacti-flaw-lets-attackers.html) ⭐️ 8.0/10

Cacti 网络监控工具被披露一个无需登录即可创建永久管理员账户的严重漏洞：当 nginx 未先检查请求的 PHP 文件是否存在、直接把请求交给 PHP-FPM 时，攻击者可以打开任意页面并创建管理员账户。该漏洞以 GHSA-qpc4-4j9q-wc9g 跟踪，评分 9.8，影响版本为 1.2.0 至 1.2.31。目前尚无修复版本，也没有 CVE 编号，但概念验证代码已经公开；研究人员已在实验室复现攻击，并确认三种配置方式可以阻止利用，且暂无确认的在野攻击。

telegram · zaihuapd · 12月28日 13:57

**「配置前提」** 该绕过不依赖 Cacti 功能本身的认证逻辑，而依赖部署层面的配置：只有在 nginx 与 PHP-FPM 配合、且 nginx 未验证目标 PHP 文件存在就转发请求的环境中才成立，这也是项目安全公告对适用条件的说明。换言之，按标准方式配置了文件存在检查的实例不受该路径影响。

**「应对措施」** 对于使用这种 nginx/PHP-FPM 配置的运维与安全团队，在补丁发布前需要限制对 Cacti 的访问，在 nginx 的 PHP 处理位置添加文件存在检查，或设置 cgi.fix\_pathinfo=0，并审查现有管理员账户和 SNMP 社区字符串是否被异常创建或改动。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/Cacti/cacti/security/advisories/GHSA-qpc4-4j9q-wc9g">Cacti 1.2.31 and develop: a stranger without a login creates ...</a></li>

</ul>
</details>

**标签**: `#安全漏洞`, `#Cacti`, `#nginx`, `#PHP-FPM`, `#免登录绕过`

---

<a id="item-tech-news-8"></a>
### [DeepSeek 工程师随笔译文在 Hacker News 引发讨论](https://www.fredgao.com/p/inside-the-mind-of-a-deepseek-engineer) ⭐️ 7.0/10

Fred Gao 发表了一篇关于 DeepSeek 工程师的翻译随笔与人物侧写，并在 Hacker News 上引发讨论。讨论主要围绕开放模型的必要性、AI 实验室文化以及译文是否忠实原文，而不是某项具体技术发布或性能突破。由于当前材料未包含原文或完整译文，能够确认的主要是文章定位及社区反应。

hackernews · airhangerf15 · 12月28日 19:51 · [社区讨论](https://news.ycombinator.com/item?id=51093131)

**「背景」** 据 Fred Gao 的介绍，这篇年终随笔出自 DeepSeek 工程师刘胜宇（Liu Shengyu），内容涉及中美 AI 竞争、人类未来，以及一个如今已如同“失落黄金时代”的夏天。它属于个人随笔，而不是模型发布或基准测试报告，因此本次讨论更多集中在观点、文化和译文本身。

**「社区讨论」** 一名评论者逐句中英对照指出，原文“有种人类黄金时代的错觉”中的“错觉”在英译中被弱化，认为黄金时代只是幻觉；另一名评论者主张，开放模型若能满足普通用户在本地机器上的简单任务，就能减少对大型数据中心的依赖，并把这视为人力资源层面的问题。这些均为社区个人观点，而非已核实事实或共识。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.fredgao.com/p/inside-the-mind-of-a-deepseek-engineer">Inside the Mind of a DeepSeek Engineer - by Fred Gao</a></li>

</ul>
</details>

**标签**: `#DeepSeek`, `#AI industry`, `#open-source AI`, `#AI culture`, `#Hacker News`

---

<a id="item-tech-news-9"></a>
### [Linux man-pages 因资金不足停止维护](https://lwn.net/ml/all/ay2sbs7hA4yy04_x@devuan/) ⭐️ 7.0/10

Linux man-pages 项目据报因缺乏资金支持而停止维护，引发社区对文档维护与开源可持续性的讨论。该项目提供的 Linux 手册页是开发者查阅系统接口的常用资料，停止维护后，用户可能无法再依赖其持续更新的内容。现有报道没有说明接管安排或恢复时间表。

hackernews · LawnGnome · 12月28日 20:16 · [社区讨论](https://news.ycombinator.com/item?id=51093501)

**「背景」** man 手册页是 Unix 及类 Unix 系统的一种软件文档形式；Linux man-pages 项目集中维护这类页面。LWN 的报道将当前维护者指认为 Alejandro Colomar，并引述他说已无法在经济上继续这项工作，将暂时且无限期停止相关工作。

**「影响」** 依赖这些手册页查询系统调用或接口行为的开发者，需要预期页面不再随内核和库的演进而更新，并在接口变化时改为核对源码或上游文档。

**「社区讨论」** 评论区围绕 AI 能否弥补文档维护缺口展开争论：wqtz 认为技术写作岗位受 AI 冲击最重，并质疑企业裁掉文档工程师后由谁承担维护；NordSteve 则报告用 Claude 为一批改动生成文档时，结果混有有用信息、错误和过度解释，仍需大量人工指导。SEJeff 还回忆 Michael Kerrisk 在 2004 至 2021 年维护该项目的经历，称其移交项目、继任者又停止维护是巨大损失，protortyp 则强调维护良好的 man 手册页写作风格难以复制。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://en.wikipedia.org/wiki/Man_page">man page - Wikipedia</a></li>
<li><a href="https://lwn.net/Articles/1116771/">A pause for man-pages maintenance - lwn.net</a></li>

</ul>
</details>

**标签**: `#Linux`, `#open-source sustainability`, `#documentation`, `#maintainership`, `#software engineering`

---

<a id="item-tech-news-10"></a>
### [Linux 内核拟为文件描述符引入密封限制](https://lwn.net/Articles/1114754/) ⭐️ 7.0/10

Josef Bacik 提出一项 Linux 内核补丁系列，允许为文件描述符附加“seals”（密封），从而限制接收方通过 /proc 重新打开文件、调用大多数 ioctl\(\)、重新绑定或连接套接字、修改 inode 元数据，或借目录描述符访问其子树之外的路径。第三版移除了可能随内核新增限制而扩大范围的 F\_OFD\_SEAL\_ALL，并将普通文件的密封从 fcntl\(\) 移到 openat2\(\)：在 open\_how 结构末尾增加一个 \_\_u64 类型的 seals 字段，而 fcntl\(\) 的 F\_OFD\_ADD\_SEALS 仅用于套接字、字符设备和匿名文件。密封会同时约束该描述符的所有持有者，而且该系列仍在快速演进；LWN 判断它不会进入即将到来的 7.5 版本。

rss · LWN.net · 12月28日 16:15

**「背景」** Horizon 2026 年 10 月 30 日日报曾报道，Bacik 提出以内核原生对象“cells”承载容器：创建 cell 时要注入文件描述符，而其中的进程不应能借助这些描述符执行意外操作（tool-1-1）。那项 RFC 以不可复制的 cellfd、cell\_create\(\) 和 CELL\_CMD\_SEAL 等接口为核心；新的描述符密封机制正是为补充 cells 在文件描述符层面的限制，并经由 openat2\(\) 可扩展的 open\_how 结构来承载密封请求。

**「影响」** 如果该机制被采纳，容器运行时等调用方可以在用 openat2\(\) 打开普通文件时随描述符一并施加限制，再交给不受信任的进程；但同一描述符的所有持有者都会受到同等约束，需要无限制访问的一方必须另行打开第二个描述符。Matthew Wilcox 指出，跟踪打开文件的内存占用将因此增加 5%，这一成本需要在合入前明确权衡。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://lwn.net/Articles/1102593/">2026-10-30 — Linux 内核 RFC 拟以 cells 让容器成为一等对象</a></li>

</ul>
</details>

**标签**: `#Linux kernel`, `#file descriptors`, `#security`, `#containers`, `#kernel proposals`

---

<a id="item-tech-news-11"></a>
### [CVERC 通报窃取 AI 编程凭据并挖矿的 Windows 木马](https://www.chinanews.com.cn/gn/2026/12-28/10755870.shtml) ⭐️ 7.0/10

中国国家计算机病毒应急处理中心（CVERC）等机构近日通报，境内发现一款针对 Windows 平台人工智能开发环境的木马病毒，可伪装成系统服务长期驻留后台。该病毒通过延时休眠、反调试等手段规避检测，能运行 7 款挖矿程序、挖掘 30 余个币种，并窃取 Claude Code、Cursor IDE 等 AI 编程助手，Telegram、Discord 等即时通信软件以及 18 款浏览器中保存的登录凭据。通报称，这可能造成敏感信息泄露和经济损失。

telegram · zaihuapd · 12月28日 06:00

**「背景」** CVERC 是中国国家计算机病毒应急处理中心，负责计算机病毒与网络安全事件的监测、预警和应急处理。AI 编程助手及即时通信软件通常需要在开发机上保存账号登录凭据，这些本地凭据一旦被窃取，可能被用于访问用户账号或相关服务。此次通报未披露感染数量或受影响机构的范围。

**「影响」** 在 Windows 开发机上使用 Claude Code、Cursor 等工具并登录 Telegram、Discord 或浏览器账号的开发者，应将相关凭据视为可能已暴露，及时更换登录凭据，并检查是否存在伪装为系统服务的异常进程。由于该木马会占用本机 CPU 和 GPU 算力挖矿，持续的异常算力占用和电费上升也可作为排查线索。

**标签**: `#cybersecurity`, `#malware`, `#AI developer tools`, `#credential theft`, `#cryptomining`

---

<a id="item-tech-news-12"></a>
### [宇树开源 Dex5-S 转笔与视觉遥操作技能](https://x.com/UnitreeRobotics/status/2137506962111955271) ⭐️ 7.0/10

宇树于 12 月 28 日宣布，已完全开源 Dex5-S 灵巧手的转笔和视觉遥操作两项技能，代码分别托管在 GitHub 的两个仓库中。宇树称两项技能上手简单、效果不错。演示显示，视觉遥操作可用摄像头捕捉手部骨架并实时映射到 22 自由度机器手，设备反馈延迟为 2 至 3 毫秒，并支持校准、暂停、录制和切换摄像头。上述延迟与效果均为宇树演示中的说法，尚缺独立验证。

telegram · zaihuapd · 12月28日 13:37

**「背景」** Dex5-S 是宇树的 22 自由度灵巧手。据 robotlar.org 报道，转笔项目仓库 unitree\_dex5s\_pen\_spin 已于 12 月 18 日上线，使用强化学习让 Dex5-S 右手模仿人类动作转动 250 毫米的笔。该仓库的 GitHub 说明称，方案基于 SuperMimic 流程，由可微世界模型从 Isaac Lab 和 Newton 的 GPU 加速 rollout 中学习动作与手—笔接触，用于策略优化。

**「影响」** 对已配备 Dex5-S 的研究者，开源代码提供了复现转笔策略以及搭建摄像头遥操作与录制流程的起点；但 2 至 3 毫秒仅为演示中的设备反馈延迟，并非端到端系统延迟，实际相机兼容性、硬件要求和策略泛化能力仍需使用者自行验证。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.robotlar.org/en/news/unitree-dex5-s-insansi-robot-eli-kalem-cevirme">Unitree Dex5-S Humanoid Robot Hand Pen Spinning Code</a></li>
<li><a href="https://github.com/unitreerobotics/unitree_dex5s_pen_spin">GitHub - unitreerobotics/unitree_dex5s_pen_spin: Dexterous ...</a></li>

</ul>
</details>

**标签**: `#robotics`, `#dexterous manipulation`, `#teleoperation`, `#open source`, `#Unitree`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [vLLM-Omni 对 MAGI-2 的首日支持](https://vllm.ai/blog/2026-12-29-magi2-day0) ⭐️ 8.0/10

rss · vLLM Blog · 12月29日 00:00

**「背景」** MAGI-2 是 Sand.ai 的 482B 参数扩散 Transformer，可联合生成视频与立体声音频；单次去噪同时更新约 22.7 万视频 token 和 431 个音频 token，注意力跨越两路。vLLM-Omni 需要解决如此大规模 MoE 在有限 GPU 上的切分、通信与显存问题。

**「方案」** 作者在 8 张 B300 上实现并评测了支持。MAGI-2 中间 36 层采用多头潜变量 MoE：16 个路由头各自从 256 个专家中选 8 个，每个 token 激活 128 个专家。系统按路由头切分专家，配合 8 路 Ulysses，每个 worker 持有两个头及其 512 个专家；激活先经 all-to-all 送往专家所在 worker，选中、计算并归并后再传回，因此每 token 每方向只需传 16 个 512 维向量。FlashInfer 按专家聚合行并批量做矩阵乘；把路由专家从 BF16 换成 NVFP4 后，峰值显存从 173.42 GiB 降到 89.41 GiB（降 84.01 GiB），生成时间仅从 113.36 秒变为 111.58 秒，但 RGB 误差升至 7.23。作者强调每个配置只测一次，不能把 1.78 秒视为可复现加速，也未评分音频质量或口型同步。注意力侧，Sol-Attn 对 64-token 块做估计、仅对部分视频块近似计算，同时保持音频、文本和参考块稠密，在 RTX PRO 6000 上约 9.4 万 token 达 3.55 倍；代价是更快的注意力压缩预取窗口，H100 上 4096 次预取中有 256 次（6.25%）晚到，累计等待约 180 ms。对 4 张 B300 的全流式卸载及内核选择优化，使 10 秒请求中位数从 306.87 秒降至 246.03 秒；但不同 GPU 数改变了布局，不能单独归因于卡数翻倍。

**「启示」** 支持超大 MoE 扩散模型的关键在于按路由头切分与通信压缩，并在精度、显存、注意力加速和预取重叠之间做可测量的权衡；作者给出的不少收益仍受单次计时和非隔离对比限制，尚不能视为稳定结论。

**标签**: `#mixture-of-experts`, `#diffusion-models`, `#GPU-inference`, `#quantization`, `#model-parallelism`

---

<a id="item-tech-blog-2"></a>
### [Meta Andromeda：每秒十亿级广告检索的模型与系统协同设计](https://blog.bytebytego.com/p/how-metas-andromeda-evaluates-more) ⭐️ 6.0/10

rss · ByteByteGo · 12月28日 16:30

**「背景」** 广告系统通常分为检索与排序两阶段：检索要从数千万候选中筛出几千条，排序再精细打分，检索的召回率直接决定排序模型的上限。生成式 AI 让广告变体数量急剧膨胀，Meta 的 Andromeda 需要在维持延迟预算的前提下，把单卡每秒评估量从千万级提升到十亿级，同时还要提高检索模型的精度。

**「方案」** 作者梳理的核心是模型与系统共同演进。模型侧，Meta 用多个专职的“用户塔”充当专家，分别处理按顺序记录的广告互动、用户分群表示和 LLM 语义特征；再由以广告上下文为条件的注意力路由做 Top-K 选择，只激活与当前广告最相关的专家，从而在削减单次评估算力的同时保留多兴趣表示——据 Meta 称，其预测质量接近排序模型，推理浮点运算量约为 2024 年检索模型的 1/300。算力降下来后，瓶颈转移到 GPU 显存带宽：以 10 亿次/秒、每个中间张量 128 字节为例，写出加读回就是约 2.56 TB/s 的显存流量，于是采用 kernel 融合把中间结果留在计算单元附近。此后瓶颈又落到 CPU-GPU 之间的候选传输，Meta 便把索引匹配、打分和 GPU 端 Top-K 选择整条流水线放进同一台 GPU 服务器，中间候选不再离开设备；据其报告，网络流量降低约 100 倍，整条生产流水线单机每秒可评估超 10 亿广告，GPU 端 Top-K 只把最终约 2 千条候选送回排序。

**「启示」** 作者认为 Andromeda 的价值不在于某个单点优化，而在于“模型与系统协同设计”：每解决一个瓶颈，性能瓶颈就转移到下一个环节，需要持续跟踪真正的限制因素，而不是只盯着 FLOP 数。Meta 报告这一体系自 2025 年以来为 Facebook 带来 2.4%的转化提升，并正与 NVIDIA 继续探索 Grace Blackwell 平台；不过文中数据均为厂商公开口径的第二手转述，缺少独立验证与测量细节。

**标签**: `#ad retrieval`, `#mixture-of-experts`, `#ML systems`, `#GPU memory bandwidth`, `#model-system co-design`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [特朗普拒签但不否决芯片出口管制法案，法案将于 1 月 1 日自动成法](https://apnews.com/article/trump-china-chips-nvidia-controls-c71d4ef00d5decd2a4ab04734edd265d) ⭐️ 8.0/10

美国总统特朗普称不会签署《2026 年出口管制现代化法案》，认为该法案“没有必要”、损害美中关系并对美国国家安全“极其有害”，但他表示不会行使否决权。该法案将于 2027 年 1 月 1 日在没有总统签署的情况下自动成为法律，把对华 AI 芯片的性能门槛（如总处理性能 TPP、DRAM 带宽）从行政规则升格为联邦法律，并将限制扩展到远程算力租赁与 AI 模型蒸馏。

telegram · zaihuapd · 12月28日 01:01

**「背景」** 此前美国对华芯片限制多依靠商务部行政规章，行政部门有较大自由裁量空间可以放宽；该法案在国会两院获得少见的两党一致支持，写入法律后，若要放松管制必须由国会修法〔tool-1-3〕〔tool-2-1〕。

**「影响」** 新规直接波及半导体设备与 AI 芯片供应商：据 NBC News 报道，为全球芯片厂供应光刻机的阿斯麦（ASML）被视为受冲击最大的公司之一；《环球时报》称，英伟达 2026 年上半年在中国数据中心 AI 芯片市场份额已降至 34%，出货量同比下降 44%。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.aljazeera.com/news/2026/12/28/trump-refuses-to-sign-us-congresss-effort-to-restrict-chip-sales-to-china">Trump refuses to sign US Congress’s effort to restrict chip sales to...</a></li>
<li><a href="https://en.wikipedia.org/wiki/Export_Controls_Modernization_Act_of_2026">Export Controls Modernization Act of 2026 - Wikipedia</a></li>
<li><a href="https://www.nbcnews.com/business/markets/export-controls-nvidia-asml-trump-stocks-rcna615947">New export controls put global AI chip industry on edge</a></li>
<li><a href="https://www.globaltimes.cn/page/202612/1377042.shtml">US president reverses stance on chip export control ... - Global Times</a></li>

</ul>
</details>

**标签**: `#出口管制`, `#半导体`, `#人工智能`, `#美国政策`, `#英伟达`

---
{% endraw %}
