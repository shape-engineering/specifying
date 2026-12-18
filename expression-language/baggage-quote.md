# 从草稿到重复提交

[表达式语言 v0.6](README.md) · [元模型 v0.7](../metamodel/README.md) · [语义 v0.7 的对照验证](../semantics/b02-review.md) · [v0.11 切片](../examples/baggage-quote/specification.v0.11.yaml)

## 两个行为共享判断，分别选择草稿

编辑检查 `editedDraft`，提交检查 `before.draft`。两者的 `draftOK` 都调用 DD01 `isDraftAdmissible(draft)`。DD01 在同一份草稿上调用 DD06 和 DD07。B01 的 `currentMatchesEditedDraft` 比较等价条件，不检查阶段。B02 还通过 DD03 计算无效字段。B01 的 AR21 要求编辑时清空错误提示，即使草稿无效也如此。

```text
if count(before.current) = 1 and draftOK
then before.current[1].phase = "Pending"
     and equivalentConditions(interpretConditions(before.draft),
                              before.current[1].submission.conditions)
else false
```

这是 B02 的 `hasMatchingPendingQuote`。E07 在此调用 DD02，随后 AR08 要求保持当前报价和受理数。E17 的 Q1 已完成，复用判断不需要转换条件，AR10 比较新受理条件时才调用 DD02。E04 输入无效，不进入任一转换位置。`--proofs --example E07` 可同时查看表达式、调用证据和两端状态的 SR01、SR02 判定。

## 旧切片 v0.9 的记录构造与读取证明

会员输入 `Regular`、重量输入 `25.300`。编辑时需要知道当前报价是否仍适用。提交时还要知道当前报价是否在等待。两处都调用 DD08 的 `interpretDraft(draft: QuoteDraft) → DraftInterpretation`。

| DD08 的字段 | 定义与输入 | 结果 |
| --- | --- | --- |
| `draft` | 形参原值 | 保留 `"25.300"` |
| `membershipValid` | DD06 `isMembershipValid(draft.membership)` | `true` |
| `weightValid` | DD07 `isWeightValid(draft.weightText)` | `true` |
| `admissible` | DD01 合取两个有效性值 | `true` |
| `conditions` | DD08 仅在有效时将 DD02 返回的单个条件包成列表 | 一组 Regular、25 300 g |
| `invalidFields` | DD03 根据两个有效性值列出错误字段 | `[]` |

例如将重量改为 `"25.3000"`，DD07 返回假。完整业务条件为 `[]`，错误字段为 `["weightText"]`。B01 的 AR21 要求编辑后清空当前错误提示。B02 的 AR07 要求无效提交后提示所有错误字段。两个行为对同一事实承担不同义务。

DD06、DD07 的 `decisionRefs` 均指向 D02。DD08 通过字段表达式调用它们。定义与字段可换序，`self.admissible` 建立一条明确的字段依赖。DD02 在调用前用 DD06、DD07、DD01 检查草稿，会员集合、重量格式与阈值各有一处定义。

```text
DD02.requires    isAdmissible(isMembershipValid(draft.membership), isWeightValid(draft.weightText))
DD08.conditions  if self.admissible then [interpretConditions(draft)] else []
INV05            admissible = (count(conditions) = 1)
```

第一行只约束转换调用。第二行让所有草稿都有解释。第三行检查完成的记录，适用于 `fields` 及单个记录表达式。E04 中草稿已知无效，条件为空，转换不会运行。直接调用转换会得到 M06。错误字段集合还要求元素唯一。

## v0.9 如何判定复用

B01 对编辑前后分别调用 `interpretDraft(before.draft)` 和 `interpretDraft(editedDraft)`。B02 只需前者，直接命名为 `beforeCheck`。B02 的局部绑定 `reusable` 如下。

```text
if count(before.current) = 1 and beforeCheck.admissible
then before.current[1].phase = "Pending"
     and equivalentConditions(beforeCheck.conditions[1],
                              before.current[1].submission.conditions)
else false
```

DD04 定义业务等价，比较会员和克数。D04 在此基础上选择仅复用待处理的当前报价。AR08 要求满足复用条件时保持当前报价和受理总数。AR-S01 独立保护每一笔历史记录。AR10 比较完整的条件记录。

`--ast bindings.reusable --example E07` 能看到三处读取。第一处读取当前阶段，第三处读取当前报价条件，两者都由 `count(before.current) = 1` 保护。第二处读取 `beforeCheck.conditions[1]`，选中的依据为真分支中的 `beforeCheck.admissible` 和本次 DD08 结果上的 INV05。改用 `count(beforeCheck.conditions) = 1` 保护该读取时，`recordGuards` 为空，DD08 仍须检查 INV05。

推导不依赖 DD02 或 DD08 的具体语法形状。若改成有效时也返回空列表，E07 会在 DD08 构造完成时报告 M06。若删除 INV05，参考检查器没有足够依据证明读取安全，报告 `unproven read`。即使样本通过，检查仍未完成。

## 原语契约

| 定义 | 支持范围 |
| --- | --- |
| P01 `matches` | 仅支持 DD07 所用的 ASCII 十进制格式族，小数位上限为 1 至 9。其他模式报告能力缺口，不执行任意正则。 |
| P02 `number` | 分组参数为空格，小数点为点，输入不含分组字符。用精确有理数表示十进制数。 |
| P03 `membershipTier` | 只接受领域枚举中的原文，不修剪或猜测。 |
| P04 `grams` | DD02 完成公斤到克的换算，P04 检验正整数并赋予 WeightG 类型。禁止隐式舍入。资源不足保留 `evaluation-limit`。 |

原语的公开函数名、签名和契约在领域模型中。检查器只为注册的实现标识提供运算，并核对签名。E19、E29 的 `32.001` kg 都应得到 32 001 g。

## 保留旧版作对照

[原始 YAML](../examples/baggage-quote/specification.yaml)、手册和工作台保留 v0.6 与 `FEEL-candidate-profile`。只有这条兼容路径使用[旧版来源表](../examples/baggage-quote/review/expression-profile.json)。每项来源带有 `rule` 或 `definition` 类别。旧适配器识别恒真条件下对 `checks` 的全称等式，读取右侧构造字段，随后仍检查原规则。它也处理 `DraftInterpretation of`、`list contains`、旧过滤写法与 DD02 的显式类型转换。

| 版本 | B01 编辑 | B02 提交 | B03 交接 |
| --- | --- | --- | --- |
| v0.6 | 29/31 处语法可解析，AR01、AR02 使用动态字段选择 | 35 处定型。12 条规则、3 个绑定、4 项定义及 4 项不变量 | 33/36 处语法可解析。唯一对象选择、条件绑定与除法待处理 |
| v0.7 切片 | 35 处定型。按 `FieldName` 的两个枚举值展开 AR01、AR02 | 39 处定型。10 条规则、2 个绑定、13 处定义表达式（含前提、字段）及 4 项不变量 | 未迁移 |
| v0.8 切片 | 36 处定型 | 40 处定型。新增 INV05，DD02 改为单参数，DD08 负责条件列表 | 未迁移 |
| v0.9 切片 | 36 处定型 | 40 处定型，7 处下标读取，按执行分支核对实际证明 | 未迁移 |
| v0.10 切片 | 29 处定型，1 处 DD02 调用 | 36 处定型，5 处下标读取，2 处 DD02 调用 | 未迁移 |
| v0.11 切片 | 27 处定型，3 个绑定，1 处 DD02 调用 | 36 处定型，5 个绑定，2 处 DD02 调用 | 未迁移 |

[原写法的往返测试](../tests/test_expressions.py)在 v0.6 内比较规范化前后的 144 个规则判定。[跨版本对照](../tools/compare_b02.py)比较 B02 的 120 个共同判定和独立草稿预期，最新一轮还核对 B01 的 77 个判定。两项检查的分母不同，因为 v0.7 已将 AR-V01、AR-V02 的判据移到 DD06、DD07。运行命令见[语言规范 §5](README.md#5-复核)。
