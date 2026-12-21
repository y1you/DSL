# DSL 插件开发说明

## 环境与验收范围

开发环境为 Adobe Substance 3D Designer 16.0.3 build 11138（Windows 11）、内置 CPython 3.13.9（`plugins/pythonsdk/python.exe`，ABI `cp313-win_amd64`）、内置 PySide6 和 Rust 1.98.0；`PYO3_PYTHON` 指向 Designer 内置解释器。这里记录开发环境，不代表每个后续安装包已完成实机验收。

## 文件组织

`designer_plugin/DSL/pluginInfo.json` 是安装清单。Python 界面和 Designer 适配在 `designer_plugin/DSL/DSL/`，原生扩展由 `scripts/build-native.ps1` 放到 `DSL/native/dsl_compiler.pyd`。

## 编辑器外观与语言

`ui_theme.py` 管理窗口范围的样式和字体。界面选用系统已安装的 Microsoft YaHei UI / Microsoft YaHei / Segoe UI，代码选用 Consolas / Cascadia Mono，并提供 Qt 系统字体回退。不得复制、嵌入或打包字体文件；调用已安装字体不等于再分发字体，参见 [微软字体再分发说明](https://learn.microsoft.com/en-us/typography/fonts/font-faq)。

保持 Designer 风格：窗口和面板 `#333333`，面板标题 `#2b2b2b`，1 像素分隔线 `#202020`，输入区域 `#252525`。普通按钮通常为 `#262626`、悬停 `#2d2d2d`；选中按钮通常为 `#404040`、悬停 `#4d4d4d`。图上下文弹窗沿用面板与标题颜色。顶部工具栏高 26 逻辑像素，按钮高 24，间距 2。

原生强调色 `#1a8dff` 只用于焦点/选中；不增加彩色面板底、大圆角卡片或另一套插件主题。颜色参考安装的 Designer `resources/style/style.qss` 和用户提供的状态色，不打包宿主样式或图标资源。DSL 语法高亮颜色保持原有设置。

工具栏控制 Symbols 与 Agent 面板，面板标题内提供收起按钮，宽度可调整并保存。窗口小于 1040 逻辑像素时，打开一个侧面板会收起另一个。恢复旧布局时保留面板大小，将旧分隔线宽度改为 1 逻辑像素；Qt 仍保留较宽的不可见拖动区域。图输入/输出从底部状态栏弹窗访问。

菜单动作归属编辑器窗口，不归属临时弹出菜单。动态状态标签保存翻译键和值；切换语言后保留当前操作。程序生成的 Agent 通知可重新翻译，用户消息、模型回复、代码、草稿和历史不应被改写。

`tests/test_editor_ui.py` 使用 Designer 内置 Qt、隐藏窗口、隔离设置和模拟图操作，不发送模型请求、不修改真实图。协议测试可能注册 Qt 替身，应独立运行 UI 测试，或确保全量发现时先导入 UI 测试。真实图编译仍需 Designer 集成验收。

## 编译边界与线程

`compiler.py` 只是原生模块边界；Rust 完成词法、语法、语义、类型检查和 Graph IR 生成。Designer 主线程通过 `designer_api.py` 调用 `lowering.py`：验证 IR、创建带标记的 DSL 节点、连线、按拓扑和输入端口排序布局，然后移除旧 DSL 节点。

Designer API 必须在 UI 主线程执行。显式编译和带防抖的诊断可在工作线程调用原生编译器，结果返回主线程后再读写图。创建、连线、定位、选中和删除图对象只经 `designer_api.py`；取消任务时应在 lowering 前丢弃结果。

## 源码 Frame 持久化

`source_storage.py` 使用名为 `DSL Source (managed)` 的 Frame，描述中保存版本化 `DSL_SOURCE_V1:` JSON。其他 Frame 与手工节点保留，保存时清理重复的管理 Frame。生成节点描述包含 DSL 源码行列，图中选中节点后可定位编辑器源码。

## UI 回调与多图身份

`plugin.py` registers graph-view creation callbacks and installs the DSL toolbar
only for `SDSBSFunctionGraph`. 一个共享编辑窗口通过图标签保存多个函数图的内存草稿；
点击 DSL 会显式切换标签。Designer 会复用同一个 Function Graph 子视图来展示不同节点的
函数属性，因此 `graphViewID` 不能作为标签身份。`graph_identity.py` 在显式打开 DSL 时创建或
复用源码 Frame，将 UUID 存在 `DSL_SOURCE_V1:` JSON 的 `graph_identity` 字段。旧身份 Frame
自动迁移，保留全部源码数据；`source_storage.save_source` 必须在 Rust 状态字段过滤后保留
身份字段。再次打开通过短暂写入随机标记、从已登记图引用读回并恢复
原 UUID，证明包装对象是否指向同一图；复制图保留新 UUID。身份读写失败必须阻止新建标签，
不能回退到 handle、节点内容或所有权推断。只读 MCP 查询不能调用 `ensure_editor_graph_key`。
创建标记会修改工程，必须在帮助中说明。Designer 未公开
当前图切换回调，所以不使用轮询自动创建或切换标签。编译任务捕获启动时的图对象与源码快照，
即使用户切换标签也只能回写原目标图。在 `uninitializeSDPlugin` 中始终注销回调。

`function_graph_host_label` 只读扫描包内节点属性图，优先以 UUID 精确匹配目标图；属性图视图
无法读取 Frame 时，可在同一次扫描中使用相同原生图句柄匹配，再组合
`SDDefinition.getLabel()` 与 `SDProperty.getLabel()`。普通属性显示 `HSL>Hue`，Pixel processor
与 Value processor 的主函数省略重复属性名。FX-Map 内部图使用 SDK 的
`SDSBSFxMapGraph` 资源类型及 `SDNode.getReferencedResource()` 继续扫描，显示
`FX-Map>Quadrant>Pattern`，省略外层 Substance 图名；中间属性图无法读取身份标记时仍继续向下扫描。
所有 UI 标签附加由图身份派生的 8 位短码，MCP 图清单使用 `tab_code` 暴露同一码，写入仍使用完整 `graph_id`。
名称不能用于身份比较；多重匹配或扫描不完整时不猜测宿主。

“读取到的输入”由 `function_graph_host_context` 的结构化 `kind` 只读映射：全部 FX-Map 内部节点函数
与 Pixel processor 为 `$pos`／采样均可用，Value processor 仅采样可用，FX-Map 外部参数与独立函数图
均不可用。不要用临时 Get 或 Sample 节点探测，也不要允许界面手动改写该状态。新增函数或宿主能力时，
同步更新插件帮助和中文文档。

## DSL MCP 桥接

`DslMcpController` 同时管理本地和外部编译，HTTP 关闭或端口冲突时必须保留本地管理器。
新增写图入口必须复用 `submit`，不能绕过同图 busy、存活状态、身份及版本检查。
每次正式发布需保存 [真实 Designer 验收记录](DESIGNER_ACCEPTANCE.md)，运行
`scripts/designer_release_check.py check <记录文件>`；模拟测试与实机记录不得互相替代。

`mcp_bridge.py` 是只绑定回环地址的受令牌保护 HTTP 边界；`mcp_service.py` 保留函数图
身份、版本和异步任务。HTTP 网络线程只能把 `PendingMcpRequest` 放入 Qt 队列，所有
Designer API 读取、lowering 和保存必须回到主线程。外部 stdio MCP 服务位于
`tools/dsl_mcp/`，只能通过版本校验的 `graph_id` 和 `expected_revision` 提交完整源码。
新增 MCP 能力时同步更新 `docs/MCP.md`、内置帮助的“MCP 与多图”栏目和协议测试。

Graph Parameters 边界位于 `graph_parameters.py`，依据安装 SDK 的 `sample_sbs_graph_inputs.py`、`test_write_content.py` 与 `SDResource` 文档实现。通过既有 UUID／句柄扫描证明目标函数图的父级 Substance Graph，查询真实参数注释及其类型后写入。参数版本独立于源码版本；同一父级下所有活动编译任务都会阻止参数写入，Identifier 不覆盖，写入读回失败须撤销新增属性并明确报告撤销失败。`scripts/designer_graph_parameters_probe.py` 在 Designer 内使用独立临时工程检验全部字段和类型；命令见 MCP 文档。自动回归不能代替这份实机结果。

## 帮助内容同步要求

新增或修改 DSL 内建函数时，必须同步更新插件帮助，不能只修改编译器和 lowering：

- 在 `help_content.py` 的 `EDITOR_FUNCTIONS` 中补齐中英文签名、说明和最小示例，使其进入“支持的函数”和悬浮提示。
- 如果函数引入新的语法约束或求值语义，同步修正 `editor.py` 的“语法参考”，删除已经过时的限制说明。
- 为可独立演示的能力在仓库 `examples/` 和插件 `DSL/examples/` 中添加同名示例，并在 `EXAMPLE_TITLES` 登记中英文标题，使其进入“示例库”。
- 更新 `docs/BUILTINS.md`、`docs/DSL_LANGUAGE.md` 或 `docs/EXAMPLES.md` 中受影响的说明。
- 函数签名会通过 Rust `builtin_signatures` 自动进入 Agent 上下文；如果函数具有副作用、字面量限制或特殊求值顺序，还必须同步更新 `editor.py` 的 Agent 规则和 `docs/AGENT.md`，不能只依赖动态函数清单。
- 运行帮助完整性测试；Rust 暴露的每个公开内建函数都必须在 `EDITOR_FUNCTIONS` 中存在，两个示例目录也必须保持一致。

## 测试与打包

使用 Designer 自带 CPython 3.13 运行原生模块和 Qt 测试，不要把独立 Python 3.14 测试通过当作 Designer ABI 兼容证明。可执行命令与记录字段见 [测试报告模板](TEST_REPORT_TEMPLATE.md)。Qt 测试使用隐藏窗口、独立设置和模拟图操作；不会代替 Designer 真实编译。

使用 Designer 自带的 CPython 3.13 运行 `scripts/build-native.ps1`。构建后会导入原生模块并检查 DSL 示例的编译结果。生成的 `DSL/native/native_manifest.json` 记录原生 API 版本、SHA-256、插件版本和 Python ABI。

直接从仓库目录加载插件时，`pluginInfo.json` 改版本后，本地 `.pyd` 和原生清单也必须重新构建；Candidate 在隔离快照中构建，不会刷新工作目录的原生模块。若启动提示 `DSL9005`，先关闭 Designer，按上段重建，再重新启动；不要只手工改原生清单版本或跳过完整性检查。打开编辑器前会检查原生版本与语言服务，失败时显示中英文修复提示，不创建图身份或新标签。

先重建本地原生模块并完成测试，再提交和生成 Candidate。函数文档生成器在原生语言服务不可用时会停止并保留原文档；不要将失败测试生成的内容当作源码变更提交，也不要让会生成文档的测试与 Candidate 并行。

`package-plugin.ps1` 默认 Candidate，从干净 Git 提交快照构建四段版本；Prepare 递增基版本并准备中文说明，Release 核对候选包与实机验收记录后归档。仅明确本机调试使用 Local。打包检查原生完整性，并拒绝内部 Skill、Rust/Cargo 源码、调试符号、环境文件及常见密钥/数据库文件。具体命令见 [发行检查清单](RELEASE_CHECKLIST.md)。
