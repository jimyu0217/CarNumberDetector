# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概述

台灣車牌辨識系統，使用 YOLO 兩階段流程：車牌偵測 → 字元辨識。基於 Roboflow Universe 資料集，支援 CPU 與 GPU 訓練及推論。提供 PySide6 GUI 與 CLI 兩種操作介面。

## 常用指令

```bash
# 安裝依賴
pip install -r requirements.txt

# 啟動 GUI
python main.py

# 下載資料集（需先設定環境變數 ROBOFLOW_API_KEY）
python 01_download_dataset.py

# 訓練模型（可加 --device 0 使用 GPU）
python 02_train.py
python 02_train.py --device 0 --batch 16 --imgsz 640 --epochs 50
python 02_train.py --base-model yolo11s.pt --device 0

# 推論
python 03_predict.py --image path/to/image.jpg
python 03_predict.py --image path/to/folder/
python 03_predict.py --video path/to/video.mp4
python 03_predict.py --image photo.jpg --conf 0.5 --save
```

## 架構

四支檔案組成完整系統：

- **01_download_dataset.py** — 從 Roboflow 下載兩組資料集（車牌偵測 TLPRR v7 + 字元辨識 v1），存入 `datasets/`
- **02_train.py** — 分別訓練車牌偵測與字元辨識兩個模型，輸出至 `models/`。支援中斷後自動 resume（偵測 `last.pt`）。訓練參數集中在頂部 `CONFIG` dict。支援 YOLOv8（n/s/m/l/x）與 YOLO11（n/s/m/l/x）共 10 種基礎模型
- **03_predict.py** — `LicensePlateRecognizer` 類別封裝兩階段推論：先用車牌偵測模型定位 bounding box，裁切加 5% padding 後送入字元辨識模型，依字元 X 座標排序組成車牌號碼。支援圖片、資料夾、影片輸入
- **main.py** — PySide6 GUI 應用程式，整合三個功能頁籤：資料集下載（API Key 加密儲存）、模型訓練（即時進度、圖表顯示）、車牌辨識（選圖辨識、結果標註）。設定以 TinyDB 持久化於 `settings.json`

## 關鍵路徑

- 資料集：`datasets/plate_detection/data.yaml`、`datasets/char_recognition/data.yaml`
- 模型權重：`models/plate_detector/weights/best.pt`、`models/char_recognizer/weights/best.pt`
- 推論結果：`results/`
- GUI 設定：`settings.json`（TinyDB，含加密 API Key）

## 技術細節

- 純 Python，主要依賴：ultralytics（YOLOv8/YOLO11）、roboflow、opencv-python、PySide6、TinyDB、cryptography
- 預設 CPU 推論，`--device` 可切換至 GPU
- 影片處理以每秒約 5 幀的頻率抽幀辨識以加速
- GUI 模組延遲載入 `03_predict`，啟動時不載入 ultralytics 以加速開啟
- GUI 設定統一在視窗關閉時寫入，避免頻繁 I/O
