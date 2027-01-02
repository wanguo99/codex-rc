//! Read-only recovery hints for the latest usage-limit failure.
use super::{App, Json, Kind, Path, ReadResponse, State, User, live, now, reads};
use crate::{catalog::usage::Cache as QuotaCache, connections::Live, rpc::guard_active, web::Api};
use serde_json::{Value, json};
use std::time::Duration;
use tokio::time::Instant;

const REFRESH: Duration = Duration::from_secs(15);

fn group(result: &Value) -> Option<&Value> {
    match &result["rateLimitsByLimitId"] {
        Value::Object(groups) if !groups.is_empty() => {
            if let Some(codex) = groups.get("codex").filter(|v| v.is_object()) {
                return Some(codex);
            }
            let mut valid = groups.values().filter(|v| v.is_object());
            let only = valid.next()?;
            valid.next().is_none().then_some(only)
        }
        Value::Null | Value::Object(_) => result.get("rateLimits").filter(|v| v.is_object()),
        _ => None,
    }
}

fn reached(value: &Value) -> bool {
    match value {
        Value::Null => false,
        Value::Bool(v) => *v,
        Value::Number(v) => v.as_f64() != Some(0.0),
        Value::String(v) => !v.is_empty(),
        Value::Array(v) => !v.is_empty(),
        Value::Object(v) => !v.is_empty(),
    }
}

fn classify(result: &Value) -> &'static str {
    let Some(limits) = group(result) else {
        return "unavailable";
    };
    let mut windows = ["primary", "secondary"]
        .into_iter()
        .filter_map(|name| limits[name]["usedPercent"].as_f64())
        .peekable();
    if windows.peek().is_none() {
        return "unavailable";
    }
    if reached(&limits["rateLimitReachedType"]) || windows.clone().any(|p| p >= 100.0) {
        return "waiting";
    }
    if windows.all(|p| (0.0..100.0).contains(&p)) {
        "ready"
    } else {
        "unavailable"
    }
}

fn limit(id: &str, g: &Value) -> Value {
    let windows: Vec<_> = ["primary", "secondary"]
        .into_iter()
        .filter(|key| g[*key]["usedPercent"].is_number())
        .map(|key| {
            let w = &g[key];
            json!({"kind":key,"usedPercent":w["usedPercent"],
                "durationMinutes":w.get("windowDurationMins").filter(|v|v.is_number()),
                "resetsAt":w.get("resetsAt").filter(|v|v.is_number())})
        })
        .collect();
    json!({"id":id,"label":g["limitName"].as_str().filter(|s| !s.is_empty()).unwrap_or(id),
        "windows":windows,"plan":g["planType"].as_str(),"reached":g["rateLimitReachedType"]})
}

fn project(raw: &Value) -> Value {
    let mut items = vec![];
    if let Some(groups) = raw["rateLimitsByLimitId"]
        .as_object()
        .filter(|m| !m.is_empty())
    {
        for (id, g) in groups {
            if g.is_object() {
                items.push(limit(id, g));
            }
        }
    } else if let Some(g) = raw
        .get("rateLimits")
        .filter(|g| g.as_object().is_some_and(|m| !m.is_empty()))
    {
        let id = g["limitId"]
            .as_str()
            .filter(|s| !s.is_empty())
            .unwrap_or("default");
        items.push(limit(id, g));
    }
    json!({"available":!items.is_empty(),"items":items,"updatedAt":now() as i64})
}

// Both the read-only panel and a quota failure observe the same native snapshot.
// A manual recovery allows a shorter cache lifetime without bypassing coalescing.
async fn snapshot(
    cache: &QuotaCache,
    ttl: Duration,
    fetch: impl Future<Output = Api<Value>>,
) -> Api<(&'static str, Value)> {
    let mut observation = cache.lock().await;
    if let Some((at, state, view)) = observation.limits.as_ref()
        && at.elapsed() < ttl
    {
        return Ok((*state, view.clone()));
    }
    let raw = fetch.await?;
    let state = classify(&raw);
    let view = project(&raw);
    observation.admit();
    observation.limits = Some((Instant::now(), state, view.clone()));
    Ok((state, view))
}

async fn cached(cache: &QuotaCache, fetch: impl Future<Output = Api<Value>>) -> &'static str {
    snapshot(cache, REFRESH, async {
        match fetch.await {
            Err(crate::rpc::NATIVE) => Ok(Value::Null),
            result => result,
        }
    })
    .await
    .map_or("unavailable", |x| x.0)
}

pub(super) async fn limits(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
) -> ReadResponse {
    let result = read_limits(&app, &user, &target).await;
    // Successful reads already revalidate the user and target. Revocation
    // can also close the transport before that final check runs.
    if result.is_err() {
        user.require_login(&app).await?;
    }
    result
}

async fn read_limits(app: &App, user: &User, target: &str) -> ReadResponse {
    let l = live(app, user, target, None).await?;
    reads::run(app, user, &l, Kind::Native, async {
        let fetch = async {
            l.identity().await?;
            let request = l.rpc.guarded(
                "account/rateLimits/read",
                json!({}),
                Some(guard_active(l.closed.clone())),
            );
            let data = match reads::observe(request).await {
                (Err(crate::rpc::NATIVE), Some(reads::Reason::Rpc(_))) => Value::Null,
                (result, _) => result?,
            };
            l.identity().await?;
            Ok(data)
        };
        let (_, view) = snapshot(&l.advertisements, Duration::from_secs(30), fetch).await?;
        Ok(Json(view))
    })
    .await
}

pub(super) async fn recovery(l: &Live) -> &'static str {
    let fetch = l.rpc.guarded(
        "account/rateLimits/read",
        json!({}),
        Some(guard_active(l.closed.clone())),
    );
    cached(&l.advertisements, fetch).await
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::rpc::NATIVE;

    #[test]
    fn prefer_codex_and_only_fall_back_to_one_valid_group() {
        let ready = json!({"primary":{"usedPercent":4.25}});
        let full = json!({"secondary":{"usedPercent":101}});
        assert_eq!(
            classify(&json!({"rateLimitsByLimitId":{"codex":ready,"other":full}})),
            "ready"
        );
        assert_eq!(
            classify(&json!({"rateLimitsByLimitId":{"one":full,"bad":null}})),
            "waiting"
        );
        assert_eq!(
            classify(&json!({"rateLimitsByLimitId":{"one":ready,"two":full},"rateLimits":ready})),
            "unavailable"
        );
        assert_eq!(
            classify(&json!({"rateLimitsByLimitId":{},"rateLimits":ready})),
            "ready"
        );
        assert_eq!(
            classify(&json!({"rateLimitsByLimitId":{"codex":{},"other":ready}})),
            "unavailable"
        );
    }

    #[test]
    fn classify_only_numeric_windows_and_respect_native_reached_flag() {
        for (primary, secondary, reached, expected) in [
            (json!(false), json!("90"), json!("limited"), "unavailable"),
            (json!(1), json!(null), json!("limited"), "waiting"),
            (json!(1), json!(99.5), json!(""), "ready"),
            (json!(0), json!(true), json!(null), "ready"),
            (json!(-1), json!(55), json!(null), "unavailable"),
            (json!(-1), json!(100), json!(null), "waiting"),
        ] {
            let result = json!({"rateLimits":{"limitId":"default","primary":{"usedPercent":primary},
                "secondary":{"usedPercent":secondary},"rateLimitReachedType":reached}});
            assert_eq!(classify(&result), expected);
        }
    }

    #[tokio::test]
    async fn panel_and_recovery_share_the_latest_observation_with_distinct_expiries() {
        let cache = QuotaCache::default();
        let panel = Duration::from_secs(30);
        let ready = || async { Ok(json!({"rateLimits":{"primary":{"usedPercent":1}}})) };
        let full = || async { Ok(json!({"rateLimits":{"primary":{"usedPercent":100}}})) };
        let age = async |d: Duration| {
            cache.lock().await.limits.as_mut().unwrap().0 = Instant::now() - d;
        };
        assert_eq!(snapshot(&cache, panel, full()).await.unwrap().0, "waiting");
        age(REFRESH).await;
        assert_eq!(snapshot(&cache, panel, ready()).await.unwrap().0, "waiting");
        assert_eq!(cached(&cache, ready()).await, "ready");
        assert_eq!(snapshot(&cache, panel, full()).await.unwrap().0, "ready");
        age(panel).await;
        assert_eq!(snapshot(&cache, panel, full()).await.unwrap().0, "waiting");
        assert_eq!(cached(&cache, ready()).await, "waiting");
    }

    #[tokio::test]
    async fn coalesce_across_readers_but_not_connection_epochs() {
        let cache = QuotaCache::default();
        let count = std::sync::atomic::AtomicUsize::new(0);
        let query = || async {
            count.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            tokio::task::yield_now().await;
            Ok(json!({"rateLimits":{"primary":{"usedPercent":100}}}))
        };
        let pair = tokio::join!(cached(&cache, query()), cached(&cache, query()));
        assert_eq!(pair, ("waiting", "waiting"));
        assert_eq!(count.load(std::sync::atomic::Ordering::Relaxed), 1);
        cache.lock().await.limits = Some((Instant::now() - REFRESH, "waiting", Value::Null));
        assert_eq!(cached(&cache, async { Err(NATIVE) }).await, "unavailable");
        assert_eq!(cached(&cache, query()).await, "unavailable");
        assert_eq!(cached(&QuotaCache::default(), query()).await, "waiting");
        assert_eq!(count.load(std::sync::atomic::Ordering::Relaxed), 2);
    }
}
