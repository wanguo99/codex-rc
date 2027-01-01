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

fn visible_model(row: &Value) -> Api<Option<Value>> {
    let blank = |s: &str| s.chars().all(whitespace);
    if !matches!(
        row.get("hidden"),
        None | Some(Value::Null | Value::Bool(false))
    ) || row["model"].as_str().is_none_or(blank)
    {
        return Ok(None);
    }
    let mut model: Model = serde_json::from_value(row.clone()).map_err(|_| NATIVE)?;
    if model.display_name.as_deref().is_none_or(blank) {
        model.display_name = Some(model.model.clone());
    }
    Ok(Some(json!(model)))
}

const PAGE_SIZE: usize = 100;

fn collect_page(
    response: &Value,
    items: &mut Vec<Value>,
    cursors: &mut HashSet<String>,
) -> Api<Option<String>> {
    let (rows, next) = page(response)?;
    if rows.len() > PAGE_SIZE {
        return Err(NATIVE);
    }
    for row in rows {
        if let Some(model) = visible_model(row)? {
            items.push(model);
        }
    }
    // Only visible models consume the continuation budget. Even a stream of
    // empty pages is bounded by the independent cursor limit.
    if let Some(cursor) = &next
        && (items.len() >= 500 || cursors.len() >= 100 || !cursors.insert(cursor.clone()))
    {
        return Err(crate::web::Fault(
            axum::http::StatusCode::CONFLICT,
            "HTTP_409",
            "模型目录分页异常。",
        ));
    }
    Ok(next)
}

async fn fetch(l: &Live, provider: Option<&str>) -> Api<Vec<Value>> {
    let mut params = json!({"includeHidden":false,"limit":PAGE_SIZE});
    if let Some(provider) = provider.filter(|s| !s.is_empty()) {
        params["modelProvider"] = json!(provider);
    }
    let mut cursors = HashSet::new();
    let mut items = Vec::new();
    loop {
        let response = l.rpc.call("model/list", params.clone()).await?;
        let Some(next) = collect_page(&response, &mut items, &mut cursors)? else {
            return Ok(items);
        };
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn continuation_counts_visible_models_and_allows_a_full_final_page() {
        let mut items = vec![json!({"model":"visible"}); 498];
        let mut cursors = HashSet::new();
        let mixed = json!({"data":[{}, {"model":" "}, {"model":"secret","hidden":true},
            {"model":false}, {"model":"penultimate"}], "nextCursor":"tail"});
        assert_eq!(
            collect_page(&mixed, &mut items, &mut cursors)
                .unwrap()
                .as_deref(),
            Some("tail")
        );
        assert_eq!(items.len(), 499);
        let mut last = json!({"data":[{"model":"last"}]});
        assert_eq!(collect_page(&last, &mut items, &mut cursors), Ok(None));
        assert_eq!(items.len(), 500);
        items.pop();
        last["nextCursor"] = json!("overflow");
        assert_eq!(
            collect_page(&last, &mut items, &mut cursors).unwrap_err().1,
            "HTTP_409"
        );
    }

    #[test]
    fn discarded_rows_do_not_bypass_page_size_or_cursor_limits() {
        let mut items = Vec::new();
        let mut cursors = HashSet::new();
        let oversized = json!({"data":vec![Value::Null; 101]});
        assert_eq!(
            collect_page(&oversized, &mut items, &mut cursors),
            Err(NATIVE)
        );
        let mut next = |id: usize| {
            let page =
                json!({"data":[{"model":"hidden","hidden":true}], "nextCursor":id.to_string()});
            collect_page(&page, &mut items, &mut cursors)
        };
        for id in 0..100 {
            assert_eq!(next(id), Ok(Some(id.to_string())));
            if id == 1 {
                assert_eq!(next(0).unwrap_err().1, "HTTP_409");
            }
        }
        assert_eq!(next(100).unwrap_err().1, "HTTP_409");
        assert!(items.is_empty());
    }

    #[test]
    fn visibility_requires_an_explicit_nonblank_identifier() {
        for row in [
            json!({"id":"not-a-model"}),
            json!({"model": null}),
            json!({"model": 42}),
            json!({"model": ""}),
            json!({"model": " \t　"}),
            json!({"model": "\u{1c}\u{1d}\u{1e}\u{1f}"}),
            json!({"model":"hidden","hidden":true}),
        ] {
            assert_eq!(visible_model(&row).unwrap(), None);
        }
    }

    #[test]
    fn fallback_does_not_rewrite_identifiers_or_disclose_provider_fields() {
        for name in [Value::Null, json!(""), json!(" \u{1f}"), json!("Label")] {
            let row = json!({"model":"m-1", "displayName":name, "private":true});
            let public = visible_model(&row).unwrap().unwrap();
            assert_eq!(public["model"], "m-1");
            assert_eq!(
                public["displayName"],
                if name == "Label" { "Label" } else { "m-1" }
            );
            assert!(public.get("private").is_none());
        }
    }
}
