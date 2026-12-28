# The documentation set, in Sphinx

**Status: landed.** The pages are reStructuredText, the tutorials and the
module pages are generated, and `build-docs.py` builds and publishes the whole
thing.

## What the set is

Three parts, built together:

| Part | Where it comes from | In version control |
|------|--------------------|--------------------|
| The narrative pages | `docs/*.rst`, written by hand | yes |
| The tutorials | `docbuild/tutorials.py`, from the `'''` commentary in `tests/*.py` | no (`docs/tutorials/*.rst`) |
| The module pages | PyOpenGL's `directdocs/dumbpydoc.py`, from the installed packages | no (`docs/api/`) |

`python build-docs.py` writes the two generated halves and runs Sphinx over all
three, leaving the site in `docs/_build/html`. `--stage DIR` puts a copy
somewhere to look at; `--publish` replaces `gh-pages` with it as a single
parentless commit, and `--push` sends that to the remote against a lease.
`.github/workflows/documentation.yml` does it on a push to `main`.

## The module pages cover the whole stack

One doctree for the engine and everything around it, so a name is one page
away wherever it is declared:

    OpenGLContext  OpenGLContext_editor  OpenGLContext_qt  vrml
    omi_audio  omi_physics  opengl_decimate  opengl_extrusions  pyopengl_video

PyOpenGL, TTFQuery and SimpleParse have sets of their own and are linked into
rather than restated: `intersphinx_mapping` in `docs/conf.py` names them, and
`build-docs.py --intersphinx` turns the lookups on (off by default, since they
need the network).

Every module is imported to be documented, so a module whose optional
dependency is absent gets no page — wxPython's four contexts, the two Windows
font modules, the three Blender add-on modules — and the build says which. A
release build wants a machine that has them.

The generator is PyOpenGL's, and lives in the PyOpenGL *repository* rather than
in the PyOpenGL distribution: `DIRECTDOCS=../pyopengl`, `--directdocs DIR`, or a
checkout beside this one. What is specific to this project — the commentary
notation the tutorials are written in, and the tutorial paths — is `docbuild/`
here.

## The tutorial pages keep the script's indentation

`docbuild/tutorials.py` cuts a script into pieces at its `'''` commentary, so a
method, or the body of one, is a piece of its own that sits some columns in
from the left of the file. docutils removes the indent common to a directive's
content before the directive sees it, so a piece written into a `code-block` at
its real indent is still shown flush left, and a method no longer reads as part
of its class.

The generator therefore writes each piece flush left in a `tutorial-code`
directive, with an `:indent:` option giving the columns it sits at in the
script (left out at the top level). `tutorial-code` is Sphinx's `code-block`
with that option added, and puts the indent back on every non-blank line before
highlighting; it is `docs/_ext/oglc_tutorials.py`, registered in
`docs/conf.py`. A tab in a piece's indent counts as eight columns, as Python
reads it. `tests/unit/tooling/test_docbuild.py` builds a generated page with Sphinx and
checks the columns the code comes out at.

The code links the modules, classes and functions the script imports.
`docbuild/codelinks.py` reads the script's import statements, `tutorials.render`
writes them at the head of the page as a `tutorial-imports` directive, and the
HTML writer for a `tutorial-code` block (`docs/_ext/oglc_tutorials.py`) links
them once the highlighter has run. In `from x.y.z import q` each of `x`, `x.y`
and `x.y.z` links to its own page, with the dots between them left as text, and
`q` links to `x.y.z.q`, as does each later use of `q` that is not an attribute of
something else. A name is looked up as written in the Python domain and the
intersphinx inventories, then under the module the imported object reports as its
own, so a name one package re-exports links to the page of the module that defines
it. A name with no page is left as the highlighter wrote it. `from m import *`
binds the public names `m` exports. `tests/unit/tooling/test_codelinks.py` and
`tests/unit/tooling/test_tutorial_extension.py` hold it.

## A path's introduction

`tests/tutorials/<path>/index.rst`, where it exists, is the path's `index` page
in place of the generated description and list. It gives a reader the
background a path assumes before the first script. It is read like the
commentary: a `:doc:` target naming a tutorial finds it wherever its path puts
it. The `tutorials-<path>` label is added when the file does not declare it, and
the generated `toctree` follows the text unless the file makes one of its own,
so a page cannot be left out of the navigation by writing an introduction. A
script called `index` is refused, since its page would be the path's.

## Where a node is used

`docbuild/nodeusage.py` reads the workspace's projects (the submodules named in
the outermost `.gitmodules`) and `build-docs.py` hands the result to
`directdocs.dumbpydoc.render_projects` as `class_sections`, which writes a block
after the docstring of a class. A node class gets the files that use it, up to
twelve, with the lines and a GitHub link at the first of them; a tutorial script
also links its walkthrough. [NODE-DOCUMENTATION.md](NODE-DOCUMENTATION.md) has
the rest of the plan.

## What moved, and what the URLs do

Every page keeps its name: `docs/pbr.html` was published at
`…/openglcontext/pbr.html` and the built `pbr.rst` is published at the same
address. The sections of a page keep their anchors where the `id` was unique
across the set; the few that were not (`#demo` appeared on eight pages) are
prefixed with the page name.

The old site was the committed `docs/` directory, served from `main`. The built
site is now on `gh-pages`, which is what GitHub Pages serves, so the repository
carries one copy of a large generated site rather than one per release.

## Pictures

`docs/images/` is unchanged, and `tools/doc_images.py` in the workspace still
renders what `docs/images/manifest.toml` declares. The galleries that manifest
declares are no longer written into the pages: `docs/_ext/oglc_gallery.py` adds
a `gallery` directive that reads the manifest as Sphinx builds the page, so the
slides cannot go stale against what is declared. The drawn diagrams that were
inline SVG in four pages are files under `docs/images/diagrams/`.
