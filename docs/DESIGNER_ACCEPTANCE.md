# 真实 Designer 验收与节点交付

模拟 SDK、Qt 和 Rust 测试通过不代表 Designer 实机验收通过。安装包每次变化后必须重做
以下记录；未测试项保持 `pending`，不得填写推测结果。

**记录范围：**本文后面的能力核查和历史观测只对应当时源码/包；即使曾填写通过，也不能证明当前候选包通过。2026-10-03 公开包仍为 0.1.3，恢复后的多图/MCP 新包尚未完成 Designer 16.0.3 全项实机验收。发布检查见 [发行清单](RELEASE_CHECKLIST.md)。

新发行流程先按 [发行清单](RELEASE_CHECKLIST.md) 构建 `dist/candidates/<完整版本>/DSL.sdplugin`，以下 init/check 命令应增加 `--package <该候选包路径>`。新增 `version_format` 项必须证明 Designer 16.0.3 能接受四段版本并加载原生模块；Release 归档会调用本校验器。

## 使用方法

安装对应的候选 `DSL.sdplugin` 并重启 Designer，记录控制台 build、Designer 版本及安装包 SHA-256。以下示例的默认路径 `dist/DSL.sdplugin` 仅用于历史/本地开发包；正式候选必须显式传 `--package`。
在仓库根目录使用可用的 Python 运行：

```powershell
& 'C:/Program Files/Adobe/Adobe Substance 3D Designer/plugins/pythonsdk/python.exe' scripts/designer_release_check.py init dist/designer-acceptance.json
```

记录生成后，在真实 Designer 中逐项执行 `cases` 中的场景。每项将 `status` 改成 `passed`
或 `failed`，在 `evidence` 记录复现步骤、观测结果，以及截图或脱敏诊断文件的位置。
填写 `designer_version`，然后执行：

```powershell
& 'C:/Program Files/Adobe/Adobe Substance 3D Designer/plugins/pythonsdk/python.exe' scripts/designer_release_check.py check dist/designer-acceptance.json
```

脚本仅检查记录完整性与包哈希，不会自行操作 Designer，也不能证明填写的证据真实。
未测试、缺少证据或包哈希变化都会失败。保留旧记录，下一版使用新文件名。

## 重点场景

- 连续点击与 A→B→A：同图只有一个标签，HSL>Hue 和 Pixel processor 的草稿各自保留。
- FX-Map 的 Quadrant → Pattern 函数标签显示 `FX-Map>Quadrant>Pattern [短码]`，不显示外层 Substance 图名；`dsl_list_graphs.tab_code` 与标签短码一致。
- 图输入／输出的“读取到的输入”与宿主一致：FX-Map 内部 Quadrant、Iterate、Switch 等节点函数和 Pixel processor 两项可用，Value processor 仅采样可用，FX-Map 外部参数与独立函数图两项不可用。分别在内部节点参数函数中读取 `$pos`，确认编辑器和 MCP 的输入能力一致。
- 标签 × 与右键菜单的关闭、关闭其他、关闭右侧均按当前可视顺序工作；未保存草稿可取消关闭，运行中的任务不能被关闭。
- 复制节点、删除标记、撤销重做：复制图身份必须分离；无法确认身份时应明确阻止写入。
- 删除宿主、关闭工程：标签显示失效，禁止保存及编译；编辑区草稿仍可手动复制。
- 同图三种编译入口交错：已有任务时拒绝重复提交，不形成覆盖旧草稿的隐式队列。
- 修改源码与取消任务：迟到的结果不得写图；不同图任务分别回写原目标。
- 诊断复制：日志面板中的复制按钮保留；“更多”菜单不显示诊断报告、批量导出或取消当前图编译。
- 帮助窗口：检查中英文标题、段落、表格和代码的间距；在最小窗口下确认文字可读，搜索当前栏目及示例复制／加载可用。MCP 配置和错误提示不得引导用户访问开发仓库路径。

## 新增节点交付

每批节点必须完成 Rust 语义约束、Graph IR、Designer lowering、编辑器补全、中文帮助
（语法参考／支持的函数／示例库）、Agent 规则和正反例测试。运行
`tests.test_builtin_registry`、`tests.test_registry_consistency`、`tests.test_documentation`
及 Rust 测试；再在 Designer 中验证真实 definition ID、端口类型、参数、连线和输出。
`builtin_batch` 中逐个记录本批函数；本版无新增函数时填写“无新增函数”。

## 预览能力核查

本机 SDK 的 `SDSBSFunctionGraph` 与 `SDGraph` 不提供函数图渲染图像 getter。
因此 MCP 图信息目前返回 `preview.available=false`。Pixel Processor 等宿主的纹理输出
需要逐项验证宿主定位、计算状态、纹理读取和导出路径；函数图源码或 Graph IR 不能冒充
视觉反馈。以下独立探测结果尚未接入正式 MCP，也不能让 Agent 自动宣称外观已验证。

2026-09-23 的独立探测使用 `tools/designer_preview_probe.py` 在 Designer 16.0.3 上验证：
在 Pixel Processor 内部函数图已有 `DSL Source (managed)` 身份记录时，能够定位外层
`sbs::compositing::pixelprocessor.perpixel`，并从宿主输出属性读取 `SDValueTexture`，
转换为 PNG 缩略图。向该函数图提交灰度波纹 DSL 后，任务成功生成 34 个 Designer 节点；
在外层节点执行“View in 2D View”后，缩略图由全黑变为灰度纹理，512×512 缩略图的
采样亮度范围由 0–0 变为 26–229。该外层图没有 Output 节点，宿主输出也未连接；
仅调用 `SDSBSCompGraph.compute()` 后，输出属性曾返回 `None`。因此孤立节点必须明确
触发其预览计算，不能把旧缓存当作新编译结果。保持该节点显示在 2D View 后，再次通过
MCP 修改木纹频率并编译，无需重新点击“View in 2D View”即可读取更新后的图像：
4096 个抽样像素中 3941 个发生明显变化，平均绝对亮度差为 64.4。该结果证明已打开
的 2D View 会随这次 DSL 更新刷新节点纹理；尚未找到公开的 SDK 方法为未连接输出的
孤立节点自动打开 2D View。FX-Map、Value Processor、没有 2D View 的自动计算及
计算耗时仍未完成实机验证；正式 MCP 的 `preview.available` 继续为 `false`。

同日使用 `tools/designer_auto_preview_probe.py` 在**新建且未保存的临时工程**中继续验证
无需 2D View 的计算路径。临时 Uniform Color 节点没有连接图输出时，调用
`setOutputNode(node, True)` 后输出节点数仍为 0，`compute()` 后属性值仍为 `None`。
改为新建真正的 `sbs::compositing::output` 节点，将 Uniform Color 的
`unique_filter_output` 连接至其 `inputNodeOutput`，图输出节点数变为 1；随后
`compute()` 返回 `SDValueTexture`，纹理尺寸为 256×256。删除临时 Output 后，
图输出节点数恢复为 0，临时工程成功卸载。探测结果保存在系统临时目录的
`dsl_preview_probe/auto_preview_sdk.json`。

这证明**有图像输出的合成图**可以不依赖 2D View 触发节点计算，但目前只在可丢弃
的临时工程验证。直接向用户工程插入再删除 Output 会改动图，尚未验证撤销栈、
工程修改状态、异常中断后的清理，因此不能作为正式插件的无副作用预览方案。
Pixel Processor 和 FX-Map 的真实图输出、多个图同时预览及计算耗时仍需逐项验证。
Value Processor 与独立 Function Graph 的输出可能是数值而非纹理，不能统一承诺
图像预览；应按输出类型显示数值或明确报告缺少可渲染图像。

独立的 `tools/designer_shadow_preview_probe.py` 又验证了**副本计算**：对新建、
未保存的测试工程调用 `saveCopyOfPackageAs`，再加载副本并只在副本中连接 Output。
副本计算得到 256×256 `SDValueTexture`，原测试工程的节点数、文件路径与修改
状态在复制前后保持相同，原节点的输出值仍为 `None`；副本已卸载，临时文件已删除。
这是避免在原工程中插入探测节点的可行方向，但真实工程的嵌套函数图、依赖资源、
复制开销与多图映射还没有通过验证。

随后 `tools/designer_shadow_current_probe.py` 在用户实际外层 Substance 图中验证了已知
Pixel Processor 宿主 `1582186634`：原图含 5 个节点，临时副本为 25,413 字节，复制
耗时 1.3 ms；副本中的同 ID 宿主连接临时 Output 后计算耗时 922.2 ms，得到
2048×2048 的 `SDValueTexture`，并导出可辨认的灰度波纹 PNG。原工程节点数仍为 5，
修改状态前后均为 `true`；副本 Output 已删除，副本已卸载且文件已删除。此次无需
点击 2D View。当前已将这条副本路径接入 `dsl_get_graph_preview(graph_id)`。

安装新插件后，又用官方 Python MCP SDK 经标准 HTTP MCP 端点执行完整流程：
`tools/list` 发现 `dsl_get_graph_preview`，读取实时函数列表与目标图上下文，先校验
DSL，再对 `graph_075dd9e5e84b4e2e91a28895d87ea9af` 提交两版不同频率的灰度
波纹。两次任务均 `succeeded`，分别生成 33 个 Designer 节点；两次预览均以 MCP
图像内容块返回 512×512 PNG，哈希分别为
`3135d31ac33cbe6b152332580a47b54680d8096c7ea74b8eacbf9c337d1096b2` 与
`9275d6ed3296acce97584b7a2a928908f78c0e8c97757d80a297c9c645ba7a81`。
两张图肉眼可见条纹频率变化，证明无需点击 2D View 即可读取更新后的输出。
预览模块在返回前核对原图节点数和工程修改状态；两次调用均未触发变更错误。
FX-Map、Value Processor、多图并发与大型工程开销尚未实机验收。
