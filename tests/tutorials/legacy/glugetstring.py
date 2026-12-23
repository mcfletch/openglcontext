#! /usr/bin/env python
'''Retrieve the GLU version and extension strings and print them to the console'''
from OpenGLContext.context import Context as BaseContext
from OpenGL.GLU import *

class TestContext( BaseContext ):
    # GLU is a compatibility-profile library: it answers GLU_EXTENSIONS by
    # asking GL for GL_EXTENSIONS, which a core profile does not have, so the
    # query leaves GL_INVALID_ENUM behind for whatever calls next.
    profile = 'compatibility'
    api = 'gl'   # the compatibility profile is desktop GL's
    def OnInit( self ):
        print('version', gluGetString( GLU_VERSION ))
        print('extensions', gluGetString( GLU_EXTENSIONS ))

if __name__ == "__main__":
    TestContext.ContextMainLoop()
