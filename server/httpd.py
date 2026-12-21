# -*- coding: utf-8 -*-
"""Minimal asyncio HTTP server:  login.php, pay notify, patch/version files."""
import asyncio
import json
import logging
import re
import urllib.parse

log = logging.getLogger("mj.http")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{2,20}$")
PASSWORD_RE = re.compile(r"^[\x21-\x7e]{4,32}$")


class HttpServer(object):
    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self.server = None

    async def start(self):
        self.server = await asyncio.start_server(self._handle, self.cfg["bind_host"], self.cfg["http_port"])
        log.info("HTTP listening on %s:%s", self.cfg["bind_host"], self.cfg["http_port"])

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()

    def _version_xml(self):
        v = self.cfg["core_version"]
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<root><app version="%s" url="" desc="" force="0"/>'
                '<upgrade version="%s"/></root>' % (v, v))

    async def _handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        try:
            while True:
                try:
                    head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=30)
                except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
                    break
                lines = head.decode("iso-8859-1").split("\r\n")
                if not lines or not lines[0]:
                    break
                parts = lines[0].split(" ")
                if len(parts) < 2:
                    break
                method, target = parts[0].upper(), parts[1]
                headers = {}
                for ln in lines[1:]:
                    if ":" in ln:
                        k, v = ln.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                body = b""
                try:
                    clen = int(headers.get("content-length", "0") or 0)
                except ValueError:
                    clen = 0
                if clen > 0:
                    body = await reader.readexactly(clen)
                parsed = urllib.parse.urlsplit(target)
                params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query, keep_blank_values=True).items()}
                if body:
                    if headers.get("content-type", "").startswith("application/json"):
                        try:
                            params.update(json.loads(body.decode("utf-8")))
                        except Exception:
                            pass
                    else:
                        params.update({k: v[0] for k, v in urllib.parse.parse_qs(
                            body.decode("utf-8", "replace"), keep_blank_values=True).items()})
                status, ctype, resp = self._route(method, parsed.path, params, peer)
                if isinstance(resp, str):
                    resp = resp.encode("utf-8")
                hdr = ("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                       "Connection: close\r\nCache-Control: no-cache\r\nAccess-Control-Allow-Origin: *\r\n\r\n"
                       % (status, ctype, len(resp))).encode("ascii")
                writer.write(hdr + resp)
                await writer.drain()
                break
        except (ConnectionResetError, BrokenPipeError):
            pass
        except Exception:
            log.exception("http handler error")
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    def _json(self, obj, status="200 OK"):
        return status, "application/json; charset=utf-8", json.dumps(obj, ensure_ascii=False)

    def _login(self, params):
        zone = self.cfg["zone_id"]
        action = str(params.get("action") or "").strip().lower()
        username = str(params.get("username") or params.get("user") or "").strip()
        password = str(params.get("password") or "")

        if action in ("register", "reg"):
            if not USERNAME_RE.match(username):
                return {"ret": 1003, "msg": "用户名需为2-20位字母、数字或下划线"}
            if not PASSWORD_RE.match(password):
                return {"ret": 1003, "msg": "密码需为4-32位字符（不含空格）"}
            if self.store.get_user(username) is not None:
                return {"ret": 1001, "msg": "用户名已存在"}
            uuid = self.store.create_user(username, password)
            uuid, token = self.store.issue_token(uuid, zone)
            log.info("user registered: %s uuid=%s", username, uuid)
            return {"ret": 0, "uuid": uuid, "token": token, "serverTime": 0}

        if action in ("login", "signin") or username:
            if not username or not password:
                return {"ret": 1003, "msg": "请输入用户名和密码"}
            user = self.store.verify_user(username, password)
            if user is None:
                return {"ret": 1002, "msg": "用户名或密码错误"}
            uuid, token = self.store.issue_token(user["uuid"], zone)
            log.info("user login: %s uuid=%s", username, uuid)
            return {"ret": 0, "uuid": uuid, "token": token, "serverTime": 0}

        # The game client (CommonLogin) forwards the authorizationCode produced
        # by the Android side as the "password" parameter: acct:<user>:<pass>
        if password.startswith("acct:"):
            rest = password[5:]
            i = rest.find(":")
            username, pw = (rest[:i], rest[i + 1:]) if i > 0 else ("", "")
            user = self.store.verify_user(username, pw) if username else None
            if user is None:
                return {"ret": 1002, "msg": "用户名或密码错误"}
            uuid, token = self.store.issue_token(user["uuid"], zone)
            log.info("game token request: %s uuid=%s", username, uuid)
            return {"ret": 0, "uuid": uuid, "token": token, "serverTime": 0}

        # legacy / device-uuid flow (also used by tools/test_client.py)
        uuid, token = self.store.issue_token(params.get("uuid", ""), zone)
        return {"ret": 0, "uuid": uuid, "token": token, "serverTime": 0}

    def _route(self, method, path, params, peer):
        safe = {k: ("***" if k == "password" else v) for k, v in params.items()}
        log.info("HTTP %s %s %s params=%s", method, path, peer, safe)
        norm = path.rstrip("/") or "/"
        bundle = self.cfg["bundle_id"]

        if norm == "/login.php":
            return self._json(self._login(params))

        if norm in ("/__pay", "/pay_notify"):
            serial = (params.get("serial") or "").strip()
            if not serial:
                return self._json({"ret": 1, "msg": "missing serial"})
            product = str(params.get("product") or params.get("productId") or params.get("product_id") or "")
            try:
                role_id = int(params.get("role") or params.get("roleId") or params.get("app_user_id") or 0)
            except ValueError:
                role_id = 0
            try:
                zone = int(params.get("zone") or params.get("app_ext_1") or 0)
            except ValueError:
                zone = 0
            try:
                amount = int(params.get("amount") or params.get("moneyamount") or 0)
            except ValueError:
                amount = 0
            self.store.notify_order(serial, product, role_id, zone, amount)
            return self._json({"ret": 0})

        if norm == "/" + bundle + ".version":
            return "200 OK", "text/xml; charset=utf-8", self._version_xml()

        if norm.startswith("/" + bundle + "/") and norm.endswith("/patch.xml"):
            return "200 OK", "text/xml; charset=utf-8", '<?xml version="1.0" encoding="UTF-8"?>\n<root/>'

        if norm == "/health":
            return self._json({"ret": 0, "status": "ok"})

        if norm == "/favicon.ico":
            return "204 No Content", "text/plain", b""

        return self._json({"ret": 404, "msg": "not found"}, "404 Not Found")
