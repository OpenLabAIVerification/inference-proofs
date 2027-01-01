# approximate-inference-proofs adapter (systems/README.md), built by the Dockerfile rules (STANDARD.md
# §11.1) from upstream's docs/BUILD.md at the pin: §2 the packages, §3 the default build and the AVX-512
# one. README.md §5 has the toolchain. B1 every FROM by digest; B2 one `fetch` stage, every download in
# inputs.lock or in upstream's Cargo.lock; B3 `RUN --network=none` after it; B4 no patch or sed over
# upstream source; B5 /opt/iproofs/inputs.json; B6 the adapter commit and dirty flag as build arguments.
#
# Build with the systems/ directory as context (no GPU is needed):
#   docker build --build-arg IPROOFS_ADAPTER_COMMIT=$(git rev-parse HEAD) \
#     --build-arg IPROOFS_ADAPTER_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true) \
#     -f systems/approximate-inference-proofs/Dockerfile systems
# python:3.11-bookworm (index digest, read 2026-12-30): upstream's converter refuses another Python than
# 3.11. The prover uses no GPU, so there is no CUDA here.
FROM docker.io/library/python@sha256:59ce5371bb6eb927616f5882ac7a38a9230df547ef128c25f2e52327c2639fc6 AS fetch
ENV DEBIAN_FRONTEND=noninteractive
# strace is not upstream's: the runner traces each verify call's file opens (STANDARD.md §6.4)
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential ca-certificates git m4 \
    protobuf-compiler strace xz-utils \
 && rm -rf /var/lib/apt/lists/*
COPY approximate-inference-proofs/inputs.lock /fetch/inputs.lock
ADD --keep-git-dir=true https://github.com/OpenLabAIVerification/approximate-inference-proofs.git#c371242af32a243cbf6c74a368d0dbc1fa99229d /opt/approximate-inference-proofs
ADD --checksum=sha256:723026bc67f4c5c77ed4fd2ea969d2a582003770db804e4fdce70d60c4f0c59a https://static.rust-lang.org/dist/2026-06-28/rust-nightly-x86_64-unknown-linux-gnu.tar.xz /fetch/
ADD --checksum=sha256:7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4 https://files.pythonhosted.org/packages/e8/2d/d2a548598be01649e2d46231d151a6c56d10b964d94043a335ae56ea2d92/flatbuffers-25.12.19-py2.py3-none-any.whl /fetch/wheels/
ADD --checksum=sha256:a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c https://files.pythonhosted.org/packages/43/e3/7d92a15f894aa0c9c4b49b8ee9ac9850d6e63b03c9c32c0367a13ae62209/mpmath-1.3.0-py3-none-any.whl /fetch/wheels/
ADD --checksum=sha256:bc92a5dedcc53857249ca51ef29f5e5f2f8c513e22cfb90faeb20343b8c6f7a6 https://files.pythonhosted.org/packages/10/a2/010b0e27ddeacab7839957d7a8f00e91206e0c2c47abbb5f35a2630e5387/numpy-2.3.3-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl /fetch/wheels/
ADD --checksum=sha256:6acafb3823238bbe8f4340c7ac32fb218689442e074d797bee1c5c9a02fdae75 https://files.pythonhosted.org/packages/cf/03/5eb5e9ef446ed9e78c4627faf3c1bc25e0f707116dd00e9811de232a8df5/onnx-1.18.0-cp311-cp311-manylinux_2_17_x86_64.manylinux2014_x86_64.whl /fetch/wheels/
ADD --checksum=sha256:e54ad52e61d2d4618dcff8fa1480ac66b24ee2eab73331322db1049f11ccf330 https://files.pythonhosted.org/packages/d5/b6/7a4df417cdd01e8f067a509e123ac8b31af450a719fa7ed81787dd6057ec/onnxruntime-1.24.4-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl /fetch/wheels/
ADD --checksum=sha256:d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c https://files.pythonhosted.org/packages/63/34/ba1c580383c9eada3711951fef0795c80b829a078d72188184bcab9dd527/packaging-26.3-py3-none-any.whl /fetch/wheels/
ADD --checksum=sha256:89f23aa53c24553a2416fd4fd1ec06f74fa42b14b546d8883128813f775bbfd2 https://files.pythonhosted.org/packages/db/f3/3996583dd2906297a637af12114deddf7658af6e683fedb83be061983fb5/protobuf-7.36.2-cp310-abi3-manylinux2014_x86_64.whl /fetch/wheels/
ADD --checksum=sha256:e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5 https://files.pythonhosted.org/packages/a2/09/77d55d46fd61b4a135c444fc97158ef34a095e5681d0a6c10b75bf356191/sympy-1.14.0-py3-none-any.whl /fetch/wheels/
ADD --checksum=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8 https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl /fetch/wheels/
ENV CARGO_HOME=/opt/cargo PATH=/opt/rust/bin:$PATH
WORKDIR /opt/approximate-inference-proofs
RUN test "$(git rev-parse HEAD)" = c371242af32a243cbf6c74a368d0dbc1fa99229d \
 && test "sha256:$(git archive --format=tar HEAD | sha256sum | cut -d' ' -f1)" \
         = "$(awk -F'\t' '$1 == "approximate-inference-proofs" {print $3}' /fetch/inputs.lock)" \
 && mkdir /tmp/rust && tar -xJf /fetch/rust-nightly-x86_64-unknown-linux-gnu.tar.xz -C /tmp/rust --strip-components=1 \
 && /tmp/rust/install.sh --prefix=/opt/rust --components=rustc,cargo,rust-std-x86_64-unknown-linux-gnu \
 && rustc --version | grep -q "13f1859f2 2026-06-27" \
 && python -m venv .venv \
 && .venv/bin/pip install --no-index --find-links /fetch/wheels --require-hashes -r requirements.txt \
 && cargo fetch --locked \
 && rm -rf /tmp/rust /fetch/wheels /fetch/*.tar.xz

FROM fetch
# Upstream's two builds: the default (x86-64-v3) runs on any host of the profile, the AVX-512 one is
# faster where the CPU has it, and tools/cpu-level.sh tells which. The proof bytes are the same (§7).
# `--target` keeps the AVX-512 flags off the build scripts, which run on the machine that builds: without
# it they stop with "illegal instruction" where that machine has no AVX-512.
RUN --network=none export CARGO_NET_OFFLINE=true \
 && cargo build --release --locked -p ni -p bitz \
 && CARGO_TARGET_DIR=target/avx512 \
    RUSTFLAGS="-C target-cpu=x86-64-v4 -C target-feature=+pclmulqdq,+vpclmulqdq" \
    cargo build --release --locked --target x86_64-unknown-linux-gnu -p ni -p bitz \
 && mv target/avx512/x86_64-unknown-linux-gnu/release target/avx512/built \
 && rm -rf target/avx512/release && mv target/avx512/built target/avx512/release \
 && for d in target/release target/avx512/release; do \
      for b in theta-commit ni-v2-witness ni-prove ni-verify; do test -x $d/$b || exit 1; done; \
      rm -rf $d/build $d/deps $d/incremental $d/.fingerprint; done \
 && chmod -R a+rX /opt/approximate-inference-proofs
COPY fake/write_inputs.py /opt/iproofs/write_inputs.py
COPY approximate-inference-proofs/entrypoint approximate-inference-proofs/control_graph.py \
     approximate-inference-proofs/weight_change.py /opt/adapter/
RUN --network=none useradd --uid 10001 --no-create-home adapter \
 && python /opt/iproofs/write_inputs.py /fetch/inputs.lock /opt/iproofs/inputs.json \
    rust="$(rustc --version)" cargo="$(cargo --version)" gcc="$(gcc -dumpfullversion)" \
    python="$(python --version)" protoc="$(protoc --version)" strace="$(strace -V | head -1)"
# the root filesystem is read-only: no .pyc files
ENV PYTHONDONTWRITEBYTECODE=1
ARG IPROOFS_ADAPTER_COMMIT=unknown
ARG IPROOFS_ADAPTER_DIRTY=true
ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT} IPROOFS_ADAPTER_DIRTY=${IPROOFS_ADAPTER_DIRTY}
LABEL org.opencontainers.image.description="Experimental preview: the InferenceProofs adapter for approximate-inference-proofs, a CPU prover for GPT-2 replies. Research code, not audited."
USER 10001
ENTRYPOINT ["python3", "/opt/adapter/entrypoint"]
