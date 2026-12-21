float3x3 basis = float3x3(
    1.0, 0.0, 0.0,
    0.0, 1.0, 0.0,
    0.0, 0.0, 1.0
);
float3 value = basis * float3(1.0, 2.0, 3.0);
return float4(value, 1.0);
