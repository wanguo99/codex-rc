// Reject DOS devices even with an extension, case changes or superscript digits.
pub(super) fn ordinary(name: &str) -> bool {
    if name.is_empty()
        || name.ends_with([' ', '.'])
        || name.chars().any(|c| c < ' ' || r#"<>:"/\|?*"#.contains(c))
    {
        return false;
    }
    let stem = name
        .split('.')
        .next()
        .unwrap_or("")
        .trim_end_matches(' ')
        .to_ascii_uppercase();
    if matches!(
        stem.as_str(),
        "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$"
    ) {
        return false;
    }
    !stem
        .strip_prefix("COM")
        .or_else(|| stem.strip_prefix("LPT"))
        .is_some_and(|suffix| {
            matches!(
                suffix,
                "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"
            )
        })
}

#[test]
fn rejects_device_names_streams_and_ambiguous_components() {
    for name in [
        "", ".", "..", "state.", "config ", "AUX", "nUl.txt", "PrN .log", "com1", "LPT².x",
        "conin$", "a:b", "a?b", "x\\y", "a\x01",
    ] {
        assert!(!ordinary(name), "{name}");
    }
    for name in [".marker", "COM10", "lpt", "config.toml", "状态"] {
        assert!(ordinary(name), "{name}");
    }
}
