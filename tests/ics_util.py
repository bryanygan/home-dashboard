import icalendar


def cal(*events: str) -> icalendar.Calendar:
    body = "".join(f"BEGIN:VEVENT\r\n{e.strip()}\r\nEND:VEVENT\r\n" for e in events)
    text = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\n{body}END:VCALENDAR\r\n"
    return icalendar.Calendar.from_ical(text.replace("\n", "\r\n").replace("\r\r", "\r"))


def ev(uid, summary, *lines):
    return "\n".join([f"UID:{uid}", f"SUMMARY:{summary}", *lines])
