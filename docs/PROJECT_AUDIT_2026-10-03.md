# DSL 插件审查记录

检查日期：2026-10-03。原审查基准提交为 `9303ea4`。本文件保留插件与发行工具的核查结果。

## GitHub 仓库整理

首页新增 Pixel Processor 柔边圆形遮罩示例。原始示例和调整边缘后的版本均通过原生编译器检查，输出类型为 `float`，各生成 27 个中间表示节点。此次未在 Designer 内验证图像。

提交清单排除虚拟环境、Python 打包元数据和布局调试报告。MCP 关闭服务的测试改为只模拟插件读取的环境，避免在 Windows 上恢复整个进程环境时丢失 Git 的空配置值，导致后续发行测试无法初始化临时仓库。

## 发行流程修复

已实现 Prepare/Candidate/Release 打包流程，并增加自动回归。四段版本的 Designer 实机安装以相应安装包的验收为准，构建步骤见发行检查清单。

修复后验证：Python 全量 264 项、Rust 编译器 55 项通过。发行流程测试使用临时 Git 仓库和模拟原生构建，调用真实 PowerShell 打包器完成候选与归档检查。README 的语言、函数和示例链接已补回并通过测试。

## 2026-10-06 后续新增：MCP 创建 Graph Parameters

**接口确认：**按用户要求先检索 Adobe 官方 API 文档，并读取 Designer 16.0.3 安装目录下 `sample_sbs_graph_inputs.py`、`test_write_content.py`、`SDResource`／`SDProperty` 包装源码。确认使用 `newProperty(..., SDPropertyCategory.Input)` 创建参数，`setPropertyValue` 设置默认值，查询 `getPropertyAnnotations` 后按真实类型调用 `setPropertyAnnotationValueFromId`；使用对应 getter 读回以及 `deleteProperty` 撤销。Min、Max、Step、Clamp 的写法来自官方示例；其他注释必须在当前 SDK 查询结果中存在且可写，不能猜 setter 名或类型。

**源码已实现，尚未打包发布：**直接 HTTP MCP、stdio 适配器及内置 Agent 编辑工具新增 `dsl_get_graph_parameters`、`dsl_create_graph_parameter`。支持 Identifier、十种标量／向量／字符串类型及默认值，和 Min、Max、Clamp、Step、Visible If、Label、Group。目标为完整 `graph_id` 对应函数图的父级 Substance Graph，通过既有 UUID／句柄扫描证明归属；独立图或多候选父级明确拒绝。参数独立版本检查、相同请求幂等、既有 Identifier 不覆盖、同父级编译互斥及写入失败回滚均已实现。工具只创建参数，不自动保存工程；DSL 使用 `get_*` 单独读取与编译。

**证据与边界：**Designer Python 下参数 API 边界、父级定位、图 API、MCP、Qt 和结构相关回归共 158 项通过；官方 HTTP MCP 客户端与真实 stdio 协议测试共 2 项通过，包括十种类型、全部指定字段、浮点读回、未提供注释／API 失败／静默失败的回滚、版本冲突、重复请求和同父级编译阻止写入。本次独立命令行 SDK 检查因安装目录缺少 `designersdk.dll` 无法初始化，因此没有新增真实 Designer 字段设置或 UI 显示验收证据。已提供在 Designer 内创建并卸载临时工程的 `scripts/designer_graph_parameters_probe.py`，结果保存为中文 JSON。操作与调用示例见 [MCP](MCP.md#创建-graph-parameters)，同步更新内置帮助、Agent、开发及适配器说明。

## 2026-12-16 构建检查

清理 Cargo 构建目录后生成原生模块和本地开发包。从包内提取的原生模块在空用户数据目录编译生成 42 个节点，模块哈希与包内清单一致。Rust 43 项、Python 275 项及 MCP 协议 2 项通过。

## 原发行工具问题

**已确认：**`scripts/package-plugin.ps1:24` 直接读取清单版本，`:66` 起覆盖固定 `dist/DSL.sdplugin`。没有版本递增、Git 提交检查、提交号来源检查、`dist/release/<版本>/` 防覆盖归档或 `更新内容.md`；也没有调用现有 `designer_release_check.py`。当前版本规则仅存在于文档。

**影响：**直接执行脚本会产出不符合发行规则的包；未提交源码可能被误标为某个提交对应的发行。公开包和本地候选包也可能继续同号。

**建议：**落实 [发行检查清单](RELEASE_CHECKLIST.md)，明确提交基版本后如何在构建副本中注入来源哈希，避免“把包含自身哈希的修改再提交”的循环。每个版本保存独立安装包、中文更新说明与验收证据，不能覆盖旧归档。

另有两个工具缺口：`-SkipNativeCheck` 跳过前面的存在性检查，却仍在第 58 行无条件读取原生清单/哈希，因此不能如报错说明那样构建纯源码包；禁止打包清单也尚未显式覆盖 `.env`、密钥和数据文件。后者是防误打包保护不足，本轮没有发现或宣称存在密钥泄漏。
