"""How the plan looks. Display only; all user and model text is HTML-escaped."""

from datetime import date
from html import escape

ICONS = {"activity": "🎟️", "attraction": "🏛️", "restaurant": "🍽️", "transport": "🚆",
         "flight": "✈️", "accommodation": "🛏️", "other": "📍"}

CSS = """<style>
h1,h2,h3,.hero b{font-family:Georgia,serif}
.hero{background:#0B4F5C;color:#fff;border-radius:18px;padding:22px 26px;margin-bottom:12px}
.hero b{font-size:2.2rem;display:block}
.stop{display:flex;gap:14px;border-left:3px dashed #7FB3B8;padding:0 0 14px 14px;margin-left:8px}
.time{min-width:52px;font-weight:700;color:#0B6E75}
.card{background:#fff;color:#12303A;border:1px solid #D5E5E8;border-radius:12px;padding:10px 14px;flex:1}
.ticket{border-left:8px solid #E8A33D;margin-bottom:10px}
</style>"""


def hero(trip):
    """ Generates the trip overview HTML, including its dates and current status. """
    start, end = date.fromisoformat(trip["start_date"]), date.fromisoformat(trip["end_date"])
    wait = (start - date.today()).days
    when = (f"{wait} days to go" if wait > 1 else "Tomorrow" if wait == 1
            else "Happening now" if end >= date.today() else "Past trip")
    return (f'<div class="hero"><b>{escape(trip["trip_destination"])}</b>'
            f'{start:%d %b} to {end:%d %b %Y}<br>{trip["travellers"]} traveller(s). {when}.</div>')


def stop(item):
    """ Generates the HTML representation of an itinerary stop. """
    where = f"<br><small>{escape(item['location'])}</small>" if item.get("location") else ""
    until = f"<br><small>until {escape(item['end'])}</small>" if item.get("end") else ""
    return (f'<div class="stop"><div class="time">{escape(item.get("start") or "Time unknown")}</div>'
            f'<div class="card">{ICONS.get(item["kind"], "📍")} <strong>{escape(item["title"])}</strong>'
            f'{until}{where}</div></div>')


def ticket(booking, currency):
    """ Generates the HTML representation of a booking and its cost. """
    until = f" to {booking['end_date']}" if booking.get("end_date") else ""
    extra = " · ".join(escape(str(booking[k])) for k in ("reference", "source_doc") if booking.get(k))
    return (f'<div class="card ticket">{ICONS.get(booking["type"], "📍")} '
            f'<strong>{escape(booking["title"])}</strong><br>{booking["start_date"]}{until}, '
            f'{booking["cost"]:.2f} {escape(currency)}<br><small>{extra}</small></div>')