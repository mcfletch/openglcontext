// X3D's Phong lighting (19775-1, 17.2.2.5): _phong_inc.glsl, for the lit surfaces (_lit_x3d.slang) and the particles.
#ifndef OGLC_PHONG
#define OGLC_PHONG
#include "_light.slang"

// X3D's 1 / max(c0 + c1 d + c2 d^2, floor); nothing past a light's radius is lit.
float x3d_attenuation(Light light, float distance_to) {
    if (light.kind.z > 0.0 && distance_to > light.kind.z) return 0.0;
    float3 a = light.attenuation.xyz;
    return 1.0 / max(a.x + a.y * distance_to + a.z * distance_to * distance_to, max(light.kind.w, 1e-4));
}

// X3D's spot cone: a linear ramp in the cosine from the cut-off angle to the beam width.
float x3d_spot_effect(Light light, float3 to_light) {
    float cos_angle = dot(-to_light, normalize(light.direction.xyz));
    float cutoff = cos(light.spot.y);
    float beam = cos(light.spot.x);
    if (cos_angle < cutoff) return 0.0;
    if (cos_angle > beam) return 1.0;
    return (cos_angle - cutoff) / (beam - cutoff);
}

// The ambient, diffuse and specular light one light gives the fragment at `eye`, times its shadow factor.
float3 phong_light(Light light, float3 normal, float3 view, float3 eye, float3 diffuse,
                   float3 ambient_material, float3 specular_material, float shininess, float shadow) {
    float3 to_light;
    float attenuation = 1.0;
    if (int(light.kind.x + 0.5) == 1) {
        to_light = normalize(-light.direction.xyz);
    } else {
        float3 offset = light.position.xyz - eye;
        float dist = length(offset);
        to_light = offset / max(dist, 1e-4);
        attenuation = x3d_attenuation(light, dist);
        if (int(light.kind.x + 0.5) == 3) attenuation = attenuation * x3d_spot_effect(light, to_light);
    }
    if (attenuation <= 0.0) return float3(0.0);
    float3 color = light.color.rgb * light.kind.y;
    float3 ambient = light.color.rgb * light.color.w * ambient_material;
    float3 diffuse_light = diffuse * color * max(dot(normal, to_light), 0.0);
    float3 half_vector = to_light + view;
    float n_dot_h = 0.0;
    if (dot(half_vector, half_vector) > 1e-12) n_dot_h = max(dot(normal, normalize(half_vector)), 0.0);
    float highlight = 1.0;
    if (shininess > 0.0) highlight = pow(n_dot_h, shininess * 128.0);
    return shadow * attenuation * (ambient + diffuse_light + specular_material * color * highlight);
}

#endif
