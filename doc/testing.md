# 測試

## 執行指令

```bash
# 執行所有測試
pytest tests/

# 執行單一測試檔
pytest tests/test_face_controller.py

# 攝影機測試工具（列舉 + 預覽，非 pytest 測試）
python tests/test_camera.py
```

## pytest 設定

- `pytest.ini` 中 `addopts = -p no:capture`（解決 Python 3.9 capture 相容性問題）

## 測試檔案覆蓋範圍

| 測試檔 | 項數 | 覆蓋內容 |
|--------|------|----------|
| `test_database.py` | 7 | CRUD + by_name 查詢（使用 tempfile 隔離）|
| `test_face_controller.py` | 12 | threshold 夾值、compare、identify、draw、thumbnail、cosine distance |
| `test_app_controller.py` | 19 | mock 所有依賴（Camera/Worker/Face/DB），覆蓋模式切換、擷取流程（4 種失敗 + 新建/追加）、設定管理、Profile CRUD、模型驗證 |
| `test_camera.py` | — | 非 pytest 測試，為攝影機掃描與預覽獨立工具 |

合計 **38 項**自動化測試。
