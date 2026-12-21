> 历史设计归档（2026-10-03 整理）。下文保留原始计划与勾选记录，不表示当前公开包已实现或已验收，也不再作为后续会话的直接实现指令。当前入口见 [文档索引](../README.md)。

# DSL：Substance Designer 函数图代码编辑器

## 1. 文档目的

本文档是 DSL 插件的开发计划书和功能说明书，供后续会话直接读取并据此实现。

DSL 的目标是：在 Adobe Substance 3D Designer 中提供一个 IDE 风格的代码编辑器，使用接近 HLSL 的语法编写函数图代码，并将代码安全地编译为 Substance Designer 函数图节点。

参考项目：`igor-elovikov/sd-sex`

本项目名称：`DSL`

目标运行环境：

- Adobe Substance 3D Designer
- Windows 优先
- 当前本机 Designer 内置 Python 3.13、PySide6

## 2. 状态符号

所有计划项和功能项都必须使用以下状态符号：

- `[ ]` 未制作
- `[~]` 已制作，待验证
- `[x]` 已制作并验证

只有完成实际实现并通过对应测试后，才能将 `[ ]` 或 `[~]` 改为 `[x]`。

## 3. 总体开发计划

### 阶段一：项目骨架

- [x] 创建 Designer Python 插件目录结构
- [x] 创建 `pluginInfo.json`
- [x] 使用 PySide6 建立插件入口
- [x] 注册 Designer 函数图视图回调
- [x] 在函数图工具栏添加 DSL 按钮
- [x] 创建基础编辑器窗口
- [x] 验证插件能够被 Designer 加载

### 阶段二：DSL 词法和语法

- [x] 实现 DSL Lexer
- [x] 实现 DSL Parser
- [x] 实现 AST 数据结构
- [x] 实现类型声明和变量声明
- [x] 实现函数调用
- [x] 实现 `return`
- [x] 实现算术表达式
- [x] 实现比较表达式
- [x] 实现逻辑表达式
- [x] 实现三元表达式
- [x] 实现向量分量访问
- [x] 实现向量构造器
- [x] 实现清晰的行号和列号错误信息

### 阶段三：类型系统和语义分析

- [x] 支持 `bool`
- [x] 支持 `int`
- [x] 支持 `int2`、`int3`、`int4`
- [x] 支持 `float`
- [x] 支持 `float2`、`float3`、`float4`
- [x] 支持 `string`
- [x] 实现向量维度检查
- [x] 实现整数和浮点类型检查
- [x] 实现同类型运算检查
- [x] 实现标量与向量运算检查
- [x] 实现 `intN` 到 `floatN` 的转换检查
- [x] 实现最终输出类型检查
- [x] 实现未定义变量检查
- [x] 实现未使用变量警告

### 阶段四：Graph IR 和 Designer 后端

- [x] 创建独立的 Graph IR
- [x] 实现常量节点
- [x] 实现变量输入节点
- [x] 实现普通算术节点
- [x] 实现 `scalar multiplication` 节点
- [x] 实现 Swizzle 节点
- [x] 实现 Vector 重组节点
- [x] 实现类型转换节点
- [x] 实现采样节点
- [x] 实现函数节点映射
- [x] 实现 `return` 到输出节点的映射
- [x] 实现矩阵宏展开
- [x] 实现节点位置生成和自动排列
- [x] 实现旧节点安全删除和重新编译

### 阶段五：IDE 编辑器

- [x] 行号显示
- [x] 当前行高亮
- [x] HLSL 风格语法高亮
- [x] 自动缩进
- [x] Tab 空格设置
- [x] 括号匹配
- [x] 撤销和重做
- [x] 查找和替换
- [x] 代码折叠
- [x] 自动补全
- [x] 函数签名提示
- [x] 悬停类型提示
- [x] 错误和警告下划线
- [x] 错误列表面板
- [x] 编译快捷键
- [x] 代码格式化
- [x] 生成节点数量预览
- [x] 生成 Graph 预览

### 阶段六：持久化、文档和打包

- [x] 将 DSL 源码保存到函数图专用 Frame
- [x] 打开函数图时恢复 DSL 源码
- [x] 处理多个 Frame 和唯一源码 Frame
- [x] 保存编辑器窗口尺寸和位置
- [x] 创建 DSL 语言文档
- [x] 创建 DSL 示例
- [x] 创建 `dsl-plugin-development` Skill
- [x] 创建插件安装说明
- [x] 创建测试报告模板
- [x] 生成可安装插件包
- [~] 在本机 Designer 中完成冒烟测试

## 4. DSL 语言规范

### 4.1 基本示例

```hlsl
float strength = get_float("strength");
float2 uv = get_float2("$pos");
float4 color = sample_color(uv, 0, 0);

float3 rgb = color.xyz * strength;
return float4(rgb, color.x);
```

### 4.2 类型

DSL 支持以下类型：

```text
bool
int
int2
int3
int4
float
float2
float3
float4
string
```

第一版不将 `float2x2`、`float3x3`、`float4x4` 作为 Designer 原生节点类型。矩阵可以作为 DSL 或编译器内部的组合类型，最终必须展开为标量、向量和普通函数图节点。

### 4.3 变量声明

变量必须显式声明类型：

```hlsl
float value = 1.0;
float3 color = float3(1.0, 0.0, 0.0);
int index = 0;
bool enabled = true;
string name = "value";
```

向量常量使用 HLSL 风格构造器：

```hlsl
float3 strength = float3(1.0, 1.0, 1.0);
```

### 4.4 输入函数

```hlsl
float value = get_float("value");
float2 value2 = get_float2("$value2");
float3 value3 = get_float3("$value3");
float4 value4 = get_float4("$value4");

int index = get_int("index");
int2 index2 = get_int2("$index2");
int3 index3 = get_int3("$index3");
int4 index4 = get_int4("$index4");

bool enabled = get_bool("enabled");
string name = get_string("name");
```

实际生成的节点由 Designer 后端映射到对应的 `get_*` 函数节点。

### 4.5 纹理采样

```hlsl
float gray = sample_gray(uv, 0, 0);
float4 color = sample_color(uv, 0, 0);
```

参数约定：

```text
sample_gray(uv, input_index, filtering)
sample_color(uv, input_index, filtering)
```

默认纹理采样值域为 `[0, 1]`。编译器不得自动将采样结果转换为 `[-1, 1]`。

需要有符号数据时必须显式转换：

```hlsl
float3 normal = color.xyz * 2.0 - 1.0;
```

或使用明确的辅助函数：

```hlsl
float3 normal = decode_snorm(color.xyz);
```

Agent system prompt 必须强调：颜色、灰度、遮罩默认使用 `[0, 1]`；法线和方向数据只有在明确声明后才使用 `[-1, 1]`。

### 4.6 输出

最终设置为 Designer 输出节点的表达式必须与当前宿主图允许的输出类型匹配。DSL
编译器不在未知宿主上下文中预先限制为固定类型；Designer 后端负责最终验证。

合法：

```hlsl
float result = sample_gray(uv, 0, 0);
return result;
```

```hlsl
float4 result = sample_color(uv, 0, 0);
return result;
```

如果宿主不接受当前返回类型，Designer 后端会拒绝输出赋值。编译器不得自动猜测
`float2` 或 `float3` 的补充分量。

### 4.7 向量分量访问

首选 `.xyzw`：

```hlsl
float3 a = color.xyz;
float2 b = color.xy;
float value = color.x;
```

同时支持 `.rgba`：

```hlsl
float3 a = color.rgb;
float2 b = color.rg;
float value = color.r;
```

映射规则：

```text
x = r
y = g
z = b
w = a
```

重复分量必须生成实际的 Swizzle 节点：

```hlsl
float3 a = color.xxx;
float3 b = color.rrr;
```

两者都生成：

```text
SwizzleFloat3(color, x, x, x)
```

限制：

- `[ ]` 未实现混合 `.xyzw` 和 `.rgba` 的访问
- `[ ]` 未实现向量分量左值赋值，例如 `color.x = value`
- `[ ]` 未实现数组索引

### 4.8 普通运算

两边类型完全相同的表达式使用普通运算节点：

```hlsl
float result = a * b;
float3 result = a + b;
float4 result = a / b;

int result = a * b;
int3 result = a + b;
```

适用范围：

- `+`
- `-`
- `*`
- `/`
- `%`
- 比较运算
- 逻辑运算

相同类型包括相同的基础类型和相同的向量维度，例如 `float3` 与 `float3`、`int4` 与 `int4`。

### 4.9 Scalar Multiplication

`scalar multiplication` 支持：

```text
float2 * float
float3 * float
float4 * float
```

向量必须位于左侧：

```hlsl
float v = 1.0;
float3 strength = float3(1.0, 1.0, 1.0);
float3 result = strength * v;
```

编译器可生成：

```text
strength(float3) + v(float)
    → ScalarMultiplication
```

如果目标节点不可用，允许退化为：

```text
strength.x * v
strength.y * v
strength.z * v
    → Vector3 重组
```

对于：

```hlsl
float3 result = v * strength;
```

编译器可以利用乘法交换律转换为 `strength * v`。

不能把 `float * float` 错误地连接到 Scalar Multiplication，`float * float` 必须使用普通乘法节点。

### 4.10 整数和浮点向量转换

同维度但基础类型不同，必须先转换：

```hlsl
float3 result = a * int_vector;
```

Graph IR 必须生成：

```text
int3
  → ToFloat3
  → float3

float3 * float3
```

转换映射：

```text
int     → ToFloat
int2    → ToFloat2
int3    → ToFloat3
int4    → ToFloat4
```

不能让 Designer 通过隐式连接处理 `intN` 到 `floatN`。

### 4.11 向量重组

Vector 节点只使用 `In` 和 `Last` 两个主要输入，将输入向量按顺序拼接。

```hlsl
float4 result = float4(rgb.xyz, color.x);
```

连接：

```text
In   → rgb.xyz
Last → color.x
```

结果：

```text
(rgb.x, rgb.y, rgb.z, color.x)
```

```hlsl
float4 result = float4(rgb.x, color.xyz);
```

结果：

```text
(rgb.x, color.x, color.y, color.z)
```

```hlsl
float4 result = float4(rgb.xy, color.x);
```

结果：

```text
(rgb.x, rgb.y, color.x, 0)
```

Vector 节点规则：

- 输入按 `In → Last` 顺序拼接
- 超出目标维度的分量剔除
- 不足目标维度的分量补 `0`
- `VectorFloat2/3/4` 使用相同规则
- `VectorInt2/3/4` 使用相同规则
- 尽量保持向量连接，不拆成单独标量

### 4.12 矩阵

矩阵可以作为 DSL 的编译期宏或组合类型，但不能作为 Designer 函数图中的原生矩阵节点。

矩阵运算写入函数图时必须拆解为标量、向量和普通运算节点。

Designer 的 `dot` 要求两边类型完全一致：

```text
dot(float3, float3)       合法
dot(float3, int3)         不合法
dot(float2, float3)       不合法
```

矩阵乘向量需要逐行展开，并保证每次 `dot` 两边类型一致：

```text
matrix.row0 → float3
vector      → float3
dot(row0, vector) → result.x
```

矩阵乘矩阵展开为多个标量乘加表达式，再通过 Vector 节点重组。

### 4.13 不支持的运行时特性

第一版不支持：

- [ ] 任意运行时 `for`
- [ ] 任意运行时 `while`
- [ ] 指针和引用
- [ ] 动态数组
- [ ] 任意 HLSL Shader 阶段语义
- [ ] 运行时矩阵节点
- [ ] 结构体成员的任意动态访问

如果需要循环，应实现为编译期宏展开，生成的节点数量必须在编译前可估算。

## 5. 编译器架构

```text
Source Text
  → Lexer
  → Parser
  → AST
  → Semantic Analysis
  → Type Checking
  → Graph IR
  → Designer Lowering
  → SD Nodes
```

### 5.1 Graph IR 必须包含的节点

- [x] `Constant`
- [x] `Input`
- [x] `Function`
- [x] `BinaryOperation`
- [x] `UnaryOperation`
- [x] `ScalarMultiplication`
- [x] `Swizzle`
- [x] `VectorCompose`
- [x] `ConvertIntToFloat`
- [x] `Sample`
- [x] `Dot`
- [x] `MatrixExpansion`
- [x] `Output`

### 5.2 后端 lowering 顺序

- [x] 将最终输出类型校验交给当前 Designer 宿主
- [x] 解析并规范化 Swizzle
- [x] 检查向量维度
- [x] 插入整数到浮点的转换节点
- [x] 识别同类型普通运算
- [x] 识别向量乘浮点标量
- [x] 规范化 `float * floatN` 的输入方向
- [x] 展开不能直接连接的混合维度运算
- [x] 展开矩阵计算
- [x] 生成 Vector 重组节点
- [x] 生成 Designer 节点和连接
- [x] 清理无输出连接节点
- [x] 自动排列节点

## 6. IDE 功能说明

### 6.1 编辑功能

- [x] 行号
- [x] 当前行高亮
- [x] HLSL 风格配色
- [x] 关键字、类型、函数、变量、数字、字符串和注释高亮
- [x] 自动缩进
- [x] 括号匹配
- [x] 撤销和重做
- [x] 查找和替换
- [x] 代码折叠
- [x] 多行选择
- [x] Tab 转空格

### 6.2 IDE 辅助

- [x] 内置类型补全
- [x] 内置函数补全
- [x] 当前包函数补全
- [x] 输入参数补全
- [x] 函数签名提示
- [x] 类型悬停提示
- [x] 变量悬停提示
- [x] 跳转到定义
- [x] 符号大纲
- [x] 变量重命名
- [x] 编译错误跳转

### 6.3 编译反馈

- [x] 编译按钮
- [x] 编译快捷键
- [x] 实时语法诊断
- [x] 类型错误诊断
- [x] Designer 节点错误诊断
- [x] 错误行和列定位
- [x] 警告面板
- [x] 生成 Graph 预览
- [x] 生成节点数量统计
- [x] 编译日志

## 7. 插件功能说明

- [x] 仅在 `SDSBSFunctionGraph` 函数图中启用 DSL 工具栏
- [x] 在函数图工具栏显示 DSL 按钮
- [x] 打开当前函数图对应的编辑器
- [x] 自动创建源码 Frame
- [x] 从源码 Frame 恢复代码
- [x] 编译前保存源码
- [x] 编译失败时保留原有节点
- [x] 编译成功后更新节点
- [x] 支持重新编译
- [x] 防止误删除非 DSL 节点
- [x] 保存窗口位置和大小
- [x] 支持插件卸载回调

## 8. Skills 计划

### 8.1 `dsl-plugin-development`

- [x] 说明 Designer 插件目录结构
- [x] 说明 PySide6 开发规范
- [x] 说明 Designer Python API
- [x] 说明 Graph View 回调
- [x] 说明工具栏创建
- [x] 说明源码 Frame 持久化
- [x] 说明 Lexer、Parser 和 AST
- [x] 说明 Graph IR
- [x] 说明 Designer lowering 规则
- [x] 说明节点位置和自动排列
- [x] 说明编译失败回滚策略
- [x] 说明单元测试
- [x] 说明 Designer 内测试
- [x] 说明插件打包和安装

## 9. 测试计划

### 9.1 Lexer 和 Parser 测试

- [x] 变量声明
- [x] 类型名称
- [x] 函数调用
- [x] 向量构造
- [x] Swizzle
- [x] 注释
- [x] 字符串
- [x] 运算优先级
- [x] `return`
- [x] 语法错误定位

### 9.2 类型测试

- [x] 相同标量类型运算
- [x] 相同向量类型运算
- [x] `floatN * float`
- [x] `float * floatN`
- [x] `floatN * floatN`
- [x] `intN * intN`
- [x] `floatN` 和 `intN` 转换
- [x] 不同向量维度错误
- [x] 非法输出类型错误
- [x] `dot` 类型不一致错误

### 9.3 Graph lowering 测试

- [x] Scalar Multiplication 输入方向
- [x] Scalar Multiplication 退化路径
- [x] Swizzle `xyz`
- [x] Swizzle `xxx`
- [x] Swizzle `rgb`
- [x] Vector 节点输入拼接
- [x] Vector 节点零填充
- [x] Vector 节点超长截断
- [x] `ToFloatN` 节点插入
- [x] 矩阵展开
- [x] 输出节点生成
- [x] 无输出节点错误

### 9.4 Designer 集成测试

- [x] 插件加载
- [x] 工具栏显示
- [x] 编辑器打开
- [x] 代码保存
- [x] 代码恢复
- [x] 编译成功
- [x] 编译失败不破坏原图
- [x] 节点连接正确
- [x] 节点位置可读
- [x] float 输出正确
- [x] float4 输出正确
- [x] 纹理默认按 `0-1` 处理
- [x] 插件重启后功能正常

## 10. 验收标准

- [x] 能在 Designer 函数图工具栏打开 DSL 编辑器
- [x] 能编写并保存 HLSL 风格 DSL
- [x] 能编译常量、输入、向量、采样和普通运算
- [x] 能正确处理同类型向量运算
- [x] 能正确处理 `floatN * float` 的 Scalar Multiplication
- [x] 能将 `float * floatN` 转换为合法节点方向
- [x] 能正确插入 `ToFloatN` 节点
- [x] 能正确生成重复分量 Swizzle 节点
- [~] 能正确生成 Vector 节点并进行零填充
- [x] 能展开矩阵宏为合法函数图
- [x] 能拒绝非法输出类型
- [x] 能明确报告语法、类型和节点错误
- [x] 编译失败不会破坏当前函数图
- [x] Skills 与实际编译行为一致
- [x] 文档中的示例全部通过验证

## 11. 当前状态

当前仓库已完成核心编辑器、Rust 编译器、Graph IR、Designer lowering、源码 Frame
持久化、后台编译/取消、节点布局、重复编译事务、源码映射、文档/示例和发布包审计。
`[~]` 项仅等待 Designer 现场验收。自动恢复此前按产品决定移除，不应重新加入；
代码签名依赖实际证书与密钥材料。

## 12. 已采纳的工程建议

### 12.1 文件格式和版本

- [x] 使用 `.dsl` 作为 DSL 源码扩展名
- [x] 为不兼容语法变更提供迁移提示
- [ ] 为语言规范保留 feature flag 机制

### 12.2 内置函数注册表

所有内置类型、函数签名、Designer 节点映射、补全内容和文档必须来自同一份注册表。

注册表至少包含：

```text
函数名称
参数类型
返回类型
Designer 节点定义
输入属性映射
输出属性映射
是否支持向量
是否支持标量乘法
值域说明
文档说明
```

- [x] 创建统一内置函数注册表
- [x] 从注册表生成自动补全
- [x] 从注册表生成函数签名提示
- [ ] 从注册表生成类型检查规则
- [x] 从注册表生成 DSL 文档片段
- [x] 为注册表增加一致性测试

### 12.3 编译事务和失败回滚

编译不能先删除旧图再尝试生成新图。建议使用临时 Graph 或可回滚的编译事务：

```text
解析
  → 类型检查
  → Graph IR
  → 节点数量检查
  → 临时图生成
  → 全部成功后替换旧图
```

- [x] 编译前保存当前图状态
- [x] 编译到临时结构
- [x] 编译成功后一次性更新图
- [x] 编译失败时保留旧节点
- [x] 编译失败时保留源码
- [x] 提供重新编译按钮
- [x] 提供取消编译操作

### 12.4 节点数量和性能控制

Swizzle、矩阵展开和编译期循环可能造成节点数量快速增长。

- [x] 编译前估算节点数量
- [x] 设置最大节点数
- [x] 设置最大展开深度
- [ ] 对循环展开次数设置上限
- [x] 超限时显示警告
- [x] 超限时允许用户取消
- [x] 显示实际生成节点数量
- [x] 对大型 Graph 禁用自动排列或改用分批排列

### 12.5 严格类型转换

Designer 不应依赖隐式类型连接。所有 `intN` 到 `floatN` 的转换必须在 Graph IR 中明确表示。

- [x] 默认启用严格类型检查
- [x] 自动插入 `ToFloatN` 时显示诊断信息
- [x] 禁止不同维度之间的自动转换
- [x] 禁止无依据的标量到向量自动扩展
- [x] 提供显式 `to_float`、`to_float2`、`to_float3`、`to_float4`
- [x] 在编辑器中显示隐式插入的转换节点

### 12.6 纹理值域和数据语义

- [x] 默认将纹理采样结果视为 `[0, 1]`
- [x] 不自动执行 `[0, 1]` 到 `[-1, 1]` 转换
- [x] 提供 `decode_snorm` 辅助函数
- [x] 提供颜色、灰度、遮罩和法线示例
- [x] 在 Skills 中明确记录各类数据的默认值域
- [ ] 允许未来增加采样值域标注

### 12.7 矩阵功能分阶段实现

- [x] 第一版不生成 Designer 原生矩阵节点
- [x] 第一版优先完成标量和向量编译
- [x] 矩阵作为编译期宏或组合类型处理
- [x] 矩阵运算统一展开到合法的标量和向量节点
- [x] 矩阵功能单独设置节点数量限制
- [x] 矩阵功能完成独立测试后再加入默认示例

### 12.8 Graph IR 快照测试

每个重要示例都应保留以下测试层级：

```text
DSL 源码
  → AST 快照
  → Graph IR 快照
  → Designer 节点快照
```

- [x] 创建 AST 快照测试
- [x] 创建 Graph IR 快照测试
- [x] 创建 Designer 节点映射测试
- [x] 创建关键连接关系测试
- [x] 创建输出类型测试
- [x] 创建节点数量回归测试
- [x] 在未启动 Designer 时运行纯编译器测试

## 13. 进一步工程建议

### 13.1 编译线程和 Designer API 线程隔离

Lexer、Parser、类型检查和 Graph IR 生成应尽可能在后台线程执行。Designer Graph API 和 Qt UI 操作必须根据 Designer API 的线程要求在主线程执行。

- [x] 后台线程执行纯文本解析
- [x] 后台线程执行类型检查
- [x] 后台线程生成 Graph IR
- [x] 主线程执行 Designer 节点创建
- [x] 主线程执行 UI 更新
- [x] 禁止后台线程直接操作 Designer Graph API
- [x] 编译过程中显示忙碌状态

### 13.2 源码映射

每个 AST、Graph IR 和 Designer 节点都应尽量保留源码位置。

- [x] 保存源文件行号
- [x] 保存源文件列号
- [x] 保存 AST 到 Graph IR 的映射
- [x] 保存 Graph IR 到节点的映射
- [x] 点击错误时跳转到源码位置
- [~] 点击节点时显示对应源码位置
- [x] 宏展开后保留原始源码位置

### 13.3 确定性编译

同一份源码、同一份包环境和同一版本编译器，应尽量生成一致的节点顺序、连接关系和布局。

- [x] 固定 AST 遍历顺序
- [x] 固定变量处理顺序
- [x] 固定节点命名规则
- [x] 固定节点位置计算规则
- [x] 为 Graph IR 节点生成稳定 ID
- [x] 创建重复编译一致性测试

### 13.4 安全边界

DSL 编译器不应将用户源码直接当作 Python 代码执行，也不应默认提供任意文件、进程或网络访问能力。

- [x] 禁止使用 `eval` 执行 DSL 源码
- [x] 禁止使用 `exec` 执行 DSL 源码
- [x] DSL 只能调用注册表中的函数
- [ ] 限制外部文件引用范围
- [ ] 默认关闭任意模板执行
- [ ] 如果未来支持宏，宏必须使用受限语法
- [ ] 对外部文件路径进行包目录校验

### 13.5 诊断系统

错误信息应包含统一错误码、严重级别和修复建议。

建议格式：

```text
DSL1203 [Error] line 8: float3 cannot be connected to float2
Suggestion: use a compatible vector dimension or an explicit conversion.
```

- [x] 定义错误码范围
- [x] 区分 Error、Warning、Info
- [x] 显示行号和列号
- [ ] 显示相关表达式
- [x] 显示修复建议
- [x] 支持错误列表跳转
- [x] 为测试断言错误码

### 13.6 设计时数据和运行时数据分离

Designer 函数图是设计时节点结构，纹理和参数是运行时输入。DSL 文档和类型系统应避免将二者混为一谈。

- [x] 区分常量、图输入和采样结果
- [x] 明确哪些函数参数必须是编译期常量
- [x] 对采样索引和过滤模式执行常量检查
- [x] 对不能连接变量的 Designer 输入给出明确错误
- [x] 在 Skills 中说明设计时和运行时限制

### 13.7 自动保存和恢复

- [x] 显示源码未保存状态
- [x] 编辑器关闭前提示未编译修改
- [x] 自动恢复功能按产品决定移除

### 13.8 Designer 版本兼容层

Designer 的 Python、PySide 和 API 可能随版本变化。建议隔离版本相关代码。

- [x] 创建 Designer API 兼容层
- [ ] 创建 PySide6 兼容导入层
- [x] 记录最低支持 Designer 版本
- [x] 记录已验证 Designer 版本
- [x] 对不支持的 API 给出启动诊断
- [ ] 为不同版本建立最小冒烟测试

### 13.9 保留原始源码和生成结果

- [x] 保存用户原始 DSL 源码
- [x] 保存最后一次成功编译源码
- [x] 保存最后一次生成的 Graph IR
- [x] 提供查看生成结果的界面
- [x] 提供复制生成诊断信息的功能
- [x] 不用生成代码覆盖用户源码

### 13.10 示例驱动开发

每加入一个语言特性，至少同时加入一个可运行示例和一个失败示例。

- [x] 创建基础常量示例
- [x] 创建输入和采样示例
- [x] 创建同类型向量运算示例
- [x] 创建 Scalar Multiplication 示例
- [x] 创建 Swizzle 示例
- [x] 创建 Vector 零填充示例
- [x] 创建整数到浮点转换示例
- [x] 创建非法输出示例
- [x] 创建矩阵展开示例
- [x] 创建节点数量超限示例

## 14. 建议的实现优先级

### P0：必须先完成

- [x] PySide6 插件加载
- [x] 编辑器基本交互
- [x] Lexer、Parser 和 AST
- [x] 类型系统
- [x] Graph IR
- [x] 常量、输入、普通运算
- [x] Scalar Multiplication
- [x] Swizzle
- [x] Vector 重组
- [x] float/float4 输出限制
- [x] 编译失败回滚

### P1：核心可用性

- [x] 自动补全
- [x] 错误列表
- [x] 源码映射
- [x] 线程隔离
- [x] 节点数量预估
- [x] 确定性编译
- [x] AST 和 Graph IR 快照测试
- [ ] 自动保存和恢复（已按产品决定移除，不再实现）

### P2：增强功能

- [x] 矩阵宏
- [x] 代码格式化
- [x] 跳转定义
- [x] 重命名
- [ ] 高级宏系统
- [ ] 值域标注语法
- [ ] Designer 多版本兼容层

## 15. 需求变更流程

- [ ] 任何新增语法先更新本文件
- [ ] 任何 Designer 节点限制先更新本文件
- [ ] 先更新类型和 lowering 规则，再修改实现
- [ ] 新功能必须增加至少一个正向示例
- [ ] 新限制必须增加至少一个失败测试
- [ ] 实现完成后标记 `[~]`
- [ ] 验证通过后标记 `[x]`
- [ ] 发现问题时恢复为 `[~]` 或 `[ ]`

## 16. 已确定的防逆向架构

### 16.1 架构决策

- [x] 已确定采用 Rust 原生编译器
- [x] 已确定内部 Skills 不随发布插件分发
- [x] 已确定本地插件负责 Designer UI 和节点创建
- [x] 已确定本地 Rust 模块负责 DSL 编译和 Graph IR 生成

选定架构：

```text
PySide6 UI
  → Python Designer API 适配层
  → Rust 原生编译器模块
  → Lexer / Parser / Type Check / Graph IR / Designer Lowering
  → Designer 函数图节点
```

### 16.2 Rust 编译器实施任务

- [x] 创建独立 Rust workspace
- [x] 将 Lexer 迁移到 Rust
- [x] 将 Parser 迁移到 Rust
- [x] 将 AST 迁移到 Rust
- [x] 将类型系统迁移到 Rust
- [x] 将语义分析迁移到 Rust
- [x] 将 Graph IR 迁移到 Rust
- [ ] 将 Designer lowering 迁移到 Rust
- [x] 将 Scalar Multiplication 规则迁移到 Rust
- [x] 将 Swizzle 和 Vector 重组规则迁移到 Rust
- [x] 将矩阵展开规则迁移到 Rust
- [x] 将输出类型检查迁移到 Rust
- [x] 将错误码和诊断系统迁移到 Rust
- [x] 生成 Python 3.13 对应的 `.pyd` 模块
- [x] 通过 PyO3 或稳定 C ABI 连接 Python
- [x] 让 Python 层只调用高层编译接口
- [x] 不在 Python 层保留完整编译算法

Python 层建议只暴露：

```text
compile(source, context) -> CompileResult
diagnose(source, context) -> DiagnosticResult
get_language_metadata() -> MetadataResult
```

不暴露内部 AST、Graph IR 结构和 lowering 细节接口。

### 16.3 发布包边界

发布插件可以包含：

- [x] PySide6 UI
- [x] Designer API 适配代码
- [x] Rust 编译器 `.pyd` 模块
- [x] 必要的公开语言元数据
- [x] 公开用户文档
- [ ] 已签名插件清单

发布插件不得包含（由打包审计持续强制）：

- [x] 内部 `SKILL.md`
- [x] `dsl-plugin-development` Skill
- [x] 内部编译器设计文档
- [x] 完整 Graph lowering 说明
- [x] 测试源码和测试数据
- [x] AST 和 Graph IR 调试快照
- [x] 编译器源码映射
- [x] Rust 调试符号
- [x] 开发环境配置

### 16.4 Skills 发布边界

内部 Skills 只用于：

- 私有开发仓库
- Codex/Agent 开发会话
- 内部测试和维护流程

内部 Skills 不进入：

- 插件安装包
- `.sdplugin` 发布包
- 用户项目目录
- Designer 资源目录
- 客户端日志目录

- [x] 将内部 Skills 放在独立私有目录
- [x] 构建脚本禁止复制 Skills 到发布目录
- [x] 发布包扫描并阻止 `SKILL.md`
- [x] 发布包扫描并阻止内部设计文档
- [x] 分离公开用户文档和内部开发文档
- [x] 对发布包执行敏感文件审计

如果未来提供 AI 辅助，只提供公开文档或在线能力接口，不直接发布内部 Skills。

### 16.5 Rust 模块构建保护

- [x] 使用 Release 构建
- [x] 去除调试符号
- [x] 最小化导出符号
- [x] 不导出内部函数名
- [ ] 对原生模块进行代码签名
- [x] 生成构建产物 SHA-256
- [x] 在插件清单中记录模块哈希
- [x] 启动时验证模块完整性
- [x] 检查模块版本和插件版本匹配
- [x] 检查 Python 版本和 ABI 匹配
- [x] 保存构建环境和版本信息

代码签名和完整性校验只能提高篡改成本，不能保证原生模块绝对不可逆向。

### 16.6 防护验收标准

- [x] 发布包中不存在 DSL 编译器 Python 源码
- [x] 发布包中不存在内部 Skills
- [x] 发布包中不存在测试目录
- [x] 发布包中不存在调试符号
- [ ] Rust 模块签名验证成功
- [x] Rust 模块哈希验证成功
- [x] 篡改 Rust 模块后插件拒绝运行
- [x] Rust 编译器单元测试通过
- [ ] Designer 集成测试通过（等待最新批次现场验收）
- [x] 发布包敏感文件扫描通过

### 16.7 实施优先级

- [x] P0：Rust 编译器核心和 Graph IR
- [x] P0：Python 适配层和 Designer 节点创建
- [x] P0：内部 Skills 与发布包分离
- [ ] P1：原生模块代码签名
- [x] P1：模块完整性和发布包审计
- [ ] P2：更强原生模块保护
- [ ] P2：评估将高价值编译逻辑迁移到服务器
