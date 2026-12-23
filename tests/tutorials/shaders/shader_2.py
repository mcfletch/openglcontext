#! /usr/bin/env python
'''=Interpolated Values (Colours)=

[shader_2.py-screen-0001.png Screenshot]

This tutorial builds on the previous tutorial by:

    * passing interpolated values between the vertex and
        fragment shaders
    * catching compilation errors in your shaders
    * packing both vertex and colour values into a single VBO
    * describing two attributes read from one buffer with strides

Our imports for this tutorial look pretty much the same as 
for the last tutorial, so we can ignore them.  If you don't
recognize something, go back to the previous tutorial's 
introduction.
'''
from OpenGLContext.context import Context as BaseContext
from OpenGL.GL import *
from OpenGL.arrays import vbo
from OpenGLContext.arrays import *
from OpenGL.GL import shaders

class TestContext( BaseContext ):
    """This shader passes a per-vertex colour from an input array to
    the fragment shader, which interpolates the values across the
    face.
    """
    api = 'gl'   # calls desktop OpenGL itself
    def OnInit( self ):
        """Initialize the context once we have a valid OpenGL environ"""
        '''==Aside: Compilation Errors==
        
        As we get more and more complex shaders, you are inevitably
        going to run into situations where your shaders have compilation 
        errors and need to be debugged.  The PyOpenGL convenience 
        wrappers for shaders will raise a RuntimeError instance when/if 
        shader compilation fails.  The second argument to the RuntimeError
        will be the source-code that was being compiled when the failure 
        occurred.  Normally the Python traceback of this error will be 
        sufficient to help you track down the problem (with the appropriate
        references, of course).'''
        try:
            shaders.compileShader( """ void main() { """, GL_VERTEX_SHADER )
        except (GLError, RuntimeError) as err:
            print('Example of shader compile error', err) 
        else:
            raise RuntimeError( """Didn't catch compilation error!""" )
        '''==Interpolated Values==
        
        In our previous tutorial, we calculated the colour of each 
        fragment as a constant colour (green).  Now we are going to 
        make each vertex a different colour and allow the GL to 
        interpolate between those colours.
        
        Each vertex now carries a colour of its own, declared as a
        second "in" variable beside the position.  The two are read from
        the same buffer, a few bytes apart, which we will describe when
        we draw.

        To communicate the colour for each vertex to the fragment
        shader, the vertex shader declares an "out" variable and the
        fragment shader declares an "in" variable of the same name and
        type.  The value is interpolated across the triangle for each
        fragment, taking the perspectivally correct blended value for
        the vertices which make up each corner.  Thus if we were to
        define one vertex as being black and another as white, the
        fragments generated for the area between them would fade from
        black to white (via grey).

        You will note that these are declared *outside* the main
        function.  They are the shader's interface to the stages either
        side of it, rather than working values inside one call.
        '''
        vertex = shaders.compileShader(
            """#version 330 core
            uniform mat4 modelViewProjection;
            in vec3 Vertex_position;
            in vec3 Vertex_color;
            out vec4 vertex_color;
            void main() {
                gl_Position = modelViewProjection * vec4(
                    Vertex_position, 1.0
                );
                vertex_color = vec4( Vertex_color, 1.0 );
            }""",GL_VERTEX_SHADER)
        '''Our fragment shader declares the same vertex_color, this
        time as an "in", and one output to write the pixel to.  Since we
        would like the final fragment colour to be the interpolated
        colour between our vertices, we can pass it straight through.'''
        fragment = shaders.compileShader("""#version 330 core
            in vec4 vertex_color;
            out vec4 fragColor;
            void main() {
                fragColor = vertex_color;
            }""",GL_FRAGMENT_SHADER)
        self.shader = shaders.compileProgram(vertex,fragment)
        '''As before, we ask the program where each name it declares
        lives, and keep the answers to use when we draw.'''
        self.modelViewProjection_loc = glGetUniformLocation(
            self.shader, 'modelViewProjection'
        )
        self.Vertex_position_loc = glGetAttribLocation(
            self.shader, 'Vertex_position'
        )
        self.Vertex_color_loc = glGetAttribLocation(
            self.shader, 'Vertex_color'
        )
        '''And the vertex array object which will remember how the two
        attributes are read out of the buffer.'''
        self.vao = glGenVertexArrays( 1 )
        '''Our geometry now has two components for every vertex,
        the first is the vertex position, which is the same set of 
        values as we saw in our previous tutorial.  The first three 
        floats in each vertex (row) are the position.   The last 
        three values represent the colours of each vertex.  Thus 
        the triangle (the first three vertices) will blend from 
        red to yellow to cyan.
        
        As noted in the previous tutorial, this "packed" format 
        tends to be more efficient on modern hardware than having 
        separate data-arrays for each type of data.
        '''
        self.vbo = vbo.VBO(
            array( [
                [  0, 1, 0,  0,1,0 ],
                [ -1,-1, 0,  1,1,0 ],
                [  1,-1, 0,  0,1,1 ],
                
                [  2,-1, 0,  1,0,0 ],
                [  4,-1, 0,  0,1,0 ],
                [  4, 1, 0,  0,0,1 ],
                [  2,-1, 0,  1,0,0 ],
                [  4, 1, 0,  0,0,1 ],
                [  2, 1, 0,  0,1,1 ],
            ],'f')
        )
    
    def Render( self, mode):
        """Render the geometry for the scene."""
        BaseContext.Render( self, mode )
        '''As before, we need to enable the use of our compiled shaders
        and make our VBO active so that array-specification routines 
        will use the VBO as the source for our geometric data.'''
        glUseProgram(self.shader)
        glUniformMatrix4fv(
            self.modelViewProjection_loc, 1, GL_FALSE,
            dot( mode.matrix, mode.projection ),
        )
        glBindVertexArray( self.vao )
        try:
            self.vbo.bind()
            try:
                '''Since we want to provide both position and colour
                to the shader, we enable two attribute arrays, one for
                each of the "in" variables the vertex shader declares.

                These "enables" tell OpenGL that for each vertex we
                render, we would like to read one record from the
                enabled arrays.  A location which is not enabled holds
                one fixed value for every vertex instead.
                '''
                glEnableVertexAttribArray( self.Vertex_position_loc )
                glEnableVertexAttribArray( self.Vertex_color_loc )
                '''We are using the "full" form of the array-definition
                calls here, as we want to be able to specify "strides" 
                across the data-arrays.  The arguments to the pointer
                definition calls are:
                
                    * location -- which of the shader's inputs this
                        array feeds
                    * size -- number of values in each record
                    * type -- constant defining the type of value for
                        each item in the record
                    * normalized -- whether integer values should be
                        scaled into 0..1; GL_FALSE for floats, which
                        arrive as they are
                    * stride -- number of bytes between the start of
                        each consecutive record, in our case we have
                        6 32-bit floating-point values in each record,
                        for a total of 4*6 == 24 bytes between records.
                    * pointer -- reference to the data we wish to use
                        for this array

                The position array is passed a reference to our VBO,
                which tells OpenGL to read from the currently-bound VBO.
                Under the covers, the VBO wrapper is simply passing a
                NULL pointer to the GL.
                '''
                glVertexAttribPointer(
                    self.Vertex_position_loc, 3, GL_FLOAT, GL_FALSE, 24,
                    self.vbo
                )
                '''The colour pointer also wants to read data from the 
                VBO, but it needs to begin reading each record from a 
                point which is 3 floating-point values (the width of the 
                position information) after where the position pointer 
                gets its value.
                
                Since the definition of the array includes the step
                between elements, we ask OpenGL to begin calculating the
                addresses from which to read the colour information at 
                the beginning of the current VBO + 12 bytes.  Under the 
                covers, the VBO wrapper is simply passing a void pointer 
                to the address 12 to the GL.
                '''
                glVertexAttribPointer(
                    self.Vertex_color_loc, 3, GL_FLOAT, GL_FALSE, 24,
                    self.vbo+12
                )
                '''We now trigger our drawing operation and cleanup 
                in the same way as we have seen before.'''
                glDrawArrays(GL_TRIANGLES, 0, 9)
            finally:
                self.vbo.unbind()
                glDisableVertexAttribArray( self.Vertex_position_loc )
                glDisableVertexAttribArray( self.Vertex_color_loc )
        finally:
            glBindVertexArray( 0 )
            glUseProgram( 0 )

if __name__ == "__main__":
    TestContext.ContextMainLoop()

'''
Terms:

    * interpolate -- create new data-values by blending other values 
'''
