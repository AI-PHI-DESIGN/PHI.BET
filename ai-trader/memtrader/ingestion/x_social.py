"""Contexto social desde X API v2. NO VERIFICADO aquí (requiere X_BEARER_TOKEN de pago)."""
from __future__ import annotations

import urllib.parse

from ..models import Candidate
from .base import env, http_json

POS = {"bullish", "gem", "based", "shipping", "partnership", "launch", "community"}
NEG = {"rug", "scam", "dump", "honeypot", "sold", "jeet"}


class XSocialSource:
    name = "x"
    BASE = "https://api.x.com/2"

    def enrich(self, c: Candidate) -> Candidate:
        token = env("X_BEARER_TOKEN")
        h = {"Authorization": f"Bearer {token}"}
        q = urllib.parse.quote(f"${c.symbol} -is:retweet")
        counts = http_json(f"{self.BASE}/tweets/counts/recent?query={q}&granularity=day", h)
        tweets = http_json(f"{self.BASE}/tweets/search/recent?query={q}&max_results=50", h)
        texts = [t["text"].lower() for t in tweets.get("data", [])]
        words = " ".join(texts).split()
        pos, neg = sum(w in POS for w in words), sum(w in NEG for w in words)
        c.signals.social_mentions_24h = int((counts.get("meta") or {}).get("total_tweet_count", 0))
        c.signals.sentiment = (pos - neg) / max(1, pos + neg)
        c.signals.social_text = " ".join(sorted({w for w in words if w in POS | NEG}))
        return c
