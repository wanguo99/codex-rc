//! Self-service recovery shares the same two password workers as login.
//! Only the second read, under the write lock, authorizes consumption.
use super::{budget::Action, canonical, invalid, recovery::valid_question, replace_password};
use crate::{
    auth::{self, Slot},
    store::now,
    web::{Api, App, Fault, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{ConnectInfo, State, rejection::JsonRejection},
    http::StatusCode,
    routing::post,
};
use serde::Deserialize;
use serde_json::json;
use sqlx::{Row, SqliteConnection};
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

#[derive(PartialEq)]
struct Record {
    subject: String,
    role: String,
    password_hash: String,
    code_digest: Option<String>,
    question: Option<String>,
    answer_hash: Option<String>,
}

async fn lookup(db: &mut SqliteConnection, name: &str) -> Api<Option<Record>> {
    let row = sqlx::query(
        "SELECT r.user_id,r.code_digest,r.question,r.answer_hash,u.platform_role,u.password_hash
        FROM account_recovery r JOIN users u ON u.id=r.user_id
        WHERE u.enabled=1 AND u.username=?",
    )
    .bind(name)
    .fetch_optional(db)
    .await?;
    Ok(row.map(|r| Record {
        subject: r.get("user_id"),
        role: r.get("platform_role"),
        password_hash: r.get("password_hash"),
        code_digest: r.get("code_digest"),
        question: r.get("question"),
        answer_hash: r.get("answer_hash"),
    }))
}

// Always spend one answer verification on a well-formed answer, even
// for an unknown user or question. A dummy match never grants recovery.
async fn check_answer(
    record: Option<&Record>,
    question: Option<&str>,
    answer: &str,
    dummy: &str,
    verify: impl AsyncFnOnce(String, Zeroizing<String>) -> Api<bool>,
) -> Api<()> {
    let expected = record
        .filter(|r| question.is_some() && r.question.as_deref() == question)
        .and_then(|r| r.answer_hash.as_deref());
    let valid = verify(
        expected.unwrap_or(dummy).to_owned(),
        Zeroizing::new(answer.to_owned()),
    )
    .await?;
    if expected.is_none() || !valid {
        return Err(DENIED);
    }
    Ok(())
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
    let slot = Slot::acquire(&app.kdf).await?;
    let before = lookup(&mut *app.store.db.acquire().await?, &name).await?;
    let row = before.as_ref();
    if let Some(input) = &code
        && !row
            .and_then(|r| r.code_digest.as_deref())
            .is_some_and(|stored| app.store.keys.verify_recovery(input, stored))
    {
        return Err(DENIED);
    }
    if let Some(input) = &answer {
        let answer = auth::trim_secret(input);
        check_answer(
            row,
            body.question.as_deref(),
            answer,
            &app.dummy_password,
            async |digest, secret| slot.verify(digest, secret).await,
        )
        .await?;
        if auth::trim_secret(&password) == answer {
            return Err(invalid("新密码不能与找回答案相同。"));
        }
    }
    let before = before.ok_or(DENIED)?;
    if before.code_digest.is_some() != code.is_some()
        || before.question.is_some() != answer.is_some()
        || before.question != body.question
        || (before.role == "admin" && code.is_none())
        || (code.is_none() && answer.is_none())
    {
        return Err(DENIED);
    }
    if slot
        .verify(before.password_hash.clone(), password.clone())
        .await?
    {
        return Err(invalid("新密码不能与当前密码相同。"));
    }
    if auth::matches_username(&password, &name) {
        return Err(invalid("新密码不能与当前密码或用户名相同。"));
    }
    let encoded = slot.encode(password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if lookup(&mut tx, &name).await?.as_ref() != Some(&before) {
        return Err(DENIED);
    }
    replace_password(&mut tx, &before.subject, &encoded, false).await?;
    sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES('account.recovery.reset',?,'success',?)")
        .bind(&before.subject).bind(now()).execute(&mut *tx).await?;
    tx.commit().await?;
    app.hub.stop_user(&before.subject)?;
    Ok(Json(json!({"accepted":true})))
}

pub(super) fn routes() -> Router<App> {
    Router::new().route("/auth/recover", post(recover))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[tokio::test]
    async fn a_mismatched_question_or_missing_account_still_checks_the_dummy_once() {
        let record = Record {
            subject: "u".into(),
            role: "user".into(),
            password_hash: "login".into(),
            code_digest: None,
            question: Some("personal-phrase".into()),
            answer_hash: Some("answer".into()),
        };
        let mut checked = Vec::new();
        for (row, question, match_expected) in [
            (None, Some("personal-phrase"), false),
            (Some(&record), None, false),
            (Some(&record), Some("imaginary-place"), false),
            (Some(&record), Some("personal-phrase"), true),
        ] {
            let result = check_answer(
                row,
                question,
                "synthetic",
                "dummy",
                async |digest, input| {
                    assert_eq!(input.as_str(), "synthetic");
                    checked.push(digest);
                    Ok(true)
                },
            )
            .await;
            assert_eq!(result, if match_expected { Ok(()) } else { Err(DENIED) });
        }
        assert_eq!(checked, ["dummy", "dummy", "dummy", "answer"]);
    }
}
