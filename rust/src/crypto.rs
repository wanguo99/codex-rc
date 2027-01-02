//! Wire formats shared with passwords.py, browser_login.py and server/vault.py.
use anyhow::{Result, anyhow, ensure};
use argon2::{
    Algorithm, Argon2, Params, Version,
    password_hash::{PasswordHash, PasswordHasher, PasswordVerifier, SaltString},
};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use ring::{
    aead, digest, hmac,
    rand::{SecureRandom, SystemRandom},
};
use zeroize::Zeroizing;

pub fn random<const N: usize>() -> [u8; N] {
    let mut bytes = [0; N];
    SystemRandom::new()
        .fill(&mut bytes)
        .expect("OS random source unavailable");
    bytes
}

pub fn token() -> String {
    URL_SAFE_NO_PAD.encode(random::<32>())
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn sha256(data: &[u8]) -> String {
    hex(digest::digest(&digest::SHA256, data).as_ref())
}

/// Python's json.dumps defaults to ASCII, including surrogate pairs.
pub fn ascii_json(wire: &str) -> String {
    use std::fmt::Write;
    let mut out = String::with_capacity(wire.len());
    for unit in wire.encode_utf16() {
        if unit < 127 {
            out.push(unit as u8 as char);
        } else {
            let _ = write!(out, "\\u{unit:04x}");
        }
    }
    out
}

const MEMORY: u32 = 65536;
const ITERATIONS: u32 = 3;
const LANES: u32 = 1;

pub fn hash_password(password: &str) -> Result<String> {
    hash_with_minimum(password, 12)
}

/// Only the explicit first administrator may use the documented bootstrap default.
pub(crate) fn initial_password_hash(username: &str, password: &str) -> Result<String> {
    let minimum = if username == "admin" && password == "admin" {
        5
    } else {
        12
    };
    hash_with_minimum(password, minimum)
}

fn hash_with_minimum(password: &str, minimum: usize) -> Result<String> {
    ensure!(
        (minimum..=256).contains(&password.chars().count()),
        "Invalid password length"
    );
    let params =
        Params::new(MEMORY, ITERATIONS, LANES, Some(32)).map_err(|_| anyhow!("KDF parameters"))?;
    let salt = SaltString::encode_b64(&random::<16>()).map_err(|_| anyhow!("Password salt"))?;
    Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
        .hash_password(password.as_bytes(), &salt)
        .map(|v| v.to_string())
        .map_err(|_| anyhow!("Password hashing failed"))
}

pub fn verify_password(encoded: &str, password: &str) -> bool {
    PasswordHash::new(encoded).is_ok_and(|hash| {
        Argon2::default()
            .verify_password(password.as_bytes(), &hash)
            .is_ok()
    })
}

/// Only for an already verified login. Keep stronger parameters and allow
/// short legacy passwords to be rehashed without relaxing replacement policy.
pub(crate) fn upgrade_verified(encoded: &str, password: &str) -> Result<Option<String>> {
    let hash = PasswordHash::new(encoded).map_err(|_| anyhow!("Invalid verified hash"))?;
    let current = hash.algorithm.as_str() == "argon2id"
        && hash.version == Some(19)
        && [("m", MEMORY), ("t", ITERATIONS), ("p", LANES)]
            .into_iter()
            .all(|(key, minimum)| hash.params.get_decimal(key).is_some_and(|v| v >= minimum));
    if current {
        Ok(None)
    } else {
        hash_with_minimum(password, 1).map(Some)
    }
}

pub struct Secrets {
    // The installation root never changes during a Web session rotation.
    session: hmac::Key,
    web_auth: Option<hmac::Key>,
    vault: aead::LessSafeKey,
    terminal: hmac::Key,
}

// Python's authenticated history context uses json.dumps with its default
// comma spacing. Values here are scalars and nested arrays, never objects.
pub(crate) fn plan_wire(v: &serde_json::Value) -> String {
    match v {
        serde_json::Value::Array(a) => format!(
            "[{}]",
            a.iter().map(plan_wire).collect::<Vec<_>>().join(", ")
        ),
        _ => ascii_json(&v.to_string()),
    }
}

impl Secrets {
    pub(crate) fn terminal_space(
        &self,
        t: &crate::targets::Target,
        id: &str,
        l: &crate::connections::Live,
    ) -> String {
        use crate::rpc::Account::*;
        use serde_json::json;
        let p = match &l.account {
            Chat(u, w) => json!([u, w]),
            ApiKey => json!(["apiKey", l.epoch]),
            LoggedOut => json!(["none", l.epoch]),
        };
        let b = &t.binding;
        let v = plan_wire(&json!([
            t.owner,
            t.workspace,
            t.id,
            [
                b.addr.ip().to_string(),
                b.addr.port(),
                b.login,
                b.socket,
                b.pin.key
            ],
            id,
            p
        ]));
        let mut c = hmac::Context::with_key(&self.terminal);
        c.update(b"codex-rc/terminal/v1\0");
        c.update(v.as_bytes());
        format!("rc-{}", hex(&c.sign().as_ref()[..20]))
    }
    pub(crate) fn plan_key(&self) -> aead::LessSafeKey {
        self.session_cipher(b"codex-rc/personal/plan/v1")
    }
    pub(crate) fn session_cipher(&self, label: &[u8]) -> aead::LessSafeKey {
        let seed = hmac::sign(&self.session, label);
        aead::LessSafeKey::new(
            aead::UnboundKey::new(&aead::AES_256_GCM, seed.as_ref()).expect("SHA-256 key"),
        )
    }
    pub(crate) fn plan_binding(&self, t: &crate::targets::Target, revision: i64) -> String {
        let b = &t.binding;
        let input = plan_wire(&serde_json::json!([
            "thread-binding-v1",
            t.id,
            t.workspace,
            t.owner,
            revision,
            [
                b.id,
                b.addr.ip().to_string(),
                b.addr.port(),
                b.login,
                b.persisted_socket(),
                b.pin.key
            ]
        ]));
        hex(hmac::sign(&self.session, input.as_bytes()).as_ref())
    }
    pub fn new(session: &[u8], vault: &[u8]) -> Result<Self> {
        ensure!(
            session.len() == 32 && vault.len() == 32,
            "Invalid private keys"
        );
        let key = aead::UnboundKey::new(&aead::AES_256_GCM, vault)
            .map_err(|_| anyhow!("Invalid vault key"))?;
        Ok(Self {
            session: hmac::Key::new(hmac::HMAC_SHA256, session),
            web_auth: None,
            vault: aead::LessSafeKey::new(key),
            terminal: hmac::Key::new(hmac::HMAC_SHA256, vault),
        })
    }

    pub(crate) fn set_web_auth_key(&mut self, key: Option<&[u8; 32]>) {
        self.web_auth = key.map(|bytes| hmac::Key::new(hmac::HMAC_SHA256, bytes));
    }

    pub fn digest(&self, purpose: &str, value: &str) -> String {
        // Only Python WebAuth.digest domains follow web_auth_key. Version 1
        // uses the root directly. Durable bindings always use that same root.
        let key = match purpose {
            "session" | "browser" | "login-name" | "login-source" | "register-source"
            | "recovery-name" | "recovery-source" => {
                self.web_auth.as_ref().unwrap_or(&self.session)
            }
            _ => &self.session,
        };
        Self::session_digest(key, purpose, value)
    }

    /// Account tickets and self-recovery codes have a separate wire domain.
    pub fn account_digest(&self, purpose: &str, code: &str) -> String {
        let mut ctx = hmac::Context::with_key(&self.session);
        ctx.update(format!("codex-rc:account:{purpose}:").as_bytes());
        ctx.update(code.as_bytes());
        hex(ctx.sign().as_ref())
    }

    /// Verify the stored lowercase tag with the same wire domain as issuance.
    pub fn verify_recovery(&self, code: &str, stored: &str) -> bool {
        if stored.len() != 64
            || !stored
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return false;
        }
        let mut tag = [0; 32];
        for (chunk, byte) in stored
            .as_bytes()
            .as_chunks::<2>()
            .0
            .iter()
            .zip(tag.iter_mut())
        {
            let Some(parsed) = std::str::from_utf8(chunk)
                .ok()
                .and_then(|s| u8::from_str_radix(s, 16).ok())
            else {
                return false;
            };
            *byte = parsed;
        }
        let input = Zeroizing::new(format!("codex-rc:account:self-recovery:{code}"));
        hmac::verify(&self.session, input.as_bytes(), &tag).is_ok()
    }

    fn session_digest(key: &hmac::Key, purpose: &str, value: &str) -> String {
        let mut ctx = hmac::Context::with_key(key);
        ctx.update(format!("codex-rc:central:{purpose}:").as_bytes());
        ctx.update(value.as_bytes());
        hex(ctx.sign().as_ref())
    }

    /// The read-only audit command needs no SSH vault key.
    pub fn state_stamp(session: &[u8], marker: &str) -> Result<String> {
        ensure!(session.len() == 32, "Invalid session key");
        let key = hmac::Key::new(hmac::HMAC_SHA256, session);
        Ok(Self::session_digest(&key, "isolation", marker))
    }

    /// Match Python json.dumps(..., separators=(",", ":")) including
    /// ensure_ascii for the v2 preference and operation account scopes.
    pub fn account_scope(&self, parts: &[&str]) -> String {
        self.json_digest(&serde_json::json!(parts))
    }

    /// Python signs compact, ASCII-escaped JSON. serde_json::Value sorts
    /// object keys recursively, as required by OperationJournal.fingerprint.
    pub fn json_digest(&self, value: &serde_json::Value) -> String {
        let wire = ascii_json(&value.to_string());
        hex(hmac::sign(&self.session, wire.as_bytes()).as_ref())
    }

    pub(crate) fn verify_json_digest(&self, value: &serde_json::Value, tag: &[u8; 32]) -> bool {
        let wire = ascii_json(&value.to_string());
        hmac::verify(&self.session, wire.as_bytes(), tag).is_ok()
    }

    /// ScopedCursor signs compact JSON and uses unpadded URL-safe base64.
    pub fn cursor_signature(&self, context: &serde_json::Value) -> String {
        let wire = ascii_json(&context.to_string());
        URL_SAFE_NO_PAD.encode(hmac::sign(&self.session, wire.as_bytes()))
    }

    pub fn verify_cursor(&self, context: &serde_json::Value, signature: &str) -> bool {
        let Ok(tag) = URL_SAFE_NO_PAD.decode(signature) else {
            return false;
        };
        let wire = ascii_json(&context.to_string());
        hmac::verify(&self.session, wire.as_bytes(), &tag).is_ok()
    }

    pub(crate) fn goal_directory(&self, fields: &serde_json::Value) -> uuid::Uuid {
        let wire = ascii_json(&fields.to_string());
        let tag = hmac::sign(&self.session, wire.as_bytes());
        uuid::Builder::from_random_bytes(tag.as_ref()[..16].try_into().expect("HMAC-SHA256 prefix"))
            .into_uuid()
    }

    pub(crate) fn verify_goal_text(&self, fp: &str, text: &str) -> bool {
        let Some((digest, hex)) = fp.strip_prefix("g1:").and_then(|s| s.split_once(':')) else {
            return false;
        };
        if digest.len() != 64
            || hex.len() != 64
            || !digest
                .bytes()
                .chain(hex.bytes())
                .all(|x| x.is_ascii_hexdigit() && !x.is_ascii_uppercase())
        {
            return false;
        }
        let mut tag = [0u8; 32];
        for (byte, s) in tag.iter_mut().zip(hex.as_bytes().as_chunks::<2>().0) {
            *byte = u8::from_str_radix(std::str::from_utf8(s).expect("ASCII"), 16).expect("hex");
        }
        let message = format!("goal-text-v1\0{digest}\0{text}");
        hmac::verify(&self.session, message.as_bytes(), &tag).is_ok()
    }

    /// Bind a later goal attachment read to both the accepted request and
    /// its exact UTF-8 text. Neither the path nor the text is journaled.
    pub fn goal_fingerprint(&self, request: &str, objective: &str) -> String {
        let mut ctx = hmac::Context::with_key(&self.session);
        ctx.update(b"goal-text-v1\0");
        ctx.update(request.as_bytes());
        ctx.update(b"\0");
        ctx.update(objective.as_bytes());
        format!("g1:{request}:{}", hex(ctx.sign().as_ref()))
    }

    pub fn seal(&self, aad: &[u8], plain: &[u8]) -> Result<([u8; 12], Vec<u8>)> {
        let nonce = random();
        let mut buf = plain.to_vec();
        self.vault
            .seal_in_place_append_tag(
                aead::Nonce::assume_unique_for_key(nonce),
                aead::Aad::from(aad),
                &mut buf,
            )
            .map_err(|_| anyhow!("Vault encryption failed"))?;
        Ok((nonce, buf))
    }

    pub fn open(&self, aad: &[u8], nonce: &[u8], data: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
        let mut buf = Zeroizing::new(data.to_vec());
        let nonce = aead::Nonce::try_assume_unique_for_key(nonce)
            .map_err(|_| anyhow!("Invalid vault nonce"))?;
        let len = self
            .vault
            .open_in_place(nonce, aead::Aad::from(aad), &mut buf)
            .map_err(|_| anyhow!("Vault authentication failed"))?
            .len();
        buf.truncate(len);
        Ok(buf)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn personal_code_only_matches_its_exact_registration_domain() {
        let keys = Secrets::new(&random::<32>(), &random::<32>()).unwrap();
        let code = token();
        let tag = keys.account_digest("self-recovery", &code);
        assert!(keys.verify_recovery(&code, &tag));
        assert!(!keys.verify_recovery(&token(), &tag));
        assert!(!keys.verify_recovery(&code, &keys.account_digest("recovery", &code)));
        assert!(!keys.verify_recovery(&code, &tag[..63]));
        assert!(!keys.verify_recovery(&code, &"字".repeat(22)));
    }

    #[test]
    fn legacy_login_upgrade_preserves_stronger_settings_and_short_passwords() {
        let password = token();
        let short = &password[..5];
        let encode = |memory, iterations| {
            let params = Params::new(memory, iterations, 1, Some(32)).unwrap();
            let salt = SaltString::encode_b64(&random::<16>()).unwrap();
            Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
                .hash_password(short.as_bytes(), &salt)
                .unwrap()
                .to_string()
        };
        let old = encode(8192, 1);
        assert!(verify_password(&old, short));
        let updated = upgrade_verified(&old, short).unwrap().unwrap();
        assert!(verify_password(&updated, short));
        assert!(upgrade_verified(&updated, short).unwrap().is_none());
        assert!(
            upgrade_verified(&encode(65536, 4), short)
                .unwrap()
                .is_none()
        );
        assert!(hash_password(short).is_err());
    }

    #[test]
    fn saved_credential_is_bound_to_owner_and_target() {
        let s = Secrets::new(&random::<32>(), &random::<32>()).unwrap();
        let (nonce, ciphertext) = s.seal(b"a/one", b"fixture").unwrap();
        assert_eq!(
            s.open(b"a/one", &nonce, &ciphertext).unwrap().as_slice(),
            b"fixture"
        );
        assert!(s.open(b"b/one", &nonce, &ciphertext).is_err());
        assert!(s.open(b"a/two", &nonce, &ciphertext).is_err());
    }
}
