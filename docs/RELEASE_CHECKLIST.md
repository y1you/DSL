# DSL 发行检查清单

发行入口为 `scripts/package-plugin.ps1`，在 PowerShell 7 中运行，内部调用 `release_plugin.py`。负责准备版本、构建候选包和验证归档。

## 1. 准备版本与中文变更说明

在仓库根目录先写一份本次实际变更说明，例如 `dist/本次变更.md`（UTF-8，包含中文）。然后二选一：

```powershell
# 用户要求“测试打包”：第三位加一。
.\scripts\package-plugin.ps1 -Mode Prepare -TestBuild -NotesFile dist/本次变更.md

# 用户要求“打包”且未注明测试：第二位加一、第三位归零。
.\scripts\package-plugin.ps1 -Mode Prepare -NotesFile dist/本次变更.md
```

准备步骤以清单版本与 `0.1.0` 基线中较高者为起点：从 0.1.0 测试准备得到 0.1.1，普通发行准备得到 0.2.0。之后沿用已准备的版本递增，第一位不自行变更。只选择一条命令；每执行一次 Prepare 都会递增，不要在构建重试时重复执行。

Prepare 更新 `designer_plugin/DSL/pluginInfo.json` 的三段基版本，并生成 `docs/RELEASE_NOTES.md`。检查更新说明确实对应本次源码，再提交源码、版本和说明。

若 Designer 直接加载仓库的 `designer_plugin/DSL`，Prepare 后须关闭 Designer，运行 `scripts/build-native.ps1`，使工作目录的原生清单与新基版本一致。Candidate 只重建隔离快照，不能修复工作目录中的旧模块。先完成本地测试，再提交和运行 Candidate；不要与会生成文档的测试并行。

**请先提交 Git，再进行 release。** Candidate 与 Release 都会显示此提醒并拒绝脏工作树和未跟踪文件。未提交的改动不能用旧提交编号发行；不要为通过检查盲目提交私密文件。

## 2. 从已提交源码构建候选包

使用 Designer 自带 CPython 3.13 和 Rust 构建。

```powershell
.\scripts\package-plugin.ps1 -Mode Candidate
```

省略 `-Mode` 时也默认 Candidate。可以用 `-DesignerPython`、`-Cargo` 指定安装路径。脚本读取已提交的三段版本及对应中文说明，用 `git rev-parse --short=7 HEAD` 生成 `<基版本>.<提交编号>`，从该提交导出隔离源码快照；只在快照中写入完整版本，然后重新构建原生模块和安装包。不会修改工作树版本或使用工作区旧 `.pyd`，也不会复制未受 Git 管理的 `.env`/数据。

Git 在必要时可能返回超过 7 位的唯一短哈希，脚本保留实际返回值。原生清单和插件清单必须使用相同完整版本。

输出目录：`dist/candidates/<完整版本号>/`，包含：

- `DSL.sdplugin`：待实机验收的候选包。
- `更新内容.md`：实际变更、完整来源提交和包 SHA-256。
- `candidate.json`：用于后续归档核对的提交、版本和包哈希。

重复候选版本和发行目录均拒绝覆盖。构建失败不会留下已完成候选目录；修正代码后重新提交、生成新的提交后缀即可再构建。不要手工改候选包或元数据。

## 3. Designer 实机验收

用 [验收说明](DESIGNER_ACCEPTANCE.md) 创建并填写记录，示例中的完整版本替换为实际候选版本：

```powershell
$dslPython = 'C:/Program Files/Adobe/Adobe Substance 3D Designer/plugins/pythonsdk/python.exe'
& $dslPython scripts/designer_release_check.py init dist/本次验收.json --package dist/candidates/<完整版本号>/DSL.sdplugin
```

在 Designer 16.0.3 安装该包，逐项测试并填写真实证据。新增 `version_format` 项要求验证含 Git 后缀的四段清单可安装、关于页版本正确及原生模块加载成功。**脚本支持该格式并不等于 Designer 实机已验证接受。** 未通过时停止发行，不伪造记录；若必须修改源码，重新提交并构建新候选包、重做对应验收。

其他检查包括多图/MCP、FX-Map 输入、离线打开编辑器并编译函数图以及关于页的版本显示。真实验收记录与当前安装包哈希绑定，模板见 [测试报告模板](TEST_REPORT_TEMPLATE.md)。

## 4. 归档

```powershell
.\scripts\package-plugin.ps1 -Mode Release -AcceptanceReport dist/本次验收.json
```

脚本再次核对工作树与提交、候选包哈希、包内插件/原生版本及 CPython 3.13 ABI，调用现有 Designer 验收记录校验器，并要求记录的 Designer 版本为 16.0.3。通过后写入 `dist/release/<完整版本号>/`，包含 `DSL.sdplugin`、中文 `更新内容.md` 与 `Designer验收.json`。更新说明取已提交正文，并记录完整 Git 哈希和包哈希；已存在的归档不覆盖。

校验器检查记录完整性，无法代替人工实测或证明证据真实。测试打包同样需完成验收才能进入 release 归档。

## 本地开发包

仅本机调试、明确不作为发行时，仍可在构建原生模块后运行 `package-plugin.ps1 -Mode Local`，输出 `dist/DSL.sdplugin`。该模式不递增、不验证 Git 提交、不归档，会明确打印开发包提示。不再支持 `-SkipNativeCheck` 生成缺少原生模块的安装包。

## 2026-10-04 本次发行的明确约定

用户指定本次直接使用 `0.1.0.<提交编号>`，不再执行 Prepare 增量。用户已通过工作目录 `designer_plugin/DSL/pluginInfo.json` 加载并确认功能测试无问题，本次采用该源码目录验收确认。先提交推送，使用 Candidate 从同一提交重建候选包，再核对包内 Python、资源和示例与用户测试目录一致；版本元数据及重建原生模块单独校验。

现有 Release 校验器要求候选安装包的逐项实机记录，不适用于这次用户确认的源码目录验收。此次按用户明确要求，将校验通过的候选包原样归档到标准版本目录，并保存中文 `验收说明.md`、源码文件哈希与自动检查记录；不填造逐项全部通过的 Designer验收.json。后续常规发行仍按上面的完整流程执行。

本次仅重置工作目录的版本元数据；已核对原生源码自测试版本未变、原生二进制哈希与清单一致，保持当前可加载目录有效。候选包仍从提交快照重新编译原生模块。
