// Agent texture slots: 0=encoded normal
// Input 0: connect=encoded color normal texture; purpose=sample_color provides normal XYZ; notes=channels are expected in [0,1] and decoded once to [-1,1].
float2 uv = get_float2("$pos");
float4 encoded = sample_color(uv, 0, 0);
float3 normal = decode_snorm(encoded.xyz);
return float4(normal, 1.0);
