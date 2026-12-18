# 行为规格元模型 v0.7

这份候选元模型基于[手册 v1.2](../docs/behavior-specification-modeling-handbook.v1.2.html) §02.3 与第 03 章，定义一份规格包含哪些对象、对象如何关联、表达式在哪个作用域中解释。[行为规格语义规范 v0.7](../semantics/README.md) 另行约定值的含义、相等性、规则求值与判定。实例保留自己的版本，例如[行李报价 v0.6](../examples/baggage-quote/specification.yaml)。

## v0.7 的边界

评审一个对象时，分别判断它**约束谁、是否必须出现、工具能检查到哪里**。例如，行为可以没有绑定。一旦 AR08 读取 `hasMatchingPendingQuote`，这个绑定的定义就参与决定合法结果。反过来，即使评审要求提交 E07，它也只提供一个具体见证。

| 角色 | 规范性及适用范围 | 结构要求 | 当前检查能力 |
| --- | --- | --- | --- |
| 规格声明 | 选定版本、边界、权威与语义约定 | 一份主声明 | 检查标识与范围引用，B01、B02 核对语义配置 |
| 产品行为核心 | Domain Model、Behavior、Rule 共同约束单步。已批准的 Temporal Contract 约束轨迹 | 领域模型和至少一个行为、规则必填。其余按承诺引入 | 通用结构检查，评审切片的 B01、B02 单步判定。轨迹单列为未求值 |
| 来源与依据 | Intent、Decision、政策原文和待决项用于解释承诺、审查充分性 | 可选。显式引用必须解析 | 追溯引用，不替团队裁决 |
| 验证证据 | Example、反例和观察记录提供待判定的候选值 | 可选。存在时须完整 | 核对样本、适用规则和部分判别例 |
| 阅读与体验视图 | Scene、Transition、Scenario、Frame 和原型定位承诺 | 可选。路径存在时须可衔接 | 核对引用与连续性，呈现保真度另行审查 |

另有两类要求约束建模工作。[完整性规则](integrity-rules.md) 约束规格结构，充分性准则用于评价规格相对于意图、样本相对于目标是否足够。行李报价原始 YAML v0.6 的 `normativeScope` 包含 `contextAdequacy`，所以该节必须存在。其内容要求建模者保留足以判定结果的历史事实，不作为 B02 的第 13 条业务规则。

## 一份规格至少要写什么

[JSON Schema](specification.schema.json) 采用 Draft 2020-12。[完整性规则](integrity-rules.md) 说明哪些检查需要读取其他对象，哪些判断仍由人负责。

| 角色 | 对象与关系 | 行李报价 v0.11 中的例子 |
| --- | --- | --- |
| 版本和边界 | 每份 `specification` 声明一个标识、版本和主观察边界 | `baggage-quote`、`0.11`、`modelSemantics.boundary` |
| 领域模型 | 一个 `domainModel` 声明事实、值域、身份、基数、相等性、派生定义及表示事实的结构视图 | `WeightG`、`QuoteContext`、DD04 |
| 行为 | 至少一个 Behavior。每个行为有触发来源、一份签名、零或多个局部绑定、至少一条行为规则引用 | B02 绑定 `hasMatchingPendingQuote`，引用 AR08 等 |
| 规则 | 每条 Rule 有唯一标识、种类、条件和约束。两种规则共享标识空间 | SR01 适用于 QuoteContext，B01、B02 共享 AR-S01 |

四个顶层字段是最小文档结构。要判定一项承诺，还须能够解释其引用的全部定义、领域约束和语言版本。若声明了 `normativeScope`、`upstream`、`nonNormativeViews` 或 `candidateExtensions`，引用的节必须存在，各节角色不能冲突。

## 状态规则与行为规则

领域模型说明事实的含义及确定方式。规则约束允许出现的状态或变化。判断一项承诺的作用域时，先固定观察边界。只需一份状态就能判定且所有到达方式都必须满足的承诺，写为 State Rule。需要知道哪次行为发生、它的激励或前后差异的承诺，写为 Behavior Rule。即使约束只引用 `after`，只要它限于一次特定行为，仍属于行为规则。

| 字段与关系 | State Rule | Behavior Rule |
| --- | --- | --- |
| `kind` | `state` | `behavior` |
| `contextType` | 必填，指向至少一个行为签名中的前置或后置记录类型 | 禁止声明 |
| 适用方式 | 逐端按签名中的类型自动匹配 | 至少被一个行为的 `ruleRefs` 引用 |
| 名称环境 | 单份状态的字段和领域纯定义 | 所属行为的步骤名称、绑定和可见定义 |
| 判定位置 | 起点和候选终点分别检查 | 对同一次行为步求合取 |

两类规则均有 `id`、`condition`、`constraint`，可用 `decisionRefs` 追溯来源。`focusRules` 可以标注该样本适用的两类规则，不改变执行范围。状态规则不会因同类型记录作为实参或嵌套值出现而自动触发。状态检查与行为合取的关系见[判定语义](../semantics/rule-evaluation.md)。

```yaml
rules:
  - id: SR01
    kind: state
    contextType: QuoteContext
    condition: 'true'
    constraint: every v in current satisfies (some s in accepted satisfies s = v.submission)
    decisionRefs: [D05]
  - id: AR08
    kind: behavior
    condition: hasMatchingPendingQuote
    constraint: after.current = before.current and count(after.accepted) = count(before.accepted)
    decisionRefs: [D04, D05]
```

[行李报价 v0.10](../examples/baggage-quote/specification.v0.10.yaml) 只在类型上声明 `current` 基数和 `accepted` 身份唯一性，取代 INV1、INV2。SR01 承接 INV3，SR02 承接 INV4 的阶段与费用关系。AR-S01 同时约束编辑和提交，需要比较前后历史，仍为行为规则。

## 共享领域定义

`domainModel.definitions` 记录可复用的领域判断和构造。**能由领域输入唯一确定的事实写成定义，产品对合法状态和行为结果的承诺写成规则。** 判断会员是否有效只需要会员原文。提交无效草稿时，受理数量要保持、错误字段要齐全，分别由 AR05、AR07 约束。编辑时 AR21 要求清空错误。两个行为因此能共享判断，同时保留不同承诺。

| 声明位置 | 含义与约束 |
| --- | --- |
| `id`、`name` | 前者用于模型引用，后者用于函数调用。各自在领域定义中唯一。 |
| `parameters`、`resultType` | 具名、有序、无重名的形参及其类型，结果为一个声明类型。无参时写 `[]`。 |
| `requires` | 可选的 Boolean 前提，只读参数及依赖定义。省略时须覆盖全部签名允许的输入，原语另受其契约约束。 |
| `expression`、`fields`、`primitive` | 三选一。表达式给出整个值。字段映射逐项构造完整记录。注册原语须附 `contract` 说明适用域、结果与精度。 |
| `decisionRefs` | 可追溯至政策选择。改变 Decision 文本不会直接改变求值。 |

[行李报价 v0.10](../examples/baggage-quote/specification.v0.10.yaml) 在 D02 下定义了会员判断。

```yaml
- id: DD06
  name: isMembershipValid
  parameters: [{name: membership, type: RawText}]
  resultType: Boolean
  decisionRefs: [D02]
  expression: 'contains(["Regular", "Gold"], membership)'
```

### 领域概念与表达结构

`QuoteDraft` 是用户原文，`QuoteConditions` 是报价依据，`QuoteSubmission` 保留受理身份和对应条件。有效性、业务条件和无效字段由 DD01–DD03、DD06、DD07 确定。B01、B02 通过局部绑定选取需要的判断。B01 只解释编辑后的草稿，B02 解释提交前的草稿。遇到有效输入，调用方在需要条件的分支中直接调用 DD02。B02 的无效字段由 DD03 派生，产品是否显示它们由各条行为规则决定。

v0.9 将这些判断汇总为 `DraftInterpretation`。在当前边界内，没有行为需要独立引用或跨步保留这一整份记录，v0.10 因此省去该结构、DD08 和 INV05。原有定义的业务含义及决策依据保留。旧版结构和证明见[案例对照](../semantics/b02-review.md)。工具为比较或展示而汇总的字段不自动成为规格对象。

`expression` 和 `fields` 仍可给出有业务需要的派生记录。字段构造可通过 `self` 共享已确定的同级字段。两种写法均需检查返回类型、取值限制和适用的记录不变量。

### Binding 与 Domain Definition

判断放在哪里，先问换一个行为后，给定相同参数能否独立回答同一个问题。再问修改这个判断会改变哪项产品承诺。

| 问题 | 归属 | 行李报价 v0.11 |
| --- | --- | --- |
| 一份草稿本身是否有效 | Domain Definition，显式参数与结果，不能读取步骤或规则 | DD01 `isDraftAdmissible(draft)` 同时检查同一份草稿的会员和重量，DD02 以此为前提 |
| 这一步观察哪份草稿 | Binding，选取或构造局部值，应用共享定义 | B01 构造 `editedDraft` 后得到 `draftOK`。B02 对 `before.draft` 调用 DD01，另保留 DD03 所需的 `memberOK` 和 `weightOK` |
| 哪些输入会触发哪项义务 | Behavior Rule，允许把复杂条件命名为 Binding | B01 的 `currentMatchesEditedDraft` 影响 AR03、AR19。B02 的 `hasMatchingPendingQuote` 影响 AR08–11。保留、移除、受理等后果只写在规则约束里 |

直接或间接参与条件或约束的绑定属于规范性核心。修改它时，即使规则文本未改，也要审查受影响的规则和样本。局部条件应能从规则展开，带出决策依据。若加入新门槛，需明确由哪项决策支持、哪些对照样本能区分前后含义。是否复用由 D04 和规则定，匹配事实本身不授权任何后果。仅为展示整理的值留在视图中，避免进入求值和验证路径。

### 不变量的验证边界

v0.7 沿用 v0.5 的记录验证机制，限于非行为上下文的记录类型。禁止用 `domainModel.invariants` 或旧式 `structuralViews.constraints` 重复声明状态规则。`contextType` 指定受约束的记录类型。每个实例在自己的作用域内接受检查。声明本身只产生检查义务。模型作者无需填写证明或列出不变量之间的依赖。

| 记录从哪里来 | 何时检查 |
| --- | --- |
| 行为签名中的前后状态、激励 | 检查签名和嵌套记录。状态规则只在对应的状态边界生效 |
| 定义的记录实参 | 进入调用时，先于 `requires` 和本体。即使函数只返回 Boolean 也要检查 |
| 内联记录、`fields` 构造结果、定义返回值、局部绑定 | 值完整时，在交给下游前检查。未完成的 `self` 不能提供证明 |
| 记录字段与列表元素 | 沿声明类型递归到每份记录。外层只读一个字段也不免除其余检查 |

先查形状和值域，再独立检查每个谓词。一个不变量不能预设自己或同级不变量成立。若检查记录必然再次触发同一检查，按[完整性规则 M06](integrity-rules.md)拒绝循环。若缺少读取依据，保留检查缺口。两种情况都不能导出可供其他表达式使用的保证。

只有在相同规格版本、同一步、同一记录实例上，已验证的关系才可结合当前分支的已知事实使用。例如在 v0.9 中，编辑前的草稿解释不能为编辑后的记录提供 INV05 证明。v0.10 将同一原则用于[调用前提](../semantics/expressions.md)。检查编辑前的草稿不能证明编辑后可以转换。验证数据单独维护，本版不引入 `ensures`。

### 引用方向

- 行为用 `domainDefinitions` 指定可用定义及其传递依赖。`bindingSources` 的 `definitionRefs`、`decisionRefs` 分别指向可见定义与决策。这些引用帮助追溯，执行依赖由实际表达式确定。
- `ruleRefs` 只选择行为义务。领域定义不可读取行为绑定、样本或规则判定，也不能把规则等式反解成字段来源。相同文本的 ID 按引用位置解析，禁止无类别的 `source` 回退查找。
- 元模型约定声明的形状与引用方向。领域实例给出各项业务判断。[语义规范](../semantics/expressions.md)规定定义域、唯一性和失败处理。语言只需要解析调用及字段路径。检查器执行这些约定。

## 规范性表达式

[表达式语言 v0.6](../expression-language/README.md) 约定下列位置可以怎样书写。语言版本独立于元模型和语义版本。

| 位置 | 预期类型 | 作用域 |
| --- | --- | --- |
| Domain Definition | 声明的结果类型，前提为 Boolean | 具名参数、依赖定义、构造中的同级字段 |
| 记录不变量 | Boolean | 单份非上下文记录的字段与可用定义 |
| Binding | T | 一个行为中的局部名字 |
| State Rule 的条件与约束 | Boolean | 受检状态的字段与领域定义 |
| Behavior Rule 的条件与约束 | Boolean | 引用这条规则的各个行为 |
| 已批准的 Temporal Contract.constraint | 轨迹谓词 | 起点、责任对象及观察区间 |

## 版本与兼容

[v0.11](../examples/baggage-quote/specification.v0.11.yaml) 声明 `metamodelVersion: "0.7"`。采用本版进行表达式检查时，每个局部绑定都要声明结果类型和表达式。直接调用了领域定义的绑定须给出准确的直接引用。

[v0.10](../examples/baggage-quote/specification.v0.10.yaml) 声明 `metamodelVersion: "0.6"`，每条规则都显式给出 `kind`。旧版继续按其原作用域解释。[版本矩阵](../semantics/README.md)给出语义和表达式语言的配套版本。

[v0.9](../examples/baggage-quote/specification.v0.9.yaml) 声明 `metamodelVersion: "0.5"`。[v0.8](../examples/baggage-quote/specification.v0.8.yaml) 保留元模型 v0.4。[v0.7](../examples/baggage-quote/specification.v0.7.yaml) 继续按元模型 v0.3 的兼容路径处理。仅旧版 `baggage-quote` v0.6 且未声明元模型版本时，允许使用旧的定义等式。适配器通过[带类别的旧来源表](../examples/baggage-quote/review/expression-profile.json)读取 AR-V01、AR-V02，保留旧判定作为对照。其他兼容约定如下。

- `structuralViews` 是该实例的紧凑书写形式。引用的事实、类型、基数和相等性具有规范性。旧版 `constraints` 按 QuoteContext 不变量读取，升级时按约束性质迁移至类型或 State Rule。
- 旧式 Binding 是表达式文本，由已知的解释约定确定返回类型。新式 Binding 可写 `expression` 和 `resultType`。类型名须可解析。一般表达式的类型推断仍需语言实现。
- TC01 属于 `candidateExtensions`。若批准一项时间承诺，需提供独立的轨迹约束，将状态设为 `ratified` 并同步范围声明。演练里的公式、期限和履行条件不会自动转成产品承诺。

## 从签名读到样本

| 位置 | 签名中的声明 | 样本必须给出的值 | E07 |
| --- | --- | --- | --- |
| C | `context.before` | `before` | 普通会员、25.3 kg，已受理 Q1，Q1 等待中，无错误 |
| I | `input` | `input` | `event = SubmitQuote` |
| C′ | `outcome.nextContext` | `expectedNextContext` | 草稿、受理集合、当前报价和错误全部保持 |
| R | `outcome.independentResponses` | `expectedResponse` | `[]` |

`before` 和 `after` 分别指向 C 和 C′。样本里的空列表是一个明确取值。遗漏字段不会自动补空。状态规则按签名匹配，行为规则从 `ruleRefs` 展开，`focusRules` 只标记阅读重点。案例以行为签名、领域定义及规则为当前判定依据，单个样本不能把其他合法选择排除在外。

## 运行检查

从仓库根目录运行，使用 Python 3.10 或更新版本。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.yaml
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.v0.11.yaml --b01 --b02
.venv/bin/python tools/compare_b02.py
.venv/bin/python -m unittest discover -s tests
```

第一条检查只读 YAML，核对结构、显式引用、完整取值及路径。`--b01` 和 `--b02` 分别检查编辑和提交，先核对表达式，再按样本分别列出两端状态规则结果和行为判定。`step` 给出单步合取结果，`satisfied` 列出满足的规则，`admission` 与 `consistency` 分别报告受理覆盖与一致性证据。见[变异案例](../semantics/b02-review.md)。违反、未判定或检测到缺口时退出码为 1。离线 HTML 是否同步仍由 `.venv/bin/python tools/check_reference.py` 单独核对。

## 用一次重复提交检验元模型

沿 SC08 和 SC09 到达不同前提，再取附录 C.3 的候选结果。三次操作都是点击「获取报价」，普通会员和 25.3 kg 均不变。

| 前提与样本 | 候选结果 | 当前规则的结论 |
| --- | --- | --- |
| E07，Q1 仍在处理 | 沿用 Q1，受理数 1 → 1 | `reusable=true`，满足 AR08 |
| E17，Q1 已完成 | 保留 Q1，新受理 Q3，受理数 1 → 2 | `reusable=false`，满足 AR09、AR10、AR11。任何符合约束的新身份都可以 |
| [X-B02-duplicate](../examples/baggage-quote/review/b02-duplicate.yaml)，与 E07 相同的前提 | 保留 Q1，又受理 Q2 并置为当前，受理数 1 → 2 | `reusable=true`，只违反 AR08 |

执行下列命令应看到 `violated AR08 [D04,D05]`，退出码为 1。候选样本只在内存中追加，原始 YAML 保持不变。

```sh
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.v0.11.yaml --b02 \
  --candidate examples/baggage-quote/review/b02-duplicate.yaml
```

**这次验证沿用 D04 的候选解释。** A04 写「可以复用」，AR08 要求满足条件时必须复用。检查器可以证明新增 Q2 违反当前规则。是否允许用户主动新开一笔仍由团队通过 Q04 裁决。重复提交是否重置期限属于 Q06，单步样本无法回答。
