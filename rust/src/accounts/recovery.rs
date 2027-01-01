//! Signed-in recovery settings. Reading the configuration never returns credentials.
use super::{audit, invalid};
use crate::{
    auth::{self, User},
    crypto,
    web::{Api, App, Fault, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{State, rejection::JsonRejection},
    http::StatusCode,
    routing::get,
};
use serde::Deserialize;
use serde_json::json;
use sqlx::Row;
use zeroize::Zeroizing;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Configure {
    method: String,
    question: Option<String>,
    answer: Option<String>,
}

async fn read(State(app): State<App>, user: User) -> Api {
    let row = sqlx::query(
        "SELECT question,CASE WHEN question IS NULL THEN 'code'
         WHEN code_digest IS NULL THEN 'question' ELSE 'both' END AS method
         FROM account_recovery WHERE user_id=?",
    )
    .bind(&user.id)
    .fetch_optional(&app.store.db)
    .await?;
    user.recheck(&app).await?;
    Ok(Json(match row {
        Some(r) => {
            json!({"question":r.get::<Option<String>,_>("question"),"method":r.get::<String,_>("method")})
        }
        None => json!({"question":null,"method":null}),
    }))
}

pub(super) fn valid_question(question: Option<&str>) -> bool {
    matches!(
        question,
        None | Some("imaginary-place" | "imaginary-character" | "personal-phrase")
    )
}

impl Configure {
    fn validate(&self, admin: bool) -> Api<()> {
        if !matches!(self.method.as_str(), "code" | "question" | "both")
            || !valid_question(self.question.as_deref())
            || self
                .answer
                .as_ref()
                .is_some_and(|a| !(20..=256).contains(&a.chars().count()))
        {
            return Err(INVALID_BODY);
        }
        if admin && self.method == "question" {
            return Err(invalid("管理员凭据必须包括恢复码。"));
        }
        let required = self.method != "code";
        if required != self.question.is_some() || required != self.answer.is_some() {
            return Err(invalid("请填写所选找回方式要求的凭据。"));
        }
        Ok(())
    }
}

async fn configure(
    State(app): State<App>,
    user: User,
    input: Result<Json<Configure>, JsonRejection>,
) -> Api {
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    body.validate(user.admin)?;
    let prior: String =
        sqlx::query_scalar("SELECT password_hash FROM users WHERE id=? AND username=?")
            .bind(&user.id)
            .bind(&user.name)
            .fetch_one(&app.store.db)
            .await?;
    let answer_hash = if let Some(answer) = body.answer {
        let answer = Zeroizing::new(answer);
        let answer = auth::trim_secret(&answer);
        let slot = auth::Slot::acquire(&app.kdf).await?;
        let answer = Zeroizing::new(answer.to_owned());
        if slot.verify(prior.clone(), answer.clone()).await? {
            return Err(invalid("找回答案不能与当前密码相同。"));
        }
        if answer.chars().count() < 20 {
            return Err(invalid("找回答案须为 20–256 字符的私密短语。"));
        }
        Some(slot.encode(answer).await?)
    } else {
        None
    };
    let code = (body.method != "question").then(|| Zeroizing::new(crypto::token()));
    let digest = code
        .as_ref()
        .map(|token| app.store.keys.account_digest("self-recovery", token));
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let current: String = sqlx::query_scalar("SELECT password_hash FROM users WHERE id=?")
        .bind(&user.id)
        .fetch_one(&mut *tx)
        .await?;
    if current != prior {
        return Err(Fault(
            StatusCode::FORBIDDEN,
            "HTTP_403",
            "授权已变化，请重新登录。",
        ));
    }
    sqlx::query("INSERT INTO account_recovery(user_id,code_digest,question,answer_hash)
         VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
         code_digest=excluded.code_digest,question=excluded.question,answer_hash=excluded.answer_hash")
        .bind(&user.id).bind(digest).bind(&body.question).bind(answer_hash).execute(&mut *tx).await?;
    audit(&mut tx, &user, "account.recovery.configure", &user.id).await?;
    tx.commit().await?;
    user.recheck(&app).await?;
    Ok(Json(
        json!({"method":body.method,"question":body.question,"code":code.as_deref()}),
    ))
}

pub(super) fn routes() -> Router<App> {
    Router::new().route("/auth/recovery-settings", get(read).post(configure))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn require_exact_method_fields_and_admin_code() {
        let mut request = Configure {
            method: "question".into(),
            question: Some("imaginary-character".into()),
            answer: Some("合成".repeat(10)),
        };
        assert!(request.validate(false).is_ok());
        assert!(request.validate(true).is_err());
        request.method = "both".into();
        assert!(request.validate(true).is_ok());
        request.answer = None;
        assert!(request.validate(false).is_err());
        request.method = "code".into();
        assert!(request.validate(false).is_err());
        request.question = None;
        assert!(request.validate(true).is_ok());
    }
}
