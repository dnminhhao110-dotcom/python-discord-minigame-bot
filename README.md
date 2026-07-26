# 🎰 Discord Casino & Economy Bot

Một mã nguồn Bot Discord giải trí hoàn chỉnh được viết bằng **Python**, sử dụng thư viện `discord.py` (phiên bản hỗ trợ Slash Commands) và `aiosqlite` để quản lý cơ sở dữ liệu bất đồng bộ mượt mà.

---

## ✨ Tính năng nổi bật

* **Hệ thống kinh tế (Economy):**
  * Khởi tạo tài khoản nhận vốn (`/taotaikhoan`).
  * Điểm danh hàng ngày nhận thưởng cộng dồn chuỗi `streak` (`/daily`).
  * Chuyển tiền giữa các người chơi có trừ phí tự động dồn vào quỹ (`/chuyentien`).
  * Tính năng cướp tiền mạo hiểm có tỷ lệ rủi ro/phạt (`/cuoptien`).
* **Minigames tập thể (Interactive Views & Modals):**
  * **Tài Xỉu (`/taixiu`):** Hỗ trợ đếm ngược thời gian, chống gian lận cược nhiều cửa, cơ chế nổ hũ Jackpot khi ra bão 3 viên xí ngầu giống nhau.
  * **Bầu Cua (`/baucua`):** Cho phép người chơi rải cược nhiều ô, tự động tính tổng lãi/lỗ gộp chi tiết.
  * **Đua Thú (`/duathu`):** Đua kịch tính giữa các con vật với tỷ lệ thưởng gấp 3.5 lần.
* **Minigames cá nhân:**
  * **Slots (`/slots`):** Máy xèng may mắn với cơ chế nhân thưởng Jackpot hoặc mấp mé.
  * **Coinflip (`/coinflip`):** Lật xu 50-50 cùng nhà cái.

---

## 🛠️ Công nghệ sử dụng
* **Python** (3.8+)
* **discord.py** (Thư viện tương tác với API Discord)
* **aiosqlite** (Thao tác với cơ sở dữ liệu SQLite bất đồng bộ)
* **python-dotenv** (Quản lý biến môi trường bảo mật)

---

