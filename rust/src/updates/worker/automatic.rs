//! The requestor delegates a specific managed policy revision. This is an
//! offline daemon grant, not a persisted browser session. Record an attempt
//! before consuming it; an interrupted action must never be replayed.
use super::{CACHE, mark, number, read, save};
use crate::{
    store::Store,
    updates::{channel, commit_id, release::manifest},
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use sqlx::Connection;
use std::path::Path;
use uuid::Uuid;

const ATTEMPT: &str = "update-automatic-attempt.json";

fn delegated(policy: &Value, source: &Value) -> bool {
    policy["managed"] == true
        && policy["policyVersion"] == 2
        && policy["strategy"] == "auto"
        && matches!(
            policy["period"].as_str(),
            Some("daily" | "weekly" | "monthly")
        )
        && policy["revision"]
            .as_str()
            .is_some_and(|s| Uuid::parse_str(s).is_ok())
        && policy["owner"].as_str().is_some_and(|s| !s.is_empty())
        && policy["admins"]
            .as_array()
            .is_some_and(|a| a.contains(&policy["owner"]))
        && matches!(source.as_str(), Some("github" | "local"))
        && policy.get("source").is_none_or(|s| s == source)
}

pub(super) async fn valid(state: &Path, policy: &Value, job: &Value) -> Result<bool> {
    if !delegated(policy, &job["source"])
        || job["action"] != "install"
        || !job["identity"].is_null()
        || job["owner"] != policy["owner"]
        || job["channel"] != channel(policy)
        || job["revision"] != policy["revision"]
        || job["enrollment"] != policy["enrollment"]
        || read(state, ATTEMPT)?
            != json!({"revision":policy["revision"],"manifest":job["offer"]["manifestHash"]})
    {
        return Ok(false);
    }
    let mut db = Store::monitor_ledger(state).await?;
    let valid:bool=sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM users WHERE id=? AND enabled=1 AND departed_at IS NULL AND platform_role='admin' AND must_change_password=0)")
         .bind(policy["owner"].as_str()).fetch_one(&mut db).await?;
    db.close().await?;
    Ok(valid)
}

/// Caller owns both the worker and mailbox locks. Manual checks never call this.
pub(super) fn reserve(
    state: &Path,
    policy: &Value,
    cache: &Value,
    job: &mut Value,
) -> Result<bool> {
    if policy["strategy"] != "auto"
        || cache["installable"] != true
        || policy.get("source").is_some_and(|s| s != &cache["source"])
    {
        return Ok(false);
    }
    ensure!(
        cache == &read(state, CACHE)?
            && cache["channel"] == channel(policy)
            && cache["manifestHash"]
                .as_str()
                .is_some_and(|v| manifest::is_hex(v, 64))
            && cache["currentCommit"].as_str().is_some_and(commit_id)
            && policy["revision"].is_string(),
        "Unexpected automatic update"
    );
    let attempt = json!({"revision":policy["revision"],"manifest":cache["manifestHash"]});
    if read(state, ATTEMPT)? == attempt {
        return Ok(false);
    }
    let target = if cache["source"] == "local" {
        &cache["localCommit"]
    } else {
        &cache["latest"]
    };
    ensure!(target.is_string(), "Missing automatic selection");
    let offer = crate::updates::offer(cache);
    let mut pending = json!({"id":Uuid::new_v4(),"action":"install","automatic":true,
        "owner":policy["owner"],"submitted":number(),"channel":channel(policy),
        "source":cache["source"],"revision":policy["revision"],"target":target,
        "enrollment":policy["enrollment"],"offer":offer});
    save(state, ATTEMPT, &attempt)?;
    mark(state, &mut pending, "downloading", None)?;
    *job = pending;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn last_attempt_survives_restarts_and_pins_one_revision_and_manifest() {
        let (_root, dir) = crate::platform::test_directory().unwrap();
        let mut policy = json!({"channel":"stable","managed":true,"policyVersion":2,
            "owner":"admin","revision":Uuid::new_v4(),"enrollment":Uuid::new_v4(),
            "period":"daily","strategy":"auto","admins":["admin"]});
        let mut cache = json!({"channel":"stable","source":"github","latest":"1.2.0",
            "manifestHash":"1".repeat(64),"currentCommit":"2".repeat(40),"installable":true});
        let mut job = Value::Null;
        let put = |policy: &Value, cache: &Value, job: &mut Value| {
            save(&dir, CACHE, cache).unwrap();
            reserve(&dir, policy, cache, job).unwrap()
        };
        assert!(put(&policy, &cache, &mut job));
        let initial = job.clone();
        assert!(!put(&policy, &cache, &mut job));
        assert_eq!(job, initial);
        assert_eq!(job["target"], "1.2.0");
        assert_eq!(read(&dir, crate::updates::JOB).unwrap(), job);
        assert!(delegated(&policy, &cache["source"]));
        policy["source"] = json!("local");
        cache["manifestHash"] = json!("3".repeat(64));
        assert!(!put(&policy, &cache, &mut job));
        assert!(!delegated(&policy, &cache["source"]));
        policy["source"] = json!("github");
        assert!(put(&policy, &cache, &mut job));
        policy["revision"] = json!(Uuid::new_v4());
        assert!(put(&policy, &cache, &mut job));
        assert!(!put(&policy, &cache, &mut job));
        cache["manifestHash"] = json!("1".repeat(64));
        assert!(put(&policy, &cache, &mut job));
        for (key, value) in [
            ("admins", json!([])),
            ("managed", json!(false)),
            ("strategy", json!("ignore")),
            ("period", json!("off")),
            ("policyVersion", json!(1)),
            ("owner", Value::Null),
        ] {
            let mut changed = policy.clone();
            changed[key] = value;
            assert!(!delegated(&changed, &cache["source"]));
        }
    }
}
