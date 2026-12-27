//! Only the owner can request a remembered credential. Private key uploads are one-shot.
use crate::{
    auth::User,
    ssh::Credential,
    store::{id, now},
    targets::{self, Target},
    web::{Api, App, BAD, DENIED, INTERNAL, STALE},
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use zeroize::Zeroizing;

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
        password: String,
        #[serde(default)]
        remember: bool,
    },
    PrivateKey {
        operation_id: uuid::Uuid,
        private_key: String,
        passphrase: Option<String>,
    },
    SavedPassword {
        operation_id: uuid::Uuid,
        revision: String,
    },
    // Recognize the two stock connect requests without ever looking up a key.
    Dedicated {
        #[serde(rename = "operationId")]
        _operation_id: uuid::Uuid,
        #[serde(rename = "revision")]
        _revision: u64,
    },
    Candidate {
        #[serde(rename = "operationId")]
        _operation_id: uuid::Uuid,
        #[serde(rename = "candidateId")]
        _candidate_id: uuid::Uuid,
        #[serde(rename = "revision")]
        _revision: u64,
    },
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
    pub async fn resolve(self, app: &App, user: &User, t: &Target) -> Api<Proof> {
        let (op, credential, save) = match self {
            Input::Dedicated { .. } | Input::Candidate { .. } => {
                return Err(crate::stubs::UNAVAILABLE);
            }
            Input::Password {
                operation_id,
                password,
                remember,
            } => {
                let pw = Zeroizing::new(password);
                if pw.is_empty() || pw.len() > 4096 || pw.contains('\0') {
                    return Err(BAD);
                }
                (
                    operation_id,
                    Credential::Password(pw),
                    if remember {
                        Storage::Remember
                    } else {
                        Storage::Temporary
                    },
                )
            }
            Input::PrivateKey {
                operation_id,
                private_key,
                passphrase,
            } => {
                let key = Zeroizing::new(private_key);
                let phrase = passphrase.map(Zeroizing::new);
                if key.is_empty()
                    || key.len() > 65536
                    || phrase.as_ref().is_some_and(|s| s.len() > 4096)
                {
                    return Err(BAD);
                }
                (
                    operation_id,
                    Credential::Key(key, phrase),
                    Storage::Temporary,
                )
            }
            Input::SavedPassword {
                operation_id,
                revision,
            } => {
                if t.password.as_deref() != Some(&revision) {
                    return Err(STALE);
                }
                (operation_id, load(app, user, t).await?, Storage::Saved)
            }
        };
        Ok(Proof {
            op: op.to_string(),
            credential,
            storage: save,
        })
    }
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
