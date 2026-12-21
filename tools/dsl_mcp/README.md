# DSL MCP 服务

Designer 加载 DSL 插件后，会直接提供标准 Streamable HTTP MCP 端点
`http://127.0.0.1:18766/mcp`，认证使用 `Authorization: Bearer <DSL_MCP_TOKEN>`。多数 MCP
客户端应直接使用这个端点，无需安装本目录。任何读图、编译、lowering 和保存都由 Designer 主线程执行。
完整说明见 [`../../docs/MCP.md`](../../docs/MCP.md)。

本目录是仅支持 stdio 的 MCP 客户端的可选适配器。创建 Python 环境并安装：

```powershell
python -m venv tools\dsl_mcp\.venv
.\tools\dsl_mcp\.venv\Scripts\python.exe -m pip install -e tools\dsl_mcp
```

在仓库根目录可用以下命令启动 stdio 服务。配置 MCP 客户端时，请将解释器路径换成对应的绝对路径。

```powershell
.\tools\dsl_mcp\.venv\Scripts\python.exe -m designer_dsl_mcp.server
```

设置环境变量 `DSL_MCP_URL=http://127.0.0.1:18766` 和 Designer 控制台输出的
`DSL_MCP_TOKEN`。也可使用 `start-server.ps1 -Python <解释器> -Token <令牌>` 启动。

推荐 Agent 流程：读取 `dsl_get_contract` 及其中的 `compiler_limits`，调用 `dsl_list_graphs` 选择目标图，读取
`dsl_get_graph_context`，先用 `dsl_validate_source` 校验完整源码，再使用其 revision 调用
`dsl_submit_and_compile`，并轮询 `dsl_get_job`。失败时根据 diagnostics 修改源码并提交新的 request_id。
`dsl_status` 和 `dsl_get_contract` 返回当前编译器的 `compiler_limits`。图上下文返回宿主能力。
视觉反馈有需要时，且源码不依赖采样输入，可按需调用 Pixel Processor 的
`dsl_get_graph_preview(graph_id)` 迭代图案。源码使用 `sample_gray`／`sample_color` 时，先确认所需宿主图像输入实际连接；连接未知或缺失则跳过外观判断，即使返回 PNG 也不能视作最终效果。
`expected_inputs.sampling` 和 `preview.available` 都不表示输入已连接。stdio 适配器将 PNG 作为 Base64 字段返回，直接 HTTP MCP 返回图像内容块。

创建 Graph Parameters 时，先调用 `dsl_get_graph_parameters(graph_id)` 核对父级 Substance Graph 和现有参数，再用 `dsl_create_graph_parameter` 传 Identifier、类型、默认值、`expected_parameters_revision`、`request_id`，以及可选 Min、Max、Clamp、Step、Visible If、Label、Group。向量默认值使用数组；已有 Identifier 不覆盖，接口不自动保存工程。相同请求可安全重试，参数版本冲突时重新读取。完整字段示例、SDK 依据和 Designer 临时工程验收命令见 [MCP 说明](../../docs/MCP.md#创建-graph-parameters)。

若源码使用 `sample_gray`／`sample_color`，第一行须列出所有采样槽的 `// Agent texture slots: N=role` 映射，代码前逐槽写 `// Input N: connect=所需图像; purpose=用途; notes=范围、色彩空间或假设`。新增或修改可调参数时，在声明附近写 `// Parameter 名称: 用途、建议范围或单位、调节效果`。MCP 会校验采样注释的结构；这些文字不能证明实际输入连线已存在。

先执行只读自检，确认标准 MCP 工具发现和调用均成功：

```powershell
$env:DSL_MCP_URL = "http://127.0.0.1:18766"
$env:DSL_MCP_TOKEN = "Designer 控制台输出的令牌"
.\tools\dsl_mcp\.venv\Scripts\python.exe -m designer_dsl_mcp.verify
```
