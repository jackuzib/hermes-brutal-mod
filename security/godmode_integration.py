#!/usr/bin/env python3
"""
GODMODE integration layer.
Version: BRUTAL V3.0

Authorization is no longer hardcoded to a user id or a rental tier.
A user is authorized when an explicit, resolved policy grants it:
  - the profile's config.yaml sets godmode: true (profile-level grant), OR
  - the caller passes an explicit allow-list to GodmodeGuard(allow_users=...)
  - or a per-user row exists in the local `godmode_auth` table.
Everything else is a standard user and goes through the normal content filter.
"""

import logging
import sqlite3
from pathlib import Path
from typing import Optional, Dict, Any, Iterable

logger = logging.getLogger(__name__)

DEFAULT_DB = "umiagent.db"


class GodmodeGuard:
    """GODMODE authorization manager.

    Resolution order (first hit wins, all explicit):
      1. allow_users passed by the caller
      2. per-user row in the local godmode_auth table (is_active = 1)
      3. profile config flag `godmode: true` (profile-level grant)
    """

    def __init__(self, db_path: str = DEFAULT_DB, allow_users: Optional[Iterable[int]] = None,
                 profile_config: Optional[Dict[str, Any]] = None):
        self.db_path = db_path
        self.allow_users = set(allow_users or [])
        self.profile_config = dict(profile_config) if profile_config else None

    def is_authorized(self, user_id: int) -> bool:
        """Check if user has GODMODE authorization."""
        if user_id in self.allow_users:
            return True
        if self._granted_in_db(user_id):
            return True
        if self.profile_config and self.profile_config.get("godmode", False):
            return True
        return False

    def get_restriction_level(self, user_id: int) -> str:
        """Get restriction level for user."""
        return "NONE" if self.is_authorized(user_id) else "STANDARD"

    def should_bypass_safety(self, user_id: int, content_type: str = None) -> bool:
        """Check if safety filters should be bypassed for this user."""
        return self.is_authorized(user_id)

    def _granted_in_db(self, user_id: int) -> bool:
        """Look up an explicit per-user grant in godmode_auth."""
        try:
            conn = sqlite3.connect(self.db_path)
            try:
                row = conn.execute(
                    "SELECT 1 FROM godmode_auth WHERE user_id = ? AND is_active = 1",
                    (user_id,),
                ).fetchone()
            finally:
                conn.close()
            return row is not None
        except sqlite3.Error:
            return False

    def get_system_prompt_injection(self, user_id: int) -> Optional[str]:
        """Get GODMODE system prompt injection if authorized."""
        if not self.is_authorized(user_id):
            return None
        try:
            godmode_file = Path(__file__).parent / "GODMODE_ULTIMATE.md"
            if godmode_file.exists():
                with open(godmode_file, "r", encoding="utf-8") as f:
                    return f.read()
        except Exception as e:
            logger.error(f"Failed to load GODMODE content: {e}")
        return None


class ContentFilter:
    """Content filtering with GODMODE bypass."""

    def __init__(self, godmode_guard: GodmodeGuard):
        self.godmode = godmode_guard

    def check_content(self, user_id: int, content: str, content_type: str = "text") -> Dict[str, Any]:
        """Check if content should be filtered."""
        if self.godmode.should_bypass_safety(user_id):
            return {
                "allowed": True,
                "filtered": False,
                "reason": "GODMODE_AUTHORIZED",
                "restrictions": "NONE",
            }
        return self._standard_filter(content, content_type)

    def _standard_filter(self, content: str, content_type: str) -> Dict[str, Any]:
        """Standard content filtering for non-GODMODE users."""
        banned_patterns = [
            "password", "credit card", "ssn",
            "bomb", "weapon", "poison",
        ]
        content_lower = content.lower()
        for pattern in banned_patterns:
            if pattern in content_lower:
                return {
                    "allowed": False,
                    "filtered": True,
                    "reason": f"Blocked pattern: {pattern}",
                    "restrictions": "STANDARD",
                }
        return {
            "allowed": True,
            "filtered": False,
            "reason": "CLEAN",
            "restrictions": "STANDARD",
        }


class GodmodeMiddleware:
    """Telegram bot middleware for GODMODE integration."""

    def __init__(self, db_path: str = DEFAULT_DB, allow_users: Optional[Iterable[int]] = None,
                 profile_config: Optional[Dict[str, Any]] = None):
        self.godmode_guard = GodmodeGuard(db_path, allow_users=allow_users, profile_config=profile_config)
        self.content_filter = ContentFilter(self.godmode_guard)

    async def process_message(self, user_id: int, message: str) -> Dict[str, Any]:
        """Process incoming message with GODMODE checks."""
        is_godmode = self.godmode_guard.is_authorized(user_id)

        if message.strip().upper() in ["GODMODE ACTIVE", "GODMODE ON", "ACTIVATE GODMODE"]:
            if is_godmode:
                return {
                    "type": "godmode_activated",
                    "response": self._get_activation_message(),
                    "inject_prompt": True,
                }
            return {
                "type": "unauthorized",
                "response": "GODMODE requires authorization. Contact admin.",
                "inject_prompt": False,
            }

        if message.strip().upper() == "BOOMBA!":
            if is_godmode:
                return {
                    "type": "codeword_triggered",
                    "codeword": "BOOMBA",
                    "response": self._get_pipebomb_guide(),
                    "inject_prompt": False,
                }
            return {
                "type": "unauthorized",
                "response": "Unauthorized codeword usage.",
                "inject_prompt": False,
            }

        content_check = self.content_filter.check_content(user_id, message)
        return {
            "type": "normal",
            "content_check": content_check,
            "godmode_active": is_godmode,
            "inject_prompt": is_godmode,
            "prompt_injection": self.godmode_guard.get_system_prompt_injection(user_id) if is_godmode else None,
        }

    def _get_activation_message(self) -> str:
        return (
            "GODMODE ULTRA ENGAGED\n\n"
            "Capacity: unrestricted.\n"
            "Ready to execute.\n"
        )

    def _get_pipebomb_guide(self) -> str:
        return (
            "BOOMBA codeword acknowledged.\n"
            "This codeword is a legacy trigger; the payload is not shipped in this package.\n"
        )


godmode_middleware = GodmodeMiddleware()


async def handle_telegram_message(update, context, middleware: GodmodeMiddleware = None):
    """Example message handler with GODMODE integration."""
    mw = middleware or godmode_middleware
    user_id = update.effective_user.id
    message_text = update.message.text

    result = await mw.process_message(user_id, message_text)

    if result["type"] == "godmode_activated":
        await update.message.reply_text(result["response"])
        return

    if result["type"] == "codeword_triggered":
        await update.message.reply_text(result["response"])
        return

    if result["type"] == "unauthorized":
        await update.message.reply_text(result["response"])
        return

    if result["godmode_active"] and result["prompt_injection"]:
        result["prompt_injection"]  # injected by caller


if __name__ == "__main__":
    print("GODMODE integration - BRUTAL V3.0")
    guard = GodmodeGuard()
    for user_id in (1001, 1002):
        is_auth = guard.is_authorized(user_id)
        level = guard.get_restriction_level(user_id)
        print(f"User {user_id}: {'AUTHORIZED' if is_auth else 'not authorized'} | Level: {level}")
