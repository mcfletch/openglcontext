#! /usr/bin/env python
'''Low-level GLUT bitmap fonts test'''
# GLUT bitmap fonts require a GLUT context, so the GLUT context class is a base
# of the one _bitmap_font (shared with the wgl/pygame variants) provides.
from OpenGLContext import testingcontext
GLUTContext = testingcontext.getInteractive( 'glut' )
import _bitmap_font
import _fontstyles
from OpenGLContext.scenegraph.text import glutfont

class TestContext( _bitmap_font.TestContext, GLUTContext ):
    profile = 'compatibility'   # draws with the fixed-function pipeline
    api = 'gl'   # the compatibility profile is desktop GL's
    testingClass = glutfont.GLUTBitmapFont
if __name__ == "__main__":
    TestContext.ContextMainLoop()
