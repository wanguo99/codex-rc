//! Private CLI observations. Never acquire the server lock, start a store or export row data.
use crate::{config::Config, crypto, doctor, platform, store};
use anyhow::{Context, Result, ensure};
use rustls::pki_types::{CertificateDer, pem::PemObject};
use serde::Serialize;
use serde_json::{Value, json};
use sqlx::SqliteConnection;
use std::{
    fs,
    io::{self, Read, Write},
    path::{Path, PathBuf},
};
use x509_parser::prelude::parse_x509_certificate;

#[derive(Clone, clap::Args)]
pub(crate) struct Options {
    /// Warn when the TLS certificate has fewer than this many days left.
    #[arg(long, visible_alias = "certificate-days", default_value_t = 30, value_parser = clap::value_parser!(u32).range(1..=3650))]
    cert_days: u32,
    /// Private directory containing published Rust snapshots (default: data-dir/backups).
    #[arg(long)]
    backup_dir: Option<PathBuf>,
    /// Warn when the newest complete snapshot is older than this many hours.
    #[arg(long, default_value_t = 24, value_parser = clap::value_parser!(u32).range(1..=87600))]
    backup_hours: u32,
}

#[cfg(any(target_os = "linux", test))]
fn observe_lock<R: io::BufRead>(
    expected: (u32, u32, u64),
    mut open: impl FnMut() -> io::Result<R>,
) -> Result<Option<u32>> {
    // An unrelated lock disappearing during a paginated read may hide our entry.
    // Reopen only on a complete miss. A read or parse error is not a miss.
    for _ in 0..4 {
        for line in open()?.lines() {
            let line = line?;
            let mut fields = line.split_whitespace().skip(1);
            if fields.next() != Some("FLOCK")
                || fields.next() != Some("ADVISORY")
                || fields.next() != Some("WRITE")
            {
                continue;
            }
            let pid = fields.next().context("Missing owner")?;
            let key = fields.next().context("Missing lock identity")?;
            let (major, tail) = key.split_once(':').context("Missing device")?;
            let (minor, inode) = tail.split_once(':').context("Missing inode")?;
            let identity = (
                u32::from_str_radix(major, 16)?,
                u32::from_str_radix(minor, 16)?,
                inode.parse::<u64>()?,
            );
            ensure!(fields.count() == 2, "Incomplete lock range");
            if identity == expected {
                let pid = pid.parse::<u32>()?;
                ensure!(pid > 0, "Unknown owner");
                return Ok(Some(pid));
            }
        }
    }
    Ok(None)
}

#[cfg(target_os = "linux")]
fn lock_owner(dir: &Path) -> Result<Option<u32>> {
    use std::os::unix::fs::MetadataExt;

    platform::check_private(dir, true)?;
    // platform::lock holds the file, not its containing directory.
    let path = dir.join("rust-server.lock");
    let metadata = match path.symlink_metadata() {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
        result => result?,
    };
    platform::check_private(&path, false)?;
    let key = (
        libc::major(metadata.dev()),
        libc::minor(metadata.dev()),
        metadata.ino(),
    );
    observe_lock(key, || {
        fs::File::open("/proc/locks").map(io::BufReader::new)
    })
}

#[cfg(not(target_os = "linux"))]
fn lock_owner(_: &Path) -> Result<Option<u32>> {
    anyhow::bail!("Lock observation unavailable on this platform")
}

fn runtime(dir: &Path, owner: Option<u32>) -> Result<Value> {
    let pid = owner.context("No observed owner")?;
    let path = dir.join("operational-central.json");
    platform::check_private(&path, false)?;
    ensure!(path.symlink_metadata()?.len() <= 4096, "Oversize snapshot");
    let bytes = platform::read(&path)?;
    ensure!(bytes.len() <= 4096, "Oversize snapshot");
    let raw: Value = serde_json::from_slice(&bytes)?;
    let age = store::now() - raw["observedAt"].as_f64().context("Missing timestamp")?;
    ensure!(
        raw["version"] == 1 && raw["pid"] == pid && (0.0..=45.0).contains(&age),
        "Invalid snapshot"
    );
    let mut counts = json!({"ageSeconds": age as u64});
    let required = [
        "eventStreams",
        "stalledStreams",
        "eventSendFailures",
        "onlineTargets",
        "connectingTargets",
        "degradedTargets",
    ];
    let optional = [
        "stalledFeeds",
        "inFlightReads",
        "staleScans",
        "degradedScans",
        "scanRecoveries",
        "nativeAttachments",
        "pendingDuringAttach",
        "resolvedRequests",
        "transcriptResets",
        "threadCleanupRetries",
        "threadCleanupFailed",
    ];
    for name in required
        .into_iter()
        .chain(optional.into_iter().filter(|name| raw.get(*name).is_some()))
    {
        counts[name] = Value::from(raw[name].as_u64().context("Invalid observation count")?);
    }
    Ok(counts)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Unknown {
    count: i64,
    oldest_age_seconds: Option<u64>,
}

async fn failed_targets(db: &mut SqliteConnection) -> Result<i64> {
    Ok(sqlx::query_scalar(
        "SELECT COUNT(*) FROM targets t
         WHERE t.kind='ssh' AND t.status!='disabled'
           AND (SELECT a.error_code FROM connection_attempts a WHERE a.target_id=t.id
                ORDER BY a.created_at DESC,a.operation_id DESC LIMIT 1)
               NOT IN ('manual_disconnect','authorization_changed')",
    )
    .fetch_one(db)
    .await?)
}

async fn unknown_operations(db: &mut SqliteConnection) -> Result<Unknown> {
    let (count, oldest): (i64, Option<f64>) = sqlx::query_as(
        "SELECT COUNT(*), MIN(o.updated_at) FROM central_operations o
         JOIN targets t ON t.id=o.target_id AND t.workspace_id=o.workspace_id
         WHERE t.kind='ssh' AND o.state='unknown' AND o.reviewed_at IS NULL",
    )
    .fetch_one(db)
    .await?;
    ensure!(
        count == 0 || oldest.is_some_and(f64::is_finite),
        "Invalid operation time"
    );
    Ok(Unknown {
        count,
        oldest_age_seconds: oldest.map(|stamp| (store::now() - stamp).max(0.0) as u64),
    })
}

async fn ledger(dir: &Path) -> Result<(Option<i64>, Option<Unknown>)> {
    let path = dir.join("central.sqlite3");
    // mode=ro can still create sidecars when opening a standalone WAL image.
    // Never open that image as immutable either, as it can hide committed writes.
    platform::check_private(dir, true)?;
    platform::check_private(&dir.join("rust-preview-v1"), false)?;
    platform::check_private(&path, false)?;
    let mut header = [0; 20];
    fs::File::open(&path)?.read_exact(&mut header)?;
    if header[18..].contains(&2) {
        for name in ["central.sqlite3-wal", "central.sqlite3-shm"] {
            platform::check_private(&dir.join(name), false)?;
        }
    }
    // Explicitly close this read-only handle. Returning a pooled transaction
    // can keep the last WAL reader alive beyond the end of the observation.
    let mut db = store::Store::monitor_ledger(dir).await?;
    let failed = failed_targets(&mut db).await.ok();
    let unknown = unknown_operations(&mut db).await.ok();
    sqlx::Connection::close(db).await?;
    Ok((failed, unknown))
}

struct Certificate {
    remaining: i64,
    started: bool,
}

async fn probe(cfg: &Config) -> Result<(bool, bool, Certificate)> {
    // Only the public certificate is needed. Invalid dates must remain observable
    // even when rustls correctly refuses the loopback handshake.
    let pem = if cfg.generate_tls {
        platform::read(&cfg.cert)?
    } else {
        ensure!(cfg.cert.metadata()?.is_file(), "Invalid certificate file");
        let mut bytes = zeroize::Zeroizing::new(Vec::new());
        fs::File::open(&cfg.cert)?
            .take(1024 * 1024 + 1)
            .read_to_end(&mut bytes)?;
        ensure!(bytes.len() <= 1024 * 1024, "Oversize certificate");
        bytes
    };
    let leaf = CertificateDer::from_pem_slice(&pem)?;
    let (rest, parsed) =
        parse_x509_certificate(&leaf).map_err(|_| anyhow::anyhow!("Invalid certificate"))?;
    ensure!(rest.is_empty(), "Invalid certificate");
    let now = store::now();
    let cert = Certificate {
        remaining: (parsed.validity().not_after.timestamp() as f64 - now) as i64,
        started: parsed.validity().not_before.timestamp() as f64 <= now,
    };
    let (live, ready) = match doctor::connector(&pem) {
        Ok(client) => doctor::health(&client, cfg.port, &crypto::sha256(&leaf)).await,
        Err(_) => (false, false),
    };
    Ok((live, ready, cert))
}

// Freshness only. Do not decrypt or restore anything during a health check.
fn backup_age(dir: &Path, requested: Option<PathBuf>) -> Result<Option<u64>> {
    let backups = match requested {
        Some(path) => crate::config::resolve(&std::env::current_dir()?, path)?,
        None => dir.join("backups"),
    };
    platform::validate_state_path(&backups)?;
    if !backups.try_exists()? {
        return Ok(None);
    }
    let now = store::now();
    let mut newest = None::<f64>;
    for entry in fs::read_dir(backups)? {
        let entry = entry?;
        let name = entry.file_name();
        let Some(digits) = name.to_str().and_then(|s| s.strip_prefix("central-")) else {
            continue;
        };
        if !(16..=20).contains(&digits.len()) || !digits.bytes().all(|b| b.is_ascii_digit()) {
            continue;
        }
        let stamp = digits.parse::<u128>()? as f64 / 1e9;
        let path = entry.path();
        if stamp > now + 60.0 || platform::check_private(&path, true).is_err() {
            continue;
        }
        if [
            "manifest.json",
            "central.sqlite3",
            "key-envelope",
            "rust-snapshot.json",
            "central.sqlite3.personal.sqlite3",
        ]
        .iter()
        .all(|name| platform::check_private(&path.join(name), false).is_ok())
        {
            newest = Some(newest.unwrap_or_default().max(stamp));
        }
    }
    Ok(newest.map(|stamp| (now - stamp).max(0.0) as u64))
}

async fn report(cfg: &Config, options: Options) -> Value {
    let mut alerts = Vec::new();
    let (live, ready, cert) = match probe(cfg).await {
        Ok((live, ready, cert)) => (live, ready, Some(cert)),
        Err(_) => (false, false, None),
    };
    if !live {
        alerts.push("service_unreachable");
    } else if !ready {
        alerts.push("service_not_ready");
    }
    let owner = lock_owner(&cfg.dir).unwrap_or_else(|_| {
        alerts.push("instance_lock_unavailable");
        None
    });
    if owner.is_some() != live {
        alerts.push("instance_lock_mismatch");
    }
    let counts = runtime(&cfg.dir, owner).ok();
    if let Some(counts) = &counts {
        let positive = |name: &str| counts[name].as_u64().is_some_and(|n| n > 0);
        if positive("degradedTargets") {
            alerts.push("target_degraded");
        }
        if positive("stalledStreams") || positive("stalledFeeds") {
            alerts.push("event_delivery_stalled");
        }
        if positive("staleScans") || positive("degradedScans") {
            alerts.push("session_scan_degraded");
        }
    } else {
        alerts.push("runtime_observation_unavailable");
    }
    let (failed, unknown) = ledger(&cfg.dir).await.unwrap_or_default();
    match failed {
        None => alerts.push("target_failures_unavailable"),
        Some(0) => {}
        Some(_) => alerts.push("target_connection_failed"),
    }
    match &unknown {
        None => alerts.push("operations_unavailable"),
        Some(row) if row.count > 0 => alerts.push("unknown_operations_pending"),
        _ => {}
    }
    match &cert {
        None => alerts.push("certificate_unavailable"),
        Some(c) if !c.started || c.remaining < i64::from(options.cert_days) * 86400 => {
            alerts.push("certificate_expiring_or_invalid");
        }
        _ => {}
    }
    let age = backup_age(&cfg.dir, options.backup_dir).unwrap_or_else(|_| {
        alerts.push("backup_unavailable");
        None
    });
    if age.is_none_or(|n| n > u64::from(options.backup_hours) * 3600) {
        alerts.push("backup_missing_or_stale");
    }
    json!({
        "alerts": alerts, "live": live, "ready": ready,
        "instanceLock": if owner.is_some() { "held" } else { "not_observed" },
        "runtime": counts, "failedTargets": failed, "unknownOperations": unknown,
        "certificateRemainingSeconds": cert.map(|c| c.remaining), "backupAgeSeconds": age,
    })
}

pub(crate) async fn run(cfg: &Config, options: Options) -> Result<bool> {
    let row = report(cfg, options).await;
    let healthy = row["alerts"].as_array().is_some_and(Vec::is_empty);
    writeln!(io::stdout().lock(), "{}", json!({"reports": [row]}))?;
    Ok(healthy)
}

#[cfg(test)]
mod tests {
    use super::*;
    use clap::Parser;

    #[derive(Parser)]
    struct Args {
        #[clap(flatten)]
        options: Options,
    }

    #[test]
    fn bounded_thresholds_and_python_alias() {
        let defaults = Args::parse_from(["monitor"]).options;
        assert_eq!((defaults.cert_days, defaults.backup_hours), (30, 24));
        for (flag, max) in [
            ("--cert-days", 3650),
            ("--certificate-days", 3650),
            ("--backup-hours", 87600),
        ] {
            for value in [0, 1, max, max + 1] {
                assert_eq!(
                    Args::try_parse_from(["monitor", flag, &value.to_string()]).is_ok(),
                    (1..=max).contains(&value)
                );
            }
        }
    }

    const KEY: (u32, u32, u64) = (10, 0x135, 123);
    const MISSES: &[u8] = b"1: POSIX ADVISORY WRITE 19 0a:135:123 0 EOF\n\
        2: FLOCK ADVISORY READ 42 0a:135:123 0 EOF\n\
        3: -> FLOCK ADVISORY WRITE 99 0a:135:123 0 EOF\n\
        4: FLOCK ADVISORY WRITE 42 0a:135:321 0 EOF\n\
        5: FLOCK ADVISORY WRITE 42 0a:153:123 0 EOF\n";
    const HELD: &[u8] = b"6: FLOCK ADVISORY WRITE 17 0a:135:123 0 EOF\n";

    #[test]
    fn lock_reopens_only_on_misses_and_stops_on_match() -> Result<()> {
        for misses in 0..=4 {
            let mut attempts = 0;
            let owner = observe_lock(KEY, || {
                attempts += 1;
                Ok(if attempts <= misses { MISSES } else { HELD })
            })?;
            assert_eq!(attempts, (misses + 1).min(4));
            assert_eq!(owner, (misses < 4).then_some(17));
        }
        Ok(())
    }

    #[test]
    fn lock_io_and_parse_failures_stop_immediately() {
        for bad in [
            None,
            Some(b"1: FLOCK ADVISORY WRITE 17 0a:135:oops 0 EOF\n".as_slice()),
            Some(b"1: FLOCK ADVISORY WRITE ? 0a:135:123 0 EOF\n"),
            Some(b"1: FLOCK ADVISORY WRITE 17 0a:135:123\n"),
            Some(b"\xff"),
        ] {
            let mut attempts = 0;
            let result = observe_lock(KEY, || {
                attempts += 1;
                if attempts == 1 {
                    Ok(MISSES)
                } else {
                    bad.ok_or(io::ErrorKind::PermissionDenied.into())
                }
            });
            assert!(result.is_err());
            assert_eq!(attempts, 2);
        }
    }

    #[cfg(target_os = "linux")]
    #[tokio::test]
    async fn published_snapshot_and_pinned_probes_distinguish_readiness() -> Result<()> {
        use crate::{config::Cli, listener, tls, web};
        use axum_server::{Control, Handle, tls_rustls::RustlsAcceptor};

        let temp = tempfile::tempdir()?;
        let dir = temp.path().join("state");
        let cli = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
        let mut cfg = Config::load(&cli)?;
        let (store, _) = store::Store::prepare(&cfg, false, true).await?;
        store::snapshot::create(&dir.join("central.sqlite3")).await?;
        let _ports = listener::TEST_PORTS.lock().await;
        let socket = listener::bind_all(None, 0)?.remove(0);
        cfg.port = socket.local_addr()?.port();
        cfg.origins = vec![format!("https://127.0.0.1:{}", cfg.port)];
        let (tls, _) = tls::load(&cfg)?;
        let app = web::App::assemble(cfg, store)?;
        app.hub.metrics.event_send_failures.inc();
        super::super::publish(&app).context("Sample failed")?;
        let control = Control::new();
        let server = axum_server::from_tcp(socket)?
            .handle(Handle::with_control(control.clone()))
            .acceptor(RustlsAcceptor::new(tls).acceptor(listener::Capacity::new()));
        let task = tokio::spawn(server.serve(web::routes(app.clone()).into_make_service()));
        let options = Args::parse_from(["monitor"]).options;
        assert!(run(&app.cfg, options.clone()).await?);
        app.draining.cancel();
        let row = report(&app.cfg, options.clone()).await;
        assert_eq!(row["alerts"], json!(["service_not_ready"]));
        assert_eq!(row["runtime"]["eventSendFailures"], 1);
        assert!(!run(&app.cfg, options).await?);
        control.graceful_shutdown(Some(std::time::Duration::from_secs(1)));
        task.await??;
        app.writer.close().await;
        app.store.db.close().await;
        app.store.personal.close().await;
        Ok(())
    }

    #[cfg(target_os = "linux")]
    #[tokio::test]
    async fn ledger_reads_committed_wal_and_keeps_independent_errors() -> Result<()> {
        use crate::config::Cli;

        let temp = tempfile::tempdir()?;
        let dir = temp.path().join("state");
        let cli = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
        let (store, _) = store::Store::prepare(&Config::load(&cli)?, false, true).await?;
        let mut writer = store.db.acquire().await?;
        sqlx::raw_sql(
            "PRAGMA journal_mode=WAL;
             PRAGMA wal_autocheckpoint=0;
             INSERT INTO targets(id,workspace_id,label,kind,status,created_at)
               SELECT 't',id,'private-fixture','ssh','unconfigured',1 FROM workspaces;
             INSERT INTO connection_attempts VALUES('t','a',1,NULL,'ssh_authentication');
             INSERT INTO central_operations(target_id,workspace_id,user_id,operation_id,
               thread_id,action,fingerprint,state,created_at,updated_at)
               SELECT 't',id,owner_id,'op','th','send','fixture','unknown',1,unixepoch()-90
               FROM workspaces;
             BEGIN;
             UPDATE central_operations SET reviewed_at=unixepoch();
             INSERT INTO connection_attempts VALUES('t','b',2,NULL,'manual_disconnect');",
        )
        .execute(&mut *writer)
        .await?;
        let (failed, unknown) = ledger(&dir).await?;
        assert_eq!(failed, Some(1));
        let pending = unknown.unwrap();
        assert_eq!(pending.count, 1);
        assert!(pending.oldest_age_seconds.unwrap() >= 90);
        sqlx::query("COMMIT").execute(&mut *writer).await?;
        let (failed, unknown) = ledger(&dir).await?;
        assert_eq!(failed, Some(0));
        assert_eq!(unknown.unwrap().count, 0);
        sqlx::query("DROP TABLE connection_attempts")
            .execute(&mut *writer)
            .await?;
        let (failed, unknown) = ledger(&dir).await?;
        assert!(failed.is_none());
        assert_eq!(unknown.unwrap().count, 0);
        drop(writer);
        store.db.close().await;
        let wal = dir.join("central.sqlite3-wal");
        let shm = dir.join("central.sqlite3-shm");
        assert!(!wal.exists() && !shm.exists());
        assert!(ledger(&dir).await.is_err());
        assert!(!wal.exists() && !shm.exists());
        Ok(())
    }

    #[cfg(target_os = "linux")]
    #[tokio::test]
    async fn current_rust_state_is_observed_without_starting_a_store() -> Result<()> {
        use crate::config::Cli;
        use sqlx::{Connection, sqlite::SqliteConnectOptions};
        use std::ffi::OsStr;

        let temp = tempfile::tempdir()?;
        let dir = temp.path().join("isolated");
        platform::create_dir(&dir)?;
        let args = Cli::parse_from([OsStr::new("rc"), OsStr::new("--data-dir"), dir.as_os_str()]);
        let cfg = Config::load(&args)?;
        let key = crypto::random::<32>();
        let marker = "rust-preview-v1";
        let stamp = crypto::Secrets::state_stamp(&key, marker)?;
        platform::write_new(&dir.join("session-key"), &key)?;
        platform::write_new(&dir.join(marker), stamp.as_bytes())?;
        let path = dir.join("central.sqlite3");
        platform::write_new(&path, &[])?;
        let mut db =
            SqliteConnection::connect_with(&SqliteConnectOptions::new().filename(&path)).await?;
        sqlx::raw_sql(include_str!("../schema.sql"))
            .execute(&mut db)
            .await?;
        db.close().await?;
        let before = fs::read(&path)?;
        assert_eq!(lock_owner(&dir)?, None);
        assert!(!dir.join("rust-server.lock").exists());
        let held = platform::lock(&dir)?;
        let pid = std::process::id();
        assert_eq!(lock_owner(&dir)?, Some(pid));
        let sample = json!({
            "version":1, "pid":pid, "observedAt":store::now(),
            "eventStreams":1, "stalledStreams":1, "eventSendFailures":5,
            "onlineTargets":1, "connectingTargets":0, "degradedTargets":1,
            "scanRecoveries":3, "staleScans":1, "ignored":"private-fixture"
        });
        let snapshot = dir.join("operational-central.json");
        platform::write_new(&snapshot, &serde_json::to_vec(&sample)?)?;
        let row = report(&cfg, Args::parse_from(["monitor"]).options).await;
        assert_eq!(row["instanceLock"], "held");
        assert_eq!(row["failedTargets"], 0);
        assert_eq!(
            row["unknownOperations"],
            json!({"count":0,"oldestAgeSeconds":null})
        );
        assert_eq!(row["runtime"]["scanRecoveries"], 3);
        assert!(!row.to_string().contains("private-fixture"));
        assert_eq!(
            row["alerts"],
            json!([
                "service_unreachable",
                "instance_lock_mismatch",
                "target_degraded",
                "event_delivery_stalled",
                "session_scan_degraded",
                "certificate_unavailable",
                "backup_missing_or_stale"
            ])
        );
        drop(held);
        assert_eq!(lock_owner(&dir)?, None);
        assert!(runtime(&dir, None).is_err());
        assert_eq!(fs::read(path)?, before);
        Ok(())
    }
}
