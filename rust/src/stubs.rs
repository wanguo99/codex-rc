//! Explicit gaps against the shared v2 API. Move a route out of this table
//! when implementing it. Unknown paths and wrong methods must stay 404/405.
use crate::{
    auth::User,
    catalog,
    connections::live,
    targets,
    web::{Api, App, DENIED, Fault, MISSING},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::{Method, StatusCode},
    response::{IntoResponse, Response},
    routing::{MethodFilter, on},
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::HashMap;

// The stock workspace retries 5xx reads as network outages. A known capability
// gap must be a definite pre-dispatch refusal, never a pending write receipt.
pub const UNAVAILABLE: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "NOT_IMPLEMENTED",
    "Rust 试用版暂未实现此功能，未执行操作。",
);
pub const HEADER: &str = "x-rc-stub";

#[derive(Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
enum Reply {
    Refuse,
    EmptyList,
    Updates,
    Recovery,
    Notifications,
    Usage,
    Limits,
    Models,
    PlanTool,
    Collaboration,
    DeleteCheck,
    Search,
    Profiles,
    PlanRelease,
    Settings,
}

use Reply::*;

// Rust path parameter names must match the registered sibling routes in axum.
#[rustfmt::skip]
const STUBS: &[(Method, &str, Reply)] = &[
    (Method::POST, "/admin/account-tickets", Refuse),
    (Method::DELETE, "/admin/account-tickets/{ticket_id}", Refuse),
    (Method::POST, "/admin/open-invitations", Refuse),
    (Method::GET, "/admin/updates", Updates),
    (Method::POST, "/admin/updates", Refuse),
    (Method::POST, "/admin/users/generated", Refuse),
    (Method::POST, "/admin/users/{id}/offboard", Refuse),
    (Method::PATCH, "/admin/users/{id}/role", Refuse),
    (Method::POST, "/admin/users/{id}/temporary-password", Refuse),
    (Method::POST, "/auth/account-tickets/consume", Refuse),
    (Method::POST, "/auth/recover", Refuse),
    (Method::GET, "/auth/recovery-settings", Recovery),
    (Method::POST, "/auth/recovery-settings", Refuse),
    (Method::POST, "/auth/register", Refuse),
    (Method::GET, "/diagnostics", Refuse),
    (Method::GET, "/environment-requests", EmptyList),
    (Method::POST, "/environment-requests", Refuse),
    (Method::DELETE, "/environment-requests/{request_id}", Refuse),
    (Method::GET, "/notifications", Notifications),
    (Method::PUT, "/notifications", Refuse),
    (Method::GET, "/notifications/open/{ticket}", Refuse),
    (Method::POST, "/notifications/test", Refuse),
    (Method::POST, "/targets", Refuse),
    (Method::GET, "/targets/{target}/account/usage", Usage),
    (Method::POST, "/targets/{target}/batch", Refuse),
    (Method::GET, "/targets/{target}/batches/{batch_id}", Refuse),
    (Method::POST, "/targets/{target}/credentials", Refuse),
    (Method::DELETE, "/targets/{target}/credentials/candidates/{candidate_id}", Refuse),
    (Method::POST, "/targets/{target}/credentials/rotate", Refuse),
    (Method::GET, "/targets/{target}/limits", Limits),
    (Method::GET, "/targets/{target}/models", Models),
    (Method::GET, "/targets/{target}/plan-tool", PlanTool),
    (Method::PATCH, "/targets/{target}/plan-tool", Refuse),
    (Method::DELETE, "/targets/{target}/threads/{id}", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/archive", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/children/{child_id}/transcript", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/collaboration", Collaboration),
    (Method::GET, "/targets/{target}/threads/{id}/delete-diagnostics", DeleteCheck),
    (Method::PATCH, "/targets/{target}/threads/{id}/goal", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/history-search", Search),
    (Method::POST, "/targets/{target}/threads/{id}/interrupt", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/items/{item_id}", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/models", Models),
    (Method::GET, "/targets/{target}/threads/{id}/permission-profiles", Profiles),
    (Method::GET, "/targets/{target}/threads/{id}/plan-release", PlanRelease),
    (Method::POST, "/targets/{target}/threads/{id}/plan-release", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/project-files", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/rename", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/settings", Settings),
    (Method::PATCH, "/targets/{target}/threads/{id}/settings", Refuse),
    (Method::GET, "/targets/{target}/threads/{id}/turns/{turn_id}/activity", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/unarchive", Refuse),
    (Method::GET, "/threads", Refuse),
    (Method::GET, "/workspaces", Refuse),
    (Method::GET, "/workspaces/{workspace_id}/members", Refuse),
];

pub fn inventory() -> Value {
    let routes: Vec<_> = STUBS
        .iter()
        .map(|(method, path, reply)| {
            json!({"method":method.as_str(), "path":format!("/api/v2{path}"), "reply":reply})
        })
        .collect();
    // Existing routes can still be missing parts of the main client's contract.
    json!({
        "apiVersion":2,
        "routes":routes,
        "partial":[
            {"method":"GET","path":"/api/v2/approved-bindings","missing":["unclaimed"]},
            {"method":"GET","path":"/api/v2/targets/{target}/account","missing":["plan"]},
            {"method":"GET","path":"/api/v2/targets/{target}/credentials","missing":["active","candidate"]},
            {"method":"POST","path":"/api/v2/targets/{target}/connect","missing":["dedicated","candidate"]},
            {"method":"POST","path":"/api/v2/targets/{target}/reconnect","missing":["dedicated"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads","missing":["archived"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/transcript","missing":["archived"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/message-time","missing":["archived"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/reading","missing":["archived"]},
            {"method":"PATCH","path":"/api/v2/targets/{target}/threads/{id}/reading","missing":["archived"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/details","missing":["archived","section","children","goal","plan","planConfirmedAt","lastPlan","lastPlanConfirmedAt","proposal","proposalPending","adoptedProposal"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/control","missing":["serialMessages","quotaRecovery"]},
            {"method":"POST","path":"/api/v2/targets/{target}/threads/{id}/messages","missing":["files","images","followCurrent"]},
            {"method":"GET","path":"/api/v2/targets/{target}/threads/{id}/interactions","missing":["dismissVersion","approvalSource"]},
            {"method":"POST","path":"/api/v2/targets/{target}/threads/{id}/interactions/{key}/responses","missing":["dismiss"]}
        ],
        "websocket":[
            {"path":"/api/v2/events","missing":["transcriptRecoveryV1"]},
            {"path":"/api/v2/terminal","enabled":false}
        ]
    })
}

#[derive(Deserialize)]
struct Scope {
    epoch: Option<String>,
}

async fn respond(
    app: App,
    user: User,
    params: HashMap<String, String>,
    scope: Scope,
    path: &str,
    reply: Reply,
) -> Api<Response> {
    if path.starts_with("/admin/") && !user.admin {
        return Err(DENIED);
    }
    if params
        .get("workspace_id")
        .is_some_and(|id| *id != user.workspace)
    {
        return Err(MISSING);
    }
    let target = params.get("target");
    if reply == Refuse {
        // Never parse credentials, consume an upload, create a receipt, or
        // contact SSH / Codex for an operation we cannot dispatch.
        if let Some(target) = target {
            targets::get(&app, &user, target).await?;
        }
        return Err(UNAVAILABLE);
    }
    let thread = params.get("id");
    let epoch = if let Some(target) = target {
        let l = live(&app, &user, target, scope.epoch.as_deref()).await?;
        if let Some(id) = thread {
            // Includes unloaded history. Check membership without thread/resume.
            catalog::review(&l, id).await?;
        } else {
            l.identity().await?;
        }
        l.check(&app, &user).await?;
        Some(l.epoch.clone())
    } else {
        None
    };
    let body = match reply {
        Refuse => return Err(UNAVAILABLE),
        EmptyList => json!({"items":[]}),
        Recovery => json!({"method":null,"question":null}),
        Notifications => json!({"enabled":false,"bark":false,"publicKey":""}),
        Updates => json!({"managed":false,"configurable":false,"channel":"stable","state":"idle",
            "error":null,"installable":false,"currentCommit":null,"checkedAt":null,"latest":null,
            "operationId":null,"strategy":"ignore","period":"off"}),
        Usage => json!({"available":false,"summary":{},"daily":[]}),
        Limits => json!({"available":false,"items":[],"updatedAt":0}),
        Models => json!({"available":false,"items":[],"provider":null}),
        Profiles => json!({"items":[],"current":null}),
        PlanTool => json!({"targetId":target,"epoch":epoch,"writable":false,"enabled":null,
            "effective":null,"reason":"unsupported","revision":null}),
        Collaboration => json!({"targetId":target,"threadId":thread,"epoch":epoch,
            "mode":null,"revision":null,"supported":false}),
        DeleteCheck => json!({"targetId":target,"threadId":thread,"epoch":epoch,
            "activeReferenceCount":null,"reason":"unverifiable","items":[],"truncated":true}),
        // A partial result tells the unmodified workspace it could not search.
        Search => {
            json!({"matches":[],"scanned":0,"partialCount":0,"limitReached":true,"nextCursor":null})
        }
        PlanRelease => json!({"targetId":target,"threadId":thread,"epoch":epoch,
            "state":"unavailable","enabled":null,"revision":null}),
        Settings => json!({"targetId":target,"threadId":thread,"epoch":epoch,
            "model":null,"actualModel":null,"modelProvider":null,"permissionProfile":null,
            "reasoningEffort":null,"serviceTier":null}),
    };
    Ok(([(HEADER, "true")], Json(body)).into_response())
}

// Detect outdated workbenches without accepting or registering a batch.
async fn pending_batch(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(body): Json<Value>,
) -> Api {
    if body.is_object() && body.get("batchId").is_none() {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "BATCH_ID_REQUIRED",
            "缺少批次 ID，请刷新页面后重新核对。",
        ));
    }
    targets::get(&app, &user, &target).await?;
    Err(UNAVAILABLE)
}

pub fn routes() -> Router<App> {
    let mut router = Router::new();
    for (method, path, reply) in STUBS {
        if *path == "/targets/{target}/batch" {
            router = router.route(path, axum::routing::post(pending_batch));
            continue;
        }
        // These writes validate the invitation budget but cannot issue a code yet.
        if *method == Method::POST && *path == "/admin/account-tickets" {
            router = router.route(path, axum::routing::post(crate::accounts::pending_ticket));
            continue;
        }
        if *method == Method::POST && *path == "/admin/open-invitations" {
            router = router.route(path, axum::routing::post(crate::accounts::pending_open));
            continue;
        }
        let filter = MethodFilter::try_from(method.clone()).expect("v2 HTTP method");
        router = router.route(
            path,
            on(
                filter,
                move |State(app): State<App>,
                      user: User,
                      Path(params): Path<HashMap<String, String>>,
                      Query(scope): Query<Scope>| {
                    respond(app, user, params, scope, path, *reply)
                },
            ),
        );
    }
    router
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn every_placeholder_write_is_refused_and_routes_are_unique() {
        let mut seen = HashSet::new();
        for (method, path, reply) in STUBS {
            assert!(seen.insert((method, path)));
            if *method != Method::GET
                && !(*method == Method::POST && path.ends_with("/history-search"))
            {
                assert!(*reply == Refuse, "{method} {path}");
            }
        }
    }
}
