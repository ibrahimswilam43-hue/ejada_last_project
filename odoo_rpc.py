"""Odoo client خفيف على xmlrpc الجاهزة في بايثون (من غير أي باقة خارجية).

بيطابق الاستخدام في data.py:
    odoo.call(model, method, args, kwargs)
    odoo.read_group(model, domain, fields, groupby, include_archived)
"""
__version__ = "2026.12.03-3"
import xmlrpc.client


class _TimeoutTransport(xmlrpc.client.SafeTransport):
    def __init__(self, timeout=180, **kw):
        super().__init__(**kw)
        self._timeout = timeout

    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = self._timeout
        return conn


class Odoo:
    def __init__(self, url, db, user, password, timeout=180):
        url = url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        self.url, self.db, self.user, self.password = url, db, user, password
        self.timeout = timeout
        self.uid = self._proxy("common").authenticate(db, user, password, {})
        if not self.uid:
            raise RuntimeError("فشل تسجيل الدخول لـ Odoo: راجع db / user / password في secrets")

    # ServerProxy مش thread-safe، فبنعمل واحد جديد لكل نداء
    def _proxy(self, endpoint):
        transport = _TimeoutTransport(timeout=self.timeout) if self.url.startswith("https") else None
        return xmlrpc.client.ServerProxy(
            f"{self.url}/xmlrpc/2/{endpoint}", transport=transport, allow_none=True)

    def call(self, model, method, args=None, kwargs=None):
        return self._proxy("object").execute_kw(
            self.db, self.uid, self.password, model, method, list(args or []), dict(kwargs or {}))

    execute_kw = call

    def search_read(self, model, domain=None, fields=None, **kw):
        if fields is not None:
            kw["fields"] = fields
        return self.call(model, "search_read", [domain or []], kw)

    def read_group(self, model, domain, fields, groupby, include_archived=False, **kw):
        """lazy=False ضروري: بيرجّع التجميع بكل الـ groupby مرة واحدة (محفظة × شهر).
        include_archived=True بيشمل السجلات المؤرشفة (active_test=False)."""
        kw.setdefault("lazy", False)
        if include_archived:
            ctx = dict(kw.get("context") or {})
            ctx["active_test"] = False
            kw["context"] = ctx
        if isinstance(groupby, str):
            groupby = [groupby]
        return self.call(model, "read_group", [domain or [], fields, groupby], kw)
