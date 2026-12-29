//! A generated key is private to one authorized binding. Only its public view
//! crosses the API. Storing a key never grants permission to use it for SSH.
use super::*;
use axum::{
    Json,
    body::Bytes,
    extract::{Path, State},
    http::{HeaderMap, header},
};
use russh::keys::{
    Algorithm, HashAlg, PrivateKey, PublicKey,
    ssh_key::{LineEnding, private::Ed25519Keypair},
};
use serde_json::Value;

const VAULT: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "专用密钥库不可用，请检查 Codex RC 的 vault-key。",
);
const EXISTS: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "此环境已有凭证，请刷新。");
pub(super) const CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "专用密钥不可用或已变化，请刷新。",
);

fn view(kind: &str, revision: i64, public: &str) -> Api<Value> {
    let key = PublicKey::from_openssh(public).map_err(|_| VAULT)?;
    if key.algorithm() != Algorithm::Ed25519
        || !key.comment().is_empty()
        || key.to_openssh().map_err(|_| VAULT)? != public
    {
        return Err(VAULT);
    }
    Ok(json!({"kind":kind, "revision":revision, "publicKey":public,
        "fingerprint":key.fingerprint(HashAlg::Sha256).to_string(), "hasPrivateKey":kind=="dedicated"}))
}

pub(crate) async fn credentials(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
) -> Api {
    let mut tx = app.store.db.begin().await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    let can_remember = available_in(&app, &mut tx).await;
    let password = t
        .password
        .as_ref()
        .map(|r| json!({"revision":r,"updatedAt":t.updated}));
    // Project only public fields, even if the master key is offline.
    let row = sqlx::query(
        "SELECT a.kind,a.revision,a.public_key,c.id AS candidate_id,
           c.revision AS candidate_revision,c.public_key AS candidate_public
         FROM target_credentials a LEFT JOIN candidate_credentials c ON c.target_id=a.target_id
         WHERE a.target_id=? AND a.binding_id=? AND a.workspace_id=? AND a.user_id=?",
    )
    .bind(&target)
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .fetch_optional(&mut *tx)
    .await?;
    tx.commit().await?;
    let mut active = Value::Null;
    let mut candidate = Value::Null;
    if let Some(row) = row {
        active = view(
            row.try_get("kind")?,
            row.try_get("revision")?,
            row.try_get("public_key")?,
        )?;
        if let Some(id) = row.try_get::<Option<&str>, _>("candidate_id")? {
            candidate = view(
                "dedicated",
                row.try_get("candidate_revision")?,
                row.try_get("candidate_public")?,
            )?;
            candidate["id"] = json!(id);
        }
    }
    Ok(Json(
        json!({"active":active,"candidate":candidate,"savedPassword":password,
        "canRememberPassword":can_remember}),
    ))
}

// The reference accepts an omitted body, {}, or an explicit dedicated method.
// Public-only registration is a separate operation, never a fallback to generation.
fn request(headers: &HeaderMap, bytes: &[u8]) -> Api<Option<String>> {
    if bytes.is_empty() {
        return Ok(None);
    }
    if let Some(content) = headers.get(header::CONTENT_TYPE) {
        let mime = content
            .to_str()
            .map_err(|_| BAD)?
            .split(';')
            .next()
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase();
        if mime != "application/json"
            && !(mime.starts_with("application/") && mime.ends_with("+json"))
        {
            return Err(crate::web::INVALID_BODY);
        }
    }
    let value: Value = serde_json::from_slice(bytes).map_err(|_| crate::web::INVALID_BODY)?;
    match value {
        Value::Null => Ok(None),
        Value::Object(obj)
            if obj.is_empty()
                || (obj.len() == 1 && obj.get("method") == Some(&json!("dedicated"))) =>
        {
            Ok(None)
        }
        Value::Object(mut obj)
            if obj.len() == 2 && obj.get("method") == Some(&json!("public_only")) =>
        {
            match obj.remove("publicKey") {
                Some(Value::String(public)) if (1..=2048).contains(&public.chars().count()) => {
                    Ok(Some(public))
                }
                _ => Err(crate::web::INVALID_BODY),
            }
        }
        _ => Err(crate::web::INVALID_BODY),
    }
}

pub(crate) async fn generate(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    headers: HeaderMap,
    body: Bytes,
) -> Api<(StatusCode, Json<Value>)> {
    let registration = request(&headers, &body)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    t.binding.check(&app.cfg, &user.id)?;
    let info = create(&app, &mut tx, &t, &user, registration.as_deref()).await?;
    tx.commit().await?;
    Ok((StatusCode::CREATED, Json(info)))
}

fn new_key() -> PrivateKey {
    let seed = Zeroizing::new(crate::crypto::random());
    Ed25519Keypair::from_seed(&seed).into()
}

// Only the canonical public blob is stored. Comments are never accepted as
// part of the key or included in the returned fingerprint.
fn canonical(text: &str) -> Api<String> {
    const INVALID: Fault = Fault(
        StatusCode::UNPROCESSABLE_ENTITY,
        "HTTP_422",
        "请提供单个 Ed25519 公钥。",
    );
    let trimmed = text.trim();
    if trimmed.contains(['\n', '\r']) || text.contains("PRIVATE KEY") {
        return Err(INVALID);
    }
    let mut fields = trimmed.split_whitespace();
    if fields.next() != Some("ssh-ed25519") {
        return Err(INVALID);
    }
    let raw = format!("ssh-ed25519 {}", fields.next().ok_or(INVALID)?);
    let key = PublicKey::from_openssh(&raw).map_err(|_| INVALID)?;
    if key.algorithm() != Algorithm::Ed25519 {
        return Err(INVALID);
    }
    key.to_openssh().map_err(|_| INVALID)
}

fn sealed_pair(app: &App, t: &Target, revision: i64) -> Api<(String, Vec<u8>, Vec<u8>)> {
    let key = new_key();
    let public = key.public_key().to_openssh().map_err(|_| VAULT)?;
    let private = key.to_openssh(LineEnding::LF).map_err(|_| VAULT)?;
    let (nonce, ciphertext) = app
        .store
        .keys
        .seal(
            &versioned_aad(
                app.store.vault_version,
                aad(t, revision, &public).as_bytes(),
            ),
            private.as_bytes(),
        )
        .map_err(|_| VAULT)?;
    Ok((public, nonce.to_vec(), ciphertext))
}

async fn create(
    app: &App,
    db: &mut SqliteConnection,
    t: &Target,
    user: &User,
    registration: Option<&str>,
) -> Api<Value> {
    app.store
        .check_active_vault(db, &app.cfg.dir)
        .await
        .map_err(|_| VAULT)?;
    let registered = registration.map(canonical).transpose()?;
    let exists: bool =
        sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM target_credentials WHERE target_id=?)")
            .bind(&t.id)
            .fetch_one(&mut *db)
            .await?;
    if exists {
        return Err(EXISTS);
    }
    let (kind, public, nonce, ciphertext, action) = if let Some(public) = registered {
        ("public_only", public, None, None, "credential.register")
    } else {
        let (public, nonce, ciphertext) = sealed_pair(app, t, 1)?;
        (
            "dedicated",
            public,
            Some(nonce),
            Some(ciphertext),
            "credential.generate",
        )
    };
    sqlx::query(
        "INSERT INTO target_credentials(target_id,binding_id,workspace_id,user_id,revision,
            kind,public_key,nonce,ciphertext,updated_at,key_version)
         VALUES(?,?,?,?,1,?,?,?,?,?,?)",
    )
    .bind(&t.id)
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(kind)
    .bind(&public)
    .bind(nonce)
    .bind(ciphertext)
    .bind(now())
    .bind(app.store.vault_version)
    .execute(&mut *db)
    .await?;
    if kind == "dedicated" {
        // Authenticate the persisted key before either the audit or public result is committed.
        load(app, db, t, 1, None).await.map_err(|_| VAULT)?;
    }
    audit(db, user, &t.id, action).await?;
    view(kind, 1, &public)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub(crate) struct Rotation {
    expected_revision: std::num::NonZeroU64,
}

pub(crate) async fn prepare_rotation(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Rotation>,
) -> Api {
    const STALE_KEY: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "凭证已变化，请刷新。");
    const UNAVAILABLE: Fault = Fault(
        StatusCode::SERVICE_UNAVAILABLE,
        "HTTP_503",
        "专用密钥库不可用。",
    );

    // Serialize the version check, candidate creation or reuse, and the audit
    // without touching the current credential or its restoration policy.
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    t.binding.check(&app.cfg, &user.id)?;
    let current = i64::try_from(form.expected_revision.get()).map_err(|_| STALE_KEY)?;
    let next = current.checked_add(1).ok_or(STALE_KEY)?;
    let pending: Option<String> = sqlx::query_scalar(concat!(
        "SELECT c.id FROM target_credentials a LEFT JOIN candidate_credentials c ON c.target_id=a.target_id
         WHERE a.target_id=? AND a.binding_id=? AND a.workspace_id=? AND a.user_id=?
           AND a.revision=?",
        rotation_source!("?6")
    ))
    .bind(&target)
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(current)
    .bind(app.store.vault_version)
    .fetch_optional(&mut *tx)
    .await?
    .ok_or(STALE_KEY)?;
    app.store
        .check_active_vault(&mut tx, &app.cfg.dir)
        .await
        .map_err(|_| UNAVAILABLE)?;
    let candidate = if let Some(existing) = pending {
        existing
    } else {
        let candidate = id();
        let (public, nonce, ciphertext) = sealed_pair(&app, &t, next).map_err(|_| UNAVAILABLE)?;
        sqlx::query(
            "INSERT INTO candidate_credentials(target_id,id,revision,public_key,nonce,ciphertext,key_version)
             VALUES(?,?,?,?,?,?,?)",
        )
        .bind(&target)
        .bind(&candidate)
        .bind(next)
        .bind(public)
        .bind(nonce)
        .bind(ciphertext)
        .bind(app.store.vault_version)
        .execute(&mut *tx)
        .await?;
        candidate
    };
    // Never advertise a replacement unless the stored key still belongs to
    // this binding and is exactly one revision ahead of the active record.
    let public = load(&app, &mut tx, &t, next, Some(&candidate))
        .await
        .map_err(|err| if err == CHANGED { STALE_KEY } else { err })?
        .public_key()
        .to_openssh()
        .map_err(|_| UNAVAILABLE)?;
    let mut info = view("dedicated", next, &public)?;
    info["id"] = json!(candidate);
    audit(&mut tx, &user, &target, "credential.prepare").await?;
    tx.commit().await?;
    Ok(Json(info))
}

pub(super) async fn resolve(
    app: &App,
    user: &User,
    t: &Target,
    revision: i64,
    candidate: Option<String>,
) -> Api<(Credential, Storage)> {
    t.binding.check(&app.cfg, &user.id)?;
    let mut tx = app.store.db.begin().await?;
    if targets::lookup(&mut tx, user, &t.id).await? != *t {
        return Err(STALE);
    }
    let key = load(app, &mut tx, t, revision, candidate.as_deref()).await?;
    tx.commit().await?;
    Ok((
        Credential::Key(std::sync::Arc::new(key)),
        Storage::Dedicated {
            revision,
            candidate,
        },
    ))
}

// Internal only. Caller obtains the authorized target in this same transaction.
// A candidate must name its exact id and the active revision it would replace.
pub(super) async fn load(
    app: &App,
    db: &mut SqliteConnection,
    t: &Target,
    revision: i64,
    candidate: Option<&str>,
) -> Api<PrivateKey> {
    app.store
        .check_active_vault(db, &app.cfg.dir)
        .await
        .map_err(|_| CHANGED)?;
    let query = if candidate.is_some() {
        concat!(
            "SELECT c.public_key,c.nonce,c.ciphertext FROM target_credentials a
         JOIN candidate_credentials c ON c.target_id=a.target_id AND c.revision=a.revision+1
         WHERE a.target_id=? AND a.binding_id=? AND a.workspace_id=? AND a.user_id=?
         AND c.revision=? AND c.id=? AND c.key_version=?",
            rotation_source!("c.key_version")
        )
    } else {
        "SELECT public_key,nonce,ciphertext FROM target_credentials
         WHERE target_id=? AND binding_id=? AND workspace_id=? AND user_id=?
         AND revision=? AND kind='dedicated' AND key_version=?"
    };
    let mut read = sqlx::query(query)
        .bind(&t.id)
        .bind(&t.binding.id)
        .bind(&t.workspace)
        .bind(&t.owner)
        .bind(revision);
    if let Some(candidate) = candidate {
        read = read.bind(candidate);
    }
    let row = read
        .bind(app.store.vault_version)
        .fetch_optional(db)
        .await?
        .ok_or(CHANGED)?;
    let public: &str = row.try_get("public_key").map_err(|_| CHANGED)?;
    let bytes = app
        .store
        .keys
        .open(
            &versioned_aad(app.store.vault_version, aad(t, revision, public).as_bytes()),
            row.try_get("nonce").map_err(|_| CHANGED)?,
            row.try_get("ciphertext").map_err(|_| CHANGED)?,
        )
        .map_err(|_| CHANGED)?;
    // The OpenSSH Ed25519 decoder derives the public part from the seed and
    // rejects mismatched keypairs. Also bind that result to the public column.
    let key = key_inputs::parse(std::str::from_utf8(&bytes).map_err(|_| CHANGED)?, None)
        .ok_or(CHANGED)?;
    if key.public_key().to_openssh().map_err(|_| CHANGED)? != public {
        return Err(CHANGED);
    }
    Ok(key)
}

// The caller has authenticated this exact candidate in the same write
// transaction. Promote only the expected pair, never the most recent by id.
pub(super) async fn promote(
    db: &mut SqliteConnection,
    t: &Target,
    candidate: &str,
    revision: i64,
    version: i64,
) -> Api<()> {
    let updated = sqlx::query(concat!(
        "UPDATE target_credentials AS a SET kind='dedicated',revision=c.revision,
            public_key=c.public_key,nonce=c.nonce,ciphertext=c.ciphertext,
            updated_at=?,key_version=c.key_version
         FROM candidate_credentials AS c
         WHERE a.target_id=? AND a.binding_id=? AND a.workspace_id=? AND a.user_id=?
           AND c.target_id=a.target_id AND c.id=? AND c.revision=? AND c.revision=a.revision+1
           AND c.key_version=?",
        rotation_source!("c.key_version")
    ))
    .bind(now())
    .bind(&t.id)
    .bind(&t.binding.id)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(candidate)
    .bind(revision)
    .bind(version)
    .execute(&mut *db)
    .await?;
    if updated.rows_affected() != 1 {
        return Err(STALE);
    }
    remove_candidate(db, &t.id, candidate).await
}

pub(crate) async fn remove_candidate(
    db: &mut SqliteConnection,
    target: &str,
    candidate: &str,
) -> Api<()> {
    let removed = sqlx::query("DELETE FROM candidate_credentials WHERE target_id=? AND id=?")
        .bind(target)
        .bind(candidate)
        .execute(db)
        .await?;
    if removed.rows_affected() != 1 {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "候选密钥已变化，请刷新。",
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests;
