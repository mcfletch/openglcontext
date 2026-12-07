"""An appearance's cached texture mapping and layers watch each source once.

A field set on a material clears the cache's value and keeps the holder and the
signals it is connected to, so the next read makes a new value without
connecting the material's fields to the holder again.  An animation that sets a
texture transform every frame would otherwise connect them every frame.
"""
import pytest
from vrml import cache

from OpenGLContext.scenegraph import texturelayers, texturemapping
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.watching import first_watch

READS = [
    pytest.param(texturemapping.texture_mapping, texturemapping._KEY, id='mapping'),
    pytest.param(texturelayers.texture_layers, texturelayers._KEY, id='layers'),
]


def connections():
    from pydispatch import dispatcher
    return sum(len(receivers) for senders in dispatcher.connections.values()
               for receivers in senders.values())


def test_a_source_is_new_to_a_holder_once():
    holder, source = cache.CACHE.holder(Appearance(), {}, 'k'), PhysicalMaterial()
    assert first_watch(holder, source) is True
    assert first_watch(holder, source) is False
    assert first_watch(cache.CACHE.holder(Appearance(), {}, 'k'), source) is True


@pytest.mark.parametrize('read,key', READS)
def test_a_set_field_is_read_again_through_the_same_holder(read, key):
    material = PhysicalMaterial()
    appearance = Appearance(material=material)
    read(appearance, None)
    held = cache.CACHE.getHolder(appearance, key)
    material.roughness = 0.3
    assert held.data is None
    read(appearance, None)
    assert cache.CACHE.getHolder(appearance, key) is held and held.data is not None


@pytest.mark.parametrize('read,key', READS)
def test_reading_again_after_a_set_connects_nothing_new(read, key):
    material = PhysicalMaterial()
    appearance = Appearance(material=material)
    read(appearance, None)
    material.roughness = 0.3
    read(appearance, None)
    before = connections()
    for step in range(5):
        material.roughness = 0.1 * step
        read(appearance, None)
    assert connections() == before


@pytest.mark.parametrize('read,key', READS)
def test_a_replaced_material_is_watched(read, key):
    appearance = Appearance(material=PhysicalMaterial())
    read(appearance, None)
    replacement = PhysicalMaterial()
    appearance.material = replacement
    read(appearance, None)
    held = cache.CACHE.getHolder(appearance, key)
    replacement.roughness = 0.2
    assert held.data is None


class Recording:
    """A holder that records what it is asked to depend on"""

    def __init__(self):
        self.asked = []

    def depend(self, source, field=None):
        self.asked.append((source, field))


def test_a_materials_texture_table_asks_for_its_extensions_once(monkeypatch):
    from OpenGLContext.passes import shapestate
    from OpenGLContext.scenegraph import materialextensions
    material = PhysicalMaterial()
    holder = Recording()
    monkeypatch.setattr(shapestate, 'depend_on_field', lambda held, source, field: held.depend(source, field))
    for name in material.CHANNELS.values():
        materialextensions.depend_texture(holder, material, name)
    assert sum(1 for source, field in holder.asked if field == 'extensions') == 1
