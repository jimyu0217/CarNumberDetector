"""
main.py
台灣車牌辨識系統 — PySide6 GUI 應用程式

功能：
  1. 資料集下載（Roboflow API Key 設定、下載進度）
  2. 模型訓練（參數設定、即時進度、訓練圖表）
  3. 車牌辨識（選擇圖片、顯示辨識結果）
"""

import sys
import os
import subprocess
import re
import importlib
import importlib.metadata
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QTextEdit, QProgressBar, QFileDialog,
    QGroupBox, QFormLayout, QSpinBox, QDoubleSpinBox, QComboBox, QScrollArea,
    QSplitter, QMessageBox, QSizePolicy, QDialog, QDialogButtonBox,
    QTableWidget, QTableWidgetItem, QHeaderView,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap, QImage, QFont

import cv2
import numpy as np
from tinydb import TinyDB, where
from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).parent


# ============================================================
#  套件檢查
# ============================================================

# requirements.txt 套件名稱 → importlib.metadata 套件名稱的對應
_PACKAGE_NAME_MAP = {
    "opencv-python": "opencv-python",
    "pyside6": "PySide6",
    "pyyaml": "PyYAML",
}


def check_missing_packages():
    """讀取 requirements.txt，回傳尚未安裝的套件清單（含版本規格）"""
    req_path = BASE_DIR / "requirements.txt"
    if not req_path.exists():
        return []

    missing = []
    for line in req_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # 取出套件名稱（去掉版本規格）
        pkg_name = re.split(r"[><=!~]", line)[0].strip()
        dist_name = _PACKAGE_NAME_MAP.get(pkg_name.lower(), pkg_name)
        try:
            importlib.metadata.distribution(dist_name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(line)  # 保留版本規格以供 pip install
    return missing
DATASETS_DIR = BASE_DIR / "datasets"
MODELS_DIR = BASE_DIR / "models"
RESULTS_DIR = BASE_DIR / "results"

PLATE_MODEL_PATH = MODELS_DIR / "plate_detector" / "weights" / "best.pt"
CHAR_MODEL_PATH = MODELS_DIR / "char_recognizer" / "weights" / "best.pt"

DB_PATH = BASE_DIR / "settings.json"

# 03_predict.py 的 LicensePlateRecognizer 延遲載入（避免啟動時載入 ultralytics）


# ============================================================
#  Settings Manager (TinyDB + Fernet 加密)
# ============================================================

class SettingsManager:
    """使用 TinyDB 儲存設定，API Key 以 Fernet 加密"""

    def __init__(self, db_path):
        self._db = TinyDB(str(db_path), indent=2, ensure_ascii=False)
        self._settings = self._db.table("settings")
        self._secrets = self._db.table("secrets")
        self._fernet = self._init_fernet()

    def _init_fernet(self):
        """取得或建立加密金鑰"""
        record = self._secrets.get(where("key") == "_fernet_key")
        if record:
            fernet_key = record["value"].encode()
        else:
            fernet_key = Fernet.generate_key()
            self._secrets.upsert(
                {"key": "_fernet_key", "value": fernet_key.decode()},
                where("key") == "_fernet_key",
            )
        return Fernet(fernet_key)

    # --- 一般設定 ---

    def get(self, key, default=None):
        record = self._settings.get(where("key") == key)
        return record["value"] if record else default

    def set(self, key, value):
        self._settings.upsert({"key": key, "value": value}, where("key") == key)

    # --- 加密設定 (API Key) ---

    def get_secret(self, key):
        record = self._secrets.get(where("key") == key)
        if not record:
            return None
        try:
            return self._fernet.decrypt(record["value"].encode()).decode()
        except Exception:
            return None

    def set_secret(self, key, value):
        encrypted = self._fernet.encrypt(value.encode()).decode()
        self._secrets.upsert({"key": key, "value": encrypted}, where("key") == key)

    def has_secret(self, key):
        return self.get_secret(key) is not None


settings = SettingsManager(DB_PATH)


# ============================================================
#  API Key Dialog
# ============================================================

class ApiKeyDialog(QDialog):
    """彈出視窗讓使用者輸入 API Key"""

    def __init__(self, parent=None, current_key=""):
        super().__init__(parent)
        self.setWindowTitle("設定 Roboflow API Key")
        self.setMinimumWidth(450)

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("請輸入你的 Roboflow API Key:"))
        layout.addWidget(QLabel(
            '<a href="https://app.roboflow.com/settings/keys">取得 API Key</a>'
        ))

        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("輸入 API Key...")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setMinimumHeight(36)
        if current_key:
            self.key_input.setText(current_key)
        layout.addWidget(self.key_input)

        self.show_check = QPushButton("顯示/隱藏")
        self.show_check.setCheckable(True)
        self.show_check.clicked.connect(self._toggle_visibility)
        layout.addWidget(self.show_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _toggle_visibility(self, checked):
        if checked:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)

    def get_key(self):
        return self.key_input.text().strip()


# ============================================================
#  Worker Threads
# ============================================================

class DownloadWorker(QThread):
    """背景執行資料集下載"""
    log_signal = Signal(str)
    finished_signal = Signal(bool, str)

    def __init__(self, api_key):
        super().__init__()
        self.api_key = api_key

    def run(self):
        try:
            env = os.environ.copy()
            env["ROBOFLOW_API_KEY"] = self.api_key
            process = subprocess.Popen(
                [sys.executable, str(BASE_DIR / "01_download_dataset.py")],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                env=env, cwd=str(BASE_DIR),
            )
            for line in process.stdout:
                self.log_signal.emit(line.rstrip())
            process.wait()
            if process.returncode == 0:
                self.finished_signal.emit(True, "資料集下載完成！")
            else:
                self.finished_signal.emit(False, f"下載失敗（exit code {process.returncode}）")
        except Exception as e:
            self.finished_signal.emit(False, str(e))


class InstallWorker(QThread):
    """背景執行 pip install 安裝缺少的套件"""
    log_signal = Signal(str)
    finished_signal = Signal(bool, list)  # success, missing_packages

    def __init__(self, packages):
        super().__init__()
        self.packages = packages

    def run(self):
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "pip", "install"] + self.packages,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
            )
            for line in process.stdout:
                stripped = line.rstrip()
                if stripped:
                    self.log_signal.emit(stripped)
            process.wait()
            if process.returncode == 0:
                self.finished_signal.emit(True, [])
            else:
                self.finished_signal.emit(False, self.packages)
        except Exception as e:
            self.log_signal.emit(str(e))
            self.finished_signal.emit(False, self.packages)


class TrainWorker(QThread):
    """背景執行模型訓練"""
    log_signal = Signal(str)
    epoch_signal = Signal(int, int)  # current_epoch, total_epochs
    finished_signal = Signal(bool, str)

    def __init__(self, device="cpu", batch=4, epochs=50, imgsz=480,
                 patience=15, lr0=0.001, base_model="yolov8n.pt",
                 stage="all"):
        super().__init__()
        self.device = device
        self.batch = batch
        self.epochs = epochs
        self.imgsz = imgsz
        self.patience = patience
        self.lr0 = lr0
        self.base_model = base_model
        self.stage = stage
        self._stop_requested = False
        self._process = None

    def request_stop(self):
        self._stop_requested = True
        if self._process:
            self._process.terminate()

    def run(self):
        try:
            env = os.environ.copy()
            cmd = [
                sys.executable, str(BASE_DIR / "02_train.py"),
                "--device", str(self.device),
                "--batch", str(self.batch),
                "--epochs", str(self.epochs),
                "--imgsz", str(self.imgsz),
                "--patience", str(self.patience),
                "--lr0", str(self.lr0),
                "--base-model", self.base_model,
                "--stage", self.stage,
            ]
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                env=env, cwd=str(BASE_DIR),
            )
            self._process = process
            # 匹配 ultralytics 訓練輸出格式：行首空白 + epoch/total
            epoch_pattern = re.compile(r"^\s+(\d+)/(\d+)\s")
            ansi_escape = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")

            for line in process.stdout:
                stripped = line.rstrip()
                if stripped:
                    self.log_signal.emit(stripped)
                clean = ansi_escape.sub("", stripped)
                match = epoch_pattern.match(clean)
                if match:
                    current = int(match.group(1))
                    total = int(match.group(2))
                    if total >= 10:
                        self.epoch_signal.emit(current, total)

                if self._stop_requested:
                    process.terminate()
                    self.finished_signal.emit(False, "訓練已被使用者中止")
                    return

            process.wait()
            if process.returncode == 0:
                self.finished_signal.emit(True, "模型訓練完成!")
            else:
                self.finished_signal.emit(False, f"訓練失敗（exit code {process.returncode}）")
        except Exception as e:
            self.finished_signal.emit(False, str(e))


class DeviceDetectWorker(QThread):
    """背景偵測 CUDA GPU 裝置（避免啟動時同步載入 torch）"""
    result_signal = Signal(list)  # [(display_name, device_value), ...]

    def run(self):
        gpus = []
        try:
            import torch
            if torch.cuda.is_available():
                for i in range(torch.cuda.device_count()):
                    name = torch.cuda.get_device_name(i)
                    gpus.append((f"GPU {i}: {name}", str(i)))
        except ImportError:
            pass
        self.result_signal.emit(gpus)


class PredictWorker(QThread):
    """背景執行車牌辨識（復用 03_predict.py 的 LicensePlateRecognizer）"""
    result_signal = Signal(object, list)  # annotated_image, results
    error_signal = Signal(str)

    def __init__(self, recognizer, image_path):
        super().__init__()
        self.recognizer = recognizer
        self.image_path = image_path

    def run(self):
        try:
            image = cv2.imread(self.image_path)
            if image is None:
                self.error_signal.emit(f"無法讀取圖片: {self.image_path}")
                return

            results = self.recognizer.process_image(image)
            output_image = self.recognizer.draw_results(image, results)
            self.result_signal.emit(output_image, results)

        except Exception as e:
            self.error_signal.emit(str(e))


class BatchPredictWorker(QThread):
    """背景批次執行車牌辨識"""
    item_signal = Signal(str, object, list)   # (檔名, 原始圖片ndarray, results)
    progress_signal = Signal(int, int)        # (current, total)
    finished_signal = Signal(int)             # total count

    def __init__(self, recognizer, image_paths):
        super().__init__()
        self.recognizer = recognizer
        self.image_paths = image_paths

    def run(self):
        total = len(self.image_paths)
        for i, path in enumerate(self.image_paths, 1):
            filename = Path(path).name
            try:
                image = cv2.imread(path)
                if image is None:
                    self.item_signal.emit(filename, None, [])
                else:
                    results = self.recognizer.process_image(image)
                    self.item_signal.emit(filename, image, results)
            except Exception:
                self.item_signal.emit(filename, None, [])
            self.progress_signal.emit(i, total)
        self.finished_signal.emit(total)


# ============================================================
#  Helper: numpy image -> QPixmap
# ============================================================

def cv_to_pixmap(cv_img, max_width=None, max_height=None):
    """將 OpenCV BGR 圖片轉為 QPixmap"""
    rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
    pixmap = QPixmap.fromImage(qimg)  # 深拷貝，rgb 在函式返回前不會被 GC
    if max_width and max_height:
        pixmap = pixmap.scaled(max_width, max_height,
                               Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
    return pixmap


# ============================================================
#  Tab 1: 資料集下載
# ============================================================

class DownloadTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)

        # API Key 狀態與設定按鈕
        key_group = QGroupBox("Roboflow API Key")
        key_layout = QHBoxLayout(key_group)
        self.key_status_label = QLabel()
        self.key_status_label.setMinimumWidth(200)
        key_layout.addWidget(self.key_status_label, stretch=1)

        self.set_key_btn = QPushButton("設定 API Key")
        self.set_key_btn.setMinimumHeight(36)
        self.set_key_btn.clicked.connect(self.open_api_key_dialog)
        key_layout.addWidget(self.set_key_btn)
        layout.addWidget(key_group)

        self._update_key_status()

        # 資料集狀態
        status_group = QGroupBox("資料集狀態")
        status_layout = QFormLayout(status_group)
        self.plate_status = QLabel("檢查中...")
        self.char_status = QLabel("檢查中...")
        status_layout.addRow("車牌偵測資料集:", self.plate_status)
        status_layout.addRow("字元辨識資料集:", self.char_status)
        layout.addWidget(status_group)

        # 按鈕
        btn_layout = QHBoxLayout()
        self.download_btn = QPushButton("下載資料集")
        self.download_btn.setMinimumHeight(40)
        self.download_btn.clicked.connect(self.start_download)
        self.refresh_btn = QPushButton("重新檢查")
        self.refresh_btn.setMinimumHeight(40)
        self.refresh_btn.clicked.connect(self.check_datasets)
        btn_layout.addWidget(self.download_btn)
        btn_layout.addWidget(self.refresh_btn)
        layout.addLayout(btn_layout)

        # Log
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        layout.addWidget(self.log_text, stretch=1)

        self._worker = None
        self._install_worker = None
        self.check_datasets()

    def _update_key_status(self):
        if settings.has_secret("roboflow_api_key"):
            self.key_status_label.setText("API Key 已設定")
            self.key_status_label.setStyleSheet("color: green; font-weight: bold;")
            self.set_key_btn.setText("修改 API Key")
        else:
            self.key_status_label.setText("API Key 未設定")
            self.key_status_label.setStyleSheet("color: red;")
            self.set_key_btn.setText("設定 API Key")

    def open_api_key_dialog(self):
        current = settings.get_secret("roboflow_api_key") or ""
        dialog = ApiKeyDialog(self, current)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            key = dialog.get_key()
            if key:
                settings.set_secret("roboflow_api_key", key)
                self._update_key_status()
                QMessageBox.information(self, "成功", "API Key 已加密儲存")
            else:
                QMessageBox.warning(self, "錯誤", "API Key 不可為空")

    def check_datasets(self):
        plate_yaml = DATASETS_DIR / "plate_detection" / "data.yaml"
        char_yaml = DATASETS_DIR / "char_recognition" / "data.yaml"

        if plate_yaml.exists():
            self.plate_status.setText("已下載")
            self.plate_status.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.plate_status.setText("未下載")
            self.plate_status.setStyleSheet("color: red;")

        if char_yaml.exists():
            self.char_status.setText("已下載")
            self.char_status.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.char_status.setText("未下載")
            self.char_status.setStyleSheet("color: red;")

    def start_download(self):
        api_key = settings.get_secret("roboflow_api_key")
        if not api_key:
            QMessageBox.warning(self, "錯誤", "請先設定 Roboflow API Key")
            self.open_api_key_dialog()
            return

        self.download_btn.setEnabled(False)
        self.download_btn.setText("下載中...")
        self.log_text.clear()

        missing = check_missing_packages()
        if missing:
            self.append_log(f"偵測到缺少的套件：{', '.join(missing)}")
            self.append_log("正在自動安裝...\n")
            self._install_worker = InstallWorker(missing)
            self._install_worker.log_signal.connect(self.append_log)
            self._install_worker.finished_signal.connect(self._on_install_finished)
            self._install_worker.start()
            return

        self._start_download_worker()

    def _on_install_finished(self, success, packages):
        if success:
            self.append_log("\n套件安裝完成，開始下載資料集...\n")
            self._start_download_worker()
        else:
            self.append_log(f"\n套件安裝失敗：{', '.join(packages)}")
            self.download_btn.setEnabled(True)
            self.download_btn.setText("下載資料集")
            QMessageBox.warning(
                self, "錯誤",
                "套件安裝失敗，請手動執行：\npip install -r requirements.txt",
            )

    def _start_download_worker(self):
        api_key = settings.get_secret("roboflow_api_key")
        self._worker = DownloadWorker(api_key)
        self._worker.log_signal.connect(self.append_log)
        self._worker.finished_signal.connect(self.on_download_finished)
        self._worker.start()

    def append_log(self, text):
        self.log_text.append(text)

    def on_download_finished(self, success, message):
        self.download_btn.setEnabled(True)
        self.download_btn.setText("下載資料集")
        self.check_datasets()
        if success:
            QMessageBox.information(self, "完成", message)
        else:
            QMessageBox.warning(self, "錯誤", message)


# ============================================================
#  Tab 2: 模型訓練
# ============================================================

class TrainTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)

        # 訓練參數
        param_group = QGroupBox("訓練參數")
        param_layout = QFormLayout(param_group)

        self.model_combo = QComboBox()
        self._model_options = [
            ("yolov8n.pt", "YOLOv8 Nano -- 最快，適合 CPU"),
            ("yolov8s.pt", "YOLOv8 Small -- 速度與精度平衡"),
            ("yolov8m.pt", "YOLOv8 Medium -- 較準，需 GPU"),
            ("yolov8l.pt", "YOLOv8 Large -- 高精度，需 GPU"),
            ("yolov8x.pt", "YOLOv8 XLarge -- 最準，需強力 GPU"),
            ("yolo11n.pt", "YOLO11 Nano -- 新架構，最快"),
            ("yolo11s.pt", "YOLO11 Small -- 新架構，均衡"),
            ("yolo11m.pt", "YOLO11 Medium -- 新架構，較準"),
            ("yolo11l.pt", "YOLO11 Large -- 新架構，高精度"),
            ("yolo11x.pt", "YOLO11 XLarge -- 新架構，最準"),
        ]
        self.model_combo.addItems([f"{m} ({d})" for m, d in self._model_options])
        self.model_combo.setCurrentIndex(settings.get("train_model_index", 0))
        param_layout.addRow("基礎模型:", self.model_combo)

        self.epochs_spin = QSpinBox()
        self.epochs_spin.setRange(5, 300)
        self.epochs_spin.setValue(settings.get("train_epochs", 50))
        param_layout.addRow("Epochs:", self.epochs_spin)

        self.batch_spin = QSpinBox()
        self.batch_spin.setRange(1, 32)
        self.batch_spin.setValue(settings.get("train_batch", 4))
        param_layout.addRow("Batch Size:", self.batch_spin)

        self.imgsz_spin = QSpinBox()
        self.imgsz_spin.setRange(160, 1280)
        self.imgsz_spin.setSingleStep(32)
        self.imgsz_spin.setValue(settings.get("train_imgsz", 480))
        param_layout.addRow("圖片尺寸:", self.imgsz_spin)

        self.patience_spin = QSpinBox()
        self.patience_spin.setRange(3, 50)
        self.patience_spin.setValue(settings.get("train_patience", 15))
        param_layout.addRow("Early Stopping Patience:", self.patience_spin)

        self.lr_spin = QDoubleSpinBox()
        self.lr_spin.setRange(0.0001, 0.1)
        self.lr_spin.setDecimals(4)
        self.lr_spin.setSingleStep(0.0001)
        self.lr_spin.setValue(settings.get("train_lr", 0.001))
        param_layout.addRow("學習率:", self.lr_spin)

        # 裝置選擇 (CPU / GPU)
        self.device_combo = QComboBox()
        self._detect_devices()
        param_layout.addRow("訓練裝置:", self.device_combo)

        # 訓練目標選擇
        self.target_combo = QComboBox()
        self.target_combo.addItems(["車牌偵測 + 字元辨識", "車牌偵測", "字元辨識"])
        saved_target = settings.get("train_target", "all")
        target_index = {"all": 0, "plate": 1, "char": 2}.get(saved_target, 0)
        self.target_combo.setCurrentIndex(target_index)
        param_layout.addRow("訓練目標:", self.target_combo)

        layout.addWidget(param_group)

        # 模型狀態
        model_group = QGroupBox("模型狀態")
        model_layout = QFormLayout(model_group)
        self.plate_model_status = QLabel("檢查中...")
        self.char_model_status = QLabel("檢查中...")
        model_layout.addRow("車牌偵測模型:", self.plate_model_status)
        model_layout.addRow("字元辨識模型:", self.char_model_status)
        layout.addWidget(model_group)

        # 雙進度條
        progress_group = QGroupBox("訓練進度")
        progress_grid = QVBoxLayout(progress_group)

        # 車牌偵測進度條
        plate_progress_row = QHBoxLayout()
        self.plate_progress_label = QLabel("車牌偵測:")
        self.plate_progress_label.setMinimumWidth(80)
        self.plate_progress_bar = QProgressBar()
        self.plate_progress_bar.setRange(0, 100)
        self.plate_progress_bar.setValue(0)
        self.plate_progress_status = QLabel("就緒")
        self.plate_progress_status.setMinimumWidth(100)
        plate_progress_row.addWidget(self.plate_progress_label)
        plate_progress_row.addWidget(self.plate_progress_bar, stretch=1)
        plate_progress_row.addWidget(self.plate_progress_status)
        progress_grid.addLayout(plate_progress_row)

        # 字元辨識進度條
        char_progress_row = QHBoxLayout()
        self.char_progress_label = QLabel("字元辨識:")
        self.char_progress_label.setMinimumWidth(80)
        self.char_progress_bar = QProgressBar()
        self.char_progress_bar.setRange(0, 100)
        self.char_progress_bar.setValue(0)
        self.char_progress_status = QLabel("就緒")
        self.char_progress_status.setMinimumWidth(100)
        char_progress_row.addWidget(self.char_progress_label)
        char_progress_row.addWidget(self.char_progress_bar, stretch=1)
        char_progress_row.addWidget(self.char_progress_status)
        progress_grid.addLayout(char_progress_row)

        layout.addWidget(progress_group)

        # 按鈕列
        btn_layout = QHBoxLayout()
        self.train_btn = QPushButton("開始訓練")
        self.train_btn.setMinimumHeight(40)
        self.train_btn.clicked.connect(self.toggle_training)
        self.chart_btn = QPushButton("顯示訓練圖表")
        self.chart_btn.setMinimumHeight(40)
        self.chart_btn.clicked.connect(self.show_chart)
        self.refresh_btn = QPushButton("重新檢查")
        self.refresh_btn.setMinimumHeight(40)
        self.refresh_btn.clicked.connect(self.check_models)
        btn_layout.addWidget(self.train_btn)
        btn_layout.addWidget(self.chart_btn)
        btn_layout.addWidget(self.refresh_btn)
        layout.addLayout(btn_layout)

        # 圖表顯示
        self.chart_label = QLabel()
        self.chart_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chart_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        chart_scroll = QScrollArea()
        chart_scroll.setWidget(self.chart_label)
        chart_scroll.setWidgetResizable(True)

        # Log
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        self.log_text.setMaximumHeight(200)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(chart_scroll)
        splitter.addWidget(self.log_text)
        splitter.setSizes([300, 200])
        layout.addWidget(splitter, stretch=1)

        # Worker 狀態管理
        self._worker = None
        self._is_training = False
        self._train_stage = "all"
        self._seq_current_stage = "plate"
        self._pending_stages = []
        self.check_models()

    def _detect_devices(self):
        """背景偵測可用的訓練裝置（CPU / CUDA GPU）"""
        self.device_combo.clear()
        self._device_values = []

        # CPU 一定可用
        self.device_combo.addItem("CPU")
        self._device_values.append("cpu")

        # 背景偵測 GPU
        self._device_worker = DeviceDetectWorker()
        self._device_worker.result_signal.connect(self._on_devices_detected)
        self._device_worker.start()

    def _on_devices_detected(self, gpus):
        """背景偵測完成後更新 GPU 選項"""
        for display_name, device_value in gpus:
            self.device_combo.addItem(display_name)
            self._device_values.append(device_value)

        # 還原上次選擇
        saved = settings.get("train_device", "cpu")
        if saved in self._device_values:
            self.device_combo.setCurrentIndex(self._device_values.index(saved))

    def _get_selected_device(self):
        index = self.device_combo.currentIndex()
        if 0 <= index < len(self._device_values):
            return self._device_values[index]
        return "cpu"

    def save_settings(self):
        """將目前 UI 參數存入設定檔（由 MainWindow.closeEvent 呼叫）"""
        settings.set("train_model_index", self.model_combo.currentIndex())
        settings.set("train_epochs", self.epochs_spin.value())
        settings.set("train_batch", self.batch_spin.value())
        settings.set("train_imgsz", self.imgsz_spin.value())
        settings.set("train_patience", self.patience_spin.value())
        settings.set("train_lr", self.lr_spin.value())
        settings.set("train_device", self._get_selected_device())
        settings.set("train_target", ["all", "plate", "char"][self.target_combo.currentIndex()])

    def check_models(self):
        if PLATE_MODEL_PATH.exists():
            self.plate_model_status.setText("已訓練")
            self.plate_model_status.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.plate_model_status.setText("未訓練")
            self.plate_model_status.setStyleSheet("color: red;")

        if CHAR_MODEL_PATH.exists():
            self.char_model_status.setText("已訓練")
            self.char_model_status.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.char_model_status.setText("未訓練")
            self.char_model_status.setStyleSheet("color: red;")

    def toggle_training(self):
        if self._is_training:
            self.stop_training()
        else:
            self.start_training()

    def _get_common_worker_params(self):
        """取得所有 worker 共用的訓練參數"""
        idx = self.model_combo.currentIndex()
        base_model = self._model_options[idx][0] if 0 <= idx < len(self._model_options) else "yolov8n.pt"
        return {
            "device": self._get_selected_device(),
            "batch": self.batch_spin.value(),
            "epochs": self.epochs_spin.value(),
            "imgsz": self.imgsz_spin.value(),
            "patience": self.patience_spin.value(),
            "lr0": self.lr_spin.value(),
            "base_model": base_model,
        }

    def start_training(self):
        plate_yaml = DATASETS_DIR / "plate_detection" / "data.yaml"
        char_yaml = DATASETS_DIR / "char_recognition" / "data.yaml"
        if not plate_yaml.exists() and not char_yaml.exists():
            QMessageBox.warning(self, "錯誤", "找不到資料集，請先到「資料集下載」頁面下載")
            return

        self._train_stage = ["all", "plate", "char"][self.target_combo.currentIndex()]

        self._is_training = True
        self.train_btn.setText("停止訓練")
        self.train_btn.setStyleSheet("background-color: #cc3333; color: white;")
        self.log_text.clear()

        # 重置進度條
        self.plate_progress_bar.setValue(0)
        self.plate_progress_bar.setStyleSheet("")
        self.plate_progress_status.setText("就緒")
        self.char_progress_bar.setValue(0)
        self.char_progress_bar.setStyleSheet("")
        self.char_progress_status.setText("就緒")

        # 建立待訓練階段佇列（每個階段各自啟動獨立 subprocess）
        if self._train_stage == "all":
            self._pending_stages = ["plate", "char"]
        elif self._train_stage == "plate":
            self._pending_stages = ["plate"]
        else:
            self._pending_stages = ["char"]

        # 根據訓練目標設定進度條初始狀態
        if self._train_stage in ("all", "plate"):
            self.plate_progress_status.setText("等待中")
        else:
            self.plate_progress_status.setText("—")
        if self._train_stage in ("all", "char"):
            self.char_progress_status.setText("等待中")
        else:
            self.char_progress_status.setText("—")

        self._run_next_stage()

    def _run_next_stage(self):
        """從 _pending_stages 取出下一個階段並啟動 worker"""
        stage = self._pending_stages.pop(0)
        self._seq_current_stage = stage

        # 更新對應進度條狀態
        if stage == "plate":
            self.plate_progress_status.setText("訓練中...")
        else:
            self.char_progress_status.setText("訓練中...")

        params = self._get_common_worker_params()
        self._worker = TrainWorker(**params, stage=stage)
        self._worker.log_signal.connect(self._on_seq_log)
        self._worker.epoch_signal.connect(self._on_seq_epoch)
        self._worker.finished_signal.connect(self._on_seq_finished)
        self._worker.start()

    def stop_training(self):
        self._pending_stages.clear()
        if self._worker:
            self._worker.request_stop()

    # --- Log 處理 ---

    def _clean_ansi(self, text):
        clean = re.sub(r'\x1b\[[0-9;]*m', '', text)
        clean = re.sub(r'\x1b\[K', '', clean)
        return clean

    def _on_seq_log(self, text):
        clean = self._clean_ansi(text)
        if clean.strip():
            self.log_text.append(clean)

    # --- Epoch 更新 ---

    def _on_seq_epoch(self, current, total):
        pct = int(current / total * 100)
        if self._seq_current_stage == "plate":
            self.plate_progress_bar.setValue(pct)
            self.plate_progress_status.setText(f"Epoch {current}/{total}")
        else:
            self.char_progress_bar.setValue(pct)
            self.char_progress_status.setText(f"Epoch {current}/{total}")

    # --- 完成處理 ---

    def _on_seq_finished(self, success, message):
        # 標記當前階段的進度條結果
        if success:
            if self._seq_current_stage == "plate":
                self.plate_progress_bar.setValue(100)
                self.plate_progress_status.setText("完成")
            else:
                self.char_progress_bar.setValue(100)
                self.char_progress_status.setText("完成")
        else:
            if self._seq_current_stage == "plate":
                self.plate_progress_status.setText("失敗")
                self.plate_progress_bar.setStyleSheet(
                    "QProgressBar::chunk { background-color: #cc3333; }"
                )
            else:
                self.char_progress_status.setText("失敗")
                self.char_progress_bar.setStyleSheet(
                    "QProgressBar::chunk { background-color: #cc3333; }"
                )

        # 還有下一階段要跑 → 繼續（即使當前階段失敗也繼續）
        if self._pending_stages:
            self.log_text.append(f"\n--- {self._seq_current_stage} 階段結束，啟動下一階段 ---\n")
            self._run_next_stage()
            return

        # 全部階段完成
        self._is_training = False
        self.train_btn.setText("開始訓練")
        self.train_btn.setStyleSheet("")
        self.check_models()

        if success:
            QMessageBox.information(self, "完成", message)
            self.show_chart()
        else:
            QMessageBox.warning(self, "訓練結束", message)

    def show_chart(self):
        """顯示訓練結果圖表"""
        chart_paths = [
            MODELS_DIR / "plate_detector" / "results.png",
            MODELS_DIR / "char_recognizer" / "results.png",
        ]
        found = [p for p in chart_paths if p.exists()]

        if not found:
            for parent in [MODELS_DIR / "plate_detector", MODELS_DIR / "char_recognizer"]:
                if parent.exists():
                    for f in parent.glob("*.png"):
                        found.append(f)

        if not found:
            QMessageBox.information(self, "提示", "找不到訓練圖表，請先完成訓練")
            return

        pixmap = QPixmap(str(found[0]))
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                self.chart_label.width() - 20,
                self.chart_label.height() - 20,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.chart_label.setPixmap(scaled)


# ============================================================
#  Tab 3: 車牌辨識
# ============================================================

class PredictTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)

        # 模型選擇 GroupBox（兩個子頁籤共用）
        model_group = QGroupBox("模型選擇")
        model_form = QFormLayout(model_group)

        plate_model_row = QHBoxLayout()
        self.plate_model_input = QLineEdit()
        self.plate_model_input.setReadOnly(True)
        self.plate_model_input.setPlaceholderText("請選擇車牌偵測模型 (.pt)")
        plate_model_row.addWidget(self.plate_model_input, stretch=1)
        plate_browse_btn = QPushButton("瀏覽...")
        plate_browse_btn.clicked.connect(self._select_plate_model)
        plate_model_row.addWidget(plate_browse_btn)
        model_form.addRow("車牌偵測模型:", plate_model_row)

        char_model_row = QHBoxLayout()
        self.char_model_input = QLineEdit()
        self.char_model_input.setReadOnly(True)
        self.char_model_input.setPlaceholderText("請選擇字元辨識模型 (.pt)")
        char_model_row.addWidget(self.char_model_input, stretch=1)
        char_browse_btn = QPushButton("瀏覽...")
        char_browse_btn.clicked.connect(self._select_char_model)
        char_model_row.addWidget(char_browse_btn)
        model_form.addRow("字元辨識模型:", char_model_row)

        conf_row = QHBoxLayout()
        self.conf_spin = QDoubleSpinBox()
        self.conf_spin.setRange(0.1, 0.9)
        self.conf_spin.setSingleStep(0.05)
        self.conf_spin.setValue(settings.get("predict_conf", 0.4))
        conf_row.addWidget(self.conf_spin)
        conf_row.addStretch(1)
        model_form.addRow("信心度:", conf_row)

        layout.addWidget(model_group)

        # 子頁籤：單張辨識 / 批次辨識
        self.sub_tabs = QTabWidget()
        self.sub_tabs.addTab(self._build_single_tab(), "單張辨識")
        self.sub_tabs.addTab(self._build_batch_tab(), "批次辨識")
        layout.addWidget(self.sub_tabs, stretch=1)

        self._image_path = settings.get("last_image_path")
        self._worker = None
        self._batch_worker = None
        self._recognizer = None

        # 還原模型路徑：優先從 settings，fallback 到預設路徑
        saved_plate = settings.get("predict_plate_model", "")
        if saved_plate and Path(saved_plate).exists():
            self.plate_model_input.setText(saved_plate)
        elif PLATE_MODEL_PATH.exists():
            self.plate_model_input.setText(str(PLATE_MODEL_PATH))

        saved_char = settings.get("predict_char_model", "")
        if saved_char and Path(saved_char).exists():
            self.char_model_input.setText(saved_char)
        elif CHAR_MODEL_PATH.exists():
            self.char_model_input.setText(str(CHAR_MODEL_PATH))

        # 還原上次選擇的圖片
        if self._image_path and Path(self._image_path).exists():
            self.file_label.setText(Path(self._image_path).name)
            self.file_label.setStyleSheet("color: black;")
            self.predict_btn.setEnabled(True)
            pixmap = QPixmap(self._image_path)
            if not pixmap.isNull():
                self.image_label.setPixmap(pixmap.scaled(
                    780, 500,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))

        # 還原上次的子頁籤
        self.sub_tabs.setCurrentIndex(settings.get("predict_tab_index", 0))

    def _build_single_tab(self):
        """建立「單張辨識」子頁籤"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 控制列
        ctrl_layout = QHBoxLayout()

        self.select_btn = QPushButton("選擇圖片")
        self.select_btn.setMinimumHeight(40)
        self.select_btn.clicked.connect(self.select_image)
        ctrl_layout.addWidget(self.select_btn)

        self.predict_btn = QPushButton("開始辨識")
        self.predict_btn.setMinimumHeight(40)
        self.predict_btn.setEnabled(False)
        self.predict_btn.clicked.connect(self.start_predict)
        ctrl_layout.addWidget(self.predict_btn)

        self.file_label = QLabel("未選擇圖片")
        self.file_label.setStyleSheet("color: gray;")
        ctrl_layout.addWidget(self.file_label, stretch=1)

        layout.addLayout(ctrl_layout)

        # 圖片顯示區
        self.image_label = QLabel("請選擇圖片進行辨識")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet(
            "border: 2px dashed #aaa; border-radius: 8px; padding: 20px; "
            "font-size: 16px; color: #888; background-color: #f9f9f9;"
        )
        self.image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image_label.setMinimumHeight(300)

        image_scroll = QScrollArea()
        image_scroll.setWidget(self.image_label)
        image_scroll.setWidgetResizable(True)
        layout.addWidget(image_scroll, stretch=1)

        # 辨識結果
        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setFont(QFont("Consolas", 11))
        self.result_text.setMaximumHeight(150)
        layout.addWidget(self.result_text)

        return widget

    def _build_batch_tab(self):
        """建立「批次辨識」子頁籤"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 控制列
        ctrl_layout = QHBoxLayout()

        self.batch_select_btn = QPushButton("選擇資料夾")
        self.batch_select_btn.setMinimumHeight(40)
        self.batch_select_btn.clicked.connect(self.select_batch_images)
        ctrl_layout.addWidget(self.batch_select_btn)
        ctrl_layout.addStretch(1)

        layout.addLayout(ctrl_layout)

        # 進度條
        self.batch_progress = QProgressBar()
        self.batch_progress.setVisible(False)
        layout.addWidget(self.batch_progress)

        # 批次結果表格
        self.batch_table = QTableWidget(0, 5)
        self.batch_table.setHorizontalHeaderLabels(
            ["序號", "檔案名稱", "車牌截圖", "車牌號碼", "信心度"]
        )
        header = self.batch_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.batch_table.setColumnWidth(0, 50)
        self.batch_table.setColumnWidth(2, 130)
        self.batch_table.setColumnWidth(4, 80)
        self.batch_table.verticalHeader().setVisible(False)
        layout.addWidget(self.batch_table, stretch=1)

        return widget

    def select_image(self):
        last_dir = settings.get("last_image_dir", "")
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇圖片", last_dir,
            "Images (*.jpg *.jpeg *.png *.bmp *.webp);;All Files (*)"
        )
        if path:
            self._image_path = path
            settings.set("last_image_path", path)
            settings.set("last_image_dir", str(Path(path).parent))
            self.file_label.setText(Path(path).name)
            self.file_label.setStyleSheet("color: black;")
            self.predict_btn.setEnabled(True)
            self.result_text.clear()

            pixmap = QPixmap(path)
            if not pixmap.isNull():
                scaled = pixmap.scaled(
                    self.image_label.width() - 20,
                    self.image_label.height() - 20,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.image_label.setPixmap(scaled)

    def _select_plate_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇車牌偵測模型", str(MODELS_DIR),
            "PyTorch Model (*.pt);;All Files (*)",
        )
        if path:
            self.plate_model_input.setText(path)
            self._recognizer = None

    def _select_char_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇字元辨識模型", str(MODELS_DIR),
            "PyTorch Model (*.pt);;All Files (*)",
        )
        if path:
            self.char_model_input.setText(path)
            self._recognizer = None

    def save_settings(self):
        """將目前 UI 參數存入設定檔（由 MainWindow.closeEvent 呼叫）"""
        settings.set("predict_conf", self.conf_spin.value())
        settings.set("predict_plate_model", self.plate_model_input.text())
        settings.set("predict_char_model", self.char_model_input.text())
        settings.set("predict_tab_index", self.sub_tabs.currentIndex())

    def _get_recognizer(self):
        """取得或建立快取的辨識器（模型只載入一次，延遲載入 03_predict）"""
        plate_path = self.plate_model_input.text()
        char_path = self.char_model_input.text()
        if self._recognizer is None:
            predict_module = importlib.import_module("03_predict")
            self._recognizer = predict_module.LicensePlateRecognizer(
                plate_model_path=plate_path,
                char_model_path=char_path,
                conf=self.conf_spin.value(),
            )
        else:
            self._recognizer.conf = self.conf_spin.value()
        return self._recognizer

    def start_predict(self):
        if not self._image_path:
            return

        plate_path = self.plate_model_input.text()
        char_path = self.char_model_input.text()
        if not plate_path or not Path(plate_path).exists():
            QMessageBox.warning(self, "錯誤", "請選擇有效的車牌偵測模型")
            return
        if not char_path or not Path(char_path).exists():
            QMessageBox.warning(self, "錯誤", "請選擇有效的字元辨識模型")
            return

        self.predict_btn.setEnabled(False)
        self.predict_btn.setText("辨識中...")
        self.result_text.clear()
        self.result_text.append("正在載入模型並進行辨識...")

        recognizer = self._get_recognizer()
        self._worker = PredictWorker(recognizer, self._image_path)
        self._worker.result_signal.connect(self.on_predict_result)
        self._worker.error_signal.connect(self.on_predict_error)
        self._worker.start()

    def on_predict_result(self, annotated_image, results):
        self.predict_btn.setEnabled(True)
        self.predict_btn.setText("開始辨識")

        pixmap = cv_to_pixmap(annotated_image,
                              self.image_label.width() - 20,
                              self.image_label.height() - 20)
        self.image_label.setPixmap(pixmap)

        self.result_text.clear()
        if not results:
            self.result_text.append("未偵測到車牌")
            return

        for i, r in enumerate(results, 1):
            plate = r["plate_number"] if r["plate_number"] else "(無法辨識)"
            conf = r["confidence"]
            self.result_text.append(
                f"  車牌 #{i}:  {plate}    信心度: {conf:.1%}"
            )

    def on_predict_error(self, error_msg):
        self.predict_btn.setEnabled(True)
        self.predict_btn.setText("開始辨識")
        self.result_text.clear()
        self.result_text.append(f"錯誤: {error_msg}")

    # ---- 批次辨識 ----

    def select_batch_images(self):
        last_dir = settings.get("last_image_dir", "")
        folder = QFileDialog.getExistingDirectory(self, "選擇圖片資料夾", last_dir)
        if not folder:
            return
        settings.set("last_image_dir", folder)
        exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
        paths = [
            str(p) for p in sorted(Path(folder).iterdir())
            if p.suffix.lower() in exts
        ]
        if not paths:
            QMessageBox.information(self, "提示", "該資料夾內沒有圖片檔案")
            return
        self._start_batch_predict(paths)

    def _start_batch_predict(self, paths):
        plate_path = self.plate_model_input.text()
        char_path = self.char_model_input.text()
        if not plate_path or not Path(plate_path).exists():
            QMessageBox.warning(self, "錯誤", "請選擇有效的車牌偵測模型")
            return
        if not char_path or not Path(char_path).exists():
            QMessageBox.warning(self, "錯誤", "請選擇有效的字元辨識模型")
            return

        self.batch_table.setRowCount(0)
        self.batch_progress.setValue(0)
        self.batch_progress.setVisible(True)

        self.batch_select_btn.setEnabled(False)
        self.batch_select_btn.setText("辨識中...")

        recognizer = self._get_recognizer()
        self._batch_worker = BatchPredictWorker(recognizer, paths)
        self._batch_worker.item_signal.connect(self._on_batch_item)
        self._batch_worker.progress_signal.connect(self._on_batch_progress)
        self._batch_worker.finished_signal.connect(self._on_batch_finished)
        self._batch_worker.start()

    def _on_batch_progress(self, current, total):
        self.batch_progress.setMaximum(total)
        self.batch_progress.setValue(current)

    def _on_batch_item(self, filename, image, results):
        if not results:
            row = self.batch_table.rowCount()
            self.batch_table.insertRow(row)
            self.batch_table.setRowHeight(row, 60)
            seq_item = QTableWidgetItem(str(row + 1))
            seq_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.batch_table.setItem(row, 0, seq_item)
            self.batch_table.setItem(row, 1, QTableWidgetItem(filename))
            self.batch_table.setItem(row, 2, QTableWidgetItem(""))
            self.batch_table.setItem(row, 3, QTableWidgetItem("(未偵測到車牌)"))
            self.batch_table.setItem(row, 4, QTableWidgetItem("—"))
            return

        for r in results:
            row = self.batch_table.rowCount()
            self.batch_table.insertRow(row)
            self.batch_table.setRowHeight(row, 60)

            seq_item = QTableWidgetItem(str(row + 1))
            seq_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.batch_table.setItem(row, 0, seq_item)
            self.batch_table.setItem(row, 1, QTableWidgetItem(filename))

            # 裁切 bbox 區域作為縮圖
            bbox = r.get("bbox")
            if bbox and image is not None:
                x1, y1, x2, y2 = [int(v) for v in bbox]
                h, w = image.shape[:2]
                pad_w = int((x2 - x1) * 0.05)
                pad_h = int((y2 - y1) * 0.05)
                x1 = max(0, x1 - pad_w)
                y1 = max(0, y1 - pad_h)
                x2 = min(w, x2 + pad_w)
                y2 = min(h, y2 + pad_h)
                crop = image[y1:y2, x1:x2]
                pixmap = cv_to_pixmap(crop, 120, 50)
                label = QLabel()
                label.setPixmap(pixmap)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.batch_table.setCellWidget(row, 2, label)
            else:
                self.batch_table.setItem(row, 2, QTableWidgetItem(""))

            plate = r["plate_number"] if r["plate_number"] else "(無法辨識)"
            self.batch_table.setItem(row, 3, QTableWidgetItem(plate))

            conf = r["confidence"]
            self.batch_table.setItem(row, 4, QTableWidgetItem(f"{conf:.1%}"))

    def _on_batch_finished(self, total):
        self.batch_progress.setVisible(False)
        self.batch_select_btn.setEnabled(True)
        self.batch_select_btn.setText("選擇資料夾")


# ============================================================
#  Main Window
# ============================================================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("台灣車牌辨識系統")
        self.setMinimumSize(900, 700)

        # 還原視窗大小
        saved_w = settings.get("window_width", 900)
        saved_h = settings.get("window_height", 700)
        self.resize(saved_w, saved_h)

        self._tabs = QTabWidget()
        self._tabs.setStyleSheet("""
            QTabBar::tab {
                min-width: 140px;
                min-height: 36px;
                font-size: 13px;
                padding: 4px 16px;
            }
        """)

        self._tabs.addTab(DownloadTab(), "資料集下載")
        self._train_tab = TrainTab()
        self._tabs.addTab(self._train_tab, "模型訓練")
        self._predict_tab = PredictTab()
        self._tabs.addTab(self._predict_tab, "車牌辨識")

        # 還原上次的分頁
        self._tabs.setCurrentIndex(settings.get("last_tab_index", 0))

        self.setCentralWidget(self._tabs)

    def closeEvent(self, event):
        settings.set("window_width", self.width())
        settings.set("window_height", self.height())
        settings.set("last_tab_index", self._tabs.currentIndex())
        self._train_tab.save_settings()
        self._predict_tab.save_settings()
        super().closeEvent(event)


# ============================================================
#  Entry Point
# ============================================================

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = MainWindow()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
