//! The only SQL projection from a Web identity to an SSH destination.
use crate::{
    auth::User,
    store::now,
    trust::{Binding, Os, Pin},
    web::{Api, App, DENIED, MISSING, STALE},
};
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
pub(crate) mod claim;
mod ownership;
pub(crate) mod panel;
pub(crate) mod proposal;
pub(crate) use ownership::{Approval, activate, check_socket_owners, has_policy};
use ownership::{Enrollment, Policy};

// The two projections share one authorization predicate. A visible grant
// without an eligible binding must never yield the SSH destination or attempts.
macro_rules! granted_targets {
    ($($projection:literal),+) => {
        concat!(
            "WITH granted AS (
              SELECT t.id,t.label,t.status,t.config_revision,t.created_at,g.role,g.workspace_id,g.user_id,
                b.id AS binding_id,b.label AS approval_label,b.address,b.port,b.linux_user,b.socket_path,b.host_key,
                c.socket_id,a.operation_id,a.error_code,a.verified_at AS attempt_verified,
                k.revision AS dedicated_revision,k.public_key AS dedicated_public,k.updated_at AS dedicated_updated,
                k.key_version AS dedicated_version,
                CASE WHEN b.id IS NOT NULL THEN
                  (SELECT max(verified_at) FROM connection_attempts WHERE target_id=t.id)
                END AS last_verified
              FROM targets t
              JOIN target_grants g ON g.workspace_id=t.workspace_id AND g.target_id=t.id
              JOIN memberships m ON m.workspace_id=t.workspace_id AND m.user_id=g.user_id
              JOIN users u ON u.id=g.user_id AND u.enabled=1
              LEFT JOIN approved_bindings b ON b.target_id=t.id AND b.workspace_id=g.workspace_id
                AND b.user_id=g.user_id AND b.enabled=1 AND g.role='owner' AND t.status!='disabled'
              LEFT JOIN socket_claims c ON c.binding_id=b.id
              LEFT JOIN target_credentials k ON k.target_id=t.id AND k.binding_id=b.id
                AND k.workspace_id=g.workspace_id AND k.user_id=g.user_id
                AND k.kind='dedicated' AND k.key_version=(
                  SELECT active FROM vault_manifest WHERE id=1 AND typeof(active)='integer'
                    AND active BETWEEN 1 AND 2147483648 AND (SELECT count(*) FROM vault_manifest)=1
                    AND pending IS NULL AND decrypt_until IS NULL AND pending_nonce IS NULL AND pending_check IS NULL)
              LEFT JOIN connection_attempts a ON b.id IS NOT NULL AND a.rowid=(
                SELECT rowid FROM connection_attempts WHERE target_id=t.id
                ORDER BY created_at DESC,rowid DESC LIMIT 1)
              WHERE t.kind='ssh' AND g.user_id=? AND g.workspace_id=? AND t.id=coalesce(?,t.id)
            ) ",
            $($projection),+
        )
    };
}

const VISIBLE: &str = granted_targets!("SELECT * FROM granted ORDER BY label,id LIMIT 128");
// Only upgraded copies may have this optional table. Choose the projection
// inside the same transaction as the grant lookup, without creating it on
// a regular installation or performing a separate query for each target.
async fn owned(db: &mut SqliteConnection) -> Api<&'static str> {
    macro_rules! projection {
        ($pending:literal) => {
            granted_targets!(
                "SELECT g.*,",
                $pending,
                " AS import_pending,
      p.revision AS password_revision,p.updated_at AS password_updated,p.key_version AS password_version,
      coalesce(r.policy,'legacy') AS policy,coalesce(r.revision,0) AS recovery_revision,
      r.start_claimed,r.generation,r.step,r.next_at,r.binding_digest,r.password_revision AS recovery_password,r.key_revision AS recovery_key,r.operation_id AS recovery_operation
      FROM granted g
      LEFT JOIN target_passwords p ON p.target_id=g.id AND p.binding_id=g.binding_id AND p.user_id=g.user_id AND p.workspace_id=g.workspace_id
      LEFT JOIN target_recovery r ON r.target_id=g.id AND r.user_id=g.user_id AND r.workspace_id=g.workspace_id
      WHERE g.binding_id IS NOT NULL
      ORDER BY g.created_at,g.id"
            )
        };
    }
    let checks: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM sqlite_schema WHERE type='table' AND name='restore_connection_checks')",
    )
    .fetch_one(db)
    .await?;
    Ok(if checks {
        projection!(
            "EXISTS(SELECT 1 FROM restore_connection_checks c
             WHERE c.workspace_id=g.workspace_id AND c.user_id=g.user_id AND c.target_id=g.id)"
        )
    } else {
        projection!("0")
    })
}

// Public key metadata identifies the exact dedicated credential an SSH
// transport may rely on. It is never returned by target or status views.
#[derive(Clone, PartialEq)]
pub(crate) struct Dedicated {
    pub revision: i64,
    vault_version: i64,
    public: String,
    updated: f64,
}

impl Dedicated {
    fn decode(row: &SqliteRow) -> Api<Option<Self>> {
        let Some(revision) = row.try_get("dedicated_revision")? else {
            return Ok(None);
        };
        Ok(Some(Self {
            revision,
            vault_version: row.try_get("dedicated_version")?,
            public: row.try_get("dedicated_public")?,
            updated: row.try_get("dedicated_updated")?,
        }))
    }
}

/// A UI summary cannot be used as a Target for any operation.
pub struct Summary {
    pub id: String,
    pub revision: i64,
    pub binding_id: Option<String>,
    pub dedicated: Option<Dedicated>,
    pub error: Option<String>,
    pub operation: Option<String>,
    label: String,
    status: String,
    role: String,
    verified: Option<f64>,
}

impl Summary {
    fn decode(row: SqliteRow) -> Api<Self> {
        Ok(Self {
            id: row.try_get("id")?,
            label: row.try_get("label")?,
            status: row.try_get("status")?,
            role: row.try_get("role")?,
            revision: row.try_get("config_revision")?,
            binding_id: row.try_get("binding_id")?,
            dedicated: Dedicated::decode(&row)?,
            verified: row.try_get("last_verified")?,
            error: row.try_get("error_code")?,
            operation: row.try_get("operation_id")?,
        })
    }

    pub fn view(&self, state: &str) -> Value {
        let manageable = self.binding_id.is_some();
        // Same-account connections already require the configured Web owner.
        // Deployment-level terminal availability is a separate capability.
        json!({"id":self.id,"kind":"ssh","label":self.label,"status":self.status,"role":self.role,
            "manageable":manageable,"configRevision":self.revision,"terminalRestricted":false,
            "connectionState":if manageable {state} else {"offline"},
            "lastVerifiedAt":if manageable {self.verified} else {None}})
    }
}

#[derive(Clone, PartialEq)]
pub struct Target {
    pub id: String,
    pub workspace: String,
    pub owner: String,
    pub label: String,
    approval_label: String,
    pub revision: i64,
    pub binding: Binding,
    pub dedicated: Option<Dedicated>,
    pub operation: Option<String>,
    pub verified: Option<f64>,
    pub error: Option<String>,
    pub password: Option<String>,
    password_version: Option<i64>,
    pub updated: Option<f64>,
    pub recovery: Recovery,
    pub(crate) import_pending: bool,
    attempt_verified: Option<f64>,
    enrollment: Option<Enrollment>,
}

#[derive(Clone, PartialEq, Default)]
pub struct Recovery {
    pub policy: String,
    pub revision: i64,
    pub claimed: bool,
    pub generation: Option<String>,
    pub step: i64,
    pub next: Option<f64>,
    pub digest: Option<String>,
    pub password: Option<String>,
    pub key_revision: Option<i64>,
    pub operation: Option<String>,
}

impl Recovery {
    // The shared schema requires a positive revision. A private legacy proof
    // can exist before the owner has ever written a policy. Reserve a value
    // outside the web revision range for that case only, without changing the
    // storage of any explicit policy revision (including a return to legacy).
    const IMPLICIT: i64 = i64::MAX;
    pub(crate) fn stored_revision(&self) -> i64 {
        if self.revision == 0 && self.policy == "legacy" {
            Self::IMPLICIT
        } else {
            self.revision
        }
    }

    fn read_revision(policy: &str, stored: i64) -> Api<i64> {
        match stored {
            Self::IMPLICIT if policy == "legacy" => Ok(0),
            0..=9_007_199_254_740_992 => Ok(stored),
            _ => Err(DENIED),
        }
    }
}

/// A selection is for one operation. A load failure is never permission
/// to try the other credential, or to substitute a newer revision.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum SavedRevision<'a> {
    Password(&'a str),
    Dedicated(i64),
}

impl SavedRevision<'_> {
    pub(crate) fn matches(self, recovery: &Recovery) -> bool {
        match self {
            Self::Password(id) => {
                recovery.password.as_deref() == Some(id) && recovery.key_revision.is_none()
            }
            Self::Dedicated(id) => recovery.key_revision == Some(id) && recovery.password.is_none(),
        }
    }
}

impl Target {
    pub fn new(user: &User, binding: Binding, label: String) -> Api<Self> {
        let label = label_text(&label)?;
        Ok(Self {
            id: crate::store::id(),
            workspace: user.workspace.clone(),
            owner: user.id.clone(),
            approval_label: label.clone(),
            label,
            revision: 1,
            enrollment: None,
            binding,
            dedicated: None,
            import_pending: false,
            attempt_verified: None,
            operation: None,
            verified: None,
            error: None,
            password: None,
            password_version: None,
            updated: None,
            recovery: Recovery {
                policy: "legacy".to_owned(),
                ..Default::default()
            },
        })
    }
    fn decode(user: &User, row: SqliteRow) -> Api<Self> {
        let login: String = row.try_get("linux_user")?;
        let socket: String = row.try_get("socket_path")?;
        let os = if socket == "windows-default" {
            Os::Windows
        } else if socket == format!("macos-default:{login}") {
            Os::Macos
        } else if crate::config::valid_socket_path(&socket) {
            Os::Linux
        } else {
            return Err(DENIED);
        };
        let addr = crate::config::address(row.try_get("address")?, row.try_get("port")?)
            .map_err(|_| DENIED)?;
        let binding = Binding::approved(
            row.try_get("binding_id")?,
            addr,
            Pin::parse(os, row.try_get("host_key")?).map_err(|_| DENIED)?,
            login,
            if os == Os::Macos {
                "macos-default".into()
            } else {
                socket
            },
        );
        let policy: String = row.try_get("policy")?;
        let recovery = Recovery {
            revision: Recovery::read_revision(&policy, row.try_get("recovery_revision")?)?,
            policy,
            claimed: row
                .try_get::<Option<bool>, _>("start_claimed")?
                .unwrap_or(false),
            generation: row.try_get("generation")?,
            step: row.try_get::<Option<i64>, _>("step")?.unwrap_or(0),
            next: row.try_get("next_at")?,
            digest: row.try_get("binding_digest")?,
            password: row.try_get("recovery_password")?,
            key_revision: row.try_get("recovery_key")?,
            operation: row.try_get("recovery_operation")?,
        };
        Ok(Self {
            id: row.try_get("id")?,
            label: row.try_get("label")?,
            approval_label: row.try_get("approval_label")?,
            workspace: user.workspace.clone(),
            owner: user.id.clone(),
            revision: row.try_get("config_revision")?,
            enrollment: None,
            binding,
            dedicated: Dedicated::decode(&row)?,
            import_pending: row.try_get("import_pending")?,
            attempt_verified: row.try_get("attempt_verified")?,
            operation: row.try_get("operation_id")?,
            verified: row.try_get("last_verified")?,
            error: row.try_get("error_code")?,
            password: row.try_get("password_revision")?,
            password_version: row.try_get("password_version")?,
            updated: row.try_get("password_updated")?,
            recovery,
        })
    }
    /// A verified transport may finish recording its loss after a manual
    /// request read the target. Only that operation's one-way NULL -> lost
    /// transition is independent of the credentials submitted by its owner.
    pub(crate) fn same_manual_admission(&self, earlier: &Self) -> bool {
        if self == earlier {
            return true;
        }
        if self.attempt_verified.is_none()
            || self.operation.is_none()
            || earlier.error.is_some()
            || self.error.as_deref() != Some("codex_connection_lost")
        {
            return false;
        }
        let mut previous = self.clone();
        previous.error = None;
        previous == *earlier
    }
    pub fn manually_offline(&self) -> bool {
        self.error.as_deref() == Some("manual_disconnect")
    }
    pub(crate) fn saved_revision(&self) -> Option<SavedRevision<'_>> {
        // Match saved_restore_revisions: metadata created after the most
        // recent successful verification cannot itself trigger a login.
        let verified = self.verified.filter(|at| at.is_finite())?;
        if let (Some(password), Some(at)) = (&self.password, self.updated)
            && at.is_finite()
            && at <= verified
        {
            return Some(SavedRevision::Password(password));
        }
        self.dedicated
            .as_ref()
            .filter(|key| key.updated.is_finite() && key.updated <= verified)
            .map(|key| SavedRevision::Dedicated(key.revision))
    }
    fn saved_proof(&self) -> bool {
        !self.import_pending
            && self
                .saved_revision()
                .is_some_and(|s| s.matches(&self.recovery))
            && self
                .recovery
                .digest
                .as_ref()
                .is_some_and(|d| d.len() == 64 && d.bytes().all(|b| b.is_ascii_hexdigit()))
    }
    pub fn verified_credentials(&self) -> bool {
        self.attempt_verified.is_some()
            && self.saved_proof()
            && matches!(self.error.as_deref(), None | Some("codex_connection_lost"))
            && self.operation.is_some()
            && self.recovery.operation == self.operation
    }
    // A Python import can also lack the optional checkpoint altogether.
    // Never infer a new extended grant from a replaced credential.
    pub(crate) fn needs_import_verification(&self, imported_python: bool) -> bool {
        self.error.is_none()
            && self.recovery.policy != "disabled"
            && (self.import_pending
                || (imported_python
                    && self.attempt_verified.is_some()
                    && self.saved_revision().is_some_and(|s| {
                        self.recovery.policy == "legacy"
                            || (self.recovery.password.is_none()
                                && self.recovery.key_revision.is_none())
                            || s.matches(&self.recovery)
                    })
                    && !self.verified_credentials()))
    }
    // A login on a new device may follow an earlier failed authentication.
    // Its creation time and the last stop are checked in the admission transaction.
    pub fn login_candidate(&self) -> bool {
        self.recovery.policy == "legacy"
            && self
                .recovery
                .operation
                .as_ref()
                .is_some_and(|op| !op.is_empty())
            && (self.verified_credentials()
                || (self.saved_proof()
                    && !matches!(
                        self.error.as_deref(),
                        None | Some("manual_disconnect" | "codex_account_changed")
                    )))
    }
    // A crash during verification leaves the claimed operation unverified.
    // Only an already-authorized generation may continue that persisted round.
    pub(crate) fn extended_candidate(&self) -> bool {
        self.recovery.policy == "enabled"
            && (self.verified_credentials()
                || (self.attempt_verified.is_some()
                    && self.error.as_deref() == Some("authorization_changed")
                    && self.operation.is_some()
                    && self.recovery.operation == self.operation
                    && self.saved_proof())
                || (self.recovery.generation.is_some()
                    && self.recovery.step > 0
                    && self
                        .operation
                        .as_deref()
                        .is_some_and(|op| op.starts_with("recovery-"))
                    && self.recovery.operation == self.operation
                    && self.saved_proof()
                    && matches!(
                        self.error.as_deref(),
                        None | Some(
                            "authorization_changed"
                                | "ssh_connection"
                                | "ssh_socket_unavailable"
                                | "codex_handshake"
                                | "codex_initialize_failed"
                                | "codex_connection_lost"
                        )
                    )))
    }
    pub fn can_restore(&self) -> bool {
        self.recovery.policy != "disabled" && self.verified_credentials()
    }
    // Retry operations and their timers advance within a round. The owner,
    // SSH binding, credential versions and identity grant must stay fixed.
    pub(crate) fn same_recovery_grant(&self, other: &Self) -> bool {
        self.matches(other)
            && self.import_pending == other.import_pending
            && self.password == other.password
            && self.password_version == other.password_version
            && self.updated == other.updated
            && self.recovery.revision == other.recovery.revision
            && self.recovery.policy == other.recovery.policy
            && self.recovery.password == other.recovery.password
            && self.recovery.key_revision == other.recovery.key_revision
            && self.recovery.digest == other.recovery.digest
    }
    pub fn matches(&self, other: &Self) -> bool {
        self.same_binding(other)
            && self.revision == other.revision
            && self.dedicated == other.dedicated
    }
    pub fn same_binding(&self, other: &Self) -> bool {
        self.id == other.id
            && self.owner == other.owner
            && self.workspace == other.workspace
            && self.binding == other.binding
    }
    pub async fn insert(&self, db: &mut SqliteConnection, user: &User) -> Api<()> {
        self.check_enrollment(db, user).await?;
        let time = now();
        insert_target(db, user, &self.id, &self.label, time).await?;
        self.publish_binding(db, time).await
    }
    pub async fn attempt(
        &self,
        db: &mut SqliteConnection,
        operation: &str,
        error: Option<&str>,
    ) -> Api<()> {
        let time = now();
        sqlx::query("INSERT INTO connection_attempts(target_id,operation_id,created_at,verified_at,error_code) VALUES(?,?,?,?,?)")
            .bind(&self.id).bind(operation).bind(time).bind(error.is_none().then_some(time)).bind(error).execute(db).await?;
        Ok(())
    }
    pub fn status(&self, state: &str, epoch: Option<&str>, error: Option<&str>) -> Value {
        json!({"targetId":self.id,"binding":self.binding.view(&self.id,&self.approval_label),"state":state,"connectionEpoch":epoch,
            "operationId":self.operation,"lastVerifiedAt":self.verified,"errorCode":error,"manuallyDisconnected":self.manually_offline(),
            "recoveryPolicy":self.recovery.policy,"recoveryRevision":self.recovery.revision})
    }
}

async fn insert_target(
    db: &mut SqliteConnection,
    user: &User,
    target: &str,
    label: &str,
    time: f64,
) -> Api<()> {
    sqlx::query("INSERT INTO targets(id,workspace_id,label,kind,status,created_at) VALUES(?,?,?,'ssh','unconfigured',?)")
            .bind(target).bind(&user.workspace).bind(label).bind(time).execute(&mut *db).await?;
    sqlx::query(
        "INSERT INTO target_grants(workspace_id,target_id,user_id,role) VALUES(?,?,?,'owner')",
    )
    .bind(&user.workspace)
    .bind(target)
    .bind(&user.id)
    .execute(&mut *db)
    .await?;
    Ok(())
}

pub fn label_text(raw: &str) -> Api<String> {
    if raw.is_empty() || raw.chars().count() > 120 {
        return Err(crate::web::INVALID_BODY);
    }
    let s = raw.trim();
    if s.is_empty() || s.chars().any(|c| c < ' ') {
        return Err(crate::web::Fault(
            axum::http::StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "环境名称无效。",
        ));
    }
    Ok(s.to_owned())
}
enum Access {
    Visible,
    Owned,
}

async fn rows(
    app: &App,
    user: &User,
    access: Access,
    target: Option<&str>,
) -> Api<(Option<Policy>, Vec<SqliteRow>)> {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    let policy = Policy::load(&mut tx, MISSING).await?;
    let query = match access {
        Access::Visible => VISIBLE,
        Access::Owned => owned(&mut tx).await?,
    };
    let rows = sqlx::query(query)
        .bind(&user.id)
        .bind(&user.workspace)
        .bind(target)
        .fetch_all(&mut *tx)
        .await?;
    tx.commit().await?;
    Ok((policy, rows))
}

pub async fn visible(app: &App, user: &User, target: Option<&str>) -> Api<Vec<Summary>> {
    let (policy, rows) = rows(app, user, Access::Visible, target).await?;
    rows.into_iter()
        .map(|row| {
            let permitted = permits(&policy, user, &row)?;
            let mut summary = Summary::decode(row)?;
            if !permitted {
                summary.binding_id = None;
                summary.dedicated = None;
                summary.verified = None;
                summary.operation = None;
                summary.error = None;
            }
            Ok(summary)
        })
        .collect()
}

pub async fn list(app: &App, user: &User) -> Api<Vec<Target>> {
    let (policy, rows) = rows(app, user, Access::Owned, None).await?;
    let mut result = Vec::new();
    for row in rows {
        if permits(&policy, user, &row)? {
            result.push(Target::decode(user, row)?);
        }
    }
    Ok(result)
}

fn permits(policy: &Option<Policy>, user: &User, row: &SqliteRow) -> Api<bool> {
    match policy {
        Some(policy) => policy.permits(user, row),
        None => Ok(row.try_get::<Option<&str>, _>("socket_id")?.is_none()),
    }
}

pub async fn lookup(db: &mut SqliteConnection, user: &User, target: &str) -> Api<Target> {
    user.validate(db, false).await?;
    let policy = Policy::load(db, MISSING).await?;
    let row = sqlx::query(owned(db).await?)
        .bind(&user.id)
        .bind(&user.workspace)
        .bind(target)
        .fetch_one(&mut *db)
        .await?;
    if !permits(&policy, user, &row)? {
        return Err(MISSING);
    }
    Target::decode(user, row)
}
pub async fn get(app: &App, user: &User, target: &str) -> Api<Target> {
    let mut tx = app.store.db.begin().await?;
    let t = lookup(&mut tx, user, target).await?;
    tx.commit().await?;
    if app.stop.is_cancelled() {
        return Err(STALE);
    }
    Ok(t)
}

#[cfg(test)]
mod import_tests {
    use super::*;

    #[test]
    fn import_hint_requires_usable_credentials_and_yields_to_stop_or_error() {
        let mut target = Target {
            id: "target".into(),
            workspace: "workspace".into(),
            owner: "owner".into(),
            label: "fixture".into(),
            approval_label: "fixture".into(),
            revision: 1,
            binding: Binding::approved(
                "binding".into(),
                ([127, 0, 0, 1], 22).into(),
                Pin {
                    os: Os::Linux,
                    key: String::new(),
                },
                "fixture".into(),
                Os::Linux.socket("fixture"),
            ),
            dedicated: None,
            operation: Some("verified".into()),
            verified: Some(2.0),
            error: None,
            password: Some("revision".into()),
            password_version: Some(1),
            updated: Some(1.0),
            recovery: Recovery {
                policy: "legacy".into(),
                ..Default::default()
            },
            attempt_verified: Some(2.0),
            import_pending: false,
            enrollment: None,
        };
        for error in [
            "manual_disconnect",
            "codex_account_changed",
            "ssh_authentication",
        ] {
            target.error = Some(error.into());
            assert!(!target.needs_import_verification(true));
            assert!(!target.login_candidate());
        }
        target.error = None;
        assert!(target.needs_import_verification(true));
        assert!(!target.needs_import_verification(false));
        assert!(!target.login_candidate());
        target.recovery.password = target.password.clone();
        target.recovery.operation = target.operation.clone();
        assert!(!target.login_candidate());
        target.recovery.digest = Some("a".repeat(64));
        assert!(target.login_candidate());
        assert!(!target.needs_import_verification(true));
        target.import_pending = true;
        assert!(target.needs_import_verification(false));
        assert!(!target.login_candidate());
        target.recovery.policy = "disabled".into();
        assert!(!target.needs_import_verification(true));
        target.recovery.policy = "enabled".into();
        assert!(!target.extended_candidate());
        assert!(!target.can_restore());
        target.import_pending = false;
        assert!(target.extended_candidate());
        target.recovery.password = None;
        assert!(target.needs_import_verification(true));
        assert!(!target.needs_import_verification(false));
        assert!(!target.extended_candidate());
        target.recovery.password = target.password.clone();
        target.recovery.operation = None;
        assert!(!target.extended_candidate());
        assert!(target.needs_import_verification(true));
        target.password = Some("replaced".into());
        assert!(!target.needs_import_verification(true));
        target.recovery.policy = "legacy".into();
        target.updated = Some(3.0);
        assert!(!target.needs_import_verification(true));
        assert!(!target.login_candidate());
    }
}
