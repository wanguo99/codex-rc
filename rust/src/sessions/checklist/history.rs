//! An authorized notice queues only the most recent complete checklist.
//! No native reader waits for SQLite. Tombstones make a delayed write harmless.
use super::Plan;
use crate::{
    connections::Live,
    crypto::{self, plan_wire},
    sessions::Book,
    web::{Api, App, Core, STALE},
};
use anyhow::{Result, anyhow};
use ring::aead;
use serde_json::{Value, json};
use std::{
    collections::VecDeque,
    sync::{Arc, Mutex, Weak},
    time::Duration,
};
use tokio::time::timeout;
use zeroize::Zeroizing;

type Record = Option<Arc<Plan>>;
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
                if save(&app.store.personal, &cipher, &key, record.as_deref())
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
    r: Option<&Plan>,
) -> Result<()> {
    let encoded = if let Some(p) = r {
        let at = i64::try_from(p.confirmed)?;
        let nonce = crypto::random::<12>();
        let mut buf = serde_json::to_vec(p)?;
        cipher
            .seal_in_place_append_tag(
                aead::Nonce::assume_unique_for_key(nonce),
                aead::Aad::from(k.aad(at).as_bytes()),
                &mut buf,
            )
            .map_err(|_| anyhow!("Plan encryption failed"))?;
        Some((at, nonce, buf))
    } else {
        None
    };
    let mut tx = timeout(
        Duration::from_millis(200),
        pool.begin_with("BEGIN IMMEDIATE"),
    )
    .await??;
    if let Some((at, nonce, buf)) = encoded {
        sqlx::query("INSERT OR REPLACE INTO thread_plans(target,binding,thread,scope,confirmed_at,nonce,ciphertext)
            SELECT ?1,?2,?3,?4,?5,?6,?7 WHERE NOT EXISTS(
                SELECT 1 FROM thread_deletions WHERE target=?1 AND thread=?3 AND scope=?4)")
            .bind(&k.target).bind(&k.binding).bind(&k.thread).bind(&k.scope)
            .bind(at).bind(nonce.to_vec()).bind(buf).execute(&mut *tx).await?;
    } else {
        sqlx::query(
            "DELETE FROM thread_plans WHERE target=? AND binding=? AND thread=? AND scope=?",
        )
        .bind(&k.target)
        .bind(&k.binding)
        .bind(&k.thread)
        .bind(&k.scope)
        .execute(&mut *tx)
        .await?;
    }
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

    fn cached(&self, binding: &str, id: &str) -> Option<Record> {
        if self.deleted.iter().any(|s| s == id) {
            return Some(None);
        }
        self.rows
            .iter()
            .find(|(b, s, _)| b == binding && s == id)
            .map(|(_, _, v)| v.clone())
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
        if !l.usable() || !l.thread_scope.allows(id) || self.plans.deleted.iter().any(|s| s == id) {
            return;
        }
        let c = &t.checklist;
        let record = c.current.as_ref().or(c.last.as_ref()).cloned();
        let binding = app.store.keys.plan_binding(&l.target, l.revision());
        self.plans.rows.retain(|(_, s, _)| s != id);
        self.plans
            .rows
            .push_back((binding.clone(), id.to_owned(), record.clone()));
        if self.plans.rows.len() > 32 {
            self.plans.rows.pop_front();
        }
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

async fn load(pool: &sqlx::SqlitePool, cipher: &aead::LessSafeKey, k: &Key) -> Record {
    let (at,nonce,buf)=timeout(Duration::from_millis(200),
        sqlx::query_as::<_,(i64,Vec<u8>,Vec<u8>)>(
            "SELECT confirmed_at,nonce,ciphertext FROM thread_plans
             WHERE target=?1 AND binding=?2 AND thread=?3 AND scope=?4
             AND confirmed_at>0 AND length(nonce)=12 AND length(ciphertext) BETWEEN 16 AND 2097152
             AND NOT EXISTS(SELECT 1 FROM thread_deletions WHERE target=?1 AND thread=?3 AND scope=?4)")
            .bind(&k.target).bind(&k.binding).bind(&k.thread).bind(&k.scope).fetch_optional(pool)
    ).await.ok()?.ok()??;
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
    let mut plan = super::Plan::parse(id, &v["steps"])?;
    plan.confirmed = at as u64;
    Some(Arc::new(plan))
}

// Explicit clears in the live cache always outrank an older encrypted row.
pub(crate) async fn lookup(app: &App, l: &Live, id: &str) -> Api<Option<(Value, u64)>> {
    let revision = l.revision();
    let binding = app.store.keys.plan_binding(&l.target, revision);
    let cached = || -> Api<Option<Record>> {
        let b = l.book()?;
        if !l.usable() || l.revision() != revision {
            return Err(STALE);
        }
        Ok(b.plans.cached(&binding, id))
    };
    let mut result = cached()?;
    if result.is_none() && l.scope.is_some() {
        let key = Key {
            target: l.target.id.clone(),
            binding: binding.clone(),
            thread: id.into(),
            scope: l.scope.clone().ok_or(STALE)?,
        };
        result = load(&app.store.personal, &app.store.keys.plan_key(), &key)
            .await
            .map(Some);
    }
    if result.as_ref().is_none_or(Option::is_none) {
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
        .or(result)
        .flatten()
        .map(|plan| (json!(&*plan), plan.confirmed)))
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::crypto::Secrets;
    #[tokio::test]
    async fn authenticated_history_rejects_corruption_and_late_writes() -> Result<()> {
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await?;
        let mut db = pool.acquire().await?;
        crate::store::create_personal_for_test(&mut db).await;
        drop(db);
        let cipher = Secrets::new(&[3; 32], &[7; 32])?.plan_key();
        let mut k = Key {
            target: "t".into(),
            binding: "b".into(),
            thread: "thread".into(),
            scope: "scope".into(),
        };
        let p = Plan::parse("a", &json!([{"step":"private","status":"pending"}])).unwrap();
        save(&pool, &cipher, &k, Some(&p)).await?;
        let decoded = load(&pool, &cipher, &k).await.unwrap();
        assert_eq!(json!(*decoded), json!(p));
        assert_eq!(decoded.confirmed, p.confirmed);
        k.binding = "different".into();
        assert!(load(&pool, &cipher, &k).await.is_none());
        k.binding = "b".into();
        sqlx::query("UPDATE thread_plans SET confirmed_at=confirmed_at+1")
            .execute(&pool)
            .await?;
        assert!(load(&pool, &cipher, &k).await.is_none());
        save(&pool, &cipher, &k, None).await?;
        sqlx::query("INSERT INTO thread_deletions VALUES('t','scope','thread','w','u','e',1)")
            .execute(&pool)
            .await?;
        save(&pool, &cipher, &k, Some(&p)).await?;
        let count: i64 = sqlx::query_scalar("SELECT count(*) FROM thread_plans")
            .fetch_one(&pool)
            .await?;
        assert_eq!(count, 0);
        Ok(())
    }
}
