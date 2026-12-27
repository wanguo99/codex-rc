//! One receipt per target/operation. Commit before dispatch and never replay
//! a write after a timeout, crash or an ambiguous transport failure.
mod limits;

use crate::{
    auth::User,
    catalog,
    connections::{Live, live},
    directories,
    rpc::{self, Guard},
    sessions::{self, Thread, ident},
    store::now,
    targets,
    web::{Api, App, BAD, Fault, INTERNAL, MISSING, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
    routing::{get, post},
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};

const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "OPERATION_ID_CONFLICT",
    "操作 ID 对应的内容已变化。",
);

fn view(row: &SqliteRow) -> Value {
    let thread: String = row.get("thread_id");
    json!({"targetId":row.get::<String,_>("target_id"),"operationId":row.get::<String,_>("operation_id"),
        "action":row.get::<String,_>("action"),"state":row.get::<String,_>("state"),
        "threadId":if thread.is_empty(){None}else{Some(thread)},"reviewed":row.get::<Option<f64>,_>("reviewed_at").is_some(),
        "updatedAt":row.get::<f64,_>("updated_at")})
}

fn require_owner(row: &SqliteRow, user: &User, l: &Live) -> Api<()> {
    if row.get::<&str, _>("workspace_id") != user.workspace
        || row.get::<&str, _>("user_id") != user.id
        || row.get::<Option<&str>, _>("account_scope") != Some(&l.operation_scope)
    {
        return Err(MISSING);
    }
    Ok(())
}

async fn lookup(
    db: &mut SqliteConnection,
    user: &User,
    l: &Live,
    op: &str,
) -> Api<Option<SqliteRow>> {
    // A hidden row must not fall through to a new dispatch or reveal its
    // existence through the unique constraint at claim time.
    let row = sqlx::query("SELECT * FROM central_operations WHERE target_id=? AND operation_id=?")
        .bind(&l.target.id)
        .bind(op)
        .fetch_optional(db)
        .await?;
    if let Some(row) = &row {
        require_owner(row, user, l)?;
    }
    Ok(row)
}

async fn receipt(app: &App, user: &User, l: &Live, op: &str) -> Api<SqliteRow> {
    lookup(&mut *app.store.db.acquire().await?, user, l, op)
        .await?
        .ok_or(MISSING)
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Message {
    text: String,
    expected_turn_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    input_version: Option<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    follow_current: bool,
    #[serde(default)]
    images: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    files: Vec<limits::TextAttachment>,
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Answer {
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    dismiss: bool,
    choice: Option<String>,
    #[serde(default)]
    answers: Value,
    context_version: String,
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Create {
    cwd: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    directory_token: Option<String>,
}

enum Write {
    Message(Message),
    Answer(String, Answer),
    Resume,
    Create(Create),
}

impl Write {
    fn normalized(&self, op: &str, epoch: &str) -> Value {
        let mut body = match self {
            Self::Message(message) => json!(message),
            Self::Answer(_, answer) => json!(answer),
            Self::Create(create) => json!(create),
            Self::Resume => json!({}),
        };
        body["operationId"] = json!(op);
        body["connectionEpoch"] = json!(epoch);
        body
    }
}

struct Intent {
    epoch: String,
    original: Value,
    op: String,
    action: &'static str,
    thread: String,
    fingerprint: String,
    write: Write,
}

impl Intent {
    async fn existing(
        &self,
        db: &mut SqliteConnection,
        app: &App,
        user: &User,
        l: &Live,
    ) -> Api<Option<Value>> {
        // A batch can reserve both its own ID and member IDs before any
        // operation exists. A single write may never consume that reservation.
        let reserved = sqlx::query(
            "SELECT b.workspace_id,b.user_id,b.account_scope FROM central_batch_members m
             JOIN central_batches b USING(target_id,batch_id) WHERE m.target_id=?1 AND m.operation_id=?2
             UNION ALL SELECT workspace_id,user_id,account_scope FROM central_batches
             WHERE target_id=?1 AND batch_id=?2 LIMIT 1")
             .bind(&l.target.id).bind(&self.op).fetch_optional(&mut *db).await?;
        if let Some(row) = reserved {
            require_owner(&row, user, l)?;
            return Err(Fault(
                CONFLICT.0,
                CONFLICT.1,
                "此标识已由批次保留，请核对原批次。",
            ));
        }
        let Some(row) = lookup(db, user, l, &self.op).await? else {
            return Ok(None);
        };
        let saved: &str = row.get("fingerprint");
        if saved != self.fingerprint {
            // Older Rust receipts signed the exact submitted JSON and the
            // initiating device. Use only the already-authorized row's actor
            // for that comparison. Never rebind, migrate or re-send a write.
            let device = row.get::<Option<&str>, _>("actor_device").ok_or(CONFLICT)?;
            let key = match &self.write {
                Write::Answer(key, _) => Some(key),
                _ => None,
            };
            let legacy = json!([
                user.workspace,
                user.id,
                device,
                l.target.id,
                self.action,
                self.thread,
                key,
                self.original
            ]);
            if app.store.keys.digest("operation", &legacy.to_string()) != saved {
                return Err(CONFLICT);
            }
        }
        Ok(Some(view(&row)))
    }

    async fn claim(
        &self,
        app: &App,
        user: &User,
        l: &Live,
        request: Option<&str>,
    ) -> Api<Option<Value>> {
        l.identity().await?;
        l.check(app, user).await?;
        let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let t = targets::lookup(&mut db, user, &l.target.id).await?;
        if !l.matches(&t) || t.manually_offline() || !l.usable() {
            return Err(STALE);
        }
        if let Some(view) = self.existing(&mut db, app, user, l).await? {
            return Ok(Some(view));
        }
        let time = now();
        sqlx::query("INSERT INTO central_operations
            (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,account_scope,actor_device,origin_epoch)
            VALUES(?,?,?,?,?,?,?,'submitting',?,?,?,?,?)")
            .bind(&t.id).bind(&user.workspace).bind(&user.id).bind(&self.op).bind(&self.thread).bind(self.action)
            .bind(&self.fingerprint).bind(time).bind(time).bind(&l.operation_scope).bind(&user.device).bind(&l.epoch).execute(&mut *db).await?;
        if let Some(request) = request {
            let result=sqlx::query("INSERT OR IGNORE INTO native_interaction_claims(fingerprint,origin,operation_id,created_at)
                VALUES(?,'central',?,?)").bind(request).bind(&self.op).bind(time).execute(&mut *db).await?;
            if result.rows_affected() != 1 {
                return Err(STALE);
            }
        }
        db.commit().await?;
        Ok(None)
    }

    async fn run(&self, app: &App, user: &User, l: &Arc<Live>) -> Api<Value> {
        let _serial = l.serial.lock().await;
        l.check(app, user).await?;
        let existing = self
            .existing(&mut *app.store.db.acquire().await?, app, user, l)
            .await;
        if !matches!(existing, Ok(None)) {
            l.identity().await?;
            l.check(app, user).await?;
            return existing?.ok_or(MISSING);
        }
        // The epoch and device-bound input are admission checks for new
        // writes. An identical, authorized retry only reads the receipt.
        if self.epoch != l.epoch {
            return Err(STALE);
        }
        let mut thread = self.thread.clone();
        let mut waiting = false;
        let sent = Arc::new(AtomicBool::new(false));
        let dispatch = Dispatch {
            l: l.clone(),
            op: self.op.clone(),
            thread: thread.clone(),
            sent: sent.clone(),
        };
        let result = match &self.write {
            Write::Message(form) => {
                let text = &form.text;
                if !form.files.is_empty() || !form.images.is_empty() || form.follow_current {
                    return Err(crate::stubs::UNAVAILABLE);
                }
                catalog::review(l, &thread).await?;
                if !catalog::loaded(l).await?.contains(&thread) {
                    return Err(STALE);
                }
                let meta = catalog::read(l, &thread).await?;
                let version = {
                    let book = l.book()?;
                    let t = book.threads.get(&thread).ok_or(MISSING)?;
                    if !t.can_input()
                        || t.active != form.expected_turn_id
                        || meta["canAcceptDirectInput"] == false
                        || meta["status"] != t.meta["status"]
                        || form
                            .input_version
                            .as_ref()
                            .is_some_and(|v| &crate::tokens::input_version(app, user, l, t) != v)
                    {
                        return Err(STALE);
                    }
                    t.version
                };
                let (method, mut args) = (
                    "turn/start",
                    json!({"threadId":thread,"input":[{"type":"text","text":text}],"clientUserMessageId":self.op}),
                );
                let method = if let Some(id) = &form.expected_turn_id {
                    args["expectedTurnId"] = json!(id);
                    "turn/steer"
                } else {
                    method
                };
                if let Some(view) = self.claim(app, user, l, None).await? {
                    return Ok(view);
                }
                let response = l
                    .rpc
                    .guarded(method, args, Some(dispatch.message(version)))
                    .await;
                message_result(l, &thread, form.expected_turn_id.as_deref(), response)
            }
            Write::Answer(key, form) => {
                if form.dismiss {
                    return Err(crate::stubs::UNAVAILABLE);
                }
                catalog::review(l, &thread).await?;
                if !catalog::loaded(l).await?.contains(&thread) {
                    return Err(STALE);
                }
                let meta = catalog::read(l, &thread).await?;
                if meta["status"]["type"] != "active" {
                    return Err(STALE);
                }
                let (id, result, claim) = {
                    let book = l.book()?;
                    let t = book
                        .threads
                        .get(&thread)
                        .filter(|t| t.attached)
                        .ok_or(STALE)?;
                    let req = t.pending.get(key).ok_or(STALE)?;
                    if t.active
                        .as_deref()
                        .is_none_or(|active| req.params["turnId"] != active)
                    {
                        return Err(STALE);
                    }
                    let v = t.context(req);
                    let answer = req.reply(
                        &v,
                        &form.context_version,
                        form.choice.as_deref(),
                        &form.answers,
                    )?;
                    let b = &l.target.binding;
                    // Two authorized Web owners can see the same native request. The
                    // native turn/item identity, not the client-local RPC id, wins.
                    let fingerprint = app.store.keys.digest(
                        "native-interaction",
                        &json!([
                            b.pin.key,
                            b.login,
                            b.persisted_socket(),
                            thread,
                            req.method,
                            req.params["turnId"],
                            req.params["itemId"],
                            req.params["approvalId"]
                        ])
                        .to_string(),
                    );
                    (req.raw_id.clone(), answer, fingerprint)
                };
                if let Some(view) = self.claim(app, user, l, Some(&claim)).await? {
                    return Ok(view);
                }
                waiting = true;
                l.rpc
                    .reply(
                        id,
                        result,
                        dispatch.answer(key.clone(), form.context_version.clone()),
                    )
                    .await
            }
            Write::Resume => {
                let meta = catalog::review(l, &thread).await?;
                if l.book()?.threads.contains_key(&thread)
                    || catalog::loaded(l).await?.contains(&thread)
                {
                    return Err(STALE);
                }
                if let Some(view) = self.claim(app, user, l, None).await? {
                    return Ok(view);
                }
                catalog::attach(l, &thread, &meta, dispatch.plain()).await
            }
            Write::Create(form) => {
                l.identity().await?;
                let cwd =
                    directories::selected(app, user, l, &form.cwd, form.directory_token.as_deref())
                        .await?;
                if let Some(view) = self.claim(app, user, l, None).await? {
                    return Ok(view);
                }
                let result = l
                    .rpc
                    .guarded("thread/start", json!({"cwd":cwd}), Some(dispatch.plain()))
                    .await;
                match result {
                    Ok(response) => match created(l, &response["thread"], &cwd) {
                        Ok(id) => {
                            thread = id;
                            Ok(())
                        }
                        Err(e) => Err(e),
                    },
                    Err(e) => Err(e),
                }
            }
        };
        let state = match result {
            Ok(()) if waiting => "awaiting_confirmation",
            Ok(()) => "confirmed",
            Err(_) if !sent.load(Ordering::Acquire) => "rejected",
            Err(_) => "unknown",
        };
        sqlx::query("UPDATE central_operations SET state=?,updated_at=?,thread_id=? WHERE target_id=? AND operation_id=?
            AND user_id=? AND workspace_id=? AND origin_epoch=? AND state='submitting'")
            .bind(state).bind(now()).bind(&thread).bind(&l.target.id).bind(&self.op).bind(&user.id).bind(&user.workspace)
            .bind(&l.epoch).execute(&app.store.db).await?;
        l.book()?.changed();
        l.wake();
        user.recheck(app).await?;
        Ok(view(&receipt(app, user, l, &self.op).await?))
    }
}

struct Dispatch {
    l: Arc<Live>,
    op: String,
    thread: String,
    sent: Arc<AtomicBool>,
}
impl Dispatch {
    fn mark(&self) -> Api<()> {
        if !self.l.usable() {
            return Err(STALE);
        }
        self.sent.store(true, Ordering::Release);
        Ok(())
    }
    fn plain(self) -> Guard {
        Box::new(move || self.mark())
    }
    fn message(self, version: u64) -> Guard {
        Box::new(move || {
            let mut book = self.l.book()?;
            let t = book.threads.get_mut(&self.thread).ok_or(STALE)?;
            if t.version != version || !t.can_input() {
                return Err(STALE);
            }
            self.mark()?;
            t.dispatching = true;
            Ok(())
        })
    }
    fn answer(self, key: String, version: String) -> Guard {
        Box::new(move || {
            let mut book = self.l.book()?;
            let t = book.threads.get_mut(&self.thread).ok_or(STALE)?;
            let req = t.pending.get(&key).ok_or(STALE)?;
            if req.operation.is_some()
                || t.context(req)["contextVersion"] != version
                || t.active
                    .as_deref()
                    .is_none_or(|active| req.params["turnId"] != active)
            {
                return Err(STALE);
            }
            self.mark()?;
            t.pending.get_mut(&key).ok_or(STALE)?.operation = Some(self.op.clone());
            book.changed();
            self.l.wake();
            Ok(())
        })
    }
}

fn message_result(l: &Live, id: &str, expected: Option<&str>, response: Api<Value>) -> Api<()> {
    let mut book = l.book()?;
    let t = book.threads.get_mut(id).ok_or(STALE)?;
    let unchanged = std::mem::take(&mut t.dispatching);
    let response = response?;
    if let Some(turn) = expected {
        if response["turnId"] != turn {
            return Err(rpc::NATIVE);
        }
    } else {
        let turn = &response["turn"];
        ident(&turn["id"])?;
        if unchanged && turn["status"] == "inProgress" && t.active.is_none() {
            t.meta["status"] = json!({"type":"active","activeFlags":[]});
            t.seed(turn)?;
        }
    }
    t.version += 1;
    Ok(())
}

fn created(l: &Live, row: &Value, cwd: &str) -> Api<String> {
    let id = ident(&row["id"])?;
    if !sessions::valid(row, id) || row["cwd"] != cwd || row["status"]["type"] != "idle" {
        return Err(rpc::NATIVE);
    }
    let mut book = l.book()?;
    if book.threads.contains_key(id) {
        return Err(STALE);
    }
    let mut t = Thread::new(row);
    t.attached = true;
    t.created_here = true;
    book.threads.insert(id.into(), t);
    book.changed();
    Ok(id.to_owned())
}

fn valid_version(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
}

async fn submit(
    app: App,
    user: User,
    target: String,
    thread: String,
    action: &'static str,
    key: Option<String>,
    body: Value,
) -> Api {
    if action == "interaction"
        && body.is_object()
        && !body["contextVersion"].as_str().is_some_and(valid_version)
    {
        return Err(crate::web::Fault(
            axum::http::StatusCode::UNPROCESSABLE_ENTITY,
            "INTERACTION_VERSION_REQUIRED",
            "缺少有效的交互版本，请刷新后重新选择。",
        ));
    }
    let invalid = if action == "message" {
        crate::web::INVALID_BODY
    } else {
        BAD
    };
    let op = body["operationId"]
        .as_str()
        .and_then(|s| uuid::Uuid::parse_str(s).ok())
        .ok_or(invalid)?
        .to_string();
    let epoch = body["connectionEpoch"]
        .as_str()
        .filter(|s| (1..=128).contains(&s.chars().count()))
        .ok_or(invalid)?
        .to_owned();
    // A malformed or over-budget message is rejected before target lookup.
    // The authenticated user and the untouched wire body are still required
    // by the common authorization and legacy receipt checks below.
    let message = (action == "message")
        .then(|| Message::parse(&body, &app.cfg))
        .transpose()?;
    let l = live(&app, &user, &target, None).await?;
    app.limits
        .take(format!("write:{}:{}", user.id, target), 90, 60)?;
    // Older Rust request keys are opaque tokens. Normalize UUID keys
    // exactly as the reference interaction endpoint does.
    let key = key.map(|raw| {
        uuid::Uuid::parse_str(&raw)
            .map(|id| id.to_string())
            .unwrap_or(raw)
    });
    let write = if let Some(message) = message {
        Write::Message(message)
    } else {
        let mut fields = body.clone();
        let object = fields.as_object_mut().ok_or(BAD)?;
        object.remove("connectionEpoch");
        object.remove("operationId");
        match action {
            "interaction" => Write::Answer(
                key.ok_or(BAD)?,
                serde_json::from_value(fields).map_err(|_| BAD)?,
            ),
            "create" => Write::Create(serde_json::from_value(fields).map_err(|_| BAD)?),
            "resume" if object.is_empty() => Write::Resume,
            _ => return Err(BAD),
        }
    };
    let mut parts = vec![
        json!(user.workspace),
        json!(user.id),
        json!(target),
        json!(thread),
        json!(action),
        write.normalized(&op, &epoch),
    ];
    if let Write::Answer(key, _) = &write {
        parts.push(json!(key));
    }
    let fingerprint = app.store.keys.json_digest(&Value::Array(parts));
    let intent = Intent {
        epoch,
        original: body,
        op,
        action,
        thread,
        fingerprint,
        write,
    };
    // A browser closing the tab cannot cancel an admitted operation or make it replayable.
    tokio::spawn(async move { intent.run(&app, &user, &l).await.map(Json) })
        .await
        .map_err(|_| INTERNAL)?
}

async fn send(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Result<Json<Value>, axum::extract::rejection::JsonRejection>,
) -> Result<Json<Value>, crate::web::MessageFault> {
    let Json(body) = body.map_err(|error| {
        crate::web::MessageFault(if error.status() == StatusCode::PAYLOAD_TOO_LARGE {
            crate::web::TOO_LARGE
        } else {
            crate::web::INVALID_BODY
        })
    })?;
    submit(app, user, target, thread, "message", None, body)
        .await
        .map_err(crate::web::MessageFault)
}
async fn respond(
    State(app): State<App>,
    user: User,
    Path((target, thread, key)): Path<(String, String, String)>,
    Json(body): Json<Value>,
) -> Api {
    submit(app, user, target, thread, "interaction", Some(key), body).await
}
async fn resume(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    Json(body): Json<Value>,
) -> Api {
    submit(app, user, target, thread, "resume", None, body).await
}
async fn create(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(body): Json<Value>,
) -> Api {
    submit(app, user, target, String::new(), "create", None, body).await
}

pub fn resolved(
    pool: &sqlx::SqlitePool,
    target: &str,
    rows: Vec<(String, String)>,
    changes: &tokio::sync::watch::Sender<u64>,
) {
    if rows.is_empty() {
        return;
    }
    let (pool, target, changes) = (pool.clone(), target.to_owned(), changes.clone());
    tokio::spawn(async move {
        for (thread, op) in rows {
            let _=sqlx::query("UPDATE central_operations SET state='confirmed',updated_at=? WHERE target_id=? AND thread_id=?
                AND operation_id=? AND action='interaction' AND state IN ('submitting','awaiting_confirmation','unknown')")
                .bind(now()).bind(&target).bind(thread).bind(op).execute(&pool).await;
        }
        crate::connections::wake(&changes);
    });
}
async fn operation(
    State(app): State<App>,
    user: User,
    Path((target, op)): Path<(String, uuid::Uuid)>,
) -> Api {
    let l = live(&app, &user, &target, None).await?;
    l.identity().await?;
    l.check(&app, &user).await?;
    Ok(Json(view(
        &receipt(&app, &user, &l, &op.to_string()).await?,
    )))
}
async fn review(
    State(app): State<App>,
    user: User,
    Path((target, op)): Path<(String, uuid::Uuid)>,
) -> Api {
    let l = live(&app, &user, &target, None).await?;
    l.identity().await?;
    l.check(&app, &user).await?;
    let op = op.to_string();
    let row = receipt(&app, &user, &l, &op).await?;
    if row.get::<String, _>("state") != "unknown" {
        return Err(STALE);
    }
    sqlx::query("UPDATE central_operations SET reviewed_at=? WHERE target_id=? AND user_id=? AND workspace_id=? AND operation_id=? AND state='unknown'")
        .bind(now()).bind(&target).bind(&user.id).bind(&user.workspace).bind(&op).execute(&app.store.db).await?;
    Ok(Json(view(&receipt(&app, &user, &l, &op).await?)))
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct List {
    thread_id: Option<String>,
    state: Option<String>,
    limit: Option<i64>,
    cursor: Option<String>,
}
async fn list(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(form): Query<List>,
) -> Api {
    let l = live(&app, &user, &target, None).await?;
    l.identity().await?;
    l.check(&app, &user).await?;
    let limit = form.limit.unwrap_or(50);
    if !(1..=100).contains(&limit) {
        return Err(BAD);
    }
    let purpose = json!(["operations", form.thread_id, form.state, limit]);
    let offset = crate::tokens::read(&app, &user, &l, &purpose, form.cursor.as_deref())?
        .map(|n| n.parse::<i64>())
        .transpose()
        .map_err(|_| BAD)?
        .unwrap_or(0);
    let rows = sqlx::query(
        "SELECT * FROM central_operations WHERE target_id=? AND workspace_id=? AND user_id=?
        AND thread_id=coalesce(?,thread_id) AND state=coalesce(?,state)
        AND account_scope=?
        ORDER BY updated_at DESC,operation_id DESC LIMIT ? OFFSET ?",
    )
    .bind(target)
    .bind(&user.workspace)
    .bind(&user.id)
    .bind(&form.thread_id)
    .bind(&form.state)
    .bind(&l.operation_scope)
    .bind(limit + 1)
    .bind(offset)
    .fetch_all(&app.store.db)
    .await?;
    let cursor = crate::tokens::issue(
        &app,
        &user,
        &l,
        &purpose,
        (rows.len() > limit as usize).then(|| (limit + offset).to_string()),
    )?;
    Ok(Json(
        json!({"items":rows.iter().take(limit as usize).map(view).collect::<Vec<_>>(),"nextCursor":cursor}),
    ))
}
pub fn routes() -> Router<App> {
    Router::new()
        .route("/targets/{target}/threads", post(create))
        .route("/targets/{target}/threads/{id}/resume", post(resume))
        .route("/targets/{target}/threads/{id}/messages", post(send))
        .route(
            "/targets/{target}/threads/{id}/interactions/{key}/responses",
            post(respond),
        )
        .route("/targets/{target}/operations", get(list))
        .route("/targets/{target}/operations/{op}", get(operation))
        .route("/targets/{target}/operations/{op}/review", post(review))
        .route("/targets/{target}/operation-history", get(list))
}
