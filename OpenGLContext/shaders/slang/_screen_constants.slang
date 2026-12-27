// Written by OpenGLContext/passes/screenconstants.py; change the numbers there.
#ifndef OGLC_SCREEN_CONSTANTS
#define OGLC_SCREEN_CONSTANTS
static const float FINITE_LIMIT = 65000.0;
static const float MOST_BEHIND = 2.0;
static const float DEPTH_STEP = 5.9604645e-08;
static const float UPSAMPLE_PLANE_SHARE = 0.01;
static const float UPSAMPLE_PLANE_METRES = 0.01;
static const float UPSAMPLE_NORMAL_POWER = 8.0;
static const float SSR_ROUGHNESS_FALLOFF = 8.0;
static const float SSR_SIGMA_MIRROR = 0.6;
static const float SSR_SIGMA_ROUGH = 2.2;
static const float SSR_NARROW_ROUGHNESS = 0.25;
static const float SSR_WIDE_ROUGHNESS = 0.35;
static const float SSR_HISTORY_SIGMAS = 1.5;
static const float SSR_UNSEEN_RAYS = 2.0;
static const float SSR_MIRROR_ROUGHNESS = 0.08;
static const float SSR_LOBE_ROUGHNESS = 0.2;
static const float HISTORY_SHARE = 0.005;
static const float HISTORY_METRES = 0.02;
static const float HISTORY_SLANT = 1.5;
static const float HISTORY_STEEPEST = 6.0;
#endif
