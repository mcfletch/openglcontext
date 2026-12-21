// The lights of a scene with more than the slots hold: the point and spot
// lights listed by the cells of a grid over the world
// (OpenGLContext.passes.lightclusters builds it, passes.lightclusterpass binds
// it). A fragment walks the slots every fragment needs -- directional lights,
// lights with a shadow map and the headlight -- then the lights listed for
// every fragment, then those listed for its cell. Included by _lights_inc.glsl.

layout(std140) uniform ClusterBlock {   // render.blocks.CLUSTERS
    mat4  gridFromEye;      // eye space to world units from the grid's origin
    mat4  eyeFromGrid;
    ivec4 clusterLow;       // xyz: the first cell with lights; w: the slots every fragment reads
    ivec4 clusterHigh;      // xyz: the last cell with lights; w: the lights listed for every fragment
    ivec4 clusterBits;      // xyz: the bits of a bucket's number for each axis; w: the headlight's slot, or -1
    ivec4 clusterBase;      // the texels the records, the everywhere list, the headers and the lists start at
    vec4  clusterScale;     // x: cells to a unit; y: eye units to a world unit; z: 1 where lights are listed
    ivec4 localLightsOff;   // one bit for each group of listed lights the draw is outside of
};

// Records, then lists, as lightclusters.pack lays them out; whole numbers are
// held as floats.
uniform samplerBuffer lightClusters;

const int LIGHT_RECORD_TEXELS = 6;

struct LightWalk {
    int slots;        // slots 0 to this, then the headlight's
    int headlight;
    int listed;       // where in the walk the listed lights start
    int everywhere;
    int first;        // where the cell's list starts
    int count;
    vec3 gridPosition; // the fragment in world units from the grid's origin, where the lights are listed
};

LightWalk walkLights(vec3 position) {
    LightWalk walk;
    walk.slots = min(numLights, MAX_LIGHTS);
    walk.headlight = -1;
    walk.everywhere = 0;
    walk.first = 0;
    int inCell = 0;
    walk.gridPosition = vec3(0.0);
    if (clusterScale.z > 0.0) {
        walk.slots = clusterLow.w;
        walk.headlight = clusterBits.w;
        walk.everywhere = clusterHigh.w;
        walk.gridPosition = (gridFromEye * vec4(position, 1.0)).xyz;
        ivec3 cell = ivec3(floor(walk.gridPosition * clusterScale.x));
        if (all(greaterThanEqual(cell, clusterLow.xyz)) && all(lessThanEqual(cell, clusterHigh.xyz))) {
            ivec3 wrapped = cell & ((ivec3(1) << clusterBits.xyz) - 1);
            int bucket = wrapped.x | (wrapped.y << clusterBits.x)
                       | (wrapped.z << (clusterBits.x + clusterBits.y));
            vec4 header = texelFetch(lightClusters, clusterBase.z + (bucket >> 1));
            vec2 span = (bucket & 1) == 0 ? header.xy : header.zw;
            walk.first = int(span.x);
            inCell = int(span.y);
        }
    }
    walk.listed = walk.slots + (walk.headlight >= 0 ? 1 : 0);
    walk.count = walk.listed + walk.everywhere + inCell;
    return walk;
}

bool walkLight(LightWalk walk, int n, vec3 position, out SceneLight light, out int slot) {
    light = noLight();
    if (n < walk.listed) {
        slot = n < walk.slots ? n : walk.headlight;
        if (lightType[slot] == LIGHT_OFF || (lightsOff & (1 << slot)) != 0) return false;
        light = slotLight(slot);
        return true;
    }
    slot = -1;
    int at = n - walk.listed;
    int base = clusterBase.y;
    if (at >= walk.everywhere) {
        base = clusterBase.w;
        at += walk.first - walk.everywhere;
    }
    int record = clusterBase.x
               + int(texelFetch(lightClusters, base + (at >> 2))[at & 3]) * LIGHT_RECORD_TEXELS;
    vec4 place = texelFetch(lightClusters, record);        // position, reach (0: none)
    // The reach is tested where the lights are placed, so a light past it costs the one fetch.
    vec3 away = place.xyz - walk.gridPosition;
    if (place.w > 0.0 && dot(away, away) > place.w * place.w) return false;
    vec3 centre = (eyeFromGrid * vec4(place.xyz, 1.0)).xyz;
    vec4 aim = texelFetch(lightClusters, record + 3);      // direction, type + 4 * group
    int code = int(aim.w);
    int group = code >> 2;
    if ((localLightsOff[group >> 5] & (1 << (group & 31))) != 0) return false;
    vec4 color = texelFetch(lightClusters, record + 1);    // colour, intensity
    vec4 fall = texelFetch(lightClusters, record + 2);     // attenuation, its floor
    vec4 cone = texelFetch(lightClusters, record + 4);     // range, world radius, beam width, cut-off
    vec4 extra = texelFetch(lightClusters, record + 5);    // ambient intensity, facing
    light = SceneLight(code & 3, color.rgb, centre, mat3(eyeFromGrid) * aim.xyz, fall.xyz, fall.w,
                       cone.x, cone.y * clusterScale.y, cone.z, cone.w, color.a, extra.x, extra.y);
    return true;
}
