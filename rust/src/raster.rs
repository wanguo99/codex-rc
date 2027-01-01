//! Decode only explicitly declared raster formats, and never dereference
//! model-provided URLs or localImage paths. Keep CPU work off RPC readers.
use crate::web::{Api, INTERNAL, STALE};
use base64::{Engine, engine::general_purpose::STANDARD};
use image::{
    DynamicImage, ImageDecoder, ImageError, Limits,
    codecs::{
        jpeg::{JpegDecoder, JpegEncoder},
        png::PngDecoder,
        webp::WebPDecoder,
    },
    metadata::Orientation,
};
use std::io::Cursor;
use tokio::sync::Semaphore;

const MAX_BYTES: usize = 1_000_000;
const MAX_PIXELS: u64 = 4_000_000;
static WORKERS: Semaphore = Semaphore::const_new(2);

fn decode(mut decoder: impl ImageDecoder) -> Option<DynamicImage> {
    let (w, h) = decoder.dimensions();
    if w == 0 || h == 0 || u64::from(w) * u64::from(h) > MAX_PIXELS {
        return None;
    }
    let mut limits = Limits::default();
    limits.max_alloc = Some(64 * 1024 * 1024);
    decoder.set_limits(limits).ok()?;
    let orientation = decoder
        .exif_metadata()
        .ok()?
        .as_deref()
        .and_then(|raw| Orientation::from_exif_chunk(raw.strip_prefix(b"Exif\0\0").unwrap_or(raw)))
        .unwrap_or(Orientation::NoTransforms);
    let mut image = DynamicImage::from_decoder(decoder).ok()?;
    image.apply_orientation(orientation);
    Some(image)
}

fn convert(url: &str, preview: bool) -> Option<String> {
    if url.len() > 1_350_000 {
        return None;
    }
    let (kind, encoded) = url.strip_prefix("data:image/")?.split_once(";base64,")?;
    let bytes = STANDARD.decode(encoded).ok()?;
    if bytes.is_empty() || bytes.len() > MAX_BYTES {
        return None;
    }
    let data = Cursor::new(bytes);
    let image = match kind {
        "png" => {
            let decoder = PngDecoder::new(data).ok()?;
            if decoder.is_apng().ok()? {
                return None;
            }
            decode(decoder)?
        }
        "webp" => {
            let decoder = WebPDecoder::new(data).ok()?;
            if decoder.has_animation() {
                return None;
            }
            decode(decoder)?
        }
        "jpeg" => decode(JpegDecoder::new(data).ok()?)?,
        _ => return None,
    };
    let mut rgb = DynamicImage::ImageRgb8(image.into_rgb8());
    if preview && (rgb.width() > 1024 || rgb.height() > 1024) {
        rgb = rgb.thumbnail(1024, 1024);
    }
    encode(rgb.as_rgb8()?, preview)
}

fn encode(rgb: &image::RgbImage, preview: bool) -> Option<String> {
    let mut out = Vec::new();
    for quality in [if preview { 82 } else { 90 }, 78, 65, 50] {
        let limit = if preview && quality != 50 {
            200_000
        } else {
            MAX_BYTES
        };
        out.resize(limit, 0);
        let mut dest = out.as_mut_slice();
        match JpegEncoder::new_with_quality(&mut dest, quality).encode_image(rgb) {
            Ok(()) => {
                let size = limit - dest.len();
                return Some(format!(
                    "data:image/jpeg;base64,{}",
                    STANDARD.encode(&out[..size])
                ));
            }
            Err(ImageError::IoError(e)) if e.kind() == std::io::ErrorKind::WriteZero => continue,
            Err(_) => return None,
        }
    }
    None
}

pub(crate) async fn images(values: Vec<Option<String>>, preview: bool) -> Api<Vec<Option<String>>> {
    let permit = WORKERS.acquire().await.map_err(|_| INTERNAL)?;
    tokio::task::spawn_blocking(move || {
        let _permit = permit;
        values
            .into_iter()
            .map(|value| {
                let image = value.as_deref().and_then(|v| convert(v, preview));
                if image.is_none() && !preview {
                    Err(STALE)
                } else {
                    Ok(image)
                }
            })
            .collect()
    })
    .await
    .map_err(|_| INTERNAL)?
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::ImageFormat;

    #[test]
    fn no_sniffing_or_source_passthrough() {
        for (mime, format) in [
            ("png", ImageFormat::Png),
            ("jpeg", ImageFormat::Jpeg),
            ("webp", ImageFormat::WebP),
        ] {
            let mut buf = Cursor::new(Vec::new());
            DynamicImage::new_rgb8(16, 8)
                .write_to(&mut buf, format)
                .unwrap();
            let data = STANDARD.encode(buf.into_inner());
            for preview in [true, false] {
                for declared in ["png", "jpeg", "webp"] {
                    let value = convert(&format!("data:image/{declared};base64,{data}"), preview);
                    assert_eq!(value.is_some(), declared == mime);
                    if let Some(value) = value {
                        assert!(value.starts_with("data:image/jpeg;base64,/9j/"));
                    }
                    assert!(
                        convert(
                            &format!("data:image/{declared};base64,SUkqAAgAAAAAAA=="),
                            preview
                        )
                        .is_none()
                    );
                }
            }
        }
    }

    #[tokio::test]
    async fn invalid_images_preserve_history_slots_and_abort_upload() {
        let values = vec![
            None,
            Some("file:///never".into()),
            Some("https://invalid.invalid".into()),
        ];
        assert_eq!(
            images(values.clone(), true).await.unwrap(),
            vec![None, None, None]
        );
        assert!(images(values, false).await.is_err());
    }
}
