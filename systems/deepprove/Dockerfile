# DeepProve adapter (systems/README.md), built by the Dockerfile rules (STANDARD.md §11.1) and
# following upstream's own docker/deep-prove-worker.dockerfile at the pin (its build packages: git,
# protobuf-compiler, libssl-dev, pkg-config, cmake, build-essential, g++, libclang-dev) with the
# rust-toolchain.toml nightly and CUDA 13.0. Upstream's CI sets CUDARC_CUDA_VERSION=13000, which
# fixes cudarc's bindings at CUDA 13.0 (.github/workflows/tests.yml L145, gpu-tests.yml L98, L118);
# its toolkit is devenv's pkgs.cudatoolkit, which devenv.lock resolves to CUDA 13.4 (read, not run).
# The image takes 13.0 because it matches those bindings and does not exceed the H200 hosts' CUDA
# 13.2 driver API, which loads the kernels cubecl compiles with NVRTC at run time. Upstream's README
# asks for CUDA 12.x (zkml/README.md L89; README.md §7). Two programs from one checkout, both
# `--locked`: deep-prove-worker with `--features cuda` (burn's CUDA backend and HyperKZG's MSMs on
# the GPU), deep-prove-cli with default features (CPU), since verify runs with no GPU (STANDARD.md
# §6.4). README.md §5 has what the CUDA build needs and why. B1 every FROM by digest; B2 one `fetch`
# stage, every download in inputs.lock or in upstream's Cargo.lock (the ceremony file among them);
# B3 `RUN --network=none` after it; B4 no patch or sed over upstream source; B5
# /opt/iproofs/inputs.json; B6 the adapter commit and dirty flag as build arguments.
#
# LICENCE: DeepProve's licence (LICENSE at the pin) grants internal use for testing and
# evaluation only (Sections 2 and 4); README.md §Licence covers publishing and this image.
#
# Build with the systems/ directory as context (no GPU is needed to build):
#   docker build --build-arg IPROOFS_ADAPTER_COMMIT=$(git rev-parse HEAD) \
#     --build-arg IPROOFS_ADAPTER_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true) \
#     -f systems/deepprove/Dockerfile systems
# nvidia/cuda:13.0.3-devel-ubuntu24.04 (index digest, read 2026-12-07). The devel image is also
# the run image: cubecl compiles its kernels with NVRTC at run time against the toolkit's headers
# (README.md §5), which NVIDIA's runtime image lacks.
FROM docker.io/nvidia/cuda@sha256:b7ae301dea2c162444795462ce17a05f6a516e5a75944b57af5b88540a1a2266 AS fetch
ENV DEBIAN_FRONTEND=noninteractive
# Ubuntu packages at exact versions (PIN-5), checked by apt against the archive's signed index
# (versions read in this base image on 2026-12-07); NVIDIA's apt source is dropped, since the
# toolkit comes with the base image. ca-certificates for cargo's downloads, python3 for the
# entrypoint; strace is not upstream's: the runner traces each verify call's file opens
# (STANDARD.md §6.4). ca-certificates' version is an ARG: its dotted tail reads as an address to
# the secret scan (G9 SEC-5) unless it sits in a version field.
ARG CA_CERTIFICATES_VERSION=20261130ubuntu0.24.04.1
RUN rm -f /etc/apt/sources.list.d/cuda*.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
    build-essential=12.10ubuntu1 g++=4:13.2.0-7ubuntu1 cmake=3.28.3-1build7 \
    git=1:2.43.0-1ubuntu7.5 pkg-config=1.8.1-2build1 libssl-dev=3.0.13-0ubuntu3.18 \
    protobuf-compiler=3.21.12-8.2ubuntu0.4 libclang-dev=1:18.0-59~exp2 \
    ca-certificates=${CA_CERTIFICATES_VERSION} python3=3.12.3-0ubuntu2.1 strace=6.8-0ubuntu2 \
 && rm -rf /var/lib/apt/lists/*
COPY deepprove/inputs.lock /fetch/inputs.lock
ADD --keep-git-dir=true https://github.com/Lagrange-Labs/deep-prove.git#f79de4324971855517f98f1bad96be33ed87d058 /src
ADD --checksum=sha256:12d13a398249b6e26a5364d66299b1628b817ca93ddf3ad53e2b8d0803c0e3e5 https://static.rust-lang.org/dist/2026-01-27/rust-nightly-x86_64-unknown-linux-gnu.tar.xz /fetch/
# The SRS for `deep-prove-worker setup --srs-ceremony` (README.md §1): PSE's Perpetual Powers of
# Tau transcript of power 20, at the file name DeepProve records in every setup identity. Its
# BLAKE2b-512 is checked here and again by upstream at setup (the entrypoint's PTAU_B2); both
# digests were computed by us (inputs.lock). ADD writes a downloaded file with mode 600, so the
# RUN makes it readable for the adapter's user.
ADD --checksum=sha256:560412532a1205145d5f21585274fb2cef61273496ddc7186aec855aab01a8cd https://pse-trusted-setup-ppot.s3.eu-central-1.amazonaws.com/pot28_0080/ppot_0080_20.ptau /opt/deepprove/ppot_0080_20.ptau
ENV CARGO_HOME=/opt/cargo PATH=/opt/rust/bin:$PATH
RUN test "$(git -C /src rev-parse HEAD)" = f79de4324971855517f98f1bad96be33ed87d058 \
 && test "sha256:$(git -C /src archive --format=tar HEAD | sha256sum | cut -d' ' -f1)" \
         = "$(awk -F'\t' '$1 == "deep-prove" {print $3}' /fetch/inputs.lock)" \
 && test "$(b2sum /opt/deepprove/ppot_0080_20.ptau | cut -d' ' -f1)" \
         = 117b49e5570b4490b9377962c295e369506116e1db6ee035a7a28bcd83011366297bc486ca8df6cb62f247e2fd0f52d44c892ea4f033393457fbb264a59c75ac \
 && chmod 0444 /opt/deepprove/ppot_0080_20.ptau \
 && tar -xJf /fetch/rust-nightly-x86_64-unknown-linux-gnu.tar.xz -C /tmp \
 && /tmp/rust-nightly-x86_64-unknown-linux-gnu/install.sh --prefix=/opt/rust \
    --components=rustc,cargo,rust-std-x86_64-unknown-linux-gnu \
 && rm -rf /tmp/rust-nightly-x86_64-unknown-linux-gnu /fetch/rust-nightly-x86_64-unknown-linux-gnu.tar.xz \
 && cd /src && cargo fetch --locked \
 && chmod -R a+rX /opt/cargo

FROM fetch
WORKDIR /src
# Two cargo calls, since Cargo unifies features within one: the worker with `cuda`, the cli with
# the default (CPU) features, which verify runs with no GPU. CUDARC_CUDA_VERSION=13000 is upstream
# CI's (.github/workflows/tests.yml L145): cudarc takes its bindings' CUDA version from it.
# EC_GPU_CUDA_NVCC_ARGS, which ec-gpu-gen documents (README.md L78-L87 at 7c429be), is its default
# nvcc arguments (ec-gpu-gen/src/source.rs L645-L659) with the H200's sm_90 in place of sm_86,
# sm_80 and sm_75. The cli must not link libcuda. Upstream's Dockerfile adds `-F otel`
# (OpenTelemetry export); a container without network has nothing to export to (README.md §7).
RUN --network=none CUDARC_CUDA_VERSION=13000 \
    EC_GPU_CUDA_NVCC_ARGS="--optimize=6 --threads=0 --fatbin --gpu-architecture=sm_90 --generate-code=arch=compute_90,code=sm_90" \
    cargo build --release --locked --offline -p deep-prove --features cuda --bin deep-prove-worker \
 && cargo build --release --locked --offline -p deep-prove --bin deep-prove-cli \
 && cp target/release/deep-prove-worker target/release/deep-prove-cli /usr/local/bin/ \
 && ! readelf -d /usr/local/bin/deep-prove-cli | grep -q libcuda \
 && rm -rf target
COPY fake/write_inputs.py /opt/iproofs/write_inputs.py
COPY deepprove/entrypoint deepprove/weight_change.py deepprove/mutate_reply.py /opt/deepprove/
RUN --network=none useradd --uid 10001 --no-create-home adapter \
 && python3 /opt/iproofs/write_inputs.py /fetch/inputs.lock /opt/iproofs/inputs.json \
    rust="$(rustc --version)" cargo="$(cargo --version)" gcc="$(gcc -dumpfullversion)" \
    cuda="$(nvcc --version | grep -o 'V[0-9.]*$')" deepprove="$(cat /src/VERSION)" \
    strace="$(strace -V | head -1)"
ARG IPROOFS_ADAPTER_COMMIT=unknown
ARG IPROOFS_ADAPTER_DIRTY=true
ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT} IPROOFS_ADAPTER_DIRTY=${IPROOFS_ADAPTER_DIRTY}
USER 10001
ENTRYPOINT ["python3", "/opt/deepprove/entrypoint"]
