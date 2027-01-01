//! Store identities and foreground observations only. A full scan is ordered
//! by its start time, never by when its last pane finished responding.
mod catalog;
use super::{App, R, connections::Live};
pub(crate) use catalog::project;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sqlx::SqlitePool;
use std::collections::{BTreeMap, VecDeque};

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Observation {
    slot: u8,
    instance: String,
    state: String,
    confirmed_at: i64,
}
type Slots = BTreeMap<u8, Observation>;

impl Observation {
    fn valid(&self) -> bool {
        (1..=4).contains(&self.slot)
            && self.instance.len() == 32
            && self
                .instance
                .bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
            && matches!(self.state.as_str(), "idle" | "active" | "unknown" | "ended")
            && (1..=8_640_000_000_000_000_i64).contains(&self.confirmed_at)
    }
}

#[derive(Default)]
pub(crate) struct Memory(VecDeque<(i64, String, Slots)>);

impl Memory {
    pub(crate) fn delete(&mut self, thread: &str) {
        self.0.retain(|(_, id, _)| id != thread);
    }
    fn entry(&mut self, revision: i64, thread: &str) -> &mut Slots {
        if let Some(i) = self
            .0
            .iter()
            .position(|(r, id, _)| *r == revision && id == thread)
        {
            return &mut self.0[i].2;
        }
        if self.0.len() == 512 {
            self.0.pop_front();
        }
        self.0
            .push_back((revision, thread.to_owned(), Slots::new()));
        &mut self.0.back_mut().unwrap().2
    }
}

fn parse(slots: Vec<Value>, at: i64) -> R<Slots> {
    if !(1..=8_640_000_000_000_000_i64).contains(&at) || slots.len() > 4 {
        return Err("probe");
    }
    let mut items = Slots::new();
    for raw in slots {
        let mut item: Observation = serde_json::from_value(raw).map_err(|_| "probe")?;
        item.confirmed_at = at;
        if !item.valid() || items.insert(item.slot, item).is_some() {
            return Err("probe");
        }
    }
    Ok(items)
}

// Absent slots count as ended only after a successful discovery. A failed
// foreground read may be displayed as unknown but must not refresh the clock
// or displace the last known state of this instance on disk.
fn merge(saved: &mut Slots, seen: &Slots, at: i64) -> Vec<Value> {
    let mut view = Vec::new();
    for slot in 1..=4 {
        let previous = saved.get(&slot);
        let next = match (previous, seen.get(&slot)) {
            (None, None) => continue,
            (Some(old), _) if old.confirmed_at > at => old.clone(),
            (Some(old), None) if old.state == "ended" => old.clone(),
            (Some(old), None) => Observation {
                state: "ended".into(),
                confirmed_at: at,
                ..old.clone()
            },
            (Some(old), Some(new)) if old.instance == new.instance && old.state == "ended" => {
                old.clone()
            }
            (Some(old), Some(new)) if old.instance != new.instance && old.confirmed_at == at => {
                old.clone()
            }
            (Some(old), Some(new)) if old.instance == new.instance && new.state == "unknown" => {
                view.push(json!(Observation {
                    state: "unknown".into(),
                    ..old.clone()
                }));
                continue;
            }
            (_, Some(new)) => new.clone(),
        };
        view.push(json!(next));
        saved.insert(slot, next);
    }
    view
}

#[derive(Clone, Copy)]
enum Update {
    Discovery,
    Instance,
}

impl Update {
    fn apply(self, saved: &mut Slots, seen: &Slots, at: i64) -> Vec<Value> {
        if matches!(self, Self::Discovery) {
            return merge(saved, seen, at);
        }
        // A single PTY can fill a missing row after a busy scan, but never
        // replace another instance or end an unobserved sibling.
        let Some(next) = seen.values().next() else {
            return Vec::new();
        };
        if next.state == "unknown"
            || saved.get(&next.slot).is_some_and(|old| {
                old.instance != next.instance
                    || old.confirmed_at > at
                    || (old.state == "ended" && next.state != "ended")
            })
        {
            return Vec::new();
        }
        saved.insert(next.slot, next.clone());
        vec![json!(next)]
    }
}

struct Scope<'a> {
    target: &'a str,
    binding: &'a str,
    thread: &'a str,
    account: &'a str,
}

impl Scope<'_> {
    async fn save(
        &self,
        pool: &SqlitePool,
        seen: &Slots,
        at: i64,
        update: Update,
        mut current: impl FnMut() -> bool,
    ) -> Result<Option<Vec<Value>>, sqlx::Error> {
        // Serialize only the local read, comparison and replacement. All
        // probes have completed before acquiring this writer.
        let mut tx = pool.begin_with("BEGIN IMMEDIATE").await?;
        let deleted: bool = sqlx::query_scalar(
            "SELECT EXISTS(SELECT 1 FROM thread_deletions WHERE target=? AND thread=? AND scope=?)",
        )
        .bind(self.target)
        .bind(self.thread)
        .bind(self.account)
        .fetch_one(&mut *tx)
        .await?;
        if deleted || !current() {
            return Ok(None);
        }
        let rows: Vec<(u8, String, String, i64)> = sqlx::query_as(
            "SELECT slot,instance,state,confirmed_at FROM thread_terminals
             WHERE target=? AND binding=? AND thread=? AND scope=?",
        )
        .bind(self.target)
        .bind(self.binding)
        .bind(self.thread)
        .bind(self.account)
        .fetch_all(&mut *tx)
        .await?;
        let mut prior = Slots::new();
        for (slot, instance, state, confirmed_at) in rows {
            let item = Observation {
                slot,
                instance,
                state,
                confirmed_at,
            };
            if !item.valid() {
                return Ok(None);
            }
            prior.insert(slot, item);
        }
        let mut saved = prior.clone();
        let view = update.apply(&mut saved, seen, at);
        for item in saved.values() {
            if prior.get(&item.slot) == Some(item) {
                continue;
            }
            sqlx::query(
                "INSERT OR REPLACE INTO thread_terminals
                 (target,binding,thread,scope,slot,instance,state,confirmed_at) VALUES(?,?,?,?,?,?,?,?)",
            ).bind(self.target).bind(self.binding).bind(self.thread).bind(self.account)
                .bind(item.slot).bind(&item.instance).bind(&item.state).bind(item.confirmed_at)
                .execute(&mut *tx).await?;
        }
        if !current() {
            return Ok(None);
        }
        tx.commit().await?;
        Ok(Some(view))
    }
}

pub(super) async fn reconcile(
    a: &App,
    live: &Live,
    revision: i64,
    thread: &str,
    at: i64,
    slots: Vec<Value>,
) -> R<Vec<Value>> {
    update(a, live, revision, thread, at, slots, Update::Discovery).await
}

pub(super) async fn record(
    a: &App,
    live: &Live,
    revision: i64,
    thread: &str,
    pane: &super::inventory::Managed,
    state: &str,
    at: i64,
) -> R<bool> {
    let row = json!({"slot":pane.slot,"instance":pane.instance,"state":state,"confirmedAt":at});
    Ok(
        !update(a, live, revision, thread, at, vec![row], Update::Instance)
            .await?
            .is_empty(),
    )
}

async fn update(
    a: &App,
    live: &Live,
    revision: i64,
    thread: &str,
    at: i64,
    slots: Vec<Value>,
    mode: Update,
) -> R<Vec<Value>> {
    let seen = parse(slots, at)?;
    let current = || {
        live.usable()
            && live.revision() == revision
            && live
                .book()
                .is_ok_and(|book| !book.deleted.iter().any(|id| id == thread))
    };
    if !current() {
        return Err("changed");
    }
    let view = if let Some(account) = live.scope.as_deref() {
        let binding = a.store.keys.plan_binding(&live.target, revision);
        let key = Scope {
            target: &live.target.id,
            binding: &binding,
            thread,
            account,
        };
        match key.save(&a.store.personal, &seen, at, mode, current).await {
            Ok(Some(view)) => view,
            Ok(None) => return Err("changed"),
            // A busy auxiliary DB must not disconnect an otherwise healthy
            // PTY. Return only what this scan actually observed.
            Err(e) if e.as_database_error().and_then(|d| d.code()).as_deref() == Some("5") => {
                seen.values().map(|slot| json!(slot)).collect()
            }
            Err(_) => return Err("probe"),
        }
    } else {
        let mut book = live.book().map_err(|_| "changed")?;
        if book.deleted.iter().any(|id| id == thread) {
            return Err("changed");
        }
        mode.apply(book.terminals.entry(revision, thread), &seen, at)
    };
    current().then_some(view).ok_or("changed")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn slots(id: &str, state: &str, at: i64) -> Slots {
        parse(
            vec![json!({"slot":1,"instance":id.repeat(32),"state":state,"confirmedAt":at})],
            at,
        )
        .unwrap()
    }

    #[test]
    fn anonymous_scope_is_bounded_and_dies_with_the_connection() {
        let mut memory = Memory::default();
        let saved = memory.entry(5, "a");
        merge(saved, &slots("a", "active", 90), 90);
        let view = merge(saved, &slots("a", "unknown", 100), 100);
        assert_eq!(view[0]["confirmedAt"], 90);
        assert_eq!(view[0]["state"], "unknown");
        assert_eq!(saved[&1].state, "active");
        assert!(memory.entry(6, "a").is_empty());
        assert!(Memory::default().entry(5, "a").is_empty());
        memory.delete("a");
        assert!(memory.0.is_empty());
        for i in 0..513 {
            memory.entry(5, &i.to_string());
        }
        assert_eq!(memory.0.len(), 512);
        assert_eq!(memory.0.front().unwrap().1, "1");
    }

    #[tokio::test]
    async fn only_newer_discovery_can_replace_or_end_an_instance() {
        let db = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await
            .unwrap();
        crate::store::create_personal_for_test(&mut db.acquire().await.unwrap()).await;
        let key = Scope {
            target: "target",
            binding: "binding",
            thread: "thread",
            account: "a",
        };
        let save = async |seen: Slots, at| {
            key.save(&db, &seen, at, Update::Discovery, || true)
                .await
                .unwrap()
                .unwrap()
        };
        save(slots("a", "active", 100), 100).await;
        let replaced = save(slots("b", "idle", 130), 130).await;
        for at in [120, 130] {
            assert_eq!(save(slots("a", "ended", at), at).await, replaced);
        }
        assert_eq!(save(Slots::new(), 120).await, replaced);
        let unknown = save(slots("b", "unknown", 140), 140).await;
        assert_eq!(unknown[0]["confirmedAt"], 130);
        assert_eq!(unknown[0]["state"], "unknown");
        assert_eq!(save(Slots::new(), 129).await, replaced);
        let ended = save(Slots::new(), 150).await;
        assert_eq!(ended[0]["state"], "ended");
        assert_eq!(save(slots("b", "active", 170), 170).await, ended);
        for (id, state) in [("a", "ended"), ("a", "active"), ("b", "active")] {
            assert!(
                key.save(&db, &slots(id, state, 175), 175, Update::Instance, || true)
                    .await
                    .unwrap()
                    .unwrap()
                    .is_empty()
            );
        }
        assert_eq!(save(Slots::new(), 175).await, ended);
        let mut checks = 0;
        let check = || {
            checks += 1;
            checks < 2
        };
        assert!(
            key.save(&db, &slots("c", "idle", 180), 180, Update::Discovery, check)
                .await
                .unwrap()
                .is_none()
        );
        assert_eq!(save(Slots::new(), 175).await, ended);
        for other in [
            Scope {
                binding: "other",
                ..key
            },
            Scope {
                account: "second",
                ..key
            },
            Scope {
                target: "elsewhere",
                ..key
            },
        ] {
            assert!(
                other
                    .save(&db, &Slots::new(), 200, Update::Discovery, || true)
                    .await
                    .unwrap()
                    .unwrap()
                    .is_empty()
            );
        }
        sqlx::query("INSERT INTO thread_deletions VALUES('target','a','thread','w','u','e',1)")
            .execute(&db)
            .await
            .unwrap();
        assert!(
            key.save(
                &db,
                &slots("c", "idle", 210),
                210,
                Update::Discovery,
                || true
            )
            .await
            .unwrap()
            .is_none()
        );
    }
}
