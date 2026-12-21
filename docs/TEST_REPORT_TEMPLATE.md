# DSL 验收报告模板

未执行的项目填“未测试”，模拟测试不能替代 Designer 实机结果。

- 日期、测试者：
- Designer 完整版本、系统版本：
- 插件完整版本、Git 完整提交哈希、工作树是否已提交：
- 被测安装包路径与 SHA-256：
- 原生清单版本、Python ABI、原生模块 SHA-256：
- 发布目标：仅本地 / 公开发布；对应发行归档目录：

## 功能验收

| 检查 | 结果 | 证据或问题 |
| --- | --- | --- |
| 安装、重启与真实加载版本 | 未测试 | |
| 编辑器打开、关闭和再次打开 | 未测试 | |
| 常量、向量、采样与宿主内置变量 | 未测试 | |
| Preview 不写图；Compile 正确生成节点 | 未测试 | |
| 重编译仅替换 DSL 节点；错误保留旧图 | 未测试 | |
| 源码 Frame 保存、恢复；草稿隔离 | 未测试 | |
| 多图身份、复制、撤销、删除、并发及 MCP 定向写图 | 未测试 | 按实机验收说明逐项记录 |
| Agent 模型配置、取消、失败重试及 API 数据提示 | 未测试 | |
| 离线编译函数图，Agent 设置可打开 | 未测试 | |
| 关于页中的安装版本与兼容版本 | 未测试 | |

## 自动检查

在仓库根目录运行，记录实际测试数、失败项及运行环境：

```powershell
$dslPython = 'C:/Program Files/Adobe/Adobe Substance 3D Designer/plugins/pythonsdk/python.exe'
$env:QT_QPA_PLATFORM = 'offscreen'
& $dslPython -m unittest discover -s tests -q
$env:PYO3_PYTHON = $dslPython
cargo test --manifest-path native/Cargo.toml --workspace --locked
```

归档前按 [发行检查清单](RELEASE_CHECKLIST.md) 操作，并按 [Designer 验收说明](DESIGNER_ACCEPTANCE.md) 为安装包保存独立记录。发布后记录实际分发包的 SHA-256。截图和诊断须去除 API Key、连接令牌与私人项目数据。
