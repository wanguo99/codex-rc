FROM node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee AS node
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f
ARG UBUNTU_MIRROR=""
RUN set -eu; if [ -n "$UBUNTU_MIRROR" ]; then sed -i -E "s#http://(archive|security).ubuntu.com/ubuntu#$UBUNTU_MIRROR#g" /etc/apt/sources.list; fi; \
    apt-get -o Acquire::Retries=3 update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ca-certificates git curl gcc libc6-dev make binutils openssl libsqlite3-0 libbz2-1.0 libffi8 liblzma5 libreadline8 libuuid1 libexpat1 \
    fonts-liberation fonts-wqy-zenhei fonts-noto-color-emoji libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 \
    libdrm2 libgbm1 libglib2.0-0 libnspr4 libnss3 libpango-1.0-0 libwayland-client0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx && test "$(node -v)" = v22.23.5
ENV PATH=/opt/python/bin:$PATH LD_LIBRARY_PATH=/opt/sqlite:/opt/python/lib LANG=C.UTF-8 TZ=UTC
COPY python-3.13.5.tar.gz /tmp/python.tar.gz
RUN echo "a2aab760500e82c7db3f15075b63121fc562d6ddd0ac45e09a2fdf3f67fa931b  /tmp/python.tar.gz" | sha256sum -c - && \
    mkdir /opt/python && tar -xzf /tmp/python.tar.gz -C /opt/python && rm /tmp/python.tar.gz && \
    ln -s python3.13 /opt/python/bin/python && python -m ensurepip && python -m pip --version
COPY build-portable-sqlite.py sqlite-amalgamation-3540100.zip /tmp/
RUN python /tmp/build-portable-sqlite.py /opt/sqlite --source-cache /tmp && chmod -R a+rX /opt/sqlite && \
    python -c 'import sqlite3; assert sqlite3.sqlite_version == "3.54.1"'
WORKDIR /work
