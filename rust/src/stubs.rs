//! Offline inventory for the v2 contract probes. No placeholder routes remain.
use serde_json::{Value, json};

pub fn inventory() -> Value {
    json!({
        "apiVersion":2,
        "routes":[],
        "partial":[],
        "websocket":[]
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inventory_has_no_placeholder_routes() {
        let value = inventory();
        assert_eq!(value["apiVersion"], 2);
        assert_eq!(value["routes"], json!([]));
        assert_eq!(value["partial"], json!([]));
        assert_eq!(value["websocket"], json!([]));
    }
}
