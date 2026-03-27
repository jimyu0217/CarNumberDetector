# 台灣車牌辨識系統 — 本地訓練與部署指南

基於 Roboflow Universe 的台灣車牌資料集，使用 YOLOv8 在本地 CPU 環境訓練與部署。

## 系統需求

- Python 3.8+
- RAM 建議 8GB 以上
- 磁碟空間約 2~5GB（資料集 + 模型）
- 不需要 GPU（純 CPU 可訓練，但較慢）

## 快速開始

### 1. 安裝依賴

```bash
pip install -r requirements.txt
```

### 2. 設定 Roboflow API Key

到 https://app.roboflow.com/settings/keys 取得你的 API Key，然後：

```bash
# Linux / macOS
export ROBOFLOW_API_KEY="你的_API_KEY"

# Windows (CMD)
set ROBOFLOW_API_KEY=你的_API_KEY

# Windows (PowerShell)
$env:ROBOFLOW_API_KEY="你的_API_KEY"
```

### 3. 下載資料集

```bash
python 01_download_dataset.py
```

這會下載兩個資料集：
- **車牌偵測** (TLPRR) — 偵測圖片中車牌的位置
- **字元辨識** (Char Recognition) — 辨識車牌上的個別字元

### 4. 訓練模型

```bash
python 02_train.py
```

CPU 訓練預估時間：
- 車牌偵測模型：約 3~6 小時（依 CPU 效能）
- 字元辨識模型：約 2~4 小時

> 💡 如果訓練中斷，腳本支援自動從中斷點繼續（resume）

### 5. 執行車牌辨識

```bash
# 辨識單張圖片
python 03_predict.py --image path/to/car_photo.jpg

# 辨識整個資料夾
python 03_predict.py --image path/to/image_folder/

# 辨識影片
python 03_predict.py --video path/to/dashcam.mp4

# 調整信心閾值（預設 0.4）
python 03_predict.py --image photo.jpg --conf 0.5
```

## 專案結構

```
tw-plate-recognition/
├── README.md                  # 本文件
├── requirements.txt           # Python 依賴
├── 01_download_dataset.py     # 下載資料集
├── 02_train.py                # 訓練模型
├── 03_predict.py              # 推論（圖片/影片）
├── datasets/                  # 下載的資料集（自動建立）
│   ├── plate_detection/
│   └── char_recognition/
└── models/                    # 訓練好的模型（自動建立）
    ├── plate_detector/
    └── char_recognizer/
```

## CPU 訓練小提示

- 使用 `yolov8n`（nano）模型，參數最少、速度最快
- 圖片尺寸降為 480px 加速訓練
- batch size 設為 8，避免記憶體不足
- 訓練 50 epochs 搭配 early stopping（patience=15），避免浪費時間
- 如果想更快，可將 epochs 降到 30 先看效果

## 模型匯出（進階）

訓練完成後，可匯出為其他格式：

```python
from ultralytics import YOLO
model = YOLO("models/plate_detector/weights/best.pt")
model.export(format="onnx")      # 通用格式，推論速度快
model.export(format="openvino")  # Intel CPU 加速
model.export(format="ncnn")      # 手機端部署
```

## 資料來源

- 車牌偵測：https://universe.roboflow.com/jackresearch0/taiwan-license-plate-recognition-research-tlprr
- 字元辨識：https://universe.roboflow.com/jackresearch0/taiwan-license-plate-char-recognition-research
