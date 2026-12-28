# Tile content shared between tiles

## Problem

A 3D Tiles dataset may name one content file from several tiles, each with its own transform: a prop, a tree or a building design placed
many times, or a glTF node carrying `MSFT_lod`. `TilesetRuntime` loads, decodes and uploads the content of each `RuntimeTile` on
its own. The fetch cache saves the network read only, and since `gltf.textures._located_texture` a picture file is read once; the node
tree, the geometry and the GL buffers are made again for every tile that names the file.

## Design

- Key the loaded scene by the content's resolved location (`fetch` already resolves it) in a weak table, so a second tile that names
  the file gets the first's parsed scene and its geometry nodes.
- `GLTileUploader.upload` wraps the shared geometry in a `Transform` per tile (the tile's `content_transform`), so one set of
  geometry nodes is drawn in many places and the pass's instancer batches the draws.
- Disposal is reference counted: a shared scene's GL objects are deleted when the last tile that holds it is released, not when
  the first is evicted (`_make_dispose` today deletes at the first release).
- `max_releases_per_update` and the memory accounting count a shared scene once.

## Tests

- two tiles naming one file make one parse (`load_gltf` called once) and one set of VAOs;
- evicting one of two sharing tiles leaves the other drawable and its buffers alive; evicting both deletes them;
- a changed file on disk is read again (the key includes size and time, as for textures);
- the draw count of a world of N tiles naming one prop does not grow with N (`check_still_frame`, `check_scaling`).

## Status

Built: `make_tile_loader` keeps parsed scenes in a weak table keyed by file, size and time, and `GLTileUploader` draws each tile's
copy through a transform of its own and deletes the GL objects when the last tile holding the scene is released. Tests are in
`tests/unit/world/test_tiles3d_gltf_uploader_extra.py`. Open: the memory accounting counts a shared file once per tile, and there is
no GL draw-count test over a world of many tiles naming one prop; a test over the scene graph (`test_the_shapes_drawn_do_not_grow_with_the_tiles_that_name_one_file`) holds that N tiles naming one file hold one set of shapes.
