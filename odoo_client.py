"""Odoo client خفيف على xmlrpc الجاهزة في بايثون (من غير أي باقة خارجية).

الاستخدام زي ما app.py مكتوب:
    from odoo_client import Odoo
    odoo = Odoo(url, db, user, password)
    odoo.search_read("account.payment", [["state", "in", ["posted"]]], ["amount", "date"])
"""
import xmlrpc.client


class _TimeoutTransport(xmlrpc.client.SafeTransport):
    def __init__(self, timeout=120, **kw):
        super().__init__(**kw)
        self._timeout = timeout

    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = self._timeout
        return conn


class _Model:
    """odoo.env-style: odoo["res.partner"].search_read(...)"""

    def __init__(self, client, model):
        self._c = client
        self._m = model

    def __getattr__(self, method):
        def call(*args, **kwargs):
            return self._c.execute_kw(self._m, method, list(args), kwargs)
        return call


class Odoo:
    def __init__(self, url, db, user, password, timeout=120):
        url = url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        self.url, self.db, self.user, self.password = url, db, user, password
        self.timeout = timeout
        common = self._proxy("common")
        self.uid = common.authenticate(db, user, password, {})
        if not self.uid:
            raise RuntimeError("فشل تسجيل الدخول لـ Odoo: راجع db / user / password في secrets")

    # ServerProxy مش thread-safe، فبنعمل واحد جديد لكل نداء (رخيص)
    def _proxy(self, endpoint):
        transport = _TimeoutTransport(timeout=self.timeout) if self.url.startswith("https") else None
        return xmlrpc.client.ServerProxy(
            f"{self.url}/xmlrpc/2/{endpoint}", transport=transport, allow_none=True)

    def execute_kw(self, model, method, args=None, kwargs=None):
        return self._proxy("object").execute_kw(
            self.db, self.uid, self.password, model, method, args or [], kwargs or {})

    call = execute_kw
    execute = execute_kw

    # ---- اختصارات شائعة
    @staticmethod
    def _map_extra(extra, names, kw):
        """بيحوّل الـ positional الزيادة لأسماء Odoo بالترتيب، وbool لوحده = lazy."""
        extra = list(extra)
        if "lazy" in names and len(extra) == 1 and isinstance(extra[0], bool):
            kw["lazy"] = extra[0]
            return kw
        for name, val in zip(names, extra):
            if val is not None:
                kw[name] = val
        return kw

    def search_read(self, model, domain=None, fields=None, *extra, **kw):
        if fields is not None:
            kw["fields"] = fields
        self._map_extra(extra, ["offset", "limit", "order"], kw)
        return self.execute_kw(model, "search_read", [domain or []], kw)

    def search(self, model, domain=None, **kw):
        return self.execute_kw(model, "search", [domain or []], kw)

    def search_count(self, model, domain=None):
        return self.execute_kw(model, "search_count", [domain or []])

    def read(self, model, ids, fields=None, **kw):
        if fields is not None:
            kw["fields"] = fields
        return self.execute_kw(model, "read", [ids], kw)

    def read_group(self, model, domain, fields, groupby, *extra, **kw):
        # ترتيب Odoo: offset, limit, orderby, lazy
        self._map_extra(extra, ["offset", "limit", "orderby", "lazy"], kw)
        if isinstance(groupby, str):
            groupby = [groupby]
        return self.execute_kw(model, "read_group", [domain or [], fields, groupby], kw)

    def fields_get(self, model, **kw):
        return self.execute_kw(model, "fields_get", [], kw)

    def __getitem__(self, model):
        return _Model(self, model)

    env = property(lambda self: self)
