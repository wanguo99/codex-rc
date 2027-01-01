//! Reserve the ordered manifest before starting any native operation.
//! A member can consume its reservation only in its own admission transaction.
use super::*;
use crate::web::INVALID_BODY;
use std::{
    collections::HashSet,
    time::{Duration, Instant},
};
use uuid::Uuid;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Item {
    thread_id: String,
    operation_id: Uuid,
    #[serde(default)]
    archived: bool,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Manifest {
    batch_id: Uuid,
    connection_epoch: String,
    confirmed: bool,
    action: String,
    items: Vec<Item>,
}

#[derive(Clone)]
pub(super) struct Reservation {
    batch: String,
    executor: String,
    position: Option<usize>,
    manifest: String,
}

impl Reservation {
    pub(super) async fn admit(
        &self,
        db: &mut SqliteConnection,
        user: &User,
        scope: &Scope,
        intent: &Intent,
    ) -> Api<()> {
        let live = scope.live()?;
        let result = sqlx::query(
            "UPDATE central_batch_members SET decision='admitted',updated_at=?
            WHERE target_id=? AND batch_id=? AND thread_id=? AND operation_id=? AND fingerprint=?
            AND position=? AND decision='pending' AND EXISTS (
              SELECT 1 FROM central_batches b WHERE b.target_id=central_batch_members.target_id
              AND b.batch_id=central_batch_members.batch_id AND b.executor_id=?
              AND b.actor_device=? AND b.workspace_id=? AND b.user_id=? AND b.account_scope=?
              AND b.origin_epoch=? AND b.action=? AND b.fingerprint=?)",
        )
        .bind(now())
        .bind(&scope.target.id)
        .bind(&self.batch)
        .bind(&intent.thread)
        .bind(&intent.op)
        .bind(&intent.fingerprint)
        .bind(self.position.ok_or(STALE)? as i64)
        .bind(&self.executor)
        .bind(&user.device)
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(&live.operation_scope)
        .bind(&live.epoch)
        .bind(intent.action)
        .bind(&self.manifest)
        .execute(db)
        .await?;
        if result.rows_affected() != 1 {
            return Err(STALE);
        }
        Ok(())
    }

    async fn close(self, app: &App, target: &str, rejected: Option<String>) -> Api<()> {
        let id = target.to_owned();
        let failed = id.clone();
        let journal = app.journal.clone();
        let executor = self.executor.clone();
        app.writer.guarded(move|db|Box::pin(async move{
            sqlx::query(
                "UPDATE central_batch_members SET decision=CASE WHEN operation_id=? THEN 'rejected'
                ELSE 'skipped' END,updated_at=? WHERE target_id=? AND batch_id=? AND decision='pending'
                AND EXISTS(SELECT 1 FROM central_batches WHERE target_id=? AND batch_id=? AND executor_id=?)")
                .bind(rejected).bind(now()).bind(&id).bind(&self.batch).bind(&id).bind(&self.batch)
                .bind(self.executor).execute(db).await?;
            Ok(())
        }),move||journal.failed(&failed,Some(&executor))).await
    }
}

// SQLite column affinity does not guarantee a decodable receipt. Only a
// malformed value is hidden here. Query and transaction errors still propagate.
fn field<'r, T>(row: &'r SqliteRow, key: &str) -> Api<T>
where
    T: sqlx::Decode<'r, sqlx::Sqlite> + sqlx::Type<sqlx::Sqlite>,
{
    row.try_get(key).map_err(|_| MISSING)
}

fn owner(row: &SqliteRow, scope: &Scope, user: &User) -> Api<()> {
    if field::<&str>(row, "workspace_id")? != user.workspace
        || field::<&str>(row, "user_id")? != user.id
        || scope.account() != Some(field::<&str>(row, "account_scope")?)
    {
        return Err(MISSING);
    }
    Ok(())
}

struct Batch {
    batch: String,
    epoch: String,
    action: &'static str,
    fingerprint: String,
    members: Vec<Arc<Intent>>,
    reservation: Reservation,
}

impl Manifest {
    fn validate(&self) -> Api<&'static str> {
        let action = match self.action.as_str() {
            "archive" => "archive",
            "unarchive" => "unarchive",
            "delete" => "delete",
            _ => return Err(INVALID_BODY),
        };
        if !self.confirmed
            || !(1..=20).contains(&self.items.len())
            || !(1..=128).contains(&self.connection_epoch.chars().count())
        {
            return Err(INVALID_BODY);
        }
        let mut threads = HashSet::new();
        let mut ids = HashSet::from([self.batch_id]);
        for item in &self.items {
            if !(1..=128).contains(&item.thread_id.chars().count()) {
                return Err(INVALID_BODY);
            }
            if !threads.insert(&item.thread_id) || !ids.insert(item.operation_id) {
                return Err(Fault(
                    StatusCode::UNPROCESSABLE_ENTITY,
                    "WRITE_REJECTED",
                    "批量项目或操作 ID 重复。",
                ));
            }
            if action != "delete" && item.archived != (action == "unarchive") {
                return Err(Fault(
                    StatusCode::UNPROCESSABLE_ENTITY,
                    "WRITE_REJECTED",
                    "归档状态与批量操作不一致。",
                ));
            }
        }
        Ok(action)
    }

    fn prepare(self, app: &App, user: &User, target: &str, executor: String) -> Api<Batch> {
        let action = self.validate()?;
        let batch = self.batch_id.to_string();
        let digest = |thread: &str, action: &str, body| {
            fingerprint::compute(
                &app.store.keys,
                (&user.workspace, &user.id),
                target,
                thread,
                action,
                body,
                None,
            )
        };
        let fingerprint = digest("", "batch", json!(self))?;
        let reservation = Reservation {
            batch: batch.clone(),
            executor,
            manifest: fingerprint.clone(),
            position: None,
        };
        let epoch = self.connection_epoch;
        let mut members = Vec::new();
        for item in self.items {
            let op = item.operation_id.to_string();
            let thread = item.thread_id;
            let fields = if action == "delete" {
                json!({"confirmId":thread,"archived":item.archived})
            } else {
                json!({})
            };
            let form = management::parse(action, fields)?;
            form.confirm(&thread)?;
            let write = Write::Manage(form);
            let original = write.normalized(&op, &epoch);
            let fingerprint = digest(&thread, action, original.clone())?;
            members.push(Arc::new(Intent {
                launch: Default::default(),
                reservation: Some(Reservation {
                    position: Some(members.len()),
                    ..reservation.clone()
                }),
                op,
                action,
                thread,
                epoch: epoch.clone(),
                original,
                fingerprint,
                write,
            }));
        }
        Ok(Batch {
            batch,
            epoch,
            action,
            fingerprint,
            members,
            reservation,
        })
    }
}

impl Batch {
    async fn reserve(
        &self,
        db: &mut SqliteConnection,
        app: &App,
        user: &User,
        scope: &Scope,
    ) -> Api<bool> {
        scope.authorize(db, app, user).await?;
        let target = &scope.target.id;
        if let Some(row) =
            sqlx::query("SELECT * FROM central_batches WHERE target_id=? AND batch_id=?")
                .bind(target)
                .bind(&self.batch)
                .fetch_optional(&mut *db)
                .await?
        {
            owner(&row, scope, user)?;
            if field::<&str>(&row, "fingerprint")? != self.fingerprint {
                return Err(CONFLICT);
            }
            return Ok(false);
        }
        app.journal.ensure_healthy()?;
        for id in std::iter::once(&self.batch).chain(self.members.iter().map(|m| &m.op)) {
            if let Some(row)=sqlx::query(
                "SELECT workspace_id,user_id,account_scope FROM central_operations WHERE target_id=?1 AND operation_id=?2
                UNION ALL SELECT workspace_id,user_id,account_scope FROM central_batches WHERE target_id=?1 AND batch_id=?2
                UNION ALL SELECT workspace_id,user_id,account_scope FROM central_batch_members m
                JOIN central_batches b USING(target_id,batch_id) WHERE m.target_id=?1 AND m.operation_id=?2 LIMIT 1")
                .bind(target).bind(id).fetch_optional(&mut *db).await?{
                owner(&row,scope,user)?;
                return Err(CONFLICT);
            }
        }
        let live = scope.live()?;
        if live.epoch != self.epoch {
            return Err(Fault(
                STALE.0,
                STALE.1,
                "环境连接已变化，请刷新后重新操作。",
            ));
        }
        let count = self.members.len() as i64;
        admission::capacity(db, target, count).await?;
        let time = now();
        sqlx::query(
            "INSERT INTO central_batches(target_id,batch_id,workspace_id,user_id,actor_device,
            account_scope,origin_epoch,executor_id,action,fingerprint,item_count,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        )
        .bind(target)
        .bind(&self.batch)
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(&user.device)
        .bind(&live.operation_scope)
        .bind(&self.epoch)
        .bind(&self.reservation.executor)
        .bind(self.action)
        .bind(&self.fingerprint)
        .bind(count)
        .bind(time)
        .execute(&mut *db)
        .await?;
        for (i, member) in self.members.iter().enumerate() {
            sqlx::query(
                "INSERT INTO central_batch_members(target_id,batch_id,position,thread_id,
                operation_id,fingerprint,decision,updated_at) VALUES(?,?,?,?,?,?,'pending',?)",
            )
            .bind(target)
            .bind(&self.batch)
            .bind(i as i64)
            .bind(&member.thread)
            .bind(&member.op)
            .bind(&member.fingerprint)
            .bind(time)
            .execute(&mut *db)
            .await?;
        }
        Ok(true)
    }

    async fn run(self: Arc<Self>, app: &App, user: &User, target: &str) -> Submitted {
        app.journal.verify_storage(app).await?;
        let scope = Arc::new(Scope::read(app, user, target).await?);
        let wrong_epoch = scope.epoch().is_some_and(|e| e != self.epoch);
        let (batch, state, actor, original) =
            (self.clone(), app.clone(), user.clone(), scope.clone());
        let reserved = app
            .writer
            .run(move |db| {
                Box::pin(async move { batch.reserve(db, &state, &actor, &original).await })
            })
            .await
            .map_err(|e| WriteFault::admission(e, wrong_epoch))?;
        if reserved {
            let deadline = Instant::now() + Duration::from_secs(45);
            let mut rejected = None;
            let mut error = None;
            for intent in &self.members {
                if Instant::now() >= deadline {
                    break;
                }
                if let Err(e) = scope.current(app) {
                    error = Some(e);
                    break;
                }
                match intent.clone().run(app, user, target, None).await {
                    Ok(row) if matches!(row["state"].as_str(), Some("confirmed" | "rejected")) => {
                        continue;
                    }
                    Ok(_) => break,
                    Err(e) if e.blocked_member() => {
                        rejected = Some(intent.op.clone());
                        break;
                    }
                    Err(_) => {
                        error = Some(Fault(
                            StatusCode::CONFLICT,
                            "BATCH_UNVERIFIED",
                            "请按原批次 ID 核对结果。",
                        ));
                        break;
                    }
                }
            }
            self.reservation
                .clone()
                .close(app, target, rejected)
                .await?;
            if let Some(e) = error {
                return Err(e.into());
            }
            scope.current(app)?;
        }
        record(app, user, target, &self.batch)
            .await
            .map_err(Into::into)
    }
}

// The member/receipt join alone cannot detect whole members exchanged between
// positions. Rebuild the exact ordered intent, including unstarted siblings.
// Schema 25 stores delete's archived flag only in each member fingerprint.
fn check_manifest(
    app: &App,
    user: &User,
    target: &str,
    row: &SqliteRow,
    members: &[SqliteRow],
) -> Api<()> {
    let action: &str = field(row, "action")?;
    let epoch: &str = field(row, "origin_epoch")?;
    let mut items = Vec::with_capacity(members.len());
    for m in members {
        let thread: &str = field(m, "thread_id")?;
        let op: &str = field(m, "operation_id")?;
        let mut archived = action == "unarchive";
        if action == "delete" {
            let standard = fingerprint::compute(
                &app.store.keys,
                (&user.workspace, &user.id),
                target,
                thread,
                action,
                json!({"confirmId":thread,"archived":false,"operationId":op,"connectionEpoch":epoch}),
                None,
            )?;
            archived = standard != field::<&str>(m, "fingerprint")?;
        }
        items.push(Item {
            thread_id: thread.to_owned(),
            operation_id: Uuid::parse_str(op).map_err(|_| MISSING)?,
            archived,
        });
    }
    let original = Manifest {
        batch_id: Uuid::parse_str(field(row, "batch_id")?).map_err(|_| MISSING)?,
        connection_epoch: epoch.to_owned(),
        confirmed: true,
        action: action.to_owned(),
        items,
    }
    .prepare(app, user, target, field(row, "executor_id")?)
    .map_err(|_| MISSING)?;
    if original.fingerprint != field::<&str>(row, "fingerprint")? {
        return Err(MISSING);
    }
    for (intent, member) in original.members.iter().zip(members) {
        if intent.op != field::<&str>(member, "operation_id")?
            || intent.fingerprint != field::<&str>(member, "fingerprint")?
        {
            return Err(MISSING);
        }
    }
    Ok(())
}

fn verified_state(decision: &str, actual: Option<&str>, reviewed: Option<f64>) -> bool {
    if reviewed.is_some_and(|time| !time.is_finite() || actual != Some("unknown")) {
        return false;
    }
    match decision {
        "pending" | "rejected" | "skipped" => actual.is_none(),
        // Only interaction responses can await a later confirmation.
        "admitted" => matches!(
            actual,
            Some("submitting" | "confirmed" | "rejected" | "unknown")
        ),
        _ => false,
    }
}

async fn record(app: &App, user: &User, target: &str, id: &str) -> Api {
    let scope = Scope::read(app, user, target).await?;
    let mut db = app.store.db.begin().await?;
    scope.authorize(&mut db, app, user).await?;
    let row = sqlx::query("SELECT * FROM central_batches WHERE target_id=? AND batch_id=?")
        .bind(target)
        .bind(id)
        .fetch_optional(&mut *db)
        .await?
        .ok_or(MISSING)?;
    owner(&row, &scope, user)?;
    let action: &str = field(&row, "action")?;
    let epoch: &str = field(&row, "origin_epoch")?;
    // Another authorized device may inspect the batch, but every admitted
    // operation must belong to the device which reserved the manifest.
    let actor: &str = field(&row, "actor_device")?;
    let count: i64 = field(&row, "item_count")?;
    if actor.chars().all(crate::catalog::whitespace) || !(1..=20).contains(&count) {
        return Err(MISSING);
    }
    // A receipt for the same ID with a different binding invalidates the
    // batch even when the member claims it has never been admitted.
    let members = sqlx::query(
        "SELECT m.position,m.target_id,m.thread_id,m.operation_id,m.decision,m.fingerprint,
          o.action,o.state,o.reviewed_at,o.executor_id,o.updated_at,
          o.operation_id IS NULL OR (m.thread_id=o.thread_id AND m.fingerprint=o.fingerprint
          AND o.action=? AND o.user_id=? AND o.workspace_id=? AND o.account_scope=?
          AND o.origin_epoch=? AND o.actor_device IS ?) AS bound
          FROM central_batch_members m LEFT JOIN central_operations o
          ON m.target_id=o.target_id AND m.operation_id=o.operation_id
          WHERE m.target_id=? AND m.batch_id=? ORDER BY m.position LIMIT 21",
    )
    .bind(action)
    .bind(&user.id)
    .bind(&user.workspace)
    .bind(scope.account())
    .bind(epoch)
    .bind(actor)
    .bind(target)
    .bind(id)
    .fetch_all(&mut *db)
    .await?;
    if members.len() != count as usize {
        return Err(MISSING);
    }
    check_manifest(app, user, target, &row, &members)?;
    let mut items = Vec::new();
    for (position, m) in members.iter().enumerate() {
        let decision: &str = field(m, "decision")?;
        let actual: Option<&str> = field(m, "state")?;
        let reviewed: Option<f64> = field(m, "reviewed_at")?;
        // Preserve the unfiltered member count, including a stray row
        // that points to an operation belonging to another manifest.
        if !field::<bool>(m, "bound")?
            || field::<i64>(m, "position")? != position as i64
            || (actual.is_some() && !field::<f64>(m, "updated_at")?.is_finite())
            || !verified_state(decision, actual, reviewed)
        {
            return Err(MISSING);
        }
        field::<Option<&str>>(m, "executor_id")?;
        let block = if action == "delete" && actual == Some("rejected") {
            app.journal.delete_blocks.view(m)
        } else {
            Value::Null
        };
        items.push(json!({
            "operationId":field::<&str>(m, "operation_id")?,
            "threadId":field::<&str>(m, "thread_id")?,
            "state":actual.unwrap_or(decision),"reviewed":reviewed.is_some(),"deleteBlock":block
        }));
    }
    db.commit().await?;
    scope.current(app)?;
    Ok(Json(
        json!({"targetId":target,"batchId":id,"action":action,"epoch":epoch,"items":items}),
    ))
}

async fn post_batch(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    body: Body,
) -> Submitted {
    let Json(value) = body.map_err(|_| WriteFault::refused(INVALID_BODY))?;
    if value.is_object() && value.get("batchId").is_none() {
        return Err(WriteFault::refused(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "BATCH_ID_REQUIRED",
            "缺少批次 ID，请刷新页面后重新核对。",
        )));
    }
    let manifest: Manifest =
        serde_json::from_value(value).map_err(|_| WriteFault::refused(INVALID_BODY))?;
    manifest.validate().map_err(WriteFault::refused)?;
    app.tasks
        .requests
        .clone()
        .spawn(async move {
            let lease = app.journal.enter()?;
            let batch = manifest
                .prepare(&app, &user, &target, lease.id.clone())
                .map_err(WriteFault::refused)?;
            Arc::new(batch).run(&app, &user, &target).await
        })
        .await
        .map_err(|_| INTERNAL)?
}

async fn get_batch(
    State(app): State<App>,
    user: User,
    Path((target, batch)): Path<(String, String)>,
) -> Api {
    let id = Uuid::parse_str(&batch).map_err(|_| INVALID_BODY)?;
    record(&app, &user, &target, &id.to_string()).await
}

pub(super) fn routes() -> Router<App> {
    Router::new()
        .route("/targets/{target}/batch", post(post_batch))
        .route("/targets/{target}/batches/{batch_id}", get(get_batch))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_admission_and_its_receipt_must_agree() {
        assert!(verified_state("pending", None, None));
        assert!(verified_state("admitted", Some("confirmed"), None));
        assert!(verified_state("admitted", Some("unknown"), Some(1.0)));
        assert!(!verified_state("admitted", Some("unknown"), Some(f64::NAN)));
        assert!(!verified_state("admitted", None, None));
        assert!(!verified_state("admitted", Some("invalid"), None));
        assert!(!verified_state(
            "admitted",
            Some("awaiting_confirmation"),
            None
        ));
        assert!(!verified_state("admitted", Some("confirmed"), Some(1.0)));
        assert!(!verified_state("skipped", Some("confirmed"), None));
    }

    #[tokio::test]
    async fn unreadable_manifest_fields_are_hidden() {
        use sqlx::Connection;
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        let row = sqlx::query("SELECT 1.5 AS position, X'FF' AS fingerprint")
            .fetch_one(&mut db)
            .await
            .unwrap();
        assert_eq!(field::<i64>(&row, "position"), Err(MISSING));
        assert_eq!(field::<&str>(&row, "fingerprint"), Err(MISSING));
    }
}
