"""Tests of reading a ContextDefinition from a configuration file."""
from OpenGLContext.contextdefinition import ContextDefinition
import unittest
import configparser
import os
from OpenGLContext import arrays

sample_ini = os.path.join(
    os.path.dirname( __file__ ),
    'sample.ini'
)

class TestContextDefinition( unittest.TestCase ):
    def test_from_config( self ) -> None:
        cfg = configparser.ConfigParser()
        cfg.read( sample_ini )
        cd = ContextDefinition.fromConfig( cfg )
        assert arrays.allclose(cd.size, [600,600] ), cd.size 
        assert cd.title == "Test Context", cd.title 
        assert not cd.doubleBuffer, cd.doubleBuffer
        assert cd.depthBuffer == 16, cd.depthBuffer
        assert cd.accumulationBuffer == 16
        assert cd.stencilBuffer == 16
        assert not cd.rgb
        assert not cd.alpha 
        assert cd.multisampleBuffer == 16
        assert cd.multisampleSamples == 4
        assert cd.stereo == 23