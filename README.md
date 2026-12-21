# DSL for Substance 3D Designer

在 Adobe Substance 3D Designer 的函数图里写几行代码，生成可编辑的原生节点。DSL 会创建节点、连接端口并自动布局，适合在 Pixel Processor 中编写遮罩、纹理采样和向量运算。

**Windows · Designer 16.0.3**　[安装说明](docs/INSTALL.md) · [语言参考](docs/DSL_LANGUAGE.md) · [内建函数](docs/BUILTINS.md) · [更多示例](docs/EXAMPLES.md)

## 第一个例子：柔边圆形遮罩

安装插件后，在 **Pixel Processor** 中打开灰度输出的函数图，点击工具栏上的 **DSL**，粘贴下面三行代码。示例只读取内置像素坐标 `$pos`，无需连接输入纹理。

```hlsl
float2 uv = get_float2("$pos");
float radius = distance(uv, float2(0.5, 0.5));
return 1.0 - smoothstep(0.25, 0.30, radius);
```

1. 点击 **Preview** 检查语法、类型和预计节点数。这一步不会写入节点。
2. 点击 **Compile** 生成节点，在 Designer 中查看灰度输出。图像中心为白色，从半径 `0.25` 到 `0.30` 逐渐过渡为黑色。
3. 将 `0.30` 改为 `0.40`，再次编译，观察边缘如何变宽。重新编译会重建 DSL 生成的节点，保留手工创建的节点。要保留对生成逻辑的修改，请改动源码。

## 安装与构建

已有 `DSL.sdplugin` 时，在 Designer 的 **Tools → Plugin Manager** 中选择该文件安装，按提示重新加载或重启 Designer。

从源码构建需要 Rust 工具链、PowerShell 7 和 Designer 自带的 CPython 3.13。关闭 Designer，在仓库根目录依次执行以下命令。

```powershell
.\scripts\build-native.ps1
.\scripts\package-plugin.ps1 -Mode Local
```

生成的本地安装包位于 `dist/DSL.sdplugin`。如果 Designer 安装在自定义目录，或希望直接加载源码，请查看[安装说明](docs/INSTALL.md)。

## 编辑器与自动化

- **多图编辑**　每张函数图有独立的标签和草稿。编辑器提供代码补全与错误定位，源码随图保存在 `DSL Source (managed)` 框架内。
- **[内置 Agent](docs/AGENT.md)**　配置兼容的模型 API 后，可以解释代码、生成修改并检查编译结果。手写和编译 DSL 无需配置模型。
- **[本机 MCP 服务](docs/MCP.md)**　外部 Agent 可读取图上下文、校验源码、提交编译，也可以在所属 Substance Graph 中读取和创建 Graph Parameters。支持直接连接 Streamable HTTP，仅支持 stdio 的客户端可使用[适配器](tools/dsl_mcp/README.md)。

## 参与开发

[Python / PySide6 插件](designer_plugin/DSL/) 负责编辑器和 Designer 集成，[Rust 编译器](native/) 负责解析、类型检查和生成图的中间表示。可从[示例源码](examples/)和[测试](tests/)了解语言行为。

[文档索引](docs/README.md) · [插件开发](docs/PLUGIN_DEVELOPMENT.md) · [Designer 实机验收](docs/DESIGNER_ACCEPTANCE.md) · [发行检查清单](docs/RELEASE_CHECKLIST.md)
