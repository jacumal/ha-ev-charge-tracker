# Contributing to ChargeTrack

Thanks for helping make EV charging analytics more useful.

1. Open a bug/feature issue with a reproducible use case. Please use synthetic sensor values and avoid identifying home data.
2. Fork and create a branch from main. Preserve the integration domain, entity unique IDs, history and existing resource URL. Do not change raw charging measurements when correcting classifications or cost metadata.
3. Add a focused regression test for behavior changes; cover AC/DC, domestic/public, stale/missing signals and restart recovery as applicable.
4. Use the supported Home Assistant Core version in the release workflow and run the Python, JavaScript and browser suites before submitting a PR. Update both English and Spanish translations and user documentation.
5. Declare the origin and redistribution permission for any new graphic, font or other asset. Do not add images copied from a manufacturer or another protected property unless redistribution is authorized.

The project requires HACS and hassfest validation without ignored checks for catalog submissions. Releases are cut only after main CI is green.
