#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use std::process::{Child, Command};
use std::sync::Mutex;

fn main() {
    // Launch the bundled Python backend (externalBin sits next to the app executable).
    let child: Mutex<Option<Child>> = Mutex::new(None);
    if let Ok(exe) = std::env::current_exe() {
        let p = exe.with_file_name(if cfg!(windows) { "apex-backend.exe" } else { "apex-backend" });
        if p.exists() { *child.lock().unwrap() = Command::new(p).spawn().ok(); }
    }
    let app = tauri::Builder::default()
        .build(tauri::generate_context!())
        .expect("error building APEX EDA");
    app.run(move |_h, e| {
        if let tauri::RunEvent::Exit = e {
            if let Some(mut c) = child.lock().unwrap().take() { let _ = c.kill(); }
        }
    });
}
