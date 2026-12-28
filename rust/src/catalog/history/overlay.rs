//! Native pages determine membership, order and continuation. Only the
//! verified attachment can fill their display fields or add a failed tail.
use super::*;
use std::collections::HashMap;

fn timing(old: &Value, new: &mut Value) {
    for key in ["startedAtMs", "completedAtMs"] {
        if let Some(at) = projection::timestamp(&old[key]) {
            new[key] = json!(at);
        }
    }
    if new["clientId"].as_str().is_none_or(str::is_empty)
        && old["clientId"].as_str().is_some_and(|s| !s.is_empty())
    {
        new["clientId"] = old["clientId"].clone();
    }
}

fn merge_items(items: &mut [Value], cached: &Value) {
    let Some(rows) = cached["items"].as_array() else {
        return;
    };
    let by_id: HashMap<_, _> = rows
        .iter()
        .filter_map(|row| Some((row["id"].as_str()?, row)))
        .collect();
    for item in items {
        let Some(live) = item["id"].as_str().and_then(|key| by_id.get(key).copied()) else {
            continue;
        };
        // A reused ID must not move command output into the text channel.
        if live["type"] != item["type"] {
            continue;
        }
        if live["truncatedOutput"] == true
            && live["output"].as_str().is_none_or(str::is_empty)
            && item["output"].as_str().is_some_and(|s| !s.is_empty())
        {
            // An explicit activity read can supply deferred output. In this
            // case the cached timestamps are the previously observed facts.
            timing(live, item);
        } else {
            let mut latest = live.clone();
            timing(item, &mut latest);
            *item = latest;
        }
    }
}

fn activity_hint(turn: &Value) -> (usize, bool) {
    let count = turn["items"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|row| projection::is_tool(row))
        .count();
    (count, count > 0 || turn["truncatedItems"] == true)
}

fn merge_turn(row: &mut Value, live: &Value, active: bool) -> Api<()> {
    let mut latest = projection::turn(live);
    if active || latest["durationMs"].is_u64() {
        for key in ["status", "startedAt", "completedAt", "durationMs"] {
            row[key] = latest[key].take();
        }
        row["failureMessage"] = live["failureMessage"].clone();
    } else if row["failureMessage"].is_null() {
        row["failureMessage"] = live["failureMessage"].clone();
    }
    row["actualModel"] = live["actualModel"].clone();
    let (count, has_activity) = activity_hint(live);
    row["hasActivity"] = json!(has_activity || row["hasActivity"] == true);
    row["cachedActivityCount"] = json!(count);
    merge_items(row["items"].as_array_mut().ok_or(NATIVE)?, live);
    Ok(())
}

fn missing_failure(turns: &[Value], last: &Value) -> Option<Value> {
    let message = last["failureMessage"].as_str().filter(|s| !s.is_empty())?;
    if turns.iter().any(|row| row["id"] == last["id"]) {
        return None;
    }
    // Only the sanitized message from the display cache may leave here.
    Some(
        json!({"id":last["id"],"status":"failed","failureMessage":message,
        "items":[],"hasActivity":activity_hint(last).1}),
    )
}

pub(super) fn transcript(
    scope: &Scope<'_>,
    turns: &mut Vec<Value>,
    opening: bool,
    limit: usize,
) -> Api<()> {
    // All native pages have arrived. Apply one consistent view of the
    // matching turn and item IDs, then release the lock before byte fitting.
    {
        let book = scope.entry.book()?;
        scope.check_book(&book)?;
        let thread = scope.attached.and_then(|_| book.attached_root(scope.id));
        for row in turns.iter_mut() {
            let id = sessions::thread_id(&row["id"])?;
            if let Some(thread) = thread
                && let Some(live) = thread.cached_turn(id)
            {
                let active = thread.projected_active() == Some(id);
                merge_turn(row, live, active)?;
            } else {
                row["hasActivity"] = json!(true);
                row["cachedActivityCount"] = Value::Null;
            }
        }
        if opening
            && let Some(last) = thread.and_then(|t| t.recent_turns().next_back())
            && let Some(tail) = missing_failure(turns, last)
        {
            turns.push(tail);
        }
    }
    for turn in turns {
        for row in turn["items"].as_array_mut().ok_or(NATIVE)? {
            projection::render(row, limit)?;
        }
    }
    Ok(())
}

pub(super) fn activity(
    scope: &Scope<'_>,
    turn: &str,
    items: &mut [Value],
    limit: usize,
) -> Api<()> {
    if scope.attached.is_some() {
        let book = scope.entry.book()?;
        scope.check_book(&book)?;
        if let Some(cached) = book
            .attached_root(scope.id)
            .and_then(|t| t.cached_turn(turn))
        {
            merge_items(items, cached);
        }
    }
    for item in items {
        projection::render(item, limit)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_active_or_complete_timing_overrides_historical_turn_facts() {
        let disk = json!({"id":"t", "status":"completed", "startedAt":1,
            "completedAt":5,"durationMs":4000,"items":[]});
        let mut live = json!({"id":"t","status":"inProgress","startedAt":2,
            "items":[],"truncatedItems":true,"actualModel":"rerouted"});
        let mut row = disk.clone();
        merge_turn(&mut row, &live, false).unwrap();
        assert_eq!(row["durationMs"], 4000);
        assert_eq!(row["actualModel"], "rerouted");
        assert_eq!(row["cachedActivityCount"], 0);
        assert_eq!(row["hasActivity"], true);

        merge_turn(&mut row, &live, true).unwrap();
        assert_eq!(row["status"], "inProgress");
        assert!(row["completedAt"].is_null());
        assert!(row["durationMs"].is_null());

        live["status"] = json!("completed");
        live["completedAt"] = json!(0);
        live["durationMs"] = json!(0);
        let mut row = disk;
        merge_turn(&mut row, &live, false).unwrap();
        assert_eq!(row["durationMs"], 4000);
        live["completedAt"] = json!(2);
        merge_turn(&mut row, &live, false).unwrap();
        assert_eq!(row["durationMs"], 0);
        live["durationMs"] = Value::Null;
        live["completedAt"] = json!(8);
        merge_turn(&mut row, &live, false).unwrap();
        assert_eq!(row["durationMs"], 6000);
    }

    #[test]
    fn item_ids_never_move_tool_results_into_chat_or_add_unrequested_content() {
        let mut disk = [
            json!({"type":"agentMessage","id":"x","text":"stored"}),
            json!({"type":"userMessage","id":"y","text":"sent","clientId":"echo",
                "startedAtMs":0,"completedAtMs":false}),
        ];
        let live = json!({"items":[{"type":"commandExecution","id":"x","output":"command output"},
            {"type":"agentMessage","id":"other","text":"outside"},
            {"type":"userMessage","id":"y","text":"updated","clientId":"",
            "startedAtMs":100,"completedAtMs":200}]});
        merge_items(&mut disk, &live);
        assert_eq!(
            disk[0],
            json!({"type":"agentMessage","id":"x","text":"stored"})
        );
        assert_eq!(
            disk[1],
            json!({"type":"userMessage","id":"y","text":"updated",
            "clientId":"echo","startedAtMs":0,"completedAtMs":200})
        );
    }
}
