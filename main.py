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
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QTextEdit, QProgressBar, QFileDialog,
    QGroupBox, QFormLayout, QSpinBox, QDoubleSpinBox, QComboBox, QScrollArea,
    QSplitter, QMessageBox, QSizePolicy, QDialog, QDialogButtonBox,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap, QImage, QFont

import cv2
import numpy as np
from tinydb import TinyDB, where
from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).parent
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


class TrainWorker(QThread):
    """背景執行模型訓練"""
    log_signal = Signal(str)
    epoch_signal = Signal(int, int)  # current_epoch, total_epochs
    finished_signal = Signal(bool, str)

    def __init__(self, device="cpu", batch=4, epochs=50, imgsz=480,
                 patience=15, lr0=0.001, base_model="yolov8n.pt"):
        super().__init__()
        self.device = device
        self.batch = batch
        self.epochs = epochs
        self.imgsz = imgsz
        self.patience = patience
        self.lr0 = lr0
        self.base_model = base_model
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

            for line in process.stdout:
                stripped = line.rstrip()
                if stripped:
                    self.log_signal.emit(stripped)
                match = epoch_pattern.match(stripped)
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
                self.finished_signal.emit(True, "模型訓練完成！")
            else:
                self.finished_signal.emit(False, f"訓練失敗（exit code {process.returncode}）")
        except Exception as e:
            self.finished_signal.emit(False, str(e))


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
            ("yolov8n.pt", "YOLOv8 Nano — 最快，適合 CPU"),
            ("yolov8s.pt", "YOLOv8 Small — 速度與精度平衡"),
            ("yolov8m.pt", "YOLOv8 Medium — 較準，需 GPU"),
            ("yolov8l.pt", "YOLOv8 Large — 高精度，需 GPU"),
            ("yolov8x.pt", "YOLOv8 XLarge — 最準，需強力 GPU"),
            ("yolo11n.pt", "YOLO11 Nano — 新架構，最快"),
            ("yolo11s.pt", "YOLO11 Small — 新架構，均衡"),
            ("yolo11m.pt", "YOLO11 Medium — 新架構，較準"),
            ("yolo11l.pt", "YOLO11 Large — 新架構，高精度"),
            ("yolo11x.pt", "YOLO11 XLarge — 新架構，最準"),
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

        layout.addWidget(param_group)

        # 模型狀態
        model_group = QGroupBox("模型狀態")
        model_layout = QFormLayout(model_group)
        self.plate_model_status = QLabel("檢查中...")
        self.char_model_status = QLabel("檢查中...")
        model_layout.addRow("車牌偵測模型:", self.plate_model_status)
        model_layout.addRow("字元辨識模型:", self.char_model_status)
        layout.addWidget(model_group)

        # 進度
        progress_layout = QHBoxLayout()
        self.progress_label = QLabel("就緒")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.progress_bar, stretch=1)
        layout.addLayout(progress_layout)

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

        self._worker = None
        self._is_training = False
        self.check_models()

    def _detect_devices(self):
        """偵測可用的訓練裝置（CPU / CUDA GPU）"""
        self.device_combo.clear()
        self._device_values = []

        # CPU 一定可用
        self.device_combo.addItem("CPU")
        self._device_values.append("cpu")

        # 偵測 NVIDIA GPU
        try:
            import torch
            if torch.cuda.is_available():
                for i in range(torch.cuda.device_count()):
                    name = torch.cuda.get_device_name(i)
                    self.device_combo.addItem(f"GPU {i}: {name}")
                    self._device_values.append(str(i))
        except ImportError:
            pass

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

    def start_training(self):
        plate_yaml = DATASETS_DIR / "plate_detection" / "data.yaml"
        char_yaml = DATASETS_DIR / "char_recognition" / "data.yaml"
        if not plate_yaml.exists() and not char_yaml.exists():
            QMessageBox.warning(self, "錯誤", "找不到資料集，請先到「資料集下載」頁面下載")
            return

        self._is_training = True
        self.train_btn.setText("停止訓練")
        self.train_btn.setStyleSheet("background-color: #cc3333; color: white;")
        self.progress_bar.setValue(0)
        self.progress_label.setText("訓練中...")
        self.log_text.clear()

        # 取得 UI 參數
        idx = self.model_combo.currentIndex()
        base_model = self._model_options[idx][0] if 0 <= idx < len(self._model_options) else "yolov8n.pt"

        self._worker = TrainWorker(
            device=self._get_selected_device(),
            batch=self.batch_spin.value(),
            epochs=self.epochs_spin.value(),
            imgsz=self.imgsz_spin.value(),
            patience=self.patience_spin.value(),
            lr0=self.lr_spin.value(),
            base_model=base_model,
        )
        self._worker.log_signal.connect(self.append_log)
        self._worker.epoch_signal.connect(self.on_epoch_update)
        self._worker.finished_signal.connect(self.on_train_finished)
        self._worker.start()

    def stop_training(self):
        if self._worker:
            self._worker.request_stop()

    def append_log(self, text):
        clean = re.sub(r'\x1b\[[0-9;]*m', '', text)
        clean = re.sub(r'\x1b\[K', '', clean)
        if clean.strip():
            self.log_text.append(clean)

    def on_epoch_update(self, current, total):
        pct = int(current / total * 100)
        self.progress_bar.setValue(pct)
        self.progress_label.setText(f"Epoch {current}/{total}")

    def on_train_finished(self, success, message):
        self._is_training = False
        self.train_btn.setText("開始訓練")
        self.train_btn.setStyleSheet("")
        self.check_models()

        if success:
            self.progress_bar.setValue(100)
            self.progress_label.setText("完成")
            QMessageBox.information(self, "完成", message)
            self.show_chart()
        else:
            self.progress_label.setText("失敗")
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

        ctrl_layout.addWidget(QLabel("信心度:"))
        self.conf_spin = QDoubleSpinBox()
        self.conf_spin.setRange(0.1, 0.9)
        self.conf_spin.setSingleStep(0.05)
        self.conf_spin.setValue(settings.get("predict_conf", 0.4))
        ctrl_layout.addWidget(self.conf_spin)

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

        # 結果顯示
        result_group = QGroupBox("辨識結果")
        result_layout = QVBoxLayout(result_group)
        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setFont(QFont("Consolas", 11))
        self.result_text.setMaximumHeight(150)
        result_layout.addWidget(self.result_text)
        layout.addWidget(result_group)

        self._image_path = settings.get("last_image_path")
        self._worker = None
        self._recognizer = None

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

    def save_settings(self):
        """將目前 UI 參數存入設定檔（由 MainWindow.closeEvent 呼叫）"""
        settings.set("predict_conf", self.conf_spin.value())

    def _get_recognizer(self):
        """取得或建立快取的辨識器（模型只載入一次，延遲載入 03_predict）"""
        if self._recognizer is None:
            predict_module = importlib.import_module("03_predict")
            self._recognizer = predict_module.LicensePlateRecognizer(
                plate_model_path=str(PLATE_MODEL_PATH),
                char_model_path=str(CHAR_MODEL_PATH),
                conf=self.conf_spin.value(),
            )
        else:
            self._recognizer.conf = self.conf_spin.value()
        return self._recognizer

    def start_predict(self):
        if not self._image_path:
            return

        if not PLATE_MODEL_PATH.exists() or not CHAR_MODEL_PATH.exists():
            QMessageBox.warning(self, "錯誤",
                                "找不到訓練好的模型，請先到「模型訓練」頁面完成訓練")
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
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
