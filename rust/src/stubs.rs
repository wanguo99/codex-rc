//! Explicit gaps against the shared v2 API. Move a route out of this table
//! when implementing it. Unknown paths and wrong methods must stay 404/405.
use crate::{
    auth::User,
    targets,
    web::{Api, App, DENIED, Fault},
};
use axum::{
    Json, Router,
    extract::{Path, State},
    http::{Method, StatusCode},
    response::{IntoResponse, Response},
    routing::{MethodFilter, on},
};
use serde::Serialize;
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
    Updates,
    Notifications,
}

use Reply::*;

// Rust path parameter names must match the registered sibling routes in axum.
#[rustfmt::skip]
const STUBS: &[(Method, &str, Reply)] = &[
    (Method::GET, "/admin/updates", Updates),
    (Method::POST, "/admin/updates", Refuse),
    (Method::GET, "/notifications", Notifications),
    (Method::PUT, "/notifications", Refuse),
    (Method::GET, "/notifications/open/{ticket}", Refuse),
    (Method::POST, "/notifications/test", Refuse),
    (Method::POST, "/targets/{target}/threads/{id}/plan-release", Refuse),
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
        "partial":[],
        "websocket":[
            {"path":"/api/v2/terminal","enabled":false}
        ]
    })
}

async fn respond(
    app: App,
    user: User,
    params: HashMap<String, String>,
    path: &str,
    reply: Reply,
) -> Api<Response> {
    if path.starts_with("/admin/") && !user.admin {
        return Err(DENIED);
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
    let body = match reply {
        Refuse => return Err(UNAVAILABLE),
        Notifications => json!({"enabled":false,"bark":false,"publicKey":""}),
        Updates => json!({"managed":false,"configurable":false,"channel":"stable","state":"idle",
            "error":null,"installable":false,"currentCommit":null,"checkedAt":null,"latest":null,
            "operationId":null,"strategy":"ignore","period":"off"}),
    };
    Ok(([(HEADER, "true")], Json(body)).into_response())
}

pub fn routes() -> Router<App> {
    let mut router = Router::new();
    for (method, path, reply) in STUBS {
        let filter = MethodFilter::try_from(method.clone()).expect("v2 HTTP method");
        router = router.route(
            path,
            on(
                filter,
                move |State(app): State<App>,
                      user: User,
                      Path(params): Path<HashMap<String, String>>| {
                    respond(app, user, params, path, *reply)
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
            if *method != Method::GET {
                assert!(*reply == Refuse, "{method} {path}");
            }
        }
    }
}
