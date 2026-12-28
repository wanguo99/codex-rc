//! Read the current provider's native catalog. Keep private provider extensions
//! out of the HTTP response, including nested tiers and reasoning options.
use super::*;

#[derive(Deserialize, serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct Model {
    model: String,
    id: Option<String>,
    display_name: Option<String>,
    description: Option<String>,
    is_default: Option<bool>,
    default_reasoning_effort: Option<String>,
    supported_reasoning_efforts: Option<Vec<Effort>>,
    service_tiers: Option<Vec<Tier>>,
    default_service_tier: Option<String>,
    input_modalities: Option<Vec<String>>,
}
#[derive(Deserialize, serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct Effort {
    reasoning_effort: String,
    description: Option<String>,
}
#[derive(Deserialize, serde::Serialize)]
struct Tier {
    id: String,
    name: Option<String>,
    description: Option<String>,
}

pub(crate) async fn list(l: &Live, provider: Option<&str>) -> Api<Vec<Value>> {
    let provider = provider.filter(|s| !s.is_empty()).map(str::to_owned);
    let mut cache = l.advertisements.lock().await;
    if !l.usable() {
        return Err(STALE);
    }
    if let Some((at, items)) = cache.models.get(&provider)
        && at.elapsed() < std::time::Duration::from_secs(120)
    {
        return Ok(items.clone());
    }
    let items = fetch(l, provider.as_deref()).await?;
    if !l.usable() {
        return Err(STALE);
    }
    cache.admit();
    cache
        .models
        .insert(provider, (tokio::time::Instant::now(), items.clone()));
    Ok(items)
}

async fn fetch(l: &Live, provider: Option<&str>) -> Api<Vec<Value>> {
    let mut params = json!({"includeHidden":false,"limit":100});
    if let Some(provider) = provider.filter(|s| !s.is_empty()) {
        params["modelProvider"] = json!(provider);
    }
    let mut cursors = HashSet::new();
    let mut items = Vec::new();
    let mut count = 0;
    loop {
        let response = l.rpc.call("model/list", params.clone()).await?;
        let (rows, next) = page(&response)?;
        count += rows.len();
        if rows.len() > 100 || count > 500 {
            return Err(NATIVE);
        }
        for row in rows {
            if !matches!(
                row.get("hidden"),
                None | Some(Value::Null | Value::Bool(false))
            ) || !row["model"].is_string()
            {
                continue;
            }
            let model: Model = serde_json::from_value(row.clone()).map_err(|_| NATIVE)?;
            items.push(json!(model));
        }
        let Some(next) = next else {
            return Ok(items);
        };
        if items.len() >= 500 || cursors.len() >= 100 || !cursors.insert(next.clone()) {
            return Err(crate::web::Fault(
                axum::http::StatusCode::CONFLICT,
                "HTTP_409",
                "模型目录分页异常。",
            ));
        }
        params["cursor"] = json!(next);
    }
}

#[derive(Deserialize)]
pub(super) struct Creation {
    epoch: String,
}

pub(super) async fn creation(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(q): Query<Creation>,
) -> ReadResponse {
    if !(1..=128).contains(&q.epoch.chars().count()) {
        return Err(BAD.into());
    }
    let l = live(&app, &user, &target, Some(&q.epoch)).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        l.identity().await?;
        let items = list(&l, None).await?;
        Ok(Json(
            json!({"available":true,"provider":null,"items":items}),
        ))
    })
    .await
}

#[derive(Deserialize)]
pub(super) struct Selection {
    archived: Option<String>,
}

pub(super) async fn thread(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(q): Query<Selection>,
) -> ReadResponse {
    scoped(
        &app,
        &user,
        &target,
        &id,
        detail::flag(q.archived.as_ref())?,
        true,
    )
    .await
}

pub(super) async fn settings(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(q): Query<Selection>,
) -> ReadResponse {
    scoped(
        &app,
        &user,
        &target,
        &id,
        detail::flag(q.archived.as_ref())?,
        false,
    )
    .await
}

async fn scoped(
    app: &App,
    user: &User,
    target: &str,
    id: &str,
    archived: bool,
    models: bool,
) -> ReadResponse {
    let l = live(app, user, target, None).await?;
    reads::run(app, user, &l, Kind::Native, async {
        let (access, saved) =
            history::authorized_row(&l, id, history::Purpose::Transcript, archived).await?;
        let current = || -> Api<Value> {
            access.check()?;
            if let Some(row) = &saved {
                return Ok(Thread::new(row).summary());
            }
            Ok(l.book()?
                .attached_root(id)
                .filter(|t| Some(t.instance) == access.attached)
                .ok_or(STALE)?
                .summary())
        };
        let summary = current()?;
        if models {
            let provider = &summary["modelProvider"];
            let items = list(&l, provider.as_str()).await?;
            if current()?["modelProvider"] != *provider {
                return Err(STALE);
            }
            Ok(Json(
                json!({"available":true,"provider":provider,"items":items}),
            ))
        } else {
            let mut response = json!({"targetId":target,"threadId":id,"epoch":l.epoch});
            for key in [
                "model",
                "modelProvider",
                "reasoningEffort",
                "serviceTier",
                "actualModel",
                "permissionProfile",
            ] {
                response[key] = summary[key].clone();
            }
            Ok(Json(response))
        }
    })
    .await
}
