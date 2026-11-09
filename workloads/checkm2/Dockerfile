# =============================================================================
# CheckM2 genome quality assessment, one bin per run.
#
# Input: one bin FASTA file. Output: one completeness/contamination row
# (written to /output and printed to stdout by process_one_bin.sh).
# The ~2.9 GB DIAMOND database is NOT in the image: it is mounted read-only at
# /database (see DATA.md).
#
# Reproducible build (O6): the base image is pinned by digest, the Miniforge
# installer by version + sha256 (all in cluster/versions.env, passed as build
# args by `make build`), and the conda environment is installed from an
# explicit lock file (exact package URLs + md5), so no solver runs at build time.
# The lock was taken from the image measured in Phase 1 Step 0
# (CheckM2 1.0.2, DIAMOND 2.0.4, Python 3.8.15, TensorFlow 2.4.0).
# =============================================================================

ARG CHECKM2_BASE_IMAGE
FROM ${CHECKM2_BASE_IMAGE}

ARG MINIFORGE_VERSION
ARG MINIFORGE_SHA256

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL "https://github.com/conda-forge/miniforge/releases/download/${MINIFORGE_VERSION}/Miniforge3-${MINIFORGE_VERSION}-Linux-x86_64.sh" \
        -o /tmp/miniforge.sh && \
    echo "${MINIFORGE_SHA256}  /tmp/miniforge.sh" | sha256sum -c - && \
    bash /tmp/miniforge.sh -b -p /opt/conda && \
    rm /tmp/miniforge.sh
ENV PATH="/opt/conda/bin:$PATH"

COPY conda-linux-64.lock /tmp/conda-linux-64.lock
RUN conda create -n checkm2 --file /tmp/conda-linux-64.lock -y && \
    conda clean -afy && rm /tmp/conda-linux-64.lock

ENV PATH="/opt/conda/envs/checkm2/bin:$PATH"

WORKDIR /workspace
COPY process_one_bin.sh /workspace/process_one_bin.sh
RUN chmod +x /workspace/process_one_bin.sh

ENTRYPOINT ["/workspace/process_one_bin.sh"]
