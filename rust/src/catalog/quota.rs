//! Read-only recovery hints for the latest usage-limit failure.
use crate::{connections::Live, rpc::guard_active, sessions::QuotaCache, web::Api};
use serde_json::{Value, json};
use std::time::{Duration, Instant};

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

async fn cached(cache: &QuotaCache, fetch: impl Future<Output = Api<Value>>) -> &'static str {
    let mut observation = cache.lock().await;
    if let Some((at, state)) = *observation
        && at.elapsed() < REFRESH
    {
        return state;
    }
    let state = fetch.await.as_ref().map_or("unavailable", classify);
    *observation = Some((Instant::now(), state));
    state
}

pub(super) async fn recovery(l: &Live) -> &'static str {
    let Ok(cache) = l.book().map(|book| book.quota.clone()) else {
        return "unavailable";
    };
    let fetch = l.rpc.guarded(
        "account/rateLimits/read",
        json!({}),
        Some(guard_active(l.closed.clone())),
    );
    cached(&cache, fetch).await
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
        *cache.lock().await = Some((Instant::now() - REFRESH, "waiting"));
        assert_eq!(cached(&cache, async { Err(NATIVE) }).await, "unavailable");
        assert_eq!(cached(&cache, query()).await, "unavailable");
        assert_eq!(cached(&QuotaCache::default(), query()).await, "waiting");
        assert_eq!(count.load(std::sync::atomic::Ordering::Relaxed), 2);
    }
}
