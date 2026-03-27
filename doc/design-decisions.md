# 關鍵設計決策

## MVC 與執行緒架構

- **MVC 分離**：View 不直接操作資料，一律透過 Signal 通知 Controller
- **雙執行緒偵測架構**：CameraController（QThread）持續擷取幀 → AppController 主執行緒用快取結果立即畫框 emit → FaceDetectionWorker（QThread）非同步偵測/辨識，結果透過 Signal 回傳更新快取

## 效能優化

- **辨識模式跳幀**：Worker 每幀更新偵測位置（框追蹤），每 `RECOGNITION_FRAME_SKIP`（預設 3）幀才做編碼+比對（辨識）
- **View 幀率節流**：`update_frame()` 以 `time.monotonic()` 節流至 ~15fps（`VIEW_FRAME_INTERVAL`），減少 QImage 轉換開銷
- **Worker 縮放加速**：DetectionWorker 將幀縮小 50%（`_DETECTION_SCALE = 0.5`）後偵測，座標反算回原始尺寸

## 人臉擷取與儲存

- **多幀連續擷取**：設定模式緩衝最近 `BURST_CAPTURE_BUFFER`（15）幀，擷取時從緩衝批量收集多樣性 encoding（cosine distance > `BURST_MIN_DIVERSITY`）
- **人臉編碼儲存**：128 維 float array → `list[float]` 序列化存入 TinyDB JSON
- **Profile 縮圖**：裁切人臉（含 20% margin）→ 縮放至 100x100 → JPEG → base64 字串存入 JSON
- **同名追加**：擷取時若已有同名 Profile，追加 encoding 而非新建（透過 `get_profile_by_name` 查詢）

## UI 呈現

- **人臉框顏色**：設定模式金黃色 `(0,215,255)`、辨識匹配綠色 `(0,255,0)`、未知紅色 `(0,0,255)`

## 設定與啟動

- **設定持久化**：TinyDB `_settings` table 儲存 key-value，啟動時 `_init_settings()` 載入，套用/重設共用 `_apply_settings_to_components()`
- **模型啟動驗證**：`AppController.__init__` 呼叫 `FaceController.validate_models()` 檢查 ONNX 模型檔案，缺失時透過 `camera_error` Signal 友善提示
- **資料庫路徑回退**：`config.py` 的 `_resolve_db_path()` 主路徑不可寫時回退到 `~/.faceid/data`

## 引擎模組化

- **引擎模組化**：`face_controller.py` 持有 `OpenCVEngine` 實例，偵測/編碼方法委派給引擎；通用邏輯（比對、繪製、縮圖）留在 `face_controller.py`。替換引擎只需：換 `engine_xxx.py` + 改一行 import + 升版 `ENCODING_VERSION`

## 錯誤處理

- `main.py` 使用 try/except/finally 包覆整個應用生命週期，崩潰時顯示 QMessageBox 並記錄至 log
- `controller.cleanup()` 在 finally 區塊中保證執行（釋放攝影機、關閉資料庫、停止 Worker）
- Camera index < 0 在 View 層過濾（`_on_camera_changed` 檢查）且 Controller 層再次檢查
- `start_capture()` 呼叫前先 `stop_capture()` 確保前一次擷取正確關閉
- `capture_face()` 逐步驗證：影像存在 → 姓名非空 → 偵測到人臉 → 編碼成功
- `_create_thumbnail_base64()` 檢查 `cv2.imencode` 回傳值，失敗時回傳空字串
- `_parse_resolution()` 解析失敗時 fallback 到預設解析度

## Logging

- 使用 Python `logging` 模組，`main.py` 中 `_setup_logging()` 初始化
- 輸出至 console + `faceid.log` 檔案（UTF-8）
- 各 Controller 及 DatabaseManager 皆透過 `logger = logging.getLogger(__name__)` 記錄關鍵操作
