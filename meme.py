import argparse
import json
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import main as dm


BASE_EARNING_COMMANDS = [
    "pls dig",
    "pls hunt",
    "pls crime",
    "pls search",
    "pls highlow",
    "pls work shift",
    "pls beg",
]

STATS_COMMANDS = [
    "pls inventory",
    "pls balance",
    "pls advancements prestige",
    "pls advancements omega",
]

STATE_VERSION = 1
DEFAULT_STATE_PATH = "meme_state.json"
DEFAULT_COOLDOWN_FALLBACK_SECONDS = 4.0
MARKET_MAINTENANCE_INTERVAL_HOURS = 2.0
MARKET_TARGETS = {
    "Life Saver": 52,
    "Rifle": 20,
    "Shovel": 20,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_now() -> datetime:
    return datetime.now().astimezone()


def iso_utc(dt: datetime | None = None) -> str:
    ref = dt or utc_now()
    return ref.astimezone(timezone.utc).isoformat()


def parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def local_date_str(dt: datetime | None = None) -> str:
    ref = dt or local_now()
    return ref.date().isoformat()


def default_state() -> dict[str, Any]:
    return {
        "schema_version": STATE_VERSION,
        "player_stats": {
            "last_balance_snapshot": None,
            "last_inventory_snapshot": None,
            "last_prestige_snapshot": None,
            "last_omega_snapshot": None,
            "derived": {
                "life_saver_count": 0,
            },
            "last_refresh_utc": None,
        },
        "earning_state": {
            "command_last_run": {},
            "command_next_eligible_at": {},
            "command_failures": {},
            "daily_last_claim_date": None,
            "lifesaver_checks": [],
            "market_checks": [],
            "today_runtime_budget_seconds": 0,
            "today_sessions": [],
            "planned_for_date": None,
        },
    }


def deep_merge_dict(dst: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    for key, value in src.items():
        if key in dst and isinstance(dst[key], dict) and isinstance(value, dict):
            deep_merge_dict(dst[key], value)
        else:
            dst[key] = value
    return dst


def load_state(state_path: str) -> dict[str, Any]:
    state = default_state()
    if not os.path.exists(state_path):
        return state
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            deep_merge_dict(state, raw)
    except Exception as exc:
        print(f"Could not load state file {state_path}: {exc}")
    return state


def save_state(state_path: str, state: dict[str, Any]) -> None:
    tmp_path = f"{state_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp_path, state_path)


def parse_cooldowns() -> dict[str, float]:
    cooldowns = dm.load_command_cooldowns("dank_memer_knowledge.json")
    clean: dict[str, float] = {}
    for key, value in cooldowns.items():
        val = float(value or 0.0)
        clean[key.lower()] = max(val, 0.0)
    return clean


def random_daily_budget_seconds(rng: random.Random) -> int:
    # Most days: 4-6h. Occasionally: close to 8h.
    if rng.random() < 0.2:
        return int(rng.uniform(7.5 * 3600, 8.0 * 3600))
    return int(rng.uniform(4.0 * 3600, 6.0 * 3600))


def _weights(count: int, rng: random.Random) -> list[float]:
    raw = [rng.uniform(0.8, 1.4) for _ in range(count)]
    total = sum(raw) or 1.0
    return [v / total for v in raw]


def _session_base_windows(day_local: datetime, session_count: int) -> list[tuple[datetime, datetime]]:
    tz = day_local.tzinfo
    assert tz is not None
    d = day_local.date()
    morning_start = datetime(d.year, d.month, d.day, 6, 0, tzinfo=tz)
    morning_end = datetime(d.year, d.month, d.day, 12, 0, tzinfo=tz)
    afternoon_start = datetime(d.year, d.month, d.day, 12, 0, tzinfo=tz)
    afternoon_end = datetime(d.year, d.month, d.day, 18, 0, tzinfo=tz)
    night_start = datetime(d.year, d.month, d.day, 18, 0, tzinfo=tz)
    night_end = datetime(d.year, d.month, d.day, 23, 40, tzinfo=tz)

    buckets = [
        (morning_start, morning_end),
        (afternoon_start, afternoon_end),
        (night_start, night_end),
    ]
    if session_count >= 3:
        return buckets
    return [buckets[0], buckets[1]] if random.random() < 0.5 else [buckets[1], buckets[2]]


def build_daily_sessions(now_local: datetime, rng: random.Random) -> tuple[int, list[dict[str, Any]]]:
    budget = random_daily_budget_seconds(rng)
    session_count = 3 if budget > 5 * 3600 or rng.random() < 0.55 else 2
    buckets = _session_base_windows(now_local, session_count)
    split = _weights(session_count, rng)

    sessions: list[dict[str, Any]] = []
    for idx, (window_start, window_end) in enumerate(buckets):
        bucket_seconds = max(int((window_end - window_start).total_seconds()), 1)
        target_seconds = int(budget * split[idx])
        target_seconds = min(target_seconds, int(bucket_seconds * 0.9))
        target_seconds = max(target_seconds, 35 * 60)

        latest_start = window_end - timedelta(seconds=target_seconds)
        if latest_start <= window_start:
            start_at = window_start
        else:
            gap = int((latest_start - window_start).total_seconds())
            offset = rng.randint(0, max(gap, 0))
            start_at = window_start + timedelta(seconds=offset)
        end_at = start_at + timedelta(seconds=target_seconds)

        sessions.append(
            {
                "id": f"{now_local.date().isoformat()}-s{idx + 1}",
                "start_local": start_at.isoformat(),
                "end_local": end_at.isoformat(),
                "completed": False,
                "started_at_utc": None,
                "ended_at_utc": None,
            }
        )

    sessions.sort(key=lambda s: s["start_local"])
    return budget, sessions


def ensure_today_plan(state: dict[str, Any], now_local: datetime, rng: random.Random) -> None:
    earning = state["earning_state"]
    today = now_local.date().isoformat()
    if earning.get("planned_for_date") == today and isinstance(earning.get("today_sessions"), list):
        return

    budget, sessions = build_daily_sessions(now_local, rng)
    earning["planned_for_date"] = today
    earning["today_runtime_budget_seconds"] = budget
    earning["today_sessions"] = sessions
    print(f"Planned {len(sessions)} sessions, total budget ~{round(budget / 3600, 2)}h for {today}.")


def _prune_lifesaver_checks_to_today(state: dict[str, Any], now_local: datetime) -> None:
    checks = state["earning_state"].get("lifesaver_checks", [])
    if not isinstance(checks, list):
        state["earning_state"]["lifesaver_checks"] = []
        return

    pruned: list[str] = []
    for ts in checks:
        dt = parse_iso(str(ts))
        if not dt:
            continue
        if dt.astimezone(now_local.tzinfo).date() == now_local.date():
            pruned.append(dt.astimezone(timezone.utc).isoformat())
    state["earning_state"]["lifesaver_checks"] = pruned


def _session_bounds(session: dict[str, Any]) -> tuple[datetime | None, datetime | None]:
    start = parse_iso(str(session.get("start_local") or ""))
    end = parse_iso(str(session.get("end_local") or ""))
    return start, end


def get_active_or_next_session(
    state: dict[str, Any], now_local: datetime
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    sessions = state["earning_state"].get("today_sessions", [])
    if not isinstance(sessions, list):
        return None, None

    active = None
    next_up = None
    for session in sessions:
        if not isinstance(session, dict):
            continue
        if session.get("completed"):
            continue
        start, end = _session_bounds(session)
        if not start or not end:
            continue
        if now_local > end:
            session["completed"] = True
            session["ended_at_utc"] = session.get("ended_at_utc") or iso_utc()
            continue
        if start <= now_local <= end:
            active = session
            break
        if now_local < start and next_up is None:
            next_up = session
    return active, next_up


def _load_json_if_exists(path: str) -> Any:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _latest_balance_snapshot(path: str = "balance_history.json") -> dict[str, Any] | None:
    loaded = _load_json_if_exists(path)
    if isinstance(loaded, list) and loaded:
        candidate = loaded[-1]
        if isinstance(candidate, dict):
            return candidate
    return None


def _inventory_item_count(
    state: dict[str, Any],
    item_name: str,
) -> int:
    player = state.get("player_stats", {})
    inv = player.get("last_inventory_snapshot", {})
    if not isinstance(inv, dict):
        return 0
    totals = inv.get("item_totals", {})
    if not isinstance(totals, dict):
        return 0
    try:
        return int(totals.get(item_name, 0))
    except Exception:
        return 0


def refresh_inventory_snapshot(
    state: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    cooldowns: dict[str, float],
    dry_run: bool,
) -> None:
    if dry_run:
        return

    sent = dm.send_message(channel_id, token, "pls inventory")
    if not sent:
        return
    cmd_id = str(sent.get("id") or "")
    time.sleep(1.2)
    dm.track_inventory_locally(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command_message_id=cmd_id,
    )
    wait_for = cooldowns.get("pls inventory", DEFAULT_COOLDOWN_FALLBACK_SECONDS)
    time.sleep(max(wait_for, 0.8))

    player = state["player_stats"]
    player["last_inventory_snapshot"] = _load_json_if_exists("inventory.json")
    if isinstance(player.get("last_inventory_snapshot"), dict):
        totals = player["last_inventory_snapshot"].get("item_totals", {})
        if isinstance(totals, dict):
            try:
                player["derived"]["life_saver_count"] = int(totals.get("Life Saver", 0))
            except Exception:
                pass


def refresh_player_stats(
    state: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    cooldowns: dict[str, float],
    dry_run: bool,
) -> None:
    if dry_run:
        print("DRY RUN: would refresh player stats via inventory/balance/prestige/omega commands.")
        return

    refresh_inventory_snapshot(
        state=state,
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        cooldowns=cooldowns,
        dry_run=dry_run,
    )

    for command in STATS_COMMANDS:
        if command == "pls inventory":
            continue
        dm.send_command_with_optional_interaction(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            command=command,
        )
        wait_for = cooldowns.get(command.lower(), DEFAULT_COOLDOWN_FALLBACK_SECONDS)
        time.sleep(max(wait_for, 0.8))

    player = state["player_stats"]
    player["last_balance_snapshot"] = _latest_balance_snapshot("balance_history.json")
    player["last_prestige_snapshot"] = _load_json_if_exists("advancements_prestige.json")
    player["last_omega_snapshot"] = _load_json_if_exists("advancements_omega.json")
    player["last_refresh_utc"] = iso_utc()


def maybe_run_daily(
    state: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    dry_run: bool,
) -> bool:
    today = local_date_str()
    earning = state["earning_state"]
    if earning.get("daily_last_claim_date") == today:
        return False

    if dry_run:
        print("DRY RUN: would run pls daily and mark daily_last_claim_date.")
        earning["daily_last_claim_date"] = today
        return True

    dm.send_command_with_optional_interaction(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        command="pls daily",
    )
    earning["daily_last_claim_date"] = today
    return True


def _parse_market_offer_for_item(card: dict[str, Any], item_name: str) -> dict[str, Any] | None:
    content = ""
    parts = card.get("components", []) or []
    if parts and isinstance(parts[0], dict):
        content = str(parts[0].get("content") or "")
    if not content:
        return None

    item_lower = item_name.lower().strip()
    first_line = dm._clean_discord_text(content.splitlines()[0] if content.splitlines() else "")
    first_lower = first_line.lower()
    if item_lower not in first_lower or "selling" not in first_lower:
        return None

    qty_match = re.search(r"selling\s+([\d,]+)", first_lower)
    quantity = int(qty_match.group(1).replace(",", "")) if qty_match else 0
    clean_full = dm._clean_discord_text(content)

    for_line = ""
    for raw_line in content.splitlines():
        cleaned_line = dm._clean_discord_text(raw_line)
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
            if re.fullmatch(r"[\d,]+", tail):
                is_coin_offer = True

    total_price = int(total_match.group(1).replace(",", "")) if total_match else None
    unit_price = int(unit_match.group(1).replace(",", "")) if unit_match else None
    if unit_price is None and total_price is not None and quantity > 0:
        unit_price = int(total_price / quantity)

    partial_allowed = "partial accepting allowed" in clean_full.lower()
    accessory = card.get("accessory", {}) or {}
    button_custom_id = str(accessory.get("custom_id") or "")
    order_id = order_match.group(1) if order_match else ""

    return {
        "quantity": quantity,
        "total_price": total_price,
        "unit_price": unit_price,
        "is_coin_offer": is_coin_offer,
        "partial_allowed": partial_allowed,
        "order_id": order_id,
        "button_custom_id": button_custom_id,
    }


def _collect_market_offers_for_item(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    item_name: str,
) -> tuple[list[dict[str, Any]], str]:
    sent = dm.send_message(channel_id, token, f"pls market view {item_name.lower()}")
    if not sent:
        return [], ""
    cmd_id = str(sent.get("id") or "")
    time.sleep(1.2)
    reply = dm._find_reply_to_command(channel_id, token, cmd_id, attempts=12, delay_seconds=1.0)
    if not reply:
        return [], cmd_id

    offers: list[dict[str, Any]] = []
    seen_pages: set[int] = set()
    current = reply
    for _ in range(40):
        page_data = dm._parse_market_page(current)
        page = int(page_data.get("page", 1))
        total_pages = int(page_data.get("total_pages", 1))
        if page not in seen_pages:
            for card in dm._extract_market_cards(current):
                parsed = _parse_market_offer_for_item(card, item_name)
                if (
                    parsed
                    and parsed.get("is_coin_offer")
                    and parsed.get("unit_price") is not None
                    and int(parsed.get("quantity", 0)) > 0
                ):
                    offers.append(parsed)
            seen_pages.add(page)
        if len(seen_pages) >= total_pages:
            break
        nxt = dm.go_to_next_market_page(current, channel_id, guild_id, token, session_id)
        if not nxt:
            break
        current = nxt
    return offers, cmd_id


def _buy_item_to_target(
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    item_name: str,
    current_qty: int,
    target_qty: int,
) -> bool:
    needed = max(target_qty - current_qty, 0)
    if needed <= 0:
        return False

    offers, _ = _collect_market_offers_for_item(
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        item_name=item_name,
    )
    if not offers:
        print(f"No {item_name} sell offers found in market.")
        return False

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
        f"{item_name}: count={current_qty}, target={target_qty}, needed={needed}, "
        f"unit={chosen.get('unit_price')}, offer_qty={chosen.get('quantity')}"
    )

    if order_id:
        accept_command = (
            f"pls market accept {order_id} {buy_qty}"
            if chosen.get("partial_allowed")
            else f"pls market accept {order_id}"
        )
        sent = dm.send_message(channel_id, token, accept_command)
        if sent:
            time.sleep(1.5)
            dm._try_confirm_latest_market_action(channel_id, guild_id, token, session_id)
            return True
    return False


def maybe_run_market_maintenance(
    state: dict[str, Any],
    channel_id: str,
    guild_id: str,
    token: str,
    session_id: str,
    cooldowns: dict[str, float],
    dry_run: bool,
) -> bool:
    earning = state["earning_state"]
    checks: list[str] = earning.get("market_checks", [])
    if not isinstance(checks, list):
        checks = []
        earning["market_checks"] = checks
    if checks:
        last_dt = parse_iso(checks[-1])
        if last_dt:
            gap = utc_now() - last_dt.astimezone(timezone.utc)
            if gap.total_seconds() < MARKET_MAINTENANCE_INTERVAL_HOURS * 3600:
                return False

    if dry_run:
        print("DRY RUN: would run 2-hour market maintenance (life saver/rifle/shovel).")
        checks.append(iso_utc())
        return True

    refresh_inventory_snapshot(
        state=state,
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        cooldowns=cooldowns,
        dry_run=False,
    )

    for item_name, target_qty in MARKET_TARGETS.items():
        current_qty = _inventory_item_count(state, item_name)
        _buy_item_to_target(
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            item_name=item_name,
            current_qty=current_qty,
            target_qty=target_qty,
        )

    # Refresh inventory after buying so state has current counts.
    refresh_inventory_snapshot(
        state=state,
        channel_id=channel_id,
        guild_id=guild_id,
        token=token,
        session_id=session_id,
        cooldowns=cooldowns,
        dry_run=False,
    )
    checks.append(iso_utc())
    # Keep legacy field in sync for backward compatibility/debug visibility.
    legacy_checks = earning.get("lifesaver_checks", [])
    if isinstance(legacy_checks, list):
        legacy_checks.append(checks[-1])
        if len(legacy_checks) > 40:
            earning["lifesaver_checks"] = legacy_checks[-40:]
    if len(checks) > 40:
        earning["market_checks"] = checks[-40:]
    return True


def get_next_eligible_at(state: dict[str, Any], command: str, default_eligible: datetime) -> datetime:
    raw = state["earning_state"]["command_next_eligible_at"].get(command.lower())
    parsed = parse_iso(str(raw)) if raw else None
    if parsed:
        return parsed.astimezone(timezone.utc)
    return default_eligible


def set_command_timing(
    state: dict[str, Any],
    command: str,
    run_at_utc: datetime,
    cooldown_seconds: float,
    jitter_seconds: float,
) -> None:
    cmd = command.lower()
    state["earning_state"]["command_last_run"][cmd] = run_at_utc.isoformat()
    due_at = run_at_utc + timedelta(seconds=max(cooldown_seconds + jitter_seconds, 0.8))
    state["earning_state"]["command_next_eligible_at"][cmd] = due_at.isoformat()


def choose_due_command(
    state: dict[str, Any],
    commands: list[str],
    now_utc: datetime,
) -> tuple[str | None, float]:
    eligible: list[str] = []
    next_due: datetime | None = None
    for cmd in commands:
        due = get_next_eligible_at(state, cmd, now_utc)
        if due <= now_utc:
            eligible.append(cmd)
        elif next_due is None or due < next_due:
            next_due = due

    if not eligible:
        if not next_due:
            return None, 1.0
        wait_for = max((next_due - now_utc).total_seconds(), 0.8)
        return None, wait_for

    # Prefer least-recently-run commands to avoid repetitive patterns.
    candidates: list[tuple[float, str]] = []
    for cmd in eligible:
        raw_last = state["earning_state"]["command_last_run"].get(cmd.lower())
        last_dt = parse_iso(str(raw_last)) if raw_last else None
        age = (now_utc - last_dt.astimezone(timezone.utc)).total_seconds() if last_dt else 10**9
        age += random.uniform(-3.0, 3.0)
        candidates.append((age, cmd))
    candidates.sort(reverse=True)
    return candidates[0][1], 0.0


def command_jitter_seconds() -> float:
    return random.uniform(0.5, 2.8)


def print_schedule_preview(state: dict[str, Any], commands: list[str]) -> None:
    earning = state["earning_state"]
    planned_date = earning.get("planned_for_date")
    budget = int(earning.get("today_runtime_budget_seconds") or 0)
    print(f"[DRY RUN] planned_for_date={planned_date} runtime_budget_hours={round(budget / 3600, 2)}")
    print("[DRY RUN] sessions:")
    for session in earning.get("today_sessions", []):
        if not isinstance(session, dict):
            continue
        print(
            "  -",
            session.get("id"),
            session.get("start_local"),
            "->",
            session.get("end_local"),
            f"completed={session.get('completed')}",
        )

    print("[DRY RUN] command due map:")
    now_utc = utc_now()
    for cmd in commands:
        due = get_next_eligible_at(state, cmd, now_utc)
        delta = (due - now_utc).total_seconds()
        print(f"  - {cmd}: {'ready' if delta <= 0 else f'in {round(delta, 1)}s'}")


def run_loop(args: argparse.Namespace) -> None:
    dm.load_env_file(".env")
    token = os.getenv("DISCORD_TOKEN", "")
    channel_id = os.getenv("DISCORD_CHANNEL_ID", "1478638019643834371")
    guild_id = os.getenv("DISCORD_GUILD_ID", "1478638019643834368")
    session_id = os.getenv("DISCORD_SESSION_ID", "")

    if not args.dry_run and not token:
        print("Missing DISCORD_TOKEN. Set it in .env before running.")
        raise SystemExit(1)

    state = load_state(args.state_path)
    cooldowns = parse_cooldowns()
    commands = list(BASE_EARNING_COMMANDS)
    rng = random.Random()
    rng.seed()
    iterations = 0
    last_stats_refresh: datetime | None = None

    while True:
        now_local = local_now()
        now_utc = utc_now()

        ensure_today_plan(state, now_local, rng)
        active_session, next_session = get_active_or_next_session(state, now_local)

        if args.dry_run and iterations == 0:
            print_schedule_preview(state, commands)
            maybe_run_daily(state, channel_id, guild_id, token, session_id, dry_run=True)
            maybe_run_market_maintenance(
                state=state,
                channel_id=channel_id,
                guild_id=guild_id,
                token=token,
                session_id=session_id,
                cooldowns=cooldowns,
                dry_run=True,
            )
            save_state(args.state_path, state)
            print("[DRY RUN] Preview complete.")
            return

        if not active_session:
            if next_session:
                start = parse_iso(str(next_session.get("start_local") or ""))
                if start:
                    wait_for = max((start - now_local).total_seconds(), 1.0)
                    print(f"Outside active session. Sleeping {round(min(wait_for, 300), 1)}s.")
                    save_state(args.state_path, state)
                    time.sleep(min(wait_for, 300))
                    continue

            # Day is complete or no usable sessions; idle until date rollover check.
            print("No remaining sessions for today. Sleeping 5 minutes.")
            save_state(args.state_path, state)
            time.sleep(300)
            continue

        if not active_session.get("started_at_utc"):
            active_session["started_at_utc"] = iso_utc()
            print(f"Session started: {active_session.get('id')}")

        session_end = parse_iso(str(active_session.get("end_local") or ""))
        if not session_end:
            active_session["completed"] = True
            active_session["ended_at_utc"] = iso_utc()
            save_state(args.state_path, state)
            continue

        if now_local >= session_end:
            active_session["completed"] = True
            active_session["ended_at_utc"] = iso_utc()
            print(f"Session ended: {active_session.get('id')}")
            save_state(args.state_path, state)
            continue

        # Refresh player stats on session start and periodically during long runs.
        if last_stats_refresh is None or (now_utc - last_stats_refresh).total_seconds() >= 3600:
            refresh_player_stats(
                state=state,
                channel_id=channel_id,
                guild_id=guild_id,
                token=token,
                session_id=session_id,
                cooldowns=cooldowns,
                dry_run=args.dry_run,
            )
            last_stats_refresh = utc_now()
            save_state(args.state_path, state)

        did_daily = maybe_run_daily(
            state=state,
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            dry_run=args.dry_run,
        )
        if did_daily and not args.dry_run:
            time.sleep(max(cooldowns.get("pls daily", DEFAULT_COOLDOWN_FALLBACK_SECONDS), 1.0))
            save_state(args.state_path, state)

        did_life = maybe_run_market_maintenance(
            state=state,
            channel_id=channel_id,
            guild_id=guild_id,
            token=token,
            session_id=session_id,
            cooldowns=cooldowns,
            dry_run=args.dry_run,
        )
        if did_life and not args.dry_run:
            time.sleep(max(cooldowns.get("pls market", DEFAULT_COOLDOWN_FALLBACK_SECONDS), 1.0))
            save_state(args.state_path, state)

        cmd, wait_for = choose_due_command(state, commands, utc_now())
        if not cmd:
            bounded = min(max(wait_for, 0.8), 20.0)
            time.sleep(bounded)
            save_state(args.state_path, state)
            continue

        print(f"[{time.strftime('%H:%M:%S')}] Running command: {cmd}")
        cmd_start = utc_now()
        if not args.dry_run:
            dm.send_command_with_optional_interaction(
                channel_id=channel_id,
                guild_id=guild_id,
                token=token,
                session_id=session_id,
                command=cmd,
            )
        cooldown_seconds = cooldowns.get(cmd.lower(), DEFAULT_COOLDOWN_FALLBACK_SECONDS)
        jitter = command_jitter_seconds()
        set_command_timing(state, cmd, cmd_start, cooldown_seconds, jitter)

        save_state(args.state_path, state)
        iterations += 1
        if args.max_iterations > 0 and iterations >= args.max_iterations:
            print(f"Reached max iterations: {args.max_iterations}")
            return

        pause = max(min(cooldown_seconds / 3.0, 8.0), 0.8) + jitter
        remaining_session = max((session_end - local_now()).total_seconds(), 0.0)
        time.sleep(min(pause, max(remaining_session, 0.0), 20.0))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Dank Memer earning scheduler with persistent state.")
    parser.add_argument("--state-path", default=DEFAULT_STATE_PATH, help="Path to state JSON file.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print session + command decisions without sending Discord commands.",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=0,
        help="Stop after N earning command iterations (0 = unlimited).",
    )
    return parser


if __name__ == "__main__":
    cli_args = build_parser().parse_args()
    run_loop(cli_args)
