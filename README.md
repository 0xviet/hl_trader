# 🚀 Hyperliquid Mainnet Trading Tool

Tool giao dịch Hyperliquid Perpetuals với đầy đủ tính năng:
- 📊 Giá realtime, Orderbook, Funding Rate
- 🔥 Market / Limit / TP-SL Orders
- 👤 Quản lý tài khoản, vị thế, lệnh chờ

---

## ⚙️ Cài đặt

### Bước 1: Cài Python dependencies
```bash
cd hl_trader
pip install -r requirements.txt
```

### Bước 2: Cấu hình config.json
Mở file `config.json` và điền thông tin:
```json
{
    "private_key": "0xYOUR_PRIVATE_KEY_HERE",
    "default_leverage": 5,
    "default_symbols": ["BTC", "ETH", "SOL"]
}
```

> ⚠️ **BẢO MẬT:** Không bao giờ share file config.json.
> Thêm `config.json` vào `.gitignore` nếu dùng Git.

### Bước 3: Chạy tool
```bash
python hl_trader.py
```

---

## 🔑 Lấy Private Key

Hyperliquid dùng **ví Ethereum** (EVM). Bạn có thể dùng:

| Ví | Cách lấy private key |
|---|---|
| MetaMask | Settings → Security → Export Private Key |
| Rabby | ... → Export Private Key |
| Phantom | Settings → Export Private Key |

> 💡 **Khuyến nghị:** Tạo ví riêng chỉ dùng cho Hyperliquid, nạp đúng số tiền cần dùng.

---

## 📖 Chức năng

| # | Chức năng | Mô tả |
|---|---|---|
| 1 | Giá realtime | Xem giá BTC/ETH/SOL và các coin khác |
| 2 | Orderbook | Bids/Asks theo độ sâu tùy chỉnh |
| 3 | Funding Rate | Funding 8h + quy annualized |
| 4 | Live Watch | Theo dõi giá tự động cập nhật 3s |
| 5 | Tài khoản | Số dư, equity, vị thế đang mở |
| 6 | Lệnh chờ | Danh sách open orders |
| 7 | Market Order | Đặt lệnh khớp ngay theo giá thị trường |
| 8 | Limit Order | Đặt lệnh chờ theo giá chỉ định |
| 9 | TP / SL | Take Profit và Stop Loss tự động |
| 10 | Hủy lệnh | Cancel theo Order ID |
| 11 | Đóng vị thế | Market close toàn bộ vị thế |
| 12 | Leverage | Cài đòn bẩy Cross/Isolated |

---

## 🛡️ Lưu ý an toàn

1. **Chỉ nạp số vốn bạn sẵn sàng mất** vào ví trading
2. Luôn đặt **Stop Loss** trước khi vào lệnh
3. Test với **vị thế nhỏ** trước khi scale up
4. Kiểm tra **Funding Rate** trước khi giữ lệnh qua đêm
5. Hyperliquid **không có bảo hiểm** như sàn CEX

---

## 🐛 Lỗi thường gặp

| Lỗi | Giải pháp |
|---|---|
| `Private key không hợp lệ` | Kiểm tra key bắt đầu bằng `0x` và đủ 66 ký tự |
| `Không lấy được giá` | Kiểm tra kết nối internet |
| `Insufficient margin` | Nạp thêm USDC vào tài khoản |
| `Order rejected` | Kiểm tra size tối thiểu (BTC min ~0.001) |
