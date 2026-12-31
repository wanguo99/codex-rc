use super::*;
use crate::operations::fixture::fixture;

async fn pending(pool: &SqlitePool, target: &str, op: &str, executor: &str, state: &str) {
    sqlx::query(
        "INSERT INTO central_operations
        (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
         created_at,updated_at,origin_epoch,executor_id)
        VALUES(?,'w','user',?,'thread','interaction','digest',?,1,40,'epoch',?)",
    )
    .bind(target)
    .bind(op)
    .bind(state)
    .bind(executor)
    .execute(pool)
    .await
    .unwrap();
}

async fn status(pool: &SqlitePool, id: &str) -> String {
    sqlx::query_scalar("SELECT state FROM central_operations WHERE operation_id=?")
        .bind(id)
        .fetch_one(pool)
        .await
        .unwrap()
}

async fn batch(pool: &SqlitePool) {
    sqlx::raw_sql(
        "INSERT INTO central_batches VALUES('t','batch','w','user','device','account',
            'epoch','gone','archive','fingerprint',2,1);
         INSERT INTO central_batch_members VALUES
            ('t','batch',0,'first','member-a','digest','pending',1),
            ('t','batch',1,'second','member-b','digest','rejected',1);",
    )
    .execute(pool)
    .await
    .unwrap();
}

#[tokio::test]
async fn each_pass_is_bounded_and_only_abandoned_executors_expire() {
    let (_dir, pool, writer) = fixture().await;
    let journal = Arc::new(Journal::default());
    let live = journal.enter().unwrap();
    pending(&pool, "t", "active", &live.id, "submitting").await;
    pending(&pool, "t", "fresh", "gone", "awaiting_confirmation").await;
    pending(&pool, "other", "separate", "gone", "submitting").await;
    batch(&pool).await;
    sqlx::query(
        "WITH RECURSIVE items(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM items WHERE n<129)
         INSERT INTO central_operations
           (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
            created_at,updated_at,origin_epoch,executor_id)
         SELECT 't','w','user','orphan-'||n,'thread','message','digest','submitting',
            1,1,'old','dead-'||n FROM items",
    )
    .execute(&pool)
    .await
    .unwrap();
    let decisions = "SELECT decision FROM central_batch_members ORDER BY position";
    for (expected, count) in [(64, 64), (64, 128), (2, 129), (0, 129)] {
        assert_eq!(
            journal
                .recover(&pool, &writer, Some("t"), 99.999)
                .await
                .unwrap(),
            expected
        );
        let settled: i64 =
            sqlx::query_scalar("SELECT count(*) FROM central_operations WHERE state='unknown'")
                .fetch_one(&pool)
                .await
                .unwrap();
        assert_eq!(settled, count);
        if expected == 64 {
            tokio::time::timeout(Duration::from_secs(1), journal.recovery.wake.notified())
                .await
                .unwrap();
        }
    }
    assert_eq!(
        sqlx::query_scalar::<_, String>(decisions)
            .fetch_all(&pool)
            .await
            .unwrap(),
        ["skipped", "rejected"]
    );
    assert_eq!(status(&pool, "active").await, "submitting");
    assert_eq!(status(&pool, "fresh").await, "awaiting_confirmation");
    assert_eq!(status(&pool, "separate").await, "submitting");
    assert_eq!(
        journal.recover(&pool, &writer, None, 100.0).await.unwrap(),
        2
    );
    assert_eq!(status(&pool, "fresh").await, "unknown");
    assert_eq!(status(&pool, "separate").await, "unknown");
    drop(live);
    assert_eq!(
        journal.recover(&pool, &writer, None, 100.0).await.unwrap(),
        1
    );
    assert_eq!(status(&pool, "active").await, "unknown");
}

#[tokio::test]
async fn stale_selection_cannot_retire_a_new_executor_epoch_or_fresh_confirmation() {
    let (_dir, pool, _writer) = fixture().await;
    let journal = Arc::new(Journal::default());
    for id in ["executor", "epoch", "time", "done", "legacy", "action"] {
        pending(&pool, "t", id, "old", "awaiting_confirmation").await;
    }
    batch(&pool).await;
    sqlx::query("UPDATE central_operations SET executor_id=NULL,origin_epoch=NULL WHERE operation_id='legacy'")
        .execute(&pool).await.unwrap();
    let rows = journal.candidates(&pool, None, 100.0).await.unwrap();
    assert_eq!(rows.len(), 7);
    let mut db = pool.acquire().await.unwrap();
    sqlx::raw_sql(
        "UPDATE central_operations SET executor_id='new' WHERE operation_id='executor';
         UPDATE central_operations SET action='archive' WHERE operation_id='action';
         UPDATE central_operations SET origin_epoch='new' WHERE operation_id='epoch';
         UPDATE central_operations SET updated_at=99 WHERE operation_id='time';
         UPDATE central_operations SET state='confirmed' WHERE operation_id='done';
         UPDATE central_batches SET executor_id='new';",
    )
    .execute(&mut *db)
    .await
    .unwrap();
    Journal::settle(&mut db, &rows).await.unwrap();
    let statuses: Vec<String> =
        sqlx::query_scalar("SELECT state FROM central_operations ORDER BY operation_id")
            .fetch_all(&mut *db)
            .await
            .unwrap();
    assert_eq!(
        statuses,
        [
            "awaiting_confirmation",
            "confirmed",
            "awaiting_confirmation",
            "awaiting_confirmation",
            "unknown",
            "awaiting_confirmation"
        ]
    );
    assert_eq!(
        sqlx::query_scalar::<_, String>(
            "SELECT decision FROM central_batch_members WHERE position=0"
        )
        .fetch_one(&mut *db)
        .await
        .unwrap(),
        "pending"
    );
}

fn submit(journal: &Journal, id: &str) {
    journal.recovery.state.lock().unwrap().claims.insert(
        ("t".into(), id.into()),
        Claim {
            thread: "thread".into(),
            executor: "exec".into(),
            epoch: "epoch".into(),
            outcome: None,
        },
    );
}

fn resolve(journal: &Journal, id: &str) {
    journal.resolved(
        "t",
        "thread",
        Submission {
            operation: id.into(),
            executor: "exec".into(),
            epoch: "epoch".into(),
        },
    );
}

#[tokio::test]
async fn matching_native_evidence_wins_before_http_finish_and_survives_storage_errors() {
    let (_dir, pool, writer) = fixture().await;
    let journal = Arc::new(Journal::default());
    for id in ["confirmed", "lost"] {
        pending(&pool, "t", id, "exec", "submitting").await;
        submit(&journal, id);
    }
    journal.disconnected("t", "previous");
    resolve(&journal, "confirmed");
    journal.disconnected("t", "epoch");
    resolve(&journal, "lost");
    sqlx::query(
        "CREATE TRIGGER refuse_update BEFORE UPDATE ON central_operations
        BEGIN SELECT RAISE(ABORT,'fixture'); END",
    )
    .execute(&pool)
    .await
    .unwrap();
    assert!(
        journal
            .recover(&pool, &writer, Some("t"), 100.0)
            .await
            .is_err()
    );
    assert!(journal.ensure_healthy().is_err());
    assert_eq!(journal.recovery.state.lock().unwrap().claims.len(), 2);
    sqlx::query("DROP TRIGGER refuse_update")
        .execute(&pool)
        .await
        .unwrap();
    journal.failed("other", None);
    assert_eq!(
        journal
            .recover(&pool, &writer, Some("t"), 100.0)
            .await
            .unwrap(),
        2
    );
    assert!(journal.ensure_healthy().is_err());
    assert_eq!(
        journal
            .recover(&pool, &writer, Some("other"), 100.0)
            .await
            .unwrap(),
        0
    );
    journal.ensure_healthy().unwrap();
    assert!(journal.recovery.state.lock().unwrap().claims.is_empty());
    let result = sqlx::query(
        "UPDATE central_operations SET state='awaiting_confirmation'
        WHERE target_id='t' AND executor_id='exec' AND state='submitting'",
    )
    .execute(&pool)
    .await
    .unwrap();
    assert_eq!(result.rows_affected(), 0);
    assert_eq!(status(&pool, "confirmed").await, "confirmed");
    assert_eq!(status(&pool, "lost").await, "unknown");
}
