# DSL 0.2.0

在 Substance 3D Designer 的函数图中编写 DSL，编译成可编辑的原生节点。手动编写和编译无需配置模型 API。

## 功能

- 在多张函数图之间切换，分别保留代码草稿。使用 Preview 检查类型与节点数量，使用 Compile 创建节点、连线并自动布局。
- 在 Pixel Processor 中使用内置坐标、纹理采样和向量运算编写遮罩与图案。
- 可选用内置 Agent 或连接本机 MCP 服务，读取图上下文、校验代码并提交编译。
- 通过 MCP 读取和创建所属 Substance Graph 的 Graph Parameters，设置标识符、类型、默认值、范围、步长、显示条件和分组等属性。

## 安装

适用环境为 Windows 上的 Adobe Substance 3D Designer 16.0.3。

1. 下载附件 **DSL.sdplugin**，保存工程及未保存的草稿。
2. 在 Designer 的 **Tools → Plugin Manager** 中选择安装包，按提示重新加载或重启。
3. 打开 Pixel Processor 的灰度函数图，点击工具栏上的 **DSL**，输入 `return 0.5;`，依次点击 **Preview** 和 **Compile**。

[入门示例](https://github.com/y1you/DSL#readme) · [安装说明](https://github.com/y1you/DSL/blob/main/docs/INSTALL.md) · [MCP 配置](https://github.com/y1you/DSL/blob/main/docs/MCP.md)
