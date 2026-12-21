# DSL Language Reference

DSL is a small, statically typed language for Substance 3D Designer function
graphs. A program contains typed declarations followed by one `return`.

## Minimal program

```hlsl
float value = 0.5;
return value;
```

Supported types are `bool`, `int`, `int2`, `int3`, `int4`, `float`, `float2`,
`float3`, `float4`, `float2x2`, `float3x3`, `float4x4`, and `string`. Declarations are explicit; values are not
implicitly expanded between unrelated dimensions.

## Inputs and built-ins

Use `get_bool`, `get_int`, `get_int2`, `get_int3`, `get_int4`, `get_float`,
`get_float2`, `get_float3`, `get_float4`, or `get_string` with a string name.
Designer built-in variables are available through `get_float`/`get_float2` and
use these names: `$time`, `$pos`, `$sizelog2`, `$size`, `$physicalsize`,
`$normalformat`, `$tiling`, `$pixelratio`, and `$uvtile`.

```hlsl
float2 uv = get_float2("$pos");
float gain = get_float("strength");
```

`$pos` 在 Pixel processor 和 FX-Map 内部节点函数（包括 Quadrant、Iterate、Switch）中可用。FX-Map 外部参数函数、
Value processor 和独立 Function Graph 不提供 `$pos`。编辑器“读取到的输入”按当前宿主路径只读显示。

## Sampling and value ranges

`sample_gray(uv, input_index, filtering)` returns `float`; `sample_color(...)`
returns `float4`. The index and filtering arguments must be integer constants.
采样节点可用于 Pixel processor、Value processor、FX-Map 内部节点函数；FX-Map 外部参数函数
和独立 Function Graph 不提供采样节点。Value processor 可采样但不提供 `$pos`，需自行生成坐标。
Texture samples, colors, and masks are `[0, 1]` by default. Convert explicitly
when signed data is needed:

```hlsl
float3 normal = decode_snorm(color.xyz);
```

`decode_snorm` applies `value * 2 - 1` and preserves the value dimension.

Agent/MCP 生成含采样的源码时，第一行必须以 `// Agent texture slots: N=role` 列出所有采样槽；代码前还须为每个槽位写 `// Input N: connect=所需图像; purpose=用途; notes=范围、色彩空间或假设`。这只是连接说明，不能证明宿主输入已连接。新增或修改可调参数时，在声明附近用 `// Parameter 名称: 用途、建议范围或单位、调节效果` 说明。

## Expressions

Arithmetic, comparison, and logical operators require compatible types.
Same-type vector operations produce ordinary graph nodes. A `floatN * float`
operation produces scalar multiplication; both operand orders are accepted and
normalized by the compiler. Integer vectors are explicitly converted with
`to_float`, `to_float2`, `to_float3`, or `to_float4` when required.

Ternary expressions use Designer's `If...Else` function node. The condition
must be `bool`, and both branches must have compatible types:

```hlsl
bool enabled = get_bool("enabled");
float value = enabled ? 1.0 : 0.0;
return value;
```

HLSL-style constructors and swizzles are supported:

```hlsl
float3 rgb = color.rgb;
float4 result = float4(rgb, 1.0);
```

`.xyzw` and `.rgba` map to the same components. Repeated components such as
`.xxx` generate a real Swizzle node. A vector constructor concatenates inputs
from left to right, truncating excess components and zero-filling missing ones.

## Compile-time matrix macros

`float2x2`, `float3x3`, and `float4x4` are compile-time containers only. Their
constructors require row-major float scalar elements. Multiplication by a
same-width `floatN` vector expands into one `dot` node per matrix row and then
a vector compose; no native Designer matrix node is created.

```hlsl
float3x3 basis = float3x3(
    1.0, 0.0, 0.0,
    0.0, 1.0, 0.0,
    0.0, 0.0, 1.0
);
float3 value = basis * float3(1.0, 2.0, 3.0);
return float4(value, 1.0);
```

The matrix dimensions must match the vector dimension. Matrix-matrix
multiplication and runtime matrix inputs are intentionally not supported.

## Output and diagnostics

The returned expression may use any supported non-matrix DSL value type. The
current Designer host decides whether the type can be set as its final output.
Diagnostics include a stable error code, severity, line, column, message, and
suggestion. Common codes include `DSL1001` (empty source), `DSL1201` (invalid
statement), `DSL1304` (invalid built-in arguments), and `DSL9001` (native compiler
not installed). `DSL9010` is an informational diagnostic showing how many explicit
integer-to-float conversion nodes were inserted.
`DSL1315` rejects dynamic sampling index or filtering values, and `DSL9011` is
a warning that a very large graph will receive a bounded stable grid layout.
`DSL1501` rejects a Graph IR larger than 4096 nodes before Designer nodes are
created. Matrix expansion contributes its generated `dot` and vector nodes to
this same limit.

命名上下文变量和控制流通过 `set`、`isdefined`、`sequence` 与 `while` 内建函数表达。
变量名以及 `while` 的最大迭代次数必须写成字面量，因为它们对应 Designer 节点的
不可连接属性。指针、动态数组、通用赋值语句和原生矩阵节点仍不在当前语言范围内。
