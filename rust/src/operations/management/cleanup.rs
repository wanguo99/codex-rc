//! Coalesce the delete reply and notification after removing local state.
//! Only a verified account has persistent thread preferences. Never call the
//! native service to complete interrupted storage work.
use super::*;
struct Owner {
    target: String,
    workspace: String,
    user: String,
    scope: String,
    epoch: String,
}

pub(crate) fn subscribe(app: &App, l: &Arc<Live>) {
    let Some(scope) = l.scope.clone() else { return };
    let owner = Owner {
        target: l.target.id.clone(),
        workspace: l.target.workspace.clone(),
        user: l.target.owner.clone(),
        scope,
        epoch: l.epoch.clone(),
    };
    let (send, mut queue) = tokio::sync::mpsc::channel::<String>(1024);
    let Ok(mut book) = l.book() else { return };
    book.cleanup = Some(send);
    drop(book);
    let weak = Arc::downgrade(l);
    let allowed = l.thread_scope.clone();
    let closed = l.closed.clone();
    let state = app.clone();
    app.tasks.settlements.spawn(async move {
        loop {
            let next = tokio::select! {
              biased;
              _=closed.cancelled()=>{queue.close();queue.recv().await},
              _=state.stop.cancelled()=>{queue.close();queue.recv().await},
              value=queue.recv()=>value
            };
            let Some(id) = next else { return };
            if !allowed.allows(&id) {
                continue;
            }
            match owner.clean(&state, &id).await {
                Ok(true) => {
                    if let Some(l) = weak.upgrade()
                        && l.usable()
                        && let Ok(mut book) = l.book()
                    {
                        book.preferences += 1;
                        l.wake();
                    }
                }
                Ok(false) => (),
                Err(_) => eprintln!("Thread preference cleanup failed"),
            }
        }
    });
}
impl Owner {
    async fn clean(&self, app: &App, id: &str) -> Api<bool> {
        let mut local = app.store.personal.begin_with("BEGIN IMMEDIATE").await?;
        sqlx::query("INSERT INTO thread_deletions(target,scope,thread,workspace,user,epoch,pending) VALUES(?,?,?,?,?,?,1)
      ON CONFLICT(target,scope,thread) DO UPDATE SET pending=1,epoch=excluded.epoch")
      .bind(&self.target).bind(&self.scope).bind(id).bind(&self.workspace).bind(&self.user).bind(&self.epoch).execute(&mut *local).await?;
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
            let mut data: Value = serde_json::from_str(&raw).map_err(|_| INTERNAL)?;
            for field in ["pins", "manualOrder"] {
                if let Some(list) = data.get_mut(field).and_then(Value::as_array_mut) {
                    let n = list.len();
                    list.retain(|v| v != id);
                    changed |= list.len() != n;
                }
            }
            for field in ["seen", "manualRanks"] {
                if let Some(map) = data.get_mut(field).and_then(Value::as_object_mut) {
                    changed |= map.remove(id).is_some();
                }
            }
            if changed {
                sqlx::query("UPDATE central_preferences SET revision=revision+1,data=? WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?")
        .bind(data.to_string()).bind(&self.target).bind(&self.workspace).bind(&self.user).bind(&self.scope).execute(&mut *db).await?;
            }
        }
        changed |=sqlx::query("DELETE FROM central_push_mutes WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=? AND thread_id=?")
     .bind(&self.target).bind(&self.workspace).bind(&self.user).bind(&self.scope).bind(id).execute(&mut *db).await?.rows_affected()>0;
        db.commit().await?;
        sqlx::query("UPDATE thread_deletions SET pending=0 WHERE target=? AND scope=? AND thread=? AND epoch=?")
     .bind(&self.target).bind(&self.scope).bind(id).bind(&self.epoch).execute(&app.store.personal).await?;
        Ok(changed)
    }
}
