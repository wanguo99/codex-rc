//! Wire constraints precede the deployment budget. Passing either check
//! grants no permission to dispatch images, files or queued messages.
use super::Message;
use crate::{
    config::Config,
    web::{Api, Fault, INVALID_BODY},
};
use axum::http::StatusCode;
use serde::{Deserialize, Serialize};
use serde_json::Value;

const MAX_TEXT_BYTES: usize = 1024 * 1024;
const MAX_IMAGE_CHARS: usize = 1_350_000;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TextAttachment {
    pub(super) name: String,
    pub(super) content: String,
}

impl TextAttachment {
    fn normalize(&mut self) -> Api<usize> {
        self.name = self.name.trim().to_owned();
        if !(1..=120).contains(&self.name.chars().count())
            || self
                .name
                .bytes()
                .any(|b| b.is_ascii_control() || matches!(b, b'/' | b'\\'))
            || self.content.trim().is_empty()
            || self
                .content
                .bytes()
                .any(|b| b.is_ascii_control() && !matches!(b, b'\t' | b'\n' | b'\r'))
        {
            return Err(INVALID_BODY);
        }
        // The aggregate UTF-8 budget also bounds every individual file.
        Ok(self.name.len() + self.content.len())
    }
}

// Match the reference preflight, including omitted padding. This only
// estimates bytes. It does not validate or decode the raster payload.
fn image_bytes(image: &str) -> usize {
    image.split_once(',').map_or(0, |(_, data)| {
        data.trim_end_matches('=').chars().count() * 3 / 4
    })
}

impl Message {
    pub(super) fn parse(value: &Value, config: &Config) -> Api<Self> {
        let fields = value.as_object().ok_or(INVALID_BODY)?;
        if !fields.contains_key("expectedTurnId")
            || ["images", "files"]
                .iter()
                .any(|k| value[*k].as_array().is_some_and(|a| a.len() > 10))
        {
            return Err(INVALID_BODY);
        }
        // Borrow the envelope so large rejected requests are not cloned
        // in full merely to strip the two operation fields.
        let payload = fields
            .iter()
            .filter(|(name, _)| !matches!(name.as_str(), "operationId" | "connectionEpoch"))
            .map(|(name, value)| (name.as_str(), value));
        let input = serde::de::value::MapDeserializer::<_, serde_json::Error>::new(payload);
        let mut form = Self::deserialize(input).map_err(|_| INVALID_BODY)?;
        form.text = form.text.trim().to_owned();
        let chars = form.text.chars().count();
        if chars > 64_000
            || (chars == 0 && form.images.is_empty())
            || form
                .images
                .iter()
                .any(|value| value.chars().count() > MAX_IMAGE_CHARS)
            || form
                .expected_turn_id
                .as_ref()
                .is_some_and(|id| id.chars().count() > 128)
            || form
                .input_version
                .as_ref()
                .is_some_and(|v| !super::valid_version(v))
            || (form.follow_current && form.input_version.is_none())
        {
            return Err(INVALID_BODY);
        }
        let mut file_bytes = 0;
        for file in &mut form.files {
            file_bytes += file.normalize()?;
            if file_bytes > MAX_TEXT_BYTES {
                return Err(INVALID_BODY);
            }
        }
        let limits = &config.message_limits;
        if chars > limits.message_chars
            || form.files.len() > limits.file_count
            || form.images.len() > limits.image_count
            || file_bytes > limits.text_file_bytes
            || form
                .images
                .iter()
                .any(|image| image_bytes(image) > limits.image_source_bytes)
        {
            return Err(Fault(
                StatusCode::UNPROCESSABLE_ENTITY,
                "HTTP_422",
                "消息或附件超过当前服务限制。",
            ));
        }
        Ok(form)
    }
}
