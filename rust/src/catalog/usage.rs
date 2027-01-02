//! Account activity is a read-only advertisement, scoped to one native connection.
use super::*;
use crate::rpc::guard_active;
use std::{collections::HashMap, time::Duration};
use tokio::time::Instant;

// One lock per native connection, shared by all advertisements. Identity
// probes have separate slots so approval traffic never waits on the catalog.
pub(crate) type Cache = tokio::sync::Mutex<Views>;
#[derive(Default)]
pub(crate) struct Views {
    pub(super) models: HashMap<Option<String>, (Instant, Vec<Value>)>,
    pub(super) account: Option<(Instant, Value)>,
    pub(super) collaboration: Option<(Instant, bool)>,
    pub(super) limits: Option<(Instant, &'static str, Value)>,
    activity: Option<(Instant, Value)>,
}
impl Views {
    // Match the reference's clear-before-insert threshold, including expired keys.
    pub(super) fn admit(&mut self) {
        let others = [
            self.account.is_some(),
            self.activity.is_some(),
            self.limits.is_some(),
            self.collaboration.is_some(),
        ];
        if self.models.len() + others.into_iter().filter(|&v| v).count() > 32 {
            *self = Self::default();
        }
    }
}

fn activity(raw: &Value) -> Value {
    let summary: serde_json::Map<String, Value> = raw["summary"]
        .as_object()
        .into_iter()
        .flatten()
        .filter(|(_, v)| v.is_number())
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect();
    let mut daily: Vec<_> = raw["dailyUsageBuckets"]
        .as_array()
        .into_iter()
        .flatten()
        .rev()
        .filter(|v| v["startDate"].is_string() && v["tokens"].is_number())
        .take(90)
        .map(|v| json!({"date":v["startDate"],"tokens":v["tokens"]}))
        .collect();
    daily.reverse();
    json!({"available":true,"summary":summary,"daily":daily})
}

async fn read_usage(l: &Live, in_flight: &mut bool) -> Api {
    let mut cache = l.advertisements.lock().await;
    if let Some((at, view)) = cache.activity.as_ref()
        && at.elapsed() < Duration::from_secs(120)
    {
        return Ok(Json(view.clone()));
    }
    l.identity().await?;
    let request = l.rpc.guarded(
        "account/usage/read",
        json!({}),
        Some(guard_active(l.closed.clone())),
    );
    *in_flight = true;
    let reply = reads::observe(request).await;
    if !l.closed.is_cancelled() {
        *in_flight = false;
    }
    let view = match reply {
        (Ok(raw), _) => activity(&raw),
        (Err(NATIVE), Some(reads::Reason::Rpc(_))) => {
            json!({"available":false,"summary":{},"daily":[]})
        }
        (Err(e), _) => return Err(e),
    };
    l.identity().await?;
    cache.admit();
    cache.activity = Some((Instant::now(), view.clone()));
    Ok(Json(view))
}

pub(super) async fn show(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    let mut in_flight = false;
    reads::run(
        &app,
        &user,
        &l,
        Kind::Native,
        read_usage(&l, &mut in_flight),
    )
    .await
    .map_err(|err| {
        if in_flight && l.closed.is_cancelled() {
            err.interrupted_rpc()
        } else {
            err
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn eviction_includes_all_advertisements() {
        let mut cache = Views::default();
        for n in 0..31 {
            cache
                .models
                .insert(Some(n.to_string()), (Instant::now(), vec![]));
        }
        cache.account = Some((Instant::now(), Value::Null));
        cache.admit();
        assert_eq!(cache.models.len(), 31);
        cache.activity = Some((Instant::now(), Value::Null));
        cache.admit();
        assert!(cache.account.is_none() && cache.models.is_empty() && cache.activity.is_none());
    }
}
