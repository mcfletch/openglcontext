// The metallic/roughness terms of a light on the surface: GGX/Smith/Schlick, the spot cone, the thin film of
// KHR_materials_iridescence and the diffusion profile of KHR_materials_volume_scatter.
#ifndef OGLC_LIT_BRDF
#define OGLC_LIT_BRDF
#include "_lit_frame.slang"
#include "_brdf_terms.slang"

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

float spot_attenuation(Light light, float3 to_light) {
    float3 spot_direction = normalize(light.direction.xyz);
    float cos_a = dot(-to_light, spot_direction);
    float cutoff = cos(light.spot.y);
    float beam = cos(light.spot.x);
    float t = clamp((cos_a - cutoff) / max(beam - cutoff, 1e-4), 0.0, 1.0);
    return t * t;
}

// --- KHR_materials_iridescence: thin-film interference, the Khronos reference as pbr.frag has it ---

// Each row of this is a column of the matrix pbr.frag writes row by row, which XYZ multiplies from the left.
static const float3x3 XYZ_TO_REC709 = float3x3(
    3.2404542, -0.9692660, 0.0556434,
    -1.5371385, 1.8760108, -0.2040259,
    -0.4985314, 0.0415560, 1.0572252);

// The reflectance at normal incidence of an interface from index `i` to index `t`.
float3 ir_f0_from_ior(float3 t, float i) {
    float3 r = (t - float3(i)) / (t + float3(i));
    return r * r;
}

float3 ir_schlick(float3 f0, float vh) {
    return f0 + (float3(1.0) - f0) * pow(1.0 - vh, 5.0);
}

float3 ir_sensitivity(float opd, float3 shift) {
    float phase = 2.0 * PI * opd * 1.0e-9;
    float3 val = float3(5.4856e-13, 4.4201e-13, 5.2481e-13);
    float3 pos = float3(1.6810e+06, 1.7953e+06, 2.2084e+06);
    float3 variance = float3(4.3278e+09, 9.3046e+09, 6.6121e+09);
    float3 xyz = val * sqrt(2.0 * PI * variance) * cos(pos * phase + shift) * exp(-variance * phase * phase);
    xyz.x = xyz.x + 9.7470e-14 * sqrt(2.0 * PI * 4.5282e+09) * cos(2.2399e+06 * phase + shift.x) * exp(-4.5282e+09 * phase * phase);
    xyz = xyz / 1.0685e-7;
    return mul(xyz, XYZ_TO_REC709);
}

// The F0 that a Schlick Fresnel evaluated at `cos_theta` to `f` comes from (f90 of 1).
float3 schlick_to_f0(float3 f, float cos_theta) {
    float x = clamp(1.0 - cos_theta, 0.0, 1.0);
    float x5 = clamp(pow(x, 5.0), 0.0, 0.9999);
    return (f - float3(x5)) / (1.0 - x5);
}

float3 eval_iridescence(float outside_ior, float eta2, float cos_theta1, float thickness, float3 base_f0) {
    float film_ior = lerp(outside_ior, eta2, smoothstep(0.0, 0.03, thickness));
    float ratio = outside_ior / film_ior;
    float sin_theta2_sq = ratio * ratio * (1.0 - cos_theta1 * cos_theta1);
    float cos_theta2_sq = 1.0 - sin_theta2_sq;
    if (cos_theta2_sq < 0.0) return float3(1.0);
    float cos_theta2 = sqrt(cos_theta2_sq);

    float r0 = ir_f0_from_ior(float3(film_ior), outside_ior).x;
    float r12 = ir_schlick(float3(r0), cos_theta1).x;
    float t121 = 1.0 - r12;
    float phi12 = 0.0;
    if (film_ior < outside_ior) phi12 = PI;
    float phi21 = PI - phi12;

    float3 f0 = clamp(base_f0, float3(0.0), float3(0.9999));
    float3 root = sqrt(f0);
    float3 base_ior = (float3(1.0) + root) / (float3(1.0) - root);
    float3 r1 = ir_f0_from_ior(base_ior, film_ior);
    float3 r23 = ir_schlick(r1, cos_theta2);
    float3 phi23 = select(base_ior < float3(film_ior), float3(PI), float3(0.0));

    float opd = 2.0 * film_ior * thickness * cos_theta2;
    float3 phi = float3(phi21) + phi23;

    float3 r123 = clamp(float3(r12) * r23, float3(1e-5), float3(0.9999));
    float3 root123 = sqrt(r123);
    float3 rs = (t121 * t121) * r23 / (float3(1.0) - r123);

    float3 intensity = float3(r12) + rs;
    float3 cm = rs - float3(t121);
    for (int m = 1; m <= 2; m++) {
        cm = cm * root123;
        float3 sm = 2.0 * ir_sensitivity(float(m) * opd, float(m) * phi);
        intensity = intensity + cm * sm;
    }
    return max(intensity, float3(0.0));
}

// --- KHR_materials_volume_scatter (pbr.frag's subsurfaceLight) ---

float3 burley_setup(float3 radius) {
    float3 a = float3(1.0) - float3(0.8);
    float3 s = float3(1.9) - float3(1.0) + 3.5 * (a * a);
    return 0.25 * INV_PI * radius / s;
}

float3 burley_eval(float3 d, float r) {
    float3 third = exp(-r / (3.0 * d));
    return (third * third * third + third) / (4.0 * d);
}

// The share of light scattered once rather than many times, for a multiscatter colour.
float3 multi_to_single_scatter(float3 multiscatter) {
    float3 s = float3(4.09712) + 4.20863 * multiscatter
             - sqrt(float3(9.59217) + (float3(41.6808) + 17.7126 * multiscatter) * multiscatter);
    return float3(1.0) - s * s;
}

#endif
