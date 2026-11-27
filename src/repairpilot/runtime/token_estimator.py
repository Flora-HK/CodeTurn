from math import ceil

from repairpilot.domain.model import ModelRequest

MESSAGE_OVERHEAD_TOKENS = 4
ASCII_CHARS_PER_TOKEN = 4


class TokenEstimator:
    def estimate_text(self, text: str) -> int:
        ascii_count = sum(character.isascii() for character in text)
        non_ascii_count = len(text) - ascii_count
        return ceil(ascii_count / ASCII_CHARS_PER_TOKEN) + non_ascii_count

    def estimate_request(self, request: ModelRequest) -> int:
        return sum(
            self.estimate_text(message.content) + MESSAGE_OVERHEAD_TOKENS
            for message in request.messages
        )
