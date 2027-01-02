//! Drop untrusted upstream text. Classification by itself never authorizes a
//! retry or declares a mutation safe to repeat.
use serde_json::Value;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Rejection {
    Other,
    MethodNotFound,
    InvalidMethodOrParams,
    ItemsUnavailable,
    HistoryNotMaterialized,
    ConfigVersionConflict,
    GoalsDisabled,
    WriterActive,
    WorkerOwned,
    AttachedDependency,
    ForkDependency,
    NotPersisted,
}

fn matches_id(text: &str, prefix: &str, suffix: &str) -> bool {
    text.strip_prefix(prefix)
        .and_then(|t| t.strip_suffix(suffix))
        .is_some_and(|id| id.len() == 36 && uuid::Uuid::try_parse(id).is_ok())
}

impl Rejection {
    pub(super) fn from_wire(error: &Value) -> Self {
        let message = error["message"].as_str().unwrap_or_default();
        match error["code"].as_i64() {
            Some(-32601) if message == "thread/items/list is not supported yet" => {
                return Self::ItemsUnavailable;
            }
            Some(-32600) => {}
            _ => return Self::Other,
        }
        if error["data"]["config_write_error_code"] == "configVersionConflict" {
            return Self::ConfigVersionConflict;
        }
        if matches_id(
            message,
            "thread ",
            " is not materialized yet; thread/turns/list is unavailable before first user message",
        ) {
            Self::HistoryNotMaterialized
        } else if matches_id(message, "thread ", " already has an active writer") {
            Self::WriterActive
        } else if message == "live internal threads can only be removed by their owner" {
            Self::WorkerOwned
        } else if message == "goals feature is disabled" {
            Self::GoalsDisabled
        } else if matches_id(
            message,
            "cannot delete thread while attached thread ",
            " exists; delete the attached thread first",
        ) {
            Self::AttachedDependency
        } else if matches_id(
            message,
            "cannot delete thread ",
            ": forked history still references it",
        ) {
            Self::ForkDependency
        } else if matches_id(
            message,
            "thread is not persisted and cannot be deleted: ",
            "",
        ) {
            Self::NotPersisted
        } else {
            Self::Other
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Rejection::{self, *};
    use serde_json::json;
    #[test]
    fn allowlist_only_exact_wire_reasons() {
        let id = "1234abcd-FEDC-4567-8912-123456789012";
        for (expected, msg) in [
            (ItemsUnavailable, "thread/items/list is not supported yet"),
            (
                HistoryNotMaterialized,
                "thread ID is not materialized yet; thread/turns/list is unavailable before first user message",
            ),
            (WriterActive, "thread ID already has an active writer"),
            (
                WorkerOwned,
                "live internal threads can only be removed by their owner",
            ),
            (GoalsDisabled, "goals feature is disabled"),
            (
                AttachedDependency,
                "cannot delete thread while attached thread ID exists; delete the attached thread first",
            ),
            (
                ForkDependency,
                "cannot delete thread ID: forked history still references it",
            ),
            (
                NotPersisted,
                "thread is not persisted and cannot be deleted: ID",
            ),
        ] {
            let code = if expected == ItemsUnavailable {
                -32601
            } else {
                -32600
            };
            let message = msg.replace("ID", id);
            let check = |c, m: &str| Rejection::from_wire(&json!({"message":m,"code":c}));
            assert_eq!(check(json!(code), &message), expected);
            assert_eq!(check(json!(code.to_string()), &message), Other);
            assert_eq!(check(json!(code as f64), &message), Other);
            assert_eq!(check(json!(-32000), &message), Other);
            assert_eq!(check(json!(code), &format!("{message}\n")), Other);
            if msg.contains("ID") {
                assert_eq!(
                    check(json!(code), &msg.replace("ID", &id.replace('-', ""))),
                    Other
                );
                assert_eq!(
                    check(json!(code), &msg.replace("ID", &id.replace('1', "g"))),
                    Other
                );
            }
        }
        let mut error =
            json!({"code":-32600,"data":{"config_write_error_code":"configVersionConflict"}});
        assert_eq!(Rejection::from_wire(&error), ConfigVersionConflict);
        error["code"] = json!(-32601);
        assert_eq!(Rejection::from_wire(&error), Other);
        assert_eq!(
            Rejection::from_wire(&json!({"code":-32600,"message":"configVersionConflict"})),
            Other
        );
        assert_eq!(Rejection::from_wire(&json!(false)), Other);
    }
}
