//! The three accepted device frames. No field is forwarded to the native RPC.
use crate::web::{Api, BAD};
use serde::{Deserialize, Deserializer, de::Error};
use serde_json::Value;

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub(super) struct Selection {
    pub(super) target: String,
    pub(super) epoch: String,
    pub(super) thread_id: String,
}

#[derive(Deserialize)]
#[serde(tag = "type", deny_unknown_fields)]
pub(super) enum Frame {
    #[serde(rename = "workbench.ping")]
    Ping { sequence: u64 },
    #[serde(rename = "workbench.visibility")]
    Visibility {
        #[serde(rename = "visible")]
        _visible: bool,
    },
    #[serde(rename = "transcript.subscribe")]
    Subscribe {
        subscription: u64,
        #[serde(deserialize_with = "scope")]
        scope: Option<Selection>,
        #[serde(default)]
        activity: bool,
        #[serde(default, rename = "transcriptRecoveryV1")]
        _recovery: bool,
    },
}

// The key is required. Only an explicit JSON null clears a selection, and a
// positional array must never be decoded as a struct.
fn scope<'de, D: Deserializer<'de>>(d: D) -> Result<Option<Selection>, D::Error> {
    let value = Value::deserialize(d)?;
    if value.is_null() {
        return Ok(None);
    }
    if !value.is_object() {
        return Err(D::Error::custom("expected scope object"));
    }
    let scope: Selection = serde_json::from_value(value).map_err(D::Error::custom)?;
    for name in [&scope.target, &scope.epoch, &scope.thread_id] {
        if name.is_empty() || name.chars().count() > 512 {
            return Err(D::Error::custom("invalid scope length"));
        }
    }
    Ok(Some(scope))
}

pub(super) fn parse(raw: &str) -> Api<Frame> {
    if raw.chars().take(2049).count() > 2048 {
        return Err(BAD);
    }
    let value: Value = serde_json::from_str(raw).map_err(|_| BAD)?;
    let frame = serde_json::from_value(value).map_err(|_| BAD)?;
    match frame {
        Frame::Ping { sequence }
        | Frame::Subscribe {
            subscription: sequence,
            ..
        } if sequence == 0 || sequence >= 1 << 53 => Err(BAD),
        _ => Ok(frame),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn only_explicit_null_or_closed_scope_and_safe_sequence() {
        let select = json!({"type":"transcript.subscribe", "subscription":1});
        assert!(parse(&select.to_string()).is_err());
        for scope in [
            json!(["a", "b", "c"]),
            json!({"target":"a","epoch":"","threadId":"c"}),
            json!({"target":"a","epoch":"b","threadId":"c","extra":true}),
        ] {
            let mut bad = select.clone();
            bad["scope"] = scope;
            assert!(parse(&bad.to_string()).is_err());
        }
        let mut clear = select;
        clear["scope"] = Value::Null;
        assert!(matches!(
            parse(&clear.to_string()),
            Ok(Frame::Subscribe { scope: None, .. })
        ));
        for n in [
            json!(0),
            json!(-1),
            json!(1.0),
            json!(true),
            json!(1u64 << 53),
        ] {
            clear["subscription"] = n.clone();
            assert!(parse(&clear.to_string()).is_err());
            assert!(parse(&json!({"type":"workbench.ping","sequence":n}).to_string()).is_err());
        }
    }
}
