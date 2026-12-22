"""The shading of what a ray meets (``shaders/slang/_rt_scene_hit.slang``): its state is passed to it.

A thread that shades several hits in turn (the reference trace of the bounce light follows a ray through up to four) must not read what the
hit before it left in the module: the pixel, the ray masks, the environment and emission shares are a ``HitContext`` the caller makes, and
what the shading leaves of the surface, its diffuse colour, is an output.
"""
import re
from pathlib import Path

from OpenGLContext.render import slang

SHADERS = Path(slang.__file__).parents[1] / 'shaders' / 'slang'
STATIC_VARIABLE = re.compile(r'^static (?!const)[\w<>]+ (\w+)\b', re.MULTILINE)


def statics(name):
    return set(STATIC_VARIABLE.findall((SHADERS / name).read_text()))


def test_the_shading_of_a_hit_keeps_no_state_in_the_module_but_the_water_pass_pixel():
    assert statics('_rt_scene_hit.slang') == {'hit_pixel'}


def test_the_environment_the_hit_shading_reads_has_a_state_of_no_zone():
    text = (SHADERS / '_environment.slang').read_text()
    body = re.search(r'void clear_zone\(\) \{(.*?)\n\}', text, re.DOTALL)
    assert body is not None
    for name in ('environment_scoped_out', 'zone_slot', 'zone_count', 'zone_scene', 'zone_all'):
        assert name in body.group(1)


def test_a_hit_that_is_shaded_leaves_no_zone_for_the_next():
    text = (SHADERS / '_rt_scene_hit.slang').read_text()
    shade = text[text.index('float3 shade_hit(Hit hit, float3 position, float3 direction, float width, HitContext context'):]
    assert shade.index('clear_zone();') < shade.index('return colour * exposure;')
