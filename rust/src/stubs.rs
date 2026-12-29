//! Explicit gaps against the shared v2 API. Move a route out of this table
//! when implementing it. Unknown paths and wrong methods must stay 404/405.
use crate::web::{App, Fault};
use axum::{Router, http::StatusCode};
use serde_json::{Value, json};

// The stock workspace retries 5xx reads as network outages. A known capability
// gap must be a definite pre-dispatch refusal, never a pending write receipt.
pub const UNAVAILABLE: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "NOT_IMPLEMENTED",
    "Rust 试用版暂未实现此功能，未执行操作。",
);
pub const HEADER: &str = "x-rc-stub";

pub fn inventory() -> Value {
    let routes: Vec<Value> = Vec::new();
    // Existing routes can still be missing parts of the main client's contract.
    json!({
        "apiVersion":2,
        "routes":routes,
        "partial":[],
        "websocket":[]
    })
}

pub fn routes() -> Router<App> {
    Router::new()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inventory_has_no_placeholder_routes() {
        let value = inventory();
        assert_eq!(value["routes"], json!([]));
    }
}
