//! Synthetic journal shared by admission and recovery tests.
use super::Writer;
use sqlx::{SqlitePool, sqlite::SqliteConnectOptions};
use tokio_util::sync::CancellationToken;

pub(super) async fn fixture() -> (tempfile::TempDir, SqlitePool, Writer) {
    let dir = tempfile::tempdir().unwrap();
    let db = SqlitePool::connect_with(
        SqliteConnectOptions::new()
            .filename(dir.path().join("synthetic.db"))
            .create_if_missing(true),
    )
    .await
    .unwrap();
    let mut tx = db.begin().await.unwrap();
    sqlx::raw_sql(include_str!("../schema.sql"))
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
