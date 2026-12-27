//! Validate an external TOML inventory against pinned keys and report conflicts
//! from one read-only snapshot. No host, user, path, label or key is printed.
use super::{Inventory, Os, Pin, Policy, login_name, valid_path};
use crate::{
    config::{self, Config},
    platform,
    store::{self, Store},
    trust,
    web::MISSING,
};
use anyhow::{Context, Result, bail, ensure};
use serde::Serialize;
use sqlx::{Row, sqlite::SqliteRow};
use std::{collections::HashMap, path::Path};

impl Policy {
    fn from_files(manifest: &Path, hosts: &Path) -> Result<Self> {
        let pins = trust::inventory_pins(hosts)?;
        let file = platform::read(manifest)?;
        ensure!(file.len() <= 256 * 1024, "Socket inventory exceeds 256 KiB");
        let inventory: Inventory = toml::from_str(std::str::from_utf8(&file)?)
            .ok()
            .context("Invalid socket ownership inventory")?;
        // The deployment's pin file can also describe unrelated hosts. An
        // activated snapshot, by contrast, must contain exactly its aliases.
        Self::compile(store::id(), inventory, pins, false)
            .context("Invalid, conflicting or unpinned socket ownership mappings")
    }
}

#[derive(Serialize)]
struct Item {
    #[serde(rename = "type")]
    kind: &'static str,
    id: String,
    status: &'static str,
    reason: &'static str,
    #[serde(skip)]
    socket: Option<usize>,
}
impl Item {
    fn classify(&mut self, p: &Policy, row: &SqliteRow) -> Result<()> {
        self.reason = "invalid_legacy_endpoint";
        let Ok(addr) = config::address(row.try_get("address")?, row.try_get("port")?) else {
            return Ok(());
        };
        let path: &str = row.try_get("socket_path")?;
        let login: &str = row.try_get("linux_user")?;
        let windows = self.kind == "binding" && path == "windows-default";
        let os = if windows { Os::Windows } else { Os::Linux };
        if (!windows && !valid_path(path)) || login_name(login, os).as_deref() != Ok(login) {
            return Ok(());
        }
        let pin = if self.kind == "binding" {
            let Ok(pin) = Pin::parse(os, row.try_get("host_key")?) else {
                return Ok(());
            };
            Some(pin)
        } else {
            None
        };
        let Some((host, key)) = p.hosts.get(&addr) else {
            self.reason = "unknown_host";
            return Ok(());
        };
        if pin.is_some_and(|pin| pin.key != *key) {
            self.status = "conflict";
            self.reason = "host_key_changed";
            return Ok(());
        }
        let Some(&index) = p.paths.get(host).and_then(|paths| paths.get(path)) else {
            self.reason = "unknown_socket";
            return Ok(());
        };
        let expected = &p.owners[index];
        self.socket = Some(index);
        if expected.user_id != row.try_get::<&str, _>("user_id")?
            || expected.workspace_id != row.try_get::<&str, _>("workspace_id")?
            || expected.linux_user != login
        {
            self.status = "conflict";
            self.reason = "owner_mismatch";
        } else if self.kind == "binding" {
            self.status = "confirmed";
            self.reason = "matches_inventory";
        } else {
            self.reason = "pending_approval";
        }
        Ok(())
    }
}

pub(crate) async fn check_socket_owners(
    config: &Config,
    manifest: Option<&Path>,
    hosts: Option<&Path>,
) -> Result<()> {
    let external = match (manifest, hosts) {
        (Some(m), Some(h)) => Some(Policy::from_files(m, h)?),
        (None, None) => None,
        _ => bail!("Supply both --inventory and --known-hosts or omit both"),
    };
    let store = Store::open(config, true).await?;
    let mut tx = store.db.begin().await?;
    let policy = match external {
        Some(p) => Some(p),
        None => Policy::load(&mut tx, MISSING)
            .await
            .ok()
            .context("Failed to read active ownership policy")?,
    };
    let mut items = Vec::new();
    let mut counts = HashMap::<usize, usize>::new();
    for (kind, query) in [
        (
            "binding",
            "SELECT * FROM approved_bindings WHERE enabled=1 ORDER BY id",
        ),
        ("request", "SELECT * FROM environment_requests ORDER BY id"),
    ] {
        for row in sqlx::query(query).fetch_all(&mut *tx).await? {
            let mut item = Item {
                kind,
                id: row.try_get("id")?,
                status: "unverified",
                reason: "no_inventory",
                socket: None,
            };
            if let Some(p) = &policy {
                item.classify(p, &row)?;
            }
            if kind == "binding"
                && let Some(index) = item.socket
            {
                *counts.entry(index).or_default() += 1;
            }
            items.push(item);
        }
    }
    tx.commit().await?;
    for item in &mut items {
        if item.kind == "binding"
            && item
                .socket
                .is_some_and(|k| counts.get(&k).copied().unwrap_or(0) > 1)
        {
            item.status = "conflict";
            item.reason = "multiple_bindings";
        }
    }
    println!("{}", serde_json::json!({"items":items}));
    Ok(())
}
