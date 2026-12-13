---
layout: default
title: "Horizon Summary: 2026-12-13 (ZH)"
date: 2026-12-13
lang: zh
---

{% raw %}
> 从 24 条内容中筛选出 7 条重要资讯。

---

**科技新闻**
1. [OpenAI 数学预印本宣称证明 abc 猜想](#item-tech-news-1) ⭐️ 9.0/10
2. [联发科 mt\_wifi 驱动被指可绕过 WPA2/WPA3 认证](#item-tech-news-2) ⭐️ 8.0/10
3. [GPU 比对发现阿尔茨海默病论文重复图像](#item-tech-news-3) ⭐️ 7.0/10
4. [研究人员公开 iOS 沙箱逃逸漏洞 Hotd0g，称尚未修复](#item-tech-news-4) ⭐️ 7.0/10
5. [SECOM 签发约 101 万张序列号可复现的证书](#item-tech-news-5) ⭐️ 7.0/10

**科技博客**
1. [美国数据中心缺建筑工人吗：2027 年更像物流瓶颈](#item-tech-blog-1) ⭐️ 7.0/10
2. [软件缺陷是社会建构的](#item-tech-blog-2) ⭐️ 6.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [OpenAI 数学预印本宣称证明 abc 猜想](https://github.com/openai/math/blob/main/preprints/The-abc-conjecture-December-11-2026/paper.pdf) ⭐️ 9.0/10

OpenAI 的 math 仓库出现一份预印本，宣称证明 abc 猜想；Hacker News 讨论还把它与 Lean 形式化以及 Vojta、Schanuel、扩展黎曼猜想等目标联系起来。由于没有论文正文可用，目前只能确认这是公开宣称，尚不能视为经同行评审或独立验证的结果。对数论研究者和形式化验证社区而言，评论中给出的证明规模和“Lean 已证明黎曼猜想”等说法也都只是讨论线索，需要核查。

hackernews · asdfologist · 12月12日 18:11 · [社区讨论](https://news.ycombinator.com/item?id=50867875)

**「背景」** Horizon 10 月 8 日的日报曾报道，OpenAI 已在 GitHub 发布由内部前沿模型生成的数学成果合集，包含 722 篇手稿和 372 个结果系列，并称其中许多证明已用 Lean 形式化，但部分结果仍待验证；此次 12 月 11 日的 abc 猜想预印本延续了这一发布方式。同一日的日报还提到一篇预印本，称某 LLM 生成的 Navier–Stokes Lean 形式化与其自然语言证明并不对应，提醒形式化本身不等于自然语言证明已被确认。

**「影响」** 如果评论所述的 Lean 形式化能够按公开说明构建并通过检查，研究者会得到一个可机器检查的 abc 猜想证明候选；在独立复核前，引用该结果的工作应把它当作未验证结论，而不是已确立定理。

**「社区讨论」** 有评论者列出该仓库声称覆盖的 abc、Vojta、Schanuel 和扩展黎曼猜想等目标，并有人称三周内出现了两个不同的黎曼猜想证明；也有评论质疑 Levent Alpöge 先预告结果却迟迟未发布。另有评论给出约 10 万行 Lean 证明的规模（ABC 约 2.7 万行、Transcendence 约 7 万行，不含 mathlib），但这些都来自讨论，尚未独立确认。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://arxiv.org/abs/2610.08144">2026-10-08 — 预印本称 LLM 的 Navier–Stokes Lean 形式化偏离自然语言证明</a></li>
<li><a href="https://www.theverge.com/ai-artificial-intelligence/1005004/openai-math-release-github">2026-10-08 — OpenAI 发布内部模型生成的数学成果合集</a></li>

</ul>
</details>

**标签**: `#abc conjecture`, `#Lean`, `#formal verification`, `#AI for mathematics`, `#OpenAI`

---

<a id="item-tech-news-2"></a>
### [联发科 mt\_wifi 驱动被指可绕过 WPA2/WPA3 认证](https://www.openwall.com/lists/oss-security/2026/12/12/5) ⭐️ 8.0/10

安全研究人员 Mohammed al-Ramadany 于 12 月 12 日声称，在 GL.iNet GL-MT6000 路由器上利用联发科 mt\_wifi 驱动的漏洞，无需密码即可接入 WPA2 或 WPA3 网络。他还称，攻击者可恢复 WPA3 会话密钥，或在认证完成前触发路由器重启。他检查过的固件均未修复这些问题；目前尚不清楚具体受影响的驱动版本和已修复固件的范围。

hackernews · throwaway887228 · 12月12日 17:42 · [社区讨论](https://news.ycombinator.com/item?id=50867581)

**「背景」** 联发科的 mt\_wifi 是闭源 Wi-Fi 驱动。与交由 hostapd 处理认证的 mt76 不同，mt\_wifi 把认证、四次握手、SAE 和 WPS 都放在内核内完成，因此本次披露的缺陷位于驱动本身。研究者是在 GL.iNet GL-MT6000 路由器上通过无线方式完成测试的，该设备运行固件 4.11.4，搭载 mt\_wifi 7.6.7.1。

**「受影响范围与应对」** 根据作者更详细的说明，使用联发科私有 mt\_wifi 驱动的固件至少出现在 GL.iNet、ASUS、小米、TP-Link、Cudy 的部分路由器型号中，因此这些设备上的 WPA2/WPA3 密码不能再被视为可靠的接入控制边界。在厂商发布修复固件前，用户只能通过隔离或限制这些 AP 所在的网络来降低风险；而源材料明确指出，作者检查过的固件均未修复，所以目前尚无已确认可用的补丁版本可供核对。

**「社区讨论」** 有评论者回忆起过去也出现过在 WPS 已禁用时仍可触发的认证绕过漏洞，并称厂商后来通过固件更新修复。另有评论者指出联发科芯片在路由器和 OpenWrt 设备中非常常见，也有人追问 UniFi、TP-Link Omada 等准专业设备是否受影响。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://seclists.org/oss-sec/2026/q4/1132">MediaTek mt_wifi AP driver: WPA2/WPA3 authentication bypass ...</a></li>
<li><a href="https://forum.gl-inet.com/t/wifi-auth-bypass-and-other-vulnerabilities-in-the-mediatek-wifi-driver/73842">Wifi auth bypass and other vulnerabilities in the Mediatek ...</a></li>
<li><a href="https://subjective.work/blog/saenguine/en.html">SAEnguine: Wifi Auth Bypass (and more) on Mediatek Routers</a></li>

</ul>
</details>

**标签**: `#wifi-security`, `#vulnerability-disclosure`, `#wpa3-sae`, `#mediatek`, `#embedded-firmware`

---

<a id="item-tech-news-3"></a>
### [GPU 比对发现阿尔茨海默病论文重复图像](https://science.caseyhandmer.com/alzheimers/) ⭐️ 7.0/10

Casey Handmer 的一项技术调查利用 GPU 图像匹配，在阿尔茨海默病研究论文中报告了重复使用的图像；所用方法是将同一研究者的图像区域逐一互相比对，并容许裁剪、缩放、旋转、镜像、重新着色和对比度反转。该调查聚焦论文图像复用这一科研诚信问题，并未提出新的阿尔茨海默病生物学结论。由于来源没有给出涉事论文数量、作者名单或独立复核结果，这些发现的具体范围和可靠性仍待核实。

hackernews · momentmaker · 12月12日 21:44 · [社区讨论](https://news.ycombinator.com/item?id=50870018)

**「背景」** 这类调查依赖图像取证：把论文中的图块相互比对，寻找经过裁剪、缩放、旋转、镜像或调色后仍相同的像素。相关 GPU 检测曾显示，随机论文中约 59% 存在重复图块，图像撤稿论文中约 60%，但许多重复来自放大、共享对照或通道拆分等正当做法，因此发现重复本身并不等于造假。

**「影响」** 期刊和资助机构若依据这类比对追查，首先会遇到档案不完整的问题：评论指出，被撤稿论文常丢失图件，许多 NIH 作者手稿从未附有图件，因此仅靠已发表版本无法覆盖全部图像。

**「社区讨论」** 一名自称阿尔茨海默病研究者的评论者反驳了“少数造假论文把领域带偏到淀粉样蛋白方向”的常见说法，称淀粉样蛋白作为驱动因素和病因已有大量重复证据；其他评论者则预计自动化图像比对会推动对所有论文的系统性排查，同时提醒图件缺失会让追查变得困难。

<details><summary>参考链接</summary>
<ul>
<li>I found dozens of re-used images in Alzheimer&#x27;s papers</li>

</ul>
</details>

**标签**: `#research integrity`, `#image forensics`, `#GPU image matching`, `#Alzheimer&\#x27;s research`, `#scientific publishing`

---

<a id="item-tech-news-4"></a>
### [研究人员公开 iOS 沙箱逃逸漏洞 Hotd0g，称尚未修复](https://github.com/lostfnm/hotd0g) ⭐️ 7.0/10

安全研究人员 lostfnm 于 12 月 11 日在 GitHub 公开名为 Hotd0g 的 iOS 沙箱逃逸漏洞，声称受影响系统为 iOS 15.0 至 27.3 RC（候选发布版），应用可借此越权读取和写入其他应用的部分数据。lostfnm 表示已于 2026 年 7 月 24 日向苹果报告，但公开时漏洞仍未修复。上述影响范围和利用效果均来自研究者自述；Telegram 转述未提供技术细节或独立验证，苹果也未公开确认。

telegram · zaihuapd · 12月12日 01:13

**「背景」** iOS 的沙箱机制把每个应用限制在自身容器和获授权资源内，应用通常无法直接读写其他应用的数据；沙箱逃逸就是绕过这层隔离、获得跨应用访问能力的一类漏洞。Hotd0g 的 GitHub 页面将其描述为覆盖 iOS 15.0 至 27.3 RC 的沙箱逃逸，并注明会在漏洞最终修复后更新页面。

**「未修复期间的暴露面」** 由于 lostfnm 称该漏洞在公开时仍未修复，iOS 15.0 至 27.3 RC 范围内的设备暂时无法通过系统更新获得防护，理论上恶意应用可越过沙箱读写其他应用的部分数据，削弱 iOS 依靠应用间数据隔离所提供的保护。上述影响目前仅来自研究者本人的说明，尚无独立验证或苹果回应，因此受影响范围和实际可利用程度仍存在不确定性。

<details><summary>参考链接</summary>
<ul>
<li>GitHub - lostfnm/hotd0g · GitHub</li>

</ul>
</details>

**标签**: `#iOS`, `#sandbox escape`, `#vulnerability disclosure`, `#mobile security`, `#Apple`

---

<a id="item-tech-news-5"></a>
### [SECOM 签发约 101 万张序列号可复现的证书](https://bugzilla.mozilla.org/show_bug.cgi?id=2096366) ⭐️ 7.0/10

Mozilla 于 2026 年 10 月 30 日在 Bugzilla 通报，日本 CA 运营商 SECOM Trust Systems 的部分签发环境以启动时间作为随机数生成器的种子来生成证书序列号，导致约 101 万张证书的序列号随机性不足、可被复现。该问题由第三方研究者发现。SECOM 于 11 月 5 日更换生成器并移除对时间的依赖种子，此后签发的证书不受影响。截至 11 月 30 日，仍有 143,179 张受影响证书处于有效状态。

telegram · zaihuapd · 12月12日 13:39

**「背景」** 证书序列号是 CA 在签发时写入证书的标识，浏览器和 PKI 工具依赖它区分和追踪单张证书。序列号的生成过程属于签发环境的一部分；如果随机种子可复现，序列号就不能再可靠地用于区分证书。

**「受影响证书持有者需处置」** 截至 11 月 30 日，仍有 143,179 张使用弱随机序列号的证书处于有效状态，这些证书的运营方需按 Mozilla 通报中的处置要求跟进更换或吊销；而 SECOM 已于 11 月 5 日更换生成器，此后签发的证书不受影响，因此可按签发日期区分是否在受影响范围内。

**标签**: `#CA certificates`, `#PKI security`, `#Mozilla`, `#security disclosure`, `#SECOM`

---

## 科技博客

<a id="item-tech-blog-1"></a>
### [美国数据中心缺建筑工人吗：2027 年更像物流瓶颈](https://newsletter.semianalysis.com/p/is-the-us-running-out-of-people-to) ⭐️ 7.0/10

rss · SemiAnalysis · 12月12日 08:22

**「背景」** 美国关键 IT 容量预计从 2025 年底的 39GW 增至 2030 年的 269GW，2028–29 年将出现史上最大建设潮，2027 年被视为建设活动拐点，作者由此追问美国是否有足够人手把数据中心建起来。

**「方案」** 文章的核心判断是，劳动力稀缺真实存在，但更像区域性和超本地化的物流与调配问题，而非全国性的结构性缺人：工人总量可能够，却不在正确的州、工会辖区或离工地数百英里内。为量化可用人力，作者按执照、熟练工票和商业项目经验等门槛，把各工种薪资就业存量折算成“可胜任”份额；以电工为例，75.7 万就业者先折为约 28.3 万可胜任者，再扣除筛查、缺勤和流失后得到约 23.5 万可部署人力（约 31%），并预计到 2028 年初增至约 25.4 万。模型用 2026 年实际排班回测 10%–70%的八档可胜任比例，认为 35%–50%与 2026 年动态吻合；作者又按近三年约 3%的年增速假设供给增长，并给出十二个工种薪资就业从约 460 万增至 500 万、电工从 69 万增至 75.7 万的背景。据此，作者估算 2027 年数据中心平均每天需要约 37.3 万名现场建筑工人，2026–2030 年累计约 200 万个工人年。作者列举的缓解路径包括模块化减少现场工时、跨州调配与激励、放宽学徒比例以及再培训留人；xAI 借助工厂集成机架和电力设备把峰值用工压到同行的约 1/2–1/3，而按作者测算，最忙月份仅需比当前薪酬高约 7%，即使全国调人，最坏也只是让项目推迟几个月。

**「启示」** 因此，作者的核心结论是：未来两年劳动力不会成为美国数据中心建设的结构性瓶颈，真正的挑战是把合适的人在对的时间送到对的地点。这也使模块化、物流和留人策略从辅助手段变成支撑 2027 年建设拐点的核心能力。

**标签**: `#datacenter construction`, `#construction labor`, `#infrastructure forecasting`, `#modularization`, `#AI infrastructure`

---

<a id="item-tech-blog-2"></a>
### [软件缺陷是社会建构的](https://seangoedecke.com/software-bugs-are-socially-constructed/) ⭐️ 6.0/10

rss · Sean Goedecke · 12月13日 00:00

**「背景」** 程序的速度、内存占用是独立于人的客观事实，但作者指出，&quot;有没有 bug&quot;并非程序自身的属性，而是程序与使用、维护它的人之间关系的判断。若把 bug 当成可被穷尽清除的技术瑕疵，就会误判工程质量与 AI 的作用。

**「方案」** 作者用亲身经历说明：他曾花几天把新手引导流程做得&quot;更聪明&quot;，隐藏了用户无权操作的设置项，结果收到&quot;同事能看到设置 Y、我看不到&quot;的间歇性视觉 bug 报告，最终回滚——精心设计的功能被用户判定为 bug。同理，功能的缺失也是 bug：用户不关心你是没实现还是实现失败，只关心它不能用。像 Linux 这类专业工具则存在&quot;是你用错了&quot;型 bug，只有足够熟练的用户才有权判定。至于崩溃、500 错误、编译器拒绝合法代码这类&quot;明显 bug&quot;，只是社会建构谱系中共识最强的一端，仍然是人在判定。谁有判定权取决于项目规模：小项目里是开发者与程序的关系；项目变大后变成用户与程序的关系，开发者说&quot;这不是 bug 是特性&quot;几乎不会让用户信服；在大公司里则变成所有者与程序的关系，经理决定什么算 bug，免费用户眼中的特性遇到大企业客户眼中的 bug 时，前者多半被&quot;修复&quot;。由此作者认为无人能写出无 bug 的代码：那要求开发者、老板和用户对程序该做什么完全一致，而这种一致关乎人与人之间不可化约的分歧，与程序无关。减少&quot;明显 bug&quot;仍然值得做，近两年 AI 代理已很少犯 off-by-one 或变量写反这类人类常犯的错误。

**「启示」** bug 的边界本质上是利益相关者之间权力与预期的映射，接受这一点既能让人在写下 bug 时不必过度自责，也能对超人类 AI 究竟能改变什么保持合理预期。

**标签**: `#software engineering`, `#bug triage`, `#software quality`, `#product management`, `#socio-technical systems`

---
{% endraw %}
