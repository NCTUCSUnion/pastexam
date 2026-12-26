<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://github.com/user-attachments/assets/2950f4b0-f11d-46e4-98fb-28c0e701dcbc">
    <source media="(prefers-color-scheme: light)" srcset="https://github.com/user-attachments/assets/6125c7f1-5e26-4cfc-93dc-67a77720011d">
    <img alt="Pastexam banner" src="https://github.com/user-attachments/assets/6125c7f1-5e26-4cfc-93dc-67a77720011d">
  </picture>
  <h3>交大資工考古題系統</h3>
  <a href="https://github.com/NCTUCSUnion/pastexam/actions/workflows/main.yml"><img alt="CI/CD Pipeline" src="https://img.shields.io/github/actions/workflow/status/NCTUCSUnion/pastexam/main.yml?label=CI%2FCD%20Pipeline"></a>
  <a href="https://github.com/NCTUCSUnion/pastexam/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/NCTUCSUnion/pastexam?label=Release&color=mediumseagreen"></a>
  <img alt="Users" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fpastexam.nctucsunion.me%2Fapi%2Fstatistics&query=%24.data.totalUsers&label=Users">
  <img alt="Downloads" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fpastexam.nctucsunion.me%2Fapi%2Fstatistics&query=%24.data.totalDownloads&label=Downloads&color=darkcyan">
</div>

---

## 簡介
<p>
  交大資工考古題系統由交大資工系學會開發與維護，旨在彙整並整理課程相關的歷年考試資料（題目、解答與參考內容），協助同學更有效率地進行考試準備。因應使用人數成長與功能擴充需求，本系統重新設計並優化整體架構與使用體驗，使資料搜尋、線上預覽與討論交流更加直覺、流暢。
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/NCTUCSUnion/pastexam/umami/umami-dark.png">
    <img src="https://raw.githubusercontent.com/NCTUCSUnion/pastexam/umami/umami.png" alt="Usage analytics" width="820">
  </picture>
</p>

## 功能特色
* **搜尋與篩選**：可跨課程搜尋考古題，並依年份、教授、類型與是否附解答篩選。
* **線上預覽與討論**：無需下載即可瀏覽 PDF，並於同一畫面交流討論。
* **上傳與附件**：可上傳考古題 PDF 與相關附件，系統會提醒重複的檔案，並自動壓縮、校正頁面方向及辨識文字。
* **批次下載**：一次勾選多份考古題，下載成一個壓縮檔。
* **收藏與最近看過**：保留常用的考古題，方便再次開啟。
* **訂閱與推播通知**：可將網站安裝至裝置，接收系統公告與訂閱課程的新考古題通知。
* **問題回報**：可回報考古題有誤、考古題缺失與網站問題，並查看處理結果。
* **管理後台**：管理課程、使用者與公告，處理待處理事項，並檢視操作紀錄與系統狀態。

## 介面預覽
### 搜尋介面
<p align="center">
  <img src="docs/screenshots/search.webp" width="100%" />
</p>

### 文件預覽與討論區
<p align="center">
  <img src="docs/screenshots/preview-forum.webp" width="100%" />
</p>

## 使用技術

| 分類 | 技術 |
| :--- | :--- |
| **前端** | Vue 3、Vite、PrimeVue、Tailwind CSS、PDF.js |
| **後端** | Python、FastAPI、SQLModel、Alembic、ARQ |
| **資料庫 / 快取** | PostgreSQL、Redis |
| **物件儲存** | RustFS（S3 相容） |
| **檔案處理** | OCRmyPDF、ClamAV |
| **反向代理** | Nginx |
| **DevOps / CI** | Docker Compose、GitHub Actions |

## 本地開發

### 1. 複製專案
```bash
git clone git@github.com:NCTUCSUnion/pastexam.git
cd pastexam
```

### 2. 設定環境變數
```bash
# Docker Compose（Postgres / RustFS）使用的環境變數
cp docker/.env.example docker/.env

# 後端與前端各自的環境變數
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

`backend/.env` 的 `SECRET_KEY` 為必填，可使用 `openssl rand -hex 32` 產生。以下功能未設定時不會啟用，其餘部分仍可正常使用：

| 功能 | 設定（`backend/.env`） |
| :--- | :--- |
| NYCU 登入 | `OAUTH_CLIENT_ID`、`OAUTH_CLIENT_SECRET` |
| Google 登入 | `GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET` |
| 上傳檔案掃毒 | `CLAMAV_HOST`，啟動時需在 `up` 前加上 `--profile clamav` |
| 推播通知 | `VAPID_PRIVATE_KEY` |

### 3. 啟動開發環境
```bash
docker compose -f docker/docker-compose.dev.yml build
docker compose -f docker/docker-compose.dev.yml up -d -V
```

更新專案後，請重新執行這兩個指令。

> 開發網站連結：`http://localhost:8080`，預設管理員帳號與密碼皆為 `admin`。
>
> 右下角的「Invalid PrimeUI License」標籤屬正常現象，不影響開發。

## 參與貢獻
我們歡迎任何形式的貢獻與回饋，包含錯誤回報與功能建議：
1. 使用上的問題與建議請登入網站後由「問題回報」送出；程式相關討論請至 [Issues](https://github.com/NCTUCSUnion/pastexam/issues)。
2. Fork 此專案並建立功能分支。
3. 提交 Pull Request 供維護者審查。

## 授權
本專案採用 [MIT License](LICENSE) 授權。

---

<p align="center">
  Made with ❤️ by <a href="https://github.com/NCTUCSUnion">NCTUCSUnion</a>
</p>
