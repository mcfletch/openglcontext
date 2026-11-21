// The BRDF terms of _brdf_inc.glsl that a lit surface and the probe's table share, in WGSL: the
// Charlie distribution and the Estevez-Kulla visibility of KHR_materials_sheen, and the anisotropic
// GGX terms of KHR_materials_anisotropy.  `alpha` is the squared perceptual roughness, except where a
// function says it takes the roughness itself.  The module that includes this file defines `PI`.

fn d_charlie(sheen_roughness: f32, n_dot_h: f32) -> f32 {
    let r = max(sheen_roughness, 0.000001);
    let alpha_g = r * r;
    let inv_r = 1.0 / alpha_g;
    let sin2h = max(1.0 - n_dot_h * n_dot_h, 0.0078125);
    return (2.0 + inv_r) * pow(sin2h, inv_r * 0.5) / (2.0 * PI);
}

fn lambda_sheen_helper(x: f32, alpha_g: f32) -> f32 {
    let one_minus_alpha_sq = (1.0 - alpha_g) * (1.0 - alpha_g);
    let a = mix(21.5473, 25.3245, one_minus_alpha_sq);
    let b = mix(3.82987, 3.32435, one_minus_alpha_sq);
    let c = mix(0.19823, 0.16801, one_minus_alpha_sq);
    let d = mix(-1.97760, -1.27393, one_minus_alpha_sq);
    let e = mix(-4.32054, -4.85967, one_minus_alpha_sq);
    return a / (1.0 + b * pow(x, c)) + d * x + e;
}

fn lambda_sheen(cos_theta: f32, alpha_g: f32) -> f32 {
    if (abs(cos_theta) < 0.5) {
        return exp(lambda_sheen_helper(cos_theta, alpha_g));
    }
    return exp(2.0 * lambda_sheen_helper(0.5, alpha_g) - lambda_sheen_helper(1.0 - cos_theta, alpha_g));
}

fn v_sheen(n_dot_l: f32, n_dot_v: f32, sheen_roughness: f32) -> f32 {
    let r = max(sheen_roughness, 0.000001);
    let alpha_g = r * r;
    return clamp(1.0 / ((1.0 + lambda_sheen(n_dot_v, alpha_g) + lambda_sheen(n_dot_l, alpha_g))
                        * (4.0 * n_dot_v * n_dot_l)), 0.0, 1.0);
}

// GGX with a roughness `at` along the anisotropy tangent and `ab` along its bitangent.
fn d_ggx_anisotropic(n_dot_h: f32, t_dot_h: f32, b_dot_h: f32, at: f32, ab: f32) -> f32 {
    let a2 = at * ab;
    let f = vec3<f32>(ab * t_dot_h, at * b_dot_h, a2 * n_dot_h);
    let w2 = a2 / max(dot(f, f), 1e-9);
    return a2 * w2 * w2 / PI;
}

fn v_ggx_anisotropic(n_dot_l: f32, n_dot_v: f32, t_dot_v: f32, b_dot_v: f32, t_dot_l: f32, b_dot_l: f32,
                     at: f32, ab: f32) -> f32 {
    let ggx_v = n_dot_l * length(vec3<f32>(at * t_dot_v, ab * b_dot_v, n_dot_v));
    let ggx_l = n_dot_v * length(vec3<f32>(at * t_dot_l, ab * b_dot_l, n_dot_l));
    return clamp(0.5 / max(ggx_v + ggx_l, 1e-5), 0.0, 1.0);
}
