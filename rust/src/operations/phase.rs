//! Only a proven refusal may release the frontend's pending operation.
//! A failed scope check, even before admission, may hide an existing receipt.
use crate::web::{Fault, INVALID_BODY, STALE, WritePhase};
use axum::response::{IntoResponse, Response};

pub(super) struct WriteFault(Fault, WritePhase);

impl From<Fault> for WriteFault {
    fn from(error: Fault) -> Self {
        Self(error, WritePhase::Unverified)
    }
}

impl WriteFault {
    pub(super) fn blocked_member(&self) -> bool {
        matches!(self.0.1, "WRITE_REJECTED" | "WRITE_BUSY")
    }

    pub(super) fn refused(error: Fault) -> Self {
        Self(error, WritePhase::Refused)
    }

    pub(super) fn admission(error: Fault, wrong_epoch: bool) -> Self {
        // The journal's explicit epoch mismatch is distinct from a scope
        // becoming unverifiable during the request (generic STALE).
        if matches!(
            error.1,
            "WRITE_REJECTED" | "WRITE_BUSY" | "WRITE_CAPACITY" | "NATIVE_IDENTITY_UNAVAILABLE"
        ) || error == INVALID_BODY
            || error == crate::stubs::UNAVAILABLE
            || (wrong_epoch && error.1 == STALE.1 && error != STALE)
        {
            Self::refused(error)
        } else {
            Self::from(error)
        }
    }
}

impl IntoResponse for WriteFault {
    fn into_response(self) -> Response {
        self.0.render(Some(self.1))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::web::{BUSY, INTERNAL, MISSING};
    use axum::body::to_bytes;
    use serde_json::Value;

    async fn fields(error: impl IntoResponse) -> Value {
        let bytes = to_bytes(error.into_response().into_body(), 2048)
            .await
            .unwrap();
        serde_json::from_slice(&bytes).unwrap()
    }

    #[tokio::test]
    async fn only_explicit_admission_failures_are_correctable() {
        let stale = Fault(STALE.0, STALE.1, "old epoch");
        let conflict = super::super::CONFLICT;
        for error in [STALE, INTERNAL, MISSING, BUSY, conflict] {
            let response = fields(WriteFault::admission(error, true)).await;
            assert_eq!(response["phase"], "unverified");
            assert_eq!(response["nextAction"], "reconcile");
        }
        let explicit = fields(WriteFault::admission(stale, true)).await;
        assert_eq!(explicit["phase"], "before_dispatch");
        assert_eq!(explicit["nextAction"], "correct");
        assert_eq!(
            fields(WriteFault::admission(stale, false)).await["phase"],
            "unverified"
        );
        assert_eq!(fields(WriteFault::from(stale)).await["phase"], "unverified");
        assert_eq!(
            fields(WriteFault::refused(conflict)).await["phase"],
            "unverified"
        );
        assert!(fields(stale).await.get("phase").is_none());
    }
}
