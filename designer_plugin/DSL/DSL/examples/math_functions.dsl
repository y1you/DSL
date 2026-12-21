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
