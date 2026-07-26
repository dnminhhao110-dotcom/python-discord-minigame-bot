import discord
from discord.ext import commands
from discord import app_commands
import aiosqlite
import asyncio
import os
import time
import random
import logging
from typing import Optional
from dotenv import load_dotenv

# ==========================================
# CẤU HÌNH MÔI TRƯỜNG & LOGGING
# ==========================================
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
TAX_RATE = float(os.getenv("TAX_RATE", 0.05))        # Thuế nhà cái 5%
TRANSFER_FEE = float(os.getenv("TRANSFER_FEE", 0.02)) # Phí chuyển khoản 2%
DB_PATH = "casino_data.db"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.FileHandler("bot.log", encoding="utf-8"), logging.StreamHandler()]
)
logger = logging.getLogger("CasinoBot")

# ==========================================
# DATABASE MODULE 
# ==========================================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                balance INTEGER DEFAULT 300000,
                last_daily INTEGER DEFAULT 0,
                streak INTEGER DEFAULT 0
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id TEXT,
                result TEXT, 
                timestamp INTEGER
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS bankroll (
                id INTEGER PRIMARY KEY DEFAULT 1,
                jackpot INTEGER DEFAULT 1000000
            )
        """)
        await db.execute("INSERT OR IGNORE INTO bankroll (id, jackpot) VALUES (1, 1000000)")
        await db.commit()

async def get_user(user_id: int) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT balance, last_daily, streak FROM users WHERE user_id = ?", (str(user_id),)) as cursor:
            row = await cursor.fetchone()
            if row:
                return {"balance": row[0], "last_daily": row[1], "streak": row[2]}
            return None

async def create_user(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (str(user_id),))
        await db.commit()

async def update_balance(user_id: int, amount: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, str(user_id)))
        await db.commit()

async def update_jackpot(amount: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE bankroll SET jackpot = jackpot + ? WHERE id = 1", (amount,))
        await db.commit()

async def get_jackpot() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT jackpot FROM bankroll WHERE id = 1") as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 1000000

def format_coin(amount: int) -> str:
    return f"{int(amount):,} 🪙"

# ==========================================
# DISCORD UI & BỘ ĐỘNG CƠ CƯỢC (BETTING ENGINE)
# ==========================================
class GenericBetModal(discord.ui.Modal):
    def __init__(self, choice: str, parent_view, min_bet=50000, allow_multi=False):
        super().__init__(title=f"Đặt cược {choice.upper()}")
        self.choice = choice
        self.parent_view = parent_view
        self.min_bet = min_bet
        self.allow_multi = allow_multi 

        self.amount_input = discord.ui.TextInput(
            label=f"Tiền cược (Tối thiểu {format_coin(min_bet)})",
            placeholder="Ví dụ: 100000",
            required=True,
            min_length=4,
            max_length=15
        )
        self.add_item(self.amount_input)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            amount = int(self.amount_input.value.replace(",", ""))
        except ValueError:
            return await interaction.response.send_message("❌ Số tiền không hợp lệ!", ephemeral=True)

        if amount < self.min_bet:
            return await interaction.response.send_message(f"❌ Mức cược tối thiểu là {format_coin(self.min_bet)}!", ephemeral=True)

        user_data = await get_user(interaction.user.id)
        if not user_data:
            return await interaction.response.send_message("❌ Bạn chưa có tài khoản! Dùng lệnh `/taotaikhoan`.", ephemeral=True)
        
        if user_data["balance"] < amount:
            return await interaction.response.send_message(f"❌ Bạn không đủ tiền! Số dư: {format_coin(user_data['balance'])}", ephemeral=True)

        user_bets = [b for b in self.parent_view.bets if b["user"].id == interaction.user.id]

        if not self.allow_multi and len(user_bets) > 0:
            return await interaction.response.send_message("❌ Bàn này chỉ cho phép cược 1 cửa duy nhất để chống gian lận!", ephemeral=True)
        
        if self.allow_multi and any(b["choice"] == self.choice for b in user_bets):
            return await interaction.response.send_message(f"❌ Bạn đã rải tiền vào ô {self.choice.upper()} rồi! Hãy chọn ô khác.", ephemeral=True)

        # Trừ tiền ngay khi cược
        await update_balance(interaction.user.id, -amount)
        self.parent_view.bets.append({"user": interaction.user, "choice": self.choice, "amount": amount})
        
        await interaction.response.send_message(f"✅ Đã chốt **{format_coin(amount)}** vào **{self.choice.upper()}**", ephemeral=False)

# ==========================================
# CÁC CLASS VIEW GAME
# ==========================================
class TaiXiuView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=30)
        self.channel_id = channel_id
        self.bets = [] 

    @discord.ui.button(label="Đặt Tài", style=discord.ButtonStyle.danger, emoji="🔴")
    async def btn_tai(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Tài", self, allow_multi=False))

    @discord.ui.button(label="Đặt Xỉu", style=discord.ButtonStyle.primary, emoji="🔵")
    async def btn_xiu(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Xỉu", self, allow_multi=False))

class BauCuaView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=30)
        self.channel_id = channel_id
        self.bets = [] 

    @discord.ui.button(label="Nai", style=discord.ButtonStyle.secondary, emoji="🦌")
    async def btn_nai(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Nai", self, 20000, allow_multi=True))
    @discord.ui.button(label="Bầu", style=discord.ButtonStyle.primary, emoji="🥒")
    async def btn_bau(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Bầu", self, 20000, allow_multi=True))
    @discord.ui.button(label="Gà", style=discord.ButtonStyle.danger, emoji="🐔")
    async def btn_ga(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Gà", self, 20000, allow_multi=True))
    @discord.ui.button(label="Cá", style=discord.ButtonStyle.primary, emoji="🐟")
    async def btn_ca(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Cá", self, 20000, allow_multi=True))
    @discord.ui.button(label="Cua", style=discord.ButtonStyle.danger, emoji="🦀")
    async def btn_cua(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Cua", self, 20000, allow_multi=True))
    @discord.ui.button(label="Tôm", style=discord.ButtonStyle.success, emoji="🦐")
    async def btn_tom(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Tôm", self, 20000, allow_multi=True))

class RacingView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=20)
        self.channel_id = channel_id
        self.bets = [] 

    @discord.ui.button(label="Rùa", style=discord.ButtonStyle.success, emoji="🐢")
    async def btn_rua(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Rùa", self, 50000, allow_multi=False))
    @discord.ui.button(label="Thỏ", style=discord.ButtonStyle.secondary, emoji="🐇")
    async def btn_tho(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Thỏ", self, 50000, allow_multi=False))
    @discord.ui.button(label="Chó", style=discord.ButtonStyle.danger, emoji="🐕")
    async def btn_cho(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Chó", self, 50000, allow_multi=False))
    @discord.ui.button(label="Ngựa", style=discord.ButtonStyle.primary, emoji="🐎")
    async def btn_ngua(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(GenericBetModal("Ngựa", self, 50000, allow_multi=False))


# ==========================================
# MAIN BOT CLASS 
# ==========================================
class CasinoBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=discord.Intents.default())
        self.active_rooms = set() 

    async def setup_hook(self):
        await init_db()
        await self.tree.sync()
        logger.info("Bot đã đồng bộ Database và Tất cả Minigame!")

bot = CasinoBot()

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CommandOnCooldown):
        await interaction.response.send_message(f"⏳ Bot đang nghỉ ngơi, thử lại sau {error.retry_after:.1f}s.", ephemeral=True)

# ==========================================
# LỆNH KINH TẾ (ECONOMY)
# ==========================================
@bot.tree.command(name="taotaikhoan", description="Tạo tài khoản Casino và nhận vốn")
async def create_account(interaction: discord.Interaction):
    user_data = await get_user(interaction.user.id)
    if user_data:
        return await interaction.response.send_message(f"❌ Bạn đã có tài khoản! Số dư: {format_coin(user_data['balance'])}", ephemeral=True)
    await create_user(interaction.user.id)
    await interaction.response.send_message(f"🎉 Khởi tạo thành công! Bạn nhận được **300,000 🪙** vốn khởi nghiệp.")

@bot.tree.command(name="checktaikhoan", description="Kiểm tra thông tin tài khoản và số dư")
async def check_account(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    target = member or interaction.user
    user_data = await get_user(target.id)
    if not user_data:
        return await interaction.response.send_message("❌ Người dùng này chưa có tài khoản.", ephemeral=True)
    embed = discord.Embed(title="💳 THẺ THÀNH VIÊN", color=0x3498db)
    embed.add_field(name="Người chơi", value=target.mention, inline=False)
    embed.add_field(name="Số dư hiện tại", value=format_coin(user_data["balance"]), inline=True)
    embed.add_field(name="Chuỗi điểm danh", value=f"{user_data['streak']} ngày 🔥", inline=True)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="daily", description="Nhận trợ cấp hàng ngày (Cộng dồn chuỗi đăng nhập)")
@app_commands.checks.cooldown(1, 10)
async def daily_quest(interaction: discord.Interaction):
    user_data = await get_user(interaction.user.id)
    if not user_data:
        return await interaction.response.send_message("❌ Bạn chưa có tài khoản! Dùng `/taotaikhoan`.", ephemeral=True)

    now = int(time.time())
    last_daily, streak = user_data["last_daily"], user_data["streak"]

    if now - last_daily < 86400:
        remain = 86400 - (now - last_daily)
        h, m = divmod(remain // 60, 60)
        return await interaction.response.send_message(f"⏳ Trở lại sau **{h} giờ {m} phút**.", ephemeral=True)

    streak = 1 if now - last_daily > 172800 else min(streak + 1, 10)
    reward = 100000 + (streak * 10000)
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance + ?, last_daily = ?, streak = ? WHERE user_id = ?", 
                         (reward, now, streak, str(interaction.user.id)))
        await db.commit()
    await interaction.response.send_message(f"🎁 Bạn nhận được **{format_coin(reward)}**!\n🔥 Chuỗi liên tiếp: **{streak} ngày**")

@bot.tree.command(name="chuyentien", description="Chuyển tiền cho người khác (Phí 2%)")
async def transfer_money(interaction: discord.Interaction, receiver: discord.Member, amount: int):
    if receiver.id == interaction.user.id:
        return await interaction.response.send_message("❌ Bạn không thể tự chuyển tiền cho mình!", ephemeral=True)
    if amount < 10000:
        return await interaction.response.send_message("❌ Số tiền chuyển tối thiểu là 10,000 🪙", ephemeral=True)

    sender_data = await get_user(interaction.user.id)
    receiver_data = await get_user(receiver.id)

    if not sender_data or sender_data["balance"] < amount:
        return await interaction.response.send_message("❌ Bạn không đủ tiền trong ví!", ephemeral=True)
    if not receiver_data:
        return await interaction.response.send_message("❌ Người nhận chưa tạo tài khoản Casino!", ephemeral=True)

    fee = int(amount * TRANSFER_FEE)
    actual_amount = amount - fee

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (amount, str(interaction.user.id)))
        await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (actual_amount, str(receiver.id)))
        await db.execute("UPDATE bankroll SET jackpot = jackpot + ? WHERE id = 1", (fee,))
        await db.commit()

    await interaction.response.send_message(f"💸 **CHUYỂN TIỀN THÀNH CÔNG**\n📤 Gửi: {format_coin(amount)}\n📥 Nhận thực (Trừ 2% phí): {format_coin(actual_amount)}\n👤 Người nhận: {receiver.mention}")

@bot.tree.command(name="cuoptien", description="Trộm tiền của người khác (Có tỉ lệ bị phạt)")
@app_commands.checks.cooldown(1, 300)
async def rob_money(interaction: discord.Interaction, target: discord.Member):
    if target.id == interaction.user.id or target.bot:
        return await interaction.response.send_message("❌ Không hợp lệ!", ephemeral=True)

    robber = await get_user(interaction.user.id)
    victim = await get_user(target.id)

    if not robber or robber["balance"] < 50000:
        return await interaction.response.send_message("❌ Bạn cần 50,000 🪙 lót túi để đi cướp (nộp phạt nếu bị bắt)!", ephemeral=True)
    if not victim or victim["balance"] < 20000:
        return await interaction.response.send_message("❌ Người này quá nghèo, tha cho họ đi!", ephemeral=True)

    success = random.random() < 0.4 # 40% Tỉ lệ thành công
    
    if success:
        steal_pct = random.uniform(0.05, 0.15)
        stolen_amount = int(victim["balance"] * steal_pct)
        await update_balance(interaction.user.id, stolen_amount)
        await update_balance(target.id, -stolen_amount)
        await interaction.response.send_message(f"🥷 **VỤ CƯỚP TRÓT LỌT!**\nBạn đã lẻn vào nhà {target.mention} và cuỗm mất **{format_coin(stolen_amount)}**!")
    else:
        penalty = 50000
        await update_balance(interaction.user.id, -penalty)
        await update_balance(target.id, penalty)
        await interaction.response.send_message(f"🚨 **CẢNH SÁT!**\nBạn đã bị chó nhà {target.mention} cắn! Đánh rơi **{format_coin(penalty)}** bồi thường.")

# ==========================================
# CÁC MINIGAME (NHÓM)
# ==========================================

# 1. TÀI XỈU
@bot.tree.command(name="taixiu", description="Mở sòng Tài Xỉu (30s)")
@app_commands.checks.cooldown(1, 15)
async def play_taixiu(interaction: discord.Interaction):
    channel_id = f"tx_{interaction.channel_id}"
    if channel_id in bot.active_rooms:
        return await interaction.response.send_message("❌ Bàn Tài Xỉu đang mở tại kênh này!", ephemeral=True)
    
    bot.active_rooms.add(channel_id)
    jackpot_pool = await get_jackpot()
    end_time = int(time.time()) + 30
    
    embed = discord.Embed(title="🎲 BÀN TÀI XỈU ĐÃ MỞ", color=0xf1c40f)
    embed.description = f"⏳ **Đóng cược:** <t:{end_time}:R>\n💎 **Jackpot:** {format_coin(jackpot_pool)}\n\nNhấn nút bên dưới để đặt cược."
    
    view = TaiXiuView(channel_id)
    await interaction.response.send_message(embed=embed, view=view)
    message = await interaction.original_response()

    await asyncio.sleep(30)
    for child in view.children: child.disabled = True
    embed.description = "🛑 **ĐÃ ĐÓNG CƯỢC! LÊN ĐĨA...**"
    await message.edit(embed=embed, view=view)
    await asyncio.sleep(2) 

    d1, d2, d3 = random.randint(1, 6), random.randint(1, 6), random.randint(1, 6)
    total_sum = d1 + d2 + d3
    is_triple = (d1 == d2 == d3)
    result = "Bão" if is_triple else ("Xỉu" if total_sum <= 10 else "Tài")
    dice_emojis = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}
    visual_dice = f"{dice_emojis[d1]} {dice_emojis[d2]} {dice_emojis[d3]}"

    results_text, tax_collected = [], 0
    if is_triple and view.bets:
        split_prize = jackpot_pool // len(view.bets)
        for bet in view.bets:
            await update_balance(bet["user"].id, split_prize)
            results_text.append(f"🎉 {bet['user'].mention} nổ hũ **{format_coin(split_prize)}**!")
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE bankroll SET jackpot = 1000000 WHERE id = 1")
            await db.commit()
    else:
        for bet in view.bets:
            if bet["choice"] == result:
                net_win = int((bet["amount"] * 2) * (1 - TAX_RATE))
                tax_collected += int((bet["amount"] * 2) * TAX_RATE)
                await update_balance(bet["user"].id, net_win)
                results_text.append(f"🟢 {bet['user'].mention} thắng **{format_coin(net_win)}**")
            else:
                tax_collected += int(bet["amount"] * 0.05)
                results_text.append(f"🔴 {bet['user'].mention} mất **{format_coin(bet['amount'])}**")
        if tax_collected > 0: await update_jackpot(tax_collected)

    result_embed = discord.Embed(
        title=f"🎲 KẾT QUẢ: {visual_dice} ➡ {total_sum}",
        description=f"🔥 **CHUNG CUỘC: {result.upper()}** 🔥",
        color=0xe74c3c if result == "Tài" else 0x3498db if result == "Xỉu" else 0x9b59b6
    )
    log_str = "\n".join(results_text) if results_text else "Không có ai cược ván này 💀"
    result_embed.add_field(name="Bảng Phong Thần", value=log_str[:1024], inline=False)
    await interaction.channel.send(embed=result_embed)
    bot.active_rooms.remove(channel_id)

# 2. BẦU CUA (HỖ TRỢ MULTI-BETS TÍNH LÃI/LỖ GỘP)
@bot.tree.command(name="baucua", description="Mở sòng Bầu Cua (Được phép cược nhiều ô)")
@app_commands.checks.cooldown(1, 15)
async def play_baucua(interaction: discord.Interaction):
    channel_id = f"bc_{interaction.channel_id}"
    if channel_id in bot.active_rooms:
        return await interaction.response.send_message("❌ Bàn Bầu Cua đang mở tại kênh này!", ephemeral=True)
    
    bot.active_rooms.add(channel_id)
    end_time = int(time.time()) + 30
    
    embed = discord.Embed(title="🦀 BÀN BẦU CUA ĐÃ MỞ", color=0x1abc9c)
    embed.description = f"⏳ **Đóng cược:** <t:{end_time}:R>\n💡 *Có thể bấm nhiều nút để cược rải rác!*"
    
    view = BauCuaView(channel_id)
    await interaction.response.send_message(embed=embed, view=view)
    message = await interaction.original_response()

    await asyncio.sleep(30)
    for child in view.children: child.disabled = True
    embed.description = "🛑 **ĐÃ ĐÓNG CƯỢC! MỞ BÁT...**"
    await message.edit(embed=embed, view=view)
    await asyncio.sleep(2)

    symbols = ["Nai", "Bầu", "Gà", "Cá", "Cua", "Tôm"]
    emojis = {"Nai": "🦌", "Bầu": "🥒", "Gà": "🐔", "Cá": "🐟", "Cua": "🦀", "Tôm": "🦐"}
    r1, r2, r3 = random.choice(symbols), random.choice(symbols), random.choice(symbols)
    results_list = [r1, r2, r3]
    visual_result = f"{emojis[r1]} | {emojis[r2]} | {emojis[r3]}"

    net_profits = {}  
    payouts = {}      
    
    for bet in view.bets:
        uid = bet["user"].id
        net_profits.setdefault(uid, 0)
        payouts.setdefault(uid, 0)
        
        matches = results_list.count(bet["choice"])
        if matches > 0:
            won_amt = bet["amount"] * matches
            payouts[uid] += bet["amount"] + won_amt # Trả lại vốn + tiền thắng
            net_profits[uid] += won_amt             # Ghi nhận lãi
        else:
            net_profits[uid] -= bet["amount"]       # Ghi nhận lỗ

    for uid, payout in payouts.items():
        if payout > 0:
            await update_balance(uid, payout)

    results_text = []
    unique_users = {b["user"].id: b["user"] for b in view.bets}
    for uid, net in net_profits.items():
        user = unique_users[uid]
        if net > 0: results_text.append(f"🟢 {user.mention} Lãi ròng **{format_coin(net)}**")
        elif net < 0: results_text.append(f"🔴 {user.mention} Lỗ mất **{format_coin(abs(net))}**")
        else: results_text.append(f"⚪ {user.mention} Hòa vốn ván này")

    result_embed = discord.Embed(title="MỞ BÁT BẦU CUA", description=f"🔥 **KẾT QUẢ:** {visual_result} 🔥", color=0xf1c40f)
    log_str = "\n".join(results_text) if results_text else "Vắng như chùa Bà Đanh 💀"
    result_embed.add_field(name="Tổng Kết Lãi/Lỗ", value=log_str[:1024], inline=False)
    
    await interaction.channel.send(embed=result_embed)
    bot.active_rooms.remove(channel_id)

# 3. TRƯỜNG ĐUA THÚ
@bot.tree.command(name="duathu", description="Mở trường đua thú (Tỉ lệ ăn x3.5)")
@app_commands.checks.cooldown(1, 20)
async def play_race(interaction: discord.Interaction):
    channel_id = f"race_{interaction.channel_id}"
    if channel_id in bot.active_rooms:
        return await interaction.response.send_message("❌ Đang có cuộc đua diễn ra ở kênh này!", ephemeral=True)
    
    bot.active_rooms.add(channel_id)
    end_time = int(time.time()) + 20
    
    embed = discord.Embed(title="🏁 TRƯỜNG ĐUA THÚ", color=0x2ecc71)
    embed.description = f"⏳ **Đóng vé:** <t:{end_time}:R>\n🏅 **Tỉ lệ:** Ăn gấp **3.5** lần!"
    
    view = RacingView(channel_id)
    await interaction.response.send_message(embed=embed, view=view)
    message = await interaction.original_response()

    await asyncio.sleep(20)
    for child in view.children: child.disabled = True
    
    embed.description = "🛑 **ĐÃ ĐÓNG CƯỢC! CÁC TAY ĐUA VÀO VỊ TRÍ...**"
    await message.edit(embed=embed, view=view)
    await asyncio.sleep(2)
    
    embed.description = "💨 Cửa chuồng đã mở! Cuộc đua vô cùng khốc liệt..."
    await message.edit(embed=embed, view=view)
    await asyncio.sleep(3)

    racers = ["Rùa", "Thỏ", "Chó", "Ngựa"]
    emojis = {"Rùa": "🐢", "Thỏ": "🐇", "Chó": "🐕", "Ngựa": "🐎"}
    winner = random.choice(racers)
    
    results_text = []
    for bet in view.bets:
        if bet["choice"] == winner:
            win_amount = int(bet["amount"] * 3.5)
            await update_balance(bet["user"].id, win_amount)
            results_text.append(f"🏆 {bet['user'].mention} hốt bạc **{format_coin(win_amount - bet['amount'])}**")
        else:
            results_text.append(f"💀 {bet['user'].mention} tạch vé **{format_coin(bet['amount'])}**")

    result_embed = discord.Embed(title=f"🏁 KẾT QUẢ ĐUA: {emojis[winner]} {winner.upper()} VỀ NHẤT!", color=0xf1c40f)
    log_str = "\n".join(results_text) if results_text else "Không ai dám mua vé."
    result_embed.add_field(name="Bảng Vàng", value=log_str[:1024], inline=False)
    
    await interaction.channel.send(embed=result_embed)
    bot.active_rooms.remove(channel_id)

# ==========================================
# CÁC MINIGAME CÁ NHÂN (CHƠI ĐƠN)
# ==========================================

# 4. MÁY XÈNG (SLOTS)
@bot.tree.command(name="slots", description="Quay máy xèng Slot Machine")
@app_commands.describe(amount="Số tiền cược")
async def play_slots(interaction: discord.Interaction, amount: int):
    if amount < 10000:
        return await interaction.response.send_message("❌ Cược tối thiểu 10,000 🪙!", ephemeral=True)
        
    user_data = await get_user(interaction.user.id)
    if not user_data or user_data["balance"] < amount:
        return await interaction.response.send_message("❌ Bạn không đủ tiền để kéo xèng!", ephemeral=True)

    await update_balance(interaction.user.id, -amount)
    emojis = ["🍒", "🍇", "🍊", "💎", "🔔", "🎰"]
    
    embed = discord.Embed(title="🎰 SLOT MACHINE", description="🔀 | 🔀 | 🔀\n*Đang quay...*", color=0x95a5a6)
    await interaction.response.send_message(embed=embed)
    msg = await interaction.original_response()
    
    await asyncio.sleep(1.5)
    
    s1, s2, s3 = random.choice(emojis), random.choice(emojis), random.choice(emojis)
    
    if s1 == s2 == s3:
        multiplier = 10 if s1 == "🎰" else 5
        win_amount = amount * multiplier
        await update_balance(interaction.user.id, win_amount)
        embed.description = f"**{s1} | {s2} | {s3}**\n\n🎉 **JACKPOT!** Bạn thắng {multiplier}x: **{format_coin(win_amount)}**!"
        embed.color = 0xf1c40f
    elif s1 == s2 or s2 == s3 or s1 == s3:
        win_amount = int(amount * 1.5)
        await update_balance(interaction.user.id, win_amount)
        embed.description = f"**{s1} | {s2} | {s3}**\n\n🟢 Mấp mé! Bạn thắng x1.5: **{format_coin(win_amount)}**!"
        embed.color = 0x2ecc71
    else:
        embed.description = f"**{s1} | {s2} | {s3}**\n\n🔴 Trật lất! Bạn bay **{format_coin(amount)}**."
        embed.color = 0xe74c3c

    await msg.edit(embed=embed)

# 5. LẬT XU (COINFLIP)
@bot.tree.command(name="coinflip", description="Lật xu 50-50 với nhà cái")
@app_commands.choices(choice=[
    app_commands.Choice(name="Ngửa (Heads)", value="Ngửa"),
    app_commands.Choice(name="Sấp (Tails)", value="Sấp")
])
async def play_coinflip(interaction: discord.Interaction, choice: app_commands.Choice[str], amount: int):
    if amount < 10000:
        return await interaction.response.send_message("❌ Cược tối thiểu 10,000 🪙!", ephemeral=True)
        
    user_data = await get_user(interaction.user.id)
    if not user_data or user_data["balance"] < amount:
        return await interaction.response.send_message("❌ Bạn không đủ tiền!", ephemeral=True)

    await update_balance(interaction.user.id, -amount)
    
    result = random.choice(["Ngửa", "Sấp"])
    is_win = (choice.value == result)
    
    if is_win:
        win_amount = int(amount * 1.95) # Lật xu chỉ thu thuế 2.5% mỗi lượt thắng
        await update_balance(interaction.user.id, win_amount)
        msg = f"🪙 Đồng xu rơi vào mặt **{result}**. Bạn thắng **{format_coin(win_amount)}**!"
    else:
        msg = f"🪙 Đồng xu rơi vào mặt **{result}**. Bạn bay mất **{format_coin(amount)}**!"
        
    await interaction.response.send_message(msg)

if __name__ == "__main__":
    if not TOKEN:
        logger.error("CHƯA TÌM THẤY DISCORD_TOKEN TRONG FILE .ENV!")
    else:
        bot.run("TOKEN")