# Layer 3: large artifacts (Zenodo or OSF deposit)

`DEPOSIT_MANIFEST.csv` lists every file that is too large or too heavy for this repository, with its path in the project, size in bytes and SHA-256: model registry files (weights and per-fold checkpoints), large result files, and the simulation inputs in `sim/build` and `sim/build_v2`. The files themselves are not here. They go into one deposit with a DOI, and the repository and the papers cite that DOI.

To check a downloaded file: compute its SHA-256 and compare it with the manifest row. The registry folders also carry their own `MANIFEST.json` files (in `models/registry/`, in this repository) with hashes and library versions.

The deposit is not yet published: its DOI is to be added here.
