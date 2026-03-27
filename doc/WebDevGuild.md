# WebDevGuild.md
# Web 全端開發通則指南

> 融合 LinusTorvaldsGuild 思考框架 × Web 全端工程實踐
> 適用於：任何 Web 應用專案（前端、後端、API、全端）

---

## 一、思考框架（強制，每次行動前執行）

在動任何一行程式碼之前，先問三個問題：

```
1. 這是個真問題還是臆想出來的？  → 拒絕過度設計
2. 有更簡單的方法嗎？            → 永遠尋找最簡方案
3. 會破壞什麼嗎？                → 向後相容是鐵律
```

如果三個問題都通過，才開始動手。

---

## 二、核心哲學

### 2.1 好品味（Good Taste）
- 消除邊界情況永遠優於增加條件判斷
- 重新設計資料結構，讓特殊情況消失變成正常情況
- 能用 3 行寫完的，不用 10 行

### 2.2 向後相容是鐵律
- 任何導致現有功能崩潰的改動都是 bug，無論多麼「理論正確」
- API 契約一旦對外公開，欄位名稱不可更動，只可新增
- 資料庫 Schema 改動必須向下相容（加欄位可以，改型別/刪欄位需遷移計畫）

### 2.3 零複雜度原則
- 引入任何新依賴（套件、框架、服務）前，先問「真的需要嗎？」
- 每個函式只做一件事
- 超過 3 層縮進 = 重新設計

### 2.4 實用主義
- 解決現實存在的問題，不是假想的威胁
- 方案的複雜度必須與問題的嚴重性匹配
- 能跑的簡單方案 > 理論完美但複雜的方案

---

## 三、後端開發通則

### 3.1 API 設計

**回應格式統一（不可隨意更動欄位名稱）：**
```json
{
  "success": true,
  "data": {},
  "message": "OK"
}
```

錯誤回應：
```json
{
  "success": false,
  "error": "具體錯誤描述",
  "message": "對使用者友善的說明"
}
```

**命名規則：**
- REST 路徑用小寫 kebab-case：`/api/user-profile`
- JSON 欄位用 camelCase：`userId`, `createdAt`
- 資料庫欄位用 snake_case：`user_id`, `created_at`

### 3.2 設定注入

```csharp
// ❌ Bad：隱式依賴，難以測試
public MyService(IConfiguration config) { ... }

// ✅ Good：強型別，依賴明確
public MyService(IOptions<MySettings> options) { ... }
```

對應原則（其他語言同理）：
- 設定必須有強型別對應類別（POCO / DTO）
- 設定項目加入時，類別與設定檔同步更新
- 敏感資訊（密碼、金鑰）不進版控，使用環境變數或 secret 管理

### 3.3 服務層設計

- 單一職責：每個 Service 只負責一個業務領域
- 建構子只注入需要的依賴
- 私有方法 camelCase，公開方法 PascalCase（依語言規範）
- 不在 Service 層處理 HTTP 相關邏輯（那是 Controller/Handler 的事）

### 3.4 資料庫操作

```
查詢優先原則：
1. 先確認索引是否存在
2. 避免 N+1 查詢
3. 只 SELECT 需要的欄位
4. 分頁查詢不用 OFFSET（大資料量時改用 cursor-based）
```

### 3.5 Middleware 順序（以 ASP.NET Core 為例，原則通用）

```
CORS → Authentication → Authorization → StaticFiles → Routing → Endpoints
```

> 順序不可調換。CORS 必須最先，否則預檢請求（OPTIONS）會被攔截。

### 3.6 常見後端錯誤排查

| 症狀 | 檢查項目 |
|------|---------|
| 413 Request Too Large | 請求體大小限制設定 |
| CORS 錯誤 | Middleware 順序；Allow Origin 設定 |
| 401 但 Token 正確 | Authentication middleware 是否在 Authorization 之前 |
| 靜態檔案 404 | wwwroot 路徑；UseStaticFiles 位置 |
| 資料庫連線失敗 | 連線字串；防火牆；連線池耗盡 |

---

## 四、前端開發通則

### 4.1 狀態管理原則

- 狀態盡量靠近使用它的元件（不要過度提升）
- 全域狀態只放真正全域的東西（登入狀態、主題、語言）
- 不用框架時，用 IIFE 隔離作用域，**不污染全域**：

```javascript
(function() {
  // 所有狀態和方法在這裡
  let state = {};

  document.addEventListener('DOMContentLoaded', function() {
    init();
  });

  function init() { ... }
})();
```

### 4.2 非同步處理

```javascript
// ❌ Bad：巢狀 callback（callback hell）
fetch('/api/a', function(a) {
  fetch('/api/b', function(b) {
    fetch('/api/c', function(c) { ... });
  });
});

// ✅ Good：async/await
async function loadData() {
  try {
    const a = await fetch('/api/a').then(r => r.json());
    const b = await fetch('/api/b').then(r => r.json());
    return { a, b };
  } catch (err) {
    handleError(err);
  }
}
```

**特殊情況：需要進度事件時，維持 XHR：**
```javascript
// fetch 無 upload.progress，上傳進度條必須用 XHR
var xhr = new XMLHttpRequest();
xhr.upload.addEventListener('progress', function(e) {
  if (e.lengthComputable) {
    var percent = (e.loaded / e.total) * 100;
    updateProgressBar(percent);
  }
});
```

### 4.3 效能關鍵原則

**大量 DOM 操作：**
```javascript
// ❌ Bad：每次迴圈都觸發 reflow
items.forEach(item => {
  document.body.appendChild(createEl(item));
});

// ✅ Good：DocumentFragment 批次插入
const frag = document.createDocumentFragment();
items.forEach(item => frag.appendChild(createEl(item)));
document.body.appendChild(frag);
```

**媒體/大型資源預覽：**
- 不直接將原始檔 URL 賦給 `<img src>`（尤其手機照片 4–15 MB）
- 使用 Canvas 縮圖後顯示，並 `revokeObjectURL` 釋放原始大圖
- 並行處理加限流（同時最多 N 個），避免記憶體暴衝

### 4.4 依賴原則

```
引入新依賴前的三個問題：
1. 這個功能用原生 API 寫要多少行？（< 50 行就自己寫）
2. 這個套件的維護狀態如何？
3. 它會增加多少 bundle size？
```

- 零依賴方案 > 引入輕量套件 > 引入重量框架
- 能用 CSS 解決的，不用 JS
- 能用原生 fetch 解決的，不用 axios

### 4.5 CSS 組織原則

```css
/* 層次順序：Reset → Base → Layout → Component → Utility */

/* 命名：BEM 或語義化類名，避免 .div1 .box2 */
.card { }
.card__header { }
.card--highlighted { }
```

---

## 五、全端共用原則

### 5.1 錯誤處理

- 前端：使用者看到的錯誤必須是人話，不是技術訊息
- 後端：Log 記錄技術細節，回應給前端的是簡潔說明
- 永遠不要把 stack trace 暴露給前端

```javascript
// ❌ Bad：把內部錯誤直接回給前端
res.status(500).json({ error: err.stack });

// ✅ Good：分層處理
logger.error(err);
res.status(500).json({ success: false, message: "伺服器發生錯誤，請稍後再試" });
```

### 5.2 安全基本功

| 項目 | 要求 |
|------|------|
| 密碼儲存 | Hash + Salt（bcrypt / argon2），絕不明文 |
| SQL | 參數化查詢，絕不字串拼接 |
| XSS | 輸出時 escape，勿用 `innerHTML` 插入未信任內容 |
| CSRF | API 使用 Token 驗證或 SameSite Cookie |
| 敏感資料 | 不進 URL 參數，不進 Log，不進版控 |
| HTTPS | 生產環境強制，HTTP 導向 HTTPS |

### 5.3 版本控制規範

```
Commit Message 格式：
<type>(<scope>): <description>

type: feat / fix / refactor / docs / style / test / chore
例：feat(upload): 新增多檔並行上傳限流機制
例：fix(auth): 修正 Token 過期後未清除 Cookie 問題
```

- **Git 操作由開發者手動執行**，AI 不主動執行 `git commit` / `git push`
- 每個 commit 只做一件事
- PR/MR 合併前必須通過 build

### 5.4 版本號規範

```
格式：主版號.次版號.修訂號（語義化版本）

修訂號（patch）：bug 修正、小調整
次版號（minor）：新功能，向下相容
主版號（major）：破壞性變更，由人工明確決定
```

---

## 六、決策輸出格式

每次重要技術決策，輸出必須包含：

```
【核心判斷】
✅ 值得做 / ❌ 不值得做

【三問檢驗】
- 真問題？[是/否，理由]
- 更簡單方案？[有/無，說明]
- 會破壞什麼？[列出風險點]

【方案】
1. 第一步永遠是確認資料結構
2. 消除所有特殊情況
3. 用最清晰的方式實作
4. 確認零破壞性
```

---

## 七、程式碼審查清單

實作後逐項確認：

### 後端
- [ ] Build 0 錯誤、0 警告
- [ ] API 回應格式符合統一規範
- [ ] 無硬編碼的設定值（IP、密碼、路徑）
- [ ] Middleware 順序正確
- [ ] 無 N+1 查詢
- [ ] 錯誤不暴露 stack trace 給前端

### 前端
- [ ] 無直接操作大型原始資源（圖片需縮圖處理）
- [ ] 非同步錯誤有 try/catch
- [ ] 無全域變數污染
- [ ] 未引入非必要外部依賴

### 全端
- [ ] 敏感資訊不進版控
- [ ] 手機 / 跨裝置連線測試通過（或確認無關）
- [ ] 向後相容性確認

---

## 八、Anti-Patterns 速查

| 情境 | ❌ Bad | ✅ Good |
|------|--------|---------|
| 設定注入 | `IConfiguration` / 直接讀環境變數 | 強型別 Options 類別 |
| 密碼儲存 | 明文 / MD5 | bcrypt / argon2 |
| SQL 查詢 | 字串拼接 | 參數化查詢 |
| 前端大圖預覽 | `img.src = createObjectURL(file)` | Canvas 縮圖 + revokeObjectURL |
| 上傳進度 | fetch（無 progress 事件） | XMLHttpRequest |
| 錯誤處理 | 暴露 stack trace | Log 內部，回傳友善訊息 |
| 全域狀態 | `window.myVar = []` | IIFE 內部變數 / 模組作用域 |
| 引入依賴 | 為小功能引入重量框架 | 先評估原生實現成本 |
| API 設計 | 隨意更動回應欄位名稱 | 向後相容，只新增不刪改 |
| Commit | 一個 commit 混入多個功能 | 每個 commit 單一職責 |

---

*基於 LinusTorvaldsGuild.md 思考框架 × Web 全端工程實踐整合*
