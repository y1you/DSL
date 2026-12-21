#dsl 0.1
float4 color = float4(0.2, 0.4, 0.6, 1.0);
float3 repeated = color.xxx;
return float4(repeated, color.a);
