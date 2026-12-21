# DSL Examples

The installable plugin includes the loadable `.dsl` files under
`designer_plugin/DSL/DSL/examples/`. The repository copies under `examples/`
are the source-of-truth fixtures used by host-side tests and documentation.
The plugin Help window reads the packaged files, so examples remain available
after installation.

## Full node coverage

`examples/full_node_coverage.dsl` exercises every generated node kind in one
compilation: inputs, both samplers, constants (including vector folding and
zero fill), swizzles, all thirteen binary operators, unary `!` and `-`, the
ternary `ifelse`, scalar multiplication, integer-to-float conversion, the
compile-time `float3x3` matrix expansion into `dot` nodes, `decode_snorm`, and
a `float4` output. It expects `strength` (float) and `enabled` (bool) graph
inputs and reports `DSL9010` plus `DSL9020` info diagnostics.

## Constant output

```hlsl
float value = 0.5;
return value;
```

## Color sample

```hlsl
// Agent texture slots: 0=base color
// Input 0: connect=color texture to copy; purpose=sample_color reads the output color; notes=UV comes from $pos and the input must be connected.
float2 uv = get_float2("$pos");
float4 color = sample_color(uv, 0, 0);
return color;
```

## Grayscale mask with strength

```hlsl
// Agent texture slots: 0=grayscale mask
// Input 0: connect=grayscale mask image; purpose=sample_gray controls output brightness; notes=mask values should be in [0,1].
// Parameter strength: scales the sampled mask; supply a float graph input, typically 0.0-1.0.
float2 uv = get_float2("$pos");
float mask = sample_gray(uv, 0, 0);
float strength = get_float("strength");
return mask * strength;
```

## Normal decode

```hlsl
// Agent texture slots: 0=encoded normal
// Input 0: connect=encoded color normal texture; purpose=sample_color provides normal XYZ; notes=channels are expected in [0,1] and decoded once to [-1,1].
float2 uv = get_float2("$pos");
float4 encoded = sample_color(uv, 0, 0);
float3 normal = decode_snorm(encoded.xyz);
return float4(normal, 1.0);
```

## Vector composition and integer conversion

```hlsl
int3 weights = int3(1, 2, 3);
float3 direction = float3(0.0, 0.5, 1.0);
float3 scaled = direction * weights;
return float4(scaled, 1.0);
```

Integer literals supplied directly to a float constructor are treated as float
constants. A declared `int` value is converted explicitly:

```hlsl
int a = 2;
float3 color = float3(a, 2, 3);
return float4(color, 1.0);
```

## Vector arithmetic and scalar multiplication

```hlsl
float3 color = float3(0.2, 0.4, 0.6);
float strength = get_float("strength");
float3 scaled = strength * color;
return float4(scaled, 1.0);
```

Both scalar/vector operand orders are accepted. The generated graph always
uses Designer's vector-first scalar multiplication node.

## Common HLSL math functions

`examples/math_functions.dsl` validates the common calculation helpers exposed
by the editor: `saturate`, `max`, `sqrt`, `pow`, `lerp`, and `clamp`.

```hlsl
// Agent texture slots: 0=source color
// Input 0: connect=color texture to transform; purpose=sample_color supplies RGB and alpha; notes=RGB is expected in [0,1].
float2 uv = get_float2("$pos");
float4 sampled = sample_color(uv, 0, 0);
float3 color = saturate(sampled.rgb);
float3 lifted = max(color, float3(0.05));
float3 softened = sqrt(lifted);
float3 shaped = pow(softened, float3(1.2));
float3 blended = lerp(color, shaped, 0.5);
float3 bounded = clamp(blended, float3(0.0), float3(1.0));
return float4(bounded, sampled.a);
```

The unary helpers `abs`, `sqrt`, `rsqrt`, `floor`, `ceil`, and `frac` accept
float scalars or vectors. Unsupported vector intrinsics are expanded into
scalar Designer nodes: `clamp` uses `max(min(value, maximum), minimum)`,
`saturate` uses the equivalent `[0, 1]` clamp, `rsqrt` uses `1 / sqrt(value)`,
and `frac` uses `value - floor(value)`. `min` and `max` require matching float
types. `lerp` expands to `left + (right - left) * factor` and does not create a
composite `lerp` function-package node.

## Compiler-expanded math functions

`examples/expanded_math.dsl` validates helpers that are expanded by the Rust
compiler instead of being created as composite function-package nodes:
`sign`, `step`, `smoothstep`, `length`, `distance`, `normalize`, `cross`,
`reflect`, `radians`, `rcp`, and `mad`.

```hlsl
float3 axis_x = float3(1.0, 0.0, 0.0);
float3 axis_y = float3(0.0, 1.0, 0.0);
float3 perpendicular = cross(axis_x, axis_y);
float3 normal = normalize(float3(3.0, 4.0, 0.0));
float separation = distance(axis_x, axis_y);
float mask = smoothstep(0.0, 2.0, separation);
float angle = radians(180.0);
float factor = rcp(angle);
float3 result = mad(perpendicular, float3(mask), normal * factor);
return float4(result, 1.0);
```

The compiler expands these calls into arithmetic, comparisons, conditionals,
dot products, scalar multiplication, swizzles, and vector composition. The
final Graph IR does not contain `sign`, `step`, `smoothstep`, `length`,
`distance`, `normalize`, `cross`, `reflect`, `radians`, `degrees`, `rcp`, or
`mad` function nodes.

## Swizzle

```hlsl
float4 color = float4(0.2, 0.4, 0.6, 1.0);
float3 repeated = color.xxx;
return float4(repeated, color.a);
```

Repeated components are represented by an actual Designer Swizzle node.

## Compile-time matrix transform

```hlsl
float3x3 basis = float3x3(
    1.0, 0.0, 0.0,
    0.0, 1.0, 0.0,
    0.0, 0.0, 1.0
);
float3 value = basis * float3(1.0, 2.0, 3.0);
return float4(value, 1.0);
```

The compiler expands this into three `dot` nodes and a vector compose.

## Vector zero fill

```hlsl
float3 rgb = float3(0.2, 0.4, 0.6);
float4 color = float4(rgb);
return color;
```

The missing fourth component is explicitly generated as `0.0` in the function
graph; it never depends on an unspecified Designer port default.

Sampling inputs are design-time constants. Keep `input_index` and `filtering`
literal integer values; use graph inputs for runtime values such as strength.
Dynamic sampling configuration is rejected with `DSL1315` before any Designer
nodes are created.

## 命名变量与控制流

以下示例也包含在插件帮助窗口中，可直接加载编译。

- `examples/set_value.dsl`：生成 `Set` 节点，把 `0.75` 写入
  `dsl_set_demo`，并返回相同数值。
- `examples/isdefined.dsl`：用 `Sequence` 保证先执行 `Set`，再用
  `Is defined` 检查变量；存在时返回 `1.0`。
- `examples/sequence.dsl`：先写入 `dsl_sequence_demo`，再读取该变量；
  预期输出 `0.25`。
- `examples/while_loop.dsl`：初始化计数器为 0，每轮加 1，在计数器达到
  4 时退出；最大迭代次数为 32，预期输出 `4.0`。

接口形式如下：

```hlsl
T set(T value, "name");
bool isdefined("name");
T sequence(any first, T last);
T while(T init, bool exit_condition, T loop_body, int max_iterations);
```

`set` 和 `isdefined` 的名称必须是非空字符串字面量。`while` 的最后一个参数必须是
整数字面量；使用 `-1` 可以关闭 Designer 的隐式迭代上限。`while` 的初始化值和
循环体必须是同一类型。连接到退出条件和循环体分支的节点不应被其他分支复用。

## Node limit

A single compilation is limited to 4096 Graph IR nodes. Programs exceeding the
limit are rejected with `DSL1501` before any Designer node is created, so the
existing function graph stays untouched. You can reproduce it with a generated
program, for example 4097 scalar declarations followed by a `return`:

```text
# generated source: 4097 statements "float v0 = 0.0;" ... plus "return v4096;"
DSL1501: Graph IR exceeds the maximum supported node count (4096).
```

The same guard applies to matrix expansions; each expanded `dot` row counts
toward the limit.

## Host output compatibility

The host graph decides which return types it accepts. This program is valid DSL,
but a host that does not accept `float3` will reject it during Designer lowering:

```hlsl
float3 rgb = float3(0.2, 0.4, 0.6);
return rgb;
```

Choose a host that accepts `float3`, or use `return float4(rgb, 1.0);`.
