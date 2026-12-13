"""Morning Briefing Service for Winny (Phase 8).

Delivers an automatic morning briefing on first login/start of the day:
- Weather summary via Open-Meteo (free, no API key needed)
- Pending reminders for the day
- Recent notes / top tasks
- Gated by config: [proactive] morning_briefing = true
- Guarded against duplicate delivery on the same calendar day
"""

from datetime import datetime, date
import sqlite3
from typing import Any, Callable, Dict, List, Optional
import httpx
import structlog
from config import WinnyConfig

logger = structlog.get_logger("winny.proactive.briefing")

# Weather code descriptions from Open-Meteo WMO weather interpretation codes
WMO_WEATHER_CODES = {
    0: "Clear skies",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}


class MorningBriefingService:
    def __init__(
        self,
        db_conn: sqlite3.Connection,
        config: Optional[WinnyConfig] = None,
        emit_fn: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ):
        self.conn = db_conn
        self.config = config or WinnyConfig.load()
        self.emit_fn = emit_fn

    def has_briefed_today(self) -> bool:
        """Check if morning briefing has already been delivered today."""
        today_str = date.today().isoformat()
        try:
            cursor = self.conn.execute(
                "SELECT value FROM proactive_state WHERE key = 'last_morning_briefing_date'"
            )
            row = cursor.fetchone()
            if row and row["value"] == today_str:
                return True
        except Exception as e:
            logger.warning("check_briefed_today_error", error=str(e))
        return False

    def mark_briefed_today(self) -> None:
        """Record today's date as having received the morning briefing."""
        today_str = date.today().isoformat()
        now_iso = datetime.now().isoformat()
        try:
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO proactive_state (key, value, updated_at)
                    VALUES ('last_morning_briefing_date', ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (today_str, now_iso),
                )
            logger.info("morning_briefing_marked_delivered", date=today_str)
        except Exception as e:
            logger.error("mark_briefed_today_error", error=str(e))

    async def get_weather(self) -> Dict[str, Any]:
        """Fetch current weather from Open-Meteo API."""
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                # Default coordinates (fallback or auto-detect)
                lat, lon, city = 28.6139, 77.2090, "your city"
                try:
                    # Attempt quick IP-based geolocation lookup
                    geo_resp = await client.get("https://ipapi.co/json/")
                    if geo_resp.status_code == 200:
                        geo_data = geo_resp.json()
                        lat = float(geo_data.get("latitude", lat))
                        lon = float(geo_data.get("longitude", lon))
                        city = geo_data.get("city", city)
                except Exception:
                    pass

                url = (
                    f"https://api.open-meteo.com/v1/forecast"
                    f"?latitude={lat}&longitude={lon}&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m"
                )
                resp = await client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    current = data.get("current", {})
                    temp = current.get("temperature_2m", "--")
                    humidity = current.get("relative_humidity_2m", "--")
                    code = current.get("weather_code", 0)
                    condition = WMO_WEATHER_CODES.get(code, "Clear")
                    return {
                        "ok": True,
                        "temperature": f"{temp}°C",
                        "condition": condition,
                        "humidity": f"{humidity}%",
                        "city": city,
                    }
        except Exception as e:
            logger.warning("weather_fetch_failed", error=str(e))

        return {
            "ok": False,
            "temperature": "pleasant",
            "condition": "Clear",
            "city": "your area",
        }

    def get_pending_reminders_today(self) -> List[Dict[str, Any]]:
        """Retrieve pending reminders scheduled for today."""
        today_str = date.today().isoformat()
        try:
            cursor = self.conn.execute(
                """
                SELECT id, text, trigger_at
                FROM reminders
                WHERE status = 'pending' AND trigger_at LIKE ?
                ORDER BY trigger_at ASC
                LIMIT 5
                """,
                (f"{today_str}%",),
            )
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error("get_reminders_today_failed", error=str(e))
            return []

    def get_recent_notes(self) -> List[Dict[str, Any]]:
        """Retrieve the most recent user notes."""
        try:
            cursor = self.conn.execute(
                """
                SELECT id, title, content
                FROM notes
                ORDER BY updated_at DESC
                LIMIT 2
                """
            )
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error("get_recent_notes_failed", error=str(e))
            return []

    async def generate_briefing(self, force: bool = False) -> Optional[Dict[str, Any]]:
        """Generate and deliver morning briefing if appropriate."""
        if not self.config.proactive.enabled or not self.config.proactive.morning_briefing:
            return None

        if not force and self.has_briefed_today():
            logger.info("morning_briefing_already_delivered_today")
            return None

        user_name = self.config.user.name or "there"
        now = datetime.now()
        day_str = now.strftime("%A, %B %d")

        weather = await self.get_weather()
        reminders = self.get_pending_reminders_today()
        notes = self.get_recent_notes()

        # Build cheerful spoken and text summary
        weather_text = f"{weather['condition']}, {weather['temperature']}" if weather.get("ok") else "Normal"

        lines = [
            f"Good morning, {user_name}! ☀️ Happy {now.strftime('%A')}!",
            f"🌡️ Weather in {weather['city']}: {weather_text}.",
        ]

        if reminders:
            lines.append(f"⏰ You have {len(reminders)} reminder(s) scheduled for today:")
            for r in reminders:
                dt_obj = datetime.fromisoformat(r["trigger_at"])
                time_str = dt_obj.strftime("%I:%M %p")
                lines.append(f"  • {time_str}: {r['text']}")
        else:
            lines.append("⏰ No pending reminders for today! Your schedule is clear.")

        if notes:
            lines.append(f"📝 Quick note on file: {notes[0]['title']}")

        lines.append("Winny is ready whenever you need me! ✨")
        full_text = "\n".join(lines)
        spoken_summary = f"Good morning {user_name}! Today is {day_str}. It's currently {weather_text} in {weather['city']}. You have {len(reminders)} reminders scheduled for today. Have a wonderful day!"

        briefing_payload = {
            "type": "morning_briefing",
            "date": day_str,
            "text": full_text,
            "spoken": spoken_summary,
            "weather": weather,
            "reminders_count": len(reminders),
        }

        self.mark_briefed_today()
        logger.info("morning_briefing_generated", reminders=len(reminders))
        return briefing_payload
