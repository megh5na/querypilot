# for testing validator.py
import pytest
from app.core.validator import validate_sql, enforce_row_limit, SQLValidationError, MAX_RESULT_ROWS


def test_valid_select():
    sql = "SELECT 1"
    assert validate_sql(sql) == sql


def test_valid_select_with_quoted_table(): # valid select with quoted table name
    sql = 'SELECT * FROM "Album" LIMIT 10'
    assert validate_sql(sql) == sql


def test_rejects_drop_table(): # rejects drop table statement
    with pytest.raises(SQLValidationError, match="Only SELECT statements are permitted"):
        validate_sql("DROP TABLE albums")


def test_rejects_multiple_statements(): # rejects multiple statements
    with pytest.raises(SQLValidationError, match="Expected exactly 1 statement"):
        validate_sql("SELECT 1; SELECT 2")


def test_rejects_nonsense(): # rejects nonsense statement
    with pytest.raises(SQLValidationError):
        validate_sql("not sql at all !!!")


def test_rejects_insert():
    with pytest.raises(SQLValidationError, match="Only SELECT statements are permitted"):
        validate_sql("INSERT INTO albums VALUES (1, 'test')")


def test_rejects_update():
    with pytest.raises(SQLValidationError, match="Only SELECT statements are permitted"):
        validate_sql("UPDATE albums SET title = 'x' WHERE albumid = 1")


def test_returns_original_sql_unchanged():
    # validate_sql should return the original string, not a normalized version
    sql = 'SELECT "Title" FROM "Album" WHERE "AlbumId" = 1'
    assert validate_sql(sql) is sql


# row limit

def test_injects_limit_when_absent(): # no limit clause -> max_rows + 1 sentinel is added
    sql = 'SELECT "Title" FROM "Album"'
    result = enforce_row_limit(sql, max_rows=10)
    assert "LIMIT 11" in result


def test_keeps_limit_under_cap(): # explicit limit below the cap is preserved
    sql = 'SELECT "Title" FROM "Album" LIMIT 5'
    assert enforce_row_limit(sql, max_rows=10) == sql


def test_keeps_limit_at_cap(): # explicit limit exactly at the cap is allowed
    sql = 'SELECT "Title" FROM "Album" LIMIT 10'
    assert enforce_row_limit(sql, max_rows=10) == sql


def test_rejects_limit_above_cap(): # explicit limt over the cap fails loudly
    sql = 'SELECT "Title" FROM "Album" LIMIT 5000'
    with pytest.raises(SQLValidationError, match="exceeds the maximum of 10 rows"):
        enforce_row_limit(sql, max_rows=10)


def test_default_max_rows_is_used_when_not_specified():
    sql = 'SELECT "Title" FROM "Album"'
    result = enforce_row_limit(sql)
    assert f"LIMIT {MAX_RESULT_ROWS + 1}" in result

# whole-tree checks

@pytest.mark.parametrize("sql", [
    "WITH d AS (DELETE FROM album RETURNING *) SELECT * FROM d",
    "WITH d AS (INSERT INTO album VALUES (1) RETURNING *) SELECT * FROM d",
    "WITH d AS (UPDATE album SET title = 'x' RETURNING *) SELECT * FROM d",
    "SELECT * INTO copy_of_album FROM album",
    "SELECT * FROM album FOR UPDATE",
    "SELECT * FROM (SELECT * FROM album FOR SHARE) s",
])
def test_rejects_writes_and_locks_anywhere_in_the_tree(sql):
    with pytest.raises(SQLValidationError, match="not permitted"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT pg_terminate_backend(123)",
    "SELECT PG_SLEEP(10)",
    'SELECT "pg_sleep"(10)',
    "SELECT pg_catalog.pg_sleep(10)",
    "SELECT * FROM pg_ls_dir('.')",
    "SELECT set_config('statement_timeout', '0', false)",
    "SELECT query_to_xml('SELECT 1', true, true, '')",
    "SELECT * FROM ts_stat('SELECT 1')",
    "SELECT * FROM dblink('host=x', 'SELECT 1') AS t(a int)",
    "SELECT lo_import('/etc/passwd')",
    "SELECT 1 WHERE EXISTS (SELECT pg_sleep(1))",
])
def test_rejects_server_functions(sql):
    with pytest.raises(SQLValidationError, match="is not permitted"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", [
    "SELECT query FROM pg_stat_activity",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT * FROM information_schema.tables",
    "SELECT title FROM album UNION SELECT usename FROM PG_USER",
])
def test_rejects_system_catalogs(sql):
    with pytest.raises(SQLValidationError, match="System catalogs"):
        validate_sql(sql)


def test_rejects_unicode_escaped_identifiers():
    with pytest.raises(SQLValidationError, match="Unicode-escaped"):
        validate_sql('SELECT U&"pg\\005Fsleep"(1) LIMIT 1')


def test_tokenizer_errors_are_validation_errors(): # used to escape as an unhandled 500
    with pytest.raises(SQLValidationError, match="syntax"):
        validate_sql("SELECT 'unterminated")


@pytest.mark.parametrize("sql", [
    "SELECT 1 UNION SELECT 2",
    "SELECT 1 UNION ALL SELECT 2",
    "SELECT 1 INTERSECT SELECT 1",
    "SELECT 1 EXCEPT SELECT 2",
    "WITH top AS (SELECT artist_id FROM album) SELECT * FROM top",
    "SELECT date_trunc('month', invoice_date), sum(total), string_agg(billing_city, ',') FROM invoice GROUP BY 1",
])
def test_allows_read_only_queries(sql):
    assert validate_sql(sql) == sql


@pytest.mark.parametrize("sql", [
    "SELECT * FROM track FETCH FIRST 5000 ROWS ONLY",
    "SELECT * FROM track LIMIT 4000 + 1000",
    "SELECT * FROM track LIMIT '5000'",
])
def test_rejects_limits_that_cannot_be_checked(sql):
    with pytest.raises(SQLValidationError, match="plain integer"):
        enforce_row_limit(sql)


def test_set_operations_are_capped_too():
    assert enforce_row_limit("SELECT 1 UNION SELECT 2", max_rows=10).endswith("LIMIT 11")
    with pytest.raises(SQLValidationError, match="exceeds"):
        enforce_row_limit("SELECT 1 UNION SELECT 2 LIMIT 50", max_rows=10)


def test_executed_sql_has_no_comments():
    assert "hidden" not in enforce_row_limit("SELECT 1 /* hidden */ LIMIT 1")
