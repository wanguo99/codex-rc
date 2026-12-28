//! Linux direct enrollment reads a bounded snapshot of the service user's
//! known_hosts. A blocked exact match cannot fall through to first use.
use super::{Api, Fault, Os, Pin, SocketAddr, StatusCode, files};
use anyhow::Result;
use base64::{Engine, engine::general_purpose::STANDARD};
use ring::hmac;
use std::{
    collections::{HashMap, HashSet},
    path::Path,
};

pub(super) const BLOCKED: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "该地址已有独立的 SSH 主机信任配置，请核对配置。",
);

#[derive(Clone)]
struct Record {
    key: String,
    revoked: bool,
}

struct Hashed {
    salt: hmac::Key,
    digest: [u8; 20],
    record: Record,
}

impl Hashed {
    fn parse(name: &str, record: Record) -> Option<Self> {
        let (salt, digest) = name.strip_prefix("|1|")?.split_once('|')?;
        let salt = STANDARD.decode(salt).ok()?;
        if salt.len() != 20 {
            return None;
        }
        Some(Self {
            // OpenSSH's existing known_hosts |1| format authenticates the
            // exact endpoint token with HMAC-SHA1. No new hash is stored.
            salt: hmac::Key::new(hmac::HMAC_SHA1_FOR_LEGACY_USE_ONLY, &salt),
            digest: STANDARD.decode(digest).ok()?.try_into().ok()?,
            record,
        })
    }
}

#[derive(Default)]
pub(crate) struct Sources {
    pub(super) system: Option<Pin>,
    pub(crate) control: Option<crate::platform::SelfSocket>,
    plain: HashMap<String, Vec<Record>>,
    hashed: Vec<Hashed>,
    revocations: Vec<(String, Record)>,
}

// OpenSSH patterns may revoke an exact entry but never grant access.
// Endpoints are short ASCII numeric tokens. Match '*' and '?' iteratively.
fn revoked(pattern: &str, token: &str) -> bool {
    if let Ok(net) = pattern.parse::<ipnet::IpNet>() {
        return token
            .parse::<std::net::IpAddr>()
            .is_ok_and(|ip| net.contains(&ip));
    }
    let mut state = vec![false; token.len() + 1];
    state[0] = true;
    for byte in pattern.bytes() {
        if byte == b'*' {
            for idx in 1..state.len() {
                state[idx] |= state[idx - 1];
            }
        } else {
            for (idx, ch) in token.bytes().enumerate().rev() {
                state[idx + 1] = state[idx] && (byte == b'?' || byte == ch);
            }
            state[0] = false;
        }
    }
    state[token.len()]
}

impl Sources {
    pub(super) fn load() -> Result<Self> {
        let mut sources = Self {
            system: Self::system(Path::new("/etc/ssh/ssh_host_ed25519_key.pub"), 0)?,
            ..Self::default()
        };
        if let Some(home) = std::env::home_dir().filter(|p| p.is_absolute())
            && let Ok(bytes) = files::read(&home.join(".ssh/known_hosts"))
            && let Ok(data) = std::str::from_utf8(&bytes)
        {
            sources.import(data);
        }
        Ok(sources)
    }

    fn system(path: &Path, owner: u32) -> Result<Option<Pin>> {
        match path.symlink_metadata() {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
            result => {
                result?;
            }
        }
        let bytes = files::public_file(path, owner)?;
        Ok(Some(Pin::parse(
            Os::Linux,
            std::str::from_utf8(&bytes)?.trim(),
        )?))
    }

    fn import(&mut self, data: &str) {
        for line in data.lines() {
            let mut fields = line.split_whitespace().peekable();
            let revoked = fields.next_if_eq(&"@revoked").is_some();
            let (Some(names), Some("ssh-ed25519"), Some(encoded)) =
                (fields.next(), fields.next(), fields.next())
            else {
                continue;
            };
            let Ok(pin) = Pin::parse(Os::Linux, &format!("ssh-ed25519 {encoded}")) else {
                continue;
            };
            let record = Record {
                key: pin.key,
                revoked,
            };
            for name in names.split(',') {
                if name.starts_with('|') {
                    if let Some(hash) = Hashed::parse(name, record.clone()) {
                        self.hashed.push(hash);
                    }
                } else if crate::config::endpoint(name).is_ok() {
                    self.plain
                        .entry(name.into())
                        .or_default()
                        .push(record.clone());
                } else if revoked && name.contains(['*', '?', '/']) {
                    self.revocations.push((name.to_string(), record.clone()));
                }
            }
        }
    }

    pub(super) fn lookup(&self, addr: SocketAddr) -> Api<Option<Pin>> {
        if addr.ip().is_loopback() {
            return Ok(None);
        }
        let token = if addr.port() == 22 {
            addr.ip().to_string()
        } else {
            format!("[{}]:{}", addr.ip(), addr.port())
        };
        let hashed = self
            .hashed
            .iter()
            .filter(|entry| hmac::verify(&entry.salt, token.as_bytes(), &entry.digest).is_ok())
            .map(|entry| &entry.record);
        let patterns = self
            .revocations
            .iter()
            .filter(|(pattern, _)| revoked(pattern, &token))
            .map(|(_, record)| record);
        let mut allowed = HashSet::new();
        let mut revoked = HashSet::new();
        for record in self
            .plain
            .get(&token)
            .into_iter()
            .flatten()
            .chain(hashed)
            .chain(patterns)
        {
            if record.revoked {
                revoked.insert(&record.key);
            } else {
                allowed.insert(&record.key);
            }
        }
        if allowed.is_empty() && revoked.is_empty() {
            return Ok(None);
        }
        let mut valid = allowed.difference(&revoked);
        match (valid.next(), valid.next()) {
            (Some(&key), None) => Ok(Some(Pin {
                os: Os::Linux,
                key: key.clone(),
            })),
            _ => Err(BLOCKED),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::MetadataExt;
    fn synthetic_key() -> String {
        use ring::{
            rand::SystemRandom,
            signature::{Ed25519KeyPair, KeyPair},
        };
        let bytes = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new()).unwrap();
        let pair = Ed25519KeyPair::from_pkcs8(bytes.as_ref()).unwrap();
        let mut wire = b"\0\0\0\x0bssh-ed25519\0\0\0\x20".to_vec();
        wire.extend_from_slice(pair.public_key().as_ref());
        format!("ssh-ed25519 {}", STANDARD.encode(wire))
    }

    #[tokio::test]
    async fn key_exchange_only_releases_slots_and_cannot_grant_a_binding() {
        use super::super::{Trust, UNAVAILABLE};
        use std::time::Duration;
        let trust = Trust::default();
        let limit = Duration::from_millis(15);
        for result in [Err(super::super::DENIED), Ok(("invalid".to_string(), None))] {
            assert_eq!(
                trust.probe("owner", async { result }, limit).await,
                Err(UNAVAILABLE)
            );
        }
        assert_eq!(
            trust.probe("owner", std::future::pending(), limit).await,
            Err(UNAVAILABLE)
        );
        let key = synthetic_key();
        let (observed, platform) = trust
            .probe(
                "owner",
                async { Ok((key.clone(), Some(Os::Windows))) },
                limit,
            )
            .await
            .unwrap();
        assert_eq!(platform, Some(Os::Windows));
        assert_eq!(observed.key, key);
        assert!(observed.fingerprint().unwrap().starts_with("SHA256:"));
        assert!(trust.pending.lock().unwrap().is_empty());
    }

    #[test]
    fn system_key_requires_trusted_owner_and_permissions() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let path = tmp.path().join("system.pub");
        let owner = tmp.path().metadata()?.uid();
        assert!(Sources::system(&path, owner)?.is_none());
        let encoded = synthetic_key();
        std::fs::write(&path, &encoded)?;
        assert_eq!(Sources::system(&path, owner)?.unwrap().key, encoded);
        assert!(Sources::system(&path, owner.wrapping_add(1)).is_err());
        std::os::unix::fs::symlink(&path, tmp.path().join("alias"))?;
        assert!(Sources::system(&tmp.path().join("alias"), owner).is_err());
        Ok(())
    }
}
