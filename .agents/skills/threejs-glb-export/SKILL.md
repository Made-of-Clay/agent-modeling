---
name: threejs-glb-export
description: Export a finished Blender asset as a small, correct GLB for Three.js - checks materials, bakes transforms, sets the origin, then compresses (Meshopt or Draco, KTX2 textures, resized power-of-two images). Use when a model built from a spec.json is ready to leave Blender for the web.
license: MIT
metadata:
  author: agent-modeling
  version: "1.0.0"
---

# Three.js GLB Export

Two scripts, always in this order. Run both from the project root. Each prints one JSON line; `"ok": true` means it passed.

```
python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend pipeline/scripts/export_glb.py -- --out assets/<name>/<name>.raw.glb
python pipeline/scripts/optimize.py assets/<name>/<name>.raw.glb assets/<name>/<name>.glb --spec assets/<name>/spec.json
```

- `export_glb.py` works on copies; your scene is not changed. It refuses to export if a material rule fails.
- `optimize.py` runs: dedup → prune → weld → join → resize → KTX2 → Meshopt. The tools install with the package; if you are in a repo checkout, run `pnpm install` at the root.
- Keep `<name>.raw.glb`. It has one node per part (named like the spec parts); the optimized GLB merges them.
- Then validate both files against the spec: `python pipeline/scripts/validate.py assets/<name>/spec.json` (exit 0 = every gate passed).

## Hard rules (fix in Blender before exporting)
1. **Principled BSDF only.** Every material's Surface comes straight from a Principled BSDF.
2. **Image textures only.** Noise, Voronoi, ColorRamp, Mix and other procedural nodes don't export. Bake them to an image first (`blender-texture-baking`).
3. **Power-of-two image sizes** (64, 128, 256, 512, 1024, 2048). Not larger than the spec's `texture_budget.max_size`.
4. **ORM packing:** one image, R = ambient occlusion, G = roughness, B = metallic. Image → Separate Color: G → Roughness, B → Metallic; R → the Occlusion input of a "glTF Material Output" node group.
5. **Every mesh has a material** in every slot.
6. **One material per asset where possible.** Each material is at least one draw call. Use one texture set (atlas) for the whole asset.
7. **Object names = spec part names, exactly** (`Body`, `Handle_L`). No `SM_` prefix, no `.001` suffixes, no `Cube`. Validation finds required parts by name in the raw GLB. One object per part; mirrored parts keep the base name.
8. **Front faces Blender -Y.** After export it faces Three.js +Z (toward the default camera).

The scripts handle these, so don't do them by hand: apply modifiers and transforms, origin at base-center (`--origin center` or `keep` only if the spec says so), +Y up, Meshopt compression, KTX2, resize.

## Options
| Need | Flag |
|---|---|
| Draco instead of Meshopt | `optimize.py ... --draco` (default comes from `compression` in `pipeline/budgets.json`) |
| No KTX2 (keep PNG/JPEG) | `optimize.py ... --no-ktx2` |
| Keep one named node per part (Three.js finds parts by name; one draw call each) | `optimize.py ... --keep-names` |
| Texture size without a spec | `optimize.py ... --max-size 1024` |
| Export only some objects | `export_glb.py -- --out ... --objects Body Lid` |

## Fixing errors
| code / message | fix |
|---|---|
| `no_material` | Assign a material to every slot of that object. |
| `not_principled` | Connect a Principled BSDF to the Material Output Surface. |
| `procedural_node` | Bake the listed nodes to an image texture, then rebuild the material with the image. |
| `npot_texture` | Resize the image to a power of two (e.g. 1024×1024) and save it. |
| `missing_image` | Relink or pack the image (`File > External Data > Pack Resources`). |
| `objects not found` | Use exact object names. |
| `gltf-transform not found` | Run `pnpm install` in the project (needs Node.js), or reinstall agent-modeling. |
| `failed_step` | Read `log_tail`; rerun with the raw GLB. Don't edit the GLB by hand. |
| warning `ktx2: skipped` | KTX-Software 4.4.0+ isn't installed. Tell the user; the GLB still works, just larger. |

## Loading in Three.js
Meshopt and KTX2 need decoders on the loader:
```js
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
const ktx2 = new KTX2Loader().setTranscoderPath('/basis/').detectSupport(renderer);
const loader = new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder);
```
Draco files instead need `loader.setDRACOLoader(...)`.
