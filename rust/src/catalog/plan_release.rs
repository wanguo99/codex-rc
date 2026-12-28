//! Releasing is a separate confirmed operation. This read never wakes history.
use super::*;
use std::sync::Arc;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Epoch {
    epoch: String,
}

#[derive(Clone)]
pub(crate) struct Check {
    pub(crate) live: Arc<Live>,
    pub(crate) id: String,
    point: Value,
}
fn point(t: &Thread) -> Value {
    json!([
        t.instance.to_string(),
        t.event_seq,
        t.goal_seq,
        t.activity_seq,
        t.last_input(),
        t.last_turn()
    ])
}
fn blocked(t: &Thread) -> Option<&'static str> {
    if t.attachment_pending() {
        return Some("unavailable");
    }
    if t.has_attention() || t.uncertain || t.waiting() {
        return Some("pending");
    }
    if t.active.is_some() || t.meta["status"]["type"] == "active" {
        return Some("busy");
    }
    if !t.can_input() || t.meta["status"]["type"] != "idle" || t.projected_active().is_some() {
        return Some("unavailable");
    }
    None
}
pub(crate) struct Inspection {
    pub(crate) state: &'static str,
    pub(crate) enabled: Option<bool>,
    pub(crate) revision: Option<String>,
}
impl Inspection {
    fn stopped(state: &'static str) -> Self {
        Self {
            state,
            enabled: None,
            revision: None,
        }
    }
}

impl Check {
    pub(crate) fn new(l: &Arc<Live>, id: &str) -> Api<Self> {
        l.thread_scope.require(id)?;
        let book = l.book()?;
        let t = book
            .threads
            .get(id)
            .filter(|t| t.attached_as(id) || t.releasing)
            .ok_or(STALE)?;
        Ok(Self {
            live: l.clone(),
            id: id.into(),
            point: point(t),
        })
    }
    pub(crate) fn current(&self) -> Api<()> {
        let b = self.live.book()?;
        self.verify(&b)
    }

    pub(crate) fn verify(&self, b: &sessions::Book) -> Api<()> {
        let t = b.attached_root(&self.id).ok_or(STALE)?;
        if b.scan.stale() || !self.live.usable() || blocked(t).is_some() || point(t) != self.point {
            return Err(STALE);
        }
        Ok(())
    }

    fn authorize(&self, a: &App, u: &User) -> impl Future<Output = Api<()>> + Send + 'static {
        let (check, app, user) = (self.clone(), a.clone(), u.clone());
        async move {
            check.live.recheck(&app, &user).await?;
            check.current()
        }
    }

    pub(crate) async fn inspect(&self, a: &App, u: &User) -> Api<Inspection> {
        let l = &self.live;
        let id = &self.id;
        if l.book()?.releases.contains_key(id) {
            return Ok(Inspection::stopped("waiting"));
        }
        if let Some(reason) = blocked(l.book()?.attached_root(id).ok_or(STALE)?) {
            return Ok(Inspection::stopped(reason));
        }
        let no = Inspection::stopped;
        self.current()?;
        let mut p = listing(40, None);
        p["includedThreadIds"] = json!([id]);
        let listing = l.rpc.call("thread/list", p).await?;
        if !catalog_page(&listing)?
            .0
            .iter()
            .any(|r| r["id"] == *id && sessions::root(r))
        {
            return Ok(no("unsaved"));
        }
        self.current()?;
        let response = l
            .rpc
            .call("thread/read", json!({"threadId":id,"includeTurns":false}))
            .await?;
        let row = &response["thread"];
        if row["id"] != *id || !sessions::metadata(row) {
            return Ok(no("unavailable"));
        }
        if row["ephemeral"] == true || row["path"].as_str().is_none_or(|v| v.trim().is_empty()) {
            return Ok(no("unsaved"));
        }
        if row["status"]["activeFlags"]
            .as_array()
            .is_some_and(|flags| !flags.is_empty())
        {
            return Ok(no("pending"));
        }
        if row["status"]["type"] == "active" {
            return Ok(no("busy"));
        }
        if !sessions::root(row)
            || row["status"]["type"] != "idle"
            || row["canAcceptDirectInput"] != true
        {
            return Ok(no("unavailable"));
        }
        self.current()?;
        let native = l
            .rpc
            .call("thread/goal/get", json!({"threadId":id}))
            .await?;
        let stamp = match native.get("goal") {
            Some(Value::Null) => Value::Null,
            Some(g) if g["threadId"] == *id => match g["status"].as_str() {
                Some("active" | "blocked" | "usageLimited" | "budgetLimited") => {
                    return Ok(no("goal"));
                }
                Some("paused" | "complete")
                    if g["objective"].is_string() && g["updatedAt"].is_i64() =>
                {
                    json!([g["updatedAt"], goal::revision(g)])
                }
                _ => return Ok(no("unavailable")),
            },
            _ => return Ok(no("unavailable")),
        };
        self.current()?;
        let request = HistoryRead::new("thread/queue/list", json!({"threadId":id,"limit":1}))?
            .with_check(self.authorize(a, u));
        let removed = l.book()?.removals;
        let queue = l.history.read(l, request, removed).await?;
        self.current()?;
        if !matches!(page(&queue)?, ([], None)) {
            return Ok(no("pending"));
        }
        let c = plan_tool::read_config(l, self.authorize(a, u)).await?;
        self.current()?;
        let Some(version) =
            plan_tool::revision(a, u, l, &c).filter(|_| c.user.is_some() && c.user == c.effective)
        else {
            return Ok(no("unavailable"));
        };
        let rev = a.store.keys.json_digest(&json!([
            "plan-release:v1",
            version,
            id,
            self.point,
            row["path"],
            row["updatedAt"],
            stamp
        ]));
        Ok(Inspection {
            state: "ready",
            enabled: c.user,
            revision: Some(rev),
        })
    }
}

pub(super) async fn show(
    State(a): State<App>,
    u: User,
    Path((target, id)): Path<(String, String)>,
    q: Result<Query<Epoch>, axum::extract::rejection::QueryRejection>,
) -> ReadResponse {
    let epoch = q.map_err(|_| BAD)?.0.epoch;
    if [&epoch, &id]
        .iter()
        .any(|s| !(1..=128).contains(&s.chars().count()))
    {
        return Err(BAD.into());
    }
    let l = live(&a, &u, &target, Some(&epoch)).await?;
    reads::run(&a,&u,&l,Kind::Native,async {
        l.identity().await?;
        let check=Check::new(&l,&id)?;
        let mut v=match check.inspect(&a,&u).await {
            Err(NATIVE)=>Inspection::stopped("unavailable"),
            other=>other?,
        };
        l.identity().await?;
        let pending=plan_tool::pending(&a,&u,&l,&id,"plan_release").await?;
        if v.state=="ready" {
            if pending.is_some() || plan_tool::pending(&a,&u,&l,"","plan_tool").await?.is_some(){
                v.state="unavailable";
                v.revision=None;
            }
            check.current()?;
        }
        Ok(Json(json!({"targetId":target,"threadId":id,"epoch":epoch,"state":v.state,"revision":v.revision,"enabled":v.enabled,"pendingOperationId":pending})))
    }).await
}
