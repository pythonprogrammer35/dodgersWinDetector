"""Dodgers results, standings, and Panda Express promo status from the MLB Stats API.

Pure logic with no MCP imports, like kalshi_core (whose HTTP cache and constants
it reuses), so it can run in the MCP server, the HTTP API, or a Lambda.

Promo rule (Panda Express "DODGERSWIN", as reported for 2026): a Dodgers HOME
win unlocks the code until 11:59 PM Pacific the day after the game. Panda Express
sets the actual terms; the code comes from the PROMO_CODE env var so it can change.
"""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta

import kalshi_core as kc

PROMO_CODE_DEFAULT = "DODGERSWIN"
LOOKBACK_DAYS = 200  # long enough to reach the last game from anywhere in the offseason
NL_LEAGUE_ID = 104


def promo_code() -> str:
    return os.environ.get("PROMO_CODE", PROMO_CODE_DEFAULT).strip() or PROMO_CODE_DEFAULT


def _fetched() -> str:
    return kc._now().isoformat()


def _completed_games(days_back: int = LOOKBACK_DAYS) -> list[dict]:
    """Finished Dodgers games (home and away) in the last `days_back` days, oldest first."""
    today = kc._today_pacific()
    data = kc._get_json(
        f"{kc.MLB_BASE}/schedule",
        {
            "sportId": 1,
            "teamId": kc.DODGERS_TEAM_ID,
            "startDate": (today - timedelta(days=days_back)).isoformat(),
            "endDate": today.isoformat(),
            "gameType": kc.GAME_TYPES,
        },
    )
    games = []
    for day in data.get("dates", []):
        for g in day.get("games", []):
            if g.get("gameType") not in kc.GAME_TYPES.split(","):
                continue
            if g.get("status", {}).get("abstractGameState") != "Final":
                continue
            home_t, away_t = g["teams"]["home"], g["teams"]["away"]
            if home_t.get("score") is None or away_t.get("score") is None:
                continue  # postponed / cancelled games are "Final" with no score
            is_home = home_t["team"]["id"] == kc.DODGERS_TEAM_ID
            us, them = (home_t, away_t) if is_home else (away_t, home_t)
            start_utc = datetime.fromisoformat(g["gameDate"].replace("Z", "+00:00"))
            games.append(
                {
                    "game_pk": g["gamePk"],
                    "date": g.get("officialDate", day.get("date")),
                    "start_time_utc": start_utc.isoformat(),
                    "opponent": them["team"]["name"],
                    "home": is_home,
                    "dodgers_score": us["score"],
                    "opponent_score": them["score"],
                    "dodgers_won": us["score"] > them["score"],
                    "game_type": g.get("gameType"),
                    "game_number": g.get("gameNumber", 1),
                }
            )
    games.sort(key=lambda x: (x["date"], x["start_time_utc"]))
    return games


def _result_text(g: dict) -> str:
    return f"{'W' if g['dodgers_won'] else 'L'} {g['dodgers_score']}-{g['opponent_score']}"


def last_game_result() -> dict:
    """The Dodgers' most recent finished game."""
    games = _completed_games()
    if not games:
        return kc._unavailable(f"No finished Dodgers games in the last {LOOKBACK_DAYS} days.")
    g = games[-1]
    return {
        "available": True,
        "game": g,
        "result": _result_text(g),
        "source": "MLB Stats API",
        "fetched_at": _fetched(),
    }


def current_season() -> int:
    today = kc._today_pacific()
    return today.year if today.month >= 3 else today.year - 1


def season_standings(season: int | None = None) -> dict:
    """Dodgers regular-season record, division rank, streak, home and last-10 records."""
    season = season or current_season()
    data = kc._get_json(
        f"{kc.MLB_BASE}/standings",
        {"leagueId": NL_LEAGUE_ID, "season": season, "standingsTypes": "regularSeason"},
    )
    for div in data.get("records", []):
        for t in div.get("teamRecords", []):
            if t["team"]["id"] != kc.DODGERS_TEAM_ID:
                continue
            splits = {s["type"]: s for s in t.get("records", {}).get("splitRecords", [])}

            def rec(kind: str) -> str | None:
                s = splits.get(kind)
                return f"{s['wins']}-{s['losses']}" if s else None

            return {
                "available": True,
                "season": season,
                "record": f"{t['wins']}-{t['losses']}",
                "wins": t["wins"],
                "losses": t["losses"],
                "winning_pct": t.get("winningPercentage"),
                "division": "NL West",
                "division_rank": t.get("divisionRank"),
                "games_back": t.get("gamesBack"),
                "streak": (t.get("streak") or {}).get("streakCode"),
                "home_record": rec("home"),
                "last_ten": rec("lastTen"),
                "source": "MLB Stats API",
                "fetched_at": _fetched(),
            }
    return kc._unavailable(f"No {season} standings found for the Dodgers.")


def promo_valid_until(game_date: str) -> datetime:
    """11:59:59 PM Pacific on the day after the game's official date."""
    d = date.fromisoformat(game_date) + timedelta(days=1)
    return datetime.combine(d, time(23, 59, 59), tzinfo=kc.PACIFIC)


def promo_status() -> dict:
    """Is a Panda Express discount code active right now, and until when?"""
    home_wins = [g for g in _completed_games() if g["home"] and g["dodgers_won"]]
    if not home_wins:
        return {
            "available": True,
            "active": False,
            "reason": f"No Dodgers home wins in the last {LOOKBACK_DAYS} days.",
            "fetched_at": _fetched(),
        }
    g = home_wins[-1]  # doubleheader: both wins share one date, so one expiry
    until = promo_valid_until(g["date"])
    active = kc._now() <= until
    return {
        "available": True,
        "active": active,
        "code": promo_code() if active else None,
        "valid_until": until.isoformat(),
        "valid_until_text": until.strftime("%A, %B %-d at 11:59 PM Pacific"),
        "unlocked_by": {**g, "result": _result_text(g)},
        "how_to_redeem": (
            "Enter the code at checkout in the Panda Express app or website "
            "(Panda Rewards members). Panda Express sets the offer terms."
        )
        if active
        else None,
        "reason": None if active else "The code from the last home win has expired.",
        "fetched_at": _fetched(),
    }
