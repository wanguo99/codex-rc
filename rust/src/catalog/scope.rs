//! Immutable for the lifetime of one native connection. The service creates
//! unrestricted managers by default, as does the Python service. A caller
//! narrowing the set can never widen native account membership.
use super::*;
use uuid::Uuid;

#[derive(Clone)]
pub(crate) struct ThreadScope(BTreeSet<String>);

impl ThreadScope {
    pub(crate) fn new(ids: BTreeSet<String>) -> Self {
        Self(ids)
    }

    pub(crate) fn restricted(&self) -> bool {
        !self.0.is_empty()
    }

    pub(crate) fn allows(&self, id: &str) -> bool {
        !self.restricted() || self.0.contains(id)
    }

    pub(crate) fn require(&self, id: &str) -> Api<()> {
        self.allows(id).then_some(()).ok_or(MISSING)
    }

    /// Return false when a nonempty set cannot fit into one native request.
    /// Always apply local checks too, even when the server accepted the filter.
    pub(crate) fn constrain(&self, params: &mut Value) -> bool {
        if self.0.len() > 100 {
            return false;
        }
        if self.restricted() {
            params["includedThreadIds"] = json!(self.0);
        }
        true
    }

    pub(super) fn search(&self, search: &str, params: &mut Value) -> Api<Option<String>> {
        let exact = Uuid::parse_str(search)
            .ok()
            .map(|v| v.to_string())
            .filter(|v| v.eq_ignore_ascii_case(search));
        if let Some(id) = &exact {
            self.require(id)?;
            params["includedThreadIds"] = json!([id]);
        } else {
            self.constrain(params);
            if !search.is_empty() {
                params["searchTerm"] = json!(search);
            }
        }
        Ok(exact)
    }

    pub(crate) fn eligible(&self, row: &Value, exact: Option<&str>) -> bool {
        row["id"]
            .as_str()
            .is_some_and(|id| self.allows(id) && exact.is_none_or(|q| id == q))
            && sessions::root(row)
    }

    pub(crate) fn filter_preferences(&self, data: &mut Value) {
        if !self.restricted() {
            return;
        }
        for key in ["pins", "manualOrder"] {
            if let Some(ids) = data.get_mut(key).and_then(Value::as_array_mut) {
                ids.retain(|v| v.as_str().is_some_and(|id| self.allows(id)));
            }
        }
        for key in ["seen", "manualRanks"] {
            if let Some(values) = data.get_mut(key).and_then(Value::as_object_mut) {
                values.retain(|id, _| self.allows(id));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_limits_never_expand_local_visibility() {
        for n in [0, 1, 100, 101] {
            let ids: BTreeSet<_> = (0..n).map(|id| format!("item-{id}")).collect();
            let scope = ThreadScope::new(ids.clone());
            let mut params = listing(30, None);
            assert!(scope.search("match", &mut params).unwrap().is_none());
            assert_eq!(params["searchTerm"], "match");
            assert_eq!(
                params.get("includedThreadIds").cloned(),
                (n > 0 && n <= 100).then(|| json!(ids))
            );
            let row = json!({"id":"outside","source":"cli","status":{"type":"idle"}});
            assert_eq!(scope.eligible(&row, None), n == 0);
            assert_eq!(scope.require("outside").is_ok(), n == 0);
            assert!(scope.require("item-0").is_ok());
        }
    }
    #[test]
    fn exact_search_and_preferences_do_not_reveal_hidden_keys() {
        let allowed = "c985a623-25bc-4ac8-99f0-bfab20225a32";
        let other = "acaa17a2-a639-422d-830b-cfd5c91348f1";
        let scope = ThreadScope::new(BTreeSet::from([allowed.to_owned()]));
        let mut params = listing(30, None);
        assert!(matches!(scope.search(other, &mut params), Err(MISSING)));
        assert!(params.get("includedThreadIds").is_none());
        let exact = scope
            .search(&allowed.to_ascii_uppercase(), &mut params)
            .unwrap();
        assert_eq!(exact.as_deref(), Some(allowed));
        assert_eq!(params["includedThreadIds"], json!([allowed]));
        assert!(params.get("searchTerm").is_none());
        let mut view = json!({"pins":[other,allowed],"manualOrder":[other],"seen":{(other):"h",(allowed):null},
            "manualRanks":{(allowed):2,(other):0}});
        scope.filter_preferences(&mut view);
        assert_eq!(
            view,
            json!({"pins":[allowed],"manualOrder":[],"seen":{(allowed):null},"manualRanks":{(allowed):2}})
        );
    }
}
