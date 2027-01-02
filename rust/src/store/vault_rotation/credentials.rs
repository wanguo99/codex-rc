//! Python CredentialVault wire format. Never decrypt a row without its binding.
use super::{Secrets, crypto, now, versioned_aad};
use anyhow::{Context, Result, ensure};
use futures_util::TryStreamExt;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};

struct Ledger {
    password: bool,
    read: &'static str,
    write: &'static str,
}

// Revocation can leave encrypted private keys attached to the original
// immutable binding. Rotate those too without changing its authorization.
// The outer join makes a missing binding detectable during the final pass.
macro_rules! ledger {
    ($name:literal, $public:literal, $password:literal) => {
        Ledger {
            password: $password,
            read: concat!(
                "SELECT c.target_id,c.revision,c.nonce,c.ciphertext,", $public, " AS public_key,
                    b.id,b.workspace_id,b.user_id,b.address,b.port,b.linux_user,b.socket_path,b.host_key
                 FROM ", $name, " c
                 LEFT JOIN approved_bindings b ON b.target_id=c.target_id
                 WHERE c.ciphertext IS NOT NULL AND c.key_version=?
                 ORDER BY c.target_id LIMIT ?"
            ),
            write: concat!(
                "UPDATE ", $name, " SET key_version=?,nonce=?,ciphertext=?
                 WHERE target_id=? AND key_version=? AND nonce=? AND ciphertext=?"
            ),
        }
    };
}

const LEDGERS: [Ledger; 3] = [
    ledger!("target_credentials", "c.public_key", false),
    ledger!("candidate_credentials", "c.public_key", false),
    ledger!("target_passwords", "''", true),
];

// Public-only registrations have no vault-encrypted payload. Python keeps
// their key_version unchanged when it rotates the master key.
pub(super) async fn versions(
    db: &mut SqliteConnection,
    active: i64,
    pending: Option<i64>,
) -> Result<()> {
    let valid: bool = sqlx::query_scalar(
        "SELECT NOT EXISTS(
           SELECT 1 FROM target_credentials WHERE ciphertext IS NOT NULL
             AND (typeof(key_version)!='integer' OR key_version NOT IN (?1,?2))
           UNION ALL SELECT 1 FROM candidate_credentials c
             LEFT JOIN target_credentials a ON a.target_id=c.target_id
             WHERE typeof(c.key_version)!='integer' OR c.key_version NOT IN (?1,?2)
                OR a.target_id IS NULL OR c.revision!=a.revision+1
           UNION ALL SELECT 1 FROM target_passwords
             WHERE typeof(key_version)!='integer' OR key_version NOT IN (?1,?2)
        )",
    )
    .bind(active)
    .bind(pending.unwrap_or(active))
    .fetch_one(db)
    .await?;
    ensure!(valid, "Unexpected SSH credential version");
    Ok(())
}

fn context(row: &SqliteRow, password: bool) -> Result<Vec<u8>> {
    let text = |name: &str| row.try_get::<&str, _>(name);
    let binding = row
        .try_get::<Option<&str>, _>("id")?
        .context("Original credential binding unavailable")?;
    let revision = if password {
        Value::from(text("revision")?)
    } else {
        Value::from(row.try_get::<i64, _>("revision")?)
    };
    let fields = json!([
        "codex-rc:credential:v1",
        binding,
        text("workspace_id")?,
        text("user_id")?,
        text("address")?,
        row.try_get::<i64, _>("port")?,
        text("linux_user")?,
        text("socket_path")?,
        text("host_key")?,
        text("target_id")?,
        revision,
        text("public_key")?
    ]);
    let wire = crypto::ascii_json(&fields.to_string());
    Ok(if password {
        format!("codex-rc:ssh-password:v1:{wire}").into_bytes()
    } else {
        wire.into_bytes()
    })
}

pub(super) async fn migrate(
    db: &mut SqliteConnection,
    source: &Secrets,
    destination: &Secrets,
    version: i64,
    limit: i64,
    deadline: f64,
) -> Result<i64> {
    let mut moved = 0;
    for ledger in LEDGERS {
        if moved == limit {
            break;
        }
        let rows = sqlx::query(ledger.read)
            .bind(version)
            .bind(limit - moved)
            .fetch_all(&mut *db)
            .await?;
        for row in rows {
            let aad = context(&row, ledger.password)?;
            let old_nonce: &[u8] = row.try_get("nonce")?;
            let old_cipher: &[u8] = row.try_get("ciphertext")?;
            let (nonce, cipher) = {
                ensure!(now() < deadline, "Old-key migration window expired");
                let plain = source.open(&versioned_aad(version, &aad), old_nonce, old_cipher)?;
                destination.seal(&versioned_aad(version + 1, &aad), &plain)?
            };
            let updated = sqlx::query(ledger.write)
                .bind(version + 1)
                .bind(nonce.as_slice())
                .bind(cipher)
                .bind(row.try_get::<&str, _>("target_id")?)
                .bind(version)
                .bind(old_nonce)
                .bind(old_cipher)
                .execute(&mut *db)
                .await?;
            ensure!(
                updated.rows_affected() == 1,
                "SSH credential changed during rotation"
            );
            moved += 1;
        }
    }
    Ok(moved)
}

// After the last batch has committed, authenticate the entire destination
// in the cutover transaction, including rows migrated by an earlier process.
pub(super) async fn verify(db: &mut SqliteConnection, key: &Secrets, version: i64) -> Result<()> {
    versions(db, version, None).await?;
    for ledger in LEDGERS {
        let mut rows = sqlx::query(ledger.read)
            .bind(version)
            .bind(-1_i64)
            .fetch(&mut *db);
        while let Some(row) = rows.try_next().await? {
            let aad = context(&row, ledger.password)?;
            key.open(
                &versioned_aad(version, &aad),
                row.try_get("nonce")?,
                row.try_get("ciphertext")?,
            )?;
        }
    }
    Ok(())
}
