//! Consume a durable request. A worker owns a separate advisory lock
//! through discovery. Never hold the Web mailbox or a database across HTTPS.
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod automatic;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub(crate) mod install;

use super::{
    CACHE, JOB, LOCK, POLICY, active, channel,
    discovery::schedule::{Check, Policy, Schedule, Skip},
    managed, number, read_named,
};
use crate::{crypto, platform, store::Store, web};
use anyhow::{Context, Result, anyhow, ensure};
use serde_json::{Value, json};
use sqlx::Connection;
use std::path::Path;
use uuid::Uuid;

const REVOKED: &str = "更新授权已失效，请重新登录并核对设置。";
const INTERRUPTED: &str = "更新进程中断，请核对服务版本和发布记录。";
const FAILED: &str = "检查失败，已保留上次结果。";

fn read(state: &Path, file: &str) -> Result<Value> {
    Ok(read_named(state, file)
        .map_err(|_| anyhow!("Invalid private update record"))?
        .unwrap_or_else(|| json!({})))
}

fn save(state: &Path, file: &str, record: &Value) -> Result<()> {
    let data = serde_json::to_vec(record)?;
    ensure!(data.len() <= 1024 * 1024, "Oversized update record");
    platform::replace_private(&state.join(file), &data)
}

fn mark(state: &Path, job: &mut Value, phase: &str, error: Option<&str>) -> Result<()> {
    job["state"] = json!(phase);
    job["error"] = json!(error);
    save(state, JOB, job)
}

fn public(job: &Value) -> Value {
    json!({"state": job["state"].as_str().unwrap_or("idle"), "operationId":job["id"]})
}

fn trusted(root: &Path, policy: &Value) -> Result<bool> {
    let key = platform::read(&root.join("config/github-public.pem"))?;
    Ok(
        policy["releaseKey"] == crypto::sha256(&managed::public_key(&key)?)
            && policy["policyVersion"] == 2
            && policy["enrollment"]
                .as_str()
                .is_some_and(|id| Uuid::parse_str(id).is_ok()),
    )
}

async fn authorized(state: &Path, policy: &Value, job: &Value) -> Result<bool> {
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    if job["automatic"] == true {
        return automatic::valid(state, policy, job).await;
    }
    let actor = &job["identity"];
    if job["channel"] != channel(policy)
        || job["revision"] != policy["revision"]
        || job["enrollment"] != policy["enrollment"]
        || (policy["managed"] == true
            && !policy["admins"]
                .as_array()
                .is_some_and(|members| members.contains(&actor["user_id"])))
    {
        return Ok(false);
    }
    let mut db = Store::monitor_ledger(state).await?;
    let found:Vec<String> = sqlx::query_scalar(
        "SELECT s.digest FROM web_sessions s JOIN devices d ON d.id=s.device_id AND d.user_id=s.user_id
         JOIN users u ON u.id=s.user_id JOIN memberships m ON m.user_id=u.id
         JOIN workspaces w ON w.id=m.workspace_id AND w.owner_id=u.id
         WHERE u.id=? AND m.workspace_id=? AND d.id=? AND u.platform_role='admin'
         AND u.enabled=1 AND u.departed_at IS NULL AND u.must_change_password=0
         AND d.revoked_at IS NULL AND s.expires_at>? AND s.issued_at=?",
    )
    .bind(actor["user_id"].as_str())
    .bind(actor["workspace_id"].as_str())
    .bind(actor["device_id"].as_str())
    .bind(number())
    .bind(actor["issued_at"].as_f64())
    .fetch_all(&mut db)
    .await?;
    db.close().await?;
    Ok(found
        .iter()
        .any(|digest| actor["session_binding"] == crypto::sha256(digest.as_bytes())))
}

struct Reservation {
    policy: Value,
    job: Value,
    manual: bool,
    schedule: Schedule,
    check: Check,
}

enum Decision {
    Return(Value),
    Run(Box<Reservation>),
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    Install(Box<install::Task>),
}

async fn reserve(state: &Path, root: &Path, commit: &str) -> Result<Decision> {
    let _mailbox = platform::named_lock(state, LOCK)?;
    let policy = read(state, POLICY)?;
    ensure!(trusted(root, &policy)?, "Update trust changed");
    let checked = Policy::managed(commit, &policy).context("Inactive update policy")?;
    let mut job = read(state, JOB)?;
    let manual = job["state"] == "queued";
    let done = |job: &Value| Ok(Decision::Return(public(job)));
    if active(&job) && !manual {
        mark(state, &mut job, "interrupted", Some(INTERRUPTED))?;
        return done(&job);
    }
    let operation = if manual {
        if !authorized(state, &policy, &job).await? {
            mark(state, &mut job, "failed", Some(REVOKED))?;
            return done(&job);
        }
        // An install and a check have different consumers. A check must never
        // replace the signed offer referenced by a pending installation.
        if job["action"] == "install" {
            #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
            {
                let cache = read(state, CACHE)?;
                mark(state, &mut job, "downloading", None)?;
                return Ok(Decision::Install(Box::new(install::Task {
                    job,
                    policy,
                    cache,
                })));
            }
            #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
            anyhow::bail!("Managed installations require Linux amd64");
        }
        ensure!(
            job["action"] == "check" && job["target"].is_null(),
            "Invalid check request"
        );
        Some(Uuid::parse_str(
            job["id"].as_str().context("Missing operation")?,
        )?)
    } else {
        None
    };
    let cache = read(state, CACHE)?;
    let mut schedule: Schedule = cache
        .get("schedule")
        .map(|s| serde_json::from_value(s.clone()))
        .transpose()?
        .unwrap_or_default();
    schedule.reload(Some(checked));
    let check = match schedule.begin(number() as u64, operation) {
        Ok(check) => check,
        Err(skip) => {
            if manual {
                let message = match skip {
                    Skip::WaitUntil(_) => "检查过于频繁或暂时限流，请稍后再试。",
                    _ => INTERRUPTED,
                };
                mark(state, &mut job, "failed", Some(message))?;
            }
            return done(&job);
        }
    };
    if manual {
        mark(state, &mut job, "checking", None)?;
    }
    Ok(Decision::Run(Box::new(Reservation {
        policy,
        job,
        manual,
        schedule,
        check,
    })))
}

async fn check(state: &Path, root: &Path, manifest: &Value) -> Result<Value> {
    let commit = manifest["commit"]
        .as_str()
        .context("Missing release provenance")?;
    let _owner = platform::named_lock(state, "update-worker.lock")?;
    let reserved = match reserve(state, root, commit).await? {
        Decision::Return(view) => return Ok(view),
        Decision::Run(value) => value,
        #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
        Decision::Install(value) => return value.install(root, state, manifest).await,
    };
    let Reservation {
        policy,
        mut job,
        manual,
        mut schedule,
        check,
    } = *reserved;
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    let (result, local) = tokio::join!(
        install::discover_remote(root, &policy, manifest, &check),
        install::inspect_local(root, state, &policy, manifest)
    );
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    let (result, remote) = result;
    #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
    let result = check.run().await;
    let failed = result.is_err();
    let _mailbox = platform::named_lock(state, LOCK)?;
    let current = read(state, JOB)?;
    if current != job {
        schedule.cancel(check);
        return Ok(public(&current));
    }
    if read(state, POLICY)? != policy
        || !trusted(root, &policy).unwrap_or(false)
        || (manual && !authorized(state, &policy, &job).await?)
    {
        schedule.cancel(check);
        if manual {
            mark(state, &mut job, "failed", Some(REVOKED))?;
        }
        return Ok(public(&job));
    }
    ensure!(
        schedule.finish(check, number() as u64, result),
        "Check reservation changed"
    );
    let mut cache = schedule.view().context("Disabled check policy")?;
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    let failed = install::select(state, &policy, &mut cache, failed, remote, local);
    cache["schedule"] = serde_json::to_value(schedule)?;
    save(state, CACHE, &cache)?;
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    if !manual && !failed && automatic::reserve(state, &policy, &cache, &mut job)? {
        drop(_mailbox);
        // Persist first, then revalidate the current administrator. The worker
        // lock remains held across download, verification and restart.
        return install::Task { job, policy, cache }
            .install(root, state, manifest)
            .await;
    }
    if manual && failed {
        mark(state, &mut job, "failed", Some(FAILED))?;
    } else if !failed && (manual || (job["action"] == "check" && job["state"] == "failed")) {
        mark(state, &mut job, "completed", None)?;
    }
    Ok(public(&job))
}

pub(crate) async fn run(root: &Path) -> Result<Value> {
    let state = managed::validate_root(root)?;
    Store::require_stamp(&state)?;
    let manifest = web::package_info().await?;
    check(&state, root, &manifest).await
}
