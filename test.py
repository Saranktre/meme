import json
import ast
import os
import random
import time
from typing import Any

import requests


CRIME_PROMPT = "What crime do you want to commit?"
SUPPORTED_PROMPT_KEYS = (
    "what crime do you want to commit",
    "where do you want to search",
)
DANK_MEMER_USERNAME = "Dank Memer"
DANK_MEMER_ID = "270904126974590976"
DEFAULT_GUILD_ID = "1478638019643834368"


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


def retrieve_messages(channel_id: str, token: str) -> list[dict[str, Any]]:
    """Retrieve recent messages from a Discord channel."""
    url = f"https://discord.com/api/v9/channels/{channel_id}/messages"
    headers = {"authorization": token}

    try:
        response = requests.get(url, headers=headers, params={"limit": 100}, timeout=15)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        print(f"An error occurred while retrieving from {channel_id}: {exc}")
        return []


def _find_supported_prompt_text(message: dict[str, Any]) -> str:
    """Return normalized prompt text if message matches supported prompts."""
    embeds = message.get("embeds", [])
    content = (message.get("content", "") or "").strip()
    candidate_texts: list[str] = []

    for embed in embeds:
        if isinstance(embed, dict):
            description = (embed.get("description", "") or "").strip()
            title = (embed.get("title", "") or "").strip()
            if description:
                candidate_texts.append(description)
            if title:
                candidate_texts.append(title)

    if content:
        candidate_texts.append(content)

    for text in candidate_texts:
        lower_text = text.lower()
        for key in SUPPORTED_PROMPT_KEYS:
            if key in lower_text:
                # Keep the first line as user-facing prompt and strip markdown bold markers.
                first_line = text.splitlines()[0].strip().replace("**", "")
                return first_line

    return ""


def extract_crime_prompt_payload(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Return supported Dank Memer prompt messages and their button data.
    """
    results: list[dict[str, Any]] = []

    for message in messages:
        author = message.get("author", {}) or {}
        author_name = author.get("username", "")
        author_id = author.get("id", "")
        author_is_bot = bool(author.get("bot", False))

        # Keep only Dank Memer messages.
        is_dank_memer = (
            author_name == DANK_MEMER_USERNAME or author_id == DANK_MEMER_ID
        ) and author_is_bot
        if not is_dank_memer:
            continue

        components = message.get("components", [])
        prompt_text = _find_supported_prompt_text(message)

        if not prompt_text:
            continue

        buttons: list[dict[str, str]] = []
        for row in components:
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

        results.append(
            {
                "type": message.get("type"),
                "prompt": prompt_text,
                "buttons": buttons,
                "message_id": message.get("id"),
                "channel_id": message.get("channel_id"),
                "guild_id": message.get("guild_id"),
                "application_id": author_id or DANK_MEMER_ID,
                "message_flags": message.get("flags", 0),
            }
        )

    return results


def print_prompt_and_buttons(payloads: list[dict[str, Any]]) -> None:
    """Print each prompt and its buttons in a readable format."""
    if not payloads:
        print("No supported Dank Memer prompt message found.")
        return

    for payload in payloads:
        print(f"Prompt: {payload['prompt']}")
        for button in payload["buttons"]:
            label = button.get("label", "")
            custom_id = button.get("custom_id", "")
            print(f"- {label} | custom_id: {custom_id}")
        print()


def load_messages_from_file(path: str) -> list[dict[str, Any]]:
    """
    Load message payloads from a local file.
    Supports strict JSON and Python-literal formatted payloads.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read().strip()
    except FileNotFoundError:
        print(f"File not found: {path}")
        return []

    if not raw:
        print(f"{path} is empty. Add message payload data first.")
        return []

    # First try strict JSON.
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
        print(f"Unsupported top-level type in {path}: {type(data).__name__}")
        return []
    except json.JSONDecodeError:
        pass

    # Fallback for Python-style dict/list text (single quotes, etc.).
    try:
        data = ast.literal_eval(raw)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
        print(f"Unsupported top-level type in {path}: {type(data).__name__}")
        return []
    except (ValueError, SyntaxError):
        print(f"Could not parse {path}. Please provide valid JSON or Python dict/list text.")
        return []


def send_component_interaction(
    token: str,
    session_id: str,
    guild_id: str,
    channel_id: str,
    message_id: str,
    application_id: str,
    custom_id: str,
    message_flags: int = 0,
) -> bool:
    """
    Send a Discord component interaction (button click).
    Returns True on HTTP 204.
    """
    url = "https://discord.com/api/v9/interactions"
    headers = {"authorization": token, "content-type": "application/json"}
    nonce = str(int(time.time() * 1000))

    guild_id = (guild_id or "").strip()
    channel_id = (channel_id or "").strip()
    message_id = (message_id or "").strip()
    application_id = (application_id or "").strip()
    custom_id = (custom_id or "").strip()
    session_id = (session_id or "").strip()

    if not all([guild_id, channel_id, message_id, application_id, custom_id, session_id]):
        print("Interaction skipped: missing required interaction fields.")
        return False

    payload = {
        "type": 3,
        "nonce": nonce,
        "guild_id": guild_id,
        "channel_id": channel_id,
        "message_id": message_id,
        "application_id": application_id,
        "session_id": session_id,
        "message_flags": message_flags,
        "data": {"component_type": 2, "custom_id": custom_id},
    }

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=15)
        if response.status_code == 204:
            print(f"Clicked button custom_id={custom_id}")
            return True

        print(
            "Interaction failed:",
            response.status_code,
            response.text[:500],
        )
        return False
    except Exception as exc:
        print(f"Interaction request error: {exc}")
        return False


def click_crime_button_by_label(
    channel_id: str,
    token: str,
    session_id: str,
    target_label: str,
    fallback_guild_id: str = DEFAULT_GUILD_ID,
) -> bool:
    """
    Fetch latest supported prompt and click the button with matching label.
    """
    messages = retrieve_messages(channel_id, token)
    payloads = extract_crime_prompt_payload(messages)
    if not payloads:
        print("No supported prompt payload available to click.")
        return False

    latest = payloads[0]
    wanted = target_label.strip().lower()
    for button in latest.get("buttons", []):
        label = str(button.get("label", ""))
        if label.strip().lower() != wanted:
            continue

        custom_id = str(button.get("custom_id", ""))
        return send_component_interaction(
            token=token,
            session_id=session_id,
            guild_id=str(latest.get("guild_id") or fallback_guild_id),
            channel_id=str(latest.get("channel_id", channel_id)),
            message_id=str(latest.get("message_id", "")),
            application_id=str(latest.get("application_id", DANK_MEMER_ID)),
            custom_id=custom_id,
            message_flags=int(latest.get("message_flags", 0)),
        )

    print(f'Button label "{target_label}" not found in latest prompt.')
    return False


def click_random_crime_button(
    token: str,
    session_id: str,
    payloads: list[dict[str, Any]],
    fallback_guild_id: str = DEFAULT_GUILD_ID,
    fallback_channel_id: str = "",
) -> bool:
    """Pick a random button from latest supported prompt and click it."""
    if not payloads:
        print("No supported prompt payload available to click.")
        return False
    if not session_id:
        print("DISCORD_SESSION_ID is missing. Skipping random click.")
        return False

    latest = payloads[0]
    buttons = latest.get("buttons", [])
    if not buttons:
        print("No buttons available on latest crime prompt.")
        return False

    chosen = random.choice(buttons)
    label = str(chosen.get("label", ""))
    custom_id = str(chosen.get("custom_id", ""))
    print(f'Randomly selected button: "{label}"')

    return send_component_interaction(
        token=token,
        session_id=session_id,
        guild_id=str(latest.get("guild_id") or fallback_guild_id),
        channel_id=str(latest.get("channel_id") or fallback_channel_id),
        message_id=str(latest.get("message_id", "")),
        application_id=str(latest.get("application_id", DANK_MEMER_ID)),
        custom_id=custom_id,
        message_flags=int(latest.get("message_flags", 0)),
    )


if __name__ == "__main__":
    load_env_file(".env")

    # Online usage only:
    token = os.getenv("DISCORD_TOKEN", "")
    channel_id = os.getenv("DISCORD_CHANNEL_ID", "1478638019643834371")
    guild_id = os.getenv("DISCORD_GUILD_ID", DEFAULT_GUILD_ID)
    session_id = os.getenv("DISCORD_SESSION_ID", "").strip()

    if not token:
        print("Missing DISCORD_TOKEN. Set it in .env before running.")
        raise SystemExit(1)

    print(f"Using online mode for channel: {channel_id}")
    messages = retrieve_messages(channel_id, token)

    crime_payloads = extract_crime_prompt_payload(messages)
    print_prompt_and_buttons(crime_payloads)
    click_random_crime_button(
        token,
        session_id,
        crime_payloads,
        fallback_guild_id=guild_id,
        fallback_channel_id=channel_id,
    )