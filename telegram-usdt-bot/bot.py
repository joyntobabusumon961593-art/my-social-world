import logging
import os
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
DAILY_BONUS = Decimal(os.getenv("DAILY_BONUS_USDT", "0.01"))
REFERRAL_BONUS = Decimal(os.getenv("REFERRAL_BONUS_USDT", "0.05"))
MIN_WITHDRAW = Decimal(os.getenv("MIN_WITHDRAW_USDT", "1.00"))
NETWORK = os.getenv("USDT_NETWORK", "TRC20")
DB_PATH = os.getenv("DB_PATH", "bot.db")
TZ = ZoneInfo("Asia/Dhaka")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          user_id INTEGER PRIMARY KEY, username TEXT, balance TEXT NOT NULL DEFAULT '0',
          referred_by INTEGER, joined_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS daily_claims (
          user_id INTEGER NOT NULL, claim_date TEXT NOT NULL,
          PRIMARY KEY(user_id, claim_date)
        );
        CREATE TABLE IF NOT EXISTS withdrawals (
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
          amount TEXT NOT NULL, address TEXT NOT NULL, network TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', txid TEXT, created_at TEXT NOT NULL
        );
        """)
        con.commit()


def money(value: Decimal) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") or "0"


def user_row(user_id: int):
    with db() as con:
        return con.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    uid = user.id
    referrer = None
    if context.args:
        try:
            candidate = int(context.args[0])
            if candidate != uid and user_row(candidate):
                referrer = candidate
        except ValueError:
            pass

    with db() as con:
        existing = con.execute("SELECT user_id FROM users WHERE user_id=?", (uid,)).fetchone()
        if not existing:
            con.execute(
                "INSERT INTO users(user_id, username, referred_by, joined_at) VALUES(?,?,?,?)",
                (uid, user.username or "", referrer, datetime.now(TZ).isoformat())
            )
            if referrer:
                row = con.execute("SELECT balance FROM users WHERE user_id=?", (referrer,)).fetchone()
                new_balance = Decimal(row["balance"]) + REFERRAL_BONUS
                con.execute("UPDATE users SET balance=? WHERE user_id=?", (str(new_balance), referrer))
        else:
            con.execute("UPDATE users SET username=? WHERE user_id=?", (user.username or "", uid))
        con.commit()

    await update.message.reply_text(
        "স্বাগতম! 🎉\n\n"
        "এখানে Daily Bonus ও Referral-এর মাধ্যমে USDT balance জমাতে পারবেন। "
        "Withdraw অনুরোধ Admin ম্যানুয়ালি যাচাই করবেন।\n\n"
        "কমান্ড: /daily /balance /referrals /withdraw"
    )


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    row = user_row(update.effective_user.id)
    if not row:
        await update.message.reply_text("প্রথমে /start দিন।")
        return
    await update.message.reply_text(f"💰 আপনার ব্যালেন্স: {money(Decimal(row['balance']))} USDT")


async def daily(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    today = datetime.now(TZ).date().isoformat()
    with db() as con:
        if not con.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone():
            await update.message.reply_text("প্রথমে /start দিন।")
            return
        try:
            con.execute("INSERT INTO daily_claims(user_id, claim_date) VALUES(?,?)", (uid, today))
        except sqlite3.IntegrityError:
            await update.message.reply_text("আজকের Daily Bonus ইতিমধ্যে নিয়েছেন। আগামীকাল আবার চেষ্টা করুন।")
            return
        row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
        updated = Decimal(row["balance"]) + DAILY_BONUS
        con.execute("UPDATE users SET balance=? WHERE user_id=?", (str(updated), uid))
        con.commit()
    await update.message.reply_text(f"🎁 Daily Bonus পেয়েছেন: {money(DAILY_BONUS)} USDT\nনতুন ব্যালেন্স: {money(updated)} USDT")


async def referrals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    with db() as con:
        count = con.execute("SELECT COUNT(*) AS n FROM users WHERE referred_by=?", (uid,)).fetchone()["n"]
    bot = await context.bot.get_me()
    link = f"https://t.me/{bot.username}?start={uid}"
    await update.message.reply_text(
        f"👥 আপনার Referral Link:\n{link}\n\n"
        f"সফল Referral: {count}\nপ্রতি নতুন Referral-এ: {money(REFERRAL_BONUS)} USDT"
    )


async def withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if len(context.args) != 2:
        await update.message.reply_text(
            f"ব্যবহার: /withdraw পরিমাণ ওয়ালেট_ঠিকানা\n"
            f"Minimum: {money(MIN_WITHDRAW)} USDT | Network: {NETWORK}\n"
            "উদাহরণ: /withdraw 2.5 YOUR_WALLET_ADDRESS"
        )
        return
    try:
        amount = Decimal(context.args[0])
        if not amount.is_finite() or amount <= 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        await update.message.reply_text("সঠিক USDT পরিমাণ লিখুন।")
        return
    address = context.args[1].strip()
    if len(address) < 20 or len(address) > 120 or any(ch.isspace() for ch in address):
        await update.message.reply_text("ওয়ালেট ঠিকানাটি সঠিক মনে হচ্ছে না। আবার যাচাই করুন।")
        return
    with db() as con:
        row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
        if not row:
            await update.message.reply_text("প্রথমে /start দিন।")
            return
        current = Decimal(row["balance"])
        if amount < MIN_WITHDRAW:
            await update.message.reply_text(f"Minimum withdrawal {money(MIN_WITHDRAW)} USDT।")
            return
        if amount > current:
            await update.message.reply_text("আপনার ব্যালেন্স পর্যাপ্ত নয়।")
            return
        con.execute("UPDATE users SET balance=? WHERE user_id=?", (str(current - amount), uid))
        cur = con.execute(
            "INSERT INTO withdrawals(user_id, amount, address, network, created_at) VALUES(?,?,?,?,?)",
            (uid, str(amount), address, NETWORK, datetime.now(TZ).isoformat())
        )
        wid = cur.lastrowid
        con.commit()
    await update.message.reply_text(
        f"✅ Withdraw request জমা হয়েছে।\nRequest ID: #{wid}\n"
        f"পরিমাণ: {money(amount)} USDT\nStatus: Pending Admin Review"
    )
    try:
        await context.bot.send_message(
            ADMIN_ID,
            f"💸 নতুন Withdraw Request #{wid}\nUser: {uid}\nAmount: {money(amount)} USDT\n"
            f"Network: {NETWORK}\nAddress: {address}\n\n"
            f"Approve: /approve {wid}\nReject: /reject {wid}"
        )
    except Exception:
        log.exception("Could not notify admin about withdrawal %s", wid)


def is_admin(update: Update) -> bool:
    return update.effective_user and update.effective_user.id == ADMIN_ID


async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    with db() as con:
        rows = con.execute("SELECT * FROM withdrawals WHERE status='pending' ORDER BY id").fetchall()
    if not rows:
        await update.message.reply_text("কোনো pending withdrawal নেই।")
        return
    lines = [f"#{r['id']} | User {r['user_id']} | {money(Decimal(r['amount']))} USDT | {r['network']} | {r['address']}" for r in rows]
    await update.message.reply_text("\n".join(lines))


async def approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    if len(context.args) != 1 or not context.args[0].isdigit():
        await update.message.reply_text("ব্যবহার: /approve REQUEST_ID")
        return
    wid = int(context.args[0])
    with db() as con:
        row = con.execute("SELECT * FROM withdrawals WHERE id=? AND status='pending'", (wid,)).fetchone()
        if not row:
            await update.message.reply_text("Pending request পাওয়া যায়নি।")
            return
        con.execute("UPDATE withdrawals SET status='approved' WHERE id=?", (wid,))
        con.commit()
    await context.bot.send_message(row["user_id"], f"✅ আপনার Withdraw request #{wid} Admin approve করেছেন। পেমেন্ট সম্পন্ন হলে জানানো হবে।")
    await update.message.reply_text(f"Request #{wid} approved. এটি পেমেন্ট পাঠানো হয়েছে এমন অর্থ নয়।")


async def reject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    if len(context.args) != 1 or not context.args[0].isdigit():
        await update.message.reply_text("ব্যবহার: /reject REQUEST_ID")
        return
    wid = int(context.args[0])
    with db() as con:
        row = con.execute("SELECT * FROM withdrawals WHERE id=? AND status='pending'", (wid,)).fetchone()
        if not row:
            await update.message.reply_text("Pending request পাওয়া যায়নি।")
            return
        old = Decimal(row["amount"])
        user = con.execute("SELECT balance FROM users WHERE user_id=?", (row["user_id"],)).fetchone()
        con.execute("UPDATE users SET balance=? WHERE user_id=?", (str(Decimal(user["balance"]) + old), row["user_id"]))
        con.execute("UPDATE withdrawals SET status='rejected' WHERE id=?", (wid,))
        con.commit()
    await context.bot.send_message(row["user_id"], f"❌ Withdraw request #{wid} reject হয়েছে। {money(old)} USDT balance-এ ফেরত দেওয়া হয়েছে।")
    await update.message.reply_text(f"Request #{wid} rejected; balance refunded.")


async def paid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return
    if len(context.args) != 2:
        await update.message.reply_text("ব্যবহার: /paid REQUEST_ID TRANSACTION_ID")
        return
    wid, txid = context.args
    if not wid.isdigit():
        await update.message.reply_text("সঠিক Request ID দিন।")
        return
    with db() as con:
        row = con.execute("SELECT * FROM withdrawals WHERE id=? AND status='approved'", (int(wid),)).fetchone()
        if not row:
            await update.message.reply_text("Approved request পাওয়া যায়নি।")
            return
        con.execute("UPDATE withdrawals SET status='paid', txid=? WHERE id=?", (txid, int(wid)))
        con.commit()
    await context.bot.send_message(row["user_id"], f"🎉 আপনার Withdraw #{wid} paid হয়েছে। TXID: {txid}")
    await update.message.reply_text(f"Request #{wid} marked paid. নিশ্চিত করুন transfer সত্যিই সম্পন্ন হয়েছে।")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start - শুরু\n/balance - ব্যালেন্স\n/daily - Daily Bonus\n"
        "/referrals - Referral Link\n/withdraw - Withdraw request\n/help - Help"
    )


def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("daily", daily))
    app.add_handler(CommandHandler("referrals", referrals))
    app.add_handler(CommandHandler("withdraw", withdraw))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("approve", approve))
    app.add_handler(CommandHandler("reject", reject))
    app.add_handler(CommandHandler("paid", paid))
    app.add_handler(CommandHandler("help", help_command))
    log.info("USDT earning bot is starting")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
