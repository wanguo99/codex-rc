//! Deployment-owner audit policy and one read-only CLI page. No Web export route.
use crate::{config, crypto, store::Store};
use anyhow::{Context, Result, bail, ensure};
use ring::hmac;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
use std::{env, ops::RangeInclusive, path::PathBuf};

pub struct Policy {
    days: i64,
    capacity: i64,
}

impl Policy {
    pub fn from_env(days: Option<i64>, capacity: Option<i64>) -> Result<Self> {
        fn number(name: &str, default: i64, range: RangeInclusive<i64>) -> Result<i64> {
            ensure!(range.contains(&default), "Invalid setting {name}");
            let Some(value) = env::var_os(name) else {
                return Ok(default);
            };
            value
                .to_str()
                .and_then(|v| v.trim().parse().ok())
                .filter(|n| range.contains(n))
                .with_context(|| format!("{name} must be an integer in {range:?}"))
        }
        Ok(Self {
            days: number("CODEX_RC_AUDIT_DAYS", days.unwrap_or(30), 1..=3650)?,
            capacity: number(
                "CODEX_RC_AUDIT_CAPACITY",
                capacity.unwrap_or(10_000),
                100..=1_000_000,
            )?,
        })
    }

    pub async fn configure(&self, db: &mut SqliteConnection) -> Result<()> {
        let updated = sqlx::query("UPDATE audit_stream SET days=?,capacity=? WHERE id=1")
            .bind(self.days)
            .bind(self.capacity)
            .execute(&mut *db)
            .await?;
        ensure!(updated.rows_affected() == 1, "Missing audit policy");
        // Apply changed bounds immediately. audit_append and audit_purge maintain them thereafter.
        sqlx::query(
            "DELETE FROM audit WHERE created_at < unixepoch() - ? * 86400
                     OR seq <= (SELECT high - capacity FROM audit_stream WHERE id=1)",
        )
        .bind(self.days)
        .execute(db)
        .await?;
        Ok(())
    }
}

#[derive(clap::Args)]
pub struct Export {
    #[arg(long)]
    database: PathBuf,
    #[arg(long, default_value_t = 0, value_parser = clap::value_parser!(i64).range(0..))]
    after: i64,
    #[arg(long, default_value_t = 100, value_parser = clap::value_parser!(i64).range(1..=1000))]
    limit: i64,
    #[arg(long)]
    stream: Option<String>,
    #[arg(long)]
    last_event: Option<String>,
}

// Keep these allowlists aligned with codex_rc.audit. Arbitrary legacy values are private.
const OPERATIONS: &str =
    "resume message interrupt interaction create rename archive unarchive delete
    settings permissions queue_add queue_update queue_delete queue_reorder queue_start";
const ACTIONS: &str = "login logout ssh.login user.create user.enabled user.disabled password.change
    password.forget device.revoke account.register account.recovery.configure account.recovery.reset
    account.password.temporary account.invite.issue account.invite.revoke account.invite.consume
    account.recovery.issue account.recovery.revoke account.recovery.consume identity.confirm pairing.create
    target.claim target.connect target.disconnect target.rename target.remove target.local_add
    target.local_legacy_review environment.request environment.cancel environment.enroll credential.prepare
    credential.cancel credential.rotate web_sessions.rotate vault.rotate.begin vault.rotate.extend
    vault.rotate.finish operation.review socket_policy.activate binding.revoke answer operation
    queue.add queue.update queue.delete queue.reorder queue.start";
const OUTCOMES: &str = "success rejected confirmed unknown awaiting_confirmation submitting ownership_changed accepted";

fn public_id(value: &str) -> Result<&str> {
    ensure!(
        value.len() == 32 && value.bytes().all(|b| b.is_ascii_hexdigit()),
        "Invalid audit identifier"
    );
    Ok(value)
}

fn event(row: &SqliteRow, key: &hmac::Key) -> Result<Value> {
    let pseudonym = |kind: &str| -> Result<Option<String>> {
        let value: Option<&str> = row.try_get(kind)?;
        Ok(value.filter(|s| !s.is_empty()).map(|value| {
            let tag = hmac::sign(key, format!("{kind}:{value}").as_bytes());
            crypto::hex(&tag.as_ref()[..16])
        }))
    };
    let action: &str = row.try_get("action")?;
    let outcome: &str = row.try_get("outcome")?;
    let operation = action.strip_prefix("thread.").unwrap_or(action);
    let known = ACTIONS.split_ascii_whitespace().any(|a| a == action)
        || OPERATIONS.split_ascii_whitespace().any(|a| a == operation);
    Ok(json!({
        "sequence": row.try_get::<i64,_>("seq")?,
        "eventId": public_id(row.try_get("event_key")?)?,
        "at": row.try_get::<Option<f64>,_>("at")?,
        "action": if known {action} else {"other"},
        "outcome": if OUTCOMES.split_ascii_whitespace().any(|v|v==outcome) {outcome} else {"other"},
        "actor": pseudonym("actor")?,
        "device": pseudonym("device")?,
        "object": pseudonym("object")?,
        "operation": pseudonym("operation")?,
    }))
}

impl Export {
    pub async fn run(self) -> Result<()> {
        let path = config::resolve(&env::current_dir()?, self.database.clone())?;
        let (mut tx, schema) = Store::audit_db(&path).await?;
        let page = self.page(&mut tx, schema).await?;
        tx.rollback().await?;
        println!("{page}");
        Ok(())
    }

    async fn page(&self, db: &mut SqliteConnection, schema: i64) -> Result<Value> {
        // Migration 22 introduced batch reservations. A newer state with a missing
        // ledger must not silently understate usage. Do not accept views as tables.
        let (required, batches): (i64, i64) = sqlx::query_as(
            "SELECT count(*) FILTER (WHERE name IN ('audit_stream','audit','central_operations','native_interaction_claims')),
                    count(*) FILTER (WHERE name='central_batch_members')
             FROM sqlite_master WHERE type='table'",
        ).fetch_one(&mut *db).await?;
        ensure!(
            required == 4 && (batches == 1) == (schema >= 22),
            "Invalid audit schema"
        );
        let info = sqlx::query(
            "SELECT stream,high,purged,days,capacity,redaction_key FROM audit_stream WHERE id=1",
        )
        .fetch_one(&mut *db)
        .await?;
        let stream = public_id(info.try_get("stream")?)?;
        let high: i64 = info.try_get("high")?;
        let purged: i64 = info.try_get("purged")?;
        let capacity: i64 = info.try_get("capacity")?;
        let secret: &[u8] = info.try_get("redaction_key")?;
        ensure!(
            secret.len() == 32 && (100..=1_000_000).contains(&capacity),
            "Invalid audit metadata"
        );
        let key = hmac::Key::new(hmac::HMAC_SHA256, secret);
        ensure!(
            self.after <= high && self.stream.as_deref().is_none_or(|s| s == stream),
            "Audit checkpoint belongs to another store or a newer recovery point"
        );
        let mut gap = self.after < purged;
        if let Some(last) = self.last_event.as_deref().filter(|s| !s.is_empty()) {
            let anchor: Option<String> =
                sqlx::query_scalar("SELECT event_key FROM audit WHERE seq=?")
                    .bind(self.after)
                    .fetch_optional(&mut *db)
                    .await?;
            match anchor {
                Some(found) => ensure!(found == last, "Audit checkpoint changed after recovery"),
                None if self.after <= purged => gap = true,
                None => bail!("Audit checkpoint unavailable"),
            }
        }

        let events = sqlx::query("SELECT seq,event_key,
            CASE WHEN typeof(action)='text' THEN action ELSE 'other' END AS action,
            CASE WHEN typeof(outcome)='text' THEN outcome ELSE 'other' END AS outcome,
            CASE WHEN typeof(created_at) IN ('integer','real') THEN CAST(created_at AS REAL) END AS at,
            user_id AS actor,device_id AS device,object_id AS object,operation_id AS operation
            FROM audit WHERE seq>? ORDER BY seq LIMIT ?")
            .bind(self.after).bind(self.limit + 1).fetch_all(&mut *db).await?;
        let items = events
            .iter()
            .take(self.limit as usize)
            .map(|row| event(row, &key))
            .collect::<Result<Vec<_>>>()?;
        let next = items.last().map(|item| &item["sequence"]);
        // Reserved members without a matching operation also occupy a slot for that target.
        let peak_sql = if batches == 1 {
            "WITH usage AS (
                SELECT target_id, count(*) AS n FROM central_operations GROUP BY target_id
                UNION ALL SELECT target_id, count(*) FROM central_batch_members
                WHERE decision!='admitted' GROUP BY target_id
             ) SELECT coalesce(max(used),0) FROM (SELECT sum(n) AS used FROM usage GROUP BY target_id)"
        } else {
            "SELECT coalesce(max(n),0) FROM (SELECT count(*) AS n FROM central_operations GROUP BY target_id)"
        };
        let peak: i64 = sqlx::query_scalar(peak_sql).fetch_one(&mut *db).await?;
        let (count, unresolved, shared): (i64, i64, i64) = sqlx::query_as(
            "SELECT (SELECT count(*) FROM audit),
                    (SELECT count(*) FROM central_operations WHERE state='unknown' AND reviewed_at IS NULL),
                    (SELECT count(*) FROM native_interaction_claims)"
        ).fetch_one(db).await?;
        Ok(json!({
            "stream": stream, "items": items, "nextAfter": next.cloned().unwrap_or_else(|| json!(self.after)),
            "hasMore": events.len() > self.limit as usize, "retentionGap": gap, "purgedThrough": purged,
            "diagnostics": {
                "auditEvents": count, "retentionDays": info.try_get::<i64,_>("days")?,
                "capacity": capacity, "auditNearCapacity": count * 10 >= capacity * 9,
                "unknownOperations": unresolved, "operationNearCapacity": peak >= 9000,
                "sharedClaims": shared, "sharedNearCapacity": shared >= 18000,
            },
        }))
    }
}
