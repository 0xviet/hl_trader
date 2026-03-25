#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════╗
║          HYPERLIQUID GRID BOT                        ║
║  - Đặt lệnh 2 chiều cách giá X%                     ║
║  - Check giá mỗi 5 giây                             ║
║  - Tự động reset grid khi giá thay đổi Y%           ║
╚══════════════════════════════════════════════════════╝
"""

import json, os, sys, time, math
from datetime import datetime

try:
    from colorama import Fore, Style, init
    init(autoreset=True)
except ImportError:
    class Fore:
        GREEN=RED=YELLOW=CYAN=MAGENTA=WHITE=""
    class Style:
        BRIGHT=RESET_ALL=""

from hyperliquid.info import Info
from hyperliquid.exchange import Exchange
from hyperliquid.utils import constants
from eth_account import Account

# ─── CONFIG ──────────────────────────────────────────────────────────────────

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

def load_config():
    if not os.path.exists(CONFIG_FILE):
        print(f"{Fore.RED}❌ Không tìm thấy config.json!")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    if cfg.get("private_key","").startswith("0xYOUR"):
        print(f"{Fore.RED}❌ Chưa điền private key vào config.json!")
        sys.exit(1)
    return cfg

# ─── HELPERS ─────────────────────────────────────────────────────────────────

def now():
    return datetime.now().strftime("%H:%M:%S")

def log(msg, color=Fore.WHITE):
    print(f"  {Fore.CYAN}[{now()}]{Style.RESET_ALL} {color}{msg}{Style.RESET_ALL}")

def ok(msg):   log(f"✅ {msg}", Fore.GREEN)
def err(msg):  log(f"❌ {msg}", Fore.RED)
def warn(msg): log(f"⚠️  {msg}", Fore.YELLOW)
def info(msg): log(f"ℹ️  {msg}", Fore.CYAN)

def clear():
    os.system("cls" if os.name == "nt" else "clear")

def divider():
    print(f"  {Fore.CYAN}{'─'*55}{Style.RESET_ALL}")

def round_price(price: float, tick: float = 0.1) -> float:
    """Làm tròn giá theo tick size (mặc định 0.1)."""
    return round(round(price / tick) * tick, 10)

def round_size(size: float, decimals: int = 3) -> float:
    """Làm tròn size theo số thập phân cho phép."""
    return round(size, decimals)

def get_coin_specs(info_client: Info, coin: str):
    """Lấy szDecimals và tickSize của coin."""
    try:
        meta = info_client.meta()
        for asset in meta["universe"]:
            if asset["name"] == coin:
                sz_dec = asset.get("szDecimals", 3)
                # tickSize không có sẵn trong meta, dùng heuristic theo giá
                return sz_dec
        return 3
    except:
        return 3

def get_price(info_client: Info, coin: str, retries: int = 5) -> float:
    for attempt in range(retries):
        try:
            mids = info_client.all_mids()
            p = mids.get(coin)
            if p:
                return float(p)
            raise ValueError(f"Coin {coin} không tìm thấy")
        except Exception as e:
            msg = str(e)
            if "429" in msg or "rate" in msg.lower():
                wait = 3 * (attempt + 1)
                print(f"  ⚠️  Rate limit, chờ {wait}s rồi thử lại...")
                time.sleep(wait)
            elif attempt < retries - 1:
                time.sleep(2)
            else:
                raise
    raise ValueError(f"Không lấy được giá sau {retries} lần")

def calc_tick(price: float) -> float:
    """Tự động tính tick size dựa theo giá."""
    if price >= 10000:   return 1.0
    if price >= 1000:    return 0.1
    if price >= 100:     return 0.01
    if price >= 10:      return 0.001
    if price >= 1:       return 0.0001
    return 0.00001

# ─── GRID LOGIC ──────────────────────────────────────────────────────────────

class GridBot:
    def __init__(self, exchange: Exchange, info_client: Info, address: str,
                 coin: str, num_levels: int, spacing_pct: float,
                 reset_pct: float, order_size: float):
        """
        coin        : VD "BTC", "ETH", "SOL"
        num_levels  : số lệnh mỗi phía (VD 3 → 3 BUY + 3 SELL)
        spacing_pct : khoảng cách mỗi level tính theo % (VD 0.5 = 0.5%)
        reset_pct   : reset grid khi giá thay đổi % này (VD 1.0 = 1%)
        order_size  : size mỗi lệnh (theo coin, VD 0.001 BTC)
        """
        self.exchange    = exchange
        self.info        = info_client
        self.address     = address
        self.coin        = coin
        self.num_levels  = num_levels
        self.spacing_pct = spacing_pct / 100.0
        self.reset_pct   = reset_pct / 100.0
        self.order_size  = order_size

        self.center_price  = 0.0       # Giá trung tâm khi đặt grid
        self.active_orders = []        # List order IDs đang active
        self.sz_decimals   = get_coin_specs(info_client, coin)
        self.running       = False
        self.total_resets  = 0
        self.start_time    = None

    # ── Hiển thị trạng thái ──────────────────────────────────────────────────

    def print_status(self, current_price: float):
        clear()
        print(f"\n{Fore.CYAN}{Style.BRIGHT}  ╔══ HYPERLIQUID GRID BOT {'═'*30}╗{Style.RESET_ALL}")
        print(f"  {Fore.CYAN}║  {Fore.YELLOW}Coin: {self.coin}-PERP{Fore.CYAN}   "
              f"{Fore.WHITE}Levels: ±{self.num_levels}   "
              f"Spacing: {self.spacing_pct*100:.2f}%   "
              f"Reset tại: {self.reset_pct*100:.2f}%{Fore.CYAN}  ║{Style.RESET_ALL}")
        print(f"  {Fore.CYAN}╚{'═'*54}╝{Style.RESET_ALL}\n")

        # Giá và trạng thái
        change_pct = abs(current_price - self.center_price) / self.center_price * 100 if self.center_price else 0
        price_color = Fore.GREEN if current_price >= self.center_price else Fore.RED

        print(f"  {'Giá hiện tại':<22} {price_color}{current_price:>14,.4f} USDC{Style.RESET_ALL}")
        print(f"  {'Giá trung tâm grid':<22} {Fore.YELLOW}{self.center_price:>14,.4f} USDC{Style.RESET_ALL}")
        print(f"  {'Lệch khỏi trung tâm':<22} {Fore.MAGENTA}{change_pct:>13.3f}%{Style.RESET_ALL}")
        print(f"  {'Ngưỡng reset':<22} {Fore.WHITE}{self.reset_pct*100:>13.2f}%{Style.RESET_ALL}")
        print(f"  {'Số lần reset':<22} {Fore.WHITE}{self.total_resets:>14}{Style.RESET_ALL}")
        print(f"  {'Lệnh đang active':<22} {Fore.WHITE}{len(self.active_orders):>14}{Style.RESET_ALL}")

        runtime = ""
        if self.start_time:
            secs = int(time.time() - self.start_time)
            h, m, s = secs//3600, (secs%3600)//60, secs%60
            runtime = f"{h:02d}:{m:02d}:{s:02d}"
        print(f"  {'Thời gian chạy':<22} {Fore.WHITE}{runtime:>14}{Style.RESET_ALL}")

        divider()

        # Grid visualization
        print(f"\n  {Fore.CYAN}GRID LAYOUT (giá trung tâm = {self.center_price:,.4f}):{Style.RESET_ALL}\n")

        # SELL orders (trên)
        for i in range(self.num_levels, 0, -1):
            px = self.center_price * (1 + self.spacing_pct * i)
            tick = calc_tick(px)
            px = round_price(px, tick)
            marker = "◆" if i == 1 else "○"
            print(f"  {Fore.RED}  SELL {marker}  Level +{i}  →  ${px:>12,.4f}  (+{self.spacing_pct*i*100:.2f}%){Style.RESET_ALL}")

        # Giá hiện tại
        arrow = "▲" if current_price >= self.center_price else "▼"
        print(f"\n  {Fore.YELLOW}  ─── GIÁ HIỆN TẠI {arrow}  ${current_price:>10,.4f} ───{Style.RESET_ALL}\n")

        # BUY orders (dưới)
        for i in range(1, self.num_levels + 1):
            px = self.center_price * (1 - self.spacing_pct * i)
            tick = calc_tick(px)
            px = round_price(px, tick)
            marker = "◆" if i == 1 else "○"
            print(f"  {Fore.GREEN}  BUY  {marker}  Level -{i}  →  ${px:>12,.4f}  (-{self.spacing_pct*i*100:.2f}%){Style.RESET_ALL}")

        divider()
        print(f"\n  {Fore.YELLOW}⏰ {now()} | Check lại sau 5 giây | Ctrl+C để dừng{Style.RESET_ALL}\n")

    # ── Hủy tất cả lệnh ─────────────────────────────────────────────────────

    def cancel_all(self):
        if not self.active_orders:
            return
        info(f"Đang hủy {len(self.active_orders)} lệnh cũ...")
        cancelled = 0
        failed = 0
        for oid in self.active_orders:
            try:
                result = self.exchange.cancel(self.coin, oid)
                if result.get("status") == "ok":
                    cancelled += 1
                else:
                    # Lệnh có thể đã khớp rồi, bỏ qua
                    failed += 1
            except Exception as e:
                failed += 1
        ok(f"Đã hủy {cancelled} lệnh" + (f" | {failed} đã khớp/không tồn tại" if failed else ""))
        self.active_orders = []

    # ── Đặt grid mới ────────────────────────────────────────────────────────

    def place_grid(self, center: float):
        self.center_price = center
        tick = calc_tick(center)
        new_orders = []

        info(f"Đang đặt grid tại ${center:,.4f} | ±{self.num_levels} levels | spacing {self.spacing_pct*100:.2f}%")

        buy_count = sell_count = 0
        errors = 0

        for i in range(1, self.num_levels + 1):
            # BUY bên dưới
            buy_px = round_price(center * (1 - self.spacing_pct * i), tick)
            buy_sz = round_size(self.order_size, self.sz_decimals)

            try:
                res = self.exchange.order(
                    self.coin, True, buy_sz, buy_px,
                    {"limit": {"tif": "Gtc"}},
                    reduce_only=False
                )
                if res.get("status") == "ok":
                    statuses = res.get("response", {}).get("data", {}).get("statuses", [{}])
                    st = statuses[0] if statuses else {}
                    if "resting" in st:
                        new_orders.append(st["resting"]["oid"])
                        buy_count += 1
                    elif "filled" in st:
                        ok(f"BUY level -{i} khớp ngay @ ${buy_px:,.4f}!")
                        buy_count += 1
                    else:
                        warn(f"BUY level -{i}: {st}")
                        errors += 1
                else:
                    warn(f"BUY level -{i} lỗi: {res}")
                    errors += 1
            except Exception as e:
                warn(f"BUY level -{i} exception: {e}")
                errors += 1

            time.sleep(0.3)   # Tránh rate limit

            # SELL bên trên
            sell_px = round_price(center * (1 + self.spacing_pct * i), tick)
            sell_sz = round_size(self.order_size, self.sz_decimals)

            try:
                res = self.exchange.order(
                    self.coin, False, sell_sz, sell_px,
                    {"limit": {"tif": "Gtc"}},
                    reduce_only=False
                )
                if res.get("status") == "ok":
                    statuses = res.get("response", {}).get("data", {}).get("statuses", [{}])
                    st = statuses[0] if statuses else {}
                    if "resting" in st:
                        new_orders.append(st["resting"]["oid"])
                        sell_count += 1
                    elif "filled" in st:
                        ok(f"SELL level +{i} khớp ngay @ ${sell_px:,.4f}!")
                        sell_count += 1
                    else:
                        warn(f"SELL level +{i}: {st}")
                        errors += 1
                else:
                    warn(f"SELL level +{i} lỗi: {res}")
                    errors += 1
            except Exception as e:
                warn(f"SELL level +{i} exception: {e}")
                errors += 1

            time.sleep(0.3)

        self.active_orders = new_orders
        ok(f"Grid đặt xong: {buy_count} BUY + {sell_count} SELL" +
           (f" | {errors} lỗi" if errors else ""))

    # ── Main loop ────────────────────────────────────────────────────────────

    def run(self):
        self.running = True
        self.start_time = time.time()

        info(f"Khởi động Grid Bot cho {self.coin}-PERP...")
        time.sleep(0.5)

        # Lấy giá ban đầu và đặt grid lần đầu
        try:
            init_price = get_price(self.info, self.coin)
            ok(f"Giá khởi động: ${init_price:,.4f}")
        except Exception as e:
            err(f"Không lấy được giá: {e}")
            return

        self.place_grid(init_price)

        # Vòng lặp chính
        try:
            while self.running:
                time.sleep(5)  # Check mỗi 5 giây

                try:
                    current_price = get_price(self.info, self.coin)
                except Exception as e:
                    warn(f"Không lấy được giá: {e} | Thử lại...")
                    continue

                # Tính % thay đổi so với trung tâm hiện tại
                change_pct = abs(current_price - self.center_price) / self.center_price

                # Hiển thị trạng thái
                self.print_status(current_price)

                # Kiểm tra có cần reset không
                if change_pct >= self.reset_pct:
                    print(f"\n  {Fore.MAGENTA}{Style.BRIGHT}🔄 RESET GRID! "
                          f"Giá lệch {change_pct*100:.2f}% >= ngưỡng {self.reset_pct*100:.2f}%{Style.RESET_ALL}\n")
                    self.cancel_all()
                    time.sleep(1)
                    self.place_grid(current_price)
                    self.total_resets += 1

        except KeyboardInterrupt:
            print(f"\n\n  {Fore.YELLOW}⚠️  Đang dừng bot...{Style.RESET_ALL}\n")
            self.stop()

    def stop(self):
        self.running = False
        warn("Đang hủy tất cả lệnh còn lại...")
        self.cancel_all()
        ok("Bot đã dừng hoàn toàn.")
        runtime = int(time.time() - self.start_time) if self.start_time else 0
        h, m, s = runtime//3600, (runtime%3600)//60, runtime%60
        print(f"\n  📊 Tổng kết: Chạy {h:02d}:{m:02d}:{s:02d} | Reset {self.total_resets} lần\n")


# ─── SETUP WIZARD ─────────────────────────────────────────────────────────────

def setup_wizard(info_client: Info):
    """Hỏi thông số từ người dùng từng bước."""
    clear()
    print(f"""
{Fore.CYAN}{Style.BRIGHT}  ╔══════════════════════════════════════════╗
  ║      HYPERLIQUID GRID BOT - SETUP       ║
  ╚══════════════════════════════════════════╝{Style.RESET_ALL}

  Bot sẽ đặt lệnh 2 chiều (BUY/SELL) theo dạng lưới,
  và tự động đặt lại khi giá thay đổi quá ngưỡng cho phép.
""")

    # Coin
    while True:
        coin = input(f"  {Fore.YELLOW}1. Coin muốn trade (VD: BTC, ETH, SOL): {Style.RESET_ALL}").strip().upper()
        if not coin:
            continue
        try:
            price = get_price(info_client, coin)
            print(f"     {Fore.GREEN}✅ Giá {coin} hiện tại: ${price:,.4f}{Style.RESET_ALL}")
            break
        except:
            print(f"     {Fore.RED}❌ Không tìm thấy {coin}. Thử lại.{Style.RESET_ALL}")

    # Số levels
    while True:
        lv = input(f"\n  {Fore.YELLOW}2. Số lệnh mỗi phía [1-10] (VD: 3 → đặt 3 BUY + 3 SELL): {Style.RESET_ALL}").strip()
        try:
            num_levels = int(lv)
            if 1 <= num_levels <= 10:
                break
            print(f"     {Fore.RED}Nhập số từ 1 đến 10.{Style.RESET_ALL}")
        except:
            print(f"     {Fore.RED}Số không hợp lệ.{Style.RESET_ALL}")

    # Spacing %
    while True:
        sp = input(f"\n  {Fore.YELLOW}3. Khoảng cách mỗi level (%) (VD: 0.5 = cách 0.5% giá hiện tại): {Style.RESET_ALL}").strip()
        try:
            spacing = float(sp)
            if 0.01 <= spacing <= 10:
                # Minh họa
                print(f"     {Fore.GREEN}→ BUY 1 tại: ${price*(1-spacing/100):,.4f}  |  SELL 1 tại: ${price*(1+spacing/100):,.4f}{Style.RESET_ALL}")
                if num_levels >= 2:
                    print(f"     {Fore.GREEN}→ BUY 2 tại: ${price*(1-spacing*2/100):,.4f}  |  SELL 2 tại: ${price*(1+spacing*2/100):,.4f}{Style.RESET_ALL}")
                break
            print(f"     {Fore.RED}Nhập số từ 0.01 đến 10.{Style.RESET_ALL}")
        except:
            print(f"     {Fore.RED}Số không hợp lệ.{Style.RESET_ALL}")

    # Reset %
    while True:
        rp = input(f"\n  {Fore.YELLOW}4. Reset grid khi giá thay đổi bao nhiêu % (VD: 1.0): {Style.RESET_ALL}").strip()
        try:
            reset_pct = float(rp)
            if 0.1 <= reset_pct <= 20:
                print(f"     {Fore.GREEN}→ Grid sẽ reset khi giá vượt ${price*(1+reset_pct/100):,.4f} hoặc dưới ${price*(1-reset_pct/100):,.4f}{Style.RESET_ALL}")
                break
            print(f"     {Fore.RED}Nhập số từ 0.1 đến 20.{Style.RESET_ALL}")
        except:
            print(f"     {Fore.RED}Số không hợp lệ.{Style.RESET_ALL}")

    # Size mỗi lệnh
    while True:
        sz = input(f"\n  {Fore.YELLOW}5. Size mỗi lệnh (theo coin, VD: 0.001 BTC ≈ ${price*0.001:,.2f} USDC): {Style.RESET_ALL}").strip()
        try:
            order_size = float(sz)
            if order_size > 0:
                usd_value = order_size * price
                total_usd = usd_value * num_levels * 2
                print(f"     {Fore.GREEN}→ Mỗi lệnh ≈ ${usd_value:,.2f} USDC{Style.RESET_ALL}")
                print(f"     {Fore.GREEN}→ Tổng vốn cần (không đòn bẩy): ~${total_usd:,.2f} USDC{Style.RESET_ALL}")
                break
            print(f"     {Fore.RED}Size phải > 0.{Style.RESET_ALL}")
        except:
            print(f"     {Fore.RED}Số không hợp lệ.{Style.RESET_ALL}")

    # Tóm tắt
    print(f"""
  {Fore.CYAN}{'─'*50}{Style.RESET_ALL}
  {Fore.WHITE}{Style.BRIGHT}📋 TÓM TẮT CẤU HÌNH:{Style.RESET_ALL}

  Coin         : {Fore.YELLOW}{coin}-PERP{Style.RESET_ALL}
  Giá hiện tại : {Fore.WHITE}${price:,.4f}{Style.RESET_ALL}
  Số levels    : {Fore.WHITE}±{num_levels} (tổng {num_levels*2} lệnh){Style.RESET_ALL}
  Spacing      : {Fore.WHITE}{spacing}% mỗi level{Style.RESET_ALL}
  Reset khi    : {Fore.WHITE}giá thay đổi ≥ {reset_pct}%{Style.RESET_ALL}
  Size/lệnh    : {Fore.WHITE}{order_size} {coin} ≈ ${order_size*price:,.2f}{Style.RESET_ALL}
  {Fore.CYAN}{'─'*50}{Style.RESET_ALL}
""")

    confirm = input(f"  {Fore.YELLOW}Xác nhận khởi động bot? (y/n): {Style.RESET_ALL}").strip().lower()
    if confirm != "y":
        print(f"\n  {Fore.YELLOW}Đã hủy.{Style.RESET_ALL}\n")
        sys.exit(0)

    return coin, num_levels, spacing, reset_pct, order_size


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    # Load config
    cfg = load_config()

    # Kết nối
    info_client = Info(constants.MAINNET_API_URL, skip_ws=True)
    account = Account.from_key(cfg["private_key"])
    exchange = Exchange(account, constants.MAINNET_API_URL)
    address = account.address

    print(f"\n  {Fore.GREEN}✅ Kết nối Mainnet thành công{Style.RESET_ALL}")
    print(f"  {Fore.GREEN}✅ Ví: {address}{Style.RESET_ALL}\n")
    time.sleep(0.5)

    # Chờ 1 giây tránh rate limit sau khi kết nối
    time.sleep(1)

    # Setup wizard
    coin, num_levels, spacing_pct, reset_pct, order_size = setup_wizard(info_client)

    # Khởi tạo và chạy bot
    bot = GridBot(
        exchange    = exchange,
        info_client = info_client,
        address     = address,
        coin        = coin,
        num_levels  = num_levels,
        spacing_pct = spacing_pct,
        reset_pct   = reset_pct,
        order_size  = order_size,
    )

    bot.run()


if __name__ == "__main__":
    main()
