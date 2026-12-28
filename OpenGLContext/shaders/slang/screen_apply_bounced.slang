// Reflections, bounce light and ambient occlusion applied to a lit frame in one draw (passes/device/screencorrections.py).
#define OGLC_BOUNCED
#include "_screen_apply.slang"

[shader("fragment")]
float4 apply_fragment(Screen input) : SV_Target {
    return screen_applied(input);
}
