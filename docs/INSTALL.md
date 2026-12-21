# DSL 安装与首次使用

## 使用本地安装包

1. 准备 `DSL.sdplugin`。可用下方命令生成本地开发包，也可按 [发行检查清单](RELEASE_CHECKLIST.md) 构建正式候选包。目前声明支持 Designer 16.0.3。
2. 保存工程及未保存草稿，在 Designer 的 `Tools → Plugin Manager` 选择安装 `.sdplugin` 的入口并选择该文件，按提示重新加载或重启 Designer。
3. 打开函数图，在该图工具栏点击 DSL。先输入 `return 0.5;`，点击 Preview 检查诊断与节点数量，再点击 Compile 生成节点。
4. 写入 DSL 源码后点击 Preview 或 Compile。内置 Agent 需要自行配置模型 API。

语言和函数示例见 [语言参考](DSL_LANGUAGE.md)、[内建函数](BUILTINS.md)、[示例](EXAMPLES.md)、[Agent](AGENT.md) 与 [MCP](MCP.md)。Preview 不写图，也不代表材质图像已经验证；Compile 重建 DSL 管理的节点，手工创建的节点保留。

## 构建本地安装包

使用 Rust 工具链与 Designer 自带的 CPython 3.13。在仓库根目录用 PowerShell 7 依次执行：

```powershell
.\scripts\build-native.ps1
.\scripts\package-plugin.ps1 -Mode Local
```

构建成功后，安装包位于 `dist/DSL.sdplugin`。

## 从源码开发安装

源码安装需 Rust 工具链及 Designer 自带 CPython 3.13。从仓库根目录执行 `./scripts/build-native.ps1`。

Designer 安装在其他目录时传入 `-DesignerPython <完整路径>`。脚本将原生模块放到 `designer_plugin/DSL/DSL/native/`；重新构建前关闭 Designer，避免已加载的 `.pyd` 被 Windows 锁定。不要将 CPython 3.14 的模块用于 Designer 的 3.13 运行时。

在 Plugin Manager 中浏览 `designer_plugin/DSL/pluginInfo.json`，或将 `designer_plugin` 加入插件搜索路径，然后重启 Designer。避免同时启用另一份已安装 DSL；以实际加载路径、版本和原生模块清单确认来源，不能用固定日期的旧日志作为新版本已加载的证明。

`DSL9001` 通常表示原生模块缺失、清单不匹配或加载失败；检查 `native_manifest.json` 的版本、ABI 和 SHA-256。发行操作另见 [发行检查清单](RELEASE_CHECKLIST.md) 的 Prepare/Candidate/Release 流程；本机开发包需显式使用 `-Mode Local`。候选构建本身不等于发行验收通过。

## 多图标签排查

分别在 A、B 函数图点击 DSL，再返回 A 点击，应复用 A 标签而不新增标签；A/B 草稿不能串图。标签含宿主名称和 8 位短码，MCP `dsl_list_graphs` 的 `tab_code` 对应此短码。标签可用 × 关闭，右键关闭其他或右侧标签。

首次打开会创建或复用 `DSL Source (managed)` Frame 保存身份，可能使工程显示已修改。旧身份 Frame 会迁移合并。Designer 复用视图不等于图相同；同图 `[DSL tabs] open key=...` 应稳定，不同图应不同。出现 `open blocked` 时保留脱敏诊断，先排查身份，勿删除所有 Frame 强行绕过。实机验收见 [验收说明](DESIGNER_ACCEPTANCE.md)。
