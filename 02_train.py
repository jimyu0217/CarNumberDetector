"""
02_train.py
訓練台灣車牌偵測與字元辨識模型（YOLOv8）

支援 CPU 與 GPU 訓練，可透過命令列參數覆蓋預設值：
  python 02_train.py --device 0 --batch 16 --imgsz 640 --epochs 50
"""

import sys
import random
import shutil
import argparse
from pathlib import Path

import yaml
from ultralytics import YOLO


# ============================================================
#  訓練參數預設值
# ============================================================

CONFIG = {
    # --- 模型相關 ---
    "base_model": "yolov8n.pt",    # nano 模型
                                    # 可選: yolov8s/m/l/x.pt, yolo11n/s/m/l/x.pt

    # --- 訓練參數 ---
    "epochs": 50,                   # 最大訓練輪數（搭配 early stopping）
    "patience": 15,                 # early stopping: 連續 N 輪沒改善就停止
    "batch": 4,                     # 每批次圖片數
    "imgsz": 480,                   # 輸入圖片尺寸
    "device": "cpu",                # 訓練裝置: "cpu" 或 "0" (GPU)

    # --- 優化器 ---
    "optimizer": "AdamW",
    "lr0": 0.001,                   # 初始學習率
    "weight_decay": 0.0005,

    # --- 資料增強（適度即可）---
    "hsv_h": 0.015,
    "hsv_s": 0.5,
    "hsv_v": 0.3,
    "degrees": 5.0,                 # 輕微旋轉
    "translate": 0.1,
    "scale": 0.3,
    "flipud": 0.0,                  # 車牌不需上下翻轉
    "fliplr": 0.5,                  # 左右翻轉
    "mosaic": 0.8,

    # --- 其他 ---
    "workers": 2,                   # 資料載入執行緒
    "amp": False,                   # 混合精度（GPU 時自動開啟）
    "verbose": True,
    "save_period": 10,              # 每 10 epoch 存一次 checkpoint
}


def build_config():
    """解析命令列參數，回傳合併後的 config dict（不修改全域 CONFIG）"""
    parser = argparse.ArgumentParser(description="訓練台灣車牌辨識模型")
    parser.add_argument("--device", type=str, help="訓練裝置: cpu 或 0,1,... (GPU)")
    parser.add_argument("--batch", type=int, help="Batch size")
    parser.add_argument("--epochs", type=int, help="最大訓練輪數")
    parser.add_argument("--imgsz", type=int, help="輸入圖片尺寸")
    parser.add_argument("--patience", type=int, help="Early stopping patience")
    parser.add_argument("--lr0", type=float, help="初始學習率")
    parser.add_argument("--base-model", type=str, help="基礎模型 (yolov8n.pt / yolov8s.pt)")
    parser.add_argument("--stage", type=str, default="all",
                        choices=["all", "plate", "char"],
                        help="訓練階段: all=依序兩個模型, plate=僅車牌偵測, char=僅字元辨識")
    args = parser.parse_args()

    config = dict(CONFIG)

    if args.device is not None:
        config["device"] = args.device
        # GPU 時自動調整參數
        if args.device != "cpu":
            config["amp"] = True
            if args.batch is None:
                config["batch"] = 16
            if args.imgsz is None:
                config["imgsz"] = 640
            config["workers"] = 4
    if args.batch is not None:
        config["batch"] = args.batch
    if args.epochs is not None:
        config["epochs"] = args.epochs
    if args.imgsz is not None:
        config["imgsz"] = args.imgsz
    if args.patience is not None:
        config["patience"] = args.patience
    if args.lr0 is not None:
        config["lr0"] = args.lr0
    if args.base_model is not None:
        config["base_model"] = args.base_model

    config["stage"] = args.stage
    return config


def ensure_val_split(data_yaml: Path, val_ratio: float = 0.2):
    """若驗證集不存在或為空，自動從訓練集拆分一部分作為驗證集"""
    with open(data_yaml, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    train_rel = data.get("train")
    val_rel = data.get("val")
    if not train_rel or not val_rel:
        return

    # Roboflow 的 data.yaml 路徑格式為 "../train/images"，
    # 實際目錄結構是 data.yaml 同層的 train/images，
    # 因此去掉開頭的 "../" 再相對於 yaml 所在目錄解析
    yaml_dir = data_yaml.parent
    train_images_dir = (yaml_dir / Path(train_rel).relative_to("..")).resolve()
    val_images_dir = (yaml_dir / Path(val_rel).relative_to("..")).resolve()

    # 驗證集已存在且有圖片 → 不做任何事
    if val_images_dir.exists() and any(val_images_dir.iterdir()):
        return

    # 列出訓練集所有圖片
    img_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    all_images = sorted(
        p for p in train_images_dir.iterdir()
        if p.suffix.lower() in img_extensions
    )
    if not all_images:
        return

    # 固定 seed 確保可重複
    random.seed(42)
    random.shuffle(all_images)
    split_idx = int(len(all_images) * val_ratio)
    val_images = all_images[:split_idx]

    # 建立 valid 目錄
    val_images_dir.mkdir(parents=True, exist_ok=True)
    train_labels_dir = train_images_dir.parent / "labels"
    val_labels_dir = val_images_dir.parent / "labels"
    val_labels_dir.mkdir(parents=True, exist_ok=True)

    # 移動檔案
    for img_path in val_images:
        shutil.move(str(img_path), str(val_images_dir / img_path.name))
        label_path = train_labels_dir / (img_path.stem + ".txt")
        if label_path.exists():
            shutil.move(str(label_path), str(val_labels_dir / label_path.name))

    print(f"[INFO] 已自動從訓練集拆分 {len(val_images)} 張圖片作為驗證集")


def check_dataset(data_yaml: Path, name: str) -> bool:
    """檢查資料集是否存在"""
    if not data_yaml.exists():
        print(f"\n[ERROR] 找不到{name}資料集: {data_yaml}")
        print(f"   請先執行: python 01_download_dataset.py")
        return False

    print(f"[OK] 找到{name}資料集: {data_yaml}")
    return True


def train_model(data_yaml: Path, project_dir: Path, model_name: str, config: dict):
    """訓練單一模型"""

    print(f"\n{'=' * 60}")
    print(f"  開始訓練: {model_name}")
    print(f"  資料集:   {data_yaml}")
    print(f"  輸出目錄: {project_dir}")
    print(f"  裝置:     {config['device']}")
    print(f"  模型:     {config['base_model']}")
    print(f"  Epochs:   {config['epochs']} (early stopping patience={config['patience']})")
    print(f"  Batch:    {config['batch']}")
    print(f"  圖片尺寸: {config['imgsz']}px")
    print(f"{'=' * 60}\n")

    # 檢查是否有之前中斷的訓練可以繼續
    last_pt = project_dir / "weights" / "last.pt"
    if last_pt.exists():
        print(f"[RESUME] 偵測到之前的訓練進度: {last_pt}")
        print(f"   將從中斷點繼續訓練...\n")
        model = YOLO(str(last_pt))
        results = model.train(resume=True)
    else:
        model = YOLO(config["base_model"])
        results = model.train(
            data=str(data_yaml),
            epochs=config["epochs"],
            patience=config["patience"],
            batch=config["batch"],
            imgsz=config["imgsz"],
            device=config["device"],
            optimizer=config["optimizer"],
            lr0=config["lr0"],
            weight_decay=config["weight_decay"],
            hsv_h=config["hsv_h"],
            hsv_s=config["hsv_s"],
            hsv_v=config["hsv_v"],
            degrees=config["degrees"],
            translate=config["translate"],
            scale=config["scale"],
            flipud=config["flipud"],
            fliplr=config["fliplr"],
            mosaic=config["mosaic"],
            workers=config["workers"],
            amp=config["amp"],
            verbose=config["verbose"],
            save_period=config["save_period"],
            project=str(project_dir.parent),
            name=project_dir.name,
            exist_ok=True,
        )

    # 顯示訓練結果
    best_pt = project_dir / "weights" / "best.pt"
    if best_pt.exists():
        print(f"\n[OK] 訓練完成! 最佳模型: {best_pt}")
        print(f"   訓練結果圖表: {project_dir / 'results.png'}")
    else:
        print(f"\n[WARN] 訓練可能未正常完成，請檢查 {project_dir} 目錄")

    return results


def main():
    config = build_config()

    base_dir = Path(__file__).parent
    dataset_dir = base_dir / "datasets"
    model_dir = base_dir / "models"
    model_dir.mkdir(exist_ok=True)

    # ===== 檢查資料集 =====
    plate_yaml = dataset_dir / "plate_detection" / "data.yaml"
    char_yaml = dataset_dir / "char_recognition" / "data.yaml"

    has_plate = check_dataset(plate_yaml, "車牌偵測")
    has_char = check_dataset(char_yaml, "字元辨識")

    if not has_plate and not has_char:
        print("\n[ERROR] 沒有找到任何資料集，請先執行 01_download_dataset.py")
        sys.exit(1)

    # ===== 確保驗證集存在 =====
    if has_plate:
        ensure_val_split(plate_yaml)
    if has_char:
        ensure_val_split(char_yaml)

    stage = config.get("stage", "all")

    # ===== 訓練車牌偵測模型 =====
    plate_ok = True
    if stage in ("all", "plate"):
        if has_plate:
            print("\n" + "=" * 60)
            print("  第一階段：訓練車牌偵測模型")
            print("=" * 60)
            try:
                train_model(
                    data_yaml=plate_yaml,
                    project_dir=model_dir / "plate_detector",
                    model_name="台灣車牌偵測器",
                    config=config,
                )
            except Exception as e:
                print(f"\n[ERROR] 車牌偵測模型訓練失敗: {e}")
                plate_ok = False
        else:
            print("\n[SKIP] 跳過車牌偵測模型訓練（資料集不存在）")

    # ===== 訓練字元辨識模型 =====
    char_ok = True
    if stage in ("all", "char"):
        if has_char:
            print("\n" + "=" * 60)
            print("  第二階段：訓練字元辨識模型")
            print("=" * 60)
            try:
                train_model(
                    data_yaml=char_yaml,
                    project_dir=model_dir / "char_recognizer",
                    model_name="車牌字元辨識器",
                    config=config,
                )
            except Exception as e:
                print(f"\n[ERROR] 字元辨識模型訓練失敗: {e}")
                char_ok = False
        else:
            print("\n[SKIP] 跳過字元辨識模型訓練（資料集不存在）")

    # ===== 完成 =====
    print("\n" + "=" * 60)
    print("  所有模型訓練完成!")
    print("=" * 60)
    print()
    print("模型權重位置：")
    if has_plate:
        print(f"  車牌偵測: {model_dir / 'plate_detector' / 'weights' / 'best.pt'}")
    if has_char:
        print(f"  字元辨識: {model_dir / 'char_recognizer' / 'weights' / 'best.pt'}")
    print()
    print("下一步：執行 python 03_predict.py --image 你的圖片.jpg")
    print()


if __name__ == "__main__":
    main()
