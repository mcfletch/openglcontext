"""What more than one test module takes from ``tests/unit/x3d/test_x3d_shaders.py``."""

from OpenGLContext.loaders.x3d import prototypes
from vrml import x3d as vrml_x3d


VERTEX = """<![CDATA[#version 330 core
in vec4 x3d_Vertex;
uniform mat4 x3d_ModelViewMatrix;
uniform mat4 x3d_ProjectionMatrix;
void main() { gl_Position = x3d_ProjectionMatrix * x3d_ModelViewMatrix * x3d_Vertex; }
]]>"""

FLAT = """<![CDATA[#version 330 core
uniform vec3 colour;
out vec4 fragColour;
void main() { fragColour = vec4(colour, 1.0); }
]]>"""


def composed(fragment=FLAT, vertex=VERTEX, fields='', attributes='', language='GLSL'):
    """A ComposedShader of a vertex and a fragment part"""
    return ('<ComposedShader DEF="S" language="%s" %s>%s'
            '<ShaderPart type="VERTEX">%s</ShaderPart>'
            '<ShaderPart type="FRAGMENT">%s</ShaderPart></ComposedShader>'
            % (language, attributes, fields, vertex, fragment))


def document(shaders, geometry='<Box size="4 4 4"/>',
             material='<Material diffuseColor="0 0 1"/>', texture='', scene=''):
    return ('<X3D profile="Full" version="4.0"><Scene>'
            '<Viewpoint position="0 0 10"/><NavigationInfo headlight="false"/>%s'
            '<Shape DEF="SHAPE"><Appearance>%s%s%s</Appearance>%s</Shape>'
            '</Scene></X3D>' % (scene, material, texture, shaders, geometry))


def load(text):
    scene = vrml_x3d.loads(text, prototypes=prototypes())
    errors = [str(problem) for problem in scene.problems if problem.severity == 'error']
    assert not errors, errors
    return scene


QUAD = '-2 -2 0 2 -2 0 2 2 0 -2 2 0'
GREEN_HEAT = ('<FloatVertexAttribute name="heat" numComponents="3" '
              'value="0 1 0 0 1 0 0 1 0 0 1 0"/>')

GEOMETRIES = {
    'IndexedFaceSet': ('<IndexedFaceSet solid="false" coordIndex="0 1 2 3 -1">'
                       '<Coordinate point="%s"/>%%s</IndexedFaceSet>' % QUAD),
    'IndexedTriangleSet': ('<IndexedTriangleSet solid="false" index="0 1 2 0 2 3">'
                           '<Coordinate point="%s"/>%%s</IndexedTriangleSet>' % QUAD),
    'TriangleSet (normal per face)': (
        '<IndexedTriangleSet solid="false" index="0 1 2 0 2 3" normalPerVertex="false">'
        '<Coordinate point="%s"/><Normal vector="0 0 1 0 0 1"/>%%s</IndexedTriangleSet>' % QUAD),
    'ElevationGrid': ('<Transform rotation="1 0 0 -1.5708" translation="-2 -2 0">'
                      '<Shape><Appearance>%(look)s</Appearance><ElevationGrid solid="false" '
                      'xDimension="2" zDimension="2" xSpacing="4" zSpacing="4" height="0 0 0 0">'
                      '%%s</ElevationGrid></Shape></Transform>'),
}
