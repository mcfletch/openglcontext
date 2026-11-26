#! /usr/bin/env python
'''Backgrounds that light and are reflected, in an X3D 4.1 ClassicVRML document

A polished gold teapot sits inside three backgrounds, which the <b> key steps
through: a high-dynamic-range panorama fetched from Poly Haven (CC0), the six
images of an IBL environment as a TextureBackground, and a gradient sky.  The
teapot reflects the bound background, turned as the Transform turns it: the
HDRBackground's panorama, an
EnvironmentLight made from the cube map of the six images, and the gradient's
own sky and ground colours.
'''
import OpenGL
OpenGL.ERROR_ON_COPY = True
from OpenGLContext.context import Context as BaseContext

PANORAMA = 'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/1k/kloppenheim_06_puresky_1k.hdr'

scene = """#X3D V4.1 utf8
PROFILE Full
COMPONENT OpenGLContext:1

Shape {
    geometry Teapot { }
    appearance Appearance {
        material PhysicalMaterial {
            baseColor 1 0.78 0.34
            metallic 1
            roughness 0.08
        }
    }
}

DEF TR Transform {
    children [
        DEF S Switch {
            whichChoice 0
            children [
                DEF BG_HDR HDRBackground {
                    url "%(panorama)s"
                }
                DEF CUBE Group {
                    children [
                        DEF BG TextureBackground {
                            backTexture DEF BK ImageTexture { url "pimbackground_BK.jpg" }
                            frontTexture DEF FR ImageTexture { url "pimbackground_FR.jpg" }
                            leftTexture DEF LF ImageTexture { url "pimbackground_LF.jpg" }
                            rightTexture DEF RT ImageTexture { url "pimbackground_RT.jpg" }
                            topTexture DEF UP ImageTexture { url "pimbackground_UP.jpg" }
                            bottomTexture DEF DN ImageTexture { url "pimbackground_DN.jpg" }
                        }
                        EnvironmentLight {
                            specularTexture ComposedCubeMapTexture {
                                backTexture USE BK
                                frontTexture USE FR
                                leftTexture USE LF
                                rightTexture USE RT
                                topTexture USE UP
                                bottomTexture USE DN
                            }
                        }
                    ]
                }
                DEF BG2 Background {
                    skyColor [ .75 .75 1, .9 .9 1 ]
                    skyAngle [ 1.57 ]
                    groundColor [ .9 .9 .9, .5 .5 .5 ]
                    groundAngle [ 1.57 ]
                }
            ]
        }
    ]
}

DEF T TimeSensor {
    cycleInterval 64.0
    loop TRUE
}
DEF Rot OrientationInterpolator {
    key [ 0, .25, .5, .75, 1 ]
    keyValue [ 1 0 0 0, 1 0 0 1.57, 1 0 0 3.14, 1 0 0 -1.57, 1 0 0 0 ]
}
ROUTE T.fraction_changed TO Rot.set_fraction
ROUTE Rot.value_changed TO TR.set_rotation
""" % {'panorama': PANORAMA}


class TestContext( BaseContext ):
    """Steps a teapot's reflections through three backgrounds"""
    sg = None

    def OnInit( self ):
        """Scene set up and initial processing"""
        print('Loading scene from embedded X3D 4.1 (ClassicVRML) document')
        self.sceneLoader.load( scene.encode('utf-8'), name='test.x3dv',
                               on_loaded=self.OnLoaded )
        print('press <b> to switch backgrounds')
        self.addEventHandler( "keypress", name="b", function = self.OnSwitch)
    def OnLoaded( self, request ):
        """Mount the scene when the loader has parsed it"""
        self.sg = request.result
        for problem in self.sg.problems:
            print(problem)
    def OnSwitch( self, _event ):
        if self.sg is None:
            return
        switch = self.getSceneGraph().getDEF( 'S' )
        switch.whichChoice = (switch.whichChoice + 1) % len(switch.children)
        self.triggerRedraw(1)

if __name__ == "__main__":
    TestContext.ContextMainLoop()
