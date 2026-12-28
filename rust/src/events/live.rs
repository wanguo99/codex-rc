//! A device owns one small, independent snapshot. Build from display items
//! only. Neither stored tool payloads nor approval contexts enter chat.
mod patch;
mod recovery;
use crate::{catalog::history::projection, sessions::Thread, web::Api};
pub(super) use recovery::Recovery;
use serde_json::{Value, json};

pub(super) const MAX_FRAME: usize = 256 * 1024;
const CHAT_BYTES: usize = MAX_FRAME - 48 * 1024;
const CHAT_ITEMS: usize = 30;
const ACTIVITY_ITEMS: usize = 8;

#[derive(Default)]
pub(super) struct Projection {
    turns: Vec<Value>,
    activity: Option<Value>,
    collaboration: Value,
}

fn fields(item: &Value, names: &[&str]) -> Value {
    let mut result = json!({});
    for &key in names {
        if let Some(value) = item.get(key) {
            result[key] = value.clone();
        }
    }
    result
}

fn chat(item: &Value) -> Option<Value> {
    if !matches!(
        item["type"].as_str(),
        Some("agentMessage" | "userMessage" | "plan")
    ) || item["text"].as_str().is_none_or(str::is_empty)
    {
        return None;
    }
    let mut row = fields(
        item,
        &[
            "id",
            "type",
            "status",
            "text",
            "clientId",
            "imageLines",
            "startedAtMs",
            "completedAtMs",
            "truncatedText",
        ],
    );
    if row["type"] == "plan" {
        row["type"] = json!("agentMessage");
    }
    Some(row)
}

fn activity_snapshot(turn: &Value) -> Api<Value> {
    let mut items = Vec::new();
    for item in turn["items"]
        .as_array()
        .into_iter()
        .flatten()
        .rev()
        .filter(|item| projection::is_tool(item))
        .take(ACTIVITY_ITEMS)
    {
        let mut row = fields(
            item,
            &[
                "id",
                "type",
                "status",
                "text",
                "output",
                "exitCode",
                "durationMs",
                "activityActions",
                "startedAtMs",
                "completedAtMs",
                "truncatedText",
                "truncatedOutput",
            ],
        );
        projection::fit(&mut row, CHAT_BYTES / 40)?;
        items.push(row);
    }
    items.reverse();
    Ok(json!({"turnId":turn["id"], "items":items}))
}

fn turn_metadata(thread: &Thread, native: &Value, active: bool) -> Value {
    let mut row = projection::turn(native);
    row["retryProgress"] = json!(if active {
        thread.retry_progress()
    } else {
        None
    });
    if let Some(text) = native["failureMessage"]
        .as_str()
        .filter(|text| !text.is_empty())
    {
        row["failureMessage"] = json!(text);
    }
    row["actualModel"] = json!(native["actualModel"].as_str());
    row["hasActivity"] = json!(
        native["truncatedItems"] == true
            || native["id"]
                .as_str()
                .and_then(|id| thread.activity_count(id))
                .is_some_and(|(count, truncated)| count > 0 || truncated)
            || native["items"]
                .as_array()
                .is_some_and(|items| items.iter().any(projection::is_tool))
    );
    row
}

impl Projection {
    pub(super) fn capture(thread: &Thread, activity_enabled: bool) -> Api<Self> {
        let activity = if activity_enabled {
            let active = thread
                .projected_active()
                .and_then(|id| thread.cached_turn(id));
            Some(match active.or_else(|| thread.recent_turns().next_back()) {
                Some(turn) => activity_snapshot(turn)?,
                None => Value::Null,
            })
        } else {
            None
        };
        let collaboration = thread.live_collaboration();
        // Count actual escaped UTF-8. Leave room for the verified UUIDs,
        // thread id, subscription and array delimiters even with two errors.
        let mut left = (MAX_FRAME - 2048)
            .saturating_sub(projection::bytes(&activity)? + projection::bytes(&collaboration)?);
        let mut recent = Vec::new();
        for native in thread.recent_turns().rev().take(2) {
            let active = thread
                .projected_active()
                .is_some_and(|id| native["id"] == id);
            let row = turn_metadata(thread, native, active);
            left = left.saturating_sub(projection::bytes(&row)?);
            recent.push((native, row, active));
        }
        let mut remaining = CHAT_ITEMS;
        left = left.min(CHAT_BYTES);
        let mut turns = Vec::new();
        for (native, mut row, active) in recent {
            let mut items = Vec::new();
            for item in native["items"].as_array().into_iter().flatten().rev() {
                if remaining == 0 {
                    break;
                }
                let Some(item) = chat(item) else {
                    continue;
                };
                let cost = projection::bytes(&item)?;
                if cost > left {
                    // Do not skip over a hole to fit older, smaller messages.
                    remaining = 0;
                    break;
                }
                left -= cost;
                remaining -= 1;
                items.push(item);
            }
            if !items.is_empty() || active || row.get("failureMessage").is_some() {
                items.reverse();
                row["items"] = Value::Array(items);
                turns.push(row);
            }
        }
        turns.reverse();
        Ok(Self {
            turns,
            activity,
            collaboration,
        })
    }

    pub(super) fn update(&self, previous: Option<&Self>) -> Option<Value> {
        let patch = previous.and_then(|p| patch::diff(&p.turns, &self.turns));
        let changed_activity =
            self.activity.is_some() && previous.is_none_or(|p| self.activity != p.activity);
        let changed_mode = previous.is_none_or(|p| p.collaboration != self.collaboration);
        if patch.as_ref().is_some_and(Vec::is_empty) && !changed_activity && !changed_mode {
            return None;
        }
        let mut frame = json!({"reset":patch.is_none()});
        frame["turns"] = Value::Array(patch.unwrap_or_else(|| self.turns.clone()));
        if let Some(activity) = &self.activity
            && changed_activity
        {
            frame["activity"] = activity.clone();
        }
        if changed_mode {
            frame["collaboration"] = self.collaboration.clone();
        }
        Some(frame)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn thread() -> Thread {
        let mut thread =
            Thread::new(&json!({"id":"selected", "source":"cli","status":{"type":"active"}}));
        thread.attached = true;
        thread
    }

    #[test]
    fn messages_and_activity_use_distinct_allowlists() {
        let mut t = thread();
        t.seed(&json!({"id":"t","status":"inProgress","items":[
            {"type":"plan","id":"p","text":"proposal"},
            {"type":"userMessage","id":"u","clientId":"local-id", "content":[
                {"type":"text","text":"line one\nline two"},{"type":"image","url":"private-image"}
            ]},
            {"type":"commandExecution","id":"c","command":"sample", "aggregatedOutput":"private-output"},
            {"type":"mcpToolCall","id":"m","server":"service","tool":"fixture","arguments":"private-args"},
            {"type":"reasoning","id":"r","text":"private-reasoning"}
        ]})).unwrap();
        let view = Projection::capture(&t, false)
            .unwrap()
            .update(None)
            .unwrap();
        assert_eq!(view["turns"][0]["hasActivity"], true);
        let items = view["turns"][0]["items"].as_array().unwrap();
        assert_eq!(items.len(), 2);
        assert_eq!(items[0]["type"], "agentMessage");
        assert_eq!(items[1]["clientId"], "local-id");
        assert_eq!(items[1]["imageLines"], json!([2]));
        assert!(view.get("activity").is_none());
        assert!(!view.to_string().contains("private"));
        let enabled = Projection::capture(&t, true).unwrap();
        let inspected = enabled.update(None).unwrap();
        let jobs = inspected["activity"]["items"].as_array().unwrap();
        assert_eq!(jobs.len(), 2);
        assert_eq!(jobs[0]["output"], "private-output");
        assert_eq!(jobs[1]["text"], "service/fixture");
        assert!(!inspected.to_string().contains("private-args"));
        assert!(enabled.update(Some(&enabled)).is_none());
    }

    #[test]
    fn one_item_budget_spans_turns_and_keeps_active_and_failed_empty_rows() {
        let mut t = thread();
        for i in 0..2 {
            let items = (0..20)
                .map(|n| json!({"id": n.to_string(), "type":"agentMessage","text":"row"}))
                .collect::<Vec<_>>();
            t.seed(&json!({"id":i.to_string(),"status":"inProgress","items":items}))
                .unwrap();
        }
        let view = Projection::capture(&t, false).unwrap();
        assert_eq!(view.turns.len(), 2);
        assert_eq!(view.turns[0]["items"][0]["id"], "10");
        assert_eq!(view.turns[1]["items"].as_array().unwrap().len(), 20);
        assert!(
            !view
                .update(None)
                .unwrap()
                .to_string()
                .contains("contentVersion")
        );
        t.seed(
            &json!({"id":"failed","status":"failed","items":[],"error":{"message":"try again"}}),
        )
        .unwrap();
        t.seed(&json!({"id":"now","status":"inProgress","items":[]}))
            .unwrap();
        let empty = Projection::capture(&t, true).unwrap();
        assert_eq!(empty.turns.len(), 2);
        assert_eq!(empty.turns[0]["failureMessage"], "try again");
        assert_eq!(empty.turns[1]["id"], "now");
        assert_eq!(empty.activity.unwrap(), json!({"turnId":"now","items":[]}));
    }

    #[test]
    fn byte_budget_does_not_jump_over_a_large_middle_item() {
        let mut t = thread();
        let text = "\u{0001}".repeat(30000);
        t.seed(&json!({"id":"t","status":"inProgress","items":[
            {"id":"first","type":"userMessage","content":[{"type":"text","text":"not adjacent"}]},
            {"id":"middle","type":"agentMessage","text":text},
            {"id":"last","type":"agentMessage","text":text}
        ]}))
        .unwrap();
        let view = Projection::capture(&t, false).unwrap();
        let items = view.turns[0]["items"].as_array().unwrap();
        assert_eq!(items.len(), 1);
        assert_eq!(items[0]["id"], "last");
        assert_eq!(items[0]["text"], text);
        assert!(projection::bytes(&view.update(None).unwrap()).unwrap() <= MAX_FRAME);
    }

    #[test]
    fn metadata_only_updates_leave_unchanged_fields_absent() {
        let a = Projection {
            activity: Some(json!({"turnId":"t","items":[]})),
            collaboration: json!({"mode":"plan","revision":null}),
            ..Default::default()
        };
        let b = Projection {
            activity: Some(Value::Null),
            collaboration: a.collaboration.clone(),
            ..Default::default()
        };
        assert_eq!(
            b.update(Some(&a)).unwrap(),
            json!({"reset":false,"turns":[],"activity":null})
        );
        let c = Projection {
            activity: b.activity.clone(),
            collaboration: json!({"mode":"default","revision":null}),
            ..Default::default()
        };
        assert_eq!(
            c.update(Some(&b)).unwrap(),
            json!({"reset":false,"turns":[],"collaboration":c.collaboration})
        );
    }
}
