"""P19 tests — APIEmbedder (OpenAI-compatible /embeddings) request shaping."""
import unittest
from unittest.mock import MagicMock, patch

from app.services.knowledge.embedder import APIEmbedder


def _fake_resp(vec):
    r = MagicMock()
    r.json.return_value = {"data": [{"embedding": vec}]}
    r.raise_for_status = MagicMock()
    return r


class TestAPIEmbedder(unittest.TestCase):
    def test_request_shape_and_parse(self):
        emb = APIEmbedder("https://api.example/v1/", "sk-key", "text-embedding-3-small", 3)
        with patch("httpx.post", return_value=_fake_resp([0.1, 0.2, 0.3])) as p:
            vec = emb.embed("化脓性咽炎 阿奇霉素")
        self.assertEqual(vec, [0.1, 0.2, 0.3])
        kw = p.call_args.kwargs
        self.assertEqual(p.call_args.args[0], "https://api.example/v1/embeddings")  # trailing slash stripped
        self.assertEqual(kw["json"], {"model": "text-embedding-3-small", "input": "化脓性咽炎 阿奇霉素"})
        self.assertEqual(kw["headers"]["Authorization"], "Bearer sk-key")

    def test_empty_input_sent_as_space(self):
        emb = APIEmbedder("https://api.example/v1", "k", "m", 2)
        with patch("httpx.post", return_value=_fake_resp([0.0, 0.0])) as p:
            emb.embed("")
        self.assertEqual(p.call_args.kwargs["json"]["input"], " ")


if __name__ == "__main__":
    unittest.main()
