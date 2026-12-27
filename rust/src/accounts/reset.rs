//! Validate the public recovery model before reserving any account budget.
use super::{budget::Action, canonical, recovery::valid_question};
use crate::web::{Api, App, Fault, INVALID_BODY};
use axum::{
    Json, Router,
    extract::{ConnectInfo, State, rejection::JsonRejection},
    http::StatusCode,
    routing::post,
};
use serde::Deserialize;
use std::net::SocketAddr;
use zeroize::Zeroizing;

const DENIED: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "找回凭据不正确、已失效或未设置。",
);

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Recovery {
    username: String,
    password: String,
    code: Option<String>,
    answer: Option<String>,
    question: Option<String>,
}

async fn recover(
    State(app): State<App>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    input: Result<Json<Recovery>, JsonRejection>,
) -> Api {
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let password = Zeroizing::new(body.password);
    let answer = body.answer.map(Zeroizing::new);
    let code = body.code.map(Zeroizing::new);
    if !(12..=256).contains(&password.chars().count())
        || code
            .as_ref()
            .is_some_and(|s| !(32..=128).contains(&s.chars().count()))
        || answer
            .as_ref()
            .is_some_and(|s| !(20..=256).contains(&s.chars().count()))
        || !valid_question(body.question.as_deref())
    {
        return Err(INVALID_BODY);
    }
    let name = canonical(&body.username)?;
    Action::Recovery(&name).take(&app, peer.ip())?;
    // A request with neither factor cannot match any configured method.
    // Keep the unimplemented credential exchange unavailable until the
    // terminal transaction can revoke sessions and consume the proof.
    if answer.is_none() && code.is_none() {
        return Err(DENIED);
    }
    Err(crate::stubs::UNAVAILABLE)
}

pub(super) fn routes() -> Router<App> {
    Router::new().route("/auth/recover", post(recover))
}
