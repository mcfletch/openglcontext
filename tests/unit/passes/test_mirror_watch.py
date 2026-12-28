"""What watching the fields that determine which shapes are mirrors does, and what it leaves alone."""
import subprocess
import sys
import textwrap

import numpy as np

from OpenGLContext.passes import reflection, shapestate
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def _mesh():
    return PBRMesh(positions=np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], 'f'), normals=[(0, 0, 1)] * 3,
                   indices=[0, 1, 2])


def test_importing_the_module_connects_nothing_and_the_first_generation_read_does():
    """A process that imports the passes and draws no mirror carries no receiver on every field it sets"""
    program = textwrap.dedent('''
        from pydispatch import dispatcher
        from OpenGLContext.passes import reflection
        from OpenGLContext.scenegraph.shape import Shape

        def receivers():
            return len(dispatcher.getReceivers(signal=('set', Shape.appearance)))

        before = receivers()
        reflection.mirror_generation()
        print(before, receivers())
    ''')
    found = subprocess.run([sys.executable, '-c', program], capture_output=True, text=True, check=True, timeout=120)
    before, after = (int(each) for each in found.stdout.split()[-2:])
    assert before == 0
    assert after == 1


def test_a_meshs_own_appearance_remakes_the_state_of_its_shape_and_no_other():
    reflection.mirror_generation()
    shape = basenodes.Shape(geometry=_mesh())
    elsewhere = basenodes.Shape(geometry=basenodes.Sphere())
    held, other = shapestate.state_of(shape), shapestate.state_of(elsewhere)
    stamp = shapestate.environment_stamp()
    generation = reflection.mirror_generation()
    shape.geometry.appearance = basenodes.Appearance(material=PhysicalMaterial())
    assert shapestate.state_of(shape) is not held
    assert shapestate.state_of(elsewhere) is other
    assert shapestate.environment_stamp() == stamp
    assert reflection.mirror_generation() != generation
