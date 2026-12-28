"""What more than one test module takes from ``tests/unit/character/test_character_population.py``."""

from OpenGLContext.character.model import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf
from OpenGLContext.scenegraph.basenodes import Transform


def figure(document, x=0.0, z=-3.0):
    model = CharacterModel(load_gltf(document=document))
    node = Transform(translation=(x, 0.0, z), children=[model.group])
    return model, node
