//! One receipt per target/operation. Commit before dispatch and never replay
//! a write after a timeout, crash or an ambiguous transport failure.
mod admission;
mod batch;
mod collaboration;
mod diagnostics;
mod fingerprint;
#[cfg(test)]
mod fixture;
mod goal;
mod history;
mod idle;
mod launch;
mod limits;
pub(crate) mod management;
mod messages;
mod phase;
mod plan_release;
mod plan_tool;
mod project;
pub(crate) use project::directory_version;
mod questions;
mod receipts;
mod recovery;
mod settings;
mod writer;
pub(crate) use admission::Journal;
use phase::WriteFault;
use receipts::{Scope, operation, review};
pub(crate) use writer::Writer;

use crate::{
    auth::User,
    catalog,
    connections::Live,
    directories,
    rpc::{self, Guard},
    sessions::{self, Thread, ident},
    store::now,
    targets,
    web::{Api, App, Fault, INTERNAL, MISSING, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, State},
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

const INTERACTION_CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "INTERACTION_CHANGED",
    "请求内容或可选操作已变化，请刷新后重新选择。",
);

fn view(row: &SqliteRow) -> Value {
    let thread: String = row.get("thread_id");
    json!({"deleteBlock":null,"targetId":row.get::<String,_>("target_id"),"operationId":row.get::<String,_>("operation_id"),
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
    Manage(management::Form),
    Settings(Value),
    PlanTool(Value),
    PlanRelease(Value),
    Goal(Value),
    Interrupt(String),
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
            Self::Manage(form) => json!(form),
            Self::Goal(fields) | Self::PlanTool(fields) | Self::PlanRelease(fields) => {
                fields.clone()
            }
            Self::Settings(fields) => fields.clone(),
            Self::Interrupt(turn) => json!({"expectedTurnId":turn}),
        };
        body["operationId"] = json!(op);
        body["connectionEpoch"] = json!(epoch);
        body
    }
}

struct Intent {
    launch: launch::Request,
    reservation: Option<batch::Reservation>,
    epoch: String,
    original: Value,
    op: String,
    action: &'static str,
    thread: String,
    fingerprint: String,
    write: Write,
}

enum Outcome {
    Complete,
    AwaitingConfirmation,
    Created(String),
    Accepted(String),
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
            // Early Rust settings receipts wrapped the fields twice. Compare only
            // after scope.lookup has authorized the owner and native account.
            if let Write::Settings(fields) = &self.write {
                let legacy = fingerprint::compute(
                    &app.store.keys,
                    (&user.workspace, &user.id),
                    &scope.target.id,
                    &self.thread,
                    self.action,
                    json!({"version":2,"settings":fields,"operationId":self.op,"connectionEpoch":self.epoch}),
                    None,
                )?;
                if legacy == saved {
                    return Ok(true);
                }
            }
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

    async fn run(
        self: Arc<Self>,
        app: &App,
        user: &User,
        target: &str,
        ticket: Option<messages::Ticket>,
    ) -> Result<Value, WriteFault> {
        let lease = app.journal.enter()?;
        let queued = match &ticket {
            Some(ticket) => ticket.queued(app, user).await?,
            None => None,
        };
        app.journal.verify_storage(app).await?;
        let scope = Arc::new(Scope::read(app, user, target).await?);
        let retry = {
            let wrong_epoch = scope.live().is_ok_and(|entry| entry.epoch != self.epoch);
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
                .await
                .map_err(|error| WriteFault::admission(error, wrong_epoch))?
        };
        if retry {
            return Scope::record(app, user, target, &self.op)
                .await
                .map_err(Into::into);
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
            input_instance: Default::default(),
            claim: std::sync::OnceLock::new(),
        });
        let result = tokio::time::timeout(std::time::Duration::from_secs(35), async {
            let exclusive = matches!(self.write, Write::Manage(_) | Write::Resume);
            let _exclusive = if exclusive {
                Some(l.serial.write().await)
            } else {
                None
            };
            let _shared = if !exclusive {
                Some(l.serial.read().await)
            } else {
                None
            };
            let result = self
                .execute(app, user, l, &dispatch, queued.as_ref())
                .await?;
            dispatch.current()?;
            l.check(app, user).await?;
            Ok(result)
        })
        .await
        .unwrap_or_else(|_| {
            if let Some(instance) = dispatch.input_instance.get()
                && let Ok(mut book) = l.book()
                && let Some(t) = book
                    .threads
                    .get_mut(&dispatch.thread)
                    .filter(|t| t.instance == *instance)
            {
                // Admission and submitted cards still fence the unknown write.
                t.dispatching = false;
            }
            Err(rpc::LOST)
        });
        let state = match &result {
            Ok(Outcome::AwaitingConfirmation) => "awaiting_confirmation",
            Ok(_) => "confirmed",
            Err(_) if !dispatch.sent.load(Ordering::Acquire) => "rejected",
            Err(_) => "unknown",
        };
        let changed = matches!(result, Err(INTERACTION_CHANGED)) && state == "rejected";
        let (created, accepted) = match result {
            Ok(Outcome::Created(id)) => (Some(id), None),
            Ok(Outcome::Accepted(turn)) => (None, Some(turn)),
            _ => (None, None),
        };
        let registry = app.journal.clone();
        let (id, executor) = (target.to_owned(), lease.id.clone());
        app.writer
            .guarded(
                move |db| Box::pin(async move { dispatch.finish(db, state, created).await }),
                move || registry.failed(&id, Some(&executor)),
            )
            .await?;
        drop(lease);
        l.book()?.changed();
        l.wake();
        let receipt = Scope::record(app, user, target, &self.op).await?;
        if let (Some(ticket), Some(turn)) = (ticket, accepted)
            && receipt["state"] == "confirmed"
        {
            ticket.accepted(turn)?;
        }
        if changed && receipt["state"] == "rejected" {
            return Err(WriteFault::refused(INTERACTION_CHANGED));
        }
        Ok(receipt)
    }

    async fn execute(
        &self,
        app: &App,
        user: &User,
        l: &Arc<Live>,
        dispatch: &Arc<Dispatch>,
        queued: Option<&messages::Input>,
    ) -> Api<Outcome> {
        dispatch.validate().await?;
        let thread = &self.thread;
        if !thread.is_empty() && l.book()?.releases.contains_key(thread) {
            return Err(STALE);
        }
        match &self.write {
            Write::Message(form) => {
                let (expected, input) = match queued {
                    Some(boundary) => (boundary.turn.as_deref(), Some(&boundary.version)),
                    None => (
                        form.expected_turn_id.as_deref(),
                        form.input_version.as_ref(),
                    ),
                };
                catalog::review(l, thread).await?;
                if !catalog::loaded(l).await?.contains(thread) {
                    return Err(STALE);
                }
                let (inputs, model) = form.inputs(l, thread).await?;
                let recovery = {
                    let book = l.book()?;
                    let t = book.threads.get(thread).ok_or(MISSING)?;
                    (t.meta["status"]["type"] == "systemError")
                        .then(|| t.last_turn().map(str::to_owned))
                };
                if let Some(Some(boundary)) = &recovery {
                    let latest = l.rpc.call("thread/turns/list",json!({"threadId":thread,"limit":1,"itemsView":"notLoaded","sortDirection":"desc"})).await?;
                    let [row] = latest["data"].as_array().ok_or(STALE)?.as_slice() else {
                        return Err(STALE);
                    };
                    if row["id"] != *boundary || row["status"] == "inProgress" {
                        return Err(STALE);
                    }
                }
                let meta = catalog::read(l, thread).await?;
                let version = {
                    let book = l.book()?;
                    let t = book.threads.get(thread).ok_or(MISSING)?;
                    let version = crate::tokens::input_version(app, user, l, t);
                    if !t.can_submit_message()
                        || t.active.as_deref() != expected
                        || meta["canAcceptDirectInput"] != true
                        || model.as_ref().is_some_and(|verified| {
                            ["model", "modelProvider"]
                                .iter()
                                .enumerate()
                                .any(|(index, key)| {
                                    !meta[*key].is_null() && meta[*key] != verified[index]
                                })
                        })
                        || recovery
                            != (t.meta["status"]["type"] == "systemError")
                                .then(|| t.last_turn().map(str::to_owned))
                        || meta["status"] != t.meta["status"]
                        || input.is_some_and(|v| &version != v)
                    {
                        return Err(STALE);
                    }
                    version
                };
                if let Some(start) = &self.launch.sending {
                    start.verify(dispatch).await?;
                }
                let (method, mut args) = (
                    "turn/start",
                    json!({"threadId":thread,"input":inputs,"clientUserMessageId":self.op}),
                );
                let method = if let Some(id) = expected {
                    args["expectedTurnId"] = json!(id);
                    "turn/steer"
                } else {
                    method
                };
                let response = l
                    .rpc
                    .guarded(
                        method,
                        args,
                        Some(dispatch.message(
                            version,
                            model,
                            recovery.is_some(),
                            self.launch.sending.clone(),
                        )),
                    )
                    .await;
                return message_result(l, thread, expected, response).map(Outcome::Accepted);
            }
            Write::Answer(key, form) => {
                catalog::review(l, thread).await?;
                let loaded = catalog::loaded(l).await?;
                if !loaded.contains(thread) {
                    return Err(STALE);
                }
                if form.dismiss {
                    return dispatch.dismiss_card(key, form).await;
                }
                if l.book()?
                    .attached_root(thread)
                    .is_some_and(|t| t.questions.get(key).is_some())
                {
                    return dispatch.answer_card(key, form).await;
                }
                let (path, wait_ended) = {
                    let book = l.book()?;
                    let root = book.attached_root(thread).ok_or(STALE)?;
                    let path = &root.pending.get(key).ok_or(STALE)?.approval_path;
                    (
                        path.clone(),
                        path.first().and_then(|id| book.wait_ended.get(id).copied()),
                    )
                };
                if !path.is_empty()
                    && let Err(e) = catalog::children::verify(l, &path, &loaded).await
                {
                    l.request_scan();
                    return Err(e);
                }
                let meta = catalog::read(l, thread).await?;
                if path.is_empty() && meta["status"]["type"] != "active" {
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
                    if req.approval_path != path
                        || (!path.is_empty() && !book.current_path(&path))
                        || !req.matches_turn(t.active.as_deref())
                    {
                        return Err(STALE);
                    }
                    let v = req.for_device(app, user, l, t);
                    if !req.sending
                        && req.operation.is_none()
                        && v["contextVersion"] != form.context_version
                    {
                        return Err(INTERACTION_CHANGED);
                    }
                    let answer = req.reply(
                        &v,
                        &form.context_version,
                        form.choice.as_deref(),
                        &form.answers,
                    )?;
                    let b = &l.target.binding;
                    let [turn, item, approval] = req.claim_fields(t.active.as_deref());
                    let fingerprint = app.store.keys.digest(
                        "native-interaction",
                        &json!([
                            b.pin.key,
                            b.login,
                            b.persisted_socket(),
                            req.params["threadId"],
                            req.method,
                            turn,
                            item,
                            approval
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
                        dispatch.answer(key.clone(), form.context_version.clone(), wait_ended),
                    )
                    .await
            }
            Write::Resume => return management::resume(dispatch).await,
            Write::Goal(fields) => goal::apply(dispatch, fields, &self.launch).await,
            Write::PlanTool(fields) => plan_tool::apply(dispatch, fields).await,
            Write::PlanRelease(fields) => plan_release::apply(dispatch, fields).await,
            Write::Settings(fields) => settings::apply(dispatch, fields).await,
            Write::Manage(form) => return management::change(dispatch, form).await,
            Write::Interrupt(turn) => {
                catalog::review(l, thread).await?;
                let instance = dispatch.interrupt_target(turn)?;
                if catalog::read(l, thread).await?["status"]["type"] != "active" {
                    return Err(STALE);
                }
                let expected = turn.clone();
                let guard = dispatch.guard(move |current| {
                    if current.interrupt_target(&expected)? != instance {
                        return Err(STALE);
                    }
                    current.mark(false)
                });
                l.rpc
                    .guarded(
                        "turn/interrupt",
                        json!({"threadId":thread,"turnId":turn}),
                        Some(guard),
                    )
                    .await
                    .map(drop)
            }
            Write::Create(form) => {
                dispatch.check_account().await?;
                let cwd =
                    directories::selected(app, user, l, &form.cwd, form.directory_token.as_deref())
                        .await?;
                let result = l
                    .rpc
                    .guarded(
                        "thread/start",
                        json!({"cwd":cwd}),
                        Some(dispatch.guard(|d| {
                            if d.l.thread_scope.restricted() || d.l.book()?.scan.stale() {
                                return Err(STALE);
                            }
                            d.mark(false)
                        })),
                    )
                    .await;
                let result = result?;
                dispatch.validate().await?;
                return created(l, &result, &cwd).map(Outcome::Created);
            }
        }?;
        Ok(if matches!(self.write, Write::Answer(..)) {
            Outcome::AwaitingConfirmation
        } else {
            Outcome::Complete
        })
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
    input_instance: std::sync::OnceLock<uuid::Uuid>,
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
        self.l.require_writable()?;
        if self.app.stop.is_cancelled()
            || self.l.revision() != self.revision
            || !self.app.journal.active(&self.executor)?
        {
            return Err(STALE);
        }
        Ok(())
    }

    async fn verify(&self, db: &mut SqliteConnection) -> Api<()> {
        self.current()?;
        self.app.journal.ensure_healthy()?;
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

    fn guard(self: &Arc<Self>, mark: impl FnOnce(&Self) -> Api<()> + Send + 'static) -> Guard {
        let check = self.clone();
        let current = self.clone();
        let identity = self.clone();
        Guard::checked(async move { check.validate().await }, move || {
            mark(&current)
        })
        .with_preflight(async move { identity.check_account().await })
    }
    fn interrupt_target(&self, expected: &str) -> Api<uuid::Uuid> {
        self.l.thread_scope.require(&self.thread)?;
        let book = self.l.book()?;
        let thread = book.threads.get(&self.thread).ok_or(STALE)?;
        if !thread.attached
            || thread.uncertain
            || (thread.waiting() && thread.pending.is_empty())
            || thread.active.as_deref() != Some(expected)
        {
            return Err(STALE);
        }
        Ok(thread.instance)
    }
    fn message(
        self: &Arc<Self>,
        version: String,
        model: Option<Value>,
        recovering: bool,
        start: Option<Arc<launch::Follow>>,
    ) -> Guard {
        self.guard(move |dispatch| {
            let _lane = start
                .as_ref()
                .map(|_| dispatch.app.journal.lanes.idle(dispatch))
                .transpose()?;
            let mut book = dispatch.l.book()?;
            if start.is_some() && book.scan.stale() {
                return Err(STALE);
            }
            let t = book.threads.get_mut(&dispatch.thread).ok_or(STALE)?;
            if !t.can_submit_message()
                || recovering != (t.meta["status"]["type"] == "systemError")
                || model
                    .as_ref()
                    .is_some_and(|expected| &messages::model(t) != expected)
                || crate::tokens::input_version(&dispatch.app, &dispatch.user, &dispatch.l, t)
                    != version
            {
                return Err(STALE);
            }
            if let Some(start) = &start {
                start.point.check(t)?;
            }
            dispatch.mark(false)?;
            if let Some(start) = start {
                start.sent.store(true, Ordering::Release);
            }
            let _ = dispatch.input_instance.set(t.instance);
            t.dispatching = true;
            Ok(())
        })
    }
    fn answer(self: &Arc<Self>, key: String, version: String, wait_ended: Option<u64>) -> Guard {
        self.guard(move |dispatch| {
            let mut book = dispatch.l.book()?;
            let t = book.attached_root(&dispatch.thread).ok_or(STALE)?;
            let req = t.pending.get(&key).ok_or(STALE)?;
            if req
                .approval_path
                .first()
                .and_then(|id| book.wait_ended.get(id).copied())
                != wait_ended
            {
                dispatch.l.request_scan();
                return Err(STALE);
            }
            if req.operation.is_some()
                || req.sending
                || (!req.approval_path.is_empty() && !book.current_path(&req.approval_path))
                || !req.matches_turn(t.active.as_deref())
            {
                return Err(STALE);
            }
            if req.for_device(&dispatch.app, &dispatch.user, &dispatch.l, t)["contextVersion"]
                != version
            {
                return Err(INTERACTION_CHANGED);
            }
            let pending = book
                .threads
                .get_mut(&dispatch.thread)
                .ok_or(STALE)?
                .pending
                .get_mut(&key)
                .ok_or(STALE)?;
            dispatch.mark(true)?;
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

fn message_result(l: &Live, id: &str, expected: Option<&str>, response: Api<Value>) -> Api<String> {
    let mut book = l.book()?;
    let t = book.threads.get_mut(id).ok_or(STALE)?;
    accept_message(t, expected, response)
}

fn accept_message(t: &mut Thread, expected: Option<&str>, response: Api<Value>) -> Api<String> {
    let unchanged = std::mem::take(&mut t.dispatching);
    let response = response?;
    let accepted = if let Some(turn) = expected {
        if response["turnId"] != turn {
            return Err(rpc::NATIVE);
        }
        turn
    } else {
        let turn = &response["turn"];
        let turn_id = ident(&turn["id"])?;
        if unchanged && t.active.is_none() {
            if turn["status"] == "inProgress" {
                t.meta["status"] = json!({"type":"active","activeFlags":[]});
            }
            t.seed(turn)?;
        }
        turn_id
    };
    t.version += 1;
    Ok(accepted.to_owned())
}

fn created(l: &Live, result: &Value, cwd: &str) -> Api<String> {
    let row = &result["thread"];
    let id = ident(&row["id"])?;
    if !sessions::valid(row, id) || row["cwd"] != cwd || row["status"]["type"] != "idle" {
        return Err(rpc::NATIVE);
    }
    let mut book = l.book()?;
    if !l.usable()
        || book.threads.contains_key(id)
        || book.held.contains_key(id)
        || book.paths.contains_key(id)
    {
        return Err(STALE);
    }
    let mut t = Thread::new(row);
    t.attached = true;
    t.created_here = true;
    t.created_settings(result);
    t.confirm_creation();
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

fn parse(
    app: &App,
    action: &str,
    key: Option<String>,
    body: &Value,
) -> Api<(String, String, Write)> {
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
        .then(|| Message::parse(body, &app.cfg))
        .transpose()?;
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
            "goal" => Write::Goal(goal::parse(fields)?),
            "plan_tool" => Write::PlanTool(plan_tool::parse(fields)?),
            "plan_release" => Write::PlanRelease(plan_release::parse(fields)?),
            "settings" | "permissions" => Write::Settings(settings::parse(fields)?),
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
            "delete" | "archive" | "unarchive" | "rename" => {
                Write::Manage(management::parse(action, fields)?)
            }
            "interrupt" if object.len() == 1 => Write::Interrupt(
                object
                    .get("expectedTurnId")
                    .and_then(Value::as_str)
                    .filter(|s| (1..=128).contains(&s.chars().count()))
                    .ok_or(invalid)?
                    .to_owned(),
            ),
            "resume" if object.is_empty() => Write::Resume,
            _ => return Err(invalid),
        }
    };
    Ok((op, epoch, write))
}

type Body = Result<Json<Value>, axum::extract::rejection::JsonRejection>;
type Submitted = Result<Json<Value>, WriteFault>;

async fn submit(
    app: App,
    actor: Api<User>,
    target: String,
    thread: String,
    action: &'static str,
    key: Option<String>,
    body: Body,
) -> Submitted {
    let Json(body) = body.map_err(|error| {
        if error.status() == StatusCode::PAYLOAD_TOO_LARGE {
            WriteFault::from(crate::web::TOO_LARGE)
        } else {
            WriteFault::refused(crate::web::INVALID_BODY)
        }
    })?;
    // The reference validates the request model before requiring a device.
    // Business refusals and deployment-specific budgets require an actor.
    let parsed = parse(&app, action, key, &body);
    if let Err(error) = parsed
        && (error == crate::web::INVALID_BODY || error.1 == "INTERACTION_VERSION_REQUIRED")
    {
        return Err(WriteFault::refused(error));
    }
    let user = actor?;
    let (op, epoch, write) = parsed.map_err(|error| {
        if error.1 == "WRITE_REJECTED" {
            WriteFault::refused(error)
        } else {
            WriteFault::from(error)
        }
    })?;
    if !matches!(action, "create" | "plan_tool") && !(1..=128).contains(&thread.chars().count()) {
        return Err(WriteFault::refused(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "WRITE_REJECTED",
            "会话 ID 无效。",
        )));
    }
    if let Write::Manage(form) = &write {
        form.confirm(&thread).map_err(WriteFault::refused)?;
    }
    app.limits
        .take(format!("write:{}:{}", user.id, target), 90, 60)?;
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
        launch: Default::default(),
        reservation: None,
        epoch,
        original: body,
        op,
        action,
        thread,
        fingerprint,
        write,
    };
    // A browser closing the tab cannot cancel an admitted operation or make it replayable.
    let ticket = app.journal.lanes.join(&app, &user, &target, &intent)?;
    app.tasks
        .requests
        .clone()
        .spawn(async move {
            let intent = Arc::new(intent);
            let mut receipt = intent.clone().run(&app, &user, &target, ticket).await?;
            if receipt["state"] == "confirmed"
                && let Some(start) = intent.launch.armed.get()
            {
                let status = start.finish(&app, &user, &target, &intent.thread).await;
                receipt = Scope::record(&app, &user, &target, &intent.op).await?;
                receipt["goalStart"] = json!(status);
            }
            Ok(Json(receipt))
        })
        .await
        .map_err(|_| INTERNAL)?
}

async fn interrupt(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Body,
) -> Submitted {
    submit(app, Ok(user), target, thread, "interrupt", None, body).await
}

async fn send(
    State(app): State<App>,
    user: Api<User>,
    Path((target, thread)): Path<(String, String)>,
    body: Body,
) -> Submitted {
    submit(app, user, target, thread, "message", None, body).await
}
async fn respond(
    State(app): State<App>,
    user: Api<User>,
    Path((target, thread, key)): Path<(String, String, String)>,
    body: Body,
) -> Submitted {
    submit(app, user, target, thread, "interaction", Some(key), body).await
}
async fn resume(
    State(app): State<App>,
    user: Api<User>,
    Path((target, thread)): Path<(String, String)>,
    body: Body,
) -> Submitted {
    submit(app, user, target, thread, "resume", None, body).await
}
async fn create(
    State(app): State<App>,
    user: Api<User>,
    Path(target): Path<String>,
    body: Body,
) -> Submitted {
    submit(app, user, target, String::new(), "create", None, body).await
}

pub fn routes() -> Router<App> {
    Router::new()
        .merge(project::routes())
        .route(
            "/targets/{target}/threads/{id}/plan-release",
            post(plan_release::release),
        )
        .route(
            "/targets/{target}/plan-tool",
            axum::routing::patch(plan_tool::patch),
        )
        .route(
            "/targets/{target}/threads/{id}/goal",
            axum::routing::patch(goal::patch),
        )
        .route(
            "/targets/{target}/threads/{id}/settings",
            axum::routing::patch(settings::patch),
        )
        .merge(management::routes())
        .merge(batch::routes())
        .route("/targets/{target}/threads/{id}/interrupt", post(interrupt))
        .route("/diagnostics", get(diagnostics::snapshot))
        .route("/targets/{target}/threads", post(create))
        .route("/targets/{target}/threads/{id}/resume", post(resume))
        .route("/targets/{target}/threads/{id}/messages", post(send))
        .route(
            "/targets/{target}/threads/{id}/interactions/{key}/responses",
            post(respond),
        )
        .route("/targets/{target}/operations", get(history::recent))
        .route("/targets/{target}/operations/{op}", get(operation))
        .route("/targets/{target}/operations/{op}/review", post(review))
        .route("/targets/{target}/operation-history", get(history::page))
}
