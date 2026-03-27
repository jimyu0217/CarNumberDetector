# C# WinForms 開發通用規範

適用對象：Visual Studio + .NET Framework WinForms 專案。
此文件為跨專案共用規範，不含任何專案特定路徑或業務邏輯。

---

## 一、Designer 規範（`*.Designer.cs`）

`*.Designer.cs` 由 Visual Studio WinForms Designer 自動產生與維護。
手動編輯時必須嚴格遵守下列限制，否則 Designer 將無法正常開啟或會產生不可預期的行為。

### 允許的操作

| 操作 | 範例 |
|------|------|
| 控件欄位宣告 | `private System.Windows.Forms.Button btnOK;` |
| 在 `InitializeComponent` 內 `new` 控件 | `this.btnOK = new System.Windows.Forms.Button();` |
| 設定控件屬性 | `Location`、`Size`、`Anchor`、`Text`、`TabIndex`、`Enabled` 等 |
| 事件綁定 | `this.btnOK.Click += new System.EventHandler(this.btnOK_Click);` |
| 佈局掛起／恢復 | `SuspendLayout()` / `ResumeLayout(false)` |
| DataGridView / NumericUpDown 初始化 | `BeginInit()` / `EndInit()` |
| 靜態 Items 清單 | `comboBox.Items.AddRange(new object[] { "A", "B" })` — 限固定常數 |
| TableLayoutPanel 佈局定義 | `ColumnStyles.Add(...)` / `RowStyles.Add(...)` |

### 禁止的操作

- 任何迴圈（`for` / `foreach` / `while`）
- 任何條件判斷（`if` / `switch` / 三元運算子）
- 呼叫業務邏輯方法或服務層
- 存取資料庫、檔案系統或外部資源
- 依資料動態決定要建立幾個控件

> **原則**：Designer 只描述「靜態結構」，所有動態行為都屬於 code-behind。

---

## 二、Code-behind 規範（`*.cs`）

### 控件實例化

- 控件實例**不可**在 code-behind 中 `new`，應在 Designer 中宣告。
- 例外：`ContextMenuStrip` 等彈出式選單若無法在 Designer 內直接與目標控件（如 `DataGridView`）綁定，可在 code-behind 建立並指派。

### 動態資料填充

- `ComboBox`、`ListBox` 等的 `Items` 若為動態資料，需在建構子或 `Form.Load` 事件中填充，**不可**在 Designer 中硬寫資料。
- 若清單為固定常數（如列舉值），可放在 Designer 的 `Items.AddRange`。

### 命名慣例

| 項目 | 規則 | 範例 |
|------|------|------|
| 事件處理器 | `控件名稱_事件名稱` | `btnOK_Click`、`dgvData_CellEndEdit` |
| 私有欄位 | 底線前綴小駝峰 | `_dataController`、`_isEditMode` |
| 區域變數 | 小駝峰 | `rowIndex`、`columnName` |

---

## 三、控件佈局策略

| 需求 | 建議方案 |
|------|----------|
| 複雜表單欄位整齊對齊 | `TableLayoutPanel` |
| 相關控件邏輯分組 | `GroupBox` |
| 主要功能分頁切換 | `TabControl` + `TabPage` |
| 簡單水平／垂直排列 | `FlowLayoutPanel` |

**禁止**以絕對座標（固定 `Location`）堆疊大量控件。絕對座標在解析度變更或字型縮放時會錯位，且難以後期維護。

---

## 四、執行緒安全

WinForms 的 UI 控件**只能**在 UI 執行緒上存取。若有背景執行緒需要更新 UI：

```csharp
// 正確做法
if (control.InvokeRequired)
    control.Invoke(new Action(() => control.Text = value));
else
    control.Text = value;
```

若使用 `BackgroundWorker` 或 `Task`，透過 `ReportProgress` 或 `SynchronizationContext` 回到 UI 執行緒，不可直接在背景執行緒操作控件。

---

## 五、MSBuild 建置指令（通用參考）

```bash
# Release 建置
msbuild YourSolution.sln /p:Configuration=Release

# Debug 建置
msbuild YourSolution.sln /p:Configuration=Debug

# 指定目標框架（若 SDK-style csproj）
dotnet build -f net48 -c Release
```

---

## 六、思考框架參考

開發前建議依照 `LinusTorvaldsGuild.md` 的五層思考框架評估需求：

1. 數據結構分析
2. 特殊情況識別
3. 複雜度審查
4. 破壞性分析
5. 實用性驗證

> 真問題 → 最簡方案 → 零破壞性。
