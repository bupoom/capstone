# =============================================================================
# mlfit: train one small scikit-learn model on one CSV dataset (one task = one file).
#
# Reproducible build: base image pinned by digest (python:3.12-slim-bookworm, looked up
# 2026-12-06), Python packages pinned by exact version. The digest is written here, not in
# cluster/versions.env, because this workload must not touch cluster/.
# Image contract (measure.sh): /bin/sh, `date +%s%N` and fractional `sleep` come from the
# Debian coreutils in the base image (same as the dummy image).
# One CPU per task: every BLAS/OpenMP thread pool is limited to 1 thread.
# =============================================================================
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

RUN pip install --no-cache-dir numpy==2.5.5 pandas==3.1.2 scikit-learn==1.9.1

WORKDIR /workspace
COPY train.py /workspace/train.py

ENTRYPOINT ["python", "/workspace/train.py"]
