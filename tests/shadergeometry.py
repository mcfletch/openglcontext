#! /usr/bin/env python
"""Tests rendering using the ARB shader objects extension..."""

# import OpenGL
# OpenGL.FULL_LOGGING = True
from OpenGLContext.context import Context as BaseContext
from OpenGL.GL import *
from OpenGL.GLU import *
from OpenGL.GLUT import *
from OpenGLContext.arrays import array
from OpenGLContext.events.timer import Timer
from OpenGLContext.scenegraph.basenodes import *
from OpenGLContext.scenegraph.shaders import *
import time
import sys
import logging
import math

log = logging.getLogger("shaderobjects")
log.warning("Context %s", BaseContext)

logging.getLogger("OpenGLContext.scenegraph.shaders").setLevel(logging.DEBUG)


class TestContext(BaseContext):
    supportedAPIs = ('gl', 'gles')   # draws with GLSL shader nodes
    rotation = 0.00

    current_shader = 0

    def OnInit(self):
        """Scene set up and initial processing"""
        buffer = ShaderBuffer(
            buffer=[
                [0, 1, 0, 0, 1, 0],
                [-1, -1, 0, 1, 1, 0],
                [1, -1, 0, 0, 1, 1],
                [2, -1, 0, 1, 0, 0],
                [4, -1, 0, 0, 1, 0],
                [4, 1, 0, 0, 0, 1],
                [2, -1, 0, 1, 0, 0],
                [4, 1, 0, 0, 0, 1],
                [2, 1, 0, 0, 1, 1],
            ],
        )
        self.sg = sceneGraph(
            children=[
                Transform(
                    # translation = (0,5,0),
                    children=[
                        ShaderGeometry(
                            # test of shader geometry "shape" type...
                            DEF="ShaderGeom",
                            slices=[
                                ShaderSlice(
                                    offset=0,
                                    count=9,
                                ),
                            ],
                            uniforms=[
                                FloatUniform3f(
                                    name="mixColor",
                                    value=[1.0, 0.0, 0.0],
                                ),
                            ],
                            attributes=[
                                ShaderAttribute(
                                    name="position",
                                    offset=0,
                                    stride=24,
                                    size=3,
                                    dataType="FLOAT",
                                    buffer=buffer,
                                    isCoord=True,
                                ),
                                ShaderAttribute(
                                    name="Color",
                                    offset=12,
                                    stride=24,
                                    size=3,
                                    dataType="FLOAT",
                                    buffer=buffer,
                                ),
                            ],
                            appearance=Shader(
                                objects=[
                                    GLSLObject(
                                        DEF="ShaderGeom_shader",
                                        shaders=[
                                            GLSLShader(
                                                source=[
                                                    """#version 330 core
            uniform mat4 mat_modelproj;
            uniform vec3 mixColor;
            in vec3 position;
            in vec3 Color;
            out vec4 baseColor;
            void main() {
                gl_Position = mat_modelproj * vec4( position,1.0);
                baseColor = mix( vec4(mixColor,1.0), vec4(Color,1.0), .5 );
            }""",
                                                ],
                                                type="VERTEX",
                                            ),
                                            GLSLShader(
                                                source=[
                                                    """#version 330 core
            in vec4 baseColor;
            out vec4 fragColor;
            void main() { 
                fragColor = baseColor;
            }"""
                                                ],
                                                type="FRAGMENT",
                                            ),
                                        ],
                                    ),
                                ]
                            ),
                        ),
                    ],
                ),
            ],
        )


if __name__ == "__main__":
    TestContext.ContextMainLoop()
