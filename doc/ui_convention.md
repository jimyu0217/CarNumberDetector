# PySide6 UI 程式撰寫規範
> 本規範改編自 C# 程式撰寫規則，適用於 PySide6 純 Python UI 開發。

---

## 技術環境

- **框架**：PySide6
- **語言**：Python 3.10+
- **UI 方式**：純 Python 代碼（不使用 Qt Designer）

---

## 1. 命名規範

### 1.1 有意義的名稱
所有物件（類別、方法、屬性、變數、Signal 等），一律採明確名稱命名，名稱需清楚表明用途。迴圈專用的短暫變數（`i`, `j`）除外。

### 1.2 命名風格對照

| 對象 | C# 規則 | Python / PySide6 對應 | 範例 |
|------|---------|----------------------|------|
| 類別 | PascalCase | PascalCase | `ProductView`, `UserListPanel` |
| 方法 | camelCase（首字小寫） | snake_case | `get_customer_list()`, `update_display()` |
| 區域變數 | camelCase | snake_case | `run_times = 0` |
| 方法參數 | camelCase | snake_case | `def run(self, run_times)` |
| 私有欄位 | `_camelCase` | `_snake_case` | `self._customer` |
| 常數 | `ALL_CAPS` | `ALL_CAPS` | `MAX_SOCKET_COUNT = 16` |
| Signal | `On` 開頭 + 事件主體 | snake_case，描述動作 | `data_loaded`, `status_changed` |

---

## 2. 類別規範

### 2.1 以角色命名
類別以實際代表的角色命名，首字母大寫（PascalCase）。

```python
class Product:       # 一般類別
class Customer:      # 一般類別
class BaseView:      # 基底類別（加 Base 後綴）
```

### 2.2 加上後綴
明確用途的類別加上後綴（角色名稱 + 修飾字）。

```python
class SettingsDialog(QDialog):       # 對話視窗
class UserListPanel(QWidget):        # 面板
class MainWindow(QMainWindow):       # 主視窗
class ReportController:              # 控制器
```

### 2.3 基底類別加 Base
基底（父）類別字尾加上 `Base`。

```python
class ViewBase(QWidget):
    pass

class DialogBase(QDialog):
    pass
```

### 2.4 介面/抽象用 ABC
Python 以 `abc.ABC` 取代 C# 的 `interface`，命名與類別相同，可加 `Base` 或語意後綴。

```python
from abc import ABC, abstractmethod

class DataProviderBase(ABC):
    @abstractmethod
    def get_data(self): ...
```

---

## 3. 變數與屬性規範

### 3.1 私有欄位
- 一律為私有（不對外暴露）
- 命名以底線 `_` 開頭，後接 snake_case

```python
self._customer = None
self._is_running = False
```

### 3.2 屬性（Property）
- 使用 `@property` 裝飾器
- 命名為 snake_case（首字母小寫）

```python
@property
def container_name(self):
    return self._name

@container_name.setter
def container_name(self, value):
    self._name = value
```

### 3.3 容器命名
| 容器類型 | 後綴 | 範例 |
|---------|------|------|
| `list` | `_list` | `customer_id_list` |
| `dict` | `_table` | `customer_id_name_table` |
| `queue.Queue` | `_queue` | `operation_task_queue` |
| `set` | `_set` | `active_user_set` |

### 3.4 常數
全大寫字母，單字間加底線 `_`，放在類別或模組頂部。

```python
MAX_SOCKET_COUNT = 16
MIN_EXECUTION_TIMES = 10
DEFAULT_TIMEOUT_MS = 3000
```

---

## 4. 方法規範

### 4.1 命名格式
- snake_case
- 以明確的「動詞 + 受詞」表達方法做的事

```python
def get_customer_id_list(self): ...
def update_status_display(self): ...
def clear_input_fields(self): ...
def validate_form_data(self): ...
```

### 4.2 單一職責
一個方法只專心做一件事，複合式邏輯應拆成子方法。

```python
# ❌ 不好
def submit(self):
    # 驗證、存資料、更新 UI、發通知 全混在一起

# ✅ 好
def submit(self):
    if not self._validate_form():
        return
    self._save_data()
    self._refresh_view()
```

### 4.3 `__init__` 只做初始化
`__init__` 只呼叫初始化子方法，不寫具體邏輯。

```python
def __init__(self, parent=None):
    super().__init__(parent)
    self._init_ui()
    self._init_data()
    self._connect_signals()
```

---

## 5. Signal / Slot 規範

### 5.1 Signal 命名
- 描述「發生了什麼事」，使用過去式或 ing 形式
- snake_case

```python
from PySide6.QtCore import Signal

class UserListView(QWidget):
    user_selected = Signal(int)       # 傳出 user_id
    data_loaded = Signal(list)
    status_changed = Signal(str)
    operation_failed = Signal(str)    # 傳出錯誤訊息
```

### 5.2 Slot 方法命名
格式：`觸發物件名稱 + _ + 動作描述`，首字母小寫。

```python
# 對應 C# 的 Flash300_OnProgrammerStatusReceived
def btn_save_clicked(self): ...
def table_user_selection_changed(self): ...
def timer_refresh_timeout(self): ...
```

### 5.3 Signal 連接集中管理
所有 connect 統一放在 `_connect_signals()` 方法內。

```python
def _connect_signals(self):
    self.btn_save.clicked.connect(self.btn_save_clicked)
    self.btn_cancel.clicked.connect(self.close)
    self.table_view.selectionModel().selectionChanged.connect(
        self.table_user_selection_changed
    )
```

---

## 6. 控制項（Widget）縮寫命名

依照原 C# 控制項縮寫規則，對應至 PySide6 的 Widget：

| 序號 | PySide6 Widget | 縮寫 | 範例 |
|------|---------------|------|------|
| 1 | `QPushButton` | `btn` | `btn_lot_start` |
| 2 | `QCheckBox` | `chk` | `chk_enable_alignment` |
| 3 | `QComboBox` | `cbx` | `cbx_cycle_select` |
| 4 | `QMenu` / `QMenuBar` | `menu` | `menu_file` |
| 5 | `QGroupBox` | `gbx` | `gbx_motion_axis` |
| 6 | `QScrollBar`（水平） | `hsr` | `hsr_threshold` |
| 7 | `QLabel` | `lbl` | `lbl_container` |
| 8 | `QListWidget` | `lsb` | `lsb_handler` |
| 9 | `QSpinBox` / `QDoubleSpinBox` | `spn` | `spn_space` |
| 10 | `QFrame` / `QWidget`（Panel） | `pnl` | `pnl_step1` |
| 11 | `QRadioButton` | `rdo` | `rdo_speed_high` |
| 12 | `QLineEdit` | `txt` | `txt_lot_name` |
| 13 | `QScrollBar`（垂直） | `vsr` | `vsr_history_page` |
| 14 | `QTableView` / `QTableWidget` | `tbl` | `tbl_user_list` |
| 15 | `QTreeView` / `QTreeWidget` | `tree` | `tree_file_system` |
| 16 | `QTabWidget` | `tab` | `tab_main` |
| 17 | `QTextEdit` / `QPlainTextEdit` | `txe` | `txe_log_output` |
| 18 | `QProgressBar` | `pbr` | `pbr_loading` |
| 19 | `QSlider` | `sld` | `sld_volume` |
| 20 | `QStackedWidget` | `stk` | `stk_pages` |
| 21 | `QLayout`（各種） | `layout` | `layout_main`, `layout_toolbar` |

---

## 7. 排版規範

### 7.1 類別內成員排列順序
1. 類別常數（Class-level constants）
2. Signal 定義
3. `__init__`
4. 屬性（`@property`）
5. 公開方法（Public methods）
6. 私有初始化方法（`_init_ui`, `_init_data`, `_connect_signals`）
7. 私有方法（`_xxx`）
8. Slot 方法（`_xxx_clicked`, `_xxx_changed`）
9. 覆寫方法（`closeEvent`, `resizeEvent` 等）

### 7.2 方法呼叫順序
若方法 A 呼叫方法 B，則方法 B 應在方法 A 的下方，便於閱讀。

### 7.3 註解規範
- 命名已能表達意圖時，不需要多餘的註解
- 公開方法以 docstring 說明用途、參數、回傳值
- 複雜邏輯才加行內說明

```python
def get_filtered_users(self, role: str) -> list:
    """
    依角色篩選使用者列表。

    Args:
        role: 使用者角色字串（e.g., 'admin', 'operator'）

    Returns:
        符合條件的使用者 list
    """
    ...
```

---

## 8. 錯誤處理規範

### 8.1 Try / Except / Finally
關鍵操作必須加上錯誤處理，`except` 不可留空。

```python
def load_data(self):
    try:
        data = self._data_service.fetch()
        self._update_table(data)
    except ConnectionError as e:
        self.show_error(f"連線失敗：{e}")
    except Exception as e:
        self.show_error(f"未預期錯誤：{e}")
    finally:
        self.set_loading(False)
```

### 8.2 防禦性程式設計
- 盡可能使用強型別（Type Hints）
- 提前驗證輸入，不讓錯誤往深層傳遞

```python
def set_user_id(self, user_id: int) -> None:
    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError(f"無效的 user_id：{user_id}")
    self._user_id = user_id
```

---

## 9. 給 Claude 的對話模板

每次開啟新對話，貼上以下內容作為上下文：

```
我正在開發一個 PySide6 中型應用（多視窗，純 Python UI）。
請依照我的 ui_convention.md 規範產生代碼。

重點規則：
- 類別：PascalCase，視窗加後綴（View/Dialog/Panel）
- 方法：snake_case，動詞+受詞命名
- Widget 命名：縮寫前綴（btn_, lbl_, txt_, cbx_ 等）
- __init__ 只呼叫 _init_ui() / _init_data() / _connect_signals()
- Signal 統一在 _connect_signals() 連接
- 請只輸出需要新增或修改的方法，不要重寫整個類別
```
