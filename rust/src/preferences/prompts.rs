//! The prompt library belongs to a Web account, including when no SSH target exists.
use crate::{
    auth::User,
    web::{Api, App, Fault, INTERNAL, INVALID_BODY},
};
use axum::{
    Json,
    extract::{State, rejection::JsonRejection},
    http::StatusCode,
};
use serde::{Deserialize, Serialize};
use sqlx::SqliteConnection;
use std::collections::HashSet;

const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "常用提示词已在其他设备更新，请刷新后重新保存。",
);

#[derive(Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Library {
    revision: i64,
    items: Vec<String>,
}

impl Library {
    fn normalized(mut self) -> Api<Self> {
        if self.revision < 0 || self.items.len() > 20 {
            return Err(INVALID_BODY);
        }
        // Python str.strip() also removes these four ASCII separators.
        let mut seen = HashSet::with_capacity(self.items.len());
        for item in &mut self.items {
            let trimmed = item
                .trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c));
            if trimmed.is_empty() || trimmed.chars().count() > 2000 {
                return Err(INVALID_BODY);
            }
            if trimmed.len() != item.len() {
                *item = trimmed.to_owned();
            }
            if !seen.insert(item.as_str()) {
                return Err(INVALID_BODY);
            }
        }
        Ok(self)
    }
}

fn scope(user: &User) -> String {
    format!("{}:{}", user.workspace, user.id)
}

async fn current(db: &mut SqliteConnection, key: &str) -> Api<Library> {
    let row: Option<(i64, String)> =
        sqlx::query_as("SELECT revision,items FROM prompt_library WHERE scope=?")
            .bind(key)
            .fetch_optional(db)
            .await?;
    let Some((revision, raw)) = row else {
        return Ok(Library::default());
    };
    Library {
        revision,
        items: serde_json::from_str(&raw).map_err(|_| INTERNAL)?,
    }
    .normalized()
    .map_err(|_| INTERNAL)
}

pub(super) async fn read(State(app): State<App>, user: User) -> Api<Json<Library>> {
    let mut db = app.store.db.begin().await?;
    user.validate(&mut db, false).await?;
    let result = current(&mut db, &scope(&user)).await?;
    db.rollback().await?;
    Ok(Json(result))
}

async fn replace(db: &mut SqliteConnection, key: &str, mut next: Library) -> Api<Library> {
    let stored = current(db, key).await?;
    if stored.revision != next.revision {
        return Err(CONFLICT);
    }
    if stored.items == next.items {
        return Ok(stored);
    }
    next.revision = stored.revision.checked_add(1).ok_or(INTERNAL)?;
    sqlx::query(
        "INSERT INTO prompt_library(scope,revision,items) VALUES(?,?,?) \
         ON CONFLICT(scope) DO UPDATE SET revision=excluded.revision,items=excluded.items",
    )
    .bind(key)
    .bind(next.revision)
    .bind(serde_json::to_string(&next.items).map_err(|_| INTERNAL)?)
    .execute(db)
    .await?;
    Ok(next)
}

pub(super) async fn save(
    State(app): State<App>,
    user: User,
    body: Result<Json<Library>, JsonRejection>,
) -> Api<Json<Library>> {
    let next = body.map_err(|_| INVALID_BODY)?.0.normalized()?;
    let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut db, false).await?;
    let saved = replace(&mut db, &scope(&user), next).await?;
    db.commit().await?;
    Ok(Json(saved))
}

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::Connection;

    fn library(revision: i64, values: &[&str]) -> Library {
        Library {
            revision,
            items: values.iter().map(|s| (*s).to_owned()).collect(),
        }
    }

    #[test]
    fn validate_before_comparing_the_revision_and_count_trimmed_characters() {
        let limit = "🗒".repeat(2000);
        assert_eq!(
            library(0, &[&format!("\u{1c} {limit}\u{3000}")]).normalized(),
            Ok(library(0, &[&limit]))
        );
        for input in [
            library(-1, &[]),
            library(0, &["\u{1f}"]),
            library(0, &["a", " a "]),
            library(0, &[&format!("{limit}x")]),
            Library {
                revision: 0,
                items: (0..21).map(|n| n.to_string()).collect(),
            },
        ] {
            assert_eq!(input.normalized(), Err(INVALID_BODY));
        }
    }

    #[tokio::test]
    async fn stale_identical_saves_conflict_and_bad_storage_cannot_be_overwritten() {
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        sqlx::query(
            "CREATE TABLE prompt_library(scope TEXT PRIMARY KEY, revision INTEGER, items TEXT)",
        )
        .execute(&mut db)
        .await
        .unwrap();
        let initial = library(0, &["sample"]);
        let saved = replace(&mut db, "owner", initial).await.unwrap();
        assert_eq!(saved, library(1, &["sample"]));
        assert_eq!(
            replace(&mut db, "owner", library(0, &["sample"])).await,
            Err(CONFLICT)
        );
        assert_eq!(
            replace(&mut db, "owner", saved).await,
            Ok(library(1, &["sample"]))
        );
        assert_eq!(current(&mut db, "other").await, Ok(Library::default()));
        sqlx::query("UPDATE prompt_library SET revision=?")
            .bind(i64::MAX)
            .execute(&mut db)
            .await
            .unwrap();
        assert_eq!(
            replace(&mut db, "owner", library(i64::MAX, &[])).await,
            Err(INTERNAL)
        );
        assert_eq!(
            current(&mut db, "owner").await,
            Ok(library(i64::MAX, &["sample"]))
        );
        sqlx::query("UPDATE prompt_library SET items='[1]'")
            .execute(&mut db)
            .await
            .unwrap();
        assert_eq!(
            replace(&mut db, "owner", library(i64::MAX, &[])).await,
            Err(INTERNAL)
        );
    }
}
