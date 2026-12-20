# zkvm-inference adapter for Llama 3.1 8B Instruct, build B (systems/README.md), built by the Dockerfile rules (STANDARD.md §11.1) and
# following upstream's documents at the pin: Rust 1.99.0 (scripts/m5-gpu-setup.sh L55), SP1's toolchain for
# 6.10.0, protoc 29.4 and SP1's GPU server 6.10.0, each checked by SHA-256; crates/tensor-host built with the
# features `card,cuda` and its card's passes for the H200 (INTEGRATION.md L68-L70; scripts/m20-gpu.sh
# L245-L268), its whole request's guest the recorded file (programs/tensor-model-guest, checked by upstream's
# scripts/place-programs.sh and by `tensor model-program` against crates/tensor-model-verifier/program.txt);
# crates/tensor-model-verifier for verify (INTEGRATION.md L142). NumPy and safetensors are for upstream's
# converter. B1 every FROM by digest; B2 one `fetch` stage, every download in inputs.lock or in a Cargo.lock;
# B3 `RUN --network=none` after it; B4 no patch or sed over upstream source; B5 /opt/iproofs/inputs.json; B6
# the adapter commit and dirty flag as build arguments.
#
# Build with the systems/ directory as context:
#   docker build --build-arg IPROOFS_ADAPTER_COMMIT=$(git rev-parse HEAD) \
#     --build-arg IPROOFS_ADAPTER_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true) \
#     -f systems/zkvm-inference-8b/Dockerfile systems
FROM docker.io/nvidia/cuda@sha256:020bc241a628776338f4d4053fed4c38f6f7f3d7eb5919fecb8de313bb8ba47c AS fetch
ENV DEBIAN_FRONTEND=noninteractive
# The base image of systems/sash (CUDA 12.9 devel, Ubuntu 24.04): SP1's GPU server 6.10.0 was built with
# CUDA 12.8 and runs on 12.8 or newer (scripts/m5-gpu-setup.sh), and BUILDING.md's machine for build B
# needs a CUDA toolkit of 12.8 or newer with nvcc ("Set up, M20 and M21"). Ubuntu packages at exact
# versions (PIN-5), the ones this adapter's previous image pinned. strace is not upstream's: the runner
# traces each verify call's file opens (STANDARD.md §6.4).
RUN rm -f /etc/apt/sources.list.d/cuda*.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
    git=1:2.43.0-1ubuntu7.5 pkg-config=1.8.1-2build1 python3=3.12.3-0ubuntu2.1 strace=6.8-0ubuntu2 \
 && rm -rf /var/lib/apt/lists/*
COPY zkvm-inference-8b/inputs.lock /fetch/inputs.lock
ADD --keep-git-dir=true https://github.com/darshankabariya/zkvm-inference.git#9737e4b6e1294e170d3ed1a86b4f66b3570e9397 /src
ADD --checksum=sha256:891c6366d7100feda0bca4c03ce63f3c9ac827cbebbc283e7433061d42c6a376 https://static.rust-lang.org/dist/rust-1.99.0-x86_64-unknown-linux-gnu.tar.xz /fetch/
ADD --checksum=sha256:23905647c8ba007bed72e9207ceada06d08023f4dca73c87a122acbe7468ce07 https://github.com/succinctlabs/rust/releases/download/succinct-1.96.0-64bit-v3/rust-toolchain-x86_64-unknown-linux-gnu.tar.gz /fetch/
ADD --checksum=sha256:3074ee900792fa7bf06ab56bd14af83048016cac08abf2a2ae34aaa571a9c110 https://github.com/protocolbuffers/protobuf/releases/download/v29.4/protoc-29.4-linux-x86_64.zip /fetch/
ADD --checksum=sha256:20ee4b96fa6e5a2ce8a9da523ee42b75c698658ae1d4366e57b52bdd642f1bdb https://github.com/succinctlabs/sp1/releases/download/v6.10.0/sp1_gpu_server_v6.10.0_x86_64.tar.gz /fetch/
ADD --checksum=sha256:704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507 https://files.pythonhosted.org/packages/99/61/522b973ba38987b22a4a71beaed2ea6ac9fd4f687baaa2bc9a45100625e0/numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl /fetch/
ADD --checksum=sha256:fd6f3f93c9a0a7cc2788ee63fb763353d4bd2e89b0751bc78fcf7dda00bea774 https://files.pythonhosted.org/packages/28/50/f203ff3a3ddfe19308efc83c5a3a29ed02bf786732ec35e68bf9162f3365/safetensors-0.8.0-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl /fetch/
ENV CARGO_HOME=/opt/cargo PATH=/opt/rust/bin:/opt/protoc/bin:$PATH
# SP1's toolchain goes where `sp1up` (sp1-cli 6.10.0, install-toolchain) unpacks it: the archive's files at
# the top of one folder, its two bin folders made 0755. It is not linked to rustup: the image has no rustup,
# and the guests' build below finds it by PATH.
RUN test "$(git -C /src rev-parse HEAD)" = 9737e4b6e1294e170d3ed1a86b4f66b3570e9397 \
 && test "sha256:$(git -C /src archive --format=tar HEAD | sha256sum | cut -d' ' -f1)" \
         = "$(awk -F'\t' '$1 == "zkvm-inference" {print $3}' /fetch/inputs.lock)" \
 && tar -xJf /fetch/rust-1.99.0-x86_64-unknown-linux-gnu.tar.xz -C /tmp \
 && /tmp/rust-1.99.0-x86_64-unknown-linux-gnu/install.sh --prefix=/opt/rust \
    --components=rustc,cargo,rust-std-x86_64-unknown-linux-gnu \
 && rm -rf /tmp/rust-1.99.0-x86_64-unknown-linux-gnu /fetch/rust-1.99.0-x86_64-unknown-linux-gnu.tar.xz \
 && mkdir -p /opt/succinct \
 && tar -xzf /fetch/rust-toolchain-x86_64-unknown-linux-gnu.tar.gz -C /opt/succinct \
 && find /opt/succinct/bin /opt/succinct/lib/rustlib/x86_64-unknown-linux-gnu/bin -maxdepth 1 -type f \
    -exec chmod 755 {} + \
 && rm /fetch/rust-toolchain-x86_64-unknown-linux-gnu.tar.gz \
 && /opt/succinct/bin/rustc --version \
 && python3 -m zipfile -e /fetch/protoc-29.4-linux-x86_64.zip /opt/protoc && chmod +x /opt/protoc/bin/protoc \
 && mkdir -p /opt/zkvm-home/.sp1/bin \
 && tar -xzf /fetch/sp1_gpu_server_v6.10.0_x86_64.tar.gz -C /opt/zkvm-home/.sp1/bin sp1-gpu-server \
 && python3 -m zipfile -e /fetch/numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl \
    /opt/zkvm-inference/pydeps \
 && python3 -m zipfile -e /fetch/safetensors-0.8.0-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl /opt/zkvm-inference/pydeps \
 && cd /src \
 && cargo fetch --locked --manifest-path crates/tensor-host/Cargo.toml \
 && cargo fetch --locked --manifest-path crates/tensor-model-verifier/Cargo.toml \
 && cargo fetch --locked --manifest-path crates/tensor-guest/Cargo.toml \
 && cargo fetch --locked --manifest-path crates/tensor-full-guest/Cargo.toml \
 && cargo fetch --locked --manifest-path crates/tensor-model-guest/Cargo.toml \
 && cargo fetch --locked --manifest-path \
    /opt/cargo/registry/src/index.crates.io-*/sp1-core-executor-runner-6.10.0/Cargo.toml \
 && cargo fetch --locked --manifest-path \
    /opt/cargo/registry/src/index.crates.io-*/sp1-core-executor-runner-binary-6.10.0/Cargo.toml \
 && chmod -R a+rX /opt/cargo /opt/zkvm-home /opt/zkvm-inference /opt/protoc /opt/succinct
# The guests' fetches: crates/tensor-host's build script builds the three guests with sp1-build 6.10.0, which
# runs `cargo metadata` over each guest's Cargo.toml even when told to skip the build (src/build.rs L88-L91),
# so the crates of their Cargo.lock files must be here. The last two fetches: building crates/tensor-host, the
# build script of sp1-core-executor-runner 6.10.0 runs `cargo metadata` and `cargo build` of its executor over
# those two crates' own Cargo.lock files (build.rs L60, L85), without --offline, so their crates must be here
# before the offline build

FROM fetch
WORKDIR /src
# 1. upstream's check of the recorded programs (scripts/place-programs.sh --check: each file of programs/
#    against its verifier's program.txt);
# 2. the two guests programs/ does not record (the slice's and the block's, which crates/tensor-host reads:
#    scripts/place-programs.sh L16-L19), as upstream's bundle makes them: crates/tensor-host's own build
#    (scripts/m20-bundle.sh L59-L62). sp1-build 6.10.0 finds SP1's toolchain by running `rustc` with
#    RUSTUP_TOOLCHAIN=succinct (src/command/local.rs L42-L78); with no rustup in the image, SP1's toolchain is
#    first on PATH for this one build, and RUSTC names Rust 1.99.0 for the host's code. That build's host
#    binary is thrown away;
# 3. the whole request's guest is the recorded file, put where SP1's build reads it, as scripts/m20-gpu.sh
#    L249-L256 puts the bundle's (a rebuild on another machine can give other bytes: AUDIT.md, "The guest
#    program");
# 4. crates/tensor-host with the card's passes for the H200's sm_90 and SP1's CUDA prover, the guests not
#    built (SP1_SKIP_PROGRAM_BUILD), as scripts/m20-gpu.sh L261-L262 builds it, but twice where it builds
#    for the machine's own CPU (`-C target-cpu=native`): the image is built on one machine and runs on
#    another. /usr/local/bin/tensor is built for x86-64-v3, which the build's own checks below run on any
#    runner; /usr/local/bin/tensor-v4 for x86-64-v4 (AVX-512), which the entrypoint runs when the CPU has
#    that level's AVX-512 flags, as the hosted H200s' Xeons have, so that SP1's field is packed 16 to a
#    vector as upstream's native build packs it there (plan.yaml, configuration). The two make the same
#    proofs. The x86-64-v4 build names its target, so that RUSTFLAGS reach `tensor` and not the build
#    scripts, which run on the build's own machine: a runner without AVX-512 stops them with SIGILL
#    (a test build on 15 Dec 2026, num-traits 0.2.19);
# 5. `tensor model-program` must print the recorded program's bytes, SHA-256 and key (program.txt), and
#    `tensor-model-verify program` the text of program.txt;
# 6. Llama 3.1 8B Instruct's description, which every `tensor` call reads at run time from the source tree
#    it was built in (DESCRIPTION, INTEGRATION.md L192) and the verifier is given (--description, L197-L198),
#    must be the one the adapter expects (INTEGRATION.md L206-L208).
RUN --network=none scripts/place-programs.sh --check \
 && ( cd crates/tensor-host && PATH=/opt/succinct/bin:$PATH RUSTC=/opt/rust/bin/rustc \
      CARGO_NET_OFFLINE=true cargo build --release --locked --offline ) \
 && rm -rf crates/tensor-host/target /opt/succinct \
 && test -s crates/tensor-guest/target/elf-compilation/riscv64im-succinct-zkvm-elf/release/tensor-guest \
 && test -s crates/tensor-full-guest/target/elf-compilation/riscv64im-succinct-zkvm-elf/release/tensor-full-guest \
 && cp programs/tensor-model-guest crates/tensor-model-guest/target/elf-compilation/riscv64im-succinct-zkvm-elf/release/tensor-model-guest \
 && ( cd crates/tensor-host && SP1_SKIP_PROGRAM_BUILD=true CARD_ARCH=sm_90 \
      RUSTFLAGS="-C target-cpu=x86-64-v3" CARGO_NET_OFFLINE=true \
      cargo build --release --locked --offline --features card,cuda ) \
 && cargo build --release --locked --offline --manifest-path crates/tensor-model-verifier/Cargo.toml \
 && cp crates/tensor-host/target/release/tensor crates/tensor-model-verifier/target/release/tensor-model-verify \
    /usr/local/bin/ \
 && ( cd crates/tensor-host && SP1_SKIP_PROGRAM_BUILD=true CARD_ARCH=sm_90 \
      RUSTFLAGS="-C target-cpu=x86-64-v4" CARGO_NET_OFFLINE=true \
      cargo build --release --locked --offline --features card,cuda --target x86_64-unknown-linux-gnu ) \
 && cp crates/tensor-host/target/x86_64-unknown-linux-gnu/release/tensor /usr/local/bin/tensor-v4 \
 && ! cmp -s /usr/local/bin/tensor /usr/local/bin/tensor-v4 \
 && mkdir -p /opt/zkvm-inference \
 && /usr/local/bin/tensor model-program > /opt/zkvm-inference/model-program.txt \
 && grep -q "^RESULT model_program bytes=$(sed -n 's/^elf_bytes //p' crates/tensor-model-verifier/program.txt) sha256=$(sed -n 's/^elf_sha256 //p' crates/tensor-model-verifier/program.txt) vkey=$(sed -n 's/^vkey_bytes32 //p' crates/tensor-model-verifier/program.txt) setup_s=" \
    /opt/zkvm-inference/model-program.txt \
 && /usr/local/bin/tensor-model-verify program | cmp - crates/tensor-model-verifier/program.txt \
 && test "$(sha256sum descriptions/llama-3.1-8b-instruct.txt | cut -d' ' -f1)" \
         = afb0b9454c7316e460bcf6fd5a70f5602abb7badd4462a9380f00100feda986d \
 && cp -r convert /opt/zkvm-inference/convert \
 && rm -rf crates/tensor-host/target crates/tensor-model-verifier/target crates/*/target/release \
 && chmod -R a+rX /src
# The converter's Python: the system's 3.12 with the NumPy and safetensors wheels unpacked beside it (no pip,
# no venv)
RUN --network=none printf '#!/bin/sh\nexport PYTHONPATH=/opt/zkvm-inference/pydeps\nexec /usr/bin/python3 "$@"\n' \
    > /opt/zkvm-inference/python3 && chmod 755 /opt/zkvm-inference/python3 \
 && cd /opt/zkvm-inference/convert && /opt/zkvm-inference/python3 -c "import numpy, safetensors.numpy, intgpt2.convert, intgpt2.llama3.convert"
COPY fake/write_inputs.py /opt/iproofs/write_inputs.py
COPY zkvm-inference-8b/entrypoint /opt/zkvm-inference-adapter/entrypoint
RUN --network=none useradd --uid 10001 --home-dir /opt/zkvm-home --no-create-home adapter \
 && python3 /opt/iproofs/write_inputs.py /fetch/inputs.lock /opt/iproofs/inputs.json \
    rust="$(rustc --version)" cargo="$(cargo --version)" protoc="$(protoc --version)" \
    succinct_rust="rustc 1.96.0-dev of succinct-1.96.0-64bit-v3 (inputs.lock), removed after the guests' build" \
    sp1_gpu_server="release v6.10.0 tarball (inputs.lock; --version needs a GPU)" \
    tensor_model_program="$(grep '^RESULT model_program ' /opt/zkvm-inference/model-program.txt)" \
    numpy="$(/opt/zkvm-inference/python3 -c 'import numpy; print(numpy.__version__)')" \
    safetensors="$(/opt/zkvm-inference/python3 -c 'import safetensors; print(safetensors.__version__)')" \
    strace="$(strace -V | head -1)"
ARG IPROOFS_ADAPTER_COMMIT=unknown
ARG IPROOFS_ADAPTER_DIRTY=true
# SP1's SDK runs $HOME/.sp1/bin/sp1-gpu-server (scripts/m5-gpu-run.sh): HOME holds it, read-only. The passwd
# entry names the same home, because a hosted call made as root sets HOME from it (harness adapter.py)
ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT} IPROOFS_ADAPTER_DIRTY=${IPROOFS_ADAPTER_DIRTY} \
    HOME=/opt/zkvm-home
USER 10001
ENTRYPOINT ["python3", "/opt/zkvm-inference-adapter/entrypoint"]
