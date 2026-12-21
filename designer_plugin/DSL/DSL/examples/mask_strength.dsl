// Agent texture slots: 0=grayscale mask
// Input 0: connect=grayscale mask image; purpose=sample_gray controls output brightness; notes=mask values should be in [0,1].
// Parameter strength: scales the sampled mask; supply a float graph input, typically 0.0-1.0.
float2 uv = get_float2("$pos");
float mask = sample_gray(uv, 0, 0);
float strength = get_float("strength");
return mask * strength;
