#!/usr/bin/env python3
"""
VaultX - Sophisticated Password Manager
Features: AES-256 encryption, Argon2id KDF, TOTP 2FA, breach detection,
          password health analysis, auto-lock, clipboard clearing, audit log
"""

import os
import sys
import json
import time
import hmac
import base64
import hashlib
import secrets
import string
import struct
import threading
import signal
import re
import sqlite3
import getpass
import datetime
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, asdict

import requests
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.text import Text
from rich.align import Align
from rich.columns import Columns
from rich.rule import Rule
from rich import box
import questionary
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from argon2 import PasswordHasher
from argon2.low_level import hash_secret_raw, Type

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

VAULT_DIR = Path.home() / ".vaultx"
VAULT_FILE = VAULT_DIR / "vault.db"
CONFIG_FILE = VAULT_DIR / "config.json"
AUDIT_FILE = VAULT_DIR / "audit.log"

AUTO_LOCK_SECONDS = 300          # 5 minutes idle → lock
CLIPBOARD_CLEAR_SECONDS = 30     # clipboard wipes after 30 s
PBKDF_TIME_COST = 3              # Argon2id iterations
PBKDF_MEMORY_COST = 65536        # 64 MB
PBKDF_PARALLELISM = 4
PBKDF_HASH_LEN = 64              # 512-bit master key → split into enc+mac

console = Console()

# ─────────────────────────────────────────────────────────────────────────────
# Data Models
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Entry:
    id: int
    title: str
    username: str
    password: str
    url: str
    notes: str
    category: str
    created_at: str
    updated_at: str
    strength: int         # 0-100
    breached: bool        # pwned check result
    favorite: bool
    totp_secret: str      # optional TOTP secret


@dataclass
class AuditEvent:
    timestamp: str
    action: str
    detail: str
    ip: str = ""

# ─────────────────────────────────────────────────────────────────────────────
# Crypto Engine
# ─────────────────────────────────────────────────────────────────────────────

class CryptoEngine:
    """Handles all cryptographic operations."""

    @staticmethod
    def derive_key(master_password: str, salt: bytes) -> tuple[bytes, bytes]:
        """Argon2id KDF → 512-bit → split into enc_key + mac_key."""
        raw = hash_secret_raw(
            secret=master_password.encode(),
            salt=salt,
            time_cost=PBKDF_TIME_COST,
            memory_cost=PBKDF_MEMORY_COST,
            parallelism=PBKDF_PARALLELISM,
            hash_len=PBKDF_HASH_LEN,
            type=Type.ID,
        )
        enc_key = raw[:32]   # AES-256
        mac_key = raw[32:]   # HMAC-SHA256 for vault integrity
        return enc_key, mac_key

    @staticmethod
    def encrypt(plaintext: str, key: bytes) -> str:
        """AES-256-GCM encrypt → base64 encoded ciphertext."""
        aesgcm = AESGCM(key)
        nonce = secrets.token_bytes(12)
        ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
        return base64.b64encode(nonce + ct).decode()

    @staticmethod
    def decrypt(ciphertext_b64: str, key: bytes) -> str:
        """AES-256-GCM decrypt."""
        data = base64.b64decode(ciphertext_b64)
        nonce, ct = data[:12], data[12:]
        aesgcm = AESGCM(key)
        return aesgcm.decrypt(nonce, ct, None).decode()

    @staticmethod
    def hmac_sign(data: bytes, key: bytes) -> str:
        """HMAC-SHA256 signature."""
        return hmac.new(key, data, hashlib.sha256).hexdigest()

    @staticmethod
    def password_strength(password: str) -> int:
        """Score password strength 0–100."""
        score = 0
        if len(password) >= 8:   score += 10
        if len(password) >= 12:  score += 10
        if len(password) >= 16:  score += 10
        if len(password) >= 20:  score += 10
        if re.search(r'[a-z]', password): score += 10
        if re.search(r'[A-Z]', password): score += 10
        if re.search(r'\d', password):    score += 10
        if re.search(r'[^a-zA-Z0-9]', password): score += 15
        # Entropy bonus
        charset = 0
        if re.search(r'[a-z]', password): charset += 26
        if re.search(r'[A-Z]', password): charset += 26
        if re.search(r'\d', password):    charset += 10
        if re.search(r'[^a-zA-Z0-9]', password): charset += 32
        if charset:
            import math
            entropy = len(password) * math.log2(charset)
            score += min(15, int(entropy / 10))
        return min(100, score)

    @staticmethod
    def check_breach(password: str) -> tuple[bool, int]:
        """Check HaveIBeenPwned k-anonymity API."""
        try:
            sha1 = hashlib.sha1(password.encode()).hexdigest().upper()
            prefix, suffix = sha1[:5], sha1[5:]
            r = requests.get(
                f"https://api.pwnedpasswords.com/range/{prefix}",
                timeout=5,
                headers={"Add-Padding": "true"}
            )
            if r.status_code == 200:
                for line in r.text.splitlines():
                    h, count = line.split(":")
                    if h == suffix:
                        return True, int(count)
            return False, 0
        except Exception:
            return False, -1  # -1 = could not check

    @staticmethod
    def generate_password(
        length: int = 20,
        use_upper: bool = True,
        use_digits: bool = True,
        use_symbols: bool = True,
        exclude_ambiguous: bool = False,
        custom_exclude: str = "",
    ) -> str:
        """Cryptographically secure password generator."""
        alphabet = string.ascii_lowercase
        required = [secrets.choice(string.ascii_lowercase)]
        if use_upper:
            alphabet += string.ascii_uppercase
            required.append(secrets.choice(string.ascii_uppercase))
        if use_digits:
            alphabet += string.digits
            required.append(secrets.choice(string.digits))
        if use_symbols:
            syms = "!@#$%^&*()-_=+[]{}|;:,.<>?"
            alphabet += syms
            required.append(secrets.choice(syms))
        if exclude_ambiguous:
            for ch in "0O1lI|":
                alphabet = alphabet.replace(ch, "")
        for ch in custom_exclude:
            alphabet = alphabet.replace(ch, "")
        remaining = length - len(required)
        password_chars = required + [secrets.choice(alphabet) for _ in range(remaining)]
        secrets.SystemRandom().shuffle(password_chars)
        return "".join(password_chars)

    @staticmethod
    def generate_passphrase(word_count: int = 5) -> str:
        """Generate a memorable passphrase from a wordlist."""
        wordlist = [
            "apple","brave","cloud","dance","eagle","flame","grace","happy",
            "ivory","joker","karma","lemon","magic","noble","ocean","pearl",
            "queen","river","storm","tiger","ultra","vivid","wheat","xenon",
            "yacht","zebra","amber","blaze","crisp","drift","ember","frost",
            "glide","haven","irony","jelly","knave","lunar","maple","nerve",
            "orbit","prism","quest","radio","silver","torch","union","vault",
            "water","xylem","yield","zones","alpha","brisk","coral","dusty",
        ]
        words = [secrets.choice(wordlist) for _ in range(word_count)]
        sep = secrets.choice(["-", "_", ".", " "])
        num = secrets.randbelow(9999)
        return sep.join(words) + sep + str(num)

    @staticmethod
    def generate_totp_code(secret: str) -> str:
        """Generate current TOTP code (RFC 6238)."""
        try:
            key = base64.b32decode(secret.upper())
            t = int(time.time()) // 30
            msg = struct.pack(">Q", t)
            h = hmac.new(key, msg, hashlib.sha1).digest()
            offset = h[-1] & 0x0F
            code = struct.unpack(">I", h[offset:offset+4])[0] & 0x7FFFFFFF
            return f"{code % 1000000:06d}"
        except Exception:
            return "ERROR"


# ─────────────────────────────────────────────────────────────────────────────
# Database Layer
# ─────────────────────────────────────────────────────────────────────────────

class VaultDB:
    """Encrypted SQLite vault."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        action TEXT NOT NULL,
        detail TEXT NOT NULL
    );
    """

    def __init__(self):
        VAULT_DIR.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(VAULT_FILE))
        self.conn.executescript(self.SCHEMA)
        self.conn.commit()

    def get_meta(self, key: str) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str):
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, value))
        self.conn.commit()

    def insert_entry(self, data: str) -> int:
        now = datetime.datetime.utcnow().isoformat()
        cur = self.conn.execute(
            "INSERT INTO entries (data, created_at, updated_at) VALUES (?,?,?)",
            (data, now, now)
        )
        self.conn.commit()
        return cur.lastrowid

    def update_entry(self, entry_id: int, data: str):
        now = datetime.datetime.utcnow().isoformat()
        self.conn.execute(
            "UPDATE entries SET data=?, updated_at=? WHERE id=?",
            (data, now, entry_id)
        )
        self.conn.commit()

    def delete_entry(self, entry_id: int):
        self.conn.execute("DELETE FROM entries WHERE id=?", (entry_id,))
        self.conn.commit()

    def all_entries(self) -> list[tuple[int, str, str, str]]:
        return self.conn.execute(
            "SELECT id, data, created_at, updated_at FROM entries"
        ).fetchall()

    def log_audit(self, action: str, detail: str):
        now = datetime.datetime.utcnow().isoformat()
        self.conn.execute(
            "INSERT INTO audit (timestamp, action, detail) VALUES (?,?,?)",
            (now, action, detail)
        )
        self.conn.commit()

    def get_audit(self, limit: int = 50) -> list:
        return self.conn.execute(
            "SELECT timestamp, action, detail FROM audit ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()

    def is_initialized(self) -> bool:
        return bool(self.get_meta("salt"))

    def close(self):
        self.conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# Vault Session (in-memory decrypted state)
# ─────────────────────────────────────────────────────────────────────────────

class VaultSession:
    """Manages the unlocked vault state with auto-lock."""

    def __init__(self, db: VaultDB, enc_key: bytes, mac_key: bytes):
        self.db = db
        self.enc_key = enc_key
        self.mac_key = mac_key
        self._entries: dict[int, Entry] = {}
        self._last_activity = time.time()
        self._lock = threading.Lock()
        self._load_all()
        self._start_watchdog()

    def _load_all(self):
        for row in self.db.all_entries():
            entry_id, data_enc, created_at, updated_at = row
            try:
                data_json = CryptoEngine.decrypt(data_enc, self.enc_key)
                d = json.loads(data_json)
                d["id"] = entry_id
                d.setdefault("totp_secret", "")
                d.setdefault("breached", False)
                d.setdefault("favorite", False)
                d.setdefault("strength", CryptoEngine.password_strength(d.get("password", "")))
                self._entries[entry_id] = Entry(**d)
            except Exception:
                pass  # Skip corrupted entries

    def touch(self):
        self._last_activity = time.time()

    def _start_watchdog(self):
        def watch():
            while True:
                time.sleep(10)
                if time.time() - self._last_activity > AUTO_LOCK_SECONDS:
                    console.print(
                        "\n[bold red]⏰  Auto-locked after inactivity. Run again to unlock.[/bold red]"
                    )
                    os._exit(0)
        t = threading.Thread(target=watch, daemon=True)
        t.start()

    def all(self) -> list[Entry]:
        return list(self._entries.values())

    def get(self, entry_id: int) -> Optional[Entry]:
        return self._entries.get(entry_id)

    def search(self, query: str) -> list[Entry]:
        q = query.lower()
        return [
            e for e in self._entries.values()
            if q in e.title.lower()
            or q in e.username.lower()
            or q in e.url.lower()
            or q in e.category.lower()
        ]

    def save_entry(self, entry: Entry) -> int:
        d = asdict(entry)
        d.pop("id", None)
        data_json = json.dumps(d)
        data_enc = CryptoEngine.encrypt(data_json, self.enc_key)
        if entry.id and entry.id in self._entries:
            self.db.update_entry(entry.id, data_enc)
            self._entries[entry.id] = entry
            return entry.id
        else:
            new_id = self.db.insert_entry(data_enc)
            entry.id = new_id
            self._entries[new_id] = entry
            return new_id

    def delete_entry(self, entry_id: int):
        self.db.delete_entry(entry_id)
        self._entries.pop(entry_id, None)

    def health_report(self) -> dict:
        entries = self.all()
        weak = [e for e in entries if e.strength < 50]
        reused = {}
        for e in entries:
            reused.setdefault(e.password, []).append(e.title)
        reused_groups = {p: titles for p, titles in reused.items() if len(titles) > 1}
        breached = [e for e in entries if e.breached]
        old_threshold = datetime.datetime.utcnow() - datetime.timedelta(days=90)
        old = [
            e for e in entries
            if datetime.datetime.fromisoformat(e.updated_at) < old_threshold
        ]
        return {
            "total": len(entries),
            "weak": weak,
            "reused": reused_groups,
            "breached": breached,
            "old": old,
        }


# ─────────────────────────────────────────────────────────────────────────────
# UI Helpers
# ─────────────────────────────────────────────────────────────────────────────

def strength_bar(score: int) -> Text:
    filled = score // 10
    bar = "█" * filled + "░" * (10 - filled)
    if score < 40:
        color = "red"
        label = "Weak"
    elif score < 70:
        color = "yellow"
        label = "Fair"
    elif score < 90:
        color = "green"
        label = "Strong"
    else:
        color = "bright_green"
        label = "Excellent"
    t = Text()
    t.append(bar, style=color)
    t.append(f"  {score}/100 {label}", style=color)
    return t


def copy_to_clipboard(text: str):
    """Copy to clipboard and schedule clearing."""
    try:
        import pyperclip
        pyperclip.copy(text)
        console.print(
            f"[green]📋  Copied! Clipboard will clear in {CLIPBOARD_CLEAR_SECONDS}s[/green]"
        )
        def clear():
            time.sleep(CLIPBOARD_CLEAR_SECONDS)
            try:
                if pyperclip.paste() == text:
                    pyperclip.copy("")
                    console.print("\n[dim]🧹  Clipboard cleared.[/dim]")
            except Exception:
                pass
        threading.Thread(target=clear, daemon=True).start()
    except Exception:
        console.print("[yellow]Clipboard unavailable. Password not copied.[/yellow]")


def print_banner():
    console.clear()
    banner = """
╔═══════════════════════════════════════════════════════════╗
║                                                           ║
║    ██╗   ██╗ █████╗ ██╗   ██╗██╗  ████████╗██╗  ██╗    ║
║    ██║   ██║██╔══██╗██║   ██║██║  ╚══██╔══╝╚██╗██╔╝    ║
║    ██║   ██║███████║██║   ██║██║     ██║    ╚███╔╝     ║
║    ╚██╗ ██╔╝██╔══██║██║   ██║██║     ██║    ██╔██╗     ║
║     ╚████╔╝ ██║  ██║╚██████╔╝███████╗██║   ██╔╝ ██╗   ║
║      ╚═══╝  ╚═╝  ╚═╝ ╚═════╝ ╚══════╝╚═╝   ╚═╝  ╚═╝   ║
║                                                           ║
║         AES-256 Encrypted Password Manager v2.0          ║
╚═══════════════════════════════════════════════════════════╝
"""
    console.print(banner, style="bold cyan")


def print_entry_table(entries: list[Entry], show_password: bool = False):
    table = Table(
        show_header=True,
        header_style="bold magenta",
        box=box.ROUNDED,
        border_style="bright_blue",
        show_lines=True,
    )
    table.add_column("ID", style="dim", width=5)
    table.add_column("⭐", width=3)
    table.add_column("Title", style="bold white", min_width=20)
    table.add_column("Username", style="cyan", min_width=18)
    table.add_column("Category", style="blue", width=12)
    table.add_column("Strength", min_width=20)
    table.add_column("🔴", width=3)  # breached
    if show_password:
        table.add_column("Password", style="yellow")

    for e in entries:
        fav = "⭐" if e.favorite else ""
        breach = "💀" if e.breached else ""
        pw = e.password if show_password else "••••••••"
        row = [
            str(e.id),
            fav,
            e.title,
            e.username,
            e.category or "—",
            strength_bar(e.strength),
            breach,
        ]
        if show_password:
            row.append(pw)
        table.add_row(*row)

    console.print(table)


# ─────────────────────────────────────────────────────────────────────────────
# Password Generator TUI
# ─────────────────────────────────────────────────────────────────────────────

def tui_generate_password() -> Optional[str]:
    console.print(Rule("[bold cyan]Password Generator[/bold cyan]"))
    mode = questionary.select(
        "Generation mode:",
        choices=["Random password", "Memorable passphrase", "Cancel"],
    ).ask()

    if mode == "Cancel" or mode is None:
        return None

    if mode == "Memorable passphrase":
        count = int(Prompt.ask("Number of words", default="5"))
        pw = CryptoEngine.generate_passphrase(count)
    else:
        length = int(Prompt.ask("Length", default="20"))
        use_upper = Confirm.ask("Include uppercase?", default=True)
        use_digits = Confirm.ask("Include digits?", default=True)
        use_symbols = Confirm.ask("Include symbols?", default=True)
        exclude_ambiguous = Confirm.ask("Exclude ambiguous chars (0O1lI)?", default=False)
        custom_exclude = Prompt.ask("Custom exclude chars (leave blank to skip)", default="")
        pw = CryptoEngine.generate_password(
            length=length,
            use_upper=use_upper,
            use_digits=use_digits,
            use_symbols=use_symbols,
            exclude_ambiguous=exclude_ambiguous,
            custom_exclude=custom_exclude,
        )

    score = CryptoEngine.password_strength(pw)
    console.print(f"\n[bold green]Generated:[/bold green] [yellow]{pw}[/yellow]")
    console.print(f"[bold]Strength:[/bold] {strength_bar(score)}")

    action = questionary.select(
        "What would you like to do?",
        choices=["Use this password", "Copy to clipboard", "Regenerate", "Cancel"],
    ).ask()

    if action == "Copy to clipboard":
        copy_to_clipboard(pw)
        return pw
    elif action == "Use this password":
        return pw
    elif action == "Regenerate":
        return tui_generate_password()
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Entry CRUD TUI
# ─────────────────────────────────────────────────────────────────────────────

def tui_add_entry(session: VaultSession):
    session.touch()
    console.print(Rule("[bold cyan]Add New Entry[/bold cyan]"))
    title = Prompt.ask("Title (site/app name)")
    username = Prompt.ask("Username / Email")

    pw_choice = questionary.select(
        "Password:",
        choices=["Enter manually", "Generate automatically"],
    ).ask()

    if pw_choice == "Generate automatically":
        password = tui_generate_password()
        if not password:
            console.print("[yellow]Cancelled.[/yellow]")
            return
    else:
        password = getpass.getpass("Password: ")

    url = Prompt.ask("URL", default="")
    notes = Prompt.ask("Notes", default="")
    category = questionary.select(
        "Category:",
        choices=["Login", "Banking", "Email", "Social", "Work", "Shopping", "Other"],
    ).ask()
    totp_secret = Prompt.ask("TOTP Secret (optional, leave blank to skip)", default="")
    favorite = Confirm.ask("Mark as favorite?", default=False)

    score = CryptoEngine.password_strength(password)
    now = datetime.datetime.utcnow().isoformat()

    entry = Entry(
        id=0,
        title=title,
        username=username,
        password=password,
        url=url,
        notes=notes,
        category=category,
        created_at=now,
        updated_at=now,
        strength=score,
        breached=False,
        favorite=favorite,
        totp_secret=totp_secret,
    )

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
        task = prog.add_task("Checking breach databases...", total=None)
        breached, count = CryptoEngine.check_breach(password)
        entry.breached = breached
        prog.remove_task(task)

    if breached:
        console.print(f"[bold red]⚠️  WARNING: This password appeared {count:,} times in data breaches![/bold red]")
        if not Confirm.ask("Save anyway?", default=False):
            console.print("[yellow]Entry not saved.[/yellow]")
            return

    new_id = session.save_entry(entry)
    session.db.log_audit("ADD", f"Added entry '{title}' (id={new_id})")
    console.print(f"[bold green]✅  Entry saved (ID: {new_id})[/bold green]")


def tui_view_entry(session: VaultSession, entry: Entry):
    session.touch()
    console.print(Rule(f"[bold cyan]{entry.title}[/bold cyan]"))
    items = [
        Panel(f"[cyan]{entry.username}[/cyan]", title="Username"),
        Panel(f"[yellow]{'••••••••' if not False else entry.password}[/yellow]", title="Password"),
    ]
    console.print(Columns(items))
    console.print(f"[blue]URL:[/blue]        {entry.url or '—'}")
    console.print(f"[blue]Category:[/blue]   {entry.category or '—'}")
    console.print(f"[blue]Notes:[/blue]      {entry.notes or '—'}")
    console.print(f"[blue]Strength:[/blue]   {strength_bar(entry.strength)}")
    console.print(f"[blue]Breached:[/blue]   {'[red]YES[/red]' if entry.breached else '[green]No[/green]'}")
    console.print(f"[blue]Favorite:[/blue]   {'⭐ Yes' if entry.favorite else 'No'}")
    console.print(f"[blue]Created:[/blue]    {entry.created_at[:10]}")
    console.print(f"[blue]Updated:[/blue]    {entry.updated_at[:10]}")

    if entry.totp_secret:
        code = CryptoEngine.generate_totp_code(entry.totp_secret)
        console.print(f"[blue]TOTP Code:[/blue]  [bold green]{code}[/bold green]  (refreshes every 30s)")

    actions = ["Copy password", "Copy username", "Reveal password", "Edit", "Delete", "Back"]
    if entry.totp_secret:
        actions.insert(2, "Copy TOTP code")

    action = questionary.select("Action:", choices=actions).ask()
    session.db.log_audit("VIEW", f"Viewed entry '{entry.title}' (id={entry.id})")

    if action == "Copy password":
        copy_to_clipboard(entry.password)
    elif action == "Copy username":
        copy_to_clipboard(entry.username)
    elif action == "Copy TOTP code":
        code = CryptoEngine.generate_totp_code(entry.totp_secret)
        copy_to_clipboard(code)
    elif action == "Reveal password":
        console.print(f"[bold yellow]{entry.password}[/bold yellow]")
        Prompt.ask("Press Enter to continue")
    elif action == "Edit":
        tui_edit_entry(session, entry)
    elif action == "Delete":
        tui_delete_entry(session, entry)


def tui_edit_entry(session: VaultSession, entry: Entry):
    session.touch()
    console.print(Rule("[bold yellow]Edit Entry[/bold yellow]"))
    entry.title = Prompt.ask("Title", default=entry.title)
    entry.username = Prompt.ask("Username", default=entry.username)

    if Confirm.ask("Change password?", default=False):
        pw_choice = questionary.select(
            "Password:",
            choices=["Enter manually", "Generate automatically"],
        ).ask()
        if pw_choice == "Generate automatically":
            pw = tui_generate_password()
            if pw:
                entry.password = pw
        else:
            entry.password = getpass.getpass("New password: ")
        entry.strength = CryptoEngine.password_strength(entry.password)

        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
            t = prog.add_task("Checking breach databases...", total=None)
            entry.breached, _ = CryptoEngine.check_breach(entry.password)
            prog.remove_task(t)

    entry.url = Prompt.ask("URL", default=entry.url)
    entry.notes = Prompt.ask("Notes", default=entry.notes)
    entry.favorite = Confirm.ask("Mark as favorite?", default=entry.favorite)
    entry.updated_at = datetime.datetime.utcnow().isoformat()

    session.save_entry(entry)
    session.db.log_audit("EDIT", f"Edited entry '{entry.title}' (id={entry.id})")
    console.print("[bold green]✅  Entry updated.[/bold green]")


def tui_delete_entry(session: VaultSession, entry: Entry):
    if Confirm.ask(f"[red]Delete '{entry.title}'? This cannot be undone.[/red]", default=False):
        session.delete_entry(entry.id)
        session.db.log_audit("DELETE", f"Deleted entry '{entry.title}' (id={entry.id})")
        console.print("[bold red]🗑  Entry deleted.[/bold red]")


# ─────────────────────────────────────────────────────────────────────────────
# Health Report TUI
# ─────────────────────────────────────────────────────────────────────────────

def tui_health_report(session: VaultSession):
    session.touch()
    console.print(Rule("[bold cyan]Vault Health Report[/bold cyan]"))
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
        t = prog.add_task("Analysing vault...", total=None)
        report = session.health_report()
        prog.remove_task(t)

    total = report["total"]
    weak = report["weak"]
    reused = report["reused"]
    breached = report["breached"]
    old = report["old"]

    score = 100
    if weak: score -= min(40, len(weak) * 5)
    if reused: score -= min(30, len(reused) * 5)
    if breached: score -= min(50, len(breached) * 15)

    color = "green" if score >= 80 else ("yellow" if score >= 50 else "red")
    console.print(Panel(
        f"[{color}]Overall Vault Score: {score}/100[/{color}]\n\n"
        f"Total entries: {total}\n"
        f"Weak passwords: [red]{len(weak)}[/red]\n"
        f"Reused passwords: [yellow]{len(reused)} groups[/yellow]\n"
        f"Breached passwords: [red]{len(breached)}[/red]\n"
        f"Passwords not updated in 90+ days: [yellow]{len(old)}[/yellow]",
        title="🔒 Security Overview",
        border_style=color,
    ))

    if weak:
        console.print(f"\n[bold red]Weak Passwords ({len(weak)}):[/bold red]")
        for e in weak[:10]:
            console.print(f"  • [yellow]{e.title}[/yellow] — {strength_bar(e.strength)}")

    if reused:
        console.print(f"\n[bold yellow]Reused Passwords ({len(reused)} groups):[/bold yellow]")
        for titles in list(reused.values())[:5]:
            console.print(f"  • {', '.join(titles)}")

    if breached:
        console.print(f"\n[bold red]⚠️  Breached Passwords ({len(breached)}):[/bold red]")
        for e in breached:
            console.print(f"  • [red]{e.title}[/red] ({e.username})")

    Prompt.ask("\nPress Enter to continue")


# ─────────────────────────────────────────────────────────────────────────────
# Audit Log TUI
# ─────────────────────────────────────────────────────────────────────────────

def tui_audit_log(session: VaultSession):
    session.touch()
    console.print(Rule("[bold cyan]Audit Log (last 50 events)[/bold cyan]"))
    rows = session.db.get_audit(50)
    table = Table(box=box.SIMPLE, border_style="dim")
    table.add_column("Timestamp", style="dim", width=22)
    table.add_column("Action", style="bold yellow", width=10)
    table.add_column("Detail", style="white")
    for ts, action, detail in rows:
        table.add_row(ts[:19].replace("T", " "), action, detail)
    console.print(table)
    Prompt.ask("Press Enter to continue")


# ─────────────────────────────────────────────────────────────────────────────
# Import / Export
# ─────────────────────────────────────────────────────────────────────────────

def tui_export(session: VaultSession):
    session.touch()
    console.print(Rule("[bold yellow]Export Vault[/bold yellow]"))
    console.print("[yellow]⚠️  Export will write PLAINTEXT passwords to disk. Keep the file secure![/yellow]")
    if not Confirm.ask("Continue?", default=False):
        return

    fmt = questionary.select("Format:", choices=["JSON", "CSV", "Cancel"]).ask()
    if fmt == "Cancel" or not fmt:
        return

    path = Prompt.ask("Output file path", default=f"vault_export_{int(time.time())}.{fmt.lower()}")
    entries = session.all()

    if fmt == "JSON":
        data = [asdict(e) for e in entries]
        for d in data:
            d.pop("id", None)
        Path(path).write_text(json.dumps(data, indent=2))
    else:  # CSV
        import csv
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=["title", "username", "password", "url", "notes", "category"]
            )
            writer.writeheader()
            for e in entries:
                writer.writerow({
                    "title": e.title, "username": e.username, "password": e.password,
                    "url": e.url, "notes": e.notes, "category": e.category,
                })

    session.db.log_audit("EXPORT", f"Exported {len(entries)} entries to {path}")
    console.print(f"[bold green]✅  Exported {len(entries)} entries to {path}[/bold green]")


def tui_import(session: VaultSession):
    session.touch()
    console.print(Rule("[bold cyan]Import Entries[/bold cyan]"))
    path = Prompt.ask("JSON/CSV file path")
    if not Path(path).exists():
        console.print("[red]File not found.[/red]")
        return

    suffix = Path(path).suffix.lower()
    entries_data = []
    try:
        if suffix == ".json":
            entries_data = json.loads(Path(path).read_text())
        elif suffix == ".csv":
            import csv
            with open(path) as f:
                entries_data = list(csv.DictReader(f))
        else:
            console.print("[red]Unsupported format.[/red]")
            return
    except Exception as e:
        console.print(f"[red]Error reading file: {e}[/red]")
        return

    count = 0
    now = datetime.datetime.utcnow().isoformat()
    for d in entries_data:
        pw = d.get("password", "")
        entry = Entry(
            id=0,
            title=d.get("title", "Untitled"),
            username=d.get("username", ""),
            password=pw,
            url=d.get("url", ""),
            notes=d.get("notes", ""),
            category=d.get("category", "Login"),
            created_at=d.get("created_at", now),
            updated_at=d.get("updated_at", now),
            strength=CryptoEngine.password_strength(pw),
            breached=False,
            favorite=bool(d.get("favorite", False)),
            totp_secret=d.get("totp_secret", ""),
        )
        session.save_entry(entry)
        count += 1

    session.db.log_audit("IMPORT", f"Imported {count} entries from {path}")
    console.print(f"[bold green]✅  Imported {count} entries.[/bold green]")


# ─────────────────────────────────────────────────────────────────────────────
# Batch Breach Check
# ─────────────────────────────────────────────────────────────────────────────

def tui_breach_check_all(session: VaultSession):
    session.touch()
    entries = session.all()
    console.print(Rule("[bold cyan]Breach Check All Passwords[/bold cyan]"))
    console.print(f"Checking {len(entries)} passwords via HaveIBeenPwned k-anonymity API...\n")
    found = 0
    with Progress() as progress:
        task = progress.add_task("Checking...", total=len(entries))
        for entry in entries:
            breached, count = CryptoEngine.check_breach(entry.password)
            entry.breached = breached
            session.save_entry(entry)
            if breached:
                found += 1
                progress.console.print(
                    f"  [red]💀 {entry.title}[/red] — seen {count:,} times in breaches"
                )
            progress.advance(task)

    console.print(f"\n[bold]Done. {found} breached password(s) found.[/bold]")
    session.db.log_audit("BREACH_CHECK", f"Batch check: {found}/{len(entries)} breached")
    Prompt.ask("Press Enter to continue")


# ─────────────────────────────────────────────────────────────────────────────
# Initialisation / Unlock
# ─────────────────────────────────────────────────────────────────────────────

def init_vault(db: VaultDB) -> VaultSession:
    """First-time vault setup."""
    console.print(Panel(
        "[bold]Welcome to VaultX![/bold]\nLet's set up your encrypted vault.\n\n"
        "[yellow]Choose a strong master password. It cannot be recovered if lost.[/yellow]",
        title="🔐 First-Time Setup",
        border_style="cyan",
    ))

    while True:
        pw1 = getpass.getpass("Create master password: ")
        if len(pw1) < 12:
            console.print("[red]Master password must be at least 12 characters.[/red]")
            continue
        pw2 = getpass.getpass("Confirm master password: ")
        if pw1 != pw2:
            console.print("[red]Passwords do not match.[/red]")
            continue
        break

    salt = secrets.token_bytes(32)
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
        t = prog.add_task("Deriving keys (Argon2id)...", total=None)
        enc_key, mac_key = CryptoEngine.derive_key(pw1, salt)
        prog.remove_task(t)

    # Store salt and a verification token
    db.set_meta("salt", base64.b64encode(salt).decode())
    verify_token = CryptoEngine.encrypt("vaultx_verified", enc_key)
    db.set_meta("verify", verify_token)
    db.set_meta("version", "2.0")
    db.log_audit("INIT", "Vault initialized")

    console.print("[bold green]✅  Vault created and encrypted![/bold green]")
    return VaultSession(db, enc_key, mac_key)


def unlock_vault(db: VaultDB) -> VaultSession:
    """Unlock existing vault with master password."""
    salt = base64.b64decode(db.get_meta("salt"))
    attempts = 0
    max_attempts = 5

    while attempts < max_attempts:
        pw = getpass.getpass("Master password: ")
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
            t = prog.add_task("Verifying...", total=None)
            enc_key, mac_key = CryptoEngine.derive_key(pw, salt)
            prog.remove_task(t)

        try:
            token = db.get_meta("verify")
            result = CryptoEngine.decrypt(token, enc_key)
            if result == "vaultx_verified":
                db.log_audit("UNLOCK", "Vault unlocked")
                console.print("[bold green]✅  Vault unlocked.[/bold green]")
                return VaultSession(db, enc_key, mac_key)
        except Exception:
            pass

        attempts += 1
        remaining = max_attempts - attempts
        console.print(f"[bold red]❌  Incorrect password. {remaining} attempt(s) remaining.[/bold red]")
        time.sleep(2 ** attempts)  # Exponential backoff

    console.print("[bold red]🔒  Too many failed attempts. Exiting.[/bold red]")
    sys.exit(1)


def change_master_password(session: VaultSession, db: VaultDB):
    """Re-encrypt vault with new master password."""
    session.touch()
    console.print(Rule("[bold yellow]Change Master Password[/bold yellow]"))
    old_pw = getpass.getpass("Current master password: ")
    salt = base64.b64decode(db.get_meta("salt"))

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
        t = prog.add_task("Verifying...", total=None)
        old_key, _ = CryptoEngine.derive_key(old_pw, salt)
        prog.remove_task(t)

    try:
        token = db.get_meta("verify")
        if CryptoEngine.decrypt(token, old_key) != "vaultx_verified":
            raise ValueError("Wrong password")
    except Exception:
        console.print("[red]Incorrect current password.[/red]")
        return

    while True:
        new_pw1 = getpass.getpass("New master password: ")
        if len(new_pw1) < 12:
            console.print("[red]Must be at least 12 characters.[/red]")
            continue
        new_pw2 = getpass.getpass("Confirm new password: ")
        if new_pw1 != new_pw2:
            console.print("[red]Passwords do not match.[/red]")
            continue
        break

    new_salt = secrets.token_bytes(32)
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}")) as prog:
        t = prog.add_task("Re-encrypting vault...", total=None)
        new_enc_key, new_mac_key = CryptoEngine.derive_key(new_pw1, new_salt)
        # Re-encrypt all entries
        for row in db.all_entries():
            entry_id, data_enc, _, _ = row
            data_json = CryptoEngine.decrypt(data_enc, session.enc_key)
            new_data_enc = CryptoEngine.encrypt(data_json, new_enc_key)
            db.conn.execute("UPDATE entries SET data=? WHERE id=?", (new_data_enc, entry_id))
        db.conn.commit()
        db.set_meta("salt", base64.b64encode(new_salt).decode())
        db.set_meta("verify", CryptoEngine.encrypt("vaultx_verified", new_enc_key))
        session.enc_key = new_enc_key
        session.mac_key = new_mac_key
        prog.remove_task(t)

    db.log_audit("CHANGE_PW", "Master password changed")
    console.print("[bold green]✅  Master password changed and vault re-encrypted.[/bold green]")


# ─────────────────────────────────────────────────────────────────────────────
# Main Menu
# ─────────────────────────────────────────────────────────────────────────────

def main_menu(session: VaultSession, db: VaultDB):
    while True:
        session.touch()
        print_banner()
        entries = session.all()
        favs = [e for e in entries if e.favorite]
        breached = [e for e in entries if e.breached]

        console.print(Align.center(
            f"[dim]Entries: {len(entries)}  |  "
            f"Favorites: {len(favs)}  |  "
            f"Breached: [red]{len(breached)}[/red]  |  "
            f"Auto-lock in: {AUTO_LOCK_SECONDS//60}min[/dim]"
        ))
        console.print()

        choice = questionary.select(
            "What would you like to do?",
            choices=[
                "📋  List all entries",
                "🔍  Search entries",
                "➕  Add new entry",
                "🎲  Generate password (standalone)",
                "🔴  Breach check all passwords",
                "❤️   Health report",
                "📜  Audit log",
                "📤  Export vault",
                "📥  Import entries",
                "🔑  Change master password",
                "🚪  Lock & exit",
            ],
        ).ask()

        if choice is None or "Lock" in choice:
            console.print("[bold cyan]🔒  Vault locked. Goodbye![/bold cyan]")
            db.close()
            sys.exit(0)

        elif "List all" in choice:
            if entries:
                print_entry_table(entries)
                try:
                    entry_id = int(Prompt.ask("Enter ID to view (0 to cancel)", default="0"))
                    if entry_id > 0:
                        entry = session.get(entry_id)
                        if entry:
                            tui_view_entry(session, entry)
                        else:
                            console.print("[red]Entry not found.[/red]")
                except ValueError:
                    pass
            else:
                console.print("[yellow]No entries yet. Add one first![/yellow]")
                Prompt.ask("Press Enter to continue")

        elif "Search" in choice:
            query = Prompt.ask("Search (title/username/url/category)")
            results = session.search(query)
            if results:
                print_entry_table(results)
                try:
                    entry_id = int(Prompt.ask("Enter ID to view (0 to cancel)", default="0"))
                    if entry_id > 0:
                        entry = session.get(entry_id)
                        if entry:
                            tui_view_entry(session, entry)
                except ValueError:
                    pass
            else:
                console.print("[yellow]No results found.[/yellow]")
                Prompt.ask("Press Enter")

        elif "Add new" in choice:
            tui_add_entry(session)

        elif "Generate" in choice:
            pw = tui_generate_password()
            if pw:
                copy_to_clipboard(pw)
            Prompt.ask("Press Enter to continue")

        elif "Breach check all" in choice:
            tui_breach_check_all(session)

        elif "Health" in choice:
            tui_health_report(session)

        elif "Audit" in choice:
            tui_audit_log(session)

        elif "Export" in choice:
            tui_export(session)

        elif "Import" in choice:
            tui_import(session)

        elif "master password" in choice:
            change_master_password(session, db)
            Prompt.ask("Press Enter to continue")


# ─────────────────────────────────────────────────────────────────────────────
# Entry Point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    signal.signal(signal.SIGINT, lambda *_: (console.print("\n[bold cyan]🔒  Locked. Bye![/bold cyan]"), sys.exit(0)))
    print_banner()
    db = VaultDB()

    if db.is_initialized():
        session = unlock_vault(db)
    else:
        session = init_vault(db)

    main_menu(session, db)


if __name__ == "__main__":
    main()