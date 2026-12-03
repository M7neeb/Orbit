// No console window next to the app on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use std::sync::Arc;
use std::time::{Duration, Instant};

use backend::{Backend, Paths, PORT};
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

fn show_error(app: &tauri::AppHandle, text: &str) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.eval(&format!("window.orbitStartFailed({})", serde_json::to_string(text).unwrap_or_default()));
    }
}

fn open_dashboard(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        if let Ok(url) = format!("http://127.0.0.1:{PORT}/").parse() {
            let _ = window.navigate(url);
        }
    }
}

fn main() {
    let app = tauri::Builder::default()
        .setup(|app| {
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("ORBIT")
                .inner_size(1280.0, 860.0)
                .min_inner_size(380.0, 600.0)
                .build()?;

            let install = app.path().resource_dir()?;
            let backend = Arc::new(Backend::new(Paths::find(&install)));
            app.manage(backend.clone());

            if backend::is_up() {
                // Already running, e.g. still started from Start_ORBIT.bat: use that one.
                open_dashboard(app.handle());
                return Ok(());
            }
            let handle = app.handle().clone();
            let runner = backend.clone();
            std::thread::spawn(move || {
                if let Some(error) = runner.supervise() {
                    show_error(&handle, &error);
                }
            });
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(180);
                while Instant::now() < deadline {
                    if backend::is_up() {
                        open_dashboard(&handle);
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(500));
                }
                let tail = handle.state::<Arc<Backend>>().log_tail();
                show_error(&handle, &format!("ORBIT antwortet nach drei Minuten noch nicht.\n\n{tail}"));
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("ORBIT could not start");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            handle.state::<Arc<Backend>>().stop();
        }
    });
}
