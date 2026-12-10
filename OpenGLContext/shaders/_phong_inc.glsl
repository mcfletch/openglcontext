// X3D's Phong lighting (ISO/IEC 19775-1, 17.2.2.5) -- the attenuation, the
// spot cone and each light's ambient, diffuse and specular terms, on the
// colour values as given. Shared by the VRML97 pass's lit shaders and the PBR
// shader's Phong mode. Needs _lights_inc (the lights) and MAX_LIGHTS.

// X3D's 1 / max(c0 + c1 d + c2 d^2, floor): the floor is 1 for X3D's lights,
// which never light more than their intensity, and near 0 for glTF's.
float calcAttenuation(SceneLight light, float distance) {
    if (light.radius > 0.0 && distance > light.radius) {
        return 0.0;
    }
    vec3 atten = light.attenuation;
    return 1.0 / max(atten.x + atten.y * distance + atten.z * distance * distance,
                     max(light.attenuationFloor, 1e-4));
}

// Spot cone falloff: a linear ramp in cos-angle from the outer cutoff to the
// inner beamWidth, X3D's SpotLight. pbr.frag's own cone is KHR_lights_punctual's,
// the ramp squared, for the lights a glTF document gives.
float calcSpotEffect(SceneLight light, vec3 lightDir) {
    vec3 spotDir = normalize(light.direction);
    float cosAngle = dot(-lightDir, spotDir);
    float cutoff = cos(light.cutOffAngle);
    float beamWidth = cos(light.beamWidth);

    if (cosAngle < cutoff) {
        return 0.0;
    } else if (cosAngle > beamWidth) {
        return 1.0;
    } else {
        return (cosAngle - cutoff) / (beamWidth - cutoff);
    }
}

// The ambient, diffuse and specular light one light gives a fragment at the
// eye-space `position`, scaled by its shadow factor (1.0 = fully lit).
// `matAmbient` is the Material's ambientIntensity times its diffuse colour;
// `shininess` is X3D's, 0 to 1, the exponent 128 times it.
vec3 phongLight(SceneLight light, vec3 normal, vec3 viewDir, vec3 position,
                vec3 matDiffuse, vec3 matAmbient, vec3 matSpecular, float shininess,
                float shadowFactor) {
    vec3 lightDir;
    float attenuation = 1.0;

    if (light.kind == LIGHT_DIRECTIONAL) {
        // VRML direction is where the light POINTS (toward surface); N·L needs the
        // direction FROM surface TO light, so negate.
        lightDir = normalize(-light.direction);
    } else {
        vec3 lightVec = light.position - position;
        float distance = length(lightVec);
        lightDir = lightVec / max(distance, 1e-4);
        attenuation = calcAttenuation(light, distance);

        if (light.kind == LIGHT_SPOT) {
            attenuation *= calcSpotEffect(light, lightDir);
        }
    }

    if (attenuation <= 0.0) {
        return vec3(0.0);
    }

    vec3 color = light.color * light.intensity;
    vec3 ambient = light.color * light.ambientIntensity * matAmbient;

    // Diffuse (Lambert)
    float nDotL = max(dot(normal, lightDir), 0.0);
    vec3 diffuse = matDiffuse * color * nDotL;

    // Specular (Blinn-Phong): X3D's term has no N.L condition, and a
    // shininess of 0 makes (N.H)^0, 1 everywhere, as X_ITE draws it
    vec3 halfVec = lightDir + viewDir;
    float nDotH = dot(halfVec, halfVec) > 1e-12 ? max(dot(normal, normalize(halfVec)), 0.0) : 0.0;
    float highlight = shininess > 0.0 ? pow(nDotH, shininess * 128.0) : 1.0;
    vec3 specular = matSpecular * color * highlight;

    return shadowFactor * attenuation * (ambient + diffuse + specular);
}

// Every light's terms (phongLight) at a fragment, but those switched off for
// the draw, each scaled by its slot's shadow factor in `shadows`.
vec3 phongLights(vec3 normal, vec3 viewDir, vec3 position, vec3 matDiffuse,
                 vec3 matAmbient, vec3 matSpecular, float shininess,
                 float shadows[MAX_LIGHTS]) {
    vec3 sum = vec3(0.0);
    LightWalk walk = walkLights(position);
    for (int n = 0; n < walk.count; n++) {
        SceneLight light;
        int slot;
        if (!walkLight(walk, n, position, light, slot)) continue;
        sum += phongLight(light, normal, viewDir, position, matDiffuse, matAmbient,
                          matSpecular, shininess, slot < 0 ? 1.0 : shadows[slot]);
    }
    return sum;
}
