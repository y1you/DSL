int3 weights = int3(1, 2, 3);
float3 direction = float3(0.0, 0.5, 1.0);
float3 scaled = direction * weights;
return float4(scaled, 1.0);
