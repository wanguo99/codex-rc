//! One receipt per target/operation. Commit before dispatch and never replay
//! a write after a timeout, crash or an ambiguous transport failure.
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
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, sqlite::SqliteRow};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};

const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "OPERATION_ID_CONFLICT",
    "操作编号已使用，请核对原操作。",
);

fn view(row: &SqliteRow) -> Value {
    let thread: String = row.get("thread_id");
    json!({"targetId":row.get::<String,_>("target_id"),"operationId":row.get::<String,_>("operation_id"),
        "action":row.get::<String,_>("action"),"state":row.get::<String,_>("state"),
        "threadId":if thread.is_empty(){None}else{Some(thread)},"reviewed":row.get::<Option<f64>,_>("reviewed_at").is_some(),
        "updatedAt":row.get::<f64,_>("updated_at")})
}

fn same_account(row: &SqliteRow, l: &Live) -> bool {
    let scope: Option<String> = row.get("account_scope");
    scope.as_deref() == Some(&l.operation_scope)
}

async fn lookup(app: &App, user: &User, l: &Live, op: &str) -> Api<Option<SqliteRow>> {
    let row=sqlx::query("SELECT * FROM central_operations WHERE target_id=? AND workspace_id=? AND user_id=? AND operation_id=?")
        .bind(&l.target.id).bind(&user.workspace).bind(&user.id).bind(op).fetch_optional(&app.store.db).await?;
    Ok(row.filter(|r| same_account(r, l)))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Message {
    text: String,
    expected_turn_id: Option<String>,
    input_version: Option<String>,
    #[serde(default)]
    follow_current: bool,
    #[serde(default)]
    images: Vec<Value>,
    #[serde(default)]
    files: Vec<Value>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Answer {
    #[serde(default)]
    dismiss: bool,
    choice: Option<String>,
    #[serde(default)]
    answers: Value,
    context_version: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Create {
    cwd: String,
    directory_token: Option<String>,
}

enum Write {
    Message(Message),
    Answer(String, Answer),
    Resume,
    Create(Create),
}
struct Intent {
    op: String,
    action: &'static str,
    thread: String,
    fingerprint: String,
    write: Write,
}

impl Intent {
    async fn claim(&self, app: &App, user: &User, l: &Live, request: Option<&str>) -> Api<()> {
        l.identity().await?;
        l.check(app, user).await?;
        let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let t = targets::lookup(&mut db, user, &l.target.id).await?;
        if !l.matches(&t) || t.manually_offline() || !l.usable() {
            return Err(STALE);
        }
        let time = now();
        let result=sqlx::query("INSERT OR IGNORE INTO central_operations
            (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,created_at,updated_at,account_scope,actor_device,origin_epoch)
            VALUES(?,?,?,?,?,?,?,'submitting',?,?,?,?,?)")
            .bind(&t.id).bind(&user.workspace).bind(&user.id).bind(&self.op).bind(&self.thread).bind(self.action)
            .bind(&self.fingerprint).bind(time).bind(time).bind(&l.operation_scope).bind(&user.device).bind(&l.epoch).execute(&mut *db).await?;
        if result.rows_affected() != 1 {
            return Err(CONFLICT);
        }
        if let Some(request) = request {
            let result=sqlx::query("INSERT OR IGNORE INTO native_interaction_claims(fingerprint,origin,operation_id,created_at)
                VALUES(?,'central',?,?)").bind(request).bind(&self.op).bind(time).execute(&mut *db).await?;
            if result.rows_affected() != 1 {
                return Err(STALE);
            }
        }
        db.commit().await?;
        Ok(())
    }

    async fn run(&self, app: &App, user: &User, l: &Arc<Live>) -> Api<Value> {
        let _serial = l.serial.lock().await;
        l.check(app, user).await?;
        if let Some(row) = lookup(app, user, l, &self.op).await? {
            l.identity().await?;
            if row.get::<String, _>("fingerprint") != self.fingerprint {
                return Err(CONFLICT);
            }
            return Ok(view(&row));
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
                let text = form.text.trim();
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
                self.claim(app, user, l, None).await?;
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
                self.claim(app, user, l, Some(&claim)).await?;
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
                self.claim(app, user, l, None).await?;
                catalog::attach(l, &thread, &meta, dispatch.plain()).await
            }
            Write::Create(form) => {
                l.identity().await?;
                let cwd =
                    directories::selected(app, user, l, &form.cwd, form.directory_token.as_deref())
                        .await?;
                self.claim(app, user, l, None).await?;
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
        Ok(view(&lookup(app, user, l, &self.op).await?.ok_or(MISSING)?))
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

async fn submit(
    app: App,
    user: User,
    target: String,
    thread: String,
    action: &'static str,
    key: Option<String>,
    mut body: Value,
) -> Api {
    if action == "interaction"
        && body.is_object()
        && !body["contextVersion"].as_str().is_some_and(|value| {
            value.len() == 64
                && value
                    .bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        })
    {
        return Err(crate::web::Fault(
            axum::http::StatusCode::UNPROCESSABLE_ENTITY,
            "INTERACTION_VERSION_REQUIRED",
            "缺少有效的交互版本，请刷新后重新选择。",
        ));
    }
    let op = body["operationId"]
        .as_str()
        .and_then(|s| uuid::Uuid::parse_str(s).ok())
        .ok_or(BAD)?
        .to_string();
    let epoch = body["connectionEpoch"].as_str().ok_or(BAD)?;
    let l = live(&app, &user, &target, Some(epoch)).await?;
    app.limits
        .take(format!("write:{}:{}", user.id, target), 90, 60)?;
    let fingerprint = app.store.keys.digest(
        "operation",
        &json!([
            user.workspace,
            user.id,
            user.device,
            target,
            action,
            thread,
            key,
            body
        ])
        .to_string(),
    );
    let fields = body.as_object_mut().ok_or(BAD)?;
    fields.remove("connectionEpoch");
    fields.remove("operationId");
    let write = match action {
        "message" if fields.contains_key("expectedTurnId") => {
            let message: Message =
                serde_json::from_value(body).map_err(|_| crate::web::INVALID_BODY)?;
            let chars = message.text.trim().chars().count();
            if chars > 64000 || (chars == 0 && message.images.is_empty()) {
                return Err(crate::web::INVALID_BODY);
            }
            let limits = &app.cfg.message_limits;
            if chars > limits.message_chars
                || message.files.len() > limits.file_count
                || message.images.len() > limits.image_count
            {
                return Err(Fault(
                    StatusCode::UNPROCESSABLE_ENTITY,
                    "HTTP_422",
                    "消息或附件超过当前服务限制。",
                ));
            }
            Write::Message(message)
        }
        "interaction" => Write::Answer(
            key.ok_or(BAD)?,
            serde_json::from_value(body).map_err(|_| BAD)?,
        ),
        "create" => Write::Create(serde_json::from_value(body).map_err(|_| BAD)?),
        "resume" if fields.is_empty() => Write::Resume,
        _ => return Err(BAD),
    };
    let intent = Intent {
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
    Json(body): Json<Value>,
) -> Api {
    submit(app, user, target, thread, "message", None, body).await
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
    Ok(Json(view(
        &lookup(&app, &user, &l, &op.to_string())
            .await?
            .ok_or(MISSING)?,
    )))
}
async fn review(
    State(app): State<App>,
    user: User,
    Path((target, op)): Path<(String, uuid::Uuid)>,
) -> Api {
    let l = live(&app, &user, &target, None).await?;
    l.identity().await?;
    let op = op.to_string();
    let row = lookup(&app, &user, &l, &op).await?.ok_or(MISSING)?;
    if row.get::<String, _>("state") != "unknown" {
        return Err(STALE);
    }
    sqlx::query("UPDATE central_operations SET reviewed_at=? WHERE target_id=? AND user_id=? AND workspace_id=? AND operation_id=? AND state='unknown'")
        .bind(now()).bind(&target).bind(&user.id).bind(&user.workspace).bind(&op).execute(&app.store.db).await?;
    Ok(Json(view(
        &lookup(&app, &user, &l, &op).await?.ok_or(MISSING)?,
    )))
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
