# Python 程式碼風格

## 型別標註

- 使用 `Optional[X]` 而非 `X | None`（相容 Python 3.9）
- **禁止** `from __future__ import annotations`，會破壞 PySide6 Signal 定義

## 自動套用的 Skill 規則

遇到 Python 程式碼時，自動套用以下 skills 中定義的規則：

| Skill | 涵蓋範圍 |
|-------|----------|
| `pyside6-ui` | Signal/Slot、MVC 分離、Widget 命名前綴 |
| `opencv-face` | OpenCV YuNet/SFace 人臉偵測辨識 |
| `opencv-camera` | 攝影機操作、BGR/RGB 轉換 |
| `tinydb-database` | CRUD、查詢、numpy 序列化 |
| `pyinstaller-packaging` | spec 檔、資源路徑處理 |
