@binding(1) @group(0) var<storage, read> geometry_0 : array<vec4<f32>>;

struct _MatrixStorage_float4x4_ColMajorstd140_0
{
    @align(16) data_0 : array<vec4<f32>, i32(4)>,
};

struct LayerDisplay_std140_0
{
    @align(16) display_0 : vec4<f32>,
    @align(16) fog_0 : vec4<f32>,
    @align(16) fog_mode_0 : vec4<f32>,
};

struct Splats_std140_0
{
    @align(16) model_view_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) clip_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) turn_0 : _MatrixStorage_float4x4_ColMajorstd140_0,
    @align(16) viewport_0 : vec4<f32>,
    @align(16) shading_0 : vec4<f32>,
    @align(16) display_1 : LayerDisplay_std140_0,
};

@binding(0) @group(0) var<uniform> splats_0 : Splats_std140_0;
@binding(2) @group(0) var<storage, read> harmonics_0 : array<vec4<f32>>;

struct SplatOutput_0
{
    @builtin(position) clip_1 : vec4<f32>,
    @location(0) corner_0 : vec2<f32>,
    @interpolate(flat) @location(1) color_0 : vec4<f32>,
};

fn culled_0() -> SplatOutput_0
{
    var result_0 : SplatOutput_0;
    result_0.clip_1 = vec4<f32>(0.0f, 0.0f, 2.0f, 1.0f);
    result_0.corner_0 = vec2<f32>(2.0f);
    result_0.color_0 = vec4<f32>(0.0f);
    return result_0;
}

fn harmonic_color_0( splat_0 : u32,  dir_0 : vec3<f32>) -> vec3<f32>
{
    var degree_0 : i32 = i32(splats_0.shading_0.x + 0.5f);
    var count_0 : u32 = u32(splats_0.shading_0.y + 0.5f);
    var texels_0 : array<vec4<f32>, i32(12)>;
    var _S1 : u32 = splat_0 * count_0;
    var i_0 : u32 = u32(0);
    loop
    {
        if((i_0 < count_0))
        {
        }
        else
        {
            break;
        }
        texels_0[i_0] = harmonics_0[_S1 + i_0];
        i_0 = i_0 + u32(1);
    }
    var c_0 : array<vec3<f32>, i32(16)>;
    var _S2 : i32 = degree_0 + i32(1);
    var _S3 : i32 = _S2 * _S2;
    var k_0 : i32 = i32(0);
    loop
    {
        if((k_0 < _S3))
        {
        }
        else
        {
            break;
        }
        var f_0 : u32 = u32(i32(3) * k_0);
        var _S4 : u32 = f_0 + u32(1);
        var _S5 : u32 = f_0 + u32(2);
        c_0[k_0] = vec3<f32>(texels_0[f_0 / u32(4)][f_0 % u32(4)], texels_0[_S4 / u32(4)][_S4 % u32(4)], texels_0[_S5 / u32(4)][_S5 % u32(4)]);
        k_0 = k_0 + i32(1);
    }
    var color_1 : vec3<f32> = vec3<f32>(0.282094806432724f) * c_0[i32(0)];
    var color_2 : vec3<f32>;
    if((degree_0 >= i32(1)))
    {
        var x_0 : f32 = dir_0.x;
        var y_0 : f32 = dir_0.y;
        var z_0 : f32 = dir_0.z;
        var color_3 : vec3<f32> = color_1 + vec3<f32>(0.48860251903533936f) * (vec3<f32>(- y_0) * c_0[i32(1)] + vec3<f32>(z_0) * c_0[i32(2)] - vec3<f32>(x_0) * c_0[i32(3)]);
        if((degree_0 >= i32(2)))
        {
            var xx_0 : f32 = x_0 * x_0;
            var yy_0 : f32 = y_0 * y_0;
            var zz_0 : f32 = z_0 * z_0;
            var _S6 : f32 = 1.0925484895706177f * x_0;
            var _S7 : f32 = 2.0f * zz_0;
            var _S8 : f32 = xx_0 - yy_0;
            var color_4 : vec3<f32> = color_3 + vec3<f32>((_S6 * y_0)) * c_0[i32(4)] - vec3<f32>((1.0925484895706177f * y_0 * z_0)) * c_0[i32(5)] + vec3<f32>((0.31539157032966614f * (_S7 - xx_0 - yy_0))) * c_0[i32(6)] - vec3<f32>((_S6 * z_0)) * c_0[i32(7)] + vec3<f32>((0.54627424478530884f * _S8)) * c_0[i32(8)];
            if((degree_0 >= i32(3)))
            {
                var _S9 : f32 = 3.0f * xx_0;
                var _S10 : f32 = 4.0f * zz_0 - xx_0 - yy_0;
                var _S11 : f32 = 3.0f * yy_0;
                color_2 = color_4 + vec3<f32>((-0.59004360437393188f * y_0 * (_S9 - yy_0))) * c_0[i32(9)] + vec3<f32>((2.8906114101409912f * x_0 * y_0 * z_0)) * c_0[i32(10)] - vec3<f32>((0.4570457935333252f * y_0 * _S10)) * c_0[i32(11)] + vec3<f32>((0.37317633628845215f * z_0 * (_S7 - _S9 - _S11))) * c_0[i32(12)] - vec3<f32>((0.4570457935333252f * x_0 * _S10)) * c_0[i32(13)] + vec3<f32>((1.4453057050704956f * z_0 * _S8)) * c_0[i32(14)] - vec3<f32>((0.59004360437393188f * x_0 * (xx_0 - _S11))) * c_0[i32(15)];
            }
            else
            {
                color_2 = color_4;
            }
        }
        else
        {
            color_2 = color_3;
        }
    }
    else
    {
        color_2 = color_1;
    }
    return clamp(color_2 + vec3<f32>(0.5f), vec3<f32>(0.0f), vec3<f32>(1.0f));
}

fn srgb_encode_0( value_0 : vec3<f32>) -> vec3<f32>
{
    var c_1 : vec3<f32> = clamp(value_0, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(vec3<f32>(1.0549999475479126f) * pow(c_1, vec3<f32>(0.4166666567325592f)) - vec3<f32>(0.054999999701976776f), c_1 * vec3<f32>(12.920000076293945f), (c_1 <= vec3<f32>(0.0031308000907301903f)));
}

fn ld_srgb_to_linear_0( value_1 : vec3<f32>) -> vec3<f32>
{
    var c_2 : vec3<f32> = clamp(value_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    return select(pow((c_2 + vec3<f32>(0.054999999701976776f)) / vec3<f32>(1.0549999475479126f), vec3<f32>(2.4000000953674316f)), c_2 / vec3<f32>(12.920000076293945f), (c_2 <= vec3<f32>(0.040449999272823334f)));
}

fn untone_curve_0( shown_0 : vec3<f32>,  code_0 : i32) -> vec3<f32>
{
    var _S12 : vec3<f32> = vec3<f32>(0.0f);
    var _S13 : vec3<f32> = vec3<f32>(1.0f);
    var y_1 : vec3<f32> = clamp(shown_0, _S12, _S13);
    if(code_0 == i32(1))
    {
        var _S14 : vec3<f32> = min(y_1, vec3<f32>(0.99999898672103882f));
        var qa_0 : vec3<f32> = vec3<f32>(2.4300000667572021f) * _S14 - vec3<f32>(2.5099999904632568f);
        var qb_0 : vec3<f32> = vec3<f32>(0.5899999737739563f) * _S14 - vec3<f32>(0.029999999329447746f);
        return (- qb_0 - sqrt(max(qb_0 * qb_0 - vec3<f32>(4.0f) * qa_0 * (vec3<f32>(0.14000000059604645f) * _S14), _S12))) / (vec3<f32>(2.0f) * qa_0);
    }
    var _S15 : bool;
    if(code_0 == i32(2))
    {
        _S15 = true;
    }
    else
    {
        _S15 = code_0 == i32(3);
    }
    if(_S15)
    {
        var f_1 : vec3<f32> = clamp((((mat3x3<f32>(0.64303827285766602f, 0.059268690645694733f, 0.0059619010426104069f, 0.31118676066398621f, 0.93143647909164429f, 0.063929013907909393f, 0.045775458216667175f, 0.0092949159443378448f, 0.9301183819770813f)) * (y_1))), _S12, _S13);
        var qa_1 : vec3<f32> = vec3<f32>(1.0f) - vec3<f32>(0.98372900485992432f) * f_1;
        var qb_1 : vec3<f32> = vec3<f32>(0.024578599259257317f) - vec3<f32>(0.43295100331306458f) * f_1;
        var x_1 : vec3<f32> = (((mat3x3<f32>(1.7647409439086914f, -0.14702785015106201f, -0.036336831748485565f, -0.67577767372131348f, 1.1602514982223511f, -0.16243644058704376f, -0.08896329253911972f, -0.013223660178482533f, 1.1987732648849487f)) * ((- qb_1 + sqrt(max(qb_1 * qb_1 - vec3<f32>(4.0f) * qa_1 * - (vec3<f32>(9.053700341610238e-05f) + vec3<f32>(0.23808099329471588f) * f_1), _S12))) / (vec3<f32>(2.0f) * qa_1))));
        if(code_0 == i32(3))
        {
            return x_1 * vec3<f32>(0.60000002384185791f);
        }
        return x_1;
    }
    if(code_0 == i32(4))
    {
        var _S16 : vec3<f32> = min(y_1, vec3<f32>(0.99999898672103882f));
        var _S17 : f32 = max(_S16.x, max(_S16.y, _S16.z));
        var color_5 : vec3<f32>;
        if((_S17 >= 0.75999999046325684f))
        {
            var peak_0 : f32 = 0.057600002735853195f / (1.0f - _S17) - 0.24000000953674316f + 0.75999999046325684f;
            var g_0 : f32 = 1.0f - 1.0f / (0.15000000596046448f * (peak_0 - _S17) + 1.0f);
            color_5 = (_S16 - vec3<f32>((g_0 * _S17))) / vec3<f32>((1.0f - g_0)) * vec3<f32>((peak_0 / _S17));
        }
        else
        {
            color_5 = _S16;
        }
        var _S18 : f32 = max(min(color_5.x, min(color_5.y, color_5.z)), 0.0f);
        var _S19 : f32 = _S18 + 0.039999999105930328f;
        var original_0 : f32;
        if((_S18 < 0.039999999105930328f))
        {
            original_0 = sqrt(_S18 / 6.25f);
        }
        else
        {
            original_0 = _S19;
        }
        return color_5 + vec3<f32>((original_0 - _S18));
    }
    return y_1;
}

fn ld_untoned_0( shown_1 : vec3<f32>,  display_2 : ptr<function, LayerDisplay_std140_0>) -> vec3<f32>
{
    var y_2 : vec3<f32> = clamp(shown_1, vec3<f32>(0.0f), vec3<f32>(1.0f));
    var _S20 : vec4<f32> = (*display_2).display_0;
    var y_3 : vec3<f32>;
    if((((*display_2).display_0.z) > 0.5f))
    {
        y_3 = ld_srgb_to_linear_0(y_2);
    }
    else
    {
        y_3 = y_2;
    }
    return untone_curve_0(y_3, i32(_S20.y + 0.5f));
}

fn splat_quad_0( vertex_0 : u32,  splat_1 : u32,  shaded_0 : bool) -> SplatOutput_0
{
    var corners_0 : array<vec2<f32>, i32(4)> = array<vec2<f32>, i32(4)>( vec2<f32>(-1.0f, -1.0f), vec2<f32>(1.0f, -1.0f), vec2<f32>(-1.0f, 1.0f), vec2<f32>(1.0f, 1.0f) );
    var _S21 : u32 = u32(3) * splat_1;
    var centre_0 : vec4<f32> = geometry_0[_S21];
    var upper_0 : vec4<f32> = geometry_0[_S21 + u32(1)];
    var lower_0 : vec4<f32> = geometry_0[_S21 + u32(2)];
    var opacity_0 : f32 = centre_0.w;
    var eye_0 : vec4<f32> = (((vec4<f32>(centre_0.xyz, 1.0f)) * (mat4x4<f32>(splats_0.model_view_0.data_0[i32(0)][i32(0)], splats_0.model_view_0.data_0[i32(1)][i32(0)], splats_0.model_view_0.data_0[i32(2)][i32(0)], splats_0.model_view_0.data_0[i32(3)][i32(0)], splats_0.model_view_0.data_0[i32(0)][i32(1)], splats_0.model_view_0.data_0[i32(1)][i32(1)], splats_0.model_view_0.data_0[i32(2)][i32(1)], splats_0.model_view_0.data_0[i32(3)][i32(1)], splats_0.model_view_0.data_0[i32(0)][i32(2)], splats_0.model_view_0.data_0[i32(1)][i32(2)], splats_0.model_view_0.data_0[i32(2)][i32(2)], splats_0.model_view_0.data_0[i32(3)][i32(2)], splats_0.model_view_0.data_0[i32(0)][i32(3)], splats_0.model_view_0.data_0[i32(1)][i32(3)], splats_0.model_view_0.data_0[i32(2)][i32(3)], splats_0.model_view_0.data_0[i32(3)][i32(3)]))));
    var clip_2 : vec4<f32> = (((eye_0) * (mat4x4<f32>(splats_0.clip_0.data_0[i32(0)][i32(0)], splats_0.clip_0.data_0[i32(1)][i32(0)], splats_0.clip_0.data_0[i32(2)][i32(0)], splats_0.clip_0.data_0[i32(3)][i32(0)], splats_0.clip_0.data_0[i32(0)][i32(1)], splats_0.clip_0.data_0[i32(1)][i32(1)], splats_0.clip_0.data_0[i32(2)][i32(1)], splats_0.clip_0.data_0[i32(3)][i32(1)], splats_0.clip_0.data_0[i32(0)][i32(2)], splats_0.clip_0.data_0[i32(1)][i32(2)], splats_0.clip_0.data_0[i32(2)][i32(2)], splats_0.clip_0.data_0[i32(3)][i32(2)], splats_0.clip_0.data_0[i32(0)][i32(3)], splats_0.clip_0.data_0[i32(1)][i32(3)], splats_0.clip_0.data_0[i32(2)][i32(3)], splats_0.clip_0.data_0[i32(3)][i32(3)]))));
    var perspective_0 : bool = (splats_0.clip_0.data_0[i32(3)][i32(3)]) == 0.0f;
    var _S22 : bool;
    if((opacity_0 <= 0.0f))
    {
        _S22 = true;
    }
    else
    {
        _S22 = ((clip_2.w) <= 0.0f);
    }
    if(_S22)
    {
        return culled_0();
    }
    var _S23 : f32 = upper_0.y;
    var _S24 : f32 = upper_0.z;
    var _S25 : f32 = lower_0.x;
    var _S26 : mat4x4<f32> = mat4x4<f32>(splats_0.model_view_0.data_0[i32(0)][i32(0)], splats_0.model_view_0.data_0[i32(1)][i32(0)], splats_0.model_view_0.data_0[i32(2)][i32(0)], splats_0.model_view_0.data_0[i32(3)][i32(0)], splats_0.model_view_0.data_0[i32(0)][i32(1)], splats_0.model_view_0.data_0[i32(1)][i32(1)], splats_0.model_view_0.data_0[i32(2)][i32(1)], splats_0.model_view_0.data_0[i32(3)][i32(1)], splats_0.model_view_0.data_0[i32(0)][i32(2)], splats_0.model_view_0.data_0[i32(1)][i32(2)], splats_0.model_view_0.data_0[i32(2)][i32(2)], splats_0.model_view_0.data_0[i32(3)][i32(2)], splats_0.model_view_0.data_0[i32(0)][i32(3)], splats_0.model_view_0.data_0[i32(1)][i32(3)], splats_0.model_view_0.data_0[i32(2)][i32(3)], splats_0.model_view_0.data_0[i32(3)][i32(3)]);
    var _S27 : mat3x3<f32> = mat3x3<f32>(_S26[i32(0)].xyz, _S26[i32(1)].xyz, _S26[i32(2)].xyz);
    var v_0 : mat3x3<f32> = (((transpose(_S27)) * ((((mat3x3<f32>(upper_0.x, _S23, _S24, _S23, upper_0.w, _S25, _S24, _S25, lower_0.y)) * (_S27))))));
    var _S28 : vec2<f32> = vec2<f32>(0.5f);
    var focal_0 : vec2<f32> = vec2<f32>(splats_0.clip_0.data_0[i32(0)][i32(0)], splats_0.clip_0.data_0[i32(1)][i32(1)]) * splats_0.viewport_0.xy * _S28;
    var row_x_0 : vec3<f32>;
    var row_y_0 : vec3<f32>;
    if(perspective_0)
    {
        var w_0 : f32 = - eye_0.z;
        var limit_0 : vec2<f32> = vec2<f32>(1.2999999523162842f) / vec2<f32>(splats_0.clip_0.data_0[i32(0)][i32(0)], splats_0.clip_0.data_0[i32(1)][i32(1)]);
        var t_0 : vec2<f32> = clamp(eye_0.xy / vec2<f32>(w_0), - limit_0, limit_0);
        var _S29 : f32 = focal_0.x;
        var _S30 : f32 = focal_0.y;
        var _S31 : vec3<f32> = vec3<f32>(0.0f, _S30 / w_0, _S30 * t_0.y / w_0);
        row_x_0 = vec3<f32>(_S29 / w_0, 0.0f, _S29 * t_0.x / w_0);
        row_y_0 = _S31;
    }
    else
    {
        var _S32 : vec3<f32> = vec3<f32>(0.0f, focal_0.y, 0.0f);
        row_x_0 = vec3<f32>(focal_0.x, 0.0f, 0.0f);
        row_y_0 = _S32;
    }
    var a_0 : f32 = dot(row_x_0, (((row_x_0) * (v_0)))) + 0.30000001192092896f;
    var _S33 : vec3<f32> = (((row_y_0) * (v_0)));
    var b_0 : f32 = dot(row_x_0, _S33);
    var c_3 : f32 = dot(row_y_0, _S33) + 0.30000001192092896f;
    var middle_0 : f32 = 0.5f * (a_0 + c_3);
    var radius_0 : f32 = sqrt(max(middle_0 * middle_0 - (a_0 * c_3 - b_0 * b_0), 0.0f));
    var _S34 : f32 = max(middle_0 + radius_0, 0.0f);
    var _S35 : f32 = max(middle_0 - radius_0, 0.0f);
    var along_0 : vec2<f32>;
    if(((abs(b_0)) <= (9.999999960041972e-13f * (abs(a_0) + abs(c_3)))))
    {
        if((a_0 >= c_3))
        {
            along_0 = vec2<f32>(1.0f, 0.0f);
        }
        else
        {
            along_0 = vec2<f32>(0.0f, 1.0f);
        }
    }
    else
    {
        along_0 = normalize(vec2<f32>(b_0, _S34 - a_0));
    }
    var _S36 : vec2<f32> = vec2<f32>(3.0f);
    var axis_major_0 : vec2<f32> = along_0 * _S36 * vec2<f32>(sqrt(_S34));
    var axis_minor_0 : vec2<f32> = vec2<f32>(- along_0.y, along_0.x) * _S36 * vec2<f32>(sqrt(_S35));
    var _S37 : vec2<f32> = clip_2.xy;
    var _S38 : vec2<f32> = vec2<f32>(clip_2.w);
    if((any((((abs(_S37 / _S38) - (abs(axis_major_0) + abs(axis_minor_0)) / (splats_0.viewport_0.xy * _S28)) > vec2<f32>(1.0f))))))
    {
        return culled_0();
    }
    var result_1 : SplatOutput_0;
    result_1.clip_1 = vec4<f32>(_S37 + (vec2<f32>(corners_0[vertex_0].x) * axis_major_0 + vec2<f32>(corners_0[vertex_0].y) * axis_minor_0) / (splats_0.viewport_0.xy * _S28) * _S38, clip_2.zw);
    result_1.corner_0 = corners_0[vertex_0];
    var _S39 : vec3<f32> = vec3<f32>(0.0f);
    var color_6 : vec3<f32>;
    if(shaded_0)
    {
        const _S40 : vec3<f32> = vec3<f32>(0.0f, 0.0f, -1.0f);
        var to_splat_0 : vec3<f32>;
        if(perspective_0)
        {
            to_splat_0 = eye_0.xyz;
        }
        else
        {
            to_splat_0 = _S40;
        }
        var away_0 : f32 = length(to_splat_0);
        var dir_1 : vec3<f32>;
        if((away_0 > 0.0f))
        {
            dir_1 = (((vec4<f32>(to_splat_0 / vec3<f32>(away_0), 0.0f)) * (mat4x4<f32>(splats_0.turn_0.data_0[i32(0)][i32(0)], splats_0.turn_0.data_0[i32(1)][i32(0)], splats_0.turn_0.data_0[i32(2)][i32(0)], splats_0.turn_0.data_0[i32(3)][i32(0)], splats_0.turn_0.data_0[i32(0)][i32(1)], splats_0.turn_0.data_0[i32(1)][i32(1)], splats_0.turn_0.data_0[i32(2)][i32(1)], splats_0.turn_0.data_0[i32(3)][i32(1)], splats_0.turn_0.data_0[i32(0)][i32(2)], splats_0.turn_0.data_0[i32(1)][i32(2)], splats_0.turn_0.data_0[i32(2)][i32(2)], splats_0.turn_0.data_0[i32(3)][i32(2)], splats_0.turn_0.data_0[i32(0)][i32(3)], splats_0.turn_0.data_0[i32(1)][i32(3)], splats_0.turn_0.data_0[i32(2)][i32(3)], splats_0.turn_0.data_0[i32(3)][i32(3)])))).xyz;
        }
        else
        {
            dir_1 = _S39;
        }
        var color_7 : vec3<f32> = harmonic_color_0(splat_1, dir_1);
        if(((splats_0.shading_0.z) > 0.5f))
        {
            color_6 = srgb_encode_0(color_7);
        }
        else
        {
            color_6 = color_7;
        }
        if(((splats_0.shading_0.w) > 0.5f))
        {
            var _S41 : LayerDisplay_std140_0 = splats_0.display_1;
            var _S42 : vec3<f32> = ld_untoned_0(color_6, &(_S41));
            color_6 = _S42;
        }
    }
    else
    {
        color_6 = _S39;
    }
    result_1.color_0 = vec4<f32>(color_6, opacity_0);
    return result_1;
}

struct vertexInput_0
{
    @interpolate(flat) @location(0) splat_2 : u32,
};

@vertex
fn splat_vertex( _S43 : vertexInput_0, @builtin(vertex_index) vertex_1 : u32) -> SplatOutput_0
{
    return splat_quad_0(vertex_1, _S43.splat_2, true);
}

struct vertexInput_1
{
    @interpolate(flat) @location(0) splat_3 : u32,
};

@vertex
fn splat_depth_vertex( _S44 : vertexInput_1, @builtin(vertex_index) vertex_2 : u32) -> SplatOutput_0
{
    return splat_quad_0(vertex_2, _S44.splat_3, false);
}

struct pixelOutput_0
{
    @location(0) output_0 : vec4<f32>,
};

struct pixelInput_0
{
    @location(0) corner_1 : vec2<f32>,
    @interpolate(flat) @location(1) color_8 : vec4<f32>,
};

@fragment
fn splat_fragment( _S45 : pixelInput_0, @builtin(position) clip_3 : vec4<f32>) -> pixelOutput_0
{
    var _S46 : vec2<f32> = _S45.corner_1;
    var r2_0 : f32 = dot(_S46, _S46);
    if((r2_0 > 1.0f))
    {
        discard;
    }
    var _S47 : f32 = min(0.99000000953674316f, _S45.color_8.w * exp(-4.5f * r2_0));
    if((_S47 < 0.0039215688593685627f))
    {
        discard;
    }
    var _S48 : pixelOutput_0 = pixelOutput_0( vec4<f32>(_S45.color_8.xyz * vec3<f32>(_S47), _S47) );
    return _S48;
}

struct pixelInput_1
{
    @location(0) corner_2 : vec2<f32>,
    @interpolate(flat) @location(1) color_9 : vec4<f32>,
};

@fragment
fn splat_depth_fragment( _S49 : pixelInput_1, @builtin(position) clip_4 : vec4<f32>)
{
    var _S50 : vec2<f32> = _S49.corner_2;
    var r2_1 : f32 = dot(_S50, _S50);
    if((r2_1 > 1.0f))
    {
        discard;
    }
    if(((min(0.99000000953674316f, _S49.color_9.w * exp(-4.5f * r2_1))) < 0.5f))
    {
        discard;
    }
    return;
}

struct SplatPick_0
{
    @interpolate(flat) @location(0) id_0 : u32,
    @location(1) depth_0 : f32,
};

struct pixelInput_2
{
    @location(0) corner_3 : vec2<f32>,
    @interpolate(flat) @location(1) color_10 : vec4<f32>,
};

@fragment
fn splat_pick_fragment( _S51 : pixelInput_2, @builtin(position) clip_5 : vec4<f32>) -> SplatPick_0
{
    var _S52 : vec2<f32> = _S51.corner_3;
    var r2_2 : f32 = dot(_S52, _S52);
    if((r2_2 > 1.0f))
    {
        discard;
    }
    if(((min(0.99000000953674316f, _S51.color_10.w * exp(-4.5f * r2_2))) < 0.5f))
    {
        discard;
    }
    var result_2 : SplatPick_0;
    result_2.id_0 = u32(splats_0.viewport_0.z + 0.5f);
    result_2.depth_0 = clip_5.z;
    return result_2;
}

