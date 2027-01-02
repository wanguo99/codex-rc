//! Read the deployment's already activated schema-25 socket inventory. Neither
//! a configured host key nor a bare socket_claims row can establish ownership.
mod inspect;
mod provision;
use super::Target;
use crate::{
    auth::User,
    config::{endpoint, valid_socket_path as valid_path},
    trust::{Os, Pin, login_name},
    web::{Api, Fault, MISSING},
};
use axum::http::StatusCode;
pub(crate) use inspect::check_socket_owners;
pub(crate) use provision::{Approval, activate};
use serde::{Deserialize, Serialize};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
use std::{
    collections::{HashMap, HashSet},
    net::SocketAddr,
};

const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "此环境已登记或不可用，请在环境列表核对。",
);

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Inventory {
    hosts: Vec<Host>,
    sockets: Vec<Owner>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Host {
    id: String,
    endpoints: Vec<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Owner {
    id: String,
    host: String,
    user_id: String,
    workspace_id: String,
    linux_user: String,
    paths: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    local_socket: Option<String>,
}
impl Owner {
    fn matches(&self, user: &User, login: &str) -> bool {
        self.user_id == user.id && self.workspace_id == user.workspace && self.linux_user == login
    }
}
pub(super) struct Policy {
    revision: String,
    hosts: HashMap<SocketAddr, (String, String)>,
    paths: HashMap<String, HashMap<String, usize>>,
    owners: Vec<Owner>,
}

fn identifier(value: &str) -> bool {
    (1..=64).contains(&value.len())
        && value.as_bytes()[0].is_ascii_alphanumeric()
        && value
            .bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || matches!(c, b'-' | b'_'))
}

fn uuid(value: &str) -> bool {
    uuid::Uuid::parse_str(value).is_ok_and(|id| id.to_string() == value)
}

impl Policy {
    fn parse(revision: String, data: &str, keys: &str) -> Option<Self> {
        let inventory = serde_json::from_str(data).ok()?;
        let pins: Vec<(String, u16, String)> = serde_json::from_str(keys).ok()?;
        let mut pinned = HashMap::new();
        for (ip, port, key) in pins {
            let key = Pin::parse(Os::Linux, &key).ok()?.key;
            if pinned
                .insert(crate::config::address(&ip, port).ok()?, key)
                .is_some()
            {
                return None;
            }
        }
        Self::compile(revision, inventory, pinned, true)
    }

    fn compile(
        revision: String,
        inventory: Inventory,
        mut pinned: HashMap<SocketAddr, String>,
        exact: bool,
    ) -> Option<Self> {
        let Inventory { hosts, sockets } = inventory;
        let mut policy = Self {
            revision,
            hosts: HashMap::new(),
            paths: HashMap::new(),
            owners: sockets,
        };
        let mut by_key = HashMap::new();
        for host in hosts {
            if !identifier(&host.id)
                || host.endpoints.is_empty()
                || policy
                    .paths
                    .insert(host.id.clone(), HashMap::new())
                    .is_some()
            {
                return None;
            }
            for alias in host.endpoints {
                let addr = endpoint(&alias).ok()?;
                let key = pinned.remove(&addr)?;
                if by_key
                    .insert(key.clone(), host.id.clone())
                    .is_some_and(|id| id != host.id)
                {
                    return None;
                }
                policy.hosts.insert(addr, (host.id.clone(), key));
            }
        }
        if (exact && !pinned.is_empty()) || !uuid(&policy.revision) {
            return None;
        }
        let mut ids = HashSet::new();
        let mut legacy = false;
        for (index, owner) in policy.owners.iter().enumerate() {
            let paths = policy.paths.get_mut(&owner.host)?;
            if !identifier(&owner.id)
                || !ids.insert(&owner.id)
                || !uuid(&owner.user_id)
                || !uuid(&owner.workspace_id)
                || login_name(&owner.linux_user, Os::Linux).is_err()
                || owner.paths.is_empty()
            {
                return None;
            }
            for path in &owner.paths {
                if !valid_path(path) || paths.insert(path.clone(), index).is_some() {
                    return None;
                }
            }
            // A retired direct socket marker is never a source of SSH authority.
            if let Some(path) = &owner.local_socket {
                if legacy || !valid_path(path) {
                    return None;
                }
                legacy = true;
            }
        }
        Some(policy)
    }

    pub(super) async fn load(db: &mut SqliteConnection, invalid: Fault) -> Api<Option<Self>> {
        let row: Option<(String, String, String)> =
            sqlx::query_as("SELECT revision,inventory,pins FROM socket_policy WHERE id=1")
                .fetch_optional(db)
                .await?;
        row.map(|(revision, data, keys)| Self::parse(revision, &data, &keys).ok_or(invalid))
            .transpose()
    }

    // An unapproved request does not have a host key. It can describe an
    // unknown endpoint, but must never conflict with a declared owner.
    pub(super) fn conflicts(&self, user: &User, addr: SocketAddr, path: &str, login: &str) -> bool {
        self.hosts
            .get(&addr)
            .and_then(|(host, _)| self.paths.get(host)?.get(path))
            .is_some_and(|&idx| !self.owners[idx].matches(user, login))
    }

    fn socket(
        &self,
        scope: (&str, &str),
        addr: SocketAddr,
        key: &str,
        path: &str,
        login: &str,
    ) -> Option<&str> {
        let (host, pin) = self.hosts.get(&addr)?;
        let owner = self.owners.get(*self.paths.get(host)?.get(path)?)?;
        (key == pin
            && owner.user_id == scope.0
            && owner.workspace_id == scope.1
            && login == owner.linux_user)
            .then_some(owner.id.as_str())
    }

    pub(super) fn permits(&self, user: &User, row: &SqliteRow) -> Api<bool> {
        let Some(claim) = row.try_get::<Option<&str>, _>("socket_id")? else {
            return Ok(false);
        };
        let addr = crate::config::address(row.try_get("address")?, row.try_get("port")?)
            .map_err(|_| MISSING)?;
        let pin = Pin::parse(Os::Linux, row.try_get("host_key")?).map_err(|_| MISSING)?;
        Ok(self.socket(
            (&user.id, &user.workspace),
            addr,
            &pin.key,
            row.try_get("socket_path")?,
            row.try_get("linux_user")?,
        ) == Some(claim))
    }
}

pub(crate) async fn has_policy(db: &mut SqliteConnection) -> Api<bool> {
    Ok(
        sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM socket_policy WHERE id=1)")
            .fetch_one(db)
            .await?,
    )
}

/// Hold the exact prospective authorization across SSH verification. The final
/// check and claim publication run under the same BEGIN IMMEDIATE transaction.
#[derive(Clone, PartialEq)]
pub(super) struct Enrollment {
    claim: Option<(String, String)>,
    approval: Option<(String, String)>,
}

pub(super) const LIMIT: i64 = 128;
pub(super) async fn counts(db: &mut SqliteConnection, user: &User) -> Api<(i64, i64)> {
    Ok(sqlx::query_as(
            "SELECT (SELECT COUNT(*) FROM approved_bindings WHERE user_id=? AND enabled=1),
                (SELECT COUNT(*) FROM target_grants g JOIN targets t ON t.id=g.target_id AND t.workspace_id=g.workspace_id
                WHERE g.workspace_id=? AND g.user_id=? AND t.kind='ssh')"
        ).bind(&user.id).bind(&user.workspace).bind(&user.id).fetch_one(db).await?)
}

impl Target {
    pub(crate) fn enrollment_socket(&self) -> Option<&str> {
        self.enrollment
            .as_ref()?
            .claim
            .as_ref()
            .map(|(_, socket_id)| socket_id.as_str())
    }

    pub fn is_enrolling(&self) -> bool {
        self.enrollment.is_some()
    }

    async fn enrollment(&self, db: &mut SqliteConnection, user: &User) -> Api<Enrollment> {
        user.validate(db, false).await?;
        if self.owner != user.id || self.workspace != user.workspace {
            return Err(CONFLICT);
        }
        let b = &self.binding;
        let claim = match Policy::load(db, CONFLICT).await? {
            None => None,
            Some(policy) => {
                let socket = policy
                    .socket(
                        (&user.id, &user.workspace),
                        b.addr,
                        &b.pin.key,
                        &b.socket,
                        &b.login,
                    )
                    .ok_or(CONFLICT)?
                    .to_owned();
                Some((policy.revision, socket))
            }
        };
        let socket_id = claim.as_ref().map(|(_, socket)| socket.as_str());
        let path = b.persisted_socket();
        let ip = b.addr.ip().to_string();
        // The uniqueness indexes are per owner. Also reject conflicting pins,
        // accounts or aliases belonging to any *other* enabled binding.
        let rows = sqlx::query(
            "SELECT b.*,c.socket_id FROM approved_bindings b
             LEFT JOIN socket_claims c ON c.binding_id=b.id
             WHERE b.enabled=1 AND (c.socket_id=? OR (b.socket_path=? AND
             ((b.address=? AND b.port=?) OR substr(b.host_key,1,80)=?)))",
        )
        .bind(socket_id)
        .bind(&path)
        .bind(&ip)
        .bind(b.addr.port())
        .bind(&b.pin.key)
        .fetch_all(&mut *db)
        .await?;
        let mut approval = None;
        for row in rows {
            if row.try_get::<&str, _>("address")? != ip
                || row.try_get::<u16, _>("port")? != b.addr.port()
                || row.try_get::<&str, _>("linux_user")? != b.login
                || row.try_get::<&str, _>("socket_path")? != path
                || Pin::parse(b.pin.os, row.try_get("host_key")?).map_err(|_| CONFLICT)? != b.pin
                || row.try_get::<Option<&str>, _>("socket_id")? != socket_id
            {
                return Err(CONFLICT);
            }
            if row.try_get::<&str, _>("user_id")? == user.id
                && row.try_get::<&str, _>("workspace_id")? == user.workspace
            {
                if row.try_get::<Option<&str>, _>("target_id")?.is_some() || approval.is_some() {
                    return Err(CONFLICT);
                }
                approval = Some((row.try_get("id")?, row.try_get("label")?));
            } else if claim.is_some() {
                return Err(CONFLICT);
            }
        }
        let (bindings, targets) = counts(db, user).await?;
        if (approval.is_none() && bindings >= LIMIT) || targets >= LIMIT {
            return Err(CONFLICT);
        }
        Ok(Enrollment { claim, approval })
    }

    pub async fn prepare(&mut self, db: &mut SqliteConnection, user: &User) -> Api<()> {
        let plan = self.enrollment(db, user).await?;
        if let Some((id, label)) = &plan.approval {
            self.binding.id.clone_from(id);
            self.label.clone_from(label);
            self.approval_label.clone_from(label);
        }
        self.enrollment = Some(plan);
        Ok(())
    }

    pub async fn check_enrollment(&self, db: &mut SqliteConnection, user: &User) -> Api<()> {
        if self.enrollment.as_ref() != Some(&self.enrollment(db, user).await?) {
            return Err(CONFLICT);
        }
        Ok(())
    }

    pub(super) async fn publish_binding(&self, db: &mut SqliteConnection, time: f64) -> Api<()> {
        let plan = self.enrollment.as_ref().ok_or(CONFLICT)?;
        let b = &self.binding;
        provision::clear_request(db, &self.workspace, &self.owner, b).await?;
        if plan.approval.is_some() {
            let update = sqlx::query("UPDATE approved_bindings SET target_id=? WHERE id=? AND target_id IS NULL AND enabled=1")
                .bind(&self.id).bind(&b.id).execute(db).await?;
            return if update.rows_affected() == 1 {
                Ok(())
            } else {
                Err(CONFLICT)
            };
        }
        sqlx::query("INSERT INTO approved_bindings(id,workspace_id,user_id,label,address,port,linux_user,socket_path,host_key,enabled,target_id,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,1,?,?)")
            .bind(&b.id).bind(&self.workspace).bind(&self.owner).bind(&self.label)
            .bind(b.addr.ip().to_string()).bind(b.addr.port()).bind(&b.login).bind(b.persisted_socket())
            .bind(&b.pin.key).bind(&self.id).bind(time).execute(&mut *db).await?;
        if let Some(socket) = self.enrollment_socket() {
            provision::insert_claim(db, socket, &b.id).await?;
        }
        Ok(())
    }
}
