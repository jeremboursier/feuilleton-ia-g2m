"""Vérifie le code d'appel à Claude SANS réseau ni clé : un faux serveur local imite l'API Messages.

Couvre : boucle d'outils de l'auteur (outil de lecture puis submit_chapter), sortie structurée (juge de repli,
archiviste), journal du coût, et l'absence de paramètres refusés par l'API (temperature, tool_choice forcé, prefill).
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

REQUESTS: list[dict] = []


def _draft_json(c) -> dict:
    from feuilleton.agents import mock

    return json.loads(mock.author(c, None, object()).model_dump_json())  # version corrigée du gabarit


class Fake(BaseHTTPRequestHandler):
    ctx = None

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        REQUESTS.append(body)
        usage = {"input_tokens": 1000, "output_tokens": 500, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        base = {"id": "msg_x", "type": "message", "role": "assistant", "model": body["model"], "usage": usage,
                "stop_sequence": None}
        tools = [t["name"] for t in body.get("tools", [])]
        if "submit_chapter" in tools:
            n_tool_results = sum(1 for m in body["messages"] if m["role"] == "user" and isinstance(m["content"], list)
                                 and any(b.get("type") == "tool_result" for b in m["content"]))
            if n_tool_results == 0:
                content = [{"type": "tool_use", "id": "tu1", "name": "get_facts", "input": {"subject": "Moustache"}}]
            else:
                content = [{"type": "tool_use", "id": "tu2", "name": "submit_chapter", "input": _draft_json(Fake.ctx)}]
            resp = {**base, "content": content, "stop_reason": "tool_use"}
        else:  # sortie structurée : on renvoie un JSON valide pour le schéma demandé
            text = json.dumps(Fake.structured(body))
            resp = {**base, "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}
        data = json.dumps(resp).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def structured(body):
        from feuilleton.agents import mock

        sys_prompt = json.dumps(body.get("system", ""))
        if "relecteur" in sys_prompt:
            return json.loads(mock.judge(Fake.ctx, mock.author(Fake.ctx, None, object())).model_dump_json())
        return json.loads(mock.archivist(Fake.ctx, mock.author(Fake.ctx, None, object())).model_dump_json())


def test_author_and_parse_offline(tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ.update({"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{srv.server_port}", "ANTHROPIC_API_KEY": "test-local",
                       "GEMINI_API_KEY": "", "MOCK": "false", "DB_PATH": str(tmp_path / "t.db"),
                       "OUTPUTS_DIR": str(tmp_path / "out")})
    import importlib

    import feuilleton.config as cfg
    importlib.reload(cfg)
    import feuilleton.agents.archivist as arch
    import feuilleton.agents.author as au
    import feuilleton.agents.reviewer as rv
    import feuilleton.db as dbm
    import feuilleton.llm as llm
    for m in (dbm, llm, au, rv, arch):
        importlib.reload(m)
    llm._anthropic = None
    from feuilleton import seed, tools

    con = dbm.connect()
    dbm.init(con)
    seed.seed_all(con)
    prof = dbm.reader_profile(con, "leo")
    c = tools.build_context(con, "leo", 4, {"option": 1}, "trop_dur", prof)
    Fake.ctx = c
    ctx = llm.CallCtx(con, "leo", None, 1)

    draft = au.write(ctx, c)
    assert draft.options and draft.segments
    assert cfg.settings.judge_provider == "anthropic"  # repli sans clé Gemini
    review = rv.review(ctx, c, draft)
    assert 0 <= review.score <= 1
    upd = arch.extract(ctx, c, draft)
    assert upd.facts

    for body in REQUESTS:
        assert "temperature" not in body and "top_p" not in body
        assert body.get("tool_choice", {"type": "auto"})["type"] == "auto"
        assert body["messages"][-1]["role"] == "user"  # pas de pré-remplissage assistant
    author_calls = [b for b in REQUESTS if any(t["name"] == "submit_chapter" for t in b.get("tools", []))]
    assert len(author_calls) == 2 and author_calls[0]["output_config"] == {"effort": "medium"}
    assert any(t.get("strict") for t in author_calls[0]["tools"])
    calls = con.execute("SELECT agent, cost_usd FROM ai_calls").fetchall()
    assert len(calls) == len(REQUESTS) and all(r["cost_usd"] > 0 for r in calls)
    srv.shutdown()
