//! An authorized notice queues only the most recent complete checklist.
//! No native reader waits for SQLite. Tombstones make a delayed write harmless.
use super::Plan;
use crate::{
    connections::Live,
    crypto::{self, plan_wire},
    sessions::Book,
    web::{Api, App, Core, STALE},
};
use anyhow::{Result, anyhow, ensure};
use ring::aead;
use serde_json::{Value, json};
use std::{
    collections::VecDeque,
    sync::{Arc, Mutex, Weak},
    time::Duration,
};
use tokio::time::timeout;
use zeroize::Zeroizing;

// A v1 JSON writer can escape a non-BMP character as two six-byte surrogates.
// Allow for the step/status objects, the 128-character turn ID and the GCM tag.
const MAX_CIPHERTEXT_BYTES: usize = 12 * super::MAX_PLAN_LENGTH + 64 * super::MAX_STEPS + 2048;

type Record = Arc<Plan>;
type Pending = VecDeque<(Key, Record)>;

#[derive(PartialEq, Eq, Clone)]
struct Key {
    target: String,
    binding: String,
    thread: String,
    scope: String,
}
impl Key {
    fn aad(&self, at: i64) -> String {
        plan_wire(&json!([
            "thread-plan-v1",
            self.target,
            self.binding,
            self.thread,
            self.scope,
            at
        ]))
    }
}

#[derive(Default)]
struct Queue {
    running: bool,
    pending: Pending,
}
#[derive(Default)]
pub(crate) struct Writer(Mutex<Queue>);
impl Writer {
    fn push(app: Arc<Core>, live: &Live, key: Key, record: Record) {
        let mut state = app.plans.0.lock().unwrap_or_else(|e| e.into_inner());
        if !live.usable() || app.stop.is_cancelled() {
            return;
        }
        if let Some(v) = state.pending.iter_mut().find(|v| v.0 == key) {
            v.1 = record;
            return;
        }
        if state.pending.len() >= 128 {
            eprintln!("Plan history writer full");
            return;
        }
        state.pending.push_back((key, record));
        if !state.running {
            state.running = true;
            app.tasks.plans.spawn(Self::drain(app.clone()));
        }
    }
    async fn drain(app: Arc<Core>) {
        let cipher = app.store.keys.plan_key();
        loop {
            let (key, record) = {
                let mut state = app.plans.0.lock().unwrap_or_else(|e| e.into_inner());
                let Some(job) = state.pending.pop_front() else {
                    state.running = false;
                    return;
                };
                job
            };
            for ms in [0, 200, 500] {
                if ms > 0 {
                    tokio::time::sleep(Duration::from_millis(ms)).await;
                    if app
                        .plans
                        .0
                        .lock()
                        .unwrap_or_else(|e| e.into_inner())
                        .pending
                        .iter()
                        .any(|v| v.0 == key)
                    {
                        break;
                    }
                }
                if save(&app.store.personal, &cipher, &key, &record)
                    .await
                    .is_ok()
                {
                    break;
                }
                eprintln!("Plan history write unavailable");
            }
        }
    }
}

async fn save(
    pool: &sqlx::SqlitePool,
    cipher: &aead::LessSafeKey,
    k: &Key,
    plan: &Plan,
) -> Result<()> {
    let at = i64::try_from(plan.confirmed)?;
    ensure!(at > 0 && !plan.steps.is_empty(), "Unconfirmed plan");
    let nonce = crypto::random::<12>();
    let mut buf = serde_json::to_vec(plan)?;
    ensure!(
        buf.len() <= MAX_CIPHERTEXT_BYTES - cipher.algorithm().tag_len(),
        "Plan history too large"
    );
    cipher
        .seal_in_place_append_tag(
            aead::Nonce::assume_unique_for_key(nonce),
            aead::Aad::from(k.aad(at).as_bytes()),
            &mut buf,
        )
        .map_err(|_| anyhow!("Plan encryption failed"))?;
    let mut tx = timeout(
        Duration::from_millis(200),
        pool.begin_with("BEGIN IMMEDIATE"),
    )
    .await??;
    sqlx::query("INSERT OR REPLACE INTO thread_plans(target,binding,thread,scope,confirmed_at,nonce,ciphertext)
        SELECT ?1,?2,?3,?4,?5,?6,?7 WHERE NOT EXISTS(
            SELECT 1 FROM thread_deletions WHERE target=?1 AND thread=?3 AND scope=?4)")
        .bind(&k.target).bind(&k.binding).bind(&k.thread).bind(&k.scope)
        .bind(at).bind(nonce.to_vec()).bind(buf).execute(&mut *tx).await?;
    tx.commit().await?;
    Ok(())
}

#[derive(Default)]
pub(crate) struct Memory {
    live: Weak<Live>,
    app: Weak<Core>,
    rows: VecDeque<(String, String, Record)>,
    deleted: VecDeque<String>,
}

impl Memory {
    pub(crate) fn delete(&mut self, id: &str) {
        self.rows.retain(|(_, s, _)| s != id);
        if !self.deleted.iter().any(|s| s == id) {
            if self.deleted.len() >= 1024 {
                self.deleted.pop_front();
            }
            self.deleted.push_back(id.into());
        }
    }

    fn remember(&mut self, binding: &str, id: &str, record: Option<Record>) -> Option<Record> {
        // Checklist has already validated the entire native report. A missing
        // snapshot must leave both the cache and any queued replacement alone.
        let plan = record
            .filter(|p| !p.steps.is_empty() && (1..=i64::MAX as u64).contains(&p.confirmed))?;
        if self.deleted.iter().any(|s| s == id) {
            return None;
        }
        self.rows.retain(|(b, s, _)| b != binding || s != id);
        self.rows
            .push_back((binding.into(), id.into(), plan.clone()));
        if self.rows.len() > 32 {
            self.rows.pop_front();
        }
        Some(plan)
    }

    // Only a deletion tombstone (Some(None)) may suppress a disk lookup.
    fn cached(&self, binding: &str, id: &str) -> Option<Option<Record>> {
        if self.deleted.iter().any(|s| s == id) {
            return Some(None);
        }
        self.rows
            .iter()
            .find(|(b, s, _)| b == binding && s == id)
            .map(|(_, _, v)| Some(v.clone()))
    }
}

pub(crate) fn subscribe(app: &App, l: &Arc<Live>) {
    if let Ok(mut b) = l.book() {
        b.plans.live = Arc::downgrade(l);
        b.plans.app = app.weak();
    }
}

impl Book {
    pub(crate) fn remember_plan(&mut self, id: &str) {
        let (Some(l), Some(app), Some(t)) = (
            self.plans.live.upgrade(),
            self.plans.app.upgrade(),
            self.attached_root(id),
        ) else {
            return;
        };
        if !l.usable() || !l.thread_scope.allows(id) {
            return;
        }
        let c = &t.checklist;
        let record = c.current.as_ref().or(c.last.as_ref()).cloned();
        let binding = app.store.keys.plan_binding(&l.target, l.revision());
        let Some(record) = self.plans.remember(&binding, id, record) else {
            return;
        };
        if let Some(scope) = l.scope.clone() {
            Writer::push(
                app,
                &l,
                Key {
                    target: l.target.id.clone(),
                    binding,
                    thread: id.to_owned(),
                    scope,
                },
                record,
            )
        }
    }
}

async fn load(pool: &sqlx::SqlitePool, cipher: &aead::LessSafeKey, k: &Key) -> Option<Record> {
    let query = sqlx::query_as::<_, (i64, Vec<u8>, Vec<u8>)>(
        "SELECT confirmed_at,nonce,ciphertext FROM thread_plans
         WHERE target=?1 AND binding=?2 AND thread=?3 AND scope=?4
         AND confirmed_at>0 AND length(nonce)=12 AND length(ciphertext) BETWEEN ?5 AND ?6
         AND NOT EXISTS(SELECT 1 FROM thread_deletions WHERE target=?1 AND thread=?3 AND scope=?4)",
    )
    .bind(&k.target)
    .bind(&k.binding)
    .bind(&k.thread)
    .bind(&k.scope)
    .bind(cipher.algorithm().tag_len() as i64)
    .bind(MAX_CIPHERTEXT_BYTES as i64)
    .fetch_optional(pool);
    let (at, nonce, buf) = timeout(Duration::from_millis(200), query)
        .await
        .ok()?
        .ok()??;
    let mut bytes = Zeroizing::new(buf);
    let plain = cipher
        .open_in_place(
            aead::Nonce::try_assume_unique_for_key(&nonce).ok()?,
            aead::Aad::from(k.aad(at).as_bytes()),
            &mut bytes,
        )
        .ok()?;
    let v: Value = serde_json::from_slice(plain).ok()?;
    let id = crate::sessions::thread_id(&v["turnId"]).ok()?;
    let mut plan = Plan::parse(id, &v["steps"])?;
    plan.confirmed = at as u64;
    Some(Arc::new(plan))
}

pub(crate) async fn lookup(app: &App, l: &Live, id: &str) -> Api<Option<(Value, u64)>> {
    let revision = l.revision();
    let binding = app.store.keys.plan_binding(&l.target, revision);
    let cached = || -> Api<Option<Option<Record>>> {
        let b = l.book()?;
        if !l.usable() || l.revision() != revision {
            return Err(STALE);
        }
        Ok(b.plans.cached(&binding, id))
    };
    let result = match cached()? {
        Some(record) => record,
        None => {
            let Some(scope) = l.scope.clone() else {
                return Ok(None);
            };
            let key = Key {
                target: l.target.id.clone(),
                binding: binding.clone(),
                thread: id.into(),
                scope,
            };
            load(&app.store.personal, &app.store.keys.plan_key(), &key).await
        }
    };
    if result.is_none() {
        return Ok(None);
    }
    // An account can change during a disk read. Do not expose even an old
    // in-memory record without fresh account evidence for this connection.
    if !matches!(
        timeout(Duration::from_secs(3), l.private_identity(true)).await,
        Ok(Ok(()))
    ) {
        return if l.usable() { Ok(None) } else { Err(STALE) };
    }
    Ok(cached()?
        .unwrap_or(result)
        .map(|plan| (json!(&*plan), plan.confirmed)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::crypto::Secrets;

    async fn fixture() -> Result<(sqlx::SqlitePool, aead::LessSafeKey, Key)> {
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await?;
        let mut db = pool.acquire().await?;
        crate::store::create_personal_for_test(&mut db).await;
        drop(db);
        let cipher = Secrets::new(&[3; 32], &[7; 32])?.plan_key();
        let k = Key {
            target: "t".into(),
            binding: "b".into(),
            thread: "thread".into(),
            scope: "scope".into(),
        };
        Ok((pool, cipher, k))
    }

    // Construct v1 rows independently of the current serializer and AAD helper.
    async fn insert_v1(
        pool: &sqlx::SqlitePool,
        cipher: &aead::LessSafeKey,
        mut bytes: Vec<u8>,
    ) -> Result<()> {
        let nonce = crypto::random::<12>();
        let context = br#"["thread-plan-v1", "t", "b", "thread", "scope", 1234]"#;
        cipher
            .seal_in_place_append_tag(
                aead::Nonce::assume_unique_for_key(nonce),
                aead::Aad::from(context),
                &mut bytes,
            )
            .unwrap();
        sqlx::query(
            "INSERT OR REPLACE INTO thread_plans VALUES('t','b','thread','scope',1234,?,?)",
        )
        .bind(nonce.to_vec())
        .bind(bytes)
        .execute(pool)
        .await?;
        Ok(())
    }

    #[tokio::test]
    async fn full_checklist_round_trips_in_utf8_and_escaped_v1_json() -> Result<()> {
        let (pool, cipher, k) = fixture().await?;
        let turn = "🙂".repeat(128);
        let mut remaining = 200_000;
        let mut rows = Vec::new();
        for left in (0..500).rev() {
            let length = (remaining - left).min(4096);
            rows.push(json!({"step":"🙂".repeat(length),"status":"inProgress"}));
            remaining -= length;
        }
        assert_eq!(remaining, 0);
        let p = Plan::parse(&turn, &Value::Array(rows)).unwrap();
        let escaped = crypto::ascii_json(&serde_json::to_string(&p)?);
        assert!(escaped.len() > 2 * 1024 * 1024);
        insert_v1(&pool, &cipher, escaped.into_bytes()).await?;
        let old = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(old.confirmed, 1234);
        assert!(json!(*old) == json!(p));
        save(&pool, &cipher, &k, &p).await?;
        let new = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(new.confirmed, p.confirmed);
        assert!(json!(*new) == json!(p));
        Ok(())
    }

    #[tokio::test]
    async fn unreadable_or_oversized_history_is_optional() -> Result<()> {
        let (pool, cipher, k) = fixture().await?;
        for invalid in [
            b"{".to_vec(),
            serde_json::to_vec(&json!({"turnId":"a","steps":[]}))?,
            serde_json::to_vec(&json!({"turnId":"a","steps":[{"step":"x","status":"unknown"}]}))?,
            serde_json::to_vec(
                &json!({"turnId":"a","steps":[{"step":"x".repeat(4097),"status":"pending"}]}),
            )?,
        ] {
            insert_v1(&pool, &cipher, invalid).await?;
            assert!(load(&pool, &cipher, &k).await.is_none());
        }
        // JSON whitespace leaves an otherwise valid, authenticated row intact.
        let mut bytes = br#"{"turnId":"a","steps":[{"step":"x","status":"pending"}]}"#.to_vec();
        bytes.resize(MAX_CIPHERTEXT_BYTES - cipher.algorithm().tag_len(), b' ');
        insert_v1(&pool, &cipher, bytes.clone()).await?;
        assert!(load(&pool, &cipher, &k).await.is_some());
        bytes.push(b' ');
        insert_v1(&pool, &cipher, bytes).await?;
        assert!(load(&pool, &cipher, &k).await.is_none());
        pool.close().await;
        assert!(load(&pool, &cipher, &k).await.is_none());
        Ok(())
    }

    #[tokio::test]
    async fn only_a_confirmed_replacement_supersedes_v1_history() -> Result<()> {
        let (pool, cipher, k) = fixture().await?;
        let legacy =
            br#"{"turnId": "old", "steps": [{"step": "\u6838\u5bf9", "status": "pending"}]}"#;
        insert_v1(&pool, &cipher, legacy.to_vec()).await?;
        let mut memory = Memory::default();
        let replacement =
            || Plan::parse("new", &json!([{"step":"next","status":"completed"}])).unwrap();
        for bad in [
            Plan {
                steps: vec![],
                ..replacement()
            },
            Plan {
                confirmed: 0,
                ..replacement()
            },
            Plan {
                confirmed: u64::MAX,
                ..replacement()
            },
        ] {
            assert!(save(&pool, &cipher, &k, &bad).await.is_err());
            assert!(
                memory
                    .remember("b", "thread", Some(Arc::new(bad)))
                    .is_none()
            );
        }
        assert!(memory.remember("b", "thread", None).is_none());
        assert!(memory.cached("b", "thread").is_none());
        let old = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(old.steps[0].step, "核对");
        assert_eq!(old.confirmed, 1234);
        let next = replacement();
        let record = memory
            .remember("b", "thread", Some(Arc::new(next)))
            .unwrap();
        save(&pool, &cipher, &k, &record).await?;
        assert!(memory.remember("b", "thread", None).is_none());
        assert!(memory.cached("other", "thread").is_none());
        assert!(memory.cached("b", "other").is_none());
        let current = memory.cached("b", "thread").flatten().unwrap();
        assert!(Arc::ptr_eq(&current, &record));
        let restored = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(restored.turn_id, "new");
        assert_eq!(restored.confirmed, record.confirmed);
        memory.delete("thread");
        assert!(memory.remember("b", "thread", Some(record)).is_none());
        assert!(matches!(memory.cached("b", "thread"), Some(None)));
        Ok(())
    }

    #[tokio::test]
    async fn authenticated_history_rejects_corruption_and_late_writes() -> Result<()> {
        let (pool, cipher, k) = fixture().await?;
        let p = Plan::parse("a", &json!([{"step":"private","status":"pending"}])).unwrap();
        save(&pool, &cipher, &k, &p).await?;
        let decoded = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(json!(*decoded), json!(p));
        assert_eq!(decoded.confirmed, p.confirmed);
        for other in [
            Key {
                target: "other".into(),
                ..k.clone()
            },
            Key {
                binding: "other".into(),
                ..k.clone()
            },
            Key {
                thread: "other".into(),
                ..k.clone()
            },
            Key {
                scope: "other".into(),
                ..k.clone()
            },
        ] {
            assert!(load(&pool, &cipher, &other).await.is_none());
            // A copied ciphertext must fail authentication under its new key.
            sqlx::query("UPDATE thread_plans SET target=?,binding=?,thread=?,scope=?")
                .bind(&other.target)
                .bind(&other.binding)
                .bind(&other.thread)
                .bind(&other.scope)
                .execute(&pool)
                .await?;
            assert!(load(&pool, &cipher, &other).await.is_none());
            sqlx::query("DELETE FROM thread_plans")
                .execute(&pool)
                .await?;
            save(&pool, &cipher, &k, &p).await?;
        }
        sqlx::query("UPDATE thread_plans SET confirmed_at=confirmed_at+1")
            .execute(&pool)
            .await?;
        assert!(load(&pool, &cipher, &k).await.is_none());
        save(&pool, &cipher, &k, &p).await?;
        sqlx::query("INSERT INTO thread_deletions VALUES('t','scope','thread','w','u','e',1)")
            .execute(&pool)
            .await?;
        assert!(load(&pool, &cipher, &k).await.is_none());
        sqlx::query("DELETE FROM thread_plans")
            .execute(&pool)
            .await?;
        save(&pool, &cipher, &k, &p).await?;
        let count: i64 = sqlx::query_scalar("SELECT count(*) FROM thread_plans")
            .fetch_one(&pool)
            .await?;
        assert_eq!(count, 0);
        Ok(())
    }
}
