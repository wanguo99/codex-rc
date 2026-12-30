//! The Web clients compare successors across requests. Bind each native
//! position to one opaque handle within a traversal, while keeping fresh
//! encryption nonces and independent traversals on refresh.
use super::{App, Live, User, decode, encode, history_limit, history_scope, scope};
use crate::{
    store::now,
    web::{Api, BAD, INTERNAL, STALE},
};
use serde_json::{Value, json};
use uuid::Uuid;

pub(crate) struct Walk<'a> {
    app: &'a App,
    live: &'a Live,
    context: Vec<u8>,
    id: Uuid,
    timed: bool,
}

impl<'a> Walk<'a> {
    pub(crate) fn directories(
        app: &'a App,
        user: &User,
        live: &'a Live,
        token: Option<&str>,
    ) -> Api<(Self, Option<String>)> {
        let context = scope(user, live, &json!("common-directories"));
        Self::resume(app, live, context, token, true)
    }

    pub(crate) fn activity(
        app: &'a App,
        user: &User,
        live: &'a Live,
        purpose: &Value,
        token: Option<&str>,
    ) -> Api<(Self, Option<String>)> {
        if token.is_some_and(|s| s.chars().count() > history_limit(purpose)) {
            return Err(BAD);
        }
        // Same-account history positions remain portable between devices,
        // scoped to this connection, thread, turn and archive view.
        let context = history_scope(user, live, purpose);
        Self::resume(app, live, context, token, false)
    }

    fn resume(
        app: &'a App,
        live: &'a Live,
        context: Vec<u8>,
        token: Option<&str>,
        timed: bool,
    ) -> Api<(Self, Option<String>)> {
        let (id, cursor) = match token {
            None => (Uuid::new_v4(), None),
            Some(handle) => {
                if !handle.starts_with('~') {
                    return Err(STALE);
                }
                let sealed = live.positions.resolve(Some(handle))?;
                let data = decode(app, &context, sealed.as_deref(), !timed)
                    .map_err(|_| STALE)?
                    .ok_or(STALE)?;
                let (id, raw): (Uuid, String) = serde_json::from_str(&data).map_err(|_| STALE)?;
                (id, Some(raw))
            }
        };
        let walk = Self {
            app,
            live,
            context,
            id,
            timed,
        };
        Ok((walk, cursor))
    }

    pub(crate) fn successor(&self, next: Option<String>) -> Api<Option<String>> {
        let Some(raw) = next else { return Ok(None) };
        let data = json!([self.id, raw]).to_string();
        let tag = self.app.store.keys.digest("page-position", &data);
        let handle = format!("~{tag}");
        let expiry = self.timed.then(|| now() + 1800.);
        let sealed = encode(self.app, &self.context, Some(data), expiry)?.ok_or(INTERNAL)?;
        self.live.positions.insert(handle.clone(), sealed)?;
        Ok(Some(handle))
    }
}
