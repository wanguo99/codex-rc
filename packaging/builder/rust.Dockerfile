# Context contains only rustc, vendor crates and generated offline configuration.
ARG BASE=codex-rc-builder:local
FROM ${BASE}
ARG BASE_ID
ARG LOCK_ID
LABEL org.codex-rc.builder.base=$BASE_ID org.codex-rc.builder.locks=$LOCK_ID
COPY toolchain/ /opt/rust/
COPY vendor/ /opt/rust-vendor/
COPY config.toml /.cargo/config.toml
COPY SHA256SUMS /opt/rc-locks
ENV PATH=/opt/rust/bin:$PATH CARGO_NET_OFFLINE=true CARGO_HOME=/work/cargo
RUN rustc -V | grep -F 'rustc 1.101.0 ' && cargo fmt --version && cargo clippy --version
WORKDIR /work/src
USER 1000:1000
CMD ["rustc","--version"]
