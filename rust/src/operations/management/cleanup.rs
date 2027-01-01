//! Coalesce the delete reply and notification after removing local state.
//! Only a verified account has persistent thread preferences. Never call the
//! native service to complete interrupted storage work.
use super::*;
#[derive(Clone, Debug, Eq, PartialEq, Hash)]
struct Owner {
    target: String,
    workspace: String,
    user: String,
    scope: String,
    epoch: String,
}
type Job = (Owner, String);
#[derive(Default)]
struct State {
    pending: HashSet<Job>,
    deferred: HashSet<Job>,
}
#[derive(Default)]
pub(crate) struct Cleanup {
    state: Mutex<State>,
    ready: tokio::sync::Notify,
}
pub(crate) type Enqueue = Arc<dyn Fn(&str) -> bool + Send + Sync>;
impl Cleanup {
    fn add(&self, key: Job) -> bool {
        let Ok(mut s) = self.state.lock() else {
            return false;
        };
        if s.pending.contains(&key) || s.deferred.contains(&key) {
            return true;
        }
        if s.pending.len() < 1024 {
            s.pending.insert(key);
        } else if s.deferred.len() < 1024 {
            s.deferred.insert(key);
        } else {
            return false;
        }
        self.ready.notify_one();
        true
    }
    fn snapshot(&self) -> (Vec<Job>, Vec<Job>) {
        let s = self.state.lock().unwrap_or_else(|e| e.into_inner());
        (
            s.pending.iter().cloned().collect(),
            s.deferred.iter().cloned().collect(),
        )
    }
    fn finish(&self, jobs: &[Job], spill: &[Job]) {
        let mut s = self.state.lock().unwrap_or_else(|e| e.into_inner());
        for j in jobs {
            s.pending.remove(j);
        }
        for j in spill {
            if s.pending.len() == 1024 {
                break;
            }
            if s.deferred.remove(j) {
                s.pending.insert(j.clone());
            }
        }
    }
}
pub(crate) fn subscribe(app: &App, l: &Arc<Live>) {
    let Some(scope) = l.scope.clone() else {
        return;
    };
    let owner = Owner {
        target: l.target.id.clone(),
        workspace: l.target.workspace.clone(),
        user: l.target.owner.clone(),
        scope,
        epoch: l.epoch.clone(),
    };
    let allowed = l.thread_scope.clone();
    let queue = app.cleanup.clone();
    if let Ok(mut book) = l.book() {
        book.cleanup = Some(Arc::new(move |id| {
            allowed.allows(id) && queue.add((owner.clone(), id.into()))
        }));
    }
}
async fn recover(app: &App) -> Api<()> {
    let rows:Vec<(String,String,String,String,String,String)>=sqlx::query_as("SELECT target,workspace,user,scope,epoch,thread FROM thread_deletions WHERE pending=1 ORDER BY rowid LIMIT 1024")
 .fetch_all(&app.store.personal).await?;
    for (target, workspace, user, scope, epoch, id) in rows {
        if !app.cleanup.add((
            Owner {
                target,
                workspace,
                user,
                scope,
                epoch,
            },
            id,
        )) {
            break;
        }
    }
    Ok(())
}
async fn remember(pool: &sqlx::SqlitePool, jobs: &[Job], spill: &[Job]) -> Api<()> {
    let mut tx = pool.begin_with("BEGIN IMMEDIATE").await?;
    for (o, id) in jobs.iter().chain(spill) {
        sqlx::query("INSERT INTO thread_deletions(target,scope,thread,workspace,user,epoch,pending) VALUES(?,?,?,?,?,?,1)
      ON CONFLICT(target,scope,thread) DO UPDATE SET pending=1,epoch=excluded.epoch")
      .bind(&o.target).bind(&o.scope).bind(id).bind(&o.workspace).bind(&o.user).bind(&o.epoch).execute(&mut *tx).await?;
    }
    tx.commit().await?;
    Ok(())
}

impl Cleanup {
    // Producers can finish after the background loop sees stop. The runtime
    // calls this once more after joining them, before closing the pools.
    pub(crate) async fn flush(&self, pool: &sqlx::SqlitePool) -> Api<()> {
        let (jobs, spill) = self.snapshot();
        if jobs.is_empty() && spill.is_empty() {
            return Ok(());
        }
        remember(pool, &jobs, &spill).await
    }

    async fn process(&self, app: &App) {
        loop {
            let (jobs, spill) = self.snapshot();
            if jobs.is_empty() {
                return;
            }
            let mut stored = false;
            for delay in [0, 150, 500] {
                if delay > 0 {
                    if app.stop.is_cancelled() {
                        return;
                    }
                    tokio::time::sleep(std::time::Duration::from_millis(delay)).await;
                }
                if remember(&app.store.personal, &jobs, &spill).await.is_ok() {
                    stored = true;
                    break;
                }
            }
            if !stored {
                eprintln!("Cannot journal pending preference cleanup");
                return;
            }
            for (owner, id) in &jobs {
                for delay in [0, 150, 500] {
                    if app.stop.is_cancelled() {
                        return;
                    }
                    if delay > 0 {
                        tokio::time::sleep(std::time::Duration::from_millis(delay)).await;
                        app.hub.metrics.thread_cleanup_retries.inc();
                    }
                    match owner.clean(app, id).await {
                        Ok(changed) => {
                            if changed
                                && let Ok(Some(l)) = app.hub.raw(&owner.target)
                                && l.usable()
                                && l.scope.as_ref() == Some(&owner.scope)
                                && l.target.workspace == owner.workspace
                                && l.target.owner == owner.user
                                && let Ok(mut book) = l.book()
                            {
                                book.preferences += 1;
                                l.wake();
                            }
                            break;
                        }
                        Err(_) if delay == 500 => {
                            app.hub.metrics.thread_cleanup_failed.inc();
                            eprintln!("Preference cleanup deferred");
                        }
                        Err(_) => {}
                    }
                }
            }
            self.finish(&jobs, &spill);
        }
    }
}

pub(crate) fn start_cleanup(app: &App) {
    let a = app.clone();
    app.tasks.settlements.spawn(async move {
        let mut tick = tokio::time::interval(std::time::Duration::from_secs(60));
        loop {
            tokio::select! {
                biased;
                _ = a.stop.cancelled() => return,
                _ = tick.tick() => {
                    if recover(&a).await.is_err() {
                        eprintln!("Cannot inspect pending preference cleanup");
                    }
                },
                _ = a.cleanup.ready.notified() => {},
            }
            a.cleanup.process(&a).await;
        }
    });
}

impl Owner {
    async fn clean(&self, app: &App, id: &str) -> Api<bool> {
        let mut local = app.store.personal.begin_with("BEGIN IMMEDIATE").await?;
        sqlx::query("DELETE FROM thread_terminals WHERE target=? AND scope=? AND thread=?")
            .bind(&self.target)
            .bind(&self.scope)
            .bind(id)
            .execute(&mut *local)
            .await?;
        sqlx::query("DELETE FROM thread_plans WHERE target=? AND scope=? AND thread=?")
            .bind(&self.target)
            .bind(&self.scope)
            .bind(id)
            .execute(&mut *local)
            .await?;
        sqlx::query("DELETE FROM thread_dismissals WHERE target=? AND scope=? AND thread=?")
            .bind(&self.target)
            .bind(&self.scope)
            .bind(id)
            .execute(&mut *local)
            .await?;
        sqlx::query("DELETE FROM reading WHERE target=? AND scope=? AND thread=?")
            .bind(&self.target)
            .bind(&self.scope)
            .bind(id)
            .execute(&mut *local)
            .await?;
        local.commit().await?;
        let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let raw:Option<String>=sqlx::query_scalar("SELECT data FROM central_preferences WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?")
       .bind(&self.target).bind(&self.workspace).bind(&self.user).bind(&self.scope).fetch_optional(&mut *db).await?;
        let mut changed = false;
        if let Some(raw) = raw {
            match crate::preferences::without_thread(&raw, id) {
                Ok(Some(data)) => {
                    sqlx::query("UPDATE central_preferences SET revision=revision+1,data=? WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?")
                        .bind(data).bind(&self.target).bind(&self.workspace).bind(&self.user).bind(&self.scope).execute(&mut *db).await?;
                    changed = true;
                }
                Ok(None) => {}
                Err(_) => {
                    app.hub.metrics.thread_cleanup_failed.inc();
                    eprintln!("Skipping invalid session preferences during cleanup");
                }
            }
        }
        changed |=sqlx::query("DELETE FROM central_push_mutes WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=? AND thread_id=?")
     .bind(&self.target).bind(&self.workspace).bind(&self.user).bind(&self.scope).bind(id).execute(&mut *db).await?.rows_affected()>0;
        db.commit().await?;
        let mut local = app.store.personal.begin_with("BEGIN IMMEDIATE").await?;
        let revision = crate::preferences::clear_deleted_mute(
            &mut local,
            &self.workspace,
            &self.user,
            &self.target,
            id,
            &self.scope,
        )
        .await?;
        sqlx::query("UPDATE thread_deletions SET pending=0 WHERE target=? AND scope=? AND thread=? AND epoch=?")
     .bind(&self.target).bind(&self.scope).bind(id).bind(&self.epoch).execute(&mut *local).await?;
        local.commit().await?;
        if let Some(rev) = revision {
            app.alerts
                .mute_changed_for(&self.user, &self.workspace, &self.target, id);
            app.hub
                .watchers
                .appearance_changed(&self.user, &self.workspace, rev);
        }
        Ok(changed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn job(i: usize) -> Job {
        (
            Owner {
                target: "t".into(),
                workspace: "w".into(),
                user: "u".into(),
                scope: "s".into(),
                epoch: "e".into(),
            },
            i.to_string(),
        )
    }
    #[tokio::test]
    async fn shutdown_flush_waits_for_writer_and_keeps_original_accounts() {
        let dir = tempfile::tempdir().unwrap();
        let opts = sqlx::sqlite::SqliteConnectOptions::new()
            .filename(dir.path().join("isolated"))
            .create_if_missing(true);
        let db = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(2)
            .connect_with(opts)
            .await
            .unwrap();
        crate::store::create_personal_for_test(&mut db.acquire().await.unwrap()).await;
        let q = Cleanup::default();
        let mut second = job(1);
        second.0.scope = "second".into();
        assert!(q.add(job(1)));
        assert!(q.add(second));
        let writer = db.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let pending = q.flush(&db);
        tokio::pin!(pending);
        assert!(
            tokio::time::timeout(std::time::Duration::from_millis(40), &mut pending)
                .await
                .is_err()
        );
        writer.rollback().await.unwrap();
        pending.await.unwrap();
        let scopes: Vec<String> =
            sqlx::query_scalar("SELECT scope FROM thread_deletions WHERE pending=1 ORDER BY scope")
                .fetch_all(&db)
                .await
                .unwrap();
        assert_eq!(scopes, ["s", "second"]);
    }

    #[tokio::test]
    async fn overflow_survives_before_projection_cleanup() {
        let q = Cleanup::default();
        for i in 0..2048 {
            assert!(q.add(job(i)));
            assert!(q.add(job(i)));
        }
        assert!(!q.add(job(2048)));
        let (batch, deferred) = q.snapshot();
        assert_eq!((batch.len(), deferred.len()), (1024, 1024));
        let db = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await
            .unwrap();
        crate::store::create_personal_for_test(&mut db.acquire().await.unwrap()).await;
        q.flush(&db).await.unwrap();
        let count: i64 =
            sqlx::query_scalar("SELECT count(*) FROM thread_deletions WHERE pending=1")
                .fetch_one(&db)
                .await
                .unwrap();
        assert_eq!(count, 2048);
        q.finish(&batch, &deferred);
        let (active, rest) = q.snapshot();
        assert_eq!(active.len(), 1024);
        assert!(rest.is_empty());
    }
}
