//! Verify binding digests and authenticated plan records against the original
//! session key. The importer never needs to open the SSH vault.
use super::{Catalog, INVALID};
use crate::crypto::plan_wire;
use anyhow::{Result, anyhow, ensure};
use futures_util::TryStreamExt;
use ring::{aead, hmac};
use serde::Deserialize;
use serde_json::json;
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
use zeroize::{Zeroize, Zeroizing};

const MAX_CIPHERTEXT: i64 = 12 * 200_000 + 64 * 500 + 2048;

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Plan {
    turn_id: String,
    steps: Vec<Step>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Step {
    step: String,
    status: String,
}

impl Drop for Step {
    fn drop(&mut self) {
        self.step.zeroize();
    }
}

fn verify_plan(row: &SqliteRow, cipher: &aead::LessSafeKey) -> Result<()> {
    let at: i64 = row.try_get("confirmed_at")?;
    ensure!(at > 0, INVALID);
    let aad = plan_wire(&json!([
        "thread-plan-v1",
        row.try_get::<&str, _>("target")?,
        row.try_get::<&str, _>("binding")?,
        row.try_get::<&str, _>("thread")?,
        row.try_get::<&str, _>("scope")?,
        at
    ]));
    let nonce = aead::Nonce::try_assume_unique_for_key(row.try_get("nonce")?)
        .map_err(|_| anyhow!(INVALID))?;
    let mut bytes = Zeroizing::new(row.try_get::<Vec<u8>, _>("ciphertext")?);
    let plaintext = cipher
        .open_in_place(nonce, aead::Aad::from(aad.as_bytes()), &mut bytes)
        .map_err(|_| anyhow!(INVALID))?;
    let plan: Plan = serde_json::from_slice(plaintext).map_err(|_| anyhow!(INVALID))?;
    ensure!(
        crate::sessions::thread_id(&json!(plan.turn_id)).is_ok()
            && (1..=500).contains(&plan.steps.len()),
        INVALID
    );
    let mut total = 0;
    for step in &plan.steps {
        let n = step.step.chars().count();
        total += n;
        ensure!(
            n <= 4096
                && total <= 200_000
                && !step.step.contains('\0')
                && step
                    .step
                    .chars()
                    .any(|c| !c.is_whitespace() && !('\u{1c}'..='\u{1f}').contains(&c))
                && matches!(step.status.as_str(), "pending" | "inProgress" | "completed"),
            INVALID
        );
    }
    Ok(())
}

fn binding(row: &SqliteRow, catalog: &mut Catalog) -> Result<()> {
    let target = catalog.thread(
        row.try_get("target")?,
        row.try_get("scope")?,
        row.try_get("thread")?,
    )?;
    ensure!(
        target.binding.as_deref() == Some(row.try_get("binding")?),
        INVALID
    );
    Ok(())
}

pub(super) async fn check(
    db: &mut SqliteConnection,
    catalog: &mut Catalog,
    key: &hmac::Key,
) -> Result<()> {
    // The runtime CHECKs cover slot, instance, state, timestamp and marker
    // length. SQLite affinity alone cannot guarantee their storage classes.
    let invalid: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM thread_plans WHERE typeof(nonce)!='blob'
            OR typeof(ciphertext)!='blob' OR length(ciphertext) NOT BETWEEN 16 AND ?)
         OR EXISTS(SELECT 1 FROM thread_dismissals WHERE typeof(marker)!='blob')
         OR EXISTS(SELECT 1 FROM thread_terminals WHERE typeof(slot)!='integer'
             OR typeof(confirmed_at)!='integer' OR typeof(instance)!='text'
             OR length(CAST(instance AS blob))!=32)",
    )
    .bind(MAX_CIPHERTEXT)
    .fetch_one(&mut *db)
    .await?;
    ensure!(!invalid, INVALID);
    // Dismissal markers are opaque and format-specific. Never synthesize a
    // new marker or make an old dismissal apply to a different question.
    let mut rows = sqlx::query(
        "SELECT target,binding,thread,scope FROM thread_terminals UNION ALL
         SELECT target,binding,thread,scope FROM thread_dismissals",
    )
    .fetch(&mut *db);
    while let Some(row) = rows.try_next().await? {
        binding(&row, catalog)?;
    }
    drop(rows);
    let seed = hmac::sign(key, b"codex-rc/personal/plan/v1");
    let cipher = aead::LessSafeKey::new(
        aead::UnboundKey::new(&aead::AES_256_GCM, seed.as_ref()).map_err(|_| anyhow!(INVALID))?,
    );
    let mut plans = sqlx::query(
        "SELECT target,binding,thread,scope,confirmed_at,nonce,ciphertext FROM thread_plans",
    )
    .fetch(db);
    while let Some(row) = plans.try_next().await? {
        binding(&row, catalog)?;
        verify_plan(&row, &cipher)?;
    }
    Ok(())
}
