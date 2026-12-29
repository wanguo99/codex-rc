//! Portable releases consult only the public release index. Settings survive
//! restarts, while the cache and manual request id belong to this process.
use super::{
    POLICY, channel, conflict,
    discovery::schedule::{Policy, Schedule, Skip},
    number, portable, read_named,
};
use crate::web::{Api, App, DENIED, INTERNAL};
use serde_json::{Value, json};
use std::{path::Path, sync::Mutex, time::Duration};
use tokio::sync::Notify;
use uuid::Uuid;

pub(super) const PREFERENCES: &str = "update-notice-settings.json";

#[derive(Default)]
pub(crate) struct Notices {
    state: Mutex<Schedule>,
    wake: Notify,
}

fn manifest() -> Option<&'static str> {
    if !cfg!(target_os = "linux")
        || !matches!(
            option_env!("CODEX_RC_BUILD_PROFILE"),
            Some("build" | "update" | "package")
        )
        || std::env::var_os("CODEX_RC_UPDATE_CHECKS").is_some_and(|value| value == "0")
    {
        return None;
    }
    option_env!("CODEX_RC_RUST_COMMIT").filter(|s| super::commit_id(s))
}

pub(super) fn policy(dir: &Path) -> Api<Option<Value>> {
    // A malformed or unreadable managed policy must never grant portable access.
    if let Some(installed) = read_named(dir, POLICY)? {
        return Ok(Some(installed));
    }
    let Some(commit) = manifest() else {
        return Ok(None);
    };
    let selected =
        read_named(dir, PREFERENCES)?.unwrap_or_else(|| json!({"portable":true,"managed":false}));
    Policy::portable(Some(commit), None, Some(&selected)).ok_or(DENIED)?;
    Ok(Some(selected))
}

impl Notices {
    fn refresh(&self, current: &Value) -> Api<std::sync::MutexGuard<'_, Schedule>> {
        let mut state = self.state.lock().map_err(|_| INTERNAL)?;
        state.reload(Policy::portable(manifest(), None, Some(current)));
        Ok(state)
    }

    pub(super) fn view(&self, current: &Value) -> Api<Value> {
        let state = self.refresh(current)?;
        let fields = state.portable_view().unwrap_or(Value::Null);
        Ok(json!({
            "source":"github","managed":false,"configurable":true,"localAvailable":false,"localCommit":null,
            "channel":channel(current),"strategy":current["strategy"].as_str().unwrap_or("notify"),
            "period":current["period"].as_str().unwrap_or("daily"),"revision":current["revision"].as_str(),
            "latest":fields["latest"],"currentCommit":fields["currentCommit"],"checkedAt":fields["checkedAt"],
            "state":fields["state"].as_str().unwrap_or("idle"),"error":fields["error"],"operationId":fields["operationId"],
            "installable":false,"installPhase":null,"downloadedBytes":null,"totalBytes":null,
        }))
    }

    pub(super) fn changed(&self, current: &Value) -> Api<()> {
        drop(self.refresh(current)?);
        self.wake.notify_one();
        Ok(())
    }

    async fn check(&self, app: &App, current: &Value, operation: Option<Uuid>) -> Api<()> {
        if policy(&app.cfg.dir)?.as_ref() != Some(current) || !portable(current) {
            return Err(DENIED);
        }
        let check = {
            let mut state = self.refresh(current)?;
            match state.begin(number() as u64, operation) {
                Ok(check) => check,
                Err(Skip::Disabled) => return Err(DENIED),
                Err(Skip::WaitUntil(_)) if operation.is_some() => {
                    return Err(conflict("检查过于频繁或暂时限流，请稍后再试。"));
                }
                Err(_) => return Ok(()),
            }
        };
        let outcome = tokio::select! {
            biased;
            _=app.draining.cancelled()=>None,
            result=check.run()=>Some(result),
        };
        let live = policy(&app.cfg.dir);
        let mut state = self.state.lock().map_err(|_| INTERNAL)?;
        if live.as_ref().ok().and_then(Option::as_ref) != Some(current) || outcome.is_none() {
            state.cancel(check);
            return Err(DENIED);
        }
        if let Some(result) = outcome {
            state.finish(check, number() as u64, result);
            self.wake.notify_one();
        }
        Ok(())
    }

    pub(super) async fn manual(app: App, policy: Value, operation: Uuid) -> Api<()> {
        let tasks = app.tasks.requests.clone();
        // A dropped POST must not orphan a reservation or generate a second lookup.
        tasks
            .spawn(async move { app.notices.check(&app, &policy, Some(operation)).await })
            .await
            .map_err(|_| INTERNAL)?
    }

    pub(crate) async fn maintain(app: App) {
        if manifest().is_none() {
            return;
        }
        loop {
            if app.draining.is_cancelled() {
                return;
            }
            let notices = &app.notices;
            let Ok(Some(current)) = policy(&app.cfg.dir) else {
                return;
            };
            if !portable(&current) {
                return;
            }
            let _ = notices.check(&app, &current, None).await;
            let deadline = notices
                .state
                .lock()
                .ok()
                .and_then(|state| state.next_check());
            let delay = deadline
                .map(|t| t.saturating_sub(number() as u64).clamp(30, 3600))
                .unwrap_or(3600);
            tokio::select! {
                _=app.draining.cancelled()=>return,
                _=notices.wake.notified()=>(),
                _=tokio::time::sleep(Duration::from_secs(delay))=>(),
            }
        }
    }
}
