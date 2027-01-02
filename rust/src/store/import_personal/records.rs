//! Cross-check the two central images. Personal rows can refer to existing
//! identities only. They never create a user, grant or account association.
use super::{INVALID, layout};
use crate::{
    crypto, preferences,
    store::{SCHEMA, Store},
};
use anyhow::{Context, Result, ensure};
use futures_util::TryStreamExt;
use ring::hmac;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::collections::{HashMap, HashSet};

mod history;

type Owner = (String, String);
type Mutes = HashMap<Owner, HashSet<(String, String)>>;

#[derive(PartialEq)]
struct Target {
    owner: Owner,
    binding: Option<String>,
}

#[derive(Default, PartialEq)]
struct Catalog {
    owners: HashMap<Owner, String>,
    targets: HashMap<String, Target>,
    // Account scopes are keyed digests, never recomputed from a guessed identity.
    scopes: HashMap<String, String>,
}

impl Catalog {
    async fn read(db: &mut SqliteConnection, key: &hmac::Key) -> Result<Self> {
        let mut catalog = Self::default();
        let mut owners = sqlx::query_as::<_, (String, String, String)>(
            "SELECT w.id,u.id,u.username FROM workspaces w
             JOIN users u ON u.id=w.owner_id
             JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id AND m.role='owner'",
        )
        .fetch(&mut *db);
        while let Some((workspace, user, name)) = owners.try_next().await? {
            ensure!(
                !workspace.is_empty() && !user.is_empty() && !name.is_empty(),
                INVALID
            );
            ensure!(
                catalog.owners.insert((workspace, user), name).is_none(),
                INVALID
            );
        }
        drop(owners);
        let mut rows = sqlx::query(
            "SELECT t.id,t.workspace_id,g.user_id,t.config_revision,b.id,b.address,
                    b.port,b.linux_user,b.socket_path,b.host_key
             FROM targets t JOIN target_grants g
               ON g.workspace_id=t.workspace_id AND g.target_id=t.id AND g.role='owner'
             LEFT JOIN approved_bindings b ON b.target_id=t.id AND b.workspace_id=t.workspace_id
               AND b.user_id=g.user_id AND b.enabled=1
             WHERE t.kind='ssh' AND t.status!='disabled'",
        )
        .fetch(db);
        while let Some(row) = rows.try_next().await? {
            let id: String = row.try_get(0)?;
            let owner: Owner = (row.try_get(1)?, row.try_get(2)?);
            let revision: i64 = row.try_get(3)?;
            ensure!(
                !id.is_empty() && revision > 0 && catalog.owners.contains_key(&owner),
                INVALID
            );
            let binding = if let Some(binding) = row.try_get::<Option<String>, _>(4)? {
                let wire = crypto::plan_wire(&json!([
                    "thread-binding-v1",
                    id,
                    owner.0,
                    owner.1,
                    revision,
                    [
                        binding,
                        row.try_get::<String, _>(5)?,
                        row.try_get::<i64, _>(6)?,
                        row.try_get::<String, _>(7)?,
                        row.try_get::<String, _>(8)?,
                        row.try_get::<String, _>(9)?
                    ]
                ]));
                Some(crypto::hex(hmac::sign(key, wire.as_bytes()).as_ref()))
            } else {
                None
            };
            ensure!(
                catalog
                    .targets
                    .insert(id, Target { owner, binding })
                    .is_none(),
                INVALID
            );
        }
        Ok(catalog)
    }

    fn account(&mut self, id: &str, scope: &str) -> Result<&Target> {
        let target = self.targets.get(id).context(INVALID)?;
        ensure!(
            scope.len() == 64
                && scope
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
            INVALID
        );
        ensure!(
            self.scopes
                .entry(scope.to_string())
                .or_insert_with(|| id.to_string())
                == id,
            INVALID
        );
        Ok(target)
    }

    fn thread(&mut self, id: &str, scope: &str, thread: &str) -> Result<&Target> {
        ensure!(
            !thread.is_empty()
                && thread.trim() == thread
                && !thread.contains('\0')
                && thread.chars().count() <= 128,
            INVALID
        );
        self.account(id, scope)
    }
}

// Sort slots, pins and seen versions live in central_preferences. Verify them
// byte-for-byte even if the user has never opened a separate personal file.
async fn preferences_match(
    old: &mut SqliteConnection,
    central: &mut SqliteConnection,
    catalog: &mut Catalog,
) -> Result<()> {
    type Preference = (String, String, String, String, i64, String);
    const SELECT: &str = "SELECT target_id,workspace_id,user_id,account_scope,revision,data
        FROM central_preferences ORDER BY target_id,workspace_id,user_id,account_scope";
    // Value and map deserializers would otherwise silently accept the last
    // occurrence of a duplicated sort rank, seen version, or top-level key.
    let duplicates = sqlx::query(
        "SELECT 1 FROM central_preferences p WHERE EXISTS (
            SELECT 1 FROM json_tree(p.data) WHERE key IS NOT NULL
            GROUP BY parent, key HAVING count(*)>1
         ) LIMIT 1",
    )
    .fetch_optional(&mut *central)
    .await?;
    ensure!(duplicates.is_none(), INVALID);
    let mut source = sqlx::query_as::<_, Preference>(SELECT).fetch(old);
    let mut dest = sqlx::query_as::<_, Preference>(SELECT).fetch(central);
    while let Some(row) = source.try_next().await? {
        ensure!(dest.try_next().await?.as_ref() == Some(&row), INVALID);
        let (id, workspace, user, scope, revision, data) = row;
        ensure!(
            catalog.account(&id, &scope)?.owner == (workspace, user) && revision >= 0,
            INVALID
        );
        let doc: Value = serde_json::from_str(&data)?;
        ensure!(
            doc.as_object().is_some_and(|m| m
                .keys()
                .all(|k| matches!(k.as_str(), "pins" | "manualOrder" | "manualRanks" | "seen"))),
            INVALID
        );
        // No legal thread has an empty identifier. This calls the same strict
        // decoder as deferred cleanup without applying or persisting a change.
        ensure!(
            matches!(preferences::without_thread(&data, ""), Ok(None)),
            INVALID
        );
    }
    ensure!(dest.try_next().await?.is_none(), INVALID);
    Ok(())
}

async fn appearances(db: &mut SqliteConnection, catalog: &Catalog) -> Result<Mutes> {
    let orphan = sqlx::query(
        "SELECT workspace,user FROM session_menus
         UNION SELECT workspace,user FROM plan_preferences
         UNION SELECT workspace,user FROM chat_controls
         EXCEPT SELECT workspace,user FROM appearance LIMIT 1",
    )
    .fetch_optional(&mut *db)
    .await?;
    ensure!(orphan.is_none(), INVALID);
    let mut mutes = Mutes::new();
    let mut rows = sqlx::query(
        "SELECT a.workspace,a.user,a.data,m.shortcuts,m.action_order,p.stage_order,c.swipe_left,c.buttons
         FROM appearance a LEFT JOIN session_menus m USING(workspace,user)
         LEFT JOIN plan_preferences p USING(workspace,user)
         LEFT JOIN chat_controls c USING(workspace,user)"
    ).fetch(db);
    while let Some(row) = rows.try_next().await? {
        let owner: Owner = (row.try_get(0)?, row.try_get(1)?);
        ensure!(catalog.owners.contains_key(&owner), INVALID);
        let muted = layout::appearance(
            row.try_get(2)?,
            layout::SideRows {
                shortcuts: row.try_get(3)?,
                order: row.try_get(4)?,
                stage: row.try_get(5)?,
                swipe: row.try_get(6)?,
                buttons: row.try_get(7)?,
            },
        )?;
        for (target, _) in &muted {
            ensure!(
                catalog
                    .targets
                    .get(target)
                    .is_some_and(|t| t.owner == owner),
                INVALID
            );
        }
        mutes.insert(owner, muted.into_iter().collect());
    }
    Ok(mutes)
}

async fn reading(db: &mut SqliteConnection, catalog: &mut Catalog) -> Result<()> {
    let mut rows =
        sqlx::query("SELECT target,scope,thread,archived,revision,mark FROM reading").fetch(db);
    while let Some(row) = rows.try_next().await? {
        catalog.thread(row.try_get(0)?, row.try_get(1)?, row.try_get(2)?)?;
        ensure!(
            matches!(row.try_get::<i64, _>(3)?, 0 | 1) && row.try_get::<i64, _>(4)? >= 0,
            INVALID
        );
        if let Some(mark) = row.try_get::<Option<&str>, _>(5)? {
            layout::mark(mark)?;
        }
    }
    Ok(())
}

async fn cleanup(db: &mut SqliteConnection, catalog: &mut Catalog, mutes: Mutes) -> Result<()> {
    let mut rows = sqlx::query("SELECT target,scope,thread,workspace,user FROM thread_mute_owners")
        .fetch(&mut *db);
    while let Some(row) = rows.try_next().await? {
        let (target, thread): (String, String) = (row.try_get(0)?, row.try_get(2)?);
        let owner = (row.try_get(3)?, row.try_get(4)?);
        ensure!(
            catalog.thread(&target, row.try_get(1)?, &thread)?.owner == owner,
            INVALID
        );
        ensure!(
            mutes
                .get(&owner)
                .is_some_and(|s| s.contains(&(target, thread))),
            INVALID
        );
    }
    drop(rows);
    let mut rows = sqlx::query(
        "SELECT target,scope,thread,workspace,user,epoch,pending FROM thread_deletions",
    )
    .fetch(db);
    while let Some(row) = rows.try_next().await? {
        let target = catalog.thread(row.try_get(0)?, row.try_get(1)?, row.try_get(2)?)?;
        ensure!(target.owner == (row.try_get(3)?, row.try_get(4)?), INVALID);
        let epoch: &str = row.try_get(5)?;
        ensure!(
            (1..=128).contains(&epoch.chars().count())
                && !epoch.contains('\0')
                && matches!(row.try_get::<i64, _>(6)?, 0 | 1),
            INVALID
        );
    }
    Ok(())
}

pub(super) async fn validate(
    old: &mut SqliteConnection,
    central: &mut SqliteConnection,
    db: &mut SqliteConnection,
    session: &[u8],
) -> Result<()> {
    Store::check_schema(old, 21).await?;
    let version: i64 = sqlx::query_scalar("PRAGMA user_version")
        .fetch_one(&mut *central)
        .await?;
    let app: i64 = sqlx::query_scalar("PRAGMA application_id")
        .fetch_one(&mut *central)
        .await?;
    ensure!(version == SCHEMA && app == 0x43524332, INVALID);
    let key = hmac::Key::new(hmac::HMAC_SHA256, session);
    let mut catalog = Catalog::read(central, &key).await?;
    ensure!(catalog == Catalog::read(old, &key).await?, INVALID);
    preferences_match(old, central, &mut catalog).await?;
    let mutes = appearances(db, &catalog).await?;
    reading(db, &mut catalog).await?;
    cleanup(db, &mut catalog, mutes).await?;
    history::check(db, &mut catalog, &key).await
}
