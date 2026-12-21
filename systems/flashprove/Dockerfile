# FlashProve 2 (0.20.0) adapter (systems/README.md), built by the Dockerfile rules (STANDARD.md §11.1)
# and following upstream's README.md at the pin ("Hardware and software", routes 4 and 5, the
# install lines at README.md:75-81): Ubuntu 24.04 with g++ 13, make, python3, rustup and xz; CUDA 13.4
# with nvcc; Python 3.12 in a venv with the hash-locked requirements; `./build.sh fetch` for the
# pinned Rust; CUTLASS 4.5.0 out of the pinned flashinfer-python wheel; then `start.py build client
# verifier gpu writer`, the builds of route 5 in its exact mode (start.py:331), and build/dry, which
# run/long/fit.py builds when it is missing (fit.py:70-73). No GPU is needed to build. Lean's
# programs are not here: a CPU job builds them once (lean-build.sh) and sessions load them.
# B1 every FROM by digest; B2 one `fetch` stage, every download in inputs.lock or in
# requirements.txt (hashes); B3 `RUN --network=none` after it; B4 no patch or sed over upstream
# source; B5 /opt/iproofs/inputs.json; B6 the adapter commit and dirty flag as build arguments.
# Build with the systems/ directory as context:
#   docker build --build-arg IPROOFS_ADAPTER_COMMIT=$(git rev-parse HEAD) \
#     --build-arg IPROOFS_ADAPTER_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true) \
#     -f systems/flashprove/Dockerfile systems
#
# CUDA: upstream names "CUDA 13.4 with nvcc" and no install (README.md:70); the Makefile takes nvcc
# 13.4 to 13.9 with g++ 13 (Makefile:17-19) and reads the toolkit's standard layout: the driver's
# link stub at $(CUDA)/lib64/stubs/libcuda.so, the unversioned cuBLASLt and CUPTI libraries in
# $(CUDA)/lib64 and cupti.h in $(CUDA)/include (Makefile:41, 64), which start.py's toolkit() also
# looks for (start.py:174-177). NVIDIA's CUDA 13.4.3 devel image for Ubuntu 24.04 (nvcc 13.4.92) has
# that layout as it is; NVIDIA's PyPI wheels would need links and a stub added. Its tag
# 13.4.3-devel-ubuntu24.04 is index sha256:5626a7d0... (amd64 manifest sha256:cd530dd9...; layers
# of at most 2.7 GB compressed), read from Docker Hub on 2026-12-18.
FROM docker.io/nvidia/cuda@sha256:5626a7d0ecafe3e7c115a452f6b05f20f214f8509346196a7835b205dc5b7fd9 AS fetch
ENV DEBIAN_FRONTEND=noninteractive
# Upstream's apt line (README.md:76), then what our jobs add: git for the job's clone of this
# repository (BOOT), strace for the runner's trace of each verify call's file opens (STANDARD.md
# §6.4), curl, zstd and ca-certificates for the Lean-build job (lean-build.sh: Lean's release
# archive, Lake's clones and Mathlib's cache). The base image's digest anchors the Ubuntu packages
# (AGENTS.md rule 11); NVIDIA's apt list goes, so that apt reads Ubuntu's archive alone. The run
# account (uid 10001, systems/README.md) has a home: upstream keeps caches and marks in it
# (SECURITY.md:5), and a hosted call sets HOME from its passwd entry (harness adapter.py).
RUN rm -f /etc/apt/sources.list.d/cuda*.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
    g++-13 g++ make python3 python3-venv rustup xz-utils git strace curl zstd ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --user-group --create-home --home-dir /opt/flashprove-home --shell /bin/bash adapter \
 && install -d -o 10001 -g 10001 /opt/venv /opt/rustup /opt/cargo
COPY flashprove/inputs.lock flashprove/requirements.txt /fetch/
# The tree belongs to the run account: its programs write out/, build/ and __pycache__ there, and
# run/lean.py build wants lean/, readable/, lean-spec/ and proved/ to have the tree's owner
# (run/lean.py:160-163). "No program here needs root" (SECURITY.md:1): every upstream step below
# runs as that account (README.md:61).
ADD --keep-git-dir=true --chown=10001:10001 https://github.com/anthropics/FlashProve.git#c0b901329435f3060a9b98720529ef1d5575ae69 /src
ADD --checksum=sha256:c7adf826568d61fc1b7d3aadd4cae387a35a138bfc08e2deca2f34ecfa280716 --chown=10001:10001 https://files.pythonhosted.org/packages/00/7d/16237087a2af99086ef4ae9808dff9b24f0a4db4cfd673233836821a32e0/flashinfer_python-0.7.0.post1-py3-none-any.whl /fetch/wheel/
# Rust nightly-2026-02-27 as rustup's dist server lays it out, served to rustup from this folder
# (RUSTUP_DIST_SERVER=file:///fetch/rust), so that upstream's own `./build.sh fetch` installs it:
# rustup checks the manifest against its .sha256 and each component against the manifest.
ADD --checksum=sha256:e6dc08f50b2b3e5d2bc8e6783ce198022bd2788d3c8e09969efd3056fcdb8dc1 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/channel-rust-nightly.toml /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:43112525a70ac18e2764bcf1a3c99dda0f4cbaf55a9afc0591653ee8dca8db78 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/channel-rust-nightly.toml.sha256 /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:ae478fd86186d496a5108b93e486e52717e5a4f4ccf3673de725a0e008d24172 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rustc-nightly-x86_64-unknown-linux-gnu.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:3a6877e0ed21dc898e5bbeaca39b14d9b2e59494d1ee159ec40e91e934647081 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/cargo-nightly-x86_64-unknown-linux-gnu.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:380289c807d22c1c8259d6ce6506e3ce854a8593a85e408ca96d0117d619f340 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rust-std-nightly-x86_64-unknown-linux-gnu.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:5588135148ec0b79b21a11927fe62a65b3b2fc295d4fc4e14b7b1d050d4f6381 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rust-std-nightly-x86_64-unknown-linux-musl.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:019e6ffaebf1eb1b63f5d9404720a05b3824169691e0eedde497e7f30ef355c3 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rust-std-nightly-aarch64-unknown-linux-musl.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:f81fab390ccbfd0f756186dcc20d7a29a52f0d656408a74d586a26084c2afda4 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rust-std-nightly-wasm32-wasip1-threads.tar.xz /fetch/rust/dist/2026-02-27/
ADD --checksum=sha256:a9edaecdb62629377ae64912e11acda132020899cfef2de4a2fa5306f1dd2448 --chown=10001:10001 https://static.rust-lang.org/dist/2026-02-27/rust-src-nightly.tar.xz /fetch/rust/dist/2026-02-27/
# The venv first on PATH is what upstream's `. ~/venv/bin/activate` gives. RUSTUP_HOME, CARGO_HOME
# and CUTLASS (start.py:48; Makefile:8) name image folders, so that a call whose HOME is elsewhere
# (the adapter's prover-side calls) finds the same toolchain and CUTLASS.
ENV HOME=/opt/flashprove-home RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo CUTLASS=/opt/flashprove-home/cutlass \
    PATH=/opt/venv/bin:$PATH
USER 10001
WORKDIR /src
# The pin and its tree digest; requirements.txt is upstream's but for its certifi line (inputs.lock);
# then upstream's venv and install (README.md:77) from it. One layer of about 7 GB (torch 2.9.1 and
# NVIDIA's CUDA 12.8 wheels, 4.2 GB to download), under the registry's 10 GB a layer.
RUN test "$(git -C /src rev-parse HEAD)" = c0b901329435f3060a9b98720529ef1d5575ae69 \
 && test "sha256:$(git -C /src archive --format=tar HEAD | sha256sum | cut -d' ' -f1)" \
         = "$(awk -F'\t' '$1 == "FlashProve" {print $3}' /fetch/inputs.lock)" \
 && grep -v '^certifi==' /src/requirements.txt > /tmp/upstream-pins \
 && grep -v '^certifi==' /fetch/requirements.txt | cmp /tmp/upstream-pins - \
 && rm /tmp/upstream-pins \
 && /usr/bin/python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --require-hashes \
    --requirement /fetch/requirements.txt
# The pinned Rust by upstream's `./build.sh fetch` (build.sh:78-80: the toolchain and its targets,
# then proved/build.sh fetch: rust-src and the crates under Rust's library, by their Cargo.lock);
# CUTLASS out of the wheel by upstream's lines (README.md:80-81), which start.py must take for the
# copy that all runs used (start.py:180-185; a mismatch is only a warning there, a stop here).
RUN RUSTUP_DIST_SERVER=file:///fetch/rust sh build.sh fetch \
 && python3 -m zipfile -e /fetch/wheel/flashinfer_python-0.7.0.post1-py3-none-any.whl /tmp/wheel \
 && mv -nT /tmp/wheel/flashinfer/data/cutlass "$CUTLASS" \
 && rm -rf /tmp/wheel \
 && python3 -c 'import sys, start; sys.exit(not start.listed_cutlass())'

FROM fetch
# 1. The clients' programs in Rust (`start.py build client verifier`: build.sh road proved, and
#    build.sh verifier), each of which must have bytes that SUMS lists for it: upstream builds them
#    "to have the same bytes everywhere" (README.md:73). The CPU class is the builder's
#    (build.sh:86-90, proved/build.sh:117-120); a host of another class has them rebuilt into the
#    tree at its first call that builds them (run/kit.py:144), offline, to bytes that SUMS lists.
# 2. The GPU prover and the exact writer (`start.py build gpu writer`). start.py runs one make job
#    for each CPU it may use, but at least 8 (start.py:50-56); the images runner has 4 CPUs and
#    16 GB, so this build is given two of them, two nvcc jobs at once.
# 3. build/dry by run/long/fit.py's own call (fit.py:72), after build/prove, so that the length-key
#    setup finds it newer than build/prove and compiles nothing in a session; then make must find
#    all three up to date.
RUN --network=none python3 start.py build client verifier \
 && taskset -c 0-1 python3 start.py build gpu writer \
 && make -s build/dry \
 && make -q build/prove build/write build/dry \
 && for f in client/target/release/road verifier/target/release/verifier proved/out/fv; do \
      grep -q "^$(sha256sum < "$f" | cut -c1-64)  [^ ]*/${f##*/}\$" SUMS || { echo "$f: not in SUMS"; exit 1; }; \
    done
USER root
COPY fake/write_inputs.py /opt/iproofs/write_inputs.py
COPY flashprove/entrypoint /opt/flashprove/entrypoint
# B5: the inputs and the toolchains, read without running anything that writes in the run
# account's home; `sums` names the SUMS line each Rust program matched.
RUN --network=none python3 /opt/iproofs/write_inputs.py /fetch/inputs.lock /opt/iproofs/inputs.json \
    cuda="$(nvcc --version | grep -o 'V[0-9.]*$')" gcc="$(gcc -dumpfullversion)" \
    make="$(make --version | head -1)" flashprove="$(cat /src/VERSION)" \
    rust="$(/opt/rustup/toolchains/nightly-2026-02-27-x86_64-unknown-linux-gnu/bin/rustc --version)" \
    torch="$(python3 -c 'import importlib.metadata as m; print(m.version("torch"))')" \
    numpy="$(python3 -c 'import importlib.metadata as m; print(m.version("numpy"))')" \
    certifi="$(python3 -c 'import importlib.metadata as m; print(m.version("certifi"))')" \
    cutlass="$(sed -n 's/^#define CUTLASS_\(MAJOR\|MINOR\|PATCH\) \([0-9]*\)$/\2/p' "$CUTLASS/include/cutlass/version.h" | paste -sd.)" \
    sums="$(cd /src && for f in client/target/release/road verifier/target/release/verifier proved/out/fv; do \
      grep "^$(sha256sum < "$f" | cut -c1-64)  " SUMS | cut -c67-; done | paste -sd' ')" \
    git="$(git --version)" strace="$(strace -V | head -1)"
ARG IPROOFS_ADAPTER_COMMIT=unknown
ARG IPROOFS_ADAPTER_DIRTY=true
ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT} IPROOFS_ADAPTER_DIRTY=${IPROOFS_ADAPTER_DIRTY}
USER 10001
ENTRYPOINT ["python3", "/opt/flashprove/entrypoint"]
