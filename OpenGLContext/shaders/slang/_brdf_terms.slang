// The BRDF terms of _brdf_inc.glsl that the shaders share: GGX with Smith's correlated visibility and Schlick's Fresnel, the
// Charlie distribution and the Estevez-Kulla visibility of KHR_materials_sheen, and the anisotropic
// GGX terms of KHR_materials_anisotropy.  `alpha` is the squared perceptual roughness, except where a
// function says it takes the roughness itself.  The module that includes this file defines `PI`.
#ifndef OGLC_BRDF_TERMS
#define OGLC_BRDF_TERMS

float d_ggx(float n_dot_h, float alpha) {
    float a2 = alpha * alpha;
    float d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    return a2 / max(PI * d * d, 1e-7);
}

float v_smith_ggx_correlated(float n_dot_v, float n_dot_l, float alpha) {
    float a2 = alpha * alpha;
    float ggx_v = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);
    float ggx_l = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);
    return 0.5 / max(ggx_v + ggx_l, 1e-5);
}

float3 f_schlick(float cos_theta, float3 f0, float f90) {
    return f0 + (float3(f90) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

float d_charlie(float sheen_roughness, float n_dot_h) {
    float r = max(sheen_roughness, 0.000001);
    float alpha_g = r * r;
    float inv_r = 1.0 / alpha_g;
    float sin2h = max(1.0 - n_dot_h * n_dot_h, 0.0078125);
    return (2.0 + inv_r) * pow(sin2h, inv_r * 0.5) / (2.0 * PI);
}

float lambda_sheen_helper(float x, float alpha_g) {
    float one_minus_alpha_sq = (1.0 - alpha_g) * (1.0 - alpha_g);
    float a = lerp(21.5473, 25.3245, one_minus_alpha_sq);
    float b = lerp(3.82987, 3.32435, one_minus_alpha_sq);
    float c = lerp(0.19823, 0.16801, one_minus_alpha_sq);
    float d = lerp(-1.97760, -1.27393, one_minus_alpha_sq);
    float e = lerp(-4.32054, -4.85967, one_minus_alpha_sq);
    return a / (1.0 + b * pow(x, c)) + d * x + e;
}

float lambda_sheen(float cos_theta, float alpha_g) {
    if (abs(cos_theta) < 0.5) {
        return exp(lambda_sheen_helper(cos_theta, alpha_g));
    }
    return exp(2.0 * lambda_sheen_helper(0.5, alpha_g) - lambda_sheen_helper(1.0 - cos_theta, alpha_g));
}

float v_sheen(float n_dot_l, float n_dot_v, float sheen_roughness) {
    float r = max(sheen_roughness, 0.000001);
    float alpha_g = r * r;
    return clamp(1.0 / ((1.0 + lambda_sheen(n_dot_v, alpha_g) + lambda_sheen(n_dot_l, alpha_g))
                        * (4.0 * n_dot_v * n_dot_l)), 0.0, 1.0);
}

// GGX with a roughness `at` along the anisotropy tangent and `ab` along its bitangent.
float d_ggx_anisotropic(float n_dot_h, float t_dot_h, float b_dot_h, float at, float ab) {
    float a2 = at * ab;
    float3 f = float3(ab * t_dot_h, at * b_dot_h, a2 * n_dot_h);
    float w2 = a2 / max(dot(f, f), 1e-9);
    return a2 * w2 * w2 / PI;
}

float v_ggx_anisotropic(float n_dot_l, float n_dot_v, float t_dot_v, float b_dot_v, float t_dot_l, float b_dot_l,
                        float at, float ab) {
    float ggx_v = n_dot_l * length(float3(at * t_dot_v, ab * b_dot_v, n_dot_v));
    float ggx_l = n_dot_v * length(float3(at * t_dot_l, ab * b_dot_l, n_dot_l));
    return clamp(0.5 / max(ggx_v + ggx_l, 1e-5), 0.0, 1.0);
}

#endif
