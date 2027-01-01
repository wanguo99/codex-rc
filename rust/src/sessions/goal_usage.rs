//! A goal notification may lead an authoritative read. Preserve one pair of
//! counters without storing the objective or advancing the edit precondition.
use super::{Thread, Value, json};
use crate::crypto;

pub(crate) fn revision(g: &Value) -> String {
    let fields = json!([
        g["threadId"],
        g["createdAt"],
        g["objective"],
        g["status"],
        g["tokenBudget"]
    ]);
    crypto::sha256(crypto::ascii_json(&fields.to_string()).as_bytes())
}

pub(super) struct Usage {
    revision: String,
    updated: u64,
    tokens: u64,
    seconds: u64,
}

impl Usage {
    pub(super) fn read(id: &Value, g: &Value) -> Option<Self> {
        if &g["threadId"] != id
            || g["objective"].as_str()?.trim().is_empty()
            || !g["status"].is_string()
        {
            return None;
        }
        g["createdAt"].as_u64()?;
        Some(Self {
            updated: g["updatedAt"].as_u64()?,
            tokens: g["tokensUsed"].as_u64()?,
            seconds: g["timeUsedSeconds"].as_u64()?,
            revision: revision(g),
        })
    }
    fn advances(&self, base: &Self) -> bool {
        self.updated >= base.updated
            && self.revision == base.revision
            && self.tokens >= base.tokens
            && self.seconds >= base.seconds
            && (self.tokens > base.tokens || self.seconds > base.seconds)
    }
}

impl Thread {
    pub(crate) fn merge_goal_usage(&mut self, current: &mut Option<Value>) {
        if let Some(candidate) = &self.goal_usage
            && let Some(g) = current
            && let Some(base) = Usage::read(&self.meta["id"], g)
            && candidate.advances(&base)
        {
            g["tokensUsed"] = json!(candidate.tokens);
            g["timeUsedSeconds"] = json!(candidate.seconds);
            return;
        }
        self.goal_usage = None;
    }

    pub(crate) fn forget_goal_usage(&mut self, sequence: u64, clear: bool) {
        if clear || self.goal_seq == sequence {
            self.goal_usage = None;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn advancing_a_pair_never_changes_edit_preconditions() {
        let g = json!({"threadId":"a","createdAt":1,"updatedAt":2,"status":"active","objective":"test","tokensUsed":10,"timeUsedSeconds":4});
        let id = &g["threadId"];
        let base = Usage::read(id, &g).unwrap();
        for (k, v) in [
            ("updatedAt", json!(1)),
            ("tokensUsed", json!(9)),
            ("timeUsedSeconds", json!(3)),
            ("threadId", json!("b")),
            ("createdAt", json!(2)),
            ("tokenBudget", json!(1)),
            ("tokensUsed", json!(true)),
            ("timeUsedSeconds", json!(-1)),
        ] {
            let mut n = g.clone();
            n["tokensUsed"] = json!(11);
            n["timeUsedSeconds"] = json!(5);
            n[k] = v;
            assert!(!Usage::read(id, &n).is_some_and(|p| p.advances(&base)));
        }
        let mut t = Thread::new(&json!({"id":"a","status":{"type":"idle"}}));
        let mut next = g.clone();
        next["tokensUsed"] = json!(12);
        next["updatedAt"] = json!(3);
        t.goal_usage = Usage::read(id, &next);
        let mut value = Some(g.clone());
        t.merge_goal_usage(&mut value);
        next["updatedAt"] = json!(2);
        assert_eq!(value, Some(next));
        assert_eq!(revision(value.as_ref().unwrap()), base.revision);
    }
}
