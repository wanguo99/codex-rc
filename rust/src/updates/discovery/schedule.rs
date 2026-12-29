//! Polling decisions in Unix seconds. The owner supplies verified policy
//! snapshots and a clock. Reload on a settings notification, reserve with
//! begin, run without the mailbox lock, then reload and finish under the lock.
//! Pass None to reload on any policy read error or revocation.
use super::{Cache, Channel, Discovery, Failure, discover};
use crate::updates::{Period, portable};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use uuid::Uuid;

const HOUR: u64 = 3600;
const DAY: u64 = 24 * HOUR;

fn interval(period: Period) -> u64 {
    match period {
        Period::Daily => DAY,
        Period::Weekly => 7 * DAY,
        Period::Monthly => 30 * DAY,
        Period::Off => 0,
    }
}

#[derive(Clone, Serialize, Deserialize)]
pub(in crate::updates) struct Policy {
    managed: bool,
    commit: String,
    version: String,
    channel: Channel,
    period: Period,
    revision: Option<String>,
}

impl Policy {
    /// Pass the verified Linux release manifest's commit, the value of
    /// CODEX_RC_UPDATE_CHECKS, and the Rust portable policy if one exists.
    /// None for the policy means confirmed absence, never a read error.
    pub(in crate::updates) fn portable(
        manifest_commit: Option<&str>,
        checks: Option<&str>,
        settings: Option<&Value>,
    ) -> Option<Self> {
        if !cfg!(target_os = "linux")
            || checks == Some("0")
            || settings.is_some_and(|v| !portable(v))
        {
            return None;
        }
        Self::parse(false, manifest_commit?, settings.unwrap_or(&Value::Null))
    }

    /// Called only by an already authorized managed worker.
    pub(in crate::updates) fn managed(commit: &str, settings: &Value) -> Option<Self> {
        let admins = settings.get("admins")?.as_array()?;
        if settings.get("managed") != Some(&Value::Bool(true))
            || settings.get("portable").is_some_and(|v| v != false)
            || admins.is_empty()
            || !admins
                .iter()
                .all(|v| v.as_str().is_some_and(|id| !id.is_empty()))
        {
            return None;
        }
        Self::parse(true, commit, settings)
    }

    fn parse(managed: bool, commit: &str, settings: &Value) -> Option<Self> {
        if commit.len() != 40 || !commit.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        let period = match settings.get("period") {
            None => Period::Daily,
            Some(v) => serde_json::from_value(v.clone()).ok()?,
        };
        let channel = match settings.get("channel") {
            None => Channel::Stable,
            Some(v) => serde_json::from_value(v.clone()).ok()?,
        };
        if let Some(strategy) = settings.get("strategy") {
            match strategy.as_str()? {
                "ignore" | "notify" => {}
                "auto" if managed && !matches!(period, Period::Off) => {}
                _ => return None,
            }
        }
        let revision = match settings.get("revision") {
            None | Some(Value::Null) => None,
            Some(v) => Some(v.as_str()?.to_owned()),
        };
        Some(Self {
            managed,
            commit: commit.to_owned(),
            version: env!("CARGO_PKG_VERSION").to_owned(),
            channel,
            period,
            revision,
        })
    }

    fn same_release(&self, other: &Self) -> bool {
        self.managed == other.managed
            && self.commit == other.commit
            && self.version == other.version
            && self.channel.text() == other.channel.text()
    }

    fn matches(&self, other: &Self) -> bool {
        self.same_release(other)
            && self.revision == other.revision
            && self.period.text() == other.period.text()
    }
}

#[derive(Debug, PartialEq, Eq)]
pub(in crate::updates) enum Skip {
    Disabled,
    Busy,
    Duplicate,
    WaitUntil(u64),
}

pub(in crate::updates) struct Check {
    id: Uuid,
    policy: Policy,
    cache: Cache,
}

impl Check {
    pub(in crate::updates) async fn run(&self) -> Result<Discovery, Failure> {
        discover(self.policy.channel, &self.policy.version, &self.cache).await
    }
}

/// In-memory for portable use. A managed worker can persist this as a
/// private nested object, separately from the Web-facing candidate fields.
/// Reload the live policy before use, including after deserialization.
#[derive(Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(in crate::updates) struct Schedule {
    policy: Option<Policy>,
    cache: Cache,
    latest: Option<String>,
    checked_at: Option<u64>,
    failed: bool,
    next_check: u64,
    retry_at: u64,
    manual_after: u64,
    operation: Option<Uuid>,
    // A persisted policy is a cache key, never a grant to send a request.
    #[serde(skip)]
    loaded: bool,
    #[serde(skip)]
    running: Option<Uuid>,
}

impl Schedule {
    pub(in crate::updates) fn reload(&mut self, policy: Option<Policy>) {
        self.loaded = policy.is_some();
        match (&self.policy, &policy) {
            (Some(old), Some(new)) if old.same_release(new) => {
                if old.matches(new) {
                    return;
                }
                if !self.failed
                    && let Some(at) = self.checked_at
                {
                    self.next_check = at.saturating_add(interval(new.period));
                }
            }
            _ => {
                self.latest = None;
                self.checked_at = None;
                self.failed = false;
                self.next_check = self.retry_at;
            }
        }
        // The old owner may still return from I/O. Its nonce cannot finish a
        // newer reservation, even if the settings later switch back.
        self.running = None;
        self.policy = policy;
    }

    fn live_policy(&self) -> Option<&Policy> {
        self.policy.as_ref().filter(|_| self.loaded)
    }

    /// None means wait for a policy or job notification, without polling.
    pub(in crate::updates) fn next_check(&self) -> Option<u64> {
        let policy = self.live_policy()?;
        (self.running.is_none() && interval(policy.period) > 0)
            .then_some(self.next_check.max(self.retry_at))
    }

    pub(in crate::updates) fn begin(
        &mut self,
        now: u64,
        operation: Option<Uuid>,
    ) -> Result<Check, Skip> {
        let policy = self.live_policy().ok_or(Skip::Disabled)?;
        if self.running.is_some() {
            return Err(Skip::Busy);
        }
        if operation.is_some() && operation == self.operation {
            return Err(Skip::Duplicate);
        }
        let due = match operation {
            Some(_) if policy.managed => self.retry_at,
            Some(_) => self.retry_at.max(self.manual_after),
            None => self.next_check().ok_or(Skip::Disabled)?,
        };
        if now < due {
            return Err(Skip::WaitUntil(due));
        }
        let policy = policy.clone();
        if operation.is_some() {
            self.operation = operation;
            self.manual_after = now.saturating_add(15);
        }
        let id = Uuid::new_v4();
        self.running = Some(id);
        Ok(Check {
            id,
            policy,
            cache: self.cache.clone(),
        })
    }

    /// Drop the future first. Cancellation cannot clear a newer reservation
    /// or change the last successful check, error or manual cooldown.
    pub(in crate::updates) fn cancel(&mut self, check: Check) {
        if self.running == Some(check.id) {
            self.running = None;
        }
    }

    /// Returns false when a policy reload invalidated this result. The
    /// caller must also discard the candidates in that case.
    pub(in crate::updates) fn finish(
        &mut self,
        check: Check,
        now: u64,
        result: Result<Discovery, Failure>,
    ) -> bool {
        if self.running != Some(check.id) {
            return false;
        }
        self.running = None;
        let Some(policy) = self.policy.as_ref().filter(|p| p.matches(&check.policy)) else {
            return false;
        };
        match result {
            Ok(found) => {
                self.latest = found.latest().map(str::to_owned);
                self.cache = found.cache;
                self.checked_at = Some(now);
                self.failed = false;
                self.retry_at = 0;
                let jitter = u64::from(u32::from_le_bytes(crate::crypto::random())) % 601;
                self.next_check = now.saturating_add(interval(policy.period) + jitter);
            }
            Err(failure) => {
                self.failed = true;
                if let Failure::RateLimited { retry_after, reset } = failure {
                    self.retry_at = if policy.managed {
                        retry_after
                            .filter(|after| *after > 0)
                            .map(|after| now.saturating_add(after))
                            .or_else(|| reset.filter(|at| *at > now))
                            .unwrap_or_else(|| now.saturating_add(HOUR))
                    } else {
                        now.saturating_add(HOUR)
                    };
                }
                self.next_check = now.saturating_add(300).max(self.retry_at);
            }
        }
        true
    }

    pub(in crate::updates) fn portable_view(&self) -> Option<Value> {
        let mut view = self.view()?;
        view["operationId"] = json!(self.operation);
        view["state"] = json!(if self.running.is_some() {
            "checking"
        } else if self.failed {
            "failed"
        } else {
            "idle"
        });
        Some(view)
    }

    /// Fields suitable for the private update-cache.json. The caller owns
    /// job state and must independently verify any installable offer.
    pub(in crate::updates) fn view(&self) -> Option<Value> {
        let policy = self.live_policy()?;
        Some(json!({
            "source": "github", "channel": policy.channel, "period": policy.period,
            "currentCommit": policy.commit, "latest": self.latest,
            "checkedAt": self.checked_at, "installable": false,
            "nextCheck": self.next_check, "retryAt": self.retry_at,
            "error": self.failed.then_some("检查失败，已保留上次结果。"),
        }))
    }
}
