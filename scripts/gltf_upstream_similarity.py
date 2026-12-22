#!/usr/bin/env python
"""How close each glTF roster render is to the Khronos picture of the same model, by what the two show.

Colours, framing and lighting differ from Khronos' pictures by design, so pixels are not compared.  Each image is padded square on its
border colour and embedded with DINO ViT-B/16 (``facebook/dino-vitb16``); a view's score is the cosine similarity of the embeddings.
Three are printed for every view: the render to the upstream picture, the blessed baseline to the upstream picture and the render to
the baseline.  A render that is further from upstream than the baseline is, by more than a few hundredths, has lost something the
baseline shows.

Needs ``torch`` and ``transformers``, which the engine does not depend on::

    oglc-gltf-regression --api vulkan --out-dir /tmp/renders      # writes <slug>.png and <slug>_upstream.png
    python scripts/gltf_upstream_similarity.py /tmp/renders tests/reference_images/gltf_baseline /tmp/similarity.json
"""
import json
import os
import sys

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModel

D, B = sys.argv[1], sys.argv[2]
proc = AutoImageProcessor.from_pretrained('facebook/dino-vitb16')
model = AutoModel.from_pretrained('facebook/dino-vitb16').eval()
def load(path):
    im = Image.open(path).convert('RGB')
    w, h = im.size
    side = max(w, h)
    border = np.concatenate([np.asarray(im)[0], np.asarray(im)[-1], np.asarray(im)[:, 0], np.asarray(im)[:, -1]])
    fill = tuple(int(v) for v in np.median(border, axis=0))
    canvas = Image.new('RGB', (side, side), fill)
    canvas.paste(im, ((side - w) // 2, (side - h) // 2))
    return canvas
@torch.no_grad()
def embed(paths):
    out = []
    for i in range(0, len(paths), 16):
        batch = proc(images=[load(p) for p in paths[i:i + 16]], return_tensors='pt')
        e = model(**batch).last_hidden_state[:, 0]
        out.append(torch.nn.functional.normalize(e, dim=-1))
    return torch.cat(out)
slugs = sorted(f[:-4] for f in os.listdir(D) if f.endswith('.png') and not f.endswith(('_baseline.png', '_diff.png', '_upstream.png')) and os.path.exists(os.path.join(D, f[:-4] + '_upstream.png')) and os.path.exists(os.path.join(B, f)))
mine = embed([os.path.join(D, s + '.png') for s in slugs])
up = embed([os.path.join(D, s + '_upstream.png') for s in slugs])
base = embed([os.path.join(B, s + '.png') for s in slugs])
rows = []
for k, s in enumerate(slugs):
    rows.append(dict(slug=s, vk_up=float(mine[k] @ up[k]), base_up=float(base[k] @ up[k]), vk_base=float(mine[k] @ base[k])))
from OpenGLContext.atomicfiles import staged_file
with staged_file(sys.argv[3], 'w') as handle:
    json.dump(rows, handle)
a = np.array([r['vk_up'] for r in rows])
b = np.array([r['base_up'] for r in rows])
c = np.array([r['vk_base'] for r in rows])
print(len(rows), 'views')
print('similarity to upstream: vulkan median %.3f (p10 %.3f), blessed baseline median %.3f (p10 %.3f)' % (np.median(a), np.percentile(a, 10), np.median(b), np.percentile(b, 10)))
print('vulkan vs baseline: median %.3f min %.3f' % (np.median(c), c.min()))
# a view whose vulkan render is further from upstream than the blessed baseline is
worse = sorted(rows, key=lambda r: r['vk_up'] - r['base_up'])[:8]
print('vulkan furthest below the baseline against upstream:', [(r['slug'], round(r['vk_up'] - r['base_up'], 3)) for r in worse])
low = sorted(rows, key=lambda r: r['vk_up'])[:12]
print('lowest vulkan-to-upstream:', [(r['slug'], round(r['vk_up'], 3), round(r['base_up'], 3)) for r in low])
