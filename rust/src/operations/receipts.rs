//! An exact receipt remains an owner-only operation when the target is
//! offline. A missing native principal never grants access to a thread.
use super::*;
use std::time::Duration;

const IDENTITY: Fault = Fault(
    StatusCode::CONFLICT,
    "NATIVE_IDENTITY_UNAVAILABLE",
    "暂时无法核验原生账号，请恢复连接并核对账号。",
);

pub(super) struct Scope {
    pub target: targets::Target,
    entry: Option<Arc<Live>>,
    verified: bool,
}

impl Scope {
    pub async fn read(app: &App, user: &User, target: &str) -> Api<Self> {
        let target = targets::get(app, user, target).await?;
        target.binding.check(&app.cfg, &user.id)?;
        let entry = app.hub.current(&target)?;
        app.journal.reconcile(app, Some(&target.id)).await?;
        let verified = if let Some(l) = &entry {
            matches!(
                tokio::time::timeout(Duration::from_secs(5), l.identity()).await,
                Ok(Ok(()))
            )
        } else {
            false
        };
        let scope = Self {
            target,
            entry,
            verified,
        };
        scope.current(app)?;
        Ok(scope)
    }

    pub(super) fn current(&self, app: &App) -> Api<()> {
        let now = app.hub.current(&self.target)?;
        let same = match (&self.entry, now) {
            (Some(previous), Some(current)) => Arc::ptr_eq(previous, &current),
            (None, None) => true,
            _ => false,
        };
        if !same || app.stop.is_cancelled() {
            return Err(STALE);
        }
        Ok(())
    }

    pub async fn authorize(&self, db: &mut SqliteConnection, app: &App, user: &User) -> Api<()> {
        let t = targets::lookup(db, user, &self.target.id).await?;
        if !t.matches(&self.target) || t.manually_offline() != self.target.manually_offline() {
            return Err(STALE);
        }
        t.binding.check(&app.cfg, &user.id)?;
        self.current(app)
    }

    pub fn live(&self) -> Api<&Arc<Live>> {
        self.entry
            .as_ref()
            .filter(|_| self.verified)
            .ok_or(IDENTITY)
    }

    pub(super) fn account(&self) -> Option<&str> {
        self.live().ok().map(|entry| entry.operation_scope.as_str())
    }

    pub(super) fn epoch(&self) -> Option<&str> {
        self.entry.as_ref().map(|entry| entry.epoch.as_str())
    }

    pub fn includes(&self, row: &SqliteRow) -> bool {
        self.live()
            .is_ok_and(|l| row.get::<Option<&str>, _>("account_scope") == Some(&l.operation_scope))
    }

    fn legacy(row: &SqliteRow) -> bool {
        row.get::<Option<&str>, _>("account_scope").is_none()
            && row.get::<Option<&str>, _>("origin_epoch").is_none()
    }

    fn connection_only(row: &SqliteRow) -> bool {
        row.get::<Option<&str>, _>("account_scope")
            .is_some_and(|s| s.starts_with("connection:"))
    }

    fn visible(&self, row: &SqliteRow) -> bool {
        self.includes(row)
            || (row.get::<&str, _>("state") == "unknown"
                && !matches!(row.get::<&str, _>("action"), "plan_tool" | "plan_release")
                && (Self::connection_only(row)
                    || self.entry.is_none()
                    || (!self.verified && Self::legacy(row))))
    }

    pub async fn lookup(
        &self,
        db: &mut SqliteConnection,
        user: &User,
        operation: &str,
    ) -> Api<Option<SqliteRow>> {
        let row =
            sqlx::query("SELECT * FROM central_operations WHERE target_id=? AND operation_id=?")
                .bind(&self.target.id)
                .bind(operation)
                .fetch_optional(db)
                .await?;
        if let Some(r) = &row
            && (r.get::<&str, _>("workspace_id") != user.workspace
                || r.get::<&str, _>("user_id") != user.id
                || !self.visible(r))
        {
            return Err(MISSING);
        }
        Ok(row)
    }

    pub async fn record(app: &App, user: &User, target: &str, op: &str) -> Api<Value> {
        let scope = Self::read(app, user, target).await?;
        let mut db = app.store.db.begin().await?;
        scope.authorize(&mut db, app, user).await?;
        let row = scope.lookup(&mut db, user, op).await?.ok_or(MISSING)?;
        db.commit().await?;
        scope.current(app)?;
        let mut result = view(&row);
        if !scope.includes(&row) {
            result["threadId"] = Value::Null;
        } else {
            result["deleteBlock"] = app.journal.delete_blocks.view(&row);
        }
        Ok(result)
    }
}

pub(super) async fn operation(
    State(app): State<App>,
    user: User,
    Path((target, op)): Path<(String, String)>,
) -> Api {
    let op = uuid::Uuid::parse_str(&op).map_err(|_| crate::web::INVALID_BODY)?;
    Ok(Json(
        Scope::record(&app, &user, &target, &op.to_string()).await?,
    ))
}

pub(super) async fn review(
    State(app): State<App>,
    user: User,
    Path((target, op)): Path<(String, String)>,
) -> Api {
    let op = uuid::Uuid::parse_str(&op).map_err(|_| crate::web::INVALID_BODY)?;
    let scope = Scope::read(&app, &user, &target).await?;
    let operation = op.to_string();
    let actor = user.clone();
    let state = app.clone();
    app.writer.run(move |db| Box::pin(async move {
        scope.authorize(db,&state,&actor).await?;
        let row=scope.lookup(db,&actor,&operation).await?.ok_or(MISSING)?;
        if !scope.includes(&row) && !Scope::connection_only(&row) && !Scope::legacy(&row) {
            return Err(MISSING);
        }
        if row.get::<&str,_>("state")!="unknown" {
            return Err(Fault(StatusCode::CONFLICT,"WRITE_REJECTED","操作记录已变化，请刷新核对。"));
        }
        if row.get::<Option<f64>,_>("reviewed_at").is_none() {
            let time=now();
            let changed=sqlx::query("UPDATE central_operations SET reviewed_at=?
              WHERE target_id=? AND operation_id=? AND state='unknown' AND reviewed_at IS NULL")
                .bind(time).bind(&scope.target.id).bind(&operation).execute(&mut *db).await?;
            if changed.rows_affected()!=1 { return Err(STALE); }
            sqlx::query("INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at,operation_id)
                VALUES(?,?,'operation.review',?,'success',?,?)")
                .bind(&actor.id).bind(&actor.device).bind(&scope.target.id).bind(time).bind(operation)
                .execute(db).await?;
        }
        Ok(())
    })).await?;
    Ok(Json(
        Scope::record(&app, &user, &target, &op.to_string()).await?,
    ))
}
