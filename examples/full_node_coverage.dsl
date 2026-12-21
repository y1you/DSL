// Agent texture slots: 0=encoded normal, 1=grayscale selector
// Input 0: connect=encoded color normal texture; purpose=sample_color supplies normal XYZ; notes=channels should be in [0,1].
// Input 1: connect=grayscale selector mask; purpose=sample_gray chooses the tint branch; notes=values should be in [0,1].
// Parameter strength: scales the selected color; provide a float graph input, typically 0.0-1.0.
// Parameter enabled: enables the tint branch; provide a bool graph input.
// Full node coverage: exercises every Graph IR kind in one graph.

float2 uv = get_float2("$pos");
float strength = get_float("strength");
bool enabled = get_bool("enabled");

float4 tex = sample_color(uv, 0, 0);
float gray = sample_gray(uv, 1, 0);

float3 tint = float3(0.2, 0.4, 0.6);
float4 padded = float4(tint);
float3 swizzled = tex.xzy;

int a = 2;
float3 converted = float3(a, 2, 3);
float3x3 basis = float3x3(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0);
float3 transformed = basis * converted;

float3 normal = decode_snorm(tex.xyz);

bool high = gray > 0.5;
bool low = gray <= 0.25;
bool same = strength == 1.0;
bool diff = strength != 0.0;
bool less = gray < 0.75;
bool geq = gray >= 0.1;
bool combined = (high || low) && enabled && !same && diff && less && geq;

float arithmetic = gray + 0.1 - 0.05 * 2.0 / 4.0 % 0.3;
float negated = -gray;
float branch = combined ? 1.0 : 0.0;

float3 scaled = tint * strength;
float3 mixed = transformed + normal + swizzled * (arithmetic + negated);

return float4(scaled * 0.5 + mixed * 0.5, branch + padded.w);
