//! H080 and H111 share one read-only native projection. A saved row is
//! never proof of liveness, even when the index still says "active".
use super::*;
use std::{sync::Arc, time::Duration};

fn passive(meta: &Value) -> Value {
    let mut row = meta.clone();
    row["status"] = json!({"type":"notLoaded"});
    row["canAcceptDirectInput"] = json!(false);
    Thread::new(&row).summary()
}

fn eligible(l: &Live, meta: &Value, exact: Option<&str>, archived: bool) -> bool {
    if let Some(value) = meta.get("archived") {
        if value.as_bool() != Some(archived) {
            return false;
        }
        if archived {
            // A few native versions echo the archive filter on the row.
            // Never admit these rows through the ordinary live root check.
            let mut archive = meta.clone();
            archive["archived"] = Value::Null;
            return l.thread_scope.eligible(&archive, exact);
        }
    }
    l.thread_scope.eligible(meta, exact)
}

fn insert_created(
    l: &Live,
    rows: &mut Vec<Value>,
    search: &str,
    exact: Option<&str>,
) -> Api<BTreeSet<String>> {
    let mut fresh = l
        .book()?
        .threads
        .iter()
        .filter(|(id, t)| {
            t.attached && t.created_here && l.thread_scope.allows(id) && sessions::root(&t.meta)
        })
        .map(|(_, t)| t.summary())
        .collect::<Vec<_>>();
    fresh.sort_by(|a, b| {
        b["updatedAt"]
            .as_f64()
            .partial_cmp(&a["updatedAt"].as_f64())
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a["id"].as_str().cmp(&b["id"].as_str()))
    });
    let needle = search.to_lowercase();
    let mut created = BTreeSet::new();
    for row in fresh.into_iter().take(100) {
        let id = sessions::thread_id(&row["id"])?;
        if exact.is_some_and(|q| q != id)
            || (!needle.is_empty()
                && needle != id.to_lowercase()
                && !row["title"]
                    .as_str()
                    .unwrap_or_default()
                    .to_lowercase()
                    .contains(&needle))
        {
            continue;
        }
        if !rows.iter().any(|v| v["id"] == id) {
            created.insert(id.to_owned());
            rows.insert(0, row);
        }
    }
    Ok(created)
}

async fn supplement(l: &Live, rows: &mut Vec<Value>, pins: Vec<String>) -> BTreeSet<String> {
    let mut missing = BTreeSet::from_iter(pins);
    for row in rows.iter() {
        if let Some(id) = row["id"].as_str() {
            missing.remove(id);
        }
    }
    let mut added = BTreeSet::new();
    if missing.is_empty() {
        return added;
    }
    let mut params = listing(100, None);
    params["includedThreadIds"] = json!(missing);
    params["sortKey"] = json!("recency_at");
    params["useStateDbOnly"] = json!(true);
    // A failed, slow or malformed optional read cannot hide the primary
    // page or move its cursor. Keep its error out of the primary read.
    let lookup = tokio::time::timeout(Duration::from_secs(3), l.rpc.call("thread/list", params));
    if let (Ok(Ok(value)), _) = reads::observe(lookup).await
        && let Ok((data, _)) = catalog_page(&value)
        && data.len() <= 100
    {
        for meta in data {
            if let Some(id) = meta["id"].as_str()
                && missing.contains(id)
                && eligible(l, meta, None, false)
            {
                missing.remove(id);
                added.insert(id.to_owned());
                rows.push(passive(meta));
            }
        }
    }
    reads::note(None);
    added
}

/// At most 1600 loaded IDs per request. IDs outside the returned page
/// cannot be disclosed, including those belonging to a different account.
async fn intersection(l: &Live, rows: &[Value], loaded: &mut BTreeSet<String>) -> Api<bool> {
    let candidates = rows
        .iter()
        .map(|v| sessions::thread_id(&v["id"]))
        .collect::<Api<HashSet<_>>>()?;
    let mut seen = HashSet::new();
    let mut cursor = None;
    for _ in 0..16 {
        if candidates.len() == loaded.len() {
            return Ok(true);
        }
        let result = l
            .rpc
            .call("thread/loaded/list", json!({"cursor":cursor,"limit":100}))
            .await?;
        let (data, next) = page(&result)?;
        if data.len() > 100 {
            return Err(NATIVE);
        }
        for value in data {
            let id = sessions::thread_id(value)?;
            if candidates.contains(id) {
                loaded.insert(id.to_owned());
            }
        }
        let Some(next) = next else {
            return Ok(true);
        };
        cursor = Some(advance(&mut seen, next)?);
    }
    Ok(candidates.len() == loaded.len())
}

fn overlay(row: &mut Value, meta: &Value, live: Option<&Thread>) {
    let verified = Thread::new(meta).summary();
    row["status"] = meta["status"]["type"].clone();
    row["flags"] = json!(
        meta["status"]["activeFlags"]
            .as_array()
            .cloned()
            .unwrap_or_default()
    );
    for key in ["model", "modelProvider", "needsAttention"] {
        row[key] = verified[key].clone();
    }
    if meta["name"].as_str().is_some_and(|v| !v.is_empty()) {
        row["title"] = verified["title"].clone();
    }
    if let Some(t) = live {
        if let Some(name) = t.confirmed_name(&meta["name"]) {
            row["title"] = json!(name);
        }
        let summary = t.summary();
        // During command refresh the workbench briefly uses the catalog as
        // its only summary. Do not signal completion of a still-active turn.
        // The passive index itself is never evidence of a live turn.
        if row["status"] == "active"
            && summary["status"] == "active"
            && !t.releasing
            && t.active.is_some()
            && row["id"].as_str().is_some_and(|id| t.attached_as(id))
        {
            row["activeTurnId"] = summary["activeTurnId"].clone();
            row["activeTurnStartedAt"] = summary["activeTurnStartedAt"].clone();
        }
        if t.releasing {
            row["canSend"] = json!(false);
            row["blockingAttention"] = json!(
                verified["blockingAttention"] == true || summary["blockingAttention"] == true
            );
        }
        for key in [
            "pendingCount",
            "pendingKeys",
            "pendingUncertain",
            "attached",
            "planReleasePending",
            "attachNote",
            "model",
            "modelProvider",
            "reasoningEffort",
            "collaborationMode",
            "modeRevision",
            "actualModel",
            "permissionProfile",
            "serviceTier",
            "proposalRevision",
            "proposalPending",
            "planRevision",
            "planReportId",
            "goalRevision",
            "tokenUsage",
            "contextRemainingPercent",
            "initialCreatedAt",
            "lastMessageAt",
            "lastInputAt",
            "lastMessage",
            "lastAgentVersion",
        ] {
            row[key] = summary[key].clone();
        }
        if t.releasing && verified["pendingUncertain"] == true {
            row["pendingUncertain"] = json!(true);
        }
        row["needsAttention"] =
            json!(verified["needsAttention"] == true || summary["needsAttention"] == true);
    }
}

async fn verify(
    l: &Live,
    rows: &mut [Value],
    loaded: &mut BTreeSet<String>,
    added: &BTreeSet<String>,
    removals: u64,
) -> Api<bool> {
    let mut complete = intersection(l, rows, loaded).await?;
    for row in rows {
        let id = sessions::thread_id(&row["id"])?.to_owned();
        if !loaded.contains(&id) {
            continue;
        }
        if added.contains(&id) && l.thread_scope.allows(&id) {
            let book = l.book()?;
            if !book.removed_after(&id, removals)
                && let Some(t) = book.attached_root(&id)
            {
                *row = t.summary();
                continue;
            }
        }
        let meta = match read(l, &id).await {
            Ok(meta) => meta,
            Err(NATIVE) if l.usable() => {
                reads::note(None);
                loaded.remove(&id);
                complete = false;
                continue;
            }
            Err(error) => return Err(error),
        };
        let book = l.book()?;
        if book.removed_after(&id, removals) || meta["status"]["type"] == "notLoaded" {
            loaded.remove(&id);
            continue;
        }
        overlay(row, &meta, book.threads.get(&id).filter(|t| t.discovered()));
        if row["planReleasePending"] == true
            && (row["status"] != "idle" || row["needsAttention"] == true)
        {
            l.request_scan();
        }
    }
    Ok(complete)
}

struct QueryPage {
    params: Value,
    exact: Option<String>,
    limit: usize,
    pins: Vec<String>,
}

async fn project(l: &Live, page: QueryPage) -> Api<(Value, Option<String>)> {
    let QueryPage {
        params,
        exact,
        limit,
        pins,
    } = page;
    let archived = params["archived"] == true;
    let first = params["cursor"].is_null();
    let removals = l.book()?.removals;
    let result = l.rpc.call("thread/list", params.clone()).await?;
    let (data, next) = catalog_page(&result)?;
    if data.len() > limit || next.as_ref().is_some_and(|s| params["cursor"] == *s) {
        return Err(NATIVE);
    }
    let mut rows = data
        .iter()
        .filter(|v| eligible(l, v, exact.as_deref(), archived))
        .map(passive)
        .collect::<Vec<_>>();
    let mut loaded = BTreeSet::new();
    let mut complete = true;
    if !archived {
        if first {
            let search = exact
                .as_deref()
                .or(params["searchTerm"].as_str())
                .unwrap_or_default();
            loaded = insert_created(l, &mut rows, search, exact.as_deref())?;
        }
        let added = supplement(l, &mut rows, pins).await;
        complete = verify(l, &mut rows, &mut loaded, &added, removals).await?;
        let book = l.book()?;
        if rows.iter().any(|v| {
            v["id"]
                .as_str()
                .is_none_or(|id| book.removed_after(id, removals))
        }) {
            return Err(STALE);
        }
    }
    Ok((
        json!({"targetId":l.target.id,"epoch":l.epoch,"threads":rows,
        "loadedIds":loaded,"loadedComplete":complete}),
        next,
    ))
}

pub(super) async fn history_page(
    app: &App,
    user: &User,
    l: &Arc<Live>,
    form: List,
) -> ReadResponse {
    reads::run(app, user, l, Kind::Native, async {
        let limit = form.limit.unwrap_or(30);
        let search = form.search.unwrap_or_default();
        let archived = form.archived.unwrap_or(false);
        if !(1..=100).contains(&limit)
            || search.chars().count() > 160
            || form
                .cursor
                .as_ref()
                .is_some_and(|s| s.chars().count() > 4200)
        {
            return Err(BAD);
        }
        let search = search.trim().to_owned();
        let config = l.revision();
        let scope = json!(["list", limit, search, archived]);
        let cursor = crate::tokens::read(app, user, l, &scope, form.cursor.as_deref())?;
        let mut params = listing(limit, cursor.clone());
        let Ok(exact) = l.thread_scope.search(&search, &mut params) else {
            return Ok(Json(
                json!({"targetId":l.target.id,"epoch":l.epoch,"threads":[],
                "nextCursor":null,"loadedIds":[],"loadedComplete":true}),
            ));
        };
        params["archived"] = json!(archived);
        params["sortKey"] = json!("recency_at");
        params["useStateDbOnly"] = json!(true);
        l.identity().await?;
        let pins = if cursor.is_none() && search.is_empty() && !archived && l.scope.is_some() {
            tokio::time::timeout(
                Duration::from_secs(3),
                crate::preferences::catalog_pins(app, user, l),
            )
            .await
            .unwrap_or_else(|_| Ok(Vec::new()))?
        } else {
            Vec::new()
        };
        l.recheck(app, user).await?;
        let revision = l.book()?.revision;
        let entry = l.clone();
        let key = reads::PageKey::Catalog {
            search,
            limit,
            cursor,
            archived,
            pins: pins.clone(),
        };
        let (mut view, next, _) = l
            .pages
            .read(config, revision, key, async move {
                project(
                    &entry,
                    QueryPage {
                        params,
                        exact,
                        limit,
                        pins,
                    },
                )
                .await
                .map(|(view, next)| (view, next, None))
            })
            .await?;
        let token = crate::tokens::issue(app, user, l, &scope, next)?;
        view["nextCursor"] = json!(token);
        if !archived {
            crate::ssh::terminal::persistence::project(app, l, &mut view, false).await;
        }
        Ok(Json(view))
    })
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn active_turn_survives_control_refresh_only_on_verified_live_root() {
        let meta = json!({"id":"t","source":"cli","status":{"type":"active"}});
        let mut t = Thread::new(&meta);
        t.active = Some("live-turn".into());
        t.started = Some(123);
        let view = |meta: &Value, t: &Thread| {
            let mut row = passive(meta);
            overlay(&mut row, meta, Some(t));
            row
        };
        assert!(view(&meta, &t)["activeTurnId"].is_null());
        t.attached = true;
        let row = view(&meta, &t);
        assert_eq!(row["activeTurnId"], "live-turn");
        assert_eq!(row["activeTurnStartedAt"], 123);
        assert_eq!(row["canSend"], false);
        let mut other = meta.clone();
        other["id"] = json!("another");
        assert!(view(&other, &t)["activeTurnId"].is_null());
        other["id"] = meta["id"].clone();
        other["status"]["type"] = json!("idle");
        assert!(view(&other, &t)["activeTurnId"].is_null());
        t.releasing = true;
        assert!(view(&meta, &t)["activeTurnId"].is_null());
    }

    #[test]
    fn stale_index_flags_and_fresh_metadata_do_not_enable_direct_input() {
        let mut stale = json!({"id":"t","name":"old","source":"cli",
            "status":{"type":"active","activeFlags":["waitingOnApproval"]},"canAcceptDirectInput":true});
        let mut row = passive(&stale);
        assert_eq!(row["needsAttention"], false);
        assert_eq!(row["flags"], json!([]));
        assert_eq!(row["status"], "notLoaded");
        stale["name"] = json!("current");
        overlay(&mut row, &stale, None);
        assert_eq!(row["title"], "current");
        assert_eq!(row["needsAttention"], true);
        assert_eq!(row["status"], "active");
        assert_eq!(row["attached"], false);
        assert_eq!(row["canSend"], false);
    }
}
