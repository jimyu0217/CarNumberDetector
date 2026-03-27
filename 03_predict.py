"""
03_predict.py
台灣車牌辨識推論腳本

兩階段流程：
  1. 車牌偵測模型 → 找出圖片中車牌的位置（bounding box）
  2. 字元辨識模型 → 裁切車牌區域，辨識個別字元
  3. 依字元 X 座標排序 → 組合出完整車牌號碼

用法：
  python 03_predict.py --image car_photo.jpg
  python 03_predict.py --image ./test_images/
  python 03_predict.py --video dashcam.mp4
  python 03_predict.py --image car.jpg --conf 0.5 --save
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO


# ============================================================
#  預設路徑
# ============================================================

DEFAULT_PLATE_MODEL = "models/plate_detector/weights/best.pt"
DEFAULT_CHAR_MODEL = "models/char_recognizer/weights/best.pt"
OUTPUT_DIR = "results"


class LicensePlateRecognizer:
    """台灣車牌辨識器（兩階段：偵測 + 字元辨識）"""

    def __init__(self, plate_model_path: str, char_model_path: str,
                 conf: float = 0.4, device: str = "cpu"):
        """
        Args:
            plate_model_path: 車牌偵測模型路徑 (.pt)
            char_model_path:  字元辨識模型路徑 (.pt)
            conf:             信心度閾值
            device:           推論裝置 ("cpu" 或 "0" for GPU)
        """
        print(f"載入車牌偵測模型: {plate_model_path}")
        self.plate_model = YOLO(plate_model_path)

        print(f"載入字元辨識模型: {char_model_path}")
        self.char_model = YOLO(char_model_path)

        self.conf = conf
        self.device = device
        print(f"推論裝置: {device}, 信心度閾值: {conf}\n")

    def detect_plates(self, image: np.ndarray) -> list:
        """
        偵測圖片中的車牌位置

        Returns:
            list of dict: [{x1, y1, x2, y2, confidence}, ...]
        """
        results = self.plate_model.predict(
            image, conf=self.conf, device=self.device, verbose=False
        )

        plates = []
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                plates.append({
                    "x1": int(x1), "y1": int(y1),
                    "x2": int(x2), "y2": int(y2),
                    "confidence": float(box.conf[0])
                })

        return plates

    def recognize_chars(self, plate_image: np.ndarray) -> str:
        """
        辨識裁切後車牌圖片中的字元，依 X 座標排序組合

        Returns:
            str: 完整車牌號碼（如 "ABC-1234"）
        """
        results = self.char_model.predict(
            plate_image, conf=self.conf, device=self.device, verbose=False
        )

        chars = []
        for r in results:
            for box in r.boxes:
                x_center = float(box.xywh[0][0])  # X 中心座標
                class_id = int(box.cls[0])
                class_name = self.char_model.names[class_id]
                confidence = float(box.conf[0])
                chars.append({
                    "char": class_name,
                    "x": x_center,
                    "confidence": confidence
                })

        # 依 X 座標排序，從左到右組合車牌號碼
        chars.sort(key=lambda c: c["x"])
        plate_number = "".join([c["char"] for c in chars])

        return plate_number

    def process_image(self, image: np.ndarray) -> list:
        """
        完整的車牌辨識流程（偵測 + 字元辨識）

        Returns:
            list of dict: [{plate_number, bbox, plate_conf, chars}, ...]
        """
        plates = self.detect_plates(image)
        results = []

        for plate in plates:
            # 裁切車牌區域（加一點 padding 提高辨識率）
            h, w = image.shape[:2]
            pad_x = int((plate["x2"] - plate["x1"]) * 0.05)
            pad_y = int((plate["y2"] - plate["y1"]) * 0.05)

            x1 = max(0, plate["x1"] - pad_x)
            y1 = max(0, plate["y1"] - pad_y)
            x2 = min(w, plate["x2"] + pad_x)
            y2 = min(h, plate["y2"] + pad_y)

            plate_crop = image[y1:y2, x1:x2]

            # 確保裁切的圖片有足夠大小
            if plate_crop.shape[0] < 10 or plate_crop.shape[1] < 10:
                continue

            # 辨識字元
            plate_number = self.recognize_chars(plate_crop)

            results.append({
                "plate_number": plate_number,
                "bbox": (plate["x1"], plate["y1"], plate["x2"], plate["y2"]),
                "confidence": plate["confidence"],
            })

        return results

    def draw_results(self, image: np.ndarray, results: list) -> np.ndarray:
        """在圖片上繪製辨識結果"""
        output = image.copy()

        for r in results:
            x1, y1, x2, y2 = r["bbox"]

            # 繪製車牌框
            cv2.rectangle(output, (x1, y1), (x2, y2), (0, 255, 0), 2)

            # 繪製車牌號碼文字
            label = f"{r['plate_number']} ({r['confidence']:.0%})"

            # 文字背景
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
            cv2.rectangle(output, (x1, y1 - th - 12), (x1 + tw + 8, y1), (0, 255, 0), -1)
            cv2.putText(output, label, (x1 + 4, y1 - 6),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)

        return output


def process_single_image(recognizer: LicensePlateRecognizer,
                         image_path: str, save: bool, output_dir: Path):
    """處理單張圖片"""
    print(f"📷 處理圖片: {image_path}")
    image = cv2.imread(image_path)

    if image is None:
        print(f"   ❌ 無法讀取圖片: {image_path}")
        return

    results = recognizer.process_image(image)

    if not results:
        print("   ⚠️  未偵測到車牌")
        return

    for r in results:
        print(f"   🚗 車牌號碼: {r['plate_number']}  "
              f"(信心度: {r['confidence']:.0%})")

    if save:
        output_img = recognizer.draw_results(image, results)
        out_path = output_dir / f"result_{Path(image_path).name}"
        cv2.imwrite(str(out_path), output_img)
        print(f"   💾 結果已儲存: {out_path}")


def process_video(recognizer: LicensePlateRecognizer,
                  video_path: str, save: bool, output_dir: Path):
    """處理影片"""
    print(f"🎥 處理影片: {video_path}")
    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        print(f"   ❌ 無法開啟影片: {video_path}")
        return

    fps = int(cap.get(cv2.CAP_PROP_FPS))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    writer = None
    if save:
        out_path = output_dir / f"result_{Path(video_path).name}"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_path), fourcc, fps, (width, height))
        print(f"   💾 結果將儲存到: {out_path}")

    frame_idx = 0
    all_plates = set()

    # 每隔幾幀處理一次（加速）
    process_every_n = max(1, fps // 5)  # 每秒處理約 5 幀

    print(f"   影片資訊: {width}x{height}, {fps}fps, {total_frames} 幀")
    print(f"   處理頻率: 每 {process_every_n} 幀處理一次\n")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_idx += 1

        if frame_idx % process_every_n == 0:
            results = recognizer.process_image(frame)

            for r in results:
                plate = r["plate_number"]
                if plate and plate not in all_plates:
                    all_plates.add(plate)
                    print(f"   [幀 {frame_idx:>6d}/{total_frames}] "
                          f"🚗 新車牌: {plate} ({r['confidence']:.0%})")

            if save and writer:
                output_frame = recognizer.draw_results(frame, results)
                writer.write(output_frame)
        elif save and writer:
            writer.write(frame)

        # 進度條
        if frame_idx % (fps * 10) == 0:
            progress = frame_idx / total_frames * 100
            print(f"   進度: {progress:.1f}% ({frame_idx}/{total_frames})")

    cap.release()
    if writer:
        writer.release()

    print(f"\n   ✅ 影片處理完成")
    print(f"   偵測到的車牌: {all_plates if all_plates else '無'}")


def main():
    parser = argparse.ArgumentParser(
        description="台灣車牌辨識系統",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
範例用法：
  python 03_predict.py --image car_photo.jpg
  python 03_predict.py --image ./test_images/
  python 03_predict.py --video dashcam.mp4
  python 03_predict.py --image car.jpg --conf 0.5 --save
        """
    )

    # 輸入來源（二選一）
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--image", type=str,
                       help="輸入圖片路徑（或資料夾路徑）")
    group.add_argument("--video", type=str,
                       help="輸入影片路徑")

    # 模型路徑
    parser.add_argument("--plate-model", type=str, default=DEFAULT_PLATE_MODEL,
                        help=f"車牌偵測模型路徑 (預設: {DEFAULT_PLATE_MODEL})")
    parser.add_argument("--char-model", type=str, default=DEFAULT_CHAR_MODEL,
                        help=f"字元辨識模型路徑 (預設: {DEFAULT_CHAR_MODEL})")

    # 推論參數
    parser.add_argument("--conf", type=float, default=0.4,
                        help="信心度閾值 (預設: 0.4)")
    parser.add_argument("--device", type=str, default="cpu",
                        help="推論裝置 (預設: cpu)")
    parser.add_argument("--save", action="store_true",
                        help="儲存標註後的結果圖片/影片")

    args = parser.parse_args()

    # 檢查模型檔案
    base_dir = Path(__file__).parent

    plate_path = base_dir / args.plate_model
    char_path = base_dir / args.char_model

    if not plate_path.exists():
        print(f"❌ 找不到車牌偵測模型: {plate_path}")
        print(f"   請先執行 02_train.py 訓練模型")
        sys.exit(1)

    if not char_path.exists():
        print(f"❌ 找不到字元辨識模型: {char_path}")
        print(f"   請先執行 02_train.py 訓練模型")
        sys.exit(1)

    # 建立輸出目錄
    output_dir = base_dir / OUTPUT_DIR
    output_dir.mkdir(exist_ok=True)

    # 初始化辨識器
    recognizer = LicensePlateRecognizer(
        plate_model_path=str(plate_path),
        char_model_path=str(char_path),
        conf=args.conf,
        device=args.device,
    )

    # 處理圖片
    if args.image:
        image_path = Path(args.image)

        if image_path.is_dir():
            # 處理資料夾中所有圖片
            extensions = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
            image_files = sorted(
                [f for f in image_path.iterdir()
                 if f.suffix.lower() in extensions]
            )
            print(f"📁 找到 {len(image_files)} 張圖片\n")

            for img_file in image_files:
                process_single_image(recognizer, str(img_file),
                                     args.save, output_dir)
                print()
        else:
            process_single_image(recognizer, str(image_path),
                                 args.save, output_dir)

    # 處理影片
    elif args.video:
        process_video(recognizer, args.video, args.save, output_dir)

    print("\n🏁 完成！")


if __name__ == "__main__":
    main()
