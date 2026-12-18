# Specifying × Tecith 试用 v0.1

**试一个问题。** Studio UI 里，画布刚显示了 `Final`。用户又把选中节点的 YAML 改成 `id: [`。校验失败时，编辑器应怎样处理草稿、画布和错误提示？

## 跑一次正反例

在解压后的目录或 Specifying 仓库根目录运行。需要 Python 3.10+，只安装 PyYAML 和 jsonschema 及其依赖。已有环境可跳过前两行。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/check_spec.py examples/tecith/node-yaml.yaml --run
.venv/bin/python tools/check_spec.py examples/tecith/node-yaml.yaml --run --candidate examples/tecith/cleared-preview.yaml
```

第一条检查应看到 `Invalid` 和 `Corrected` 都是 `satisfied`，退出码 0。第二条临时加入清空画布的结果，应当退出 1，只报告 `violated KeepPreview [D01]`。两次使用相同的前提和输入。规则定位到画布被清空，草稿和错误提示仍然正确。

```sh
.venv/bin/python tools/check_expressions.py examples/tecith/node-yaml.yaml --binding invalid
```

在 JSON 的 `review` 下看 `rules.KeepPreview.expandedCondition` 与 `bindings.invalid.affectedRules`。改动 `invalid` 会影响三条规则。也可以用 `--rule ApplyPreview --example Corrected` 核对实际读取及其依据。

## 拿 Tecith 的行为来试

1. 复制 `examples/tecith/node-yaml.yaml`。选一次真实改动或已有争议，写下一项候选决策和外部可见的结果。保留版本声明。把一个行为拆成前提、输入、候选终点，给每个字段明确类型。
2. 先写能区分两种解释的结果。例如在校验失败时自动恢复上一次有效 YAML，保留画布和错误提示。复制 `cleared-preview.yaml`，换一个 ID，将终点的 `previewText` 还原成 `Final`，只把终点的 `draft` 改为 `'value: Final'`。当前应只违反 `KeepDraft`。若团队希望自动恢复，请先复核 D01。
3. 用 `--run` 查正例，用 `--candidate 文件路径` 单独查反例。规则没有命中、缺少样本、证据不足或明确违反都会使检查失败。省略 `--run` 只检查结构。请保留能重现分歧的最小 YAML。

**可直接交给 Agent 的任务**

> 阅读 Tecith 的一条产品说明和对应测试。只提取一个可观察的单步行为，仿照 node-yaml.yaml 写候选规格。给出依据和仍待确认的决定。构造前提与输入相同的正反例，运行检查，报告违反的规则、展开后的条件及来源。保留现有实现，记录第一处需要人裁决的分歧。

## 依据与范围

- Tecith `studio/ui/GUIDE.md` 的「编辑」说明校验失败应保留原文和画布并显示错误。`studio/ui/tests/behavior.rs` 的 `automatic_node_yaml_keeps_last_valid_preview_and_groups_undo` 检查无效输入后仍保留最近一次有效节点快照和撤销分组。快照断言没有覆盖实际像素、编辑框原文或错误提示。修正时清除提示是试用稿的候选决定。
- 用一个文本节点的画布文字代表预览，草稿用片段表示。每个样本从校验结果到达时开始，假定目标节点和草稿版本仍匹配。`parsedText: []` 表示校验失败，`['']` 表示成功解析出空文本。检查器不解析节点文档，也不运行编辑器。两个样本独立，未建模防抖、过期回调、撤销或完整渲染。
- 本轮只试有类型的单步规则和完整样本。独立响应写 `'[]'`，使用有序集合。若声明无序集合，检查器会提示 `require ordered collections` 并停止，避免误用列表顺序判定相等。跨步时限、项目原生函数、全域覆盖及冲突证明留待反馈后再定。通过只说明当前样本符合当前规则。

## 反馈

第一次试用请带回一组能复现问题的材料。优先记录影响讨论或判断的那一处。

```text
行为与依据（文件或测试名）
我们希望区分的两个结果
最小 YAML 和运行命令
期望命中的规则 / 实际输出
最费力或最容易误解的一步
这次试用是否改变了需求、测试或实现决定
```
