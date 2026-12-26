use crate::{config::Config, crypto, platform};
use anyhow::{Context, Result, ensure};
use axum_server::tls_rustls::RustlsConfig;
use rustls::{
    ServerConfig,
    pki_types::{CertificateDer, PrivateKeyDer, pem::PemObject},
};
use std::{fs, sync::Arc};
use x509_parser::{extensions::GeneralName, prelude::parse_x509_certificate};

pub fn load(config: &Config) -> Result<(RustlsConfig, String)> {
    let pem = fs::read(&config.cert).context("Cannot read TLS certificate")?;
    let certs = CertificateDer::pem_slice_iter(&pem).collect::<Result<Vec<_>, _>>()?;
    let cert = certs.first().context("Empty TLS certificate")?;
    let (_, leaf) =
        parse_x509_certificate(cert).map_err(|_| anyhow::anyhow!("Invalid TLS certificate"))?;
    ensure!(
        leaf.validity().is_valid(),
        "TLS certificate is not currently valid"
    );
    if let Some(ip) = config.lan {
        let names = leaf
            .subject_alternative_name()?
            .context("TLS subjectAltName required for LAN")?;
        ensure!(
            names
                .value
                .general_names
                .iter()
                .any(|name| matches!(name, GeneralName::IPAddress(addr) if *addr == ip.octets())),
            "LAN address is missing from certificate SAN"
        );
    }
    let fingerprint = crypto::sha256(cert);
    let key = PrivateKeyDer::from_pem_slice(&platform::read(&config.key)?)?;
    // The explicit ring provider keeps the three supported CLI builds free of platform-specific TLS runtimes.
    #[expect(
        deprecated,
        reason = "rustls 0.23 warns about ring's lack of post-quantum algorithms"
    )]
    let provider = rustls::crypto::ring::default_provider();
    let mut tls = ServerConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()?
        .with_no_client_auth()
        .with_single_cert(certs, key)?;
    tls.alpn_protocols = vec![b"http/1.1".to_vec()];
    Ok((RustlsConfig::from_config(Arc::new(tls)), fingerprint))
}
