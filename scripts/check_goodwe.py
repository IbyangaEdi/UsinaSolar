#!/usr/bin/env python3
"""
Monitora a usina GoodWe e alerta por e-mail quando um microinversor sai do
estado normal (ou volta a ele) durante o horario em que deveria estar
gerando. Ao final do dia (disparo dedicado via IS_DAILY_REPORT) envia o
relatorio de fechamento.

Le a API SEMS+ (semsplus.goodwe.com / us-gateway.semsportal.com) atraves de
semsplus.py. O portal antigo (semsportal.com) foi abandonado pela GoodWe em
10/11/2026: ele ainda responde "sucesso", mas com dados vazios.

Credenciais: variaveis de ambiente quando rodando em CI, senao
credentials.env ao lado deste arquivo.

Uso: python3 check_goodwe.py
Saida (stdout, ultima linha): OK | ALERT | RECOVERED | REPORT | ERROR
"""
import csv
import json
import os
import re
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from semsplus import SemsPlus  # noqa: E402

BRAZIL_TZ = timezone(timedelta(hours=-3))

# No repositorio os scripts ficam em scripts/ e os dados em data/ na raiz.
# Na maquina do Edval tudo mora na mesma pasta (~/.goodwe-monitor).
ROOT = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(ROOT)
DATA_DIR = next((d for d in (os.path.join(ROOT, "data"), os.path.join(_PARENT, "data"))
                 if os.path.isdir(d)), ROOT)
STATE_PATH = os.path.join(DATA_DIR, "state.json")
LOG_PATH = os.path.join(DATA_DIR, "monitor.log")
HISTORY_PATH = os.path.join(DATA_DIR, "history.csv")

STATION_ID = "33ce298a-1da6-44d1-8357-b4c1bb810deb"

DAYLIGHT_START_HOUR = 7
DAYLIGHT_END_HOUR = 17

# A API SEMS+ devolve um status numerico por dispositivo. 5 = gerando
# normalmente (observado com as 5 unidades em producao em 07/12/2026).
# Qualquer outro valor conta como anormal.
STATUS_NORMAL = 5
# Quantas leituras anormais seguidas antes de alarmar. Evita alarme por uma
# unica leitura ruidosa ou por um hiccup de comunicacao.
ABNORMAL_THRESHOLD = 2


def log(msg):
    os.makedirs(os.path.dirname(LOG_PATH) or ".", exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(f"{datetime.now(BRAZIL_TZ).isoformat(timespec='seconds')} {msg}\n")


def creds():
    required = ["SEMS_ACCOUNT", "SEMS_PASSWORD", "ZOHO_SMTP_HOST", "ZOHO_SMTP_PORT",
                "ZOHO_USER", "ZOHO_PASSWORD", "ALERT_TO"]
    if all(k in os.environ for k in required):
        return {k: os.environ[k] for k in required}
    values = {}
    path = os.path.join(ROOT, "credentials.env")
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k] = v.strip()
    missing = [k for k in required if k not in values]
    if missing:
        raise RuntimeError("faltam credenciais: %s" % ", ".join(missing))
    return values


def load_state():
    state = {}
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH) as f:
            state = json.load(f)
    state.setdefault("inverters", {})
    return state


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
    with open(STATE_PATH, "w") as f:
        json.dump(state, f)


def send_email(c, subject, body_text):
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = c["ZOHO_USER"]
    msg["To"] = c["ALERT_TO"]
    with smtplib.SMTP(c["ZOHO_SMTP_HOST"], int(c["ZOHO_SMTP_PORT"]), timeout=20) as server:
        server.starttls()
        server.login(c["ZOHO_USER"], c["ZOHO_PASSWORD"])
        server.send_message(msg)


def in_daylight_window(now):
    return DAYLIGHT_START_HOUR <= now.hour < DAYLIGHT_END_HOUR


NUM_RE = re.compile(r"-?\d+(\.\d+)?")


def parse_number(text):
    if not text:
        return 0.0
    m = NUM_RE.search(str(text))
    return float(m.group()) if m else 0.0


def read_today_history(today_str):
    if not os.path.exists(HISTORY_PATH):
        return []
    with open(HISTORY_PATH) as f:
        return [r for r in csv.DictReader(f) if r["timestamp"].startswith(today_str)]


def read_today_events(today_str):
    if not os.path.exists(LOG_PATH):
        return []
    pattern = re.compile(r"^(\S+) EVENT (ALERT|RECOVERED) (.*)$")
    events = []
    with open(LOG_PATH) as f:
        for line in f:
            if line.startswith(today_str):
                m = pattern.match(line.strip())
                if m:
                    events.append({"time": m.group(1), "type": m.group(2), "detail": m.group(3)})
    return events


def build_daily_report(name, now, today_str):
    rows = read_today_history(today_str)
    events = read_today_events(today_str)

    if rows:
        eday_final = max(parse_number(r["eday_kwh"]) for r in rows)
        peak_row = max(rows, key=lambda r: parse_number(r["pac_kw"]))
        peak_pac = parse_number(peak_row["pac_kw"])
        peak_time = peak_row["timestamp"][11:16]
    else:
        eday_final, peak_pac, peak_time = 0.0, 0.0, "-"

    lines = [
        f"Relatorio de fechamento - {name}",
        f"Data: {now.strftime('%d/%m/%Y')}",
        "",
        f"Geracao total do dia: {eday_final:.1f} kWh",
        f"Pico de potencia: {peak_pac:.2f} kW as {peak_time}",
        "",
    ]
    if events:
        lines.append(f"Eventos do dia ({len(events)}):")
        for ev in events:
            title = "saiu do normal" if ev["type"] == "ALERT" else "voltou ao normal"
            lines.append(f"- {ev['time'][11:16]} {title}: {ev['detail']}")
    else:
        lines.append("Nenhum evento de falha registrado hoje - tudo funcionou normalmente.")
    lines.append("")

    subject = f"[GoodWe] Fechamento do dia - {name} - {now.strftime('%d/%m/%Y')}"
    return subject, "\n".join(lines)


def record_history(now, pac, eday, emonth, eyear, status):
    new_file = not os.path.exists(HISTORY_PATH)
    os.makedirs(os.path.dirname(HISTORY_PATH) or ".", exist_ok=True)
    with open(HISTORY_PATH, "a") as f:
        if new_file:
            f.write("timestamp,pac_kw,eday_kwh,emonth_kwh,etotal_kwh,status\n")
        f.write(f"{now.isoformat(timespec='minutes')},{pac},{eday},{emonth},{eyear},{status}\n")


def collect(client, now):
    """Le a usina na API SEMS+ e devolve o que o monitor precisa."""
    flow = client.flow(STATION_ID) or {}
    today = now.date()
    first_of_month = today.replace(day=1)
    first_of_year = today.replace(month=1, day=1)

    def energy(dimension, start, end):
        d = client.production({
            "stationId": STATION_ID,
            "items": ["profitProStats", "proSystemTotalStats"],
            "dimension": dimension,
            "isReport": False,
            "startTime": f"{start} 00:00:00",
            "endTime": f"{end} 23:59:59",
        }) or {}
        return float(d.get("proSystemTotalStats") or 0.0)

    return {
        "name": flow.get("name") or "usina",
        "pac": float(flow.get("pAc") or 0.0),
        "status": flow.get("status"),
        "eday": energy("day", today, today),
        "emonth": energy("month", first_of_month, today),
        "eyear": energy("year", first_of_year, today),
        "inverters": client.devices(STATION_ID),
    }


def main():
    c = creds()
    now = datetime.now(BRAZIL_TZ)
    state = load_state()

    try:
        client = SemsPlus(c["SEMS_ACCOUNT"], c["SEMS_PASSWORD"])
        client.login()
        data = collect(client, now)
    except Exception as e:
        log(f"ERROR checking SEMS+: {e}")
        print("ERROR")
        return

    name = data["name"]
    daylight = in_daylight_window(now)
    log(f"pac={data['pac']}kW status={data['status']} daylight={daylight} "
        f"eday={data['eday']} inversores={len(data['inverters'])}")
    record_history(now, data["pac"], data["eday"], data["emonth"], data["eyear"], data["status"])

    emails = []

    # Alerta por unidade: a usina pode continuar gerando no total mesmo com um
    # microinversor parado, entao o criterio nunca e o total.
    inv_state = state["inverters"]
    newly_down, newly_recovered = [], []
    for inv in data["inverters"]:
        key = inv.get("sn") or inv.get("name")
        label = f"{inv.get('name') or key} ({key})"
        s = inv_state.setdefault(key, {"consecutive_zero": 0, "alert_active": False})
        if not daylight:
            s["consecutive_zero"] = 0
            continue
        if inv.get("status") != STATUS_NORMAL:
            s["consecutive_zero"] = s.get("consecutive_zero", 0) + 1
            if s["consecutive_zero"] >= ABNORMAL_THRESHOLD and not s.get("alert_active"):
                s["alert_active"] = True
                newly_down.append(f"{label} - status {inv.get('status')}")
                log(f"EVENT ALERT microinversor={inv.get('name')} sn={key} status={inv.get('status')}")
        else:
            s["consecutive_zero"] = 0
            if s.get("alert_active"):
                s["alert_active"] = False
                newly_recovered.append(label)
                log(f"EVENT RECOVERED microinversor={inv.get('name')} sn={key}")

    if newly_down:
        emails.append((
            f"[ALERTA] {len(newly_down)} microinversor(es) fora do normal em {name}",
            "Os seguintes microinversores sairam do estado normal durante o "
            "horario de sol:\n\n"
            + "\n".join(f"- {n}" for n in newly_down)
            + f"\n\nHorario: {now.strftime('%d/%m/%Y %H:%M')}\n"
            f"Usina no total: {data['pac']:.2f} kW agora, {data['eday']:.1f} kWh hoje.\n\n"
            "Verifique cada unidade em https://semsplus.goodwe.com",
        ))
    if newly_recovered:
        emails.append((
            f"[GoodWe] {len(newly_recovered)} microinversor(es) voltou/voltaram ao normal em {name}",
            "Os seguintes microinversores voltaram ao estado normal:\n\n"
            + "\n".join(f"- {n}" for n in newly_recovered)
            + f"\n\nHorario: {now.strftime('%d/%m/%Y %H:%M')}\n",
        ))

    if os.environ.get("IS_DAILY_REPORT") == "true":
        emails.append(build_daily_report(name, now, now.date().isoformat()))

    save_state(state)

    status = "OK"
    for subject, body in emails:
        try:
            send_email(c, subject, body)
        except Exception as e:
            log(f"ERROR sending email ({subject}): {e}")
        if "ALERTA" in subject:
            status = "ALERT"
        elif "voltou" in subject and status == "OK":
            status = "RECOVERED"
        elif "Fechamento" in subject and status == "OK":
            status = "REPORT"
    print(status)


if __name__ == "__main__":
    main()
