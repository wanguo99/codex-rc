//! Only the owner can request a remembered credential. Private key uploads are one-shot.
use crate::{
    auth::User,
    ssh::Credential,
    store::{Store, id, now, vault_rotation::versioned_aad},
    targets::{self, Target},
    web::{Api, App, BAD, Fault, INTERNAL, STALE},
};
use axum::http::StatusCode;
use serde::{Deserialize, Deserializer, de::Error};
use serde_json::json;
use sqlx::{Row, SqliteConnection};
use std::sync::OnceLock;
use zeroize::Zeroizing;

// A public-only registration survives master key rotation unchanged. Only
// the candidate in that case has ciphertext under the current vault key.
macro_rules! rotation_source {
    ($version:literal) => {
        concat!(
            " AND typeof(a.key_version)='integer' AND ((a.kind='dedicated' AND a.key_version=",
            $version,
            ")
             OR (a.kind='public_only' AND a.nonce IS NULL AND a.ciphertext IS NULL
                 AND a.key_version BETWEEN 1 AND ",
            $version,
            "))"
        )
    };
}

mod dedicated;
mod key_inputs;
#[cfg(test)]
mod test_support;
pub(crate) use dedicated::{credentials, generate, prepare_rotation, remove_candidate};
pub(crate) use key_inputs::{KeyInputs, enrollment_error};

const WINDOW: usize = 300;
pub(crate) const CANNOT_LOAD: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "已保存 SSH 密码不可用或已变化，请重新输入。",
);
const UNUSABLE: Fault = Fault(
    StatusCode::CONFLICT,
    "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
    "保存的 SSH 凭据不可用，请在详情中检查。",
);
pub(crate) fn restore_error(error: Fault) -> Fault {
    if matches!(error, CANNOT_LOAD | dedicated::CHANGED) {
        UNUSABLE
    } else {
        error
    }
}
const CANNOT_SAVE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "加密凭据库不可用，无法记住 SSH 密码。",
);

// Fault accepts only static public strings. The finite window bounds the
// cache and no submitted user data is included in a denial.
pub(crate) fn verification_limit(label: &'static str, seconds: usize) -> Fault {
    const LABELS: [&str; 6] = [
        "此 SSH 连接的",
        "当前账号的新增连接",
        "此 SSH 主机的",
        "服务器的新增连接",
        "当前账号的私钥",
        "服务器的私钥",
    ];
    static MESSAGES: [[OnceLock<String>; WINDOW]; LABELS.len()] =
        [const { [const { OnceLock::new() }; WINDOW] }; LABELS.len()];
    let Some(index) = LABELS.iter().position(|item| *item == label) else {
        return crate::web::BUSY;
    };
    let wait = seconds.clamp(1, WINDOW);
    let detail = MESSAGES[index][wait - 1]
        .get_or_init(|| format!("{label}验证次数达到上限，请 {wait} 秒后重试。"));
    Fault(StatusCode::TOO_MANY_REQUESTS, "HTTP_429", detail)
}

#[derive(Deserialize)]
#[serde(
    tag = "method",
    rename_all = "snake_case",
    rename_all_fields = "camelCase",
    deny_unknown_fields
)]
pub enum Input {
    Password {
        operation_id: uuid::Uuid,
        #[serde(deserialize_with = "secret::<1024, _>")]
        password: Zeroizing<String>,
        #[serde(default)]
        remember: bool,
    },
    PrivateKey {
        operation_id: uuid::Uuid,
        #[serde(deserialize_with = "secret::<16384, _>")]
        private_key: Zeroizing<String>,
        #[serde(default, deserialize_with = "phrase")]
        passphrase: Option<Zeroizing<String>>,
    },
    SavedPassword {
        operation_id: uuid::Uuid,
        revision: uuid::Uuid,
    },
    Dedicated {
        operation_id: uuid::Uuid,
        revision: std::num::NonZeroU64,
    },
    Candidate {
        operation_id: uuid::Uuid,
        candidate_id: uuid::Uuid,
        #[serde(deserialize_with = "candidate_revision")]
        revision: i64,
    },
}

fn candidate_revision<'de, D: Deserializer<'de>>(d: D) -> Result<i64, D::Error> {
    let revision = i64::deserialize(d)?;
    if revision < 2 {
        return Err(D::Error::custom("Invalid candidate revision"));
    }
    Ok(revision)
}

// Match the reference request model before any pin, budget or target lookup.
// JSON strings count Unicode scalar values, not UTF-8 bytes.
fn secret<'de, const MAX: usize, D: Deserializer<'de>>(
    d: D,
) -> Result<Zeroizing<String>, D::Error> {
    let value = Zeroizing::new(String::deserialize(d)?);
    if value.is_empty() || value.chars().count() > MAX {
        return Err(D::Error::custom("Invalid credential length"));
    }
    Ok(value)
}

fn phrase<'de, D: Deserializer<'de>>(d: D) -> Result<Option<Zeroizing<String>>, D::Error> {
    let value = Option::<String>::deserialize(d)?.map(Zeroizing::new);
    if value.as_ref().is_some_and(|v| v.chars().count() > 1024) {
        return Err(D::Error::custom("Invalid passphrase length"));
    }
    Ok(value)
}

// Password revisions are UUID strings. Dedicated key revisions are integers.
fn aad(t: &Target, revision: impl serde::Serialize, public: &str) -> String {
    let b = &t.binding;
    let fields = json!([
        "codex-rc:credential:v1",
        b.id,
        t.workspace,
        t.owner,
        b.addr.ip(),
        b.addr.port(),
        b.login,
        b.persisted_socket(),
        b.pin.key,
        t.id,
        revision,
        public
    ]);
    crate::crypto::ascii_json(&fields.to_string())
}

fn password_aad(version: i64, t: &Target, revision: &str) -> Vec<u8> {
    let context = format!("codex-rc:ssh-password:v1:{}", aad(t, revision, ""));
    versioned_aad(version, context.as_bytes())
}

// Prepare the encrypted value before dialing. Only a verified attempt can
// publish it, guarded by the original binding, password revision and vault.
pub struct PreparedPassword {
    expected: Option<String>,
    revision: String,
    nonce: [u8; 12],
    ciphertext: Vec<u8>,
}

pub enum Storage {
    Temporary,
    Remember(PreparedPassword),
    Dedicated {
        revision: i64,
        candidate: Option<String>,
    },
    Saved,
}
pub struct Proof {
    pub op: String,
    pub credential: Credential,
    pub storage: Storage,
    vault_version: i64,
}

impl Proof {
    pub(crate) fn candidate(&self) -> Option<&str> {
        match &self.storage {
            Storage::Dedicated { candidate, .. } => candidate.as_deref(),
            _ => None,
        }
    }

    /// Before admission or while awaiting the peer, verify the staged public
    /// identity without decrypting the key again. Publication checks the pair.
    pub(crate) async fn check_candidate(&self, db: &mut SqliteConnection, t: &Target) -> Api<()> {
        if !matches!(self.storage, Storage::Temporary)
            && !Store::vault_ready(db, self.vault_version)
                .await
                .unwrap_or(false)
        {
            return Err(STALE);
        }
        let Storage::Dedicated {
            revision,
            candidate: Some(candidate),
        } = &self.storage
        else {
            return Ok(());
        };
        let Credential::Key(signer) = &self.credential else {
            return Err(BAD);
        };
        let valid: bool = sqlx::query_scalar(concat!(
            "SELECT EXISTS(SELECT 1 FROM target_credentials a
             JOIN candidate_credentials c ON c.target_id=a.target_id AND c.revision=a.revision+1
             WHERE a.target_id=? AND a.binding_id=? AND a.workspace_id=? AND a.user_id=?
             AND c.key_version=? AND c.revision=? AND c.id=? AND c.public_key=?",
            rotation_source!("c.key_version"),
            ")"
        ))
        .bind(&t.id)
        .bind(&t.binding.id)
        .bind(&t.workspace)
        .bind(&t.owner)
        .bind(self.vault_version)
        .bind(revision)
        .bind(candidate)
        .bind(signer.public_key().to_openssh().map_err(|_| STALE)?)
        .fetch_one(db)
        .await?;
        if !valid {
            return Err(STALE);
        }
        Ok(())
    }
}

impl Input {
    pub(crate) fn saved(t: &Target, operation_id: uuid::Uuid) -> Api<Self> {
        match t.saved_revision() {
            Some(targets::SavedRevision::Password(version)) => Ok(Self::SavedPassword {
                operation_id,
                revision: version.parse().map_err(|_| UNUSABLE)?,
            }),
            Some(targets::SavedRevision::Dedicated(version)) => Ok(Self::Dedicated {
                operation_id,
                revision: u64::try_from(version)
                    .ok()
                    .and_then(std::num::NonZeroU64::new)
                    .ok_or(UNUSABLE)?,
            }),
            None => Err(Fault(
                StatusCode::CONFLICT,
                "SAVED_SSH_CREDENTIALS_UNAVAILABLE",
                "请在详情中验证并保存此连接的 SSH 凭据。",
            )),
        }
    }

    /// Automatic callers must still hold the credential selected for the
    /// verified grant. Never retry a failed load with another method.
    pub(crate) async fn restore(app: &App, user: &User, t: &Target) -> Api<Proof> {
        if !t
            .saved_revision()
            .is_some_and(|version| version.matches(&t.recovery))
        {
            return Err(STALE);
        }
        Self::saved(t, uuid::Uuid::new_v4())?
            .resolve(app, user, t)
            .await
    }

    pub fn operation_id(&self) -> uuid::Uuid {
        match self {
            Self::Password { operation_id, .. }
            | Self::PrivateKey { operation_id, .. }
            | Self::SavedPassword { operation_id, .. }
            | Self::Dedicated { operation_id, .. }
            | Self::Candidate { operation_id, .. } => *operation_id,
        }
    }

    pub async fn resolve(self, app: &App, user: &User, t: &Target) -> Api<Proof> {
        let op = self.operation_id().to_string();
        let (credential, storage) = match self {
            Self::Dedicated { revision, .. } => {
                let revision = i64::try_from(revision.get()).map_err(|_| dedicated::CHANGED)?;
                dedicated::resolve(app, user, t, revision, None).await?
            }
            Self::Candidate {
                revision,
                candidate_id,
                ..
            } => dedicated::resolve(app, user, t, revision, Some(candidate_id.to_string())).await?,
            Self::Password {
                password, remember, ..
            } => {
                let storage = if remember {
                    Storage::Remember(prepare(app, user, t, &password).await?)
                } else {
                    Storage::Temporary
                };
                (Credential::Password(password), storage)
            }
            Self::PrivateKey {
                private_key,
                passphrase,
                ..
            } => (
                app.key_inputs
                    .decode(app, user, private_key, passphrase)
                    .await?,
                Storage::Temporary,
            ),
            Self::SavedPassword { revision, .. } => {
                if t.password.as_ref() != Some(&revision.to_string()) {
                    return Err(CANNOT_LOAD);
                }
                (load(app, user, t).await?, Storage::Saved)
            }
        };
        Ok(Proof {
            op,
            credential,
            storage,
            vault_version: app.store.vault_version,
        })
    }
}

// Discovery checks file shape and rotation status. Sensitive use verifies the marker.
pub(crate) async fn available(app: &App) -> bool {
    let Ok(mut db) = app.store.db.acquire().await else {
        return false;
    };
    available_in(app, &mut db).await
}

async fn available_in(app: &App, db: &mut SqliteConnection) -> bool {
    let dir = &app.cfg.dir;
    crate::platform::check_private(dir, true).is_ok()
        && crate::platform::read(&dir.join("vault-key")).is_ok_and(|key| key.len() == 32)
        && Store::vault_ready(db, app.store.vault_version)
            .await
            .unwrap_or(false)
}

async fn prepare(app: &App, user: &User, t: &Target, password: &str) -> Api<PreparedPassword> {
    let mut tx = app.store.db.begin().await?;
    if t.is_enrolling() {
        t.check_enrollment(&mut tx, user).await?;
    } else if targets::lookup(&mut tx, user, &t.id).await? != *t {
        return Err(STALE);
    }
    writable(app, &mut tx, t).await?;
    let revision = id();
    let (nonce, ciphertext) = app
        .store
        .keys
        .seal(
            &password_aad(app.store.vault_version, t, &revision),
            password.as_bytes(),
        )
        .map_err(|_| INTERNAL)?;
    tx.commit().await?;
    Ok(PreparedPassword {
        expected: t.password.clone(),
        revision,
        nonce,
        ciphertext,
    })
}

/// Never overwrite a credential owned by another binding or key version.
async fn writable(app: &App, db: &mut SqliteConnection, t: &Target) -> Api<()> {
    app.store
        .check_active_vault(db, &app.cfg.dir)
        .await
        .map_err(|_| CANNOT_SAVE)?;
    let matching: Option<bool> = sqlx::query_scalar(
        "SELECT binding_id=? AND workspace_id=? AND user_id=? AND revision IS ? AND key_version=?
         FROM target_passwords WHERE target_id=?",
    )
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(t.password.as_deref())
    .bind(app.store.vault_version)
    .bind(&t.id)
    .fetch_optional(&mut *db)
    .await?;
    if !matching.unwrap_or(t.password.is_none()) {
        return Err(CANNOT_SAVE);
    }
    if t.is_enrolling()
        && (matching.is_some()
            || sqlx::query_scalar::<_, bool>(
                "SELECT EXISTS(SELECT 1 FROM connection_attempts WHERE target_id=?)",
            )
            .bind(&t.id)
            .fetch_one(db)
            .await?)
    {
        return Err(STALE);
    }
    Ok(())
}

async fn saved_bytes(app: &App, db: &mut SqliteConnection, t: &Target) -> Api<Zeroizing<Vec<u8>>> {
    let revision = t.password.as_deref().ok_or(CANNOT_LOAD)?;
    app.store
        .check_active_vault(db, &app.cfg.dir)
        .await
        .map_err(|_| CANNOT_LOAD)?;
    let row = sqlx::query(
        "SELECT nonce,ciphertext FROM target_passwords
         WHERE target_id=? AND binding_id=? AND workspace_id=? AND user_id=? AND revision=? AND key_version=?",
    )
    .bind(&t.id)
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(revision)
    .bind(app.store.vault_version)
    .fetch_optional(db)
    .await?
    .ok_or(CANNOT_LOAD)?;
    app.store
        .keys
        .open(
            &password_aad(app.store.vault_version, t, revision),
            row.try_get("nonce").map_err(|_| CANNOT_LOAD)?,
            row.try_get("ciphertext").map_err(|_| CANNOT_LOAD)?,
        )
        .map_err(|_| CANNOT_LOAD)
}

pub async fn load(app: &App, user: &User, t: &Target) -> Api<Credential> {
    t.binding.check(&app.cfg, &user.id)?;
    let mut tx = app.store.db.begin().await?;
    if &targets::lookup(&mut tx, user, &t.id).await? != t {
        return Err(STALE);
    }
    let bytes = saved_bytes(app, &mut tx, t).await?;
    let value = std::str::from_utf8(&bytes).map_err(|_| CANNOT_LOAD)?;
    Ok(Credential::Password(Zeroizing::new(value.to_owned())))
}

/// Return only the version verified on this connection. A one-shot key
/// must not re-enable automatic use of an unrelated stored password.
pub async fn save(
    app: &App,
    db: &mut SqliteConnection,
    t: &Target,
    proof: &Proof,
) -> Api<Option<String>> {
    let prepared = match &proof.storage {
        Storage::Temporary => return Ok(None),
        _ if proof.vault_version != app.store.vault_version => return Err(STALE),
        Storage::Dedicated {
            revision,
            candidate,
        } => {
            // Re-open the exact key in the publication transaction after all
            // remote waits, then compare its derived public key with the signer.
            let Credential::Key(signer) = &proof.credential else {
                return Err(BAD);
            };
            let current = dedicated::load(app, db, t, *revision, candidate.as_deref())
                .await
                .map_err(|error| {
                    if candidate.is_some() && error == dedicated::CHANGED {
                        STALE
                    } else {
                        error
                    }
                })?;
            if current.public_key() != signer.public_key() {
                return Err(STALE);
            }
            if let Some(id) = candidate {
                dedicated::promote(db, t, id, *revision, proof.vault_version).await?;
            }
            return Ok(None);
        }
        Storage::Saved => {
            // The SSH handshake and catalog lookup yielded after the original
            // read. Never publish a connection for a now-invalid proof.
            let Credential::Password(password) = &proof.credential else {
                return Err(BAD);
            };
            if saved_bytes(app, db, t).await?.as_slice() != password.as_bytes() {
                return Err(CANNOT_LOAD);
            }
            return Ok(t.password.clone());
        }
        Storage::Remember(prepared) => prepared,
    };
    if prepared.expected != t.password {
        return Err(STALE);
    }
    let Credential::Password(password) = &proof.credential else {
        return Err(BAD);
    };
    writable(app, db, t).await?;
    let checked = app
        .store
        .keys
        .open(
            &password_aad(proof.vault_version, t, &prepared.revision),
            &prepared.nonce,
            &prepared.ciphertext,
        )
        .map_err(|_| CANNOT_SAVE)?;
    if checked.as_slice() != password.as_bytes() {
        return Err(CANNOT_SAVE);
    }
    sqlx::query("INSERT INTO target_passwords(target_id,binding_id,workspace_id,user_id,revision,nonce,ciphertext,updated_at,key_version)
        VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(target_id) DO UPDATE SET revision=excluded.revision,nonce=excluded.nonce,
        ciphertext=excluded.ciphertext,updated_at=excluded.updated_at,key_version=excluded.key_version")
        .bind(&t.id).bind(&t.binding.id).bind(&t.workspace).bind(&t.owner).bind(&prepared.revision)
        .bind(prepared.nonce.as_slice()).bind(prepared.ciphertext.as_slice()).bind(now())
        .bind(proof.vault_version).execute(db).await?;
    Ok(Some(prepared.revision.clone()))
}

pub(crate) async fn audit(
    db: &mut SqliteConnection,
    user: &User,
    target: &str,
    action: &'static str,
) -> Api<()> {
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
         VALUES(?,?,?,?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(action)
    .bind(target)
    .bind(now())
    .execute(db)
    .await?;
    Ok(())
}
