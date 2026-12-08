#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::Manager;
use tauri_plugin_shell::{
    process::{CommandEvent, CommandChild},
    ShellExt,
};

struct BackendProcess(Mutex<Option<CommandChild>>);

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            let (mut receiver, child) = app
                .shell()
                .sidecar("apex-backend")?
                .set_process_group(true)
                .kill_on_drop(true)
                .spawn()?;

            app.manage(BackendProcess(Mutex::new(Some(child))));

            tauri::async_runtime::spawn(async move {
                while let Some(event) = receiver.recv().await {
                    match event {
                        CommandEvent::Stdout(line) =>
                            println!("[APEX Backend] {}", String::from_utf8_lossy(&line)),
                        CommandEvent::Stderr(line) =>
                            eprintln!("[APEX Backend] {}", String::from_utf8_lossy(&line)),
                        CommandEvent::Error(error) =>
                            eprintln!("[APEX Backend Error] {error}"),
                        CommandEvent::Terminated(payload) =>
                            eprintln!("[APEX Backend] Terminated: {:?}", payload.code),
                        _ => {}
                    }
                }
            });

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Failed to initialize APEX EDA");

    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            let state = handle.state::<BackendProcess>();
            let child = {
                let mut guard = state.0.lock().unwrap();
                guard.take()
            };
            if let Some(child) = child {
                let _ = child.kill();
            }
        }
    });
}
