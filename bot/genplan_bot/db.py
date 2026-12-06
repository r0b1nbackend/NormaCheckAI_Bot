"""Чтение базы almaty_genplan (схемы genplan и normative). Соединение только на чтение."""
import psycopg


class Database:
    def __init__(self, cfg):
        self.cfg = cfg
        self.conn = None
        ports = [cfg.get("DB_PORT")] if cfg.get("DB_PORT") else ["5432", "5433"]
        errors = []
        for port in ports:
            try:
                self.port = port
                self._connect()
                self.query("SELECT 1 FROM normative.document, genplan.chapter LIMIT 1")
                return
            except Exception as e:  # пробуем следующий порт
                errors.append(f"порт {port}: {e}")
                self.conn = None
        raise RuntimeError("Не удалось подключиться к базе:\n" + "\n".join(errors))

    def _connect(self):
        self.conn = psycopg.connect(
            host=self.cfg.get("DB_HOST") or "localhost", port=self.port,
            dbname=self.cfg.get("DB_NAME") or "almaty_genplan_full",
            user=self.cfg.get("DB_USER") or "postgres",
            password=self.cfg.get("DB_PASSWORD") or "",
            autocommit=True, connect_timeout=5,
            options="-c default_transaction_read_only=on")

    def query(self, sql, params=()):
        if self.conn is None or self.conn.closed:
            self._connect()
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def clause(self, doc, number):
        """Текст пункта. При повторе номера (таблицы) берётся первое вхождение."""
        return self.query(
            """SELECT c.number, c.page, c.body FROM normative.clause c
               JOIN normative.doc_section s USING (section_id)
               JOIN normative.document d USING (document_id)
               WHERE d.code = %s AND c.number = %s
               ORDER BY c.clause_id LIMIT 1""", (doc, number))

    def search_norms(self, text, limit=5):
        return self.query(
            """SELECT d.code, c.number, c.page, c.body FROM normative.clause c
               JOIN normative.doc_section s USING (section_id)
               JOIN normative.document d USING (document_id)
               WHERE to_tsvector('russian', c.body) @@ plainto_tsquery('russian', %s)
               ORDER BY ts_rank(to_tsvector('russian', c.body), plainto_tsquery('russian', %s)) DESC,
                        c.clause_id
               LIMIT %s""", (text, text, limit))

    def search_context(self, text, limit=6):
        """Фрагменты СП и Генплана для ИИ. Слова вопроса ищутся через ИЛИ, лучшие по рангу."""
        return self.query(
            """WITH q AS (SELECT nullif(replace(plainto_tsquery('russian', %s)::text, '&', '|'), '')::tsquery AS q)
               SELECT * FROM (
                 SELECT d.code || ', п. ' || coalesce(c.number, '—') || ', стр. ' || c.page AS src,
                        c.body, ts_rank(to_tsvector('russian', c.body), q.q) AS r
                 FROM normative.clause c
                 JOIN normative.doc_section s USING (section_id)
                 JOIN normative.document d USING (document_id), q
                 WHERE to_tsvector('russian', c.body) @@ q.q
                 UNION ALL
                 SELECT 'Генплан Алматы: ' || s.title, p.body, ts_rank(to_tsvector('russian', p.body), q.q)
                 FROM genplan.paragraph p JOIN genplan.section s USING (section_id), q
                 WHERE to_tsvector('russian', p.body) @@ q.q
               ) t ORDER BY r DESC LIMIT %s""", (text, limit))

    def search_terms(self, text, limit=5):
        return self.query(
            """SELECT d.code, t.term, t.definition FROM normative.term t
               JOIN normative.document d USING (document_id)
               WHERE t.term ILIKE %s ORDER BY length(t.term) LIMIT %s""", (f"%{text}%", limit))

    def search_catalog(self, text, limit=10):
        return self.query(
            """SELECT code, title FROM normative.catalog_entry
               WHERE code ILIKE %s OR title ILIKE %s ORDER BY code LIMIT %s""",
            (f"%{text}%", f"%{text}%", limit))

    def search_genplan(self, text, limit=5):
        return self.query(
            """SELECT s.title, p.body FROM genplan.paragraph p
               JOIN genplan.section s USING (section_id)
               WHERE to_tsvector('russian', p.body) @@ plainto_tsquery('russian', %s)
               ORDER BY p.paragraph_id LIMIT %s""", (text, limit))

    def indicators(self):
        return self.query(
            """SELECT indicator, unit, y2025, y2030, y2040 FROM genplan.v_indicators""")
