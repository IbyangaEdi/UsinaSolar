"""Cliente da API SEMS+ da GoodWe (us-gateway). Substitui o semsportal.com antigo."""
import json, time, base64, hashlib, urllib.request

GATEWAY = "https://us-gateway.semsportal.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")
DEVICE_UUID = "00000000-0000-4000-8000-000000000000"


class SemsPlus:
    def __init__(self, account, password):
        self.account = account
        self.password = password
        self.session = None

    def _headers(self, tok):
        ts = int(time.time() * 1000)
        raw = "%d@%s@%s" % (ts, tok.get("uid", ""), tok.get("token", ""))
        sig = base64.b64encode(
            ("%s@%s" % (hashlib.sha256(raw.encode()).hexdigest(), ts)).encode()).decode()
        return {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "token": json.dumps(tok, separators=(",", ":")),
            "X-Signature": sig,
            "neutral": "0",
            "currentLang": "en",
            "os": "macOS 10.15.7 desktop",
            "brand": "Chrome 158.0.0.0 Google Inc. pt-BR America/Maceio",
            "uuid": DEVICE_UUID,
            "Origin": "https://semsplus.goodwe.com",
            "Referer": "https://semsplus.goodwe.com/",
            "User-Agent": UA,
        }

    def _call(self, path, method="GET", body=None, tok=None, timeout=60):
        url = GATEWAY + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=self._headers(tok or self.session))
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode())
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(3)

    def login(self):
        empty = {"uid": "", "timestamp": 0, "token": "",
                 "client": "semsPlusWeb", "version": "", "language": "en"}
        pwd = base64.b64encode(
            hashlib.md5(self.password.encode()).hexdigest().encode()).decode()
        r = self._call("/web/sems/sems-user/api/v1/auth/cross-login", "POST",
                       {"account": self.account, "pwd": pwd, "agreement": 1,
                        "isLocal": False, "isChinese": False}, tok=empty)
        if r.get("code") != "00000":
            raise RuntimeError("login SEMS+ falhou: %s" % r.get("translationCode"))
        d = r["data"]
        # o campo uuid PRECISA ir dentro do JSON do header token, senao a API devolve C0602
        self.session = {"uid": d["uid"], "timestamp": d["timestamp"], "token": d["token"],
                        "client": d.get("client", "semsPlusWeb"), "version": d.get("version", ""),
                        "language": d.get("language", "en"), "uuid": d.get("uuid")}
        return self.session

    def _plant(self, path, method="GET", body=None):
        r = self._call("/web/sems/sems-plant/api/" + path, method, body)
        if r.get("code") != "00000":
            raise RuntimeError("%s -> %s" % (path, r.get("translationCode") or r.get("code")))
        return r.get("data")

    def flow(self, sid):
        return self._plant("stations/flow?stationId=" + sid)

    def basic_info(self, sid):
        return self._plant("portal/stations/basic/info?stationId=" + sid, "POST", {})

    def device_status(self, sid):
        return self._plant("stations/device/all-status?stationId=" + sid)

    def production(self, body):
        return self._plant("stations/production", "POST", body)

    def devices(self, sid):
        """Lista os microinversores: sn, name, model, status (5 = normal)."""
        d = self._plant("web/device/station/page", "POST",
                        {"stationId": sid, "current": 1, "size": 50})
        return (d or {}).get("dataList") or []

    def power_curve(self, sid, day):
        """Curva de potencia do dia (lista de {tp, power} em W, passo de 1 min)."""
        d = self._plant("v1/hems/power/statisticsAndPreV2", "POST", {
            "stationId": sid, "items": ["pSystem"], "timeScale": 1, "timeZone": 3,
            "startTime": "%s 00:00:00" % day, "endTime": "%s 23:59:59" % day,
        }) or {}
        for series in d.get("dataList") or []:
            if series.get("item") == "pSystem":
                return [p for p in (series.get("powerData") or []) if p.get("power") is not None]
        return []

    def env_contribution(self, sid):
        return self._plant("stations/env/contribution?stationId=" + sid)

    def weather(self, sid, longitude, latitude):
        return self._plant("stations/weather/info?longitude=%s&latitude=%s&stationId=%s"
                           % (longitude, latitude, sid))
