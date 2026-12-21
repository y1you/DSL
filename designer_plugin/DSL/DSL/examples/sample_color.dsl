// Agent texture slots: 0=base color
// Input 0: connect=color texture to copy; purpose=sample_color reads the output color; notes=UV comes from $pos and the input must be connected.
float2 uv = get_float2("$pos");
float4 color = sample_color(uv, 0, 0);
return color;
