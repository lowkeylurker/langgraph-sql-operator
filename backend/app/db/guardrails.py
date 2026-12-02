import re

READ_ALLOWED_STARTERS = frozenset({"SELECT", "WITH"})
WRITE_ALLOWED_STARTERS = frozenset({"INSERT", "UPDATE", "DELETE"})

FORBIDDEN_READ_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "REINDEX",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
    }
)

FORBIDDEN_WRITE_KEYWORDS = frozenset(
    {
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "REINDEX",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
    }
)

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class SqlGuardrailError(ValueError):
    """Raised when a SQL statement violates read-only or safe-write guardrails."""


def _strip_comments_and_mask_literals(sql: str) -> str:
    """Remove SQL comments and mask quoted literals/identifiers for safe lexical inspection."""
    out: list[str] = []
    i = 0
    length = len(sql)

    while i < length:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < length else ""

        if ch == "-" and nxt == "-":
            i += 2
            while i < length and sql[i] != "\n":
                i += 1
            out.append(" ")
            continue

        if ch == "/" and nxt == "*":
            end_idx = sql.find("*/", i + 2)
            if end_idx == -1:
                raise SqlGuardrailError("Unterminated block comment in SQL query.")
            i = end_idx + 2
            out.append(" ")
            continue

        if ch in ("'", '"'):
            quote = ch
            i += 1
            closed = False
            while i < length:
                if sql[i] == quote:
                    if i + 1 < length and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                kind = "string literal" if quote == "'" else "quoted identifier"
                raise SqlGuardrailError(f"Unterminated {kind} in SQL query.")
            out.append(" ")
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _extract_single_statement_tokens(sql: str) -> list[str]:
    sanitized = _strip_comments_and_mask_literals(sql).strip()
    if not sanitized:
        raise SqlGuardrailError("SQL query must not be empty.")

    if sanitized.endswith(";"):
        sanitized = sanitized[:-1].strip()

    if ";" in sanitized:
        raise SqlGuardrailError("Multiple SQL statements are not allowed.")

    tokens = [token.upper() for token in _TOKEN_RE.findall(sanitized)]
    if not tokens:
        raise SqlGuardrailError("SQL query must not be empty.")
    return tokens


def validate_read_sql(sql: str) -> str:
    """Validate that a SQL statement is a single read-only SELECT / WITH...SELECT query."""
    tokens = _extract_single_statement_tokens(sql)
    starter = tokens[0]

    if starter not in READ_ALLOWED_STARTERS:
        raise SqlGuardrailError(
            f"Read-only queries must start with SELECT or WITH, got '{starter}'."
        )

    for token in tokens:
        if token in FORBIDDEN_READ_KEYWORDS:
            raise SqlGuardrailError(f"Forbidden keyword '{token}' in read-only SQL query.")

    if starter == "WITH" and "SELECT" not in tokens:
        raise SqlGuardrailError("CTE read-only query must contain a SELECT clause.")

    return sql.strip()


def validate_write_sql(sql: str) -> str:
    """Validate that a SQL statement is a single safe DML write (INSERT, UPDATE, or DELETE)."""
    tokens = _extract_single_statement_tokens(sql)
    starter = tokens[0]

    if starter not in WRITE_ALLOWED_STARTERS:
        raise SqlGuardrailError(
            f"Write queries must start with INSERT, UPDATE, or DELETE, got '{starter}'."
        )

    for token in tokens:
        if token in FORBIDDEN_WRITE_KEYWORDS:
            raise SqlGuardrailError(f"Forbidden keyword '{token}' in write SQL query.")

    return sql.strip()
