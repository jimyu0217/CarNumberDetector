# 重要常數

## config.py（通用常數）

| 常數 | 值 | 說明 |
|------|-----|------|
| `ENCODING_VERSION` | 2 | 編碼版本（偵測舊版 dlib encodings 並觸發清除）|
| `RECOGNITION_FRAME_SKIP` | 3 | 辨識模式每 N 幀運算一次 |
| `RECOMMENDED_CAPTURES` | 5 | 建議每人擷取角度數 |
| `DEFAULT_CAMERA_INDEX` | 0 | 預設攝影機索引 |
| `CAMERA_FRAME_WIDTH/HEIGHT` | 640/480 | 攝影機解析度 |
| `CAMERA_FPS` | 30 | 攝影機幀率 |
| `THUMBNAIL_SIZE` | (100,100) | Profile 縮圖尺寸 |
| `VIEW_FRAME_INTERVAL` | 1/15 秒 | View 幀率節流間隔 |
| `BURST_CAPTURE_BUFFER` | 15 | 多幀連續擷取緩衝幀數 |
| `BURST_MIN_DIVERSITY` | 0.05 | encoding 間最小 cosine distance，低於此視為重複 |
| `FACE_BOX_THICKNESS` | 2 | 人臉框線粗細（像素）|
| `FACE_BOX_SHAPE` | "rectangle" | 人臉框形狀（"rectangle" 或 "circle"）|
| `FACE_LABEL_FONT_SCALE` | 0.6 | 名稱文字大小（cv2 font scale）|
| `FACE_LABEL_THICKNESS` | 2 | 名稱文字粗細（像素）|

## engine_opencv.py（引擎專屬常數）

| 常數 | 值 | 說明 |
|------|-----|------|
| `DEFAULT_THRESHOLD` | 0.363 | SFace cosine distance 閾值（越小越嚴格）|
| `ENCODING_DIM` | 128 | SFace 特徵維度 |
| `DETECTION_MODEL_PATH` | models/face_detection_yunet_2023mar.onnx | YuNet 偵測模型路徑 |
| `RECOGNITION_MODEL_PATH` | models/face_recognition_sface_2021dec.onnx | SFace 辨識模型路徑 |

## messages.py（訊息 ID 系統）

集中管理所有面向使用者的文字，支援繁中（zh-TW）/ 英文（en）語系切換（重啟生效）。

### ID 區間

| 區間 | 前綴 | 用途 |
|------|------|------|
| 1000-1999 | `E_` | 錯誤訊息 |
| 2000-2999 | `W_` | 警告訊息 |
| 3000-3999 | `C_` | 確認/提示對話框 |
| 4000-4999 | `I_` | 資訊（statusBar、狀態文字）|
| 5000-5999 | `T_` | 對話框標題 |
| 6000-6999 | `L_` | UI 標籤（按鈕、GroupBox、Tab 等）|

### API

| 函式 | 說明 |
|------|------|
| `msg(message_id, **kwargs)` | 取得當前語系的訊息文字，支援 `{name}` 等格式參數 |
| `set_language(lang)` | 設定語系（不存在則 fallback 到 zh-TW）|
| `get_language()` | 取得當前語系 |
| `get_available_languages()` | 取得所有可用語系列表 |

### 設定持久化

語系設定存於 TinyDB `settings` 表，key 為 `"language"`，預設值 `"zh-TW"`。變更後需重啟程式生效。
