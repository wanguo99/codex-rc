//! Per-thread permissions and per-connection collaboration capabilities.
use super::*;
use crate::{rpc::Rejection, web::Fault};
use std::time::Duration;

fn conflict(reason: &'static str) -> Fault {
    Fault(axum::http::StatusCode::CONFLICT, "HTTP_409", reason)
}

pub(crate) fn ready(row: &Value) -> bool {
    matches!(row["status"]["type"].as_str(), Some("idle" | "active"))
        && match row["status"].get("activeFlags") {
            None | Some(Value::Null) => true,
            Some(v) => v.as_array().is_some_and(Vec::is_empty),
        }
}

pub(crate) async fn permission_list(live: &Live, id: &str, for_write: bool) -> Api {
    let scope = history::authorize(live, id, history::Purpose::Transcript, false).await?;
    let instance = scope.attached.ok_or(conflict("请先接入此会话。"))?;
    let meta = read(live, id).await?;
    if for_write && !ready(&meta) {
        return Err(STALE);
    }
    let cwd = meta["cwd"]
        .as_str()
        .filter(|s| !s.is_empty())
        .ok_or(conflict("无法确认此会话的工作目录。"))?;
    let mut params = json!({"cwd":cwd,"limit":100});
    let mut items = Vec::new();
    let mut seen = HashSet::new();
    for _ in 0..5 {
        scope.check()?;
        let (reply, reason) =
            reads::observe(live.rpc.call("permissionProfile/list", params.clone())).await;
        if reason == Some(reads::Reason::Rpc(Rejection::MethodNotFound)) {
            return Err(conflict("当前 Codex 版本不支持选择权限模式。"));
        }
        let data = reply?;
        let (rows, next) = page(&data)?;
        if rows.len() > 100 {
            return Err(NATIVE);
        }
        for row in rows {
            if let Some(key) = row["id"].as_str() {
                items.push(json!({
                    "id":key,"description":row["description"].as_str(),"allowed":row["allowed"]==true
                }));
            }
        }
        scope.check()?;
        let Some(next) = next else {
            let book = live.book()?;
            let thread = book
                .attached_root(id)
                .filter(|t| t.instance == instance)
                .ok_or(STALE)?;
            let current = thread.summary();
            if current["cwd"] != cwd {
                return Err(STALE);
            }
            return Ok(Json(
                json!({"items":items,"current":current["permissionProfile"]}),
            ));
        };
        if !seen.insert(next.clone()) {
            return Err(conflict("权限模式目录分页异常。"));
        }
        params["cursor"] = json!(next);
    }
    Err(conflict("权限模式目录超过上限。"))
}

pub(super) async fn list(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(
        &app,
        &user,
        &l,
        Kind::Native,
        permission_list(&l, &id, false),
    )
    .await
}

#[derive(Deserialize)]
pub(super) struct Epoch {
    epoch: String,
}

// Capability advertisements are shared, but mode and revision belong to
// one specific attachment and must be read after waiting on the cache.
pub(crate) async fn supports_modes(l: &Live, scope: &history::Scope<'_>) -> Api<bool> {
    let mut cache = l.advertisements.lock().await;
    scope.check()?;
    if let Some((time, available)) = cache.collaboration
        && time.elapsed() < Duration::from_secs(120)
    {
        return Ok(available);
    }
    let (data, reason) = reads::observe(l.rpc.call("collaborationMode/list", json!({}))).await;
    let available = match (data, reason) {
        (Err(NATIVE), Some(reads::Reason::Rpc(Rejection::MethodNotFound))) => false,
        (Err(e), _) => return Err(e),
        (Ok(v), _) => v["data"].as_array().is_some_and(|masks| {
            ["default", "plan"]
                .iter()
                .all(|mode| masks.iter().any(|v| v["mode"] == *mode))
        }),
    };
    cache.admit();
    cache.collaboration = Some((tokio::time::Instant::now(), available));
    Ok(available)
}

pub(super) async fn collaboration(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(q): Query<Epoch>,
) -> ReadResponse {
    let l = live(&app, &user, &target, Some(&q.epoch)).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let scope = history::authorize(&l, &id, history::Purpose::Transcript, false).await?;
        let instance = scope.attached.ok_or(conflict("请先接入会话。"))?;
        let supported = supports_modes(&l, &scope).await?;
        scope.check()?;
        let book = l.book()?;
        let thread = book
            .attached_root(&id)
            .filter(|t| t.instance == instance)
            .ok_or(STALE)?;
        let mode = thread.live_collaboration();
        Ok(Json(json!({
            "targetId":target,"threadId":id,"epoch":l.epoch,"mode":mode["mode"],
            "revision":mode["revision"],"supported":supported&&!mode["revision"].is_null()
        })))
    })
    .await
}
