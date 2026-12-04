from keep_alive import keep_alive
keep_alive()


# -*- coding: utf-8 -*-
"""
Gmail Work BD - Telegram Micro Tasking Bot (Ultimate Edition)
Fully Optimized, High-Speed Broadcast, Auto-Delete Credentials, Multi-Channel Force Join, 
Dynamic Withdraw Control (ON/OFF & Min/Max), Instant Referral Alerts & Enhanced UI.
"""

import asyncio
import datetime
import html
import io
import logging
import os
import re
import sqlite3
import sys
import secrets
import random
import warnings
import time
from typing import Dict, List, Optional, Tuple, Union
from contextlib import contextmanager
from queue import Queue
import threading

import pyotp

# Try importing openpyxl for Excel spreadsheet generation
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

from telegram import (
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.warnings import PTBUserWarning
from telegram.error import Forbidden, BadRequest, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

warnings.filterwarnings("ignore", category=PTBUserWarning)

import inspect as _inspect

_KB_HAS_STYLE = "style" in _inspect.signature(KeyboardButton.__init__).parameters
_IKB_HAS_STYLE = "style" in _inspect.signature(InlineKeyboardButton.__init__).parameters

def kb_btn(text: str, style: str = "primary") -> KeyboardButton:
    if _KB_HAS_STYLE:
        return KeyboardButton(text, style=style)
    return KeyboardButton(text, api_kwargs={"style": style})

def ikb_btn(text: str, style: str = "primary", **kwargs) -> InlineKeyboardButton:
    if _IKB_HAS_STYLE:
        return InlineKeyboardButton(text, style=style, **kwargs)
    return InlineKeyboardButton(text, api_kwargs={"style": style}, **kwargs)

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# -----------------------------------------------------------------------------
# LOGGING SETUP
# -----------------------------------------------------------------------------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("Gmail_Work_BD")

# -----------------------------------------------------------------------------
# DATABASE CONNECTION POOL & INIT
# -----------------------------------------------------------------------------
DB_FILE = os.getenv("DB_FILE", "bot_database.db")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = (os.getenv("ADMIN_ID") or os.getenv("ADMIN_IDS") or "").strip()

class DatabasePool:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._pool = Queue()
        self._max_connections = 50
        self._min_connections = 5
        self._create_initial_pool()
        logger.info(f"Database pool initialized with {self._min_connections} connections")

    def _create_initial_pool(self):
        for _ in range(self._min_connections):
            conn = self._create_connection()
            self._pool.put(conn)

    def _create_connection(self):
        conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=10000")
        conn.execute("PRAGMA temp_store=MEMORY")
        return conn

    @contextmanager
    def get_connection(self):
        conn = None
        try:
            conn = self._pool.get(timeout=10.0)
            yield conn
        except Exception as e:
            if conn:
                self._pool.put(conn)
            raise e
        finally:
            if conn:
                self._pool.put(conn)

    def reload_pool(self):
        old_conns = []
        while not self._pool.empty():
            try:
                old_conns.append(self._pool.get_nowait())
            except Exception:
                break
        for c in old_conns:
            try:
                c.close()
            except Exception:
                pass
        self._create_initial_pool()
        logger.info("Database pool reloaded after restore.")

_db_pool = DatabasePool()

def get_db():
    return _db_pool.get_connection()

def get_db_direct():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn

def init_db():
    with get_db_direct() as conn:
        cursor = conn.cursor()

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            balance REAL DEFAULT 0.0,
            referral_code TEXT UNIQUE,
            referred_by INTEGER,
            ref_count INTEGER DEFAULT 0,
            ref_earnings REAL DEFAULT 0.0,
            is_banned INTEGER DEFAULT 0,
            joined_at TIMESTAMP,
            language TEXT DEFAULT 'bn',
            custom_ref_fixed REAL DEFAULT NULL
        )
        """)
        try:
            cursor.execute("ALTER TABLE users ADD COLUMN custom_ref_fixed REAL DEFAULT NULL")
        except sqlite3.OperationalError:
            pass
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_referral_code ON users(referral_code)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_referred_by ON users(referred_by)")

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_submissions (
            submission_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            task_type TEXT,
            submitted_username TEXT,
            submitted_password TEXT,
            secret_key_2fa TEXT,
            cookies_data TEXT DEFAULT '',
            status TEXT DEFAULT 'Pending',
            reward_amount REAL DEFAULT 0.0,
            reject_reason TEXT DEFAULT '',
            is_archived INTEGER DEFAULT 0,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        )
        """)
        
        try:
            cursor.execute("ALTER TABLE task_submissions ADD COLUMN is_archived INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
        try:
            cursor.execute("ALTER TABLE task_submissions ADD COLUMN category_label TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS old_gmail_categories (
            cat_key TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            rate REAL NOT NULL,
            rate_2fa REAL DEFAULT 40.0,
            created_at TEXT
        )
        """)

        try:
            cursor.execute("ALTER TABLE old_gmail_categories ADD COLUMN rate_2fa REAL DEFAULT 40.0")
        except sqlite3.OperationalError:
            pass
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_submissions_user_id ON task_submissions(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_submissions_status ON task_submissions(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_submissions_username ON task_submissions(submitted_username)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_submissions_archived ON task_submissions(is_archived)")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_notify_msgs (
            sub_id INTEGER PRIMARY KEY,
            chat_id TEXT,
            message_id INTEGER
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            method TEXT,
            number TEXT,
            amount REAL,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP
        )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_withdrawals_user_id ON withdrawals(user_id)")
        # Backward-compatible fields for USDT accounting.
        for col_name, col_type in [
            ("usdt_amount", "REAL"),
            ("usdt_fee", "REAL"),
            ("usdt_rate", "REAL"),
            ("currency", "TEXT"),
            ("log_msg_id", "INTEGER"),
            ("operator", "TEXT"),
        ]:
            try:
                cursor.execute(f"ALTER TABLE withdrawals ADD COLUMN {col_name} {col_type}")
            except sqlite3.OperationalError:
                pass

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS sub_admins (
            user_id INTEGER PRIMARY KEY,
            added_by INTEGER,
            created_at TIMESTAMP
        )
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS referral_commissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER NOT NULL,
            referred_user_id INTEGER NOT NULL,
            submission_id INTEGER NOT NULL UNIQUE,
            task_amount REAL NOT NULL,
            commission_mode TEXT NOT NULL,
            commission_rate REAL NOT NULL,
            commission_amount REAL NOT NULL,
            status TEXT DEFAULT 'Credited',
            created_at TIMESTAMP
        )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ref_comm_referrer ON referral_commissions(referrer_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ref_comm_sub ON referral_commissions(submission_id)")

        default_settings = {
            "gmail_task_price": "22.00",
            "gmail_default_password": "aass1122",
            "wd_bkash_active": "ON",
            "wd_nagad_active": "ON",
            "wd_usdt_active": "ON",
            "min_withdraw_bkash": "50.0",
            "bkash_charge_bdt": "0.0",
            "nagad_charge_bdt": "0.0",
            "max_withdraw_bkash": "5000.0",
            "min_withdraw_nagad": "50.0",
            "max_withdraw_nagad": "5000.0",
            "wd_recharge_active": "OFF",
            "min_withdraw_recharge": "20.0",
            "max_withdraw_recharge": "1000.0",
            "recharge_charge_bdt": "0.0",
            "recharge_supported_sims": "Grameenphone, Robi, Banglalink, Teletalk, Skitto, Cirkle, Ryze",
            "min_withdraw_usdt": "0.25",
            "max_withdraw_usdt": "100.0",
            "usdt_fee": "0.05",
            "usdt_rate_bdt": "120.0",
            "usdt_charge_enabled": "ON",
            "usdt_charge_usdt": "0.05",
            "admin_id": ADMIN_ID,
            "bot_display_name": "Gmail Work BD",
            "welcome_banner_file_id": "",
            "support_handle": "https://t.me/TrustVaultMailsOwners",
            "official_channel_link": "https://t.me/TrustVaultMailsOfficial",
            "referral_system_active": "ON",
            "ref_commission_mode": "percent",
            "ref_fixed_amount": "5.0",
            "ref_bonus_percent": "10.0",
            "force_join_enabled": "OFF",
            "force_channels_list": "@TrustVaultMailsOfficial|https://t.me/TrustVaultMailsOfficial",
            "gmail_task_active": "ON",
            "bulk_gmail_task_active": "ON",
            "old_gmail_task_active": "ON",
            "new_2fa_price": "25.00",
            "old_2fa_price": "40.00",
            "new_gmail_2fa_active": "ON",
            "old_gmail_2fa_active": "ON",
            "new_used_gmail_active": "ON",
            "new_used_gmail_price": "15.00",
            "new_used_gmail_password": "aass1122",
            "old_gmail_default_password": "oldpass123",
            "old_gmail_recovery_email": "",
            "maintenance_mode": "OFF",
            "video_tutorial_active": "OFF",
            "video_tutorial_value": "",
            "work_rules_active": "ON",
            "payout_log_active": "OFF",
            "payout_log_chat": "",
            "task_notify_chat": "",
            "wd_notify_chat": "",
            "backup_notify_chat": "",
            "ref_notify_chat": "",
            "work_rules_text": "📖 <b>কাজের নিয়মাবলি (Work Rules)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n১. প্রতিটি Gmail অবশ্যই নির্ধারিত পাসওয়ার্ড দিয়ে তৈরি করতে হবে।\n২. ভুয়া বা একই Gmail বারবার জমা দেবেন না।\n৩. রিভিউ হতে সাধারণত ২৪–৪৮ ঘণ্টা সময় লাগে।\n৪. মিনিমাম ব্যালেন্স হলেই সাথে সাথে Withdraw করতে পারবেন।",
        }

        for key, val in default_settings.items():
            cursor.execute("INSERT OR IGNORE INTO admin_settings (key, value) VALUES (?, ?)", (key, str(val)))

        # One-time migration for the old mismatched Force Join default.
        cursor.execute("SELECT value FROM admin_settings WHERE key = ?", ("force_channels_list",))
        fj_row = cursor.fetchone()
        if fj_row and fj_row["value"] == "@TrustVaultMails_Owners|https://t.me/TrustVaultMailsOfficial":
            cursor.execute(
                "UPDATE admin_settings SET value = ? WHERE key = ?",
                ("@TrustVaultMailsOfficial|https://t.me/TrustVaultMailsOfficial", "force_channels_list")
            )

        if ADMIN_ID:
            cursor.execute(
                "UPDATE admin_settings SET value = ? WHERE key = ?",
                (ADMIN_ID, "admin_id")
            )
            primary_id = next((int(x.strip()) for x in ADMIN_ID.split(",") if x.strip().isdigit()), None)
            if primary_id is not None:
                cursor.execute("DELETE FROM sub_admins WHERE user_id != ?", (primary_id,))
        cursor.execute("SELECT value FROM admin_settings WHERE key = 'old_cats_seeded'")
        if not cursor.fetchone():
            cursor.execute("SELECT COUNT(*) FROM old_gmail_categories")
            if cursor.fetchone()[0] == 0:
                now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cursor.execute(
                    "INSERT OR IGNORE INTO old_gmail_categories (cat_key, label, rate, created_at) VALUES (?, ?, ?, ?)",
                    ("old1", "2018 - 2024 Old", 35.0, now_ts)
                )
            cursor.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES ('old_cats_seeded', '1')")
        conn.commit()
    logger.info("Database initialized successfully.")

# -----------------------------------------------------------------------------
# CENTRALIZED MULTILINGUAL TRANSLATION SYSTEM
# -----------------------------------------------------------------------------
MESSAGES = {
    "bn": {
        "btn_task": "⚡ Gmail Work",
        "btn_wallet": "👛 Wallet",
        "btn_ref": "👥 My Referrals",
        "btn_withdraw": "💸 Withdraw",
        "btn_support": "🎧 Support",
        "btn_lang": "🌐 Language",
        "btn_admin_panel": "👑 Admin Panel",
        "btn_video_tutorial": "🎬 Video Tutorial",
        "btn_work_rules": "📖 Work Rules",
        "btn_main_menu": "🏠 Main Menu",
        "btn_cancel": "✖️ Cancel",
        "btn_gmail": "✦ New Fresh Gmail",
        "btn_bulk_gmail": "📦 Bulk Gmail Work",
        "btn_new_single": "✦ Single Fresh Gmail",
        "btn_new_bulk": "📦 Bulk Fresh Gmail",
        "btn_new_2fa": "🔐 Fresh Gmail 2FA",
        "btn_old_2fa": "🔐 Old Gmail 2FA",
        "btn_old_gmail": "♻️ Old Gmail Work",
        "btn_old_single": "♻️ Single Old Gmail",
        "btn_old_bulk": "📦 Bulk Old Gmail",
        "btn_used_gmail": "💠 New Used Gmail",
        "btn_used_single": "💠 Single Used Gmail",
        "btn_used_bulk": "📦 Bulk Used Gmail",
        "btn_back_gmail_work": "↩️ Back to Gmail Work",
        "btn_adm_grp_tasks": "📋 Tasks & Payouts",
        "btn_adm_grp_rates": "🏷️ Prices & Passwords",
        "btn_adm_grp_users": "👥 Users & Broadcast",
        "btn_adm_grp_sys": "⚙️ Settings & Backup",
        "btn_adm_back": "↩️ Back to Admin Panel",
        "btn_old_cats": "♻️ Old Gmail Categories",
        "btn_gen_2fa": "🔑 2FA Code Generate করুন",
        "btn_acct_done": "✅ একাউন্ট খোলা শেষ",
        "btn_bkash": "💳 Bkash",
        "btn_nagad": "💳 Nagad",
        "btn_usdt": "💎 USDT (BEP-20)",
        "btn_binance_uid": "🔶 Binance UID",
        "btn_binance_uid": "🔶 Binance UID",
        "btn_recharge": "📱 Mobile Recharge",
        "btn_pending_tasks": "📩 Pending Tasks",
        "btn_held_tasks": "⏳ Held Tasks",
        "btn_task_search": "🔍 Task Search",
        "btn_user_export": "📂 User Export",
        "btn_pwd_mgr": "🔑 Password Manager",
        "btn_price_mgr": "🏷️ Price Manager",
        "btn_wd_reqs": "💸 Withdraw Requests",
        "btn_sys_settings": "⚙️ System Settings",
        "btn_live_stats": "📈 Live Stats",
        "btn_broadcast": "📢 Broadcast",
        "btn_backup_db": "💾 Backup DB",
        "btn_restore_db": "🔄 Restore DB",

        "btn_bulk_approve": "✅ Approve All",
        "btn_bulk_reject": "✖️ Reject All",
        "btn_excel_export": "📊 Spreadsheet UI",
        "btn_user_mgmt": "👥 User Management",
        "btn_admin_mgmt": "👑 Admin Control",
        "btn_adm_ref_settings": "👥 Referral Settings",

        "maintenance_msg": "⚙️ **বটটি বর্তমানে মেইনটেনেন্স মোডে রয়েছে। দয়া করে কিছুক্ষণ পর চেষ্টা করুন।**",
        "banned_msg": "❌ আপনার অ্যাকাউন্টটি সিস্টেমে নিষিদ্ধ করা হয়েছে।",
        "force_join_msg": "📢 **চ্যানেল ভেরিফিকেশন**\n━━━━━━━━━━━━━━━━━━━━━━\nবটটি ব্যবহার করতে নিচের অফিশিয়াল চ্যানেলগুলোতে জয়েন করে **Verify** বাটনে চাপ দিন:",
        "btn_join_channel": "Join Channel",
        "btn_verify": "Verify",
        "force_join_success": "✅ **ধন্যবাদ! আপনার চ্যানেল ভেরিফিকেশন সফল হয়েছে।**",
        "force_join_fail": "❌ আপনি এখনো সবগুলো চ্যানেলে জয়েন করেননি! সব চ্যানেলে জয়েন করে পুনরায় চেষ্টা করুন।",
        "welcome_msg": "✨ **স্বাগতম, {name}!**\n━━━━━━━━━━━━━━━━━━━━━━\n**{bot_name}**-এ আপনাকে স্বাগতম।\nসহজ **New & Old Gmail** কাজ সম্পন্ন করে দ্রুত ও নিরাপদে আয় করুন।\n━━━━━━━━━━━━━━━━━━━━━━\n⚡ **কাজ শুরু করতে নিচের `⚡ Gmail Work` বাটনে চাপ দিন।**",
        "ref_new_user_joined": "🎉 **নতুন রেফারেল যোগ হয়েছে!**\n━━━━━━━━━━━━━━━━━━━━━━\n👤 **ইউজার:** {name}\n🆔 **ইউজার আইডি:** <code>{user_id}</code>\n\nকর্মী কাজ সম্পন্ন করলে আপনি পাবেন ১০% সরাসরি কমিশন!",
        "wd_all_disabled": "❌ বর্তমানে সকল পেমেন্ট মেথড বন্ধ রয়েছে। অনুগ্রহ করে পরে চেষ্টা করুন।",
        "task_cat_prompt": "📂 **Gmail Work Menu**\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের যেকোনো একটি কাজের ধরন বেছে নিন:",
        "task_off_gmail": "❌ জিমেইলের কাজ বর্তমানে বন্ধ রয়েছে।",
        "gmail_guidelines": "✨ <b>New Fresh Gmail Work</b>\n━━━━━━━━━━━━━━━━━━━━━━\n💵 <b>রেট (প্রতি জিমেইল):</b> ৳{price}\n🔑 <b>পাসওয়ার্ড (ট্যাপ করে কপি করুন):</b> <code>{fixed_pass}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n<b>কাজের নিয়মাবলি:</b>\n১. উপরের পাসওয়ার্ড দিয়ে একটি নতুন Gmail তৈরি করুন।\n২. তৈরি করা Gmail অ্যাড্রেসটি নিচে লিখে পাঠান।\n৩. এরপর নিচের <b>Submit Gmail</b> বাটনে চাপ দিন।\n\n⚠️ <b>সতর্কতা:</b> বটে Gmail জমা দেওয়ার সাথে সাথেই আপনার ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করে দেবেন, নাহলে কাজটি <b>Rejected</b> হবে!",
        "btn_done": "✅ Submit Gmail",
        "file_received_msg": "📄 **ফাইল/ডেটা সফলভাবে গ্রহণ করা হয়েছে!**\n\nকাজটি রিভিউয়ের জন্য জমা দিতে নিচে **'✅ Submit Gmail'** বাটনে চাপ দিন।",
        "no_file_or_data_err": "⚠️ **কোনো ফাইল বা ডেটা পাওয়া যায়নি!**\n\nপ্রথমে এক্সেল ফাইল (.xlsx) বা টেক্সট পাঠান, তারপর **'✅ Submit Gmail'** বাটনে চাপ দিন।",
        "otp_prompt_secret": "🔑 **আপনার 2FA Secret Key-টি প্রদান করুন:**\n\nঅ্যাপ থেকে প্রাপ্ত সিক্রেট কোডটি নিচে মেসেজ করুন:",
        "otp_invalid_secret": "❌ **ভুল সিক্রেট কোড!**\n\nদয়া করে সঠিক ৩২ অক্ষরের বেস৩২ সিক্রেট কি পাঠান:",
        "otp_verified_msg": "✅ **ওটিপি সিক্রেট কি ভেরিফাই হয়েছে!**\n━━━━━━━━━━━━━━━━━━━━━━\n🔐 **সিক্রেট কি:** <code>{secret}</code>\n🔢 **লাইভ OTP:** <code>{otp}</code> (ট্যাপ করে কপি করুন)\n━━━━━━━━━━━━━━━━━━━━━━\nএই কোডটি দিয়ে অ্যাকাউন্ট ভেরিফিকেশন সম্পন্ন করুন।\nসম্পন্ন হলে **'✅ একাউন্ট খোলা শেষ'** বাটনে চাপ দিন।",
        "otp_need_verify_first": "⚠️ **প্রথমে 2FA সিক্রেট কি ভেরিফাই করুন!**\n\n'🔑 2FA Code Generate করুন' বাটনে চাপ দিন।",
        "enter_username_prompt": "👤 **আপনার অ্যাকাউন্টের ইউজারনেম/ইমেইল/UID টাইপ করে পাঠান:**",
        "task_submitted_success": "🎉 <b>টাস্ক সফলভাবে জমা দেওয়া হয়েছে!</b> ✨\n━━━━━━━━━━━━━━━━━━━━━━\n🆔 <b>টাস্ক আইডি:</b> #{sub_id}\n📱 <b>টাইপ:</b> {task_display}\n👤 <b>ইউজারনেম:</b> <code>{username}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n🔍 <b>আপনার তথ্য সফলভাবে পাওয়া গেছে!</b>\n\nআগামী ২৪ থেকে ৪৮ ঘণ্টার মধ্যে আপনার একাউন্ট চেক করে ব্যালেন্স যোগ করে দেওয়া হবে।\n\nএডমিন রিভিউ করে দ্রুত আপনার ওয়ালেটে ব্যালেন্স যুক্ত করে দেবে।\n\nধন্যবাদ!",
        "bulk_gmail_guidelines": "📦 <b>Bulk Fresh Gmail Work (একসাথে অনেকগুলো জমা)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n💵 <b>রেট (প্রতি জিমেইল):</b> ৳{price}\n🔑 <b>সবগুলোর জন্য একই পাসওয়ার্ড (ট্যাপ করে কপি করুন):</b>\n<code>{fixed_pass}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n<b>কাজের নিয়ম:</b>\n১. উপরের একই পাসওয়ার্ড দিয়ে আপনার সব নতুন Gmail তৈরি করুন।\n২. এরপর সবগুলো Gmail অ্যাড্রেস <b>প্রতি লাইনে ১টি করে</b> নিচে লিখে পাঠান।\n\n<b>উদাহরণ:</b>\n<code>mail1@gmail.com\nmail2@gmail.com\nmail3@gmail.com</code>\n\n⚠️ <b>সতর্কতা:</b> বটে Gmail জমা দেওয়ার সাথে সাথেই আপনার ডিভাইস থেকে সবগুলো অ্যাকাউন্ট <b>Logout</b> করে দেবেন, নাহলে কাজটি <b>Rejected</b> হবে!",
        "bulk_gmail_submitted_success": "✅ <b>Bulk Gmail সফলভাবে জমা হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n📧 <b>মোট জমা:</b> {count} টি জিমেইল\n⏳ <b>স্ট্যাটাস:</b> রিভিউ পেন্ডিং (২৪–৪৮ ঘণ্টা)\n━━━━━━━━━━━━━━━━━━━━━━\n⚠️ <b>জরুরি:</b> এখনই আপনার ডিভাইস থেকে সবগুলো অ্যাকাউন্ট <b>Logout</b> করুন, নাহলে কাজটি <b>Rejected</b> হবে!\nঅ্যাডমিন চেক করে এপ্রুভ করলেই ব্যালেন্স ওয়ালেটে যোগ হবে।",
        "gmail_submitted_success": "✅ <b>Gmail সফলভাবে জমা হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n🆔 <b>টাস্ক আইডি:</b> #{sub_id}\n⏳ <b>স্ট্যাটাস:</b> রিভিউ পেন্ডিং (২৪–৪৮ ঘণ্টা)\n━━━━━━━━━━━━━━━━━━━━━━\n⚠️ <b>জরুরি:</b> এখনই আপনার ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করুন, নাহলে কাজটি <b>Rejected</b> হবে!\nচেক সম্পন্ন হলেই আপনার ওয়ালেটে ব্যালেন্স যোগ করে দেওয়া হবে।",
        "operation_cancelled": "❌ কাজটি বাতিল করা হয়েছে।",
        "returning_main_menu": "🔙 মূল মেনুতে ফিরে যাচ্ছেন...",

        "wallet_text": "👛 **আপনার ওয়ালেট ড্যাশবোর্ড**\n━━━━━━━━━━━━━━━━━━━━━━\n💰 **বর্তমান ব্যালেন্স:** `৳{balance:.2f}`\n💵 **USDT সমমূল্য:** `${usdt_balance:.4f}` *(রেট: ৳{usdt_rate:.2f})*\n━━━━━━━━━━━━━━━━━━━━━━\n💸 **পেন্ডিং উইথড্র:** `৳{pending_wd:.2f}`\n📈 **সর্বমোট আয়:** `৳{lifetime:.2f}`\n👥 **রেফারেল আয়:** `৳{ref_earnings:.2f}`\n━━━━━━━━━━━━━━━━━━━━━━\n✅ **এপ্রুভড:** {completed}  |  ⏳ **পেন্ডিং:** {pending}\n⌛ **হোল্ড:** {held}  |  ❌ **রিজেক্ট:** {rejected}",
        "wd_gateway_prompt": "💸 **উইথড্র পেমেন্ট মেথড**\n━━━━━━━━━━━━━━━━━━━━━━\nআপনি কোন মাধ্যমে টাকা উত্তোলন করতে চান?",
        "wd_invalid_method": "❌ সঠিক উইথড্রয়াল মেথড নির্বাচন করুন।",
        "wd_enter_account_usdt": "📱 **আপনার USDT (BEP-20) ওয়ালেট অ্যাড্রেস লিখুন:**",
        "wd_enter_account_binance_uid": "🆔 **আপনার Binance UID লিখুন:**",
        "wd_enter_account_mfs": "📱 **আপনার {method} অ্যাকাউন্ট নম্বর লিখুন (১১-১৪ ডিজিট):**",
        "wd_invalid_account": "❌ ভুল অ্যাকাউন্ট নম্বর! সঠিক ১১ ডিজিটের নম্বর দিন।",
        "wd_enter_amount": "💵 **উইথড্র করার পরিমাণ লিখুন:**\n━━━━━━━━━━━━━━━━━━━━━━\n💰 আপনার বর্তমান ব্যালেন্স: ৳{balance:.2f}\n🔻 সর্বনিম্ন সীমা: ৳{min_limit}\n🔺 সর্বোচ্চ সীমা: ৳{max_limit}",
        "wd_invalid_amount_number": "❌ সঠিক সংখ্যা লিখুন (যেমন: ১০০, ২০০.৫):",
        "wd_min_limit_err": "❌ সর্বনিম্ন উইথড্রসীমা ৳{min_limit}! পুনরায় চেষ্টা করুন।",
        "wd_max_limit_err": "❌ সর্বোচ্চ উইথড্রসীমা ৳{max_limit}! পুনরায় চেষ্টা করুন।",
        "wd_insufficient_bal": "❌ আপনার অ্যাকাউন্টে পর্যাপ্ত ব্যালেন্স নেই! পুনরায় চেষ্টা করুন।",
        "wd_usdt_fee_err": "❌ ফি বাদ দেওয়ার পরে পরিমাণ ০ এর কম! বড় পরিমাণ লিখুন।",
        "wd_success_msg": "🧾 **উইথড্র রিসিপ্ট #{wd_id}**\n━━━━━━━━━━━━━━━━━━━━━━\n💳 **মেথড:** {method}\n📞 **অ্যাকাউন্ট:** `{number}`\n💵 **পরিমাণ:** `৳{amount:.2f}`{fee_text}\n⏳ **স্ট্যাটাস:** পেন্ডিং রিভিউ *(১২–২৪ ঘণ্টা)*\n━━━━━━━━━━━━━━━━━━━━━━\n✅ পেমেন্ট সম্পন্ন হলেই আপনাকে নোটিফিকেশন দেওয়া হবে।",

        "ref_text": "👥 **আপনার ব্যক্তিগত রেফারেল প্রোগ্রাম** 💎\n━━━━━━━━━━━━━━━━━━━━━━\nআপনার রেফারেল লিঙ্ক ব্যবহার করে বন্ধুদের আমন্ত্রণ জানান। আপনার আমন্ত্রিত কর্মী যতগুলো কাজ সম্পন্ন ও এপ্রুভ করাবে, প্রতিটি কাজের ওপর আপনি পাবেন সরাসরি **{ref_percent}% কমিশন** আপনার ওয়ালেটে।\n\n🔗 **আপনার রেফারেল লিঙ্ক:**\n<code>{ref_link}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n📊 **রেফারেল ট্র্যাকার:**\n• মোট আমন্ত্রিত কর্মী: <code>{ref_count}</code> জন\n• রেফারেল বোনাস থেকে আয়: <code>৳{ref_earnings:.2f}</code>",
        "support_text": "🎧 **সাপোর্ট ও কমিউনিটি সেন্টার**\n━━━━━━━━━━━━━━━━━━━━━━\nযেকোনো সমস্যা, পেমেন্ট তথ্য বা সহায়তার জন্য সরাসরি অ্যাডমিনের সাথে যোগাযোগ করুন এবং অফিশিয়াল চ্যানেলে যুক্ত থাকুন।",
        "btn_admin_support": "Admin Support",
        "btn_official_channel": "Official Channel",
        "lang_select_prompt": "🌐 **ভাষা নির্বাচন করুন / Select Language:**\n\nনিচের বাটন থেকে আপনার পছন্দের ভাষা নির্বাচন করুন:",
        "lang_set_bn": "✅ বটের ভাষা সফলভাবে **বাংলা** করা হয়েছে।",
        "lang_set_en": "✅ Bot language set to **English**.",

        "user_task_approved": "✅ <b>অভিনন্দন!</b> আপনার [{task_display}] কাজ (<code>{username}</code>) এপ্রুভ হয়েছে। ৳{reward:.2f} ব্যালেন্সে যোগ হয়েছে।",
        "user_task_rejected": "❌ <b>আপনার [{task_display}] কাজ ({username}) রিজেক্ট করা হয়েছে।</b>\n📋 <b>কারণ:</b> {reason}",
        "user_task_held": "⏳ <b>আপনার টাস্ক #{sub_id} হোল্ডে রাখা হয়েছে।</b>\n\n<b>কারণ:</b>\nআপনার কাজটি ম্যানুয়াল রিভিউর অধীনে রয়েছে।",
        "user_ref_commission": "🎉 <b>রেফারেল কমিশন যুক্ত হয়েছে!</b>\n\nআপনার রেফারকৃত কর্মী একটি কাজ সম্পন্ন করায় আপনি <b>৳{bonus:.2f}</b> কমিশন পেয়েছেন।",
        "user_wd_approved": "✅ <b>আপনার উইথড্র রিকোয়েস্ট #{wd_id} সফলভাবে সম্পন্ন হয়েছে!</b>\n💵 <b>৳{amount:.2f}</b> আপনার <code>{number}</code> নম্বরে পাঠানো হয়েছে।",
        "user_wd_rejected": "❌ <b>আপনার উইথড্র রিকোয়েস্ট #{wd_id} রিজেক্ট করা হয়েছে।</b>\n💵 <b>৳{amount:.2f}</b> আপনার ওয়ালেটে রিফান্ড (ফেরত) করা হয়েছে।",

        "admin_dash_title": "👑 **{bot_name}: অ্যাডমিন প্যানেল** 👑\n━━━━━━━━━━━━━━━━━━━━━━\n👥 **মোট ইউজার:** {total_users} জন\n⏳ **পেন্ডিং কাজ:** {pending_tasks} টি\n⌛ **হোল্ড কাজ:** {held_tasks} টি\n💸 **পেন্ডিং উইথড্র:** {pending_wd} টি\n━━━━━━━━━━━━━━━━━━━━━━\nযেকোনো বিষয় কনফিগার বা ভেরিফাই করতে নিচের মেনুগুলো ব্যবহার করুন।",
        "admin_no_pending_tasks": "✅ কোনো পেন্ডিং টাস্ক নেই।",
        "admin_pending_tasks_title": "📩 **পেন্ডিং টাস্ক লিস্ট (সর্বশেষ ১০টি):**\n\n",
        "admin_no_held_tasks": "⏳ কোনো হোল্ড টাস্ক নেই।",
        "admin_held_tasks_title": "⌛ <b>হোল্ড টাস্ক লিস্ট:</b>\n\n",
        "admin_search_prompt_msg": "🔍 **টাস্ক সার্চ:**\nইউজারনেম, জিমেইল, অথবা টাস্ক আইডি লিখুন:",
        "admin_export_prompt_msg": "📂 **ইউজার এক্সপোর্ট:**\nযে ইউজারের ডেটা চান তার টেলিগ্রাম ইউজার আইডি লিখুন:",
        "admin_pwd_mgr_title": "🔑 **পাসওয়ার্ড ম্যানেজ**\n━━━━━━━━━━━━━━━━━━━━━━\n✦ New Fresh Gmail Pass: <code>{gmail_pass}</code>\n💠 New Used Gmail Pass: <code>{used_pass}</code>\n♻️ Old Gmail Pass: <code>{old_pass}</code>\n💌 Old Recovery: <code>{old_rec}</code>\n━━━━━━━━━━━━━━━━━━━━━━\nনতুন পাসওয়ার্ড সেট করতে নিচের বাটন ব্যবহার করুন।",
        "admin_price_mgr_title": "🏷️ **টাস্ক প্রাইস ম্যানেজার (Task Price Management)**\n━━━━━━━━━━━━━━━━━━━━━━\n✦ New Fresh Gmail: <code>৳{gmail}</code>\n💠 New Used Gmail: <code>৳{used_gmail}</code>\n🔐 Fresh Gmail 2FA: <code>৳{new_2fa}</code>\n♻️ Old Gmail 2FA: <code>৳{old_2fa}</code>\n👥 Ref Bonus: <code>{ref_bonus}%</code>\n━━━━━━━━━━━━━━━━━━━━━━\nনতুন দাম নির্ধারণ করতে নিচের বাটনে চাপ দিন:",
        "admin_no_pending_wds": "✅ কোনো পেন্ডিং উইথড্র রিকোয়েস্ট নেই।",
        "admin_pending_wds_title": "💸 **পেন্ডিং উইথড্র রিকোয়েস্ট:**\n\n",
        "admin_sys_settings_title": "⚙️ **সিস্টেম সেটিংস (ON/OFF Toggles & Controls)**\n━━━━━━━━━━━━━━━━━━━━━━\n🏷️ Bot Name: {bot_name}\n🎧 Support: {support_link}\n📢 Channel: {channel_link}\n🔒 Force Join Status: {force_join}\n🛠️ Maintenance Mode: {maint}\n✉️ New Fresh: {gmail} | Bulk Fresh: {bulk_gmail}\n♻️ Old Gmail: {old_gmail} | Fresh 2FA: {new_2fa} | Old 2FA: {old_2fa}\n🟢 Bkash WD: {bkash_wd} (Min: {min_bkash} | Max: {max_bkash} | Charge: ৳{bkash_charge})\n🟠 Nagad WD: {nagad_wd} (Min: {min_nagad} | Max: {max_nagad} | Charge: ৳{nagad_charge})\n🔵 USDT WD: {usdt_wd} (Min: {min_usdt} | Max: {max_usdt})\n💱 USDT Rate: ৳{usdt_rate}/USDT\n💳 USDT Charge: {charge_status} ({charge_usdt} USDT)\n━━━━━━━━━━━━━━━━━━━━━━\nটগল বা পরিবর্তন করতে নিচের বাটন ব্যবহার করুন।",
        "admin_live_stats_title": "📊 **লাইভ স্ট্যাটাস** ⚡\n━━━━━━━━━━━━━━━━━━━━━━\n👥 মোট ইউজার: {total_users}\n⏳ পেন্ডিং টাস্ক: {pending_tasks}\n⌛ হোল্ড টাস্ক: {held_tasks}\n✅ এপ্রুভড টাস্ক: {approved_tasks}\n❌ রিজেক্টেড টাস্ক: {rejected_tasks}\n💸 পেন্ডিং উইথড্র: {pending_wd}\n💰 মোট ইউজার ব্যালেন্স: ৳{total_balance:.2f}",
        "admin_broadcast_prompt_msg": "𝚁𝙱𝙺 𝙰𝙿𝙿 𝚂𝚃𝙾𝚁𝙴: 📢 Broadcast Message পাঠান (All Media Supported)\n━━━━━━━━━━━━━━━━━━━━━━\nএখানে পছন্দমতো যেকোনো **Text, Photo 🖼️, Video 🎥, Document 📄, Voice 🎤, Audio 🎵** সেন্ড করুন। ক্যাপশন থাকলে ক্যাপশনসহ ইউজারদের কাছে অরিজিনাল মেসেজ হিসেবে যাবে।",
        "admin_search_no_results": "❌ কোনো টাস্ক পাওয়া যায়নি।",
        "admin_search_results_title": "🔍 **সার্চ রেজাল্ট:**\n\n",
        "admin_export_invalid_id": "❌ সঠিক ইউজার আইডি দিন।",
        "admin_export_no_tasks": "❌ এই ইউজারের কোনো টাস্ক নেই।",
        "admin_broadcast_done": "✅ **Broadcast Completed** ✨\n━━━━━━━━━━━━━━━━━━━━━━\n👥 **Total Users:** {total}\n📨 **Message Type:** {msg_type}\n✅ **Successfully Sent:** {count}\n❌ **Failed:** {failed}\n📈 **Success Rate:** {success_rate}%\n⏱️ **Total Time:** {time_taken}s\n━━━━━━━━━━━━━━━━━━━━━━\n📊 **Failure Breakdown:**\n• 🚫 Bot Blocked: {blocked}\n• 🗑️ Account Deleted / Chat Not Found: {deleted}\n• ⚠️ Other Errors: {other}",
        "admin_rej_custom_prompt": "📝 **রিজেক্ট করার কাস্টম কারণটি লিখে পাঠান:**",
        "btn_admin_menu": "👑 Admin Menu",
        "admin_bulk_app_prompt": "✅ **বাল্ক এপ্রুভ (Bulk Approve):**\n━━━━━━━━━━━━━━━━━━━━━━\nএখানে একসাথে ৫০-২০০টি Username / UID / Gmail পেস্ট করে সেন্ড করুন (প্রতি লাইনে একটি করে অথবা কমা/স্পেস দিয়ে):\n\nবট অটোম্যাটিক্যালি এগুলো চেক করে **শুধুমাত্র ইনপুট দেওয়া টাস্কগুলো এপ্রুভ** করবে ও ইউজারকে ওয়ালেট ব্যালেন্সসহ নোটিফিকেশন পাঠাবে।",
        "admin_bulk_rej_prompt": "❌ **বাল্ক রিজেক্ট (Bulk Reject):**\n━━━━━━━━━━━━━━━━━━━━━━\nএখানে একসাথে ৫০-২০০টি Username / UID / Gmail পেস্ট করে সেন্ড করুন (প্রতি লাইনে একটি করে অথবা কমা/স্পেস দিয়ে):\n\nবট অটোম্যাটিক্যালি এগুলো চেক করে **শুধুমাত্র ইনপুট দেওয়া টাস্কগুলো রিজেক্ট** করবে ও সংশ্লিষ্ট ইউজারকে নোটিফিকেশন পাঠাবে।",
    },
    "en": {
        "btn_task": "⚡ Gmail Work",
        "btn_wallet": "👛 Wallet",
        "btn_ref": "👥 My Referrals",
        "btn_withdraw": "💸 Withdraw",
        "btn_support": "🎧 Support",
        "btn_lang": "🌐 Language",
        "btn_admin_panel": "👑 Admin Panel",
        "btn_video_tutorial": "🎬 Video Tutorial",
        "btn_work_rules": "📖 Work Rules",
        "btn_main_menu": "🏠 Main Menu",
        "btn_cancel": "✖️ Cancel",
        "btn_gmail": "✦ New Fresh Gmail",
        "btn_bulk_gmail": "📦 Bulk Gmail Work",
        "btn_new_single": "✦ Single Fresh Gmail",
        "btn_new_bulk": "📦 Bulk Fresh Gmail",
        "btn_new_2fa": "🔐 Fresh Gmail 2FA",
        "btn_old_2fa": "🔐 Old Gmail 2FA",
        "btn_old_gmail": "♻️ Old Gmail Work",
        "btn_old_single": "♻️ Single Old Gmail",
        "btn_old_bulk": "📦 Bulk Old Gmail",
        "btn_used_gmail": "💠 New Used Gmail",
        "btn_used_single": "💠 Single Used Gmail",
        "btn_used_bulk": "📦 Bulk Used Gmail",
        "btn_back_gmail_work": "↩️ Back to Gmail Work",
        "btn_adm_grp_tasks": "📋 Tasks & Payouts",
        "btn_adm_grp_rates": "🏷️ Prices & Passwords",
        "btn_adm_grp_users": "👥 Users & Broadcast",
        "btn_adm_grp_sys": "⚙️ Settings & Backup",
        "btn_adm_back": "↩️ Back to Admin Panel",
        "btn_old_cats": "♻️ Old Gmail Categories",
        "btn_gen_2fa": "🔑 Generate 2FA Code",
        "btn_acct_done": "✅ Account Creation Done",
        "btn_bkash": "💳 Bkash",
        "btn_nagad": "💳 Nagad",
        "btn_usdt": "💎 USDT (BEP-20)",
        "btn_recharge": "📱 Mobile Recharge",
        "btn_pending_tasks": "📩 Pending Tasks",
        "btn_held_tasks": "⏳ Held Tasks",
        "btn_task_search": "🔍 Task Search",
        "btn_user_export": "📂 User Export",
        "btn_pwd_mgr": "🔑 Password Manager",
        "btn_price_mgr": "🏷️ Price Manager",
        "btn_wd_reqs": "💸 Withdraw Requests",
        "btn_sys_settings": "⚙️ System Settings",
        "btn_live_stats": "📈 Live Stats",
        "btn_broadcast": "📢 Broadcast",
        "btn_backup_db": "💾 Backup DB",
        "btn_restore_db": "🔄 Restore DB",

        "btn_bulk_approve": "✅ Approve All",
        "btn_bulk_reject": "✖️ Reject All",
        "btn_excel_export": "📊 Spreadsheet UI",
        "btn_user_mgmt": "👥 User Management",
        "btn_admin_mgmt": "👑 Admin Control",
        "btn_adm_ref_settings": "👥 Referral Settings",

        "maintenance_msg": "⚙️ **The bot is currently under maintenance. Please try again later.**",
        "banned_msg": "❌ Your account has been banned from the system.",
        "force_join_msg": "📢 **To use this bot, you must join our official channels:**\n\nPlease join all channels below and press the **✅ Verify** button:",
        "btn_join_channel": "Join Channel",
        "btn_verify": "Verify",
        "force_join_success": "✅ **Thank you! Your channel verification was successful.**",
        "force_join_fail": "❌ You haven't joined all channels yet! Please join all channels and try again.",
        "welcome_msg": "✨ **Welcome, {name}!**\n━━━━━━━━━━━━━━━━━━━━━━\nWelcome to **{bot_name}**.\nComplete simple **New & Old Gmail** tasks for fast, reliable payouts.\n━━━━━━━━━━━━━━━━━━━━━━\n⚡ **Tap `⚡ Gmail Work` below to get started.**",
        "ref_new_user_joined": "🎉 **New Referral Joined!**\n━━━━━━━━━━━━━━━━━━━━━━\n👤 **User:** {name}\n🆔 **User ID:** <code>{user_id}</code>\n\nYou will earn 10% lifetime commission on their completed tasks!",
        "wd_all_disabled": "❌ All withdrawal gateways are currently disabled. Please try again later.",
        "task_cat_prompt": "📂 **Gmail Work Menu**\n━━━━━━━━━━━━━━━━━━━━━━\nSelect a task option below:",
        "task_off_gmail": "❌ Gmail tasks are currently disabled.",
        "gmail_guidelines": "✨ <b>New Fresh Gmail Work</b>\n━━━━━━━━━━━━━━━━━━━━━━\n💵 <b>Rate (Per Gmail):</b> ৳{price}\n🔑 <b>Password (Tap to copy):</b> <code>{fixed_pass}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n<b>Instructions:</b>\n1. Create a new Gmail account using the password above.\n2. Send your created Gmail address below.\n3. Tap <b>Submit Gmail</b> to complete.\n\n⚠️ <b>Warning:</b> You MUST <b>Logout</b> of the Gmail from your device right after submitting, otherwise it will be <b>Rejected</b>!",
        "btn_done": "✅ Submit Gmail",
        "file_received_msg": "📄 **File/Data received successfully!**\n\nPress **'✅ Submit (Done)'** below to send it to the admin.",
        "no_file_or_data_err": "⚠️ **No file or data found!**\n\nPlease send an Excel file (.xlsx) or text first, then press **'✅ Submit (Done)'**.",
        "otp_prompt_secret": "🔑 **Provide your 2FA Secret Key:**\n\nSend the secret code obtained from the app here:",
        "otp_invalid_secret": "❌ **Invalid Secret Code!**\n\nPlease send a valid Base32 Secret Key:",
        "otp_verified_msg": "✅ **OTP Secret Key verified!**\n\n🔐 **Secret Key:** <code>{secret}</code>\n🔢 **Live OTP:** <code>{otp}</code> (Tap to copy)\n\nComplete account verification using this code.\nWhen finished, press the '✅ Account Creation Done' button.",
        "otp_need_verify_first": "⚠️ **Please verify your 2FA Secret Key first!**\n\nPress the '🔑 Generate 2FA Code' button.",
        "enter_username_prompt": "👤 **Type and send your account Username/Email/UID:**",
        "task_submitted_success": "🎉 <b>Task submitted successfully!</b> ✨\n━━━━━━━━━━━━━━━━━━━━━━\n🆔 <b>Task ID:</b> #{sub_id}\n📱 <b>Type:</b> {task_display}\n👤 <b>Username:</b> <code>{username}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n🔍 <b>Your information has been received successfully!</b>\n\nYour account will be checked and the balance will be added within 24–48 hours.\n\nThe admin will review your submission and credit your wallet as soon as possible.\n\nThank you!",
        "bulk_gmail_guidelines": "📦 <b>Bulk Fresh Gmail Work (Submit Multiple)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n💵 <b>Rate (Per Gmail):</b> ৳{price}\n🔑 <b>Same Password For All (Tap to copy):</b>\n<code>{fixed_pass}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n<b>Instructions:</b>\n1. Create all your Gmail accounts using the SAME password above.\n2. Send all Gmail addresses below, <b>one per line</b>.\n\n<b>Example:</b>\n<code>mail1@gmail.com\nmail2@gmail.com\nmail3@gmail.com</code>\n\n⚠️ <b>Warning:</b> You MUST <b>Logout</b> of all accounts from your device right after submitting, otherwise they will be <b>Rejected</b>!",
        "bulk_gmail_submitted_success": "✅ <b>Bulk Gmail Submitted Successfully!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n📧 <b>Total Submitted:</b> {count} Gmail(s)\n⏳ <b>Status:</b> Pending Review (24–48 hrs)\n━━━━━━━━━━━━━━━━━━━━━━\nYour wallet will be credited once reviewed and approved.",
        "gmail_submitted_success": "✅ <b>Gmail Submitted Successfully!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n🆔 <b>Task ID:</b> #{sub_id}\n⏳ <b>Status:</b> Pending Review (24–48 hrs)\n━━━━━━━━━━━━━━━━━━━━━━\nYour wallet will be credited as soon as the review is complete.",
        "operation_cancelled": "❌ Operation cancelled.",
        "returning_main_menu": "🔙 Returning to Main Menu...",

        "wallet_text": "👛 **Your Wallet Dashboard**\n━━━━━━━━━━━━━━━━━━━━━━\n💰 **Balance:** `৳{balance:.2f}`\n💵 **USDT Value:** `${usdt_balance:.4f}` *(Rate: ৳{usdt_rate:.2f})*\n━━━━━━━━━━━━━━━━━━━━━━\n💸 **Pending Withdraw:** `৳{pending_wd:.2f}`\n📈 **Lifetime Earnings:** `৳{lifetime:.2f}`\n👥 **Referral Earnings:** `৳{ref_earnings:.2f}`\n━━━━━━━━━━━━━━━━━━━━━━\n✅ **Approved:** {completed}  |  ⏳ **Pending:** {pending}\n⌛ **Hold:** {held}  |  ❌ **Rejected:** {rejected}",
        "wd_gateway_prompt": "💸 **Select Withdrawal Payment Gateway:**\n\nChoose payment method:",
        "wd_invalid_method": "❌ Please select a valid withdrawal method.",
        "wd_enter_account_usdt": "📱 **Enter your USDT (BEP-20) wallet address:**",
        "wd_enter_account_binance_uid": "🆔 **Enter your Binance UID:**",
        "wd_enter_account_mfs": "📱 **Enter your {method} account number (11-14 digits):**",
        "wd_invalid_account": "❌ Invalid account number! Enter a valid 11-14 digit number.",
        "wd_enter_amount": "💵 **Enter withdrawal amount:**\n\n💰 Current Balance: ৳{balance:.2f}\n🔻 Minimum Limit: ৳{min_limit}\n🔺 Maximum Limit: ৳{max_limit}",
        "wd_invalid_amount_number": "❌ Enter a valid number (e.g. 100, 200.5):",
        "wd_min_limit_err": "❌ Minimum withdrawal limit is ৳{min_limit}! Try again.",
        "wd_max_limit_err": "❌ Maximum withdrawal limit is ৳{max_limit}! Try again.",
        "wd_insufficient_bal": "❌ Insufficient balance in your account! Try again.",
        "wd_usdt_fee_err": "❌ Amount after fee deduction is less than 0! Enter a larger amount.",
        "wd_success_msg": "🧾 **Payout Receipt #{wd_id}**\n━━━━━━━━━━━━━━━━━━━━━━\n💳 **Method:** {method}\n📞 **Account:** `{number}`\n💵 **Amount:** `৳{amount:.2f}`{fee_text}\n⏳ **Status:** Pending Review *(12–24 hrs)*\n━━━━━━━━━━━━━━━━━━━━━━\n✅ You will be notified as soon as payment is sent.",

        "ref_text": "👥 **My Referral Program**\n\nInvite your friends using your referral link. You will earn a direct **{ref_percent}% commission** on EVERY task your referred worker completes and gets approved.\n\n🔗 **Your Personal Referral Link:**\n<code>{ref_link}</code>\n\n📊 **Your Referral Tracker:**\n• Total Invited Workers: <code>{ref_count}</code>\n• Total Referral Earnings: <code>৳{ref_earnings:.2f}</code>",
        "support_text": "🎧 **Support & Community Center**\n━━━━━━━━━━━━━━━━━━━━━━\nContact our support team for any help or payout inquiry, and stay connected with our official channel.",
        "btn_admin_support": "Admin Support",
        "btn_official_channel": "Official Channel",
        "lang_select_prompt": "🌐 **Select Language:**\n\nChoose your preferred language from the buttons below:",
        "lang_set_bn": "✅ বটের ভাষা সফলভাবে **বাংলা** করা হয়েছে।",
        "lang_set_en": "✅ Bot language set to **English**.",

        "user_task_approved": "✅ <b>Congratulations!</b> Your [{task_display}] task (<code>{username}</code>) has been approved. ৳{reward:.2f} added to your balance.",
        "user_task_rejected": "❌ <b>Your [{task_display}] task ({username}) was rejected.</b>\n📋 <b>Reason:</b> {reason}",
        "user_task_held": "⏳ <b>Your task #{sub_id} has been placed on Hold.</b>\n\n<b>Reason:</b>\nYour task is under manual review.",
        "user_ref_commission": "🎉 <b>Referral Commission Added!</b>\n\nYou received <b>৳{bonus:.2f}</b> commission for a task completed by your referred worker.",
        "user_wd_approved": "✅ <b>Your withdrawal request #{wd_id} has been approved successfully!</b>\n💵 <b>৳{amount:.2f}</b> sent to your <code>{number}</code> account.",
        "user_wd_rejected": "❌ <b>Your withdrawal request #{wd_id} was rejected.</b>\n💵 <b>৳{amount:.2f}</b> refunded back to your wallet.",

        "admin_dash_title": "👑 **{bot_name}: Admin Panel**\n\n👥 **Total Users:** {total_users}\n⏳ **Pending Tasks:** {pending_tasks}\n⌛ **Hold Tasks:** {held_tasks}\n💸 **Pending Withdrawals:** {pending_wd}\n\nUse the menus below to configure or verify anything.",
        "admin_no_pending_tasks": "✅ No pending tasks.",
        "admin_pending_tasks_title": "📩 **Pending Tasks List (Latest 10):**\n\n",
        "admin_no_held_tasks": "⏳ No held tasks.",
        "admin_held_tasks_title": "⌛ <b>Held Tasks List:</b>\n\n",
        "admin_search_prompt_msg": "🔍 **Task Search:**\nType Username, Gmail, or Task ID:",
        "admin_export_prompt_msg": "📂 **User Export:**\nType Telegram User ID of the user you want data for:",
        "admin_pwd_mgr_title": "🔑 **Password Manager**\n\n✦ New Fresh Gmail Pass: <code>{gmail_pass}</code>\n💠 New Used Gmail Pass: <code>{used_pass}</code>\n♻️ Old Gmail Pass: <code>{old_pass}</code>\n💌 Old Recovery: <code>{old_rec}</code>\n\nUse buttons below to set new passwords.",
        "admin_price_mgr_title": "🏷️ **Task Price Manager**\n\n✦ New Fresh Gmail: <code>৳{gmail}</code>\n💠 New Used Gmail: <code>৳{used_gmail}</code>\n🔐 Fresh Gmail 2FA: <code>৳{new_2fa}</code>\n♻️ Old Gmail 2FA: <code>৳{old_2fa}</code>\n👥 Ref Bonus: <code>{ref_bonus}%</code>\n\nUse buttons below to set new prices:",
        "admin_no_pending_wds": "✅ No pending withdrawal requests.",
        "admin_pending_wds_title": "💸 **Pending Withdrawal Requests:**\n\n",
        "admin_sys_settings_title": "⚙️ **System Settings (ON/OFF Toggles)**\n\n🏷️ Bot Name: {bot_name}\n🎧 Support: {support_link}\n📢 Channel: {channel_link}\n🔒 Force Join: {force_join}\n🛠️ Maintenance: {maint}\n✉️ New Fresh: {gmail} | Bulk Fresh: {bulk_gmail}\n♻️ Old Gmail: {old_gmail} | Fresh 2FA: {new_2fa} | Old 2FA: {old_2fa}\n🟢 Bkash WD: {bkash_wd} (Min: {min_bkash} | Max: {max_bkash} | Charge: ৳{bkash_charge})\n🟠 Nagad WD: {nagad_wd} (Min: {min_nagad} | Max: {max_nagad} | Charge: ৳{nagad_charge})\n🔵 USDT WD: {usdt_wd} (Min: {min_usdt} | Max: {max_usdt})\n💱 USDT Rate: ৳{usdt_rate}/USDT\n💳 USDT Charge: {charge_status} ({charge_usdt} USDT)\n\nUse buttons below to toggle or edit settings.",
        "admin_live_stats_title": "📊 **Live Stats**\n\n👥 Total Users: {total_users}\n⏳ Pending Tasks: {pending_tasks}\n⌛ Hold Tasks: {held_tasks}\n✅ Approved Tasks: {approved_tasks}\n❌ Rejected Tasks: {rejected_tasks}\n💸 Pending Withdrawals: {pending_wd}\n💰 Total User Balance: ৳{total_balance:.2f}",
        "admin_broadcast_prompt_msg": "𝚁𝙱𝙺 𝙰𝙿𝙿 𝚂𝚃𝙾𝚁𝙴: 📢 Broadcast Message পাঠান (All Media Supported)\n━━━━━━━━━━━━━━━━━━━━━━\nSend any **Text, Photo 🖼️, Video 🎥, Document 📄, Voice 🎤, Audio 🎵**. Caption will be preserved.",
        "admin_search_no_results": "❌ No tasks found.",
        "admin_search_results_title": "🔍 **Search Results:**\n\n",
        "admin_export_invalid_id": "❌ Enter a valid User ID.",
        "admin_export_no_tasks": "❌ This user has no tasks.",
        "admin_broadcast_done": "✅ **Broadcast Completed**\n\n👥 **Total Users:** {total}\n📨 **Message Type:** {msg_type}\n✅ **Successfully Sent:** {count}\n❌ **Failed:** {failed}\n📈 **Success Rate:** {success_rate}%\n⏱️ **Total Time:** {time_taken}s\n\n📊 **Failure Breakdown:**\n• 🚫 Bot Blocked: {blocked}\n• 🗑️ Account Deleted / Chat Not Found: {deleted}\n• ⚠️ Other Errors: {other}",
        "admin_rej_custom_prompt": "📝 **Type the custom rejection reason:**",
        "btn_admin_menu": "👑 Admin Menu",
        "admin_bulk_app_prompt": "✅ **Bulk Approve:**\n\nPaste 50-200 Usernames / UIDs / Gmails here (one per line or separated by space/comma):\n\nBot will match and **Approve ONLY the matched tasks**.",
        "admin_bulk_rej_prompt": "❌ **Bulk Reject:**\n\nPaste 50-200 Usernames / UIDs / Gmails here (one per line or separated by space/comma):\n\nBot will match and **Reject ONLY the matched tasks**.",
    }
}

def get_user_lang(user_id: int) -> str:
    if not user_id:
        return 'bn'
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT language FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if row and row["language"]:
                return row["language"]
    except Exception:
        pass
    return 'bn'

def tr(user_id_or_lang: Union[int, str, None], key: str, **kwargs) -> str:
    if isinstance(user_id_or_lang, int):
        lang = get_user_lang(user_id_or_lang)
    elif isinstance(user_id_or_lang, str):
        lang = user_id_or_lang if user_id_or_lang in ('bn', 'en') else 'bn'
    else:
        lang = 'bn'

    lang_dict = MESSAGES.get(lang, MESSAGES['bn'])
    msg_template = lang_dict.get(key, MESSAGES['bn'].get(key, ''))
    if kwargs and msg_template:
        try:
            return msg_template.format(**kwargs)
        except Exception:
            return msg_template
    return msg_template

# -----------------------------------------------------------------------------
# HELPER FUNCTIONS
# -----------------------------------------------------------------------------
def get_setting_val(key: str, default: str = "") -> str:
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM admin_settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row["value"] if row else default
    except Exception:
        return default

def set_setting_val(key: str, value: str):
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO admin_settings (key, value) VALUES (?, ?)", (key, str(value)))
            conn.commit()
    except Exception as e:
        logger.error(f"Error setting setting val {key}: {e}")


def get_old_categories():
    try:
        with get_db() as conn:
            return conn.execute("SELECT * FROM old_gmail_categories ORDER BY created_at ASC").fetchall()
    except Exception:
        return []

def get_old_category(cat_key: str):
    try:
        with get_db() as conn:
            return conn.execute("SELECT * FROM old_gmail_categories WHERE cat_key = ?", (cat_key,)).fetchone()
    except Exception:
        return None

def add_old_category(label: str, rate: float, rate_2fa: float = 40.0) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    existing = {r["cat_key"] for r in get_old_categories()}
    i = 1
    while f"old{i}" in existing:
        i += 1
    key = f"old{i}"
    with get_db() as conn:
        conn.execute(
            "INSERT INTO old_gmail_categories (cat_key, label, rate, rate_2fa, created_at) VALUES (?, ?, ?, ?, ?)",
            (key, label, rate, rate_2fa, now)
        )
        conn.commit()
    return key

def update_old_category_rate(cat_key: str, field: str, new_rate: float):
    col = "rate_2fa" if field == "2fa" else "rate"
    with get_db() as conn:
        conn.execute(f"UPDATE old_gmail_categories SET {col} = ? WHERE cat_key = ?", (new_rate, cat_key))
        conn.commit()

def del_old_category(cat_key: str):
    with get_db() as conn:
        conn.execute("DELETE FROM old_gmail_categories WHERE cat_key = ?", (cat_key,))
        conn.commit()

def is_owner(user_id: int) -> bool:
    admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
    primary_ids = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]
    return bool(primary_ids and user_id == primary_ids[0])

def is_admin(user_id: int) -> bool:
    if is_owner(user_id):
        return True

    custom_wd_chat = get_setting_val("wd_notify_chat", "").strip()
    if custom_wd_chat:
        admins = [int(custom_wd_chat) if custom_wd_chat.lstrip("-").isdigit() else custom_wd_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]
    if user_id in admins:
        return True

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT user_id FROM sub_admins WHERE user_id = ?", (user_id,))
            if cursor.fetchone():
                return True
    except Exception:
        pass
    return False

def is_banned(user_id: int) -> bool:
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT is_banned FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            return bool(row["is_banned"]) if row else False
    except Exception:
        return False

def get_user_data(user_id: int):
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            return cursor.fetchone()
    except Exception:
        None


def get_referrer_commission_details(referrer_id: int, reward_amount: float) -> Tuple[float, str, float]:
    """Return (commission_amount, mode, rate_value) respecting ON/OFF, custom fixed, global fixed, and percentage modes."""
    if get_setting_val("referral_system_active", "ON").strip().upper() != "ON":
        return 0.0, "off", 0.0
    ref_user = get_user_data(referrer_id)
    if not ref_user or bool(ref_user["is_banned"]):
        return 0.0, "inactive", 0.0
    if ref_user["custom_ref_fixed"] is not None:
        fixed_val = max(0.0, float(ref_user["custom_ref_fixed"]))
        return round(fixed_val, 2), "custom_fixed", fixed_val
    mode = get_setting_val("ref_commission_mode", "percent").strip().lower()
    if mode == "fixed":
        fixed_amt = max(0.0, float(get_setting_val("ref_fixed_amount", "5.0")))
        return round(fixed_amt, 2), "fixed", fixed_amt
    commission_percent = max(0.0, float(get_setting_val("ref_bonus_percent", "10.0")))
    amt = round(float(reward_amount) * (commission_percent / 100.0), 2)
    return amt, "percent", commission_percent

def get_referrer_commission(referrer_id: int, reward_amount: float) -> float:
    """Return calculated referral commission amount."""
    amt, _, _ = get_referrer_commission_details(referrer_id, reward_amount)
    return amt

def award_referral_commission(cursor, sub_id: int, sub_user_id: int, reward_amount: float, now: str) -> Tuple[Optional[int], float]:
    """Atomically record and credit referral commission once per approved submission."""
    if get_setting_val("referral_system_active", "ON").strip().upper() != "ON":
        return None, 0.0
    cursor.execute("SELECT referred_by FROM users WHERE user_id = ?", (sub_user_id,))
    user_ref = cursor.fetchone()
    if not user_ref or not user_ref["referred_by"]:
        return None, 0.0
    referrer_id = int(user_ref["referred_by"])
    if referrer_id == int(sub_user_id):
        return None, 0.0
    # Prevent duplicate commission for the same submission_id
    cursor.execute("SELECT 1 FROM referral_commissions WHERE submission_id = ? LIMIT 1", (sub_id,))
    if cursor.fetchone():
        return None, 0.0
    commission_bonus, comm_mode, comm_rate = get_referrer_commission_details(referrer_id, float(reward_amount))
    if commission_bonus <= 0:
        return None, 0.0
    cursor.execute(
        """
        INSERT INTO referral_commissions
        (referrer_id, referred_user_id, submission_id, task_amount, commission_mode, commission_rate, commission_amount, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Credited', ?)
        """,
        (referrer_id, sub_user_id, sub_id, float(reward_amount), comm_mode, comm_rate, commission_bonus, now)
    )
    cursor.execute(
        "UPDATE users SET balance = balance + ?, ref_earnings = ref_earnings + ? WHERE user_id = ?",
        (commission_bonus, commission_bonus, referrer_id)
    )
    return referrer_id, commission_bonus

async def send_ref_notify_group(context, msg_text: str):
    """Send referral join or commission alert to configured ref_notify_chat group/channel."""
    chat_val = get_setting_val("ref_notify_chat", "").strip()
    if not chat_val:
        return
    try:
        target_chat = int(chat_val) if chat_val.lstrip("-").isdigit() else chat_val
        await context.bot.send_message(chat_id=target_chat, text=msg_text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.warning(f"Failed to send referral group notification to {chat_val}: {e}")

def register_user(tg_user, referred_by_id=None):
    user_id = tg_user.id
    if get_user_data(user_id):
        return

    ref_code = f"NX{secrets.token_hex(3).upper()}"
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    ref_by = None
    if referred_by_id and referred_by_id != user_id:
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (referred_by_id,))
                if cursor.fetchone():
                    ref_by = referred_by_id
                    cursor.execute("UPDATE users SET ref_count = ref_count + 1 WHERE user_id = ?", (ref_by,))
                    conn.commit()
        except Exception as e:
            logger.error(f"Error updating ref count: {e}")

    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (user_id, username, full_name, balance, referral_code, referred_by, joined_at, language)
                VALUES (?, ?, ?, 0.0, ?, ?, ?, 'bn')
                """,
                (user_id, tg_user.username, tg_user.full_name, ref_code, ref_by, now)
            )
            conn.commit()
    except Exception as e:
        logger.error(f"Error registering user: {e}")

# MULTI-CHANNEL FORCE JOIN CHECKER
# -----------------------------------------------------------------------------
# Supported admin input formats:
#   @publicchannel
#   @publicchannel|https://t.me/publicchannel
#   --1004397984847|https://t.me/+invite_hash
# IMPORTANT: for private/invite-only channels the left side MUST be the real
# Telegram chat ID (usually -100xxxxxxxxxx) and the bot must be an admin there.
# -----------------------------------------------------------------------------
def parse_force_join_channels(raw_value: str) -> List[Tuple[str, str]]:
    """Parse and normalize the admin-configured force-join channel list."""
    channels: List[Tuple[str, str]] = []
    seen = set()
    raw_value = str(raw_value or "")

    for raw_line in re.split(r"[\r\n]+", raw_value):
        line = raw_line.strip()
        if not line:
            continue

        if "|" in line:
            identifier, join_link = line.split("|", 1)
            identifier = identifier.strip()
            join_link = join_link.strip()
        else:
            identifier = line
            join_link = ""

        # Accept a public t.me URL as the identifier when no explicit ID is given.
        if (identifier.startswith("https://t.me/") or identifier.startswith("http://t.me/")):
            tail = identifier.split("t.me/", 1)[1].strip("/")
            if tail and not tail.startswith("+") and not tail.startswith("joinchat/"):
                identifier = "@" + tail.lstrip("@")

        if not identifier:
            continue

        # Normalize @username but preserve numeric Telegram chat IDs.
        if not identifier.startswith("-") and not identifier.isdigit() and not identifier.startswith("@"):
            identifier = "@" + identifier

        # If no explicit join URL is supplied, generate a public-channel URL.
        if not join_link:
            if identifier.startswith("@"):
                join_link = f"https://t.me/{identifier[1:]}"
            elif identifier.startswith("-") or identifier.isdigit():
                # A numeric private-channel ID cannot be converted into a join URL.
                # Admin must supply the actual invite link after '|'.
                join_link = "https://t.me/"

        # Only allow safe Telegram links in the button.
        if not re.match(r"^https?://t\.me/", join_link, re.IGNORECASE):
            if identifier.startswith("@"):
                join_link = f"https://t.me/{identifier[1:]}"
            else:
                join_link = "https://t.me/"

        key = identifier.lower()
        if key not in seen:
            seen.add(key)
            channels.append((identifier, join_link))

    return channels


def _member_is_joined(member) -> bool:
    """Return True for every Telegram membership state that counts as joined."""
    status = getattr(member, "status", "")
    if status in {"creator", "administrator", "member"}:
        return True
    # Telegram can return 'restricted' while the user is still a member.
    if status == "restricted" and bool(getattr(member, "is_member", False)):
        return True
    return False


async def check_force_join(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> Tuple[bool, List[Tuple[str, str]]]:
    if is_admin(user_id):
        return True, []

    enabled = str(get_setting_val("force_join_enabled", "OFF")).strip().upper()
    if enabled != "ON":
        return True, []

    raw_channels = get_setting_val(
        "force_channels_list",
        "@TrustVaultMailsOfficial|https://t.me/TrustVaultMailsOfficial"
    )
    channels = parse_force_join_channels(raw_channels)

    if not channels:
        # Never lock every user out because the admin accidentally saved an empty list.
        logger.warning("Force Join is ON but force_channels_list is empty; allowing access.")
        return True, []

    unjoined: List[Tuple[str, str]] = []
    for channel_identifier, join_link in channels:
        try:
            chat_identifier = (
                int(channel_identifier)
                if channel_identifier.lstrip("-").isdigit()
                else channel_identifier
            )
            member = await context.bot.get_chat_member(
                chat_id=chat_identifier,
                user_id=user_id
            )
            if not _member_is_joined(member):
                unjoined.append((channel_identifier, join_link))
        except Forbidden as e:
            # Usually means the bot cannot inspect membership (e.g. it is not an
            # admin/member of the channel). Fail closed for security and log clearly.
            logger.error(
                "Force Join cannot inspect %s. Make the bot an administrator in that channel. Error: %s",
                channel_identifier, e
            )
            unjoined.append((channel_identifier, join_link))
        except BadRequest as e:
            logger.error(
                "Force Join BadRequest for %s. Check the chat ID/username and bot permissions. Error: %s",
                channel_identifier, e
            )
            unjoined.append((channel_identifier, join_link))
        except TelegramError as e:
            logger.error("Force Join Telegram error for %s: %s", channel_identifier, e)
            unjoined.append((channel_identifier, join_link))
        except Exception as e:
            logger.exception("Unexpected Force Join error for %s: %s", channel_identifier, e)
            unjoined.append((channel_identifier, join_link))

    return (len(unjoined) == 0), unjoined


async def send_force_join_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                 unjoined_channels: Optional[List[Tuple[str, str]]] = None):
    """Render the force-join buttons consistently from every entry point."""
    user = update.effective_user
    if not user:
        return
    user_id = user.id

    if unjoined_channels is None:
        _, unjoined_channels = await check_force_join(user_id, context)

    buttons = []
    for idx, (_channel_id, link) in enumerate(unjoined_channels, 1):
        if link == "https://t.me/":
            # Do not render a useless URL button for a numeric ID without an invite.
            continue
        buttons.append([
            ikb_btn(f"🔗 {tr(user_id, 'btn_join_channel')} {idx}", url=link)
        ])

    buttons.append([
        ikb_btn(tr(user_id, "btn_verify"), style="success", callback_data="check_force_join_cb")
    ])

    text = tr(user_id, "force_join_msg")
    if not buttons[:-1]:
        text += "\n\n⚠️ Admin has not configured valid join links yet."

    if update.callback_query:
        await update.callback_query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )
    elif update.message:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )


def generate_random_username() -> str:
    prefix = "ig_"
    chars = "abcdefghijklmnopqrstuvwxyz0123456789"
    target_len = random.choice([13, 14])
    random_str = ''.join(random.choices(chars, k=target_len - len(prefix)))
    return f"{prefix}{random_str}"

def normalize_gmail_address(email: str) -> str:
    """Normalize Gmail by ignoring dots and +tags in the local part."""
    email = (email or "").strip().lower()
    if "@" not in email:
        return email
    local, domain = email.split("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    local = local.replace(".", "")
    return f"{local}@{domain}"

def is_valid_gmail_address(email: str) -> bool:
    """Enforce strict Google Gmail rules: 6-30 chars, only a-z0-9., no consecutive/edge dots, must have a letter."""
    email = (email or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9.]{4,28}[a-z0-9]@gmail\.com", email):
        return False
    local = email.split("@", 1)[0]
    if ".." in local or local.startswith(".") or local.endswith("."):
        return False
    base = local.replace(".", "")
    if len(base) < 6 or len(base) > 30:
        return False
    if not re.search(r"[a-z]", base):
        return False
    if len(set(base)) <= 1:
        return False
    blocked_examples = {
        "example", "mail1", "mail2", "mail3",
        "used1", "used2", "oldmail1", "oldmail2", "oldmail2020",
    }
    if base in blocked_examples:
        return False
    return True

def is_duplicate_gmail(cursor, email: str) -> bool:
    """Check exact and dot/+alias duplicates across Pending, Hold, and Approved submissions."""
    norm = normalize_gmail_address(email)
    rows = cursor.execute(
        "SELECT submitted_username FROM task_submissions WHERE status IN ('Pending','Hold','Approved')"
    ).fetchall()
    return any(normalize_gmail_address(r["submitted_username"]) == norm for r in rows)


def get_inline_cancel_keyboard(user_id: int = None, cancel_cb: str = "gmail_cancel"):
    return InlineKeyboardMarkup([
        [ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data=cancel_cb)]
    ])

def get_gmail_done_keyboard(user_id: int = None):
    """Inline buttons dedicated to the Gmail task flow."""
    return InlineKeyboardMarkup([
        [
            ikb_btn(tr(user_id, "btn_done"), style="success", callback_data="gmail_done"),
            ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="gmail_cancel")
        ]
    ])


def is_menu_or_admin_button(text: str) -> bool:
    if not text:
        return False
    known_buttons = ['↩️ Back to Gmail Work', '⏳ Held Tasks', '♻️ Old Gmail Categories', '♻️ Old Gmail Work', '♻️ Single Old Gmail', '⚙️ System Settings', '🎬 Video Tutorial', '📖 Work Rules', '⚡ Gmail Work', '✅ Approve All', '✅ Submit Gmail', '✖️ Cancel', '✖️ Reject All', '✦ New Gmail Work', '✦ Single New Gmail', '🌐 Language', '🎧 Support', '🏠 Main Menu', '🏷️ Price Manager', '👑 Admin Control', '👑 Admin Menu', '👑 Admin Panel', '👛 Wallet', '👥 My Referrals', '👥 User Management', '💎 USDT (BEP-20)', '💳 Bkash', '💳 Nagad', '💸 Withdraw', '💸 Withdraw Requests', '💾 Backup DB', '📂 User Export', '📈 Live Stats', '📊 Spreadsheet UI', '📢 Broadcast', '📦 Bulk Gmail Work', '📦 Bulk New Gmail', '📦 Bulk Old Gmail', '📩 Pending Tasks', '🔄 Restore DB', '🔍 Task Search', '🔐 New Gmail 2FA', '🔐 Old Gmail 2FA', '🔑 Password Manager', '🔶 Binance UID']
    return text in known_buttons

FIRST_NAMES = ["Sohan", "Kamal", "Robi", "Arif", "Nayan", "Sumon", "Rashed", "Alim", "Nusrat", "Riya", "Fariha", "Mim"]
LAST_NAMES = ["Ahmed", "Sarker", "Hasan", "Rahman", "Uddin", "Chowdhury", "Akter", "Khatun", "Islam", "Khan"]

# -----------------------------------------------------------------------------
# CONVERSATION STATES
# -----------------------------------------------------------------------------
(
    STATE_TASK_CATEGORY,
    STATE_TASK_INSTAGRAM,
    STATE_TASK_FACEBOOK,
    STATE_TASK_IG_2FA_INPUT,
    STATE_TASK_IG_SEED_INPUT,
    STATE_TASK_FB_2FA_INPUT,
    STATE_TASK_FB_COOKIES_UID,
    STATE_TASK_FB_COOKIES_STR,
    STATE_TASK_GMAIL_INPUT,
    STATE_TASK_2FA_SECRET,
    STATE_TASK_FINAL_SUBMIT,
    STATE_WD_METHOD,
    STATE_WD_NUMBER,
    STATE_WD_AMOUNT,
    STATE_ADMIN_SEARCH_QUERY,
    STATE_ADMIN_EXPORT_USER,
    STATE_ADMIN_BROADCAST,
    STATE_ADMIN_REJECT_REASON,
    STATE_ADMIN_SETTING_VAL,
    STATE_ADMIN_BULK_APPROVE,
    STATE_ADMIN_BULK_REJECT,
    STATE_ADMIN_USER_MGMT,
    STATE_ADMIN_ADD_SUBADMIN,
    STATE_ADMIN_REM_SUBADMIN,
    STATE_ADMIN_BAN_USER,
    STATE_ADMIN_UNBAN_USER,
    STATE_ADMIN_ADD_BAL,
    STATE_ADMIN_SUB_BAL,
    STATE_ADMIN_USER_SEARCH,
    STATE_ADMIN_FORCE_CHANNELS_EDIT,
) = range(30)
STATE_ADMIN_SET_REF_BONUS = 30
STATE_TASK_BULK_GMAIL_INPUT = 31
STATE_ADMIN_RESTORE_DB = 32
STATE_ADMIN_WELCOME_BANNER = 33
STATE_TASK_OLD_MENU = 34
STATE_TASK_OLD_CAT = 35
STATE_TASK_OLD_SINGLE_INPUT = 36
STATE_TASK_OLD_BULK_INPUT = 37
STATE_ADMIN_OLD_CAT_ADD = 38
STATE_TASK_NEW_MENU = 39
STATE_TASK_2FA_GMAIL_INPUT = 40
STATE_TASK_USED_MENU = 41
STATE_TASK_USED_SINGLE_INPUT = 42
STATE_TASK_USED_BULK_INPUT = 43
STATE_ADMIN_OLD_CAT_EDIT_RATE = 44
STATE_TASK_OLD_2FA_CAT = 45
STATE_ADMIN_VIDEO_TUTORIAL = 46
STATE_ADMIN_WD_SCREENSHOT = 47
STATE_WD_OPERATOR = 48
STATE_ADMIN_REF_SEARCH = 49

# -----------------------------------------------------------------------------
# DYNAMIC MULTILINGUAL REPLY KEYBOARDS
# -----------------------------------------------------------------------------

def get_main_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_task"), style="success")],
        [kb_btn(tr(l, "btn_wallet"), style="primary"), kb_btn(tr(l, "btn_withdraw"), style="danger")],
        [kb_btn(tr(l, "btn_ref"), style="danger"), kb_btn(tr(l, "btn_support"), style="success")],
    ]
    lang_row = [kb_btn(tr(l, "btn_lang"), style="primary")]
    if get_setting_val("work_rules_active", "ON") == "ON":
        lang_row.append(kb_btn(tr(l, "btn_work_rules"), style="success"))
    keyboard.append(lang_row)
    extra_row = []
    if get_setting_val("video_tutorial_active", "OFF") == "ON":
        extra_row.append(kb_btn(tr(l, "btn_video_tutorial"), style="primary"))
    if extra_row:
        keyboard.append(extra_row)
    if user_id and is_admin(user_id):
        keyboard.append([kb_btn(tr(l, "btn_admin_panel"), style="danger")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_task_category_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    new_any = (
        get_setting_val("gmail_task_active", "ON") == "ON"
        or get_setting_val("bulk_gmail_task_active", "ON") == "ON"
        or get_setting_val("new_gmail_2fa_active", "ON") == "ON"
    )
    used_on = get_setting_val("new_used_gmail_active", "ON") == "ON"
    old_any = (
        get_setting_val("old_gmail_task_active", "ON") == "ON"
        or get_setting_val("old_gmail_2fa_active", "ON") == "ON"
    )
    row1 = []
    if new_any:
        row1.append(kb_btn(tr(l, "btn_gmail"), style="success"))
    if used_on:
        row1.append(kb_btn(tr(l, "btn_used_gmail"), style="primary"))
    keyboard = []
    if row1:
        keyboard.append(row1)
    if old_any:
        keyboard.append([kb_btn(tr(l, "btn_old_gmail"), style="success")])
    keyboard.append([kb_btn(tr(l, "btn_main_menu"), style="danger")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_used_gmail_menu_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_used_single"), style="success"), kb_btn(tr(l, "btn_used_bulk"), style="primary")],
        [kb_btn(tr(l, "btn_back_gmail_work"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_new_gmail_menu_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = []
    if get_setting_val("gmail_task_active", "ON") == "ON":
        keyboard.append([kb_btn(tr(l, "btn_new_single"), style="success")])
    row2 = []
    if get_setting_val("bulk_gmail_task_active", "ON") == "ON":
        row2.append(kb_btn(tr(l, "btn_new_bulk"), style="primary"))
    if get_setting_val("new_gmail_2fa_active", "ON") == "ON":
        row2.append(kb_btn(tr(l, "btn_new_2fa"), style="success"))
    if row2:
        keyboard.append(row2)
    keyboard.append([kb_btn(tr(l, "btn_back_gmail_work"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_old_gmail_menu_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    old_on = get_setting_val("old_gmail_task_active", "ON") == "ON"
    twofa_on = get_setting_val("old_gmail_2fa_active", "ON") == "ON"
    keyboard = []
    if old_on:
        keyboard.append([kb_btn(tr(l, "btn_old_single"), style="success")])
    row2 = []
    if old_on:
        row2.append(kb_btn(tr(l, "btn_old_bulk"), style="primary"))
    if twofa_on:
        row2.append(kb_btn(tr(l, "btn_old_2fa"), style="success"))
    if row2:
        keyboard.append(row2)
    keyboard.append([kb_btn(tr(l, "btn_back_gmail_work"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_task_done_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_done"))],
        [kb_btn(tr(l, "btn_cancel"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

get_seed_done_keyboard = get_task_done_keyboard

def get_wallet_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_withdraw"), style="success"), kb_btn(tr(l, "btn_main_menu"), style="danger")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_withdraw_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    bkash_active = get_setting_val("wd_bkash_active", "ON") == "ON"
    nagad_active = get_setting_val("wd_nagad_active", "ON") == "ON"
    usdt_active = get_setting_val("wd_usdt_active", "ON") == "ON"
    recharge_active = get_setting_val("wd_recharge_active", "OFF") == "ON"

    min_b = float(get_setting_val("min_withdraw_bkash", "50.0"))
    chg_b = float(get_setting_val("bkash_charge_bdt", "0.0"))
    min_n = float(get_setting_val("min_withdraw_nagad", "50.0"))
    chg_n = float(get_setting_val("nagad_charge_bdt", "0.0"))

    b_label = f"{tr(l, 'btn_bkash')} -> Min: {min_b:g}৳" + (f" (-{chg_b:g}৳)" if chg_b > 0 else "")
    n_label = f"{tr(l, 'btn_nagad')} -> Min: {min_n:g}৳" + (f" (-{chg_n:g}৳)" if chg_n > 0 else "")

    keyboard = []
    if bkash_active:
        keyboard.append([kb_btn(b_label, style="danger")])
    if nagad_active:
        keyboard.append([kb_btn(n_label, style="primary")])

    if recharge_active:
        min_r = float(get_setting_val("min_withdraw_recharge", "20.0"))
        chg_r = float(get_setting_val("recharge_charge_bdt", "0.0"))
        r_label = f"{tr(l, 'btn_recharge')} -> Min: {min_r:g}৳" + (f" (-{chg_r:g}৳)" if chg_r > 0 else "")
        keyboard.append([kb_btn(r_label, style="success")])

    if usdt_active:
        keyboard.append([
            kb_btn(tr(l, "btn_usdt"), style="success"),
            kb_btn(tr(l, "btn_binance_uid"), style="primary")
        ])

    keyboard.append([kb_btn(tr(l, "btn_main_menu"), style="danger")])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_recharge_operators() -> list:
    raw = get_setting_val("recharge_supported_sims", "Grameenphone, Robi, Banglalink, Teletalk, Skitto, Cirkle, Ryze")
    return [s.strip() for s in raw.split(",") if s.strip()]

def get_recharge_operator_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    ops = get_recharge_operators()
    rows = []
    for i in range(0, len(ops), 2):
        rows.append([kb_btn(op, style="success" if (i // 2) % 2 == 0 else "primary") for op in ops[i:i+2]])
    rows.append([kb_btn(tr(l, "btn_cancel"), style="danger")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def get_cancel_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_cancel"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_cancel_only_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    return ReplyKeyboardMarkup([[kb_btn(tr(l, "btn_cancel"), style="danger")]], resize_keyboard=True)

def get_admin_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    keyboard = [
        [kb_btn(tr(l, "btn_adm_grp_tasks"), style="danger"), kb_btn(tr(l, "btn_adm_grp_rates"), style="primary")],
        [kb_btn(tr(l, "btn_adm_grp_users"), style="success"), kb_btn(tr(l, "btn_adm_grp_sys"), style="primary")],
        [kb_btn(tr(l, "btn_main_menu"), style="danger")],
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_admin_tasks_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    return ReplyKeyboardMarkup([
        [kb_btn(tr(l, "btn_pending_tasks"), style="danger"), kb_btn(tr(l, "btn_held_tasks"), style="primary")],
        [kb_btn(tr(l, "btn_bulk_approve"), style="success"), kb_btn(tr(l, "btn_bulk_reject"), style="danger")],
        [kb_btn(tr(l, "btn_wd_reqs"), style="primary"), kb_btn(tr(l, "btn_excel_export"), style="success")],
        [kb_btn(tr(l, "btn_task_search"), style="danger"), kb_btn(tr(l, "btn_user_export"), style="primary")],
        [kb_btn(tr(l, "btn_adm_back"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")],
    ], resize_keyboard=True)

def get_admin_rates_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    return ReplyKeyboardMarkup([
        [kb_btn("✦ New Fresh Gmail (Admin)", style="success"), kb_btn("💠 New Used Gmail (Admin)", style="primary")],
        [kb_btn("♻️ Old Gmail (Admin)", style="success")],
        [kb_btn(tr(l, "btn_adm_back"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")],
    ], resize_keyboard=True)

def get_admin_users_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    return ReplyKeyboardMarkup([
        [kb_btn(tr(l, "btn_user_mgmt"), style="primary"), kb_btn(tr(l, "btn_admin_mgmt"), style="success")],
        [kb_btn(tr(l, "btn_adm_ref_settings"), style="primary"), kb_btn(tr(l, "btn_broadcast"), style="danger")],
        [kb_btn(tr(l, "btn_adm_back"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")],
    ], resize_keyboard=True)

def get_admin_sys_keyboard(user_id: int = None, lang: str = None) -> ReplyKeyboardMarkup:
    l = lang or get_user_lang(user_id)
    return ReplyKeyboardMarkup([
        [kb_btn(tr(l, "btn_sys_settings"), style="danger"), kb_btn(tr(l, "btn_live_stats"), style="primary")],
        [kb_btn(tr(l, "btn_backup_db"), style="success"), kb_btn(tr(l, "btn_restore_db"), style="primary")],
        [kb_btn(tr(l, "btn_adm_back"), style="danger"), kb_btn(tr(l, "btn_main_menu"), style="danger")],
    ], resize_keyboard=True)

def clear_user_state(context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

async def safe_delete_message(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int):
    """Safely delete message without throwing errors"""
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass


def _mask_account(acc: str) -> str:
    s = (acc or "").strip()
    if len(s) <= 6:
        return s[:2] + "***" if len(s) > 2 else "***"
    return s[:4] + "****" + s[-4:]

async def post_payout_log(
    bot, status_kind: str, wd_id: int, user_id: int, method: str, number: str,
    amount_text: str, reply_to_msg_id: int = None, photo_file_id: str = None
):
    if get_setting_val("payout_log_active", "OFF") != "ON":
        return None
    chat_target = get_setting_val("payout_log_chat", "").strip()
    if not chat_target:
        return None
    try:
        chat_id = int(chat_target) if chat_target.lstrip("-").isdigit() else chat_target
        u = get_user_data(user_id)
        uname = html.escape(u["full_name"]) if (u and u["full_name"]) else f"User {user_id}"
        masked = html.escape(_mask_account(number))
        m_label = "USDT (BEP20)" if method == "usdt" else "Binance UID" if method == "binance_uid" else "MOBILE RECHARGE" if method == "recharge" else method.upper()
        if method == "recharge":
            with get_db() as conn:
                op_row = conn.execute("SELECT operator FROM withdrawals WHERE id = ?", (wd_id,)).fetchone()
            if op_row and op_row["operator"]:
                m_label = f"MOBILE RECHARGE ({op_row['operator']})"
        if status_kind == "pending":
            msg = (
                f"⏳ <b>New Withdraw Request (#{wd_id})</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>User:</b> {uname}\n"
                f"💳 <b>Method:</b> {m_label}\n"
                f"📞 <b>Account:</b> <code>{masked}</code>\n"
                f"💰 <b>Amount:</b> {html.escape(amount_text)}\n"
                f"📌 <b>Status:</b> Pending Review"
            )
        else:
            msg = (
                f"✅ <b>Payment Completed! (#{wd_id})</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>User:</b> {uname}\n"
                f"💳 <b>Method:</b> {m_label}\n"
                f"📞 <b>Account:</b> <code>{masked}</code>\n"
                f"💰 <b>Paid:</b> {html.escape(amount_text)}\n"
                f"📌 <b>Status:</b> Paid Successfully 🎉"
            )
        kw = {"chat_id": chat_id, "parse_mode": ParseMode.HTML}
        if reply_to_msg_id:
            kw["reply_to_message_id"] = int(reply_to_msg_id)
        if photo_file_id:
            sent = await bot.send_photo(photo=photo_file_id, caption=msg, **kw)
        else:
            sent = await bot.send_message(text=msg, **kw)
        return sent.message_id
    except Exception as e:
        logger.warning(f"Failed to post payout log to {chat_target}: {e}")
        return None

# -----------------------------------------------------------------------------
# START COMMAND & FORCE JOIN
# -----------------------------------------------------------------------------


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user = update.effective_user
    user_id = user.id

    if get_setting_val("maintenance_mode") == "ON" and not is_admin(user_id):
        await update.message.reply_text(
            tr(user_id, "maintenance_msg"),
            parse_mode=ParseMode.MARKDOWN
        )
        return ConversationHandler.END

    referred_by_id = None
    if context.args and len(context.args) > 0 and context.args[0].isdigit():
        referred_by_id = int(context.args[0])

    is_new_user = (get_user_data(user_id) is None)
    register_user(user, referred_by_id)

    # INSTANT REFERRAL NOTIFICATION TO REFERRER
    if is_new_user and referred_by_id and referred_by_id != user_id:
        try:
            ref_user = get_user_data(referred_by_id)
            if ref_user and get_setting_val("referral_system_active", "ON").strip().upper() == "ON":
                if ref_user["custom_ref_fixed"] is not None:
                    rate_desc = f"৳{float(ref_user['custom_ref_fixed']):g} সরাসরি বোনাস"
                elif get_setting_val("ref_commission_mode", "percent").strip().lower() == "fixed":
                    rate_desc = f"৳{float(get_setting_val('ref_fixed_amount', '5.0')):g} সরাসরি বোনাস"
                else:
                    rate_desc = f"{get_setting_val('ref_bonus_percent', '10.0')}% সরাসরি কমিশন"
                alert_msg = (
                    f"🎉 <b>নতুন রেফারেল যোগ হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>ইউজার:</b> {html.escape(user.first_name)}\n"
                    f"🆔 <b>ইউজার আইডি:</b> <code>{user_id}</code>\n\n"
                    f"কর্মীর প্রতিটি কাজ Approved হলে আপনি পাবেন {rate_desc}!"
                )
                await context.bot.send_message(
                    chat_id=referred_by_id,
                    text=alert_msg,
                    parse_mode=ParseMode.HTML
                )
            if ref_user:
                ref_uname = f"@{ref_user['username']}" if ref_user['username'] else html.escape(ref_user['full_name'] or 'User')
                new_uname = f"@{user.username}" if user.username else html.escape(user.first_name or 'User')
                grp_msg = (
                    f"👥 <b>নতুন রেফারেল শুরু হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>নতুন ইউজার:</b> {html.escape(new_uname)} (<code>{user_id}</code>)\n"
                    f"🤝 <b>রেফার করেছেন:</b> {html.escape(ref_uname)} (<code>{referred_by_id}</code>)\n"
                    f"📊 <b>রেফারারের মোট রেফার:</b> <code>{int(ref_user['ref_count'] or 0)}</code> জন"
                )
                await send_ref_notify_group(context, grp_msg)
        except Exception as e:
            logger.error(f"Failed to send referral alert to {referred_by_id}: {e}")

    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, unjoined_channels = await check_force_join(user_id, context)
    if not is_joined:
        await send_force_join_prompt(update, context, unjoined_channels)
        return ConversationHandler.END

    welcome_msg = tr(user_id, "welcome_msg", name=html.escape(user.first_name), bot_name=get_setting_val("bot_display_name", "Gmail Work BD"))

    banner_id = get_setting_val("welcome_banner_file_id", "").strip()
    if banner_id:
        try:
            await update.message.reply_photo(
                photo=banner_id,
                caption=welcome_msg,
                reply_markup=get_main_keyboard(user_id),
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.warning(f"Failed to send welcome banner photo: {e}")
            await update.message.reply_text(
                welcome_msg,
                reply_markup=get_main_keyboard(user_id),
                parse_mode=ParseMode.MARKDOWN
            )
    else:
        await update.message.reply_text(
            welcome_msg,
            reply_markup=get_main_keyboard(user_id),
            parse_mode=ParseMode.MARKDOWN
        )
    return ConversationHandler.END

async def check_force_join_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id

    is_joined, unjoined_channels = await check_force_join(user_id, context)
    if is_joined:
        await query.answer(tr(user_id, "force_join_success"), show_alert=True)
        await safe_delete_message(context, query.message.chat_id, query.message.message_id)
        await context.bot.send_message(
            chat_id=user_id,
            text=tr(user_id, "force_join_success"),
            reply_markup=get_main_keyboard(user_id),
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await query.answer(tr(user_id, "force_join_fail"), show_alert=True)
        # Keep the verification UI visible so the user can immediately retry.
        try:
            await send_force_join_prompt(update, context, unjoined_channels)
        except Exception as e:
            logger.error("Failed to refresh Force Join prompt: %s", e)

# -----------------------------------------------------------------------------
# TASK WORKFLOWS
# -----------------------------------------------------------------------------

async def handle_task_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    await update.message.reply_text(
        tr(user_id, "task_cat_prompt"),
        reply_markup=get_task_category_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_TASK_CATEGORY


async def handle_new_gmail_submenu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    if get_setting_val("gmail_task_active", "ON") == "OFF" and get_setting_val("bulk_gmail_task_active", "ON") == "OFF":
        await update.message.reply_text("❌ New Gmail Work বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY

    await update.message.reply_text(
        "✦ <b>New Fresh Gmail Work</b>\n━━━━━━━━━━━━━━━━━━━━━━\nSingle, Bulk অথবা 2FA Fresh Gmail বেছে নিন:",
        reply_markup=get_new_gmail_menu_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_NEW_MENU

async def handle_gmail_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    if get_setting_val("gmail_task_active", "ON") == "OFF":
        await update.message.reply_text("❌ New Gmail Work বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY

    price = get_setting_val("gmail_task_price", "22.00")
    fixed_pass = get_setting_val("gmail_default_password", "aass1122")

    context.user_data["task_type"] = "gmail"
    context.user_data["reward_amount"] = float(price)
    context.user_data["assigned_pass"] = fixed_pass

    context.user_data.pop("gmail_address", None)
    msg = tr(user_id, "gmail_guidelines", price=price, fixed_pass=fixed_pass)
    sent_m = await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
    await update.message.reply_text(
        ">> <b>আপনার Fresh Gmail অ্যাড্রেসটি লিখুন:</b>",
        reply_markup=get_cancel_only_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_GMAIL_INPUT

async def process_gmail_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Validate and temporarily store Gmail; submit only from the Done callback."""
    user_id = update.effective_user.id
    gmail_acc = (update.message.text or "").strip()

    if is_menu_or_admin_button(gmail_acc):
        clear_user_state(context)
        return ConversationHandler.END

    if not is_valid_gmail_address(gmail_acc):
        await update.message.reply_text(
            "❌ সঠিক Gmail এড্রেস প্রদান করুন!",
            reply_markup=get_cancel_only_keyboard(user_id)
        )
        return STATE_TASK_GMAIL_INPUT

    normalized_gmail = gmail_acc.lower()
    context.user_data["gmail_address"] = normalized_gmail

    await update.message.reply_text(
        f"✅ Gmail এড্রেস গ্রহণ করা হয়েছে: <code>{html.escape(normalized_gmail)}</code>\n\n"
        "এখন কাজটি সাবমিট করতে নিচের <b>Submit Gmail</b> বাটনে চাপ দিন।",
        reply_markup=get_gmail_done_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_GMAIL_INPUT


async def gmail_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Check Gmail, block duplicates, then create the database submission."""
    query = update.callback_query
    user_id = query.from_user.id
    gmail_acc = (context.user_data.get("gmail_address") or "").strip().lower()

    if not gmail_acc or not is_valid_gmail_address(gmail_acc):
        await query.answer(
            "❌ আপনি এখনো Gmail এড্রেস জমা দেননি! আগে সঠিক Gmail এড্রেসটি লিখুন।",
            show_alert=True
        )
        return STATE_TASK_GMAIL_INPUT

    # Prevent the same Gmail from being submitted again while any prior
    # submission is active or already approved.
    with get_db() as conn:
        cursor = conn.cursor()
        duplicate = is_duplicate_gmail(cursor, gmail_acc)

    if duplicate:
        await query.answer(
            "❌ এই Gmail Address আগে জমা দেওয়া হয়েছে। অন্য Gmail ব্যবহার করুন।",
            show_alert=True
        )
        return STATE_TASK_GMAIL_INPUT

    await query.answer()

    if "cred_msg_id" in context.user_data:
        await safe_delete_message(
            context, query.message.chat_id, context.user_data["cred_msg_id"]
        )

    password = context.user_data.get("assigned_pass", "aass1122")
    reward = context.user_data.get("reward_amount", 22.0)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO task_submissions
            (user_id, task_type, submitted_username, submitted_password,
             secret_key_2fa, status, reward_amount, is_archived, created_at, updated_at)
            VALUES (?, 'gmail', ?, ?, 'N/A', 'Pending', ?, 0, ?, ?)
            """,
            (user_id, gmail_acc, password, reward, now, now)
        )
        submission_id = cursor.lastrowid
        conn.commit()

    await query.edit_message_text(
        tr(user_id, "gmail_submitted_success", sub_id=submission_id),
        parse_mode=ParseMode.HTML
    )
    await context.bot.send_message(
        chat_id=user_id,
        text="📋 আপনার Gmail টাস্কটি রিভিউয়ের জন্য পাঠানো হয়েছে।",
        reply_markup=get_main_keyboard(user_id)
    )
    await notify_admins_new_submission(
        context, submission_id, user_id, "gmail",
        gmail_acc, password, "N/A", "", reward
    )

    clear_user_state(context)
    return ConversationHandler.END


async def gmail_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_state(context)
    await query.edit_message_text(tr(query.from_user.id, "operation_cancelled"))
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=tr(query.from_user.id, "returning_main_menu"),
        reply_markup=get_main_keyboard(query.from_user.id)
    )
    return ConversationHandler.END


def get_bulk_gmail_done_keyboard(user_id: int = None, count: int = 0):
    submit_label = f"Submit All ({count})" if count > 0 else "Submit All"
    return InlineKeyboardMarkup([
        [
            ikb_btn(submit_label, style="success", callback_data="bulk_gmail_done"),
            ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="bulk_gmail_cancel")
        ]
    ])


async def handle_bulk_gmail_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    if get_setting_val("bulk_gmail_task_active", "ON") == "OFF":
        await update.message.reply_text("❌ Bulk Gmail Work বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY

    price = get_setting_val("gmail_task_price", "22.00")
    fixed_pass = get_setting_val("gmail_default_password", "aass1122")

    context.user_data["task_type"] = "gmail"
    context.user_data["reward_amount"] = float(price)
    context.user_data["assigned_pass"] = fixed_pass
    context.user_data.pop("bulk_gmails", None)

    msg = tr(user_id, "bulk_gmail_guidelines", price=price, fixed_pass=fixed_pass)
    sent_m = await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
    await update.message.reply_text(
        ">> <b>সবগুলো Fresh Gmail প্রতি লাইনে ১টি করে লিখুন:</b>",
        reply_markup=get_cancel_only_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_BULK_GMAIL_INPUT


async def process_bulk_gmail_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    raw_text = (update.message.text or "").strip()

    if is_menu_or_admin_button(raw_text):
        clear_user_state(context)
        return ConversationHandler.END

    lines = [ln.strip().lower() for ln in re.split(r"[\r\n,\s]+", raw_text) if ln.strip()]
    unique_lines = list(dict.fromkeys(lines))

    valid_gmails = []
    invalid_gmails = []
    dup_gmails = []

    with get_db() as conn:
        cursor = conn.cursor()
        for email in unique_lines:
            if not is_valid_gmail_address(email):
                invalid_gmails.append(email)
                continue
            if is_duplicate_gmail(cursor, email):
                dup_gmails.append(email)
            else:
                valid_gmails.append(email)

    if not valid_gmails:
        await update.message.reply_text(
            f"❌ কোনো নতুন বৈধ Gmail পাওয়া যায়নি!\n"
            f"• ভুল ফরম্যাট: {len(invalid_gmails)} টি\n"
            f"• আগে জমা দেওয়া (ডুপ্লিকেট): {len(dup_gmails)} টি\n\n"
            f"সঠিক নতুন Gmail-গুলো প্রতি লাইনে একটি করে পাঠান।",
            reply_markup=get_cancel_only_keyboard(user_id)
        )
        return STATE_TASK_BULK_GMAIL_INPUT

    context.user_data["bulk_gmails"] = valid_gmails[:50]
    chosen = context.user_data["bulk_gmails"]
    preview = "\n".join(f"• <code>{html.escape(g)}</code>" for g in chosen[:15])
    if len(chosen) > 15:
        preview += f"\n... এবং আরও {len(chosen) - 15} টি"

    extra_note = ""
    if invalid_gmails or dup_gmails:
        extra_note = f"\n⚠️ বাদ গেছে — ভুল: {len(invalid_gmails)} টি | ডুপ্লিকেট: {len(dup_gmails)} টি"

    await update.message.reply_text(
        f"✅ <b>মোট {len(chosen)} টি বৈধ Gmail পাওয়া গেছে:</b>\n{preview}{extra_note}\n\n"
        f"সবগুলো জমা দিতে নিচের <b>Submit All ({len(chosen)})</b> বাটনে চাপ দিন।",
        reply_markup=get_bulk_gmail_done_keyboard(user_id, len(chosen)),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_BULK_GMAIL_INPUT


async def bulk_gmail_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    gmails = context.user_data.get("bulk_gmails") or []

    if not gmails:
        await query.answer("❌ আগে প্রতি লাইনে একটি করে Gmail লিখে পাঠান!", show_alert=True)
        return STATE_TASK_BULK_GMAIL_INPUT

    password = context.user_data.get("assigned_pass", "aass1122")
    reward = context.user_data.get("reward_amount", 22.0)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    submitted_items = []
    with get_db() as conn:
        cursor = conn.cursor()
        for email in gmails:
            if is_duplicate_gmail(cursor, email):
                continue
            cursor.execute(
                """
                INSERT INTO task_submissions
                (user_id, task_type, submitted_username, submitted_password,
                 secret_key_2fa, status, reward_amount, is_archived, created_at, updated_at)
                VALUES (?, 'gmail', ?, ?, 'N/A', 'Pending', ?, 0, ?, ?)
                """,
                (user_id, email, password, reward, now, now)
            )
            submitted_items.append((cursor.lastrowid, email))
        conn.commit()

    if not submitted_items:
        await query.answer("❌ এই Gmail-গুলো ইতিমধ্যেই জমা হয়ে গেছে!", show_alert=True)
        return STATE_TASK_BULK_GMAIL_INPUT

    await query.answer()

    if "cred_msg_id" in context.user_data:
        await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])

    await query.edit_message_text(
        tr(user_id, "bulk_gmail_submitted_success", count=len(submitted_items)),
        parse_mode=ParseMode.HTML
    )
    await context.bot.send_message(
        chat_id=user_id,
        text="📋 আপনার Bulk Gmail টাস্কগুলো রিভিউয়ের জন্য পাঠানো হয়েছে।",
        reply_markup=get_main_keyboard(user_id)
    )

    custom_task_chat = get_setting_val("task_notify_chat", "").strip()
    if custom_task_chat:
        admins = [int(custom_task_chat) if custom_task_chat.lstrip("-").isdigit() else custom_task_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT user_id FROM sub_admins")
                for row in cursor.fetchall():
                    admins.append(row["user_id"])
        except Exception:
            pass
        admins = list(set(admins))

    lines_str = "\n".join(f"• #{sid} — <code>{html.escape(em)}</code>" for sid, em in submitted_items[:25])
    if len(submitted_items) > 25:
        lines_str += f"\n... (+{len(submitted_items) - 25} more)"

    u_row = get_user_data(user_id)
    u_name = html.escape(u_row["full_name"]) if (u_row and u_row["full_name"]) else f"User {user_id}"
    u_tag = f" (@{html.escape(u_row['username'])})" if (u_row and u_row["username"]) else ""
    total_val = reward * len(submitted_items)
    admin_msg = (
        f"📦 <b>NEW FRESH GMAIL — BULK ({len(submitted_items)} টি)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Worker:</b> {u_name}{u_tag} (<code>{user_id}</code>)\n"
        f"🔑 <b>Password:</b> <code>{html.escape(password)}</code>\n"
        f"💵 <b>Rate:</b> ৳{reward:.2f} × {len(submitted_items)} = <b>৳{total_val:.2f}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{lines_str}\n\n"
        f"<i>(Pending Tasks বা Spreadsheet UI থেকে এপ্রুভ/রিজেক্ট করুন)</i>"
    )
    for admin in admins:
        try:
            sent_n = await context.bot.send_message(chat_id=admin, text=admin_msg, parse_mode=ParseMode.HTML)
            if custom_task_chat:
                save_task_notify_msgs([sid for sid, _ in submitted_items], admin, sent_n.message_id)
        except Exception as e:
            logger.error(f"Failed to notify admin {admin} of bulk gmail: {e}")

    clear_user_state(context)
    return ConversationHandler.END


async def bulk_gmail_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_state(context)
    await query.edit_message_text(tr(query.from_user.id, "operation_cancelled"))
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=tr(query.from_user.id, "returning_main_menu"),
        reply_markup=get_main_keyboard(query.from_user.id)
    )
    return ConversationHandler.END



# --- NEW USED GMAIL WORKFLOWS (SINGLE + BULK) ---
def get_used_gmail_done_keyboard(user_id: int = None, mode: str = "single", count: int = 0):
    if mode == "bulk":
        lbl = f"Submit All ({count})" if count > 0 else "Submit All"
        cb = "used_bulk_done"
    else:
        lbl = "✅ Submit Gmail"
        cb = "used_single_done"
    return InlineKeyboardMarkup([[
        ikb_btn(lbl, style="success", callback_data=cb),
        ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="used_gmail_cancel")
    ]])

async def handle_used_gmail_submenu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END
    if get_setting_val("new_used_gmail_active", "ON") == "OFF":
        await update.message.reply_text("❌ New Used Gmail বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY
    price = get_setting_val("new_used_gmail_price", "15.00")
    await update.message.reply_text(
        f"💠 <b>New Used Gmail</b> (রেট: ৳{price})\n━━━━━━━━━━━━━━━━━━━━━━\nSingle অথবা Bulk Used Gmail বেছে নিন:",
        reply_markup=get_used_gmail_menu_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_USED_MENU

async def handle_used_single_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END
    if get_setting_val("new_used_gmail_active", "ON") == "OFF":
        await update.message.reply_text("❌ New Used Gmail বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY
    price = get_setting_val("new_used_gmail_price", "15.00")
    fixed_pass = get_setting_val("new_used_gmail_password", "aass1122")
    context.user_data["task_type"] = "new_used_gmail"
    context.user_data["reward_amount"] = float(price)
    context.user_data["assigned_pass"] = fixed_pass
    context.user_data.pop("used_gmail_single", None)
    msg = (
        f"💠 <b>New Used Gmail — Single</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>রেট (প্রতি জিমেইল):</b> ৳{price}\n"
        f"🔑 <b>পাসওয়ার্ড (ট্যাপ করে কপি):</b> <code>{html.escape(fixed_pass)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>কাজের নিয়ম:</b>\n"
        f"১. আপনার ব্যবহৃত (Used) Gmail-এ উপরের পাসওয়ার্ড সেট করুন।\n"
        f"২. Gmail অ্যাড্রেসটি নিচে লিখে পাঠান।\n"
        f"৩. এরপর <b>Submit Gmail</b> বাটনে চাপ দিন।\n\n"
        f"⚠️ <b>সতর্কতা:</b> বটে Gmail জমা দেওয়ার সাথে সাথেই আপনার ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করে দেবেন, নাহলে কাজটি <b>Rejected</b> হবে!"
    )
    sent_m = await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
    await update.message.reply_text(">> <b>আপনার Used Gmail অ্যাড্রেসটি লিখুন:</b>", reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.HTML)
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_USED_SINGLE_INPUT

async def process_used_single_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    email = (update.message.text or "").strip()
    if is_menu_or_admin_button(email):
        clear_user_state(context)
        return ConversationHandler.END
    if not is_valid_gmail_address(email):
        await update.message.reply_text("❌ সঠিক Gmail এড্রেস দিন!", reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_TASK_USED_SINGLE_INPUT
    email = email.lower()
    context.user_data["used_gmail_single"] = email
    await update.message.reply_text(
        f"✅ Used Gmail গ্রহণ করা হয়েছে: <code>{html.escape(email)}</code>\n\nজমা দিতে নিচের <b>Submit Gmail</b> বাটনে চাপ দিন।",
        reply_markup=get_used_gmail_done_keyboard(user_id, "single"),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_USED_SINGLE_INPUT

async def used_single_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    email = (context.user_data.get("used_gmail_single") or "").strip().lower()
    if not email or not is_valid_gmail_address(email):
        await query.answer("❌ আগে সঠিক Used Gmail এড্রেসটি লিখুন!", show_alert=True)
        return STATE_TASK_USED_SINGLE_INPUT
    with get_db() as conn:
        cursor = conn.cursor()
        if is_duplicate_gmail(cursor, email):
            await query.answer("❌ এই Gmail আগে জমা দেওয়া হয়েছে!", show_alert=True)
            return STATE_TASK_USED_SINGLE_INPUT
        await query.answer()
        if "cred_msg_id" in context.user_data:
            await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])
        pwd = context.user_data.get("assigned_pass", "aass1122")
        reward = context.user_data.get("reward_amount", 15.0)
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            """
            INSERT INTO task_submissions
            (user_id, task_type, submitted_username, submitted_password,
             secret_key_2fa, status, reward_amount, is_archived, category_label, created_at, updated_at)
            VALUES (?, 'new_used_gmail', ?, ?, 'N/A', 'Pending', ?, 0, 'New Used Gmail', ?, ?)
            """,
            (user_id, email, pwd, reward, now, now)
        )
        sub_id = cursor.lastrowid
        conn.commit()
    await query.edit_message_text(
        f"✅ <b>New Used Gmail সফলভাবে জমা হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>টাস্ক আইডি:</b> #{sub_id}\n⏳ <b>স্ট্যাটাস:</b> রিভিউ পেন্ডিং (২৪–৪৮ ঘণ্টা)\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ <b>জরুরি:</b> এখনই আপনার ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করুন, নাহলে কাজটি <b>Rejected</b> হবে!",
        parse_mode=ParseMode.HTML
    )
    await context.bot.send_message(chat_id=user_id, text="📋 আপনার New Used Gmail টাস্কটি রিভিউয়ের জন্য পাঠানো হয়েছে।", reply_markup=get_main_keyboard(user_id))
    await notify_admins_new_submission(context, sub_id, user_id, "new_used_gmail", email, pwd, "N/A", "", reward)
    clear_user_state(context)
    return ConversationHandler.END

async def handle_used_bulk_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END
    if get_setting_val("new_used_gmail_active", "ON") == "OFF":
        await update.message.reply_text("❌ New Used Gmail বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY
    price = get_setting_val("new_used_gmail_price", "15.00")
    fixed_pass = get_setting_val("new_used_gmail_password", "aass1122")
    context.user_data["task_type"] = "new_used_gmail"
    context.user_data["reward_amount"] = float(price)
    context.user_data["assigned_pass"] = fixed_pass
    context.user_data.pop("used_gmail_bulk", None)
    msg = (
        f"📦 <b>New Used Gmail — Bulk</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>রেট (প্রতি জিমেইল):</b> ৳{price}\n"
        f"🔑 <b>সবগুলোর জন্য একই পাসওয়ার্ড (ট্যাপ করে কপি):</b> <code>{html.escape(fixed_pass)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"সবগুলো Used Gmail <b>প্রতি লাইনে ১টি করে</b> নিচে লিখে পাঠান:\n\n"
        f"<b>উদাহরণ:</b>\n<code>used1@gmail.com\nused2@gmail.com</code>\n\n"
        f"⚠️ <b>সতর্কতা:</b> বটে Gmail জমা দেওয়ার সাথে সাথেই আপনার ডিভাইস থেকে সবগুলো অ্যাকাউন্ট <b>Logout</b> করে দেবেন, নাহলে কাজটি <b>Rejected</b> হবে!"
    )
    sent_m = await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
    await update.message.reply_text(">> <b>সবগুলো Used Gmail প্রতি লাইনে ১টি করে লিখুন:</b>", reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.HTML)
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_USED_BULK_INPUT

async def process_used_bulk_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    raw_text = (update.message.text or "").strip()
    if is_menu_or_admin_button(raw_text):
        clear_user_state(context)
        return ConversationHandler.END
    lines = [ln.strip().lower() for ln in re.split(r"[\r\n,\s]+", raw_text) if ln.strip()]
    unique_lines = list(dict.fromkeys(lines))
    valid_gmails, invalid_gmails, dup_gmails = [], [], []
    with get_db() as conn:
        cursor = conn.cursor()
        for email in unique_lines:
            if not is_valid_gmail_address(email):
                invalid_gmails.append(email)
            elif is_duplicate_gmail(cursor, email):
                dup_gmails.append(email)
            else:
                valid_gmails.append(email)
    if not valid_gmails:
        await update.message.reply_text(
            f"❌ কোনো নতুন বৈধ Used Gmail পাওয়া যায়নি! (ভুল: {len(invalid_gmails)} | ডুপ্লিকেট: {len(dup_gmails)})",
            reply_markup=get_cancel_only_keyboard(user_id)
        )
        return STATE_TASK_USED_BULK_INPUT
    context.user_data["used_gmail_bulk"] = valid_gmails[:50]
    chosen = context.user_data["used_gmail_bulk"]
    preview = "\n".join(f"• <code>{html.escape(g)}</code>" for g in chosen[:15])
    if len(chosen) > 15:
        preview += f"\n... এবং আরও {len(chosen) - 15} টি"
    extra_note = f"\n⚠️ বাদ গেছে — ভুল: {len(invalid_gmails)} টি | ডুপ্লিকেট: {len(dup_gmails)} টি" if (invalid_gmails or dup_gmails) else ""
    await update.message.reply_text(
        f"✅ <b>মোট {len(chosen)} টি বৈধ Used Gmail পাওয়া গেছে:</b>\n{preview}{extra_note}\n\nজমা দিতে <b>Submit All ({len(chosen)})</b> বাটনে চাপ দিন।",
        reply_markup=get_used_gmail_done_keyboard(user_id, "bulk", len(chosen)),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_USED_BULK_INPUT

async def used_bulk_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    gmails = context.user_data.get("used_gmail_bulk") or []
    if not gmails:
        await query.answer("❌ আগে প্রতি লাইনে একটি করে Used Gmail পাঠান!", show_alert=True)
        return STATE_TASK_USED_BULK_INPUT
    pwd = context.user_data.get("assigned_pass", "aass1122")
    reward = context.user_data.get("reward_amount", 15.0)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    submitted_items = []
    with get_db() as conn:
        cursor = conn.cursor()
        for em in gmails:
            if is_duplicate_gmail(cursor, em):
                continue
            cursor.execute(
                """
                INSERT INTO task_submissions
                (user_id, task_type, submitted_username, submitted_password,
                 secret_key_2fa, status, reward_amount, is_archived, category_label, created_at, updated_at)
                VALUES (?, 'new_used_gmail', ?, ?, 'N/A', 'Pending', ?, 0, 'New Used Gmail', ?, ?)
                """,
                (user_id, em, pwd, reward, now, now)
            )
            submitted_items.append((cursor.lastrowid, em))
        conn.commit()
    if not submitted_items:
        await query.answer("❌ এই Gmail-গুলো ইতিমধ্যেই জমা হয়ে গেছে!", show_alert=True)
        return STATE_TASK_USED_BULK_INPUT
    await query.answer()
    if "cred_msg_id" in context.user_data:
        await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])
    await query.edit_message_text(
        f"✅ <b>Bulk New Used Gmail সফলভাবে জমা হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>মোট জমা:</b> {len(submitted_items)} টি জিমেইল\n⏳ <b>স্ট্যাটাস:</b> রিভিউ পেন্ডিং (২৪–৪৮ ঘণ্টা)\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ <b>জরুরি:</b> এখনই আপনার ডিভাইস থেকে সবগুলো অ্যাকাউন্ট <b>Logout</b> করুন, নাহলে কাজটি <b>Rejected</b> হবে!",
        parse_mode=ParseMode.HTML
    )
    await context.bot.send_message(chat_id=user_id, text="📋 আপনার Bulk New Used Gmail টাস্কগুলো রিভিউয়ের জন্য পাঠানো হয়েছে।", reply_markup=get_main_keyboard(user_id))

    custom_task_chat = get_setting_val("task_notify_chat", "").strip()
    if custom_task_chat:
        admins = [int(custom_task_chat) if custom_task_chat.lstrip("-").isdigit() else custom_task_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]
    lines_str = "\n".join(f"• #{sid} — <code>{html.escape(em)}</code>" for sid, em in submitted_items[:25])
    if len(submitted_items) > 25:
        lines_str += f"\n... (+{len(submitted_items) - 25} more)"
    u_row = get_user_data(user_id)
    u_name = html.escape(u_row["full_name"]) if (u_row and u_row["full_name"]) else f"User {user_id}"
    u_tag = f" (@{html.escape(u_row['username'])})" if (u_row and u_row["username"]) else ""
    total_val = reward * len(submitted_items)
    admin_msg = (
        f"📦 <b>NEW USED GMAIL — BULK ({len(submitted_items)} টি)</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Worker:</b> {u_name}{u_tag} (<code>{user_id}</code>)\n"
        f"🔑 <b>Password:</b> <code>{html.escape(pwd)}</code>\n"
        f"💵 <b>Rate:</b> ৳{reward:.2f} × {len(submitted_items)} = <b>৳{total_val:.2f}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n{lines_str}"
    )
    for admin in admins:
        try:
            sent_n = await context.bot.send_message(chat_id=admin, text=admin_msg, parse_mode=ParseMode.HTML)
            if custom_task_chat:
                save_task_notify_msgs([sid for sid, _ in submitted_items], admin, sent_n.message_id)
        except Exception as e:
            logger.error(f"Failed to notify admin {admin} of bulk used gmail: {e}")
    clear_user_state(context)
    return ConversationHandler.END

async def used_gmail_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_state(context)
    await query.edit_message_text(tr(query.from_user.id, "operation_cancelled"))
    await context.bot.send_message(chat_id=query.message.chat_id, text=tr(query.from_user.id, "returning_main_menu"), reply_markup=get_main_keyboard(query.from_user.id))
    return ConversationHandler.END

# --- OLD GMAIL WORKFLOWS ---
async def handle_old_gmail_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    old_on = get_setting_val("old_gmail_task_active", "ON") == "ON"
    twofa_on = get_setting_val("old_gmail_2fa_active", "ON") == "ON"
    if not old_on and not twofa_on:
        await update.message.reply_text("❌ Old Gmail Work বর্তমানে বন্ধ রয়েছে।", reply_markup=get_task_category_keyboard(user_id))
        return STATE_TASK_CATEGORY

    cats = get_old_categories()
    if old_on and not cats and not twofa_on:
        await update.message.reply_text(
            "⚠️ অ্যাডমিন এখনো কোনো Old Gmail ক্যাটাগরি যোগ করেননি।",
            reply_markup=get_task_category_keyboard(user_id)
        )
        return STATE_TASK_CATEGORY

    menu_line = "Single অথবা Bulk Old Gmail বেছে নিন:" if old_on else "🔐 Old Gmail 2FA জমা দিতে নিচের বাটনে চাপ দিন:"
    await update.message.reply_text(
        f"♻️ <b>Old Gmail Work</b>\n━━━━━━━━━━━━━━━━━━━━━━\n{menu_line}",
        reply_markup=get_old_gmail_menu_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_OLD_MENU


async def handle_old_single_or_bulk_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if get_setting_val("old_gmail_task_active", "ON") == "OFF":
        await update.message.reply_text("❌ Old Gmail Work বর্তমানে বন্ধ রয়েছে।", reply_markup=get_old_gmail_menu_keyboard(user_id))
        return STATE_TASK_OLD_MENU
    btn_text = (update.message.text or "").strip()
    mode = "bulk" if "Bulk" in btn_text else "single"
    context.user_data["old_mode"] = mode

    cats = get_old_categories()
    if not cats:
        await update.message.reply_text("⚠️ কোনো ক্যাটাগরি পাওয়া যায়নি।", reply_markup=get_old_gmail_menu_keyboard(user_id))
        return STATE_TASK_OLD_MENU

    buttons = []
    for c in cats:
        buttons.append([ikb_btn(f"{c['label']} — ৳{float(c['rate']):g}", style="primary", callback_data=f"oldcat_{c['cat_key']}")])
    buttons.append([ikb_btn("Cancel", style="danger", callback_data="oldcat_cancel")])

    title = "📦 <b>Bulk Old Gmail</b>" if mode == "bulk" else "♻️ <b>Single Old Gmail</b>"
    await update.message.reply_text(
        f"{title}\n━━━━━━━━━━━━━━━━━━━━━━\n"
        "📅 <b>আপনার Gmail কত সালে খোলা?</b> সেই সাল যে রেঞ্জে পড়ে, সেই ক্যাটাগরি বেছে নিন।\n\n"
        "🔎 <b>সাল বের করার নিয়ম:</b> Gmail অ্যাপে <b>All Mail</b>-এ যান → একদম নিচে (সবচেয়ে পুরোনো ইমেইল) স্ক্রল করুন → Google-এর Welcome ইমেইলের সালটাই আপনার অ্যাকাউন্ট খোলার সাল।\n\n"
        "💡 <b>উদাহরণ:</b> অ্যাকাউন্ট 2018 সালে খোলা হলে <b>2015 - 2025</b> ক্যাটাগরি সিলেক্ট করুন।\n\n"
        "⚠️ ভুল সালের ক্যাটাগরিতে জমা দিলে কাজ <b>Rejected</b> হবে!",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_OLD_CAT


def _old_done_kb(user_id: int, mode: str, count: int = 0):
    if mode == "bulk":
        lbl = f"Submit All ({count})" if count > 0 else "Submit All"
        done_cb = "old_bulk_done"
    else:
        lbl = "✅ Submit Gmail"
        done_cb = "old_single_done"
    return InlineKeyboardMarkup([[
        ikb_btn(lbl, style="success", callback_data=done_cb),
        ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="old_gmail_cancel")
    ]])


async def old_category_selected_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    data = query.data

    if data == "oldcat_cancel":
        await query.answer()
        clear_user_state(context)
        await query.edit_message_text(tr(user_id, "operation_cancelled"))
        await context.bot.send_message(chat_id=user_id, text=tr(user_id, "returning_main_menu"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    cat_key = data.replace("oldcat_", "", 1)
    cat = get_old_category(cat_key)
    if not cat:
        await query.answer("❌ ক্যাটাগরি পাওয়া যায়নি!", show_alert=True)
        return STATE_TASK_OLD_CAT

    await query.answer()
    mode = context.user_data.get("old_mode", "single")
    old_pass = get_setting_val("old_gmail_default_password", "oldpass123")
    old_rec = get_setting_val("old_gmail_recovery_email", "").strip()
    twofa_on = get_setting_val("old_gmail_2fa_active", "ON") == "ON"

    context.user_data["old_cat_key"] = cat["cat_key"]
    context.user_data["old_cat_label"] = cat["label"]
    context.user_data["reward_amount"] = float(cat["rate"])
    context.user_data["assigned_pass"] = old_pass
    context.user_data.pop("old_gmail_single", None)
    context.user_data.pop("old_gmail_bulk", None)

    rec_line = f"💌 <b>Recovery Email (ট্যাপ করে কপি):</b>\n<code>{html.escape(old_rec)}</code>\n" if old_rec else ""
    tfa_line = "🔐 <b>2FA নিয়ম:</b> অবশ্যই অ্যাকাউন্টের 2FA অফ করে জমা দিতে হবে।\n" if twofa_on else ""
    step_line = (
        "📝 সবগুলো Gmail <b>প্রতি লাইনে ১টি করে</b> নিচে লিখে পাঠান:\n\n<b>উদাহরণ:</b>\n<code>oldmail1@gmail.com\noldmail2@gmail.com</code>"
        if mode == "bulk" else
        "📝 আপনার Old Gmail অ্যাড্রেসটি নিচে লিখে পাঠান:\n\n<b>উদাহরণ:</b> <code>oldmail2020@gmail.com</code>"
    )

    msg = (
        f"♻️ <b>{html.escape(cat['label'])}</b> ({'Bulk' if mode=='bulk' else 'Single'})\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>রেট:</b> ৳{float(cat['rate']):g} / each\n"
        f"🔑 <b>পাসওয়ার্ড (ট্যাপ করে কপি):</b> <code>{html.escape(old_pass)}</code>\n"
        f"{rec_line}{tfa_line}"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"অ্যাকাউন্টে ওপরের পাসওয়ার্ড{(' ও রিকভারি' if old_rec else '')} সেট করে:\n{step_line}\n\n⚠️ <b>সতর্কতা:</b> বটে Gmail জমা দেওয়ার সাথে সাথেই ডিভাইস থেকে <b>Logout</b> করবেন, নাহলে কাজটি <b>Rejected</b> হবে!"
    )

    sent_m = await query.edit_message_text(msg, parse_mode=ParseMode.HTML)
    prompt_txt = ">> <b>সবগুলো Old Gmail প্রতি লাইনে ১টি করে লিখুন:</b>" if mode == "bulk" else ">> <b>আপনার Old Gmail অ্যাড্রেসটি লিখুন:</b>"
    await context.bot.send_message(chat_id=user_id, text=prompt_txt, reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.HTML)
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_OLD_BULK_INPUT if mode == "bulk" else STATE_TASK_OLD_SINGLE_INPUT


async def process_old_single_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    email = (update.message.text or "").strip()

    if is_menu_or_admin_button(email):
        clear_user_state(context)
        return ConversationHandler.END

    if not is_valid_gmail_address(email):
        await update.message.reply_text("❌ সঠিক Gmail এড্রেস দিন!", reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_TASK_OLD_SINGLE_INPUT

    email = email.lower()
    context.user_data["old_gmail_single"] = email
    await update.message.reply_text(
        f"✅ Old Gmail গ্রহণ করা হয়েছে: <code>{html.escape(email)}</code>\n\nজমা দিতে নিচের <b>Submit Gmail</b> বাটনে চাপ দিন।",
        reply_markup=_old_done_kb(user_id, "single"),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_OLD_SINGLE_INPUT


async def old_single_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    email = (context.user_data.get("old_gmail_single") or "").strip().lower()

    if not email or not is_valid_gmail_address(email):
        await query.answer("❌ আগে সঠিক Old Gmail এড্রেসটি লিখুন!", show_alert=True)
        return STATE_TASK_OLD_SINGLE_INPUT

    with get_db() as conn:
        cursor = conn.cursor()
        dup = is_duplicate_gmail(cursor, email)
        if dup:
            await query.answer("❌ এই Gmail আগে জমা দেওয়া হয়েছে!", show_alert=True)
            return STATE_TASK_OLD_SINGLE_INPUT

        await query.answer()
        if "cred_msg_id" in context.user_data:
            await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])

        pwd = context.user_data.get("assigned_pass", "oldpass123")
        reward = context.user_data.get("reward_amount", 30.0)
        cat_label = context.user_data.get("old_cat_label", "Old Gmail")
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            """
            INSERT INTO task_submissions
            (user_id, task_type, submitted_username, submitted_password,
             secret_key_2fa, status, reward_amount, is_archived, category_label, created_at, updated_at)
            VALUES (?, 'old_gmail', ?, ?, 'N/A', 'Pending', ?, 0, ?, ?, ?)
            """,
            (user_id, email, pwd, reward, cat_label, now, now)
        )
        sub_id = cursor.lastrowid
        conn.commit()

    await query.edit_message_text(tr(user_id, "gmail_submitted_success", sub_id=sub_id), parse_mode=ParseMode.HTML)
    await context.bot.send_message(chat_id=user_id, text="📋 আপনার Old Gmail টাস্কটি রিভিউয়ের জন্য পাঠানো হয়েছে।", reply_markup=get_main_keyboard(user_id))
    await notify_admins_new_submission(context, sub_id, user_id, f"old_gmail ({cat_label})", email, pwd, "N/A", "", reward)
    clear_user_state(context)
    return ConversationHandler.END


async def process_old_bulk_submission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    raw_text = (update.message.text or "").strip()

    if is_menu_or_admin_button(raw_text):
        clear_user_state(context)
        return ConversationHandler.END

    lines = [ln.strip().lower() for ln in re.split(r"[\r\n,\s]+", raw_text) if ln.strip()]
    unique_lines = list(dict.fromkeys(lines))
    valid_gmails, invalid_gmails, dup_gmails = [], [], []

    with get_db() as conn:
        cursor = conn.cursor()
        for em in unique_lines:
            if not is_valid_gmail_address(em):
                invalid_gmails.append(em)
                continue
            if is_duplicate_gmail(cursor, em):
                dup_gmails.append(em)
            else:
                valid_gmails.append(em)

    if not valid_gmails:
        await update.message.reply_text(
            f"❌ কোনো নতুন বৈধ Old Gmail পাওয়া যায়নি! (ভুল: {len(invalid_gmails)} | ডুপ্লিকেট: {len(dup_gmails)})",
            reply_markup=get_cancel_only_keyboard(user_id)
        )
        return STATE_TASK_OLD_BULK_INPUT

    context.user_data["old_gmail_bulk"] = valid_gmails[:50]
    chosen = context.user_data["old_gmail_bulk"]
    preview = "\n".join(f"• <code>{html.escape(g)}</code>" for g in chosen[:15])
    if len(chosen) > 15:
        preview += f"\n... এবং আরও {len(chosen) - 15} টি"

    await update.message.reply_text(
        f"✅ <b>মোট {len(chosen)} টি বৈধ Old Gmail পাওয়া গেছে:</b>\n{preview}\n\nজমা দিতে <b>Submit All ({len(chosen)})</b> চাপুন।",
        reply_markup=_old_done_kb(user_id, "bulk", len(chosen)),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_OLD_BULK_INPUT


async def old_bulk_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    gmails = context.user_data.get("old_gmail_bulk") or []
    if not gmails:
        await query.answer("❌ আগে প্রতি লাইনে একটি করে Gmail লিখে পাঠান!", show_alert=True)
        return STATE_TASK_OLD_BULK_INPUT

    pwd = context.user_data.get("assigned_pass", "oldpass123")
    reward = context.user_data.get("reward_amount", 30.0)
    cat_label = context.user_data.get("old_cat_label", "Old Gmail")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    submitted_items = []

    with get_db() as conn:
        cursor = conn.cursor()
        for em in gmails:
            if is_duplicate_gmail(cursor, em):
                continue
            cursor.execute(
                """
                INSERT INTO task_submissions
                (user_id, task_type, submitted_username, submitted_password,
                 secret_key_2fa, status, reward_amount, is_archived, category_label, created_at, updated_at)
                VALUES (?, 'old_gmail', ?, ?, 'N/A', 'Pending', ?, 0, ?, ?, ?)
                """,
                (user_id, em, pwd, reward, cat_label, now, now)
            )
            submitted_items.append((cursor.lastrowid, em))
        conn.commit()

    if not submitted_items:
        await query.answer("❌ এই Gmail-গুলো ইতিমধ্যেই জমা হয়ে গেছে!", show_alert=True)
        return STATE_TASK_OLD_BULK_INPUT

    await query.answer()
    if "cred_msg_id" in context.user_data:
        await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])

    await query.edit_message_text(tr(user_id, "bulk_gmail_submitted_success", count=len(submitted_items)), parse_mode=ParseMode.HTML)
    await context.bot.send_message(chat_id=user_id, text="📋 আপনার Bulk Old Gmail টাস্কগুলো রিভিউয়ের জন্য পাঠানো হয়েছে।", reply_markup=get_main_keyboard(user_id))

    custom_task_chat = get_setting_val("task_notify_chat", "").strip()
    if custom_task_chat:
        admins = [int(custom_task_chat) if custom_task_chat.lstrip("-").isdigit() else custom_task_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = list({int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()})
    lines_str = "\n".join(f"• #{sid} — <code>{html.escape(em)}</code>" for sid, em in submitted_items[:25])
    if len(submitted_items) > 25:
        lines_str += f"\n... (+{len(submitted_items) - 25} more)"
    u_row = get_user_data(user_id)
    u_name = html.escape(u_row["full_name"]) if (u_row and u_row["full_name"]) else f"User {user_id}"
    u_tag = f" (@{html.escape(u_row['username'])})" if (u_row and u_row["username"]) else ""
    total_val = reward * len(submitted_items)
    admin_msg = (
        f"♻️ <b>OLD GMAIL — BULK ({html.escape(cat_label)}) | {len(submitted_items)} টি</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Worker:</b> {u_name}{u_tag} (<code>{user_id}</code>)\n"
        f"🔑 <b>Password:</b> <code>{html.escape(pwd)}</code>\n"
        f"💵 <b>Rate:</b> ৳{reward:.2f} × {len(submitted_items)} = <b>৳{total_val:.2f}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{lines_str}\n\n"
        f"<i>(Pending Tasks বা Spreadsheet UI থেকে এপ্রুভ/রিজেক্ট করুন)</i>"
    )
    for admin in admins:
        try:
            sent_n = await context.bot.send_message(chat_id=admin, text=admin_msg, parse_mode=ParseMode.HTML)
            if custom_task_chat:
                save_task_notify_msgs([sid for sid, _ in submitted_items], admin, sent_n.message_id)
        except Exception:
            pass

    clear_user_state(context)
    return ConversationHandler.END


async def old_gmail_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_state(context)
    await query.edit_message_text(tr(query.from_user.id, "operation_cancelled"))
    await context.bot.send_message(chat_id=query.message.chat_id, text=tr(query.from_user.id, "returning_main_menu"), reply_markup=get_main_keyboard(query.from_user.id))
    return ConversationHandler.END


# --- 2FA GMAIL WORKFLOWS (NEW & OLD) ---
def _twofa_done_kb(user_id: int):
    return InlineKeyboardMarkup([[
        ikb_btn("✅ Submit Gmail", style="success", callback_data="twofa_gmail_done"),
        ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="twofa_gmail_cancel")
    ]])

def _format_2fa_otp_msg(email: str, secret: str, otp: str, rem: int) -> str:
    return (
        f"✅ <b>2FA Secret Key ভেরিফাই হয়েছে!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📧 <b>Gmail:</b> <code>{html.escape(email)}</code>\n"
        f"🔐 <b>Secret Key:</b> <code>{html.escape(secret)}</code>\n"
        f"🔢 <b>Live OTP:</b> <code>{otp}</code> (ট্যাপ করে কপি)\n"
        f"⏳ <b>মেয়াদ:</b> ৩০ সেকেন্ড\n"
        f"🔄 <i>প্রতি ৩০ সেকেন্ড পরপর নতুন OTP অটোমেটিক চলে আসবে।</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ আগে এই OTP দিয়ে Gmail-এ 2FA ভেরিফাই সম্পন্ন করুন, তারপর <b>Submit Gmail</b> চাপুন—ভেরিফাই ছাড়া জমা দিলে কাজটি <b>Rejected</b> হবে!\n"
        f"⚠️ জমা দেওয়ার সাথে সাথেই ডিভাইস থেকে <b>Logout</b> করে দেবেন!"
    )

async def _auto_refresh_2fa_otp(bot, chat_id: int, msg_id: int, email: str, secret: str, user_id: int, user_data: dict, token: str):
    for _ in range(6):
        rem = 30 - (int(time.time()) % 30)
        await asyncio.sleep(rem + 0.5)
        if user_data.get("otp_task_token") != token:
            break
        otp = pyotp.TOTP(secret).now()
        new_rem = 30 - (int(time.time()) % 30)
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text=_format_2fa_otp_msg(email, secret, otp, new_rem),
                reply_markup=_twofa_done_kb(user_id),
                parse_mode=ParseMode.HTML
            )
        except Exception:
            break

async def handle_2fa_gmail_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    is_old = "Old" in (update.message.text or "")
    if is_old:
        if get_setting_val("old_gmail_2fa_active", "ON") == "OFF":
            await update.message.reply_text("❌ Old Gmail 2FA বর্তমানে বন্ধ রয়েছে।", reply_markup=get_old_gmail_menu_keyboard(user_id))
            return STATE_TASK_OLD_MENU
        cats = get_old_categories()
        if cats:
            buttons = []
            for c in cats:
                r2 = float(c["rate_2fa"]) if ("rate_2fa" in c.keys() and c["rate_2fa"] is not None) else float(get_setting_val("old_2fa_price", "40.00"))
                buttons.append([ikb_btn(f"{c['label']} (2FA) — ৳{r2:g}", style="primary", callback_data=f"old2facat_{c['cat_key']}")])
            buttons.append([ikb_btn(tr(user_id, "btn_cancel"), style="danger", callback_data="twofa_gmail_cancel")])
            await update.message.reply_text(
                "🔐 <b>Old Gmail 2FA</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
                "📅 <b>আপনার Gmail কত সালে খোলা?</b> সেই সাল যে রেঞ্জে পড়ে, সেই ক্যাটাগরি বেছে নিন।\n\n"
                "🔎 <b>সাল বের করার নিয়ম:</b> Gmail অ্যাপে <b>All Mail</b>-এ যান → একদম নিচে (সবচেয়ে পুরোনো ইমেইল) স্ক্রল করুন → Google-এর Welcome ইমেইলের সালটাই আপনার অ্যাকাউন্ট খোলার সাল।\n\n"
                "💡 <b>উদাহরণ:</b> অ্যাকাউন্ট 2018 সালে খোলা হলে <b>2015 - 2025</b> ক্যাটাগরি সিলেক্ট করুন।\n\n"
                "⚠️ ভুল সালের ক্যাটাগরিতে জমা দিলে কাজ <b>Rejected</b> হবে!",
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.HTML
            )
            return STATE_TASK_OLD_2FA_CAT
        price = get_setting_val("old_2fa_price", "40.00")
        pwd = get_setting_val("old_gmail_default_password", "oldpass123")
        task_type = "old_gmail_2fa"
        title = "🔐 <b>Old Gmail 2FA</b>"
    else:
        if get_setting_val("new_gmail_2fa_active", "ON") == "OFF":
            await update.message.reply_text("❌ New Gmail 2FA বর্তমানে বন্ধ রয়েছে।", reply_markup=get_new_gmail_menu_keyboard(user_id))
            return STATE_TASK_NEW_MENU
        price = get_setting_val("new_2fa_price", "25.00")
        pwd = get_setting_val("gmail_default_password", "aass1122")
        task_type = "new_gmail_2fa"
        title = "🔐 <b>Fresh Gmail 2FA</b>"

    context.user_data["task_type"] = task_type
    context.user_data["reward_amount"] = float(price)
    context.user_data["assigned_pass"] = pwd
    context.user_data.pop("twofa_secret", None)
    context.user_data.pop("twofa_gmail", None)

    msg = (
        f"{title}\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>রেট:</b> ৳{price}\n"
        f"🔑 <b>পাসওয়ার্ড (ট্যাপ করে কপি):</b> <code>{html.escape(pwd)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>ধাপ ১:</b> অ্যাকাউন্টে উপরের পাসওয়ার্ড সেট করে আপনার <b>Gmail অ্যাড্রেসটি</b> নিচে লিখে পাঠান:\n\n"
        f"⚠️ <b>সতর্কতা:</b> বটে জমা দেওয়ার সাথে সাথেই ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করতে হবে, নাহলে কাজটি <b>Rejected</b> হবে!"
    )
    sent_m = await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
    await update.message.reply_text(">> <b>ধাপ ১ — আপনার Gmail অ্যাড্রেসটি লিখুন:</b>", reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.HTML)
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_2FA_GMAIL_INPUT



async def old_2fa_category_selected_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    cat_key = query.data.replace("old2facat_", "", 1)
    cat = get_old_category(cat_key)
    if not cat:
        await query.answer("❌ ক্যাটাগরি পাওয়া যায়নি!", show_alert=True)
        return STATE_TASK_OLD_2FA_CAT
    await query.answer()
    r2 = float(cat["rate_2fa"]) if ("rate_2fa" in cat.keys() and cat["rate_2fa"] is not None) else float(get_setting_val("old_2fa_price", "40.00"))
    pwd = get_setting_val("old_gmail_default_password", "oldpass123")
    context.user_data["task_type"] = "old_gmail_2fa"
    context.user_data["old_cat_label"] = f"{cat['label']} (2FA)"
    context.user_data["reward_amount"] = r2
    context.user_data["assigned_pass"] = pwd
    context.user_data.pop("twofa_secret", None)
    context.user_data.pop("twofa_gmail", None)
    msg = (
        f"🔐 <b>Old Gmail 2FA — {html.escape(cat['label'])}</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>রেট:</b> ৳{r2:g}\n"
        f"🔑 <b>পাসওয়ার্ড (ট্যাপ করে কপি):</b> <code>{html.escape(pwd)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>ধাপ ১:</b> অ্যাকাউন্টে উপরের পাসওয়ার্ড সেট করে আপনার <b>Gmail অ্যাড্রেসটি</b> নিচে লিখে পাঠান:\n\n"
        f"⚠️ <b>সতর্কতা:</b> বটে জমা দেওয়ার সাথে সাথেই ডিভাইস থেকে অ্যাকাউন্টটি <b>Logout</b> করতে হবে, নাহলে কাজটি <b>Rejected</b> হবে!"
    )
    sent_m = await query.edit_message_text(msg, parse_mode=ParseMode.HTML)
    await context.bot.send_message(chat_id=user_id, text=">> <b>ধাপ ১ — আপনার Gmail অ্যাড্রেসটি লিখুন:</b>", reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.HTML)
    context.user_data["cred_msg_id"] = sent_m.message_id
    return STATE_TASK_2FA_GMAIL_INPUT

async def process_2fa_gmail_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    email = (update.message.text or "").strip()
    if is_menu_or_admin_button(email):
        clear_user_state(context)
        return ConversationHandler.END

    if not is_valid_gmail_address(email):
        await update.message.reply_text("❌ সঠিক Gmail এড্রেস দিন!", reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_TASK_2FA_GMAIL_INPUT

    email = email.lower()
    with get_db() as conn:
        if is_duplicate_gmail(conn.cursor(), email):
            await update.message.reply_text("❌ এই Gmail আগে জমা দেওয়া হয়েছে! অন্য Gmail দিন।", reply_markup=get_cancel_only_keyboard(user_id))
            return STATE_TASK_2FA_GMAIL_INPUT

    context.user_data["twofa_gmail"] = email
    await update.message.reply_text(
        f"✅ Gmail গ্রহণ করা হয়েছে: <code>{html.escape(email)}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>ধাপ ২:</b> এবার অ্যাকাউন্টে 2FA চালু করে প্রাপ্ত <b>2FA Secret Key</b>-টি নিচে লিখে পাঠান:",
        reply_markup=get_cancel_only_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_TASK_2FA_SECRET


async def process_2fa_secret_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    raw = (update.message.text or "").strip()
    if is_menu_or_admin_button(raw):
        clear_user_state(context)
        return ConversationHandler.END

    secret = raw.replace(" ", "").upper()
    try:
        otp = pyotp.TOTP(secret).now()
    except Exception:
        await update.message.reply_text(
            "❌ সঠিক Base32 2FA Secret Key দিন (যেমন: <code>JBSWY3DPEHPK3PXP</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=get_cancel_only_keyboard(user_id)
        )
        return STATE_TASK_2FA_SECRET

    context.user_data["twofa_secret"] = secret
    email = context.user_data.get("twofa_gmail", "")
    rem = 30 - (int(time.time()) % 30)
    sent_m = await update.message.reply_text(
        _format_2fa_otp_msg(email, secret, otp, rem),
        reply_markup=_twofa_done_kb(user_id),
        parse_mode=ParseMode.HTML
    )
    context.user_data["otp_msg_id"] = sent_m.message_id
    token = f"{user_id}_{time.time()}"
    context.user_data["otp_task_token"] = token
    asyncio.create_task(_auto_refresh_2fa_otp(
        context.bot, update.effective_chat.id, sent_m.message_id,
        email, secret, user_id, context.user_data, token
    ))
    return STATE_TASK_2FA_SECRET


async def twofa_done_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    email = (context.user_data.get("twofa_gmail") or "").strip().lower()
    secret = (context.user_data.get("twofa_secret") or "").strip()

    if not secret:
        await query.answer("❌ আগে 2FA Secret Key পাঠান!", show_alert=True)
        return STATE_TASK_2FA_SECRET
    if not email or not is_valid_gmail_address(email):
        await query.answer("❌ আগে সঠিক Gmail এড্রেসটি লিখুন!", show_alert=True)
        return STATE_TASK_2FA_GMAIL_INPUT

    with get_db() as conn:
        cursor = conn.cursor()
        dup = is_duplicate_gmail(cursor, email)
        if dup:
            await query.answer("❌ এই Gmail আগে জমা দেওয়া হয়েছে!", show_alert=True)
            return STATE_TASK_2FA_GMAIL_INPUT

        await query.answer()
        context.user_data.pop("otp_task_token", None)
        if "cred_msg_id" in context.user_data:
            await safe_delete_message(context, query.message.chat_id, context.user_data["cred_msg_id"])

        task_type = context.user_data.get("task_type", "new_gmail_2fa")
        pwd = context.user_data.get("assigned_pass", "aass1122")
        reward = context.user_data.get("reward_amount", 25.0)
        cat_label = context.user_data.get("old_cat_label") or ("Old 2FA" if task_type == "old_gmail_2fa" else "New 2FA")
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            """
            INSERT INTO task_submissions
            (user_id, task_type, submitted_username, submitted_password,
             secret_key_2fa, status, reward_amount, is_archived, category_label, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'Pending', ?, 0, ?, ?, ?)
            """,
            (user_id, task_type, email, pwd, secret, reward, cat_label, now, now)
        )
        sub_id = cursor.lastrowid
        conn.commit()

    await query.edit_message_text(tr(user_id, "gmail_submitted_success", sub_id=sub_id), parse_mode=ParseMode.HTML)
    await context.bot.send_message(chat_id=user_id, text="📋 আপনার 2FA Gmail টাস্কটি রিভিউয়ের জন্য পাঠানো হয়েছে।", reply_markup=get_main_keyboard(user_id))
    await notify_admins_new_submission(context, sub_id, user_id, task_type, email, pwd, secret, "", reward)
    clear_user_state(context)
    return ConversationHandler.END


async def twofa_cancel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_state(context)
    await query.edit_message_text(tr(query.from_user.id, "operation_cancelled"))
    await context.bot.send_message(chat_id=query.message.chat_id, text=tr(query.from_user.id, "returning_main_menu"), reply_markup=get_main_keyboard(query.from_user.id))
    return ConversationHandler.END

# --- ADMIN NOTIFICATION HELPER ---

def save_task_notify_msgs(sub_ids: list[int], chat_id, message_id: int):
    if not sub_ids or not message_id:
        return
    try:
        with get_db() as conn:
            for sid in sub_ids:
                conn.execute(
                    "INSERT OR REPLACE INTO task_notify_msgs (sub_id, chat_id, message_id) VALUES (?, ?, ?)",
                    (int(sid), str(chat_id), int(message_id))
                )
            conn.commit()
    except Exception as e:
        logger.error(f"save_task_notify_msgs error: {e}")

async def sync_task_notify_status(bot, sub_ids: list[int]):
    if not sub_ids:
        return
    try:
        with get_db() as conn:
            placeholders = ",".join("?" for _ in sub_ids)
            rows = conn.execute(
                f"SELECT sub_id, chat_id, message_id FROM task_notify_msgs WHERE sub_id IN ({placeholders})",
                [int(s) for s in sub_ids]
            ).fetchall()
            if not rows:
                return
            groups = {}
            for r in rows:
                groups.setdefault((r["chat_id"], r["message_id"]), []).append(r["sub_id"])

            for (chat_str, mid), _ in groups.items():
                cid = int(chat_str) if str(chat_str).lstrip("-").isdigit() else chat_str
                all_in_msg = conn.execute(
                    "SELECT sub_id FROM task_notify_msgs WHERE chat_id = ? AND message_id = ?",
                    (chat_str, mid)
                ).fetchall()
                msg_sids = [x["sub_id"] for x in all_in_msg]
                ph2 = ",".join("?" for _ in msg_sids)
                subs = conn.execute(
                    f"SELECT submission_id, submitted_username, status FROM task_submissions WHERE submission_id IN ({ph2}) ORDER BY submission_id ASC",
                    msg_sids
                ).fetchall()
                if not subs:
                    continue

                if len(subs) == 1:
                    s = subs[0]
                    st = s["status"]
                    badge = "✅ <b>APPROVED</b>" if st == "Approved" else "❌ <b>REJECTED</b>" if st == "Rejected" else "⏳ <b>HOLD</b>" if st == "Hold" else "⏳ Pending"
                    if st in ("Approved", "Rejected"):
                        try:
                            await bot.edit_message_reply_markup(chat_id=cid, message_id=mid, reply_markup=None)
                        except Exception:
                            pass
                    try:
                        await bot.send_message(
                            chat_id=cid,
                            text=f"📌 <b>Task #{s['submission_id']}</b> (<code>{html.escape(s['submitted_username'])}</code>) → {badge}",
                            reply_to_message_id=mid,
                            parse_mode=ParseMode.HTML
                        )
                    except Exception:
                        pass
                else:
                    lines = []
                    for s in subs[:30]:
                        st = s["status"]
                        ic = "✅" if st == "Approved" else "❌" if st == "Rejected" else "⏳"
                        lines.append(f"{ic} #{s['submission_id']} — <code>{html.escape(s['submitted_username'])}</code> ({st})")
                    if len(subs) > 30:
                        lines.append(f"... (+{len(subs) - 30} more)")
                    try:
                        await bot.send_message(
                            chat_id=cid,
                            text="📊 <b>Bulk Status Update:</b>\n" + "\n".join(lines),
                            reply_to_message_id=mid,
                            parse_mode=ParseMode.HTML
                        )
                    except Exception:
                        pass
    except Exception as e:
        logger.error(f"sync_task_notify_status error: {e}")

async def notify_admins_new_submission(context, sub_id, user_id, task_type, username, password, secret_key, cookies, reward, file_id=None):
    custom_task_chat = get_setting_val("task_notify_chat", "").strip()
    if custom_task_chat:
        admins = [int(custom_task_chat) if custom_task_chat.lstrip("-").isdigit() else custom_task_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT user_id FROM sub_admins")
                for row in cursor.fetchall():
                    admins.append(row["user_id"])
        except Exception:
            pass
        admins = list(set(admins))

    u_row = get_user_data(user_id)
    u_name = html.escape(u_row["full_name"]) if (u_row and u_row["full_name"]) else f"User {user_id}"
    u_tag = f" (@{html.escape(u_row['username'])})" if (u_row and u_row["username"]) else ""

    if task_type == "gmail":
        badge = "✦ NEW FRESH GMAIL — SINGLE"
    elif task_type == "new_used_gmail":
        badge = "💠 NEW USED GMAIL — SINGLE"
    elif task_type == "new_gmail_2fa":
        badge = "🔐 NEW FRESH GMAIL — 2FA"
    elif task_type == "old_gmail_2fa":
        badge = "🔐 OLD GMAIL — 2FA"
    elif task_type.startswith("old_gmail"):
        badge = f"♻️ OLD GMAIL — SINGLE ({task_type.replace('old_gmail', '').strip(' ()') or 'Old'})"
    else:
        badge = f"📧 {task_type.upper()}"

    admin_msg = (
        f"📥 <b>{html.escape(badge)}</b>  |  <b>#{sub_id}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>Worker:</b> {u_name}{u_tag} (<code>{user_id}</code>)\n"
        f"📧 <b>Gmail:</b> <code>{html.escape(username)}</code>\n"
        f"🔑 <b>Password:</b> <code>{html.escape(password)}</code>\n"
    )
    if secret_key and secret_key != "N/A":
        admin_msg += f"🔐 <b>2FA Secret:</b> <code>{html.escape(secret_key)}</code>\n"
    admin_msg += f"💵 <b>Rate:</b> ৳{reward:.2f}"

    buttons = [
        [
            ikb_btn("✅ Approve", style="success", callback_data=f"adm_app_sub_{sub_id}"),
            ikb_btn("⏳ Hold", callback_data=f"adm_hold_sub_{sub_id}")
        ],
        [ikb_btn("❌ Reject", style="danger", callback_data=f"adm_rej_prompt_{sub_id}")]
    ]

    for admin in admins:
        try:
            if file_id:
                await context.bot.send_document(
                    chat_id=admin,
                    document=file_id,
                    caption=admin_msg,
                    reply_markup=InlineKeyboardMarkup(buttons),
                    parse_mode=ParseMode.HTML
                )
            else:
                sent_n = await context.bot.send_message(
                    chat_id=admin,
                    text=admin_msg,
                    reply_markup=InlineKeyboardMarkup(buttons),
                    parse_mode=ParseMode.HTML
                )
                if custom_task_chat:
                    save_task_notify_msgs([sub_id], admin, sent_n.message_id)
        except Exception as e:
            logger.error(f"Failed to notify admin {admin}: {e}")

# -----------------------------------------------------------------------------
# WALLET & WITHDRAWAL SYSTEM
# -----------------------------------------------------------------------------

async def handle_wallet_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    user_data = get_user_data(user_id)
    if not user_data:
        register_user(update.effective_user)
        user_data = get_user_data(user_id)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT SUM(amount) FROM withdrawals WHERE user_id = ? AND status = 'Pending'", (user_id,))
        p_row = cursor.fetchone()
        pending_withdraw = p_row[0] if p_row[0] else 0.0

        cursor.execute("SELECT SUM(reward_amount) FROM task_submissions WHERE user_id = ? AND status = 'Approved'", (user_id,))
        a_row = cursor.fetchone()
        approved_earnings = a_row[0] if a_row[0] else 0.0

        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id = ? AND status = 'Approved'", (user_id,))
        completed_tasks = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id = ? AND status = 'Pending'", (user_id,))
        pending_tasks = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id = ? AND status = 'Hold'", (user_id,))
        held_tasks = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE user_id = ? AND status = 'Rejected'", (user_id,))
        rejected_tasks = cursor.fetchone()[0]

    lifetime_earnings = approved_earnings + user_data["ref_earnings"]
    usdt_rate = max(float(get_setting_val("usdt_rate_bdt", "120.0")), 0.000001)
    usdt_balance = float(user_data["balance"]) / usdt_rate

    wallet_text = tr(
        user_id, "wallet_text",
        balance=user_data['balance'],
        usdt_balance=usdt_balance,
        usdt_rate=usdt_rate,
        pending_wd=pending_withdraw,
        lifetime=lifetime_earnings,
        ref_earnings=user_data['ref_earnings'],
        completed=completed_tasks,
        pending=pending_tasks,
        held=held_tasks,
        rejected=rejected_tasks
    )

    await update.message.reply_text(
        wallet_text,
        reply_markup=get_wallet_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return ConversationHandler.END

async def handle_withdraw_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        return ConversationHandler.END

    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    bkash_active = get_setting_val("wd_bkash_active", "ON") == "ON"
    nagad_active = get_setting_val("wd_nagad_active", "ON") == "ON"
    usdt_active = get_setting_val("wd_usdt_active", "ON") == "ON"
    recharge_active = get_setting_val("wd_recharge_active", "OFF") == "ON"

    if not bkash_active and not nagad_active and not usdt_active and not recharge_active:
        await update.message.reply_text(tr(user_id, "wd_all_disabled"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    u_row = get_user_data(user_id)
    bal = float(u_row["balance"]) if u_row else 0.0
    usdt_rate = max(float(get_setting_val("usdt_rate_bdt", "120.0")), 0.0001)
    usdt_bal = bal / usdt_rate

    gw_lines = []
    if bkash_active:
        mb = float(get_setting_val("min_withdraw_bkash", "50.0"))
        cb = float(get_setting_val("bkash_charge_bdt", "0.0"))
        gw_lines.append(f"• **Bkash:** Min `৳{mb:g}`" + (f" *(Charge: ৳{cb:g})*" if cb > 0 else " *(No Charge)*"))
    if nagad_active:
        mn = float(get_setting_val("min_withdraw_nagad", "50.0"))
        cn = float(get_setting_val("nagad_charge_bdt", "0.0"))
        gw_lines.append(f"• **Nagad:** Min `৳{mn:g}`" + (f" *(Charge: ৳{cn:g})*" if cn > 0 else " *(No Charge)*"))
    if recharge_active:
        mr = float(get_setting_val("min_withdraw_recharge", "20.0"))
        cr = float(get_setting_val("recharge_charge_bdt", "0.0"))
        sims = get_setting_val("recharge_supported_sims", "Grameenphone, Robi, Banglalink, Teletalk, Skitto, Cirkle, Ryze")
        gw_lines.append(f"• **📱 Mobile Recharge:** Min `৳{mr:g}`" + (f" *(Charge: ৳{cr:g})*" if cr > 0 else " *(No Charge)*") + f"\n  📶 সাপোর্টেড SIM: *{sims}*")
    if usdt_active:
        mu = float(get_setting_val("min_withdraw_usdt", "0.5"))
        cu = float(get_setting_val("usdt_charge_usdt", "0.05"))
        gw_lines.append(f"• **USDT / Binance:** Min `${mu:g}` *(Fee: ${cu:g})*")

    gw_summary = "\n".join(gw_lines)
    wd_intro = (
        f"💸 **উইথড্র ও পেমেন্ট ডেস্ক** *(ধাপ ১/৩)*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 **ব্যালেন্স:** `৳{bal:.2f}` *(≈ ${usdt_bal:.4f} USDT)*\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{gw_summary}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👇 নিচের যেকোনো একটি পেমেন্ট মেথড বেছে নিন:"
    )
    await update.message.reply_text(
        wd_intro,
        reply_markup=get_withdraw_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_WD_METHOD

async def handle_withdraw_method(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id

    if text in ["🏠 মূল মেনু", "🏠 Main Menu", "🔙 মূল মেনু", "মূল মেনু", "🔙 Main Menu", "Main Menu"]:
        await update.message.reply_text(tr(user_id, "returning_main_menu"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    method = None
    if "Bkash" in text or "বিকাশ" in text:
        if get_setting_val("wd_bkash_active", "ON") == "ON":
            method = "bkash"
    elif "Nagad" in text or "নগদ" in text:
        if get_setting_val("wd_nagad_active", "ON") == "ON":
            method = "nagad"
    elif "USDT (BEP-20)" in text:
        if get_setting_val("wd_usdt_active", "ON") == "ON":
            method = "usdt"
    elif "Binance UID" in text:
        if get_setting_val("wd_usdt_active", "ON") == "ON":
            method = "binance_uid"
    elif "Recharge" in text or "রিচার্জ" in text:
        if get_setting_val("wd_recharge_active", "OFF") == "ON":
            method = "recharge"

    if not method:
        await update.message.reply_text(tr(user_id, "wd_invalid_method"), reply_markup=get_withdraw_keyboard(user_id))
        return STATE_WD_METHOD

    context.user_data["wd_method"] = method

    if method == "recharge":
        await update.message.reply_text(
            "📱 **Mobile Recharge**\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "📶 কোন অপারেটরের SIM-এ রিচার্জ নিবেন? নিচের বাটন থেকে বেছে নিন:",
            reply_markup=get_recharge_operator_keyboard(user_id),
            parse_mode=ParseMode.MARKDOWN
        )
        return STATE_WD_OPERATOR

    if method == "usdt":
        prompt_line = "আপনার **USDT (BEP-20)** ওয়ালেট অ্যাড্রেসটি লিখুন:"
        m_title = "💎 USDT (BEP-20)"
    elif method == "binance_uid":
        prompt_line = "আপনার **Binance UID** নম্বরটি লিখুন:"
        m_title = "🔶 Binance UID"
    else:
        prompt_line = f"আপনার **{method.upper()}** পার্সোনাল নম্বরটি লিখুন:"
        m_title = f"💳 {method.upper()}"

    msg = (
        f"💸 **উইথড্র — {m_title}**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📥 {prompt_line}"
    )
    await update.message.reply_text(msg, reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    return STATE_WD_NUMBER

async def handle_withdraw_operator(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = (update.message.text or "").strip()

    if text in ["❌ বাতিল", "❌ Cancel", "🏠 মূল মেনু", "🏠 Main Menu", "🔙 মূল মেনু", "মূল মেনু", "🔙 Main Menu", "Main Menu"]:
        await update.message.reply_text(tr(user_id, "operation_cancelled"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    ops = get_recharge_operators()
    match = next((op for op in ops if op.lower() == text.lower()), None)
    if not match:
        await update.message.reply_text(
            "❌ নিচের বাটন থেকে একটি অপারেটর বেছে নিন:",
            reply_markup=get_recharge_operator_keyboard(user_id)
        )
        return STATE_WD_OPERATOR

    context.user_data["wd_operator"] = match
    await update.message.reply_text(
        f"💸 **উইথড্র — 📱 Mobile Recharge ({match})**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📥 যে **{match} SIM নম্বরে রিচার্জ** নিতে চান সেটি লিখুন (১১ ডিজিট):",
        reply_markup=get_cancel_only_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_WD_NUMBER

async def handle_withdraw_number(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    number = update.message.text.strip()

    if number in ["❌ বাতিল", "❌ Cancel", "🏠 মূল মেনু", "🏠 Main Menu", "❌ বাতিল", "❌ Cancel", "🔙 মূল মেনু", "মূল মেনু", "🔙 Main Menu", "Main Menu"]:
        await update.message.reply_text(tr(user_id, "operation_cancelled"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    method = context.user_data.get("wd_method")

    if method == "binance_uid":
        if not re.fullmatch(r"[0-9]{5,20}", number):
            await update.message.reply_text("❌ সঠিক Binance UID দিন (শুধু ৫-২০ ডিজিট)।", reply_markup=get_cancel_only_keyboard(user_id))
            return STATE_WD_NUMBER
    elif method == "usdt":
        if not re.fullmatch(r"0x[a-fA-F0-9]{40}", number):
            await update.message.reply_text("❌ সঠিক USDT BEP-20 wallet address দিন (0x দিয়ে শুরু, মোট 42 অক্ষর)।", reply_markup=get_cancel_only_keyboard(user_id))
            return STATE_WD_NUMBER
    elif not re.fullmatch(r"[0-9]{11}", number):
        await update.message.reply_text(tr(user_id, "wd_invalid_account"), reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_WD_NUMBER

    context.user_data["wd_number"] = number
    user_data = get_user_data(user_id)

    limit_method = "usdt" if method in ("usdt", "binance_uid") else method
    min_limit = float(get_setting_val(f"min_withdraw_{limit_method}", "50.0"))
    max_limit = float(get_setting_val(f"max_withdraw_{limit_method}", "5000.0"))

    if method in ("usdt", "binance_uid"):
        usdt_rate = max(float(get_setting_val("usdt_rate_bdt", "120.0")), 0.000001)
        usdt_balance = float(user_data["balance"]) / usdt_rate
        charge_status = get_setting_val("usdt_charge_enabled", "ON") == "ON"
        charge_usdt = float(get_setting_val("usdt_charge_usdt", "0.05")) if charge_status else 0.0
        msg = (
            "💵 **USDT withdrawal amount লিখুন:**\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Available: **${usdt_balance:.4f} USDT**\n"
            f"💱 Rate: **৳{usdt_rate:.2f} = 1 USDT**\n"
            f"🔻 Minimum: **{min_limit} USDT**\n"
            f"🔺 Maximum: **{max_limit} USDT**\n"
            f"💳 Charge: **{charge_usdt:.4f} USDT**" if charge_status else
            "💵 **USDT withdrawal amount লিখুন:**\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Available: **${usdt_balance:.4f} USDT**\n"
            f"💱 Rate: **৳{usdt_rate:.2f} = 1 USDT**\n"
            f"🔻 Minimum: **{min_limit} USDT**\n"
            f"🔺 Maximum: **{max_limit} USDT**\n"
            "💳 Charge: **OFF**"
        )
    else:
        chg_bdt = float(get_setting_val(f"{method}_charge_bdt", "0.0"))
        chg_line = f"\n💳 **চার্জ:** `৳{chg_bdt:g}`" if chg_bdt > 0 else "\n💳 **চার্জ:** `ফ্রি (৳০)`"
        m_disp = f"📱 MOBILE RECHARGE ({context.user_data.get('wd_operator', '')})" if method == "recharge" else f"💳 {method.upper()}"
        num_label = "রিচার্জ SIM" if method == "recharge" else "নম্বর"
        msg = (
            f"💸 **উইথড্র — {m_disp}**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📞 **{num_label}:** `{number}`\n"
            f"💰 **ব্যালেন্স:** `৳{user_data['balance']:.2f}`\n"
            f"🔻 **সর্বনিম্ন:** `৳{min_limit:g}`  |  🔺 **সর্বোচ্চ:** `৳{max_limit:g}`"
            f"{chg_line}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💵 কত টাকা উইথড্র করতে চান? পরিমাণ লিখে পাঠান:"
        )

    await update.message.reply_text(msg, reply_markup=get_cancel_only_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    return STATE_WD_AMOUNT

async def handle_withdraw_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    amount_str = update.message.text.strip()

    if amount_str in ["❌ বাতিল", "❌ Cancel", "🏠 মূল মেনু", "🏠 Main Menu", "❌ বাতিল", "❌ Cancel", "🔙 মূল মেনু", "মূল মেনু", "🔙 Main Menu", "Main Menu"]:
        await update.message.reply_text(tr(user_id, "operation_cancelled"), reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    try:
        amount = float(amount_str)
    except ValueError:
        await update.message.reply_text(tr(user_id, "wd_invalid_amount_number"), reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_WD_AMOUNT

    user_data = get_user_data(user_id)
    method = context.user_data.get("wd_method")

    limit_method = "usdt" if method in ("usdt", "binance_uid") else method
    min_limit = float(get_setting_val(f"min_withdraw_{limit_method}", "50.0"))
    max_limit = float(get_setting_val(f"max_withdraw_{limit_method}", "5000.0"))

    if amount < min_limit:
        await update.message.reply_text(tr(user_id, "wd_min_limit_err", min_limit=min_limit), reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_WD_AMOUNT

    if amount > max_limit:
        await update.message.reply_text(tr(user_id, "wd_max_limit_err", max_limit=max_limit), reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_WD_AMOUNT

    number = context.user_data.get("wd_number")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    fee_usdt = 0.0
    usdt_rate = 0.0
    usdt_amount = None
    debit_amount_bdt = amount

    if method in ("usdt", "binance_uid"):
        usdt_rate = max(float(get_setting_val("usdt_rate_bdt", "120.0")), 0.000001)
        usdt_amount = amount
        charge_enabled = get_setting_val("usdt_charge_enabled", "ON") == "ON"
        fee_usdt = float(get_setting_val("usdt_charge_usdt", "0.05")) if charge_enabled else 0.0
        debit_amount_bdt = (usdt_amount + fee_usdt) * usdt_rate
        if debit_amount_bdt > float(user_data["balance"]):
            await update.message.reply_text(
                f"❌ ব্যালেন্স যথেষ্ট নয়। প্রয়োজন: ৳{debit_amount_bdt:.2f} (প্রায় ${debit_amount_bdt/usdt_rate:.4f} USDT)",
                reply_markup=get_cancel_keyboard(user_id)
            )
            return STATE_WD_AMOUNT
    elif amount > user_data["balance"]:
        await update.message.reply_text(tr(user_id, "wd_insufficient_bal"), reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_WD_AMOUNT

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (debit_amount_bdt, user_id))
        cursor.execute(
            """INSERT INTO withdrawals
               (user_id, method, number, amount, status, created_at, usdt_amount, usdt_fee, usdt_rate, currency, operator)
               VALUES (?, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, ?)""",
            (
                user_id, method, number, debit_amount_bdt, now,
                usdt_amount, fee_usdt, usdt_rate,
                "USDT" if method in ("usdt", "binance_uid") else "BDT",
                context.user_data.get("wd_operator", "") if method == "recharge" else ""
            )
        )
        wd_id = cursor.lastrowid
        conn.commit()

    if method in ("usdt", "binance_uid"):
        fee_text = f" (Charge: ${fee_usdt:.4f} USDT)" if fee_usdt > 0 else " (Charge: OFF)"
        shown_amount = usdt_amount
        shown_currency = "$"
    else:
        chg_bdt = float(get_setting_val(f"{method}_charge_bdt", "0.0"))
        if chg_bdt > 0:
            if amount <= chg_bdt:
                await update.message.reply_text(tr(user_id, "wd_usdt_fee_err"), reply_markup=get_cancel_only_keyboard(user_id))
                return STATE_WD_AMOUNT
            net_bdt = amount - chg_bdt
            fee_text = f" (Charge: ৳{chg_bdt:g} | Net: ৳{net_bdt:g})"
        else:
            fee_text = ""
        shown_amount = amount
        shown_currency = "৳"

    await update.message.reply_text(
        tr(user_id, "wd_success_msg", wd_id=wd_id, amount=shown_amount, fee_text=fee_text, method=("USDT (BEP20)" if method == "usdt" else "Binance UID" if method == "binance_uid" else f"MOBILE RECHARGE ({context.user_data.get('wd_operator', '')})" if method == "recharge" else method.upper()), number=number).replace("৳", shown_currency),
        reply_markup=get_main_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )

    custom_wd_chat = get_setting_val("wd_notify_chat", "").strip()
    if custom_wd_chat:
        admins = [int(custom_wd_chat) if custom_wd_chat.lstrip("-").isdigit() else custom_wd_chat]
    else:
        admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
        admins = [int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()]

    wd_op = context.user_data.get("wd_operator", "")
    wd_method_label = (
        "USDT (BEP20)" if method == "usdt"
        else "Binance UID" if method == "binance_uid"
        else (f"MOBILE RECHARGE ({wd_op})" if wd_op else "MOBILE RECHARGE") if method == "recharge"
        else method.upper()
    )
    admin_msg = (
        f"💸 <b>নতুন উইথড্র রিকোয়েস্ট! / New Withdraw Request!</b>\n\n"
        f"🆔 <b>উইথড্র আইডি:</b> #{wd_id}\n"
        f"👤 <b>ইউজার আইডি:</b> <code>{user_id}</code>\n"
        f"💵 <b>পরিমাণ:</b> " + (f"${usdt_amount:.4f} USDT (Debit: ৳{debit_amount_bdt:.2f})" if method in ("usdt", "binance_uid") else f"৳{amount:.2f}{fee_text}") + "\n"
        f"📱 <b>গেটওয়ে:</b> {wd_method_label} - <code>{number}</code>"
        + (f"\n📶 <b>অপারেটর:</b> {html.escape(wd_op)}\n\n⚠️ <b>bKash/Nagad দিয়ে এই SIM নম্বরে মোবাইল রিচার্জ করে তারপর Approve/Pay করুন।</b>" if method == "recharge" else "")
    )
    buttons = [
        [
            ikb_btn("✅ Approve", style="success", callback_data=f"adm_app_wd_{wd_id}"),
            ikb_btn("📸 Pay + Screenshot", style="primary", callback_data=f"adm_pay_ss_wd_{wd_id}")
        ],
        [ikb_btn("❌ Reject", style="danger", callback_data=f"adm_rej_wd_{wd_id}")]
    ]

    wd_log_amt = f"${usdt_amount:.4f} USDT" if method in ("usdt", "binance_uid") else f"৳{amount:.2f}"
    log_mid = await post_payout_log(context.bot, "pending", wd_id, user_id, method, number, wd_log_amt)
    if log_mid:
        with get_db() as conn:
            conn.execute("UPDATE withdrawals SET log_msg_id = ? WHERE id = ?", (log_mid, wd_id))
            conn.commit()

    for admin in admins:
        try:
            await context.bot.send_message(
                chat_id=admin,
                text=admin_msg,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to alert admin of withdraw: {e}")

    return ConversationHandler.END

# -----------------------------------------------------------------------------
# REFERRAL, SUPPORT, LANGUAGE
# -----------------------------------------------------------------------------

async def handle_referrals(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    user_data = get_user_data(user_id)
    if not user_data:
        register_user(update.effective_user)
        user_data = get_user_data(user_id)

    bot_username = (await context.bot.get_me()).username
    ref_link = f"https://t.me/{bot_username}?start={user_id}"
    ref_sys_on = get_setting_val("referral_system_active", "ON").strip().upper() == "ON"
    comm_mode = get_setting_val("ref_commission_mode", "percent").strip().lower()
    ref_fixed = get_setting_val("ref_fixed_amount", "5.0")
    ref_percent = get_setting_val("ref_bonus_percent", "10.0")

    custom_fixed = user_data["custom_ref_fixed"] if "custom_ref_fixed" in user_data.keys() else None
    if not ref_sys_on:
        rule_line = "⏸️ <b>রেফারেল কমিশন সাময়িকভাবে বন্ধ রয়েছে।</b> <i>(আপনার পুরোনো ব্যালেন্স ও ডাটা সম্পূর্ণ নিরাপদ আছে।)</i>"
    elif custom_fixed is not None:
        rule_line = f"আপনার রেফারকৃত কর্মী প্রতিটি কাজ সম্পন্ন ও এপ্রুভ করালে আপনি পাবেন সরাসরি <b>৳{float(custom_fixed):g}</b> করে বোনাস <i>(রিজেক্ট হলে কোনো বোনাস পাবেন না)</i>।"
    elif comm_mode == "fixed":
        rule_line = f"আপনার রেফারকৃত কর্মীর প্রতিটি Approved কাজে আপনি পাবেন সরাসরি <b>৳{float(ref_fixed):g}</b> করে ফিক্সড কমিশন <i>(রিজেক্ট হলে কোনো কমিশন পাবেন না)</i>।"
    else:
        rule_line = f"আপনার রেফারকৃত কর্মীর প্রতিটি Approved কাজে আপনি পাবেন <b>{ref_percent}%</b> সরাসরি কমিশন <i>(রিজেক্ট হলে কোনো কমিশন পাবেন না)</i>।"

    ref_text = (
        f"👥 <b>আপনার ব্যক্তিগত রেফারেল প্রোগ্রাম</b> 💎\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{rule_line}\n\n"
        f"🔗 <b>আপনার রেফারেল লিঙ্ক:</b>\n<code>{ref_link}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>রেফারেল ট্র্যাকার:</b>\n"
        f"• মোট আমন্ত্রিত কর্মী: <code>{user_data['ref_count']}</code> জন\n"
        f"• রেফারেল বোনাস থেকে আয়: <code>৳{user_data['ref_earnings']:.2f}</code>"
    )
    from urllib.parse import quote as _url_quote
    share_text = "💎 Join & earn money by submitting Gmail accounts! Start now:"
    share_url = f"https://t.me/share/url?url={_url_quote(ref_link, safe='')}&text={_url_quote(share_text, safe='')}"
    share_kb = InlineKeyboardMarkup([
        [ikb_btn("Share Referral Link", style="success", url=share_url)]
    ])
    await update.message.reply_text(ref_text, reply_markup=share_kb, parse_mode=ParseMode.HTML)


async def handle_video_tutorial(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    if get_setting_val("video_tutorial_active", "OFF") != "ON":
        await update.message.reply_text("❌ Video Tutorial বর্তমানে বন্ধ রয়েছে।", reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    val = get_setting_val("video_tutorial_value", "").strip()
    if not val:
        await update.message.reply_text("⚠️ এখনো কোনো টিউটোরিয়াল ভিডিও সেট করা হয়নি।", reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    if val.startswith("VIDEO_ID:"):
        file_id = val.replace("VIDEO_ID:", "", 1)
        try:
            await update.message.reply_video(
                video=file_id,
                caption="🎬 <b>কাজের ভিডিও টিউটোরিয়াল</b>\n\nভালোভাবে দেখে কাজ শুরু করুন।",
                parse_mode=ParseMode.HTML,
                reply_markup=get_main_keyboard(user_id)
            )
            return ConversationHandler.END
        except Exception as e:
            logger.warning(f"Failed to send tutorial video: {e}")

    await update.message.reply_text(
        f"🎬 <b>কাজের ভিডিও টিউটোরিয়াল:</b>\n\n🔗 {html.escape(val)}",
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_keyboard(user_id)
    )
    return ConversationHandler.END



async def handle_work_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if is_banned(user_id):
        await update.message.reply_text(tr(user_id, "banned_msg"))
        return ConversationHandler.END
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    if get_setting_val("work_rules_active", "ON") != "ON":
        await update.message.reply_text("❌ Work Rules বর্তমানে বন্ধ রয়েছে।", reply_markup=get_main_keyboard(user_id))
        return ConversationHandler.END

    rules_txt = get_setting_val("work_rules_text", "📖 কাজের নিয়মাবলি")
    await update.message.reply_text(
        rules_txt,
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_keyboard(user_id)
    )
    return ConversationHandler.END



def _build_wd_approval_info(wd):
    wd_id = wd["id"]
    method = wd["method"]
    if method in ("usdt", "binance_uid") and wd["usdt_amount"] is not None:
        approved_amount = wd["usdt_amount"]
        approved_text = f"${approved_amount:.4f} USDT"
        approval_msg = tr(wd["user_id"], "user_wd_approved", wd_id=wd_id, amount=approved_amount, number=wd["number"]).replace(f"৳{approved_amount:.2f}", approved_text)
    else:
        gross = float(wd["amount"])
        chg = float(get_setting_val(f"{method}_charge_bdt", "0.0"))
        net = max(0.0, gross - chg) if chg > 0 else gross
        approved_text = f"৳{net:g} (৳{gross:g} - ৳{chg:g} চার্জ)" if chg > 0 else f"৳{net:g}"
        if chg > 0:
            approval_msg = (
                f"✅ <b>আপনার উইথড্র রিকোয়েস্ট #{wd_id} সফলভাবে সম্পন্ন হয়েছে!</b>\n"
                f"💵 <b>৳{net:g}</b> আপনার <code>{wd['number']}</code> নম্বরে পাঠানো হয়েছে।\n"
                f"<i>(৳{gross:g} - ৳{chg:g} চার্জ = ৳{net:g})</i>"
            )
        else:
            approval_msg = tr(wd["user_id"], "user_wd_approved", wd_id=wd_id, amount=gross, number=wd["number"])
    return approved_text, approval_msg

async def process_admin_wd_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    wd_id = context.user_data.get("pay_ss_wd_id") or context.bot_data.pop(f"pay_ss_{user_id}", None)
    if not wd_id:
        await update.message.reply_text("❌ কোনো উইথড্র সিলেক্ট করা নেই।", reply_markup=get_admin_keyboard(user_id))
        return ConversationHandler.END

    if not update.message.photo:
        await update.message.reply_text(
            "❌ অনুগ্রহ করে পেমেন্টের <b>Photo (স্ক্রিনশট)</b> পাঠান (অথবা Cancel চাপুন)।",
            parse_mode=ParseMode.HTML,
            reply_markup=get_cancel_keyboard(user_id)
        )
        return STATE_ADMIN_WD_SCREENSHOT

    photo_id = update.message.photo[-1].file_id
    with get_db() as conn:
        wd = conn.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,)).fetchone()
        if not wd or wd["status"] != "Pending":
            await update.message.reply_text("❌ এই রিকোয়েস্টটি ইতিমধ্যেই প্রসেস হয়েছে।", reply_markup=get_admin_keyboard(user_id))
            clear_user_state(context)
            return ConversationHandler.END
        conn.execute("UPDATE withdrawals SET status = 'Approved' WHERE id = ?", (wd_id,))
        conn.commit()

    approved_text, approval_msg = _build_wd_approval_info(wd)

    try:
        await context.bot.send_photo(
            chat_id=wd["user_id"],
            photo=photo_id,
            caption=approval_msg,
            parse_mode=ParseMode.HTML
        )
    except Exception:
        try:
            await context.bot.send_message(chat_id=wd["user_id"], text=approval_msg, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.error(f"Failed to notify user of screenshot wd approval: {e}")

    reply_mid = wd["log_msg_id"] if "log_msg_id" in wd.keys() else None
    await post_payout_log(
        context.bot, "paid", wd_id, wd["user_id"], wd["method"], wd["number"],
        approved_text, reply_to_msg_id=reply_mid, photo_file_id=photo_id
    )

    await update.message.reply_text(
        f"✅ Withdraw #{wd_id} ({approved_text}) স্ক্রিনশটসহ এপ্রুভ ও চ্যানেলে রিপ্লাই করা হয়েছে!",
        reply_markup=get_admin_keyboard(user_id)
    )
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_video_tutorial(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    if update.message.video:
        fid = update.message.video.file_id
        set_setting_val("video_tutorial_value", f"VIDEO_ID:{fid}")
        set_setting_val("video_tutorial_active", "ON")
        await update.message.reply_text(
            "✅ <b>Video Tutorial সেট ও ON করা হয়েছে!</b>",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        clear_user_state(context)
        return ConversationHandler.END

    txt = (update.message.text or "").strip()
    if txt.lower() in ("off", "remove", "clear", "none"):
        set_setting_val("video_tutorial_active", "OFF")
        set_setting_val("video_tutorial_value", "")
        await update.message.reply_text(
            "🗑️ <b>Video Tutorial মুছে ও OFF করা হয়েছে।</b>",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        clear_user_state(context)
        return ConversationHandler.END

    if txt.startswith("http://") or txt.startswith("https://"):
        set_setting_val("video_tutorial_value", txt)
        set_setting_val("video_tutorial_active", "ON")
        await update.message.reply_text(
            "✅ <b>Video Tutorial লিংক সেট ও ON করা হয়েছে!</b>",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        clear_user_state(context)
        return ConversationHandler.END

    await update.message.reply_text(
        "❌ অনুগ্রহ করে সরাসরি একটি <b>Video</b> অথবা <b>http/https লিংক</b> পাঠান (অথবা বন্ধ করতে <code>off</code> লিখুন)।",
        parse_mode=ParseMode.HTML,
        reply_markup=get_cancel_keyboard(user_id)
    )
    return STATE_ADMIN_VIDEO_TUTORIAL

async def handle_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    support_handle = get_setting_val("support_handle", "https://t.me/TrustVaultMails_Owners")
    official_channel = get_setting_val("official_channel_link", "https://t.me/TrustVaultMailsOfficial")

    support_text = tr(user_id, "support_text")

    buttons = [
        [ikb_btn(tr(user_id, "btn_admin_support"), style="success", url=support_handle)],
        [ikb_btn(tr(user_id, "btn_official_channel"), url=official_channel)]
    ]

    await update.message.reply_text(
        support_text,
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.MARKDOWN
    )

async def handle_language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    is_joined, _ = await check_force_join(user_id, context)
    if not is_joined:
        await start_command(update, context)
        return ConversationHandler.END

    buttons = [
        [ikb_btn("🇧🇩 বাংলা", style="success", callback_data="lang_bn"),
         ikb_btn("🇺🇸 English", style="primary", callback_data="lang_en")]
    ]
    await update.message.reply_text(
        tr(user_id, "lang_select_prompt"),
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.MARKDOWN
    )

async def language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = query.from_user.id

    lang = "bn" if data == "lang_bn" else "en"
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET language = ? WHERE user_id = ?", (lang, user_id))
        conn.commit()

    msg = tr(lang, "lang_set_bn") if lang == "bn" else tr(lang, "lang_set_en")
    await query.message.reply_text(msg, reply_markup=get_main_keyboard(user_id, lang=lang), parse_mode=ParseMode.MARKDOWN)

# -----------------------------------------------------------------------------
# ADMIN PANEL HANDLERS
# -----------------------------------------------------------------------------

async def handle_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Pending'")
        pending_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Hold'")
        held_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM withdrawals WHERE status = 'Pending'")
        pending_wd = cursor.fetchone()[0]

    dash_msg = tr(
        user_id, "admin_dash_title",
        bot_name=get_setting_val("bot_display_name", "Gmail Work BD"),
        total_users=total_users,
        pending_tasks=pending_tasks,
        held_tasks=held_tasks,
        pending_wd=pending_wd
    )

    await update.message.reply_text(
        dash_msg,
        reply_markup=get_admin_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )


async def handle_admin_group_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "📋 <b>Tasks & Payouts</b>\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের অপশন থেকে নির্বাচন করুন:",
        reply_markup=get_admin_tasks_keyboard(update.effective_user.id),
        parse_mode=ParseMode.HTML
    )

async def handle_admin_group_rates(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "🏷️ <b>Prices & Passwords</b>\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের অপশন থেকে নির্বাচন করুন:",
        reply_markup=get_admin_rates_keyboard(update.effective_user.id),
        parse_mode=ParseMode.HTML
    )

async def handle_admin_group_users(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "👥 <b>Users & Broadcast</b>\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের অপশন থেকে নির্বাচন করুন:",
        reply_markup=get_admin_users_keyboard(update.effective_user.id),
        parse_mode=ParseMode.HTML
    )

async def handle_admin_group_sys(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    await update.message.reply_text(
        "⚙️ <b>Settings & Backup</b>\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের অপশন থেকে নির্বাচন করুন:",
        reply_markup=get_admin_sys_keyboard(update.effective_user.id),
        parse_mode=ParseMode.HTML
    )

async def admin_pending_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM task_submissions WHERE status = 'Pending' ORDER BY created_at DESC LIMIT 10")
        tasks = cursor.fetchall()
    if not tasks:
        await update.message.reply_text(tr(user_id, "admin_no_pending_tasks"), reply_markup=get_admin_keyboard(user_id))
        return
    msg = tr(user_id, "admin_pending_tasks_title")
    keyboard = []
    for task in tasks:
        msg += (
            f"🆔 #{task['submission_id']} | {task['task_type'].upper()}\n"
            f"👤 {html.escape(task['submitted_username'])} | ৳{task['reward_amount']:.2f}\n"
            f"📅 {task['created_at']}\n\n"
        )
        keyboard.append([
            ikb_btn(f"✅ App #{task['submission_id']}", callback_data=f"adm_app_sub_{task['submission_id']}"),
            ikb_btn(f"⏳ Hold", callback_data=f"adm_hold_sub_{task['submission_id']}"),
            ikb_btn(f"❌ Rej", callback_data=f"adm_rej_prompt_{task['submission_id']}")
        ])
    keyboard.append([ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")])
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

async def admin_held_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM task_submissions WHERE status = 'Hold' ORDER BY updated_at DESC LIMIT 15")
        tasks = cursor.fetchall()
    if not tasks:
        await update.message.reply_text(tr(user_id, "admin_no_held_tasks"), reply_markup=get_admin_keyboard(user_id))
        return
    msg = tr(user_id, "admin_held_tasks_title")
    keyboard = []
    for task in tasks:
        msg += (
            f"🆔 <b>Task #{task['submission_id']}</b> | 📱 {task['task_type'].upper()}\n"
            f"👤 <b>User ID:</b> <code>{task['user_id']}</code>\n"
            f"👤 <b>Submission:</b> <code>{html.escape(task['submitted_username'])}</code>\n"
        )
        if task['submitted_password'] and task['submitted_password'] != 'N/A':
            msg += f"🔑 <b>Pass:</b> <code>{html.escape(task['submitted_password'])}</code>\n"
        if task['secret_key_2fa'] and task['secret_key_2fa'] != 'N/A':
            msg += f"🔐 <b>2FA Key:</b> <code>{html.escape(task['secret_key_2fa'])}</code>\n"
        if task['cookies_data']:
            msg += f"🍪 <b>Data:</b> <code>{html.escape(task['cookies_data'][:40])}...</code>\n"
        msg += (
            f"💵 <b>Price:</b> ৳{task['reward_amount']:.2f}\n"
            f"📅 <b>Held At:</b> {task['updated_at']}\n━━━━━━━━━━━━━━━━━━\n"
        )
        keyboard.append([
            ikb_btn(f"✅ App #{task['submission_id']}", callback_data=f"adm_app_sub_{task['submission_id']}"),
            ikb_btn(f"❌ Rej #{task['submission_id']}", callback_data=f"adm_rej_prompt_{task['submission_id']}")
        ])
    keyboard.append([ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")])
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

# --- BULK APPROVE & BULK REJECT ---
async def admin_bulk_approve_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    await update.message.reply_text(
        tr(user_id, "admin_bulk_app_prompt"),
        reply_markup=get_cancel_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_ADMIN_BULK_APPROVE

async def admin_bulk_reject_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    await update.message.reply_text(
        tr(user_id, "admin_bulk_rej_prompt"),
        reply_markup=get_cancel_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_ADMIN_BULK_REJECT

async def process_bulk_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    raw_text = update.message.text.strip()
    if is_menu_or_admin_button(raw_text):
        clear_user_state(context)
        return ConversationHandler.END

    items = [x.strip() for x in re.split(r'[\n,\s]+', raw_text) if x.strip()]
    cleaned_items = list(dict.fromkeys(items))

    if not cleaned_items:
        await update.message.reply_text("❌ কোনো ভ্যালিড ডাটা পাওয়া যায়নি।", reply_markup=get_admin_keyboard(user_id))
        return ConversationHandler.END

    approved_count = 0
    matched_count = 0
    synced_ids = []
    unmatched_list = []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for item in cleaned_items:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM task_submissions WHERE LOWER(submitted_username) = LOWER(?) AND status IN ('Pending', 'Hold')",
                (item,)
            )
            subs = cursor.fetchall()
            
            if not subs:
                unmatched_list.append(item)
                continue

            matched_count += len(subs)

            for sub in subs:
                sub_id = sub["submission_id"]
                sub_user_id = sub["user_id"]
                reward = sub["reward_amount"]

                cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (reward, sub_user_id))
                cursor.execute("UPDATE task_submissions SET status = 'Approved', updated_at = ? WHERE submission_id = ?", (now, sub_id))

                # Duplicate-Safe Lifetime Referral Commission logic
                referrer_id, commission_bonus = award_referral_commission(cursor, sub_id, sub_user_id, float(reward), now)
                if referrer_id and commission_bonus > 0:
                    try:
                        await context.bot.send_message(
                            chat_id=referrer_id,
                            text=tr(referrer_id, "user_ref_commission", bonus=commission_bonus),
                            parse_mode=ParseMode.HTML
                        )
                    except Exception as e:
                        logger.error(f"Failed to notify referrer {referrer_id}: {e}")
                    _ref_u = get_user_data(referrer_id)
                    _wrk_u = get_user_data(sub_user_id)
                    _ref_lbl = f"@{_ref_u['username']}" if (_ref_u and _ref_u['username']) else (html.escape(_ref_u['full_name']) if _ref_u else str(referrer_id))
                    _wrk_lbl = f"@{_wrk_u['username']}" if (_wrk_u and _wrk_u['username']) else (html.escape(_wrk_u['full_name']) if _wrk_u else str(sub_user_id))
                    await send_ref_notify_group(
                        context,
                        f"💰 <b>রেফারেল কমিশন যুক্ত হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🤝 <b>রেফারার:</b> {html.escape(_ref_lbl)} (<code>{referrer_id}</code>)\n"
                        f"👤 <b>ওয়ার্কার:</b> {html.escape(_wrk_lbl)} (<code>{sub_user_id}</code>)\n"
                        f"📝 <b>Task ID:</b> <code>#{sub_id}</code> | <b>কমিশন:</b> <code>+৳{commission_bonus:.2f}</code>"
                    )

                conn.commit()
                approved_count += 1
                synced_ids.append(sub_id)

                sub_username = html.escape(str(sub['submitted_username'] or '').strip())
                try:
                    await context.bot.send_message(
                        chat_id=sub_user_id,
                        text=tr(sub_user_id, "user_task_approved", task_display=sub["task_type"].upper(), username=sub_username, reward=reward),
                        parse_mode=ParseMode.HTML
                    )
                except Exception as e:
                    logger.error(f"Failed to notify user {sub_user_id}: {e}")

    report_msg = (
        f"✅ **বাল্ক এপ্রুভ সম্পন্ন রিপোর্ট:**\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• ইনপুট দেওয়া মোট আইটেম: `{len(cleaned_items)}` টি\n"
        f"• ডাটাবেজে ম্যাচ পাওয়া টাস্ক: `{matched_count}` টি\n"
        f"• সফলভাবে এপ্রুভ হয়েছে: `{approved_count}` টি\n"
    )
    if unmatched_list:
        report_msg += f"• **পেন্ডিং/হোল্ডে খুঁজে পাওয়া যায়নি ({len(unmatched_list)} টি):**\n`" + ", ".join(unmatched_list[:20]) + ("..." if len(unmatched_list)>20 else "") + "`"

    await sync_task_notify_status(context.bot, synced_ids)
    await update.message.reply_text(
        report_msg,
        reply_markup=get_admin_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    clear_user_state(context)
    return ConversationHandler.END

async def process_bulk_reject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    raw_text = update.message.text.strip()
    if is_menu_or_admin_button(raw_text):
        clear_user_state(context)
        return ConversationHandler.END

    items = [x.strip() for x in re.split(r'[\n,\s]+', raw_text) if x.strip()]
    cleaned_items = list(dict.fromkeys(items))

    if not cleaned_items:
        await update.message.reply_text("❌ কোনো ভ্যালিড ডাটা পাওয়া যায়নি।", reply_markup=get_admin_keyboard(user_id))
        return ConversationHandler.END

    rejected_count = 0
    matched_count = 0
    synced_ids = []
    unmatched_list = []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    reason = "আপনার Gmail অ্যাকাউন্ট লগইন করা সম্ভব হয়নি। তাই অ্যাকাউন্টটি রিজেক্ট করা হয়েছে।"

    for item in cleaned_items:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM task_submissions WHERE LOWER(submitted_username) = LOWER(?) AND status IN ('Pending', 'Hold')",
                (item,)
            )
            subs = cursor.fetchall()

            if not subs:
                unmatched_list.append(item)
                continue

            matched_count += len(subs)

            for sub in subs:
                sub_id = sub["submission_id"]
                sub_user_id = sub["user_id"]

                cursor.execute(
                    "UPDATE task_submissions SET status = 'Rejected', reject_reason = ?, updated_at = ? WHERE submission_id = ?",
                    (reason, now, sub_id)
                )
                conn.commit()
                rejected_count += 1
                synced_ids.append(sub_id)

                sub_username = html.escape(str(sub['submitted_username'] or '').strip())
                esc_reason = html.escape(reason)
                try:
                    await context.bot.send_message(
                        chat_id=sub_user_id,
                        text=tr(sub_user_id, "user_task_rejected", task_display=sub["task_type"].upper(), username=sub_username, reason=esc_reason),
                        parse_mode=ParseMode.HTML
                    )
                except Exception as e:
                    logger.error(f"Failed to notify user {sub_user_id}: {e}")

    report_msg = (
        f"❌ **বাল্ক রিজেক্ট সম্পন্ন রিপোর্ট:**\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• ইনপুট দেওয়া মোট আইটেম: `{len(cleaned_items)}` টি\n"
        f"• ডাটাবেজে ম্যাচ পাওয়া টাস্ক: `{matched_count}` টি\n"
        f"• সফলভাবে রিজেক্ট হয়েছে: `{rejected_count}` টি\n"
    )
    if unmatched_list:
        report_msg += f"• **পেন্ডিং/হোল্ডে খুঁজে পাওয়া যায়নি ({len(unmatched_list)} টি):**\n`" + ", ".join(unmatched_list[:20]) + ("..." if len(unmatched_list)>20 else "") + "`"

    await sync_task_notify_status(context.bot, synced_ids)
    await update.message.reply_text(
        report_msg,
        reply_markup=get_admin_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    clear_user_state(context)
    return ConversationHandler.END

# --- SPREADSHEET UI EXPORT ---
async def admin_excel_export_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    buttons = [
        [ikb_btn("Gmail (Download)", style="success", callback_data="adm_xlsx_gmail"),
         ikb_btn("Clear Gmail", style="danger", callback_data="adm_cls_gmail")],
        [ikb_btn("Fresh 2FA (Download)", style="primary", callback_data="adm_xlsx_new_gmail_2fa"),
         ikb_btn("Clear Fresh 2FA", style="danger", callback_data="adm_cls_new_gmail_2fa")],
        [ikb_btn("New Used (Download)", style="success", callback_data="adm_xlsx_new_used_gmail"),
         ikb_btn("Clear Used", style="danger", callback_data="adm_cls_new_used_gmail")],
        [ikb_btn("Old Gmail (Download)", style="primary", callback_data="adm_xlsx_old_gmail"),
         ikb_btn("Clear Old Gmail", style="danger", callback_data="adm_cls_old_gmail")],
        [ikb_btn("Old 2FA (Download)", style="success", callback_data="adm_xlsx_old_gmail_2fa"),
         ikb_btn("Clear Old 2FA", style="danger", callback_data="adm_cls_old_gmail_2fa")],
        [ikb_btn("All Tasks (Download)", style="primary", callback_data="adm_xlsx_all"),
         ikb_btn("Clear ALL Data", style="danger", callback_data="adm_cls_all")],
        [ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")]
    ]

    await update.message.reply_text(
        "📊 **এক্সেল শীট (.xlsx) ডাউনলোড এবং ক্লিয়ার কন্ট্রোল প্যানেল:**\n━━━━━━━━━━━━━━━━━━━━━━\n"
        "• **Download:** রিজেক্ট হওয়া কাজ বাদ দিয়ে শুধুমাত্র ভ্যালিড কাজের ফাইল ডাউনলোড করবে।\n"
        "• **Clear:** ডাটা আর্কাইভ করবে (রিসেট করবে) যাতে নতুন দিনের কাজ ফ্রেশভাবে ১ থেকে শুরু হয়।",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.MARKDOWN
    )

async def admin_excel_export_download_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    await query.answer()

    if not is_admin(user_id):
        return

    data = query.data.replace("adm_xlsx_", "")

    with get_db() as conn:
        cursor = conn.cursor()
        if data == "all":
            cursor.execute("SELECT * FROM task_submissions WHERE status != 'Rejected' AND is_archived = 0 ORDER BY submission_id DESC")
            task_label = "সকল টাস্ক (All Tasks)"
        else:
            cursor.execute("SELECT * FROM task_submissions WHERE task_type = ? AND status != 'Rejected' AND is_archived = 0 ORDER BY submission_id DESC", (data,))
            task_label = {
                "gmail": "New Fresh Gmail",
                "new_gmail_2fa": "Fresh Gmail 2FA",
                "new_used_gmail": "New Used Gmail",
            "new_gmail_2fa": "Fresh Gmail 2FA",
            "old_gmail_2fa": "Old Gmail 2FA",
                "old_gmail": "Old Gmail",
                "old_gmail_2fa": "Old Gmail 2FA",
            }.get(data, data.upper())

        tasks = cursor.fetchall()

        if data == "all":
            cursor.execute("SELECT COUNT(*), status FROM task_submissions WHERE status != 'Rejected' AND is_archived = 0 GROUP BY status")
        else:
            cursor.execute("SELECT COUNT(*), status FROM task_submissions WHERE task_type = ? AND status != 'Rejected' AND is_archived = 0 GROUP BY status", (data,))
        status_counts = dict(cursor.fetchall())

        if data == "all":
            cursor.execute("SELECT SUM(reward_amount) FROM task_submissions WHERE status != 'Rejected' AND is_archived = 0")
        else:
            cursor.execute("SELECT SUM(reward_amount) FROM task_submissions WHERE task_type = ? AND status != 'Rejected' AND is_archived = 0", (data,))
        total_amount = cursor.fetchone()[0] or 0.0

    pending = status_counts.get("Pending", 0)
    approved = status_counts.get("Approved", 0)
    hold = status_counts.get("Hold", 0)

    clear_btn_kb = InlineKeyboardMarkup([
        [ikb_btn(f"🗑️ {task_label} ডাটা ক্লিয়ার করুন (0)", callback_data=f"adm_cls_{data}")],
        [ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")]
    ])

    if HAS_OPENPYXL:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = task_label[:30]
        ws.views.sheetView[0].showGridLines = True

        ws.merge_cells('A1:J1')
        summary_cell = ws['A1']
        summary_cell.value = f"📊 {task_label.upper()} DASHBOARD | Pending: {pending} | Approved: {approved} | Hold: {hold} | Total Amount: ৳{total_amount:.2f}"
        summary_cell.font = Font(bold=True, size=11, color="FFFFFF")
        summary_cell.fill = PatternFill("solid", fgColor="1F4E78")
        summary_cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 25

        is_2fa_sheet = data in ("new_gmail_2fa", "old_gmail_2fa", "all")
        if is_2fa_sheet:
            headers = ["Task ID", "User ID", "Gmail", "Task Type", "Password", "2FA Secret Key", "Price (BDT)", "Status", "Submitted Time"]
        else:
            headers = ["Task ID", "User ID", "Gmail", "Task Type", "Password", "Price (BDT)", "Status", "Submitted Time"]
        ws.append([])
        ws.append(headers)
        ws.row_dimensions[3].height = 22

        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="2F5597")
        header_align = Alignment(horizontal="center", vertical="center")

        thin_border = Border(
            left=Side(style='thin', color='D9D9D9'),
            right=Side(style='thin', color='D9D9D9'),
            top=Side(style='thin', color='D9D9D9'),
            bottom=Side(style='thin', color='D9D9D9')
        )

        for col_idx, h in enumerate(headers, 1):
            cell = ws.cell(row=3, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align

        ws.freeze_panes = 'A4'

        fill_approved = PatternFill("solid", fgColor="E2EFDA")
        fill_pending = PatternFill("solid", fgColor="FFF2CC")
        fill_hold = PatternFill("solid", fgColor="FCE4D6")

        font_approved = Font(color="375623", bold=True)
        font_pending = Font(color="7F6000", bold=True)
        font_hold = Font(color="C65911", bold=True)

        for task in tasks:
            status = task["status"]

            if is_2fa_sheet:
                row_data = [
                    task["submission_id"],
                    task["user_id"],
                    task["submitted_username"],
                    task["task_type"].upper(),
                    task["submitted_password"] or "N/A",
                    task["secret_key_2fa"] or "N/A",
                    task["reward_amount"],
                    status,
                    task["created_at"]
                ]
                status_col = 8
            else:
                row_data = [
                    task["submission_id"],
                    task["user_id"],
                    task["submitted_username"],
                    task["task_type"].upper(),
                    task["submitted_password"] or "N/A",
                    task["reward_amount"],
                    status,
                    task["created_at"]
                ]
                status_col = 7
            ws.append(row_data)
            current_row = ws.max_row
            ws.row_dimensions[current_row].height = 19

            for col_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=current_row, column=col_idx)
                cell.border = thin_border
                cell.alignment = Alignment(horizontal="center", vertical="center")

            status_cell = ws.cell(row=current_row, column=status_col)
            if status == "Approved":
                status_cell.fill = fill_approved
                status_cell.font = font_approved
            elif status == "Pending":
                status_cell.fill = fill_pending
                status_cell.font = font_pending
            elif status == "Hold":
                status_cell.fill = fill_hold
                status_cell.font = font_hold

        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 40)

        bio = io.BytesIO()
        wb.save(bio)
        bio.seek(0)
        bio.name = f"{data}_valid_tasks_{datetime.date.today()}.xlsx"

        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=bio,
            caption=f"📊 **{task_label} Excel Report (Valid Tasks Only)**\n━━━━━━━━━━━━━━━━━━━━━━\n• **Total Valid Tasks:** {len(tasks)}\n• **Pending:** {pending}\n• **Approved:** {approved}\n• **Hold:** {hold}\n• **Total Amount:** ৳{total_amount:.2f}\n\n*(রিজেক্ট হওয়া কাজগুলো রিপোর্ট থেকে বাদ দেওয়া হয়েছে)*",
            reply_markup=clear_btn_kb,
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        buffer = io.StringIO()
        buffer.write("Task ID,User ID,Username,Task Type,Password,2FA Secret,Cookies,Price,Status,Submitted Time\n")
        for t in tasks:
            buffer.write(f"{t['submission_id']},{t['user_id']},{t['submitted_username']},{t['task_type']},{t['submitted_password']},{t['secret_key_2fa']},{t['cookies_data']},{t['reward_amount']},{t['status']},{t['created_at']}\n")
        
        file_bytes = buffer.getvalue().encode('utf-8')
        bio = io.BytesIO(file_bytes)
        bio.name = f"{data}_tasks.csv"
        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=bio,
            caption=f"📊 **{task_label} CSV Report**",
            reply_markup=clear_btn_kb
        )

# --- SOFT DELETE / ARCHIVING CLEAR CALLBACK ---
async def admin_excel_clear_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    await query.answer()

    if not is_admin(user_id):
        return

    data = query.data

    if data.startswith("adm_cls_conf_"):
        cat = data.replace("adm_cls_conf_", "")
        with get_db() as conn:
            cursor = conn.cursor()
            if cat == "all":
                cursor.execute("UPDATE task_submissions SET is_archived = 1 WHERE is_archived = 0")
                label = "সকল কাজের"
            else:
                cursor.execute("UPDATE task_submissions SET is_archived = 1 WHERE task_type = ? AND is_archived = 0", (cat,))
                label = {
                    "ig_2fa": "Instagram 2FA",
                    "ig_seed": "Instagram Seed",
                    "fb_2fa": "Facebook 2FA",
                    "fb_cookies": "Facebook Cookies",
                    "gmail": "Gmail",
            "new_used_gmail": "New Used Gmail",
            "new_gmail_2fa": "Fresh Gmail 2FA",
            "old_gmail_2fa": "Old Gmail 2FA",
            "old_gmail": "Old Gmail",
                "old_gmail": "Old Gmail"
                }.get(cat, cat.upper())
            conn.commit()

        await query.edit_message_text(
            f"✅ **{label} সমস্ত ডাটা সফলভাবে ক্লিয়ার (আর্কাইভ) করা হয়েছে!**\n\n"
            f"পূর্বে ডাউনলোডকৃত ডাটা নিরাপদ রয়েছে এবং নতুন জমার কাজ ১ থেকে গণনাকৃত হবে।",
            reply_markup=InlineKeyboardMarkup([[ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")]]),
            parse_mode=ParseMode.MARKDOWN
        )
        return

    if data.startswith("adm_cls_"):
        cat = data.replace("adm_cls_", "")
        label = {
            "ig_2fa": "Instagram 2FA",
            "ig_seed": "Instagram Seed",
            "fb_2fa": "Facebook 2FA",
            "fb_cookies": "Facebook Cookies",
            "gmail": "Gmail",
            "new_used_gmail": "New Used Gmail",
            "new_gmail_2fa": "Fresh Gmail 2FA",
            "old_gmail_2fa": "Old Gmail 2FA",
            "old_gmail": "Old Gmail",
                "old_gmail": "Old Gmail",
            "all": "সকল কাজের (ALL)"
        }.get(cat, cat.upper())

        buttons = [
            [ikb_btn("✅ হ্যাঁ, ক্লিয়ার করুন (Clear 0)", callback_data=f"adm_cls_conf_{cat}")],
            [ikb_btn("❌ বাতিল", style="danger", callback_data="adm_back_to_admin")]
        ]

        await query.edit_message_text(
            f"⚠️ **আপনি কি নিশ্চিত যে {label} এর জমার ডাটা ক্লিয়ার (আর্কাইভ) করতে চান?**\n\n"
            f"ডাটা ক্লিয়ার করলে ডাটাবেজে রেকর্ড সেইফ রেখে এক্সেল ফাইল রিসেট হয়ে যাবে।",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )

# --- USER MANAGEMENT & ADMIN CONTROL PANELS ---

# --- ADMIN REFERRAL SETTINGS, HISTORY & REPORT ---
def _build_ref_settings_view(user_id: int):
    sys_on = get_setting_val("referral_system_active", "ON").strip().upper()
    mode = get_setting_val("ref_commission_mode", "percent").strip().lower()
    fixed_amt = get_setting_val("ref_fixed_amount", "5.0")
    pct_val = get_setting_val("ref_bonus_percent", "10.0")
    with get_db() as conn:
        c = conn.cursor()
        c.execute("SELECT COUNT(*), COALESCE(SUM(commission_amount), 0.0) FROM referral_commissions WHERE status = 'Credited'")
        row = c.fetchone()
        total_tx = row[0] if row else 0
        total_comm = float(row[1]) if row else 0.0
        c.execute("SELECT COUNT(*) FROM users WHERE referred_by IS NOT NULL")
        total_refs = c.fetchone()[0]

    status_badge = "🟢 ON" if sys_on == "ON" else "🔴 OFF"
    mode_badge = "💵 Fixed Amount" if mode == "fixed" else "📊 Percentage (%)"
    active_rate_line = f"৳{float(fixed_amt):g} / approved task" if mode == "fixed" else f"{pct_val}% of task amount"
    msg = (
        f"👥 <b>Referral Settings & Analytics</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡ <b>Referral System:</b> {status_badge}\n"
        f"⚙️ <b>Active Mode:</b> {mode_badge}\n"
        f"💰 <b>Current Commission:</b> <code>{active_rate_line}</code>\n"
        f"💵 <b>Fixed Amount:</b> <code>৳{float(fixed_amt):g}</code>  |  📊 <b>Percent:</b> <code>{pct_val}%</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>মোট রেফারকৃত ইউজার:</b> {total_refs} জন\n"
        f"🧾 <b>মোট কমিশন লেনদেন:</b> {total_tx} টি (৳{total_comm:.2f})"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn(f"Referral System: {sys_on}", style=("success" if sys_on == "ON" else "danger"), callback_data="adm_ref_toggle")],
        [
            ikb_btn(("✓ " if mode == "fixed" else "") + "Fixed Mode (৳)", style=("success" if mode == "fixed" else "primary"), callback_data="adm_ref_mode_fixed"),
            ikb_btn(("✓ " if mode == "percent" else "") + "Percentage Mode (%)", style=("success" if mode == "percent" else "primary"), callback_data="adm_ref_mode_percent"),
        ],
        [
            ikb_btn(f"✏️ Fixed (৳{float(fixed_amt):g})", style="primary", callback_data="adm_edit_ref_fixed_amount"),
            ikb_btn(f"✏️ Percent ({pct_val}%)", style="primary", callback_data="adm_edit_ref_bonus_percent"),
        ],
        [
            ikb_btn("📜 Commission History", style="success", callback_data="adm_ref_history_0"),
            ikb_btn("📈 User-wise Report", style="primary", callback_data="adm_ref_report_0"),
        ],
        [ikb_btn("🎁 Custom User Bonus (৳)", style="primary", callback_data="adm_usr_set_ref")],
        [ikb_btn("🔔 Set Ref Notify Group", style="success", callback_data="adm_edit_ref_notify_chat")],
        [ikb_btn("↩️ Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ])
    return msg, kb

async def admin_referral_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    msg, kb = _build_ref_settings_view(user_id)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

def _build_ref_history_view(page: int = 0):
    per_page = 10
    offset = max(0, page) * per_page
    with get_db() as conn:
        c = conn.cursor()
        total = c.execute("SELECT COUNT(*) FROM referral_commissions").fetchone()[0]
        rows = c.execute(
            """
            SELECT rc.*, u1.username AS ref_uname, u2.username AS worker_uname
            FROM referral_commissions rc
            LEFT JOIN users u1 ON u1.user_id = rc.referrer_id
            LEFT JOIN users u2 ON u2.user_id = rc.referred_user_id
            ORDER BY rc.id DESC LIMIT ? OFFSET ?
            """,
            (per_page, offset)
        ).fetchall()
    if not rows:
        txt = "📜 <b>Commission History</b>\n━━━━━━━━━━━━━━━━━━━━━━\nএখনো কোনো রেফারেল কমিশন রেকর্ড নেই।"
    else:
        lines = []
        for r in rows:
            ru = f"@{r['ref_uname']}" if r["ref_uname"] else str(r["referrer_id"])
            wu = f"@{r['worker_uname']}" if r["worker_uname"] else str(r["referred_user_id"])
            m_lbl = "Fixed" if r["commission_mode"] == "fixed" else "Custom" if r["commission_mode"] == "custom_fixed" else f"{r['commission_rate']:g}%"
            lines.append(
                f"• <b>#{r['id']}</b> | Task #{r['submission_id']} | <b>+৳{r['commission_amount']:.2f}</b> ({m_lbl})\n"
                f"  👤 Ref: <code>{html.escape(ru)}</code> ← Worker: <code>{html.escape(wu)}</code>\n"
                f"  🕒 {r['created_at']}"
            )
        txt = f"📜 <b>Commission History</b> (Page {page + 1}) — মোট {total} টি\n━━━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines)
    nav = []
    if page > 0:
        nav.append(ikb_btn("⬅️ Prev", style="primary", callback_data=f"adm_ref_history_{page - 1}"))
    if offset + per_page < total:
        nav.append(ikb_btn("Next ➡️", style="primary", callback_data=f"adm_ref_history_{page + 1}"))
    btns = []
    if nav:
        btns.append(nav)
    btns.append([ikb_btn("↩️ Back to Referral Settings", style="danger", callback_data="adm_ref_home")])
    return txt, InlineKeyboardMarkup(btns)

def _build_ref_report_view(page: int = 0):
    per_page = 10
    offset = max(0, page) * per_page
    with get_db() as conn:
        c = conn.cursor()
        total = c.execute("SELECT COUNT(*) FROM users WHERE ref_count > 0 OR ref_earnings > 0").fetchone()[0]
        rows = c.execute(
            """
            SELECT u.user_id, u.username, u.full_name, u.ref_count, u.ref_earnings, u.custom_ref_fixed,
                   (SELECT COUNT(*) FROM referral_commissions rc WHERE rc.referrer_id = u.user_id) AS tx_cnt
            FROM users u
            WHERE u.ref_count > 0 OR u.ref_earnings > 0
            ORDER BY u.ref_earnings DESC, u.ref_count DESC
            LIMIT ? OFFSET ?
            """,
            (per_page, offset)
        ).fetchall()
    if not rows:
        txt = "📈 <b>User-wise Referral Report</b>\n━━━━━━━━━━━━━━━━━━━━━━\nএখনো কোনো রেফারার ডাটা পাওয়া যায়নি।"
    else:
        lines = []
        for idx, r in enumerate(rows, offset + 1):
            uname = f"@{r['username']}" if r["username"] else html.escape(r["full_name"] or "User")
            cust = f" | Custom: ৳{float(r['custom_ref_fixed']):g}" if r["custom_ref_fixed"] is not None else ""
            lines.append(
                f"{idx}. <b>{html.escape(uname)}</b> (<code>{r['user_id']}</code>)\n"
                f"   👥 Invited: <b>{r['ref_count']}</b> | ✅ Paid Tasks: <b>{r['tx_cnt']}</b> | 💰 Earned: <b>৳{r['ref_earnings']:.2f}</b>{cust}"
            )
        txt = f"📈 <b>User-wise Referral Report</b> (Page {page + 1}) — মোট {total} জন\n━━━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines)
    nav = []
    if page > 0:
        nav.append(ikb_btn("⬅️ Prev", style="primary", callback_data=f"adm_ref_report_{page - 1}"))
    if offset + per_page < total:
        nav.append(ikb_btn("Next ➡️", style="primary", callback_data=f"adm_ref_report_{page + 1}"))
    btns = [[ikb_btn("🔍 Search User Ref Report", style="success", callback_data="adm_ref_user_lookup")]]
    if nav:
        btns.append(nav)
    btns.append([ikb_btn("↩️ Back to Referral Settings", style="danger", callback_data="adm_ref_home")])
    return txt, InlineKeyboardMarkup(btns)

async def process_admin_ref_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END
    q = (update.message.text or "").strip().replace("@", "")
    if is_menu_or_admin_button(q):
        clear_user_state(context)
        return ConversationHandler.END
    with get_db() as conn:
        c = conn.cursor()
        if q.isdigit():
            u = c.execute("SELECT * FROM users WHERE user_id = ?", (int(q),)).fetchone()
        else:
            u = c.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (q,)).fetchone()
        if not u:
            await update.message.reply_text("❌ ইউজার পাওয়া যায়নি!", reply_markup=get_admin_users_keyboard(user_id))
            clear_user_state(context)
            return ConversationHandler.END
        tx_cnt, tx_sum = c.execute(
            "SELECT COUNT(*), COALESCE(SUM(commission_amount), 0.0) FROM referral_commissions WHERE referrer_id = ?",
            (u["user_id"],)
        ).fetchone()
        invited_rows = c.execute(
            "SELECT user_id, username, full_name FROM users WHERE referred_by = ? ORDER BY joined_at DESC LIMIT 10",
            (u["user_id"],)
        ).fetchall()
    inv_lines = "\n".join(
        f"• <code>{x['user_id']}</code> ({html.escape('@' + x['username'] if x['username'] else (x['full_name'] or 'User'))})"
        for x in invited_rows
    ) if invited_rows else "কেউ নেই"
    uname = f"@{u['username']}" if u["username"] else html.escape(u["full_name"] or "N/A")
    cust = f"৳{float(u['custom_ref_fixed']):g} (Custom Fixed)" if u["custom_ref_fixed"] is not None else "Global Default"
    msg = (
        f"📈 <b>User Referral Report</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 <b>User:</b> {html.escape(uname)} (<code>{u['user_id']}</code>)\n"
        f"🆔 <b>Ref Code:</b> <code>{html.escape(u['referral_code'] or '')}</code>\n"
        f"🎁 <b>Commission Rule:</b> {cust}\n"
        f"👥 <b>Total Invited:</b> {u['ref_count']} জন\n"
        f"✅ <b>Commission Transactions:</b> {tx_cnt} টি\n"
        f"💰 <b>Total Earned (DB / History):</b> ৳{u['ref_earnings']:.2f} / ৳{float(tx_sum):.2f}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>সাম্প্রতিক রেফারকৃত কর্মী:</b>\n{inv_lines}"
    )
    await update.message.reply_text(
        msg,
        reply_markup=InlineKeyboardMarkup([[ikb_btn("↩️ Back to Referral Settings", style="danger", callback_data="adm_ref_home")]]),
        parse_mode=ParseMode.HTML
    )
    clear_user_state(context)
    return ConversationHandler.END

async def admin_user_management(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    buttons = [
        [ikb_btn("Ban User", callback_data="adm_usr_ban"), ikb_btn("Unban User", callback_data="adm_usr_unban")],
        [ikb_btn("Add Balance", callback_data="adm_usr_add_bal"), ikb_btn("Deduct Balance", callback_data="adm_usr_sub_bal")],
        [ikb_btn("Reset All Balances", callback_data="adm_usr_reset_balances")],
        [ikb_btn("Custom Ref Bonus (৳)", style="primary", callback_data="adm_usr_set_ref"), ikb_btn("Banned List", callback_data="adm_usr_banned_list")],
        [ikb_btn("Search User Profile", style="success", callback_data="adm_usr_search")],
        [ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ]

    await update.message.reply_text(
        "👥 **ইউজার ম্যানেজমেন্ট প্যানেল (User Management):**\n━━━━━━━━━━━━━━━━━━━━━━\nনিচের অপশন থেকে নির্বাচন করুন:",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.MARKDOWN
    )

async def admin_control_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    force_join = get_setting_val("force_join_enabled", "OFF")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM sub_admins")
        sub_admins = cursor.fetchall()

    sub_list_str = "\n".join([f"• <code>{row['user_id']}</code>" for row in sub_admins]) if sub_admins else "কোনো সাব-এডমিন নেই।"

    buttons = [
        [ikb_btn(f"🔒 Force Join: {force_join}", style="primary", callback_data="adm_toggle_force_join_enabled"),
         ikb_btn("📢 Edit Force Channels", style="success", callback_data="adm_edit_force_channels_list")],
        [ikb_btn("➕ Add Sub-Admin", style="primary", callback_data="adm_add_subadmin"),
         ikb_btn("➖ Remove Sub-Admin", style="danger", callback_data="adm_rem_subadmin")],
        [ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ]

    await update.message.reply_text(
        f"👑 **এডমিন কন্ট্রোল প্যানেল (Admin Control):**\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👑 **Main Owner ID:** <code>{get_setting_val('admin_id')}</code>\n\n"
        f"👥 **Sub-Admins:**\n{sub_list_str}",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode=ParseMode.HTML
    )


def _build_old_categories_view(user_id: int):
    cats = get_old_categories()
    buttons = []
    lines_list = []
    for c in cats:
        r_norm = float(c["rate"])
        r_2fa = float(c["rate_2fa"]) if ("rate_2fa" in c.keys() and c["rate_2fa"] is not None) else 40.0
        lines_list.append(f"• <b>{html.escape(c['label'])}</b> — Normal: ৳{r_norm:g} | 2FA: ৳{r_2fa:g}")
        buttons.append([
            ikb_btn(f"✏️ {c['label']} Normal (৳{r_norm:g})", style="primary", callback_data=f"adm_oldcat_editnorm_{c['cat_key']}"),
            ikb_btn(f"🔐 2FA (৳{r_2fa:g})", style="success", callback_data=f"adm_oldcat_edit2fa_{c['cat_key']}"),
            ikb_btn("🗑️", style="danger", callback_data=f"adm_oldcat_del_{c['cat_key']}"),
        ])
    buttons.append([ikb_btn("➕ Add Old Category", style="success", callback_data="adm_oldcat_add")])
    buttons.append([ikb_btn("↩️ Back to Old Gmail", style="danger", callback_data="adm_hub_old")])
    lines = "\n".join(lines_list) if lines_list else "এখনো কোনো ক্যাটাগরি যোগ করা হয়নি।"
    txt = (
        f"♻️ <b>Old Gmail Categories & Rates ({len(cats)} টি)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n{lines}\n\n"
        f"প্রতিটি ক্যাটাগরির Normal ও 2FA রেট আলাদাভাবে পরিবর্তন করতে বাটনে চাপ দিন:"
    )
    return txt, InlineKeyboardMarkup(buttons)

async def admin_old_categories_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    txt, kb = _build_old_categories_view(user_id)
    await update.message.reply_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)


async def process_admin_old_cat_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END
    raw = (update.message.text or "").strip()
    if is_menu_or_admin_button(raw):
        clear_user_state(context)
        return ConversationHandler.END
    if "|" not in raw:
        await update.message.reply_text("❌ সঠিক ফরম্যাটে দিন: <code>2018 - 2024 Old | 35 | 40</code>", parse_mode=ParseMode.HTML)
        return STATE_ADMIN_OLD_CAT_ADD
    parts = [p.strip() for p in raw.split("|")]
    label = parts[0]
    try:
        rate = float(parts[1])
        rate_2fa = float(parts[2]) if len(parts) >= 3 else float(get_setting_val("old_2fa_price", "40.00"))
        if rate <= 0 or rate_2fa <= 0 or not label:
            raise ValueError
    except (ValueError, IndexError):
        await update.message.reply_text("❌ সঠিক নাম ও টাকা দিন (যেমন: <code>2018 - 2024 Old | 35 | 40</code>):", parse_mode=ParseMode.HTML)
        return STATE_ADMIN_OLD_CAT_ADD
    add_old_category(label, rate, rate_2fa)
    await update.message.reply_text(
        f"✅ নতুন ক্যাটাগরি যোগ হয়েছে: <b>{html.escape(label)}</b>\nNormal: ৳{rate:g} | 2FA: ৳{rate_2fa:g}",
        reply_markup=get_admin_rates_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    clear_user_state(context)
    return ConversationHandler.END


async def process_admin_old_cat_edit_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END
    raw = (update.message.text or "").strip()
    if is_menu_or_admin_button(raw):
        clear_user_state(context)
        return ConversationHandler.END
    try:
        new_rate = float(raw)
        if new_rate <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ সঠিক টাকার পরিমাণ দিন (যেমন: 35):", reply_markup=get_cancel_only_keyboard(user_id))
        return STATE_ADMIN_OLD_CAT_EDIT_RATE
    cat_key = context.user_data.get("edit_oldcat_key")
    field = context.user_data.get("edit_oldcat_field", "norm")
    update_old_category_rate(cat_key, field, new_rate)
    cat = get_old_category(cat_key)
    lbl = cat["label"] if cat else cat_key
    ftype = "2FA" if field == "2fa" else "Normal"
    await update.message.reply_text(
        f"✅ <b>{html.escape(lbl)}</b> ({ftype}) রেট আপডেট হয়েছে: <b>৳{new_rate:g}</b>",
        reply_markup=get_admin_rates_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    clear_user_state(context)
    return ConversationHandler.END

async def admin_search_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    context.user_data["admin_search"] = True
    await update.message.reply_text(tr(user_id, "admin_search_prompt_msg"), reply_markup=get_cancel_keyboard(user_id))
    return STATE_ADMIN_SEARCH_QUERY

async def admin_export_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    context.user_data["admin_export"] = True
    await update.message.reply_text(tr(user_id, "admin_export_prompt_msg"), reply_markup=get_cancel_keyboard(user_id))
    return STATE_ADMIN_EXPORT_USER


def _build_fresh_hub(user_id: int):
    p_single = get_setting_val("gmail_task_price", "22.00")
    p_2fa = get_setting_val("new_2fa_price", "25.00")
    pwd = get_setting_val("gmail_default_password", "aass1122")
    s_on = get_setting_val("gmail_task_active", "ON")
    b_on = get_setting_val("bulk_gmail_task_active", "ON")
    t_on = get_setting_val("new_gmail_2fa_active", "ON")
    msg = (
        f"✦ <b>New Fresh Gmail — কন্ট্রোল প্যানেল</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 Single/Bulk রেট: <code>৳{p_single}</code>\n"
        f"🔐 Fresh 2FA রেট: <code>৳{p_2fa}</code>\n"
        f"🔑 পাসওয়ার্ড: <code>{html.escape(pwd)}</code>\n"
        f"⚡ স্ট্যাটাস: Single: {s_on} | Bulk: {b_on} | 2FA: {t_on}"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn(f"✏️ Single/Bulk (৳{p_single})", style="primary", callback_data="adm_edit_gmail_task_price"),
         ikb_btn(f"🔐 2FA Rate (৳{p_2fa})", style="success", callback_data="adm_edit_new_2fa_price")],
        [ikb_btn("🔑 Fresh Password", style="primary", callback_data="adm_edit_gmail_default_password")],
        [ikb_btn(f"Single: {s_on}", style="success", callback_data="adm_toggle_gmail_task_active"),
         ikb_btn(f"Bulk: {b_on}", style="primary", callback_data="adm_toggle_bulk_gmail_task_active"),
         ikb_btn(f"2FA: {t_on}", style="success", callback_data="adm_toggle_new_gmail_2fa_active")],
        [ikb_btn("📊 Fresh Sheet", style="primary", callback_data="adm_xlsx_gmail"),
         ikb_btn("🗑️ Clear Fresh", style="danger", callback_data="adm_cls_gmail")],
        [ikb_btn("🔐 Fresh 2FA Sheet", style="success", callback_data="adm_xlsx_new_gmail_2fa"),
         ikb_btn("🗑️ Clear 2FA", style="danger", callback_data="adm_cls_new_gmail_2fa")],
        [ikb_btn("↩️ Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ])
    return msg, kb

def _build_used_hub(user_id: int):
    p_used = get_setting_val("new_used_gmail_price", "15.00")
    pwd = get_setting_val("new_used_gmail_password", "aass1122")
    u_on = get_setting_val("new_used_gmail_active", "ON")
    msg = (
        f"💠 <b>New Used Gmail — কন্ট্রোল প্যানেল</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 রেট: <code>৳{p_used}</code>\n"
        f"🔑 পাসওয়ার্ড: <code>{html.escape(pwd)}</code>\n"
        f"⚡ স্ট্যাটাস: {u_on}"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn(f"✏️ Edit Rate (৳{p_used})", style="primary", callback_data="adm_edit_new_used_gmail_price"),
         ikb_btn("🔑 Used Password", style="success", callback_data="adm_edit_new_used_gmail_password")],
        [ikb_btn(f"Status: {u_on}", style="primary", callback_data="adm_toggle_new_used_gmail_active")],
        [ikb_btn("📊 Download Sheet", style="success", callback_data="adm_xlsx_new_used_gmail"),
         ikb_btn("🗑️ Clear Sheet", style="danger", callback_data="adm_cls_new_used_gmail")],
        [ikb_btn("↩️ Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ])
    return msg, kb

def _build_old_hub(user_id: int):
    pwd = get_setting_val("old_gmail_default_password", "oldpass123")
    rec = get_setting_val("old_gmail_recovery_email", "") or "(Not Set)"
    p_2fa = get_setting_val("old_2fa_price", "40.00")
    o_on = get_setting_val("old_gmail_task_active", "ON")
    t_on = get_setting_val("old_gmail_2fa_active", "ON")
    cats = get_old_categories()
    msg = (
        f"♻️ <b>Old Gmail — কন্ট্রোল প্যানেল</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📂 মোট ক্যাটাগরি: <b>{len(cats)} টি</b>\n"
        f"🔑 পাসওয়ার্ড: <code>{html.escape(pwd)}</code>\n"
        f"💌 রিকভারি (Normal): <code>{html.escape(rec)}</code>\n"
        f"🔐 ডিফল্ট Old 2FA রেট: <code>৳{p_2fa}</code>\n"
        f"⚡ স্ট্যাটাস: Old: {o_on} | Old 2FA: {t_on}"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn("♻️ Categories & Rates (2FA / Normal)", style="success", callback_data="adm_old_cats_inline")],
        [ikb_btn("🔑 Old Password", style="primary", callback_data="adm_edit_old_gmail_default_password"),
         ikb_btn("💌 Old Recovery", style="primary", callback_data="adm_edit_old_gmail_recovery_email")],
        [ikb_btn(f"Old Gmail: {o_on}", style="success", callback_data="adm_toggle_old_gmail_task_active"),
         ikb_btn(f"Old 2FA: {t_on}", style="primary", callback_data="adm_toggle_old_gmail_2fa_active")],
        [ikb_btn("📊 Old Sheet", style="primary", callback_data="adm_xlsx_old_gmail"),
         ikb_btn("🗑️ Clear Old", style="danger", callback_data="adm_cls_old_gmail")],
        [ikb_btn("🔐 Old 2FA Sheet", style="success", callback_data="adm_xlsx_old_gmail_2fa"),
         ikb_btn("🗑️ Clear Old 2FA", style="danger", callback_data="adm_cls_old_gmail_2fa")],
        [ikb_btn("↩️ Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ])
    return msg, kb

async def admin_hub_fresh_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    msg, kb = _build_fresh_hub(update.effective_user.id)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def admin_hub_used_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    msg, kb = _build_used_hub(update.effective_user.id)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def admin_hub_old_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    msg, kb = _build_old_hub(update.effective_user.id)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def admin_password_manager(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    gmail_pass = get_setting_val("gmail_default_password", "aass1122")
    used_pass = get_setting_val("new_used_gmail_password", "aass1122")
    old_pass = get_setting_val("old_gmail_default_password", "oldpass123")
    old_rec = get_setting_val("old_gmail_recovery_email", "") or "(Not Set)"
    msg = tr(user_id, "admin_pwd_mgr_title", gmail_pass=gmail_pass, used_pass=used_pass, old_pass=old_pass, old_rec=old_rec)
    keyboard = [
        [ikb_btn("New Fresh Gmail Pass", style="primary", callback_data="adm_edit_gmail_default_password"),
         ikb_btn("New Used Gmail Pass", style="success", callback_data="adm_edit_new_used_gmail_password")],
        [ikb_btn("Old Gmail Pass", style="primary", callback_data="adm_edit_old_gmail_default_password"),
         ikb_btn("Old Gmail Recovery", style="danger", callback_data="adm_edit_old_gmail_recovery_email")],
        [ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")]
    ]
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

async def admin_price_manager(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    gmail = get_setting_val("gmail_task_price", "22.00")
    used_gmail = get_setting_val("new_used_gmail_price", "15.00")
    new_2fa = get_setting_val("new_2fa_price", "25.00")
    old_2fa = get_setting_val("old_2fa_price", "40.00")
    ref_bonus = get_setting_val("ref_bonus_percent", "10.0")

    msg = tr(
        user_id, "admin_price_mgr_title",
        gmail=gmail, used_gmail=used_gmail, new_2fa=new_2fa, old_2fa=old_2fa, ref_bonus=ref_bonus
    )
    keyboard = [
        [ikb_btn(f"New Fresh Gmail (৳{gmail})", style="primary", callback_data="adm_edit_gmail_task_price"),
         ikb_btn(f"New Used Gmail (৳{used_gmail})", style="success", callback_data="adm_edit_new_used_gmail_price")],
        [ikb_btn(f"Fresh 2FA (৳{new_2fa})", style="primary", callback_data="adm_edit_new_2fa_price"),
         ikb_btn(f"Old 2FA (৳{old_2fa})", style="danger", callback_data="adm_edit_old_2fa_price")],
        [ikb_btn(f"Ref Bonus ({ref_bonus}%)", style="primary", callback_data="adm_edit_ref_bonus_percent")],
        [ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")]
    ]
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

async def admin_withdraw_requests(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM withdrawals WHERE status = 'Pending' ORDER BY created_at DESC LIMIT 10")
        wds = cursor.fetchall()
    if not wds:
        await update.message.reply_text(tr(user_id, "admin_no_pending_wds"), reply_markup=get_admin_keyboard(user_id))
        return
    msg = tr(user_id, "admin_pending_wds_title")
    keyboard = []
    for wd in wds:
        m_show = wd['method'].upper()
        if wd['method'] == 'recharge' and 'operator' in wd.keys() and wd['operator']:
            m_show = f"RECHARGE ({wd['operator']})"
        msg += f"🆔 #{wd['id']} | {m_show} | ৳{wd['amount']:.2f} | <code>{wd['number']}</code>\n"
        keyboard.append([
            ikb_btn(f"✅ App #{wd['id']}", style="success", callback_data=f"adm_app_wd_{wd['id']}"),
            ikb_btn(f"📸 SS #{wd['id']}", style="primary", callback_data=f"adm_pay_ss_wd_{wd['id']}"),
            ikb_btn(f"❌ Rej #{wd['id']}", style="danger", callback_data=f"adm_rej_wd_{wd['id']}")
        ])
    keyboard.append([ikb_btn(tr(user_id, "btn_admin_menu"), style="danger", callback_data="adm_back_to_admin")])
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

def _build_sys_main_menu(user_id: int):
    msg = (
        f"⚙️ <b>System Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"সব সেটিংস সুন্দরভাবে ভাগ করা আছে—যেকোনো একটি বাটনে চাপ দিন:"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn("💸 Withdraw Settings", style="success", callback_data="adm_sys_wd"),
         ikb_btn("📢 Channels & Force Join", style="primary", callback_data="adm_sys_fj")],
        [ikb_btn("🔔 Notify & Backup Chats", style="primary", callback_data="adm_sys_notify"),
         ikb_btn("🎨 Branding, Rules & Video", style="success", callback_data="adm_sys_brand")],
        [ikb_btn("🛠️ Maintenance & Ref Bonus", style="primary", callback_data="adm_sys_maint")],
        [ikb_btn("↩️ Admin Menu", style="danger", callback_data="adm_back_to_admin")]
    ])
    return msg, kb

def _build_sys_wd_menu():
    bk = get_setting_val("wd_bkash_active", "ON")
    ng = get_setting_val("wd_nagad_active", "ON")
    us = get_setting_val("wd_usdt_active", "ON")
    rc = get_setting_val("wd_recharge_active", "OFF")
    msg = (
        f"💸 <b>Withdraw Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        f"• 💳 Bkash: <b>{bk}</b> | 💳 Nagad: <b>{ng}</b> | 💎 USDT/Binance: <b>{us}</b>\n"
        f"• 📱 Mobile Recharge: <b>{rc}</b>\n\n"
        f"যেকোনো মেথডে ক্লিক করে তার Limit, Charge ও ON/OFF সেট করুন:"
    )
    kb = InlineKeyboardMarkup([
        [ikb_btn(f"💳 Bkash ({bk})", style="primary", callback_data="adm_wd_cfg_bkash"),
         ikb_btn(f"💳 Nagad ({ng})", style="success", callback_data="adm_wd_cfg_nagad")],
        [ikb_btn(f"💎 USDT & Binance ({us})", style="primary", callback_data="adm_wd_cfg_usdt")],
        [ikb_btn(f"📱 Mobile Recharge ({rc})", style="success", callback_data="adm_wd_cfg_recharge")],
        [ikb_btn("↩️ Back to Settings", style="danger", callback_data="adm_sys_home")]
    ])
    return msg, kb

def _build_sys_wd_method_menu(method: str):
    if method == "bkash":
        on = get_setting_val("wd_bkash_active", "ON")
        mn, mx = get_setting_val("min_withdraw_bkash", "50.0"), get_setting_val("max_withdraw_bkash", "5000.0")
        ch = get_setting_val("bkash_charge_bdt", "0.0")
        msg = f"💳 <b>Bkash Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\nস্ট্যাটাস: <b>{on}</b>\nলিমিট: ৳{mn} – ৳{mx}\nচার্জ: ৳{ch}"
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"Status: {on}", style="success", callback_data="adm_toggle_wd_bkash_active"),
             ikb_btn("✏️ Min/Max", style="primary", callback_data="adm_edit_bkash_limits")],
            [ikb_btn(f"💸 Charge: ৳{ch}", style="primary", callback_data="adm_edit_bkash_charge_bdt")],
            [ikb_btn("↩️ Back to Withdraw", style="danger", callback_data="adm_sys_wd")]
        ])
    elif method == "nagad":
        on = get_setting_val("wd_nagad_active", "ON")
        mn, mx = get_setting_val("min_withdraw_nagad", "50.0"), get_setting_val("max_withdraw_nagad", "5000.0")
        ch = get_setting_val("nagad_charge_bdt", "0.0")
        msg = f"💳 <b>Nagad Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\nস্ট্যাটাস: <b>{on}</b>\nলিমিট: ৳{mn} – ৳{mx}\nচার্জ: ৳{ch}"
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"Status: {on}", style="success", callback_data="adm_toggle_wd_nagad_active"),
             ikb_btn("✏️ Min/Max", style="primary", callback_data="adm_edit_nagad_limits")],
            [ikb_btn(f"💸 Charge: ৳{ch}", style="primary", callback_data="adm_edit_nagad_charge_bdt")],
            [ikb_btn("↩️ Back to Withdraw", style="danger", callback_data="adm_sys_wd")]
        ])
    elif method == "recharge":
        on = get_setting_val("wd_recharge_active", "OFF")
        mn, mx = get_setting_val("min_withdraw_recharge", "20.0"), get_setting_val("max_withdraw_recharge", "1000.0")
        ch = get_setting_val("recharge_charge_bdt", "0.0")
        sims = get_setting_val("recharge_supported_sims", "Grameenphone, Robi, Banglalink, Teletalk, Skitto, Cirkle, Ryze")
        msg = (
            f"📱 <b>Mobile Recharge Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            f"স্ট্যাটাস: <b>{on}</b>\nলিমিট: ৳{mn} – ৳{mx}\nচার্জ: ৳{ch}\n"
            f"📶 সাপোর্টেড SIM: <b>{html.escape(sims)}</b>\n\n"
            f"ইউজার তার SIM নম্বর দিবে — আপনি bKash/Nagad দিয়ে সেই নম্বরে রিচার্জ করে পেমেন্ট করবেন।"
        )
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"Status: {on}", style="success", callback_data="adm_toggle_wd_recharge_active"),
             ikb_btn("✏️ Min/Max", style="primary", callback_data="adm_edit_recharge_limits")],
            [ikb_btn(f"💸 Charge: ৳{ch}", style="primary", callback_data="adm_edit_recharge_charge_bdt")],
            [ikb_btn("📶 Supported SIMs এডিট", style="success", callback_data="adm_edit_recharge_supported_sims")],
            [ikb_btn("↩️ Back to Withdraw", style="danger", callback_data="adm_sys_wd")]
        ])
    else:
        on = get_setting_val("wd_usdt_active", "ON")
        mn, mx = get_setting_val("min_withdraw_usdt", "0.25"), get_setting_val("max_withdraw_usdt", "100.0")
        rt = get_setting_val("usdt_rate_bdt", "120.0")
        ch_on = get_setting_val("usdt_charge_enabled", "ON")
        ch = get_setting_val("usdt_charge_usdt", "0.05")
        msg = f"💎 <b>USDT & Binance Settings</b>\n━━━━━━━━━━━━━━━━━━━━━━\nস্ট্যাটাস: <b>{on}</b>\nলিমিট: ${mn} – ${mx}\nরেট: ৳{rt}/USDT\nচার্জ: {ch_on} (${ch})"
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"Status: {on}", style="success", callback_data="adm_toggle_wd_usdt_active"),
             ikb_btn("✏️ Min/Max", style="primary", callback_data="adm_edit_usdt_limits")],
            [ikb_btn(f"💱 Rate: ৳{rt}", style="primary", callback_data="adm_edit_usdt_rate_bdt"),
             ikb_btn(f"💳 Charge: {ch_on}", style="success", callback_data="adm_toggle_usdt_charge_enabled")],
            [ikb_btn(f"✏️ Charge (${ch})", style="primary", callback_data="adm_edit_usdt_charge_usdt")],
            [ikb_btn("↩️ Back to Withdraw", style="danger", callback_data="adm_sys_wd")]
        ])
    return msg, kb

async def admin_system_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    msg, kb = _build_sys_main_menu(user_id)
    await update.message.reply_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)

async def admin_live_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Pending'")
        pending_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Hold'")
        held_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Approved'")
        approved_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM task_submissions WHERE status = 'Rejected'")
        rejected_tasks = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM withdrawals WHERE status = 'Pending'")
        pending_wd = cursor.fetchone()[0]
        cursor.execute("SELECT SUM(balance) FROM users")
        total_balance = cursor.fetchone()[0] or 0.0

    msg = tr(
        user_id, "admin_live_stats_title",
        total_users=total_users,
        pending_tasks=pending_tasks,
        held_tasks=held_tasks,
        approved_tasks=approved_tasks,
        rejected_tasks=rejected_tasks,
        pending_wd=pending_wd,
        total_balance=total_balance
    )
    await update.message.reply_text(msg, reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)


async def admin_backup_db(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return

    if not os.path.exists(DB_FILE):
        await update.message.reply_text("❌ ডাটাবেস ফাইল পাওয়া যায়নি।", reply_markup=get_admin_keyboard(user_id))
        return

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_path = f"backup_{ts}.db"
    try:
        src_conn = sqlite3.connect(DB_FILE, timeout=30.0)
        dst_conn = sqlite3.connect(tmp_path)
        with dst_conn:
            src_conn.backup(dst_conn)
        dst_conn.close()
        src_conn.close()

        with get_db() as conn:
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM users")
            u_cnt = c.fetchone()[0]
            c.execute("SELECT COUNT(*) FROM task_submissions")
            t_cnt = c.fetchone()[0]

        with open(tmp_path, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename=tmp_path,
                caption=(
                    f"💾 <b>Database Backup Complete</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👥 <b>Total Users:</b> {u_cnt}\n"
                    f"📧 <b>Total Tasks:</b> {t_cnt}\n"
                    f"🕒 <b>Time:</b> {ts}"
                ),
                parse_mode=ParseMode.HTML,
                reply_markup=get_admin_keyboard(user_id)
            )
    except Exception as e:
        logger.error(f"Database backup failed: {e}")
        await update.message.reply_text(f"❌ ব্যাকআপ নিতে সমস্যা হয়েছে: {e}", reply_markup=get_admin_keyboard(user_id))
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass



async def process_admin_welcome_banner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    if update.message.photo:
        file_id = update.message.photo[-1].file_id
        set_setting_val("welcome_banner_file_id", file_id)
        await update.message.reply_text(
            "✅ <b>Welcome Banner সফলভাবে সেট হয়েছে!</b>\nএখন /start দিলে ওয়েলকাম মেসেজের সাথে এই ব্যানার দেখাবে।",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        clear_user_state(context)
        return ConversationHandler.END

    txt = (update.message.text or "").strip().lower()
    if txt in ("off", "remove", "clear", "none", "delete"):
        set_setting_val("welcome_banner_file_id", "")
        await update.message.reply_text(
            "🗑️ <b>Welcome Banner মুছে ফেলা হয়েছে।</b>",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        clear_user_state(context)
        return ConversationHandler.END

    await update.message.reply_text(
        "❌ অনুগ্রহ করে একটি <b>Photo (ছবি)</b> পাঠান অথবা মুছতে <code>off</code> লিখুন।",
        reply_markup=get_cancel_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_ADMIN_WELCOME_BANNER

async def admin_restore_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END
    await update.message.reply_text(
        "📥 <b>Restore Database</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
        "আপনার ব্যাকআপ <code>.db</code> ফাইলটি এখানে Document হিসেবে পাঠান।\n"
        "⚠️ এটি বর্তমান ডাটাবেসকে ব্যাকআপের ডাটা দিয়ে প্রতিস্থাপন করবে।",
        reply_markup=get_cancel_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )
    return STATE_ADMIN_RESTORE_DB


async def process_admin_restore_db(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    if not update.message.document:
        await update.message.reply_text(
            "❌ অনুগ্রহ করে একটি <code>.db</code> ব্যাকআপ ফাইল পাঠান (অথবা Cancel চাপুন)।",
            reply_markup=get_cancel_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_RESTORE_DB

    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".db"):
        await update.message.reply_text(
            "❌ শুধু <code>.db</code> ফরম্যাটের ব্যাকআপ ফাইল গ্রহণযোগ্য।",
            reply_markup=get_cancel_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_RESTORE_DB

    tmp_restore = f"restore_tmp_{int(time.time())}.db"
    try:
        tg_file = await doc.get_file()
        await tg_file.download_to_drive(tmp_restore)

        # Validate SQLite integrity and required tables
        test_conn = sqlite3.connect(tmp_restore)
        cur = test_conn.cursor()
        cur.execute("PRAGMA integrity_check")
        chk = cur.fetchone()
        if not chk or chk[0].lower() != "ok":
            test_conn.close()
            raise ValueError("Invalid or corrupted SQLite database file.")
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('users', 'task_submissions')")
        tables = {r[0] for r in cur.fetchall()}
        if not {"users", "task_submissions"}.issubset(tables):
            test_conn.close()
            raise ValueError("Missing required bot tables in backup file.")

        cur.execute("SELECT COUNT(*) FROM users")
        u_cnt = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM task_submissions")
        t_cnt = cur.fetchone()[0]

        # Restore into active DB_FILE safely
        dst_conn = sqlite3.connect(DB_FILE, timeout=30.0)
        with dst_conn:
            test_conn.backup(dst_conn)
        dst_conn.close()
        test_conn.close()

        _db_pool.reload_pool()
        init_db()

        await update.message.reply_text(
            f"✅ <b>Database Restored Successfully!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👥 <b>Restored Users:</b> {u_cnt}\n"
            f"📧 <b>Restored Tasks:</b> {t_cnt}",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        logger.error(f"Database restore failed: {e}")
        await update.message.reply_text(
            f"❌ রিস্টোর করা যায়নি: {html.escape(str(e))}",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    finally:
        if os.path.exists(tmp_restore):
            try:
                os.remove(tmp_restore)
            except Exception:
                pass

    clear_user_state(context)
    return ConversationHandler.END


async def auto_backup_loop(app: Application):
    """Automatically send a safe DB backup to the primary owner every 6 hours."""
    await asyncio.sleep(60)
    while True:
        try:
            custom_bak_chat = get_setting_val("backup_notify_chat", "").strip()
            if custom_bak_chat:
                owner_id = int(custom_bak_chat) if custom_bak_chat.lstrip("-").isdigit() else custom_bak_chat
            else:
                admin_id_setting = ADMIN_ID or get_setting_val("admin_id", "")
                owner_id = next((int(x.strip()) for x in admin_id_setting.split(",") if x.strip().isdigit()), None)
            if owner_id and os.path.exists(DB_FILE):
                with get_db() as conn:
                    c = conn.cursor()
                    c.execute("SELECT COUNT(*) FROM users")
                    u_cnt = c.fetchone()[0]
                if u_cnt > 0:
                    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                    tmp_path = f"auto_backup_{ts}.db"
                    try:
                        src_conn = sqlite3.connect(DB_FILE, timeout=30.0)
                        dst_conn = sqlite3.connect(tmp_path)
                        with dst_conn:
                            src_conn.backup(dst_conn)
                        dst_conn.close()
                        src_conn.close()
                        with open(tmp_path, "rb") as f:
                            await app.bot.send_document(
                                chat_id=owner_id,
                                document=f,
                                filename=tmp_path,
                                caption=f"🔄 <b>Auto Backup</b> ({u_cnt} users) — {ts}",
                                parse_mode=ParseMode.HTML
                            )
                    finally:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
        except Exception as e:
            logger.error(f"Auto backup loop error: {e}")
        await asyncio.sleep(1800)


async def _on_startup(app: Application):
    asyncio.create_task(auto_backup_loop(app))

async def admin_broadcast_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return
    context.user_data["admin_broadcast"] = True
    await update.message.reply_text(
        tr(user_id, "admin_broadcast_prompt_msg"),
        reply_markup=get_cancel_keyboard(user_id),
        parse_mode=ParseMode.MARKDOWN
    )
    return STATE_ADMIN_BROADCAST

# -----------------------------------------------------------------------------
# ADMIN CALLBACK QUERY HANDLER
# -----------------------------------------------------------------------------
async def admin_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    await query.answer()

    if not is_admin(user_id):
        await query.edit_message_text("❌ You are not authorized.")
        return

    data = query.data

    if data == "adm_ref_home":
        msg, kb = _build_ref_settings_view(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_ref_toggle":
        cur_s = get_setting_val("referral_system_active", "ON").strip().upper()
        set_setting_val("referral_system_active", "OFF" if cur_s == "ON" else "ON")
        msg, kb = _build_ref_settings_view(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data in ("adm_ref_mode_fixed", "adm_ref_mode_percent"):
        set_setting_val("ref_commission_mode", "fixed" if data == "adm_ref_mode_fixed" else "percent")
        msg, kb = _build_ref_settings_view(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data.startswith("adm_ref_history_"):
        pg = int(data.replace("adm_ref_history_", ""))
        txt, kb = _build_ref_history_view(pg)
        await query.edit_message_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data.startswith("adm_ref_report_"):
        pg = int(data.replace("adm_ref_report_", ""))
        txt, kb = _build_ref_report_view(pg)
        await query.edit_message_text(txt, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_ref_user_lookup":
        await query.edit_message_text(
            "🔍 <b>User-wise Referral Report সার্চ</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "যার রেফারেল রিপোর্ট দেখতে চান তার <b>Telegram User ID</b> অথবা <b>@Username</b> লিখুন:",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_REF_SEARCH
    if data == "adm_hub_fresh":
        msg, kb = _build_fresh_hub(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_hub_used":
        msg, kb = _build_used_hub(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_hub_old":
        msg, kb = _build_old_hub(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_old_cats_inline":
        msg, kb = _build_old_categories_view(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data.startswith("adm_oldcat_editnorm_") or data.startswith("adm_oldcat_edit2fa_"):
        field = "2fa" if data.startswith("adm_oldcat_edit2fa_") else "norm"
        cat_key = data.split("_", 3)[-1]
        cat = get_old_category(cat_key)
        lbl = cat["label"] if cat else cat_key
        context.user_data["edit_oldcat_key"] = cat_key
        context.user_data["edit_oldcat_field"] = field
        ftype = "2FA" if field == "2fa" else "Normal"
        await query.edit_message_text(
            f"✏️ <b>{html.escape(lbl)} ({ftype})</b>-এর নতুন রেট (টাকা) লিখে পাঠান:",
            reply_markup=InlineKeyboardMarkup([[ikb_btn("❌ বাতিল", style="danger", callback_data="adm_old_cats_inline")]]),
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_OLD_CAT_EDIT_RATE
    if data == "adm_sys_home":
        msg, kb = _build_sys_main_menu(user_id)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_sys_wd":
        msg, kb = _build_sys_wd_menu()
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data.startswith("adm_wd_cfg_"):
        m = data.replace("adm_wd_cfg_", "")
        msg, kb = _build_sys_wd_method_menu(m)
        await query.edit_message_text(msg, reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_sys_fj":
        fj = get_setting_val("force_join_enabled", "OFF")
        pl = get_setting_val("payout_log_active", "OFF")
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"Force Join: {fj}", style="primary", callback_data="adm_toggle_force_join_enabled"),
             ikb_btn("📢 Force Channels", style="success", callback_data="adm_edit_force_channels_list")],
            [ikb_btn("📢 Official Channel", style="primary", callback_data="adm_edit_official_channel_link")],
            [ikb_btn(f"Payout Log: {pl}", style="success", callback_data="adm_toggle_payout_log_active"),
             ikb_btn("📢 Set Payout Chat", style="primary", callback_data="adm_edit_payout_log_chat")],
            [ikb_btn("↩️ Back to Settings", style="danger", callback_data="adm_sys_home")]
        ])
        await query.edit_message_text("📢 <b>Channels & Force Join Settings</b>", reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_sys_notify":
        kb = InlineKeyboardMarkup([
            [ikb_btn("📥 Task Notify Chat", style="primary", callback_data="adm_edit_task_notify_chat")],
            [ikb_btn("💸 Withdraw Notify Chat", style="success", callback_data="adm_edit_wd_notify_chat")],
            [ikb_btn("💾 Backup Notify Chat", style="primary", callback_data="adm_edit_backup_notify_chat")],
            [ikb_btn("👥 Referral Notify Chat", style="success", callback_data="adm_edit_ref_notify_chat")],
            [ikb_btn("↩️ Back to Settings", style="danger", callback_data="adm_sys_home")]
        ])
        await query.edit_message_text("🔔 <b>Notification & Backup Chats</b>", reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_sys_brand":
        vid = get_setting_val("video_tutorial_active", "OFF")
        rul = get_setting_val("work_rules_active", "ON")
        kb = InlineKeyboardMarkup([
            [ikb_btn("🏷️ Bot Name", style="primary", callback_data="adm_edit_bot_display_name"),
             ikb_btn("🎧 Support ID/Link", style="success", callback_data="adm_edit_support_handle")],
            [ikb_btn("🖼️ Welcome Banner", style="primary", callback_data="adm_edit_welcome_banner")],
            [ikb_btn(f"🎬 Video: {vid}", style="success", callback_data="adm_toggle_video_tutorial_active"),
             ikb_btn("🎬 Set Video", style="primary", callback_data="adm_edit_video_tutorial")],
            [ikb_btn(f"📖 Rules: {rul}", style="success", callback_data="adm_toggle_work_rules_active"),
             ikb_btn("📖 Edit Rules", style="primary", callback_data="adm_edit_work_rules_text")],
            [ikb_btn("↩️ Back to Settings", style="danger", callback_data="adm_sys_home")]
        ])
        await query.edit_message_text("🎨 <b>Branding, Rules & Video</b>", reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_sys_maint":
        mt = get_setting_val("maintenance_mode", "OFF")
        rb = get_setting_val("ref_bonus_percent", "10.0")
        kb = InlineKeyboardMarkup([
            [ikb_btn(f"🛠️ Maintenance: {mt}", style="primary", callback_data="adm_toggle_maintenance_mode"),
             ikb_btn("👥 Referral Settings", style="success", callback_data="adm_ref_home")],
            [ikb_btn("↩️ Back to Settings", style="danger", callback_data="adm_sys_home")]
        ])
        await query.edit_message_text("🛠️ <b>Maintenance & Ref Bonus</b>", reply_markup=kb, parse_mode=ParseMode.HTML)
        return
    if data == "adm_back_to_admin":
        await safe_delete_message(context, query.message.chat_id, query.message.message_id)
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="🔑 <b>Admin Panel</b>",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        return

    if data.startswith("adm_toggle_"):
        key = data.replace("adm_toggle_", "")
        current = get_setting_val(key, "OFF")
        new_val = "ON" if current == "OFF" else "OFF"
        set_setting_val(key, new_val)
        await query.edit_message_text(f"✅ <code>{html.escape(key)}</code> → <b>{html.escape(new_val)}</b>", parse_mode=ParseMode.HTML)
        return

    if data == "adm_edit_force_channels_list":
        raw_list = get_setting_val(
            "force_channels_list",
            "@TrustVaultMailsOfficial|https://t.me/TrustVaultMailsOfficial"
        )
        channels = parse_force_join_channels(raw_list)
        fj_status = get_setting_val("force_join_enabled", "OFF")
        buttons = []
        for idx, (ch_id, _link) in enumerate(channels):
            buttons.append([ikb_btn(f"❌ Remove {ch_id}", style="danger", callback_data=f"adm_fj_del_{idx}")])
        buttons.append([
            ikb_btn("➕ Add Channel", style="success", callback_data="adm_fj_add"),
            ikb_btn(f"Force Join: {fj_status}", style="primary", callback_data="adm_toggle_force_join_enabled")
        ])
        if channels:
            buttons.append([ikb_btn("🗑️ Clear All Channels", style="danger", callback_data="adm_fj_clear")])
        buttons.append([ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")])

        ch_lines = "\n".join(f"{i+1}. <code>{html.escape(c[0])}</code>" for i, c in enumerate(channels)) if channels else "কোনো চ্যানেল যোগ করা নেই।"
        await query.edit_message_text(
            f"📢 <b>Force Join Channels Manager ({len(channels)} টি)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{ch_lines}\n\n"
            f"👉 নতুন চ্যানেল যোগ করতে <b>➕ Add Channel</b> চাপুন (একাধিক চ্যানেল একসাথে বা একে একে যোগ করা যাবে)।",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.HTML
        )
        return

    if data == "adm_fj_add":
        await query.edit_message_text(
            "➕ <b>নতুন Force Join চ্যানেল যোগ করুন</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "একটি বা একাধিক চ্যানেল প্রতি লাইনে দিন (আগের চ্যানেলগুলো মুছবে না):\n\n"
            "<b>Public:</b> <code>@channelusername</code>\n"
            "<b>Private:</b> <code>-1001234567890|https://t.me/+invite_link</code>\n\n"
            "⚠️ বটকে ওই চ্যানেলের Admin রাখতে হবে।",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_FORCE_CHANNELS_EDIT

    if data.startswith("adm_fj_del_"):
        idx = int(data.replace("adm_fj_del_", ""))
        raw_list = get_setting_val("force_channels_list", "")
        channels = parse_force_join_channels(raw_list)
        if 0 <= idx < len(channels):
            removed = channels.pop(idx)
            set_setting_val("force_channels_list", "\n".join(f"{c[0]}|{c[1]}" for c in channels))
            await query.edit_message_text(
                f"✅ চ্যানেল <code>{html.escape(removed[0])}</code> রিমুভ করা হয়েছে! (বাকি: {len(channels)} টি)",
                reply_markup=InlineKeyboardMarkup([[ikb_btn("📢 Back to Force Channels", style="primary", callback_data="adm_edit_force_channels_list")]]),
                parse_mode=ParseMode.HTML
            )
        return

    if data == "adm_fj_clear":
        set_setting_val("force_channels_list", "")
        await query.edit_message_text(
            "🗑️ সব Force Join চ্যানেল ক্লিয়ার করা হয়েছে!",
            reply_markup=InlineKeyboardMarkup([[ikb_btn("📢 Back to Force Channels", style="primary", callback_data="adm_edit_force_channels_list")]])
        )
        return

    if data in ["adm_edit_bkash_limits", "adm_edit_nagad_limits", "adm_edit_usdt_limits", "adm_edit_recharge_limits"]:
        m_name = data.replace("adm_edit_", "").replace("_limits", "")
        context.user_data["edit_limits_method"] = m_name
        current_min = get_setting_val(f"min_withdraw_{m_name}", "50.0")
        current_max = get_setting_val(f"max_withdraw_{m_name}", "5000.0")
        await query.edit_message_text(
            f"✏️ **{m_name.upper()} উইথড্র লিমিট সেট করুন:**\n\n"
            f"বর্তমান সর্বনিম্ন: `{current_min}` | সর্বোচ্চ: `{current_max}`\n\n"
            f"পাঠানোর ফরম্যাট: `সর্বনিম্ন সর্বোচ্চ` (যেমন: `50 5000`)",
            parse_mode=ParseMode.MARKDOWN
        )
        return STATE_ADMIN_SETTING_VAL

    if data == "adm_oldcat_add":
        await query.edit_message_text(
            "➕ <b>নতুন Old Gmail ক্যাটাগরি যোগ করুন</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "ফরম্যাট: <code>নাম | Normal রেট | 2FA রেট</code>\n\n"
            "উদাহরণ:\n<code>2015 - 2018 Old | 80 | 100</code>\n<code>2019 - 2025 Old | 35 | 40</code>\n\n"
            "2FA রেট না দিলে ডিফল্ট ৳40 বসবে। পরে আলাদাভাবে দুই রেটই এডিট করা যাবে।",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_OLD_CAT_ADD

    if data.startswith("adm_oldcat_del_"):
        ckey = data.replace("adm_oldcat_del_", "", 1)
        del_old_category(ckey)
        await query.edit_message_text(
            "🗑️ ক্যাটাগরি মুছে ফেলা হয়েছে।",
            reply_markup=InlineKeyboardMarkup([[ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]])
        )
        return

    if data == "adm_edit_video_tutorial":
        await query.edit_message_text(
            "🎬 <b>Video Tutorial সেট করুন</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            "যেকোনো একটি <b>Video ফাইল</b> অথবা <b>YouTube/Telegram লিংক</b> এখানে পাঠান।\n"
            "বন্ধ করতে চাইলে <code>off</code> লিখুন।",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_VIDEO_TUTORIAL

    if data == "adm_edit_welcome_banner":
        has_banner = "✅ Set" if get_setting_val("welcome_banner_file_id", "").strip() else "❌ None"
        await query.edit_message_text(
            f"🖼️ <b>Welcome Banner ({has_banner})</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            f"ওয়েলকাম মেসেজের সাথে দেখানোর জন্য যেকোনো একটি <b>Photo (ছবি)</b> এখানে পাঠান।\n\n"
            f"ব্যানার মুছে ফেলতে চাইলে <code>off</code> লিখে পাঠান।",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_WELCOME_BANNER

    if data.startswith("adm_edit_"):
        setting_key = data.replace("adm_edit_", "")
        context.user_data["edit_setting_key"] = setting_key
        await query.edit_message_text(f"✏️ Send new value for <code>{html.escape(setting_key)}</code>:", parse_mode=ParseMode.HTML)
        return STATE_ADMIN_SETTING_VAL

    # Sub Admin Controls
    if data == "adm_add_subadmin":
        if not is_owner(user_id):
            await query.answer("❌ শুধুমাত্র প্রধান মালিক সাব-এডমিন যোগ করতে পারবেন!", show_alert=True)
            return
        await query.edit_message_text("➕ **নতুন সাব-এডমিনের টেলিগ্রাম ইউজার আইডি পাঠাবে:**")
        return STATE_ADMIN_ADD_SUBADMIN

    if data == "adm_rem_subadmin":
        if not is_owner(user_id):
            await query.answer("❌ শুধুমাত্র প্রধান মালিক সাব-এডমিন রিমুভ করতে পারবেন!", show_alert=True)
            return
        await query.edit_message_text("➖ **রিমুভ করার জন্য সাব-এডমিনের টেলিগ্রাম ইউজার আইডি পাঠাবে:**")
        return STATE_ADMIN_REM_SUBADMIN

    # User Management Callbacks
    if data == "adm_usr_reset_balances":
        buttons = [
            [ikb_btn("✅ হ্যাঁ, সবার ব্যালেন্স ০ করুন", callback_data="adm_usr_reset_balances_confirm")],
            [ikb_btn("❌ বাতিল", style="danger", callback_data="adm_back_to_admin")]
        ]
        await query.edit_message_text(
            "⚠️ <b>সতর্কতা!</b>\n\nআপনি কি সত্যিই সব ইউজারের বর্তমান ব্যালেন্স ০ করতে চান?\n\nএই কাজটি পূর্বাবস্থায় ফিরিয়ে আনা যাবে না। আগে ব্যাকআপ নিন।",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.HTML
        )
        return

    if data == "adm_usr_reset_balances_confirm":
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET balance = 0.0")
            conn.commit()
        await query.edit_message_text(
            "✅ <b>সফলভাবে সব ইউজারের ব্যালেন্স ০ করা হয়েছে।</b>",
            reply_markup=InlineKeyboardMarkup([[ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]]),
            parse_mode=ParseMode.HTML
        )
        logger.warning("ADMIN %s reset all user balances to zero", user_id)
        return

    if data == "adm_usr_ban":
        await query.edit_message_text("🚫 **ব্যান করার জন্য ইউজারের টেলিগ্রাম আইডি পাঠান:**")
        return STATE_ADMIN_BAN_USER

    if data == "adm_usr_unban":
        await query.edit_message_text("✅ **আনব্যান করার জন্য ইউজারের টেলিগ্রাম আইডি পাঠান:**")
        return STATE_ADMIN_UNBAN_USER

    if data == "adm_usr_add_bal":
        await query.edit_message_text(
            "💰 **ইউজারের ওয়ালেটে ব্যালেন্স যোগ করুন:**\n\nফরম্যাট: `ইউজার_আইডি পরিমাণ` (যেমন: `123456789 50`)",
            parse_mode=ParseMode.MARKDOWN
        )
        return STATE_ADMIN_ADD_BAL

    if data == "adm_usr_sub_bal":
        await query.edit_message_text(
            "💸 **ইউজারের ওয়ালেট থেকে ব্যালেন্স কাটুন:**\n\nফরম্যাট: `ইউজার_আইডি পরিমাণ` (যেমন: `123456789 20`)",
            parse_mode=ParseMode.MARKDOWN
        )
        return STATE_ADMIN_SUB_BAL

    if data == "adm_usr_banned_list":
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT user_id, username, full_name FROM users WHERE is_banned = 1")
            banned = cursor.fetchall()
        if not banned:
            msg = "📜 **কোনো ব্যান ইউজার পাওয়া যায়নি।**"
        else:
            msg = "📜 **নিষিদ্ধ (Banned) ইউজার লিস্ট:**\n━━━━━━━━━━━━━━━━━━━━━━\n"
            for u in banned:
                uname = f"@{u['username']}" if u['username'] else "No Username"
                msg += f"• 🆔 ID: <code>{u['user_id']}</code> | Username: {uname} | Name: {html.escape(u['full_name'] or 'N/A')}\n"
        
        buttons = [[ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]]
        await query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(buttons), parse_mode=ParseMode.HTML)
        return

    if data == "adm_usr_set_ref":
        await query.edit_message_text(
            "🎁 <b>নির্দিষ্ট ইউজারের জন্য কাস্টম রেফার বোনাস সেট করুন:</b>\n\n"
            "• প্রতি এপ্রুভড কাজে ৪ বা ৫ টাকা দিতে লিখুন: <code>ইউজার_আইডি টাকা</code> (যেমন: <code>123456789 5</code>)\n"
            "• আগের সাধারণ নিয়মে (%) ফেরত নিতে লিখুন: <code>ইউজার_আইডি default</code>",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_SET_REF_BONUS

    if data == "adm_usr_search":
        await query.edit_message_text("🔍 **প্রোফাইল সার্চ করতে ইউজারের Telegram ID বা Username লিখুন:**")
        return STATE_ADMIN_USER_SEARCH

    # Approve Task (With Lifetime Referral Commission)
    if data.startswith("adm_app_sub_"):
        sub_id = int(data.replace("adm_app_sub_", ""))
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_submissions WHERE submission_id = ?", (sub_id,))
            sub = cursor.fetchone()
            if not sub or sub["status"] not in ("Pending", "Hold"):
                # The task may have been processed through bulk approve/reject.
                # Do not show an unnecessary "already processed" popup.
                try:
                    await query.answer()
                except Exception:
                    pass
                try:
                    await query.edit_message_reply_markup(reply_markup=None)
                except Exception:
                    pass
                return

            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (sub["reward_amount"], sub["user_id"]))
            cursor.execute("UPDATE task_submissions SET status = 'Approved', updated_at = ? WHERE submission_id = ?", (now, sub_id))

            referrer_id, commission_bonus = award_referral_commission(cursor, sub_id, sub["user_id"], float(sub["reward_amount"]), now)
            if referrer_id and commission_bonus > 0:
                try:
                    await context.bot.send_message(
                        chat_id=referrer_id,
                        text=tr(referrer_id, "user_ref_commission", bonus=commission_bonus),
                        parse_mode=ParseMode.HTML
                    )
                except Exception as e:
                    logger.error(f"Error notifying referrer {referrer_id}: {e}")
                _ref_u = get_user_data(referrer_id)
                _wrk_u = get_user_data(sub["user_id"])
                _ref_lbl = f"@{_ref_u['username']}" if (_ref_u and _ref_u['username']) else (html.escape(_ref_u['full_name']) if _ref_u else str(referrer_id))
                _wrk_lbl = f"@{_wrk_u['username']}" if (_wrk_u and _wrk_u['username']) else (html.escape(_wrk_u['full_name']) if _wrk_u else str(sub["user_id"]))
                await send_ref_notify_group(
                    context,
                    f"💰 <b>রেফারেল কমিশন যুক্ত হয়েছে!</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🤝 <b>রেফারার:</b> {html.escape(_ref_lbl)} (<code>{referrer_id}</code>)\n"
                    f"👤 <b>ওয়ার্কার:</b> {html.escape(_wrk_lbl)} (<code>{sub['user_id']}</code>)\n"
                    f"📝 <b>Task ID:</b> <code>#{sub_id}</code> | <b>কমিশন:</b> <code>+৳{commission_bonus:.2f}</code>"
                )
            conn.commit()

        task_display = sub["task_type"].upper()
        sub_username = html.escape(str(sub['submitted_username'] or '').strip())
        try:
            await context.bot.send_message(
                chat_id=sub["user_id"],
                text=tr(sub["user_id"], "user_task_approved", task_display=task_display, username=sub_username, reward=sub['reward_amount']),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Error sending approval DM to user {sub['user_id']}: {e}")

        await query.edit_message_text(f"✅ Task #{sub_id} successfully approved!")
        return

    # Hold Task
    if data.startswith("adm_hold_sub_"):
        sub_id = int(data.replace("adm_hold_sub_", ""))
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE task_submissions SET status = 'Hold', updated_at = ? WHERE submission_id = ?", (now, sub_id))
            cursor.execute("SELECT user_id FROM task_submissions WHERE submission_id = ?", (sub_id,))
            row = cursor.fetchone()
            conn.commit()

        if row:
            target_user_id = row["user_id"]
            try:
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=tr(target_user_id, "user_task_held", sub_id=sub_id),
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.error(f"Failed to notify user {target_user_id} of hold: {e}")

        await query.edit_message_text(f"⌛ Task #{sub_id} placed on Hold.")
        return

    # Reject Prompt
    if data.startswith("adm_rej_prompt_"):
        sub_id = int(data.replace("adm_rej_prompt_", ""))
        buttons = [
            [ikb_btn("📋 Default Reason", callback_data=f"adm_rej_act_{sub_id}_default")],
            [ikb_btn("🔑 Wrong Password", callback_data=f"adm_rej_act_{sub_id}_wrongpass")],
            [ikb_btn("📝 Custom Reason", callback_data=f"adm_rej_custom_{sub_id}")]
        ]
        await query.edit_message_text("❌ Select rejection reason:", reply_markup=InlineKeyboardMarkup(buttons))
        return

    # Reject Action
    if data.startswith("adm_rej_act_"):
        parts = data.replace("adm_rej_act_", "").split("_")
        sub_id = int(parts[0])
        reason_key = parts[1]
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if reason_key == "default":
            reason = "আপনার Gmail অ্যাকাউন্ট লগইন করা সম্ভব হয়নি। তাই অ্যাকাউন্টটি রিজেক্ট করা হয়েছে।"
        elif reason_key == "wrongpass":
            reason = "Wrong password or username mismatch"
        else:
            reason = "Submission criteria not met"

        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_submissions WHERE submission_id = ?", (sub_id,))
            sub = cursor.fetchone()

            if not sub or sub["status"] not in ("Pending", "Hold"):
                try:
                    await query.answer()
                except Exception:
                    pass
                try:
                    await query.edit_message_reply_markup(reply_markup=None)
                except Exception:
                    pass
                return

            cursor.execute(
                "UPDATE task_submissions SET status = 'Rejected', reject_reason = ?, updated_at = ? WHERE submission_id = ?",
                (reason, now, sub_id)
            )
            conn.commit()

        if sub:
            task_display = sub["task_type"].upper()
            sub_username = html.escape(str(sub['submitted_username'] or '').strip())
            esc_reason = html.escape(reason)
            try:
                await context.bot.send_message(
                    chat_id=sub["user_id"],
                    text=tr(sub["user_id"], "user_task_rejected", task_display=task_display, username=sub_username, reason=esc_reason),
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.error(f"Error sending reject DM to user {sub['user_id']}: {e}")

        await sync_task_notify_status(context.bot, [sub_id])
        await query.edit_message_text(f"❌ Task #{sub_id} rejected.")
        return

    if data.startswith("adm_pay_ss_wd_"):
        await query.answer()
        wd_id = int(data.replace("adm_pay_ss_wd_", ""))
        with get_db() as conn:
            wd = conn.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,)).fetchone()
        if not wd or wd["status"] != "Pending":
            await query.edit_message_text("❌ Already approved or processed!")
            return
        context.user_data["pay_ss_wd_id"] = wd_id
        context.bot_data[f"pay_ss_{user_id}"] = wd_id
        context.bot_data[f"pay_ss_chat_{query.message.chat_id}"] = wd_id
        await query.edit_message_text(
            f"📸 <b>Withdraw #{wd_id} পেমেন্ট স্ক্রিনশট পাঠান</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
            f"এখন পেমেন্টের <b>Photo (স্ক্রিনশট)</b> এখানে (অথবা বটের ইনবক্সে) সেন্ড করুন।\n"
            f"স্ক্রিনশট পাঠালেই পেমেন্ট Approve হয়ে ইউজার ও চ্যানেলে (রিপ্লাই হিসেবে) চলে যাবে।",
            parse_mode=ParseMode.HTML
        )
        return STATE_ADMIN_WD_SCREENSHOT

    # Approve Withdraw
    if data.startswith("adm_app_wd_"):
        wd_id = int(data.replace("adm_app_wd_", ""))
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,))
            wd = cursor.fetchone()
            if not wd or wd["status"] != "Pending":
                await query.edit_message_text("❌ Already approved or processed!")
                return
            cursor.execute("UPDATE withdrawals SET status = 'Approved' WHERE id = ?", (wd_id,))
            conn.commit()
        approved_text, approval_msg = _build_wd_approval_info(wd)
        try:
            await context.bot.send_message(
                chat_id=wd["user_id"],
                text=approval_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to notify user of withdrawal approval: {e}")

        reply_mid = wd["log_msg_id"] if "log_msg_id" in wd.keys() else None
        await post_payout_log(context.bot, "paid", wd_id, wd["user_id"], wd["method"], wd["number"], approved_text, reply_to_msg_id=reply_mid)
        await query.edit_message_text(f"✅ Withdraw #{wd_id} (৳{wd['amount']}) approved!")
        return

    # Reject Withdraw
    if data.startswith("adm_rej_wd_"):
        wd_id = int(data.replace("adm_rej_wd_", ""))
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,))
            wd = cursor.fetchone()
            if not wd or wd["status"] != "Pending":
                await query.edit_message_text("❌ Already rejected or processed!")
                return
            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (wd["amount"], wd["user_id"]))
            cursor.execute("UPDATE withdrawals SET status = 'Rejected' WHERE id = ?", (wd_id,))
            conn.commit()
        try:
            rejected_amount = wd["usdt_amount"] if wd["method"] in ("usdt", "binance_uid") and wd["usdt_amount"] is not None else wd["amount"]
            rejected_text = f"${rejected_amount:.4f} USDT" if wd["method"] in ("usdt", "binance_uid") else f"৳{rejected_amount:.2f}"
            rejection_msg = tr(wd["user_id"], "user_wd_rejected", wd_id=wd_id, amount=rejected_amount).replace(f"৳{rejected_amount:.2f}", rejected_text)
            await context.bot.send_message(
                chat_id=wd["user_id"],
                text=rejection_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to notify user of withdrawal rejection: {e}")

        await query.edit_message_text(f"❌ Withdraw #{wd_id} (৳{wd['amount']}) rejected & refunded to user!")
        return

    if data.startswith("adm_rej_custom_"):
        sub_id = int(data.replace("adm_rej_custom_", ""))
        context.user_data["rej_sub_id"] = sub_id
        await query.edit_message_text(tr(user_id, "admin_rej_custom_prompt"))
        return STATE_ADMIN_REJECT_REASON

# -----------------------------------------------------------------------------
# HIGH-SPEED ASYNC BATCH BROADCAST ENGINE
# -----------------------------------------------------------------------------
async def process_admin_broadcast_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    msg = update.message

    if msg.text:
        text_str = msg.text.strip()
        if text_str in ["❌ বাতিল", "❌ Cancel", "🏠 মূল মেনু", "🏠 Main Menu", "❌ বাতিল", "❌ Cancel", "🔙 মূল মেনু", "মূল মেনু", "🔙 Main Menu", "Main Menu"]:
            clear_user_state(context)
            await update.message.reply_text(
                tr(user_id, "operation_cancelled"),
                reply_markup=get_admin_keyboard(user_id)
            )
            return ConversationHandler.END

    if msg.text:
        msg_type_str = "📝 Text"
    elif msg.photo:
        msg_type_str = "🖼️ Photo"
    elif msg.video:
        msg_type_str = "🎥 Video"
    elif msg.document:
        msg_type_str = "📄 Document"
    elif msg.audio:
        msg_type_str = "🎵 Audio"
    elif msg.voice:
        msg_type_str = "🎤 Voice"
    elif msg.sticker:
        msg_type_str = "🎨 Sticker"
    elif msg.video_note:
        msg_type_str = "📹 Video Note"
    else:
        msg_type_str = "📦 Media"

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE is_banned = 0")
        users = cursor.fetchall()

    total_users = len(users)
    start_time = time.time()

    status_msg = await update.message.reply_text(
        f"🚀 **High-Speed Broadcast Started...**\n\n"
        f"👥 **Total Target Users:** {total_users}\n"
        f"📨 **Type:** {msg_type_str}\n"
        f"⏳ **Status:** Preparing batch send...",
        parse_mode=ParseMode.MARKDOWN
    )

    success_count = 0
    blocked_count = 0
    deleted_count = 0
    other_failed_count = 0

    semaphore = asyncio.Semaphore(25)

    async def send_to_user(target_id):
        nonlocal success_count, blocked_count, deleted_count, other_failed_count
        async with semaphore:
            for attempt in range(2):
                try:
                    await context.bot.copy_message(
                        chat_id=target_id,
                        from_chat_id=update.effective_chat.id,
                        message_id=msg.message_id
                    )
                    success_count += 1
                    return
                except RetryAfter as e:
                    await asyncio.sleep(e.retry_after + 0.2)
                except Forbidden:
                    blocked_count += 1
                    return
                except (BadRequest, TelegramError) as e:
                    err_str = str(e).lower()
                    if "chat not found" in err_str or "user is deactivated" in err_str or "bot was blocked" in err_str:
                        deleted_count += 1
                    else:
                        other_failed_count += 1
                    return
                except Exception:
                    other_failed_count += 1
                    return

    chunk_size = 50
    user_ids = [u["user_id"] for u in users]
    
    for i in range(0, total_users, chunk_size):
        chunk = user_ids[i:i + chunk_size]
        await asyncio.gather(*[send_to_user(uid) for uid in chunk])
        
        processed = min(i + chunk_size, total_users)
        if processed % 200 == 0 or processed == total_users:
            try:
                elapsed = round(time.time() - start_time, 1)
                await status_msg.edit_text(
                    f"⚡ **High-Speed Broadcast Processing...**\n\n"
                    f"👥 **Total:** {total_users}\n"
                    f"⏳ **Processed:** {processed}/{total_users}\n"
                    f"✅ **Sent:** {success_count}\n"
                    f"❌ **Failed:** {blocked_count + deleted_count + other_failed_count}\n"
                    f"⏱️ **Time:** {elapsed}s",
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception:
                pass
        
        await asyncio.sleep(0.05)

    total_failed = blocked_count + deleted_count + other_failed_count
    success_rate = round((success_count / total_users * 100), 1) if total_users > 0 else 0.0
    elapsed_total = round(time.time() - start_time, 1)

    final_report = tr(
        user_id, "admin_broadcast_done",
        total=total_users,
        msg_type=msg_type_str,
        count=success_count,
        failed=total_failed,
        success_rate=success_rate,
        time_taken=elapsed_total,
        blocked=blocked_count,
        deleted=deleted_count,
        other=other_failed_count
    )

    try:
        await status_msg.edit_text(final_report, parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await update.message.reply_text(final_report, parse_mode=ParseMode.MARKDOWN)

    await update.message.reply_text(
        "🔙 **অ্যাডমিন প্যানেল মেনু:**",
        reply_markup=get_admin_keyboard(user_id)
    )

    clear_user_state(context)
    return ConversationHandler.END

# -----------------------------------------------------------------------------
# PROCESS CUSTOM ADMIN REJECTION REASON
# -----------------------------------------------------------------------------

async def process_channel_wd_screenshot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    post = update.channel_post
    if not post or not post.photo:
        return
    wd_id = context.bot_data.pop(f"pay_ss_chat_{post.chat_id}", None)
    if not wd_id:
        return
    photo_id = post.photo[-1].file_id
    with get_db() as conn:
        wd = conn.execute("SELECT * FROM withdrawals WHERE id = ?", (wd_id,)).fetchone()
        if not wd or wd["status"] != "Pending":
            return
        conn.execute("UPDATE withdrawals SET status = 'Approved' WHERE id = ?", (wd_id,))
        conn.commit()

    approved_text, approval_msg = _build_wd_approval_info(wd)
    try:
        await context.bot.send_photo(chat_id=wd["user_id"], photo=photo_id, caption=approval_msg, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error(f"Failed to notify user of channel wd screenshot approval: {e}")

    reply_mid = wd["log_msg_id"] if "log_msg_id" in wd.keys() else None
    await post_payout_log(
        context.bot, "paid", wd_id, wd["user_id"], wd["method"], wd["number"],
        approved_text, reply_to_msg_id=reply_mid, photo_file_id=photo_id
    )
    try:
        await post.reply_text(f"✅ Withdraw #{wd_id} স্ক্রিনশটসহ Approve ও Payout চ্যানেলে পোস্ট করা হয়েছে!")
    except Exception:
        pass

async def process_admin_reject_reason(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Consume the next admin text message strictly as the custom rejection reason."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    reason = (update.message.text or "").strip()
    sub_id = context.user_data.get("rej_sub_id")

    if not sub_id:
        await update.message.reply_text(
            "⚠️ কোনো রিজেক্ট টাস্ক নির্বাচন করা নেই।",
            reply_markup=get_admin_keyboard(user_id)
        )
        return ConversationHandler.END

    if not reason:
        await update.message.reply_text(
            "⚠️ রিজেক্ট করার কারণ খালি রাখা যাবে না। আবার কারণটি লিখুন:",
            reply_markup=get_cancel_keyboard(user_id)
        )
        return STATE_ADMIN_REJECT_REASON

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE task_submissions SET status = 'Rejected', reject_reason = ?, updated_at = ? WHERE submission_id = ?",
            (reason, now, sub_id)
        )
        cursor.execute("SELECT * FROM task_submissions WHERE submission_id = ?", (sub_id,))
        sub = cursor.fetchone()
        conn.commit()

    if sub:
        task_display = sub["task_type"].upper()
        sub_username = html.escape(str(sub["submitted_username"] or "").strip())
        esc_reason = html.escape(reason)
        try:
            await context.bot.send_message(
                chat_id=sub["user_id"],
                text=tr(sub["user_id"], "user_task_rejected", task_display=task_display, username=sub_username, reason=esc_reason),
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Error sending custom reject DM to user {sub['user_id']}: {e}")

    await update.message.reply_text(
        f"❌ Task #{sub_id} rejected.",
        reply_markup=get_admin_keyboard(user_id)
    )
    context.user_data.pop("rej_sub_id", None)
    return ConversationHandler.END


# -----------------------------------------------------------------------------
# PROCESS ADMIN TEXT INPUTS
# -----------------------------------------------------------------------------
async def process_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()

    if context.user_data.get("admin_search"):
        with get_db() as conn:
            cursor = conn.cursor()
            if text.isdigit():
                cursor.execute("SELECT * FROM task_submissions WHERE submission_id = ? OR user_id = ?", (int(text), int(text)))
            else:
                cursor.execute("SELECT * FROM task_submissions WHERE submitted_username LIKE ?", (f"%{text}%",))
            results = cursor.fetchall()

        if not results:
            await update.message.reply_text(tr(user_id, "admin_search_no_results"), reply_markup=get_admin_keyboard(user_id))
        else:
            msg = tr(user_id, "admin_search_results_title")
            for r in results[:10]:
                msg += f"🆔 #{r['submission_id']} | {r['task_type'].upper()} | {html.escape(r['submitted_username'])} | Status: {r['status']}\n"
            await update.message.reply_text(msg, reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.HTML)

        context.user_data["admin_search"] = False
        return ConversationHandler.END

    if context.user_data.get("admin_export"):
        if not text.isdigit():
            await update.message.reply_text(tr(user_id, "admin_export_invalid_id"), reply_markup=get_cancel_keyboard(user_id))
            return STATE_ADMIN_EXPORT_USER

        target_id = int(text)
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM task_submissions WHERE user_id = ?", (target_id,))
            subs = cursor.fetchall()

        if not subs:
            await update.message.reply_text(tr(user_id, "admin_export_no_tasks"), reply_markup=get_admin_keyboard(user_id))
        else:
            buffer = io.StringIO()
            buffer.write(f"GMAIL WORK BD - USER {target_id} REPORT\n")
            buffer.write("="*50+"\n")
            for s in subs:
                buffer.write(f"ID:{s['submission_id']} Type:{s['task_type']} User:{s['submitted_username']} Pass:{s['submitted_password']} Status:{s['status']}\n")

            file_bytes = buffer.getvalue().encode('utf-8')
            bio = io.BytesIO(file_bytes)
            bio.name = f"user_{target_id}.txt"
            await context.bot.send_document(chat_id=update.effective_chat.id, document=bio, caption=f"📂 Report User {target_id}")

        context.user_data["admin_export"] = False
        return ConversationHandler.END

    if context.user_data.get("edit_limits_method"):
        m_name = context.user_data["edit_limits_method"]
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ সঠিক ফরম্যাটে পাঠাবে (যেমন: `50 5000`)")
            return STATE_ADMIN_SETTING_VAL

        try:
            mn = float(parts[0])
            mx = float(parts[1])
            set_setting_val(f"min_withdraw_{m_name}", str(mn))
            set_setting_val(f"max_withdraw_{m_name}", str(mx))
            await update.message.reply_text(f"✅ **{m_name.upper()}** উইথড্র লিমিট সেট হয়েছে:\n• Min: ৳{mn}\n• Max: ৳{mx}", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
        except ValueError:
            await update.message.reply_text("❌ সঠিক সংখ্যা লিখুন।")
            return STATE_ADMIN_SETTING_VAL

        context.user_data["edit_limits_method"] = None
        return ConversationHandler.END

    if context.user_data.get("edit_setting_key"):
        key = context.user_data["edit_setting_key"]
        val = text
        if key in ("support_handle", "official_channel_link"):
            if not val.startswith("http://") and not val.startswith("https://"):
                val = "https://t.me/" + val.lstrip("@").strip()
        if key in ("task_notify_chat", "wd_notify_chat", "backup_notify_chat", "payout_log_chat", "ref_notify_chat"):
            if val.lower() in ("off", "default", "reset", "none", "clear"):
                val = ""
        if key in ("ref_fixed_amount", "ref_bonus_percent"):
            try:
                num_v = float(val)
                if num_v < 0:
                    raise ValueError
                val = str(num_v)
            except ValueError:
                await update.message.reply_text("❌ সঠিক সংখ্যা লিখুন (যেমন: 5 অথবা 10)।", reply_markup=get_cancel_keyboard(user_id))
                return STATE_ADMIN_SETTING_VAL
        set_setting_val(key, val)
        await update.message.reply_text(
            f"✅ <code>{html.escape(key)}</code> updated to <code>{html.escape(val)}</code>.",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
        context.user_data["edit_setting_key"] = None
        return ConversationHandler.END

    await update.message.reply_text("🔙 **অ্যাডমিন প্যানেল মেনু:**", reply_markup=get_admin_keyboard(user_id))
    return ConversationHandler.END

async def process_admin_force_channels_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    if is_menu_or_admin_button(text):
        clear_user_state(context)
        return ConversationHandler.END

    channels = parse_force_join_channels(text)
    if not channels:
        await update.message.reply_text(
            "❌ কোনো বৈধ channel পাওয়া যায়নি।\n\n"
            "উদাহরণ: <code>@mychannel|https://t.me/mychannel</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=get_cancel_keyboard(user_id)
        )
        return STATE_ADMIN_FORCE_CHANNELS_EDIT

    existing = parse_force_join_channels(get_setting_val("force_channels_list", ""))
    merged = list(existing)
    seen = {c[0].lower() for c in merged}
    added_count = 0
    for channel_id, join_link in channels:
        if channel_id.lower() not in seen:
            seen.add(channel_id.lower())
            merged.append((channel_id, join_link))
            added_count += 1
    set_setting_val("force_channels_list", "\n".join(f"{c[0]}|{c[1]}" for c in merged))
    await update.message.reply_text(
        f"✅ <b>নতুন {added_count}টি চ্যানেল যোগ হয়েছে!</b>\n\n"
        f"📢 মোট Force Join চ্যানেল: <b>{len(merged)} টি</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=get_admin_keyboard(user_id)
    )
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_user_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip().replace("@", "")
    if is_menu_or_admin_button(text):
        clear_user_state(context)
        return ConversationHandler.END

    with get_db() as conn:
        cursor = conn.cursor()
        if text.isdigit():
            cursor.execute("SELECT * FROM users WHERE user_id = ? OR LOWER(username) = LOWER(?)", (int(text), text))
        else:
            cursor.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (text,))
        u = cursor.fetchone()

    buttons = [[ikb_btn("Admin Menu", style="danger", callback_data="adm_back_to_admin")]]

    if not u:
        await update.message.reply_text(
            "❌ **ইউজার পাওয়া যায়নি!**\nসঠিক Telegram User ID অথবা Username লিখুন।",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        ban_str = "🚫 Banned" if u["is_banned"] else "✅ Active"
        uname_str = f"@{u['username']}" if u["username"] else "N/A"
        msg = (
            f"👤 **User Profile Details:**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 **User ID:** <code>{u['user_id']}</code>\n"
            f"👤 **Username:** {uname_str}\n"
            f"📝 **Full Name:** {html.escape(u['full_name'] or 'N/A')}\n"
            f"💰 **Balance:** ৳{u['balance']:.2f}\n"
            f"🚫 **Ban Status:** {ban_str}\n"
            f"📅 **Joined Date:** {u['joined_at'] or 'N/A'}\n"
            f"👥 **Referral Count:** {u['ref_count']} জন\n"
            f"💵 **Referral Earnings:** ৳{u['ref_earnings']:.2f}\n"
            + (f"🎁 **Custom Ref Bonus:** ৳{float(u['custom_ref_fixed']):g} / approved task\n" if u["custom_ref_fixed"] is not None else "🎁 **Ref Bonus:** Default (%)\n")
            + f"━━━━━━━━━━━━━━━━━━━━━━"
        )
        await update.message.reply_text(
            msg,
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.HTML
        )

    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_add_subadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_owner(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ সঠিক টেলিগ্রাম ইউজার আইডি পাঠাবে।")
        return STATE_ADMIN_ADD_SUBADMIN

    sub_id = int(text)
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO sub_admins (user_id, added_by, created_at) VALUES (?, ?, ?)", (sub_id, user_id, now))
        conn.commit()

    await update.message.reply_text(f"✅ ইউজার আইডি ````{sub_id}```` সফলভাবে সাব-এডমিন হিসেবে যুক্ত করা হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_rem_subadmin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_owner(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ সঠিক টেলিগ্রাম ইউজার আইডি পাঠাবে।")
        return STATE_ADMIN_REM_SUBADMIN

    sub_id = int(text)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM sub_admins WHERE user_id = ?", (sub_id,))
        conn.commit()

    await update.message.reply_text(f"✅ সাব-এডমিন ````{sub_id}```` সফলভাবে রিমুভ করা হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_ban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ সঠিক টেলিগ্রাম ইউজার আইডি পাঠাবে।")
        return STATE_ADMIN_BAN_USER

    target_id = int(text)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_banned = 1 WHERE user_id = ?", (target_id,))
        conn.commit()

    await update.message.reply_text(f"🚫 ইউজার ````{target_id}```` কে সিস্টেমে ব্যান করা হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_unban_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text("❌ সঠিক টেলিগ্রাম ইউজার আইডি পাঠাবে।")
        return STATE_ADMIN_UNBAN_USER

    target_id = int(text)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (target_id,))
        conn.commit()

    await update.message.reply_text(f"✅ ইউজার ````{target_id}```` কে আনব্যান করা হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_add_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    parts = text.split()
    if len(parts) != 2 or not parts[0].isdigit():
        await update.message.reply_text("❌ সঠিক ফরম্যাটে পাঠাবে (যেমন: `123456789 50`)")
        return STATE_ADMIN_ADD_BAL

    target_id = int(parts[0])
    try:
        amount = float(parts[1])
    except ValueError:
        await update.message.reply_text("❌ সঠিক টাকার পরিমাণ লিখুন।")
        return STATE_ADMIN_ADD_BAL

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, target_id))
        conn.commit()

    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=f"🎉 <b>আপনার ওয়ালেটে ৳{amount:.2f} এডমিন কর্তৃক যুক্ত করা হয়েছে।</b>",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

    await update.message.reply_text(f"✅ ইউজার ````{target_id}```` এর ওয়ালেটে ৳{amount:.2f} সফলভাবে যোগ করা হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END

async def process_admin_sub_bal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    parts = text.split()
    if len(parts) != 2 or not parts[0].isdigit():
        await update.message.reply_text("❌ সঠিক ফরম্যাটে পাঠাবে (যেমন: `123456789 20`)")
        return STATE_ADMIN_SUB_BAL

    target_id = int(parts[0])
    try:
        amount = float(parts[1])
    except ValueError:
        await update.message.reply_text("❌ সঠিক টাকার পরিমাণ লিখুন।")
        return STATE_ADMIN_SUB_BAL

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET balance = MAX(0.0, balance - ?) WHERE user_id = ?", (amount, target_id))
        conn.commit()

    try:
        await context.bot.send_message(
            chat_id=target_id,
            text=f"⚠️ <b>আপনার ওয়ালেট থেকে ৳{amount:.2f} কেটে নেওয়া হয়েছে।</b>",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

    await update.message.reply_text(f"✅ ইউজার ````{target_id}```` এর ওয়ালেট থেকে ৳{amount:.2f} কেটে নেওয়া হয়েছে।", reply_markup=get_admin_keyboard(user_id), parse_mode=ParseMode.MARKDOWN)
    clear_user_state(context)
    return ConversationHandler.END


async def process_admin_set_ref_bonus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        return ConversationHandler.END

    text = update.message.text.strip()
    parts = text.split()
    if len(parts) != 2 or not parts[0].isdigit():
        await update.message.reply_text(
            "❌ সঠিক ফরম্যাটে পাঠান (যেমন: <code>123456789 5</code> অথবা <code>123456789 default</code>)",
            parse_mode=ParseMode.HTML,
            reply_markup=get_cancel_keyboard(user_id)
        )
        return STATE_ADMIN_SET_REF_BONUS

    target_id = int(parts[0])
    val_str = parts[1].lower()
    if val_str in ("default", "reset", "off", "0"):
        new_val = None
    else:
        try:
            new_val = float(val_str)
            if new_val < 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("❌ সঠিক টাকার পরিমাণ দিন (যেমন: 4 বা 5)।")
            return STATE_ADMIN_SET_REF_BONUS

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (target_id,))
        if not cursor.fetchone():
            await update.message.reply_text("❌ এই আইডির কোনো ইউজার পাওয়া যায়নি।", reply_markup=get_admin_keyboard(user_id))
            clear_user_state(context)
            return ConversationHandler.END
        cursor.execute("UPDATE users SET custom_ref_fixed = ? WHERE user_id = ?", (new_val, target_id))
        conn.commit()

    if new_val is None:
        await update.message.reply_text(
            f"✅ ইউজার <code>{target_id}</code>-এর রেফার বোনাস ডিফল্ট (%) নিয়মে রিসেট করা হয়েছে।",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    else:
        await update.message.reply_text(
            f"✅ ইউজার <code>{target_id}</code>-এর জন্য প্রতি এপ্রুভড রেফার কাজে <b>৳{new_val:g}</b> সেট করা হয়েছে (রিজেক্ট হলে কিছু পাবে না)।",
            reply_markup=get_admin_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    clear_user_state(context)
    return ConversationHandler.END

async def _end_silently(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    return ConversationHandler.END

def _auto_cancel_to(handler_fn):
    async def _wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        clear_user_state(context)
        await handler_fn(update, context)
        return ConversationHandler.END
    return _wrapper

async def _conversation_timeout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    return ConversationHandler.END

async def cancel_operation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_user_state(context)
    user_id = update.effective_user.id
    await update.message.reply_text(tr(user_id, "operation_cancelled"), reply_markup=get_main_keyboard(user_id))
    return ConversationHandler.END


async def expired_callback_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        try:
            await query.answer("⚠️ সেশন শেষ হয়ে গেছে! অনুগ্রহ করে আবার মেনু থেকে বাটন চাপুন।", show_alert=True)
        except Exception:
            pass

async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Global error handler to prevent internal error notices to users"""
    logger.error("Exception while handling an update:", exc_info=context.error)

# -----------------------------------------------------------------------------
# MAIN APPLICATION SETUP
# -----------------------------------------------------------------------------
def main():
    logger.info("Initializing bot database and environment...")
    init_db()

    token = BOT_TOKEN
    if not token:
        raise RuntimeError("BOT_TOKEN is not set. Add your NEW BotFather token as the BOT_TOKEN environment variable.")
    app = ApplicationBuilder().token(token).post_init(_on_startup).build()

    app.add_error_handler(global_error_handler)

    # Regex filters for clean English buttons
    btn_task_re = r"^⚡\ Gmail\ Work$"
    btn_wallet_re = r"^👛\ Wallet$"
    btn_withdraw_re = r"^💸\ Withdraw$"
    btn_ref_re = r"^👥\ My\ Referrals$"
    btn_support_re = r"^🎧\ Support$"
    btn_video_tut_re = r"^🎬\ Video\ Tutorial$"
    btn_work_rules_re = r"^📖\ Work\ Rules$"
    btn_lang_re = r"^🌐\ Language$"
    btn_admin_re = r"^👑\ Admin\ Panel$"
    btn_main_menu_re = r"^🏠\ Main\ Menu$"
    btn_cancel_re = r"^✖️\ Cancel$"
    btn_done_re = r"^✅\ Submit\ Gmail$"

    btn_gmail_re = r"^✦\ New\ Fresh\ Gmail$"
    btn_bulk_gmail_re = r"^📦\ Bulk\ Gmail\ Work$"
    btn_new_single_re = r"^✦\ Single\ Fresh\ Gmail$"
    btn_new_bulk_re = r"^📦\ Bulk\ Fresh\ Gmail$"
    btn_new_2fa_re = r"^🔐\ Fresh\ Gmail\ 2FA$"
    btn_old_2fa_re = r"^🔐\ Old\ Gmail\ 2FA$"
    btn_old_gmail_re = r"^♻️\ Old\ Gmail\ Work$"
    btn_old_single_re = r"^♻️\ Single\ Old\ Gmail$"
    btn_old_bulk_re = r"^📦\ Bulk\ Old\ Gmail$"
    btn_used_gmail_re = r"^💠\ New\ Used\ Gmail$"
    btn_used_single_re = r"^💠\ Single\ Used\ Gmail$"
    btn_used_bulk_re = r"^📦\ Bulk\ Used\ Gmail$"
    btn_back_gmail_work_re = r"^↩️\ Back\ to\ Gmail\ Work$"

    btn_bkash_re = r"^💳\ Bkash(?: -> .*)?$"
    btn_nagad_re = r"^💳\ Nagad(?: -> .*)?$"
    btn_usdt_re = r"^💎\ USDT\ \(BEP\-20\)$"
    btn_binance_uid_re = r"^🔶\ Binance\ UID$"
    btn_recharge_re = r"^📱\ Mobile\ Recharge(?: -> .*)?$"

    btn_adm_pending_re = r"^📩\ Pending\ Tasks$"
    btn_adm_held_re = r"^⏳\ Held\ Tasks$"
    btn_adm_search_re = r"^🔍\ Task\ Search$"
    btn_adm_export_re = r"^📂\ User\ Export$"
    btn_adm_pwd_re = r"^🔑\ Password\ Manager$"
    btn_adm_price_re = r"^🏷️\ Price\ Manager$"
    btn_adm_wd_re = r"^💸\ Withdraw\ Requests$"
    btn_adm_sys_re = r"^⚙️\ System\ Settings$"
    btn_adm_stats_re = r"^📈\ Live\ Stats$"
    btn_adm_bcast_re = r"^📢\ Broadcast$"
    btn_adm_backup_re = r"^💾\ Backup\ DB$"
    btn_adm_restore_re = r"^🔄\ Restore\ DB$"
    btn_adm_old_cats_re = r"^♻️\ Old\ Gmail\ Categories$"

    btn_adm_bulk_app_re = r"^✅\ Approve\ All$"
    btn_adm_bulk_rej_re = r"^✖️\ Reject\ All$"
    btn_adm_excel_re = r"^📊\ Spreadsheet\ UI$"
    btn_adm_user_mgmt_re = r"^👥\ User\ Management$"
    btn_adm_admin_mgmt_re = r"^👑\ Admin\ Control$"
    btn_adm_ref_settings_re = r"^👥\ Referral\ Settings$"
    btn_adm_grp_tasks_re = r"^📋\ Tasks\ &\ Payouts$"
    btn_adm_grp_rates_re = r"^🏷️\ Prices\ &\ Passwords$"
    btn_adm_grp_users_re = r"^👥\ Users\ &\ Broadcast$"
    btn_adm_grp_sys_re = r"^⚙️\ Settings\ &\ Backup$"
    btn_adm_back_re = r"^↩️\ Back\ to\ Admin\ Panel$"
    btn_adm_hub_fresh_re = r"^✦\ New\ Fresh\ Gmail\ \(Admin\)$"
    btn_adm_hub_used_re = r"^💠\ New\ Used\ Gmail\ \(Admin\)$"
    btn_adm_hub_old_re = r"^♻️\ Old\ Gmail\ \(Admin\)$"

    all_menu_buttons_re = r"^(🎬\ Video\ Tutorial|📖\ Work\ Rules|⚡\ Gmail\ Work|👛\ Wallet|👥\ My\ Referrals|💸\ Withdraw|🎧\ Support|🌐\ Language|👑\ Admin\ Panel|🏠\ Main\ Menu|✖️\ Cancel|✦\ New\ Fresh\ Gmail|📦\ Bulk\ Gmail\ Work|♻️\ Old\ Gmail\ Work|✦\ Single\ Fresh\ Gmail|📦\ Bulk\ Fresh\ Gmail|🔐\ Fresh\ Gmail\ 2FA|♻️\ Single\ Old\ Gmail|📦\ Bulk\ Old\ Gmail|🔐\ Old\ Gmail\ 2FA|↩️\ Back\ to\ Gmail\ Work|✅\ Submit\ Gmail|💳\ Bkash|💳\ Nagad|💎\ USDT\ \(BEP\-20\)|🔶\ Binance\ UID|📩\ Pending\ Tasks|⏳\ Held\ Tasks|🔍\ Task\ Search|📂\ User\ Export|🔑\ Password\ Manager|🏷️\ Price\ Manager|💸\ Withdraw\ Requests|⚙️\ System\ Settings|📈\ Live\ Stats|📢\ Broadcast|💾\ Backup\ DB|🔄\ Restore\ DB|♻️\ Old\ Gmail\ Categories|✅\ Approve\ All|✖️\ Reject\ All|📊\ Spreadsheet\ UI|👥\ User\ Management|👑\ Admin\ Control|👥\ Referral\ Settings|👑\ Admin\ Menu|💠\ New\ Used\ Gmail|💠\ Single\ Used\ Gmail|📦\ Bulk\ Used\ Gmail|📋\ Tasks\ &\ Payouts|🏷️\ Prices\ &\ Passwords|👥\ Users\ &\ Broadcast|⚙️\ Settings\ &\ Backup|↩️\ Back\ to\ Admin\ Panel|✦\ New\ Fresh\ Gmail\ \(Admin\)|💠\ New\ Used\ Gmail\ \(Admin\)|♻️\ Old\ Gmail\ \(Admin\))$"
    not_menu_text = filters.TEXT & ~filters.COMMAND & ~filters.Regex(all_menu_buttons_re)

    common_nav_fallbacks = [
        CommandHandler("start", start_command),
        MessageHandler(filters.Regex(btn_main_menu_re), start_command),
        MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
        MessageHandler(filters.Regex(btn_task_re), handle_task_menu),
        MessageHandler(filters.Regex(btn_gmail_re), handle_new_gmail_submenu),
        MessageHandler(filters.Regex(btn_new_single_re), handle_gmail_menu),
        MessageHandler(filters.Regex(btn_new_bulk_re), handle_bulk_gmail_menu),
        MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
        MessageHandler(filters.Regex(btn_used_gmail_re), handle_used_gmail_submenu),
        MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
        MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
        MessageHandler(filters.Regex(btn_old_gmail_re), handle_old_gmail_menu),
        MessageHandler(filters.Regex(btn_old_single_re), handle_old_single_or_bulk_start),
        MessageHandler(filters.Regex(btn_old_bulk_re), handle_old_single_or_bulk_start),
        MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
        MessageHandler(filters.Regex(btn_wallet_re), _auto_cancel_to(handle_wallet_menu)),
        MessageHandler(filters.Regex(btn_ref_re), _auto_cancel_to(handle_referrals)),
        MessageHandler(filters.Regex(btn_support_re), _auto_cancel_to(handle_support)),
        MessageHandler(filters.Regex(btn_video_tut_re), _auto_cancel_to(handle_video_tutorial)),
        MessageHandler(filters.Regex(btn_work_rules_re), _auto_cancel_to(handle_work_rules)),
        MessageHandler(filters.Regex(btn_lang_re), _auto_cancel_to(handle_language)),
        MessageHandler(filters.Regex(btn_admin_re), _auto_cancel_to(handle_admin_panel)),
        MessageHandler(filters.Regex(all_menu_buttons_re), _end_silently),
    ]

    # --- Task Conversation Handler (Group 0) ---
    task_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(btn_task_re), handle_task_menu),
            MessageHandler(filters.Regex(btn_gmail_re), handle_new_gmail_submenu),
            MessageHandler(filters.Regex(btn_new_single_re), handle_gmail_menu),
            MessageHandler(filters.Regex(btn_new_bulk_re), handle_bulk_gmail_menu),
        MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
            MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
            MessageHandler(filters.Regex(btn_used_gmail_re), handle_used_gmail_submenu),
        MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
        MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
        MessageHandler(filters.Regex(btn_old_gmail_re), handle_old_gmail_menu),
            MessageHandler(filters.Regex(btn_old_single_re), handle_old_single_or_bulk_start),
            MessageHandler(filters.Regex(btn_old_bulk_re), handle_old_single_or_bulk_start),
            MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
            MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
            MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
        ],
        states={
            STATE_TASK_CATEGORY: [
                MessageHandler(filters.Regex(btn_gmail_re), handle_new_gmail_submenu),
                MessageHandler(filters.Regex(btn_new_single_re), handle_gmail_menu),
                MessageHandler(filters.Regex(btn_new_bulk_re), handle_bulk_gmail_menu),
        MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
                MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
                MessageHandler(filters.Regex(btn_used_gmail_re), handle_used_gmail_submenu),
        MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
        MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
        MessageHandler(filters.Regex(btn_old_gmail_re), handle_old_gmail_menu),
            ],
            STATE_TASK_NEW_MENU: [
                MessageHandler(filters.Regex(btn_new_single_re), handle_gmail_menu),
                MessageHandler(filters.Regex(btn_new_bulk_re), handle_bulk_gmail_menu),
                MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_new_2fa_re), handle_2fa_gmail_start),
        MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
                MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
                MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
                MessageHandler(filters.Regex(btn_used_gmail_re), handle_used_gmail_submenu),
        MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
        MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
        MessageHandler(filters.Regex(btn_old_gmail_re), handle_old_gmail_menu),
            ],
            STATE_TASK_OLD_MENU: [
                MessageHandler(filters.Regex(btn_old_single_re), handle_old_single_or_bulk_start),
                MessageHandler(filters.Regex(btn_old_bulk_re), handle_old_single_or_bulk_start),
                MessageHandler(filters.Regex(btn_old_2fa_re), handle_2fa_gmail_start),
                MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
                MessageHandler(filters.Regex(btn_gmail_re), handle_gmail_menu),
                MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
            ],
            STATE_TASK_OLD_2FA_CAT: [
                CallbackQueryHandler(old_2fa_category_selected_callback, pattern=r"^old2facat_"),
                CallbackQueryHandler(twofa_cancel_callback, pattern=r"^twofa_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
            ],
            STATE_TASK_OLD_CAT: [
                CallbackQueryHandler(old_category_selected_callback, pattern=r"^oldcat_"),
                MessageHandler(filters.Regex(btn_old_single_re), handle_old_single_or_bulk_start),
                MessageHandler(filters.Regex(btn_old_bulk_re), handle_old_single_or_bulk_start),
                MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
                MessageHandler(filters.Regex(btn_gmail_re), handle_gmail_menu),
                MessageHandler(filters.Regex(btn_bulk_gmail_re), handle_bulk_gmail_menu),
                MessageHandler(filters.Regex(btn_used_gmail_re), handle_used_gmail_submenu),
        MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
        MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
        MessageHandler(filters.Regex(btn_old_gmail_re), handle_old_gmail_menu),
            ],
            STATE_TASK_OLD_SINGLE_INPUT: [
                CallbackQueryHandler(old_single_done_callback, pattern=r"^old_single_done$"),
                CallbackQueryHandler(old_gmail_cancel_callback, pattern=r"^old_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_old_single_submission),
            ],
            STATE_TASK_OLD_BULK_INPUT: [
                CallbackQueryHandler(old_bulk_done_callback, pattern=r"^old_bulk_done$"),
                CallbackQueryHandler(old_gmail_cancel_callback, pattern=r"^old_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_old_bulk_submission),
            ],
            STATE_TASK_GMAIL_INPUT: [
                CallbackQueryHandler(gmail_done_callback, pattern=r"^gmail_done$"),
                CallbackQueryHandler(gmail_cancel_callback, pattern=r"^gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_gmail_submission),
            ],
            STATE_TASK_BULK_GMAIL_INPUT: [
                CallbackQueryHandler(bulk_gmail_done_callback, pattern=r"^bulk_gmail_done$"),
                CallbackQueryHandler(bulk_gmail_cancel_callback, pattern=r"^bulk_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_bulk_gmail_submission),
            ],
            STATE_TASK_USED_MENU: [
                MessageHandler(filters.Regex(btn_used_single_re), handle_used_single_menu),
                MessageHandler(filters.Regex(btn_used_bulk_re), handle_used_bulk_menu),
                MessageHandler(filters.Regex(btn_back_gmail_work_re), handle_task_menu),
            ],
            STATE_TASK_USED_SINGLE_INPUT: [
                CallbackQueryHandler(used_single_done_callback, pattern=r"^used_single_done$"),
                CallbackQueryHandler(used_gmail_cancel_callback, pattern=r"^used_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_used_single_submission),
            ],
            STATE_TASK_USED_BULK_INPUT: [
                CallbackQueryHandler(used_bulk_done_callback, pattern=r"^used_bulk_done$"),
                CallbackQueryHandler(used_gmail_cancel_callback, pattern=r"^used_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_used_bulk_submission),
            ],
            STATE_TASK_2FA_SECRET: [
                CallbackQueryHandler(twofa_done_callback, pattern=r"^twofa_gmail_done$"),
                CallbackQueryHandler(twofa_cancel_callback, pattern=r"^twofa_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_2fa_secret_input),
            ],
            STATE_TASK_2FA_GMAIL_INPUT: [
                CallbackQueryHandler(twofa_cancel_callback, pattern=r"^twofa_gmail_cancel$"),
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, process_2fa_gmail_input),
            ],
            ConversationHandler.TIMEOUT: [
                MessageHandler(filters.ALL, _conversation_timeout_handler),
                CallbackQueryHandler(_conversation_timeout_handler),
            ],
        },
        fallbacks=common_nav_fallbacks,
        conversation_timeout=300,
        per_message=False,
        allow_reentry=True
    )
    app.add_handler(task_conv, group=0)

    # --- Main Navigation Handlers (Group 0, after task_conv) ---
    app.add_handler(CommandHandler("start", start_command), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_wallet_re), handle_wallet_menu), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_ref_re), handle_referrals), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_support_re), handle_support), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_video_tut_re), handle_video_tutorial), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_work_rules_re), handle_work_rules), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_lang_re), handle_language), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_admin_re), handle_admin_panel), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_main_menu_re), start_command), group=0)

    # --- Admin ReplyKeyboard Buttons (Group 0) ---
    app.add_handler(MessageHandler(filters.Regex(btn_adm_grp_tasks_re), handle_admin_group_tasks), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_grp_rates_re), handle_admin_group_rates), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_grp_users_re), handle_admin_group_users), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_grp_sys_re), handle_admin_group_sys), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_back_re), handle_admin_panel), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_hub_fresh_re), admin_hub_fresh_msg), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_hub_used_re), admin_hub_used_msg), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_hub_old_re), admin_hub_old_msg), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_pending_re), admin_pending_tasks), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_held_re), admin_held_tasks), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_pwd_re), admin_password_manager), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_price_re), admin_price_manager), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_wd_re), admin_withdraw_requests), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_sys_re), admin_system_settings), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_stats_re), admin_live_stats), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_excel_re), admin_excel_export_menu), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_user_mgmt_re), admin_user_management), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_admin_mgmt_re), admin_control_panel), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_ref_settings_re), admin_referral_settings), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_backup_re), admin_backup_db), group=0)
    app.add_handler(CommandHandler("backup", admin_backup_db), group=0)
    app.add_handler(MessageHandler(filters.Regex(btn_adm_old_cats_re), admin_old_categories_menu), group=0)

    # --- Withdraw Conversation Handler (Group 1) ---
    withdraw_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(btn_withdraw_re), handle_withdraw_start),
        ],
        states={
            STATE_WD_METHOD: [
                MessageHandler(filters.Regex(btn_bkash_re), handle_withdraw_method),
                MessageHandler(filters.Regex(btn_nagad_re), handle_withdraw_method),
                MessageHandler(filters.Regex(btn_usdt_re), handle_withdraw_method),
                MessageHandler(filters.Regex(btn_binance_uid_re), handle_withdraw_method),
                MessageHandler(filters.Regex(btn_recharge_re), handle_withdraw_method),
            ],
            STATE_WD_OPERATOR: [
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_withdraw_operator),
            ],
            STATE_WD_NUMBER: [
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, handle_withdraw_number),
            ],
            STATE_WD_AMOUNT: [
                MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
                MessageHandler(filters.Regex(btn_main_menu_re), start_command),
                MessageHandler(not_menu_text, handle_withdraw_amount),
            ],
            ConversationHandler.TIMEOUT: [
                MessageHandler(filters.ALL, _conversation_timeout_handler),
            ],
        },
        fallbacks=[
            CommandHandler("start", _end_silently),
            MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
            MessageHandler(filters.Regex(all_menu_buttons_re), _end_silently),
        ],
        conversation_timeout=300,
        per_message=False,
        allow_reentry=True
    )
    app.add_handler(withdraw_conv, group=1)

    # --- Admin Input Conversation Handler (Group 2) ---
    admin_text_conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex(btn_adm_search_re), admin_search_prompt),
            MessageHandler(filters.Regex(btn_adm_export_re), admin_export_prompt),
            MessageHandler(filters.Regex(btn_adm_bcast_re), admin_broadcast_prompt),
            MessageHandler(filters.Regex(btn_adm_bulk_app_re), admin_bulk_approve_prompt),
            MessageHandler(filters.Regex(btn_adm_bulk_rej_re), admin_bulk_reject_prompt),
            MessageHandler(filters.Regex(btn_adm_restore_re), admin_restore_prompt),
            CommandHandler("restore", admin_restore_prompt),
            CallbackQueryHandler(
                admin_callback_handler,
                pattern="^(adm_usr_ban|adm_usr_unban|adm_usr_add_bal|adm_usr_sub_bal|adm_usr_search|adm_usr_set_ref|adm_ref_user_lookup|adm_add_subadmin|adm_rem_subadmin|adm_edit_(?!force_channels_list)|adm_fj_add|adm_oldcat_add|adm_oldcat_editnorm_|adm_oldcat_edit2fa_|adm_pay_ss_wd_|adm_rej_custom_)"
            ),
        ],
        states={
            STATE_ADMIN_SEARCH_QUERY: [
                MessageHandler(not_menu_text, process_admin_text),
            ],
            STATE_ADMIN_EXPORT_USER: [
                MessageHandler(not_menu_text, process_admin_text),
            ],
            STATE_ADMIN_BROADCAST: [
                MessageHandler((filters.ALL & ~filters.COMMAND & ~filters.Regex(all_menu_buttons_re)), process_admin_broadcast_media),
            ],
            STATE_ADMIN_REJECT_REASON: [
                MessageHandler(not_menu_text, process_admin_reject_reason),
            ],
            STATE_ADMIN_SETTING_VAL: [
                MessageHandler(not_menu_text, process_admin_text),
            ],
            STATE_ADMIN_BULK_APPROVE: [
                MessageHandler(not_menu_text, process_bulk_approve),
            ],
            STATE_ADMIN_BULK_REJECT: [
                MessageHandler(not_menu_text, process_bulk_reject),
            ],
            STATE_ADMIN_ADD_SUBADMIN: [
                MessageHandler(not_menu_text, process_admin_add_subadmin),
            ],
            STATE_ADMIN_REM_SUBADMIN: [
                MessageHandler(not_menu_text, process_admin_rem_subadmin),
            ],
            STATE_ADMIN_BAN_USER: [
                MessageHandler(not_menu_text, process_admin_ban_user),
            ],
            STATE_ADMIN_UNBAN_USER: [
                MessageHandler(not_menu_text, process_admin_unban_user),
            ],
            STATE_ADMIN_ADD_BAL: [
                MessageHandler(not_menu_text, process_admin_add_bal),
            ],
            STATE_ADMIN_SUB_BAL: [
                MessageHandler(not_menu_text, process_admin_sub_bal),
            ],
            STATE_ADMIN_USER_SEARCH: [
                MessageHandler(not_menu_text, process_admin_user_search),
            ],
            STATE_ADMIN_FORCE_CHANNELS_EDIT: [
                MessageHandler(not_menu_text, process_admin_force_channels_edit),
            ],
            STATE_ADMIN_SET_REF_BONUS: [
                MessageHandler(not_menu_text, process_admin_set_ref_bonus),
            ],
            STATE_ADMIN_REF_SEARCH: [
                MessageHandler(not_menu_text, process_admin_ref_search),
            ],
            STATE_ADMIN_RESTORE_DB: [
                MessageHandler(filters.Document.ALL, process_admin_restore_db),
                MessageHandler(not_menu_text, process_admin_restore_db),
            ],
            STATE_ADMIN_WELCOME_BANNER: [
                MessageHandler(filters.PHOTO, process_admin_welcome_banner),
                MessageHandler(not_menu_text, process_admin_welcome_banner),
            ],
            STATE_ADMIN_OLD_CAT_EDIT_RATE: [
                MessageHandler(not_menu_text, process_admin_old_cat_edit_rate),
            ],
            STATE_ADMIN_OLD_CAT_ADD: [
                MessageHandler(not_menu_text, process_admin_old_cat_add),
            ],
            STATE_ADMIN_VIDEO_TUTORIAL: [
                MessageHandler(filters.VIDEO, process_admin_video_tutorial),
                MessageHandler(not_menu_text, process_admin_video_tutorial),
            ],
            STATE_ADMIN_WD_SCREENSHOT: [
                MessageHandler(filters.PHOTO, process_admin_wd_screenshot),
                MessageHandler(not_menu_text, process_admin_wd_screenshot),
            ],
            ConversationHandler.TIMEOUT: [
                MessageHandler(filters.ALL, _conversation_timeout_handler),
            ],
        },
        fallbacks=[
            CommandHandler("start", _end_silently),
            MessageHandler(filters.Regex(btn_cancel_re), cancel_operation),
            MessageHandler(filters.Regex(all_menu_buttons_re), _end_silently),
        ],
        conversation_timeout=300,
        per_message=False,
        per_chat=False,
        allow_reentry=True
    )
    app.add_handler(admin_text_conv, group=2)
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST & filters.PHOTO, process_channel_wd_screenshot), group=3)

    # --- Global Callback Query Handlers ---
    app.add_handler(CallbackQueryHandler(language_callback, pattern="^(lang_bn|lang_en)$"))
    app.add_handler(CallbackQueryHandler(check_force_join_cb, pattern="^check_force_join_cb$"))
    app.add_handler(CallbackQueryHandler(admin_excel_export_download_cb, pattern="^adm_xlsx_"))
    app.add_handler(CallbackQueryHandler(admin_excel_clear_cb, pattern="^adm_cls_"))
    app.add_handler(CallbackQueryHandler(
        admin_callback_handler,
        pattern="^(adm_app_sub_|adm_hold_sub_|adm_rej_prompt_|adm_rej_act_|adm_app_wd_|adm_rej_wd_|adm_back_to_admin|adm_toggle_|adm_edit_force_channels_list|adm_fj_del_|adm_fj_clear|adm_oldcat_del_|adm_usr_banned_list|adm_usr_reset_balances|adm_hub_|adm_old_cats_inline|adm_sys_|adm_wd_cfg_|adm_ref_home|adm_ref_toggle|adm_ref_mode_|adm_ref_history_|adm_ref_report_)"
    ))

    app.add_handler(CallbackQueryHandler(expired_callback_fallback), group=0)

    logger.info("Gmail Work BD Bot successfully started!")
    app.run_polling()

if __name__ == "__main__":
    main()