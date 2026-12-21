# DSL MCP 服务与外部 Agent

DSL 插件启动后会建立一个仅供本机访问的标准 MCP HTTP 端点。外部 MCP 客户端直接连接
`http://127.0.0.1:18766/mcp`，也可以通过 `tools/dsl_mcp` 使用 stdio 或转发服务。服务用于让 Agent 读取 DSL 规则和当前函数图，
提交完整 DSL 源码、获取编译诊断并按诊断修复。它不提供任意 Designer API，也不接受远程网络连接。
插件“更多 → MCP 配置”可以直接复制标准连接配置和英文 Agent 连接提示词。提示词只包含
MCP 地址、Bearer 认证和建立会话、读取工具清单的步骤，不预设任务、图 ID 或 DSL 代码。

## 启动与连接

1. 打开 Designer，加载 DSL 插件。插件控制台会显示类似下面的地址与一次性访问令牌：

   ```text
   [DSL MCP] standard MCP listening on http://127.0.0.1:18766/mcp
   [DSL MCP] token: <token>
   ```

2. 直接使用 HTTP MCP 配置（推荐）：

   ```json
   {
     "transport": "streamable-http",
     "url": "http://127.0.0.1:18766/mcp",
     "headers": { "Authorization": "Bearer Designer 控制台输出的令牌" }
   }
   ```

3. 如 MCP 客户端只支持 stdio，再安装可选的外部适配服务；直接 HTTP MCP 不需要 Python 环境或额外服务：

   ```powershell
   python -m venv tools\dsl_mcp\.venv
   .\tools\dsl_mcp\.venv\Scripts\python.exe -m pip install -e tools\dsl_mcp
   ```

4. 在 MCP 客户端配置中设置启动命令和环境变量。将示例中的 `C:\src\DSL` 替换为仓库的实际路径，JSON 中的反斜线需要写两次。不要把令牌提交到源代码或发送给不受信任的进程。

   ```json
   {
     "command": "C:\\src\\DSL\\tools\\dsl_mcp\\.venv\\Scripts\\python.exe",
     "args": ["-m", "designer_dsl_mcp.server"],
     "env": {
       "DSL_MCP_URL": "http://127.0.0.1:18766",
       "DSL_MCP_TOKEN": "Designer 控制台输出的令牌"
     }
   }
   ```

默认标准 MCP 服务端口为 `18766`，端点为 `/mcp`。同一进程保留根路径的旧桥接口，仅供
`tools/dsl_mcp` stdio 适配器兼容使用。可在启动 Designer 前设置 `DSL_MCP_PORT`、`DSL_MCP_HOST` 和
`DSL_MCP_TOKEN` 覆盖；`DSL_MCP_HOST` 只能为 `127.0.0.1`、`localhost` 或 `::1`。
设置 `DSL_MCP_ENABLED=0` 可禁用桥接。

## MCP 工具

| 工具 | 用途 |
| --- | --- |
| `dsl_status` | 读取连接、编译器资源上限、当前图和任务状态。 |
| `dsl_get_contract` | 读取 DSL 规则、语法、支持函数和示例；`section` 可为 `all`、`rules`、`syntax`、`functions`、`examples`，每种返回均附 `compiler_limits`。 |
| `dsl_list_graphs` | 列出已识别的函数图和其工程宿主路径。 |
| `dsl_get_graph_context` | 读取指定图的源码、版本号、宿主路径、预期输入能力和最近任务。 |
| `dsl_get_graph_parameters` | 读取指定函数图所属 Substance Graph 的 Graph Parameters、目标图与 `parameters_revision`。 |
| `dsl_create_graph_parameter` | 在该父级 Substance Graph 创建参数，设置 Identifier、类型、默认值及 Min、Max、Clamp、Step、Visible If、Label、Group。 |
| `dsl_get_graph_preview` | 按 `graph_id` 在临时工程副本中计算 Pixel Processor 的纹理，并返回 PNG 图像；不需要手动打开 2D View。 |
| `dsl_validate_source` | 使用当前 Designer 进程的 Rust 编译器校验完整源码，不修改函数图。 |
| `dsl_submit_and_compile` | 对指定版本的函数图提交完整源码并异步编译。 |
| `dsl_get_job` | 查询编译或 lowering 的最终状态及结构化诊断。 |
| `dsl_cancel_job` | 取消尚未写入 Designer 图的任务。 |

## Agent 工作顺序

1. 调用 `dsl_get_contract`，以服务返回的规则、函数列表、示例和 `compiler_limits` 为准。
2. 调用 `dsl_list_graphs`，选择目标 `graph_id`；调用 `dsl_get_graph_context` 获取该图源码和 `revision`。
3. 生成一份完整 DSL 源码，先调用 `dsl_validate_source`，成功后调用 `dsl_submit_and_compile(graph_id, source, expected_revision, request_id)`。
4. 轮询 `dsl_get_job(job_id)` 到 `succeeded`、`failed`、`conflict` 或 `cancelled`。
5. 仅在需要视觉反馈时考虑读图。若源码不依赖采样输入，可按需调用 Pixel Processor 的 `dsl_get_graph_preview(graph_id)` 迭代画面；若使用 `sample_gray`／`sample_color`，须先通过独立证据确认对应宿主图像输入已连接且正确。当前 MCP 不提供逐个采样输入的连线核实；连接未知或缺失时跳过视觉判断，说明“编译成功，外观未验证”。
6. `failed` 时根据 `diagnostics` 修复源码，使用新的 `request_id` 重复第 3 步；初稿之后最多自动修复 3 次。
7. `conflict` 或 `revision_conflict` 时重新读取图上下文。不能使用旧版本号覆盖用户的新内容。

`request_id` 是幂等键：对相同的图、源码和版本重复调用会返回同一任务；如果复用它提交不同内容，服务会拒绝请求。

`dsl_status` 和 `dsl_get_contract` 的每个 section 都返回 `compiler_limits`，其中包含 `max_graph_nodes`、`max_graph_depth` 和 `max_matrix_macros`。当前编译器资源上限为 4096 节点、256 图深度、64 矩阵宏。以当前工具返回的资源上限、宿主能力和实际编译诊断为准。

Agent/MCP 生成的源码只要调用 `sample_gray` 或 `sample_color`，首行必须列出每个采样端口的角色，随后在代码前逐槽说明需要连接什么图像、采样用途及必要假设：

```dsl
// Agent texture slots: 0=base color
// Input 0: connect=color texture; purpose=sample_color supplies the output color; notes=UV comes from $pos.
// Parameter strength: scales the output; use 0.0-1.0; larger values brighten the result.
```

可调参数的用途、范围或单位、调节效果写在声明附近。MCP 的 `dsl_validate_source` 和 Agent/MCP 提交会检查采样注释是否完整；`source_documentation_missing` 表示需要补齐。插件只能检查注释结构，不能凭注释认定宿主图像已连接，也不能自动判断参数说明是否准确。

## 创建 Graph Parameters

此能力已在源码实现，尚未打包发布。先在目标函数图打开 DSL，使用该图完整 `graph_id` 调用 `dsl_get_graph_parameters`，核对返回的 `target.identifier` 和 `target.url`。参数创建在这个函数图所属的 **Substance Graph** 中，不创建局部 DSL 常量，也不随 Designer 当前界面切换而改换目标。Pixel Processor、Value Processor、普通节点参数函数及具有可确认父级的 FX-Map 内部函数均按实际归属定位；独立函数图、父级不明确或存在多个候选父级时返回 `parameter_owner_unresolved`。

创建调用示例（把占位值换成刚读取的结果）：

```json
{
  "graph_id": "所选函数图的完整 graph_id",
  "identifier": "strength",
  "type": "float",
  "default_value": 0.5,
  "min": 0.0,
  "max": 1.0,
  "clamp": true,
  "step": 0.05,
  "visible_if": "input.enabled",
  "label": "强度",
  "group": "效果",
  "expected_parameters_revision": "本次读取返回的 parameters_revision",
  "request_id": "create-strength-1"
}
```

| 字段 | 要求 |
| --- | --- |
| `identifier` | 必填；字母、数字、下划线，以字母或下划线开头，最多 128 字符；不覆盖既有 Identifier。 |
| `type` | 必填；`bool`、`int`、`int2`、`int3`、`int4`、`float`、`float2`、`float3`、`float4`、`string`。 |
| `default_value` | 必填；布尔、32 位整数、有限 32 位浮点数、字符串，向量用匹配维度的数组。 |
| `min`、`max`、`step` | 可选，仅数值类型；标量范围用于各向量分量，整数参数使用整数，步长大于零；Min 不得大于 Max。 |
| `clamp` | 可选布尔值，仅数值类型；为真时默认值必须位于给定范围内。 |
| `visible_if` | 可选字符串，采用 Designer 的 Visible If 表达式，例如 `input.enabled`；示例要求先存在布尔参数 `enabled`。表达式的有效性与实际显示效果需在 Designer 中检查。 |
| `label`、`group` | 可选字符串，支持中文，按原文写入 Designer 注释。 |
| `expected_parameters_revision` | 必填；使用 `dsl_get_graph_parameters` 返回的参数版本，与 DSL 源码 `revision` 不同。 |
| `request_id` | 必填；非空且最多 128 字符。相同请求重复调用返回已完成结果，不重复创建；同 ID 的不同请求返回冲突。 |

未传的可选字段保留 Designer 默认值。接口逐个查询 SDK 实际提供的注释字段与类型，不通过猜测的 setter 写值；返回的 `annotation_types` 可查看实际类型。`unsupported_parameter_annotation` 表示当前 Designer／参数类型未提供该可写字段；`parameter_exists` 表示 Identifier 已存在。`parameters_revision_conflict` 时重新读取，不能复用旧版本继续写入。父级下任一函数图正在编译时拒绝参数创建，待任务结束后重试。

成功结果包含 `created` 的实际读回值、完整参数列表和新的 `parameters_revision`。图像等不支持读取默认值的类型只返回 Identifier、类型及 `readable: false`，不会阻断数值参数创建。创建失败会删除本次新建参数；若撤销也失败，返回 `parameter_rollback_failed` 和参数名，须在 Designer 中检查并处理，不假报成功。创建不自动保存工程，请确认参数后自行保存。DSL 读取该值使用匹配类型的 `get_*`，例如 `float strength = get_float("strength");`，再单独编译源码。

API 依据为 Adobe 随 Designer 16.0.3 安装的 `resources/python/samples/sample_sbs_graph_inputs.py`、`resources/python/tests/test_sd/test_write_content.py` 和 `sd/api/sdresource.py`：`newProperty` 创建 Input 属性，`setPropertyValue` 写默认值，`getPropertyAnnotations` 查询注释，`setPropertyAnnotationValueFromId` 写注释，`getPropertyValue`／`getPropertyAnnotationValueFromId` 读回，`deleteProperty` 撤销。参见 [Adobe API 参考](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/scripting/scripting-api-reference)及 [Visible If 表达式](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-graphs/visible-if-control-visibility-of-inputs-outputs-and-parameters)。

将 `C:\src\DSL` 替换为仓库的实际路径，在 **Designer Python 控制台**执行以下检查。脚本创建并卸载独立临时工程，不修改当前图，也不保存 `.sbs`。

```python
import runpy
runpy.run_path(r"C:\src\DSL\scripts\designer_graph_parameters_probe.py", run_name="__main__")
```

中文结果保存在 `dist/graph-parameters-api-probe.json`，记录实际字段类型、全部支持类型及默认值读回。2026-10-06 自动模拟和协议回归已通过；本次命令行实机 SDK 初始化因安装目录缺少 `designersdk.dll` 失败，未取得 Designer 内真实字段设置及界面效果证据，不能把模拟测试记作实机通过。

## 多函数图与并发

在目标函数图工具栏点击 DSL，会新增或选择该图的标签。首次打开会创建或复用
`DSL Source (managed)`，将 UUID 写入其 JSON 的 `graph_identity` 字段，工程会变为已修改。
旧版独立的 `DSL Graph Identity (managed)` 会自动合并到源码 Frame；已有源码、Graph IR 和
Agent 历史会保留，迁移确认后移除旧身份 Frame。不额外创建身份 Frame。
再次打开通过标记写入及读回确认是否为同一图，复制图会分配新 UUID。身份验证失败会停止新增
标签并输出 `[DSL tabs] open blocked`，不再退回 `mHandle`、节点内容或 `graphViewID` 猜测身份。
MCP 只读查询仅读取已有标记，不创建标记。建议先在目标图点击 DSL，再获取 MCP 图列表。
切换标签不会保存或编译草稿。普通编译和 MCP 任务均在开始时绑定
函数图对象和源码版本，因此任务完成后只回写原目标图，即使用户已切换到其他标签。每张图同时最多有
一个活动 MCP 编译任务；其他图可并行处理。

Designer 未公开“当前图已切换”的 SDK 回调。插件不轮询创建或切换标签；点击 DSL 才打开对应图。
标签宿主优先通过 UUID 与 SDK 节点属性图匹配；属性图视图无法读取 Frame 时，
仅在同一次扫描中使用相同原生图句柄匹配。FX-Map 内部图可能是独立的
`SDSBSFxMapGraph` 资源，插件也会扫描包内此类资源和 FX-Map 节点的 `getReferencedResource()`。
标签名称例如 `HSL>Hue`、`Pixel processor`、`FX-Map>Quadrant>Pattern`，不显示外层
`Substance_graph`。每个标签末尾显示 8 位短码，如 `FX-Map>Quadrant>Pattern [A1B2C3D4]`。
宿主不可访问或匹配不唯一时使用函数图名称，匿名图显示 `Function graph`，短码仍会显示。
标签上的 × 可关闭单个标签；右键菜单可关闭、关闭其他标签页或关闭右侧标签页。
未保存草稿在关闭前会询问保存，运行中的任务会阻止关闭。

“图输入／输出 → 读取到的输入”只读宿主路径，不插入临时输入或采样节点，也不能手动改写状态。
`dsl_get_graph_context.expected_inputs` 同步返回 `pos` 与 `sampling` 两个布尔值：

| 函数图宿主 | `$pos` | 采样节点 |
| --- | --- | --- |
| FX-Map 内部 Quadrant 节点参数 | 可用 | 可用 |
| FX-Map 内部 Iterate／Switch 等节点参数 | 可用 | 可用 |
| FX-Map 外部参数 | 不可用 | 不可用 |
| Value processor | 不可用 | 可用 |
| Pixel processor | 可用 | 可用 |
| 独立 Function Graph | 不可用 | 不可用 |

FX-Map 的 `$pos` 限制以 [Adobe FX-Map 系统变量表](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-function-graphs/fx-maps/fxmaps) 为准；
Pixel／Value processor 的采样能力见 [Pixel processor](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-graphs/nodes-reference-for-substance-graphs/atomic-nodes/pixel-processor)
和 [Value processor](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-graphs/nodes-reference-for-substance-graphs/atomic-nodes/value-processor)。
再次点击 DSL 会更新显示名称，图身份与草稿不受改名影响。

## 多标签时操作哪个图

手动编译、内置 Agent、外部 MCP 共用编译任务管理器，任务包含 `origin`（`manual`、`agent`、
`mcp`）。即使关闭 HTTP MCP 网络服务，手动编译仍使用该管理器。同一图已有编译任务时，
新提交返回 `graph_busy`，避免积压旧版本代码；不同图可分别编译，图写入均在主线程执行。
提交及写入前检查图身份、工程存活状态与源码版本。外部 MCP 可用 `dsl_cancel_job` 取消尚未写图
的任务；取消不会撤销已完成的写入。插件“更多”菜单不提供取消编译入口。

MCP 始终操作提交参数中明确指定的 `graph_id`，不会在编译结束时改为当前可见标签。
`dsl_list_graphs` 和状态接口分别返回：

- `active_graph_id`：Designer 当前图，尚未在该图打开 DSL 时可能为空。
- `editor_active_graph_id`：DSL 编辑器当前标签，可以与 Designer 当前图不同。
- 图列表中的 `label`、`tab_code`、`active_in_designer`、`active_in_editor`：短码用于把可见标签与完整 `graph_id` 对上，后两个字段用于核对两个界面的选择。

图条目还包含 `package.path`、`package.uid`、`available`、`unavailable_reason` 和 `preview`。
失效目标不会自动改指向其他图。Pixel Processor 的 `preview.available=true` 只表示工具可调用，不表示采样输入已连接。`expected_inputs.sampling` 也只表示允许使用采样节点。Pixel Processor 可按需调用
`dsl_get_graph_preview`：插件先复制当前工程，定位副本中的同一宿主节点，临时连接 Output 并计算，
返回最大 512 像素的 PNG 后卸载、删除副本。原工程不插入探测节点，也不需要打开 2D View。
临时 `.sbs` 副本位于系统临时目录；若 Designer 在计算中异常退出，可能需要清理该目录中
`dsl_visual_preview/preview-*.sbs` 的遗留副本。
这个工具按传入的 `graph_id` 定位，不随 Designer 或 DSL 标签切换而改目标；同图编译中会返回
`graph_busy`。Value Processor、FX-Map 和独立 Function Graph 仍返回预览不可用；函数图可能
只输出数值，并非每张图都有可显示的纹理。预览调用可能触发较长的图计算，插件会明确返回错误，
不会把编译成功当作画面通过。返回的 `sampled_input_connections=unverified` 表示此工具尚未核实宿主采样输入的连接；源码依赖采样时，单凭返回的 PNG 不能判断最终效果。

“更多 → MCP 配置”复制的提示词仅用于连接。Agent 执行具体任务时，仍须通过
`dsl_list_graphs` 选择目标并在提交参数中明确指定 `graph_id`。任务开始后，即使用户切换界面，
Agent 仍须沿用已选目标 ID；目标身份失效或源码版本冲突时停止写入，重新读取上下文。
必须先在目标函数图点击 DSL 建立身份；只读查询不使用临时 handle 注册目标。

内置 Agent 则绑定发送请求时的 DSL 标签，执行和等待工具编译期间会阻止切换 DSL 标签。
可以停止任务后再切换；已完成的图修改不会因停止而撤销。内置工具拒绝其他图的 ID。
各标签分别保存候选代码、差异、待应用状态和输入草稿；请求期间发生的源码改动会阻止旧结果覆盖。

## 自检与故障排查

插件中通过日志面板查看和复制编译诊断；外部 MCP 通过 `dsl_status`、`dsl_list_graphs` 与
`dsl_get_job` 检查连接、目标图和任务状态。反馈前检查复制内容，不要提供 API Key 或访问令牌。
失效标签的草稿仍可从编辑区手动复制；关闭窗口或工程前，请先保存需要的源码。
“更多”菜单不再提供诊断报告、批量草稿导出或取消当前图编译。

插件连接窗口仅提供直接 Streamable HTTP 连接信息，不依赖开发仓库目录。
本文中的 stdio 适配器命令仅供开发者单独部署适配器使用，不属于插件安装后的操作步骤。

每版实机验收按 [DESIGNER_ACCEPTANCE.md](DESIGNER_ACCEPTANCE.md) 记录；未实测项不能标记通过。

使用实际 stdio MCP 会话验证工具发现和只读调用：

```powershell
$env:DSL_MCP_URL = "http://127.0.0.1:18766"
$env:DSL_MCP_TOKEN = "Designer 控制台输出的令牌"
.\tools\dsl_mcp\.venv\Scripts\python.exe -m designer_dsl_mcp.verify
```

- **无法连接**：确认 Designer 仍在运行、插件控制台出现 listening 行、端口没有被占用，并检查 URL。
- **missing_token 或 unauthorized**：令牌只在当前插件进程有效；从当前 Designer 控制台重新复制。
- **main_thread_timeout**：Designer 主线程正在被模态对话框或长操作占用，关闭阻塞操作后重试。
- **revision_conflict**：有人修改了同一图源码；重新读取图上下文后再决定如何合并。
- **graph_busy**：同一图已有编译任务；读取该任务或取消后再提交。
- **编译失败**：读取任务的 `diagnostics`，只修改完整 DSL 源码后再次提交，不要调用 Designer API 绕过编译器。

## 维护要求

新增 DSL 内建函数时，除了 Rust 语义、Graph IR 与 Designer lowering，还必须更新
`help_content.py` 中的“支持的函数”、语法参考和示例库；这些数据也由
`dsl_get_contract` 提供给外部 Agent。新增或变更 MCP 工具时，必须同步更新本文件、
内置帮助、`tools/dsl_mcp/README.md` 和真实 stdio 协议测试。
