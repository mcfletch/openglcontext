#! /usr/bin/env python
'''Tests operation of the OpenGL 1.5/ARB Occlusion Query extension
'''
from OpenGLContext.context import Context as BaseContext
from OpenGLContext.scenegraph import imagetexture, shape, material, appearance, box
from OpenGL.GL import *
from OpenGL.GL.ARB.occlusion_query import *
from OpenGL.extensions import alternate
import sys
import logging
import os
HERE = os.path.dirname(os.path.abspath(__file__))
NEHE = os.path.join( HERE, os.pardir, 'nehe' )
log = logging.getLogger('TestQuery')

'''The alternates allow for choosing one of many possible implementations
depending on which one is available on this driver. In this case, the
extension was promoted to core but renamed to remove the ARB suffixes
when promoted.'''
glBeginQuery = alternate( glBeginQuery, glBeginQueryARB )
glDeleteQueries = alternate( glDeleteQueries, glDeleteQueriesARB )
glEndQuery = alternate( glEndQuery, glEndQueryARB )
glGenQueries = alternate( glGenQueries, glGenQueriesARB )
glGetQueryObjectiv = alternate( glGetQueryObjectiv, glGetQueryObjectivARB )
glGetQueryObjectuiv = alternate( glGetQueryObjectiv, glGetQueryObjectuivARB )

'''Some convenient images to work with'''
images = [
    os.path.join(NEHE, "nehe_glass.bmp"),
    os.path.join(HERE, "pimbackground_FR.jpg"),
    os.path.join(NEHE, "nehe_wall.bmp"),
]

sizes = [
    (.5,2,.25),
    (1,1,1),
    (2,2,2),
    (3,2,3),
    (4,3,3),
    (3,3,3),
]

class TestContext( BaseContext ):
    api = 'gl'  # Render() issues its own OpenGL calls
    api = 'gl'   # calls desktop OpenGL itself
    currentImage = 0
    currentSize = 0
    def Render( self, mode = 0):
        """Adds some raw OpenGL commands after a regular rendering pass"""
        BaseContext.Render( self, mode )
        query = glGenQueries(1)[0]
        glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE)
        glDepthMask(GL_FALSE)
        glBeginQuery(GL_SAMPLES_PASSED, query)
        # we'd want a different non-texture mode here, really...
        self.shape.Render( mode )
        glEndQuery(GL_SAMPLES_PASSED)
        ready = False 
        log.info('Waiting for completion of query (normal situation is 8 or 9 wait loop iterations)')
        iterations = 0
        while not ready:
            ready = glGetQueryObjectiv(query,GL_QUERY_RESULT_AVAILABLE)
            iterations += 1
        log.info('Iterations: %s', iterations)
        log.info('Fragments:  %s', glGetQueryObjectuiv(query, GL_QUERY_RESULT ))
        glDeleteQueries( query )

        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)
        glDepthMask(GL_TRUE)
        self.shape.Render( mode )
        
    def OnInit( self ):
        """Scene set up and initial processing"""
        haveExtension = bool(glGenQueries)
        if not haveExtension:
            log.error('OpenGL 1.5/GL_ARB_occlusion_query not supported!')
            # 3 is REQUIRED_EXTENSION_MISSING for the demos/tests
            raise SystemExit(3)
        
        log.info("""When the box is offscreen number of pixels should drop to 0
""")
        log.info('press i to choose another texture for the box')
        self.addEventHandler(
            'keypress', name = 'i', function = self.OnImageSwitch
        )
        log.info('press s to choose another size for the box')
        self.addEventHandler(
            'keypress', name = 's', function = self.OnSizeSwitch
        )
        self.shape = shape.Shape(
            geometry = box.Box( size=sizes[0] ),
            appearance = appearance.Appearance(
                material =material.Material(
                    diffuseColor =(1,1,1)
                ),
                texture = imagetexture.ImageTexture(
                    url = [images[0]]
                ),
            ),
        )
    def OnImageSwitch( self, _event=None ):
        """Choose a new mapped texture"""
        self.currentImage = currentImage = self.currentImage+1
        newImage = images[currentImage%len(images)]
        self.shape.appearance.texture.url = [ newImage ]
        log.info("new image (loading): %s", newImage)
    def OnSizeSwitch( self, _event=None ):
        """Choose a new size"""
        self.currentSize = currentSize = self.currentSize+1
        newSize = sizes[currentSize%len(sizes)]
        self.shape.geometry.size = newSize
        log.info("new size -> %s", newSize)
        self.triggerRedraw(1)
    

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    TestContext.ContextMainLoop()
