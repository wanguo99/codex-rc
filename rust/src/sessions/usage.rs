//! Only last-turn token counts contribute to the CLI's context estimate.
use serde_json::{Value, json};

pub(super) fn observe(raw: &Value) -> Value {
    let mut out = json!({"observedAt":crate::store::now()});
    if let Some(v) = raw.get("modelContextWindow") {
        out["modelContextWindow"] = json!(v.as_i64());
    }
    for name in ["last", "total"] {
        if let Some(fields) = raw.get(name).and_then(Value::as_object) {
            let mut counters = json!({});
            for key in [
                "totalTokens",
                "inputTokens",
                "outputTokens",
                "cachedInputTokens",
                "reasoningOutputTokens",
            ] {
                if let Some(n) = fields.get(key).and_then(Value::as_i64) {
                    counters[key] = json!(n);
                }
            }
            out[name] = counters;
        }
    }
    out
}

pub(super) fn remaining(u: &Value) -> Option<u64> {
    let window = u["modelContextWindow"].as_u64().filter(|w| *w > 0)?;
    let last = u["last"]["totalTokens"].as_u64()?;
    let capacity = window.saturating_sub(12_000);
    if capacity == 0 {
        return Some(0);
    }
    let remaining = capacity.saturating_sub(last.saturating_sub(12_000));
    Some((100.0 * remaining as f64 / capacity as f64).round() as u64)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_the_most_recent_count() {
        for (window, last, percent) in [
            (12000, 1, Some(0)),
            (14000, 11999, Some(100)),
            (14000, 13000, Some(50)),
            (14000, 16000, Some(0)),
            (0, 42, None),
            (12010, -1, None),
        ] {
            let usage = observe(
                &json!({"modelContextWindow":window,"last":{"totalTokens":last},"total":{"totalTokens":4000000}}),
            );
            assert_eq!(remaining(&usage), percent);
        }
    }
}
