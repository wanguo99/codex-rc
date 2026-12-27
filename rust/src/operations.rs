//! One receipt per target/operation. Commit before dispatch and never replay
//! a write after a timeout, crash or an ambiguous transport failure.
mod admission;
mod fingerprint;
mod limits;
mod receipts;
mod writer;
pub(crate) use admission::Journal;
use receipts::{Scope, operation, review};
pub(crate) use writer::Writer;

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

impl Answer {
    fn parse(fields: Value) -> Api<Self> {
        use crate::web::INVALID_BODY;
        let form: Self = serde_json::from_value(fields).map_err(|_| INVALID_BODY)?;
        if !matches!(
            form.choice.as_deref(),
            None | Some("accept" | "acceptForSession" | "acceptAlways" | "decline" | "cancel")
        ) {
            return Err(INVALID_BODY);
        }
        if !form.answers.is_null() {
            let answers = form.answers.as_object().ok_or(INVALID_BODY)?;
            if answers.len() > 32
                || answers.iter().any(|(key, values)| {
                    !(1..=128).contains(&key.chars().count())
                        || !values.as_array().is_some_and(|v| {
                            v.len() == 1
                                && v[0]
                                    .as_str()
                                    .is_some_and(|s| (1..=8000).contains(&s.chars().count()))
                        })
                })
            {
                return Err(INVALID_BODY);
            }
        }
        if [form.choice.is_some(), !form.answers.is_null(), form.dismiss]
            .into_iter()
            .filter(|v| *v)
            .count()
            != 1
        {
            return Err(Fault(
                StatusCode::UNPROCESSABLE_ENTITY,
                "WRITE_REJECTED",
                "请仅提交一项操作，选择审批、回答问题或关闭异步提问。",
            ));
        }
        Ok(form)
    }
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
        scope: &Scope,
    ) -> Api<bool> {
        // A batch can reserve both its own ID and member IDs before any
        // operation exists. A single write may never consume that reservation.
        let reserved = sqlx::query(
            "SELECT b.workspace_id,b.user_id,b.account_scope FROM central_batch_members m
             JOIN central_batches b USING(target_id,batch_id) WHERE m.target_id=?1 AND m.operation_id=?2
             UNION ALL SELECT workspace_id,user_id,account_scope FROM central_batches
             WHERE target_id=?1 AND batch_id=?2 LIMIT 1")
             .bind(&scope.target.id).bind(&self.op).fetch_optional(&mut *db).await?;
        if let Some(row) = reserved {
            if row.get::<&str, _>("user_id") != user.id
                || row.get::<&str, _>("workspace_id") != user.workspace
                || !scope.includes(&row)
            {
                return Err(MISSING);
            }
            return Err(Fault(
                CONFLICT.0,
                CONFLICT.1,
                "此标识已由批次保留，请核对原批次。",
            ));
        }
        let Some(row) = scope.lookup(db, user, &self.op).await? else {
            return Ok(false);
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
                scope.target.id,
                self.action,
                self.thread,
                key,
                self.original
            ]);
            if app.store.keys.digest("operation", &legacy.to_string()) != saved {
                return Err(CONFLICT);
            }
        }
        Ok(true)
    }

    async fn run(self: Arc<Self>, app: &App, user: &User, target: &str) -> Api<Value> {
        let lease = app.journal.enter()?;
        let scope = Arc::new(Scope::read(app, user, target).await?);
        let retry = {
            let (state, actor, scope, intent, executor) = (
                app.clone(),
                user.clone(),
                scope.clone(),
                self.clone(),
                lease.id.clone(),
            );
            app.writer
                .run(move |db| {
                    Box::pin(
                        async move { intent.claim(db, &state, &actor, &scope, &executor).await },
                    )
                })
                .await?
        };
        if retry {
            return Scope::record(app, user, target, &self.op).await;
        }
        let l = scope.live()?;
        let dispatch = Arc::new(Dispatch {
            app: app.clone(),
            user: user.clone(),
            l: l.clone(),
            revision: scope.target.revision,
            executor: lease.id.clone(),
            op: self.op.clone(),
            thread: self.thread.clone(),
            sent: AtomicBool::new(false),
            claim: std::sync::OnceLock::new(),
        });
        let result = tokio::time::timeout(std::time::Duration::from_secs(35), async {
            let _shared = l.serial.read().await;
            let result = self.execute(app, user, l, &dispatch).await?;
            dispatch.current()?;
            l.check(app, user).await?;
            Ok(result)
        })
        .await
        .unwrap_or(Err(rpc::LOST));
        let state = match &result {
            Ok(_) if matches!(self.write, Write::Answer(..)) => "awaiting_confirmation",
            Ok(_) => "confirmed",
            Err(_) if !dispatch.sent.load(Ordering::Acquire) => "rejected",
            Err(_) => "unknown",
        };
        let created = result.ok().flatten();
        app.writer
            .run(move |db| Box::pin(async move { dispatch.finish(db, state, created).await }))
            .await?;
        l.book()?.changed();
        l.wake();
        Scope::record(app, user, target, &self.op).await
    }

    async fn execute(
        &self,
        app: &App,
        user: &User,
        l: &Arc<Live>,
        dispatch: &Arc<Dispatch>,
    ) -> Api<Option<String>> {
        dispatch.validate().await?;
        let thread = &self.thread;
        match &self.write {
            Write::Message(form) => {
                let text = &form.text;
                catalog::review(l, thread).await?;
                if !catalog::loaded(l).await?.contains(thread) {
                    return Err(STALE);
                }
                let meta = catalog::read(l, thread).await?;
                let version = {
                    let book = l.book()?;
                    let t = book.threads.get(thread).ok_or(MISSING)?;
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
                dispatch.check_account().await?;
                let response = l
                    .rpc
                    .guarded(method, args, Some(dispatch.message(version)))
                    .await;
                message_result(l, thread, form.expected_turn_id.as_deref(), response)
            }
            Write::Answer(key, form) => {
                catalog::review(l, thread).await?;
                if !catalog::loaded(l).await?.contains(thread) {
                    return Err(STALE);
                }
                let meta = catalog::read(l, thread).await?;
                if meta["status"]["type"] != "active" {
                    return Err(STALE);
                }
                let (id, result, claim) = {
                    let book = l.book()?;
                    let t = book
                        .threads
                        .get(thread)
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
                dispatch.check_account().await?;
                let answering = dispatch.clone();
                app.writer
                    .run(move |db| Box::pin(async move { answering.reserve(db, claim).await }))
                    .await?;
                l.rpc
                    .reply(
                        id,
                        result,
                        dispatch.answer(key.clone(), form.context_version.clone()),
                    )
                    .await
            }
            Write::Resume => {
                let meta = catalog::review(l, thread).await?;
                if l.book()?.threads.contains_key(thread)
                    || catalog::loaded(l).await?.contains(thread)
                {
                    return Err(STALE);
                }
                dispatch.check_account().await?;
                catalog::attach(l, thread, &meta, dispatch.plain()).await
            }
            Write::Create(form) => {
                dispatch.check_account().await?;
                let cwd =
                    directories::selected(app, user, l, &form.cwd, form.directory_token.as_deref())
                        .await?;
                dispatch.check_account().await?;
                let result = l
                    .rpc
                    .guarded("thread/start", json!({"cwd":cwd}), Some(dispatch.plain()))
                    .await;
                return created(l, &result?["thread"], &cwd).map(Some);
            }
        }?;
        Ok(None)
    }
}

struct Dispatch {
    app: App,
    user: User,
    l: Arc<Live>,
    revision: i64,
    executor: String,
    op: String,
    thread: String,
    sent: AtomicBool,
    claim: std::sync::OnceLock<String>,
}

impl Dispatch {
    async fn check_account(&self) -> Api<()> {
        self.current()?;
        tokio::time::timeout(std::time::Duration::from_secs(5), self.l.identity())
            .await
            .map_err(|_| rpc::LOST)??;
        self.current()
    }

    fn current(&self) -> Api<()> {
        if !self.l.usable()
            || self.app.stop.is_cancelled()
            || self.l.revision() != self.revision
            || !self.app.journal.active(&self.executor)?
        {
            return Err(STALE);
        }
        Ok(())
    }

    async fn verify(&self, db: &mut SqliteConnection) -> Api<()> {
        self.current()?;
        let t = targets::lookup(db, &self.user, &self.l.target.id).await?;
        t.binding.check(&self.app.cfg, &self.user.id)?;
        if !self.l.matches(&t) || t.manually_offline() {
            return Err(STALE);
        }
        sqlx::query("SELECT 1 FROM central_operations
            WHERE target_id=? AND operation_id=? AND executor_id=? AND state='submitting'
            AND workspace_id=? AND user_id=? AND origin_epoch=? AND account_scope=? AND actor_device=?")
            .bind(&t.id).bind(&self.op).bind(&self.executor).bind(&self.user.workspace)
            .bind(&self.user.id).bind(&self.l.epoch).bind(&self.l.operation_scope)
            .bind(&self.user.device).fetch_optional(db).await?.ok_or(STALE)?;
        Ok(())
    }

    // This is also called from the RPC reader. A network call here would
    // depend on the very same reader to complete.
    async fn validate(&self) -> Api<()> {
        let mut tx = self.app.store.db.begin().await?;
        self.verify(&mut tx).await?;
        tx.commit().await?;
        Ok(())
    }

    async fn reserve(&self, db: &mut SqliteConnection, fingerprint: String) -> Api<()> {
        self.verify(db).await?;
        let result=sqlx::query("INSERT OR IGNORE INTO native_interaction_claims(fingerprint,origin,operation_id,created_at)
            VALUES(?,'central',?,?)").bind(&fingerprint).bind(&self.op).bind(now()).execute(&mut *db).await?;
        if result.rows_affected() != 1 {
            return Err(STALE);
        }
        self.claim.set(fingerprint).map_err(|_| INTERNAL)?;
        Ok(())
    }

    async fn finish(
        &self,
        db: &mut SqliteConnection,
        state: &str,
        created: Option<String>,
    ) -> Api<()> {
        let result = sqlx::query(
            "UPDATE central_operations SET state=?,updated_at=?,thread_id=coalesce(?,thread_id)
             WHERE target_id=? AND operation_id=? AND state='submitting' AND executor_id=?
             AND workspace_id=? AND user_id=? AND origin_epoch=? AND account_scope=?
             AND (? IS NULL OR (action='create' AND thread_id=''))",
        )
        .bind(state)
        .bind(now())
        .bind(&created)
        .bind(&self.l.target.id)
        .bind(&self.op)
        .bind(&self.executor)
        .bind(&self.user.workspace)
        .bind(&self.user.id)
        .bind(&self.l.epoch)
        .bind(&self.l.operation_scope)
        .bind(&created)
        .execute(&mut *db)
        .await?;
        if result.rows_affected() == 0 {
            self.app
                .journal
                .reconcile_one(db, &self.l.target.id, &self.op)
                .await?;
        } else if state == "rejected"
            && let Some(claim) = self.claim.get()
        {
            sqlx::query("DELETE FROM native_interaction_claims WHERE fingerprint=? AND origin='central' AND operation_id=?")
                .bind(claim).bind(&self.op).execute(&mut *db).await?;
        }
        Ok(())
    }

    fn mark(&self) -> Api<()> {
        self.current()?;
        self.sent
            .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .map_err(|_| STALE)?;
        Ok(())
    }
    fn guard(self: &Arc<Self>, mark: impl FnOnce(&Self) -> Api<()> + Send + 'static) -> Guard {
        let check = self.clone();
        let current = self.clone();
        Guard::checked(async move { check.validate().await }, move || {
            mark(&current)
        })
    }
    fn plain(self: &Arc<Self>) -> Guard {
        self.guard(Self::mark)
    }
    fn message(self: &Arc<Self>, version: u64) -> Guard {
        self.guard(move |dispatch| {
            let mut book = dispatch.l.book()?;
            let t = book.threads.get_mut(&dispatch.thread).ok_or(STALE)?;
            if t.version != version || !t.can_input() {
                return Err(STALE);
            }
            dispatch.mark()?;
            t.dispatching = true;
            Ok(())
        })
    }
    fn answer(self: &Arc<Self>, key: String, version: String) -> Guard {
        self.guard(move |dispatch| {
            let mut book = dispatch.l.book()?;
            let t = book.threads.get_mut(&dispatch.thread).ok_or(STALE)?;
            let req = t.pending.get(&key).ok_or(STALE)?;
            if req.operation.is_some()
                || req.sending
                || t.context(req)["contextVersion"] != version
                || t.active
                    .as_deref()
                    .is_none_or(|active| req.params["turnId"] != active)
            {
                return Err(STALE);
            }
            let pending = t.pending.get_mut(&key).ok_or(STALE)?;
            dispatch.mark()?;
            pending.operation = Some(crate::interaction::Submission {
                operation: dispatch.op.clone(),
                executor: dispatch.executor.clone(),
                epoch: dispatch.l.epoch.clone(),
            });
            book.changed();
            dispatch.l.wake();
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
    let invalid = crate::web::INVALID_BODY;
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
        let object = fields.as_object_mut().ok_or(invalid)?;
        object.remove("connectionEpoch");
        object.remove("operationId");
        match action {
            "interaction" => Write::Answer(key.ok_or(invalid)?, Answer::parse(fields)?),
            "create" => {
                let form: Create = serde_json::from_value(fields).map_err(|_| invalid)?;
                if !(1..=4096).contains(&form.cwd.chars().count())
                    || form
                        .directory_token
                        .as_deref()
                        .is_some_and(|s| !(1..=128).contains(&s.chars().count()))
                {
                    return Err(invalid);
                }
                Write::Create(form)
            }
            "resume" if object.is_empty() => Write::Resume,
            _ => return Err(invalid),
        }
    };
    let fingerprint = fingerprint::compute(
        &app.store.keys,
        (&user.workspace, &user.id),
        &target,
        &thread,
        action,
        write.normalized(&op, &epoch),
        match &write {
            Write::Answer(key, _) => Some(key),
            _ => None,
        },
    )?;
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
    app.tasks
        .requests
        .clone()
        .spawn(async move { Arc::new(intent).run(&app, &user, &target).await.map(Json) })
        .await
        .map_err(|_| INTERNAL)?
}

async fn send(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Result<Json<Value>, axum::extract::rejection::JsonRejection>,
) -> Result<Json<Value>, crate::web::WriteFault> {
    let Json(body) = body.map_err(|error| {
        crate::web::WriteFault(if error.status() == StatusCode::PAYLOAD_TOO_LARGE {
            crate::web::TOO_LARGE
        } else {
            crate::web::INVALID_BODY
        })
    })?;
    submit(app, user, target, thread, "message", None, body)
        .await
        .map_err(crate::web::WriteFault)
}
async fn respond(
    State(app): State<App>,
    user: User,
    Path((target, thread, key)): Path<(String, String, String)>,
    body: Result<Json<Value>, axum::extract::rejection::JsonRejection>,
) -> Result<Json<Value>, crate::web::WriteFault> {
    let Json(body) = body.map_err(|_| crate::web::WriteFault(crate::web::INVALID_BODY))?;
    submit(app, user, target, thread, "interaction", Some(key), body)
        .await
        .map_err(crate::web::WriteFault)
}
async fn resume(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Result<Json<Value>, axum::extract::rejection::JsonRejection>,
) -> Result<Json<Value>, crate::web::WriteFault> {
    let Json(body) = body.map_err(|_| crate::web::WriteFault(crate::web::INVALID_BODY))?;
    submit(app, user, target, thread, "resume", None, body)
        .await
        .map_err(crate::web::WriteFault)
}
async fn create(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    body: Result<Json<Value>, axum::extract::rejection::JsonRejection>,
) -> Result<Json<Value>, crate::web::WriteFault> {
    let Json(body) = body.map_err(|_| crate::web::WriteFault(crate::web::INVALID_BODY))?;
    submit(app, user, target, String::new(), "create", None, body)
        .await
        .map_err(crate::web::WriteFault)
}

pub fn resolved(
    settlements: &tokio_util::task::TaskTracker,
    writer: &Writer,
    target: &str,
    rows: Vec<(String, crate::interaction::Submission)>,
    changes: &tokio::sync::watch::Sender<u64>,
) {
    if rows.is_empty() {
        return;
    }
    let (writer, target, changes) = (writer.clone(), target.to_owned(), changes.clone());
    settlements.spawn(async move {
        let _ = writer.run(move |db| Box::pin(async move {
            for (thread,op) in rows {
            sqlx::query("UPDATE central_operations SET state='confirmed',updated_at=? WHERE target_id=? AND thread_id=?
                AND operation_id=? AND executor_id=? AND origin_epoch=? AND action='interaction' AND state IN ('submitting','awaiting_confirmation','unknown')")
                .bind(now()).bind(&target).bind(thread).bind(op.operation).bind(op.executor).bind(op.epoch).execute(&mut *db).await?;
            }
            Ok(())
        })).await;
        crate::connections::wake(&changes);
    });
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
