# DSL Built-in Functions

### `get_bool`

`get_bool(name: string) -> bool`

Reads a boolean function-graph input.

Designer node: `sbs::function::get_bool`.

Designer inputs: `__constant__: string`.

### `get_int`

`get_int(name: string) -> int`

Reads an integer function-graph input.

Designer node: `sbs::function::get_integer1`.

Designer inputs: `__constant__: string`.

### `get_int2`

`get_int2(name: string) -> int2`

Reads an integer-vector function-graph input.

Designer node: `sbs::function::get_integer2`.

Designer inputs: `__constant__: string`.

### `get_int3`

`get_int3(name: string) -> int3`

Reads an integer-vector function-graph input.

Designer node: `sbs::function::get_integer3`.

Designer inputs: `__constant__: string`.

### `get_int4`

`get_int4(name: string) -> int4`

Reads an integer-vector function-graph input.

Designer node: `sbs::function::get_integer4`.

Designer inputs: `__constant__: string`.

### `get_float`

`get_float(name: string) -> float`

Reads a floating-point function-graph input.

Designer node: `sbs::function::get_float1`.

Designer inputs: `__constant__: string`.

### `get_float2`

`get_float2(name: string) -> float2`

Reads a float2 input; use $pos for pixel coordinates.

Designer node: `sbs::function::get_float2`.

Designer inputs: `__constant__: string`.

### `get_float3`

`get_float3(name: string) -> float3`

Reads a float3 function-graph input.

Designer node: `sbs::function::get_float3`.

Designer inputs: `__constant__: string`.

### `get_float4`

`get_float4(name: string) -> float4`

Reads a float4 function-graph input.

Designer node: `sbs::function::get_float4`.

Designer inputs: `__constant__: string`.

### `get_string`

`get_string(name: string) -> string`

Reads a string function-graph input.

Designer node: `sbs::function::get_string`.

Designer inputs: `__constant__: string`.

### `sample_gray`

`sample_gray(uv: float2, input_index: int, filtering: int) -> float`

Samples a grayscale input in the [0, 1] range.

Designer node: `sbs::function::samplelum`.

Designer inputs: `a: float2`, `input: constant int`, `filtering: constant int`.

Value range: [0, 1].

### `sample_color`

`sample_color(uv: float2, input_index: int, filtering: int) -> float4`

Samples a color input in the [0, 1] range.

Designer node: `sbs::function::samplecol`.

Designer inputs: `a: float2`, `input: constant int`, `filtering: constant int`.

Value range: [0, 1].

### `decode_snorm`

`decode_snorm(value: floatN) -> same type`

Converts [0, 1] values to [-1, 1].

Designer inputs: `a: floatN`.

Value range: [-1, 1].

### `dot`

`dot(left: numericN, right: same type) -> numeric`

Returns the dot product of equally sized vectors.

Designer node: `sbs::function::dot`.

Designer inputs: `a: numericN`, `b: same type`.

### `abs`

`abs(value: floatN) -> same type`

Returns the absolute value of a float scalar or vector.

Designer node: `sbs::function::abs`.

Designer inputs: `a: floatN`.

### `min`

`min(left: floatN, right: same type) -> same type`

Returns the component-wise minimum of two float values.

Designer node: `sbs::function::min`.

Designer inputs: `a: floatN`, `b: same type`.

### `max`

`max(left: floatN, right: same type) -> same type`

Returns the component-wise maximum of two float values.

Designer node: `sbs::function::max`.

Designer inputs: `a: floatN`, `b: same type`.

### `clamp`

`clamp(value: floatN, minimum: same type, maximum: same type) -> same type`

Expands component-wise to min and max operations.

Designer inputs: `value: floatN`, `minimum: same type`, `maximum: same type`.

### `saturate`

`saturate(value: floatN) -> same type`

Expands component-wise to clamp values to the [0, 1] range.

Designer inputs: `value: floatN`.

Value range: [0, 1].

### `lerp`

`lerp(left: floatN, right: same type, factor: float) -> same type`

Expands to left + (right - left) * factor.

Designer inputs: `left: floatN`, `right: same type`, `factor: float`.

### `pow`

`pow(value: floatN, exponent: same type) -> same type`

Raises each component to the corresponding exponent.

Designer node: `sbs::function::pow`.

Designer inputs: `a: floatN`, `b: same type`.

### `pow2`

`pow2(value: floatN) -> same type`

Returns 2 raised to each input component.

Designer node: `sbs::function::pow2`.

Designer inputs: `a: floatN`.

### `sqrt`

`sqrt(value: floatN) -> same type`

Returns the square root component-wise.

Designer node: `sbs::function::sqrt`.

Designer inputs: `a: floatN`.

### `rsqrt`

`rsqrt(value: floatN) -> same type`

Expands component-wise to 1 / sqrt(value).

Designer inputs: `value: floatN`.

### `floor`

`floor(value: floatN) -> same type`

Rounds each component down to the nearest integer.

Designer node: `sbs::function::floor`.

Designer inputs: `a: floatN`.

### `ceil`

`ceil(value: floatN) -> same type`

Rounds each component up to the nearest integer.

Designer node: `sbs::function::ceil`.

Designer inputs: `a: floatN`.

### `frac`

`frac(value: floatN) -> same type`

Expands component-wise to value - floor(value).

Designer inputs: `value: floatN`.

Value range: [0, 1).

### `sign`

`sign(value: floatN) -> same type`

Returns -1, 0, or 1 for each component.

Designer inputs: `value: floatN`.

Value range: [-1, 1].

### `step`

`step(edge: floatN, value: same type) -> same type`

Returns 0 below the edge and 1 otherwise, component-wise.

Designer inputs: `edge: floatN`, `value: same type`.

Value range: {0, 1}.

### `smoothstep`

`smoothstep(minimum: floatN, maximum: same type, value: same type) -> same type`

Returns a clamped cubic interpolation component-wise.

Designer inputs: `minimum: floatN`, `maximum: same type`, `value: same type`.

Value range: [0, 1].

### `length`

`length(value: float2 | float3 | float4) -> float`

Returns the Euclidean vector length using dot and sqrt.

Designer inputs: `value: floatN`.

Value range: [0, +inf).

### `distance`

`distance(left: floatN, right: same type) -> float`

Returns the Euclidean distance between equal-size vectors.

Designer inputs: `left: floatN`, `right: same type`.

Value range: [0, +inf).

### `normalize`

`normalize(value: float2 | float3 | float4) -> same type`

Returns value * rsqrt(dot(value, value)).

Designer inputs: `value: floatN`.

### `cross`

`cross(left: float3, right: float3) -> float3`

Returns the cross product expanded into scalar operations.

Designer inputs: `left: float3`, `right: float3`.

### `reflect`

`reflect(incident: floatN, normal: same type) -> same type`

Returns incident - 2 * dot(normal, incident) * normal.

Designer inputs: `incident: floatN`, `normal: same type`.

### `radians`

`radians(value: floatN) -> same type`

Converts degrees to radians component-wise.

Designer inputs: `value: floatN`.

### `degrees`

`degrees(value: floatN) -> same type`

Converts radians to degrees component-wise.

Designer inputs: `value: floatN`.

### `rcp`

`rcp(value: floatN) -> same type`

Returns 1 / value component-wise.

Designer inputs: `value: floatN`.

### `mad`

`mad(left: floatN, right: same type, addend: same type) -> same type`

Returns left * right + addend component-wise.

Designer inputs: `left: floatN`, `right: same type`, `addend: same type`.

### `sin`

`sin(value: floatN) -> same type`

Returns the sine of each input component in radians.

Designer node: `sbs::function::sin`.

Designer inputs: `a: floatN`.

### `cos`

`cos(value: floatN) -> same type`

Returns the cosine of each input component in radians.

Designer node: `sbs::function::cos`.

Designer inputs: `a: floatN`.

### `tan`

`tan(value: floatN) -> same type`

Returns the tangent of each input component in radians.

Designer node: `sbs::function::tan`.

Designer inputs: `a: floatN`.

### `exp`

`exp(value: floatN) -> same type`

Returns e raised to each input component.

Designer node: `sbs::function::exp`.

Designer inputs: `a: floatN`.

### `log`

`log(value: floatN) -> same type`

Returns the natural logarithm of each input component.

Designer node: `sbs::function::log`.

Designer inputs: `a: floatN`.

### `log2`

`log2(value: floatN) -> same type`

Returns the base-2 logarithm of each input component.

Designer node: `sbs::function::log2`.

Designer inputs: `a: floatN`.

### `atan2`

`atan2(vector: float2) -> float`

Returns the vector angle from the horizontal in radians.

Designer node: `sbs::function::atan2`.

Designer inputs: `a: float2`.

### `cartesian`

`cartesian(rho: float, theta: float) -> float2`

Converts polar distance and angle in radians to Cartesian coordinates.

Designer node: `sbs::function::cartesian`.

Designer inputs: `rho: float`, `theta: float`.

### `rand`

`rand(maximum: float) -> float`

Returns a random value between zero and the input value.

Designer node: `sbs::function::rand`.

Designer inputs: `a: float`.

### `set`

`set(value: T, name: string) -> T`

Stores a value in a named Designer context variable and returns that value.

Designer node: `sbs::function::set`.

Designer inputs: `value: T`, `__constant__: literal string`.

### `isdefined`

`isdefined(name: string) -> bool`

Checks whether a named variable exists in the current Designer context.

Designer node: `sbs::function::isdefined`.

Designer inputs: `__constant__: literal string`.

### `sequence`

`sequence(first: any, last: T) -> T`

Evaluates first before last, then returns the last value.

Designer node: `sbs::function::sequence`.

Designer inputs: `seqin: any`, `seqlast: T`.

### `while`

`while(init: T, exit_condition: bool, loop_body: T, max_iterations: int) -> T`

Runs init once, then evaluates the exit condition and loop body until exit.

Designer node: `sbs::function::while`.

Designer inputs: `init: T`, `cond: bool`, `loop: T`, `__constant__: literal int`.

### `to_float`

`to_float(value: int) -> float`

Converts an integer scalar to float.

Designer node: `sbs::function::tofloat`.

Designer inputs: `a: int`.

### `to_float2`

`to_float2(value: int2) -> float2`

Converts an integer vector to float2.

Designer node: `sbs::function::tofloat2`.

Designer inputs: `a: int2`.

### `to_float3`

`to_float3(value: int3) -> float3`

Converts an integer vector to float3.

Designer node: `sbs::function::tofloat3`.

Designer inputs: `a: int3`.

### `to_float4`

`to_float4(value: int4) -> float4`

Converts an integer vector to float4.

Designer node: `sbs::function::tofloat4`.

Designer inputs: `a: int4`.
