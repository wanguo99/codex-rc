//! A negotiated stream belongs to one socket selection, not to the shared
//! thread or feed. Only the most recently sent projection is needed.
use super::Projection;
use crate::web::{Api, INTERNAL, STALE};
use serde_json::{Value, json};
use std::collections::HashSet;
use uuid::Uuid;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::events) struct Recovery {
    id: Uuid,
    seq: u64,
}

fn anchors(turns: &[Value]) -> impl Iterator<Item = (&str, &str)> {
    turns.iter().flat_map(|turn| {
        turn["items"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(move |item| Some((turn["id"].as_str()?, item["id"].as_str()?)))
    })
}

fn reason(seq: u64, previous: Option<&Projection>, turns: &[Value]) -> &'static str {
    let Some(previous) = previous else {
        return if seq == 0 { "initial" } else { "reattach" };
    };
    // A turn can have many disjoint slices. A common turn ID alone
    // cannot establish continuity between two bounded views.
    let before: HashSet<_> = anchors(&previous.turns).collect();
    let mut after = anchors(turns).peekable();
    if !before.is_empty() && after.peek().is_some() && after.all(|key| !before.contains(&key)) {
        "gap"
    } else {
        "window"
    }
}

impl Recovery {
    pub(in crate::events) fn new() -> Self {
        Self {
            id: Uuid::new_v4(),
            seq: 0,
        }
    }

    /// Return a proposed position. The socket owner installs it only on
    /// successful delivery, together with the new projection baseline.
    pub(in crate::events) fn stamp(
        self,
        previous: Option<&Projection>,
        frame: &mut Value,
    ) -> Api<Self> {
        let turns = frame["turns"].as_array().ok_or(INTERNAL)?;
        let reset = frame["reset"].as_bool().ok_or(INTERNAL)?;
        let next = self.seq + u64::from(reset || !turns.is_empty());
        if next >= (1 << 53) || (!reset && previous.is_none()) {
            return Err(STALE);
        }
        if reset {
            frame["resetReason"] = json!(reason(self.seq, previous, turns));
        } else {
            frame["baseSeq"] = json!(self.seq);
        }
        frame["streamId"] = json!(self.id.simple().to_string());
        frame["seq"] = json!(next);
        Ok(Self { seq: next, ..self })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_reset_always_has_a_private_safe_position() {
        let stream = Recovery::new();
        let mut frame = json!({"reset":true,"turns":[]});
        let first = stream.stamp(None, &mut frame).unwrap();
        assert_eq!(frame["resetReason"], "initial");
        assert_eq!(frame["seq"], 1);
        assert!(frame.get("baseSeq").is_none());
        let id = frame["streamId"].as_str().unwrap();
        assert_eq!(id.len(), 32);
        assert!(
            id.bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        );
        assert_eq!(stream.seq, 0);
        assert_eq!(first.seq, 1);
        assert_ne!(stream.id, Recovery::new().id);
        let mut patch = json!({"reset":false,"turns":[]});
        assert_eq!(stream.stamp(None, &mut patch), Err(STALE));
        let end = Recovery {
            seq: (1 << 53) - 1,
            ..first
        };
        let mut extra = json!({"reset":true,"turns":[]});
        assert_eq!(end.stamp(None, &mut extra), Err(STALE));
    }
}
