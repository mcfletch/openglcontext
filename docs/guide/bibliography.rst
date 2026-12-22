.. _guide-bibliography:

Bibliography
============

.. rst-class:: introduction

The references of every chapter in one list, grouped by subject. Each entry gives the citation, why to read it, and the chapters that cite it.
Entries marked "added" are not in a chapter's own list. Every entry was checked against the publisher, the proceedings, the author's page or the
Crossref record.

.. contents:: Subjects
   :local:
   :depth: 1

Rendering and light transport
-----------------------------

- James T. Kajiya, "The Rendering Equation", Computer Graphics (SIGGRAPH '86) 20(4), 1986, pp. 143-150,
  `doi:10.1145/15922.15902 <https://doi.org/10.1145/15922.15902>`__
  (`PDF <https://www.cs.princeton.edu/courses/archive/fall14/cos526/papers/kajiya86.pdf>`__). The integral equation for outgoing light that every pass here estimates.
  Cited in :doc:`lighting` and :doc:`global-illumination`.
- Eric Veach, `Robust Monte Carlo Methods for Light Transport Simulation <https://graphics.stanford.edu/papers/veach_thesis/>`__, PhD thesis, Stanford University,
  1997. Multiple importance sampling and bidirectional path tracing, the basis of choosing between light samples and surface samples. Added.
- Matt Pharr, Wenzel Jakob and Greg Humphreys, *Physically Based Rendering: From Theory to Implementation*, 4th edition, MIT Press, 2023
  (`online edition <https://pbr-book.org/4ed/>`__), and 3rd edition, Morgan Kaufmann, 2016 (`online <https://pbr-book.org/3ed-2018/>`__).
  The textbook for Monte Carlo integration, sampling routines and light sampling. Section 12.6, "Light Sampling", is in the 4th edition and section 13.6,
  "2D Sampling with Multidimensional Transformations", in the 3rd. Cited in :doc:`lighting` and :doc:`global-illumination`.
- Bruce Walter, Stephen R. Marschner, Hongsong Li and Kenneth E. Torrance, `Microfacet Models for Refraction through Rough Surfaces
  <https://www.cs.cornell.edu/~srm/publications/EGSR07-btdf.html>`__, Rendering Techniques (Eurographics Symposium on Rendering 2007), pp. 195-206,
  `doi:10.2312/EGWR/EGSR07/195-206 <https://doi.org/10.2312/EGWR/EGSR07/195-206>`__. The GGX distribution and the rough-transmission BTDF.
  Cited in :doc:`lighting` and :doc:`reflections`.
- Eric Heitz, `Understanding the Masking-Shadowing Function in Microfacet-Based BRDFs <https://www.jcgt.org/published/0003/02/03/paper.pdf>`__,
  Journal of Computer Graphics Techniques 3(2), 2014. Why the height-correlated Smith function is the geometry term the shader writes. Cited in :doc:`lighting`.
- Christophe Schlick, `An Inexpensive BRDF Model for Physically-based Rendering <https://doi.org/10.1111/1467-8659.1330233>`__, Computer Graphics Forum 13(3),
  1994, pp. 233-246. The Fresnel approximation. Cited in :doc:`lighting`.
- Brian Karis, `Real Shading in Unreal Engine 4 <https://blog.selfshadow.com/publications/s2013-shading-course/>`__, SIGGRAPH 2013 course
  "Physically Based Shading in Theory and Practice". The split-sum approximation of image-based specular light. Cited in :doc:`lighting` and :doc:`reflections`.
- Ravi Ramamoorthi and Pat Hanrahan, `An Efficient Representation for Irradiance Environment Maps <https://cseweb.ucsd.edu/~ravir/papers/envmap/index.html>`__,
  SIGGRAPH 2001, pp. 497-500, `doi:10.1145/383259.383317 <https://doi.org/10.1145/383259.383317>`__. Nine spherical-harmonic coefficients for diffuse
  environment light. Cited in :doc:`lighting` and :doc:`global-illumination`.
- Sébastien Lagarde and Charles de Rousiers, `Moving Frostbite to Physically Based Rendering <https://blog.selfshadow.com/publications/s2014-shading-course/>`__,
  SIGGRAPH 2014 course "Physically Based Shading in Theory and Practice". Photometric lighting units and an exposure set from camera aperture, shutter and sensitivity.
  Cited in :doc:`post`.

Sampling and filtering
----------------------

- Eric Heitz, `Sampling the GGX Distribution of Visible Normals <https://jcgt.org/published/0007/04/01/paper.pdf>`__, Journal of Computer Graphics Techniques 7(4),
  2018. The visible-normal sampler of the reflection rays. Cited in :doc:`reflections`.
- M. T. Chao, "A general purpose unequal probability sampling plan", Biometrika 69(3), 1982, pp. 653-656,
  `doi:10.1093/biomet/69.3.653 <https://doi.org/10.1093/biomet/69.3.653>`__. The sequential sampling with chances proportional to size that the light selection's reservoirs follow.
  Cited in :doc:`lighting`.
- Justin Talbot, David Cline and Parris Egbert, `Importance Resampling for Global Illumination <https://diglib.eg.org/handle/10.2312/EGWR.EGSR05.139-146>`__,
  Rendering Techniques 2005 (Eurographics Symposium on Rendering), pp. 139-146. Resampled importance sampling, the estimator under reservoir resampling. Cited in :doc:`lighting`.
- Benedikt Bitterli, Chris Wyman, Matt Pharr, Peter Shirley, Aaron Lefohn and Wojciech Jarosz, `Spatiotemporal reservoir resampling for real-time ray tracing with
  dynamic direct lighting <https://doi.org/10.1145/3386569.3392481>`__, ACM Transactions on Graphics 39(4), article 148, SIGGRAPH 2020 (ReSTIR). Reservoir reuse across pixels and frames,
  which the engine does not have. Cited in :doc:`lighting`.
- Alejandro Conty Estevez and Christopher Kulla, `Importance Sampling of Many Lights with Adaptive Tree Splitting <https://fpsunflower.github.io/ckulla/data/many-lights-hpg2018.pdf>`__,
  Proceedings of the ACM on Computer Graphics and Interactive Techniques 1(2), article 25, 2018 (HPG 2018), `doi:10.1145/3233305 <https://doi.org/10.1145/3233305>`__.
  A light hierarchy for choosing among many lights. Cited in :doc:`lighting`.
- Eric Heitz, Stephen Hill and Morgan McGuire, `Combining Analytic Direct Illumination and Stochastic Shadows <https://research.nvidia.com/publication/2018-05_Combining-Analytic-Direct>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2018, `doi:10.1145/3190834.3190852 <https://doi.org/10.1145/3190834.3190852>`__. The ratio estimator that separates an analytic unshadowed
  term from a stochastic visibility. Cited in :doc:`lighting`.
- Eric Heitz, Laurent Belcour, V. Ostromoukhov, David Coeurjolly and Jean-Claude Iehl, "A Low-Discrepancy Sampler that Distributes Monte Carlo Errors as a Blue Noise in Screen Space",
  ACM SIGGRAPH 2019 Talks, `doi:10.1145/3306307.3328191 <https://doi.org/10.1145/3306307.3328191>`__. A Sobol sampler with a precomputed ranking and scrambling tile, so the error of
  one sample a pixel is blue noise. Added.
- Eric Heitz and Laurent Belcour, "Distributing Monte Carlo Errors as a Blue Noise in Screen Space by Permuting Pixel Seeds Between Frames", Computer Graphics Forum 38(4)
  (Eurographics Symposium on Rendering 2019), pp. 149-158, `doi:10.1111/cgf.13778 <https://doi.org/10.1111/cgf.13778>`__. Permuting per-pixel seeds each frame keeps the error blue in time. Added.
- Jorge Jimenez, `Next Generation Post Processing in Call of Duty: Advanced Warfare <https://advances.realtimerendering.com/s2014/index.html>`__, SIGGRAPH 2014,
  Advances in Real-Time Rendering course (`the author's post <https://www.iryoku.com/next-generation-post-processing-in-call-of-duty-advanced-warfare/>`__). Interleaved gradient noise
  and a bloom made of a pyramidal filter hierarchy. Cited in :doc:`reflections` and :doc:`post`.
- Martin Roberts, `The Unreasonable Effectiveness of Quasirandom Sequences <https://extremelearning.com.au/unreasonable-effectiveness-of-quasirandom-sequences/>`__, 2018 (web article).
  The R2 sequence the reflection trace advances each frame and the dither of the vegetation levels is made of. Cited in :doc:`reflections` and :doc:`animation`.
- J. H. Halton, "On the efficiency of certain quasi-random sequences of points in evaluating multi-dimensional integrals", Numerische Mathematik 2, 1960, pp. 84-90,
  `doi:10.1007/BF01386213 <https://doi.org/10.1007/BF01386213>`__. The radical-inverse sequence the jitter uses. Cited in :doc:`temporal`.
- Holger Dammertz, Daniel Sewtz, Johannes Hanika and Hendrik P. A. Lensch, `Edge-Avoiding A-Trous Wavelet Transform for fast Global Illumination Filtering
  <https://www.uni-ulm.de/fileadmin/website_uni_ulm/iui.inst.100/institut/Papers/atrousGIfilter.pdf>`__, High Performance Graphics 2010, pp. 67-75,
  `doi:10.2312/EGGH/HPG10/067-075 <https://doi.org/10.2312/EGGH/HPG10/067-075>`__. The edge-stopping à-trous filter of the sampled shadows and the bounce light.
  Cited in :doc:`lighting` and :doc:`global-illumination`.
- Christoph Schied, Anton Kaplanyan, Chris Wyman, Anjul Patney, Chakravarty R. Alla Chaitanya, John Burgess, Shiqiu Liu, Carsten Dachsbacher, Aaron Lefohn and Marco Salvi,
  `Spatiotemporal Variance-Guided Filtering: Real-Time Reconstruction for Path-Traced Global Illumination <https://research.nvidia.com/labs/rtr/publication/schied2017spatiotemporal>`__,
  High Performance Graphics 2017, `doi:10.1145/3105762.3105770 <https://doi.org/10.1145/3105762.3105770>`__ (SVGF). Temporal accumulation and a variance-guided à-trous filter for one path a pixel.
  Cited in :doc:`lighting`, :doc:`reflections` and :doc:`global-illumination`.
- Christoph Schied, Christoph Peters and Carsten Dachsbacher, `Gradient Estimation for Real-time Adaptive Temporal Filtering <https://momentsingraphics.de/HPG2018.html>`__,
  Proceedings of the ACM on Computer Graphics and Interactive Techniques 1(2), article 24, 2018 (HPG 2018), `doi:10.1145/3233301 <https://doi.org/10.1145/3233301>`__ (A-SVGF).
  Temporal gradients that set the accumulation factor of each pixel. Added.

Shadows
-------

- Lance Williams, `Casting curved shadows on curved surfaces <https://doi.org/10.1145/965139.807402>`__, Computer Graphics 12(3), SIGGRAPH 1978, pp. 270-274. The shadow map.
  Cited in :doc:`lighting`.
- William T. Reeves, David H. Salesin and Robert L. Cook, `Rendering antialiased shadows with depth maps <https://doi.org/10.1145/37402.37435>`__, Computer Graphics 21(4),
  SIGGRAPH 1987, pp. 283-291. Percentage-closer filtering. Cited in :doc:`lighting`.
- Randima Fernando, `Percentage-closer soft shadows <https://developer.download.nvidia.com/shaderlibrary/docs/shadow_PCSS.pdf>`__, ACM SIGGRAPH 2005 Sketches, p. 35,
  `doi:10.1145/1187112.1187153 <https://doi.org/10.1145/1187112.1187153>`__. The blocker search and variable kernel. Cited in :doc:`lighting`.
- William Donnelly and Andrew Lauritzen, `Variance Shadow Maps <https://doi.org/10.1145/1111411.1111440>`__, Symposium on Interactive 3D Graphics and Games (I3D) 2006, pp. 161-165.
  Filterable shadow maps and their light bleeding. Cited in :doc:`lighting`.
- Rouslan Dimitrov, `Cascaded Shadow Maps <https://developer.download.nvidia.com/SDK/10/opengl/src/cascaded_shadow_maps/doc/cascaded_shadow_maps.pdf>`__, NVIDIA white paper, 2007.
  Splits and fitting of the slices. Cited in :doc:`lighting`.

Reflections and occlusion
-------------------------

- Yasin Uludag, "Hi-Z Screen-Space Cone-Traced Reflections", in Wolfgang Engel (ed.), *GPU Pro 5: Advanced Rendering Techniques*, A K Peters/CRC Press, 2014.
  The depth pyramid and its traversal. Cited in :doc:`reflections`.
- Tomasz Stachowiak and Yasin Uludag, `Stochastic Screen-Space Reflections <https://advances.realtimerendering.com/s2015/index.html>`__, SIGGRAPH 2015,
  Advances in Real-Time Rendering in Games course. Half-size rays, importance sampling and filtering of neighbours' rays. Cited in :doc:`reflections`.
- Morgan McGuire and Michael Mara, `Efficient GPU Screen-Space Ray Tracing <https://jcgt.org/published/0003/04/04/paper.pdf>`__, Journal of Computer Graphics Techniques 3(4), 2014,
  pp. 73-85. The linear screen-space march that a pyramid march replaces. Cited in :doc:`reflections`.
- Colin Barré-Brisebois, Henrik Halén, Graham Wihlidal, Andrew Lauritzen, Jasper Bekkers, Tomasz Stachowiak and Johan Andersson, "Hybrid Rendering for Real-Time Ray Tracing", in
  Eric Haines and Tomas Akenine-Möller (eds.), *Ray Tracing Gems*, Apress, 2019, chapter 25, pp. 437-473,
  `doi:10.1007/978-1-4842-4427-2_25 <https://doi.org/10.1007/978-1-4842-4427-2_25>`__. Traced shadows, occlusion and reflections combined with raster passes. Cited in :doc:`reflections`.
- Sébastien Lagarde and Antoine Zanuttini, `Local Image-based Lighting with Parallax-corrected Cubemaps <https://doi.org/10.1145/2343045.2343094>`__, SIGGRAPH 2012 Talks.
  Box-projected cube maps. Cited in :doc:`reflections`.
- Jorge Jimenez, Xian-Chun Wu, Angelo Pesce and Adrian Jarabo, `Practical Real-Time Strategies for Accurate Indirect Occlusion
  <https://www.iryoku.com/downloads/Practical-Realtime-Strategies-for-Accurate-Indirect-Occlusion.pdf>`__, SIGGRAPH 2016 course "Physically Based Shading in Theory and Practice",
  Activision technical memo ATVI-TR-19-01 (GTAO). Ground-truth ambient occlusion, the multi-bounce fit and specular occlusion. Cited in :doc:`reflections`.
- Chris Oat and Pedro V. Sander, `Ambient Aperture Lighting <https://cse.hkust.edu.hk/~psander/docs/aperture.pdf>`__, Symposium on Interactive 3D Graphics and Games (I3D) 2007, pp. 61-64.
  The overlap of a visibility cone and a lobe. Cited in :doc:`reflections`.
- Louis Bavoil, Miguel Sainz and Rouslan Dimitrov, `Image-Space Horizon-Based Ambient Occlusion <https://developer.download.nvidia.cn/presentations/2008/SIGGRAPH/HBAO_SIG08b.pdf>`__,
  ACM SIGGRAPH 2008 Talks, `doi:10.1145/1401032.1401061 <https://doi.org/10.1145/1401032.1401061>`__. The horizon search GTAO refines. Cited in :doc:`reflections`.
- Daniel Wright, `Dynamic Occlusion with Signed Distance Fields <https://advances.realtimerendering.com/s2015/DynamicOcclusionWithSignedDistanceFields.pdf>`__, SIGGRAPH 2015,
  Advances in Real-Time Rendering in Games course. Occlusion and shadows from distance fields. Cited in :doc:`reflections`.

Global illumination
-------------------

- Zander Majercik, Jean-Philippe Guertin, Derek Nowrouzezahrai and Morgan McGuire, `Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields
  <https://jcgt.org/published/0008/02/01/>`__, Journal of Computer Graphics Techniques 8(2), 2019, pp. 1-30 (DDGI). Probe volumes updated by rays, with visibility moments.
  Cited in :doc:`global-illumination`.
- Anton Kaplanyan and Carsten Dachsbacher, `Cascaded Light Propagation Volumes for Real-Time Indirect Illumination <https://doi.org/10.1145/1730804.1730821>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2010, pp. 99-107. A propagated spherical-harmonic grid with no precomputation. Cited in :doc:`global-illumination`.
- Cyril Crassin, Fabrice Neyret, Miguel Sainz, Simon Green and Elmar Eisemann, `Interactive Indirect Illumination Using Voxel Cone Tracing
  <https://research.nvidia.com/labs/rtr/publication/crassin2011givoxels/>`__, Computer Graphics Forum 30(7), Pacific Graphics 2011, pp. 1921-1930,
  `doi:10.1111/j.1467-8659.2011.02063.x <https://doi.org/10.1111/j.1467-8659.2011.02063.x>`__. Cone tracing through a voxel octree. Cited in :doc:`global-illumination` and :doc:`ray-scene`.
- Daniel Wright, Krzysztof Narkowicz and Patrick Kelly, `Lumen: Real-time Global Illumination in Unreal Engine 5
  <https://advances.realtimerendering.com/s2022/SIGGRAPH2022-Advances-Lumen-Wright%20et%20al.pdf>`__, SIGGRAPH 2022, Advances in Real-Time Rendering in Games course.
  Screen probes, a world radiance cache, and tracing in software by default and in hardware as an option. Cited in :doc:`global-illumination` and :doc:`ray-scene`.
- H. Halén, A. Brinck, K. Hayward and X. Bei, `Global Illumination Based on Surfels
  <https://www.advances.realtimerendering.com/s2021/SIGGRAPH%20Advances%202021%20-%20Surfel%20GI.pdf>`__, SIGGRAPH 2021, Advances in Real-Time Rendering in Games course.
  Irradiance cached on surfels placed where geometry is visible. Cited in :doc:`global-illumination`.
- Yaobin Ouyang, Shiqiu Liu, Markus Kettunen, Matt Pharr and Jacopo Pantaleoni, `ReSTIR GI: Path Resampling for Real-Time Path Tracing
  <https://research.nvidia.com/publication/2021-06_restir-gi-path-resampling-real-time-path-tracing>`__, Computer Graphics Forum 40(8), High Performance Graphics 2021, pp. 17-29,
  `doi:10.1111/cgf.14378 <https://doi.org/10.1111/cgf.14378>`__. Reusing indirect paths across pixels and frames. Cited in :doc:`global-illumination`.

Ray tracing and acceleration structures
---------------------------------------

- Tomas Möller and Ben Trumbore, `Fast, Minimum Storage Ray-Triangle Intersection <https://doi.org/10.1080/10867651.1997.10487468>`__, Journal of Graphics Tools 2(1), 1997, pp. 21-28.
  The leaf test of the ray-scene example. Cited in :doc:`ray-scene`.
- J. David MacDonald and Kellogg S. Booth, "Heuristics for ray tracing using space subdivision", The Visual Computer 6(3), 1990, pp. 153-166,
  `doi:10.1007/BF01911006 <https://doi.org/10.1007/BF01911006>`__. The surface area heuristic for space subdivision. Cited in :doc:`ray-scene`.
- Ingo Wald, `On fast Construction of SAH-based Bounding Volume Hierarchies <https://www.sci.utah.edu/~wald/Publications/2007/ParallelBVHBuild/fastbuild.pdf>`__,
  IEEE Symposium on Interactive Ray Tracing 2007, pp. 33-40, `doi:10.1109/RT.2007.4342588 <https://doi.org/10.1109/RT.2007.4342588>`__. The binned SAH build. Cited in :doc:`ray-scene`.
- Ingo Wald, Solomon Boulos and Peter Shirley, `Ray Tracing Deformable Scenes using Dynamic Bounding Volume Hierarchies <https://www.sci.utah.edu/~wald/Publications/2007/DynBVH/togbvh.pdf>`__,
  ACM Transactions on Graphics 26(1), article 6, 2007, `doi:10.1145/1189762.1206075 <https://doi.org/10.1145/1189762.1206075>`__. Refit and rebuild for moving geometry. Cited in :doc:`ray-scene`.
- Tero Karras, `Maximizing Parallelism in the Construction of BVHs, Octrees, and k-d Trees <https://doi.org/10.2312/EGGH/HPG12/033-037>`__, High Performance Graphics 2012, pp. 33-37.
  A BVH built in parallel on a GPU from a Morton-code radix tree. Cited in :doc:`ray-scene`.
- Daniel Meister, Shinji Ogaki, Carsten Benthin, Michael J. Doyle, Michael Guthe and Jiří Bittner, `A Survey on Bounding Volume Hierarchies for Ray Tracing
  <https://doi.org/10.1111/cgf.142662>`__, Computer Graphics Forum 40(2), Eurographics 2021 STAR, pp. 683-712. Build, update and traversal methods in one place. Cited in :doc:`ray-scene`.
- Timo Aila and Samuli Laine, `Understanding the Efficiency of Ray Traversal on GPUs <https://research.nvidia.com/publication/2009-08_understanding-efficiency-ray-traversal-gpus>`__,
  High Performance Graphics 2009, pp. 145-149, `doi:10.1145/1572769.1572792 <https://doi.org/10.1145/1572769.1572792>`__. What limits a software traversal kernel. Cited in :doc:`ray-scene`.
- John C. Hart, `Sphere tracing: a geometric method for the antialiased ray tracing of implicit surfaces <https://doi.org/10.1007/s003710050084>`__, The Visual Computer 12(10), 1996,
  pp. 527-545. Ray marching a distance field. Cited in :doc:`ray-scene`.
- Daniel Koch, Tobias Hector, Joshua Barczak and Eric Werness, `Ray Tracing In Vulkan <https://www.khronos.org/blog/ray-tracing-in-vulkan>`__, Khronos blog, 17 March 2020.
  Ray queries against ray tracing pipelines, and the extension set. Cited in :doc:`ray-scene`.
- Microsoft, `DirectX Raytracing (DXR) Functional Spec <https://microsoft.github.io/DirectX-Specs/d3d/Raytracing.html>`__. Inline raytracing (``RayQuery``) as the DirectX name for the Vulkan ray query.
  Cited in :doc:`ray-scene`.
- Adam Marrs, Peter Shirley and Ingo Wald (eds.), `Ray Tracing Gems II: Next Generation Real-Time Rendering with DXR, Vulkan, and OptiX
  <https://doi.org/10.1007/978-1-4842-7185-8>`__, Apress, 2021 (open access). A collection of articles on ray tracing with DXR, Vulkan and OptiX. Added.

Temporal methods and upscaling
------------------------------

- Lei Yang, Diego Nehab, Pedro V. Sander, Pitchaya Sitthi-amorn, Jason Lawrence and Hugues Hoppe, `Amortized Supersampling <https://hhoppe.com/proj/supersample/>`__,
  ACM Transactions on Graphics 28(5), article 135, SIGGRAPH Asia 2009, `doi:10.1145/1618452.1618481 <https://doi.org/10.1145/1618452.1618481>`__.
  Reprojection of shading samples across frames at sub-pixel precision. Cited in :doc:`temporal`.
- Robert Herzog, Elmar Eisemann, Karol Myszkowski and Hans-Peter Seidel, `Spatio-Temporal Upsampling on the GPU <https://doi.org/10.1145/1730804.1730819>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2010, pp. 91-98. Motion-compensated filtering over time with geometry-aware upsampling. Cited in :doc:`temporal`.
- Brian Karis, `High-Quality Temporal Supersampling <https://advances.realtimerendering.com/s2014/index.html>`__, SIGGRAPH 2014, Advances in Real-Time Rendering in Games course
  (the slides are the PowerPoint file ``epic/TemporalAA.pptx`` on that page). The neighbourhood clamp and the structure of a game's temporal anti-aliasing.
  Cited in :doc:`geometry` and :doc:`temporal`.
- Marco Salvi, `slides on temporal supersampling <https://developer.download.nvidia.com/gameworks/events/GDC2016/msalvi_temporal_supersampling.pdf>`__, NVIDIA, GDC 2016.
  Variance clipping: the colour box from the first two moments of the neighbourhood. Cited in :doc:`temporal`.
- Lasse Jon Fuglsang Pedersen, `Temporal Reprojection Anti-Aliasing in INSIDE <https://www.gdcvault.com/play/1022970>`__, GDC 2016. The stages of a shipped resolve, with disocclusion and trailing artefacts.
  Cited in :doc:`temporal`.
- Lei Yang, Shiqiu Liu and Marco Salvi, `A Survey of Temporal Antialiasing Techniques <https://doi.org/10.1111/cgf.14018>`__, Computer Graphics Forum 39(2), Eurographics 2020 STAR,
  pp. 607-621. History reprojection, rejection and clamping, and upsampling in one survey. Cited in :doc:`temporal`.
- Timothy Lottes, `FXAA <https://developer.download.nvidia.com/assets/gamedev/files/sdk/11/FXAA_WhitePaper.pdf>`__, NVIDIA white paper, 2009. The one-pass luminance filter. Cited in :doc:`temporal`.
- Alexander Reshetov, `Morphological Antialiasing <https://doi.org/10.1145/1572769.1572787>`__, High Performance Graphics 2009, pp. 109-116. Edge shapes found in the image. Cited in :doc:`temporal`.
- Jorge Jimenez, Jose I. Echevarria, Tiago Sousa and Diego Gutierrez, `SMAA: Enhanced Subpixel Morphological Antialiasing <https://www.iryoku.com/smaa/>`__, Computer Graphics Forum 31(2),
  Eurographics 2012, pp. 355-364, `doi:10.1111/j.1467-8659.2012.03014.x <https://doi.org/10.1111/j.1467-8659.2012.03014.x>`__.
  Morphological anti-aliasing with temporal and multisample modes. The paper's abstract gives 1.3 ms for SMAA T2x and 2.6 ms for SMAA 4x on a GeForce GTX 470 at 1080p. Cited in :doc:`temporal`.
- AMD, `FidelityFX Super Resolution 2 <https://gpuopen.com/manuals/fsr_sdk/techniques/super-resolution-temporal/>`__, GPUOpen manual. The inputs a temporal upscaler asks of an engine.
  Cited in :doc:`temporal`.
- Intel, `XeSS Super Resolution (XeSS-SR) Developer Guide 2.0 <https://www.intel.com/content/www/us/en/developer/articles/technical/xess-sr-developer-guide.html>`__.
  Inputs, the jitter length rule and the responsive mask. Cited in :doc:`temporal`.
- NVIDIA, `RTX DLSS SDK <https://github.com/NVIDIA/DLSS>`__. The public repository of the DLSS SDK and its programming guide. Cited in :doc:`temporal`.
- Epic Games, `Temporal Super Resolution in Unreal Engine <https://dev.epicgames.com/documentation/en-us/unreal-engine/temporal-super-resolution-in-unreal-engine>`__.
  A platform-agnostic temporal upscaler, with its settings and trade-offs. Cited in :doc:`temporal`.
- Lei Xiao, Salah Nouri, Matt Chapman, Alexander Fix, Douglas Lanman and Anton Kaplanyan, `Neural Supersampling for Real-time Rendering <https://doi.org/10.1145/3386569.3392376>`__,
  ACM Transactions on Graphics 39(4), article 142, SIGGRAPH 2020. A network that upsamples 4 by 4 per axis from colour, depth and motion. Cited in :doc:`temporal`.
- Jalal Eddine El Mansouri, `Rendering Rainbow Six Siege <https://gdcvault.com/play/1023287/Rendering-Rainbow-Six-Siege>`__, GDC 2016. Checkerboard rendering in a shipped game.
  Cited in :doc:`temporal`.
- Graham Wihlidal, `4K Checkerboard in Battlefield 1 and Mass Effect Andromeda <https://www.slideshare.net/slideshow/4k-checkerboard-in-battlefield-1-and-mass-effect-andromeda/>`__,
  GDC 2017. Checkerboard rendering integrated with temporal anti-aliasing and dynamic resolution. Cited in :doc:`temporal`.

Volumes and transparency
------------------------

- Nelson Max, `Optical Models for Direct Volume Rendering <https://doi.org/10.1109/2945.468400>`__, IEEE Transactions on Visualization and Computer Graphics 1(2), 1995, pp. 99-108.
  The optical models for volumes that absorb, glow, reflect or scatter. Cited in :doc:`media`.
- L. G. Henyey and J. L. Greenstein, `Diffuse Radiation in the Galaxy <https://articles.adsabs.harvard.edu/pdf/1941ApJ....93...70H>`__, The Astrophysical Journal 93, 1941, pp. 70-83.
  The phase function the fog and the sun's glow use. Cited in :doc:`media`.
- Jan Novák, Iliyan Georgiev, Johannes Hanika and Wojciech Jarosz, `Monte Carlo Methods for Volumetric Light Transport Simulation <https://doi.org/10.1111/cgf.13383>`__,
  Computer Graphics Forum 37(2), Eurographics 2018 STAR, pp. 551-576. A survey of Monte Carlo light transport in media, covering what a single-scattering grid leaves out. Cited in :doc:`media`.
- Bartłomiej Wronski, `Volumetric Fog: Unified compute shader based solution to atmospheric scattering
  <https://www.advances.realtimerendering.com/s2014/wronski/bwronski_volumetric_fog_siggraph2014.pdf>`__, SIGGRAPH 2014, Advances in Real-Time Rendering in 3D Graphics and Games course.
  A frustum-aligned 3D texture lit in compute shaders and integrated in one march, independent of the number of lights. Cited in :doc:`media`.
- Sébastien Hillaire, `Physically Based and Unified Volumetric Rendering in Frostbite <https://www.slideshare.net/DICEStudio/physically-based-and-unified-volumetric-rendering-in-frostbite>`__,
  SIGGRAPH 2015, Advances in Real-Time Rendering in Games course. Froxel volumes of extinction and scattering, and the integral of a slice's light against its transmittance (slide 28).
  Cited in :doc:`media`.
- Sébastien Hillaire, `Physically Based Sky, Atmosphere and Cloud Rendering in Frostbite <https://www.slideshare.net/DICEStudio/physically-based-sky-atmosphere-and-cloud-rendering-in-frostbite>`__,
  SIGGRAPH 2016, Physically Based Shading in Theory and Practice course. The sky and aerial perspective. It repeats the in-slice integral of the 2015 talk, which ``fog_integrate.slang`` cites.
  Cited in :doc:`media`.
- Morgan McGuire and Louis Bavoil, `Weighted Blended Order-Independent Transparency <https://www.jcgt.org/published/0002/02/09/paper.pdf>`__, Journal of Computer Graphics Techniques 2(2), 2013,
  pp. 122-141. The two targets, the composite and the weight functions. Cited in :doc:`media`.
- Morgan McGuire and Michael Mara, `A Phenomenological Scattering Model for Order-Independent Transparency <https://research.nvidia.com/publication/2016-02_phenomenological-scattering-model-order-independent-transparency>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2016, pp. 149-158, `doi:10.1145/2856400.2856418 <https://doi.org/10.1145/2856400.2856418>`__.
  Coloured transmission, diffusion and refraction for order-independent transparency. Cited in :doc:`media`.
- Cedrick Münstermann, Stefan Krumpen, Reinhard Klein and Christoph Peters, `Moment-Based Order-Independent Transparency <https://cg.ivd.kit.edu/mboit.php>`__,
  Proceedings of the ACM on Computer Graphics and Interactive Techniques 1(1), article 7, I3D 2018, `doi:10.1145/3203206 <https://doi.org/10.1145/3203206>`__.
  Transparency from moments of the transmittance function stored in additive targets. Cited in :doc:`media`.
- Cass Everitt, `Interactive Order-Independent Transparency <https://developer.download.nvidia.com/assets/gamedev/docs/OrderIndependentTransparency.pdf>`__, NVIDIA white paper, 2001.
  Depth peeling. Cited in :doc:`media`.
- Jason C. Yang, Justin Hensley, Holger Grün and Nicolas Thibieroz, `Real-Time Concurrent Linked List Construction on the GPU <https://doi.org/10.1111/j.1467-8659.2010.01725.x>`__,
  Computer Graphics Forum 29(4), Eurographics Symposium on Rendering 2010, pp. 1297-1304. Per-pixel linked lists for exact transparency. Cited in :doc:`media`.
- Eric Enderton, Erik Sintorn, Peter Shirley and David Luebke, `Stochastic Transparency <https://research.nvidia.com/publication/2011-08_stochastic-transparency>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2010, pp. 157-164, `doi:10.1145/1730804.1730830 <https://doi.org/10.1145/1730804.1730830>`__, and IEEE Transactions on Visualization
  and Computer Graphics 17(8), 2011, pp. 1036-1047. Transparency by random coverage of a pixel's samples. Cited in :doc:`media`.
- Natalya Tatarchuk and John Isidoro, "Artist-Directable Real-Time Rain Rendering in City Environments", Eurographics Workshop on Natural Phenomena 2006, pp. 61-73,
  `doi:10.2312/NPH/NPH06/061-073 <https://doi.org/10.2312/NPH/NPH06/061-073>`__. The course-notes copy is `chapter 3 of the SIGGRAPH 2006 course
  <https://advances.realtimerendering.com/s2006/Chapter3-Artist-Directable_Real-Time_Rain_Rendering_in_City_Environments.pdf>`__. A rain system with ripples and puddles on streets. Cited in :doc:`media`.
- Juan Guardado and Daniel Sánchez-Crespo, `Rendering Water Caustics <https://developer.nvidia.com/gpugems/gpugems/part-i-natural-effects/chapter-2-rendering-water-caustics>`__,
  *GPU Gems*, Addison-Wesley, 2004, chapter 2. A texture-based caustic for a water surface. Cited in :doc:`media`.

Post-processing and tone mapping
--------------------------------

- Greg Spencer, Peter Shirley, Kurt Zimmerman and Donald P. Greenberg, `Physically-Based Glare Effects for Digital Images <https://w1.graphics.cornell.edu/pubs/1995/SSZG95.pdf>`__,
  SIGGRAPH 95, pp. 325-334, `doi:10.1145/218380.218466 <https://doi.org/10.1145/218380.218466>`__. A measured point spread function for glare, applied by convolution. Cited in :doc:`post`.
- Erik Reinhard, Michael Stark, Peter Shirley and James Ferwerda, `Photographic Tone Reproduction for Digital Images <https://doi.org/10.1145/566570.566575>`__, SIGGRAPH 2002, pp. 267-276.
  The simple and the photographic Reinhard operators. Cited in :doc:`post`.
- John Hable, `Filmic Tonemapping Operators <http://filmicworlds.com/blog/filmic-tonemapping-operators/>`__, Filmic Worlds, 5 May 2010. The Uncharted 2 curve with its parameters, beside Reinhard and Hejl's.
  Cited in :doc:`post`.
- Krzysztof Narkowicz, `ACES Filmic Tone Mapping Curve <https://knarkowicz.wordpress.com/2016/01/06/aces-filmic-tone-mapping-curve/>`__, 6 January 2016.
  The five-constant fit the engine uses as ``aces_narkowicz``. Cited in :doc:`post`.
- Matt Pettineo and David Neubelt, `BakingLab, ACES.hlsl <https://github.com/TheRealMJP/BakingLab/blob/master/BakingLab/ACES.hlsl>`__, MIT licence. Stephen Hill's fit of the ACES curve with its two matrices,
  which is ``aces_hill``. Cited in :doc:`post`.
- Khronos Group, `PBR Neutral Tone Mapper <https://github.com/KhronosGroup/ToneMapping/tree/main/PBR_Neutral>`__. The curve that keeps base colours as authored, with a GLSL implementation.
  Cited in :doc:`post`.
- Troy Sobotka, `AgX <https://github.com/sobotka/AgX>`__. The repository of the AgX display transform's OpenColorIO configuration and look-up tables. Cited in :doc:`post`.
- Daniel Rákos, `Efficient Gaussian blur with linear sampling <http://rastergrid.com/blog/2010/09/efficient-gaussian-blur-with-linear-sampling/>`__, RasterGrid, 7 September 2010.
  The merging of two taps into one linear read that ``bloomkernel.taps`` uses. Cited in :doc:`post`.
- Marius Bjørge, `Bandwidth-Efficient Rendering
  <https://community.arm.com/cfs-file/__key/communityserver-blogs-components-weblogfiles/00-00-00-20-66/siggraph2015_2D00_mmg_2D00_marius_2D00_slides.pdf>`__,
  SIGGRAPH 2015, Moving Mobile Graphics course. Dual filtering, a down and up filter chain, for blur and bloom. Cited in :doc:`post`.
- Bruno Opsenica, `Automatic Exposure Using a Luminance Histogram <https://bruop.github.io/exposure/>`__, 19 April 2019. A 256-bin compute histogram and a temporally blended exposure.
  Cited in :doc:`post`.
- Timothy Lottes, `VDR Follow Up: Tonemapping for HDR Signals <https://gpuopen.com/learn/vdr-follow-up-tonemapping-for-hdr-signals/>`__, AMD GPUOpen, 5 October 2016.
  Tone mapping for an HDR signal on an absolute scale, and a curve that keeps channel ratios. Cited in :doc:`post`.

Animation and skinning
----------------------

- Khronos Group, `glTF 2.0 Specification <https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html>`__, section 3.7.3 (skins). The joints, inverse bind matrices and weights the engine reads.
  Cited in :doc:`animation`.
- Ladislav Kavan, Steven Collins, Jiří Žára and Carol O'Sullivan, `Skinning with Dual Quaternions <https://users.cs.utah.edu/~ladislav/kavan07skinning/kavan07skinning.html>`__,
  Symposium on Interactive 3D Graphics and Games (I3D) 2007, pp. 39-46, `doi:10.1145/1230100.1230107 <https://doi.org/10.1145/1230100.1230107>`__.
  The blend of rigid motions that keeps volume where the blend of matrices does not. Cited in :doc:`animation`.
- Alec Jacobson, Zhigang Deng, Ladislav Kavan and J. P. Lewis, `Skinning: Real-time Shape Deformation <https://skinning.org/>`__, SIGGRAPH 2014 course. Direct, automatic and example-based skinning
  methods and their artefacts. Cited in :doc:`animation`.
- J. P. Lewis, Matt Cordner and Nickson Fong, `Pose Space Deformation: A Unified Approach to Shape Interpolation and Skeleton-Driven Deformation <https://doi.org/10.1145/344779.344862>`__,
  SIGGRAPH 2000, pp. 165-172. The example-based correction of skinning's artefacts. Cited in :doc:`animation`.
- Ken Shoemake, `Animating Rotation with Quaternion Curves <https://doi.org/10.1145/325165.325242>`__, Computer Graphics 19(3), SIGGRAPH 1985, pp. 245-254. Spherical interpolation,
  which the clip blend applies to rotations. Cited in :doc:`animation`.
- Bryan Dudash, `Animated Crowd Rendering <https://developer.nvidia.com/gpugems/gpugems3/part-i-geometry/chapter-2-animated-crowd-rendering>`__, in Hubert Nguyen (ed.), *GPU Gems 3*,
  Addison-Wesley, 2008, chapter 2, pp. 39-52. Instanced crowds of figures skinned from a table of joint matrices. Cited in :doc:`animation`.

GPU-driven rendering
--------------------

- Ulrich Haar and Sebastian Aaltonen, `GPU-Driven Rendering Pipelines <https://advances.realtimerendering.com/s2015/aaltonenhaar_siggraph2015_combined_final_footer_220dpi.pdf>`__,
  SIGGRAPH 2015, Advances in Real-Time Rendering in Games course. Cluster culling with a depth pyramid and indirect draws on the GPU, with the crowds of Assassin's Creed Unity as the motivation.
  Cited in :doc:`geometry` and :doc:`animation`.
- Ulf Assarsson and Tomas Möller, `Optimized View Frustum Culling Algorithms for Bounding Boxes <https://doi.org/10.1080/10867651.2000.10487517>`__, Journal of Graphics Tools 5(1), 2000,
  pp. 9-22. The plane-box test of the cull. Cited in :doc:`animation`.
- Christoph Kubisch, `Introduction to Turing Mesh Shaders <https://developer.nvidia.com/blog/introduction-turing-mesh-shaders>`__, NVIDIA Developer Blog, 17 September 2018.
  Task and mesh stages, the alternative to a cull by compute and an indirect draw. Cited in :doc:`animation`.
- Ned Greene, Michael Kass and Gavin Miller, `Hierarchical Z-Buffer Visibility <https://www.cs.princeton.edu/courses/archive/spring01/cs598b/papers/greene93.pdf>`__, SIGGRAPH 1993, pp. 231-238,
  `doi:10.1145/166117.166147 <https://doi.org/10.1145/166117.166147>`__. The depth pyramid used for occlusion culling. Cited in :doc:`geometry`.
- Michael Deering, Stephanie Winner, Bic Schediwy, Chris Duffy and Neil Hunt, `The Triangle Processor and Normal Vector Shader: A VLSI System for High Performance Graphics
  <https://doi.org/10.1145/378456.378468>`__, Computer Graphics 22(4), SIGGRAPH 1988, pp. 21-30. The earliest hardware that shaded after rasterising, the origin of deferred shading. Cited in :doc:`geometry`.
- Christopher A. Burns and Warren A. Hunt, `The Visibility Buffer: A Cache-Friendly Approach to Deferred Shading <https://jcgt.org/published/0002/02/04/>`__,
  Journal of Computer Graphics Techniques 2(2), 2013, pp. 55-69. A buffer of triangle and instance identifiers shaded afterwards, which the engine does not use. Cited in :doc:`geometry`.
- Takahiro Harada, Jay McKee and Jason C. Yang, `Forward+: Bringing Deferred Lighting to the Next Level <https://diglib.eg.org/handle/10.2312/conf.EG2012.short.005-008>`__,
  Eurographics 2012 Short Papers, pp. 5-8. Tile lists of lights read by a forward shader. Cited in :doc:`geometry`.
- Ola Olsson, Markus Billeter and Ulf Assarsson, `Clustered Deferred and Forward Shading <https://research.chalmers.se/en/publication/161725>`__, High Performance Graphics 2012, pp. 87-96,
  `doi:10.2312/EGGH/HPG12/087-096 <https://doi.org/10.2312/EGGH/HPG12/087-096>`__. Tiles divided in depth, which shorten the lists of a scene with depth jumps. Cited in :doc:`geometry` and :doc:`lighting`.
- Nathan Reed, `Depth Precision Visualized <https://www.reedbeta.com/blog/depth-precision-visualized/>`__, 3 July 2015 (also on the NVIDIA Developer blog as "Visualizing Depth Precision").
  Plots the steps of fixed and float depth in the standard and reversed range. Cited in :doc:`geometry`.
- Zina H. Cigolle, Sam Donow, Daniel Evangelakos, Michael Mara, Morgan McGuire and Quirin Meyer, `A Survey of Efficient Representations for Independent Unit Vectors
  <https://jcgt.org/published/0003/02/01/>`__, Journal of Computer Graphics Techniques 3(2), 2014, pp. 1-30. Octahedral and other codes compared by error and cost, with GLSL for each.
  Cited in :doc:`geometry`.

Vulkan and tools
----------------

- Khronos Group, Vulkan reference pages for `VK_KHR_acceleration_structure <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_acceleration_structure.html>`__,
  `VK_KHR_ray_query <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_ray_query.html>`__,
  `VK_KHR_ray_tracing_pipeline <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_ray_tracing_pipeline.html>`__ and
  `VK_EXT_opacity_micromap <https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_opacity_micromap.html>`__. The extensions the device code uses, and the one it names as an alternative.
  Cited in :doc:`ray-scene`.
- Khronos Group, Vulkan Specification, chapters `Acceleration Structures <https://docs.vulkan.org/spec/latest/chapters/accelstructures.html>`__ and
  `Ray Traversal <https://docs.vulkan.org/spec/latest/chapters/raytraversal.html>`__. The normative rules for building structures and for ray query semantics. Added.
- Khronos Group, `SPV_KHR_ray_query <https://github.khronos.org/SPIRV-Registry/extensions/KHR/SPV_KHR_ray_query.html>`__ (SPIR-V extension) and
  `GLSL_EXT_ray_query <https://github.com/KhronosGroup/GLSL/blob/main/extensions/ext/GLSL_EXT_ray_query.txt>`__. The instruction set and the GLSL syntax that a Slang ``RayQuery`` compiles to. Added.
- Khronos Group, `Vulkan Documentation Project <https://docs.vulkan.org/spec/latest/index.html>`__, with the `Vulkan Guide <https://docs.vulkan.org/guide/latest/>`__ and its
  `ray tracing page <https://docs.vulkan.org/guide/latest/extensions/ray_tracing.html>`__. The specification and the guide the device layer is written against. Added.
- Shader Slang, `Slang User's Guide <https://shader-slang.org/slang/user-guide/>`__ and the standard library reference for
  `RayQuery <https://shader-slang.org/stdlib-reference/types/rayquery-03/index>`__. The language of every shader under ``shaders/slang/``, and the type that traces a ray inline. Added.
- J. Sjoholm, `Best Practices for Using NVIDIA RTX Ray Tracing (Updated) <https://developer.nvidia.com/blog/best-practices-for-using-nvidia-rtx-ray-tracing-updated/>`__,
  NVIDIA Technical Blog, 25 July 2022. Acceleration structure builds, instancing, culling flags and what costs time in a trace. Added.
- AMD GPUOpen, `RDNA Performance Guide <https://gpuopen.com/learn/rdna-performance-guide/>`__, 22 March 2023. Ray tracing section: culling flags, triangle orientation, and build time against trace time. Added.
- Ben Houston, `GTA 6 Graphics Rendering: What We Know So Far <https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>`__, 28 November 2026. A reconstruction by its author
  of how the game renders a frame, not a published pipeline. The engine has traced shadows once a pixel, hybrid reflections, bounce light with a world cache, froxel fog,
  neon and emissive lights and weather because ``plans/RT-REALTIME-PARITY.md`` took the reconstruction as a goal. Added.
