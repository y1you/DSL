"""User-facing help data shared by the editor and the help dialog."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EditorFunctionHelp:
    name: str
    signature: str
    description_zh: str
    description_en: str
    example: str


@dataclass(frozen=True)
class DesignerVariableHelp:
    name: str
    accessor: str
    description_zh: str
    description_en: str


EDITOR_FUNCTIONS = (
    EditorFunctionHelp("get_bool", 'get_bool("name") -> bool', "读取布尔类型的函数图输入。", "Reads a boolean graph input.", 'bool enabled = get_bool("enabled");'),
    EditorFunctionHelp("get_int", 'get_int("name") -> int', "读取整数类型的函数图输入。", "Reads an integer graph input.", 'int index = get_int("index");'),
    EditorFunctionHelp("get_int2", 'get_int2("name") -> int2', "读取 int2 类型的函数图输入。", "Reads an int2 graph input.", 'int2 value = get_int2("value");'),
    EditorFunctionHelp("get_int3", 'get_int3("name") -> int3', "读取 int3 类型的函数图输入。", "Reads an int3 graph input.", 'int3 value = get_int3("value");'),
    EditorFunctionHelp("get_int4", 'get_int4("name") -> int4', "读取 int4 类型的函数图输入。", "Reads an int4 graph input.", 'int4 value = get_int4("value");'),
    EditorFunctionHelp("get_float", 'get_float("name") -> float', "读取浮点类型的函数图输入。", "Reads a float graph input.", 'float strength = get_float("strength");'),
    EditorFunctionHelp("get_float2", 'get_float2("name") -> float2', "读取 float2 输入；$pos 在 Pixel processor 和 FX-Map 内部节点函数中可用。", "Reads a float2 input; $pos is available in Pixel processor and internal FX-Map node functions.", 'float2 uv = get_float2("$pos");'),
    EditorFunctionHelp("get_float3", 'get_float3("name") -> float3', "读取 float3 类型的函数图输入。", "Reads a float3 graph input.", 'float3 direction = get_float3("direction");'),
    EditorFunctionHelp("get_float4", 'get_float4("name") -> float4', "读取 float4 类型的函数图输入。", "Reads a float4 graph input.", 'float4 color = get_float4("color");'),
    EditorFunctionHelp("get_string", 'get_string("name") -> string', "读取字符串类型的函数图输入。", "Reads a string graph input.", 'string mode = get_string("mode");'),
    EditorFunctionHelp("sample_gray", "sample_gray(uv: float2, input_index: int, filtering: int) -> float", "在 Pixel processor、Value processor 或 FX-Map 内部函数中采样灰度输入，返回值范围为 [0, 1]；后两个参数必须是整数字面量。宿主图像输入须实际连接；Agent/MCP 生成的源码须在开头说明每个采样端口。", "Samples a grayscale input in Pixel processor, Value processor, or internal FX-Map functions; the last two arguments must be integer literals. The host image input must be connected; Agent/MCP source must document every sampled slot at the top.", 'float mask = sample_gray(uv, 0, 0);'),
    EditorFunctionHelp("sample_color", "sample_color(uv: float2, input_index: int, filtering: int) -> float4", "在 Pixel processor、Value processor 或 FX-Map 内部函数中采样颜色输入，返回值范围为 [0, 1]；后两个参数必须是整数字面量。宿主图像输入须实际连接；Agent/MCP 生成的源码须在开头说明每个采样端口。", "Samples a color input in Pixel processor, Value processor, or internal FX-Map functions; the last two arguments must be integer literals. The host image input must be connected; Agent/MCP source must document every sampled slot at the top.", 'float4 color = sample_color(uv, 0, 0);'),
    EditorFunctionHelp("decode_snorm", "decode_snorm(value: float | float2 | float3 | float4) -> same type", "将 float 标量或向量从 [0, 1] 转换为 [-1, 1]，并保持维度。", "Converts a float scalar or vector from [0, 1] to [-1, 1] without changing dimension.", 'float3 normal = decode_snorm(color.xyz);'),
    EditorFunctionHelp("dot", "dot(left: intN | floatN, right: same type) -> int | float", "计算相同基础类型和维度的 int2-int4 或 float2-float4 点积。", "Returns the dot product of two vectors with the same base type and dimension.", 'float amount = dot(left, right);'),
    EditorFunctionHelp("abs", "abs(value: floatN) -> same type", "逐分量返回绝对值，支持 float 标量和向量。", "Returns the component-wise absolute value of a float scalar or vector.", 'float3 positive = abs(direction);'),
    EditorFunctionHelp("min", "min(left: floatN, right: same type) -> same type", "逐分量返回两个浮点值中的较小值。", "Returns the component-wise minimum of two float values.", 'float3 lower = min(left, right);'),
    EditorFunctionHelp("max", "max(left: floatN, right: same type) -> same type", "逐分量返回两个浮点值中的较大值。", "Returns the component-wise maximum of two float values.", 'float3 upper = max(left, right);'),
    EditorFunctionHelp("clamp", "clamp(value: floatN, minimum: same type, maximum: same type) -> same type", "逐个分量将值限制在最小值和最大值之间；向量会展开为标量节点。", "Clamps each component between a minimum and maximum; vectors are lowered through scalar nodes.", 'float3 bounded = clamp(value, float3(0.0), float3(1.0));'),
    EditorFunctionHelp("saturate", "saturate(value: floatN) -> same type", "逐个分量将浮点值限制到 [0, 1]；不会创建原生 saturate 节点。", "Clamps each component to [0, 1] without requiring a native saturate node.", 'float3 color = saturate(value);'),
    EditorFunctionHelp("lerp", "lerp(left: floatN, right: same type, factor: float) -> same type", "按标量因子在两个同类型浮点值之间线性插值。", "Linearly interpolates between two same-type float values using a scalar factor.", 'float3 blend = lerp(source, target, amount);'),
    EditorFunctionHelp("pow", "pow(value: floatN, exponent: same type) -> same type", "逐分量执行幂运算。", "Raises each component to the corresponding exponent.", 'float3 shaped = pow(value, float3(2.0));'),
    EditorFunctionHelp("pow2", "pow2(value: floatN) -> same type", "逐分量计算 2 的 value 次方。", "Returns 2 raised to each input component.", 'float3 powers = pow2(value);'),
    EditorFunctionHelp("sqrt", "sqrt(value: floatN) -> same type", "逐分量计算平方根。", "Returns the component-wise square root.", 'float3 length = sqrt(squared);'),
    EditorFunctionHelp("rsqrt", "rsqrt(value: floatN) -> same type", "逐分量使用 1 / sqrt(value) 计算平方根的倒数。", "Computes the reciprocal square root component-wise as 1 / sqrt(value).", 'float3 inverse = rsqrt(squared);'),
    EditorFunctionHelp("floor", "floor(value: floatN) -> same type", "逐分量向下取整。", "Rounds each component down to the nearest integer.", 'float3 cell = floor(position);'),
    EditorFunctionHelp("ceil", "ceil(value: floatN) -> same type", "逐分量向上取整。", "Rounds each component up to the nearest integer.", 'float3 next = ceil(position);'),
    EditorFunctionHelp("frac", "frac(value: floatN) -> same type", "逐分量使用 value - floor(value) 返回小数部分，值域为 [0, 1)。", "Returns value - floor(value) component-wise in [0, 1).", 'float3 local = frac(position);'),
    EditorFunctionHelp("sign", "sign(value: floatN) -> same type", "逐分量返回 -1、0 或 1；编译器展开为比较和条件节点。", "Returns -1, 0, or 1 per component using comparisons and conditionals.", 'float3 direction = sign(value);'),
    EditorFunctionHelp("step", "step(edge: floatN, value: same type) -> same type", "逐分量判断 value 是否达到 edge，返回 0 或 1。", "Returns 0 below edge and 1 otherwise, component-wise.", 'float3 mask = step(float3(0.5), value);'),
    EditorFunctionHelp("smoothstep", "smoothstep(minimum: floatN, maximum: same type, value: same type) -> same type", "逐分量执行限制到 [0, 1] 后的三次平滑插值。", "Performs clamped cubic interpolation component-wise.", 'float3 mask = smoothstep(float3(0.0), float3(1.0), value);'),
    EditorFunctionHelp("length", "length(value: float2 | float3 | float4) -> float", "使用 dot 和 sqrt 计算向量长度。", "Returns vector length using dot and sqrt.", 'float magnitude = length(direction);'),
    EditorFunctionHelp("distance", "distance(left: floatN, right: same type) -> float", "使用 length(left - right) 计算同维向量距离。", "Returns the distance between equal-size vectors.", 'float separation = distance(left, right);'),
    EditorFunctionHelp("normalize", "normalize(value: float2 | float3 | float4) -> same type", "使用 value * rsqrt(dot(value, value)) 归一化向量。", "Normalizes a vector using value * rsqrt(dot(value, value)).", 'float3 normal = normalize(direction);'),
    EditorFunctionHelp("cross", "cross(left: float3, right: float3) -> float3", "将 float3 叉积展开为逐分量乘法和减法。", "Expands a float3 cross product into scalar multiplication and subtraction.", 'float3 perpendicular = cross(left, right);'),
    EditorFunctionHelp("reflect", "reflect(incident: floatN, normal: same type) -> same type", "计算 incident - 2 * dot(normal, incident) * normal。", "Returns incident - 2 * dot(normal, incident) * normal.", 'float3 reflected = reflect(incident, normal);'),
    EditorFunctionHelp("radians", "radians(value: floatN) -> same type", "逐分量将角度转换为弧度。", "Converts degrees to radians component-wise.", 'float angle = radians(180.0);'),
    EditorFunctionHelp("degrees", "degrees(value: floatN) -> same type", "逐分量将弧度转换为角度。", "Converts radians to degrees component-wise.", 'float angle = degrees(3.14159265);'),
    EditorFunctionHelp("rcp", "rcp(value: floatN) -> same type", "逐分量计算 1 / value。", "Returns 1 / value component-wise.", 'float3 inverse = rcp(value);'),
    EditorFunctionHelp("mad", "mad(left: floatN, right: same type, addend: same type) -> same type", "逐分量计算 left * right + addend。", "Returns left * right + addend component-wise.", 'float3 result = mad(left, right, addend);'),
    EditorFunctionHelp("sin", "sin(value: floatN) -> same type", "逐分量计算弧度值的正弦。", "Returns the sine of each input component in radians.", 'float3 wave = sin(value);'),
    EditorFunctionHelp("cos", "cos(value: floatN) -> same type", "逐分量计算弧度值的余弦。", "Returns the cosine of each input component in radians.", 'float3 wave = cos(value);'),
    EditorFunctionHelp("tan", "tan(value: floatN) -> same type", "逐分量计算弧度值的正切。", "Returns the tangent of each input component in radians.", 'float3 slope = tan(value);'),
    EditorFunctionHelp("exp", "exp(value: floatN) -> same type", "逐分量计算 e 的 value 次方。", "Returns e raised to each input component.", 'float3 growth = exp(value);'),
    EditorFunctionHelp("log", "log(value: floatN) -> same type", "逐分量计算自然对数。", "Returns the natural logarithm of each input component.", 'float3 natural = log(value);'),
    EditorFunctionHelp("log2", "log2(value: floatN) -> same type", "逐分量计算以 2 为底的对数。", "Returns the base-2 logarithm of each input component.", 'float3 levels = log2(value);'),
    EditorFunctionHelp("atan2", "atan2(vector: float2) -> float", "返回二维向量相对水平轴的弧度角；Designer 端口为单个 float2。", "Returns the float2 vector angle from the horizontal in radians.", 'float angle = atan2(float2(1.0, 1.0));'),
    EditorFunctionHelp("cartesian", "cartesian(rho: float, theta: float) -> float2", "将极坐标距离和弧度角转换为笛卡尔坐标。", "Converts polar distance and angle in radians to Cartesian coordinates.", 'float2 position = cartesian(1.0, 0.5);'),
    EditorFunctionHelp("rand", "rand(maximum: float) -> float", "返回 0 到 maximum 之间的随机值。", "Returns a random value between zero and maximum.", 'float noise = rand(1.0);'),
    EditorFunctionHelp("set", 'set(value: T, name: string literal) -> T', "创建或更新命名上下文变量，并返回写入值；名称必须是非空字符串字面量。", "Creates or updates a named context variable and returns the stored value; name must be a non-empty string literal.", 'float stored = set(0.75, "counter");'),
    EditorFunctionHelp("isdefined", 'isdefined(name: string literal) -> bool', "检查当前上下文是否存在命名变量；名称必须是非空字符串字面量。", "Checks whether a named variable exists in the current context; name must be a non-empty string literal.", 'bool exists = isdefined("counter");'),
    EditorFunctionHelp("sequence", "sequence(first: any, last: T) -> T", "保证先计算 first，再计算并返回 last；两个分支可以是不同类型。", "Evaluates first before last, then returns last; the branches may use different types.", 'float result = sequence(set(0.0, "counter"), get_float("counter"));'),
    EditorFunctionHelp("while", "while(init: T, exit_condition: bool, loop_body: T, max_iterations: int literal) -> T", "先执行 init，再循环计算退出条件和循环体；init 与 loop_body 类型必须一致，最大迭代次数必须是整数字面量，-1 表示禁用上限。", "Runs init once, then evaluates the exit condition and loop body; init and loop_body must match, and max_iterations is an integer literal where -1 disables the limit.", 'float result = while(initialized, counter >= 4.0, incremented, 32);'),
    EditorFunctionHelp("to_float", "to_float(value: int) -> float", "将 int 显式转换为 float。", "Explicitly converts int to float.", 'float value = to_float(index);'),
    EditorFunctionHelp("to_float2", "to_float2(value: int2) -> float2", "将 int2 显式转换为 float2。", "Explicitly converts int2 to float2.", 'float2 value = to_float2(indices);'),
    EditorFunctionHelp("to_float3", "to_float3(value: int3) -> float3", "将 int3 显式转换为 float3。", "Explicitly converts int3 to float3.", 'float3 value = to_float3(weights);'),
    EditorFunctionHelp("to_float4", "to_float4(value: int4) -> float4", "将 int4 显式转换为 float4。", "Explicitly converts int4 to float4.", 'float4 value = to_float4(values);'),
)

EDITOR_FUNCTION_NAMES = tuple(item.name for item in EDITOR_FUNCTIONS)
EDITOR_FUNCTION_HELP = {
    item.name: f"{item.signature}\n{item.description_en}" for item in EDITOR_FUNCTIONS
}
EDITOR_FUNCTION_HELP_ZH = {item.name: item.description_zh for item in EDITOR_FUNCTIONS}

DSL_TYPES = (
    ("bool", "布尔值", "Boolean value"),
    ("int", "整数标量", "Integer scalar"),
    ("int2 / int3 / int4", "整数向量", "Integer vectors"),
    ("float", "浮点标量", "Floating-point scalar"),
    ("float2 / float3 / float4", "浮点向量", "Floating-point vectors"),
    ("float2x2 / float3x3 / float4x4", "编译期矩阵容器", "Compile-time matrix containers"),
    ("string", "字符串", "String value"),
)

DESIGNER_VARIABLES = (
    "$time", "$pos", "$sizelog2", "$size", "$physicalsize",
    "$normalformat", "$tiling", "$pixelratio", "$uvtile",
)

DESIGNER_VARIABLE_HELP = (
    DesignerVariableHelp("$time", 'get_float("$time")', "时间内置输入；通过 get_float 读取。", "Built-in time input; read it with get_float."),
    DesignerVariableHelp("$pos", 'get_float2("$pos")', "在 Pixel processor 与 FX-Map 内部节点函数中可用；通过 get_float2 读取。", "Available in Pixel processor and internal FX-Map node functions; read with get_float2."),
    DesignerVariableHelp("$sizelog2", 'get_float("$sizelog2")', "以 log2 表示的尺寸输入；通过 get_float 读取。", "Size expressed as log2; read with get_float."),
    DesignerVariableHelp("$size", 'get_float2("$size")', "尺寸输入；通常通过 get_float2 读取。", "Size input; usually read with get_float2."),
    DesignerVariableHelp("$physicalsize", 'get_float2("$physicalsize")', "物理尺寸输入；通常通过 get_float2 读取。", "Physical size input; usually read with get_float2."),
    DesignerVariableHelp("$normalformat", 'get_float("$normalformat")', "法线格式输入；通过 get_float 读取。", "Normal format input; read with get_float."),
    DesignerVariableHelp("$tiling", 'get_float("$tiling")', "平铺设置输入；通过 get_float 读取。", "Tiling setting; read with get_float."),
    DesignerVariableHelp("$pixelratio", 'get_float("$pixelratio")', "像素比例输入；通过 get_float 读取。", "Pixel ratio input; read with get_float."),
    DesignerVariableHelp("$uvtile", 'get_float2("$uvtile")', "UV tile 输入；通常通过 get_float2 读取。", "UV tile input; usually read with get_float2."),
)

EXAMPLE_TITLES = {
    "constant": ("常量输出", "Constant output"),
    "sample_color": ("颜色采样", "Color sample"),
    "mask_strength": ("灰度遮罩与强度", "Grayscale mask with strength"),
    "normal_decode": ("法线解码", "Normal decode"),
    "vector_math": ("向量运算", "Vector arithmetic"),
    "math_functions": ("HLSL 常用计算函数", "Common HLSL math functions"),
    "expanded_math": ("编译器展开数学函数", "Compiler-expanded math functions"),
    "scalar_multiplication": ("标量乘向量", "Scalar multiplication"),
    "swizzle": ("Swizzle 分量选择", "Swizzle"),
    "vector_zero_fill": ("向量补零", "Vector zero fill"),
    "vector_conversion": ("整数向量转换", "Vector conversion"),
    "matrix_transform": ("编译期矩阵变换", "Compile-time matrix transform"),
    "full_node_coverage": ("完整节点覆盖", "Full node coverage"),
    "set_value": ("写入命名变量", "Set named variable"),
    "isdefined": ("检测命名变量", "Check named variable"),
    "sequence": ("顺序求值", "Sequence evaluation"),
    "while_loop": ("While 循环", "While loop"),
    "invalid_output": ("非法输出示例", "Invalid output"),
}


def load_examples() -> dict[str, str]:
    examples_dir = Path(__file__).with_name("examples")
    result: dict[str, str] = {}
    for path in sorted(examples_dir.glob("*.dsl")):
        result[path.stem] = path.read_text(encoding="utf-8")
    return result
