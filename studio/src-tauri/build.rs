fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        // Tauri embeds the Dock icon into the development binary at compile time.
        for path in ["tauri.macos.conf.json", "icons/macos/icon.icns", "icons/macos/legacy.png"] {
            println!("cargo:rerun-if-changed={path}");
        }
    }
    tauri_build::build()
}
