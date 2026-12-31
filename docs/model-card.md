# Sindh change classifier

## Purpose and imagery

This experiment asks whether a pixel neighborhood gained a blue or cyan appearance between two rendered optical images. It supports visual review of one specific image pair. It has no ground survey, physical water-depth measurements, building damage labels or independent disaster event for validation.

The source is [Devastating Floods in Pakistan](https://science.nasa.gov/earth/earth-observatory/devastating-floods-in-pakistan-150279/), NASA Earth Observatory images by Joshua Stevens using Landsat data from the U.S. Geological Survey. The article identifies the two false-color views as Landsat 8 on 4 August and Landsat 9 on 28 August 2022. Only the Landsat pair is used. The source products are rendered JPEGs, with no geotransform assumed here. [NASA Earth imagery reuse guidance](https://science.nasa.gov/earth/faq/).

| View | Original file | SHA-256 of downloaded JPEG |
| --- | --- | --- |
| Earlier | [4 August](https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/150000/150279/pakistan_oli_2022216_lrg.jpg) | `972f1640494c77b1bf2420fc419e9982328b8a9c164338c767af86db3c24f87f` |
| Later | [28 August](https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/150000/150279/pakistan_oli2_2022240_lrg.jpg) | `3cf773ab26348a96738131b715a56c9667480dd04b19e3b95bb365ed4cc6f37e` |

Both 6,271 × 8,149 originals were decoded with OpenCV 4.11 using IMREAD_REDUCED_COLOR_4, resized using INTER_AREA to 1,080 × 1,404 and encoded as WebP at quality 88. The overlay, point annotations and scores are project outputs. Hashes for the exact training inputs are in [metrics.json](../examples/metrics.json).

## Labels and split

Selected grid points were labeled by visual inspection of the paired images before fitting. Positive examples show a new blue or cyan appearance. Negative examples include land, cloud and areas that already appeared blue. Unclear examples were omitted. The selected locations are not a random sample. Labels can be subjective and the easier locations may be overrepresented.

Grid coordinates are zero-based from the upper left. Column A starts at x = 30. Each column and row advances by 60 pixels. Training row 0 starts at y = 30 and test row 0 starts at y = 770. The largest possible training y is 630. No 9 × 9 feature window crosses the split. The southern set contains 28 positives and 51 negatives. These points share the same event, image processing and acquisition dates as the training set. Spatial separation does not test generalization to new events.

## Model and baseline

Each date is smoothed with a 9 × 9 Gaussian kernel at sigma 2. The 11 features include the six normalized rendered channels, blue minus the larger of red and green for each date, change in this blue contrast, green loss and mean absolute change in the smoothed channels. These are display colors, not calibrated reflectance bands.

The training script standardizes features on training points only and fits class-balanced logistic regression with C = 0.7. Standardization is folded into the published coefficients and intercept. Inference applies a sigmoid with a score cutoff of 0.50. A smoothed absolute difference below 0.025 suppresses nearly unchanged neighborhoods. The score is uncalibrated.

The comparison method averages the absolute channel differences and then smooths with the same kernel. Its cutoff of 0.16 was selected for maximal training F1 over thresholds from 0.01 through 0.49. Both evaluations use the same 79 test points. Point IoU is TP / (TP + FP + FN). Neither point metric evaluates the final connected-region boundaries.

## Alignment and mask processing

SIFT descriptors are matched from later to earlier with a two-neighbor distance ratio below 0.78. RANSAC estimates a partial affine transform with a 2.5-pixel inlier tolerance. To accept the estimate, the tool requires at least 10 inliers, at least 30% of candidate matches and a landmark hull covering at least 6% of the scene. The bundled pair produced 33 inliers out of 53, covering about 14.5% of the image. The estimated maximum corner displacement was 0.61 px. This global estimate leaves local distortion unresolved.

Correction is optional and occurs only for offsets above two pixels and no larger than 12% of the shorter side. A four-pixel guard excludes invalid warped margins from scoring. A 3 × 3 elliptical opening and closing suppresses isolated pixels and small holes. Eight-connected regions smaller than 64 pixels are dropped by default. With user-provided bounds, pixel area uses spherical latitude strips with radius 6,371.0088 km.

## Interpreting errors

The classifier missed 7 positive points and flagged 4 negative points. The comparison method missed 4 and flagged 17. In the demo, select **Model & data** to inspect individual classifier mistakes at the recorded cutoff. Those entries stay fixed when the map threshold changes. Dark shadows, changing vegetation, haze, already-water-colored surfaces and mixtures of land and water make visual labels difficult. Do not treat these results as independent evidence of flooding, affected population or infrastructure damage.
