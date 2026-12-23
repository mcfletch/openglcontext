#! /usr/bin/env python
from OpenGLContext.context import Context as BaseContext
from OpenGL.GL import *
from OpenGL.arrays import vbo
from OpenGLContext.arrays import *
from OpenGL.GL.shaders import *
from OpenGLContext.scenegraph.basenodes import Sphere

from OpenGLContext.resources.phongprecalc_vert import data as PHONG_PRECALC

class TestContext( BaseContext ):
    api = 'gl'   # calls desktop OpenGL itself
    LIGHT_COUNT = 3
    LIGHT_SIZE = 7
    def OnInit( self ):
        """Initialize the context"""
        lightConst = """#version 330 core
        uniform mat4 modelViewProjection;
        uniform mat3 normalMatrix;

        const int LIGHT_COUNT = %s;
        const int LIGHT_SIZE = %s;
        
        const int AMBIENT = 0;
        const int DIFFUSE = 1;
        const int SPECULAR = 2;
        const int POSITION = 3;
        const int ATTENUATION = 4;
        //SPOT_PARAMS [ cos_spot_cutoff, spot_exponent, ignored, is_spot ]
        const int SPOT_PARAMS = 5;
        const int SPOT_DIR = 6;
        
        uniform vec4 lights[ LIGHT_COUNT*LIGHT_SIZE ];
        """%( self.LIGHT_COUNT, self.LIGHT_SIZE )
        lightVarying = """
        %(dir)s vec3 EC_Light_half[LIGHT_COUNT];
        %(dir)s vec3 EC_Light_location[LIGHT_COUNT];
        %(dir)s float Light_distance[LIGHT_COUNT];

        %(dir)s vec3 baseNormal;
        """
        phong_weightCalc = """
        vec3 phong_weightCalc( 
            in vec3 light_pos, // light position/direction
            in vec3 half_light, // half-way vector between light and view
            in vec3 frag_normal, // geometry normal
            in float shininess, // shininess exponent
            in float distance, // distance for attenuation calculation...
            in vec4 attenuations, // attenuation parameters...
            in vec4 spot_params, // spot control parameters...
            in vec4 spot_direction // model-space direction
        ) {
            // returns vec3( ambientMult, diffuseMult, specularMult )
            
            float n_dot_pos = max( 0.0, dot( 
                frag_normal, light_pos
            ));
            float n_dot_half = 0.0;
            float attenuation = 1.0;
            if (n_dot_pos > -.05) {
                float spot_effect = 1.0;
                if (spot_params.w != 0.0) {
                    // is a spot...
                    float spot_cos = dot(
                        normalMatrix * normalize(spot_direction.xyz),
                        normalize(-light_pos)
                    );
                    if (spot_cos <= spot_params.x) {
                        // is a spot, and is outside the cone-of-light...
                        return vec3( 0.0, 0.0, 0.0 );
                    } else {
                        if (spot_cos == 1.0) {
                            spot_effect = 1.0;
                        } else {
                            spot_effect = pow( 
                                    (1.0-spot_params.x)/(1.0-spot_cos), 
                                    spot_params.y 
                                );
                        }
                    }
                }
                n_dot_half = pow(
                    max(0.0,dot( 
                        half_light, frag_normal
                    )), 
                    shininess
                );
                if (distance != 0.0) {
                    float attenuation = 1.0/(
                        attenuations.x + 
                        (attenuations.y * distance) +
                        (attenuations.z * distance * distance)
                    );
                    n_dot_half *= spot_effect;
                    n_dot_pos *= attenuation;
                    n_dot_half *= attenuation;
                }
            }
            return vec3( attenuation, n_dot_pos, n_dot_half);
        }		
        """
        light_preCalc = open( '_shader_tut_lightprecalc.vert' ).read()
        phong_preCalc = PHONG_PRECALC
        if bytes is not str:
            phong_preCalc = phong_preCalc.decode('ascii')
        
        vertex = compileShader( 
            lightConst + lightVarying%{'dir':'out'} +
            phong_preCalc + light_preCalc + 
        """
        in vec3 Vertex_position;
        in vec3 Vertex_normal;
        void main() {
            gl_Position = modelViewProjection * vec4( 
                Vertex_position, 1.0
            );
            baseNormal = normalMatrix * normalize(Vertex_normal);
            light_preCalc( Vertex_position );
        }""", GL_VERTEX_SHADER)
        
        '''Our only change for the fragment shader is to pass in the 
        spot components of the current light when calling phong_weightCalc.'''
        fragment = compileShader( 
            lightConst + lightVarying%{'dir':'in'} + phong_weightCalc + """
        struct Material {
            vec4 ambient;
            vec4 diffuse;
            vec4 specular;
            float shininess;
        };
        uniform Material material;
        uniform vec4 Global_ambient;
        out vec4 finalColor;
        
        void main() {
            vec4 fragColor = Global_ambient * material.ambient;
            
            int i,j;
            for (i=0;i<LIGHT_COUNT;i++) {
                j = i* LIGHT_SIZE;
                vec3 weights = phong_weightCalc(
                    normalize(EC_Light_location[i]),
                    normalize(EC_Light_half[i]),
                    normalize(baseNormal),
                    material.shininess,
                    abs(Light_distance[i]), // see note tutorial 9
                    lights[j+ATTENUATION],
                    lights[j+SPOT_PARAMS],
                    lights[j+SPOT_DIR]
                );
                fragColor = (
                    fragColor 
                    + (lights[j+AMBIENT] * material.ambient * weights.x)
                    + (lights[j+DIFFUSE] * material.diffuse * weights.y)
                    + (lights[j+SPECULAR] * material.specular * weights.z)
                );
            }
            finalColor = fragColor;
        }
        """, GL_FRAGMENT_SHADER)
        self.shader = compileProgram(vertex,fragment, retrievable=True)
        format,data = self.shader.retrieve()
        print('Retrieved compiled shader:', format, data) 
        if len(data):
            self.shader.load( format, data )
            print('loaded shader from binary')
        else:
            print('Retrieved shader was NULL')

if __name__ == "__main__":
    TestContext.ContextMainLoop()

