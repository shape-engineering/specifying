# 行为规格表达式语言规范 v0.6

Behavior Specification Expression Language · 候选稿 · `behavior-expressions/0.6`

表达式在给定的类型环境、读取前提和事实证据下描述一个值或一个谓词。本版沿用 FEEL 常见的条件、路径和量词写法，独立规定语法和抽象语法树（AST）。执行语义采用[行为规格语义规范 v0.7](../semantics/README.md)。版本号独立于[元模型 v0.7](../metamodel/README.md)。

[语法](grammar.ebnf) · [验证数据](conformance.json) · [用 B02 复核语言边界](baggage-quote.md)

## 1. 从一条规则开始

以 AR08 为例。下列两个字段分别容纳一个 Boolean 表达式。

```yaml
condition: hasMatchingPendingQuote
constraint: after.current = before.current and count(after.accepted) = count(before.accepted)
```

表达式层对路径、相等、计数和合取进行类型检查与求值。若 `hasMatchingPendingQuote` 未知，规则层按[单条判定表](../semantics/rule-evaluation.md#32-单条规则)报告未判定，不读取约束。每个行为选择哪些规则、如何聚合、审查哪个问题的覆盖，以及时间责任何时生效，都由外层决定。

| 层次 | 负责的内容 |
| --- | --- |
| 元模型 | 规定领域定义、行为签名、作用域、表达式所在字段和引用关系 |
| 领域模型 | 提供具体函数签名、本体、适用域、原语契约及决策来源 |
| 本语言 | 文本到 AST、名称绑定、调用签名、静态类型与读取前提的表示 |
| 语义规范 | 值域、相等性、未知传播、规则适用性与符合性 |
| 执行与分析工具 | 检查、求值、报告证据范围、投影视图和分析冲突 |

### 选型与兼容边界

[手册 §01.8](../docs/behavior-specification-modeling-handbook.v1.2.html#carriers) 和 [F05](../docs/behavior-specification-modeling-handbook.v1.2.html#framework) 要求用具体规则检验候选载体。B02 中的 AR08 和 AR-S01 可以保留常用写法。未知证据、可选项读取和单位需要在类型检查与求值中保留。把缺失的阶段证据直接编码成 `null` 可能错误地进入新建分支。

本版选择独立版本的语言和带类型的 AST。这样可以复用原有写法，代价是项目要维护解析、类型检查和跨实现验证。FEEL 可作为经验证的导出目标。转换器须说明支持范围，分别验证值、未知原因、读取条件和精度。未承诺完整 FEEL 兼容性，亦未引入 FEEL 运行时依赖。

采用本版的文档在 `specification` 下分别声明 `expressionLanguage: behavior-expressions/0.6` 和 `semanticsVersion: "0.7"`。版本不支持时报告能力缺口。已发布的行李报价 v0.6 保留原声明，其局部迁移见[案例说明](baggage-quote.md)。

## 2. 词法、语法与结合性

[grammar.ebnf](grammar.ebnf) 定义完整输入。必须消费全部文本。字符串采用 JSON 双引号与转义，保留内部空白。名称区分大小写，首字符为 ASCII 字母或下划线，其后还可使用数字。保留字为 `true false null if then else every some filter in satisfies and or`。`null` 被保留且无对应字面量。无值由领域模型的基数表达。未知来自证据或求值过程。

| 优先级，从高到低 | 操作 | 结合规则 |
| --- | --- | --- |
| 6 | 路径、固定下标、调用、字面量、括号 | 点路径从根名逐段解析。`not(p)` 是调用 |
| 5 | `*` | 左结合 |
| 4 | `+`、`-` | 左结合 |
| 3 | `= != < <= > >=` | 同层仅一次，禁止 `a < b < c` |
| 2 | `and` | 左结合 |
| 1 | `or` | 左结合 |

`if` 的最后一支及 `satisfies` 的谓词延伸至当前分隔符或输入末尾。`else` 与最近未配对的 `if` 配对。要把条件式或量词的**整体结果**作为左操作数，须用括号界定。例如 `(every x in xs satisfies x.ok) and ready` 在空集上仍要求 `ready`，去掉括号后 `ready` 进入量词内部。

整数字面量为非负十进制，固定下标从 1 开始。小数文本由有签名的转换函数精确解释。v0.6 不含隐式真假转换、任意下标、动态字段名、除法、赋值、递归、外部 I/O、规则调度和时间运算。记录字段名必须唯一，不支持嵌套列表。对不支持的写法必须定位到原表达式。

## 3. AST 及其静态语义

每个节点必须包含种类、按顺序排列的参数和原文位置。完成静态检查后，节点还须具有结果类型和所用的读取保证。参考实现的 JSON 表示如下。

| 字段 | 含义 |
| --- | --- |
| `op` | 节点种类或运算符 |
| `args` | 字面值、名称或子节点。记录按字段名和子节点交替排列 |
| `span` | 原表达式中从零起算的 Unicode 码点半开区间 `[start,end)`。兼容转换生成的节点沿用原构造的位置 |
| `type` | `name`、`minimum`、`maximum`、`unique`、`unordered`。标量的上下界均为空，集合的空上界表示无上限。单位、精度、枚举及记录结构按类型名回查领域声明 |
| `requires` | 本节点借助已推导的单项保证读取的集合路径。完整依据与未证明项见 `readProofs` |

节点没有运行时证据或规则结论。符号引用、来源范围和类型足以让视图追溯到原规格。规范化输出可以补充括号、空白或显式调用。往返核对须比较节点结构、类型和读取义务，位置与格式允许变化。

### 3.1 从节点到类型

以下规则落实[语义 §2.2](../semantics/expressions.md#22-最小类型推导规则)。Γ 保存可见名称及类型，Φ 保存已证明前提。检查器先对所有子树执行静态检查，执行时再按选中分支读取。

| `op` 与参数 | 类型检查和结果 |
| --- | --- |
| `bool(v)`、`int(v)`、`text(v)` | Boolean、无量纲整数或文本。枚举上下文中的字面量须属于该枚举 |
| `path(name)` | 在 Γ 解析根名，逐段检查记录和基数。索引取得元素类型。可选项和无序集合的读取须有相应证明 |
| `list(e…)` | 元素同型，推导精确基数。空列表由上下文确定元素类型。`count([])` 只需已知基数 |
| `record(k,e,…)` | 必须存在预期记录类型，字段集合完全匹配，逐字段检查。字段间没有隐式顺序依赖 |
| `call(f,e…)` | 唯一签名、实参数量及类型相容、前提成立，结果取声明类型 |
| `if(c,t,f)` | c 为 Boolean。在真、假前提下分别检查分支，得到共同类型和覆盖两支的基数 |
| `every`、`some`、`filter` 的参数 `(x,xs,p)` | xs 为集合，x 是仅在 p 内可见的元素，p 为 Boolean。前两者返回 Boolean。过滤保留满足谓词的元素和原顺序语义，基数下界为 0 |
| 二元运算符 `op(a,b)` | 布尔运算要求 Boolean。相等按领域判据，有序比较和算术须有相容的单位。比较返回 Boolean，算术返回推导的数值类型 |

`Count` 表示无量纲整数运算的载体。`count` 和整数字面量保证非负，减法结果可为负。`Decimal` 用于精确数值转换。乘法限无量纲数值，单位换算必须有显式的领域依据。禁止把两个整数表示的不同量直接比较。

### 3.2 名称与读取前提

- `kind: state` 的条件和约束只见受检记录的字段、局部量词变量及领域纯定义。`current` 直接指向本端字段。禁止使用步骤名称、行为绑定及其他规则的结论。根据 `contextType` 分别在前后状态执行。规则的 `kind` 和 `contextType` 属于元模型，不新增表达式语法。
- `kind: behavior` 的作用域由引用行为决定。行为可见 `before`、`input`、`after` 和已独立确定的绑定。定义只见自己的参数和声明依赖。不变量只见受检记录的字段和可见定义。共享规则要在各引用行为中分别检查。
- 名称须唯一解析。量词或过滤变量不得遮蔽已有可见名。字段只能通过所属记录读取。声明间按有限无环依赖确定结果，禁止隐式递归及依赖待证明结果来免除义务。
- `count(xs) = 1` 在真分支可证明 `xs[1]` 有定义。规则条件的保证可用于规则约束。合取为真时各分量均成立。普通 `and` 的右操作数不能仅依靠左操作数的求值顺序读取可选项。
- `flag = (count(xs) = 1)` 这类记录不变量提供有条件的保证。将 `flag` 和 `xs` 同时限定到同一个已检查的绑定。旧切片 v0.9 的 `beforeCheck.admissible` 因 INV05 可以在真分支保护 `beforeCheck.conditions[1]`，不能保护另一份草稿的条件。检查器直接检查不变量本体，不得先假设自身或同级不变量为真。若本体或其依赖有未证明的读取，不得发布这条保证。
- `p = true` 和 `true = p` 与 Boolean 路径 `p` 提供相同的真分支保证。等号两侧可互换。支持这几种推导不代表已经判定一般表达式等价。`--ast` 的 `recordGuards` 只汇总实际选中的不变量依据。实际构造是否满足该关系需在值产生时验证。

### 3.3 标准函数与领域函数

| 标准签名 | 结果 |
| --- | --- |
| `not(Boolean) → Boolean` | 逻辑否定 |
| `count(T[m..n]) → Count` | 集合或序列的已知数量 |
| `contains(T[m..n], T) → Boolean` | 按元素相等性进行存在判断 |

语言 v0.6 保留 `call(f, args…)` 和 `path(name)` 的语法。函数环境由[元模型规定的领域定义](../metamodel/README.md#共享领域定义)提供。调用只需函数名和实参。定义 ID、来源类别、实现选择和决策追溯都留在模型中。以下三处分别读取参数字段、局部记录和步骤事实。

```text
isMembershipValid(draft.membership)
isDraftAdmissible(editedDraft)
equivalentConditions(interpretConditions(before.draft), before.current[1].submission.conditions)
```

- 函数名必须是合法标识符，不得重载或遮蔽标准函数。按声明的参数顺序核对数量与类型。标准函数之外的每个调用都须解析到可见定义。行为、规则与决策 ID 不可调用。
- 每个 `fields` 条目是一处独立的表达式。只有构造器的字段表达式可通过 `self.字段名` 读取同级字段。禁止读取尚在构造的整条 `self`。普通记录字面量不引入 `self`。形参和行为绑定不可占用 `self`、`before`、`input` 或 `after`。
- 定义的 `requires` 是独立的 Boolean 表达式。AST 节点上的 `requires` 列出下标读取需要的路径。每个定型的 `record` 节点都引入验证义务。检查器在所有分支提取调用和字段依赖，把实参类型、返回类型和内联记录的验证纳入[循环检查](../metamodel/integrity-rules.md)。即便函数只返回标量，也必须在进入 `requires` 之前检查记录实参。
- `=` 始终表示相等。语言不从规则中提取赋值，也不解释以字符串指定的宿主代码。领域原语由工具绑定，调用的确定性、结果值域和未知处理按[语义 §2.1](../semantics/expressions.md)执行。

## 4. 未知、失败与反馈

求值按[语义 §2.3–2.4](../semantics/expressions.md#23-求值结果与诊断)。表达式定义须将部分已知的实参传给本体求值，使会员无效且重量未知的草稿能通过 `false and U` 判定为无效。原语需要已知的实参。未知选择条件不读取任一分支。空集合上的 `every` 为真、`some` 为假。集合本身未知时不得视为空。过滤中有元素是否保留未定时，整个过滤结果未知。禁止拿两个未知当作相等。

非法语法、名称、类型和函数签名报告完整性问题 M03。实际越界、循环依赖、错误的派生记录和已证实的非法转换报告 M06。缺少读取证明时给出 `unproven read` 及待证明的路径条件。缺少实现能力须报告受影响的位置和原因，不得声称完整检查通过。不同原因的未知和确定的规格错误均不得转成产品违规。是否有其他独立证据证明违规由规则层判定。

### 4.1 读取证明的输出

`--proofs` 导出所选行为的 `readProofs`。每项对应路径中的一次下标操作。检查器在类型推导时记录选用的依据，保留原文位置。多个充分依据并存时，优先用声明下界或直接的 `count`，随后选择依赖较少的推导。证明附在检查结果中，不影响表达式的语法和规范化文本。

| 字段 | 可核对的内容 |
| --- | --- |
| `site`、`span`、`read` | 表达式位置、原文中从零起算的左闭右开字符区间、完整读取路径 |
| `collection`、`index`、`required` | 具体集合、从 1 开始的下标、需要成立的基数条件 |
| `status` | `proven` 有独立依据，`conditionally-proven` 还须核对实例，`unproven` 有未完成的证明 |
| `evidence` | 选中的声明基数、分支、规则条件、调用前提、绑定或不变量及其来源 |
| `runtimeObligations` | 仍须验证的绑定和不变量 ID。显式计数足够时为空 |

`--example E07` 另外给出 `executedReads`。每次执行记录实际数量 `observedCount` 和所用验证 `checks`，包括本步实例、验证位置和结果。`outcome` 区分已验证 `verified`、仅本次观察成功 `observed`、证据不足 `undecided` 和实际反例 `refuted`。未选中的读取只出现在静态清单。`--ast SITE` 限定两份清单的表达式范围，`gaps` 与样本判定仍覆盖整个所选行为。记录实例编号只在当前执行中有意义。

### 4.2 部分定义的调用证明

v0.6 沿用既有语法和调用证据。验证前提只展开布尔别名，记录参数保留名称和投影路径。检查器按实参代入 `requires` 中的形参路径。参考实现支持直接路径、布尔绑定展开、相同表达式和真合取中的分量匹配。只在本条约束中使用规则条件，只在选中的真分支中使用选择条件。遇到无法安全代入的量词、复杂投影或需要更强等价推导的表达式，给出 `unproven call`，不从样本成功推断全域成立。

`callProofs` 按调用位置给出 `site`、`span`、`call`、定义 ID、所需前提 `required`、依据 `evidence` 和静态状态。`executedCalls` 只记录实际执行的带前提调用，`outcome` 表示本次前提为真、为假或未决。没有静态证明时，动态验证成功不能消除 `gaps`。`stateResults` 分别列出起点和终点的状态判定，`behaviorResults` 列出行为规则判定。旧切片保留原来的读取证据。

### 4.3 供评审使用的条件展开

在当前行为的已定型 AST 上，按依赖顺序展开对局部绑定的完整名称引用。只替换对应的路径节点，保留量词变量、字符串、字段名、分支、操作数顺序和函数调用。带字段或下标的局部路径保留具名根，在 `bindings` 中给出其定义。状态规则使用自己的字段环境。`expandedCondition` 仅用于阅读，证明和执行都指向原始位置。

`--review`、`--rule AR08`、`--binding hasMatchingPendingQuote` 分别查看整个行为、单条规则及单个绑定的影响。可叠加 `--example E07` 核对动态证据。直接调用与决策追踪见[完整性规则](../metamodel/integrity-rules.md)。

## 5. 复核

先按[运行检查](../metamodel/README.md#运行检查)安装依赖，再从仓库根目录运行。

```sh
.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.yaml
.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.v0.11.yaml
.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.v0.11.yaml --ast bindings.hasMatchingPendingQuote --example E07
.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.v0.11.yaml --proofs --example E17
.venv/bin/python -m unittest tests.test_expressions tests.test_domain_definitions tests.test_record_invariants tests.test_read_proofs tests.test_rule_scopes tests.test_semantics tests.test_b02
```

第一条核对 B02 的类型标注和规范化文本往返，并单列 B01、B03 的语法边界。第二条检查 v0.11 的 B01、B02。第三条查看 E07 的复用资格、读取依据和 DD02 调用证明。第四条核对 E17 在 AR10 中调用 DD02。未选择样本时可用 `--behavior B01` 切换作用域。测试另外比较完整 AST 和逐规则判定。参考实现支持行李报价案例的有限证明与函数环境。通过这些验证点不保证任意领域的表达式都可执行。
