# 行李报价 · 参考案例

产品对每次有效受理按该次提交的条件给出单件行李的承运结论，允许承运时同时给出费用。案例覆盖填写、提交、异步结果和重复操作。重量以克表示，费用以人民币分表示。所有额度及费率均为教学假设。

[specification.yaml](specification.yaml) · v0.6　|　[workspace.html](workspace.html) · v0.8　|　[行为规格建模手册 v1.2](../../docs/behavior-specification-modeling-handbook.v1.2.html)

[v0.11 评审切片](specification.v0.11.yaml) 使用草稿级 DD01。运行 `.venv/bin/python tools/check_expressions.py examples/baggage-quote/specification.v0.11.yaml --rule AR08` 查看展开条件和来源。完整的[逐版复核](../../semantics/b02-review.md)包含局部绑定暗中限制会员或阶段的反例。

[v0.10 评审切片](specification.v0.10.yaml) 将 QuoteContext 的合法性单列为状态规则。B01、B02 直接使用有效性判断和条件转换。[v0.9](specification.v0.9.yaml)、[v0.8](specification.v0.8.yaml)、[v0.7](specification.v0.7.yaml) 保留为独立对照。[迁移复核](../../semantics/b02-review.md)记录同一个后置状态在不同前提下的判定、状态反例和调用证据。切片版本独立于工作台版本。下文的离线阅读、三张地图和数据同步仍针对完整的 v0.6。

## 如何打开

- **带着手册阅读**　下载手册 HTML 后在浏览器中打开。从第 08 章的规则、样本或路径直接进入工作台，点击返回按钮可定位到手册里的对应内容。
- **独立审查**　下载 [workspace.html](https://raw.githubusercontent.com/shape-engineering/specifying/main/examples/baggage-quote/workspace.html)，用浏览器打开即可。若需从独立工作台跳回手册，请保留仓库中的相对目录结构。
- **核对数据**　以 [specification.yaml](specification.yaml) 为案例数据源。两份 HTML 只读取各自内嵌的快照。编辑 YAML 后需要同步更新两份 HTML。

## 三张地图怎样配合

| 视图 | 关注点 | 试一试 |
| --- | --- | --- |
| Frame Map | 一条具体路径中的画面和交互顺序 | 在 SC08 与 SC09 比较重复提交和完成事件的先后顺序 |
| Scene Map | 哪些场景之间存在流转，何时会回到相同场景 | 查看 T15，再检查同一场景下的前后事实 |
| Behavior Map | 每个行为只定义一次，关联适用规则与具体样本 | 选 B02，切换 E07、E17，核对 AR08 和 AR09 |

10 条路径共有 36 次交互、46 帧，引用了 24 份不同样本。其余 10 份样本可以从行为和转场查看。同一份样本可以在多条路径中出现。

## 如何判读规格

1. **追溯依据**　从 I01 查看 D01 至 D06。每条规则用 `decisionRefs` 指明来源，质量属性记录在相关决策中。BR、AR 前缀沿用旧编号，不能凭前缀判断一条规则是否可选。
2. **审查单步**　从 B01 编辑、B02 提交或 B03 结果交接的签名开始。用 `ruleRefs` 找到规则，所有条件成立的约束必须同时满足。样本的 `focusRules` 只标出阅读重点。独立响应为空时也要核对后续 Context。
3. **核对证据**　每个 Example 显式给出 `before`、`input`、`expectedNextContext` 和 `expectedResponse`。路径中前一步的预期后续状态必须等于下一步的前提。画面相同也要核对报价身份和可观察的后续影响。
4. **识别待决项**　A04 允许复用，当前草案 AR08 要求在满足条件时复用。工作台按 AR08 演示。是否采纳这一要求由 D04、Q04 记录，Q05 和 Q06 分别涉及并发顺序和复用时的原截止时间。

## 三组评审练习

| 入口 | 要检查的证据 |
| --- | --- |
| AC01 边界检查 | 按会员和重量查看普通会员 23 kg、32 kg 及金卡会员 32 kg 三处边界，各检查前 1 g、恰好到达、后 1 g。34 份样本命中 3/9 个目标。只看路径内的 24 份样本时命中 1/9。X-B01 至 X-B06 为补充练习，未计入样本集。 |
| AC02 判别例 | E08 的 25.3 kg 按每开始一公斤计费，费用为 300 元。把费用换成 230 元得到负例 X-N01。对 26 kg 的 E24，两种算法都给出 300 元。 |
| TC01 时间责任 | 有独立交接证据时，B03 约束结果到达后如何处理。TC01 从产品边界检查受理后是否按时交付。七段观察记录使用明确的演练假设，实际 T、是否包含截止点、失败与超时政策仍待决。 |

AC01 的分母只包含这九个目标。该结果不能推导出总体需求覆盖率。表达式使用候选 FEEL 写法，工作台仅计算本案例支持的条件，未实现通用规则求值器。

## 提交前复核

在仓库根目录，使用装有 PyYAML 的 Python 3 运行以下命令。

```sh
python -m pip install PyYAML
python tools/check_reference.py
```

脚本比较内嵌 YAML、模型、完整工作台以及手册中展示的规则、样本和练习。它还检查关键引用、路径衔接、汇总数字，并从样本重新计算 AC01 的证据。检查通过后，仍需人工确认政策选择和规则本身是否充分。
