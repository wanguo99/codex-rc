//! Exact compact JSON cost of {turn_id: turn}. Keep insertion order separately
//! so a late item can update an old turn without moving it into the live tail.
use super::{Request, Thread};
use crate::catalog::history::projection;
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap, VecDeque};

mod context;

const BYTES: usize = 2 * 1024 * 1024;
const ITEMS: usize = 1000;
pub(super) const PER_TURN: usize = 250;

// The values here are already JSON. The counter has no fallible I/O.
fn encoded(value: &Value) -> usize {
    let bytes = projection::bytes(value).expect("JSON display value");
    #[cfg(test)]
    MEASURED.with(|count| count.set(count.get() + bytes));
    bytes
}

struct Entry {
    turn: Value,
    // Includes the escaped dictionary key and colon, excluding commas.
    size: usize,
}

impl Entry {
    fn items(&self) -> &[Value] {
        self.turn["items"].as_array().unwrap()
    }
}

pub(super) struct Cache {
    order: VecDeque<String>,
    entries: HashMap<String, Entry>,
    size: usize,
    count: usize,
}

impl Default for Cache {
    fn default() -> Self {
        Self {
            order: VecDeque::new(),
            entries: HashMap::new(),
            size: 2, // {}
            count: 0,
        }
    }
}

type Pending = BTreeMap<String, Request>;

fn protected(pending: &Pending, turn: &str, item: &Value) -> bool {
    pending.values().any(|p| {
        p.approval_path.is_empty() && p.params["turnId"] == turn && p.params["itemId"] == item["id"]
    })
}

// The last element is always protected. A removed item therefore owns a comma.
pub(super) fn discard(turn: &mut Value, pending: &Pending) -> Option<Value> {
    let id = turn["id"].as_str().unwrap();
    let items = turn["items"].as_array().unwrap();
    let index = items
        .iter()
        .take(items.len().saturating_sub(1))
        .position(|row| !protected(pending, id, row))?;
    turn["truncatedItems"] = json!(true);
    Some(turn["items"].as_array_mut().unwrap().remove(index))
}

impl Cache {
    #[cfg(test)]
    pub(super) fn usage(&self) -> (usize, usize) {
        (self.count, self.size)
    }

    pub(super) fn get(&self, id: &str) -> Option<&Value> {
        self.entries.get(id).map(|entry| &entry.turn)
    }

    pub(super) fn back(&self) -> Option<&Value> {
        self.get(self.order.back()?)
    }

    pub(super) fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub(super) fn iter(&self) -> impl DoubleEndedIterator<Item = &Value> + ExactSizeIterator {
        self.order.iter().map(|key| &self.entries[key].turn)
    }

    pub(super) fn clear(&mut self) {
        *self = Self::default();
    }

    fn ensure(&mut self, id: &str) {
        if self.entries.contains_key(id) {
            return;
        }
        let turn = json!({"id":id,"status":"inProgress","items":[]});
        let size = encoded(&turn["id"]) + 1 + encoded(&turn);
        self.size += size + usize::from(!self.order.is_empty());
        self.order.push_back(id.to_owned());
        self.entries.insert(id.to_owned(), Entry { turn, size });
    }

    // A snapshot can replace metadata and many items at once. Only that
    // entry is remeasured; the global counters never scan other turns.
    pub(super) fn edit(&mut self, id: &str, update: impl FnOnce(&mut Value)) {
        self.ensure(id);
        let entry = self.entries.get_mut(id).unwrap();
        self.count -= entry.items().len();
        self.size -= entry.size;
        update(&mut entry.turn);
        entry.size = encoded(&entry.turn["id"]) + 1 + encoded(&entry.turn);
        self.count += entry.items().len();
        self.size += entry.size;
    }

    // Insertion, replay and streaming share this path. No clone or encoding
    // of adjacent items is needed, even when the changed text contains escapes.
    pub(super) fn item(
        &mut self,
        turn: &str,
        id: &str,
        update: impl FnOnce(&mut Value) -> bool,
    ) -> bool {
        self.ensure(turn);
        let entry = self.entries.get_mut(turn).unwrap();
        let rows = entry.turn["items"].as_array_mut().unwrap();
        let (before, after, changed) =
            if let Some(row) = rows.iter_mut().find(|row| row["id"] == id) {
                let before = encoded(row);
                let changed = update(row);
                (before, encoded(row), changed)
            } else {
                let mut row = Value::Null;
                let changed = update(&mut row);
                if row.is_null() {
                    return false;
                }
                let after = encoded(&row) + usize::from(!rows.is_empty());
                rows.push(row);
                self.count += 1;
                (0, after, changed)
            };
        entry.size = entry.size - before + after;
        self.size = self.size - before + after;
        changed
    }

    fn remove(&mut self, index: usize) {
        let id = self.order.remove(index).unwrap();
        let old = self.entries.remove(&id).unwrap();
        self.size -= old.size + usize::from(!self.order.is_empty());
        self.count -= old.items().len();
    }

    fn discard(&mut self, id: &str, pending: &Pending) -> bool {
        let entry = self.entries.get_mut(id).unwrap();
        let flagged = entry.turn["truncatedItems"] == true;
        let Some(old) = discard(&mut entry.turn, pending) else {
            return false;
        };
        let cost = encoded(&old) + 1;
        let flag = if flagged {
            0
        } else {
            br#","truncatedItems":true"#.len()
        };
        entry.size = entry.size - cost + flag;
        self.size = self.size - cost + flag;
        self.count -= 1;
        true
    }

    fn prune(&mut self, changed: &str, active: [Option<&str>; 2], pending: &Pending, bytes: usize) {
        while self.entries[changed].items().len() > PER_TURN && self.discard(changed, pending) {}
        let over = |cache: &Self| cache.size > bytes || cache.count > ITEMS;
        if !over(self) {
            return;
        }
        let mut i = 0;
        while over(self) && i + 1 < self.order.len() {
            let id = self.order[i].as_str();
            if active.contains(&Some(id))
                || pending
                    .values()
                    .any(|p| p.approval_path.is_empty() && p.params["turnId"] == id)
            {
                i += 1;
            } else {
                self.remove(i);
            }
        }
        // Only active, pending and the most recent turn remain under pressure.
        for index in 0..self.order.len() {
            if !over(self) {
                return;
            }
            let id = self.order[index].clone();
            while over(self) && self.discard(&id, pending) {}
        }
        // The actual decision context is stored separately. Only shorten
        // display previews if even the protected anchors exceed the budget.
        for id in &self.order {
            let entry = self.entries.get_mut(id).unwrap();
            for row in entry.turn["items"].as_array_mut().unwrap() {
                if self.size <= bytes {
                    return;
                }
                let saved = shorten(row, self.size - bytes);
                entry.size -= saved;
                self.size -= saved;
            }
        }
    }
}

// Shrink only the display fields. Reserve space for truncation flags.
// Fit a copy: even an unrepresentable preview must leave the old projection
// and measured size in agreement, and must never lose a protected anchor.
fn shorten(row: &mut Value, excess: usize) -> usize {
    let before = encoded(row);
    let mut preview = row.clone();
    preview["text"] = json!("");
    preview["output"] = json!("");
    let minimum = encoded(&preview) + 128;
    if before <= minimum {
        return 0;
    }
    let limit = minimum.max(before.saturating_sub(excess));
    preview.clone_from(row);
    if projection::fit(&mut preview, limit).is_err() {
        // Keep all metadata even when the normal fitting reserve is insufficient.
        preview.clone_from(row);
        for (field, flag) in [("text", "truncatedText"), ("output", "truncatedOutput")] {
            if preview[field].as_str().is_some_and(|v| !v.is_empty()) {
                preview[field] = json!("");
                preview[flag] = json!(true);
                preview["truncated"] = json!(true);
            }
        }
    }
    let after = encoded(&preview);
    if after >= before {
        return 0;
    }
    *row = preview;
    before - after
}

impl Thread {
    pub(super) fn prune_cache(&mut self, changed: &str) {
        self.initial_created = None;
        self.turns.prune(
            changed,
            [self.active.as_deref(), self.live_current.as_deref()],
            &self.pending,
            BYTES,
        );
    }
}

#[cfg(test)]
thread_local! {
    static MEASURED: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}
#[cfg(test)]
mod tests;
