//! Read-only authorization preview shared by offline upgrade and restore.
//! The caller owns the source instance lock and the private staging directory.
use super::{SCHEMA, backup, key_status, platform, present, snapshot};
use anyhow::{Context, Result, anyhow, ensure};
use futures_util::TryStreamExt;
use ring::hmac;
use serde::Serialize;
use serde_json::{Value, json};
use sqlx::{Connection, Row, SqliteConnection, TypeInfo, ValueRef, sqlite::SqliteRow};
use std::{
    cmp::Ordering,
    collections::{BTreeSet, HashSet},
    path::Path,
};

pub(crate) mod apply;

type Conflicts = BTreeSet<&'static str>;

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct Changes {
    disabled_users: usize,
    departed_users: usize,
    disabled_targets: usize,
    revoked_bindings: usize,
    removed_grants: usize,
    // Only the explicit reconciliation command records the rows to revoke.
    #[serde(skip)]
    edits: Option<apply::Edits>,
}

fn identity(path: &Path) -> Result<(u64, u64)> {
    platform::check_private(path.parent().context("Missing database directory")?, true)?;
    platform::check_private(path, false)?;
    snapshot::identity(path)
}

fn root(path: &Path) -> Result<hmac::Key> {
    let dir = path.parent().context("Missing database directory")?;
    let key = backup::key(&dir.join("session-key"))?;
    Ok(hmac::Key::new(hmac::HMAC_SHA256, &key))
}

async fn reader(path: &Path) -> Result<SqliteConnection> {
    let sidecar = |suffix: &str| {
        let mut name = path.as_os_str().to_owned();
        name.push(suffix);
        present(Path::new(&name))
    };
    // Immutable mode ignores the WAL. Use a normal read transaction for an
    // existing WAL pair, never create a missing index or recover a journal.
    if sidecar("-wal")? {
        ensure!(
            sidecar("-shm")? && !sidecar("-journal")?,
            "Incomplete SQLite snapshot"
        );
        snapshot::reader(path).await
    } else {
        key_status::open(path).await
    }
}

struct Layout {
    version: i64,
    tables: HashSet<String>,
    state: Option<String>,
}

async fn layout(db: &mut SqliteConnection, staged: bool) -> Result<Layout> {
    let version = sqlx::query_scalar("PRAGMA user_version")
        .fetch_one(&mut *db)
        .await?;
    let app: i64 = sqlx::query_scalar("PRAGMA application_id")
        .fetch_one(&mut *db)
        .await?;
    ensure!(
        app == 0x43524332 && (super::migrations::BASE..=SCHEMA).contains(&version),
        "Unsupported Codex RC recovery schema."
    );
    let tables: HashSet<String> = sqlx::query_scalar::<_, String>(
        "SELECT name FROM pragma_table_list WHERE schema='main' AND type='table'",
    )
    .fetch_all(&mut *db)
    .await?
    .into_iter()
    .collect();
    for table in [
        "users",
        "environment_requests",
        "targets",
        "approved_bindings",
        "socket_claims",
        "target_credentials",
        "target_passwords",
        "target_grants",
        "revocations",
        "web_sessions",
        "central_operations",
        "native_interaction_claims",
        "web_auth_key",
        "vault_manifest",
        "socket_policy",
        "connection_attempts",
    ] {
        ensure!(tables.contains(table), "Missing recovery dependency");
    }
    ensure!(
        (version < 22
            || tables.contains("central_batches") && tables.contains("central_batch_members"))
            && (version < 23 || tables.contains("target_recovery")),
        "Missing recovery history"
    );
    // Preview has no request-removal counter and does not merge the ledger.
    // Validate both projections without changing requests or revocation times.
    for sql in [
        "SELECT kind,object_id,revoked FROM revocations LIMIT 0",
        "SELECT id,user_id FROM environment_requests LIMIT 0",
    ] {
        sqlx::query(sql).execute(&mut *db).await?;
    }
    let checkpoint: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE name='restore_checkpoint' COLLATE NOCASE)",
    )
    .fetch_one(&mut *db)
    .await?;
    let state = if checkpoint {
        ensure!(
            tables.contains("restore_checkpoint"),
            "Invalid recovery checkpoint."
        );
        let state: String = sqlx::query_scalar(
            "SELECT state FROM restore_checkpoint WHERE id=1 AND typeof(checkpoint)='text'
             AND length(checkpoint)>0 AND state IN ('isolated','released')
             AND (SELECT count(*) FROM restore_checkpoint)=1",
        )
        .fetch_optional(&mut *db)
        .await?
        .context("Invalid recovery checkpoint.")?;
        ensure!(
            staged || state == "released",
            "An isolated recovery cannot be the current authority."
        );
        Some(state)
    } else {
        ensure!(
            !staged,
            "Expected a staged recovery with a quarantine checkpoint."
        );
        None
    };
    Ok(Layout {
        version,
        tables,
        state,
    })
}

// Compare the actual SQLite values. Text conversion would collapse blobs,
// NULLs and distinct timestamps, and JSON would expose credential material.
fn same_row(left: &SqliteRow, right: &SqliteRow) -> Result<bool> {
    if left.len() != right.len() {
        return Ok(false);
    }
    for i in 0..left.len() {
        let a = left.try_get_raw(i)?;
        let b = right.try_get_raw(i)?;
        let same = if a.is_null() || b.is_null() {
            a.is_null() && b.is_null()
        } else {
            match (a.type_info().name(), b.type_info().name()) {
                ("TEXT", "TEXT") => left.try_get::<&str, _>(i)? == right.try_get::<&str, _>(i)?,
                ("BLOB", "BLOB") => left.try_get::<&[u8], _>(i)? == right.try_get::<&[u8], _>(i)?,
                ("INTEGER", "INTEGER") => {
                    left.try_get::<i64, _>(i)? == right.try_get::<i64, _>(i)?
                }
                ("REAL", "REAL") => left.try_get::<f64, _>(i)? == right.try_get::<f64, _>(i)?,
                ("INTEGER", "REAL") | ("REAL", "INTEGER") => {
                    let (integer, real) = if a.type_info().name() == "INTEGER" {
                        (left, right)
                    } else {
                        (right, left)
                    };
                    let n: f64 = real.try_get(i)?;
                    n.fract() == 0.0 && n as i128 == i128::from(integer.try_get::<i64, _>(i)?)
                }
                _ => false,
            }
        };
        if !same {
            return Ok(false);
        }
    }
    Ok(true)
}

async fn same_history(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    source: &'static str,
    staged: &'static str,
) -> Result<bool> {
    let mut left = sqlx::query(source).fetch(src);
    let mut right = sqlx::query(staged).fetch(dst);
    loop {
        match (left.try_next().await?, right.try_next().await?) {
            (None, None) => return Ok(true),
            (Some(a), Some(b)) if same_row(&a, &b)? => {}
            _ => return Ok(false),
        }
    }
}

// Compare under both transaction locks before any revocations. An offline
// upgrade derives its checks from the still-intact copy. Applying revocations
// may then remove bindings and credentials, but never clears a pending check.
async fn compare_import_checks(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    source: &Layout,
    staged: &Layout,
    conflicts: &mut Conflicts,
) -> Result<()> {
    let recorded = |layout: &Layout| {
        if layout.tables.contains("restore_connection_checks") {
            "SELECT workspace_id,user_id,target_id FROM restore_connection_checks ORDER BY 1,2,3"
        } else {
            "SELECT NULL,NULL,NULL WHERE 0"
        }
    };
    let matches = if source.version < staged.version && staged.version == SCHEMA {
        let mut sql = sqlx::QueryBuilder::<sqlx::Sqlite>::new("WITH expected AS (");
        sql.push(super::migrations::IMPORT_CHECK_CANDIDATES)
            .push("), recorded AS (")
            .push(recorded(staged))
            .push(
                ")
             SELECT NOT EXISTS(SELECT * FROM expected EXCEPT SELECT * FROM recorded)
                AND NOT EXISTS(SELECT * FROM recorded EXCEPT SELECT * FROM expected)
                AND (SELECT count(*) FROM expected)=(SELECT count(*) FROM recorded)",
            );
        sql.build_query_scalar().fetch_one(dst).await?
    } else {
        same_history(src, dst, recorded(source), recorded(staged)).await?
    };
    if !matches {
        conflicts.insert("restore_connection_checks");
    }
    Ok(())
}

async fn compare_history(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    source: &Layout,
    staged: &Layout,
    conflicts: &mut Conflicts,
) -> Result<()> {
    if source.version >= 23 && staged.version < 23 {
        conflicts.insert("target_recovery");
    }
    if source.version >= 22 && staged.version < 22 {
        conflicts.insert("operation_schema");
    }
    const EMPTY: &str = "SELECT 1 WHERE 0";
    for (name, since, sql) in [
        (
            "target_recovery",
            23,
            "SELECT * FROM target_recovery ORDER BY workspace_id,user_id,target_id",
        ),
        (
            "connection_attempts",
            18,
            "SELECT target_id,operation_id,created_at,verified_at,error_code
          FROM connection_attempts ORDER BY target_id,rowid",
        ),
        (
            "socket_policy",
            18,
            "SELECT * FROM socket_policy ORDER BY id",
        ),
        ("web_auth_key", 18, "SELECT * FROM web_auth_key ORDER BY id"),
        (
            "vault_manifest",
            18,
            "SELECT * FROM vault_manifest ORDER BY id",
        ),
        (
            "native_interaction_claims",
            18,
            "SELECT * FROM native_interaction_claims ORDER BY fingerprint",
        ),
        (
            "central_batches",
            22,
            "SELECT * FROM central_batches ORDER BY target_id,batch_id",
        ),
        (
            "central_batch_members",
            22,
            "SELECT * FROM central_batch_members ORDER BY target_id,batch_id,position",
        ),
        (
            "local_legacy_operations",
            19,
            "SELECT * FROM local_legacy_operations ORDER BY user_id,operation_id",
        ),
        (
            "local_legacy_sources",
            19,
            "SELECT * FROM local_legacy_sources ORDER BY source_key",
        ),
    ] {
        // The legacy import tables are optional. Missing pre-migration
        // history compares as an empty ledger, never as an unchecked one.
        let select = |layout: &Layout| {
            if layout.version >= since && layout.tables.contains(name) {
                sql
            } else {
                EMPTY
            }
        };
        if !same_history(src, dst, select(source), select(staged)).await? {
            conflicts.insert(name);
        }
    }
    macro_rules! operations {
        ($executor:literal, $state:expr) => {
            concat!(
                "SELECT target_id,operation_id,workspace_id,user_id,thread_id,action,fingerprint,
                     created_at,reviewed_at,account_scope,actor_device,origin_epoch,",
                $executor,
                ",",
                $state,
                " FROM central_operations ORDER BY target_id,operation_id"
            )
        };
    }
    // Only staging may change unresolved delivery to unknown. updated_at
    // changes during this transition and is not part of the Python projection.
    let current = if source.version < 22 {
        operations!(
            "NULL",
            concat!(
                "CASE WHEN ",
                interrupted_operations!(legacy),
                " THEN 'unknown' ELSE state END"
            )
        )
    } else {
        operations!(
            "executor_id",
            concat!(
                "CASE WHEN ",
                interrupted_operations!(),
                " THEN 'unknown' ELSE state END"
            )
        )
    };
    let restored = if staged.version < 22 {
        operations!("NULL", "state")
    } else {
        operations!("executor_id", "state")
    };
    if !same_history(src, dst, current, restored).await? {
        conflicts.insert("central_operations");
    }
    if sqlx::query("SELECT 1 FROM web_sessions LIMIT 1")
        .fetch_optional(dst)
        .await?
        .is_some()
    {
        conflicts.insert("restored_devices_active");
    }
    Ok(())
}

// Merge by the leading text primary key columns. Only staged objects can
// regain access, so a source-only row is never a change to the staged copy.
async fn staged_rows(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    sql: &'static str,
    columns: usize,
    mut visit: impl FnMut(&SqliteRow, Option<&SqliteRow>) -> Result<()>,
) -> Result<()> {
    let compare = |a: &SqliteRow, b: &SqliteRow| -> Result<Ordering> {
        for i in 0..columns {
            let order = a.try_get::<&str, _>(i)?.cmp(b.try_get::<&str, _>(i)?);
            if order != Ordering::Equal {
                return Ok(order);
            }
        }
        Ok(Ordering::Equal)
    };
    let mut source = sqlx::query(sql).fetch(src);
    let mut staged = sqlx::query(sql).fetch(dst);
    let mut current = source.try_next().await?;
    while let Some(row) = staged.try_next().await? {
        let matched = loop {
            let Some(now) = &current else { break None };
            match compare(now, &row)? {
                Ordering::Less => current = source.try_next().await?,
                Ordering::Equal => break current.take(),
                Ordering::Greater => break None,
            }
        };
        visit(&row, matched.as_ref())?;
        if matched.is_some() {
            current = source.try_next().await?;
        }
    }
    Ok(())
}

async fn reconcile_users(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    changes: &mut Changes,
    conflicts: &mut Conflicts,
) -> Result<HashSet<String>> {
    fn credentials(row: &SqliteRow) -> Result<(&str, &str, &str, i64)> {
        Ok((
            row.try_get("username")?,
            row.try_get("password_hash")?,
            row.try_get("platform_role")?,
            row.try_get("must_change_password")?,
        ))
    }
    let mut blocked = HashSet::new();
    staged_rows(
        src,
        dst,
        "SELECT id,username,password_hash,platform_role,must_change_password,enabled,
            departed_at IS NOT NULL AS departed,departed_at FROM users ORDER BY id",
        1,
        |user, current| {
            let enabled: bool = user.try_get("enabled")?;
            if let Some(now) = current
                && now.try_get::<bool, _>("enabled")?
            {
                if enabled && credentials(user)? != credentials(now)? {
                    conflicts.insert("account_credentials_or_role");
                }
                return Ok(());
            }
            blocked.insert(user.try_get::<String, _>("id")?);
            let departed = match current {
                Some(now) => now.try_get::<bool, _>("departed")?,
                None => true,
            };
            if !enabled && (!departed || user.try_get::<bool, _>("departed")?) {
                return Ok(());
            }
            if user.try_get::<&str, _>("platform_role")? == "admin" {
                conflicts.insert("administrator_succession");
                return Ok(());
            }
            if departed {
                changes.departed_users += 1;
            } else {
                changes.disabled_users += 1;
            }
            if let Some(edits) = &mut changes.edits {
                edits.close(user, current, departed)?;
            }
            Ok(())
        },
    )
    .await?;
    Ok(blocked)
}

async fn reconcile_targets(
    src: &mut SqliteConnection,
    dst: &mut SqliteConnection,
    users: &HashSet<String>,
    changes: &mut Changes,
) -> Result<()> {
    let mut blocked = HashSet::new();
    // Each binding has at most one socket claim and at most one of each
    // credential. Compare entire records, including their nonces and versions.
    staged_rows(
        src,
        dst,
        "SELECT b.id,b.user_id,b.target_id,b.*,s.binding_id,s.socket_id,k.*,p.*
         FROM approved_bindings b
         LEFT JOIN socket_claims s ON s.binding_id=b.id
         LEFT JOIN target_credentials k ON b.target_id!='' AND k.target_id=b.target_id
         LEFT JOIN target_passwords p ON b.target_id!='' AND p.target_id=b.target_id
         WHERE b.enabled=1 ORDER BY b.id",
        1,
        |binding, current| {
            if !users.contains(binding.try_get::<&str, _>(1)?)
                && let Some(now) = current
                && same_row(binding, now)?
            {
                return Ok(());
            }
            changes.revoked_bindings += 1;
            if let Some(edits) = &mut changes.edits {
                edits.bindings.push(binding.try_get(0)?);
            }
            if let Some(id) = binding
                .try_get::<Option<&str>, _>(2)?
                .filter(|s| !s.is_empty())
            {
                blocked.insert(id.to_owned());
            }
            Ok(())
        },
    )
    .await?;
    staged_rows(
        src,
        dst,
        "SELECT id,workspace_id FROM targets WHERE status!='disabled' ORDER BY id",
        1,
        |target, current| {
            if let Some(now) = current
                && same_row(target, now)?
            {
                return Ok(());
            }
            blocked.insert(target.try_get::<String, _>("id")?);
            Ok(())
        },
    )
    .await?;
    changes.disabled_targets = blocked.len();
    staged_rows(
        src,
        dst,
        "SELECT workspace_id,target_id,user_id,role FROM target_grants
         ORDER BY workspace_id,target_id,user_id",
        3,
        |grant, current| {
            if !users.contains(grant.try_get::<&str, _>("user_id")?)
                && !blocked.contains(grant.try_get::<&str, _>("target_id")?)
                && let Some(now) = current
                && same_row(grant, now)?
            {
                return Ok(());
            }
            changes.removed_grants += 1;
            if let Some(edits) = &mut changes.edits {
                edits.grant(grant)?;
            }
            Ok(())
        },
    )
    .await?;
    if let Some(edits) = &mut changes.edits {
        edits.targets = blocked;
    }
    Ok(())
}

async fn compare(source_db: &Path, staged_db: &Path) -> Result<Value> {
    let source_id = identity(source_db)?;
    let staged_id = identity(staged_db)?;
    ensure!(
        source_id != staged_id,
        "Reconciliation requires distinct source and restored databases."
    );
    let context = b"codex-rc:recovery:identity";
    let proof = hmac::sign(&root(source_db)?, context);
    hmac::verify(&root(staged_db)?, context, proof.as_ref())
        .map_err(|_| anyhow!("Current and staged Codex RC identities differ."))?;
    let mut current = reader(source_db).await?;
    let mut restored = reader(staged_db).await?;
    let mut src = current.begin().await?;
    let mut dst = restored.begin().await?;
    let source = layout(&mut src, false).await?;
    let staged = layout(&mut dst, true).await?;
    // The prepare-upgrade preview retains its narrower version contract.
    ensure!(
        source.version >= 21 && staged.version == SCHEMA,
        "Unsupported Codex RC upgrade schema."
    );
    let mut conflicts = Conflicts::new();
    let mut changes = Changes::default();
    compare_import_checks(&mut src, &mut dst, &source, &staged, &mut conflicts).await?;
    compare_history(&mut src, &mut dst, &source, &staged, &mut conflicts).await?;
    let blocked = reconcile_users(&mut src, &mut dst, &mut changes, &mut conflicts).await?;
    reconcile_targets(&mut src, &mut dst, &blocked, &mut changes).await?;
    dst.rollback().await?;
    src.rollback().await?;
    restored.close().await?;
    current.close().await?;
    ensure!(
        source_id == identity(source_db)? && staged_id == identity(staged_db)?,
        "Recovery input was replaced"
    );
    Ok(json!({"authorization":staged.state, "conflicts":conflicts, "changes":changes}))
}

pub(crate) async fn preview(source_db: &Path, staged_db: &Path) -> Result<Value> {
    compare(source_db, staged_db).await.map_err(|error| {
        // Neither SQLite diagnostics nor private filesystem paths belong in the report.
        if error.is::<sqlx::Error>() || error.is::<std::io::Error>() {
            anyhow!("Cannot inspect private reconciliation databases")
        } else {
            error
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::store::{DB_FILE, migrations};
    use sqlx::sqlite::SqliteConnectOptions;
    use std::{fs, path::PathBuf};

    const FIXTURE: &str = "
        INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
        VALUES ('a','owner','fixture','admin',1,1), ('u','member','fixture','user',1,1);
        INSERT INTO workspaces SELECT 'w-'||id,id,'fixture' FROM users;
        INSERT INTO memberships SELECT id,owner_id,'owner' FROM workspaces;
        INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
        VALUES ('t','w-u','fixture','ssh','unconfigured',1);
        INSERT INTO target_grants VALUES ('w-u','t','u','owner');
        INSERT INTO approved_bindings VALUES
            ('b','w-u','u','fixture','127.0.0.1',22,'fixture','/fixture/control','synthetic',1,'t',1);
        INSERT INTO socket_claims VALUES ('socket','b');
        INSERT INTO target_passwords VALUES ('t','b','w-u','u','1',X'00',X'0102',1,1);
        INSERT INTO target_credentials VALUES ('t','b','w-u','u',1,'public_only','fixture',NULL,NULL,1,1);
        INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,thread_id,action,
            fingerprint,state,created_at,updated_at)
        VALUES ('t','w-u','u','op','thread','archive','fixture','unknown',1,1);";
    const CHECKPOINT: &str = "
        CREATE TABLE restore_checkpoint (id INTEGER PRIMARY KEY CHECK(id=1),checkpoint TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('isolated','released')));
        INSERT INTO restore_checkpoint VALUES (1,'fixture','isolated');";
    const HISTORY: &str = "
        INSERT INTO central_batches VALUES
            ('t','batch','w-u','u','device','scope','epoch','executor','archive','fixture',1,1);
        INSERT INTO central_batch_members VALUES
            ('t','batch',0,'skipped','skipped-op','fixture','skipped',1);
        INSERT INTO target_recovery(workspace_id,user_id,target_id,policy,revision)
            VALUES ('w-u','u','t','enabled',1);";

    async fn writable(path: &Path) -> Result<SqliteConnection> {
        Ok(SqliteConnection::connect_with(&SqliteConnectOptions::new().filename(path)).await?)
    }

    async fn edit(path: &Path, sql: &'static str) -> Result<()> {
        let mut db = writable(path).await?;
        sqlx::raw_sql(sql).execute(&mut db).await?;
        db.close().await?;
        Ok(())
    }

    async fn pair(root: &Path, version: i64) -> Result<(PathBuf, PathBuf)> {
        #[cfg(unix)]
        let root = root.canonicalize()?;
        for (name, schema) in [("original", version), ("staged", SCHEMA)] {
            let dir = root.join(name);
            platform::create_dir(&dir)?;
            platform::write_new(&dir.join("session-key"), &[7; 32])?;
            let path = dir.join(DB_FILE);
            platform::write_new(&path, &[])?;
            let mut db = writable(&path).await?;
            let mut tx = db.begin().await?;
            migrations::legacy_fixture(&mut tx, schema).await?;
            sqlx::raw_sql(FIXTURE).execute(&mut *tx).await?;
            if name == "staged" {
                sqlx::raw_sql(CHECKPOINT).execute(&mut *tx).await?;
            }
            tx.commit().await?;
            db.close().await?;
        }
        Ok((
            root.join("original").join(DB_FILE),
            root.join("staged").join(DB_FILE),
        ))
    }

    fn clean() -> Value {
        json!({"authorization":"isolated","conflicts":[], "changes":{
            "disabledUsers":0,"departedUsers":0,"disabledTargets":0,"revokedBindings":0,"removedGrants":0
        }})
    }

    #[tokio::test]
    async fn supported_sources_preserve_history_and_both_files() -> Result<()> {
        for version in 21..=25 {
            let root = tempfile::tempdir()?;
            let (src, dst) = pair(root.path(), version).await?;
            edit(
                &src,
                "UPDATE central_operations SET state='submitting',updated_at=2;
                       INSERT INTO devices(id,user_id,created_at) VALUES ('d','u',1);
                       INSERT INTO web_sessions VALUES ('fixture','u','d',1,2);",
            )
            .await?;
            let before = (fs::read(&src)?, fs::read(&dst)?);
            assert_eq!(preview(&src, &dst).await?, clean());
            assert_eq!((fs::read(&src)?, fs::read(&dst)?), before);
            for file in [&src, &dst] {
                assert_eq!(fs::read_dir(file.parent().unwrap())?.count(), 2);
            }
        }
        Ok(())
    }

    #[tokio::test]
    async fn a_modern_archive_cannot_be_reconciled_as_an_interrupted_interaction() -> Result<()> {
        for version in [21, 22, 25] {
            let root = tempfile::tempdir()?;
            let (src, dst) = pair(root.path(), version).await?;
            edit(
                &src,
                "UPDATE central_operations SET state='awaiting_confirmation'",
            )
            .await?;
            let mut expected = clean();
            if version >= 22 {
                expected["conflicts"] = json!(["central_operations"]);
            }
            assert_eq!(preview(&src, &dst).await?, expected);
            for file in [&src, &dst] {
                edit(file, "UPDATE central_operations SET action='interaction'").await?;
            }
            assert_eq!(preview(&src, &dst).await?, clean());
        }
        Ok(())
    }

    #[tokio::test]
    async fn revoked_accounts_and_grants_are_counted_once_without_applying() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 25).await?;
        edit(
            &src,
            "UPDATE users SET enabled=0 WHERE id='u';
                   UPDATE targets SET status='disabled';
                   UPDATE users SET must_change_password=1 WHERE id='a';",
        )
        .await?;
        edit(
            &dst,
            "INSERT INTO users VALUES ('z','missing','fixture','user',1,1,0,NULL);
                   INSERT INTO users VALUES ('x','former','fixture','admin',1,1,0,NULL);",
        )
        .await?;
        let before = (fs::read(&src)?, fs::read(&dst)?);
        let expected = json!({"authorization":"isolated",
            "conflicts":["account_credentials_or_role","administrator_succession"],
            "changes":{"disabledUsers":1,"departedUsers":1,"disabledTargets":1,
                       "revokedBindings":1,"removedGrants":1}});
        assert_eq!(preview(&src, &dst).await?, expected);
        assert_eq!(preview(&src, &dst).await?, expected);
        assert_eq!((fs::read(&src)?, fs::read(&dst)?), before);
        Ok(())
    }

    #[tokio::test]
    async fn changes_to_claims_credentials_and_roles_revoke_only_dependents() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 24).await?;
        let mut expected = clean();
        expected["changes"]["removedGrants"] = json!(1);
        edit(&src, "UPDATE target_grants SET role='read'").await?;
        assert_eq!(preview(&src, &dst).await?, expected);
        edit(&src, "UPDATE target_grants SET role='owner'").await?;
        expected["changes"]["disabledTargets"] = json!(1);
        expected["changes"]["revokedBindings"] = json!(1);
        for change in [
            "UPDATE target_passwords SET ciphertext=X'0103'",
            "UPDATE target_credentials SET revision=2",
            "UPDATE socket_claims SET socket_id='new'",
            "UPDATE approved_bindings SET enabled=0",
        ] {
            edit(&src, change).await?;
            assert_eq!(preview(&src, &dst).await?, expected);
            // Bring just this dependency back into agreement for the next test.
            edit(&dst, change).await?;
            assert_eq!(preview(&src, &dst).await?, clean());
        }
        edit(
            &src,
            "UPDATE users SET enabled=0,departed_at=1 WHERE id='u'",
        )
        .await?;
        edit(&dst, "UPDATE users SET enabled=0 WHERE id='u'").await?;
        let mut expected = clean();
        expected["changes"]["departedUsers"] = json!(1);
        expected["changes"]["removedGrants"] = json!(1);
        assert_eq!(preview(&src, &dst).await?, expected);
        Ok(())
    }

    #[tokio::test]
    async fn distinct_history_ledgers_and_staged_logins_have_sorted_conflicts() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 21).await?;
        for db in [&src, &dst] {
            edit(
                db,
                "INSERT INTO connection_attempts VALUES
                 ('t','one',1,NULL,NULL),('t','two',1,NULL,NULL)",
            )
            .await?;
        }
        edit(
            &src,
            "UPDATE central_operations SET state='awaiting_confirmation'",
        )
        .await?;
        assert_eq!(preview(&src, &dst).await?, clean());
        edit(&dst, HISTORY).await?;
        edit(
            &dst,
            "DELETE FROM connection_attempts;
            INSERT INTO connection_attempts VALUES ('t','two',1,NULL,NULL),('t','one',1,NULL,NULL);
            UPDATE central_operations SET state='confirmed';
            INSERT INTO socket_policy VALUES (1,'version','inventory','pins');
            INSERT INTO web_auth_key VALUES (1,2,X'01',X'02');
            UPDATE vault_manifest SET active=2;
            INSERT INTO native_interaction_claims VALUES ('fixture','central','op',1);
            INSERT INTO local_legacy_operations VALUES ('u','prior',1,1,NULL);
            INSERT INTO local_legacy_sources VALUES ('import','u');
            INSERT INTO devices(id,user_id,created_at) VALUES ('d','u',1);
            INSERT INTO web_sessions VALUES ('fixture','u','d',1,2);",
        )
        .await?;
        let mut expected = clean();
        expected["conflicts"] = json!([
            "central_batch_members",
            "central_batches",
            "central_operations",
            "connection_attempts",
            "local_legacy_operations",
            "local_legacy_sources",
            "native_interaction_claims",
            "restored_devices_active",
            "socket_policy",
            "target_recovery",
            "vault_manifest",
            "web_auth_key"
        ]);
        assert_eq!(preview(&src, &dst).await?, expected);
        Ok(())
    }

    #[tokio::test]
    async fn member_without_an_operation_and_recovery_start_are_independently_protected()
    -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 23).await?;
        for db in [&src, &dst] {
            edit(db, HISTORY).await?;
        }
        for (change, conflict) in [
            (
                "UPDATE central_batch_members SET decision='pending'",
                "central_batch_members",
            ),
            (
                "UPDATE target_recovery SET start_claimed=1",
                "target_recovery",
            ),
            (
                "UPDATE central_operations SET executor_id='another'",
                "central_operations",
            ),
        ] {
            edit(&src, change).await?;
            let mut expected = clean();
            expected["conflicts"] = json!([conflict]);
            assert_eq!(preview(&src, &dst).await?, expected);
            edit(&dst, change).await?;
            assert_eq!(preview(&src, &dst).await?, clean());
        }
        edit(&dst, "UPDATE central_operations SET state='submitting'").await?;
        assert_eq!(
            preview(&src, &dst).await?["conflicts"],
            json!(["central_operations"])
        );
        Ok(())
    }

    #[tokio::test]
    async fn require_distinct_matching_identities_and_valid_checkpoints() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 25).await?;
        assert!(preview(&src, &src).await.is_err());
        let key = dst.with_file_name("session-key");
        fs::write(&key, [8; 32])?;
        assert!(preview(&src, &dst).await.is_err());
        fs::write(&key, [7; 32])?;
        edit(&src, CHECKPOINT).await?;
        assert!(preview(&src, &dst).await.is_err());
        edit(&src, "UPDATE restore_checkpoint SET state='released'").await?;
        assert_eq!(preview(&src, &dst).await?, clean());
        edit(&dst, "UPDATE restore_checkpoint SET state='released'").await?;
        let mut expected = clean();
        expected["authorization"] = json!("released");
        assert_eq!(preview(&src, &dst).await?, expected);
        for sql in [
            "DELETE FROM restore_checkpoint",
            "DROP TABLE restore_checkpoint",
            "CREATE VIEW restore_checkpoint AS SELECT 1 AS id,'fake' AS checkpoint,'isolated' AS state",
        ] {
            edit(&dst, sql).await?;
            assert!(preview(&src, &dst).await.is_err());
        }
        Ok(())
    }

    #[tokio::test]
    async fn invalid_schemas_and_missing_history_fail_closed() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 25).await?;
        for sql in [
            "PRAGMA user_version=20",
            "PRAGMA user_version=26",
            "PRAGMA user_version=25; PRAGMA application_id=0",
        ] {
            edit(&src, sql).await?;
            assert!(preview(&src, &dst).await.is_err());
        }
        edit(&src, "PRAGMA application_id=1129464626").await?;
        edit(&dst, "PRAGMA user_version=24").await?;
        assert!(preview(&src, &dst).await.is_err());
        edit(&dst, "PRAGMA user_version=25").await?;
        assert_eq!(preview(&src, &dst).await?, clean());
        edit(&src, "DROP TABLE target_recovery").await?;
        assert!(preview(&src, &dst).await.is_err());
        Ok(())
    }

    #[tokio::test]
    async fn wal_reads_committed_revocation_and_ignores_uncommitted_changes() -> Result<()> {
        let root = tempfile::tempdir()?;
        let (src, dst) = pair(root.path(), 25).await?;
        let mut db = writable(&src).await?;
        sqlx::raw_sql(
            "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;
                       UPDATE target_grants SET role='read'; BEGIN;
                       UPDATE users SET enabled=0 WHERE id='u';",
        )
        .execute(&mut db)
        .await?;
        let wal = src.with_file_name(format!("{DB_FILE}-wal"));
        let before = (fs::read(&src)?, fs::read(&wal)?);
        let mut expected = clean();
        expected["changes"]["removedGrants"] = json!(1);
        assert_eq!(preview(&src, &dst).await?, expected);
        assert_eq!((fs::read(&src)?, fs::read(&wal)?), before);
        sqlx::query("ROLLBACK").execute(&mut db).await?;
        db.close().await?;
        Ok(())
    }
}
