//! Read-only switch diagnostics for the installed --probe-service process.
//! The caller supplies its own package_info and Config::dir. Only the summary
//! is public. In particular, never attach a subprocess error or journal row.

use serde_json::Value;
use std::path::Path;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod linux;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod process;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod records;
#[cfg(all(test, target_os = "linux", target_arch = "x86_64"))]
mod tests;

/// None omits switchLog on an ordinary portable probe. A matching installation
/// with missing or inconsistent evidence always reports an unverified stage.
pub(crate) async fn report(state: &Path, package: &Value) -> Option<Value> {
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    {
        let commit = linux::commit(package)?.to_owned();
        let state = state.to_owned();
        tokio::task::spawn_blocking(move || linux::report(&state, &commit))
            .await
            .unwrap_or_else(|_| Some(linux::unverified("runtime")))
    }
    #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
    {
        let _ = (state, package);
        None
    }
}
