//! Recent receipts and paginated history have different filters on the wire.
//! An unverified account sees neither list. Restricted unknown results remain
//! available only through the existing exact-ID path.
use super::{App, Scope, User, view};
use crate::{
    crypto::Secrets,
    web::{Api, Fault, INVALID_BODY, STALE},
};
use axum::{
    Json,
    extract::{Path, Query, State},
    http::StatusCode,
};
use serde_json::{Value, json};
use sqlx::Row;
use std::collections::HashMap;
use uuid::Uuid;

const CURSOR: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "分页已失效，请重新打开当前环境。",
);
const INVALID_ANCHOR: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "操作记录分页已失效。");
type Params = HashMap<String, String>;

fn thread(query: &Params) -> Api<Option<&str>> {
    let id = query.get("threadId").map(String::as_str);
    if id.is_some_and(|s| !(1..=128).contains(&s.chars().count())) {
        return Err(INVALID_BODY);
    }
    Ok(id)
}

pub(super) async fn recent(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(params): Query<Params>,
) -> Api {
    let thread = thread(&params)?;
    let scope = Scope::read(&app, &user, &target).await?;
    let mut db = app.store.db.begin().await?;
    scope.authorize(&mut db, &app, &user).await?;
    let rows = sqlx::query(
        "SELECT * FROM central_operations
         WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?
           AND ((? IS NULL AND action='create') OR thread_id=?)
         ORDER BY updated_at DESC LIMIT 30",
    )
    .bind(&target)
    .bind(&user.workspace)
    .bind(&user.id)
    .bind(scope.account())
    .bind(thread)
    .bind(thread)
    .fetch_all(&mut *db)
    .await?;
    db.commit().await?;
    scope.current(&app)?;
    Ok(Json(
        json!({"items": rows.iter().map(|row| with_diagnostics(&app, row)).collect::<Vec<_>>()}),
    ))
}

fn with_diagnostics(app: &App, row: &sqlx::sqlite::SqliteRow) -> Value {
    let mut result = view(row);
    result["deleteBlock"] = app.journal.delete_blocks.view(row);
    result
}

struct History<'a> {
    thread: Option<&'a str>,
    state: Option<&'a str>,
    cursor: Option<&'a str>,
    limit: usize,
}

impl<'a> History<'a> {
    fn parse(query: &'a Params) -> Api<Self> {
        let thread = thread(query)?;
        let state = query.get("state").map(String::as_str);
        let cursor = query.get("cursor").map(String::as_str);
        let limit = query
            .get("limit")
            .map_or(Ok(30), |s| s.trim().parse::<usize>())
            .map_err(|_| INVALID_BODY)?;
        if !(1..=100).contains(&limit)
            || cursor.is_some_and(|s| s.chars().count() > 4200)
            || !matches!(
                state,
                None | Some(
                    "submitting" | "awaiting_confirmation" | "confirmed" | "rejected" | "unknown"
                )
            )
        {
            return Err(INVALID_BODY);
        }
        Ok(Self {
            thread,
            state,
            cursor,
            limit,
        })
    }

    fn context(&self, user: &User, scope: &Scope, anchor: &str) -> Value {
        json!([
            "catalog-v2",
            "operation-history",
            user.workspace,
            user.id,
            scope.target.id,
            scope.account(),
            scope.epoch(),
            self.thread,
            self.state,
            anchor
        ])
    }
}

fn unpack(keys: &Secrets, context: impl FnOnce(&str) -> Value, token: &str) -> Api<(f64, String)> {
    let (signature, anchor) = token.split_once('.').ok_or(CURSOR)?;
    if anchor.is_empty()
        || anchor.chars().count() > 4096
        || !keys.verify_cursor(&context(anchor), signature)
    {
        return Err(CURSOR);
    }
    let (time, id): (f64, String) = serde_json::from_str(anchor).map_err(|_| INVALID_ANCHOR)?;
    if !time.is_finite()
        || Uuid::parse_str(&id)
            .ok()
            .is_none_or(|v| v.to_string() != id)
    {
        return Err(INVALID_ANCHOR);
    }
    Ok((time, id))
}

fn pack(
    keys: &Secrets,
    context: impl FnOnce(&str) -> Value,
    updated: f64,
    id: &str,
) -> Api<String> {
    if !updated.is_finite() || Uuid::parse_str(id).ok().is_none_or(|v| v.to_string() != id) {
        return Err(INVALID_ANCHOR);
    }
    // Unlike the compact signing context, Python's JSON anchor includes a
    // space after the comma and writes integral SQLite REAL values with .0.
    let mut timestamp = format!("{updated:?}");
    if let Some((base, exponent)) = timestamp.split_once('e') {
        let exponent = exponent.parse::<i32>().map_err(|_| INVALID_ANCHOR)?;
        timestamp = format!("{base}e{exponent:+03}");
    }
    let anchor = format!(r#"[{timestamp}, "{id}"]"#);
    let signature = keys.cursor_signature(&context(&anchor));
    Ok(format!("{signature}.{anchor}"))
}

pub(super) async fn page(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(params): Query<Params>,
) -> Api {
    let query = History::parse(&params)?;
    let scope = Scope::read(&app, &user, &target).await.map_err(|error| {
        if error == STALE && query.cursor.is_some() {
            CURSOR
        } else {
            error
        }
    })?;
    let context = |value: &str| query.context(&user, &scope, value);
    let keys = &app.store.keys;
    let anchor = query
        .cursor
        .map(|token| unpack(keys, context, token))
        .transpose()?;
    let mut db = app.store.db.begin().await?;
    scope.authorize(&mut db, &app, &user).await?;
    let time = anchor.as_ref().map(|v| v.0);
    let mut rows = sqlx::query(
        "SELECT * FROM central_operations
         WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?
           AND (? IS NULL OR thread_id=?) AND (? IS NULL OR state=?)
           AND (? IS NULL OR (updated_at,operation_id)<(?,?))
         ORDER BY updated_at DESC,operation_id DESC LIMIT ?",
    )
    .bind(&target)
    .bind(&user.workspace)
    .bind(&user.id)
    .bind(scope.account())
    .bind(query.thread)
    .bind(query.thread)
    .bind(query.state)
    .bind(query.state)
    .bind(time)
    .bind(time)
    .bind(anchor.as_ref().map(|v| &v.1))
    .bind(query.limit as i64 + 1)
    .fetch_all(&mut *db)
    .await?;
    db.commit().await?;
    scope.current(&app)?;
    let next = if rows.len() > query.limit {
        rows.truncate(query.limit);
        let last = rows.last().ok_or(INVALID_ANCHOR)?;
        Some(pack(
            keys,
            context,
            last.get("updated_at"),
            last.get("operation_id"),
        )?)
    } else {
        None
    };
    Ok(Json(
        json!({"items":rows.iter().map(|row| with_diagnostics(&app, row)).collect::<Vec<_>>(),"nextCursor":next}),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn anchors_round_trip_without_changing_sqlite_real_order() {
        let keys = Secrets::new(&[1; 32], &[2; 32]).unwrap();
        let context = |v: &str| json!(["catalog-v2", "operation-history", v]);
        let id = Uuid::new_v4().to_string();
        for first in [0.00001f64, 4000.125, 1_798_400_123.000_432] {
            for step in 0..1000 {
                let value = f64::from_bits(first.to_bits() + step);
                let token = pack(&keys, context, value, &id).unwrap();
                let (time, actual) = unpack(&keys, context, &token).unwrap();
                assert_eq!((value, id.as_str()), (time, actual.as_str()));
            }
        }
    }
}
