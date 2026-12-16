# Specifying

《行为规格建模手册》用一个端到端的行李报价案例，讲解怎样把产品团队的意图写成可审查、可判定的黑盒行为规格。**当前版本为 v1.2 中文评审稿。**

[下载离线手册](https://raw.githubusercontent.com/shape-engineering/specifying/main/docs/behavior-specification-modeling-handbook.v1.2.html) · [查看手册源文件](docs/behavior-specification-modeling-handbook.v1.2.html) · [行李报价案例](examples/baggage-quote/)

**只读手册，下载一个 HTML 即可。** 在浏览器中打开本地文件，首页可启动交互工作台。第 08 章可导出同版 YAML 和工作台。若 GitHub 显示源码，请在文件页选择 **Download raw file**。阅读、搜索、深色模式、工作台和打印均可离线使用。

## 从一次重复提交开始

普通会员输入 25.3 kg，点击「获取报价」。上一笔报价 Q1 正在处理时，按当前候选规则，这次提交沿用 Q1。若 Q1 已完成，同样的点击将受理新的报价 Q2。差别来自提交前的 Context。

1. 在手册首页切换「正在报价」和「报价完成」，比较 E07 与 E17。
2. 打开工作台，沿 SC08、SC09 回放「先重提」与「先完成」两种顺序，观察报价身份和画面的变化。
3. 回到规则 AR08 与 AR09，查看它们各自的适用条件，再追溯到决策 D04。产品仍需确认哪些情况下必须沿用 Q1。

## 按问题阅读

| 想回答的问题 | 手册位置 |
| --- | --- |
| 产品意图、设计决策、规格和实现分别承担什么责任？ | 第 02 章「概念模型」 |
| 如何给一个原子行为写出签名、领域事实和规则？ | 第 03 章「规格元模型」与第 04 章「建模指南」 |
| 什么样的样本能区分两种计费方式？如何识别未覆盖的边界？ | 第 05 章「质量与充分性」 |
| 为什么同一画面可以关联不同的交互与行为？ | 第 06 章「体验与阅读视图」及 SC07 回放 |
| 收到报价后处理正确，能否说明报价按时交付？ | 第 07 章「判定与时间语义」与 TC01 演练 |
| 如何从可观察结果追到规则、决策及待决问题？ | 第 08 章「行李报价参考规格」 |
| 哪些建模选择有依据，哪些还要验证？ | 附录 A 的决策记录、附录 C 的开放问题及附录 D 的审查对照 |

手册中按 `/`、`Ctrl + K` 或 `⌘ + K` 搜索术语和编号，例如 `B02`、`AR08` 或 `E07`。

## 仓库中的案例

| 文件 | 用途 |
| --- | --- |
| [specification.yaml](examples/baggage-quote/specification.yaml) · v0.6 | 参考规格的数据源，含 6 项候选决策、3 个行为、29 条规则和 34 份完整样本 |
| [workspace.html](examples/baggage-quote/workspace.html) · v0.8 | 独立工作台，关联三种地图、领域模型、决策和样本证据 |
| [README.md](examples/baggage-quote/README.md) | 阅读路线、评审范围及复核方法 |
| [check_reference.py](tools/check_reference.py) | 检查三份文件的数据一致性、引用、路径衔接与边界证据 |

行李政策仅供建模练习。工作台和手册内嵌同一版案例，下载后无需请求外部资源。具体时限 T 等产品选择仍待确认。

[上一版手册 v1.1](docs/behavior-specification-modeling-handbook.v1.1.html)
