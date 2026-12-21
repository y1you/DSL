#dsl 0.1
float3 color = float3(0.2, 0.4, 0.6);
float strength = get_float("strength");
float3 scaled = strength * color;
return float4(scaled, 1.0);
