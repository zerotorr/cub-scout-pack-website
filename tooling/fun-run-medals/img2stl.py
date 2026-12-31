#!/usr/bin/env python3
"""Simple grayscale height-map image → STL (relief), for comparison only."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
import trimesh
from skimage.transform import resize
from skimage.filters import gaussian

def img_to_relief(src, dst, size_mm=70.0, base_mm=2.0, relief_mm=2.5, res=280):
    im = Image.open(src).convert("RGBA")
    arr = np.asarray(im)
    # luminance; treat near-white/transparent background as low
    rgb = arr[..., :3].astype(np.float32) / 255.0
    a = arr[..., 3].astype(np.float32) / 255.0
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    # invert-ish: darker navy = base, gold/light = higher
    h = (1.0 - lum) * a
    h = resize(h, (res, res), anti_aliasing=True, preserve_range=True)
    h = gaussian(h, sigma=0.6, preserve_range=True)
    h = (h - h.min()) / max(h.max() - h.min(), 1e-6)
    # medal disk mask
    yy, xx = np.mgrid[0:res, 0:res]
    cy = (res - 1) / 2
    r = res * 0.48
    mask = ((xx - cy) ** 2 + (yy - cy) ** 2) <= r * r
    h = h * mask
    z = base_mm + h * relief_mm
    z[~mask] = 0
    # voxel-ish surface via trimesh.creation
    pitch = size_mm / res
    # build vertices for top surface + bottom disk
    xs = (np.arange(res) + 0.5) * pitch - size_mm / 2
    ys = (np.arange(res) + 0.5) * pitch - size_mm / 2
    X, Y = np.meshgrid(xs, ys)
    # use marching approach: solid via voxel
    layers = max(8, int((base_mm + relief_mm) / 0.4))
    vol = np.zeros((res, res, layers), dtype=bool)
    for i in range(res):
        for j in range(res):
            if not mask[i, j]:
                continue
            n = int(round(z[i, j] / (base_mm + relief_mm) * (layers - 1)))
            vol[i, j, : max(1, n + 1)] = True
    mesh = trimesh.voxel.ops.matrix_to_marching_cubes(vol, pitch=pitch)
    # center XY, sit on Z=0
    mesh.apply_translation(-mesh.bounds[0])
    mesh.apply_translation([-(mesh.extents[0]) / 2, -(mesh.extents[1]) / 2, 0])
    mesh.export(dst)
    print(f"wrote {dst} verts={len(mesh.vertices)} faces={len(mesh.faces)} extents={mesh.extents}")

if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    img_to_relief(src, dst)
