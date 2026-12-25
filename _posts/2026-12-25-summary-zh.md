---
layout: default
title: "Horizon Summary: 2026-12-25 (ZH)"
date: 2026-12-25
lang: zh
---

{% raw %}
> 从 35 条内容中筛选出 8 条重要资讯。

---

**科技新闻**
1. [谷歌称 Debian anacron 软件包被植入 root 级后门](#item-tech-news-1) ⭐️ 9.0/10
2. [Calif 披露基于 TLS 漏洞的 AirDrop 零点击链](#item-tech-news-2) ⭐️ 8.0/10
3. [黄仁勋称英伟达将转型为前沿 AI 模型公司](#item-tech-news-3) ⭐️ 8.0/10
4. [Arm Hackintosh 实现 AMD RDNA3 的 Metal 驱动](#item-tech-news-4) ⭐️ 7.0/10
5. [荷兰法院令 Meta 停售其智能眼镜](#item-tech-news-5) ⭐️ 7.0/10
6. [腾讯混元开源 Hy4.1 flash，OSWorld 2.1 成功率达 74.9%](#item-tech-news-6) ⭐️ 7.0/10
7. [ZeroTier 披露系统遭未授权访问并建议重建网络](#item-tech-news-7) ⭐️ 7.0/10

**科技博客**
1. [数据库的不同形态及其存在原因](#item-tech-blog-1) ⭐️ 6.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [谷歌称 Debian anacron 软件包被植入 root 级后门](https://www.openwall.com/lists/oss-security/2026/12/24/12) ⭐️ 9.0/10

谷歌安全团队称，在审计 Debian 软件包时发现 anacron 的 2.3-46 至 2.3-53 版本被植入后门，可让攻击者以 root 权限运行特定的 4 KB 载荷。该后门据称自 2025 年 12 月起存在，藏在一项错误修复代码中；载荷内容未知，推测用于加载更多代码。团队称已在本地验证后门可用，并于 12 月 23 日通报 Debian。

telegram · zaihuapd · 12月25日 04:40

**「背景」** anacron 是面向非全天候运行系统的定时任务工具，通常作为 cron 的补充，以 root 身份执行系统级任务；这也意味着其软件包一旦被植入代码，影响范围会超出普通用户进程。

**「影响与应对」** 由于 Debian 的 anacron 上游实际由 Debian 维护者负责，而这次后门的嵌入方式又不易在常规维护者审查中被发现，依赖官方软件包审核作为供应链防线的组织不能仅凭软件包已进入发行版就判断其可信，应核对实际安装的 anacron 版本。

**「社区讨论」** 有评论指出，受影响版本高于任何 Debian 稳定版（trixie 为 2.3-43），因此只有 testing/sid 用户以及随附该包的 Ubuntu 26.10、Kali Linux 用户受影响。另有评论质疑，为何对一个老旧稳定软件包做出如此大的改动却仍被合并，怀疑审查只是走过场。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://planet.debian.org/">Planet Debian</a></li>

</ul>
</details>

**标签**: `#Debian`, `#supply-chain-security`, `#backdoor`, `#Linux`, `#security`

---

<a id="item-tech-news-2"></a>
### [Calif 披露基于 TLS 漏洞的 AirDrop 零点击链](https://calif.io/research/airdrop) ⭐️ 8.0/10

Calif 的安全研究文章披露了一条针对 iOS AirDrop 的零点击攻击链：攻击者利用 TLS 身份伪造漏洞伪造 AirDrop 身份，再串联 PDF 查看器漏洞和沙箱逃逸完成利用。文章称，即使开启 Lockdown Mode，手机虽不再自动接收文件，但伪造身份仍然有效，请求可以伪装成来自本机或联系人。该内容目前是研究团队的演示与描述，尚未显示为已广泛在野利用的漏洞。

hackernews · tech234a · 12月24日 21:42 · [社区讨论](https://news.ycombinator.com/item?id=51043148)

**「背景」** 这条攻击链的起点是 AirDrop 的身份验证：据 Calif 的文章，TLS 漏洞可让一台笔记本电脑冒充手机机主，使 AirDrop 接受并打开随后发送的 PDF。Horizon 10 月 24 日日报曾报道，Calif 博客声称完成了一次 iPhone 攻破演示，但当时未披露漏洞链、受影响版本或利用条件；本次文章把其中涉及 AirDrop 身份伪造、PDF 查看器与沙箱逃逸的环节展开为一条零点击链。

**「影响」** 开启 Lockdown Mode 时，iOS 不会自动接收 AirDrop 文件，但伪造的身份仍会让请求看起来来自本机或联系人，用户手动放行后仍可能进入后续解析环节。对依赖 Lockdown Mode 的个人和机构而言，它最多降低自动化程度，不能当作针对此类 AirDrop 攻击链的完整隔离措施；外部报道也记录了在 iPhone 18 Pro 上通过 AirDrop 发送 PDF 绕过 Lockdown Mode 的研究人员演示。因此，应避免批准来源异常或意外的 AirDrop 请求。

**「社区讨论」** 评论区有人追问，研究团队据称还掌握另外三个关键 iOS 漏洞（包括一个沙箱逃逸），这些漏洞是否也已向 Apple 披露，还是保留在手中。另有评论质疑 iOS 的 PDF 查看器为何反复成为攻击面、是否应被放入更严格的沙箱，并指出 PDF 漏洞并非 iOS 独有，但一旦与 AirDrop 漏洞组合就格外危险。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://calif.io/research/airdrop">A full 0 - click AirDrop chain from a TLS bug, plus a second attack...</a></li>
<li><a href="https://blog.calif.io/p/iphone">2026-10-24 — iPhone 攻破演示引来越狱、锁定模式与安全研究访问权争论</a></li>
<li><a href="https://tech.yahoo.com/cybersecurity/articles/apple-lockdown-mode-supposed-protect-185240625.html">Apple’s Lockdown Mode Was Supposed to Protect iPhones ...</a></li>
<li><a href="https://andro-news.com/en/iphone-18-pro-in-lockdown-mode-jailbroken-via-a-single-airdrop-pdf-file-surviving-ios-27-2-update/">iPhone 18 Pro in Lockdown Mode Jailbroken via a Single ...</a></li>

</ul>
</details>

**标签**: `#security research`, `#iOS`, `#AirDrop`, `#zero-click exploits`, `#TLS`

---

<a id="item-tech-news-3"></a>
### [黄仁勋称英伟达将转型为前沿 AI 模型公司](https://vectorwire.ai/article/jensen-huang-says-nvidia-will-now-be-a-frontier-ai-model-company-9abdda) ⭐️ 8.0/10

黄仁勋称英伟达“现在将成为一家前沿 AI 模型公司”，但现有材料只有标题、简短报道和社区评论，未给出具体模型、发布时间表或性能验证。评论引述他还表示，在存在终端用途疑问的场景中，英伟达将保留芯片所有权，把芯片从销售改为“出租”，即硬件即服务。若计划落实，英伟达将从主要供应算力的硬件厂商，变成与部分模型客户直接竞争的一方。

hackernews · theanonymousone · 12月24日 11:33 · [社区讨论](https://news.ycombinator.com/item?id=51036170)

**「背景」** 英伟达长期以销售 GPU 和其软件生态作为 AI 算力业务的核心。据《卫报》报道，美国出口管制生效后，部分尖端 AI 芯片订单未能完成，二手 AI 芯片市场因此出现积压，这为英伟达寻求硬件销售之外的新增长模式提供了背景。

**「影响」** 对于存在终端用途审查的芯片，客户可能无法买断硬件，而需接受按服务持续付费并让英伟达在供应链中保留技术所有权；这会把部分采购从一次性资本支出转为持续合同，并增加供应商锁定风险。

**「社区讨论」** 评论者一方面认为英伟达需要在客户自研芯片前主动转型，另一方面担心它与 OpenAI、Anthropic 等客户直接竞争会重演 3dfx 的结局。还有评论指出，机器人等场景要求低延迟、断网仍可运行的本地推理硬件，而前沿模型人才而非算力可能是英伟达面临的最大障碍。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.theguardian.com/technology/2026/dec/23/cancelled-nvidia-orders-spark-glut-in-secondhand-ai-chip-market">Cancelled Nvidia orders spark glut in secondhand AI ... | The Guardian</a></li>

</ul>
</details>

**标签**: `#Nvidia`, `#AI industry`, `#business strategy`, `#hardware-as-a-service`, `#frontier models`

---

<a id="item-tech-news-4"></a>
### [Arm Hackintosh 实现 AMD RDNA3 的 Metal 驱动](https://www.jeffgeerling.com/blog/2026/thelio-astra-hackintosh-with-amd-gpu/) ⭐️ 7.0/10

Jeff Geerling 的 Arm Hackintosh 项目已让 AMD RDNA3 GPU 通过自定义 Metal 驱动运行。它把 macOS 的 Metal 图形栈带入非官方的 Arm 平台，面向愿意自行处理兼容性的开发者和折腾者。现有信息未披露驱动版本、macOS 版本范围或独立兼容性测试结果，因此目前只能确认这是一项可工作的实验性实现。社区讨论主要集中在 Metal 驱动缺少规范所带来的验证难题。

hackernews · trollied · 12月24日 15:42 · [社区讨论](https://news.ycombinator.com/item?id=51039008)

**「背景」** 相关 Arm Hackintosh 工作使用 Pectin 与 Project Malum 在非 Apple Arm 硬件上启动 macOS；搜索结果称，这套组合已能在 System76 Thelio Astra 和 Raspberry Pi 5 上运行 macOS 27，并且 Thelio Astra 搭配 RX 6700 XT 在 Metal 计算上超过了 M4 Pro。

**「影响」** 对想在非 Apple Arm 工作站上运行 macOS 的开发者而言，AMD RDNA3 显卡可承担 Metal 计算，为依赖 Metal 的应用提供加速可能；但该方案属于自定义驱动，实际可用性需按评论建议用 metal2vulkan 等合规套件验证。

**「社区讨论」** steelbrain 指出 Metal 对 GPU 驱动作者缺少规范，并建议用其 metal2vulkan 合规套件测试该驱动；georgeburdell 则持相反看法，认为 Apple 硬件一流、限制在操作系统。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.jeffgeerling.com/blog/2026/thelio-astra-hackintosh-with-amd-gpu/">An Arm Hackintosh with a Metal driver for AMD RDNA3 GPUs</a></li>
<li><a href="https://news.lavx.hu/article/126-cores-and-amd-rdna3-metal-driver-push-arm-hackintosh-past-m4-pro">126 cores and AMD RDNA3 Metal driver push Arm Hackintosh past ...</a></li>

</ul>
</details>

**标签**: `#hackintosh`, `#Metal`, `#AMD RDNA3`, `#GPU drivers`, `#Arm`

---

<a id="item-tech-news-5"></a>
### [荷兰法院令 Meta 停售其智能眼镜](https://www.reuters.com/world/dutch-court-orders-meta-halt-sales-smart-glasses-netherlands-2026-12-24/) ⭐️ 7.0/10

荷兰法院已命令 Meta 停止在荷兰销售其智能眼镜，理由是旁观者可能在不知情的情况下被拍摄，隐私权受到威胁。该命令直接针对销售环节，意味着 Meta 需调整该产品在荷兰的销售业务。

hackernews · jacquesm · 12月24日 11:23 · [社区讨论](https://news.ycombinator.com/item?id=51036098)

**「背景」** 这一裁决延续了围绕 Meta 智能眼镜的隐私争议。Horizon 2026 年 6 月 5 日的日报曾报道，Meta 已在 Ray-Ban Meta 智能眼镜上部署人脸识别，使佩戴者能够实时识别视野中的人，引发了对未经同意隐蔽识别的担忧；此次争议则升级为对产品销售的限制。

**「影响」** 据美联社报道，法院要求立即停止销售，这意味着荷兰的新设备销售被即时中断；现有材料没有说明已售设备的使用是否受限，也没有提及上诉或暂缓执行安排。

**「社区讨论」** 评论区对禁令的针对性存在质疑：有评论者认为商店监控和口袋里的手机同样会拍摄，为何单独针对眼镜；另一名评论者则援引荷兰刑法第 139a–b、441b 条称，秘密拍摄陌生人或在公共场合录音本身已属犯罪，未经同意发布还可能承担民事责任。另有评论引述判决理由称，问题不只是拍摄本身，还在于旁观者必须自行辨别普通眼镜与 Meta 眼镜，并查看 LED 灯才能判断是否被拍。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.buchodi.com/meta-glasses-facial-recognition/">2026-06-05 — Meta ships facial recognition on smart glasses, igniting privacy debate</a></li>
<li>Dutch court bans sales of Meta glasses in the Netherlands over privacy concerns</li>

</ul>
</details>

**标签**: `#privacy`, `#regulation`, `#smart glasses`, `#Meta`, `#wearables`

---

<a id="item-tech-news-6"></a>
### [腾讯混元开源 Hy4.1 flash，OSWorld 2.1 成功率达 74.9%](https://mp.weixin.qq.com/s?src=11&amp;amp;timestamp=1798096080&amp;amp;ver=7167) ⭐️ 7.0/10

12 月 24 日，腾讯 Hy 团队发布并开源 Hy4.1 flash。该模型为总参数 220B、每个 token 仅激活 12B 的 MoE，支持图文输入和 100 万 token 上下文。官方称其 OSWorld 2.1 任务成功率为 74.9%，较 Hy4 flash 提升 6.8 个百分点，定价与 Hy4 flash 持平。旗舰 Hy4 同步更新，通过减少过度思考降低 token 消耗，价格不变。

telegram · zaihuapd · 12月24日 07:34

**「版本沿革」** 11 月 17 日的日报曾报道，腾讯混元发布支持 1M 上下文、图文输入的多模态 MoE 模型 Hy4 flash，当时计划开源，并给出每百万 token 输入 0.5 元、输出 2 元的 API 定价\[1\]。此次 Hy4.1 flash 是该系列的新版本，开源已落地，同时官方报告其 OSWorld 2.1 成功率提升 6.8 个百分点。

**「对开发者的影响」** 对已有 API 用户而言，Hy4.1 flash 在价格与 Hy4 flash 持平的情况下提供了官方报告更高的电脑操作成功率；需要本地部署的团队也可评估其开放权重\[2\]。不过 74.9% 为厂商自测结果，迁移前仍应在自有办公与电脑操作任务上验证。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://mp.weixin.qq.com/s/5yBbf-ctYziM5r0i6Y17lA">2026-11-17 — 腾讯混元发布 Hy4 flash，主打低成本日常任务</a></li>
<li>Tencent Hy4.1 Flash 2026: 220B MoE open weights</li>

</ul>
</details>

**标签**: `#LLM release`, `#open-source models`, `#mixture-of-experts`, `#computer-use agents`, `#Tencent Hunyuan`

---

<a id="item-tech-news-7"></a>
### [ZeroTier 披露系统遭未授权访问并建议重建网络](https://status.zerotier.com/posts/details/PEAUZTB) ⭐️ 7.0/10

ZeroTier 表示，公司在 2026 年 12 月 21 日发现系统遭到未授权访问，初步判断访问发生在 12 月 18 日至 22 日，涉及内部网络、数据库和有限的账单数据，代码仓库也可能受到影响。公司称，攻击者可能接触过托管控制器密钥，这类密钥可被用来篡改用户网络配置，但目前无法确认这些密钥是否已被访问，也没有证据表明配置遭到篡改。ZeroTier 建议用户创建新网络并迁移设备、重置多因素认证，同时留意账户中的异常活动。

telegram · zaihuapd · 12月25日 04:13

**「背景」** ZeroTier 通过控制器管理网络成员授权和网络配置，用户也可以使用 ZeroTier 托管的控制服务。此次可能暴露的是托管控制器密钥，因此风险主要涉及依赖该托管服务的网络配置。

**「影响」** ZeroTier 控制器负责授权成员并分配 IP 地址与路由，既可以运行在 ZeroTier Central 上，也可以部署在用户自己的服务器上。对于依赖托管控制器的管理员，按照厂商建议重建网络意味着要创建新网络、逐台迁移设备并重置多因素认证，以降低配置被篡改的风险。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://vds.guru/blog/post/zerotier-self-hosted-controller-ztnet-on-a-vps/">ZeroTier Self- Hosted Controller with ZTNet on a VPS</a></li>

</ul>
</details>

**标签**: `#ZeroTier`, `#security incident`, `#unauthorized access`, `#network security`, `#incident response`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [数据库的不同形态及其存在原因](https://blog.bytebytego.com/p/the-different-database-shapes-and) ⭐️ 6.0/10

rss · ByteByteGo · 12月24日 16:30

**「背景」** 作者从拥有千万歌单的音乐应用切入：当唱片公司撤下一首歌，系统需要反查所有收录该歌曲的歌单。这个需求说明，数据库设计首先取决于实际访问模式，而不是 SQL 或 NoSQL 这类标签。

**「方案」** 文章把索引视为读写权衡：它加速反查，却增加写入、存储和维护成本，是否值得取决于查询频率与可接受延迟。随后按数据关系展开：关系型数据库用连接和事务保持事实分离，文档数据库则把发票等记录嵌套存储以保留历史快照；键值存储适合按唯一键读取，但跨值查询需要索引，并要区分强一致与最终一致。宽列数据库通过分区键和聚类列定位有序切片，但热点分区与多副本 quorum 会带来可用性取舍；时序数据库按时间区间读取、预聚合并执行保留策略，却必须处理平均值掩盖尖峰和迟到数据。图数据库与对象数据库分别适合多跳路径查询和保留对象引用，全文搜索靠倒排索引匹配词项，向量数据库靠嵌入按语义相似度检索，并用 recall@10 衡量近似搜索的代价。最后，作者以职位搜索为例说明多语言持久化：引入第二套数据库前应确认收益，并用事务性发件箱同步状态，避免失败导致搜索索引长期陈旧。

**「启示」** 作者的结论是，数据库形态并无脱离访问模式的绝对优劣；选择应依据数据如何被读写、共置和保持一致，而每增加一种数据库都会带来同步、监控与恢复成本，只有问题足够大时才值得。

**标签**: `#databases`, `#data modeling`, `#system design`, `#indexing`, `#eventual consistency`

---
{% endraw %}
