# 用重复提交复核语义 v0.7

[语义规范](README.md) · 非规范性验证说明 · [手册 §04.5](../docs/behavior-specification-modeling-handbook.v1.2.html#b02table) · [§07.7](../docs/behavior-specification-modeling-handbook.v1.2.html#algebra) · [附录 C.3](../docs/behavior-specification-modeling-handbook.v1.2.html#conflict)

固定[行李报价 v0.6](../examples/baggage-quote/specification.yaml) 和 D04 当前解释。普通会员提交 25.3 kg。先比较 E07 与 E17，再把 E07 的结果替换成[新增 Q2](../examples/baggage-quote/review/b02-duplicate.yaml)。检查器逐份报告，`consistency` 只使用当前输入、这一份候选和可证明的数量约束，不跨样本复用见证。

| 候选 | 当前报价 | 受理数量 | 符合性 | 受理覆盖 | 一致性证据 |
| --- | --- | --- | --- | --- | --- |
| E07 | 等待中的 Q1 → Q1 | 1 → 1 | 满足，AR08 适用 | 已覆盖 | 本候选是共同解 |
| E17 | 完成的 Q1 → 新的 Q3 | 1 → 2 | 满足，AR09–11 适用 | 已覆盖 | 本候选是共同解 |
| X-B02-duplicate | 等待中的 Q1 → 新的 Q2 | 1 → 2 | 仅违反 AR08 | 已覆盖 | 单看失败结果未定，E07 另有共同解 |

## v0.10 到 v0.11 的对照

[v0.11](../examples/baggage-quote/specification.v0.11.yaml) 保留 22 份正例。B02 加入重复受理负例后共 12 步、120 个行为规则判定，B01 有 11 步、77 个判定。与 v0.10 对照时逐条比较条件值、规则判定、两端状态结果、保留绑定的值、下标读取及实际 DD02 调用。新旧名称按 `bindingReview.renames` 对齐。另核对 9 份独立草稿、5 份部分证据、缺口、冲突、历史和状态变异。

| 变异 | 判别证据 | 原判定 → 变异后 |
| --- | --- | --- |
| 编辑仅保留 Accepted | E02 前后改为 Pending、费用清空 | 满足 → 违反 AR03 |
| 重提仅允许 Regular 匹配 | E07 的草稿、历史、当前报价同步改为 Gold | 满足 → 违反 AR09 |
| 同上，结果改为新增 Q2 | Gold 版 X-B02-duplicate | 违反 AR08 → 满足 |
| 去掉 Pending 限制 | E17、E20、E29 | 满足 → 违反 AR08 |
| 把阶段检查与等价检查拆成独立绑定 | E17，再将重量置为未知 | 完整证据下 DD02 从 1 次变为 2 次。部分证据下总判定均未定，AR08 从未判定变成不适用 |
| 编辑误查旧草稿 | E03 将 25.3 改为 abc | 原先不调用 DD02，变异后静态缺证明，执行时前提为假，报告 M06 |

前两项限制在既有样本上的条件和规则判定都没有变化。Gold 两例仍然报告 `covered`。需要检查展开条件，并用新样本审查政策。把 B02 的直接来源改报 DD03 会触发 M06。若只将 D04 改成 D06，工具可提示与 AR08 的依据不一致，决策含义须由评审者确认。

[变异数据](conformance.json)与[复核程序](../tools/compare_b02.py)独立于规格。[测试](../tests/test_binding_review.py)还核对错误来源与证明。未知重量仅作为表达式证据，不能写入完整 YAML 样本。

## v0.9 到 v0.10 的对照

[v0.10](../examples/baggage-quote/specification.v0.10.yaml) 原样保留 22 份正例。SR01、SR02 分别承接 INV3、INV4，基数和身份唯一性只由类型声明。B01 与 B02 直接使用有效性判断和条件转换，移除 DD08、INV05 及其记录绑定。状态判定单列，行为规则仍有 16 条，其中 AR-S01 由两个行为共享。

| 复核对象 | 对照结果 |
| --- | --- |
| B01 编辑 | 11 步 × 7 条，77 个条件和对应的规则判定一致 |
| B02 提交 | 11 个正例和新增 Q2 的反例 × 10 条，120 个条件和对应的规则判定一致。复用、覆盖、冲突和单步结论一致 |
| 领域判断 | 9 份独立预期和 5 份部分输入一致。对照工具单独将新绑定及 DD02 的结果投影为旧版字段，行为执行不构造旧记录 |
| 原有变异 | 受理覆盖缺口、受理数量冲突和替换历史共 6 例一致 |

[验证数据](conformance.json)中的 `baggageQuote.ruleScopes` 另提供 8 个判别例。改变受理记录中的克数时，身份虽然相同，SR01 仍会排除条件不同的当前报价。`[0]` 表示有费用且金额为零，不能当作空列表。

| 变异 | v0.9 与 v0.10 的结论 |
| --- | --- |
| 把同一个新增 Q2 的结果接在 E07、E17、E20 后 | 三个终点均合法。Q1 等待中只违反 AR08，Q1 已完成或失败时满足 |
| E06 候选终点的已受理条件改为 26 000 g，当前条件仍为 25 300 g | INV3 → SR01，终点违规 |
| E06 终点的 Pending 报价有费用 `[0]` | INV4 → SR02，终点违规 |
| E07 起点的 Pending 报价有费用 `[0]` | INV4 → SR02，前提非法 |
| E03 编辑后立即提交 `abc`，分别保留空提示、反馈重量错误 | 前者仅违反 AR07，后者满足 |

[回归测试](../tests/test_rule_scopes.py)还覆盖作用域隔离、改名、条件为假或未知、读取与调用保护。静态分析识别 3 处 DD02 调用。E02 在 B01 的 `stillApplicable` 转换，E07 在 B02 的 `reusable` 转换，E06、E17 在 AR10 转换。E03、E04 均不转换。故意将 B01 的重量判断指向旧草稿时，编辑后草稿的调用前提无法证明，E03 执行时报告 M06。

## v0.8 到 v0.9 的对照

[v0.9 切片](../examples/baggage-quote/specification.v0.9.yaml) 保留 v0.8 的领域模型、行为、规则和样本。对照包含 11 个正例与 1 个反例，共 120 个共同规则判定。两版的草稿解释、复用、单步、覆盖和冲突证据一致。另重放 6 个规则或历史变异、9 个独立草稿预期、5 个部分输入，以及 B01 编辑前后的 22 份草稿解释。

B02 静态有 7 处下标读取。下表用 [`baggageQuote.readProofs`](conformance.json) 核对执行记录。表中的次数只计实际到达的下标读取。DD08 每次交付草稿解释时都检查 INV05。

| 样本 | 实际读取次数 | 哪次读取使用了 INV05 |
| --- | ---: | --- |
| E04 无效草稿 | 0 | 无 |
| E06 新受理 | 3 | AR10 的规则条件保证 `beforeCheck.admissible` |
| E07 重复提交 | 3 | `reusable` 真分支读取 `beforeCheck.conditions[1]`。另两次读取使用 `count(before.current) = 1` |
| E17 已完成后提交 | 5 | `reusable` 读到阶段后已确定不能复用，AR10 在比较新受理条件时使用 INV05 |

[读取证明回归测试](../tests/test_read_proofs.py)在内存中构造以下变异。可用 `.venv/bin/python -m unittest discover -s tests -p test_read_proofs.py` 单独运行。

| 变异 | 必须观察到的结果 |
| --- | --- |
| 向只返回 Boolean 的函数传入有效却无条件的内联记录，或直接传入含错误记录的列表 | M06，先于 `requires` 和本体。未执行的分支不产生错误实例 |
| INV06 重建同类记录再传参，或经 `requires` 和嵌套列表间接重建 | 即使调用在未选分支，也在执行前报告 M06 与循环路径 |
| INV05 借用自己、两个谓词互相借用、或经辅助定义引入未证明读取 | 报告 `unproven read`，禁止导出对应保证。改变声明顺序无效 |
| B01 用前一份草稿的标志保护编辑后的条件，或换成内容相等但未验证的实例 | 前者在 E03 实际越界，后者缺少该实例的验证证据 |
| 在 `reusable` 直接检查条件数量，或同时保留标志 | 实际读取不引用 INV05，AR10 的独立证明仍可使用 INV05 |
| 让 INV05 未决，或删除该不变量 | 未决时依赖它的读取也未决。删除时 E07 只能证明本次读到一项，E04 强制读取空列表则是 M06 |
| DD08 总给空列表并按其数量计算有效性 | INV05 仍成立。E07 被误判成无效提交，AR05 满足且 AR08 不适用，单步仍为 `satisfied`。跨版本对照在 `before_check` 发现偏差 |

## v0.7 到 v0.8 的对照

[v0.8 切片](../examples/baggage-quote/specification.v0.8.yaml)把转换前提交给 DD02，把条件列表的构造交给 DD08。INV05 在每份 `DraftInterpretation` 构造完成后检查有效性与条件数量，DD03 和返回记录都要求错误字段唯一。以下结果由[对照工具](../tools/compare_b02.py)重放，变异数据在 [conformance.json](conformance.json) 的 `baggageQuote.derivedRecords` 中。

- 原先的 11 个 B02 正例和 1 个独立反例逐项一致。每个候选的完整草稿解释、10 条规则的结论、复用资格、覆盖及冲突证据都参与比较，共 120 项规则判定。
- 受理缺口、冲突和历史替换共 6 个候选保持一致。另核对 9 项边界输入、5 份不完整证据和 B01 的 22 份编辑前后解释。

| 变异 | 检查所得证据 |
| --- | --- |
| E04 无效时仍构造一组虚构条件，或 E07 有效时返回空列表 | DD08.INV05 为假，报告 M06。即使 AR07 不读取报价条件，也能发现错误 |
| E04 两次列出 membership | DD03 返回值违反 `unique`，报告 M06，阻止错误字段进入 AR07 |
| E04 无条件调用 DD02 | DD02 调用超出 `requires` 允许的范围，报告 M06 |
| 将草稿必须有效加为 QuoteContext 不变量 | E04 的起点非法，报告 M03。无效草稿应当仍可提交 |
| 去掉保护，直接读取第一项 | 静态分析先指出证明缺口。E04 实际读到长度为 0 的列表，得到 M06 反例 |
| 把 INV05 改为恒真 | 静态分析报告 `unproven read`，E07 本身仍满足规则。无法批准整份规格 |
| 条件写成 `self.admissible = true`、交换等式方向、将 DD08 展开为单个记录表达式 | 三次改写各自保持 12 个单步和 26 份草稿解释一致，均能核对读取前提 |

[回归测试](../tests/test_record_invariants.py)还检查未知值、嵌套记录、循环依赖，以及无法用 INV05 证明的性质。例如故意返回另一份草稿，INV05 仍可能成立。比较 DD08 返回的原文和输入才能发现这种错误。

## v0.6 到 v0.7 的对照

[对照工具](../tools/compare_b02.py)独立编译 v0.6 与 [v0.7 评审切片](../examples/baggage-quote/specification.v0.7.yaml)，先核对两版 B01、B02 样本的身份和 C、I、C′、R，再在相同证据上求值。D02 与 D04 的政策保持不变。v0.6 的 12 条 B02 规则中只有 AR-V01、AR-V02 移出规则集。它们原先用来构造字段，随后用同一等式检查字段。新版将这两个字段纳入草稿比较。

| 证据 | 对照结果 |
| --- | --- |
| 11 个 B02 正例和 1 个独立反例 | 12 份完整的 `beforeCheck` 一致，包含原文、两个有效性值、整体有效性、业务条件和错误字段。12 × 10 项共同规则判定一致，含不适用。复用资格、单步结论、受理覆盖、一致性与冲突证据一致。 |
| 以下三组变异的 6 个候选 | 受理缺口 2 个、数量冲突及对照 3 个、历史替换 1 个，均与原预期相符。 |
| `migration.drafts` 的 9 项独立预期 | 每行按会员原文、重量原文、预期克数、无效字段排列。JSON `null` 表示无完整条件，领域取值为 `[]`。覆盖一克、三位小数、零、超精度、空白、全角数字、未知会员及双字段无效。 |
| `migration.partialDrafts` 的 5 份不完整证据 | 每行给出会员原文、重量原文及整体有效性预期。一个字段已知无效时，即使另一字段未知，仍能确定整体无效。其余三项保留未知及原因。只用于表达式求值，不作为完整样本传入。 |
| 11 个 B01 编辑正例 | 从编辑输入算出新草稿。编辑前后共 22 份解释与旧版领域求值一致。此项限于共享定义。 |

**敏感性检查。** 将 DD07 的 `> 0` 改为 `> 30`，E07 的 25.3 kg 变为无效，保持空错误列表时只违反 AR07。将判据改为 `>= 0` 并输入零，DD02 会遇到正整数克的契约错误。前者改变产品判定，后者暴露定义间的不一致。见[领域定义测试](../tests/test_domain_definitions.py)。

## v0.6 基线的逐项变异

以 [conformance.json](conformance.json) 的 `baggageQuote` 为准。对每个变异重新加载原始规格。临时追加独立反例，勿覆盖原样本或将变异相互叠加。`cases` 中未列出的规则均应不适用。`mutations` 中只断言列出的结果和完整违反清单。

| 变异操作 | 应当观察到什么 |
| --- | --- |
| `staticCases` 将指定规则的一个字段改成给定表达式 | 不提供样本也能报告 M03 或 M06。AR08 以文本作条件、AR09 比较文本与克数、死分支类型不相容、无效枚举、金额与重量混用都要检出。去掉 AR10 条件后失去 DD02 读取保证。 |
| 只知道相同条件的 Q1 存在，阶段未知 | `reusable` 未知。AR08 不读约束。草稿已知无效时，即使当前报价存在性未知也可确定不复用。此项使用部分观察求值，不能删掉完整样本中的字段。 |
| `replace-history` 在 E07 前后各复制一笔 Q1 记录，分别改为 Q0 和 Q2，当前 Q1 保持 | 数量相同，AR08 满足，AR-S01 违反。对照实验去掉这条历史保持义务，候选将通过剩余约束。 |
| `gap` 把 AR08 条件设为 `false` | E07 和新增 Q2 均满足剩余约束，均有 `admission=gap`。审查仍失败。 |
| `conflict` 把 AR09 条件改为 `beforeCheck.admissible` | E07 违反 AR09，新增 Q2 违反 AR08。两份报告均给出 AR08 要求 1 项、AR09 要求 2 项的冲突证明。E17 仍合规。 |
| `invariantCases` 对所列单个状态追加两项不变量，再交换顺序 | 假与未知并存时，起点报告前提不合法，终点在合法前提下报告违反，均保留未知项。只有真与未知时报告未判定。 |

## 本仓库如何复核

按[运行检查](../metamodel/README.md#运行检查)安装依赖，从仓库根目录执行。最后一条以外均应成功。最后一条应报告 `violated AR08 [D04,D05]` 并以 1 退出。

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tools/check_reference.py
.venv/bin/python tools/compare_b02.py
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.yaml --b02
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.v0.11.yaml --b01 --b02
.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.v0.11.yaml --proofs --example E07
.venv/bin/python tools/check_spec.py examples/baggage-quote/specification.v0.11.yaml --b02 \
  --candidate examples/baggage-quote/review/b02-duplicate.yaml
```

[一致性测试](../tests/test_semantics.py) 在内存中变异，另穷举长度 1 到 4 的全部 340 组规则判定。每个变异都有独立的预期结果。可用 `.venv/bin/python -m unittest -v tests.test_semantics` 单独运行。

### 能力范围

- [通用判定](../tools/semantics.py) 实现布尔组合、未知原因、受保护的规则求值、单步汇总和条件组覆盖。已知值用原值表示。
- [表达式语言 v0.6](../expression-language/README.md) 为 B02 创建带类型的语法树，v0.6 有 35 处，v0.7 有 39 处，v0.8 与 v0.9 各有 40 处，v0.10 与 v0.11 各有 36 处。旧写法和领域运算的适配范围见[案例说明](../expression-language/baggage-quote.md)。
- [领域定义求值器](../tools/domain_definitions.py)按依赖构造草稿解释。只有旧版适配器从规则等式取值。[B02 检查](../tools/baggage_b02.py) 负责审查受理选择。冲突证明限于不依赖结果的已命中规则，在约束的合取中直接要求不同的受理总数。无法证明冲突时不猜测其余候选。
- 11 份正例不能证明全域覆盖、历史可达性或上下文充分。规则合规不裁决 Q04 的复用政策，也不能证明 TC01 的期限责任。
