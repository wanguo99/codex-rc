use crate::{config::Config, crypto, platform};
use anyhow::{Context, Result, ensure};
use axum_server::tls_rustls::RustlsConfig;
use rcgen::{CertificateParams, DistinguishedName, DnType, KeyPair, PKCS_ECDSA_P256_SHA256};
use rustls::{
    ServerConfig,
    pki_types::{CertificateDer, PrivateKeyDer, pem::PemObject},
};
use std::{
    fs,
    sync::Arc,
    time::{Duration, SystemTime},
};
use x509_parser::{extensions::GeneralName, prelude::parse_x509_certificate};
use zeroize::Zeroizing;

pub fn generate_loopback() -> Result<(String, Zeroizing<String>)> {
    let key = Zeroizing::new(KeyPair::generate_for(&PKCS_ECDSA_P256_SHA256)?.serialize_pem());
    Ok((issue_for_existing_key(&key)?, key))
}

/// Called only during interactive bootstrap, including an interrupted key publication.
pub fn issue_for_existing_key(key: &str) -> Result<String> {
    let key = KeyPair::from_pem_and_sign_algo(key, &PKCS_ECDSA_P256_SHA256)?;
    let mut params = CertificateParams::new(vec!["localhost".into(), "127.0.0.1".into()])?;
    let mut subject = DistinguishedName::new();
    subject.push(DnType::CommonName, "Codex RC localhost");
    params.distinguished_name = subject;
    let now = SystemTime::now();
    params.not_before = (now - Duration::from_secs(300)).into();
    params.not_after = (now + Duration::from_secs(365 * 86400)).into();
    Ok(params.self_signed(&key)?.pem())
}

pub fn load(config: &Config) -> Result<(RustlsConfig, String)> {
    let pem = if config.generate_tls {
        platform::read(&config.cert)?
    } else {
        Zeroizing::new(fs::read(&config.cert).context("Cannot read TLS certificate")?)
    };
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn continuation_reuses_the_original_loopback_key() -> Result<()> {
        let (first, key) = generate_loopback()?;
        let second = issue_for_existing_key(&key)?;
        let first = CertificateDer::from_pem_slice(first.as_bytes())?;
        let second = CertificateDer::from_pem_slice(second.as_bytes())?;
        let (_, a) = parse_x509_certificate(&first).unwrap();
        let (_, b) = parse_x509_certificate(&second).unwrap();
        assert_eq!(a.public_key().raw, b.public_key().raw);
        assert_eq!(a.subject(), a.issuer());
        assert_eq!(a.subject().to_string(), "CN=Codex RC localhost");
        assert!(issue_for_existing_key("invalid").is_err());
        Ok(())
    }
}
