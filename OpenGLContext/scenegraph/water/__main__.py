"""``python -m OpenGLContext.scenegraph.water`` writes the spectrum's tables into the shaders that carry them."""
from OpenGLContext.scenegraph.water import spectrum

if __name__ == '__main__':
    for written in spectrum.write_tables():
        print('wrote', written)
