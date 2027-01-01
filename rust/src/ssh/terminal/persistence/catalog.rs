//! Overlay only the last observation for already-authorized catalog rows.
//! Never cache a projection with a native page or start an SSH session here.
use super::{App, Live, Observation, Slots, Value, json};
use std::{collections::HashMap, time::Duration};

type Records = HashMap<String, Slots>;

// Keep the existence check cheap, and repeat the deletion filter after
// waiting for the account proof. No SQLite transaction spans a native RPC.
const QUERY: &str =
    "SELECT t.thread,t.slot,t.instance,t.state,t.confirmed_at FROM thread_terminals t
         WHERE t.target=? AND t.binding=? AND t.scope=?
           AND t.thread IN (SELECT value FROM json_each(?))
           AND NOT EXISTS (SELECT 1 FROM thread_deletions d
               WHERE d.target=t.target AND d.scope=t.scope AND d.thread=t.thread)";

struct Lookup<'a> {
    target: &'a str,
    binding: String,
    account: &'a str,
}
impl Lookup<'_> {
    async fn populated(&self, db: &sqlx::SqlitePool, ids: &[&str]) -> Option<bool> {
        for batch in ids.chunks(200) {
            if sqlx::query(QUERY)
                .bind(self.target)
                .bind(&self.binding)
                .bind(self.account)
                .bind(json!(batch).to_string())
                .fetch_optional(db)
                .await
                .ok()?
                .is_some()
            {
                return Some(true);
            }
        }
        Some(false)
    }
    async fn load(&self, db: &sqlx::SqlitePool, ids: &[&str]) -> Option<Records> {
        let mut tx = db.begin().await.ok()?;
        let mut out = Records::new();
        for batch in ids.chunks(200) {
            let rows: Vec<(String, u8, String, String, i64)> = sqlx::query_as(QUERY)
                .bind(self.target)
                .bind(&self.binding)
                .bind(self.account)
                .bind(json!(batch).to_string())
                .fetch_all(&mut *tx)
                .await
                .ok()?;
            for (thread, slot, instance, state, confirmed_at) in rows {
                let item = Observation {
                    slot,
                    instance,
                    state,
                    confirmed_at,
                };
                if !item.valid() {
                    return None;
                }
                out.entry(thread).or_default().insert(slot, item);
            }
        }
        tx.commit().await.ok()?;
        Some(out)
    }
}

pub(crate) async fn project(a: &App, l: &Live, page: &mut Value, snapshot: bool) {
    if !a.cfg.ssh_terminal_enabled || l.target.binding.pin.os == crate::trust::Os::Windows {
        return;
    }
    let Some(rows) = page["threads"].as_array_mut() else {
        return;
    };
    let revision = l.revision();
    let (ids, before) = {
        let Ok(book) = l.book() else { return };
        let ids: Vec<_> = rows
            .iter()
            .filter_map(|r| r["id"].as_str())
            .filter(|id| !book.deleted.iter().any(|removed| removed == id))
            .collect();
        (ids, book.removals)
    };
    if ids.is_empty() {
        return;
    }
    let records = if let Some(account) = l.scope.as_deref() {
        let lookup = Lookup {
            target: &l.target.id,
            binding: a.store.keys.plan_binding(&l.target, revision),
            account,
        };
        let db = &a.store.personal;
        let limit = Duration::from_millis(500);
        if !snapshot {
            if !matches!(
                tokio::time::timeout(limit, lookup.populated(db, &ids)).await,
                Ok(Some(true))
            ) {
                return;
            }
            if !matches!(
                tokio::time::timeout(Duration::from_secs(3), l.private_identity(false)).await,
                Ok(Ok(()))
            ) {
                return;
            }
        }
        let Ok(Some(records)) = tokio::time::timeout(limit, lookup.load(db, &ids)).await else {
            return;
        };
        records
    } else {
        let Ok(book) = l.book() else { return };
        book.terminals
            .0
            .iter()
            .filter(|(r, id, _)| *r == revision && ids.contains(&id.as_str()))
            .map(|(_, id, slots)| (id.clone(), slots.clone()))
            .collect()
    };
    let Ok(book) = l.book() else { return };
    if !l.usable() || l.revision() != revision {
        return;
    }
    for row in rows {
        let Some(id) = row["id"].as_str() else {
            continue;
        };
        if let Some(slots) = records.get(id)
            && !slots.is_empty()
            && !book.removed_after(id, before)
            && !book.deleted.iter().any(|removed| removed == id)
        {
            row["terminalSlots"] = json!(slots.values().collect::<Vec<_>>());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[tokio::test]
    async fn scope_and_deletions_checked_again_after_proof() {
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect(":memory:")
            .await
            .unwrap();
        crate::store::create_personal_for_test(&mut pool.acquire().await.unwrap()).await;
        let lookup = Lookup {
            target: "t",
            binding: "b".to_owned(),
            account: "a",
        };
        let keys: Vec<_> = (0..402).map(|i| i.to_string()).collect();
        let ids: Vec<_> = keys.iter().map(String::as_str).collect();
        assert_eq!(lookup.populated(&pool, &ids).await, Some(false));
        for (name, account) in [("401", "a"), ("301", "other"), ("99", "a"), ("402", "a")] {
            sqlx::query("INSERT INTO thread_terminals VALUES('t','b',?,?,1,?,'active',123)")
                .bind(name)
                .bind(account)
                .bind("e".repeat(32))
                .execute(&pool)
                .await
                .unwrap();
        }
        assert_eq!(lookup.populated(&pool, &ids).await, Some(true));
        sqlx::query("INSERT INTO thread_deletions VALUES('t','a','99','w','u','e',1)")
            .execute(&pool)
            .await
            .unwrap();
        let got = lookup.load(&pool, &ids).await.unwrap();
        assert_eq!(got.len(), 1);
        assert_eq!(got["401"][&1].state, "active");
        assert_eq!(lookup.populated(&pool, &ids[..400]).await, Some(false));
    }
}
