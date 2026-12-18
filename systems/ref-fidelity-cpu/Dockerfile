# ref-fidelity-cpu (STANDARD.md §7.1, §7.4): llama.cpp v0.9.0 built from source for CPUs, by the
# image rules of §11.1, running systems/ref-fidelity/entrypoint unchanged. It differs from
# systems/ref-fidelity/Dockerfile only in the base (Ubuntu 24.04, no CUDA) and the build flags:
# GGML_CUDA=OFF and one fixed x86-64 instruction set, SSE4.2 (GGML_NATIVE=OFF, AVX, AVX2,
# AVX512, FMA, F16C and BMI2 off). One fixed set means every host runs the same kernels, so one
# image gives one reference identity (§7.4); SSE4.2 alone runs on every x86-64 CPU host and
# under the linux/amd64 emulation of Docker Desktop on Apple Silicon, which offers no AVX.
# Static libraries, the three programs the entrypoint runs, no UI and no HTTPS (the server
# listens on the container's loopback). Every FROM by digest; one `fetch` stage, every download
# in inputs.lock or in ref-fidelity/convert-requirements.txt (hashes); `RUN --network=none`
# after it; no patch over upstream source; /opt/iproofs/inputs.json records the flags.
# Build with the systems/ directory as context:
#   docker build --platform linux/amd64 --build-arg IPROOFS_ADAPTER_COMMIT=$(git rev-parse HEAD) \
#     --build-arg IPROOFS_ADAPTER_DIRTY=$(test -z "$(git status --porcelain)" && echo false || echo true) \
#     -f systems/ref-fidelity-cpu/Dockerfile systems
# ubuntu:24.04 (manifest list digest, Docker Hub, read 2026-12-09)
FROM docker.io/library/ubuntu@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 AS fetch
ENV DEBIAN_FRONTEND=noninteractive
# Ubuntu 24.04 packages at exact versions (§11.1; the archive's candidates on 2026-12-09).
# ca-certificates' version is an ARG: its dotted tail reads as an address to the secret scan
# (G9 SEC-5) unless it sits in a version field.
ARG CA_CERTIFICATES_VERSION=20261130ubuntu0.24.04.1
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    build-essential=12.10ubuntu1 cmake=3.28.3-1build7 git=1:2.43.0-1ubuntu7.5 \
    python3=3.12.3-0ubuntu2.1 python3-pip=24.0+dfsg-1ubuntu1.3 \
    ca-certificates=${CA_CERTIFICATES_VERSION} \
 && rm -rf /var/lib/apt/lists/*
COPY ref-fidelity-cpu/inputs.lock ref-fidelity/convert-requirements.txt /fetch/
ADD --keep-git-dir=true https://github.com/ggml-org/llama.cpp.git#cd959bae99ff4bed22bef2604f45241c09bbb8c8 /opt/llama.cpp/src
RUN test "$(git -C /opt/llama.cpp/src rev-parse HEAD)" = cd959bae99ff4bed22bef2604f45241c09bbb8c8 \
 && test "sha256:$(git -C /opt/llama.cpp/src archive --format=tar HEAD | sha256sum | cut -d' ' -f1)" \
         = "$(awk -F'\t' '$1 == "llama.cpp" {print $3}' /fetch/inputs.lock)" \
 && python3 -m pip install --no-cache-dir --require-hashes --no-deps --target=/opt/convert-deps \
    --requirement=/fetch/convert-requirements.txt \
 && chmod -R a+rX /opt/convert-deps /opt/llama.cpp

FROM fetch
WORKDIR /opt/llama.cpp/src
RUN --network=none cmake -B /opt/llama.cpp/build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
    -DGGML_CUDA=OFF -DGGML_NATIVE=OFF -DGGML_SSE42=ON -DGGML_AVX=OFF -DGGML_AVX2=OFF \
    -DGGML_AVX512=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF -DGGML_BMI2=OFF -DLLAMA_BUILD_TESTS=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_OPENSSL=OFF . \
 && cmake --build /opt/llama.cpp/build --config Release -j"$(nproc)" \
    --target llama-server llama-quantize llama-perplexity \
 && chmod -R a+rX /opt/llama.cpp/build/bin
COPY fake/write_inputs.py /opt/iproofs/write_inputs.py
COPY ref-fidelity/entrypoint ref-fidelity/drop_blocks.py /opt/ref-fidelity/
COPY ref-fidelity-cpu/system.yaml /opt/iproofs/system.yaml
RUN --network=none useradd --uid 10001 --no-create-home adapter \
 && python3 /opt/iproofs/write_inputs.py /fetch/inputs.lock /opt/iproofs/inputs.json \
    gcc="$(gcc -dumpfullversion)" cmake="$(cmake --version | head -1)" \
    llama.cpp="$(git -C /opt/llama.cpp/src rev-parse HEAD)" \
    ggml_isa="x86-64 SSE4.2 only: GGML_NATIVE=OFF GGML_SSE42=ON GGML_AVX=OFF GGML_AVX2=OFF GGML_AVX512=OFF GGML_FMA=OFF GGML_F16C=OFF GGML_BMI2=OFF" \
    torch="$(PYTHONPATH=/opt/convert-deps python3 -c 'import torch; print(torch.__version__)')" \
    transformers="$(PYTHONPATH=/opt/convert-deps python3 -c 'import transformers; print(transformers.__version__)')"
ARG IPROOFS_ADAPTER_COMMIT=unknown
ARG IPROOFS_ADAPTER_DIRTY=true
ENV IPROOFS_ADAPTER_COMMIT=${IPROOFS_ADAPTER_COMMIT} IPROOFS_ADAPTER_DIRTY=${IPROOFS_ADAPTER_DIRTY}
USER 10001
ENTRYPOINT ["python3", "/opt/ref-fidelity/entrypoint"]
