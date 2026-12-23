# Sources

Pages opened while building this skill.

| Source | URL | Version or date of the source | Used for | Checked |
|---|---|---|---|---|
| K. Perlin, Improving Noise | https://mrl.cs.nyu.edu/~perlin/paper445.pdf | SIGGRAPH 2002 | quintic fade, gradient choice | 2026-12-22 |
| K. Perlin, reference implementation | https://mrl.cs.nyu.edu/~perlin/noise/ | 2002 | corner hashing and fade code | 2026-12-22 |
| S. Gustavson, Simplex noise demystified | https://raw.githubusercontent.com/stegu/perlin-noise/master/simplexnoise.pdf | 2005 | skew factors, kernel | 2026-12-22 |
| McEwan and Gustavson, Tiling Simplex Noise and Flow Noise | https://jcgt.org/published/0011/01/02/paper.pdf | JCGT 11(1), 2022 | staggered tiling lattice, falloff radius | 2026-12-22 |
| S. Worley, A Cellular Texture Basis Function | https://cedric.cnam.fr/~cubaud/PROCEDURAL/worley.pdf | SIGGRAPH 1996 | F1, F2 basis | 2026-12-22 |
| I. Quilez, Voronoi borders | https://iquilezles.org/articles/voronoilines/ | undated article | bisector edge distance | 2026-12-22 |
| I. Quilez, Domain warping | https://iquilezles.org/articles/warp/ | undated article | warp formulation | 2026-12-22 |
| I. Quilez, fBm | https://iquilezles.org/articles/fbm/ | undated article | gain, Hurst exponent, spectrum | 2026-12-22 |
| R. Valstar, Creating tileable noise maps | https://ronvalstar.nl/creating-tileable-noise-maps | undated article | two circles in 4D | 2026-12-22 |
| OpenSimplex2 README | https://raw.githubusercontent.com/KdotJPG/OpenSimplex2/master/README.md | 2022 changelog | alternative simplex-style noises | 2026-12-22 |
| MurmurHash3 source | https://raw.githubusercontent.com/aappleby/smhasher/master/src/MurmurHash3.cpp | master | 32-bit finaliser | 2026-12-22 |
| glTF 2.0 specification | https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html | 2.0 | normal axes, channel packing, colour spaces | 2026-12-22 |
| PNG specification | https://www.w3.org/TR/png-3/ | Third Edition | bit depths, byte order, colour chunks | 2026-12-22 |
| Khronos Data Format Specification | https://registry.khronos.org/DataFormat/specs/1.3/dataformat.1.3.inline.html | 1.3 | sRGB transfer functions | 2026-12-22 |
| Blender manual, Render Baking | https://docs.blender.org/manual/en/latest/render/cycles/baking.html | 5.3 | bake setup, types, margin | 2026-12-22 |
| Blender API, object operators | https://docs.blender.org/api/current/bpy.ops.object.html | current (5.3) | `bake` signature | 2026-12-22 |
| Blender API, Image | https://docs.blender.org/api/current/bpy.types.Image.html | current (5.3) | `pixels`, `save` | 2026-12-22 |
| Blender manual, colour spaces | https://docs.blender.org/manual/en/latest/render/color_management/color_spaces.html | 5.3 | Non-Color data | 2026-12-22 |
| Blender manual, Noise Texture | https://docs.blender.org/manual/en/latest/render/shader_nodes/textures/noise.html | 5.3 | 4D dimensions, fractal settings | 2026-12-22 |
| Blender manual, Voronoi Texture | https://docs.blender.org/manual/en/latest/render/shader_nodes/textures/voronoi.html | 5.3 | features and randomness | 2026-12-22 |
| Pillow, concepts | https://pillow.readthedocs.io/en/stable/handbook/concepts.html | stable | image modes | 2026-12-22 |
| Unity manual, normal maps | https://docs.unity3d.com/6000.0/Documentation/Manual/StandardShaderMaterialParameterNormalMap.html | Unity 6.0 | Y+ convention | 2026-12-22 |
| Godot, StandardMaterial3D | https://docs.godotengine.org/en/stable/tutorials/3d/standard_material_3d.html | stable | OpenGL convention, DirectX conversion | 2026-12-22 |
| Unreal Engine Python API, Texture | https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/Texture | current | `flip_green_channel` property | 2026-12-22 |
| Three.js, Texture | https://threejs.org/docs/pages/Texture.html | current | `colorSpace`, `flipY` | 2026-12-22 |
| Three.js, MeshStandardMaterial | https://threejs.org/docs/pages/MeshStandardMaterial.html | current | which channels ORM maps are read from | 2026-12-22 |
| Google Filament, material properties | https://google.github.io/filament/Filament.md.html | current | base colour ranges, copper value | 2026-12-22 |
| M. Toksvig, Mipmapping Normal Maps | https://developer.download.nvidia.com/whitepapers/2006/Mipmapping_Normal_Maps.pdf | 2004 | mip roughness factor | 2026-12-22 |
| B. Karis, Specular BRDF reference | https://graphicrants.blogspot.com/2013/08/specular-brdf-reference.html | 2013 | GGX to Blinn-Phong exponent | 2026-12-22 |
| Jimenez et al., Practical Realtime Strategies for Accurate Indirect Occlusion | https://iryoku.com/downloads/Practical-Realtime-Strategies-for-Accurate-Indirect-Occlusion.pdf | ATVI-TR-16-01 | arc integral for ambient occlusion | 2026-12-22 |
| Timonen and Westerholm, Scalable Height Field Self-Shadowing (abstract page) | https://diglib.eg.org/handle/10.2312/CGF.v29i2pp723-731 | 2010 | horizon search on height fields | 2026-12-22 |
