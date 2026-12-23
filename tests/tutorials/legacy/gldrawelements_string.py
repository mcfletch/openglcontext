#! /usr/bin/env python
'''Test of the glDrawElements function (draws square from string)'''
from OpenGLContext.context import Context as BaseContext
from OpenGL.GL import *
from OpenGLContext.arrays import array

points = array([[0,0,0],[1,0,0],[1,1,0],[0,1,0]], 'f')
indices = array( range(len(points)), 'I')

class TestContext( BaseContext ):
    profile = 'compatibility'   # draws with the fixed-function pipeline
    api = 'gl'   # the compatibility profile is desktop GL's
    def OnInit( self ):
        """Initialisation"""
        print("""Should see a grey square over white background.
    This is drawn using the "base" or "string" version of
    glDrawElements, the version which mimics the underlying
    OpenGL call using a simple string as the data-source.
    """)
    def Render( self, mode = 0):
        BaseContext.Render( self, mode )
        glVertexPointer( 3, GL_FLOAT, 0, points.tobytes())
        glEnableClientState(GL_VERTEX_ARRAY)
        glDrawElementsui(
            GL_QUADS,
            indices
        )
 

if __name__ == "__main__":
    TestContext.ContextMainLoop()
