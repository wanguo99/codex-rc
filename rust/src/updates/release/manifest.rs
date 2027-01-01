//! The signed bytes are sorted compact JSON followed by one LF. The two
//! package hashes cover the exact line printed by each executable.
use super::{Expected, Offer, Source};
use crate::{
    crypto::sha256,
    updates::discovery::{Version, release_version},
};
use anyhow::{Context, Result, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use ring::signature;
use serde::{Deserialize, Serialize};
use serde_json::Value;

pub(in crate::updates) const LIMIT: u64 = 160 * 1024 * 1024;
pub(in crate::updates) const SMALL: u64 = 16384;
pub(in crate::updates) const REPORT: u64 = 65536;

// Keep wire keys in lexical order for the canonical re-encoding check.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub(in crate::updates) struct Manifest {
    pub binary: String,
    channel: String,
    pub commit: String,
    format: u8,
    pub package_info_sha256: String,
    platform: String,
    pub previous: String,
    pub previous_binary: String,
    pub previous_package_info_sha256: String,
    runtime: String,
    schema: u64,
    pub sha256: String,
    pub size: u64,
    tag: Option<String>,
    pub version: String,
}

pub(in crate::updates) fn line(data: &impl Serialize) -> Result<Vec<u8>> {
    let mut bytes = serde_json::to_vec(data)?;
    bytes.push(b'\n');
    Ok(bytes)
}

pub(in crate::updates) fn is_hex(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

// The enrolled key is raw Ed25519. The embedded web report fingerprints the
// canonical SubjectPublicKeyInfo PEM, including its final newline.
pub(in crate::updates) fn pem_hash(key: &[u8; 32]) -> String {
    let mut der = vec![48, 42, 48, 5, 6, 3, 43, 101, 112, 3, 33, 0];
    der.extend_from_slice(key);
    sha256(
        format!(
            "-----BEGIN PUBLIC KEY-----\n{}\n-----END PUBLIC KEY-----\n",
            STANDARD.encode(der)
        )
        .as_bytes(),
    )
}

fn package(info: &Value, commit: &str, schema: u64) -> Result<Version> {
    let version = info["version"]
        .as_str()
        .and_then(release_version)
        .context("Invalid package version")?;
    ensure!(
        info["os"] == "linux"
            && info["arch"] == "x86_64"
            && info["apiVersion"].as_u64() == Some(2)
            && info["schemaVersion"].as_u64() == Some(schema)
            && info["coreSessionsOnly"] == true
            && info["commit"] == commit
            && info["rustCommit"] == commit
            && info["webCommit"] == commit
            && matches!(
                info["buildProfile"].as_str(),
                Some("build" | "package" | "update")
            )
            && info["webVersion"]
                .as_str()
                .and_then(release_version)
                .is_some()
            && info["sqliteVersion"]
                .as_str()
                .is_some_and(|v| !v.is_empty())
            && info["frontendFiles"].as_u64().is_some_and(|n| n >= 2)
            && ["exampleSha256", "frontendSha256", "updateKeySha256"]
                .iter()
                .all(|k| info[*k].as_str().is_some_and(|s| is_hex(s, 64))),
        "Incompatible Rust package"
    );
    Ok(version)
}

impl Manifest {
    pub(in crate::updates) fn verify(
        raw: &[u8],
        sig: &[u8],
        expected: &Expected<'_>,
    ) -> Result<Self> {
        ensure!(
            raw.len() <= SMALL as usize
                && sig.len() == 64
                && expected.key != [0; 32]
                && signature::UnparsedPublicKey::new(&signature::ED25519, expected.key)
                    .verify(raw, sig)
                    .is_ok(),
            "Invalid Rust release signature"
        );
        let m: Self = serde_json::from_slice(raw)
            .ok()
            .context("Invalid signed manifest")?;
        ensure!(
            line(&m)? == raw
                && m.format == 2
                && m.runtime == "rust"
                && m.platform == "linux-amd64"
                && (1..=LIMIT).contains(&m.size)
                && m.schema > 0
                && [
                    &m.sha256,
                    &m.binary,
                    &m.previous_binary,
                    &m.package_info_sha256,
                    &m.previous_package_info_sha256
                ]
                .into_iter()
                .all(|s| is_hex(s, 64))
                && is_hex(&m.commit, 40)
                && is_hex(&m.previous, 40)
                && m.previous == expected.commit
                && m.previous != m.commit,
            "Unexpected release manifest or predecessor"
        );
        let old = package(expected.current, expected.commit, m.schema)?;
        let current = line(expected.current)?;
        ensure!(
            current.len() <= REPORT as usize && m.previous_package_info_sha256 == sha256(&current),
            "Different running package"
        );
        let new = release_version(&m.version).context("Invalid release version")?;
        let stable = new.1;
        ensure!(
            new >= old && (expected.channel == "preview" || expected.channel == "stable" && stable),
            "Version or policy mismatch"
        );
        match expected.source {
            Source::Local => ensure!(
                m.channel == "private" && m.tag.is_none(),
                "Expected private publisher"
            ),
            Source::Github => ensure!(
                new > old
                    && m.channel == if stable { "stable" } else { "preview" }
                    && m.tag.as_deref().and_then(|s| s.strip_prefix('v'))
                        == Some(m.version.as_str())
                    && expected.current["updateKeySha256"] == pem_hash(&expected.key),
                "Expected newer tagged release from enrolled key"
            ),
        }
        Ok(m)
    }

    pub(in crate::updates) fn candidate(
        &self,
        raw: &[u8],
        expected: &Expected<'_>,
    ) -> Result<Value> {
        ensure!(
            sha256(raw) == self.package_info_sha256,
            "Different package report"
        );
        let info: Value = serde_json::from_slice(raw)
            .ok()
            .context("Invalid candidate report")?;
        package(&info, &self.commit, self.schema)?;
        ensure!(
            line(&info)? == raw
                && info["buildProfile"] == "update"
                && info["version"] == self.version
                && info
                    .get("previousCommit")
                    .is_none_or(|v| v == &self.previous)
                && (expected.source == Source::Local
                    || info["webVersion"] == self.version
                        && info["updateKeySha256"] == expected.current["updateKeySha256"]),
            "Mismatched candidate report"
        );
        Ok(info)
    }

    pub(in crate::updates) fn offer(&self, raw: &[u8]) -> Offer {
        Offer {
            commit: self.commit.clone(),
            version: self.version.clone(),
            size: self.size,
            manifest_hash: sha256(raw),
            binary: self.binary.clone(),
            previous_binary: self.previous_binary.clone(),
        }
    }
}
