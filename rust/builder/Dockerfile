# Use only the allowlisted context from scripts/rust-builder-image.sh.
FROM codex-rc-builder:local
ARG BASE_ID
ARG LOCK_ID
LABEL org.codex-rc.builder.base=$BASE_ID org.codex-rc.builder.locks=$LOCK_ID
COPY toolchain/ /opt/rust/
COPY vendor/ /opt/rust-vendor/
COPY config.toml /.cargo/config.toml
COPY npm/ /opt/rc-npm/_cacache/content-v2/
COPY SHA256SUMS /opt/rc-locks
ENV PATH=/opt/rust/bin:$PATH CARGO_NET_OFFLINE=true CARGO_HOME=/work/t/cargo \
    npm_config_offline=true npm_config_cache=/work/t/npm HOME=/work/t TMPDIR=/work/t
RUN mkdir -p /work/t && chmod 1777 /work/t && rustc -V | grep -F 'rustc 1.101.0 ' && cargo fmt --version && cargo clippy --version
WORKDIR /work/src
USER 1000:1000
CMD ["rustc","--version"]
