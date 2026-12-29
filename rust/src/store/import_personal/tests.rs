use super::*;
use crate::store::{SCHEMA, migrations};
use std::path::PathBuf;

async fn pair(root: &Path, version: i64) -> Result<(PathBuf, PathBuf)> {
    let root = root.canonicalize()?;
    let source = root.join("python");
    let dest = root.join("staged");
    for (dir, schema) in [(&source, version), (&dest, SCHEMA)] {
        platform::create_dir(dir)?;
        platform::write_new(&dir.join("session-key"), &[7; 32])?;
        let pool = pool(&dir.join(DB_FILE), true, false).await?;
        let mut db = pool.acquire().await?;
        migrations::legacy_fixture(&mut db, schema).await?;
        sqlx::raw_sql(
            "INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at)
             VALUES ('u','fixture-member','synthetic','user',1,1),('other','other-member','synthetic','user',1,1);
             INSERT INTO workspaces SELECT 'w-'||id,id,'fixture' FROM users;
             INSERT INTO memberships SELECT id,owner_id,'owner' FROM workspaces;
             INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
             VALUES ('t','w-u','fixture','ssh','unconfigured',1);
             INSERT INTO target_grants VALUES ('w-u','t','u','owner');
             INSERT INTO central_preferences VALUES ('t','w-u','u',lower(hex(zeroblob(32))),4,
             '{\"manualOrder\":[\"a\",\"b\"],\"manualRanks\":{\"b\":15},\"pins\":[\"a\"],\"seen\":{\"a\":\"0123456789abcdef01234567\",\"b\":null}}');"
        ).execute(&mut *db).await?;
        drop(db);
        pool.close().await;
    }
    Ok((source, dest))
}

async fn populate(source: &Path) -> Result<()> {
    let db = pool(&source.join(PERSONAL), true, false).await?;
    sqlx::raw_sql(schema::PYTHON_SCHEMA).execute(&db).await?;
    sqlx::raw_sql(
        "INSERT INTO appearance VALUES ('w-u','u',
         '{\"revision\":5,\"settings\":{\"theme\":\"system\",\"chatMargin\":24,\"statusFields\":[\"model\",\"quota\"],\"renderAllMessages\":true,\"autoInteractionPopup\":false,\"terminalPasteEnter\":true,\"confirmSystemPaste\":true,\"sessionMenuActions\":[]}}');
         INSERT INTO plan_preferences VALUES ('w-u','u','unfinished');
         INSERT INTO chat_controls VALUES ('w-u','u','menu','[]');
         INSERT INTO reading VALUES ('t',lower(hex(zeroblob(32))),'a',0,3,
         '{\"turn\":\"turn\",\"item\":\"item\",\"offset\":-2.5,\"pages\":1,\"width\":0,\"block\":-1,\"fraction\":0.75}');
         INSERT INTO reading VALUES ('t',lower(hex(zeroblob(32))),'a',1,4,NULL);
         INSERT INTO thread_deletions VALUES ('t',lower(hex(zeroblob(32))),'gone','w-u','u','epoch',0);"
    ).execute(&db).await?;
    db.close().await;
    Ok(())
}

async fn edit(file: &Path, sql: &'static str) -> Result<()> {
    let db = pool(file, false, false).await?;
    sqlx::raw_sql(sql).execute(&db).await?;
    db.close().await;
    Ok(())
}

async fn reject(src: &Path, dest: &Path) -> Result<()> {
    let err = copy(src, dest).await.unwrap_err();
    assert_eq!(
        err.to_string(),
        "Cannot safely import the offline personal database"
    );
    assert!(!dest.join(PERSONAL).exists());
    assert_eq!(fs::read_dir(dest)?.count(), 2);
    Ok(())
}

#[tokio::test]
async fn absent_is_distinct_from_a_partial_personal_file() -> Result<()> {
    for version in 21..=SCHEMA {
        let root = tempfile::tempdir()?;
        let (src, dest) = pair(root.path(), version).await?;
        let before = fs::read(src.join(DB_FILE))?;
        assert!(!copy(&src, &dest).await?);
        assert_eq!(fs::read(src.join(DB_FILE))?, before);
        assert!(!src.join(PERSONAL).exists());
        let mut db = key_status::open(&dest.join(PERSONAL)).await?;
        assert_eq!(personal_version(&mut db).await?, PERSONAL_VERSION);
        db.close().await?;
    }
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), SCHEMA).await?;
    let file = src.join(PERSONAL);
    platform::write_new(&file, &[])?;
    reject(&src, &dest).await?;
    fs::remove_file(file)?;
    platform::write_new(&src.join(format!("{PERSONAL}-wal")), &[])?;
    reject(&src, &dest).await
}

#[tokio::test]
async fn damaged_images_and_incomplete_setups_leave_the_stage_empty() -> Result<()> {
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), SCHEMA).await?;
    populate(&src).await?;
    for marker in [MARKER, ".rust-init-v1", ".rust-ready-v1", ".portable-init"] {
        let file = src.join(marker);
        platform::write_new(&file, b"fixture")?;
        reject(&src, &dest).await?;
        fs::remove_file(file)?;
    }
    let file = src.join(PERSONAL);
    let mut bytes = fs::read(&file)?;
    bytes.push(1);
    platform::replace_private(&file, &bytes)?;
    reject(&src, &dest).await?;
    bytes.pop();
    // Destroy the schema B-tree page type while keeping a page-aligned file.
    bytes[100] = 0;
    platform::replace_private(&file, &bytes)?;
    reject(&src, &dest).await?;
    assert!(fs::read(&file)? == bytes);
    Ok(())
}

#[tokio::test]
async fn upgrade_only_the_copy_preserving_layout_marks_and_tombstones() -> Result<()> {
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), 21).await?;
    populate(&src).await?;
    let original = fs::read(src.join(PERSONAL))?;
    assert!(convert(&src, &dest, Instant::now()).await.is_err());
    assert_eq!(fs::read_dir(&dest)?.count(), 2);
    assert!(convert(&src, &dest, Instant::now() + BUDGET).await?);
    let mut db = key_status::open(&dest.join(PERSONAL)).await?;
    assert_eq!(personal_version(&mut db).await?, PERSONAL_VERSION);
    let matches: bool = sqlx::query_scalar(
        "SELECT (SELECT json_extract(data,'$.settings.chatMargin') FROM appearance)=24
         AND (SELECT count(*) FROM reading)=2
         AND (SELECT count(*) FROM reading WHERE archived=1 AND revision=4 AND mark IS NULL)=1
         AND (SELECT buttons FROM chat_controls)='[]'
         AND (SELECT stage_order FROM plan_preferences)='unfinished'
         AND (SELECT pending FROM thread_deletions)=0",
    )
    .fetch_one(&mut db)
    .await?;
    assert!(matches);
    db.close().await?;
    let output = fs::read(dest.join(PERSONAL))?;
    assert!(copy(&src, &dest).await.is_err());
    assert!(fs::read(src.join(PERSONAL))? == original);
    assert!(fs::read(dest.join(PERSONAL))? == output);
    Ok(())
}

#[tokio::test]
async fn partial_or_untrusted_schema_and_invalid_rows_never_publish() -> Result<()> {
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), SCHEMA).await?;
    for stmt in [
        "DROP TABLE session_menus",
        "DROP INDEX thread_deletions_pending",
        "CREATE TRIGGER unwanted AFTER INSERT ON reading BEGIN DELETE FROM appearance; END",
        "CREATE TABLE hidden(x TEXT)",
        "PRAGMA user_version=8",
        "UPDATE appearance SET user='other'",
        "INSERT INTO session_menus VALUES('w-other','other','[]','[]')",
        "UPDATE appearance SET data='private-fixture'",
        "UPDATE chat_controls SET buttons='[\"terminal\",\"terminal\"]'",
        "UPDATE plan_preferences SET stage_order='other'",
        "UPDATE reading SET archived=2 WHERE archived=1",
        "UPDATE reading SET archived=NULL WHERE archived=1",
        "UPDATE reading SET revision=2.5",
        "UPDATE thread_deletions SET thread='a'",
        "UPDATE reading SET mark='{}'",
        "UPDATE reading SET scope='bad'",
        "UPDATE thread_deletions SET workspace='w-other',user='other'",
        "INSERT INTO thread_mute_owners VALUES('w-u','u','t','unmuted',lower(hex(zeroblob(32))))",
    ] {
        populate(&src).await?;
        let file = src.join(PERSONAL);
        edit(&file, stmt).await?;
        let before = fs::read(&file)?;
        reject(&src, &dest).await?;
        assert!(fs::read(&file)? == before);
        fs::remove_file(file)?;
    }
    Ok(())
}

#[tokio::test]
async fn identity_account_root_and_sort_order_must_survive_staging() -> Result<()> {
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), SCHEMA).await?;
    populate(&src).await?;
    platform::replace_private(&dest.join("session-key"), &[8; 32])?;
    reject(&src, &dest).await?;
    platform::replace_private(&dest.join("session-key"), &[7; 32])?;
    let file = dest.join(DB_FILE);
    let original = fs::read(&file)?;
    for sql in [
        "UPDATE users SET username='changed' WHERE id='u'",
        "DELETE FROM target_grants",
        "UPDATE central_preferences SET revision=5",
        "UPDATE central_preferences SET data='{}'",
        "DELETE FROM central_preferences",
    ] {
        edit(&file, sql).await?;
        reject(&src, &dest).await?;
        platform::replace_private(&file, &original)?;
    }
    for sql in [
        "UPDATE central_preferences SET data='{\"manualRanks\":{\"id\":9007199254740992}}'",
        "UPDATE central_preferences SET data='{\"manualRanks\":{\"id\":1,\"id\":2}}'",
        "UPDATE central_preferences SET data='{\"seen\":{\"id\":\"not-a-version\"}}'",
    ] {
        for dir in [&src, &dest] {
            edit(&dir.join(DB_FILE), sql).await?;
        }
        reject(&src, &dest).await?;
    }
    Ok(())
}

#[cfg(unix)]
#[tokio::test]
async fn refuse_links_insecure_modes_and_nested_destinations() -> Result<()> {
    use std::os::unix::fs::{PermissionsExt, symlink};
    let root = tempfile::tempdir()?;
    let (src, dest) = pair(root.path(), SCHEMA).await?;
    populate(&src).await?;
    let file = src.join(PERSONAL);
    fs::set_permissions(&file, fs::Permissions::from_mode(0o644))?;
    reject(&src, &dest).await?;
    fs::set_permissions(&file, fs::Permissions::from_mode(0o600))?;
    let alias = src.join("alias");
    fs::hard_link(&file, &alias)?;
    reject(&src, &dest).await?;
    fs::remove_file(&alias)?;
    fs::rename(&file, &alias)?;
    symlink(&alias, &file)?;
    reject(&src, &dest).await?;
    fs::remove_file(&file)?;
    symlink(src.join("missing"), &file)?;
    reject(&src, &dest).await?;
    fs::remove_file(&file)?;
    fs::rename(&alias, &file)?;
    let nested = src.join("nested");
    fs::rename(&dest, &nested)?;
    reject(&src, &nested).await
}

/// The Python writer keeps WAL transactions open while this process reads.
/// Only a fresh child of this test's private directory may be used.
#[tokio::test]
#[ignore = "requires the Python reference backend and scripts/test_rust_import_personal.py"]
async fn python_reference() -> Result<()> {
    use std::{
        io::{BufRead, BufReader, Write},
        process::{Command, Stdio},
    };
    let parent = std::env::temp_dir().canonicalize()?;
    ensure!(!parent.starts_with("/tmp"), "Use a private test directory");
    let private = tempfile::tempdir_in(parent)?;
    let tmp = private.path();
    let script = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .join("scripts/test_rust_import_personal.py");
    let mut child =
        Command::new(std::env::var_os("RC_PERSONAL_PYTHON").unwrap_or_else(|| "python".into()))
            .arg("-B")
            .arg(script)
            .arg("--worker")
            .env("TMPDIR", tmp)
            .env("TMP", tmp)
            .env("TEMP", tmp)
            .env("SQLITE_TMPDIR", tmp)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
    let mut input = child.stdin.take().unwrap();
    let mut count = 0;
    for line in BufReader::new(child.stdout.take().unwrap()).lines() {
        let name = line?;
        ensure!(
            Path::new(&name).file_name() == Some(name.as_ref()),
            "Invalid test directory"
        );
        let root = tmp.join(name);
        platform::check_private(&root, true)?;
        let status = match copy(&root.join("python"), &root.join("staged")).await {
            Ok(true) => "copied",
            Ok(false) => "empty",
            Err(_) => "rejected",
        };
        writeln!(input, "{status}")?;
        count += 1;
    }
    ensure!(
        child.wait()?.success() && count >= 10,
        "Python personal regression failed"
    );
    Ok(())
}
