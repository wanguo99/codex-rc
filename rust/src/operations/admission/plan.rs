//! Test adapter for plan actions. No HTTP or native plan write is enabled.
use super::*;
use sqlx::{SqlitePool, sqlite::SqliteConnectOptions};
use tokio_util::sync::CancellationToken;

type Owner = (&'static str, &'static str, &'static str);
const OWNER: Owner = ("w", "user", "account");
const OTHER: Owner = ("w", "user", "other-account");
const TOOL: (&str, &str) = ("", "plan_tool");
const RELEASE: (&str, &str) = ("original", "plan_release");

const CROSS: Fault = Fault(
    StatusCode::CONFLICT,
    "WRITE_REJECTED",
    "请先核对计划工具操作记录。",
);
const SETTINGS: Fault = Fault(
    StatusCode::CONFLICT,
    "WRITE_REJECTED",
    "此环境有待核对的计划工具设置，请先查看操作记录。",
);
const THREAD: Fault = Fault(
    StatusCode::CONFLICT,
    "WRITE_REJECTED",
    "此会话有待核对的操作，请先查看操作记录。",
);

async fn fixture() -> (tempfile::TempDir, SqlitePool, Writer) {
    let dir = tempfile::tempdir().unwrap();
    let db = SqlitePool::connect_with(
        SqliteConnectOptions::new()
            .filename(dir.path().join("synthetic.db"))
            .create_if_missing(true),
    )
    .await
    .unwrap();
    let mut tx = db.begin().await.unwrap();
    sqlx::raw_sql(include_str!("../../schema.sql"))
        .execute(&mut *tx)
        .await
        .unwrap();
    sqlx::raw_sql(
        "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
           VALUES('user','fixture','','user',1,1);
         INSERT INTO workspaces VALUES('w','user','fixture');
         INSERT INTO memberships VALUES('w','user','owner');
         INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
           VALUES('t','w','fixture','ssh','unconfigured',1),('other','w','fixture','ssh','unconfigured',1);"
    ).execute(&mut *tx).await.unwrap();
    tx.commit().await.unwrap();
    let writer = Writer::new(&db, CancellationToken::new());
    (dir, db, writer)
}

async fn submit(
    writer: &Writer,
    (thread, action): (&'static str, &'static str),
    owner: Owner,
) -> Api<()> {
    writer
        .run(move |db| {
            Box::pin(async move {
                check(db, "t", thread, action, owner).await?;
                sqlx::query(
                    "INSERT INTO central_operations
                     (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
                      created_at,updated_at,account_scope)
                     VALUES('t',?,?,?,?,?,'fixture','submitting',1,1,?)",
                )
                .bind(owner.0)
                .bind(owner.1)
                .bind(crate::store::id())
                .bind(thread)
                .bind(action)
                .bind(owner.2)
                .execute(db)
                .await?;
                Ok(())
            })
        })
        .await
}

// Pending IDs are a separate, owner-scoped projection, never a way to decide
// whether a different account has a live write. Keep this query test-only
// until the authorized plan read endpoints can supply a verified scope.
async fn pending(
    db: &SqlitePool,
    target: &str,
    owner: Owner,
    (thread, action): (&str, &str),
) -> Option<String> {
    sqlx::query_scalar(
        "SELECT operation_id FROM central_operations
         WHERE target_id=? AND workspace_id=? AND user_id=? AND account_scope=?
         AND thread_id=? AND action=? AND (state IN ('submitting','awaiting_confirmation')
           OR (state='unknown' AND reviewed_at IS NULL))
         ORDER BY updated_at DESC,operation_id DESC LIMIT 1",
    )
    .bind(target)
    .bind(owner.0)
    .bind(owner.1)
    .bind(owner.2)
    .bind(thread)
    .bind(action)
    .fetch_optional(db)
    .await
    .unwrap()
}

#[tokio::test]
async fn competing_transactions_commit_only_the_first_claim_in_either_order() {
    for (first, second, contender) in [
        (TOOL, RELEASE, OWNER),
        (RELEASE, TOOL, OWNER),
        (TOOL, RELEASE, OTHER),
        (RELEASE, TOOL, OTHER),
    ] {
        let (_dir, db, writer) = fixture().await;
        // Poll in a known order while both requests contend for the real FIFO
        // writer. No intermediate result is committed outside its transaction.
        let (a, b) =
            tokio::join!(biased; submit(&writer, first, OWNER), submit(&writer, second, contender));
        assert_eq!(a, Ok(()));
        assert_eq!(b, Err(CROSS));
        assert_eq!(
            sqlx::query_scalar::<_, String>("SELECT action FROM central_operations")
                .fetch_all(&db)
                .await
                .unwrap(),
            [first.1]
        );
        assert!(pending(&db, "t", OWNER, first).await.is_some());
        assert!(pending(&db, "t", OTHER, first).await.is_none());
        assert!(pending(&db, "other", OWNER, first).await.is_none());
        let mut reader = db.acquire().await.unwrap();
        check(&mut reader, "other", second.0, second.1, OTHER)
            .await
            .unwrap();
        drop(reader);
        writer.close().await;
        db.close().await;
    }
}

#[tokio::test]
async fn only_reviewable_unknown_settings_keep_blocking_release() {
    let (_dir, db, writer) = fixture().await;
    submit(&writer, TOOL, OWNER).await.unwrap();
    let mut reader = db.acquire().await.unwrap();
    sqlx::query("UPDATE central_operations SET state='awaiting_confirmation'")
        .execute(&mut *reader)
        .await
        .unwrap();
    assert_eq!(
        check(&mut reader, "t", "", "plan_tool", OTHER).await,
        Err(SETTINGS)
    );
    check(&mut reader, "t", "original", "plan_release", OWNER)
        .await
        .unwrap();
    sqlx::query("UPDATE central_operations SET state='unknown'")
        .execute(&mut *reader)
        .await
        .unwrap();
    assert_eq!(
        check(&mut reader, "t", "", "plan_tool", OWNER).await,
        Err(SETTINGS)
    );
    assert_eq!(
        check(&mut reader, "t", "original", "plan_release", OWNER).await,
        Err(CROSS)
    );
    for owner in [
        OTHER,
        ("w", "other-user", "account"),
        ("other-workspace", "user", "account"),
    ] {
        check(&mut reader, "t", "", "plan_tool", owner)
            .await
            .unwrap();
        check(&mut reader, "t", "original", "plan_release", owner)
            .await
            .unwrap();
        assert!(pending(&db, "t", owner, TOOL).await.is_none());
    }
    sqlx::query("UPDATE central_operations SET reviewed_at=2")
        .execute(&mut *reader)
        .await
        .unwrap();
    assert!(pending(&db, "t", OWNER, TOOL).await.is_none());
    check(&mut reader, "t", "", "plan_tool", OWNER)
        .await
        .unwrap();
    drop(reader);
    submit(&writer, RELEASE, OWNER).await.unwrap();
    writer.close().await;
    db.close().await;
}

#[tokio::test]
async fn release_blocks_its_thread_but_unknown_release_never_blocks_settings() {
    let (_dir, db, writer) = fixture().await;
    submit(&writer, RELEASE, OWNER).await.unwrap();
    submit(&writer, ("other", "plan_release"), OWNER)
        .await
        .unwrap();
    assert_eq!(
        submit(&writer, ("original", "message"), OTHER).await,
        Err(THREAD)
    );
    sqlx::query("UPDATE central_operations SET state='unknown'")
        .execute(&db)
        .await
        .unwrap();
    assert!(pending(&db, "t", OWNER, RELEASE).await.is_some());
    assert_eq!(submit(&writer, RELEASE, OWNER).await, Err(THREAD));
    submit(&writer, TOOL, OWNER).await.unwrap();
    submit(&writer, ("original", "message"), OTHER)
        .await
        .unwrap();
    writer.close().await;
    db.close().await;
}

#[tokio::test]
async fn pending_lookup_ignores_newer_completed_pages_and_breaks_ties_by_operation_id() {
    let (_dir, db, writer) = fixture().await;
    sqlx::raw_sql(
        "INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
            action,fingerprint,state,created_at,updated_at,account_scope)
         VALUES ('t','w','user','first','','plan_tool','f','unknown',1,1,'account'),
                ('t','w','user','second','','plan_tool','f','unknown',1,1,'account');
         WITH RECURSIVE seq(n) AS (VALUES(2) UNION ALL SELECT n+1 FROM seq WHERE n<152)
         INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,
            action,fingerprint,state,created_at,updated_at,account_scope)
         SELECT 't','w','user',n,'','plan_tool','f','confirmed',n,n,'account' FROM seq;",
    )
    .execute(&db)
    .await
    .unwrap();
    assert_eq!(
        pending(&db, "t", OWNER, TOOL).await.as_deref(),
        Some("second")
    );
    assert_eq!(submit(&writer, RELEASE, OWNER).await, Err(CROSS));
    sqlx::query("UPDATE central_operations SET reviewed_at=200 WHERE operation_id='second'")
        .execute(&db)
        .await
        .unwrap();
    assert_eq!(
        pending(&db, "t", OWNER, TOOL).await.as_deref(),
        Some("first")
    );
    writer.close().await;
    db.close().await;
}
