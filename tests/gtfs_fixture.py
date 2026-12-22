import io
import zipfile

LEG = "L1:A:B"

_FILES = {
    "trips.txt": "route_id,service_id,trip_id\nL1,wk,t1\nL1,sat,s1\nL1,wk,late\nL1,wk,back\nL1,hol,h1\n",
    "stop_times.txt": (
        "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "t1,08:00:00,08:00:00,A,1\nt1,08:05:00,08:05:00,B,2\n"
        "s1,09:00:00,09:00:00,A,1\ns1,09:05:00,09:05:00,B,2\n"
        "late,25:10:00,25:10:00,A,1\nlate,25:15:00,25:15:00,B,2\n"
        "back,08:30:00,08:30:00,B,1\nback,08:35:00,08:35:00,A,2\n"
        "h1,10:00:00,10:00:00,A,1\nh1,10:05:00,10:05:00,B,2\n"
    ),
    "calendar.txt": (
        "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
        "wk,1,1,1,1,1,0,0,20261201,20270228\n"
        "sat,0,0,0,0,0,1,0,20261201,20270228\n"
    ),
    # Friday 25 Dec 2026: weekday service off, holiday service on
    "calendar_dates.txt": "service_id,date,exception_type\nwk,20261225,2\nhol,20261225,1\n",
}


def public_zip() -> bytes:
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        for name, text in _FILES.items():
            z.writestr(name, text)
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("google_bus.zip", inner.getvalue())
    return outer.getvalue()
