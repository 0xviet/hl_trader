#!/usr/bin/env python3
"""
========================================================
  Hyperliquid Mainnet Trading Tool
  Hỗ trợ: Giá thời gian thực | Orderbook | Funding Rate
           Market/Limit/TP-SL Orders | Quản lý vị thế
========================================================
"""

import json
import os
import sys
import time
from datetime import datetime
from typing import Optional

try:
    from colorama import Fore, Style, init
    init(autoreset=True)
    HAS_COLOR = True
except ImportError:
    HAS_COLOR = False
    class Fore:
        GREEN = RED = YELLOW = CYAN = MAGENTA = WHITE = RESET = ""
    class Style:
        BRIGHT = RESET_ALL = ""

try:
    from tabulate import tabulate
    HAS_TABULATE = True
except ImportError:
    HAS_TABULATE = False

from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
from hyperliquid.utils import constants
from eth_account import Account
from eth_account.signers.local import LocalAccount


# ─── CONFIG ──────────────────────────────────────────────────────────────────

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")
MAINNET_URL = constants.MAINNET_API_URL  # https://api.hyperliquid.xyz

def load_config() -> dict:
    if not os.path.exists(CONFIG_FILE):
        print(f"{Fore.RED}❌ Không tìm thấy config.json. Tạo file config.json trước!")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    if cfg.get("private_key", "").startswith("0xYOUR"):
        print(f"{Fore.RED}❌ Chưa điền private key vào config.json!")
        sys.exit(1)
    return cfg


# ─── DISPLAY HELPERS ─────────────────────────────────────────────────────────

def clear():
    os.system("cls" if os.name == "nt" else "clear")

def header(title: str):
    line = "═" * 55
    print(f"\n{Fore.CYAN}{Style.BRIGHT}{line}")
    print(f"  {title}")
    print(f"{line}{Style.RESET_ALL}")

def ok(msg):   print(f"{Fore.GREEN}✅ {msg}")
def err(msg):  print(f"{Fore.RED}❌ {msg}")
def warn(msg): print(f"{Fore.YELLOW}⚠️  {msg}")
def note(msg): print(f"{Fore.CYAN}ℹ️  {msg}")

def fmt_price(p, decimals=2): return f"{float(p):,.{decimals}f}"
def fmt_pnl(p):
    p = float(p)
    color = Fore.GREEN if p >= 0 else Fore.RED
    sign = "+" if p >= 0 else ""
    return f"{color}{sign}{p:,.2f}{Style.RESET_ALL}"


# ─── MARKET DATA ─────────────────────────────────────────────────────────────

def get_mid_price(info: Info, coin: str) -> Optional[float]:
    """Lấy giá mid từ all_mids."""
    try:
        mids = info.all_mids()
        price = mids.get(coin)
        return float(price) if price else None
    except Exception as e:
        err(f"Không lấy được giá: {e}")
        return None

def show_prices(info: Info, symbols: list):
    """Hiển thị bảng giá realtime cho nhiều coin."""
    header("📊 GIÁ THỜI GIAN THỰC")
    try:
        mids = info.all_mids()
        meta = info.meta()
        universe = {m["name"]: m for m in meta["universe"]}

        rows = []
        for coin in symbols:
            price = mids.get(coin)
            if price:
                sz_dec = universe.get(coin, {}).get("szDecimals", 3)
                rows.append([
                    f"{Fore.YELLOW}{coin}-PERP{Style.RESET_ALL}",
                    f"{Fore.WHITE}{fmt_price(price, 2)}{Style.RESET_ALL}",
                    f"$",
                    f"szDec={sz_dec}"
                ])
            else:
                rows.append([f"{coin}-PERP", "N/A", "", ""])

        if HAS_TABULATE:
            print(tabulate(rows, headers=["Symbol", "Giá (USDC)", "", "Info"],
                           tablefmt="rounded_outline"))
        else:
            for r in rows:
                print(f"  {r[0]:15s} {r[1]:>15s}")

        print(f"\n  ⏰ Cập nhật: {datetime.now().strftime('%H:%M:%S')}")
    except Exception as e:
        err(f"Lỗi lấy giá: {e}")

def show_orderbook(info: Info, coin: str, depth: int = 10):
    """Hiển thị orderbook (bids/asks)."""
    header(f"📖 ORDERBOOK  {coin}-PERP  (depth={depth})")
    try:
        book = info.l2_snapshot(coin)
        bids = book.get("levels", [[], []])[0][:depth]
        asks = book.get("levels", [[], []])[1][:depth]

        print(f"  {'ASK (Bán)':>25}  {'BID (Mua)':<25}")
        print(f"  {'Giá':>12} {'KL':>10}   {'Giá':<12} {'KL':<10}")
        print(f"  {'─'*24}   {'─'*24}")

        max_rows = max(len(bids), len(asks))
        for i in range(min(max_rows, depth)):
            ask_str = ""
            bid_str = ""
            if i < len(asks):
                a = asks[i]
                ask_str = f"{Fore.RED}{float(a['px']):>12.2f}{Style.RESET_ALL} {float(a['sz']):>10.4f}"
            if i < len(bids):
                b = bids[i]
                bid_str = f"{Fore.GREEN}{float(b['px']):<12.2f}{Style.RESET_ALL} {float(b['sz']):<10.4f}"
            print(f"  {ask_str}   {bid_str}")

        # Spread
        if bids and asks:
            best_bid = float(bids[0]["px"])
            best_ask = float(asks[0]["px"])
            spread = best_ask - best_bid
            spread_pct = (spread / best_bid) * 100
            print(f"\n  Spread: {Fore.YELLOW}{spread:.4f}{Style.RESET_ALL} ({spread_pct:.4f}%)")

    except Exception as e:
        err(f"Lỗi orderbook: {e}")

def show_funding_rates(info: Info, symbols: list):
    """Hiển thị funding rate cho các coin."""
    header("💰 FUNDING RATE")
    try:
        ctx = info.meta_and_asset_ctxs()
        universe = ctx[0]["universe"]
        ctxs = ctx[1]

        name_to_idx = {u["name"]: i for i, u in enumerate(universe)}

        rows = []
        for coin in symbols:
            idx = name_to_idx.get(coin)
            if idx is None:
                continue
            c = ctxs[idx]
            funding = float(c.get("funding", 0))
            oi = float(c.get("openInterest", 0))
            mark = float(c.get("markPx", 0))

            annual = funding * 24 * 365 * 100
            color = Fore.GREEN if funding >= 0 else Fore.RED
            rows.append([
                f"{Fore.YELLOW}{coin}-PERP{Style.RESET_ALL}",
                f"{color}{funding*100:.6f}%{Style.RESET_ALL}",
                f"{color}{annual:+.2f}%/năm{Style.RESET_ALL}",
                f"${mark:,.2f}",
                f"{oi:,.2f}",
            ])

        if HAS_TABULATE:
            print(tabulate(rows,
                headers=["Symbol", "Funding/8h", "Annual %", "Mark Price", "Open Interest"],
                tablefmt="rounded_outline"))
        else:
            for r in rows:
                print("  " + "  ".join(r))

        print(f"\n  ⏰ {datetime.now().strftime('%H:%M:%S')} | Funding thanh toán mỗi 8 giờ")
    except Exception as e:
        err(f"Lỗi funding: {e}")


# ─── ACCOUNT INFO ─────────────────────────────────────────────────────────────

def show_account(info: Info, address: str):
    """Hiển thị số dư và vị thế đang mở."""
    header(f"👤 TÀI KHOẢN  {address[:10]}...")
    try:
        state = info.user_state(address)

        # Margin summary
        ms = state.get("marginSummary", {})
        print(f"\n  {'Số dư tổng (USDC):':<30} {Fore.GREEN}{fmt_price(ms.get('accountValue', 0))}{Style.RESET_ALL}")
        print(f"  {'Equity:':<30} {fmt_price(ms.get('accountValue', 0))}")
        print(f"  {'Ký quỹ đã dùng:':<30} {fmt_price(ms.get('totalMarginUsed', 0))}")
        print(f"  {'Vị thế danh nghĩa:':<30} {fmt_price(ms.get('totalNtlPos', 0))}")

        # Positions
        positions = state.get("assetPositions", [])
        open_pos = [p for p in positions if float(p["position"]["szi"]) != 0]

        if not open_pos:
            print(f"\n  {Fore.YELLOW}Không có vị thế nào đang mở.{Style.RESET_ALL}")
        else:
            print(f"\n  {Fore.CYAN}── VỊ TRÍ ĐANG MỞ ──{Style.RESET_ALL}")
            rows = []
            for ap in open_pos:
                pos = ap["position"]
                coin = pos["coin"]
                szi = float(pos["szi"])
                entry = float(pos["entryPx"]) if pos.get("entryPx") else 0
                unrealized = float(pos.get("unrealizedPnl", 0))
                liq = pos.get("liquidationPx", "N/A")
                direction = f"{Fore.GREEN}LONG{Style.RESET_ALL}" if szi > 0 else f"{Fore.RED}SHORT{Style.RESET_ALL}"

                rows.append([
                    f"{Fore.YELLOW}{coin}{Style.RESET_ALL}",
                    direction,
                    f"{abs(szi):.4f}",
                    f"${entry:,.2f}",
                    fmt_pnl(unrealized),
                    f"${float(liq):,.2f}" if liq != "N/A" else "N/A"
                ])

            if HAS_TABULATE:
                print(tabulate(rows,
                    headers=["Coin", "Side", "Size", "Entry", "Unrealized PnL", "Liq. Price"],
                    tablefmt="rounded_outline"))
            else:
                for r in rows:
                    print("  " + "  ".join(r))

    except Exception as e:
        err(f"Lỗi lấy tài khoản: {e}")


# ─── ORDER MANAGEMENT ─────────────────────────────────────────────────────────

def show_open_orders(info: Info, address: str):
    """Hiển thị các lệnh đang chờ."""
    header("📋 LỆNH ĐANG CHỜ (Open Orders)")
    try:
        orders = info.open_orders(address)
        if not orders:
            warn("Không có lệnh nào đang chờ.")
            return

        rows = []
        for o in orders:
            side_color = Fore.GREEN if o["side"] == "B" else Fore.RED
            side_str = f"{side_color}{'BUY' if o['side'] == 'B' else 'SELL'}{Style.RESET_ALL}"
            rows.append([
                o.get("oid"),
                f"{Fore.YELLOW}{o['coin']}{Style.RESET_ALL}",
                side_str,
                o.get("orderType", "Limit"),
                f"${float(o['limitPx']):,.4f}",
                f"{float(o['sz']):.4f}",
                f"{float(o.get('origSz', o['sz'])) - float(o['sz']):.4f}",
            ])

        if HAS_TABULATE:
            print(tabulate(rows,
                headers=["Order ID", "Coin", "Side", "Type", "Price", "Còn lại", "Đã fill"],
                tablefmt="rounded_outline"))
        else:
            for r in rows:
                print("  ".join(str(x) for x in r))

    except Exception as e:
        err(f"Lỗi lấy lệnh: {e}")


# ─── TRADING ACTIONS ─────────────────────────────────────────────────────────

def place_market_order(exchange: Exchange, info: Info, address: str):
    """Đặt lệnh Market."""
    header("🚀 ĐẶT LỆNH MARKET")

    coin = input(f"  {Fore.CYAN}Coin (VD: BTC, ETH, SOL): {Style.RESET_ALL}").strip().upper()
    if not coin:
        warn("Bỏ qua.")
        return

    # Hiện giá hiện tại
    price = get_mid_price(info, coin)
    if price:
        print(f"  Giá hiện tại {coin}: {Fore.YELLOW}${price:,.2f}{Style.RESET_ALL}")

    side_input = input(f"  {Fore.CYAN}Side (b=BUY / s=SELL): {Style.RESET_ALL}").strip().lower()
    is_buy = side_input in ["b", "buy", "mua", "long"]

    size_str = input(f"  {Fore.CYAN}Số lượng ({coin}): {Style.RESET_ALL}").strip()
    try:
        size = float(size_str)
    except ValueError:
        err("Số lượng không hợp lệ.")
        return

    side_label = f"{Fore.GREEN}MUA (LONG){Style.RESET_ALL}" if is_buy else f"{Fore.RED}BÁN (SHORT){Style.RESET_ALL}"
    print(f"\n  Xác nhận: {side_label} {size} {coin} @ Market")
    if price:
        est_value = size * price
        print(f"  Giá trị ước tính: ${est_value:,.2f} USDC")

    confirm = input(f"\n  {Fore.YELLOW}Xác nhận? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        warn("Đã hủy.")
        return

    try:
        print("  Đang gửi lệnh...")
        result = exchange.market_open(coin, is_buy, size)
        if result.get("status") == "ok":
            statuses = result.get("response", {}).get("data", {}).get("statuses", [{}])
            st = statuses[0] if statuses else {}
            if "filled" in st:
                f = st["filled"]
                ok(f"Lệnh khớp! {float(f.get('totalSz',0)):.4f} @ ${float(f.get('avgPx',0)):,.2f}")
            elif "resting" in st:
                ok(f"Lệnh đang chờ (Order ID: {st['resting'].get('oid')})")
            else:
                ok(f"Lệnh thành công: {st}")
        else:
            err(f"Lỗi: {result}")
    except Exception as e:
        err(f"Không đặt được lệnh: {e}")


def place_limit_order(exchange: Exchange, info: Info, address: str):
    """Đặt lệnh Limit."""
    header("📌 ĐẶT LỆNH LIMIT")

    coin = input(f"  {Fore.CYAN}Coin (VD: BTC, ETH, SOL): {Style.RESET_ALL}").strip().upper()
    if not coin:
        return

    price = get_mid_price(info, coin)
    if price:
        print(f"  Giá hiện tại {coin}: {Fore.YELLOW}${price:,.2f}{Style.RESET_ALL}")

    side_input = input(f"  {Fore.CYAN}Side (b=BUY / s=SELL): {Style.RESET_ALL}").strip().lower()
    is_buy = side_input in ["b", "buy", "mua", "long"]

    px_str = input(f"  {Fore.CYAN}Giá limit (USDC): {Style.RESET_ALL}").strip()
    sz_str = input(f"  {Fore.CYAN}Số lượng ({coin}): {Style.RESET_ALL}").strip()

    try:
        limit_px = float(px_str)
        size = float(sz_str)
    except ValueError:
        err("Giá hoặc số lượng không hợp lệ.")
        return

    reduce_only = input(f"  {Fore.CYAN}Reduce only? (y/n, mặc định n): {Style.RESET_ALL}").strip().lower() == "y"

    side_label = f"{Fore.GREEN}MUA{Style.RESET_ALL}" if is_buy else f"{Fore.RED}BÁN{Style.RESET_ALL}"
    print(f"\n  Xác nhận: {side_label} {size} {coin} @ ${limit_px:,.4f} (Limit)")
    print(f"  Reduce only: {reduce_only}")

    confirm = input(f"\n  {Fore.YELLOW}Xác nhận? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        warn("Đã hủy.")
        return

    try:
        print("  Đang gửi lệnh...")
        order_type = {"limit": {"tif": "Gtc"}}  # Good Till Cancel
        result = exchange.order(coin, is_buy, size, limit_px, order_type, reduce_only=reduce_only)

        if result.get("status") == "ok":
            statuses = result.get("response", {}).get("data", {}).get("statuses", [{}])
            st = statuses[0] if statuses else {}
            if "resting" in st:
                ok(f"Lệnh limit đặt thành công! Order ID: {st['resting'].get('oid')}")
            elif "filled" in st:
                f = st["filled"]
                ok(f"Lệnh khớp ngay! {float(f.get('totalSz',0)):.4f} @ ${float(f.get('avgPx',0)):,.2f}")
            else:
                ok(f"Kết quả: {st}")
        else:
            err(f"Lỗi: {result}")
    except Exception as e:
        err(f"Không đặt được lệnh: {e}")


def place_tp_sl(exchange: Exchange, info: Info, address: str):
    """Đặt lệnh Take Profit / Stop Loss."""
    header("🎯 ĐẶT TP / SL")

    coin = input(f"  {Fore.CYAN}Coin (VD: BTC, ETH, SOL): {Style.RESET_ALL}").strip().upper()
    if not coin:
        return

    price = get_mid_price(info, coin)
    if price:
        print(f"  Giá hiện tại {coin}: {Fore.YELLOW}${price:,.2f}{Style.RESET_ALL}")

    side_input = input(f"  {Fore.CYAN}Bạn đang LONG hay SHORT? (l/s): {Style.RESET_ALL}").strip().lower()
    is_long = side_input in ["l", "long"]

    sz_str = input(f"  {Fore.CYAN}Số lượng cần đóng ({coin}): {Style.RESET_ALL}").strip()
    try:
        size = float(sz_str)
    except ValueError:
        err("Số lượng không hợp lệ.")
        return

    print(f"\n  {Fore.CYAN}--- Take Profit ---{Style.RESET_ALL}")
    tp_str = input(f"  {Fore.GREEN}Giá TP (để trống nếu không đặt): {Style.RESET_ALL}").strip()

    print(f"\n  {Fore.CYAN}--- Stop Loss ---{Style.RESET_ALL}")
    sl_str = input(f"  {Fore.RED}Giá SL (để trống nếu không đặt): {Style.RESET_ALL}").strip()

    if not tp_str and not sl_str:
        warn("Không có TP/SL nào được nhập.")
        return

    confirm = input(f"\n  {Fore.YELLOW}Xác nhận đặt TP/SL? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        warn("Đã hủy.")
        return

    results = []

    # TP: trigger khi giá chạm, đặt lệnh ngược chiều (reduce only)
    if tp_str:
        try:
            tp_px = float(tp_str)
            # LONG → TP là SELL, trigger >= tp_px
            # SHORT → TP là BUY, trigger <= tp_px
            tp_side = not is_long  # ngược chiều để đóng lệnh
            trigger_condition = "tp"
            order_type = {
                "trigger": {
                    "triggerPx": str(tp_px),
                    "isMarket": True,
                    "tpsl": trigger_condition
                }
            }
            result = exchange.order(coin, tp_side, size, tp_px, order_type, reduce_only=True)
            if result.get("status") == "ok":
                ok(f"Take Profit @ ${tp_px:,.2f} đã đặt thành công!")
            else:
                err(f"TP thất bại: {result}")
            results.append(result)
        except Exception as e:
            err(f"Lỗi đặt TP: {e}")

    # SL: trigger khi giá chạm, đặt lệnh ngược chiều (reduce only)
    if sl_str:
        try:
            sl_px = float(sl_str)
            sl_side = not is_long
            order_type = {
                "trigger": {
                    "triggerPx": str(sl_px),
                    "isMarket": True,
                    "tpsl": "sl"
                }
            }
            result = exchange.order(coin, sl_side, size, sl_px, order_type, reduce_only=True)
            if result.get("status") == "ok":
                ok(f"Stop Loss @ ${sl_px:,.2f} đã đặt thành công!")
            else:
                err(f"SL thất bại: {result}")
            results.append(result)
        except Exception as e:
            err(f"Lỗi đặt SL: {e}")


def cancel_order(exchange: Exchange, info: Info, address: str):
    """Hủy lệnh theo Order ID."""
    header("❌ HỦY LỆNH")
    show_open_orders(info, address)

    coin = input(f"\n  {Fore.CYAN}Coin của lệnh cần hủy: {Style.RESET_ALL}").strip().upper()
    oid_str = input(f"  {Fore.CYAN}Order ID: {Style.RESET_ALL}").strip()

    try:
        oid = int(oid_str)
    except ValueError:
        err("Order ID không hợp lệ.")
        return

    confirm = input(f"\n  {Fore.YELLOW}Xác nhận hủy lệnh {oid} ({coin})? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        warn("Đã hủy thao tác.")
        return

    try:
        result = exchange.cancel(coin, oid)
        if result.get("status") == "ok":
            ok(f"Đã hủy lệnh {oid} thành công!")
        else:
            err(f"Hủy thất bại: {result}")
    except Exception as e:
        err(f"Lỗi hủy lệnh: {e}")


def close_position(exchange: Exchange, info: Info, address: str):
    """Đóng toàn bộ vị thế của một coin."""
    header("🔒 ĐÓNG VỊ THẾ")
    show_account(info, address)

    coin = input(f"\n  {Fore.CYAN}Coin cần đóng vị thế: {Style.RESET_ALL}").strip().upper()
    if not coin:
        return

    confirm = input(f"\n  {Fore.YELLOW}⚠️  Đóng TOÀN BỘ vị thế {coin} bằng lệnh Market? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        warn("Đã hủy.")
        return

    try:
        result = exchange.market_close(coin)
        if result.get("status") == "ok":
            ok(f"Đã đóng vị thế {coin} thành công!")
        else:
            err(f"Thất bại: {result}")
    except Exception as e:
        err(f"Lỗi đóng vị thế: {e}")


def set_leverage(exchange: Exchange):
    """Thiết lập đòn bẩy cho một coin."""
    header("⚙️  CÀI ĐẶT ĐÒN BẨY (LEVERAGE)")

    coin = input(f"  {Fore.CYAN}Coin (VD: BTC): {Style.RESET_ALL}").strip().upper()
    lev_str = input(f"  {Fore.CYAN}Leverage (1-50): {Style.RESET_ALL}").strip()
    mode = input(f"  {Fore.CYAN}Chế độ (c=cross / i=isolated, mặc định cross): {Style.RESET_ALL}").strip().lower()

    try:
        lev = int(lev_str)
        is_cross = mode not in ["i", "isolated"]
    except ValueError:
        err("Giá trị không hợp lệ.")
        return

    try:
        result = exchange.update_leverage(lev, coin, is_cross)
        mode_label = "Cross" if is_cross else "Isolated"
        if result.get("status") == "ok":
            ok(f"{coin} leverage: {lev}x ({mode_label})")
        else:
            err(f"Lỗi: {result}")
    except Exception as e:
        err(f"Lỗi cài leverage: {e}")


# ─── WATCH MODE ──────────────────────────────────────────────────────────────

def watch_prices(info: Info, symbols: list):
    """Theo dõi giá liên tục (cập nhật mỗi 3 giây)."""
    print(f"\n  {Fore.YELLOW}⏳ Chế độ theo dõi liên tục. Nhấn Ctrl+C để thoát.{Style.RESET_ALL}\n")
    try:
        while True:
            clear()
            header("👁️  LIVE PRICE WATCH")
            mids = info.all_mids()
            print(f"\n  {'SYMBOL':<15} {'GIÁ (USDC)':>15}")
            print(f"  {'─'*32}")
            for coin in symbols:
                price = mids.get(coin)
                if price:
                    print(f"  {Fore.YELLOW}{coin+'-PERP':<15}{Style.RESET_ALL} {Fore.WHITE}{float(price):>15,.4f}{Style.RESET_ALL}")
            print(f"\n  ⏰ {datetime.now().strftime('%H:%M:%S')}  (Ctrl+C để thoát)")
            time.sleep(3)
    except KeyboardInterrupt:
        print(f"\n  {Fore.YELLOW}Đã thoát chế độ theo dõi.{Style.RESET_ALL}")


# ─── MAIN MENU ────────────────────────────────────────────────────────────────

MENU = """
  {c}┌─────────────────────────────────────┐{r}
  {c}│        HYPERLIQUID TRADER           │{r}
  {c}├─────────────────────────────────────┤{r}
  {c}│  📊 DỮ LIỆU THỊ TRƯỜNG             │{r}
  {c}│  1. Xem giá thời gian thực          │{r}
  {c}│  2. Xem Orderbook                   │{r}
  {c}│  3. Xem Funding Rate                │{r}
  {c}│  4. Theo dõi giá liên tục (Live)    │{r}
  {c}├─────────────────────────────────────┤{r}
  {c}│  👤 TÀI KHOẢN                       │{r}
  {c}│  5. Xem số dư & vị thế              │{r}
  {c}│  6. Xem lệnh đang chờ               │{r}
  {c}├─────────────────────────────────────┤{r}
  {c}│  🔥 GIAO DỊCH                       │{r}
  {c}│  7. Đặt lệnh Market                 │{r}
  {c}│  8. Đặt lệnh Limit                  │{r}
  {c}│  9. Đặt TP / SL                     │{r}
  {c}│  10. Hủy lệnh                       │{r}
  {c}│  11. Đóng vị thế                    │{r}
  {c}│  12. Cài đặt đòn bẩy               │{r}
  {c}├─────────────────────────────────────┤{r}
  {c}│  0. Thoát                           │{r}
  {c}└─────────────────────────────────────┘{r}
""".format(c=Fore.CYAN, r=Style.RESET_ALL)


def main():
    clear()
    print(f"\n{Fore.CYAN}{Style.BRIGHT}  ═══ Hyperliquid Mainnet Trading Tool ═══{Style.RESET_ALL}")
    print(f"  Đang tải cấu hình...\n")

    cfg = load_config()

    # Khởi tạo Info (public)
    info = Info(MAINNET_URL, skip_ws=True)
    print(f"  {Fore.GREEN}✅ Kết nối Mainnet API thành công{Style.RESET_ALL}")

    # Khởi tạo Account & Exchange (private)
    try:
        account: LocalAccount = Account.from_key(cfg["private_key"])
        exchange = Exchange(account, MAINNET_URL)
        address = account.address
        print(f"  {Fore.GREEN}✅ Ví đã xác thực: {address}{Style.RESET_ALL}")
    except Exception as e:
        err(f"Private key không hợp lệ: {e}")
        sys.exit(1)

    symbols = cfg.get("default_symbols", ["BTC", "ETH", "SOL"])
    note(f"  Default symbols: {', '.join(symbols)}")

    time.sleep(1)

    # ── Main Loop ──
    while True:
        clear()
        print(MENU)
        choice = input(f"  {Fore.YELLOW}Chọn chức năng: {Style.RESET_ALL}").strip()

        if choice == "1":
            show_prices(info, symbols)

        elif choice == "2":
            coin = input(f"  {Fore.CYAN}Coin (BTC/ETH/SOL): {Style.RESET_ALL}").strip().upper() or "BTC"
            depth_str = input(f"  {Fore.CYAN}Độ sâu (mặc định 10): {Style.RESET_ALL}").strip()
            depth = int(depth_str) if depth_str.isdigit() else 10
            show_orderbook(info, coin, depth)

        elif choice == "3":
            show_funding_rates(info, symbols)

        elif choice == "4":
            watch_prices(info, symbols)

        elif choice == "5":
            show_account(info, address)

        elif choice == "6":
            show_open_orders(info, address)

        elif choice == "7":
            place_market_order(exchange, info, address)

        elif choice == "8":
            place_limit_order(exchange, info, address)

        elif choice == "9":
            place_tp_sl(exchange, info, address)

        elif choice == "10":
            cancel_order(exchange, info, address)

        elif choice == "11":
            close_position(exchange, info, address)

        elif choice == "12":
            set_leverage(exchange)

        elif choice == "0":
            print(f"\n  {Fore.CYAN}Tạm biệt! Trade an toàn nhé 🙏{Style.RESET_ALL}\n")
            sys.exit(0)

        else:
            warn("Lựa chọn không hợp lệ.")

        input(f"\n  {Fore.YELLOW}[Enter để quay lại menu]{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
