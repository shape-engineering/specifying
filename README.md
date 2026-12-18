# Specifying

Specifying 的目标是打造一套**以行为规格驱动开发的 AI 原生工程环境**（spec-driven, AI-native harness），让人和 AI Agent 围绕同一份规格审查需求、指导实现、验证变更。

我们希望把行为规格（Spec）作为长期维护的项目资产。它记录团队确认的产品承诺，说明在给定前提和输入下，哪些结果必须出现，哪些可以接受，哪些必须排除。实现可以反复调整，团队和 Agent 仍能据此判断哪些行为必须保留，哪些选择可以重新讨论。

## 试用一个行为

[Tecith 试用包 v0.1](examples/tecith/README.md) 从 Studio UI 的一次 Node YAML 校验开始。先看校验失败后保留画布的样本，再交给检查器一个清空画布的候选，确认它能定位到具体承诺。试用只需一份 YAML 和 Python 3.10+。欢迎把第一处写不出、查不出或解释不清的地方连同最小样本带回来。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/check_spec.py examples/tecith/node-yaml.yaml --run
```

维护者执行 `.venv/bin/python tools/package_trial.py` 可生成 `dist/specifying-tecith-v0.1.zip`，内含试用说明、检查器、正反例及试用测试。试用者无需克隆仓库。

## 让规格本身更容易审查

以 OpenSpec 等规格驱动工具为参照，Specifying 把重点放在需求的结构化建模、形式化判定和可视化审查上。

例如，行李报价的候选政策写着「相同条件的待处理报价可以复用」。如果用户再次点击提交，系统保留原报价，又受理了一笔新报价，这符合要求吗？

- **结构化建模**让团队分别记录提交条件、受理身份和处理阶段。两次提交内容相同，仍可能对应两笔不同的受理。
- **形式化判定**让团队检验两种解释。如果复用和新建都允许，新增一笔就合规。如果必须复用，新增一笔就违规。手册中的规则 AR08 采用了后一种解释。
- **可视化审查**让团队并排回放两条路径。即使页面都显示「处理中」，评审者也能从关联的受理记录中看到数量差异。

在这个例子中，Agent 可以提出两种解释，构造能区分它们的样本，再调用检查工具找出与现有规则冲突的结果。团队通过视图审查差异，决定要承诺哪一种行为。Agent 据此更新规格、修改实现，并用同一组样本验证变更。

## 我们要建设的能力

| 组成 | 要解决的问题 |
| --- | --- |
| 方法指南（Guide） | 帮助团队从产品意图或已有行为出发，确定观察边界，写出规则、样本和场景，识别尚待决定的问题。 |
| 规格元模型（Metamodel） | 定义行为、事实、规则、样本和路径的结构、职责与引用关系。 |
| 语义规范（Semantics） | 约定表达式的类型、求值与规则合取，使人和工具可以复核同一项判定。 |
| 表达式语言（Expression Language） | 让规则和领域定义使用统一写法，提供带类型和来源位置的语法树，供检查器、Agent 和视图使用。 |
| 检查工具（Tools） | 依据元模型检查引用、类型、样本完整性和路径衔接。对可判定的规则给出检查结果、依据与反例，区分违反约束和证据不足。 |
| Agent 技能（Skills） | 帮助 Agent 提取候选规格、追问歧义、构造判别例、分析变更影响，并根据检查反馈修订规格或实现。 |
| 可视化视图（Views） | 从同一份规格生成决策表、规则图、场景路径和原型回放。评审者可以从一处可见结果追溯到样本、规则和决策依据。 |

## 与 Shape Engineering 的关系

规格可以在不同阶段形成。团队可以根据当前的不确定性选择从哪里开始。

- 当关键承诺已经清楚时，可以**先写规格**。团队审查规格后，由 Agent 据此实现和验证。
- 当需求还需要通过使用来发现时，可以**先做出可运行的 Shape**。按照 [Shape Engineering 的原则](https://github.com/shape-engineering/shaping/blob/main/principles/README.md)，团队从少量意图和约束开始探索，无需预先完成整套设计。Agent 从运行行为、用户反馈和团队决策中提取候选规格，交由团队确认后保存。

从已有软件提取规格时，要分清「现在观察到了什么」与「以后必须保证什么」。只有经过确认的承诺才进入规格基线，避免把偶然的实现细节或缺陷固化成需求。后续每次迭代都可以用这份基线检查变更，也可以根据新证据修订承诺。

## 如何判断一项工作是否值得做

提出新的建模概念、工具或 Skill 时，先用一个具体例子说明它能帮助谁完成哪项判断。优先推进能让团队发现需求歧义、让 Agent 获得可复核的反馈，或让已确认的承诺在下一次变更中继续发挥作用的工作。

## 当前进展

《行为规格建模手册》用一个端到端的行李报价案例，讲解怎样把产品团队的意图写成可审查、可判定的黑盒行为规格。**当前版本为 v1.2 中文评审稿。**

[行为规格元模型 v0.7](metamodel/README.md) 定义规格对象、职责和引用关系。[行为规格语义规范 v0.7](semantics/README.md) 定义如何解释值、表达式与规则，并附有[跨实现验证数据](semantics/conformance.json)。[行为规格表达式语言 v0.6](expression-language/README.md) 定义语法、带类型的抽象语法树和领域函数的调用方式。三份候选规范与手册、行李报价案例分别维护版本。

[行李报价 v0.11 评审切片](examples/baggage-quote/specification.v0.11.yaml) 让 B01 和 B02 共享草稿有效性定义。`--rule AR08` 可查看展开后的条件，`--binding draftOK` 可追踪哪些规则和样本需要复核。运行 `.venv/bin/python tools/compare_b02.py` 可[逐版核对六份规格、规则判定和变异证据](semantics/b02-review.md)。手册与离线工作台仍使用 v0.6。

工具已能独立检查 YAML 的结构、引用、样本和路径。针对 B02 重复提交，工具先检查表达式类型和读取前提，再分别报告候选符合性、受理分支覆盖和规则一致性证据。[用变异案例复核](semantics/b02-review.md)可以看到，停用 AR08 会留下受理选择缺口，放宽 AR09 则可能让两条规则分别要求受理总数为 1 和 2。产品专用原语扩展、轨迹求值、Agent Skills 和从规格生成多种视图的工具仍是建设目标。

[下载离线手册](https://raw.githubusercontent.com/shape-engineering/specifying/main/docs/behavior-specification-modeling-handbook.v1.2.html) · [查看手册源文件](docs/behavior-specification-modeling-handbook.v1.2.html) · [行李报价案例](examples/baggage-quote/)

**只读手册，下载一个 HTML 即可。** 在浏览器中打开本地文件，首页可启动交互工作台。第 08 章可导出同版 YAML 和工作台。若 GitHub 显示源码，请在文件页选择 **Download raw file**。阅读、搜索、深色模式、工作台和打印均可离线使用。

### 从一次重复提交开始

普通会员输入 25.3 kg，点击「获取报价」。上一笔报价 Q1 正在处理时，按当前候选规则，这次提交沿用 Q1。若 Q1 已完成，同样的点击将受理新的报价。样本 E17 选用 Q3 作为新身份。差别来自提交前的 Context。

1. 在手册首页切换「正在报价」和「报价完成」，比较 E07 与 E17。
2. 打开工作台，沿 SC08、SC09 回放「先重提」与「先完成」两种顺序，观察报价身份和画面的变化。
3. 回到规则 AR08 与 AR09，查看它们各自的适用条件，再追溯到决策 D04。产品仍需确认哪些情况下必须沿用 Q1。
4. 读取[表达式语言案例](expression-language/baggage-quote.md)，追踪 `hasMatchingPendingQuote` 如何从草稿有效性、报价阶段和条件等价得到。
5. 按[元模型验证步骤](metamodel/README.md#用一次重复提交检验元模型)运行检查，观察为什么 Q1 仍在等待时新增 Q2 会违反 AR08。

### 按问题阅读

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

### 仓库中的案例

| 文件 | 用途 |
| --- | --- |
| [specification.yaml](examples/baggage-quote/specification.yaml) · v0.6 | 参考规格的数据源，含 6 项候选决策、3 个行为、29 条规则和 34 份完整样本 |
| [specification.v0.7.yaml](examples/baggage-quote/specification.v0.7.yaml) · 评审切片 | B01、B02 的共享定义、16 条规则和 22 份正例 |
| [specification.v0.8.yaml](examples/baggage-quote/specification.v0.8.yaml) · 评审切片 | DD02 的调用前提、DD08 的条件构造和派生记录不变量 INV05 |
| [specification.v0.9.yaml](examples/baggage-quote/specification.v0.9.yaml) · 评审切片 | 记录验证边界、隐式循环和逐次读取证明 |
| [specification.v0.10.yaml](examples/baggage-quote/specification.v0.10.yaml) · 评审切片 | 2 条状态规则、16 条行为规则和 DD02 的调用证明 |
| [specification.v0.11.yaml](examples/baggage-quote/specification.v0.11.yaml) · 当前切片 | 草稿级 DD01、绑定来源与影响分析、条件展开及反例 |
| [compare_b02.py](tools/compare_b02.py) | 逐版对照草稿解释、B02 共同规则、覆盖、冲突与读取证据 |
| [workspace.html](examples/baggage-quote/workspace.html) · v0.8 | 独立工作台，关联三种地图、领域模型、决策和样本证据 |
| [README.md](examples/baggage-quote/README.md) | 阅读路线、评审范围及复核方法 |
| [check_expressions.py](tools/check_expressions.py) | 查看 B01、B02 的带类型表达式树、下标和调用证明及样本执行记录 |
| [check_spec.py](tools/check_spec.py) | 核对结构，按 `--b01 --b02` 检查状态和行为，可追加 B02 候选样本 |
| [check_reference.py](tools/check_reference.py) | 检查三份文件的数据一致性、引用、路径衔接与边界证据 |

行李政策仅供建模练习。工作台和手册内嵌同一版案例，下载后无需请求外部资源。具体时限 T 等产品选择仍待确认。

[上一版手册 v1.1](docs/behavior-specification-modeling-handbook.v1.1.html)
