// Agent texture slots: 0=encoded normal, 1=grayscale selector
// Input 0: connect=encoded color normal texture; purpose=sample_color supplies normal XYZ; notes=channels should be in [0,1].
// Input 1: connect=grayscale selector mask; purpose=sample_gray chooses the tint branch; notes=values should be in [0,1].
// Parameter strength: scales the selected color; provide a float graph input, typically 0.0-1.0.
// Parameter enabled: enables the tint branch; provide a bool graph input.
float2 uv = get_float2("$pos");
float strength = get_float("strength");
bool enabled = get_bool("enabled");
float4 tex = sample_color(uv, 0, 0);
float gray = sample_gray(uv, 1, 0);
float3 tint = float3(0.2, 0.4, 0.6);
float3 normal = decode_snorm(tex.xyz);
bool use_tint = gray > 0.5 && enabled;
float3 result = use_tint ? tint * strength : normal;
return float4(result, 1.0);
