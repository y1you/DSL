# Agent 功能说明

DSL 编辑器内置 Agent 面板，用于解释当前 DSL 或生成经过本地编译器验证的修改。Agent 使用用户配置的 OpenAI 兼容接口；它不会直接操作 Designer API，也不会绕过 DSL 编译和类型检查。编辑模式下，已配置工具调用能力的兼容接口会获得同一进程内的 DSL MCP 工具，用于读取规范、读取目标函数图、提交编译并读取诊断。

## 配置与打开

1. 在函数图中打开 DSL 编辑器，然后展开右侧 Agent 面板。
2. 打开 Agent 设置，填写兼容 API 的 Base URL、模型和 API Key，并测试连接。
3. 选择推理强度以及“编辑”或“解释”模式。
4. 输入请求后点击发送，或使用 `Ctrl+Shift+Enter`。

API Key 使用 Windows DPAPI 加密后保存在当前用户设置中。使用 Agent 时需自行配置兼容的模型 API。

## 两种模式

Agent 面板上方始终显示“当前操作”及目标标签。失效目标显示错误状态，禁止发送和编译；
草稿保留，可从编辑区手动复制到文本文件。请在关闭窗口或工程前保存需要的源码。
Agent、手动编译和外部 MCP 使用同一个任务管理器；同图任务冲突会明确拒绝。

多标签时，请先选中要修改的 DSL 标签再发送请求。内置 Agent 固定操作发送时的标签，
执行请求或等待工具编译时禁止切换 DSL 标签；停止后才能切换（停止不会撤销已完成的编译）。
Designer 主界面切换到其他图不会改变任务目标。候选代码、差异、应用状态和输入草稿按标签隔离。
请求期间手动修改源码后，旧结果不会直接覆盖新内容，需要重新发送请求。
外部 MCP 按明确的 `graph_id` 操作；其 `active_graph_id` 是 Designer 当前图，
`editor_active_graph_id` 才是 DSL 当前标签，两者可以不同。

- **编辑**：当模型支持工具调用时，Agent 先读取 DSL 规范和目标图上下文，提交完整源码到 `dsl_submit_and_compile`，再读取任务诊断。Designer 主线程完成 Graph IR lowering 和源码保存。模型不支持工具调用时，插件仍会提取唯一的 `dsl` 代码块，用本地 Rust 编译器检查语法、类型和 Graph IR；验证通过后可以自动应用，也可以先查看差异再手动应用。
- **解释**：Agent只回答问题，不返回代码块，也不修改当前源码。

发送请求前，插件会刷新当前源码的编译诊断。远端模型收到的上下文包括当前 DSL 源码、相关诊断、允许的输出类型、`$pos` 和采样节点可用性、已有纹理槽说明以及有限的最近会话记录。请只配置你信任的兼容 API 服务。

## Agent 使用的 DSL 能力

Agent 的类型和函数签名来自当前安装的 Rust 编译器元数据，因此新增公开内建函数后会自动进入 Agent 的可用函数清单。Agent 只能调用清单中的函数，并必须匹配签名；不能输出 HLSL、Designer API 或未注册的函数。

MCP 的 `dsl_get_contract` 和 `dsl_status` 返回当前编译器的 `compiler_limits`。DSL 语法、宿主输入能力和编译资源上限以运行中的规范与诊断为准。


编辑模式的内置工具与外部 MCP 都可读取和创建当前目标函数图所属 Substance Graph 的 Graph Parameters。先读取参数并核对目标，再创建 Identifier、类型、默认值和可选 Min、Max、Clamp、Step、Visible If、Label、Group；成功结果为实际读回值。工具绑定本次任务的图 ID，不能改用其他标签；解释模式或无工具接口不会创建参数，模型不能把 DSL 代码中的局部常量说成已经创建了 Graph Parameters。参数与源码各自做版本检查，参数创建后用匹配类型的 `get_*` 在 DSL 读取并单独编译。字段、失败回滚及实机验收边界见 [MCP 创建参数](MCP.md#创建-graph-parameters)。

对于具有额外求值规则的函数，Agent 还遵循以下约束：

- `set(value, "name")` 写入并返回命名上下文值；名称必须是非空字符串字面量。
- `isdefined("name")` 检查命名值是否存在；名称必须是非空字符串字面量。
- `sequence(first, last)` 保证先计算 `first`，随后计算并返回 `last`。
- `while(init, exit_condition, loop_body, max_iterations)` 要求退出条件为 `bool`，`init` 与 `loop_body` 类型一致，最大迭代次数为整数字面量；`-1` 表示禁用迭代上限。

DSL 不支持通用赋值语句和语句级循环。Agent 应使用上述内建函数表达命名状态和循环。

## 纹理采样约定

Agent 应先读取当前图的 `expected_inputs`：Pixel processor 与 FX-Map 内部节点函数（包括 Quadrant、Iterate、Switch）可用
`$pos` 和采样；Value processor 仅可采样；FX-Map 外部参数函数与独立 Function Graph
均不可用。采样可用不代表已连接任何图像输入，仍须核对槽位。

内置 Agent 不具备读取图像的工具，只能报告编译结果与诊断，不能声称已看到或验证纹理外观。外部 MCP Agent 不应在每次编译后例行读图：使用 `sample_gray` 或 `sample_color` 的源码，若所需宿主图像输入未通过独立证据确认连接，预览可能产生误导，应报告“外观未验证”。当前 MCP 图上下文不核实各采样输入的实际连线。不依赖采样输入的 Pixel Processor 图案，可以按需读取预览并迭代；只要连接状态未知，就不能把采样结果当作可靠的视觉证据。

只要生成的源码使用 `sample_gray` 或 `sample_color`，第一行就必须列出**所有**采样槽，并在任何 DSL 代码之前逐槽说明需要连接的图像、采样用途与范围、色彩空间或其他必要假设。例如：

```dsl
// Agent texture slots: 0=base color, 1=normal
// Input 0: connect=base color texture; purpose=sample_color provides albedo; notes=UV uses $pos.
// Input 1: connect=encoded normal texture; purpose=sample_color provides normal XYZ; notes=channels are in [0,1].
```

`connect`、`purpose`、`notes` 不得留空或写占位符。后续修改必须保留并更新所有仍被采样的槽位说明。注释是给用户连接素材的要求及 Agent 的假设，不代表插件已经探测到纹理连线。内置 Agent 候选代码和 MCP 校验／提交会检查这些注释的结构；无法自动判定说明内容是否符合实际素材。

新增或修改可调参数时，在声明附近使用 `// Parameter 名称: 用途；建议范围或单位；调节效果` 说明。例如 `// Parameter strength: controls mask intensity; use 0.0-1.0; larger values brighten the result.` 普通中间计算量无需此注释。此项属于生成规范，当前不对参数含义做自动判定。

## 验证与修复

Agent 返回的编辑结果必须满足以下条件才会进入待应用状态：

- 只有一个完整的 `dsl` 代码块；
- 源码与请求前的内容不同；
- 所有采样槽具有首行映射及逐槽输入说明；
- 本地编译器验证通过。

候选源码或 MCP 编译失败时，插件会把结构化编译诊断交给 Agent 自动修复，最多在初稿之后再提交 3 次。达到上限仍失败时保持原源码不变，并显示诊断和可复制的修复提示。自动应用关闭时，非工具调用候选源码只保存在结果卡片中，直到用户点击应用。

## 常见问题

- **无法发送**：检查 Base URL、模型、API Key、调用额度和连接测试结果。
- **返回内容没有应用**：确认处于编辑模式，返回中只有一个完整 `dsl` 代码块，并查看候选验证诊断。
- **采样说明被拒绝**：在首行补齐所有 `N=role` 映射，并在代码前为每个槽位补齐 `// Input N: connect=...; purpose=...; notes=...`。
- **Agent 使用了不存在的函数**：以插件帮助中的“支持的函数”和当前编译器诊断为准；确认安装包中的原生编译器与 Python 插件来自同一次构建。
