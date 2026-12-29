//! Offline inspection and two bounded, proxy-free loopback probes.
use crate::{
    config::{Cli, Config},
    crypto, store, tls, trust, web,
};
use anyhow::{Context, Result, anyhow, ensure};
use rustls::{
    ClientConfig, RootCertStore,
    pki_types::{CertificateDer, ServerName, pem::PemObject},
};
use std::{net::Ipv4Addr, sync::Arc, time::Duration};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpStream,
    time::timeout,
};
use tokio_rustls::TlsConnector;

const DEADLINE: Duration = Duration::from_secs(3);
const MAX_RESPONSE: usize = 8192;

pub(crate) fn connector(pem: &[u8]) -> Result<TlsConnector> {
    let mut roots = RootCertStore::empty();
    for certificate in CertificateDer::pem_slice_iter(pem) {
        roots.add(certificate?)?;
    }
    #[expect(
        deprecated,
        reason = "Use the same provider as the embedded HTTPS listener"
    )]
    let provider = rustls::crypto::ring::default_provider();
    let client = ClientConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()?
        .with_root_certificates(roots)
        .with_no_client_auth();
    Ok(TlsConnector::from(Arc::new(client)))
}

fn response(bytes: &[u8], expected: &str) -> Result<()> {
    let mut headers = [httparse::EMPTY_HEADER; 32];
    let mut response = httparse::Response::new(&mut headers);
    let httparse::Status::Complete(offset) = response.parse(bytes)? else {
        anyhow::bail!("Incomplete health response");
    };
    ensure!(response.code == Some(200), "Health endpoint unavailable");
    let view: serde_json::Value = serde_json::from_slice(&bytes[offset..])?;
    ensure!(
        view == serde_json::json!({"status": expected}),
        "Unexpected health status"
    );
    Ok(())
}

async fn probe(
    client: &TlsConnector,
    port: u16,
    fingerprint: &str,
    endpoint: &str,
    expected: &str,
) -> Result<()> {
    let stream = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).await?;
    let name = ServerName::IpAddress(Ipv4Addr::LOCALHOST.into());
    let mut channel = client.connect(name, stream).await?;
    let leaf = channel
        .get_ref()
        .1
        .peer_certificates()
        .and_then(|chain| chain.first())
        .context("No server certificate")?;
    ensure!(
        crypto::sha256(leaf) == fingerprint,
        "Unexpected local certificate"
    );
    let request = format!(
        "GET /api/v2/health/{endpoint} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    );
    channel.write_all(request.as_bytes()).await?;
    let mut bytes = Vec::new();
    channel
        .take((MAX_RESPONSE + 1) as u64)
        .read_to_end(&mut bytes)
        .await?;
    ensure!(bytes.len() <= MAX_RESPONSE, "Health response too large");
    response(&bytes, expected)
}

pub(crate) async fn health(client: &TlsConnector, port: u16, fingerprint: &str) -> (bool, bool) {
    let (live, ready) = tokio::join!(
        timeout(DEADLINE, probe(client, port, fingerprint, "live", "ok")),
        timeout(DEADLINE, probe(client, port, fingerprint, "ready", "ready"))
    );
    (matches!(live, Ok(Ok(()))), matches!(ready, Ok(Ok(()))))
}

pub(crate) async fn run(args: &Cli) -> Result<()> {
    // Keep SQL, parser, certificate and path diagnostics out of console output.
    let mut cfg =
        Config::load(args).map_err(|_| anyhow!("Configuration requires attention: settings"))?;
    trust::validate(&mut cfg)
        .and_then(|()| trust::Learned::load(&cfg))
        .map_err(|_| anyhow!("Configuration requires attention: SSH policy"))?;
    let (initialized, targets) = store::Store::inspect_offline(&cfg.dir)
        .await
        .map_err(|_| anyhow!("Configuration requires attention: database or vault"))?;
    let (_, fingerprint) =
        tls::load(&cfg).map_err(|_| anyhow!("Configuration requires attention: TLS"))?;
    let pem =
        std::fs::read(&cfg.cert).map_err(|_| anyhow!("Configuration requires attention: TLS"))?;
    let client = connector(&pem).map_err(|_| anyhow!("Configuration requires attention: TLS"))?;
    println!("Private configuration and TLS: valid");
    println!("HTTPS certificate SHA-256: {fingerprint}");
    println!("Database: schema {}", store::SCHEMA);
    println!(
        "Vault: {}",
        if initialized {
            "key available"
        } else {
            "not initialized"
        }
    );
    println!(
        "Frontend: {}",
        if web::frontend_built() {
            "built"
        } else {
            "missing"
        }
    );
    println!(
        "Server OS: {}. Configured targets: {targets}. SSH connections were not opened.",
        std::env::consts::OS
    );
    let (live, ready) = health(&client, cfg.port, &fingerprint).await;
    println!("Web service: {}", if live { "live" } else { "unavailable" });
    println!(
        "Service readiness: {}",
        if ready { "ready" } else { "not ready" }
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn status_and_json_must_agree() {
        let good = b"HTTP/1.1 200 OK\r\n\r\n{\"status\":\"ready\"}";
        assert!(response(good, "ready").is_ok());
        assert!(response(good, "ok").is_err());
        assert!(response(b"HTTP/1.1 503 Busy\r\n\r\n{\"status\":\"ready\"}", "ready").is_err());
        assert!(response(b"HTTP/1.1 200 OK\r\n", "ready").is_err());
        assert!(response(b"HTTP/1.1 200 OK\r\n\r\n<html>", "ready").is_err());
    }
}
