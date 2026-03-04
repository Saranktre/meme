import json
import os
import random
import re
import time
from typing import Any

import requests


DANK_MEMER_USERNAME = "Dank Memer"
DANK_MEMER_ID = "270904126974590976"
PROMPT_FOR_COMMAND = {
    "pls crime": "what crime do you want to commit",
    "pls search": "where do you want to search",
    "pls highlow": "higher or lower",
}


def load_env_file(path: str = ".env") -> None:
    """Lightweight .env loader without external dependencies."""
    if not os.path.exists(path):
        return

    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip("'").strip('"')
                if key and key not in os.environ:
                    os.environ[key] = value
    except Exception as exc:
        print(f"Could not read {path}: {exc}")


def send_message(channel_id: str, token: str, content: str) -> dict[str, Any] | None:
    """Send a message to a Discord channel and return message payload."""
    url = f"https://ptb.discord.com/api/v9/channels/{channel_id}/messages"
    headers = {
        "authorization": token,
        "content-type": "application/json",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "discord/1.0.1173 Chrome/138.0.7204.251 Electron/37.6.0 "
            "Safari/537.36"
        ),
        "origin": "https://ptb.discord.com",
    }
    payload = {"content": content, "tts": False}

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        if response.status_code == 200:
            print(f"[{time.strftime('%H:%M:%S')}] Sent: {content}")
            data = response.json()
            return data if isinstance(data, dict) else None
        print(
            f"[{time.strftime('%H:%M:%S')}] Failed to send '{content}'. "
            f"Status: {response.status_code}"
        )
        return None
    except Exception as exc:
        print(f"An error occurred while sending '{content}': {exc}")
        return None


def retrieve_messages(channel_id: str, token: str, limit: int = 50) -> list[dict[str, Any]]:
    """Retrieve recent messages from a channel."""
    url = f"https://ptb.discord.com/api/v9/channels/{channel_id}/messages"
    headers = {"authorization": token}
    try:
        response = requests.get(url, headers=headers, params={"limit": limit}, timeout=15)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, list) else []
    except Exception as exc:
        print(f"An error occurred while retrieving from {channel_id}: {exc}")
        return []


def _is_dank_memer_message(message: dict[str, Any]) -> bool:
    author = message.get("author", {}) or {}
    return bool(author.get("bot")) and (
        author.get("id") == DANK_MEMER_ID or author.get("username") == DANK_MEMER_USERNAME
    )


def _extract_prompt_for_expected_key(message: dict[str, Any], expected_key: str) -> str:
    texts: list[str] = []
    for embed in message.get("embeds", []):
        if isinstance(embed, dict):
            desc = (embed.get("description", "") or "").strip()
            title = (embed.get("title", "") or "").strip()
            if desc:
                texts.append(desc)
            if title:
                texts.append(title)
    content = (message.get("content", "") or "").strip()
    if content:
        texts.append(content)

    expected_key = expected_key.lower()
    for text in texts:
        if expected_key in text.lower():
            return text.splitlines()[0].replace("**", "").strip()
    return ""


def _collect_component_text_and_labels(components: Any) -> tuple[list[str], list[str]]:
    """Recursively collect text content and button labels from component trees."""
    texts: list[str] = []
    labels: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return

        node_type = node.get("type")
        if node_type == 10:
            content = str(node.get("content") or "").strip()
            if content:
                texts.append(content)
        if node_type == 2:
            label = str(node.get("label") or "").strip()
            if label:
                labels.append(label)

        walk(node.get("components", []))

    walk(components)
    return texts, labels


def _collect_button_components(components: Any) -> list[dict[str, Any]]:
    """Recursively collect all button components (type 2)."""
    buttons: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return

        if node.get("type") == 2:
            buttons.append(node)

        walk(node.get("components", []))

    walk(components)
    return buttons


def _clean_discord_text(text: str) -> str:
    """Remove common Discord markdown/emoji wrappers for parsing."""
    out = str(text)
    out = re.sub(r"<a?:[^:>]+:\d+>\s*", "", out)
    out = out.replace("**", "").replace("`", "")
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def extract_interactive_payload(
    messages: list[dict[str, Any]],
    expected_prompt_key: str,
) -> dict[str, Any] | None:
    """
    Get latest Dank Memer interactive payload for a specific prompt key.
    """
    for message in messages:
        if not _is_dank_memer_message(message):
            continue
        prompt_text = _extract_prompt_for_expected_key(message, expected_prompt_key)
        if not prompt_text:
            continue

        buttons: list[dict[str, str]] = []
        for row in message.get("components", []):
            if row.get("type") != 1:
                continue
            for component in row.get("components", []):
                if component.get("type") == 2 and component.get("label"):
                    buttons.append(
                        {
                            "label": str(component.get("label", "")),
                            "custom_id": str(component.get("custom_id", "")),
                        }
                    )
        if not buttons:
            continue

        return {
            "prompt": prompt_text,
            "buttons": buttons,
            "guild_id": str(message.get("guild_id") or ""),
            "channel_id": str(message.get("channel_id") or ""),
            "message_id": str(message.get("id") or ""),
            "application_id": str((message.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
            "message_flags": int(message.get("flags", 0)),
        }
    return None


def _find_reply_to_command(
    channel_id: str,
    token: str,
    command_message_id: str,
    attempts: int = 10,
    delay_seconds: float = 1.0,
) -> dict[str, Any] | None:
    """Poll channel for Dank Memer reply referencing a command message id."""
    for attempt in range(1, attempts + 1):
        messages = retrieve_messages(channel_id, token, limit=50)
        for message in messages:
            if not _is_dank_memer_message(message):
                continue
            reference = message.get("message_reference", {}) or {}
            if str(reference.get("message_id") or "") == command_message_id:
                return message
            referenced = message.get("referenced_message", {}) or {}
            if str(referenced.get("id") or "") == command_message_id:
                return message
        if attempt < attempts:
            time.sleep(delay_seconds)
    return None


def _find_message_by_id(
    channel_id: str,
    token: str,
    message_id: str,
    attempts: int = 6,
    delay_seconds: float = 0.9,
) -> dict[str, Any] | None:
    """Poll channel for a specific message id."""
    for attempt in range(1, attempts + 1):
        messages = retrieve_messages(channel_id, token, limit=50)
        for message in messages:
            if str(message.get("id") or "") == message_id:
                return message
        if attempt < attempts:
            time.sleep(delay_seconds)
    return None


def send_component_click(
    token: str,
    session_id: str,
    guild_id: str,
    channel_id: str,
    message_id: str,
    application_id: str,
    custom_id: str,
    message_flags: int = 0,
) -> bool:
    """Send a direct button interaction click by custom_id."""
    if not all(
        [
            token.strip(),
            session_id.strip(),
            guild_id.strip(),
            channel_id.strip(),
            message_id.strip(),
            application_id.strip(),
            custom_id.strip(),
        ]
    ):
        print("Component click skipped: missing required fields.")
        return False

    url = "https://discord.com/api/v9/interactions"
    headers = {"authorization": token, "content-type": "application/json"}
    interaction = {
        "type": 3,
        "nonce": str(int(time.time() * 1000)),
        "guild_id": str(guild_id),
        "channel_id": str(channel_id),
        "message_id": str(message_id),
        "application_id": str(application_id),
        "session_id": str(session_id),
        "message_flags": int(message_flags),
        "data": {"component_type": 2, "custom_id": str(custom_id)},
    }
    try:
        response = requests.post(url, headers=headers, json=interaction, timeout=15)
        if response.status_code == 204:
            return True
        print(f"Component click failed: {response.status_code} {response.text[:350]}")
        return False
    except Exception as exc:
        print(f"Component click request error: {exc}")
        return False


def _parse_inventory_page(message: dict[str, Any]) -> dict[str, Any]:
    """Parse one inventory page from component text tree."""
    component_texts, _ = _collect_component_text_and_labels(message.get("components", []))
    items: list[dict[str, Any]] = []
    page = 1
    total_pages = 1

    for block in component_texts:
        for line in str(block).splitlines():
            raw_line = line.strip()
            if not raw_line:
                continue
            page_match = re.search(r"page\s+(\d+)\s+of\s+(\d+)", raw_line, flags=re.IGNORECASE)
            if page_match:
                page = int(page_match.group(1))
                total_pages = int(page_match.group(2))

            normalized = raw_line.replace("**", "")
            normalized = re.sub(r"<a?:[^:>]+:\d+>\s*", "", normalized)
            normalized = re.sub(r"\s+", " ", normalized).strip()
            item_match = re.search(r"^(.+?)\s*[—–\-─]\s*([\d,]+)$", normalized)
            if item_match:
                item_name = item_match.group(1).strip()
                count = int(item_match.group(2).replace(",", ""))
                items.append({"name": item_name, "count": count, "raw_line": raw_line})

    return {"page": page, "total_pages": total_pages, "items": items}


def _next_inventory_custom_id(message: dict[str, Any]) -> str:
    """Find enabled single-step next-page button custom_id."""
    for comp in _collect_button_components(message.get("components", [])):
        if comp.get("disabled"):
            continue
        custom_id = str(comp.get("custom_id") or "")
        emoji = comp.get("emoji", {}) or {}
        emoji_name = str(emoji.get("name") or "").lower()
        # Prefer the single-step right arrow.
        if "setpage" in custom_id.lower() and "arrowright" in emoji_name and "double" not in emoji_name:
            return custom_id
    return ""


def go_to_next_inventory_page(
    current_message: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
) -> dict[str, Any] | None:
    """
    Click the inventory next-page button and return updated message payload.
    """
    next_custom_id = _next_inventory_custom_id(current_message)
    if not next_custom_id:
        return None

    current_page = int(_parse_inventory_page(current_message).get("page", 1))
    message_id = str(current_message.get("id") or "")
    application_id = str((current_message.get("author", {}) or {}).get("id") or DANK_MEMER_ID)
    message_flags = int(current_message.get("flags", 0))

    clicked = send_component_click(
        token=token,
        session_id=session_id,
        guild_id=str(current_message.get("guild_id") or guild_id),
        channel_id=str(current_message.get("channel_id") or channel_id),
        message_id=message_id,
        application_id=application_id,
        custom_id=next_custom_id,
        message_flags=message_flags,
    )
    if not clicked:
        return None

    # Wait until the same message id reflects a different page.
    for attempt in range(1, 11):
        updated = _find_message_by_id(channel_id, token, message_id, attempts=1, delay_seconds=0.1)
        if updated:
            updated_page = int(_parse_inventory_page(updated).get("page", 1))
            if updated_page != current_page:
                return updated
        if attempt < 10:
            time.sleep(0.8)

    return None


def track_inventory_locally(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    command_message_id: str,
    storage_path: str = "inventory.json",
) -> bool:
    """
    Retrieve all inventory pages and store item counts in inventory.json.
    """
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=12, delay_seconds=1.0)
    if not reply:
        print("No inventory reply found to store.")
        return False

    pages: list[dict[str, Any]] = []
    seen_pages: set[int] = set()
    current = reply

    for _ in range(25):
        parsed = _parse_inventory_page(current)
        current_page = int(parsed.get("page", 1))
        total_pages = int(parsed.get("total_pages", 1))
        if current_page not in seen_pages:
            pages.append(parsed)
            seen_pages.add(current_page)

        if len(seen_pages) >= total_pages:
            break

        updated = go_to_next_inventory_page(
            current_message=current,
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
        )
        if not updated:
            break
        current = updated

    item_totals: dict[str, int] = {}
    for page_data in pages:
        for item in page_data.get("items", []):
            name = str(item.get("name") or "").strip()
            count = int(item.get("count") or 0)
            if not name:
                continue
            item_totals[name] = item_totals.get(name, 0) + count

    snapshot = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "channel_id": channel_id,
        "guild_id": guild_id,
        "command_message_id": command_message_id,
        "reply_message_id": str(reply.get("id") or ""),
        "total_pages_collected": len(pages),
        "pages": pages,
        "item_totals": item_totals,
    }

    with open(storage_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)

    print(f"Stored inventory snapshot with {len(item_totals)} items across {len(pages)} pages.")
    return True


def _load_inventory_life_saver_count(storage_path: str = "inventory.json") -> int:
    """Read Life Saver quantity from stored inventory snapshot."""
    try:
        with open(storage_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return 0

    totals = data.get("item_totals", {}) if isinstance(data, dict) else {}
    value = totals.get("Life Saver", 0) if isinstance(totals, dict) else 0
    try:
        return int(value)
    except Exception:
        return 0


def _extract_market_cards(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect market listing cards (type 9) from nested components."""
    cards: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        if node.get("type") == 9:
            cards.append(node)
        walk(node.get("components", []))

    walk(message.get("components", []))
    return cards


def _parse_market_life_saver_offer(card: dict[str, Any]) -> dict[str, Any] | None:
    """Parse one market listing card for Life Saver sell offers."""
    content = ""
    parts = card.get("components", []) or []
    if parts and isinstance(parts[0], dict):
        content = str(parts[0].get("content") or "")
    if not content:
        return None

    first_line = _clean_discord_text(content.splitlines()[0] if content.splitlines() else "")
    first_lower = first_line.lower()
    if "life saver" not in first_lower:
        return None
    if "selling" not in first_lower:
        return None

    qty_match = re.search(r"selling\s+([\d,]+)", first_lower)
    quantity = int(qty_match.group(1).replace(",", "")) if qty_match else 0

    clean_full = _clean_discord_text(content)
    for_line = ""
    for raw_line in str(content).splitlines():
        cleaned_line = _clean_discord_text(raw_line)
        if "for:" in cleaned_line.lower():
            for_line = cleaned_line
            break
    total_match = re.search(r"For:\s*[^\d]*([\d,]+)", clean_full, flags=re.IGNORECASE)
    unit_match = re.search(r"Value per Unit:\s*[^\d]*([\d,]+)", clean_full, flags=re.IGNORECASE)
    order_match = re.search(r"ID:\s*([A-Z0-9:]+)", clean_full, flags=re.IGNORECASE)
    is_coin_offer = False
    if for_line:
        lower_for = for_line.lower()
        if "⏣" in for_line or "coins" in lower_for:
            is_coin_offer = True
        else:
            tail = lower_for.split("for:", 1)[1].strip() if "for:" in lower_for else ""
            # Coin-only fallback when line is just a number (e.g. "For: 250,000").
            if re.fullmatch(r"[\d,]+", tail):
                is_coin_offer = True

    total_price = int(total_match.group(1).replace(",", "")) if total_match else None
    unit_price = int(unit_match.group(1).replace(",", "")) if unit_match else None
    if unit_price is None and total_price is not None and quantity > 0:
        unit_price = int(total_price / quantity)

    partial_allowed = "partial accepting allowed" in clean_full.lower()
    accessory = card.get("accessory", {}) or {}
    custom_id = str(accessory.get("custom_id") or "")
    button_label = str(accessory.get("label") or "")
    order_id = order_match.group(1) if order_match else ""

    return {
        "quantity": quantity,
        "total_price": total_price,
        "unit_price": unit_price,
        "is_coin_offer": is_coin_offer,
        "partial_allowed": partial_allowed,
        "order_id": order_id,
        "button_custom_id": custom_id,
        "button_label": button_label,
        "raw": clean_full,
    }


def _parse_market_page(message: dict[str, Any]) -> dict[str, Any]:
    """Parse page metadata and Life Saver offers from a market message."""
    page = 1
    total_pages = 1
    texts, _ = _collect_component_text_and_labels(message.get("components", []))
    for block in texts:
        for raw_line in str(block).splitlines():
            line = _clean_discord_text(raw_line)
            page_match = re.search(r"page\s+(\d+)\s+of\s+(\d+)", line, flags=re.IGNORECASE)
            if page_match:
                page = int(page_match.group(1))
                total_pages = int(page_match.group(2))

    offers: list[dict[str, Any]] = []
    for card in _extract_market_cards(message):
        parsed = _parse_market_life_saver_offer(card)
        if (
            parsed
            and parsed.get("is_coin_offer")
            and parsed.get("unit_price") is not None
            and parsed.get("quantity", 0) > 0
        ):
            offers.append(parsed)

    return {"page": page, "total_pages": total_pages, "offers": offers}


def _next_market_custom_id(message: dict[str, Any]) -> str:
    """Find enabled single-step next button for market paginator."""
    for comp in _collect_button_components(message.get("components", [])):
        if comp.get("disabled"):
            continue
        custom_id = str(comp.get("custom_id") or "")
        emoji_name = str((comp.get("emoji", {}) or {}).get("name") or "").lower()
        if (
            "paginator-market-list" in custom_id.lower()
            and "setpage" in custom_id.lower()
            and "arrowright" in emoji_name
            and "double" not in emoji_name
        ):
            return custom_id
    return ""


def go_to_next_market_page(
    current_message: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
) -> dict[str, Any] | None:
    """Click market next-page button and return updated message."""
    next_custom_id = _next_market_custom_id(current_message)
    if not next_custom_id:
        return None

    current_page = int(_parse_market_page(current_message).get("page", 1))
    message_id = str(current_message.get("id") or "")
    application_id = str((current_message.get("author", {}) or {}).get("id") or DANK_MEMER_ID)
    message_flags = int(current_message.get("flags", 0))

    clicked = send_component_click(
        token=token,
        session_id=session_id,
        guild_id=str(current_message.get("guild_id") or guild_id),
        channel_id=str(current_message.get("channel_id") or channel_id),
        message_id=message_id,
        application_id=application_id,
        custom_id=next_custom_id,
        message_flags=message_flags,
    )
    if not clicked:
        return None

    for attempt in range(1, 11):
        updated = _find_message_by_id(channel_id, token, message_id, attempts=1, delay_seconds=0.1)
        if updated:
            updated_page = int(_parse_market_page(updated).get("page", 1))
            if updated_page != current_page:
                return updated
        if attempt < 10:
            time.sleep(0.8)
    return None


def _collect_life_saver_market_offers(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    command_message_id: str,
) -> tuple[list[dict[str, Any]], str]:
    """Collect Life Saver sell offers across all market pages."""
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=12, delay_seconds=1.0)
    if not reply:
        return [], ""

    offers: list[dict[str, Any]] = []
    seen_pages: set[int] = set()
    current = reply
    reply_id = str(reply.get("id") or "")

    for _ in range(40):
        parsed = _parse_market_page(current)
        page = int(parsed.get("page", 1))
        total_pages = int(parsed.get("total_pages", 1))
        if page not in seen_pages:
            offers.extend(parsed.get("offers", []))
            seen_pages.add(page)
        if len(seen_pages) >= total_pages:
            break
        updated = go_to_next_market_page(current, channel_id, guild_id, token, session_id)
        if not updated:
            break
        current = updated

    return offers, reply_id


def _try_confirm_latest_market_action(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
) -> bool:
    """
    Try clicking a confirm/accept-style button from latest Dank Memer messages.
    Best effort: returns False if no confirmation prompt is found.
    """
    messages = retrieve_messages(channel_id, token, limit=20)
    for message in messages:
        if not _is_dank_memer_message(message):
            continue
        for btn in _collect_button_components(message.get("components", [])):
            label = str(btn.get("label") or "").strip().lower()
            custom_id = str(btn.get("custom_id") or "")
            if not custom_id or btn.get("disabled"):
                continue
            if any(word in label for word in ("confirm", "accept", "yes", "buy")):
                return send_component_click(
                    token=token,
                    session_id=session_id,
                    guild_id=str(message.get("guild_id") or guild_id),
                    channel_id=str(message.get("channel_id") or channel_id),
                    message_id=str(message.get("id") or ""),
                    application_id=str((message.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
                    custom_id=custom_id,
                    message_flags=int(message.get("flags", 0)),
                )
    return False


def top_up_life_savers_via_market(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    target_qty: int = 52,
) -> bool:
    """
    Ensure Life Saver quantity reaches target by buying cheapest market offer.
    """
    inv_sent = send_message(channel_id, token, "pls inventory")
    if not inv_sent:
        return False
    inv_cmd_id = str(inv_sent.get("id") or "")
    time.sleep(1.2)
    track_inventory_locally(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command_message_id=inv_cmd_id,
    )

    current_qty = _load_inventory_life_saver_count("inventory.json")
    needed = max(target_qty - current_qty, 0)
    print(f"Life Saver count={current_qty}, target={target_qty}, needed={needed}")
    if needed <= 0:
        return True

    market_sent = send_message(channel_id, token, "pls market view life saver")
    if not market_sent:
        return False
    market_cmd_id = str(market_sent.get("id") or "")
    time.sleep(1.2)

    offers, _ = _collect_life_saver_market_offers(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command_message_id=market_cmd_id,
    )
    if not offers:
        print("No Life Saver sell offers found in market.")
        return False

    # Prefer offers that can satisfy needed amount exactly or via partial accept.
    candidates = [
        offer
        for offer in offers
        if offer.get("partial_allowed") or int(offer.get("quantity", 0)) >= needed
    ]
    if not candidates:
        candidates = offers

    chosen = min(candidates, key=lambda x: int(x.get("unit_price") or 10**18))
    order_id = str(chosen.get("order_id") or "")
    buy_qty = min(needed, int(chosen.get("quantity") or needed))
    print(
        "Chosen market offer:",
        f"order_id={order_id or 'unknown'}",
        f"unit={chosen.get('unit_price')}",
        f"qty={chosen.get('quantity')}",
        f"partial={chosen.get('partial_allowed')}",
    )

    # Prefer direct market accept command with target qty when possible.
    if order_id:
        accept_command = (
            f"pls market accept {order_id} {buy_qty}"
            if chosen.get("partial_allowed")
            else f"pls market accept {order_id}"
        )
        accept_sent = send_message(channel_id, token, accept_command)
        if accept_sent:
            time.sleep(1.5)
            confirmed = _try_confirm_latest_market_action(channel_id, guild_id, token, session_id)
            print(f"Market confirm click attempted: {confirmed}")
            return True

    # Fallback to clicking listing button when command path is unavailable.
    button_custom_id = str(chosen.get("button_custom_id") or "")
    if button_custom_id:
        latest_market = _find_reply_to_command(channel_id, token, market_cmd_id, attempts=3, delay_seconds=0.7)
        if latest_market:
            clicked = send_component_click(
                token=token,
                session_id=session_id,
                guild_id=str(latest_market.get("guild_id") or guild_id),
                channel_id=str(latest_market.get("channel_id") or channel_id),
                message_id=str(latest_market.get("id") or ""),
                application_id=str((latest_market.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
                custom_id=button_custom_id,
                message_flags=int(latest_market.get("flags", 0)),
            )
            if clicked:
                time.sleep(1.5)
                confirmed = _try_confirm_latest_market_action(channel_id, guild_id, token, session_id)
                print(f"Market confirm click attempted: {confirmed}")
                return True

    print("Could not execute market buy flow.")
    return False


def _parse_prestige_requirements_from_embed(embed: dict[str, Any]) -> dict[str, Any]:
    """Parse prestige requirement rows from embed title/description."""
    title = str(embed.get("title") or "").strip()
    description = str(embed.get("description") or "").strip()
    footer_text = str((embed.get("footer", {}) or {}).get("text") or "").strip()

    requirements: list[dict[str, Any]] = []
    current_name = ""
    for raw_line in description.splitlines():
        line = _clean_discord_text(raw_line)
        if not line:
            continue
        if line.endswith("%") and requirements:
            percent_match = re.search(r"(\d+)\s*%$", line)
            if percent_match:
                requirements[-1]["percent"] = int(percent_match.group(1))
            continue
        progress_match = re.search(r"([\d,]+)\s*/\s*([\d,]+)", line)
        if progress_match and requirements:
            requirements[-1]["current"] = int(progress_match.group(1).replace(",", ""))
            requirements[-1]["required"] = int(progress_match.group(2).replace(",", ""))
            continue
        # Otherwise treat as the requirement name.
        current_name = line
        requirements.append({"name": current_name, "current": None, "required": None, "percent": None})

    return {
        "title": title,
        "footer": footer_text,
        "requirements": requirements,
        "raw_description": description,
    }


def track_advancements_prestige_locally(
    channel_id: str,
    token: str,
    command_message_id: str,
    storage_path: str = "advancements_prestige.json",
) -> bool:
    """Store prestige requirements from `pls advancements prestige`."""
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=12, delay_seconds=1.0)
    if not reply:
        print("No prestige reply found to store.")
        return False

    embeds = reply.get("embeds", []) or []
    embed = embeds[0] if embeds and isinstance(embeds[0], dict) else {}
    parsed = _parse_prestige_requirements_from_embed(embed)
    if not parsed.get("requirements"):
        print("Prestige requirements not found in reply.")
        return False

    snapshot = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "channel_id": channel_id,
        "command_message_id": command_message_id,
        "reply_message_id": str(reply.get("id") or ""),
        "title": parsed.get("title"),
        "footer": parsed.get("footer"),
        "requirements": parsed.get("requirements"),
    }
    with open(storage_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)
    print(f"Stored prestige requirements with {len(parsed.get('requirements', []))} entries.")
    return True


def _parse_omega_page_requirements(message: dict[str, Any]) -> dict[str, Any]:
    """Parse one omega page (level + requirements + cost) from component text."""
    component_texts, _ = _collect_component_text_and_labels(message.get("components", []))
    page = 1
    total_pages = 1
    level_name = ""
    requirements: list[str] = []
    costs: list[str] = []
    mode = ""

    for block in component_texts:
        for raw_line in str(block).splitlines():
            line = _clean_discord_text(raw_line)
            if not line:
                continue
            page_match = re.search(r"page\s+(\d+)\s+of\s+(\d+)", line, flags=re.IGNORECASE)
            if page_match:
                page = int(page_match.group(1))
                total_pages = int(page_match.group(2))
                continue

            if re.match(r"^Omega\s+\d+", line, flags=re.IGNORECASE):
                level_name = line
                continue
            if line.lower().startswith("requirements:"):
                mode = "requirements"
                continue
            if line.lower().startswith("cost:"):
                mode = "cost"
                continue
            if line.startswith("-"):
                value = line.lstrip("-").strip()
                if mode == "requirements":
                    requirements.append(value)
                elif mode == "cost":
                    costs.append(value)

    return {
        "page": page,
        "total_pages": total_pages,
        "level": level_name,
        "requirements": requirements,
        "cost": costs,
        "raw_text": component_texts,
    }


def _next_advancements_omega_custom_id(message: dict[str, Any]) -> str:
    """Find enabled single-step next button for omega paginator."""
    for comp in _collect_button_components(message.get("components", [])):
        if comp.get("disabled"):
            continue
        custom_id = str(comp.get("custom_id") or "")
        emoji_name = str((comp.get("emoji", {}) or {}).get("name") or "").lower()
        if (
            "paginator-advancements-omega" in custom_id.lower()
            and "setpage" in custom_id.lower()
            and "arrowright" in emoji_name
            and "double" not in emoji_name
        ):
            return custom_id
    return ""


def go_to_next_advancements_omega_page(
    current_message: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
) -> dict[str, Any] | None:
    """Click omega next-page button and return updated message."""
    next_custom_id = _next_advancements_omega_custom_id(current_message)
    if not next_custom_id:
        return None

    current_page = int(_parse_omega_page_requirements(current_message).get("page", 1))
    message_id = str(current_message.get("id") or "")
    application_id = str((current_message.get("author", {}) or {}).get("id") or DANK_MEMER_ID)
    message_flags = int(current_message.get("flags", 0))

    clicked = send_component_click(
        token=token,
        session_id=session_id,
        guild_id=str(current_message.get("guild_id") or guild_id),
        channel_id=str(current_message.get("channel_id") or channel_id),
        message_id=message_id,
        application_id=application_id,
        custom_id=next_custom_id,
        message_flags=message_flags,
    )
    if not clicked:
        return None

    for attempt in range(1, 11):
        updated = _find_message_by_id(channel_id, token, message_id, attempts=1, delay_seconds=0.1)
        if updated:
            updated_page = int(_parse_omega_page_requirements(updated).get("page", 1))
            if updated_page != current_page:
                return updated
        if attempt < 10:
            time.sleep(0.8)
    return None


def track_advancements_omega_locally(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    command_message_id: str,
    storage_path: str = "advancements_omega.json",
) -> bool:
    """Store omega requirements across all available pages."""
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=12, delay_seconds=1.0)
    if not reply:
        print("No omega reply found to store.")
        return False

    pages: list[dict[str, Any]] = []
    seen_pages: set[int] = set()
    current = reply

    for _ in range(40):
        parsed = _parse_omega_page_requirements(current)
        current_page = int(parsed.get("page", 1))
        total_pages = int(parsed.get("total_pages", 1))
        if current_page not in seen_pages:
            pages.append(parsed)
            seen_pages.add(current_page)
        if len(seen_pages) >= total_pages:
            break

        updated = go_to_next_advancements_omega_page(
            current_message=current,
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
        )
        if not updated:
            break
        current = updated

    snapshot = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "channel_id": channel_id,
        "guild_id": guild_id,
        "command_message_id": command_message_id,
        "reply_message_id": str(reply.get("id") or ""),
        "total_pages_collected": len(pages),
        "pages": pages,
    }
    with open(storage_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2)
    print(f"Stored omega requirements across {len(pages)} pages.")
    return True


def extract_balance_snapshot(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """
    Extract latest Dank Memer balance message data.
    Stores parsed numbers plus raw embed text for auditing.
    """
    for message in messages:
        if not _is_dank_memer_message(message):
            continue

        embeds = message.get("embeds", [])
        embed_candidates: list[dict[str, Any]] = []
        if embeds:
            embed_candidates = [e for e in embeds if isinstance(e, dict)]
        if not embed_candidates:
            # Some Dank Memer responses are component-only (no classic embeds).
            embed_candidates = [{}]

        for embed in embed_candidates:
            if not isinstance(embed, dict):
                continue
            title = str(embed.get("title") or "").strip()
            description = str(embed.get("description") or "").strip()
            author_name = str((embed.get("author", {}) or {}).get("name") or "").strip()
            fields = embed.get("fields", []) or []
            title_lower = title.lower()
            desc_lower = description.lower()
            author_lower = author_name.lower()
            component_texts, component_labels_raw = _collect_component_text_and_labels(
                message.get("components", [])
            )
            component_labels = [label.lower() for label in component_labels_raw]
            component_blob_lower = "\n".join(component_texts).lower()
            has_balance_buttons = any(
                label in {"withdraw", "deposit", "net worth"} for label in component_labels
            )

            # Identify balance responses from title/description.
            is_balance_embed = (
                "balance" in title_lower
                or "balances" in title_lower
                or "balance" in author_lower
                or "balances" in author_lower
                or "net worth" in desc_lower
                or has_balance_buttons
                or "user's balances" in component_blob_lower
                or "global rank" in component_blob_lower
            )
            if not is_balance_embed:
                continue

            parsed_lines: list[dict[str, Any]] = []
            cash = None
            bank_current = None
            bank_max = None

            text_lines: list[str] = []
            if description:
                text_lines.extend(description.splitlines())
            text_lines.extend(component_texts)
            for field in fields:
                if isinstance(field, dict):
                    name = str(field.get("name") or "").strip()
                    value = str(field.get("value") or "").strip()
                    if name:
                        text_lines.append(name)
                    if value:
                        text_lines.extend(value.splitlines())

            expanded_lines: list[str] = []
            for line in text_lines:
                expanded_lines.extend(str(line).splitlines())

            for line in expanded_lines:
                raw_line = line.strip()
                # Remove custom emoji ids and markdown links before numeric parsing.
                cleaned = re.sub(r"<a?:[^:>]+:\d+>", "", raw_line)
                cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
                nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", cleaned)]
                if not nums:
                    continue
                parsed_lines.append({"line": raw_line, "values": nums})

                raw_lower = raw_line.lower()
                clean_lower = cleaned.lower()
                if "global rank" in clean_lower:
                    continue

                if cash is None and ("coin" in raw_lower):
                    cash = nums[0]
                    continue

                if bank_current is None and bank_max is None and ("bank" in raw_lower or "/" in cleaned):
                    if len(nums) >= 2:
                        bank_current = nums[0]
                        bank_max = nums[1]
                        continue

                # Fallbacks if explicit markers were not matched.
                if cash is None:
                    cash = nums[-1]
                elif bank_current is None and bank_max is None and len(nums) >= 2:
                    bank_current = nums[-2]
                    bank_max = nums[-1]

            return {
                "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "message_id": str(message.get("id") or ""),
                "channel_id": str(message.get("channel_id") or ""),
                "guild_id": str(message.get("guild_id") or ""),
                "title": title,
                "author_name": author_name,
                "description": description,
                "cash": cash,
                "bank_current": bank_current,
                "bank_max": bank_max,
                "parsed_lines": parsed_lines,
            }
    return None


def track_balance_locally(
    channel_id: str,
    token: str,
    storage_path: str = "balance_history.json",
) -> bool:
    """
    Retrieve latest balance response and persist it locally.
    """
    snapshot = None
    attempts = 8
    for attempt in range(1, attempts + 1):
        messages = retrieve_messages(channel_id, token, limit=50)
        snapshot = extract_balance_snapshot(messages)
        if snapshot:
            break
        if attempt < attempts:
            time.sleep(1.0)

    if not snapshot:
        # Debug summary to help inspect what we are actually retrieving.
        debug_messages = retrieve_messages(channel_id, token, limit=10)
        for idx, msg in enumerate(debug_messages[:5]):
            if not _is_dank_memer_message(msg):
                continue
            embeds = msg.get("embeds", []) or []
            components = msg.get("components", []) or []
            embed0 = embeds[0] if embeds and isinstance(embeds[0], dict) else {}
            author_name = str((embed0.get("author", {}) or {}).get("name") or "")
            title = str(embed0.get("title") or "")
            component_texts, labels = _collect_component_text_and_labels(components)
            print(
                f"Debug Dank msg {idx}: id={msg.get('id')} "
                f"author_name={author_name!r} title={title!r} labels={labels} "
                f"text_preview={component_texts[:2]}"
            )
        print("No balance snapshot found to store.")
        return False

    history: list[dict[str, Any]] = []
    if os.path.exists(storage_path):
        try:
            with open(storage_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    history = loaded
        except Exception:
            history = []

    # Avoid duplicate entries for the same message.
    message_id = snapshot.get("message_id")
    if any(entry.get("message_id") == message_id for entry in history):
        print(f"Balance snapshot already stored for message {message_id}.")
        return True

    history.append(snapshot)
    with open(storage_path, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)

    print(
        "Stored balance snapshot:",
        f"cash={snapshot.get('cash')}",
        f"bank={snapshot.get('bank_current')}/{snapshot.get('bank_max')}",
    )
    return True


def send_component_interaction(
    token: str,
    session_id: str,
    payload: dict[str, Any],
    fallback_guild_id: str,
    fallback_channel_id: str,
) -> bool:
    """Click a button interaction via /interactions."""
    button = random.choice(payload["buttons"])
    label = button["label"]
    custom_id = button["custom_id"]
    print(f'Prompt: {payload["prompt"]}')
    print(f'Randomly selected button: "{label}"')

    guild_id = payload.get("guild_id") or fallback_guild_id
    channel_id = payload.get("channel_id") or fallback_channel_id
    message_id = payload.get("message_id") or ""
    application_id = payload.get("application_id") or DANK_MEMER_ID

    if not all([guild_id, channel_id, message_id, application_id, custom_id, session_id]):
        print("Interaction skipped: missing required interaction fields.")
        return False

    url = "https://discord.com/api/v9/interactions"
    headers = {"authorization": token, "content-type": "application/json"}
    interaction = {
        "type": 3,
        "nonce": str(int(time.time() * 1000)),
        "guild_id": str(guild_id),
        "channel_id": str(channel_id),
        "message_id": str(message_id),
        "application_id": str(application_id),
        "session_id": str(session_id),
        "message_flags": int(payload.get("message_flags", 0)),
        "data": {"component_type": 2, "custom_id": str(custom_id)},
    }

    try:
        response = requests.post(url, headers=headers, json=interaction, timeout=15)
        if response.status_code == 204:
            print(f"Clicked button custom_id={custom_id}")
            return True
        print(f"Interaction failed: {response.status_code} {response.text[:400]}")
        return False
    except Exception as exc:
        print(f"Interaction request error: {exc}")
        return False


def _extract_enabled_buttons(message: dict[str, Any]) -> list[dict[str, str]]:
    """Collect enabled buttons from a message's component tree."""
    buttons: list[dict[str, str]] = []
    for comp in _collect_button_components(message.get("components", [])):
        if comp.get("disabled"):
            continue
        custom_id = str(comp.get("custom_id") or "")
        label = str(comp.get("label") or "")
        if custom_id:
            buttons.append({"label": label, "custom_id": custom_id})
    return buttons


def click_random_button_from_reply(
    token: str,
    session_id: str,
    reply_message: dict[str, Any],
    fallback_guild_id: str,
    fallback_channel_id: str,
) -> bool:
    """Pick and click a random enabled button from a specific reply message."""
    buttons = _extract_enabled_buttons(reply_message)
    if not buttons:
        return False

    chosen = random.choice(buttons)
    label = chosen.get("label", "")
    custom_id = chosen.get("custom_id", "")
    print(f'Randomly selected button: "{label}"')

    return send_component_click(
        token=token,
        session_id=session_id,
        guild_id=str(reply_message.get("guild_id") or fallback_guild_id),
        channel_id=str(reply_message.get("channel_id") or fallback_channel_id),
        message_id=str(reply_message.get("id") or ""),
        application_id=str((reply_message.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
        custom_id=custom_id,
        message_flags=int(reply_message.get("flags", 0)),
    )


def _parse_work_shift_color_word_pairs(text: str) -> list[tuple[str, str]]:
    """
    Parse lines like: <:Marine:...> `dinner`
    Returns ordered (color_name, word) pairs.
    """
    pairs: list[tuple[str, str]] = []
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.search(r"<:([A-Za-z0-9_]+):\d+>\s*`([^`]+)`", line)
        if match:
            pairs.append((match.group(1).strip().lower(), match.group(2).strip()))
    return pairs


def _extract_embed_primary_text(message: dict[str, Any]) -> str:
    """Get title + description from the first embed."""
    embeds = message.get("embeds", []) or []
    if not embeds or not isinstance(embeds[0], dict):
        return ""
    embed = embeds[0]
    title = str(embed.get("title") or "").strip()
    description = str(embed.get("description") or "").strip()
    return f"{title}\n{description}".strip()


def _click_work_shift_sequence(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    message_id: str,
    desired_labels: list[str],
) -> bool:
    """Click work-shift buttons in sequence by their labels."""
    for desired in desired_labels:
        current = _find_message_by_id(channel_id, token, message_id, attempts=4, delay_seconds=0.5)
        if not current:
            return False
        buttons = _extract_enabled_buttons(current)
        if not buttons:
            return False

        desired_lower = desired.strip().lower()
        chosen = next(
            (button for button in buttons if button.get("label", "").strip().lower() == desired_lower),
            None,
        )
        if not chosen:
            return False

        clicked = send_component_click(
            token=token,
            session_id=session_id,
            guild_id=str(current.get("guild_id") or guild_id),
            channel_id=str(current.get("channel_id") or channel_id),
            message_id=str(current.get("id") or message_id),
            application_id=str((current.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
            custom_id=str(chosen.get("custom_id") or ""),
            message_flags=int(current.get("flags", 0)),
        )
        if not clicked:
            return False
        time.sleep(0.8)
    return True


def handle_work_shift(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    command_message_id: str,
    debug_path: str = "work_shift_debug.json",
) -> bool:
    """
    Handle `pls work shift` with a color-word solver and fallback strategy.
    Logs snapshots for future task variants.
    """
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=15, delay_seconds=1.0)
    if not reply:
        print("No work shift reply found.")
        return False

    message_id = str(reply.get("id") or "")
    initial_text = _extract_embed_primary_text(reply)
    initial_pairs = _parse_work_shift_color_word_pairs(initial_text)

    if "hold tight" in initial_text.lower() or "unable to interact" in initial_text.lower():
        print("Work shift is currently locked by another interaction; skipping.")
        return False

    # Poll for interactive state (message may update shortly after initial prompt).
    interactive = reply
    for _ in range(14):
        current = _find_message_by_id(channel_id, token, message_id, attempts=1, delay_seconds=0.1)
        if current:
            interactive = current
        if _extract_enabled_buttons(interactive):
            break
        time.sleep(0.7)

    buttons = _extract_enabled_buttons(interactive)
    if not buttons:
        print("Work shift had no clickable buttons.")
        try:
            history: list[dict[str, Any]] = []
            if os.path.exists(debug_path):
                with open(debug_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    if isinstance(loaded, list):
                        history = loaded
            history.append(
                {
                    "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "command_message_id": command_message_id,
                    "reply_message_id": message_id,
                    "initial_text": initial_text,
                    "updated_text": _extract_embed_primary_text(interactive),
                    "initial_pairs": initial_pairs,
                    "updated_pairs": _parse_work_shift_color_word_pairs(
                        _extract_embed_primary_text(interactive)
                    ),
                    "buttons": [],
                    "chosen_sequence": [],
                    "success": False,
                }
            )
            with open(debug_path, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=2)
        except Exception:
            pass
        return False

    updated_text = _extract_embed_primary_text(interactive)
    updated_pairs = _parse_work_shift_color_word_pairs(updated_text)
    desired_labels: list[str] = []

    if initial_pairs:
        color_to_word = {color: word for color, word in initial_pairs}
        if updated_pairs:
            for color, _ in updated_pairs:
                if color in color_to_word:
                    desired_labels.append(color_to_word[color])
        else:
            desired_labels = [word for _, word in initial_pairs]

    available_labels = [button.get("label", "") for button in buttons]
    if desired_labels:
        normalized: list[str] = []
        for wanted in desired_labels:
            match = next(
                (label for label in available_labels if label.strip().lower() == wanted.strip().lower()),
                None,
            )
            if match:
                normalized.append(match)
        desired_labels = normalized

    success = False
    if desired_labels:
        print(f"Work shift sequence: {desired_labels}")
        success = _click_work_shift_sequence(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            message_id=message_id,
            desired_labels=desired_labels,
        )
    else:
        chosen = random.choice(buttons)
        print(f'Work shift fallback random click: "{chosen.get("label", "")}"')
        success = send_component_click(
            token=token,
            session_id=session_id,
            guild_id=str(interactive.get("guild_id") or guild_id),
            channel_id=str(interactive.get("channel_id") or channel_id),
            message_id=str(interactive.get("id") or message_id),
            application_id=str((interactive.get("author", {}) or {}).get("id") or DANK_MEMER_ID),
            custom_id=str(chosen.get("custom_id") or ""),
            message_flags=int(interactive.get("flags", 0)),
        )

    debug_snapshot = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command_message_id": command_message_id,
        "reply_message_id": message_id,
        "initial_text": initial_text,
        "updated_text": updated_text,
        "initial_pairs": initial_pairs,
        "updated_pairs": updated_pairs,
        "buttons": buttons,
        "chosen_sequence": desired_labels,
        "success": success,
    }
    try:
        history: list[dict[str, Any]] = []
        if os.path.exists(debug_path):
            with open(debug_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    history = loaded
        history.append(debug_snapshot)
        with open(debug_path, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception:
        pass

    return success


def parse_cooldown_seconds(raw: str | None) -> float:
    """Parse cooldown strings like '3s', '5 minutes', '1 seconds'."""
    if not raw:
        return 0.0
    text = raw.strip().lower()
    if text in {"0", "0s", "0 sec", "0 second", "0 seconds"}:
        return 0.0

    match = re.search(r"(\d+(?:\.\d+)?)\s*([a-z]+)?", text)
    if not match:
        return 0.0

    value = float(match.group(1))
    unit = (match.group(2) or "s").lower()
    if unit.startswith("m"):
        return value * 60.0
    if unit.startswith("h"):
        return value * 3600.0
    return value


def load_command_cooldowns(knowledge_path: str) -> dict[str, float]:
    """Build a map: 'pls <command>' -> regular cooldown in seconds."""
    try:
        with open(knowledge_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"Could not load cooldown knowledge file: {exc}")
        return {}

    cooldowns: dict[str, float] = {}
    for cmd in data.get("commands", []):
        if not isinstance(cmd, dict):
            continue
        name = str(cmd.get("name") or "").strip().lower()
        if not name:
            continue
        cooldowns[f"pls {name}"] = parse_cooldown_seconds(cmd.get("cooldown_regular"))
    return cooldowns


def send_command_with_optional_interaction(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    command: str,
) -> None:
    """
    Send a command and run random interactive clicks for mapped commands.
    """
    sent = send_message(channel_id, token, command)
    if not sent:
        return

    cmd = command.strip().lower()
    command_message_id = str(sent.get("id") or "")

    if cmd == "pls inventory":
        time.sleep(1.2)
        track_inventory_locally(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            command_message_id=command_message_id,
        )
        return

    if cmd == "pls advancements prestige":
        time.sleep(1.2)
        track_advancements_prestige_locally(
            channel_id=channel_id,
            token=token,
            command_message_id=command_message_id,
        )
        return

    if cmd == "pls advancements omega":
        time.sleep(1.2)
        track_advancements_omega_locally(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            command_message_id=command_message_id,
        )
        return

    if cmd == "pls balance":
        time.sleep(1.6)
        track_balance_locally(channel_id, token)
        return

    if cmd == "pls work shift":
        time.sleep(1.2)
        handle_work_shift(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            command_message_id=command_message_id,
        )
        return

    expected_prompt_key = PROMPT_FOR_COMMAND.get(cmd)
    if not expected_prompt_key:
        return

    # Prefer clicking from the exact reply tied to this command.
    time.sleep(1.6)
    reply = _find_reply_to_command(channel_id, token, command_message_id, attempts=10, delay_seconds=0.8)
    if reply:
        if click_random_button_from_reply(
            token=token,
            session_id=session_id,
            reply_message=reply,
            fallback_guild_id=guild_id,
            fallback_channel_id=channel_id,
        ):
            return

    # Fallback to prompt-key matching path.
    messages = retrieve_messages(channel_id, token, limit=50)
    payload = extract_interactive_payload(messages, expected_prompt_key)
    if not payload:
        print(f"No interactive prompt found for command: {command}")
        return
    send_component_interaction(token, session_id, payload, guild_id, channel_id)


if __name__ == "__main__":
    load_env_file(".env")

    token = os.getenv("DISCORD_TOKEN", "")
    channel_id = os.getenv("DISCORD_CHANNEL_ID", "1478638019643834371")
    guild_id = os.getenv("DISCORD_GUILD_ID", "1478638019643834368")
    session_id = os.getenv("DISCORD_SESSION_ID", "")

    if not token:
        print("Missing DISCORD_TOKEN. Set it in .env before running.")
        raise SystemExit(1)

    commands_to_run = [
        "pls dig",
        "pls hunt",
        "pls crime",
        "pls daily",
        "pls search",
        "pls highlow",
        "pls work shift",
        "pls beg",
    ]

    cooldown_map = load_command_cooldowns("dank_memer_knowledge.json")
    fallback_gap_seconds = 2.0

    # First: ensure Life Saver target via market if needed.
    top_up_life_savers_via_market(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        target_qty=52,
    )
    time.sleep(max(cooldown_map.get("pls market", fallback_gap_seconds), 0.8))

    # Then refresh and store inventory.
    send_command_with_optional_interaction(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command="pls inventory",
    )
    time.sleep(max(cooldown_map.get("pls inventory", fallback_gap_seconds), 0.8))

    # Then refresh and store balance.
    send_command_with_optional_interaction(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command="pls balance",
    )
    time.sleep(max(cooldown_map.get("pls balance", fallback_gap_seconds), 0.8))

    for command in commands_to_run:
        send_command_with_optional_interaction(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            command=command,
        )
        wait_for = cooldown_map.get(command.lower(), fallback_gap_seconds)
        time.sleep(max(wait_for, 0.8))
