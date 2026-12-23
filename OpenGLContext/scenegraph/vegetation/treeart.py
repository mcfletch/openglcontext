"""The trees the engine's demos and the editor's example worlds grow.

The models are the fir and the Noel pine of the OpenGLContext forest art pack
(``openglcontext-forest/art``), which is fetched into the content store rather
than shipped in a wheel. Both models are CC-BY 4.0: anything distributed with
them carries :data:`CONIFER_CREDITS`.

:func:`tree_directory` answers where the files are on this machine,
:func:`conifer_species` the two species with their files resolved, and
:func:`offer_conifers` asks to fetch the pack first where it is missing.

From a shell, to fetch the pack::

    python -m OpenGLContext.scenegraph.vegetation.treeart

See ``docs/vegetation.rst``.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from typing import Optional, TextIO

from OpenGLContext.contentpacks import application
from OpenGLContext.contentpacks.application import Application, Consent, NotInstalled
from OpenGLContext.scenegraph.vegetation.field import TreeSpecies

__all__ = ['CONIFER_CREDITS', 'PACK', 'conifer_species', 'forest_art', 'offer_conifers',
           'resolve', 'shipped_conifers', 'tree_directory']

#: The store namespace and the key of the pack the trees are in.
NAMESPACE = 'openglcontext-forest'
PACK = NAMESPACE + '/art'

#: The registry used where the forest demo, which ships its own, is not installed.
REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), 'forest-packs.json')

#: What anything distributed with these trees has to say about them (CC-BY 4.0).
CONIFER_CREDITS = (
    "Tree models: 'Fir tree' by Georgeous (https://skfb.ly/pA8TG) and "
    "'Noel_Pine_Tree' by 3D Error 404 (https://skfb.ly/6XHoJ), both CC-BY 4.0 "
    "(http://creativecommons.org/licenses/by/4.0/); the meshes, textures and "
    "impostor cards here are derivative works and carry the same licence.",
)


def _forest_demo() -> Optional[str]:
    """The installed forest demo's package directory, or None."""
    try:
        spec = importlib.util.find_spec('openglcontext_forest_demo')
    except (ImportError, ValueError):
        return None
    if spec is None or spec.origin is None:
        return None
    return os.path.dirname(spec.origin)


def forest_art() -> Application:
    """The forest art pack as an :class:`~OpenGLContext.contentpacks.application.Application`.

    Where the forest demo is installed, its registry is read, so that the two
    agree on which release of the art is wanted, and its ``assets`` directory
    (present in a checkout) stands in for a pack not yet installed. Made on
    each call, so it answers for the machine as it is.
    """
    demo = _forest_demo()
    catalog, fallback = REGISTRY, None
    if demo is not None:
        catalog = os.path.join(demo, 'packs.json')
        fallback = os.path.join(demo, 'assets')
    return Application(NAMESPACE, catalog, base=PACK, fallback=fallback)


def tree_directory() -> str:
    """The directory holding the tree files on this machine.

    Raises :class:`~OpenGLContext.contentpacks.application.NotInstalled`, naming
    the command that fetches them, where they are not here.
    """
    try:
        return forest_art().base_directory()
    except NotInstalled as error:
        raise NotInstalled(
            '%s. To fetch the trees: python -m %s' % (error, __spec__.name)) from error


def shipped_conifers() -> list[TreeSpecies]:
    """The fir and the Noel pine, their files named as the pack holds them.

    Made afresh on each call: a species is a node whose fields can be set.
    """
    return [
        TreeSpecies(name='fir', mesh='fir.npz', solidTexture='fir_bark.png',
                    foliageTexture='fir_branch.png', impostor='fir_imp.png',
                    cardWidth=0.50),
        TreeSpecies(name='noel', mesh='noel.npz', solidTexture='noel_bark.png',
                    foliageTexture='noel_branch.png', impostor='noel_imp.png',
                    cardWidth=0.55),
    ]


def resolve(species: list[TreeSpecies], directory: str) -> list[TreeSpecies]:
    """``species`` with their files joined to ``directory``.

    Raises LookupError naming the first file that is not there.
    """
    found = []
    for entry in species:
        placed = entry.beside(directory)
        for part in (placed.mesh, placed.solidTexture, placed.foliageTexture, placed.impostor):
            if not os.path.exists(part):
                raise LookupError("%s is part of the '%s' tree and is not in %s"
                                  % (os.path.basename(part), placed.name, directory))
        found.append(placed)
    return found


def conifer_species(directory: str | None = None) -> list[TreeSpecies]:
    """:func:`shipped_conifers` with their files resolved in ``directory``,
    which defaults to :func:`tree_directory`."""
    return resolve(shipped_conifers(), directory or tree_directory())


def offer_conifers(consent: Consent | None = None,
                   stream: TextIO | None = None) -> list[TreeSpecies] | None:
    """The conifers, fetching the pack first if ``consent`` agrees to it.

    None where the pack was declined or did not arrive, with the reason written
    to ``stream`` (stdout by default). ``consent`` defaults to asking on the
    console.
    """
    out = stream if stream is not None else sys.stdout
    try:
        return conifer_species()
    except NotInstalled:
        pass
    offer = consent if consent is not None else application.ask_on_console(stream=out)
    try:
        here = forest_art().ensure_base(consent=offer,
                                        progress=application.console_progress(out))
        if here:
            out.write('\n')
            return conifer_species()
        out.write('Not downloading: running without trees.\n')
    except (OSError, LookupError) as error:
        out.write('The trees did not download (%s): running without trees.\n' % (error,))
    out.write('To fetch them later: python -m %s\n' % (__spec__.name,))
    return None


def main(argv: list[str] | None = None) -> int:
    """Fetch the tree pack; 0 when it is on this machine afterwards."""
    parser = argparse.ArgumentParser(prog='python -m %s' % (__spec__.name,),
                                     description='Fetch the trees the engine draws with.')
    parser.add_argument('--yes', action='store_true', help='download without asking')
    args = parser.parse_args(argv)
    found = offer_conifers(application.ask_on_console(assume_yes=args.yes))
    if found is None:
        return 1
    print('Trees: %s' % (os.path.dirname(found[0].mesh),))
    return 0


if __name__ == '__main__':  # pragma: no cover - CLI entry point
    sys.exit(main())
