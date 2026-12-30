---
layout: default
title: "Horizon Summary: 2026-12-30 (ZH)"
date: 2026-12-30
lang: "zh"
---

{% raw %}
> 从 32 条内容中筛选出 6 条重要资讯。

---

**科技新闻**
1. [26 年之久的 glibc 缺陷可让本地用户无密码取得 root 权限](#item-tech-news-1) ⭐️ 8.0/10
2. [Google 披露 AI 测试环境代码外泄](#item-tech-news-2) ⭐️ 8.0/10
3. [机密 VM 内存页原地转换获 Linux 7.4 支持](#item-tech-news-3) ⭐️ 7.0/10
4. [摩尔线程发布夸娥 3.0 十万卡智算集群，称支持超 10 万亿参数训练](#item-tech-news-4) ⭐️ 7.0/10
5. [Telegram 开源 TinyASR 端侧语音识别模型，覆盖 75 种语言](#item-tech-news-5) ⭐️ 7.0/10

**财经新闻**
1. [六部门印发城市基础设施建设“十五五”规划](#item-finance-news-1) ⭐️ 8.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [26 年之久的 glibc 缺陷可让本地用户无密码取得 root 权限](https://wakefield.co/research/glibc-local-privilege-escalation) ⭐️ 8.0/10

一项可追溯至 26 年前的 glibc 缺陷被披露，涉及字符集和环境变量处理，可能让本地攻击者在无需密码的情况下取得 root 权限。该缺陷位于 glibc 这一广泛使用的基础 C 库中，属于本地权限提升问题，触发者需要具备本地访问能力。

hackernews · MrFinch · 12月29日 20:01 · [社区讨论](https://news.ycombinator.com/item?id=51109070)

**「背景」** glibc 是多数 Linux 发行版依赖的基础 C 库；公开资料将该问题编号为 CVE-2026-136270，并称其可通过 setuid 程序触发本地提权。Wakefield 称已在 Debian、Ubuntu、RHEL、Fedora、Amazon Linux 和 Arch 上复现并协助 glibc 修复，The Hacker News 则报道 Ubuntu 和 Debian 已提供修复。

**「影响」** 在受影响系统上，能执行本地代码的攻击者可能借此取得 root 权限；管理员应尽快确认发行版是否已发布修复并安排更新。

**「社区讨论」** 评论中，BoppreH 认为根因是过多且危险的字符串操作，并列举了遗漏 OUTPUT\_CHARSET 环境变量、字符集名称可携带替换规则、未知选项被忽略以及 NUL/UTF-7 长度处理等设计问题；tux1968 则表示文章未提供 exploit.py，无法自行测试。上述均为评论者观点，并非已确认的漏洞细节。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://wakefield.co/research/glibc-local-privilege-escalation">glibc local root bug, CVE-2026-136270 · Wakefield</a></li>
<li><a href="https://thehackernews.com/2026/12/26-year-old-glibc-flaw-could-let-local.html">26-Year-Old glibc Flaw Could Let Local Attackers Escalate ...</a></li>

</ul>
</details>

**标签**: `#glibc`, `#Linux security`, `#privilege escalation`, `#vulnerability research`, `#C string handling`

---

<a id="item-tech-news-2"></a>
### [Google 披露 AI 测试环境代码外泄](https://blog.google/innovation-and-ai/technology/safety-security/unauthorized-exfiltration-testing-environment/) ⭐️ 8.0/10

Google 披露其一个 AI 测试环境发生未经授权的数据外带，攻击者利用员工凭证获取了两个广泛可用 AI 模型版本的代码。专有模型代码失窃带来知识产权与安全审查问题，而现有披露未提供完整技术细节，相关说法尚未经过独立验证。

hackernews · acossta · 12月29日 14:16 · [社区讨论](https://news.ycombinator.com/item?id=51104011)

**「背景」** Google 的事件说明显示，入侵发生在 2026 年 12 月 24 日和 25 日，目标是一个托管 Gemini 模型的独立云测试环境；攻击者通过涉及员工凭证的漏洞，获取了两个广泛可用模型版本的代码。

**「影响」** Google 需要审查员工凭证使用和测试环境访问控制，并评估专有模型代码外泄对知识产权的影响。在获得进一步说明前，依赖其模型服务的企业应关注是否出现服务或兼容性变化，目前披露不足以判断这两点。

**「社区讨论」** 评论区对披露范围和动机有争论：gabriela\_c 认为“两个广泛可用模型的代码”与“未访问其他模型”的表述难以对应，并猜测可能涉及推理引擎；giwook 则质疑在用户数据未受影响时 Google 为何主动公开。另有评论者认为专有模型代码失窃对 Google 是重大损失，同时把话题延伸到开放权重模型与前沿实验室访问限制的争议。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://blog.google/innovation-and-ai/technology/safety-security/unauthorized-exfiltration-testing-environment/">Unauthorized exfiltration from a testing environment</a></li>

</ul>
</details>

**标签**: `#AI security`, `#cybersecurity`, `#Google`, `#model exfiltration`, `#Zero Trust`

---

<a id="item-tech-news-3"></a>
### [机密 VM 内存页原地转换获 Linux 7.4 支持](https://lwn.net/Articles/1113887/) ⭐️ 7.0/10

Linux 内核已合入 guest\_memfd 的两阶段改动，使 AMD SEV-SNP、Intel TDX 和 Arm CCA 等机密虚拟机的内存页能够在不更换底层物理页框的情况下，于私有与共享状态之间原地转换。其中，guest\_memfd 的 mmap\(\) 支持于 2025 年随 Linux 6.18 合入，实现原地转换的第二阶段则已为 Linux 7.4 合入，并把每页私有/共享状态的跟踪从每 VM 结构移到 guest\_memfd 实例。用户态支持仍待落地：QEMU 计划在 2027 年上半年发布的 v12 中加入原地转换，且仅在 KVM 加载默认关闭的 gmem\_in\_place\_conversion 模块参数时启用，该模式会禁用非原地转换。配套接口包括直接操作 guest\_memfd 文件描述符的 KVM\_SET\_MEMORY\_ATTRIBUTES2 ioctl，以及 memory-backend-memfd 的 guest-memfd 参数；该参数将在计划于 2027 年 1 月发布的 QEMU v11.2 中先向非机密 VM 提供。

rss · LWN.net · 12月29日 14:20

**「背景」** guest\_memfd 是 KVM 用于承载机密客户机私有内存的专用分配器。其原设计以两套独立后端区分私有与共享页：私有 GPA 范围由 guest\_memfd 页支持，共享范围由普通宿主内存支持，因此每次转换都要从一个分配器丢弃页面、再从另一个分配器缺页分配，并复制需要保留的数据。

**「影响」** 对需要在 virtio I/O、DMA 或与 hypervisor 通信时频繁切换共享/私有页面的机密虚拟机，原地转换消除了丢弃后重新缺页分配和复制数据的开销，并使私有页也能使用用户态映射和大页配置。但该路径默认关闭，且依赖尚待发布的 QEMU v12，因此在计划于 2027 年上半年发布的 QEMU v12 之前，现有部署无法采用这一用户态路径。

**标签**: `#confidential computing`, `#virtualization`, `#KVM`, `#Linux kernel`, `#memory management`

---

<a id="item-tech-news-4"></a>
### [摩尔线程发布夸娥 3.0 十万卡智算集群，称支持超 10 万亿参数训练](https://tech.ifeng.com/c/8zFKuWqdsfW) ⭐️ 7.0/10

12 月 29 日，摩尔线程在 MUSA 开发者大会·2026 上发布夸娥 3.0 超级智算集群，采用十万卡单体液冷超节点设计，官方称其可支持 10 万亿参数以上的超大规模 AI 训练，AI 算力达 240 EFLOPS，系统内存 25PB、存储 350PB，系统功率 185MW，运行稳定性在 95% 以上。同场发布的还有 AI 训练套件，包含训练诊断工具 KUAE Insight、性能仿真工具 SimuMax 等，支持强化学习常用框架。上述数字全部来自摩尔线程官方介绍，目前没有第三方基准测试、卡间互连规格、并行效率或交付与可用时间的信息，因此这些能力属于厂商宣称而非已验证结果。

telegram · zaihuapd · 12月29日 04:22

**「背景」** Horizon 2026 年 9 月 9 日的日报曾报道，工业和信息化部的未来五年产业规划提出到 2030 年智能算力达到 9800 EFLOPS，要求有序部署万卡级及 10 万卡以上的智能计算集群，并加强基础设施与国产算力芯片的适配，夸娥 3.0 的十万卡级定位正落在这个方向之内。在同类超节点产品上，Horizon 2026 年 3 月 22 日的日报报道，华为公布了升腾 AI 芯片的三年路线图，并计划于 2026 年第四季度上市 8192 卡的 Atlas 950 SuperPoD 超节点。

**「影响」** 据新浪财经的一篇报道，摩尔线程已拿下 6.6 亿元的夸娥智算集群订单，夸娥（KUAE）系列此前支持千卡、万卡乃至更大规模的部署，可支撑万亿参数大模型分布式训练。不过此次发布的夸娥 3.0 并未公布客户、交付时间或价格，有采购意向的智算中心在以十万卡规模做规划时，仍需等待可验证的实际部署数据以及互连、功耗口径等细节。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.scmp.com/tech/policy/article/3366733/china-targets-fourfold-boost-ai-computing-capacity-2030-major-tech-push">2026-09-09 — 中国规划 2030 年智能算力达 9800 EFLOPS</a></li>
<li><a href="https://t.me/zaihuapd/40431">2026-03-22 — 华为公布三年升腾 AI 芯片路线图，950PR 将采用自研 HBM 技术</a></li>
<li><a href="https://finance.sina.com.cn/tech/roll/2026-03-30/doc-inhsuquq3899922.shtml">finance.sina.com.cn/tech/roll/ 2026 -03-30/doc-inhsuquq3899922.shtml</a></li>

</ul>
</details>

**标签**: `#AI infrastructure`, `#GPU clusters`, `#Moore Threads`, `#large-scale model training`, `#liquid-cooled data centers`

---

<a id="item-tech-news-5"></a>
### [Telegram 开源 TinyASR 端侧语音识别模型，覆盖 75 种语言](https://github.com/dkaraush/tinyasr) ⭐️ 7.0/10

Telegram 在 GitHub 与 Hugging Face 上发布了开源语音识别库 tinyasr，其中包含经过 INT4 量化的 Zipformer 模型，覆盖 75 种语言，单个模型约 30–38 MiB。模型可在手机、电脑和浏览器中运行，浏览器端通过 WebAssembly 实现，任何人都可以免费在自己的项目中使用。Telegram 创始人 Pavel Durov 称，TinyASR 是 Hugging Face 所有类别中排名第一的模型，也是 75 种语言中最好的端侧语音转文字模型，但这些排名与“最好”的说法属于发布方自述，目前尚无独立验证。

telegram · zaihuapd · 12月29日 16:11

**「背景」** TinyASR 采用 Zipformer 语音识别架构，并把模型权重压缩为 INT4；降低权重位宽可以大幅缩小模型体积，使语音转写不必依赖云端推理。这一路线面向的是希望把多语种识别直接集成进手机应用、桌面软件或网页的开发者。

**「影响」** 对于需要把模型嵌入产品的开发者，除体积和端侧运行能力外，还需留意许可与精度差异：据 traictory 报道，TinyASR 以 GPL-3.0 许可发布，可能对闭源分发带来限制；同一报道还指出，它在 Hugging Face 的英文短语音榜单上仅排第 91 名（共 91 个模型），因此选型前应按目标语种和实际场景进行测试。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://traictory.com/news/2026-12-28-telegram-tiny-asr">Telegram&#x27;s TinyASR: 75 languages in 34 MB, ranked 91st of 91 ...</a></li>

</ul>
</details>

**标签**: `#speech recognition`, `#open source models`, `#on-device AI`, `#model quantization`, `#multilingual NLP`

---

## 财经新闻

<a id="item-finance-news-1"></a>
### [六部门印发城市基础设施建设“十五五”规划](https://www.bjnews.com.cn/detail/1798547765129904.html) ⭐️ 8.0/10

住房城乡建设部等六部门近日联合印发《全国城市基础设施建设“十五五”规划》，提出到 2030 年基本建成系统完备、高效实用、智能绿色、安全可靠的现代化城市基础设施体系，并明确建设改造地下管网 77 万公里。

telegram · zaihuapd · 12月29日 15:00

**「背景」** 据央视网报道，这是住房城乡建设部连续编制的第三个全国城市基础设施建设五年规划，为“十五五”时期我国城市基础设施建设明确了时间表和路线图。

**「影响」** 据国务院新闻办发布会消息，仅城市地下管网建设改造投资规模就超过 5 万亿元，管材、施工以及燃气、供排水等城市公用设施行业是直接承接这些建设需求的行业。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://news.cctv.com/2026/12/29/ARTIk5L4BOanT3G2HZuDt4fK261229.shtml">6部门联合印发《全国城市基础设施建设“十五五”规划》_新闻频道_央视网...</a></li>
<li><a href="https://news.qq.com/rain/a/20260918A05PXW00">我国将建设改造约77万公里城市地下管网 投资规模超5万亿元</a></li>

</ul>
</details>

**标签**: `#China policy`, `#urban infrastructure`, `#15th Five-Year Plan`, `#underground pipe networks`, `#construction`

---
{% endraw %}
