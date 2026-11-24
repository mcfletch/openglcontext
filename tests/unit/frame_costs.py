"""Counting what a frame asks of the engine, for the tests of what a frame costs"""
import inspect

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def counting(monkeypatch, owner, name):
    """Replace ``owner.name`` with a counting wrapper; the list gains one item per call"""
    calls = []
    real = getattr(owner, name)

    def counted(*args, **named):
        calls.append(name)
        return real(*args, **named)
    monkeypatch.setattr(owner, name, staticmethod(counted) if isinstance(
        inspect.getattr_static(owner, name), staticmethod) else counted)
    return calls


def sphere_field(count=12):
    """``count`` transforms in a row sharing one green sphere"""
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=0.3), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0, 1, 0))))
    return [basenodes.Transform(translation=(x - 5, 0, -15), children=[ball]) for x in range(count)]
