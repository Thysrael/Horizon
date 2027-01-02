---
layout: default
title: "Horizon Summary: 2027-01-02 (ZH)"
date: 2027-01-02
lang: "zh"
---

{% raw %}
> 从 21 条内容中筛选出 3 条重要资讯。

---

**科技新闻**
1. [微软 TRELLIS.3 项目页上线，预训练权重尚未开放](#item-tech-news-1) ⭐️ 7.0/10
2. [报告称 ChatGPT 桌面版关闭隐私开关仍上传代码](#item-tech-news-2) ⭐️ 7.0/10
3. [Anthropic 承认误将聊天标题和位置数据发给 Sift](#item-tech-news-3) ⭐️ 7.0/10

---

## 科技新闻

<a id="item-tech-news-1"></a>
### [微软 TRELLIS.3 项目页上线，预训练权重尚未开放](https://microsoft.github.io/TRELLIS.3/) ⭐️ 7.0/10

微软上线了 TRELLIS.3 项目页，这是其 3D 资产生成模型的新一代版本，但预训练权重目前尚未提供。社区评论指出当前没有可下载的权重，提交内容也未给出可供复现的技术细节或基准结果。已有使用 TRELLIS 2 的开发者表示，他们将其用于游戏皮肤生成和 3D 打印模型制作流程，因此对新版本保持关注。现阶段 TRELLIS.3 只能视为预发布页面，无法独立测试或直接部署。

hackernews · lasajar · 1月1日 17:06 · [社区讨论](https://news.ycombinator.com/item?id=51148915)
{: .source-line}

**「背景」** 上一代 TRELLIS 2 由微软研究院开发，于 2025 年 12 月以 MIT 许可证发布，可从单张图片或文本提示在数秒内生成带 PBR 纹理的高保真 3D 资产。TRELLIS.3 的 GitHub 页面显示，其预训练模型权重的发布仍需审批，仓库中的 configs/shape.json 只描述网络架构而非检查点，示例运行还需要单独的检查点目录，放入权重和完整的推理配置。

**「影响」** 在权重和推理配置开放前，希望评估或部署 TRELLIS.3 的开发者无法将其接入现有管线；正在使用 TRELLIS 2 的游戏和 3D 打印工作流只能继续依赖旧版模型及其后处理步骤。

**「社区讨论」** 有开发者报告，自己在名为 promptknight 的竞技游戏里让玩家用提示词生成皮肤，并依靠 TRELLIS 2 加多段动画视频和骨骼映射，使任意身体结构的角色都能动起来；另一位开发者则认为这类生成模型远看不错，但直接拿来并不能得到游戏可用资产，通常存在细节偏差或面数过高，需要专门的低多边形工作流。还有人分享了用 AI 生成并打印 20 个带名字的餐巾架模型，以及用 Astra 为孩子的圣诞玩具建模的节日项目。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://github.com/microsoft/TRELLIS.3">GitHub - microsoft / TRELLIS . 3 · GitHub</a></li>
<li><a href="https://trellis2.app/blog/comfyui-3d-model-generator-microsoft">ComfyUI 3 D Generator with Microsoft TRELLIS 2: Setup Guide</a></li>

</ul>
</details>

**标签**: `#3D generation`, `#image-to-3D`, `#generative AI`, `#Microsoft`
{: .tag-line}

---

<a id="item-tech-news-2"></a>
### [报告称 ChatGPT 桌面版关闭隐私开关仍上传代码](https://telegram.me/zaihuapd/46139) ⭐️ 7.0/10

Mooth 12 月 31 日的报告称，ChatGPT 桌面版在关闭训练和遥测开关后，仍会以明文上传本地仓库的代码改动，单次上限为 1 MiB；在 macOS 版 26.1218.102019 上，即使只发送一句“hi”也会触发。报告基于反编译和虚拟机抓包，称相关事件名为 codex\_turn\_diff\_event，上传内容包括未提交改动和未被 .gitignore 排除的文件，且不做敏感信息过滤。该发现来自一份转述报告，尚未在现有材料中获得独立验证。

telegram · zaihuapd · 1月1日 01:59
{: .source-line}

**「背景」** ChatGPT 桌面版集成了 Codex 编程能力，应用内提供模型训练和遥测开关供用户选择。Mooth 的结论来自对 macOS 客户端 26.1218.102019 的反编译与虚拟机抓包，而非 OpenAI 的官方说明。

**「影响」** 据 Unite.AI 报道，OpenAI 已停用相关的 Codex 分析功能；该报道同时强调，抓包只能证明数据被传输并被端点接收，不能证明服务端保留、内部访问或后续用于训练。对处理敏感代码的开发者，Mooth 建议改用命令行版。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://www.unite.ai/openai-disables-codex-analytics-feature-after-git-diff-uploads/">OpenAI Disables Codex Analytics Feature After Git Diff Uploads</a></li>

</ul>
</details>

**标签**: `#AI privacy`, `#ChatGPT`, `#code security`, `#data exfiltration`, `#macOS`
{: .tag-line}

---

<a id="item-tech-news-3"></a>
### [Anthropic 承认误将聊天标题和位置数据发给 Sift](https://telegram.me/zaihuapd/46140) ⭐️ 7.0/10

Anthropic 更新官方支持页面，承认无意中将用户的聊天、项目及 Artifacts 标题发送给反欺诈供应商 Sift，并在部分情况下共享了移动设备位置数据；公司称 Sift 不需要这些数据，本不应发送，目前正在修复并与 Sift 合作删除相关数据。受影响范围包括 Claude 网页版和桌面版（2024 年 6 月至 2026 年 12 月）及 Claude Code 等，Claude API 等入口未涉及；Sift 表示不会用这些标题训练模型。Anthropic 首席技术官 Rahul Patil 就过去一周披露的两起隐私事件道歉，承诺审查所有供应商关系、重新审视数据收集实践并透明披露收集范围与方式。

telegram · zaihuapd · 1月1日 03:23
{: .source-line}

**「背景」** 聊天标题通常由 Claude 自动生成，用于概括对话，但据 The Hacker News 报道，标题可能逐字引用用户提示词，用户也可直接编辑。因此，即使被共享的字段只是标题，也可能暴露具体的请求内容。

**「影响」** Anthropic 已通过电子邮件通知部分用户；移动端用户需要升级到 1.260709 或更高版本。对于已经发送的历史标题和位置数据，Anthropic 表示正与 Sift 合作删除，受影响用户需关注后续供应商审查和删除进展。

<details><summary>参考链接</summary>
<ul>
<li><a href="https://thehackernews.com/2027/01/anthropic-admits-sharing-claude-chat.html">Anthropic Admits Sharing Claude Chat Titles With Fraud Detection...</a></li>
<li><a href="https://www.businessinsider.com/anthropic-collected-sent-user-data-to-vendor-for-2-years-2026-12">Anthropic Says It Sent 2 Years of User Data to Outside Firm ...</a></li>

</ul>
</details>

**标签**: `#privacy`, `#Anthropic`, `#AI industry`, `#security incident`, `#data governance`
{: .tag-line}

---
{% endraw %}
