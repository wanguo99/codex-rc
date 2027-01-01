//! Warm the bounded live window using the already active attachment.
//! No optional read may replay the resume guard, which may own a write receipt.
use super::*;
use crate::sessions::Snapshot;
use std::{sync::atomic::Ordering, time::Duration};
use uuid::Uuid;

const PREVIOUS: usize = 2;

fn guard(scope: &Scope<'_>) -> Api<Guard> {
    let book = scope.entry.data.clone();
    let invalid = scope.entry.invalid.clone();
    let id = scope.id.to_owned();
    let attempt = scope.attempt.ok_or(STALE)?;
    Ok(Guard::checked(async { Ok(()) }, move || {
        let book = book.lock().map_err(|_| STALE)?;
        if invalid.load(Ordering::Acquire)
            || !book
                .threads
                .get(&id)
                .is_some_and(|t| t.owns_attachment(attempt))
        {
            return Err(STALE);
        }
        Ok(())
    }))
}

fn normalize(mut row: Value) -> Api<Value> {
    ident(&row["id"])?;
    row["status"].as_str().ok_or(NATIVE)?;
    let mut ids = HashSet::new();
    let mut items = Vec::new();
    if let Some(raw) = row.get_mut("items") {
        for item in raw.as_array_mut().ok_or(NATIVE)? {
            if ids.insert(ident(&item["id"])?.to_owned()) {
                items.push(item.take());
            }
        }
    }
    // Completion is a local observation. Do not trust an extension field
    // in the incoming object to indicate coverage of the item cursor.
    row["truncatedItems"] = json!(items.is_empty() || row["truncatedItems"] == true);
    row["items"] = Value::Array(items);
    Ok(row)
}

fn predecessors(mut data: Value, cursor: &str, head: &Value) -> Api<Vec<Value>> {
    let (rows, next) = page(&data)?;
    if rows.len() > PREVIOUS
        || next.as_deref() == Some(cursor)
        || (rows.is_empty() && next.is_some())
    {
        return Err(NATIVE);
    }
    let mut ids = HashSet::from([ident(&head["id"])?.to_owned()]);
    let mut result = Vec::new();
    for row in data["data"].as_array_mut().ok_or(NATIVE)? {
        if !ids.insert(ident(&row["id"])?.to_owned()) {
            return Err(NATIVE);
        }
        result.push(normalize(row.take())?);
    }
    Ok(result)
}

async fn fill(scope: &Scope<'_>, row: &mut Value, budget: &mut Budget) -> Api<()> {
    if row["truncatedItems"] != true {
        return Ok(());
    }
    let turn = ident(&row["id"])?.to_owned();
    let mut seen = HashSet::new();
    let mut ids = HashSet::new();
    let mut cursor = None;
    while budget.more() {
        let (batch, next) = budget
            .read(scope, &turn, cursor.as_deref(), 16, true)
            .await?;
        cursor = next.map(|key| advance(&mut seen, key)).transpose()?;
        // Commit only entire checked batches. An interrupted earlier read
        // leaves the already verified suffix in chronological order.
        let mut incoming = Vec::new();
        for item in batch {
            if ids.insert(ident(&item["id"])?.to_owned()) {
                incoming.push(item);
            }
        }
        let items = row["items"].as_array_mut().ok_or(NATIVE)?;
        incoming.reverse();
        incoming.append(items);
        *items = incoming;
        if cursor.is_none() {
            row["truncatedItems"] = json!(false);
            break;
        }
    }
    Ok(())
}

async fn warm(
    scope: &Scope<'_>,
    snapshot: &mut Snapshot,
    cursor: Option<String>,
    budget: &mut Budget,
) -> Api<()> {
    if !snapshot.inline {
        fill(scope, &mut snapshot.head, budget).await?;
    }
    let Some(cursor) = cursor.filter(|_| budget.more()) else {
        return Ok(());
    };
    scope.check()?;
    let args = json!({"threadId":scope.id, "limit":PREVIOUS, "itemsView":"notLoaded",
        "sortDirection":"desc", "cursor":cursor});
    let older = scope
        .entry
        .rpc
        .guarded("thread/turns/list", args, Some(guard(scope)?))
        .await?;
    scope.check()?;
    budget.charge(projection::bytes(&older)?, 0);
    for row in predecessors(older, &cursor, &snapshot.head)? {
        if !budget.more() {
            break;
        }
        snapshot.prior.push(row);
        let current = snapshot.prior.last_mut().ok_or(NATIVE)?;
        fill(scope, current, budget).await?;
    }
    Ok(())
}

fn observe(book: &mut sessions::Book, snapshot: &Snapshot, interrupted: bool) {
    let truncated = std::iter::once(&snapshot.head)
        .chain(&snapshot.prior)
        .any(|t| t["truncatedItems"] == true);
    if interrupted || truncated {
        book.partial_history = book.partial_history.saturating_add(1);
    }
}

pub(in crate::catalog) async fn latest(
    l: &Live,
    id: &str,
    initial: Option<Value>,
    attempt: Uuid,
    history_budget: Duration,
) -> (Api<Option<Snapshot>>, Option<u64>) {
    let mut sequence = None;
    let result = async {
        let scope = Scope {
            entry: l,
            id,
            attached: None,
            indexed: false,
            removals: l.book()?.removals,
            attempt: Some(attempt),
        };
        scope.check()?;
        let data = match initial {
            Some(data) => data,
            None => {
                let args = json!({
                    "threadId":id, "limit":1, "itemsView":"notLoaded", "sortDirection":"desc"
                });
                let (page, seq) = l
                    .rpc
                    .request("thread/turns/list", args, Some(guard(&scope)?))
                    .await?;
                sequence = Some(seq);
                page
            }
        };
        scope.check()?;
        let (Some(first), cursor) = pages::metadata(&data, None)? else {
            return Ok(None);
        };
        let mut snapshot = Snapshot::from(normalize(first)?);
        let mut budget = Budget::new(12);
        budget.charge(projection::bytes(&data)?, 0);
        // A zero duration timeout may still poll its future once, which is
        // enough to send a request. An exhausted scan must skip it entirely.
        let interrupted = history_budget.is_zero()
            || !matches!(
                tokio::time::timeout(
                    history_budget.min(Duration::from_secs(2)),
                    warm(&scope, &mut snapshot, cursor, &mut budget),
                )
                .await,
                Ok(Ok(()))
            );
        let mut book = l.book()?;
        scope.check_book(&book)?;
        observe(&mut book, &snapshot, interrupted);
        Ok(Some(snapshot))
    }
    .await;
    (result, sequence)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn turn(id: &str) -> Value {
        json!({"id":id,"status":"completed","items":[]})
    }

    #[test]
    fn take_only_checked_turns_and_never_inherit_snapshot_metadata() {
        let mut native = turn("head");
        native["prior"] = json!([turn("other")]);
        native["truncatedItems"] = json!(false);
        native["inline"] = json!(true);
        let head = Snapshot::from(normalize(native).unwrap());
        assert!(!head.inline);
        assert!(head.prior.is_empty());
        assert_eq!(head.head["truncatedItems"], true);
        for bad in [
            json!({"data":[turn("a"),turn("a")]}),
            json!({"data":[turn("a"),turn("head")]}),
            json!({"data":[turn("a"),turn("b"),turn("c")]}),
            json!({"data":[turn("a")],"nextCursor":"p"}),
            json!({"data":[{"id":"a","status":"completed","items":[{}]}]}),
        ] {
            assert!(predecessors(bad, "p", &head.head).is_err());
        }
    }

    #[test]
    fn missing_predecessor_items_are_partial_even_when_head_is_complete() {
        let mut native = turn("head");
        native["items"] = json!([{"id":"i","type":"agentMessage","text":"once"},{"id":"i","type":"agentMessage","text":"replay"}]);
        let mut snapshot = Snapshot::from(normalize(native).unwrap());
        assert!(snapshot.inline);
        let mut book = sessions::Book::default();
        observe(&mut book, &snapshot, false);
        assert_eq!(book.partial_history, 0);
        observe(&mut book, &snapshot, true);
        assert_eq!(book.partial_history, 1);
        assert_eq!(snapshot.head["items"].as_array().unwrap().len(), 1);
        snapshot.prior = predecessors(json!({"data":[turn("a")]}), "p", &snapshot.head).unwrap();
        observe(&mut book, &snapshot, false);
        assert_eq!(book.partial_history, 2);
        observe(&mut book, &snapshot, true);
        assert_eq!(book.partial_history, 3);
    }
}
