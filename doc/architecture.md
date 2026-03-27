# 架構（MVC）

## 檔案結構

```
main.py                          # 進入點：初始化 App、Controller、View 並連接 Signal
├── controller/
│   ├── app_controller.py        # 中央協調器（QObject），路由所有 Signal
│   ├── camera_controller.py     # QThread 背景攝影機擷取
│   ├── face_controller.py       # 通用邏輯：比對、繪製、縮圖（無 Qt 依賴），委派引擎偵測/編碼
│   ├── engine_opencv.py         # 引擎模組：YuNet 偵測、SFace 編碼、模型驗證
│   └── detection_worker.py      # QThread 背景偵測/辨識 worker（latest-wins 佇列）
├── view/
│   ├── main_window.py           # 主視窗（Tab 切換 + Camera Toolbar + Statusbar）
│   ├── config_view.py           # 設定模式 UI（預覽 + 擷取 + Profile 列表 + 進度條）
│   ├── recognition_view.py      # 辨識模式 UI（預覽 + 狀態指示燈）
│   └── settings_view.py         # 參數設定 UI（閾值 Slider + 攝影機參數 + 擷取數）
├── model/
│   ├── database.py              # DatabaseManager：TinyDB CRUD + 設定持久化 + encoding 版本遷移
│   └── profile.py               # Profile dataclass（id, name, encodings, thumbnail, timestamps）
├── config.py                    # 全域常數（FPS、解析度等）+ resolve_path（供引擎模組使用）
├── models/
│   ├── face_detection_yunet_2023mar.onnx   # YuNet 人臉偵測模型
│   └── face_recognition_sface_2021dec.onnx # SFace 人臉辨識模型
├── tools/
│   └── db_manager.py            # 獨立資料庫管理 GUI（QTableWidget，直接讀寫 TinyDB）
├── tests/
│   ├── test_database.py         # DatabaseManager 單元測試（7 項）
│   ├── test_face_controller.py  # FaceController 單元測試（12 項）
│   ├── test_app_controller.py   # AppController 單元測試（19 項，mock 依賴）
│   └── test_camera.py           # 攝影機掃描 + OpenCV 預覽工具（非 pytest 測試）
├── build/
│   └── faceid.spec              # PyInstaller 打包 spec（含 ONNX 模型資料路徑）
└── data/
    └── faceid.json              # TinyDB 資料檔（執行時自動建立）
```

## Signal 流向

```
VIEW → CONTROLLER:
  MainWindow.mode_changed(str)          → AppController.set_mode
  MainWindow.camera_changed(int)        → AppController.start_camera
  ConfigView.capture_requested(str)     → AppController.capture_face
  ConfigView.delete_requested(str)      → AppController.delete_profile
  SettingsView.settings_applied(dict)   → AppController.apply_settings
  SettingsView.settings_reset()         → AppController.reset_settings

INTERNAL (背景執行緒 → 主執行緒):
  CameraController.frame_ready(ndarray) → AppController._on_frame
    → 用快取結果畫框 + FPS → emit config_frame_ready 或 recognition_frame_ready
    → submit_frame 給 Worker 非同步偵測

  FaceDetectionWorker:
    config_result_ready(list)           → AppController._on_config_result（更新位置）
    detection_result_ready(list)        → AppController._on_detection_result（辨識模式每幀位置）
    recognition_result_ready(list)      → AppController._on_recognition_result（每 N 幀辨識結果）

CONTROLLER → VIEW:
  AppController.config_frame_ready      → ConfigView.update_frame
  AppController.recognition_frame_ready → RecognitionView.update_frame
  AppController.person_identified       → RecognitionView.update_identified
  AppController.capture_success         → _on_capture_success（更新進度條 + 狀態列）
  AppController.capture_failed          → MainWindow.show_error
  AppController.profiles_updated        → ConfigView.update_profile_list
  AppController.camera_error            → MainWindow.show_error
```

`main.py` 負責連接所有 Signal/Slot，Controller 和 View 互不直接引用。
