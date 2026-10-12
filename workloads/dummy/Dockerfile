# PYTHON_BASE_IMAGE is pinned in cluster/versions.env and passed by
# cluster/build-dummy.sh; there is deliberately no default here.
ARG PYTHON_BASE_IMAGE
FROM ${PYTHON_BASE_IMAGE}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --gid 10001 stress \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin stress

WORKDIR /app
COPY stress.py /app/stress.py

USER 10001:10001
ENTRYPOINT ["python", "/app/stress.py"]
