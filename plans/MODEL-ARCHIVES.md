# Models in zip archives

Status: landed on branch `model-archives`, 2026-10-26. Not merged. preflight not
run.

## What it is

`Loader.load('couch.zip')` and `sceneLoader.load('couch.zip')` read the model in
the archive as they read a loose file. `oglc-view` already did, through
`viewer/source.py`; the loaders had no `.zip` reader, so `SceneLoader` raised
`UnknownSourceType` and `Loader.load` found no handler. User documentation is
`docs/loading.rst#loading-archives`.

- `loaders/archives.py` holds what the viewer had (`is_archive`, `split_member`,
  `open_archive`, `UnknownMember`, the unpacked-directory cache), moved so the
  loader package does not import the viewer. `viewer/source.py` imports it and
  keeps its public names.
- `ArchiveReader` is registered under `plugins.Adapter` for the archive
  suffixes. Its `read` unpacks on the worker, chooses the member's reader by the
  member's name, passes it the caller's `options`, and returns what it reads;
  `nodes` is the member reader's.
- `Loader.load` unpacks an archive source before looking for a handler.

## Decisions

- Unpack whole, once, keyed by digest, as the viewer does. A first design read
  members through a `Resolver` over the zip. The unpacked directory serves every
  reader of relative references (OBJ, glTF, X3D, level-of-detail sidecars)
  without a second resolver, the extraction is the one content packs already
  bound and refuse escapes with, and a second read costs nothing.
- No content type is registered for the archive reader: a served `model.obj.gz`
  is a model, and `application/gzip` would send it here.
- An archive is not a scene, so an archive inside an archive is never opened:
  `scene_names()` now holds the archive suffixes and `_scenes` leaves them out.
- Bytes of an archive are refused: the extraction needs a file.
- The viewer's tests that patched `viewer.source.archive_cache_dir` patch
  `loaders.archives.archive_cache_dir`. `OpenGLContext.loaders.archives` is in
  `open_audit_sanctioned` and `OpenGLContext.viewer.source`, which no longer
  opens a file, is out of it.

## Tests

`tests/unit/loading/test_loader_archives.py` (Loader and SceneLoader, zip and tar.gz,
sidecars beside the member, `#member`, a choice listed, a member that is not
there, a member climbing out, an archive in an archive, options reaching the
member's reader, a `.glb` and a `.gltf` with an external `.bin`, bytes refused,
registration) and the viewer's existing
`test_viewer_archive_source.py` and `test_viewer_shell.py`, which run against the
moved code.

## Open

- `Inline` nodes whose `url` names an archive are not read.
