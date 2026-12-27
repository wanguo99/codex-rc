//! Only the owner can request a remembered credential. Private key uploads are one-shot.
use crate::{
    auth::User,
    ssh::Credential,
    store::{id, now},
    targets::{self, Target},
    web::{Api, App, BAD, DENIED, Fault, INTERNAL, STALE},
};
use axum::http::StatusCode;
use serde::{Deserialize, Deserializer, de::Error};
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::sync::OnceLock;
use zeroize::Zeroizing;

mod key_inputs;
pub(crate) use key_inputs::{KeyInputs, enrollment_error};

const WINDOW: usize = 300;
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
        revision: String,
    },
    // Recognize the two stock connect requests without ever looking up a key.
    Dedicated {
        operation_id: uuid::Uuid,
        #[serde(rename = "revision")]
        _revision: u64,
    },
    Candidate {
        operation_id: uuid::Uuid,
        #[serde(rename = "candidateId")]
        _candidate_id: uuid::Uuid,
        #[serde(rename = "revision")]
        _revision: u64,
    },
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

fn password_aad(t: &Target, revision: &str) -> Vec<u8> {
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
        ""
    ]);
    format!("codex-rc:ssh-password:v1:{fields}").into_bytes()
}

#[derive(Clone, Copy, PartialEq)]
pub enum Storage {
    Temporary,
    Remember,
    Saved,
}
pub struct Proof {
    pub op: String,
    pub credential: Credential,
    pub storage: Storage,
}

impl Input {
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
            Self::Dedicated { .. } | Self::Candidate { .. } => {
                return Err(crate::stubs::UNAVAILABLE);
            }
            Self::Password {
                password, remember, ..
            } => {
                let storage = if remember {
                    app.store
                        .check_vault_write(&mut *app.store.db.acquire().await?, &app.cfg.dir)
                        .await
                        .map_err(|_| CANNOT_SAVE)?;
                    Storage::Remember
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
                if t.password.as_deref() != Some(&revision) {
                    return Err(STALE);
                }
                (load(app, user, t).await?, Storage::Saved)
            }
        };
        Ok(Proof {
            op,
            credential,
            storage,
        })
    }
}

// Public capability only. Startup verifies the key against vault_metadata.
pub(crate) async fn available(app: &App) -> bool {
    let dir = &app.cfg.dir;
    crate::platform::check_private(dir, true).is_ok()
        && crate::platform::read(&dir.join("vault-key")).is_ok_and(|key| key.len() == 32)
        && app.store.vault_ready().await.unwrap_or(false)
}

pub async fn load(app: &App, user: &User, t: &Target) -> Api<Credential> {
    let revision = t.password.as_deref().ok_or(STALE)?;
    t.binding.check(&app.cfg, &user.id)?;
    let mut tx = app.store.db.begin().await?;
    if &targets::lookup(&mut tx, user, &t.id).await? != t {
        return Err(STALE);
    }
    let row=sqlx::query("SELECT nonce,ciphertext FROM target_passwords
        WHERE target_id=? AND binding_id=? AND workspace_id=? AND user_id=? AND revision=? AND key_version=1")
        .bind(&t.id).bind(&t.binding.id).bind(&user.workspace).bind(&user.id).bind(revision).fetch_one(&mut *tx).await?;
    let bytes = app
        .store
        .keys
        .open(
            &password_aad(t, revision),
            row.try_get("nonce")?,
            row.try_get("ciphertext")?,
        )
        .map_err(|_| DENIED)?;
    let value = std::str::from_utf8(&bytes).map_err(|_| DENIED)?;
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
    match proof.storage {
        Storage::Temporary => return Ok(None),
        Storage::Saved => return Ok(t.password.clone()),
        Storage::Remember => {}
    }
    let Credential::Password(ref password) = proof.credential else {
        return Err(BAD);
    };
    app.store
        .check_vault_write(db, &app.cfg.dir)
        .await
        .map_err(|_| CANNOT_SAVE)?;
    let revision = id();
    let (nonce, ciphertext) = app
        .store
        .keys
        .seal(&password_aad(t, &revision), password.as_bytes())
        .map_err(|_| INTERNAL)?;
    sqlx::query("INSERT INTO target_passwords(target_id,binding_id,workspace_id,user_id,revision,nonce,ciphertext,updated_at)
        VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(target_id) DO UPDATE SET revision=excluded.revision,nonce=excluded.nonce,
        ciphertext=excluded.ciphertext,updated_at=excluded.updated_at,key_version=1")
        .bind(&t.id).bind(&t.binding.id).bind(&t.workspace).bind(&t.owner).bind(&revision)
        .bind(nonce.to_vec()).bind(ciphertext).bind(now()).execute(db).await?;
    Ok(Some(revision))
}

pub fn state(t: &Target) -> Value {
    let password = t
        .password
        .as_ref()
        .map(|r| json!({"revision":r,"updatedAt":t.updated}));
    json!({"active":null,"candidate":null,"savedPassword":password,"canRememberPassword":true})
}
