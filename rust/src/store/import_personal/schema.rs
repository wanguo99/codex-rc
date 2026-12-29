//! The Python database is unversioned. Match its complete known schema before
//! reading any rows. Never execute SQL from the source's sqlite_schema.
use super::INVALID;
use anyhow::{Context, Result, ensure};
use sqlx::{Connection, SqliteConnection};
use std::path::Path;

// SQLite strips IF NOT EXISTS when storing the definitions in personal.py.
pub(super) const PYTHON_SCHEMA: &str = "
CREATE TABLE appearance(
    workspace TEXT, user TEXT, data TEXT NOT NULL, PRIMARY KEY(workspace,user));
CREATE TABLE session_menus(
    workspace TEXT NOT NULL, user TEXT NOT NULL, shortcuts TEXT NOT NULL, action_order TEXT NOT NULL,
    PRIMARY KEY(workspace,user));
CREATE TABLE plan_preferences(
    workspace TEXT NOT NULL, user TEXT NOT NULL, stage_order TEXT NOT NULL,
    PRIMARY KEY(workspace,user));
CREATE TABLE chat_controls(
    workspace TEXT NOT NULL, user TEXT NOT NULL, swipe_left TEXT NOT NULL, buttons TEXT NOT NULL,
    PRIMARY KEY(workspace,user));
CREATE TABLE reading(
    target TEXT, scope TEXT, thread TEXT, archived INTEGER,
    revision INTEGER NOT NULL, mark TEXT, PRIMARY KEY(target,scope,thread,archived));
CREATE TABLE thread_terminals(
    target TEXT, binding TEXT, thread TEXT, scope TEXT, slot INTEGER,
    instance TEXT NOT NULL, state TEXT NOT NULL, confirmed_at INTEGER NOT NULL,
    PRIMARY KEY(target,binding,thread,scope,slot));
CREATE TABLE thread_plans(
    target TEXT, binding TEXT, thread TEXT, scope TEXT,
    confirmed_at INTEGER NOT NULL, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL,
    PRIMARY KEY(target,binding,thread,scope));
CREATE TABLE thread_dismissals(
    target TEXT, binding TEXT, thread TEXT, scope TEXT, marker BLOB NOT NULL,
    PRIMARY KEY(target,binding,thread,scope,marker));
CREATE TABLE thread_mute_owners(
    workspace TEXT, user TEXT, target TEXT, thread TEXT, scope TEXT NOT NULL,
    PRIMARY KEY(workspace,user,target,thread));
CREATE TABLE thread_deletions(
    target TEXT, scope TEXT, thread TEXT, workspace TEXT NOT NULL, user TEXT NOT NULL,
    epoch TEXT NOT NULL, pending INTEGER NOT NULL, PRIMARY KEY(target,scope,thread));
CREATE INDEX thread_deletions_pending
    ON thread_deletions(pending) WHERE pending=1;";

fn normalized(sql: &str) -> String {
    sql.split_ascii_whitespace().collect::<Vec<_>>().join(" ")
}

pub(super) async fn python(db: &mut SqliteConnection) -> Result<()> {
    let version: i64 = sqlx::query_scalar("PRAGMA user_version")
        .fetch_one(&mut *db)
        .await?;
    let app: i64 = sqlx::query_scalar("PRAGMA application_id")
        .fetch_one(&mut *db)
        .await?;
    ensure!(version == 0 && app == 0, INVALID);
    let definitions: Vec<String> =
        sqlx::query_scalar("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL LIMIT 12")
            .fetch_all(&mut *db)
            .await?;
    let mut actual: Vec<_> = definitions.iter().map(|s| normalized(s)).collect();
    let mut expected: Vec<_> = PYTHON_SCHEMA
        .split_terminator(';')
        .map(normalized)
        .collect();
    expected.sort_unstable();
    actual.sort_unstable();
    ensure!(actual == expected, INVALID);
    let health: String = sqlx::query_scalar("PRAGMA integrity_check(1)")
        .fetch_one(&mut *db)
        .await?;
    ensure!(health == "ok", INVALID);
    // Python's older nullable keys permit NULL and non-integral SQLite
    // storage classes. The Rust reader must never mistake these for zero.
    // Pending deletions may still have data while cleanup is in flight.
    let inconsistent: bool = sqlx::query_scalar(
        "WITH saved AS (
            SELECT target,scope,thread FROM reading
            UNION ALL SELECT target,scope,thread FROM thread_plans
            UNION ALL SELECT target,scope,thread FROM thread_terminals
            UNION ALL SELECT target,scope,thread FROM thread_dismissals
            UNION ALL SELECT target,scope,thread FROM thread_mute_owners
         )
         SELECT EXISTS(SELECT 1 FROM reading WHERE typeof(archived)!='integer'
                  OR typeof(revision)!='integer')
         OR EXISTS(SELECT 1 FROM saved JOIN thread_deletions USING(target,scope,thread)
                   WHERE pending=0)",
    )
    .fetch_one(db)
    .await?;
    ensure!(!inconsistent, INVALID);
    Ok(())
}

// Attach only the validated private snapshot. Explicit columns keep Python's
// payloads, including nullable reading marks and opaque account digests, intact.
pub(super) async fn transfer(db: &mut SqliteConnection, snapshot: &Path) -> Result<()> {
    sqlx::raw_sql("PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY;")
        .execute(&mut *db)
        .await?;
    sqlx::query("ATTACH DATABASE ? AS legacy")
        .bind(snapshot.to_str().context(INVALID)?)
        .execute(&mut *db)
        .await?;
    let mut tx = db.begin().await?;
    sqlx::raw_sql("
INSERT INTO main.appearance(workspace,user,data)
    SELECT workspace,user,data FROM legacy.appearance ORDER BY rowid;
INSERT INTO main.session_menus(workspace,user,shortcuts,action_order)
    SELECT workspace,user,shortcuts,action_order FROM legacy.session_menus ORDER BY rowid;
INSERT INTO main.plan_preferences(workspace,user,stage_order)
    SELECT workspace,user,stage_order FROM legacy.plan_preferences ORDER BY rowid;
INSERT INTO main.chat_controls(workspace,user,swipe_left,buttons)
    SELECT workspace,user,swipe_left,buttons FROM legacy.chat_controls ORDER BY rowid;
INSERT INTO main.reading(target,scope,thread,archived,revision,mark)
    SELECT target,scope,thread,archived,revision,mark FROM legacy.reading ORDER BY rowid;
INSERT INTO main.thread_terminals(target,binding,thread,scope,slot,instance,state,confirmed_at)
    SELECT target,binding,thread,scope,slot,instance,state,confirmed_at FROM legacy.thread_terminals ORDER BY rowid;
INSERT INTO main.thread_plans(target,binding,thread,scope,confirmed_at,nonce,ciphertext)
    SELECT target,binding,thread,scope,confirmed_at,nonce,ciphertext FROM legacy.thread_plans ORDER BY rowid;
INSERT INTO main.thread_dismissals(target,binding,thread,scope,marker)
    SELECT target,binding,thread,scope,marker FROM legacy.thread_dismissals ORDER BY rowid;
INSERT INTO main.thread_mute_owners(workspace,user,target,thread,scope)
    SELECT workspace,user,target,thread,scope FROM legacy.thread_mute_owners ORDER BY rowid;
INSERT INTO main.thread_deletions(target,scope,thread,workspace,user,epoch,pending)
    SELECT target,scope,thread,workspace,user,epoch,pending FROM legacy.thread_deletions ORDER BY rowid;")
        .execute(&mut *tx).await?;
    tx.commit().await?;
    sqlx::query("DETACH DATABASE legacy").execute(db).await?;
    Ok(())
}
