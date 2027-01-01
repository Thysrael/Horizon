"""Literal keyword matching for setup suggestions and pre-scoring exclusions."""

import re
from functools import lru_cache


@lru_cache(maxsize=512)
def keyword_pattern(term: str, *, allow_suffixes: bool = False) -> re.Pattern[str]:
    """Match case-folded text. Only the wizard accepts plurals and version suffixes."""
    literal = re.escape(term.casefold())
    if not term.isascii():
        return re.compile(literal)
    suffix = r"(?:s|[0-9]+)?" if allow_suffixes and term.isalpha() and 3 <= len(term) <= 4 else ""
    # ASCII boundaries allow mixed-language phrases such as 关注AI技术 and literal C++.
    return re.compile(rf"(?<!\w){literal}{suffix}(?!\w)", re.ASCII)
