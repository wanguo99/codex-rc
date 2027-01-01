//! Revisions belong to one attachment and verified native settings.
use super::Thread;
use serde_json::{Value, json};
use uuid::Uuid;

fn revision() -> String {
    Uuid::new_v4().simple().to_string()
}

fn valid_settings(model: &Value, effort: &Value) -> bool {
    model
        .as_str()
        .is_some_and(|s| !s.is_empty() && s.trim() == s && s.chars().count() <= 256)
        && (effort.is_null()
            || effort
                .as_str()
                .is_some_and(|s| !s.is_empty() && s.chars().count() <= 128))
}

fn verified(raw: &Value, mode: &str, model: &Value, effort: &Value) -> bool {
    let params = &raw["settings"];
    // SHA-256 of the two built-in Codex rust-v0.180.0 templates, as in collaboration.py.
    let template = match mode {
        "default" => "1042cc643eb0147ca1039b19287c7462ceb297502f7f310d9664ac323a12feca",
        "plan" => "d6d46c2d460a9d91ada2167605a8dfc56efde6b2ab61e101444c736c6fd6960a",
        _ => return false,
    };
    raw.as_object().is_some_and(|o| o.len() == 2)
        && params.as_object().is_some_and(|o| {
            o.keys().all(|k| {
                matches!(
                    k.as_str(),
                    "model" | "reasoning_effort" | "developer_instructions"
                )
            })
        })
        && valid_settings(model, effort)
        && params["model"] == *model
        && params["reasoning_effort"] == *effort
        && (params["developer_instructions"].is_null()
            || params["developer_instructions"].as_str().is_some_and(|s| {
                s.chars().count() <= 16384 && crate::crypto::sha256(s.as_bytes()) == template
            }))
}

impl Thread {
    pub(crate) fn created_settings(&mut self, result: &Value) {
        self.observe_settings(result, true);
        // Only a verified new thread can carry a first-selection revision
        // when the daemon omitted the mode entirely.
        if result.get("collaborationMode").is_none()
            && result.get("reasoningEffort").is_some()
            && valid_settings(&result["model"], &result["reasoningEffort"])
        {
            self.mode_revision = Some(revision());
        }
    }

    pub(crate) fn idle_mode(&self, mode: Option<&str>, revision: &str) -> bool {
        self.mode_revision.as_deref() == Some(revision)
            && self.input_mode() == mode
            && self.can_submit_message()
            && !self.has_attention()
            && !self.attachment_pending()
            && self.meta["status"]["type"] == "idle"
            && self.projected_active().is_none()
    }

    pub(crate) fn matches_idle_settings(&self, row: &Value) -> bool {
        row["status"]["type"] == "idle"
            && row["canAcceptDirectInput"] == true
            && (row["status"]["activeFlags"].is_null()
                || row["status"]["activeFlags"]
                    .as_array()
                    .is_some_and(Vec::is_empty))
            && self.observed_settings.get("model") == row.get("model")
            && row.get("reasoningEffort")
                == Some(
                    self.observed_settings
                        .get("reasoningEffort")
                        .unwrap_or(&Value::Null),
                )
    }

    pub(crate) fn live_collaboration(&self) -> Value {
        if !self.attached {
            return json!({"mode":null,"revision":null});
        }
        json!({"mode":self.input_mode(),"revision":self.mode_revision})
    }

    pub(crate) fn invalidate_mode(&mut self, keep_mode: bool) {
        self.mode_revision = None;
        self.switched_from = None;
        // Activity can cancel confirmation before the daemon reports the
        // new settings. Keep the last observed Plan restriction in force.
        if !keep_mode {
            self.observed_settings
                .insert("collaborationMode".into(), Value::Null);
        }
        self.version += 1;
    }
    pub(crate) fn confirm_mode(&mut self, target: &str, previous: &str, row: &Value) -> bool {
        if self.mode_revision.is_none()
            || self.input_mode() != Some(target)
            || !self.matches_idle_settings(row)
        {
            return false;
        }
        if target == "default" {
            self.switched_from = Some(previous.into());
        }
        true
    }

    pub(super) fn mode_activity(&mut self) {
        self.activity_seq = self.activity_seq.wrapping_add(1);
        self.switched_from = None;
        if self.mode_revision.is_some() && self.input_mode() == Some("default") {
            self.mode_revision = Some(revision());
        }
    }

    pub(super) fn metadata_settings(&mut self, meta: &Value) {
        for key in ["model", "modelProvider", "reasoningEffort"] {
            if let Some(value) = meta.get(key)
                && (value.is_string() || (key == "reasoningEffort" && value.is_null()))
            {
                if key != "modelProvider"
                    && self.observed_settings.get(key).unwrap_or(&Value::Null) != value
                {
                    self.switched_from = None;
                    if self.mode_revision.take().is_some() {
                        self.tokens += 1;
                    }
                }
                self.observed_settings.insert(key.into(), value.clone());
            }
        }
    }

    pub(super) fn observe_settings(&mut self, settings: &Value, resumed: bool) {
        self.settings_seq = self.settings_seq.wrapping_add(1);
        self.switched_from = None;
        let effort = if resumed { "reasoningEffort" } else { "effort" };
        let raw = &settings["collaborationMode"];
        let mode = raw["mode"]
            .as_str()
            .filter(|v| matches!(*v, "default" | "plan"));
        self.mode_revision = mode
            .filter(|m| verified(raw, m, &settings["model"], &settings[effort]))
            .map(|_| revision());
        for (from, to) in [
            ("model", "model"),
            ("modelProvider", "modelProvider"),
            ("serviceTier", "serviceTier"),
            (effort, "reasoningEffort"),
        ] {
            if let Some(value) = settings.get(from)
                && (value.is_string() || value.is_null())
            {
                self.observed_settings.insert(to.into(), value.clone());
            }
        }
        if let Some(profile) = settings.get("activePermissionProfile") {
            self.observed_settings
                .insert("permissionProfile".into(), json!(profile["id"].as_str()));
        }
        if self
            .observed_settings
            .get("reasoningEffort")
            .unwrap_or(&Value::Null)
            != &settings[effort]
        {
            self.mode_revision = None;
        }
        self.observed_settings
            .insert("collaborationMode".into(), json!(mode));
    }
}
