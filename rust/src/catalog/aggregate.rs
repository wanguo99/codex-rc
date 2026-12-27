//! H111 returns only the first authorized page of each online target.
use super::{List, history_page};
use crate::{
    auth::User,
    connections::live,
    targets,
    web::{Api, App, BAD, STALE},
};
use axum::{
    Json,
    extract::{Query, State},
};
use futures_util::future::join_all;
use serde::Deserialize;
use serde_json::json;
use std::sync::Arc;

#[derive(Deserialize)]
pub(super) struct Filter {
    #[serde(default)]
    search: String,
    #[serde(default)]
    archived: bool,
}

pub(super) async fn all(State(app): State<App>, user: User, Query(filter): Query<Filter>) -> Api {
    if filter.archived {
        return Err(crate::stubs::UNAVAILABLE);
    }
    if filter.search.chars().count() > 160 {
        return Err(BAD);
    }

    // Use the same ordering and limit as the target picker. A visible
    // summary alone never authorizes a native request.
    let mut requests = Vec::new();
    for item in targets::visible(&app, &user, None).await? {
        if !app.hub.online(&user, &item)? {
            continue;
        }
        let (app, user) = (&app, &user);
        let form = List {
            search: Some(filter.search.clone()),
            archived: None,
            cursor: None,
            limit: None,
        };
        requests.push(async move {
            let entry = live(app, user, &item.id, None).await.ok()?;
            let page = history_page(app, user, &entry, form).await.ok();
            Some((entry, page))
        });
    }
    let groups = join_all(requests).await;

    // An earlier page may have become private while a later target was
    // responding. Revalidate the originating device and all grants in one
    // database snapshot, then match exact active entries without more awaits.
    let grants = targets::list(&app, &user).await?;
    if app.stop.is_cancelled() {
        return Err(STALE);
    }
    let mut items = Vec::new();
    for (entry, page) in groups.into_iter().flatten() {
        let Some(target) = grants.iter().find(|t| t.id == entry.target.id) else {
            continue;
        };
        if target.binding.check(&app.cfg, &user.id).is_err()
            || !app
                .hub
                .current(target)?
                .is_some_and(|l| Arc::ptr_eq(&l, &entry))
        {
            continue;
        }
        items.push(json!({
            "targetId": target.id,
            "label": target.label,
            "available": page.is_some(),
            "page": page.map(|Json(value)| value),
        }));
    }
    Ok(Json(json!({"items":items})))
}
