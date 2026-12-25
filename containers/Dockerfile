FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS pi
WORKDIR /opt/pi
COPY containers/pi/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 HOME=/tmp/home
RUN groupadd -g 10001 worker && useradd -u 10001 -g worker -d /tmp/home -s /bin/bash worker

FROM base AS offline
COPY containers/cache/offline.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.txt
COPY packages/arc-robot-sdk/src/arc_robot_sdk /usr/local/lib/python3.12/site-packages/arc_robot_sdk
USER worker
WORKDIR /work
CMD ["python","main.py"]

FROM base AS physics
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources && \
    apt-get update && apt-get install -y --no-install-recommends libegl1 libgl1 libglfw3 libegl-mesa0 libgl1-mesa-dri && \
    rm -rf /var/lib/apt/lists/*
COPY containers/cache/world.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.txt
COPY packages/arc-robot-sdk/src/arc_robot_sdk /usr/local/lib/python3.12/site-packages/arc_robot_sdk
ENV MUJOCO_GL=egl NVIDIA_DRIVER_CAPABILITIES=graphics,utility LP_NUM_THREADS=2
USER worker
WORKDIR /work

FROM physics AS world
ENV PYTHONPATH=/opt/src
COPY src/arc /opt/src/arc
WORKDIR /tmp
ENTRYPOINT ["python", "-m", "arc.runtime.station"]

FROM offline AS agent
COPY --from=pi /usr/local/bin/node /usr/local/bin/node
COPY --from=pi /opt/pi/ /opt/pi/
COPY containers/client/ /opt/client/
USER root
RUN ln -s /opt/client/commission.py /usr/local/bin/commission
USER worker
ENV PATH=/opt/pi/node_modules/.bin:/opt/client:${PATH} PI_OFFLINE=1
ENTRYPOINT ["python","/opt/client/launch.py"]

# The proxy gets its own editable installation, physics library and no task internals.
FROM physics AS proxy
COPY --from=pi /usr/local/bin/node /usr/local/bin/node
COPY --from=pi /opt/pi/ /opt/pi/
COPY containers/client/ /opt/client/
USER root
RUN ln -s /opt/client/commission.py /usr/local/bin/commission
USER worker
ENV PATH=/opt/pi/node_modules/.bin:/opt/client:${PATH} PI_OFFLINE=1
ENTRYPOINT ["python","/opt/client/launch.py"]
