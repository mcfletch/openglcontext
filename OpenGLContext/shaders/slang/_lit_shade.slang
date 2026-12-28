// The lit colour of a fragment: the surface's maps, the lights with their shadows, the environment and the material
// extensions, and what the G-buffer pass keeps of them.
#ifndef OGLC_LIT_SHADE
#define OGLC_LIT_SHADE
#include "_lit_frame.slang"
#include "_octahedral.slang"
#include "_lit_vertex.slang"
#include "_lit_colour.slang"
#include "_lit_maps.slang"
#include "_lit_brdf.slang"
#include "_lit_environment.slang"
#include "_lit_streams.slang"
#include "_lit_shadows.slang"
#if RAY_SHADOWS
#include "_lit_glass.slang"
#endif
#include "_lit_x3d.slang"
#include "_lit_scatter.slang"
#include "_weather.slang"

// What `shade` leaves of the surface for the G-buffer pass (passes/gbuffer.py lists the attachments): zero where the fragment returned before
// the lit surface's own shading, which reads as surface class 0.  `g_colour` is the factor that multiplies the irradiance in front of the
// surface in its ambient light, and `g_diffuse` the ambient light the bounce light replaces, with the light a translucent surface takes from
// behind.  `g_diffuse_share` is that light over the part of it the irradiance in front gives, which the bounce light in front is multiplied by,
// or, below nothing, the share of the ambient light that was stored in the scene, which traced bounce light leaves (_bounce_terms.slang).
static float3 g_colour = float3(0.0);
static float2 g_normal = float2(0.0);
static float4 g_surface = float4(0.0);
static float3 g_diffuse = float3(0.0);
static float g_diffuse_share = 1.0;
// The most light from behind a surface the bounce light stands for, as a multiple of the light in front of it, since the error of the bounce
// light in front is multiplied by as much again.
#include "_screen_constants.slang"
static float3 g_specular = float3(0.0);
// The luminance of the environment's irradiance on the surface, in the units of the traced bounce light, which ssgi_apply.slang scales the
// environment's specular light by the bounce light over.
static float g_irradiance = 0.0;
static float3 g_weight = float3(0.0);

// The light a fragment's loop takes at round `k`: its index in the view's lights, the share of the lights it stands for, and the share of its
// diffuse light the fragment gives it.  A round that names no light is not valid.
struct LightSlot {
    bool valid;
    uint index;
    float share;
    float diffuse_share;
};

LightSlot light_slot(
#if RAY_SHADOWS
    bool selecting, BlockSelection block,
#endif
    LightWalk walk, uint k, uint rounds) {
    LightSlot slot;
    slot.valid = k < rounds;
    slot.index = 0u;
    slot.share = 1.0;
    slot.diffuse_share = 1.0;
#if RAY_SHADOWS
    if (selecting && slot.valid) {
        if (k < 32u) {
            slot.valid = (ray_shadows.casting.x & (1u << k)) != 0u;
            slot.index = k;
        } else {
            slot.index = block_light(block, k - 32u, slot.share);
            slot.valid = slot.share > 0.0;
            if ((k - 32u) >= uint(SELECT_TOP)) slot.diffuse_share = 0.0;
        }
        return slot;
    }
#endif
    if (!slot.valid) return slot;
    slot.index = walk_index(walk, k);
    return slot;
}

// The factor the environment's reflection from the direction `r` is scaled by where the probe grid covers `world`: what the grid
// holds from there, and `direct`, against what the environment holds from there.
float3 probe_grid_reflection_scale(float3 world, float3 r, float3 direct) {
    float3 along = probe_grid_coverage(world) > 0.0 ? probe_grid_diffuse(world, r) : float3(0.0);
    return probe_grid_normalisation(world, along, env_irradiance(r), direct);
}

// The lit colour of a fragment of `surface`: a draw's own block, or one instance's record.  In the scatter pass it is the light
// the surface's diffuse transmission takes in with the distance in front of the eye, for the scatter buffer.
float4 shade(VertexOutput input, bool front_face, Object surface, bool scatter_pass) {
    bool front = STREAM != 0u || front_face;
    // The vertex normal on the side the surface is seen from, which its shadows are received on.
    float3 seen_normal = front ? normalize(input.normal) : -normalize(input.normal);
#if RAY_SHADOWS
    if (SHADOW_MASK != 0u && PAST_MASK != 0u) {
        // A fragment the alpha test will discard is not traced for.  It is discarded where it is below, after the derivatives its neighbours
        // read are taken, so the test here only keeps its rays from being traced: it is made for the draws that have no texture chain or hatch
        // to change its answer.
        bool cut_out = false;
        if (surface.flags.w > 0.0 && mapping.layer_count.x == 0u && mapping.hatch.w == 0.0) {
            float cut_alpha = surface.base_color.a;
            if ((uint(surface.params.z + 0.5) & 1u) != 0u) {
                cut_alpha *= map_texel(0u, surface, base_texture, base_sampler, uv_for(0u, input.uv, input.uv1), frame.target_size.z).a;
            }
            if (surface.params.w > 0.5) cut_alpha *= input.color.a;
            cut_out = cut_alpha < surface.flags.w;
        }
        if (!cut_out) trace_own_rays(input.eye, seen_normal);
    }
#endif
    float exposure = frame.display.x;
    uint maps = uint(surface.params.z + 0.5);
    uint flags = uint(mapping.x3d.x + 0.5);
    bool phong = !omitted(OMIT_DOCUMENT) && (flags & 128u) != 0u;
    bool baked_light = (flags & 64u) != 0u;
    bool document = frame.ambient.w > 0.5;
    bool unlit = surface.flags.x > 0.5;
#if TABLE
    // `scope.y` names the row of the draw's maps. A draw of the table is in the scope of every light, and `scope.x` is its place in the table of states.
    uint lights_off = 0u;
    uint state_at = uint(surface.scope.x + 0.5);
#else
    uint lights_off = uint(surface.scope.x + 0.5);
    uint state_at = uint(surface.scope.y + 0.5);
#endif
    environment_scoped_out = surface.scope.z > 0.5;
    // The state is the zero one, which reads as none of its effects, where the pipeline has none of its draws read it.
    DrawState state = {};
    if ((FEATURES & FEATURE_STATE) != 0u) state = draw_states[state_at];
    // The planes of X3D's ClipPlane: a fragment beyond one is where the clip distance of the vertices' interpolation is negative.
    uint plane_count = 0u;
    if ((FEATURES & FEATURE_PLANES) != 0u) plane_count = uint(state.flags.z + 0.5);
    clip_by_planes(state, plane_count, input.local);
    // The zones reaching the draw, weighed where the fragment is in the world.
    if ((FEATURES & FEATURE_MIRRORS) != 0u) mirror_slot = uint(state.grid_ambient.w + 0.5);
    if ((FEATURES & FEATURE_ZONES) != 0u) zone_slot = uint(state.grid_direction.w + 0.5);
    if (zone_slot > 0u) zone_shares(mul(frame.eye_to_world, float4(input.eye, 1.0)).xyz, ibl_mode() > 1.5);
    local_fog_mode = state.flags.x;
    local_fog = state.fog;
    has_fog_depth = state.flags.y > 0.5;
    vertex_fog_depth = input.fog_depth;
    // A document's Material and unlit colours are display values, lit in linear light only where the colour space is.
    bool draw_linear = frame.display.z > 0.5;
    if (phong || (flags & 1024u) != 0u || (unlit && document)) draw_linear = frame.x3d.y > 0.5;
    // The face's own normal, from the eye-space position's derivatives; the window's rows run down, GL's up.  A line's or a point's
    // derivatives span no plane.
    float3 face_normal = STREAM != 0u ? normalize(-input.eye) : normalize(cross(ddy(input.eye), ddx(input.eye)));
    // How much of the sheet a pixel covers, which the ripple's finest trains fade by.
    float footprint = 0.0;
    if ((FEATURES & FEATURE_WAVES) != 0u) footprint = length(fwidth(input.surface));

    // Every map is read here, where the control flow depends on the uniform block alone.
    float4 base_texel = float4(1.0);
    if ((maps & 1u) != 0u) {
        base_texel = map_texel(0u, surface, base_texture, base_sampler, uv_for(0u, input.uv, input.uv1), frame.target_size.z);
    }
    float4 mr_texel = float4(1.0);
    if ((maps & 2u) != 0u) {
        mr_texel = map_texel(1u, surface, metallic_roughness_texture, metallic_roughness_sampler, uv_for(1u, input.uv, input.uv1), frame.target_size.z);
    }
    float3 normal_texel = float3(0.5, 0.5, 1.0);
    if ((maps & 4u) != 0u) {
        normal_texel = map_texel(2u, surface, normal_texture, normal_sampler, uv_for(2u, input.uv, input.uv1), frame.target_size.z).xyz;
    }
    float occlusion = 1.0;
    if ((maps & 8u) != 0u) {
        float occluded = map_texel(3u, surface, occlusion_texture, occlusion_sampler, uv_for(3u, input.uv, input.uv1), frame.target_size.z).r;
        occlusion = 1.0 + surface.flags.y * (occluded - 1.0);
    }
    // Where the vertex colours are baked light, their alpha is how much of the environment still reaches the surface.
    if (baked_light && surface.params.w > 0.5) occlusion = occlusion * input.color.a;
    float3 glow = float3(1.0);
    if ((maps & 16u) != 0u) {
        glow = map_texel(4u, surface, emissive_texture, emissive_sampler, uv_for(4u, input.uv, input.uv1), frame.target_size.z).rgb;
        if (draw_linear) glow = srgb_to_linear(glow);
    }
    float3 baked = float3(0.0);
    float3 light_texel = float3(0.0);
    if ((maps & 32u) != 0u) {
        light_texel = map_texel(5u, surface, light_texture, light_sampler, uv_for(5u, input.uv, input.uv1), frame.target_size.z).rgb;
        baked = light_texel * surface.emissive.w;
    }
    // The extension maps; white where the material has none.
    float4 transmission_texel = ext_texel(EXT_TRANSMISSION, input.uv, input.uv1);
    float4 iridescence_thickness_texel = ext_texel(EXT_IRIDESCENCE_THICKNESS, input.uv, input.uv1);
    float4 clearcoat_texel = ext_texel(EXT_CLEARCOAT, input.uv, input.uv1);
    float4 clearcoat_roughness_texel = ext_texel(EXT_CLEARCOAT_ROUGHNESS, input.uv, input.uv1);
    float4 thickness_texel = ext_texel(EXT_THICKNESS, input.uv, input.uv1);
    float4 anisotropy_texel = ext_texel(EXT_ANISOTROPY, input.uv, input.uv1);
    float4 specular_texel = ext_texel(EXT_SPECULAR, input.uv, input.uv1);
    float4 specular_color_texel = ext_texel(EXT_SPECULAR_COLOR, input.uv, input.uv1);
    float4 sheen_color_texel = ext_texel(EXT_SHEEN_COLOR, input.uv, input.uv1);
    float4 sheen_roughness_texel = ext_texel(EXT_SHEEN_ROUGHNESS, input.uv, input.uv1);
    float4 iridescence_texel = ext_texel(EXT_IRIDESCENCE, input.uv, input.uv1);
    float4 clearcoat_normal_texel = ext_texel(EXT_CLEARCOAT_NORMAL, input.uv, input.uv1);
    float4 translucency_color_texel = ext_texel(EXT_DIFFUSE_TRANSMISSION_COLOR, input.uv, input.uv1);
    float4 translucency_texel = ext_texel(EXT_DIFFUSE_TRANSMISSION, input.uv, input.uv1);
    float4 retroreflection_texel = ext_texel(EXT_RETROREFLECTION, input.uv, input.uv1);
    float4 multiscatter_texel = ext_texel(EXT_MULTISCATTER_COLOR, input.uv, input.uv1);

    float3 albedo = surface.base_color.rgb;
    float alpha = surface.base_color.a;
    if ((maps & 1u) != 0u) {
        float3 rgb = base_texel.rgb;
        if (draw_linear) rgb = srgb_to_linear(rgb);
        albedo = albedo * rgb;
        alpha = alpha * base_texel.a;
    }
    if (surface.params.w > 0.5) {
        if (!baked_light) albedo = albedo * input.color.rgb;
        alpha = alpha * input.color.a;
    }
    // X3D's MultiTexture, a cube map or a 3D texture, in place of the base map: the chain starts from the colour as Phong
    // reads it, or as the metallic-roughness model does in linear light.
    bool layered = !omitted(OMIT_DOCUMENT) && mapping.layer_count.x > 0u;
    float untextured_alpha = alpha;
    float3 facing = front ? normalize(input.normal) : -normalize(input.normal);
    float3 eye_facing = facing;
    if (frame.x3d.x > 0.5) eye_facing = face_normal;
    if (layered) {
        float3 start = albedo;
        float3 specular_start = float3(1.0);
        if (phong) {
            start = surface.base_color.rgb;
            if (surface.params.w > 0.5) start = input.color.rgb;
            specular_start = mapping.specular.rgb;
        }
        float4 staged = texture_layered(start, alpha, specular_start, draw_linear, eye_facing, input, surface);
        albedo = staged.rgb;
        alpha = staged.a;
    }
    // X3D's texture projectors cast onto the diffuse colour.
    float3 projected = projected_color(input.eye, eye_facing, lights_off);
    if (!phong) albedo = albedo * (draw_linear ? srgb_to_linear(projected) : projected);

    // FillProperties: a pixel on a hatch line is the hatch colour, and an unfilled polygon is drawn only there.
    uint hatch_style = omitted(OMIT_DOCUMENT) ? 0u : uint(mapping.hatch.w + 0.5);
    if (hatch_style > 0u && on_hatch(hatch_style, input.clip.xy)) return float4(mapping.hatch.rgb, 1.0);
    if (!omitted(OMIT_DOCUMENT) && mapping.layers.z != 0u) discard;

    if (alpha < surface.flags.w) discard;

    float eye_distance = length(input.eye);
    if (unlit) return float4(finish(document ? albedo * exposure : albedo, document, eye_distance, draw_linear), alpha);

    // A vertex normal of no length, which a degenerate triangle has, is the face's; normalising it would make every term of the surface not a number.
    float3 n = dot(input.normal, input.normal) > 1e-12 ? normalize(input.normal) : face_normal;
    if (!front) n = -n;
    if (frame.x3d.x > 0.5) n = face_normal;
    if ((FEATURES & FEATURE_WAVES) != 0u) {
        // Water's fine ripple tilts the normal along the sheet's own axes (the normal matrix's x and z columns), per fragment.
        float2 ripple = wave_ripple(input.surface, footprint, state.wave0, state.wave1, state.wave2);
        if (ripple.x != 0.0 || ripple.y != 0.0) {
            float3 surface_x = mul(surface.normal_matrix, float4(1.0, 0.0, 0.0, 0.0)).xyz;
            float3 surface_z = mul(surface.normal_matrix, float4(0.0, 0.0, 1.0, 0.0)).xyz;
            n = normalize(n - ripple.x * surface_x - ripple.y * surface_z);
        }
    }
    float3 n_geom = n;
    float handedness = input.tangent.w;
    if (handedness == 0.0) handedness = 1.0;
    bool has_tangent = length(input.tangent.xyz) > 0.0;
    // A tangent along the normal, or a texel that is no direction, leaves the normal as the vertices give it.
    float3 tangent_across = input.tangent.xyz - n * dot(n, input.tangent.xyz);
    if ((maps & 4u) != 0u && has_tangent && dot(tangent_across, tangent_across) > 1e-12) {
        float3 t = normalize(tangent_across);
        float3 b = cross(n, t) * handedness;
        float3 tangent_normal = normal_texel * 2.0 - float3(1.0);
        float3 mapped = mul(float3(tangent_normal.xy * surface.flags.z, tangent_normal.z), float3x3(t, b, n));
        if (dot(mapped, mapped) > 1e-12) n = normalize(mapped);
    }
    // The clearcoat is a smooth layer of its own: it follows the geometry and its own normal map, not the base's.
    float3 n_coat = n_geom;
    float3 coat_across = input.tangent.xyz - n_geom * dot(n_geom, input.tangent.xyz);
    if (ext_layer(EXT_CLEARCOAT_NORMAL) >= 0 && has_tangent && dot(coat_across, coat_across) > 1e-12) {
        float3 tc = normalize(coat_across);
        float3 bc = cross(n_geom, tc) * handedness;
        float3 coat_normal = clearcoat_normal_texel.xyz * 2.0 - float3(1.0);
        coat_normal = float3(coat_normal.xy * mapping.coat.z, coat_normal.z);
        float3 coat_mapped = mul(coat_normal, float3x3(tc, bc, n_geom));
        if (dot(coat_mapped, coat_mapped) > 1e-12) n_coat = normalize(coat_mapped);
    }
    float metallic = surface.params.x;
    float roughness_factor = surface.params.y;
    bool specular_glossiness = (flags & 512u) != 0u;
    if (specular_glossiness) {
        // glTF's specular-glossiness workflow: no metal, a roughness of 1 less the glossiness, which the map's alpha scales.
        metallic = 0.0;
        roughness_factor = 1.0 - surface.params.y * specular_color_texel.a;
    } else if ((maps & 2u) != 0u) {
        roughness_factor = roughness_factor * mr_texel.g;
        metallic = metallic * mr_texel.b;
    }
    // The weather wets the surface: its colour, roughness and normal, and a film of water that the clearcoat's lobe carries.
    WetSurface wet = {};
    float3 wet_film_normal = n_coat;
    if (WEATHER != 0u && !phong && frame.weather[1].w > 0.5 && mirror_slot == 0u) {
        float3 world_point = mul(frame.eye_to_world, float4(input.eye, 1.0)).xyz;
        wet = wet_surface(frame.weather[0], frame.weather[1], world_point, to_world(face_normal), to_world(n), albedo, roughness_factor,
                          metallic, (flags & 2048u) != 0u);
        albedo = wet.albedo;
        roughness_factor = wet.roughness;
        n = world_to_eye(wet.normal);
        wet_film_normal = world_to_eye(wet.film_normal);
    }
    float3 v = normalize(-input.eye);
    float n_dot_v = max(dot(n, v), 1e-4);
    // A mirror that shows only its reflection: nothing of the material is applied, and where there was nothing to mirror it shows the sky.
    if (mirror_slot > 0u && mirror_states[mirror_slot].flags.x > 0.5) {
        float3 sky = env_radiance(to_world(reflect(-v, n)), 0.0);
        return float4(finish(planar_reflected(input.eye, sky, n, 0.0) * exposure, true, eye_distance, draw_linear), alpha);
    }
    float nc_dot_v = max(dot(n_coat, v), 1e-4);

    if (phong) {
        // X3D's equation on the colours as given: a texture multiplies the diffuse colour, or with Gouraud the whole result.
        float3 untextured = surface.base_color.rgb;
        if (surface.params.w > 0.5) untextured = input.color.rgb;
        float3 main_texture = float3(1.0);
        if ((maps & 1u) != 0u) {
            main_texture = base_texel.rgb;
            if (draw_linear) main_texture = srgb_to_linear(main_texture);
        }
        bool gouraud = frame.x3d.z > 0.5;
        float3 diffuse = untextured;
        if (!gouraud) {
            if (layered) {
                diffuse = albedo;
            } else {
                diffuse = untextured * main_texture;
            }
        }
        diffuse = (draw_linear ? srgb_to_linear(projected) : projected) * diffuse;
        // The Material's ambient, shininess and specular maps are on the channels a Phong draw has no other use for.
        float3 ambient_material = mapping.x3d.y * diffuse;
        if ((maps & 32u) != 0u) {
            float3 ambient_texel = light_texel;
            if (draw_linear) ambient_texel = srgb_to_linear(ambient_texel);
            ambient_material = ambient_material * ambient_texel;
        }
        float shininess = mapping.x3d.z;
        if ((maps & 2u) != 0u) shininess = shininess * mr_texel.a;
        float3 specular_texel_colour = specular_color_texel.rgb;
        if (draw_linear) specular_texel_colour = srgb_to_linear(specular_texel_colour);
        float3 specular_material = mapping.specular.rgb * specular_texel_colour;
        LightWalk walk = walk_lights(input.clip.xy);
        prepare_shadow_lookup(input.clip.xy);
        float3 lit = float3(0.0);
        for (uint k = 0u; k < walk.count; k++) {
            uint i = walk_index(walk, k);
            Light light = view_light(i);
            if (int(light.kind.x + 0.5) == 0 || scoped_out(lights_off, i)) continue;
            float shadow = 1.0;
            if (shadows_wanted()) shadow = shadow_factor(i, input.eye, seen_normal);
            lit = lit + phong_light(light, n, v, input.eye, diffuse, ambient_material, specular_material, shininess, shadow);
        }
        float3 color = surface.emissive.rgb * glow + occlusion * lit;
        // A surface drawn with a flat fill (a NurbsSurface with a Color): nurbs.COLOURED_SCENE_AMBIENT of its ambient term.
        if ((flags & 4096u) != 0u) color = color + 0.2 * ambient_material;
        if (gouraud) {
            if (layered) {
                // With Gouraud shading the lit colour goes through the chain.
                float4 staged = texture_layered(color, untextured_alpha, specular_material, draw_linear, eye_facing, input, surface);
                color = staged.rgb;
                alpha = staged.a;
            } else {
                color = color * main_texture;
            }
        }
        return float4(finish(document ? color * exposure : color, document, eye_distance, draw_linear), alpha);
    }

    float roughness = clamp(roughness_factor, 0.04, 1.0);
    float alpha_r = roughness * roughness;

    // KHR_materials_anisotropy: the specular lobe stretched along a direction in the tangent plane.
    float anisotropy = mapping.anisotropy.z;
    float3 ani_t = float3(0.0);
    float3 ani_b = float3(0.0);
    bool use_aniso = false;
    if (!omitted(OMIT_ANISOTROPY) && anisotropy != 0.0 && has_tangent) {
        float2 direction = mapping.anisotropy.xy;
        if (ext_layer(EXT_ANISOTROPY) >= 0) {
            float2 texel_direction = anisotropy_texel.rg * 2.0 - float2(1.0);
            direction = float2(direction.x * texel_direction.x - direction.y * texel_direction.y,
                               direction.y * texel_direction.x + direction.x * texel_direction.y);
            anisotropy = anisotropy * anisotropy_texel.b;
        }
        float3 across = input.tangent.xyz - n * dot(n, input.tangent.xyz);
        float3 t0 = dot(across, across) > 1e-12 ? normalize(across) : float3(0.0);
        float3 b0 = cross(n, t0) * handedness;
        float3 raw = direction.x * t0 + direction.y * b0;
        if (dot(raw, raw) > 1e-8 && dot(t0, t0) > 1e-8) {
            ani_t = normalize(raw);
            ani_b = normalize(cross(n, ani_t));
            use_aniso = anisotropy != 0.0 && dot(ani_b, ani_b) > 1e-8;
        }
    }

    // F0 from the index of refraction, tinted by the specular colour; the specular factor weighs F0 and the grazing reflectance both
    // (KHR_materials_specular), so a factor of 0 is a dielectric that reflects nothing.
    float3 specular_to_linear = specular_color_texel.rgb;
    float3 sheen_to_linear = sheen_color_texel.rgb;
    float3 translucency_to_linear = translucency_color_texel.rgb;
    if (draw_linear) {
        specular_to_linear = srgb_to_linear(specular_to_linear);
        sheen_to_linear = srgb_to_linear(sheen_to_linear);
        translucency_to_linear = srgb_to_linear(translucency_to_linear);
    }
    float specular_weight = mapping.specular.w * specular_texel.a;
    float3 specular_colour = mapping.specular.rgb * specular_to_linear;
    float3 sheen_colour = omitted(OMIT_SHEEN) ? float3(0.0) : mapping.sheen.rgb * sheen_to_linear;
    float sheen_roughness = mapping.sheen.w * sheen_roughness_texel.a;
    float ior = mapping.glass.y;
    float ior_root = (ior - 1.0) / (ior + 1.0);
    float3 diel_f0 = min(specular_glossiness ? specular_colour : ior_root * ior_root * specular_colour, float3(1.0)) * specular_weight;
    float3 f0 = lerp(diel_f0, albedo, metallic);
    float f90 = lerp(specular_weight, 1.0, metallic);
    float iridescence = omitted(OMIT_IRIDESCENCE) ? 0.0 : mapping.iridescence.x * iridescence_texel.r;
    if (iridescence > 0.0) {
        float film = mapping.iridescence.w;
        if (ext_layer(EXT_IRIDESCENCE_THICKNESS) >= 0) {
            film = lerp(mapping.iridescence.z, mapping.iridescence.w, iridescence_thickness_texel.g);
        }
        float3 fresnel = eval_iridescence(1.0, mapping.iridescence.y, n_dot_v, film, f0);
        float3 film_f0 = clamp(schlick_to_f0(fresnel, n_dot_v), float3(0.0), float3(1.0));
        f0 = lerp(f0, film_f0, iridescence);
    }
    float coat = omitted(OMIT_COAT) ? 0.0 : mapping.coat.x * clearcoat_texel.r;
    float coat_roughness = mapping.coat.y * clearcoat_roughness_texel.g;
    if (wet.film > coat) {
        // Water over the surface is a smooth dielectric layer of its own, as the clearcoat is.
        coat = wet.film;
        n_coat = wet_film_normal;
        coat_roughness = wet.film_roughness;
        nc_dot_v = max(dot(n_coat, v), 1e-4);
    }
    float retro = omitted(OMIT_COAT) ? 0.0 : mapping.coat.w * retroreflection_texel.r;
    float translucency = omitted(OMIT_TRANSLUCENCY) ? 0.0 : mapping.translucency.w * translucency_texel.a;
    float3 translucency_tint = mapping.translucency.rgb * translucency_to_linear;
    float3 transmit = translucency_tint;
    if (mapping.attenuation.w > 0.0) transmit = transmit * mapping.attenuation.rgb;

    // KHR_materials_volume_scatter: the light scattered once leaves the back lobes, and the scatter buffer takes what scatters many times.
    bool volume_scatter = !omitted(OMIT_TRANSLUCENCY) && (flags & 256u) != 0u;
    float3 multiscatter = mapping.scatter.rgb;
    if (ext_layer(EXT_MULTISCATTER_COLOR) >= 0) {
        multiscatter = multiscatter * (draw_linear ? srgb_to_linear(multiscatter_texel.rgb) : multiscatter_texel.rgb);
    }
    float3 single_scatter = float3(0.0);
    float3 back_share = float3(1.0);
    float3 volume_attenuation = float3(1.0);
    if (volume_scatter) {
        single_scatter = multi_to_single_scatter(multiscatter);
        back_share = float3(1.0) - single_scatter;
        if (mapping.attenuation.w > 0.0) {
            float3 sigma = -log(clamp(mapping.attenuation.rgb, float3(1e-4), float3(1.0))) / mapping.attenuation.w;
            volume_attenuation = exp(-sigma * (mapping.glass.z * thickness_texel.g * mean_scale(surface.model_view)));
        }
    }
    float3 scatter_light = float3(0.0);

    float3 diffuse_sum = float3(0.0);
    float3 specular_sum = float3(0.0);
    float3 sheen_sum = float3(0.0);
    LightWalk walk = walk_lights(input.clip.xy);
    prepare_shadow_lookup(input.clip.xy);
    uint count = GBUFFER_ONLY != 0u ? 0u : walk.count;
#if RAY_SHADOWS
    SampledChoice sampled = no_choice();
    // What the sampled lights give the surface before their shadow, where the pixel's sampled shadows are the filtered ones.
    float3 sampled_diffuse = float3(0.0);
    float3 sampled_specular = float3(0.0);
#endif
#if RAY_SHADOWS
    // A pixel that more lights reach than the frame's limit (`lights.sampleFrom`) is shaded by the lights that have a ray of their own and the
    // lights its 2 x 2 block's record names (light_select.slang): the strongest of the others and a few chosen among the rest, each of
    // those standing for its share.  The diffuse light of the rest is the sum of their irradiance times the diffuse colour, with the
    // shadow of the sampled ones taken away as it is for the others; the chosen lights give the rest's specular light alone.
    bool selecting = SHADOW_MASK != 0u && SELECTION != 0u && max(f0.r, max(f0.g, f0.b)) <= SELECT_SPECULAR
                     && selects_from(frame.light_info.w, GBUFFER_ONLY != 0u ? 0u : walk.listed);
    BlockSelection block;
    block.found = false;
    if (selecting) {
        block = block_selection(input.clip.xy, -input.eye.z);
        selecting = block.found;
    }
    uint rounds = selecting ? 32u + uint(SELECT_TOP) + uint(SELECT_PICKS) : count;
    // A helper lane is run for its quad's derivatives, which are taken above, and what it writes is dropped, so it walks no light.
    if (IsHelperLane()) rounds = 0u;
#else
    bool selecting = false;
    uint rounds = count;
#endif
#if RAY_SHADOWS
    // The share of the lights the block's record leaves out of the loop, which no light of the loop changes.
    if (selecting) {
        float3 rest_diffuse = (float3(1.0) - f0) * (1.0 - metallic) * albedo * INV_PI;
        diffuse_sum += rest_diffuse * (1.0 - translucency) * block.rest;
        sampled_diffuse += rest_diffuse * (1.0 - translucency) * block.rest_sampled;
        if (translucency > 0.0) {
            float3 rest_back_diffuse = transmit * translucency * INV_PI * back_share;
            diffuse_sum += rest_back_diffuse * block.rest_back;
            sampled_diffuse += rest_back_diffuse * block.rest_back_sampled;
            if (scatter_pass) {
                scatter_light += translucency_tint * translucency * INV_PI * single_scatter * (float3(1.0) - f_schlick(n_dot_v, diel_f0, f90))
                                 * (block.rest + block.rest_back * volume_attenuation * (float3(1.0) - single_scatter));
            }
        }
    }
#endif
    // E / pi from the point and spot lights, which a probe grid's captures do not see.
    float3 local_light = float3(0.0);
    for (uint k = 0u; k < rounds; k++) {
#if RAY_SHADOWS
        LightSlot slot = light_slot(selecting, block, walk, k, rounds);
#else
        LightSlot slot = light_slot(walk, k, rounds);
#endif
        if (!slot.valid) continue;
        uint i = slot.index;
        float share = slot.share;
        float diffuse_share = slot.diffuse_share;
        Light light = view_light(i);
        int kind = int(light.kind.x + 0.5);
        if (kind == 0 || scoped_out(lights_off, i)) continue;
        float3 l;
        float attenuation = light_attenuation(light, input.eye, l);
        float n_dot_l = max(dot(n, l), 0.0);
        if (attenuation <= 0.0) continue;
        float shadow = 1.0;
        if (shadows_wanted() && (n_dot_l > 0.0 || translucency > 0.0)) {
#if RAY_SHADOWS
            // The light that reaches the far side of a surface that lets light through is shadowed from that side.
            bool far_side = translucency > 0.0 && dot(seen_normal, l) < 0.0;
            shadow = shadow_factor(i, input.eye, far_side ? -seen_normal : seen_normal, far_side);
#else
            shadow = shadow_factor(i, input.eye, seen_normal);
#endif
        }
        float3 radiance_base = light.color.rgb * light.kind.y * attenuation * shadow * share;
        if (kind != 1) local_light += radiance_base * n_dot_l * INV_PI;
        // KHR_materials_diffuse_transmission: light on the far side scatters through, driven by the back-facing cosine.
        if (translucency > 0.0) {
            float n_dot_l_back = max(dot(-n, l), 0.0);
            diffuse_sum = diffuse_sum + transmit * translucency * INV_PI * n_dot_l_back * radiance_base * back_share * diffuse_share;
            if (scatter_pass) {
                // What enters the volume: lit from the front by the single scatter, and from behind through the volume.
                float3 inside = diffuse_share * translucency_tint * INV_PI * radiance_base * single_scatter
                                * (n_dot_l + n_dot_l_back * volume_attenuation * (float3(1.0) - single_scatter));
                scatter_light = scatter_light + inside * translucency
                                * (float3(1.0) - f_schlick(max(dot(normalize(l + v), v), 0.0), diel_f0, f90));
            }
        }
        if (n_dot_l <= 0.0) continue;
        float3 h = normalize(l + v);
        float n_dot_h = max(dot(n, h), 0.0);
        float v_dot_h = max(dot(h, v), 0.0);
        float d;
        float vis;
        float at = 0.0;
        float ab = 0.0;
        if (use_aniso) {
            at = max(alpha_r * (1.0 + anisotropy), 1e-5);
            ab = max(alpha_r * (1.0 - anisotropy), 1e-5);
            d = d_ggx_anisotropic(n_dot_h, dot(ani_t, h), dot(ani_b, h), at, ab);
            vis = v_ggx_anisotropic(n_dot_l, n_dot_v, dot(ani_t, v), dot(ani_b, v), dot(ani_t, l), dot(ani_b, l), at, ab);
        } else {
            d = d_ggx(n_dot_h, alpha_r);
            vis = v_smith_ggx_correlated(n_dot_v, n_dot_l, alpha_r);
        }
        float3 f = f_schlick(v_dot_h, f0, f90);
        float3 spec = d * vis * f;
        float3 kd = (float3(1.0) - f) * (1.0 - metallic);
        if (retro > 0.0) {
            // The view mirrored about the normal: the half vector and the Fresnel are the mirrored view's.
            float3 vr = reflect(-v, n);
            float3 hr = normalize(l + vr);
            float dr;
            if (use_aniso) {
                dr = d_ggx_anisotropic(max(dot(n, hr), 0.0), dot(ani_t, hr), dot(ani_b, hr), at, ab);
            } else {
                dr = d_ggx(max(dot(n, hr), 0.0), alpha_r);
            }
            float3 fr = f_schlick(max(dot(vr, hr), 0.0), f0, f90);
            spec = lerp(spec, dr * vis * fr, retro);
            kd = lerp(kd, (float3(1.0) - fr) * (1.0 - metallic), retro);
        }
        float3 diffuse = kd * albedo * INV_PI * (1.0 - translucency) * diffuse_share;
        if (any(sheen_colour != float3(0.0))) {
            float sr = clamp(sheen_roughness, 0.0, 1.0);
            sheen_sum = sheen_sum + sheen_colour * d_charlie(sr, n_dot_h) * v_sheen(n_dot_l, n_dot_v, sr)
                        * radiance_base * n_dot_l;
        }
        if (coat > 0.0) {
            // A second smooth GGX lobe over the surface, driven by the coat's own normal.
            float cc_r = clamp(coat_roughness, 0.04, 1.0);
            float cc_alpha = cc_r * cc_r;
            float nc_dot_l = max(dot(n_coat, l), 0.0);
            float nc_dot_h = max(dot(n_coat, h), 0.0);
            float cc_d = d_ggx(nc_dot_h, cc_alpha);
            float cc_vis = v_smith_ggx_correlated(nc_dot_v, nc_dot_l, cc_alpha);
            float cc_f = 0.04 + 0.96 * pow(clamp(1.0 - v_dot_h, 0.0, 1.0), 5.0);
            float cc_spec = cc_d * cc_vis * cc_f * nc_dot_l;
            float cc_att = 1.0 - coat * cc_f;
            diffuse = diffuse * cc_att;
            spec = spec * cc_att + float3(cc_spec * coat / max(n_dot_l, 1e-4));
        }
        float3 radiance = radiance_base * n_dot_l;
        diffuse_sum = diffuse_sum + diffuse * radiance;
        specular_sum = specular_sum + spec * radiance;
#if RAY_SHADOWS
        // A light with no ray of its own is lit whole above and offered to the choice, which takes its share of the sums away
        // where the ray toward the light the choice holds meets something.
        if (light.spot.z > 0.5) {
            if (SHADOW_MASK != 0u) {
                sampled_diffuse += diffuse * radiance;
                sampled_specular += spec * radiance;
            } else {
                offer_light(sampled, i, dot(diffuse * radiance + spec * radiance, float3(0.3, 0.59, 0.11)),
                            diffuse * radiance, spec * radiance, input.clip.xy);
            }
        }
#endif
    }
#if RAY_SHADOWS
    if (SHADOW_MASK != 0u) {
        float3 reaching = filtered_sampled_shadow(input.clip.xy, -input.eye.z);
        diffuse_sum = max(diffuse_sum - sampled_diffuse * (float3(1.0) - reaching), float3(0.0));
        specular_sum = max(specular_sum - sampled_specular * (float3(1.0) - reaching), float3(0.0));
    } else {
        Blocked blocked = choice_blocked(sampled, input.eye, seen_normal, input.clip.xy);
        diffuse_sum = max(diffuse_sum - blocked.diffuse, float3(0.0));
        specular_sum = max(specular_sum - blocked.specular, float3(0.0));
    }
#endif

    // The environment: the reflection of the sky bends toward the anisotropy bitangent.
    float3 reflect_n = n;
    if (use_aniso) {
        float3 ani_tangent = cross(ani_b, v);
        if (dot(ani_tangent, ani_tangent) > 1e-8) {
            float3 ani_normal = normalize(cross(ani_tangent, ani_b));
            float bend = 1.0 - anisotropy * (1.0 - roughness);
            reflect_n = normalize(lerp(ani_normal, n, bend));
        }
    }
    float3 n_world = to_world(n);
    float3 r_world = to_world(reflect(-v, reflect_n));
    float3 ambient = env_irradiance(n_world) * albedo * (1.0 - metallic) * occlusion;
    float3 irradiance_back = float3(0.0);
    if (translucency > 0.0) irradiance_back = env_irradiance(-n_world);
    float3 reflection = float3(0.0);
    float3 ibl_weight = float3(0.0);
    float reflection_roughness = roughness;
    float3 reflection_normal = n;
    float fill = frame.ibl.z;
    float2 ab_table;
    if (ibl_mode() > 1.5) {
        ab_table = brdf_table.SampleLevel(environment_sampler, float2(n_dot_v, roughness), 0.0).rg;
    } else {
        ab_table = env_brdf_approx(n_dot_v, roughness);
    }
    // The weight a reflection found on screen or by a ray takes, whether or not there is an environment to reflect.
    ibl_weight = f0 * ab_table.x + f90 * ab_table.y;
    if (ibl_mode() > 0.5) {
        float3 radiance = env_radiance(r_world, roughness) * lerp(fill, 1.0, metallic);
        reflection = radiance * ibl_weight * occlusion;
        if (retro > 0.0) {
            // Mirrored, the reflection is the light arriving from the eye's side.
            float3 back_direction = to_world(reflect(reflect(-v, reflect_n), reflect_n));
            float3 back = env_radiance(back_direction, roughness) * lerp(fill, 1.0, metallic);
            reflection = lerp(reflection, back * (f0 * ab_table.x + f90 * ab_table.y) * occlusion, retro);
        }
    }
    // The share of the ambient light that the scene's author stored: all of it on a surface with a lightmap or a light grid.
    float stored = ((maps & 32u) != 0u || state.flags.w > 0.5) ? 1.0 : 0.0;
    if ((maps & 32u) != 0u) {
        float2 baked_ab = env_brdf_approx(n_dot_v, roughness);
        if ((maps & 64u) != 0u) {
            // A directional lightmap holds the light of every source, the environment's included, so it takes the place of the
            // environment's diffuse light.
            baked = directional_lightmap(surface, light_texture, light_sampler, uv_for(5u, input.uv, input.uv1), n_world) * surface.emissive.w;
            ambient = float3(0.0);
        }
        ambient = ambient + baked * albedo * (1.0 - metallic) * occlusion;
        reflection = reflection + baked * (f0 * baked_ab.x + f90 * baked_ab.y) * occlusion;
        irradiance_back = irradiance_back + baked;
    }
    // The baked grid lights what a lightmap does not reach (pbr.frag: the directional half is shaded by the normal).
    if (state.flags.w > 0.5 && (maps & 32u) == 0u) {
        float3 grid_light = state.grid_ambient.rgb + state.grid_directional.rgb * max(dot(n_world, state.grid_direction.xyz), 0.0);
        float2 grid_ab = env_brdf_approx(n_dot_v, roughness);
        ambient = ambient + grid_light * albedo * (1.0 - metallic) * occlusion;
        reflection = reflection + grid_light * (f0 * grid_ab.x + f90 * grid_ab.y) * occlusion;
        irradiance_back = irradiance_back + grid_light;
    }
    // A probe grid takes over the environment's diffuse light where it covers this fragment and no zone capture does, and scales the
    // probes' reflection by the diffuse light it knows is there.  A lightmap or a light grid has already lit this surface.  With no
    // environment to reflect, the reflection is the grid's light from the reflected direction.
    bool grid_lights = probe_grid_present() && (maps & 32u) == 0u && state.flags.w <= 0.5;
    float3 grid_world = mul(frame.eye_to_world, float4(input.eye, 1.0)).xyz;
    if (grid_lights) {
        float share = probe_grid_coverage(grid_world) * probe_grid_share();
        stored = share;
        float3 grid_diffuse = probe_grid_coverage(grid_world) > 0.0 ? probe_grid_diffuse(grid_world, n_world) : float3(0.0);
        if (any(reflection > float3(0.0))) {
            reflection = reflection * probe_grid_reflection_scale(grid_world, r_world, local_light);
        }
        ambient = lerp(ambient, grid_diffuse * probe_grid_intensity() * albedo * (1.0 - metallic) * occlusion, share);
        if (ibl_mode() <= 0.5) {
            float2 reflected_ab = env_brdf_approx(n_dot_v, roughness);
            reflection = reflection + probe_grid_reflected(grid_world, r_world) * (f0 * reflected_ab.x + f90 * reflected_ab.y) * occlusion;
        }
    }
    // A mirror reflects its picture of the scene in place of the reflection worked out above, whatever the environment is, and that
    // reflection where the picture has nothing.
    reflection = mirror_reflected(input.eye, reflection, (f0 * ab_table.x + f90 * ab_table.y) * occlusion, n, roughness);
    // The ambient light that the irradiance in front of the surface gives, and the share of it that the surface's layers pass: they are what
    // the bounce light replaces and multiplies.
    float3 ambient_front = ambient;
    float ambient_passed = 1.0 - translucency;
    if (translucency > 0.0) {
        // The environment behind the surface comes through in place of some of the reflected diffuse light.
        ambient = ambient * (1.0 - translucency)
                  + transmit * translucency * (1.0 - metallic) * occlusion * irradiance_back * back_share;
        if (scatter_pass) {
            float2 scatter_table = env_brdf_approx(n_dot_v, roughness);
            scatter_light = scatter_light + translucency_tint * translucency * single_scatter
                            * (env_irradiance(n_world) + irradiance_back * volume_attenuation * (float3(1.0) - single_scatter))
                            * (float3(1.0) - (diel_f0 * scatter_table.x + f90 * scatter_table.y));
        }
    }
    if (scatter_pass) return float4(scatter_light, -input.eye.z);
    if (coat > 0.0) {
        float3 coat_direction = to_world(reflect(-v, n_coat));
        float3 coat_environment;
        if (ibl_mode() > 0.5) {
            coat_environment = env_radiance(coat_direction, coat_roughness);
            if (grid_lights) coat_environment = coat_environment * probe_grid_reflection_scale(grid_world, coat_direction, local_light);
        } else {
            coat_environment = lerp(env_color(coat_direction), float3(0.5, 0.52, 0.55), coat_roughness * 0.8)
                               * frame.ibl.y * zone_all;
            if (grid_lights) {
                float covered = probe_grid_coverage(grid_world) * probe_grid_share();
                coat_environment = lerp(coat_environment, probe_grid_reflected(grid_world, coat_direction), covered);
            }
        }
        float coat_f = 0.04 + 0.96 * pow(clamp(1.0 - nc_dot_v, 0.0, 1.0), 5.0);
        float coat_attenuation = 1.0 - coat * coat_f;
        ambient = ambient * coat_attenuation;
        ambient_passed = ambient_passed * coat_attenuation;
        reflection = reflection * coat_attenuation + coat_environment * coat_f * coat;
        // The reflection is one lobe of the two layers' light: the weight it is traced with is theirs together, and its roughness
        // and normal are theirs by the share each reflects, so that a mirror coat over a rough, bumped base is traced as the
        // smooth mirror it is.  The G-buffer's normal is the lobe's.
        float base_share = dot(ibl_weight * coat_attenuation, float3(0.2126, 0.7152, 0.0722));
        float coat_share = coat_f * coat;
        float coat_weight = coat_share / max(coat_share + base_share, 1e-4);
        reflection_roughness = lerp(roughness, clamp(coat_roughness, 0.04, 1.0), coat_weight);
        reflection_normal = normalize(lerp(n, n_coat, coat_weight));
        ibl_weight = ibl_weight * coat_attenuation + float3(coat_share);
    }

    // The terms enter the colour multiplied by the exposure, which the screen-space passes take out of it.
    g_colour = albedo * (1.0 - metallic) * occlusion * ambient_passed;
    g_normal = encode_normal_octahedral(reflection_normal);
    g_surface = float4(reflection_roughness, metallic, (mirror_slot > 0u ? 5.0 : 1.0) / 255.0,
                       clamp(dot(albedo, float3(0.2126, 0.7152, 0.0722)), 0.0, 1.0));
    // The bounce light gathers the light in front of the surface.  It stands for the light from behind as well, as the same share of the light
    // in front that the environment gives, so that what covers the surface covers it on both sides.  A surface the environment lights from
    // behind and not in front keeps the light from behind, as does what is over MOST_BEHIND times the light in front.
    float3 front_light = ambient_front * ambient_passed;
    float front_level = dot(front_light, float3(0.2126, 0.7152, 0.0722));
    float behind_level = max(dot(ambient - front_light, float3(0.2126, 0.7152, 0.0722)), 0.0);
    float behind_share = front_level > 1e-8 ? min(behind_level / front_level, MOST_BEHIND) : 0.0;
    float3 behind_light = behind_level > 0.0 ? (ambient - front_light) * (behind_share * front_level / behind_level) : float3(0.0);
    g_diffuse = (front_light + behind_light) * exposure;
    g_diffuse_share = stored > 0.0 ? -stored : 1.0 + behind_share;
    g_specular = reflection * exposure;
    g_irradiance = dot(env_irradiance(n_world), float3(0.2126, 0.7152, 0.0722)) * exposure;
    g_weight = ibl_weight;

    float3 diffuse_term = ambient + diffuse_sum;
    float3 specular_term = reflection + specular_sum;
    if (any(sheen_colour != float3(0.0))) {
        // The base layer gives up the sheen's directional albedo, and the sheen lights from the environment too.
        float sr = clamp(sheen_roughness, 0.0, 1.0);
        float sheen_albedo;
        if (ibl_mode() > 1.5) {
            sheen_albedo = brdf_table.SampleLevel(environment_sampler, float2(n_dot_v, sr), 0.0).b;
        } else {
            sheen_albedo = lerp(0.04, 0.72, sr) * (1.0 - 0.4 * n_dot_v);
        }
        float3 sheen_radiance = env_radiance(to_world(reflect(-v, n)), sr);
        float sheen_peak = max(max(sheen_colour.r, sheen_colour.g), sheen_colour.b);
        float sheen_scaling = 1.0 - sheen_peak * sheen_albedo;
        diffuse_term = diffuse_term * sheen_scaling;
        specular_term = specular_term * sheen_scaling;
        specular_term = specular_term + sheen_sum + sheen_colour * sheen_radiance * sheen_albedo * occlusion;
    }
    float transmission = omitted(OMIT_TRANSMISSION) ? 0.0 : mapping.glass.x * transmission_texel.r;
    if (transmission > 0.0) {
        // The declared thickness in world units: the draw's own scale, and the thickness map's share.  Glass that does not
        // scatter light beneath its surface reads the back faces of the frame's glass where scattering glass reads the scatter buffer.
        float thickness = mapping.glass.z * thickness_texel.g * mean_scale(surface.model_view);
        if ((flags & 256u) == 0u && front) thickness = measured_thickness(thickness, input.eye);
        float3 through;
#if RAY_SHADOWS
        // Asked of every fragment, since it takes the difference between neighbouring ones.
        bool followed = followed_light(n, v, input.eye, input.normal, albedo, roughness, f0, f90, n_dot_v, through);
        if (!front || !followed)
#endif
            through = transmitted_light(n, v, input.eye, albedo, roughness, f0, f90, n_dot_v, thickness);
        diffuse_term = lerp(diffuse_term, through, transmission);
    }
    float3 emitted = surface.emissive.rgb * glow;
    // A light-probe grid's capture leaves out the glow of shapes that have lights of their own, which light their surroundings directly.
    if (frame.x3d.w > 0.0 && max(surface.emissive.r, max(surface.emissive.g, surface.emissive.b)) >= frame.x3d.w) emitted = float3(0.0);
    // Light worked out when the world was built is added to the surface as emission.
    if (baked_light && surface.params.w > 0.5) emitted = emitted + albedo * input.color.rgb;
    float3 color = diffuse_term + specular_term + emitted;
    if (volume_scatter) {
        // The light scattered many times around the fragment, which the buffer holds (nothing where the draw reads none).
        float coat_reflectance = 0.04 + 0.96 * pow(clamp(1.0 - nc_dot_v, 0.0, 1.0), 5.0);
        color = color + subsurface_light(multiscatter, translucency_tint * multiscatter / max(single_scatter, float3(1e-3)), input.eye, mapping.scatter.w) * (1.0 - metallic)
                * (1.0 - coat * coat_reflectance) * (1.0 - iridescence) * (1.0 - mapping.glass.x * transmission_texel.r);
    }
    color = color * exposure;
    return float4(finish(color, true, eye_distance, draw_linear), alpha);
}

#endif
