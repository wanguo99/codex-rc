//! Remember only scoped, keyed digests. Attachment restores the set while
//! events are buffered. Ordinary notifications never wait on the personal DB.
use super::{Book, questions::Card};
use crate::{
    connections::Live,
    store::Store,
    targets::Target,
    web::{Api, STALE},
};
use ring::hmac;
use serde_json::json;
use sqlx::{SqliteConnection, SqlitePool};
use std::collections::VecDeque;

const LIMIT: usize = 512;
const THREADS: usize = 128;

pub(crate) struct StoreView {
    pool: SqlitePool,
    key: hmac::Key,
}

#[derive(Clone)]
pub(crate) struct Markers {
    key: hmac::Key,
    rows: VecDeque<Vec<u8>>,
}

impl Markers {
    pub(crate) fn new(key: &[u8]) -> Self {
        Self {
            key: hmac::Key::new(hmac::HMAC_SHA256, key),
            rows: VecDeque::new(),
        }
    }
    pub(crate) fn digest(&self, card: &Card) -> Vec<u8> {
        let q = &card.question;
        let labels: Vec<_> = q["options"]
            .as_array()
            .into_iter()
            .flatten()
            .map(|v| &v["label"])
            .collect();
        // Changing the group's size changes its header, not this decision.
        let payload = json!([q["id"], q["question"], labels]).to_string();
        hmac::sign(&self.key, payload.as_bytes()).as_ref().to_vec()
    }
    pub(super) fn contains(&self, card: &Card) -> bool {
        !self.rows.is_empty() && self.rows.contains(&self.digest(card))
    }
    pub(crate) fn remember(&mut self, marker: Vec<u8>) {
        self.rows.retain(|v| *v != marker);
        if self.rows.len() >= LIMIT {
            self.rows.pop_front();
        }
        self.rows.push_back(marker);
    }
}

impl StoreView {
    pub(crate) fn new(store: &Store, target: &Target) -> Self {
        let b = &target.binding;
        let material = json!([
            target.workspace,
            target.owner,
            target.id,
            b.id,
            b.addr,
            b.login,
            b.socket,
            b.pin.key
        ]);
        let seed = store
            .keys
            .digest("thread-dismissal-binding", &material.to_string());
        Self {
            pool: store.personal.clone(),
            key: hmac::Key::new(hmac::HMAC_SHA256, seed.as_bytes()),
        }
    }
    fn binding(&self, revision: i64) -> String {
        let tag = hmac::sign(&self.key, &revision.to_be_bytes());
        crate::crypto::sha256(tag.as_ref())
    }
    fn empty(&self, l: &Live, id: &str) -> Markers {
        let data = json!([l.revision(), l.scope.as_deref().unwrap_or(&l.epoch), id]);
        Markers::new(hmac::sign(&self.key, data.to_string().as_bytes()).as_ref())
    }
}

impl Live {
    pub(crate) fn empty_markers(&self, id: &str) -> Markers {
        self.dismissals.empty(self, id)
    }
    pub(crate) async fn load_markers(&self, id: &str) -> Api<Option<Markers>> {
        let Some(scope) = &self.scope else {
            return Ok(self
                .book()?
                .dismissed
                .iter()
                .find(|(thread, _)| thread == id)
                .map(|(_, set)| set.clone()));
        };
        let revision = self.revision();
        let query=sqlx::query_scalar::<_,Vec<u8>>(
            "SELECT marker FROM thread_dismissals
             WHERE target=?1 AND binding=?2 AND thread=?3 AND scope=?4
             AND NOT EXISTS(SELECT 1 FROM thread_deletions WHERE target=?1 AND thread=?3 AND scope=?4)
             ORDER BY rowid DESC LIMIT ?5")
            .bind(&self.target.id).bind(self.dismissals.binding(revision)).bind(id).bind(scope)
            .bind(LIMIT as i64).fetch_all(&self.dismissals.pool);
        // A failed read is never evidence that a card can be hidden.
        let Ok(Ok(rows)) = tokio::time::timeout(std::time::Duration::from_millis(150), query).await
        else {
            return Ok(None);
        };
        if rows.is_empty() {
            return Ok(None);
        }
        // Failure of this extra probe cannot vouch for a saved preference.
        // A verified account transition invalidates the live connection.
        let verified =
            tokio::time::timeout(std::time::Duration::from_secs(3), self.identity()).await;
        if !self.usable() || self.revision() != revision {
            return Err(STALE);
        }
        if !matches!(verified, Ok(Ok(()))) {
            return Ok(None);
        }
        let mut markers = self.empty_markers(id);
        markers
            .rows
            .extend(rows.into_iter().rev().filter(|m| m.len() == 32));
        Ok(Some(markers))
    }

    pub(crate) async fn save_marker(
        &self,
        db: &mut SqliteConnection,
        id: &str,
        marker: &[u8],
    ) -> Api<()> {
        let scope = self.scope.as_ref().ok_or(STALE)?;
        save(
            db,
            &self.target.id,
            &self.dismissals.binding(self.revision()),
            id,
            scope,
            marker,
        )
        .await
    }
}

async fn save(
    db: &mut SqliteConnection,
    target: &str,
    binding: &str,
    id: &str,
    scope: &str,
    marker: &[u8],
) -> Api<()> {
    let inserted = sqlx::query(
        "INSERT OR REPLACE INTO thread_dismissals(target,binding,thread,scope,marker)
        SELECT ?1,?2,?3,?4,?5 WHERE NOT EXISTS
          (SELECT 1 FROM thread_deletions WHERE target=?1 AND scope=?4 AND thread=?3)",
    )
    .bind(target)
    .bind(binding)
    .bind(id)
    .bind(scope)
    .bind(marker)
    .execute(&mut *db)
    .await?;
    if inserted.rows_affected() != 1 {
        return Err(STALE);
    }
    sqlx::query(
        "DELETE FROM thread_dismissals WHERE rowid IN (
        SELECT rowid FROM thread_dismissals WHERE target=? AND binding=? AND thread=? AND scope=?
        ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
    )
    .bind(target)
    .bind(binding)
    .bind(id)
    .bind(scope)
    .bind(LIMIT as i64)
    .execute(db)
    .await?;
    Ok(())
}

impl Book {
    pub(crate) fn remember_ephemeral(&mut self, id: &str, set: Markers) {
        self.dismissed.retain(|(thread, _)| thread != id);
        if self.dismissed.len() >= THREADS {
            self.dismissed.pop_front();
        }
        self.dismissed.push_back((id.to_owned(), set));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::Connection;
    #[tokio::test]
    async fn trim_by_binding_preserves_other_scopes_and_fences_deleted_threads() {
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        crate::store::create_personal_for_test(&mut db).await;
        for (binding, scope) in [("other", "account"), ("binding", "other")] {
            save(&mut db, "target", binding, "thread", scope, &[0; 32])
                .await
                .unwrap();
        }
        let mut set = Markers::new(b"fixture");
        for i in 0..=LIMIT {
            let mut marker = vec![0; 32];
            marker[..4].copy_from_slice(&(i as u32).to_be_bytes());
            save(&mut db, "target", "binding", "thread", "account", &marker)
                .await
                .unwrap();
            set.remember(marker);
        }
        let stored:Vec<Vec<u8>>=sqlx::query_scalar("SELECT marker FROM thread_dismissals WHERE binding='binding' AND scope='account' ORDER BY rowid").fetch_all(&mut db).await.unwrap();
        assert_eq!(stored.len(), LIMIT);
        assert_eq!(set.rows, stored);
        assert_eq!(
            sqlx::query_scalar::<_, i64>(
                "SELECT count(*) FROM thread_dismissals WHERE marker=zeroblob(32)"
            )
            .fetch_one(&mut db)
            .await
            .unwrap(),
            2
        );
        sqlx::query("INSERT INTO thread_deletions VALUES('target','account','thread','workspace','fixture','epoch',1)")
            .execute(&mut db)
            .await
            .unwrap();
        assert!(
            save(&mut db, "target", "binding", "thread", "account", &[0; 32])
                .await
                .is_err()
        );
        let mut book = Book::default();
        for i in 0..=THREADS {
            book.remember_ephemeral(&i.to_string(), Markers::new(b"fixture"));
        }
        assert_eq!(book.dismissed.len(), THREADS);
        assert_eq!(book.dismissed.front().unwrap().0, "1");
    }
}
